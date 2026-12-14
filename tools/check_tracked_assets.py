#!/usr/bin/env python3
"""Fail if git tracks anything derived from the game disc.

  python tools/check_tracked_assets.py [--disc <bin>]... [--repo <dir>]

Checks every tracked file for: disc-derived extensions (.mmd .efe .vhb .vab .tim,
except tests/**/*.synthetic.* and synthetic item icons: a .tim in packs/dw.test/items/<name>/, in an example pack's
examples/**/items/<name>/, in dw.moves' mods/preloaded/packages/dw.moves/<version>/moves-pack/items/<name>/ or under
tests/content/ that is exactly a 16 x 16 4-bit item icon), paths under mods/packs|cache|generated, and any
2048-byte aligned chunk equal to a non-blank user-data sector of a given disc.
Default discs: the stock image and the 1.5 image, when present; a --disc that is missing fails.
Exit 0 clean ("ok (no disc scanned)" when no disc was scanned), 1 with one line per offending file.
"""
import argparse, fnmatch, hashlib, struct, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_DISCS = [REPO / "disc" / "Digimon World (USA).bin",
                 REPO.parent / "dw15-release" / "patched" / "digimon_world_1_5_test1.bin"]
EXTS = (".mmd", ".efe", ".vhb", ".vab", ".tim")
BANNED_DIRS = ("mods/packs/", "mods/cache/", "mods/generated/")
RAW, DATA_OFF, USER = 2352, 24, 2048
# The one shape a synthetic item icon has (content_icon_problem; test_content_check.icon_tim): a 4-bit TIM with one
# 16-colour CLUT row and 4 x 16 halfwords of pixels, 192 B. Only the test pack's item folders, an example pack's item
# folders (examples/maps), dw.moves' disk folders (tools/gen_moves.py draws them) and tests/content hold one.
ICON_HEAD = struct.pack("<II", 0x10, 8)
ICON_SIZE = 192


def synthetic_icon(rel, data):
    """rel (a repo path) is a synthetic item icon: in packs/dw.test/items/<name>/, in an item folder of an example pack
    (examples/**/items/<name>/), as icon.tim in dw.moves' moves-pack/items/<name>/ or under tests/content/, a .tim
    of exactly the 16 x 16 item icon shape. A 192 B icon is smaller than a sector, so the disc scan
    cannot see one either way."""
    parts = rel.split("/")
    where = ((len(parts) == 5 and parts[:3] == ["packs", "dw.test", "items"]) or rel.startswith("tests/content/")
             or (parts[0] == "examples" and len(parts) >= 4 and parts[-3] == "items")
             or (len(parts) == 9 and parts[:4] == ["mods", "preloaded", "packages", "dw.moves"]
                 and parts[5:7] == ["moves-pack", "items"] and parts[8] == "icon.tim"))
    if not (where and rel.lower().endswith(".tim") and len(data) == ICON_SIZE and data[:8] == ICON_HEAD):
        return False
    clut_bytes, _, _, cw, ch = struct.unpack_from("<IHHHH", data, 8)
    img_bytes, _, _, w, h = struct.unpack_from("<IHHHH", data, 52)
    return (clut_bytes, cw, ch, img_bytes, w, h) == (44, 16, 1, 140, 4, 16)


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
            p = a.repo / rel
            if not (low.endswith(".tim") and p.is_file() and synthetic_icon(rel, p.read_bytes()[:ICON_SIZE + 1])):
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
