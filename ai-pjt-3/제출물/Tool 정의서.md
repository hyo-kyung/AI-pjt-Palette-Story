# Palette Story Tool 정의서

메인 Agent는 `app/museums.py`의 `TOOLS`에 이름으로 등록된 Tool을 실행한다. GMS에는 `tool_catalog()`에서 만든 이름, 설명, 입력·출력 JSON Schema를 넘긴다. [등록 스키마](../증빙자료/checklist/01-tool-contract.json)

## 외부 API Tool

| 이름 | 등록 설명 | 입력 | 성공 시 `data` |
|---|---|---|---|
| `search_artworks` | 작가·주제의 작품 후보를 찾거나 다른 소장처에서 후보를 보충한다. | `query` 필수 문자열(공백 제거 후 1자 이상), `museum` 선택 `aic\|met`(기본 `aic`), `limit` 선택 정수 1–20(기본 5), `catalog_date` 선택 날짜 문자열 `YYYY-MM-DD`(기본 `null`) | `items` 1건 이상의 후보 목록, `criteria` 조회 기준, `skipped` 작품명을 확인하지 못한 후보가 있을 때만 제공 |
| `artwork_details` | 검색 후보 ID의 작가, 공개 이미지, 색상 근거를 확인한다. | `museum` 필수 `aic\|met`, `id` 필수 문자열 `^[1-9][0-9]*$` | 아래의 작품 상세 필드 |
| `artwork_context` | 작품에 연결된 Q 번호로 작품 배경과 출처를 보충한다. | `qid` 필수 문자열 `^Q[1-9][0-9]*$` | `id` Q ID, `title`과 `description` 문자열 또는 `null`, `url` Wikidata 문서 주소 |

- 검색 후보는 `museum`, `id`, 비어 있지 않은 `title`로 구성된다. 시카고 미술관은 검색 응답에서 제목을 얻고, The Met은 검색 결과의 ID를 작품 상세와 대조해 제목을 채운다. 제목 확인에 실패한 후보는 별도로 `skipped[{id, message}]`에 기록한다.
- 검색의 `criteria`에는 `requested_date`와 `applied_basis`(`current_catalog`), `notice`(문자열 또는 `null`)가 있다. 날짜가 없으면 현재 공개 카탈로그가 기본이다. 과거·미래 날짜의 카탈로그 스냅샷을 제공받을 수 없으면 현재 공개 카탈로그의 조회일을 안내한다. 작품 제작 시기와 실제 감상 일정은 별도 조건이다.
- 작품 상세의 필수 필드는 `museum`, `id`, `title`, `url`이다. 제공처 제목을 확인할 수 없으면 `title`은 `null`이 될 수 있다. 확인 가능한 경우 `artist`, `year`, `year_start`, `year_end`, `department`, `origin`, `styles`, `kind`, `public`, `image`, `museum_image`, `wikidata`, `description`, `description_ko`, `palette`, `palette_source`, `image_source`를 반환한다. 팔레트는 `{hex, ratio}` 배열이며 `hex`는 `#RRGGBB`, `ratio`는 0~100 사이의 비율이다. 확인되지 않은 상세 값은 비어 있을 수 있다.
- 작품 배경은 Wikidata의 한국어 레이블과 설명을 우선한다. 확인된 텍스트가 영문에만 있으면 영문을 반환한다.

## 응답과 오류

정상 응답은 `{"ok": true, "data": {...}}`이고, 실패 응답은 `{"ok": false, "error": {"code": "...", "message": "..."}}`이다. 정의되지 않은 입력 필드는 허용하지 않는다.

| 실패 코드 | 조건 |
|---|---|
| `BAD_ARGUMENT` | 필수 인자 누락, 형식 불일치, 허용 범위 밖 값 |
| `NO_DATA` | 검색에서 확인 가능한 후보가 없거나 Wikidata에 표시할 이름과 설명이 없음 |
| `NOT_FOUND` | 작품·Wikidata 엔터티 없음 또는 제공처 ID 불일치 |
| `RATE_LIMIT` | 제공처 HTTP 429 |
| `UPSTREAM_ERROR` | 외부 통신 오류·기타 HTTP 오류·응답 형식 오류 |

세 Tool은 공개 미술관·Wikidata API에 접근한다. GMS 키는 GMS가 수행하는 자연어 분석·번역에 사용한다. 일정 저장·조회·수정·삭제와 로그 관리는 웹 화면이 호출하는 로컬 FastAPI 엔드포인트다. [API 명세](API%20명세서.md)

Tool을 확장할 때는 입력·출력 Pydantic 모델과 핸들러를 함께 정의하고 `TOOLS`에 등록한다. 실행 경로를 추가한 뒤 정상 호출과 예외 응답을 확인하고 등록 스키마를 갱신한다.
