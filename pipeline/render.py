"""Rebuild the reference edit from the raw take + original assets.
Usage: python3 -I render.py <spec.json> <out.mp4> [--fast]
  --fast  x264 veryfast/crf18 instead of slow/crf16 (no visible difference on a phone, ~2x faster)
"""
import json, subprocess, sys, numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

spec = json.load(open(sys.argv[1])); OUT = sys.argv[2]


def music_filter(inp, out_lbl):
    """sounds.py: the song under his voice, matched to his voice's loudness, then at its volume, faded out at the end.
    Returns (extra ffmpeg inputs, filter text mixing [a] with it into [out_lbl])."""
    M = spec['music']; dur = spec['frames'] / 30
    ref = M.get('voice_lufs', -14)       # volume is relative to his voice: 0.18 ≈ 15 dB under it
    gain = M['volume'] * (10 ** ((ref - M['lufs']) / 20) if M.get('lufs') is not None else 1)
    return (['-ss', f"{M['start']:.3f}", '-i', M['src']],
            f"[{inp}:a]atrim=duration={dur:.4f},asetpts=PTS-STARTPTS,aformat=sample_rates=44100:channel_layouts=stereo,"
            f"volume={gain:.4f},afade=t=in:d=0.05,afade=t=out:st={max(0, dur - M['fade']):.4f}:d={M['fade']:.3f}[mus];"
            f"[a]aformat=sample_rates=44100:channel_layouts=stereo[av];[av][mus]amix=inputs=2:duration=first:normalize=0[{out_lbl}]")
FAST = '--fast' in sys.argv[3:]
PRESET, CRF = ('veryfast', '18') if FAST else ('slow', '16')
W, H, FPS = 1080, 1920, 30
N = spec['frames']

# ---------- text rendering (same routine the font fit used) ----------
def rounded_mask(w, h, r):
    """White rounded rectangle on black, w x h: the alpha of a centred cutaway card."""
    m = Image.new('L', (w * 4, h * 4), 0)                                # drawn 4x and scaled down: smooth corners
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * 4 - 1, h * 4 - 1], radius=r * 4, fill=255)
    return m.resize((w, h), Image.LANCZOS)


# ---------- animated text and images: a list of stills, each on screen for its own frames ----------
POP = [0.8, 1.1]                     # a word's first two frames, then full size (a quick pop with overshoot)
LOGO_POP = [0.3, 0.65, 1.0, 1.12, 1.04]


def word_spans(text, f, track):
    """[(word, x offset from the line's left, width)] laid out exactly as text_layer does (per-letter tracking)."""
    tmp = ImageDraw.Draw(Image.new('L', (1, 1)))
    ws = [tmp.textlength(ch, font=f) for ch in text]
    tw = sum(ws) + track * (len(text) - 1)
    spans, x, cur = [], 0.0, None
    for ch, w in zip(text, ws):
        if ch == ' ':
            if cur: spans.append(cur); cur = None
        else:
            if cur is None: cur = [ch, x, 0.0]
            else: cur[0] += ch
            cur[2] = x + w - cur[1]
        x += w + track
    if cur: spans.append(cur)
    return [tuple(c) for c in spans], tw


def block_words(B):
    """Every word of a text block: dict(text, x, baseline, size, fill, stroke, axes), in reading order."""
    out = []
    for ln in B['lines']:
        size = ln.get('size', B['size']); axes = ln.get('axes', B.get('axes'))
        f = ImageFont.truetype(B['font'], size)
        if axes: f.set_variation_by_axes(axes)
        spans, tw = word_spans(ln['text'], f, B['track'])
        left = ln['left'] if 'left' in ln else ln['cx'] - tw / 2
        fills = ln.get('fills') or [ln.get('fill', 'white')] * len(spans)
        for (t, x, w), fill in zip(spans, fills):
            out.append(dict(text=t, x=left + x, w=w, baseline=ln['baseline'] + B.get('dy', 0), size=size, fill=fill,
                            stroke=ln.get('stroke', B['stroke']), axes=axes))
    return out


