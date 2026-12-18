"""Level 2: captions, in the style measured from the Sideshift edit, burned into a cut.

  python3 -I pipeline/captions.py VIDEO_DIR [--fast] [--baseline=N] [--from-raw]

The words come from transcribing the finished cut again with a larger speech model (large-v3-turbo):
it hears names and phrases better than the small model the cut uses, and a caption typo shows where a
cut decision doesn't. --from-raw skips that and reuses the raw's transcript (faster, more typos).

VIDEO_DIR is one video's folder from batch.py (it holds chunks.json, cut.json and result.json). Writes:
  captions.json      the cues (text, first and last frame) and where they were placed
  <name>.srt         the same cues as a subtitle file, in case a VA ever wants to restyle them in CapCut
  <name>_captions.mp4  the cut with captions burned in (one ffmpeg pass, about as fast as the plain cut)

The style (pipeline/README.md, "The style, as numbers"):
  - TikTok Sans (opsz 18, wdth 105, wght 460), 59 px, tracking -2.5 px, white with a 4 px black outline;
  - centered, one line, at chest height: baseline about 290 px below the chin (y ~1230 for his usual
    framing), leaving the top for on-screen text and overlays. (The Sideshift reference sat just under
    the face at y = 981; he asked for chest height after the $90/hr edit.)
  - at most 3 words, a new caption after a comma or full stop, each caption up until the next starts;
  - numbers spelled out ("two hundred dollars", "twenty twenty seven").
Your editor's Sideshift captions follow exactly these rules.

Placement follows the face: the baseline goes CHEST px below where the chin sits lowest, kept between
y = 1150 and 1380 (lower runs into TikTok's own buttons and description). A video that hits either limit is
flagged, and so is one where no face is found (captions then sit at y = 1230).
"""
import sys, os, re, shutil, json, subprocess, numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FPS = 1080, 1920, 30
STYLE = dict(font='/usr/local/share/fonts/edit/TikTokSans-standard.ttf', size=59, track=-2.5, stroke=4,
             cx=540, baseline=1230, axes=[18, 105, 460, 0])
MAX_WORDS, MAX_WIDTH = 3, 1000          # one line, and never wider than the frame allows
CHEST = 290                             # baseline this far below the bottom of the face box: chest height
HIGHEST, LOWEST = 1150, 1380            # keep the line between these (below 1380: TikTok's own UI)
FACE_MODEL = os.path.join(HERE, 'assets', 'face_detection_yunet_2023mar.onnx')

# ---------------- numbers → words ----------------
ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
TENS = 'zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()
ORD = dict(one='first', two='second', three='third', five='fifth', eight='eighth', nine='ninth', twelve='twelfth')


