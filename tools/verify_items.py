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
  parity       The four item tables at 255 rows in the arena (Part 7 Task 2), no packs: rows 0-127 equal the disc's
               stock bytes and rows 128-254 are as content_items_fill leaves them; no resident code (the executable's
               text, and the overlay window in battle) materialises a stock item table but partnerWillRefuseItem's
               alias (gen_content_core.SITE_KEEP). Then two sessions, the second with the old tables scribbled right
               after the fill (names, prices, descriptions, CLUT bytes, handlers): the bag's screenshot (outside the
               figures' boxes: the tamer's bag animation runs behind it), a Small
               Recovery used in the field and one thrown in battle (each a single +500 HP step), the shop's sell price
               of it (half its stock value) and the end box's drop line of a fight won with drop chance 100 are the
               same in both. FISH's sites are proven statically only (gen_content_core's census and byte checks).

  Pack items (Part 7 Task 5), each with packs/dw.test installed (exhaust: a generated pack of 128 items instead):
  give         `content item give dw.test:item/gem 3` (test builds): the bag stack giveItem's rule makes, value
               128-254; the arena's ITEM_PARA, ITEM_DESCS, ITEM_CLUT and ITEM_FUNCTIONS rows of it; the bag draws its
               name (the pixels that change when the arena name is zeroed equal a stock item's drawing "Test Gem");
               99 more cap the stack at 99. Both content_items.cpp overrides registered and guarded.
  release      Out of the bag and a map loaded: freed; kept in the bag: bound; lying in the field (poke_dropped):
               bound while DROPPED_ITEMS keeps it, freed once the game clears it; picked up first: kept.
  exhaust      127 bind to 128-254 in key order; the 128th is refused with slot_bind's ERROR, counted
               (content.slot.exhausted), and no item row changes.
  keeper       At the Item Keeper the gem's entry in the bag's pane lacks the move flag: a deposit press leaves the bag,
               his counters, cards[] and triggers[] as they were; a stock stack beside it still deposits.
  sell         Sold at the shop: listed at 50, the purse gains 50, triggers 0x180-0x27F unchanged, freed at the next
               map load.

  python tools/verify_items.py vram_survey --build <abs build> --seed C:/Users/boura/hdb-world --port 7860
"""
import argparse
import array
import glob
import os
import re
import shutil
import struct
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dwdbg import CmdError, Dead, Wedge                                         # noqa: E402
from dwgame import kept_state                                                   # noqa: E402
from field_drive import (INVENTORY, IS_SCRIPT_PAUSED, MENU_CURSOR, MONEY, NPC_BASE, NPC_SIZE, PARTNER_MAX_HP,  # noqa: E402
                         TAMER, TRI_STATE, BATTLE, NPC_MODELS)
from mips_reloc import scan_image                                               # noqa: E402
from verify_content import (ARENA, DD_STRIDE, EXE_TEXT, L, OVL_WINDOW, ROOT, TEST_PACK, Run, bind,  # noqa: E402
                            slot_finish, slot_run, tim_image)
from verify_house import boxes_until, move, wait_idle                     # noqa: E402

ITEM_PARA, ITEM_DESCS, ITEM_CLUT_DATA, ITEM_FUNCTIONS = 0x801269DC, 0x801279DC, 0x80127BDC, 0x80127C88
UI_BOX_DATA, UI_BOX_SIZE = 0x8013D390, 0x24          # UIBoxData[6]: state i16 at +0x12 (include/dw/ui.h)
INVENTORY_POINTER, IS_INVENTORY_INITIALIZED = 0x80134E10, 0x80134E08
DROPPED_ITEMS = 0x8013D4E0                           # DroppedItem[11]: SVECTOR spriteLocation, i32 type, i16 tileX, tileY
TAMER_ITEM = 0x8013D4D0                              # TamerItem: WorldItem (SVECTOR, i32 type at +8), time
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
    if not f.check(f.screen() == row, "on row %d for its counter (on %d)" % (row, f.screen())):
        return False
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
    if boxes_until(types.SimpleNamespace(g=g, f=f), 0x10) is None:    # SET_SELECTION: "I want a regular item" first
        return f.check(False, "the shop's section reaches its first choice")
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


def win_with_drops(r, slots, watch=None):
    """In battle: every enemy's arena DIGIMON_DATA dropChance (+0x22) 100 and, where it has none, dropItem (+0x21)
    0 (Small Recovery), then each on 1 HP, a partner topped up, confirm per tick until the field is back. watch(), if
    given, runs every tick while the battle lasts."""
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
            if watch:
                watch()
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


# ---- parity: the item tables in the arena ----------------------------------------------------------------------

ITEM_STOCK = {"ITEM_PARA": (ITEM_PARA, 32), "ITEM_DESCS": (ITEM_DESCS, 4), "ITEM_CLUT": (ITEM_CLUT_DATA, 1),
              "ITEM_FUNCTIONS": (ITEM_FUNCTIONS, 4)}
ITEM_HANDLER = 0x800C4950                            # content_items.h CONTENT_ITEM_HANDLER (handleDoubleFloppy)
ALIAS = (0x800A7458, 0x800A745C)                     # gen_content_core.SITE_KEEP: ITEM_CLUT_DATA + 0x39, kept
SMALL_RECOVERY, HEALING_VALUES = 0, 0x8013435C       # its heal: HEALING_VALUES[0] (handleHPHealingItem)
BTL_END_BOX_TEXT = 0x80073EA0                        # BTL_END_BOX_TEXTBUFFER, 0x400 (battle_hud.c:261-268)
TEXTBOX_LINES_PTR = 0x80134FBC                       # the item list's lines, 64 B each (getTextboxLine)
COMBAT_DATA_PTR = 0x80134D4C                         # CombatData*: FighterData fighter[4] (0x168 B each) first
DISCIPLINE = 0x80138460 + 0x28                      # PARTNER_PARA.discipline: 100 never refuses an id < 0x26
POISON = b"X" * 19 + b"\0"


def item_rows(r, disc):
    """The arena's four item tables: rows 0-127 the disc's stock bytes, rows 128-254 as content_items_fill leaves them
    (a zero ITEM_PARA row with gate 0xFF, ITEM_DESCS its own empty ITEM_DESC_TEXT row, CLUT 0, the handler), the text
    rows and the item slot table clear."""
    g, check = r.g, r.check
    text = ARENA + L["CONTENT_OFF_ITEM_DESC_TEXT"]
    slot_row = {"ITEM_PARA": lambda v: bytes(0x1C) + b"\xff" + bytes(3),
                "ITEM_DESCS": lambda v: struct.pack("<I", text + (v - 128) * L["CONTENT_STRIDE_ITEM_DESC_TEXT"]),
                "ITEM_CLUT": lambda v: b"\0", "ITEM_FUNCTIONS": lambda v: struct.pack("<I", ITEM_HANDLER)}
    for t, (src, s) in ITEM_STOCK.items():
        check(L["CONTENT_STRIDE_" + t] == s and L["CONTENT_ROWS_" + t] == 255, "%s: 255 rows of %d B" % (t, s))
        arena, ref = g.d.read(ARENA + L["CONTENT_OFF_" + t], 255 * s), disc.ex(src, 128 * s)
        bad = [i for i in range(128) if arena[i * s:(i + 1) * s] != ref[i * s:(i + 1) * s]]
        check(not bad, "%s: arena rows 0-127 equal the disc's stock bytes%s" % (t, " (rows %s differ)" % bad[:12] if bad else ""))
        bad = [v for v in range(128, 255) if arena[v * s:(v + 1) * s] != slot_row[t](v)]
        check(not bad, "%s: rows 128-254 as content_items_fill leaves them%s" % (t, " (rows %s differ, row %d %s)" % (
            bad[:12], bad[0], arena[bad[0] * s:(bad[0] + 1) * s].hex()) if bad else ""))
    for t in ("ITEM_SLOT_TABLE", "ITEM_DESC_TEXT"):
        n = L["CONTENT_STRIDE_" + t] * L["CONTENT_ROWS_" + t]
        check(L["CONTENT_ROWS_" + t] == 127 and not any(g.d.read(ARENA + L["CONTENT_OFF_" + t], n)), "%s: 127 rows, clear" % t)


def old_item_refs(g, lo, hi):
    """Resident code in [lo, hi) that materialises an address in a stock item table: [(table, lui, lo)]."""
    tables = {t: (src, 128 * s) for t, (src, s) in ITEM_STOCK.items()}
    return [(t, lui, lo_) for t, lui, _lw, lo_, _low, _tgt in scan_image(g.d.read(lo, hi - lo), lo, tables)]


def scribble(g):
    """The stock tables, dead once relocated: every name the poison, value and merit price 0, every description the
    poison name, every CLUT byte 0x17, every handler NULL. EVOLUTION_ITEM_TARGET (0x80127C5C-0x80127C87) is live."""
    para = bytearray(g.d.read(ITEM_PARA, 128 * 32))
    for i in range(128):
        para[32 * i:32 * i + 20] = POISON
        para[32 * i + 0x14:32 * i + 0x1A] = bytes(6)
    for at in range(0, len(para), 2048):            # the server takes 8 KiB requests, hex-encoded
        g.d.write_bytes(bytes(para[at:at + 2048]), ITEM_PARA + at)
    g.d.write_bytes(struct.pack("<I", ITEM_PARA) * 128, ITEM_DESCS)
    g.d.write_bytes(b"\x17" * 128, ITEM_CLUT_DATA)
    g.d.write_bytes(bytes(128 * 4), ITEM_FUNCTIONS)


def hp(g):
    return i16(g, PARTNER_MAX_HP + 4)


def use_slot0(f, battle):
    """Bag slot 0 used through the item box (option 0, Use: INVENTORY_ACTION 5 -> startFeedingItem or
    startThrowingItem), the bag already open. -> the HP rises of single frames until it has acted (a rise, then the
    tamer idle in the field or the item gone from his hand in battle), and the slot's count after."""
    g = f.g
    g.d.write_bytes(struct.pack("<h", 100), DISCIPLINE)
    g.d.write_bytes(struct.pack("<4h", 9999, 9999, 5000, 5000), PARTNER_MAX_HP)   # a battle hit takes ~1250
    bag_cursor_to(f, 0)
    # tickInventoryUI takes no input while the partner's battle command is 1, so each press is checked and repeated.
    for _ in range(20):                             # selectRegularInventory -> the item box (box 2), on Use
        if box_state(g, 2) == 1:
            break
        press(g, "cross", 20)
    for _ in range(20):                             # selectOptionMenu: Use -> INVENTORY_ACTION 5, the boxes close
        if box_state(g, 2) != 1:
            break
        press(g, "cross", 10)
    def eventual():
        """HP, less in battle the damage still draining into it (FighterData.hpDamageBuffer +0x2E of fighter 0,
        damageTick): a hit lowers it at once and the drain leaves it alone, so only a heal raises it. The game runs
        between two reads, so the buffer is read on both sides of the HP until both reads agree."""
        if not battle:
            return hp(g)
        buf = struct.unpack("<I", g.d.read(COMBAT_DATA_PTR, 4))[0] + 0x2E
        for _ in range(20):
            b0, h, b1 = i16(g, buf), hp(g), i16(g, buf)
            if b0 == b1:
                break
        return h - b1
    rises, last, settle = [], eventual(), 0
    for _ in range(1200):
        g.advance(1)
        now = eventual()
        if now > last:
            rises.append(now - last)
        last = now
        idle = (g.d.read(TAMER_ITEM + 8, 1)[0] == 0xFF) if battle else g.tamer_state == 0
        settle = settle + 1 if rises and idle else 0
        if settle > 30:
            break
    f.shot("used_in_" + ("battle" if battle else "field"))
    return rises, f.bag()[30]


def bag_shot(r):
    """The open bag's screenshot and the boxes of the figures on the map, read just before and after it (Field.figures,
    as Field.slivers leaves them out): the world behind the boxes is still but the tamer loops his bag animation
    (animFrame 2-11, a game tick not always a frame), which no frame count lines up between sessions."""
    boxes = r.f.figures()
    shot = r.shot("bag")
    return shot, boxes + r.f.figures()


def same_but_figures(a, b):
    """-> (equal, pixels compared): two bag screenshots equal outside both sessions' figure boxes."""
    import numpy as np
    from PIL import Image
    ia, ib = (np.asarray(Image.open(s).convert("RGB")) for s, _ in (a, b))
    keep = np.ones(ia.shape[:2], bool)
    sx, sy = ia.shape[1] / 320.0, ia.shape[0] / 240.0
    for x0, y0, x1, y1 in a[1] + b[1]:
        keep[max(0, int(y0 * sy)):max(0, int(y1 * sy) + 1), max(0, int(x0 * sx)):max(0, int(x1 * sx) + 1)] = False
    return ia.shape == ib.shape and bool((ia[keep] == ib[keep]).all()), int(keep.sum())


def sell_price(g, name):
    """The sell list's price of the row naming `name` (calculateItemMenuStrings: name, 0F 00 16 00, four SJIS digits
    or spaces from intToStringSJIS), or None."""
    p = struct.unpack("<I", g.d.read(TEXTBOX_LINES_PTR, 4))[0]
    m = re.search(re.escape(name) + rb"\x0f\x00\x16\x00((?:\x81\x40|\x82[\x4f-\x58]){4})", g.d.read(p, 0x540))
    if not m:
        return None
    d = m.group(1)
    return int("".join(str(d[i + 1] - 0x4F) for i in range(0, 8, 2) if d[i] == 0x82) or "0")


def parity_session(a, disc, poisoned):
    """One session's observations: {bag png, field rises, battle rises, sell price, end box line}. The static checks
    run in the first."""
    r = Run(a, "items_parity_" + ("scribbled" if poisoned else "stock"), "")
    g, f, check = r.g, r.f, r.check
    out = {}
    name = disc.ex(ITEM_PARA + 32 * SMALL_RECOVERY, 20).split(b"\0")[0]
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return r, out
        if poisoned:
            scribble(g)
            print("SCRIBBLED the stock item tables", flush=True)
        else:
            item_rows(r, disc)
        f.enter()
        refs = old_item_refs(g, *EXE_TEXT)
        check(refs == [("ITEM_CLUT",) + ALIAS], "executable text materialises no stock item table but the kept alias "
              "0x%08X/0x%08X (%s)" % (ALIAS + (["%s 0x%08X/0x%08X" % x for x in refs],)))
        f.set_bag(BAG)                              # slot 0: Small Recovery x5
        if goto_bag(f):
            g.advance(30)
            out["bag"] = bag_shot(r)
            out["field"] = use_slot0(f, False)
        close_bag(f)
        if goto_shop(f, sell=True):
            g.advance(20)
            out["sell"] = sell_price(g, name)
            r.shot("shop_sell")
        leave_routine(f)
        if r.battle():
            slots = f.enemies()
            kinds = [f.npc(s)["type"] for s in slots]
            g.advance(120)
            refs = old_item_refs(g, *OVL_WINDOW)
            check(not refs, "battle: no resident overlay code materialises a stock item table (%s)" % refs)
            press(g, "triangle", 30)                # tamerTickBattle: CANCEL (triangle, US) -> addInventoryUI
            if check(f.wait_for(lambda: box_state(g, 1) == 1, 10), "the battle's item menu is open"):
                out["battle"] = use_slot0(f, True)
            seen = []

            def watch():
                t = g.d.read(BTL_END_BOX_TEXT, 0x400).split(b"\0")[0]
                if t and (not seen or seen[-1] != t):
                    seen.append(t)
            if win_with_drops(r, slots, watch):
                drops = [disc.ex(ITEM_PARA + 32 * g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + k * DD_STRIDE + 0x21,
                                                             1)[0], 20).split(b"\0")[0] for k in kinds]
                lines = [t for t in seen if any(d in t for d in drops)]
                out["endbox"] = lines[-1] if lines else None
                print("MEASURE end box: drops %s, line %r" % (drops, out["endbox"]), flush=True)
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    print("MEASURE %s session: %s" % ("scribbled" if poisoned else "stock", {k: v for k, v in out.items() if k != "bag"}),
          flush=True)
    return r, out


