"""Level-1 batch: dead space + best take for many raw videos, plus one review page.

Usage:
  python3 -I pipeline/batch.py OUTDIR SOURCE [SOURCE ...] [--jobs N] [--slow]
  python3 -I pipeline/batch.py OUTDIR --list sources.txt
  python3 -I pipeline/batch.py OUTDIR --recut          # after a rule change: re-cut every finished video
  add --captions to also make <name>_captions.mp4 (pipeline/captions.py)

A SOURCE is a local video file, a Google Drive file link, or a bare Drive file id.
Drive files must be shared "anyone with the link".

Per video, OUTDIR/<name>/ gets: raw video (Drive only), audio.wav, chunks.json, cut.json,
cut_report.json, and the edit <name>_cut.mp4.  OUTDIR/review.html lists every decision.
Videos already finished are skipped, so a rerun resumes a stopped batch.

--jobs N runs N videos at once. One video already keeps ~3 of 4 cores busy, so on one machine
--jobs 2 only helps by overlapping one video's transcription with another's render.
"""
import sys, os, re, json, html, time, subprocess, argparse, concurrent.futures as cf

HERE = os.path.dirname(os.path.abspath(__file__))
PY = [sys.executable, '-I']
sys.path.insert(0, HERE)
import hooktext
import overlays
import greenscreen


def drive_id(s):
    m = re.search(r'/d/([A-Za-z0-9_-]{20,})', s) or re.search(r'[?&]id=([A-Za-z0-9_-]{20,})', s)
    if m: return m.group(1)
    return s if re.fullmatch(r'[A-Za-z0-9_-]{25,}', s) else None


def download(fid, outdir):
    """Download a link-shared Drive file; returns its local path (named as in Drive)."""
    os.makedirs(outdir, exist_ok=True)
    tmp, hdr = os.path.join(outdir, '.download'), os.path.join(outdir, '.headers')
    url = f'https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t'
    for attempt in range(4):
        r = subprocess.run(['curl', '-sSL', '-o', tmp, '-D', hdr, '-w', '%{http_code}', url], capture_output=True, text=True)
        code = r.stdout.strip()[-3:]
        if r.returncode == 0 and code == '200': break
        if code in ('403', '404'): raise RuntimeError(f'Drive says {code}: wrong link, or the file is not shared by link')
        time.sleep(2 ** attempt)
    else:
        raise RuntimeError('download failed')
    h = open(hdr, errors='ignore').read()
    if 'text/html' in h.lower():
        raise RuntimeError('Drive returned a sign-in page: share the file as "anyone with the link"')
    m = re.findall(r'filename\*?=(?:UTF-8\'\')?"?([^";\r\n]+)', h)
    name = os.path.basename(m[-1]) if m else f'{fid}.mov'
    dst = os.path.join(outdir, name)
    os.replace(tmp, dst); os.remove(hdr)
    return dst


def parse_source(src):
    """'[Name=]part+part+...', each part a Drive link/id or a file, optionally with '[keep=5-14;20-22]'
    (seconds in that part to keep whole). Returns (name or None, [(part, [(s, e), ...])]), or None for a plain source."""
    m = re.fullmatch(r'\s*(?:([A-Za-z0-9_-]+)=)?(.+?)\s*', src)
    name, body = m.group(1), m.group(2)
    if name is None and '+' not in body and '[' not in body: return None
    parts = []
    for p in body.split('+'):
        k = re.fullmatch(r'\s*(.+?)\s*(?:\[\s*keep\s*=\s*([0-9.;,\s-]+)\])?\s*', p)
        rngs = [tuple(float(x) for x in r.split('-')) for r in re.split(r'[;,]', k.group(2) or '') if '-' in r]
        parts.append((k.group(1), rngs))
    return name, parts


