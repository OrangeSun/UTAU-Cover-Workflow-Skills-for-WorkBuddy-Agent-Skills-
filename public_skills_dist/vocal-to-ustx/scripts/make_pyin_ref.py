#!/usr/bin/env python3
"""Extract independent pYIN F0 reference (npz with times, midi, conf) for voting repair."""
import argparse
import librosa
import numpy as np


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("wav")
    ap.add_argument("out_npz")
    ap.add_argument("--fmin", default="E3", help="Lowest expected MIDI note name, e.g. E3")
    ap.add_argument("--fmax", default="C6", help="Highest expected MIDI note name, e.g. C6")
    args = ap.parse_args()

    y, sr = librosa.load(args.wav, sr=22050, mono=True)
    f0, flag, prob = librosa.pyin(
        y, fmin=librosa.note_to_hz(args.fmin), fmax=librosa.note_to_hz(args.fmax),
        sr=sr, hop_length=512, frame_length=2048)
    times = librosa.frames_to_time(np.arange(len(f0)), sr=sr, hop_length=512)
    midi = np.where(flag & (prob > 0.35), 69 + 12 * np.log2(np.maximum(f0, 1e-6) / 440.0), 0.0)
    np.savez(args.out_npz, midi=midi, times=times, conf=prob)
    print(f"pYIN ref saved: frames={len(midi)} voiced={np.mean(midi > 0) * 100:.1f}%")


if __name__ == "__main__":
    main()
