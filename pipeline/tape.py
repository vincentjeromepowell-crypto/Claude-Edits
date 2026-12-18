"""Taped-mouth split-screen format (Arnold "watch me do ... with one hand", Dec 2026).

  python3 -I pipeline/tape.py PLAN.json OUTDIR

Layout, measured from the brief's reference (Watch me do what a personal.mp4, 20.4 s, music only):
  0 - hook_s:   the taping clip full screen, the hook text at the top (white, black outline);
  hook_s - end: split screen. Top 1080x960: him at the laptop, tape on, head in hand.
                Bottom 1080x960: the app recording, then stills, each scaled to fill and cropped from its centre
                (crop_y moves the window: 0 top, 0.5 centre, 1 bottom).
                Captions sit at the top of the bottom half (baseline ~1040), one at a time.
  Audio: the music file only (the format has no talking).

PLAN: {"music": file, "font": ttf,
       "videos": [{"name", "hook", "tape": file, "tape_in": s, "split_in": s, "hook_s": 3, "dur": 20,
                   "top_y": px of the 1920 tall clip where the top window starts,
                   "bottom": [{"src", "start"?, "dur", "crop_y"?}],
                   "captions": [[text, t_in, t_out], ...]}]}
Every caption's words come from the script doc; this file only places them.
"""
import sys, os, json, subprocess
from PIL import Image, ImageDraw, ImageFont

W, H, HALF = 1080, 1920, 960
FONT = '/usr/local/share/fonts/edit/TikTokSans-standard.ttf'


def text_png(text, path, size, max_w=960, stroke=5, axes=(12, 100, 600, 0)):
    """Centred rows, wrapped to max_w, white with a black outline, on a transparent full-width strip."""
    f = ImageFont.truetype(FONT, size)
    try: f.set_variation_by_axes(list(axes))
    except Exception: pass
    d = ImageDraw.Draw(Image.new('L', (1, 1)))
    def wrap(mw):
        rows, cur = [], ''
        for w in text.split():
            t = (cur + ' ' + w).strip()
            if d.textlength(t, font=f) > mw and cur: rows.append(cur); cur = w
            else: cur = t
        return rows + [cur]
    rows = wrap(max_w); mw = max_w
    while len(rows) > 1 and mw > 300:       # balance the rows: no word left alone on the last one ("for / $0")
        nxt = wrap(mw - 20)
        if len(nxt) > len(rows): break
        rows, mw = nxt, mw - 20
    lh = round(size * 1.18); im = Image.new('RGBA', (W, lh * len(rows) + 2 * stroke + 10), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    for i, r in enumerate(rows):
        dr.text((W / 2, stroke + 4 + i * lh), r, font=f, fill='white', anchor='ma', stroke_width=stroke, stroke_fill='black')
    im.save(path); return im.size[1]


def build(v, P, out, tmp):
    os.makedirs(tmp, exist_ok=True)
    hs, dur = v.get('hook_s', 3.0), v.get('dur', 20.0); sd = dur - hs
    cmd = ['ffmpeg', '-v', 'error', '-y']; fl = []; n = 0
    def inp(*a):
        nonlocal n; cmd.extend(a); n += 1; return n - 1
    a = inp('-ss', str(v['tape_in']), '-t', str(hs + 0.5), '-i', v['tape'])
    fl.append(f"[{a}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,trim=end_frame={round(hs * 30)},setpts=PTS-STARTPTS,setsar=1[full]")
    b = inp('-ss', str(v['split_in']), '-t', str(sd + 0.5), '-i', v['tape'])
    fl.append(f"[{b}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},crop={W}:{HALF}:0:{v.get('top_y', 400)},fps=30,"
              f"trim=end_frame={round(sd * 30)},setpts=PTS-STARTPTS,setsar=1[top]")
    parts = []; left = sd
    for k, s in enumerate(v['bottom']):
        d = min(s['dur'], left); left -= d
        if d <= 0: break
        cy = s.get('crop_y', 0.5)
        fit = f"scale={W}:{HALF}:force_original_aspect_ratio=increase,crop={W}:{HALF}:(iw-{W})/2:(ih-{HALF})*{cy},setsar=1,fps=30"
        if s['src'].lower().endswith(('.png', '.jpg', '.jpeg')):
            i = inp('-loop', '1', '-t', str(d + 0.2), '-i', s['src'])
        else:
            i = inp('-ss', str(s.get('start', 0)), '-t', str(d + 0.5), '-i', s['src'])
        fl.append(f"[{i}:v]{fit},tpad=stop_mode=clone:stop_duration={d},trim=end_frame={round(d * 30)},setpts=PTS-STARTPTS[b{k}]")
        parts.append(f'[b{k}]')
    fl.append(''.join(parts) + f"concat=n={len(parts)}:v=1:a=0[bot]")
    fl.append("[top][bot]vstack=inputs=2[split]")
    fl.append("[full][split]concat=n=2:v=1:a=0,format=yuv420p[base]")
    cur = 'base'
    hook_png = os.path.join(tmp, 'hook.png'); text_png(v['hook'], hook_png, 64, max_w=900, stroke=4)
    hi = inp('-i', hook_png)
    fl.append(f"[{cur}][{hi}:v]overlay=0:{v.get('hook_y', 250)}:enable='lt(t,{hs})'[h]"); cur = 'h'
    for k, (t, t0, t1) in enumerate(v['captions']):
        pth = os.path.join(tmp, f'cap{k}.png'); text_png(t, pth, 58, max_w=1000, stroke=7, axes=(18, 105, 560, 0))
        ci = inp('-i', pth)
        fl.append(f"[{cur}][{ci}:v]overlay=0:{v.get('cap_y', HALF + 40)}:enable='between(t,{t0},{t1})'[c{k}]"); cur = f'c{k}'
    m = inp('-i', P['music'])
    fl.append(f"[{m}:a]atrim=0:{dur},asetpts=PTS-STARTPTS,afade=t=out:st={dur - 0.6}:d=0.6,aresample=48000[a]")
    cmd += ['-filter_complex', ';'.join(fl), '-map', f'[{cur}]', '-map', '[a]', '-t', str(dur),
            '-c:v', 'libx264', '-crf', '18', '-preset', 'fast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k',
            '-movflags', '+faststart', out]
    subprocess.run(cmd, check=True)


def main():
    P = json.load(open(sys.argv[1])); OUT = sys.argv[2]; os.makedirs(OUT, exist_ok=True)
    only = [a.split('=', 1)[1] for a in sys.argv[3:] if a.startswith('--only=')]
    for v in P['videos']:
        if only and v['name'] not in only[0].split(','): continue
        out = os.path.join(OUT, v['name'] + '.mp4')
        build(v, P, out, os.path.join(OUT, '.tmp', v['name'])); print('done', out)


if __name__ == '__main__':
    main()
