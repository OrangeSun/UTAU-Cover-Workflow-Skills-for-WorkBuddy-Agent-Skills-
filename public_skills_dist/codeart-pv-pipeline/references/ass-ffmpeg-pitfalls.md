# ASS & FFmpeg Pitfalls (Hard-Won Lessons)

## 1. Subtitles invisible in preview or wrong timestamps
- **Cause**: running `ffmpeg -ss 3.2 -i input.mp4 -vf ass=...` puts input seeking BEFORE decoding → output frame PTS is reset to ~0. At PTS=0, a lyric event at 3.2 s has not started, and `\fad` fade-in starts at alpha=0 for an event starting at 0.
- **Correct fix** (fast input seek + PTS restore before ASS filter):
  ```bash
  ffmpeg -y -ss 3.2 -i input.mp4 -vf "setpts=PTS+3.2/TB,ass='subs.ass':fontsdir='C\:/Windows/Fonts'" -frames:v 1 out.jpg
  ```
- `setpts` units are **timebase ticks**, so always divide by `TB` (`PTS+3.2/TB` works whether TB is 1/15360 or 1/12800; `PTS+3.2` is wrong!).

## 2. Parallel segment subtitle rendering
When splitting a video into disjoint frame ranges `[f0, f1)` rendered into independent segment MP4s:
- Input rawvideo frames start with PTS=0. Shift PTS forward by segment start `off = f0/fps` before `ass=` so libass renders the global-time ASS events, then shift back so each segment MP4 starts at PTS≈0:
  ```
  setpts=PTS+off/TB,ass='subs.ass':fontsdir='...',setpts=PTS-off/TB
  ```
- Encode every segment with identical codec parameters, `-r FPS`, `-video_track_timescale 90000` and `-pix_fmt yuv420p` so `ffmpeg -f concat -safe 0 -i list.txt -i audio.wav -c:v copy ...` concatenates cleanly without gaps or timestamp jumps.
- Concat `-c copy` joins exact integer frame counts (assert total frame count equals `round(duration*fps)` via `ffprobe -count_frames`).

## 3. ASS syntax & libass quirks
- **`\N` line break MUST be outside `{}` override blocks.** `{\\N}` is parsed as an invalid override tag and ignored (silently renders on one line!). Correct: `日文{\\r}...\\N{\\fnNoto Sans SC}中文` or simply `日文\N{\fnNoto Sans SC}中文`.
- **Override block escaping in Python**: write normal string `"{\\fad(170,210)}" + text + "\\N{\\fnNoto Sans SC}" + zh`.
- **Alpha channel is inverted**: `&H00` = fully opaque, `&H80` = ~50% transparent, `&HFF` = invisible. In styles, `OutlineColour` alpha controls outline opacity (e.g. `&H24...` is a nearly opaque dark outline that keeps white lyrics legible over bright lights).
- **Color byte order is BGR**, not RGB: `&H00BBGGRR&`. Warm amber `(255,200,120)` → `&H0078C8FF&`.
- **Fonts**: ASS file font names must match family names installed on the OS (`fc-list` on Linux/macOS, `C:\Windows\Fonts` on Windows). Pass `fontsdir` to libass with escaped drive colon: `'C\:/Windows/Fonts'`.
- **Noto Sans JP vs SC**: JP font lacks many simplified-Chinese-only codepoints (`烦`, `维` etc.) and renders shared kanji with Japanese glyph variants (e.g. `骨`, `直`). Always set `{\fnNoto Sans SC}` on Chinese lines (and `Noto Sans JP` on Japanese lines). Noto Sans CJK fonts are SIL Open Font License 1.1 (free for video embedding and commercial video use).

## 4. Audio/video sync in final mux
- Do not use `-shortest` blindly when segment video duration and audio duration differ by tiny AAC frame padding; pass `-t {exact_duration}` on output and AAC `-ar 48000` with `-b:a 320k`.
- Add `-movflags +faststart` for instant web/Bilibili playback start.
- Escape path colons in filter strings (`replace("\\","/").replace(":","\\:")`); wrap paths in single quotes inside filter string.
