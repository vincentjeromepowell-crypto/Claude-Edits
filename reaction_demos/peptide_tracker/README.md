# Peptide Tracker: reaction demos

Vertical 14 s videos: a 3 s reaction clip with the hook on top, then the 5-beat app demo with labels, highlight
boxes and the CTA. No audio (trending audio is added in the app when posting). Built by `pipeline/reaction_demo.py`
from `hooks.json` in this folder.

```
python3 -I pipeline/reaction_demo.py reaction_demos/peptide_tracker/hooks.json            # every hook
python3 -I pipeline/reaction_demo.py reaction_demos/peptide_tracker/hooks.json --only 4,5 # some hooks
python3 -I pipeline/reaction_demo.py reaction_demos/peptide_tracker/hooks.json --check    # checks only
```

Videos land in `output/peptide_tracker_rd/` as `PT_RD_01.mp4` ... with `batch_log.csv` and stills at
1.5 s, 5 s and 13 s of the hooks listed under `stills`. `batch_log.csv` in this folder is a copy of the last log.

## New hooks next week

Edit `hooks`: keep `id`, `text` (exact on-screen text) and `mood` (`surprised` for "Wait..." hooks, `relieved` for
"POV..." / "Me realizing/deleting..."). Run it. To force a clip on a hook, add `"clip": "<file name>"`.

## What stops a batch

- **Compliance.** Every hook, label and the CTA is checked against `compliance.banned_patterns` (topic words,
  dosing, equipment, compound and drug names, results and weight claims, prices, ratings, user counts; also
  letter-number swaps like `p3ptide`). `peptidetracker.ai` in the CTA is the one allowed exception. Any hit stops
  the batch and prints the layer and the word.
- **Reaction clips.** A clip is used only if its `check` is `"pass"`: someone looked at every frame for
  syringes, vials, needles, anything like one, visible text and logos. `--sheets` writes every frame of the 3 s
  used (after the crop) to `output/peptide_tracker_rd/_checks/clip_hookNN.jpg` for that look. On top of it, OCR
  reads every frame of the 3 s used; any readable word stops the batch. No clip is used twice in a batch, and
  each hook gets a clip of its mood.

## Reaction library (Drive: B-roll / Tech UGC Reaction)

`reaction_clips` lists every clip, with the verdict and why. Clips download from Drive by id when missing.
- **Pass:** the four shocked/surprised clips used for hooks 1, 2, 3, 7, plus mind-blown (spare). Several pass
  only with the `crop` set: the room has a whiteboard with handwriting, and the crop keeps it out of frame.
- **Fail:** cream beanie (Levi's patch), navy hoodie (lettered print), St. Louis hoodie, NEW YORK hoodie,
  white tee (whiteboard behind).
- **Missing:** no clip is relieved / "finally". Hooks 4, 5, 6, 8, 9 need 5 of them.

New clip: add it to `reaction_clips` with `drive_id`, `mood`, `start` (start of the best 3 s), `crop`
(`[x, y, w, h]` in the upright 1080x1920 frame, or `null`), then run with `--sheets`, look at the sheet,
and set `check` to `pass`.

## App screens

The four prepared screens from the Notion "Prepared Assets" page (downloaded by `url` when missing).
`crop` cuts the phone frame off; `corner_radius` paints the screen's rounded corners with its own colors.
Each beat's `box` (highlight) and `focus` (the point the push-in centers on) are pixels in the cropped screen.
They were placed from OCR word boxes: `--locate 01` prints them, `--boxes` draws each beat's box on its screen
into `_checks/` for a look. If the brand sends new screens, re-run both and update the boxes.

## Layout (1080x1920)

- Hook: white bold 72 px (68/64 if it needs it), black outline + shadow, max 3 lines, kept inside y 288-672.
- Labels: same style, 60 px, one line, centered at y 320 over a dark fade at the top of the demo.
- CTA: 44 px white bold on a 62% black pill, two lines, centered at y 1450 and between x 40 and x 940:
  clear of the bottom 300 px and the right 140 px. No "comment for the link" text.
- Highlight: rounded rectangle, 6 px white outline with a thin dark halo, no fill; it moves with the push-in.
- Timing: reaction 0-3 s; beats 2.1 s each, the last 2.6 s; hard cuts; push-in 100% to 108% (beats 1-2 are
  one continuous shot that pans down the Today screen).

## Clip rules (updated)
- `brands_allowed: true` (tech UGC): clips marked `brand_ok` may show brands; OCR text on them is logged, not failed. Whiteboard writing stays out (crop or skip).
- `mood_fallback` lists backup expressions per mood; exact-mood hooks are assigned first. `allow_reuse` lets a clip repeat only when the whole pool is used.
- Per clip `start` / `end`: the reaction must hold to the end of its window. The reaction is exactly that long (max 3 s); nothing is held or pushed in.
- `ocr_ignore`: OCR words reviewed by eye and cleared (listed with the reason in the clip note).
- Reaction length is per hook: exactly the clip window (`end - start`, max `timing.reaction`). No holds, freezes or push-ins; the demo starts when the reaction ends. A note is printed if a window is shorter than the hook's reading time (words / `reading_wps` + `reading_pad`).
