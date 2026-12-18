# Setting up Claude-Edits for yourself

Claude-Edits cuts your raw talking-head takes into short-form videos. It removes the dead space, keeps your last take of every line, and adds captions, hook text from your scripts, overlays, and more. You run it by pasting Google Drive links into a Claude Code session.

Everything personal lives in your own accounts. This repo never holds a password or key.

What's built in (the house style):
- **Captions:** 3 words max, numbers spelled out, at chest height under the face, in TikTok Sans.
- **Overlays never cover your face:** AI images go above the head, your own photos go under the chin, and only a full cutaway replaces the shot.
- **Hook text** comes word for word from your script, never invented. Defaults per campaign folder are in `pipeline/overnight.json`: off for Trybe, on for TikTok Shop and Tech UGC. Change them there.

## 1. Get your own copy of the repo

You received this repo from someone, either as a GitHub repo you were invited to or as a folder.
- **Invited to a repo:** on GitHub, fork it or use it as a template, so you work in a repo you own.
- **Received a folder:** create a new private repo on GitHub and push the folder to it.

## 2. Connect Claude to your accounts

On claude.ai, under Settings → Connectors:
- **GitHub.** Connect it, and install the Claude GitHub App on your repo, so cloud sessions can open it.
- **Google Drive.** Connect it with your own Google account. Sessions use it to list your folders and read your script docs.

## 3. Create your cloud environment

In the Claude app, start a new Claude Code cloud session, open the environment menu, and add an environment:
- **Name:** anything you like, for example `Claude-Edits`. Put that same name in `config.json` (step 4).
- **Network access:** Limited. Turn on package managers. Add each host in `setup/allowed-hosts.txt`. These cover Drive downloads, the speech model, Tokscript and Pinterest.
- **Setup script:** paste the whole of `setup/environment-setup.sh`. It installs the editing tools, the caption font and the speech model.
- **Repository:** select your copy of the repo.

## 4. Fill in `config.json`

Open `config.json` at the root of the repo and fill it in. Or start a session in your environment and ask Claude to do it.

```json
{
  "name": "Your first name",
  "environment": "Claude-Edits",
  "drive": {
    "campaigns_root_name": "UGC Deals",
    "campaigns_root_id": "the id of your campaigns folder",
    "broll_folder_id": "the id of your B-roll folder, or empty",
    "output_folder_name": "UGC Deals - AI Cuts"
  }
}
```

- A folder's **id** is the part of its Drive link after `/folders/`.
- **campaigns_root:** one Drive folder with a folder per campaign. Raw takes go in each campaign's `1-Drafts` folder. Put the brand's logos and screenshots in its `Assets and Overlays` folder.
- **broll_folder:** clips and screenshots you reuse across videos. Leave it `""` if you don't have one yet.
- Share the campaigns and B-roll folders as **"anyone with the link can view"**. That's how a session downloads your raws.

Check it with `python3 -I pipeline/config.py`. Commit the file.

## 5. Your first edit

Start a session in your environment and paste the Drive links of one or two raw videos, with something like "edit these". Claude runs the `video-edit` skill (`.claude/skills/video-edit/SKILL.md`) and sends back each cut and a review page.

To let Claude pick from your B-roll, ask it to "scan my B-roll folder". It fills `broll/catalog.json`, the list of what each clip shows. The catalog starts empty.

## Optional extras

- **AI images for `[IMG-…]` script cues (Gemini):** get a free API key at aistudio.google.com. In your environment's settings, add a network secret for host `generativelanguage.googleapis.com` with header `x-goog-api-key`. Never paste the key into a chat.
- **Overnight auto-cuts back to Drive:** a scheduled session cuts every new raw each night and uploads the cuts to your output folder. It needs a Drive token you make once in Google Cloud: follow `pipeline/OVERNIGHT.md` ("Why it needs its own Drive token"). Then ask Claude to schedule the nightly run.
- **Script docs for hook text:** `pipeline/script-skill-save-step.md` shows the doc format the editor reads. Scripts need lines labeled `Hook:`, `On-screen text:` and `Script:`.

## Making changes

The tools are in `pipeline/`. `pipeline/README.md` explains every rule and measurement. If a cut keeps or drops the wrong line, tell Claude in a session. It changes the rule, re-cuts and commits the change to your repo.
