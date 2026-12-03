#!/usr/bin/env python3
"""Items in the running game (Part 7; docs/superpowers/specs/2026-12-02-items-from-files-design.md, docs/GAME.md 17).

  vram_survey  Where pack item icons can live (GAME.md 17.2). In every scene that draws item icons the whole VRAM is
               dumped twice, 120 frames apart, through the CPU copy (vram_peek) and the GPU's (gl_fbo_peek), into
               <build>/verify_items/vram_<scene>_<n>[_gpu].bin (1024 x 512 little-endian halfwords): the field on three
               maps (row 204, the seed's; row 218, whose four NPC species fill model slots k 0-3; row 131, Gear
               Savanna), the bag open and its Drop, a battle with its item menu open, the
               field after it with the enemy's dropped item, that item's pickup box, the Market Manager's buy and sell
               lists (row 131), the Item Keeper's two panes (row 211). Then the analysis: 16x16 4-bit cells (4 x 16
               halfwords) inside a texture page (x a multiple of 64, y 0 or 256) that are zero in every dump, the bands
               GAME.md 10.3 and the decomp give other users left out, each page's largest zero rectangle and owner, and the decision record GAME.md 17.2 ends with.
               --reuse analyses the dumps already there without a game run.
  stock_probe  What the stock game does with an item id over 127 (GAME.md 17.1), on a scratch copy of the seed's
               cards, nothing saved: the live words ITEM_PARA[130], ITEM_DESCS[130], ITEM_CLUT_DATA[130] and
               ITEM_FUNCTIONS[130]; bag slot 0 set to (130, 1); the bag opened (its cursor starts on slot 0), the cursor
               moved off and back on; screenshots, and whether the game is still running after each step (a dead or
               wedged game is reported, not raised).

  python tools/verify_items.py vram_survey --build <abs build> --seed C:/Users/boura/hdb-world --port 7860
"""
import argparse
import array
import glob
import os
import struct
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dwdbg import CmdError, Dead, Wedge                                         # noqa: E402
from dwgame import kept_state                                                   # noqa: E402
from field_drive import (INVENTORY, IS_SCRIPT_PAUSED, MENU_CURSOR, NPC_BASE, NPC_SIZE, PARTNER_MAX_HP, TAMER,  # noqa: E402
                         TRI_STATE, BATTLE, NPC_MODELS)
from verify_content import ARENA, DD_STRIDE, L, ROOT, Run, tim_image           # noqa: E402
from verify_house import boxes_until, move, wait_idle                     # noqa: E402

ITEM_PARA, ITEM_DESCS, ITEM_CLUT_DATA, ITEM_FUNCTIONS = 0x801269DC, 0x801279DC, 0x80127BDC, 0x80127C88
UI_BOX_DATA, UI_BOX_SIZE = 0x8013D390, 0x24          # UIBoxData[6]: state i16 at +0x12 (include/dw/ui.h)
INVENTORY_POINTER, IS_INVENTORY_INITIALIZED = 0x80134E10, 0x80134E08
DROPPED_ITEMS = 0x8013D4E0                           # DroppedItem[11]: SVECTOR spriteLocation, i32 type, i16 tileX, tileY
TAMER_STATE, TAMER_SUB_STATE = 0x80134C91, 0x80134C92
SCRIPT_STATE_2, SCRIPT_TEXTBOX_MODE, ITEM_MENU_TYPE = 0x80134FFA, 0x80135008, 0x80135011
TRIGGER_BASE = 0x801BDFCD
ACTIVE_INSTRUCTION, DIALOGUE_SELECTION = 0x80134FE8, 0x801BE948   # DialogueSelection: count u16 +8, current +10
BAG = [(0, 5), (4, 3), (15, 1), (38, 4), (26, 1), (71, 1)]   # stock items: heals, a battle disk, food, a chip, an evo item
SHOP_ROW, KEEPER_ROW, START_ROW = 131, 211, 204
NPC_ROW = 218                    # ROOM08, Jijimon's house: four NPC species, model slots k 0-3, so (448, 256) is written      # GIAS06 (the Market Managers, script 126), ROOM02 (script 171)
SHOP_CELL, KEEPER_CELL = (48, 39), (51, 49)        # a counter cell: value 0x52 in GIAS06B.MAP, 0x51 in ROOM02.MAP
STATE = ('\n[[package]]\nid = "psx.enhancement.widescreen"\nversion = "1.0.0"\n\n[[feature]]\n'
         'package_id = "psx.enhancement.widescreen"\nid = "widescreen"\nenabled = true\n[feature.values]\naspect = "16:9"\n')
