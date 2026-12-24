# -*- coding: utf-8 -*-
"""시도와 시군구가 따로 주는 복지 제도를 받아 town/시도.json 으로 나눠 담는다.
한 번에 100줄씩만 주어서 쉰 번쯤 물어야 한다. 새 공고 받기(collect.py)가 끝난 뒤에 따로 돌리고, 여기서 막혀도 새 공고는 그대로 나간다.
한 쪽이라도 못 받으면 지난번 것을 그대로 둔다. 일부만 바꿔 놓으면 있던 제도가 사라진 것처럼 보이기 때문이다."""
import json, os, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
import collect as c

URL = os.environ.get('TOWN_URL', 'https://apis.data.go.kr/B554287/LocalGovernmentWelfareInformations/LcgvWelfarelist')
OUT = os.path.join(os.environ.get('TOWN_OUT', c.HERE), 'town')
ORDER = ['서울', '경기', '인천', '강원', '대전', '세종', '충북', '충남', '광주', '전북', '전남', '대구', '경북', '부산', '울산', '경남', '제주']
MORE = os.environ.get('TOWN_MORE_URL', URL.rsplit('/', 1)[0] + '/LcgvWelfaredetailed')
QUOTA = int(os.environ.get('TOWN_MORE') or 600)      # 하루에 1,000번까지 물을 수 있다. 자세한 글은 날마다 조금씩 채우고, 고친 날이 바뀐 것만 다시 받는다
STAMP = c.NOW.isoformat(timespec='minutes')


def words(v):
    return [w for w in (c.clean(x) for x in re.split(r'[,|]', str(v or ''))) if w]


# 혼자 일하는 사람에게 맞는 것(a)과 집·이사에 드는 돈을 덜어 주는 것(b)을 이름과 설명으로 가려낸다
ALONE = re.compile(r'1인\s*(자영업|소상공인|사업|영세)|자영업|소상공인|프리랜서|예술인|노무제공자|특수형태|플랫폼\s*(종사자|배달|노동)|배달\s*(노동자|플랫폼)|창작자|노란우산|창업|유급\s*병가')
ALONE_X = re.compile(r'1인\s*(자영업|소상공인|사업자)|프리랜서|예술인|노무제공자|자영업자')      # 설명에만 나올 때는 더 좁게 본다
HOUSE = re.compile(r'월세|임차료|임대료|이사\s*비|이사\s*(지원|비용)|이삿짐|중개\s*(보수|수수료)|보증금|대출\s*이자|전세\s*(피해|사기)|반환보증|주거비|주거\s*안정|주택\s*바우처')
NOT = re.compile(r'농어?업인|근농인재|어린이집|복지시설|경로당|시설\s*(운영|퇴소)|축산|신규\s*채용|일자리\s*창출|휴게\s*쉼터|동행상점|장학')


def kind(x):
    if NOT.search(x['t']): return ''
    return ('a' if ALONE.search(x['t']) or ALONE_X.search(x.get('x', '')) else '') + ('b' if HOUSE.search(x['t']) and '학자금' not in x['t'] else '')


def more(k, i):
    """제도 하나의 대상과 내용. 못 받으면 None 을 돌려주고 다음 날 다시 받는다."""
    if time.monotonic() - c.START > c.LIMIT: return None
    u = MORE + '?' + urllib.parse.urlencode(dict(serviceKey=k, servId=i), safe='')
    for n in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'bokji-feed/1.0'}), timeout=30) as r: e = ET.fromstring(c.read(r))
            f = lambda *names: next((c.clean(x.text) for a in names for x in e.iter(a) if c.clean(x.text)), '')
            if not f('servId'): return None
            tel = next((c.clean(x.text) for y in e.iter('inqplCtadrList') for x in y.iter('wlfareInfoReldCn') if c.clean(x.text)), '')
            return dict(q=lines(f('sprtTrgtCn'), 260), r=lines(f('alwServCn'), 420), n=lines(f('aplyMtdCn'), 200), z=c.clean(tel, 40), e=c.day(f('enfcEndYmd')))
        except Exception: time.sleep(2)
    return None


