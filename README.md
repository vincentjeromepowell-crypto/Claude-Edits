# Claude-Edits

Automatic editing for short-form talking-head videos.

- `pipeline/`: the tools (transcribe, best-take cut, render, batch runner) and the findings from rebuilding the Sideshift reference edit. See `pipeline/README.md`.
- `.claude/skills/video-edit/`: the skill a Claude Code session uses to run edits from this repo.

To use: start a Claude Code session in the **Claude-Edits** environment with this repo and paste the Drive links of raw videos (shared "anyone with the link").
