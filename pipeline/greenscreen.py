"""Greenscreen (level 6): cut the creator out of their background and put them over photos, screenshots or clips,
a new background per section, with the cut-out moved and resized per section (the @editwithlynn
"mysterious Instagram" look). Works on any take: a real greenscreen is keyed by colour, anything else
(an ordinary room) is matted by a video-matting model (Robust Video Matting, RVM).

A plan says, per section, the words that start it, what goes behind him and where he sits:

    {"assets": "/path/to/folder",                      # optional: where relative file names are looked up
     "captions_y": 1270,                               # optional: caption baseline (the reference's, just under centre)
     "sections": [
       {"at": "the art of having", "bg": "collage.jpg", "face": "bottom-center"},
       {"at": "your body is tea",  "bg": "gym.jpg",     "face": "bottom-right"},
       {"at": "drop in raw video", "bg": "vugola.mov", "start": 2, "speed": 1.5, "face": "hidden"},
       {"at": "it's called vugola", "bg": "#1E90FF",    "face": "bottom-left"}
     ]}

- at:    words said when the section starts (matched in the cut's own transcript, in order, as overlays.py does).
         The first section starts on frame 0 whatever its words; each section runs until the next one starts.
- bg:    an image, a video (cover-cropped to 1080x1920, played from `start` at `speed`, last frame held),
         a colour "#RRGGBB", "drive:<id>" from the B-roll catalog, or "keep" (his own background, no cut-out).
- fit:   "contain" to show the whole image, centred, on a fill colour (`fill`, default the colour of its top-left
         corner): a square logo on its own brand colour. Default "cover". With contain, `size` is its width as a
         fraction of the frame (default 0.8) and `center_y` where its centre sits (default 0.5; 0.25 puts a logo
         in the top half so a cut-out below doesn't cover it).
- crop:  [x, y, w, h] fractions of the background source to use before it is cover-cropped (e.g. the top of a
         profile screenshot).
- face:  where his cut-out sits (his whole 1080x1920 frame is scaled, so the hard bottom edge of a small
         cut-out is the reference's look too). Measured on the @editwithlynn reel:
           full           his normal framing, background replaced (the profile and logo beats)
           bottom-center  75 %, bottom aligned (the hook collage)
           top-right      45 %, top-right corner (the lifestyle photos)
           bottom-right   45 %, bottom-right corner (the gym mirror)
           center         55 %, centred, bottom edge at y=1270 (the brand graphic)
           bottom-left    35 %, bottom-left, bottom edge at y=1700 (the last logo beat)
           hidden         background only (a full-screen screen recording)
         or {"scale": 0.5, "x": 540, "y": 1270}: x the centre of his frame, y its bottom edge.

Steps (each cached in the video folder, redone only when the cut changes):
  1. aroll.mp4  the cut with no text on it (render.py on a copy of cut.json)
  2. matte.mkv  his alpha per frame (RVM ResNet50, or MobileNetV3 with --fast-matte; chroma key on a greenscreen)
  3. <name>_gs.mp4  the composite, with the cut's audio; cut.json gets "base" pointing at it, so render.py draws
     the hook text, overlays and captions on top as usual, and a recut composites again.

  python3 -I pipeline/greenscreen.py output/<batch>/<video> plan.json [--dry] [--fast-matte] [--key=auto|green|matte]
"""
import sys, os, json, subprocess, hashlib, time
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from overlays import find, cut_words, from_drive, is_video  # noqa: E402

W, H, FPS = 1080, 1920, 30
CAPTIONS_Y = 1270
MODELS = dict(hq='rvm_resnet50_fp32', fast='rvm_mobilenetv3_fp32')
MODEL_URL = 'https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/{}.onnx'
FACES = {   # scale of his whole frame, x of its centre, y of its bottom edge
    'full': (1.0, 540, 1920), 'bottom-center': (0.75, 540, 1920), 'top-right': (0.45, 1080 - 0.45 * 540, 0.45 * 1920),
    'bottom-right': (0.45, 1080 - 0.45 * 540, 1920), 'center': (0.55, 540, 1270), 'bottom-left': (0.35, 0.35 * 540, 1700),
}


def model_path(kind):
    name = MODELS[kind]; p = os.path.join(HERE, 'models', name + '.onnx')
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        subprocess.run(['curl', '-sSfL', '-o', p + '.part', MODEL_URL.format(name)], check=True)
        os.replace(p + '.part', p)
    return p


