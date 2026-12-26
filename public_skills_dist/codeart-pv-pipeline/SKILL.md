---
name: codeart-pv-pipeline
description: Create a code-art music PV from a single user-supplied illustration with procedural Ken-Burns camera motion, audio-reactive lighting, particles, burned-in mono or bilingual subtitles, and Bilibili-ready H.264 encoding. This skill should be used when making a lyric PV, song video, cover art video, bilingual karaoke subtitles, or matching cover thumbnail without external copyrighted footage.
agent_created: true
---

# Code-Art PV & Subtitle Pipeline

Build a release-ready 1080p PV from one illustration plus pure numpy/scipy procedural effects and FFmpeg/libass subtitle rendering. No stock video/image assets needed. Keep code cross-platform and parameter-driven via a JSON config.

## Pipeline

### 1. Build synchronized bilingual lyric ASS + SRT
Fill timing and text in a JSON list (never hardcode lyrics inside scripts):
```json
[
  {"start": 1.20, "end": 3.90, "text": "original lyric line", "text_zh": "中文翻译"}
]
```
- Generate a phrase-timing template from a USTX (applies post-cut timeline mapping via `--cuts` from `cover-mix-master`'s `*_cuts_map.json`):
  ```bash
  python scripts/lyrics_to_ass.py --from-ustx song.ustx --out timings.json --cuts "0-4,72-80"
  ```
- After filling `text` (and optional `text_zh`), build ASS (and SRT for optional platform CC subtitles):
  ```bash
  python scripts/lyrics_to_ass.py --input lyrics.json --out lyrics.ass --srt lyrics.srt --size 42
  ```
  `--zh-size` defaults to `--size` (equal-size bilingual by default, matching common user preference). Second line auto-switches font to `Noto Sans SC`.

### 2. Render preview frames FIRST and inspect them with ViewImage
Never run a full 15–30 min render before visually verifying preview frames:
```bash
python scripts/pv_engine.py --config pv.json --preview-times 3.2,45.5,212.0 --ass lyrics.ass --out-prefix preview
```
Inspect the JPGs with ViewImage. Verify:
- subtitles visible at the intended timestamp (if missing, check PTS offset — see reference);
- Chinese characters render properly (no tofu boxes or Japanese-variant glyph mismatches);
- no persistent corner tags / STAFF black panels unless the user explicitly asked for them.

### 3. Parallel full render + master audio mux + web bitrate pass
`pv.json` config example:
```json
{
  "image": "illustration.png", "audio": "master.wav", "out": "song_pv.mp4",
  "ass": "lyrics.ass", "fontsdir": "C:/Windows/Fonts",
  "duration": 218.9, "width": 1920, "height": 1080, "fps": 30,
  "particles": 40, "rain": 0, "grain": 1.2, "glow": true,
  "keys": [[0, 1.045, 0.52, 0.5], [100, 1.11, 0.48, 0.5], [218.9, 1.03, 0.5, 0.5]],
  "workers": 12, "segments": 36, "web_maxrate": "10M"
}
```
Run: `python scripts/render_parallel.py --config pv.json`

### 4. Verify final MP4
- `ffprobe` duration matches audio (`nb_frames ≈ duration*fps`), H.264 `yuv420p`, AAC audio.
- Extract frames **from the final MP4** at several lyric and outro timestamps to confirm burned subtitles and clean outro.

## Optional matching cover thumbnail
```bash
python scripts/make_cover.py --image illustration.png --out cover.jpg \
  --title "Song Title" --subtitle "Piano Arrange" --credit1 "Vocal: UTAU" --credit2 "Original: <credit>"
```

## Key references (read when debugging or before full render)

- `references/ass-ffmpeg-pitfalls.md`: `setpts` timebase trick, `-ss` timestamp trap, `\N` outside braces, ASS alpha direction, fontsdir escaping, segment `video_track_timescale` concat rules.
- `references/pv-design-and-aesthetics.md`: performance tuning (`np.take`, worker count, segment count), film grain bitrate explosion, subtitle typography aesthetics, and user-feedback design red lines (AI labels, corner tags, outro STAFF cards).

Self-tests: `python scripts/pv_engine.py --self-test` and `python scripts/render_parallel.py --self-test` (needs ffmpeg; builds a tiny 2 s video end-to-end).
