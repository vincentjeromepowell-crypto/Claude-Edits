"""Edit queue: a Google Sheet the creator fills during the day; the nightly session edits what's on it.

  python3 -I pipeline/editqueue.py sheet                         # find or make the sheet; print its link
  python3 -I pipeline/editqueue.py pending PENDING.json [--mark]  # rows to do -> PENDING.json (--mark: Status "Working")
  python3 -I pipeline/editqueue.py manifest PENDING.json MANIFEST.json LISTING.json [LISTING.json ...]
  python3 -I pipeline/editqueue.py finish NIGHT.json             # write overnight.py's results back to the rows
  python3 -I pipeline/editeditqueue.py upload ROW FILE [FILE ...] [--campaign=A/B] [--status=Done] [--note=TEXT]
  python3 -I pipeline/editqueue.py mark ROW STATUS [NOTE]

The sheet ("Edit queue", in the output folder from config.json) is made by the runner's own token, so drive.file can read
and write it. Its columns:

  Video     Drive link(s) to raw videos or to a folder of them; several links may share a cell
  Campaign  optional: where the cut goes under UGC Deals - AI Cuts (e.g. "Trybe/Ritual"); blank = the video's
            own folder under UGC Deals, minus 1-Drafts
  Copies    optional: how many copies of the finished cut (duplicates); blank = 1
  Captions  optional: Yes (clean + captioned), Only (captioned only), No; blank = the campaign's setting
  Notes     anything for the editor, in plain words
  Status    blank = to do. Redo = do it again. The runner writes Working, Done, Check, Question, Failed, Tomorrow
  Result    written by the runner: links to the cuts and anything worth a look
  Done on   written by the runner

PENDING.json rows: {row, videos: [file ids], folders: [folder ids], campaign, copies, captions, hook_text,
notes, redo, how}. "how" is "batch" (overnight.py makes it) or "manual" (the session makes it with the
video-edit skill, then runs `upload`). The session sets how/captions/hook_text/copies from the notes before
running `manifest`.

LISTING.json files are Google Drive connector results: the folder search under UGC Deals (for paths), each
queued video's metadata (get_file_metadata), and a video search of each queued folder.
"""
import sys, os, re, json, hashlib, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config, gdrive  # noqa: E402

HEADER = ['Video', 'Campaign', 'Copies', 'Captions', 'Notes', 'Status', 'Result', 'Done on']
COL = {h: i for i, h in enumerate(HEADER)}
TODO = ('', 'redo', 'working')                   # Working is picked up again if a run stopped part-way
STATUSES = ['Redo', 'Working', 'Done', 'Check', 'Question', 'Failed', 'Tomorrow']
CAPTIONS = {'': '', 'yes': 'both', 'both': 'both', 'only': 'captions-only', 'captions only': 'captions-only',
            'no': 'off', 'off': 'off', 'none': 'off'}
FOLDER = 'application/vnd.google-apps.folder'
DOC_TYPES = ('application/vnd.google-apps.document', 'application/pdf', 'text/plain', 'text/markdown',
             'application/vnd.openxmlformats-officedocument.wordprocessingml.document')


def cfg():
    return json.load(open(os.path.join(HERE, 'overnight.json')))


def open_sheet():
    d = gdrive.Drive.from_env()
    root = d.root(config.drive('output_folder_name', 'AI Cuts'))
    f = d.log_sheet(root['id'], 'Edit queue', HEADER, role='edit-queue', tab='Queue')
    if f.get('created'):
        d._sheets('POST', f"/v4/spreadsheets/{f['id']}:batchUpdate", body=dict(requests=[
            dict(setDataValidation=dict(range=dict(sheetId=f['sheetId'], startRowIndex=1, startColumnIndex=COL['Captions'],
                                                   endColumnIndex=COL['Captions'] + 1),
                                        rule=dict(condition=dict(type='ONE_OF_LIST', values=[dict(userEnteredValue=v) for v in ('Yes', 'Only', 'No')]),
                                                  showCustomUi=True, strict=False))),
            dict(setDataValidation=dict(range=dict(sheetId=f['sheetId'], startRowIndex=1, startColumnIndex=COL['Status'],
                                                   endColumnIndex=COL['Status'] + 1),
                                        rule=dict(condition=dict(type='ONE_OF_LIST', values=[dict(userEnteredValue=v) for v in STATUSES]),
                                                  showCustomUi=True, strict=False))),
            *[dict(updateDimensionProperties=dict(range=dict(sheetId=f['sheetId'], dimension='COLUMNS', startIndex=i, endIndex=i + 1),
                                                  properties=dict(pixelSize=w), fields='pixelSize'))
              for i, w in enumerate([260, 150, 60, 80, 360, 90, 420, 90])],
            dict(repeatCell=dict(range=dict(sheetId=f['sheetId'], startRowIndex=1, startColumnIndex=COL['Notes'], endColumnIndex=COL['Result'] + 1),
                                 cell=dict(userEnteredFormat=dict(wrapStrategy='WRAP', verticalAlignment='TOP')),
                                 fields='userEnteredFormat.wrapStrategy,userEnteredFormat.verticalAlignment'))]))
    return d, f