def parity(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        raise SystemExit("parity needs an empty packs folder: %s holds %s" % (packs, os.listdir(packs)))
    heal = struct.unpack("<h", disc.ex(HEALING_VALUES, 2))[0]
    half = struct.unpack("<i", disc.ex(ITEM_PARA + 32 * SMALL_RECOVERY + 0x14, 4))[0] >> 1
    r0, stock = parity_session(a, disc, False)
    r0.g.shutdown()
    a.port += 1
    r, bad = parity_session(a, disc, True)
    r.fails[:0] = r0.fails
    check = r.check
    for label, o in (("stock", stock), ("scribbled", bad)):
        for where, want in (("field", 4), ("battle", 3)):
            rises, left = o.get(where, ([], None))
            check(rises == [heal] and left == want, "%s session, %s: the Small Recovery raised HP by %d once (rises %s)"
                  " and slot 0 holds %d (%s)" % (label, where, heal, rises, want, left))
        check(o.get("sell") == half, "%s session: the sell list prices it at %d, half its stock value (%s)"
              % (label, half, o.get("sell")))
    check(stock.get("endbox") and bad.get("endbox") == stock["endbox"] and POISON[:19] not in bad["endbox"],
          "the end box names the stock drop in both sessions (%r, %r)" % (stock.get("endbox"), bad.get("endbox")))
    same, n = same_but_figures(stock["bag"], bad["bag"]) if "bag" in stock and "bag" in bad else (False, 0)
    check(same and n >= 320 * 240 * 9 // 10, "the bag's screenshot with the old tables scribbled equals the stock "
          "session's outside the figures' boxes (%d of %d pixels compared; %s, %s)"
          % (n, 320 * 240, stock.get("bag", ("-",))[0], bad.get("bag", ("-",))[0]))
    return r.finish("parity")


# ---- pack items: the slots, the give verb, the Item Keeper and the shop (Part 7 Task 5) -------------------------

GEM = "dw.test:item/gem"
GEM_DESC = b"A gem the tests give."
ITEM_SLOTS = ARENA + L["CONTENT_OFF_ITEM_SLOT_TABLE"]    # content_slots.h rows: u32 entry, u16 refs, u8 flags
ITEM_MENU_LEFT, ITEM_MENU_RIGHT = 0x80134F68, 0x80134F6C  # ItemMenuBox*: buf +0, itemCount u8 +8, topRow +9, cursor +10
KEEPER_PANE = 0x80134F90                             # MAIN_D_80134F90: the Item Keeper's focus, 0 his pane, 1 the bag's
SHOP_ITEM_TYPE = 0x80134F78
SCRIPT_STATE_PTR = 0x80134FB8                        # ScriptState*: smth[212], cards[33], triggers[100] (script.h:158)
SHOP_TRIGGERS = (TRIGGER_BASE + 0x180 // 8, 0x100 // 8)   # triggers 0x180-0x27F: the shops' stock (script_common.c:719)
OTHER_ROWS = (112, 106)                              # two rows to change map between (verify_content.py slots_free)


def item_row(g, v):
    """Item value v's slot row: (entry index, refs, flags)."""
    return struct.unpack("<IHB", g.d.read(ITEM_SLOTS + (v - 128) * 8, 7))


def give(r, key, n, timeout=30):
    """`content item give <key> <n>` (test builds; made at the next VBlank) -> (value, bag slot, amount) or the refusal
    text, from its `content slot log` line."""
    at = len(r.slot_log())
    got = r.cmd("item give %s %d" % (key, n))
    if not got.startswith("queued"):
        raise RuntimeError("item give: %s" % got.strip())
    want = "item give %s %d " % (key, n)
    end = time.time() + timeout
    while time.time() < end:
        for ln in r.slot_log()[at:].splitlines():
            if ln.startswith(want):
                print("GIVE %s" % ln, flush=True)
                m = re.search(r"-> (\d+) in bag slot (\d+), (\d+)$", ln)
                return tuple(map(int, m.groups())) if m else ln[len(want):]
        time.sleep(0.1)
    raise RuntimeError("the give was never made (%s)" % r.slot_log()[at:])


def give_rule(bag, v, n):
    """giveItem's rule (src/main/item.c:2562-2614), here from the decomp: an existing stack of v grows to at most 99;
    else the first free slot below the bag's size takes (v, n) and the first name cell no slot uses. -> (slot, amount,
    name cell) or None."""
    size, t, a, nm = bag[90], bag[0:30], bag[30:60], bag[60:90]
    for i in range(size):
        if t[i] == v:
            return i, min(99, a[i] + n), nm[i]
    used = {nm[j] for j in range(size) if nm[j] != 0xFF}
    for i in range(size):
        if t[i] == 0xFF:
            return i, n, min(j for j in range(size) if j not in used)
    return None


def poke_dropped(g, k, v, off=(3, 0)):
    """DROPPED_ITEMS[k] written as spawnDroppedItems writes a battle drop (src/main/item.c:2403-2426): type v, the
    sprite on the centre of the tile `off` tiles from the tamer's (y 0), and that tile. The bag's Drop makes none
    (GAME.md 17.2) and a pack item cannot be a battle drop in Phase A. Only the entry is written: the field object that
    draws it (addObject 0x195) is not made, so nothing is drawn; checkItemPickup and the pickup read the entry alone.
    Three tiles off is out of the pickup's reach (within one tile, src/main/tamer.c:618-655). -> the sprite's (x, z)."""
    ptr = struct.unpack("<I", g.d.read(TAMER + 4, 4))[0]
    x, _y, z = struct.unpack("<3i", g.d.read(ptr + 120, 12))
    tx, tz = int(x / 100) + 50 - (x < 0) + off[0], 50 - int(z / 100) - (z > 0) + off[1]   # verify_house.floor_at
    sx, sz = (tx - 50) * 100 + 50, (50 - tz) * 100 - 50
    g.d.write_bytes(struct.pack("<4hi2h", sx, 0, sz, 0, v, tx, tz), DROPPED_ITEMS + 16 * k)
    return sx, sz


def pane(g, which):
    """An item menu box's list: [(id, count byte)] up to its itemCount, or None when the box does not exist."""
    box = struct.unpack("<I", g.d.read(which, 4))[0]
    if not 0x80000000 <= box < 0x80200000:
        return None
    buf, n = struct.unpack("<I", g.d.read(box, 4))[0], g.d.read(box + 8, 1)[0]
    b = g.d.read(buf, 2 * n) if n else b""
    return [(b[2 * i], b[2 * i + 1]) for i in range(n)]


def pane_row(g, which):
    box = struct.unpack("<I", g.d.read(which, 4))[0]
    top, cur = g.d.read(box + 9, 2)
    return top + cur


def pane_to(g, which, row):
    for _ in range(30):
        at = pane_row(g, which)
        if at == row:
            return True
        press(g, "down" if at < row else "up", 12)
    return pane_row(g, which) == row


def story(g):
    """The saved state an Item Keeper deposit of an id >= 128 would write into: smth[0x54..0xD3] (his counters),
    cards[] and triggers[] (include/dw/script.h:158-164)."""
    st = struct.unpack("<I", g.d.read(SCRIPT_STATE_PTR, 4))[0]
    return g.d.read(st + 0x54, 0x80), g.d.read(st + 212, 33), g.d.read(st + 245, 100)


def other_row(g):
    g.warp(OTHER_ROWS[0] if g.current_screen != OTHER_ROWS[0] else OTHER_ROWS[1])


def freed_in_log(r, v, key):
    return "freed item value %d (%s): nothing names it" % (v, key) in open(r.log, encoding="utf-8", errors="replace").read()


def check_overrides(r):
    """Both of content_items.cpp's overrides are registered, guarded by the stock words, with no guard miss."""
    got = {o["id"]: o for o in r.g.d.cmd("func_override")["overrides"]}
    for oid, addr in (("dw.content:item_use", 0x800C4950), ("dw.content:item_keeper", 0x80107444)):
        o = got.get(oid)                         # the inventory lists the physical address
        r.check(o and int(o["addr"], 16) == addr & 0x1FFFFFFF and o["guarded"] and o["guard_misses"] == 0,
                "%s is registered at 0x%08X, guarded, no guard miss (%s)" % (oid, addr, o))
    return got


def bag_view(r, name):
    """The open bag's screenshot with the figures' boxes read around it (bag_shot)."""
    boxes = r.f.figures()
    p = r.shot(name)
    return p, boxes + r.f.figures()


def pixels(view):
    import numpy as np
    from PIL import Image
    return np.asarray(Image.open(view[0]).convert("RGB"))


def outside_figures(shape, *views):
    import numpy as np
    keep = np.ones(shape[:2], bool)
    sx, sy = shape[1] / 320.0, shape[0] / 240.0
    for v in views:
        for x0, y0, x1, y1 in v[1]:
            keep[max(0, int(y0 * sy)):max(0, int(y1 * sy) + 1), max(0, int(x0 * sx)):max(0, int(x1 * sx) + 1)] = False
    return keep


def name_on_screen(r, v, slot, ref=1):
    """The bag draws the gem's name from its arena row: the open bag with the gem (A); with its arena name zeroed (B),
    the pixels that change are where the name draws; a stock item (`ref`) whose arena row is the gem's row, in the same
    slot and name cell (C), draws the same pixels there. Rows and the slot are put back after."""
    g, f, check = r.g, r.f, r.check
    para = ARENA + L["CONTENT_OFF_ITEM_PARA"]
    row, saved = g.d.read(para + 32 * v, 32), g.d.read(para + 32 * ref, 32)
    views = []
    try:
        for step in ("gem", "blank", "ref"):
            if step == "blank":
                g.d.write_bytes(bytes(20), para + 32 * v)
            if step == "ref":
                g.d.write_bytes(row, para + 32 * v)
                g.d.write_bytes(row, para + 32 * ref)
                g.d.write_bytes(bytes([ref]), INVENTORY + slot)
            if not goto_bag(f):
                return False
            g.advance(30)
            views.append(bag_view(r, "bag_name_" + step))
            close_bag(f)
    finally:
        g.d.write_bytes(row, para + 32 * v)
        g.d.write_bytes(saved, para + 32 * ref)
        g.d.write_bytes(bytes([v]), INVENTORY + slot)
    a, b, c = (pixels(x) for x in views)
    keep = outside_figures(a.shape, *views)
    name = keep & (a != b).any(axis=2)
    check(int(name.sum()) > 0, "the bag draws the gem's name: %d pixels change when its arena name is zeroed (%s, %s)"
          % (int(name.sum()), views[0][0], views[1][0]))
    same = bool((a[name] == c[name]).all())
    return check(same and int(name.sum()) > 0, "and they are the pixels a stock item whose row reads \"Test Gem\" draws "
                 "in the same place (%s)" % views[2][0])


def give_mode(a):
    """`content item give dw.test:item/gem 3`: a bag stack of (v, 3), v 128-254, where giveItem would put it; the
    arena's rows of v; the bag draws its name; 99 more cap the stack at 99."""
    r = slot_run(a, "items_give")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "give")
        check_overrides(r)
        f.enter()
        # A hole at slot 1 and name cells 1, -, 0: giveItem puts the gem in slot 1 with name cell 2.
        g.d.write_bytes(bytes([0, 0xFF, 4] + [0xFF] * 27 + [5, 0, 3] + [0] * 27 + [1, 0xFF, 0] + [0xFF] * 27), INVENTORY)
        bag = f.bag()
        got = give(r, GEM, 3)
        if not check(isinstance(got, tuple), "the give is made (%s)" % (got,)):
            return slot_finish(r, "give")
        v, slot, n = got
        check(128 <= v <= 254, "the gem has value %d, in 128-254" % v)
        want = give_rule(bag, v, 3)
        b = f.bag()
        check(want == (1, 3, 2) and (slot, n) == want[:2] and (b[slot], b[30 + slot], b[60 + slot]) == (v, 3, want[2]),
              "bag slot %d holds (%d, %d), name cell %d, as giveItem's rule puts it (%s)" % (slot, b[slot], b[30 + slot],
                                                                                           b[60 + slot], want))
        check(item_row(g, v)[0] == 1, "its item slot row is bound, entry 1 (%s)" % (item_row(g, v),))
        para = g.d.read(ARENA + L["CONTENT_OFF_ITEM_PARA"] + 32 * v, 32)
        price, merit, sort, gate, drop = struct.unpack_from("<iHhBB", para, 0x14)
        check(para[:20] == b"Test Gem".ljust(20, b"\0") and price == 100 and merit == 0 and sort == 5 and gate == 0xFF
              and drop == 1, "ITEM_PARA[%d]: name \"Test Gem\", price 100, merit 0, sort 5 (misc), gate 0xFF, droppable "
              "(%s)" % (v, para.hex()))
        desc = struct.unpack("<I", g.d.read(ARENA + L["CONTENT_OFF_ITEM_DESCS"] + 4 * v, 4))[0]
        text = ARENA + L["CONTENT_OFF_ITEM_DESC_TEXT"] + (v - 128) * L["CONTENT_STRIDE_ITEM_DESC_TEXT"]
        got_desc = g.d.read(desc, 48) if 0x80000000 <= desc < 0xA0000000 else b""
        check(desc == text and got_desc == GEM_DESC.ljust(48, b"\0"), "ITEM_DESCS[%d] = 0x%08X, its ITEM_DESC_TEXT "
              "row, reading %r" % (v, desc, got_desc.split(b"\0")[0]))
        clut = g.d.read(ARENA + L["CONTENT_OFF_ITEM_CLUT"] + v, 1)[0]
        func = struct.unpack("<I", g.d.read(ARENA + L["CONTENT_OFF_ITEM_FUNCTIONS"] + 4 * v, 4))[0]
        check(clut == 0 and func == ITEM_HANDLER, "ITEM_CLUT[%d] = %d, ITEM_FUNCTIONS[%d] = 0x%08X" % (v, clut, v, func))
        name_on_screen(r, v, slot)
        got = give(r, GEM, 99)
        b = f.bag()
        check(got == (v, slot, 99) and b[slot] == v and b[30 + slot] == 99 and list(b[:30]).count(v) == 1,
              "99 more: the same stack, capped at 99 (%s; bag slot %d (%d, %d))" % (got, slot, b[slot], b[30 + slot]))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "give")


