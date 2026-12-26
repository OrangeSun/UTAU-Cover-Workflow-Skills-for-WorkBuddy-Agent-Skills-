"""GAME (openvpi v1.0.3) ONNX singing-voice MIDI transcription.

Port of the official inference workflow documented in openvpi/GAME ONNX.md,
following the reference implementation in Hikari-Tsai/karaoke-scoring game.js.
Works on CPU with onnxruntime; no PyTorch or Lightning required.

Usage:
  python game_transcribe.py input.wav output.mid --json output.json --lang ja
"""
import argparse
import json
import os
import numpy as np
import onnxruntime as ort
import pretty_midi
import soundfile as sf

DEFAULTS = {
    "seg_threshold": 0.2,
    "seg_radius_seconds": 0.02,
    "t0": 0.0,
    "nsteps": 8,
    "est_threshold": 0.2,
    "slicer": {
        "threshold_db": -40.0,
        "min_length_ms": 1000.0,
        "min_interval_ms": 200.0,
        "hop_ms": 20.0,
        "max_sil_kept_ms": 100.0,
    },
    "max_chunk_seconds": 40.0,
}


def _argmin(rms, lo, hi):
    lo = max(0, lo)
    hi = min(len(rms), hi)
    return lo + int(np.argmin(rms[lo:hi]))


def _slicer_frames(sr, p):
    min_interval = sr * p["min_interval_ms"] / 1000.0
    hop = max(1, int(round(sr * p["hop_ms"] / 1000.0)))
    return {
        "threshold": 10.0 ** (p["threshold_db"] / 20.0),
        "hop": hop,
        "win": max(1, min(int(round(min_interval)), 4 * hop)),
        "min_length": int(round(sr * p["min_length_ms"] / 1000.0 / hop)),
        "min_interval": int(round(min_interval / hop)),
        "max_sil_kept": int(round(sr * p["max_sil_kept_ms"] / 1000.0 / hop)),
    }


def _get_rms(y, frame_length, hop):
    L = len(y)
    pad = frame_length // 2
    usable = L + 2 * pad - frame_length + 1
    if usable <= 0:
        return np.zeros(0, dtype=np.float64)
    n_frames = int(np.ceil(usable / hop))
    out = np.zeros(n_frames, dtype=np.float64)
    y64 = y.astype(np.float64)
    for i in range(n_frames):
        start = i * hop - pad
        j0, j1 = max(0, start), min(L, start + frame_length)
        seg = y64[j0:j1]
        out[i] = np.sqrt(np.dot(seg, seg) / frame_length)
    return out


def slice_waveform(mono, sr, p):
    L = len(mono)
    if L == 0:
        return []
    f = _slicer_frames(sr, p)
    hop = f["hop"]
    if int(np.ceil(L / hop)) <= f["min_length"]:
        return [(0, L)]
    rms = _get_rms(mono, f["win"], hop)
    total = len(rms)
    threshold = f["threshold"]
    min_len, min_int, max_kept = f["min_length"], f["min_interval"], f["max_sil_kept"]
    tags = []
    silence_start = -1
    clip_start = 0
    for i in range(total):
        if rms[i] < threshold:
            if silence_start < 0:
                silence_start = i
            continue
        if silence_start < 0:
            continue
        is_leading = silence_start == 0 and i > max_kept
        need_middle = i - silence_start >= min_int and i - clip_start >= min_len
        if not is_leading and not need_middle:
            silence_start = -1
            continue
        if i - silence_start <= max_kept:
            pos = _argmin(rms, silence_start, i + 1)
            tags.append((0, pos) if silence_start == 0 else (pos, pos))
            clip_start = pos
        elif i - silence_start <= 2 * max_kept:
            pos = _argmin(rms, i - max_kept, silence_start + max_kept + 1)
            pos_l = _argmin(rms, silence_start, silence_start + max_kept + 1)
            pos_r = _argmin(rms, i - max_kept, i + 1)
            if silence_start == 0:
                tags.append((0, pos_r))
                clip_start = pos_r
            else:
                tags.append((min(pos_l, pos), max(pos_r, pos)))
                clip_start = max(pos_r, pos)
        else:
            pos_l = _argmin(rms, silence_start, silence_start + max_kept + 1)
            pos_r = _argmin(rms, i - max_kept, i + 1)
            tags.append((0, pos_r) if silence_start == 0 else (pos_l, pos_r))
            clip_start = pos_r
        silence_start = -1
    if silence_start >= 0 and total - silence_start >= min_int:
        silence_end = min(total, silence_start + max_kept)
        pos = _argmin(rms, silence_start, silence_end + 1)
        tags.append((pos, total + 1))
    if not tags:
        return [(0, L)]
    out = []

    def push(b, e):
        s = max(0, b * hop)
        t = max(s, min(L, e * hop))
        if t > s:
            out.append((s, t))

    if tags[0][0] > 0:
        push(0, tags[0][0])
    for i in range(len(tags) - 1):
        push(tags[i][1], tags[i + 1][0])
    if tags[-1][1] < total:
        push(tags[-1][1], total)
    return out


