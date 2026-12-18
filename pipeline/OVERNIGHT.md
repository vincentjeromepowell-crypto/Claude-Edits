# Overnight runner: Edit queue → cuts (+ hook text, captions, notes) → back to Drive

The creator hands over videos the way they would to a VA: during the day they add rows to **Edit queue**, a
Google Sheet in **UGC Deals - AI Cuts**, with a link to each raw and any notes. Every night a scheduled Claude
session edits exactly what's on the queue, nothing else, and uploads each cut to **UGC Deals - AI Cuts**, in a
folder tree that mirrors UGC Deals.

"UGC Deals" here means the campaigns root folder and "UGC Deals - AI Cuts" the output folder: both are set in
`config.json` at the repo root (`drive.campaigns_root_id`, `drive.output_folder_name`); use your own names.

```
UGC Deals/Trybe/Ritual/1-Drafts/IMG_6934.MOV
  → UGC Deals - AI Cuts/Trybe/Ritual/IMG_6934 - stop wasting money on vitamins_cut.mp4
  → UGC Deals - AI Cuts/Trybe/Ritual/IMG_6934 - stop wasting money on vitamins_captions.mp4
```

Folders are no longer searched for new raws; a raw is edited only when it's on the queue.

## The Edit queue

One row per job. Only **Video** is needed:

| Column | What to put |
|---|---|
| Video | A Drive link to a raw, several links, or a link to a folder (every video in it). |
| Campaign | Optional. Where the cut goes, e.g. `Trybe/Ritual`. Blank: the raw's own folder under UGC Deals, without `1-Drafts`. |
| Copies | Optional. How many copies of the finished cut you want (duplicates). Blank = 1. |
| Captions | Optional. `Yes` (clean + captioned), `Only` (captioned only), `No`. Blank: the campaign's setting below. |
| Notes | Anything you'd tell an editor: "use the second take of the hook", "cut the part about pricing", "add the Vugola logo", "hook text off". |
| Status | Leave blank. Type `Redo` to have a row done again. The runner writes Working, Done, Check, Question, Failed or Tomorrow. |
| Result | Written by the runner: links to the cuts and anything worth a look. |
| Done on | Written by the runner. |

- **Notes** are read by the nightly session, which follows the video-edit skill (`.claude/skills/video-edit/SKILL.md`): best take, captions, hook text from your scripts, overlays from your b-roll and campaign assets, word-by-word text, a logo. Zooms and SFX aren't built; a note asking for one gets the rest done and says so in Result.
- **Question** means a note or link didn't make sense: Result says what to fix. Fix the row and clear Status (or set `Redo`).
- **Tomorrow** means the night's time ran out; the row goes first the next night.
- Raws must be shared "anyone with the link" (UGC Deals is, and its files inherit it).

- **Captions** are optional, per campaign. Set them in `overnight.json`:
  ```
  "captions": "both",
  "captions_by_folder": {"Trybe": "both", "Tiktok Shop": "off", "Tech UGC/Vugola": "captions-only"}
  ```
  - `both` (the default): the clean cut and a `_captions.mp4` copy.
  - `captions-only`: just the captioned copy.
  - `off`: just the clean cut.

  A key is a folder path under UGC Deals. The longest matching key wins, so a brand can differ from its platform. Layout and timing are in `README.md` (Level 2).
- **Hook text** comes only from your scripts or briefs; nothing is written for you.
  - Put the script doc (Google Doc, PDF, Word or text) in the same `1-Drafts` folder as its raws, or in a subfolder for one batch. The script skills save it there; see `script-skill-save-step.md`.
  - Each raw is matched to the script whose spoken hook it opens with, so file names and order don't matter.
  - That script's `On-screen text:` line goes on screen word for word, in the Sideshift title style, until the spoken hook ends. It's on both the clean and the captioned copy.
  - No script doc, no match, or `On-screen text: none`: no hook text. The sheet's Hook text column says which.
  - Setting: `hook_text` / `hook_text_by_folder`, `on` or `off`, keyed by folder like captions. Defaults: on for Tech UGC and Tiktok Shop, off for Trybe (most Trybe videos have no text hook, and brands have rejected videos for it).

- **Names:** each cut is named after its raw plus the first words said, so you can tell takes apart without opening them. The Drive description holds the whole kept transcript, so Drive search finds a cut by anything said in it.
- **Log:** **AI Edits**, a Google Sheet in the output folder, gets one row per video each night. Campaign is a column, so new campaigns never add columns:

  | Date | Campaign | Raw | AI cut | Raw length | Cut length | Status | Note | With captions | Hook text |
  |---|---|---|---|---|---|---|---|---|---|

  The With captions column links the captioned copy. It says "Only" when the campaign is captions-only (then AI cut is the captioned file). A caption issue (the face sits low and the captions moved, or no face was found) goes first in Note.
  The Hook text column shows the text that went on screen, or why there's none (`none: no script matched`, `none: no script doc in the folder`, `none: script says none`). It's blank where hook text is off.

  - **Done:** cut and uploaded.
  - **Check:** cut, with a judgement call worth a look, quoted in Note (a dropped false start or filler, a loose retake match).
  - **Failed:** couldn't be done; Note says why. A failure is logged once, not every night it repeats.
  - **Tomorrow:** the night's time ran out before this one started.
