"""Overnight runner: raw videos in Drive -> level-1 cuts -> uploaded back to Drive, plus a report Doc.

  python3 -I pipeline/overnight.py MANIFEST OUTDIR [--no-upload] [--max-hours=H] [--limit=N] [--keep-raw] [--scripts=DIR]

MANIFEST comes from editqueue.py (the Edit queue sheet) or drive_listing.py (a folder search).
A video from the queue carries its row's settings: "job" (done-tracking: a video is skipped only if a cut
with that job is already in Drive), "captions" (both / captions-only / off), "hook_text" (on / off) and
"copies" (extra copies of the cut, for duplicates), overriding overnight.json for that video. For each raw, in the order it was recorded:
  1. skip it if a cut of it is already in Drive (every upload is tagged with its raw's file id),
  2. download, transcribe, cut and render it (batch.py's level-1 edit),
  3. put your script's on-screen text on as the hook title (hooktext.py) where the campaign's hook_text is on,
     from the script docs in its drafts folder (read by the session into <manifest dir>/scripts/<id>.txt),
     and caption it (captions.py) unless the campaign's captions setting is off (overnight.json),
  4. upload "<raw name> - <first words said>_cut.mp4" (and/or "..._captions.mp4") to
     "<output folder>/<campaign path>/" (config.json drive.output_folder_name; mirrors the campaigns root,
     minus the 1-Drafts folder),
  5. delete the local raw to keep the disk free.
At the end it writes OUTDIR/review.html and report.html (local) and appends one row per video to
"AI Edits", a Google Sheet in the output folder: date, campaign, raw, a link to the cut, length before
and after, status (Done / Check / Failed / Tomorrow) and the judgement calls worth a look.

It's safe to stop and rerun: finished videos are skipped, locally and in Drive. --max-hours stops
starting new videos once the time is used; the next night picks up the rest.
--no-upload does everything but Drive (no token needed): use it to test.
"""
import sys, os, re, json, time, html, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import batch, config, gdrive, hooktext  # noqa: E402

E = html.escape


def hook_words(res, n=6):
    for l in res.get('lines', []):
        if l['keep'] and l.get('n', 0) > 0 and l['text'].strip():
            return ' '.join(l['text'].split()[:n])
    return ''


def clean_name(s):
    return re.sub(r'\s+', ' ', re.sub(r'[\\/:*?"<>|#]', '', s)).strip()


def upload_name(v, res):
    stem = os.path.splitext(v['name'])[0]
    h = hook_words(res)
    return clean_name(f"{stem} - {h}_cut.mp4" if h else f"{stem}_cut.mp4")


def kept_text(res, limit=900):
    t = ' / '.join(l['text'] for l in res.get('lines', []) if l['keep'] and l['text'].strip())
    return t if len(t) <= limit else t[:limit].rsplit(' ', 1)[0] + ' …'


