#!/usr/bin/env python3
"""Inspect a classic UTAU voicebank folder and diagnose common OpenUtau issues.

- Parses oto.ini (tries cp932 / shift_jis / gbk) for alias and wav-file records.
- Detects mojibake wav filenames on disk (e.g. Shift-JIS decoded as GBK) and can
  copy the bank to --fix-out and repair filenames WITHOUT touching the original.
- Recommends a phonemizer from presamp.ini / prefix.map and alias patterns.
- Checks coverage of common kana tokens (sokuon, long vowel, wo, rest R).
"""
import argparse
import collections
import os
import re
import shutil
from pathlib import Path


def read_text_candidates(path):
    for enc in ("cp932", "shift_jis", "utf-8-sig", "gbk"):
        try:
            return path.read_text(encoding=enc), enc
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace"), "utf-8-replace"


def parse_oto(singer_dir):
    oto_path = Path(singer_dir) / "oto.ini"
    if not oto_path.exists():
        return [], None
    text, enc = read_text_candidates(oto_path)
    records = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        lhs, rhs = line.split("=", 1)
        fields = rhs.split(",")
        alias = fields[2].strip() if len(fields) >= 3 else ""
        records.append((lhs.strip(), alias))
    return records, enc


def try_fix_mojibake(name, known_names):
    """Reverse Shift-JIS bytes misdecoded as GBK, only if result matches known oto names."""
    candidates = [name]
    for enc_bad, enc_good in (("gbk", "cp932"), ("gbk", "shift_jis")):
        try:
            fixed = name.encode(enc_bad).decode(enc_good)
            candidates.append(fixed)
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    for cand in candidates[1:]:
        if cand in known_names and cand != name:
            return cand
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("singer_dir")
    ap.add_argument("--fix-out", help="Copy bank to this directory and apply safe filename fixes (never modifies source)")
    args = ap.parse_args()

    src = Path(args.singer_dir).resolve()
    records, oto_enc = parse_oto(src)
    disk_wavs = {p.name for p in src.glob("*.wav")} if src.is_dir() else set()
    oto_wavs = {w for w, _ in records}
    missing_on_disk = sorted(oto_wavs - disk_wavs)
    unreferenced = sorted(disk_wavs - oto_wavs)

    # Mojibake candidates: oto wav missing on disk because disk filename is mojibake of an oto wav
    clean_map = {}
    for dname in sorted(disk_wavs):
        clean = try_fix_mojibake(dname, oto_wavs)
        if clean and clean != dname and clean not in disk_wavs and clean not in clean_map.values():
            clean_map[dname] = clean

    target = src
    if args.fix_out and clean_map:
        dst = Path(args.fix_out).resolve()
        if dst.exists() and any(dst.iterdir()):
            raise SystemExit(f"--fix-out directory is not empty: {dst}")
        shutil.copytree(src, dst)
        for old_name, new_name in clean_map.items():
            (dst / old_name).rename(dst / new_name)
        target = dst
        print(f"[fixed-copy] {len(clean_map)} wav files renamed in copy: {dst}")
        records, oto_enc = parse_oto(dst)
        disk_wavs = {p.name for p in dst.glob("*.wav")}
        oto_wavs = {w for w, _ in records}
        missing_on_disk = sorted(oto_wavs - disk_wavs)

    aliases = {a for _, a in records if a}
    kana_aliases = {re.sub(r"[A-G]#?[0-9]$", "", a).strip() for a in aliases}

    has_presamp = (target / "presamp.ini").exists()
    has_prefixmap = (target / "prefix.map").exists()
    if has_presamp and has_prefixmap:
        phonemizer = "JapanesePresampPhonemizer (tag: 'JA VCV & CVVC')"
        why = "presamp.ini + prefix.map present; generates pitch-suffixed aliases (e.g. aC4) required by presamp banks"
    elif sum(1 for a in kana_aliases if len(a) >= 2) > len(kana_aliases) * 0.5:
        phonemizer = "JapaneseVCVPhonemizer"
        why = "Majority of aliases look like VCV two-kana combinations"
    else:
        phonemizer = "OpenUtau default Japanese CV / CVVC phonemizer"
        why = "Primarily CV (single-kana) aliases"

    common_checks = {
        "sokuon_っ": "っ" in kana_aliases,
        "long_vowel_ー": "ー" in kana_aliases or "ー" in aliases,
        "wo_を": "を" in kana_aliases,
        "rest_R": ("R" in aliases or "R" in kana_aliases),
    }

    print(f"Singer folder       : {target}")
    print(f"oto.ini encoding    : {oto_enc}")
    print(f"oto records / wavs  : {len(records)} records, {len(disk_wavs)} wav files")
    print(f"Missing on disk     : {len(missing_on_disk)}", missing_on_disk[:8])
    print(f"Mojibake candidates : {len(clean_map)} (use --fix-out DIR to write a repaired copy)")
    print(f"Unreferenced wavs   : {len(unreferenced)}", unreferenced[:8])
    print(f"prefix.map/presamp  : {has_prefixmap} / {has_presamp}")
    print(f"Recommended phonemizer: {phonemizer}\n  Reason: {why}")
    print("Common token alias coverage:")
    for k, v in common_checks.items():
        if not v:
            print(f"  - MISSING alias for {k} -> handle in score (e.g. map to vowel alias) or phonemizer rules")
    print("\nReminder: check this voicebank's readme/terms for redistribution, commercial, and credit rules.")


if __name__ == "__main__":
    main()
