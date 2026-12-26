# UTAU `dyn` Guide

## 1. Units and empirical slope
- In OpenUtau USTX `curves` (`abbr: dyn`), `xs` are ticks and `ys` are integers in **0.1 dB** (so `y = 23` = +2.3 dB), with `breaks: []` unless step transitions are intended.
- Actual audio loudness change is slightly less than nominal dyn difference (filter/envelope side effects). Empirically fitting `measured_dB` vs `dyn_diff_dB` on a UTAU vocal rendered with identical phonation gave `measured_dB ≈ 0.952 * dyn_dB - 0.011` (residual std ~0.22 dB). Dividing target dB by `0.952` compensates for this (`GAIN_SLOPE` in script).
- If pushing dyn very hard (>6 dB sustained boosts), clipping on the instrument bus can alter timbre before loudness reaches target — keep `limit_db` moderate (4.5 dB) and use the mixer compressor for stabilization.

## 2. Time-unit conversion in USTX
- `note.position` and `note.duration` are in ticks where `resolution` (commonly 480) ticks = one beat at `bpm`.
- At `bpm = 120` and `resolution = 480`, 1 tick = `60000 / (120*480) = 1.0417 ms` (960 ticks/sec). Never assume `1 ms = 1 tick` unless the project truly has 1000 ticks/sec.
- Script builds a piecewise `tick -> ms` map from `tempos` list if present, otherwise constant `bpm`.

## 3. Pure-vowel window anchor logic
- For note start `T` and duration `D`:
  - Lower bound `b0 = min(T + max(25 ms, 0.12 D), T + 0.35 D)` — skips consonant attack.
  - Upper bound: if next note starts with no gap (`gap < 5 ms`, legato), cap `b1` at `T_next - cf_margin` where `cf_margin ≈ max(12 ms, preutter - overlap + 15 ms)` to avoid crossfade tail overlap; otherwise `b1 = T + 0.62 D`.
  - Skip notes shorter than 45 ms, sokuon (`っ`), rests (`R`), and windows narrower than 20 ms (better to leave tiny consonant-heavy notes interpolated from neighbors than to measure plosive silence).
- Compensation formula: `comp_i = max_comp_db * tanh(alpha * (local_target_i - L_i) / max_comp_db)` where `local_target` is a Gaussian-weighted (σ=350 ms) neighborhood mean excluding note `i`. Subtract median so compensation does not shift overall loudness. Anchor at window centers, PCHIP-interpolate, smooth with σ=20 ms.

## 4. Why "multiple singers" happens (and how to fix)
- Cause: overlap widened beyond original crossfade overlap lets the previous vowel continue into the next syllable's vowel core; two distinct formant envelopes play simultaneously and beat against each other.
- Fix: restore `overlap`/`preutter` and clear `phoneme_overrides` back to the last clean baseline (verify with `phonemize` before/after comparison: identical `phoneme` sequence and `ms` positions). Adjust loudness purely via `dyn` afterwards. Never use overlap editing to make a note louder.

## 5. Choosing between recipes
- **Two-layer dyn (compensation + phrase arch)**: good for intimate ballads when listener wants clear phrase breathing. Keep phrase arch peak ~1–2.5 dB; more than 4 dB often reads as "volume pumping" to listeners.
- **Flat dyn + mix compressor (recommended default when user complains volume swings are too big)**: compensate syllable-to-syllable timbre imbalance (each vowel has a different natural recording RMS — e.g. 10–14 dB spread between open vowels and fricative-heavy syllables is common), remove phrase dyn arch, and let a 4:1 soft-knee mix compressor + lookahead limiter control peaks. Pair with EBU R128 loudness normalization (-14 LUFS) and check LRA (Loudness Range) — aim ~5–7 LU for a calm pop/ballad vocal.

## 6. Verification checklist
- Note count, `position`, `duration`, `lyric`, and `phoneme_overrides` identical before/after.
- Optional `--render` runs `OpenUtau.Cli phonemize` before and after and asserts `(phoneme, ms, duration_ms)` signatures are identical.
- Never overwrite voicebank `.frq` files or touch singer installation folders during dyn iteration.