def page(k, n):
    """이 자료는 JSON 을 주지 않고 XML 만 준다."""
    u = URL + '?' + urllib.parse.urlencode(dict(serviceKey=k, pageNo=n, numOfRows=100), safe='')
    last = None
    for i in range(5):
        if time.monotonic() - c.START > c.LIMIT: raise last or c.Fail('정해 둔 시간을 넘김')
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'bokji-feed/1.0'}), timeout=40) as r: raw = c.read(r)
            e = ET.fromstring(raw)
            total = c.won(next((x.text for x in e.iter('totalCount')), ''))
            rows = [{x.tag: x.text for x in s} for s in e.iter('servList')]
            if total and rows: return total, rows
            last = c.Fail('빈 대답 ' + re.sub(r'\s+', ' ', raw)[:160])
        except Exception as e: last = c.Fail(type(e).__name__ + ' ' + str(e))
        time.sleep(float(os.environ.get('FEED_WAIT', '4')) * (i + 1))
    raise last


def plain(t):
    """줄 앞에 붙은 o, -, * 같은 표시를 지우고 한 문장씩 잇는다."""
    L = [re.sub(r'^\s*(?:[-*·•ㆍ○◦▶■□❍※◎]|[oOㅇ](?=[\s(])|\d+[.)])\s*', '', x).strip() for x in c.clean(t).split('\n')]
    t = '. '.join(x.rstrip('.') for x in L if x)
    return c.clean(re.sub(r'\s+[-*○❍]\s+|\s+[oㅇ]\s+(?=[가-힣(])', '. ', t), 150)


def lines(t, n):
    """여러 줄은 줄을 살려 두고, 길면 줄 단위로 자른다. 줄바꿈 없이 붙어 온 글은 줄 앞 표시(※, ①, - )에서 나눈다."""
    t = re.sub(r'(?<![(\[])\s*(?=[①-⑳※○❍□■▶◦◎]|(?<=[^가-힣ㄱ-ㅎ])ㅇ\s*[(가-힣]|(?<=[가-힣)])ㅇ\s*\()', '\n', c.clean(t))
    t = re.sub(r'(?<=[가-힣)\]])(?=\d{1,2}\.\s?\()|(?<=[가-힣)\]])(?=[나-마]\.\s)', '\n', t)
    t = re.sub(r'(?<=[가-힣)\]%])\s*(?=[-·•] ?(?=[가-힣(\[]))(?<![가-힣]·)', lambda m: '\n' if t[m.end():m.end() + 2][1:2] == ' ' else m.group(0), t)
    L = [re.sub(r'^\s*(?:[-*·•ㆍ○◦▶■□❍※◎]|[oOㅇ](?=[\s(]))\s*', '', x).strip() for x in c.clean(t).split('\n')]
    out = ''
    for x in (x for x in L if x):
        if len(out) + len(x) > n:
            return (out + '\n' if out else '') + (c.clean(x, max(20, n - len(out))) if len(out) < n * .6 else '…')
        out += ('\n' if out else '') + x
    return out


def tidy(r):
    a, b = c.clean(r.get('ctpvNm')), c.clean(r.get('sggNm')); p = c.sido(a, b)
    if a.startswith('전남광주') and not b: p = '전남,광주'      # 통합특별시가 통째로 하는 제도는 두 곳에 모두 보인다
    return p, dict(id=c.clean(r.get('servId')), t=c.clean(r.get('servNm'), 90), x=plain(r.get('servDgst')), g=b, o=c.clean(r.get('bizChrDeptNm'), 60),
                   l=words(r.get('lifeNmArray')), w=words(r.get('trgterIndvdlNmArray')), h=words(r.get('intrsThemaNmArray')), c=c.clean(r.get('sprtCycNm')), v=c.clean(r.get('srvPvsnNm')), y=c.clean(r.get('aplyMtdNm'), 60),
                   m=c.day(r.get('lastModYmd')))      # 복지로 주소는 id 로 만들 수 있어 담지 않는다