- **Notification:** each night's run is its own Claude session. Its last message is a short summary, and with notifications on it pushes to your phone.
- **Each row is done once:** every upload is tagged with its queue job, and the runner checks those tags before cutting, so a run that stops part-way never makes a cut twice. Set a row's Status to `Redo` to have it made again.
- **Which raws:** only the ones on the Edit queue.
- **Time:** about 2.5 min per 3-min raw, plus about 1–2 min for captions. The first captioned video of a night also downloads the 1.6 GB caption speech model (a minute or two). A night is capped at `max_hours` (5); anything left goes first the next night.

## Why it needs its own Drive token

The Drive connector can read everything but refuses uploads over ~7 MB, and a cut is 20–90 MB.
So the runner uploads through the Drive API itself, with a token you make once.

The token gets the `drive.file` scope only: it can see and change only the files and folders the runner made. It can't open, change or delete anything else in your Drive.
Reading and downloading raws is done by the connector and by the raws' "anyone with the link" sharing (UGC Deals is shared that way, and its files inherit it).

## One-time setup (about 10 minutes)

1. **Make a Google Cloud project.** Go to console.cloud.google.com and create a project (name it "Claude Edits"). Then go to APIs & Services → Library and enable **Google Drive API** and **Google Sheets API**.
2. **Set up the consent screen.** In Google Auth Platform (or "OAuth consent screen"):
   - User type: External. App name: Claude Edits. Your email for both contact fields.
   - Data access → Add scope → `https://www.googleapis.com/auth/drive.file`.
   - Audience → **Publish app** (status "In production").
   Skip this last step and Google expires the token after 7 days.
   **If Publish app is greyed out:** Google wants an Application home page and privacy policy link on the Branding page, on a domain listed under Authorized domains. Until those are in, stay in Testing: Audience → Test users → add your own Gmail. The token then lasts 7 days, so redo step 4 weekly and replace `GDRIVE_REFRESH_TOKEN`. An expired token makes the nightly run stop before cutting anything and say so. Once you publish, make one last token and the weekly renewal ends. The "unverified app" warning you'll see when you sign in is expected for your own app: click Advanced → Go to Claude Edits.
3. **Make the client.** Clients → Create client → **Web application**.
   - Authorized redirect URI: `https://developers.google.com/oauthplayground`
   - Copy the client ID and client secret.
4. **Make the refresh token.** Go to developers.google.com/oauthplayground.
   - Gear icon → tick "Use your own OAuth credentials" → paste the ID and secret.
   - In Step 1, type `https://www.googleapis.com/auth/drive.file` into the box → Authorize APIs → sign in with the Google account that owns UGC Deals.
   - Step 2 → "Exchange authorization code for tokens" → copy the **refresh token**.
5. **Store the three values.** In the Claude app, open your editing environment's settings (the cloud environment menu in a session's title bar → Edit) and add these environment variables:
   ```
   GDRIVE_CLIENT_ID=...
   GDRIVE_CLIENT_SECRET=...
   GDRIVE_REFRESH_TOKEN=...
   ```
   Paste each value bare, with no `<` `>` or quotes around it. Never paste them into a chat. Environment variables can be read by commands run in this environment's sessions; `drive.file` keeps that to the runner's own folder. You can revoke the token at any time at myaccount.google.com/permissions.
6. **Check it.** Start a new session in that environment and ask it to "check the Drive token" (`python3 -I pipeline/gdrive.py check`). The first check creates **UGC Deals - AI Cuts** in My Drive. Drag it into UGC Deals if you like; the runner finds it wherever it is.

## Nightly run (what the scheduled session does)

The scheduled task's prompt points here. Use California time for every date (`TZ=America/Los_Angeles`). `<date>` is today's date, `W` is `output/nightly/<date>`.

1. **Check the token:** `python3 -I pipeline/gdrive.py check`. If it fails, edit nothing. Reply with the error in one line and the setup step that fixes it. If it prints a token expiry under 2 days away, say so in the reply.
2. **Read the queue:** `python3 -I pipeline/editqueue.py pending W/pending.json --mark`. This sets each row's Status to Working. If it lists 0 rows, reply "Nothing on the edit queue tonight." and stop.
3. **Read each row's notes and decide how it's made.** Edit `W/pending.json`:
   - A note that only changes settings: set `captions` (`both`, `captions-only`, `off`), `hook_text` (`on`, `off`), `copies` or `campaign` on that row. Leave `how` as `batch`.
   - A note that needs a hand edit (a particular take, a cut section, overlays, a logo, word-by-word text, or anything else in the video-edit skill): set `how` to `manual`.
   - A note you can't act on, or that is unclear: `python3 -I pipeline/editqueue.py mark <row> Question "<what's unclear, in one line>"`, and leave the row out (set `how` to `skip`).
   - No notes: leave the row as it is.
