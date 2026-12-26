#!/usr/bin/env python3
"""Config/CLI-driven stereo vocal + accompaniment mix & master in pure numpy/scipy + ffmpeg (measurement only).

Highlights:
- Sample-identical timeline cuts on all stems; NEVER truncates accompaniment tail at vocal end.
- RBJ EQ, soft-knee feed-forward compressor, lookahead limiter, FFT-convolution hall reverb,
  vocal-driven sidechain ducking on accompaniment.
- Linear loudness normalization to target LUFS (uses ffmpeg loudnorm ONLY to measure, never in dynamic mode),
  followed by 4x oversampled true-peak limiting and high-quality resampling.
- Exports a `*_cuts_map.json` mapping old (pre-cut) timestamps to new timeline for subtitle/PV sync.

Requires: numpy, scipy, soundfile, ffmpeg (in PATH or --ffmpeg).
"""
import argparse
import json
import math
import shutil
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import maximum_filter1d
from scipy.signal import lfilter, fftconvolve, resample_poly


# ---------------- RBJ EQ ----------------
def rbj_highpass(f0, Q, fs):
    w0 = 2 * math.pi * f0 / fs
    cw, sw = math.cos(w0), math.sin(w0)
    al = sw / (2 * Q)
    b0, b1, b2 = (1 + cw) / 2, -(1 + cw), (1 + cw) / 2
    a0, a1, a2 = 1 + al, -2 * cw, 1 - al
    return np.array([b0 / a0, b1 / a0, b2 / a0]), np.array([1.0, a1 / a0, a2 / a0])


def rbj_lowpass(f0, Q, fs):
    w0 = 2 * math.pi * f0 / fs
    cw, sw = math.cos(w0), math.sin(w0)
    al = sw / (2 * Q)
    b0, b1, b2 = (1 - cw) / 2, 1 - cw, (1 - cw) / 2
    a0, a1, a2 = 1 + al, -2 * cw, 1 - al
    return np.array([b0 / a0, b1 / a0, b2 / a0]), np.array([1.0, a1 / a0, a2 / a0])


def rbj_peaking(f0, gain_db, Q, fs):
    A = 10 ** (gain_db / 40.0)
    w0 = 2 * math.pi * f0 / fs
    cw, sw = math.cos(w0), math.sin(w0)
    al = sw / (2 * Q)
    b0, b1, b2 = 1 + al * A, -2 * cw, 1 - al * A
    a0, a1, a2 = 1 + al / A, -2 * cw, 1 - al / A
    return np.array([b0 / a0, b1 / a0, b2 / a0]), np.array([1.0, a1 / a0, a2 / a0])


def rbj_lowshelf(f0, gain_db, Q, fs):
    A = 10 ** (gain_db / 40.0)
    w0 = 2 * math.pi * f0 / fs
    cw, sw = math.cos(w0), math.sin(w0)
    al = sw / (2 * Q)
    sq = 2 * math.sqrt(A) * al
    b0 = A * ((A + 1) - (A - 1) * cw + sq)
    b1 = 2 * A * ((A - 1) - (A + 1) * cw)
    b2 = A * ((A + 1) - (A - 1) * cw - sq)
    a0 = (A + 1) + (A - 1) * cw + sq
    a1 = -2 * ((A - 1) + (A + 1) * cw)
    a2 = (A + 1) + (A - 1) * cw - sq
    return np.array([b0 / a0, b1 / a0, b2 / a0]), np.array([1.0, a1 / a0, a2 / a0])


# ---------------- Dynamics helpers ----------------
def block_power(sig_mono, hop):
    n = len(sig_mono) // hop
    return np.mean(sig_mono[:n * hop].reshape(n, hop) ** 2, axis=1)


def interp_to_samples(g_ctrl, n_samples, hop):
    idx_ctrl = (np.arange(len(g_ctrl)) + 0.5) * hop
    return np.interp(np.arange(n_samples), idx_ctrl, g_ctrl, left=g_ctrl[0], right=g_ctrl[-1])


def one_pole_env(x, fs_c, attack_ms, release_ms):
    aa = math.exp(-1.0 / max(1e-9, fs_c * attack_ms / 1000.0))
    ar = math.exp(-1.0 / max(1e-9, fs_c * release_ms / 1000.0))
    out = np.empty_like(x)
    y = float(x[0])
    for i, v in enumerate(x):
        c = aa if v > y else ar
        y = c * y + (1.0 - c) * float(v)
        out[i] = y
    return out


