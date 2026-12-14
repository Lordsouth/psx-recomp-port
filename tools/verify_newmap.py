#!/usr/bin/env python3
"""Does the Hidden Glade, the folder dw.glade (docs/CONTENT.md "Maps") the `glade` feature loads as a pack, behave
like a real map?

The glade plays on whichever pool row the MAYO03 load binds it to (content/content_maps.h): every mode reads that row
from `content map rows` once the host has loaded, never a fixed one. No pack is installed in mods/packs (dw.test's
screen holds the same MAYO03 slot 4).

    run1  fresh sandbox card: walk through the entrance onto the glade's row, prove our files are what the game loaded,
          walk the meadow, try to wade into the pond, stand behind a bush, save with Save Anywhere (the card names the
          host, the record the glade), walk back out
    run2  relaunch on run1's card: Continue puts the tamer back on the glade where he saved (the record); walk out,
          back in and out, then save next door, where previousScreen and the exit would name the new map
    off   the mod OFF, on the stock game: Continue from run1's card
          (--card glade) or run2's (--card host) loads and plays. No card may ever
          depend on the mod
    fight fresh sandbox card: the secret fight, won, fled and lost for real.
          HP is poked so the outcome is the one under test: the numbers are not
          judged here. --wide does it at 21:9 with the Expanded Roster on.
          --brains N checks Battle End Freeze Fix on the win (docs/GAME.md 12.1)
    reward fresh sandbox card, HP poked as fight does: the boss's one-time reward (gen_newmap.py HAUL and its Tech
          Disk, 9 kinds; docs/GAME.md 6.2), the paid boxes found in the script the glade was served. A first
          win with a full bag takes nothing and leaves the flag clear; the next win
          with room pays (bag read from guest memory, flag set, paid box in the script that ran); the one after
          pays nothing. Saves on the glade and keeps that card: `off --card reward` loads it on the stock game
          with the flag and the items still on it
    --with-factory also ticks the Abandoned Factory, so both new maps are on
    measure a real fight: the partner evolved and set to --stats, then nothing
          poked but --heal. Presses only the finisher button. Prints how it went, judges nothing

    py -3.12 tools/gen_newmap.py
    cmake --build build-debug --target psx-runtime     (stages the bundled package and its folder)
    py -3.12 tools/verify_newmap.py run1 --seed <card dir>
    py -3.12 tools/verify_newmap.py run2
    py -3.12 tools/verify_newmap.py off --card glade
    py -3.12 tools/verify_newmap.py off --card host
    py -3.12 tools/verify_newmap.py fight --seed <card dir> [--wide]
    py -3.12 tools/verify_newmap.py reward --seed <card dir>
    py -3.12 tools/verify_newmap.py off --card reward
(--map glade, the only map, is still accepted.)

The seed is any card dir whose slot 1 holds a Digimon World file; a never-saved
New Game file plays Jijimon's intro first, which this drives through. It writes
build/mods/state.toml. Verdicts are guest-memory, VRAM and memory-card reads.
The glade's screenshot comparison is printed as a MEASURE line for a human:
screenshots are evidence here, never the verdict.
"""
import argparse
import json
import os
import re
import shutil
import struct
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dwgame import Game  # noqa: E402
from dwgame import kept_state  # noqa: E402
import newmap_engine as E  # noqa: E402
from gen_newmap import (BITS, FULL_LINES, HAUL, PURSE_LINES, REWARD_TRIGGER, SCRATCH_PSTAT,  # noqa: E402
                        STACK_LINES)
from verify_evoguide import named  # noqa: E402
from verify_content import bound_value, newest_entry  # noqa: E402
from field_drive import (  # noqa: E402
    Field, UP, TAMER, NPC0, CAMERA, IS_SCRIPT_PAUSED, PREVIOUS_SCREEN, CURRENT_EXIT, NPC_ON_MAP,
    NPC_STATS, PARTNER_STATS, HOUR, CURRENT_FRAME, MONEY, TRIGGER_BASE)


ITEM_PARA = 0x801269DC                            # the item table, 32 B each, the name first
MAP_SCRIPT_BUFFER = 0x801B9ED8                    # the screen's served script, 0x4000 B (docs/GAME.md 4.1)
# Part 9 Phase C Task 4: the haul's Tech Disk, a dw.moves item (literals, so a generator change shows here); its bag
# value is the session's binding, read from the game log
DISK, DISK_NAME = "dw.moves:item/bramble_snare_disk", "Bramble Disk"
ROW_122 = 122                                     # a stock map next door in the table, run to see the glade left it alone (TUNN07_2)
STATE = ('format_version = 2\n\n[[package]]\nid = "%s"\nversion = "1.0.0"\n\n'
         '[[package]]\nid = "dw.vanilla.qol"\nversion = "1.0.0"\n\n'
         '[[feature]]\npackage_id = "%s"\nid = "%s"\nenabled = true\n\n'
         '[[feature]]\npackage_id = "dw.vanilla.qol"\nid = "save-anywhere"\nenabled = true\n')
