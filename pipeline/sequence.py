"""Shot sequence (no-voice videos): join clips, each for a set number of seconds, into one 1080x1920 30 fps video,
ready for overlays.py (text cards, cutaways) the same way as a talking-head cut.

    python3 -I pipeline/sequence.py PLAN.json OUTDIR

PLAN:
    {"shots": [{"src": "<file or drive:<id>>", "start": 2.0, "dur": 3.0, "crop": [x, y, w, h]?, "speed": 1.0?,
                "beat": "hook"}, ...],
     "audio": "silent" | "keep"}          # keep: each shot's own sound (default silent: music goes on later);
                                           # a shot with "mute": true is silent either way (B-roll he talked over)

- Each shot plays `dur` seconds of its source from `start` (at `speed`), filled and centre-cropped to 1080x1920.
  `crop` (fractions of the source) is applied first, e.g. to keep a whiteboard out.
- A silent video has no words for overlays.py to time against, so each shot's `beat` name is written into
  caption_words.json as one word spanning that shot. In the overlay plan, `"at": "hook"` comes on with that shot and
  `"until": "hook"` goes off at its end; text cards and cutaways then follow the cuts.
- Writes OUTDIR/<name>.mp4 (the joined shots), OUTDIR/cut.json (one segment) and OUTDIR/<name>_cut.mp4.
"""
import difflib, sys, os, json, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from overlays import from_drive  # noqa: E402

W, H = 1080, 1920


def main():
    plan = json.load(open(sys.argv[1])); outdir = sys.argv[2]; os.makedirs(outdir, exist_ok=True)
    beats = [x['beat'].lower() for x in plan['shots'] if x.get('beat')]
    for i, a in enumerate(beats):   # overlays.py matches words fuzzily: "stick" also finds "stick2" (S1, Dec 2026)
        for b in beats[i + 1:]:
            if a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.6:
                sys.exit(f'beat names too alike for overlays.py to tell apart: {a!r} / {b!r}; rename one (press / smooth)')
    name = os.path.basename(os.path.normpath(outdir)); P = lambda f: os.path.join(outdir, f)
    keep = plan.get('audio', 'silent') == 'keep'
    cmd, fl, cat, words, t = ['ffmpeg', '-v', 'error', '-y'], [], '', [], 0.0
    for i, s in enumerate(plan['shots']):
        src = from_drive(s['src']) if s['src'].startswith('drive:') else s['src']
        sp, dur = s.get('speed', 1.0), s['dur']
        cmd += ['-ss', f"{s.get('start', 0):.3f}", '-t', f"{dur * sp + 0.2:.3f}", '-i', src]
        crop = ''
        if s.get('crop'):
            cx, cy, cw, ch = s['crop']; crop = f'crop=iw*{cw}:ih*{ch}:iw*{cx}:ih*{cy},'
        n = round(dur * 30)
        fl.append(f"[{i}:v]setpts=(PTS-STARTPTS)/{sp},{crop}scale={W}:{H}:force_original_aspect_ratio=increase,"
                  f"crop={W}:{H},setsar=1,fps=30,trim=end_frame={n},setpts=PTS-STARTPTS[v{i}]")
        if keep and not s.get('mute'):
            fl.append(f"[{i}:a]asetpts=PTS-STARTPTS,atempo={sp},aresample=48000,aformat=channel_layouts=stereo,"
                      f"atrim=0:{n / 30:.4f},apad=whole_dur={n / 30:.4f}[a{i}]")
        else:
            fl.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{n / 30:.4f}[a{i}]")
        cat += f"[v{i}][a{i}]"
        if s.get('beat'):
            words.append(dict(w=s['beat'], s=round(t + 0.12, 3), e=round(t + n / 30 - 0.05, 3)))
        t += n / 30
    fl.append(cat + f"concat=n={len(plan['shots'])}:v=1:a=1[v][a]")
    out = P(name + '.mp4')
    subprocess.run(cmd + ['-filter_complex', ';'.join(fl), '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-crf', '16',
                          '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ar', '44100', out], check=True)
    frames = round(t * 30)
    json.dump(dict(name=name, raw=os.path.abspath(out), out=os.path.abspath(P(name + '_cut.mp4')), lines=[], keep=[], hook=None),
              open(P('result.json'), 'w'), indent=1)   # what captions.py / overlays.py read
    json.dump(dict(main=os.path.abspath(out), frames=frames, title=dict(lines=[]), captions=dict(cues=[]), images=[], stickers=[], videos=[], segments=[dict(
        start=0.0, vstart=0.0, astart=0.0, dur=round(t, 4), text='', k=0, out_t=0)]), open(P('cut.json'), 'w'))
    json.dump(words, open(P('caption_words.json'), 'w'))
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'render.py'), P('cut.json'), P(name + '_cut.mp4')], check=True,
                   stdout=subprocess.DEVNULL)
    print(f'done {P(name + "_cut.mp4")} ({t:.2f} s): ' + ', '.join(f"{w['w']}@{w['s']:.1f}" for w in words))


if __name__ == '__main__':
    main()