def split_long_slices(mono, slices, sr, p, max_samples):
    f = _slicer_frames(sr, p)
    hop = f["hop"]
    rms = None
    out = []
    for root in slices:
        stack = [root]
        while stack:
            b, e = stack.pop()
            length = e - b
            if length <= max_samples:
                if length > 0:
                    out.append((b, e))
                continue
            if rms is None:
                rms = _get_rms(mono, f["win"], hop)
            lo, hi = b + length // 4, e - length // 4
            f0, f1 = int(np.ceil(lo / hop)), min(int(np.floor(hi / hop)), len(rms) - 1)
            split = _argmin(rms, f0, f1 + 1) * hop if f1 >= f0 and f0 >= 0 else b + length // 2
            if split <= b or split >= e:
                split = b + length // 2
            stack.append((split, e))
            stack.append((b, split))
    return out


class GameModel:
    def __init__(self, model_dir):
        so = ort.SessionOptions()
        so.intra_op_num_threads = min(8, os.cpu_count() or 4)
        self.sessions = {
            name: ort.InferenceSession(
                os.path.join(model_dir, f"{name}.onnx"),
                sess_options=so,
                providers=["CPUExecutionProvider"],
            )
            for name in ("encoder", "segmenter", "bd2dur", "estimator")
        }
        with open(os.path.join(model_dir, "config.json"), encoding="utf-8") as f:
            self.config = json.load(f)
        self.sr = self.config.get("samplerate", 44100)
        self.timestep = self.config.get("timestep", 0.01)
        self.languages = self.config.get("languages", {})
        self.loop = self.config.get("loop", True)

    def language_id(self, lang):
        return self.languages.get(lang, 0) if lang else 0

    def run_chunk(self, wav, offset_sec, opt, lang_id):
        s = self.sessions
        wav = np.asarray(wav, dtype=np.float32)
        length = np.float32(len(wav) / self.sr)
        enc = s["encoder"].run(None, {
            "waveform": wav[None, :],
            "duration": np.array([length], dtype=np.float32),
        })
        x_seg, x_est, mask_t = enc[0], enc[1], enc[2].astype(bool)
        n_t, c = x_seg.shape[1], x_seg.shape[2]
        known = np.zeros((1, n_t), dtype=bool)
        boundaries = np.zeros((1, n_t), dtype=bool)
        radius = np.array(int(round(opt["seg_radius_seconds"] / self.timestep)), dtype=np.int64)
        ts = ([opt["t0"] + i * (1.0 - opt["t0"]) / opt["nsteps"] for i in range(opt["nsteps"])]
              if self.loop else [0.0])
        seg_inputs = set(i.name for i in s["segmenter"].get_inputs())
        for t in ts:
            feeds = {
                "x_seg": x_seg,
                "language": np.array([lang_id], dtype=np.int64),
                "known_boundaries": known,
                "prev_boundaries": boundaries,
                "t": np.array([t], dtype=np.float32),
                "maskT": mask_t,
                "threshold": np.array(opt["seg_threshold"], dtype=np.float32),
                "radius": radius,
            }
            boundaries = s["segmenter"].run(None, {k: v for k, v in feeds.items() if k in seg_inputs})[0].astype(bool)
        bd_dur, mask_n = s["bd2dur"].run(None, {"boundaries": boundaries, "maskT": mask_t})
        durations, mask_n = bd_dur[0], mask_n[0].astype(bool)
        n_n = len(durations)
        presence, scores = s["estimator"].run(None, {
            "x_est": x_est,
            "boundaries": boundaries,
            "maskT": mask_t,
            "maskN": mask_n[None, :],
            "threshold": np.array(opt["est_threshold"], dtype=np.float32),
        })
        presence, scores = presence[0].astype(bool), scores[0]
        off = np.float32(offset_sec)
        notes = []
        cum = np.float32(0.0)
        for k in range(n_n):
            on_raw = np.float32(min(float(cum), float(length)))
            cum = np.float32(cum + np.float32(durations[k]))
            off_raw = np.float32(min(float(cum), float(length)))
            onset = np.float32(on_raw + off)
            note_off = np.float32(off_raw + off)
            if note_off - onset <= 0 or not presence[k]:
                continue
            p = float(scores[k])
            if not np.isfinite(p) or not (0 <= p <= 127):
                continue
            notes.append((float(onset), float(note_off), round(p, 4), 1.0))
        return notes

    def transcribe(self, mono, options=None, lang=""):
        opt = {"slicer": dict(DEFAULTS["slicer"]), **{k: v for k, v in DEFAULTS.items() if k != "slicer"}}
        if options:
            if "slicer" in options:
                opt["slicer"].update(options["slicer"])
            opt.update({k: v for k, v in options.items() if k != "slicer"})
        mono = np.asarray(mono, dtype=np.float32)
        slices = slice_waveform(mono, self.sr, opt["slicer"])
        max_samples = max(1, int(round(opt["max_chunk_seconds"] * self.sr)))
        slices = split_long_slices(mono, slices, self.sr, opt["slicer"], max_samples)
        lang_id = self.language_id(lang)
        notes = []
        for i, (b, e) in enumerate(slices):
            notes.extend(self.run_chunk(mono[b:e], b / self.sr, opt, lang_id))
            print(f"  chunk {i+1}/{len(slices)} [{b/self.sr:.1f}-{e/self.sr:.1f}s] notes={len(notes)}", flush=True)
        notes.sort(key=lambda n: (n[0], n[1], n[2]))
        kept, last = [], 0.0
        for onset, offset, pitch, amp in notes:
            onset = max(onset, last)
            offset = max(offset, onset)
            if offset <= onset:
                continue
            last = offset
            kept.append((round(onset, 4), round(offset, 4), pitch, amp))
        return kept


