"""Read a reference reel: what its hook text says and looks like, how long it stays up, and where its overlays are.

  python3 -I pipeline/reference.py REF.mp4 OUTDIR

Writes, in OUTDIR:
  hook.jpg      the first 8 s at 2 frames a second: read the hook text off it, word for word
  sheet.jpg     the whole reel, a frame every 2 s with its time: overlays (screenshots, logos), text cards, cuts
  hook_rows.png the top of the frame at 1.5 s, full size, to check the measurements below
  reference.json the measurements

and prints:
  - each row of the on-screen text at the top: its height, the font size that gives it in our title style,
    and its colour (white or the measured colour);
  - when the top text goes off (the first time the top of the frame stops matching 1.5 s);
  - a ready-to-fill script block: Hook / On-screen text with {size colour} tags / Hook text until.

The tool measures; it doesn't read. Fill the words in from hook.jpg exactly as they appear on screen,
and the "until" words from the reel's transcript (Tokscript) at the time printed. Never write your own.
"""
import sys, os, json, subprocess, numpy as np, cv2

W, H = 1080, 1920
TOP = (120, 620)                      # where hook text sits in a 9:16 frame (reference: rows at 229-438)


def frame(path, t):
    p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{t:.2f}', '-i', path, '-frames:v', '1', '-vf', f'scale={W}:{H}',
                        '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True)
    return np.frombuffer(p.stdout, np.uint8).reshape(H, W, 3) if len(p.stdout) == W * H * 3 else None


def text_mask(im):
    """Text-like pixels: near white, or strongly coloured and bright (green $90/hr), next to a dark outline."""
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    white = im.min(2) > 215
    colour = (hsv[..., 1] > 150) & (hsv[..., 2] > 170)
    dark = cv2.dilate((im.max(2) < 60).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0     # outline nearby
    return (white | colour) & dark


def rows(im):
    m = text_mask(im)[TOP[0]:TOP[1]]
    on = np.where(m.sum(1) > 4)[0]
    if not len(on): return []
    runs, s, p = [], on[0], on[0]
    for r in on[1:]:
        if r > p + 3: runs.append((s, p)); s = r
        p = r
    runs.append((s, p))
    out = []
    for a, b in runs:
        if b - a < 12: continue                                     # specks, not a row of text
        band = m[a:b + 1]; xs = np.where(band.any(0))[0]
        px = im[TOP[0] + a:TOP[0] + b + 1][band]
        hsv = cv2.cvtColor(px.reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3)
        sat = hsv[:, 1] > 150
        if sat.mean() > 0.3:
            c = np.median(px[sat], 0).astype(int); colour = '#%02X%02X%02X' % (c[2], c[1], c[0])
        else:
            colour = 'white'
        h = int(b - a + 1)
        out.append(dict(top=int(TOP[0] + a), bottom=int(TOP[0] + b), x0=int(xs.min()), x1=int(xs.max()),
                        height=h, size=round(h * 1.04), colour=colour))
    return out


def named(colour):
    """A tag colour: the name from hooktext's set when within 60 (RGB distance) of it, else the hex."""
    if colour == 'white': return colour
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from hooktext import COLORS
    rgb = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)])
    name, d = min(((n, np.linalg.norm(rgb(colour) - rgb(v))) for n, v in COLORS.items()), key=lambda x: x[1])
    return name if d <= 60 else colour


def main():
    ref, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', ref],
                               capture_output=True, text=True).stdout)
    P = lambda f: os.path.join(out, f)
    dt = "drawtext=text='%{eif\\:t\\:d}s':x=6:y=6:fontsize=34:fontcolor=yellow:box=1:boxcolor=black@0.6"
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-t', '8', '-i', ref, '-vf', f'fps=2,scale=360:640,{dt},tile=8x2',
                    '-frames:v', '1', P('hook.jpg')], check=True)
    n = int(dur // 2) + 1; cols = 11
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', ref, '-vf', f'fps=0.5,scale=240:427,{dt},tile={cols}x{(n + cols - 1) // cols}',
                    '-frames:v', '1', P('sheet.jpg')], check=True)
    f0 = frame(ref, 1.5)
    cv2.imwrite(P('hook_rows.png'), f0[TOP[0]:TOP[1]])
    R = rows(f0)
    # when the top text goes off: the top band's text pixels stop matching 1.5 s
    m0 = text_mask(f0)[TOP[0]:TOP[1]]; off = None
    t = 2.0
    while R and t < dur:
        f = frame(ref, t)
        if f is None: break
        m = text_mask(f)[TOP[0]:TOP[1]]
        iou = (m & m0).sum() / max(1, (m | m0).sum())
        if iou < 0.3:
            off = t; break
        t += 0.5
    json.dump(dict(duration=round(dur, 2), rows=R, hook_off=off), open(P('reference.json'), 'w'), indent=1)
    print(f'{ref}: {dur:.1f} s')
    if not R:
        print('no text found at the top at 1.5 s: read hook.jpg (the hook may sit elsewhere, or there is none)')
    for i, r in enumerate(R):
        print(f"  row {i + 1}: y {r['top']}-{r['bottom']}, {r['height']} px tall → size={r['size']}, {r['colour']}")
    if R:
        print(f"  top text goes off at ~{off:.1f} s" if off else '  top text stays up to the end')
        tags = []
        for r in R:
            c = named(r['colour'])
            tags.append('{size=%d%s}<row %d words>' % (r['size'], '' if c == 'white' else ' ' + c, len(tags) + 1))
        print('\nScript block (fill in the words from hook.jpg; the until words from the transcript at that time):')
        print('  Hook: <your spoken hook, as you recorded it>')
        print('  On-screen text: ' + ' / '.join(tags))
        if off: print(f'  Hook text until: <the words the reference says at ~{off:.1f} s>')
    print(f'\nLook at {P("hook.jpg")} and {P("sheet.jpg")} before writing anything.')


if __name__ == '__main__':
    main()
