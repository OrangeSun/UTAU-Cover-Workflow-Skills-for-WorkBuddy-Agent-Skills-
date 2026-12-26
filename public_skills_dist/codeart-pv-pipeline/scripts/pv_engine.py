#!/usr/bin/env python3
"""Procedural lyric-PV frame engine from a single user-provided illustration + pure numpy/scipy.

No stock images/videos/fonts needed: camera Ken-Burns (Catmull-Rom), music-reactive light breathing,
soft bokeh motes, optional rain streaks, vignette, film grain and fade in/out.

Requires: numpy, scipy, soundfile, ffmpeg (for loading arbitrary PNG/JPG and writing preview JPGs).
"""
import argparse
import json
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import gaussian_filter
from scipy.signal import butter, sosfilt


def catmull_rom(keys, t):
    ts = np.array([k[0] for k in keys], dtype=float)
    vals = np.array([k[1:] for k in keys], dtype=float)
    if t <= ts[0]:
        return vals[0]
    if t >= ts[-1]:
        return vals[-1]
    i = max(0, min(int(np.searchsorted(ts, t) - 1), len(ts) - 2))
    dt = max(1e-6, ts[i + 1] - ts[i])
    u = (t - ts[i]) / dt
    p0, p1, p2 = vals[max(0, i - 1)], vals[i], vals[i + 1]
    p3 = vals[min(len(vals) - 1, i + 2)]
    m1 = (p2 - p0) / max(1e-6, ts[i + 1] - ts[max(0, i - 1)]) * dt if i > 0 else (p2 - p1)
    m2 = (p3 - p1) / max(1e-6, ts[min(len(ts) - 1, i + 2)] - ts[i]) * dt if i + 2 < len(ts) else (p2 - p1)
    return ((2 * u**3 - 3 * u**2 + 1) * p1 + (u**3 - 2 * u**2 + u) * m1
            + (-2 * u**3 + 3 * u**2) * p2 + (u**3 - u**2) * m2)


def load_rgb_ffmpeg(ffmpeg, path):
    probe = subprocess.run([
        ffmpeg.replace("ffmpeg.exe", "ffprobe.exe") if ffmpeg.endswith("ffmpeg.exe") else "ffprobe",
        "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", path,
    ], check=True, capture_output=True, text=True)
    st = json.loads(probe.stdout)["streams"][0]
    w, h = int(st["width"]), int(st["height"])
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True).stdout
    assert len(raw) == w * h * 3, f"Decoded byte count mismatch for {path}"
    return np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).astype(np.float32), w, h


def write_jpg(ffmpeg, frame, path, ass_path=None, pts_offset=0.0, fontsdir=None):
    vf = None
    if ass_path:
        a = ass_path.replace("\\", "/").replace(":", "\\:")
        sub = f"ass='{a}'" + (f":fontsdir='{fontsdir.replace(chr(92), '/').replace(':', chr(92)+':')}'" if fontsdir else "")
        vf = f"setpts=PTS+{pts_offset:.3f}/TB,{sub}"
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{frame.shape[1]}x{frame.shape[0]}", "-i", "-"]
    if vf:
        cmd += ["-vf", vf]
    cmd += ["-frames:v", "1", "-q:v", "2", str(path)]
    subprocess.run(cmd, input=frame.tobytes(), check=True)


