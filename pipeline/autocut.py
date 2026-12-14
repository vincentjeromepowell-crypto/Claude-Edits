"""Level-1 auto cut: drop dead space and bad takes, keep the last good take of every line.
in : chunk transcript (transcribe_chunks.py), audio wav
out: spec json for render.py (segments only) + a decision report."""
import sys, json, re, wave, difflib, numpy as np
CH, WAV, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
FPS = 30
LEAD, TAIL = 0.05, 0.12          # padding around speech (tuned to the reference editor)
MIN_DUR, MAX_WPS = 0.30, 12.0     # shorter / faster than this = noise or a hallucinated word
RETAKE_WINDOW = 25.0             # seconds to look ahead for a redo
SIM = 0.60                       # text similarity that counts as "same line"
FILLERS = {'um', 'uh', 'erm', 'hmm', 'like', 'so', 'yeah', 'no', 'okay', 'ok', 'and'}
NORM = {"gonna": "going to", "wanna": "want to", "we're": "you're"}

D = json.load(open(CH)); chunks = D['chunks']; W = D['words']
def norm(t):
    t = re.sub(r"[^a-z0-9' ]", ' ', t.lower())
    return ' '.join(NORM.get(x, x) for x in t.split())
items = []
for k, (s, e) in enumerate(chunks):
    ws = [w for w in W if w['chunk'] == k]
    txt = norm(' '.join(w['w'] for w in ws))
    if ws: s, e = max(s, ws[0]['s']), min(e, ws[-1]['e']) if ws[-1]['e'] > ws[0]['s'] else e
    items.append(dict(k=k, s=chunks[k][0], e=chunks[k][1], text=txt, n=len(txt.split()),
                      conf=float(np.mean([w['p'] for w in ws])) if ws else 0, keep=True, why='', words=ws))

STOP = {'a','an','the','and','so','but','or','to','of','in','on','for','it','it\'s','is','i','i\'m','you','you\'re','your',
        'this','that','not','no','yes','do','to','go','going','me','my','we','they','they\'re','just','are','be','with'}
def content(t): return [x for x in t.split() if x not in STOP]
def sim(a, b):
    """Same line said again? Word-level match, and the distinctive words must match too.
    Also true when a is the opening of b (a false start that was restarted)."""
    A, B = a.split(), b.split()
    ca, cb = content(a), content(b)
    if not ca: return 0
    full = difflib.SequenceMatcher(None, A, B).ratio()
    pre = max(difflib.SequenceMatcher(None, A, B[:len(A)]).ratio(),
              difflib.SequenceMatcher(None, a, b[:len(a)]).ratio()) if len(A) < len(B) else 0
    shared = sum(1 for x in ca if x in cb or any(difflib.SequenceMatcher(None, x, y).ratio() > .8 for y in cb)) / len(ca)
    return max(full, pre) if shared >= 0.6 else 0

for i, it in enumerate(items):
    d = it['e'] - it['s']
    if it['n'] == 0: it.update(keep=False, why='no words (breath/noise)'); continue
    if d < MIN_DUR or it['n'] / d > MAX_WPS: it.update(keep=False, why=f'too short to be a line ({d:.2f}s)'); continue
    if all(x in FILLERS for x in it['text'].split()): it.update(keep=False, why='filler only'); continue
for i, it in enumerate(items):
    if not it['keep']: continue
    for j in range(i + 1, len(items)):
        b = items[j]
        if b['s'] - it['e'] > RETAKE_WINDOW: break
        if not b['keep']: continue
        r = sim(it['text'], b['text'])
        if r >= SIM:
            it.update(keep=False, why=f'redone at {b["s"]:.1f}s (#{b["k"]}, match {r:.2f})')
            for m in items[i + 1:j]:   # everything between belongs to the abandoned take: last take wins
                if m['keep']: m.update(keep=False, why=f'part of abandoned take (redone from #{b["k"]})')
            break
        if j == i + 1 and it['n'] <= 5 and b['s'] - it['e'] < 4:   # short fragment right before a restart
            fa, fb = it['text'].split()[0], b['text'].split()[0]
            same_open = fa not in ('and', 'so', 'but') and fa[:4] == fb[:4] and it['conf'] < 0.85   # "that's how..." -> "that taught..."
            A, head = it['text'].split(), b['text'].split()[:7]          # fragment's last two words restart the next line:
            tail = ' '.join(A[-2:]) if len(A) >= 2 else ''              # "tell me exactly" -> "that taught me exactly what"
            pairs = [' '.join(head[q:q + 2]) for q in range(len(head) - 1)]
            rejoin = tail and content(tail) and any(difflib.SequenceMatcher(None, tail, x).ratio() > .8 for x in pairs)
            if same_open or rejoin:
                it.update(keep=False, why=f'false start of #{b["k"]} (' + (f'picks up again at "{tail}"' if rejoin else f'same opening, conf {it["conf"]:.2f}') + ')'); break

