# -*- coding: utf-8 -*-
"""복지생존백과 새 공고 수집기

공공 자료(정부24, 기업마당, 한국콘텐츠진흥원, K-Startup, 마이홈)를 받아 창작자에게 맞는 것만 골라 feed.json 하나로 만든다.
파이썬 기본 기능만 쓴다. 따로 설치할 것이 없다.

  python3 collect.py                실제로 받아서 feed.json 을 고친다
  python3 collect.py --check        받아 보기만 하고 파일은 고치지 않는다

인증키는 환경 변수로만 받는다. 파일에 적지 않고, 화면에도 찍지 않는다.
  DATA_GO_KR_KEY   공공데이터포털 (정부24 공공서비스 정보, 마이홈 공공주택 모집공고, K-Startup 사업공고). 키는 하나지만 자료마다 활용신청을 따로 한다
  BIZINFO_KEY      기업마당 (지원사업정보)
  KOCCA_KEY        한국콘텐츠진흥원 (지원사업공고)
없는 키는 건너뛴다. 한 곳이 고장 나면 그곳 것은 지난번에 받은 것을 그대로 두고 나머지만 고친다.
"""
import json, os, re, sys, time, html, datetime as dt
import urllib.request, urllib.parse, urllib.error
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
KST = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime.now(KST)
if os.environ.get('FEED_TODAY'):                       # 시험할 때 날짜를 정한다
    NOW = dt.datetime.fromisoformat(os.environ['FEED_TODAY']).replace(tzinfo=KST)
TODAY = NOW.date()
OUT = os.environ.get('FEED_OUT', os.path.join(HERE, 'feed.json'))

GOV24 = os.environ.get('GOV24_URL', 'https://api.odcloud.kr/api/gov24/v3/serviceList')
BIZ = os.environ.get('BIZINFO_URL', 'https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do')
KOCCA = os.environ.get('KOCCA_URL', 'https://kocca.kr/api/pims/List.do')

MYHOME = os.environ.get('MYHOME_URL', 'https://apis.data.go.kr/1613000/HWSPR02/rsdtRcritNtcList')

KOCCA_RSS = os.environ.get('KOCCA_RSS_URL', 'https://www.kocca.kr/xml/rss/rss_pims.xml')
KSTART = os.environ.get('KSTART_URL', 'https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02')

CULTURE = os.environ.get('CULTURE_URL', 'https://api.kcisa.kr/')

NO_END_DAYS = 45      # 마감일이 없는 공고는 올라온 날부터 이만큼만 보여 준다
MAX_NEWS = 200        # 앱이 무거워지지 않게

# 창작자에게 맞는 공고를 고르는 낱말. 다른 낱말 속에 우연히 든 것(경'영상'담, 자'동화', 항'공연'구)은 앞뒤를 보고 거른다.
KEEP = re.compile('|'.join([
    r'출판', r'전자책', r'그림책', r'오디오북', r'(?<!자)동화(?!설비)', r'에세이', r'수필', r'독서', r'낭독', r'잡지', r'(?<!반)도서(?!\s*(지역|벽지|산간))', r'책방', r'서점(?!검)',
    r'웹툰', r'만화', r'웹소설', r'(?<!연)소설(?!비)', r'문학', r'문예', r'(?<!제)작가(?!능)', r'예술', r'창작', r'콘텐츠', r'스토리(?!지)', r'시나리오', r'극본',
    r'(?<!항)공연(?!구)', r'연극', r'뮤지컬', r'무용', r'국악', r'음악', r'음반', r'미술', r'전시\s*(지원|기획|공간|작품)', r'갤러리', r'(?<![조강검])사진(?!행|단|흥)', r'(?<![민국공])영화', r'(?<!경)영상(?!의학|진단)', r'다큐', r'로케이션',
    r'애니메이션', r'캐릭터', r'이모티콘', r'일러스트', r'크리에이터', r'1인\s*(미디어|창조|창작|출판)', r'게임', r'공예', r'디자이너', r'(문학|출판|도서|웹툰|만화|콘텐츠)\s*번역', r'번역가',
    r'문화\s*(예술|콘텐츠|산업|기술|활동|도시|유산|다양성)', r'(생활|지역|전통)\s*문화(?!\s*개선)', r'저작권', r'레지던시', r'프리랜서']))
# 이런 기관이 낸 공고는 제목에 위의 낱말이 없어도 넣는다
KEEP_ORG = re.compile(r'문화재단|문화관광재단|문화예술위원회|예술경영|예술인복지|출판문화|만화영상|문학번역|저작권위원회|영화진흥|영상위원회|공예.디자인')
DROP = re.compile(r'입찰|낙찰|용역|채용|합격|선정\s*결과|심사\s*결과|결과\s*(발표|공고|안내)|심사\s*위원|평가\s*위원|위원\s*(공개\s*)?모집|취소\s*공고|수행\s*기관|운영\s*기관|위탁\s*기관|주관\s*기관\s*모집|수요\s*조사|만족도|입점\s*기업|유공|포상|관광객|메뉴판|시험\s*성적|소상공인.{0,20}홍보|외국인\s*근로자')
# 해외 박람회 참가 공고는 거의 다 제조업체용이다. 책, 만화, 게임, 콘텐츠, 공예 쪽일 때만 남긴다
FAIR = re.compile(r'전시회|박람회|한국관|수출\s*컨소시엄|엑스포|시장\s*개척단|무역\s*사절단')
FAIR_OK = re.compile(r'도서전|북페어|출판|웹툰|만화|캐릭터|라이선싱|게임|애니메이션|콘텐츠|공예|미술|아트\s*페어|영화|음악|공연')

