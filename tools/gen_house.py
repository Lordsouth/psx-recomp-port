#!/usr/bin/env python3
"""Generate the dw.house package: Jijimon's house runs its stock talks through scripts this port serves (Part 5,
docs/superpowers/specs/2026-12-01-house-guide-transport-design.md).

Each house row's MAPHEAD section starts `FB 00 <script u16> <row u16>` (docs/GAME.md 4.3). The package patches that
script operand to an id the dw.house plugin serves (dw_house.cpp): a trampoline script whose every stock section is a
JUMP_TO_FILE to the same section of the stock script, plus the house's own sections. The stock section lists are read
from the disc here and written to dw_house_sections.inc, so the plugin serves exactly the stock sections.

  python tools/gen_house.py [--disc <stock .bin>] [--check]

--check builds in memory and compares the manifest and the .inc with what is committed.
"""
import argparse
import os
import struct
import sys
import tomllib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dw_tables import Disc  # noqa: E402
from extract_disc_file import sector  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PACKAGE, FEATURE = "dw.house", "house"
# row: (stock script, served id). 218 the small house (ROOM08), 205 the grown house's front (ROOM10), 206 its back
# (ROOM11); the town door picks 205 once trigger 220 or 214 is set or prosperity reaches 50 (script 162 section 0x34).
ROWS = {218: (178, 237), 205: (165, 238), 206: (166, 239)}
DISC = os.path.join(ROOT, "disc", "Digimon World (USA).bin")
# MAPHEAD section 0x4E3, the flight's goodbye routine 10 runs (script_menu.c:987-1045): stock body 1B 05 (Birdramon),
# "Hold on tight!", 58 F7 (TELEPORT 247), FE 00. Its table entry is repointed to a body in MAPHEAD's tail, past the
# glade (0x6070) and the factory (0x6084-0x6119): pstat 254 == 9 (Biyomon's talk sets it) says her goodbye and
# teleports alike; any other value jumps to the stock body, so Birdramon's own flights are unchanged.
FLIGHT_SECTION, STOCK_BODY, TAIL = 0x4E3, 0x603E, 0x611A
MH_BUFFER = 0x61A8                    # MAPHEAD_SCRIPT_BUFFER's size: a body must end inside it


def sections(script):
    """A script's section ids, in table order (u16 first-body offset, then {u16 section, u16 offset}, 0xFFFF)."""
    out, o = [], 2
    while True:
        s = struct.unpack_from("<H", script, o)[0]
        if s == 0xFFFF:
            return out
        out.append(s)
        o += 4


def maphead_rows(mh):
    """{section: offset} of MAPHEAD's table."""
    out, o = {}, 2
    while True:
        s, off = struct.unpack_from("<HH", mh, o)
        if s == 0xFFFF:
            return out
        out[s] = off
        o += 4


def wide(t):
    """Fullwidth Shift-JIS for the font's glyphs (docs/GAME.md 4.9), as dw_house.cpp writes text."""
    m = {" ": 0x8140, ".": 0x8142, ",": 0x8143, "!": 0x8149, "'": 0x8175, "?": 0x8148}
    return b"".join(struct.pack(">H", 0x8260 + ord(c) - 65 if "A" <= c <= "Z" else 0x8281 + ord(c) - 97
                                if "a" <= c <= "z" else m[c]) for c in t)


def flight_body(at):
    """The repointed 0x4E3 at MAPHEAD offset `at`: IF pstat 254 == 9 jump to hers, else JUMP_TO the stock body."""
    hers = at + 12 + 4
    return (b"\x19\x00\x08\x00\xfe\x09\x10\x00" + struct.pack("<H", hers) + b"\x19\x00" + b"\x16\x00"
            + struct.pack("<H", STOCK_BODY) + b"\x1b\x09\x1a\x00" + wide("Off we go!") + b"\x0d\x00\x00\x00"
            + b"\x58\xf7\xfe\x00")


def hexs(b):
    return " ".join("%02X" % x for x in b)