class PVRenderer:
    def __init__(self, cfg):
        self.cfg = cfg
        self.W = int(cfg.get("width", 1920))
        self.H = int(cfg.get("height", 1080))
        self.FPS = int(cfg.get("fps", 30))
        self.ffmpeg = cfg.get("ffmpeg") or shutil.which("ffmpeg") or "ffmpeg"

        audio_path = cfg.get("audio")
        ay, asr = (sf.read(audio_path, dtype="float32") if audio_path else (None, 44100))
        if cfg.get("duration"):
            self.dur = float(cfg["duration"])
        elif ay is not None:
            self.dur = len(ay) / asr
        else:
            self.dur = float(cfg.get("fallback_duration", 10.0))

        if cfg.get("image"):
            img, SW, SH = load_rgb_ffmpeg(self.ffmpeg, cfg["image"])
        else:
            SH, SW = 1080, 1920
            yy, xx = np.mgrid[0:SH, 0:SW]
            img = np.stack([xx / SW * 200, yy / SH * 120 + 40, (1 - yy / SH) * 180], axis=-1).astype(np.float32)

        self.BH, self.BW = img.shape[:2]
        x = np.clip(img / 255.0, 0.0, 1.0)
        x = x + 0.10 * x * (1.0 - x) * (x - 0.45)  # gentle S-curve
        self.base = np.clip(x * 255.0, 0.0, 255.0).astype(np.float32)

        # Generic color-driven glow masks (no hardcoded screen coordinates)
        if cfg.get("glow", True):
            r, b = img[..., 0], img[..., 2]
            warm = np.clip((r - b - 25.0) / 70.0, 0, 1) * np.clip((r - 130.0) / 80.0, 0, 1)
            cool = np.clip((b - r - 25.0) / 60.0, 0, 1)
            wb, cb = gaussian_filter(warm, 16.0), gaussian_filter(cool, 16.0)
            self.warm_mask = (wb / (wb.max() + 1e-6)).astype(np.float32)
            self.cool_mask = (cb / (cb.max() + 1e-6)).astype(np.float32)
        else:
            self.warm_mask = np.zeros((self.BH, self.BW), dtype=np.float32)
            self.cool_mask = np.zeros((self.BH, self.BW), dtype=np.float32)
        self.warm_rgb = np.array([1.0, 0.74, 0.36], dtype=np.float32)
        self.cool_rgb = np.array([0.30, 0.62, 1.0], dtype=np.float32)

        ys, xs = np.mgrid[0:self.H, 0:self.W].astype(np.float32)
        nx, ny = (xs / self.W - 0.5) * 2.0, (ys / self.H - 0.5) * 2.0
        vig = np.clip(1.0 - float(cfg.get("vignette", 0.18)) * (nx * nx * 0.7 + ny * ny * 0.85), 0.65, 1.0)[..., None]
        bot_t = np.clip((ys - self.H * 0.80) / (self.H * 0.20), 0.0, 1.0)[..., None]
        self.post_mul = (vig * (1.0 - float(cfg.get("bottom_dim", 0.14)) * bot_t * bot_t)).astype(np.float32)

        rng = np.random.default_rng(777)
        g_amp = float(cfg.get("grain", 1.2))
        self.grains = [(rng.standard_normal((self.H, self.W, 1)) * g_amp).astype(np.float32) for _ in range(4)] if g_amp > 0 else None

        self.stamps = {}
        for rr in (14, 26, 44, 68):
            dy, dx = np.mgrid[-rr:rr + 1, -rr:rr + 1].astype(np.float32)
            d = np.sqrt(dx * dx + dy * dy) / rr
            self.stamps[rr] = ((np.clip(1.0 - d ** 4, 0.0, 1.0) ** 1.4) * (0.75 + 0.25 * d)).astype(np.float32)

        prng = np.random.default_rng(4242)
        self.parts = [(float(prng.uniform(0, self.W)), float(prng.uniform(0, self.H)),
                       float(prng.uniform(-14, 14)), float(prng.uniform(-22, -5)),
                       int(prng.choice([14, 26, 44, 68], p=[0.35, 0.35, 0.2, 0.1])),
                       float(prng.uniform(0.025, 0.085)), float(prng.random()), float(prng.uniform(0, 6.28)))
                      for _ in range(int(cfg.get("particles", 40)))]
        rl = 70
        ry, rx = np.mgrid[0:rl, 0:10].astype(np.float32)
        self.rain_stamp = (np.exp(-((rx - (5.0 + (ry - rl / 2) * 0.26)) ** 2) / 1.3) * np.sin(np.pi * ry / rl) ** 0.7 * 0.052).astype(np.float32)
        self.rain_tint = np.array([205, 222, 245], dtype=np.float32)
        self.rains = [(float(prng.uniform(0, self.W + 120)), float(prng.uniform(0, self.H)), float(prng.uniform(520, 860)))
                      for _ in range(int(cfg.get("rain", 0)))]

        if ay is not None:
            if ay.ndim > 1:
                ay = ay.mean(axis=1)
            sb = sosfilt(butter(2, 180.0, fs=asr, output="sos"), ay)
            sm = sosfilt(butter(2, [250.0, 2200.0], btype="bandpass", fs=asr, output="sos"), ay)
            hop = max(1, int(asr / self.FPS))
            idx_all = np.arange(0, len(ay), hop)

            def frame_env(sig):
                cs = np.concatenate([[0.0], np.cumsum(sig.astype(np.float64) ** 2)])
                hi_i = np.minimum(len(ay), idx_all + hop)
                e = (cs[hi_i] - cs[idx_all]) / np.maximum(1, hi_i - idx_all) + 1e-12
                edb = np.nan_to_num(gaussian_filter(10 * np.log10(e), 1.8), nan=0.0)
                lo, hi = np.percentile(edb, 15), np.percentile(edb, 95)
                return np.clip((edb - lo) / max(1e-6, hi - lo), 0, 1)

            self.bass_env, self.mid_env = frame_env(sb), frame_env(sm)
        else:
            self.bass_env = np.zeros(int(self.dur * self.FPS) + 2, dtype=float)
            self.mid_env = self.bass_env.copy()

        self.keys = cfg.get("keys") or [
            [0.0, 1.045, 0.50, 0.50],
            [self.dur * 0.45, 1.11, 0.48, 0.495],
            [self.dur * 0.8, 1.09, 0.52, 0.50],
            [self.dur, 1.03, 0.50, 0.495],
        ]

    @staticmethod
    def sample(arr, ix0, wx, iy0, wy):
        BH, BW = arr.shape[:2]
        flat = arr.reshape(-1, arr.shape[-1]) if arr.ndim == 3 else arr.reshape(-1)
        idx00 = iy0[:, None] * BW + ix0[None, :]
        a00 = np.take(flat, idx00, axis=0)
        a01 = np.take(flat, idx00 + 1, axis=0)
        a10 = np.take(flat, idx00 + BW, axis=0)
        a11 = np.take(flat, idx00 + BW + 1, axis=0)
        if arr.ndim == 3:
            wx2, wy2 = wx[None, :, None], wy[:, None, None]
        else:
            wx2, wy2 = wx[None, :], wy[:, None]
        top = a00 + (a01 - a00) * wx2
        bot = a10 + (a11 - a10) * wx2
        return top + (bot - top) * wy2

    def render_frame(self, idx):
        t = idx / self.FPS
        z, cx, cy = catmull_rom(self.keys, t)
        cw = self.BW / z
        ch = cw * (self.H / self.W)
        x0 = min(max(0.0, cx * self.BW - cw / 2), self.BW - cw)
        y0 = min(max(0.0, cy * self.BH - ch / 2), self.BH - ch)
        sx = x0 + (np.arange(self.W, dtype=np.float32) + 0.5) * (cw / self.W) - 0.5
        sy = y0 + (np.arange(self.H, dtype=np.float32) + 0.5) * (ch / self.H) - 0.5
        ix0 = np.clip(np.floor(sx).astype(np.intp), 0, self.BW - 2)
        iy0 = np.clip(np.floor(sy).astype(np.intp), 0, self.BH - 2)
        wx = (sx - ix0).astype(np.float32).clip(0.0, 1.0)
        wy = (sy - iy0).astype(np.float32).clip(0.0, 1.0)

        frame = self.sample(self.base, ix0, wx, iy0, wy)
        fi = min(idx, len(self.bass_env) - 1)
        bass_e, mid_e = float(self.bass_env[fi]), float(self.mid_env[fi])
        if self.cfg.get("glow", True):
            wm = self.sample(self.warm_mask, ix0, wx, iy0, wy)[..., None]
            cm = self.sample(self.cool_mask, ix0, wx, iy0, wy)[..., None]
            frame += wm * self.warm_rgb[None, None, :] * (14.0 + 26.0 * bass_e)
            frame += cm * self.cool_rgb[None, None, :] * (8.0 + 16.0 * mid_e)

        W, H = self.W, self.H
        for (x0p, y0p, vx, vy, r, amp, w01, ph) in self.parts:
            px = (x0p + vx * t + 18.0 * math.sin(t * 0.23 + ph)) % W
            py = (y0p + vy * t) % H
            edge = min(px / 120.0, (W - px) / 120.0, py / 120.0, (H - py) / 120.0, 1.0)
            if edge <= 0.05:
                continue
            tw = amp * (0.65 + 0.35 * math.sin(t * 1.1 + ph)) * (1.0 + 0.5 * mid_e) * min(1.0, edge)
            ix, iy = int(px) - r, int(py) - r
            xc, yc = max(0, ix), max(0, iy)
            ix2, iy2 = min(W, ix + 2 * r + 1), min(H, iy + 2 * r + 1)
            if ix2 <= xc or iy2 <= yc:
                continue
            col = np.array([1.0, 0.78, 0.45]) * w01 + np.array([0.45, 0.72, 1.0]) * (1.0 - w01)
            frame[yc:iy2, xc:ix2] += self.stamps[r][yc - iy:iy2 - iy, xc - ix:ix2 - ix][..., None] * (col * (tw * 255.0))[None, None, :]

        for (rx0, ry0, spd) in self.rains:
            px = (rx0 - 0.26 * spd * t) % (W + 120) - 60
            py = (ry0 + spd * t) % (H + 100) - 50
            ix, iy = int(px) - 5, int(py) - 35
            xc, yc = max(0, ix), max(0, iy)
            ix2, iy2 = min(W, ix + 10), min(H, iy + 70)
            if ix2 <= xc or iy2 <= yc:
                continue
            a = self.rain_stamp[yc - iy:iy2 - iy, xc - ix:ix2 - ix][..., None]
            frame[yc:iy2, xc:ix2] = frame[yc:iy2, xc:ix2] * (1.0 - a * 0.5) + self.rain_tint[None, None, :] * a * 2.2

        frame *= self.post_mul
        if self.grains is not None:
            frame += self.grains[idx % 4]
        fade = min(1.0, t / 1.0) * min(1.0, max(0.0, (self.dur - t) / 2.4))
        if fade < 0.9999:
            frame *= fade
        return np.clip(frame, 0, 255, out=frame).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", help="JSON config with image/audio/duration/fps/width/height/keys/effects")
    ap.add_argument("--preview-times", default="", help="Comma-separated seconds to render preview JPGs")
    ap.add_argument("--ass", help="Optional ASS subtitle path to burn into previews")
    ap.add_argument("--fontsdir", default="C:/Windows/Fonts" if Path("C:/Windows/Fonts").exists() else "")
    ap.add_argument("--out-prefix", default="pv_preview")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        r = PVRenderer({"duration": 3.0, "width": 640, "height": 360, "image": None, "audio": None})
        f = r.render_frame(30)
        assert f.shape == (360, 640, 3) and np.isfinite(f).all()
        print(json.dumps({"self_test": "PASS", "shape": list(f.shape)}))
        return

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8")) if args.config else {}
    r = PVRenderer(cfg)
    times = [float(x) for x in args.preview_times.split(",") if x.strip()] or [0.15 * r.dur]
    for t in times:
        out = f"{args.out_prefix}_{int(t)}.jpg"
        write_jpg(r.ffmpeg, r.render_frame(int(round(t * r.FPS))), out,
                  ass_path=args.ass, pts_offset=t, fontsdir=args.fontsdir or None)
        print("Preview saved:", out)


if __name__ == "__main__":
    main()
