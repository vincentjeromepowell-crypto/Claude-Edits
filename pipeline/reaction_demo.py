#!/usr/bin/env python3
"""Reaction-demo batch: a 3 s reaction clip with the hook on top, then a 5-beat app demo with labels,
highlight boxes and the CTA. One vertical MP4 per hook, no audio. Everything is driven by one config file.

    python3 -I pipeline/reaction_demo.py reaction_demos/peptide_tracker/hooks.json            # check + render all
    python3 -I pipeline/reaction_demo.py CONFIG --only 1,7                                     # some hooks
    python3 -I pipeline/reaction_demo.py CONFIG --check                                        # checks only, no render
    python3 -I pipeline/reaction_demo.py CONFIG --sheets                                       # frame sheets of the clips
    python3 -I pipeline/reaction_demo.py CONFIG --locate 03                                    # OCR word boxes of a screen
    python3 -I pipeline/reaction_demo.py CONFIG --boxes                                        # draw every beat's box on its screen

Before anything renders, two gates run and stop the batch on any failure:
  1. Compliance: every hook, label and the CTA line against the banned-word list (`compliance` in the config).
  2. Reaction clips: each clip chosen must have `"check": "pass"` in the config (a person, or Claude, looked at
     every frame for syringes, vials, needles, text and logos), and OCR is run on every frame of the exact
     3 seconds used, after the crop. Any readable word fails it.
Clips are matched to hooks by mood and never used twice in a batch. The log goes to OUTPUT/batch_log.csv.
Missing clips or screens with a `drive_id` are downloaded from Drive (files shared "anyone with the link").
"""
import argparse, csv, hashlib, json, math, os, re, subprocess, sys, time

import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FALLBACK_FONTS = ['/usr/share/fonts/opentype/inter/Inter-Bold.otf',
                  '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
                  '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf']


# ---------------------------------------------------------------- config

def rpath(p, base):
    """Paths in the config are relative to the repo root unless absolute."""
    p = os.path.expanduser(p)
    return p if os.path.isabs(p) else os.path.join(base, p)


def load_config(path):
    cfg = json.load(open(path))
    cfg['_path'] = os.path.abspath(path)
    P = cfg['paths']
    for k in ('reaction_library', 'app_shots', 'output'):
        P[k] = rpath(P[k], ROOT)
    font = P.get('font') and rpath(P['font'], ROOT)
    if not font or not os.path.exists(font):
        font = next((f for f in FALLBACK_FONTS if os.path.exists(f)), None)
        if not font: sys.exit('no bold sans font found: set paths.font')
        print(f"font: {P.get('font') or 'none set'}; using {font}")
    P['font'] = font
    return cfg


def font(cfg, size):
    return ImageFont.truetype(cfg['paths']['font'], size)


# ---------------------------------------------------------------- Drive

