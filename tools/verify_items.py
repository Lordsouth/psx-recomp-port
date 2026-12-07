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
               (content.slot.exhausted), and no item row changes; refused again, the ERROR is not said twice.
  keeper       At the Item Keeper the gem's entry in the bag's pane lacks the move flag: a deposit press leaves the bag,
               his counters, cards[] and triggers[] as they were; a stock stack beside it still deposits.
  sell         Sold at the shop: listed at 50, the purse gains 50, triggers 0x180-0x27F unchanged, freed at the next
               map load.

  Shops (Part 7 Phase C Task 2), packs/dw.test (tonic sold_at the Market Manager, salve merit 30):
  shop_keys    `content shop key` (test builds) on rows 131, 180, 203, 216, 204 and 217 with pstat 24 0-3: each row's
               shop key from the fixed table, none on 204.
  buy          The Market Manager's buy list: 7 stock rows, then the tonic, flag 1; 2 bought (bag +2, purse less 2 unit
               prices, triggers 0x180-0x27F unchanged), one used in the field heals 700, the bought stack bound after a
               map load; a stack of it at 99, and a full bag: flag 0, the amount box refused; every slot pinned (a
               generated pack of 127): 7 rows, the skip line (once, the list reopened), a stock row still sells; an
               unbought listed value freed
               at the next map load.
  merit        Row 141's merit shop: 14 stock rows, then the salve, flag 1; one bought (MERIT -30, bag +1); a stack of
               it at 99 with a free slot: flag 0 and refused, a stock row's stays 1 (the stock quirk).

  Drops (Part 7 Phase C Task 3), packs/dw.test (the tester drops the tonic):
  drop         Three sessions. A session override of Rockmon (row 166's wild Digimon): drop_item the tonic,
               drop_chance 100: the arena row names the tonic's bound value after the fill and after two map loads
               (pinned); a battle won: the end box names it, it lies on the field, picked up it heals 700. The tester:
               its row names the tonic's value, both bound while it is the partner, both freed at one map load once
               let go; every item slot pinned, it binds with dropItem 0xFF and an ERROR. Guaranteed Item Drops on and
               the override without drop_chance: the row's chance 100, the drop still happens.

  Saves (Part 7 Task 7):
  save_strip   [--roster] the gem x3 in bag slot 2 and stock stacks, Save Anywhere: no bag type of 128-254 on the card,
               the record entry items ["2 dw.test:item/gem 3"], format 5, the live bag still holds it; relaunched and
               Continued, slot 2 holds the gem x3 with its name, icon and description.
  stock_load   save_strip's card with dw.core off and no packs: it loads, slot 2 empty, the stock stacks intact, plays.
  missing_pack save_strip's card with no packs: not refused, the log names the kept gem; saved again, the entry keeps
               its line; the pack back, Continue restores it.
  carry        kept lines carried and put back: a full bag keeps them (logged); one whose key the bag holds merges
               (capped at 99, the rest kept); one whose slot is taken goes to the first empty slot; kept lines
               survive savestates loaded after a save, after a Continue, and in a fresh launch.
  kept_toast   a line kept for want of room (full bag) shows the on-screen toast; a load that keeps nothing shows none.
  cap          past 128 lines an entry, the save drops the oldest carried lines (the end of them), with an ERROR.
  side_file    save_strip's card, no packs: a save to a card whose record does not read puts the kept gem line in its
               side file (resolved from the other card's record); unresolvable, the ERROR says so and to keep the record.

  Configurations (any mode; the icon modes are the ones that must hold under all of them): --smooth60 (Smooth 60 FPS
  on, a hidden window; the icon modes also check its in-between images), --wide (16:9 native-wide), --renderer software
  (the launcher's other renderer). --wide and --smooth60 set the native internal resolution, so a texel is a pixel.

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
                         TAMER, TRI_STATE, BATTLE, NPC_MODELS, UP, RIGHT)
from mips_reloc import scan_image                                               # noqa: E402
from verify_content import (AGUMON, ARENA, DD_STRIDE, EXE_TEXT, FIRST_SLOT, L, OVL_WINDOW, PKG, ROOT, TESTER,  # noqa: E402
                            TEST_PACK, Run, bind, bound_item, fresh, setup, slot_table,
                            MEMORY_CARD_ID, install_packs, newest_entry, read_record, relaunch, repack, save_anywhere,
                            save_log, tomllib_load,
                            slot_finish, slot_run, tim_image)
from verify_roster_saves import SAVE_ANYWHERE                                  # noqa: E402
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


def win_with_drops(r, slots, watch=None, keep_pack=False):
    """In battle: every enemy's arena DIGIMON_DATA dropChance (+0x22) 100 and, where it has none, dropItem (+0x21)
    0 (Small Recovery), then each on 1 HP, a partner topped up, confirm per tick until the field is back. watch(), if
    given, runs every tick while the battle lasts. keep_pack: a row whose dropItem is >= 0x80 (a pack item's value) is
    left as the session wrote it, its dropChance too."""
    g, f = r.g, r.f
    for s in slots:
        t = f.npc(s)["type"]
        row = ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + t * DD_STRIDE
        if g.d.read(row + 0x21, 1)[0] >= 0x80:
            if keep_pack:
                continue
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
    print("DECISION mode = borrowed, cell = %s, clut = %s: fewer than 32 free cells with CLUT rows, so a pack icon "
          "borrows Giga Hand's cell and CLUT row for each draw (Task 1's ruling, GAME.md 17.2)" % (CELL, CLUT_AT))
    return 0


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
        if poisoned:                                # nothing undid the scribble, so the session proved something
            para = g.d.read(ITEM_PARA, 128 * 32)
            check(all(para[32 * i:32 * i + 20] == POISON for i in range(128))
                  and g.d.read(ITEM_CLUT_DATA, 128) == b"\x17" * 128 and g.d.read(ITEM_FUNCTIONS, 512) == bytes(512),
                  "the old tables still read as scribbled at the session's end (names, CLUT bytes, handlers)")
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
GEM_ENTRY = sorted(os.listdir(os.path.join(TEST_PACK, "items"))).index("gem") + 1   # entries in key order, from 1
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


WORLD_OBJECTS, RENDER_DROPPED_ITEM = 0x80137418, 0x800C4C78   # WorldObject[128], 12 B: i16 id, i16 instance, tick, render


def drop_object(g, k):
    """The WORLD_OBJECTS row index of (0x195, k), the field object that draws DROPPED_ITEMS[k], or None."""
    b = g.d.read(WORLD_OBJECTS, 128 * 12)
    for i in range(128):
        oid, inst = struct.unpack_from("<hh", b, 12 * i)
        if (oid, inst) == (0x195, k):
            return i
    return None


def poke_dropped(g, k, v, off=(3, 0)):
    """DROPPED_ITEMS[k] made as spawnItem makes one (src/main/item.c:2440-2453): type v, the sprite on the centre of the
    tile `off` tiles from the tamer's (y 0), that tile, and the field object that draws it, addObject(0x195, k, 0,
    renderDroppedItem) (src/main/world_object.c:19-46: the first row whose id is -1). The bag's Drop makes none
    (GAME.md 17.2) and a pack item cannot be a battle drop in Phase A. Three tiles off is out of the pickup's reach
    (within one tile, src/main/tamer.c:618-655). -> the sprite's (x, z)."""
    ptr = struct.unpack("<I", g.d.read(TAMER + 4, 4))[0]
    x, _y, z = struct.unpack("<3i", g.d.read(ptr + 120, 12))
    tx, tz = int(x / 100) + 50 - (x < 0) + off[0], 50 - int(z / 100) - (z > 0) + off[1]   # verify_house.floor_at
    sx, sz = (tx - 50) * 100 + 50, (50 - tz) * 100 - 50
    g.d.write_bytes(struct.pack("<4hi2h", sx, 0, sz, 0, v, tx, tz), DROPPED_ITEMS + 16 * k)
    if drop_object(g, k) is None:
        b = g.d.read(WORLD_OBJECTS, 128 * 12)
        free = next(i for i in range(128) if struct.unpack_from("<h", b, 12 * i)[0] == -1)
        g.d.write_bytes(struct.pack("<hhII", 0x195, k, 0, RENDER_DROPPED_ITEM), WORLD_OBJECTS + 12 * free)
    return sx, sz


def clear_dropped(g, k):
    """deleteDroppedItem(k) (src/main/item.c:2429-2433): its object row freed (id and instance -1) and the type 0xFF."""
    i = drop_object(g, k)
    if i is not None:
        g.d.write_bytes(struct.pack("<hhII", -1, -1, 0, 0), WORLD_OBJECTS + 12 * i)
    g.d.write_bytes(struct.pack("<i", 0xFF), DROPPED_ITEMS + 16 * k + 8)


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


def outside_figures(shape, *views, pad=0):
    import numpy as np
    keep = np.ones(shape[:2], bool)
    sx = sy = shape[0] / 240.0
    ox = wide_x(shape)
    for v in views:
        for x0, y0, x1, y1 in v[1]:
            x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
            keep[max(0, int(y0 * sy)):max(0, int(y1 * sy) + 1),
                 max(0, int(x0 * sx) + ox):max(0, int(x1 * sx) + 1 + ox)] = False
    return keep


def wide_x(shape):
    """Where the 4:3 view's column 0 is in a screenshot: 0, or the native-wide reveal's width (53 at 16:9 native)."""
    return int(shape[1] - 320 * shape[0] / 240.0) // 2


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
        check(item_row(g, v)[0] == GEM_ENTRY, "its item slot row is bound, entry %d (%s)" % (GEM_ENTRY, item_row(g, v)))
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
        check(item_row(g, v)[0] == GEM_ENTRY, "out of the bag, value %d stays bound until a map load (%s)" % (v, item_row(g, v)))
        other_row(g)
        check(item_row(g, v)[0] == 0, "the map load frees it (%s)" % (item_row(g, v),))
        check(freed_in_log(r, v, GEM), "the plan log says it was freed")

        v, slot, _n = give(r, GEM, 3)
        other_row(g)
        row = item_row(g, v)
        check(row[0] == GEM_ENTRY and row[1] >= 1, "kept in the bag: still bound after a map load, refs %d (%s)" % (row[1], row))

        f.set_bag([])                           # only the field names it now
        poke_dropped(g, 0, v)
        check([(k, t) for k, t, _x, _z in dropped(g)] == [(0, v)], "DROPPED_ITEMS[0] holds the gem (%s)" % dropped(g))
        cleared = False
        for i in range(3):
            other_row(g)
            kept = any(t == v for _k, t, _x, _z in dropped(g))
            print("MEASURE map change %d: DROPPED_ITEMS %s" % (i + 1, dropped(g)), flush=True)
            if kept:
                check(item_row(g, v)[0] == GEM_ENTRY, "the game kept the field entry over map change %d: still bound" % (i + 1))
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
        check(item_row(g, v)[0] == GEM_ENTRY, "picked up before the map change: still bound (%s)" % (item_row(g, v),))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "release")


def gem_pack(src, pack, n):
    """A throwaway pack `pack` of n items in folder src (made afresh), each the gem's file and icon renamed "Gem <i>".
    -> its keys, in key order."""
    shutil.rmtree(src, ignore_errors=True)
    gem_dir = os.path.join(TEST_PACK, "items", "gem")
    toml = open(os.path.join(gem_dir, "item.toml"), encoding="utf-8").read()
    os.makedirs(os.path.join(src, "items"))
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "%s"\nversion = "1.0.0"\ncontent_system = "1.0"\n' % pack)
    keys = []
    for i in range(n):
        d = os.path.join(src, "items", "g%03d" % i)
        os.makedirs(d)
        with open(os.path.join(d, "item.toml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(toml.replace('name = "Test Gem"', 'name = "Gem %03d"' % i))
        shutil.copy(os.path.join(gem_dir, "icon.tim"), d)
        keys.append("%s:item/g%03d" % (pack, i))
    return keys


def exhaust(a):
    """A throwaway pack of 128 items (the gem's file and icon), generated here: 127 bind, to 128-254 in key order; the
    128th is refused loudly and no row changes; refused again, the plan log does not repeat it."""
    src = os.path.join(out_dir(a), "exhaust_pack")
    keys = gem_pack(src, "dw.xitems", 128)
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
        again = bind(r, keys[127:])[keys[127]]
        log = open(r.log, encoding="utf-8", errors="replace").read()
        n = log.count("ERROR: all 127 item slots are bound; %s is not bound" % keys[127])
        check(isinstance(again, str) and "ERROR: all 127" in again and n == 1,
              "refused again: the reply says why, the plan log said it once this launch (%d times)" % n)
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
        check(item_row(g, v)[0] == GEM_ENTRY, "still bound until a map load (%s)" % (item_row(g, v),))
        other_row(g)
        check(item_row(g, v)[0] == 0 and freed_in_log(r, v, GEM), "the next map load frees it (%s)" % (item_row(g, v),))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "sell")


# ---- pack items in the stock shops and the merit shop (Part 7 Phase C Task 2) ---------------------------------

TONIC, SALVE = "dw.test:item/tonic", "dw.test:item/salve"      # tonic: sold_at the Market Manager; salve: merit 30
TEST_ITEMS = sorted(os.listdir(os.path.join(TEST_PACK, "items")))
TONIC_ENTRY, SALVE_ENTRY = TEST_ITEMS.index("tonic") + 1, TEST_ITEMS.index("salve") + 1   # dw.test's keys sort first
MARKET_STOCK = [1, 5, 15, 16, 17, 22, 39]          # the Market Manager's regular items (DG 126 sec 0x52 @0614, recon 1.3)
MERIT_STOCK = [3, 12, 23, 24, 25, 26, 27, 28, 84, 91, 93, 94, 96, 117]   # every ITEM_PARA row with meritValue != 0
MERIT = 0x80134FC4                                 # int16 (include/dw/script.h:248)
PARTNER_TYPE, BABY_IDS = 0x801557A8, (1, 2, 15, 16, 29, 30, 43, 44)   # isPartnerBaby: 90% buy prices (sc:1439-1455)
MERIT_ROW, MERIT_CELL = 141, (50, 44)              # GKYO02: cells of value 0x51 at columns 47-52, rows 42-46
PSTAT = 212 + 33 + 100                             # pstats after smth[212], cards[33], triggers[100] (script.h:158-164)
SHOP_LINE = "shop stock:shop/market_manager: %s not listed: " % TONIC


def set_trigger(g, n, on):
    b = g.d.read(TRIGGER_BASE + n // 8, 1)[0]
    g.d.write_bytes(bytes([b | 1 << n % 8 if on else b & ~(1 << n % 8)]), TRIGGER_BASE + n // 8)


def set_pstat(g, n, v):
    st = struct.unpack("<I", g.d.read(SCRIPT_STATE_PTR, 4))[0]
    g.d.write_bytes(bytes([v]), st + PSTAT + n)


def merit_now(g):
    return struct.unpack("<h", g.d.read(MERIT, 2))[0]


def unit_price(g, v):
    """What the buy amount box takes for one of item value v: its arena ITEM_PARA price, x90/100 with a baby partner."""
    price = struct.unpack("<i", g.d.read(ARENA + L["CONTENT_OFF_ITEM_PARA"] + 32 * v + 0x14, 4))[0]
    baby = struct.unpack("<I", g.d.read(PARTNER_TYPE, 4))[0] & 0xFF in BABY_IDS
    return price * 90 // 100 if baby else price


def wrap_ran(r, oid, addr):
    """The shop wrap is registered at addr, guarded by its stock words, no guard miss, and the stock fill ran through it."""
    o = {o["id"]: o for o in r.g.d.cmd("func_override")["overrides"]}.get(oid)
    return r.check(o and int(o["addr"], 16) == addr & 0x1FFFFFFF and o["guarded"] and o["guard_misses"] == 0
                   and o.get("calls", 0) > 0, "%s is registered at 0x%08X, guarded, no guard miss, called (%s)"
                   % (oid, addr, o))


def log_from(r, at=0):
    return open(r.log, encoding="utf-8", errors="replace").read()[at:]


def refused_press(r, which, row, still, label):
    """A flag-0 row: confirm on it opens nothing (no amount box, no choice) and still() is unchanged."""
    g, f = r.g, r.f
    before = still()
    if not r.check(pane_to(g, which, row), "%s: the cursor on row %d" % (label, row)):
        return False
    press(g, "cross", 30)
    g.advance(30)
    return r.check(box_state(g, 3) != 1 and g.d.read(SCRIPT_TEXTBOX_MODE, 1)[0] != 2 and still() == before,
                   "%s: confirm on it opens no amount box or choice and changes nothing" % label)


def shop_keys(a):
    """`content shop key` (test builds) names the global-constraints table's key on each shop row: the six keys only
    the table names are proven without story setup; ROOM07's stall by pstat 24 poked in turn; row 204 none."""
    r = slot_run(a, "items_shop_keys")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "shop_keys")
        f.enter()
        cases = [(131, None, "stock:shop/market_manager"), (180, None, "stock:shop/betamon"),
                 (203, None, "stock:shop/betamon"), (216, None, "stock:shop/item_shop"), (204, None, "none"),
                 (217, 0, "stock:shop/secret_numemon"), (217, 1, "stock:shop/secret_mojyamon"),
                 (217, 2, "stock:shop/secret_mamemon"), (217, 3, "stock:shop/secret_devimon")]
        for row, p24, want in cases:
            if f.screen() != row:
                g.warp(row)
            if p24 is not None:
                set_pstat(g, 24, p24)
            got = r.cmd("shop key").strip()
            check(f.screen() == row and got == want, "row %d%s: %s (%s)" % (
                row, "" if p24 is None else ", pstat 24 = %d" % p24, got, want))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "shop_keys")


def buy(a):
    """The Market Manager's buy list with the tonic sold there (sold_at): the 7 stock rows, then the tonic's bound value,
    flag 1; 2 bought: the bag +2, the purse less 2 unit prices, triggers 0x180-0x27F unchanged, a field use heals 700,
    the bought stack bound after a map load. A stack of it at 99: flag 0, the amount box refused. Every item slot pinned
    (`content slot bind`): 7 rows, the skip line (once a launch: the list reopened says it no more), a stock row still
    sells. A full bag: flag 0, refused, and the listed
    value, never bought, freed at the next map load."""
    src = os.path.join(out_dir(a), "buy_pins")
    pins = gem_pack(src, "dw.xpins", 127)
    r = slot_run(a, "items_buy", packs={"dw.test": TEST_PACK, "dw.xpins": src})
    g, f, check = r.g, r.f, r.check
    money = lambda: f.i32(MONEY)
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "buy")
        f.enter()
        f.set_bag([])
        g.d.write_bytes(struct.pack("<i", 10000), MONEY)
        trig, m0, v = g.d.read(*SHOP_TRIGGERS), money(), None
        if goto_shop(f):
            g.advance(20)
            rows = pane(g, ITEM_MENU_LEFT) or []
            v = rows[7][0] if len(rows) == 8 else None
            check([t for t, _ in rows[:7]] == MARKET_STOCK and v is not None and 128 <= v <= 254 and rows[7][1] == 1
                  and item_row(g, v)[0] == TONIC_ENTRY, "the buy list: the 7 stock rows, then the tonic's bound value, "
                  "flag 1 (%s; slot row %s)" % (rows, item_row(g, v) if v else None))
            r.shot("shop_buy")
            if v and pane_to(g, ITEM_MENU_LEFT, 7):
                press(g, "cross", 30)           # createItemMenuAmountBox (UI box 3), amount 1
                if check(f.wait_for(lambda: box_state(g, 3) == 1, 10), "the amount box is up"):
                    press(g, "up", 20)          # amount 2
                    press(g, "cross", 30)       # MONEY -= 2 * unit, giveItem(v, 2)
                    f.wait_for(lambda: money() != m0, 10)
        leave_routine(f)
        wrap_ran(r, "dw.content:shop_buy", 0x800FA834)
        if v is None:
            return slot_finish(r, "buy")
        b = f.bag()
        unit = unit_price(g, v)
        check((b[0], b[30]) == (v, 2), "the bag holds 2 of it (%d, %d)" % (b[0], b[30]))
        check(m0 - money() == 2 * unit, "the purse lost %d (2 x %d)" % (m0 - money(), unit))
        check(g.d.read(*SHOP_TRIGGERS) == trig, "triggers 0x180-0x27F unchanged after the routine")
        if goto_bag(f):
            rises, left = use_slot0(f, False)
            check(rises == [700] and left == 1, "a bought tonic used in the field: one rise of 700 HP (%s), 1 left (%d)"
                  % (rises, left))
            close_bag(f)
        other_row(g)
        check(item_row(g, v)[0] == TONIC_ENTRY, "the bought stack keeps it bound across a map load (%s)" % (item_row(g, v),))

        g.d.write_bytes(bytes([99]), INVENTORY + 30)          # the stack at 99, free slots beside it
        if goto_shop(f):
            g.advance(20)
            rows = pane(g, ITEM_MENU_LEFT) or []
            check(rows[7:] == [(v, 0)], "a stack of it at 99: its row's flag is 0 (%s)" % rows[7:])
            refused_press(r, ITEM_MENU_LEFT, 7, lambda: (bytes(f.bag()), money()), "the 99 stack")
        leave_routine(f)

        f.set_bag([])                                         # out of the bag, a map load: free
        other_row(g)
        check(item_row(g, v)[0] == 0, "out of the bag, the next map load frees it (%s)" % (item_row(g, v),))
        g.warp(SHOP_ROW)                                      # the last map load before the pins (a sweep frees them)
        got = bind(r, pins)
        check(all(isinstance(got.get(k), int) for k in pins), "127 pins bound: every item slot (%d bound)"
              % sum(isinstance(x, int) for x in got.values()))
        at = len(log_from(r))
        m1 = money()
        if goto_shop(f):
            g.advance(20)
            rows = pane(g, ITEM_MENU_LEFT) or []
            check([t for t, _ in rows] == MARKET_STOCK, "every slot bound: the 7 stock rows only (%s)" % rows)
            lines = [ln for ln in log_from(r, at).splitlines() if SHOP_LINE in ln]
            check(lines, "and the skip line: %s" % (lines[:1],))
            r.shot("shop_pinned")
            if pane_to(g, ITEM_MENU_LEFT, 0):
                press(g, "cross", 30)
                if check(f.wait_for(lambda: box_state(g, 3) == 1, 10), "a stock row still opens the amount box"):
                    press(g, "cross", 30)
                    f.wait_for(lambda: money() != m1, 10)
        leave_routine(f)
        if goto_shop(f):                                      # the list filled again, the pins still bound
            g.advance(20)
            check([t for t, _ in pane(g, ITEM_MENU_LEFT) or []] == MARKET_STOCK, "reopened: the 7 stock rows only")
        leave_routine(f)
        lines = [ln for ln in log_from(r, at).splitlines() if SHOP_LINE in ln]
        check(len(lines) == 1, "the list filled twice: the skip line said once this launch (%d)" % len(lines))
        b = f.bag()
        check((b[0], b[30]) == (MARKET_STOCK[0], 1) and m1 - money() == unit_price(g, MARKET_STOCK[0]),
              "and sells: the bag holds 1 of item %d (%d, %d), the purse lost %d" % (MARKET_STOCK[0], b[0], b[30],
                                                                                    m1 - money()))
        other_row(g)
        bound = sum(1 for x in range(128, 255) if item_row(g, x)[0])
        check(bound == 0, "the next map load frees the pins (%d still bound)" % bound)

        f.set_bag([(i, 1) for i in range(f.bag()[90])])       # every slot taken, no tonic stack
        if goto_shop(f):
            g.advance(20)
            rows = pane(g, ITEM_MENU_LEFT) or []
            v = rows[7][0] if len(rows) == 8 else None
            check(v is not None and rows[7][1] == 0 and item_row(g, v)[0] == TONIC_ENTRY,
                  "a full bag: the tonic is listed with flag 0 (%s)" % rows[7:])
            if v:
                refused_press(r, ITEM_MENU_LEFT, 7, lambda: (bytes(f.bag()), money()), "the full bag")
        leave_routine(f)
        if v:
            check(item_row(g, v)[0] == TONIC_ENTRY, "left without buying: still bound until a map load")
            other_row(g)
            check(item_row(g, v)[0] == 0 and freed_in_log(r, v, TONIC), "the next map load frees the listed value %d "
                  "(%s)" % (v, item_row(g, v)))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    finally:
        shutil.rmtree(src, ignore_errors=True)
    return slot_finish(r, "buy")


def goto_merit(f):
    """Row 141 GKYO02: the merit counter (cells of value 0x51, script 135 section 0x51), trigger 122 set and 116 clear
    (else the section talks of the costume or turns him away), routine 1 (openMeritShop): its text, then its choice's
    row 1, the items: returns with the list open (ITEM_MENU_TYPE 7, mode 3)."""
    g = f.g
    set_trigger(g, 122, True)
    set_trigger(g, 116, False)
    g.d.write_bytes(bytes([0xFF]), ITEM_MENU_TYPE)
    if not at_counter(f, MERIT_ROW, MERIT_CELL):
        return False
    return f.check(routine_until(f, lambda: list_open(g, 7), choose=lambda: pick(g, 1)), "the merit shop's item list is open")


def merit(a):
    """The merit shop's item list with the salve at merit 30: the 14 stock rows, then the salve's bound value, flag 1;
    one bought: MERIT -30, the bag +1. A stack of it at 99 with a free slot: flag 0 and refused, where a stock row in the
    same case keeps the stock flag 1."""
    r = slot_run(a, "items_merit")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "merit")
        f.enter()
        f.set_bag([])
        g.d.write_bytes(struct.pack("<h", 500), MERIT)
        v = None
        if goto_merit(f):
            g.advance(20)
            rows = pane(g, ITEM_MENU_RIGHT) or []
            v = rows[14][0] if len(rows) == 15 else None
            check([t for t, _ in rows[:14]] == MERIT_STOCK and v is not None and 128 <= v <= 254 and rows[14][1] == 1
                  and item_row(g, v)[0] == SALVE_ENTRY, "the merit list: the 14 stock rows, then the salve's bound "
                  "value, flag 1 (%s; slot row %s)" % (rows, item_row(g, v) if v else None))
            r.shot("merit_list")
            if v and pane_to(g, ITEM_MENU_RIGHT, 14):
                press(g, "cross", 30)           # readSelectedItemMerit -> state 0xB, the yes/no choice
                if check(f.wait_for(lambda: g.d.read(SCRIPT_TEXTBOX_MODE, 1)[0] == 2, 10), "the buy choice is up"):
                    pick(g, 0)                  # state 0xC: MERIT -= 30, giveItem(v, 1)
                    f.wait_for(lambda: merit_now(g) != 500, 10)
        leave_routine(f)
        wrap_ran(r, "dw.content:shop_merit", 0x801072C4)
        if v is None:
            return slot_finish(r, "merit")
        b = f.bag()
        check(merit_now(g) == 470 and (b[0], b[30]) == (v, 1), "one bought: MERIT 500 -> %d, the bag (%d, %d)"
              % (merit_now(g), b[0], b[30]))
        f.set_bag([(v, 99), (MERIT_STOCK[0], 99)])
        g.d.write_bytes(struct.pack("<h", 9999), MERIT)
        if goto_merit(f):
            g.advance(20)
            rows = pane(g, ITEM_MENU_RIGHT) or []
            check(rows[14:] == [(v, 0)] and rows[:1] == [(MERIT_STOCK[0], 1)], "stacks of it and of item %d at 99, a "
                  "free slot: its flag is 0, the stock row's stays 1 (%s, %s)" % (MERIT_STOCK[0], rows[:1], rows[14:]))
            refused_press(r, ITEM_MENU_RIGHT, 14, lambda: (bytes(f.bag()), merit_now(g)), "the 99 stack")
        leave_routine(f)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "merit")


