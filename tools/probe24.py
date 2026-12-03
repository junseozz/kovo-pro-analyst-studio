#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""종료 경기의 /stat/real-time 응답에 lineup·feed(교체 CO/CI)가 남는지 실측."""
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
    gnum = int(sys.argv[1]) if len(sys.argv) > 1 else 55
    hcode = sys.argv[2] if len(sys.argv) > 2 else '1005'
    acode = sys.argv[3] if len(sys.argv) > 3 else '1008'
    rnd = sys.argv[4] if len(sys.argv) > 4 else '2'
    season = '023'
    for size in (40, 400, 2000):
        j = api('/stat/real-time', {'season': season, 'round': rnd, 'gnum': gnum,
                                    'gcode': '001', 'hcode': hcode, 'acode': acode,
                                    'page': 0, 'size': size})
        p = j.get('payload') or {}
        print('=== real-time gnum=%s size=%s status=%s' % (gnum, size, (j.get('result') or {}).get('status')))
        print('payload keys:', list(p.keys()))
        gm = p.get('game') or {}
        print('game keys:', list(gm.keys())[:80])
        print('setpoint', gm.get('homeSetPoint'), gm.get('awaySetPoint'), 'setIng', gm.get('setIng'), 'onair', gm.get('onair'))
        lu = p.get('lineup')
        print('lineup:', json.dumps(lu, ensure_ascii=False) if lu else lu)
        feed = p.get('feed') or []
        print('feed len:', len(feed))
        subs = [f for f in feed if f.get('raction') in ('CO', 'CI')]
        print('sub events:', len(subs))
        for f in subs[:6]:
            print('  ', json.dumps(f, ensure_ascii=False))
        if feed:
            print('  first feed item keys:', list(feed[0].keys()))
            print('  first:', json.dumps(feed[0], ensure_ascii=False)[:400])
        if len(feed) < 400:
            print('  feed total returned this call:', len(feed))
        if size == 2000:
            break

    j = api('/stat/game-schedule/%d' % gnum, {'gcode': '001', 'seasonCode': season, 'leagueCode': '201',
                                              'gender': '1', 'round': ''})
    p = j.get('payload') or {}
    print('=== detail keys', list(p.keys()))
    print('players', len(p.get('player') or []), 'team', len(p.get('team') or []))


if __name__ == '__main__':
    main()
