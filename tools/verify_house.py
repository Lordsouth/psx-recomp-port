#!/usr/bin/env python3
"""Verify the dw.house package in the game (Part 5; docs/superpowers/specs/2026-12-01-house-guide-transport-design.md).

The seed (hdb-world) CONTINUEs on row 204; each house row is reached with the game's own door code (Game.warp). A talk
is driven by standing the tamer 350 units below the NPC, walking north until it stops him and confirming.

  trampolines  dw.house on: in rows 218, 205 and 206 CURRENT_SCRIPT_ID is the served id (237, 238, 239); every stock NPC
               is placed; talking to each runs a text box out of the row's stock script (ACTIVE_MAP_SCRIPT is the stock
               id while it shows); the exit cell (section 0x33) still leaves for the town; a stock talk's cost in frames
               is printed. The first box of each talk is kept for `off` to compare.
  guide        The guide (the Botamon record: row 218 slot 2, row 206 slot 0): his talk opens his greeting, then a
               three-row choice; "How will my partner evolve?" shows script 240's box (ACTIVE_MAP_SCRIPT 240); "Any
               tips?" runs his stock talk (the stock script active); "Bye." ends the talk. Screenshots of the menu.
  off          dw.house off: the same rows on their stock script ids, the same talks; each first box equals the one
               `trampolines` kept (except Botamon's, whose tips are random).

  python tools/verify_house.py trampolines --build <abs> --seed C:/Users/boura/hdb-world --port 18900
"""
import argparse
import json
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from field_drive import IS_SCRIPT_PAUSED, TAMER  # noqa: E402
PARTNER = 0x801557A8                    # PARTNER_ENTITY (its Entity first)
from verify_content import ROOT, Run  # noqa: E402

CURRENT_SCREEN, CURRENT_SCRIPT_ID, ACTIVE_MAP_SCRIPT = 0x80134DA8, 0x80134FC0, 0x80134FC2
ACTIVE_INSTRUCTION = 0x80134FE8
TALKED_TO_ENTITY = 0x80134C9C           # u8: the talked-to entity, NPC slot + 2 (src/main/tamer.c:672)
TEXT_LINES = (0x801BE174, 0x540)        # TEXTBOX_LINES_BUFFER
ROWS = {218: (178, 237), 205: (165, 238), 206: (166, 239)}
RANDOM_TALK = {(218, 2)}                # Botamon in the small house: one of three random tips
# Jijimon in the grown house's front room stands where the harness cannot walk into him; his talk ran through its
# trampoline when walked up to by hand (ledger, Part 5 Task 1). Reported, not failed.
UNREACHABLE = {(205, 0)}
HOUSE_OFF = ('\n[[package]]\nid = "dw.house"\n\n[[feature]]\npackage_id = "dw.house"\nid = "house"\nenabled = false\n')
KEEP = os.path.join(ROOT, "build-debug", "verify_content", "house_first_boxes.json")


def u16(g, a):
    return struct.unpack("<H", g.d.read(a, 2))[0]


def finish(r, label):
    try:
        dead = r.alive()
        r.check(dead is None, "the game is still running (%s)" % dead)
    finally:
        try:
            r.g.shutdown()
        except Exception:
            pass
        r.cleanup()
    print("RESULT %s: %s" % (label, "PASS" if not r.fails else "FAIL %s" % r.fails), flush=True)
    return 0 if not r.fails else 1