# GAME.md 10.3's other users of VRAM, never candidates whatever one survey saw: the frame buffers and their CLUTs, the
# map sprites (per map), the NPC model slots (per map), the battle effect slots (per move; also the Card tab's image, the
# chart's icon block and the sliver), the text area, the tile window and the effect and HUD TIMs below it.
OTHER_USERS = [("frame buffers", 0, 0, 320, 512), ("map sprites", 384, 0, 384, 256),
               ("NPC slots k 0-1", 384, 256, 64, 256), ("NPC slots k 2-3", 448, 256, 64, 256),   # model.c: page 0x16 + k/2
               ("NPC slot k 4, SBOY.TIM", 512, 256, 64, 256),
               ("battle EFE slots 0-7, card image", 576, 256, 64, 256),     # battle_effect.c: page 0x19 + i/8
               ("battle EFE slots 8-15, card image", 640, 256, 64, 256), ("text", 704, 256, 64, 256),
               ("tile window", 768, 0, 256, 384), ("effect and HUD TIMs", 768, 384, 256, 128)]


def largest_zero_rect(z):
    """(area, x, y, w, h) of the largest all-True rectangle in the 2D bool array z (histogram stack per row)."""
    best, hist = (0, 0, 0, 0, 0), [0] * z.shape[1]
    for y in range(z.shape[0]):
        hist = [h + 1 if z[y, x] else 0 for x, h in enumerate(hist)]
        stack = []
        for x, h in enumerate(hist + [0]):
            start = x
            while stack and stack[-1][1] >= h:
                start, hh = stack.pop()
                if hh * (x - start) > best[0]:
                    best = (hh * (x - start), start, y - hh + 1, x - start, hh)
            stack.append((start, h))
    return best


def out_dir(a):
    d = os.path.join(a.build, "verify_items")
    os.makedirs(d, exist_ok=True)
    return d


def i16(g, addr):
    return struct.unpack("<h", g.d.read(addr, 2))[0]


def box_state(g, i):
    return i16(g, UI_BOX_DATA + UI_BOX_SIZE * i + 0x12)


def vram_all(g, cmd="vram_peek"):
    """The whole VRAM, 1024 x 512 halfwords row-major, little-endian: 32 peeks of 128 x 128 (the server clamps to 128)."""
    out = bytearray(1024 * 512 * 2)
    for ty in range(0, 512, 128):
        for tx in range(0, 1024, 128):
            rep = g.d.cmd(cmd, x=tx, y=ty, w=128, h=128)
            if (rep["x"], rep["y"], rep["w"], rep["h"]) != (tx, ty, 128, 128):
                raise RuntimeError("%s answered %s for (%d, %d, 128, 128)" % (cmd, (rep["x"], rep["y"], rep["w"], rep["h"]), tx, ty))
            px = array.array("H", bytes.fromhex(rep["hex"]))     # "%04x" per halfword: big-endian pairs
            if sys.byteorder == "little":
                px.byteswap()
            px = px.tobytes()
            for r in range(128):
                at = ((ty + r) * 1024 + tx) * 2
                out[at:at + 256] = px[r * 256:(r + 1) * 256]
    assert len(out) == 1024 * 512 * 2
    return bytes(out)


