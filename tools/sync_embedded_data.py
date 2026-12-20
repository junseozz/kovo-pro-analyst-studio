#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""index.html 안의 내장 데이터(kovo-data)를 data/live_patch.json 최신 결과로 맞춘다.

- KD.gen        ← live_patch.gen            (홈 화면 '데이터 기준' 날짜)
- KD.sch[시즌]  ← live_patch.sch[시즌]      (경기 결과·일정)
- KD.std[시즌]  ← live_patch.std[시즌]      (최신 순위표)
- KD.livePatch  ← player_patches·notices·ai_facts + std·live_games·recent_details·gen
  → 파일을 그대로 열어도(file://, KOVO API 403) 순위·경기결과·실시간 라인업·경기 상세가 보인다.

사용: python3 tools/sync_embedded_data.py [index.html]
"""
import json
import os
import sys
import hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, 'data')
LP = os.path.join(DATA, 'live_patch.json')
TAG = '<script id="kovo-data" type="application/json">'


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'index.html')
    lp = json.load(open(LP, encoding='utf-8'))
    season = str(json.load(open(os.path.join(DATA, 'manifest.json'), encoding='utf-8'))
                 .get('latest_season') or '023')

    s = open(path, encoding='utf-8').read()
    a = s.index(TAG) + len(TAG)
    b = s.index('</script>', a)
    d = json.loads(s[a:b])

    d['gen'] = lp.get('gen') or d.get('gen')

    sch = d.setdefault('sch', {})
    for sc, entry in (lp.get('sch') or {}).items():
        cur = sch.setdefault(sc, {})
        for k in ('M', 'W'):
            if entry.get(k):
                cur[k] = entry[k]

    # 내장본에 통째로 빠진 시즌은 data/core.json 에서 채운다.
    # (과거 시즌 순위·선수 기록이 사라지면 '최근 3개년·과거 시즌' 화면이 현재 시즌만 보인다 — v2.9.5)
    try:
        core = json.load(open(os.path.join(DATA, 'core.json'), encoding='utf-8'))
    except Exception:
        core = {}
    for _k in ('std', 'pr'):
        dst0 = d.setdefault(_k, {})
        for sc, entry in ((core.get(_k) or {}) if isinstance(core, dict) else {}).items():
            cur0 = dst0.setdefault(sc, {})
            for k in ('M', 'W'):
                if entry.get(k) and not cur0.get(k):
                    cur0[k] = entry[k]

    std = d.setdefault('std', {})
    for sc, entry in (lp.get('std') or {}).items():
        cur = std.setdefault(sc, {})
        for k in ('M', 'W'):
            if entry.get(k):
                cur[k] = entry[k]

    # 퓨처스 일정·세트 점수(교정본)도 내장 데이터에 함께 싣는다
    try:
        games = json.load(open(os.path.join(DATA, 'games.json'), encoding='utf-8'))
        if games.get('fut'):
            d['fut'] = games['fut']
    except Exception:
        pass

    # 시즌 누적 선수 기록(pr) — 파일만 열어도 최신 시즌 기록이 보이게
    # 주의: d['pr'] = lp['pr'] 로 통째로 갈아치우면 내장된 과거 시즌(001~022)이 사라진다.
    #       시즌별로 병합해 최신 시즌(live_patch)만 덮어쓴다.
    if lp.get('pr'):
        prd = d.setdefault('pr', {})
        for sc, entry in lp['pr'].items():
            cur = prd.setdefault(sc, {})
            for k in ('M', 'W'):
                if entry.get(k):
                    cur[k] = entry[k]
    lpe = d.setdefault('livePatch', {})
    if lp.get('pr'):
        lpe['pr'] = lp['pr']
    if lp.get('player_patches'):
        lpe['player_patches'] = lp['player_patches']
    if lp.get('notices'):
        lpe['notices'] = lp['notices']
    if lp.get('ai_facts'):
        lpe['ai_facts'] = lp['ai_facts']
    lpe['std'] = lp.get('std') or {}
    lpe['live_games'] = lp.get('live_games') or {}
    lpe['recent_details'] = lp.get('recent_details') or {}
    if lp.get('rally'):
        # v2.12.0: 경기별 문자중계 서브권 랠리 로그(실측) — 사이드아웃%/브레이크포인트% 계산용
        lpe['rally'] = lp['rally']
        d['rally'] = lp['rally']
    lpe['gen'] = lp.get('gen')

    h = d.setdefault('hashes', {})
    h['live_patch'] = hashlib.sha256(open(LP, 'rb').read()).hexdigest()
    # 내장본과 같은 청크는 해시를 manifest 최신값으로 맞춘다 — 그대로 두면 앱을 켜질
    # 때마다 core·games·season·news(약 9MB)를 다시 내려받아 폰에서 갱신이 멈춘 것처럼 보인다.
    try:
        man = json.load(open(os.path.join(DATA, 'manifest.json'), encoding='utf-8'))
        for c in (man.get('chunks') or []):
            if not c.get('lazy') and c.get('sha256'):
                h[c['id']] = c['sha256']
    except Exception:
        pass

    body = json.dumps(d, ensure_ascii=False, separators=(',', ':'))
    out = s[:a] + body + s[b:]
    open(path, 'w', encoding='utf-8').write(out)
    print('[sync_embedded] season', season, 'gen', d['gen'],
          '| sch M', len(sch.get(season, {}).get('M') or []),
          '| std M', len(std.get(season, {}).get('M') or []),
          '| live_games', len(lpe['live_games']), '| recent_details', len(lpe['recent_details']),
          '| index.html', os.path.getsize(path), 'bytes')


if __name__ == '__main__':
    main()
