# Talking-head edit pipeline (SideShift reference rebuild)

This is a proof that the reference edit can be rebuilt from the raw take plus the original assets.
The rendered result is not committed; it lives in `output/`, which git ignores.

## Result

| Check | Result |
|---|---|
| Length / format | 45.27 s, 1358 frames, 1080×1920, 30 fps, AAC 44.1 kHz stereo (same as reference) |
| Cut list | 20 cuts from the 2:52 raw take, each frame-exact |
| A-roll pixel error vs reference | 1.6 / 255 (compression noise level) |
| Audio | 0.99 correlation, 0 ms offset, loudness −22.97 dB vs −22.93 dB |
| Overlays (logo, dropshipping, hacker, site, payouts, earnings, app scroll, training clip) | 1.3–5.5 / 255 |
| Captions | 83 cues, exact text and frame timing; the remaining difference is anti-aliasing on letter edges |

## The style, as numbers (use these as the standard)

- **A-roll:** raw framing, no zoom or crop. Straight cuts only: no transitions, J/L cuts, music or sound effects.
- **Sync:** each cut's video starts 1/60 s before its audio, which is how the reference was exported.
- **Color:** A-roll only, per-channel `R×0.991+1.2, G×1.010−1.1, B×0.997+4.0` (a slight cool shift). Overlays are not graded.
- **Captions:** TikTok Sans variable font (opsz 18, wdth 105, wght 460), 59 px, tracking −2.5 px.
  - White fill with a 4 px black outline.
  - Centered at x = 540, one line of 2–4 words, at chest height (baseline 290 px below the chin, y ≈ 1230 in a usual framing). The Sideshift reference had it just under the face (y = 981); chest height was chosen after the $90/hr edit.
  - Each caption stays up until the next one starts.
  - Numbers are spelled out ("two hundred dollars", "twenty twenty seven").
- **Hook title:** TikTok Sans (opsz 12, wdth 100, wght 540), 64 px, 3–4 px outline, two lines at baselines 275 and 344, followed by one emoji. It's on screen only for the first cut (frames 0–76).
- **Overlay zone:**
  - Top edge at y ≈ 1020–1042, just under the caption line, so captions are never covered (except by the full-screen proof flash).
  - Cards are centered horizontally.
  - Screen recordings are ~960 px wide at x ≈ 58–62.
  - The picture-in-picture clip is full width (1080×608) at y = 1021.
- **Overlays cut in and out hard,** with no animation, on the spoken word.
- **Screen recordings** play at 2× speed. The visible window shows the bottom of the phone screen (list plus tab bar).
- **Proof flash:** the full-screen wallet screenshot, 0.63 s, with names smeared.
- **Annotation:** a hand-drawn red circle with an arrow, which pops in as a static image on the word "free".

## What still needs fixing before this becomes a skill

1. **Apple emoji.** The reference title uses Apple's 💰, which can't be licensed for rendering here, so the rebuild uses Google's Noto emoji. Either accept Noto or pre-export the emoji as a PNG from a phone.
2. **Hacker image.** No original was provided, so it was lifted from the reference (`assets/hacker_card_from_reference.png`). Keep a clean original in the asset library.
3. **Red circle and arrow sticker.** Also lifted from the reference (`assets/red_circle_arrow.png`). Save a transparent PNG of it once and reuse it.
4. **Wallet blur.** This is an approximation of the editor's blur (horizontal smear, lightening and grain), fitted from the reference. A blurred export of the screenshot would be cleaner.
5. **Mixed takes.** "Step 1" came from the second take (raw 1:09–1:14 and 1:20–1:22), while the transcript alone suggested the first take. A skill needs a take-selection rule: last complete take wins, and any partial line is spliced from the take that contains it.
6. **Reverse-engineering tools.** The scripts in `analysis/` were only needed to measure the reference. Future edits only need `render.py` and a spec. The spec is built from:
   - the transcript, which gives the cut list and caption cues;
   - an asset list with the spoken word each overlay lands on;
   - the constants above.

## Files

- `render.py`: renders a spec (cuts, captions, title, image, sticker and video overlays, color map) to MP4.
- `spec_sideshift.json`: the full spec for this video. Its paths point at the session's scratch folder.
- `compare.py`, `region_report.py`: frame-by-frame and per-layer comparison against a reference.
- `transcribe.py`: word-level transcript using faster-whisper.
- `analysis/`: the one-off measurement scripts: frame matching, overlay tracking, caption OCR, font/asset/video geometry fits and wallet blur fit.

Setup: the editing cloud environment's setup script (see `SETUP.md` at the repo root) installs everything below, and puts the font at `/usr/local/share/fonts/edit/TikTokSans-standard.ttf` (use that path in specs).

Requirements: ffmpeg (with libx264), Python packages `faster-whisper opencv-python-headless pillow pillow-heif numpy scipy fonttools brotli pytesseract`, and the fonts TikTok Sans (from Google Fonts, or the npm package `@fontsource-variable/tiktok-sans`) and Noto Color Emoji.

## Level 1: dead space + best take (automatic)

```
python3 -I pipeline/transcribe_chunks.py main.wav chunks.json        # ~1.5 min for a 3 min take
python3 pipeline/autocut.py chunks.json main.wav cut.json main.mov  # decisions + spec, prints a report
python3 -I pipeline/render.py cut.json out.mp4 --fast               # ~50 s
```

### Batch (many videos, one review page)

```
python3 -I pipeline/batch.py OUTDIR <drive link | drive id | local file> ... [--jobs N] [--slow]
python3 -I pipeline/batch.py OUTDIR --list sources.txt                  # one source per line
```

