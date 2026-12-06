"""Palette Story의 웹 화면과 FastAPI 진입점."""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .agent import Interpreter, MissingKey, ModelUnavailable, make_graph, with_color_checks
from .artwork_images import ArtworkImages
from .collection import COLLECTION, PALETTES, local_work
from .descriptions import translate_artwork_description
from .models import (APIError, ArtworkDescription, ChatResult, Course, EditCourse, Message, Museum, PlanResult,
                     RunLog, SaveCourse, ScheduledCourse, SessionLogSummary, Work)
from .museums import TOOLS, catalog_request
from .storage import LoggingAgent, Run, StaleSession, Store

ROOT = Path(__file__).resolve().parents[1]
PAGES = Path(__file__).with_name("pages")
VALIDATION_RESPONSE = {422: {"model": APIError, "description": "요청 형식 또는 값 오류"}}
RESOURCE_RESPONSES = {404: {"model": APIError, "description": "요청한 리소스 없음"}, **VALIDATION_RESPONSE}
load_dotenv(ROOT / ".env")


def create_app(database=None, interpreter=None, registry=TOOLS, prepare_work=None, palette_index=PALETTES):
    database = database or os.getenv("PALETTE_STORY_DB") or ROOT / "palette_story.db"
    interpreter = interpreter or Interpreter()

    @asynccontextmanager
    async def setup(app):
        app.state.store = Store(database)
        app.state.images = ArtworkImages(app.state.store)
        app.state.logs = LoggingAgent(app.state.store)
        app.state.subscribers = [app.state.logs.receive]
        yield

    app = FastAPI(title="Palette Story", description="색과 시간으로 만드는 명화 감상 코스", lifespan=setup)
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    def restore_course(course):
        def restore(work):
            if "image_source" in work:
                korean = work.get("description_ko") or local_work(work["museum"], work["id"]).get("description_ko")
                return {**work, "description_ko": korean}
            if local_work(work["museum"], work["id"]):
                return app.state.images.prepare(work)
            lookup = registry["artwork_details"].call({"museum": work["museum"], "id": work["id"]})
            if lookup["ok"]:
                enrich = prepare_work or app.state.images.prepare
                prepared = enrich({**work, **lookup["data"]})
                return {**prepared, "title": work["title"]}
            return work

        return with_color_checks({**course, "works": [restore(work) for work in course["works"]]})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": "요청 형식과 필수 값을 확인해 주세요."})

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/gallery", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/index.html", response_class=HTMLResponse, include_in_schema=False)
    def index():
        preview = (ROOT / "index.html").read_text(encoding="utf-8")
        panels = []
        for tab in ("planner", "plans", "logs"):
            content = (PAGES / f"{tab}.html").read_text(encoding="utf-8")
            panels.append(f'<div id="panel-{tab}" role="tabpanel" aria-labelledby="tab-{tab}" tabindex="0" hidden>\n{content}</div>')
        panels.append((PAGES / "viewer.html").read_text(encoding="utf-8"))
        return preview.replace("<!-- additional-tab-panels -->", "\n".join(panels), 1)

    @app.get("/planner", include_in_schema=False)
    @app.get("/plans", include_in_schema=False)
    @app.get("/logs", include_in_schema=False)
    def legacy_tab(request: Request):
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(f"/{query}#{request.url.path.lstrip('/')}")

    @app.post("/api/chat", response_model=ChatResult, tags=["감상 코스"], responses=VALIDATION_RESPONSE)
    def talk(message: Message):
        sid = str(message.session_id or uuid4())
        store = app.state.store
        revision, memory = store.session(sid)
        run = Run(sid, app.state.subscribers)
        run.publish("run.started")
        began = perf_counter()
        try:
            graph = make_graph(interpreter, run.publish, registry, prepare_work or app.state.images.prepare, palette_index)
            with catalog_request():
                result = graph.invoke({"message": message.message, "memory": memory})
            updated = {**memory, "intent": result["action"], "reply": result["reply"]}
            if result["action"] == "course":
                updated["conditions"] = result["conditions"].model_dump(exclude_none=True)
                updated["schedule"] = result["schedule"]
            if result.get("course"):
                updated["course"] = result["course"]
            if result.get("course") or result["action"] == "save":
                updated["course_schedule"] = result["schedule"]
            store.save_session(sid, revision, updated)
        except MissingKey:
            result = {"status": "error", "reply": ".env에 GMS_API_KEY를 설정한 뒤 다시 요청해 주세요."}
            run.publish("run.error", code="GMS_KEY_MISSING", message=result["reply"])
        except ModelUnavailable:
            result = {"status": "error", "reply": "GMS 응답을 읽을 수 없어요. 키와 모델 설정을 확인해 주세요."}
            run.publish("run.error", code="GMS_UNAVAILABLE", message=result["reply"])
        except StaleSession:
            result = {"status": "error", "reply": "같은 대화의 다른 요청이 먼저 처리됐어요. 다시 보내 주세요."}
            run.publish("run.error", code="SESSION_CHANGED", message=result["reply"])
        run.publish("run.finished", status=result["status"], ms=round((perf_counter() - began) * 1000))
        return {"run_id": run.id, "session_id": sid, "status": result["status"], "intent": result.get("action"), "reply": result["reply"],
                "course": result.get("course"), "schedule": result.get("schedule"), "events": run.events,
                "works": result.get("works", []) if result.get("action") == "artwork" else [],
                "context": result.get("context") or None, "exclusions": result.get("exclusions", [])}

    @app.get("/api/chat/{session_id}/course", response_model=Course, tags=["감상 코스"], responses=RESOURCE_RESPONSES)
    def current_course(session_id: UUID):
        _, memory = app.state.store.session(str(session_id))
        course = memory.get("course")
        if not course:
            raise HTTPException(404, "완성된 감상 코스를 찾지 못했습니다.")
        return restore_course(course)

    @app.get("/api/artworks", response_model=list[Work], response_model_exclude_unset=True, tags=["작품"])
    def collection_cards():
        cards = []
        for key, work in COLLECTION.items():
            museum, number = key.split(":", 1)
            fields = {name: work[name] for name in ("title", "artist", "year", "url", "image")}
            cards.append({"museum": museum, "id": number, **fields, "palette": PALETTES[key]["palette"]})
        return cards

    @app.get("/api/artworks/{museum}/{number}", response_model=Work, tags=["작품"], responses=RESOURCE_RESPONSES)
    def collection_work(museum: Museum, number: str):
        work = local_work(museum, number)
        if not work:
            raise HTTPException(404, "컬렉션에서 작품을 찾지 못했습니다.")
        return {"id": number, "museum": museum, **work}

    @app.get("/api/artworks/{museum}/{number}/description", response_model=ArtworkDescription,
             tags=["작품"], responses=RESOURCE_RESPONSES)
    def artwork_description(museum: Museum, number: str) -> dict[str, str | None]:
        work = local_work(museum, number)
        if not work:
            result = registry["artwork_details"].call({"museum": museum, "id": number})
            if not result["ok"]:
                raise HTTPException(404, "작품 설명을 찾지 못했습니다.")
            work = result["data"]
        if work.get("description_ko"):
            return {"description": work["description_ko"]}
        original = work.get("description")
        if not original:
            media = app.state.store.artwork_media(f"{museum}:{number}") or {}
            original = media.get("wiki_description")
        if not original and work.get("wikidata"):
            context = registry["artwork_context"].call({"qid": work["wikidata"]})
            original = context.get("data", {}).get("description")
        return {"description": translate_artwork_description(work["title"], original)}

    @app.get("/api/artworks/{museum}/{number}/image", tags=["작품"],
             responses={200: {"content": {"image/jpeg": {}}}, **RESOURCE_RESPONSES}, response_class=Response)
    def artwork_image(museum: Museum, number: str):
        jpeg = app.state.store.artwork_jpeg(f"{museum}:{number}")
        if jpeg is None:
            raise HTTPException(404, "표시할 수 있는 공개 이미지가 없습니다.")
        return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/api/plans", response_model=list[ScheduledCourse], tags=["감상 일정"])
    def plans():
        return app.state.store.all_plans()

    @app.post("/api/plans", response_model=PlanResult, status_code=201, tags=["감상 일정"], responses=RESOURCE_RESPONSES)
    def save_plan(body: SaveCourse):
        store = app.state.store
        _, memory = store.session(str(body.session_id))
        course = memory.get("course")
        if not course or course["id"] != str(body.course_id):
            raise HTTPException(404, "저장할 수 있는 현재 감상 코스를 찾지 못했습니다.")
        return store.add_plan(course, body.date, body.start_time)

    @app.get("/api/plans/{plan_id}", response_model=ScheduledCourse, tags=["감상 일정"], responses=RESOURCE_RESPONSES)
    def plan_detail(plan_id: UUID):
        result = app.state.store.get_plan(str(plan_id))
        if result is None:
            raise HTTPException(404, "감상 일정을 찾지 못했습니다.")
        return restore_course(result)

    @app.patch("/api/plans/{plan_id}", response_model=PlanResult, tags=["감상 일정"], responses=RESOURCE_RESPONSES)
    def update_plan(plan_id: UUID, body: EditCourse):
        try:
            result = app.state.store.edit_plan(str(plan_id), body)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if result is None:
            raise HTTPException(404, "감상 일정을 찾지 못했습니다.")
        return result

    @app.delete("/api/plans/{plan_id}", status_code=204, tags=["감상 일정"], responses=RESOURCE_RESPONSES)
    def delete_plan(plan_id: UUID):
        if not app.state.store.delete_plan(str(plan_id)):
            raise HTTPException(404, "감상 일정을 찾지 못했습니다.")
        return Response(status_code=204)

    @app.get("/api/logs", response_model=list[SessionLogSummary], tags=["실행 로그"])
    def sessions():
        return app.state.logs.list_sessions()

    @app.get("/api/logs/{session_id}", response_model=RunLog, tags=["실행 로그"], responses=RESOURCE_RESPONSES)
    def session_log(session_id: UUID):
        events = app.state.logs.read(str(session_id))
        if not events:
            raise HTTPException(404, "세션 실행 로그를 찾지 못했습니다.")
        return {"session_id": session_id, "events": events}

    @app.delete("/api/logs/{session_id}", status_code=204, tags=["실행 로그"], responses=RESOURCE_RESPONSES)
    def delete_log(session_id: UUID):
        if not app.state.logs.delete(str(session_id)):
            raise HTTPException(404, "세션 실행 로그를 찾지 못했습니다.")
        return Response(status_code=204)

    return app


app = create_app()
