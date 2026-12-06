"""Compact citations for display only; raw answers remain available to RAG parsers."""
import re
from html import escape

DOCUMENT_CITATION = re.compile(r'\[근거\s*(\d+(?:\s*,\s*\d+)*)\]')
IMAGE_CITATION = re.compile(r'\[이미지\s*분석\]')
TOKEN = r'(?:\[근거\s*\d+(?:\s*,\s*\d+)*\]|\[이미지\s*분석\])'
CLOSING_PUNCTUATION = '.!?。！？,，;；:：…)]}”’"\'」』】）》'
BEFORE_PUNCTUATION = re.compile(
    r'[ \t]*(' + TOKEN + r'(?:[ \t]*' + TOKEN + r')*)[ \t]*'
    r'((?:\*\*|__|[' + re.escape(CLOSING_PUNCTUATION) + r'])+)')
CITATION_RUN = re.compile(TOKEN + r'(?:[ \t]*' + TOKEN + r')*')

def document_marker(indices):
    return ', '.join(str(i) for i in indices)

def inline_marker(indices):
    numbers=list(dict.fromkeys(str(i) for i in indices))
    return '<sup class="source-footnote">' + ', '.join(numbers) + '</sup>'

def image_footnote_number(sources=(), text=''):
    numbers=[int(i) for match in DOCUMENT_CITATION.finditer(text) for i in re.findall(r'\d+',match[1])]
    for source in sources:
        if source.get('source_type') == 'image_analysis':continue
        for value in source.get('indices') or [source.get('index')]:
            if str(value).isdigit():numbers.append(int(value))
    return max(numbers,default=0)+1

def format_citations(text, sources=()):
    # Code samples are user-visible content, not prose citations.
    parts = re.split(r'(```[\s\S]*?```|`[^`\n]+`)', text)
    for i in range(0,len(parts),2):
        chunk=parts[i]
        while True:
            moved=BEFORE_PUNCTUATION.sub(lambda match: match[2]+match[1],chunk)
            if moved==chunk:break
            chunk=moved
        # Model HTML is escaped; only our numeric superscript is inserted as HTML.
        chunk=escape(chunk,quote=False)
        def replace_run(match):
            numbers=[]
            for token in re.finditer(TOKEN,match[0]):
                if IMAGE_CITATION.fullmatch(token[0]):
                    numbers.append(str(image_footnote_number(sources,text)))
                else:
                    numbers.extend(re.findall(r'\d+',token[0]))
            return inline_marker(numbers)
        parts[i]=CITATION_RUN.sub(replace_run,chunk)
    return ''.join(parts)
