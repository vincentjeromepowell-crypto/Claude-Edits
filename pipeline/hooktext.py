"""Hook text (level 3): the on-screen text from the creator's own script or brief, never written here.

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

Styled rows (to copy a reference's look): split rows with " / " and start a row with {tags}:
    On-screen text: {big}You're gonna make / {big green}$90/hr / {small}(EASY EDITION)
    Hook text until: one to two hours a day          (or a time: 16s)
Tags: big (74 px), small (39 px), size=N, and a colour (green red yellow white black or #RRGGBB).
The words stay the script's, word for word; the tags only set the look. "until" holds the text on screen
until those words have been said (default: the end of the spoken hook).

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
REVEAL = re.compile(r'^\s*(?:[-*•]\s*)?\**\s*(?:on[\s-]*screen\s*text\s*|hook\s*text\s*|text\s*)?(?:reveal|appears?)\s*\**\s*[:：]\s*(.*)$', re.I)
INLINE = re.compile(r'\{[^}]*\}\s*')
LOOK = re.compile(r'^\s*(?:[-*•]\s*)?\**\s*(?:on[\s-]*screen\s*text|hook\s*text|text)\s*style\s*\**\s*[:：]\s*(.*)$', re.I)   # 'Hook text style: snapchat [y]'
UNTIL = re.compile(r'^\s*(?:[-*•]\s*)?\**\s*(?:on[\s-]*screen\s*text|hook\s*text|text|overlay)?\s*(?:hold|holds|stays?\s*(?:up|on)?)?\s*until\s*\**\s*[:：]\s*(.*)$', re.I)
SIZES = dict(big=74, small=39)                         # measured on the $90/hr reference (75 / 73 / 39 px)
COLORS = dict(green='#66F70F', red='#FF3B30', yellow='#FFE600', white='#FFFFFF', black='#000000',
              cream='#FCF0A0', teal='#7ACEDA')     # cream / teal: the @kuracreates "Please. Just. Post." reel
ROW_SPLIT = re.compile(r'\s+/\s+')
TAGS = re.compile(r'^\{([^}]*)\}\s*')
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


def parse(text, doc=''):
    """[{hook, text, script, doc}] from a script doc or brief. Works off the labels, not the layout."""
    items, cur, field = [], None, None
    lines = text.replace('\r', '').split('\n')
    for i, line in enumerate(lines):
        r = REVEAL.match(line)
        if r:
            if cur is not None: cur['reveal'] = reveal_kind(r.group(1))
            continue
        lk = LOOK.match(line)
        if lk:
            if cur is not None: cur['look'] = clean(lk.group(1)).lower()
            continue
        u = UNTIL.match(line)
        if u:
            if cur is not None: cur['until'] = clean(u.group(1))
            continue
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
                cur = dict(hook='', text=None, script='', doc=doc, until='', reveal=''); items.append(cur)
            if kind == 'text': cur['text'] = '' if val.lower() in NONE else val
            elif kind == 'hook': cur['hook'] = val
            else: cur['script'] = (cur['script'] + ' ' + val).strip()
            field = kind
    out = []
    for it in items:
        spoken = it['hook'] or first_sentence(it['script'])
        if len(words(spoken)) < 3: continue
        out.append(dict(hook=spoken, text=it['text'] or '', script=it['script'], doc=it['doc'],
                        has_text_line=it['text'] is not None, until=it.get('until', ''), reveal=it.get('reveal', ''),
                        look=it.get('look', '')))
    return out


def plain(text):
    """The on-screen words without style tags or row breaks."""
    return ' '.join(INLINE.sub('', r).strip() for r in ROW_SPLIT.split(text.strip()))


def reveal_kind(v):
    """'word' (each word as it's said), 'row' (each row as its first word is said) or '' (all at once)."""
    v = v.lower()
    return 'word' if 'word' in v else 'row' if ('row' in v or 'line' in v) else \
        '' if v.strip() in NONE or 'once' in v else ''


def color(t):
    t = t.lower()
    return COLORS.get(t) or (t.upper() if re.fullmatch(r'#[0-9a-f]{6}', t) else None)


def styled(text):
    return bool(ROW_SPLIT.search(text.strip()) or TAGS.match(text.strip()) or INLINE.search(text))


def styled_rows(text):
    """[(row text, {size, fill, fills?})] from 'tags + row / tags + row'. A colour tag in front of a word inside a row
    ('{white}YOU {teal}FILM.') colours that word only; st['fills'] then has one colour per word."""
    rows = []
    for r in ROW_SPLIT.split(text.strip()):
        st = dict(size=STYLE['size'], fill='#FFFFFF')
        m = TAGS.match(r)
        if m:
            r = r[m.end():]
            for t in re.split(r'[\s,]+', m.group(1).strip().lower()):
                if t in SIZES: st['size'] = SIZES[t]
                elif t.startswith('size='): st['size'] = int(t[5:])
                elif color(t): st['fill'] = color(t)
        if INLINE.search(r):
            ws, fills = [], []
            for tok in re.findall(r'(?:\{[^}]*\}\s*)?[^\s{]+', r):
                mm = TAGS.match(tok); c = st['fill']
                if mm:
                    c = next((color(t) for t in re.split(r'[\s,]+', mm.group(1).strip()) if color(t)), c)
                    tok = tok[mm.end():]
                ws.append(tok); fills.append(c)
            r = ' '.join(ws)
            if len(set(fills)) > 1: st['fills'] = fills
        if r.strip(): rows.append((r.strip(), st))
    return rows


def styled_title(text, f_in, f_out, top=TOP, cx=540, left=None):
    """Title spec with a size and colour per row, rows stacked from the reference's spacing:
    baseline gap = descent of the row above + a gap + cap height of this row (a smaller row gets more air).
    top: the first baseline for 64 px text; left: left-align every row at this x instead of centring on cx."""
    T = dict(STYLE, lines=[], **{'in': f_in, 'out': f_out})
    emo = EMOJI.findall(text)                    # an emoji is drawn as an image after the last row, as title() does
    text = EMOJI.sub('', text)                   # (the font has no emoji: it came out as a box, Arnold Dear Universe, Dec 2026)
    base, prev = None, None
    for t, st in styled_rows(text):
        z = st['size']
        if prev is None: base = top + round(0.16 * (z - STYLE['size']))     # 64 px → 275, 74 px → 285 (reference)
        else:
            gap = 0.08 * prev + (0.22 * prev if z < 0.7 * prev else 0)
            base = round(base + 0.27 * prev + gap + 0.72 * z)
        line = dict(text=t, cx=cx, baseline=base, size=z, fill=st['fill'], stroke=max(2, round(STYLE['stroke'] * z / 64)))
        if left is not None: line['left'] = left
        if st.get('fills'): line['fills'] = st['fills']
        if z < 0.7 * STYLE['size']: line['axes'] = [12, 100, 450, 0]
        T['lines'].append(line); prev = z
    ch = next((c for c in ''.join(emo) if ord(c) > 0x2000 and c not in '️‍'), None)
    if ch and T['lines']:
        from PIL import ImageFont, ImageDraw, Image
        last = T['lines'][-1]; z = last['size']
        f = ImageFont.truetype(FONT, z); f.set_variation_by_axes(last.get('axes', STYLE['axes']))
        tmp = ImageDraw.Draw(Image.new('L', (1, 1)))
        tw = sum(tmp.textlength(c, font=f) for c in last['text']) + STYLE['track'] * z / STYLE['size'] * (len(last['text']) - 1)
        ew, eh, gap = round(50 * z / 64), round(57 * z / 64), round(14 * z / 64)   # the Sideshift emoji, scaled to the row
        if 'left' in last: x = round(last['left'] + tw + gap)
        else: last['cx'] = round(last['cx'] - (ew + gap) / 2); x = round(last['cx'] + tw / 2 + gap)
        T['emoji'] = dict(char=ch, box=[x, last['baseline'] - round(52 * z / 64), ew, eh], stroke=2)
    return T


SNAP_FONT = '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf'


def snap_title(text, f_in, f_out, png, y=390):
    """Snapchat-caption look: white text, centred, on a full-width black bar at 65% opacity.
    Measured on the "I'm sorry since WHEN did Instagram get this update????" reel (720x1280, scaled to 1080):
    bar from y 387, 144 px tall for two rows, text 39 px, 45 px a row, rows at most ~900 px wide."""
    from PIL import ImageFont, ImageDraw, Image
    size, lead, pad, maxw = 39, 45, 27, 900
    f = ImageFont.truetype(SNAP_FONT, size); d = ImageDraw.Draw(Image.new('L', (1, 1)))
    rows, cur = [], ''
    for w in text.split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) > maxw and cur: rows.append(cur); cur = w
        else: cur = t
    rows.append(cur)
    h = 2 * pad + lead * len(rows)
    im = Image.new('RGBA', (1080, h), (0, 0, 0, 166)); dr = ImageDraw.Draw(im)
    for i, r in enumerate(rows): dr.text((540, pad + i * lead + lead / 2), r, font=f, fill='white', anchor='mm')
    im.save(png)
    return dict(STYLE, lines=[], png=png, png_x=0, png_y=y, **{'in': f_in, 'out': f_out})


