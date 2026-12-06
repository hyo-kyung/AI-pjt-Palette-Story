
"""Art Institute of Chicago에서 회화 작품을 수집한다.

실행:
    python src/collect_artworks.py --target 100
"""

import argparse
import json
import time

import requests

import config

API_URL = "https://api.artic.edu/api/v1/artworks"

FIELDS = ",".join([
    "id",
    "title",
    "artist_title",
    "date_display",
    "date_start",
    "medium_display",
    "artwork_type_title",
    "style_title",
    "image_id",
    "is_public_domain",
    "description",
    "short_description",
])

def fetch_page(session, page):
    """API 페이지 조회. 일시적인 오류는 재시도한다."""
    for attempt in range(5):
        try:
            response = session.get(
                API_URL,
                params={
                    "page": page,
                    "limit": 100,
                    "fields": FIELDS,
                },
                timeout=30,
            )

            if response.status_code in (429, 500, 502, 503, 504):
                wait = 2 ** attempt
                print(f"재시도: {wait}초 대기")
                time.sleep(wait)
                continue

            response.raise_for_status()
            return response.json().get("data", [])

        except requests.RequestException as error:
            if attempt == 4:
                raise
            print(f"요청 오류: {error}")
            time.sleep(2 ** attempt)

    raise RuntimeError(f"{page}페이지 조회 실패")


def to_artwork(item):
    """API 응답을 명화 프로젝트 형식으로 변환한다."""
    artwork_id = str(item["id"])

    return {
        "artwork_id": artwork_id,
        "title": item.get("title") or "",
        "artist": item.get("artist_title") or "",
        "year": item.get("date_start"),
        "date_display": item.get("date_display") or "",
        "medium": item.get("medium_display") or "",
        "style": item.get("style_title") or "",
        "artwork_type": item.get("artwork_type_title") or "",
        "description": (
            item.get("short_description")
            or item.get("description")
            or ""
        ),
        "image_id": item.get("image_id") or "",
        "museum": "Art Institute of Chicago",
        "source_url": (
            f"https://www.artic.edu/artworks/{artwork_id}"
        ),
    }


def collect(target):
    artworks = []
    seen = set()

    with requests.Session() as session:
        for page in range(1, 101):
            items = fetch_page(session, page)

            if not items:
                break

            for item in items:
                if item.get("artwork_type_title") != "Painting":
                    continue

                if item.get("is_public_domain") is not True:
                    continue

                if not item.get("image_id"):
                    continue

                if not item.get("title") or not item.get("artist_title"):
                    continue

                artwork_id = str(item["id"])

                if artwork_id in seen:
                    continue

                seen.add(artwork_id)
                artworks.append(to_artwork(item))

                if len(artworks) >= target:
                    break

            print(f"{page}페이지 확인: {len(artworks)}점 확보")

            if len(artworks) >= target:
                break

            time.sleep(0.2)

    return artworks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=int, default=100)
    args = parser.parse_args()

    if args.target < 100:
        raise ValueError("과제 조건에 따라 100건 이상을 지정하세요.")

    artworks = collect(args.target)

    if len(artworks) < args.target:
        raise RuntimeError(
            f"목표 {args.target}건 중 {len(artworks)}건만 수집했습니다. "
            "검색 범위 또는 필터 조건을 확인하세요."
        )

    output = config.ARTWORKS_PATH
    output.parent.mkdir(parents=True, exist_ok=True)

    with output.open("w", encoding="utf-8") as file:
        json.dump(artworks, file, ensure_ascii=False, indent=2)

    print(f"저장 완료: {output}")
    print(f"총 작품 수: {len(artworks)}")


if __name__ == "__main__":
    main()
