"""Script-matched assembly: hooks x body x CTAs from a folder of level-1 cut clips.

Usage:
  python3 -I pipeline/assemble.py CLIPS_DIR SCRIPT.json OUT_DIR [--only=H01,H02] [--overlay=hook|all|off]

CLIPS_DIR is a batch.py output folder (one sub-folder per raw clip, each with result.json,
cut.json and cut_report.json). File names are ignored: every kept line of every clip is matched
to the script by what was said.

SCRIPT.json:
  {"product": "MERACH",
   "body":  {"id": "BODY", "text": "... Now listen. [sprint] That's it. ..."},
   "hooks": [{"id": "H01", "text": "...", "overlay": "on-screen hook text"},
             {"id": "H08", "clone": true, "lines": [["LEFT", "..."], ["RIGHT", "..."]], "overlay": "..."}],
   "ctas":  [{"id": "CTA1", "text": "..."}]}
  A [direction] inside a text marks a deliberate non-speech moment (a sprint, a sound demo):
  the raw footage between the lines on either side of it is kept instead of being cut as dead space.

OUT_DIR gets units/<ID>.mp4 (each part rendered once), <PRODUCT>_<HOOK>_<CTA>.mp4 for every
combination, match.json (what was matched where) and review.html.
"""
import sys, os, re, json, glob, html, difflib, subprocess, time
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
args = [a for a in sys.argv[1:] if not a.startswith('--')]
opt = dict(a[2:].split('=', 1) for a in sys.argv[1:] if a.startswith('--') and '=' in a)
CLIPS, SCRIPT, OUT = args
ONLY = set(opt['only'].split(',')) if opt.get('only') else None
OVERLAY = opt.get('overlay', 'hook')          # hook: text while the hook plays; all: whole video; off
FPS = 30
MAX_DIRECTION_GAP = 8.0                       # longest raw stretch kept for a [direction]
FONT = '/usr/local/share/fonts/edit/TikTokSans-standard.ttf'
os.makedirs(os.path.join(OUT, 'units'), exist_ok=True)

NUM = {'0': 'zero', '1': 'one', '2': 'two', '3': 'three', '4': 'four', '5': 'five', '6': 'six', '7': 'seven',
       '8': 'eight', '9': 'nine', '10': 'ten', '20': 'twenty', '30': 'thirty'}
def words(t):
    t = re.sub(r'\[[^\]]*\]', ' ', t.lower()).replace('a.m.', 'am').replace('p.m.', 'pm')
    t = re.sub(r"[^a-z0-9' ]", ' ', t).replace("'", '')
    return [NUM.get(w, w) for w in t.split()]
def same(a, b):
    if a == b: return True
    if min(len(a), len(b)) < 4: return False
    pre = len(os.path.commonprefix([a, b]))
    return pre >= 4 and pre >= 0.75 * min(len(a), len(b)) or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8   # drive ~ driving

def align_hits(line, unit, lo=0):
    """Local alignment (Smith-Waterman) of a spoken line against unit[lo:]: the tightest stretch of the
    script that the line says, as (line idx, unit idx) pairs. Match +2, mismatch -1, a script word
    skipped -1, an extra spoken word -0.5 (people add words: "and listen to this" for "Now listen")."""
    n, m = len(line), len(unit) - lo
    if n <= 0 or m <= 0: return []
    H = [[0] * (m + 1) for _ in range(n + 1)]; best = (0, 0, 0)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            v = max(0, H[i - 1][j - 1] + (2 if same(line[i - 1], unit[lo + j - 1]) else -1), H[i - 1][j] - 0.5, H[i][j - 1] - 1)
            H[i][j] = v
            if v > best[0]: best = (v, i, j)
    _, i, j = best; hit = []
    while i > 0 and j > 0 and H[i][j] > 0:
        if same(line[i - 1], unit[lo + j - 1]) and H[i][j] == H[i - 1][j - 1] + 2: hit.append((i - 1, lo + j - 1)); i -= 1; j -= 1
        elif H[i][j] == H[i - 1][j] - 0.5: i -= 1
        elif H[i][j] == H[i][j - 1] - 1: j -= 1
        else: i -= 1; j -= 1
    return hit[::-1]

