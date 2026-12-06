"""시카고 미술관·The Met·Wikidata의 정규화된 Tool과 이미지 팔레트."""

import os
import re
from colorsys import rgb_to_hsv
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from io import BytesIO
from threading import BoundedSemaphore, Lock
from typing import Annotated, Callable, Literal
from urllib.parse import urlsplit

import numpy as np
import requests
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sklearn.cluster import KMeans
from threadpoolctl import threadpool_limits

from .collection import description_text, local_work, search_collection
from .models import CatalogDate, Color, Museum, calendar_date_text

AIC = "https://api.artic.edu/api/v1/artworks"
MET = "https://collectionapi.metmuseum.org/public/collection"
WIKIDATA = "https://www.wikidata.org/w/api.php"
MUSEUMS = {"aic": "시카고 미술관", "met": "The Met"}
IMAGE_HOSTS = {"www.artic.edu", "images.metmuseum.org", "www.metmuseum.org", "upload.wikimedia.org", "thumb.wikimedia.org"}
AIC_DETAIL_FIELDS = ("id,title,artist_title,date_display,date_start,date_end,artwork_type_title,image_id,is_public_domain,"
                     "description,department_title,place_of_origin,style_titles")
KST = timezone(timedelta(hours=9))
_catalog_records = ContextVar("catalog_records", default=None)
_palette_lock = Lock()
_wikimedia_slots = BoundedSemaphore(3)


@contextmanager
def catalog_request():
    token = _catalog_records.set({})
    try:
        yield
    finally:
        _catalog_records.reset(token)


def is_wikimedia(host):
    return host.endswith((".wikimedia.org", ".wikidata.org"))


def provider_headers(url):
    agent = os.getenv("PALETTE_STORY_USER_AGENT") or "PaletteStory/3.0 (SSAFY educational art viewer)"
    headers = {"User-Agent": agent}
    host = urlsplit(url).hostname or ""
    if is_wikimedia(host):
        headers["Api-User-Agent"] = agent
    if host == "api.artic.edu":
        headers["AIC-User-Agent"] = agent
    return headers


class ToolFailure(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def read_json(url, params=None, timeout=7):
    try:
        with _wikimedia_slots if is_wikimedia(urlsplit(url).hostname or "") else nullcontext():
            response = requests.get(url, params=params, headers=provider_headers(url), timeout=timeout)
        if response.status_code == 404:
            raise ToolFailure("NOT_FOUND", "제공처에서 정보를 찾지 못했습니다.")
        if response.status_code == 429:
            raise ToolFailure("RATE_LIMIT", "제공처가 요청을 제한했습니다.")
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict) or "error" in body:
            raise ValueError("Invalid provider payload")
        return body
    except (requests.RequestException, ValueError) as error:
        raise ToolFailure("UPSTREAM_ERROR", "제공처 응답을 읽을 수 없습니다.") from error


def catalog_notice(requested_date):
    if requested_date is None:
        return None
    checked_on = datetime.now(KST).date().isoformat()
    if requested_date == checked_on:
        return f"요청하신 {checked_on}에 확인한 현재 공개 카탈로그를 기준으로 검색했어요."
    return (f"요청하신 {requested_date} 기준 소장 목록은 조회할 수 없어 "
            f"현재 공개 카탈로그({checked_on} 조회)를 기준으로 검색했어요.")


def met_record(number):
    item = read_json(f"{MET}/v1/objects/{number}")
    if str(item.get("objectID")) != number:
        raise ToolFailure("NOT_FOUND", "소장처 작품 번호가 일치하지 않습니다.")
    return item


def met_candidates(numbers):
    cached = _catalog_records.get()

    def record(number):
        prefetched = cached.get(("met", number)) if cached is not None else None
        if prefetched is not None:
            return prefetched[0], None
        try:
            return met_record(number), None
        except ToolFailure as error:
            return None, error

    if not numbers:
        return [], []
    with ThreadPoolExecutor(max_workers=3) as workers:
        results = list(workers.map(record, numbers))
    hits, skipped = [], []
    for number, (item, error) in zip(numbers, results):
        title = item.get("title") if item else None
        if not isinstance(title, str) or not title.strip():
            skipped.append({"id": number, "message": str(error) if error else "작품명을 확인할 수 없습니다."})
            continue
        hits.append({"museum": "met", "id": number, "title": title})
        if cached is not None:
            cached["met", number] = item, {}
    if not hits and all(error for _, error in results):
        raise results[0][1]
    return hits, skipped


