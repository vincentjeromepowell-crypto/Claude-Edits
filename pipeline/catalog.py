"""B-roll catalog: what's in the creator's B-roll Drive folder (config.json drive.broll_folder_id), so edits pick clips by what they show.

    python3 -I pipeline/catalog.py scan LIST.json WORKDIR      # download, measure, make a strip per file
    python3 -I pipeline/catalog.py sheets WORKDIR              # one contact sheet per folder, to describe from
    python3 -I pipeline/catalog.py find WORDS...               # search the catalog
    python3 -I pipeline/catalog.py get ID DEST                 # download one file
    python3 -I pipeline/catalog.py md                          # rewrite broll/CATALOG.md from catalog.json

LIST.json: [{"id", "folder", "name", "mime", "size"}], from a Drive search of the _B Roll folder
(`'<_B Roll id>' in ancestors`). Scanning keeps every description already written in broll/catalog.json
and only downloads files it hasn't measured; each download is deleted once its strip is made.

Each entry: id, folder, name, kind (video/image), seconds, w, h (as shown, after rotation), shape
(vertical/horizontal/square), fps, recorded (date only, never location), audio, dup_of, and by hand:
desc (what it shows), tags (words to find it by), use (where it fits), blur (names/amounts to hide).
"""
import json, os, subprocess, sys, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, 'broll', 'catalog.json')
URL = 'https://drive.usercontent.google.com/download?id={}&export=download&confirm=t'
HAND = ('desc', 'tags', 'use', 'blur', 'notes')


def load():
    return json.load(open(CATALOG)) if os.path.exists(CATALOG) else []


def save(rows):
    os.makedirs(os.path.dirname(CATALOG), exist_ok=True)
    rows.sort(key=lambda r: (r['folder'], r['name'].lower()))
    with open(CATALOG, 'w') as f:
        json.dump(rows, f, indent=1, ensure_ascii=False)
        f.write('\n')


def get(fid, dest):
    subprocess.run(['curl', '-sSfL', '--retry', '3', '-o', dest, URL.format(urllib.parse.quote(fid))], check=True)
    return dest


def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                          'format=duration:format_tags=creation_time:stream=codec_type,width,height,avg_frame_rate'
                          ':stream_side_data=rotation', '-of', 'json', path],
                         capture_output=True, text=True)
    j = json.loads(out.stdout or '{}')
    st = j.get('streams', [])
    v = next((s for s in st if s.get('codec_type') == 'video'), None)
    if not v:
        return None
    w, h = v['width'], v['height']
    rot = next((d.get('rotation', 0) for d in v.get('side_data_list', []) if 'rotation' in d), 0)
    if abs(rot) % 180 == 90:
        w, h = h, w
    fmt = j.get('format', {})
    dur = float(fmt.get('duration') or 0)
    n, _, d = (v.get('avg_frame_rate') or '0/1').partition('/')
    fps = round(float(n) / float(d or 1), 1) if float(d or 1) else 0
    return dict(w=w, h=h, seconds=round(dur, 1) if dur > 0.2 else 0, fps=fps if dur > 0.2 else 0,
                audio=any(s.get('codec_type') == 'audio' for s in st),
                recorded=(fmt.get('tags', {}).get('creation_time') or '')[:10])


def heic_to_jpg(path):
    """ffmpeg can't read iPhone HEIC photos; convert with pillow-heif (pip install pillow-heif). No metadata kept."""
    from PIL import Image, ImageOps
    import pillow_heif
    pillow_heif.register_heif_opener()
    out = path + '.jpg'
    ImageOps.exif_transpose(Image.open(path)).convert('RGB').save(out, quality=90)
    os.remove(path)
    return out


def strip(path, out, seconds, n=6, height=220):
    """n frames across the clip side by side, each labelled with its time; an image is one frame."""
    if not seconds:
        cmd = ['ffmpeg', '-v', 'error', '-y', '-i', path, '-frames:v', '1', '-vf', f'scale=-2:{2 * height}', out]
    else:
        ins, parts = [], []
        for i in range(n):
            t = seconds * (0.04 + 0.92 * i / (n - 1))
            ins += ['-ss', f'{t:.2f}', '-i', path]
            parts.append(f'[{i}:v]scale=-2:{height},setsar=1,drawtext=text={t:.0f}s:x=4:y=4:fontsize=22:'
                         f'fontcolor=white:box=1:boxcolor=black@0.6[f{i}]')
        cmd = ['ffmpeg', '-v', 'error', '-y', *ins, '-filter_complex',
               ';'.join(parts) + ';' + ''.join(f'[f{i}]' for i in range(n)) + f'hstack=inputs={n}',
               '-frames:v', '1', out]
    subprocess.run(cmd, check=True)