# snap edges to the quietest 10 ms within +-60 ms
wf = wave.open(WAV); sr = wf.getframerate(); a = np.frombuffer(wf.readframes(wf.getnframes()), np.int16).astype(np.float32)
def quiet(t):
    best, bt = 1e18, t
    for dt in np.arange(-0.06, 0.061, 0.01):
        i0 = int((t + dt) * sr); seg = a[max(0, i0):i0 + int(0.01 * sr)]
        if len(seg) and (v := float(np.mean(seg ** 2))) < best: best, bt = v, t + dt
    return bt
hop = int(0.01 * sr)
db = 20 * np.log10(np.sqrt(np.array([np.mean(a[i:i + hop] ** 2) for i in range(0, len(a) - hop, hop)])) / 32768 + 1e-9)
SOFT = D['noise_floor_db'] + 6                 # quiet word onsets/tails ("so if...") sit below the burst threshold
def widen(s, e):
    i = int(s * 100); j = int(e * 100)
    for _ in range(30):
        if i > 0 and db[i - 1] > SOFT: i -= 1
        else: break
    for _ in range(30):
        if j < len(db) - 1 and db[j + 1] > SOFT: j += 1
        else: break
    return i / 100, j / 100
# for it in items: it["s"], it["e"] = widen(it["s"], it["e"])   # tried: adds slack, matched the editor worse
EDGE_FILLERS = {'yeah', 'okay', 'ok', 'um', 'uh', 'erm', 'hmm'}
def wsim(x, y): return x == y or difflib.SequenceMatcher(None, x, y).ratio() >= 0.65   # you ~ you're
def clean_line(it):
    """Inside one kept line: drop restarted phrases ("you then you then you're then going" -> "you're then going",
    "he's going to be messaging you he's going to be messaging you throughout" -> one copy) and a stray
    "yeah/okay/um" at either end. Returns the spoken ranges to keep and notes for the report."""
    ws = it['words']; toks = [norm(w['w']) for w in ws]; notes = []
    lo, hi = 0, len(ws)                                  # trim edge fillers (only when real words remain)
    while hi - lo > 2 and toks[lo] in EDGE_FILLERS: notes.append(f'cut "{toks[lo]}" at start'); lo += 1
    while hi - lo > 2 and toks[hi - 1] in EDGE_FILLERS: notes.append(f'cut "{toks[hi - 1]}" at end'); hi -= 1
    keep = list(range(lo, hi)); changed = True
    while changed:                                       # earliest, longest immediate repeat first; repeat until clean
        changed = False
        for i in range(len(keep)):
            for L in range(min(8, (len(keep) - i) // 2), 0, -1):
                A = [toks[keep[i + q]] for q in range(L)]; B = [toks[keep[i + L + q]] for q in range(L)]
                if L == 1 and A[0] not in STOP: continue      # "very very", "no no" can be on purpose; "it's it's" can't
                if all(wsim(x, y) for x, y in zip(A, B)) and sum(x == y for x, y in zip(A, B)) * 2 >= L:
                    notes.append(f'cut restart "{" ".join(A)}"'); del keep[i:i + L]; changed = True; break
            if changed: break
    if not ws: return [(it['s'], it['e'])], notes
    rng = []; start = keep[0]
    for a_, b_ in zip(keep, keep[1:] + [None]):
        if b_ is None or b_ != a_ + 1:
            # burst edges where nothing was cut; word times (clamped inside the burst) only at real cut points
            rs = it['s'] if start == 0 else min(max(ws[start]['s'], it['s']), it['e'])
            re_ = it['e'] if a_ == len(ws) - 1 else max(min(ws[a_]['e'], it['e']), it['s'])
            rng.append((rs, re_))
            if b_ is not None: start = b_
    return rng, notes

segs = []
for it in items:
    if not it['keep']: continue
    rng, notes = clean_line(it)
    if notes: it['why'] = '; '.join(notes)
    for rs, re_ in rng:
        s = quiet(max(0, rs - LEAD)); e = quiet(re_ + TAIL)
        s = round(s * FPS) / FPS; e = round(e * FPS) / FPS
        if segs and s < segs[-1]['start'] + segs[-1]['dur']:        # padding overlapped the previous piece: join them
            segs[-1]['dur'] = round(e - segs[-1]['start'], 4); continue
        segs.append(dict(start=s, vstart=s, astart=s, dur=round(e - s, 4), text=it['text'], k=it['k']))
t = 0
for s in segs: s['out_t'] = round(t, 3); t += s['dur']
spec = dict(main=sys.argv[4] if len(sys.argv) > 4 else 'main/main.mov', frames=sum(round(s['dur'] * FPS) for s in segs),
            segments=segs, title=dict(lines=[]), captions=dict(cues=[]), images=[], stickers=[], videos=[])
json.dump(spec, open(OUT, 'w'), indent=1)
json.dump([{k: v for k, v in it.items() if k != 'words'} for it in items], open(OUT.replace('.json', '_report.json'), 'w'), indent=1)
for it in items:
    print(f"{'KEEP' if it['keep'] else 'drop'} #{it['k']:2d} {it['s']:6.2f}-{it['e']:6.2f} {it['text'][:60]:60s} {it['why']}")
print(f"\n{len(segs)} segments, {t:.2f}s")
