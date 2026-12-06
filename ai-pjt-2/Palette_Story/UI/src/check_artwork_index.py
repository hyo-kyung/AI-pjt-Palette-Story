
import artworks
import config
import vector_store

def main():
    store = vector_store.get_store(
        config.ARTWORK_COLLECTION
    )

    result = store.get()
    indexed_ids = set(result["ids"])

    current_ids = {
        f"artworks.json:{artwork['artwork_id']}"
        for artwork in artworks.load_artworks()
    }

    matched = indexed_ids & current_ids
    obsolete = indexed_ids - current_ids
    missing = current_ids - indexed_ids

    print("===== ChromaDB 작품 색인 검사 =====")
    print(f"현재 JSON 작품 수: {len(current_ids)}")
    print(f"ChromaDB 색인 수: {len(indexed_ids)}")
    print(f"일치하는 작품 수: {len(matched)}")
    print(f"삭제 대상 색인 수: {len(obsolete)}")
    print(f"추가 대상 색인 수: {len(missing)}")

    print("\n===== 삭제 대상 ID =====")
    for artwork_id in sorted(obsolete):
        print(artwork_id)

    print("\n===== 추가 대상 ID =====")
    for artwork_id in sorted(missing):
        print(artwork_id)


if __name__ == "__main__":
    main()
