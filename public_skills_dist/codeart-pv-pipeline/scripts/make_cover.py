#!/usr/bin/env python3
"""Generate a 1920x1080 (or custom size) cover image from an illustration frame + typography ASS."""
import argparse
import json
import subprocess
from pathlib import Path

import pv_engine


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--image", required=True, help="Source illustration")
    ap.add_argument("--out", required=True, help="Output JPG path")
    ap.add_argument("--time", type=float, default=3.0, help="Camera position time (seconds)")
    ap.add_argument("--title", default="")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--credit1", default="")
    ap.add_argument("--credit2", default="")
    ap.add_argument("--tag", default="", help="Optional small corner note (bottom-right)")
    ap.add_argument("--font", default="Noto Sans JP")
    ap.add_argument("--text-x", type=int, default=1040, help="Left anchor x of text block")
    ap.add_argument("--ffmpeg", default="ffmpeg")
    args = ap.parse_args()

    r = pv_engine.PVRenderer({"image": args.image, "duration": args.time + 2.0, "ffmpeg": args.ffmpeg})
    frame = r.render_frame(int(round(args.time * r.FPS)))

    lines = [
        "{\\an7\\pos(%d,0)\\1a&H52&\\bord0\\shad0\\blur45\\p1}m 100 0 l 1060 0 l 1060 1080 l 100 1080" % (args.text_x - 160),
    ]
    y = 270
    if args.title:
        lines.append(f"{{\\an7\\pos({args.text_x},{y})\\fs124}} {args.title}".replace("} ", "}"))
        y += 190
    if args.subtitle:
        lines.append(f"{{\\an7\\pos({args.text_x},{y})\\fs36}} {args.subtitle}".replace("} ", "}"))
        y += 100
    for c in (args.credit1, args.credit2):
        if c:
            lines.append(f"{{\\an7\\pos({args.text_x},{y})\\fs32}} {c}".replace("} ", "}"))
            y += 56
    if args.tag:
        lines.append(f"{{\\an3\\pos(1880,1040)\\fs24\\alpha&H25&}} {args.tag}".replace("} ", "}"))

    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: T,{args.font},40,&H00FFFFFF,&H00FFFFFF,&H8014100C,&H00000000,-1,0,0,0,100,100,1,0,1,2.5,3,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    for ln in lines:
        ass += f"Dialogue: 1,0:00:00.00,0:00:10.00,T,,0,0,0,,{ln}\n"

    tmp_ass = Path(args.out).with_suffix(".cover.ass")
    tmp_ass.write_text(ass, encoding="utf-8")
    a = str(tmp_ass.resolve()).replace("\\", "/").replace(":", "\\:")
    subprocess.run([args.ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", f"{r.W}x{r.H}", "-i", "-", "-vf", f"ass='{a}'",
                    "-frames:v", "1", "-q:v", "2", args.out], input=frame.tobytes(), check=True)
    tmp_ass.unlink(missing_ok=True)
    print("Cover saved:", args.out)


if __name__ == "__main__":
    main()
