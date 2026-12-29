#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KOVO 공식 API 경기 일정·결과·순위·실시간 라인업 경량 동기화 (GitHub Actions / 주기 실행 공용).

- `user-api.kovo.co.kr` 의 실측 응답만 사용한다(추정·합성 0건).
- `data/live_patch.json` 에 아래를 다시 만든다.
    live            snapshot_at·today·upcoming·recent  (기존과 동일)
    sch[시즌]        정규리그 전체 일정·결과            (기존과 동일)
    std[시즌]        남/녀 최신 순위표 (team-rank)
    live_games       오늘·진행 중 경기와 최근 종료 경기의 실시간 라인업·문자중계
                     (+ initial_lineup 초기 라인업 · subs 세트별 교체 투입 · subs_ev 문자중계 교체쌍)
    recent_details   남/녀 최근 종료 4경기의 경기 상세(양팀 엔트리·선수 세부 기록)
    set_snaps        진행 중·방금 끝난 경기의 세트별 누적 스냅샷(set_snaps[시즌|리그|경기번호][세트] = {captured_at, exact, sets_done, lineup, players})
                     — KOVO 는 세트별 선수 기록을 공시하지 않아, 실시간 응답(player)이 세트 종료를 지나간 직후의 누적 기록을 그대로 저장한다.
                     앱(v2.16.1 V2161)은 1세트 = snap[1], N세트 = Δ = snap[N] − snap[N−1] 로 세트별 실측 세이버를 계산한다.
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
SET_SNAP_KEYS = ['point', 'err', 'att', 'ats', 'atf', 'ate', 'oat', 'oas', 'oaf', 'oae', 'tat', 'tas', 'taf', 'tae',
                 'mat', 'mas', 'maf', 'mae', 'bat', 'bas', 'baf', 'bae', 'sat', 'sas', 'saf', 'sae',
                 'csat', 'csas', 'csaf', 'csae', 'st', 'ss', 'sf', 'bt', 'bs', 'blkvb', 'bf', 'blke',
                 'dt', 'ds', 'df', 'de', 'sett', 'sets', 'setf', 'sete', 'rt', 'rs', 'rf']   # 세트 스냅샷에 담는 원시 누적 필드
FEED_N = 600          # 화면 표시용 문자중계 최근 몇 건 — 현재 세트 전체를 보존한다
                      # (v2.12.1: 2026-27 실측 한 세트 최대 476행(86경기 2세트). 200 이면 초반 작전타임·테크니컬 타임아웃
                      #  랠리가 GitHub live_patch 에서 잘려 파일 열기/동기화 지연 때 타임아웃 집계가 틀어졌다)
FEED_SIZE = 2000      # 문자중계 조회 크기. 400 이면 긴 경기에서 꼬리(최근 랠리)가 잘려 한 세트 가까이 밀렸다
                      # (2026-12-10 실측: 3세트 328건 · 5세트 215~320건, size=40 이면 경기 초반 40건만 온다)
LIVE_KEEP_DAYS = 2    # live_games 를 며칠치까지 남길지
LU_KEYS = ['hp1', 'hp2', 'hp3', 'hp4', 'hp5', 'hp6', 'hp7', 'hp8',
           'ap1', 'ap2', 'ap3', 'ap4', 'ap5', 'ap6', 'ap7', 'ap8']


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


