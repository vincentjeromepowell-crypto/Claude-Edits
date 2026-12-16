"""Hook text (level 3): the on-screen text from Vincent's own script or brief, never written here.

Script docs sit in the campaign's 1-Drafts folder (the script skills save them there). Each script gives a
spoken hook and its on-screen text:

    Hook: "I stopped buying vitamins after I found this"
    On-screen text: the only supplement I still buy 💊
    Script: ...

or, from the TikTok Shop hook matrix, one line per hook:  Hook: <spoken> | On-screen text: <overlay> | [action]

A finished cut is matched to the script whose spoken hook it opens with (by the words said, so file names and
order don't matter). Its on-screen text, word for word, is drawn in the measured Sideshift title style
(TikTok Sans 64 px, two lines from y = 275, emoji after the last line) until the end of the spoken hook.
No match, no script doc, or "On-screen text: none": no hook text.

  python3 -I pipeline/hooktext.py SCRIPT.txt [SCRIPT.txt ...]                  # show what a doc parses to
  python3 -I pipeline/hooktext.py SCRIPT.txt ... --video=output/<batch>/<video> # match a cut, don't render
"""
import sys, os, re, json, difflib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
FPS = 30
FONT = '/usr/local/share/fonts/edit/TikTokSans-standard.ttf'
STYLE = dict(font=FONT, size=64, track=-1, stroke=4, axes=[12, 100, 540, 0], dy=0)
TOP, STEP, WIDTH = 275, 69, 20            # baselines 275 / 344; ~20 characters a line (Sideshift)
MIN_SCORE = 0.6                           # share of the hook's words found, in order, at the start of the cut
MIN_FRAMES = 45                           # on screen at least 1.5 s

TEXT_LABEL = r'on[\s-]*screen(?:\s*text)?|text\s*(?:overlay|hook|on\s*screen)|overlay(?:\s*text)?|ost|title\s*card'
HOOK_LABEL = r'(?:spoken\s*|verbal\s*|vo\s*)?hook(?:\s*line)?(?:\s*\(spoken\))?|vo'
SCRIPT_LABEL = r'script|body|full\s*script'
LINE = re.compile(r'^\s*(?:#+\s*)?(?:\d+[.)]\s*)?(?:[-*•]\s*)?\**\s*(' + TEXT_LABEL + '|' + HOOK_LABEL + '|' + SCRIPT_LABEL
                  + r')\s*\**\s*(?:\d+\s*)?[:：–-]\s*\**\s*(.*)$', re.I)
NONE = {'', 'none', 'n/a', 'na', '-', '—', 'no', 'no text', 'none (trybe default)'}
EMOJI = re.compile('[\U0001F000-\U0001FAFF☀-➿️‍⭐⬆↔-⇿]+')


def clean(v):
    v = re.sub(r'\[[^\]]*\]', '', v).strip().strip('*').strip()          # [action cues] aren't on-screen text
    if len(v) >= 2 and v[0] in '"“\'‘' and v[-1] in '"”\'’': v = v[1:-1].strip()
    return v


def read_doc(path):
    """Text of a saved script doc: plain text, or a connector result ({"content": ...})."""
    raw = open(path, encoding='utf-8', errors='replace').read()
    try:
        d = json.loads(raw)
        if isinstance(d, dict):
            for k in ('content', 'text', 'body'):
                if isinstance(d.get(k), str): return d[k]
    except ValueError:
        pass
    return raw


def from_overlay_doc(text):
    """script-overlay-format docs have no Hook:/Script: labels: each script starts with a "First frame:" line
    that carries `hook text: "..."`, then the spoken lines as quoted bullets with `[TAGS]` inline.
    Rewrite them into the labelled form parse() reads; other docs pass through unchanged."""
    if not re.search(r'^\s*[-*•]?\s*\**first frame\**\s*:', text, re.I | re.M): return text
    out, spoken = [], None
    for line in text.replace('\r', '').split('\n'):
        if re.match(r'^\s*[-*•]?\s*\**first frame\**\s*:', line, re.I):
            m = re.search(r'hook text\s*:\s*(.+?)\s*(?:·|$)', line, re.I)
            out.append('On-screen text: ' + (m.group(1) if m else 'none')); spoken = []
            continue
        if spoken is not None:
            q = re.match(r'^\s*[-*•]\s*(?:`?\[OFF\]`?\s*)?(?:\([^)]*\)\s*)?["“](.+)["”]\s*$', line)
            if q and not re.match(r'^\s*[-*•]\s*alt\b', line, re.I):
                said = re.sub(r'\s+', ' ', re.sub(r'`?\[[^\]]*\]`?', ' ', q.group(1))).strip()
                out += [f'Hook: {said}', f'Script: {said}'] if not spoken else [f'  {said}']   # first spoken line is the hook
                spoken.append(said); continue
            continue          # inside a script only its spoken lines count (not alts, directions, captions, later sections)
        out.append(line)
    return '\n'.join(out)