def wait_idle(r, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        if r.f.i32(IS_SCRIPT_PAUSED) == 1 and r.g.tamer_state == 0:
            return True
        r.g.route("4:triangle,20:none" if r.g.d.read(ACTIVE_INSTRUCTION, 1)[0] == 0x10 else "4:cross,20:none")
    return False


ROOM_FILE = {218: "ROOM08.MAP", 205: "ROOM10.MAP", 206: "ROOM11.MAP"}
_grids = {}


def grid(row):
    """The row's collision grid (100 x 100 cells, 0 floor), read from the player's disc."""
    if row not in _grids:
        from dw_tables import Disc
        hd = Disc(os.path.join(ROOT, "disc", "Digimon World (USA).bin")).read(ROOM_FILE[row])
        _, hcol = struct.unpack_from("<2i", hd, 4 * (struct.unpack_from("<i", hd)[0] // 4 - 2))
        _grids[row] = hd[hcol:hcol + 10000]
    return _grids[row]


def record_count(row):
    """The room file's NPC record count (the entity block's i16 after 120 B of warps; docs/GAME.md 5.4)."""
    from dw_tables import Disc
    hd = Disc(os.path.join(ROOT, "disc", "Digimon World (USA).bin")).read(ROOM_FILE[row])
    hent, _ = struct.unpack_from("<2i", hd, 4 * (struct.unpack_from("<i", hd)[0] // 4 - 2))
    return struct.unpack_from("<h", hd, hent + 120)[0]


def floor_at(row, x, z):
    tx, tz = int(x / 100) + 50 - (x < 0), 50 - int(z / 100) - (z > 0)    # getTileTrigger's maths (newmap_engine)
    return 0 <= tx < 100 and 0 <= tz < 100 and grid(row)[tz * 100 + tx] == 0


def move(g, entity, x, z):
    """Move an entity: posData's location (+0x78) and anim.loc (+0x10, << 15), since each frame's root motion rewrites
    the location from anim.loc (as verify_finishers.py moves an NPC)."""
    ptr = struct.unpack("<I", g.d.read(entity + 4, 4))[0]
    y = struct.unpack("<i", g.d.read(ptr + 124, 4))[0]
    g.d.write_bytes(struct.pack("<3i", x << 15, y << 15, z << 15), entity + 0x10)
    g.d.write_bytes(struct.pack("<3i", x, y, z), ptr + 120)


def dist_to(f, x, z):
    p = f.pos()
    return ((p[0] - x) ** 2 + (p[2] - z) ** 2) ** 0.5


def talk(r, slot, row):
    """Talk to NPC `slot` and read the first text box: (rows, stock script active while it shows, frames from the
    press to the box), or None. A talk is the tamer's collision with the NPC and a fresh confirm while no script runs
    (checkMapInteraction, src/main/tamer.c:659-680); a tamer placed beside it does not collide, one walking into it does
    (measured). So: the partner moved away (its collision wins, 10), the tamer put on a floor cell 300 units off, the
    pad direction that brings him closest found with short taps (each room has its own camera), then held into the NPC
    until he stops, and X."""
    from field_drive import DOWN, LEFT, RIGHT, UP
    g, f = r.g, r.f
    n = f.npc(slot)
    if not n or not n["pos"]:
        return None
    x, _, z = n["pos"]
    for c, s in ((0, -1), (1, 0), (-1, 0), (0, 1)):
        tx, tz = x + 300 * c, z + 300 * s
        if not floor_at(row, tx, tz):
            continue
        wait_idle(r)
        for k in (400, 300, 200):        # the partner behind the tamer, on floor
            px, pz = tx + int(c * k), tz + int(s * k)
            if floor_at(row, px, pz):
                move(g, PARTNER, px, pz)
                break
        move(g, TAMER, tx, tz)
        g.advance(30)
        best, pad = None, None
        for d in (UP, DOWN, LEFT, RIGHT):
            move(g, TAMER, tx, tz)
            g.advance(2)
            f.pad(d)
            g.advance(6)
            f.pad(0)
            g.advance(2)
            got = dist_to(f, x, z)
            if best is None or got < best:
                best, pad = got, d
        move(g, TAMER, tx, tz)
        g.advance(4)
        f.pad(pad)
        last = None
        for _ in range(30):
            g.advance(3)
            p = f.pos()
            if p == last:
                break
            last = p
        f.pad(0)
        g.advance(4)
        g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
        f0 = g.d.frame()
        g.route("4:cross,2:none")
        for _ in range(60):
            if g.d.read(ACTIVE_INSTRUCTION, 1)[0] in (0x1A, 0x10) and any(g.d.read(*TEXT_LINES)):  # a box or a choice
                if g.d.read(TALKED_TO_ENTITY, 1)[0] != slot + 2:   # walked into another NPC: try another side
                    print("MEASURE talked to entity %d, not slot %d's" % (g.d.read(TALKED_TO_ENTITY, 1)[0], slot),
                          flush=True)
                    wait_idle(r)
                    break
                g.advance(20)
                rows = g.d.read(*TEXT_LINES)
                rows = [rows[i:i + 64].rstrip(b"\0").hex() for i in range(0, len(rows), 64)]
                return [x for x in rows if x], u16(g, ACTIVE_MAP_SCRIPT), g.d.frame() - f0
            g.advance(2)
    print("MEASURE no talk with slot %d (type %d) at (%d, %d)" % (slot, n["type"], x, z), flush=True)
    return None


_radius = {}


def species_radius(t):
    if t not in _radius:
        from dw_tables import Disc
        _radius[t] = Disc(os.path.join(ROOT, "disc", "Digimon World (USA).bin")).species(t)["radius"]
    return _radius[t]


def sjis(t):
    """dw_house.cpp's text encoding: fullwidth Shift-JIS pairs (docs/GAME.md 4.9)."""
    m = {" ": 0x8140, ".": 0x8142, ",": 0x8143, ":": 0x8146, ";": 0x8147, "!": 0x8149, "'": 0x8175, "-": 0x817C,
         "+": 0x817B, "=": 0x8181, "?": 0x8148}
    out = b""
    for c in t:
        w = (0x8260 + ord(c) - 65 if "A" <= c <= "Z" else 0x8281 + ord(c) - 97 if "a" <= c <= "z"
             else 0x824F + ord(c) - 48 if "0" <= c <= "9" else m[c])
        out += struct.pack(">H", w)
    return out.hex()


def op(g):
    return g.d.read(ACTIVE_INSTRUCTION, 1)[0]


def boxes_until(r, want_op, timeout=20):
    """Cross through text boxes until the script shows op `want_op` (or ends: None). Returns the text rows then."""
    g = r.g
    end = time.time() + timeout
    while time.time() < end:
        if r.f.i32(IS_SCRIPT_PAUSED) == 1:
            return None
        if op(g) == want_op:
            g.advance(10)
            rows = g.d.read(*TEXT_LINES)
            return [rows[i:i + 64].rstrip(b"\0").hex() for i in range(0, len(rows), 64)]
        if op(g) == 0x1A:
            g.route("4:cross,16:none")
        else:
            g.advance(4)
    return None


def talk_to(r, slot, row, tries=3):
    """talk() again after any script the game starts on its own (a care event) has run out."""
    for _ in range(tries):
        got = talk(r, slot, row)
        if got is not None:
            return got
        wait_idle(r, 40)
        r.g.advance(60)
    return None


GREETING = "Hello, Tamer! I know a lot"
MENU = ("How will my partner evolve?", "Any tips?", "Bye.")
ADVICE_STUB = "I'm still learning about"


def guide(a):
    r = Run(a, "house_guide", "")
    r.cleanup = getattr(r, "cleanup", lambda: None)
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        for row, slot in ((218, 2), (206, 0)):
            stock = ROWS[row][0]
            g.warp(row, 0)
            g.advance(60)
            got = talk_to(r, slot, row)
            check(got is not None and any(x.startswith(sjis(GREETING)) for x in got[0]),
                  "row %d: the guide's talk opens his greeting" % row)
            rows = boxes_until(r, 0x10)
            menu = [x[:-2] if x.endswith("0d") else x for x in (rows or [])[1:4]]   # under the speaker's row
            check(rows is not None and menu == [sjis(m) for m in MENU],
                  "row %d: then the three-row choice" % row)
            r.shot("guide_menu_%d" % row)
            g.route("4:cross,16:none")                       # How will my partner evolve?
            g.advance(30)
            adv = boxes_until(r, 0x1A, 10) if op(g) != 0x1A else [g.d.read(*TEXT_LINES)[i:i + 64].rstrip(b"\0").hex()
                                                                    for i in range(0, 0x540, 64)]
            check(adv is not None and any(x.startswith(sjis(ADVICE_STUB)) for x in adv)
                  and u16(g, ACTIVE_MAP_SCRIPT) == 240, "row %d: the advice is script 240's box (active %d)"
                  % (row, u16(g, ACTIVE_MAP_SCRIPT)))
            r.shot("guide_advice_%d" % row)
            wait_idle(r)
            got = talk_to(r, slot, row)                      # Any tips?
            check(got is not None, "row %d: the guide talks again" % row)
            boxes_until(r, 0x10)
            g.route("4:down,10:none,4:cross,16:none")
            g.advance(30)
            check(op(g) in (0x1A, 0x10) and u16(g, ACTIVE_MAP_SCRIPT) == stock,
                  "row %d: tips run his stock talk (script %d active, op %02x)" % (row, u16(g, ACTIVE_MAP_SCRIPT), op(g)))
            wait_idle(r)
            got = talk_to(r, slot, row)                      # Bye.
            check(got is not None, "row %d: and again" % row)
            boxes_until(r, 0x10)
            g.route("4:down,10:none,4:down,10:none,4:cross,16:none")
            ended = False
            for _ in range(60):
                if r.f.i32(IS_SCRIPT_PAUSED) == 1:
                    ended = True
                    break
                g.advance(2)
            check(ended, "row %d: Bye ends the talk" % row)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "guide")


def rows_walk(r, on):
    g, f, check = r.g, r.f, r.check
    boxes = {}
    for row, (stock, served) in ROWS.items():
        g.warp(row, 0)
        g.advance(60)
        sid = u16(g, CURRENT_SCRIPT_ID)
        check(sid == (served if on else stock), "row %d: CURRENT_SCRIPT_ID %d (want %d)" % (row, sid, served if on else stock))
        placed = [(s, f.npc(s)) for s in range(record_count(row)) if f.npc(s)]   # the room's records
        print("MEASURE row %d NPCs: %s" % (row, [(s, n["type"], n["script"]) for s, n in placed]), flush=True)
        check(placed, "row %d: its stock NPCs are placed" % row)
        for s, n in placed:
            got = talk(r, s, row)
            if got is None:                   # once more: the approach can be blocked by the partner
                got = talk(r, s, row)
            if got is None and (row, s) in UNREACHABLE:
                print("SKIP row %d slot %d (type %d): no floor cell within its reach" % (row, s, n["type"]), flush=True)
                continue
            check(got is not None, "row %d slot %d (type %d): a talk opened a text box" % (row, s, n["type"]))
            if got:
                rows, active, frames = got
                print("MEASURE row %d slot %d: active script %d, %d frames to the box" % (row, s, active, frames),
                      flush=True)
                check(active == stock, "row %d slot %d: the box came from stock script %d (%d)" % (row, s, stock, active))
                boxes["%d/%d" % (row, s)] = rows
            wait_idle(r)
    # the exit cell: section 0x33 of row 218 leaves for the town
    g.warp(218, 0)
    g.advance(60)
    from dw_tables import Disc
    from newmap_engine import tile_of  # noqa: F401  (the inverse is below)
    d = Disc(os.path.join(ROOT, "disc", "Digimon World (USA).bin"))
    hd = d.read("ROOM08.MAP")
    _, hcol = struct.unpack_from("<2i", hd, 4 * (struct.unpack_from("<i", hd)[0] // 4 - 2))
    cells = [(i // 100, i % 100) for i in range(10000) if hd[hcol + i] & 0x7F == 0x33]
    check(cells, "ROOM08 has an exit cell 0x33")
    if cells:
        tz, tx = cells[len(cells) // 2]
        wait_idle(r)
        move(g, TAMER, (tx - 50) * 100 + 50, (50 - tz) * 100 - 50)
        end = time.time() + 30
        while time.time() < end and g.current_screen == 218:
            g.advance(30)
        check(g.current_screen != 218, "the exit cell left row 218 (now %d)" % g.current_screen)
    return boxes


def trampolines(a):
    r = Run(a, "house_trampolines", "")
    r.cleanup = getattr(r, "cleanup", lambda: None)
    try:
        r.check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        boxes = rows_walk(r, True)
        os.makedirs(os.path.dirname(KEEP), exist_ok=True)
        json.dump(boxes, open(KEEP, "w"))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return finish(r, "trampolines")


def off(a):
    r = Run(a, "house_off", HOUSE_OFF)
    r.cleanup = getattr(r, "cleanup", lambda: None)
    try:
        r.check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        boxes = rows_walk(r, False)
        kept = json.load(open(KEEP)) if os.path.exists(KEEP) else {}
        r.check(kept, "trampolines ran first and kept its boxes")
        for k, rows in boxes.items():
            row, slot = map(int, k.split("/"))
            if (row, slot) in RANDOM_TALK or k not in kept:
                continue
            r.check(rows == kept[k], "row %d slot %d: the same first box with and without dw.house" % (row, slot))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return finish(r, "off")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("trampolines", "off", "guide"))
    ap.add_argument("--port", type=int, default=18900)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--roster", action="store_true")
    a = ap.parse_args()
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"trampolines": trampolines, "off": off, "guide": guide}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
            print("state.toml restored", flush=True)


if __name__ == "__main__":
    sys.exit(main())
