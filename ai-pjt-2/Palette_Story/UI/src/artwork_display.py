"""Display-only translations and dates; source metadata and embeddings stay intact."""
import re

# Korean reading translations, not claims of official museum titles.
TRANSLATIONS = dict(line.split('|', 1) for line in '''65821|구성 1번: 회색과 빨강
109819|노랑·검정·파랑·빨강·회색의 마름모 구성
198905|타조알 잔과 휘트필드 가문의 유산이 있는 정물
228951|시노부구사 무늬와 신코킨슈의 시
14586|시인의 정원
9021|마법에 걸린 방앗간
16571|생라자르역에 도착하는 노르망디 열차
36678|체리를 든 소녀
53058|콩피에뉴 숲
56905|야상곡: 파랑과 금빛 — 사우샘프턴 수역
65709|작업실의 화가
80084|십자가에 못 박힌 그리스도
81555|푸르네즈 식당에서의 점심: 뱃사람들의 점심
95654|호숫가에서
100476|카바송의 해변
110759|알레산드로 데 메디치
111478|윌리엄 맥닐 휘슬러 박사의 초상
152851|카이로의 반란을 위한 습작
25865|청어 그물
28849|도시 공원
64729|타폰스프링스의 이른 아침
76571|코토팍시 풍경
90048|멀리서 본 나이아가라 폭포
120154|딸기와 견과류 등이 있는 정물
156596|과일 정물
259839|시장에 간 작은 돼지
35620|모란과 목련과 민들레
149075|조공을 바치는 사절들
46477|관앵무새와 국화
81505|사자 사냥
110663|자우르와 하산의 전투
81503|사자에게 공격받는 아랍 기병
71573|휴일
74967|별들 사이에 모인 운명의 여신들
203330|성 프란치스코의 환시
111418|판테아와 키루스와 아라스파스
62450|과일 바구니와 아스파라거스 다발이 있는 정물
32091|천사들과 함께 있는 성모와 아기 예수
15305|성 프란치스코의 경배를 받는 성모와 아기 예수
44826|폴리크라테스와 어부
44829|폴리크라테스의 십자가형
47159|온유
8034|성 아우구스티누스와 성 베드로
16192|옥좌에 앉은 주교 성인
41217|성령 강림
59971|세례자 성 요한과 알렉산드리아의 성 카타리나
65847|가족의 식사
80542|그리스도 애도
80567|풍경
93784|5월의 축제
105698|점쟁이
109220|목자들에게 전해진 탄생 소식
111608|페르시아 왕을 죽이는 헤라클리우스 황제
111609|예루살렘 입성이 거부된 헤라클리우스 황제
188974|어린 세례자 요한·성 체칠리아·천사들과 함께 있는 성모와 아기 예수
222003|거위들
16197|그리스도의 세례
16200|그리스도와 사마리아 여인
16205|예수의 탄생
16207|나를 만지지 마라
30365|몰타 기사단 총장 마르틴 데 레딘의 초상
46382|술 마시는 님프와 사티로스
46383|바쿠스의 축제
53064|스트라토니케를 그리워하는 안티오코스
146953|초원 울타리 옆의 암소 두 마리와 어린 황소
5848|파트모스섬의 성 요한이 있는 풍경
9672|아이들을 맞이하는 그리스도
43145|행렬이 있는 델포이 풍경
93372|수염 난 남자의 두상 습작
28874|루뱅의 성 알베르트
25790|성체 경배
209969|사냥꾼들이 있는 풍경
213758|광야의 세례자 성 요한
64996|베누스에게 꾸지람을 듣는 유피테르
vangogh_irises_1890|붓꽃
vangogh_starry_night_1889|별이 빛나는 밤
vangogh_bedroom_1889|침실
vangogh_sunflowers_1888|해바라기
vangogh_cafe_terrace_1888|밤의 카페 테라스
vangogh_night_cafe_1888|밤의 카페
vangogh_almond_blossom_1890|꽃 피는 아몬드나무
vangogh_wheatfield_crows_1890|까마귀가 나는 밀밭
monet_impression_sunrise_1872|인상, 해돋이
monet_water_lily_pond_1899|수련 연못
monet_water_lilies_1916|수련
monet_woman_parasol_1875|양산을 든 여인 — 모네 부인과 아들
monet_rouen_cathedral_1894|루앙 대성당
monet_houses_parliament_1904|국회의사당, 안개 속 햇빛 효과
monet_poppies_1873|양귀비 들판
monet_bridge_argenteuil_1874|아르장퇴유의 다리
rembrandt_night_watch_1642|야경
rembrandt_prodigal_son_1669|돌아온 탕자
rembrandt_jewish_bride_1665|유대인 신부
vermeer_girl_pearl_earring_1665|진주 귀걸이를 한 소녀
vermeer_milkmaid_1660|우유 따르는 여인
vermeer_view_delft_1660|델프트 풍경
vermeer_art_of_painting_1666|회화의 기술
matisse_harmony_in_red_1908|붉은색의 조화
klimt_the_kiss_1908|키스
kandinsky_yellow_red_blue|노랑·빨강·파랑'''.splitlines())

MONTHS = {name: i for i, name in enumerate(('January','February','March','April','May','June','July','August','September','October','November','December'), 1)}

def title_ko(artwork):
    return artwork.get('title_ko') or TRANSLATIONS.get(str(artwork['artwork_id']), '한국어 제목 미등록')

def title(artwork):
    return f"{title_ko(artwork)} · {artwork.get('title', 'Untitled')}"

def date_label(artwork):
    raw = str(artwork.get('date_display') or artwork.get('year') or '').strip()
    if not raw or 'unknown' in raw.lower():
        return '제작 시기 미상'
    if ',' in raw:
        raw = raw.rsplit(',', 1)[-1].strip()
    uncertain = '?' in raw
    approximate = bool(re.search(r'\bc\.|\babout\b|\bcirca\b', raw, re.I))
    century = re.search(r'(\d+)(?:st|nd|rd|th) century', raw, re.I)
    decade = re.search(r'(\d{4})s', raw)
    period = re.search(r'(\d{4})\s*[–−-]\s*(\d{2,4})', raw)
    if century:
        result = f'{century[1]}세기'
    elif decade:
        result = f'{decade[1]}년대'
    elif period:
        start, end = int(period[1]), int(period[2])
        if len(period[2]) == 2:
            end += start // 100 * 100
            if end < start: end += 100
        result = f'{start}–{end}년'
    else:
        year = re.search(r'\b\d{4}\b', raw)
        if not year: return raw
        result = f'{year[0]}년'
        month = next((n for name, n in MONTHS.items() if name.lower() in raw.lower()), None)
        if month: result += f' {month}월'
    return result + ('경' if approximate else '') + (' (추정)' if uncertain else '')

def label(artwork):
    return f'{title(artwork)} ({date_label(artwork)})'
