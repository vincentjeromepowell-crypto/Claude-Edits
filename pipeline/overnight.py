"""Overnight runner: raw videos in Drive -> level-1 cuts -> uploaded back to Drive, plus a report Doc.

  python3 -I pipeline/overnight.py MANIFEST OUTDIR [--no-upload] [--max-hours=H] [--limit=N] [--keep-raw]

MANIFEST comes from drive_listing.py. For each raw, in the order it was recorded:
  1. skip it if a cut of it is already in Drive (every upload is tagged with its raw's file id),
  2. download, transcribe, cut and render it (batch.py's level-1 edit),
  3. upload "<raw name> - <first words said>_cut.mp4" to
     "UGC Deals - AI Cuts/<campaign path>/" (mirrors UGC Deals, minus the 1-Drafts folder),
  4. delete the local raw to keep the disk free.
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
import batch, gdrive  # noqa: E402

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


HEADER = ['Date', 'Campaign', 'Raw', 'AI cut', 'Raw length', 'Cut length', 'Status', 'Note']


def mmss(sec):
    return f'{int(sec) // 60}:{int(round(sec)) % 60:02d}'


def sheet_row(r, night):
    """One AI Edits row. Status: Done, Check (a judgement call worth a look), Failed, Tomorrow (time ran out)."""
    link = ''
    if r.get('link'):
        link = '=HYPERLINK("{}","{}")'.format(r['link'].replace('"', ''), r['upload_name'].replace('"', "''"))
    if r['status'] == 'cut':
        status = 'Check' if r['checks'] else 'Done'
        note = '; '.join(r['checks'][:3]) + (f' (+{len(r["checks"]) - 3} more)' if len(r['checks']) > 3 else '')
        return [night, r['campaign'], r['name'], link, mmss(r['raw_dur']), mmss(r['cut_dur']), status, note]
    if r['status'] == 'failed':
        return [night, r['campaign'], r['name'], link, '', '', 'Failed', r['error']]
    return [night, r['campaign'], r['name'], '', '', '', 'Tomorrow', 'Not started: the night\'s time ran out. It goes first next night.']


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

    drive = root = None; done = {}
    if upload:
        try:                                       # fail fast, before any download, if the token is missing or bad
            drive = gdrive.Drive.from_env()
            root = drive.root(cfg['output_folder_name'])
            done = drive.done_sources()
        except gdrive.DriveError as e:
            sys.exit(f'Drive not reachable, nothing was cut: {e}')
        print(f"Drive ok: {len(done)} cuts already uploaded; output folder {root.get('webViewLink', root['id'])}", flush=True)

    rows, results = [], []
    for i, v in enumerate(vids, 1):
        row = dict(name=v['name'], campaign='/'.join(v['campaign']), src=v['id'])
        if v['id'] in done:
            row.update(status='already', link=done[v['id']].get('webViewLink', '')); rows.append(row)
            print(f"[{i}/{len(vids)}] {v['path']}/{v['name']}: already cut", flush=True); continue
        if time.time() - t0 > budget:
            row.update(status='deferred'); rows.append(row)
            print(f"[{i}/{len(vids)}] {v['name']}: deferred (time budget used)", flush=True); continue
        res = batch.process(f"https://drive.google.com/file/d/{v['id']}/view", OUT, True)
        results.append(res)
        if 'error' in res:
            row.update(status='failed', error=res['error']); rows.append(row)
            print(f"[{i}/{len(vids)}] {v['name']}: FAILED {res['error']}", flush=True); continue
        row.update(status='cut', raw_dur=res['raw_dur'], cut_dur=res['cut_dur'], cuts=res['segments'],
                   upload_name=upload_name(v, res), checks=checks(res), local=res['out'])
        if upload:
            try:
                parent = drive.path(root['id'], v['campaign'])
                props = dict(role='cut', src=v['id'], raw=v['name'][:80])
                desc = (f"Level-1 cut of {v['path']}/{v['name']} ({res['raw_dur']:.0f}s raw → {res['cut_dur']:.1f}s). "
                        f"Said: {kept_text(res)}")
                f = drive.upload(res['out'], row['upload_name'], parent, props, desc)
                row['link'] = f.get('webViewLink', '')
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
            failed_before = {(x[1], x[2], x[7]) for x in drive.read_rows(log['id']) if len(x) > 7 and x[6] == 'Failed'}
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
