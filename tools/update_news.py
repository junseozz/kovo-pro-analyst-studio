#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""배구 뉴스 자동 갱신기 — data/news.json 을 최신 기사로 갱신한다.
소스: 구글 뉴스 RSS(배구·프로배구·V-리그·남자배구·여자배구·KOVO·대표팀·KOVO컵), 연합뉴스 스포츠,
      KOVO 공식 뉴스/보도자료/공지 API.
- 추정/합성 기사 0건. 실제 RSS/API 응답만 저장한다.
- 실행: python3 tools/update_news.py
"""
from email.utils import parsedate_to_datetime
import datetime as _dt
def _fmt_pub(pub):
    if not pub: return ''
    try:
        dt = parsedate_to_datetime(pub)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_dt.timezone.utc)
        kst = dt.astimezone(_dt.timezone(_dt.timedelta(hours=9)))
        return kst.strftime('%Y-%m-%d %H:%M')
    except Exception:
        return pub

import json, os, re, html, datetime, hashlib, sys
from urllib.parse import quote
from xml.etree import ElementTree as ET
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
NEWS = os.path.join(DATA, "news.json")
MAN = os.path.join(DATA, "manifest.json")
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
     "Accept-Language": "ko-KR,ko;q=0.9"}
KOVO = "https://user-api.kovo.co.kr"

FEEDS = [
    ("배구", "https://news.google.com/rss/search?q=" + quote("배구") + "&hl=ko&gl=KR&ceid=KR:ko"),
    ("프로배구", "https://news.google.com/rss/search?q=" + quote("프로배구") + "&hl=ko&gl=KR&ceid=KR:ko"),
    ("V-리그", "https://news.google.com/rss/search?q=" + quote("V-리그 배구") + "&hl=ko&gl=KR&ceid=KR:ko"),
    ("남자배구", "https://news.google.com/rss/search?q=" + quote("남자배구") + "&hl=ko&gl=KR&ceid=KR:ko"),
    ("여자배구", "https://news.google.com/rss/search?q=" + quote("여자배구") + "&hl=ko&gl=KR&ceid=KR:ko"),
    ("KOVO", "https://news.google.com/rss/search?q=" + quote("KOVO 배구") + "&hl=ko&gl=KR&ceid=KR:ko"),
    ("배구대표팀", "https://news.google.com/rss/search?q=" + quote("배구 대표팀") + "&hl=ko&gl=KR&ceid=KR:ko"),
    ("KOVO컵", "https://news.google.com/rss/search?q=" + quote("KOVO컵 배구") + "&hl=ko&gl=KR&ceid=KR:ko"),
    # v2.9.10 — 선수 이동 전용 질의(영입·이적·재계약·방출). 일반 '배구' 질의에 묻히는 이동 소식을 같이 받는다.
    ("배구이적", "https://news.google.com/rss/search?q=" + quote("배구 이적 영입") + "&hl=ko&gl=KR&ceid=KR:ko"),
    ("V리그계약", "https://news.google.com/rss/search?q=" + quote("V리그 재계약 방출") + "&hl=ko&gl=KR&ceid=KR:ko"),
    ("연합뉴스", "https://www.yna.co.kr/rss/sports.xml"),
]
VOLLEY = re.compile(r"배구|V-리그|V리그|KOVO|코보|흥국생명|대한항공|현대캐피탈|우리카드|KB손해|한국전력|OK저축|삼성화재|GS칼텍스|도로공사|현대건설|IBK|정관장|페퍼|SOOP")

# ---------------------------------------------------------------- 자동속보 (확정성 높은 이동 기사 → 알림판)
# live_patch.notices 스키마: {d: 날짜, t: 제목, x: 설명, u: 기사 링크} — 앱이 '선수 이동' 배지로 그린다.
# 추측 기사(관심·유력·검토·전망·후보)는 버리고, 이동 사실이 제목에 드러난 기사만 올린다.
MOVE_KW = ('영입', '입단', '이적', '트레이드', '방출', '웨이버', '임의해지', '퇴단', '결별',
           '재계약', '다년계약', '잔류', 'FA 계약', '계약', '아시아쿼터', '대체 외국인', '은퇴')
SPECULATIVE = ('관심', '유력', '검토', '전망', '후보', '가능성', '물망', '노린', '타진', '논의', '협상',
               '의혹', '만약', '어떻게', '분석', '예상', '쟁탈', '경쟁', '논란', '비난', '아쉬', '고민',
               '주목', '할까', '될까', '?', '미정', '은퇴식', '후폭풍', '심경', '소감', '인터뷰', '고백', '“', '"')
OTHER_SPORT = ('축구', '농구', '배드민턴', '골프', '핸드볼', '스노보드', 'KBO', '야구')
RESULTY = re.compile(r'(연승|연패|승리|패배|제압|격파|꺾었|이겼|세트|리그\s?\d위|\d\s*[-:]\s*\d)')


def _move_at_tail(title):
    """이동 낱말이 제목 뒤쪽(사실 전달 위치)에 있어야 한다.
    '…영입 후 2연승' 처럼 경기 기사에 스친 이동 단어를 걸러내기 위한 것."""
    tail = len(title) * 0.45
    for k in MOVE_KW:
        p = title.rfind(k)
        if p >= 0 and p + len(k) >= tail:
            return True
    return False


def clean(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def fetch_ext():
    out, sources, blocked = [], [], []
    seen = set()
    for name, url in FEEDS:
        try:
            r = requests.get(url, headers=H, timeout=25)
            root = ET.fromstring(r.content)
            n = 0
            for it in root.iter("item"):
                t = clean(it.findtext("title"))
                if not t:
                    continue
                desc = clean(it.findtext("description"))[:300]
                if name == "연합뉴스" and not VOLLEY.search(t + " " + desc):
                    continue
                key = re.sub(r"\W", "", t)[:50]
                if key in seen:
                    continue
                seen.add(key)
                src = it.find("{*}source")
                pub = _fmt_pub((it.findtext("pubDate") or "").strip())
                out.append({"t": t, "u": (it.findtext("link") or "").strip(), "d": pub,
                            "s": clean(src.text if src is not None else "") or ("연합뉴스" if name == "연합뉴스" else name),
                            "f": name, "x": desc})
                n += 1
            sources.append({"name": name, "status": r.status_code, "items": n})
        except Exception as e:
            blocked.append({"name": name, "error": type(e).__name__ + ":" + str(e)[:100]})
    return out, sources, blocked


def fetch_kovo():
    S = requests.Session(); S.headers.update({"Accept-Language": "ko-KR", "Origin": "https://kovo.co.kr",
                                             "Referer": "https://kovo.co.kr/", "User-Agent": H["User-Agent"]})
    news = {"kovo": [], "press": [], "notice": []}
    for kind, path in (("kovo", "/contents/news/kovo/news"), ("press", "/contents/news/kovo/press"), ("notice", "/contents/news/notice")):
        for pg in range(3):
            try:
                j = S.get(KOVO + path, params={"page": pg, "size": 30, "sort": "id,desc"}, timeout=25).json()
                arr = (j.get("payload") or {}).get("content") or []
            except Exception:
                arr = []
            for it in arr:
                title = ""
                for t in (it.get("titles") or []):
                    if t.get("languageCode") == "ko":
                        title = t.get("title") or ""; break
                body = ""
                for b in (it.get("bodies") or []):
                    if b.get("languageCode") == "ko":
                        body = b.get("body") or ""; break
                news[kind].append({"i": it.get("id"), "d": (it.get("createdAt") or "")[:10], "t": title or clean(body)[:70],
                                   "x": clean(body)[:1500], "img": [t.get("url") for t in (it.get("thumbnails") or []) if t.get("url")][:1], "ty": kind})
    for k in news:
        news[k].sort(key=lambda x: (x.get("d") or ""), reverse=True)
    return news


def _norm_key(s):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", str(s or "").replace("[자동속보]", ""))[:40]


def build_speed_notices(items, days=3, budget=4):
    """확정성 높은 이동 보도만 notices 형식({d,t,x,u})으로 만든다. 추측 기사는 버린다."""
    now = datetime.datetime.now(_dt.timezone(_dt.timedelta(hours=9)))
    out = []
    for it in items:
        t = clean(it.get("t"))
        if len(t) < 10:
            continue
        d = str(it.get("d") or "")[:10]
        try:
            dt = datetime.datetime.strptime(d, "%Y-%m-%d")
        except Exception:
            continue
        if (now.date() - dt.date()).days > days:
            continue
        if any(k in t for k in SPECULATIVE):
            continue
        if not VOLLEY.search(t):
            continue
        if any(k in t for k in OTHER_SPORT) and "배구" not in t:
            continue
        if RESULTY.search(t):
            continue
        if not any(k in t for k in MOVE_KW) or not _move_at_tail(t):
            continue
        src = clean(it.get("s")) or "언론"
        out.append({
            "d": d,
            "t": "[자동속보] " + t,
            "x": f"{src} · {d} 보도 제목 자동 감지 — 세부 조건은 기사에서 확인",
            "u": str(it.get("u") or ""),
        })
        if len(out) >= budget:
            break
    return out


def apply_speed_notices(cur, now_iso):
    """live_patch.notices 최상단에 자동속보를 중복 없이 넣는다. (player_patches·ai_facts 는 건드리지 않는다)"""
    LP = os.path.join(DATA, "live_patch.json")
    if not os.path.exists(LP):
        return 0
    try:
        lp = json.load(open(LP, encoding="utf-8"))
    except Exception as e:
        print("live_patch read err:", e)
        return 0
    notices = [n for n in (lp.get("notices") or []) if isinstance(n, dict)]
    seen = {_norm_key(n.get("t")) for n in notices}
    added = []
    pool = list(cur.get("ext") or [])
    # KOVO 공식 뉴스·보도자료·공지는 사실 확인도가 가장 높다 — 이동 제목은 이것도 본다(링크 없음)
    for kind, label in (("press", "KOVO 보도자료"), ("kovo", "KOVO 뉴스"), ("notice", "KOVO 공지")):
        for it in (cur.get("news") or {}).get(kind) or []:
            pool.append({"t": it.get("t"), "d": it.get("d"), "s": label, "u": ""})
    for it in build_speed_notices(pool):
        k = _norm_key(it["t"])
        if k in seen:
            continue
        seen.add(k)
        added.append(it)
    if added:
        lp["notices"] = (added + notices)[:12]
    lp["checked_at"] = now_iso
    body = json.dumps(lp, ensure_ascii=False, separators=(",", ":"))
    open(LP, "w", encoding="utf-8").write(body)
    open(os.path.join(DATA, "live_patch.js"), "w", encoding="utf-8").write(
        "window.KOVO_RECEIVE&&window.KOVO_RECEIVE(%s);" % body)
    for it in added:
        print("자동속보:", it["d"], it["t"][:60])
    return len(added)


def main():
    cur = json.load(open(NEWS, encoding="utf-8")) if os.path.exists(NEWS) else {"news": {"kovo": [], "press": [], "notice": []}, "ext": []}
    ext, sources, blocked = fetch_ext()
    # 기존 항목 + 신규 → URL/제목 중복 제거, 최신순 600건
    merged, seen = [], set()
    for it in ext + (cur.get("ext") or []):
        key = (it.get("u") or "") or re.sub(r"\W", "", it.get("t", ""))[:50]
        if key in seen:
            continue
        seen.add(key)
        merged.append(it)

    def ts(x):
        s = (x.get("d") or "").strip()
        for fmt, ln in (("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10), ("%a, %d %b %Y %H:%M:%S", 25)):
            try:
                return datetime.datetime.strptime(s[:ln].strip(), fmt).timestamp()
            except Exception:
                pass
        return 0
    merged.sort(key=ts, reverse=True)
    cur["ext"] = merged[:600]
    kn = fetch_kovo()
    for k in kn:
        if kn[k]:
            cur.setdefault("news", {})[k] = kn[k]
    body = json.dumps(cur, ensure_ascii=False, separators=(",", ":"))
    open(NEWS, "w", encoding="utf-8").write(body)
    open(os.path.join(DATA, "news.js"), "w", encoding="utf-8").write("window.KOVO_RECEIVE&&window.KOVO_RECEIVE(%s);" % body)
    # CI(GitHub Actions)는 UTC로 돌아 매니페스트 시각이 +00:00 으로 섞였다 — 항상 KST로 쓴다.
    now = datetime.datetime.now(_dt.timezone(_dt.timedelta(hours=9))).isoformat(timespec="seconds")
    # 한도 소진으로 AI가 못 돌아도 이동 소식이 알림판에 올라가도록 — 확정성 높은 보도만
    apply_speed_notices(cur, now)
    h = hashlib.sha256(body.encode()).hexdigest()
    man = json.load(open(MAN, encoding="utf-8"))
    for c in man["chunks"]:
        if c["id"] == "news":
            c["bytes"] = len(body.encode()); c["sha256"] = h; c["updated_at"] = now
    man["updated_at"] = now; man["checked_at"] = now
    json.dump(man, open(MAN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open(os.path.join(DATA, "manifest.js"), "w", encoding="utf-8").write(
        "window.KOVO_RECEIVE&&window.KOVO_RECEIVE(%s);" % json.dumps(man, ensure_ascii=False, separators=(",", ":")))
    print("ext", len(cur["ext"]), "kovo", {k: len(v) for k, v in cur["news"].items()}, "sources", sources, "blocked", blocked)
    print("최신", cur["ext"][0]["d"] if cur["ext"] else "-", (cur["ext"][0]["t"][:70] if cur["ext"] else ""))


if __name__ == "__main__":
    main()
