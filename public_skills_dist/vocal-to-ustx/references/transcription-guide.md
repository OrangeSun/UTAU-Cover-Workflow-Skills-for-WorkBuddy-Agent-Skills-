# Singing Transcription Reference

## Model choices and licenses
- **GAME (openvpi/GAME v1.0.3)**:
  - `aaatmy/game-large-onnx` (Hugging Face): 5 ONNX files (~394 MB total). Transcribes notes with onset/offset probabilities and MIDI pitch; CPU transcription of ~4 minutes takes ~2.5 minutes on desktop CPUs.
  - Slice handling in `game_transcribe.py`: splits on low-energy intervals above 40 s at minimum RMS to avoid hard cuts.
  - **License**: GAME model weights are released under CC BY-NC-SA 4.0 (non-commercial share-alike) — disclose non-commercial status if distributing derived material covered by model terms, and never redistribute weights inside public skill repos.
- **RMVPE** (`NewComer00/rmvpe-onnx` on Hugging Face, or `rmvpe-onnx` PyPI package): singing-specialized 10 ms F0 + voicing confidence; far cleaner on breathy vocals than generic CREPE (CREPE tiny can octave-under estimate high notes — use only as third cross-check, never sole judge).
- **pYIN** (`librosa.pyin`): slow (~1–2 min for full song) but independent methodology — ideal second voter for octave-error consensus repair.
- **Basic Pitch**: designed for polyphonic instruments; on isolated singing it hallucinates semitone/octave shadow notes and spurious short fragments. Avoid for vocal pitch reference.

## Validated ablation takeaways (why defaults are what they are)
| Strategy | Effect |
|---|---|
| 1/16 grid snapping | Big drop in onset recall @50 ms and boundary F1 — real pop singing is heavily behind/ahead of the beat |
| Merging adjacent same-pitch fragments | Drops onset count and fills natural phrase breaths |
| `vuv_trim` (boundary shift toward RMVPE voiced/unvoiced transition, max ±60 ms) | Preserves consonant preutter and real rests |
| `voting_repair` (RMVPE+pYIN consensus when both within 1 st of each other and both >0.6 st from GAME) | Fixes ~6% of GAME large notes with 0.7–1.6 st local drift or post-mid-song octave errors without touching correct notes |
| Discrete MIDI only (no `pitd`) | Loses slides (`portamento`), vibrato, and microtonal blues pitch; adding `pitd` from RMVPE F0 restores them |

## Rhythm, tuning, and breaths
- Verify BPM by onset autocorrelation/phase rather than trusting tag metadata (e.g., tracks around 120 or 129 BPM with no tempo drift); compute grid only for sanity checks, not forced quantization.
- Detect breath noise in F0 references (low voicing confidence + broadband energy): exclude breath segments from notes (insert rests) rather than transcribing breath as pitch — UTAU synthetic breath has a distinct noisy timbre that listeners dislike.
- Check voicebank sokuon (`っ`) alias support before mapping compact lyric tokens onto notes (`openutau-singer-setup`).

## Filling and aligning lyrics cleanly
- `build_ustx_from_melody.py --lyrics-file` does simple 1-token-per-note assignment. Two common cases:
  1. Note count == mora count (after splitting long melisma notes or joining staccato syllables musically): direct assignment works, OpenUtau phonemizer builds CV/VCV transitions.
  2. Mismatch count: align official kana/mora sequence to note onsets with forced alignment (e.g., SOFA Japanese acoustic model for phoneme boundaries, or dynamic programming over note durations penalizing tiny notes for long vowels). Always inspect multi-phoneme notes (`index_in_note > 0` in `phonemize` JSON) — split lyric into space-separated phonemes only when OpenUtau Japanese presamp supports that format for the target bank.
- Keep official lyrics unchanged in text unless syllable count truly differs (slurred contractations like 〜ちゃう → 〜っちゃう or dropped kanji reading). Never silently rewrite lyrics to dodge alignment — tell the user when note rhythm and syllable count conflict.

## Post-generation checks
1. `text.count("\ntracks:") == 1` and `text.count("\nvoice_parts:") == 1` in `.ustx` (script already asserts).
2. `OpenUtau.Cli phonemize` → zero missing-alias errors (`ok == true`).
3. Render short 10–15 s preview with `--load-pitch none` and compare against reference vocal before rendering full song.
