# Claude-Edits

Automatic editing for short-form talking-head videos.

- `pipeline/`: the tools (transcribe, best-take cut, render, batch runner) and the findings from rebuilding the Sideshift reference edit. See `pipeline/README.md`.
- `pipeline/OVERNIGHT.md`: the overnight runner. It cuts new raws from the UGC Deals Drive folder every night and uploads the cuts back to Drive.
- `.claude/skills/video-edit/`: the skill a Claude Code session uses to run edits from this repo.

To use: start a Claude Code session in the **Claude-Edits** environment with this repo and paste the Drive links of raw videos (shared "anyone with the link").
