"""요청 분석 → 작업 계획 → Tool 실행 → 판정·재계획 → 응답."""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from time import perf_counter
from typing import TypedDict
from uuid import uuid4

from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph

from .models import Conditions, Interpretation, Work
from .museums import catalog_notice, failed, match_color, tool_catalog

MAX_REPLANS = 3
DEFAULT_RATIO = 20.0
GREETING = re.compile(r"(?:안녕(?:하세요|하십니까)?|반갑습니다|반가워요|hi|hello)[!?.~\s]*", re.IGNORECASE)
QID = re.compile(r"\bQ[1-9][0-9]*\b", re.ASCII | re.IGNORECASE)
PUBLIC_IMAGE_REQUEST = re.compile(r"공개\s*이미지(?:가|를)?\s*(?:있는|확인되는|볼 수 있는|필수)")
RESET_COURSE = re.compile(r"새\s*대화|처음부터\s*(?:다시|새로)|(?:기존|이전|앞선)\s*조건(?:을|은|이)?\s*(?:없이|빼고|무시|잊고|초기화)|조건\s*초기화")
PREVIOUS_COURSE = re.compile(r"같은\s*조건|나머지|그대로|(?:기존|이전|앞선|지금|이|그)\s*코스|(?:기존|이전|앞선)\s*조건")
COURSE_DURATION = re.compile(r"(?:\d+|한|두|세)\s*(?:분|시간)\s*(?:동안|이내|정도|안에|코스)")
COURSE_COUNT = re.compile(r"(?:\d+|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(?:점|작품)(?!\w*째)")
RENAISSANCE = re.compile(r"르네상스|\bRenaissance\b", re.IGNORECASE)
CENTURY = re.compile(r"(?<!\d)([1-9]\d?)\s*세기")
EUROPEAN_ORIGINS = frozenset("italy france germany netherlands belgium flanders england spain portugal austria switzerland europe".split())
ONLY_EDIT = re.compile(
    r"(?P<first_ratio>(?:첫|처음|시작)(?:\s*작품)?(?:\s*색상?)?\s*비율)|(?P<last_ratio>(?:마지막|끝)(?:\s*작품)?(?:\s*색상?)?\s*비율)"
    r"|(?P<catalog_date>조회\s*기준(?:일|\s*날짜))"
    r"|(?P<start_time>시작\s*(?:시각|시간)|시각)|(?P<date>(?:감상\s*)?날짜(?:\s*조건)?)"
    r"|(?P<first_color>(?:첫|처음|시작)(?:\s*작품)?(?:\s*색상?)?)|(?P<last_color>(?:마지막|끝)(?:\s*작품)?(?:\s*색상?)?)"
    r"|(?P<minutes>총\s*감상\s*시간|감상\s*시간|총\s*시간|시간)|(?P<count>작품\s*(?:수|개수)|점수)"
    r"|(?P<museum>소장처|미술관)|(?P<artist>작가)|(?P<artwork_type>작품\s*유형|유형)"
    r"|(?P<subject>작품\s*제목|제목|주제)|(?P<period>제작\s*시대|시대|제작\s*연도)|(?P<public_image>공개\s*이미지(?:\s*조건)?)"
)
EDIT_PHRASE = re.compile(r"바꾸|바꿔|변경|수정|늘려|늘리|줄여|줄이|조정|해제|빼\s*줘|빼고")
COMPOUND_EDIT = re.compile(r"(?:바꾸|변경하|수정하|줄이|늘리|고르|보여\s*주|해제하|조정하)고|그리고|동시에")
CLEAR_CONDITION = re.compile(r"해제|삭제|없애|지워|빼|제외|상관\s*없|무관|제한\s*없이|조건\s*없이|아무")
ARTIST_PART = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ.'’\-]*"
ARTIST_MENTION = re.compile(
    rf"(?<![\w])(?P<artist>{ARTIST_PART}(?:\s+(?:van|von|de|del|da|di|der|den|du|le|la|{ARTIST_PART})){{0,6}}"
    r"|(?:요하네스\s*|얀\s*)?베르메르)(?P<particle>\s*의\s*|\s+)(?:명화|작품|회화|그림|대표작|유화|판화)"
)
EXPLICIT_SCHEDULE = re.compile(
    r"(?<!\d)(?P<year>\d{4})(?:년\s*|-)(?P<month>\d{1,2})(?:월\s*|-)(?P<day>\d{1,2})일?\s+"
    r"(?:(?P<period>오전|오후)\s*)?(?P<hour>\d{1,2})(?::(?P<minute>\d{2})|시(?:\s*(?P<korean_minute>\d{1,2})분)?)"
)
DATE_TEXT = r"\d{4}(?:년\s*|-)\d{1,2}(?:월\s*|-)\d{1,2}일?"
CATALOG_SUBJECT = r"(?:소장\s*(?:목록|작품|카탈로그)|(?:작품\s*)?카탈로그|조회\s*기준(?:일|\s*날짜)?)"
CATALOG_DATE = re.compile(
    rf"(?P<before>{DATE_TEXT})\s*(?:당시(?:의)?|기준(?:의|으로)?|을|를)\s*"
    rf"(?:(?:시카고\s*미술관|Art Institute of Chicago|The Met|메트\s*미술관)(?:의)?\s*)?{CATALOG_SUBJECT}"
    rf"|{CATALOG_SUBJECT}\s*(?:의)?\s*(?:조회\s*기준(?:일)?\s*)?(?:은|는|을|를|이|가|:)?\s*(?P<after>{DATE_TEXT})",
    re.IGNORECASE,
)


