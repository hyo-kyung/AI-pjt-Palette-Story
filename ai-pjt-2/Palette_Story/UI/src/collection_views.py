"""Collection cards, image previews and a local daily palette recommendation page."""
import base64
import json
import math
import random
import re
from html import escape
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
import streamlit as st
import streamlit.components.v1 as components
import artwork_display as display

BASE = Path(__file__).parent.parent
result_card_component = components.declare_component('palette_result_card',path=str(Path(__file__).parent/'result_card'))

def image_path(artwork):
    for extension in ('.jpg','.jpeg','.png','.webp'):
        path = BASE/'data/images'/f"{artwork['artwork_id']}{extension}"
        if path.is_file(): return path
    return None

@st.cache_data(show_spinner=False)
def thumbnail(path, modified, width=700, height=500):
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert('RGB')
        image.thumbnail((width,height))
        buffer = BytesIO(); image.save(buffer,format='JPEG',quality=85)
    return 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')

@st.cache_data(show_spinner=False)
def load_palettes(path, modified):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def palettes():
    path = BASE/'data/artwork_colors.json'
    return load_palettes(str(path),path.stat().st_mtime_ns) if path.is_file() else {}

def valid_hex(value):
    return bool(re.fullmatch(r'#[0-9a-fA-F]{6}',str(value)))

def select_color(value):
    st.session_state['palette_target_color'] = value

def render_palette(artwork, key, interactive=False):
    colors = palettes().get(str(artwork['artwork_id']),{}).get('palette',[])
    colors = [c for c in colors if valid_hex(c.get('hex'))]
    if not colors:
        st.caption('저장된 색채 분석 결과가 없습니다.'); return
    for index, (col, color) in enumerate(zip(st.columns(len(colors)),colors)):
        with col:
            hex_code = color['hex']
            st.markdown(f'<div class="palette-swatch" style="background:{hex_code}" title="{hex_code}"></div>',unsafe_allow_html=True)
            if interactive:
                st.button(hex_code,key=f'{key}_{index}_{hex_code}',on_click=select_color,args=(hex_code,),use_container_width=True)
            else:
                st.caption(hex_code)
            st.caption(f"{float(color.get('ratio',0)):.1f}%")

def render_thumbnail(artwork):
    path=image_path(artwork)
    if not path:
        st.markdown('<div class="collection-thumbnail collection-missing">등록된 이미지가 없습니다.</div>',unsafe_allow_html=True)
        return
    image=thumbnail(str(path),path.stat().st_mtime_ns)
    st.markdown(f'<div class="collection-thumbnail"><img src="{image}" alt="{escape(display.title(artwork),quote=True)}"></div>',unsafe_allow_html=True)

def render_card_title(artwork):
    st.markdown(
        f'<div class="collection-card-title" title="{escape(display.title(artwork),quote=True)}">'
        f'<strong>{escape(display.title_ko(artwork))}</strong>'
        f'<span>{escape(artwork.get("title","Untitled"))}</span></div>',unsafe_allow_html=True)

def korean_preview_description(artwork, include_link_hint=True):
    if artwork.get('description_ko'):
        return artwork['description_ko']
    description = (f"「{display.title_ko(artwork)}」는 {artwork.get('artist','작가 미상')}의 작품입니다. "
                   f"제작 시기는 {display.date_label(artwork)}입니다.")
    colors = palettes().get(str(artwork['artwork_id']),{}).get('palette',[])
    codes = [str(c['hex']) for c in colors if valid_hex(c.get('hex'))][:3]
    if codes:
        description += f" 이미지에서 추출한 주요 색상은 {', '.join(codes)}입니다."
    return description + (' 자세히 보기에서 작품 정보와 색채 감상 가이드를 확인해 보세요.' if include_link_hint else '')

def set_preview(key, opened):
    st.session_state[f'{key}_preview_open'] = opened

def preview_link(key):
    with st.container(key=f'{key}_arrow_link'):
        st.button('자세히 보기 →',key=f'{key}_preview_link',on_click=set_preview,args=(key,True))
    return st.session_state.get(f'{key}_preview_open',False)