def align(line, unit):
    h = align_hits(line, unit)
    return (len(h), h[0][1], h[-1][1]) if h else (0, -1, -1)

# ---------- script units ----------
S = json.load(open(SCRIPT)); PRODUCT = S.get('product', 'VIDEO')
units = []
def add_unit(u, kind):
    text = u.get('text') or ' '.join(t for _, t in u['lines'])
    ws = words(text)
    dirs = []  # word index a direction sits before
    for m in re.finditer(r'\[[^\]]*\]', text): dirs.append(len(words(text[:m.start()])))
    units.append(dict(id=u['id'], kind=kind, text=text, w=ws, dirs=dirs, overlay=u.get('overlay', ''),
                      clone=u.get('clone', False), lines=u.get('lines')))
add_unit(S['body'], 'body')
for h in S['hooks']: add_unit(h, 'hook')
for c in S['ctas']: add_unit(c, 'cta')
U = {u['id']: u for u in units}

# ---------- clips: every take kept (script mode), with segments and word timings ----------
clips = []
for rp in sorted(glob.glob(os.path.join(CLIPS, '*', 'result.json'))):
    r = json.load(open(rp))
    if 'error' in r: continue
    d = os.path.dirname(rp); P = lambda f: os.path.join(d, f)
    if not os.path.exists(P('cut_script.json')) or os.path.getmtime(P('cut_script.json')) < os.path.getmtime(os.path.join(HERE, 'autocut.py')):
        subprocess.run(['python3', os.path.join(HERE, 'autocut.py'), P('chunks.json'), P('audio.wav'), P('cut_script.json'), r['raw'],
                        '--keep-takes=1'], check=True, stdout=subprocess.DEVNULL)
    spec = json.load(open(P('cut_script.json'))); rep = json.load(open(P('cut_script_report.json')))
    W = json.load(open(P('chunks.json')))['words']
    segs = {}
    for sg in spec['segments']: segs.setdefault(sg['k'], []).append(sg)
    lines = []
    for l in rep:
        if not (l['keep'] and l['k'] in segs): continue
        ws = [dict(w=x, s=w['s'], e=w['e']) for w in W if w['chunk'] == l['k'] for x in words(w['w'])]
        lines.append(dict(k=l['k'], s=l['s'], e=l['e'], text=l['text'], w=[x['w'] for x in ws] or words(l['text']), wt=ws, segs=segs[l['k']]))
    clips.append(dict(name=r['name'], raw=r['raw'], raw_dur=r['raw_dur'], lines=lines))

# label every kept line with the script part it belongs to
for c in clips:
    for l in c['lines']:
        best = ((0, 0), None); l['scores'] = {}
        for u in units:
            n = len(align_hits(l['w'], u['w']))
            key = (n / max(1, len(l['w'])), n)          # share of the line found in this part, then words found
            l['scores'][u['id']] = key[0]
            if n and key > best[0]: best = (key, u['id'])
        (l['score'], _), l['unit'] = best
        if l['score'] < 0.5: l['unit'] = None
    # a clip that is clearly one part (70%+ of its matched words) claims its off-script lines too:
    # ad-libs, reworded lines and lines that happen to resemble another part
    tally = {}
    for l in c['lines']:
        if l['unit']: tally[l['unit']] = tally.get(l['unit'], 0) + len(l['w'])
    c['part'] = None
    if tally:
        top = max(tally, key=tally.get)
        if tally[top] >= 0.7 * sum(tally.values()):
            c['part'] = top
            for l in c['lines']:
                if l['unit'] != top and (l['score'] < 0.7 or l['scores'][top] >= l['score']): l['unit'] = top; l['claimed'] = True

