# Standing rules

- **Google Drive searches for clips / B-roll:** never search in the main thread. Spawn a sub-agent (sonnet or haiku) to search and return only the file ids, names and a one-line description.
- **Brand visibility on reaction clips and B-roll:**
  - Tech UGC campaigns (e.g. Peptide Tracker reaction demos): brands and logos in clips are fine (St. Louis hoodie, Levi's patch, etc.). Set `"brands_allowed": true` in the batch config and mark such clips `"check": "brand_ok"`.
  - Trybe campaigns: no brands or logos at all. Leave `brands_allowed` false so `brand_ok` clips are skipped.
  - Always, for every campaign: no writing on the whiteboard in frame (crop it out or skip the clip); no syringes, vials or needles.
- **Reaction clips:** an exact expression match is not required. Use backup expressions (`mood_fallback`) and reuse clips (`allow_reuse`) when the library runs short. The clip must not drift into a relaxed face before the 3 s end: set `end` on the clip, and the last good frame is held with a slow push-in.