class Fail(Exception):
    pass


class NotYet(Fail):
    """키는 있지만 그 자료의 활용신청을 아직 하지 않았다."""


def culture_keys():
    """문화데이터광장은 자료마다 키가 다르다. 따로 넣어도, 한 칸에 모아 넣어도, 서로 바꿔 넣어도 된다."""
    out = []
    for n in ('CULTURE_JOB', 'CULTURE_PRESS', 'CULTURE_KEYS'): out += [k for k in (os.environ.get(n) or '').split() if k not in out]
    return out


def hide(text):
    """잘못되었을 때 찍는 글에 인증키가 섞이지 않게 한다."""
    t = str(text)
    for k in ('DATA_GO_KR_KEY', 'BIZINFO_KEY', 'KOCCA_KEY'):
        v = os.environ.get(k)
        if v:
            for x in {v, urllib.parse.quote(v, safe=''), urllib.parse.unquote(v)}:
                t = t.replace(x, '***')
    for v in culture_keys():
        for x in {v, urllib.parse.quote(v, safe='')}: t = t.replace(x, '***')
    return t[:300]


START = time.monotonic()
LIMIT = float(os.environ.get('FEED_LIMIT', '600'))      # 모두 합쳐 10분. 넘으면 남은 곳은 지난번 것을 그대로 두고 저장까지 마친다
SLOW = float(os.environ.get('FEED_SLOW', '75'))         # 한 번 받는 데 걸려도 되는 시간


def read(r):
    """대답을 아주 조금씩 흘려보내는 곳에 붙들리지 않게 한다."""
    t = time.monotonic(); b = []
    while True:
        x = r.read1(65536)
        if not x: return b''.join(b).decode('utf-8', 'replace')
        b.append(x)
        if time.monotonic() - t > SLOW: raise TimeoutError('너무 느림')


def get(url, params, tries=3):
    q = urllib.parse.urlencode(params, safe='')
    req = urllib.request.Request(url + '?' + q, headers={'User-Agent': 'bokji-feed/1.0', 'Accept': 'application/json'})
    last = None
    for n in range(tries):
        if time.monotonic() - START > LIMIT: raise last or Fail('정해 둔 시간을 넘김')
        try:
            with urllib.request.urlopen(req, timeout=40) as r: raw = read(r)
            break
        except urllib.error.HTTPError as e:
            body = ''
            try: body = e.read().decode('utf-8', 'replace')[:200]
            except Exception: pass
            last = Fail('HTTP %s %s' % (e.code, body))
            if e.code in (400, 401, 403): raise last
        except Exception as e:
            last = Fail(type(e).__name__ + ' ' + str(e))
        time.sleep(float(os.environ.get('FEED_WAIT', '4')) * (n + 1))
    else:
        raise last
    try:
        return json.loads(raw)
    except ValueError:
        m = re.search(r'(SERVICE_KEY\w*|DEADLINE_HAS_EXPIRED\w*|LIMITED_NUMBER\w*|[A-Z_]{8,}ERROR)', raw)
        raise Fail(m.group(1) if m else 'JSON 이 아닌 응답: ' + re.sub(r'\s+', ' ', raw)[:120])


def key(name):
    """공공데이터포털은 두 가지 모양(그대로 / 주소용)의 키를 준다. 어느 쪽을 넣어도 되게 한다."""
    v = (os.environ.get(name) or '').strip()
    return urllib.parse.unquote(v) if '%' in v else v


def clean(t, n=None):
    t = html.unescape(re.sub(r'<[^>]+>', ' ', str(t or '')))
    t = html.unescape(t)
    t = re.sub(r'[\u200b\ufeff\xa0]', ' ', t)
    t = re.sub(r'[ \t]+', ' ', t)
    t = re.sub(r'\s*\r?\n\s*', '\n', t).strip()
    if n:
        t = re.sub(r'\s+', ' ', t)
        if len(t) > n: t = t[:n].rsplit(' ', 1)[0] + ' …'
    return t


def day(t):
    """20270104, 2027-01-04, 2027.01.04, 27.01.04 를 모두 2027-01-04 로."""
    t = str(t or '')
    m = re.search(r'(20\d\d)\D{0,2}(\d\d?)\D{1,2}(\d\d?)', t) or re.search(r'(20\d\d)(\d\d)(\d\d)', t)
    if not m:
        m = re.search(r'(?<!\d)(\d\d)\.(\d\d?)\.(\d\d?)', t)
        if not m: return ''
        y, a, b = 2000 + int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        y, a, b = map(int, m.groups())
    try: return dt.date(y, a, b).isoformat()
    except ValueError: return ''


def span(t):
    p = re.split(r'\s*[~∼～]\s*', str(t or ''), maxsplit=1)
    return (day(p[0]), day(p[1]) if len(p) > 1 else '')


def good_url(u):
    """정부와 공공기관이 직접 운영하는 누리집만 남긴다."""
    u = html.unescape(str(u or '')).strip()
    if u.startswith('/'): return ''
    try: p = urllib.parse.urlsplit(u)
    except ValueError: return ''
    h = (p.hostname or '').lower()
    if p.scheme not in ('http', 'https'): return ''
    if re.search(r'\.(go|or|re|ac)\.kr$', h) or re.search(r'(^|\.)(kocca|gov|korea)\.kr$', h): return u
    return ''


def pick(d, *names):
    low = {k.lower(): v for k, v in d.items()}
    for n in names:
        v = low.get(n.lower())
        if v not in (None, ''): return v
    return ''


