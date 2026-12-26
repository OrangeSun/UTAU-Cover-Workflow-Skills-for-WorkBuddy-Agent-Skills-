# PV Performance & Aesthetic Red Lines

## 1. Rendering speed & CPU memory bandwidth
- Pure numpy full-screen float32 (1080p × 3ch = 25 MB per temporary array) per-frame operations are **memory-bandwidth bound**, not pure ALU bound.
- Running 10 independent Python processes on a 12-core CPU can **double** per-frame CPU time due to L3 cache thrashing (observed: 0.94 s standalone → ~2.0 s CPU/frame under 10 processes).
- Optimizations built into `pv_engine.py`:
  - `np.take(flat, idx, axis=0)` in C loop instead of chained fancy-index arithmetic (fewer large broadcast temporaries);
  - precomputed `post_mul = vignette * (1 - bottom_dim)` applied once;
  - skip fade multiply when `fade > 0.9999`;
  - precomputed bokeh stamps and 4 grain plates instead of regenerating random noise per frame.
- Use `workers = cpu_count - 2` (typically 10–12) and `segments ≈ 3 × workers` (e.g. 36 small segments for 36-frame batches of ~180 frames) so slow segments don't leave half the cores idle at the end.
- Set `-threads 1` per segment's x264 encoder when Python workers are already saturating cores (avoids oversubscribing CPU with 12 × N encoder threads).

## 2. File size & platform re-compression
- Adding per-frame **film grain** (`grain` > 1) on top of a moving camera makes H.264 burn bits everywhere: CRF 17 easily produces **19–20 Mbps (500 MB for 3.5 min)** at 1080p.
- Keep `grain` modest (0.8–1.5) for anti-banding without huge bitrate, and always run the built-in web pass (`web_maxrate: "10M"`, CRF 20 medium) → lands around 7–9 Mbps (~200–240 MB for 3.5 min), uploads fast and reduces platform second-pass recompression.

## 3. Typography & layout defaults
- Bilingual same-size lyrics: two lines both at **42 pt bold** (`Noto Sans JP` line 1, `Noto Sans SC` line 2), `MarginV=44`, centered at bottom, dark outline 2.4 + shadow 1.2. Two 42 pt lines occupy ~105 px height — fits cleanly above bottom edge without covering character faces (keep face zone clear).
- If user wants Chinese smaller/larger, adjust `--zh-size` explicitly — otherwise keep equal sizes.
- Avoid overly long line widths: split long subtitles at phrase boundaries so lines stay under ~22 full-width characters.

## 4. User-feedback red lines (learned from real review cycles)
- **Do NOT add persistent corner tags or "AI singing" labels by default.** In particular, classic UTAU + WORLDLINE-R is traditional concatenative/parametric voice synthesis, NOT neural AI voice synthesis — labeling it "AI合成歌声" is factually wrong and upset users. Disclose actual AI-assisted steps in the video description instead. Only put an explicit in-video tag if user requests it and wording is accurate.
- **Avoid heavy black STAFF/copyright panels over the outro.** Opaque dark rectangles look ugly and clutter the artwork; users typically put credits in the video platform description. Let the accompaniment outro play over clean, breathing artwork.
- **Don't trim the instrumental outro to make room for end cards.** Keep the natural accompaniment tail audible and visually clean.
- **Respect the user's illustration:** never alter the character's face/features with AI generative edits during PV making; camera moves must keep framing smooth (use C1 Catmull-Rom interpolation, no sudden zoom cuts unless requested).
- **Only use assets the user owns or that are license-clear** (user's own art, CC0/procedural code art, OFL fonts). Never scrape random web images or copyrighted PV footage to fill backgrounds.