def frames_of(path, w=W, h=H, start=0.0, speed=1.0, gray=False):
    """Decoded frames at 30 fps, each w x h (rgb24, or gray), as a generator of numpy arrays."""
    vf = f"setpts=(PTS-STARTPTS)/{speed},fps=30,scale={w}:{h}:flags=area"
    fmt, ch = ('gray', 1) if gray else ('rgb24', 3)
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', f'{start:.3f}', '-i', path, '-an', '-vf', vf, '-f', 'rawvideo',
                          '-pix_fmt', fmt, '-'], stdout=subprocess.PIPE)
    n = w * h * ch
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n: return
            yield np.frombuffer(b, np.uint8).reshape((h, w) if gray else (h, w, 3))
    finally:
        p.kill(); p.wait()


def cut_hash(spec):
    return hashlib.sha1(json.dumps([spec['main'], spec['segments'], spec['frames']]).encode()).hexdigest()[:12]


def clean_aroll(d, spec, fast=True):
    """The cut with nothing drawn on it: no hook text, captions, overlays or earlier composite."""
    out = os.path.join(d, 'aroll.mp4'); tag = out + '.hash'; h = cut_hash(spec)
    if os.path.exists(out) and os.path.exists(tag) and open(tag).read() == h: return out
    bare = dict(spec, title=dict(spec['title'], lines=[], emoji=None, reveal=None), texts=[], overlays=[], images=[],
                videos=[], stickers=[], captions=dict(spec['captions'], cues=[]))
    for k in ('caption_track', 'base', 'music'): bare.pop(k, None)
    sp = os.path.join(d, 'aroll.json'); json.dump(bare, open(sp, 'w'))
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'render.py'), sp, out] + (['--fast'] if fast else []),
                   check=True, stdout=subprocess.DEVNULL)
    open(tag, 'w').write(h)
    return out


def is_greenscreen(aroll):
    """True when most of the frame edges are saturated green (a real greenscreen), checked on 5 frames."""
    votes = []
    for i, fr in enumerate(frames_of(aroll, 270, 480)):
        if i % 60: continue
        f = fr.astype(np.int16); r, g, b = f[..., 0], f[..., 1], f[..., 2]
        green = (g > 90) & (g > r + 40) & (g > b + 40)
        edge = np.concatenate([green[:, :40].ravel(), green[:, -40:].ravel(), green[:40].ravel()])
        votes.append(edge.mean() > 0.5)
        if len(votes) == 5: break
    return bool(votes) and sum(votes) > len(votes) / 2


def green_alpha(fr):
    """Alpha for a greenscreen frame: 0 where green dominates, soft edge over a 25-level band."""
    f = fr.astype(np.float32); r, g, b = f[..., 0], f[..., 1], f[..., 2]
    a = 1 - np.clip((g - np.maximum(r, b) - 25) / 25, 0, 1)
    return cv2.GaussianBlur(a, (3, 3), 0)


def despill(fr):
    """Green spill off the edges of a keyed person: green capped at the mean of red and blue."""
    f = fr.astype(np.float32); cap = (f[..., 0] + f[..., 2]) / 2
    f[..., 1] = np.minimum(f[..., 1], cap)
    return f


def make_matte(d, aroll, spec, key='auto', kind='hq'):
    """matte.mkv: his alpha per frame, lossless gray. Returns (path, method)."""
    out = os.path.join(d, 'matte.mkv'); tag = out + '.hash'
    method = ('green' if is_greenscreen(aroll) else 'matte') if key == 'auto' else key
    h = f"{cut_hash(spec)}:{method}:{kind if method == 'matte' else ''}"
    if os.path.exists(out) and os.path.exists(tag) and open(tag).read() == h: return out, method
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', f'{W}x{H}', '-r', '30',
                            '-i', '-', '-c:v', 'ffv1', out + '.part.mkv'], stdin=subprocess.PIPE)
    t0 = time.time(); n = 0
    if method == 'green':
        for fr in frames_of(aroll):
            enc.stdin.write((green_alpha(fr) * 255 + 0.5).astype(np.uint8).tobytes()); n += 1
    else:
        import onnxruntime as ort
        s = ort.InferenceSession(model_path(kind), providers=['CPUExecutionProvider'])
        rec = [np.zeros((1, 1, 1, 1), np.float32)] * 4; ds = np.array([0.25], np.float32)
        for fr in frames_of(aroll):
            x = fr.transpose(2, 0, 1)[None].astype(np.float32) / 255
            _, pha, *rec = s.run(None, dict(src=x, r1i=rec[0], r2i=rec[1], r3i=rec[2], r4i=rec[3], downsample_ratio=ds))
            enc.stdin.write((pha[0, 0] * 255 + 0.5).astype(np.uint8).tobytes()); n += 1
            if n % 150 == 0: print(f'  matte {n}/{spec["frames"]} frames, {n / (time.time() - t0):.1f} fps', flush=True)
    enc.stdin.close(); enc.wait(); os.replace(out + '.part.mkv', out)
    open(tag, 'w').write(h)
    return out, method


