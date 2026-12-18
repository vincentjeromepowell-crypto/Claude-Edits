"""Overlays (level 4): screenshots, screen recordings and logos placed on the cut at the words they go with.

A plan says, for each overlay, the words said when it appears and the file to show:

    {"assets": "/path/to/folder",              # optional: where relative file names are looked up
     "overlays": [
       {"at": "payouts just like this", "src": "payouts.png"},
       {"at": "App Store", "src": "appstore_logo.jpg", "slot": "logo"},
       {"at": "upload your video", "src": "vug_selecting.mp4", "start": 5, "speed": 4,
        "until": "captions added"}
     ]}

- at:     words said when it comes on (matched in the cut's own transcript, in order: a repeated phrase takes the next one).
- until:  words whose end takes it off. Default: the end of the `at` words + 0.4 s, at least 1.5 s on screen,
          and never past the next overlay in the same slot.
- slot:   card (phone screenshot, top-left), wide (a less tall card, top-left), logo (square, right of the head),
          full (a cutaway over the whole frame, his voice keeps playing: the clip is enlarged until it fills
          1080x1920 and the overflow is cropped from the centre; the tech-UGC look),
          center (a cutaway as a rounded card in the middle, his video still visible around it: the influencer
          look, measured on the @bonsanemera London reel: fits in 80% x 80% of the frame, centred, 40 px corners).
          A plan's "cutaway": "center" turns every full into center (and "fill" every center into full).
          above (in the gap between the top bar and the top of his head, as big as fits, centred: the [IMG] look),
          below (between his chin and the caption line, as big as fits, centred: a photo of his dog, a product).
          above/below measure his face on frames of the raw during that overlay's own seconds, so they follow
          him if he leans in. Using below moves the captions to their lowest line (y=1380) to make room.
          Default: logo for a small square image, wide for anything wider than 3:4, else card.
- start / speed: for a recording, where to start in it (s) and how fast to play it. A recording shorter than
          its time on screen holds its last frame.
- crop:   [x, y, w, h] as fractions of the source, to cut away a keyboard or a status bar.
- blur:   [[x, y, w, h], ...] boxes to blur, as fractions of the (cropped) source: company names on a payout
          screen, emails, account numbers. A box stays put, so for a scrolling list blur the whole column.
- x, y, w: place and size it yourself instead of the slot's (w in px; height follows the source).
- text (instead of src): on-screen words in the hook-text syntax ('{size=110}YOU {teal}FILM.', rows split with ' / ',
          colour tags in front of a word colour that word). y: first baseline (default 300, above the head),
          cx: centre (540), or x: left-align at x. reveal: "word" (each word pops on as it's said) or "row".
- pop:    true: an image scales in with a small overshoot (5 frames) instead of cutting on.
- dock:   "corner" or {"x", "y", "w"}: when the image goes off it shrinks into that spot (8 frames) and stays there,
          until the "dock_until" words or the end of the video. "corner" is top right, 120 px, at (920, 400):
          beside the head, under any hook text, clear of the top bar and the right-side buttons. A text block that overlaps it gets a ⚑.
- src "drive:<id>": a file from the B-roll catalog (broll/catalog.json, `catalog.py find`), downloaded once
          into output/_broll/.

The layout is measured from the @jackiesdiary7 "$90/hr" reel (1080x1920): phone card 338 px wide at (90, 215),
at most 740 tall; wide card 410 px wide at (41, 293); logo 205 px square at (760, 410). Square corners, no shadow.
Overlays sit under the captions and the hook text.

  python3 -I pipeline/overlays.py output/<batch>/<video> plan.json [--dry]   # place, then re-render the cut (+ captioned copy)
"""
import sys, os, json, subprocess, difflib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from hooktext import words, styled_title, reveal_frames, reveal_kind, STYLE  # noqa: E402

FPS = 30
SLOTS = dict(card=dict(x=90, y=215, w=338, maxh=740),
             wide=dict(x=41, y=293, w=410, maxh=600),
             logo=dict(x=760, y=410, w=205, maxh=205),
             full=dict(x=0, y=0, w=1080, maxh=1920),
             center=dict(x=108, y=192, w=864, maxh=1536))
