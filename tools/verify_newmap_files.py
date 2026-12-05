#!/usr/bin/env python3
"""Does the file-by-name hook (dw_newmaps_files.c on lookupFileTable) leave stock behaviour alone?

Regression half: boot the stock game with the glade ticked (the file hook is not in that
plan: the glade is a map folder and serves no new names) and check that map 2 (MAYO03) loads and plays, that the
MAYO03 load binds the glade to a pool row (read from `content map rows`; its MAP_ENTRIES names PK<row>), that the row
loads the glade with its TFS resident, and that talking to the glade boss starts the battle (this guards the table rows
and the glade's own plan, not the hook). Run it before the hook exists and after: both must pass.

    py -3.12 tools/verify_newmap_files.py --seed <card dir> [--port N] [--build DIR]

The new-name route (files and scripts served from MMM.DAT by the lookupFileTable and getScript hooks) is the Abandoned Factory's to prove now:
tools/verify_factory.py walk and walk --wide.

Writes build/mods/state.toml. Verdicts are guest-memory reads.
"""
import argparse
import json
import os
import shutil
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dwgame import Game  # noqa: E402
from dwgame import kept_state  # noqa: E402
from field_drive import Field  # noqa: E402
from verify_content import GLADE_MAP  # noqa: E402
from verify_evoguide import named  # noqa: E402

CURRENT_SCREEN, GAME_STATE, IS_SCRIPT_PAUSED = 0x80134DA8, 0x80134F0A, 0x80134FF4
GENERAL_BUFFER = 0x80010000
TAMER = 0x8015576C
KEY = "dw.glade:map/glade"
POOL = set(range(239, 247)) | {250, 251, 252}
BATTLE = (1, 2, 3)
UP, RIGHT, DOWN, LEFT = 0x0010, 0x0020, 0x0040, 0x0080
STATE = ('format_version = 2\n\n[[package]]\nid = "dw.newmaps"\nversion = "1.0.0"\n\n'
         '[[feature]]\npackage_id = "dw.newmaps"\nid = "glade"\nenabled = true\n')


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", default=os.path.join(root, "build-debug"))
    ap.add_argument("--port", type=int, default=4440)
    ap.add_argument("--seed", default=os.path.join(root, "saves"))
    a = ap.parse_args()
    with kept_state(a.build):
        return _run(a)


