#!/usr/bin/env python3
"""Build the Black Market: MetalEtemon's hideout (rows 244-246, 250) and his File City back room (row 251).

Proof mode only, for now (docs/superpowers/plans/2026-11-21-black-market.md, Task 1): row 250, BMHD4, the boss
chamber, as a flat guide (the factory's hall, its camera and grid) with MetalEtemon and the cast of one rung of
CAST_LADDER, reached by a debug warp (no entrance yet). It answers whether his model, the largest any map has loaded,
fits the heap beside goons, and proves where the rows' MAPHEAD sections live:

The five row sections do not fit the MAPHEAD tail, so they go in the unread tail of SCRIPT_OFFSET_TABLE. Boot reads
MAPHEAD.SCN into its 0x61A8 B buffer at 0x801B1D30 and DG.SCN's first 0x2000 B into the table right after it, at
0x801B7ED8 (script_interp.c:2203-2204), and getScriptSection follows a row's u16 offset with no bound (:671-689), so
MAPHEAD offset 0x61A8 + 4k is table entry k. Only getScript reads the table, for ids up to 222 on stock (226 on 1.5);
the getScript hook serves 227 and up, so entries 256-511 (DG.SCN bytes 0x400-0x7FF, stale ASCII and zeros) are never
read. The sections are one guarded DG.SCN patch at file offset 0x400, plus a MAPHEAD row pointer per row.

Files and scripts go in MMM.DAT from sector 1016 (the glade's script is 1015), served by dw_newmaps.c's two hooks from
dw_market_files.inc and dw_market_scripts.inc, which this script writes. No game data goes into the package.

    py -3.12 tools/gen_market.py [--proof RUNG] [--bin disc.bin] [--build build-debug] [--check]

--proof builds rung RUNG of CAST_LADDER (default PROOF_RUNG, the one the ladder decided). It writes the package
mods/preloaded/packages/dw.newmaps.market/1.0.0/ (then update MOD_PAYLOADS in verify_setup_package.py), both .inc files,
and build-debug/newmap/market/spec.json, which verify_market.py reads. --check builds in memory and compares the
manifest, the assets and both .inc files with what is committed.
"""
import argparse
import hashlib
import json
import os
import re
import struct
import sys
import tomllib

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_disc_file import parse_record, read_extent, sector, walk  # noqa: E402
import gen_factory as F  # noqa: E402
import newmap_engine as E  # noqa: E402
from newmap_engine import MAX_FILE, Screen, sectors  # noqa: E402

ROOT = F.ROOT
PACKAGE, FEATURE = "dw.newmaps.market", "market"
ROWS = (244, 245, 246, 250, 251)
NAMES = ("BMHD1", "BMHD2", "BMHD3", "BMHD4", "BMBR1")
SCRIPTS = (232, 233, 234, 235, 236)   # ids getScript serves from MMM.DAT (dw_market_scripts.inc)
FIRST_SECTOR = 1016                   # MMM.DAT: the glade's script is sector 1015
TABLE_AT = F.MH_BUFFER                # SCRIPT_OFFSET_TABLE, as a MAPHEAD offset: right after its 0x61A8 B buffer
SECTION_BASE = TABLE_AT + 4 * 256     # 0x65A8: table entry 256, DG.SCN byte 0x400
TABLE_END = TABLE_AT + 0x2000         # entry 512: the table's end
FIRST_UNREAD_ID = 227                 # getScript asks the table for ids up to 222 (stock), 226 (1.5); the hook the rest
PROOF = 3                             # the proof screen: row 250, BMHD4

# The proof screen's cast, richest first (plan Task 1). Each rung is MetalEtemon (65) and the goons beside him:
# Goburimon (80), Fugamon (89), or the small Goburimon (125, no battle anims) as a stand-in.
CAST_LADDER = [(65, 80, 89), (65, 89, 89), (65, 89), (65, 125), (65,)]
PROOF_RUNG = 2                        # the ladder's pick (docs/GAME.md 3.11): --proof builds it by default, --check compares

# The service's hand-over to dw_market.c (plan, Global Constraints): unsaved pstats.
REQ_PSTAT, RESULT_PSTAT, NAME_PSTAT, PICK_PSTAT = 92, 93, 95, 98   # request (1 open, 2 next page, 3 evolve); open's
                                                                     # result (0 can buy); the page's ids; the pick
