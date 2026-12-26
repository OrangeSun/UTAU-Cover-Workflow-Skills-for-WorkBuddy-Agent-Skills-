---
name: openutau-singer-setup
description: Diagnose and set up classic UTAU voicebanks in OpenUtau / OpenUtau-Chiaki. This skill should be used when a voicebank fails to load, reports missing samples (Shift-JIS/GBK filename mojibake), uses the wrong phonemizer for CV/CVVC aliases, or when rendering/phonemizing USTX projects via OpenUtau.Cli or configuring the OpenUtau MCP GUI socket.
agent_created: true
---

# OpenUtau Singer Setup & CLI Rendering

Use this skill to make a classic (non-DiffSinger) UTAU voicebank render reliably in OpenUtau, fix encoding/phonemizer mismatches, and run repeatable CLI renders.

## Workflow

1. **Never modify the original voicebank download in place.** Copy it to a working directory first. Read the bank's `readme*.txt` to learn credit, redistribution, and commercial terms.
2. **Diagnose encoding, missing files, and phonemizer fit:**
   ```bash
   python scripts/check_singer.py /path/to/singer
   ```
   If `Missing on disk` and `Mojibake candidates` are non-zero, write a repaired copy (leave source untouched) and install the **copy** into OpenUtau's singer folder (typically `<Documents>/OpenUtau/Singers`):
   ```bash
   python scripts/check_singer.py /path/to/singer --fix-out /path/to/singer_fixed
   ```
3. **Phonemizer check:** set `phonemizer` in the USTX part/track to the recommended phonemizer (`JapanesePresampPhonemizer` when `presamp.ini` + `prefix.map` exist, otherwise Japanese VCV or CV). Then run:
   ```bash
   python scripts/run_cli.py phonemize song.ustx --out phonemes.json
   ```
   Confirm `ok: true` and no alias errors. Missing-alias kana (e.g. sokuon `っ` or long vowel `ー` in banks that lack them) must be handled only after user confirmation (replace note lyric with a supported alias or shorten into rest `R` when musical phrasing permits).
4. **Render deterministically:**
   ```bash
   python scripts/run_cli.py render song.ustx --out song.wav --seed 42 --cache-dir ./ou_cache
   ```
   `--load-pitch none` is intentional: USTX embedded `pitch.data` (pitd) is used as authored.

## MCP GUI mode (optional)

When connecting OpenUtau GUI as an MCP server via `OpenUtau.Cli mcp --gui`:
- Set `env.OPENUTAU_AGENT_SOCKET` in `mcp.json` to a fresh socket path inside a writable folder (avoids Windows permission errors when startup deletes stale socket files).
- After editing `~/.workbuddy/mcp.json`, remind the user to open connector settings and click **Trust** on the server entry; never try to activate it silently.

## Pitfalls and reference

Read `references/openutau-troubleshooting.md` for:
- duplicated `tracks:` keys crashing GUI deserialization while `phonemize` passes;
- `OpenUtau.Cli ustx` inserting fixed leading beats and quantizing;
- CV/CVVC alias suffix mismatches and mojibake reversal rules;
- voicebank `.frq` safety (never overwrite author `.frq` files during tuning).

Dependencies: Python 3 stdlib only. Set `OPENUTAU_CLI` environment variable or pass `--cli` if `OpenUtau.Cli` is not auto-discovered.