def say(n):
    if n < 20: return ONES[n]
    if n < 100: return TENS[n // 10] + ('' if n % 10 == 0 else ' ' + ONES[n % 10])
    if n < 1000: return ONES[n // 100] + ' hundred' + ('' if n % 100 == 0 else ' ' + say(n % 100))
    for k, name in ((10 ** 9, 'billion'), (10 ** 6, 'million'), (1000, 'thousand')):
        if n >= k: return say(n // k) + ' ' + name + ('' if n % k == 0 else ' ' + say(n % k))


def year(n):                            # 2027 → twenty twenty seven, 2007 → two thousand seven, 1990 → nineteen ninety
    if 2000 <= n <= 2009: return say(n)
    hi, lo = divmod(n, 100)
    return say(hi) + ' ' + ('hundred' if lo == 0 else ('oh ' + ONES[lo] if lo < 10 else say(lo)))


def ordinal(n):
    w = say(n).split(); last = w[-1]
    w[-1] = ORD.get(last) or (last[:-1] + 'ieth' if last.endswith('y') else last + 'th')
    return ' '.join(w)


def spell(token):
    """'$200,' → 'two hundred dollars,'; '2027' → 'twenty twenty seven'; '50%' → 'fifty percent'. Words pass through."""
    m = re.fullmatch(r'([^\w$]*)(\$?)([\d,]*\d(?:\.\d+)?)(k|K|%|st|nd|rd|th|s)?([^\w]*)', token)
    if not m: return token
    pre, dollar, num, suf, post = m.groups()
    raw = num.replace(',', '')
    if '.' in raw:
        a, b = raw.split('.'); txt = say(int(a)) + ' point ' + ' '.join(ONES[int(d)] for d in b)
    else:
        n = int(raw)
        if suf in ('st', 'nd', 'rd', 'th'): txt = ordinal(n)
        elif not dollar and ',' not in num and 1100 <= n <= 2099 and len(raw) == 4:
            txt = year(n)
            if suf == 's': txt = txt[:-1] + 'ies' if txt.endswith('y') else txt + 's'      # 1990s → nineteen nineties
        else: txt = say(n)
    if suf in ('k', 'K'): txt += ' thousand'
    if suf == '%': txt += ' percent'
    if dollar: txt += ' dollars' if txt != 'one' else ' dollar'
    return pre + txt + post


# ---------------- cues ----------------
def kept_words(chunks, spec):
    """Every transcribed word that survives the cut, with its time in the edited video.

    A word belongs to the cut if it overlaps a kept segment of its own spoken line (chunk) by at least
    30% of its length. The transcriber stamps a line's first and last word up to ~0.2 s early or late,
    so those two are also kept when they sit within 0.3 s of a kept segment of their line. Words inside
    a cut restart ("you then, you then…") fall in the gap between segments and drop out.
    """
    by_chunk = {}
    for w in chunks['words']: by_chunk.setdefault(w['chunk'], []).append(w)
    out = []
    for k, ws in by_chunk.items():
        segs = [g for g in spec['segments'] if g.get('k') == k]
        for i, w in enumerate(ws):
            best, best_ov, best_gap = None, 0.0, 9.0
            for g in segs:
                a0 = g.get('astart', g['start']); a1 = a0 + g['dur']
                ov = min(w['e'], a1) - max(w['s'], a0)
                if ov > best_ov: best, best_ov = g, ov
                gap = max(a0 - w['e'], w['s'] - a1, 0)
                if best_ov <= 0 and gap < best_gap: best, best_gap = g, gap
            if best is None: continue
            edge = i == 0 or i == len(ws) - 1
            if not (best_ov >= 0.3 * max(w['e'] - w['s'], 0.01) or (edge and best_gap <= 0.3)): continue
            a0 = best.get('astart', best['start'])
            t0 = best['out_t'] + min(max(0.0, w['s'] - a0), best['dur'])
            t1 = best['out_t'] + min(best['dur'], max(0.0, w['e'] - a0))
            out.append(dict(w=w['w'].strip(), s=t0, e=max(t1, t0 + 0.05)))
    out.sort(key=lambda w: w['s'])
    return out


MODEL = 'large-v3-turbo'                 # more accurate than the cut's 'small' model; ~15 s for a 45 s cut on 4 cores


def transcribe_cut(video, cache):
    """Words of the finished cut, timed in the cut, from the larger model. Cached: a re-render reuses it."""
    if os.path.exists(cache): return json.load(open(cache))
    from faster_whisper import WhisperModel
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', video, '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    m = WhisperModel(MODEL, device='cpu', compute_type='int8')
    segs, _ = m.transcribe(a, language='en', word_timestamps=True, vad_filter=False)
    words = [dict(w=w.word.strip(), s=round(w.start, 3), e=round(w.end, 3)) for sg in segs for w in sg.words]
    json.dump(words, open(cache, 'w'))
    return words


def merge_split(words):
    """The transcriber splits "$50,000" → "$50" ",000" and "five-figure" → "five" "-figure": join them back."""
    out = []
    for w in words:
        if out and (re.match(r'^[,.]\d', w['w']) and re.search(r'\d$', out[-1]['w']) or w['w'].startswith('-')
                    or re.match(r'^\.[a-z]{2,4}\b', w['w'], re.I)):   # a domain ending: "jogbot" ".ai." → "jogbot.ai."
            out[-1] = dict(out[-1], w=out[-1]['w'] + w['w'], e=w['e'])
        else:
            out.append(dict(w))
    return [w for w in out if w['w']]


def font():
    f = ImageFont.truetype(STYLE['font'], STYLE['size']); f.set_variation_by_axes(STYLE['axes'])
    return f


def width(text, f):
    tmp = ImageDraw.Draw(Image.new('L', (1, 1)))
    return sum(tmp.textlength(ch, font=f) for ch in text) + STYLE['track'] * (len(text) - 1)


def cues(words, frames, f):
    """At most 3 (spelled-out) words per caption, a new caption after , . ! ? ; : — Sideshift's rule."""
    groups, cur = [], []
    for w in words:
        parts = spell(w['w']).split()
        for i, p in enumerate(parts):
            piece = dict(w=p, s=w['s'], e=w['e'])
            if cur and (len(cur) >= MAX_WORDS or width(' '.join(x['w'] for x in cur + [piece]), f) > MAX_WIDTH):
                groups.append(cur); cur = []
            cur.append(piece)
        if re.search(r'[,.!?;:]["\')]*$', parts[-1] if parts else ''):
            groups.append(cur); cur = []
    if cur: groups.append(cur)
    out = []
    for g in groups:
        a = round(g[0]['s'] * FPS)
        if out and a <= out[-1]['in']: a = out[-1]['in'] + 1
        out.append(dict(text=' '.join(x['w'] for x in g), **{'in': a}, end=round(g[-1]['e'] * FPS)))
    for i, c in enumerate(out):     # each caption stays up until the next one starts
        c['out'] = (out[i + 1]['in'] - 1) if i + 1 < len(out) else min(frames - 1, c.pop('end') + 9)
        c.pop('end', None)
    return [c for c in out if c['out'] >= c['in']]


# ---------------- placement: under the face ----------------
def face_bottom(video, frames):
    """Where the chin sits low (px, 1080x1920 frame): the 90th percentile of the face-box bottom, sampled every ~2 s
    across the cut. Not the median: a take where the face sits lower for part of the video (IMG_7054: chin at ~950 for
    the first half, ~840 after) would put the captions on the chin for that part. None if no face is found."""
    det = cv2.FaceDetectorYN.create(FACE_MODEL, '', (W, H), 0.7)
    bottoms = []
    n = int(min(40, max(7, frames / FPS / 2)))
    for k in np.linspace(0.02, 0.98, n):
        t = k * frames / FPS
        p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{t:.2f}', '-i', video, '-frames:v', '1', '-vf', f'scale={W}:{H}',
                            '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True)
        if len(p.stdout) != W * H * 3: continue
        _, faces = det.detect(np.frombuffer(p.stdout, np.uint8).reshape(H, W, 3))
        if faces is not None and len(faces):
            x, y, w, h = max(faces, key=lambda r: r[-1])[:4]   # most confident, not biggest: his hoodie print scored 0.71 as a face
            bottoms.append(y + h)
    return float(np.percentile(bottoms, 90)) if bottoms else None


def place(video, frames):
    fb = face_bottom(video, frames)
    if fb is None:
        return STYLE['baseline'], fb, 'no face found: captions at the standard height, check they sit right'
    want = int(fb + CHEST)
    if want < HIGHEST: return HIGHEST, fb, f'face is high in frame: captions held at y={HIGHEST}, check they read as chest height'
    if want > LOWEST: return LOWEST, fb, f'face is very low in frame: captions held at y={LOWEST}, check they clear the chin'
    return want, fb, ''


# ---------------- drawing ----------------
def draw(text, f, baseline):
    """Same routine render.py uses (and the Sideshift font fit measured): per-letter tracking, outline under fill."""
    tmp = ImageDraw.Draw(Image.new('L', (1, 1)))
    ws = [tmp.textlength(ch, font=f) for ch in text]
    tw = sum(ws) + STYLE['track'] * (len(text) - 1)
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for p in (0, 1):
        x = STYLE['cx'] - tw / 2
        for ch, w in zip(text, ws):
            if p == 0: d.text((x, baseline), ch, font=f, fill='black', stroke_width=STYLE['stroke'], stroke_fill='black', anchor='ls')
            else: d.text((x, baseline), ch, font=f, fill='white', anchor='ls')
            x += w + STYLE['track']
    return im


def track(cs, frames, baseline, outdir, f):
    """Caption images, plus a numbered sequence (one link per video frame) so frame n of the video gets image n exactly.
    (A concat list with durations drifts by a frame wherever the rounded durations add up wrong.)"""
    os.makedirs(outdir, exist_ok=True)
    blank = os.path.join(outdir, 'blank.png'); Image.new('RGBA', (W, H), (0, 0, 0, 0)).save(blank)
    seq = os.path.join(outdir, 'seq'); shutil.rmtree(seq, ignore_errors=True); os.makedirs(seq)
    per = [blank] * frames
    for i, c in enumerate(cs):
        p = os.path.join(outdir, f'{i:04d}.png'); draw(c['text'], f, baseline).save(p, compress_level=1)
        for n in range(c['in'], min(c['out'] + 1, frames)): per[n] = p
    for n, p in enumerate(per): os.symlink(p, os.path.join(seq, f'{n:05d}.png'))
    return os.path.join(seq, '%05d.png')


def srt(cs, path):
    ts = lambda fr: '%02d:%02d:%02d,%03d' % (fr // 108000, fr // 1800 % 60, fr // 30 % 60, round(fr % 30 * 1000 / 30))
    open(path, 'w').write(''.join(f"{i}\n{ts(c['in'])} --> {ts(c['out'] + 1)}\n{c['text']}\n\n" for i, c in enumerate(cs, 1)))


def apply_fixes(words, path, given):
    """Correct misheard words (brand names, ingredients): --fix="Woof's=Wuffes,crondoidin=chondroitin".
    Stored in caption_fixes.json next to the cut, so a recut keeps them. Case-insensitive, punctuation kept."""
    fixes = json.load(open(path)) if os.path.exists(path) else {}
    if given:
        fixes.update(dict(x.split('=', 1) for x in given.split(',') if '=' in x))
        json.dump(fixes, open(path, 'w'), indent=1)
    low = {k.lower(): v for k, v in fixes.items()}
    for w in words:
        m = re.match(r"^([\"'(]*)(.*?)([,.!?;:\"')]*)$", w['w'].strip())
        if m and m.group(2).lower() in low:
            w['w'] = (' ' if w['w'].startswith(' ') else '') + m.group(1) + low[m.group(2).lower()] + m.group(3)
    return words


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict((a[2:].split('=', 1) + [''])[:2] for a in sys.argv[1:] if a.startswith('--'))
    d = os.path.abspath(args[0]); P = lambda x: os.path.join(d, x)
    res = json.load(open(P('result.json'))); spec = json.load(open(P('cut.json')))
    frames = spec['frames']; f = font()
    if 'from-raw' in opt:       # quick: reuse the raw's transcript (the cut's 'small' model) instead of re-transcribing
        words = kept_words(json.load(open(P('chunks.json'))), spec)
    else:
        words = transcribe_cut(res['out'], P('caption_words.json'))
    cs = cues(apply_fixes(merge_split(words), P('caption_fixes.json'), opt.get('fix')), frames, f)
    if opt.get('baseline'): base, fb, note = int(opt['baseline']), None, ''
    else: base, fb, note = place(res['out'], frames)
    name = res['name']; out = P(f'{name}_captions.mp4')
    spec2 = dict(spec, caption_track=track(cs, frames, base, P('caption_frames'), f))
    json.dump(spec2, open(P('cut_captions.json'), 'w'))
    srt(cs, P(f'{name}.srt'))
    json.dump(dict(baseline=base, face_bottom=fb, note=note, cues=cs), open(P('captions.json'), 'w'), indent=1)
    if os.path.exists(spec['main']):     # from the raw: same single encode as the plain cut
        subprocess.run([sys.executable, '-I', os.path.join(HERE, 'render.py'), P('cut_captions.json'), out]
                       + (['--fast'] if 'fast' in opt else []), check=True, stdout=subprocess.DEVNULL)
    else:                                # raw already deleted: draw onto the finished cut (one more encode, crf 16)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', res['out'], '-framerate', '30', '-i', spec2['caption_track'],
                        '-filter_complex', '[0:v]settb=1/30,setpts=N[m];[1:v]format=rgba,settb=1/30,setpts=N[c];[m][c]overlay=0:0:eof_action=pass:format=auto[v]',
                        '-map', '[v]', '-map', '0:a', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-pix_fmt', 'yuv420p',
                        '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-c:a', 'copy',
                        '-movflags', '+faststart', out], check=True)
    print(f"{name}: {len(cs)} captions at y={base}{' (' + note + ')' if note else ''} → {out}")


if __name__ == '__main__':
    main()
