#!/usr/bin/env python3
"""Parallel segment renderer for procedural lyric PVs (Windows-safe multiprocessing).

Each worker renders a disjoint frame range, burns ASS subtitles at correct global PTS via
`setpts=PTS+off/TB,ass=...,setpts=PTS-off/TB`, encodes with uniform timebase/fps, then all
segments concatenate with `-c copy` and mux master audio. An optional web pass caps bitrate.

Usage:
  python render_parallel.py --config pv_render.json
  python render_parallel.py --self-test
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pv_engine

ENGINE_KEYS = {"image", "audio", "duration", "fps", "width", "height", "keys", "glow",
               "particles", "rain", "grain", "vignette", "bottom_dim", "fallback_duration", "ffmpeg"}
_G = None


def init_worker(engine_cfg):
    global _G
    _G = pv_engine.PVRenderer(engine_cfg)


def ass_filter_str(ass_path, fontsdir, off_sec):
    a = str(ass_path).replace("\\", "/").replace(":", "\\:")
    s = f"ass='{a}'"
    if fontsdir:
        fd = str(fontsdir).replace("\\", "/").replace(":", "\\:")
        s += f":fontsdir='{fd}'"
    return f"setpts=PTS+{off_sec:.6f}/TB,{s},setpts=PTS-{off_sec:.6f}/TB"


def run_segment(task):
    seg_idx, f0, f1, engine_cfg, out_seg, ass_path, fontsdir, x264_threads = task
    ffmpeg = engine_cfg.get("ffmpeg") or shutil.which("ffmpeg") or "ffmpeg"
    fps = int(engine_cfg.get("fps", 30))
    w, h = int(engine_cfg.get("width", 1920)), int(engine_cfg.get("height", 1080))
    off = f0 / fps
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-"]
    if ass_path:
        cmd += ["-vf", ass_filter_str(ass_path, fontsdir, off)]
    cmd += [
        "-map", "0:v:0", "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-profile:v", "high",
        "-pix_fmt", "yuv420p", "-threads", str(x264_threads),
        "-r", str(fps), "-video_track_timescale", "90000",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        out_seg,
    ]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for idx in range(f0, f1):
            p.stdin.write(_G.render_frame(idx).tobytes())
    finally:
        p.stdin.close()
    rc = p.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed on segment {seg_idx} rc={rc}")
    return seg_idx, f1 - f0, out_seg


def render_all(cfg):
    ffmpeg = cfg.get("ffmpeg") or shutil.which("ffmpeg") or "ffmpeg"
    out_mp4 = str(Path(cfg["out"]).resolve())
    Path(out_mp4).parent.mkdir(parents=True, exist_ok=True)
    audio = cfg.get("audio")
    engine_cfg = {k: v for k, v in cfg.items() if k in ENGINE_KEYS}
    engine_cfg.setdefault("ffmpeg", ffmpeg)
    fps = int(engine_cfg.get("fps", 30))

    if not cfg.get("duration") and audio:
        import soundfile as sf
        info = sf.info(audio)
        engine_cfg["duration"] = info.frames / info.samplerate
    dur = float(engine_cfg["duration"])
    n_frames = int(round(dur * fps))

    workers = int(cfg.get("workers") or min(12, max(2, (os.cpu_count() or 8) - 2)))
    seg_count = int(cfg.get("segments") or max(workers * 3, workers))
    seg_count = min(seg_count, max(1, n_frames // 2))
    workers = min(workers, seg_count)
    x264_threads = int(cfg.get("x264_threads", 1))
    ass_path = cfg.get("ass") or None
    fontsdir = cfg.get("fontsdir", "C:/Windows/Fonts" if Path("C:/Windows/Fonts").exists() else "")

    seg_dir = tempfile.mkdtemp(prefix="pv_seg_")
    bounds = [int(round(n_frames * k / seg_count)) for k in range(seg_count + 1)]
    tasks = [(k, bounds[k], bounds[k + 1], engine_cfg, f"{seg_dir}/seg_{k:03d}.mp4", ass_path, fontsdir, x264_threads)
             for k in range(seg_count)]

    t0 = time.time()
    segs = [None] * seg_count
    with ProcessPoolExecutor(max_workers=workers, initializer=init_worker, initargs=(engine_cfg,)) as ex:
        futs = [ex.submit(run_segment, t) for t in tasks]
        for fut in as_completed(futs):
            idx, n, p = fut.result()
            segs[idx] = p
            print(f"[PV] segment {idx + 1}/{seg_count} done ({n} frames), elapsed {time.time() - t0:.0f}s", flush=True)

    list_file = os.path.join(seg_dir, "concat.txt")
    with open(list_file, "w", encoding="utf-8") as f:
        for s in segs:
            f.write("file '" + s.replace("\\", "/").replace("'", "'\\''") + "'\n")

    tmp_out = os.path.join(seg_dir, "joined.mp4")
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", list_file]
    if audio:
        cmd += ["-i", str(Path(audio).resolve()), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "320k", "-ar", "48000"]
    else:
        cmd += ["-map", "0:v:0"]
    cmd += ["-c:v", "copy", "-t", f"{dur:.3f}", "-movflags", "+faststart", tmp_out]
    subprocess.run(cmd, check=True)

    maxrate = cfg.get("web_maxrate", "10M")
    if maxrate:
        web_tmp = tmp_out.replace(".mp4", "_web.mp4")
        buf = str(float(maxrate.rstrip("M")) * 2) + "M" if str(maxrate).upper().endswith("M") else maxrate
        subprocess.run([
            ffmpeg, "-y", "-v", "error", "-i", tmp_out,
            "-c:v", "libx264", "-preset", cfg.get("preset", "medium"), "-crf", str(cfg.get("crf", 20)),
            "-maxrate", str(maxrate), "-bufsize", buf, "-profile:v", "high", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", web_tmp,
        ], check=True)
        shutil.move(web_tmp, out_mp4)
    else:
        shutil.move(tmp_out, out_mp4)

    if not cfg.get("keep_segments"):
        shutil.rmtree(seg_dir, ignore_errors=True)
    print(f"[PV] finished in {time.time() - t0:.0f}s -> {out_mp4}", flush=True)
    return out_mp4


def self_test():
    d = Path(tempfile.mkdtemp(prefix="pv_parallel_selftest_"))
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("self-test requires ffmpeg in PATH")
    wav = d / "tone.wav"
    import numpy as np, soundfile as sf
    t = np.arange(int(22050 * 2)) / 22050
    sf.write(wav, (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), 22050)

    # synthetic RGB image via ffmpeg rawvideo
    arr = np.zeros((270, 480, 3), dtype=np.uint8)
    arr[..., 0] = np.linspace(30, 220, 480, dtype=np.uint8)[None, :]
    arr[..., 2] = 120
    png = d / "art.png"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "480x270", "-i", "-", str(png)],
                   input=arr.tobytes(), check=True)

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lyrics_to_ass
    ass_p = d / "test.ass"
    ass_p.write_text(lyrics_to_ass.build_ass([{"start": 0.2, "end": 1.8, "text": "Test JP", "text_zh": "测试中文"}], size=28),
                     encoding="utf-8")
    out = d / "out.mp4"
    render_all({
        "image": str(png), "audio": str(wav), "duration": 2.0, "width": 480, "height": 270, "fps": 30,
        "ass": str(ass_p), "out": str(out), "segments": 2, "workers": 2, "web_maxrate": "4M",
    })
    pr = subprocess.run([ffmpeg.replace("ffmpeg.exe", "ffprobe.exe") if ffmpeg.endswith("ffmpeg.exe") else "ffprobe",
                         "-v", "error", "-select_streams", "v:0", "-count_frames",
                         "-show_entries", "stream=nb_read_frames", "-of", "json", str(out)],
                        capture_output=True, text=True, check=True)
    nf = int(json.loads(pr.stdout)["streams"][0]["nb_read_frames"])
    assert nf == 60, f"Expected 60 frames, got {nf}"
    print(json.dumps({"self_test": "PASS", "frames": nf}))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", help="JSON render config (image, audio, duration, out, ass, segments, workers, web_maxrate, keys...)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return
    if not args.config:
        ap.error("--config is required")
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    render_all(cfg)


if __name__ == "__main__":
    main()
