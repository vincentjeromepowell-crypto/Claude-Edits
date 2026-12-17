"""Backgrounds from Pinterest: search pins for a description, download the top images, make a contact sheet to pick from.

His brand videos aren't about his own life, so lifestyle backgrounds (a dinner, an airport lounge, a gym mirror selfie)
come from Pinterest, not his camera roll or AI images: they look like real people's posts. His own catalog is still
the source for the product (app screen recordings, logos).

  python3 -I pipeline/pinterest.py search "aesthetic omakase dinner" OUTDIR [-n 12] [--any-shape]
      → OUTDIR/<slug>/01.jpg ... (portrait pins first; --any-shape keeps landscape too), pins.json (pin link,
        title, size), sheet.jpg (numbered). Look at sheet.jpg, pick, and use the file as a section's "bg"
        in a greenscreen plan.

Picking: a portrait photo (9:16-ish fills the frame without losing much), no watermark, no text or logos on it,
nothing that gives away a place when the script is about mystery (gate signs, restaurant names), no identifiable
face that would read as a person being featured. Needs www.pinterest.com and i.pinimg.com allowed in the environment.
"""
import sys, os, json, re, subprocess, urllib.parse

UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'


def curl(url, out=None, headers=()):
    cmd = ['curl', '-sSfL', '-m', '30', '-A', UA] + [x for h in headers for x in ('-H', h)] + [url]
    if out: cmd[1:1] = ['-o', out]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode: raise RuntimeError(f'{url[:80]}: {r.stderr.decode()[:200]}')
    return r.stdout


def page(query, bookmark=None):
    """One page of search results and the bookmark for the next page."""
    opts = {'query': query, 'scope': 'pins', 'page_size': 25, 'rs': 'typed'}
    if bookmark: opts['bookmarks'] = [bookmark]
    src = '/search/pins/?q=' + urllib.parse.quote(query)
    url = ('https://www.pinterest.com/resource/BaseSearchResource/get/?source_url=' + urllib.parse.quote(src)
           + '&data=' + urllib.parse.quote(json.dumps({'options': opts, 'context': {}})))
    j = json.loads(curl(url, headers=['Accept: application/json', 'X-Requested-With: XMLHttpRequest',
                                      'X-Pinterest-PWS-Handler: www/search/[scope].js']))
    rr = j.get('resource_response', {}); res = rr.get('data', {})
    items = res.get('results', []) if isinstance(res, dict) else (res or [])
    bm = rr.get('bookmark') or (j.get('resource', {}).get('options', {}).get('bookmarks') or [None])[0]
    return items, (bm if bm and bm != '-end-' else None)


def search(query, n=25):
    """Pins for a query: [dict(id, link, title, w, h, url, video)] from Pinterest's own search resource (no login),
    paging until there are n or the results run out."""
    items, bm, seen = [], None, 0
    while seen < 6:
        got, bm = page(query, bm); items += got; seen += 1
        if not bm or sum(1 for p in items if isinstance(p, dict) and p.get('images') and not p.get('videos')) >= n: break
    pins = []
    for p in items or []:
        if not isinstance(p, dict) or not p.get('images'): continue
        im = p['images'].get('orig') or max(p['images'].values(), key=lambda v: v.get('width', 0))
        pins.append(dict(id=p.get('id'), link=f"https://www.pinterest.com/pin/{p.get('id')}/",
                         title=(p.get('grid_title') or p.get('title') or p.get('description') or '')[:100],
                         w=im.get('width'), h=im.get('height'), url=im['url'], video=bool(p.get('videos'))))
    return pins


def sheet(files, out):
    import cv2, numpy as np
    tiles = []
    for i, f in enumerate(files, 1):
        im = cv2.imread(f)
        if im is None: continue
        h, w = im.shape[:2]; k = 320 / h; t = cv2.resize(im, (max(1, round(w * k)), 320))
        t = t[:, :240] if t.shape[1] > 240 else cv2.copyMakeBorder(t, 0, 0, 0, 240 - t.shape[1], cv2.BORDER_CONSTANT)
        cv2.putText(t, str(i), (8, 34), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 5); cv2.putText(t, str(i), (8, 34), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 255), 2)
        tiles.append(t)
    rows = [np.hstack(tiles[i:i + 6] + [np.zeros_like(tiles[0])] * (6 - len(tiles[i:i + 6]))) for i in range(0, len(tiles), 6)]
    cv2.imwrite(out, np.vstack(rows))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    if not args or args[0] != 'search': print(__doc__); return
    n = int(sys.argv[sys.argv.index('-n') + 1]) if '-n' in sys.argv else 12
    query, outdir = args[1], args[2]
    d = os.path.join(outdir, re.sub(r'[^a-z0-9]+', '-', query.lower()).strip('-')[:40]); os.makedirs(d, exist_ok=True)
    pins = [p for p in search(query, n * 3) if not p['video']]
    if '--any-shape' not in sys.argv:
        pins.sort(key=lambda p: (not (p['h'] and p['w'] and p['h'] / p['w'] >= 1.2), -(p['h'] or 0)))
    got, files = [], []
    for p in pins:
        if len(got) == n: break
        f = os.path.join(d, f'{len(got) + 1:02d}.jpg')
        try: curl(p['url'], f)
        except RuntimeError: continue
        got.append(dict(p, file=f)); files.append(f)
    json.dump(got, open(os.path.join(d, 'pins.json'), 'w'), indent=1)
    if files: sheet(files, os.path.join(d, 'sheet.jpg'))
    for i, p in enumerate(got, 1): print(f"{i:2d}. {p['w']}x{p['h']}  {p['title'][:60]}  {p['link']}")
    print(f"{len(got)} images → {d}/sheet.jpg")


if __name__ == '__main__':
    main()
