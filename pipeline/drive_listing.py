"""Turn Drive connector search results into the overnight runner's manifest.

The overnight session lists Drive with the Google Drive connector (it can read everything; the runner's
own token can't), saves the raw search results as JSON files, and runs:

  python3 -I pipeline/drive_listing.py manifest.json RESULT.json [RESULT.json ...] [--since=YYYY-MM-DD]

Each RESULT.json is a connector search_files result ({"files": [...]}) or a plain list of file records.
Give it both the folder search (so paths can be worked out) and the video search. Folder records may
also be a {id: {title, parentId}} map built from get_file_metadata calls.

A video goes in the manifest when:
  - it is under the UGC Deals root (overnight.json "drive_root_id"),
  - it sits in a raw-footage folder ("1-Drafts", "1_Drafts", or a subfolder of one),
  - no part of its path is skipped (overnight.json "skip_folders", e.g. _Archive),
  - its name doesn't match "skip_names" (e.g. "reference": a finished reference edit, not a raw),
  - it was created on or after --since (default: overnight.json "start_date").
"""
import sys, os, re, json

HERE = os.path.dirname(os.path.abspath(__file__))


def load_config():
    return json.load(open(os.path.join(HERE, 'overnight.json')))


def records(paths):
    out = []
    for p in paths:
        d = json.load(open(p))
        if isinstance(d, dict) and 'files' in d: d = d['files']
        if isinstance(d, dict):              # {id: {title, parentId}} folder map
            d = [dict(id=k, mimeType='application/vnd.google-apps.folder', **v) for k, v in d.items()]
        out += d
    return out


def build(files, cfg, since):
    root = cfg['drive_root_id']
    folders = {f['id']: f for f in files if f.get('mimeType') == 'application/vnd.google-apps.folder'}
    drafts = re.compile(cfg['drafts_folder_regex'], re.I)
    skip_f = [s.lower() for s in cfg.get('skip_folders', [])]
    skip_n = [s.lower() for s in cfg.get('skip_names', [])]

    def chain(pid):
        """Folder titles from the root down to pid, or None if pid isn't under the root (or a parent is unknown)."""
        names, seen = [], set()
        while pid != root:
            if pid not in folders or pid in seen: return None
            seen.add(pid); names.append(folders[pid]['title']); pid = folders[pid].get('parentId')
        return list(reversed(names))

    picked, skipped, seen_ids = [], [], set()
    for f in files:
        if not str(f.get('mimeType', '')).startswith('video/') or f['id'] in seen_ids or f.get('trashed'): continue
        seen_ids.add(f['id'])
        parts = chain(f.get('parentId'))
        why = None
        if parts is None: why = 'not under the root, or its folder is missing from the listing'
        elif not any(drafts.fullmatch(p.strip()) for p in parts): why = 'not in a drafts folder'
        elif any(p.lower() in skip_f for p in parts): why = 'in a skipped folder'
        elif any(s in f['title'].lower() for s in skip_n): why = 'name is skipped'
        elif f.get('createdTime', '9')[:10] < since: why = f'created before {since}'
        if why:
            skipped.append(dict(name=f['title'], why=why)); continue
        i = next(k for k, p in enumerate(parts) if drafts.fullmatch(p.strip()))
        picked.append(dict(id=f['id'], name=f['title'], path='/'.join(parts),
                           campaign=parts[:i] + parts[i + 1:],          # mirror path in the output tree
                           created=f.get('createdTime', ''), size=int(f.get('fileSize') or 0)))
    picked.sort(key=lambda v: v['created'])
    return picked, skipped


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict(a[2:].split('=', 1) for a in sys.argv[1:] if a.startswith('--') and '=' in a)
    cfg = load_config()
    since = opt.get('since', cfg['start_date'])
    picked, skipped = build(records(args[1:]), cfg, since)
    json.dump(dict(since=since, videos=picked), open(args[0], 'w'), indent=1)
    for v in picked:
        print(f"  + {v['path']}/{v['name']}  ({v['size'] / 1e6:.0f} MB, {v['created'][:10]})")
    why = {}
    for s in skipped: why[s['why']] = why.get(s['why'], 0) + 1
    print(f"{len(picked)} raws to cut since {since}; skipped " + (', '.join(f'{n} {w}' for w, n in why.items()) or 'none'))


if __name__ == '__main__':
    main()