def until_end(cw, after, until):
    """Output time (s) the text comes off for an 'until' value: '16s' / '16', or words said after the hook."""
    m = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*s?(?:ec(?:onds?)?)?\s*', until)
    if m: return float(m.group(1)), None
    want = words(until)
    if not want: return None, 'empty "until"'
    flat, owner = [], []
    for i, w in enumerate(cw[after + 1:], after + 1):
        ws = words(w['w']); flat += ws; owner += [i] * len(ws)
    best = (0, None)
    for j in range(len(flat)):
        sm = difflib.SequenceMatcher(None, want, flat[j:j + len(want) + 3], autojunk=False)
        bl = [b for b in sm.get_matching_blocks() if b.size]
        sc = sum(b.size for b in bl) / len(want)
        if bl and bl[0].a == 0 and bl[0].b == 0 and sc > best[0]: best = (sc, owner[j + bl[-1].b + bl[-1].size - 1])
        if best[0] == 1: break
    if best[0] < 0.6: return None, f'"until" words not found: {until}'
    return cw[best[1]]['e'], None


def reveal_frames(block, cw, kind='word'):
    """Frame each on-screen word appears: when it is said in the cut (cw: the cut's words with times), between the
    block's in and out frames. Words not said are spaced between their neighbours. The first word is up from the
    block's first frame (the cover frame never starts empty). kind 'row': a row appears with its first word."""
    toks, row_of = [], []
    for i, ln in enumerate(block['lines']):
        for w in ln['text'].split(): toks.append(w); row_of.append(i)
    if not toks: return []
    f_in, f_out = block['in'], block['out']
    A, own = [], []
    for i, t in enumerate(toks):
        for x in words(t): A.append(x); own.append(i)
    B, bt = [], []
    for w in cw:
        if w['s'] * FPS > f_out + 15: break
        if w['e'] * FPS < f_in - 15: continue
        for x in words(w['w']): B.append(x); bt.append(w['s'])
    at = [None] * len(toks)
    for blk in difflib.SequenceMatcher(None, A, B, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            i = own[blk.a + k]
            if at[i] is None: at[i] = round(bt[blk.b + k] * FPS)
    known = [i for i, v in enumerate(at) if v is not None]
    if not known:                                          # nothing said: spread over the first 60% of the time it's up
        step = max(1, round((f_out - f_in) * 0.6 / max(1, len(toks) - 1))) if len(toks) > 1 else 0
        at = [f_in + i * step for i in range(len(toks))]
    else:
        for i in range(len(toks)):
            if at[i] is not None: continue
            lo = max((j for j in known if j < i), default=None); hi = min((j for j in known if j > i), default=None)
            if lo is not None and hi is not None: at[i] = round(at[lo] + (at[hi] - at[lo]) * (i - lo) / (hi - lo))
            elif lo is not None: at[i] = at[lo] + 8 * (i - lo)
            else: at[i] = at[hi]
    at[0] = f_in; out = []
    for v in at: out.append(min(f_out, max(out[-1] if out else f_in, v)))
    if kind == 'row':
        first = {}
        for i, r in enumerate(row_of): first.setdefault(r, out[i])
        out = [first[r] for r in row_of]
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
                end, why = cw[last]['e'], ''
                if s.get('until'):
                    e2, why = until_end(cw, last, s['until'])
                    if e2: end = max(end, e2)
                seg = next((g for g in spec['segments'] if g['out_t'] <= end < g['out_t'] + g['dur']), None)
                if seg and seg['out_t'] + seg['dur'] - end <= 1.0: end = seg['out_t'] + seg['dur']   # leave on a cut
                else: end += 0.3
                f_out = min(spec['frames'] - 1, max(MIN_FRAMES, round(end * FPS)) - 1)
                if s.get('look', '').startswith('snap'):
                    y = re.findall(r'\d+', s['look']); spec['title'] = snap_title(s['text'], 0, f_out, P('hook_bar.png'), int(y[0]) if y else 390)
                else:
                    spec['title'] = styled_title(s['text'], 0, f_out) if styled(s['text']) else title(s['text'], 0, f_out)
                if s.get('reveal'):
                    spec['title']['reveal'] = reveal_frames(spec['title'], cw, s['reveal'])
                    info['reveal'] = s['reveal']
                info['text'] = plain(s['text']); info['until_s'] = round((f_out + 1) / FPS, 2); info['why'] = why
                if len(spec['title']['lines']) > 2 and not styled(s['text']): info['why'] = 'three lines: may reach the top of the head'
    json.dump(spec, open(P('cut.json'), 'w'))
    json.dump(dict(info, scripts=scripts), open(P('hook.json'), 'w'), indent=1)
    return info


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict((a[2:].split('=', 1) + [''])[:2] for a in sys.argv[1:] if a.startswith('--'))
    scripts = [s for p in args for s in parse(read_doc(p), os.path.basename(p))]
    if 'video' not in opt:
        for s in scripts: print(f"- hook: {s['hook']}\n  text: {s['text'] or '(none)'}"
                               + (f"\n  reveal: {s['reveal']}" if s.get('reveal') else ''))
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