class MissingKey(Exception):
    pass


class ModelUnavailable(Exception):
    pass


class Interpreter:
    def analyze(self, message, memory):
        if GREETING.fullmatch(message.strip()):
            return Interpretation(intent="conversation", reason="인사 표현과 일치해 외부 호출 없이 응답")
        key = os.getenv("GMS_API_KEY", "").strip()
        if not key:
            raise MissingKey
        llm = ChatOpenAI(model=os.getenv("GMS_MODEL") or "gpt-5.4-nano", api_key=key,
                         base_url="https://gms.ssafy.io/gmsapi/api.openai.com/v1", timeout=25, max_retries=1)
        instructions = (
            "너는 명화 감상 플래너의 요청 분석기다. 코스 생성·조건 수정은 course, 작품 사실이나 Q ID 조회는 artwork, "
            "코스 저장은 save, 인사와 이용법은 conversation이다. 명시된 조건만 기록해라. 작품 수나 총시간이 없으면 null이다. "
            "같은 대화에서 감상 조건은 계속 유지된다. 이번 문장에 직접 적힌 조건만 바꾸고 이전 값은 다시 적지 않는다. "
            "이전 코스를 참조하지 않고 시간과 작품 수를 갖춘 완성된 요청은 그 문장만 분석한다. "
            "한 조건만 바꿔 달라고 하면 그 필드만 반환한다. 질문에 답하거나 조건을 바꾸는 요청은 follow_up=true다. "
            "이번 요청에 작가를 직접 명시했다면 이전 조건과 무관하게 조건의 artist에 넣는다. 검색어·주제에만 적지 않는다. "
            "사용자가 해제한 필드는 unset 리스트에 쓴다. 상대 날짜는 제공된 오늘 날짜를 기준으로 해석한다. 색상을 표준 #RRGGBB로 옮긴다. "
            "파랑 #0000FF, 노랑 #FFFF00, 빨강 #FF0000, 초록 #008000. 처음/마지막과 비율을 구분한다. "
            "작가와 작품명은 미술관의 영어 이름을 사용한다. 유형 회화는 Painting, 시카고 미술관은 aic, The Met은 met이다. "
            "'작품', '명화'라는 표현만으로 작품 유형을 정하지 말고 회화나 조각처럼 유형을 명시했을 때만 artwork_type을 채운다. "
            "작품명을 직접 물은 경우 영문 작품명을 subject에 적는다. "
            "르네상스 시대 작품처럼 제작 시대를 명시하면 period에 Renaissance 또는 사용자가 말한 시대 이름을 넣는다. "
            "제작 시대는 작가, 작품 제목, 감상 일정과 별개다. "
            "감상 코스를 만들거나 바꾸는 요청이라도 사용자가 감상 날짜나 시작 시각을 말하면 date와 start_time에 각각 기록한다. "
            "소장 목록을 어느 날짜 당시로 조회해 달라는 조건은 conditions.catalog_date에 기록한다. 감상 일정 date와 구분한다. "
            "날짜는 YYYY-MM-DD, 시작 시각은 한국 시간 기준의 24시간제 HH:MM이다. 말하지 않은 일정 값은 null로 둔다. "
            "'공개 이미지가 있는 작품'을 요청하면 conditions.public_image는 true다. "
            "등록된 Tool 중 필요한 작업을 선택하고, 미술관이 이해할 영문 검색어를 구체적인 것부터 최대 다섯 개 제시한다. "
            "팔레트에서 색을 판단하므로 색상 이름만 검색어로 사용하지 말고 작가나 작품 주제를 고려한다. "
            "reason은 분류와 Tool 선택의 짧은 이유이며 사용자의 문장을 그대로 출력하지 않는다."
        )
        context = {key: memory.get(key) for key in ("intent", "conditions", "schedule", "reply")}
        today = datetime.now(timezone(timedelta(hours=9))).date().isoformat()
        payload = json.dumps({"request": message, "today": today, "previous": context, "tools": tool_catalog()}, ensure_ascii=False)
        try:
            answer = llm.with_structured_output(Interpretation, method="function_calling").invoke([
                ("system", instructions), ("human", payload),
            ])
        except Exception as error:
            raise ModelUnavailable from error
        if not isinstance(answer, Interpretation):
            raise ModelUnavailable
        return answer