PAGE = 2                              # names per box: 4 entries at most (box_size, no speaker), less "More" and
                                      # "Never mind" (docs/GAME.md 4.5); dw_market.c's MARKET_PAGE agrees (asserted)
N_SPECIES = 0xB4                      # a pick's switch covers every id loadMMD takes (species below 0xB4)
BOX_PSTAT, BOX_SIZES = 99, (3, 4, 5, 6)   # box_size's test path in the spike talk, and the boxes it shows

BOSS_AT = F.ARENA                     # the factory's boss spot: open floor, out of reach of spawn 0
GOON_AT = ((-1500, -1000), (1500, -1000))
LINE = "Psst. You. Yeah you."
# Stand-in numbers until Task 5 tunes them: Machinedramon's stats and weights, MetalEtemon's own moves (Sonic Jab,
# Megaton Punch, Buster Dive, finisher Dark Network & Concert Crush). Goons: a Guardromon's stats, their own moves.
METALETEMON = (F.MACHINEDRAMON[0], (0x2E, 0x30, 0x32, 0x3B), F.MACHINEDRAMON[2])
GOON = {80: (F.GUARDROMON[0], (0x2E, 0x2F, 0x30, 0xFF), (35, 35, 30, 0)),     # Spit Fire, Magma Bomb, Sonic Jab
        89: (F.GUARDROMON[0], (0x2E, 0x2F, 0x30, 0xFF), (35, 35, 30, 0))}     # Spit Fire, Magma Bomb, Megaton Punch


def cast(rung):
    """[Rec] of the proof screen for CAST_LADDER rung `rung` (1-based): the boss in slot 0, goons after. Goons take
    autotalk 2 (never fire); species 125 has no battle anims, so it is a worker: it walks and never fights."""
    out = []
    for slot, sp in enumerate(CAST_LADDER[rung - 1]):
        sid = 5 + slot                       # scriptId: stock numbers talk sections 5..12 by slot
        if slot == 0:
            stats, moves, weights = METALETEMON
            words = F.fighter(sp, BOSS_AT, sid, stats, moves, weights, (3400, BOSS_AT[1]), F.RANGE["boss"])
            out.append(F.Rec(sp, slot, sid, "boss", (BOSS_AT[0], 0, BOSS_AT[1]), words))
            continue
        at = GOON_AT[slot - 1]
        if sp == 125:
            words = F.worker(sp, at, (at[0], at[1] + 600), sid)
            out.append(F.Rec(sp, slot, sid, "worker", (at[0], 0, at[1]), words))
        else:
            stats, moves, weights = GOON[sp]
            words = F.fighter(sp, at, sid, stats, moves, weights, (3400 if at[0] > 0 else -3400, at[1]), F.RANGE["regular"])
            out.append(F.Rec(sp, slot, sid, "regular", (at[0], 0, at[1]), words))
    return out


# ---- the proof screen ----------------------------------------------------------
def warps():
    """Slot 0: the arrival (no cell leads back yet); slot 1: where a save will resume, the factory host's gate (no cell
    is 111). Both name Gear Savanna's GIAS09 as a stand-in until Task 3 picks the hideout's host."""
    w = np.zeros((6, 10), np.int16)
    w[4:, :] = -1
    w[:, 0] = F.SPAWN0 + (0x800, F.HOST["row"], F.HOST["save_exit"])
    w[:, 1] = F.HOST["spawn"] + (F.HOST["row"], F.HOST["save_exit"])
    return w


def screen(recs):
    return Screen(name=NAMES[PROOF].lower(), row=ROWS[PROOF], vp=F.VP, vr=F.VR, h=F.H_PROJ, grid=F.GRID, paint=F.PAINT,
                  lights=F.LIGHTS, labels=F.LABELS, ground=F.GROUND, mats=F.MATS, flat=F.FLAT, fg_mats=("machine", "pipe"),
                  painted_props=(), floor=F.floor_fn(None), strips={}, warps=warps(), regions=F.REGIONS,
                  records=[struct.pack("<%dh" % len(r.words), *r.words) for r in recs],
                  albedo=F.albedo_fn([], None), floor_label=F.floor_label_fn([], None), sun=F.SUN)


