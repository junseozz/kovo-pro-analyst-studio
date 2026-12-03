#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""배구 앱 종료 경기 심화 분석 검증 — 정적 검사 + 실제 렌더 확인.

사용: python3 tools/verify_postmatch.py [/workspace/KOVO_PRO_ANALYST_STUDIO.html]

검사 항목
 1) postMatchHtml 이 1회 정의되고 종료 경기에서만 호출된다(진행·예정은 기존 예측 유지)
 2) 세트별 기대 승률(모델값)은 종료 경기에서 숨긴다
 3) 실제 렌더: 12/02 현대캐피탈-OK저축은행, 도로공사-정관장 → 심화 분석 출력·예측 문구 없음
 4) 실제 렌더: 12/04 예정 경기 → 기대승률·전술 프리뷰 유지·심화 분석 없음
 5) 전체 종료 경기(정규리그 23시즌) 심화 분석 예외·빈 값(undefined/NaN/null) 0건
 6) 412×915 다크모드에서 콘솔 오류 0건·가로 넘침 0
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HTML = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '/workspace/KOVO_PRO_ANALYST_STUDIO.html')
SHOT = os.path.join(HERE, '..', 'verify', 'postmatch')
os.makedirs(SHOT, exist_ok=True)

src = open(HTML, encoding='utf-8').read()
ok, bad = [], []


def check(cond, msg):
    (ok if cond else bad).append(msg)


# ---------- 1) 정적 검사 ----------
check('function postMatchHtml(' in src and src.count('function postMatchHtml(') == 1, 'postMatchHtml 정의 1회')
check('function pmCardLine(' in src and src.count('function pmCardLine(') == 1, 'pmCardLine 정의 1회')
check("if (!g || phaseOf(g) !== 'done') return '';" in src, '심화 분석은 종료 경기에서만 실행')
check("if (ph === 'done') h.push(postMatchHtml(g, season));" in src, '경기 모달이 종료 경기에서 심화 분석 호출')
check("if (ph !== 'done') h.push(matchPreviewHtml(g, prob, season));" in src, '전술 프리뷰는 진행·예정 경기에서만')
check("if (isN(pH) && ph !== 'done') {" in src, '세트별 기대 승률(모델값)은 종료 경기에서 숨김')
check("(done && !opt.plain ? (function () { var l = pmCardLine(g, opt.season || S.season);" in src, '경기 목록 카드 종료 경기 요약')
check(src.count('plain: true') == 3, '퓨처스·국제·KOVO컵 경기 행은 기존 목록 그대로(심화 요약 줄 없음)')
check(src.count("pmCardLine(") >= 4, '목록 카드·오늘 경기 요약 연결')
check("pmBoxState(season, g)" in src, '박스스코어 로딩/미공시 구분')
check('.pm-head{' in src and '.pm-ul{' in src, '심화 분석 CSS')

# ---------- 2) 실제 렌더 ----------
try:
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from PyQt6.QtCore import QUrl, QTimer, QEventLoop
except Exception as e:  # pragma: no cover
    # 시스템 라이브러리가 없으면 작업 폴더의 Qt 라이브러리로 다시 실행한다.
    libdir = '/workspace/work_tmp/v218/libs/usr/lib/x86_64-linux-gnu'
    if 'libxkbcommon' in str(e) and os.path.isdir(libdir) and not os.environ.get('_PM_REEXEC'):
        env = dict(os.environ, LD_LIBRARY_PATH=libdir + ':' + os.environ.get('LD_LIBRARY_PATH', ''), _PM_REEXEC='1')
        os.execve(sys.executable, [sys.executable] + sys.argv, env)
    print('QtWebEngine 없음:', e)
    bad.append('QtWebEngine 미설치 — 실제 렌더 검사 불가')
    QApplication = None

