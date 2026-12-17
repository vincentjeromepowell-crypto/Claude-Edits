"""Sounds library: songs and trending sounds ripped from TikTok / Instagram posts, catalogued, and mixed under a cut.

Getting a sound (Claude does steps 1-2 for him):
  1. Tokscript `download_video` on the TikTok / Reel link -> a download_url (good for an hour).
  2. python3 -I pipeline/sounds.py add <download_url> --source=<post link> --title="..." --artist="..." --tags="calm,piano"
     Saves the audio as output/_sounds/<id>.m4a (no re-encode when the post's audio is AAC), measures its length and
     loudness, checks it for speech (a creator talking over the song makes it unusable as a bed), and adds a row to
     sounds/catalog.json (committed). The audio itself isn't committed: in a new session, `sounds.py path <id>`
     says it's missing and the row's `source` link is ripped again the same way.

Finding one:  python3 -I pipeline/sounds.py find calm piano       (words from title, artist, tags, notes)
              python3 -I pipeline/sounds.py list
Using one:    python3 -I pipeline/sounds.py mix output/<batch>/<video> <id or file> [--volume=0.18] [--start=12.5] [--fade=1.5]
     Puts the song under his voice for the whole cut. Volume is relative to his voice's loudness (the raw's), so 0.18
     sits about 15 dB under him whatever the song's mastering (the 15-20 % his script docs ask for), starting
     `start` seconds into the song, fading out over the last `fade` seconds. Stored in cut.json ("music") and
     music.json, so overlays, greenscreen, captions and recuts keep it. --volume=0 takes it off.
"""
import sys, os, json, subprocess, re, time, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CAT = os.path.join(ROOT, 'sounds', 'catalog.json')
LIB = os.path.join(ROOT, 'output', '_sounds')
VOLUME, FADE = 0.18, 1.5


def load():
    return json.load(open(CAT)) if os.path.exists(CAT) else []


def save(rows):
    os.makedirs(os.path.dirname(CAT), exist_ok=True)
    json.dump(rows, open(CAT, 'w'), indent=1, ensure_ascii=False)
    md = ['# Sounds library', '', 'Ripped from TikTok / Instagram posts with Tokscript. Audio lives in `output/_sounds/` '
          '(not committed); rip `source` again in a new session. `pipeline/sounds.py` adds, finds and mixes them.', '',
          '| id | title | artist | length | tags | speech | source | used in |', '|---|---|---|---|---|---|---|---|']
    for r in rows:
        md.append(f"| {r['id']} | {r.get('title', '')} | {r.get('artist', '')} | {r['dur']:.0f} s | {', '.join(r.get('tags', []))} "
                  f"| {'⚑ yes' if r.get('speech') else 'no'} | {r.get('source', '')} | {', '.join(r.get('used', []))} |")
    open(os.path.join(os.path.dirname(CAT), 'CATALOG.md'), 'w').write('\n'.join(md) + '\n')


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:40]


def probe(path):
    j = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path],
                                  capture_output=True, text=True, check=True).stdout)
    a = next((s for s in j['streams'] if s['codec_type'] == 'audio'), None)
    return a, float(j['format']['duration'])


def loudness(path):
    """Integrated loudness (LUFS), from ffmpeg's ebur128."""
    err = subprocess.run(['ffmpeg', '-nostats', '-i', path, '-vn', '-af', 'ebur128', '-f', 'null', '-'],
                         capture_output=True, text=True).stderr
    m = re.findall(r'I:\s+(-?[\d.]+) LUFS', err)
    return float(m[-1]) if m else None


def speech(path):
    """Words heard in the first 60 s (speech model): a creator talking over the song shows up here; sung lyrics too,
    so it's a flag to check, not a verdict."""
    from faster_whisper import WhisperModel
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-t', '60', '-i', path, '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'],
                         capture_output=True, check=True).stdout
    import numpy as np
    a = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    segs, _ = WhisperModel('small', device='cpu', compute_type='int8').transcribe(a, language='en', vad_filter=True)
    return ' '.join(s.text.strip() for s in segs if s.no_speech_prob < 0.5).strip()


