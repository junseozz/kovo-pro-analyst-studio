#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lineup(rset 세트)와 ynS<rset> == '-1' 집합이 일치하는지 검증."""
import json, urllib.request, urllib.parse, sys

BASE = 'https://user-api.kovo.co.kr'
H = {'Accept-Language': 'ko-KR', 'Origin': 'https://kovo.co.kr', 'Referer': 'https://kovo.co.kr/',
     'Accept': 'application/json, text/plain, */*',
     'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'}


def api(path, params):
    url = BASE + path + '?' + urllib.parse.urlencode(params, doseq=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=30) as r:
        return json.loads(r.read().decode('utf-8', 'ignore'))


def run(gnum, hcode, acode, rnd, gender='1'):
    p = api('/stat/real-time', {'season': '023', 'round': rnd, 'gnum': gnum, 'gcode': '001',
                                'hcode': hcode, 'acode': acode, 'page': 0, 'size': 400}).get('payload') or {}
    lu = p.get('lineup') or {}
    d = api('/stat/game-schedule/%d' % gnum, {'gcode': '001', 'seasonCode': '023', 'leagueCode': '201',
                                             'gender': gender, 'round': ''}).get('payload') or {}
    rs = int(lu.get('rset') or 0)
    print('=== gnum', gnum, 'rset', rs)
    for side in ('h', 'a'):
        names = [lu.get(side + 'p' + str(i)) for i in range(1, 9)]
        names = [n for n in names if n]
        print(side, 'lineup:', names)
        for n in names:
            pl = [x for x in (d.get('player') or []) if x.get('pname') == n]
            if not pl:
                print('   ', n, 'MISSING in detail')
                continue
            pl = pl[0]
            ys = [pl.get('ynS%d' % k) for k in range(1, 6)]
            print('    %-6s ynS %s  bnum %s' % (n, ys, pl.get('bnum')))
    # candidates with -1 in that set
    starters = {}
    for pl in (d.get('player') or []):
        for k in range(1, 6):
            if str(pl.get('ynS%d' % k)) == '-1':
                starters.setdefault(k, []).append((pl.get('pname'), pl.get('bnum'), pl.get('tcode')))
    print('sets with -1 lists:')
    for k in sorted(starters):
        print('  set', k, [(a, b) for a, b, c in starters[k]])


if __name__ == '__main__':
    run(int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else '1')