def ids_in(cell):
    """Drive file and folder ids in a cell of links (or bare ids)."""
    files, folders = [], []
    for tok in re.split(r'[\s,;]+', cell or ''):
        if not tok: continue
        m = re.search(r'/folders/([\w-]{20,})', tok)
        if m: folders.append(m.group(1)); continue
        m = re.search(r'/d/([\w-]{20,})', tok) or re.search(r'[?&]id=([\w-]{20,})', tok) or re.fullmatch(r'([\w-]{25,})', tok)
        if m: files.append(m.group(1))
    return files, folders


def cell(r, name):
    i = COL[name]
    return (r[i] if i < len(r) else '').strip()


def pending(d, f, mark=False):
    out = []
    for n, r in enumerate(d.read_rows(f['id'])[1:], start=2):
        if not cell(r, 'Video') or cell(r, 'Status').lower() not in TODO: continue
        files, folders = ids_in(cell(r, 'Video'))
        cap = cell(r, 'Captions').lower()
        row = dict(row=n, videos=files, folders=folders, campaign=cell(r, 'Campaign'),
                   copies=int(re.sub(r'\D', '', cell(r, 'Copies')) or 1), captions=CAPTIONS.get(cap, ''),
                   hook_text='', notes=cell(r, 'Notes'), redo=cell(r, 'Status').lower() == 'redo',
                   how='batch', link_text=cell(r, 'Video'))
        if cap not in CAPTIONS: row['notes'] = (row['notes'] + f' [Captions column says "{cell(r, "Captions")}"]').strip()
        if not files and not folders:
            row['problem'] = 'no Drive link found in the Video cell'
        out.append(row)
    if mark:
        for row in out:
            if row.get('problem'):
                d.set_cells(f['id'], f"F{row['row']}", [['Question', 'Couldn\'t find a Drive link in the Video cell.', '']])
            else:
                d.set_cells(f['id'], f"F{row['row']}", [['Working', '', '']])
    return out


def job_id(row, vid, night):
    """Done-tracking key: the same row and video with the same settings is one job; Redo makes a new one."""
    key = '|'.join(str(x) for x in (row['row'], vid, row['notes'], row['copies'], row['captions'], row['hook_text'],
                                    row['campaign'], night if row['redo'] else ''))
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def build_manifest(rows, files, night):
    root = config.drive('campaigns_root_id')
    drafts = re.compile(cfg()['drafts_folder_regex'], re.I)
    by_id = {}
    for x in files:
        by_id.setdefault(x['id'], {}).update({k: v for k, v in x.items() if v not in (None, '')})
    folders = {k: v for k, v in by_id.items() if v.get('mimeType') == FOLDER}

    def chain(pid):
        names, seen = [], set()
        while pid != root:
            if pid not in folders or pid in seen: return None
            seen.add(pid); names.append(folders[pid].get('title', '')); pid = folders[pid].get('parentId')
        return list(reversed(names))

    def ids_up(pid):
        """Folder ids from pid up to (not past) its drafts folder; [] if it isn't in one."""
        out, seen = [], set()
        while pid in folders and pid not in seen:
            seen.add(pid); out.append(pid)
            if drafts.fullmatch(folders[pid].get('title', '').strip()): return out
            pid = folders[pid].get('parentId')
        return []

    docs = [x for x in by_id.values() if x.get('mimeType') in DOC_TYPES]
    videos, problems, used = [], [], {}
    for row in rows:
        if row.get('how') != 'batch' or row.get('problem'): continue
        ids = list(row['videos'])
        for fid in row['folders']:
            ids += sorted((x['id'] for x in by_id.values() if x.get('parentId') == fid
                           and str(x.get('mimeType', '')).startswith('video/')), key=lambda i: by_id[i].get('createdTime', ''))
        if not ids:
            problems.append(dict(row=row['row'], why='no videos found at the link(s)')); continue
        for vid in ids:
            meta = by_id.get(vid, {})
            if meta and not str(meta.get('mimeType', 'video/')).startswith('video/'):
                problems.append(dict(row=row['row'], why=f"{meta.get('title', vid)} isn't a video")); continue
            parts = chain(meta.get('parentId')) if meta else None
            if row['campaign']:
                camp = [p for p in row['campaign'].split('/') if p.strip()]
            elif parts:
                camp = [p for p in parts if not drafts.fullmatch(p.strip())]
            else:
                camp = ['From the queue']
            videos.append(dict(id=vid, name=meta.get('title', vid), path='/'.join(parts) if parts else '(outside UGC Deals)',
                               campaign=camp, created=meta.get('createdTime', ''), size=int(meta.get('fileSize') or 0),
                               script_docs=[x['id'] for x in docs if x.get('parentId') in ids_up(meta.get('parentId'))],
                               job=job_id(row, vid, night), queue_row=row['row'],
                               captions=row['captions'], hook_text=row['hook_text'], copies=row['copies']))
    for v in videos:
        for i in v['script_docs']: used[i] = by_id[i]
    return videos, problems, [dict(id=i, name=x.get('title', i)) for i, x in used.items()]