# ---- pack items as Digimon drops (Part 7 Phase C Task 3) ---------------------------------------------------------

DROP_SPECIES, DROP_KEY = 108, "stock:digimon/rockmon"   # row 166's wild Digimon that Run.battle() walks into
GUARANTEED_DROPS = ('\n[[package]]\nid = "dw.vanilla.trainer"\nversion = "1.0.0"\n\n[[feature]]\n'
                    'package_id = "dw.vanilla.trainer"\nid = "guaranteed-drops"\nenabled = true\n')   # verify_newmap DROPS


def drop_pack(src, chance):
    """A throwaway pack dw.xdrop in folder src (made afresh): DROP_KEY drops the tonic (drop_chance `chance`, None
    leaves the row's) and names it as its favourite food."""
    shutil.rmtree(src, ignore_errors=True)
    os.makedirs(src)
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.xdrop"\nversion = "1.0.0"\ncontent_system = "1.0"\n[[depends]]\nid = "dw.test"\n'
                 '[override."%s"]\ndrop_item = "%s"\nraise.favorite_food = "%s"\n%s'
                 % (DROP_KEY, TONIC, TONIC, "" if chance is None else "drop_chance = %d\n" % chance))


def dd_row(g, t):
    return g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + t * DD_STRIDE, DD_STRIDE)