def scan(listfile, work):
    rows = {r['id']: r for r in load()}
    os.makedirs(os.path.join(work, 'strips'), exist_ok=True)
    os.makedirs(os.path.join(work, 'dl'), exist_ok=True)
    items = json.load(open(listfile))
    for k, it in enumerate(items, 1):
        r = rows.get(it['id'], {})
        sp = os.path.join(work, 'strips', it['id'] + '.jpg')
        r.update(id=it['id'], folder=it['folder'], name=it['name'])
        if r.get('kind') and os.path.exists(sp):
            rows[it['id']] = r
            continue
        dest = os.path.join(work, 'dl', it['id'])
        try:
            get(it['id'], dest)
            if it['name'].lower().endswith(('.heic', '.heif')):
                dest = heic_to_jpg(dest)
            p = probe(dest)
            if not p:
                r.update(kind='other')
            else:
                r.update(kind='video' if p['seconds'] else 'image', **p)
                r['shape'] = 'vertical' if p['h'] > 1.1 * p['w'] else 'horizontal' if p['w'] > 1.1 * p['h'] else 'square'
                strip(dest, sp, p['seconds'])
            r['bytes'] = os.path.getsize(dest)
        except Exception as e:
            r['error'] = str(e)[:200]
        finally:
            if os.path.exists(dest):
                os.remove(dest)
        for f in HAND:
            r.setdefault(f, '' if f != 'tags' else [])
        rows[it['id']] = r
        print(f"[{k}/{len(items)}] {it['folder']}/{it['name']}: {r.get('kind')} {r.get('seconds', '')}s "
              f"{r.get('w', '')}x{r.get('h', '')}", flush=True)
        save(list(rows.values()))
    # same size and length in another place = a copy; the _B Roll file counts as the original
    seen = {}
    for r in sorted(rows.values(), key=lambda r: (r['folder'].startswith('Campaigns/'), r['folder'], r['name'])):
        key = (r.get('bytes'), r.get('seconds'))
        r.pop('dup_of', None)
        if r.get('bytes') and key in seen:
            r['dup_of'] = seen[key]
        else:
            seen[key] = r['folder'] + '/' + r['name']
    save(list(rows.values()))


def sheets(work, per=8):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.load_default(size=26)
    by = {}
    for r in load():
        sp = os.path.join(work, 'strips', r['id'] + '.jpg')
        if os.path.exists(sp):
            by.setdefault(r['folder'], []).append((r, sp))
    os.makedirs(os.path.join(work, 'sheets'), exist_ok=True)
    for folder, items in by.items():
        photos = [x for x in items if not x[0].get('seconds')]
        items = [x for x in items if x[0].get('seconds')]
        grid(folder, photos, work, font)
        for p in range(0, len(items), per):
            chunk = items[p:p + per]
            ims = [Image.open(sp) for _, sp in chunk]
            W = max(1400, max(i.width for i in ims))
            H = sum(i.height + 40 for i in ims)
            sheet = Image.new('RGB', (W, H), 'white')
            d, y = ImageDraw.Draw(sheet), 0
            for (r, _), im in zip(chunk, ims):
                d.text((6, y + 6), f"{r['name']}  ·  {r.get('seconds') or 'image'}{'s' if r.get('seconds') else ''}"
                       f"  ·  {r.get('w')}x{r.get('h')}" + (f"  ·  copy of {r['dup_of']}" if r.get('dup_of') else ''),
                       fill='black', font=font)
                sheet.paste(im, (0, y + 40))
                y += im.height + 40
            name = folder.replace('/', ' - ') + (f' {p // per + 1}' if len(items) > per else '')
            sheet.save(os.path.join(work, 'sheets', name + '.jpg'), quality=80)
            print(os.path.join(work, 'sheets', name + '.jpg'))