FRAME_W, FRAME_H, RADIUS = 1080, 1920, 40
TOP_SAFE = 130              # under the TikTok / IG top bar
HAIR = 0.55                 # head top = face-box top - this x face height (beanie or hair; Wuffes IMG_7123: 0.52)
GAP = 16                    # space kept between an overlay and his head or chin
CAP_LINE = 1380             # captions' lowest baseline (captions.LOWEST), used when a below overlay is placed
BELOW_BOTTOM = CAP_LINE - 75   # the caption letters' top, about 60 px above the baseline, plus a gap
MAX_SIDE = 960              # never wider than this, and never more than 1/3 of the frame tall
TAIL, MIN_ON = 0.4, 1.5
DOCK = dict(x=920, y=400, w=120)


def source_size(path):
    """Width and height as displayed (rotation applied): decode one frame."""
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-frames:v', '1', '-f', 'image2pipe', '-vcodec', 'png', '-'],
                       capture_output=True)
    import cv2, numpy as np
    im = cv2.imdecode(np.frombuffer(p.stdout, np.uint8), cv2.IMREAD_UNCHANGED)
    return im.shape[1], im.shape[0]


def is_video(path):
    return os.path.splitext(path)[1].lower() in ('.mov', '.mp4', '.m4v', '.webm')


def from_drive(ref):
    """drive:<id> → a local copy in output/_broll, named with the right extension from the catalog."""
    import catalog
    fid = ref.split(':', 1)[1]
    r = next((r for r in catalog.load() if r['id'] == fid), {})
    ext = os.path.splitext(r.get('name', ''))[1].lower()
    if ext not in ('.mov', '.mp4', '.m4v', '.png', '.jpg', '.jpeg'):
        ext = '.mov' if r.get('kind') == 'video' else '.png'
    dest = os.path.join(os.path.dirname(HERE), 'output', '_broll', fid + ext)
    if not os.path.exists(dest):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        catalog.get(fid, dest + '.part')
        os.replace(dest + '.part', dest)
    return dest


def cut_words(d):
    """Words of the finished cut with times: its own transcript if captions were made, else the raw's mapped onto the cut."""
    p = os.path.join(d, 'caption_words.json')
    if os.path.exists(p):
        w = json.load(open(p))
        return w if isinstance(w, list) else w['words']
    from captions import kept_words
    return kept_words(json.load(open(os.path.join(d, 'chunks.json'))), json.load(open(os.path.join(d, 'cut.json'))))


def find(cw, phrase, frm):
    """(first word index, last word index) of phrase in cw at or after word frm, or None."""
    want = words(phrase)
    flat, owner = [], []
    for i in range(frm, len(cw)):
        ws = words(cw[i]['w']); flat += ws; owner += [i] * len(ws)
    for j in range(len(flat)):
        sm = difflib.SequenceMatcher(None, want, flat[j:j + len(want) + 2], autojunk=False)
        bl = [b for b in sm.get_matching_blocks() if b.size]
        if bl and bl[0].a == 0 and bl[0].b == 0 and sum(b.size for b in bl) / len(want) >= 0.75:
            return owner[j], owner[j + bl[-1].b + bl[-1].size - 1]
    return None


def off_after(cw, i):
    """When an overlay held "until" word i goes off: 0.2 s after it, but never into the next word said
    (a cutaway that ran on covered "YOU FILM." for 0.2 s on IMG_7055)."""
    t = cw[i]['e'] + 0.2
    nxt = cw[i + 1]['s'] if i + 1 < len(cw) and cw[i + 1]['s'] > cw[i]['e'] else None
    return min(t, nxt - 0.14) if nxt is not None else t     # the next overlay comes on 0.1 s before its words


