#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KOVO 공식 API 경기 일정·결과 경량 동기화 (GitHub Actions / 주기 실행 공용).

- `user-api.kovo.co.kr` 의 `stat/game-schedule` 실측 응답만 사용한다(추정·합성 없음).
- `data/live_patch.json` 의 `live`(snapshot_at·today·upcoming·recent)와 `sch[시즌]`를
  KOVO 공식 일정·결과로 다시 만든다. `gen`·`checked_at` 도 실행 시각으로 갱신한다.
- `player_patches`·`notices`·`ai_facts`(선수 이동·공지·AI 사실)는 손대지 않는다.
  기사·구단 발표 확인과 편집 판단이 필요한 영역이라 수동 점검 몫으로 남긴다.
- `.js` 래퍼와 manifest 의 sha256/bytes 는 이 스크립트가 아니라
  `tools/verify_manifest.py --fix` 가 실제 파일 기준으로 다시 쓴다.

사용:
    python3 tools/auto_sync.py            # 동기화 후 결과 출력
    python3 tools/auto_sync.py --check    # 파일을 쓰지 않고 무엇이 바뀔지만 출력
"""
import json
import os
import sys
import time
import datetime
import urllib.request
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, '..', 'data')
LP = os.path.join(DATA, 'live_patch.json')
MAN = os.path.join(DATA, 'manifest.json')

BASE = 'https://user-api.kovo.co.kr'
KST = datetime.timezone(datetime.timedelta(hours=9))
HEADERS = {
    'Accept-Language': 'ko-KR',
    'Origin': 'https://kovo.co.kr',
    'Referer': 'https://kovo.co.kr/',
    'Accept': 'application/json, text/plain, */*',
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/120.0 Safari/537.36'),
}
RECENT_N = 10


def api(path, params, timeout=30, retries=4):
    """KOVO 공식 API GET. 실패하면 None 을 돌려주고 호출부가 기존 값을 유지한다."""
    url = BASE + path + '?' + urllib.parse.urlencode(params, doseq=True)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                j = json.loads(r.read().decode('utf-8', 'ignore'))
            res = j.get('result') or {}
            if res.get('status') == 200:
                return j.get('payload')
            last = '%s %s' % (res.get('status'), res.get('message'))
            if res.get('status') in (400, 404):
                return None
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__ + ':' + str(e)[:80]
        time.sleep(0.8 * (i + 1))
    print('[auto_sync] FAIL', path, params, last, file=sys.stderr)
    return None


def fetch_games(season, league_code, gender):
    """리그·성별 전체 일정(끝난 경기 결과 포함)."""
    payload = api('/stat/game-schedule', {
        'seasonCode': season, 'leagueCode': league_code, 'gender': gender,
        'page': 0, 'size': 400,
    })
    if not payload:
        return None
    content = payload.get('content') or []
    return content or None


def set_rows(g):
    """세트별 점수 [[홈,원정], ...]. 진행 중 세트도 실제 값 그대로 넣는다."""
    rows = []
    for i in range(1, 6):
        h = int(g.get('hs%dpoint' % i) or 0)
        a = int(g.get('as%dpoint' % i) or 0)
        if h or a:
            rows.append([h, a])
    return rows


def to_entry(g, gender):
    """앱이 읽는 축약 필드로 변환(live_patch.json 기존 스키마와 동일)."""
    return {
        'n': int(g.get('gnum') or 0),
        'lc': str(g.get('leagueCode') or ''),
        'r': int(g.get('round') or 0),
        'rn': g.get('roundName') or '',
        'd': g.get('gdate') or '',
        't': g.get('gstime') or '',
        'h': str(g.get('hcode') or ''),
        'a': str(g.get('acode') or ''),
        'hs': int(g.get('hspoint') or 0),
        'as': int(g.get('aspoint') or 0),
        's': set_rows(g),
        'pl': g.get('place') or '',
        'sp': int(g.get('spectators') or 0),
        'g': str(gender),
        'hc': g.get('hsname') or '',
        'ac': g.get('asname') or '',
    }


def is_finished(e):
    """배구는 3세트를 먼저 따낸 팀이 승리한다 → 한쪽 세트 승수 3 이상이면 종료."""
    return max(e['hs'], e['as']) >= 3


def build(season):
    """성별(M/W) 일정·결과를 만들어 돌려준다. 실패한 성별은 None."""
    out = {}
    for gender, key in (('1', 'M'), ('2', 'W')):
        raw = fetch_games(season, '201', gender)
        out[key] = None if raw is None else [to_entry(g, gender) for g in raw]
    return out


def rebuild_live(lp, games_by_gender, now):
    today = now.strftime('%Y-%m-%d')
    live = lp.setdefault('live', {})
    changed = []
    live['snapshot_at'] = now.isoformat(timespec='seconds')
    live['latest_season'] = live.get('latest_season') or '023'

    today_map, up_map, recent_map = {}, {}, {}
    for key, games in games_by_gender.items():
        if games is None:
            # 이번 실행에서 그 성별 API 가 실패했으면 기존 값을 그대로 보존한다.
            today_map[key] = (lp.get('live', {}).get('today') or {}).get(key)
            up_map[key] = (lp.get('live', {}).get('upcoming') or {}).get(key)
            recent_map[key] = (lp.get('live', {}).get('recent') or {}).get(key)
            continue
        games = sorted(games, key=lambda e: (e['d'], e['t'], e['n']))
        today_map[key] = [e for e in games if e['d'] == today]
        up_map[key] = [e for e in games if e['d'] >= today and not is_finished(e)]
        fin = [e for e in games if is_finished(e) and e['d'] <= today]
        fin.sort(key=lambda e: (e['d'], e['t'], e['n']), reverse=True)
        recent_map[key] = fin[:RECENT_N]

    for field, value in (('today', today_map), ('upcoming', up_map), ('recent', recent_map)):
        old = lp['live'].get(field)
        if old != value:
            changed.append(field)
        lp['live'][field] = value
    return changed


def rebuild_sch(lp, season, games_by_gender):
    sch = lp.setdefault('sch', {})
    entry = dict(sch.get(season) or {})
    changed = False
    for key, games in games_by_gender.items():
        if games is None:
            continue
        ordered = sorted(games, key=lambda e: (e['d'], e['t'], e['n']))
        if entry.get(key) != ordered:
            changed = True
        entry[key] = ordered
    if changed:
        sch[season] = entry
    return changed


def main():
    check_only = '--check' in sys.argv
    now = datetime.datetime.now(KST)
    now_iso = now.isoformat(timespec='seconds')

    man = json.load(open(MAN, encoding='utf-8'))
    season = str(man.get('latest_season') or '023')
    lp = json.load(open(LP, encoding='utf-8'))

    games = build(season)
    if games.get('M') is None and games.get('W') is None:
        print('[auto_sync] KOVO API 응답 없음 — 기존 live_patch 유지', file=sys.stderr)
        return 1

    live_changed = rebuild_live(lp, games, now)
    sch_changed = rebuild_sch(lp, season, games)
    lp['gen'] = now_iso
    lp['checked_at'] = now_iso

    counts = {k: (len(v) if v is not None else None) for k, v in games.items()}
    print('[auto_sync] season', season, 'games M/W', counts)
    print('[auto_sync] live changed:', live_changed or 'none', '| sch changed:', sch_changed)
    print('[auto_sync] today M/W:', len(lp['live']['today'].get('M') or []),
          len(lp['live']['today'].get('W') or []))
    if lp['live']['recent'].get('M'):
        r = lp['live']['recent']['M'][0]
        print('[auto_sync] recent M latest:', r['d'], r['t'], r['hc'], r['hs'], ':', r['as'], r['ac'])
    if lp['live']['upcoming'].get('M'):
        u = lp['live']['upcoming']['M'][0]
        print('[auto_sync] next M:', u['d'], u['t'], u['hc'], 'vs', u['ac'])

    if check_only:
        print('[auto_sync] --check: 파일을 쓰지 않았습니다')
        return 0

    with open(LP, 'w', encoding='utf-8') as f:
        f.write(json.dumps(lp, ensure_ascii=False, separators=(',', ':')))
    print('[auto_sync] live_patch.json written', now_iso)
    return 0


if __name__ == '__main__':
    sys.exit(main())