def render_detail_image(artwork):
    path=image_path(artwork)
    if path:
        image=thumbnail(str(path),path.stat().st_mtime_ns,1200,900)
        st.markdown(f'<figure class="artwork-detail-image"><img src="{image}" alt="{escape(display.title(artwork),quote=True)}"></figure>',unsafe_allow_html=True)
        st.caption(display.title(artwork))
        if st.button('그림 확대 ↗',key=f"zoom_open_{artwork['artwork_id']}"):
            show_artwork_zoom(artwork)

@st.dialog('작품 크게 보기',width='large')
def show_artwork_zoom(artwork):
    path=image_path(artwork)
    if not path:
        st.info('등록된 작품 이미지가 없습니다.');return
    st.write(display.title(artwork))
    st.caption(f"{artwork.get('artist','작가 미상')} · {display.date_label(artwork)}")
    image=thumbnail(str(path),path.stat().st_mtime_ns,2400,1800)
    # Constrain Streamlit's layout wrappers as well as the artwork canvas.
    st.html("""<style>
    [role="dialog"]:has(.large-artwork-viewer) {
      width:min(1100px,calc(100vw - 32px)) !important;
      max-width:calc(100vw - 32px) !important;min-width:0 !important;
      box-sizing:border-box !important;margin-inline:auto !important;
    }
    [role="dialog"]:has(.large-artwork-viewer) [data-testid="stVerticalBlock"],
    [role="dialog"]:has(.large-artwork-viewer) [data-testid="stVerticalBlockBorderWrapper"],
    [role="dialog"]:has(.large-artwork-viewer) [data-testid="stElementContainer"],
    [role="dialog"]:has(.large-artwork-viewer) [data-testid="stLayoutWrapper"],
    [role="dialog"]:has(.large-artwork-viewer) [data-testid="stHtml"] {
      width:100% !important;max-width:100% !important;min-width:0 !important;
      box-sizing:border-box !important;
    }
    </style>""")
    with st.container(key='artwork_zoom_image'):
        st.html(f'<div class="large-artwork-viewer" role="img" aria-label="{escape(display.title(artwork),quote=True)}" style="display:block;box-sizing:border-box;min-width:0;width:100%;max-width:100%;height:min(65vh,720px);margin:0;padding:0;background-color:#0d120e;background-image:url({image});background-repeat:no-repeat;background-size:contain;background-position:50% 50%"></div>', width='stretch')


def render_preview(artwork,key,on_select):
    with st.container(key=f'{key}_preview'):
        st.markdown('**작품 미리보기**')
        picture, information=st.columns([1,1.6],gap='large')
        with picture:
            path=image_path(artwork)
            if path:
                image=thumbnail(str(path),path.stat().st_mtime_ns,800,700)
                st.markdown(f'<div class="artwork-preview-image"><img src="{image}" alt="{escape(display.title(artwork),quote=True)}"></div>',unsafe_allow_html=True)
        with information:
            st.subheader(display.title_ko(artwork))
            st.caption(artwork.get('title','Untitled'))
            st.caption(f"작가: {artwork.get('artist','작가 미상')} · 제작 시기: {display.date_label(artwork)}")
            st.write(korean_preview_description(artwork,include_link_hint=False))
            with st.container(key=f'{key}_detail_arrow_link'):
                st.button('작품 상세 페이지로 →',key=f'{key}_detail',on_click=on_select,args=(str(artwork['artwork_id']),))
                st.button('미리보기 접기 ↑',key=f'{key}_close',on_click=set_preview,args=(key,False))

def render_card(artwork, reason, key, on_select):
    path=image_path(artwork)
    event=result_card_component(
        title=display.title_ko(artwork),english=artwork.get('title','Untitled'),
        meta=f"{artwork.get('artist','작가 미상')} · {display.date_label(artwork)}",
        reason=(reason or korean_preview_description(artwork)).replace('**',''),
        image=thumbnail(str(path),path.stat().st_mtime_ns) if path else '',
        palette=palettes().get(str(artwork['artwork_id']),{}).get('palette',[]),
        key=f'{key}_result_component',default=None)
    if event is not None and event!=st.session_state.get(f'{key}_result_event'):
        st.session_state[f'{key}_result_event']=event
        set_preview(key,True)
    if st.session_state.get(f'{key}_preview_open',False):render_preview(artwork,key,on_select)

