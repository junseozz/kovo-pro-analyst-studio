#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KOVO API 후보 엔드포인트를 훑어 세트별 라인업·교체 기록을 주는 곳이 있는지 확인."""
import json, urllib.request, urllib.parse

BASE = 'https://user-api.kovo.co.kr'
H = {'Accept-Language': 'ko-KR', 'Origin': 'https://kovo.co.kr', 'Referer': 'https://kovo.co.kr/',
     'Accept': 'application/json, text/plain, */*',
     'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'}

COMMON = {'season': '023', 'seasonCode': '023', 'round': '2', 'gnum': '55', 'gcode': '001',
          'hcode': '1005', 'acode': '1008', 'leagueCode': '201', 'gender': '1', 'gpart': '201'}

PATHS = [
    '/stat/lineup', '/stat/game-lineup', '/stat/line-up', '/stat/set-lineup',
    '/stat/game-record', '/stat/record', '/stat/game-detail', '/stat/game-info',
    '/stat/game-schedule/55', '/stat/game-schedule/55/lineup', '/stat/game-schedule/55/record',
    '/stat/game-result', '/stat/replace', '/stat/substitution', '/stat/game/substitution',
    '/stat/game-player', '/stat/game-players', '/stat/player-record', '/stat/game-set',
    '/stat/game-schedule/55?tab=lineup', '/game/game-schedule/55',
]


def get(path, params):
    url = BASE + path + '?' + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=20) as r:
            return r.status, r.read()[:600].decode('utf-8', 'ignore')
    except Exception as e:
        return getattr(e, 'code', 'ERR'), str(e)[:120]


for p in PATHS:
    code, body = get(p, COMMON)
    print(p, '->', code, str(body)[:200].replace('\n', ' '))
