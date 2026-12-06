
"""명화 메타데이터 로드 및 색인용 텍스트 생성."""

import json
from functools import lru_cache

import config


@lru_cache(maxsize=1)
def load_artworks():
    if not config.ARTWORKS_PATH.exists():
        raise FileNotFoundError(
            "artworks.json이 없습니다. "
            "먼저 collect_artworks.py를 실행하세요."
        )

    with config.ARTWORKS_PATH.open(encoding="utf-8") as file:
        return tuple(json.load(file))


def label(artwork):
    title = artwork["title"]
    year = artwork.get("date_display") or artwork.get("year")
    return f"{title} ({year})" if year else title


def find_artwork(artwork_id):
    for artwork in load_artworks():
        if artwork["artwork_id"] == str(artwork_id):
            return artwork
    return None


def to_text(artwork):
    """ChromaDB 임베딩에 사용할 텍스트."""
    lines = [
        f"작품명: {artwork['title']}",
        f"작가: {artwork.get('artist', '')}",
        f"제작 시기: {artwork.get('date_display', '')}",
        f"재료: {artwork.get('medium', '')}",
        f"미술 양식: {artwork.get('style', '')}",
        f"작품 유형: {artwork.get('artwork_type', '')}",
        f"소장 미술관: {artwork.get('museum', '')}",
        f"작품 설명: {artwork.get('description', '')}",
    ]
    return "\n".join(lines)


def to_metadata(artwork):
    """ChromaDB 메타데이터."""
    return {
        "chunk_id": f"artworks.json:{artwork['artwork_id']}",
        "source_type": "artwork_meta",
        "artwork_id": artwork["artwork_id"],
        "title": artwork["title"],
        "artist": artwork.get("artist", ""),
        "year": artwork.get("year") or 0,
        "style": artwork.get("style", ""),
        "medium": artwork.get("medium", ""),
        "source_url": artwork.get("source_url", ""),
    }


def image_url(artwork: dict, width: int = 843) -> str:
    """시카고 미술관 IIIF 이미지 URL 생성."""

    image_id = artwork.get("image_id")

    if not image_id:
        return ""

    return (
        f"https://www.artic.edu/iiif/2/"
        f"{image_id}/full/{width},/0/default.jpg"
    )