def release(a):
    """The reference rule for items: out of the bag and a map loaded -> free; kept in the bag -> bound; lying in the
    field -> bound while DROPPED_ITEMS keeps it, freed once the game clears it; picked up first -> kept."""
    r = slot_run(a, "items_release")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "release")
        f.enter()
        f.set_bag([])
        v, slot, _n = give(r, GEM, 3)
        if goto_bag(f):
            got = drop_from_bag(f, slot)
            check(got == (0xFF, 0), "Drop empties bag slot %d (%s)" % (slot, got))
        close_bag(f)
        check(item_row(g, v)[0] == 1, "out of the bag, value %d stays bound until a map load (%s)" % (v, item_row(g, v)))
        other_row(g)
        check(item_row(g, v)[0] == 0, "the map load frees it (%s)" % (item_row(g, v),))
        check(freed_in_log(r, v, GEM), "the plan log says it was freed")

        v, slot, _n = give(r, GEM, 3)
        other_row(g)
        row = item_row(g, v)
        check(row[0] == 1 and row[1] >= 1, "kept in the bag: still bound after a map load, refs %d (%s)" % (row[1], row))

        f.set_bag([])                           # only the field names it now
        poke_dropped(g, 0, v)
        check([(k, t) for k, t, _x, _z in dropped(g)] == [(0, v)], "DROPPED_ITEMS[0] holds the gem (%s)" % dropped(g))
        cleared = False
        for i in range(3):
            other_row(g)
            kept = any(t == v for _k, t, _x, _z in dropped(g))
            print("MEASURE map change %d: DROPPED_ITEMS %s" % (i + 1, dropped(g)), flush=True)
            if kept:
                check(item_row(g, v)[0] == 1, "the game kept the field entry over map change %d: still bound" % (i + 1))
                continue
            check(item_row(g, v)[0] == 0, "the game cleared the field entry by map change %d (changeMap's "
                  "clearDroppedItems runs before loadMap): that map load frees it (%s)" % (i + 1, item_row(g, v)))
            cleared = True
            break
        check(cleared, "the game cleared the field entry within three map changes")

        v, slot, _n = give(r, GEM, 1)
        f.set_bag([])
        x, z = poke_dropped(g, 0, v)
        move(g, TAMER, x, z)                    # checkItemPickup: the tamer's tile within 1 of the item's
        if check(f.wait_for(lambda: g.d.read(TAMER_STATE, 1)[0] == 7 and g.d.read(TAMER_SUB_STATE, 1)[0] == 2, 15),
                 "the pickup box is up"):
            g.advance(15)
            r.shot("pickup")
        wait_idle(r)
        b = f.bag()
        check(not dropped(g) and list(b[:30]).count(v) == 1, "picked up: the bag holds the gem, the field nothing (%s)"
              % dropped(g))
        other_row(g)
        check(item_row(g, v)[0] == 1, "picked up before the map change: still bound (%s)" % (item_row(g, v),))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "release")