def head_span(d, spec, t0, t1):
    """Top of his head and bottom of his chin (px, 1080x1920) over [t0, t1] of the cut, from frames of the raw:
    the highest head top and the lowest chin of 3 frames, so the overlay clears him the whole time."""
    import cv2, numpy as np
    det = None; tops, bots = [], []
    for t in (t0 + 0.1, (t0 + t1) / 2, max(t0 + 0.1, t1 - 0.1)):
        seg = next((g for g in spec['segments'] if g['out_t'] <= t < g['out_t'] + g['dur']), None)
        if not seg: continue
        p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f"{seg['vstart'] + t - seg['out_t']:.3f}", '-i', spec['main'],
                            '-frames:v', '1', '-vf', f'scale={FRAME_W}:{FRAME_H}:force_original_aspect_ratio=increase,'
                            f'crop={FRAME_W}:{FRAME_H}', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True)
        if len(p.stdout) != FRAME_W * FRAME_H * 3: continue
        if det is None:
            det = cv2.FaceDetectorYN.create(os.path.join(HERE, 'assets', 'face_detection_yunet_2023mar.onnx'), '', (FRAME_W, FRAME_H), 0.6)
        _, faces = det.detect(np.frombuffer(p.stdout, np.uint8).reshape(FRAME_H, FRAME_W, 3))
        if faces is not None and len(faces):
            x, y, w, h = max(faces, key=lambda r: r[-1])[:4]   # most confident, not biggest: his hoodie print scored 0.71 as a face
            tops.append(float(y - HAIR * h)); bots.append(float(y + h))
    return (min(tops), max(bots)) if tops else (None, None)