def pick_lines(clip_lines, uid):
    """Takes for one script part from one clip, in time order. Last take wins by script position:
    a line that restarts at or before an earlier line's start replaces it. A line that continues
    after the previous one is matched from there on, so a phrase said twice in the script
    ("This is how ... This is how ...") is not mistaken for a restart. A line with almost nothing in
    common with the script is an ad-lib: kept in place (and flagged); of two near-identical ad-libs
    the later one wins."""
    u = U[uid]; keep = []
    for l in clip_lines:
        if l['unit'] != uid: continue
        full = align_hits(l['w'], u['w'])
        keep = [k for k in keep if difflib.SequenceMatcher(None, k['w'], l['w']).ratio() < 0.6]   # said again: last take wins
        if len(full) < 0.3 * len(l['w']) or len(full) < min(2, len(l['w'])):   # ad-lib: little of it is script (one stray "I" doesn't count)
            pos = keep[-1]['b'] if keep else -1
            keep.append(dict(l, a=pos, b=pos, hits=[], adlib=True)); continue
        last = next((k for k in reversed(keep) if not k.get('adlib')), None)
        cont = align_hits(l['w'], u['w'], last['b'] + 1) if last and last['b'] + 1 < len(u['w']) else []
        hits = cont if cont and len(cont) >= len(full) else full
        l = dict(l, a=hits[0][1], b=hits[-1][1], hits=hits)
        while keep and l['a'] <= keep[-1]['a']: keep.pop()
        keep.append(l)
    while keep and keep[0].get('adlib'): keep.pop(0)                 # an ad-lib before the first line is warm-up
    return keep

def coverage(ls, u):
    got = {j for l in ls for _, j in l['hits']}
    return len(got) / max(1, len(u['w']))

# ---------- choose takes per unit ----------
match = {}
for u in units:
    cand = []
    for c in clips:
        if u['clone']:
            ls = [l for l in c['lines'] if l['unit'] == u['id']]
            if ls: cand.append((c, ls))
            continue
        ls = pick_lines(c['lines'], u['id'])
        if ls: cand.append((c, ls))
    if not cand: match[u['id']] = dict(missing=True); continue
    if u['clone']:
        # each clone side is its own clip; keep script order across clips
        side_lines = []
        for side, t in u['lines']:
            tw = words(t); best = None
            for c, ls in cand:
                for l in ls:
                    n, a, b = align(l['w'], tw)
                    sc = n / max(1, len(tw))
                    if sc >= 0.5 and (best is None or sc > best[0] or (sc == best[0] and l['s'] > best[2]['s'])): best = (sc, c, l)
            side_lines.append(dict(side=side, text=t, clip=best[1]['name'] if best else None,
                                   raw=best[1]['raw'] if best else None, line=best[2] if best else None))
        cov = sum(1 for x in side_lines if x['line']) / len(side_lines)
        match[u['id']] = dict(clone=True, parts=side_lines, coverage=cov,
                              clips=sorted({x['clip'] for x in side_lines if x['clip']}))
        continue
    scored = sorted(((coverage(ls, u), c['raw_dur'], c, ls) for c, ls in cand), key=lambda x: (x[0], x[1]))
    cov, _, c, ls = scored[-1]
    others = [(round(x[0], 2), x[2]['name']) for x in scored[:-1]]
    match[u['id']] = dict(clip=c['name'], raw=c['raw'], lines=ls, coverage=cov, also_in=others)

if '--dry' in sys.argv:                       # print the matching only, render nothing
    for uid, m in match.items():
        if m.get('missing'): print(f'{uid}: MISSING'); continue
        if m.get('clone'):
            print(f"{uid}: clone {m['coverage']:.2f}")
            for p in m['parts']: print(f"   {p['side']:5} {p['clip']}: {p['line']['text'] if p['line'] else '-'}")
            continue
        print(f"{uid}: {m['clip']} cov {m['coverage']:.2f} also {m['also_in']}")
        for l in m['lines']: print(f"   {l['s']:6.1f} [{l['a']}-{l['b']}] {'ADLIB ' if l.get('adlib') else ''}{l['text']}")
    for c in clips:
        for l in c['lines']:
            if not l['unit']: print('unmatched', c['name'], l['s'], l['text'])
    sys.exit()