def compressor(sig, fs, thresh_db, ratio, knee_db, attack_ms, release_ms, makeup_db=0.0, hop=44):
    mono = sig.mean(axis=1) if sig.ndim == 2 else sig
    lvl = 10.0 * np.log10(block_power(mono, hop) + 1e-15)
    fs_c = fs / hop
    gr = np.zeros_like(lvl)
    lo, hi = thresh_db - knee_db / 2.0, thresh_db + knee_db / 2.0
    m_above = lvl > hi
    m_knee = (lvl >= lo) & (~m_above)
    gr[m_above] = (thresh_db + (lvl[m_above] - thresh_db) / ratio) - lvl[m_above]
    x = lvl[m_knee] - lo
    gr[m_knee] = -(1.0 - 1.0 / ratio) * (x * x) / (2.0 * knee_db)
    gr_s = one_pole_env(gr, fs_c, attack_ms, release_ms)
    gain = interp_to_samples(10 ** ((gr_s + makeup_db) / 20.0), len(sig), hop)
    out = sig * (gain[:, None] if sig.ndim == 2 else gain)
    return out, gr_s


def lookahead_limiter(sig, fs, ceiling_db, lookahead_ms=3.0, release_ms=60.0, hop=44):
    ceiling = 10 ** (ceiling_db / 20.0)
    n_b = len(sig) // hop
    peak_blk = np.max(np.abs(sig[:n_b * hop].reshape(n_b, hop, sig.shape[1])), axis=(1, 2))
    fs_c = fs / hop
    la = max(1, int(round(fs_c * lookahead_ms / 1000.0)))
    fut = maximum_filter1d(peak_blk, size=la, origin=-(la // 2), mode="nearest")
    need = np.minimum(1.0, ceiling / (fut + 1e-12))
    ar = math.exp(-1.0 / (fs_c * release_ms / 1000.0))
    g = np.empty_like(need)
    y = 1.0
    for i, v in enumerate(need):
        y = v if v < y else (ar * y + (1.0 - ar) * v)
        g[i] = y
    gain = interp_to_samples(g * 0.995, len(sig), hop)
    return sig * gain[:, None]


def build_stereo_ir(fs, rt60_low=1.55, rt60_high=0.85, predelay_ms=22.0, ir_len_s=1.8, seed=2026):
    n = int(ir_len_s * fs)
    t = np.arange(n) / fs
    pd = int(round(predelay_ms / 1000.0 * fs))
    fo_n = int(0.2 * fs)

    def ch(seed_off):
        r = np.random.default_rng(seed + seed_off)
        noise = r.standard_normal(n)
        low = lfilter(*rbj_lowpass(3500.0, 0.707, fs), noise) * np.exp(-6.91 * t / rt60_low)
        high = lfilter(*rbj_highpass(2500.0, 0.707, fs), noise) * np.exp(-6.91 * t / rt60_high)
        ir = 0.7 * low / (np.std(low) + 1e-12) + 0.3 * high / (np.std(high) + 1e-12)
        ir *= (1.0 - np.exp(-t / 0.020))
        ir[:pd] = 0.0
        for k, et in enumerate(r.uniform(0.025, 0.085, size=7)):
            idx = int(et * fs)
            if idx < n:
                ir[idx] += 0.28 * (0.75 ** k) * r.choice([-1.0, 1.0])
        ir[-fo_n:] *= np.linspace(1.0, 0.0, fo_n) ** 2
        return ir / math.sqrt(float(np.sum(ir * ir)))

    return ch(1), ch(2)


# ---------------- Timeline splice ----------------
def normalize_cuts(raw_cuts, sr, n_samples):
    T = n_samples / sr
    cuts = sorted([(float(a), float(b)) for a, b in raw_cuts if float(b) > float(a)], key=lambda c: c[0])
    for (a, b), (na, nb) in zip(cuts, cuts[1:]):
        if b > na:
            raise ValueError(f"Overlapping cut intervals: {(a, b)} and {(na, nb)}")
        if a < 0:
            raise ValueError(f"Negative cut start: {a}")
    if cuts and cuts[-1][1] > T + 0.05:
        raise ValueError(f"Cut end {cuts[-1][1]} exceeds audio duration {T:.3f}s")
    return [(max(0.0, a), min(T, b)) for a, b in cuts]


def apply_cuts(sig, sr, cuts, edge_fade_ms=8.0):
    T = len(sig) / sr
    kept, cur = [], 0.0
    for a, b in cuts:
        if a > cur:
            kept.append((cur, a))
        cur = b
    if cur < T:
        kept.append((cur, T))

    f = max(1, int(round(edge_fade_ms / 1000.0 * sr)))
    fi = 0.5 - 0.5 * np.cos(np.pi * np.linspace(0, 1, f))
    fo = fi[::-1]
    parts = []
    for idx, (s, e) in enumerate(kept):
        seg = sig[int(round(s * sr)):int(round(e * sr))].copy()
        if idx > 0 and f < len(seg):
            seg[:f] *= fi[:, None] if seg.ndim == 2 else fi
        if idx < len(kept) - 1 and f < len(seg):
            seg[-f:] *= fo[:, None] if seg.ndim == 2 else fo
        parts.append(seg)
    return np.concatenate(parts, axis=0), kept


def map_time(t_old, kept):
    """Map a pre-cut timestamp (seconds) onto the post-cut timeline (float seconds)."""
    acc, prev_b = 0.0, 0.0
    for (s, e) in kept:
        if t_old < s - 1e-9:
            return acc
        if t_old <= e + 1e-9:
            return acc + (t_old - s)
        acc += (e - s)
    return acc


# ---------------- Loudness / true peak ----------------
def measure_loudness(ffmpeg, wav_path):
    rv = subprocess_run([ffmpeg, "-hide_banner", "-i", str(wav_path), "-af", "loudnorm=print_format=json", "-f", "null", "-"])
    es = rv.stderr
    return json.loads(es[es.rfind("{"):es.rfind("}") + 1])


def subprocess_run(cmd):
    import subprocess
    return subprocess.run(cmd, capture_output=True, text=True, timeout=600)


def apply_tp_limit(x, fs_rate, ceiling_db=-1.05, hop=96):
    ceiling = 10 ** (ceiling_db / 20.0)
    n_b = len(x) // hop
    tp = np.max(np.stack([
        np.max(np.abs(resample_poly(x[:, c].astype(np.float64), 4, 1))[:n_b * hop * 4].reshape(n_b, hop * 4), axis=1)
        for c in range(x.shape[1])
    ], axis=0), axis=0)
    need = np.minimum(1.0, ceiling / (tp + 1e-12))
    fs_c = fs_rate / hop
    la = max(1, int(round(fs_c * 3.0 / 1000.0)))
    fut = maximum_filter1d(need, size=la, origin=-(la // 2), mode="nearest")
    ar = math.exp(-1.0 / (fs_c * 70.0 / 1000.0))
    g = np.empty_like(fut)
    y = 1.0
    for i, v in enumerate(fut):
        y = v if v < y else (ar * y + (1.0 - ar) * v)
        g[i] = y
    gain = interp_to_samples(g, len(x), hop)
    return x * gain[:, None]


def mix_and_master(vocal_path, accomp_path, out_wav, ffmpeg="ffmpeg", cuts=None,
                   target_lufs=-14.0, tp_ceiling=-1.0, vocal_ratio_db=4.2, duck_db=-2.8,
                   reverb_wet=0.20, out_sr=48000, bpm=None, mp3_path=None, cfg_override=None):
    cuts = cuts or []
    v_in, sr = sf.read(vocal_path, dtype="float64")
    p_in, psr = sf.read(accomp_path, dtype="float64")
    if psr != sr:
        raise ValueError(f"Sample rate mismatch: vocal {sr} vs accompaniment {psr}; resample first")
    if v_in.ndim == 1:
        v_in = np.stack([v_in, v_in], axis=1)
    if p_in.ndim == 1:
        p_in = np.stack([p_in, p_in], axis=1)

    cuts = normalize_cuts(cuts, sr, len(v_in))
    warnings = []
    if bpm:
        bar_s = 240.0 / bpm
        for a, b in cuts:
            for pt in (a, b):
                rem = abs(pt / bar_s - round(pt / bar_s)) * bar_s
                if rem > 0.03 and rem < bar_s - 0.03:
                    warnings.append(f"Cut boundary {pt:.3f}s is not on a bar line (bar={bar_s:.3f}s)")
    for a, b in cuts:
        if b - a >= 0.5:
            seg = v_in[int((a + 0.05) * sr):int((b - 0.05) * sr)]
            rms_db = 10 * math.log10(float(np.mean(seg ** 2)) + 1e-18)
            if rms_db > -45.0:
                warnings.append(f"Vocal RMS inside cut [{a},{b}] is {rms_db:.1f} dBFS — cut may remove sung syllables!")

    v_c, kept = apply_cuts(v_in, sr, cuts)
    p_c, _ = apply_cuts(p_in, sr, cuts)

    cfg = {
        "vocal_hpf": 80.0, "vocal_mud_db": -1.5, "vocal_presence_db": 1.0,
        "vocal_ratio": 4.0, "vocal_att_ms": 12.0, "vocal_rel_ms": 140.0,
        "piano_hpf": 38.0, "piano_lowshelf_db": -1.0, "piano_ratio": 2.0,
        "reverb_rt60_low": 1.55, "reverb_rt60_high": 0.85, "reverb_predelay_ms": 22.0,
    }
    if cfg_override:
        cfg.update(cfg_override)

    # Accompaniment chain
    p = lfilter(*rbj_highpass(cfg["piano_hpf"], 0.707, sr), p_c, axis=0)
    p = lfilter(*rbj_lowshelf(250.0, cfg["piano_lowshelf_db"], 0.707, sr), p, axis=0)
    p_lvl = 10 * np.log10(block_power(p.mean(axis=1), 44) + 1e-15)
    p_med = float(np.median(p_lvl[p_lvl > -45])) if np.any(p_lvl > -45) else -20.0
    p, _ = compressor(p, sr, p_med + 3.0, cfg["piano_ratio"], 6.0, 20.0, 200.0, makeup_db=1.0)

    # Vocal chain
    v = lfilter(*rbj_highpass(cfg["vocal_hpf"], 0.707, sr), v_c, axis=0)
    v = lfilter(*rbj_peaking(280.0, cfg["vocal_mud_db"], 1.2, sr), v, axis=0)
    v = lfilter(*rbj_peaking(3200.0, cfg["vocal_presence_db"], 0.9, sr), v, axis=0)
    v_lvl = 10 * np.log10(block_power(v.mean(axis=1), 44) + 1e-15)
    v_med = float(np.median(v_lvl[v_lvl > -38.0])) if np.any(v_lvl > -38.0) else -20.0
    v, _ = compressor(v, sr, v_med - 3.0, cfg["vocal_ratio"], 6.0, cfg["vocal_att_ms"], cfg["vocal_rel_ms"])
    v2_lvl = 10 * np.log10(block_power(v.mean(axis=1), 44) + 1e-15)
    v *= 10 ** ((v_med - float(np.median(v2_lvl[v2_lvl > -40.0])) if np.any(v2_lvl > -40.0) else 0.0) / 20.0)
    v = lookahead_limiter(v, sr, ceiling_db=-4.0)

    send = lfilter(*rbj_highpass(200.0, 0.707, sr), v.mean(axis=1))
    send = lfilter(*rbj_lowpass(6500.0, 0.707, sr), send)
    irL, irR = build_stereo_ir(sr, cfg["reverb_rt60_low"], cfg["reverb_rt60_high"], cfg["reverb_predelay_ms"])
    wet = np.stack([fftconvolve(send, irL)[:len(v)], fftconvolve(send, irR)[:len(v)]], axis=1)
    wet *= reverb_wet * math.sqrt(float(np.mean(v ** 2))) / (math.sqrt(float(np.mean(wet ** 2))) + 1e-12)
    v_st = v + wet

    # Never truncate longer track: zero-pad shorter one to max length
    Lp = max(len(v_st), len(p))
    if len(v_st) < Lp:
        v_st = np.pad(v_st, ((0, Lp - len(v_st)), (0, 0)))
    if len(p) < Lp:
        p = np.pad(p, ((0, Lp - len(p)), (0, 0)))

    # Determine natural tail end from BOTH stems (keeps accompaniment outro decay)
    win = int(0.1 * sr)
    n_w = Lp // win
    pwr = np.maximum(np.mean(v_st[:n_w * win].reshape(n_w, win, 2) ** 2, axis=(1, 2)),
                     np.mean(p[:n_w * win].reshape(n_w, win, 2) ** 2, axis=(1, 2)))
    active = np.where(10 * np.log10(pwr + 1e-18) > -72.0)[0]
    last_active = float(active[-1] + 1) * win / sr if len(active) else Lp / sr
    fade_end = min(Lp / sr, last_active + 0.75)
    fade_start = max(0.0, last_active - 1.5)
    n_fs, n_fe = int(fade_start * sr), max(int(fade_end * sr), 1)
    v_st, p = v_st[:n_fe].copy(), p[:n_fe].copy()
    fade = np.cos(np.linspace(0, math.pi / 2, n_fe - n_fs)) ** 2
    v_st[n_fs:n_fe] *= fade[:, None]
    p[n_fs:n_fe] *= fade[:, None]

    # Sidechain ducking on accompaniment (control-rate interpolation done right)
    ve_db = 10 * np.log10(block_power(v_st.mean(axis=1), 44) + 1e-15)
    duck_t = duck_db * np.clip((ve_db + 38.0) / 18.0, 0.0, 1.0)
    fs_c, hop = sr / 44.0, 44
    aa, ar = math.exp(-1.0 / (fs_c * 45.0 / 1000.0)), math.exp(-1.0 / (fs_c * 320.0 / 1000.0))
    d_sm = np.empty_like(duck_t)
    y = 0.0
    for i, val in enumerate(duck_t):
        c = aa if val < y else ar
        y = c * y + (1.0 - c) * float(val)
        d_sm[i] = y
    duck_gain = 10 ** (interp_to_samples(d_sm, n_fe, hop) / 20.0)

    act_s = interp_to_samples((duck_t < -1.0).astype(float), n_fe, hop) > 0.5
    if np.sum(act_s) > 100:
        vr = math.sqrt(float(np.mean(v_st[act_s] ** 2)))
        pr = math.sqrt(float(np.mean((p[act_s] * duck_gain[act_s, None]) ** 2)))
        v_st *= 10 ** ((vocal_ratio_db - 20 * math.log10(vr / (pr + 1e-12))) / 20.0)

    mix = p * duck_gain[:, None] + v_st
    m_lvl = 10 * np.log10(block_power(mix.mean(axis=1), 44) + 1e-15)
    if np.any(m_lvl > -40.0):
        m_th = float(np.percentile(m_lvl[m_lvl > -40.0], 82))
        mix, _ = compressor(mix, sr, m_th, 1.5, 4.0, 25.0, 220.0)
    mix = lookahead_limiter(mix, sr, ceiling_db=-2.0)

    # Linear normalization to target LUFS + 4x oversampled true-peak limiting
    import tempfile
    tmp_wav = Path(tempfile.gettempdir()) / f"mix_measure_{abs(hash(out_wav)) % 999999}.wav"
    mix_cur = mix
    for _ in range(3):
        sf.write(tmp_wav, mix_cur.astype(np.float32), sr, subtype="FLOAT")
        lufs = float(measure_loudness(ffmpeg, tmp_wav)["input_i"])
        mix_cur = mix_cur * (10 ** ((target_lufs - lufs) / 20.0))
        mix_cur = apply_tp_limit(mix_cur, sr, ceiling_db=tp_ceiling - 0.05)
    tmp_wav.unlink(missing_ok=True)

    # Exact integer resampling ratio via gcd
    g = math.gcd(int(out_sr), int(sr))
    master = resample_poly(mix_cur, int(out_sr) // g, int(sr) // g, axis=0).astype(np.float32)
    pk = float(np.max(np.abs(master)))
    lim = 10 ** (tp_ceiling / 20.0)
    if pk > lim:
        master *= lim / pk

    Path(out_wav).parent.mkdir(parents=True, exist_ok=True)
    sf.write(out_wav, master, int(out_sr), subtype="PCM_24")
    if mp3_path:
        subprocess_run([ffmpeg, "-y", "-hide_banner", "-i", out_wav, "-c:a", "libmp3lame", "-b:a", "320k", mp3_path])

    mj = measure_loudness(ffmpeg, out_wav)
    info = {
        "wav": str(out_wav), "duration_sec": round(len(master) / out_sr, 3),
        "lufs": float(mj["input_i"]), "true_peak_dbtp": float(mj["input_tp"]), "lra_lu": float(mj["input_lra"]),
        "cuts_original_sec": cuts, "kept_segments_original_sec": [[round(a, 3), round(b, 3)] for a, b in kept],
        "warnings": warnings,
    }
    report_path = str(Path(out_wav).with_name(Path(out_wav).stem + "_mix_report.json"))
    Path(report_path).write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    cuts_map_path = str(Path(out_wav).with_name(Path(out_wav).stem + "_cuts_map.json"))
    Path(cuts_map_path).write_text(json.dumps({
        "cuts": [[round(a, 4), round(b, 4)] for a, b in cuts],
        "kept": [[round(a, 4), round(b, 4)] for a, b in kept],
        "duration_sec": info["duration_sec"],
    }, indent=2), encoding="utf-8")
    return info


def parse_cuts(s):
    if not s or not s.strip():
        return []
    out = []
    for part in s.split(","):
        a, b = part.strip().replace("~", "-").split("-", 1)
        out.append((float(a), float(b)))
    return out


def self_test():
    import tempfile
    ff = shutil.which("ffmpeg")
    if not ff:
        raise SystemExit("self-test requires ffmpeg in PATH")
    d = Path(tempfile.mkdtemp(prefix="mix_selftest_"))
    sr = 44100
    t_v = np.arange(int(8 * sr)) / sr
    t_p = np.arange(int(12 * sr)) / sr
    # vocal sings only 1..7s (silent inside cut 2.5..3.0s); accompaniment plays and decays after vocal end
    v = np.zeros_like(t_v)
    act = (t_v >= 1.0) & (t_v <= 7.0)
    v[act] = 0.15 * np.sin(2 * np.pi * 330 * t_v[act])
    p = (0.1 * np.sin(2 * np.pi * 220 * t_p) + 0.08 * np.sin(2 * np.pi * 330 * t_p)) * np.exp(-t_p / 8.0)
    p[int(10.5 * sr):] *= np.linspace(1, 0, len(p) - int(10.5 * sr))
    vp, pp = d / "v.wav", d / "p.wav"
    sf.write(vp, v, sr, subtype="PCM_24")
    sf.write(pp, p, sr, subtype="PCM_24")
    out = d / "master.wav"
    info = mix_and_master(str(vp), str(pp), str(out), ffmpeg=ff, cuts=[(0.0, 1.0)], out_sr=48000, mp3_path=None)
    assert Path(out).exists() and info["duration_sec"] > 8.5, info
    assert abs(info["lufs"] - (-14.0)) < 1.5 and info["true_peak_dbtp"] <= -0.9, info
    print(json.dumps({"self_test": "PASS", "lufs": info["lufs"], "tp": info["true_peak_dbtp"], "dur": info["duration_sec"]}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", help="JSON config file with keyword arguments matching mix_and_master")
    ap.add_argument("--vocal")
    ap.add_argument("--accomp")
    ap.add_argument("--out-wav")
    ap.add_argument("--cuts", default="", help="Comma-separated cut intervals in original seconds, e.g. '0-4,72-80'")
    ap.add_argument("--bpm", type=float, default=None)
    ap.add_argument("--target-lufs", type=float, default=-14.0)
    ap.add_argument("--tp-ceiling", type=float, default=-1.0)
    ap.add_argument("--vocal-ratio-db", type=float, default=4.2)
    ap.add_argument("--reverb-wet", type=float, default=0.20)
    ap.add_argument("--out-sr", type=int, default=48000)
    ap.add_argument("--mp3", help="Optional output MP3 (320kbps) path")
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        self_test()
        return

    kw = json.loads(Path(args.config).read_text(encoding="utf-8")) if args.config else {}
    # Accept friendly aliases in JSON config: vocal/accomp/out_wav -> vocal_path/accomp_path/out_wav
    for src_k, dst_k in (("vocal", "vocal_path"), ("accomp", "accomp_path"), ("out_wav", "out_wav")):
        if src_k in kw and dst_k not in kw:
            kw[dst_k] = kw.pop(src_k)
    kw.setdefault("ffmpeg", args.ffmpeg)
    kw.setdefault("vocal_path", args.vocal)
    kw.setdefault("accomp_path", args.accomp)
    kw.setdefault("out_wav", args.out_wav)
    if not kw.get("vocal_path") or not kw.get("accomp_path") or not kw.get("out_wav"):
        ap.error("--vocal, --accomp and --out-wav (or --config with these keys) are required")
    if args.cuts:
        kw["cuts"] = parse_cuts(args.cuts)
    kw.setdefault("target_lufs", args.target_lufs)
    kw.setdefault("tp_ceiling", args.tp_ceiling)
    kw.setdefault("vocal_ratio_db", args.vocal_ratio_db)
    kw.setdefault("reverb_wet", args.reverb_wet)
    kw.setdefault("out_sr", args.out_sr)
    if args.bpm is not None:
        kw.setdefault("bpm", args.bpm)
    if args.mp3:
        kw.setdefault("mp3_path", args.mp3)

    info = mix_and_master(**kw)
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
