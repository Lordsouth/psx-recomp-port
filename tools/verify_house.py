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
  advice       With dw.evoguide on for its model: the guide's advice for the seed's Rookie, then a Champion (Greymon)
               and an Ultimate (MetalGreymon), forced as verify_evoguide.py forces them. Every box is read and decoded:
               the intro names the species and level, each of evoguide's targets has "<name>: <points> of 4 met", and
               the last box names its pick ("Right now, it would become ..." or "would not evolve"); an Ultimate is told
               it won't evolve. Screenshots of the first boxes.
  renamon      The 1.5 Digimon pack on (the toggle): its Renamon (renamon_240, `guide = true`) stands in Botamon's
               record in rows 218 and 206 (a pack slot, 180 or more); his talk's menu names him (the speaker's row reads
               Renamon) and his advice opens (script 240); the free heap in each room is printed.
  biyomon      Biyomon (species 163, scriptId 9) stands in row 218 slot 4 at (850, 150) and row 205 slot 3 at (260, 380),
               her model loaded and on screen; the free heap printed. Her talk: with triggers 221 and 224 clear, Fly and
               Sail give her lines and nothing moves (row 218); with 221 set and bits in the purse, Fly opens
               Birdramon's destinations from row 205 and a pick shows her goodbye (speaker Biyomon), takes his price and
               lands on GCAN03; the stock goodbye Birdramon's own flights use is intact behind the IF; with 224
               set, Sail -> Factorial Town lands on row 152.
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
RANDOM_TALK = {(218, 2)}
GUIDE = {(218, 2), (206, 0)}            # the Botamon records: the guide's menu with dw.house on                # Botamon in the small house: one of three random tips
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
    out, prev = b"", ""
    for c in t:
        if c == " " and prev in ".:!?,":       # a space after these is doubled (its glyph's width is theirs)
            out += struct.pack(">H", 0x8140)
        prev = c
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


def talk_to(r, slot, row, tries=5):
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
            active = u16(g, ACTIVE_MAP_SCRIPT)
            adv = script_text(g) if active == 240 else []
            check(active == 240 and adv and adv[0].startswith("Your "),
                  "row %d: the advice is script 240's (active %d, first row %r)" % (row, active, adv[:1]))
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


EVOGUIDE_ON = ('\n[[package]]\nid = "dw.evoguide"\n\n[[feature]]\npackage_id = "dw.evoguide"\nid = "evoguide"\n'
               'enabled = true\n')


def ascii_of(hexrow):
    """A text row (fullwidth Shift-JIS pairs, control codes below 0x20 with one operand byte) as ASCII."""
    b, out, i = bytes.fromhex(hexrow), "", 0
    inv = {0x8140: " ", 0x8142: ".", 0x8143: ",", 0x8146: ":", 0x8147: ";", 0x8149: "!", 0x8175: "'", 0x817C: "-",
           0x817B: "+", 0x8181: "=", 0x8148: "?"}
    while i < len(b):
        if b[i] < 0x20:
            i += 2
            continue
        if b[i] >= 0x80 and i + 1 < len(b):
            w = b[i] << 8 | b[i + 1]
            out += (chr(65 + w - 0x8260) if 0x8260 <= w <= 0x8279 else chr(97 + w - 0x8281) if 0x8281 <= w <= 0x829A
                    else chr(48 + w - 0x824F) if 0x824F <= w <= 0x8258 else inv.get(w, "#"))
            i += 2
        else:
            out += chr(b[i])
            i += 1
    return out


def box_rows(g):
    """The open box's text rows as ASCII (the speaker's row left out), each cut at its row end (0D): a shorter row
    leaves the longer one's tail behind it in the buffer."""
    buf = g.d.read(*TEXT_LINES)
    return [ascii_of(buf[i:i + 64].split(bytes([0x0D]))[0].hex()) for i in range(64, 256, 64)]


MAP_SCRIPT_PTR = 0x80134FB4


