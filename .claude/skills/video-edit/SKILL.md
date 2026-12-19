---
name: video-edit
description: Edit the creator's raw talking-head recordings for short-form video (the creator is named in config.json). Use whenever they paste Google Drive links (or uploads) of raw videos and ask to edit, cut, clean up, "take out the dead space", "remove the pauses", "pick the best takes", "run a batch", or just drop raw video links with little comment. Level 1 (built): dead-space removal + automatic best-take selection, for one video or a whole batch, with a review page. Level 2 (built): optional captions in the house caption style, placed under the face. Level 3 (built): hook text taken word for word from their script docs. Level 4 (built): overlays (screenshots, recordings, logos, b-roll cutaways) placed on the words, picked from their B-roll and campaign-assets catalog. Level 5 (built): text that pops on word by word as it's said, and a logo that pops in and docks in a corner. Zooms and SFX are not built yet; say so rather than improvising them.
---

# Video edit (level 1: dead space + best take; level 2: captions; level 3: hook text from their scripts; script-matched hook × body × CTA assembly)

The tools live in `pipeline/` of this repo. **Personal settings** (the creator's name, the environment name, Drive folder ids) are in `config.json`; read them with `python3 -I pipeline/config.py`. If it says a value isn't filled in, point the creator to `SETUP.md`. "The creator" below is the person named there.

The tools live in `pipeline/` of this repo. `pipeline/README.md` has the measured style constants, the
best-take rules and how they were validated; read it when you need detail beyond this page.

## What it does

For each raw recording it:
1. Splits the take into speech bursts by loudness and transcribes each burst on its own.
2. Drops noise, filler-only bursts ("so, like"), mumbled false starts, and every earlier attempt of a line
   that was said again within 25 s. The last take wins, so the creator never has to say a cue word; they just restart the line.
3. Tightens every line: any silence over 0.1 s (measured against the creator's own voice level) is cut down to 0.1 s.
   Breaths, sighs and mic handling are dropped, and a line starts on its first word. This matches a human editor's pacing.
4. Renders a 1080x1920 30 fps MP4 with the original audio.

Validated on the Sideshift video: it kept the same 20 lines as the original human editor, with the same 45.27 s runtime.

**Captions (level 2, optional):** add `--captions` to `batch.py`, or run `python3 -I pipeline/captions.py output/<batch>/<video>` on a finished cut.
- It writes `<name>_captions.mp4` and a `.srt` next to the clean cut.
- The words come from re-transcribing the cut. The style is the house style: 3 words max, numbers spelled out.
- The line sits at chest height: 290 px below the chin (about y = 1230), with room above the head for on-screen text. If that would fall outside y = 1150–1380 (TikTok's own UI is below), it's held at the limit and noted.
- Captions are a taste call per campaign. In the overnight runner they follow `captions` / `captions_by_folder` in `pipeline/overnight.json` (`both`, `captions-only`, `off`); see `pipeline/OVERNIGHT.md`.
- When delivering, tell the creator to skim the captioned copy: the speech model can mishear a word.
- Details: `pipeline/README.md`, "Level 2".

**Hook text (level 3):** only from the creator's script or brief, never written by you.
- Snapchat-style bar (white text on a translucent black strip): add `Hook text style: snapchat` under the on-screen text.
- Save the script doc's text to a file and add `--scripts=<file>[,<file>]` to `batch.py`.
- Each cut is matched to the script whose spoken hook it opens with. That script's `On-screen text:` goes on screen word for word.
- No match, or no on-screen text line, means no hook text. Say so; don't invent one.
- In the overnight runner, hook text follows `hook_text` / `hook_text_by_folder` (off for Trybe). Script docs come from the raw's `1-Drafts` folder.
- Details: `pipeline/README.md`, "Level 3".

## Steps

1. **Collect the sources.**
   - **A reference reel given (an Instagram / TikTok link)?** Read it first, as in "Reference reel" below. Its hook text, look and overlays are what the edit copies.
   - Drive file links, bare Drive ids, or uploaded files all work.
   - Drive files must be shared "anyone with the link". A private file downloads as a sign-in page, and the batch reports it.
   - A Drive *folder* link can't be downloaded directly. List its videos with the Google Drive connector, filtering on that parent folder id and video mime types, and pass the file links.
2. **Check the environment** (a few seconds):
   ```
   python3 -c "import faster_whisper, cv2, numpy" && ffmpeg -version | head -1
   ```
   If the import fails, the environment's setup script didn't run (wrong environment, or first session).
   Install the missing pieces with `pip install -q faster-whisper opencv-python-headless numpy scipy pillow`.
   Then tell the creator the session should run in their editing environment (`environment` in `config.json`).
   - Drive downloads need `drive.google.com` and `drive.usercontent.google.com` allowed.
   - The speech model needs the Hugging Face hosts allowed.
   - That environment should allow all of these (see `SETUP.md`). If downloads are refused by the proxy, the session is on the wrong environment.
3. **Run the batch.** Write the output under the repo's `output/` folder so the creator can open it in the Claude app. That folder is git-ignored; never commit videos.
   ```
   HF_HUB_DISABLE_XET=1 python3 -I pipeline/batch.py output/<batch-name> <link> <link> ...
   # or: --list sources.txt   (one source per line)
   ```
   - It prints one line per finished video. For more than ~3 videos, run it as a background command so the session isn't blocked by the shell timeout.
   - It's resumable: rerun the same command after an interruption and finished videos are skipped.
   - Expect about 2.5 min per 3-min raw on a 4-core session. Tell the creator the estimate before a long batch.
   - Keep `--jobs 1` (the default). One video already saturates the machine.
   - **One video from several raws** (hook, demo, CTA filmed separately), or a **moment with no talking** to keep (a spin wheel, a sound demo): one source per video, `"Name=<raw>+<raw>[keep=5-14]+<raw>"`. Parts join in order; `[keep=s-e]` keeps those seconds of that part whole. Match raws to the script by their transcripts and a frame sheet, not file names. Details: `pipeline/README.md`, "Several raws into one video".
4. **Review before delivering.** Open `output/<batch-name>/batch.json` (or `review.html`) and read the rows the review page flags ⚑:
   - dropped filler-only bursts;
   - dropped false starts;
   - retakes matched below 0.80;
   - kept lines with low transcription confidence.

   Use judgement. If a flagged drop removed a real line, say so plainly. Don't silently hand-edit `cut.json` without saying so.
5. **Deliver.**
   - Send `output/<batch-name>/review.html` and each `<name>_cut.mp4` with SendUserFile.
   - In the reply, give one line per video: raw length → cut length, and anything worth checking.
   - Name what was cut by quoting the line text and its time, not the internal chunk numbers.
   - Failed videos: give the reason from the review page (usually "not shared by link").
6. **Drive upload.** The Drive connector refuses files over ~7 MB, so never upload cuts through it.
   If the `GDRIVE_*` token is set up (`python3 -I pipeline/gdrive.py check` passes), `pipeline/overnight.py` uploads cuts
   to the output folder (`drive.output_folder_name` in `config.json`); see `pipeline/OVERNIGHT.md`. Otherwise the creator downloads them from the app.

## Reference reel (when the creator gives one)

The edit copies the reference's look: hook sizes, colours, hold time and overlay layout. Its overlays are the list of what to show.

**Which hook words go on screen, in this order:**
1. **The brief or the script doc.** If either gives the on-screen hook text, those words go on word for word, even where they differ from the reel. Tech UGC brands almost always say what hook text they want. Example: "Please. Just. Post." went on over the reel's "PLEASE START POSTING" (Dec 2026).
2. **The reference reel's text,** word for word, only when neither the brief nor the script gives any.
3. **No hook text** when none of them gives any. Say so.

Never make up hook text or reword a hook. A made-up hook is what went wrong in an earlier revision.

1. **Get it.** Use Tokscript: `get_instagram_transcript` / `get_tiktok_transcript` for the words with times, and `download_video` for the file. Download that link with curl into its own new folder in the scratchpad; the editing environment needs `api.tokscript.com` allowed.
2. **Measure it.** Run `python3 -I pipeline/reference.py REF.mp4 <scratch dir>`. It writes `hook.jpg` (the first 8 s), `sheet.jpg` (a frame every 2 s) and `reference.json`. It prints each hook row's size and colour and when the hook goes off, plus a script block to fill in.
3. **Read it. Look at both images, don't skip this.**
   - The hook text, exactly as on screen: capitals, symbols, brackets.
   - Every overlay in `sheet.jpg`: what it shows (a screenshot, an app listing, a logo, a payout), the words said when it's up (from the transcript at that time), and where it sits.
   - Anything the pipeline doesn't do yet (zooms, sound effects, animated text). Say so before editing, not after.
4. **Write the hook script.** Use the printed block: their own spoken hook, the hook words per row (the brief's or script's if they give them, else the reference's) with the printed `{size colour}` tags, and `Hook text until:` the reference's words at the printed off time. Then run `batch.py … --scripts=<that file>`.
   Example: the $90/hr reel measured 76 / 69 green / 37 px, off at ~16.5 s (by hand: 75 / 73 / 39, off at "one to two hours a day").
5. **Map the creator's lines to the reference's overlays.** For each overlay in the reference, find the line in *their* cut that says the same thing, and the creator's file that shows it. Then:
   - look in the B-roll catalog first (below); only what isn't there is missing;
   - list what's missing, with exactly what to record, its file name and its folder (the B-roll folder for anything reusable; the campaign's `Assets and Overlays` for brand-only clips);
   - look at every one of the creator's files before using it (frames of each recording). Never go by file names.
   - blur company names on any payout or earnings screen (`blur` in the plan). Brands don't want what they paid disclosed.
6. **Overlays:** write the plan and run `overlays.py` (see "Overlays" below).
7. **Report back** what you copied from the reference (hook words, rows, hold time, overlay list), and what you didn't, and why.

## Overnight runner (Edit queue → cuts → back to Drive)

A scheduled session runs every night. It edits only what the creator put on the **Edit queue** sheet (in UGC Deals - AI Cuts), following each row's notes: plain rows through `overnight.py`, rows whose notes need a hand edit with this skill. It uploads the results, writes each row's Status and Result, and adds a row per video to the **AI Edits** sheet. Folders aren't searched for new raws any more.
- **When they ask in chat to queue something** ("add these to the queue for tonight"), they mean a row on that sheet. You can't write it with the Google Sheets connector (the runner's token made the sheet); tell them to add the row, or run `python3 -I pipeline/editqueue.py sheet` for its link.
Everything about it is in `pipeline/OVERNIGHT.md`:
- the one-time token setup;
- the exact nightly steps, which a scheduled session must follow;
- how to run a backlog by hand.

When a scheduled prompt says to do the nightly run, follow that file's "Nightly run" section step by step.

## Scripted volume: hooks × body × CTAs (TikTok Shop, Trybe)

Use when the creator gives a Drive folder of raw clips plus the script doc (from a TikTok Shop / hook-matrix script tool).
File names don't matter; every clip is matched to the script by what was said.

1. List the folder's videos with the Drive connector (`parentId = '<folder id>'`), write their ids to `output/<product>/sources.txt`,
   and run `batch.py output/<product>/clips --list output/<product>/sources.txt` (background).
2. Read the script doc and write `output/<product>/script.json` (format in `pipeline/README.md`): body, hooks with their spoken
   text and on-screen `overlay`, CTAs. A clone hook gets `"clone": true` and `lines`. Put a `[direction]` where a non-speech
   moment must be kept (a sprint, a sound demo); if the script lists a direction after a hook, place it between the words it belongs between.
3. `python3 -I pipeline/assemble.py output/<product>/clips output/<product>/script.json output/<product>/out --dry` and read it:
   every part found, lines in script order, nothing said twice. Then run it without `--dry`.
4. Check the finished videos: re-transcribe two or three, and look at a frame of a hook (text) and of any clone hook.
5. Deliver `out/review.html` and the combos. Report missing parts (a hook not recorded), low coverage, and ad-libs by quoting them.

## Single video, step by step (for debugging or tuning)

```
python3 -I pipeline/transcribe_chunks.py audio16k.wav chunks.json     # prints every burst + its text
python3 pipeline/autocut.py chunks.json audio16k.wav cut.json raw.mov  # prints KEEP/drop + reason per burst
python3 -I pipeline/render.py cut.json out.mp4 --fast
```

`audio16k.wav` comes from `ffmpeg -i raw.mov -vn -ac 1 -ar 16000 audio16k.wav`.

## When a decision is wrong

- **Fix the rule, not the one video.** The rules are in `pipeline/autocut.py`.
  - Change one, then run `python3 -I pipeline/batch.py output/<batch-name> --recut`. That re-cuts every finished video without new downloads.
  - Confirm nothing else flipped by comparing the KEEP/drop lists before and after.
- **Verify by listening, in effect.** Transcribe the finished `_cut.mp4` files and read them: every line should appear once, with no doubled phrases or clipped words.
- **Write it down.** Note the change in the best-take rules section of `pipeline/README.md`.
- **Style call, not a mistake.** Some differences are taste: the human editor kept "So, like, save this video" and the rules drop it. Ask the creator which they want before changing anything.

## Overlays (level 4, built)

Screenshots, screen recordings and logos placed at the words they go with, in the reference reel's layout: `pipeline/overlays.py <video dir> plan.json`.
- Write the plan from the files they give you: look at every file first (frames of each recording) and pair it with the line it shows. Never guess from file names.
- Run `--dry` first and read where each one lands, then render and look at a frame of each overlay.
- Details: `pipeline/README.md`, "Level 4".

## B-roll catalog

Everything in the creator's B-roll Drive folder (`drive.broll_folder_id` in `config.json`) is in `broll/catalog.json` (readable copy: `broll/CATALOG.md`): what each file shows, its length and shape, tags, where it fits, and what to blur, described from frames of each one. An empty catalog means nothing is scanned yet: offer to scan the folder ("When they add files" below).

- **Find a clip:** `python3 -I pipeline/catalog.py find payout proof` (words from the line they say). Read the description and use note before picking: they say which seconds are usable and what to blur.
- **Use it:** in an overlay plan, `"src": "drive:<id>"`. It downloads once into `output/_broll/`. Set `start` from the use note and copy the `blur` boxes.
- **Cutaways** (a screen recording or clip over their face while they keep talking). Use them only where the reference cuts away too. There are two looks, and the campaign decides which:
  - **Fill** (`"slot": "full"`), the tech-UGC default. The clip is enlarged until it fills the whole 1080×1920 frame, and the overflow is cropped from the centre. A tall phone recording loses a little at the top and bottom (the status bar). Never leave it narrower than the frame with their face showing beside it.
  - **Centered card** (`"slot": "center"`), for influencer and lifestyle posts. The clip sits as a rounded card in the middle, fitting inside 80% × 80% of the frame with 40 px corners, and their video stays visible around it. This was measured on the @bonsanemera London reel.
  - Put `"cutaway": "center"` (or `"fill"`) at the top of the plan to switch every cutaway at once. If the reference shows which look it uses, copy it. If it doesn't and the brand isn't tech UGC, ask the creator.
- **Payout and earnings screens:** always blur company names (the catalog says where).
- **When they add files:** list the B-roll folder with the Drive connector (`'<B-roll id>' in ancestors`, the id from `drive.broll_folder_id` in `config.json`), write `[{id, folder, name, mime, size}]` to a file, and run `catalog.py scan LIST.json <scratch dir>`. It only downloads files it hasn't seen. Then `catalog.py sheets <scratch dir>`, look at each new sheet, write `desc`, `tags`, `use` and `blur` into `catalog.json`, run `catalog.py md`, and commit.
- Never put GPS or places from file metadata in the catalog; only the date.

### Campaign assets

The same catalog also holds every campaign's `Assets and Overlays` files (rows whose folder starts with `Campaigns/`; readable copy: `broll/CAMPAIGNS.md`). Drafts and Review folders are left out on purpose: they're the creator's own edits, not source material.

- **Editing a campaign video:** search with the brand name plus the line, e.g. `catalog.py find hume pod body fat`. A campaign's own assets come before general b-roll.
- **Read `blur` and `notes` before using a file.** `blur` says what to hide (a birthday in an onboarding screen, an email on a dashboard), with the box when it's known; otherwise blur what it says or pick other seconds. `notes` flags the rest (age and height on a body scan, a street name or parked cars in a selfie).
- **Someone else's ad** (marked "reference only" in `use`) is never placed in the creator's video.
- **A new campaign:** the first time they ask for an edit for a brand that isn't in `CAMPAIGNS.md`, list its `Assets and Overlays` folder (campaigns root folder id: `drive.campaigns_root_id` in `config.json`; folder names in the list must start with `Campaigns/`, e.g. `Campaigns/Trybe/Brand`), then scan, sheet, describe and commit as above. Only that folder: a whole campaign tree is mostly drafts.
- Campaigns end in about a month. When one moves to `_Archive` in Drive, rescan so the folder path updates; nothing needs deleting.

## Text animations and logo pop (level 5, built)

Copy these when the reference reel or the brief shows them:
- **Hook text, word by word:** add `Hook text reveal: word` (or `row`) to the hook script. Each word pops on as it's said in the cut, and the first word is up from the first frame.
- **Text mid-video** (for example "YOU FILM." then "VUGOLA EDITS."): in the overlay plan, use `{"at": "You film", "text": "{size=110}YOU {teal}FILM.", "reveal": "word"}`. The words come from the brief or script, never your own. One text block is on screen at a time: each one goes off when the next comes on.
- **Per-word colour:** put a colour tag in front of a word (`{teal}FILM.`). `cream` and `teal` are the @kuracreates reel's colours.
- **Logo pop and dock:** on a logo overlay, `"pop": true` scales it in with an overshoot, and `"dock": "corner"` shrinks it into the top right beside the head when it goes off. It stays there to the end of the video, or until the `dock_until` words.
- Look at frames of each animation before delivering.
- Details: `pipeline/README.md`, "Level 5".

## Greenscreen cut-out (level 6, built)

Use when the reference or the script puts the creator, cut out, over photos, screenshots or a brand graphic (the @editwithlynn "mysterious Instagram" look).
- It works on any take: a real greenscreen is keyed by colour; an ordinary room is matted by a model. No reshoot needed.
- Write a plan with one section per background, starting at the words said: `{"at": "your body is tea", "bg": "gym.jpg", "face": "bottom-right"}`.
  Face positions: `full`, `bottom-center`, `top-right`, `bottom-right`, `center`, `bottom-left`, `hidden`.
  Copy the reference's position for each beat; the script doc usually names it.
- **Backgrounds come from Pinterest**, not the creator's camera roll or B-roll and never AI images. These are brand videos, not posts about their life; Pinterest photos read as real posts, AI images read as AI.
  - Take the description from the script's `[BG: ...]` tag, or write one from the line and the post's purpose (e.g. "aesthetic sushi dinner close up").
  - `python3 -I pipeline/pinterest.py search "<description>" output/<batch>/bg`, look at `sheet.jpg`, pick. Portrait, no watermark or text, nothing that gives away a place when the script is about mystery.
  - The creator's catalog is only for the product: app screen recordings and logos. Use the **clean** recordings (no burned-in text: for Vugola, `Selecting clips.mp4` and `Screen recording of video edited inside vugola.mp4`); recordings with text on them are other edits.
  - No IG profile screenshot of the creator's: these are entertainment posts about the product, not about their account.
  - A `#colour` placeholder only for a test, said plainly. A square logo takes `"fit": "contain"`.
- `python3 -I pipeline/greenscreen.py output/<batch>/<video> plan.json --dry`, read it, then run without `--dry` (about 6 min of matting for a 45 s cut, run it in the background). Look at frames of each section before delivering.
- Captions go on a fixed line (`captions_y`, default 1270) because the face moves.
- Details: `pipeline/README.md`, "Level 6".

## Music and sounds library (built)

When the brief names a song or the creator sends TikToks with a sound, rip it and put it under the cut. Use ripped TikTok audio without hesitating: the posts go to TikTok and Instagram, where it isn't muted (YouTube may be).
- Rip: Tokscript `download_video` on the post, then `python3 -I pipeline/sounds.py add <download_url> --source=<post link> --title=... --artist=... --tags=...`. It flags words heard (someone talking over the song makes it a bad bed; sung lyrics are fine).
- Mix: `python3 -I pipeline/sounds.py mix output/<batch>/<video> <id> --volume=0.18 [--start=<s into the song>]`. Volume is relative to the creator's voice (0.18 ≈ 15 dB under it, the usual 15–20 % for a music bed). Recuts, overlays, greenscreen and captions keep it.
- `sounds.py find <words>` searches `sounds/catalog.json`. The audio isn't committed: in a new session re-rip the row's `source`.
- The library grows as the creator sends sounds; don't go looking for every song.

## Never cover the creator's face (placement rules, a house default)

The rule: no overlay covers the creator's face, except a cutaway that is meant to replace the shot (a feeding video, a screen recording).
- `[IMG-…]` AI images → `"slot": "above"`: sized to the gap between the top bar and the top of their head, centred.
- `[PHOTO-…]` the creator's own photos (a pet, their stuff) → `"slot": "below"`: under their chin, the whole subject in frame. Crop to the subject (`crop`) so it isn't tiny. The captions drop to their lowest line (y=1380) to make room; that's automatic.
- `[SHOT: …]` website crops: `above` for a wide strip, `below` for a small square, `center` only for a dense panel that needs to be read (an ingredient list), and only as long as its lines.
- A sale or price banner goes only where it covers neither their face nor the product they're holding. If the site has no real sale banner, leave it out and say so; never stand in another page.
- Both slots measure the face on that overlay's own frames, so they follow the creator when they lean in. Check one frame of each.

## AI images for `[IMG-…]` cues (Gemini API, built)

When a script doc has `[IMG-ID]` cues with Gemini prompts (`**IMG-WJ1:** *"Realistic photo of …"*`), make them with Google's Gemini API, not Higgsfield or PromptWise.
- Save the script doc's text to a file, then `python3 -I pipeline/gemini_image.py <script.txt> output/<batch>/assets`. Each prompt becomes `<ID>.png`, at the ratio written in the prompt (else 16:9). A rerun skips images already made; `--redo` makes them again.
- Use the script's prompts word for word. Never write or reword one; if a cue has no prompt, say so.
- A prompt that says "same" (same driveway, same dog) is made with the image before it as a reference, automatically. Remake one with `--redo=IMG-ID`.
- Look at every image before placing it, zoomed in on any vehicle, sign or screen: Gemini adds logos and text even when the prompt says not to. Blur them (`"blur"` in the plan) or remake the image.
- Look at every image before placing it, then place it with `"slot": "above"` on the line the image shows.
- The key is a network secret on the editing environment (host `generativelanguage.googleapis.com`, header `x-goog-api-key`). If the script says the key is missing, tell the creator to add it there; never ask for it in chat.
- Details: `pipeline/README.md`, "AI images".

## Taped-mouth split screen (built)

For the "watch me do … with one hand" tape format: `python3 -I pipeline/tape.py PLAN.json OUTDIR`. Taping clip full screen with the hook text for 3 s, then the creator on top and the app recording on the bottom, captions from the script, music only. Plan format in `pipeline/README.md`, "Taped-mouth split screen". Tape clips live in the campaign assets (`catalog.py find tape`).

## Not built yet

Zooms and punch-ins and SFX are still to build. Clone composites: `pipeline/clone.py`; silent shot sequences: `pipeline/sequence.py` (see `pipeline/README.md`).
Build these only when one of the creator's brand videos needs them. Features are built in order of importance to their brands, not in level order.
When a brief, script or reference reel calls for one, tell the creator that video needs it and offer to build it then. Never fake it.