def report_html(rows, night, out_link):
    done = [r for r in rows if r['status'] == 'cut']
    lines = [f"<h1>Overnight cuts, {night}</h1>",
             f"<p>{len(done)} new cut{'s' if len(done) != 1 else ''}"
             + (f" · {sum(r['raw_dur'] for r in done) / 60:.1f} min raw → {sum(r['cut_dur'] for r in done) / 60:.1f} min cut" if done else '')
             + (f" · {sum(r['status'] == 'failed' for r in rows)} failed" if any(r['status'] == 'failed' for r in rows) else '')
             + (f" · {sum(r['status'] == 'deferred' for r in rows)} left for tomorrow night" if any(r['status'] == 'deferred' for r in rows) else '')
             + (f" · <a href='{E(out_link)}'>all cuts</a>" if out_link else '') + "</p>",
             "<p>Rows under each video are the judgement calls (dropped false starts and fillers, loose retake matches, "
             "low-confidence kept lines). Everything else is dead space and earlier takes of a line said again.</p>"]
    camp = None
    for r in sorted(rows, key=lambda r: (r['campaign'], r['name'])):
        if r['campaign'] != camp:
            camp = r['campaign']; lines.append(f"<h2>{E(camp or '(top level)')}</h2>")
        if r['status'] == 'cut':
            link = f"<a href='{E(r['link'])}'>{E(r['upload_name'])}</a>" if r.get('link') else E(r['upload_name'])
            lines.append(f"<p><b>{link}</b><br>{E(r['name'])}: {r['raw_dur']:.0f}s raw → {r['cut_dur']:.1f}s, "
                         f"{r['cuts']} cut{'s' if r['cuts'] != 1 else ''}{', ' + str(len(r['checks'])) + ' to check' if r['checks'] else ''}</p>")
            if r['checks']:
                lines.append('<ul>' + ''.join(f"<li>{E(c)}</li>" for c in r['checks']) + '</ul>')
        elif r['status'] == 'failed':
            lines.append(f"<p><b>{E(r['name'])}</b>: failed. {E(r['error'])}</p>")
        elif r['status'] == 'deferred':
            lines.append(f"<p><b>{E(r['name'])}</b>: not started (time budget used); it goes first tomorrow night.</p>")
    return '<html><body>' + '\n'.join(lines) + '</body></html>'


HEADER = ['Date', 'Campaign', 'Raw', 'AI cut', 'Raw length', 'Cut length', 'Status', 'Note', 'With captions', 'Hook text']


def caption_mode(cfg, campaign, key='captions', default='both'):
    """'both', 'captions-only' or 'off' for a campaign path: the longest matching captions_by_folder prefix wins.
    With key='hook_text': 'on' or 'off' from hook_text / hook_text_by_folder."""
    best, mode = -1, cfg.get(key, default)
    for prefix, m in (cfg.get(key + '_by_folder') or {}).items():
        parts = [p for p in prefix.split('/') if p]
        if campaign[:len(parts)] == parts and len(parts) > best: best, mode = len(parts), m
    return mode


def caption_flag(note):
    """Placement notes worth a look; moving down to clear the chin is routine, so it isn't flagged."""
    return note if note and not note.startswith('framed closer') else ''


def hyperlink(url, name):
    return '=HYPERLINK("{}","{}")'.format(url.replace('"', ''), name.replace('"', "''")) if url else ''


def mmss(sec):
    return f'{int(sec) // 60}:{int(round(sec)) % 60:02d}'


def sheet_row(r, night):
    """One AI Edits row. Status: Done, Check (a judgement call worth a look), Failed, Tomorrow (time ran out)."""
    link = hyperlink(r.get('link', ''), r.get('upload_name', ''))
    cap = 'Only' if r.get('captions_only') else hyperlink(r.get('link_captions', ''), r.get('upload_name_captions', ''))
    if r['status'] == 'cut':
        notes = list(r['checks'])
        if r.get('caption_issue'): notes.insert(0, 'Captions: ' + r['caption_issue'])
        status = 'Check' if notes else 'Done'
        note = '; '.join(notes[:3]) + (f' (+{len(notes) - 3} more)' if len(notes) > 3 else '')
        return [night, r['campaign'], r['name'], link, mmss(r['raw_dur']), mmss(r['cut_dur']), status, note, cap, r.get('hook_cell', '')]
    if r['status'] == 'failed':
        return [night, r['campaign'], r['name'], link, '', '', 'Failed', r['error'], cap, '']
    return [night, r['campaign'], r['name'], '', '', '', 'Tomorrow', 'Not started: the night\'s time ran out. It goes first next night.', '']