def draw_words(B, ws, scales):
    """RGBA canvas with the words ws drawn, word i at scales[i] around its centre; outlines under all fills."""
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    for p in (0, 1):
        for w, sc in zip(ws, scales):
            size = max(4, round(w['size'] * sc))
            f = ImageFont.truetype(B['font'], size)
            if w['axes']: f.set_variation_by_axes(w['axes'])
            d = ImageDraw.Draw(im); tmp = ImageDraw.Draw(Image.new('L', (1, 1)))
            cw = [tmp.textlength(ch, font=f) for ch in w['text']]; tw = sum(cw) + B['track'] * (len(cw) - 1)
            cx = w['x'] + w['w'] / 2; cy = w['baseline'] - 0.36 * w['size']
            x = cx - tw / 2; base = cy + 0.36 * w['size'] * sc
            st = max(1, round(w['stroke'] * sc))
            for ch, chw in zip(w['text'], cw):
                if p == 0: d.text((x, base), ch, font=f, fill='black', stroke_width=st, stroke_fill='black', anchor='ls')
                else: d.text((x, base), ch, font=f, fill=w['fill'], anchor='ls')
                x += chw + B['track']
    return np.asarray(im)


def text_states(B):
    """[(first frame, last frame, layer)] for a text block: all at once, or word by word (B['reveal']: a frame per
    word) with each new word popping in."""
    ws = block_words(B); n = len(ws)
    if not n: return []
    emo = emoji_layer(B['emoji']['char'], B['emoji']['box'], B['emoji']['stroke']) if B.get('emoji') else None
    rv = B.get('reveal') or [B['in']] * n
    times = sorted(set(rv)); out = []
    for gi, t in enumerate(times):
        nxt = times[gi + 1] if gi + 1 < len(times) else B['out'] + 1
        shown = [i for i in range(n) if rv[i] <= t]
        new = {i for i in range(n) if rv[i] == t}
        pops = POP if (t > B['in'] and B.get('reveal')) else []
        steps = [(t + k, t + k, sc) for k, sc in enumerate(pops) if t + k < nxt] + [(t + len(pops), nxt - 1, 1.0)]
        for a, b, sc in steps:
            if b < a: continue
            L = crop_layer(draw_words(B, [ws[i] for i in shown], [sc if i in new else 1.0 for i in shown]))
            if emo and len(shown) == n:          # the emoji comes with the last word
                L = merge_layers([L, emo])
            out.append((a, min(b, B['out']), L))
    return out


def merge_layers(ls):
    canvas = np.zeros((H, W, 4), np.float32)
    for x, y, L in ls:
        h, w = L.shape[:2]; x0, y0 = max(x, 0), max(y, 0); x1, y1 = min(x + w, W), min(y + h, H)
        if x1 <= x0 or y1 <= y0: continue
        Ls = L[y0 - y:y1 - y, x0 - x:x1 - x]; a = Ls[:, :, 3:4] / 255.0; c = canvas[y0:y1, x0:x1]; ca = c[:, :, 3:4] / 255.0
        oa = a + ca * (1 - a)
        c[:, :, :3] = np.where(oa > 0, (Ls[:, :, :3] * a + c[:, :, :3] * ca * (1 - a)) / np.maximum(oa, 1e-6), 0)
        c[:, :, 3:4] = oa * 255
    return crop_layer(canvas)


def image_states(o):
    """[(first frame, last frame, layer)] for an image overlay that pops in and/or docks into a corner."""
    im = Image.open(o['src']).convert('RGBA')
    if o.get('crop'):
        cx, cy, cw, ch = o['crop']; im = im.crop((round(im.width * cx), round(im.height * cy),
                                                  round(im.width * (cx + cw)), round(im.height * (cy + ch))))
    def at(x, y, w, h):
        w, h = max(2, round(w)), max(2, round(h))
        r = im.resize((w, h), Image.LANCZOS)
        if o.get('radius'): r.putalpha(Image.fromarray(np.minimum(np.asarray(r.getchannel('A')), np.asarray(rounded_mask(w, h, round(o['radius'] * w / o['w']))))))
        return (round(x), round(y), np.asarray(r).astype(np.float32))
    x, y, w, h = o['x'], o['y'], o['w'], o['h']; out = []
    cxy = (x + w / 2, y + h / 2)
    pops = LOGO_POP if o.get('pop') else []
    for k, sc in enumerate(pops):
        if o['in'] + k > o['out']: break
        out.append((o['in'] + k, o['in'] + k, at(cxy[0] - w * sc / 2, cxy[1] - h * sc / 2, w * sc, h * sc)))
    if o['in'] + len(pops) <= o['out']: out.append((o['in'] + len(pops), o['out'], at(x, y, w, h)))
    D = o.get('dock')
    if D:
        n = 8
        for k in range(1, n + 1):
            f = o['out'] + k
            if f > D['out']: break
            e = (k / n) ** 2 * (3 - 2 * k / n)                                 # smoothstep
            mix = lambda a, b: a + (b - a) * e
            out.append((f, f if k < n else D['out'], at(mix(x, D['x']), mix(y, D['y']), mix(w, D['w']), mix(h, D['h']))))
    return out