def sort_feed(feed):
    """문자중계를 랠리(rpage)·행(rindex) 순으로 고정하고 중복 행을 제거한다."""
    def n(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0
    seen, out = set(), []
    for f in feed or []:
        if not isinstance(f, dict):
            continue
        k = (n(f.get('rpage')), n(f.get('rindex')), f.get('raction') or '',
             f.get('rpcode') or '', f.get('raresult') or '', str(f.get('rgrade')))
        if k in seen:
            continue
        seen.add(k)
        out.append(f)
    out.sort(key=lambda f: (n(f.get('rpage')), n(f.get('rindex'))))
    return out


def sub_pairs(feed):
    """문자중계의 교체(CO=OUT, CI=IN)를 쌍으로 묶는다. 순서는 문자중계 순서 그대로."""
    pairs, pend = [], None
    for f in feed:
        a = f.get('raction')
        if a == 'CO':
            pend = f
        elif a == 'CI':
            pairs.append({
                't': str(f.get('rtcode') or (pend or {}).get('rtcode') or ''),
                'out': {'n': (pend or {}).get('rpname') or '', 'p': (pend or {}).get('rpcode') or '',
                        'no': (pend or {}).get('rbnum')},
                'in': {'n': f.get('rpname') or '', 'p': f.get('rpcode') or '', 'no': f.get('rbnum')},
            })
            pend = None
    return pairs


def initial_by_pairs(lineup, pairs):
    """현재 라인업에서 교체(CO/CI)를 역순으로 되돌려 초기 라인업을 만든다(경기 중 관측용)."""
    lu = dict(lineup or {})
    for pr in reversed(pairs or []):
        inn, out = pr['in']['n'], pr['out']['n']
        if not inn:
            continue
        for k in LU_KEYS:
            if lu.get(k) == inn:
                lu[k] = out
                break
    return lu


ZONE_ORDER = [('S', 1), ('MB', 3), ('MB', 6), ('OP', 2), ('OH', 4), ('OH', 5)]


def lineup_from_sets(players, code, pref):
    """KOVO 공식 경기기록의 세트별 출전값으로 1세트 선발(6명+리베로)을 세운다.

    ynS1 == '-1' 이 그 세트 선발이다(실측: 2026-27 전 경기에서 항상 6명+리베로 1~2명).
    로테이션 존(1~6번 위치)은 KOVO 가 공시하지 않으므로 포지션 기준으로만 배열한다.
    """
    rows = [p for p in (players or [])
            if str(p.get('tcode')) == str(code) and str(p.get('ynS1')) == '-1']
    if not rows:
        return None
    core = [p for p in rows if str(p.get('position')) != 'L']
    libs = [p for p in rows if str(p.get('position')) == 'L']
    out, used = {}, set()
    for pos, zone in ZONE_ORDER:
        for i, p in enumerate(core):
            if i in used:
                continue
            if str(p.get('position')) == pos:
                out['%sp%d' % (pref, zone)] = p.get('pname')
                used.add(i)
                break
    rest = [p for i, p in enumerate(core) if i not in used]
    for zone in (1, 2, 3, 4, 5, 6):
        key = '%sp%d' % (pref, zone)
        if key not in out and rest:
            out[key] = rest.pop(0).get('pname')
    out['%sp7' % pref] = libs[0].get('pname') if len(libs) > 0 else ''
    out['%sp8' % pref] = libs[1].get('pname') if len(libs) > 1 else ''
    return out


def initial_from_detail(payload, hcode, acode):
    lu = {}
    h = lineup_from_sets(payload.get('player'), hcode, 'h')
    a = lineup_from_sets(payload.get('player'), acode, 'a')
    if not h and not a:
        return None
    lu.update(h or {})
    lu.update(a or {})
    return lu


def subs_from_detail(payload):
    """세트별 교체 투입 선수. ynS<세트> 가 양수면 그 세트에 교체로 들어온 선수다."""
    out = []
    for p in (payload.get('player') or []):
        for s in range(1, 6):
            try:
                v = int(float(p.get('ynS%d' % s) or 0))
            except (TypeError, ValueError):
                v = 0
            if v > 0:
                out.append({'s': s, 't': str(p.get('tcode') or ''), 'p': p.get('pcode') or '',
                            'n': p.get('pname') or '', 'no': p.get('bnum'),
                            'pos': p.get('position') or ''})
    out.sort(key=lambda r: (r['s'], r['t'], r['n']))
    return out


def fetch_live_game(season, g, now_ms):
    """진행 중·오늘 경기의 실시간 라인업·문자중계. game 이 없으면 None(경기 전)."""
    # round 는 그 경기의 라운드여야 한다. 0 으로 보내면 KOVO 가 lineup·feed 를 비워서 준다
    # (2026-12-02 실측: round=0 → lineup null·feed 0, round=2 → 선발 6명+리베로·문자중계 40건).
    # size 는 40 이 아니라 FEED_SIZE 로 받는다: 40 이면 경기 초반 40건만 오고 교체가 잘린다.
    payload = api('/stat/real-time', {
        'season': season, 'round': g.get('r') or 0, 'gnum': g['n'], 'gcode': '001',
        'hcode': g['h'], 'acode': g['a'], 'page': 0, 'size': FEED_SIZE,
    })
    if not payload or not payload.get('game'):
        return None
    gm = payload['game']
    hp, ap, seting, sets, state, cur = live_state(gm)
    feed = sort_feed(payload.get('feed') or [])
    return {
        'hp': hp, 'ap': ap, 'setIng': seting, 'sets': sets, 'cur': cur,
        'state': state, 'at': now_ms,
        'homeCode': gm.get('homeCode'), 'awayCode': gm.get('awayCode'),
        'lineup': payload.get('lineup') or None,
        'feed': feed[-FEED_N:],
        'subs_ev': sub_pairs(feed),
        'subbedAt': {},
        'players': [norm_player(p) for p in (payload.get('player') or [])],
        'team': list(payload.get('team') or []),
    }


def rebuild_live_games(lp, season, games_by_gender, now, details=None):
    """오늘·진행 중 경기의 실시간 라인업·문자중계를 받고, 최근 종료 경기는 라인업·초기 라인업·교체를 남긴다.

    종료 경기까지 남기는 이유: 경기 상세 모달의 2D 배구장(gmCourtHtml)이 L.lineup 으로 그려지기 때문이다.
    - initial_lineup: 경기 중 처음 관측한(정확히는 교체를 역산한) 라인업을 보존한다. 경기가 끝나면
      공식 경기기록의 세트별 출전값(ynS1 == '-1')으로 다시 세워 정확도를 확정한다.
    - subs: 공식 경기기록의 세트별 교체 투입 선수.  subs_ev: 문자중계가 남긴 교체(OUT→IN) 쌍.
    """
    store = lp.setdefault('live_games', {})
    old = dict(store)
    details = details or {}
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
            if not L:
                continue
            k = '%s|%s' % (season, e['n'])
            prev = old.get(k) or {}
            # v2.12.1: 진행 중 경기에서 lineup 이 일시적으로 비어 와도(세트 전환 등) 점수·상태·문자중계는 갱신한다.
            # 직전 라인업이 있으면 그것을 유지하고, 경기 전(sched)에 라인업이 없을 때만 기존처럼 건너뛴다.
            if not L.get('lineup'):
                if prev.get('lineup'):
                    L['lineup'] = prev.get('lineup')
                elif L.get('state') != 'live':
                    continue
            det = details.get(e['n'])
            # 초기(선발) 라인업: 이미 잡아 둔 값은 덮어쓰지 않는다.
            init = prev.get('initial_lineup')
            src = prev.get('lu_src')
            if L.get('state') == 'done' and det:
                got = initial_from_detail(det, e['h'], e['a'])
                if got:
                    init, src = got, 'sets'      # 공식 세트별 출전값으로 확정
            if not init and L.get('lineup'):
                if L.get('setIng', 0) <= 1:
                    init, src = dict(L['lineup']), 'obs'
                else:
                    init, src = initial_by_pairs(L.get('lineup'), L.get('subs_ev')), 'obs_rev'
            if mode == 'lite':
                # 종료 경기는 코트·교체 목록에 필요한 최소 항목만 싣는다(선수 기록·문자중계는 상세 쪽에 있다)
                entries = {kk: L[kk] for kk in ('hp', 'ap', 'setIng', 'sets', 'cur', 'state', 'at',
                                                'homeCode', 'awayCode', 'lineup') if kk in L}
            else:
                entries = dict(L)          # 경기 중은 선수 기록·팀 기록·문자중계까지 그대로 둔다
            entries['subs_ev'] = L.get('subs_ev') or []
            entries['subs'] = subs_from_detail(det) if det else (prev.get('subs') or [])
            if init:
                entries['initial_lineup'] = init
                entries['lu_src'] = src or 'obs'
            out[k] = entries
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


# --------------------------------------------------- 시즌 선수 기록 (pr)
# 앱 PR 배열 순서 — index.html 의 var PR 과 반드시 같아야 한다.
PR_KEYS = ['pcode', 'pname', 'tcode', 'tsname', 'bnum', 'g', 's', 'point',
           'att', 'ats', 'atf', 'ate', 'atsp',
           'st', 'ss', 'sf', 'bt', 'bs', 'dt', 'ds', 'df',
           'sett', 'sets', 'setf', 'rt', 'rs', 'rf', 'err',
           'oat', 'oas', 'oaf', 'oae', 'tat', 'tas', 'taf', 'tae',
           'mat', 'mas', 'maf', 'mae', 'bat', 'bas', 'baf', 'bae',
           'sat', 'sas', 'saf', 'sae', 'csat', 'csas', 'csaf', 'csae',
           'bsp', 'ssp', 'dsp', 'setsp', 'rsp', 'sasp']


def _n(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _f(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return 0.0


def pr_row(x):
    """KOVO /stat/player-records 한 줄 → 앱 PR 배열(58칸)."""
    out = []
    for k in PR_KEYS:
        if k == 'g':
            out.append(_n(x.get('g_count')))
        elif k == 's':
            out.append(_n(x.get('s_count')))
        elif k in ('atsp', 'bsp', 'ssp', 'dsp', 'setsp', 'rsp', 'sasp'):
            out.append(_f(x.get(k)))
        elif k in ('pcode', 'pname', 'tcode', 'tsname'):
            out.append(str(x.get(k) or ''))
        else:
            out.append(_n(x.get(k)))
    return out


# KOVO /stat/player-records 는 감독·코치·트레이너를 '선수' 행으로 함께 내려준다.
# 실측(2026-12-06): 023 남 39행·여 36행, 001~023 23시즌 합계 1,280행. 전부 등번호 100 이상이고
# 개인 지표(공격·서브·블로킹·디그·세트·리시브·범실)가 0 이며, 경기·세트 수만 팀 엔트리로 잡힌다.
# 등록 선수 288명의 등번호는 1~99 이고, 전 시즌 박스스코어 126,016행에서도 등번호 100 이상에
# 개인 지표가 하나라도 있는 행은 0건이다 — 두 조건을 함께 볼 때만 지워 실제 선수를 자르지 않는다.
STAFF_BNUM = 100
PR_STAT_KEYS = ['point', 'att', 'ats', 'atf', 'ate', 'st', 'ss', 'sf', 'bt', 'bs',
                'dt', 'ds', 'df', 'sett', 'sets', 'setf', 'rt', 'rs', 'rf', 'err',
                'oat', 'oas', 'oaf', 'oae', 'tat', 'tas', 'taf', 'tae',
                'mat', 'mas', 'maf', 'mae', 'bat', 'bas', 'baf', 'bae',
                'sat', 'sas', 'saf', 'sae', 'csat', 'csas', 'csaf', 'csae']


def is_staff_row(x):
    """코칭스태프 행인가 — 등번호 100 이상이면서 개인 지표가 전부 0(경기·세트는 제외)."""
    if _n(x.get('bnum')) < STAFF_BNUM:
        return False
    return all(_n(x.get(k)) == 0 for k in PR_STAT_KEYS)


def rebuild_pr(lp, season):
    """시즌 누적 선수 기록을 live_patch.pr 에 싣는다 — 앱 선수 프로필·랭킹이 매번 최신이 된다."""
    # 코칭스태프 행은 앱의 선수 목록·랭킹·라인업에 '선수'로 새지 않도록 여기서 뺀다.
    store = lp.setdefault('pr', {})
    entry = dict(store.get(season) or {})
    got, changed = {}, False
    for gender, key in (('1', 'M'), ('2', 'W')):
        payload = api('/stat/player-records', {
            'seasonCode': season, 'leagueCode': '201', 'gender': gender, 'page': 0, 'size': 400,
        })
        rows = (payload or {}).get('content') if isinstance(payload, dict) else None
        if not rows:
            got[key] = entry.get(key)
            continue
        kept = [x for x in rows if not is_staff_row(x)]
        rm = len(rows) - len(kept)
        if rm:
            print('[auto_sync] pr %s %s 코칭스태프 행 제외 %d건 (전체 %d → %d)'
                  % (season, key, rm, len(rows), len(kept)))
        arr = [pr_row(x) for x in kept]
        got[key] = arr
        if entry.get(key) != arr:
            entry[key] = arr
            changed = True
    if changed:
        store[season] = entry
    return len(entry.get('M') or []), len(entry.get('W') or []), changed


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


def collect_details(season, games_by_gender, now):
    """최근 종료 경기 상세를 한 번만 조회해 둔다(live_games·recent_details 가 함께 쓴다)."""
    today = now.strftime('%Y-%m-%d')
    got = {}
    tries = 0
    for key, games in games_by_gender.items():
        if games is None:
            continue
        fin = [e for e in games if e['lc'] == '201' and is_finished(e) and e['d'] <= today]
        fin.sort(key=lambda e: (e['d'], e['t'], e['n']), reverse=True)
        for e in fin[:DETAIL_N]:
            tries += 1
            payload = fetch_detail(season, e)
            if payload:
                got[e['n']] = payload
    return got, tries


def rebuild_recent_details(lp, season, games_by_gender, now, details=None):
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
            payload = (details or {}).get(e['n']) or fetch_detail(season, e)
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


# --------------------------------------------------- 세트별 실측 스냅샷 (set_snaps)
def snap_player(p):
    """세트 스냅샷용 선수 1명 — recent_details.player(normRecFromJson)와 같은 키의 원시 누적 수치만."""
    o = {'pcode': str(p.get('pcode') or ''), 'tcode': str(p.get('tcode') or ''),
         'pname': str(p.get('pname') or ''), 'pos': str(p.get('pos') or p.get('position') or '')}
    sets = p.get('sets')
    if isinstance(sets, list):
        for i, v in enumerate(sets[:5]):
            o['ynS%d' % (i + 1)] = v
    for k in SET_SNAP_KEYS:
        v = p.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            o[k] = v
    return o


def rebuild_set_snaps(lp, season, games_by_gender, now):
    """진행 중·방금 끝난 경기의 세트별 누적 스냅샷(live_patch.set_snaps).

    KOVO 는 세트별 선수 기록을 공시하지 않는다 — 그래서 실시간 응답(player)이 세트 종료를 지나간 직후의
    누적 기록을 그대로 저장하고, 앱이 Δ = snap[N] − snap[N−1] 로 세트별 실측 기록을 계산한다.
      · exact=True  : 세트 사이(cur=-1) 또는 경기 종료 직후 관측 — 다음 세트 점수가 섞이지 않은 정확한 경계
      · exact=False : 다음 세트가 이미 시작된 뒤 관측 — 다음 세트 앞부분이 섞일 수 있음(앱이 음수 Δ 를 정합성 경고로 표시)
      · 이미 저장한 세트는 덮어쓰지 않는다(그 시점의 누적 기록은 다시 오지 않는다).
    """
    store = lp.get('set_snaps')
    if not isinstance(store, dict):
        store = {}
    old = json.loads(json.dumps(store))
    now_iso = now.isoformat(timespec='seconds')
    lgs = lp.get('live_games') or {}
    rds = lp.get('recent_details') or {}

    def final_detail(key):
        """종료 경기의 공식 최종 기록(recent_details[key].payload) → (선수 누적 기록, 총 세트 수).

        종료 경기 lite 항목(live_games)에는 선수 기록이 없다 — 최종 누적 기록은 경기 상세 쪽에만 있다.
        """
        p = (rds.get(key) or {}).get('payload') or {}
        g = p.get('game') or {}
        comp = 0
        for i in range(1, 6):
            if int(g.get('hs%dpoint' % i) or 0) or int(g.get('as%dpoint' % i) or 0):
                comp = i
        return p.get('player') or [], min(5, comp)

    by_n = {}
    for games in games_by_gender.values():
        for e in (games or []):
            by_n[str(e.get('n'))] = e
    for k, v in lgs.items():
        if not isinstance(v, dict):
            continue
        st = v.get('state')
        if st not in ('live', 'done'):
            continue
        parts = str(k).split('|')
        sc, gnum = parts[0], parts[-1]
        e = by_n.get(str(gnum)) or {}
        lc = str(e.get('lc') or '201')
        key = '%s|%s|%s' % (sc, lc, gnum)
        sets = v.get('sets') or []
        players = v.get('players') or []
        if not players:
            # 종료 경기 lite 항목에는 선수 기록이 없다 — 앞선 세트 스냅샷이 이미 있는 경기의 빠진 최종 세트만
            # recent_details 의 공식 경기 최종 누적 기록으로 채운다(이전 세트가 없으면 Δ 계산이 불가능하므로 만들지 않는다)
            if st != 'done' or not store.get(key):
                continue
            players, dcomp = final_detail(key)
            if not players:
                continue
            if not sets:
                sets = [None] * dcomp
        try:
            cur = int(v.get('cur'))
        except (TypeError, ValueError):
            cur = -1
        if st == 'live':
            comp = cur if cur >= 0 else len(sets)
        else:
            comp = len(sets)
        comp = max(0, min(5, comp))
        if comp <= 0:
            continue
        gs = store.setdefault(key, {})
        if str(comp) in gs:
            continue
        exact = (st == 'done') or (cur == -1)
        gs[str(comp)] = {
            'captured_at': now_iso,
            'exact': bool(exact),
            'sets_done': comp,
            'lineup': v.get('lineup') or None,
            'players': [snap_player(p) for p in players],
        }
    # 경기 종료 후 live 항목이 사라졌거나 선수 기록 없이 남은 경우 — 스냅샷이 이미 있는 경기의
    # 빠진 최종 세트를 recent_details 공식 최종 누적 기록으로 보충한다(정확한 경기 종료 경계 → exact=True).
    for key in list(store.keys()):
        gs = store.get(key) or {}
        if not gs:
            continue
        players, comp = final_detail(key)
        if not players or comp <= 0 or str(comp) in gs:
            continue
        parts = str(key).split('|')
        prev = gs.get(str(max(int(s) for s in gs))) or {}
        lv = (lgs.get('%s|%s' % (parts[0], parts[-1])) or {}).get('lineup') or prev.get('lineup') or None
        gs[str(comp)] = {
            'captured_at': now_iso,
            'exact': True,
            'sets_done': comp,
            'lineup': lv,
            'players': [snap_player(p) for p in players],
        }
    # 오래된 경기 정리 — 최근 종료 경기 상세(recent_details)와 진행 중 경기(live_games)의 키만 남긴다
    keep = set((lp.get('recent_details') or {}).keys())
    for k, v in lgs.items():
        if not isinstance(v, dict):
            continue
        if v.get('players'):
            gnum = str(k).split('|')[-1]
            e = by_n.get(gnum) or {}
            keep.add('%s|%s|%s' % (str(k).split('|')[0], str(e.get('lc') or '201'), gnum))
    for k in list(store.keys()):
        if k not in keep:
            del store[k]
    changed = store != old
    lp['set_snaps'] = store
    return sum(len(v) for v in store.values()), changed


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
    details, det_tried = collect_details(season, games, now)
    pr_m, pr_w, pr_changed = rebuild_pr(lp, season)
    lg_hit, lg_tried, lg_changed = rebuild_live_games(lp, season, games, now, details)
    rd_hit, rd_tried, rd_changed = rebuild_recent_details(lp, season, games, now, details)
    ss_cnt, ss_changed = rebuild_set_snaps(lp, season, games, now)
    lp['gen'] = now_iso
    lp['checked_at'] = now_iso

    counts = {k: (len(v) if v is not None else None) for k, v in games.items()}
    print('[auto_sync] season', season, 'games M/W', counts)
    print('[auto_sync] live changed:', live_changed or 'none', '| sch changed:', sch_changed)
    print('[auto_sync] std M/W:', len(std_got.get('M') or []), len(std_got.get('W') or []), '| changed:', std_changed)
    print('[auto_sync] pr M/W:', pr_m, pr_w, '| changed:', pr_changed)
    print('[auto_sync] live_games', lg_hit, '/', lg_tried, '| changed:', lg_changed,
          '| details', len(details), '/', det_tried)
    print('[auto_sync] recent_details', rd_hit, '/', rd_tried, '| changed:', rd_changed)
    print('[auto_sync] set_snaps', ss_cnt, 'sets | changed:', ss_changed)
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