- **Inputs:** Drive files must be shared "anyone with the link".
- **Outputs:** each video gets `OUTDIR/<name>/<name>_cut.mp4` plus its transcript, cut and decision report.
- **Review page:** `OUTDIR/review.html` lists every kept/cut line and highlights the judgement calls:
  - dropped fillers and false starts;
  - retake matches under 0.80;
  - low-confidence kept lines.
- **Failures:** a failed video (bad link, not shared) is reported and the rest carry on.
- **Resuming:** finished videos are skipped, so rerunning the same command resumes a stopped batch.
- **After a rule change:** `batch.py OUTDIR --recut` re-cuts and re-renders every finished video without downloading or transcribing again (~30 s per video).
- **Timing:** about 2.5 min for a 3-min raw on this 4-core machine.

  | Step | Time |
  |---|---|
  | Download (500 MB) | ~20 s |
  | Transcribe | ~75 s |
  | Cut + render | ~50 s |

- **Scaling:** one video keeps the machine busy, so 20 videos ≈ 50 min in one session. To go faster, split the list across several cloud sessions.

**Speed changes:**
- **Direct path:** `render.py` skips Python frame handling when nothing is drawn on top. The whole cut is one ffmpeg pass.
- **Faster encode:** `--fast` (x264 veryfast, crf 18) took a dead-space render from 2:09 to 0:47. Frames match the slow render at SSIM 0.99, a visual-similarity score where 1.0 is identical. Audio is identical to within 0.25 ms.
- **Batched transcription:** `transcribe_chunks.py` decodes all speech bursts together (100 s → ~60 s), with the same text as one-at-a-time.

`transcribe_chunks.py` splits the take into speech bursts by loudness and transcribes each burst
on its own. Whole-file transcription merges a botched attempt and its redo into one sentence, so
retakes can't be seen; per-burst they can.

**Best-take rules** (in `autocut.py`, in order):

1. **Noise:** drop a burst with no words, under 0.3 s, or over 12 words/s (a hallucinated word on a breath or click).
2. **Filler-only:** drop a burst that's only filler ("so, like", "yeah").
3. **Redo (last take wins):** if a later line within 25 s says the same thing, drop the earlier one and everything between them.
   - "Same thing" means the word-level match is at least 0.60 and at least 60% of the distinctive (non-stop) words recur.
   - A line that is the opening of a later one also counts, by words or by letters ("…making content" → "…making money with content", "and build your plane" → "and build you a plan…").
     The opening-match only applies when both lines start with the same word, so a short step isn't swallowed by a later line that merely shares letters ("open Claude" ≠ "now Claude and OpenArt are connected").
     Two lines with different numbers are never a retake when both have 4+ words: "this is a golden retriever at 3" / "and this is a golden retriever at 9" matched 0.87 and the hook was dropped (Wuffes Dec 2026). Number words (three, nine…) count as numbers.
     Two short lines (4 words or fewer) of the same length are never a retake when each has a distinctive word the other lacks: a list said line by line, "Arnold make plan" / "Arnold make food" matched 0.67 and the plan line was dropped (Arnold Caveman, Dec 2026).
     If the first words differ only because a brand name was misheard differently in each take, the opening match is made from the second word on, when the line has 4+ words and those words match at least 0.75 ("jogba can build a schedule" → "jobbot can build a scheduled task every single week", JogBot Dec 2026).
4. **Mumbled false start:** drop a short fragment (5 words or fewer) when the next line starts within 4 s and either:
   - the next line has the same opening word, the fragment is shorter than the next line, and the fragment's transcription confidence is under 0.85; a pronoun opener (you, I, we…) doesn't count, because parallel lines start that way ("You stay consistent" / "You get big arms" was dropped as a false start, Arnold Caveman, Dec 2026); or
   - the fragment's last two words reappear near the start of the next line. The same mumble can transcribe as "That's how I'm excited" or "Tell me exactly"; both are caught.
   - or the fragment is 1–2 words, transcribed with confidence under 0.5, and the next line starts within 1 s ("bye gay" → "I hate gatekeeping"), and the next line has 3+ words. A 1–2 word next line means a list being read item by item: "plus chondroitin" (conf 0.48) / "MSM" / "and hyaluronic acid" was dropped as a mumble before this (Wuffes Dec 2026).
   - or the fragment is 3+ words, cut off mid-word, and everything before its last word is the opening of the next line ("and submit the roo-" → "and submit the removal request for me", JogBot Dec 2026).
5. **Restarts inside a line:** an immediately repeated phrase inside one burst keeps only its last copy.
   - It handles "you then, you then, you're then going…" and "he's going to be messaging you, he's going to be messaging you throughout the day".
   - A single repeated word is only cut if it's a function word ("it's it's"), not "very very".
   - A stray "yeah/okay/um" at the very start or end of a line is cut too.
   - Cuts inside a line use word timings; everywhere else the burst edges are used, because word timings run wide.
   - **Hidden restarts** (runs after rule 6 has split the line into pieces): when a line is restarted with only a short pause, the transcriber often hears ONE copy and stretches a word over the pause ("So I'm gonna give [58.36–59.54] you a step-by-step guide" was really "So I'm gonna give you… So I'm gonna give you a step-by-step guide").
     - Trigger: a pause that tightening cut out falls inside one transcribed word. Only those lines are re-heard (≈7 lines and ~40 s extra on a 3-min raw).
     - Each piece is transcribed on its own, padded 0.15 s into the silence around it but never into a neighbouring piece. Without padding, a bare 0.7 s piece came back as "something like that"; prompting with the line text instead made short pieces "hear" the whole line and faked restarts.
     - If the next piece opens with the last 2+ words of a piece (75% exact, rest near-identical), those words are cut; if that's the whole piece, the piece goes. Last take wins.
     - A short piece (3–5 words) that matches the next piece's opening except for its last word is a cut-off start, and goes ("write the rig-" → "write the exact removal request…", JogBot Dec 2026).
     - `--no-hidden` turns it off. Found on the "first millionaire" video (Dec 2026); it matched the hand fix exactly and changed nothing else in that video.