def exhaust(a):
    """A throwaway pack of 128 items (the gem's file and icon), generated here: 127 bind, to 128-254 in key order; the
    128th is refused loudly and no row changes."""
    src = os.path.join(out_dir(a), "exhaust_pack")
    shutil.rmtree(src, ignore_errors=True)
    gem_dir = os.path.join(TEST_PACK, "items", "gem")
    toml = open(os.path.join(gem_dir, "item.toml"), encoding="utf-8").read()
    os.makedirs(os.path.join(src, "items"))
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.xitems"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    keys = []
    for i in range(128):
        d = os.path.join(src, "items", "g%03d" % i)
        os.makedirs(d)
        with open(os.path.join(d, "item.toml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(toml.replace('name = "Test Gem"', 'name = "Gem %03d"' % i))
        shutil.copy(os.path.join(gem_dir, "icon.tim"), d)
        keys.append("dw.xitems:item/g%03d" % i)
    r = slot_run(a, "items_exhaust", packs={"dw.xitems": src})
    g, check = r.g, r.check
    lo = ARENA + L["CONTENT_OFF_ITEM_PARA"]
    hi = ARENA + L["CONTENT_OFF_ITEM_DESC_TEXT"] + L["CONTENT_ROWS_ITEM_DESC_TEXT"] * L["CONTENT_STRIDE_ITEM_DESC_TEXT"]
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "exhaust")
        got = bind(r, keys[:127])
        check([got[k] for k in keys[:127]] == list(range(128, 255)), "127 bind, to 128-254 in key order (%s ...)"
              % [got[k] for k in keys[:4]])
        check([item_row(g, v)[0] for v in range(128, 255)] == list(range(1, 128)), "every item slot row is bound, "
              "entries 1-127")
        snap = g.d.read(lo, hi - lo)
        c0 = r.counters().get("content.slot.exhausted", 0)
        last = bind(r, keys[127:])[keys[127]]
        check(isinstance(last, str) and "ERROR: all 127 item slots are bound" in last, "the 128th is refused: %s" % last)
        c1 = r.counters().get("content.slot.exhausted", 0)
        check(c1 - c0 == 1, "and counted: content.slot.exhausted rose by %d" % (c1 - c0))
        log = open(r.log, encoding="utf-8", errors="replace").read()
        check("ERROR: all 127 item slots are bound; %s is not bound" % keys[127] in log, "and said on the plan log")
        after = g.d.read(lo, hi - lo)
        changed = [o for o in range(0, len(snap), 4) if snap[o:o + 4] != after[o:o + 4]]
        check(not changed, "no item table row, slot row or description changed (%d words; first %s)"
              % (len(changed), ["0x%05X" % (lo - ARENA + o) for o in changed[:6]]))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    finally:
        shutil.rmtree(src, ignore_errors=True)
    return slot_finish(r, "exhaust")


def keeper(a):
    """The gem in the bag at the Item Keeper: its right-pane entry lacks the move flag 0x80, so a deposit press leaves
    the bag and the saved counters, cards and triggers as they were. The stock stack beside it is deposited first, so the
    gem's entry is checked after a refill too."""
    r = slot_run(a, "items_keeper")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "keeper")
        f.enter()
        f.set_bag([(0, 5)])
        v, slot, _n = give(r, GEM, 3)
        check(slot == 1, "the gem is in bag slot 1 (%d)" % slot)
        if goto_keeper(f):
            g.advance(20)
            right = pane(g, ITEM_MENU_RIGHT) or []
            check(len(right) > 1 and right[0] == (0, 5 | 0x80) and right[1] == (v, 3),
                  "the bag's pane: the stock stack with the move flag, the gem's without (%s)" % right[:3])
            press(g, "right", 20)
            on = f.wait_for(lambda: g.d.read(KEEPER_PANE, 1)[0] == 1, 5) and pane_to(g, ITEM_MENU_RIGHT, 0)
            if check(on, "the bag's pane has the focus, on row 0 (pane %d, row %d)"
                     % (g.d.read(KEEPER_PANE, 1)[0], pane_row(g, ITEM_MENU_RIGHT))):
                c0 = story(g)[0][0]
                press(g, "cross", 30)           # keeperMoveOne, then itemKeeperFillItemList again
                g.advance(10)
                b = f.bag()
                c = story(g)[0][0]
                check((b[0], b[30]) == (0, 4) and c == c0 + 1, "the stock item deposits: bag (%d, %d), his counter %d "
                      "-> %d" % (b[0], b[30], c0, c))
                st = struct.unpack("<I", g.d.read(SCRIPT_STATE_PTR, 4))[0]
                own = g.d.read(st + 0x54 + v, 1)[0]
                check((pane(g, ITEM_MENU_RIGHT) or [None, None])[1] == (v, 3) and own != 0x63,
                      "after that refill the gem's entry still lacks the flag, which stock would set: the byte its flag "
                      "reads, smth[0x54 + %d], is %d, not 99" % (v, own))
                before = story(g)
                if check(pane_to(g, ITEM_MENU_RIGHT, 1), "row 1, the gem (row %d)" % pane_row(g, ITEM_MENU_RIGHT)):
                    press(g, "cross", 30)
                    g.advance(10)
                    b = f.bag()
                    check((b[1], b[31]) == (v, 3), "a deposit press on the gem leaves it in the bag (%d, %d)"
                          % (b[1], b[31]))
                    after = story(g)
                    check(after == before, "and smth[0x54..0xD3], cards[] and triggers[] byte-identical (%s)"
                          % [n for n, x, y in zip(("counters", "cards", "triggers"), before, after) if x != y])
                    r.shot("keeper_gem")
        leave_routine(f)
        o = {o["id"]: o for o in g.d.cmd("func_override")["overrides"]}.get("dw.content:item_keeper", {})
        check(o.get("calls", 0) > 0, "itemKeeperFillItemList went through the override (%s calls)" % o.get("calls"))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "keeper")


