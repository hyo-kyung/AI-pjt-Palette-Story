
"""자연어 명화 검색: 벡터 검색 → LLM 후보 선별."""

from __future__ import annotations

import json
import re
from typing import Any

import artworks
import artwork_display as display
import unicodedata
import artwork_colors
import colorsys
import config
import vector_store
from llm import get_llm


SELECT_PROMPT = """너는 미술관의 작품 추천 큐레이터야.

[사용자 요청]에 맞는 작품을 [후보 작품]에서 골라줘.

규칙:
1. 후보 작품에 제공된 정보만 근거로 판단한다.
2. 작가, 제작 시기, 재료, 화풍 등 명시적인 조건을 확인한다.
3. 여러 조건이 있으면 모든 조건을 만족하는 작품만 선택한다.
4. 작품의 색채를 판단할 때는 작품 설명과 이미지 대표 색상을 함께 참고한다.
5. 이미지 대표 색상은 K-Means RGB 군집 분석 결과이며,
   각 비율은 해당 군집에 속한 픽셀의 비율이다.
6. HEX 색상 코드를 해석할 때 실제 RGB 값에 근거해 판단한다.
   색상 이름이나 색상 비율을 임의로 만들어내지 않는다.
7. 대표 색상 5개에 특정 색상이 없다는 이유만으로
   이미지 전체에 해당 색상이 없다고 단정하지 않는다.
8. 이미지 분석 데이터만으로 색상의 위치나 작가의 의도를 판단하지 않는다.
9. 근거가 부족한 작품은 조건을 충족한다고 판단하지 않는다.
10. 조건에 맞는 작품이 없으면 빈 배열 []을 반환한다.
11. 최대 {limit}점까지 추천한다.
12. 추천 이유는 한국어 미술관 큐레이터가 관람객에게
    작품을 소개하듯 자연스러운 한국어 1~2문장으로 작성한다.
    - 영어 문장을 직역하지 말고 한국어 어순과 문법에 맞게 작성한다.
    - 작품의 장면, 소재, 색채, 표현 방식 중 사용자 요청과
      관련 있는 특징을 중심으로 설명한다.
    - 작품 카드에 이미 표시되는 작가명과 제작 연도는
      설명에 꼭 필요한 경우에만 언급한다.
    - "사용자 요청", "검색 조건", "조건을 충족합니다",
      "작품 설명에서 확인됩니다", "설명이 나타납니다",
      "관심이 확인됩니다" 등의 기계적인 표현을 사용하지 않는다.
    - "이 작품은 ~을 그린 그림입니다",
      "~의 모습을 담고 있습니다",
      "~의 대비가 돋보입니다"처럼
      한국어에서 자연스럽게 사용하는 표현을 우선한다.
    - 작품의 특징을 설명할 때는 후보 작품에 제공된 정보만 사용하고, 확인되지 않은 사실은 추가하지 않는다.
    - 작품별 특징을 억지로 만들어내거나 모든 작품에 비슷한 설명을 반복하지 않는다.
13. 다른 설명 없이 JSON 배열만 반환한다.

출력 예시:
[{{"번호": 2, "이유": "작품 설명과 이미지 색채 분석에서 파란색이 확인됩니다."}}]

[사용자 요청]
{query}

[후보 작품]
{candidates}
"""


def parse_json_array(text: str) -> list[Any]:
    """LLM 응답에서 JSON 배열 추출."""
    match = re.search(r"\[[\s\S]*\]", text)

    if not match:
        return []

    try:
        values = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []

    return values if isinstance(values, list) else []


def normalized_name(value):
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", str(value)).casefold())


def title_matches(query):
    normalized = normalized_name(query)
    return [artwork for artwork in artworks.load_artworks()
            if any(len(normalized_name(name)) >= 2 and
                   (normalized_name(name) in normalized or
                    (len(normalized) >= 2 and normalized in normalized_name(name)))
                   for name in (artwork.get('title', ''), display.title_ko(artwork)))]


def search(query: str, k: int = 15) -> list[dict[str, Any]]:
    """ChromaDB에서 유사한 작품 후보 검색."""

    store = vector_store.get_store(
        config.ARTWORK_COLLECTION
    )

    docs = store.similarity_search(
        query,
        k=k,
    )

    found = []
    seen = set()

    for doc in docs:
        artwork_id = str(
            doc.metadata.get("artwork_id", "")
        )

        if not artwork_id or artwork_id in seen:
            continue

        artwork = artworks.find_artwork(artwork_id)

        if artwork:
            seen.add(artwork_id)
            found.append(artwork)

    return found


