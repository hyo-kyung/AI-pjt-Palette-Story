"""Scroll once after a completed search; ordinary widget reruns do not move the page."""
import streamlit.components.v1 as components

def scroll_to_search_results():
    components.html('''<script>
    let attempts=0;
    function scrollToResults(){
      try{
        const target=window.parent.document.getElementById('palette-search-results');
        if(target){
          const reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
          target.scrollIntoView({behavior:reduced?'auto':'smooth',block:'start'});
          return;
        }
      }catch(error){return;}
      if(++attempts<20)setTimeout(scrollToResults,100);
    }
    requestAnimationFrame(()=>requestAnimationFrame(scrollToResults));
    </script>''',height=0)


def scroll_to_artwork_detail():
    components.html('''<script>
    let attempts=0;
    function scrollToResults(){
      try{
        const target=window.parent.document.getElementById('palette-artwork-detail');
        if(target){
          const reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
          target.scrollIntoView({behavior:reduced?'auto':'smooth',block:'start'});
          return;
        }
      }catch(error){return;}
      if(++attempts<20)setTimeout(scrollToResults,100);
    }
    requestAnimationFrame(()=>requestAnimationFrame(scrollToResults));
    </script>''',height=0)
