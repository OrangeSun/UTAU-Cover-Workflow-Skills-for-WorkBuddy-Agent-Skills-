---
name: utau-dyn-tuning
description: Tune UTAU `dyn` volume dynamics in OpenUtau USTX projects — compensate per-syllable loudness imbalance without touching phonation/overlap, add optional musical phrase contours, or flatten dynamics and verify renders. This skill should be used when a UTAU vocal sounds jumpy in volume, uneven between kana, overly loud/quiet on specific words, or exhibits "multiple singers" chorus artifacts after overlap edits.
agent_created: true
---

# UTAU `dyn` Tuning (Safe Phonation-Preserving)

Use this skill to shape UTAU loudness with `dyn` curves while guaranteeing that phonation, crossfades, and phoneme timings stay untouched.

## Golden rules

1. **Do not widen `overlap` to fix loudness or smoothness.** Increasing overlap past defaults stacks two different vowel formants simultaneously, producing the classic "multiple singers / chorus" artifact. Leave `overlap`, `preutter`, `phoneme_overrides` at the user's approved baseline.
2. **Never measure/chase consonant closure dips.** Perceived syllable loudness lives in the **pure vowel body**, not the 15–25 dB silent gap of plosives/fricatives. Always measure inside pure-vowel windows bounded away from crossfade tails.
3. **Align dB scale with the user before applying big changes.** "A little quieter" almost always means **2–3 dB**, never 10–15 dB. Confirm scale if ambiguous.
4. **Baseline recipe that works best for jumpy UTAU vocals:** gentle syllable compensation (`alpha≈0.85`, `max_comp_db≈3.0`, musical arch `0`) + a mix-stage compressor (see `cover-mix-master`). Avoid large dramatic dyn swings unless explicitly requested.

## Workflow

1. Render the exact baseline USTX once (deterministic settings, `--load-pitch none`) to obtain `--ref-wav`. Do not measure loudness from a different phonation version.
2. Run self-test first on a new environment if desired:
   ```bash
   python scripts/apply_dyn.py --self-test
   ```
3. Build new `dyn` curve:
   ```bash
   # Recommended default: vowel compensation only (flat phrase-level baseline)
   python scripts/apply_dyn.py --ustx tuned.ustx --ref-wav tuned_base.wav --out-ustx tuned_dyn.ustx \
     --alpha 0.85 --max-comp-db 3.0 --limit-db 4.5 --musical-depth-db 0

   # Optional: render and verify phonemize output is 100% unchanged (proves timing/phonation untouched)
   python scripts/apply_dyn.py --ustx tuned.ustx --ref-wav tuned_base.wav --out-ustx tuned_dyn.ustx --render
   ```
4. Optional phrase-level human feel: add `--musical-depth-db 2.0` (range 1.5–2.5). Only use when user asks for stronger expressive volume contour; render and compare LRA/loudness with `cover-mix-master`.

## Details

Read `references/dyn-guide.md` for:
- why `dyn` values are integers in `0.1 dB` and why we divide compensation by empirical slope `0.952`;
- time-unit conversion (`resolution`, `bpm`, `tempos`) used by the script;
- comparison of "two-layer dyn" vs "flat dyn + compressor";
- common failure diagnoses (LRA still high after dyn work → fix in compressor, not by deeper dyn pits).