def parse(text, doc=''):
    """[{hook, text, script, doc}] from a script doc or brief. Works off the labels, not the layout."""
    items, cur, field = [], None, None
    lines = from_overlay_doc(text).replace('\r', '').split('\n')
    for i, line in enumerate(lines):
        for part in (line.split('|') if '|' in line else [line]):
            m = LINE.match(part)
            if not m:
                if cur is not None and field == 'script' and part.strip(): cur['script'] += ' ' + part.strip()
                elif cur is not None and field in ('hook', 'text') and not cur[field] and part.strip():
                    cur[field] = clean(part)                                   # label alone, value on the next line
                continue
            label, val = m.group(1).lower(), clean(m.group(2))
            kind = 'text' if re.fullmatch(TEXT_LABEL, label, re.I) else 'hook' if re.fullmatch(HOOK_LABEL, label, re.I) else 'script'
            if cur is None or (kind == 'hook' and cur['hook']) or (kind == 'text' and cur['text'] is not None) \
                    or (kind == 'script' and cur['script']):          # each label once per script; a repeat starts the next
                cur = dict(hook='', text=None, script='', doc=doc); items.append(cur)
            if kind == 'text': cur['text'] = '' if val.lower() in NONE or val.lower().startswith('none') else val
            elif kind == 'hook': cur['hook'] = val
            else: cur['script'] = (cur['script'] + ' ' + val).strip()
            field = kind
    out = []
    for it in items:
        spoken = it['hook'] or first_sentence(it['script'])
        if len(words(spoken)) < 3: continue
        out.append(dict(hook=spoken, text=it['text'] or '', script=it['script'], doc=it['doc'],
                        has_text_line=it['text'] is not None))
    return out


def first_sentence(s):
    return re.split(r'(?<=[.!?])\s', s.strip(), maxsplit=1)[0] if s else ''


def words(s):
    from captions import spell
    out = []
    for t in re.findall(r"[\w$%'.,]+", s.lower()):
        t = t.strip(".,'")
        if not t: continue
        if re.search(r'\d', t): out += re.findall(r"[a-z']+", spell(t).lower())
        else: out.append(t.replace("'", ''))
    return [w for w in out if w]


def match(cut_words, scripts):
    """Best script for a cut: (script, score, index of the last hook word in cut_words) or (None, best score, None)."""
    said = [words(w['w']) for w in cut_words]
    flat, owner = [], []
    for i, ws in enumerate(said):
        flat += ws; owner += [i] * len(ws)
    best = (None, 0.0, None, 0.0)
    for s in scripts:
        h = words(s['hook'])
        head = flat[:len(h) + 6]
        sm = difflib.SequenceMatcher(None, h, head, autojunk=False)
        blocks = [b for b in sm.get_matching_blocks() if b.size]
        score = sum(b.size for b in blocks) / len(h)
        if not blocks or blocks[0].b > 4: continue                              # must open the video
        body = words(s['hook'] + ' ' + s['script'])[:40]
        tie = difflib.SequenceMatcher(None, body, flat[:len(body) + 6], autojunk=False).ratio()
        if (score, tie) > (best[1], best[3]):
            last = blocks[-1].b + blocks[-1].size - 1
            best = (s, score, owner[last], tie)
    s, score, last, _ = best
    return (s, score, last) if s and score >= MIN_SCORE else (None, score, None)


def lines_for(text, extra=0):
    """Title rows: one if it fits, else split where the rows come out most even (as in assemble.py).
    extra: characters' worth of room after the last row (the emoji)."""
    ws = text.split()
    if len(text) + extra <= WIDTH or len(ws) < 2: rows = [text]
    else:
        n = 2 if len(text) + extra <= 2 * WIDTH else 3
        def splits(k, start):
            if k == 1: yield [ws[start:]]; return
            for i in range(start + 1, len(ws) - k + 2):
                for rest in splits(k - 1, i): yield [ws[start:i]] + rest
        rows = [' '.join(x) for x in min(splits(n, 0), key=lambda sp: max(len(' '.join(x)) + (extra if x is sp[-1] else 0) for x in sp))]
    return rows


