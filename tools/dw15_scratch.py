#!/usr/bin/env python3
"""A scratch content pack holding one Digimon World 1.5 species, built from the developer's own 1.5 image (a test
helper: verify_dw15.py thin_slice builds it into a per-run temp folder and deletes it after; nothing it writes is ever
committed). It is the thin slice of the 1.5 converter (docs/superpowers/specs/2026-11-26-dw15-converter-design.md A):
a model file drawn with its own skeleton, its moves hitting through effect_type.

  python tools/dw15_scratch.py --out <pack dir> [--type 207] [--no-skeleton] [--dw15 <bin>]

Writes pack dw15scratch into <pack dir>: folder t<type>, and with --no-skeleton also t<type>bare (the same, minus
skeleton). Read from 1.5 (RAM addresses after its entry stub, dw15_image.RELOCATED; files through 1.5's own file
table, never the ISO directory, whose ALLTIM/VBALL/VLALL entries are stale stock copies):
  model.mmd    the file named by the MMD-name table [type], found in the file table by its last path component;
  texture.tim  the ALLTIM copy's row: LBA 165772 + type * 9 sectors, trimmed to the TIM's length;
  skeleton     DIGIMON_SKELETONS [type] ({s8 object, s8 parent} per bone), the bone count from its DIGIMON_DATA row;
  effect_type  the stock key of ORIGINAL_TYPES [type] (i16), named by content_stock_names.inc's rule;
  level, type, special, radius, height, moves: its DIGIMON_DATA row, the regular moves only (no finisher).
Every other required field is packs/dw.test's tester's; name is "T<type>". The image's SHA-256 must be the 1.5 patch's target.
"""
import argparse
import os
import re
import shutil
import struct
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from dw15_image import RELOCATED, Disc, Exe, load_manifests, sha256   # noqa: E402

DW15_BIN = os.path.normpath(os.path.join(ROOT, "..", "dw15-release", "patched", "digimon_world_1_5_test1.bin"))
TESTER = os.path.join(ROOT, "packs", "dw.test", "digimon", "tester", "digimon.toml")
FILE_TABLE = 0x801F1000               # 1.5: {u32 LBA, u32 size, char* path} per file, ended by a zero LBA and size
DIGIMON_DATA, ROW = 0x801F4300, 0x34  # 1.5's DigimonPara rows (include/dw/params.h)
SKELETONS = 0x801209D4                # 1.5: SkeletonBone* per type
MMD_NAMES = 0x80120FD4                # 1.5: char* per type, the MMD's base name
ORIGINAL_TYPES = 0x801225A0           # 1.5: i16 per type
ALLTIM_COPY = 165772                  # 1.5's ALLTIM rows, 9 sectors each, at type * 9
SECTOR = 2048
LEVELS = ["fresh", "in_training", "rookie", "champion", "ultimate"]
ATTRIBUTES = ["data", "vaccine", "virus"]
SPECIALS = ["fire", "battle", "air", "earth", "ice", "mech", "filth"]


def stock_keys():
    """stock:digimon/<name> by id: content_stock_names.inc's names, lowercased, every character outside a-z and 0-9
    made '_', a name taken by a lower id (or empty) given "_<id>" (content_stock.cpp key_names)."""
    inc = open(os.path.join(ROOT, "content", "content_stock_names.inc"), encoding="utf-8").read()
    body = inc[inc.index("STOCK_DIGIMON"):]
    names, out, taken = re.findall(r'^\s*"((?:[^"\\]|\\.)*)",?$', body[:body.index("};")], re.M), [], set()
    for i, n in enumerate(names):
        k = re.sub(r"[^a-z0-9]", "_", n.lower())
        if not k or k in taken:
            k += "_%d" % i
        taken.add(k)
        out.append("stock:digimon/" + k)
    return out


def tim_length(b):
    """A TIM's bytes: the header, its CLUT block when flagged, and the image block."""
    at = 8
    if struct.unpack_from("<I", b, 4)[0] & 8:
        at += struct.unpack_from("<I", b, at)[0]
    return at + struct.unpack_from("<I", b, at)[0]


def toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return '"%s"' % v
    return "[" + ", ".join(toml_value(x) for x in v) + "]"


