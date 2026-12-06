
"""명화 관련 Wikipedia 문서 수집 및 ChromaDB 색인.

실행:
    python src/collect_artwork_wiki.py --first
    python src/collect_artwork_wiki.py --id 12345
"""

import argparse
import hashlib
import json
import re
import time
import unicodedata
import logging
from datetime import date

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

import artworks
import config
import vector_store
import wiki_api
import artwork_display
import reindex_artwork_wiki
from llm import KEYWORD_MODEL, SELECT_MODEL, get_llm


KEYWORD_PROMPT = """너는 미술관의 작품 해설 자료 조사 담당자야.

아래 작품을 이해하는 데 도움이 되는 한국어 위키백과 검색어
6개를 JSON 문자열 배열로 출력해.

우선순위:
1. 작품 자체
2. 작가
3. 미술 사조와 회화 기법
4. 색채 이론, 안료, 재료
5. 사용자 질문과 직접 관련된 개념

규칙:
- 작품의 실제 재료나 제작 의도를 추측하지 않는다.
- 문서 제목이 불확실하면 일반적인 검색어를 사용한다.
- 설명 없이 JSON 배열만 출력한다.

[작품 정보]
{artwork}

[사용자 질문]
{question}
"""

SELECT_PROMPT = """너는 미술관 자료 검증 담당자야.

[후보 문서] 중 아래 작품을 설명하는 데 실제로 도움이 되는
문서를 최대 {limit}개 선택해.

선택 기준:
- 작가, 작품, 미술 사조, 기법, 재료와 직접 관련된 문서
- 작품과 무관한 동명이인, 다른 작품, 목록 문서는 제외
- 일반적인 미술 기법 문서는 배경 설명용으로만 사용
- 특정 작품의 제작 의도나 사용 안료를 일반 문서만으로 단정하지 않음
- 관련 문서가 없으면 빈 배열 반환
- 회화의 역사, 미술의 역사처럼 범위가 지나치게 넓은 일반 문서는 가급적 제외한다.
- 작품과 직접 관련된 작가, 미술 사조, 표현 기법, 색채 이론을 다룬 문서를 우선 선택한다.

선택한 문서의 번호만 JSON 배열로 출력해.
예: [1, 3, 5]

[작품 정보]
{artwork}

[후보 문서]
{candidates}
"""


def parse_array(content):
    """LLM 응답에서 JSON 배열 추출."""
    if not isinstance(content, str):
        content = str(content)

    match = re.search(r"\[[\s\S]*?\]", content)
    if not match:
        return []

    try:
        values = json.loads(match.group())
    except json.JSONDecodeError:
        return []

    return values if isinstance(values, list) else []


def artwork_text(artwork):
    return artworks.to_text(artwork)


def extract_keywords(artwork, question=""):
    """프롬프트 1: 검색 키워드 생성."""
    prompt = KEYWORD_PROMPT.format(
        artwork=artwork_text(artwork),
        question=question or "작품의 색채와 표현 기법",
    )

    response = get_llm(model=KEYWORD_MODEL).invoke(prompt)
    generated = [
        str(value).strip()
        for value in parse_array(response.content)
        if isinstance(value, str) and value.strip()
    ]

    # 작품명과 작가는 LLM 출력과 무관하게 반드시 검색한다.
    keywords = [
        artwork["title"],
        f"{artwork['title']} {artwork.get('artist', '')}",
        artwork.get("artist", ""),
        *generated[:6],
    ]

    return list(dict.fromkeys(k for k in keywords if k))


def select_documents(artwork, candidates, limit):
    """프롬프트 2: 검색 후보 중 관련 문서 선별."""
    if not candidates:
        return []

    listing = "\n".join(
        f"{i}. {item['title']} — {item['snippet'][:150]}"
        for i, item in enumerate(candidates, start=1)
    )

    prompt = SELECT_PROMPT.format(
        artwork=artwork_text(artwork),
        candidates=listing,
        limit=limit,
    )

    response = get_llm(model=SELECT_MODEL).invoke(prompt)
    numbers = parse_array(response.content)

    selected = []
    used = set()

    for value in numbers:
        try:
            number = int(value)
        except (ValueError, TypeError):
            continue

        if 1 <= number <= len(candidates) and number not in used:
            selected.append(candidates[number - 1])
            used.add(number)

        if len(selected) >= limit:
            break

    return selected


def load_manifest():
    path = config.ARTWORK_WIKI_MANIFEST

    if not path.exists():
        return {}

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def save_manifest(manifest):
    path = config.ARTWORK_WIKI_MANIFEST
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(manifest, file, ensure_ascii=False, indent=2)