def text_layer(text, font, size, track, stroke, cx, baseline, axes=None, fill='white'):
    f = ImageFont.truetype(font, size)
    if axes: f.set_variation_by_axes(axes)
    tmp = ImageDraw.Draw(Image.new('L', (1, 1)))
    ws = [tmp.textlength(ch, font=f) for ch in text]
    tw = sum(ws) + track * (len(text) - 1)
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for p in (0, 1):
        x = cx - tw / 2
        for ch, w in zip(text, ws):
            if p == 0: d.text((x, baseline), ch, font=f, fill='black', stroke_width=stroke, stroke_fill='black', anchor='ls')
            else: d.text((x, baseline), ch, font=f, fill=fill, anchor='ls')
            x += w + track
    return np.asarray(im)

def crop_layer(rgba):
    a = rgba[:, :, 3]; ys, xs = np.where(a > 0)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    return (x0, y0, rgba[y0:y1, x0:x1].astype(np.float32))

def emoji_layer(ch, box, stroke):
    f = ImageFont.truetype('/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf', 109)
    im = Image.new('RGBA', (160, 160), (0, 0, 0, 0)); ImageDraw.Draw(im).text((10, 10), ch, font=f, embedded_color=True)
    a = np.asarray(im); ys, xs = np.where(a[:, :, 3] > 0)
    g = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    x, y, w, h = box
    g = cv2.resize(g, (w, h), interpolation=cv2.INTER_AREA)
    pad = stroke + 1
    big = np.zeros((h + 2 * pad, w + 2 * pad, 4), np.uint8); big[pad:pad + h, pad:pad + w] = g
    ring = cv2.dilate(big[:, :, 3], np.ones((2 * stroke + 1, 2 * stroke + 1), np.uint8))
    out = np.zeros_like(big); out[:, :, 3] = ring
    a2 = big[:, :, 3:4] / 255.0
    out[:, :, :3] = (big[:, :, :3] * a2).astype(np.uint8)
    out[:, :, 3] = np.maximum(ring, big[:, :, 3])
    return (x - pad, y - pad, out.astype(np.float32))

def blend(frame, layer):
    x, y, L = layer
    h, w = L.shape[:2]
    x0, y0 = max(x, 0), max(y, 0); x1, y1 = min(x + w, W), min(y + h, H)
    if x1 <= x0 or y1 <= y0: return
    Ls = L[y0 - y:y1 - y, x0 - x:x1 - x]
    if Ls.shape[2] == 4:
        a = Ls[:, :, 3:4] / 255.0
        frame[y0:y1, x0:x1] = frame[y0:y1, x0:x1] * (1 - a) + Ls[:, :, :3] * a
    else:
        frame[y0:y1, x0:x1] = Ls

