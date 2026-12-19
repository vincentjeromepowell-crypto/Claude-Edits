"""Clone composite (two takes from a locked tripod): the front clone, cut out with the matting model, over the back take.

The CapCut recipe from the scripts ("take 2 on the main track, take 1 on the overlay, Remove background, trim the overlay
where the front clone walks out of frame"), done in one pass:

    python3 -I pipeline/clone.py PLAN.json OUTDIR

PLAN:
    {"front": "<take 1 file>",                       # the clone in front (cut out)
     "back":  "<take 2 file>",                       # the background take, played whole under it
     "front_parts": [[5.0, 6.3], [23.7, 25.0], ...], # seconds of take 1 to keep, in order (his lines, then the exit)
     "back_parts":  [[0, 7, 0.8], [7, 13, 1.5], [13, 17.4]],   # [start, end, speed] of take 2, in order
     "back_volume": 0.4,                             # take 2's own sound under the front clone's voice
     "back_from": 2.75}                              # optional: seconds of the joined front parts shown as filmed
                                                     # (his own room behind him) before take 2 starts underneath,
                                                     # so the back clone walks in later without slowing him down

- The front parts are joined (jump cuts on the front clone only); the back take runs on underneath without a cut,
  so the back clone keeps walking up while the front one talks. Speed < 1 slows the back clone's walk-up so he
  reaches the stool after the front clone has left; > 1 tightens a slow bit (the glasses swap).
- The front clone is matted (Robust Video Matting, as greenscreen.py) and laid over the back take frame by frame.
  When the front parts end, the back take plays alone.
- Sound: the front parts' own audio, plus the back take's at back_volume, throughout.
- Writes OUTDIR/<name>.mp4 (1080x1920, 30 fps) plus front.mp4, back.mp4 and matte.mkv for checking.
  Text, picture-in-picture and the rest go on with overlays.py: OUTDIR is set up as a one-segment cut
  (cut.json), so `captions.py OUTDIR` (for the word times) and `overlays.py OUTDIR plan.json` work on it.
"""
import sys, os, json, subprocess, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from greenscreen import frames_of, model_path  # noqa: E402

W, H = 1080, 1920
VF = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30"


def run(cmd):
    subprocess.run(cmd, check=True)


def join(src, parts, out, audio=True):
    """parts [[s, e(, speed)]] of src, joined into out at 1080x1920 30 fps. Each part is its own seeked input:
    trimming one decoded stream per part kept the whole take in memory and was killed (OOM, Dec 2026)."""
    cmd, fl, cat = ['ffmpeg', '-v', 'error', '-y'], [], ''
    for i, p in enumerate(parts):
        s, e, sp = (p + [1.0])[:3]
        cmd += ['-ss', f'{s:.3f}', '-t', f'{e - s:.3f}', '-i', src]
        fl.append(f"[{i}:v]setpts=(PTS-STARTPTS)/{sp},{VF}[v{i}]")
        if audio:
            at = 'atempo=%.4f' % sp if sp != 1 else 'anull'
            fl.append(f"[{i}:a]asetpts=PTS-STARTPTS,{at},aresample=48000,aformat=channel_layouts=stereo,"
                      f"afade=t=in:d=0.01,afade=t=out:st={(e - s) / sp - 0.01:.3f}:d=0.01[a{i}]")
        cat += f"[v{i}]" + (f"[a{i}]" if audio else '')
    fl.append(cat + f"concat=n={len(parts)}:v=1:a={int(audio)}" + ("[v][a]" if audio else "[v]"))
    run(cmd + ['-filter_complex', ';'.join(fl), '-map', '[v]']
        + (['-map', '[a]', '-c:a', 'aac', '-b:a', '192k'] if audio else ['-an'])
        + ['-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', out])


def duration(p):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                                capture_output=True, text=True).stdout)