def squash(t):
    """같은 공고를 알아보려고 연도, 차수, 괄호, 띄어쓰기를 지운 이름."""
    t = re.sub(r'\[[^\]]*\]|\([^)]*\)|「|」|『|』|《|》', ' ', t)
    t = re.sub(r'(20)?\d\d\s*년(도)?|20\d\d|제?\s*\d+\s*(차|회|기)', ' ', t)
    t = re.sub(r'(재|추가|변경|수정|연장)?\s*(공고|공모(?!전)|모집|안내|신청|접수|참여자|참가자)', ' ', t)
    return re.sub(r'[^0-9A-Za-z가-힣]', '', t).lower()


def org_name(who, over):
    """수행 기관이 '직접수행'이나 '기초자치단체'로만 적혀 있으면 소관 기관 이름을 쓴다."""
    return over if over and who in ('', '직접수행', '직접 수행', '기초자치단체', '광역자치단체') else who or over


# ---------------------------------------------------------------- 자료마다 받는 법
def from_bizinfo():
    k = key('BIZINFO_KEY')
    if not k: return None
    d = get(BIZ, {'crtfcKey': k, 'dataType': 'json', 'searchCnt': '1000'})
    rows = d.get('jsonArray') if isinstance(d, dict) else d
    if isinstance(rows, dict): rows = rows.get('item') or []
    if rows is None: raise Fail('기업마당: ' + str(d)[:120])
    out = []
    for r in rows:
        a, b = span(pick(r, 'reqstBeginEndDe', 'reqstDt'))
        raw = str(pick(r, 'reqstBeginEndDe', 'reqstDt'))
        u = str(pick(r, 'pblancUrl', 'link'))
        if u.startswith('/'): u = 'https://www.bizinfo.go.kr' + u
        out.append(dict(id='b' + str(pick(r, 'pblancId', 'seq') or squash(str(pick(r, 'pblancNm')))), t=clean(pick(r, 'pblancNm', 'title')),
                        o=org_name(clean(pick(r, 'excInsttNm')), clean(pick(r, 'jrsdInsttNm', 'author'))), a=a, b=b,
                        w='' if (a or b) else clean(raw, 40), u=u, r=day(pick(r, 'creatPnttm', 'pubDate')),
                        d=clean(pick(r, 'bsnsSumryCn', 'description'), 140), s='biz'))
    if os.environ.get('FEED_SHOW') == 'true':              # 고르는 기준을 손볼 때, 받은 제목을 모두 찍어 본다
        for x in out: print('@@%s|%s|%s|%s' % (x['b'] or x['w'], x['o'], x['t'], x['r']))
    return out


def from_kocca_rss():
    """콘텐츠진흥원이 누구나 받아 보라고 열어 둔 지원사업 RSS. 지금 접수 중인 공고의 제목, 주소, 올린 날만 온다. 마감일은 없다.
    오픈 API 는 이용약관이 결과를 저장하거나 전송하지 못하게 해서 쓰지 않는다."""
    err = None
    for n in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(KOCCA_RSS, headers={'User-Agent': 'bokji-feed/1.0'}), timeout=40) as r: raw = read(r)
            root = ET.fromstring(raw); break
        except Exception as e:
            err = e; time.sleep(float(os.environ.get('FEED_WAIT', '4')) * (n + 1))
    else: raise Fail('콘텐츠진흥원 RSS: %s %s' % (type(err).__name__, err))
    if root.find('channel') is None: raise Fail('콘텐츠진흥원 RSS: 모양이 바뀜')
    out = []
    for i in root.iter('item'):
        u = (i.findtext('link') or '').strip(); m = re.search(r'intcNo=(\w+)', u); d = i.findtext('pupDate') or i.findtext('pubDate') or ''
        if m: u = 'https://www.kocca.kr/kocca/pims/view.do?intcNo=%s&menuNo=204104' % m.group(1)
        out.append(dict(id='k' + (m.group(1) if m else squash(i.findtext('title') or '')), t=re.sub(r'\s*\(?[^\s()]*\.\.\.$', ' …', clean(i.findtext('title'))), o='한국콘텐츠진흥원', a='', b='', w='접수 중', u=u, r=day(d), d='', s='kocca'))
    return out


def from_kocca():
    k = key('KOCCA_KEY')
    if not k: return from_kocca_rss()
    out = []; page = 1
    since = (TODAY - dt.timedelta(days=120)).strftime('%Y%m%d')
    while page <= 10:
        d = get(KOCCA, {'serviceKey': k, 'pageNo': page, 'numOfRows': 100, 'viewStartDt': since})
        box = d.get('INFO', d) if isinstance(d, dict) else {}
        rows = pick(box, 'list', 'List', 'items') or []
        if isinstance(rows, dict): rows = [rows]
        code = str(pick(box, 'resultCode', 'code'))
        if not rows and code and code not in ('00', '0', '200', 'INFO-000', 'OK'):
            raise Fail('콘텐츠진흥원: %s %s' % (code, clean(pick(box, 'resultMgs', 'resultMsg', 'message'), 80)))
        for r in rows:
            u = str(pick(r, 'link', 'url'))
            if u.startswith('/'): u = 'https://www.kocca.kr' + u
            out.append(dict(id='k' + str(pick(r, 'intcNoSeq', 'intcNo') or squash(str(pick(r, 'title')))), t=clean(pick(r, 'title', 'subject')), o='한국콘텐츠진흥원',
                            a=day(pick(r, 'startDt')), b=day(pick(r, 'endDt')), w='', u=u, r=day(pick(r, 'regDate', 'regDt')),
                            d=clean(pick(r, 'content'), 140), s='kocca'))
        if len(rows) < 100: break
        page += 1
    return out