def drop_fight(r, v):
    """The bag emptied, a row-166 battle won with keep_pack: the end box names the tonic, DROPPED_ITEMS holds v. ->
    the (x, z) of v's first field entry, or None."""
    g, f, check = r.g, r.f, r.check
    f.set_bag([])
    if not check(r.battle(), "a battle runs"):
        return None
    slots = f.enemies()
    kinds = [f.npc(s)["type"] for s in slots]
    print("MEASURE the battle's enemies: types %s" % kinds, flush=True)
    check(DROP_SPECIES in kinds, "the battle has a %s (type %d) in it (%s)" % (DROP_KEY, DROP_SPECIES, kinds))
    seen = []

    def watch():
        t = g.d.read(BTL_END_BOX_TEXT, 0x400).split(b"\0")[0]
        if t and (not seen or seen[-1] != t):
            seen.append(t)
    if not win_with_drops(r, slots, watch, keep_pack=True):
        return None
    g.advance(60)
    lines = [t for t in seen if b"Test Tonic" in t]
    check(lines, "the end box names it: %r" % (lines[-1] if lines else seen[-3:],))
    items = dropped(g)
    at = [(x, z) for _k, t, x, z in items if t == v]
    check(at, "DROPPED_ITEMS holds value %d (%s)" % (v, items))
    return at[0] if at else None