# ---------- unit specs ----------
def overlay_lines(text, size=64, step=69, top=275, width=20):
    """Hook text in the measured title style: one line if it fits, else split where the lines come out most even."""
    ws = text.split()
    if len(text) <= width or len(ws) < 2: rows = [text]
    else:
        n = 2 if len(text) <= 2 * width else 3
        best = None
        def splits(k, start):
            if k == 1: yield [ws[start:]]; return
            for i in range(start + 1, len(ws) - k + 2):
                for rest in splits(k - 1, i): yield [ws[start:i]] + rest
        for sp in splits(n, 0):
            lens = [len(' '.join(x)) for x in sp]
            if best is None or max(lens) < best[0]: best = (max(lens), sp)
        rows = [' '.join(x) for x in best[1]]
    return [dict(text=t, cx=540, baseline=top + i * step) for i, t in enumerate(rows)]

def segments_for(u, ls):
    """Kept segments in order. At a [direction] the raw footage from the last word before it to the
    first word after it is kept whole (a sprint, a sound demo), up to MAX_DIRECTION_GAP."""
    segs = [dict(sg) for l in ls for sg in l['segs']]
    timed = [(j, l['wt'][i]) for l in ls if not l.get('adlib') for i, j in l['hits'] if i < len(l['wt'])]
    for p in u['dirs']:
        before = [w for j, w in timed if j < p]; after = [w for j, w in timed if j >= p]
        if not before or not after: continue
        t_end, t_start = before[-1]['e'], after[0]['s']
        if not 0 < t_start - t_end <= MAX_DIRECTION_GAP: continue
        i = max((n for n, sg in enumerate(segs) if sg['start'] <= t_end), default=None)
        j = min((n for n, sg in enumerate(segs) if sg['start'] + sg['dur'] >= t_start), default=None)
        if i is None or j is None or j <= i: continue
        a = segs[i]['start'] + segs[i]['dur']; b = segs[j]['start']
        if b - a < 1 / FPS: continue
        segs[i + 1:j] = [dict(start=a, vstart=a, astart=a, dur=round((b - a) * FPS) / FPS, k=-1, text='[direction]')]
    return segs

def render(raw, segs, out, overlay=''):
    frames = sum(round(s['dur'] * FPS) for s in segs)
    title = dict(lines=[], **{'in': 0, 'out': frames - 1})
    if overlay:
        title.update(font=FONT, size=64, track=-1, stroke=4, axes=[12, 100, 540, 0], dy=0, lines=overlay_lines(overlay))
    spec = dict(main=raw, frames=frames, segments=segs, title=title, captions=dict(cues=[]), images=[], stickers=[], videos=[])
    sp = out.replace('.mp4', '.json'); json.dump(spec, open(sp, 'w'), indent=1)
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'render.py'), sp, out, '--fast'], check=True, stdout=subprocess.DEVNULL)
    for ext in ('.fv.txt', '.fa.txt', '.wav'):
        if os.path.exists(out + ext): os.remove(out + ext)
    return frames / FPS

def person_side(raw):
    """'left' or 'right': the half of the frame with the most movement (the person; the tripod shot is static)."""
    cap = cv2.VideoCapture(raw); prev = None; mot = None; n = 0
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 300
    for k in range(12):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (k + 1) / 14)); ok, f = cap.read()
        if not ok: continue
        g = cv2.cvtColor(cv2.resize(f, (108, 192)), cv2.COLOR_BGR2GRAY).astype(np.float32)
        if prev is not None:
            d = np.abs(g - prev).sum(0); mot = d if mot is None else mot + d; n += 1
        prev = g
    cap.release()
    return 'left' if mot is not None and mot[:54].sum() > mot[54:].sum() else 'right'