def fit_box(w, h, top, bottom):
    """Largest size of a w x h source inside rows top..bottom, centred, at most MAX_SIDE wide and 1/3 frame tall."""
    oh = int(min(bottom - top, FRAME_H // 3)); ow = round(oh * w / h)
    if ow > MAX_SIDE: ow = MAX_SIDE; oh = round(ow * h / w)
    ow += ow % 2; oh += oh % 2
    return (FRAME_W - ow) // 2, int(top + (bottom - top - oh) // 2), ow, oh


def place(d, plan):
    """Resolve the plan against the cut in folder d. Returns (overlays for the render spec, report rows)."""
    spec = json.load(open(os.path.join(d, 'cut.json')))
    frames = spec['frames']; cw = cut_words(d)
    base = plan.get('assets', '')
    items, rows, texts, pos = [], [], [], 0
    for o in plan['overlays']:
        if 'text' in o:
            row = dict(at=o['at'], src='text: ' + o['text'])
            hit = find(cw, o['at'], pos) or find(cw, o['at'], 0)
            if hit is None:
                rows.append(dict(row, problem='words not said in the cut')); continue
            a, b = hit; pos = a
            t0 = max(0.0, cw[a]['s'] - 0.1); t1 = cw[b]['e'] + TAIL
            if o.get('until'):
                u = find(cw, o['until'], a)
                if u: t1 = off_after(cw, u[1])
                else: row['problem'] = '"until" words not found; default length used'
            t1 = max(t1, t0 + MIN_ON)
            f0, f1 = round(t0 * FPS), min(frames - 1, round(t1 * FPS))
            B = styled_title(o['text'], f0, f1, top=o.get('y', 300), cx=o.get('cx', 540), left=o.get('x'))
            kind = reveal_kind(o.get('reveal', ''))
            if kind: B['reveal'] = reveal_frames(B, cw, kind)
            texts.append(B)
            rows.append(dict(row, slot='text', on=round(t0, 2), off=round((f1 + 1) / FPS, 2),
                             said=' '.join(x['w'] for x in cw[a:b + 1]), **({'problem': row['problem']} if 'problem' in row else {})))
            continue
        src = from_drive(o['src']) if o['src'].startswith('drive:') else \
            o['src'] if os.path.isabs(o['src']) else os.path.join(base, o['src'])
        row = dict(at=o['at'], src=o['src'])
        if not os.path.exists(src):
            rows.append(dict(row, problem='file not found')); continue
        hit = find(cw, o['at'], pos)
        if hit is None:
            hit = find(cw, o['at'], 0)               # said earlier than the plan's order: still place it
        if hit is None:
            rows.append(dict(row, problem='words not said in the cut')); continue
        a, b = hit; pos = a
        t0 = max(0.0, cw[a]['s'] - 0.1)
        t1 = cw[b]['e'] + TAIL
        if o.get('until'):
            u = find(cw, o['until'], a)
            if u: t1 = off_after(cw, u[1])
            else: row['problem'] = '"until" words not found; default length used'
        t1 = max(t1, t0 + MIN_ON)
        w, h = source_size(src)
        if o.get('crop'):
            cx, cy, cwf, chf = o['crop']; w, h = round(w * cwf), round(h * chf)
        slot = o.get('slot') or ('logo' if (not is_video(src) and abs(w - h) < 0.1 * w and w <= 800) else
                                 'wide' if w / h > 0.75 else 'card')
        style = plan.get('cutaway')
        if style == 'center' and slot == 'full': slot = 'center'
        if style == 'fill' and slot == 'center': slot = 'full'
        crop = o.get('crop')
        if slot in ('above', 'below'):
            ht, cb = head_span(d, spec, t0, t1)
            if ht is None:
                row['problem'] = 'no face found while it is up: placed at the standard height, check it'
                ht, cb = 430, 910
            top, bottom = (TOP_SAFE, ht - GAP) if slot == 'above' else (cb + GAP, BELOW_BOTTOM)
            if bottom - top < 180:
                row['problem'] = f'only {int(bottom - top)} px free {slot} his head: check it reads'
            bx, by, ow, oh = fit_box(w, h, top, max(bottom, top + 120))
            S = dict(x=bx, y=by, w=ow, maxh=oh)
            for k in ('x', 'w'):
                if k in o: S[k] = o[k]
        else:
            S = dict(SLOTS[slot], **{k: o[k] for k in ('x', 'y', 'w') if k in o})
        if 'w' in o: S['maxh'] = 1500
        if slot == 'full':                 # fill the frame: crop the overflow from the centre (fractions of the source)
            cx, cy, cwf, chf = crop or (0, 0, 1, 1)
            want = FRAME_W / FRAME_H
            if w / h < want: k = (w / want) / h; cy, chf = cy + chf * (1 - k) / 2, chf * k
            elif w / h > want: k = (h * want) / w; cx, cwf = cx + cwf * (1 - k) / 2, cwf * k
            crop = [round(v, 5) for v in (cx, cy, cwf, chf)]
            if o.get('blur'): row['problem'] = 'full slot crops the source: check the blur boxes still cover'
            ow, oh = FRAME_W, FRAME_H
        elif slot in ('above', 'below') and 'w' not in o:
            ow, oh = S['w'], S['maxh']
        else:
            ow = S['w']; oh = round(ow * h / w)
            if oh > S['maxh']: oh = S['maxh']; ow = round(oh * w / h)
            ow += ow % 2; oh += oh % 2
        if slot == 'center':
            S['x'], S['y'] = (FRAME_W - ow) // 2, (FRAME_H - oh) // 2
        anim = {}
        if o.get('pop') and not is_video(src): anim['pop'] = True
        if o.get('dock') and not is_video(src):
            D = dict(DOCK) if o['dock'] == 'corner' else dict(DOCK, **o['dock'])
            D['h'] = round(D['w'] * oh / ow); D['out'] = frames - 1
            if o.get('dock_until'):
                u = find(cw, o['dock_until'], a)
                if u: D['out'] = min(frames - 1, round((cw[u[1]]['e'] + 0.2) * FPS))
                else: row['problem'] = '"dock_until" words not found; docked to the end'
            anim['dock'] = D
        items.append(dict(src=os.path.abspath(src), video=is_video(src), slot=slot, x=S['x'], y=S['y'], w=ow, h=oh, **anim,
                          radius=o.get('radius', RADIUS if slot == 'center' else 0), crop=crop, blur=o.get('blur'), start=float(o.get('start', 0)), speed=float(o.get('speed', 1)),
                          **{'in': round(t0 * FPS), 'out': min(frames - 1, round(t1 * FPS))}))
        rows.append(dict(row, slot=slot, on=round(t0, 2), off=round(t1, 2), said=' '.join(x['w'] for x in cw[a:b + 1]),
                         **({'problem': row['problem']} if 'problem' in row else {})))
    # never past the next overlay in the same slot
    for i, it in enumerate(items):
        same = lambda a, b: a == b or {a, b} == {'full', 'center'}      # cutaways share one slot
        nxt = [j['in'] for j in items[i + 1:] if same(j['slot'], it['slot']) and j['in'] > it['in']]
        if nxt and it['out'] >= min(nxt): it['out'] = min(nxt) - 1
    for r, it in zip([r for r in rows if 'slot' in r and r['slot'] != 'text'], items):
        r['off'] = round((it['out'] + 1) / FPS, 2)
        if it.get('dock'): r['docked'] = f"{r['off']} → {round((it['dock']['out'] + 1) / FPS, 2)}"
    # one text block at a time: each goes off when the next comes on ("YOU FILM." gives way to "VUGOLA EDITS.")
    trows = [r for r in rows if r.get('slot') == 'text']
    for i, B in enumerate(texts):
        nxt = [t['in'] for t in texts[i + 1:] if t['in'] > B['in']]
        if nxt and B['out'] >= min(nxt):
            B['out'] = min(nxt) - 1; trows[i]['off'] = round((B['out'] + 1) / FPS, 2)
            if B.get('reveal'): B['reveal'] = [min(f, B['out']) for f in B['reveal']]
    # a text block drawn over a docked logo
    for it in items:
        D = it.get('dock')
        if not D: continue
        for B, r in zip(texts, [r for r in rows if r.get('slot') == 'text']):
            if B['out'] <= it['out'] or B['in'] > D['out']: continue
            for ln in B['lines']:
                z = ln.get('size', STYLE['size']); half = 0.31 * z * len(ln['text'])      # rough width of a row
                x0 = ln['left'] if 'left' in ln else ln['cx'] - half; x1 = x0 + 2 * half
                if x1 > D['x'] and x0 < D['x'] + D['w'] and ln['baseline'] > D['y'] and ln['baseline'] - z < D['y'] + D['h']:
                    r['problem'] = 'may overlap the docked logo: move the text (x / cx / y) or the dock'
    return items, rows, texts


def apply(d, plan):
    """Put the plan's overlays into cut.json (before rendering) and store the plan, so a recut places them again."""
    items, rows, texts = place(d, plan)
    P = lambda f: os.path.join(d, f)
    spec = json.load(open(P('cut.json'))); spec['overlays'] = items; spec['texts'] = texts
    json.dump(spec, open(P('cut.json'), 'w'))
    json.dump(dict(plan=plan, placed=rows), open(P('overlays.json'), 'w'), indent=1)
    return rows


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    d, plan = os.path.abspath(args[0]), json.load(open(args[1]))
    dry = '--dry' in sys.argv
    rows = place(d, plan)[1] if dry else apply(d, plan)   # a dry run only reports: it never touches cut.json
    for r in rows:
        print(f"{r.get('on', '-'):>6} → {r.get('off', '-'):<6} {r.get('slot', ''):5} {r['src']:<34} \"{r['at']}\""
              + (f"  docked {r['docked']}" if r.get('docked') else '') + (f"  ⚑ {r['problem']}" if r.get('problem') else ''))
    if dry: return
    res = json.load(open(os.path.join(d, 'result.json')))
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'render.py'), os.path.join(d, 'cut.json'), res['out'], '--fast'], check=True)
    cap = os.path.join(d, 'captions.json')
    if os.path.exists(cap):       # same caption line as before: the overlays would confuse the face check
        base = json.load(open(cap))['baseline']
        if any(r.get('slot') == 'below' for r in rows) and base < CAP_LINE:
            print(f'captions moved from y={base} to y={CAP_LINE} to make room under his chin'); base = CAP_LINE
        subprocess.run([sys.executable, '-I', os.path.join(HERE, 'captions.py'), d, '--fast',
                        f"--baseline={base}"], check=True)


if __name__ == '__main__':
    main()
