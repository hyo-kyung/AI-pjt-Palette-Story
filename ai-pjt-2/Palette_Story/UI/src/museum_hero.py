"""Fixed artwork masthead, independent of gallery selection and slide position."""
import base64
import random
from html import escape
from io import BytesIO
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
from PIL import Image, ImageOps
import artworks
import artwork_display as display

HERO_KEY = "palette_hero_artwork"

def choose_background(items):
    image_dir = Path(__file__).parent.parent / "data" / "images"
    candidates = []
    for artwork in items:
        for extension in (".jpg", ".jpeg", ".png", ".webp"):
            path = image_dir / f"{artwork['artwork_id']}{extension}"
            if path.is_file():
                candidates.append((artwork, path))
                break
    if not candidates:
        return None, Path(__file__).parent / "assets" / "hero_starry_night.jpg"
    chosen = next((item for item in candidates if str(item[0]['artwork_id']) == st.session_state.get(HERO_KEY)), None)
    if chosen is None:
        chosen = random.choice(candidates)
        st.session_state[HERO_KEY] = str(chosen[0]['artwork_id'])
    return chosen

@st.cache_data(show_spinner=False)
def hero_document(path, modified, credit):
    with Image.open(path) as original:
        artwork_image = ImageOps.exif_transpose(original).convert("RGB")
        artwork_image.thumbnail((2000, 1400))
        buffer = BytesIO()
        artwork_image.save(buffer, format="JPEG", quality=86)
    image = base64.b64encode(buffer.getvalue()).decode("ascii")
    return """<!doctype html><html lang="ko"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>
    @import url('https://spoqa.github.io/spoqa-han-sans/css/SpoqaHanSansNeo.css');
    *{box-sizing:border-box}html,body{margin:0;padding:0;background:#111923}
    .hero{position:relative;height:540px;overflow:hidden;color:#fff;
      background-image:linear-gradient(90deg,rgba(4,12,20,.7),rgba(4,12,20,.22)),
      url(data:image/jpeg;base64,IMAGE_DATA);background-size:cover;background-position:center 43%;
      font-family:'Spoqa Han Sans Neo','Malgun Gothic',sans-serif;}
    .content{position:relative;z-index:1;height:100%;padding:44px clamp(24px,4vw,72px);
      display:flex;flex-direction:column;justify-content:center;align-items:flex-start;}
    .eyebrow{font-size:17px;letter-spacing:.18em;margin:0 0 22px;color:#f2f0e8;}
    h1{font-family:Arial,'Spoqa Han Sans Neo',sans-serif;font-weight:800;
      font-size:clamp(58px,10.5vw,174px);line-height:.92;letter-spacing:-.065em;
      margin:0;color:white;text-shadow:0 2px 24px rgba(0,0,0,.2);}
    .subtitle{font-size:clamp(17px,1.8vw,25px);line-height:1.6;margin:28px 0 0;color:#fff;}
    .credit{position:absolute;right:24px;bottom:18px;left:24px;text-align:right;
      margin:0;font-size:11px;line-height:1.6;color:#fff;}
    @media(max-width:640px){.content{padding:32px 22px}.eyebrow{font-size:14px}
      h1{font-size:clamp(52px,15vw,88px);line-height:.98;letter-spacing:-.06em}
      h1 span{display:block}.subtitle{font-size:17px;max-width:250px}
      .hero{background-position:58% center}.credit{text-align:left;font-size:10px}}
    </style></head><body>
    <header class="hero" aria-label="Palette Story 미술관 소개">
      <div class="content"><p class="eyebrow">색으로 만나는 미술관</p>
      <h1>PALETTE <span>STORY</span></h1>
      <p class="subtitle">한 점의 그림, 그 안에 담긴 색의 이야기.</p></div>
      <p class="credit">ARTWORK_CREDIT<br>상단 배경은 작품의 일부를 보여줍니다.</p>
    </header></body></html>""".replace("IMAGE_DATA", image).replace("ARTWORK_CREDIT", escape(credit))

def render_hero():
    # Isolate typography from Streamlit's Markdown and inherited heading styles.
    artwork, path = choose_background(artworks.load_artworks())
    credit = (f"{artwork.get('artist', '작가 미상')} · {display.title(artwork)} · "
              f"{display.date_label(artwork)}" if artwork else "Vincent van Gogh · 별이 빛나는 밤 · The Starry Night · 1889년")
    components.html(hero_document(str(path), path.stat().st_mtime_ns, credit), height=540, scrolling=False)