def render_clone(m, out, overlay):
    """Two takes of the same locked-off shot, one person in each half: both halves on screen at once,
    the sound from whoever is talking. The listener's half plays that take's own footage from just
    after its previous line (or just before its next one)."""
    raws = sorted({p['raw'] for p in m['parts'] if p['raw']})
    side = {r: person_side(r) for r in raws}
    if len(raws) != 2 or side[raws[0]] == side[raws[1]]:
        raise RuntimeError(f'clone needs two takes with the person on opposite sides, got {side}')
    lines_of = {r: sorted([p['line'] for p in m['parts'] if p['raw'] == r], key=lambda l: l['s']) for r in raws}
    pieces = []
    for i, p in enumerate(m['parts']):
        if not p['line']: continue
        spk = p['raw']; oth = raws[1] if spk == raws[0] else raws[0]
        dur = sum(round(sg['dur'] * FPS) for sg in p['line']['segs']) / FPS
        done = [l for l in lines_of[oth] if l['e'] <= p['line']['s'] + 1e9 and any(q['line'] is l for q in m['parts'][:i])]
        t = done[-1]['e'] + 0.3 if done else max(0.0, lines_of[oth][0]['s'] - dur - 0.3)
        spec_segs = [dict(sg) for sg in p['line']['segs']]
        a_out = os.path.join(OUT, 'units', f"clone_{i}_spk.mp4"); b_out = os.path.join(OUT, 'units', f"clone_{i}_oth.mp4")
        render(spk, spec_segs, a_out, '')
        render(oth, [dict(start=t, vstart=t, astart=t, dur=dur, k=-1, text='[listening]')], b_out, '')
        left, right = (a_out, b_out) if side[spk] == 'left' else (b_out, a_out)
        po = os.path.join(OUT, 'units', f"clone_{i}.mp4")
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', left, '-i', right, '-filter_complex',
                        '[0:v]crop=540:1920:0:0[l];[1:v]crop=540:1920:540:0[r];[l][r]hstack[v]', '-map', '[v]',
                        '-map', '0:a' if left == a_out else '1:a', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
                        '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', po], check=True)
        pieces.append(po)
    joined = out.replace('.mp4', '_noov.mp4')
    concat(pieces, joined)
    if overlay:   # hook text over the whole clone hook
        n = round(float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', joined],
                                       capture_output=True, text=True).stdout) * FPS)
        render(joined, [dict(start=0, vstart=0, astart=0, dur=n / FPS, k=-1, text='clone')], out, overlay)
    else:
        os.replace(joined, out)

def concat(parts, out):
    lst = out + '.txt'
    open(lst, 'w').write(''.join(f"file '{os.path.abspath(p)}'\n" for p in parts))
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
                    '-movflags', '+faststart', out], check=True)
    os.remove(lst)

t0 = time.time()
unit_file = {}
for u in units:
    m = match[u['id']]
    if m.get('missing'): continue
    if ONLY and u['kind'] == 'hook' and u['id'] not in ONLY: continue
    ov = u['overlay'] if (OVERLAY != 'off' and u['kind'] == 'hook') else ''
    out = os.path.join(OUT, 'units', f"{u['id']}.mp4")
    if u['clone']:
        render_clone(m, out, ov)
    else:
        render(m['raw'], segments_for(u, m['lines']), out, ov)
    m['dur'] = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out],
                                    capture_output=True, text=True).stdout)
    unit_file[u['id']] = out
    print(f"unit {u['id']}: {m['dur']:.1f}s from {m.get('clip') or ', '.join(m['clips'])} (coverage {m['coverage']:.2f})", flush=True)

combos = []
body = unit_file.get(S['body']['id'])
for h in [u for u in units if u['kind'] == 'hook']:
    if h['id'] not in unit_file: continue
    for c in [u for u in units if u['kind'] == 'cta']:
        if c['id'] not in unit_file or not body: continue
        out = os.path.join(OUT, f"{PRODUCT}_{h['id']}_{c['id']}.mp4")
        concat([unit_file[h['id']], body, unit_file[c['id']]], out)
        combos.append(dict(file=os.path.basename(out), hook=h['id'], cta=c['id'],
                           dur=match[h['id']]['dur'] + match[S['body']['id']]['dur'] + match[c['id']]['dur']))
print(f"{len(combos)} combos in {time.time() - t0:.0f}s", flush=True)