if QApplication:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    os.environ.setdefault('QT_OPENGL', 'software')
    os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--no-sandbox --disable-gpu --single-process')
    app = QApplication(sys.argv[:1])
    v = QWebEngineView(); v.resize(412, 915)
    logs = []

    class Page(QWebEnginePage):
        def javaScriptConsoleMessage(self, level, msg, line, source):
            logs.append((str(level), msg, line))

    v.setPage(Page(v))
    loop = QEventLoop(); v.loadFinished.connect(lambda okk: loop.quit())
    v.load(QUrl.fromLocalFile(HTML)); QTimer.singleShot(90000, loop.quit); v.show(); loop.exec()

    def js(code, t=20000):
        box = {}; lp = QEventLoop()
        v.page().runJavaScript(code, 0, lambda r: (box.__setitem__('v', r), lp.quit()))
        QTimer.singleShot(t, lp.quit); lp.exec(); return box.get('v')

    def wait(ms):
        lp = QEventLoop(); QTimer.singleShot(ms, lp.quit); lp.exec()

    for _ in range(40):
        if js("typeof KOVO_DEBUG !== 'undefined'"):
            break
        wait(500)
    wait(800)

    def open_game(season, d, h, a, n, lc):
        js("KOVO_DEBUG.openGame(%s,%s,%s,%s,%s,%s)" % tuple(json.dumps(x) for x in (season, d, h, a, n, lc)))
        wait(1200)
        return js("(document.getElementById('modal-game')||{}).innerText||''") or ''

    def overflow():
        return js("(function(){var m=document.querySelector('#modal-game .modal-sheet')||document.getElementById('modal-game');"
                  "var a=m?Math.max(0,m.scrollWidth-m.clientWidth):0;"
                  "var b=Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth);return a+b;})()")

    DONE = [('023', '2026-12-02', '1005', '1008', 55, '201', '현대캐피탈-OK'),
            ('023', '2026-12-02', '2002', '2003', 56, '201', '도로공사-정관장')]
    for sc, d, h, a, n, lc, tag in DONE:
        t = open_game(sc, d, h, a, n, lc)
        check('종료 경기 심화 분석' in t, '%s 심화 분석 출력' % tag)
        check('이긴 이유' in t and '진 이유' in t and '핵심 승부처' in t, '%s 이긴·진 이유·승부처' % tag)
        check('기대승률 근거' not in t, '%s 승률 예측 제거' % tag)
        check('전술 프리뷰' not in t, '%s 전술 프리뷰(예측) 제거' % tag)
        check(overflow() == 0, '%s 가로 넘침 0' % tag)
        v.grab().save(os.path.join(SHOT, 'pm_%s_top.png' % n))
        js("(function(){var m=document.querySelector('#modal-game .modal-sheet')||document.getElementById('modal-game'); if(m) m.scrollTop=560;})()")
        wait(400); v.grab().save(os.path.join(SHOT, 'pm_%s_mid.png' % n))

    # 예정 경기: 예측 유지
    t = open_game('023', '2026-12-04', '1002', '1004', 59, '201')
    check('기대승률 근거' in t, '예정 경기 기대승률 유지')
    check('전술 프리뷰' in t, '예정 경기 전술 프리뷰 유지')
    check('종료 경기 심화 분석' not in t, '예정 경기에 심화 분석 없음')

    # 전체 종료 경기 예외·빈 값
    allres = js(r"""(function(){
      var D = KOVO_DEBUG, n=0, err=[], badv=[];
      Object.keys(D.KD.sch||{}).forEach(function(sc){
        ['M','W'].forEach(function(gg){
          (D.KD.sch[sc][gg]||[]).forEach(function(g){
            if (D.phaseOf(g) !== 'done') return;
            n++;
            try {
              var h = D.postMatchHtml(g, sc);
              if (!h) err.push(sc+'|'+g.d+'|'+g.n+' empty');
              else if (/undefined|NaN|null/.test(h)) badv.push(sc+'|'+g.d+'|'+g.n);
            } catch(e) { err.push(sc+'|'+g.d+'|'+g.n+' '+e.message); }
          });
        });
      });
      return JSON.stringify({n:n, err:err.slice(0,5), bad:badv.slice(0,5), ne:err.length, nb:badv.length});
    })()""", 180000)
    ar = json.loads(allres) if allres else {'n': 0, 'ne': 1, 'nb': 0, 'err': ['no result'], 'bad': []}
    check(ar['n'] > 4000, '전체 종료 경기 순회(%d경기)' % ar['n'])
    check(ar['ne'] == 0, '심화 분석 예외 0 (%s)' % ar['err'])
    check(ar['nb'] == 0, '빈 값(undefined/NaN/null) 0 (%s)' % ar['bad'])

    # 다크모드 캡처
    js("document.documentElement.setAttribute('data-theme','dark')")
    wait(700)
    open_game('023', '2026-12-02', '2002', '2003', 56, '201')
    v.grab().save(os.path.join(SHOT, 'pm_dark_top.png'))
    js("(function(){var m=document.querySelector('#modal-game .modal-sheet')||document.getElementById('modal-game'); if(m) m.scrollTop=1300;})()")
    wait(400); v.grab().save(os.path.join(SHOT, 'pm_dark_mid.png'))

    errs = [x for x in logs if 'Error' in x[0]]
    check(len(errs) == 0, '콘솔 JS 오류 0 (%s)' % (errs[:3],))

print('\n'.join('PASS  ' + x for x in ok))
if bad:
    print('\n'.join('FAIL  ' + x for x in bad))
print('\n%d/%d PASS' % (len(ok), len(ok) + len(bad)))
print('RESULT', 'PASS' if not bad else 'FAIL')
sys.exit(0 if not bad else 1)
