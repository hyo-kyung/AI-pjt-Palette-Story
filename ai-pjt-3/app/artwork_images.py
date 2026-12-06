"""공개 작품 이미지를 확인하고 Palette Story와 같은 서버에서 제공한다."""

import re
from io import BytesIO

from PIL import Image

from .collection import description_text, local_work
from .museums import WIKIDATA, ToolFailure, analyze_palette, download_image, read_json

QUERY = "https://query.wikidata.org/sparql"
COMMONS = "https://commons.wikimedia.org/w/api.php"
MUSEUM_IDS = {"aic": "P4610", "met": "P3634"}


def wikidata_item(work):
    supplied = work.get("wikidata")
    if supplied and re.fullmatch(r"Q[1-9][0-9]*", supplied):
        return supplied
    prop = MUSEUM_IDS.get(work["museum"])
    number = work["id"]
    if not prop or not re.fullmatch(r"[1-9][0-9]*", number):
        return None
    result = read_json(QUERY, {"query": f'SELECT ?item WHERE {{ ?item wdt:{prop} "{number}". }} LIMIT 2',
                               "format": "json"}, timeout=4)
    matches = result.get("results", {}).get("bindings", [])
    if len(matches) == 1:
        item = matches[0].get("item", {}).get("value", "")
        match = re.fullmatch(r"https?://www\.wikidata\.org/entity/(Q[1-9][0-9]*)", item)
        return match[1] if match else None
    return None


def commons_image(filename):
    result = read_json(COMMONS, {"action": "query", "titles": f"File:{filename}", "prop": "imageinfo",
                                "iiprop": "url|extmetadata", "iiurlwidth": 960, "format": "json", "formatversion": 2,
                                "iiextmetadatafilter": "LicenseShortName|Copyrighted|UsageTerms"}, timeout=4)
    pages = result.get("query", {}).get("pages", [])
    images = pages[0].get("imageinfo", []) if pages else []
    if not images:
        return None, {}
    details = images[0]
    metadata = details.get("extmetadata", {})
    license_name = metadata.get("LicenseShortName", {}).get("value", "")
    usage = metadata.get("UsageTerms", {}).get("value", "")
    if license_name.casefold() in {"public domain", "cc0", "cc0 1.0", "pdm"} or usage.casefold() == "public domain":
        credit = {"image_source": "Wikimedia Commons", "image_credit_url": details.get("descriptionurl"),
                  "image_license": license_name or usage}
        for url in dict.fromkeys([details.get("thumburl"), details.get("url")]):
            if url:
                image = download_image(url)
                if image is not None:
                    return image, credit
    return None, {}


def wikimedia_media(work, include_image=True):
    enrichment = {}
    try:
        qid = wikidata_item(work)
        if not qid:
            return None, enrichment
        enrichment["wikidata"] = qid
        props = "claims|descriptions" if include_image else "descriptions"
        result = read_json(WIKIDATA, {"action": "wbgetentities", "ids": qid, "props": props,
                                     "languages": "ko|en", "format": "json"}, timeout=4)
        entity = result.get("entities", {}).get(qid, {})
        descriptions = entity.get("descriptions", {})
        description = description_text((descriptions.get("ko") or descriptions.get("en") or {}).get("value"))
        if description:
            enrichment["wiki_description"] = description
        if not include_image:
            return None, enrichment
        for claim in entity.get("claims", {}).get("P18", [])[:2]:
            if claim.get("rank") == "deprecated":
                continue
            filename = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
            if not isinstance(filename, str) or "|" in filename:
                continue
            image, credit = commons_image(filename)
            if image is not None:
                return image, {**enrichment, **credit, "public": True}
    except (ToolFailure, AttributeError, TypeError, ValueError):
        # The verified museum image remains available when Wikimedia is unavailable.
        pass
    return None, enrichment


class ArtworkImages:
    def __init__(self, store):
        self.store = store

    def prepare(self, work):
        museum, number = work["museum"], work["id"]
        local = local_work(museum, number)
        if local:
            preferred = {**work, **{key: value for key, value in local.items() if value}}
            if not preferred.get("description"):
                _, supplemental = wikimedia_media(preferred, include_image=False)
                preferred["description"] = supplemental.get("wiki_description")
                preferred["wikidata"] = supplemental.get("wikidata") or preferred.get("wikidata")
            return preferred
        key = f"{museum}:{number}"
        cached = self.store.artwork_media(key)
        if cached is None:
            image, metadata = wikimedia_media(work)
            official = work.get("museum_image")
            if image is None and official and work.get("public"):
                image = download_image(official)
                if image is not None:
                    metadata.update(image_source={"aic": "시카고 미술관", "met": "The Met"}[museum],
                                    image_credit_url=work.get("url"), image_license="Public domain")
            if image is None:
                return {**work, **metadata, "image": None, "description": work.get("description") or metadata.get("wiki_description")}
            image.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=88)
            palette = analyze_palette(image)
            metadata.update(image=f"/api/artworks/{museum}/{number}/image", palette=palette,
                            palette_source=f"{metadata['image_source']} 공개 이미지 분석")
            self.store.save_artwork_media(key, metadata, buffer.getvalue())
            cached = self.store.artwork_media(key)
        return {**work, **cached, "description": work.get("description") or cached.get("wiki_description")}
