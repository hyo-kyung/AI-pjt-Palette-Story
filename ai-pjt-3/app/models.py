"""Palette Story의 요청, 작품 및 감상 일정 형식."""

from datetime import date as CalendarDate, datetime, time
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

Museum = Literal["aic", "met"]
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
Minutes = Annotated[int, Field(ge=1, le=1440)]


def local_time(value):
    if value.tzinfo is not None:
        raise ValueError("한국 표준시로 날짜와 시간을 입력하세요.")
    return value


NaiveTime = Annotated[time, AfterValidator(local_time)]


def calendar_date_text(value):
    return CalendarDate.fromisoformat(value).isoformat()


CatalogDate = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$"), AfterValidator(calendar_date_text)]


class Conditions(BaseModel):
    minutes: Minutes | None = None
    count: int | None = Field(None, ge=1, le=20)
    first_color: Color | None = None
    last_color: Color | None = None
    first_ratio: float | None = Field(None, gt=0, le=100)
    last_ratio: float | None = Field(None, gt=0, le=100)
    museum: Museum | None = None
    catalog_date: CatalogDate | None = Field(None, description="미술관 소장 목록을 조회할 기준일. 감상 날짜와 별개다.")
    artist: Text | None = None
    subject: Text | None = None
    period: Text | None = Field(None, description="제작 시대나 제작 연도 범위. 르네상스는 Renaissance로 입력한다.")
    artwork_type: Text | None = None
    public_image: bool | None = Field(None, description="공개 이미지가 있는 작품을 요청하면 true, 언급이 없으면 null이다.")


class Interpretation(BaseModel):
    intent: Literal["course", "artwork", "save", "conversation"]
    follow_up: bool = False
    conditions: Conditions = Field(default_factory=Conditions, description="이번 메시지에 직접 나온 새 조건과 변경값만 입력한다.")
    unset: list[str] = Field(default_factory=list, description="사용자가 이번 메시지에서 명시적으로 해제한 조건만 입력한다.")
    date: CalendarDate | None = Field(None, description="요청에서 명시한 감상 날짜. 코스 생성, 변경, 저장에 모두 적용한다.")
    start_time: NaiveTime | None = Field(None, description="요청에서 명시한 한국 표준시 감상 시작 시각. 24시간제다.")
    searches: list[Text] = Field(default_factory=list, max_length=5)
    tools: list[Literal["search_artworks", "artwork_details", "artwork_context"]] = Field(default_factory=list)
    reason: str = Field(max_length=240)


class Message(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    session_id: UUID | None = None


class APIError(BaseModel):
    detail: str


class ArtworkDescription(BaseModel):
    description: str | None


class SaveCourse(BaseModel):
    session_id: UUID
    course_id: UUID
    date: CalendarDate = Field(le=CalendarDate(9999, 12, 29))
    start_time: NaiveTime


class EditCourse(BaseModel):
    title: Text | None = None
    date: CalendarDate | None = Field(None, le=CalendarDate(9999, 12, 29))
    start_time: NaiveTime | None = None
    durations: list[Minutes] | None = Field(None, min_length=1, max_length=20)


class ColorMatch(BaseModel):
    target: Color
    percent: float
    minimum: float
    source: str
    clusters: list[dict]


class ColorCheck(BaseModel):
    target: Color
    minimum: float
    percent: float | None
    applies: bool


class Work(BaseModel):
    museum: Museum
    id: str
    title: str
    artist: str | None = None
    year: str | None = None
    year_start: int | None = None
    year_end: int | None = None
    url: str | None = None
    image: str | None = None
    description: str | None = None
    description_ko: str | None = None
    image_source: str | None = None
    image_credit_url: str | None = None
    image_license: str | None = None
    palette: list[dict] | None = None
    palette_source: str | None = None
    color: ColorMatch | None = None
    color_checks: list[ColorCheck] = Field(default_factory=list)
    context: dict | None = None
    minutes: int | None = None


class Course(BaseModel):
    id: UUID
    title: str
    minutes: int
    works: list[Work]


class ScheduledCourse(Course):
    date: CalendarDate
    start_at: datetime
    end_at: datetime
    created_at: datetime


class PlanResult(BaseModel):
    plan: ScheduledCourse
    overlaps: list[ScheduledCourse]


class ExecutionEvent(BaseModel):
    run_id: UUID
    sequence: int
    event: str
    time: datetime
    data: dict


class ChatResult(BaseModel):
    session_id: UUID
    run_id: UUID
    status: Literal["complete", "clarification", "partial", "error"]
    intent: Literal["course", "artwork", "save", "conversation"] | None = None
    reply: str
    course: Course | None = None
    schedule: dict | None = None
    works: list[Work] = Field(default_factory=list)
    context: dict | None = None
    exclusions: list[str] = Field(default_factory=list)
    events: list[ExecutionEvent]


class RunLog(BaseModel):
    session_id: UUID
    events: list[ExecutionEvent]


class SessionLogSummary(BaseModel):
    session_id: UUID
    events: int
    updated_at: datetime