WIDE = ('\n[[package]]\nid = "psx.enhancement.widescreen"\nversion = "1.0.0"\n\n'
        '[[package]]\nid = "dw.vanilla.roster"\nversion = "1.0.0"\n\n'
        '[[feature]]\npackage_id = "psx.enhancement.widescreen"\nid = "widescreen"\nenabled = true\n'
        '[feature.values]\naspect = "21:9"\n\n'
        '[[feature]]\npackage_id = "dw.vanilla.roster"\nid = "roster"\nenabled = true\n')
NO_END_FIX = '\n[[feature]]\npackage_id = "dw.vanilla.qol"\nid = "end-box-fix"\nenabled = false\n'
DROPS = ('\n[[package]]\nid = "dw.vanilla.trainer"\nversion = "1.0.0"\n\n'
         '[[feature]]\npackage_id = "dw.vanilla.trainer"\nid = "guaranteed-drops"\nenabled = true\n')
FACTORY = ('\n[[package]]\nid = "dw.newmaps.factory"\nversion = "1.0.0"\n\n'
           '[[feature]]\npackage_id = "dw.newmaps.factory"\nid = "factory"\nenabled = true\n')
MAPS = {"glade": dict(package="dw.newmaps", feature="glade")}
KEY = "dw.glade:map/glade"                        # the folder's map key (glade-pack/maps/glade)
POOL = list(range(239, 247)) + [250, 251, 252]    # the rows a pack screen binds (content/content_maps.h)
PACK = ("pack.toml", "maps/glade/map.toml", "maps/glade/screen.map", "maps/glade/screen.tfs", "maps/glade/script.txt")


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("run1", "run2", "off", "fight", "measure", "reward"))
    ap.add_argument("--stats", default="5500,5000,600,600,450,450", help="measure: partner HP, MP, off, def, speed, brains")
    ap.add_argument("--heal", type=int, default=0, help="measure: stand-in for N recovery items, +5000 HP each below 2500")
    ap.add_argument("--brains", type=int, help="fight: the partner's Brains going in, so the win's gain crosses a threshold")
    ap.add_argument("--no-end-fix", action="store_true", help="fight: with Battle End Freeze Fix off, so --brains freezes as stock does")
    ap.add_argument("--drops", action="store_true", help="fight: with Guaranteed Drops on, so the box has a drop message first")
    ap.add_argument("--wide", action="store_true", help="fight: at 21:9, with the Expanded Roster on")
    ap.add_argument("--with-factory", action="store_true", help="the Abandoned Factory ticked too")
    ap.add_argument("--card", choices=("glade", "host", "reward"), default="glade", help="off: which saved card to load")
    ap.add_argument("--map", choices=sorted(MAPS), default="glade", help="the glade, the only map (kept for old commands)")
    ap.add_argument("--build", default=os.path.join(root, "build-debug"))
    ap.add_argument("--out", help="the folder for this run's cards, log and screenshots (default: <build>/newmap_<map>), so runs side by side keep theirs")
    ap.add_argument("--port", type=int, default=4430)
    ap.add_argument("--seed", default=os.path.join(root, "saves"))
    a = ap.parse_args()
    with kept_state(a.build):
        return _run(a)