def resolve(d, plan):
    """Sections with their frames: [dict(in, out, bg, face, ...)] and report rows."""
    spec = json.load(open(os.path.join(d, 'cut.json'))); frames = spec['frames']; cw = cut_words(d)
    base = plan.get('assets', ''); secs, rows, pos = [], [], 0
    for i, s in enumerate(plan['sections']):
        row = dict(at=s['at'], bg=s['bg'], face=s.get('face', 'full') if isinstance(s.get('face', 'full'), str) else 'custom')
        hit = find(cw, s['at'], pos) or find(cw, s['at'], 0)
        if hit is None and i:
            rows.append(dict(row, problem='words not said in the cut: section skipped')); continue
        a = hit[0] if hit else 0
        if hit: pos = a
        f0 = 0 if not secs else max(0, round((cw[a]['s'] - 0.1) * FPS))
        bg = s['bg']
        if bg not in ('keep',) and not bg.startswith('#'):
            bg = from_drive(bg) if bg.startswith('drive:') else bg if os.path.isabs(bg) else os.path.join(base, bg)
            if not os.path.exists(bg):
                rows.append(dict(row, problem='file not found: section skipped')); continue
        if secs and f0 <= secs[-1]['in']:
            row['problem'] = 'starts before the section above: check the order'
        secs.append(dict(s, bg=bg, **{'in': f0})); rows.append(row)
    for i, s in enumerate(secs):
        s['out'] = (secs[i + 1]['in'] - 1) if i + 1 < len(secs) else frames - 1
    for r, s in zip([r for r in rows if 'problem' not in r or 'order' in r['problem']], secs):
        r['on'], r['off'] = round(s['in'] / FPS, 2), round((s['out'] + 1) / FPS, 2)
        if (s['out'] - s['in'] + 1) / FPS > 5 and s['bg'] != 'keep':
            r['note'] = 'over 5 s on one background (the reference changes about every 3-4 s)'
    return secs, rows


def contain(img, fill=None, width=0.8, cy=0.5):
    """The whole image, `width` of the frame wide (or as tall as fits), its centre at `cy` of the frame height,
    on a solid fill."""
    h, w = img.shape[:2]
    c = np.array([int(fill[i:i + 2], 16) for i in (1, 3, 5)], np.float32) if fill else img[2, 2].astype(np.float32)
    out = np.empty((H, W, 3), np.float32); out[:] = c
    k = min(W * width / w, H * 0.8 / h); nw, nh = round(w * k), round(h * k)
    r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LANCZOS4)
    x0, y0 = (W - nw) // 2, min(H - nh, max(0, round(H * cy - nh / 2))); out[y0:y0 + nh, x0:x0 + nw] = r
    return out


def cover(img, crop=None):
    """An image (h, w, 3) cropped to `crop` fractions, then enlarged to fill 1080x1920 with the overflow cut from the centre."""
    h, w = img.shape[:2]
    if crop:
        cx, cy, cwf, chf = crop; img = img[round(h * cy):round(h * (cy + chf)), round(w * cx):round(w * (cx + cwf))]
        h, w = img.shape[:2]
    k = max(W / w, H / h); nw, nh = max(W, round(w * k)), max(H, round(h * k))
    r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LANCZOS4)
    x0, y0 = (nw - W) // 2, (nh - H) // 2
    return r[y0:y0 + H, x0:x0 + W]


