"""Precision refinement of GAME singing-voice notes against an RMVPE F0 curve.

Design validated by ablation on two independent F0 references (RMVPE and CREPE):
  - preserve GAME's fine note segmentation (aggressive merging destroys real onsets)
  - trim boundaries toward RMVPE voiced transitions within +/-60 ms
  - repair only clearly wrong pitches (1-2 semitone drift, octave errors) using
    stable-interior F0 evidence; leave agreeing notes untouched
  - heavy grid snapping is disabled by default because it degrades onset accuracy

Usage:
  python refine_melody.py game.json rmvpe_ref.npz out.json [--mid out.mid]
"""
import argparse
import json
import numpy as np
import pretty_midi


def stable_pitch(times, midi, conf, s, e, margin=0.025, min_frames=5, min_conf=0.45):
    """Robust F0 estimate from the steady interior of a note."""
    i0 = int(np.searchsorted(times, s + margin))
    i1 = int(np.searchsorted(times, e - margin))
    if i1 - i0 < min_frames:
        i0 = int(np.searchsorted(times, s))
        i1 = int(np.searchsorted(times, e))
    if i1 <= i0:
        return None
    vals = midi[i0:i1]
    cf = conf[i0:i1]
    mask = (vals > 0) & (cf >= min_conf)
    if np.sum(mask) < min_frames:
        return None
    v, w = vals[mask], np.clip(cf[mask], 0.05, 1.0)
    med = float(np.median(v))
    keep = np.abs(v - med) < 0.6
    v, w = v[keep], w[keep]
    if len(v) < min_frames:
        return None
    mode = med
    for _ in range(3):
        d = v - mode
        g = w * np.exp(-0.5 * (d / 0.35) ** 2)
        mode = float(np.sum(v * g) / max(1e-9, np.sum(g)))
    return mode, float(np.median(cf[mask])), float(np.median(np.abs(v - mode))), int(len(v))


def vuv_trim(notes, times, midi, max_shift=0.06, min_dur=0.03):
    """Clamp note boundaries toward the nearest voiced/unvoiced transition."""
    voiced = midi > 0
    out = []
    for s, e, p, *rest in notes:
        i0 = int(np.searchsorted(times, s))
        i1 = int(np.searchsorted(times, e))
        if i1 <= i0:
            continue
        seg = voiced[i0:i1]
        if not np.any(seg):
            continue
        first = i0 + int(np.argmax(seg))
        last = i1 - 1 - int(np.argmax(seg[::-1]))
        ns = max(s - max_shift, min(s + max_shift, float(times[first])))
        ne = max(e - max_shift, min(e + max_shift, float(times[last]) + 0.01))
        if ne - ns < min_dur:
            continue
        out.append([round(ns, 4), round(ne, 4), int(round(p)), *rest])
    return out


def targeted_repitch(notes, times, midi, conf, min_delta=0.6, octave_mad=0.30):
    """Repair only notes whose pitch conflicts with stable F0 evidence."""
    out = []
    stats = {"checked": 0, "repaired": 0, "octave_repaired": 0, "uncertain": 0}
    for row in notes:
        s, e, p = row[0], row[1], row[2]
        r = stable_pitch(times, midi, conf, s, e)
        q = int(round(p))
        if r is not None:
            fp, cf, mad, nfr = r
            stats["checked"] += 1
            delta = fp - p
            is_octave = abs(delta) >= 6
            # Octave repairs require stronger stability evidence
            ok = (cf >= 0.5 and mad <= octave_mad and
                  (nfr >= 8 if is_octave else nfr >= 5))
            if ok and abs(delta) >= min_delta and abs(delta) <= 13:
                q = int(round(fp))
                stats["repaired"] += 1
                if is_octave:
                    stats["octave_repaired"] += 1
            elif abs(delta) >= min_delta:
                stats["uncertain"] += 1
        out.append([row[0], row[1], q, *row[3:]])
    return out, stats


def voting_repair(notes, times, midi, conf, vote_times, vote_midi, vote_conf,
                  min_delta=0.6, agree=1.0):
    """Repair pitch only when two independent F0 estimators agree against GAME."""
    out = []
    stats = {"vote_repaired": 0, "vote_octave": 0}
    for row in notes:
        s, e, p = row[0], row[1], row[2]
        a = stable_pitch(times, midi, conf, s, e, min_frames=3, min_conf=0.35)
        b = stable_pitch(vote_times, vote_midi, vote_conf, s, e, min_frames=3, min_conf=0.30)
        q = int(round(p))
        if a is not None and b is not None:
            ma, mb = a[0], b[0]
            if abs(ma - mb) <= agree:
                consensus = 0.5 * (ma + mb)
                delta = consensus - p
                if min_delta <= abs(delta) <= 13:
                    q = int(round(consensus))
                    stats["vote_repaired"] += 1
                    if abs(delta) >= 6:
                        stats["vote_octave"] += 1
        out.append([row[0], row[1], q, *row[3:]])
    return out, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("game_json")
    ap.add_argument("ref_npz")
    ap.add_argument("out_json")
    ap.add_argument("--bpm", type=float, default=129.0)
    ap.add_argument("--min-delta", type=float, default=0.6)
    ap.add_argument("--vuv-shift", type=float, default=0.06)
    ap.add_argument("--vote-ref", default=None, help="second independent F0 .npz for consensus repair")
    ap.add_argument("--mid", default=None)
    args = ap.parse_args()

    data = json.load(open(args.game_json, encoding="utf-8"))
    notes = data["notes"] if isinstance(data, dict) else data
    z = np.load(args.ref_npz)
    times, midi = z["times"], z["midi"]
    conf = z["conf"] if "conf" in z else np.ones_like(midi)

    trimmed = vuv_trim(notes, times, midi, max_shift=args.vuv_shift)
    if args.vote_ref:
        v = np.load(args.vote_ref)
        vconf = v["conf"] if "conf" in v else np.ones_like(v["midi"])
        repaired, stats = voting_repair(
            trimmed, times, midi, conf, v["times"], v["midi"], vconf,
            min_delta=args.min_delta)
    else:
        repaired, stats = targeted_repitch(trimmed, times, midi, conf, min_delta=args.min_delta)
    out = {"bpm": args.bpm, "source": "GAME + RMVPE/pYIN precision refinement",
           "stats": {"input_notes": len(notes), "trimmed_notes": len(trimmed), **stats},
           "notes": repaired}
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    if args.mid:
        pm = pretty_midi.PrettyMIDI(initial_tempo=args.bpm)
        inst = pretty_midi.Instrument(program=0, name="Refined Lead Vocal")
        for s, e, p, *_ in repaired:
            inst.notes.append(pretty_midi.Note(velocity=90, pitch=int(p), start=s, end=e))
        pm.instruments.append(inst)
        pm.write(args.mid)
    print(f"refined: {len(notes)} -> {len(repaired)} notes, {stats}, "
          f"mean_dur={np.mean([e-s for s,e,p,*_ in repaired]):.3f}s")


if __name__ == "__main__":
    main()