def dump(r, scene):
    """Two dumps of each copy, 120 frames apart, and a screenshot."""
    d = out_dir(r.a)
    r.shot(scene)
    for n in (1, 2):
        if n == 2:
            r.g.advance(120)
        for kind, cmd in (("", "vram_peek"), ("_gpu", "gl_fbo_peek")):
            try:
                data = vram_all(r.g, cmd)
            except CmdError as e:
                print("NOTE %s: %s refused: %s" % (scene, cmd, e), flush=True)
                continue
            open(os.path.join(d, "vram_%s_%d%s.bin" % (scene, n, kind)), "wb").write(data)
    print("DUMP %s" % scene, flush=True)
    r.scenes.append(scene)


# ---- getting there (each returns with the scene on screen, checked) ---------------------------------------------

def press(g, button, frames=30):
    g.route("6:%s,%d:none" % (button, frames))


def goto_bag(f):
    """Field menu, item 1 (handleGameMenuSelection: TRIANGLE_MENU_STATE 2 -> addInventoryUI): the bag's list and its
    description box open, cursor on slot 0 (createInventoryView resets INVENTORY_POINTER)."""
    g = f.g
    press(g, "triangle", 40)
    f.wait_for(lambda: f.i32(TRI_STATE) == -1, 10)
    for _ in range(8):
        if i16(g, MENU_CURSOR) == 1:
            break
        press(g, "left", 20)
    press(g, "cross", 40)
    return f.check(f.wait_for(lambda: box_state(g, 1) == 1, 10), "the bag is open (its description box up)")


def close_bag(f):
    """Triangle until the field menu the bag returns to is closed too."""
    for _ in range(6):
        if f.g.tamer_state == 0 and f.g.d.read(IS_INVENTORY_INITIALIZED, 1)[0] == 0 and box_state(f.g, 0) == 0:
            return True
        press(f.g, "triangle", 40)
    return f.check(False, "the bag and the field menu closed")


