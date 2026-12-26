# OpenUtau Troubleshooting Reference

## 1. Phonemizer and alias matching
- **CVVC / presampled multi-pitch banks**: folders with `presamp.ini` and `prefix.map` expect aliases with pitch suffixes (e.g. `たC4`). `JapaneseCVVCPhonemizer` often emits bare kana without suffixes → all samples "not found". Use **`JapanesePresampPhonemizer`** (tag `JA VCV & CVVC`).
- **Pure VCV banks**: two-kana aliases (`かな`); use `JapaneseVCVPhonemizer` (or `JapanesePresampPhonemizer` if presamp files exist).
- **Pure CV banks**: single-kana aliases (`か`); default Japanese CV phonemizer works.
- **Common missing aliases in compact banks**:
  - Sokuon `っ`: not all banks record a standalone `っ` sample; replace note lyric with `R` (short rest if rhythm allows) or the vowel of the following mora only after user confirmation — changing lyrics changes pronunciation and must be disclosed/tested.
  - Rest `R` vs empty: `R` is standard UTAU rest in OpenUtau Japanese phonemizers.

## 2. Shift-JIS / GBK filename mojibake
- Symptom: `oto.ini` exists and wav files are physically present, yet OpenUtau reports every sample missing.
- Cause: archive/filename round-trip misdecoded Shift-JIS Japanese filenames as GBK; both `oto.ini` left-hand filenames and on-disk filenames no longer match.
- Fix principle: for each disk filename, test `name.encode('gbk').decode('cp932')` (or `'shift_jis'`) and **only rename when the decoded result exactly matches a filename on the left of `=` in `oto.ini`** (and does not collide with an existing file). This avoids blind renames of non-Japanese files.
- Always apply renames in a copied directory (`--fix-out`) and verify with `check_singer.py` on the copy (`Missing on disk: 0`).

## 3. OpenUtau search paths & sockets
- Default singer folder for OpenUtau: `<User Documents>/OpenUtau/Singers` (some forks use a different parent folder — check the GUI singer manager path rather than assuming `OpenUtau-Chiaki`).
- After placing a singer folder there, restart OpenUtau or rescan singers.
- GUI/MCP mode on Windows: if startup fails deleting stale `agent.sock` due to sandbox/permission protection, set environment variable `OPENUTAU_AGENT_SOCKET` to a fresh path under the project working directory and mirror the same `env` value in `~/.workbuddy/mcp.json`.
- Do not redistribute modified voicebank folders publicly; keep fixes local.

## 4. USTX structure rules
- OpenUtau `.ustx` is UTF-8 (often BOM) YAML. Top-level keys must appear **at most once**: `name`, `bpm`, `resolution`, `tempos`, `header`, `tracks`, `voice_parts` (exact schema fields vary by version — keep the template's original `header:` and `tracks:` blocks intact when generating files).
- **Trap**: `OpenUtau.Cli phonemize` uses a lenient YAML parser and may accept duplicated `tracks:` keys, whereas the GUI `YamlDotNet` deserializer throws `Exception during deserialization`. Always check `text.count("\ntracks:") == 1` and `text.count("\nvoice_parts:") == 1` before GUI handoff.
- **Trap**: `OpenUtau.Cli ustx` (legacy UST → USTX conversion) can insert a fixed leading gap (observed 4 beats = 1920 ticks at resolution 480) and quantize. To place notes at exact tick positions, write USTX directly with `position`/`duration` ticks (`resolution` ticks per beat; ticks/sec = `bpm * resolution / 60`).

## 5. Deterministic rendering
- Command template: `OpenUtau.Cli render file.ustx --out out.wav --mixdown --load-pitch none --seed 42 --cache-dir ./cache --log render.log`
- `render` prints a single JSON object on stdout with `ok`, `errors`, `warnings`. Check both exit code and `errors` list (non-zero errors can still produce a partial WAV).
- `--load-pitch none` prevents the renderer from auto-replacing pitch curves; embedded `pitch.data` (pitd) curves are preserved. Remove it only when intentionally re-estimating pitch from notes.

## 6. Voicebank licensing checklist
- Read `readme.txt` / `readme_J.txt` / terms URL in the bank folder. Common clauses: no redistribution of samples or `.frq` (and note `.frq` belongs to bank author — do not overwrite it when testing tuning), credit voicebank creator and character designer, restrictions on commercial use or prior permission for commercial monetization, derivative character rules (do not draw the character as another species unless permitted).
- Always verify these terms from the actual bank's readme rather than assuming another UTAU bank's rules apply.
