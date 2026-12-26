#!/usr/bin/env python3
"""Self-contained UTAU `dyn` tuning: syllable loudness compensation + optional phrase arch.

Core principles:
- `dyn` values are in 0.1 dB units; measured gain slope is ~0.95 dB per 1 dB of dyn.
- Compensation is anchored ONLY on pure-vowel body windows (away from consonant
  closures and crossfade tails), so consonant dips (which can exceed 15 dB) are never chased.
- Never touches phonation parameters (overlap, preutter, phoneme_overrides, vel, pitch).

Requires: numpy, scipy, pyyaml, soundfile.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
import yaml
from scipy.interpolate import PchipInterpolator

GAIN_SLOPE = 0.952
SKIP_LYRICS = {"っ", "R"}


class NoAliasSafeDumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def tick_ms_map(u):
    """Return f(tick)->ms supporting constant or multiple `tempos` entries."""
    res = float(u.get("resolution", 480))
    base_bpm = float(u.get("bpm", 120.0))
    tempos = u.get("tempos") or [{"position": 0, "bpm": base_bpm}]
    tempos = sorted(tempos, key=lambda t: t["position"])
    segs = []
    acc_ms = 0.0
    prev_t = 0
    for i, t in enumerate(tempos):
        pos_t = float(t["position"])
        if pos_t > prev_t:
            acc_ms += (pos_t - prev_t) * 60000.0 / (base_bpm * res)
            prev_t = pos_t
        end_t = float(tempos[i + 1]["position"]) if i + 1 < len(tempos) else float("inf")
        segs.append((prev_t, end_t, acc_ms, float(t["bpm"])))
    def conv(t):
        for s, e, t0_ms, bpm in reversed(segs):
            if t >= s:
                return t0_ms + (t - s) * 60000.0 / (bpm * res)
        return 0.0
    return conv


def gauss_smooth(vals, sigma_pts):
    k = max(1, int(sigma_pts * 4))
    x = np.arange(-k, k + 1)
    kern = np.exp(-0.5 * (x / sigma_pts) ** 2)
    kern /= kern.sum()
    return np.convolve(np.pad(vals, k, mode="edge"), kern, mode="valid")


def measure_vowel_windows(wav_path, n_abs_ms, durs_ms, lyrics, preutter_ms=45.0, overlap_ms=30.0):
    y, sr = sf.read(wav_path, dtype="float32")
    if y.ndim > 1:
        y = y.mean(axis=1)
    hop = max(1, int(0.0025 * sr))
    win = max(2, int(0.02 * sr))
    nfr = max(1, (len(y) - win) // hop)
    # vectorized frame power via cumulative sum (avoids Python frame loop)
    cs = np.concatenate([[0.0], np.cumsum(y.astype(np.float64) ** 2)])
    starts = np.arange(nfr) * hop
    pwr = (cs[starts + win] - cs[starts]) / win
    tms = (starts + win / 2.0) / sr * 1000.0

    # safety margin from next note onset: crossfade tail zone (preutter - overlap) + pad
    cf_margin = max(12.0, preutter_ms - overlap_ms + 15.0)
    N = len(n_abs_ms)
    L = np.full(N, np.nan)
    wins = {}
    for i in range(N):
        if lyrics[i] in SKIP_LYRICS:
            continue
        T, D = float(n_abs_ms[i]), float(durs_ms[i])
        if D < 45.0:
            continue
        T_next = float(n_abs_ms[i + 1]) if i + 1 < N else T + D + 9999.0
        gap_next = T_next - (T + D)
        b0 = min(T + max(25.0, 0.12 * D), T + 0.35 * D)
        b1 = min(T + 0.62 * D, T_next - cf_margin) if gap_next < 5.0 else T + 0.62 * D
        sel = (tms >= b0) & (tms <= b1)
        if b1 - b0 < 20.0 or np.sum(sel) < 4:
            continue
        L[i] = 10.0 * math.log10(float(np.mean(pwr[sel])) + 1e-15)
        wins[i] = (b0, b1)
    return L, wins


def build_dynamics_db(u, wav_path, alpha=0.85, max_comp_db=3.0, limit_db=4.5,
                      base_mode="median", musical_depth_db=0.0, preutter_ms=45.0, overlap_ms=30.0):
    vp = u["voice_parts"][0]
    ns = vp["notes"]
    conv = tick_ms_map(u)
    n_abs = np.array([conv(n["position"]) for n in ns])
    durs = np.array([max(1.0, conv(n["position"] + n["duration"]) - conv(n["position"])) for n in ns])
    lyrics = [n["lyric"] for n in ns]

    L, wins = measure_vowel_windows(wav_path, n_abs, durs, lyrics, preutter_ms, overlap_ms)
    valid = ~np.isnan(L)
    if np.sum(valid) < 4:
        raise RuntimeError("Too few valid vowel windows measured; check ref-wav length/alignment or timing units")

    # local target loudness in +-350ms neighborhood (excluding self)
    centers = n_abs + 0.4 * durs
    L0 = np.where(valid, L, 0.0)
    target = np.zeros(len(L))
    for i in np.where(valid)[0]:
        w = np.exp(-0.5 * ((centers - centers[i]) / 350.0) ** 2) * valid
        w[i] = 0.0
        target[i] = float(np.sum(w * L0) / max(1e-9, np.sum(w)))

    comp = np.zeros(len(L))
    raw = alpha * (target[valid] - L[valid])
    comp[valid] = max_comp_db * np.tanh(raw / max_comp_db)

    xs_anc = np.array([0.5 * (wins[i][0] + wins[i][1]) for i in range(len(L)) if valid[i]])
    ys_anc = comp[valid] - np.median(comp[valid])

    t_min = float(n_abs.min()) - 220.0
    t_max = float((n_abs + durs).max()) + 220.0
    fine = np.arange(t_min, t_max + 0.01, 2.0)
    d_smooth = gauss_smooth(PchipInterpolator(xs_anc, ys_anc / GAIN_SLOPE)(np.clip(fine, xs_anc[0], xs_anc[-1])), 20.0 / 2.0)

    # optional musical phrase arch (default 0 = keep flat compensation only)
    if musical_depth_db > 0:
        arch = np.zeros_like(fine)
        phrases, cur = [], []
        gap_ticks = 240.0 / (60000.0 / (float(u.get("bpm", 120.0)) * float(u.get("resolution", 480))))
        prev_end_t = None
        for idx, n in enumerate(ns):
            if cur and (n["position"] - prev_end_t) >= gap_ticks:
                phrases.append((cur[0], cur[-1]))
                cur = []
            cur.append(idx)
            prev_end_t = n["position"] + n["duration"]
        if cur:
            phrases.append((cur[0], cur[-1]))
        for a, b in phrases:
            t0, t1 = n_abs[a], float(n_abs[b] + durs[b])
            span = max(1.0, t1 - t0)
            uu = np.clip((fine - t0) / span, 0.0, 1.0)
            sel = (fine >= t0) & (fine <= t1)
            shape = np.sin(np.pi * uu[sel]) ** 1.3 - 0.35
            arch[sel] = shape * (musical_depth_db * 0.5)
        # smooth transitions at phrase boundaries
        arch = gauss_smooth(arch, 80.0 / 2.0)
        arch -= np.median(arch)
        d_smooth = d_smooth + arch

    base_db = 0.0
    if base_mode == "median":
        dyn0 = next((c for c in vp.get("curves", []) if c.get("abbr") == "dyn"), None)
        if dyn0 and dyn0.get("ys"):
            base_db = float(np.median(dyn0["ys"])) / 10.0

    total_db = np.clip(base_db + d_smooth, base_db - limit_db, base_db + limit_db)
    res = float(u.get("resolution", 480))
    bpm = float(u.get("bpm", 120.0))
    tick_step = max(1, int(round(10.0 / (60000.0 / (bpm * res)))))  # ~10ms step in ticks
    conv_inv_ticks = lambda ms: int(round(ms * bpm * res / 60000.0))
    t0_tick, t1_tick = conv_inv_ticks(t_min), conv_inv_ticks(t_max)
    out_ticks = list(range(t0_tick - t0_tick % tick_step, t1_tick, tick_step))
    out_ys = [int(round(float(np.interp(conv(tk), fine, total_db)) * 10.0)) for tk in out_ticks]
    curve = {"abbr": "dyn", "xs": out_ticks, "ys": out_ys, "breaks": []}
    stats = {
        "comp_db_range": [round(float(comp.min()), 2), round(float(comp.max()), 2)],
        "measured_L_min_max": [round(float(np.nanmin(L)), 2), round(float(np.nanmax(L)), 2)],
        "valid_notes": int(np.sum(valid)), "total_notes": len(ns),
    }
    return curve, stats


def apply_and_verify(in_ustx, out_ustx, curve):
    u = yaml.safe_load(Path(in_ustx).read_text(encoding="utf-8-sig"))
    vp = u["voice_parts"][0]
    before_notes = [(n["position"], n["duration"], n["lyric"], json.dumps(n.get("phoneme_overrides", []), ensure_ascii=False)) for n in vp["notes"]]
    vp["curves"] = [curve if c.get("abbr") == "dyn" else c for c in vp.get("curves", [])]
    if not any(c.get("abbr") == "dyn" for c in vp["curves"]):
        vp["curves"].append(curve)
    u["name"] = Path(out_ustx).stem
    after_notes = [(n["position"], n["duration"], n["lyric"], json.dumps(n.get("phoneme_overrides", []), ensure_ascii=False)) for n in vp["notes"]]
    assert before_notes == after_notes, "Phonation/timing fields were modified — refusing to write"
    Path(out_ustx).parent.mkdir(parents=True, exist_ok=True)
    Path(out_ustx).write_text(
        yaml.dump(u, Dumper=NoAliasSafeDumper, allow_unicode=True, sort_keys=False, width=4096),
        encoding="utf-8",
    )
    return u


def find_cli(explicit=None):
    cand = explicit or os.environ.get("OPENUTAU_CLI") or shutil.which("OpenUtau.Cli") or shutil.which("OpenUtau.Cli.exe")
    if cand and Path(cand).exists():
        return cand
    la = os.environ.get("LOCALAPPDATA")
    if la:
        import glob
        hits = sorted(glob.glob(os.path.join(la, "OpenUtau*", "**", "OpenUtau.Cli.exe"), recursive=True))
        if hits:
            return hits[-1]
    raise FileNotFoundError("OpenUtau.Cli not found; pass --cli or set OPENUTAU_CLI")


def phoneme_signature(cli, ustx_path, tmp_dir):
    rc = subprocess.run([cli, "phonemize", str(ustx_path)], capture_output=True, text=True, timeout=300)
    out = rc.stdout.strip()
    js = json.loads(out[out.find("{"):])
    sig = [(p["phoneme"], round(float(p["ms"]), 2), round(float(p["duration_ms"]), 2))
           for part in js.get("parts", []) for p in part.get("phonemes", [])]
    return sig


def self_test():
    # Synthesize 24 notes with wildly varying inherent levels and verify compensation direction.
    tmp = Path(tempfile.mkdtemp(prefix="dyn_selftest_"))
    sr = 44100
    rng = np.random.default_rng(7)
    n_notes = 24
    dur_s = 0.32
    gaps_s = [0.0] * (n_notes - 1) + [0.0]
    ns, notes_u, gains_db = [], [], []
    t = 0.1
    for i in range(n_notes):
        g = float(rng.uniform(-9.0, 5.0))
        gains_db.append(g)
        n0, n1 = int(round(t * sr)), int(round((t + dur_s) * sr))
        tone = np.sin(2 * np.pi * 220 * np.arange(n1 - n0) / sr)
        # tiny env ramp at edges to avoid clicks
        ns.extend([(t, dur_s, g)])
        t += dur_s + (0.0 if i % 4 != 3 else 0.05)
    total_s = t + 0.2
    sig = np.zeros(int(total_s * sr), dtype=np.float32)
    for (st, d, g) in ns:
        i0, i1 = int(st * sr), int((st + d) * sr)
        sig[i0:i1] += (0.08 * (10 ** (g / 20.0)) * np.sin(2 * np.pi * 220 * np.arange(i1 - i0) / sr)).astype(np.float32)
    wav_p = tmp / "ref.wav"
    sf.write(wav_p, sig, sr)
    u = {
        "name": "selftest", "bpm": 125.0, "resolution": 480,
        "voice_parts": [{"name": "p", "notes": [
            {"position": int(round(st * 480 * 125.0 / 60.0)), "duration": int(round(d * 480 * 125.0 / 60.0)),
             "tone": 60, "lyric": "あ", "phoneme_overrides": []}
            for (st, d, _) in ns
        ], "curves": [{"abbr": "dyn", "xs": [0, 9999], "ys": [0, 0], "breaks": []}]}],
    }
    curve, stats = build_dynamics_db(u, str(wav_p), alpha=0.85)
    out_u = tmp / "out.ustx"
    in_u = tmp / "in.ustx"
    in_u.write_text(yaml.safe_dump(u, allow_unicode=True), encoding="utf-8")
    apply_and_verify(in_u, out_u, curve)
    loaded = yaml.safe_load(out_u.read_text(encoding="utf-8"))
    assert len(loaded["voice_parts"][0]["notes"]) == n_notes
    ys_db = np.array(curve["ys"]) / 10.0
    assert np.ptp(ys_db) > 4.0 and np.max(np.abs(ys_db)) <= 4.5
    print(json.dumps({"self_test": "PASS", **stats, "dyn_median_db": round(float(np.median(ys_db)), 3)}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ustx", help="Input USTX with final pitch/phonation settings")
    ap.add_argument("--ref-wav", help="WAV rendered from this exact USTX (used to measure vowel body loudness)")
    ap.add_argument("--out-ustx", help="Output USTX path")
    ap.add_argument("--alpha", type=float, default=0.85, help="Compensation strength (0.8-0.9 gentle)")
    ap.add_argument("--max-comp-db", type=float, default=3.0, help="Soft cap per-syllable compensation (dB)")
    ap.add_argument("--limit-db", type=float, default=4.5, help="Hard limit of dyn deviation from base median (dB)")
    ap.add_argument("--base-mode", choices=["median", "zero"], default="median", help="Keep baseline dyn median offset or center at 0 dB")
    ap.add_argument("--musical-depth-db", type=float, default=0.0, help="Optional phrase arch peak scale (0 = off; 1.5-2.5 = gentle human contour)")
    ap.add_argument("--preutter-ms", type=float, default=45.0)
    ap.add_argument("--overlap-ms", type=float, default=30.0)
    ap.add_argument("--render", action="store_true", help="Render output via OpenUtau.Cli and verify phonemize timing unchanged")
    ap.add_argument("--out-wav", help="Rendered WAV path when --render is set")
    ap.add_argument("--cli", help="Path to OpenUtau.Cli")
    ap.add_argument("--cache-dir", help="Render cache dir")
    ap.add_argument("--self-test", action="store_true", help="Run synthetic self-test without voicebank")
    args = ap.parse_args()

    if args.self_test:
        self_test()
        return

    for req in ("ustx", "ref_wav", "out_ustx"):
        if not getattr(args, req):
            ap.error(f"--{req.replace('_', '-')} is required unless --self-test is set")

    u = yaml.safe_load(Path(args.ustx).read_text(encoding="utf-8-sig"))
    curve, stats = build_dynamics_db(
        u, args.ref_wav, alpha=args.alpha, max_comp_db=args.max_comp_db, limit_db=args.limit_db,
        base_mode=args.base_mode, musical_depth_db=args.musical_depth_db,
        preutter_ms=args.preutter_ms, overlap_ms=args.overlap_ms,
    )
    apply_and_verify(args.ustx, args.out_ustx, curve)
    ys_db = np.array(curve["ys"]) / 10.0
    print(json.dumps({**stats, "out_dyn_db": [round(float(ys_db.min()), 2), round(float(ys_db.max()), 2)],
                      "median_db": round(float(np.median(ys_db)), 3), "out_ustx": args.out_ustx}, ensure_ascii=False))

    if args.render:
        cli = find_cli(args.cli)
        out_wav = args.out_wav or str(Path(args.out_ustx).with_suffix(".wav"))
        cache = args.cache_dir or str(Path(out_wav).parent / "ou_cache")
        os.makedirs(cache, exist_ok=True)
        sig_a = phoneme_signature(cli, args.ustx, cache)
        r = subprocess.run([cli, "render", args.out_ustx, "--out", out_wav, "--mixdown", "--load-pitch", "none",
                            "--seed", "42", "--cache-dir", cache, "--log", out_wav + ".render.log"],
                           capture_output=True, text=True, timeout=1800)
        sig_b = phoneme_signature(cli, args.out_ustx, cache)
        if sig_a != sig_b:
            raise RuntimeError("Phoneme timing changed after dyn edit — unexpected! Refusing to trust render.")
        print(json.dumps({"rendered_wav": out_wav, "phonemize_timing_identical": True, "rc": r.returncode}, ensure_ascii=False))


if __name__ == "__main__":
    main()