def script_text(g):
    """The text of the script in the buffer, section 0 (script 240): each `1A` page's rows as ASCII, in order. The
    advice is read from the bytecode the game runs, not from the text box's line buffer, which holds the next page
    ahead of the one shown."""
    base = struct.unpack("<I", g.d.read(MAP_SCRIPT_PTR, 4))[0]
    blob = g.d.read(base, 0x4000)
    start = struct.unpack_from("<H", blob, 4)[0]          # entry 0: {section 0, offset}
    rows, i = [], start
    while i < len(blob) - 1:
        opc = blob[i]
        if opc == 0x1B:
            i += 2
        elif opc == 0x1A:
            j = blob.index(bytes([0x0D, 0, 0, 0]), i + 2)
            rows += [ascii_of(x.hex()) for x in blob[i + 2:j].split(bytes([0x0D, 0]))]
            i = j + 4
        else:
            break                                           # FF 00: the end
    return rows


def advice_text(r, slot, row, shots=""):
    """Ask the guide for his advice: once script 240 is active its text is decoded from the buffer (script_text), then
    its pages are pressed through (screenshots of the first few) to the talk's end."""
    g = r.g
    if talk_to(r, slot, row) is None or boxes_until(r, 0x10) is None:
        return None
    g.route("4:cross,16:none")
    for _ in range(60):
        if u16(g, ACTIVE_MAP_SCRIPT) == 240:
            break
        g.advance(2)
    if u16(g, ACTIVE_MAP_SCRIPT) != 240:
        return None
    rows = script_text(g)
    n = 0
    end = time.time() + 150
    while time.time() < end and r.f.i32(IS_SCRIPT_PAUSED) != 1:
        if op(g) == 0x1A:
            g.advance(20)
            if shots and n < 4:
                r.shot("%s_%d" % (shots, n))
            n += 1
            g.route("4:cross,16:none")
        else:
            g.advance(4)
    return rows


def evoguide(r, args):
    from verify_content import named
    return json.loads(named(r.g, "mod_cmd", name="evoguide", args=args)["reply"])


def check_advice(r, text, label):
    check = r.check
    st = evoguide(r, "state")
    import re
    joined = re.sub(" +", " ", "\n".join(text or []))      # sentences are spaced with two (dw_house.cpp sjis)
    print("MEASURE %s advice (%d rows):\n  %s" % (label, len(text or []), "\n  ".join(text or [])), flush=True)
    level = {1: "a Fresh Digimon", 2: "an In-Training Digimon", 3: "a Rookie", 4: "a Champion", 5: "an Ultimate"}[st["lv"]]
    check(("Your %s is %s." % (st["name"], level)) in joined.replace("\n", " "),
          "%s: the intro names %s, %s" % (label, st["name"], level))
    if not st["thr"]:
        check("evolve any further" in joined.replace("\n", " "), "%s: an Ultimate is told it won't evolve" % label)
        return
    for i in range(st["n"]):
        t = evoguide(r, "t %d" % i)
        check(("%s: %d of 4 met." % (t["name"], t["pts"])) in joined.replace("\n", " "),
              "%s: target %s, %d of 4 met" % (label, t["name"], t["pts"]))
    names = {evoguide(r, "t %d" % i)["t"]: evoguide(r, "t %d" % i)["name"] for i in range(st["n"])}
    want = ("Right now, it would become %s." % names.get(st["pick"], "?")) if st["pick"] != -1 else "Right now, it would not evolve."
    check(want in joined.replace("\n", " "), "%s: the last box: %s" % (label, want))


def advice(a):
    from verify_evoguide import force
    r = Run(a, "house_advice", EVOGUIDE_ON)
    r.cleanup = getattr(r, "cleanup", lambda: None)
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        evoguide(r, "open")
        for label, target in (("rookie", None), ("champion", 5), ("ultimate", 12)):
            if target is not None:
                check(force(g, target), "%s: forced to %d (partner %d)" % (label, target, g.partner_type))
            text = None
            for _ in range(2):                                # a fresh arrival if the first talk does not open
                g.warp(218, 0)
                g.advance(60)
                text = advice_text(r, 2, 218, "advice_" + label)
                if text:
                    break
                wait_idle(r, 40)
            check(text, "%s: the guide gave advice" % label)
            check_advice(r, text, label)
            wait_idle(r)
        evoguide(r, "close")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "advice")