def checks(res):
    out = []
    for l in res.get('lines', []):
        if batch.flags(l):
            out.append(f"{l['s']:.1f}s {'kept' if l['keep'] else 'cut'}: “{l['text'] or '(no words)'}”, {l['why']}")
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict((a[2:].split('=', 1) + [''])[:2] for a in sys.argv[1:] if a.startswith('--'))
    cfg = json.load(open(os.path.join(HERE, 'overnight.json')))
    man = json.load(open(args[0]))
    OUT = os.path.abspath(args[1]); os.makedirs(OUT, exist_ok=True)
    upload = 'no-upload' not in opt
    budget = float(opt.get('max-hours') or cfg.get('max_hours', 5)) * 3600
    vids = man['videos'][:int(opt['limit'])] if opt.get('limit') else man['videos']
    night = datetime.date.today().isoformat()
    t0 = time.time()

    drive = root = None; done = {}; done_jobs = {}
    if upload:
        try:                                       # fail fast, before any download, if the token is missing or bad
            drive = gdrive.Drive.from_env()
            root = drive.root(config.drive('output_folder_name', 'AI Cuts'))
            done = drive.done_sources()
            done_jobs = drive.done_jobs()
        except gdrive.DriveError as e:
            sys.exit(f'Drive not reachable, nothing was cut: {e}')
        print(f"Drive ok: {len(done)} cuts already uploaded; output folder {root.get('webViewLink', root['id'])}", flush=True)

    sdir = opt.get('scripts') or os.path.join(os.path.dirname(os.path.abspath(args[0])), 'scripts')
    docnames = {d['id']: d['name'] for d in man.get('scripts', [])}; parsed = {}
    rows, results = [], []
    for i, v in enumerate(vids, 1):
        row = dict(name=v['name'], campaign='/'.join(v['campaign']), src=v['id'], job=v.get('job', ''), queue_row=v.get('queue_row'))
        hit = done_jobs.get(v['job']) if v.get('job') else done.get(v['id'])
        if hit:
            row.update(status='already', link=hit.get('webViewLink', '')); rows.append(row)
            print(f"[{i}/{len(vids)}] {v['path']}/{v['name']}: already cut", flush=True); continue
        if time.time() - t0 > budget:
            row.update(status='deferred'); rows.append(row)
            print(f"[{i}/{len(vids)}] {v['name']}: deferred (time budget used)", flush=True); continue
        mode = v.get('captions') or caption_mode(cfg, v['campaign'])
        scripts, unread = None, []
        if (v.get('hook_text') or caption_mode(cfg, v['campaign'], 'hook_text', 'on')) == 'on':
            scripts = []
            for did in v.get('script_docs', []):
                if did not in parsed:
                    p = os.path.join(sdir, did + '.txt')
                    parsed[did] = hooktext.parse(hooktext.read_doc(p), docnames.get(did, did)) if os.path.exists(p) else None
                if parsed[did] is None: unread.append(docnames.get(did, did))
                else: scripts += parsed[did]
        res = batch.process(f"https://drive.google.com/file/d/{v['id']}/view", OUT, True, captions=mode != 'off', scripts=scripts)
        results.append(res)
        if 'error' in res:
            row.update(status='failed', error=res['error']); rows.append(row)
            print(f"[{i}/{len(vids)}] {v['name']}: FAILED {res['error']}", flush=True); continue
        row.update(status='cut', raw_dur=res['raw_dur'], cut_dur=res['cut_dur'], cuts=res['segments'],
                   upload_name=upload_name(v, res), checks=checks(res), local=res['out'])
        if mode != 'off':
            if res.get('out_captions'):
                row.update(upload_name_captions=row['upload_name'].replace('_cut.mp4', '_captions.mp4'),
                           caption_issue=caption_flag(res.get('caption_note', '')))
            else:
                row['caption_issue'] = f"not made ({res.get('caption_error', 'unknown error')[:200]}); the plain cut is uploaded"
        hk = res.get('hook')
        if hk:
            why = hk['why'] + (f" (not read: {', '.join(unread)})" if unread and not hk['text'] else '')
            row['hook_cell'] = hk['text'] or f'none: {why}'
            if hk['text'] and hk['why']: row['checks'].insert(0, 'Hook text: ' + hk['why'])
        if mode == 'captions-only' and res.get('out_captions'):     # only the captioned copy goes up
            row.update(upload_name=row.pop('upload_name_captions'), captions_only=True)
        if upload:
            try:
                parent = drive.path(root['id'], v['campaign'])
                props = dict(role='cut', src=v['id'], raw=v['name'][:80])
                if v.get('job'): props['job'] = v['job']
                desc = (f"Level-1 cut of {v['path']}/{v['name']} ({res['raw_dur']:.0f}s raw → {res['cut_dur']:.1f}s). "
                        f"Said: {kept_text(res)}")
                if row.get('captions_only'):
                    top = drive.upload(res['out_captions'], row['upload_name'], parent, dict(props, kind='captions'), desc)
                else:
                    top = drive.upload(res['out'], row['upload_name'], parent, dict(props, kind='plain'), desc)
                    if row.get('upload_name_captions'):
                        f = drive.upload(res['out_captions'], row['upload_name_captions'], parent, dict(props, kind='captions'), desc)
                        row['link_captions'] = f.get('webViewLink', '')
                row["link"] = top.get('webViewLink', '')
                row['copies'] = [drive.copy(top["id"], row['upload_name'].replace('.mp4', f' (copy {k}).mp4'), parent,
                                            dict(role='copy', src=v['id'])).get('webViewLink', '')
                                 for k in range(2, int(v.get('copies') or 1) + 1)]       # duplicates asked for in the queue
            except gdrive.DriveError as e:
                row.update(status='failed', error=f'cut fine, upload failed: {e} (local copy kept: {res["out"]})')
        if row['status'] == 'cut' and 'keep-raw' not in opt and os.path.exists(res.get('raw', '')):
            os.remove(res['raw'])
        rows.append(row)
        print(f"[{i}/{len(vids)}] {v['path']}/{v['name']}: "
              + (f"{res['raw_dur']:.0f}s → {res['cut_dur']:.1f}s, {len(row['checks'])} to check"
                 + (', uploaded' if row.get('link') else '') if row['status'] == 'cut' else f"FAILED {row['error']}"), flush=True)
        json.dump(rows, open(os.path.join(OUT, 'night.json'), 'w'), indent=1)

    if results:
        batch.review(results, OUT)
    json.dump(rows, open(os.path.join(OUT, 'night.json'), 'w'), indent=1)
    news = [r for r in rows if r['status'] in ('cut', 'failed', 'deferred')]
    open(os.path.join(OUT, 'report.html'), 'w').write(report_html(news, night, root.get('webViewLink', '') if root else ''))
    if upload and news:
        try:
            log = drive.log_sheet(root['id'], 'AI Edits', HEADER)
            existing = drive.read_rows(log['id'])
            if existing and len(existing[0]) < len(HEADER): drive.set_header(log['id'], HEADER)   # sheet made before a column was added
            failed_before = {(x[1], x[2], x[7]) for x in existing if len(x) > 7 and x[6] == 'Failed'}
            new_rows = [sheet_row(r, night) for r in news]
            new_rows = [x for x in new_rows if not (x[6] == 'Failed' and (x[1], x[2], x[7]) in failed_before)]  # log a failure once
            if new_rows: drive.append_rows(log['id'], new_rows)
            print('log:', log.get('webViewLink', log['id']))
        except gdrive.DriveError as e:
            print('AI Edits sheet not updated:', e)
    n = {s: sum(r['status'] == s for r in rows) for s in ('cut', 'already', 'failed', 'deferred')}
    print(f"done in {(time.time() - t0) / 60:.0f} min: {n['cut']} cut, {n['already']} already done, "
          f"{n['failed']} failed, {n['deferred']} deferred → {os.path.join(OUT, 'night.json')}")


if __name__ == '__main__':
    main()
