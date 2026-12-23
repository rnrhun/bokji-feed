# -*- coding: utf-8 -*-
"""시도와 시군구가 따로 주는 복지 제도를 받아 town/시도.json 으로 나눠 담는다.
한 번에 100줄씩만 주어서 쉰 번쯤 물어야 한다. 새 공고 받기(collect.py)가 끝난 뒤에 따로 돌리고, 여기서 막혀도 새 공고는 그대로 나간다.
한 쪽이라도 못 받으면 지난번 것을 그대로 둔다. 일부만 바꿔 놓으면 있던 제도가 사라진 것처럼 보이기 때문이다."""
import json, os, re, sys, time
import collect as c

URL = os.environ.get('TOWN_URL', 'https://apis.data.go.kr/B554287/LocalGovernmentWelfareInformations/LcgvWelfarelist')
OUT = os.path.join(os.environ.get('TOWN_OUT', c.HERE), 'town')
ORDER = ['서울', '경기', '인천', '강원', '대전', '세종', '충북', '충남', '광주', '전북', '전남', '대구', '경북', '부산', '울산', '경남', '제주']
STAMP = c.NOW.isoformat(timespec='minutes')


def words(v):
    return [w for w in (c.clean(x) for x in re.split(r'[,|]', str(v or ''))) if w]


def page(k, n):
    """이 자료는 JSON 을 주지 않고 XML 만 준다."""
    import urllib.request, urllib.parse, xml.etree.ElementTree as ET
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
    L = [re.sub(r'^\s*(?:[-*·•ㆍ○◦▶■□❍※]|[oOㅇ](?=\s)|\d+[.)])\s*', '', x).strip() for x in c.clean(t).split('\n')]
    t = '. '.join(x.rstrip('.') for x in L if x)
    return c.clean(re.sub(r'\s+[-*○❍]\s+|\s+[oㅇ]\s+(?=[가-힣(])', '. ', t), 150)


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