def _run(a):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    mp = dict(MAPS[a.map])
    row = None                                         # the pool row the glade is bound to: bind_row() reads it
    spec = json.load(open(os.path.join(a.build, "newmap", "spec.json")))
    mp["spawn"] = (spec["spawn"][0], spec["spawn"][2])
    # via the middle of the meadow: from the east side a straight line to the spawn snags on the log
    mp["out"] = [tuple(spec["meadow"][1]), mp["spawn"], (spec["path"][1][0], spec["strip_z"] - 400)]
    mp["host_row"], mp["host_at"] = spec["host"]["row"], (spec["host"]["spawn"][0], spec["host"]["spawn"][2])
    pkg_dir = os.path.join(a.build, "mods", "bundled", mp["package"], "1.0.0")
    glade_dir = os.path.join(pkg_dir, "glade-pack", "maps", "glade")
    src = os.path.join(root, "mods", "preloaded", "packages", mp["package"], "1.0.0")
    for name in ["manifest.toml"] + [os.path.join("glade-pack", n) for n in PACK]:   # the exe serves the staged copy
        staged = os.path.join(pkg_dir, name)
        if not os.path.exists(staged) or open(os.path.join(src, name), "rb").read() != open(staged, "rb").read():
            print("%s in %s is stale: rebuild to stage what gen_newmap.py wrote" % (name, pkg_dir), file=sys.stderr)
            return 2
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        print("this needs an empty packs folder (dw.test's screen holds the glade's MAYO03 slot): %s holds %s"
              % (packs, os.listdir(packs)), file=sys.stderr)
        return 2
    out = a.out or os.path.join(a.build, "newmap_%s" % a.map)
    cards = os.path.join(out, "cards_fight" if a.mode in ("fight", "measure", "reward") else "cards")    # run2 needs run1's
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
        fh.write("format_version = 2\n" if a.mode == "off" else STATE % (mp["package"], mp["package"], mp["feature"])
                 + (WIDE if a.wide else "") + (NO_END_FIX if a.no_end_fix else "") + (DROPS if a.drops else "")
                 + (FACTORY if a.with_factory else ""))
    card_dir = cards
    if a.mode == "off":                                # a copy of the card that save was left on
        shutil.rmtree(cards, ignore_errors=True)
        shutil.copytree(os.path.join(out, "cards_" + a.card), cards)
    if a.mode in ("run1", "fight", "measure", "reward"):
        shutil.rmtree(cards, ignore_errors=True)
        os.makedirs(card_dir)
        for name in ("card1.mcd", "card2.mcd"):
            if os.path.exists(os.path.join(a.seed, name)):
                shutil.copy(os.path.join(a.seed, name), card_dir)
        if not os.path.exists(os.path.join(card_dir, "card1.mcd")):
            print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
            return 2

    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
        return bool(cond)

    g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port,
                    memcard_dir=cards, extra_args=["--headless-opengl"],
                    log_path=os.path.join(out, a.mode + ".log"))
    shot = lambda n: (g.artifact_shot(os.path.join(out, "%s_%s.png" % (a.mode, n))),
                      os.path.join(out, "%s_%s.png" % (a.mode, n)))[1]
    f = Field(g, check, shot)
    i32, gstate, screen, pad, pos = f.i32, f.gstate, f.screen, f.pad, f.pos
    walk, wait_for, calibrate, go, near = f.walk, f.wait_for, f.calibrate, f.go, f.near
    partner = f.partner

    def rows():
        """`content map rows`: {row: key, or "free" / "reserved"}."""
        reply = named(g, "mod_cmd", name="content", args="map rows")["reply"]
        return {int(w[1]): w[2] for w in (l.split() for l in reply.splitlines()) if len(w) >= 3 and w[0] == "row"}

    def bind_row(when):
        """The pool row the glade is bound to now (the MAYO03 load or a record's load binds it): read once, then
        held; it must stay the same row while the door holds it."""
        nonlocal row
        now = [v for v, k in rows().items() if k == KEY]
        ok = check(len(now) == 1 and now[0] in POOL and (row is None or now[0] == row)
                   and g.map_record(now[0])["file"] == "PK%d" % now[0],
                   "%s: %s is bound to pool row %s (MAP_ENTRIES names %s)"
                   % (when, KEY, now, g.map_record(now[0])["file"] if now else None))
        if not ok:
            raise SystemExit("RESULT newmap glade %s: FAIL %s" % (a.mode, fails))
        row = now[0]
        return row

    def to_host():
        """Warp to the host's entrance exit (the notch), where the load binds the glade."""
        g.warp(mp["host_row"], spec["host"]["exit"])
        bind_row("on the host")

    def walk_out():
        for leg in mp["out"][:-1]:
            go(leg, lambda: near(*leg) or screen() == mp["host_row"], limit=60)
        ok = go(mp["out"][-1], lambda: screen() == mp["host_row"] or g.tamer_state == 5)
        check(ok and wait_for(lambda: screen() == mp["host_row"] and g.tamer_state == 0),
              "walked onto the warp strip back to map %d" % mp["host_row"])
        p = pos(TAMER)
        shot("out")
        check(p is not None and abs(p[0] - mp["host_at"][0]) < 400 and abs(p[2] - mp["host_at"][1]) < 400,
              "arrived at the entrance's spawn %s" % (p,))

    def walk_in():
        """From the host's side of the entrance, north through the new exit."""
        pad(UP)                                        # straight on: the walker's calibration steps
        ok = wait_for(lambda: screen() == row or g.tamer_state == 5, 10)   # would leave this narrow notch
        pad(0)
        check(ok and wait_for(lambda: screen() == row and g.tamer_state == 0),
              "walked north through the new exit onto map %d" % row + " (no cutscene took over)")
        g.advance(20)
        p = pos(TAMER)
        check(p is not None and (p[0], p[2]) == tuple(mp["spawn"]), "arrived at spawn 0 %s" % (p,))

    def loaded_files():
        f.loaded_files(spec, glade_dir, "screen")

    def measure(tag):
        """Screenshot vs our own backdrop under the live camera (evidence, not verdict)."""
        from PIL import Image
        path = shot(tag)
        cx, cy = struct.unpack("<2h", g.d.read(CAMERA, 4))
        img = np.asarray(Image.open(path).convert("L"), float)
        ref = np.asarray(Image.open(spec["backdrop"]).convert("L"), float)
        if img.shape != (240, 320):
            print("MEASURE %s: screenshot is %s, skipped" % (tag, img.shape), flush=True)
            return
        best = None
        win = img[90:200, 40:280]                  # clear of the clock and the HP bars
        for dy in range(-3, 4):
            for dx in range(-3, 4):
                r = ref[cy + 90 + dy:cy + 200 + dy, cx + 40 + dx:cx + 280 + dx]
                if r.shape != win.shape:
                    continue
                aa, bb = win - win.mean(), r - r.mean()
                ncc = (aa * bb).sum() / np.sqrt((aa * aa).sum() * (bb * bb).sum())
                if best is None or ncc > best[0]:
                    best = (ncc, dx, dy)
        print("MEASURE %s: camera (%d,%d), backdrop match NCC %.3f at offset (%d,%d)"
              % (tag, cx, cy, best[0], best[1], best[2]), flush=True)

    def glade():
        loaded_files()
        measure("arrival")
        vec = calibrate()
        meadow = [tuple(t) for t in spec["meadow"]]           # deep floor cells the generator picked
        for i, t in enumerate(meadow):
            # from the middle of the meadow: straight lines from elsewhere brush the rock or the stump,
            # and the greedy walker can slide off them
            if i != 1:
                go(meadow[1], lambda: near(*meadow[1]), limit=60, vec=vec)
            ok = go(t, lambda: near(*t), limit=60, vec=vec)
            p = pos(TAMER)
            check(ok and screen() == row, "walked the meadow to %s (at %s)" % (t, p))
            measure("meadow%d" % i)
        # the pond is solid: stand on its south shore, walk straight at it, stay ashore
        lobes, south = spec["pond"]["lobes"], tuple(spec["pond"]["shore"])
        wet_at = lambda x, z: min(((x - cx) / rx) ** 2 + ((z - cz) / rz) ** 2 for cx, cz, rx, rz in lobes) < 1
        check(go(south, lambda: near(*south, r=100), limit=60, vec=vec), "on the pond's south shore %s" % (pos(TAMER),))
        north = max(vec, key=lambda d: vec[d][1])              # the pad direction for +z
        start, wet = pos(TAMER), []
        pad(north)
        for _ in range(30):                                    # 3 s pushing at the water
            time.sleep(0.1)
            p = pos(TAMER)
            if wet_at(p[0], p[2]):
                wet.append(p)
        pad(0)
        edge = next(z for z in range(p[2], p[2] + 3000, 10) if wet_at(p[0], z))
        gap = edge - p[2]                                      # where the push ended, to the water's edge
        check(0 < gap <= 300 and not wet,
              "pushing into the pond for 3 s stops %d units short of the water "
              "(%s -> %s, %d samples in the water)" % (gap, start, p, len(wet)))
        shot("pond")
        if "fg" in spec:
            behind_bush(vec)

    def to_backdrop(p):
        """World point -> backdrop pixel, with the engine's projection (INTERNALS.md 3.2)."""
        cam = spec["camera"]
        vp, vr = np.array(cam["vp"], float), np.array(cam["vr"], float)
        f = (vr - vp) / np.linalg.norm(vr - vp)
        r = np.array([f[2], 0, -f[0]]) / np.hypot(f[0], f[2])
        d = np.cross(f, r)
        q = np.array(p, float) - vp
        return 64 * cam["gw"] + cam["h"] * (q @ r) / (q @ f), 64 * cam["gh"] + cam["h"] * (q @ d) / (q @ f)

    def behind_bush(vec):
        """Stand where the bush island's sprite should hide most of the tamer, and read the screen:
        under the sprite the screen must show the backdrop (the bush is drawn over the tamer), and
        just above it the tamer must still show."""
        from PIL import Image
        via, spot = tuple(spec["fg"]["via"]), tuple(spec["fg"]["behind"])
        check(go(via, lambda: near(*via), limit=60, vec=vec), "north of the bush island %s" % (pos(TAMER),))
        above = (spot[0], via[1])                              # then straight south: no sliding along the bush
        go(above, lambda: near(*above, r=80), limit=30, vec=vec)
        check(go(spot, lambda: near(*spot, r=150), limit=60, vec=vec), "behind the bush island %s" % (pos(TAMER),))
        time.sleep(1.5)                                        # let the camera settle
        cam0 = struct.unpack("<2h", g.d.read(CAMERA, 4))
        p = pos(TAMER)
        img = np.asarray(Image.open(shot("behind")).convert("RGB"), int)
        cam1 = struct.unpack("<2h", g.d.read(CAMERA, 4))
        check(cam0 == cam1 and img.shape == (240, 320, 3), "steady camera for the screenshot %s" % (cam0,))
        # the backdrop as indices (from our TFS), recoloured with the live palette: right at any hour
        cam = spec["camera"]
        tfs = open(os.path.join(glade_dir, "screen.tfs"), "rb").read()
        at = 8 + 512 * struct.unpack_from("<i", tfs, 4)[0]
        idx = np.zeros((cam["gh"] * 128, cam["gw"] * 128), np.uint8)
        for k in range(cam["gw"] * cam["gh"]):
            ty, tx = divmod(k, cam["gw"])
            tile = np.frombuffer(tfs, np.uint8, 16384, at + 4 + 16388 * k).reshape(128, 128)
            idx[ty * 128:(ty + 1) * 128, tx * 128:(tx + 1) * 128] = tile
        hexrow = "".join(g.d.cmd("vram_peek", x=x, y=480, w=128, h=1)["hex"] for x in (0, 128))
        clut = np.array([int(hexrow[i:i + 4], 16) for i in range(0, 1024, 4)])
        rgb = np.stack([(clut & 31) << 3, ((clut >> 5) & 31) << 3, ((clut >> 10) & 31) << 3], -1)
        ref = rgb[idx].astype(int)
        mask = np.asarray(Image.open(spec["fg"]["mask"])) > 0
        cx, cy = cam1
        u, v = to_backdrop((p[0], 0, p[2]))
        box = (slice(int(v) - 48, int(v) + 4), slice(int(u) - 16, int(u) + 17))   # the tamer, feet to head
        scr = np.zeros(ref.shape, int)
        scr[cy:cy + 240, cx:cx + 320] = img
        diff = np.min([np.abs(np.roll(scr, dy, 0) - ref).max(-1) for dy in (-1, 0, 1)], 0)[box] > 24
        under, over = mask[box], ~mask[box]
        hidden = diff[under].mean() if under.any() else 1.0
        check(under.sum() >= 80 and hidden < 0.05,
              "the bush is drawn over the tamer: %d px of sprite in the tamer's box, %.1f%% of them show the tamer"
              % (under.sum(), 100 * hidden))
        check(diff[over].sum() >= 30, "the tamer still shows above the bush (%d px differ from the backdrop)"
              % diff[over].sum())

    def time_of_day():
        """Our dusk and night palettes: renderMap starts the fade when HOUR reads 16,
        20 or 6 on a frame divisible by 1200, and the fade ends by loading the
        target CLUT whole (tickDaytimeTransition), so VRAM row 480 must equal it."""
        tfs = open(os.path.join(glade_dir, "screen.tfs"), "rb").read()
        live = lambda: [int(h[i:i + 4], 16) for h in ["".join(g.d.cmd("vram_peek", x=x, y=480, w=128, h=1)["hex"]
                                                              for x in (0, 128))] for i in range(0, 1024, 4)]
        for hour, k, name in ((16, 1, "dusk"), (20, 2, "night"), (6, 0, "day")):
            prev = (hour - 1) % 24                             # roll 15:58 -> 16:00 the clock's own way
            g.d.write_bytes(struct.pack("<H", prev * 1200 + 58 * 20 + 5), CURRENT_FRAME)
            g.d.write_bytes(struct.pack("<hh", prev, 58), HOUR)  # HOUR, MINUTE are adjacent
            want = list(struct.unpack_from("<256H", tfs, 8 + 512 * k))
            check(wait_for(lambda: live() == want, 45), "%s palette goes live at %02d:00" % (name, hour))
            shot(name)

    def keep_card(name):
        f.keep_card(name, cards, out)

    def boss_fresh(when):
        """The map's record is what the game spawned, at full strength."""
        rec, npc = spec["boss"]["record"], struct.unpack("<I", g.d.read(NPC0, 4))[0]
        st = g.d.read(NPC_STATS, 0x18)
        p = pos(npc) if 0x80000000 <= npc < 0x80200000 else None
        hp = list(struct.unpack_from("<4h", st, 0x10))
        check(p is not None and (p[0], p[2]) == (spec["boss"]["at"][0], spec["boss"]["at"][2])
              and hp == rec[11:15] and list(struct.unpack_from("<4h", st)) == rec[15:19]
              and list(st[8:16]) == rec[26:30] + rec[22:26] and g.d.read(NPC_ON_MAP, 1)[0] == 1,
              "%s: the boss stands at %s, HP %d/%d, moves %s" % (when, p, hp[2], hp[0], list(st[12:16])))

    def talk(vec):
        f.talk(vec, spec["boss"]["at"], tuple(spec["meadow"][1]))

    def win(paid=None):
        f.win(spec["boss"]["record"], row, a.brains, not a.no_end_fix, paid)

    def flee():
        f.flee(mp["host_row"], mp["host_at"])

    def lose():
        f.lose(row)

    def measure_fight():
        def enter():
            bind_row("on the host")
            g.warp(row, 0)                             # coming back from the glade a big partner lands in the entrance's
            talk(calibrate())                          # lane, as it would at any stock exit: not what this measures
        f.measure(a.stats, a.heal, spec["boss"]["record"], 0, (mp["host_row"], spec["host"]["exit"]), enter)

    def fight():
        def stage(*steps):                             # each step runs on what the last left: stop at a failure
            for step in steps:
                if fails:
                    raise SystemExit("RESULT newmap glade fight: FAIL %s" % fails)
                step()

        vec = {}
        head = [to_host, walk_in, loaded_files, lambda: shot("arrival"),
                lambda: boss_fresh("on arrival"), lambda: vec.update(calibrate()),
              lambda: a.brains and (g.d.write_bytes(struct.pack("<h", a.brains), PARTNER_STATS + 6),
                                    g.d.write_bytes(struct.pack("<h", 999), NPC_STATS + 6)),   # a sure gain
                lambda: talk(vec), lambda: win(5000 + BITS),    # the first win also pays the haul's bits (docs/GAME.md 7.17)
                loaded_files,                          # the battle left the map's art and collision as they were
                lambda: measure("after_win"), save_here]
        stage(*head, walk_out,
              lambda: wait_for(lambda: i32(IS_SCRIPT_PAUSED) == 1, 20), lambda: g.advance(60),
              walk_in, lambda: boss_fresh("back on the next visit"), lambda: talk(vec), flee,
              walk_in, lambda: boss_fresh("after fleeing"), lambda: talk(vec), lose,
              lambda: save_here(on_new_map=False, anywhere=True),
              to_host, walk_in, lambda: boss_fresh("after losing"))
        g.warp(ROW_122, 0)                             # a stock map that shares nothing with the glade now
        g.advance(120)
        f0 = g.d.frame()
        time.sleep(2)
        check(screen() == ROW_122 and gstate() == 0 and g.d.frame() > f0 + 60, "map %d still plays" % ROW_122)
        shot("row122")

    def reward():
        names = [g.d.read(ITEM_PARA + 32 * i, 20).split(b"\0")[0].decode("ascii") for i, _, _ in HAUL]   # as the game names them
        # the paid boxes: a line per stock item, the disk's, then the bits, three a box (the folder's `text paid`)
        lines = (["Got %s x%d!" % (name, n) for name, (_, n, _) in zip(names, HAUL)] + ["Got %s x1!" % DISK_NAME]
                 + ["Got %d bits!" % BITS])
        pages = [tuple(lines[i:i + 3]) for i in range(0, len(lines), 3)]
        texts = {"p%d" % k: E.dialog_text(pg) for k, pg in enumerate(pages)}
        texts.update(full=E.dialog_text(FULL_LINES), stack=E.dialog_text(STACK_LINES), purse=E.dialog_text(PURSE_LINES))
        at = {}

        def served():                      # the script the game was served on the glade: where each box's pointer sits
            script = g.d.read(MAP_SCRIPT_BUFFER, 0x4000)
            found = {k: script.find(t) for k, t in texts.items()}
            check(all(v >= 0 and script.count(texts[k]) == 1 for k, v in found.items()),
                  "every box is in the served script, once (%s)" % found)
            at.update({k: v + len(texts[k]) + 4 for k, v in found.items()})
        seen = lambda: [k for o in f.boxes for k, v in at.items() if v == o]     # the boxes shown, in order
        counts = lambda b: {t: k for t, k in zip(b[:30], b[30:60]) if t != 0xFF}
        haul = {i: n for i, n, _ in HAUL}
        kinds = [i for i, _, _ in HAUL]
        log = os.path.join(out, a.mode + ".log")
        pay_boxes = ["p%d" % k for k in range(len(pages))]
        money = lambda: f.i32(MONEY)
        limit = 999999 - BITS                          # the purse after the fight's own bits must not pass this

        def stop():
            if fails:
                raise SystemExit("RESULT newmap glade reward: FAIL %s" % fails)

        def dump(when):
            """What the game is doing, for a failure nobody can explain afterwards."""
            print("STATE %s: map %d, game state %d, tamer state %d, script idle %s, tamer at %s, hour %d"
                  % (when, screen(), gstate(), g.tamer_state, i32(IS_SCRIPT_PAUSED) == 1, pos(TAMER), struct.unpack("<h", g.d.read(HOUR, 2))[0]),
                  flush=True)
            shot("state_" + when.replace(" ", "_"))

        def won(bag, paid=None, cash=None):
            """The bag set to `bag` (None: as it is), the boss fought and beaten: the bag before and after.
            paid: the bits the win should add (default the boss's own); cash: bits to hold going in."""
            if bag is not None:
                f.set_bag(bag)
            if cash is not None:
                g.d.write_bytes(struct.pack("<i", cash), MONEY)
            before = f.bag()
            talk(vec)
            f.boxes.clear()                            # win() samples the text box before every press
            win(paid)
            stop()
            return before, f.bag()

        def again(bag, **kw):
            n = len(fails)
            walk_out()
            if len(fails) > n:
                dump("after walk_out failed")
            wait_for(lambda: i32(IS_SCRIPT_PAUSED) == 1, 20)
            g.advance(60)
            walk_in()
            boss_fresh("on the next visit")
            stop()
            return won(bag, **kw)

        def unpaid(what, before, after, box, bits=5000):
            check(after == before and not f.trigger(REWARD_TRIGGER) and seen() == [box],
                  "%s: the bag is as it was (%s), trigger %d clear, the one box shown was %r (boxes seen: %s)"
                  % (what, "same" if after == before else counts(after), REWARD_TRIGGER, box, seen()))
            stop()

        def needs(want):                               # the number the full box shows: kinds the bag did not hold
            check(f.pstat(SCRATCH_PSTAT) == want, "the full box counted %d kinds the bag lacked (pstat %d = %d)"
                  % (want, SCRATCH_PSTAT, f.pstat(SCRATCH_PSTAT)))
            stop()

        def clear_trigger():                           # the card as it was before the payment
            b = g.d.read(TRIGGER_BASE + REWARD_TRIGGER // 8, 1)[0]
            g.d.write_bytes(bytes([b & ~(1 << REWARD_TRIGGER % 8)]), TRIGGER_BASE + REWARD_TRIGGER // 8)

        to_host()
        walk_in()
        boss_fresh("on arrival")
        served()
        stop()
        vec = calibrate()
        size = f.bag()[90]
        need = len(HAUL) + 1                           # the stock kinds and the disk
        check(size > need and not f.trigger(REWARD_TRIGGER) and not set(haul) & set(counts(f.bag())),
              "a fresh card: bag size %d (the haul needs up to %d slots), none of it held, trigger %d clear"
              % (size, need, REWARD_TRIGGER))
        stop()
        fillers = [(t, 1) for t in range(128) if t not in haul][:size]
        room = lambda free, held=(): list(held) + fillers[:size - free - len(held)]    # `free` slots left, `held` in the bag
        before, after = won(fillers)                                                       # a full bag: the first give fails
        unpaid("first win, bag full", before, after, "full")
        needs(need)
        before, after = again(room(1))                                                     # the 2nd give fails
        unpaid("next win, 1 free slot", before, after, "full")
        before, after = again(room(need - 1))                                              # the last give fails
        unpaid("next win, %d of %d slots free" % (need - 1, need), before, after, "full")
        held = [(kinds[0], 1), (kinds[1], 1)]                                              # two kinds held: rollback over held stacks
        before, after = again(room(1, held))                                               # the 4th give fails
        unpaid("next win, kinds %d and %d held, 1 free slot" % tuple(kinds[:2]), before, after, "full")
        needs(need - 2)
        before, after = again(room(need, [(kinds[0], 99)]))                                # room, but the first kind at 99
        unpaid("next win, room but item %d at 99" % kinds[0], before, after, "stack")
        before, after = again(room(need, [(kinds[-1], 100 - haul[kinds[-1]])]))            # room, but the last kind at 95
        unpaid("next win, room but item %d at %d" % (kinds[-1], 100 - haul[kinds[-1]]), before, after, "stack")
        before, after = again(room(need), cash=limit - 5000 + 1)                           # purse 1 over after the fight's bits
        unpaid("next win, room but %d bits in the purse after the fight (limit %d)" % (limit + 1, limit), before, after, "purse")
        before, after = again(room(need), paid=5000 + BITS, cash=100000)                              # exactly enough room
        disk = bound_value(log, DISK)
        want = {**counts(before), **haul, disk: 1}
        check(counts(after) == want and f.trigger(REWARD_TRIGGER) and seen() == pay_boxes,
              "next win, %d free slots: every haul item arrived (%s), %s x1 (item value %s), %d bits with them, "
              "trigger %d set, boxes shown %s" % (need, {i: counts(after).get(i) for i in haul}, DISK, disk, BITS,
                                                  REWARD_TRIGGER, seen()))
        stop()
        for _ in range(2):                             # a new save that won the haul: no arrival adds a disk
            before, after = again(None)
            check(after == before and counts(after).get(disk) == 1 and f.trigger(REWARD_TRIGGER) and seen() == [],
                  "next visit and win: nothing more (%s), one %s, trigger %d still set, no box shown (boxes seen %s)"
                  % ("bag the same" if after == before else counts(after), DISK, REWARD_TRIGGER, seen()))
            stop()
        # the card as it was before the payment: the stack boundary (94 + 5 is exactly 99) and the purse exactly at the
        # limit, which ADD_MONEY then fills to its 999,999
        clear_trigger()
        before, after = again(room(need, [(23, 99 - haul[23])]), paid=999999 - (limit - 5000), cash=limit - 5000)
        want = {**counts(before), **haul, 23: 99, disk: 1}
        check(counts(after) == want and f.trigger(REWARD_TRIGGER) and money() == 999999 and seen() == pay_boxes,
              "flag cleared, item 23 at %d, purse at the limit: paid, item 23 now %d (stack stops at 99), bits %d, boxes %s"
              % (99 - haul[23], counts(after).get(23), money(), seen()))
        stop()
        save_here()
        keep_card("reward")

    def record_map():
        """The record's newest slot 0 entry's map line as (key, x, z), or None (content/content_record.h, format 6)."""
        m = re.fullmatch(r"(\S+) \S+ (-?\d+) (-?\d+) \d+", newest_entry(cards).get("map", ""))
        return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None

    def save_here(on_new_map=True, anywhere=False):
        def judge(s0, main_state, at):
            px, py, pz = at
            piles = set(s0[0x24:0x24 + 0x190:4]) & set(POOL)
            check(not piles, "no poop pile on the card names a pool row (%s)" % sorted(piles))
            if anywhere:
                check(main_state == 1 and s0[0x49A] not in POOL and s0[0x49B] not in POOL,
                      "card save: map %d (before: map %d) at %s" % (s0[0x49A], s0[0x49B], (px, py, pz)))
                return
            host = spec["host"]                        # no card names the new map, or the new exit
            check(main_state == 1 and s0[0x49A] == host["row"] and s0[0x49C] == host["save_exit"]
                  and s0[0x49B] not in POOL and not (s0[0x49B] == host["row"] and s0[0x49D] == host["exit"]),
                  "card save: map %d exit %d (before: map %d exit %d) at %s"
                  % (s0[0x49A], s0[0x49C], s0[0x49B], s0[0x49D], (px, py, pz)))
            if on_new_map:
                p, m = pos(TAMER), record_map()
                check((px, py, pz) == tuple(host["spawn"]) and screen() == row,
                      "a save made on row %d names the entrance on the card, and play stays on row %d" % (row, row))
                check(m is not None and p is not None and m[0] == KEY and abs(m[1] - p[0]) <= 50
                      and abs(m[2] - p[2]) <= 50,
                      "the record's entry names the glade and where the tamer stands %s (%s)" % (p, m))

        # a pile dropped here, in the table's last slot
        f.save_here(card_dir, out, judge, bytes([row, 50, 50, 5]) if on_new_map else None)


    try:
        f.enter()
        g.settle(timeout_frames=1800)
        if a.mode == "off":
            saved = json.load(open(os.path.join(out, "saved_pos_%s.json" % a.card)))
            p = pos(TAMER)
            shot("off_" + a.card)
            held = [v for v, k in rows().items() if k == KEY]
            check(not held and all(not g.map_record(v)["file"].startswith("PK") for v in POOL),
                  "the mod is off: no pool row holds the glade (%s)" % held)
            if a.card == "reward":    # the flag and the stock items are plain save data; the disk, a pack item, is
                #                       kept by the record for the next save
                check(f.trigger(REWARD_TRIGGER) and set(i for i, _, _ in HAUL) <= set(f.bag()[:30]),
                      "the card keeps trigger %d and the haul's items with the mod off" % REWARD_TRIGGER)
                kept = re.search(r'"\d+ %s 1" is kept for the next save' % re.escape(DISK),
                                 open(os.path.join(out, a.mode + ".log"), encoding="utf-8", errors="replace").read())
                check(kept, "the record keeps %s 1 for the next save with the mod off" % DISK)
            check(screen() == spec["host"]["row"], "Continue lands on the stock map %d" % spec["host"]["row"])
            check(p is not None and abs(p[0] - saved[0]) < 60 and abs(p[2] - saved[2]) < 60,
                  "at the saved position %s (now %s)" % (saved, p))
            walk(UP, 3)                                # the same walk that enters the glade with the mod on
            check(screen() == spec["host"]["row"] and gstate() == 0, "the stock map has no exit there, and plays on")
            f0 = g.d.frame()
            time.sleep(2)
            check(g.d.frame() > f0 + 60, "game running")
            print("RESULT newmap off %s: %s" % (a.card, "FAIL %s" % fails if fails else "PASS"))
            return 1 if fails else 0
        if a.mode == "measure":
            measure_fight()
        elif a.mode == "fight":
            fight()
        elif a.mode == "reward":
            reward()
        elif a.mode == "run1":
            to_host()
            check(screen() == mp["host_row"], "standing in the host's notch %s" % (pos(TAMER),))
            walk_in()
            shot("in")
            glade()
            save_here()
            keep_card("glade")
            walk_out()
        else:                              # run2: the card names the host, the record puts the tamer back inside
            m = record_map()
            p = pos(TAMER)
            shot("continued")
            check(m is not None and m[0] == KEY, "run1's record names the glade (%s)" % (m,))
            bind_row("after Continue")
            check(screen() == row, "Continue from a save made on the glade lands on the glade (row %d)" % screen())
            check(m is not None and p is not None and abs(p[0] - m[1]) < 100 and abs(p[2] - m[2]) < 100,
                  "where the tamer saved %s (now %s)" % (m and m[1:], p))
            f0 = g.d.frame()
            time.sleep(2)
            check(g.d.frame() > f0 + 60, "game running on the glade after the load")
            walk_out()
            wait_for(lambda: i32(IS_SCRIPT_PAUSED) == 1, 20)
            g.advance(60)
            walk_in()
            loaded_files()
            walk_out()
            wait_for(lambda: i32(IS_SCRIPT_PAUSED) == 1, 20)
            g.advance(120)                 # the field menu takes input once the arrival has settled
            live = g.d.read(PREVIOUS_SCREEN, 1)[0], g.d.read(CURRENT_EXIT, 1)[0]
            check(live == (row, spec["host"]["exit"]),
                  "next door, the live game names the new map: previous screen %d, exit %d" % live)
            save_here(on_new_map=False)
            keep_card("host")
            g.warp(row, 0)                 # last: the clock jumps wake the partner's needs
            time_of_day()
    finally:
        g.shutdown()
        if fails:                                      # the next run overwrites the log: keep this one beside it
            shutil.copy(os.path.join(out, a.mode + ".log"), os.path.join(out, "%s_failed_%d.log" % (a.mode, a.port)))
    print("RESULT newmap %s %s: %s" % (a.map, a.mode, "FAIL %s" % fails if fails else "PASS"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
