# Claude-Edits

Automatic editing for short-form talking-head videos.

- `reaction_demos/`: config-driven reaction + app-demo batches (`pipeline/reaction_demo.py`). See `reaction_demos/peptide_tracker/README.md`.
- `pipeline/`: the tools (transcribe, best-take cut, render, batch runner) and the findings from rebuilding the Sideshift reference edit. See `pipeline/README.md`.
- `pipeline/OVERNIGHT.md`: the overnight runner. It cuts new raws from the campaigns Drive folder every night and uploads the cuts back to Drive.
- `.claude/skills/video-edit/`: the skill a Claude Code session uses to run edits from this repo.
- `config.json`: your personal settings (name, environment, Drive folder ids). Everything else reads them from here.

To use: start a Claude Code session in your editing environment (`environment` in `config.json`) with this repo, and paste the Drive links of raw videos (shared "anyone with the link").

**New here?** Follow `SETUP.md`: your own copy of the repo, your own Claude connectors and cloud environment, and your own `config.json`.

## Sharing it with someone

Your catalogs and config describe your own files and brand deals, so don't give out this repo as it is. Make a clean copy:

```
python3 -I pipeline/make_shareable.py output/shareable
```

The copy has every tool and the house style: caption style, overlays kept off the face, and the hook-text defaults. Its `config.json` is blank, and its B-roll, campaign and sounds catalogs are empty. The script lists any line that still looks personal; read the list before sharing. Push the copy to a new private GitHub repo, invite the other person, and point them to `SETUP.md`.
