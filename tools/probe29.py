#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rebuild_live_games 동작 검증: 초기 라인업 보존/확정, 교체쌍, subs 목록."""
import sys, json, datetime
sys.path.insert(0, 'tools')
import auto_sync as A

now = datetime.datetime.now(A.KST)
now_ms = int(now.timestamp() * 1000)

G = {'n': 99, 'lc': '201', 'r': 2, 'rn': '2라운드', 'd': now.strftime('%Y-%m-%d'), 't': '19:00',
     'h': '1005', 'a': '1008', 'hs': 1, 'as': 0, 's': [[25, 20]], 'pl': '', 'sp': 0, 'g': '1'}
GAMES = {'M': [G], 'W': []}


def fake(state, seting, lineup, pairs):
    return lambda season, g, ms: {
        'hp': 1, 'ap': 0, 'setIng': seting, 'sets': [[25, 20]], 'cur': 0, 'state': state,
        'at': ms, 'homeCode': '1005', 'awayCode': '1008', 'lineup': lineup,
        'feed': [], 'subs_ev': pairs, 'subbedAt': {}, 'players': [], 'team': [],
    }


LU1 = {'hp1': '김진영', 'hp2': '이준협', 'hp3': '허수봉', 'hp4': '정태준', 'hp5': '신호진', 'hp6': '레오',
       'hp7': '박경민', 'hp8': '', 'ap1': '전광인', 'ap2': '페이즈', 'ap3': '러셀', 'ap4': '차지환',
       'ap5': '박창성', 'ap6': '곽명우', 'ap7': '정성현', 'ap8': '김도훈'}
P1 = [{'t': '1005', 'out': {'n': '이준협', 'p': '1000227', 'no': 20}, 'in': {'n': '김명관', 'p': '0002233', 'no': 6}}]
LU2 = dict(LU1, hp2='김명관')          # 2세트: 이준협 → 김명관

lp = {}
orig = A.fetch_live_game

# 1) 경기 중 1세트(교체 없음) → 관측 라인업이 초기 라인업
A.fetch_live_game = fake('live', 1, LU1, [])
A.rebuild_live_games(lp, '023', GAMES, now, {})
first = lp['live_games']['023|99']['initial_lineup']
print('1) lu_src', lp['live_games']['023|99']['lu_src'], 'hp2', first['hp2'])

# 2) 경기 중 2세트(교체 1건) → 초기 라인업은 그대로 보존(덮어쓰지 않음)
A.fetch_live_game = fake('live', 2, LU2, P1)
A.rebuild_live_games(lp, '023', GAMES, now, {})
e = lp['live_games']['023|99']
print('2) lu_src', e['lu_src'], 'initial hp2', e['initial_lineup']['hp2'], '| 해석 hp2(역산)', A.initial_by_pairs(LU2, P1)['hp2'])

# 3) 경기가 끝나고 공식 상세가 오면 세트1 출전값으로 확정
detail = {'player': [
    {'tcode': '1005', 'pname': '이준협', 'position': 'S', 'bnum': 20, 'pcode': '1000227', 'ynS1': '-1', 'ynS2': '-1'},
    {'tcode': '1005', 'pname': '허수봉', 'position': 'OH', 'bnum': 7, 'pcode': '0001873', 'ynS1': '-1'},
    {'tcode': '1005', 'pname': '레오', 'position': 'OH', 'bnum': 16, 'pcode': '0001361', 'ynS1': '-1'},
    {'tcode': '1005', 'pname': '정태준', 'position': 'MB', 'bnum': 31, 'pcode': '1000139', 'ynS1': '-1'},
    {'tcode': '1005', 'pname': '김진영', 'position': 'MB', 'bnum': 10, 'pcode': '1000364', 'ynS1': '-1'},
    {'tcode': '1005', 'pname': '장추안', 'position': 'OP', 'bnum': 2, 'pcode': '1000639', 'ynS1': '-1'},
    {'tcode': '1005', 'pname': '박경민', 'position': 'L', 'bnum': 5, 'pcode': '1000060', 'ynS1': '-1'},
    {'tcode': '1005', 'pname': '김명관', 'position': 'OP', 'bnum': 6, 'pcode': '0002233', 'ynS2': '3'},
    {'tcode': '1008', 'pname': '김대환', 'position': 'S', 'bnum': 6, 'pcode': '1000367', 'ynS1': '-1'},
    {'tcode': '1008', 'pname': '전광인', 'position': 'OH', 'bnum': 12, 'pcode': '0001462', 'ynS1': '-1'},
    {'tcode': '1008', 'pname': '차지환', 'position': 'OH', 'bnum': 8, 'pcode': '0001993', 'ynS1': '-1'},
    {'tcode': '1008', 'pname': '페이즈', 'position': 'MB', 'bnum': 10, 'pcode': '1000645', 'ynS1': '-1'},
    {'tcode': '1008', 'pname': '박창성', 'position': 'MB', 'bnum': 17, 'pcode': '1000086', 'ynS1': '-1'},
    {'tcode': '1008', 'pname': '러셀', 'position': 'OP', 'bnum': 40, 'pcode': '1000036', 'ynS1': '-1'},
    {'tcode': '1008', 'pname': '정성현', 'position': 'L', 'bnum': 3, 'pcode': '0001483', 'ynS1': '-1'},
]}
A.fetch_live_game = fake('done', 2, LU2, P1)
GAMES['M'][0] = dict(G, **{'hs': 3, 'as': 0})
A.rebuild_live_games(lp, '023', GAMES, now, {99: detail})
e = lp['live_games']['023|99']
print('3) lu_src', e['lu_src'], '| hp2', e['initial_lineup']['hp2'], '| hp1', e['initial_lineup']['hp1'],
      '| hp7', e['initial_lineup']['hp7'], '| ap8', repr(e['initial_lineup'].get('ap8')))
print('   subs', e['subs'])
A.fetch_live_game = orig