def save_page(artwork, page, keyword):
    """원문 캐시. 같은 작품과 문서는 같은 파일에 저장."""
    folder = config.ARTWORK_WIKI_DIR
    folder.mkdir(parents=True, exist_ok=True)

    payload = {
        **page,
        "artwork_id": artwork["artwork_id"],
        "related_artwork": artwork["title"],
        "search_query": keyword,
        "collected_at": date.today().isoformat(),
    }

    path = folder / (
        f"{artwork['artwork_id']}_{page['page_id']}.json"
    )

    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)


def core_aliases(artwork):
    names = [artwork.get('title', ''), artwork.get('title_ko', '')]
    translated = artwork_display.title_ko(artwork)
    if translated != '한국어 제목 미등록':
        names.append(translated)
    names.extend(artwork.get('wikipedia_titles', []))
    return list(dict.fromkeys(name.strip() for name in names if isinstance(name, str) and name.strip()))


def normalized_title(value):
    value = unicodedata.normalize('NFKC', value).casefold()
    value = re.sub(r'^the\s+', '', value)
    return re.sub(r'[\W_]+', '', value)


def is_core_document(artwork, page):
    title = page.get('title', '')
    if '동음이의' in title:
        return False
    base = re.sub(r'\s*\([^)]*\)\s*$', '', title)
    aliases = {normalized_title(name) for name in core_aliases(artwork)}
    if normalized_title(base) not in aliases:
        return False
    context = (page.get('snippet', '') + ' ' + page.get('text', '')).casefold()
    artist = artwork.get('artist', '').casefold()
    artist_aliases = {
        'vincent van gogh': ['반 고흐', '고흐'], 'claude monet': ['모네'],
        'gustav klimt': ['클림트'], 'johannes vermeer': ['페르메이르', '베르메르'],
        'rembrandt van rijn': ['렘브란트'], 'rembrandt': ['렘브란트'],
        'piet mondrian': ['몬드리안'], 'henri matisse': ['마티스'],
        'wassily kandinsky': ['칸딘스키'],
    }
    artist_match = bool(artist and artist in context) or any(
        name in context for name in artist_aliases.get(artist, []))
    suffix = title[len(base):]
    painting_context = any(word in context for word in ('회화', '그림', '유화', 'painting', 'canvas'))
    # A disambiguated article about a different artist is not forced into the index.
    if suffix and not any(word in suffix for word in ('회화', '그림', '유화', 'painting')):
        return artist_match
    return artist_match or painting_context


