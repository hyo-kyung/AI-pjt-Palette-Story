"""경로와 실행 설정을 한곳에 모은다."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

SRC_DIR = Path(__file__).resolve().parent
BASE_DIR = SRC_DIR.parent

load_dotenv(SRC_DIR / ".env")

# 색인 경로
# Windows에서 chromadb는 한글 등 비ASCII 경로에 벡터 파일(HNSW)을 쓰지 못한다.
# 파일이 안 생겨도 색인은 성공한 것처럼 끝나고, 약 1,000건을 넘는 순간 검색이 실패한다.
# 프로젝트 경로에 한글이 있으면 .env의 INDEX_DIR에 영문 경로를 지정한다.
INDEX_DIR = Path(os.getenv("INDEX_DIR") or BASE_DIR / "resources" / "indexes")

# Wikipedia 청킹
# 위키 문서는 문단 하나에 사실이 흩어져 있어 청크가 너무 짧으면 맥락이 잘린다.
WIKI_CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "1000"))
WIKI_CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "200"))

# Wikipedia 수집
SEARCH_LIMIT = int(os.getenv("SEARCH_LIMIT", "8"))    # 키워드당 확인할 검색 결과 수

# 명화 도메인 설정
ARTWORKS_PATH = BASE_DIR / "data" / "artworks.json"

ARTWORK_COLLECTION = "artwork_meta"
ARTWORK_WIKI_COLLECTION = "artwork_wiki"

TOP_K_ARTWORK = 3
TOP_K_ARTWORK_WIKI = 10


# 명화 Wikipedia 원문 및 수집 이력
ARTWORK_WIKI_DIR = BASE_DIR / "resources" / "rag" / "artwork_wikipedia"
ARTWORK_WIKI_MANIFEST = (
    BASE_DIR / "resources" / "rag" / "artwork_wiki_manifest.json"
)

# 작품당 수집할 외부 문서 상한
ARTWORK_MAX_PAGES = 5