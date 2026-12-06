# 셀프체크리스트 항목별 증빙

엑셀의 증빙 열에는 파일명을 기입했다. 별도의 설명이 없는 파일은 이 문서와 같은 폴더에 있다. 고정 응답 시험은 외부 데이터가 바뀌어도 같은 기능을 재현하기 위한 시험이며, 실제 API 요청 파일과 화면 캡처를 함께 제출한다.

[1~12번 Tool·Agent 실행 결과 화면](01-12-api-results.png) · [14~20번 로그·계획 실행 결과 화면](14-20-api-results.png) · [대표 시나리오 결과 화면](23-scenario-results.png)

| 체크리스트 번호 | 파일 | 확인 내용 |
|---|---|---|
| 1 | [Tool 등록과 실패 응답](01-tool-contract.json), [실제 공개 API](01-live-public-tools.json) | 등록 스키마와 세 Tool의 실제 정상 응답, 잘못된 입력, 제공처 오류 |
| 2 | [조회 기준](02-search-criteria.json), [실제 공개 API](01-live-public-tools.json) | 기본값, 현재 카탈로그 대체 안내, 제목이 포함된 The Met 후보 5건 |
| 3·4·5 | [통과항목 API 응답](통과항목_API.json) | 번호를 다음 Tool에 전달, 보조 조회 성공·실패, 명시 조건과 누락 조건 |
| 6 | [실행 로그](../runs.json), [Agent 코드](../../../app/agent.py) | controlled_responses의 normal 및 안녕, LangGraph 노드와 연결 |
| 7 | [실행 로그](../runs.json), [Tool 실패 화면](25-tool-failure.png) | controlled_responses.failure에서 한 건 실패한 뒤 코스 완성 |
| 8·9·11 | [통과항목 API 응답](통과항목_API.json) | 색·시간 계산, 재계획과 기존 반환 재사용, 조건을 일부 변경한 전후 비교 |
| 10 | [실행 로그](../runs.json), [최종 대표 검증](23-controlled-scenarios.json) | 재계획 3회 종료와 미충족 안내 |
| 12 | [실행 로그](../runs.json), [코스와 실행 과정](../course-and-log.png) | 작품, 판정 근거, 조회 결과, 제외 사유 |
| 13 | 해당없음 | 명화 감상 도메인 |
| 14·15 | [통과항목 API 응답](통과항목_API.json) | 세션별 원본 이벤트 대조와 구독자 없는 실행 |
| 16 | [로깅 코드](../../../app/storage.py), [실행 로그](../runs.json) | 이벤트 저장 경로와 저장된 실행 예시 |
| 17·18 | [통과항목 API 응답](통과항목_API.json) | 원본 대조, 저장 장애 격리, 로그 목록·상세·삭제 및 수정 요청 405 |
| 19 | [통과항목 API 응답](통과항목_API.json), [계획 겹침 안내](19-plan-overlap.png) | 계획 두 건 저장, 겹침 반환, 목록·상세 필드 |
| 20 | [통과항목 API 응답](통과항목_API.json), [계획 수정](21-plans-network.png), [계획 삭제 후](20-plan-deleted.png) | 작품 시간을 수정하고 삭제한 결과가 화면에 반영 |
| 21 | [Swagger 경로](21-openapi-paths.png), [스키마 목록](21-openapi-schemas.png), [대화 스키마](21-chat-schema.png), [대화](21-chat-network.png), [계획](21-plans-network.png), [명세 대조](21-api-comparison.json), [OpenAPI 원본](21-openapi.json), [Chrome 요청 기록](21-browser-network.json) | 14개 경로와 요청·응답 스키마, Chrome에서 실제 API 호출 |
| 22 | [처리 중](22-processing.png), [코스와 실행 과정](../course-and-log.png), [Tool 실패](25-tool-failure.png), [키 누락](25-missing-key.png) | 처리·재계획·오류 안내 |
| 23 | [대표 5종](23-controlled-scenarios.json), [실제 요청](23-live-scenarios.json), [처리 중](22-processing.png) | 기대·실제 비교, 최종 응답, 시간, 실행 이력 |
| 24 | [실행 로그](../runs.json) | live.monet.reply.events 전체 로그와 live.color.reply.events 재계획 |
| 25 | [키를 가린 검사](25-redacted-security.json), [누락 화면](25-missing-key.png), [Tool 실패](25-tool-failure.png) | 제출 폴더 기준 키 검사와 오류 화면 |
| 26 | [폴더와 README 출처 대조](26-project-structure.json), [README](../../../README.md) | 화면·서버·Agent·Tool 분리와 외부 API 이용 조건 |
| 27 | [제출 전 확인 결과](submission-check.md), [체크리스트 집계 화면](27-checklist-summary.png), 이 문서 | 필수 파일과 증빙의 위치 및 검증 결과 |
| 28~32 | 해당없음 | 선택하지 않은 심화 과제 |