def main():
    k = c.key('DATA_GO_KR_KEY')
    if not k: print('키가 없어 건너뜀'); return 0
    idx = os.path.join(OUT, 'index.json')
    try: old = json.load(open(idx, encoding='utf-8'))
    except (OSError, ValueError): old = {}
    if os.environ.get('FEED_AGAIN') and str(old.get('made', ''))[:10] == c.TODAY.isoformat(): print('오늘 것은 이미 받았음'); return 0
    try:
        total, rows = page(k, 1); n = 1
        while len(rows) < total and n < 120:
            n += 1; rows += page(k, n)[1]
        if len(rows) < total * .99: raise c.Fail('%d건 가운데 %d건만 받음' % (total, len(rows)))
    except c.Fail as e:
        print('동네 제도를 받지 못함: %s' % c.hide(e)); return 1
    by = {p: {} for p in ORDER}; lost = 0
    for r in rows:
        p, x = tidy(r)
        q = [z for z in p.split(',') if z in by]
        if not q or not re.match(r'WLF\d+$', x['id']) or not x['t']: lost += 1; continue
        for z in q: by[z][x['id']] = {a: b for a, b in x.items() if b}
    if min(len(v) for v in by.values()) < 5: print('줄이 너무 적은 시도가 있어 지난번 것을 그대로 둠: %s' % {a: len(b) for a, b in by.items()}); return 1
    # 자세한 글 : 지난번에 받아 둔 것 가운데 고친 날이 같은 것은 그대로 쓰고, 나머지는 급한 것부터 정해 둔 만큼만 받는다
    keep = {}
    for p in ORDER:
        try: L = json.load(open(os.path.join(OUT, p + '.json'), encoding='utf-8'))['list']
        except (OSError, ValueError, KeyError): L = []
        keep.update({x['id']: x for x in L if x.get('r') or x.get('q')})
    al = {}
    for v in by.values():
        for i, x in v.items():
            s = kind(x)
            if s: x['s'] = s
            al.setdefault(i, []).append(x)
    F = ('q', 'r', 'n', 'z', 'e'); want = []
    for i, L in al.items():
        o = keep.get(i)
        if o:
            for x in L: x.update({a: lines(o[a], {'q': 260, 'r': 420, 'n': 200}[a]) if a in 'qrn' else o[a] for a in F if a in o})
        if not o or o.get('m') != L[0].get('m'): want.append(i)
    first = lambda i: (0 if al[i][0].get('s') else 1 if set(al[i][0].get('l', [])) & {'청년', '임신 · 출산'} or '한부모·조손' in al[i][0].get('w', []) else 3 if set(al[i][0].get('w', [])) & {'보훈대상자', '장애인'} else 2, i)
    want.sort(key=first); got = 0
    with ThreadPoolExecutor(4) as ex:
        for i, d in zip(want[:QUOTA], ex.map(lambda i: more(k, i), want[:QUOTA])):
            if not d: continue
            got += 1
            for x in al[i]:
                for a in F: x.pop(a, None)
                x.update({a: b for a, b in d.items() if b})
    print('자세한 글 : 더 받을 것 %d가지 가운데 %d가지를 받음. 지금까지 %d/%d' % (len(want), got, sum(1 for L in al.values() if L[0].get('r') or L[0].get('q')), len(al)))
    print('혼자 일하는 사람 %d가지, 집과 이사 %d가지' % (sum('a' in L[0].get('s', '') for L in al.values()), sum('b' in L[0].get('s', '') for L in al.values())))
    os.makedirs(OUT, exist_ok=True); size = 0
    for p, v in by.items():
        L = sorted(v.values(), key=lambda x: (x.get('g', ''), x['t'], x['id']))
        s = json.dumps(dict(v=1, made=STAMP, p=p, list=L), ensure_ascii=False, separators=(',', ':')).replace('{"id"', '\n{"id"')      # 한 줄에 하나씩 두면 바뀐 줄만 저장된다
        size += len(s.encode())
        with open(os.path.join(OUT, p + '.json'), 'w', encoding='utf-8') as f: f.write(s)
    with open(idx, 'w', encoding='utf-8') as f: json.dump(dict(v=1, made=STAMP, n={p: len(v) for p, v in by.items()}), f, ensure_ascii=False, separators=(',', ':'))
    print('동네 제도 %d건(받은 줄 %d, 지역을 모르는 줄 %d), %.0f KB' % (sum(map(len, by.values())), len(rows), lost, size / 1024))
    return 0


if __name__ == '__main__':
    sys.exit(main())
