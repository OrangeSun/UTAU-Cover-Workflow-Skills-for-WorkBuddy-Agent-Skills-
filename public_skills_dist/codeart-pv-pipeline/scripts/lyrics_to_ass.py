#!/usr/bin/env python3
"""Generate ASS (and optional SRT) subtitles from simple JSON events or a USTX timing template.

Input JSON: [{"start": 1.2, "end": 4.5, "text": "original line", "text_zh": "translation"}, ...]
- `text_zh` optional: when present (and --bilingual), renders second line with font2 at --zh-size (defaults to --size).
- Never mixes \\N inside braces: newline token is placed outside override blocks.

Modes:
  python lyrics_to_ass.py --input lyrics.json --out subs.ass [--srt subs.srt]
  python lyrics_to_ass.py --from-ustx song.ustx --out template.json [--cuts "0-4,72-80"]
"""
import argparse
import json
import re
from pathlib import Path

import yaml

HEADER_TMPL = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Lyric,{font1},{size},&H00FFFFFF,&H000000FF,&H20000000,&H50000000,-1,0,0,0,100,100,{spacing},0,1,{outline},1.2,2,50,50,{margin_v},1
Style: Title,{font1},72,&H00F6F4EF,&H000000FF,&H28001020,&H78000000,-1,0,0,0,100,100,4,0,1,2.0,1.6,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ass_time(t):
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def srt_time(t):
    ms = int(round(max(0.0, float(t)) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def ass_escape(text):
    return str(text).replace("{", "(").replace("}", ")").replace("\n", " ")


def build_ass(events, font1="Noto Sans JP", font2="Noto Sans SC", size=42, zh_size=None,
              margin_v=44, fade_in=170, fade_out=210, bilingual=True):
    zh_size = size if zh_size is None else zh_size
    header = HEADER_TMPL.format(font1=font1, size=size, spacing=1.0, outline=2.4, margin_v=margin_v)
    rows = []
    for ev in events:
        s, e = float(ev["start"]), float(ev["end"])
        if e <= s:
            continue
        txt = ass_escape(ev["text"])
        zh = ev.get("text_zh")
        body = "{\\fad(%d,%d)}" % (fade_in, fade_out) + txt
        if bilingual and zh:
            if zh_size == size:
                body += "\\N{\\fn" + font2 + "}" + ass_escape(zh)
            else:
                body += "\\N{\\fn" + font2 + "\\fs" + str(zh_size) + "}" + ass_escape(zh)
        rows.append(f"Dialogue: 1,{ass_time(s)},{ass_time(e)},Lyric,,0,0,0,,{body}")
    return header + "\n".join(rows) + "\n"


def write_srt(path, events):
    blocks = []
    for i, ev in enumerate(sorted(events, key=lambda e: float(e["start"])), 1):
        lines = [str(ev["text"])]
        if ev.get("text_zh"):
            lines.append(str(ev["text_zh"]))
        blocks.append(f"{i}\n{srt_time(ev['start'])} --> {srt_time(ev['end'])}\n" + "\n".join(lines))
    Path(path).write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def map_t(t_old, cuts):
    shift = 0.0
    for a, b in cuts:
        if t_old >= b - 1e-9:
            shift += (b - a)
        elif t_old > a:
            return a - shift
        else:
            break
    return t_old - shift


def template_from_ustx(ustx_path, cuts):
    u = yaml.safe_load(Path(ustx_path).read_text(encoding="utf-8-sig"))
    res = float(u.get("resolution", 480))
    bpm = float(u.get("bpm", 120.0))
    tempos = sorted(u.get("tempos") or [{"position": 0, "bpm": bpm}], key=lambda t: t["position"])
    gap_ticks = 240.0 / (480.0 / res)

    def t2s(tick):
        # piecewise tempo accumulation
        acc_ms, prev_t, prev_bpm = 0.0, 0.0, tempos[0]["bpm"]
        for seg in tempos:
            pos = float(seg["position"])
            if pos >= tick:
                break
            acc_ms += (pos - prev_t) * 60000.0 / (prev_bpm * res)
            prev_t, prev_bpm = pos, float(seg["bpm"])
        return (acc_ms + (tick - prev_t) * 60000.0 / (prev_bpm * res)) / 1000.0

    events = []
    for part in u.get("voice_parts", []):
        phrases, cur = [], []
        for n in part.get("notes", []):
            if str(n.get("lyric")) == "R":
                if cur:
                    phrases.append(cur)
                    cur = []
                continue
            if cur and n["position"] - (cur[-1]["position"] + cur[-1]["duration"]) >= gap_ticks:
                phrases.append(cur)
                cur = []
            cur.append(n)
        if cur:
            phrases.append(cur)
        for p in phrases:
            s = map_t(t2s(p[0]["position"]), cuts)
            e = map_t(t2s(p[-1]["position"] + p[-1]["duration"]), cuts) + 0.25
            if e > s:
                events.append({"start": round(s, 3), "end": round(e, 3), "text": "", "text_zh": ""})
    events.sort(key=lambda e: e["start"])
    return events


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", help="JSON list of {start, end, text, text_zh}")
    ap.add_argument("--from-ustx", help="USTX file to generate phrase-timing template JSON")
    ap.add_argument("--cuts", default="", help="Original-timeline cuts 'a-b,c-d' applied in --from-ustx mode")
    ap.add_argument("--out", required=True)
    ap.add_argument("--srt", help="Optional SRT output path")
    ap.add_argument("--font1", default="Noto Sans JP")
    ap.add_argument("--font2", default="Noto Sans SC")
    ap.add_argument("--size", type=int, default=42)
    ap.add_argument("--zh-size", type=int, default=None)
    ap.add_argument("--margin-v", type=int, default=44)
    args = ap.parse_args()

    cuts = []
    if args.cuts:
        for seg in args.cuts.split(","):
            a, b = seg.strip().split("-", 1)
            cuts.append((float(a), float(b)))

    if args.from_ustx:
        events = template_from_ustx(args.from_ustx, cuts)
        Path(args.out).write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote template with {len(events)} phrase slots to {args.out} (fill 'text'/'text_zh' then run with --input)")
        return

    if not args.input:
        ap.error("--input is required unless --from-ustx is given")
    events = json.loads(Path(args.input).read_text(encoding="utf-8-sig"))
    Path(args.out).write_text(build_ass(events, args.font1, args.font2, args.size, args.zh_size, args.margin_v), encoding="utf-8")
    if args.srt:
        write_srt(args.srt, events)
    print(f"Wrote ASS ({len(events)} events) to {args.out}" + (f" and SRT to {args.srt}" if args.srt else ""))


if __name__ == "__main__":
    main()
