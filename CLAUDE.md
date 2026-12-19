# Standing rules

- **Google Drive searches for clips / B-roll:** never search in the main thread. Spawn a sub-agent (sonnet or haiku) to search and return only the file ids, names and a one-line description.
- **Brand visibility on reaction clips and B-roll:**
  - Tech UGC campaigns (e.g. Peptide Tracker reaction demos): brands and logos in clips are fine (St. Louis hoodie, Levi's patch, etc.). Set `"brands_allowed": true` in the batch config and mark such clips `"check": "brand_ok"`.
  - Trybe campaigns: no brands or logos at all. Leave `brands_allowed` false so `brand_ok` clips are skipped.
  - Always, for every campaign: no writing on the whiteboard in frame (crop it out or skip the clip); no syringes, vials or needles.
- **Reaction clips:** an exact expression match is not required. Use backup expressions (`mood_fallback`) and reuse clips (`allow_reuse`) when the library runs short. No holds, freeze frames or push-ins on reactions: the reaction lasts exactly the clip's window (`start` to `end`, max 3 s) and the demo starts right after. Pick `start`/`end` so the expression is held to the cut. Short reactions only produce a warning if shorter than the hook's reading time.