def search_artworks(query, museum="aic", limit=5, catalog_date=None):
    if museum not in MUSEUMS or not isinstance(query, str) or not query.strip() or type(limit) is not int or not 1 <= limit <= 20:
        raise ToolFailure("BAD_ARGUMENT", "검색어, 소장처, 조회 건수를 확인하세요.")
    try:
        requested_date = calendar_date_text(catalog_date) if catalog_date is not None else None
    except (TypeError, ValueError) as error:
        raise ToolFailure("BAD_ARGUMENT", "소장 목록 조회 기준일을 YYYY-MM-DD로 입력해 주세요.") from error
    criteria = {"requested_date": requested_date, "applied_basis": "current_catalog", "notice": catalog_notice(requested_date)}
    local = search_collection(query, museum)[:limit]
    if len(local) == limit:
        return {"items": local, "criteria": criteria}
    seen = {item["id"] for item in local}
    skipped = []
    try:
        if museum == "aic":
            cached = _catalog_records.get()
            fields = AIC_DETAIL_FIELDS if cached is not None else "id,title"
            response = read_json(f"{AIC}/search", {"q": query.strip(), "limit": limit, "fields": fields})
            hits = []
            for hit in response.get("data", []):
                number, title = str(hit["id"]), hit.get("title")
                if isinstance(title, str) and title.strip():
                    hits.append({"museum": museum, "id": number, "title": title})
                    if cached is not None and {"artist_title", "is_public_domain", "image_id"} <= hit.keys():
                        cached[museum, number] = hit, response.get("config", {})
                else:
                    skipped.append({"id": number, "message": "작품명을 확인할 수 없습니다."})
        else:
            response = read_json(f"{MET}/v1.1/search", {"q": query.strip(), "departmentId": 11, "limit": limit})
            numbers = list(dict.fromkeys(str(number) for number in response.get("objectIDs") or []))
            hits, skipped = met_candidates([number for number in numbers if number not in seen][:limit - len(local)])
    except ToolFailure:
        if local:
            return {"items": local, "criteria": criteria}
        raise
    hits = [*local, *(item for item in hits if item["id"] not in seen)][:limit]
    if not hits:
        raise ToolFailure("NO_DATA", "번호와 작품명을 확인할 수 있는 검색 결과가 없습니다.")
    return {"items": hits, "criteria": criteria, **({"skipped": skipped} if skipped else {})}


def artwork_details(museum, id):
    if museum not in MUSEUMS or not isinstance(id, str) or not re.fullmatch(r"[1-9][0-9]*", id):
        raise ToolFailure("BAD_ARGUMENT", "유효한 소장처와 작품 번호가 필요합니다.")
    local = local_work(museum, id)
    prefetched = (_catalog_records.get() or {}).get((museum, id))
    if museum == "aic":
        if prefetched is None:
            response = read_json(f"{AIC}/{id}", {"fields": AIC_DETAIL_FIELDS})
            item, config = response["data"], response.get("config", {})
        else:
            item, config = prefetched
        if str(item.get("id")) != id:
            raise ToolFailure("NOT_FOUND", "소장처 작품 번호가 일치하지 않습니다.")
        public = item.get("is_public_domain")
        public = public if isinstance(public, bool) else None
        image_id = item.get("image_id")
        iiif = config.get("iiif_url") or "https://www.artic.edu/iiif/2"
        image = f"{iiif.rstrip('/')}/{image_id}/full/843,/0/default.jpg" if public and image_id else None
        data = dict(title=item.get("title"), artist=item.get("artist_title"), year=item.get("date_display"),
                    year_start=item.get("date_start"), year_end=item.get("date_end"), department=item.get("department_title"),
                    origin=item.get("place_of_origin"), styles=item.get("style_titles") or [],
                    kind=item.get("artwork_type_title"), public=public, image=image,
                    url=f"https://www.artic.edu/artworks/{id}", wikidata=None, description=description_text(item.get("description")))
    else:
        item = prefetched[0] if prefetched is not None else met_record(id)
        public = item.get("isPublicDomain")
        public = public if isinstance(public, bool) else None
        image = (item.get("primaryImageSmall") or item.get("primaryImage") or None) if public else None
        qid = re.fullmatch(r"https?://(?:www\.)?wikidata\.org/(?:wiki|entity)/(Q[1-9][0-9]*)/?",
                          item.get("objectWikidata_URL") or "")
        data = dict(title=item.get("title"), artist=item.get("artistDisplayName"), year=item.get("objectDate"),
                    year_start=item.get("objectBeginDate"), year_end=item.get("objectEndDate"), department=item.get("department"),
                    origin=item.get("country") or item.get("culture"), styles=[item["period"]] if item.get("period") else [],
                    kind=item.get("objectName"), public=public, image=image,
                    url=f"https://www.metmuseum.org/art/collection/search/{id}", wikidata=qid[1] if qid else None)
    # Keep the confirmed museum fields for filtering and prefer the local presentation assets.
    return {"museum": museum, "id": id, **data, **{key: value for key, value in local.items() if value},
            "kind": data.get("kind") or local.get("kind"), "museum_image": image}


