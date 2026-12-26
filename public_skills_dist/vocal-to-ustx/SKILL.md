---
name: vocal-to-ustx
description: Transcribe singing vocals from reference audio into accurate OpenUtau USTX projects. This skill should be used when generating MIDI/USTX from a song, comparing Basic Pitch vs GAME singing transcription, fixing octave/semitone pitch errors with RMVPE/pYIN references, embedding continuous F0 (pitd) curves, or assigning lyrics to transcribed notes.
agent_created: true
---

# Vocal to USTX Transcription

Convert a reference vocal track into a clean OpenUtau `.ustx` with continuous pitch (`pitch.data` / `pitd`) curves, validated by two independent F0 estimators. Validated by ablation — avoid shortcuts that looked convenient but measurably damaged rhythm/pitch.

## Pipeline overview

1. **Vocal separation** (recommended if starting from full mix):
   - Use Demucs (`python -m demucs --two-stems=vocals -n htdemucs song.wav`) or any clean vocal stem.
   - Convert mono 22050 Hz wav via ffmpeg. Measure BPM from onset phase (constant vs drifting; a steady track like 129.2 BPM must not be guessed loosely).
2. **GAME large singing transcription (NOT Basic Pitch):**
   - Download `openvpi/GAME` v1.0.3 **large** ONNX (e.g. `aaatmy/game-large-onnx` on Hugging Face). **License note: GAME weights are CC BY-NC-SA 4.0 (non-commercial)** — check current terms and do not bundle weights with this skill or in public repos.
   - Run:
     ```bash
     python scripts/game_transcribe.py vocals.wav game.mid --json game.json --model-dir /path/to/game-large-onnx --lang ja --bpm 129.0
     ```
     (`--lang`: `ja`, `en`, `zh`, `yue`, or `""` universal. Use large `config.json` language IDs — small and large configs differ for `yue`.)
3. **Two independent F0 references + precision repair:**
   ```bash
   python scripts/make_rmvpe_ref.py vocals.wav rmvpe.npz --model-path /path/to/rmvpe.onnx
   python scripts/make_pyin_ref.py vocals.wav pyin.npz --fmin E3 --fmax C6
   python scripts/refine_melody.py game.json rmvpe.npz refined.json --vote-ref pyin.npz --bpm 129.0 --mid refined.mid
   ```
   - RMVPE (10 ms hop, voicing confidence) is the primary reference; pYIN only votes to repair notes whose stable interior deviates >0.6 semitones when both refs agree within 1 semitone (fixes octave jumps safely).
4. **Evaluate objectively against BOTH references:**
   ```bash
   python scripts/evaluate_melody.py rmvpe.npz game.json refined.json
   python scripts/evaluate_melody.py pyin.npz game.json refined.json
   ```
   Compare RPA (±50 cents raw pitch accuracy), VUV, extraneous voiced share, onset recall @50 ms, and boundary F1. Never judge from RPA alone — a model that merges notes into long drones can have high VUV and poor onset recall.
5. **Build USTX with pitd curve and exact ticks (do NOT use `OpenUtau.Cli ustx`):**
   ```bash
   python scripts/build_ustx_from_melody.py refined.json song.ustx --bpm 129.0 --f0 rmvpe.npz --lyrics-file lyrics_kana.txt
   ```
   - Writes ticks directly (`480 * bpm / 60` ticks/sec), avoiding the fixed 4-beat leading offset of `OpenUtau.Cli ustx`.
   - Embeds RMVPE F0 sampled every 30 ms as cents deviation in `pitch.data` (`pitd`), preserving vibrato and pitch slides.
   - `--lyrics-file` contains whitespace-separated kana tokens (one per note; must match note count). Use OpenUtau's Japanese phonemizer (`JapanesePresampPhonemizer` for CVVC banks) to split multi-mora into notes later, or align via SOFA/DP boundaries.
   - Verify with `OpenUtau.Cli phonemize song.ustx` and open in GUI (`phonemize` alone won't catch duplicated YAML keys — script asserts single `tracks:`/`voice_parts:`).

## Blacklist (proven harmful in ablation)

- `spotify/basic-pitch` for singing (treated as generic instrument → 45%+ false voiced frames, ~32% onset recall).
- Aggressive snapping to 1/16 grid and merging adjacent same-pitch fragments (kills syncopated onsets and phrase breaths).
- Overwriting every note pitch with a single F0 median without confidence/second-reference check (shifts intentional slides).

## Details and dependencies

Read `references/transcription-guide.md` for model download notes, SOFA lyric alignment guidance, and breath/noise handling. Python dependencies: `numpy`, `soundfile`, `librosa`, `pretty_midi`, `onnxruntime`, `pyyaml`, `rmvpe-onnx`; Demucs/ffmpeg optional for stem separation. Do not commit model files or copyrighted vocal stems to public repositories.
