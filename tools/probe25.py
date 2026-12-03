#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""종료 경기 문자중계 전체를 덤프해 교체(CO/CI) 구조·세트 구분·페이지네이션을 확인."""
import json, urllib.request, urllib.parse, sys

BASE = 'https://user-api.kovo.co.kr'
H = {
    'Accept-Language': 'ko-KR',
    'Origin': 'https://kovo.co.kr',
    'Referer': 'https://kovo.co.kr/',
    'Accept': 'application/json, text/plain, */*',
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36',
}


def api(path, params):
    url = BASE + path + '?' + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers=H)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8', 'ignore'))


def main():
    gnum = int(sys.argv[1])
    hcode, acode, rnd = sys.argv[2], sys.argv[3], sys.argv[4]
    p = api('/stat/real-time', {'season': '023', 'round': rnd, 'gnum': gnum, 'gcode': '001',
                                'hcode': hcode, 'acode': acode, 'page': 0, 'size': 1000}).get('payload') or {}
    feed = p.get('feed') or []
    print('feed', len(feed))
    out = []
    for i, f in enumerate(feed):
        out.append('%-3d %-3s %-4s rp=%-4s ri=%-3s %-10s %-4s %s' % (
            i, f.get('raction'), f.get('raresult'), f.get('rpage'), f.get('rindex'),
            f.get('rpname'), f.get('rbnum'), f.get('rtname')))
    print('\n'.join(out))
    print('--- actions count')
    from collections import Counter
    print(Counter(f.get('raction') for f in feed))
    # pagination check
    for page in (0, 1, 2):
        q = api('/stat/real-time', {'season': '023', 'round': rnd, 'gnum': gnum, 'gcode': '001',
                                    'hcode': hcode, 'acode': acode, 'page': page, 'size': 40}).get('payload') or {}
        ff = q.get('feed') or []
        print('page', page, 'size40 ->', len(ff), 'first', (ff[0].get('rpname'), ff[0].get('raction')) if ff else None,
              'last', (ff[-1].get('rpname'), ff[-1].get('raction')) if ff else None)


if __name__ == '__main__':
    main()
