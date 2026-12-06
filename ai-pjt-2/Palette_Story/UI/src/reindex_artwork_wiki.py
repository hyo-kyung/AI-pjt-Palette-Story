"""Rebuild artwork Wikipedia indexes from ALL cached JSON pages, without downloading.

python src/reindex_artwork_wiki.py --dry-run
python src/reindex_artwork_wiki.py
python src/reindex_artwork_wiki.py --replace  # also remove obsolete chunks
"""
import argparse
import json
from pathlib import Path

import config


def read_cached_pages(artwork_id="", directory=None):
    folder = Path(directory or config.ARTWORK_WIKI_DIR)
    pages = []
    for path in sorted(folder.glob("*.json")):
        try:
            page = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise ValueError(f"수집 문서 JSON을 읽을 수 없습니다: {path.name}") from exc
        if artwork_id and str(page.get("artwork_id", "")) != str(artwork_id):
            continue
        if not all(str(page.get(k, "")).strip() for k in ("artwork_id", "page_id", "title", "text", "url")):
            raise ValueError(f"수집 문서의 필수 필드가 없습니다: {path.name}")
        pages.append(page)
    return pages


def page_documents(page):
    from langchain_core.documents import Document
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    size, overlap = config.WIKI_CHUNK_SIZE, config.WIKI_CHUNK_OVERLAP
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError("청크 크기는 양수이고 중복 길이는 청크 크기보다 작아야 합니다.")
    splitter = RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=overlap)
    return [Document(page_content=text, metadata={
        "chunk_id": f"{page['artwork_id']}:{page['page_id']}:{i:03d}",
        "source_type": "wikipedia", "artwork_id": str(page["artwork_id"]),
        "related_artwork": page.get("related_artwork", ""),
        "title": page["title"], "source_url": page["url"],
        "page_id": str(page["page_id"]), "search_query": page.get("search_query", ""),
        "collected_at": page.get("collected_at", ""),
        "is_core_artwork": bool(page.get("is_core_artwork", False)),
    }) for i, text in enumerate(splitter.split_text(page["text"]))]


def index_documents(store, documents):
    import vector_store
    documents = list({d.metadata["chunk_id"]: d for d in documents}.values())
    ids = [d.metadata["chunk_id"] for d in documents]
    existing = vector_store.existing_ids(store, ids)
    fresh = [d for d in documents if d.metadata["chunk_id"] not in existing]
    for start in range(0, len(fresh), 50):
        batch = fresh[start:start + 50]
        store.add_documents(batch, ids=[d.metadata["chunk_id"] for d in batch])
    return len(fresh)


def reindex_cached_documents(artwork_id="", store=None, dry_run=False, replace=False, directory=None):
    pages = read_cached_pages(artwork_id, directory)
    # Validate all pages before opening or changing a collection.
    documents = [doc for page in pages for doc in page_documents(page)]
    result = {"pages": len(pages), "chunks": len(documents), "added": 0, "deleted": 0}
    if dry_run or not pages:
        return result
    if store is None:
        import vector_store
        store = vector_store.get_store(config.ARTWORK_WIKI_COLLECTION)
    if replace:
        previous = store.get(where={"artwork_id": str(artwork_id)}) if artwork_id else store.get()
        ids = previous.get("ids", [])
        if ids:
            store.delete(ids=ids)
            result["deleted"] = len(ids)
    result["added"] = index_documents(store, documents)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", default="", help="작품 ID (omit to rebuild every artwork)")
    parser.add_argument("--dry-run", action="store_true", help="원문/청크만 확인. DB/API 호출 없음")
    parser.add_argument("--replace", action="store_true", help="대상 색인을 새 청크 설정으로 재구성")
    args = parser.parse_args()
    result = reindex_cached_documents(args.id, dry_run=args.dry_run, replace=args.replace)
    print(f"[확인] 문서 {result['pages']}건 / 청크 {result['chunks']}개")
    print(f"[완료] 추가 {result['added']}개 / 교체 전 삭제 {result['deleted']}개")


if __name__ == "__main__":
    main()
