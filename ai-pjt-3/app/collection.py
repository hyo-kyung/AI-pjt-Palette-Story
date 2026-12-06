"""2회차 컬렉션을 소장처와 작품 번호로 조회한다."""

import json
import re
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLLECTION = json.loads((ROOT / "data/collection.json").read_text(encoding="utf-8"))
PALETTES = json.loads((ROOT / "data/palettes.json").read_text(encoding="utf-8"))
TRANSLATED_DESCRIPTIONS = ROOT / "data/descriptions_ko.json"
DESCRIPTIONS_KO = json.loads(TRANSLATED_DESCRIPTIONS.read_text(encoding="utf-8")) if TRANSLATED_DESCRIPTIONS.exists() else {}


class DescriptionParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "br", "li", "tr", "td"}:
            self.parts.append(" ")


def description_text(value):
    if not isinstance(value, str) or not value.strip():
        return None
    parser = DescriptionParser()
    parser.feed(value)
    parser.close()
    return " ".join("".join(parser.parts).split()) or None


def local_work(museum, number):
    key = f"{museum}:{number}"
    work = COLLECTION.get(key)
    if work is None:
        return {}
    return {**work, "description": description_text(work["description"]),
            "description_ko": DESCRIPTIONS_KO.get(key),
            "palette": PALETTES[key]["palette"], "palette_source": "기존 Palette Story 색채 분석",
            "image_source": "Palette Story 컬렉션"}


def search_collection(query, museum):
    def words(value):
        decomposed = unicodedata.normalize("NFKD", value.casefold())
        return re.findall(r"\w+", "".join(char for char in decomposed if not unicodedata.combining(char)))

    terms = words(query)
    if not terms:
        return []
    matches = []
    for key, work in COLLECTION.items():
        source, number = key.split(":", 1)
        if source != museum:
            continue
        title, artist = words(work["title"]), words(work["artist"] or "")
        if set(terms).issubset(title + artist):
            matches.append((terms not in (title, artist), {"id": number, "museum": museum, "title": work["title"]}))
    return [work for _, work in sorted(matches, key=lambda item: item[0])]