def _run(a):
    out = os.path.join(a.build, "newmap_files")
    cards = os.path.join(out, "cards")
    os.makedirs(out, exist_ok=True)
    spec = json.load(open(os.path.join(a.build, "newmap", "spec.json")))
    shutil.rmtree(cards, ignore_errors=True)
    os.makedirs(cards)
    for name in ("card1.mcd", "card2.mcd"):
        if os.path.exists(os.path.join(a.seed, name)):
            shutil.copy(os.path.join(a.seed, name), cards)
    if not os.path.exists(os.path.join(cards, "card1.mcd")):
        print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
        return 2
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        print("this needs an empty packs folder (dw.test's screen holds the glade's MAYO03 slot): %s holds %s"
              % (packs, os.listdir(packs)), file=sys.stderr)
        return 2
    with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
        fh.write(STATE)

    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)

    g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port,
                    memcard_dir=cards, extra_args=["--headless-opengl"],
                    log_path=os.path.join(out, "run.log"))
    i32 = lambda addr: struct.unpack("<i", g.d.read(addr, 4))[0]
    gstate = lambda: struct.unpack("<b", g.d.read(GAME_STATE, 1))[0]
    screen = lambda: g.d.read(CURRENT_SCREEN, 1)[0]

    def wait_for(pred, timeout=30.0):
        end = time.time() + timeout
        while time.time() < end:
            if pred():
                return True
            time.sleep(0.2)
        return False

    def pos(entity):
        ptr = struct.unpack("<I", g.d.read(entity + 4, 4))[0]
        if not 0x80000000 <= ptr < 0x80200000:
            return None
        return struct.unpack("<3i", g.d.read(ptr + 120, 12))

    def plays(row, what):
        f0 = g.d.frame()
        time.sleep(2)
        check(screen() == row and gstate() == 0 and g.d.frame() > f0 + 60, "%s: map %d loaded and plays" % (what, row))

    # walking and talking, as in verify_newmap.py
    def pad(mask):
        g.d.cmd("set_input", layer="host", buttons="0x%04X" % (0xFFFF & ~mask))

    def walk(mask, seconds):
        g.route("%d:%s,4:none" % (seconds * 60, {UP: "up", RIGHT: "right", DOWN: "down", LEFT: "left"}[mask]), poll_s=0.02)

    def calibrate():
        vec = {}
        for d in (RIGHT, LEFT, UP, DOWN):
            p = pos(TAMER); walk(d, 0.35); time.sleep(0.15); q = pos(TAMER)
            vec[d] = (q[0] - p[0], q[2] - p[2])
        return vec

    def near(x, z, r=120):
        p = pos(TAMER)
        return p is not None and abs(p[0] - x) < r and abs(p[2] - z) < r

    def go(target, until, vec, limit=90):
        for _ in range(limit):
            if until():
                return True
            p = pos(TAMER)
            if p is None or g.tamer_state != 0 or gstate() != 0:
                g.route("4:cross,20:none")
                time.sleep(0.3)
                continue
            want = (target[0] - p[0], target[1] - p[2])
            order = sorted(vec, key=lambda d: -(vec[d][0] * want[0] + vec[d][1] * want[1]))[:3]
            for d in order:
                need = 0.35 * (vec[d][0] * want[0] + vec[d][1] * want[1]) / max(1, vec[d][0] ** 2 + vec[d][1] ** 2)
                walk(d, min(0.3, max(0.1, need)) if d == order[0] else 0.3)
                q = pos(TAMER)
                if q is None or until() or abs(q[0] - p[0]) + abs(q[2] - p[2]) > 20:
                    break
        return until()

    def talk_to_boss(vec):
        x, z = spec["boss"]["at"][0], spec["boss"]["at"][2]
        centre = tuple(spec["meadow"][1])
        go(centre, lambda: near(*centre), vec, limit=60)
        check(go((x, z - 700), lambda: near(x, z - 700, r=200), vec, limit=40), "up the path, below the boss %s" % (pos(TAMER),))
        north = max(vec, key=lambda d: vec[d][1])
        pad(north)
        last = None
        for _ in range(30):
            time.sleep(0.15)
            if pos(TAMER) == last:
                break
            last = pos(TAMER)
        pad(0)
        time.sleep(3)
        g.route("6:cross,20:none")
        time.sleep(1)
        check(gstate() == 0 and i32(IS_SCRIPT_PAUSED) != 1, "confirm opens the boss's dialogue")
        end = time.time() + 30
        while time.time() < end and gstate() not in BATTLE:
            g.route("4:cross,20:none")
        check(gstate() in BATTLE, "the battle starts")
        check(wait_for(lambda: gstate() == 2, 30) and wait_for(lambda: gstate() == 1, 30), "the fight is on")

    try:
        Field(g, check).enter()
        g.settle(timeout_frames=1800)
        g.warp(2, 0)
        check(g.map_record(2)["file"] == "MAYO03", "row 2 is MAYO03")
        plays(2, "stock map")
        reply = named(g, "mod_cmd", name="content", args="map rows")["reply"]
        bound = [int(w[1]) for w in (l.split() for l in reply.splitlines()) if len(w) >= 3 and w[0] == "row" and w[2] == KEY]
        row = bound[0] if len(bound) == 1 and bound[0] in POOL else None
        check(row is not None and g.map_record(row)["file"] == "PK%d" % row,
              "the MAYO03 load bound %s to one pool row %s" % (KEY, bound))
        if row is None:
            raise SystemExit("RESULT newmap_files: FAIL %s" % fails)
        g.warp(row, 0)
        plays(row, "glade")
        tfs = open(os.path.join(GLADE_MAP, "screen.tfs"), "rb").read()
        check(g.d.read(GENERAL_BUFFER, 4096) == tfs[:4096], "the glade's TFS is resident")
        talk_to_boss(calibrate())
    finally:
        g.shutdown()
    print("RESULT newmap_files: %s" % ("FAIL %s" % fails if fails else "PASS"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