def grid(folder, photos, work, font, cols=5, per=15):
    """Photos have one frame each: lay them out 5 across so a sheet holds 15 instead of 8."""
    from PIL import Image, ImageDraw
    cw, ch = 300, 400
    for p in range(0, len(photos), per):
        chunk = photos[p:p + per]
        rows = (len(chunk) + cols - 1) // cols
        sheet = Image.new('RGB', (cols * cw, rows * (ch + 36)), 'white')
        d = ImageDraw.Draw(sheet)
        for i, (r, sp) in enumerate(chunk):
            x, y = (i % cols) * cw, (i // cols) * (ch + 36)
            im = Image.open(sp)
            im.thumbnail((cw - 8, ch))
            sheet.paste(im, (x + 4, y + 36))
            d.text((x + 4, y + 4), r['name'], fill='black', font=font)
        n = len(photos) > per and f' {p // per + 1}' or ''
        out = os.path.join(work, 'sheets', folder.replace('/', ' - ') + ' photos' + n + '.jpg')
        sheet.save(out, quality=80)
        print(out)


def md():
    """broll/CATALOG.md for the B-roll folder, broll/CAMPAIGNS.md for campaign Assets and Overlays."""
    every = load()
    pages = [('CATALOG.md', 'B-roll catalog', [r for r in every if not r['folder'].startswith('Campaigns/')],
              'files in the B-roll Drive folder'),
             ('CAMPAIGNS.md', 'Campaign assets catalog', [r for r in every if r['folder'].startswith('Campaigns/')],
              "files in the campaigns' `Assets and Overlays` folders (Drafts and Review are left out)")]
    cell = lambda t: str(t).replace('|', '/').replace('\n', ' ')
    for fname, title, rows, what in pages:
        if not rows:                       # nothing scanned yet: a stub, so the page exists and says how to fill it
            with open(os.path.join(os.path.dirname(CATALOG), fname), 'w') as f:
                f.write(f'# {title}\n\nNo {what.split(" in ")[0]} yet. Ask Claude to scan the folder '
                        '(see `.claude/skills/video-edit/SKILL.md`, "B-roll catalog").\n')
            continue
        out = [f'# {title}', '',
               f'{sum(1 for r in rows if not r.get("dup_of"))} {what}, described from frames of each one. '
               'Made by `pipeline/catalog.py`; edit descriptions in `catalog.json` and run `catalog.py md`. '
               'In an overlay plan use `"src": "drive:<id>"`.', '']
        folder = None
        for r in rows:
            if r['folder'] != folder:
                folder = r['folder']
                out += ['', f"## {folder.replace('Campaigns/', '')}", '', '| File | Shows | Length | Use | Id |', '|---|---|---|---|---|']
            if r.get('kind') == 'google-vids':
                continue
            size = f"{r['seconds']} s" if r.get('seconds') else 'image' if r.get('kind') == 'image' else r.get('kind', '')
            if r.get('shape') and r['shape'] != 'vertical':
                size += f", {r['shape']}"
            use = r.get('use', '')
            if r.get('blur'):
                use += f" **Blur:** {r['blur']}"
            if r.get('notes'):
                use += f"; {r['notes']}"
            if r.get('dup_of'):
                use = f"copy of {r['dup_of']}"
            out.append(f"| {cell(r['name'])} | {cell(r.get('desc', ''))} | {size} | {cell(use)} | `{r['id']}` |")
        with open(os.path.join(os.path.dirname(CATALOG), fname), 'w') as f:
            f.write('\n'.join(out) + '\n')


def find(words):
    words = [w.lower() for w in words]
    hits = []
    for r in load():
        text = ' '.join([r['folder'], r['name'], r.get('desc', ''), ' '.join(r.get('tags', [])), r.get('use', '')]).lower()
        score = sum(w in text for w in words)
        if score and not r.get('dup_of'):
            hits.append((score, r))
    for s, r in sorted(hits, key=lambda x: -x[0])[:20]:
        print(f"{r['id']}  {r['folder']}/{r['name']}  {r.get('seconds') or 'image'}  {r.get('shape', '')}\n    {r.get('desc', '')}"
              + (f"\n    blur: {r['blur']}" if r.get('blur') else ''))


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'scan':
        scan(sys.argv[2], sys.argv[3])
    elif cmd == 'sheets':
        sheets(sys.argv[2])
    elif cmd == 'find':
        find(sys.argv[2:])
    elif cmd == 'md':
        md()
    elif cmd == 'get':
        get(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
