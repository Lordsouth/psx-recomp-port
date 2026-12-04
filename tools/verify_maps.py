#!/usr/bin/env python3
"""Maps from files in the running game (docs/superpowers/specs/2026-12-04-maps-from-files-design.md).

The old `glade` launcher feature is off in every mode (it patches MAYO03 slot 4 itself). Entrances come from the test
verb `content map entrance <host row> <slot> <row,col;...> <target row> <target exit> [<back x> <back z> <facing>]
[hash=<hex>]` (test builds), which adds one with the host's stock hash unless a hash is given.

  entrance_probe  an entrance on MAYO03 (row 2) slot 4, cells rows 22-23 columns 62-67 (the glade's door), to stock
                  row 1 exit 0: arriving by exit 4 the tamer stands at its back position (the slot was written before
                  loadMapEntities), the slot and the cells are in MAP_WARPS and the collision grid, walking into the
                  cells reaches row 1, and the game's own warp back by exit 4 lands at the back position again.
  entrance_skip   the same entrance through the loads that could skip the MAP read: a battle on MAYO03 (trigger 246
                  set, so its Goburimon are placed) and the return to the field (no map load: the door still works),
                  a Save Anywhere there and a CONTINUE in a new session (the entrance applied at that load, the door
                  works). A write trace over SKIP_MAP_FILE_READ
                  sees its every-load clear (loadMap's end) and never a nonzero write.
  entrance_guard  the verb with a wrong hash: the door is not there (slot 4 empty, the cells as stock) and the log has
                  the refusal line.

  py -3.12 tools/verify_maps.py entrance_probe --build <abs build-debug> --seed C:/Users/boura/hdb-world --port 7890
"""
import argparse
import os
import re
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dwgame import kept_state                                        # noqa: E402
from field_drive import TAMER, UP, DOWN, BATTLE, IS_SCRIPT_PAUSED, NPC_BASE, NPC_SIZE, PARTNER_MAX_HP   # noqa: E402
from verify_content import Run, PKG, save_anywhere                   # noqa: E402

ROOT = os.path.dirname(HERE)
MAP_WARPS, MAP_COLLISION = 0x80138730, 0x801AF398       # GAME.md 3.7, 3.9
SKIP_MAP_FILE_READ, CURRENT_SCREEN, TARGET_MAP, CURRENT_SCREEN_ID = 0x80134DA0, 0x80134DA8, 0x80134DE0, 0x80134FFE
HOST, SLOT, TARGET, TARGET_EXIT = 2, 4, 1, 0             # MAYO03 slot 4 -> row 1 exit 0
CELLS = [(r, c) for r in (22, 23) for c in range(62, 68)]
BACK = (1350, 2350, 0)                                   # x, z, facing: the glade's return spawn
STOCK_CELLS = {22: [0x80] * 6, 23: [0x00] * 6}           # the glade manifest's expected bytes
STATE = PKG("dw.newmaps", "glade", False) + PKG("dw.vanilla.qol", "save-anywhere")
KEY = "test:entrance/%d.%d" % (HOST, SLOT)
GOBURIMON_TRIGGER = 246   # MAPHEAD row 2: IF trigger 246 clear, Palmon (164) alone, else Goburimon (80) x4, autotalk 1


def entrance(r, back=BACK, hash_=None, timeout=30):
    """The test verb, made at the next VBlank: its slot-log line."""
    cells = ";".join("%d,%d" % rc for rc in CELLS)
    args = "map entrance %d %d %s %d %d %d %d %d" % ((HOST, SLOT, cells, TARGET, TARGET_EXIT) + tuple(back))
    if hash_ is not None:
        args += " hash=%08x" % hash_
    got = r.cmd(args)
    if not r.check(got.startswith("queued"), "the entrance verb is queued (%s)" % got.strip()[:120]):
        return None
    end = time.time() + timeout
    while time.time() < end:
        m = re.findall(r"^map entrance %d %d .*$" % (HOST, SLOT), r.slot_log(), re.M)
        if m:
            r.check(" ok " in m[-1], "the entrance was added: %s" % m[-1])
            return m[-1]
        time.sleep(0.1)
    r.check(False, "the entrance verb was never made")
    return None