def links_text(r):
    out = []
    if r.get('link'): out.append(f"{r.get('upload_name', 'cut')}: {r['link']}")
    if r.get('link_captions'): out.append(f"{r.get('upload_name_captions', 'captions')}: {r['link_captions']}")
    out += [f'copy {k}: {u}' for k, u in enumerate(r.get('copies') or [], start=2)]
    return out


def finish(d, f, night_rows, night):
    by_row = {}
    for r in night_rows:
        if r.get('queue_row'): by_row.setdefault(r['queue_row'], []).append(r)
    for n, rs in sorted(by_row.items()):
        st = [r['status'] for r in rs]
        lines, notes = [], []
        for r in rs:
            if r['status'] in ('cut', 'already'):
                lines += links_text(r) if r['status'] == 'cut' else [f"{r['name']} (made earlier): {r.get('link', '')}"]
                if r['status'] == 'cut':
                    if r.get('caption_issue'): notes.append(f"{r['name']} captions: {r['caption_issue']}")
                    notes += [f"{r['name']}: {c}" for c in r.get('checks', [])[:3]]
            elif r['status'] == 'failed':
                notes.append(f"{r['name']} failed: {r.get('error', '')[:300]}")
        if 'failed' in st and not any(s in ('cut', 'already') for s in st): status = 'Failed'
        elif 'deferred' in st: status = 'Tomorrow'; notes.append('Time ran out; the rest goes first next night.')
        elif 'failed' in st or notes: status = 'Check'
        else: status = 'Done'
        text = '\n'.join(lines + (['Worth a look:'] + notes[:6] if notes else []))
        d.set_cells(f['id'], f'F{n}', [[status, text[:45000], night if status != 'Tomorrow' else '']])
        print(f'row {n}: {status}')


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict((a[2:].split('=', 1) + [''])[:2] for a in sys.argv[1:] if a.startswith('--'))
    night = os.environ.get('NIGHT') or datetime.date.today().isoformat()
    cmd = args[0] if args else ''
    if cmd == 'manifest':                         # no Drive token needed
        rows = json.load(open(args[1]))
        files = []
        for p in args[3:]:
            x = json.load(open(p))
            if isinstance(x, dict) and 'files' in x: x = x['files']
            files += x if isinstance(x, list) else [x]
        videos, problems, docs = build_manifest(rows, files, night)
        json.dump(dict(since='', videos=videos, scripts=docs, problems=problems), open(args[2], 'w'), indent=1)
        for v in videos: print(f"  + row {v['queue_row']}: {v['name']} -> {'/'.join(v['campaign'])}")
        for p in problems: print(f"  ! row {p['row']}: {p['why']}")
        print(f"{len(videos)} videos to cut from {len({v['queue_row'] for v in videos})} rows")
        sd = os.path.join(os.path.dirname(os.path.abspath(args[2])), 'scripts')
        missing = [x for x in docs if not os.path.exists(os.path.join(sd, x['id'] + '.txt'))]
        if missing:
            print(f"{len(missing)} script docs not saved yet (read with the connector, save as {sd}/<id>.txt):")
            for x in missing: print(f"  {x['id']}  {x['name']}")
        return
    d, f = open_sheet()
    if cmd == 'sheet':
        print('Edit queue:', f.get('webViewLink') or f['id'])
    elif cmd == 'pending':
        rows = pending(d, f, 'mark' in opt)
        json.dump(rows, open(args[1], 'w'), indent=1)
        for r in rows:
            print(f"  row {r['row']}: {len(r['videos'])} video(s), {len(r['folders'])} folder(s)"
                  + (f", notes: {r['notes'][:120]}" if r['notes'] else '') + (f" ({r['problem']})" if r.get('problem') else ''))
        print(f"{len(rows)} rows to do")
    elif cmd == 'finish':
        finish(d, f, json.load(open(args[1])), night)
    elif cmd == 'mark':
        d.set_cells(f['id'], f'F{int(args[1])}', [[args[2], args[3] if len(args) > 3 else '', night if args[2] in ('Done', 'Check') else '']])
    elif cmd == 'upload':
        n, paths = int(args[1]), args[2:]
        root = d.root(config.drive('output_folder_name', 'AI Cuts'))
        parent = d.path(root['id'], [p for p in opt.get('campaign', 'From the queue').split('/') if p.strip()])
        lines = []
        for p in paths:
            up = d.upload(p, os.path.basename(p), parent, dict(role='cut', src=opt.get('src', ''), queue_row=str(n)),
                          f'Edited from Edit queue row {n}. ' + opt.get('note', ''))
            lines.append(f"{up['name']}: {up.get('webViewLink', '')}")
        text = '\n'.join(lines + ([opt['note']] if opt.get('note') else []))
        d.set_cells(f['id'], f'F{n}', [[opt.get('status', 'Done'), text, night]])
        print('\n'.join(lines))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
