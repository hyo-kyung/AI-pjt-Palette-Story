"""Palette Story — 명화 색채 감상 및 근거 기반 질의응답.

실행 (UI 디렉터리에서): streamlit run src/artwork_app.py
"""
from __future__ import annotations

import requests
from io import BytesIO

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st

import streamlit.components.v1 as components
from html import escape

import artworks
import artwork_rag
import artwork_review
import artwork_search
import config
import vector_store
import collect_artwork_wiki
import artwork_colors
import gallery_home
import museum_hero
import artwork_display as display
import collection_views
import citation_display
import view_navigation
import ui_errors

st.set_page_config(page_title="Palette Story", page_icon=str(Path(__file__).parent / "assets" / "palette_story_icon.png"), layout="wide")
st.markdown(
    "<style>" + (Path(__file__).parent / "museum.css").read_text(encoding="utf-8") + "</style>",
    unsafe_allow_html=True,
)

ARTWORK_KEY = "palette_artwork_select"


@st.cache_data(show_spinner=False)
def artwork_options() -> dict[str, str]:
    items = sorted(
        ((display.label(a), str(a["artwork_id"])) for a in artworks.load_artworks()),
        key=lambda pair: pair[0].casefold(),
    )
    return {artwork_id: label for label, artwork_id in items}


def pick_artwork(artwork_id: str | None) -> None:
    """위젯이 그려지기 전 콜백에서 선택값 변경."""
    st.session_state.pop('palette_color_return', None)
    st.session_state[ARTWORK_KEY] = str(artwork_id) if artwork_id is not None else None
    st.session_state['palette_page'] = '갤러리'
    st.session_state.pop("palette_results", None)


def pick_color_artwork(artwork_id: str) -> None:
    # A widget's state is cleaned up when its page is hidden; keep a durable copy.
    color = st.session_state.get('palette_target_color', '#6487AB')
    pick_artwork(artwork_id)
    st.session_state['palette_color_return'] = {'color': color}


def return_to_color_results() -> None:
    context = st.session_state.pop('palette_color_return', {})
    st.session_state['palette_target_color'] = context.get('color', '#6487AB')
    st.session_state['palette_page'] = '나만의 색상표'
    st.session_state.pop('palette_results', None)


def get_history(artwork_id: str) -> list[dict]:
    histories = st.session_state.setdefault("palette_histories", {})
    return histories.setdefault(artwork_id, [])


def render_sources(sources: list[dict], cited: bool = True, answer: str = '') -> None:
    if not cited or not sources:
        st.caption("ⓘ 답변에 인용된 근거가 없습니다.")
        return

    with st.expander('출처'):
        for source in sources:
            source_type = source.get("source_type", "")
            title = source.get("title") or "제목 없음"
            url = source.get("url") or ""

            # 이미지 색채 분석 출처
            if source_type == "image_analysis":
                st.markdown(
                    f"**{citation_display.document_marker([citation_display.image_footnote_number(sources,answer)])}** {title} · 로컬 이미지 색채 분석"
                )

            # 작품 메타데이터 및 Wikipedia 출처
            else:
                indices = source.get("indices") or [
                    source.get("index", "?")
                ]
                numbers = citation_display.document_marker(indices)

                if source_type == "artwork_meta":
                    origin = "작품 메타데이터"
                elif source_type == "wikipedia":
                    origin = "Wikipedia"
                else:
                    origin = "기타 문서"

                st.markdown(
                    f"**{numbers}** {title} · {origin}"
                )

            if url:
                st.markdown(f"[원문 보기]({url})")