def slot_fields(g, slot=SLOT):
    b = g.d.read(MAP_WARPS, 120)
    return [struct.unpack_from("<h", b, k * 0x14 + slot * 2)[0] for k in range(6)]


def cells(g):
    grid = g.d.read(MAP_COLLISION, 10000)
    return {r: [grid[c + r * 100] for c in range(62, 68)] for r in (22, 23)}


def door_in_place(r, label):
    g = r.g
    f6 = slot_fields(g)
    r.check(f6 == [BACK[0], 0, BACK[1], BACK[2], TARGET, TARGET_EXIT],
            "%s: MAP_WARPS slot %d is (x, y, z, rot, map, exit) %s" % (label, SLOT, f6))
    c = cells(g)
    r.check(all(v == 110 + SLOT for row in c.values() for v in row), "%s: the 12 door cells are %d (%s)"
            % (label, 110 + SLOT, c))


def at_back(r, label):
    p = r.f.pos(TAMER)
    return r.check(r.f.screen() == HOST and p is not None and abs(p[0] - BACK[0]) <= 100 and abs(p[2] - BACK[1]) <= 100,
                   "%s: the tamer stands on MAYO03 at the back position (%s, row %d)" % (label, p, r.f.screen()))


def south_vec(r):
    """One second south (pad DOWN is -z on MAYO03), clear of the door; then the pad-to-world vectors, measured there
    once a session: calibration's four 0.35 s steps include one north (about 350 units), so they must never start near
    the door. The camera is fixed on this screen, so the vectors hold anywhere on it. During a fight: the stored ones,
    or pad UP/DOWN alone, and nothing is measured."""
    f = r.f
    f.walk(DOWN, 1)
    if getattr(r, "vec", None) is not None or f.gstate() in BATTLE:
        return getattr(r, "vec", None) or {DOWN: (0, -1), UP: (0, 1)}
    vec = f.calibrate()
    if f.gstate() not in BATTLE and f.screen() == HOST:    # a fight mid-calibration measures nothing: not kept
        r.vec = vec
    return vec


def walk_in(r, label):
    """From south of the door to the back position, then north (+z) into the cells, the partner following. A Goburimon
    that catches the tamer on the way is beaten first (win_battle), then the walk starts again."""
    g, f = r.g, r.f
    for _ in range(3):
        if f.gstate() in BATTLE:
            win_battle(r)
        vec = south_vec(r)
        north = max(vec, key=lambda d: vec[d][1])
        f.go((BACK[0], BACK[1]), lambda: f.near(BACK[0], BACK[1], 80) or f.screen() != HOST or f.gstate() in BATTLE,
             limit=40, vec=vec)
        if f.gstate() in BATTLE:
            continue
        f.pad(north)
        f.wait_for(lambda: f.screen() == TARGET or g.tamer_state == 5 or f.gstate() in BATTLE, 10)
        f.pad(0)
        if f.gstate() not in BATTLE:
            break
    ok = f.wait_for(lambda: f.screen() == TARGET and g.tamer_state == 0, 30)
    return r.check(ok, "%s: walking into the cells reaches row %d (CURRENT_SCREEN %d)" % (label, TARGET, f.screen()))


def counter(r, name):
    return r.counters().get(name, 0)


def finish(r, label):
    try:
        dead = r.alive()
        r.check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return r.finish(label)