def built(rung):
    """The proof screen's grid, MAP and TFS (flat guide, no sprites). Every record, its walk and the spawn stand on floor."""
    recs = cast(rung)
    scr, prims = screen(recs), F.hall(None)
    grid, _ = E.collision(scr, prims)
    idx, day = E.quantise(E.guide(scr, prims))
    for x, z in [(r.xyz[0], r.xyz[2]) for r in recs] + [(r.words[42], r.words[44]) for r in recs if r.role == "worker"] \
            + [(F.SPAWN0[0], F.SPAWN0[2]), F.partner_at(F.SPAWN0[0], F.SPAWN0[2], 0x800)]:
        assert grid[F.cell(x, z)] == 0, "BMHD4: (%d, %d) must be floor" % (x, z)
    for r in recs:                            # nothing that fights within reach of the arrival (docs/GAME.md 6)
        assert r.role == "worker" or np.hypot(r.xyz[0] - F.SPAWN0[0], r.xyz[2] - F.SPAWN0[2]) > r.words[8] + 300
    mapb, tfsb = E.build_map(scr, grid), E.build_tfs(scr, idx, [day])
    assert len(mapb) <= MAX_FILE and len(tfsb) <= MAX_FILE
    return dict(recs=recs, scr=scr, map=mapb, tfs=tfsb)


def selection(entries, offsets, cancel):
    """SET_SELECTION (docs/GAME.md 4.5): `10 n`, n offsets, `1A 00`, one row per entry (bytes, or text for dialog_text),
    the end code, `12 00`, then the cancel code Triangle lands on."""
    return (bytes([0x10, len(entries)]) + b"".join(struct.pack("<H", o) for o in offsets) + b"\x1a\x00"
            + E.dialog_text(entries) + b"\x0d\x00\x00\x00\x12\x00" + cancel)


def if_pstat(pstat, cmp, value, to):
    """IF pstat `cmp` value (0 ==, 1 !=): jump to `to` when true (docs/GAME.md 4.5)."""
    return b"\x19\x00" + bytes([0x08 | cmp, 0, pstat, value]) + b"\x10\x00" + struct.pack("<H", to) + b"\x19\x00"


def spike_talk(at, owner):
    """MetalEtemon's spike talk (plan Task 2), for a section at offset `at`: his line, request 1 to dw_market.c (pstat 92
    = 1, then a frame's wait while 92 is not 0), then a box of PAGE names (`07` codes from pstats 95..) and "Never mind",
    under no speaker (owner 0xFF: the name row would take a box row). A pick copies its pstat into 98 through a `18`
    switch on that pstat, the switches sharing one setter per species id, then sets 92 = 3 and ends: dw_market.c
    starts the evolution once the script is over. "Never mind" and Triangle end, and so does any open result but 0
    (pstat 93: an Ultimate, a Sukamon, nothing at the next level; Task 6 gives each its line) and an empty entry (0xFF
    takes the switch's last entry, which ends), so nothing evolves without a species.
    With pstat BOX_PSTAT = 1 (a test pokes it) it shows the box_size boxes instead, see box_test."""
    gate = len(if_pstat(0, 0, 0, 0))
    say = E.say(owner, [LINE, "Pick one. Any one."])
    req = at + gate + len(say)
    loop = req + 4
    sel = loop + 4 + 2 * len(if_pstat(0, 0, 0, 0)) + 2
    rows = [bytes([7, NAME_PSTAT + k]) for k in range(PAGE)] + ["Never mind"]
    end = sel + len(selection(rows, [0] * len(rows), b""))       # the cancel code: FE 00
    sw = [end + 2 + k * (4 + 2 * (N_SPECIES + 1)) for k in range(PAGE)]   # an entry per id, then 0xFF and up: end
    setter = lambda sp: sw[-1] + 4 + 2 * (N_SPECIES + 1) + 8 * sp
    tail = setter(N_SPECIES)
    s = (if_pstat(BOX_PSTAT, 0, 1, tail + 6) + say + bytes([0x1E, 0, REQ_PSTAT, 1]) + b"\x67\x00\x01\x00"
         + if_pstat(REQ_PSTAT, 1, 0, loop) + if_pstat(RESULT_PSTAT, 1, 0, end) + bytes([0x1B, 0xFF])
         + selection(rows, sw + [end], b"\xfe\x00")
         + b"".join(bytes([0x18, NAME_PSTAT + k]) + struct.pack("<H%dH" % (N_SPECIES + 1), N_SPECIES + 1,
                                                                *map(setter, range(N_SPECIES)), end) for k in range(PAGE))
         + b"".join(bytes([0x1E, 0, PICK_PSTAT, sp, 0x16, 0]) + struct.pack("<H", tail) for sp in range(N_SPECIES))
         + bytes([0x1E, 0, REQ_PSTAT, 3, 0xFE, 0]))
    assert len(s) == tail + 6 - at and s[end - at:end - at + 2] == b"\xfe\x00" and s[sw[0] - at] == 0x18
    return s + box_test(tail + 6, owner)