# ---------- report ----------
def said(m):
    if m.get('clone'): return ' / '.join(f"{p['side']}: {p['line']['text'] if p['line'] else '(missing)'}" for p in m['parts'])
    return ' | '.join(('[ad-lib] ' if l.get('adlib') else '') + l['text'] for l in m['lines'])
used = set()
for uid, m in match.items():
    for l in m.get('lines', []): used.add((m['clip'], l['k']))
    for p in m.get('parts', []):
        if p['line']: used.add((p['clip'], p['line']['k']))
unmatched = [(c['name'], l['text']) for c in clips for l in c['lines'] if not l['unit'] and (c['name'], l['k']) not in used]
dropped = [(c['name'], l['text'], l['unit']) for c in clips for l in c['lines'] if l['unit'] and (c['name'], l['k']) not in used]
adlibs = [(m['clip'], l['text'], uid) for uid, m in match.items() for l in m.get('lines', []) if l.get('adlib')]
rep = dict(units={k: {kk: vv for kk, vv in v.items() if kk not in ('lines', 'parts')} | ({'said': said(v)} if not v.get('missing') else {})
                  for k, v in match.items()},
           combos=combos, unmatched_lines=unmatched, earlier_takes_dropped=dropped, adlibs_kept=adlibs)
json.dump(rep, open(os.path.join(OUT, 'match.json'), 'w'), indent=1, default=str)

E = html.escape
rows = []
for u in units:
    m = match[u['id']]
    if m.get('missing'):
        rows.append(f"<tr class=flag><td>{u['id']}</td><td colspan=3>⚑ <b>Not found in any clip.</b> Script: {E(u['text'])}</td></tr>"); continue
    flag = m['coverage'] < 0.85 or any(l.get('adlib') for l in m.get('lines', [])) or m.get('clone')
    src = m.get('clip') or ', '.join(m['clips'])
    rows.append(f"<tr class='{'flag' if flag else ''}'><td>{u['id']}</td><td>{E(u['text'])}<br><span class=said>said: {E(said(m))}</span></td>"
                f"<td>{E(src)}<br>{m.get('dur', 0):.1f}s</td><td>{m['coverage']:.0%}{' ⚑ check' if flag else ''}</td></tr>")
adl = ''.join(f"<li>{E(n)} ({E(u)}): “{E(t)}”</li>" for n, t, u in adlibs) or '<li>none</li>'
extra = ''.join(f"<li>{E(n)}: “{E(t)}”</li>" for n, t in unmatched) or '<li>none</li>'
prev = ''.join(f"<li>{E(n)} ({E(u)}): “{E(t)}”</li>" for n, t, u in dropped) or '<li>none</li>'
combo_rows = ''.join(f"<tr><td><a href='{E(c['file'])}'>{E(c['file'])}</a></td><td>{c['dur']:.1f}s</td></tr>" for c in combos)
open(os.path.join(OUT, 'review.html'), 'w').write(f"""<!doctype html><meta charset=utf-8><title>{E(PRODUCT)} assembly</title>
<style>body{{font:15px/1.45 system-ui,sans-serif;max-width:1000px;margin:24px auto;padding:0 16px;color:#1d1d1f}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #e5e5e5;padding:6px 8px;vertical-align:top;text-align:left}}
tr.flag{{background:#fff6e0}}.said{{color:#666;font-size:13px}}h2{{margin-top:32px}}</style>
<h1>{E(PRODUCT)}: {len(combos)} videos</h1>
<p>Each script part was found by what was said, not by file name. Rows marked ⚑ need a look.</p>
<h2>Script parts</h2><table><tr><th>Part</th><th>Script / what was said</th><th>Clip</th><th>Coverage</th></tr>{''.join(rows)}</table>
<h2>Ad-libs kept (said between script lines, not in the script)</h2><ul>{adl}</ul>
<h2>Lines that matched no script part (left out)</h2><ul>{extra}</ul>
<h2>Takes not used (an earlier take, or a weaker copy in another clip)</h2><ul>{prev}</ul>
<h2>Videos</h2><table>{combo_rows}</table>""")
print('review:', os.path.join(OUT, 'review.html'))
