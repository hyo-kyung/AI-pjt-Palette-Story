# Palette Story FastAPI 명세서

서버 기본 주소는 `http://127.0.0.1:8000`이다. 실행 중인 서버의 [Swagger UI](http://127.0.0.1:8000/docs)와 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)에서 각 경로의 Pydantic 모델, 필수 필드, 기본값을 확인할 수 있다.

## 경로와 모델

| 경로 | 입력 | 성공 | 실패 |
|---|---|---|---|
| `POST /api/chat` | `Message` | 200 · `ChatResult` | 422 |
| `GET /api/chat/{session_id}/course` | 세션 UUID | 200 · `Course` | 404, 422 |
| `GET /api/artworks` | 없음 | 200 · `Work[]`(컬렉션 카드 필드) | |
| `GET /api/artworks/{museum}/{number}` | 소장처 `aic\|met`, 작품 ID 문자열 | 200 · `Work` | 404, 422 |
| `GET /api/artworks/{museum}/{number}/description` | 소장처, 작품 ID 문자열 | 200 · `ArtworkDescription` | 404, 422 |
| `GET /api/artworks/{museum}/{number}/image` | 소장처, 작품 ID 문자열 | 200 · `image/jpeg` | 404, 422 |
| `GET /api/plans` | 없음 | 200 · `ScheduledCourse[]` | |
| `POST /api/plans` | `SaveCourse` | 201 · `PlanResult` | 404, 422 |
| `GET /api/plans/{plan_id}` | 계획 UUID | 200 · `ScheduledCourse` | 404, 422 |
| `PATCH /api/plans/{plan_id}` | 계획 UUID와 `EditCourse` | 200 · `PlanResult` | 404, 422 |
| `DELETE /api/plans/{plan_id}` | 계획 UUID | 204 · 빈 본문 | 404, 422 |
| `GET /api/logs` | 없음 | 200 · `SessionLogSummary[]` | |
| `GET /api/logs/{session_id}` | 세션 UUID | 200 · `RunLog` | 404, 422 |
| `DELETE /api/logs/{session_id}` | 세션 UUID | 204 · 빈 본문 | 404, 422 |

## 요청 본문

| 모델 | 필수 필드 | 선택 필드 및 제약 |
|---|---|---|
| `Message` | `message` 문자열(공백 제거 후 1~2,000자) | `session_id` UUID 또는 `null`. 생략 시 새 세션 |
| `SaveCourse` | `session_id`·`course_id` UUID, `date` 날짜, `start_time` 시각 | 날짜 `YYYY-MM-DD`(9999-12-29 이하), 시각 `HH:MM[:SS]` 한국 표준시. 기존 세션의 현재 코스를 저장 |
| `EditCourse` | 없음 | `title` 문자열(공백 제거 후 1~180자), `date`, `start_time`, `durations` 정수 배열. 작품마다 1~1,440분이며 작품 수와 길이가 같고 합계가 1,440분 이하여야 함 |

## 응답 본문

| 모델 | 필드 |
|---|---|
| `ChatResult` | UUID `session_id`, `run_id`. `status`는 `complete\|clarification\|partial\|error`. `intent`는 `course\|artwork\|save\|conversation` 또는 `null`. 문자열 `reply`, `course` 또는 `null`, `schedule`(감상 날짜 `date`와 시작 시각 `start_time`을 확인한 경우), `works`, `context`, `exclusions`, `events` |
| `Course` | UUID `id`, 문자열 `title`, 정수 `minutes`, `Work[]`인 `works` |
| `Work` | `museum`, `id`, `title` 필수. 작가·연도, 작품·이미지 링크, 설명, 이미지 출처·라이선스, `palette`, `color`, `color_checks`, `context`, 배정 `minutes`는 확인 범위에 따라 제공 |
| `ArtworkDescription` | `description` 문자열 또는 `null` |
| `ScheduledCourse` | `Course`의 필드와 날짜 `date`, 시작 `start_at`, 종료 `end_at`, 생성 일시 `created_at`. 시각은 시간대가 포함된 ISO 8601 |
| `PlanResult` | 저장·수정한 `plan`과, 겹친 `ScheduledCourse[]`인 `overlaps` |
| `SessionLogSummary` | UUID `session_id`, 이벤트 수 `events`, 일시 `updated_at` |
| `RunLog` | UUID `session_id`, 발생 순서의 `ExecutionEvent[]`인 `events` |
| `ExecutionEvent` | UUID `run_id`, 정수 `sequence`, 문자열 `event`, 일시 `time`, 이벤트별 객체 `data` |
| `APIError` | 문자열 `detail`. 404는 리소스 없음, 422는 요청 형식 또는 값 오류 |

기간·작가·색상 조건 미충족과 GMS 오류는 `ChatResult.status`와 사용자 안내 `reply`를 포함한 HTTP 200으로 반환한다. 저장 일정이 겹치면 `overlaps`로 알리고 저장을 완료한다. 로그를 수정하는 경로는 제공하지 않는다.