def add(url, source='', title='', artist='', tags='', notes=''):
    os.makedirs(LIB, exist_ok=True)
    tmp = os.path.join(LIB, f'.dl_{int(time.time())}')
    if os.path.exists(url): tmp = url
    else: subprocess.run(['curl', '-sSfL', '-o', tmp, url], check=True)
    a, dur = probe(tmp)
    if not a: raise SystemExit('no audio in that file')
    rid = slug(f"{title or 'sound'}-{artist}") or 'sound'
    rid += '-' + hashlib.sha1((source or url).encode()).hexdigest()[:6]
    out = os.path.join(LIB, rid + '.m4a')
    codec = ['-c:a', 'copy'] if a['codec_name'] == 'aac' else ['-c:a', 'aac', '-b:a', '192k']
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-vn', '-map', '0:a:0'] + codec + [out], check=True)
    if tmp != url: os.remove(tmp)
    heard = speech(out)
    rows = [r for r in load() if r['id'] != rid]
    row = dict(id=rid, title=title, artist=artist, tags=[t.strip() for t in tags.split(',') if t.strip()], notes=notes,
               source=source, dur=round(dur, 2), lufs=loudness(out), speech=heard[:200], added=time.strftime('%Y-%m-%d'),
               used=[])
    rows.append(row); save(rows)
    print(f"{rid}: {dur:.1f} s, {row['lufs']} LUFS → {out}")
    if heard: print(f"  ⚑ words heard (talking over the song, or sung lyrics?): {heard[:120]}")
    return row


def path(ref):
    """Local file of a sound id (or a file path as is)."""
    if os.path.exists(ref): return os.path.abspath(ref)
    p = os.path.join(LIB, ref + '.m4a')
    if os.path.exists(p): return p
    r = next((r for r in load() if r['id'] == ref), None)
    if r: raise SystemExit(f"{ref} isn't downloaded in this session: rip {r['source']} again with Tokscript, then "
                           f"sounds.py add <download_url> --source={r['source']} --title=\"{r['title']}\" --artist=\"{r['artist']}\"")
    raise SystemExit(f'no sound or file {ref}')


def find(words):
    ws = [w.lower() for w in words]
    hits = []
    for r in load():
        hay = ' '.join([r['id'], r.get('title', ''), r.get('artist', ''), r.get('notes', '')] + r.get('tags', [])).lower()
        n = sum(w in hay for w in ws)
        if n: hits.append((n, r))
    for n, r in sorted(hits, key=lambda x: -x[0]):
        print(f"{r['id']}  {r.get('title', '')} - {r.get('artist', '')}  {r['dur']:.0f} s  [{', '.join(r.get('tags', []))}]"
              + ('  ⚑ speech' if r.get('speech') else ''))


def mix(d, ref, volume=VOLUME, start=0.0, fade=FADE):
    """Store the music in cut.json / music.json and re-render the cut (and the captioned copy)."""
    P = lambda f: os.path.join(d, f)
    spec = json.load(open(P('cut.json'))); res = json.load(open(P('result.json')))
    if volume <= 0:
        spec.pop('music', None)
        if os.path.exists(P('music.json')): os.remove(P('music.json'))
    else:
        src = path(ref)
        row = next((r for r in load() if r['id'] == ref), None)
        M = dict(ref=ref, src=src, volume=volume, start=start, fade=fade,
                 lufs=row['lufs'] if row and row.get('lufs') is not None else loudness(src),
                 voice_lufs=loudness(P('audio.wav')))
        spec['music'] = M; json.dump(M, open(P('music.json'), 'w'), indent=1)
        rows = load()
        for r in rows:
            if r['id'] == ref and res['name'] not in r['used']: r['used'].append(res['name']); save(rows)
    json.dump(spec, open(P('cut.json'), 'w'))
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'render.py'), P('cut.json'), res['out'], '--fast'], check=True)
    if os.path.exists(P('captions.json')):
        y = json.load(open(P('greenscreen.json')))['captions_y'] if os.path.exists(P('greenscreen.json')) else json.load(open(P('captions.json')))['baseline']
        subprocess.run([sys.executable, '-I', os.path.join(HERE, 'captions.py'), d, '--fast', f'--baseline={y}'], check=True)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict((a[2:].split('=', 1) + [''])[:2] for a in sys.argv[1:] if a.startswith('--'))
    cmd = args[0] if args else 'list'
    if cmd == 'add':
        add(args[1], opt.get('source', ''), opt.get('title', ''), opt.get('artist', ''), opt.get('tags', ''), opt.get('notes', ''))
    elif cmd == 'find': find(args[1:])
    elif cmd == 'list': find([''])
    elif cmd == 'path': print(path(args[1]))
    elif cmd == 'mix':
        mix(os.path.abspath(args[1]), args[2], float(opt.get('volume', VOLUME)), float(opt.get('start', 0)), float(opt.get('fade', FADE)))
    else: print(__doc__)


if __name__ == '__main__':
    main()