def renamon(a):
    from dw15_verify_common import TOGGLE_ON, launch, toggle_ready
    r = launch(a, "house_renamon", TOGGLE_ON)
    r.cleanup = lambda: None
    g, check = r.g, r.check
    try:
        if not toggle_ready(r):
            return finish(r, "renamon")
        r.f.enter()
        for row, slot in ((218, 2), (206, 0)):
            g.warp(row, 0)
            g.advance(90)
            n = r.f.npc(slot)
            print("MEASURE row %d: guide %s, free heap %d B" % (row, n, r.f.free_heap()), flush=True)
            check(n and n["type"] >= 180, "row %d: the guide's record is a pack slot (type %s)" % (row, n and n["type"]))
            check(n and r.f.model(n["type"]) is not None, "row %d: his model is loaded" % row)
            got = talk_to(r, slot, row)
            rows = boxes_until(r, 0x10) if got else None
            buf = g.d.read(*TEXT_LINES)
            speaker = ascii_of(buf[0:64].split(bytes([0x0D]))[0].hex())
            check(rows is not None and "Renamon" in speaker, "row %d: his menu is Renamon's (%r)" % (row, speaker))
            r.shot("renamon_%d" % row)
            g.route("4:cross,16:none")
            for _ in range(60):
                if u16(g, ACTIVE_MAP_SCRIPT) == 240:
                    break
                g.advance(2)
            check(u16(g, ACTIVE_MAP_SCRIPT) == 240 and script_text(g)[:1] and script_text(g)[0].startswith("Your "),
                  "row %d: his advice opens" % row)
            wait_idle(r, 60)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "renamon")


BIYOMON_AT = {218: (4, 850, 150), 205: (3, 260, 380)}


def biyomon(a):
    r = Run(a, "house_biyomon", "")
    r.cleanup = getattr(r, "cleanup", lambda: None)
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        r.f.set_trigger(220)                                     # Angemon in row 205: its four models
        for row, (slot, x, z) in BIYOMON_AT.items():
            g.d.write_bytes(bytes([0xAA]) * 0xC4, 0x8013CB50 + 0xC4 * slot)   # a stale slot from the room before
            g.d.write_bytes(bytes([0xAA]) * 0x10, 0x80155828 + 0x68 * slot + 0x58)
            g.warp(row, 0)
            g.advance(90)
            n = r.f.npc(slot)
            rec = g.d.read(0x8013CB50 + 0xC4 * slot, 0xC4)
            check(struct.unpack_from("<i", rec, 4)[0] == 10 and rec[188] == 1
                  and struct.unpack_from("<8h", rec, 132) == (0, -1, -1, -1, -1, -1, -1, -1),
                  "row %d: her slot rewritten whole (waypoint (10, 0, 0), follow mode 1, AI 0 then -1)" % row)
            if row == 205:
                ang = r.f.npc(1)                                 # ROOM10 slot 1: Angemon once recruited (trigger 220)
                check(ang is not None and ang["script"] == 6, "row 205: Angemon placed too, four models (%s)" % ang)
            print("MEASURE row %d slot %d: %s, free heap %d B" % (row, slot, n, r.f.free_heap()), flush=True)
            check(n and n["type"] == 163 and n["script"] == 9, "row %d: Biyomon in slot %d (%s)" % (row, slot, n))
            check(n and n["pos"] and abs(n["pos"][0] - x) < 60 and abs(n["pos"][2] - z) < 60,
                  "row %d: at her spot (%s)" % (row, n and n["pos"]))
            check(r.f.model(163) is not None, "row %d: her model is loaded" % row)
            from field_drive import NPC_BASE, NPC_SIZE
            check(g.d.read(NPC_BASE + NPC_SIZE * slot + 0x35, 1)[0] == 1, "row %d: she is on screen (isOnScreen)" % row)
            move(g, TAMER, x, z - 250)
            g.advance(40)
            r.shot("biyomon_%d" % row)
        biyomon_rides(r)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "biyomon")


MONEY = 0x80134EB8