def lab(hex_code):
    rgb = [int(hex_code[i:i+2],16)/255 for i in (1,3,5)]
    r,g,b = [v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    xyz = ((.4124564*r+.3575761*g+.1804375*b)/.95047,
           .2126729*r+.7151522*g+.072175*b,
           (.0193339*r+.119192*g+.9503041*b)/1.08883)
    x,y,z = [v**(1/3) if v>(6/29)**3 else v/(3*(6/29)**2)+4/29 for v in xyz]
    return 116*y-16,500*(x-y),200*(y-z)

def recommend_by_color(items, data, selected, limit=8):
    target = lab(selected); ranked=[]
    for artwork in items:
        colors=data.get(str(artwork['artwork_id']),{}).get('palette',[])
        best=None
        for color in colors:
            if not valid_hex(color.get('hex')): continue
            distance=math.dist(target,lab(color['hex']))
            if distance>35: continue
            ratio=max(0,min(1,float(color.get('ratio',0))/100))
            score=math.exp(-distance/15)*(.7+.3*ratio)
            if best is None or score>best[0]: best=(score,color['hex'],distance)
        if best:ranked.append((best[0],str(artwork['artwork_id']),artwork,best[1]))
    ranked.sort(key=lambda row:(-row[0],row[1]))
    return [(row[2],row[3]) for row in ranked[:limit]]

def refresh_featured():
    st.session_state.pop('palette_featured_ids',None)

def choose_featured(available):
    by_id={str(a['artwork_id']):a for a in available}
    count=min(6,len(by_id))
    if not count:return []
    chosen=st.session_state.get('palette_featured_ids',[])
    if (len(chosen)!=count or len(set(chosen))!=count
            or any(artwork_id not in by_id for artwork_id in chosen)):
        chosen=random.sample(list(by_id),count)
        st.session_state['palette_featured_ids']=chosen
    return [by_id[artwork_id] for artwork_id in chosen]

def render_color_page(items,on_select):
    st.header('추천 색상표')
    st.caption('COLOR EXPLORE · 작품 속 색을 골라 나만의 그림을 찾아보세요.')
    data=palettes()
    available=[a for a in items if data.get(str(a['artwork_id']),{}).get('palette') and image_path(a)]
    if not available:
        st.info('저장된 색상표가 없습니다. 먼저 작품 색채 분석을 실행해 주세요.');return
    st.button('다른 추천 작품 보기',key='shuffle_featured',on_click=refresh_featured)
    featured=choose_featured(available)
    for start in range(0,len(featured),3):
        previews=[]
        for col,artwork in zip(st.columns(3),featured[start:start+3]):
            with col:
                with st.container(border=True,key=f"palette_grid_{artwork['artwork_id']}"):
                    daily_key=f"daily_{artwork['artwork_id']}"
                    render_thumbnail(artwork)
                    render_card_title(artwork)
                    st.caption(display.date_label(artwork))
                    opened=preview_link(daily_key)
                    render_palette(artwork,daily_key,interactive=True)
                    if opened:previews.append((artwork,daily_key))
        for artwork,daily_key in previews:
            render_preview(artwork,daily_key,on_select)
    st.header('나만의 색상표')
    st.color_picker('원하는 색상',value='#6487AB',key='palette_target_color')
    st.caption('색상 선택기를 사용하거나, 위 작품 색상표의 HEX 버튼을 누르세요.')
    target=st.session_state['palette_target_color']
    st.subheader(f'{target} 색상과 어울리는 작품')
    st.caption('저장된 대표색의 CIELAB 색 차이와 픽셀 비율로 추천합니다. 색 차이가 큰 작품은 제외합니다.')
    results=recommend_by_color(items,data,target)
    if not results:st.info('가까운 색상의 작품이 없습니다. 다른 색을 골라 보세요.')
    for artwork,matched in results:
        render_card(artwork,f'선택한 색상 {target}과 가까운 대표색 {matched}이 포함된 작품입니다.',
                    f"color_{artwork['artwork_id']}",on_select)
