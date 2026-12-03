#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""feed 의 rgrade 로 점수를 재구성해 세트 경계·당시 스코어를 검증하고,
교체(CO/CI) 쌍과 lineup(초기/현재) 성격을 대조한다."""
import json, urllib.request, urllib.parse, sys

BASE = 'https://user-api.kovo.co.kr'
H = {'Accept-Language': 'ko-KR', 'Origin': 'https://kovo.co.kr', 'Referer': 'https://kovo.co.kr/',
     'Accept': 'application/json, text/plain, */*',
     'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'}


def api(path, params):
    url = BASE + path + '?' + urllib.parse.urlencode(params, doseq=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=30) as r:
        return json.loads(r.read().decode('utf-8', 'ignore'))


def runs(gnum, hcode, acode, rnd, gender='1'):
    p = api('/stat/real-time', {'season': '023', 'round': rnd, 'gnum': gnum, 'gcode': '001',
                                'hcode': hcode, 'acode': acode, 'page': 0, 'size': 1000}).get('payload') or {}
    feed = p.get('feed') or []
    lu = p.get('lineup') or {}
    d = api('/stat/game-schedule/%d' % gnum, {'gcode': '001', 'seasonCode': '023', 'leagueCode': '201',
                                             'gender': gender, 'round': ''}).get('payload') or {}
    g = d.get('game') or {}
    set_scores = []
    for i in range(1, 6):
        h, a = g.get('hs%dpoint' % i) or 0, g.get('as%dpoint' % i) or 0
        if h or a:
            set_scores.append([h, a])
    print('gnum', gnum, 'official sets', set_scores, 'home', g.get('hcode'), 'away', g.get('acode'))
    hc, ac = g.get('hcode'), g.get('acode')
    # simulate
    score = [0, 0]
    per_set = []
    subs = []
    for i, f in enumerate(feed):
        rg = 0
        try:
            rg = int(float(f.get('rgrade') or 0))
        except Exception:
            rg = 0
        tn = f.get('rtcode')
        if rg > 0 and tn in (hc, ac):
            idx = 0 if tn == hc else 1
            score[idx] += rg
        # set end detection
        no = len(per_set) + 1
        tgt = 15 if no >= 5 else 25
        if max(score) >= tgt and abs(score[0] - score[1]) >= 2:
            per_set.append(list(score))
            score = [0, 0]
            continue
        if f.get('raction') in ('CO', 'CI'):
            subs.append({'i': i, 'set': len(per_set) + 1, 'action': f['raction'],
                         'name': f.get('rpname'), 'no': f.get('rbnum'), 'team': f.get('rtname'),
                         'tcode': tn, 'score': list(score), 'rp': f.get('rpage'), 'ri': f.get('rindex')})
    print('simulated sets', per_set, 'leftover', score)
    print('match?', per_set[:len(set_scores)] == set_scores)
    print('lineup', json.dumps(lu, ensure_ascii=False))
    print('subs simulated set/score:')
    for s in subs:
        print('  set%s %s %s #%s %s  score %s' % (s['set'], s['tcode'], s['name'], s['no'], s['action'], s['score']))
    # detail ynS pattern
    print('detail players with per-set ynS:')
    for pl in (d.get('player') or []):
        ys = [pl.get('ynS%d' % k) for k in range(1, 6)]
        if any(str(y) not in ('-1',) for y in ys):
            print('  %-6s #%-3s %-2s  ynS %s' % (pl.get('pname'), pl.get('bnum'), pl.get('position'), ys))


if __name__ == '__main__':
    runs(int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else '1')
