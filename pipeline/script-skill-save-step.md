# Save-to-Drive step for the script skills

Paste the block below at the end of each script skill's output section:
- conversion-copy-method
- trybe-physical-product-scripts
- tiktok-shop-hook-matrix
- tiktok-shop-bofu-walkthrough

Then paste that skill's own "Doc body" lines from further down under it. The step puts each finished batch next to the raws it will be filmed into. The nightly run reads it there to match each raw to its script and take the hook text from it.

---

## Save the batch to Drive

When the batch is delivered, save it as a Google Doc in the campaign's drafts folder with the Google Drive connector. If the creator revises the batch in the same chat, update that same doc instead of making a new one.

1. **Find the folder.**
   - Search `'<campaigns root id>' in ancestors and mimeType = 'application/vnd.google-apps.folder' and title contains '<brand or product>'`. The campaigns root id is `drive.campaigns_root_id` in this repo's `config.json`; paste the real id into the skill.
   - Inside that folder, take its `1-Drafts` / `1_Drafts` child (`parentId = '<id>'`).
   - If there's no match, more than one, or no drafts folder, ask the creator which folder in one line. Don't create folders.
2. **Create the doc:** `create_file` with:
   - `parentId` = the drafts folder;
   - `title` = `Scripts – <Mon D> – <brand or product>` (for example `Scripts – Dec 15 – Ritual`);
   - `contentMimeType` = `text/markdown`, `textContent` = the doc body below.

   It converts to a Google Doc. If markdown is refused, send the same text as `text/plain`.
3. **Tell the creator** in one line: the doc's link and the folder it's in.

**Doc body rules (the nightly run reads these, so keep the labels exact):**
- One `## ` heading per script or bank, numbered: `## 1. <short name>`.
- Under it, labeled lines:
  - `Hook:` the spoken hook, word for word.
  - `On-screen text:` the text hook, or `none`.
  - `Script:` the full spoken lines, word for word, one line per sentence.
- Keep stage directions in [brackets] on their own lines, never inside a spoken line.
- Leave out the mini-brief, the QA pass, the reasoning, the Library/model notes and the backup formats. Only what gets filmed goes in.

---

## Doc body per skill

**conversion-copy-method** (tech UGC, finance, anything not Trybe or TikTok Shop):
- One `## ` per script, with `Hook:`, `On-screen text:` and `Script:`.
- On-screen text follows the surface table: organic gets the topic + angle text; paid gets `none` unless the text hook is the variable being tested.

**trybe-physical-product-scripts:**
- One `## ` per script, with `Hook:`, `On-screen text: none` (the Trybe default) and `Script:`.
- Write text-variant lines only when the brand allows on-screen text and the creator asked for them.

**tiktok-shop-hook-matrix:**
- `## Hooks`: one numbered line per hook in the form `Hook: <spoken> | On-screen text: <overlay> | [action]`. Clone hooks stay grouped.
- `## Body`, then `Script:` with the body lines.
- `## CTA 1`, `## CTA 2`, each with `Script:`.

**tiktok-shop-bofu-walkthrough:**
- `## Hooks`, `## Early CTA`, `## Features`, `## Closes`: the four banks as numbered spoken lines.
- Add `On-screen text:` after a hook line only if one was written for it.