def search_by_color(
    target_hex: str,
    k: int = 10,
    return_scores: bool = False,
) -> list:
    """HSV 색상 계열과 픽셀 비율을 이용한 작품 검색."""

    def hex_to_hsv(hex_code: str):
        value = hex_code.lstrip("#")

        rgb = [
            int(value[i:i + 2], 16) / 255
            for i in (0, 2, 4)
        ]

        return colorsys.rgb_to_hsv(*rgb)

    target_h, target_s, _ = hex_to_hsv(target_hex)
    scored = []

    for artwork in artworks.load_artworks():
        artwork_id = str(artwork["artwork_id"])
        result = artwork_colors.load_result(artwork_id)

        if not result or not result.get("palette"):
            continue

        score = 0.0

        for color in result["palette"]:
            h, s, _ = hex_to_hsv(color["hex"])

            # 채도가 낮은 회색 계열 제외
            if s < 0.15:
                continue

            # 색상환에서의 최단 거리
            hue_distance = min(
                abs(target_h - h),
                1 - abs(target_h - h)
            )

            # 목표 색상과 30도 이내의 색상만 반영
            if hue_distance > 30 / 360:
                continue

            hue_similarity = (
                1 - hue_distance / (30 / 360)
            )

            ratio = color["ratio"] / 100

            score += hue_similarity * ratio * s

        if score > 0:
            scored.append((score, artwork))

    scored.sort(key=lambda item: item[0], reverse=True)

    if return_scores:
        return [
            (artwork, score)
            for score, artwork in scored[:k]
        ]

    return [
        artwork
        for score, artwork in scored[:k]
    ]


def extract_colors(query: str) -> list[str]:
    """사용자 검색어에 명시된 색상 조건 추출."""

    color_map = {
        "빨간색": "#FF0000",
        "붉은색": "#FF0000",
        "빨강": "#FF0000",
        "파란색": "#0000FF",
        "푸른색": "#0000FF",
        "파랑": "#0000FF",
        "노란색": "#FFFF00",
        "노랑": "#FFFF00",
        "초록색": "#008000",
        "녹색": "#008000",
        "초록": "#008000",
        "보라색": "#800080",
        "보라": "#800080",
        "주황색": "#FFA500",
        "주황": "#FFA500",
    }

    colors = []

    for name, hex_code in color_map.items():
        if name in query and hex_code not in colors:
            colors.append(hex_code)

    return colors


def select(
    query: str,
    found: list[dict[str, Any]],
    limit: int = 5,
) -> list[dict[str, Any]]:
    """LLM으로 조건에 맞는 작품만 선별."""

    if not found:
        return []

    candidate_texts = []

    for i, artwork in enumerate(found, start=1):
        artwork_id = str(artwork["artwork_id"])
        text = f"{i}. {artworks.to_text(artwork)}\n한국어 작품명: {display.title_ko(artwork)}"

        color_result = artwork_colors.load_result(artwork_id)

        if color_result:
            palette = ", ".join(
                f"{color['hex']} ({color['ratio']:.2f}%)"
                for color in color_result["palette"]
            )

            text += (
                f"\n이미지 대표 색상: {palette}"
                f"\n평균 밝기: {color_result['average_brightness']}"
                f"\n명도 대비 지표: {color_result['brightness_contrast']}"
            )

        candidate_texts.append(text)

    candidates = "\n\n".join(candidate_texts)

    prompt = SELECT_PROMPT.format(
        query=query,
        candidates=candidates,
        limit=limit,
    )

    response = get_llm().invoke(prompt)
    values = parse_json_array(response.content)

    selected = []
    used = set()

    for value in values:
        if not isinstance(value, dict):
            continue

        try:
            number = int(value.get("번호", 0))
        except (TypeError, ValueError):
            continue

        if number in used:
            continue

        if not 1 <= number <= len(found):
            continue

        used.add(number)

        selected.append({
            "artwork": found[number - 1],
            "reason": str(
                value.get("이유", "")
            ).strip(),
        })

        if len(selected) >= limit:
            break

    return selected


