#!/usr/bin/env python3
"""Locate OpenUtau.Cli and run `phonemize` or `render` with reliable defaults.

CLI discovery order: --cli flag > OPENUTAU_CLI env var > PATH > LOCALAPPDATA search.
Render defaults mirror a deterministic UTAU baseline: --mixdown --load-pitch none --seed 42.
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_cli(explicit=None):
    if explicit:
        if Path(explicit).is_file():
            return str(explicit)
        raise FileNotFoundError(f"Specified CLI not found: {explicit}")
    env = os.environ.get("OPENUTAU_CLI")
    if env and Path(env).is_file():
        return env
    on_path = shutil.which("OpenUtau.Cli") or shutil.which("OpenUtau.Cli.exe")
    if on_path:
        return on_path
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        pattern = os.path.join(local_appdata, "OpenUtau*", "**", "OpenUtau.Cli.exe")
        hits = sorted(glob.glob(pattern, recursive=True))
        if hits:
            return hits[-1]
    raise FileNotFoundError("OpenUtau.Cli not found. Pass --cli PATH or set OPENUTAU_CLI.")


def run_cli(cli, args, timeout=900):
    proc = subprocess.run([cli, *args], capture_output=True, text=True, timeout=timeout)
    out = proc.stdout.strip()
    js = None
    start = out.find("{")
    if start >= 0:
        try:
            js = json.loads(out[start:])
        except json.JSONDecodeError:
            js = None
    return proc.returncode, js, out, proc.stderr


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["phonemize", "render"])
    ap.add_argument("ustx")
    ap.add_argument("--out", help="Output WAV path (render) or JSON path (phonemize)")
    ap.add_argument("--cli", help="Path to OpenUtau.Cli(.exe)")
    ap.add_argument("--cache-dir", help="Render cache directory")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    cli = find_cli(args.cli)
    ustx = str(Path(args.ustx).resolve())

    if args.command == "phonemize":
        call = [ "phonemize", ustx ]
        rc, js, raw_out, err = run_cli(cli, call)
        if js is None:
            print(raw_out)
            print(err, file=sys.stderr)
            sys.exit(rc or 2)
        if args.out:
            Path(args.out).write_text(json.dumps(js, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({
            "ok": js.get("ok"),
            "errors": len(js.get("errors") or []),
            "warnings": len(js.get("warnings") or []),
            "parts": len(js.get("parts") or []),
            "out_json": args.out,
        }, ensure_ascii=False))
        sys.exit(0 if js.get("ok", True) and rc == 0 else 1)

    # render
    out_wav = args.out or str(Path(ustx).with_suffix(".wav"))
    cache = args.cache_dir or str(Path(out_wav).parent / "ou_cache")
    os.makedirs(cache, exist_ok=True)
    log_file = out_wav + ".render.log"
    call = [
        "render", ustx, "--out", out_wav, "--mixdown", "--load-pitch", "none",
        "--seed", str(args.seed), "--cache-dir", cache, "--log", log_file,
    ]
    rc, js, raw_out, err = run_cli(cli, call)
    ok = rc == 0 and (js is None or js.get("ok", True))
    summary = {
        "ok": ok, "returncode": rc, "wav": out_wav, "log": log_file,
        "errors": (js or {}).get("errors"), "warnings": (js or {}).get("warnings"),
    }
    print(json.dumps(summary, ensure_ascii=False))
    if not ok:
        print((raw_out + "\n" + err)[-2000:], file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
