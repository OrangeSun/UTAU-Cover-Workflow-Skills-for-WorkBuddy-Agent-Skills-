"""Reusable objective evaluation of vocal-to-MIDI pipelines against F0 reference.

Metrics follow MIR / singing transcription conventions:
  RPA   : raw pitch accuracy within 50 cents on jointly voiced frames
  RCA   : raw chroma accuracy (octave-equivalent) within 50 cents
  VUV   : voiced/unvoiced accuracy over all frames
  Recall: share of reference voiced frames covered by predicted notes
  Extraneous: share of predicted voiced frames absent from reference
  Onset : share of reference note onsets matched within 50 / 100 ms

Usage: python evaluate_melody.py vocals.wav candidate_a.json [candidate_b.json ...]
"""
import json
import sys
import numpy as np
import librosa

SR = 22050
HOP = 512


def hz_to_midi(f):
    return 69 + 12 * np.log2(f / 440.0)


def build_curve(notes, times, n):
    curve = np.zeros(n, dtype=np.float64)
    for s, e, p, *rest in notes:
        a = max(0, int(np.searchsorted(times, s, side="left")))
        b = min(n, int(np.searchsorted(times, e, side="right")))
        if b > a:
            curve[a:b] = p
    return curve


def onset_positions(voiced, times, min_gap=0.09):
    pos = []
    was = False
    for i, v in enumerate(voiced):
        if v and not was:
            if not pos or times[i] - pos[-1] > min_gap:
                pos.append(times[i])
        was = v
    return np.array(pos)


def evaluate(name, notes, ref, times):
    pred = build_curve(notes, times, len(ref))
    rv, pv = ref > 0, pred > 0
    both = rv & pv
    diff = pred[both] - ref[both]
    cents = 100.0 * diff
    rpa = np.mean(np.abs(cents) <= 50) * 100
    rca = np.mean((np.abs(cents) <= 50) | (np.abs(np.abs(cents) - 1200) <= 50)) * 100
    vuv = np.mean(rv == pv) * 100
    recall = np.sum(both) / max(1, np.sum(rv)) * 100
    extraneous = np.sum(pv & ~rv) / max(1, np.sum(pv)) * 100
    ref_on = onset_positions(rv, times)
    pred_on = np.array(sorted(set(round(float(s), 4) for s, e, p, *r in notes)))
    if len(ref_on) and len(pred_on):
        d = np.min(np.abs(ref_on[:, None] - pred_on[None, :]), axis=1)
        o50, o100 = np.mean(d <= 0.05) * 100, np.mean(d <= 0.10) * 100
        # note-boundary F1 with 50 ms tolerance (both directions)
        d2 = np.min(np.abs(pred_on[:, None] - ref_on[None, :]), axis=1)
        prec = np.mean(d2 <= 0.05) * 100
        rec = np.mean(d <= 0.05) * 100
        f1 = 2 * prec * rec / max(1e-9, prec + rec)
    else:
        o50 = o100 = f1 = 0.0
    durs = np.array([e - s for s, e, p, *r in notes])
    print(f"--- {name}")
    print(f"  notes={len(notes):4d}  voiced={np.sum(durs):6.1f}s  "
          f"mean_dur={np.mean(durs):.3f}s  range={min(p for s,e,p,*r in notes):.0f}..{max(p for s,e,p,*r in notes):.0f}")
    print(f"  RPA={rpa:5.1f}%  RCA={rca:5.1f}%  VUV={vuv:5.1f}%  "
          f"ref_recall={recall:5.1f}%  extraneous={extraneous:5.1f}%")
    print(f"  onset_recall <=50ms={o50:5.1f}%  <=100ms={o100:5.1f}%  boundary_F1@50ms={f1:5.1f}%  "
          f"(ref_on={len(ref_on)}, pred_on={len(pred_on)})")


def main():
    src = sys.argv[1]
    if src.endswith(".npz"):
        z = np.load(src)
        ref = z["midi"]
        if "times" in z:
            times = z["times"]
        else:
            times = librosa.frames_to_time(np.arange(len(ref)), sr=int(z["sr"]), hop_length=int(z["hop"]))
        label = f"F0-ref {src}"
    else:
        y, sr = librosa.load(src, sr=SR, mono=True)
        f0, flag, prob = librosa.pyin(
            y, fmin=librosa.note_to_hz("G3"), fmax=librosa.note_to_hz("A#5"),
            sr=sr, hop_length=HOP, frame_length=2048)
        times = librosa.frames_to_time(np.arange(len(f0)), sr=sr, hop_length=HOP)
        ref = np.where(flag & (prob > 0.4), hz_to_midi(f0), 0.0)
        label = f"pYIN {src}"
    print(f"REFERENCE {label}: {times[-1]:.2f}s, voiced={np.mean(ref>0)*100:.1f}%, "
          f"onsets={len(onset_positions(ref>0, times))}")
    for path in sys.argv[2:]:
        data = json.load(open(path, encoding="utf-8"))
        notes = data["notes"] if isinstance(data, dict) else data
        evaluate(path, notes, ref, times)


if __name__ == "__main__":
    main()