6. **Tight pacing (0.1 s rule, default `--gap=0.1`):** inside every kept line, any silence over 0.1 s is cut down to 0.1 s (0.04 s before the next sound, 0.06 s after the last).
   - **What counts as silence is judged against the speaker's own voice:** anything 20 dB under their typical word loudness, and never within 8 dB of the room noise.
   - **Never-loud stretches are dropped:** a stretch that never gets within 12 dB of the voice is not words (breaths, sighs, mic handling, clicks), so it goes. The exception is a softer stretch, within 18 dB, where the transcript heard a word; that is kept, so a soft last word survives.
   - **Noises loud enough to pass as speech are dropped:**
     - a stretch with no transcribed word at all, such as a chair creak or something set down;
     - a stretch that is near full voice level for under 80 ms, unless a word was clearly heard. Knocks and thuds last 20–40 ms; real words, even ones the transcriber wasn't sure of (names like "Arnold"), last 240 ms or more.
     - a whole line with no real speech left (the transcriber turned a thud into "thank you").
   - **Line edges follow the voice:** the true start and end of a line can extend past the burst detector to where the voice fades ("dropshippi-ng"). Edges at a restart cut don't extend.
   - **Click-free cuts:** every cut gets a 4 ms audio fade.
   - **Validation:**

     | Measure | Result |
     |---|---|
     | Human editor's Sideshift cut | longest pause 0.19 s, one pause over 0.1 s |
     | All four auto cuts | longest pause 0.12 s |
     | Sideshift runtime | 46.1 s (human 45.3 s) |
     | Re-transcribed outputs | every word present |

   - **Batch 1 problems it fixed:** a quiet mic (room −75 dB) made breaths, sighs and mic handling count as speech, which gave 1.4 s of mic fumbling before the first word, a sigh kept after a restart cut, and pauses up to 2.1 s.
   - **Side effect:** more jump cuts (0.6–0.8 per second vs the human's 0.44 on Sideshift), because new recordings pause mid-sentence. Punch-ins (level 4) are the usual way to hide them.
7. **Cut points:** keep each line with 0.05 s lead and 0.12 s tail, snap to the quietest 10 ms within ±60 ms, round to whole frames.

**Result on the Sideshift take**

The rules picked the same 20 lines your editor kept:
- They dropped Step 1 take A plus "That's how I'm excited…", and the CTA false start.
- Runtime is 45.27 s, the same as the reference.
- 95.4% of the reference's kept time overlaps; the cut points differ by about 0.1 s.
- The one judgement difference: your editor kept "So, like, save this video". The rules drop "so, like".

No retake phrase needs to be said while recording: just restart the line. If you want a manual
override, say "cut" or clap after a bad take. A loud transient then a restart is easy to add as rule 0.

**Batch 1 (3 new recordings: Arnold, dream body, 5 things with Claude)**

The first run found two misses:
- restarts inside one line were kept;
- "and build your plane" was not caught as a false start.

Rule 5 and the letter-level opening match fixed both. All three outputs were re-transcribed, and every line is said once. The Sideshift cut is unchanged.

**Batch 2 (Millionaire cheat code, IMG_5657, 10_v1)**

The first run found two misses:
- "Open Claude / click customize / paste the link" were dropped as an abandoned take of "Now Claude and OpenArt are connected". The letter-level opening match scored 0.73. The fix: the opening match now needs the same first word.
- A mumbled "I ha—" (transcribed "bye gay") was kept before "I hate gatekeeping". The fix: the new low-confidence clause in rule 4.

Each fix flipped only its target lines. Every output was re-transcribed, and every line is said once.

### Several raws into one video, and moments kept whole

A source can join several raws into one video, and keep moments with no talking that the cutter would drop:

```
python3 -I pipeline/batch.py OUTDIR "SpinWheelA=<7089>[keep=5-14]+<7090>+<demo>" "DearUniverse=<hook>+<call>+<cta>"
```

- **`Name=`** names the video's folder (optional; otherwise the first part's name + `_joined`).
- **`a+b+c`** joins the parts in that order (Drive links, ids or files) into one raw, `<Name>_joined.mp4`: each part is
  rotated, filled and centre-cropped to 1080x1920 at 30 fps, audio 48 kHz stereo. Then the usual cut runs on the whole
  thing, so dead space, retakes and captions work across the parts. Parts download once into `OUTDIR/_parts/`.
- **`[keep=5-14]`** after a part keeps those seconds of that part whole, raw audio and all (`;` between several ranges).
  For a spin wheel, a product sound, a reveal. Speech inside the range is absorbed; speech crossing its edges is trimmed
  to the edge. The ranges are translated to the joined raw's time, stored in `result.json`, and reapplied on `--recut`.
  A single raw works too: `"<id>[keep=5-14]"`. It's `autocut.py --keep=5-14,20-22` underneath.
- Quote the source in the shell (the brackets). Works the same in a `--list` file, one video per line.