def artwork_context(qid):
    if not isinstance(qid, str) or not re.fullmatch(r"Q[1-9][0-9]*", qid):
        raise ToolFailure("BAD_ARGUMENT", "작품의 정확한 Wikidata 식별자가 필요합니다.")
    body = read_json(WIKIDATA, {"action": "wbgetentities", "ids": qid, "props": "labels|descriptions",
                                "languages": "ko|en", "format": "json"})
    entity = body.get("entities", {}).get(qid, {})
    if not entity or "missing" in entity:
        raise ToolFailure("NOT_FOUND", "Wikidata 작품 정보를 찾지 못했습니다.")

    def translation(field):
        values = entity.get(field, {})
        return (values.get("ko") or values.get("en") or {}).get("value")

    title, description = translation("labels"), translation("descriptions")
    if not (title or description):
        raise ToolFailure("NO_DATA", "확인 가능한 Wikidata 이름이나 설명이 없습니다.")
    return {"id": qid, "title": title, "description": description, "url": f"https://www.wikidata.org/wiki/{qid}"}


ObjectId = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]*$")]
WikidataId = Annotated[str, StringConstraints(pattern=r"^Q[1-9][0-9]*$")]


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SearchArguments(ToolArguments):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    museum: Museum = "aic"
    limit: int = Field(5, ge=1, le=20)
    catalog_date: CatalogDate | None = None


class DetailArguments(ToolArguments):
    museum: Museum
    id: ObjectId


class ContextArguments(ToolArguments):
    qid: WikidataId


class Candidate(BaseModel):
    museum: Museum
    id: ObjectId
    title: str | None


class SearchCandidate(Candidate):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SearchCriteria(BaseModel):
    requested_date: CatalogDate | None
    applied_basis: Literal["current_catalog"]
    notice: str | None


class SkippedCandidate(BaseModel):
    id: ObjectId
    message: str


class SearchResult(BaseModel):
    items: list[SearchCandidate] = Field(min_length=1)
    criteria: SearchCriteria
    skipped: list[SkippedCandidate] = Field(default_factory=list)


class PaletteChip(BaseModel):
    hex: Color
    ratio: float = Field(ge=0, le=100)


class DetailResult(Candidate):
    artist: str | None = None
    year: str | None = None
    year_start: int | None = None
    year_end: int | None = None
    department: str | None = None
    origin: str | None = None
    styles: list[str] = Field(default_factory=list)
    kind: str | None = None
    public: bool | None = None
    image: str | None = None
    url: str
    wikidata: WikidataId | None = None
    description: str | None = None
    description_ko: str | None = None
    palette: list[PaletteChip] | None = None
    palette_source: str | None = None
    image_source: str | None = None
    museum_image: str | None = None


class ContextResult(BaseModel):
    id: WikidataId
    title: str | None
    description: str | None
    url: str