def matte(front, out, kind='hq'):
    import onnxruntime as ort
    s = ort.InferenceSession(model_path(kind), providers=['CPUExecutionProvider'])
    rec = [np.zeros((1, 1, 1, 1), np.float32)] * 4; ds = np.array([0.25], np.float32)
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', f'{W}x{H}', '-r', '30',
                            '-i', '-', '-c:v', 'ffv1', out], stdin=subprocess.PIPE)
    t0, n = time.time(), 0
    for fr in frames_of(front):
        x = fr.transpose(2, 0, 1)[None].astype(np.float32) / 255
        _, pha, *rec = s.run(None, dict(src=x, r1i=rec[0], r2i=rec[1], r3i=rec[2], r4i=rec[3], downsample_ratio=ds))
        enc.stdin.write((pha[0, 0] * 255 + 0.5).astype(np.uint8).tobytes()); n += 1
        if n % 60 == 0: print(f'  matte {n} frames, {n / (time.time() - t0):.1f} fps', flush=True)
    enc.stdin.close(); enc.wait()


def main():
    plan_path, outdir = sys.argv[1], sys.argv[2]
    plan = json.load(open(plan_path)); os.makedirs(outdir, exist_ok=True)
    name = os.path.basename(os.path.normpath(outdir))
    P = lambda f: os.path.join(outdir, f)
    join(plan['front'], plan['front_parts'], P('front.mp4'))
    join(plan['back'], plan['back_parts'], P('back.mp4'))
    if not os.path.exists(P('matte.mkv')) or os.path.getmtime(P('matte.mkv')) < os.path.getmtime(P('front.mp4')):
        matte(P('front.mp4'), P('matte.mkv'), plan.get('model', 'hq'))
    nf, nb = round(duration(P('front.mp4')) * 30), round(duration(P('back.mp4')) * 30)
    b0 = round(plan.get('back_from', 0) * 30)          # frames of the front take shown as filmed, before the back take starts
    total = max(nf, b0 + nb)
    print(f'front {nf / 30:.2f} s, back {nb / 30:.2f} s → {total / 30:.2f} s')
    raw = P(name + '_comp.mp4')
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', '30',
                            '-i', '-', '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', raw],
                           stdin=subprocess.PIPE)
    F, A, B = frames_of(P('front.mp4')), frames_of(P('matte.mkv'), gray=True), frames_of(P('back.mp4'))
    last_b = None
    for i in range(total):
        f, a = next(F, None), next(A, None)
        if i < b0:                                     # before the back clone's take starts: the front take as filmed
            enc.stdin.write(f.tobytes()); continue
        b = next(B, None); b = last_b if b is None else b; last_b = b
        if f is not None and a is not None:
            al = (a.astype(np.float32) / 255)[..., None]
            b = (f * al + b * (1 - al) + 0.5).astype(np.uint8)
        enc.stdin.write(b.tobytes())
    enc.stdin.close(); enc.wait()
    vol = plan.get('back_volume', 0.4)
    out = P(name + '.mp4')
    run(['ffmpeg', '-v', 'error', '-y', '-i', raw, '-i', P('front.mp4'), '-i', P('back.mp4'), '-filter_complex',
         f"[1:a]apad[fa];[2:a]volume={vol},adelay={b0 * 1000 // 30}:all=1,apad[ba];[fa][ba]amix=inputs=2:normalize=0:duration=first,atrim=0:{total / 30:.3f}[a]",
         '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ar', '44100', '-shortest', out])
    # a one-segment "cut" of the composite, so captions.py and overlays.py can run on OUTDIR
    json.dump(dict(name=name, raw=os.path.abspath(out), out=os.path.abspath(P(name + '_cut.mp4')), lines=[], keep=[], hook=None),
              open(P('result.json'), 'w'), indent=1)   # what captions.py / overlays.py read
    json.dump(dict(main=os.path.abspath(out), frames=total, title=dict(lines=[]), captions=dict(cues=[]), images=[], stickers=[], videos=[], segments=[dict(
        start=0.0, vstart=0.0, astart=0.0, dur=round(total / 30, 4), text='', k=0, out_t=0)]), open(P('cut.json'), 'w'))
    run([sys.executable, '-I', os.path.join(HERE, 'render.py'), P('cut.json'), P(name + '_cut.mp4')])
    print('done', P(name + '_cut.mp4'))


if __name__ == '__main__':
    main()