def title(text, f_in, f_out):
    """render.py title spec for the on-screen text, emoji drawn after the last row like the Sideshift title."""
    from PIL import ImageFont, ImageDraw, Image
    emo = EMOJI.findall(text)
    plain = re.sub(r'\s+', ' ', EMOJI.sub(' ', text)).strip()
    rows = lines_for(plain, 3 if emo else 0) if plain else []
    T = dict(STYLE, lines=[], **{'in': f_in, 'out': f_out})
    f = ImageFont.truetype(FONT, STYLE['size']); f.set_variation_by_axes(STYLE['axes'])
    tmp = ImageDraw.Draw(Image.new('L', (1, 1)))
    width = lambda t: sum(tmp.textlength(c, font=f) for c in t) + STYLE['track'] * (len(t) - 1)
    for i, t in enumerate(rows): T['lines'].append(dict(text=t, cx=540, baseline=TOP + i * STEP))
    if emo:
        ch = next((c for c in emo[0] if ord(c) > 0x2000 and c not in '️‍'), None)
        if ch:
            ew, eh, gap = 50, 57, 14                                            # Sideshift: 💰 50x57, ~14 px after the text
            if rows:
                last = T['lines'][-1]; tw = width(last['text'])
                last['cx'] = round(540 - (ew + gap) / 2); x = round(last['cx'] + tw / 2 + gap); base = last['baseline']
            else:
                x, base = 540 - ew // 2, TOP
            T['emoji'] = dict(char=ch, box=[x, base - 52, ew, eh], stroke=2)
    return T


def apply(d, scripts):
    """Match the cut in folder d (cut.json + chunks.json, before rendering) and put its hook text in cut.json.
    Returns what was decided: {text, hook, doc, score, why}."""
    from captions import kept_words
    P = lambda x: os.path.join(d, x)
    spec = json.load(open(P('cut.json')))
    spec['title'] = dict(lines=[])
    info = dict(text='', hook='', doc='', score=0.0, why='')
    if not scripts:
        info['why'] = 'no script doc in the folder'
    else:
        cw = kept_words(json.load(open(P('chunks.json'))), spec)
        s, score, last = match(cw, scripts)
        info['score'] = round(score, 2)
        if s is None:
            info['why'] = 'no script matched'
        else:
            info.update(hook=s['hook'], doc=s['doc'])
            if not s['text']:
                info['why'] = 'script has no on-screen text' if not s['has_text_line'] else 'script says none'
            else:
                end = cw[last]['e']
                seg = next((g for g in spec['segments'] if g['out_t'] <= end < g['out_t'] + g['dur']), None)
                if seg and seg['out_t'] + seg['dur'] - end <= 1.0: end = seg['out_t'] + seg['dur']   # leave on a cut
                else: end += 0.3
                f_out = min(spec['frames'] - 1, max(MIN_FRAMES, round(end * FPS)) - 1)
                spec['title'] = title(s['text'], 0, f_out)
                info['text'] = s['text']
                if len(spec['title']['lines']) > 2: info['why'] = 'three lines: may reach the top of the head'
    json.dump(spec, open(P('cut.json'), 'w'))
    json.dump(dict(info, scripts=scripts), open(P('hook.json'), 'w'), indent=1)
    return info


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict((a[2:].split('=', 1) + [''])[:2] for a in sys.argv[1:] if a.startswith('--'))
    scripts = [s for p in args for s in parse(read_doc(p), os.path.basename(p))]
    if 'video' not in opt:
        for s in scripts: print(f"- hook: {s['hook']}\n  text: {s['text'] or '(none)'}")
        print(f'{len(scripts)} scripts'); return
    from captions import kept_words
    d = opt['video']
    cw = kept_words(json.load(open(os.path.join(d, 'chunks.json'))), json.load(open(os.path.join(d, 'cut.json'))))
    s, score, last = match(cw, scripts)
    print('opens with:', ' '.join(w['w'] for w in cw[:15]))
    print(f'match {score:.2f}:', (s['hook'] + '  →  ' + (s['text'] or '(no text)')) if s else 'none',
          f"(hook ends {cw[last]['e']:.2f}s)" if s else '')


if __name__ == '__main__':
    main()