class State(TypedDict, total=False):
    message: str
    memory: dict
    request: Interpretation
    conditions: Conditions
    action: str
    clarification: str
    unavailable: str
    qid: str
    schedule: dict
    searches: list[tuple[str, str]]
    attempt: int
    tool_names: list[str]
    indexed_ids: list[tuple[str, str]]
    candidates: dict
    context: dict
    works: list[dict]
    course: dict
    missing: list[str]
    best: dict
    exclusions: list[str]
    reply: str
    status: str


def search_options(conditions, suggested):
    if conditions.artist:
        terms = [conditions.artist, conditions.artist.split()[-1], conditions.subject, *suggested]
    else:
        if conditions.period and RENAISSANCE.fullmatch(conditions.period):
            terms = ["Renaissance painting", "Italian Renaissance", conditions.subject, *suggested]
        else:
            terms = [conditions.subject, *suggested, "Landscape", "Painting", "Still life", "Portrait"]
    pool = {}
    for term in terms:
        if term:
            pool.setdefault(term.casefold(), term)
    words = list(pool.values())
    if conditions.museum:
        return [(conditions.museum, term) for term in words[:MAX_REPLANS + 1]]
    return [(museum, term) for term in words[:2] for museum in ("aic", "met")]


def explicit_artist(message):
    for match in ARTIST_MENTION.finditer(message):
        if re.match(r"\s*(?:작품\s*)?(?:은|는|을|를)?\s*(?:말고|제외|빼고|대신)", message[match.end():]):
            continue
        name = " ".join(match["artist"].split())
        if name.endswith("베르메르"):
            return "Johannes Vermeer"
        if RENAISSANCE.search(name) or name.casefold() == "the met":
            continue
        if match["particle"].strip() == "의" or " " in name:
            return name
    return None


def explicit_schedule(message):
    match = EXPLICIT_SCHEDULE.search(message)
    if not match:
        return {}
    fields = match.groupdict()
    try:
        day = date(int(fields["year"]), int(fields["month"]), int(fields["day"]))
        hour = int(fields["hour"])
        if fields["period"]:
            if not 1 <= hour <= 12:
                return {}
            hour = hour % 12 + (12 if fields["period"] == "오후" else 0)
        start = time(hour, int(fields["minute"] or fields["korean_minute"] or 0))
        return {"date": day.isoformat(), "start_time": start.isoformat()}
    except ValueError:
        return {}


