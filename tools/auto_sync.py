#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KOVO 공식 API 경기 일정·결과·순위·실시간 라인업 경량 동기화 (GitHub Actions / 주기 실행 공용).

- `user-api.kovo.co.kr` 의 실측 응답만 사용한다(추정·합성 0건).
- `data/live_patch.json` 에 아래를 다시 만든다.
    live            snapshot_at·today·upcoming·recent  (기존과 동일)
    sch[시즌]        정규리그 전체 일정·결과            (기존과 동일)
    std[시즌]        남/녀 최신 순위표 (team-rank)
    live_games       오늘·진행 중 경기의 실시간 라인업·문자중계 (real-time)
    recent_details   남/녀 최근 종료 4경기의 경기 상세(양팀 엔트리·선수 세부 기록)
    gen·checked_at   실행 시각
- 왜 필요한가: 안드로이드에서 단일 HTML 을 `file://` 로 열면 `Origin: null` 이 전송되어
  KOVO 공식 API 가 403 으로 막힌다. 그래서 순위·실시간 라인업·경기 상세를 여기에 실어
  GitHub Raw / jsDelivr(ACAO *)로 내려받게 한다. 실패한 항목은 기존 값을 그대로 보존한다.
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
DETAIL_N = 4          # 남/녀 각각 최근 종료 몇 경기의 상세를 싣는지
FEED_N = 25           # 문자중계 최근 몇 건
LIVE_KEEP_DAYS = 2    # live_games 를 며칠치까지 남길지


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


# ---------------------------------------------------------------- 순위 (std)
def fetch_rank(season, gender):
    """KOVO 공식 팀 순위 → 앱이 읽는 배열 [순위,구단코드,구단명,승,패,승점,세트득,세트실,점수득,점수실,연속,기준일]."""
    payload = api('/stat/league/team-rank', {
        'seasonCode': season, 'leagueCode': '201', 'gender': gender,
    })
    if not payload:
        return None
    rows = []
    for r in payload:
        rows.append([
            r.get('rank'), str(r.get('tcode') or ''), r.get('tsname') or '',
            int(r.get('win') or 0), int(r.get('lost') or 0),
            r.get('winp') if r.get('winp') is not None else 0,
            int(r.get('swin') or 0), int(r.get('slost') or 0),
            int(r.get('point') or 0), int(r.get('lpoint') or 0),
            r.get('con') or '', r.get('udate') or '',
        ])
    return rows or None


def rebuild_std(lp, season):
    std = lp.setdefault('std', {})
    entry = dict(std.get(season) or {})
    changed = False
    got = {}
    for gender, key in (('1', 'M'), ('2', 'W')):
        rows = fetch_rank(season, gender)
        got[key] = rows
        if rows and entry.get(key) != rows:
            entry[key] = rows
            changed = True
    if changed:
        std[season] = entry
    return got, changed


# ------------------------------------------------------ 실시간 라인업 (live_games)
BOX_KEYS = [
    'tcode', 'pcode', 'pname', 'position', 'bnum', 'cap', 's1', 's2', 's3', 's4', 's5',
    'point', 'att', 'ats', 'atf', 'ate', 'atsp',
    'oat', 'oas', 'oaf', 'oae', 'tat', 'tas', 'taf', 'tae', 'mat', 'mas', 'maf', 'mae',
    'bat', 'bas', 'baf', 'bae', 'sat', 'sas', 'saf', 'sae', 'csat', 'csas', 'csaf', 'csae',
    'st', 'ss', 'sf', 'bt', 'bs', 'blkvb', 'bf', 'blke', 'blkas',
    'dt', 'ds', 'df', 'de', 'sett', 'sets', 'setf', 'sete', 'rt', 'rs', 'rf', 'err', 'terr', 'warning',
]