def join(files, out):
    """Normalize each file to 1080x1920 30 fps (rotation applied, filled and centre-cropped), stereo 48 kHz, and join
    them in order into one raw. Returns each part's length in the joined file."""
    cmd, fl, cat = ['ffmpeg', '-v', 'error', '-y'], [], ''
    for i, f in enumerate(files):
        cmd += ['-i', f]
        fl.append(f'[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p[v{i}]')
        fl.append(f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}]'); cat += f'[v{i}][a{i}]'
    fl.append(f'{cat}concat=n={len(files)}:v=1:a=1[v][a]')
    subprocess.run(cmd + ['-filter_complex', ';'.join(fl), '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-crf', '16',
                          '-preset', 'fast', '-c:a', 'aac', '-b:a', '192k', out], check=True)
    lens = []   # each part as it lands in the join: video frames at 30 fps (concat follows the video)
    for f in files:
        d = float(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'format=duration',
                                  '-of', 'csv=p=0', f], capture_output=True, text=True).stdout)
        lens.append(round(d * 30) / 30)
    return lens


def fetch_group(src, OUT):
    """A joined source: download/locate each part, join them, translate keep ranges. Returns (dir, raw, keep)."""
    name, parts = parse_source(src)
    files = []
    for p, _ in parts:
        if os.path.exists(p): files.append(os.path.abspath(p)); continue
        fid = drive_id(p)
        if fid is None: raise RuntimeError(f'not a file or a Drive link: {p}')
        pdir = os.path.join(OUT, '_parts', fid)
        got = [f for f in os.listdir(pdir) if not f.startswith('.')] if os.path.isdir(pdir) else []
        files.append(os.path.join(pdir, got[0]) if got else download(fid, pdir))
    name = name or (slug(files[0]) + ('_joined' if len(files) > 1 else ''))
    d = os.path.join(OUT, name); os.makedirs(d, exist_ok=True)
    if len(files) == 1:
        raw, offs = files[0], [0.0]
    else:
        raw = os.path.join(d, f'{name}_joined.mp4')
        meta = os.path.join(d, 'joined.json')
        if not (os.path.exists(raw) and os.path.exists(meta) and json.load(open(meta))['files'] == files):
            lens = join(files, raw); json.dump(dict(files=files, lens=lens), open(meta, 'w'), indent=1)
        lens = json.load(open(meta))['lens']; offs = [sum(lens[:i]) for i in range(len(lens))]
    keep = [(round(o + a, 3), round(o + b, 3)) for o, (_, rs) in zip(offs, parts) for a, b in rs]
    return d, name, raw, keep


def slug(path):
    return re.sub(r'[^A-Za-z0-9_-]+', '_', os.path.splitext(os.path.basename(path))[0]).strip('_') or 'video'


def run(cmd, log):
    with open(log, 'a') as f:
        f.write('$ ' + ' '.join(cmd) + '\n'); f.flush()
        subprocess.run(cmd, check=True, stdout=f, stderr=subprocess.STDOUT)


def add_captions(res, fast):
    """Captioned copy of the cut (captions.py): <name>_captions.mp4 next to <name>_cut.mp4."""
    d = os.path.dirname(res['out']); P = lambda f: os.path.join(d, f)
    keep = []      # cutaways over the face fool the face check: with overlays, keep the caption line placed before them
    if json.load(open(P('cut.json'))).get('overlays') and os.path.exists(P('captions.json')):
        keep = [f"--baseline={json.load(open(P('captions.json')))['baseline']}"]
    if os.path.exists(P('greenscreen.json')):   # a moved, resized cut-out: the plan's fixed caption line
        keep = [f"--baseline={json.load(open(P('greenscreen.json')))['captions_y']}"]
    run(PY + [os.path.join(HERE, 'captions.py'), d] + keep + (['--fast'] if fast else []), P('log.txt'))
    c = json.load(open(os.path.join(d, 'captions.json')))
    res.update(out_captions=os.path.join(d, f"{res['name']}_captions.mp4"), caption_note=c['note'], caption_y=c['baseline'])
    json.dump(res, open(os.path.join(d, 'result.json'), 'w'), indent=1)
    return res


def keep_arg(keep):
    return ['--keep=' + ','.join(f'{a}-{b}' for a, b in keep)] if keep else []