def image_layer(path, x, y, w, h):
    im = cv2.cvtColor(cv2.imread(path, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    return (x, y, cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32))

# ---------- build static layers ----------
layers = []  # (first_frame, last_frame, z, layer or callable)
T = spec['title']
STATES = []                          # animated stills: (first, last, layer), drawn after the media overlays
if T['lines'] and (T.get('reveal') or any(ln.get('fills') for ln in T['lines'])):
    STATES += text_states(T); T = dict(T, lines=[], emoji=None)
for B in spec.get('texts', []): STATES += text_states(B)
for ln in T['lines']:
    layers.append((T['in'], T['out'], 1, crop_layer(text_layer(ln['text'], T['font'], ln.get('size', T['size']), T['track'], ln.get('stroke', T['stroke']),
                                                               ln['cx'], ln['baseline'] + T.get('dy', 0), ln.get('axes', T.get('axes')), ln.get('fill', 'white')))))
if T.get('png'):                     # a pre-drawn hook (hooktext.snap_title: the Snapchat bar), with its alpha
    im = cv2.cvtColor(cv2.imread(T['png'], cv2.IMREAD_UNCHANGED), cv2.COLOR_BGRA2RGBA).astype(np.float32)
    layers.append((T['in'], T['out'], 1, (T.get('png_x', 0), T['png_y'], im)))
if T.get('emoji'):
    e = T['emoji']; layers.append((T['in'], T['out'], 1, emoji_layer(e['char'], e['box'], e['stroke'])))
C = spec['captions']
for cue in C['cues']:
    layers.append((cue['in'], cue['out'], 2, crop_layer(text_layer(cue['text'], C['font'], C['size'], C['track'], C['stroke'], C['cx'], C['baseline'] + C.get('dy', 0), C.get('axes')))))
for ov in spec['images']:
    L = image_layer(ov['src'], ov['x'], ov['y'], ov['w'], ov['h'])
    if ov.get('blur'):
        b = ov['blur']; bx, by, bw, bh = b['rect']; src = L[2][by:by + bh, bx:bx + bw]
        k = b['k']; ker = np.zeros((1, k), np.float32); ker[0, k // 2:] = 1; ker /= ker.sum()
        sm = cv2.filter2D(src, -1, ker, borderType=cv2.BORDER_REPLICATE)
        c0, c1, c2 = b['coef']; o = c0 * src + c1 * sm + c2
        o += np.random.default_rng(7).normal(0, b['grain'], o.shape[:2])[..., None]
        L[2][by:by + bh, bx:bx + bw] = np.clip(o, 0, 255)
    layers.append((ov['in'], ov['out'], 3, L))
for st in spec.get('stickers', []):
    im = cv2.imread(st['src'], cv2.IMREAD_UNCHANGED); im = cv2.cvtColor(im, cv2.COLOR_BGRA2RGBA).astype(np.float32)
    layers.append((st['in'], st['out'], 4, (st['x'], st['y'], im)))

# ---------- video overlays (decoded as raw streams aligned to output frames) ----------
def vid_reader(v):
    w, h = v['w'], v['h']
    vf = f"setpts=(PTS-STARTPTS)/{v['speed']},fps=30,scale={w}:{h}:flags=area"
    cmd = ['ffmpeg', '-v', 'error', '-ss', f"{v['start']:.4f}", '-i', v['src'], '-an', '-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    return p, w * h * 3
vids = []
for v in spec['videos']:
    p, sz = vid_reader(v); vids.append(dict(v=v, p=p, sz=sz, last=None))

# ---------- a hook title alone is drawn once to a PNG, so the direct path below can still take it ----------
TITLE_PNG = None
if layers and all(z == 1 for _, _, z, _ in layers) and not spec['videos'] and not spec.get('aroll_color'):
    canvas = np.zeros((H, W, 4), np.float32)
    for _, _, _, (x, y, L) in layers:
        h, w = L.shape[:2]; x0, y0 = max(x, 0), max(y, 0); x1, y1 = min(x + w, W), min(y + h, H)
        if x1 <= x0 or y1 <= y0: continue
        Ls = L[y0 - y:y1 - y, x0 - x:x1 - x]; a = Ls[:, :, 3:4] / 255.0; c = canvas[y0:y1, x0:x1]; ca = c[:, :, 3:4] / 255.0
        oa = a + ca * (1 - a)
        c[:, :, :3] = np.where(oa > 0, (Ls[:, :, :3] * a + c[:, :, :3] * ca * (1 - a)) / np.maximum(oa, 1e-6), 0)
        c[:, :, 3:4] = oa * 255
    TITLE_PNG = OUT + '.title.png'; Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), 'RGBA').save(TITLE_PNG)
    layers = []

# ---------- direct path: nothing drawn on top except a caption track / hook title -> one ffmpeg pass, no Python frames ----------
segs = spec['segments']; src = spec['main']
if spec.get('base'):                 # greenscreen.py: the composite already holds the cut, frame for frame, with its audio
    segs = [dict(start=0.0, dur=N / 30)]; src = spec['base']
if not layers and not spec['videos'] and not spec.get('aroll_color'):
    cmd = ['ffmpeg', '-v', 'error', '-y']; fl = []; cat = []
    starts = [s.get('vstart', s['start']) for s in segs]
    one_input = all(b >= a + d['dur'] for a, b, d in zip(starts, starts[1:], segs))   # segments in time order, no overlap
    if one_input:
        # One decoder for the whole raw, each segment trimmed from it. One input per segment (below) made every
        # input decode its whole segment up front and queue it until concat got there: 46 segments of a 1080p60
        # raw peaked at 12.6 GB, and a few full-frame cutaways on top got the render killed for memory.
        cmd += ['-i', src]; NS = len(segs)
        fl.append(f"[0:v]split={NS}" + ''.join(f'[s{i}]' for i in range(NS)))
        fl.append(f"[0:a]asplit={NS}" + ''.join(f'[t{i}]' for i in range(NS)))
    for i, s in enumerate(segs):
        n = round(s['dur'] * 30); vs = s.get('vstart', s['start']); as_ = s.get('astart', vs)
        if one_input:
            fl.append(f"[s{i}]trim=start={vs:.5f}:end={vs + s['dur'] + 0.2:.5f},setpts=PTS-STARTPTS,fps=30,trim=end_frame={n},setpts=PTS-STARTPTS[v{i}]")
            fl.append(f"[t{i}]atrim=start={as_:.5f}:duration={n / 30:.5f},asetpts=PTS-STARTPTS,"
                      f"afade=t=in:d=0.004,afade=t=out:st={n / 30 - 0.004:.5f}:d=0.004[a{i}]")
        else:
            cmd += ['-ss', f'{vs:.5f}', '-t', f'{s["dur"] + 0.2:.5f}', '-i', src]
            fl.append(f"[{i}:v]fps=30,trim=end_frame={n},setpts=PTS-STARTPTS[v{i}]")
            fl.append(f"[{i}:a]atrim=start={as_ - vs:.5f}:duration={n / 30:.5f},asetpts=PTS-STARTPTS,"   # 4 ms fades: no clicks at cuts
                      f"afade=t=in:d=0.004,afade=t=out:st={n / 30 - 0.004:.5f}:d=0.004[a{i}]")
        cat.append(f"[v{i}][a{i}]")
    fl.append(''.join(cat) + f"concat=n={len(segs)}:v=1:a=1[vc][a]")
    fl.append("[vc]settb=1/30,setpts=N[v_0]"); cur, k = 'v_0', (1 if one_input else len(segs))   # frame n has pts n: overlays line up by frame
    for i, o in enumerate(spec.get('overlays', [])):   # overlays.py: screenshots / recordings / logos, under captions and title
        if not o['video'] and (o.get('pop') or o.get('dock')):
            continue                                       # drawn as stills below, on top of the cutaways
        crop = ''
        if o.get('crop'):
            cx, cy, cw, ch = o['crop']; crop = f'crop=iw*{cw}:ih*{ch}:iw*{cx}:ih*{cy},'
        if o['video']:
            # read only as much of the recording as its window needs: a longer input kept the output going
            # on a frozen frame until the recording ran out (Eagle Flip #8/#9, Dec 2026: 16 s cut → 31 s file)
            need = (o['out'] - o['in'] + 2) / 30 * o['speed']
            cmd += ['-ss', f"{o['start']:.3f}", '-t', f"{need:.3f}", '-i', o['src']]
            head = f"setpts=(PTS-STARTPTS)/{o['speed']},fps=30,{crop}"
            tail = f"scale={o['w']}:{o['h']}:flags=lanczos,format=rgba,tpad=start={o['in']}"   # padded, not re-timed: a pts offset made overlay's frame count skip ~80 frames
        else:
            cmd += ['-i', o['src']]
            head, tail = crop, f"scale={o['w']}:{o['h']}:flags=lanczos,format=rgba"
        src_lbl = f"[{k}:v]"
        for j, (bx, by, bw, bh) in enumerate(o.get('blur') or []):     # hide names etc.: boxes as fractions of the (cropped) source
            fl.append(f"{src_lbl}{head}split=2[b{i}_{j}a][b{i}_{j}b];[b{i}_{j}b]crop=iw*{bw}:ih*{bh}:iw*{bx}:ih*{by},boxblur=lr='min(40,min(w,h)/2-1)':lp=4:cr='min(40,min(cw,ch)/2-1)':cp=4[b{i}_{j}c];"
                      f"[b{i}_{j}a][b{i}_{j}c]overlay=main_w*{bx}:main_h*{by}[b{i}_{j}]")
            src_lbl, head = f"[b{i}_{j}]", ''
        pre = head + tail
        if o.get('radius'):                # rounded corners: a mask drawn once, merged as alpha (last frame repeats)
            mp = OUT + f'.mask{i}.png'; rounded_mask(o['w'], o['h'], o['radius']).save(mp)
            cmd += ['-i', mp]; k += 1
            sc = tail.split(',tpad=')                      # mask before the padding, so it lines up with the clip
            fl.append(f"{src_lbl}{head}{sc[0]}[rr{i}];[{k}:v]format=gray[mk{i}];[rr{i}][mk{i}]alphamerge"
                      + (f",tpad={sc[1]}" if len(sc) > 1 else '') + f"[rq{i}]")
            src_lbl, pre = f"[rq{i}]", 'null'
        fl.append(f"{src_lbl}{pre}[ov{i}];[{cur}][ov{i}]overlay={o['x']}:{o['y']}:enable='between(n,{o['in']},{o['out']})'"
                  f":eof_action=repeat:format=auto[v_o{i}]")
        cur, k = f'v_o{i}', k + 1
    anim = [s_ for o in spec.get('overlays', []) if not o['video'] and (o.get('pop') or o.get('dock')) for s_ in image_states(o)]
    for j, (a, b, (x, y, L)) in enumerate(anim):     # logo pop / dock frames, over the cutaways, under the captions
        pth = OUT + f'.still_a{j}.png'; Image.fromarray(np.clip(L, 0, 255).astype(np.uint8), 'RGBA').save(pth)
        cmd += ['-i', pth]
        fl.append(f"[{k}:v]format=rgba[sa{j}];[{cur}][sa{j}]overlay={x}:{y}:enable='between(n,{a},{b})':format=auto[v_sa{j}]")
        cur, k = f'v_sa{j}', k + 1
    if spec.get('caption_track'):        # captions.py: pre-drawn caption images, one per video frame
        cmd += ['-framerate', '30', '-i', spec['caption_track']]
        fl.append(f"[{k}:v]format=rgba,settb=1/30,setpts=N[cap];[{cur}][cap]overlay=0:0:eof_action=pass:format=auto[v_c]")
        cur, k = 'v_c', k + 1
    if TITLE_PNG:                        # hook title, frames T['in']..T['out']
        cmd += ['-i', TITLE_PNG]
        fl.append(f"[{k}:v]format=rgba[ttl];[{cur}][ttl]overlay=0:0:enable='between(n,{T['in']},{T['out']})':format=auto[v_t]")
        cur, k = 'v_t', k + 1
    for j, (a, b, (x, y, L)) in enumerate(STATES):   # word-by-word / coloured text, on top of everything
        pth = OUT + f'.still_t{j}.png'; Image.fromarray(np.clip(L, 0, 255).astype(np.uint8), 'RGBA').save(pth)
        cmd += ['-i', pth]
        fl.append(f"[{k}:v]format=rgba[st{j}];[{cur}][st{j}]overlay={x}:{y}:enable='between(n,{a},{b})':format=auto[v_st{j}]")
        cur, k = f'v_st{j}', k + 1
    fl.append(f"[{cur}]null[v]")
    alab = '[a]'
    if spec.get('music'):
        extra, f_ = music_filter(k, 'am'); cmd += extra; fl.append(f_); alab = '[am]'; k += 1
    open(OUT + '.f.txt', 'w').write(';\n'.join(fl))
    cmd += ['-filter_complex_script', OUT + '.f.txt', '-map', '[v]', '-map', alab, '-c:v', 'libx264', '-preset', PRESET, '-crf', CRF,
            '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
            '-c:a', 'aac', '-b:a', '192k', '-ac', '2', '-ar', '44100', '-movflags', '+faststart', OUT]
    subprocess.run(cmd, check=True); print('done', OUT, '(direct)'); sys.exit()

layers += [(a_, b_, 1, L_) for a_, b_, L_ in STATES]   # the frame-by-frame path draws the text stills as layers
# ---------- A-roll ----------
segs = spec['segments']; src = spec['main']
if spec.get('base'): segs = [dict(start=0.0, dur=N / 30)]; src = spec['base']
fv = []; fa = []; vi = []; ai = []
for i, s in enumerate(segs):
    fv.append(f"[0:v]trim=start={s['start']:.5f}:duration={s['dur']:.5f},setpts=PTS-STARTPTS,fps=30[v{i}]")
    fa.append(f"[0:a]atrim=start={s.get('astart', s['start']):.5f}:duration={s['dur']:.5f},asetpts=PTS-STARTPTS[a{i}]")
    vi.append(f"[v{i}]"); ai.append(f"[a{i}]")
fv.append(''.join(vi) + f"concat=n={len(segs)}:v=1:a=0[v]")
fa.append(''.join(ai) + f"concat=n={len(segs)}:v=0:a=1[a]")
open(OUT + '.fv.txt', 'w').write(';\n'.join(fv)); open(OUT + '.fa.txt', 'w').write(';\n'.join(fa))
if spec.get('music'):
    extra, f_ = music_filter(1, 'am'); open(OUT + '.fa.txt', 'a').write(';\n' + f_)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src] + extra + ['-filter_complex_script', OUT + '.fa.txt', '-map', '[am]', '-ac', '2', '-ar', '44100', OUT + '.wav'], check=True)
