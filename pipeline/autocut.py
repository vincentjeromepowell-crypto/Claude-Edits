"""Level-1 auto cut: drop dead space and bad takes, keep the last good take of every line.
in : chunk transcript (transcribe_chunks.py), audio wav
out: spec json for render.py (segments only) + a decision report."""
import sys, json, re, wave, difflib, numpy as np
args = [x for x in sys.argv[1:] if not x.startswith('--')]
CH, WAV, OUT = args[0], args[1], args[2]
opt = dict(x[2:].split('=') for x in sys.argv[1:] if x.startswith('--') and '=' in x)
GAP = float(opt.get('gap', 0.10))   # longest silence left inside the edit (s); longer pauses are cut down to this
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
NUMW = {'one','two','three','four','five','six','seven','eight','nine','ten','eleven','twelve','twenty','thirty','forty','fifty','hundred','thousand'}
def nums(t): return {x for x in t.split() if any(c.isdigit() for c in x) or x in NUMW}
def sim(a, b):
    """Same line said again? Word-level match, and the distinctive words must match too.
    Also true when a is the opening of b (a false start that was restarted)."""
    A, B = a.split(), b.split()
    ca, cb = content(a), content(b)
    if not ca: return 0
    na, nb = nums(a), nums(b)
    if na and nb and not (na & nb) and len(A) >= 4: return 0   # parallel lines, not a retake: "golden at 3" / "and golden at 9"
    if len(A) == len(B) <= 4:   # short parallel lines in a list: "arnold make plan" / "arnold make food" (Caveman, Dec 2026)
        fz = lambda x, ys: any(x == y or difflib.SequenceMatcher(None, x, y).ratio() > .8 for y in ys)
        if [x for x in ca if not fz(x, cb)] and [y for y in cb if not fz(y, ca)]: return 0
    full = difflib.SequenceMatcher(None, A, B).ratio()
    same_first = difflib.SequenceMatcher(None, A[0], B[0]).ratio() >= 0.65 if A and B else False  # a false start opens the same way
    if not same_first and len(A) >= 4 and len(A) < len(B):   # first word misheard differently each take: "jogba can build" ~ "jobbot can build"
        same_first = difflib.SequenceMatcher(None, A[1:], B[1:len(A)]).ratio() >= 0.75
    pre = max(difflib.SequenceMatcher(None, A, B[:len(A)]).ratio(),
              difflib.SequenceMatcher(None, a, b[:len(a)]).ratio()) if len(A) < len(B) and same_first else 0
    shared = sum(1 for x in ca if x in cb or any(difflib.SequenceMatcher(None, x, y).ratio() > .8 for y in cb)) / len(ca)
    return max(full, pre) if shared >= 0.6 else 0

for i, it in enumerate(items):
    d = it['e'] - it['s']
    if it['n'] == 0: it.update(keep=False, why='no words (breath/noise)'); continue
    if d < MIN_DUR or it['n'] / d > MAX_WPS: it.update(keep=False, why=f'too short to be a line ({d:.2f}s)'); continue
    if all(x in FILLERS for x in it['text'].split()): it.update(keep=False, why='filler only'); continue
KEEP_TAKES = opt.get('keep-takes') == '1'   # script mode: keep every take; assemble.py picks takes by script position
for i, it in enumerate(items):
    if not it['keep'] or KEEP_TAKES: continue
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
            same_open = fa not in ('and', 'so', 'but', 'you', 'i', 'we', 'he', 'she', 'it', 'they') and fa[:4] == fb[:4] and it['conf'] < 0.85 and it['n'] < len(b['text'].split())   # a false start is shorter than the restart   # "that's how..." -> "that taught..."
            A, head = it['text'].split(), b['text'].split()[:7]          # fragment's last two words restart the next line:
            tail = ' '.join(A[-2:]) if len(A) >= 2 else ''              # "tell me exactly" -> "that taught me exactly what"
            pairs = [' '.join(head[q:q + 2]) for q in range(len(head) - 1)]
            rejoin = tail and content(tail) and any(difflib.SequenceMatcher(None, tail, x).ratio() > .8 for x in pairs)
            mumble = it['n'] <= 2 and it['conf'] < 0.5 and b['s'] - it['e'] < 1.0 and b['n'] >= 3   # a 1-2 word next line is a list being read ("plus chondroitin" / "msm")   # "bye gay" -> "i hate gatekeeping"
            cutoff = len(A) >= 3 and A[:-1] == b['text'].split()[:len(A) - 1] and len(b['text'].split()) > len(A)   # "and submit the roo-" -> "and submit the removal request"
            if same_open or rejoin or mumble or cutoff:
                it.update(keep=False, why=f'false start of #{b["k"]} (' + (f'picks up again at "{tail}"' if rejoin else f'cut off mid-word, restarted' if cutoff else f'same opening, conf {it["conf"]:.2f}' if same_open else f'mumbled, conf {it["conf"]:.2f}') + ')'); break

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