def recut(res, fast, scripts=None):
    """Re-run only the cut and render (after a rule change), reusing the stored download and transcript.
    scripts: script docs given on this run; they replace the stored ones (hook.json), so --recut --scripts
    adds hook text to a video first cut without it."""
    d = os.path.dirname(res['out']); P = lambda f: os.path.join(d, f); log = P('log.txt'); t0 = time.time()
    run(['python3', os.path.join(HERE, 'autocut.py'), P('chunks.json'), P('audio.wav'), P('cut.json'), res['raw']] + keep_arg(res.get('keep')), log)
    if scripts is not None:               # scripts given on this run win over the stored ones
        res['hook'] = hooktext.apply(d, scripts)
    elif os.path.exists(P('hook.json')):  # the cut changed: match the hook text again
        res['hook'] = hooktext.apply(d, json.load(open(P('hook.json')))['scripts'])
    if os.path.exists(P('overlays.json')):  # the cut changed: place the overlays again, from the raw's words
        if os.path.exists(P('caption_words.json')): os.remove(P('caption_words.json'))   # stale: the cut changed
        res['overlays'] = overlays.apply(d, json.load(open(P('overlays.json')))['plan'])
    if os.path.exists(P('greenscreen.json')):  # the cut changed: matte and composite again (cut.json lost its "base")
        g = json.load(open(P('greenscreen.json')))
        res['greenscreen'] = greenscreen.apply(d, g['plan'], g.get('key', 'auto'), g.get('kind', 'hq'))[0]
    if os.path.exists(P('music.json')):    # the cut changed: keep the song under it
        spec = json.load(open(P('cut.json'))); spec['music'] = json.load(open(P('music.json')))
        json.dump(spec, open(P('cut.json'), 'w'))
    run(PY + [os.path.join(HERE, 'render.py'), P('cut.json'), res['out']] + (['--fast'] if fast else []), log)
    spec = json.load(open(P('cut.json')))
    res.update(cut_dur=sum(s['dur'] for s in spec['segments']), segments=len(spec['segments']),
               lines=json.load(open(P('cut_report.json'))))
    res['secs']['cut_render'] = round(time.time() - t0, 1)
    json.dump(res, open(P('result.json'), 'w'), indent=1)
    if res.get('out_captions'):          # the cut changed, so its caption transcript is stale
        if os.path.exists(P('caption_words.json')): os.remove(P('caption_words.json'))
        add_captions(res, fast)
    return res


def process(src, OUT, fast, redo=False, captions=False, scripts=None):
    """scripts: parsed script docs (hooktext.parse) for hook text, or None for no hook text."""
    r = _process(src, OUT, fast, redo, scripts)
    if captions and 'error' not in r and not r.get('out_captions'):
        try:
            r = add_captions(r, fast)
        except Exception as e:
            r['caption_error'] = str(e)
    return r


def _process(src, OUT, fast, redo=False, scripts=None):
    t0 = time.time()
    if parse_source(src) is not None and not os.path.exists(src):   # joined parts and/or kept moments
        try:
            d, name, raw, keep = fetch_group(src, OUT)
        except Exception as e:
            return dict(source=src, error=str(e))
        if os.path.exists(os.path.join(d, 'result.json')):
            r = json.load(open(os.path.join(d, 'result.json')))
            if r.get('source') == src: return recut(r, fast, scripts) if redo else r
        return _cut(src, d, name, raw, keep, fast, scripts, t0)
    fid = None if os.path.exists(src) else drive_id(src)
    if fid is None and not os.path.exists(src):
        return dict(source=src, error='not a file or a Drive link')
    tag = fid or slug(src)
    try:
        if fid:
            done = [d for d in os.listdir(OUT) if os.path.exists(os.path.join(OUT, d, 'result.json'))
                    and json.load(open(os.path.join(OUT, d, 'result.json'))).get('source') == src]
            if done:
                r = json.load(open(os.path.join(OUT, done[0], 'result.json')))
                return recut(r, fast, scripts) if redo else r
            raw = download(fid, os.path.join(OUT, '_downloads'))
        else:
            raw = os.path.abspath(src)
        name = slug(raw); d = os.path.join(OUT, name)
        res_path = os.path.join(d, 'result.json')
        if os.path.exists(res_path) and json.load(open(res_path)).get('source') != src:   # same file name, different video
            name = f'{name}_{tag[:6]}'; d = os.path.join(OUT, name); res_path = os.path.join(d, 'result.json')
        os.makedirs(d, exist_ok=True)
        if os.path.exists(res_path):
            r = json.load(open(res_path))
            return recut(r, fast, scripts) if redo else r
        if fid:
            os.replace(raw, os.path.join(d, os.path.basename(raw))); raw = os.path.join(d, os.path.basename(raw))
        return _cut(src, d, name, raw, [], fast, scripts, t0)
    except Exception as e:
        return dict(source=src, name=tag, error=str(e))


