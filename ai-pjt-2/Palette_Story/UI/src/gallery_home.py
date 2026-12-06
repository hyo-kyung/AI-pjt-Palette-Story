"""Timed gallery; browsing does not change the selected artwork."""
from pathlib import Path
import streamlit as st
import time
from html import escape
import collection_views
from PIL import Image, ImageOps
import artwork_display as display

IMAGE_DIR = Path(__file__).resolve().parent.parent / "data" / "images"
SLIDE_KEY = "palette_home_slide"

def available_slides(items):
    slides = []
    for artwork in items:
        for extension in (".jpg", ".jpeg", ".png", ".webp"):
            path = IMAGE_DIR / f"{artwork['artwork_id']}{extension}"
            if path.is_file():
                slides.append((artwork, path))
                break
    return slides

def move_slide(offset, count):
    st.session_state["palette_slide_clock"] = time.monotonic()
    st.session_state[SLIDE_KEY] = (st.session_state.get(SLIDE_KEY, 0) + offset) % count

@st.cache_data(show_spinner=False)
def preview_image(path, modified):
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
        image.thumbnail((1920, 1080))
        return image

def queue_gallery_detail(artwork_id):
    st.session_state['palette_pending_gallery_detail'] = str(artwork_id)
    st.session_state['palette_slides_playing'] = False


def render_slideshow(items, on_select):
    slides = available_slides(items)
    if not slides:
        st.info("표시할 작품 이미지가 없습니다. 상단 패널에서 작품을 선택해 주세요.")
        return
    now = time.monotonic()
    previous_tick = st.session_state.setdefault('palette_slide_clock', now)
    playing = st.session_state.get('palette_slides_playing', True)
    if playing and now - previous_tick >= 10.0:
        move_slide(1, len(slides))
    index = st.session_state.get(SLIDE_KEY, 0) % len(slides)
    artwork, path = slides[index]
    with st.container(key="gallery_home"):
        heading, controls = st.columns([10, 2], gap='small', vertical_alignment='top')
        with heading:
            st.caption("PALETTE STORY / COLLECTION")
            st.caption("작품을 넘겨 감상하거나, 상단 패널에서 원하는 작품과 색상을 검색해 보세요.")
        with controls:
            with st.container(horizontal=True, horizontal_alignment='right', wrap=False, gap='small', key='gallery_top_controls'):
                if st.button('⏸' if playing else '▶', key='gallery_play_pause',
                             help='자동 재생 일시정지' if playing else '자동 재생 시작'):
                    st.session_state['palette_slides_playing'] = not playing
                    st.session_state['palette_slide_clock'] = time.monotonic()
                    st.rerun()
                if st.button('⛶', key='gallery_fullscreen', help='전체화면으로 보기'):
                    st.session_state['palette_slides_playing'] = False
                    st.session_state['palette_slide_clock'] = time.monotonic()
                    st.session_state['gallery_pending_zoom'] = str(artwork['artwork_id'])
                    st.rerun()
        # The artwork-specific key restarts the gentle entrance only on slide changes.
        with st.container(key=f"gallery_frame_{artwork['artwork_id']}"):
            image = collection_views.thumbnail(str(path), path.stat().st_mtime_ns, 1920, 1080)
            st.markdown(f'<div class="gallery-slide-art"><img src="{image}" alt="{escape(display.title(artwork), quote=True)}"></div>', unsafe_allow_html=True)
        st.subheader(display.title(artwork))
        st.caption(f"{artwork.get('artist', '작가 미상')} · {display.date_label(artwork)}")
        previous, counter, following = st.columns([1, 1, 1])
        previous.button("← 이전 작품", key="gallery_previous", on_click=move_slide,
                        args=(-1, len(slides)), use_container_width=True)
        counter.markdown(f"<p style='text-align:center;padding-top:8px'>{index + 1} / {len(slides)}</p>", unsafe_allow_html=True)
        following.button("다음 작품 →", key="gallery_next", on_click=move_slide,
                         args=(1, len(slides)), use_container_width=True)
        if st.button("이 작품 감상하기", key="gallery_open", on_click=queue_gallery_detail,
                     args=(str(artwork["artwork_id"]),), use_container_width=True):
            # Selection changes the outer page; redraw the whole app, not only this fragment.
            st.rerun()


def choose_slide(index):
    st.session_state[SLIDE_KEY] = index
    st.session_state['palette_slide_clock'] = time.monotonic()


def change_list_page(offset, pages):
    current = st.session_state.get('gallery_list_page', 0)
    st.session_state['gallery_list_page'] = max(0, min(pages - 1, current + offset))


def render_home(items, on_select):
    # Stop the scheduled fragment before opening a dialog so it cannot interrupt it.
    interval = "1s" if st.session_state.get('palette_slides_playing', True) else None
    st.fragment(run_every=interval)(render_slideshow)(items, on_select)
    zoom_id = st.session_state.pop('gallery_pending_zoom', None)
    if zoom_id:
        zoom_artwork = next((a for a in items if str(a['artwork_id']) == zoom_id), None)
        if zoom_artwork:
            collection_views.show_artwork_zoom(zoom_artwork)
    slides = available_slides(items)
    if not slides:
        return
    st.subheader('갤러리 작품 목록')
    page_size = 12
    pages = (len(slides) + page_size - 1) // page_size
    page = max(0, min(pages - 1, st.session_state.get('gallery_list_page', 0)))
    with st.container(key='gallery_list_navigation'):
        previous, counter, following = st.columns([1, 2, 1], gap='small', vertical_alignment='center')
        previous.button('←', key='gallery_list_previous', help='이전 작품 목록',
                        disabled=page == 0, on_click=change_list_page, args=(-1, pages), use_container_width=True)
        counter.markdown(f'<p style="text-align:center">{page + 1} / {pages}</p>', unsafe_allow_html=True)
        following.button('→', key='gallery_list_next', help='다음 작품 목록',
                         disabled=page == pages - 1, on_click=change_list_page, args=(1, pages), use_container_width=True)
    start = page * page_size
    with st.container(key='gallery_artwork_list'):
        for offset in range(start, min(start + page_size, len(slides)), 4):
            for column, index in zip(st.columns(4), range(offset, min(offset + 4, len(slides)))):
                item, path = slides[index]
                with column:
                    image = collection_views.thumbnail(str(path), path.stat().st_mtime_ns, 480, 360)
                    st.markdown(f'<div class="gallery-list-image"><img src="{image}" alt="{escape(display.title(item), quote=True)}"></div>', unsafe_allow_html=True)
                    st.button(display.title_ko(item), key=f"gallery_jump_{item['artwork_id']}",
                              help=display.title(item), on_click=on_select,
                              args=(str(item["artwork_id"]),), use_container_width=True)
                    with st.container(key=f"gallery_caption_{item['artwork_id']}"):
                        english = escape(item.get('title', 'Untitled'), quote=True)
                        artist = escape(item.get('artist', '작가 미상'))
                        date = escape(display.date_label(item))
                        st.markdown(f'<div class="gallery-list-label"><div class="gallery-list-english" title="{english}">{english}</div><div class="gallery-list-artist">{artist}</div><div class="gallery-list-date">{date}</div></div>', unsafe_allow_html=True)