# ---- voice-level tightening -------------------------------------------------------------------------
# Loudness is judged against the speaker's own voice, not the room: a quiet mic makes breaths, sighs and
# mic handling look like speech when measured against the background (that was the batch-1 problem).
_sp = np.concatenate([db[int(w['s'] * 100):int(w['e'] * 100)] for w in W if w['p'] > 0.5 and w['e'] > w['s']] or [db])
speech = float(np.percentile(_sp, 75))                            # typical loudness of this speaker's words
VOICED = max(speech - 20, D['noise_floor_db'] + 8)                # under this = silence, breath, sigh, handling (and room noise)
PEAK = speech - 12                                                # a stretch that never gets this loud isn't words...
MIN_LOUD = 8                                                      # 80 ms
STATS = [] if 'stats' in opt else None
SOFT_WORD = speech - 18                                           # ...unless a word was heard there and it reaches this (soft last word)
P_LEAD, P_TAIL = GAP * 0.4, GAP * 0.6                             # what's left of a cut pause: 0.04 s + 0.06 s
def tighten(rs, re_, open_s, open_e):
    """Split one kept range into its voiced stretches; pauses longer than GAP shrink to GAP.
    open_s/open_e: this edge is a burst edge (not a restart cut), so it may follow the voice past the burst
    detector: soft onsets and word tails ("dropshippi-ng") fade out below it."""
    i0 = max(0, int((rs - (0.15 if open_s else 0)) * 100)); i1 = min(int((re_ + (0.30 if open_e else 0)) * 100) + 1, len(db))
    v = db[i0:i1] > VOICED; runs = []; i = 0
    while i < len(v):
        if v[i]:
            j = i
            while j < len(v) and v[j]: j += 1
            runs.append([i0 + i, i0 + j]); i = j
        else: i += 1
    groups = []
    for r in runs:                                   # pauses up to GAP stay (natural rhythm), longer ones are cut
        if groups and (r[0] - groups[-1][1]) / 100 <= GAP: groups[-1][1] = r[1]
        else: groups.append(list(r))
    out = []
    for g0, g1 in groups:
        pk = db[g0:g1].max()
        heard = any(w['p'] > 0.5 and w['s'] < g1 / 100 and w['e'] > g0 / 100 for w in W)
        anyword = any(w['s'] < g1 / 100 and w['e'] > g0 / 100 for w in W)
        loud = int((db[g0:g1] > PEAK).sum())                       # 10 ms frames near full voice level
        if STATS is not None: STATS.append((g0 / 100, g1 / 100, loud, round(float(pk - speech), 1), heard, anyword))
        if (g1 - g0) < 6 or pk < SOFT_WORD or (pk < PEAK and not heard): continue   # clicks, breaths, sighs, mic handling
        if not anyword: continue        # no word at all: chair creak, a bump, something set down
        if loud < MIN_LOUD and not heard: continue   # a knock/thud is loud for a few frames only; words stay loud
        if g1 / 100 <= rs or g0 / 100 >= re_: continue             # outside the line (only edges may extend)
        out.append((g0 / 100 - P_LEAD if open_s or g0 / 100 > rs else max(g0 / 100, rs),
                    g1 / 100 + P_TAIL if open_e or g1 / 100 < re_ else min(g1 / 100, re_)))
    return out

# ---- hidden restarts ----------------------------------------------------------------------------------
# A line restarted with no real pause ("so I'm gonna give you... so I'm gonna give you a step-by-step guide")
# is often heard as ONE copy: the transcriber stretches a word ("give", 58.36-59.54) over the pause between
# the two tries, so clean_line never sees the repeat. Tell-tale: a pause that tighten() cut out falls inside
# one word. Only then, each piece of that line is transcribed on its own, and an earlier piece whose words
# (or whose last words) the next piece starts over with is dropped (last take wins).
_model = None
def _hear(s, e, lo, hi):
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel('small', device='cpu', compute_type='int8')
    s, e = max(lo, s - 0.15), min(hi, e + 0.15)   # a bare 0.7 s piece is misheard; pad into silence, never into a neighbour
    x = a[int(s * sr):int(e * sr)] / 32768.0
    if sr != 16000: x = np.interp(np.arange(0, len(x), sr / 16000), np.arange(len(x)), x)
    sg, _ = _model.transcribe(x.astype(np.float32), language='en', word_timestamps=True, vad_filter=False,
                              condition_on_previous_text=False)
    return [(t, s + w.start, s + w.end) for g in sg for w in g.words for t in norm(w.word).split()]   # "gonna" = "going" "to"