def _cut(src, d, name, raw, keep, fast, scripts, t0):
    """Transcribe, cut and render one raw in folder d. keep: [(s, e)] raw seconds kept whole."""
    res_path = os.path.join(d, 'result.json')
    try:
        log = os.path.join(d, 'log.txt'); P = lambda f: os.path.join(d, f)
        run(['ffmpeg', '-v', 'error', '-y', '-i', raw, '-vn', '-ac', '1', '-ar', '16000', P('audio.wav')], log)
        t1 = time.time()
        run(PY + [os.path.join(HERE, 'transcribe_chunks.py'), P('audio.wav'), P('chunks.json')], log)
        t2 = time.time()
        run(['python3', os.path.join(HERE, 'autocut.py'), P('chunks.json'), P('audio.wav'), P('cut.json'), raw] + keep_arg(keep), log)
        hook = hooktext.apply(d, scripts) if scripts is not None else None    # your script's on-screen text, before the one render
        out = P(f'{name}_cut.mp4')
        run(PY + [os.path.join(HERE, 'render.py'), P('cut.json'), out] + (['--fast'] if fast else []), log)
        t3 = time.time()
        raw_dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', raw],
                                       capture_output=True, text=True).stdout)
        spec = json.load(open(P('cut.json')))
        res = dict(source=src, name=name, raw=raw, out=out, raw_dur=raw_dur,
                   cut_dur=sum(s['dur'] for s in spec['segments']), segments=len(spec['segments']),
                   lines=json.load(open(P('cut_report.json'))), hook=hook, keep=keep,
                   secs=dict(prep=round(t1 - t0, 1), transcribe=round(t2 - t1, 1), cut_render=round(t3 - t2, 1)))
        json.dump(res, open(res_path, 'w'), indent=1)
        return res
    except Exception as e:
        return dict(source=src, name=name, error=str(e))


def flags(line):
    """Decisions worth a human glance."""
    w = line['why']
    if not line['keep'] and ('false start' in w or 'filler only' in w): return 'check'
    if not line['keep'] and 'match' in w:
        m = re.search(r'match ([0-9.]+)', w)
        if m and float(m.group(1)) < 0.8: return 'check'
    if line['keep'] and ('cut restart' in w or 'cut "' in w): return 'check'
    if line['keep'] and line.get('conf', 1) < 0.6 and line['n'] > 0: return 'check'
    return ''


def review(results, OUT):
    E = html.escape
    rows = []
    for r in results:
        if 'error' in r:
            rows.append(f"<section><h2>{E(r.get('name') or r['source'])}</h2><p class=err>Failed: {E(r['error'])}</p></section>"); continue
        rel = os.path.relpath(r['out'], OUT)
        n_check = sum(1 for l in r['lines'] if flags(l))
        caps = ''
        if r.get('out_captions'):
            caps = f" · <a href=\"{E(os.path.relpath(r['out_captions'], OUT))}\">with captions</a>" + (f" ⚑ {E(r['caption_note'])}" if r.get('caption_note') else '')
        hk = r.get('hook') or {}
        if r.get('hook') is not None:
            caps += f" · hook text: “{E(hk['text'])}”" if hk.get('text') else f" · no hook text ({E(hk.get('why', ''))})"
        tr = []
        for l in r['lines']:
            f = flags(l)
            cls = ('keep' if l['keep'] else 'drop') + (' flag' if f else '')
            tr.append(f"<tr class='{cls}'><td>{l['s']:.1f}s</td><td>{'kept' if l['keep'] else 'cut'}</td>"
                      f"<td>{E(l['text']) or '<i>(no words)</i>'}</td><td>{E(l['why'])}{' ⚑ check' if f else ''}</td></tr>")
        rows.append(f"""<section><h2>{E(r['name'])}</h2>
<p class=meta>{r['raw_dur']:.1f}s raw → <b>{r['cut_dur']:.1f}s</b> · {r['segments']} cuts ·
{sum(1 for l in r['lines'] if not l['keep'])} pieces removed · {n_check} to check ·
made in {sum(r['secs'].values()):.0f}s · <a href="{E(rel)}">open video</a>{caps}</p>
<video src="{E(rel)}" controls preload=none width=270></video>
<details{' open' if n_check else ''}><summary>Every decision</summary><table>{''.join(tr)}</table></details></section>""")
    ok = [r for r in results if 'error' not in r]
    page = f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>Batch review</title><style>
