# Standing rules

- **Google Drive searches for clips / B-roll:** never search in the main thread. Spawn a sub-agent (sonnet or haiku) to search and return only the file ids, names and a one-line description.
- **Brand visibility on reaction clips and B-roll:**
  - Tech UGC campaigns (e.g. Peptide Tracker reaction demos): brands and logos in clips are fine (St. Louis hoodie, Levi's patch, etc.). Set `"brands_allowed": true` in the batch config and mark such clips `"check": "brand_ok"`.
  - Trybe campaigns: no brands or logos at all. Leave `brands_allowed` false so `brand_ok` clips are skipped.
  - Always, for every campaign: no writing on the whiteboard in frame (crop it out or skip the clip); no syringes, vials or needles.
- **Reaction clips:** an exact expression match is not required. Use backup expressions (`mood_fallback`) and reuse clips (`allow_reuse`) when the library runs short. No holds, freeze frames or push-ins on reactions: the reaction lasts exactly the clip's window (`start` to `end`, max 3 s) and the demo starts right after. Pick `start`/`end` so the expression is held to the cut. Short reactions only produce a warning if shorter than the hook's reading time.
- **No-voice shot sequences (learned on Eagle Flip, Dec 2026):**
  - One setting per video. Don't drop a shot from another location into a sequence (a car shot between indoor shots); pick a B-roll take that matches, or leave the beat out and give its text to the next shot.
  - Never show the same action twice. If a shared B-roll close-up shows it (lens pressed in), cut the creator's own fumbling version of it.
  - Read every `[B1]`–`[B6]` against the doc's B-roll list before choosing a shot, and say which raw fills each one.
  - Peel beat: use the peel close-up (Drive `1EiVbMhQvVdkfqirXkEQX0Eo59fZ64zy0`, 3.0–4.5 s), not the case-against-the-shirt shot.
- **Clone videos:**
  - Start on the first spoken word, never on silence before it.
  - Don't matte while the front take holds anything see-through (glasses, a lens): play those seconds as filmed (`back_from`).
  - Time the back take so the clone is already moving, hidden behind the front's body, and reaches the prop right after the front sets it down. No dead stretch between them.
  - End the front take only once the creator is fully out of frame, or he vanishes.
- **Script problems:** when a script itself doesn't cut together (e.g. talking head at the start and end with only B-roll in between), say so and ask; don't force the edit.
