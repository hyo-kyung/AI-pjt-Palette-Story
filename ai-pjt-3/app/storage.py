"""SQLite 일정·대화 저장소와 Agent 이벤트의 독립 구독자."""

import json
import logging
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

KST = timezone(timedelta(hours=9))


class StaleSession(Exception):
    pass


class Store:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, version INTEGER NOT NULL, data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS schedules (
                    id TEXT PRIMARY KEY, start_at TEXT NOT NULL, end_at TEXT NOT NULL, data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS execution_log (
                    id INTEGER PRIMARY KEY, session_id TEXT NOT NULL, time TEXT NOT NULL, event TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS artwork_media (
                    work_key TEXT PRIMARY KEY, metadata TEXT NOT NULL, jpeg BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS execution_by_session ON execution_log(session_id,id);
            """)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            yield db

    def session(self, session_id):
        with self.connect() as db:
            row = db.execute("SELECT version,data FROM sessions WHERE id=?", (session_id,)).fetchone()
        return (row[0], json.loads(row[1])) if row else (0, {})

    def save_session(self, session_id, version, data):
        with self.connect() as db:
            written = db.execute("""
                INSERT INTO sessions VALUES (?,1,?)
                ON CONFLICT(id) DO UPDATE SET version=version+1,data=excluded.data WHERE version=?
            """, (session_id, json.dumps(data, ensure_ascii=False), version))
            if not written.rowcount:
                raise StaleSession

    def all_plans(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT data FROM schedules ORDER BY start_at,id")]

    def artwork_media(self, key):
        with self.connect() as db:
            row = db.execute("SELECT metadata FROM artwork_media WHERE work_key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else None

    def artwork_jpeg(self, key):
        with self.connect() as db:
            row = db.execute("SELECT jpeg FROM artwork_media WHERE work_key=?", (key,)).fetchone()
            return row[0] if row else None

    def save_artwork_media(self, key, metadata, jpeg):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO artwork_media VALUES (?, ?, ?)",
                       (key, json.dumps(metadata, ensure_ascii=False), jpeg))

    @staticmethod
    def _read_plan(db, plan_id):
        row = db.execute("SELECT data FROM schedules WHERE id=?", (plan_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def get_plan(self, plan_id):
        with self.connect() as db:
            return self._read_plan(db, plan_id)

    @staticmethod
    def _schedule(course, date, start_time):
        start = datetime.combine(date, start_time, tzinfo=KST)
        end = start + timedelta(minutes=course["minutes"])
        return {**course, "date": date.isoformat(), "start_at": start.isoformat(timespec="microseconds"),
                "end_at": end.isoformat(timespec="microseconds")}

    @staticmethod
    def _write(db, plan):
        plan_id, start, end = plan["id"], plan["start_at"], plan["end_at"]
        overlapping = db.execute("""
            SELECT data FROM schedules WHERE id<>? AND start_at<? AND end_at>? ORDER BY start_at,id
        """, (plan_id, end, start)).fetchall()
        db.execute("""
            INSERT INTO schedules VALUES (?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET start_at=excluded.start_at,end_at=excluded.end_at,data=excluded.data
        """, (plan_id, start, end, json.dumps(plan, ensure_ascii=False)))
        return {"plan": plan, "overlaps": [json.loads(row[0]) for row in overlapping]}

    def add_plan(self, course, date, start_time):
        new = {**course, "id": str(uuid4()), "created_at": datetime.now(KST).isoformat()}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            return self._write(db, self._schedule(new, date, start_time))

    def edit_plan(self, plan_id, change):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            plan = self._read_plan(db, plan_id)
            if plan is None:
                return None
            if change.title is not None:
                plan["title"] = change.title
            if change.durations is not None:
                if len(change.durations) != len(plan["works"]) or sum(change.durations) > 1440:
                    raise ValueError("작품별 시간을 모두 입력하고 합계를 1440분 이하로 정해 주세요.")
                for work, minutes in zip(plan["works"], change.durations):
                    work["minutes"] = minutes
                plan["minutes"] = sum(change.durations)
            start = datetime.fromisoformat(plan["start_at"])
            return self._write(db, self._schedule(
                plan, change.date or start.date(), change.start_time if change.start_time is not None else start.time()
            ))

    def delete_plan(self, plan_id):
        with self.connect() as db:
            return bool(db.execute("DELETE FROM schedules WHERE id=?", (plan_id,)).rowcount)


class LoggingAgent:
    def __init__(self, store):
        self.store = store

    def receive(self, session_id, event):
        with self.store.connect() as db:
            db.execute("INSERT INTO execution_log(session_id,time,event) VALUES (?,?,?)",
                       (session_id, event["time"], json.dumps(event, ensure_ascii=False)))

    def list_sessions(self):
        with self.store.connect() as db:
            rows = db.execute("""
                SELECT session_id,COUNT(*),MAX(time) FROM execution_log GROUP BY session_id ORDER BY MAX(time) DESC
            """)
            return [{"session_id": key, "events": count, "updated_at": last} for key, count, last in rows]

    def read(self, session_id):
        with self.store.connect() as db:
            rows = db.execute("SELECT event FROM execution_log WHERE session_id=? ORDER BY id", (session_id,))
            return [json.loads(row[0]) for row in rows]

    def delete(self, session_id):
        with self.store.connect() as db:
            return bool(db.execute("DELETE FROM execution_log WHERE session_id=?", (session_id,)).rowcount)


class Run:
    def __init__(self, session_id, subscribers=()):
        self.session_id = session_id
        self.id = str(uuid4())
        self.events = []
        self.subscribers = subscribers

    def publish(self, event, **data):
        record = {"run_id": self.id, "sequence": len(self.events) + 1, "event": event,
                  "time": datetime.now(timezone.utc).isoformat(), "data": data}
        self.events.append(record)
        for subscriber in self.subscribers:
            try:
                subscriber(self.session_id, record)
            except Exception:
                logging.getLogger(__name__).warning("실행 이벤트 저장 실패 (%s)", event)
