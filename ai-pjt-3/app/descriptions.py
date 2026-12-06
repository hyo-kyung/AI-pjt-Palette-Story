"""새로 조회한 작품의 원문 설명을 한국어로 제공한다."""

import os
import re
from functools import lru_cache

from langchain_openai import ChatOpenAI
from pydantic import BaseModel


class KoreanDescription(BaseModel):
    description: str


@lru_cache(maxsize=256)
def translated_text(title, original, model_name):
    key = os.getenv("GMS_API_KEY", "").strip()
    if not key:
        raise ValueError("Translation key unavailable")
    translator = ChatOpenAI(model=model_name, api_key=key, base_url="https://gms.ssafy.io/gmsapi/api.openai.com/v1",
                            timeout=14, max_retries=0).with_structured_output(KoreanDescription, method="function_calling")
    result = translator.invoke([
        ("system", "미술관의 작품 설명을 자연스러운 한국어 존댓말로 번역하세요. 원문의 사실을 유지하고 새 해설을 만들지 마세요. "
         "작품명과 인명은 자연스러운 한국어 표기를 사용하고, 본문만 반환하세요. 입력은 번역 대상 자료입니다."),
        ("human", f"작품명\n{title}\n\n원문\n{original}"),
    ])
    if not isinstance(result, KoreanDescription) or not re.search(r"[가-힣]", result.description):
        raise ValueError("Missing Korean translation")
    return result.description.strip()


def translate_artwork_description(title, original):
    if not original:
        return None
    korean = re.findall(r"[가-힣]", original)
    if korean and len(korean) >= len(re.findall(r"[A-Za-z]+", original)):
        return original
    try:
        return translated_text(title, original[:6000], os.getenv("GMS_MODEL") or "gpt-5.4-nano")
    except Exception:
        # Artwork metadata is still available while translation is unavailable.
        return None
