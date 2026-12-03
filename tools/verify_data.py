#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""앱 내장 데이터 ↔ KOVO 공식 API 대조 (#36888).

검사 항목
 1) 등록 로스터: 구단별 앱 roster vs /teams/{tcode}/players(REGISTER)
 2) 순위표: 앱 std[시즌] vs /stat/league/team-rank
 3) 선수 기록: 앱 pr[시즌][M/W] 표본 vs /stat/player-records (득점·공격·블로킹·서브·리시브)
 4) 일정·결과: 앱 sch[시즌] vs /stat/game-schedule (경기 수·최근 결과)
 5) 한국나이: 앱 korAge 규칙(올해-출생연도+1) 표본 확인

사용: python3 tools/verify_data.py [--sample 40]
"""
import json
import os
import sys
import urllib.parse
import urllib.request
import datetime
import io

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
BASE = 'https://user-api.kovo.co.kr'
HEADERS = {'Accept-Language': 'ko-KR', 'Origin': 'https://kovo.co.kr',
           'Referer': 'https://kovo.co.kr/', 'User-Agent': 'Mozilla/5.0'}
KST = datetime.timezone(datetime.timedelta(hours=9))
SAMPLE = int(sys.argv[sys.argv.index('--sample') + 1]) if '--sample' in sys.argv else 40


def api(path, params):
    url = BASE + path + '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    j = json.load(urllib.request.urlopen(req, timeout=30))
    if (j.get('result') or {}).get('status') != 200:
        return None
    return j.get('payload')


def load():
    core = json.load(io.open(os.path.join(DATA, 'core.json'), encoding='utf-8'))
    lp = json.load(io.open(os.path.join(DATA, 'live_patch.json'), encoding='utf-8'))
    return core, lp


def main():
    core, lp = load()
    season = '023'
    # 앱 화면은 live_patch 를 먼저 적용한다 — 검증도 같은 상태(병합본)로 본다
    if lp.get('pr'):
        core.setdefault('pr', {})
        for sc, e in lp['pr'].items():
            core['pr'].setdefault(sc, {})
            for g in ('M', 'W'):
                if (e or {}).get(g):
                    core['pr'][sc][g] = e[g]
    if lp.get('std'):
        core.setdefault('std', {})
        for sc, e in lp['std'].items():
            core['std'].setdefault(sc, {})
            for g in ('M', 'W'):
                if (e or {}).get(g):
                    core['std'][sc][g] = e[g]
    issues = []
    print('== 1) 등록 로스터 ==')
    app_by_team = {}
    for g, tm in (core.get('rosterTeams') or {}).items():
        for tc, codes in (tm or {}).items():
            app_by_team[str(tc)] = [str(c) for c in (codes or [])]
    for it in (lp.get('player_patches') or []):
        tc = str(it.get('t') or '')
        pc = str(it.get('p') or '')
        if not tc or not pc:
            continue
        cur = app_by_team.setdefault(tc, [])
        act = (it.get('roster_action') or '').lower()
        if act == 'remove' or it.get('st') in ('released', 'retired', 'free'):
            if pc in cur:
                cur.remove(pc)
        else:
            if pc not in cur:
                cur.append(pc)
    total_app = 0
    for tc in sorted(app_by_team):
        rows = app_by_team[tc]
        total_app += len(rows)
        pl = api('/teams/%s/players' % tc, {'seasonCode': season}) or []
        off = set()
        for x in pl:
            if str(x.get('playerStatus') or x.get('status') or 'REGISTER').upper().startswith('REGISTER') or True:
                off.add(str(x.get('pcode') or x.get('playerCode') or ''))
        off = set(x for x in off if x)
        app = set(rows)
        miss = off - app
        extra = app - off
        print('  %s 앱 %d / 공식 %d · 누락 %d %s · 초과 %d %s' % (tc, len(app), len(off), len(miss), sorted(miss)[:4], len(extra), sorted(extra)[:4]))
        if miss or extra:
            issues.append(('roster', tc, sorted(miss)[:5], sorted(extra)[:5]))
    print('  앱 로스터 합계', total_app)

    print('\n== 2) 순위표 ==')
    for g, code in (('M', '1'), ('W', '2')):
        off = api('/stat/league/team-rank', {'seasonCode': season, 'leagueCode': '201', 'gender': code}) or []
        app = ((core.get('std') or {}).get(season) or {}).get(g) or []
        appmap = {str(r[1]): r for r in app}
        diff = 0
        for r in off:
            tc = str(r.get('tcode'))
            a = appmap.get(tc)
            if not a:
                issues.append(('std-missing', g, tc)); diff += 1; continue
            if int(a[3]) != int(r.get('win') or 0) or int(a[4]) != int(r.get('lost') or 0):
                issues.append(('std', g, tc, 'app %s-%s' % (a[3], a[4]), 'off %s-%s' % (r.get('win'), r.get('lost')))); diff += 1
        print('  %s 앱 %d팀 / 공식 %d팀 · 불일치 %d' % (g, len(app), len(off), diff))

    print('\n== 3) 선수 기록 표본 ==')
    checked = 0
    bad = 0
    for g, code in (('M', '1'), ('W', '2')):
        pr = api('/stat/player-records', {'seasonCode': season, 'leagueCode': '201', 'gender': code, 'page': 0, 'size': 400}) or {}
        rows = pr.get('content') or []
        offmap = {str(x.get('pcode')): x for x in rows}
        app_rows = ((core.get('pr') or {}).get(season) or {}).get(g) or []
        if not app_rows:
            print('  %s 앱 기록 없음' % g)
            continue
        keys = ['pcode','pname','tcode','tsname','bnum','g','s','point','att','ats','atf','ate','atsp',
                'st','ss','sf','bt','bs','dt','ds','df','sett','sets','setf','rt','rs','rf','err',
                'oat','oas','oaf','oae','tat','tas','taf','tae','mat','mas','maf','mae','bat','bas','baf','bae',
                'sat','sas','saf','sae','csat','csas','csaf','csae','bsp','ssp','dsp','setsp','rsp','sasp']
        for a in app_rows[:SAMPLE]:
            if isinstance(a, dict):
                pc = str(a.get('pcode') or a.get('p') or '')
                get = a.get
            else:
                pc = str(a[0]); get = lambda k, a=a: (a[keys.index(k)] if (k in keys and keys.index(k) < len(a)) else None)
            o = offmap.get(pc)
            if not o:
                continue
            checked += 1
            for k in ('point', 'att', 'ats', 'bs', 'ss', 'rt', 'rs', 'sets'):
                av = get(k)
                ov = o.get(k)
                if ov is None or av is None:
                    continue
                if abs(float(av) - float(ov)) > 0.01:
                    bad += 1
                    issues.append(('pr', g, pc, k, av, ov))
        print('  %s 앱 %d행 / 공식 %d행' % (g, len(app_rows), len(rows)))
    print('  표본 %d명 · 불일치 %d' % (checked, bad))

    print('\n== 4) 일정·결과 ==')
    for g, code in (('M', '1'), ('W', '2')):
        off = api('/stat/game-schedule', {'gcode': '001', 'seasonCode': season, 'leagueCode': '201',
                                          'gender': code, 'page': 0, 'size': 400}) or {}
        oc = off.get('content') or []
        app = ((lp.get('sch') or {}).get(season) or {}).get(g) or []
        print('  %s 앱 %d경기 / 공식 %d경기' % (g, len(app), len(oc)))
        if abs(len(app) - len(oc)) > 2:
            issues.append(('sch-count', g, len(app), len(oc)))
        omap = {int(x.get('gnum')): x for x in oc}
        mism = 0
        for e in app[-12:]:
            o = omap.get(int(e.get('n')))
            if not o:
                continue
            if int(e.get('hs') or 0) != int(o.get('hspoint') or 0) or int(e.get('as') or 0) != int(o.get('aspoint') or 0):
                mism += 1
                issues.append(('sch-score', g, e.get('n'), '%s:%s' % (e.get('hs'), e.get('as')),
                               '%s:%s' % (o.get('hspoint'), o.get('aspoint'))))
        print('  %s 최근 12경기 스코어 불일치 %d' % (g, mism))

    print('\n== 5) 한국나이 규칙 ==')
    today = datetime.datetime.now(KST)
    print('  올해', today.year, '→ 나이 =', today.year, '- 출생연도 + 1')
    pls = (core.get('players') or [])[:5]
    for p in pls:
        b = str(p.get('birth') or '')
        if len(b) >= 4 and b[:4].isdigit():
            print('   %s %s → 한국나이 %d' % (p.get('n'), b, today.year - int(b[:4]) + 1))

    print('\n== 결과 ==')
    if not issues:
        print('불일치 0건')
    else:
        print('불일치 %d건' % len(issues))
        for x in issues[:25]:
            print('  -', x)
    return 0 if not issues else 1


if __name__ == '__main__':
    sys.exit(main())