def clear_trigger(f, n):
    from field_drive import TRIGGER_BASE
    b = f.g.d.read(TRIGGER_BASE + n // 8, 1)[0]
    f.g.d.write_bytes(bytes([b & ~(1 << (n % 8)) & 0xFF]), TRIGGER_BASE + n // 8)


def pick(r, row_index):
    """At an open choice (op 0x10): Down row_index times, then X."""
    g = r.g
    for _ in range(row_index):
        g.route("4:down,10:none")
    g.route("4:cross,16:none")


def speaker_and_rows(g):
    buf = g.d.read(*TEXT_LINES)
    return ascii_of(buf[0:64].split(bytes([0x0D]))[0].hex()), box_rows(g)


def watch_for(r, want_text, timeout=40, press=True):
    """Until a box whose rows hold `want_text` shows (its speaker returned) or `timeout`; X on other boxes."""
    g = r.g
    end = time.time() + timeout
    while time.time() < end:
        if op(g) == 0x1A:
            who, rows = speaker_and_rows(g)
            if any(want_text in x for x in rows):
                return who
            if press:
                g.route("4:cross,16:none")
        else:
            g.advance(6)
    return None


def map_name(g):
    return g.map_record(g.current_screen)["name"]


def biyomon_talk(r, row, slot):
    if talk_to(r, slot, row) is None:
        return False
    return boxes_until(r, 0x10) is not None


DIALOG_OWNER = 0x80134FE6                # CURRENT_DIALOGUE_OWNER: the speaker's scriptId (GAME.md 4.10)


def run_out(r, leave=None, timeout=60, shots=""):
    """Press through the running talk to its end (or until the screen is no longer `leave`): the ops seen, and the
    speakers of the text boxes shown after a CALL_ROUTINE (0x64) began, in order."""
    g = r.g
    ops, after, routine = set(), [], False
    end = time.time() + timeout
    while time.time() < end:
        if leave is not None and g.current_screen != leave:
            break
        if leave is None and r.f.i32(IS_SCRIPT_PAUSED) == 1:
            break
        o = op(g)
        ops.add(o)
        if o == 0x64 and not routine and shots:
            g.advance(30)
            r.shot(shots + "_menu")
        routine = routine or o == 0x64
        if o == 0x1A:
            if routine:
                after.append(g.d.read(DIALOG_OWNER, 1)[0])
                if shots and len(after) == 1:
                    g.advance(20)
                    r.shot(shots + "_goodbye")
            g.route("4:cross,20:none")
        elif o == 0x10 or o == 0x64:
            g.route("4:cross,20:none")
        else:
            g.advance(6)
    return ops, after


def biyomon_rides(r):
    g, f, check = r.g, r.f, r.check
    # gates closed, the small house
    clear_trigger(f, 221), clear_trigger(f, 224)
    g.warp(218, 0)
    g.advance(90)
    m0 = f.i32(MONEY)
    check(biyomon_talk(r, 218, 4), "row 218: Biyomon's talk opens her choice")
    pick(r, 0)                                                   # Fly
    g.advance(20)
    owner = g.d.read(DIALOG_OWNER, 1)[0]
    ops, _ = run_out(r)
    check(owner == 9 and 0x64 not in ops, "Fly with trigger 221 clear: her line (owner %d), no routine" % owner)
    check(g.current_screen == 218 and f.i32(MONEY) == m0, "  and no flight, no bits (screen %d)" % g.current_screen)
    check(biyomon_talk(r, 218, 4), "row 218: her talk again")
    pick(r, 1)                                                   # Sail
    g.advance(20)
    owner = g.d.read(DIALOG_OWNER, 1)[0]
    ops, _ = run_out(r)
    check(owner == 9 and 0x4B not in ops, "Sail with trigger 224 clear: her line (owner %d), no warp" % owner)
    check(g.current_screen == 218, "  and no trip (screen %d)" % g.current_screen)
    # a flight from the grown house's front room
    f.set_trigger(221)
    g.d.write_bytes(struct.pack("<i", 50000), MONEY)
    g.warp(205, 0)
    g.advance(90)
    check(biyomon_talk(r, 205, 3), "row 205: her talk")
    pick(r, 0)                                                   # Fly: routine 10
    ops, after = run_out(r, leave=205, timeout=60, shots="biyomon_fly")
    print("MEASURE Biyomon's flight: ops %s, speakers after the routine %s" % (sorted("%02x" % o for o in ops), after),
          flush=True)
    check(0x64 in ops, "with 221 set, Fly runs Birdramon's routine 10")
    check(after and set(after) == {9}, "her goodbye is hers (speaker ids %s)" % after)
    for _ in range(60):
        if g.tamer_state == 0 and g.current_screen != 205:
            break
        g.advance(30)
    g.advance(60)
    rec = g.map_record(g.current_screen)
    check(rec["file"] == "GCAN03", "the flight landed on %s (%s)" % (rec["file"], rec["name"]))
    check(f.i32(MONEY) == 49000, "Birdramon's price was paid (%d)" % f.i32(MONEY))
    # Birdramon's own flight keeps the stock goodbye: in the running MAPHEAD buffer, 0x4E3's entry points at our body,
    # which sends every pstat 254 but 9 to the stock body at 0x603E, and that body is still Birdramon's (1B 05 ...
    # 58 F7 FE 00). Biyomon's flight above ran the body's IF; the other branch is this JUMP_TO to stock bytes.
    # (His own talk is not driven: his house's record stands where the harness cannot walk into him.)
    mh = g.d.read(0x801B1D30, 0x61A8)                            # MAPHEAD_SCRIPT_BUFFER
    entry = next(2 + 4 * k for k in range(400) if struct.unpack_from("<H", mh, 2 + 4 * k)[0] == 0x4E3)
    body = struct.unpack_from("<H", mh, entry + 2)[0]
    check(body == 0x611A, "0x4E3's entry points at the house's body (0x%x)" % body)
    check(mh[body:body + 4] == bytes([0x19, 0, 0x08, 0]) and mh[body + 4:body + 6] == bytes([0xFE, 9])
          and mh[body + 12:body + 16] == bytes([0x16, 0, 0x3E, 0x60]),
          "  which jumps to 0x603E for any pstat 254 but 9")
    check(mh[0x603E:0x6040] == bytes([0x1B, 5]) and mh[0x6062:0x6066] == bytes([0x58, 0xF7, 0xFE, 0]),
          "  and the stock body there is Birdramon's, intact")
    # a trip
    f.set_trigger(224)
    g.warp(218, 0)
    g.advance(90)
    check(biyomon_talk(r, 218, 4), "row 218: her talk")
    pick(r, 1)                                                   # Sail
    boxes_until(r, 0x10)
    pick(r, 0)                                                   # Factorial Town
    for _ in range(80):
        if g.current_screen == 152 and g.tamer_state == 0:
            break
        g.advance(30)
    check(g.current_screen == 152, "with 224 set, Sail -> Factorial Town landed on row 152 (%d)" % g.current_screen)
    g.warp(218, 0)
    g.advance(90)
    check(biyomon_talk(r, 218, 4), "row 218: her talk")
    pick(r, 1)                                                   # Sail
    boxes_until(r, 0x10)
    pick(r, 1)                                                   # Secret Beach Cave
    for _ in range(80):
        if g.current_screen == 142 and g.tamer_state == 0:
            break
        g.advance(30)
    check(g.current_screen == 142, "Sail -> Secret Beach Cave landed on row 142 (%d)" % g.current_screen)
    # a flight from the small house too
    g.warp(218, 0)
    g.advance(90)
    m1 = f.i32(MONEY)
    check(biyomon_talk(r, 218, 4), "row 218: her talk")
    pick(r, 0)
    ops, after = run_out(r, leave=218, timeout=60)
    for _ in range(60):
        if g.tamer_state == 0 and g.current_screen != 218:
            break
        g.advance(30)
    g.advance(60)
    rec = g.map_record(g.current_screen)
    check(0x64 in ops and set(after) == {9} and rec["file"] == "GCAN03" and f.i32(MONEY) == m1 - 1000,
          "a flight from row 218: her goodbye, GCAN03, his price (%s, %s, %d)" % (after, rec["file"], m1 - f.i32(MONEY)))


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
                want = served if on and (row, s) in GUIDE else stock     # the guide's menu is in the served script
                check(active == want, "row %d slot %d: the box came from script %d (%d)" % (row, s, want, active))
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
            if (row, slot) in RANDOM_TALK or (row, slot) in GUIDE or k not in kept:   # the guide differs by design
                continue
            r.check(rows == kept[k], "row %d slot %d: the same first box with and without dw.house" % (row, slot))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return finish(r, "off")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("trampolines", "off", "guide", "advice", "renamon", "biyomon"))
    ap.add_argument("--dw15", default=None, help="renamon: the 1.5 image (dw15_scratch.DW15_BIN when omitted)")
    ap.add_argument("--port", type=int, default=18900)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--roster", action="store_true")
    a = ap.parse_args()
    if a.dw15 is None:
        import dw15_scratch
        a.dw15 = dw15_scratch.DW15_BIN
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"trampolines": trampolines, "off": off, "guide": guide, "advice": advice, "renamon": renamon, "biyomon": biyomon}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
            print("state.toml restored", flush=True)


if __name__ == "__main__":
    sys.exit(main())