def bag_cursor_to(f, slot):
    """Left/right/up/down a press at a time until INVENTORY_POINTER is `slot` (two columns)."""
    g = f.g
    for _ in range(40):
        p = g.d.read(INVENTORY_POINTER, 1)[0]
        if p == slot:
            return True
        press(g, "down" if slot // 2 > p // 2 else "up" if slot // 2 < p // 2 else "right" if slot > p else "left", 12)
    return False


def drop_from_bag(f, slot):
    """Bag open: the cursor to `slot`, its menu, Drop (ITEM_MENU_SELECTED 3), Yes. tickInventoryUI's case 7 only calls
    removeItem: nothing lands on the field. Returns the bag's (type, amount) at `slot` after."""
    g = f.g
    bag_cursor_to(f, slot)
    press(g, "cross", 30)                       # selectRegularInventory -> createItemOption (box 2)
    f.wait_for(lambda: box_state(g, 2) == 1, 10)
    for _ in range(3):
        press(g, "down", 12)
    press(g, "cross", 30)                       # Drop (droppable == 1 only) -> createDropItemConfirmBox (box 3)
    f.wait_for(lambda: box_state(g, 3) == 1, 10)
    press(g, "left", 12)                        # the box opens on No (DROP_ITEM_SELECTED_OPTION 1); left is Yes
    press(g, "cross", 40)
    f.wait_for(lambda: box_state(g, 3) == 0 and box_state(g, 2) == 0, 10)
    g.advance(10)                               # case 7 calls removeItem the tick after both boxes are gone
    b = f.bag()
    return b[slot], b[30 + slot]


def at_counter(f, row, cell):
    """A shop counter is a cell trigger, not an NPC: a fresh confirm on a cell of value 80-109 runs DG section <value>
    (checkMapInteraction, src/main/tamer.c:707-711; GAME.md 4.2). The keepers stand on wall cells behind it. So: the
    row reached by the game's door code, the tamer put on the cell's centre (GAME.md 3's tile maths), confirm until a
    script runs."""
    g = f.g
    idle = types.SimpleNamespace(g=g, f=f)
    if f.screen() != row:
        g.warp(row)
    wait_idle(idle)
    move(g, TAMER, (cell[0] - 50) * 100 + 50, (50 - cell[1]) * 100 - 50)
    g.advance(10)
    for _ in range(5):
        press(g, "cross", 20)
        if f.i32(IS_SCRIPT_PAUSED) != 1:
            return True
    return f.check(False, "confirm on row %d's counter cell %s starts its section" % (row, cell))


def routine_until(f, pred, timeout=40, choose=None):
    """Inside a CALL_ROUTINE shop or keeper: confirm through its text boxes (SCRIPT_TEXTBOX_MODE 1) until pred();
    at a selection (mode 2) `choose()` presses (default: confirm the highlighted row)."""
    g = f.g
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        mode = g.d.read(SCRIPT_TEXTBOX_MODE, 1)[0]
        if mode == 2 and choose:
            choose()
        else:
            press(g, "cross", 20)
    return pred()


def pick(g, row):
    """At a routine's selection: up or down to `row` (DIALOGUE_SELECTION.current), then confirm."""
    for _ in range(8):
        cur = struct.unpack("<H", g.d.read(DIALOGUE_SELECTION + 10, 2))[0]
        if cur == row:
            break
        press(g, "down" if cur < row else "up", 12)
    press(g, "cross", 30)


def leave_routine(f, timeout=60):
    """Out of a shop or keeper routine to an idle script: confirm at its text (mode 1), the last row at a selection
    (mode 2: Quit; SCRIPT_STATE_2 = next + DIALOGUE_SELECTION.current, src/main/script_textbox.c:979-985), triangle at
    its list (modes 0 and 3)."""
    g = f.g
    end = time.time() + timeout
    while time.time() < end:
        if f.i32(IS_SCRIPT_PAUSED) == 1 and g.tamer_state == 0:
            return True
        mode = g.d.read(SCRIPT_TEXTBOX_MODE, 1)[0]
        if g.d.read(ACTIVE_INSTRUCTION, 1)[0] != 0x64 or mode == 1:
            press(g, "cross", 20)
        elif mode == 2:
            count, cur = struct.unpack("<HH", g.d.read(DIALOGUE_SELECTION + 8, 4))
            press(g, "up" if cur != count - 1 else "cross", 20)
        else:
            press(g, "triangle", 20)
    return f.check(False, "left the routine (script idle)")


def list_open(g, kind):
    """The routine's list is up: ITEM_MENU_TYPE (0 buy, 1 sell, 5 keeper), its state 1 and no text or choice waiting."""
    return (g.d.read(ITEM_MENU_TYPE, 1)[0] == kind and g.d.read(SCRIPT_STATE_2, 1)[0] == 1
            and g.d.read(SCRIPT_TEXTBOX_MODE, 1)[0] in (0, 3))


def goto_shop(f, sell=False):
    """Row 131: the Recycled Goods Market Manager's counter (cells of value 0x52, script 126 section 0x52), "I want a
    regular item" (routine 8, openShop), Buy (or Sell): returns with the list open (ITEM_MENU_TYPE 0 or 1, mode 3)."""
    g = f.g
    g.d.write_bytes(bytes([0xFF]), ITEM_MENU_TYPE)
    if not at_counter(f, SHOP_ROW, SHOP_CELL):
        return False
    boxes_until(types.SimpleNamespace(g=g, f=f), 0x10)          # SET_SELECTION: "I want a regular item" first
    press(g, "cross", 30)
    return f.check(routine_until(f, lambda: list_open(g, 1 if sell else 0), choose=lambda: pick(g, 1 if sell else 0)),
                   "the shop's %s list is open" % ("sell" if sell else "buy"))


def goto_keeper(f):
    """Row 211: the Item Keeper's counter (cells of value 0x51, script 171 section 0x51 -> routine 11,
    tickItemKeeper), its first choice: returns with both panes open (ITEM_MENU_TYPE 5, textbox mode 3). Trigger 51
    (his introduction heard) is set first, else the section only introduces him."""
    g = f.g
    b = g.d.read(TRIGGER_BASE + 51 // 8, 1)[0]
    g.d.write_bytes(bytes([b | 1 << (51 % 8)]), TRIGGER_BASE + 51 // 8)
    g.d.write_bytes(bytes([0xFF]), ITEM_MENU_TYPE)
    if not at_counter(f, KEEPER_ROW, KEEPER_CELL):
        return False
    return f.check(routine_until(f, lambda: list_open(g, 5), choose=lambda: pick(g, 0)), "the Item Keeper's panes are open")


def win_with_drops(r, slots):
    """In battle: every enemy's arena DIGIMON_DATA dropChance (+0x22) 100 and, where it has none, dropItem (+0x21)
    0 (Small Recovery), then each on 1 HP, a partner topped up, confirm per tick until the field is back."""
    g, f = r.g, r.f
    for s in slots:
        t = f.npc(s)["type"]
        row = ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + t * DD_STRIDE
        if g.d.read(row + 0x21, 1)[0] >= 0x80:
            g.d.write_bytes(b"\x00", row + 0x21)
        g.d.write_bytes(bytes([100]), row + 0x22)
    end = time.time() + 240
    left = False
    while time.time() < end:
        if f.gstate() not in BATTLE:
            left = True
            if g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1:
                break
        else:
            for s in slots:
                if i16(g, NPC_BASE + NPC_SIZE * s + 0x4C) > 1:
                    g.d.write_bytes(struct.pack("<h", 1), NPC_BASE + NPC_SIZE * s + 0x4C)
            g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)
        g.route("3:cross,21:none")
    return r.check(left and f.gstate() == 0 and g.tamer_state == 0, "the battle is won and the field is back")


def dropped(g):
    """[(index, type, x, z)] of DROPPED_ITEMS in use."""
    b = g.d.read(DROPPED_ITEMS, 11 * 16)
    out = []
    for i in range(11):
        x, _y, z, _p, t = struct.unpack_from("<4hi", b, i * 16)
        if t & 0xFF != 0xFF:
            out.append((i, t, x, z))
    return out


# ---- the survey ------------------------------------------------------------------------------------------------

def vram_survey(a):
    if not a.reuse:
        for p in glob.glob(os.path.join(out_dir(a), "vram_*.bin")):
            os.remove(p)
        survey_run(a)
    return analyse(a)


def survey_run(a):
    r = Run(a, "items_vram_survey", STATE)
    r.scenes = []
    g, f, check = r.g, r.f, r.check
    try:
        f.enter()
        check(f.screen() == START_ROW, "CONTINUE lands on row %d (on %d)" % (START_ROW, f.screen()))
        f.set_bag(BAG)                              # the seed's bag is empty: icons in every list, one to drop
        dump(r, "field_%d" % f.screen())
        if goto_bag(f):
            dump(r, "bag")
            before = dropped(g)
            b = f.bag()
            if b[0] != 0xFF:
                got = drop_from_bag(f, 0)
                check(got[0] == 0xFF and dropped(g) == before,
                      "Drop from the bag empties slot 0 (was item %d x%d, now %s) and puts nothing on the field "
                      "(DROPPED_ITEMS %s -> %s)" % (b[0], b[30], got, before, dropped(g)))
            close_bag(f)
        g.warp(NPC_ROW)
        wait_idle(r)
        ks = sorted(k for k in (struct.unpack_from("<h", g.d.read(NPC_MODELS + 0x1C * e + 0x16, 2))[0]
                                for e in range(5) if struct.unpack_from("<I", g.d.read(NPC_MODELS + 0x1C * e, 4))[0]))
        check(max(ks or [0]) >= 2, "row %d loads NPC model slots k 2-3 (k %s)" % (NPC_ROW, ks))
        dump(r, "field_%d" % NPC_ROW)
        g.warp(SHOP_ROW)
        wait_idle(r)
        dump(r, "field_%d" % SHOP_ROW)
        if goto_shop(f):
            dump(r, "shop_buy")
        leave_routine(f)
        if goto_shop(f, sell=True):
            dump(r, "shop_sell")
        leave_routine(f)
        if r.battle():
            slots = f.enemies()
            g.advance(600)                          # both sides attack first: battle effects load per move
            press(g, "triangle", 30)                # tamerTickBattle: CANCEL (triangle, US) -> addInventoryUI
            if check(f.wait_for(lambda: box_state(g, 1) == 1, 10), "the battle's item menu is open"):
                dump(r, "battle_bag")
                for _ in range(4):
                    if g.d.read(IS_INVENTORY_INITIALIZED, 1)[0] == 0:
                        break
                    press(g, "triangle", 30)
            if win_with_drops(r, slots):
                g.advance(60)
                items = dropped(g)
                if check(items, "the enemy dropped its item on the field (%s)" % items):
                    dump(r, "dropped")
                    _i, _t, x, z = items[0]
                    move(g, TAMER, x, z)            # checkItemPickup: the tamer's tile within 1 of the item's
                    if check(f.wait_for(lambda: g.d.read(TAMER_STATE, 1)[0] == 7 and
                                        g.d.read(TAMER_SUB_STATE, 1)[0] == 2, 15), "the pickup box is up"):
                        g.advance(15)               # the box's zoom-in
                        dump(r, "pickup")
                    wait_idle(r)
                dump(r, "field_after_battle")
        if goto_keeper(f):
            dump(r, "keeper_left")
            press(g, "right", 30)
            dump(r, "keeper_right")
        leave_routine(f)
        check(r.alive() is None, "the game is still running")
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    print("SCENES %s" % r.scenes, flush=True)
    return r.finish("vram_survey")


def analyse(a):
    """Zero-in-every-dump cells per texture page, then the decision (GAME.md 17.2)."""
    import numpy as np
    d = out_dir(a)
    files = sorted(glob.glob(os.path.join(d, "vram_*.bin")))
    if not files:
        print("RESULT vram_survey: FAIL no dumps in %s" % d, flush=True)
        return 1
    stack = np.stack([np.frombuffer(open(p, "rb").read(), "<u2").reshape(512, 1024) for p in files])
    zero = ~stack.any(axis=0)
    const = (stack == stack[0]).all(axis=0)
    scenes = sorted({os.path.basename(p)[5:].rsplit("_", 2 if p.endswith("_gpu.bin") else 1)[0] for p in files})
    print("ANALYSE %d dumps, scenes %s" % (len(files), scenes))
    from dw_tables import Disc
    w, h, px = tim_image(Disc(os.path.join(ROOT, "disc", "Digimon World (USA).bin")).read("ITEM.TIM"))
    tim = np.frombuffer(px, "<u2").reshape(h, w)
    for p in files:                                   # the dump is right: ITEM.TIM where the recon put it
        v = np.frombuffer(open(p, "rb").read(), "<u2").reshape(512, 1024)
        if not (v[0:h, 320:320 + w] == tim).all():
            print("WARN %s: ITEM.TIM (%dx%d) is not at (320, 0)" % (os.path.basename(p), w, h))
    print("ITEM.TIM image %dx%d halfwords checked at (320, 0) in every dump" % (w, h))
    other = np.zeros((512, 1024), bool)
    for _n, x, y, ww, hh in OTHER_USERS:
        other[y:y + hh, x:x + ww] = True
    free = zero & ~other
    print("halfwords zero in every dump: %d; constant in every dump: %d; zero outside GAME.md 10.3's other users: %d"
          % (zero.sum(), const.sum(), free.sum()))
    cells = {}
    for py in (0, 256):
        for px0 in range(0, 1024, 64):
            got = [(px0 + 4 * cu, py + 16 * cv) for cv in range(16) for cu in range(16)
                   if free[py + 16 * cv:py + 16 * cv + 16, px0 + 4 * cu:px0 + 4 * cu + 4].all()]
            zc = sum(zero[py + 16 * cv:py + 16 * cv + 16, px0 + 4 * cu:px0 + 4 * cu + 4].all()
                     for cv in range(16) for cu in range(16))
            if zc:
                pz = zero[py:py + 256, px0:px0 + 64]
                _a, rx, ry, rw, rh = largest_zero_rect(pz)
                owner = [n for n, x, y, ww, hh in OTHER_USERS if x <= px0 < x + ww and y <= py < y + hh]
                print("page (%4d, %3d): %3d of 256 cells zero in every dump, %3d outside other users; largest zero "
                      "rectangle %dx%d at (%d, %d); owner %s" % (px0, py, zc, len(got), rw, rh, px0 + rx, py + ry,
                                                                 ", ".join(owner) or "none"))
            cells[(px0, py)] = got
    for x in range(0, 1024, 64):                      # a resident 64 x 160 block: image 64x128 then 32 CLUT rows
        for y in list(range(0, 129, 16)) + list(range(256, 353, 16)):
            if free[y:y + 160, x:x + 64].all():
                print("DECISION mode = resident, image = (%d, %d), cells = 127, clut = (%d, %d), clut_per_row = 4"
                      % (x, y, x, y + 128))
                return 0
    best = max(cells, key=lambda k: len(cells[k]))
    clut = [(x, y) for y in range(512) for x in range(0, 1024, 16) if free[y, x:x + 16].all()]
    print("no resident block; the best page outside other users, (%d, %d), has %d free cells; %d free CLUT rows of 16"
          % (best[0], best[1], len(cells[best]), len(clut)))
    if len(cells[best]) >= 32 and len(clut) >= 32:
        print("DECISION mode = per-frame, page %s, cells = %d, clut slots = %d (layout to be read from the lists)"
              % (best, len(cells[best]), len(clut)))
        return 0
    print("BLOCKED fewer than 32 free cells with CLUT rows")
    return 2


# ---- the stock game with an id over 127 ------------------------------------------------------------------------

def stock_probe(a):
    r = Run(a, "items_stock_probe", "")
    g, f, check = r.g, r.f, r.check

    def live(step):
        why = r.alive()
        print("ALIVE after %s: %s" % (step, "yes" if why is None else why), flush=True)
        return why is None
    try:
        f.enter()
        para = g.d.read(ITEM_PARA + 130 * 32, 32)
        desc, func = (struct.unpack("<I", g.d.read(t + 4 * 130, 4))[0] for t in (ITEM_DESCS, ITEM_FUNCTIONS))
        clut = g.d.read(ITEM_CLUT_DATA + 130, 1)[0]
        print("MEASURE ITEM_PARA[130] = %s (name %r, value %d, merit %d, sort %d, itemColor %d, droppable %d)"
              % (para.hex(), para[:20].split(b"\0")[0], *struct.unpack_from("<iHhBB", para, 20)), flush=True)
        print("MEASURE ITEM_DESCS[130] = 0x%08X, ITEM_FUNCTIONS[130] = 0x%08X, ITEM_CLUT_DATA[130] = 0x%02X"
              % (desc, func, clut), flush=True)
        g.d.write_bytes(bytes([130]), INVENTORY)            # slot 0: type 130, amount 1, name cell 0
        g.d.write_bytes(bytes([1]), INVENTORY + 30)
        g.d.write_bytes(bytes([0]), INVENTORY + 60)
        try:
            goto_bag(f)
            g.advance(30)
            r.shot("bag_open_on_130")
            print("MEASURE bag open: pointer %d" % g.d.read(INVENTORY_POINTER, 1)[0], flush=True)
            if live("bag open (cursor on slot 0, its description drawn)"):
                bag_cursor_to(f, 1)
                r.shot("cursor_off")
                bag_cursor_to(f, 0)
                g.advance(30)
                r.shot("cursor_back_on_130")
                live("cursor moved off and back onto item 130")
                close_bag(f)
                live("bag closed")
        except (Dead, Wedge) as e:
            print("MEASURE the game died: %r" % (e,), flush=True)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return r.finish("stock_probe")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("vram_survey", "stock_probe"))
    ap.add_argument("--reuse", action="store_true", help="vram_survey: analyse the dumps already there")
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    a = ap.parse_args()
    with kept_state(a.build):
        return {"vram_survey": vram_survey, "stock_probe": stock_probe}[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())
