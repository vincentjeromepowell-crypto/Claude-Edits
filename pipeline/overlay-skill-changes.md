# Two changes for the script-overlay-format skill

These two changes let the nightly run use the overlay docs your editors already work from:
1. **Real file names in the tag key:** each tag names a file that exists in Drive, so the run can fetch it.
2. **A copy of the doc in `1-Drafts`:** the run can read it there. Hook text also comes from this doc, so it can stand in for a plain script doc.

Nothing changes for your editors: the doc reads the same.

---

## Change 1: the tag key names real Drive files

In the skill's **Doc structure → 2. Tag key** section, replace the sentence that starts "`| Tag | What it shows | Source file + crop |`" (down to "list NUM tags as 'CapCut big-number preset'.") with this:

> `| Tag | What it shows | Source file + crop |` — one row per unique tag.
>
> **Source file is the exact name of a file in Drive, so the video can be cut from it automatically.**
>
> Look in:
> - the brand's own **Assets and Overlays** folder: search `'1fjZbHHJ9m6u9O0TRGfMoXvUn_F9dvtfd' in ancestors and title contains '<brand>'` for the brand folder, then its "Assets and Overlays" / "Assets & Overlays" child;
> - Vincent's general **_B Roll** folder (`parentId = '1cH1_OMd93MEgCyDInH_pEFXojYwAF6ha'`) for b-roll that isn't brand-specific.
>
> List the files and pick by name and content.
>
> Write the cell as: `` `<exact file name>` in <Brand>/Assets and Overlays — <crop: what's in frame, what's highlighted, start–end seconds for a video> ``.
> For example: `` `3k paint job estimate.MP4` in Simply Wise/Assets and Overlays — screen rec 0:04–0:09, estimate total row ``.
> - Copy the file name character for character, extension included. Never shorten it, rename it, or describe it instead.
> - If you can't see what's inside a file (a video called `IMG_6094.MOV`), name your best pick with a `?` (`` `IMG_6094.MOV?` ``) and add a line to Before you shoot asking Vincent to confirm it.
> - AI-generated clips and images are files too: name the one saved in the brand's folder.
> - **Missing → NEEDED:** give the exact name to save it as, in the brand's Assets and Overlays folder: `` NEEDED — save as `CLIP-NVDA1_2026-12-16.png` in <Brand>/Assets and Overlays — see Where to get ``. Once a file with that tag name is there, the nightly run uses it.
> - `[OFF]` and `[NUM]` need no source; list NUM tags as "CapCut big-number preset".

---

## Change 2: save the doc into the campaign's drafts folder

Add this at the end of the skill's **Delivery** section:

> **Save a copy to the campaign's drafts folder.** After the doc is made, also save the whole doc as a Google Doc next to the raws it will be filmed into, with the Google Drive connector. If the batch is revised in the same chat, update that same doc instead of making a new one.
> 1. **Find the folder.** Search `'1fjZbHHJ9m6u9O0TRGfMoXvUn_F9dvtfd' in ancestors and mimeType = 'application/vnd.google-apps.folder' and title contains '<brand or product>'`, then take that folder's `1-Drafts` / `1_Drafts` child (`parentId = '<id>'`). If there's no match, more than one, or no drafts folder, ask Vincent which folder in one line. Don't create folders.
> 2. **Create it:** `create_file` with `parentId` = the drafts folder, `title` = `Overlay doc – <Mon D> – <brand or product>`, `contentMimeType` = `text/markdown`, and `textContent` = the whole doc in its five sections, exactly as delivered. Keep every `- First frame: … · hook text: "…"` line and every spoken line with its `[TAG]`s inline unchanged: the nightly run reads them to match each raw to its script, take its hook text, and place each overlay at its word. If markdown is refused, send the same text as `text/plain`.
> 3. **Add its link** to the one-line reply.

---

## What the nightly run does with it

- **Hook text:** already works with these docs. It takes the `hook text:` from the First frame line and matches by the first spoken line. A `hook text: "none (auto captions)"` gives none.
- **Overlays (being built):** each `[TAG]` will be placed at the word it sits on, as you say it. It uses the file the tag key names, from that brand's Assets and Overlays folder or `_B Roll`. A NEEDED tag, or a file that isn't there yet, is listed in the AI Edits sheet, and the video is still made.