def box_test(at, owner):
    """box_size (plan Task 2), for offset `at`: boxes of 3, 4, 5 and 6 entries, first under no speaker (0xFF), then under
    `owner`, whose name takes the box's first row. Entry k of a box of n writes k into pstat 60 + n (no speaker) or
    70 + n (named), then the next box follows; Triangle goes to the next box too. A spike-only test path: Task 5 replaces
    this talk."""
    out = b""
    for who, base in ((0xFF, 60), (owner, 70)):
        for n in BOX_SIZES:
            sel_at = at + len(out) + 2
            rows = ["Entry %d" % (k + 1) for k in range(n)]
            nxt_len = len(selection(rows, [0] * n, b"\x16\x00\x00\x00"))
            picks = [sel_at + nxt_len + 8 * k for k in range(n)]
            nxt = picks[-1] + 8
            out += (bytes([0x1B, who]) + selection(rows, picks, b"\x16\x00" + struct.pack("<H", nxt))
                    + b"".join(bytes([0x1E, 0, base + n, k, 0x16, 0]) + struct.pack("<H", nxt) for k in range(n)))
            assert at + len(out) == nxt
    return out + b"\xfe\x00"


def dg_script(rung):
    """BMHD4's DG script: the arrival clears 0xFA (a fled predefined fight leaves it set) and MetalEtemon's talk section,
    the service spike (spike_talk). His fight is Task 5's."""
    boss = cast(rung)[0]
    head = 2 + 4 * 2 + 2
    body = F.ARRIVAL
    table = struct.pack("<HHHH", 0xFE, head, boss.script_id, head + len(body))
    body += spike_talk(head + len(body), boss.script_id)
    s = struct.pack("<H", head) + table + b"\xff\xff" + body
    assert len(s) <= 0x4000
    return s


def row_sections(rung):
    """{row: its MAPHEAD section}: bind the script, pstat 0xF5 = F.BGM_PSTAT and FACT01's music (stand-in), load each
    species, place each record (autotalk 0 for the boss, 2 for the rest). Proof mode: row 250 only. No section jumps, so the
    bytes do not depend on where they land."""
    recs = cast(rung)
    s = (bytes([0xFB, 0]) + struct.pack("<HH", SCRIPTS[PROOF], ROWS[PROOF]) + bytes([0x1E, 0, 0xF5, F.BGM_PSTAT, 0x5D, F.BGM])
         + b"".join(bytes([0x46, sp]) for sp in dict.fromkeys(r.species for r in recs))
         + b"".join(bytes([0x47, r.species, r.slot, 0 if r.role == "boss" else 2]) for r in recs) + b"\xfe\x00")
    return {ROWS[PROOF]: s}


def mh_sections(base, rung=PROOF_RUNG):
    """The row sections back to back from MAPHEAD offset `base` (SECTION_BASE: table entry 256)."""
    return b"".join(row_sections(rung).values())


def section_offsets(base, rung=PROOF_RUNG):
    """{row: MAPHEAD offset of its section}, as mh_sections lays them out."""
    out = {}
    for row, s in row_sections(rung).items():
        out[row] = base
        base += len(s)
    return out