def sidebar() -> str:
    with st.container(key="collection_tools"):
        selection, discovery = st.columns([1, 1], gap="large")
        with selection:
            st.caption("COLLECTION / 소장품")
            st.subheader("작품 선택")
            options = artwork_options()
            with st.container(border=False, key='artwork_selection_field'):
                artwork_id = st.selectbox(
                    "감상할 작품",
                    list(options),
                    format_func=lambda key: options.get(key, key),
                    index=None,
                    key=ARTWORK_KEY,
                    placeholder="작품을 선택하세요",
                ) or ""

        if artwork_id != st.session_state.get("palette_current_artwork", ""):
            st.session_state.pop("palette_results", None)
        st.session_state.palette_current_artwork = artwork_id

        with discovery:
            st.caption("AI DISCOVERY / 작품 탐색")
            st.subheader("AI로 명화 찾기")
            with st.form("palette_search_form"):
                with st.container(border=False, key='artwork_search_field'):
                    query = st.text_input(
                        "어떤 작품을 찾으세요?",
                        placeholder="19세기에 제작된 풍경화 추천해줘",
                        key='palette_search_query',
                    )
                submitted = st.form_submit_button("작품 검색", use_container_width=True)

            if submitted:
                if not query.strip():
                    st.warning("검색어를 입력해 주세요.")
                else:
                    try:
                        with st.spinner("작품을 검색하고 있습니다..."):
                            st.session_state.palette_results = artwork_search.recommend(query.strip())

                        st.session_state.palette_query = query.strip()
                        st.session_state['palette_scroll_search'] = True

                    except Exception as exc:
                        ui_errors.report_error('search', exc)

        with st.expander("자료 및 색인 상태", expanded=False):
            try:
                meta_count = vector_store.count(vector_store.get_store(config.ARTWORK_COLLECTION))
                wiki_count = vector_store.count(vector_store.get_store(config.ARTWORK_WIKI_COLLECTION))
            except Exception as exc:
                meta_count, wiki_count = 0, 0
                ui_errors.report_error('index', exc)
            st.caption(f"명화 메타데이터: {meta_count}건")
            st.caption(f"Wikipedia 청크: {wiki_count}개")
            if meta_count == 0:
                st.warning("먼저 `python src/index_artworks.py`를 실행하세요.")

        if artwork_id:
            artwork = artworks.find_artwork(artwork_id)
            if artwork:
                st.caption(f"작가: {artwork.get('artist', '정보 없음')}")
                st.caption(f"제작 시기: {display.date_label(artwork)}")
                st.caption(f"재료: {artwork.get('medium', '정보 없음')}")

            guide, clear = st.columns(2)
            with guide:
                if st.button("색채 감상 가이드 생성", use_container_width=True):
                    st.session_state.palette_review_request = artwork_id
                    st.rerun()
            with clear:
                history = get_history(artwork_id)
                if history and st.button("이 작품의 대화 지우기", use_container_width=True):
                    history.clear()
                    st.rerun()

    return artwork_id


def render_results() -> bool:
    results = st.session_state.get("palette_results")
    if results is None:
        return False

    st.markdown('<div id="palette-search-results" style="scroll-margin-top:72px"></div>',unsafe_allow_html=True)

    if st.button("← 작품 화면으로 돌아가기"):
        st.session_state.pop("palette_results", None)
        st.rerun()

    st.subheader(f"‘{st.session_state.get('palette_query', '')}’ 검색 결과")
    st.caption(
        "작품 메타데이터와 이미지 색채 분석 정보를 참고해 "
        "AI가 검색 조건에 맞는 작품을 선별한 결과입니다."
    )
    if not results:
        st.info(
            "검색 조건에 맞는 작품이 없습니다. "
            "현재 등록된 작품 중 해당 조건을 충족하는 작품을 찾지 못했습니다. "
            "작가나 제작 연도 등의 조건을 변경해 다시 검색해 보세요."
        )

    for item in results:
        artwork = item["artwork"]
        artwork_id = str(artwork["artwork_id"])
        collection_views.render_card(artwork,item.get('reason',''),f'search_{artwork_id}',pick_artwork)
    if st.session_state.pop('palette_scroll_search',False):
        view_navigation.scroll_to_search_results()
    return True


