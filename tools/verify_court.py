#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""배구 앱 전달본 정밀 검증 — 초기(선발) 라인업 · 교체 목록 · 프로필 사진 · 데이터 무결성.

사용: python3 tools/verify_court.py [/workspace/KOVO_PRO_ANALYST_STUDIO.html]
"""
import json
import re
import sys

HTML = sys.argv[1] if len(sys.argv) > 1 else '/workspace/KOVO_PRO_ANALYST_STUDIO.html'
src = open(HTML, encoding='utf-8').read()
ok, bad = [], []


def check(cond, msg):
    (ok if cond else bad).append(msg)


def script_json(sid):
    m = re.search(r'<script id="%s" type="application/json">(.*?)</script>' % sid, src, re.S)
    return json.loads(m.group(1)) if m else None


kd = script_json('kovo-data')
logos = script_json('kovo-logos') or {}
photos = script_json('kovo-photos') or {}

# 1) 앱 코드 존재
check('function gmCourtHtml(' in src, 'gmCourtHtml 정의')
check(src.count('function gmCourtHtml(') == 1, 'gmCourtHtml 중복 정의 없음')
check('function gmSubsHtml(' in src and src.count('function gmSubsHtml(') == 1, 'gmSubsHtml 정의 1회')
check('function gameInitialLineup(' in src and src.count('function gameInitialLineup(') == 1, 'gameInitialLineup 정의 1회')
check('function gameGender(' in src, 'gameGender 정의(퓨처스 누적 경로 예외 방지)')
check('function lineupsFromSets(' in src, 'lineupsFromSets 정의')
check('.vsub-row{' in src and '.vcourt-node .vc-ph{' in src, '교체 목록·코트 사진 CSS')

# 2) 초기 라인업 = 1세트 '-1' 선발집합과 일치 (live_patch · 박스 양쪽 대조)
lp = (kd.get('livePatch') or {})
lg = lp.get('live_games') or {}
box = json.load(open('data/box_023.json', encoding='utf-8'))
ord_ = {'hp': 'h', 'ap': 'a'}


def box_first_set(gkey):
    e = box[gkey]
    x = e['x']
    it, ip, i1 = x.index('tcode'), x.index('pname'), x.index('s1')
    out = {}
    for r in e['p']:
        if str(r[i1]) == '-1':
            out.setdefault(str(r[it]), []).append(r[ip])
    return out


checked = 0
for key, e in lg.items():
    if not e.get('initial_lineup'):
        continue
    season, gnum = key.split('|')
    gkey = '%s-1-201-%s' % (season, gnum)
    if gkey not in box:
        continue
    exp = box_first_set(gkey)
    lu = e['initial_lineup']
    for pref, tc in (('h', e.get('homeCode')), ('a', e.get('awayCode'))):
        names = [lu.get('%sp%d' % (pref, i)) for i in range(1, 9)]
        names = [n for n in names if n]
        if not names or not exp.get(str(tc)):
            continue
        want = exp[str(tc)]
        hangul = all(re.search(r'[가-힣]', n) for n in want)
        if hangul:
            check(sorted(names) == sorted(want), '%s %s 초기 라인업 = 1세트 선발 %d명(이름 일치)' % (key, tc, len(names)))
        else:
            # 박스 청크가 로마자로 적힌 선수는 이름 대신 인원·구성으로 대조한다
            check(len(names) == len(want), '%s %s 초기 라인업 %d명 = 1세트 선발 %d명(로마자 표기)' % (key, tc, len(names), len(want)))
        checked += 1
# 실제로 박스 청크가 있는 최근 종료 경기 수에 따라 대조 가능한 팀-경기 수가 달라진다
# (2026-12-04: live_games 남자 8경기 중 박스 보유 3경기 × 2팀 = 6). 있는 대조는 전부 통과해야 한다.
check(checked >= 6, 'initial_lineup 대조 %d개 팀-경기 완료' % checked)

# 3) 세트별 교체 투입(subs) 보존 · 값 검증
for key, e in lg.items():
    if e.get('state') != 'done':
        continue
    subs = e.get('subs') or []
    gkey = '%s-1-201-%s' % tuple(key.split('|'))
    if gkey not in box:
        continue
    x = box[gkey]['x']
    it, ip, i1 = x.index('tcode'), x.index('pname'), x.index('s1')
    want = set()
    for r in box[gkey]['p']:
        for s in range(5):
            try:
                v = float(str(r[x.index('s%d' % (s + 1))]))
            except (TypeError, ValueError):
                v = 0
            if v > 0:
                want.add((s + 1, str(r[it]), str(r[ip])))
    got = set((int(s['s']), str(s['t'])) for s in subs)
    check(got == set((s, t) for s, t, n in want),
          '%s 교체 투입 %d건 = 박스 세트·팀별 값 %d건' % (key, len(got), len(set((s, t) for s, t, n in want))))
    # 이름은 한글일 때만 일치 확인(박스 청크 일부는 로마자 표기)
    want_n = set((s, str(t), n) for s, t, n in want)
    if all(re.search(r'[가-힣]', n) for s, t, n in want_n):
        check(set((int(s['s']), str(s['t']), str(s['n'])) for s in subs) == want_n,
              '%s 교체 투입 선수 이름까지 일치' % key)
    else:
        check(len([1 for s in subs]) == len(want), '%s 교체 투입 %d건(이름 일부 로마자)' % (key, len(want)))

# 4) 프로필 사진 연결(코트 12명 · 교체 목록)
e = lg.get('023|55') or {}
lu = e.get('initial_lineup') or {}
pcode = {}
for p in (kd.get('players') or []):
    pcode.setdefault((p.get('n'), str(p.get('t'))), p.get('p'))
miss = []
for side, tc in (('h', '1005'), ('a', '1008')):
    for i in range(1, 9):
        nm = lu.get('%sp%d' % (side, i))
        if not nm:
            continue
        pc = pcode.get((nm, tc))
        if not pc or not photos.get(str(pc)):
            miss.append(nm)
check(not miss, '코트 선발 12명 프로필 사진 %s' % ('모두 연결' if not miss else '누락: %s' % miss))
subs = e.get('subs') or []
withphoto = sum(1 for s in subs if s.get('p') and photos.get(str(s['p'])))
check(len(subs) > 0 and withphoto >= len(subs) * 0.8,
      '교체 목록 %d건 중 사진 %d건(%.0f%%)' % (len(subs), withphoto, 100.0 * withphoto / max(1, len(subs))))

# 5) 기존 자산 무결성
man = json.load(open('data/manifest.json', encoding='utf-8'))
check(len(logos) == 16, '공식 SVG 로고 %d개' % len(logos))
check(len(photos) == 290, '내장 프로필 사진 %d개' % len(photos))
check(len(man.get('chunks') or []) == 67, '청크 %d개' % len(man.get('chunks') or []))
check(len(re.findall(r'class="tab-btn', src)) == 8, '탭 %d개' % len(re.findall(r'class="tab-btn', src)))
boxall = json.load(open('data/games.json', encoding='utf-8')).get('box') or {}
check(sum(len(v) for v in boxall.values()) > 700, '내장 박스스코어 %d경기' % sum(len(v) for v in boxall.values()))
check('v2.9.1' in src, '버전 표기 v2.9.1')
check('initial_lineup' in src, '앱이 initial_lineup 을 읽음')

print('PASS %d' % len(ok))
for m in ok:
    print('  ok  ', m)
if bad:
    print('FAIL %d' % len(bad))
    for m in bad:
        print('  FAIL', m)
sys.exit(1 if bad else 0)