DENIED = re.compile(r'HTTP 40[13]|ACCESS_DENIED|NOT_REGISTERED|PERMISSION_DENIED|등록되지|유효하지')


def ask(info, url, params):
    """공공데이터포털은 자료마다 활용신청을 따로 받는다. 한 번도 받아 본 적이 없는 자료가 막히면 고장으로 치지 않는다."""
    try: return get(url, params)
    except Fail as e:
        if DENIED.search(str(e)) and not info.get('at'): raise NotYet(str(e))
        raise


SIDO = [('서울', '서울'), ('부산', '부산'), ('대구', '대구'), ('인천', '인천'), ('대전', '대전'), ('울산', '울산'), ('세종', '세종'), ('경기', '경기'), ('강원', '강원'),
        ('충청북도', '충북'), ('충북', '충북'), ('충청남도', '충남'), ('충남', '충남'), ('전북', '전북'), ('전라북도', '전북'), ('전남', '전남'), ('전라남도', '전남'), ('광주', '광주'),
        ('경상북도', '경북'), ('경북', '경북'), ('경상남도', '경남'), ('경남', '경남'), ('제주', '제주')]


def sido(name, city=''):
    """'경기도'를 '경기'로. 전남광주통합특별시는 구 이름이 있으면 광주로 본다."""
    if name.startswith('전남광주'): return '광주' if city.endswith('구') else '전남'
    for a, b in SIDO:
        if name.startswith(a): return b
    return ''


def won(v):
    v = re.sub(r'[^0-9]', '', str(v or ''))
    return int(v) if v else 0


def from_myhome(info):
    """마이홈의 공공임대주택 모집공고. 단지마다 한 줄씩 오므로 공고 하나로 묶는다. 접수가 끝난 것은 버린다."""
    k = key('DATA_GO_KR_KEY')
    if not k: return None
    a = (TODAY.replace(day=1) - dt.timedelta(days=240)).strftime('%Y%m')      # 상시모집은 몇 달 전에 낸 공고가 아직 살아 있다
    rows = []; page = 1; total = None
    while page <= 60:
        d = ask(info, MYHOME, {'serviceKey': k, 'pageNo': page, 'numOfRows': 500, 'yearMtBegin': a, 'yearMtEnd': TODAY.strftime('%Y%m')})
        d = d.get('response', d) if isinstance(d, dict) else {}
        code = str((d.get('header') or {}).get('resultCode', ''))
        if code not in ('00', '0', '03', ''):
            m = '%s %s' % (code, (d.get('header') or {}).get('resultMsg'))
            raise (NotYet if DENIED.search(m) and not info.get('at') else Fail)('마이홈: ' + m)
        body = d.get('body') or {}
        got = body.get('item') or (body.get('items') or {}) or []
        if isinstance(got, dict): got = got.get('item', [got] if got.get('pblancId') else [])
        if isinstance(got, dict): got = [got]
        rows += got; total = won(body.get('totalCount'))
        if not got or len(rows) >= total: break
        page += 1
    if not rows: raise Fail('마이홈: 받은 공고가 하나도 없음')
    if total and len(rows) < total * .9: raise Fail('마이홈: %d건 가운데 %d건만 받음' % (total, len(rows)))
    old = {str(r.get('beforePblancId')) for r in rows if r.get('beforePblancId')}      # 정정공고가 나오면 앞 공고는 버린다
    by = {}
    for r in rows: by.setdefault(str(r.get('pblancId')), []).append(r)
    out = []
    for i, g in by.items():
        r = g[0]; b = max(day(x.get('endDe')) for x in g); s = min([day(x.get('beginDe')) for x in g if day(x.get('beginDe'))] or [''])
        t = clean(r.get('pblancNm'))
        if i in old or not i or not t or not b or b < TODAY.isoformat(): continue
        at = {}
        for x in g:
            q = sido(clean(x.get('brtcNm')), clean(x.get('signguNm')))
            if q: at.setdefault(q, []).append(clean(x.get('signguNm')))
        if not at:
            m = re.search(r'\[\s*(서울|부산|대구|인천|대전|울산|세종|경기|강원|충북|충남|전북|전남|광주|경북|경남|제주)', t)
            if m: at[m.group(1)] = []
        u = good_url(pick(r, 'pcUrl')) or 'https://www.myhome.go.kr/hws/portal/sch/selectRsdtRcritNtcDetailView.do?pblancId=' + urllib.parse.quote(i)
        dep = [won(x.get('rentGtn')) for x in g if won(x.get('rentGtn'))]; rent = [won(x.get('mtRntchrg')) for x in g if won(x.get('mtRntchrg'))]
        out.append(dict(id='h' + i, t=t, o=clean(r.get('suplyInsttNm')), k=clean(r.get('suplyTyNm')).replace('(예비)', '').replace('다가구임대', '매입임대'), h=clean(r.get('houseTyNm')), p=sorted(at),
                        g=sorted({c for v in at.values() for c in v if c})[:12], a=s, b=b, n=sum(won(x.get('sumSuplyCo')) for x in g),
                        d=min(dep) if dep else 0, m=min(rent) if rent else 0, u=u))
    print('   마이홈 %d줄, 공고 %d건' % (len(rows), len(by)))
    return sorted(out, key=lambda x: (x['b'], x['t']))[:400]


