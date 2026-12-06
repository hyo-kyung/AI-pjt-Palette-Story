
"""RAG 1 — 명화 메타데이터를 ChromaDB에 색인한다.

실행:
    python src/index_artworks.py
"""

from langchain_core.documents import Document

import config
import artworks
import vector_store


def build_documents():
    """명화 1점당 Document 1개 생성."""
    documents = []

    for artwork in artworks.load_artworks():
        documents.append(
            Document(
                page_content=artworks.to_text(artwork),
                metadata=artworks.to_metadata(artwork),
            )
        )

    return documents


def main():
    documents = build_documents()
    print(f"[로드] 명화 {len(documents)}점")

    store = vector_store.get_store(
        config.ARTWORK_COLLECTION
    )

    ids = [
        doc.metadata["chunk_id"]
        for doc in documents
    ]

    already = vector_store.existing_ids(store, ids)

    new_documents = [
        doc
        for doc in documents
        if doc.metadata["chunk_id"] not in already
    ]

    if not new_documents:
        print(
            "[완료] 이미 색인되어 있습니다. "
            f"(총 {vector_store.count(store)}건)"
        )
        return

    print(f"[색인] {len(new_documents)}건 임베딩 중...")

    batch_size = 50

    for start in range(0, len(new_documents), batch_size):
        batch = new_documents[start:start + batch_size]

        store.add_documents(
            batch,
            ids=[
                doc.metadata["chunk_id"]
                for doc in batch
            ],
        )

        print(
            f"      {min(start + batch_size, len(new_documents))}"
            f"/{len(new_documents)}"
        )

    print(
        f"[완료] 총 {vector_store.count(store)}건 색인"
    )


if __name__ == "__main__":
    main()