def file_table(exe):
    """1.5's own file table: {UPPER-CASE last path component: (LBA, size)}, the first entry of a name winning."""
    files, k = {}, 0
    while True:
        lba, size, path = struct.unpack("<3I", exe.at(FILE_TABLE + 12 * k, 12))
        if (lba, size) == (0, 0):
            return files
        files.setdefault(exe.at(path, 64).split(b"\0")[0].decode("ascii").split("\\")[-1].upper(), (lba, size))
        k += 1


def read_species(dw15, t):
    """Species t's digimon.toml fields and files from the 1.5 image."""
    want = load_manifests()["dw.dw15digimon"]["disc_delta"][0]["target_sha256"]
    have = sha256(dw15)
    if have != want:
        raise SystemExit("%s is not the 1.5 image (SHA-256 %s, want %s)" % (dw15, have, want))
    disc = Disc(dw15)
    exe = Exe(disc.file("/SLUS_010.32"), RELOCATED)
    files = file_table(exe)
    word = lambda a: struct.unpack("<I", exe.at(a, 4))[0]
    row = exe.at(DIGIMON_DATA + t * ROW, ROW)
    bones, radius, height, attr, level = struct.unpack_from("<ihhBB", row, 20)
    name = exe.at(word(MMD_NAMES + 4 * t), 16).split(b"\0")[0].decode("ascii").upper() + ".MMD"
    lba, size = files[name]
    mmd = disc.user(lba * SECTOR, size)
    tim = disc.user((ALLTIM_COPY + t * 9) * SECTOR, 9 * SECTOR)
    tim = tim[:tim_length(tim)]
    sk = exe.at(word(SKELETONS + 4 * t), 2 * bones)
    ot = struct.unpack("<h", exe.at(ORIGINAL_TYPES + 2 * t, 2))[0]
    keys = stock_keys()
    if not 0 <= ot < len(keys):
        raise SystemExit("type %d's original type %d is not a stock Digimon" % (t, ot))
    fields = {
        "name": "T%d" % t,
        "level": LEVELS[level - 1],
        "type": ATTRIBUTES[attr - 1],
        "special": [SPECIALS[s] for s in row[30:33] if s != 0xFF],
        "radius": radius,
        "height": height,
        "moves": [m for m in row[35:51] if m != 0xFF and not 0x3A <= m <= 0x70],
        "model": "model.mmd",
        "skeleton": [list(struct.unpack_from("<bb", sk, 2 * i)) for i in range(bones)],
        "effect_type": keys[ot],
        "texture": "texture.tim",
    }
    return fields, {"model.mmd": mmd, "texture.tim": tim}


def digimon_toml(fields):
    """digimon.toml text: the 1.5 fields, then the tester's other required fields (weight and two tables)."""
    tester = tomllib.load(open(TESTER, "rb"))
    lines = ["format = 1", ""] + ["%s = %s" % (k, toml_value(v)) for k, v in fields.items()]
    lines.insert(lines.index("moves = " + toml_value(fields["moves"])), "weight = %d" % tester["weight"])
    for table in ("raise", "training_anims"):
        lines += ["", "[%s]" % table] + ["%s = %s" % (k, toml_value(v)) for k, v in tester[table].items()]
    return "\n".join(lines) + "\n"


def write(path, data):
    with open(path, "wb") as f:
        f.write(data.encode() if isinstance(data, str) else data)


def build(out, t=207, bare=False, dw15=DW15_BIN):
    """Writes the pack into out (emptied first); returns {folder: its fields}."""
    fields, blobs = read_species(dw15, t)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    write(os.path.join(out, "pack.toml"), 'format = 1\nid = "dw15scratch"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    folders = {"t%d" % t: fields}
    if bare:
        folders["t%dbare" % t] = {k: v for k, v in fields.items() if k != "skeleton"}
    for folder, f in folders.items():
        d = os.path.join(out, "digimon", folder)
        os.makedirs(d)
        write(os.path.join(d, "digimon.toml"), digimon_toml(f))
        for n, b in blobs.items():
            write(os.path.join(d, n), b)
    return folders


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True, help="the pack folder to write (emptied first)")
    ap.add_argument("--type", type=int, default=207)
    ap.add_argument("--no-skeleton", action="store_true", help="also write t<type>bare, the same minus skeleton")
    ap.add_argument("--dw15", default=DW15_BIN)
    a = ap.parse_args()
    for folder in build(a.out, a.type, a.no_skeleton, a.dw15):
        print("wrote %s" % os.path.join(a.out, "digimon", folder))
    return 0


if __name__ == "__main__":
    sys.exit(main())
