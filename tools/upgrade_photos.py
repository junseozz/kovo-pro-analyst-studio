#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""선수 프로필 사진 화질 개선 (#36903).

- KOVO 공식 원본(700×700 WebP)을 받아 얼굴·상반신이 잘 보이게 정사각 크롭 후 240px WebP(q=86)로 내장.
- 기존 내장 사진(약 111px, 3~5KB)을 교체한다.
- 전후 비교 이미지와 해상도·용량 통계를 qa_photo/ 에 남긴다.

사용: python3 tools/upgrade_photos.py [index.html] [--size 240] [--quality 86] [--limit N]
"""
import base64
import io
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG_A = '<script id="kovo-photos" type="application/json">'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'


def arg(name, default):
    if name in sys.argv:
        return sys.argv[sys.argv.index(name) + 1]
    return default


SIZE = int(arg('--size', 240))
Q = int(arg('--quality', 86))
LIMIT = int(arg('--limit', 0))
PATH = [a for a in sys.argv[1:] if a.endswith('.html')]
PATH = PATH[0] if PATH else os.path.join(ROOT, 'index.html')


def fetch(code):
    url = 'https://cdn.kovo.co.kr/kovo-prod/player/webp/%s.webp' % code
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': 'https://kovo.co.kr/'})
            return urllib.request.urlopen(req, timeout=25).read()
        except Exception:
            time.sleep(0.6 * (i + 1))
    return None


def square_crop(im):
    """알파 기준 인물 영역을 구해 정사각으로 자른다(얼굴이 위쪽에 오도록 위 정렬)."""
    im = im.convert('RGBA')
    bbox = None
    try:
        bbox = im.split()[-1].getbbox()
    except Exception:
        bbox = None
    if bbox:
        im = im.crop(bbox)
    w, h = im.size
    side = max(w, h)
    canvas = Image.new('RGBA', (side, side), (0, 0, 0, 0))
    canvas.paste(im, ((side - w) // 2, 0))
    return canvas


def to_data_uri(raw, code):
    im = Image.open(io.BytesIO(raw))
    src = im.size
    sq = square_crop(im).resize((SIZE, SIZE), Image.LANCZOS)
    buf = io.BytesIO()
    sq.save(buf, 'WEBP', quality=Q, method=6)
    b = buf.getvalue()
    return 'data:image/webp;base64,' + base64.b64encode(b).decode('ascii'), src, len(b)


def main():
    src = io.open(PATH, encoding='utf-8').read()
    a = src.index(TAG_A) + len(TAG_A)
    b = src.index('</script>', a)
    old = json.loads(src[a:b])
    codes = list(old.keys())
    if LIMIT:
        codes = codes[:LIMIT]
    print('[photos] %d players, size=%d q=%d' % (len(codes), SIZE, Q))

    stats = {'ok': 0, 'fail': [], 'before_bytes': 0, 'after_bytes': 0, 'dims': {}}
    out = {}
    preview = []

    def work(code):
        raw = fetch(code)
        if not raw:
            return code, None, None
        try:
            uri, dim, nbytes = to_data_uri(raw, code)
        except Exception as e:
            return code, None, None
        return code, uri, (dim, nbytes)

    with ThreadPoolExecutor(max_workers=8) as ex:
        for code, uri, meta in ex.map(work, codes):
            if not uri:
                stats['fail'].append(code)
                if code in old:
                    out[code] = old[code]
                continue
            out[code] = uri
            stats['ok'] += 1
            stats['before_bytes'] += len(old.get(code, ''))
            stats['after_bytes'] += len(uri)
            stats['dims'][str(meta[0])] = stats['dims'].get(str(meta[0]), 0) + 1
            if len(preview) < 4:
                preview.append((code, old.get(code, ''), uri))

    body = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    new = src[:a] + body + src[b:]
    io.open(PATH, 'w', encoding='utf-8').write(new)
    size = os.path.getsize(PATH)
    print('[photos] ok %d / fail %d | before %.2fKB → after %.2fKB (chars)' % (
        stats['ok'], len(stats['fail']), stats['before_bytes'] / 1024.0, stats['after_bytes'] / 1024.0))
    print('[photos] 원본 해상도 분포', stats['dims'])
    print('[photos] index.html %.2f MB' % (size / 1048576.0))
    if stats['fail']:
        print('[photos] 실패', stats['fail'][:20])

    # 전후 비교 이미지
    outdir = os.path.join(ROOT, 'qa_photo')
    os.makedirs(outdir, exist_ok=True)
    if preview:
        W = SIZE * 2 + 30
        sheet = Image.new('RGB', (W, SIZE * len(preview) + 10 * len(preview)), (245, 247, 250))
        for i, (code, o, n) in enumerate(preview):
            try:
                oi = Image.open(io.BytesIO(base64.b64decode(o.split(',', 1)[1]))).convert('RGBA')
            except Exception:
                oi = Image.new('RGBA', (SIZE, SIZE), (220, 220, 220, 255))
            ni = Image.open(io.BytesIO(base64.b64decode(n.split(',', 1)[1]))).convert('RGBA')
            y = i * (SIZE + 10)
            sheet.paste(oi.resize((SIZE, SIZE), Image.NEAREST), (5, y), oi.resize((SIZE, SIZE), Image.NEAREST))
            sheet.paste(ni, (SIZE + 25, y), ni)
        p = os.path.join(outdir, 'before_after.png')
        sheet.save(p)
        print('[photos] 전후 비교', p)


if __name__ == '__main__':
    main()
