# Mixing & Mastering Reference

## 1. Why measure-only loudnorm + linear gain
- FFmpeg `loudnorm` in its default mode applies dynamic gain riding + a built-in limiter to hit integrated loudness on short timescales. On a vocal that already had `dyn` fluctuations, this introduces a second layer of pumping.
- Instead: write temp float WAV, run `ffmpeg -af loudnorm=print_format=json` **only to read `input_i` (integrated LUFS)**, apply pure linear scalar gain `10^((target_lufs - lufs)/20)`, then run our lookahead true-peak limiter (`4x` oversampled via `resample_poly`). Repeat 3 iterations → converges to target LUFS within ±0.05 LU while LRA stays natural.
- Bilibili / general streaming reference target: **-14 LUFS integrated, true peak ≤ -1.0 dBTP**. Pop/ballad LRA around **5–7 LU** feels calm and controlled; LRA > 10 LU often feels like syllable volume jumping.

## 2. Timeline cuts and subtitle remapping
- `apply_cuts` extracts kept intervals `[0,a0], [b0,a1], [b1,...]` with 8 ms cosine edge fades at splice points to prevent clicks. All stems use the **exact same kept sample indices** → zero relative drift.
- Output `*_cuts_map.json` contains:
  ```json
  {"cuts": [[0.0, 4.0], [72.0, 80.0]], "kept": [[4.0, 72.0], ...], "duration_sec": 218.9}
  ```
- Convert any pre-cut timestamp `t` to new timeline in Python:
  ```python
  def map_t(t_old, cuts):
      shift = 0.0
      for a, b in cuts:
          if t_old >= b - 1e-9: shift += b - a
          elif t_old > a: return a - shift  # inside removed region -> clamps to cut point
          else: break
      return t_old - shift
  ```
- Choose cuts where chord harmony matches across the splice: for J-pop IV→V→iii→vi loops (e.g. E→B→F#m7→G#m style), cutting complete 4-bar cycles at IV→I boundary sounds seamless. Always check vocal RMS inside cut intervals is silent (< -45 dBFS).

## 3. Why tail loss happened historically (and how script prevents it)
- Common bug: `L = min(len(vocal), len(piano))` followed by `piano = piano[:L]` or trimming to `vocal_end + 1s`. If the piano outro is 10 seconds after vocals end, this deletes the entire outro!
- This script: `L = max(len(vocal), len(piano))`, zero-pads shorter array; finds the last 100 ms window with RMS > -72 dBFS across **both** stems; sets fade start 1.5 s before that point and fade end 0.75 s after, then trims to fade end. Accompaniment natural decay is fully preserved.

## 4. Compressor and sidechain settings that worked
- Vocal compressor threshold relative to **active body median** (`median of 20ms block levels > -38 dBFS`) minus 3 dB, ratio 4:1, knee 6 dB, attack 12 ms, release 140 ms. Using a relative threshold adapts automatically to different singers/gains without manual dBFS calibration; makeup restores pre-compressor median so balance tuning stays exact.
- Sidechain ducking: depth `-2.8 * clip((v_db + 38)/18, 0, 1)` smoothed with 45 ms attack / 320 ms release, interpolated from control-rate (hop=44) to sample-rate using `np.interp` — never index sample-rate arrays directly with control-rate boolean masks (causes shape mismatch).

## 5. Piano / backing synthesis notes
- Rendering MIDI to WAV with FluidSynth (`fluidsynth -ni soundfont.sf2 input.mid -F out.wav -r 44100`) keeps separation clean and fast.
- Check SoundFont license before publishing: e.g., many grand piano SF2 packs are **CC BY 3.0** → credit sample creator/curator, link the license URL (`https://creativecommons.org/licenses/by/3.0/`), and note modifications ("audio edited and mixed"). Non-commercial-only (CC BY-NC) SF2s restrict monetized uploads.
- Self-arranged piano MIDI contains **no original song master recording**, which avoids direct master-recording fingerprint matching on video platforms (melody/composition rights still apply — handle via `cover-release-compliance`).