def prepare_artwork_wiki(artwork_id: str, question: str = "") -> None:
    """선택한 작품과 관련된 Wikipedia 문서를 수집하고 색인한다."""

    artwork = artworks.find_artwork(str(artwork_id))

    if artwork is None:
        return

    with st.status(
        "관련 Wikipedia 문서를 확인하고 있습니다...",
        expanded=False,
    ) as status:
        try:
            result = collect_artwork_wiki.collect_for_artwork(
                artwork,
                question,
            )

            status.update(
                label="Wikipedia 문서 확인 완료",
                state="complete",
            )

        except Exception as e:
            status.update(
                label="Wikipedia 수집 실패 — 기존 자료로 진행합니다.",
                state="error",
            )
            ui_errors.log_error('wiki', e)
            st.caption(ui_errors.public_message('wiki', e))


@st.cache_data(show_spinner=False)
def load_artwork_image(url: str):
    """이미지를 다운로드하여 Streamlit에 전달한다."""

    try:
        response = requests.get(
            url,
            timeout=15,
            headers={
                "User-Agent": "PaletteStory/1.0 (educational project)",
                "Accept": "image/jpeg,image/*",
            },
        )
        response.raise_for_status()

        if not response.headers.get(
            "Content-Type", ""
        ).startswith("image/"):
            return None

        return response.content

    except requests.RequestException:
        return None


def select_page(page: str) -> None:
    st.session_state['palette_page'] = page


def page_navigation() -> str:
    pages = ['갤러리', '나만의 색상표']
    if st.session_state.get('palette_page') not in pages:
        st.session_state['palette_page'] = '갤러리'
    current = st.session_state['palette_page']
    with st.container(key='museum_navigation'):
        gallery, colors = st.columns(2, gap='small')
        for column, page in zip((gallery, colors), pages):
            with column:
                st.button(page, key=f'nav_{page}',
                          type='primary' if current == page else 'secondary',
                          on_click=select_page, args=(page,), use_container_width=True)
    return current


def main() -> None:
    museum_hero.render_hero()
    pending_detail = st.session_state.pop('palette_pending_gallery_detail', None)
    if pending_detail:
        pick_artwork(pending_detail)
        st.session_state['palette_scroll_detail'] = True
    page = page_navigation()
    if page == '나만의 색상표':
        collection_views.render_color_page(artworks.load_artworks(),pick_color_artwork)
        return


    artwork_id = sidebar()
    if artwork_id:
        with st.container(key='detail_navigation'):
            if st.session_state.get('palette_color_return'):
                with st.container(horizontal=True, gap='small'):
                    st.button('← 색상표 검색 결과로 돌아가기', on_click=return_to_color_results,
                              key='color_results_back', width='content')
                    st.markdown('<span aria-hidden="true" style="display:inline-flex;align-items:center;height:36px;color:#e6cba1;padding:0 4px">|</span>', unsafe_allow_html=True)
                    st.button('⌂', help='갤러리 홈으로 이동', on_click=pick_artwork,
                              args=(None,), key='gallery_back')
            else:
                st.button('⌂', help='갤러리 홈으로 이동', on_click=pick_artwork,
                          args=(None,), key='gallery_back')
    if render_results():
        return

    if not artwork_id:
        gallery_home.render_home(artworks.load_artworks(), pick_artwork)
        return

    artwork = artworks.find_artwork(artwork_id)
    if not artwork:
        st.error("선택한 작품을 찾을 수 없습니다.")
        return

    st.markdown('<div id="palette-artwork-detail" style="scroll-margin-top:24px"></div>', unsafe_allow_html=True)
    with st.container(key="artwork_detail_layout"):
        artwork_column, curator_column = st.columns([2.6, 1.15], gap="large")
        with artwork_column:
            render_artwork_detail(artwork)
        with curator_column:
            with st.container(key="artwork_curator", border=True):
                st.subheader("작품 큐레이터")
                st.caption("선택한 작품의 색채와 배경을 질문해 보세요.")
                with st.container(height=650, border=False, key="curator_conversation"):
                    render_curator(artwork_id)

    if st.session_state.pop('palette_scroll_detail', False):
        view_navigation.scroll_to_artwork_detail()