def drive_download(fid, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    url = f'https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t'
    tmp, hdr = dst + '.part', dst + '.hdr'
    for attempt in range(4):
        r = subprocess.run(['curl', '-sSL', '-o', tmp, '-D', hdr, '-w', '%{http_code}', url], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip().endswith('200'): break
        time.sleep(2 ** attempt)
    else:
        sys.exit(f'Drive download failed for {fid} ({os.path.basename(dst)})')
    if 'text/html' in open(hdr, errors='ignore').read().lower():
        os.remove(tmp); os.remove(hdr)
        sys.exit(f'{os.path.basename(dst)}: Drive returned a sign-in page; share it as "anyone with the link"')
    os.replace(tmp, dst); os.remove(hdr)


def ensure(path, fid, url=None):
    """Download a missing file: from Drive by id, or from a plain https URL (e.g. the Notion image link)."""
    if not os.path.exists(path):
        if fid:
            print(f'downloading {os.path.basename(path)} from Drive')
            drive_download(fid, path)
        elif url:
            print(f'downloading {os.path.basename(path)}')
            os.makedirs(os.path.dirname(path), exist_ok=True)
            r = subprocess.run(['curl', '-sSLf', '-o', path + '.part', url])
            if r.returncode: sys.exit(f'download failed: {url}')
            os.replace(path + '.part', path)
        else:
            sys.exit(f'missing file: {path}')
    return path


# ---------------------------------------------------------------- compliance

def compliance(cfg):
    """Returns a list of (layer, text, hit) for every banned term found in any on-screen text."""
    C = cfg['compliance']
    layers = [(f'hook {h["id"]}', h['text']) for h in cfg['hooks']]
    layers += [(f'label beat {i + 1}', b['label']) for i, b in enumerate(cfg['beats'])]
    layers.append(('CTA', cfg['cta']))
    hits = []
    for name, text in layers:
        t = text
        for ok in C.get('allowed_exact', []):            # e.g. the domain, only as the exact string
            t = t.replace(ok, ' ')
        low = t.lower()
        norm = low.translate(str.maketrans('013457@$', 'oleastas'))  # catch letter-number swaps
        for pat in C['banned_patterns']:
            for s in {low, norm}:
                m = re.search(pat, s, re.I)
                if m:
                    hits.append((name, text, m.group(0))); break
    return hits


# ---------------------------------------------------------------- reaction clips

def probe_duration(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def clip_filter(clip):
    """ffmpeg filter for a clip: optional crop (in display pixels, after rotation) and fill to 1080x1920."""
    f = []
    if clip.get('crop'):
        x, y, w, h = clip['crop']
        f.append(f'crop={w}:{h}:{x}:{y}')
    f.append(f'scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1,fps={FPS}')
    return ','.join(f)


def react_frames(cfg, hook, clip):
    """Reaction length in frames: the clip's reaction window, but never less than the time to read the hook
    (words / reading_wps + pad, floor min) and never more than timing.reaction (the cap). Short windows are held on the last frame."""
    T = cfg['timing']
    cap = T['reaction']
    win = (clip['end'] - clip['start']) if clip.get('end') else cap
    need = max(T.get('reaction_min', 2.0), len(hook['text'].split()) / T.get('reading_wps', 5.0) + T.get('reading_pad', 0.2))
    return round(min(cap, max(win, need)) * FPS)


def read_clip(path, clip, start, n):
    cmd = ['ffmpeg', '-v', 'error', '-ss', f'{start:.3f}', '-i', path, '-t', f'{n / FPS + 0.2:.3f}',
           '-vf', clip_filter(clip), '-an', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    fr = np.frombuffer(raw, np.uint8)
    k = len(fr) // (W * H * 3)
    frames = fr[:k * W * H * 3].reshape(k, H, W, 3)
    if k == 0: sys.exit(f'{path}: no frames at {start}s')
    if clip.get('end'):                                  # reaction ends before 3 s: freeze the last good frame
        m = max(1, min(n, round((clip['end'] - start) * FPS)))
        if k >= m and m < n:
            frames = np.concatenate([frames[:m], np.repeat(frames[m - 1:m], n - m, 0)])[:n]
            for j in range(m, n):                        # slow push-in so the hold does not look dead
                z = 1 + 0.04 * (j - m + 1) / (n - m)
                ch, cw = round(H / z), round(W / z)
                y0, x0 = (H - ch) // 2, (W - cw) // 2
                frames[j] = cv2.resize(frames[j][y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_CUBIC)
            k = n
    if k < n:                                            # clip ends early: hold the last frame
        frames = np.concatenate([frames, np.repeat(frames[-1:], n - k, 0)])
    return frames[:n]


def ocr_words(img_rgb, min_conf):
    """Words tesseract reads with confidence >= min_conf (3+ letters/digits)."""
    ok, buf = cv2.imencode('.png', cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR))
    r = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '11', 'tsv'], input=buf.tobytes(), capture_output=True)
    out = []
    for line in r.stdout.decode(errors='ignore').splitlines()[1:]:
        p = line.split('\t')
        if len(p) < 12: continue
        word, conf = p[11].strip(), float(p[10])
        if conf >= min_conf and len(re.sub(r'[^A-Za-z0-9]', '', word)) >= 3:
            out.append((word, round(conf)))
    return out


def ocr_gate(cfg, clip, path, start, n):
    """OCR every frame of the 3 s actually used. Cached per (file, start, crop)."""
    G = cfg['clip_gate']
    cache_path = os.path.join(cfg['paths']['output'], '_checks', 'ocr_cache.json')
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    key = hashlib.sha1(json.dumps([os.path.basename(path), os.path.getsize(path), round(start, 3),
                                   clip.get('crop'), n, G['min_conf']]).encode()).hexdigest()
    if key not in cache:
        frames = read_clip(path, clip, start, n)
        found = {}
        for i, f in enumerate(frames):
            for w, c in ocr_words(f, G['min_conf']):
                found.setdefault(w, []).append(round(start + i / FPS, 2))
        cache[key] = found
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        json.dump(cache, open(cache_path, 'w'), indent=1)
    return cache[key]


def contact_sheet(cfg, clip, path, start, n, out):
    """Every frame of the used segment, small, in a grid: for the person checking syringes, vials, text, logos."""
    frames = read_clip(path, clip, start, n)
    tw, th, cols = 120, 213, 10
    rows = math.ceil(len(frames) / cols)
    sheet = Image.new('RGB', (cols * tw, rows * th), 'black')
    for i, f in enumerate(frames):
        sheet.paste(Image.fromarray(f).resize((tw, th), Image.LANCZOS), ((i % cols) * tw, (i // cols) * th))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    sheet.save(out, quality=88)


def assign_clips(cfg, hooks):
    """Each hook gets a clip of its mood (or its pinned clip), none used twice. Stops if a mood runs out."""
    lib = cfg['reaction_clips']
    used, plan, problems = set(), {}, []
    ok = lambda c: c.get('check') == 'pass' or (c.get('check') == 'brand_ok' and cfg.get('brands_allowed'))
    count = {}
    for h in hooks:
        if h.get('clip'):
            c = next((c for c in lib if c['file'] == h['clip']), None)
            if not c: problems.append(f'hook {h["id"]}: pinned clip {h["clip"]} is not in reaction_clips')
            elif c['file'] in used and not cfg.get('allow_reuse'): problems.append(f'hook {h["id"]}: pinned clip {c["file"]} already used')
            else: used.add(c['file']); plan[h['id']] = c; count[c['file']] = count.get(c['file'], 0) + 1
    for h, backup in [(h, False) for h in hooks] + [(h, True) for h in hooks]:   # exact-mood hooks first, backups second
        if h['id'] in plan or h.get('clip'): continue
        mood = cfg['moods'][h['mood']] if h.get('mood') in cfg['moods'] else [h.get('mood')]
        chain = mood + [m for m in cfg.get('mood_fallback', {}).get(h.get('mood'), []) if m not in mood]
        c = None
        for m in (chain if backup else mood):                                  # best mood first, then the backups; no reuse while a fresh clip exists
            c = next((c for c in lib if ok(c) and c['mood'] == m and c['file'] not in used), None)
            if c: break
        if c is None and not backup: continue
        if c is None and cfg.get('allow_reuse'):         # pool exhausted: reuse the least-used clip of the best mood that has one
            for m in chain:
                pool = [c for c in lib if ok(c) and c['mood'] == m]
                if pool: c = min(pool, key=lambda c: count.get(c['file'], 0)); break
        if not c:
            problems.append(f'hook {h["id"]} ("{h["text"]}"): no usable clip with mood {chain}')
        else:
            used.add(c['file']); plan[h['id']] = c; count[c['file']] = count.get(c['file'], 0) + 1
            if c['mood'] not in mood: print(f'  hook {h["id"]}: backup expression "{c["mood"]}" ({c["file"]})')
    return plan, problems


# ---------------------------------------------------------------- text layers

def wrap(draw, text, fnt, maxw, stroke):
    words, lines, cur = text.split(), [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if draw.textlength(t, font=fnt) + 2 * stroke <= maxw or not cur: cur = t
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines


def text_layer(cfg, text, sizes, maxw, max_lines, center_y, cx=W // 2, band=None, stroke_ratio=0.09):
    """White bold text, black outline + soft shadow, centered at (cx, center_y). Returns RGBA array and the box."""
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for size in sizes:
        fnt = font(cfg, size)
        stroke = max(3, round(size * stroke_ratio))
        lines = wrap(d, text, fnt, maxw, stroke)
        if len(lines) <= max_lines and all(d.textlength(l, font=fnt) + 2 * stroke <= maxw for l in lines): break
    else:
        raise SystemExit(f'text does not fit in {max_lines} lines at {sizes[-1]}px: "{text}"')
    lh = round(size * 1.18)
    top = round(center_y - lh * len(lines) / 2)
    if band:                                             # keep the whole block inside [band0, band1]
        top = max(band[0], min(top, band[1] - lh * len(lines)))
    shadow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for i, l in enumerate(lines):
        y = top + i * lh
        sd.text((cx + 4, y + 6), l, font=fnt, fill=(0, 0, 0, 150), anchor='ma', stroke_width=stroke, stroke_fill=(0, 0, 0, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))
    img = Image.alpha_composite(shadow, img)
    d = ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        d.text((cx, top + i * lh), l, font=fnt, fill='white', anchor='ma', stroke_width=stroke, stroke_fill='black')
    box = img.getbbox()
    return np.array(img), {'size': size, 'lines': lines, 'bbox': box}


def cta_layer(cfg):
    S = cfg['style']['cta']
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fnt = font(cfg, S['size'])
    safe_l, safe_r = S['margin_left'], W - S['margin_right']   # right 140 px kept clear for platform buttons
    padx, pady = S['pad_x'], S['pad_y']
    lines = S.get('lines') or [cfg['cta']]
    joined = ' '.join(lines)
    if joined not in (cfg['cta'], cfg['cta'].replace(' · ', ' ')):    # a line break may stand in for the dot
        sys.exit('style.cta.lines must split the CTA line without changing its words')
    widths = [d.textlength(l, font=fnt) for l in lines]
    if max(widths) + 2 * padx > safe_r - safe_l:
        sys.exit(f'CTA is {max(widths) + 2 * padx:.0f}px wide; only {safe_r - safe_l}px fit left of the right margin')
    lh = round(S['size'] * 1.22)
    bw, bh = max(widths) + 2 * padx, lh * len(lines) + 2 * pady - (lh - S['size'])
    cx = (safe_l + safe_r) / 2
    x0, y0 = cx - bw / 2, S['center_y'] - bh / 2
    if y0 + bh > H - S['margin_bottom']: sys.exit('CTA pill reaches into the bottom safe margin')
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=min(bh / 2, S['radius']), fill=(0, 0, 0, round(255 * S['pill_opacity'])))
    for i, l in enumerate(lines):
        d.text((cx, y0 + pady + i * lh), l, font=fnt, fill='white', anchor='ma')
    return np.array(img), {'pill': [round(x0), round(y0), round(x0 + bw), round(y0 + bh)], 'lines': lines}


def scrim_layer(sc):
    """A dark fade at the top of the demo frames so the beat label reads over busy app text."""
    if not sc: return None
    a = np.zeros((H, W, 4), np.uint8)
    y0, y1 = sc['solid_to'], sc['fade_to']
    alpha = np.zeros(H, np.float32)
    alpha[:y0] = sc['alpha']
    alpha[y0:y1] = sc['alpha'] * (1 - np.linspace(0, 1, y1 - y0)) ** 1.5
    a[..., 3] = (alpha * 255).astype(np.uint8)[:, None]
    return a


def over(frame, layer):
    """Alpha-composite an RGBA layer onto an RGB frame (in place, float math on the layer's bbox)."""
    a = layer[..., 3:4]
    ys, xs = np.nonzero(a[..., 0])
    if len(ys) == 0: return frame
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    al = a[y0:y1, x0:x1].astype(np.float32) / 255
    frame[y0:y1, x0:x1] = (layer[y0:y1, x0:x1, :3] * al + frame[y0:y1, x0:x1] * (1 - al)).astype(np.uint8)
    return frame


# ---------------------------------------------------------------- app screens

def load_screen(cfg, key):
    S = cfg['screens'][key]
    path = ensure(os.path.join(cfg['paths']['app_shots'], S['file']), S.get('drive_id'), S.get('url'))
    im = Image.open(path).convert('RGBA')
    flat = Image.new('RGBA', im.size, (0, 0, 0, 255))
    flat.alpha_composite(im)
    im = flat.convert('RGB')
    if S.get('crop'):                                    # phone screen only (drop Notion caption / phone frame)
        im = im.crop(tuple(S['crop']))
    a = np.array(im)
    r = S.get('corner_radius')
    if r:                                                # the screen's rounded corners leave bezel in the crop's corners:
        h, w = a.shape[:2]                               # paint everything outside the rounded screen with its own colors
        inside = np.zeros((h, w), np.uint8)
        cv2.rectangle(inside, (r, 0), (w - 1 - r, h - 1), 255, -1)
        cv2.rectangle(inside, (0, r), (w - 1, h - 1 - r), 255, -1)
        for cx, cy in ((r, r), (w - 1 - r, r), (r, h - 1 - r), (w - 1 - r, h - 1 - r)):
            cv2.circle(inside, (cx, cy), r, 255, -1)
        mask = cv2.dilate((inside == 0).astype(np.uint8) * 255, np.ones((11, 11), np.uint8))
        a = cv2.inpaint(a, mask, 12, cv2.INPAINT_TELEA)
    return a


def draw_box(img, box, S, scale_hint):
    """Rounded white outline (no fill) with a thin dark halo so it reads on light and dark screens.
    Drawn on the screen image itself so it moves with the push-in. Widths are set for the frame scale."""
    pil = Image.fromarray(img).convert('RGBA')
    ov = Image.new('RGBA', pil.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    w = S['width'] / scale_hint
    halo = S.get('halo', 3) / scale_hint
    r = S['radius'] / scale_hint
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0 - halo, y0 - halo, x1 + halo, y1 + halo], radius=r + halo, outline=(0, 0, 0, 110), width=round(w + 2 * halo))
    d.rounded_rectangle([x0, y0, x1, y1], radius=r, outline=(255, 255, 255, 255), width=max(1, round(w)))
    return np.array(Image.alpha_composite(pil, ov).convert('RGB'))


def ease(t):
    return 0.5 - 0.5 * math.cos(math.pi * min(1, max(0, t)))


def beat_frames(cfg, beat, img, n, prev_end=None):
    """Frames for one beat: the screen fills the frame width; zoom z0->z1 about a focus point that sits at
    frame y = focus_frame_y. With `pan_from_prev`, the beat starts exactly where the previous beat ended
    and pans to its own focus."""
    ih, iw = img.shape[:2]
    s0 = W / iw
    bg = tuple(int(v) for v in img[2, img.shape[1] // 2])
    z0, z1 = beat.get('zoom', [1.0, 1.08])
    fx, fy = beat['focus']
    py = beat.get('focus_frame_y', cfg['style']['focus_frame_y'])
    start = prev_end if (beat.get('pan_from_prev') and prev_end) else None
    out = []
    for i in range(n):
        t = ease(i / max(1, n - 1))
        z = z0 + (z1 - z0) * (i / max(1, n - 1))           # push-in at constant speed
        s = s0 * z
        if start:
            sx, sy, spy = start
            cx, cy, cpy = sx + (fx - sx) * t, sy + (fy - sy) * t, spy + (py - spy) * t
        else:
            cx, cy, cpy = fx, fy, py
        px = W / 2 + (cx - iw / 2) * s0                    # at z=1 the screen exactly fills the width
        tx, ty = px - s * cx, cpy - s * cy
        tx = min(0, max(W - s * iw, tx))                   # never show past the screen's side edges
        if beat.get('free_top'): ty = max(H - s * ih, ty)    # may sit lower, showing the screen's own color above
        elif s * ih >= H: ty = min(0, max(H - s * ih, ty)) # never past its top/bottom if it is tall enough
        M = np.float32([[s, 0, tx], [0, s, ty]])
        out.append(cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=bg))
    return out, (fx, fy, py)


# ---------------------------------------------------------------- render

def encoder(out):
    return subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
                             '-r', str(FPS), '-i', '-', '-an', '-map_metadata', '-1',
                             '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
                             '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-profile:v', 'high',
                             '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
                             '-movflags', '+faststart', out], stdin=subprocess.PIPE)


def build_demo(cfg):
    """The 11 s demo is the same for every hook: render it once (frames in memory)."""
    T = cfg['timing']
    S = cfg['style']
    cta, cta_info = cta_layer(cfg)
    scrim = scrim_layer(S['label'].get('scrim'))
    frames, prev_end, info = [], None, []
    screens = {}
    for i, b in enumerate(cfg['beats']):
        n = round(T['beats'][i] * FPS)
        if b['screen'] not in screens: screens[b['screen']] = load_screen(cfg, b['screen'])
        img = screens[b['screen']]
        s0 = W / img.shape[1]
        img_b = draw_box(img, b['box'], S['box'], s0 * sum(b.get('zoom', [1, 1.08])) / 2) if b.get('box') else img
        fr, prev_end = beat_frames(cfg, b, img_b, n, prev_end)
        label, li = text_layer(cfg, b['label'], [S['label']['size']] + S['label'].get('fallback_sizes', []),
                               S['label']['max_width'], 1, S['label']['center_y'])
        for f in fr:
            f = f.copy()
            if scrim is not None: over(f, scrim)
            over(f, label); over(f, cta)
            frames.append(f)
        info.append({'beat': i + 1, 'frames': n, 'label': li})
    return frames, {'beats': info, 'cta': cta_info}


def render_hook(cfg, hook, clip, demo):
    T, S = cfg['timing'], cfg['style']
    lib = cfg['paths']['reaction_library']
    path = ensure(os.path.join(lib, clip['file']), clip.get('drive_id'))
    n = react_frames(cfg, hook, clip)
    rx = read_clip(path, clip, clip['start'], n)
    hk, hi = text_layer(cfg, hook['text'], S['hook']['sizes'], S['hook']['max_width'], 3,
                        S['hook']['center_y'], band=(round(H * S['hook']['band'][0]), round(H * S['hook']['band'][1])))
    out = os.path.join(cfg['paths']['output'], cfg['naming'].format(id=hook['id']))
    enc = encoder(out + '.part.mp4')
    for f in rx:
        f = f.copy(); over(f, hk); enc.stdin.write(f.tobytes())
    for f in demo:
        enc.stdin.write(f.tobytes())
    enc.stdin.close()
    if enc.wait(): sys.exit(f'ffmpeg failed on {out}')
    os.replace(out + '.part.mp4', out)
    return out, hi


def stills(cfg, ids, times):
    d = os.path.join(cfg['paths']['output'], 'stills')
    os.makedirs(d, exist_ok=True)
    made = []
    for i in ids:
        src = os.path.join(cfg['paths']['output'], cfg['naming'].format(id=i))
        for t in times:
            p = os.path.join(d, f'{os.path.splitext(os.path.basename(src))[0]}_{t:g}s.png')
            t = min(t, probe_duration(src) - 0.2)          # videos are now slightly shorter or longer per hook
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(t), '-i', src, '-frames:v', '1', p], check=True)
            made.append(p)
    return made


# ---------------------------------------------------------------- tools

def locate(cfg, key):
    img = load_screen(cfg, key)
    ok, buf = cv2.imencode('.png', cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    r = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '11', 'tsv'], input=buf.tobytes(), capture_output=True)
    print(f'screen {key}: {img.shape[1]}x{img.shape[0]}')
    for line in r.stdout.decode(errors='ignore').splitlines()[1:]:
        p = line.split('\t')
        if len(p) >= 12 and p[11].strip() and float(p[10]) > 30:
            x, y, w, h = map(int, p[6:10])
            print(f'  {p[11]:<20} x={x} y={y} w={w} h={h}')


def draw_boxes(cfg):
    d = os.path.join(cfg['paths']['output'], '_checks')
    os.makedirs(d, exist_ok=True)
    for i, b in enumerate(cfg['beats']):
        img = load_screen(cfg, b['screen'])
        img = draw_box(img, b['box'], cfg['style']['box'], W / img.shape[1])
        p = os.path.join(d, f'beat{i + 1}_box.jpg')
        Image.fromarray(img).save(p, quality=90)
        print(p)


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('config')
    ap.add_argument('--only', help='comma-separated hook ids')
    ap.add_argument('--check', action='store_true', help='run the compliance and clip checks, render nothing')
    ap.add_argument('--sheets', action='store_true', help='write a frame sheet of every used 3 s clip segment')
    ap.add_argument('--locate', metavar='SCREEN', help='print OCR word boxes for a screen (to place highlight boxes)')
    ap.add_argument('--boxes', action='store_true', help='draw each beat\'s highlight box on its screen, for checking')
    a = ap.parse_args()
    cfg = load_config(a.config)
    P = cfg['paths']
    os.makedirs(P['output'], exist_ok=True)
    if a.locate: return locate(cfg, a.locate)
    if a.boxes: return draw_boxes(cfg)

    hooks = cfg['hooks']
    if a.only:
        ids = {int(x) for x in a.only.split(',')}
        hooks = [h for h in hooks if h['id'] in ids]

    # 1. compliance on every text layer
    hits = compliance(cfg)
    if hits:
        print('COMPLIANCE FAILED, nothing rendered:')
        for name, text, hit in hits: print(f'  {name}: "{text}"  ->  "{hit}"')
        sys.exit(1)
    print(f'compliance: {len(cfg["hooks"])} hooks, {len(cfg["beats"])} labels and the CTA are clean')

    # 2. clips: mood match, no repeats, visual check recorded, OCR on every used frame
    plan, problems = assign_clips(cfg, cfg['hooks'])   # assign over the whole batch so partial runs agree
    ids = {h['id'] for h in hooks}
    problems = [p for p in problems if int(re.match(r'hook (\d+)', p).group(1)) in ids]
    for h in hooks:
        c = plan.get(h['id'])
        if not c: continue
        if not (c.get('check') == 'pass' or (c.get('check') == 'brand_ok' and cfg.get('brands_allowed'))):
            problems.append(f'hook {h["id"]}: clip {c["file"]} has no "check": "pass" (look at every frame first)')
            continue
        path = ensure(os.path.join(P['reaction_library'], c['file']), c.get('drive_id'))
        n = react_frames(cfg, h, c)
        if (c.get('end') or c['start'] + n / FPS) > probe_duration(path) + 0.05:
            problems.append(f'hook {h["id"]}: {c["file"]} is shorter than start + 3 s'); continue
        if a.sheets:
            contact_sheet(cfg, c, path, c['start'], n, os.path.join(P['output'], '_checks', f'clip_hook{h["id"]:02d}.jpg'))
        words = ocr_gate(cfg, c, path, c['start'], n)
        words = {w: t for w, t in words.items() if w not in c.get('ocr_ignore', [])}   # reviewed false positives, listed in the config
        if words and c.get('check') == 'brand_ok':
            print(f'  hook {h["id"]}: brand text allowed for this campaign: ' + ', '.join(f'"{w}"' for w in list(words)[:6]))
        elif words:
            problems.append(f'hook {h["id"]}: OCR read text in {c["file"]} {c["start"]}-{c["start"] + 3}s: '
                            + ', '.join(f'"{w}" at {t[0]}s' for w, t in list(words.items())[:6]))
    if problems:
        print('CLIP CHECK FAILED, nothing rendered:')
        for p in problems: print('  ' + p)
        sys.exit(1)
    print('clips: ' + '; '.join(f'{h["id"]}={plan[h["id"]]["file"]}@{plan[h["id"]]["start"]}' for h in hooks))
    if a.check: return

    # 3. render
    demo, demo_info = build_demo(cfg)
    rows = []
    for h in hooks:
        c = plan[h['id']]
        out, hi = render_hook(cfg, h, c, demo)
        dur = probe_duration(out)
        print(f'{os.path.basename(out)}  {dur:.2f}s  hook {hi["size"]}px {len(hi["lines"])} lines  clip {c["file"]} @ {c["start"]}s')
        rows.append({'file': os.path.basename(out), 'hook_text': h['text'], 'reaction_clip_used': c['file'],
                     'reaction_start_sec': f'{c["start"]:.2f}', 'duration_sec': f'{dur:.2f}'})
    log = os.path.join(P['output'], 'batch_log.csv')
    old = []
    if a.only and os.path.exists(log):                   # partial run: keep the other hooks' rows
        done = {r['file'] for r in rows}
        old = [r for r in csv.DictReader(open(log)) if r['file'] not in done]
    with open(log, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['file', 'hook_text', 'reaction_clip_used', 'reaction_start_sec', 'duration_sec'])
        w.writeheader()
        for r in sorted(old + rows, key=lambda r: r['file']): w.writerow(r)
    print(f'log: {log}')
    st = cfg.get('stills')
    if st:
        ids = [i for i in st['hooks'] if any(h['id'] == i for h in hooks)]
        for p in stills(cfg, ids, st['times']): print(p)


if __name__ == '__main__':
    main()
