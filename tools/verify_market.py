#!/usr/bin/env python3
"""Does the Black Market (tools/gen_market.py) load and fight? Proof mode, plan Task 1.

    proof  fresh sandbox card. After boot: MAPHEAD's buffer and SCRIPT_OFFSET_TABLE are 0x61A8 apart, the table's tail
           holds the row sections at MAPHEAD offset 0x65A8, and row 250's pointer names it. Warp to row 250 (BMHD4): it
           is CURRENT_SCREEN and the game runs on the served MAP and TFS; every placed record is on the map with its
           model loaded and its bones allocated. Logs malloc3's free heap. Confirm by MetalEtemon starts a fight with
           him alone; won (HP poked), back on row 250 in control.
           --rung N must be the rung the staged package was built with (gen_market.py --proof N, then rebuild).
           --roster also ticks the Expanded Roster. --dw15 runs on Digimon World 1.5 (cards in dw15/): the staged
           manifest is then a scratch edition, so only the assets are compared with the package.

    py -3.12 tools/gen_market.py --proof N
    cmake --build build-debug --target psx-runtime      (stages the bundled package)
    py -3.12 -I tools/verify_market.py proof --rung N --seed <card dir> [--port N] [--roster] [--dw15]

The seed is any card dir whose slot 1 holds a Digimon World file. It writes build/mods/state.toml. Verdicts are
guest-memory reads.
"""
import argparse
import json
import os
import re
import shutil
import struct
import sys
import tomllib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dwgame import Dead, Game, Wedge  # noqa: E402
from field_drive import Field, IS_SCRIPT_PAUSED, PARTNER  # noqa: E402

PACKAGE, FEATURE = "dw.newmaps.market", "market"
PKG = lambda pid, fid: '\n[[package]]\nid = "%s"\nversion = "1.0.0"\n\n[[feature]]\npackage_id = "%s"\nid = "%s"\nenabled = true\n' \
    % (pid, pid, fid)
MAPHEAD_SCRIPT_PTR, SCRIPT_OFFSET_PTR = 0x80134FAC, 0x80134FB0   # the buffers boot read MAPHEAD and DG's table into
TABLE_GAP = 0x61A8                                               # MAPHEAD's buffer: the table follows it