body{{font:15px/1.45 system-ui,sans-serif;max-width:980px;margin:24px auto;padding:0 16px;color:#1a1a1a}}
section{{border-top:1px solid #ddd;padding:12px 0}} h2{{margin:.2em 0;font-size:18px}} .meta{{color:#555}}
video{{float:right;margin:0 0 8px 16px;border-radius:8px}} table{{border-collapse:collapse;font-size:13px;width:calc(100% - 300px)}}
td{{padding:3px 6px;border-bottom:1px solid #eee;vertical-align:top}} tr.drop td{{color:#888}} tr.drop td:nth-child(3){{text-decoration:line-through}}
tr.flag td{{background:#fff4d6;color:#5a4300}} .err{{color:#b00020}} section::after{{content:'';display:block;clear:both}}
</style></head><body><h1>Batch review</h1>
<p>{len(ok)} of {len(results)} videos edited · {sum(r['raw_dur'] for r in ok)/60:.1f} min raw → {sum(r['cut_dur'] for r in ok)/60:.1f} min cut.
Rows marked ⚑ are judgement calls (dropped false starts and fillers, loose retake matches, low-confidence kept lines).</p>
{''.join(rows)}</body></html>"""
    open(os.path.join(OUT, 'review.html'), 'w').write(page)
    json.dump(results, open(os.path.join(OUT, 'batch.json'), 'w'), indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('outdir'); ap.add_argument('sources', nargs='*')
    ap.add_argument('--list'); ap.add_argument('--jobs', type=int, default=1); ap.add_argument('--slow', action='store_true')
    ap.add_argument('--captions', action='store_true', help='also make <name>_captions.mp4 (captions.py)')
    ap.add_argument('--scripts', help="script docs (text files), comma-separated: add each script's on-screen text as the hook title (hooktext.py)")
    ap.add_argument('--recut', action='store_true', help='re-cut and re-render finished videos (after a rule change); no new download or transcription')
    a = ap.parse_args()
    scripts = [x for p in a.scripts.split(',') for x in hooktext.parse(hooktext.read_doc(p), os.path.basename(p))] if a.scripts else None
    srcs = list(a.sources) + ([l.strip() for l in open(a.list) if l.strip() and not l.startswith('#')] if a.list else [])
    os.makedirs(a.outdir, exist_ok=True); OUT = os.path.abspath(a.outdir)
    if a.recut and not srcs:     # no sources given: every finished video in OUTDIR
        srcs = [json.load(open(os.path.join(OUT, d, 'result.json')))['source'] for d in sorted(os.listdir(OUT))
                if os.path.exists(os.path.join(OUT, d, 'result.json'))]
    t0 = time.time(); results = [None] * len(srcs)
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        futs = {ex.submit(process, s, OUT, not a.slow, a.recut, a.captions, scripts): i for i, s in enumerate(srcs)}
        for f in cf.as_completed(futs):
            i = futs[f]; results[i] = r = f.result()
            print(f"[{sum(x is not None for x in results)}/{len(srcs)}] {r.get('name', r['source'])}: "
                  + (f"ERROR {r['error']}" if 'error' in r else f"{r['raw_dur']:.0f}s → {r['cut_dur']:.1f}s in {sum(r['secs'].values()):.0f}s"), flush=True)
            review([x for x in results if x], OUT)
    print(f'done in {time.time() - t0:.0f}s → {os.path.join(OUT, "review.html")}')


if __name__ == '__main__':
    main()