def from_kstartup(info):
    """창업진흥원 K-Startup 의 모집 중인 사업공고."""
    k = key('DATA_GO_KR_KEY')
    if not k: return None
    out = []; page = 1
    while page <= 20:
        d = ask(info, KSTART, {'serviceKey': k, 'page': page, 'perPage': 100, 'returnType': 'json', 'cond[rcrt_prgs_yn::EQ]': 'Y'})
        rows = d.get('data') if isinstance(d, dict) else None
        if rows is None: raise Fail('K-Startup: ' + str(d)[:120])
        for r in rows:
            t = clean(pick(r, 'biz_pbanc_nm', 'intg_pbanc_biz_nm'))
            u = str(pick(r, 'detl_pg_url') or '')
            if u and not u.startswith('http'): u = 'https://' + u.lstrip('/')
            out.append(dict(id='s' + str(pick(r, 'pbanc_sn') or squash(t)), t=t, o=clean(pick(r, 'pbanc_ntrp_nm', 'sprv_inst')), a=day(pick(r, 'pbanc_rcpt_bgng_dt')), b=day(pick(r, 'pbanc_rcpt_end_dt')),
                            w='', u=u, r='', d=clean(pick(r, 'pbanc_ctnt'), 140), s='kstartup'))
        if len(rows) < 100 or page * 100 >= won(d.get('matchCount') or d.get('totalCount')): break
        page += 1
    return out


JOB_DROP = re.compile(r'임원|이사\s*\(|비상임|감사\s*(모집|채용)|산업기능요원|물류|무대기계|기계\d?급|전기|시설\s*(관리|직)|미화|청소|경비|주차|조리|운전|고객관리|개발자|병특|합격자|결과')
JOB_KIND = (('출연·창작', r'오디션|단원|연주|배우|무용수|성악|앙상블\s*(모집|오디션)|출연|작가|작곡|안무|일러스트|디자이너|디자인|영상\s*(제작|편집)|에디터|편집|번역'),
            ('강사·해설', r'강사|도슨트|해설|튜터|멘토|교사|코치'),
            ('공연장·전시장', r'안내원|안내\s*요원|어텐던트|어셔|스태프|스탭|크루|지킴이|audience|서포터|전시장|전시관(?!리)|아르바이트|단기'),
            ('기획·제작·운영', r''))


def from_artjob(info):
    """예술경영지원센터 아트모아의 문화예술 일자리. 새것부터 온다. 접수가 끝난 것과 창작자에게 먼 자리는 뺀다."""
    K = culture_keys()
    if not K: return None
    rows = []; page = 1; n = 0; rest = float(os.environ.get('FEED_WAIT', '4')) * 3      # 10초에 한 번만 받아 준다
    while page <= 2:
        d = err = None
        for k in list(K):
            if n: time.sleep(rest)
            n += 1
            try: d = get(CULTURE + 'API_CIA_077/request', dict(serviceKey=k, numOfRows=200, pageNo=page, keyword='')); K = [k]; break
            except Fail as e: err = e       # 다른 자료의 키이면 401 이 온다
        if d is None: raise err
        got = (((d.get('response') or {}).get('body') or {}).get('items') or {}) if isinstance(d, dict) else {}
        got = got.get('item', []) if isinstance(got, dict) else got
        if isinstance(got, dict): got = [got]
        rows += got; page += 1
        if len(got) < 200: break
    if not rows: raise Fail('아트모아: 받은 자리가 하나도 없음')
    out = []; seen = set()
    for r in rows:
        t = clean(r.get('title')).replace('\n', ' '); o = clean(r.get('agent')); u = str(r.get('url') or ''); a = day(r.get('issuedDate')); q = str(r.get('period') or '').split('~')
        b = day(q[1]) if len(q) > 1 else ''
        m = None if b else re.search(r'~\s*(\d\d?)\s*[월/.]\s*(\d\d?)', t)       # 마감일 칸이 비었어도 제목에 적어 두는 곳이 있다
        if m and a: b = day('%d-%s-%s' % (int(a[:4]) + (int(m.group(1)) < int(a[5:7]) - 6), m.group(1), m.group(2)))
        if not t or JOB_DROP.search(t) or not u.startswith('https://www.artmore.kr/'): continue
        if b:
            if b < TODAY.isoformat(): continue
        elif not a or a < (TODAY - dt.timedelta(days=21)).isoformat(): continue      # 마감일이 없으면 3주까지만 둔다
        w = re.sub(r'[^0-9A-Za-z가-힣]', '', re.sub(r'\(.*?\)', '', t)) + '|' + re.sub(r'\W', '', o)
        if w in seen: continue
        seen.add(w); h = re.search(r'주\s*(\d+)\s*시간', str(r.get('temporalCoverage') or '')); pl = clean(r.get('subDescription')); si = sido(pl, (pl.split() + ['', ''])[1])
        x = dict(id='j' + str(r.get('localId') or w), t=t, o=o, k=next(n for n, z in JOB_KIND if re.search(z, t, re.I)), p=[si] if si else [], g=(pl.split() + ['', ''])[1] if si and si != '세종' else '', a=a, b=b, h=int(h.group(1)) if h else 0, u=u)
        out.append(x)
    print('   아트모아 %d줄' % len(rows))
    return sorted(out, key=lambda x: (x['b'] or '9999', x['t']))[:200]


def org_hit(a, b):
    """기관 이름이 서로 통하는가. '보건복지부 · 시군구' 처럼 여럿이면 하나만 맞아도 된다."""
    xs = [re.sub(r'\s', '', x) for x in re.split(r'[·,/]', a) if len(x.strip()) > 1]
    b = re.sub(r'\s', '', b)
    return any(x in b or b in x for x in xs if x and b)