4. **List Drive with the Google Drive connector** (`excludeContentSnippets: true`, `pageSize: 100`, every page until there's no `nextPageToken`). Save every result as a JSON file in `W/listing/`, as-is (a result too large to show inline is already saved to a file: copy that file).
   - Folders under UGC Deals, for paths (root id: `drive.campaigns_root_id` in `config.json`; `python3 -I pipeline/config.py` prints it): `'<root>' in ancestors and mimeType = 'application/vnd.google-apps.folder'`.
   - Each queued video: `get_file_metadata` with its id.
   - Each queued folder: `'<folder id>' in parents and mimeType contains 'video/'`.
   - Script docs, for hook text, in the drafts folders the queued raws are in: `'<drafts folder id>' in parents and (mimeType = 'application/vnd.google-apps.document' or mimeType = 'application/pdf' or mimeType = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' or mimeType = 'text/plain')`. Read each with `read_file_content` and save what it returns, as-is, to `W/scripts/<id>.txt`. Each raw gets the script docs in its drafts folder (or a folder between it and the raw) automatically; step 5 lists any doc not saved yet.
5. **Build the manifest:** `python3 -I pipeline/editqueue.py manifest W/pending.json W/manifest.json W/listing/*.json`. For each problem it prints (no video at a link, not a video), mark that row Question with the reason.
6. **Cut the batch rows.** Run this as a background command and wait for it to finish:
   ```
   HF_HUB_DISABLE_XET=1 python3 -I pipeline/overnight.py W/manifest.json W
   ```
   Finished videos are skipped, so if it stops part-way, run the same command again. Then write the results to the queue: `python3 -I pipeline/editqueue.py finish W/night.json`.
7. **Make the manual rows** with the video-edit skill, following each row's notes, into `W/manual/<row>/`. Upload each finished file and fill the row:
   ```
   python3 -I pipeline/editqueue.py upload <row> <file> [<file> ...] --campaign=<Campaign/Path> --status=Done --note="<what was done, and anything not done>"
   ```
   Use `--status=Check` when something is worth a look, and say what in `--note`. For copies, pass the same file once per copy, with names ending ` (copy 2).mp4` and so on.
8. **Reply.** This is the push notification, so keep it short:
   - the Edit queue link (`python3 -I pipeline/editqueue.py sheet`);
   - one line per row: what was made, and anything worth a look, quoted;
   - Questions and Failures with their reason;
   - anything left for tomorrow.

## By hand

```
python3 -I pipeline/drive_listing.py manifest.json listing/*.json --since=2026-12-01   # a whole folder search, e.g. a backlog
python3 -I pipeline/overnight.py manifest.json output/backlog --limit=5                  # first five only
python3 -I pipeline/overnight.py manifest.json output/test --no-upload                   # no Drive writes, no token needed
```

## Files

- `config.json` (repo root): the campaigns root folder and output folder. `overnight.json`: captions, hook text, which folders and names count, time cap.
- `editqueue.py`: the Edit queue sheet: makes it, reads the rows to do, builds the manifest from them, and writes results back.
- `drive_listing.py`: turns a folder search into a manifest (the old way, now only used by hand).
- `overnight.py`: cuts each raw (`batch.py`'s level-1 edit), adds its script's hook text (`hooktext.py`) and captions (`captions.py`) per the campaign's settings, uploads it, and adds its row to the AI Edits sheet.
- `gdrive.py`: the Drive and Sheets API client. It needs only the standard library, uploads resumably (a dropped connection carries on from the last chunk Drive confirmed), and reads its token from the three environment variables.

**Tested** on three raws from UGC Deals (Chisel, Simply Wise, Vugola), with a local stand-in for the Drive API:
- every cut uploaded into the mirrored folder with its tags and description;
- the AI Edits sheet was made once, with Done, Check and Failed rows, and a repeat failure wasn't logged twice;
- a dropped chunk mid-upload resumed byte-exact;
- a rerun skipped all three;
- a bad token stopped the run before any download;
- with captions: `both` campaigns got both files, a `captions-only` campaign got only the captioned one, and the sheet gained its With captions column without being remade;
- with hook text: a raw matched its script and got its on-screen text (from a connector result saved as-is), a raw that opened differently got "no script matched" plus the doc that wasn't read, and a campaign with hook text off got none.

The real Drive API is first exercised by the token check in setup step 6.