**Tested** on the Arnold batch (Dec 2026): Spin Wheel A (3 raws, wheel kept 5-14 s) and Dear Universe (4 raws) came out
at 1595 and 1173 frames, the same as the versions joined and patched by hand; a recut kept the wheel; a keep range in the
second part landed at the first part's length + 5 s.

## Level 2: captions (automatic, optional per campaign)

`captions.py` adds the Sideshift caption track to a finished cut. With `--captions`, `batch.py` runs it after the cut, and the overnight runner runs it according to `overnight.json`.

```
python3 -I pipeline/captions.py output/<batch>/<video>             # re-transcribe the cut, place, render <name>_captions.mp4
python3 -I pipeline/captions.py output/<batch>/<video> --baseline=1010   # force the caption line's height
python3 -I pipeline/batch.py output/<batch> --captions ...          # cut + caption every video
```

- **Words:** the finished cut is re-transcribed with faster-whisper `large-v3-turbo` (about 15 s for a 45 s cut; the model is a 1.6 GB download on first use), so the captions say what is in the cut and not what was cut out. Numbers are spelled out the way they are said ("thirty two", "twenty twenty seven", "fifty thousand dollars").
- **Cues:** at most 3 words, a new cue after `, . ! ? ; :`, each cue up until the next one starts, nothing wider than 1000 px.
- **Layout:** the caption line sits at chest height (baseline 290 px below the chin), which leaves:
  - y ≈ 275–345 above the head for on-screen text, clear of the TikTok/IG top bar;
  - the upper left beside the head for overlays (card, wide and logo slots), clear of the captions.
  Kept between y = 1150 and 1380 so it stays clear of TikTok's buttons and description at the bottom.