def recommend(
    query: str,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """자연어 검색과 실제 이미지 색상 분석을 결합한 작품 추천."""

    if not query.strip():
        return []

    # 표시용 한국어 제목도 검색 후보와 AI 판단에 함께 사용한다.
    named = title_matches(query)
    artist_name = extract_artist(query)
    expanded_query = query
    if artist_name:
        expanded_query += " " + artist_name
    if named:
        expanded_query += " " + " ".join(a.get('title', '') for a in named)
    found = search(expanded_query, k=20)
    found = named + [a for a in found if str(a['artwork_id']) not in {str(n['artwork_id']) for n in named}]


    # 작가 이름이 명시된 경우 해당 작가의 작품을 후보에 추가
    artist_name = extract_artist(query)

    if artist_name:
        artist_candidates = search_by_artist(artist_name)

        seen = {
            str(artwork["artwork_id"])
            for artwork in found
        }

        for artwork in artist_candidates:
            artwork_id = str(artwork["artwork_id"])

            if artwork_id not in seen:
                found.append(artwork)
                seen.add(artwork_id)

    # 명시적인 미술 양식 조건이 있으면 해당 작품을 후보에 추가
    query_lower = query.lower()

    if "인상주의" in query or "impressionism" in query_lower:
        style_name = (
            "Post-Impressionism"
            if "후기 인상주의" in query or "post-impressionism" in query_lower
            else "Impressionism"
        )

        style_candidates = search_by_style(style_name)

        seen = {
            str(artwork["artwork_id"])
            for artwork in found
        }

        for artwork in style_candidates:
            artwork_id = str(artwork["artwork_id"])

            if artwork_id not in seen:
                found.append(artwork)
                seen.add(artwork_id)

    # 검색어에 포함된 색상 추출
    colors = extract_colors(query) if not named else []

    if colors:
        found = []  # 색상 검색 시 벡터 검색 후보를 제외
        color_candidates = {}

        for color in colors:
            results = search_by_color(
                color,
                k=30,
                return_scores=True,
            )

            for artwork, score in results:
                artwork_id = str(artwork["artwork_id"])

                if artwork_id not in color_candidates:
                    color_candidates[artwork_id] = {
                        "artwork": artwork,
                        "color_scores": {},
                    }

                color_candidates[artwork_id]["color_scores"][color] = score

        # [추가] 요청한 모든 색상에 일치하는 작품만 남기기
        color_candidates = {
            artwork_id: item
            for artwork_id, item in color_candidates.items()
            if len(item["color_scores"]) == len(colors)
        }

        # 일치한 색상 개수와 색상별 점수를 함께 반영
        ranked = sorted(
            color_candidates.values(),
            key=lambda item: (
                len(item["color_scores"]),
                min(item["color_scores"].values()),
                sum(item["color_scores"].values()),
            ),
            reverse=True,
        )

        seen = {str(artwork["artwork_id"]) for artwork in found}

        for item in ranked:
            artwork = item["artwork"]
            artwork_id = str(artwork["artwork_id"])

            if artwork_id not in seen:
                found.append(artwork)
                seen.add(artwork_id)

    if named:
        title_ids = {str(a['artwork_id']) for a in named}
        found = [a for a in found if str(a['artwork_id']) in title_ids]

    # 화풍이 명시된 경우 해당 화풍의 작품만 최종 후보로 사용
    if "인상주의" in query or "impressionism" in query_lower:
        found = [
            artwork
            for artwork in found
            if artwork.get("style", "").lower() == style_name.lower()
        ]
        
    # LLM이 최종 추천 작품 선정
    # 작가가 명시된 경우 해당 작가의 작품만 최종 후보로 사용
    if artist_name:
        found = [
            artwork
            for artwork in found
            if artist_name.lower() in artwork.get("artist", "").lower()
        ]

    # 제작 시기가 명시된 경우 해당 연도 범위의 작품만 사용
    year_range = extract_year_range(query)

    if year_range:
        start_year, end_year = year_range

        found = [
            artwork
            for artwork in found
            if isinstance(artwork.get("year"), int)
            and start_year <= artwork["year"] <= end_year
        ]

    return select(
        query=expanded_query,
        found=found,
        limit=limit,
    )


def search_by_style(
    style: str,
) -> list[dict[str, Any]]:
    """미술 양식이 정확하게 일치하는 작품 검색."""

    return [
        artwork
        for artwork in artworks.load_artworks()
        if artwork.get("style", "").strip().lower()
        == style.strip().lower()
    ]


def search_by_artist(
    artist: str,
) -> list[dict[str, Any]]:
    """작가 이름이 일치하는 작품 검색."""

    return [
        artwork
        for artwork in artworks.load_artworks()
        if artist.strip().lower()
        in artwork.get("artist", "").lower()
    ]


def extract_artist(query: str) -> str | None:
    """자연어 검색어에서 작가 이름을 추출."""

    artist_map = {
        "클림트": "Gustav Klimt",
        "베르메르": "Johannes Vermeer",
        "페르메이르": "Johannes Vermeer",
        "렘브란트": "Rembrandt",
        "쇠라": "Georges Seurat",
        "세잔": "Paul Cézanne",
        "고갱": "Paul Gauguin",
        "드가": "Edgar Degas",
        "마네": "Édouard Manet",
        "뭉크": "Edvard Munch",
        "피카소": "Pablo Picasso",
        "고흐": "Vincent van Gogh",
        "반 고흐": "Vincent van Gogh",
        "빈센트 반 고흐": "Vincent van Gogh",
        "모네": "Claude Monet",
        "클로드 모네": "Claude Monet",
        "칸딘스키": "Wassily Kandinsky",
        "몬드리안": "Piet Mondrian",
        "마티스": "Henri Matisse",
        "르누아르": "Pierre-Auguste Renoir",
    }

    query_lower = normalized_name(query)

    for name, artist in sorted(artist_map.items(), key=lambda item: -len(item[0])):
        if normalized_name(name) in query_lower:
            return artist

    return None


def extract_year_range(query: str) -> tuple[int, int] | None:
    """자연어 검색어에서 제작 연도 범위를 추출."""

    # 예: 1880년대
    decade = re.search(r"(\d{4})년대", query)
    if decade:
        year = int(decade.group(1))
        return year, year + 9

    # 예: 19세기
    century = re.search(r"(\d{1,2})세기", query)
    if century:
        number = int(century.group(1))
        return (number - 1) * 100 + 1, number * 100

    # 예: 1885년
    year_match = re.search(r"(\d{4})년", query)
    if year_match:
        year = int(year_match.group(1))
        return year, year

    return None