def entrance_probe(a):
    r = Run(a, "maps_entrance_probe", STATE)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return finish(r, "entrance_probe")
        if entrance(r) is None:
            return finish(r, "entrance_probe")
        f.enter()
        g.warp(HOST, SLOT)
        check(counter(r, "content.map.entrance_applied") >= 1, "the entrance was applied at the MAYO03 load")
        at_back(r, "arriving by exit %d" % SLOT)
        door_in_place(r, "on MAYO03")
        r.shot("probe_back")
        if walk_in(r, "first visit"):
            g.warp(HOST, SLOT)                         # the game's own door code, by the entrance's exit
            at_back(r, "the warp back by exit %d" % SLOT)
            door_in_place(r, "back on MAYO03")
        log = open(r.log, encoding="utf-8", errors="replace").read()
        check("entrance %s -> stock:map/MAYO03: applied" % KEY in log, "the log says the entrance was applied")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "entrance_probe")


def arm_skip_trace(g):
    g.d.cmd("wtrace_disarm_all")
    g.d.cmd("wtrace_reset")
    g.d.cmd("wtrace_arm", lo="0x%08X" % SKIP_MAP_FILE_READ, hi="0x%08X" % (SKIP_MAP_FILE_READ + 4))


def skip_writes(g):
    """(clears, nonzero writes) the trace saw on SKIP_MAP_FILE_READ."""
    es = g.d.cmd("wtrace_dump", count=4096)["entries"]
    mine = [e for e in es if 0x134DA0 <= (int(e["addr"], 16) & 0x1FFFFFFF) < 0x134DA4]
    return [e for e in mine if int(e["new"], 16) == 0], [e for e in mine if int(e["new"], 16) != 0]


def battle_here(r):
    """Walk into a Goburimon on this screen; win (each enemy on 1 HP, the partner topped up). False if none."""
    g, f = r.g, r.f
    vec = south_vec(r)
    end = time.time() + 120
    while time.time() < end and f.gstate() not in BATTLE:
        npcs = [n for n in map(f.npc, range(8)) if n and n["on_map"] and n["pos"] and n["type"] == 80]
        if not npcs:
            print("MEASURE no Goburimon on the map: trigger %d %s, NPC slots %s" % (GOBURIMON_TRIGGER,
                  f.trigger(GOBURIMON_TRIGGER), [(s, n["type"], n["on_map"]) for s, n in ((s, f.npc(s)) for s in
                                                 range(8)) if n]), flush=True)
            return False
        e = npcs[0]["pos"]
        f.go((e[0], e[2]), lambda: f.gstate() in BATTLE or f.screen() != HOST, limit=20, vec=vec)
        if f.screen() != HOST:
            break
    if not r.check(f.gstate() in BATTLE, "a battle started on MAYO03"):
        return False
    return win_battle(r)


def win_battle(r):
    """Each enemy on 1 HP, the partner topped up, confirm per tick until the field is back on MAYO03."""
    g, f = r.g, r.f
    end = time.time() + 240
    while time.time() < end:
        if f.gstate() not in BATTLE and g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1:
            break
        if f.gstate() in BATTLE:
            for s in range(8):
                at = NPC_BASE + NPC_SIZE * s + 0x4C
                if struct.unpack("<h", g.d.read(at, 2))[0] > 1:
                    g.d.write_bytes(struct.pack("<h", 1), at)
            g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)
        g.route("3:cross,21:none")
    return r.check(f.gstate() == 0 and g.tamer_state == 0 and f.screen() == HOST,
                   "the battle is over and the field is back on MAYO03 (row %d)" % f.screen())