def hidden_restarts(it, pieces):
    if len(pieces) < 2: return pieces, []
    gaps = [(p[1], q[0]) for p, q in zip(pieces, pieces[1:])]
    if not any(w['s'] < g0 and w['e'] > g1 for g0, g1 in gaps for w in it['words']): return pieces, []
    bnd = [0.0] + [(p[1] + q[0]) / 2 for p, q in zip(pieces, pieces[1:])] + [1e9]
    heard = [_hear(s, e, bnd[i], bnd[i + 1]) for i, (s, e) in enumerate(pieces)]
    out, notes = list(pieces), []
    for i in range(len(pieces) - 1):
        A, B = [w[0] for w in heard[i]], [w[0] for w in heard[i + 1]]
        for L in range(min(len(A), len(B), 10), 1, -1):          # longest tail of piece i that piece i+1 opens with
            if all(wsim(x, y) for x, y in zip(A[-L:], B[:L])) and sum(x == y for x, y in zip(A[-L:], B[:L])) * 4 >= L * 3:
                notes.append(f'cut hidden restart "{" ".join(A[-L:])}"')
                out[i] = None if L == len(A) else (pieces[i][0], heard[i][-L][1] - 0.02)
                break
        else:   # a short piece cut off mid-line, restarted from its start: "write the rig-" → "write the exact removal request"
            if out[i] and 3 <= len(A) <= 5 and len(B) > len(A) and A[:-1] == B[:len(A) - 1] and A[-1] != B[len(A) - 1]:
                notes.append(f'cut hidden false start "{" ".join(A)}"'); out[i] = None
    return [p for p in out if p], notes

segs = []; dropped_bits = 0.0
for it in items:
    if not it['keep']: continue
    rng, notes = clean_line(it)
    pieces = [p for rs, re_ in rng for p in tighten(rs, re_, abs(rs - it['s']) < 1e-6, abs(re_ - it['e']) < 1e-6)]
    if not pieces:                                   # nothing in the line sounds like sustained speech: a noise the
        it.update(keep=False, why=f'no real speech (noise heard as "{it["text"]}")'); continue   # transcriber made words for
    if 'no-hidden' not in sys.argv: pieces, more = hidden_restarts(it, pieces); notes += more
    if notes: it['why'] = '; '.join(notes)
    for rs, re_ in pieces:
        s = round(max(0, rs) * FPS) / FPS; e = round(re_ * FPS) / FPS
        if e - s < 2 / FPS: continue
        if segs and s < segs[-1]['start'] + segs[-1]['dur']:        # padding overlapped the previous piece: join them
            segs[-1]['dur'] = round(e - segs[-1]['start'], 4); continue
        segs.append(dict(start=s, vstart=s, astart=s, dur=round(e - s, 4), text=it['text'], k=it['k']))
# ---- moments kept whole (--keep=5-14,20.5-22): a spin wheel, a sound demo, a reveal with no talking ----------------
# The cutter only keeps speech, so a moment with no talking is dropped as dead space ("um" over the wheel's dings).
# Each range is kept whole, raw audio and all; speech pieces inside it are absorbed, pieces crossing its edges are
# trimmed to the edge. Ranges are in the raw's own seconds (batch.py translates them for joined raws).
KEEP = sorted((float(x.split('-')[0]), float(x.split('-')[1])) for x in opt.get('keep', '').split(',') if '-' in x)
for ks, ke in KEEP:
    ks, ke = round(ks * FPS) / FPS, round(ke * FPS) / FPS
    out = []
    for g in segs:
        gs, ge = g['start'], g['start'] + g['dur']
        if ge <= ks or gs >= ke: out.append(g); continue
        if gs < ks: out.append(dict(g, dur=round(ks - gs, 4)))
        if ge > ke: out.append(dict(g, start=ke, vstart=ke, astart=ke, dur=round(ge - ke, 4)))
    out.append(dict(start=ks, vstart=ks, astart=ks, dur=round(ke - ks, 4), text='[kept whole]', k=-1))
    segs = sorted((g for g in out if g['dur'] >= 2 / FPS), key=lambda g: g['start'])
    items.append(dict(k=-1, s=ks, e=ke, text='[kept whole: no talking]', n=0, conf=1.0, keep=True, why='--keep range', words=[]))
items.sort(key=lambda it: it['s'])
t = 0
for s in segs: s['out_t'] = round(t, 3); t += s['dur']
spec = dict(main=args[3] if len(args) > 3 else 'main/main.mov', frames=sum(round(s['dur'] * FPS) for s in segs),
            segments=segs, title=dict(lines=[]), captions=dict(cues=[]), images=[], stickers=[], videos=[])
json.dump(spec, open(OUT, 'w'), indent=1)
json.dump([{k: v for k, v in it.items() if k != 'words'} for it in items], open(OUT.replace('.json', '_report.json'), 'w'), indent=1)
for it in items:
    print(f"{'KEEP' if it['keep'] else 'drop'} #{it['k']:2d} {it['s']:6.2f}-{it['e']:6.2f} {it['text'][:60]:60s} {it['why']}")
if STATS is not None:
    json.dump(STATS, open(opt['stats'], 'w'))
print(f"\n{len(segs)} segments, {t:.2f}s  (voice {speech:.0f} dB, gap {GAP}s)")