def explicit_catalog_date(message):
    match = CATALOG_DATE.search(message)
    if match:
        try:
            return date(*(int(part) for part in re.findall(r"\d+", match["before"] or match["after"]))).isoformat()
        except ValueError:
            pass
    return None


def limited_edits(message):
    if not EDIT_PHRASE.search(message) or COMPOUND_EDIT.search(message):
        return set()
    return {match.lastgroup for match in ONLY_EDIT.finditer(message)
            if re.match(r"\s*(?:조건\s*)?만(?!의)", message[match.end():])}


def explicit_period(message):
    if RENAISSANCE.search(message):
        return "Renaissance"
    century = CENTURY.search(message)
    return f"{century[1]}세기" if century else None


def period_range(period):
    if RENAISSANCE.fullmatch(period):
        return "르네상스 시대", 1400, 1600
    century = CENTURY.fullmatch(period)
    if century:
        end = int(century[1]) * 100
        return period, end - 99, end
    return None


def unsuitable(work, conditions, check_image=True):
    if not work.get("title"):
        return "작품명을 확인할 수 없습니다."
    if conditions.artist and conditions.artist.casefold() not in (work.get("artist") or "").casefold():
        return "요청한 작가와 일치하지 않습니다."
    if conditions.artwork_type and conditions.artwork_type.casefold() != (work.get("kind") or "").casefold():
        return "요청한 작품 유형과 일치하지 않습니다."
    if conditions.period:
        label, start, end = period_range(conditions.period)
        first_year, last_year = work.get("year_start"), work.get("year_end")
        if not first_year or not last_year:
            return "작품의 제작 연도를 확인할 수 없습니다."
        if not start <= first_year <= last_year <= end:
            return f"제작 연도가 {label} 기준({start}–{end}년)을 충족하지 않습니다."
        if RENAISSANCE.fullmatch(conditions.period):
            origin = {part.strip().casefold() for part in (work.get("origin") or "").split(",")}
            if not (origin & EUROPEAN_ORIGINS or "europe" in (work.get("department") or "").casefold()
                    or any(RENAISSANCE.search(style) for style in (work.get("styles") or []))):
                return "유럽 르네상스 작품인지 확인할 수 없습니다."
    if check_image and conditions.public_image and not (work.get("public") and work.get("image")):
        return "공개 이미지를 확인할 수 없습니다."
    return None


def endpoints(conditions):
    return (("첫 작품", conditions.first_color, conditions.first_ratio or DEFAULT_RATIO),
            ("마지막 작품", conditions.last_color, conditions.last_ratio or DEFAULT_RATIO))


def with_color_checks(course):
    works = course["works"]
    positions = {}
    for index, work in enumerate(works):
        color = work.get("color")
        if color:
            key = (color["target"].upper(), color["minimum"])
            positions.setdefault(key, set()).add(index)
    annotated = []
    for index, work in enumerate(works):
        checks = []
        for (target, minimum), applied_positions in positions.items():
            applies = index in applied_positions
            match = match_color(work.get("palette"), target)
            percent = work["color"]["percent"] if applies else match["percent"] if match is not None else None
            checks.append({"target": target, "minimum": minimum, "percent": percent, "applies": applies})
        annotated.append({**work, "color_checks": checks})
    return {**course, "works": annotated}


def color_candidates(index, targets, missing, known, conditions):
    ids = []
    for slot, target, minimum in targets:
        if target is None or f"{slot}의 색상" not in missing:
            continue
        ranked = []
        for key, data in index.items():
            museum, number = key.split(":", 1)
            if (museum, number) in known or (conditions.museum and museum != conditions.museum):
                continue
            if conditions.artist and conditions.artist.casefold() not in data["artist"].casefold():
                continue
            evidence = match_color(data["palette"], target)
            if evidence and evidence["percent"] >= minimum:
                ranked.append((evidence["score"], museum, number))
        ids.extend((museum, number) for _, museum, number in sorted(ranked, reverse=True)[:2])
    return list(dict.fromkeys(ids))


