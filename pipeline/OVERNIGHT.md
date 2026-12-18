# Overnight runner: Drive → level-1 cuts (+ hook text, captions) → back to Drive

Every night a scheduled Claude session finds the raw takes the creator uploaded to any campaign's `1-Drafts`
folder in **UGC Deals**, cuts them (dead space + best take, the level-1 edit), and uploads each cut to
**UGC Deals - AI Cuts**, a folder tree that mirrors UGC Deals.

"UGC Deals" here means the campaigns root folder and "UGC Deals - AI Cuts" the output folder: both are set in
`config.json` at the repo root (`drive.campaigns_root_id`, `drive.output_folder_name`); use your own names.

```
UGC Deals/Trybe/Ritual/1-Drafts/IMG_6934.MOV
  → UGC Deals - AI Cuts/Trybe/Ritual/IMG_6934 - stop wasting money on vitamins_cut.mp4
  → UGC Deals - AI Cuts/Trybe/Ritual/IMG_6934 - stop wasting money on vitamins_captions.mp4
```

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
- **Each raw is cut once:** every upload is tagged with its raw's Drive id, and the runner checks those tags before cutting. Delete a cut in Drive to have it made again the next night.
- **Which raws:** videos in a `1-Drafts` / `1_Drafts` folder (or a subfolder of one), uploaded on or after `start_date` in `overnight.json`, not under `_Archive`, and without "reference" in the name. Older raws are left alone; to cut a backlog, run it by hand with an earlier `--since`.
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

The scheduled task's prompt points here. Steps for that session:

1. **Check the token:** `python3 -I pipeline/gdrive.py check`. If it fails, cut nothing. Reply with the error in one line and the setup step that fixes it.
2. **Work out `SINCE`:** the later of `start_date` in `pipeline/overnight.json` and 14 days ago, as `YYYY-MM-DD`.
3. **List Drive with the Google Drive connector** (`search_files`, `excludeContentSnippets: true`, `pageSize: 100`, every page until there's no `nextPageToken`). Root id is `drive.campaigns_root_id` in `config.json` (`python3 -I pipeline/config.py` prints it).
   - Videos: `'<root>' in ancestors and mimeType contains 'video/' and createdTime >= '<SINCE>T00:00:00Z'`
   - Folders: `'<root>' in ancestors and mimeType = 'application/vnd.google-apps.folder'`
   - Script docs (no date filter: scripts are written before filming): `'<root>' in ancestors and (mimeType = 'application/vnd.google-apps.document' or mimeType = 'application/pdf' or mimeType = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' or mimeType = 'text/plain')`

   Save every page as a JSON file in `output/nightly/<date>/listing/`. A page too large to show inline is already saved to a file: copy that file. Write a page shown inline to a file as-is.
4. **Build the manifest:**
   ```
   python3 -I pipeline/drive_listing.py output/nightly/<date>/manifest.json output/nightly/<date>/listing/*.json --since=<SINCE>
   ```
   If it lists 0 raws, reply "No new raws tonight." and stop.

   It also lists the script docs in those raws' drafts folders. Read each one with the connector (`read_file_content`, the doc's id). Save what it returns, as-is, to `output/nightly/<date>/scripts/<id>.txt`. A doc you can't read is left out; its raws get no hook text from it, and the sheet says so.
5. **Cut and upload.** Run this as a background command, then wait for it to finish:
   ```
   HF_HUB_DISABLE_XET=1 python3 -I pipeline/overnight.py output/nightly/<date>/manifest.json output/nightly/<date>
   ```
   Raws already cut are skipped, so if it stops part-way, run the same command again.
6. **Reply.** This is the push notification, so keep it short:
   - the AI Edits sheet's link;
   - one line per new cut: campaign, raw name, raw → cut length, whether it has captions, its hook text (or why none), and any judgement call worth a look, quoted;
   - failures with their reason;
   - anything deferred to tomorrow.

## By hand

```
python3 -I pipeline/drive_listing.py manifest.json listing/*.json --since=2026-12-01   # backlog
python3 -I pipeline/overnight.py manifest.json output/backlog --limit=5                  # first five only
python3 -I pipeline/overnight.py manifest.json output/test --no-upload                   # no Drive writes, no token needed
```

## Files

- `overnight.json`: the settings (root folder, output folder name, start date, which folders and names count, time cap).
- `drive_listing.py`: turns connector search results into the manifest.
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
