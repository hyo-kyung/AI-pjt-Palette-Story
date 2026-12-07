# Palette Story

명화의 색을 분석하고, 그 색으로 작품을 설명하고 감상 코스를 짜 주는 AI 서비스입니다.
SSAFY AI 프로젝트 2회차와 3회차에 걸쳐 같은 주제를 이어서 만들었습니다.
1인 프로젝트로 기획부터 구현·검증까지 진행했습니다.

<img src="ai-pjt-3/증빙자료/gallery-desktop.png" alt="Palette Story 첫 화면" width="100%">

| 회차 | 폴더 | 내용 | 주요 기술 |
| --- | --- | --- | --- |
| 2회차 | [ai-pjt-2](ai-pjt-2/) | 명화 검색, 색채 분석, Wikipedia 근거 기반 작품 해설 (RAG) | Python, Streamlit, LangChain, LangGraph, ChromaDB, K-Means |
| 3회차 | [ai-pjt-3](ai-pjt-3/) | 원하는 색과 시간에 맞춰 명화 감상 코스를 짜 주는 에이전트 | Python, FastAPI, LangGraph, SQLite |

두 프로젝트 모두 LLM은 SSAFY GMS로 연결했습니다.

## 2회차 · 색으로 만나는 미술관 (RAG)

- 명화 100점의 작품 정보와 이미지를 모으고 K-Means로 작품마다 대표색 5개와 비율을 분석했습니다.
- Wikipedia 문서를 수집해 청크로 나누고 ChromaDB에 색인했습니다. 답변에는 인용 번호와 원문 링크를 함께 표시합니다.
- 갤러리, 작품 상세, 색상표 검색, AI 큐레이터 화면을 Streamlit으로 만들었습니다.

<table>
  <tr>
    <td><img src="ai-pjt-2/Palette_Story/UI/docs/evidence/artwork_detail.png" alt="작품 상세와 색상표"></td>
    <td><img src="ai-pjt-2/Palette_Story/UI/docs/evidence/rag_sources.png" alt="큐레이터 답변과 출처"></td>
  </tr>
  <tr>
    <td align="center">작품 상세 · K-Means 색상표</td>
    <td align="center">큐레이터 답변 · 인용 번호와 원문 링크</td>
  </tr>
</table>

**답변 흐름**

```mermaid
flowchart TD
    Q[사용자 질문] --> M
    subgraph R [retrieve · ChromaDB 검색]
        direction TB
        M[작품 메타데이터] --> W1[작품 자체 Wikipedia 청크 우선]
        W1 --> W2[관련 Wikipedia 청크<br/>문서당 최대 2개]
        W2 --> C[K-Means 색채 분석 결과]
    end
    C --> G[generate<br/>GMS LLM]
    G --> A[답변 · 인용 번호 · 원문 링크]
```

**해결한 문제**

- 〈별이 빛나는 밤〉의 제작 배경을 물으면 작품 문서 대신 후기인상주의 같은 일반 문서가 인용됐습니다. 작품 문서가 DB에 17개 청크로 저장돼 있었지만 다른 문서와 유사도 순으로만 검색되고 있었습니다. 선택한 작품의 문서를 먼저 포함하도록 검색 순서를 바꾼 뒤 작품 문서가 인용되는 것을 확인했습니다.
- 화면에 보이는 한글 제목으로 검색하면 작품을 찾지 못했습니다. 한글 제목이 화면 표시에만 쓰이고 검색 데이터에는 빠져 있었기 때문입니다. 한글 제목과 원문 제목, 작가명을 함께 검색하도록 고쳤습니다.
- 같은 질문을 다시 해도 문서를 새로 검색해, 반복 질문(66.221초)이 첫 질문(46.457초)보다 오래 걸렸습니다. 처리를 마친 질문을 기록해 다시 수집하지 않도록 고친 뒤, 반복 질문은 검색 호출 0회로 17.183초가 걸렸습니다.

**검증**

오프라인 회귀 테스트 13개와 실제 API·DB를 쓰는 실행 검증을 나눠 기록했습니다. → [테스트 결과표](ai-pjt-2/Palette_Story/UI/docs/테스트_결과표.md)

회귀 테스트는 패키지를 설치한 뒤 API 키 없이 `ai-pjt-2/Palette_Story` 폴더에서 실행할 수 있습니다.

```powershell
python -B tests/test_requirements.py
```

## 3회차 · 색으로 짜는 명화 감상 코스 (Agent)

> "퇴근 후 15분 동안 볼 명화 감상 코스를 짜 줘. 작품 세 점을 고르고, 차분한 푸른색에서 시작해 따뜻한 노란색으로 끝나게 해 줘."