def render_artwork_detail(artwork: dict) -> None:
    artwork_id = str(artwork['artwork_id'])
    with st.container(key='artwork_information_layout'):
        picture, information = st.columns([1, 1.15], gap='large')
        with picture:
            if collection_views.image_path(artwork):
                collection_views.render_detail_image(artwork)
            else:
                st.info('등록된 작품 이미지가 없습니다.')
                if artwork.get('source_url'):
                    st.markdown(f"[미술관에서 작품 보기]({artwork['source_url']})")
        with information:
            st.subheader(display.title_ko(artwork))
            st.caption(artwork.get('title','Untitled'))
            st.caption(f"작가: {artwork.get('artist','작가 미상')} · 제작 시기: {display.date_label(artwork)}")
            st.write(collection_views.korean_preview_description(artwork, include_link_hint=False))
            color_result = artwork_colors.load_result(artwork_id)
            if color_result:
                st.markdown('**작품 색상표**')
                collection_views.render_palette(artwork, f'detail_{artwork_id}')
                brightness, contrast = st.columns(2)
                with brightness:
                    st.metric('평균 밝기 (0~255)', color_result['average_brightness'])
                with contrast:
                    st.metric('명도 대비 지표', color_result['brightness_contrast'])
                st.caption('대표색과 비율은 K-Means 픽셀 분석 결과이며 실제 물감 면적 비율과 다를 수 있습니다.')
            else:
                st.caption('저장된 색채 분석 결과가 없습니다. 질의응답은 작품 정보와 문서를 활용합니다.')
            with st.expander('작품 정보 더 보기'):
                st.write(f"재료: {artwork.get('medium','정보 없음')}")
                st.write(f"소장처: {artwork.get('museum','정보 없음')}")


def render_curator(artwork_id: str) -> None:
    history = get_history(artwork_id)
    for item in history:
        with st.chat_message(item["role"]):
            st.markdown(citation_display.format_citations(item["content"],item.get('sources',[])) if item["role"] == "assistant" else item["content"],unsafe_allow_html=item['role']=='assistant')
            if item["role"] == "assistant":
                render_sources(item.get("sources", []), item.get("cited", False),item['content'])

    if st.session_state.pop("palette_review_request", None) == artwork_id:
        with st.chat_message("assistant"):
            try:
                with st.spinner("감상 가이드를 작성하는 중..."):
                    prepare_artwork_wiki(artwork_id)
                    result = artwork_review.write(artwork_id)
                st.markdown(citation_display.format_citations(result["review"],result['sources']),unsafe_allow_html=True)
                render_sources(result["sources"], result["cited"],result['review'])
                history.append({
                    "role": "assistant", "content": result["review"],
                    "sources": result["sources"], "cited": result["cited"],
                })
            except Exception as exc:
                ui_errors.report_error('review', exc)

    question = st.chat_input("작품 큐레이터에게 색채나 미술사적 배경을 질문해 보세요", key="palette_curator_input")
    if not question:
        return

    history.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        try:
            with st.spinner("근거 문서를 검색하고 답변을 작성하는 중..."):
                prepare_artwork_wiki(artwork_id, question)
                result = artwork_rag.ask(question, artwork_id)
            st.markdown(citation_display.format_citations(result["answer"],result['sources']),unsafe_allow_html=True)
            render_sources(result["sources"], result["cited"],result['answer'])
        except Exception as exc:
            history.pop()
            ui_errors.report_error('answer', exc)
            return

    history.append({
        "role": "assistant", "content": result["answer"],
        "sources": result["sources"], "cited": result["cited"],
    })


if __name__ == "__main__":
    main()