def sell(a):
    """The gem sold at the shop: listed at half its price, the purse gains 50, triggers 0x180-0x27F unchanged, and its
    value freed at the next map load."""
    r = slot_run(a, "items_sell")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "sell")
        f.enter()
        f.set_bag([])
        v, slot, _n = give(r, GEM, 1)
        money, trig = f.i32(MONEY), g.d.read(*SHOP_TRIGGERS)
        if goto_shop(f, sell=True):
            g.advance(20)
            check(sell_price(g, b"Test Gem") == 50, "the sell list prices the gem at 50 (%s)" % sell_price(g, b"Test Gem"))
            right = pane(g, ITEM_MENU_RIGHT) or []
            check(right[:1] == [(v, 1 | 0x80)] and pane_row(g, ITEM_MENU_RIGHT) == slot == 0,
                  "row 0 is the gem, sellable (%s)" % right[:2])
            r.shot("shop_sell")
            press(g, "cross", 30)               # createItemMenuAmountBox (UI box 3), amount 1
            if check(f.wait_for(lambda: box_state(g, 3) == 1, 10), "the amount box is up"):
                press(g, "cross", 30)           # sold: MONEY += amount * price, removeItem
                f.wait_for(lambda: f.i32(MONEY) != money, 10)
        leave_routine(f)
        b = f.bag()
        check(f.i32(MONEY) - money == 50, "the purse gained %d (50)" % (f.i32(MONEY) - money))
        check(g.d.read(*SHOP_TRIGGERS) == trig, "triggers 0x180-0x27F unchanged")
        check(v not in b[:30], "the gem left the bag")
        print("MEASURE SHOP_ITEM_TYPE after the routine: %d" % g.d.read(SHOP_ITEM_TYPE, 1)[0], flush=True)
        check(item_row(g, v)[0] == 1, "still bound until a map load (%s)" % (item_row(g, v),))
        other_row(g)
        check(item_row(g, v)[0] == 0 and freed_in_log(r, v, GEM), "the next map load frees it (%s)" % (item_row(g, v),))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "sell")


MODES = {"vram_survey": vram_survey, "stock_probe": stock_probe, "parity": parity, "give": give_mode,
         "release": release, "exhaust": exhaust, "keeper": keeper, "sell": sell}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=MODES)
    ap.add_argument("--reuse", action="store_true", help="vram_survey: analyse the dumps already there")
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    a = ap.parse_args()
    with kept_state(a.build):
        return MODES[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())