def choose(candidates, conditions):
    ranked, best, missing = [], {}, []
    if len(candidates) < conditions.count:
        missing.append(f"작품 {conditions.count}점")
    for name, target, minimum in endpoints(conditions):
        if target is None:
            ranked.append([(work, None) for work in candidates])
            continue
        eligible, observed = [], []
        for work in candidates:
            evidence = match_color(work.get("palette"), target)
            if evidence is None:
                continue
            observed.append(evidence["percent"])
            if evidence["percent"] >= minimum:
                eligible.append((work, {**evidence, "target": target, "minimum": minimum,
                                        "source": work["palette_source"]}))
        if not eligible:
            missing.append(f"{name}의 색상")
        if observed:
            best[name] = max(observed)
        ranked.append(sorted(eligible, key=lambda pair: pair[1]["score"], reverse=True))
    if missing:
        return [], missing, best
    starts, ends = ranked
    if conditions.count == 1:
        return [starts[0] if conditions.first_color else ends[0]], [], best
    for first in starts:
        for last in ends:
            if first[0] is not last[0]:
                middle = [(work, None) for work in candidates if work is not first[0] and work is not last[0]]
                return [first, *middle[:conditions.count - 2], last], [], best
    return [], ["서로 다른 첫 작품과 마지막 작품"], best


