---
name: cover-mix-master
description: Mix and master a vocal stem with an accompaniment stem (piano, instrumental, synth backing) using pure numpy/scipy DSP and FFmpeg loudness measurement. This skill should be used for shortening intros/interludes, deleting intro bars, preserving full accompaniment outro tails, sample-exact multi-track splicing, sidechain ducking, or mastering to -14 LUFS and -1 dBTP without commercial plugins.
agent_created: true
---

# Cover Mix & Master (Pure Python DSP)

Professional-leaning stereo vocal + accompaniment mix chain with timeline splicing, built entirely from numpy/scipy DSP and FFmpeg measurement. Works offline when `pedalboard` / `pyloudnorm` cannot be pip-installed.

## Core rules

1. **Never cut accompaniment at vocal end.** Outro tails and reverb decays belong to the master; pad the shorter stem with zeros to `max(len(v), len(p))` and fade only after the last active audio (typically -72 dBFS threshold).
2. **Cut on musical boundaries.** Align cut start/end to bar or beat multiples (`bar_sec = 240 / bpm` for 4/4), and pick cut points where chord progressions connect naturally (e.g. IV→I) and vocals are resting. Script prints warnings if cuts land off-bar or remove sung vocal segments.
3. **Apply cuts identically to every stem** (sample-exact same arrays) so vocal and accompaniment relative timing never drifts. Export `*_cuts_map.json` so subtitle/PV scripts can remap old timestamps to the edited timeline.

## Quick start

Run self-test first (synthesizes test stems, runs full mix + loudness loop, checks LUFS/TP and tail preservation):
```bash
python scripts/mix_master.py --self-test
```

Real mix (CLI):
```bash
python scripts/mix_master.py --vocal vocal.wav --accomp piano.wav --out-wav final.wav \
  --cuts "0-4,72-80" --bpm 120 --target-lufs -14 --tp-ceiling -1.0 --mp3 final.mp3
```
Or via `--config mix.json` for full parameter override (including nested DSP settings via `cfg_override`):
```json
{
  "vocal": "vocal.wav", "accomp": "piano.wav", "out_wav": "final.wav",
  "cuts": [[0.0, 4.0], [72.0, 80.0]], "bpm": 120,
  "target_lufs": -14.0, "tp_ceiling": -1.0, "vocal_ratio_db": 4.2, "reverb_wet": 0.2
}
```

## Built-in signal chain

- **Vocal**: HPF 80 Hz → -1.5 dB @ 280 Hz mud cut → +1 dB @ 3.2 kHz presence → 4:1 soft-knee compressor (attack 12 ms / release 140 ms, threshold relative to active vocal median) → median-preserving makeup → lookahead limiter (-4 dB ceiling) → stereo FFT convolution hall reverb (wet RMS = 0.20 × dry RMS, band-limited send 200 Hz–6.5 kHz, pre-delay 22 ms).
- **Accompaniment**: HPF 38 Hz → -1 dB low shelf @ 250 Hz → gentle 2:1 compression → vocal-driven sidechain ducking (up to -2.8 dB while singing, releasing cleanly in interludes/outros).
- **Bus**: balance singing-section vocal/accompaniment RMS ratio (default +4.2 dB vocal over accompaniment) → gentle 1.5:1 glue compressor → pure linear gain iterations to -14 LUFS → 4× oversampled true-peak limiter (≤ -1 dBTP) → exact integer-ratio resampling (`resample_poly` via `gcd`) to 48 kHz / 24-bit PCM WAV + optional 320 kbps MP3.

## Details

Read `references/mixing-guide.md` for:
- why FFmpeg `loudnorm` is used **only for measurement** (dynamic loudnorm re-compresses and causes pumping);
- how `*_cuts_map.json` remaps timestamps for PV lyrics after cuts;
- piano accompaniment synthesis tips (FluidSynth + CC BY 3.0 SF2 attribution rules);
- LRA interpretation and tuning loudness swings without touching `dyn` further.