def drop(a):
    """Pack items as Digimon drops. A session override of DROP_KEY: drop_item the tonic, drop_chance 100 (and the
    tonic as its favourite food, not applied): after the fill the arena row's dropItem is the tonic's bound value, still
    after two map loads (pinned); a row-166 battle won: the end box names it, DROPPED_ITEMS holds it, walked onto it the
    bag gains one, used it heals 700. The tester (drop_item the tonic, no override): bound, its row names the tonic's
    value; held as the partner across a map load, both stay bound; let go, the map load that frees the tester frees the
    tonic. Every item slot pinned, the tester binds with dropItem 0xFF and an ERROR naming both. Guaranteed Item Drops
    on and the override without drop_chance: the row's chance is 100 and the drop still happens."""
    src = os.path.join(out_dir(a), "drop_pack")
    pins_src = os.path.join(out_dir(a), "drop_pins")
    fails = []
    try:
        # 1. the stock override, drop_chance 100
        drop_pack(src, 100)
        r = slot_run(a, "items_drop", packs={"dw.test": TEST_PACK, "dw.xdrop": src})
        g, f, check = r.g, r.f, r.check
        try:
            if check(r.wait_filled(), "dw.content filled the arena"):
                rep = r.report()
                v = bound_item(g, TONIC_ENTRY)
                row = dd_row(g, DROP_SPECIES)
                check(v is not None and row[0x21] == v and row[0x22] == 100, "after the fill %s's dropItem is the "
                      "tonic's bound value %s, its dropChance 100 (%d, %d)" % (DROP_KEY, v, row[0x21], row[0x22]))
                check("not applied yet: %s drop_item" % DROP_KEY not in rep, "the report has no not-applied line for "
                      "drop_item")
                want = "not applied yet: %s raise.favorite_food (a pack item cannot be a favourite food)" % DROP_KEY
                check(want in rep, "the report says: %s" % want)
                f.enter()
                for i in range(2):
                    other_row(g)
                    check(dd_row(g, DROP_SPECIES)[0x21] == v and item_row(g, v)[0] == TONIC_ENTRY,
                          "map change %d: the row still names %s and it is still bound (%s)" % (i + 1, v, item_row(g, v)))
                at = drop_fight(r, v)
                if at:
                    lying = lambda: sum(1 for _k, t, _x, _z in dropped(g) if t == v)
                    n0 = lying()                # both of row 166's Rockmon drop it: one may lie within reach of the other
                    move(g, TAMER, *at)         # checkItemPickup: the tamer's tile within 1 of the item's
                    check(f.wait_for(lambda: g.d.read(TAMER_STATE, 1)[0] == 7 and
                                     g.d.read(TAMER_SUB_STATE, 1)[0] == 2, 15), "the pickup box is up")
                    wait_idle(r)
                    b, got = f.bag(), n0 - lying()
                    check(got >= 1 and (b[0], b[30]) == (v, got), "walked onto it: the bag holds a tonic for each of "
                          "the %d entries picked up (%d, %d)" % (got, b[0], b[30]))
                    if goto_bag(f):
                        rises, left = use_slot0(f, False)
                        check(rises == [700] and left == got - 1, "used in the field: one rise of 700 HP (%s), %d left "
                              "(%d)" % (rises, got - 1, left))
                        close_bag(f)
        except Exception as e:
            check(False, "exception: %r" % (e,))
            r.shot("exception")
        slot_finish(r, "drop (the stock override)")
        fails += r.fails

        # 2. the pack Digimon: the tester names the tonic; then every item slot pinned
        pins = gem_pack(pins_src, "dw.xpins", 127)
        r = slot_run(a, "items_drop_tester", packs={"dw.test": TEST_PACK, "dw.xpins": pins_src})
        g, f, check = r.g, r.f, r.check
        try:
            if check(r.wait_filled(), "dw.content filled the arena"):
                f.enter()
                if g.partner_type != AGUMON:    # the tester borrows AGUM.MMD: the resident model must be that one
                    setup(g, AGUMON)
                fresh(g)
                check(bound_item(g, TONIC_ENTRY) is None, "the tonic is not bound before the tester")
                t = bind(r, [TESTER])[TESTER]
                v = bound_item(g, TONIC_ENTRY)
                check(isinstance(t, int) and v is not None and dd_row(g, t)[0x21] == v,
                      "the tester binds to %s and its dropItem is the tonic's bound value %s" % (t, v))
                bound = [ln for ln in log_from(r).splitlines() if "bound %s to %s" % (TESTER, t) in ln]
                check(bound and "drop_item" not in bound[-1], "its bound line has no not-applied drop_item (%s)"
                      % bound[-1:])
                g.d.write_bytes(struct.pack("<i", t), PARTNER_TYPE)   # held: the partner is the tester
                g.advance(30)
                other_row(g)
                check(slot_table(g)[t - FIRST_SLOT][1] == 1 and item_row(g, v)[0] == TONIC_ENTRY,
                      "a map load with the tester as partner: both stay bound (%s)" % (item_row(g, v),))
                g.d.write_bytes(struct.pack("<i", AGUMON), PARTNER_TYPE)
                g.advance(30)
                other_row(g)
                log = log_from(r)
                check(slot_table(g)[t - FIRST_SLOT][1] == 0 and item_row(g, v)[0] == 0 and
                      "freed Digimon value %d (%s)" % (t, TESTER) in log and freed_in_log(r, v, TONIC),
                      "let go (no tonic in the bag), the map load that frees the tester frees the tonic (%s)"
                      % (item_row(g, v),))
                got = bind(r, pins)
                check(all(isinstance(got.get(k), int) for k in pins), "127 pins bound: every item slot (%d bound)"
                      % sum(isinstance(x, int) for x in got.values()))
                at = len(log_from(r))
                t = bind(r, [TESTER])[TESTER]
                err = "ERROR: %s: drop_item %s not bound, it drops nothing" % (TESTER, TONIC)
                check(isinstance(t, int) and dd_row(g, t)[0x21] == 0xFF and err in log_from(r, at),
                      "every item slot pinned: the tester still binds (%s), dropItem 0xFF, and the log says %s"
                      % (t, err))
        except Exception as e:
            check(False, "exception: %r" % (e,))
            r.shot("exception")
        slot_finish(r, "drop (the pack Digimon)")
        fails += r.fails

        # 3. Guaranteed Item Drops on, the override without drop_chance
        drop_pack(src, None)
        r = slot_run(a, "items_drop_guaranteed", GUARANTEED_DROPS, packs={"dw.test": TEST_PACK, "dw.xdrop": src})
        g, f, check = r.g, r.f, r.check
        try:
            if check(r.wait_filled(), "dw.content filled the arena"):
                from dw_tables import DEFAULT_BIN, Disc
                stock = Disc(DEFAULT_BIN).ex(L["CONTENT_SRC_DIGIMON_DATA"] + DROP_SPECIES * DD_STRIDE + 0x22, 1)[0]
                v = bound_item(g, TONIC_ENTRY)
                row = dd_row(g, DROP_SPECIES)
                check(stock < 100 and v is not None and row[0x21] == v and row[0x22] == 100,
                      "Guaranteed Item Drops: the row's dropChance is 100 (stock %d), its dropItem the tonic %s (%d)"
                      % (stock, v, row[0x21]))
                f.enter()
                drop_fight(r, v)
        except Exception as e:
            check(False, "exception: %r" % (e,))
            r.shot("exception")
        slot_finish(r, "drop (Guaranteed Item Drops)")
        fails += r.fails
    finally:
        shutil.rmtree(src, ignore_errors=True)
        shutil.rmtree(pins_src, ignore_errors=True)
    print("RESULT drop: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


# ---- pack item icons (Part 7 Task 6) -----------------------------------------------------------------------------

BORROWED = 125                       # Giga Hand: the stock cell and CLUT row a pack icon borrows (GAME.md 17.2)
CELL, CLUT_AT = (320 + (BORROWED % 16) * 4, (BORROWED // 16) * 16), (224, 492)   # 4 x 16 halfwords; 16 halfwords
REF = 1                              # Medium Recovery: a stock icon that stands in for the gem's in the reference frames
SLOT_DX, ROW_DY = 0x9A - 0xA, 0x12   # the bag's two columns and its rows (renderInventoryTop, inventory.c:586-592)
CLOCK_BOX = (20, 16, 80, 76)       # the field clock, x -137..-85 and y -100..-48 of the centre (clock.c renderGameClock)
ICON_BAG = [(0, 1), (BORROWED, 1)]  # the cursor's slot 0 a stock item (its bar tints what it covers), Giga Hand slot 1,
GEM_SLOT = 2                        # so the gem lands in slot 2: the left column's second row
EFFECT_BANDS = (576, 256, 128, 256)  # battle effect slots 0-15 (GAME.md 17.2's page table): x, y, w, h


def icon_of_tim(tim):
    """(16 colours, 256 indexes row by row) of a 16x16 4-bit TIM with one CLUT row (content_icons.h)."""
    clut = struct.unpack_from("<16H", tim, 20)
    px = tim[8 + 44 + 12:8 + 44 + 12 + 128]
    return clut, [px[i // 2] >> (4 * (i & 1)) & 15 for i in range(256)]


def stock_icon(item_tim, clut_data, i):
    """(16 colours, 256 indexes) of stock item i: its ITEM.TIM cell with its ITEM_CLUT_DATA row (GAME.md 17)."""
    clut = struct.unpack_from("<16H", item_tim, 20 + 32 * clut_data[i])
    o = 8 + struct.unpack_from("<I", item_tim, 8)[0] + 12
    row = lambda y: item_tim[o + (16 * (i // 16) + y) * 128 + 8 * (i % 16):][:8]
    return clut, [row(k // 16)[(k % 16) // 2] >> (4 * (k & 1)) & 15 for k in range(256)]


def stock_words(item_tim):
    """The borrowed cell's 4 x 16 halfwords and the borrowed CLUT row's 16, as ITEM.TIM holds them (bytes)."""
    o = 8 + struct.unpack_from("<I", item_tim, 8)[0] + 12
    cell = b"".join(item_tim[o + (CELL[1] + y) * 128 + (CELL[0] - 320) * 2:][:8] for y in range(16))
    return cell, item_tim[20 + 32 * (CLUT_AT[1] - 488):][:32]


def icon_fits(cells, icon):
    """Whether each 16x16 of `cells` (..., 3, 16, 16, as sliding_window_view lays them out) shows the icon: each opaque
    colour of its CLUT one screen colour wherever it is used, and per channel in the CLUT's order (two colours with the
    same 5-bit value the same, a smaller one smaller). The screen widens and tints 5-bit colour its own way (inside the
    bag box 24 -> 18, 80 -> 74, 144 -> 141 [run 2026-12-03, icon]), monotonic and the same everywhere, so this holds
    for exactly the icon's pixels under any such mapping and tells the gem from the rock (its colours inverted)."""
    import numpy as np
    clut, idx = icon
    idx = np.array(idx).reshape(16, 16)
    ok, reps = np.ones(cells.shape[:-3], bool), {}
    for c in sorted({clut[i] for i in idx.flat} - {0}):
        ys, xs = np.where(np.isin(idx, [i for i in range(16) if clut[i] == c]))
        g = cells[..., :, ys, xs].astype(np.int32)
        ok &= (g == g[..., :1]).all(axis=(-2, -1))
        reps[c] = g[..., 0]
    cs = list(reps)
    for i, ca in enumerate(cs):
        for cb in cs[i + 1:]:
            for ch in range(3):
                va, vb = ca >> 5 * ch & 31, cb >> 5 * ch & 31
                x, y = reps[ca][..., ch], reps[cb][..., ch]
                ok &= (x < y) if va < vb else (x > y) if va > vb else (x == y)
    return ok


def find_icon(img, icon):
    """[(x, y)]: every place where the screenshot shows the icon (icon_fits)."""
    import numpy as np
    from numpy.lib.stride_tricks import sliding_window_view
    ok = icon_fits(sliding_window_view(img, (16, 16), axis=(0, 1)), icon)
    return [(int(x), int(y)) for y, x in np.argwhere(ok)]


def cell(img, at):
    return img[at[1]:at[1] + 16, at[0]:at[0] + 16]


def check_cell(r, label, a, at, icon, ref=None, what="the frame where a stock item draws the gem's texels there",
               clear=None):
    """The 16x16 at `at` of screenshot a shows the icon (icon_fits) and, with a reference frame, is its 16x16 there
    exactly: opaque and transparent pixels. With `clear` (a frame of the same moment with nothing in the cell: the
    scene behind animates, so a later reference differs there) the transparent pixels are clear's instead."""
    import numpy as np
    fits = bool(icon_fits(np.moveaxis(cell(a, at), 2, 0), icon))
    same = ref is None or bool((cell(a, at) == cell(ref, at)).all())
    if ref is not None and clear is not None:
        see = np.array([icon[0][i] == 0 for i in icon[1]]).reshape(16, 16)
        same = bool((cell(a, at)[~see] == cell(ref, at)[~see]).all() and (cell(a, at)[see] == cell(clear, at)[see]).all())
    return r.check(fits and same, "%s: the 16x16 at %s shows the icon through its CLUT (%s)%s" % (
        label, at, fits, "" if ref is None else ", all 256 pixels as %s (%s)" % (what, same)))


def diff_box(a, b, keep):
    """(x0, y0, x1, y1) around the pixels where screenshots a and b differ (outside the figures), or None."""
    import numpy as np
    ys, xs = np.where((a != b).any(axis=2) & keep)
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if len(xs) else None


def at_slot(gx, gy, slot):
    """The screen place of bag slot `slot`'s icon from Giga Hand's (bag slot 1, ICON_BAG)."""
    return gx + SLOT_DX * ((slot & 1) - 1), gy + ROW_DY * (slot // 2)


def inside(box, outer):
    return box is None or (outer[0] <= box[0] and outer[1] <= box[1] and box[2] <= outer[2] and box[3] <= outer[3])


def vram_put_back(r, words, label):
    """After the frame, VRAM's borrowed cell and row hold ITEM.TIM's words again, in both copies (vram_all)."""
    cell, clut = words
    for cmd in ("vram_peek", "gl_fbo_peek") if gpu_side(r) else ("vram_peek",):
        try:
            v = vram_all(r.g, cmd)
        except CmdError as e:
            r.check(False, "%s: %s refused: %s" % (label, cmd, e))
            continue
        got_cell = b"".join(v[((CELL[1] + y) * 1024 + CELL[0]) * 2:][:8] for y in range(16))
        got_clut = v[(CLUT_AT[1] * 1024 + CLUT_AT[0]) * 2:][:32]
        r.check(got_cell == cell and got_clut == clut, "%s: %s reads the borrowed cell %s and row %s back as ITEM.TIM's "
                "words" % (label, cmd, CELL, CLUT_AT))


def icon_overrides(r):
    """Both icon overrides registered at their functions, guarded, no guard miss; -> {id: inventory row}."""
    got = {o["id"]: o for o in r.g.d.cmd("func_override")["overrides"]}
    for oid, addr in (("dw.content:item_icon", 0x800E5DFC), ("dw.content:item_icon_ot", 0x80098808)):
        o = got.get(oid)
        r.check(o and int(o["addr"], 16) == addr & 0x1FFFFFFF and o["guarded"] and o["guard_misses"] == 0,
                "%s is registered at 0x%08X, guarded, no guard miss (%s)" % (oid, addr, o))
    return got


def icon_calls(r):
    got = icon_overrides(r)
    r.check(all(got.get(k, {}).get("calls", 0) > 0 for k in ("dw.content:item_icon", "dw.content:item_icon_ot")),
            "both icon overrides were called (%s)" % [got.get(k, {}).get("calls") for k in
                                                     ("dw.content:item_icon", "dw.content:item_icon_ot")])
    config_checks(r)


def gpu_side(r):
    """Whether gl_fbo_peek has a GPU copy to read: OpenGL ran (Smooth 60 forces it)."""
    return r.a.smooth60 or r.a.renderer == "opengl"


def config_checks(r):
    """The configuration asked for ran (--smooth60, --wide, --renderer), from the runtime's log, counters and a shot."""
    a = r.a
    log = open(r.log, encoding="utf-8", errors="replace").read()
    want = "opengl" if gpu_side(r) else "software"
    r.check(re.search(r"renderer backend requested: %s\b" % want, log) is not None
            and ("OpenGL context created" in log) == (want == "opengl"),
            "the %s renderer ran (%s)" % (want, re.findall(r"renderer backend requested: [^\n]*", log)))
    if a.smooth60:
        cnt = {k: v for k, v in r.counters().items() if "smooth60" in k}
        r.check("temporal blending" in log and cnt.get("dw.smooth60.passes", 0) > 0,
                "Smooth 60 FPS is active: the temporal-blending line is in the log, its counters %s" % cnt)
    w = pixels((r.shot("config"), []))
    r.check((w.shape[1] > 320) == a.wide, "the screenshot is %d px wide: %s" % (w.shape[1], "native-wide 16:9" if
            a.wide else "4:3"))


def icon_load(r, what, timeout=30):
    """`content item icon <key|stock>` (test builds; made at the next VBlank): VRAM's borrowed cell and row written with
    a pack item's icon (or ITEM.TIM's words again) and left there, so a stock Giga Hand draws it: the field's reference
    frame. -> its log line's tail."""
    at = len(r.slot_log())
    got = r.cmd("item icon %s" % what)
    if not got.startswith("queued"):
        raise RuntimeError("item icon: %s" % got.strip())
    end = time.time() + timeout
    while time.time() < end:
        for ln in r.slot_log()[at:].splitlines():
            if ln.startswith("item icon %s" % what):
                return ln[len("item icon %s" % what):]
        time.sleep(0.1)
    raise RuntimeError("the icon load was never made")


def no_dither(r):
    """The renderer's dithering off (a host option, GL), so drawn pixels are the texels' colours exactly."""
    was = r.g.d.cmd("dithering")["mode"]
    r.check(r.g.d.cmd("dithering", mode=0)["mode"] == 0, "the renderer's dithering is off for exact pixels (was mode %d)"
            % was)
    if r.a.wide or r.a.smooth60:    # the native-wide shot and Smooth 60's pass images are drawn at the internal
        got = r.g.d.cmd("video_set", internal_resolution=1, supersample=1000)    # resolution: native, a texel a pixel
        r.check(got.get("restart") == 0 and got.get("applied_internal_resolution") == 1, "the internal resolution set "
                "to native live (%s)" % got)


def icon_data():
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    item_tim = disc.read("ITEM.TIM")
    clut_data = disc.ex(ITEM_CLUT_DATA, 128)
    gem = icon_of_tim(open(os.path.join(TEST_PACK, "items", "gem", "icon.tim"), "rb").read())
    return item_tim, clut_data, gem


def anchor(r, label, img, giga):
    """The borrowed stock item's icon on screen (find_icon): (x, y) of its one place, or None."""
    hits = find_icon(img, giga)
    if not r.check(len(hits) == 1, "%s: the borrowed stock item's icon (Giga Hand) draws its stock pixels, once (%s)"
                   % (label, hits)):
        return None
    print("MEASURE %s: Giga Hand at %s" % (label, hits[0]), flush=True)
    return hits[0]


def gem_reference(r, put, label):
    """A frame where a stock Giga Hand stands where the gem was (put(True) puts it there, put(False) the gem back) with
    the gem's icon loaded into the borrowed words: what the gem must look like there. -> its view."""
    put(True)
    try:
        got = icon_load(r, GEM)
        r.check(got == " -> loaded", "%s: the gem's icon loaded into the borrowed words (%s)" % (label, got))
        r.g.advance(10)
        return bag_view(r, label)
    finally:
        r.check(icon_load(r, "stock") == " -> loaded", "%s: ITEM.TIM's words put back" % label)
        put(False)
        r.g.advance(5)


def bag_icon_proof(r, v, slot, giga, gem, words, label="bag"):
    """The bag open with ICON_BAG (Giga Hand in slot 1) and the gem in `slot`. Frames: A as is; B the slot holding REF
    whose arena row is the gem's (the same name, colour and count: only the icon differs); C the slot empty; R a stock
    Giga Hand in the slot with the gem's icon loaded (gem_reference). A's 16x16 at the gem's place is R's there; A equals
    B outside that cell; Giga Hand draws its stock pixels, the same as in C (no pack icon drawn); VRAM's borrowed words
    are back after the frame."""
    g = r.g
    para = ARENA + L["CONTENT_OFF_ITEM_PARA"]
    row, saved = g.d.read(para + 32 * v, 32), g.d.read(para + 32 * REF, 32)
    views = []
    try:
        views.append(bag_view(r, label + "_gem"))
        vram_put_back(r, words, label)
        g.d.write_bytes(row, para + 32 * REF)
        g.d.write_bytes(bytes([REF]), INVENTORY + slot)
        g.advance(10)
        views.append(bag_view(r, label + "_ref"))
        g.d.write_bytes(b"\xff", INVENTORY + slot)
        g.advance(10)
        views.append(bag_view(r, label + "_empty"))
        views.append(gem_reference(r, lambda on: g.d.write_bytes(bytes([BORROWED if on else 0xFF]), INVENTORY + slot),
                                   label + "_giga_as_gem"))
    finally:
        g.d.write_bytes(saved, para + 32 * REF)
        g.d.write_bytes(bytes([v]), INVENTORY + slot)
    a, b, c, ref = (pixels(x) for x in views)
    keep = outside_figures(a.shape, *views)
    hit = anchor(r, label, a, giga)
    if not hit:
        return
    at = at_slot(hit[0], hit[1], slot)
    check_cell(r, label, a, at, gem, ref)
    pass_proof(r, label, a, giga, gem, hit, at)
    r.check(bool((cell(a, hit) == cell(c, hit)).all()), "%s: Giga Hand's 16x16 is the same as in the frame with no pack "
            "icon drawn" % label)
    box = diff_box(a, b, keep)
    r.check(box is not None and inside(box, (at[0], at[1], at[0] + 16, at[1] + 16)), "%s: the frame with a stock item "
            "named like the gem in its slot differs only inside the gem's 16x16 (%s, %d pixels compared)"
            % (label, box, int(keep.sum())))
    r.check(find_icon(b, giga) == [hit] and find_icon(c, giga) == [hit], "%s: Giga Hand draws its stock pixels in the "
            "other frames too" % label)


def dump_passes(r, label, frames=3):
    """--smooth60: render_pass_dump of the next `frames` frames that get passes (each frame's own image _00, then the
    images Smooth 60 FPS draws between it and the next), at the native internal resolution no_dither set. -> its folder,
    or None without --smooth60."""
    if not r.a.smooth60:
        return None
    d = os.path.join(r.out, "passes_" + label)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    r.g.d.cmd("render_pass_dump", path=d, count=frames)
    end = time.time() + 30
    while time.time() < end and len({n.split("_")[0] for n in os.listdir(d)}) < frames:
        r.g.advance(2)
    time.sleep(0.5)                                     # the last generation's files written
    return d


def pass_images(d, ref):
    """{generation: [its own image, then its passes]} of a dump_passes folder, each the way up screenshot `ref` is (GL
    textures may read bottom row first)."""
    import numpy as np
    gens = {}
    for n in sorted(os.listdir(d)):
        gens.setdefault(n.split("_")[0], []).append(pixels((os.path.join(d, n), [])))
    first = next(iter(gens.values()))[0].astype(int)
    flip = np.abs(first[::-1] - ref).mean() < np.abs(first - ref).mean() if first.shape == ref.shape else False
    return {k: [x[::-1] if flip else x for x in v] for k, v in gens.items()}


def pass_proof(r, label, ref, giga, gem, hit, at):
    """--smooth60, the bag and the battle menu: Giga Hand at its place and the gem's icon in its cell in every frame's
    image and every in-between one, so a pass never shows the borrowed stock icon where the gem is (a flicker)."""
    import numpy as np
    d = dump_passes(r, label)
    if d is None:
        return
    gens = pass_images(d, ref)
    bad, n = [], 0
    for k, imgs in gens.items():
        for i, img in enumerate(imgs):
            n += i > 0
            if find_icon(img, giga) != [hit] or not bool(icon_fits(np.moveaxis(cell(img, at), 2, 0), gem)):
                bad.append("%s_%02d" % (k, i))
    r.check(n and not bad, "%s, Smooth 60 FPS: %d frames' own images and %d in-between images each show Giga Hand at %s "
            "and the gem's icon at %s (not: %s)" % (label, len(gens), n, hit, at, bad))


def field_pass_proof(r, d, a, c, boxes):
    """--smooth60, the field (the icons drawn scaled, so compared, not matched): in each dumped frame its in-between
    images equal its own image inside the gem's and Giga Hand's drawings, and its own image there is not the frame
    without the gem (the gem is drawn)."""
    if d is None:
        return
    gens = pass_images(d, a)
    bad, n = [], 0
    for k, imgs in gens.items():
        for j, (x0, y0, x1, y1) in enumerate(boxes):    # boxes[0] the gem's
            own = imgs[0][y0:y1, x0:x1]
            if j == 0 and (own == c[y0:y1, x0:x1]).all():
                bad.append("%s_00 at %s" % (k, (x0, y0)))
            for i, img in enumerate(imgs[1:], 1):
                n += 1
                if not (img[y0:y1, x0:x1] == own).all():
                    bad.append("%s_%02d at %s" % (k, i, (x0, y0)))
    r.check(n and not bad, "field, Smooth 60 FPS: %d in-between images equal their frame's own image inside the gem's "
            "and Giga Hand's drawings %s, and each frame draws the gem (not: %s)" % (n // len(boxes), boxes, bad))


def icon_mode(a):
    """The gem's icon in the bag, the shop's sell list and on the field, each beside the borrowed stock item's."""
    import numpy as np
    item_tim, clut_data, gem = icon_data()
    giga, words = stock_icon(item_tim, clut_data, BORROWED), stock_words(item_tim)
    r = slot_run(a, "items_icon")
    g, f, check = r.g, r.f, r.check
    no_dither(r)
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "icon")
        icon_overrides(r)
        f.enter()
        f.set_bag(ICON_BAG)
        v, slot, _n = give(r, GEM, 3)
        check(slot == GEM_SLOT, "the gem is in bag slot %d (%d)" % (GEM_SLOT, slot))
        if goto_bag(f):
            g.advance(30)
            bag_icon_proof(r, v, slot, giga, gem, words)
        close_bag(f)

        # The field: the gem four tiles east, Giga Hand four west, each a dropped item with its field object. Frames:
        # A both; C without the gem; B Giga Hand in the gem's place with the gem's icon loaded into the borrowed words,
        # so stock draws there exactly what the gem should look like at that size.
        poke_dropped(g, 0, v, (4, 0))
        poke_dropped(g, 1, BORROWED, (-4, 0))
        g.advance(30)
        fa = bag_view(r, "field_gem")
        field_passes = dump_passes(r, "field")
        vram_put_back(r, words, "field")
        clear_dropped(g, 0)
        g.advance(10)
        fc = bag_view(r, "field_without")
        poke_dropped(g, 0, BORROWED, (4, 0))
        got = icon_load(r, GEM)
        check(got == " -> loaded", "the gem's icon loaded into the borrowed words (%s)" % got)
        g.advance(10)
        fb = bag_view(r, "field_giga_as_gem")
        check(icon_load(r, "stock") == " -> loaded", "ITEM.TIM's words put back")
        g.advance(5)
        clear_dropped(g, 0)
        clear_dropped(g, 1)
        A, B, C = pixels(fa), pixels(fb), pixels(fc)
        keep = outside_figures(A.shape, fa, fb, fc, pad=6)   # the partner's head bobs past its box [run 2026-12-03]
        # its bells animate per frame; native-wide moves the HUD out to the screen's edges, so the clock stays here
        keep[CLOCK_BOX[1]:CLOCK_BOX[3], CLOCK_BOX[0]:CLOCK_BOX[2]] = False
        gem_box, giga_box = diff_box(A, C, keep), diff_box(A, B, keep)
        print("MEASURE field: the gem's drawing %s, Giga Hand's %s" % (gem_box, giga_box), flush=True)
        if check(gem_box and giga_box and (gem_box[2] <= giga_box[0] or giga_box[2] <= gem_box[0]),
                 "field: the gem draws (frames with and without it differ, %s) apart from Giga Hand (%s)"
                 % (gem_box, giga_box)):
            same = keep.copy()
            same[giga_box[1]:giga_box[3], giga_box[0]:giga_box[2]] = False
            check(bool((A[same] == B[same]).all()), "field: the gem draws the pixels a stock item draws there from the "
                  "gem's icon (A equals B outside Giga Hand's drawing, %d pixels)" % int(same.sum()))
            check(not (A[gem_box[1]:gem_box[3], gem_box[0]:gem_box[2]] ==
                       C[gem_box[1]:gem_box[3], gem_box[0]:gem_box[2]]).all() and inside(gem_box, (
                gem_box[0], gem_box[1], gem_box[0] + 64, gem_box[1] + 64)), "field: only the gem's drawing differs "
                "from the frame without it (%s), Giga Hand's stock drawing is the same in both" % (gem_box,))
            field_pass_proof(r, field_passes, A, C, [gem_box, giga_box])
        if goto_shop(f, sell=True):             # the sell list: one row per bag slot, the icons at x2, y2 + 0x12 a row
            g.advance(20)
            box = struct.unpack("<I", g.d.read(ITEM_MENU_RIGHT, 4))[0]
            buf = struct.unpack("<I", g.d.read(box, 4))[0]
            check(g.d.read(buf, 6)[0::2] == bytes([0, BORROWED, v]), "the sell list's rows 0-2: Small Recovery, Giga Hand, the gem")
            views = [bag_view(r, "sell_gem")]
            vram_put_back(r, words, "sell list")
            para = ARENA + L["CONTENT_OFF_ITEM_PARA"]
            saved = g.d.read(para + 32 * REF, 32)
            g.d.write_bytes(g.d.read(para + 32 * v, 32), para + 32 * REF)
            g.d.write_bytes(bytes([REF]), buf + 4)  # row 2 a stock item named and priced like the gem: only the icon
            g.advance(10)                           # differs (an 0xFF row draws no text either)
            views.append(bag_view(r, "sell_ref"))
            g.d.write_bytes(saved, para + 32 * REF)
            views.append(gem_reference(r, lambda on: g.d.write_bytes(bytes([BORROWED if on else v]), buf + 4),
                                       "sell_giga_as_gem"))
            sa, sc, sr = pixels(views[0]), pixels(views[1]), pixels(views[2])
            keep = outside_figures(sa.shape, *views)
            hit = anchor(r, "sell list", sa, giga)
            if hit:
                at = (hit[0], hit[1] + ROW_DY)
                check_cell(r, "sell list", sa, at, gem, sr)
                check(bool((cell(sa, hit) == cell(sc, hit)).all()), "sell list: Giga Hand's 16x16 is the same as in "
                      "the frame with no pack icon drawn")
                d = diff_box(sa, sc, keep)
                check(d is not None and inside(d, (at[0], at[1], at[0] + 16, at[1] + 16)), "sell list: the frame with a "
                      "stock item named like the gem in its row differs only inside the gem's 16x16 (%s)" % (d,))
        leave_routine(f)

        icon_calls(r)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "icon")


def icon_battle(a):
    """A battle with its item menu open and the gem in the bag: the effect bands of VRAM byte-identical to the same
    battle (a savestate) without the gem in the bag, the gem's icon right, the borrowed words back after the frame."""
    item_tim, clut_data, gem = icon_data()
    giga, words = stock_icon(item_tim, clut_data, BORROWED), stock_words(item_tim)
    r = slot_run(a, "items_icon_battle")
    g, f, check = r.g, r.f, r.check
    no_dither(r)
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "icon_battle")
        f.enter()
        f.set_bag(ICON_BAG)
        v, slot, _n = give(r, GEM, 3)
        if check(r.battle(), "a battle runs"):
            g.advance(600)                      # both sides attack first: battle effects load per move
            press(g, "triangle", 30)            # tamerTickBattle: CANCEL (triangle, US) -> addInventoryUI
            if check(f.wait_for(lambda: box_state(g, 1) == 1, 10), "the battle's item menu is open"):
                g.savestate("save", 3)
                shots, bands = [], []
                for with_gem in (True, False):
                    if not with_gem:
                        g.savestate("load", 3)
                        g.d.write_bytes(b"\xff", INVENTORY + slot)
                    g.advance(30)
                    shots.append(r.shot("battle_" + ("gem" if with_gem else "without")))
                    vr = vram_all(g)
                    x, y, w, h = EFFECT_BANDS
                    bands.append(b"".join(vr[((y + k) * 1024 + x) * 2:][:w * 2] for k in range(h)))
                    if with_gem:
                        vram_put_back(r, words, "battle")
                check(bands[0] == bands[1], "battle: the effect bands %s of VRAM are byte-identical with and without "
                      "the gem in the bag" % (EFFECT_BANDS,))
                import numpy as np
                ia = pixels((shots[0], []))
                g.savestate("load", 3)
                g.advance(30)
                ir = pixels(gem_reference(r, lambda on: g.d.write_bytes(bytes([BORROWED if on else v]), INVENTORY + slot),
                                          "battle_giga_as_gem"))
                hit = anchor(r, "battle", ia, giga)
                if hit:
                    check_cell(r, "battle", ia, at_slot(hit[0], hit[1], slot), gem, ir, clear=pixels((shots[1], [])))
                    pass_proof(r, "battle", ia, giga, gem, hit, at_slot(hit[0], hit[1], slot))
        icon_calls(r)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "icon_battle")


def rock_pack(a):
    """A throwaway pack beside dw.test: dw.xicon:item/rock, the gem's file and pixels with its CLUT's colours inverted
    (colour 0 kept: the same transparent pixels, different opaque ones). -> (folder, its icon)."""
    src = os.path.join(out_dir(a), "rock_pack")
    shutil.rmtree(src, ignore_errors=True)
    gem_dir = os.path.join(TEST_PACK, "items", "gem")
    tim = bytearray(open(os.path.join(gem_dir, "icon.tim"), "rb").read())
    for i in range(16):
        c = struct.unpack_from("<H", tim, 20 + 2 * i)[0]
        struct.pack_into("<H", tim, 20 + 2 * i, c and (0x7FFF ^ c) or 0)
    d = os.path.join(src, "items", "rock")
    os.makedirs(d)
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.xicon"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    toml = open(os.path.join(gem_dir, "item.toml"), encoding="utf-8").read()
    with open(os.path.join(d, "item.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(toml.replace('name = "Test Gem"', 'name = "Test Rock"'))
    open(os.path.join(d, "icon.tim"), "wb").write(bytes(tim))
    return src, icon_of_tim(bytes(tim))


def icon_savestate(a):
    """A savestate with the gem bound; the gem freed and another pack item bound to its value; the state loaded: name
    and icon are the gem's again. Then a session with another pack set (the rock's pack alone) loads that state: the
    entry has no name and no icon, the game runs, the next sweep logs the unbound reference, and the value stays
    reserved: the rock given there takes another value (content_items_fill)."""
    item_tim, clut_data, gem = icon_data()
    giga = stock_icon(item_tim, clut_data, BORROWED)
    src, rock = rock_pack(a)
    r = slot_run(a, "items_icon_savestate", packs={"dw.test": TEST_PACK, "dw.xicon": src})
    g, f, check = r.g, r.f, r.check
    no_dither(r)
    para = ARENA + L["CONTENT_OFF_ITEM_PARA"]

    def bag_cell(label, icon):
        """The bag opened: its view, and whether the 16x16 in GEM_SLOT is `icon` (opaque pixels)."""
        if not goto_bag(f):
            return None
        g.advance(30)
        view = bag_view(r, label)
        close_bag(f)
        img = pixels(view)
        hit = anchor(r, label, img, giga)
        if hit:
            check_cell(r, label, img, at_slot(hit[0], hit[1], GEM_SLOT), icon)
        return view
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "icon_savestate")
        f.enter()
        f.set_bag(ICON_BAG)
        v, slot, _n = give(r, GEM, 1)
        check(slot == GEM_SLOT, "the gem is in bag slot %d (%d)" % (GEM_SLOT, slot))
        before = bag_cell("gem_before", gem)
        g.savestate("save", 7)
        f.set_bag(ICON_BAG)
        other_row(g)
        check(freed_in_log(r, v, GEM), "out of the bag, a map load freed value %d" % v)
        got = give(r, "dw.xicon:item/rock", 1)
        check(got[:2] == (v, GEM_SLOT), "the rock takes the same value, %d, and bag slot %d (%s)" % (v, GEM_SLOT, got))
        bag_cell("rock", rock)
        g.savestate("load", 7)
        g.advance(60)
        check(g.d.read(para + 32 * v, 20).split(b"\0")[0] == b"Test Gem", "loaded: ITEM_PARA[%d] names the gem" % v)
        after = bag_cell("gem_after", gem)
        if before and after:
            pa, pb = pixels(before), pixels(after)
            keep = outside_figures(pa.shape, before, after)
            check(bool((pa[keep] == pb[keep]).all()), "loaded: the bag is the one before the save, name and icon "
                  "(outside the figures' boxes)")
        state = sorted(glob.glob(os.path.join(r.cards, "**", "*_slot07.pst"), recursive=True))
        check(len(state) == 1, "the state's file (%s)" % state)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
        state = []
    slot_finish(r, "icon_savestate (with the packs)")
    if len(state) != 1:
        shutil.rmtree(src, ignore_errors=True)
        return 1
    prior = r.fails
    a.port += 1
    cleanup = install_packs(a, {"dw.xicon": src})
    r = Run(a, "items_icon_nopack", "", cards=r.cards)   # the same card folder: its savestate files too
    r.cleanup = cleanup
    r.fails[:0] = prior
    g, f, check = r.g, r.f, r.check
    no_dither(r)
    try:
        check(r.wait_filled(), "a session with no packs filled the arena")
        f.enter()
        g.savestate("save", 9)                  # its own file name (the plan's token), for the copy below
        mine = [p for p in glob.glob(os.path.join(r.cards, "**", "*_slot09.pst"), recursive=True)]
        dest = mine[0].replace("_slot09.pst", "_slot07.pst")
        check(dest != state[0], "the two sessions name their states apart (%s, %s)" % (state[0], dest))
        shutil.copyfile(state[0], dest)
        c0 = r.counters().get("content.savestate_other_packs", 0)
        g.savestate("load", 7)
        g.advance(60)
        check(r.counters().get("content.savestate_other_packs", 0) == c0 + 1, "the packs' state loaded and was refilled")
        b = f.bag()
        check(b[GEM_SLOT] == v and g.d.read(para + 32 * v, 20) == bytes(20), "bag slot %d holds value %d, its row has no "
                  "name" % (GEM_SLOT, v))
        if goto_bag(f):
            g.advance(30)
            views = [bag_view(r, "nopack_unbound")]
            g.d.write_bytes(b"\xff", INVENTORY + GEM_SLOT)
            g.advance(10)
            views.append(bag_view(r, "nopack_empty"))
            g.d.write_bytes(bytes([v]), INVENTORY + GEM_SLOT)
            na, ne = pixels(views[0]), pixels(views[1])
            keep = outside_figures(na.shape, *views)
            hit = anchor(r, "no packs", na, giga)
            if hit:
                x, y = at_slot(hit[0], hit[1], GEM_SLOT)
                d = (na != ne).any(axis=2) & keep
                check(not d[y:y + 16, x:x + 16].any() and not d[y + 2:y + 14, x + 0x13:x + 0x13 + 0x60].any(),
                      "no packs: nothing is drawn in the entry's icon cell or name (only its count; differing pixels %s)"
                      % (diff_box(na, ne, keep),))
        close_bag(f)
        dead = r.alive()
        check(dead is None, "the game runs%s" % ("" if dead is None else ": " + dead))
        other_row(g)
        log = open(r.log, encoding="utf-8", errors="replace").read()
        check("a reference to unbound item value %d" % v in log, "the next sweep logs the unbound reference")
        got = give(r, ROCK, 1)
        check(isinstance(got, tuple) and got[0] != v and f.bag()[GEM_SLOT] == v, "the stale value %d stays reserved: "
              "the rock takes %s, bag slot %d still holds %d" % (v, got if isinstance(got, str) else got[0], GEM_SLOT, v))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    try:
        return r.finish("icon_savestate")
    finally:
        r.cleanup()
        shutil.rmtree(src, ignore_errors=True)


# ---- saves (Part 7 Task 7): pack items stripped from the card, kept in the record, restored at a load -------------
STRIP = "items_save_strip"                           # save_strip's run (its cards feed stock_load and missing_pack)
ROCK = "dw.xicon:item/rock"


def card_bags(cards):
    """Both payload copies' bags (+0x40C, 0x5B B: GAME.md 9.1) of the card's slot 0 save."""
    card = open(os.path.join(cards, "card1.mcd"), "rb").read()
    blk = next(i for i in range(1, 16) if card[i * 128 + 10:i * 128 + 26] == b"BASLUS-01032DMR0")
    return [card[blk * 0x2000 + 0x200 + c * 0xF00 + 0x40C:][:0x5B] for c in (0, 1)]


def strip_cards(a, name):
    """A copy of save_strip's cards (run it first) in <build>/verify_content/<name>_cards."""
    src = os.path.join(a.build, "verify_content", STRIP, "cards")
    if not os.path.exists(os.path.join(src, "card1.content.toml")):
        raise SystemExit("run save_strip first: %s has no record" % src)
    dst = os.path.join(a.build, "verify_content", name + "_cards")
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    return dst


def item_named(g, v):
    """ITEM_PARA[v]'s name in the arena."""
    return g.d.read(ARENA + L["CONTENT_OFF_ITEM_PARA"] + 32 * v, 20).split(b"\0")[0]


def gem_rows(r, v, label):
    """Value v is the gem: its arena name and description rows."""
    g = r.g
    desc = struct.unpack("<I", g.d.read(ARENA + L["CONTENT_OFF_ITEM_DESCS"] + 4 * v, 4))[0]
    text = g.d.read(desc, 48) if 0x80000000 <= desc < 0xA0000000 else b""
    return r.check(item_named(g, v) == b"Test Gem" and text == GEM_DESC.ljust(48, b"\0"), "%s: value %d is the gem: "
                   "ITEM_PARA names \"Test Gem\", ITEM_DESCS reads %r" % (label, v, text.split(b"\0")[0]))


def save_strip(a):
    """The gem x3 in bag slot 2 beside stock stacks, Save Anywhere: neither payload copy on the card holds a bag type
    of 128-254 (slot 2 an empty slot as removeItem leaves one, the stock stacks as they were); the record entry has
    items ["2 dw.test:item/gem 3"], format 5; the live bag still holds the gem. Relaunched and Continued: slot 2 holds
    the gem x3, its name, icon (Task 6's proofs) and description rows. --roster: the same with the Expanded Roster."""
    item_tim, clut_data, gem = icon_data()
    giga, words = stock_icon(item_tim, clut_data, BORROWED), stock_words(item_tim)
    name = STRIP + ("_roster" if a.roster else "")   # the --roster run keeps save_strip's own cards
    r = slot_run(a, name, SAVE_ANYWHERE)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "save_strip")
        f.enter()
        f.set_bag(ICON_BAG)
        v, slot, _n = give(r, GEM, 3)
        check(slot == GEM_SLOT, "the gem x3 is in bag slot %d (%d, value %d)" % (GEM_SLOT, slot, v))
        s0, _rec = save_anywhere(r)
        bags = card_bags(r.cards)
        check(all(not any(128 <= t <= 254 for t in b[:30]) for b in bags), "neither payload copy on the card holds a "
              "bag type of 128-254 (%s)" % [b[:30].hex() for b in bags])
        check(all((b[GEM_SLOT], b[30 + GEM_SLOT], b[60 + GEM_SLOT]) == (0xFF, 0, 0xFF) for b in bags),
              "the card's slot %d is an empty slot as removeItem leaves one (type 0xFF, amount 0, name 0xFF)" % GEM_SLOT)
        check(all(b[0:2] == bytes([0, BORROWED]) and b[30:32] == b"\x01\x01" and b[60:62] == b"\x00\x01"
                  for b in bags), "the card's stock stacks are as they were")
        rd, e = read_record(r.cards) or {}, newest_entry(r.cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and e.get("items") == ["2 %s 3" % GEM]
              and rd.get("format") == 5, "the record's entry of the save holds items [\"2 %s 3\"], format 5 (%s, "
              "format %s)" % (GEM, e.get("items"), rd.get("format")))
        b = f.bag()
        check((b[GEM_SLOT], b[30 + GEM_SLOT]) == (v, 3), "the live bag still holds the gem x3 (%d, %d)"
              % (b[GEM_SLOT], b[30 + GEM_SLOT]))
        r = relaunch(r, a, name + "_continue", SAVE_ANYWHERE, 1)
        g, f, check = r.g, r.f, r.check
        no_dither(r)
        check(r.wait_filled(), "the new session filled the arena")
        f.enter()
        b = f.bag()
        v = b[GEM_SLOT]
        check(128 <= v <= 254 and b[30 + GEM_SLOT] == 3 and b[0:2] == bytes([0, BORROWED]),
              "Continued: bag slot %d holds value %d x%d beside the stock stacks" % (GEM_SLOT, v, b[30 + GEM_SLOT]))
        gem_rows(r, v, "Continued")
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        check("loaded slot 0" in lg and "1 items (0 in part; 0 lines kept)" in lg, "the load's line counts the item restored")
        if goto_bag(f):
            g.advance(30)
            bag_icon_proof(r, v, GEM_SLOT, giga, gem, words, "continued")
        close_bag(f)
        name_on_screen(r, v, GEM_SLOT)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "save_strip")


def stock_load(a):
    """save_strip's card on the stock game (verify_content.py stock_reads_card's switch: dw.core off, no packs): it
    loads, slot 2 is empty, the stock stacks intact, the game plays."""
    if a.roster:
        raise SystemExit("stock_load has no --roster run: the roster needs dw.core, which this mode switches off")
    cards = strip_cards(a, "items_stock_load")
    cleanup = install_packs(a, {})
    r = Run(a, "items_stock_load", PKG("dw.core", "core", on=False), cards=cards)
    r.cleanup = cleanup
    g, f, check = r.g, r.f, r.check
    try:
        f.enter()
        lui = struct.unpack("<I", g.d.read(0x800A9150, 4))[0]
        check(lui == 0x3C028013, "dw.core is off: 0x800A9150 reads the stock lui (%08X)" % lui)
        b = f.bag()
        check((b[GEM_SLOT], b[30 + GEM_SLOT]) == (0xFF, 0) and not any(128 <= t <= 254 for t in b[:30]),
              "the bag's slot %d is empty and no type is 128-254 (%s)" % (GEM_SLOT, b[:30].hex()))
        check(b[0:2] == bytes([0, BORROWED]) and b[30:32] == b"\x01\x01", "the stock stacks are intact")
        p = f.pos()
        f.walk(UP, 1)
        f.walk(RIGHT, 1)
        check(f.pos() != p, "the partner and tamer walk: %s -> %s" % (p, f.pos()))
        log = open(r.log, encoding="utf-8", errors="replace").read()
        check("dw.content:" not in log, "no dw.content line in the log (the plugin is out of the plan)")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        return r.finish("stock_load")
    finally:
        r.cleanup()


def items_missing_pack(a):
    """save_strip's card with no packs: Continue is not refused, slot 2 is empty and the log names the kept gem; saved
    again, the new entry still holds the gem's line; with the pack back, Continue restores it."""
    cards = strip_cards(a, "items_missing_pack")
    cleanup = install_packs(a, {})
    r = Run(a, "items_missing_pack", SAVE_ANYWHERE, cards=cards)
    r.cleanup = cleanup
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "missing_pack")
        f.enter()
        b = f.bag()
        check(not r.counters().get("content.save.refused") and g.partner_type and b[GEM_SLOT] == 0xFF,
              "Continue loaded, not refused; bag slot %d is empty (%d)" % (GEM_SLOT, b[GEM_SLOT]))
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        check("0 items (0 in part; 1 lines kept)" in lg and "2 %s 3" % GEM in lg and "dw.test" in lg and "not installed" in lg,
              "the log names the kept gem and its missing pack")
        s0, _rec = save_anywhere(r)
        e = newest_entry(cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and e.get("items") == ["2 %s 3" % GEM],
              "saved again with no packs, the new entry still holds the gem's line (%s)" % e.get("items"))
        r = repack(r, a, "items_missing_pack_back", SAVE_ANYWHERE, {"dw.test": TEST_PACK}, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with the pack back filled the arena")
        f.enter()
        b = f.bag()
        v = b[GEM_SLOT]
        check(128 <= v <= 254 and b[30 + GEM_SLOT] == 3, "the pack back, Continue restores the gem x3 in slot %d "
              "(value %d x%d)" % (GEM_SLOT, v, b[30 + GEM_SLOT]))
        gem_rows(r, v, "restored")
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "missing_pack")


def carry(a):
    """Record lines carried and put back (dw.test and a throwaway dw.xicon). The gem x3 (slot 2) and the rock (slot 3)
    are saved; Continued with no packs, both are kept and the bag is filled with stock stacks, then saved: the entry
    carries both. Both packs back, Continue finds the bag full: neither goes in, the log says so; three slots emptied
    and the gem x97 given, the save's entry holds its line and both kept ones. Continued: the gem x97 is back in its
    slot, the kept gem x3 merges into it (capped at 99, the rest, 1, kept), the rock's slot is taken by a stock stack
    so it goes to the first empty slot. Then the kept gem x1 across savestates (ITEMS_KEPT): a state taken after the
    Continue, a save, the state loaded back and saved again; the gem stack cut to 50 and saved, a state taken, relaunched
    and Continued (the kept x1 merges: 51), that state loaded in the fresh launch and saved. Each save's entry carries
    the kept gem x1 exactly once beside the bag's stacks."""
    src, _rock = rock_pack(a)
    both = {"dw.test": TEST_PACK, "dw.xicon": src}
    r = slot_run(a, "items_carry", SAVE_ANYWHERE, packs=both)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "carry")
        f.enter()
        f.set_bag(ICON_BAG)
        got = give(r, GEM, 3), give(r, ROCK, 1)
        check([x[1:] for x in got] == [(2, 3), (3, 1)], "the gem x3 in slot 2, the rock x1 in slot 3 (%s)" % (got,))
        save_anywhere(r)
        check(newest_entry(r.cards).get("items") == ["2 %s 3" % GEM, "3 %s 1" % ROCK], "the entry holds both lines")

        r = repack(r, a, "items_carry_none", SAVE_ANYWHERE, {}, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with no packs filled the arena")
        f.enter()
        size = f.bag()[90]
        f.set_bag([(i, 1) for i in range(size)])              # every slot below the size a stock stack
        s0, _rec = save_anywhere(r)
        e = newest_entry(r.cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and
              e.get("items") == ["2 %s 3" % GEM, "3 %s 1" % ROCK], "no packs, the bag full of stock stacks: the save "
              "carries both lines (%s)" % e.get("items"))

        r = repack(r, a, "items_carry_full", SAVE_ANYWHERE, both, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with both packs filled the arena")
        f.enter()
        b = f.bag()
        check(not any(128 <= t <= 254 for t in b[:30]) and 0xFF not in b[:size], "the bag is full: neither went in "
              "(%s)" % b[:30].hex())
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        check("0 items (0 in part; 2 lines kept)" in lg and lg.count("the bag has no free slot") == 2 and GEM in lg and ROCK in lg,
              "the log says both stay in the record: the bag has no free slot")
        free = [size - 3, size - 2, size - 1]
        bb = bytearray(b)
        for i in free:
            bb[i], bb[30 + i], bb[60 + i] = 0xFF, 0, 0xFF
        g.d.write_bytes(bytes(bb[:90]), INVENTORY)
        got = give(r, GEM, 97)
        check(got[1:] == (free[0], 97), "the gem x97 given into slot %d (%s)" % (free[0], got))
        save_anywhere(r)
        want = ["%d %s 97" % (free[0], GEM), "2 %s 3" % GEM, "3 %s 1" % ROCK]
        check(newest_entry(r.cards).get("items") == want, "the save's entry holds the gem x97 and both kept lines (%s)"
              % newest_entry(r.cards).get("items"))

        r = relaunch(r, a, "items_carry_merge", SAVE_ANYWHERE, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the new session filled the arena")
        f.enter()
        b = f.bag()
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        vg, vr = b[free[0]], b[free[1]]
        check(128 <= vg <= 254 and item_named(g, vg) == b"Test Gem" and b[30 + free[0]] == 99,
              "the gem x97 is back in slot %d and the kept gem x3 merged into it, capped at 99 (%d x%d)"
              % (free[0], vg, b[30 + free[0]]))
        check(128 <= vr <= 254 and item_named(g, vr) == b"Test Rock" and b[30 + free[1]] == 1 and b[2] == 2 and
              b[3] == 3, "the rock's slot 3 holds a stock stack, so it went to the first empty slot, %d (%d x%d)"
              % (free[1], vr, b[30 + free[1]]))
        check(b[free[2]] == 0xFF and list(b[:30]).count(vg) == 1, "one gem stack; slot %d still empty" % free[2])
        check("3 items (1 in part; 1 lines kept)" in lg and "took 2" in lg, "the log says the rest of the gem, 1, is "
              "kept and counts the merge as in part")
        kept = "2 %s 1" % GEM
        stacks = ["%d %s 99" % (free[0], GEM), "%d %s 1" % (free[1], ROCK)]
        # Route 2: a state from right after the Continue; a save re-ties the kept line to its entry; the state loaded
        # back names the Continue's entry again, and the next save still carries the kept gem x1.
        g.savestate("save", 5)
        save_anywhere(r)
        got = newest_entry(r.cards).get("items")
        check(got == stacks + [kept], "saved after the Continue: both stacks and the kept gem x1 (%s)" % got)
        g.savestate("load", 5)
        g.advance(60)
        save_anywhere(r)
        got, b = newest_entry(r.cards).get("items"), f.bag()
        check(got == stacks + [kept] and b[30 + free[0]] == 99 and list(b[:30]).count(vg) == 1,
              "the state from before that save loaded, saved again: the kept gem x1 is still carried, once (%s)" % got)
        # Routes 3 and 1: the gem stack cut to 50 and saved (its entry carries the kept x1), a state taken; relaunched
        # and Continued, the kept x1 merges (51); that state loaded in the fresh launch (the same entry stamped, the
        # bag 50) and saved: the kept x1 is carried, not lost and not doubled.
        g.d.write_bytes(b"\x32", INVENTORY + 30 + free[0])
        save_anywhere(r)
        want = ["%d %s 50" % (free[0], GEM), "%d %s 1" % (free[1], ROCK), kept]
        got = newest_entry(r.cards).get("items")
        check(got == want, "the gem cut to 50 and saved: its entry carries the kept gem x1 (%s)" % got)
        g.savestate("save", 6)
        r = relaunch(r, a, "items_carry_state", SAVE_ANYWHERE, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the new session filled the arena")
        f.enter()
        b = f.bag()
        check(item_named(g, b[free[0]]) == b"Test Gem" and b[30 + free[0]] == 51, "Continued: the kept gem x1 merged "
              "into the stack of 50 (%d)" % b[30 + free[0]])
        g.savestate("load", 6)
        g.advance(60)
        b = f.bag()
        check(item_named(g, b[free[0]]) == b"Test Gem" and b[30 + free[0]] == 50, "the state loaded in the fresh "
              "launch: the bag as it was saved, the gem x%d" % b[30 + free[0]])
        save_anywhere(r)
        got = newest_entry(r.cards).get("items")
        check(got == want, "saved from that state: the entry carries the kept gem x1 once beside the gem x50 (%s)" % got)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    slot_finish(r, "carry")
    shutil.rmtree(src, ignore_errors=True)
    return 1 if r.fails else 0


def osd_says(r, msg, label):
    """The host OSD toast is up and as wide as `msg` in its 8 x 8 font: (2 x 2 + 8 per character) x 2 px (host_osd.c
    rasterize_text), which tells it from the record's other toasts."""
    try:
        osd = r.g.d.cmd("host_osd_shot", path=os.path.join(r.out, "osd_%s.png" % label))
    except CmdError as e:
        osd = {"error": str(e)}
    return r.check(osd.get("ok") and osd.get("width") == (4 + 8 * len(msg)) * 2, "%s: the player is told on screen, a "
                   "toast as wide as \"%s\" (%s)" % (label, msg, osd))


def cap(a):
    """The record keeps 128 item lines an entry; past it the save drops the oldest carried lines, which end the carried
    ones. The gem x1 saved in slot 2; with no game running its entry's items edited to that line and 127 lines of a
    pack not installed (dw.gone); Continued, the gem is back and the 127 kept. The rock given and saved: 2 stacks and
    127 carried lines are 129, so the entry holds the two stacks and the first 126 carried lines, the last one dropped,
    said with an ERROR and counted (content.save.items_over_limit)."""
    src, _rock = rock_pack(a)
    both = {"dw.test": TEST_PACK, "dw.xicon": src}
    gone = ["%d dw.gone:item/g%03d 1" % (5 + n % 20, n) for n in range(127)]
    r = slot_run(a, "items_cap", SAVE_ANYWHERE, packs=both)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "cap")
        f.enter()
        f.set_bag(ICON_BAG)
        check(give(r, GEM, 1)[1:] == (2, 1), "the gem x1 in slot 2")
        save_anywhere(r)
        cards, old = r.cards, 'items = ["2 %s 1"]' % GEM
        edited = []

        def edit():
            for name in ("card1.content.toml", "card1.content.toml.bak"):
                path = os.path.join(cards, name)
                text = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
                if old in text:
                    with open(path, "w", encoding="utf-8", newline="\n") as fh:
                        fh.write(text.replace(old, "items = [%s]" % ", ".join('"%s"' % x for x in ["2 %s 1" % GEM] + gone)))
                    edited.append(name)
        r = repack(r, a, "items_cap_full", SAVE_ANYWHERE, both, 1, between=edit)
        g, f, check = r.g, r.f, r.check
        check("card1.content.toml" in edited, "the entry's items edited to 128 lines (%s)" % edited)
        check(r.wait_filled(), "the new session filled the arena")
        f.enter()
        lg = save_log(r)
        check("1 items (0 in part; 127 lines kept)" in lg, "Continued: the gem back, the 127 dw.gone lines kept")
        check(give(r, ROCK, 1)[1:] == (3, 1), "the rock x1 in slot 3")
        c0 = r.counters().get("content.save.items_over_limit", 0)
        save_anywhere(r)
        osd_says(r, "Record full: the oldest kept pack items are dropped", "cap")
        got = newest_entry(r.cards).get("items")
        want = ["2 %s 1" % GEM, "3 %s 1" % ROCK] + gone[:126]
        check(got == want, "the entry holds the two stacks and the first 126 carried lines; the last, the oldest, is "
              "dropped (%d lines, last %s)" % (len(got or []), (got or [None])[-1]))
        lg = save_log(r)
        check("the oldest 1 carried ones are dropped" in lg and
              r.counters().get("content.save.items_over_limit", 0) == c0 + 1, "said with an ERROR and counted")
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    slot_finish(r, "cap")
    shutil.rmtree(src, ignore_errors=True)
    return 1 if r.fails else 0


def side_file(a):
    """Kept lines and the side file an unreadable record gets (content_saves.cpp). save_strip's card Continued with no
    packs: the gem's line is kept (ITEMS_KEPT, tied to card 1's entry). Card 2 (a copy of card 1) gets a record and
    .bak that do not read; saved to card 2, its side file holds the kept gem line, resolved from card 1's record (the
    stamp's card). Then card 1's record and .bak are made unreadable too; saved to card 1, the kept line cannot be
    resolved: its side file holds no item line, and the ERROR says how many kept lines are not in it and to keep the
    unreadable record (content.save.items_lost counted)."""
    cards = strip_cards(a, "items_side_file")
    shutil.copy2(os.path.join(cards, "card1.mcd"), os.path.join(cards, "card2.mcd"))
    cleanup = install_packs(a, {})
    r = Run(a, "items_side_file", SAVE_ANYWHERE, cards=cards)
    r.cleanup = cleanup
    g, f, check = r.g, r.f, r.check
    bad = "this is [not toml\n"
    line = "2 %s 3" % GEM

    def spoil(card):
        for n in ("card%d.content.toml" % card, "card%d.content.toml.bak" % card):
            with open(os.path.join(cards, n), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(bad)
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "side_file")
        f.enter()
        lg0 = save_log(r)
        check("0 items (0 in part; 1 lines kept)" in lg0, "Continued with no packs: the gem's line is kept")
        spoil(2)
        g.d.write_bytes(struct.pack("<I", 0x10), MEMORY_CARD_ID)
        save_anywhere(r)
        g.d.write_bytes(struct.pack("<I", 0), MEMORY_CARD_ID)
        side2 = tomllib_load(os.path.join(cards, "card2.content.toml.slot0.toml")) or {}
        items = [e.get("items") for e in side2.get("save", [])]
        check(items == [[line]], "saved to card 2, whose record and .bak do not read: its side file holds the kept gem "
              "line, resolved from card 1's record (%s)" % items)
        check(open(os.path.join(cards, "card2.content.toml"), encoding="utf-8").read() == bad,
              "card 2's unreadable record is left as it is")
        c0 = r.counters().get("content.save.items_lost", 0)
        spoil(1)
        at = len(save_log(r))
        save_anywhere(r)
        osd_says(r, "Record unreadable: keep it, kept pack items are in it", "side_file")
        side1 = tomllib_load(os.path.join(cards, "card1.content.toml.slot0.toml")) or {}
        items = [e.get("items") for e in side1.get("save", [])]
        lg = save_log(r)[at:]
        print("SAVE LOG\n" + lg, flush=True)
        check(len(items) == 1 and not items[0], "saved to card 1, whose record and .bak do not read either: its side "
              "file holds no item line (%s)" % items)
        check("1 item lines kept from the save this game came from are not in it" in lg and
              "Keep the unreadable record" in lg, "the side file's ERROR says the kept line is not in it and to keep the "
              "unreadable record")
        check(r.counters().get("content.save.items_lost", 0) == c0 + 1, "content.save.items_lost counted it")
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "side_file")


def enter_watching(r):
    """f.enter() with the host OSD toast's width read after every input burst: the load's toast stays up 10 s, and the
    Continue's remaining steps can take longer. The widths seen, in order."""
    g, seen, route = r.g, [], r.g.route

    def watch(*x, **k):
        out = route(*x, **k)
        try:
            seen.append(g.d.cmd("host_osd_shot", path=os.path.join(r.out, "osd_watch.png")).get("width"))
        except CmdError:
            pass
        return out
    g.route = watch
    try:
        r.f.enter()
    finally:
        g.route = route
    return seen


def kept_toast(a):
    """The on-screen line for pack items kept for room. The gem x3 saved with room in the bag; Continued with the pack
    back, nothing is kept and no toast of that width is up. Relaunched with no packs the bag is filled with stock
    stacks and saved (the line is carried); relaunched with the pack and Continued, the bag is full: the log keeps the
    line (items_kept counted) and the toast "Pack items kept for now: they come back next load" is up."""
    msg = "Pack items kept for now: they come back next load"
    r = slot_run(a, "items_kept_toast", SAVE_ANYWHERE)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "kept_toast")
        f.enter()
        f.set_bag(ICON_BAG)
        check(give(r, GEM, 3)[1:] == (2, 3), "the gem x3 in slot 2")
        save_anywhere(r)

        r = relaunch(r, a, "items_kept_toast_room", SAVE_ANYWHERE, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the new session filled the arena")
        seen = enter_watching(r)                               # the Continue's load is done
        check((4 + 8 * len(msg)) * 2 not in seen, "room in the bag: no kept toast (toast widths seen %s)"
              % sorted(set(seen)))
        check("1 items (0 in part; 0 lines kept)" in save_log(r), "the gem went back, nothing kept")

        r = repack(r, a, "items_kept_toast_none", SAVE_ANYWHERE, {}, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with no packs filled the arena")
        f.enter()
        f.set_bag([(i, 1) for i in range(f.bag()[90])])
        save_anywhere(r)

        r = repack(r, a, "items_kept_toast_full", SAVE_ANYWHERE, {"dw.test": TEST_PACK}, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with the pack filled the arena")
        seen = enter_watching(r)                               # the load pushes the toast (it stays up 10 s)
        want = (4 + 8 * len(msg)) * 2
        check(want in seen, "the player is told on screen: a toast as wide as \"%s\" was up during the load (%s)"
              % (msg, sorted(set(seen))))
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        check("0 items (0 in part; 1 lines kept)" in lg and "the bag has no free slot" in lg and GEM in lg,
              "the log still lists the line kept: the bag has no free slot")
        check(r.counters().get("content.save.items_kept", 0) >= 1, "content.save.items_kept counted it")
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return slot_finish(r, "kept_toast")


MODES = {"vram_survey": vram_survey, "stock_probe": stock_probe, "parity": parity, "give": give_mode,
         "release": release, "exhaust": exhaust, "keeper": keeper, "sell": sell, "shop_keys": shop_keys, "buy": buy,
         "merit": merit, "drop": drop, "icon": icon_mode,
         "icon_battle": icon_battle, "icon_savestate": icon_savestate, "save_strip": save_strip,
         "stock_load": stock_load, "missing_pack": items_missing_pack, "carry": carry, "kept_toast": kept_toast, "cap": cap,
         "side_file": side_file}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=MODES)
    ap.add_argument("--reuse", action="store_true", help="vram_survey: analyse the dumps already there")
    ap.add_argument("--roster", action="store_true", help="save_strip: with the Expanded Roster on")
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--smooth60", action="store_true", help="Smooth 60 FPS on, in a hidden window (it presents)")
    ap.add_argument("--wide", action="store_true", help="widescreen 16:9 (native-wide) on")
    ap.add_argument("--renderer", choices=("opengl", "software"), default="opengl",
                    help="the launcher's two renderers (game.toml offers no Vulkan)")
    a = ap.parse_args()
    a.extra_state = (STATE if a.wide else "") + (PKG("dw.smooth60", "smooth60") if a.smooth60 else "")
    a.view = ["--hidden-window"] if a.smooth60 else ["--headless", "--renderer", "software"]         if a.renderer == "software" else ["--headless-opengl"]
    a.tags = "".join(" --" + t for t in ("smooth60", "wide") if getattr(a, t)) +         ("" if a.renderer == "opengl" else " --renderer " + a.renderer)
    with kept_state(a.build):
        return MODES[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())