def from_gov24(watch, info):
    """정부24 전체 목록을 받아, 앱에 있는 제도와 이름이 같은 것만 남긴다."""
    k = key('DATA_GO_KR_KEY')
    if not k: return None, None
    rows = []; page = 1; total = None
    while page <= 60:
        d = ask(info, GOV24, {'serviceKey': k, 'page': page, 'perPage': 500, 'returnType': 'JSON'})
        if 'data' not in d: raise Fail('정부24: ' + str(d)[:120])
        rows += d['data']; total = int(d.get('totalCount') or 0)
        if not d['data'] or len(rows) >= total: break
        page += 1
    if total and len(rows) < total * .9: raise Fail('정부24: %d건 가운데 %d건만 받음' % (total, len(rows)))
    by_id = {str(r.get('서비스ID')): r for r in rows}
    by_name = {}
    for r in rows: by_name.setdefault(squash(str(r.get('서비스명'))), []).append(r)
    chg = []; miss = []
    for w in watch:
        r = by_id.get(str(w.get('id') or ''))
        if not r and w.get('id') != '-':                      # '-' 는 정부24에 없는 것으로 확인한 제도
            c = by_name.get(squash(w['n'])) or []
            if len(c) > 1: c = [x for x in c if org_hit(w['o'], str(x.get('소관기관명')))]
            r = c[0] if len(c) == 1 else None
        if not r:
            if w.get('id') != '-': miss.append(w['n'])
            continue
        chg.append(dict(w=w['n'], id=str(r.get('서비스ID')), n=clean(r.get('서비스명')), at=day(r.get('수정일시')),
                        who=clean(r.get('지원대상')), cut=clean(r.get('선정기준')), what=clean(r.get('지원내용')),
                        when=clean(r.get('신청기한')).replace('||', ', '), how=clean(r.get('신청방법')).replace('||', ', '), o=clean(r.get('소관기관명')),
                        u=good_url(r.get('상세조회URL'))))
    if os.environ.get('FEED_SHOW') == 'true': alike(watch, miss, rows)
    return chg, miss


def alike(watch, miss, rows):
    """손으로 돌릴 때만 쓴다. 이름이 달라 못 찾은 제도마다 정부24에서 비슷한 이름을 찾아 찍는다. 사람이 보고 watch.json 에 id 를 적는다."""
    def bits(x): x = squash(x); return {x[i:i + 2] for i in range(len(x) - 1)}
    B = [(bits(str(r.get('서비스명'))), r) for r in rows]; org = {w['n']: w['o'] for w in watch}
    for n in miss:
        q = bits(re.sub(r'\(.*?\)', '', n)); S = []
        for b, r in B:
            c = len(q & b)
            if c < 2: continue
            S.append((c * 2 / (len(q) + len(b)) + (.25 if org_hit(org[n], str(r.get('소관기관명'))) else 0), r))
        S.sort(key=lambda x: -x[0])
        print('@비슷 %s [%s] => %s' % (n, org[n], ' / '.join('%.2f %s %s(%s)' % (c, r.get('서비스ID'), r.get('서비스명'), r.get('소관기관명')) for c, r in S[:4])))


def probe():
    """손으로 돌릴 때만 쓴다. 공공데이터포털의 자료마다 건수와 첫 줄을 찍어, 어떤 이름의 칸이 오는지 확인한다."""
    k = key('DATA_GO_KR_KEY')
    if not k: return
    ym = TODAY.strftime('%Y%m'); A = 'https://apis.data.go.kr/'
    for name, url, q in (
            ('마이홈', MYHOME, dict(pageNo=1, numOfRows=2, yearMtBegin=ym, yearMtEnd=ym)),
            ('정부24', GOV24, dict(page=1, perPage=1, returnType='JSON')),
            ('K-Startup', KSTART, {'page': 1, 'perPage': 1, 'returnType': 'json', 'cond[rcrt_prgs_yn::EQ]': 'Y'}),
            ('중앙부처복지', A + 'B554287/NationalWelfareInformationsV001/NationalWelfarelistV001', dict(callTp='L', pageNo=1, numOfRows=1, srchKeyCode='003')),
            ('지자체복지', A + 'B554287/LocalGovernmentWelfareInformations/LcgvWelfarelist', dict(pageNo=1, numOfRows=1)),
            ('부산문화재단', A + '6260000/CultFndBidService/getCultFndBid', dict(pageNo=1, numOfRows=2, resultType='json')),
            ('국고보조금', A + '1051000/MoefOpenAPI2025/T_OPD_ASBS_PBNS_UNITY', dict(pageNo=1, numOfRows=1, resultType='JSON', bsnsyear=str(TODAY.year))),
            ('정책뉴스', A + '1371000/policyNewsService2/policyNewsList2', dict(startDate=(TODAY - dt.timedelta(days=1)).strftime('%Y%m%d'), endDate=TODAY.strftime('%Y%m%d')))):
        try:
            u = url + '?' + urllib.parse.urlencode(dict(q, serviceKey=k), safe='')
            with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'bokji-feed/1.0'}), timeout=40) as r: raw = r.read().decode('utf-8', 'replace')
            if raw.lstrip().startswith('<'):
                def tree(e): return {c.tag: tree(c) for c in e} if len(e) else clean(e.text, 60)
                raw = json.dumps(tree(ET.fromstring(raw)), ensure_ascii=False)
            else: raw = json.dumps(json.loads(raw), ensure_ascii=False)
            print('@살핌 %s %d자 %s' % (name, len(raw), raw[:2600].replace(k, '***').replace(urllib.parse.quote(k, safe=''), '***')))
        except urllib.error.HTTPError as e: print('@살핌 %s HTTP %s %s' % (name, e.code, hide(e.read().decode('utf-8', 'replace')[:200])))
        except Exception as e: print('@살핌 %s %s' % (name, hide(type(e).__name__ + ' ' + str(e))))


