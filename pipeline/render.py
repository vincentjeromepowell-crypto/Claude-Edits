"""Rebuild the reference edit from the raw take + original assets.
Usage: python3 -I render.py <spec.json> <out.mp4> [--fast]
  --fast  x264 veryfast/crf18 instead of slow/crf16 (no visible difference on a phone, ~2x faster)
"""
import json, subprocess, sys, numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

spec = json.load(open(sys.argv[1])); OUT = sys.argv[2]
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
for ln in T['lines']:
    layers.append((T['in'], T['out'], 1, crop_layer(text_layer(ln['text'], T['font'], ln.get('size', T['size']), T['track'], ln.get('stroke', T['stroke']),
                                                               ln['cx'], ln['baseline'] + T.get('dy', 0), ln.get('axes', T.get('axes')), ln.get('fill', 'white')))))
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
if not layers and not spec['videos'] and not spec.get('aroll_color'):
    cmd = ['ffmpeg', '-v', 'error', '-y']; fl = []; cat = []
    for i, s in enumerate(segs):
        n = round(s['dur'] * 30); vs = s.get('vstart', s['start']); as_ = s.get('astart', vs)
        cmd += ['-ss', f'{vs:.5f}', '-t', f'{s["dur"] + 0.2:.5f}', '-i', src]
        fl.append(f"[{i}:v]fps=30,trim=end_frame={n},setpts=PTS-STARTPTS[v{i}]")
        fl.append(f"[{i}:a]atrim=start={as_ - vs:.5f}:duration={n / 30:.5f},asetpts=PTS-STARTPTS,"   # 4 ms fades: no clicks at cuts
                  f"afade=t=in:d=0.004,afade=t=out:st={n / 30 - 0.004:.5f}:d=0.004[a{i}]")
        cat.append(f"[v{i}][a{i}]")
    fl.append(''.join(cat) + f"concat=n={len(segs)}:v=1:a=1[vc][a]")
    fl.append("[vc]settb=1/30,setpts=N[v_0]"); cur, k = 'v_0', len(segs)     # frame n has pts n: overlays line up by frame
    for i, o in enumerate(spec.get('overlays', [])):   # overlays.py: screenshots / recordings / logos, under captions and title
        crop = ''
        if o.get('crop'):
            cx, cy, cw, ch = o['crop']; crop = f'crop=iw*{cw}:ih*{ch}:iw*{cx}:ih*{cy},'
        if o['video']:
            cmd += ['-ss', f"{o['start']:.3f}", '-i', o['src']]
            head = f"setpts=(PTS-STARTPTS)/{o['speed']},fps=30,{crop}"
            tail = f"scale={o['w']}:{o['h']}:flags=lanczos,format=rgba,tpad=start={o['in']}"   # padded, not re-timed: a pts offset made overlay's frame count skip ~80 frames
        else:
            cmd += ['-i', o['src']]
            head, tail = crop, f"scale={o['w']}:{o['h']}:flags=lanczos,format=rgba"
        src_lbl = f"[{k}:v]"
        for j, (bx, by, bw, bh) in enumerate(o.get('blur') or []):     # hide names etc.: boxes as fractions of the (cropped) source
            fl.append(f"{src_lbl}{head}split=2[b{i}_{j}a][b{i}_{j}b];[b{i}_{j}b]crop=iw*{bw}:ih*{bh}:iw*{bx}:ih*{by},boxblur=40:4[b{i}_{j}c];"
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
    if spec.get('caption_track'):        # captions.py: pre-drawn caption images, one per video frame
        cmd += ['-framerate', '30', '-i', spec['caption_track']]
        fl.append(f"[{k}:v]format=rgba,settb=1/30,setpts=N[cap];[{cur}][cap]overlay=0:0:eof_action=pass:format=auto[v_c]")
        cur, k = 'v_c', k + 1
    if TITLE_PNG:                        # hook title, frames T['in']..T['out']
        cmd += ['-i', TITLE_PNG]
        fl.append(f"[{k}:v]format=rgba[ttl];[{cur}][ttl]overlay=0:0:enable='between(n,{T['in']},{T['out']})':format=auto[v_t]")
        cur, k = 'v_t', k + 1
    fl.append(f"[{cur}]null[v]")
    open(OUT + '.f.txt', 'w').write(';\n'.join(fl))
    cmd += ['-filter_complex_script', OUT + '.f.txt', '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', PRESET, '-crf', CRF,
            '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
            '-c:a', 'aac', '-b:a', '192k', '-ac', '2', '-ar', '44100', '-movflags', '+faststart', OUT]
    subprocess.run(cmd, check=True); print('done', OUT, '(direct)'); sys.exit()

# ---------- A-roll ----------
segs = spec['segments']; src = spec['main']
fv = []; fa = []; vi = []; ai = []
for i, s in enumerate(segs):
    fv.append(f"[0:v]trim=start={s['start']:.5f}:duration={s['dur']:.5f},setpts=PTS-STARTPTS,fps=30[v{i}]")
    fa.append(f"[0:a]atrim=start={s.get('astart', s['start']):.5f}:duration={s['dur']:.5f},asetpts=PTS-STARTPTS[a{i}]")
    vi.append(f"[v{i}]"); ai.append(f"[a{i}]")
fv.append(''.join(vi) + f"concat=n={len(segs)}:v=1:a=0[v]")
fa.append(''.join(ai) + f"concat=n={len(segs)}:v=0:a=1[a]")
open(OUT + '.fv.txt', 'w').write(';\n'.join(fv)); open(OUT + '.fa.txt', 'w').write(';\n'.join(fa))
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