class Stop(Exception):
    pass


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("proof",))
    ap.add_argument("--rung", type=int, required=True, help="the CAST_LADDER rung the staged package holds")
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster ticked too")
    ap.add_argument("--dw15", action="store_true", help="on Digimon World 1.5 (a scratch edition staged)")
    ap.add_argument("--build", default=os.path.join(root, "build-debug"))
    ap.add_argument("--port", type=int, default=4460)
    ap.add_argument("--seed", default=os.path.join(root, "saves"))
    a = ap.parse_args()
    out = os.path.join(a.build, "newmap_market")
    cards = os.path.join(out, "cards")
    card_dir = os.path.join(cards, "dw15") if a.dw15 else cards
    os.makedirs(out, exist_ok=True)
    src = os.path.join(root, "mods", "preloaded", "packages", PACKAGE, "1.0.0")
    pkg = os.path.join(a.build, "mods", "bundled", PACKAGE, "1.0.0")
    tags = "".join(" --" + t for t in ("roster", "dw15") if getattr(a, t))
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
            raise Stop(msg)                            # each step stands on the last

    def result():
        print("RESULT market proof --rung %d%s: %s" % (a.rung, tags, "FAIL %s" % fails if fails else "PASS"), flush=True)
        return 1 if fails else 0

    try:
        check(os.path.exists(os.path.join(pkg, "manifest.toml")), "the market package is staged in %s" % pkg)
        staged = (["manifest.toml"] if not a.dw15 else []) + \
            [os.path.join("assets", n) for n in os.listdir(os.path.join(src, "assets"))]
        stale = [n for n in staged if not os.path.exists(os.path.join(pkg, n))
                 or open(os.path.join(src, n), "rb").read() != open(os.path.join(pkg, n), "rb").read()]
        check(not stale, "the staged package is what gen_market.py wrote (stale: %s)" % stale)
        spec = json.load(open(os.path.join(a.build, "newmap", "market", "spec.json")))
        check(spec["rung"] == a.rung, "the package holds rung %d %s (asked for %d)" % (spec["rung"], spec["species"], a.rung))
    except Stop:
        return result()
    inc = {(n, ext): (int(lba), int(size)) for n, ext, lba, size in
           re.findall(r'\{"(\w+)\.(MAP|TFS)", (\d+), (\d+)\}', open(os.path.join(root, "dw_market_files.inc")).read())}
    overlays = {o["file"]: o["offset"] for o in tomllib.load(open(os.path.join(src, "manifest.toml"), "rb"))["overlay"]}
    shutil.rmtree(cards, ignore_errors=True)
    os.makedirs(card_dir)
    for name in ("card1.mcd", "card2.mcd"):
        if os.path.exists(os.path.join(a.seed, name)):
            shutil.copy(os.path.join(a.seed, name), card_dir)
    if not os.path.exists(os.path.join(card_dir, "card1.mcd")):
        print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
        return 2
    with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
        fh.write("format_version = 2\n" + PKG(PACKAGE, FEATURE)
                 + (PKG("dw.vanilla.roster", "roster") if a.roster else "") + (PKG("dw.1_5", "dw15") if a.dw15 else ""))

    g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port,
                    memcard_dir=cards, extra_args=["--headless-opengl"], log_path=os.path.join(out, "proof.log"))
    shot = lambda n: (g.artifact_shot(os.path.join(out, "proof_%s.png" % n)), os.path.join(out, "proof_%s.png" % n))[1]
    f = Field(g, check, shot, a.dw15)
    row, boss = spec["row"], spec["cast"][0]

    def heap(when):
        blocks = f.free_blocks()
        print("HEAP %s: free %d B in %d blocks, largest %d B; partner species %d; rung %d %s, estimate %d B"
              % (when, sum(blocks), len(blocks), max(blocks), f.i32(PARTNER), a.rung, spec["species"], spec["heap_estimate"]),
              flush=True)

    try:
        f.enter()
        g.settle(timeout_frames=1800)
        # the table tail: where boot put MAPHEAD and DG's table, and what the tail holds
        mh, tab = struct.unpack("<2I", g.d.read(MAPHEAD_SCRIPT_PTR, 8))
        check(tab - mh == TABLE_GAP, "SCRIPT_OFFSET_TABLE (%#x) sits right after MAPHEAD's buffer (%#x)" % (tab, mh))
        want = bytes.fromhex(spec["sections"])
        check(g.d.read(mh + spec["section_base"], len(want)) == want,
              "the table's tail holds the row sections at MAPHEAD offset %#x" % spec["section_base"])
        ptrs = g.d.read(mh + 2, 0x464)
        at = next(struct.unpack_from("<H", ptrs, p + 2)[0] for p in range(0, len(ptrs), 4)
                  if struct.unpack_from("<H", ptrs, p)[0] == row)
        check(at == spec["section_at"], "row %d's MAPHEAD pointer names %#x (%#x)" % (row, spec["section_at"], at))
        heap("on the boot screen")
        check(g.map_record(row)["file"] == spec["name"], "row %d holds %s (is %s enabled?)" % (row, spec["name"], PACKAGE))
        try:
            g.warp(row, 0)
        except (Dead, Wedge) as e:
            check(False, "the warp to row %d completed (%s)" % (row, e))
        check(f.wait_for(lambda: f.screen() == row and g.tamer_state == 0, 120), "on row %d (CURRENT_SCREEN %d)" % (row, f.screen()))
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        g.advance(120)
        shot("arrived")
        for ext in ("MAP", "TFS"):
            lba, size = inc.get((spec["name"], ext), (None, None))
            name = "assets/%s.%s" % (spec["name"].lower(), ext.lower())
            check(lba is not None and overlays.get(name) == lba * 2048 and os.path.getsize(os.path.join(src, name)) == size,
                  "%s.%s is served from LBA %s, %s bytes, as the package lays it out" % (spec["name"], ext, lba, size))
        f.loaded_files(spec, os.path.join(src, "assets"), spec["name"].lower())
        for r in spec["cast"]:                         # placed, with its model and its bones (a failed malloc3 leaves NULL)
            n = f.npc(r["slot"])
            check(bool(n) and n["on_map"] == 1 and n["type"] == r["species"] and n["pos"] is not None
                  and f.model(r["species"]) is not None,
                  "slot %d, the %d (%s): placed %s, model k %s" % (r["slot"], r["species"], r["role"], n, f.model(r["species"])))
        heap("on row %d, every model loaded" % row)
        vec = f.calibrate()
        x, z = boss["at"]
        f.talk(vec, (x, 0, z), (x, z - 700))
        got = f.enemies()
        check(got == [boss["slot"]], "the fight is MetalEtemon alone: enemy slots %s" % got)
        heap("in the fight")
        f.win_group([boss["slot"]], boss["bits"], row)
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        check(f.screen() == row and g.tamer_state == 0 and f.gstate() == 0 and f.i32(IS_SCRIPT_PAUSED) == 1,
              "after the win: on row %d, in control" % row)
        heap("after the win")
    except Stop:
        pass
    except (Dead, Wedge, AssertionError, RuntimeError) as e:
        fails.append("%s: %s" % (type(e).__name__, e))
        print("FAIL %s: %s" % (type(e).__name__, e), flush=True)
    finally:
        g.shutdown()
    return result()


if __name__ == "__main__":
    sys.exit(main())
