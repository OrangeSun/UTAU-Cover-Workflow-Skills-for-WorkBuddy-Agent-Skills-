#!/usr/bin/env python3
"""Write OpenUTAU .ustx directly from melody JSON (bypasses `OpenUtau.Cli ustx` 4-beat gap & quantization).

- Embeds continuous RMVPE pitch deviation (`pitch.data` / pitd) when `--f0` is given.
- Ensures disjoint top-level YAML keys (duplicated `tracks:` breaks GUI deserialization).
- Optional `--lyrics-file` assigns kana tokens sequentially to notes.

Requires: numpy, pyyaml.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import yaml

TICKS_PER_BEAT = 480


class NoAliasSafeDumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def clean_notes(notes, min_dur=0.03, merge_gap=-1.0):
    out = []
    for s, e, p, *rest in notes:
        p, s, e = int(round(p)), float(s), float(e)
        if e - s < min_dur:
            continue
        if merge_gap >= 0 and out and out[-1][2] == p and abs(s - out[-1][1]) <= merge_gap:
            out[-1][1] = e
        else:
            out.append([s, e, p])
    return out


def pitch_curve_points(times, f0_midi, s, e, pitch, tick_per_sec, step_ms=30.0, max_cents=250.0):
    step = step_ms / 1000.0
    pts, t = [], s
    while t <= e + 1e-6:
        i = int(np.argmin(np.abs(times - t)))
        if 0 <= i < len(f0_midi) and f0_midi[i] > 0:
            cents = (float(f0_midi[i]) - pitch) * 100.0
            if abs(cents) <= max_cents:
                pts.append((int(round((t - s) * tick_per_sec)), int(round(cents))))
        t += step
    seen, uniq = set(), []
    for x, y in pts:
        if x not in seen and -40 <= x <= int(round((e - s) * tick_per_sec)) + 40:
            seen.add(x)
            uniq.append((x, y))
    return uniq if len(uniq) >= 2 else [(-40, 0), (40, 0)]


def minimal_project(bpm):
    return {
        "name": "Transcribed Project",
        "comment": "",
        "output_dir": "Vocal",
        "cache_dir": "UCache",
        "ustx_version": "0.10",
        "bpm": float(bpm),
        "beat_per_bar": 4,
        "beat_unit": 4,
        "resolution": TICKS_PER_BEAT,
        "tempos": [{"position": 0, "bpm": float(bpm)}],
        "tracks": [{
            "track_name": "Track1",
            "track_color": "Blue",
            "mute": False, "solo": False, "volume": 0, "pan": 0,
            "track_expressions": [], "expression_default_overrides": {},
            "voice_color_names": [],
        }],
        "voice_parts": [],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("melody_json")
    ap.add_argument("out_ustx")
    ap.add_argument("--template", default=None, help="Optional USTX template for header/tracks; omit for minimal built-in project")
    ap.add_argument("--bpm", type=float, default=None)
    ap.add_argument("--min-dur", type=float, default=0.03)
    ap.add_argument("--merge-gap", type=float, default=-1.0, help="Same-pitch merge gap in seconds; -1 disables merging (recommended)")
    ap.add_argument("--lyric", default="あ", help="Default placeholder lyric token for unfilled notes")
    ap.add_argument("--lyrics-file", default=None, help="Text file of lyric tokens (whitespace-separated, one token per note)")
    ap.add_argument("--f0", default=None, help="RMVPE .npz with times/midi for continuous pitd curve")
    ap.add_argument("--pitch-step-ms", type=float, default=30.0)
    args = ap.parse_args()

    data = json.load(open(args.melody_json, encoding="utf-8"))
    bpm = args.bpm or (float(data["bpm"]) if isinstance(data, dict) and "bpm" in data else 120.0)
    notes = data["notes"] if isinstance(data, dict) else data
    notes = clean_notes(notes, min_dur=args.min_dur, merge_gap=args.merge_gap)
    if not notes:
        raise SystemExit("No notes left after filtering; check melody JSON.")

    lyrics = []
    if args.lyrics_file:
        lyrics = Path(args.lyrics_file).read_text(encoding="utf-8-sig").split()
        if len(lyrics) < len(notes):
            print(f"[warn] lyrics-file has {len(lyrics)} tokens for {len(notes)} notes; remaining notes get '{args.lyric}'")
        elif len(lyrics) > len(notes):
            print(f"[warn] lyrics-file has {len(lyrics)} tokens for {len(notes)} notes; extra tokens ignored — align lyric count before singing!")

    f0_times = f0_midi = None
    if args.f0:
        z = np.load(args.f0)
        f0_times, f0_midi = z["times"], z["midi"]

    if args.template:
        raw = Path(args.template).read_text(encoding="utf-8-sig")
        tpos, vpos = raw.find("tracks:"), raw.find("voice_parts:")
        if tpos < 0 or vpos < 0 or tpos >= vpos:
            raise ValueError("template must contain `tracks:` before `voice_parts:`")
        if raw.count("\ntracks:") != 1 or raw.count("\nvoice_parts:") != 1:
            raise ValueError("template contains duplicate `tracks:` or `voice_parts:` top-level keys")
        u_head = yaml.safe_load(raw[:tpos])
        u = dict(u_head)
        u["tracks"] = yaml.safe_load(raw[tpos:vpos])["tracks"]
    else:
        u = minimal_project(bpm)

    u["bpm"] = float(bpm)
    u["resolution"] = TICKS_PER_BEAT
    u["tempos"] = [{"position": 0, "bpm": float(bpm)}]
    u["name"] = Path(args.out_ustx).stem

    tick_per_sec = TICKS_PER_BEAT * bpm / 60.0
    prev_end, out_notes = 0, []
    for idx, (s, e, p) in enumerate(notes):
        pos = max(prev_end, int(round(s * tick_per_sec)))
        dur = max(1, int(round(e * tick_per_sec)) - pos)
        curve = (pitch_curve_points(f0_times, f0_midi, s, e, p, tick_per_sec, args.pitch_step_ms)
                 if f0_times is not None else [(-40, 0), (40, 0)])
        lyric = lyrics[idx] if idx < len(lyrics) and lyrics[idx] else args.lyric
        out_notes.append({
            "position": pos, "duration": dur, "tone": p, "lyric": lyric,
            "pitch": {"data": [{"x": x, "y": y, "shape": "io"} for x, y in curve], "snap_first": True},
            "vibrato": {"length": 0, "period": 175, "depth": 25, "in": 10, "out": 10, "shift": 0, "drift": 0, "vol_link": 0},
            "tuning": 0, "phoneme_expressions": [], "phoneme_overrides": [],
        })
        prev_end = pos + dur

    u["voice_parts"] = [{
        "duration": prev_end, "name": "Part", "comment": "", "track_no": 0, "position": 0, "notes": out_notes,
    }]

    text = yaml.dump(u, Dumper=NoAliasSafeDumper, allow_unicode=True, sort_keys=False, width=4096)
    assert text.count("\ntracks:") == 1 and text.count("\nvoice_parts:") == 1
    Path(args.out_ustx).write_text(text, encoding="utf-8-sig", newline="\r\n")
    print(f"wrote {args.out_ustx}: notes={len(out_notes)} bpm={bpm:g} last_end={prev_end / tick_per_sec:.2f}s pitd={'yes' if f0_times is not None else 'no'}")


if __name__ == "__main__":
    main()