class Background:
    """Frames of one section's background, each 1080x1920 rgb float32."""
    def __init__(self, s):
        self.s = s; self.still = None; self.gen = None; self.last = None
        bg = s['bg']
        if bg == 'keep':                 # his own background: composite() uses the frame itself (Eagle Flip #10, Dec 2026)
            return
        if bg.startswith('#'):
            c = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
            self.still = np.empty((H, W, 3), np.float32); self.still[:] = c
        elif not is_video(bg):
            im = cv2.cvtColor(cv2.imread(bg, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
            if s.get('crop'):
                h, w = im.shape[:2]; cx, cy, cwf, chf = s['crop']
                im = im[round(h * cy):round(h * (cy + chf)), round(w * cx):round(w * (cx + cwf))]
            self.still = contain(im, s.get('fill'), float(s.get('size', 0.8)), float(s.get('center_y', 0.5))) if s.get('fit') == 'contain' else cover(im).astype(np.float32)
        else:
            self.gen = self.video_frames()

    def video_frames(self):
        s = self.s
        for fr in frames_of(s['bg'], *self.native(s['bg']), start=float(s.get('start', 0)), speed=float(s.get('speed', 1))):
            yield cover(fr, s.get('crop')).astype(np.float32)

    @staticmethod
    def native(path):
        from overlays import source_size
        w, h = source_size(path); k = min(1.0, 1920 / max(w, h))      # decode no bigger than needed
        return round(w * k / 2) * 2, round(h * k / 2) * 2

    def next(self):
        if self.still is not None: return self.still
        f = next(self.gen, None)
        if f is not None: self.last = f
        return self.last


def placement(face):
    if isinstance(face, dict): return float(face['scale']), float(face['x']), float(face['y'])
    return FACES[face]


def composite(d, spec, aroll, matte, secs, method, out):
    """The composite video with the cut's audio."""
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', '30',
                            '-i', '-', '-i', aroll, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'veryfast',
                            '-crf', '16', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709',
                            '-color_trc', 'bt709', '-c:a', 'copy', '-shortest', '-movflags', '+faststart', out],
                           stdin=subprocess.PIPE)
    si, bgs = 0, Background(secs[0]); t0 = time.time()
    for n, (fr, al) in enumerate(zip(frames_of(aroll), frames_of(matte, gray=True))):
        while si + 1 < len(secs) and n >= secs[si + 1]['in']:
            si += 1; bgs = Background(secs[si])
        s = secs[si]; face = s.get('face', 'full')
        if s['bg'] == 'keep' and face == 'full':
            enc.stdin.write(fr.tobytes()); continue
        canvas = bgs.next().copy() if s['bg'] != 'keep' else fr.astype(np.float32)
        if face != 'hidden':
            person = despill(fr) if method == 'green' else fr.astype(np.float32)
            a = al.astype(np.float32) / 255
            k, cx, bottom = placement(face)
            if k != 1.0:
                pw, ph = round(W * k), round(H * k)
                person = cv2.resize(person, (pw, ph), interpolation=cv2.INTER_AREA)
                a = cv2.resize(a, (pw, ph), interpolation=cv2.INTER_AREA)
            ph, pw = a.shape
            x, y = round(cx - pw / 2), round(bottom - ph)
            x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + pw, W), min(y + ph, H)
            if x1 > x0 and y1 > y0:
                P = person[y0 - y:y1 - y, x0 - x:x1 - x]; A = a[y0 - y:y1 - y, x0 - x:x1 - x, None]
                canvas[y0:y1, x0:x1] = canvas[y0:y1, x0:x1] * (1 - A) + P * A
        enc.stdin.write(np.clip(canvas + 0.5, 0, 255).astype(np.uint8).tobytes())
        if n % 300 == 0: print(f'  composite {n}/{spec["frames"]} frames, {(n + 1) / (time.time() - t0):.1f} fps', flush=True)
    enc.stdin.close(); enc.wait()


def apply(d, plan, key='auto', kind='hq'):
    """Matte (cached), composite, and point cut.json's "base" at the composite. Stores the plan for recuts."""
    P = lambda f: os.path.join(d, f)
    secs, rows = resolve(d, plan)
    spec = json.load(open(P('cut.json'))); res = json.load(open(P('result.json')))
    aroll = clean_aroll(d, spec)
    matte, method = make_matte(d, aroll, spec, key, kind)
    out = P(f"{res['name']}_gs.mp4")
    composite(d, spec, aroll, matte, secs, method, out)
    spec['base'] = out; json.dump(spec, open(P('cut.json'), 'w'))
    json.dump(dict(plan=plan, key=key, kind=kind, method=method, placed=rows,
                   captions_y=plan.get('captions_y', CAPTIONS_Y)), open(P('greenscreen.json'), 'w'), indent=1)
    return rows, method


def report(rows):
    for r in rows:
        print(f"{r.get('on', '-'):>6} → {r.get('off', '-'):<6} {r['face']:13} {os.path.basename(str(r['bg'])):<28} \"{r['at']}\""
              + (f"  ⚑ {r['problem']}" if r.get('problem') else '') + (f"  · {r['note']}" if r.get('note') else ''))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict((a[2:].split('=', 1) + [''])[:2] for a in sys.argv[1:] if a.startswith('--'))
    d, plan = os.path.abspath(args[0]), json.load(open(args[1]))
    if 'dry' in opt:
        report(resolve(d, plan)[1]); return
    rows, method = apply(d, plan, opt.get('key', 'auto'), 'fast' if 'fast-matte' in opt else 'hq')
    report(rows); print('cut-out by', 'colour key (greenscreen)' if method == 'green' else 'video matting (RVM)')
    res = json.load(open(os.path.join(d, 'result.json')))
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'render.py'), os.path.join(d, 'cut.json'), res['out'], '--fast'], check=True)
    if os.path.exists(os.path.join(d, 'captions.json')):   # small or moved faces fool the face check: fixed caption line
        subprocess.run([sys.executable, '-I', os.path.join(HERE, 'captions.py'), d, '--fast',
                        f"--baseline={plan.get('captions_y', CAPTIONS_Y)}"], check=True)


if __name__ == '__main__':
    main()