def collect_for_artwork(artwork, question=''):
    """Core artwork pages bypass LLM selection, minimum length and the general-page cap."""
    artwork_id = str(artwork['artwork_id'])
    manifest = load_manifest()
    record = manifest.get(artwork_id, {})
    for key in ('keywords', 'page_ids', 'titles', 'core_page_ids', 'core_keywords'):
        record.setdefault(key, [])
    record.setdefault('chunks', 0)
    record.setdefault('completed_questions', [])
    normalized_question = unicodedata.normalize('NFKC', question or '작품의 색채와 표현 기법')
    normalized_question = ' '.join(normalized_question.split()).casefold()
    question_key = hashlib.sha256(normalized_question.encode('utf-8')).hexdigest()
    store = vector_store.get_store(config.ARTWORK_WIKI_COLLECTION)
    # Local cache repair happens before any collection-limit/cache early return.
    reindex_artwork_wiki.reindex_cached_documents(artwork_id, store=store)
    indexed = store.get(where={'artwork_id': artwork_id}, include=['metadatas'])
    seen_pages = {str(meta.get('page_id')) for meta in indexed.get('metadatas', []) if meta.get('page_id')}
    core_ids = set(map(str, record['core_page_ids'])) & seen_pages
    for page in reindex_artwork_wiki.read_cached_pages(artwork_id):
        if page.get('is_core_artwork') or is_core_document(artwork, page):
            core_ids.add(str(page['page_id']))
    pool, searched, failed = {}, [], set()
    titles = list(record['titles'])
    checked_core = set(record['core_keywords'])

    def search_words(words, core=False):
        for keyword in words:
            try:
                candidates = wiki_api.search(keyword, limit=config.SEARCH_LIMIT)
            except Exception:
                logging.getLogger(__name__).exception('Wikipedia keyword search failed')
                failed.add(keyword)
                continue
            searched.append(keyword)
            print('[검색 키워드]', keyword)
            if core:
                checked_core.add(keyword)
            for candidate in candidates:
                page_id = str(candidate['page_id'])
                if page_id not in seen_pages:
                    pool.setdefault(page_id, {**candidate, 'keyword': keyword})
            time.sleep(0.5)

    def collect_pages(candidates, core=False):
        for candidate in candidates:
            if str(candidate['page_id']) in seen_pages:
                continue
            time.sleep(1.0)
            try:
                page = wiki_api.fetch_page(candidate['title'])
            except Exception:
                logging.getLogger(__name__).exception('Wikipedia page download failed')
                failed.add(candidate['keyword'])
                continue
            if not page or not page.get('text', '').strip():
                failed.add(candidate['keyword'])
                continue
            # Recheck after redirects: a generic topic page is not a core artwork.
            if core and not is_core_document(artwork, page):
                continue
            page_id = str(page['page_id'])
            if page_id in seen_pages:
                continue
            if not core and len(page['text']) < 150:
                continue
            cached = {**page, 'artwork_id': artwork_id,
                      'related_artwork': artwork['title'], 'search_query': candidate['keyword'],
                      'collected_at': date.today().isoformat(), 'is_core_artwork': core}
            added = reindex_artwork_wiki.index_documents(store, reindex_artwork_wiki.page_documents(cached))
            save_page(artwork, cached, candidate['keyword'])
            seen_pages.add(page_id)
            if core:
                core_ids.add(page_id)
            titles.append(page['title'])
            print(f"[저장] {page['title']} ({added}개 신규 청크, 작품 자체 문서={core})")

    # Search the artwork itself even when old history has filled the general-page cap.
    if not core_ids:
        search_words([name for name in core_aliases(artwork) if name not in checked_core], core=True)
        core_candidates = [item for item in pool.values() if is_core_document(artwork, item)]
        collect_pages(core_candidates, core=True)
    question_completed = bool(core_ids) and question_key in record['completed_questions']
    room = 0 if question_completed else max(0, config.ARTWORK_MAX_PAGES - len(seen_pages))
    if question_completed:
        print('[질문 캐시] 완료한 동일 질문의 검색어 추출·수집을 재사용합니다.')
    if room:
        keywords = extract_keywords(artwork, question)
        print('[검색어 추출]', keywords)
        already = set(record['keywords']) | set(searched)
        search_words([keyword for keyword in keywords if keyword not in already])
        # Core pages discovered by the question's search are still never LLM-filtered.
        collect_pages([item for item in pool.values() if is_core_document(artwork, item)], core=True)
        room = max(0, config.ARTWORK_MAX_PAGES - len(seen_pages))
        others = [item for page_id, item in pool.items() if page_id not in seen_pages
                  and not is_core_document(artwork, item)]
        if room:
            selected = select_documents(artwork, others, limit=room)
            selected_ids = {str(item['page_id']) for item in selected}
            print('[LLM 선별]', [item['title'] for item in selected])
            print('[LLM 제외]', [item['title'] for item in others if str(item['page_id']) not in selected_ids])
            collect_pages(selected)
    if core_ids and not failed and question_key not in record['completed_questions']:
        record['completed_questions'].append(question_key)
    record['keywords'] = list(dict.fromkeys(record['keywords'] + [k for k in searched if k not in failed]))
    record['core_keywords'] = sorted(checked_core - failed)
    record['page_ids'] = sorted(seen_pages)
    record['core_page_ids'] = sorted(core_ids)
    record['titles'] = list(dict.fromkeys(titles))
    current = store.get(where={'artwork_id': artwork_id}, include=['metadatas'])
    record['chunks'] = len(current.get('ids', []))
    record['collected_at'] = date.today().isoformat()
    manifest[artwork_id] = record
    save_manifest(manifest)
    if not core_ids:
        print('[작품 자체 문서] 일치하는 문서를 확인하지 못했습니다. 일반 문서를 대신 작품 자체 문서로 표시하지 않습니다.')
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--first", action="store_true")
    parser.add_argument("--id", default="")
    parser.add_argument("--question", default="")
    args = parser.parse_args()

    if args.first:
        artwork = artworks.load_artworks()[0]
    elif args.id:
        artwork = artworks.find_artwork(args.id)
    else:
        parser.error("--first 또는 --id를 지정하세요.")

    if artwork is None:
        raise SystemExit("해당 작품 ID를 찾을 수 없습니다.")

    print(f"[작품] {artwork['title']}")
    collect_for_artwork(artwork, args.question)


if __name__ == "__main__":
    main()