def entrance_skip(a):
    r = Run(a, "maps_entrance_skip", STATE)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return finish(r, "entrance_skip")
        if entrance(r) is None:
            return finish(r, "entrance_skip")
        f.enter()
        f.set_trigger(GOBURIMON_TRIGGER)               # MAYO03's MAPHEAD section places its four Goburimon only then
        arm_skip_trace(g)
        g.warp(HOST, SLOT)
        n0 = counter(r, "content.map.entrance_applied")
        check(n0 >= 1, "the entrance was applied at the MAYO03 load (%d)" % n0)
        door_in_place(r, "after the warp in")
        if not check(battle_here(r), "a Goburimon was fought and beaten on MAYO03"):
            return finish(r, "entrance_skip")
        n1 = counter(r, "content.map.entrance_applied")
        check(n1 == n0, "the battle and the return to the field loaded no map: the entrance was not applied again "
              "(%d -> %d)" % (n0, n1))
        door_in_place(r, "after the battle")
        if walk_in(r, "after the battle"):
            g.warp(HOST, SLOT)
        at_back(r, "back before the save")
        clears, nonzero = skip_writes(g)
        check(len(clears) >= 3 and not nonzero, "session 1: SKIP_MAP_FILE_READ cleared at each map load (%d writes of "
              "0) and never set (%d nonzero writes: %s)" % (len(clears), len(nonzero), nonzero[:2]))
        save_anywhere(r)
        log1 = open(r.log, encoding="utf-8", errors="replace").read()
        r.g.shutdown()
        # a new session on the saved card: the entrance is added again before CONTINUE loads MAYO03
        a.port += 1
        r2 = Run(a, "maps_entrance_skip_continue", STATE, cards=r.cards)
        r2.fails[:0] = r.fails
        r, g, f, check = r2, r2.g, r2.f, r2.check
        if not check(r.wait_filled(), "session 2: dw.content filled the arena"):
            return finish(r, "entrance_skip")
        if entrance(r) is None:
            return finish(r, "entrance_skip")
        arm_skip_trace(g)
        f.enter()
        sid = struct.unpack("<H", g.d.read(CURRENT_SCREEN_ID, 2))[0]
        tm = g.d.read(TARGET_MAP, 1)[0]
        print("MEASURE after CONTINUE: CURRENT_SCREEN %d, CURRENT_SCREEN_ID %d, TARGET_MAP %d"
              % (f.screen(), sid, tm), flush=True)
        check(counter(r, "content.map.entrance_applied") == 1, "CONTINUE's MAYO03 load applied the entrance (%d)"
              % counter(r, "content.map.entrance_applied"))
        at_back(r, "after CONTINUE")
        door_in_place(r, "after CONTINUE")
        walk_in(r, "after CONTINUE")
        clears, nonzero = skip_writes(g)
        check(len(clears) >= 2 and not nonzero, "session 2: SKIP_MAP_FILE_READ cleared at each map load (%d writes of "
              "0) and never set (%d nonzero writes)" % (len(clears), len(nonzero)))
        check("not applied" not in log1 + open(r.log, encoding="utf-8", errors="replace").read(),
              "no refusal line in either session")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "entrance_skip")


def entrance_guard(a):
    r = Run(a, "maps_entrance_guard", STATE)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return finish(r, "entrance_guard")
        if entrance(r, hash_=0x12345678) is None:
            return finish(r, "entrance_guard")
        f.enter()
        g.warp(HOST, 0)
        check(counter(r, "content.map.entrance_refused") >= 1, "the refusal was counted (content.map.entrance_refused"
              " %d)" % counter(r, "content.map.entrance_refused"))
        check(counter(r, "content.map.entrance_applied") == 0, "nothing was applied")
        f6 = slot_fields(g)
        check(f6[4] == -1 and f6[5] == -1, "MAP_WARPS slot %d is empty as stock (%s)" % (SLOT, f6))
        c = cells(g)
        check(c == STOCK_CELLS, "the door cells are as stock (%s)" % c)
        log = open(r.log, encoding="utf-8", errors="replace").read()
        line = re.search(r"entrance %s -> stock:map/MAYO03: not applied: .*" % re.escape(KEY), log)
        check(line is not None and "12345678" in line.group(0), "the log has the refusal line (%s)"
              % (line.group(0) if line else None))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "entrance_guard")


MODES = {"entrance_probe": entrance_probe, "entrance_skip": entrance_skip, "entrance_guard": entrance_guard}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=sorted(MODES))
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--port", type=int, default=7890)
    a = ap.parse_args()
    a.build, a.seed = os.path.abspath(a.build), os.path.abspath(a.seed)
    with kept_state(a.build):
        return MODES[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())