@dataclass(frozen=True)
class Tool:
    handler: Callable
    description: str
    inputs: type[BaseModel] | None = None
    output: type[BaseModel] | None = None

    def call(self, arguments):
        if self.inputs is not None:
            try:
                arguments = self.inputs.model_validate(arguments).model_dump()
            except ValidationError:
                return failed("BAD_ARGUMENT", "Tool에 필요한 입력과 값의 형식을 확인해 주세요.")
        try:
            data = self.handler(**arguments)
            if self.output is not None:
                data = self.output.model_validate(data).model_dump(exclude_unset=True)
            return {"ok": True, "data": data}
        except ToolFailure as error:
            return failed(error.code, str(error))
        except (KeyError, AttributeError, TypeError, ValueError):
            return failed("UPSTREAM_ERROR", "제공처 응답 형식이 예상과 다릅니다.")


def failed(code, message):
    return {"ok": False, "error": {"code": code, "message": message}}


TOOLS = {
    "search_artworks": Tool(search_artworks, "작가·주제의 작품 후보를 찾거나 다른 소장처에서 후보를 보충한다.",
                            SearchArguments, SearchResult),
    "artwork_details": Tool(artwork_details, "검색 후보 ID의 작가, 공개 이미지, 색상 근거를 확인한다.",
                           DetailArguments, DetailResult),
    "artwork_context": Tool(artwork_context, "작품에 연결된 Q 번호로 작품 배경과 출처를 보충한다.",
                           ContextArguments, ContextResult),
}


def tool_catalog():
    return [{"name": key, "description": tool.description, "type": "external_api",
             "inputs": tool.inputs.model_json_schema(), "output": tool.output.model_json_schema()}
            for key, tool in TOOLS.items()]


def download_image(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname not in IMAGE_HOSTS or parsed.port not in (443, None) or parsed.username:
            return None
        with (_wikimedia_slots if is_wikimedia(parsed.hostname) else nullcontext(),
              requests.get(url, headers=provider_headers(url), timeout=(3, 5), stream=True, allow_redirects=False) as response):
            if response.status_code != 200:
                return None
            buffer = BytesIO()
            for chunk in response.iter_content(65536):
                buffer.write(chunk)
                if buffer.tell() > 8 * 1024 * 1024:
                    return None
            buffer.seek(0)
        with Image.open(buffer) as original:
            if original.width * original.height > 24_000_000:
                return None
            return ImageOps.exif_transpose(original).convert("RGB")
    except (requests.RequestException, ValueError, OSError, Image.DecompressionBombError):
        return None


def analyze_palette(image):
    sample_image = image.copy()
    sample_image.thumbnail((300, 300))
    pixels = np.asarray(sample_image).reshape(-1, 3).astype(np.float32)
    sample = pixels[::max(1, (len(pixels) + 2999) // 3000)]
    groups = min(5, len(np.unique(sample, axis=0)))
    with _palette_lock, threadpool_limits(limits=1):
        centers = KMeans(n_clusters=groups, random_state=42, n_init=3).fit(sample).cluster_centers_
    distance = ((pixels[:, None] - centers[None, :]) ** 2).sum(axis=2)
    counts = np.bincount(distance.argmin(axis=1), minlength=groups)
    return [{"hex": "#" + "".join(f"{int(round(channel)):02X}" for channel in centers[index]),
             "ratio": round(float(counts[index]) * 100 / len(pixels), 2)} for index in counts.argsort()[::-1]]


def image_palette(url):
    image = download_image(url)
    return analyze_palette(image) if image is not None else None


def hue(hex_value):
    return rgb_to_hsv(*(int(hex_value[i:i+2], 16) / 255 for i in (1, 3, 5)))


def match_color(palette, target):
    if not palette:
        return None
    goal, _, _ = hue(target)
    matches, score = [], 0.0
    for chip in palette:
        color, saturation, _ = hue(chip["hex"])
        delta = min(abs(color - goal), 1 - abs(color - goal))
        if saturation >= .15 and delta <= 1 / 12:
            matches.append(chip)
            score += (1 - delta * 12) * saturation * chip["ratio"]
    return {"percent": round(sum(chip["ratio"] for chip in matches), 2), "score": score, "clusters": matches}