else:
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-filter_complex_script', OUT + '.fa.txt', '-map', '[a]', '-ac', '2', '-ar', '44100', OUT + '.wav'], check=True)
def aroll_frames():
    for s in segs:
        n = round(s['dur'] * 30)
        p = subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', f"{s.get('vstart', s['start']):.5f}", '-i', src, '-an', '-vf', 'fps=30',
                              '-frames:v', str(n), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
        for _ in range(n):
            b = p.stdout.read(W * H * 3)
            if len(b) < W * H * 3: break
            yield b
        p.kill(); p.wait()
AR = aroll_frames()
CM = np.array(spec['aroll_color'], np.float32) if spec.get('aroll_color') else None
enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', '30', '-i', '-',
                        '-i', OUT + '.wav', '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', PRESET, '-crf', CRF,
                        '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
                        '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', OUT], stdin=subprocess.PIPE)
layers.sort(key=lambda l: l[2])
for n in range(N):
    buf = next(AR, b'')
    if len(buf) < W * H * 3: print('A-roll ended early at', n); break
    active = CM is not None or any(a <= n <= b for a, b, z, L in layers) or any(vd['v']['in'] <= n <= vd['v']['out'] for vd in vids)
    if not active:                       # plain A-roll frame: pass the bytes straight through
        enc.stdin.write(buf)
        if n % 150 == 0: print('frame', n, flush=True)
        continue
    fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).astype(np.float32)
    if CM is not None: fr = fr * CM[:, 0] + CM[:, 1]
    for a, b, z, L in layers:
        if z < 3 and a <= n <= b: blend(fr, L)
    for vd in vids:
        v = vd['v']
        if v['in'] <= n <= v['out']:
            raw = vd['p'].stdout.read(vd['sz'])
            if len(raw) == vd['sz']: vd['last'] = np.frombuffer(raw, np.uint8).reshape(v['h'], v['w'], 3).astype(np.float32)
            if vd['last'] is not None:
                cx, cy, cw, ch = v['crop']  # visible window in frame coords
                img = vd['last']; ox, oy = v['x'], v['y']
                sub = img[cy - oy:cy - oy + ch, cx - ox:cx - ox + cw]
                fr[cy:cy + ch, cx:cx + cw] = sub
    for a, b, z, L in layers:
        if z >= 3 and a <= n <= b: blend(fr, L)
    enc.stdin.write(np.clip(fr + 0.5, 0, 255).astype(np.uint8).tobytes())
    if n % 150 == 0: print('frame', n, flush=True)
enc.stdin.close(); enc.wait()
for vd in vids: vd['p'].kill()
print('done', OUT)
