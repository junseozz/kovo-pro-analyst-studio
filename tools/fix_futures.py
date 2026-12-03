#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""퓨처스(601·602 남/여) 일정·세트 점수를 KOVO 공식 API 실측값으로 교정한다.

배경(2026-12-03 실측):
- KOVO 공식 API 의 2026 퓨처스(602) 경기 상세는 1세트 점수(hs1point/as1point)가
  0:0 으로 비어 있고, 2세트 이후 점수만 실려 있다. 그래서 세트 배열만 세면
  KB손해보험-OK저축은행(2026-06-07)이 2:2 로 보이지만 공식 결과는 3:2 다.
- 공식 결과(hspoint/aspoint)는 경기 상세에 그대로 있으므로 그 값을 쓰고,
  점수가 공시되지 않은 세트는 숨기지 않고 `sm`(미공시 세트 번호)으로 남긴다.
  추정으로 점수를 만들지 않는다.
- /stat/player-records 는 감독·코치·미출전 등록 선수를 g_count 만 채운 채
  모든 기록 0 으로 섞어 준다(2026-12-04 실측: 602 남자 146명 중 43명).
  실제 플레이 기록이 전무한 행은 선수 목록에서 제외한다.

사용:
    python3 tools/fix_futures.py [--check]
"""
import json
import os
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, '..', 'data')
GAMES = os.path.join(DATA, 'games.json')
BASE = 'https://user-api.kovo.co.kr'
HEADERS = {'Accept-Language': 'ko-KR', 'Origin': 'https://kovo.co.kr', 'Referer': 'https://kovo.co.kr/',
           'Accept': 'application/json, text/plain, */*',
           'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'}
LC = ['212', '213', '214']
PR_FIELDS = ["pcode", "pname", "tcode", "tsname", "bnum", "g_count", "s_count", "point",
             "att", "ats", "atf", "ate", "atsp", "st", "ss", "sf", "bt", "bs", "dt", "ds", "df",
             "sett", "sets", "setf", "rt", "rs", "rf", "err",
             "oat", "oas", "oaf", "oae", "tat", "tas", "taf", "tae",
             "mat", "mas", "maf", "mae", "bat", "bas", "baf", "bae",
             "sat", "sas", "saf", "sae", "csat", "csas", "csaf", "csae",
             "bsp", "ssp", "dsp", "setsp", "rsp", "sasp"]


def api(path, params):
    url = BASE + path + '?' + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))


def content(path, params):
    d = api(path, params)
    return (d.get('payload') or {}).get('content') or []


def n(v):
    if v is None or v == '':
        return 0
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0
    return int(f) if f == int(f) else round(f, 4)


# 실제 플레이 기록 필드 — 득점·공격·서브·블로킹·디그·세트·리시브·범실
PLAY_FIELDS = ('point', 'att', 'st', 'bt', 'dt', 'sett', 'rt', 'err')


def played(x):
    """실제 경기 기록이 하나라도 있는 행인가.

    KOVO /stat/player-records 는 감독·코치와 미출전 등록 선수를 g_count(팀 경기수)만
    채운 채 모든 기록 0 으로 섞어서 준다. 이런 행은 '선수 기록'에 넣지 않는다.
    """
    return any(n(x.get(f)) for f in PLAY_FIELDS)


def sets_of(g):
    out = []
    for i in range(1, 6):
        h, a = g.get('hs%dpoint' % i), g.get('as%dpoint' % i)
        if (h or 0) or (a or 0):
            out.append([n(h), n(a)])
    return out


def missing_sets(g):
    """공식 결과상 치른 세트(1..hspoint+aspoint) 중 점수가 비어 있는 세트 번호."""
    played = n(g.get('hspoint')) + n(g.get('aspoint'))
    out = []
    for i in range(1, min(played, 5) + 1):
        if not (g.get('hs%dpoint' % i) or g.get('as%dpoint' % i)):
            out.append(i)
    return out


def team_name(teams, code, fallback):
    t = teams.get(str(code)) or {}
    return t.get('n') or fallback or ''


def main():
    check = '--check' in sys.argv
    d = json.load(open(GAMES, encoding='utf-8'))
    fut = d.get('fut') or {}
    report = []
    for sc in ['601', '602']:
        for key, gcode in (('M', '1'), ('W', '2')):
            rows = []
            for lc in LC:
                rows += content('/stat/game-schedule', {'gcode': '009', 'seasonCode': sc, 'leagueCode': lc,
                                                       'gender': gcode, 'size': 200})
            by = {int(r['gnum']): r for r in rows}
            blk = ((fut.get(sc) or {}).get(key) or {})
            games = blk.get('games') or []
            changed = 0
            for gm in games:
                gnum = int(gm['n'])
                src = by.get(gnum)
                if not src:
                    report.append('%s %s gnum%s: 공식 API에 없음' % (sc, key, gnum))
                    continue
                hs, as_ = n(src.get('hspoint')), n(src.get('aspoint'))
                s = sets_of(src)
                sm = missing_sets(src)
                upd = {
                    'hs': hs, 'as': as_, 's': s,
                    'd': src.get('gdate') or gm.get('d'),
                    't': src.get('gstime') or gm.get('t'),
                    'h': str(src.get('hcode') or gm.get('h')),
                    'a': str(src.get('acode') or gm.get('a')),
                    'hc': src.get('hsname') or gm.get('hc'),
                    'ac': src.get('asname') or gm.get('ac'),
                    'pl': src.get('place') or gm.get('pl'),
                    'r': src.get('round') if src.get('round') is not None else gm.get('r'),
                    'rn': src.get('roundName') or gm.get('rn'),
                }
                for k, v in upd.items():
                    if gm.get(k) != v:
                        gm[k] = v
                        changed += 1
                if sm:
                    gm['sm'] = sm
                elif 'sm' in gm:
                    del gm['sm']
                if (hs + as_) and len(s) < hs + as_:
                    report.append('%s %s gnum%s %s %s: 점수 공시 %d세트 / 공식 %d:%d (미공시 %s)'
                                  % (sc, key, gnum, gm.get('hc'), gm.get('ac'), len(s), hs, as_, sm))
            # 팀·선수 누적 기록: API에 있는 대회만 다시 만든다(없으면 기존 값 유지)
            tr = content('/stat/team-records', {'gcode': '009', 'seasonCode': sc, 'leagueCode': '212',
                                                'gender': gcode})
            pr = content('/stat/player-records', {'gcode': '009', 'seasonCode': sc, 'leagueCode': '212',
                                                  'gender': gcode, 'page': 0, 'size': 300})
            teams_names = {}
            if tr:
                # 기존 청크가 쓰던 짧은 구단명(예: 상무)을 유지하고, 없을 때만 API 이름을 쓴다.
                for t in (blk.get('teams') or []):
                    teams_names[str(t[1])] = str(t[2]) if len(t) > 2 else ''
                teams = [[n(x.get('rank')), str(x.get('tcode')),
                          teams_names.get(str(x.get('tcode'))) or x.get('tsname') or '',
                          n(x.get('g_count')), n(x.get('s_count')), n(x.get('point')), n(x.get('att')),
                          n(x.get('ats')), n(x.get('atsp')), n(x.get('bs')), n(x.get('ss')), n(x.get('ds')),
                          n(x.get('sets')), n(x.get('rs'))] for x in tr]
                for x in tr:
                    teams_names.setdefault(str(x.get('tcode')), '')
                    teams_names[str(x.get('tcode'))] = teams_names.get(str(x.get('tcode'))) or x.get('tsname') or ''
                if teams != blk.get('teams'):
                    blk['teams'] = teams
                    changed += 1
            if pr:
                seen = {}
                players = []
                skipped = []
                for x in pr:
                    pc = x.get('pcode')
                    if not pc or pc in seen:
                        continue
                    if not played(x):
                        skipped.append(x.get('pname'))
                        continue
                    seen[pc] = 1
                    players.append([pc, x.get('pname'), str(x.get('tcode')), teams_names.get(str(x.get('tcode')), '') or x.get('tsname') or '',
                                    n(x.get('bnum'))] + [n(x.get(f)) for f in PR_FIELDS[5:]])
                if skipped:
                    report.append('%s %s: 코칭스태프·미출전(전 기록 0) 제외 %d명 — %s'
                                  % (sc, key, len(skipped), ', '.join(str(s) for s in skipped)))
                if players != blk.get('players'):
                    blk['players'] = players
                    changed += 1
            report.append('%s %s: 경기 %d · 공식 %d · 팀 %d · 선수 %d · 변경 %d'
                          % (sc, key, len(games), len(rows), len(blk.get('teams') or []),
                             len(blk.get('players') or []), changed))
            if games:
                fut.setdefault(sc, {}).setdefault(key, {}).update(blk)
    for line in report:
        print(line)
    if check:
        return
    json.dump(d, open(GAMES, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('written', GAMES, os.path.getsize(GAMES))


if __name__ == '__main__':
    main()
