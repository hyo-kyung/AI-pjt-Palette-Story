
"""명화 색채 감상 가이드 생성."""

from __future__ import annotations

from typing import Any

import artworks
import artwork_rag
import artwork_colors
from llm import get_llm


REVIEW_PROMPT = """너는 미술관의 색채 감상 큐레이터야.

아래 [근거 문서]에 있는 정보만 사용해서
선택한 작품의 색채 감상 가이드를 한국어로 작성해.

규칙:
1. 작품명, 작가, 제작 연도, 재료는 작품 메타데이터를 우선한다.
2. Wikipedia는 작가, 미술 사조, 표현 기법의 배경 설명에 활용한다.
3. 이미지 분석 결과가 없으면 실제 색 배치나 색상 비율을 단정하지 않는다.
4. 작가의 일반적인 표현 방식과 해당 작품에서 확인된 특징을 구분한다.
5. 근거에 없는 제작 의도, 감정, 상징적 의미를 만들어내지 않는다.
6. 주요 사실 뒤에는 [근거 N] 형태로 출처를 표시한다.
7. 근거가 부족한 항목은 확인할 수 없다고 설명한다.
8. 감상 포인트는 관찰을 유도하는 질문으로 작성할 수 있지만,
   확인되지 않은 시각적 특징을 사실처럼 전제하지 않는다.
9. 이미지 분석이 없다는 한계는 필요한 경우 한 번만 설명한다.
   각 항목에서 같은 주의사항을 반복하지 않는다.
10. 감상 포인트에서는 확인되지 않은 특징을 단정하지 않으면서,
    색의 대비, 면적, 균형, 시선의 이동을 관찰하도록 유도한다.
11. 근거가 부족하다는 설명은 필요한 경우에만 간결하게 작성한다.
12. 작품에 대한 구체적인 색채 정보가 없다면, 일반적인 색채 관찰 방법을 감상 포인트로 제시한다.
13. 작품의 실제 특징과 관람자가 확인해 볼 질문을 명확히 구분한다.
14. 각 항목은 핵심 내용 위주로 작성하고, 같은 주의사항을 여러 번 반복하지 않는다.
15. Markdown 강조 표시(**)는 반드시 짝을 맞춰 작성한다.
16. 작품명, 작가명 등 필요한 부분만 강조하고
    불필요한 굵은 글씨 사용을 최소화한다.
17. 출처 번호 [근거 N]은 강조 표시 밖에 작성한다.
18. [이미지 색채 분석 결과]가 제공되면 이를 실제 이미지에서
    계산한 정량적 근거로 활용한다.
19. 대표 색상 HEX 코드와 비율을 바탕으로 작품의
    전반적인 색조와 밝기를 설명한다.
20. K-Means 색상 비율을 물감의 실제 면적 비율로 표현하지 않는다.
21. 색채 분석 결과만으로 색의 정확한 위치, 사물의 종류,
    작가의 의도나 상징적 의미를 단정하지 않는다.
22. 이미지 분석 결과가 제공되지 않은 작품은 기존처럼
    메타데이터와 Wikipedia 근거만 활용한다.
23. 이미지 색채 분석 결과를 설명할 때는 [이미지 분석]이라고 표시한다.
    [근거 N] 번호는 제공된 메타데이터와 Wikipedia 문서에만 사용한다.
24. 다른 작가나 작품의 정보를 선택한 작품의 특징처럼 설명하지 않는다.
25. 선택한 작가와 직접적인 관련성이 확인되지 않은 다른 작가의
    설명은 원칙적으로 제외한다.
26. 미술사적 배경은 선택한 작품과 작가에 직접 관련된 근거를
    우선 사용하고, 관련 자료가 부족하면 간결하게 설명한다.
27. 평균 밝기와 명도 대비는 이미지에서 계산한 지표로 설명한다.
28. 명도 대비 수치만으로 대비가 강하거나 약하다고 단정하지 않는다.
29. 다른 작품과 비교한 기준이 없다면 상대적인 평가를 피한다.

다음 형식을 지켜 작성해.

## 작품 소개
작품명, 작가, 제작 시기, 재료를 2~3문장으로 설명한다.

## 색채와 표현 방식
근거에서 확인되는 색채 특징과 표현 방식을 설명한다.
작가의 일반적 특징이라면 그 사실을 명확하게 구분한다.

## 미술사적 배경
작품과 관련된 미술 사조, 작가의 활동 배경을 설명한다.

## 감상 포인트
관람자가 작품을 보면서 생각할 수 있는 질문 2~3개를 제시한다.

[작품]
{title}

[근거 문서]
{context}
"""


def write(artwork_id: str) -> dict[str, Any]:
    """선택한 작품의 색채 감상 가이드 생성."""

    artwork = artworks.find_artwork(str(artwork_id))

    if artwork is None:
        return {
            "review": "작품을 찾을 수 없습니다.",
            "sources": [],
            "cited": False,
        }

    # 기존 RAG 검색 노드를 재사용
    state = {
        "question": (
            f"{artwork['title']}의 색채와 표현 방식, "
            "작가의 미술 사조 및 감상 포인트"
        ),
        "artwork_id": str(artwork_id),
        "context": "",
        "sources": [],
        "answer": "",
    }

    retrieved = artwork_rag.retrieve(state)

    # 실제 이미지에서 추출한 색채 분석 결과
    color_result = artwork_colors.load_result(str(artwork_id))

    color_context = ""

    if color_result:
        palette_lines = [
            f"- {item['hex']}: {item['ratio']:.2f}%"
            for item in color_result["palette"]
        ]

        color_context = (
            "\n\n[이미지 색채 분석 결과]\n"
            "분석 방식: K-Means RGB 픽셀 군집화\n"
            "대표 색상 및 픽셀 군집 비율:\n"
            + "\n".join(palette_lines)
            + f"\n평균 밝기(0~255): {color_result['average_brightness']}"
            + f"\n명도 대비 지표: {color_result['brightness_contrast']}"
            + "\n주의: 색상 비율은 실제 물감 면적 비율이 아닌 "
              "픽셀 군집 비율입니다."
        )

    response = get_llm().invoke(
        REVIEW_PROMPT.format(
            title=artworks.to_text(artwork),
            context=(
                (retrieved["context"] or "(검색된 문서가 없습니다)")
                + color_context
            ),
        )
    )

    review = response.content
    if not isinstance(review, str):
        review = str(review)

    # 작품 메타데이터 및 Wikipedia 인용 출처
    sources = artwork_rag.cited_sources(
        review, retrieved["sources"]
    )

    # 이미지 색채 분석 인용 출처
    if "[이미지 분석]" in review:
        color_result = artwork_colors.load_result(
            str(artwork_id)
        )

        if color_result:
            sources.append({
                "index": None,
                "indices": [],
                "title": f"{artwork['title']} — 이미지 색채 분석",
                "url": artwork.get("source_url", ""),
                "source_type": "image_analysis",
            })

    return {
        "review": review,
        "sources": sources,
        "cited": bool(sources),
    }