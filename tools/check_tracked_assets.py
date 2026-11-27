#!/usr/bin/env python3
"""Fail if git tracks anything derived from the game disc.

  python tools/check_tracked_assets.py [--disc <bin>]... [--repo <dir>]

Checks every tracked file for: disc-derived extensions (.mmd .efe .vhb .vab .tim,
except tests/**/*.synthetic.*), paths under mods/packs|cache|generated, and any
2048-byte aligned chunk equal to a non-blank user-data sector of a given disc.
Default discs: the stock image and the 1.5 image, when present; a --disc that is missing fails.
Exit 0 clean ("ok (no disc scanned)" when no disc was scanned), 1 with one line per offending file.
"""
import argparse, fnmatch, hashlib, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_DISCS = [REPO / "disc" / "Digimon World (USA).bin",
                 REPO.parent / "dw15-release" / "patched" / "digimon_world_1_5_test1.bin"]
EXTS = (".mmd", ".efe", ".vhb", ".vab", ".tim")
BANNED_DIRS = ("mods/packs/", "mods/cache/", "mods/generated/")
RAW, DATA_OFF, USER = 2352, 24, 2048


def disc_hashes(path):
    """SHA-1 of each non-blank user-data sector (more than two distinct byte values)."""
    out = set()
    with open(path, "rb") as f:
        while (raw := f.read(RAW)) and len(raw) == RAW:
            s = raw[DATA_OFF:DATA_OFF + USER]
            if len(set(s)) > 2:
                out.add(hashlib.sha1(s).digest())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--disc", action="append", type=Path)
    ap.add_argument("--repo", type=Path, default=REPO)
    a = ap.parse_args()
    discs = a.disc if a.disc else DEFAULT_DISCS
    hashes = {}
    for d in discs:
        if d.exists():
            hashes[d.name] = disc_hashes(d)
        elif a.disc:
            print(f"disc image missing: {d}")
            return 1
        else:
            print(f"skip scan: disc image missing: {d}")
    files = subprocess.run(["git", "-C", str(a.repo), "ls-files", "-z"], check=True,
                           capture_output=True).stdout.decode().split("\0")
    bad = []
    for rel in filter(None, files):
        low = rel.lower()
        if low.endswith(EXTS) and not (rel.startswith("tests/") and fnmatch.fnmatch(low, "*.synthetic.*")):
            bad.append(f"{rel}: disc-derived asset type")
        if rel.startswith(BANNED_DIRS):
            bad.append(f"{rel}: tracked under a generated-pack directory")
        if not hashes:
            continue
        p = a.repo / rel
        if not p.is_file():
            continue
        with open(p, "rb") as f:
            off = 0
            while len(c := f.read(USER)) == USER:
                if len(set(c)) > 2:
                    h = hashlib.sha1(c).digest()
                    hit = next((n for n, s in hashes.items() if h in s), None)
                    if hit:
                        bad.append(f"{rel}: disc sector match ({hit}) at offset {off}")
                        break
                off += USER
    print("\n".join(bad))
    if bad:
        return 1
    print("ok: no disc-derived assets tracked" if hashes else "ok (no disc scanned)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