def make_graph(interpreter, emit, registry, prepare_work, palette_index):
    cache = {}
    errors = []
    prepared = {}

    def prepare_many(works):
        pending = {(work["museum"], work["id"]): work for work in works
                   if (work["museum"], work["id"]) not in prepared}
        if not pending:
            return

        def load(work):
            started = perf_counter()
            result = prepare_work(work)
            return result, round((perf_counter() - started) * 1000)

        if len(pending) == 1:
            results = [load(next(iter(pending.values())))]
        else:
            with ThreadPoolExecutor(max_workers=3) as workers:
                results = list(workers.map(load, pending.values()))
        for (key, work), (result, elapsed) in zip(pending.items(), results):
            prepared[key] = result
            if not work.get("palette") and (result.get("image") or work.get("image")):
                emit("palette.checked", id=work["id"], known=bool(result.get("palette")), ms=elapsed)

    def prepare(work):
        prepare_many([work])
        return prepared[work["museum"], work["id"]]

    def tool(name, **arguments):
        key = name, tuple(sorted(arguments.items()))
        if key not in cache:
            call = str(uuid4())
            emit("tool.started", tool=name, call=call, arguments=arguments)
            started = perf_counter()
            handler = registry.get(name)
            result = handler.call(arguments) if handler else failed("UNKNOWN_TOOL", "등록되지 않은 Tool입니다.")
            cache[key] = result
            emit("tool.finished", tool=name, call=call, result=result, ms=round((perf_counter() - started) * 1000))
            if not result["ok"]:
                errors.append(result["error"]["message"])
        return cache[key]

    def analyze(state):
        memory = state["memory"]
        message = state["message"]
        standalone = COURSE_DURATION.search(message) and COURSE_COUNT.search(message) and not PREVIOUS_COURSE.search(message) and not limited_edits(message)
        reset = bool(RESET_COURSE.search(message) or standalone)
        request = interpreter.analyze(message, {} if reset else memory)
        inherits = request.intent == "course" and not reset
        previous = dict(memory.get("conditions", {})) if inherits else {}
        saved_timing = memory.get("course_schedule", memory.get("schedule", {}))
        has_existing = (inherits and (previous or memory.get("schedule"))) or (request.intent == "save" and saved_timing)
        limited = limited_edits(message) if has_existing else set()
        unset = {field for field in request.unset if not limited or field in limited} if CLEAR_CONDITION.search(message) else set()
        for field in unset:
            previous.pop(field, None)
        changes = request.conditions.model_dump(exclude_none=True)
        artist = explicit_artist(message) if request.intent in {"course", "artwork"} else None
        if artist:
            changes["artist"] = artist
        period = explicit_period(message) if request.intent in {"course", "artwork"} else None
        if period and "period" not in unset:
            changes["period"] = period
        if request.intent == "course" and "public_image" not in unset and PUBLIC_IMAGE_REQUEST.search(message):
            changes.setdefault("public_image", True)
        if request.intent in {"course", "artwork"}:
            catalog_date = explicit_catalog_date(message)
            if catalog_date and "catalog_date" not in unset:
                changes["catalog_date"] = catalog_date
        previous.update({field: value for field, value in changes.items() if not limited or field in limited})
        conditions = Conditions.model_validate(previous)
        qid = QID.search(state["message"]) if request.intent == "artwork" else None
        schedule = {}
        if request.intent == "save":
            schedule = dict(saved_timing)
        elif inherits:
            schedule = dict(memory.get("schedule", {}))
        for field in unset:
            schedule.pop(field, None)
        timing = request.model_dump(mode="json", include={"date", "start_time"}, exclude_none=True)
        if request.intent in {"course", "save"}:
            explicit = explicit_schedule(message)
            if timing.get("date") == changes.get("catalog_date") and not explicit:
                timing.pop("date", None)
            timing.update(explicit)
        schedule.update({field: value for field, value in timing.items() if field not in unset and (not limited or field in limited)})
        emit("agent.decision", intent=request.intent, reason=request.reason, conditions=previous, schedule=schedule,
             tools=request.tools)
        question = None
        unavailable = None
        if conditions.period and period_range(conditions.period) is None:
            unavailable = f"‘{conditions.period}’의 제작 시대를 확인할 기준이 없어 요청하신 작품을 추천할 수 없어요."
        if request.intent == "course":
            if conditions.minutes is None or conditions.count is None:
                lacking = [label for label, value in (("총 감상 시간", conditions.minutes), ("작품 수", conditions.count)) if value is None]
                question = "코스를 만들려면 " + "과 ".join(lacking) + "를 알려 주세요."
            elif conditions.minutes < conditions.count:
                question = "작품당 최소 1분을 배정할 수 있도록 시간이나 작품 수를 조정해 주세요."
            elif conditions.count == 1 and conditions.first_color and conditions.last_color:
                question = "시작과 끝에 다른 색상 조건을 적용하려면 작품을 두 점 이상 골라 주세요."
        elif request.intent == "save":
            if not memory.get("course"):
                question = "저장할 감상 코스를 먼저 만들어 주세요."
            elif not schedule.get("date"):
                question = "감상 날짜를 알려 주세요." if schedule.get("start_time") else "감상 날짜와 시작 시각을 알려 주세요."
            elif not schedule.get("start_time"):
                question = "시작 시각을 알려 주세요."
        elif request.intent == "artwork" and not (qid or conditions.subject or conditions.artist or request.searches):
            question = "어떤 작품이나 작가가 궁금한가요?"
        return {"request": request, "conditions": conditions, "schedule": schedule,
                "action": request.intent, "qid": qid[0].upper() if qid else "", "clarification": question or "",
                "unavailable": unavailable or ""}

    def plan(state):
        step = state.get("attempt", -1) + 1
        conditions = state["conditions"]
        searches = state.get("searches") or search_options(conditions, state["request"].searches)
        if state["qid"]:
            names = ["artwork_context"]
            conditional = []
        else:
            names = ["search_artworks", "artwork_details"]
            conditional = ["artwork_context"]
        indexed = []
        if step:
            indexed = color_candidates(palette_index, endpoints(conditions), state["missing"], state["candidates"], conditions)
            emit("agent.replan", number=step, missing=state["missing"], next_search=searches[step], indexed=indexed)
        emit("agent.plan", tools=names, conditional_tools=conditional,
             search=searches[step] if not state["qid"] else None, indexed=indexed)
        return {"attempt": step, "searches": searches, "tool_names": names + conditional, "indexed_ids": indexed}

    def retrieve(state):
        if state["qid"]:
            result = tool("artwork_context", qid=state["qid"])
            return {"context": result.get("data", {}), "candidates": {}}
        museum, term = state["searches"][state["attempt"]]
        conditions = state["conditions"]
        date_filter = {"catalog_date": conditions.catalog_date} if conditions.catalog_date else {}
        result = tool("search_artworks", query=term, museum=museum, limit=8 if conditions.period else 5, **date_filter)
        data = result.get("data", {})
        for skipped in data.get("skipped", []):
            errors.append(f"{museum.upper()} {skipped['id']} · {skipped['message']}")
        discovered = [(hit["museum"], hit["id"]) for hit in data.get("items", [])]
        candidates = dict(state.get("candidates", {}))
        wants_palette = conditions.first_color or conditions.last_color
        for key in dict.fromkeys([*state["indexed_ids"], *discovered]):
            if key in candidates:
                continue
            outcome = tool("artwork_details", museum=key[0], id=key[1])
            if outcome["ok"]:
                candidates[key] = outcome["data"]
        if state["action"] == "course" and (wants_palette or conditions.public_image):
            ready = [work for work in candidates.values() if not unsuitable(work, conditions)]
            needs_palette = wants_palette and not choose(ready, conditions)[0]
            needs_media = {
                key: work for key, work in candidates.items()
                if not unsuitable(work, conditions, check_image=False)
                and (needs_palette and not work.get("palette")
                     or conditions.public_image and not (work.get("public") and work.get("image")))
            }
            prepare_many(needs_media.values())
            candidates.update({key: prepared[key] for key in needs_media})
        return {"candidates": candidates}

    def present(work, state, minutes=None, color=None):
        work = prepare(work)
        context = None
        if work.get("wikidata") and "artwork_context" in state["tool_names"]:
            context = tool("artwork_context", qid=work["wikidata"]).get("data")
        return Work.model_validate({**work, "minutes": minutes, "color": color,
                                    "context": context}).model_dump(mode="json")

    def evaluate(state):
        conditions = state["conditions"]
        eligible, excluded = [], []
        for work in state["candidates"].values():
            reason = unsuitable(work, conditions)
            if reason:
                excluded.append(f"{work.get('title') or work['id']} · {reason}")
            else:
                eligible.append(work)
        if state["action"] == "artwork":
            prepare_many(eligible[:3])
            works = [present(work, state) for work in eligible[:3]]
            return {"works": works, "exclusions": excluded,
                    "missing": [] if works or state.get("context") else ["작품 정보"]}
        eligible.sort(key=lambda work: not (work.get("image") and work.get("image_source")))
        selected, missing, best = choose(eligible, conditions)
        works = []
        if selected:
            alternatives = list(eligible)
            trial = selected
            while trial:
                prepare_many(work for work, _ in trial)
                unavailable = {(work["museum"], work["id"]) for work, _ in trial if not prepare(work).get("image")}
                if not unavailable:
                    selected = trial
                    break
                if conditions.public_image:
                    excluded.extend(f"{work['title']} · 공개 이미지를 확인할 수 없습니다."
                                    for work, _ in trial if (work["museum"], work["id"]) in unavailable)
                alternatives = [work for work in alternatives if (work["museum"], work["id"]) not in unavailable]
                trial, remaining, observed = choose(alternatives, conditions)
                if not trial and conditions.public_image:
                    selected, missing, best = [], remaining, observed
            quotient, remainder = divmod(conditions.minutes, conditions.count)
            works = [present(work, state, quotient + (index < remainder), color)
                     for index, (work, color) in enumerate(selected)]
        selected_keys = {(work["museum"], work["id"]) for work, _ in selected}
        for name, target, minimum in endpoints(conditions):
            if not target:
                continue
            for work in eligible:
                if (work["museum"], work["id"]) in selected_keys:
                    continue
                evidence = match_color(work.get("palette"), target)
                if evidence is None:
                    excluded.append(f"{work['title']} · {name} 색상 근거 미확인")
                elif evidence["percent"] < minimum:
                    excluded.append(f"{work['title']} · {name} 색상 {evidence['percent']}% / 기준 {minimum}% 미달")
        emit("agent.assessed", candidates=len(eligible), selected=len(works), missing=missing, best=best)
        return {"works": works, "exclusions": excluded, "missing": missing, "best": best}

    def respond(state):
        outcome = {"status": "complete", "exclusions": list(dict.fromkeys([*state.get("exclusions", []), *errors]))}
        if state["unavailable"]:
            return {**outcome, "status": "partial", "reply": state["unavailable"]}
        if state["clarification"]:
            return {**outcome, "status": "clarification", "reply": state["clarification"]}
        if state["action"] == "conversation":
            return {**outcome, "reply": "안녕하세요. 감상할 작품 수, 시간, 시작과 끝의 색을 알려 주시면 코스를 만들 수 있어요."}
        if state["action"] == "save":
            return {**outcome, "course": with_color_checks(state["memory"]["course"]), "reply": "감상 날짜와 시각을 확인했어요. 코스 저장 버튼을 눌러 주세요."}
        if state.get("missing"):
            summary = " · ".join(f"{name} 최대 {value}%" for name, value in state.get("best", {}).items())
            artist = state["conditions"].artist
            if state["conditions"].period and state["action"] == "course":
                label, start, end = period_range(state["conditions"].period)
                return {**outcome, "status": "partial", "reply": f"{label}({start}–{end}년) 작품으로 요청하신 코스를 구성할 수 없어요. "
                        + "충족하지 못한 조건은 " + ", ".join(state["missing"]) + "입니다."
                        + (f" 확인된 색상 비율은 {summary}입니다." if summary else "")}
            scope = f"{artist}의 작품 중에서" if artist else "확인한 작품에서"
            return {**outcome, "status": "partial", "reply": f"{scope} 다음 조건을 채우지 못했어요. "
                    + ", ".join(state["missing"]) + (f". 확인한 비율은 {summary}입니다." if summary else ".")
                    + (" 감상 조건을 조정해 주시겠어요?" if state["action"] == "course" else "")}
        if state["action"] == "artwork":
            return {**outcome, "reply": "작품과 출처를 확인했어요."}
        count, minutes = state["conditions"].count, state["conditions"].minutes
        course = {"id": str(uuid4()), "title": f"명화 감상 코스 · {count}점", "minutes": minutes, "works": state["works"]}
        description = f"명화 {count}점을 {minutes}분 동안 감상하는 코스를 만들었어요."
        if state["conditions"].period:
            label, start, end = period_range(state["conditions"].period)
            description = f"{label}({start}–{end}년) 명화 {count}점을 {minutes}분 동안 감상하는 코스를 만들었어요."
        return {**outcome, "course": with_color_checks(course), "reply": description}

    def respond_with_catalog(state):
        answer = respond(state)
        if "attempt" in state and not state["qid"]:
            notice = catalog_notice(state["conditions"].catalog_date)
            if notice:
                answer["reply"] = f"{notice} {answer['reply']}"
            if answer["status"] == "partial" and state["attempt"] == MAX_REPLANS:
                answer["reply"] += f" 후보 검색을 최대 {MAX_REPLANS}회 다시 진행했어요."
        return answer

    def track(stage, worker):
        def invoke(state):
            emit("stage.started", stage=stage)
            try:
                data = worker(state)
            except Exception:
                emit("stage.finished", stage=stage, ok=False)
                raise
            emit("stage.finished", stage=stage, ok=True)
            return data
        return invoke

    graph = StateGraph(State)
    for name, worker in (("analyze", analyze), ("plan", plan), ("retrieve", retrieve), ("evaluate", evaluate), ("respond", respond_with_catalog)):
        graph.add_node(name, track(name, worker))
    graph.add_edge(START, "analyze")
    graph.add_conditional_edges("analyze", lambda state: "respond" if state["clarification"] or state["unavailable"] or state["action"] in {"save", "conversation"} else "plan")
    graph.add_edge("plan", "retrieve")
    graph.add_edge("retrieve", "evaluate")
    graph.add_conditional_edges("evaluate", lambda state: "plan" if not state["qid"] and state["missing"]
                                and state["attempt"] + 1 < len(state["searches"]) else "respond")
    graph.add_edge("respond", END)
    return graph.compile()