- 작품 검색, 상세 조회, 배경 정보 Tool 3개를 만들어 시카고 미술관·The Met·Wikidata API를 호출하고 LangGraph로 연결했습니다.
- 2회차에 분석한 색상 데이터를 다시 썼습니다. 100점 중 소장처와 작품 번호를 다시 맞춰 연결할 수 있는 작품은 76점이었습니다.
- 파랑·노랑 픽셀 비율이 기준(기본 20%)을 넘는 작품을 고르고, 후보가 부족하면 조건을 유지한 채 최대 세 번 더 검색합니다. 그래도 부족하면 어떤 조건을 채우지 못했는지 알려 줍니다.
- 마음에 든 코스는 날짜와 시작 시각을 정해 SQLite에 저장하고, 작품별 시간에 맞춰 넘어가는 감상 화면에서 볼 수 있습니다.
- 대화마다 어떤 Tool을 실행했고 왜 다시 검색했는지 실행 기록으로 남겼습니다.

**에이전트 흐름**

```mermaid
flowchart TD
    S[감상 요청] --> AN[analyze<br/>작품 수·시간·색 조건 파악]
    AN -->|조건 부족·인사·저장| RS[respond]
    AN -->|코스 요청| PL[plan<br/>검색 계획]
    PL --> RT[retrieve<br/>작품 검색 · 상세 조회 · 배경 정보]
    RT --> EV[evaluate<br/>색 비율 기준 확인]
    EV -->|후보 부족<br/>최대 3회 재검색| PL
    EV -->|충족 또는 상한 도달| RS
    RS --> O[코스 · 부족한 조건 안내]
    RT -.-> API[(시카고 미술관 · The Met · Wikidata)]
```

<table>
  <tr>
    <td><img src="ai-pjt-3/증빙자료/course-viewer.png" alt="감상 화면"></td>
    <td><img src="ai-pjt-3/증빙자료/checklist/23-scenario-results.png" alt="대표 시나리오 검증"></td>
  </tr>
  <tr>
    <td align="center">작품별 시간에 맞춰 넘어가는 감상 화면</td>
    <td align="center">대표 시나리오 검증 결과</td>
  </tr>
</table>

**결과**

- 실제 실행에서 파랑 20.72%인 〈카바송 해변〉으로 시작해 노랑 68.45%인 〈델포이 풍경〉으로 끝나는 15분 코스를 만들었습니다.
- 중복 상세 조회를 줄이고 색상 판단에 필요한 이미지만 분석해 15분 코스 생성 시간을 약 25초에서 약 18초로 줄였습니다.

## 폴더 안내

```
ai-pjt-2/
  README.md                  2회차 문서 목록
  Palette_Story/README.md    일차별 작업과 개발 회고
  Palette_Story/UI/src       소스 코드
  Palette_Story/UI/docs      요구사항 정의서, RAG 설계문서, 테스트 결과표, 증빙
  Palette_Story/tests        오프라인 회귀 테스트
ai-pjt-3/
  README.md                  일차별 회고
  app/                       FastAPI 서버, 에이전트, Tool
  static/, index.html        화면
  제출물/                     요구사항 정의서, API 명세서, Agent 설계 문서, Tool 정의서
  증빙자료/                   체크리스트 실행 결과
```

## 실행

- 2회차: [실행 안내](ai-pjt-2/Palette_Story/UI/docs/실행_안내.md)를 따라 `src/.env`에 GMS 키를 넣고 색인한 뒤 `python -m streamlit run src/artwork_app.py`로 실행합니다.
- 3회차: `ai-pjt-3` 폴더에서 아래 명령을 실행합니다. `.env`에 `GMS_API_KEY`를 넣어야 합니다.

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app.main:app
```

브라우저에서 http://127.0.0.1:8000 으로 접속합니다.

API 키, 가상환경, 로컬 DB는 저장소에 포함하지 않았습니다.

작품 이미지의 출처는 [작품별 출처 확인목록](ai-pjt-2/Palette_Story/UI/docs/작품별_출처_확인목록.md)에 정리했습니다. 100점 중 75점은 시카고 미술관, 25점은 각 소장 미술관 페이지를 출처로 기록했습니다.

## 관련 문서

- [2회차 개발 회고](ai-pjt-2/Palette_Story/README.md)
- [2회차 RAG 파이프라인 설계문서](ai-pjt-2/Palette_Story/UI/docs/RAG_파이프라인_설계문서.md)
- [3회차 회고](ai-pjt-3/README.md)
- [3회차 Agent 설계 문서](ai-pjt-3/제출물/Agent%20설계%20문서.md)