def pull(name, url, q, tries=3):
    """살핌에서 쓰는 받기. XML 이든 JSON 이든 사전으로 돌려준다."""
    for n in range(tries):
        try:
            u = url + '?' + urllib.parse.urlencode(q)
            with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'bokji-feed/1.0', 'Accept': 'application/json'}), timeout=60) as r: raw = read(r)
            if raw.lstrip().startswith('<'):
                def tree(e):
                    if not len(e): return e.text or ''
                    d = {}
                    for c in e:
                        v = tree(c)
                        if c.tag in d: d[c.tag] = (d[c.tag] if isinstance(d[c.tag], list) else [d[c.tag]]) + [v]
                        else: d[c.tag] = v
                    return d
                return tree(ET.fromstring(raw))
            return json.loads(raw)
        except Exception as e: err = hide(type(e).__name__ + ' ' + str(e)); time.sleep(3)
    print('@살핌2 %s 못 받음 %s' % (name, err)); return None


def rows_in(d):
    """겹겹이 싸인 대답에서 목록을 꺼낸다."""
    if isinstance(d, list): return [x for x in d if isinstance(x, dict)]
    if isinstance(d, dict):
        for v in d.values():
            r = rows_in(v)
            if r: return r
        for k in ('item', 'servList'):
            if isinstance(d.get(k), dict): return [d[k]]
    return []