def write_midi(notes, path, bpm=129.0):
    midi = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    inst = pretty_midi.Instrument(program=0, name="GAME Lead Vocal")
    for start, end, pitch, amp in notes:
        inst.notes.append(pretty_midi.Note(
            velocity=90, pitch=int(round(pitch)), start=start, end=end))
    midi.instruments.append(inst)
    midi.write(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("mid")
    ap.add_argument("--model-dir", required=True, help="Directory containing GAME ONNX files and config.json (large recommended)")
    ap.add_argument("--json", dest="json_out")
    ap.add_argument("--lang", default="ja", help="ja/en/zh/yue or empty for universal")
    ap.add_argument("--max-sec", type=float, default=None, help="analyze only first N seconds")
    ap.add_argument("--bpm", type=float, default=129.0)
    args = ap.parse_args()

    audio, sr = sf.read(args.wav, dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if args.max_sec:
        audio = audio[:int(args.max_sec * sr)]
    model = GameModel(args.model_dir)
    if sr != model.sr:
        import librosa
        audio = librosa.resample(audio, orig_sr=sr, target_sr=model.sr).astype(np.float32)
        print(f"resampled {sr} -> {model.sr}")
    print(f"lang={args.lang}(id={model.language_id(args.lang)}) sr={model.sr} dur={len(audio)/model.sr:.2f}s")
    notes = model.transcribe(audio, lang=args.lang)
    write_midi(notes, args.mid, args.bpm)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"bpm": args.bpm, "source": "GAME", "lang": args.lang, "notes": notes}, f, indent=2)
    durs = [e - s for s, e, p, a in notes]
    ps = [p for s, e, p, a in notes]
    print(f"DONE notes={len(notes)} voiced_sec={sum(durs):.2f} "
          f"pitch={min(ps):.1f}..{max(ps):.1f} mean_dur={np.mean(durs):.3f}s" if notes else "DONE notes=0")


if __name__ == "__main__":
    main()