- **Face check:** a face detector (YuNet, `assets/face_detection_yunet_2023mar.onnx`, MIT) reads a frame every ~2 s (7 to 40 frames) and takes the 90th percentile of the face-box bottom, so the line clears the chin where it sits lowest. (It used the median of 7 frames until IMG_7054: the chin sat at ~950 for the first half and ~840 after, and the median put the first half's captions on the chin.) The baseline goes 290 px below that point. If that lands above 1150 or below 1380, it's held at the limit and the cut gets a note. With no face found (screen recordings, voiceovers), the captions sit at 1230 and the note says so. On IMG_7054 the chin sits at 937, so the line lands at 1227, where he circled.
- **Timing:** each caption is drawn once as a PNG. A numbered image sequence (one link per video frame) is overlaid in the same single encode as the cut, so caption n is on screen for exactly its frames. On the Sideshift cut, all 78 caption changes land on the exact frame.
- **Outputs:** `<name>_captions.mp4`, `<name>.srt` (to restyle in CapCut if a brand wants a different look), `captions.json` (cues, baseline, note).
- **Corrections:** `--fix="Woof's=Wuffes,crondoidin=chondroitin,muzzle=mussel"` replaces misheard words (case-insensitive, punctuation kept). They're saved in `caption_fixes.json` beside the cut, so a recut or overlay re-render keeps them. Use it for brand and ingredient names the model can't know; never to change what he actually said.
- **Known limit:** the speech model occasionally mishears a word (on the Sideshift cut: "five-figure money" for "five-figure months"). Skim the captioned copy before it goes out.
- **Raw already deleted:** the captions are drawn onto the finished cut instead (one more encode, crf 16), with the same timing.

**Tested** on the Sideshift cut: 78 cues against the editor's 83, the same font, size and position, and frame-exact changes. Also on three UGC Deals raws: two moved down for a lower face (y = 1010 and 1144), and a black-screen voiceover was flagged "no face found".

## Level 3: hook text from your script (automatic, per campaign)

`hooktext.py` puts the on-screen text from the creator's own script or brief on the cut. It never writes a hook itself.

```
python3 -I pipeline/hooktext.py SCRIPT.txt                                    # what a doc parses to
python3 -I pipeline/hooktext.py SCRIPT.txt --video=output/<batch>/<video>      # which script a cut matches
python3 -I pipeline/batch.py output/<batch> --scripts=a.txt,b.txt --captions ...
```

- **Script docs:** labeled lines, as the script skills save them (`script-skill-save-step.md`): `Hook:`, `On-screen text:`, `Script:`. The hook-matrix one-liner `Hook: … | On-screen text: … | [action]` works too, and so do common brief labels (Text overlay, Text hook, OST, Overlay). A label can have its value on the next line. `none` means no text.
- **Matching:** the cut's opening words (the kept transcript) against each script's spoken hook. Numbers are spelled out on both sides, so "$200" in the script matches "two hundred dollars" said. A match needs 60% of the hook's words, in order, at the very start; the best match wins, and the rest of the script breaks ties.
- **On screen:** the text word for word in the Sideshift title style (TikTok Sans opsz 12 / wght 540, 64 px, 4 px outline, baselines 275 and 344, about 20 characters a row). Emoji go after the last row, as in the reference (the Noto set). Rows are split evenly, counting the emoji, so "Side Hustles that pay $200/hr 💰" splits as the editor did: "Side Hustles that / pay $200/hr 💰". A three-row text is flagged, because it may reach the top of the head.
- **Snapchat bar look:** `Hook text style: snapchat` (optionally a y, e.g. `snapchat 300`) under the on-screen text draws it Snapchat-caption style: white Liberation Sans 39 px, centred, on a full-width black bar at 65% opacity, from y=390. Measured on the "I'm sorry since WHEN did Instagram get this update????" reel (bar 144 px for two rows). Built for the Arnold narrated hook, Dec 2026.
- **Emoji in styled rows** are drawn as images after the last row, scaled to that row (the font has no emoji; 🙏 came out as a box before, Arnold Dear Universe, Dec 2026).
- **Styled rows (copying a reference):** split rows with ` / ` and start a row with `{tags}`: `On-screen text: {big}You're gonna make / {big green}$90/hr / {small}(EASY EDITION)`. Tags: `big` (74 px), `small` (39 px, lighter weight), `size=N`, a colour (`green` #66F70F, `red`, `yellow`, `white`, `black`, or `#RRGGBB`). The words are still the script's, word for word; tags only set the look. Rows stack with the reference's spacing (a smaller row gets more air above it). Measured on the @jackiesdiary7 $90/hr reel: rows 75 / 73 / 39 px, baselines 285 / 364 / 433; ours lands at 285 / 364 / 435.
- **How long:** from the first frame until the spoken hook ends, or longer with `Hook text until: <words said>` (or a time, `16s`) on the line after the on-screen text: the text stays until those words have been said. The reference held its hook until "one to two hours a day". If a cut comes within 1 s after that, it holds until the cut. Minimum 1.5 s.
- **Rendering:** the title (unless it reveals word by word, see Level 5) is drawn once as a PNG and overlaid in the same single encode as the cut (and the caption track), so it adds no render time. It's on both the clean and the captioned copy.
- **Recut:** `batch.py --recut` matches again from the stored scripts (`hook.json`); with `--scripts`, the scripts given replace the stored ones, so a video first cut without hook text gets it on a recut (before this fix the scripts were silently ignored).

**Tested:**
- The Sideshift raw with the editor's title as the script matched at 1.00, over a decoy with the same opening words, and rendered with the same two rows and emoji. All 78 caption changes are still frame-exact.
- On three UGC Deals raws through the overnight runner:
  - Vugola's CTA matched its script and got the text;
  - a Simply Wise raw that opens "Watch this." matched nothing;
  - Chisel (hook text off) got none.

## Reading a reference reel (`reference.py`)

`reference.py REF.mp4 OUTDIR` measures what an edit copies from a reference:
- `hook.jpg`: the first 8 s at 2 fps, to read the hook text off;
- `sheet.jpg`: a frame every 2 s, to list the overlays;
- each hook row's height, its font size in our title style (height × 1.04), its colour (snapped to a named colour within 60), and when the top text goes off (where the text pixels at the top stop matching 1.5 s, IoU < 0.3).

It measures; it doesn't read. The words come from the images, and the "until" words from the reel's transcript at the printed time.
Text pixels: near white, or saturated and bright, next to a dark outline, at y 120–620.

**Tested** on the @jackiesdiary7 $90/hr reel: rows 76 / 69 (green) / 37 px against 75 / 73 / 39 measured by hand; off at 16.5 s, where the reel says "one to two hours a day" (15–16 s).

## B-roll catalog (`catalog.py`)

`broll/catalog.json` lists every file in the `_B Roll` Drive folder: Drive id, folder, name, kind, length, size as shown, shape, fps, recorded date, and by hand a description, tags, where it fits and what to blur. `broll/CATALOG.md` is the same as a table.

- `catalog.py scan LIST.json WORK`: downloads each new file, measures it, saves a 6-frame strip, deletes the download. Keeps descriptions already written. Marks copies (same size and length).
- `catalog.py sheets WORK`: one contact sheet per folder (8 files a page) to describe from.
- `catalog.py find WORDS`, `catalog.py get ID DEST`, `catalog.py md`.
- Overlay plans take `"src": "drive:<id>"`; `overlays.py` downloads it once into `output/_broll/`.

The first scan (157 items, 7.4 GB) took about 15 minutes. Two were Google Vids items, not video files; each has a real copy with the same name.

Campaign assets live in the same `catalog.json`, with folders starting `Campaigns/` (only each campaign's `Assets and Overlays` folder). `catalog.py md` writes them to `broll/CAMPAIGNS.md`; everything else goes to `broll/CATALOG.md`. That scan (272 files, 7.8 GB, 22 campaigns) took about 15 minutes. When two files match in size and length, the `_B Roll` one counts as the original and the campaign one gets `dup_of`. `blur` says what to hide and, when known, the box (`[[x, y, w, h]]`, fractions) to copy into the plan; other warnings (his age, his street) go in `notes`.

## Level 4: overlays (screenshots, screen recordings, logos at the words they go with)

`overlays.py` places the files in a plan on a finished cut, each one at the words said when it comes on, then re-renders the clean and captioned copies in the same single ffmpeg pass (no Python frame loop).

```
python3 -I pipeline/overlays.py output/<batch>/<video> plan.json --dry   # where each overlay lands, no render
python3 -I pipeline/overlays.py output/<batch>/<video> plan.json         # place and render
```

- **Plan:** `{"assets": folder, "overlays": [{"at": words, "src": file, "until"?, "slot"?, "start"?, "speed"?, "crop"?}]}`. Full field list in the script's docstring.
- **Timing:** comes on at the `at` words (0.1 s early), comes off at the `until` words or 0.4 s after the `at` words, at least 1.5 s, never past the next overlay in its slot. Words are matched in the cut's own transcript (`caption_words.json`), because the raw's words mapped onto the cut drop a word at some cut edges ("type this prompt" came out as "this prompt").
- **Layout,** measured from the @jackiesdiary7 $90/hr reel: phone card 338 px wide at (90, 215), max 740 tall; wide card 410 wide at (41, 293); logo 205 square at (760, 410). Square corners, no shadow. Overlays sit under captions and hook text.
- **Recordings** play from `start` at `speed`, and hold their last frame if they run out. They're padded with `tpad`, not re-timed with a pts offset: an offset made the overlay filter's frame count skip ~80 frames and the recording never showed in its window.
- **Blur:** `"blur": [[x, y, w, h]]` (fractions of the source) blurs boxes before scaling (boxblur 40, less on a box too small for 40: ffmpeg refuses a radius over half the box's colour-plane size, which a 165×100 px logo box hit), for company names on payout screens, emails or account numbers. A box stays put, so for a scrolling list blur the whole name column under the header. IMG_7054's wallet recording: `[[0.212, 0.15, 0.483, 0.85]]` hides every company name and keeps every amount sharp.
- **Above / below the head (`"slot": "above"` / `"below"`):** sized to fit the free space and centred.
  - Where the space is: the face is found with YuNet on 3 raw frames across that overlay's own seconds, using the most confident face, not the biggest (his NYC hoodie print scored 0.71 as a "face" and put the chin at y=1438). The head top is the face box top minus 0.55 × its height, to allow for a beanie.
  - `above`: from y=130 (under the top bar) to 16 px above the head.
  - `below`: from 16 px under the chin to 1305 px. The captions then move to their lowest line, 1380.
  - A gap under 180 px gets a ⚑.
  - Made for the Wuffes edit (Dec 2026). The rule: no overlay covers the creator's face, except a cutaway.
- **Place it yourself:** `x`, `y`, `w` override the slot (height follows the source), e.g. a wide leaderboard strip shown larger.
- **Cutaways, two looks:** `full` fills the frame (the tech-UGC look). The source is cropped from the centre to 9:16 and scaled to 1080×1920; before this, a tall phone recording, 1180×2556, was fitted by height and left a 194 px strip of his face on the right. `center` is the influencer look, a card inside 80% × 80% of the frame, centred, with 40 px rounded corners. The corners are an alpha mask drawn once and alphamerged before the padding. A plan-level `"cutaway": "center"|"fill"` switches every cutaway at once. Cutaways in either slot never overlap each other. If a `full` overlay has `blur` boxes, it gets a ⚑, because the crop moves them.
  **Tested** on IMG_7055 (Vugola "Please. Just. Post."): 5 cutaways rendered both ways and checked frame by frame.
- **Recut:** `batch.py --recut` places the stored plan (`overlays.json`) again on the new cut.
- **Memory:** the single-pass render decodes the raw once and trims every kept segment from that one stream (segments are in time order). It used to open the raw once per segment; each input then decoded its whole segment up front and held it until concat reached it. A 46-segment cut of a 1080p60 raw peaked at 12.6 GB that way, and with full-frame cutaways the render was killed. Now it peaks at 1.7 GB, and the output is identical frame for frame (JogBot, Dec 2026). Overlay recordings shot on an iPhone at 1080p60 HEVC are worth converting first to 1080×1920 30 fps H.264 (`ffmpeg -vf scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30`).
- **Captions:** re-rendered at the stored caption height, because the overlays would confuse the face check.

**Tested** on IMG_7054 (Vugola / SideShift): 15 overlays (7 images, 8 recordings; one recording used twice, from 3 s and from 36.5 s, to skip the wait), all placed on their words; frames checked at each one.

## Level 5: text that pops on word by word, logo pop and dock

- **Hook text reveal:** add `Hook text reveal: word` (or `row`) under the script's on-screen text.
  - Each word appears on the frame it's said in the cut. The words are matched in order to the cut's words, with numbers spelled out.
  - A word that isn't said is spaced between its neighbours. If none are said, the words are spread over the first 60% of the time the text is up.
  - The first word is up from the text's first frame, so the cover frame is never empty. An emoji comes on with the last word.
  - A new word pops in: 80% size, then 110%, then full size from its third frame.
- **Text in the overlay plan:** `{"at": …, "text": "{size=110}YOU {teal}FILM.", "reveal": "word", "until": …}`.
  - The words use the same syntax as hook text: rows split with ` / `, tags at the start of a row.
  - `y` is the first baseline (default 300, above the head). `cx` centres the text there; `x` left-aligns it.
  - Only one text block is up at a time.
- **Per-word colour:** a colour tag in front of a word, inside a row (`{white}YOU {teal}FILM.`), colours that word only. New colours: `cream` #FCF0A0 and `teal` #7ACEDA, sampled from the @kuracreates reel.
- **Logo:** `"pop": true` scales the logo in over 5 frames (30%, 65%, 100%, 112%, 104%). `"dock": "corner"` (or `{x, y, w}`) moves it, when it goes off, into a 120 px spot at (920, 400) over 8 frames (smoothstep).
  - The docked logo stays to the end of the video, or until the `dock_until` words.
  - It's drawn over the cutaways and under the captions.
  - A text block that may overlap it gets a ⚑.
- **Rendering:** every animation step is a still PNG, overlaid on its own frames in the same single ffmpeg pass. There's no Python frame loop. A 3-word hook adds 5 stills; the docked logo adds 14.
- **Overlays that run "until" some words** now go off before the next word is said. Before this, a cutaway ran 0.2 s past "so much easier" and covered the first frames of "YOU FILM.".
- **Recut with captions:** if a video has overlays, the caption line placed earlier is kept. Before this, the face check ran on a render with cutaways over the face and dropped the captions to y = 1380.

**Tested** on IMG_7055 (Vugola). "PLEASE. / JUST. / POST." was revealed on the spoken words (frames 0, 21 and 39). The logo popped in at 4.44 s and docked at 6.23 s. "YOU" → "FILM." → "VUGOLA" → "EDITS." each popped on as said. Frames were checked at every step.

## Level 6: greenscreen cut-out over backgrounds (`greenscreen.py`)

Cuts the creator out of their background and puts them over a new background per section, the cut-out moved and resized
per section: the @editwithlynn "mysterious Instagram" look. A real greenscreen isn't needed.

```
python3 -I pipeline/greenscreen.py output/<batch>/<video> plan.json --dry     # where each section lands
python3 -I pipeline/greenscreen.py output/<batch>/<video> plan.json           # matte, composite, re-render (+ captions)
```

- **Plan:** `sections`, each `{"at": words, "bg": file | "drive:<id>" | "#RRGGBB" | "keep", "face": ...}`; full syntax in the
  file's docstring. A section runs until the next one's words. `fit: "contain"` puts a square logo whole on its own colour.
- **Face positions** (measured on the reference): `full` 100 %, `bottom-center` 75 %, `top-right` / `bottom-right` 45 %,
  `center` 55 % with its bottom edge at y 1270, `bottom-left` 35 %, `hidden` (a full-screen recording), or
  `{scale, x, y}`. His whole frame is scaled, so a small cut-out has a hard bottom edge, as in the reference.
- **Cut-out:** a real greenscreen (most of the frame edge saturated green, checked on 5 frames) is keyed by colour with
  green spill removed. Anything else is matted by Robust Video Matting (ResNet50 by default, about 3.8 fps on 4 cores,
  so ~6 min for a 47 s cut; `--fast-matte` uses MobileNetV3, ~7.9 fps, a little less clean at the edges). The models
  download on first use into `pipeline/models/` (git-ignored). `--key=green|matte` forces one.
- **How it fits the pipeline:** the matte is made from a text-free render of the cut (`aroll.mp4`) and cached as
  `matte.mkv` (lossless gray); both are redone only when the cut changes. The composite `<name>_gs.mp4` keeps the cut's
  audio and frame count; `cut.json` gets `"base"` pointing at it, and `render.py` uses it in place of the raw's segments,
  so the hook text, overlays and captions go on top exactly as before. A `--recut` matte and composites again from
  `greenscreen.json`.
- **Captions:** the face check can't place captions under a moved cut-out, so they sit on a fixed line,
  `captions_y` (default 1270, the reference's, just under the centre).

**Tested** on IMG_7056 (Vugola "mysterious Instagram", a talking head in an ordinary room, no greenscreen): 11 sections, every
one on its words; the matte holds a beanie, hands and the mic; hook text and captions drawn over the composite.
Not built: zooms or moves on the backgrounds, transitions (the reference cuts hard), a shadow or outline on the cut-out.

## Backgrounds from Pinterest (`pinterest.py`) and music (`sounds.py`)

- `pinterest.py search "<description>" OUTDIR [-n 12]`: Pinterest's own search resource (no login), portrait pins first,
  downloaded from i.pinimg.com with a numbered `sheet.jpg` to pick from and `pins.json` (pin links). Lifestyle
  backgrounds come from here, not the creator's own photos or AI images (a house rule: brand videos, not posts about their life).
  Needs www.pinterest.com and i.pinimg.com allowed.
- `sounds.py add | find | list | path | mix`: songs ripped from TikTok / Reels (Tokscript), catalogued in
  `sounds/catalog.json` (+ `CATALOG.md`), audio cached in `output/_sounds/`. `mix` puts a song under the cut:
  `cut.json` "music" (+ `music.json` for recuts); `render.py` loudness-matches it to the voice (the raw's LUFS) and
  applies the volume, so 0.18 lands ~15-18 dB under him whatever the song's mastering (measured -18.1 dB on IMG_7056),
  with a 1.5 s fade-out. The greenscreen composite is made without the music, so the song is mixed once, on top.

## AI images (`gemini_image.py`)

Makes the script doc's `[IMG-ID]` images straight from Google's Gemini API, one PNG per prompt.

```
python3 -I pipeline/gemini_image.py script.txt output/<batch>/assets      # every IMG-ID: "prompt" in the doc
python3 -I pipeline/gemini_image.py --prompt="..." --id=IMG-X output/<batch>/assets
python3 -I pipeline/gemini_image.py --models                              # image models the key can use
```

- **Model:** the newest Gemini `flash-image` model the key lists, unless `--model=` names one. Each image's model and prompt are logged in `gemini_images.json`.
- **Shape:** the ratio written in the prompt ("… No text, no logos. 16:9."), else 16:9; `--aspect=` overrides.
- **Key:** a network secret on the environment (host `generativelanguage.googleapis.com`, header `x-goog-api-key`), added by the proxy; `GEMINI_API_KEY` is used instead when set.
- **"Same" prompts:** a prompt that says "same" ("Same driveway, soft evening light") goes with the image before it as a reference, plus one fixed note: keep only what the prompt calls same; pose, camera angle, light and age follow the prompt. The prompt itself is never changed. Remaking the earlier image remakes this one. `--ref=<file>` sets one by hand, `--no-ref` turns it off, `--redo=IMG-WJ2` remakes just that one.
  Tested on Wuffes IMG-WJ2 (Dec 2026). With no reference it was a different place (a gravel lane). A note that said "keep the same place, dog…" copied the young dog. A note that said "only what the prompt calls same" still copied the leap pose and the daylight. The final note matched the driveway, truck and senior dog. A reference still carries its light: the "evening" stayed daylight.
- **Check every image** for text and logos before placing it, even when the prompt says "no text, no logos": IMG-WJ2 put a Ford logo on the tailgate. Blur it in the overlay plan (`"blur": [[x, y, w, h]]`) or remake it.
- **Placement:** `[IMG]` cues use `"slot": "above"` (see Level 4). Full width (960 px) covered the forehead in the first Wuffes edit.

## Overnight runner

The overnight runner edits the videos on the Edit queue sheet every night, following each row's notes, and uploads the cuts to Drive.
Captions follow each campaign's setting in `overnight.json` (see `OVERNIGHT.md`). Setup and the nightly steps are in `OVERNIGHT.md`. The code is in `editqueue.py`, `overnight.py`, `gdrive.py` and `overnight.json` (`drive_listing.py` for a folder search by hand).

## Taped-mouth split screen (`tape.py`)

The Arnold "watch me do … with one hand" format: the taping clip full screen with the hook text for 3 s, then a split screen
(him at the laptop on top, the app recording and screenshots on the bottom), four captions at the top of the bottom half, music only.

```
python3 -I pipeline/tape.py PLAN.json OUTDIR [--only=name,name]
```

The plan lists each video's hook, tape clip, the second it starts taping and the second the split starts, the bottom
sources in order (recording or still, start, length, crop window) and the captions with their times. All words come
from the script doc. Caption rows are balanced, so no word sits alone on the last row. 8 videos render in about 2.5 min.
Measured from the brief's reference (20.4 s, hook off at ~3 s, captions at the top of the bottom half).

## Script-matched assembly: hooks × body × CTAs (`assemble.py`)

For scripted volume (TikTok Shop, Trybe): record a body, a stack of hooks and CTAs in any files, under any names. Then:

```
python3 -I pipeline/batch.py output/<product>/clips --list sources.txt        # level-1 cut of every clip
python3 -I pipeline/assemble.py output/<product>/clips script.json output/<product>/out [--dry] [--only=H01,H02] [--overlay=hook|all|off]
```

`script.json` holds the product name, the body, each hook (spoken text plus on-screen `overlay`) and each CTA, as written by the script skill. A hook can instead be a `clone` with `lines: [[side, text], ...]`. A `[direction]` inside a text marks a deliberate non-speech moment (a sprint, a sound demo).

**How it decides, in order:**
1. **Script mode cut:** each clip is re-cut with `autocut.py --keep-takes=1`. Dead space and filler still go, but every take stays, so the script, not the retake guesser, picks takes. This is how "No drive, no waiting…" kept "No driving", which level 1 had dropped as a false start.
2. **Line → script part:** each kept line is aligned to every part with local alignment (Smith-Waterman on words: match +2, mismatch −1, skipped script word −1, extra spoken word −0.5). Fuzzy word match: drive ~ driving, numbers spelled out.
   - A line goes to the part that contains the largest share of it (needs 50%).
   - A clip that is 70%+ one part claims its own off-script lines, and wins ties ("Wait" vs "waiting").
3. **Takes within a part:** last take wins by script position. A line that starts at or before the previous line's script position replaces it.
   - Continuation is matched from the previous line onward, so a phrase the script says twice ("This is how… This is how…") isn't taken for a restart.
   - A line that is nearly the same words as an earlier one replaces it, script or not.
   - A line with under 30% (or fewer than 2 words) in the script is an **ad-lib**: kept in place, flagged on the review page.
4. **Directions:** at a `[direction]`, the raw footage from the last word before it to the first word after it is kept whole (up to 8 s), even inside one line. The MERACH sprint (5.5 s of flywheel) survives this way.
5. **Best clip per part:** if a part appears in several clips, the one covering most of the script wins.
6. **Clone hooks:** two takes from a locked-off tripod, with the person on opposite halves. The halves are found by motion and stacked, with audio from whoever speaks. The listener's half plays that take's own footage from just after its previous line.
7. **Render:** each part renders once (hook text in the measured Sideshift title style, balanced line breaks, shown while the hook plays). Every hook × CTA combination is then joined with a stream copy, so 26 videos take ~2.5 min.

**Review page flags:** a part not found, coverage under 85% (you said it differently, or skipped part of it), ad-libs, clone hooks.

**MERACH test (17 clips: body, 13 hooks incl. a two-take clone, 2 CTAs → 26 videos):** every part was found by content; file names were not used. Re-transcribed outputs say each line once, in script order, with the sprint kept.

## Clone composite (`clone.py`, Dec 2026)

Two takes from a locked-off camera, the creator matted (RVM) from the front take over the back take.
`python3 -I pipeline/clone.py PLAN.json OUTDIR`. Plan: `front`, `back` (raw paths), `front_parts [[s,e]]`,
`back_parts [[s,e(,speed)]]`, `back_volume`, `back_from` (seconds of the front shown as filmed before the back take
starts, so the clone never walks through a shot where the mask would show: glasses, hands). End the last front part
after the creator has fully walked out of frame, or he vanishes. Writes `<name>_cut.mp4`, `cut.json` and `result.json`,
so `captions.py` and `overlays.py` work on it. Each part is a seeked input (one decoded take per part ran out of memory).

## Silent shot sequences (`sequence.py`, Dec 2026)

For no-voice videos: `python3 -I pipeline/sequence.py PLAN.json OUTDIR`, plan
`{"shots":[{"src","start","dur","crop","speed","beat","mute"}],"audio":"silent"|"keep"}`. Each shot's `beat` is written
to `caption_words.json` as one word spanning the shot, so an overlay plan places text with `"at": "<beat>"`.