def look():
    global START
    k = key('DATA_GO_KR_KEY'); A = 'https://apis.data.go.kr/'
    short = lambda r: ' | '.join('%s=%s' % (a, clean(b, 70).replace('\n', ' ')) for a, b in r.items() if b not in (None, '') and a not in ('description', 'inqryCn', 'imageObject'))
    d = pull('부산', A + '6260000/CultFndBidService/getCultFndBid', dict(serviceKey=k, pageNo=1, numOfRows=1, resultType='json'))
    n = int((re.findall(r"totalCount'?: '?(\d+)", str(d)) or ['0'])[0])
    for pg in ({1, max(1, (n + 39) // 40), max(1, (n + 39) // 40 - 1)} if n else ()):
        d = pull('부산', A + '6260000/CultFndBidService/getCultFndBid', dict(serviceKey=k, pageNo=pg, numOfRows=40, resultType='json'))
        for r in rows_in(d)[:40 if pg > 1 else 2]: print('@줄 부산 %s' % short(r))
    L = []
    for pg in range(1, 12):
        d = pull('지자체', A + 'B554287/LocalGovernmentWelfareInformations/LcgvWelfarelist', dict(serviceKey=k, pageNo=pg, numOfRows=500))
        R = rows_in(d) if d else []; L += R
        if len(R) < 500: break
    print('@살핌2 지자체 %d줄' % len(L))
    for r in L:
        if re.search(r'예술|작가|창작|문학|출판|만화|웹툰|문인|공연|음악|미술|프리랜서', str(r.get('servNm')) + str(r.get('servDgst'))): print('@줄 지자체 %s' % short(r))
    START = time.monotonic()


# ---------------------------------------------------------------- 고르고 합치기
def choose(rows):
    keep = []
    for r in rows:
        if not r['t'] or DROP.search(r['t']) or not (KEEP.search(r['t']) or KEEP_ORG.search(r['o'])): continue
        if FAIR.search(r['t']) and not FAIR_OK.search(r['t']): continue
        r['u'] = good_url(r['u'])
        if not r['u']: continue
        if r['b']:
            if r['b'] < TODAY.isoformat(): continue
        else:
            base = r['r'] or r['a']
            # 기업마당은 접수 중인 것만 주므로 '예산 소진 시까지'나 '상시'라고 적혀 있으면 오래되었어도 둔다
            days = 366 if r['s'] in ('biz', 'kocca') and r['w'] else NO_END_DAYS
            if not base or base < (TODAY - dt.timedelta(days=days)).isoformat(): continue
        keep.append(r)
    return keep


def main():
    check = '--check' in sys.argv
    try: old = json.load(open(OUT, encoding='utf-8'))
    except (OSError, ValueError): old = {}
    watch = json.load(open(os.path.join(HERE, 'watch.json'), encoding='utf-8'))
    stamp = NOW.isoformat(timespec='minutes')
    osrc = {s['id']: s for s in old.get('src', [])}

    # 하루에 세 번 시도한다. 앞 차례에 이미 다 받았으면 뒤 차례는 아무것도 하지 않고 끝낸다.
    if os.environ.get('FEED_AGAIN') and not check:
        need = [i for i, k in (('kocca', 'KOCCA_KEY'), ('biz', 'BIZINFO_KEY'), ('gov24', 'DATA_GO_KR_KEY'), ('myhome', 'DATA_GO_KR_KEY'), ('kstartup', 'DATA_GO_KR_KEY'), ('artjob', 'CULTURE_JOB')) if key(k) and (osrc.get(i, {}).get('at') or osrc.get(i, {}).get('err'))]
        if need and all(osrc.get(i, {}).get('ok') and str(osrc[i].get('at', ''))[:10] == TODAY.isoformat() for i in need):
            print('오늘 것은 이미 다 받았음'); return 0

    if os.environ.get('FEED_SHOW') == 'true': look()
    src = []; news = []; bad = 0

    for sid, name, fn in (('kocca', '한국콘텐츠진흥원', from_kocca), ('biz', '기업마당', from_bizinfo), ('kstartup', 'K-Startup', from_kstartup)):
        prev = [dict(dict(t='', o='', a='', b='', w='', u='', r='', d=''), **x) for x in old.get('news', []) if x.get('s') == sid]
        info = dict(osrc.get(sid) or {}, id=sid, name=name)
        try:
            rows = fn(info) if sid == 'kstartup' else fn()
            if rows is None:
                info['ok'] = None; print('%-14s 키가 없어 건너뜀' % name)
            elif not rows and sid != 'kocca':      # 콘텐츠진흥원은 접수 중인 공고가 하나도 없는 때가 있다
                raise Fail('받은 공고가 하나도 없음')
            else:
                got = choose(rows); info.update(ok=True, at=stamp, n=len(got)); info.pop('err', None)
                prev = got; print('%-14s %d건을 받아 %d건을 고름' % (name, len(rows), len(got)))
        except NotYet:
            info['ok'] = None; print('%-14s 활용신청을 아직 하지 않아 건너뜀' % name)
        except Fail as e:
            bad += 1; info.update(ok=False, err=stamp); print('%-14s 받지 못함: %s' % (name, hide(e)))
        news += prev if info['ok'] else choose(prev)      # 지난번 것을 쓸 때도 마감이 지난 것은 뺀다
        src.append(info)

    chg = old.get('chg', []); info = dict(osrc.get('gov24') or {}, id='gov24', name='정부24')
    try:
        got, miss = from_gov24(watch, info)
        if got is None: info['ok'] = None; print('%-14s 키가 없어 건너뜀' % '정부24')
        elif not got: raise Fail('이름이 맞는 제도가 하나도 없음')
        else:
            chg = got; info.update(ok=True, at=stamp, n=len(got)); info.pop('err', None)
            print('%-14s 제도 %d가지 가운데 %d가지를 찾음' % ('정부24', len(watch), len(got)))
            if miss and check: print('   찾지 못한 제도: ' + ', '.join(miss))
    except NotYet:
        info['ok'] = None; print('%-14s 활용신청을 아직 하지 않아 건너뜀' % '정부24')
    except Fail as e:
        bad += 1; info.update(ok=False, err=stamp); print('%-14s 받지 못함: %s' % ('정부24', hide(e)))
    src.append(info)

    home = [x for x in old.get('home', []) if str(x.get('b')) >= TODAY.isoformat()]      # 못 받은 날에는 지난번 것에서 끝난 것만 뺀다
    info = dict(osrc.get('myhome') or {}, id='myhome', name='마이홈')
    try:
        got = from_myhome(info)
        if got is None: info['ok'] = None; print('%-14s 키가 없어 건너뜀' % '마이홈')
        else:
            home = [{k: v for k, v in x.items() if v} for x in got]; info.update(ok=True, at=stamp, n=len(home)); info.pop('err', None)
            print('%-14s 접수가 끝나지 않은 공고 %d건' % ('마이홈', len(home)))
    except NotYet:
        info['ok'] = None; print('%-14s 활용신청을 아직 하지 않아 건너뜀' % '마이홈')
    except Fail as e:
        bad += 1; info.update(ok=False, err=stamp); print('%-14s 받지 못함: %s' % ('마이홈', hide(e)))
    src.append(info)

    job = [x for x in old.get('job', []) if (x.get('b') or '9999') >= TODAY.isoformat()]
    info = dict(osrc.get('artjob') or {}, id='artjob', name='아트모아')
    try:
        got = from_artjob(info)
        if got is None: info['ok'] = None; print('%-14s 키가 없어 건너뜀' % '아트모아')
        else:
            job = [{k: v for k, v in x.items() if v} for x in got]; info.update(ok=True, at=stamp, n=len(job)); info.pop('err', None)
            print('%-14s 접수가 끝나지 않은 일자리 %d건' % ('아트모아', len(job)))
    except Fail as e:
        bad += 1; info.update(ok=False, err=stamp); print('%-14s 받지 못함: %s' % ('아트모아', hide(e)))
    src.append(info)

    first = {x['id']: x.get('f') for x in old.get('news', [])}      # 처음 알게 된 날은 그대로 둔다
    seen = set(); uniq = []
    for x in news:
        sq = squash(x['t']) + '|' + (x['b'] or '')
        if x['id'] in seen or sq in seen: continue
        seen.update((x['id'], sq)); x['f'] = first.get(x['id']) or x.get('f') or TODAY.isoformat(); uniq.append({k: v for k, v in x.items() if v})
    uniq.sort(key=lambda x: (x.get('b') or '9999', x['t'])); uniq = uniq[:MAX_NEWS]
    feed = dict(v=1, made=stamp, src=src, news=uniq, chg=chg, home=home, job=job)
    txt = json.dumps(feed, ensure_ascii=False, separators=(',', ':'))
    print('공고 %d건, 제도 %d가지, 집 %d건, 일자리 %d건, %.1f KB' % (len(uniq), len(chg), len(home), len(job), len(txt.encode()) / 1024))
    if not check:
        tmp = OUT + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f: f.write(txt)
        os.replace(tmp, OUT)
    # 하나라도 고장이면 실행을 '실패'로 끝내, 깃허브가 주인에게 메일로 알리게 한다. 받은 것은 이미 저장했다.
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
