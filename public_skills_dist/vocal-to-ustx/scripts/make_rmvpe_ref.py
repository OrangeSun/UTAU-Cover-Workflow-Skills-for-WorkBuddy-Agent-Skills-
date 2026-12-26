#!/usr/bin/env python3
"""Extract primary singing-voice F0 (10ms hop) with RMVPE ONNX as MIDI-note npz."""
import argparse
import numpy as np
import soundfile as sf
from rmvpe_onnx import RMVPE


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("wav")
    ap.add_argument("out_npz")
    ap.add_argument("--model-path", default=None, help="Path to RMVPE .onnx (uses rmvpe-onnx default if omitted)")
    ap.add_argument("--device", default=None, help="Inference device for rmvpe_onnx (e.g. cpu, cuda)")
    args = ap.parse_args()

    y, sr = sf.read(args.wav, dtype="float32")
    if y.ndim > 1:
        y = y.mean(axis=1)
    rmvpe = RMVPE(args.model_path, device=args.device) if args.device else RMVPE(args.model_path)
    times, f0, conf, _ = rmvpe.predict(y, sr)
    midi = np.where((f0 > 0) & (conf > 0.03), 69 + 12 * np.log2(np.maximum(f0, 1e-6) / 440.0), 0.0)
    np.savez(args.out_npz, midi=midi, conf=conf, f0=f0, times=times)
    print(f"RMVPE ref saved: frames={len(midi)}, dt={np.median(np.diff(times)):.4f}s, "
          f"voiced={np.mean(midi > 0) * 100:.1f}%")


if __name__ == "__main__":
    main()