def build(disc):
    d = Disc(disc)
    mh, dg = d.read("MAPHEAD.SCN"), d.read("DG.SCN")
    mh_base = d.files["MAPHEAD.SCN"][0] * 2048
    table = struct.unpack_from("<512I", dg, 0)
    rows = maphead_rows(mh)
    patches, inc = [], []
    for row, (script, served) in sorted(ROWS.items()):
        o = rows[row]
        op, pad, sid, rid = struct.unpack_from("<BBHH", mh, o)
        assert (op, pad, sid, rid) == (0xFB, 0, script, row), "row %d's section must start FB 00 %d %d" % (row, script, row)
        patches.append(("row %d (MAPHEAD offset 0x%x): script %d -> %d, served by dw_house.cpp" % (row, o, script, served),
                        'target = "disc_user"\noffset = %d\nexpected = "%s"\nreplace = "%s"'
                        % (mh_base + o + 2, hexs(struct.pack("<H", script)), hexs(struct.pack("<H", served)))))
        secs = sections(dg[table[script]:table[script + 1]])
        assert len(secs) < 32 and 0xFE in secs, "script %d: %s" % (script, secs)
        inc.append("{%d, %d, %d, %d, {%s}},  /* row %d */" % (row, script, served, len(secs),
                                                            ", ".join("0x%X" % s for s in secs), row))
    # the flight's goodbye: the stock entry and body as expected, the tail free on the disc
    mh_lba = d.files["MAPHEAD.SCN"][0]
    entry = next(2 + 4 * k for k in range(400) if struct.unpack_from("<H", mh, 2 + 4 * k)[0] == FLIGHT_SECTION)
    assert struct.unpack_from("<H", mh, entry + 2)[0] == STOCK_BODY, "0x4E3 must point at 0x%x" % STOCK_BODY
    assert mh[STOCK_BODY:STOCK_BODY + 2] == b"\x1b\x05" and mh[STOCK_BODY + 0x24:STOCK_BODY + 0x28] == b"\x58\xf7\xfe\x00", \
        "0x4E3's stock body: Birdramon's goodbye, TELEPORT 247, END"
    body = flight_body(TAIL)
    assert TAIL + len(body) <= MH_BUFFER and len(mh) <= TAIL
    raw = b"".join(sector(d.f, mh_lba + k) for k in range((TAIL + len(body)) // 2048 + 1))   # through the body's end
    assert not any(raw[TAIL:TAIL + len(body)]), "the MAPHEAD tail at 0x%x must be zero on the disc" % TAIL
    patches.append(("MAPHEAD section 0x4E3's table entry (0x%x): 0x%x -> 0x%x (Biyomon's flight goodbye)"
                    % (entry, STOCK_BODY, TAIL),
                    'target = "disc_user"\noffset = %d\nexpected = "%s"\nreplace = "%s"'
                    % (mh_base + entry + 2, hexs(struct.pack("<H", STOCK_BODY)), hexs(struct.pack("<H", TAIL)))))
    patches.append(("MAPHEAD 0x%x: the repointed 0x4E3 (%d B)" % (TAIL, len(body)),
                    'target = "disc_user"\noffset = %d\nexpected = "%s"\nreplace = "%s"'
                    % (mh_base + TAIL, hexs(bytes(len(body))), hexs(body))))
    out = ["# Jijimon's house: the guide and Biyomon (Part 5). Generated by tools/gen_house.py: regenerate rather than",
           "# hand-editing, so every guard stays byte-exact. No game data: three script ids and a flight goodbye of our own.",
           "format_version = 13", 'id = "%s"' % PACKAGE, 'version = "1.0.0"', 'name = "Jijimon\'s House"',
           'author = "DigimonWorldRecomp"',
           'description = "A guide in Jijimon\'s house who tells how your partner can evolve, and Biyomon, who flies and '
           'sails you around once Birdramon and Whamon have joined the city."',
           'resolver = "declarative"', 'save_compatibility = "shared"', "", "[[target]]", 'game_id = "SLUS-01032"',
           'disc_sha256 = "%s"' % disc_sha(), "", "[[feature]]", 'id = "%s"' % FEATURE, 'name = "Jijimon\'s House"',
           'description = "Botamon\'s spot holds a guide who tells how your partner can evolve, worked out from its '
           'stats and care right now (a pack Digimon marked guide takes his place); Biyomon offers Birdramon\'s flights and '
           'Whamon\'s trips once they have joined the city. Talks run through scripts this port serves; every stock '
           'talk is unchanged."',
           'group = "Content"', "default_enabled = true", 'conflicts = ["dw.1_5/dw15"]', "",
           "# dw_house.cpp: serves the house rows' scripts (237-239) and the guide's advice (240) to getScript.",
           "[[plugin]]", 'feature = "%s"' % FEATURE, 'id = "%s"' % PACKAGE, ""]
    for why, body in patches:
        out += ["# " + why, "[[patch]]", 'feature = "%s"' % FEATURE, body, ""]
    head = ("/* The house rows' stock scripts and their section ids, read from the disc by tools/gen_house.py. Do not "
            "edit.\n * {row, stock script, served id, section count, {sections}} */\n")
    return "\n".join(out), head + "\n".join(inc) + "\n"


def disc_sha():
    m = tomllib.load(open(os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps", "1.0.0", "manifest.toml"), "rb"))
    return m["target"][0]["disc_sha256"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--disc", default=DISC)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    manifest, inc = build(a.disc)
    paths = {os.path.join(ROOT, "mods", "preloaded", "packages", PACKAGE, "1.0.0", "manifest.toml"): manifest,
             os.path.join(ROOT, "dw_house_sections.inc"): inc}
    if a.check:
        bad = [os.path.basename(p) for p, t in paths.items()
               if not os.path.exists(p) or open(p, encoding="utf-8").read().replace("\r\n", "\n") != t]
        print("DIFFERS: " + ", ".join(bad) if bad else "dw.house manifest and dw_house_sections.inc identical")
        return 1 if bad else 0
    for p, t in paths.items():
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", newline="\n") as fh:
            fh.write(t)
    print("wrote " + ", ".join(os.path.relpath(p, ROOT) for p in paths))
    return 0


if __name__ == "__main__":
    sys.exit(main())