def layout(rung):
    """[(name, MMM.DAT sector, bytes)] from FIRST_SECTOR, sector-aligned: the MAP/TFS pairs, then the scripts."""
    b, out, at = built(rung), [], FIRST_SECTOR
    for name, blob in (("BMHD4.MAP", b["map"]), ("BMHD4.TFS", b["tfs"]), ("BMHD4.DG", dg_script(rung))):
        out.append((name, at, blob))
        at += sectors(blob)
    assert at <= F.MMM_SECTORS
    return out


# ---- package -----------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proof", type=int, default=PROOF_RUNG, choices=range(1, len(CAST_LADDER) + 1),
                    help="the CAST_LADDER rung on row 250")
    ap.add_argument("--bin", default=os.path.join(ROOT, "disc", "Digimon World (USA).bin"))
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--check", action="store_true", help="build in memory and compare with the committed package")
    a = ap.parse_args()
    rung = PROOF_RUNG if a.check else a.proof

    f = open(a.bin, "rb")
    listing = []
    rr = parse_record(sector(f, 16)[156:190])
    walk(f, rr["lba"], rr["size"], "", listing)
    files = {os.path.basename(n): (lba, size) for n, lba, size in listing}
    rd = lambda n: read_extent(f, *files[n])
    hexs = lambda b: " ".join("%02x" % x for x in b)
    exe = rd("SLUS_010.32")
    ram = lambda addr: addr - struct.unpack_from("<I", exe, 0x18)[0] + 0x800      # PS-X EXE: text at 0x800
    cstr = lambda addr: exe[ram(addr):exe.index(b"\0", ram(addr))].decode("ascii")

    # names: in neither the file table nor the ISO directory, so the hook only ever serves our own
    table, k = set(), 0
    while struct.unpack_from("<2I", exe, ram(F.FILE_OFFSET_TABLE) + 12 * k) != (0, 0):
        table.add(cstr(struct.unpack_from("<I", exe, ram(F.FILE_OFFSET_TABLE) + 12 * k + 8)[0]).split("\\")[-1])
        k += 1
    assert "MGEN17.MAP" in table and len(table) > 800, "FILE_OFFSET_TABLE not read"
    for n in NAMES:
        for ext in ("MAP", "TFS", "DG"):
            assert "%s.%s" % (n, ext) not in table and "%s.%s" % (n, ext) not in files, "%s.%s is on the disc" % (n, ext)
    lay = layout(rung)
    page = re.search(r"#define MARKET_PAGE (\d+)", open(os.path.join(ROOT, "dw_market.c"), encoding="utf-8").read())
    assert page and int(page.group(1)) == PAGE, "dw_market.c's MARKET_PAGE must equal PAGE (%d)" % PAGE
    assert files["MMM.DAT"] == (F.MMM_LBA, F.MMM_SECTORS * 2048)
    for s in range(FIRST_SECTOR, lay[-1][1] + sectors(lay[-1][2])):
        assert not any(sector(f, F.MMM_LBA + s)), "MMM.DAT sector %d is not zero" % s
    # rows: empty in MAP_ENTRIES, the stock filler in MAPHEAD
    mh, mh_base = rd("MAPHEAD.SCN"), files["MAPHEAD.SCN"][0] * 2048
    ptr, p = {}, 2
    while struct.unpack_from("<H", mh, p)[0] != 0xFFFF:
        ptr[struct.unpack_from("<H", mh, p)[0]] = p
        p += 4
    for row in ROWS:
        assert not any(exe[ram(F.MAP_ENTRIES + row * 16):][:16]), "MAP_ENTRIES row %d is not stock zeros" % row
        o = struct.unpack_from("<H", mh, ptr[row] + 2)[0]
        assert mh[o:o + 4] == F.STOCK_FILLER, "row %d's MAPHEAD section is not the stock filler" % row
    assert exe[ram(F.MAP_ENTRIES + F.LOADING_ROW * 16) + 15] == F.LOADING_NAME, "Gear Savanna's loadingName moved"
    o = struct.unpack_from("<H", mh, ptr[F.BGM_ROW] + 2)[0]
    assert mh[o + 6:o + 12] == bytes([0x1E, 0, 0xF5, F.BGM_PSTAT, 0x5D, F.BGM]), "row %d's music moved" % F.BGM_ROW
    # script ids: past every id DG.SCN's table holds, and not the factory's or the glade's
    dg, dg_base = rd("DG.SCN"), files["DG.SCN"][0] * 2048
    assert struct.unpack_from("<I", dg, 222 * 4)[0] == len(dg) and min(SCRIPTS) > max(F.SCRIPTS + (F.GLADE_SCRIPT,))
    # the sections: in the table's unread tail, every offset a u16, and no entry from FIRST_UNREAD_ID up is a real offset
    sections, at = mh_sections(SECTION_BASE, rung), section_offsets(SECTION_BASE, rung)
    assert SECTION_BASE + len(sections) <= TABLE_END and TABLE_END - 1 <= 0xFFFF, "the sections must fit before entry 512"
    entries = struct.unpack_from("<512I", dg)
    assert not [k for k in range(FIRST_UNREAD_ID, 512) if 0 < entries[k] <= len(dg)], "a table entry >= 227 is a real offset"
    tail = dg[SECTION_BASE - TABLE_AT:][:len(sections)]
    # the cast: species that can fight, moves they can use; the heap is what the ladder measures, so not judged here
    from dw_tables import Disc
    heap = F.check_cast(Disc(a.bin), {ROWS[PROOF]: cast(rung)}, budget=None)[ROWS[PROOF]]
    print("rung %d %s: heap estimate %d B (factory rule %d, heap 197,520)" % (rung, CAST_LADDER[rung - 1], heap, F.HEAP_BUDGET))
    h = hashlib.sha256()
    f.seek(0)
    for block in iter(lambda: f.read(1 << 22), b""):
        h.update(block)
    disc_sha = h.hexdigest()
    gm = tomllib.load(open(os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps", "1.0.0", "manifest.toml"), "rb"))
    assert disc_sha == gm["target"][0]["disc_sha256"], "the disc differs from the glade's"

    pkg = os.path.join(ROOT, "mods", "preloaded", "packages", PACKAGE, "1.0.0")
    assets = {name.lower(): blob for name, _, blob in lay}
    out = ["# The Black Market. Generated by tools/gen_market.py: regenerate rather than hand-editing, so every guard stays",
           "# byte-exact. assets/ is this port's own maps and scripts (no game art or data); regenerating means updating",
           "# MOD_PAYLOADS in tools/verify_setup_package.py.",
           "# Proof mode (rung %d of CAST_LADDER): row 250 only, reached by a debug warp." % rung,
           "format_version = 13", 'id = "%s"' % PACKAGE, 'version = "1.0.0"', 'name = "New Maps: Black Market"',
           'author = "DigimonWorldRecomp"',
           'description = "MetalEtemon\'s hideout and his File City back room, built from this port\'s own art and '
           'collision. No game data is in this package."',
           'resolver = "declarative"', 'save_compatibility = "isolated"', "",
           "[[target]]", 'game_id = "SLUS-01032"', 'disc_sha256 = "%s"' % disc_sha, "",
           "[[feature]]", 'id = "%s"' % FEATURE, 'name = "Black Market"',
           'description = "MetalEtemon\'s hideout. Work in progress: not reachable yet. Needs the exact disc image '
           'listed in DISC.md."',
           'group = "New maps"', "default_enabled = false", 'conflicts = ["dw.1_5/dw15"]', "",
           "# dw_newmaps.c: serves the screens' file names (dw_market_files.inc) to the game's file lookup and their",
           "# scripts (dw_market_scripts.inc) to getScript.",
           "[[plugin]]", 'feature = "%s"' % FEATURE, 'id = "%s"' % PACKAGE, ""]
    for name, s, blob in lay:
        out += ["# %s at MMM.DAT sector %d (LBA %d)" % (name, s, F.MMM_LBA + s), "[[overlay]]", 'feature = "%s"' % FEATURE,
                'target = "disc_user"', "offset = %d" % ((F.MMM_LBA + s) * 2048), 'file = "assets/%s"' % name.lower(),
                'sha256 = "%s"' % hashlib.sha256(blob).hexdigest(), ""]
    patch = lambda target, where, old, new: ('target = "%s"\n%s = %s\nexpected = "%s"\nreplace = "%s"'
                                             % (target, "address" if target == "main_exe" else "offset",
                                                ("0x%08X" if target == "main_exe" else "%d") % where, hexs(old), hexs(new)))
    entry = NAMES[PROOF].encode().ljust(10, b"\0") + bytes([0, 0, F.FLAGS, 0, 0, F.LOADING_NAME])
    patches = [("MAP_ENTRIES[%d] = %s" % (ROWS[PROOF], NAMES[PROOF]),
                patch("main_exe", F.MAP_ENTRIES + ROWS[PROOF] * 16, bytes(16), entry)),
               ("MAPHEAD sections in SCRIPT_OFFSET_TABLE entries 256+ (DG.SCN 0x%x, MAPHEAD offset 0x%x)"
                % (SECTION_BASE - TABLE_AT, SECTION_BASE),
                patch("disc_user", dg_base + SECTION_BASE - TABLE_AT, tail, sections))]
    for row, o in at.items():
        patches.append(("MAPHEAD section %d -> 0x%x" % (row, o),
                        patch("disc_user", mh_base + ptr[row] + 2, mh[ptr[row] + 2:ptr[row] + 4], struct.pack("<H", o))))
    for why, body in patches:
        out += ["# " + why, "[[patch]]", 'feature = "%s"' % FEATURE, body, ""]
    manifest = "\n".join(out)
    inc = "".join('{"%s", %d, %d},\n' % (name, F.MMM_LBA + s, len(blob)) for name, s, blob in lay if not name.endswith(".DG"))
    scripts_inc = "".join("{%d, %d, %d},\n" % (SCRIPTS[NAMES.index(name[:-3])], F.MMM_LBA + s, sectors(blob) * 2048)
                          for name, s, blob in lay if name.endswith(".DG"))
    paths = {os.path.join(pkg, "manifest.toml"): manifest, os.path.join(ROOT, "dw_market_files.inc"): inc,
             os.path.join(ROOT, "dw_market_scripts.inc"): scripts_inc}
    if a.check:
        bad = [n for n, blob in assets.items() if not os.path.exists(os.path.join(pkg, "assets", n))
               or open(os.path.join(pkg, "assets", n), "rb").read() != blob]
        bad += [os.path.basename(p) for p, text in paths.items()
                if not os.path.exists(p) or open(p, encoding="utf-8").read().replace("\r\n", "\n") != text]
        if bad:
            print("DIFFERS: %s" % ", ".join(bad))
            return 1
        print("market package and both .inc files identical to the committed ones")
        return 0
    os.makedirs(os.path.join(pkg, "assets"), exist_ok=True)
    for n in os.listdir(os.path.join(pkg, "assets")):
        if n not in assets:
            os.remove(os.path.join(pkg, "assets", n))
    for name, blob in assets.items():
        open(os.path.join(pkg, "assets", name), "wb").write(blob)
    for p, text in paths.items():
        with open(p, "w", newline="\n") as fh:
            fh.write(text)
    # the test's spec: the rung, the cast, the camera, the section bytes the table tail must hold
    b = built(rung)
    out_dir = os.path.join(a.build, "newmap", "market")
    os.makedirs(out_dir, exist_ok=True)
    spec = dict(rung=rung, species=list(CAST_LADDER[rung - 1]), row=ROWS[PROOF], name=NAMES[PROOF], heap_estimate=heap,
                section_base=SECTION_BASE, sections=sections.hex(), section_at=at[ROWS[PROOF]],
                page=PAGE, req_pstat=REQ_PSTAT, name_pstat=NAME_PSTAT, pick_pstat=PICK_PSTAT, box_pstat=BOX_PSTAT,
                box_sizes=list(BOX_SIZES),
                camera=dict(vp=F.VP.tolist(), vr=F.VR.tolist(), h=F.H_PROJ, gw=F.GRID[0], gh=F.GRID[1]),
                spawn=list(F.SPAWN0),
                cast=[dict(species=r.species, slot=r.slot, script=r.script_id, role=r.role, at=[r.xyz[0], r.xyz[2]],
                           hp=r.words[11], bits=r.words[19], record=list(r.words)) for r in b["recs"]])
    with open(os.path.join(out_dir, "spec.json"), "w") as fh:
        json.dump(spec, fh, indent=1)
    print("wrote %s, dw_market_files.inc, dw_market_scripts.inc and %s" % (pkg, os.path.join(out_dir, "spec.json")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