def norm_player(o):
    """index.html 의 normRecFromJson 과 같은 모양으로 맞춘다(앱이 그대로 읽는다)."""
    r = {
        'tcode': o.get('tcode'), 'tsname': o.get('tsname'), 'pcode': o.get('pcode'),
        'pname': o.get('pname'), 'pos': o.get('position'), 'bnum': o.get('bnum'),
        'cap': o.get('ynCaptain'), 'sets': [o.get('ynS%d' % i) for i in range(1, 6)],
    }
    for k in BOX_KEYS:
        if k in o:
            r[k] = o[k]
    return r


def live_state(gm):
    """fetchRealTime 과 같은 규칙으로 상태·진행 세트를 계산한다."""
    def n(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0
    hp, ap, seting = n(gm.get('homeSetPoint')), n(gm.get('awaySetPoint')), n(gm.get('setIng'))
    sets = []
    for i in range(1, 6):
        h, a = n(gm.get('homeS%dPoint' % i)), n(gm.get('awayS%dPoint' % i))
        if h or a:
            sets.append([h, a])
    if hp >= 3 or ap >= 3:
        state = 'done'
    elif seting > 0 or sets:
        state = 'live'
    else:
        state = 'live' if str(gm.get('onair')) == '1' else 'sched'
    if state == 'live' and 1 <= seting <= 5 and len(sets) < seting:
        sets.append([0, 0])
    cur = -1
    if state == 'live' and sets:
        last, no = sets[-1], len(sets)
        tgt = 15 if no >= 5 else 25
        finished = max(last) >= tgt and abs(last[0] - last[1]) >= 2
        if not finished:
            cur = len(sets) - 1
    return hp, ap, seting, sets, state, cur


def fetch_live_game(season, g, now_ms):
    """진행 중·오늘 경기의 실시간 라인업·문자중계. game 이 없으면 None(경기 전)."""
    # round 는 그 경기의 라운드여야 한다. 0 으로 보내면 KOVO 가 lineup·feed 를 비워서 준다
    # (2026-12-02 실측: round=0 → lineup null·feed 0, round=2 → 선발 6명+리베로·문자중계 40건).
    payload = api('/stat/real-time', {
        'season': season, 'round': g.get('r') or 0, 'gnum': g['n'], 'gcode': '001',
        'hcode': g['h'], 'acode': g['a'], 'page': 0, 'size': 40,
    })
    if not payload or not payload.get('game'):
        return None
    gm = payload['game']
    hp, ap, seting, sets, state, cur = live_state(gm)
    return {
        'hp': hp, 'ap': ap, 'setIng': seting, 'sets': sets, 'cur': cur,
        'state': state, 'at': now_ms,
        'homeCode': gm.get('homeCode'), 'awayCode': gm.get('awayCode'),
        'lineup': payload.get('lineup') or None,
        'feed': (payload.get('feed') or [])[-FEED_N:],
        'subbedAt': {},
        'players': [norm_player(p) for p in (payload.get('player') or [])],
        'team': list(payload.get('team') or []),
    }


def rebuild_live_games(lp, season, games_by_gender, now):
    """오늘·진행 중 경기의 실시간 라인업·문자중계를 받고, 최근 종료 경기는 라인업만 남긴다.

    종료 경기까지 남기는 이유: 경기 상세 모달의 2D 배구장(gmCourtHtml)이 L.lineup 으로 그려지기 때문이다.
    (라인업·세트 스코어만 ~1KB, 선수 기록·문자중계는 싣지 않는다)
    """
    store = lp.setdefault('live_games', {})
    old = dict(store)
    today = now.strftime('%Y-%m-%d')
    keep_since = (now - datetime.timedelta(days=LIVE_KEEP_DAYS)).strftime('%Y-%m-%d')
    now_ms = int(now.timestamp() * 1000)
    out, hit, tried = {}, 0, 0
    for key, games in games_by_gender.items():
        if games is None:
            continue
        targets = []
        for e in games:
            if e['lc'] != '201':
                continue
            if e['d'] == today or (keep_since <= e['d'] < today and not is_finished(e)):
                targets.append((e, 'full'))
        fin = [e for e in games if e['lc'] == '201' and is_finished(e) and e['d'] <= today]
        fin.sort(key=lambda e: (e['d'], e['t'], e['n']), reverse=True)
        for e in fin[:DETAIL_N]:
            targets.append((e, 'lite'))
        for e, mode in targets:
            tried += 1
            L = fetch_live_game(season, e, now_ms)
            if not L or not L.get('lineup'):
                continue
            k = '%s|%s' % (season, e['n'])
            if mode == 'lite':
                L = {kk: L[kk] for kk in ('hp', 'ap', 'setIng', 'sets', 'cur', 'state', 'at',
                                          'homeCode', 'awayCode', 'lineup') if kk in L}
            out[k] = L
            hit += 1
    # 이번에 확인하지 못한(응답 없음) 기존 항목은 남겨 두되, 오래된 것은 버린다
    for k, v in old.items():
        if k in out:
            continue
        parts = k.split('|')
        gnum = int(parts[-1]) if parts and parts[-1].isdigit() else 0
        still = False
        for games in games_by_gender.values():
            for e in (games or []):
                if e['n'] == gnum and e['d'] >= keep_since:
                    still = True
                    break
        if still:
            out[k] = v
    changed = out != old
    lp['live_games'] = out
    return hit, tried, changed


# --------------------------------------------------- 종료 경기 상세 (recent_details)
def fetch_detail(season, e):
    payload = api('/stat/game-schedule/%d' % e['n'], {
        'gcode': '001', 'seasonCode': season, 'leagueCode': e['lc'],
        'gender': e['g'], 'round': '',
    })
    if not payload:
        return None
    if not (payload.get('team') or payload.get('player')):
        return None
    # 앱은 game·player·team 만 읽는다. 전 시즌 순위 스냅샷(ranking)은 빼서 청크를 줄인다.
    return {'game': payload.get('game'), 'player': payload.get('player') or [],
            'team': payload.get('team') or []}


def rebuild_recent_details(lp, season, games_by_gender, now):
    """남/녀 각 최근 종료 경기의 상세(양팀 엔트리·선수 세부 기록)를 실어 둔다."""
    store = lp.setdefault('recent_details', {})
    old = dict(store)
    now_ms = int(now.timestamp() * 1000)
    today = now.strftime('%Y-%m-%d')
    out, hit, tried = {}, 0, 0
    for key, games in games_by_gender.items():
        if games is None:
            # 이번 실행에서 그 성별 API 가 실패했으면 아래 '기존 항목 유지' 단계가 값을 보존한다
            continue
        fin = [e for e in games if e['lc'] == '201' and is_finished(e) and e['d'] <= today]
        fin.sort(key=lambda e: (e['d'], e['t'], e['n']), reverse=True)
        for e in fin[:DETAIL_N]:
            tried += 1
            k = '%s|%s|%s' % (season, e['lc'], e['n'])
            payload = fetch_detail(season, e)
            if not payload:
                if k in old:
                    out[k] = old[k]
                continue
            out[k] = {'payload': payload, 'at': now_ms}
            hit += 1
    # 이번에 조회하지 않은(다른 성별·실패분) 기존 항목은 남긴다
    for k, v in old.items():
        if k not in out:
            out[k] = v
    changed = out != old
    lp['recent_details'] = out
    return hit, tried, changed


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
    std_got, std_changed = rebuild_std(lp, season)
    lg_hit, lg_tried, lg_changed = rebuild_live_games(lp, season, games, now)
    rd_hit, rd_tried, rd_changed = rebuild_recent_details(lp, season, games, now)
    lp['gen'] = now_iso
    lp['checked_at'] = now_iso

    counts = {k: (len(v) if v is not None else None) for k, v in games.items()}
    print('[auto_sync] season', season, 'games M/W', counts)
    print('[auto_sync] live changed:', live_changed or 'none', '| sch changed:', sch_changed)
    print('[auto_sync] std M/W:', len(std_got.get('M') or []), len(std_got.get('W') or []), '| changed:', std_changed)
    print('[auto_sync] live_games', lg_hit, '/', lg_tried, '| changed:', lg_changed)
    print('[auto_sync] recent_details', rd_hit, '/', rd_tried, '| changed:', rd_changed)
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
