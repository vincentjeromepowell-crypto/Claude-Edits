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
  - Centered at x = 540, baseline at y = 981, one line of 2–4 words.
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

Setup: the Claude-Edits cloud environment's setup script installs everything below, and puts the font at `/usr/local/share/fonts/edit/TikTokSans-standard.ttf` (use that path in specs).

Requirements: ffmpeg (with libx264), Python packages `faster-whisper opencv-python-headless pillow numpy scipy fonttools brotli pytesseract`, and the fonts TikTok Sans (from Google Fonts, or the npm package `@fontsource-variable/tiktok-sans`) and Noto Color Emoji.
