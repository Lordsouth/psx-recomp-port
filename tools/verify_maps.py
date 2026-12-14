#!/usr/bin/env python3
"""Maps from files in the running game (docs/superpowers/specs/2026-12-04-maps-from-files-design.md).

The `glade` launcher feature is off in every mode but old_card (its folder holds MAYO03 slot 4, as dw.test's screen does). Entrances come from the test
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

Pack screens on rotating rows (content/content_maps.h); each mode installs its pack, the glade's built pair copied in:
  serve           dw.test's screen (its folder's door on MAYO03 slot 4, its exit back, a talk that says one line and
                  fights), at 21:9: the MAYO03 load binds it to a pool row, walking in serves its MAP and TFS, the
                  line shows, the TFS is served again after the battle, the 21:9 edges are its backdrop before and
                  after, walking out returns to MAYO03 and one load later the row is free. A write trace over MAPHEAD
                  from the field on sees nothing but the bind's own row (MAPHEAD is read once, at boot).
  rows_exhausted  the glade, the factory and the market on, and pack x's two chains of doorless screens (the first of
                  each bound by `content map bind`, entered by a warp). s2's exits name the nine port screens, then
                  s3: walking on from s1, serving s2 holds all 11 pool rows (s1, s2, the nine), so binding s3 fails
                  with the ERROR line and content.map.rows_exhausted, s2's exit is inert and the verb is refused too.
                  s2's talk says a line and warps to s3: the warp is skipped with its WARN line
                  (content.map.script_skipped), the rest of the script is served and the line shows. Then t1 names
                  t2 and the nine, filling the pool with rows only it names: walking on to t2 reclaims them
                  (content.map.rows_reclaimed), binds t3, t2's live warp slot 0 leads there and the tamer walks
                  through it.
  bad_script      dw.test's screen with a script naming an unknown item: the report refuses it and says why, the pack
                  loads without it, the MAYO03 door is not applied.
  script_warp     screen a's talk says a line and warps to screen b, which no exit names: b's row survives a's
                  map-load sweep, a's script is served, the line shows and the warp reaches b.
  vanished        dw.test's screen.tfs deleted after the launch: the bind fails, the door is not added, the log says why.

Saves on pack screens (record format 6); dw.test's [save] is exit 1 and a spawn off the door's back position facing
east:
  save_here       walked well into the screen, a pile dropped on its row, Save Anywhere: the card names MAYO03, the
                  [save] exit and spawn and no pool row (screen, previous screen, piles), the record's entry the
                  screen's key and the position; CONTINUE in a new session puts the tamer back on the screen, bound to
                  a row, within 100 of where he saved.
                  Then out by the screen's exit and Save Anywhere next door: the card names MAYO03 exit 0 for the
                  screen and for the screen before (the entrance's exit 4 is not on the stock map).
  save_missing    the same card with dw.test's maps folder removed (the pack stays), then with the whole pack removed:
                  each CONTINUE puts the tamer on MAYO03 at the [save] spawn, the log line naming the reason exactly.

Pack flags and variables (Part 8 Phase B; the factory and market off as well):
  flags           dw.test's flags screen given maps/screen's door (maps/screen left out): two talks show the shut
                  line, then the open line and a third once `talks >= 2`, the flag reading 0 then 1 by `content flag`,
                  the 100 trigger bytes unchanged and every band id reaching getTriggerOffset from isTriggerSet or
                  setTrigger; a save state carries the variable; the flag holds over Save Anywhere and CONTINUE, where
                  a third talk's `clear flag` clears it by unsetTrigger; it reads 0 after NEW GAME and on a card with no
                  record (each set at the title first).

Characters and fights by key (Part 8 Phase B; the factory and market off as well), screen dw.test:map/cast on AFAC2's
art (copied from the factory package at test time), its door on MAYO03 slot 4: guard_a (record 0, stock Koromon),
tester (record 2, dw.test's Digimon, autotalk 1), tester_b and tester_c (records 1 and 3, the same key), giro (record
4, stock Koromon, `when = "flag cast_open"`). Two species, 134,176 B by the heap estimate: the tester's borrowed Agumon
model on three records beside a Guardromon and AFAC2's Giromon is 221,632 B, over the 177,574 B cap (the load refuses
it); Koromon beside them is not.
  cast            walking in: the served MAP's record 2 holds the tester's bound slot before the section's
                  SET_DIGIMON places it (a write trace: MAP_DIGIMON_TABLE[2] first, then ENTITY_TABLE[4]); records
                  0-3 stand (Koromon, then the tester's slot), record 4 does not; the slot table holds the tester.
                  Talk 5 (guard_a) sets the flag and fights: pstat 0xFA is 1 in the battle, a flee lands on MAYO03,
                  where the stale 0xFA is cleared (content.map.stale_fa_cleared) and the tester's slot is still held.
                  Walking in again record 4 stands. `content map unbind-character` the tester, walking in a third
                  time: the ERROR line, content.map.character_unbound, record 2 empty, the rest placed, and talk 8's
                  `fight tester` skipped with its WARN line. Talk 5 also warps to dw.test:map/cast2 (no door): on
                  arrival its row is bound and held. Last, cast2, then the cast screen from it, the fight again and a
                  flee onto cast2: the stale 0xFA is cleared on a pack screen too.
  cast_wide       the room for larger casts (Part 8 Phase B): AFAC2's art with a sixth record and six Koromon on three `when`s
                  (not flag wide_a, flag wide_b, not flag wide_c), two each: the row's section is 80 B, past the first 64 B
                  pool's limit, and walking in stands records 0, 1, 4 and 5 (the last IF is read from beyond byte 64).

A stock predefined fight (Part 8 Phase B; the always-on stale-0xFA clear must leave it alone):
  stock_fight     stock GCAN05 (row 40), warped to: talk 5 of its Agumon sets 0xFA and starts the battle; 0xFA is 1
                  with fighters named, the Agumon is the enemy, and content.map.stale_fa_cleared did not rise from
                  the talk to the fight.

The market's evolution service (Part 8 Phase B; the factory and market off as well), screen dw.test:map/service on
AFAC2's art, its door on MAYO03 slot 4: seller (record 2, talk 7, stock Koromon) and four stock Tokomon on records 0, 1,
3 and 4. Talk 7 is `service market_evolution`; the others end.
  service         talking to the seller serves script 252 (its log line, content.serve.service): the first box is
                  spoken by talk 7 (CURRENT_DIALOGUE_OWNER 7). With the price of the partner's stage in the purse and
                  bag (tools/gen_market.py's spec.json), Deal shows the first page of what the partner may buy, the
                  first entry and Do it take exactly the price, and the partner evolves into it, control back on the
                  screen (verify_market.py's Spike drives the boxes). A second talk is served as 252 again; then an
                  idle Tokomon's talk 5 runs and ends, and content.serve.service stays 2.

Chests by key (Part 8 Phase C; the glade off), screen dw.test:map/chests on AFAC2's art with maps/screen's door:
  chest           two chests (a stock item, a pack item) placed by the arrival on their band flags; with every item slot
                  held the pack chest is not placed (its WARN line) and the other still is; a full bag keeps the chest
                  closed and its flag 0, a freed slot takes one; both open after re-entry, reopening says empty; the
                  flags survive Save Anywhere and CONTINUE.
  pickup          the same screen's two pickups (a pack item once, flag chests_found; a stock item coming back): a full
                  bag leaves the once one on the field and its flag 0, a freed slot takes it (bag +1, flag 1, through
                  the dw.content:pickup_item wrap); after re-entry it is gone and the other lies there again.

Script statements (Part 8 Phase C; the glade off), screen dw.test:map/ops on AFAC2's art with maps/screen's door:
  ops             the keeper's `choice` (buy / sell / leave), spoken by the tamer: each row gives or takes meat and
                  bits behind `if money` and `if item` as its branch says, the toll past the purse leaves 0, and a
                  Triangle press runs the last case.
  teach_script    the ops screen's keeper with a script that teaches dw.test's frost_spit (`if not knows`, `teach`): Agumon's
                  first talk teaches it and says so, the second says nothing of it; Gabumon (not a learner) is taught
                  nothing, however often it is talked to, and `if knows` stays false.
  music           dw.test's screen on the glade's pair (3 palettes: AFAC2's has 1, so its dusk is never a palette),
                  a talk that runs `music 12`: the font plays, the TFS is served again and is resident whole after
                  the talk, after a walk that scrolls the camera and after the clock passes 16:00, whose dusk palette
                  (VRAM row 480) is the served file's; no ERROR line.
  shop            dw.test's shop screen (AFAC2's art, the keeper on record 2): the talk's `shop stall` lists exactly
                  its three goods in order at their prices (a stock item's own, a stock item and the pack gem at set
                  ones), the amount box and the purchase take the set price, a short purse greys the gem; closed, every
                  listed price word is its own again; a save state taken in the shop keeps the set prices when loaded
                  (the same process after a close, and a new process) and they are the items' own once it closes.

The public map tool (Part 8 Phase C; the glade off):
  mapmaker        dw.test's screen maps/made built at test time by tools/mapmaker.py from its test layout
                  (tools/testdata/mapmaker/layout.toml, procedural art, the tool's script.txt stub as written), its
                  skeleton map.toml given maps/screen's door
                  and its door start's exit back to MAYO03 exit 4: walking in through the door lands at the layout's
                  slot 0 spawn, the served MAP's collision and the resident TFS are the built files', and walking south
                  onto the door's strip leads back to MAYO03 at the door's back position. The spot stands as record 0.

The example map pack (Part 8 Phase C; the glade, the factory and the market on):
  example         examples/maps/example.workshop installed as committed (its built pair included): MAYO03 holds the
                  glade's door (slot 4) and the example's (slot 5) together; in by the example's door, both chests
                  opened (a stock item, the pack's cog) and their flags set, the once pickup taken, the keeper's choice
                  run (row 1 `shop stall`: the cog bought at its set 150; row 2 the one-time gift, `if money < 100`
                  then `give money 100` and `set flag workshop_tip`, with 150 bits, with 50, and with 50 again behind
                  the flag; row 3 `music 12`), and out by the exit to the entrance's back spot.

The glade from its folder (the `glade` feature on, nothing in mods/packs):
  old_card        a card saved in the glade by the old dw.newmaps package (made from the seed by the old rule: MAYO03
                  exit 0 at the glade's resume spot): CONTINUE lands there, the MAYO03 load binds the glade and applies
                  its door, and walking north through it reaches the glade's arrival.

The hauls' Tech Disks (Part 9 Phase C Task 4; that map's feature on, nothing in mods/packs), one mode a boss:
  catchup_glade, catchup_factory, catchup_market
                  the seed card with the haul's trigger set (630, 629, 631) and the map pack's flag boss_disk clear, a
                  save that took the haul before Phase C. Each boss screen entered by the game's door code: a full bag
                  shows the arrival's bag-full box, changes nothing and leaves the flag clear; with one free slot the
                  box names the disk, the disk is the bag's only change and the flag is set; again, no box and no
                  change (the market: BMHD4 refuses, BMBR1 pays, then neither again, one dw.market flag). Then a new
                  save's path (trigger and flag cleared, the disk taken out): the boss beaten with room pays the haul
                  with exactly one disk, and two more visits to each screen add none.
  catchup_resume  a card saved inside the glade (Save Anywhere) with 630 set and boss_disk clear: CONTINUE resumes
                  there, the arrival's box names the disk, the disk is in the bag once, control returns, the flag set.

  py -3.12 tools/verify_maps.py entrance_probe --build <abs build-debug> --seed C:/Users/boura/hdb-world --port 7890
"""
import argparse
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dwgame import kept_state                                        # noqa: E402
from field_drive import (TAMER, UP, DOWN, BATTLE, IS_SCRIPT_PAUSED, NPC_BASE, NPC_SIZE, PARTNER_MAX_HP,  # noqa: E402
                         GENERAL_BUFFER, HOUR, CAMERA, HOVERED_COMMAND, CURRENT_COMMAND, PREVIOUS_SCREEN, TEXT_LINES)
from verify_content import (Run, PKG, save_anywhere, install_packs, TEST_PACK, GLADE_MAP, save_log,  # noqa: E402
                            newest_entry, var_set, var_get, RECORD, L, ARENA, read_record, bound_value)
import newmap_engine as E                                            # noqa: E402
from verify_starters import blank_cards                              # noqa: E402

ROOT = os.path.dirname(HERE)
MAP_WARPS, MAP_COLLISION = 0x80138730, 0x801AF398       # GAME.md 3.7, 3.9
SKIP_MAP_FILE_READ, CURRENT_SCREEN, TARGET_MAP, CURRENT_SCREEN_ID = 0x80134DA0, 0x80134DA8, 0x80134DE0, 0x80134FFE
GCAN05 = 40                                               # stock row of Great Canyon's Agumon screen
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


def door_in_place(r, label, target=TARGET, target_exit=TARGET_EXIT):
    g = r.g
    f6 = slot_fields(g)
    r.check(f6 == [BACK[0], 0, BACK[1], BACK[2], target, target_exit],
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


def walk_in(r, label, target=TARGET):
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
        f.wait_for(lambda: f.screen() == target or g.tamer_state == 5 or f.gstate() in BATTLE, 10)
        f.pad(0)
        if f.gstate() not in BATTLE:
            break
    ok = f.wait_for(lambda: f.screen() == target and g.tamer_state == 0, 30)
    return r.check(ok, "%s: walking into the cells reaches row %d (CURRENT_SCREEN %d)" % (label, target, f.screen()))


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


def win_battle(r, row=HOST):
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
    return r.check(f.gstate() == 0 and g.tamer_state == 0 and f.screen() == row,
                   "the battle is over and the field is back on row %d (row %d)" % (row, f.screen()))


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


# ---- pack screens on rotating rows (Task 4) -------------------------------------------------------------------------
WIDE = ('\n[[package]]\nid = "psx.enhancement.widescreen"\nversion = "1.0.0"\n\n'
        '[[feature]]\npackage_id = "psx.enhancement.widescreen"\nid = "widescreen"\nenabled = true\n'
        '[feature.values]\naspect = "21:9"\n')
FACTORY_MARKET = PKG("dw.newmaps.factory", "factory") + PKG("dw.newmaps.market", "market")
POOL = list(range(239, 247)) + [250, 251, 252]
MAPHEAD, SECTIONS, SECTION_MAX, MAP_ENTRIES = 0x801B1D30, 0x65A8, 93, 0x801292D4      # content_maps.h, docs/GAME.md 4.1
SCREEN_KEY, TALK = "dw.test:map/screen", "Hello from a file."
CENTRE_NCC = 0.5      # the 4:3 view's middle against the backdrop under the live camera; figures stand in it
TALK_SCRIPT = 'section arrival\nend\n\nsection talk 5\nsay "%s"\nbattle\nend\n' % TALK


def glade_spec(a):
    """The glade's geometry, written by tools/gen_newmap.py into the build: spawn, meadow, boss, backdrop image."""
    return json.load(open(os.path.join(a.build, "newmap", "spec.json")))


def centre_backdrop(r, spec, tag):
    """verify_newmap.py fight's measure: screenshot `tag`, the 4:3 view's middle (rows 90-200, columns 40-280, clear of
    the clock and the bars) against the backdrop image under the live camera, best NCC over +-3 px. (NCC, brightness)."""
    import numpy as np
    from PIL import Image
    path = r.shot(tag)
    cx, cy = struct.unpack("<2h", r.g.d.read(CAMERA, 4))
    img = Image.open(path).convert("L")
    img = np.asarray(img.resize((round(img.width * 240 / img.height), 240), Image.BOX), float)
    sx = (img.shape[1] - 320) // 2                          # the 4:3 view sits in the middle of a 21:9 shot
    win = img[90:200, sx + 40:sx + 280]
    ref = np.asarray(Image.open(spec["backdrop"]).convert("L"), float)
    best = -1.0
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            b = ref[cy + 90 + dy:cy + 200 + dy, cx + 40 + dx:cx + 280 + dx]
            if b.shape != win.shape:
                continue
            aa, bb = win - win.mean(), b - b.mean()
            best = max(best, float((aa * bb).sum() / (np.sqrt((aa * aa).sum() * (bb * bb).sum()) or 1)))
    print("MEASURE %s: camera (%d,%d), centre backdrop NCC %.3f, brightness %.0f" % (tag, cx, cy, best, win.mean()),
          flush=True)
    return best, float(win.mean())


def maps_only(*keep):
    """copytree's ignore for packs/dw.test: every maps folder but `keep` left out. The others belong to other modes
    and commit no art, so a copy of one would be refused at load, a refusal no mode expects."""
    return lambda d, names: [n for n in names if n not in keep] if os.path.basename(d) == "maps" else []


def pack_copy(tmp, script=None):
    """packs/dw.test copied into tmp with maps/screen alone, its script.txt replaced by `script` when given."""
    dest = os.path.join(tmp, "dw.test")
    shutil.copytree(TEST_PACK, dest, ignore=maps_only("screen"))
    if script is not None:
        with open(os.path.join(dest, "maps", "screen", "script.txt"), "w", newline="\n") as fh:
            fh.write(script)
    return dest


def map_rows(r):
    """`content map rows`: {row: (key or "free"/"reserved", refs)}."""
    out = {}
    for line in r.cmd("map rows").splitlines():
        m = re.match(r"row (\d+) (\S+) refs (\d+)$", line)
        if m:
            out[int(m.group(1))] = (m.group(2), int(m.group(3)))
    return out


def row_of(rows, key):
    return next((v for v, (k, _) in rows.items() if k == key), None)


def pool_index(v):
    return v - 239 if v <= 246 else v - 242


def section_ok(r, v, label):
    """MAPHEAD row v points at its section in the pack area, which starts FB 00 <script id> <row>, both u16
    (content_maps.h; the glade's own section starts fb 00 e7 00 ef 00)."""
    g = r.g
    at = struct.unpack("<H", g.d.read(MAPHEAD + 4 + 4 * v, 2))[0]
    sec = g.d.read(MAPHEAD + at, 6)
    sid = 241 + v - 239 if v <= 246 else 249 + v - 250
    return r.check(at == SECTIONS + SECTION_MAX * pool_index(v) and sec == bytes([0xFB, 0, sid, 0, v, 0]),
                   "%s: MAPHEAD row %d's section is at %#x and starts %s" % (label, v, at, sec.hex(" ")))


def tfs_resident(r, label):
    """GENERAL_BUFFER holds the served TFS (the glade's): its palettes and every tile."""
    tfs = open(os.path.join(GLADE_MAP, "screen.tfs"), "rb").read()
    used = 8 + 512 * struct.unpack_from("<i", tfs, 4)[0] + 16388 * 24
    ram = b"".join(r.g.d.read(GENERAL_BUFFER + o, min(0x4000, used - o)) for o in range(0, used, 0x4000))
    return r.check(ram == tfs[:used], "%s: the served TFS is resident in GENERAL_BUFFER (%d bytes)" % (label, used))


def arm_maphead_trace(g):
    g.d.cmd("wtrace_disarm_all")
    g.d.cmd("wtrace_reset")
    g.d.cmd("wtrace_arm", lo="0x%08X" % MAPHEAD, hi="0x%08X" % (MAPHEAD + SECTIONS + SECTION_MAX * 11))


def maphead_writes(g, v):
    """Writes the trace saw in MAPHEAD (and the DG offsets after it, up to the pack sections' end), outside row v's
    pointer and section, which the bind writes."""
    es = g.d.cmd("wtrace_dump", count=4096)["entries"]
    mine = (MAPHEAD + 4 + 4 * v, MAPHEAD + 6 + 4 * v)
    sec = (MAPHEAD + SECTIONS + SECTION_MAX * pool_index(v), MAPHEAD + SECTIONS + SECTION_MAX * (pool_index(v) + 1))
    other = []
    for e in es:
        at = int(e["addr"], 16) | 0x80000000
        if not (mine[0] <= at < mine[1] or sec[0] <= at < sec[1]):
            other.append(e)
    return len(es), other


def serve(a):
    spec = glade_spec(a)
    boss, meadow, spawn = spec["boss"]["at"], [tuple(t) for t in spec["meadow"]], spec["spawn"]
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": pack_copy(tmp, TALK_SCRIPT)})
    try:
        r = Run(a, "maps_serve", STATE + WIDE)
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "serve")
            rep = r.report()
            check("map rows: 11 free of 239-246, 250-252 for 1 pack screens" in rep, "the fill freed the whole pool: %s"
                  % (re.findall(r"map rows: .*", rep) or ["(no map rows line)"])[0])
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)          # day: the slivers are judged lit
            arm_maphead_trace(g)
            g.warp(HOST, SLOT)
            check(counter(r, "content.map.entrance_applied") >= 1, "the folder's entrance was applied at the MAYO03 load")
            rows = map_rows(r)
            v = row_of(rows, SCREEN_KEY)
            if not check(v in POOL and rows[v][1] >= 1, "the MAYO03 load bound %s to pool row %s with references (%s)"
                         % (SCREEN_KEY, v, rows)):
                return finish(r, "serve")
            door_in_place(r, "on MAYO03", target=v, target_exit=0)
            section_ok(r, v, "after the bind")
            if not walk_in(r, "walking in", target=v):
                return finish(r, "serve")
            g.advance(20)
            p = f.pos(TAMER)
            check(p is not None and (p[0], p[2]) == (spawn[0], spawn[2]), "arrived at the screen's arrival %s" % (p,))
            check(struct.unpack("<H", g.d.read(CURRENT_SCREEN_ID, 2))[0] == v, "CURRENT_SCREEN_ID is row %d" % v)
            rows = map_rows(r)
            check(rows.get(v, ("", 0))[0] == SCREEN_KEY and rows[v][1] >= 1, "on the screen: row %d bound with "
                  "references (%s)" % (v, rows.get(v)))
            c = r.counters()
            check(c.get("content.serve.map_file", 0) >= 1 and c.get("content.serve.map_tfs", 0) >= 1,
                  "the MAP and the TFS were served from the folder (%s)" % {k: n for k, n in c.items() if "serve.map" in k})
            tfs_resident(r, "on arrival")
            check(g.d.read(MAP_ENTRIES + 16 * v, 6) == b"PK%d\0" % v, "MAP_ENTRIES row %d names PK%d" % (v, v))
            g.advance(60)
            f.slivers("wide_arrival", spec["backdrop"], "on arrival")
            before = centre_backdrop(r, spec, "centre_before")
            vec = f.calibrate()
            g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
            f.open_talk(vec, boss, meadow[1])
            g.advance(30)
            text = g.d.read(*TEXT_LINES)
            at = text.find(E.dialog_text([TALK]))
            check(at >= 0, "the talk section's line %r is in the text box (at byte %d of TEXTBOX_LINES_BUFFER)"
                  % (TALK, at))
            r.shot("talk_line")
            n_tfs = counter(r, "content.serve.map_tfs")
            end = time.time() + 30
            while time.time() < end and f.gstate() not in BATTLE:
                g.route("4:cross,20:none")
            if not check(f.gstate() in BATTLE, "the talk's `battle` started the fight"):
                return finish(r, "serve")
            win_battle(r, row=v)
            g.advance(30)
            check(counter(r, "content.serve.map_tfs") > n_tfs, "the TFS was served again after the battle (%d -> %d)"
                  % (n_tfs, counter(r, "content.serve.map_tfs")))
            tfs_resident(r, "after the battle")
            after = centre_backdrop(r, spec, "centre_after")
            check(before[0] >= CENTRE_NCC and after[0] >= CENTRE_NCC and before[1] > 20
                  and 0.5 <= after[1] / before[1] <= 2.0,
                  "the centre backdrop matches the backdrop before and after the battle: NCC %.3f -> %.3f, brightness "
                  "%.0f -> %.0f" % (before[0], after[0], before[1], after[1]))
            f.slivers("wide_after_battle", spec["backdrop"], "after the battle")
            section_ok(r, v, "after the battle")
            for leg in (meadow[1], (spawn[0], spawn[2])):
                f.go(leg, lambda: f.near(*leg) or f.screen() != v, limit=60, vec=vec)
            f.go((spec["path"][1][0], spec["strip_z"] - 400), lambda: f.screen() != v or g.tamer_state == 5, vec=vec)
            check(f.wait_for(lambda: f.screen() == HOST and g.tamer_state == 0, 30),
                  "the screen's exit leads back to MAYO03 (row %d)" % f.screen())
            at_back(r, "walked out")
            rows = map_rows(r)
            check(rows.get(v, ("", 0))[0] == SCREEN_KEY, "on MAYO03 the door still holds row %d (%s)" % (v, rows.get(v)))
            g.warp(TARGET, 0)                                        # the next map load, away from the door
            rows = map_rows(r)
            check(rows.get(v) == ("free", 0) and g.d.read(MAP_ENTRIES + 16 * v, 16) == bytes(16),
                  "one load past MAYO03 row %d is free and its MAP_ENTRIES row empty (%s)" % (v, rows.get(v)))
            n, other = maphead_writes(g, v)
            check(not other, "MAPHEAD was not read again after boot: %d writes, none outside row %d's pointer and "
                  "section (%s)" % (n, v, other[:3]))
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "serve")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


# The nine port screens, each with an arrival: the glade's, the factory's and the market's hideout's.
PORT_SCREENS = [("dw.glade:map/glade", "start")] + [("dw.factory:map/afac%d" % k, "forward") for k in (1, 2, 3, 4)] \
    + [("dw.market:map/bmhd%d" % k, "forward") for k in (1, 2, 3, 4)]


def chain_pack(tmp):
    """Pack x, two chains of doorless screens, each by warp slot 0, with the glade's built files (install_packs copies
    them in); a chain's first screen is reached by `content map bind` and a warp.
    s1 -> s2 -> s3 -> MAYO03: s2's exits name the nine PORT_SCREENS (slots 1-9), then s3 (slot 0) last, so serving s2
    needs s1, s2 and the nine, every pool row, and s3 finds none. s2's talk says TALK and warps to s3.
    t1 -> t2 -> t3 -> MAYO03: t1's exits name t2 and the nine, so serving t1 fills the pool with rows only t1 names;
    serving t2 must reclaim them for t3."""
    good = open(os.path.join(TEST_PACK, "maps", "screen", "map.toml"), encoding="utf-8").read()
    door = good[good.index("# A door added"):good.index("# A card")]
    block = '[[exit]]\nslot = 0\nto = "stock:map/MAYO03"\narrival = "4"\n'
    dest = os.path.join(tmp, "x")
    os.makedirs(dest)
    with open(os.path.join(dest, "pack.toml"), "w", newline="\n") as fh:
        fh.write('format = 1\nid = "x"\nname = "Chain"\nversion = "1.0.0"\nauthor = "test"\ncontent_system = "1.0"\n'
                 'load_after = []\n')

    def exit_(slot, to, arrival):
        return '[[exit]]\nslot = %d\nto = "%s"\narrival = "%s"\n\n' % (slot, to, arrival)
    port = "".join(exit_(k + 1, key, arr) for k, (key, arr) in enumerate(PORT_SCREENS))
    screens = {"s1": exit_(0, "x:map/s2", "start"), "s2": port + exit_(0, "x:map/s3", "start"), "s3": block,
               "t1": exit_(0, "x:map/t2", "start") + port, "t2": exit_(0, "x:map/t3", "start"), "t3": block}
    for name, exits in screens.items():
        d = os.path.join(dest, "maps", name)
        os.makedirs(d)
        text = good.replace(block, exits).replace('"Test screen"', '"Chain %s"' % name)
        with open(os.path.join(d, "map.toml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text.replace(door, ""))
        with open(os.path.join(d, "script.txt"), "w", newline="\n") as fh:
            fh.write("section arrival\nend\n" + ('\nsection talk 5\nsay "%s"\nwarp x:map/s3 start\nend\n' % TALK
                                                  if name == "s2" else ""))
    return dest


def walk_south(r, v, vec, spawn, strip_z, seconds=6):
    """From the arrival onto the screen's south strip (warp slot 0): True if it changed map."""
    g, f = r.g, r.f
    f.go((spawn[0], strip_z - 400), lambda: f.screen() != v or g.tamer_state == 5, limit=int(seconds * 4), vec=vec)
    return f.wait_for(lambda: f.screen() != v and g.tamer_state == 0, 20)


def enter_chain(r, key):
    """`content map bind` the chain's doorless first screen, warp onto it, wait for its arrival: its row, or None."""
    g, f, check = r.g, r.f, r.check
    got = r.cmd("map bind %s" % key)
    check(got.startswith("queued"), "the map bind verb is queued (%s)" % got.strip())
    f.wait_for(lambda: row_of(map_rows(r), key) is not None, 30)
    v = row_of(map_rows(r), key)
    if not check(v in POOL, "`content map bind %s` bound it to row %s" % (key, v)):
        return None
    g.warp(v, 0)
    check(f.wait_for(lambda: f.screen() == v and g.tamer_state == 0, 120), "warped onto %s (row %d)" % (key, f.screen()))
    f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
    g.advance(60)
    return v


def rows_exhausted(a):
    spec = glade_spec(a)
    spawn, strip_z = spec["spawn"], spec["strip_z"]
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"x": chain_pack(tmp)})
    try:
        r = Run(a, "maps_rows_exhausted", PKG("dw.newmaps", "glade") + PKG("dw.vanilla.qol", "save-anywhere")
                + FACTORY_MARKET)
        g, f, check = r.g, r.f, r.check
        full = lambda rows: [v for v, (k, _) in rows.items() if k == "free"] == []  # noqa: E731
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "rows_exhausted")
            rep = r.report()
            keys = ["x:map/%s" % n for n in ("s1", "s2", "s3", "t1", "t2", "t3")] + [k for k, _ in PORT_SCREENS]
            check(all("  %s\n" % k in rep for k in keys) and " 0 problem(s)" in rep,
                  "the content report lists pack x's six screens and the nine port screens, no problem")
            rows = map_rows(r)
            check([v for v, (k, _) in rows.items() if k == "free"] == POOL,
                  "nothing is bound before the field: the pool %s is free (%s)" % (POOL, rows))
            f.enter()
            # part 1: s2 names s1's row (the screen before), its own and nine port screens: s3 is refused honestly
            v1 = enter_chain(r, "x:map/s1")
            if v1 is None:
                return finish(r, "rows_exhausted")
            v2 = row_of(map_rows(r), "x:map/s2")
            check(v2 in POOL and v2 != v1, "s1's served MAP bound its exit's s2 to row %s" % v2)
            vec = f.calibrate()
            if not check(walk_south(r, v1, vec, spawn, strip_z) and f.screen() == v2, "s1's exit leads to s2 (row %d)"
                         % f.screen()):
                return finish(r, "rows_exhausted")
            g.advance(20)
            rows = map_rows(r)
            check(full(rows) and row_of(rows, "x:map/s3") is None and row_of(rows, "x:map/s1") == v1
                  and all(row_of(rows, k) in POOL for k, _ in PORT_SCREENS),
                  "serving s2 holds every pool row: s1, s2 and its nine port screens, and s3 has none (%s)" % rows)
            check(counter(r, "content.map.rows_exhausted") >= 1, "binding s3 found no row: content.map.rows_exhausted "
                  "%d" % counter(r, "content.map.rows_exhausted"))
            log = open(r.log, encoding="utf-8", errors="replace").read()
            check("ERROR: map rows exhausted: x:map/s3 not bound" in log, "the log has the ERROR line")
            f6 = slot_fields(g, 0)
            check(f6[4] == -1, "s2's warp slot 0 has no target ([%s])" % f6)
            moved = walk_south(r, v2, vec, spawn, strip_z)
            check(not moved and f.screen() == v2, "s2's exit is inert: walking onto its strip stays on row %d" % f.screen())
            r.shot("inert_exit")
            check(f.gstate() == 0, "the field still plays (game state %d)" % f.gstate())
            n = counter(r, "content.map.rows_exhausted")
            got = r.cmd("map bind x:map/s3")                       # the test verb: no row, the same loud refusal
            line = None
            if check(got.startswith("queued"), "the map bind verb is queued (%s)" % got.strip()):
                f.wait_for(lambda: "map bind x:map/s3 " in r.slot_log(), 30)
                line = next((l for l in r.slot_log().splitlines() if l.startswith("map bind x:map/s3 ")), None)
            check(line is not None and "refused: ERROR: map rows exhausted" in line
                  and counter(r, "content.map.rows_exhausted") == n + 1,
                  "`content map bind x:map/s3` is refused as exhausted (%s), counted once more" % line)
            # s2's script warps to s3, which has no row: only that statement is skipped, the rest is served
            log = open(r.log, encoding="utf-8", errors="replace").read()
            skip = re.search(r"WARN: script \d+: x:map/s2's script\.txt:\d+: warp x:map/s3: the screen has no row "
                             r"now.*", log)
            check(skip is not None and counter(r, "content.map.script_skipped") >= 1,
                  "s2's warp to s3 is skipped with its line (%s), content.map.script_skipped %d"
                  % (skip.group(0) if skip else None, counter(r, "content.map.script_skipped")))
            check(counter(r, "content.map.script_failed") == 0 and counter(r, "content.serve.map_script") >= 1,
                  "s2's script was served, not dropped (script_failed %d)" % counter(r, "content.map.script_failed"))
            g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
            f.open_talk(vec, spec["boss"]["at"], tuple(spec["meadow"][1]))
            g.advance(30)
            at = g.d.read(*TEXT_LINES).find(E.dialog_text([TALK]))
            check(at >= 0, "s2's talk line is in the text box though its warp has no row (at byte %d)" % at)
            r.shot("talk_line")
            end = time.time() + 30
            while time.time() < end and not (f.gstate() == 0 and f.i32(IS_SCRIPT_PAUSED) == 1):
                g.route("4:cross,20:none")
            check(f.screen() == v2 and f.gstate() == 0, "after the talk the field plays on s2 (row %d, game state %d)"
                  % (f.screen(), f.gstate()))
            # part 2: rows held only by the screen being left are reclaimed when the next screen's MAP needs one
            for row in (HOST, TARGET):                              # two loads away: the pool empties
                g.warp(row, 0)
                check(f.wait_for(lambda: f.screen() == row and g.tamer_state == 0, 120), "warped to stock row %d" % row)
            rows = map_rows(r)
            check([v for v, (k, _) in rows.items() if k == "free"] == POOL, "two loads later the pool is free (%s)" % rows)
            w1 = enter_chain(r, "x:map/t1")
            if w1 is None:
                return finish(r, "rows_exhausted")
            rows = map_rows(r)
            w2 = row_of(rows, "x:map/t2")
            check(full(rows) and w2 in POOL and all(row_of(rows, k) in POOL for k, _ in PORT_SCREENS),
                  "serving t1 holds every pool row: t1, t2 and its nine port screens (%s)" % rows)
            n = counter(r, "content.map.rows_reclaimed")
            if not check(walk_south(r, w1, vec, spawn, strip_z) and f.screen() == w2, "t1's exit leads to t2 (row %d)"
                         % f.screen()):
                return finish(r, "rows_exhausted")
            g.advance(20)
            rows = map_rows(r)
            w3 = row_of(rows, "x:map/t3")
            log = open(r.log, encoding="utf-8", errors="replace").read()
            check(w3 in POOL and counter(r, "content.map.rows_reclaimed") > n and "reclaim for x:map/t3: freed" in log,
                  "serving t2 reclaimed the rows only t1 named and bound t3 to row %s (content.map.rows_reclaimed %d, "
                  "rows %s)" % (w3, counter(r, "content.map.rows_reclaimed"), rows))
            f6 = slot_fields(g, 0)
            check(f6[4] == w3, "t2's live warp slot 0 leads to t3's row %s (MAP_WARPS %s)" % (w3, f6))
            check(walk_south(r, w2, vec, spawn, strip_z) and f.screen() == w3, "t2's exit leads to t3 (row %d)"
                  % f.screen())
            r.shot("reclaimed_exit")
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "rows_exhausted")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


def warp_pack(tmp):
    """Pack x: screen a (the door on MAYO03 slot 4, its exit back to MAYO03) whose talk says a line and then warps to
    screen b, which no exit names; b's exit leads back to MAYO03."""
    good = open(os.path.join(TEST_PACK, "maps", "screen", "map.toml"), encoding="utf-8").read()
    door = good[good.index("# A door added"):good.index("# A card")]
    dest = os.path.join(tmp, "x")
    os.makedirs(dest)
    with open(os.path.join(dest, "pack.toml"), "w", newline="\n") as fh:
        fh.write('format = 1\nid = "x"\nname = "Warp"\nversion = "1.0.0"\nauthor = "test"\ncontent_system = "1.0"\n'
                 'load_after = []\n')
    for name, text, script in (
            ("a", good, 'section arrival\nend\n\nsection talk 5\nsay "%s"\nwarp x:map/b start\nend\n' % TALK),
            ("b", good.replace(door, ""), "section arrival\nend\n")):
        d = os.path.join(dest, "maps", name)
        os.makedirs(d)
        with open(os.path.join(d, "map.toml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        with open(os.path.join(d, "script.txt"), "w", newline="\n") as fh:
            fh.write(script)
    return dest


def script_warp(a):
    spec = glade_spec(a)
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"x": warp_pack(tmp)})
    try:
        r = Run(a, "maps_script_warp", STATE)
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "script_warp")
            f.enter()
            g.warp(HOST, SLOT)
            va = row_of(map_rows(r), "x:map/a")
            if not check(va in POOL and walk_in(r, "into a", target=va), "walked into screen a (row %s)" % va):
                return finish(r, "script_warp")
            g.advance(20)
            rows = map_rows(r)
            vb = row_of(rows, "x:map/b")
            check(vb in POOL and rows[vb][1] >= 1, "a's script warp holds b on row %s past a's map-load sweep (%s)"
                  % (vb, rows.get(vb)))
            check(counter(r, "content.map.script_failed") == 0 and counter(r, "content.serve.map_script") >= 1,
                  "a's script was compiled and served (script_failed %d)" % counter(r, "content.map.script_failed"))
            vec = f.calibrate()
            g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
            f.open_talk(vec, spec["boss"]["at"], tuple(spec["meadow"][1]))
            g.advance(30)
            at = g.d.read(*TEXT_LINES).find(E.dialog_text([TALK]))
            check(at >= 0, "a's talk line is in the text box (at byte %d)" % at)
            end = time.time() + 40
            while time.time() < end and not (f.screen() == vb and g.tamer_state == 0):
                g.route("4:cross,20:none")
            check(f.screen() == vb, "the talk's warp took the tamer to b (row %d, b on %s)" % (f.screen(), vb))
            r.shot("on_b")
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "script_warp")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


def vanished(a):
    """dw.test's screen with its screen.tfs deleted from the installed folder after the launch, before anything bound
    it: the MAYO03 load cannot bind it (both files are read at the bind), so the door is not added and nothing asks the
    disc for PK<row>."""
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": pack_copy(tmp)})
    try:
        r = Run(a, "maps_vanished", STATE)
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "vanished")
            gone = os.path.join(a.build, "mods", "packs", "dw.test", "maps", "screen", "screen.tfs")
            os.remove(gone)
            check(not os.path.exists(gone), "the installed screen.tfs is deleted after the launch")
            f.enter()
            g.warp(HOST, SLOT)
            check(counter(r, "content.map.entrance_applied") == 0, "the door was not applied")
            f6 = slot_fields(g)
            check(f6[4] == -1 and f6[5] == -1 and cells(g) == STOCK_CELLS, "MAYO03 slot %d is empty and its cells stock "
                  "(%s)" % (SLOT, f6))
            check(row_of(map_rows(r), SCREEN_KEY) is None, "no row holds the screen")
            log = open(r.log, encoding="utf-8", errors="replace").read()
            line = re.search(r".*not applied: .*screen\.tfs cannot be read.*", log)
            check(line is not None and counter(r, "content.map.entrance_refused") >= 1,
                  "the refusal is counted and the log says why (%s)" % (line.group(0) if line else None))
            check(counter(r, "content.map.serve_failed") == 0, "nothing was served in its place (no PK read)")
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "vanished")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


def bad_script(a):
    tmp = tempfile.mkdtemp()
    script = 'section arrival\nend\n\nsection talk 5\nreward flag 630 items dw.test:item/nothing 1 money 100\nend\n'
    cleanup = install_packs(a, {"dw.test": pack_copy(tmp, script)})
    try:
        r = Run(a, "maps_bad_script", STATE)
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "bad_script")
            rep = r.report()
            line = re.search(r".*maps/screen/script\.txt.*", rep)
            check(line is not None and "dw.test:item/nothing" in line.group(0),
                  "the mod report refuses the screen and says why (%s)" % (line.group(0) if line else None))
            check(re.search(r"(?m)^\s+dw\.test:item/tonic$", rep) is not None and SCREEN_KEY not in
                  re.findall(r"(?m)^\s+(\S+)$", rep), "the pack loads without the map")
            check("map rows: 11 free of 239-246, 250-252 for 0 pack screens" in rep, "no pack screen in the pool")
            f.enter()
            g.warp(HOST, 0)
            check(counter(r, "content.map.entrance_applied") == 0, "no entrance was applied")
            f6 = slot_fields(g)
            check(f6[4] == -1 and f6[5] == -1, "MAP_WARPS slot %d is empty as stock (%s)" % (SLOT, f6))
            c = cells(g)
            check(c == STOCK_CELLS, "the door cells are as stock (%s)" % c)
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "bad_script")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


# ---- saves on pack screens (Task 5) ---------------------------------------------------------------------------------
# The copy's [save]: a non-zero stock exit of MAYO03 and a spawn off the door's back position facing east (0x400), so
# the card tells it from the arrival's exit 0 and the back position, and the partner stands 200 east (+x) of it.
SAVE_EXIT, SPAWN = 1, (1250, 0, 2300, 1024)
SPAWN_PARTNER = (SPAWN[0] + 200, SPAWN[1], SPAWN[2])


def save_pack(tmp):
    """packs/dw.test with its screen's [save] exit and spawn set to SAVE_EXIT and SPAWN."""
    dest = pack_copy(tmp)
    p = os.path.join(dest, "maps", "screen", "map.toml")
    text = open(p, encoding="utf-8").read()
    old = "[save]\nhost = \"stock:map/MAYO03\"\nexit = 0\nspawn = { x = 1350, y = 0, z = 2350, facing = 0 }\n"
    assert old in text
    new = ("[save]\nhost = \"stock:map/MAYO03\"\nexit = %d\nspawn = { x = %d, y = %d, z = %d, facing = %d }\n"
           % ((SAVE_EXIT,) + SPAWN))
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace(old, new))
    return dest


def save_on_screen(a, name):
    """Session 1 of save_here and save_missing: into the test screen, well away from its arrival, a poop pile on its
    row, then Save Anywhere. The card must name MAYO03, the [save] exit and spawn and no pool row anywhere; the
    record's entry carries the screen's key and where the tamer stood. Returns (run, row, the tamer's position as
    saved), row None when it failed (recorded; the caller's finish shuts the run down)."""
    spec = glade_spec(a)
    r = Run(a, name, STATE)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return r, None, None
        f.enter()
        g.warp(HOST, SLOT)
        check(slot_fields(g, SAVE_EXIT)[4] >= 0, "MAYO03 has a stock exit %d (%s)" % (SAVE_EXIT,
                                                                                    slot_fields(g, SAVE_EXIT)))
        v = row_of(map_rows(r), SCREEN_KEY)
        if not check(v in POOL and walk_in(r, "walking in", target=v), "walked into the screen on row %s" % v):
            return r, None, None
        g.advance(20)
        vec = f.calibrate()
        leg = tuple(spec["meadow"][1])
        f.go(leg, lambda: f.near(*leg) or f.screen() != v, limit=60, vec=vec)
        p = f.pos(TAMER)
        sp = spec["spawn"]
        if not check(f.screen() == v and p is not None and abs(p[0] - sp[0]) + abs(p[2] - sp[2]) > 1000,
                     "walked on the screen well away from its arrival (%s, row %d)" % (p, f.screen())):
            return r, None, None
        g.d.write_bytes(bytes([v, 50, 50, 5]), 0x80138504 + 99 * 4)    # WORLD_POOP[99]: a pile on the pack row
        s0, _ = save_anywhere(r)
        ms, tx, ty, tz, _, px, py, pz = struct.unpack_from("<8i", s0)
        check(s0[0x49A] == HOST and s0[0x49C] == SAVE_EXIT, "the card names MAYO03 (row %d) and the [save] exit %d "
              "(exit %d)" % (s0[0x49A], SAVE_EXIT, s0[0x49C]))
        check((tx, ty, tz) == SPAWN[:3] and (px, py, pz) == SPAWN_PARTNER,
              "the card's tamer stands at the [save] spawn %s (%s), the partner 200 east of it as the spawn faces "
              "%s (%s)" % (SPAWN[:3], (tx, ty, tz), SPAWN_PARTNER, (px, py, pz)))
        poop = [s0[0x24 + 4 * i] for i in range(100)]
        check(s0[0x49B] not in POOL and not set(poop) & set(POOL), "no pool row on the card: previous screen %d, "
              "piles on %s" % (s0[0x49B], sorted(set(poop) & set(POOL))))
        check(f.screen() == v and g.d.read(0x80138504 + 99 * 4, 1)[0] == v, "play stays on row %d, the pile with it"
              % v)
        e = newest_entry(r.cards)
        m = re.fullmatch(r"(\S+) - (-?\d+) (-?\d+) (\d+)", e.get("map", ""))
        check(m is not None and m.group(1) == SCREEN_KEY and abs(int(m.group(2)) - p[0]) <= 50
              and abs(int(m.group(3)) - p[2]) <= 50,
              "the record's entry has the map line of the screen and the position %s (%r)" % ((p[0], p[2]),
                                                                                           e.get("map")))
        print("MEASURE saved on row %d at %s, record map %r" % (v, p, e.get("map")), flush=True)
        return r, v, p
    except Exception as e:
        check(False, "session 1: exception: %r" % (e,))
        return r, None, None


def next_session(r, a, name):
    """The same cards in a new session on a fresh port, the earlier fails carried over."""
    r.g.shutdown()
    a.port += 1
    r2 = Run(a, name, STATE, cards=r.cards)
    r2.fails[:0] = r.fails
    return r2


def save_here(a):
    spec = glade_spec(a)
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": save_pack(tmp)})
    try:
        r, v, p = save_on_screen(a, "maps_save_here")
        if v is None:
            return finish(r, "save_here")
        r = next_session(r, a, "maps_save_here_continue")
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "session 2: dw.content filled the arena"):
                return finish(r, "save_here")
            f.enter()
            v2 = row_of(map_rows(r), SCREEN_KEY)
            q = f.pos(TAMER)
            check(v2 in POOL and f.screen() == v2, "CONTINUE put the tamer on the test screen, bound to row %s (row %d)"
                  % (v2, f.screen()))
            check(q is not None and abs(q[0] - p[0]) <= 100 and abs(q[2] - p[2]) <= 100,
                  "at the saved position %s (%s)" % ((p[0], p[2]), q))
            line = re.search(r"loaded slot 0 .*", save_log(r))
            check(line is not None and SCREEN_KEY in line.group(0), "the load line names the screen (%s)"
                  % (line.group(0) if line else None))
            r.shot("continued")
            check(f.gstate() == 0 and g.tamer_state == 0, "the field plays (game state %d)" % f.gstate())
            # next door: out by the screen's exit onto MAYO03 (arriving by the entrance's exit 4), then a save there
            # names the host for the screen before and stock exit 0 for the exit only the entrance adds
            vec = f.calibrate()
            spawn = spec["spawn"]
            for leg in (tuple(spec["meadow"][1]), (spawn[0], spawn[2])):
                f.go(leg, lambda: f.near(*leg) or f.screen() != v2, limit=60, vec=vec)
            f.go((spec["path"][1][0], spec["strip_z"] - 400), lambda: f.screen() != v2 or g.tamer_state == 5, vec=vec)
            ok = f.wait_for(lambda: f.screen() == HOST and g.tamer_state == 0, 30)
            live = g.d.read(CURRENT_SCREEN, 4)
            if check(ok and live[1] == v2 and live[2] == SLOT, "walked out onto MAYO03 by exit %d, the screen before "
                     "row %d (screen, previous, exit, previous exit %s)" % (SLOT, v2, list(live))):
                s0, _ = save_anywhere(r)
                check(list(s0[0x49A:0x49E]) == [HOST, HOST, 0, 0], "a save next door names MAYO03 exit 0, and MAYO03 "
                      "exit 0 for the screen before (screen, previous, exit, previous exit %s)" % list(s0[0x49A:0x49E]))
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "save_here")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


def continue_at_host(r, label, line):
    """CONTINUE on the card saved on the screen, whose screen cannot come back: the tamer on MAYO03 at the [save]
    spawn, the exact log line, no row for the screen, the field playing."""
    f, check = r.f, r.check
    if not check(r.wait_filled(), "%s: dw.content filled the arena" % label):
        return
    f.enter()
    q = f.pos(TAMER)
    check(f.screen() == HOST and q is not None and abs(q[0] - SPAWN[0]) <= 100 and abs(q[2] - SPAWN[2]) <= 100,
          "%s: CONTINUE put the tamer on MAYO03 at the [save] spawn %s (%s, row %d)"
          % (label, SPAWN[:3], q, f.screen()))
    log = save_log(r)
    check(line in log.splitlines(), "%s: the log has %r (%s)" % (label, line, re.findall(r".*saved on .*", log)))
    check(row_of(map_rows(r), SCREEN_KEY) is None, "%s: no row holds the screen" % label)
    r.shot("continued")
    check(f.gstate() == 0 and r.g.tamer_state == 0, "%s: the field plays (game state %d)" % (label, f.gstate()))


def save_missing(a):
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": save_pack(tmp)})
    installed = os.path.join(a.build, "mods", "packs", "dw.test")
    try:
        r, v, p = save_on_screen(a, "maps_save_missing")
        if v is None:
            return finish(r, "save_missing")
        r.g.shutdown()
        shutil.rmtree(os.path.join(installed, "maps"))                 # session 2: the pack stays, its map goes
        r = next_session(r, a, "maps_save_missing_no_map")
        try:
            check = r.check
            check("dw.test:item/tonic" in r.report() if r.wait_filled() else False, "session 2: dw.test is installed")
            continue_at_host(r, "session 2", "slot 0: saved on %s, which the content pack dw.test no longer has: back "
                             "at stock:map/MAYO03" % SCREEN_KEY)
        except Exception as e:
            r.check(False, "session 2: exception: %r" % (e,))
        r.g.shutdown()
        shutil.rmtree(installed)                                       # session 3: the whole pack goes (packs stays)
        r = next_session(r, a, "maps_save_missing_no_pack")
        try:
            r.check("dw.test:item/tonic" not in r.report() if r.wait_filled() else False,
                    "session 3: dw.test is not installed")
            continue_at_host(r, "session 3", "slot 0: saved on %s, whose pack is not installed: back at "
                             "stock:map/MAYO03" % SCREEN_KEY)
        except Exception as e:
            r.check(False, "session 3: exception: %r" % (e,))
        return finish(r, "save_missing")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


# ---- the glade from its folder (Task 6) -----------------------------------------------------------------------------
GLADE_STATE = PKG("dw.newmaps", "glade")
GLADE_KEY = "dw.glade:map/glade"
OLD_RESUME = (1350, 0, 2350, 0)          # the old dw_newmaps.c's glade resume (its warp slot 1): MAYO03 exit 0, here


def old_dll_card(seed, cards, host, at, triggers=()):
    """The seed's card with slot 0 rewritten as an old map DLL package wrote a save made on its screens (dw_newmaps.c
    move_save_to_host before the map became a folder): `host` exit 0, the tamer at `at` (x, y, z, facing: the screen's
    resume slot), the partner 200 on along that facing, the waypoint tiles of that spot; previous screen `host` exit 0
    (its remap turned a previous screen on the map, or the host's new exit, into those). `triggers` set (the map's
    progress, which the card's trigger area carries). Both payload copies, the checksum recomputed. No record beside it.
    Returns the tiles."""
    from verify_roster_training import seed_cards
    from dw15_cards import BLOCK, PAYLOAD, checksum, saves
    from gen_factory import partner_at
    if not seed_cards(seed, cards):
        raise SystemExit("No memory card to seed from at %s" % seed)
    path = os.path.join(cards, "card1.mcd")
    card = bytearray(open(path, "rb").read())
    block = next(b for s, b, _ in saves(bytes(card)) if s == 0)
    p = bytearray(card[block * BLOCK + PAYLOAD[0]:block * BLOCK + PAYLOAD[0] + 0xF00])
    x, y, z, rot = at
    px, pz = partner_at(x, z, rot)                                               # tamer.c loadMapEntities
    tx, ty = E.tile_of(x, z)                                                     # getModelTile (C truncation)
    p[0x49A:0x49E] = bytes([host, host, 0, 0])                                   # screen, previous, exit, previous exit
    struct.pack_into("<3i", p, 0x04, x, y, z)
    struct.pack_into("<3i", p, 0x14, px, y, pz)
    p[0x4DA:0x4E1] = bytes([tx, ty, 0, 0, tx, ty, 0])
    for t in triggers:
        p[0x385 + t // 8] |= 1 << (t % 8)
    struct.pack_into("<I", p, 0x4FC, checksum(p))
    for o in PAYLOAD:
        card[block * BLOCK + o:block * BLOCK + o + 0xF00] = p
    open(path, "wb").write(card)
    return tx, ty


def old_card(a):
    """A card the old package saved in the glade loads with the glade from its folder: CONTINUE stands the tamer on
    MAYO03 at the old resume spot, the MAYO03 load binds the glade to a pool row and applies its door (slot 4 at the
    back position, to that row's arrival 0; the 12 cells), and walking north through it reaches the glade at its
    arrival. Nothing in mods/packs: dw.test's screen holds the same slot."""
    cards = os.path.join(a.build, "verify_content", "maps_old_card_cards")
    tiles = old_dll_card(a.seed, cards, HOST, OLD_RESUME)
    print("MEASURE the old card: MAYO03 exit 0 at %s, tiles %s" % (OLD_RESUME[:3], tiles), flush=True)
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        raise SystemExit("this mode needs an empty packs folder: %s holds %s" % (packs, os.listdir(packs)))
    r = Run(a, "maps_old_card", GLADE_STATE, cards=cards)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return finish(r, "old_card")
        check(re.search(r"(?m)^\s+%s$" % re.escape(GLADE_KEY), r.report()) is not None,
              "the glade feature loads its folder: %s is in the report" % GLADE_KEY)
        f.enter()
        q = f.pos(TAMER)
        check(f.screen() == HOST and q is not None and abs(q[0] - OLD_RESUME[0]) <= 100
              and abs(q[2] - OLD_RESUME[2]) <= 100,
              "CONTINUE put the tamer on MAYO03 at the old resume spot %s (%s, row %d)" % (OLD_RESUME[:3], q, f.screen()))
        v = row_of(map_rows(r), GLADE_KEY)
        if not check(v in POOL, "the MAYO03 load bound the glade to pool row %s" % v):
            return finish(r, "old_card")
        check(counter(r, "content.map.entrance_applied") >= 1, "the glade's door was applied")
        door_in_place(r, "on MAYO03", target=v, target_exit=0)
        r.shot("old_card_host")
        if walk_in(r, "through the glade's door", target=v):
            g.advance(20)
            p, sp = f.pos(TAMER), glade_spec(a)["spawn"]
            check(p is not None and (p[0], p[2]) == (sp[0], sp[2]), "arrived at the glade's arrival %s (%s)"
                  % ((sp[0], sp[2]), p))
            r.shot("old_card_glade")
            check(f.gstate() == 0, "the field plays (game state %d)" % f.gstate())
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "old_card")


# ---- the hauls' Tech Disks: the catch-up (Part 9 Phase C Task 4) ---------------------------------------------------
# Literals, not read from the generators, so a generator change shows here: per boss its map feature, the pack whose
# flag boss_disk the catch-up keeps, the screens whose arrival holds it, the haul's stock trigger, the disk, its name,
# the boss (screen, record slot, bits its win pays with the haul's, the haul's kinds with the disk) and the spec.json
# that places it.
CATCHUP_MAPS = {
    "glade": (PKG("dw.newmaps", "glade"), "dw.glade", ["dw.glade:map/glade"], 630,
              "dw.moves:item/bramble_snare_disk", "Bramble Disk", ("dw.glade:map/glade", 0, 5000 + 60000, 9),
              "spec.json"),
    "factory": (PKG("dw.newmaps.factory", "factory"), "dw.factory", ["dw.factory:map/afac4"], 629,
                "dw.moves:item/static_tempest_disk", "Static Disk", ("dw.factory:map/afac4", 0, 9999, 8),
                os.path.join("factory", "spec.json")),
    "market": (PKG("dw.newmaps.market", "market"), "dw.market", ["dw.market:map/bmhd4", "dw.market:map/bmbr1"], 631,
               "dw.moves:item/meteor_fist_disk", "Meteor Disk", ("dw.market:map/bmhd4", 0, 9999 + 100000, 9),
               os.path.join("market", "spec.json")),
}
LEFT_HERE, FULL, MAKE_ROOM = "A Tech Disk was left here.", "Your bag is full.", "Make room and come back."
def arrive(r, key, lines, timeout=40):
    """Onto pack screen `key` by the game's own door code (tamer state 5, exit 0; the screen bound first), without
    waiting for control as Game.warp does: an arrival box holds the Tamer in state 6. Every box the arrival shows is
    read, then pressed. Returns (row, the texts of `lines` the boxes showed, in order)."""
    g, f = r.g, r.f
    if row_of(map_rows(r), key) is None:
        r.cmd("map bind " + key)
        f.wait_for(lambda: row_of(map_rows(r), key) is not None, 30)
    v = row_of(map_rows(r), key)
    g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
    g.set("target_map", v)
    g.set("current_exit", 0)
    g.set_atomic(("tamer_state", 5), ("tamer_substate", 0))
    f.wait_for(lambda: f.screen() == v, 60)
    seen = f.press_boxes(lines, timeout)
    idle = f.i32(IS_SCRIPT_PAUSED) == 1 and g.tamer_state == 0 and f.gstate() == 0
    r.check(f.screen() == v and idle, "onto %s (row %s): in control after its arrival (boxes %s)" % (key, v, seen))
    return v, seen


def catchup(a, boss):
    """The haul's Tech Disk for a save that took the haul before Phase C (Ruling M6, docs/GAME.md 7.17): the seed card
    with the haul's trigger N set and the map pack's flag boss_disk clear, the map feature on (nothing in mods/packs).
    Each screen is entered by the game's door code (arrive). A full bag: the arrival's box says so, the bag is
    unchanged and the flag clear. One free slot: the box names the disk, it is the only change to the bag and the flag
    is set. Again: no box, no change. On the market both screens hold the catch-up on dw.market's one flag: the disk
    comes on BMBR1 after BMHD4's refusal, then neither pays again. Then a new save's path: N and the flag clear, the
    disk taken out, the boss beaten with room: the whole haul with exactly one disk, N and the flag set, and two more
    arrivals change nothing."""
    from verify_moves import no_poop                   # ledger P-1
    from verify_house import clear_trigger
    state, pack, keys, n, disk, name, (boss_key, slot, bits, kinds), spec_file = CATCHUP_MAPS[boss]
    spec = json.load(open(os.path.join(a.build, "newmap", spec_file)))
    lines = [LEFT_HERE, FULL, MAKE_ROOM, "Got %s x1!" % name]
    full_box, got_box = [LEFT_HERE, FULL, MAKE_ROOM], [LEFT_HERE, "Got %s x1!" % name]
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        raise SystemExit("this mode needs an empty packs folder: %s holds %s" % (packs, os.listdir(packs)))
    r = Run(a, "maps_catchup_" + boss, state)
    g, f, check = r.g, r.f, r.check
    counts = lambda: {t: k for t, k in zip(f.bag()[:30], f.bag()[30:60]) if t != 0xFF}   # noqa: E731
    away = lambda: g.warp(HOST, 0)                                                        # noqa: E731

    def visit(key, want, label):
        """Onto `key`: the boxes are `want`; the bag before and after."""
        before = counts()
        v, seen = arrive(r, key, lines)
        check(seen == want, "%s: %s's arrival showed %s (%s)" % (label, key, want or "no box", seen))
        after = counts()
        away()
        return before, after

    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return finish(r, "catchup_" + boss)
        f.enter()
        size = f.bag()[90]
        f.set_trigger(n)
        check(f.trigger(n) and flag(r, "boss_disk", pack) == 0, "a save that took the haul before Phase C: trigger %d "
              "set, %s boss_disk %s" % (n, pack, flag(r, "boss_disk", pack)))
        fillers = [(t, 1) for t in range(40, 40 + size)]                                 # stock items, none a haul's
        f.set_bag(fillers)
        before, after = visit(keys[0], full_box, "a full bag (%d slots)" % size)
        check(after == before and flag(r, "boss_disk", pack) == 0, "a full bag: the bag unchanged (%s), boss_disk %s"
              % ("same" if after == before else after, flag(r, "boss_disk", pack)))
        f.set_bag(fillers[:size - 1])
        before, after = visit(keys[-1], got_box, "one free slot")
        v = bound_value(r.log, disk)
        check(v is not None and after == {**before, v: 1} and flag(r, "boss_disk", pack) == 1,
              "one free slot: the only change to the bag is %s x1 (item value %s: %s), boss_disk %s"
              % (disk, v, {t: k for t, k in after.items() if before.get(t) != k}, flag(r, "boss_disk", pack)))
        for key in keys:
            before, after = visit(key, [], "again")
            check(after == before and flag(r, "boss_disk", pack) == 1, "again on %s: the bag unchanged (%s)"
                  % (key, "same" if after == before else after))
        # a new save's path: the haul won with room pays the disk once, and no arrival adds another
        var_set(r, pack, "boss_disk", 0)
        clear_trigger(f, n)
        f.set_bag([])
        check(not f.trigger(n) and flag(r, "boss_disk", pack) == 0, "a new save: trigger %d clear, boss_disk 0" % n)
        row, shown = arrive(r, boss_key, lines)
        check(shown == [], "a new save: %s's arrival shows no box (%s)" % (boss_key, shown))
        vec = f.calibrate()
        if boss == "glade":
            x, z, centre = spec["boss"]["at"][0], spec["boss"]["at"][2], tuple(spec["meadow"][1])
        else:
            x, z = next(c["at"] for sc in spec["screens"] if sc["key"] == boss_key for c in sc["cast"]
                        if c["slot"] == slot)
            centre = (x, z - 700)
        no_poop(g)
        f.talk(vec, (x, 0, z), centre)
        f.win_group([slot], bits, row)
        got = counts()
        check(len(got) == kinds and got.get(v) == 1 and f.trigger(n) and flag(r, "boss_disk", pack) == 1,
              "the win paid the haul into the empty bag: %d kinds, exactly one %s (%s), trigger %d set, boss_disk %s"
              % (kinds, disk, got, n, flag(r, "boss_disk", pack)))
        away()
        for key in keys + keys:
            before, after = visit(key, [], "after the win")
            check(after == before and after.get(v) == 1, "after the win, on %s: one disk, the bag unchanged (%s)"
                  % (key, "same" if after == before else after))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "catchup_" + boss)


def catchup_resume(a):
    """The catch-up on CONTINUE into a screen that resumes inside (final review F8): a card saved inside the glade with
    trigger 630 set and dw.glade's boss_disk clear (Save Anywhere; the glade entered with the flag set, so its arrival
    paid nothing, then cleared), the bag empty. Relaunched, CONTINUE resumes in the glade and its arrival runs: the box
    names the disk, the disk is in the bag once, control returns and the flag is set."""
    state, pack, (key,), n, disk, name = CATCHUP_MAPS["glade"][:6]
    state += PKG("dw.vanilla.qol", "save-anywhere")
    lines = [LEFT_HERE, FULL, MAKE_ROOM, "Got %s x1!" % name]
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        raise SystemExit("this mode needs an empty packs folder: %s holds %s" % (packs, os.listdir(packs)))
    r = Run(a, "maps_catchup_resume", state)
    try:
        if not r.check(r.wait_filled(), "dw.content filled the arena"):
            return finish(r, "catchup_resume")
        r.f.enter()
        r.f.set_trigger(n)
        var_set(r, pack, "boss_disk", 1)
        r.f.set_bag([])
        _row, shown = arrive(r, key, lines)
        r.check(shown == [], "into the glade with boss_disk set: no box (%s)" % shown)
        var_set(r, pack, "boss_disk", 0)
        r.check(r.f.trigger(n) and flag(r, "boss_disk", pack) == 0, "before the save: trigger %d set, boss_disk %s"
                % (n, flag(r, "boss_disk", pack)))
        save_anywhere(r)
        r.g.shutdown()
        a.port += 1
        r2 = Run(a, "maps_catchup_resume_continue", state, cards=r.cards)
        r2.fails[:0] = r.fails
        r = r2
        if not r.check(r.wait_filled(), "the relaunch filled the arena"):
            return finish(r, "catchup_resume")
        r.f.enter()                                     # its crosses press the arrival's boxes; it returns in control
        r.g.advance(60)
        wide = lambda t: t.translate({32: 0x3000, 46: 0x3002, **{c: c + 0xFEE0 for c in range(33, 127) if c != 46}}
                                     ).encode("shift_jis")              # press_boxes' encoding  # noqa: E731
        text, v, bag = r.g.d.read(*TEXT_LINES), bound_value(r.log, disk), r.f.bag()
        counts = {t: k for t, k in zip(bag[:30], bag[30:60]) if t != 0xFF}
        r.check(r.f.screen() == row_of(map_rows(r), key), "CONTINUE resumed in the glade (row %s)" % r.f.screen())
        r.check(wide(LEFT_HERE) in text and wide("Got %s x1!" % name) in text,
                "the arrival's box said %r and %r" % (LEFT_HERE, "Got %s x1!" % name))
        r.check(v is not None and counts == {v: 1} and flag(r, "boss_disk", pack) == 1 and r.f.trigger(n),
                "the bag holds only %s x1 (item value %s: %s), boss_disk %s, trigger %d set"
                % (disk, v, counts, flag(r, "boss_disk", pack), n))
        r.check(r.g.tamer_state == 0 and r.f.gstate() == 0, "in control after the arrival")
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return finish(r, "catchup_resume")


# ---- pack flags and variables (Part 8 Phase B Task 1) ----------------------------------------------------------------
FLAGS_KEY = "dw.test:map/flags"
SHUT, OPEN, TWICE, CLOSES = ("The gate is shut.", "The gate is open.", "Talked twice or more.",  # dw.test/maps/flags
                             "The gate closes.")
TRIGGERS = (0x801BDFCD, 100)                                                           # docs/GAME.md 4.8
FLAG_STATE = 6                                                                         # the savestate slot
VAR_ROWS = (ARENA + L["CONTENT_OFF_PACK_VARS"], 128, 32)       # content_saves.h: 128 rows of u8 pack, u8 len, u16,
#                                                                i32 value, char name[24]


def flags_pack(tmp):
    """packs/dw.test with maps/screen left out and its door given to maps/flags (two folders on one spot are refused)."""
    dest = os.path.join(tmp, "dw.test")
    shutil.copytree(TEST_PACK, dest, ignore=maps_only("flags"))
    good = open(os.path.join(TEST_PACK, "maps", "screen", "map.toml"), encoding="utf-8").read()
    with open(os.path.join(dest, "maps", "flags", "map.toml"), "a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n" + good[good.index("# A door added"):good.index("# A card")])
    return dest


def flag(r, name="gate", pack="dw.test"):
    got = r.cmd("flag %s %s" % (pack, name)).strip()
    return int(got) if got in ("0", "1") else got


def var_rows(r):
    """The pack-variable rows in the arena: {name: (row, pack index, value)}."""
    base, n, size = VAR_ROWS
    b, out = r.g.d.read(base, n * size), {}
    for i in range(n):
        pack, ln, value = struct.unpack_from("<BBxxi", b, i * size)
        if pack:
            out[b[i * size + 8:i * size + 8 + ln].decode()] = (i, pack, value)
    return out


def record_list(e, key):
    return "%s = [%s]\n" % (key, ", ".join('"%s"' % v for v in e[key]))


def edit_newest(cards, old, new):
    """The record with the newest entry's line old (as the build wrote it) replaced by new; format 6 again when no
    entry has flags left, as the Phase B build wrote it, and 7 when one has."""
    p = os.path.join(cards, RECORD)
    text = open(p, encoding="utf-8").read()
    at = text.rindex(old)
    text = text[:at] + new + text[at + len(old):]
    text = re.sub(r"(?m)^format = \d+$", "format = %d" % (7 if "\nflags = [" in text else 6), text, 1)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return newest_entry(cards)


def phase_b_vars(cards):
    """The newest record entry rewritten as the Phase B build wrote it: no flags key, the flag a variable line holding
    1 (rows in the order made: gate at the first talk, then talks), format 6. The fixture of a card saved by that
    build."""
    e = newest_entry(cards)
    edit_newest(cards, record_list(e, "flags"), "")
    return edit_newest(cards, record_list(e, "vars"), 'vars = ["dw.test gate 1", "dw.test talks 2"]\n')


def flag_talk(r, vec, spec):
    """Talk to the screen's figure, a press on each box until the script is idle: the lines shown, in order."""
    g, f = r.g, r.f
    g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
    f.open_talk(vec, spec["boss"]["at"], tuple(spec["meadow"][1]))
    seen, end = [], time.time() + 40
    while time.time() < end and f.i32(IS_SCRIPT_PAUSED) != 1:
        g.advance(30)
        text = g.d.read(*TEXT_LINES)
        seen += [t for t in (SHUT, OPEN, TWICE, CLOSES) if t not in seen and text.find(E.dialog_text([t])) >= 0]
        g.route("4:cross,20:none")
    g.advance(30)
    print("MEASURE talk: %s" % seen, flush=True)
    return seen


def flags(a):
    """dw.test's flags screen (its talk: `if flag gate` the open line, else the shut line and `set flag gate`; then
    `add var talks 1`, `if var talks >= 2` a third line, `if var talks >= 3` `clear flag gate` and a fourth), with the
    glade, factory and market off:
      - talk twice: the shut line, then the open line and the third; `content flag` reads 0, then 1; the variable
        reads 1, then 2; the 100 trigger bytes are as before; every getTriggerOffset call with a band id came from
        isTriggerSet, setTrigger or unsetTrigger (no other $ra), from the interpreter or a shard, never the stale
        static body;
      - the flag is a bit, not a variable row (Part 8 Phase C): the arena's variable rows hold no gate row;
      - a save state, then the variable set to 9 and the flag cleared, the state loaded: the variable is 2 again and
        the flag 1;
      - a Phase B save state (the flag cleared, a gate variable row holding 1 written into the arena, saved, loaded):
        the row is gone and the flag reads 1;
      - Save Anywhere there: the record entry holds the flag in its flags key (format 7); the entry rewritten as the
        Phase B build wrote it (phase_b_vars: format 6, the flag a vars line holding 1); CONTINUE in a new session: the
        flag holds, with no row; a third talk shows the open line, the third and the fourth, and clears the flag: it
        reads 0, by unsetTrigger once, the trigger bytes as before; the loaded entry given a flags string of a pack not
        installed, Save Anywhere again: the new entry carries it and has no gate;
      - a new session, the flag set at the title, NEW GAME: it reads 0;
      - a new session on the card with its record removed, the flag set at the title, CONTINUE: it reads 0."""
    spec = glade_spec(a)
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": flags_pack(tmp)})
    r = None
    try:
        r = Run(a, "maps_flags", STATE)
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "flags")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), FLAGS_KEY)
            if not check(v in POOL and walk_in(r, "walking in", target=v), "walked into the flags screen on row %s" % v):
                return finish(r, "flags")
            g.advance(20)
            vec = f.calibrate()
            check(flag(r) == 0 and var_get(r, "dw.test", "talks") == "unset", "before the talks the flag reads 0 and "
                  "the variable is unset (%s, %s)" % (flag(r), var_get(r, "dw.test", "talks")))
            trig, c0 = g.d.read(*TRIGGERS), r.counters()
            check(flag_talk(r, vec, spec) == [SHUT], "the first talk shows the shut line only")
            check((flag(r), var_get(r, "dw.test", "talks")) == (1, 1), "then the flag reads 1 and talks is 1 (%s, %s)"
                  % (flag(r), var_get(r, "dw.test", "talks")))
            check(flag_talk(r, vec, spec) == [OPEN, TWICE], "the second talk shows the open line, then the third")
            check((flag(r), var_get(r, "dw.test", "talks")) == (1, 2), "the flag still reads 1 and talks is 2 (%s, %s)"
                  % (flag(r), var_get(r, "dw.test", "talks")))
            now = g.d.read(*TRIGGERS)
            check(now == trig, "the 100 trigger bytes at 0x801BDFCD are as before the talks (changed at %s)"
                  % [i for i in range(100) if now[i] != trig[i]])
            c1 = r.counters()
            d = {k[len("content."):]: c1.get(k, 0) - c0.get(k, 0) for k in set(c1) | set(c0)
                 if k.startswith("content.flag.")}
            print("MEASURE getTriggerOffset with band ids: %s" % json.dumps(d, sort_keys=True), flush=True)
            # talk 1: test gate, set gate, set talks, test talks twice; talk 2: test gate, set talks, test talks twice
            check(d.get("flag.test", 0) == 6 and d.get("flag.set", 0) == 3 and not d.get("flag.unset")
                  and not d.get("flag.other") and not d.get("flag.unknown") and not d.get("flag.write_failed"),
                  "the override answered every band id: isTriggerSet 6 times and setTrigger 3 times, no other caller")
            rows = var_rows(r)
            check("gate" not in rows and "talks" in rows, "the flag takes no variable row (rows: %s)" % rows)
            # a save state carries the variables and the flag bits (guest memory)
            g.savestate("save", FLAG_STATE)
            var_set(r, "dw.test", "talks", 9)
            var_set(r, "dw.test", "gate", 0)
            check(var_get(r, "dw.test", "talks") == 9 and flag(r) == 0, "talks set to 9 and the flag cleared after the "
                  "save state (%s, %s)" % (var_get(r, "dw.test", "talks"), flag(r)))
            g.savestate("load", FLAG_STATE)
            g.settle()
            check(var_get(r, "dw.test", "talks") == 2 and flag(r) == 1, "the state loaded: talks is 2 again and the "
                  "flag 1 (%s, %s)" % (var_get(r, "dw.test", "talks"), flag(r)))
            # a Phase B save state: the flag clear, a gate row holding 1 in a free row
            var_set(r, "dw.test", "gate", 0)
            rows = var_rows(r)
            free = min(set(range(VAR_ROWS[1])) - {v[0] for v in rows.values()})
            g.d.write_bytes(struct.pack("<BBxxi24s", rows["talks"][1], 4, 1, b"gate"), VAR_ROWS[0] + free * VAR_ROWS[2])
            check(var_rows(r).get("gate") == (free, rows["talks"][1], 1) and flag(r) == 0,
                  "a gate row holding 1 written into row %d, the flag clear" % free)
            c0 = r.counters()
            g.savestate("save", FLAG_STATE)
            g.savestate("load", FLAG_STATE)
            g.settle()
            moved = r.counters().get("content.save.flag_row_moved", 0) - c0.get("content.save.flag_row_moved", 0)
            check(flag(r) == 1 and "gate" not in var_rows(r) and moved == 1, "the Phase B state loaded: the row went to "
                  "the flag's bit (flag %s, rows %s, moved %d)" % (flag(r), var_rows(r), moved))
            s0, _ = save_anywhere(r)
            check(s0[0x49A] == HOST and f.screen() == v, "saved on the screen, the card naming MAYO03")
            e = newest_entry(r.cards)
            check(e.get("flags") == ["dw.test gate"] and e.get("vars") == ["dw.test talks 2"]
                  and read_record(r.cards).get("format") == 7, "the record's entry holds the flag in its flags key, "
                  "format 7, and talks alone in vars (%s, %s)" % (e.get("flags"), e.get("vars")))
            e = phase_b_vars(r.cards)
            check(e.get("vars") == ["dw.test gate 1", "dw.test talks 2"] and "flags" not in e
                  and read_record(r.cards).get("format") == 6, "the entry rewritten as the Phase B build wrote it")
        except Exception as e:
            check(False, "session 1: exception: %r" % (e,))
            return finish(r, "flags")

        r = next_session(r, a, "maps_flags_continue")
        g, f, check = r.g, r.f, r.check
        try:
            check(r.wait_filled(), "session 2: dw.content filled the arena")
            f.enter()
            v = row_of(map_rows(r), FLAGS_KEY)
            check(v in POOL and f.screen() == v, "CONTINUE put the tamer back on the flags screen (row %s)" % v)
            check(flag(r) == 1 and "gate" not in var_rows(r), "after CONTINUE on the Phase B entry the flag reads 1, "
                  "in its bit, not a row (%s, rows %s)" % (flag(r), var_rows(r)))
            g.advance(20)
            # session 1's pad directions: the screen's camera is fixed, and a calibration this soon after CONTINUE
            # measured a wrong north (run 2026-12-05, port 8432: the walk at the figure ran off to x 1750)
            trig, c0 = g.d.read(*TRIGGERS), r.counters()
            check(flag_talk(r, vec, spec) == [OPEN, TWICE, CLOSES], "the third talk shows the open line, the third "
                  "and the fourth")
            check((flag(r), var_get(r, "dw.test", "talks")) == (0, 3), "`clear flag gate` cleared it: the flag reads 0 "
                  "and talks is 3 (%s, %s)" % (flag(r), var_get(r, "dw.test", "talks")))
            now, c1 = g.d.read(*TRIGGERS), r.counters()
            check(now == trig, "the 100 trigger bytes are as before the talk (changed at %s)"
                  % [i for i in range(100) if now[i] != trig[i]])
            d = {k[len("content."):]: c1.get(k, 0) - c0.get(k, 0) for k in set(c1) | set(c0)
                 if k.startswith("content.flag.")}
            print("MEASURE getTriggerOffset with band ids: %s" % json.dumps(d, sort_keys=True), flush=True)
            # test gate, set talks, test talks twice, clear gate
            check(d.get("flag.test", 0) == 3 and d.get("flag.set", 0) == 1 and d.get("flag.unset", 0) == 1
                  and not d.get("flag.other") and not d.get("flag.unknown") and not d.get("flag.write_failed"),
                  "the clear came by unsetTrigger once (isTriggerSet 3, setTrigger 1), no other caller")
            # the entry this game came from (the stamp) given a pack that is not installed: the next save carries its
            # string as it is, and the cleared gate is not written
            e = newest_entry(r.cards)
            edit_newest(r.cards, record_list(e, "vars"), record_list(e, "vars") + 'flags = ["dw.gone x y"]\n')
            save_anywhere(r)
            e = newest_entry(r.cards)
            check(e.get("flags") == ["dw.gone x y"] and e.get("vars") == ["dw.test talks 3"],
                  "a second save carries dw.gone's flags string and writes no gate (%s, %s)"
                  % (e.get("flags"), e.get("vars")))
        except Exception as e:
            check(False, "session 2: exception: %r" % (e,))

        # NEW GAME on blank cards: the saved card's slot list would take the title's crosses (verify_starters)
        cards = r.cards
        r.g.shutdown()
        a.port += 1
        r2 = Run(a, "maps_flags_new_game", STATE, cards=blank_cards(a, "maps_flags_new_game"))
        r2.fails[:0] = r.fails
        r = r2
        g, f, check = r.g, r.f, r.check
        try:
            check(r.wait_filled(), "session 3: dw.content filled the arena")
            check(var_set(r, "dw.test", "gate", 1) == "ok" and flag(r) == 1, "at the title the flag is set")
            f.new_game()
            check(flag(r) == 0 and var_get(r, "dw.test", "talks") == "unset", "after NEW GAME the flag reads 0 and "
                  "talks is unset (%s, %s)" % (flag(r), var_get(r, "dw.test", "talks")))
        except Exception as e:
            check(False, "session 3: exception: %r" % (e,))

        r.g.shutdown()
        for n in (RECORD, RECORD + ".bak"):                 # the card's save has no record entry now
            if os.path.exists(os.path.join(cards, n)):
                os.remove(os.path.join(cards, n))
        a.port += 1
        r2 = Run(a, "maps_flags_no_entry", STATE, cards=cards)
        r2.fails[:0] = r.fails
        r = r2
        g, f, check = r.g, r.f, r.check
        try:
            check(r.wait_filled(), "session 4: dw.content filled the arena")
            check(var_set(r, "dw.test", "gate", 1) == "ok" and flag(r) == 1, "at the title the flag is set")
            f.enter()
            check(flag(r) == 0, "CONTINUE on the card with no record entry: the flag reads 0 (%s)" % flag(r))
            check(f.screen() == HOST, "it loaded on MAYO03, the card's screen (row %d)" % f.screen())
        except Exception as e:
            check(False, "session 4: exception: %r" % (e,))
        return finish(r, "flags")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


CAST_KEY, TESTER = "dw.test:map/cast", "dw.test:digimon/tester"
AFAC = os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps.factory", "1.0.0", "factory-pack", "maps", "afac2")
GUARD_A = (-2000, 0, -2700)                    # AFAC2 record 0 (a Guardromon in the art, script id 5)
KOROMON = 2
MAP_DIGIMON_TABLE, ENTITY_TABLE = 0x8013CB50, 0x8012F344
CAST_TALK = "Halt, intruder."
CAST_TOML = """
[[character]]
name = "guard_a"
record = 0
digimon = "stock:digimon/koromon"

[[character]]
name = "tester"
record = 2
digimon = "%s"
autotalk = 1

[[character]]
name = "tester_b"
record = 1
digimon = "%s"

[[character]]
name = "tester_c"
record = 3
digimon = "%s"

[[character]]
name = "giro"
record = 4
digimon = "stock:digimon/koromon"
when = "flag cast_open"
""" % (TESTER, TESTER, TESTER)
CAST2_KEY = "dw.test:map/cast2"
CAST_SCRIPT = ('section arrival\nend\n\nsection talk 5\nsay "%s"\nset flag cast_open\nfight guard_a\n'
               'warp %s start\nend\n' % (CAST_TALK, CAST2_KEY)
               + "".join("\nsection talk %d\nend\n" % n for n in (6, 7, 9)) + "\nsection talk 8\nfight tester\nend\n")


WIDE_TOML = "".join('\n[[character]]\nname = "w%d"\nrecord = %d\ndigimon = "stock:digimon/koromon"\nwhen = "%s"\n'
                    % (i, i, ("not flag wide_a", "flag wide_b", "not flag wide_c")[i // 2]) for i in range(6))


def six_records(built):
    """AFAC2's screen.map with its last record copied up to 6 records (the largest cast section needs more than 5)."""
    b = bytearray(built)
    words = struct.unpack_from("<I", b)[0] // 4
    off = struct.unpack_from("<%dI" % words, b)
    at = off[-2] + 122
    for _ in range(struct.unpack_from("<h", b, off[-2] + 120)[0] - 1):
        at += 84 + 6 * struct.unpack_from("<h", b, at + 0x42)[0]
    rec = bytes(b[at:off[-1]])
    b[off[-1]:off[-1]] = rec
    struct.pack_into("<h", b, off[-2] + 120, struct.unpack_from("<h", b, off[-2] + 120)[0] + 1)
    struct.pack_into("<I", b, 4 * (words - 1), off[-1] + len(rec))
    return bytes(b)


def cast_pack(tmp, wide=False):
    """packs/dw.test without its screens, plus maps/cast: dw.test's screen's map.toml with the arrival at AFAC2's warp
    slot 0 spawn, the cast above, CAST_SCRIPT and AFAC2's built pair. `wide`: a 6-record map and WIDE_TOML instead
    (6 conditional records, an 80 B section), no CAST_SCRIPT talks."""
    dest = os.path.join(tmp, "dw.test")
    shutil.copytree(TEST_PACK, dest, ignore=maps_only())
    good = open(os.path.join(TEST_PACK, "maps", "screen", "map.toml"), encoding="utf-8").read()
    d = os.path.join(dest, "maps", "cast")
    os.makedirs(d)
    with open(os.path.join(d, "map.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(good.replace('name = "Test screen"', 'name = "Cast screen"').replace("x = -100\n", "x = 0\n", 1)
                 + (WIDE_TOML if wide else CAST_TOML))
    with open(os.path.join(d, "script.txt"), "w", newline="\n") as fh:
        fh.write("section arrival\nend\n" if wide else CAST_SCRIPT)
    for built in ("screen.map", "screen.tfs"):
        shutil.copyfile(os.path.join(AFAC, built), os.path.join(d, built))
    if wide:
        with open(os.path.join(d, "screen.map"), "wb") as fh:
            fh.write(six_records(open(os.path.join(AFAC, "screen.map"), "rb").read()))
    d = os.path.join(dest, "maps", "cast2")  # no door: only cast's warp leads here (install_packs adds the glade's pair)
    os.makedirs(d)
    with open(os.path.join(d, "map.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(good[:good.index("# A door added")].replace('name = "Test screen"', 'name = "Cast hall"')
                 + good[good.index("# A card"):])
    with open(os.path.join(d, "script.txt"), "w", newline="\n") as fh:
        fh.write("section arrival\nend\n")
    return dest


def flee_to(r, row):
    """f.flee, landing on `row` wherever the game puts the tamer there."""
    g, f = r.g, r.f
    f.partner(998, 9999)   # Brains 999 would earn medal 7: the tamer then waits on its announcement
    arrived = lambda: (f.screen() == row and f.gstate() == 0 and g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1)
    end = time.time() + 120
    while time.time() < end and not arrived():  # the command bytes keep the last battle's values: act while in battle
        if f.gstate() == 1:
            g.route("6:left,12:none" if g.d.read(HOVERED_COMMAND, 1)[0] != 1 else "6:cross,12:none")
        elif g.tamer_state == 20 and f.gstate() == 0:   # an announcement (a medal, a level) waits for a button
            g.route("4:cross,20:none")
        else:
            g.advance(5)
    ok = arrived()
    g.advance(120)
    return r.check(ok, "fled to row %d (now row %d, game %d, tamer %d)" % (row, f.screen(), f.gstate(), g.tamer_state))


def cast_npcs(f):
    """{record: type} for the placed map NPCs (ENTITY_TABLE[record + 2] set)."""
    return {s: n["type"] for s, n in ((s, f.npc(s)) for s in range(8)) if n}


def slot_log_line(r, pattern, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        m = re.findall(pattern, r.slot_log(), re.M)
        if m:
            return m[-1]
        time.sleep(0.1)
    return None


def cast(a, wide=False):
    from verify_content import slot_table
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": cast_pack(tmp, wide)})
    try:
        r = Run(a, "maps_cast", STATE)
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "cast")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), CAST_KEY)
            if not check(v in POOL, "the MAYO03 load bound %s to pool row %s" % (CAST_KEY, v)):
                return finish(r, "cast")
            sec = g.d.read(MAPHEAD + SECTIONS + SECTION_MAX * pool_index(v), SECTION_MAX)
            if wide:   # 6 conditional records on 3 conditions: 14 + 3 x (12 + 2 x 4 + 2) = 80 B, past the old 64
                end = sec.index(b"\xfe\x00", 12) + 2
                print("MEASURE row %d wide section: %s" % (v, sec.hex(" ")), flush=True)
                check(end == 80 and sec[:2] == bytes([0xFB, 0]), "the 6-record section is 80 B (> 64, <= %d): %d"
                      % (SECTION_MAX, end))
                if not walk_in(r, "walking in", target=v):
                    return finish(r, "cast")
                g.advance(20)
                npcs = cast_npcs(f)
                check(npcs == {0: KOROMON, 1: KOROMON, 4: KOROMON, 5: KOROMON}, "records 0, 1, 4, 5 stand (the flag "
                      "conditions of the last IF are read past byte 64), 2 and 3 do not (%s)" % npcs)
                return finish(r, "cast")
            tester = next((sec[i + 1] for i in range(12, 60) if sec[i] == 0x47 and sec[i + 2] == 2), None)
            print("MEASURE row %d section: %s" % (v, sec.hex(" ")), flush=True)
            check(tester is not None and tester >= 180 and bytes([0x47, tester, 2, 1]) in sec,
                  "the bind bound the tester (slot %s) and its section places it on record 2 with autotalk 1" % tester)
            g.d.cmd("wtrace_disarm_all")
            g.d.cmd("wtrace_reset")
            rec2, ent4 = MAP_DIGIMON_TABLE + 2 * 0xC4, ENTITY_TABLE + 4 * 4
            g.d.cmd("wtrace_arm", lo="0x%08X" % rec2, hi="0x%08X" % (rec2 + 2))
            g.d.cmd("wtrace_arm", lo="0x%08X" % ent4, hi="0x%08X" % (ent4 + 4))
            if not walk_in(r, "walking in", target=v):
                return finish(r, "cast")
            g.advance(20)
            es = g.d.cmd("wtrace_dump", count=4096)["entries"]
            for e in es:
                print("TRACE seq %s frame %s addr %s old %s new %s ra %s" % (e["seq"], e["frame"], e["addr"], e["old"],
                      e["new"], e["ra"]), flush=True)
            typed = [int(e["seq"]) for e in es if int(e["addr"], 16) | 0x80000000 == rec2
                     and int(e["new"], 16) & 0xFFFF == tester]
            placed = [int(e["seq"]) for e in es if int(e["addr"], 16) | 0x80000000 == ent4 and int(e["new"], 16)]
            check(typed and placed and typed[0] < placed[0], "the served MAP gave record 2 the tester's slot (seq %s) "
                  "before SET_DIGIMON placed it (seq %s)" % (typed[:1], placed[:1]))
            npcs = cast_npcs(f)
            check(npcs == {0: KOROMON, 1: tester, 2: tester, 3: tester}, "on arrival records 0-3 stand as Koromon "
                  "and the tester's slot, record 4 does not (%s)" % npcs)
            held = {val: (ix, refs) for val, ix, refs, _ in slot_table(g)}
            check(held.get(tester, (0, 0))[0] and held[tester][1] >= 1, "the slot table holds the tester: slot %d "
                  "entry %s refs %s" % (tester, *held.get(tester, (0, 0))))
            rows = map_rows(r)
            v2 = row_of(rows, CAST2_KEY)
            check(v2 in POOL and rows[v2][1] >= 1, "the script with a `fight` still binds the screen its `warp` names "
                  "at its serve, and holds it (%s on row %s, %s)" % (CAST2_KEY, v2, rows.get(v2)))
            vec = f.calibrate()
            f.open_talk(vec, GUARD_A, (GUARD_A[0], GUARD_A[2] - 700))
            end = time.time() + 30
            while time.time() < end and f.gstate() not in BATTLE:
                g.route("4:cross,20:none")
            if not check(f.gstate() in BATTLE, "talk 5's `fight guard_a` started a battle"):
                return finish(r, "cast")
            check(f.pstat(0xFA) == 1, "pstat 0xFA is 1 in the battle (predefined)")
            f.wait_for(lambda: f.gstate() == 1, 60)
            f.flee(HOST, (BACK[0], BACK[1]))
            g.advance(30)
            check(f.pstat(0xFA) == 0 and counter(r, "content.map.stale_fa_cleared") >= 1,
                  "back on MAYO03 the stale 0xFA is cleared (%d, content.map.stale_fa_cleared %d)"
                  % (f.pstat(0xFA), counter(r, "content.map.stale_fa_cleared")))
            check(flag(r, "cast_open") == 1, "talk 5 set the flag cast_open")
            held = {val: (ix, refs) for val, ix, refs, _ in slot_table(g)}
            check(map_rows(r).get(v, ("",))[0] == CAST_KEY and held.get(tester, (0, 0))[0] and held[tester][1] >= 1,
                  "on MAYO03 the row is still bound and the tester's slot still held (entry %s refs %s)"
                  % held.get(tester, (0, 0)))
            if not walk_in(r, "walking in again", target=v):
                return finish(r, "cast")
            g.advance(20)
            npcs = cast_npcs(f)
            check(npcs == {0: KOROMON, 1: tester, 2: tester, 3: tester, 4: KOROMON}, "with the flag set record 4 stands "
                  "too (%s)" % npcs)
            skip = re.compile(r"WARN: script \d+: %s's script\.txt:\d+: fight tester: none of them stands now" % CAST_KEY)
            check(not skip.search(open(r.log, encoding="utf-8", errors="replace").read()),
                  "while the tester stands, talk 8's `fight tester` is served whole (no skip line)")
            g.warp(HOST, SLOT)
            got = r.cmd("map unbind-character %s tester" % CAST_KEY)
            check(got.startswith("queued"), "the unbind verb is queued (%s)" % got.strip())
            line = slot_log_line(r, r"^map unbind-character .*$")
            check(line is not None and "refilled" in line, "the bound row's section was written again: %s" % line)
            if not walk_in(r, "walking in a third time", target=v):
                return finish(r, "cast")
            g.advance(20)
            npcs = cast_npcs(f)
            check(npcs == {0: KOROMON, 1: tester, 3: tester, 4: KOROMON}, "the character tester is not placed, the rest "
                  "are (%s)" % npcs)
            log = open(r.log, encoding="utf-8", errors="replace").read()
            want = "ERROR: map %s: character tester (%s) not placed: no slot" % (CAST_KEY, TESTER)
            check(want in log and counter(r, "content.map.character_unbound") >= 1,
                  "the log has %r and content.map.character_unbound is %d" % (want, counter(r,
                  "content.map.character_unbound")))
            m = skip.search(log)
            check(m is not None and counter(r, "content.map.script_skipped") >= 1, "with the tester not standing, talk "
                  "8's `fight tester` compiles to nothing: %s (content.map.script_skipped %d)"
                  % (m.group(0) if m else None, counter(r, "content.map.script_skipped")))
            # a flee from a pack screen onto a pack screen: cast2, then cast from it, fight, flee back to cast2
            v2 = row_of(map_rows(r), CAST2_KEY)
            g.warp(v2, 0)
            g.warp(v, 0)
            here = (f.screen(), g.d.read(PREVIOUS_SCREEN, 1)[0])
            if not check(here == (v, v2), "on the cast screen from cast2 (row %d, the screen before %d)" % here):
                return finish(r, "cast")
            n0 = counter(r, "content.map.stale_fa_cleared")
            f.open_talk(vec, GUARD_A, (GUARD_A[0], GUARD_A[2] - 700))
            end = time.time() + 30
            while time.time() < end and f.gstate() not in BATTLE:
                g.route("4:cross,20:none")
            if not check(f.gstate() in BATTLE and f.pstat(0xFA) == 1, "the second `fight guard_a` is predefined"):
                return finish(r, "cast")
            f.wait_for(lambda: f.gstate() == 1, 60)
            if flee_to(r, v2):
                g.advance(30)
                check(f.pstat(0xFA) == 0 and counter(r, "content.map.stale_fa_cleared") > n0,
                      "fled onto the pack screen cast2, the stale 0xFA is cleared there too (%d, stale_fa_cleared %d "
                      "-> %d)" % (f.pstat(0xFA), n0, counter(r, "content.map.stale_fa_cleared")))
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "cast")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


SERVICE_KEY, DIALOG_OWNER = "dw.test:map/service", 0x80134FE6     # CURRENT_DIALOGUE_OWNER (verify_house.py)
TALKED_TO_ENTITY = 0x80134C9C           # u8: the talked-to entity, NPC slot + 2 (verify_house.py)
SERVICE_TOML = ('\n[[character]]\nname = "seller"\nrecord = 2\ndigimon = "stock:digimon/koromon"\n'
                + "".join('\n[[character]]\nname = "idle_%d"\nrecord = %d\ndigimon = "stock:digimon/tokomon"\n' % (n, n)
                          for n in (0, 1, 3, 4)))
SERVICE_SCRIPT = ("section arrival\nend\n" + "".join("\nsection talk %d\nend\n" % n for n in (5, 6, 8, 9))
                  + "\nsection talk 7\nservice market_evolution\nend\n")


def service_pack(tmp):
    """packs/dw.test without its screens, plus maps/service: dw.test's screen's map.toml (its door on MAYO03 slot 4)
    with the arrival at AFAC2's warp slot 0 spawn, SERVICE_TOML, SERVICE_SCRIPT and AFAC2's built pair."""
    dest = os.path.join(tmp, "dw.test")
    shutil.copytree(TEST_PACK, dest, ignore=maps_only())
    good = open(os.path.join(TEST_PACK, "maps", "screen", "map.toml"), encoding="utf-8").read()
    d = os.path.join(dest, "maps", "service")
    os.makedirs(d)
    with open(os.path.join(d, "map.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(good.replace('name = "Test screen"', 'name = "Service screen"').replace("x = -100\n", "x = 0\n", 1)
                 + SERVICE_TOML)
    with open(os.path.join(d, "script.txt"), "w", newline="\n") as fh:
        fh.write(SERVICE_SCRIPT)
    for built in ("screen.map", "screen.tfs"):
        shutil.copyfile(os.path.join(AFAC, built), os.path.join(d, built))
    return dest


def service(a):
    import verify_market as M
    from field_drive import ACTIVE_INSTRUCTION, MONEY
    spec_path = os.path.join(a.build, "newmap", "market", "spec.json")
    if not os.path.exists(spec_path):
        raise SystemExit("run tools/gen_market.py first: it writes %s (the prices and lists)" % spec_path)
    spec = json.load(open(spec_path))
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": service_pack(tmp)})
    try:
        r = Run(a, "maps_service", STATE)
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "service")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), SERVICE_KEY)
            if not check(v in POOL, "the MAYO03 load bound %s to pool row %s" % (SERVICE_KEY, v)):
                return finish(r, "service")
            if not walk_in(r, "walking in", target=v):
                return finish(r, "service")
            g.advance(20)
            n = f.npc(2)
            if not check(bool(n) and n["script"] == 7 and n["type"] == KOROMON and n["on_map"] == 1,
                         "record 2 stands as the seller: talk 7, Koromon (%s)" % n):
                return finish(r, "service")
            a.roster = False
            seller = dict(at=[n["pos"][0], n["pos"][2]], slot=2, species=KOROMON)
            s = M.Spike(a, g, f, check, r.shot, dict(spec, row=v, name="service", cast=[seller]), lambda when: None,
                        f.calibrate(), None)
            cur = s.cur()
            level = s.level(cur)
            if not check(1 <= level <= 4 and cur != 0x27, "the partner (%d) can buy: level %d" % (cur, level)):
                return finish(r, "service")
            s.stock_up(level)
            s.talk()
            served = f.wait_for(lambda: s.u8(ACTIVE_INSTRUCTION) == 0x1A, 20)
            log = open(r.log, encoding="utf-8", errors="replace").read()
            line = "script 252: service market_evolution served for talk section 7"
            check(served and line in log and counter(r, "content.serve.service") >= 1,
                  "talk 7 jumped to script 252, served by the getScript filter: a box shows, the log has %r, "
                  "content.serve.service %d" % (line, counter(r, "content.serve.service")))
            check(g.d.read(DIALOG_OWNER, 1)[0] == 7, "the first box is spoken by talk 7 (CURRENT_DIALOGUE_OWNER %d), "
                  "screenshot %s" % (g.d.read(DIALOG_OWNER, 1)[0], r.shot("first_box")))
            ok = s.until(s.box(spec["lines"]["deal"]))
            check(ok and s.pstat(93) == 0 and s.pstat(94) == level and s.said(spec["lines"]["head"]),
                  "the responder answered the open (result %d, stage %d, want %d) and the price is named"
                  % (s.pstat(93), s.pstat(94), level))
            check(g.d.read(DIALOG_OWNER, 1)[0] == 7, "the Deal box is talk 7's too (%d)" % g.d.read(DIALOG_OWNER, 1)[0])
            s.choose(0)
            page = s.at_page()
            check(page == s.lst(level + 1)[:spec["page"]], "the first page is what a level %d partner may buy: %s (want %s)"
                  % (level, page, s.lst(level + 1)[:spec["page"]]))
            target = s.pick_at(0, 0)
            s.confirm(target, 0, wait=False)
            s.evolved(target)
            price, items = spec["prices"][str(level)]
            check(f.i32(MONEY) == 0 and s.counts() == {**{t: 1 for t, _ in items}, M.FILLER: 1},
                  "the purchase took exactly the price, %d bits and %s (purse %d, bag %s)" % (price, items, f.i32(MONEY),
                                                                                           s.counts()))
            # 252 was the active script; a talk start asks getScript for the screen's own id again, so talk 7 is back
            s.stock_up(s.level(s.cur()))
            s.talk()
            check(s.until(s.box(spec["lines"]["deal"])) and counter(r, "content.serve.service") == 2 and
                  g.d.read(DIALOG_OWNER, 1)[0] == 7, "a second talk runs the screen's talk 7 again: served as 252 a "
                  "second time (content.serve.service %d), the box talk 7's" % counter(r, "content.serve.service"))
            g.route("4:triangle,20:none")
            check(s.over(), "Triangle at the yes/no box ends the talk")
            # an idle Tokomon (record 0, talk 5: an empty section) runs the screen's own talk, never the service
            idle = f.npc(0)
            check(bool(idle) and idle["script"] == 5 and idle["on_map"] == 1, "record 0 stands idle: talk 5 (%s)" % idle)
            # talk 5 is empty: no box, so CURRENT_DIALOGUE_OWNER stays talk 7's; the talk shows in TALKED_TO_ENTITY
            x, z = idle["pos"][0], idle["pos"][2]
            check(f.go((x, z - 700), lambda: f.near(x, z - 700, r=200), limit=60, vec=s.vec),
                  "below the idle Tokomon %s" % (f.pos(TAMER),))
            g.d.write_bytes(bytes([0]), TALKED_TO_ENTITY)
            north = max(s.vec, key=lambda d: s.vec[d][1])  # walk at it until it stops us, as Field.open_talk does
            f.pad(north)
            last = None
            for _ in range(30):
                time.sleep(0.15)
                if f.pos(TAMER) == last:
                    break
                last = f.pos(TAMER)
            f.pad(0)
            time.sleep(1)
            for _ in range(5):                             # a fresh confirm while no script runs (GAME.md 5.1)
                g.route("4:cross,20:none")
                if g.d.read(TALKED_TO_ENTITY, 1)[0] == 2:
                    break
            g.advance(60)
            who = g.d.read(TALKED_TO_ENTITY, 1)[0]
            check(who == 2 and f.gstate() == 0 and f.i32(IS_SCRIPT_PAUSED) == 1
                  and counter(r, "content.serve.service") == 2,
                  "talk 5 to the idle Tokomon (record 0) ran (TALKED_TO_ENTITY %d, want 2) and ended, play in "
                  "control; content.serve.service stays 2 (%d), screenshot %s"
                  % (who, counter(r, "content.serve.service"), r.shot("idle_talk")))
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "service")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


def stock_fight(a):
    """A stock predefined fight against dw.content's always-on stale-0xFA clear: stock GCAN05 (row 40), talk 5 of its
    Agumon (NPC slot 0) sets pstat 0xFA and starts the battle inside the script. The tamer talks to it; the battle
    starts with 0xFA = 1 and the fighter list set, and content.map.stale_fa_cleared has not risen from the talk to
    the fight's intro (the clear waits for no script running, on the field)."""
    r = Run(a, "maps_stock_fight", STATE)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return finish(r, "stock_fight")
        f.enter()
        g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
        g.warp(GCAN05, 0)
        g.advance(30)
        n = f.npc(0)
        if not check(f.screen() == GCAN05 and bool(n) and n["script"] == 5 and n["on_map"] == 1,
                     "on stock GCAN05, NPC 0 stands with talk 5 (%s)" % (n,)):
            return finish(r, "stock_fight")
        n0 = counter(r, "content.map.stale_fa_cleared")
        check(f.pstat(0xFA) == 0, "pstat 0xFA is 0 before the talk")
        vec = f.calibrate()
        x, z = n["pos"][0], n["pos"][2]
        f.open_talk(vec, n["pos"], (x, z - 700))
        seen = []
        end = time.time() + 60
        while time.time() < end and f.gstate() not in BATTLE:
            seen.append(counter(r, "content.map.stale_fa_cleared"))
            g.route("4:cross,20:none")
        if not check(f.gstate() in BATTLE, "the talk starts a battle"):
            return finish(r, "stock_fight")
        fa, fighters = f.pstat(0xFA), [f.pstat(k) for k in (0xFB, 0xFC, 0xFD)]
        check(fa == 1 and fighters[0] != 0xFF, "pstat 0xFA is 1 and fighters %s are named (predefined)" % fighters)
        check(f.wait_for(lambda: f.gstate() == 1, 90), "the fight is on")
        en = f.enemies()
        npcs = [f.npc(s) for s in en]
        check(bool(en) and all(npcs) and any(m["type"] == n["type"] for m in npcs),
              "the predefined fighters appear: NPC slots %s, types %s" % (en, [m and m["type"] for m in npcs]))
        stale = counter(r, "content.map.stale_fa_cleared")
        check(stale == n0 and all(c == n0 for c in seen),
              "content.map.stale_fa_cleared did not rise from the talk to the fight (%d before, %d in the fight, "
              "%d samples)" % (n0, stale, len(seen)))
        check(f.pstat(0xFA) == 1, "pstat 0xFA is still 1 in the fight")
        return finish(r, "stock_fight")
    except Exception as e:
        check(False, "exception: %r" % (e,))
        return finish(r, "stock_fight")


CHEST_KEY = "dw.test:map/chests"
CHEST_ARRAY = 0x80150F00                                 # 8 x 56 B (docs/GAME.md 4.6)
TAMER_STATE, TAMER_SUB_STATE = 0x80134C91, 0x80134C92    # 14: taking a chest
TAKE_CHEST_STATE, TAKE_CHEST_ITEM = 0x80134C94, 0x80134C96   # 0 the item named, 1 the bag full, 2 empty
CHEST_X = {"meat": -450, "gem": 650}                     # dw.test/maps/chests; both open 4 cells toward -z, at z -3250
IDLE_TOML = "".join('\n[[character]]\nname = "idle_%d"\nrecord = %d\ndigimon = "stock:digimon/tokomon"\n' % (n, n)
                    for n in range(5))


def chest_pack(tmp):
    """packs/dw.test without its other screens, maps/chests given maps/screen's door, stock Tokomon on AFAC2's five
    records (their talks 5-9 end) and AFAC2's built pair."""
    dest = os.path.join(tmp, "dw.test")
    shutil.copytree(TEST_PACK, dest, ignore=maps_only("chests"))
    good = open(os.path.join(TEST_PACK, "maps", "screen", "map.toml"), encoding="utf-8").read()
    d = os.path.join(dest, "maps", "chests")
    with open(os.path.join(d, "map.toml"), "a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n" + good[good.index("# A door added"):good.index("# A card")] + IDLE_TOML)
    with open(os.path.join(d, "script.txt"), "a", newline="\n") as fh:
        fh.write("".join("\nsection talk %d\nend\n" % n for n in range(5, 10)))
    for built in ("screen.map", "screen.tfs"):
        shutil.copyfile(os.path.join(AFAC, built), os.path.join(d, built))
    return dest


def chest_list(g, xs=CHEST_X):
    """CHEST_ARRAY's placed chests by name (xs's x, CHEST_X by default): {name: {item, trigger, taken, tray_z}}."""
    b, out = g.d.read(CHEST_ARRAY, 8 * 56), {}
    for i in range(8):
        trig, item, taken = struct.unpack_from("<HBB", b, i * 56 + 48)
        x = struct.unpack_from("<i", b, i * 56)[0]
        if item != 0xFF:
            out[next((n for n, cx in xs.items() if abs(cx - x) < 100), x)] = dict(
                item=item, trigger=trig, taken=taken, tray_z=struct.unpack_from("<i", b, i * 56 + 24)[0])
    return out


def take_chest(r, name, at=None):
    """Stand in front of the chest (at its opening cell `at`, x and z; default CHEST_X's x at z -3250) and press Cross
    through its boxes: the take state when its box is up (0 names the item, 2 empty), the item shown, and the state at
    the end (1: the bag was full)."""
    from verify_house import move, wait_idle
    g, f = r.g, r.f
    move(g, TAMER, *(at or (CHEST_X[name], -3250)))
    g.advance(10)
    for _ in range(6):
        g.route("4:cross,20:none")
        if g.d.read(TAMER_STATE, 1)[0] == 14:
            break
    up = f.wait_for(lambda: g.d.read(TAMER_STATE, 1)[0] == 14 and g.d.read(TAMER_SUB_STATE, 1)[0] in (2, 4), 15)
    g.advance(20)
    got = dict(up=bool(up), state=g.d.read(TAKE_CHEST_STATE, 1)[0], item=g.d.read(TAKE_CHEST_ITEM, 1)[0],
               shot=r.shot("take_" + name))
    got["idle"] = wait_idle(r)
    got["end"] = g.d.read(TAKE_CHEST_STATE, 1)[0]
    print("MEASURE take %s: %s" % (name, got), flush=True)
    return got


def item_name(g, v):
    """Item value v's name as ITEM_NAME reads it: the arena's ITEM_PARA row, name first."""
    row = g.d.read(ARENA + L["CONTENT_OFF_ITEM_PARA"] + v * L["CONTENT_STRIDE_ITEM_PARA"], 20)
    return row.split(b"\0")[0].decode("latin-1")


def chest(a):
    """dw.test's chests screen (dw.test/maps/chests: chest meat, stock:item/meat; chest gem, dw.test:item/gem; flags
    chests_meat and chests_gem by default) on AFAC2's art with maps/screen's door, the glade off:
      - walked in, both chests stand closed: meat holds the stock id, gem a pack value 128-254, each trigger its flag's
        band id, and `content flag` prints 0 for both;
      - every item slot held (dw.xpins' 127 items bound, each named by a stock Digimon's drop so the sweep keeps it),
        the gem cannot bind: walked in again, the log has the chest's WARN line and content.map.script_skipped rises,
        and the arrival still places the meat chest alone; the drops put back, a map load frees the pins;
      - a full bag: the gem's box names it (take state 0, the item the gem's value, its ITEM_PARA row "Test Gem"),
        Cross says the bag is full (take state 1), the chest closes, its flag stays 0 and the bag is unchanged; a slot
        freed, it gives one gem and its flag prints 1;
      - the meat chest gives one meat and its flag prints 1;
      - left and walked into again: both chests stand open (isTaken 1, the tray at z -160), and reopening the gem says
        empty (take state 2) and gives nothing;
      - Save Anywhere there, CONTINUE in a new session: back on the screen, both flags print 1 and both chests stand
        open."""
    from verify_content import bind
    from verify_items import gem_pack, item_row
    tmp = tempfile.mkdtemp()
    pins_src = os.path.join(tmp, "pins")
    pins = gem_pack(pins_src, "dw.xpins", 127)
    cleanup = install_packs(a, {"dw.test": chest_pack(tmp), "dw.xpins": pins_src})
    table = open(os.path.join(ROOT, "content", "content_stock_names.inc"), encoding="utf-8").read().split("STOCK_ITEMS[128] = {")[1]
    meat = re.findall(r'^\s*"([^"]*)",?$', table.split("};")[0], re.M).index("Meat")
    drops = ARENA + L["CONTENT_OFF_DIGIMON_DATA"]
    r = None
    try:
        r = Run(a, "maps_chest", STATE)
        g, f, check = r.g, r.f, r.check

        def enter(label):
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), CHEST_KEY)
            ok = v in POOL and walk_in(r, label, target=v)
            g.advance(30)
            return v if ok else None

        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "chest")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            f.set_bag([])
            bad = []
            for t in ("flag:nosuch", "75abc"):                # the replies come back through `content slot log`
                r.cmd("map test-script %s %s" % (CHEST_KEY, t))
                bad.append(slot_log_line(r, r"^map test-script \S+ (?:ok|refused: %s: .*)$" % t) or "")
            check([b.split("refused: ")[-1] for b in bad] == ["flag:nosuch: %s's pack has no such flag" % CHEST_KEY,
                                                             "75abc: not whole hex bytes"],
                  "the test-script verb refuses an unknown flag and a part byte (%s); the chests below show it "
                  "kept nothing" % bad)
            v = enter("walking in")
            if not check(v is not None, "walked into the chests screen (row %s)" % v):
                return finish(r, "chest")
            c = chest_list(g)
            print("MEASURE chests: %s" % c, flush=True)
            gem = c.get("gem", {}).get("item")
            check(set(c) == {"meat", "gem"} and c["meat"]["item"] == meat and 128 <= gem <= 254
                  and all(x["taken"] == 0 for x in c.values()), "both chests stand closed: meat holds %d, gem the pack "
                  "value %s" % (meat, gem))
            ids = sorted(x["trigger"] for x in c.values())
            check(len(set(ids)) == 2 and ids[0] >= 0x8000, "each chest's trigger is a band id (%s)" % ids)
            check((flag(r, "chests_meat"), flag(r, "chests_gem")) == (0, 0), "both flags print 0")

            # every item slot held: the gem cannot bind (Review Focus 2)
            g.warp(HOST)                                      # off the screen: this load's sweep frees the gem
            got = bind(r, pins)
            held = [x for x in range(128, 255) if item_row(g, x)[0]]
            check(len(held) == 127, "every item slot bound (%d; pins bound %d)" % (len(held), sum(isinstance(x, int)
                                                                                                for x in got.values())))
            saved = [g.d.read(drops + (x - 128) * L["CONTENT_STRIDE_DIGIMON_DATA"] + 0x21, 1) for x in held]
            for x in held:                                    # a stock Digimon's drop names each: the sweep keeps it
                g.d.write_bytes(bytes([x]), drops + (x - 128) * L["CONTENT_STRIDE_DIGIMON_DATA"] + 0x21)
            try:
                n0, at = counter(r, "content.map.script_skipped"), len(open(r.log, encoding="utf-8", errors="replace").read())
                enter("walking in, every slot held")
                line = "'s map.toml: chest gem: dw.test:item/gem has no value now, so this chest is not placed"
                warn = [ln for ln in open(r.log, encoding="utf-8", errors="replace").read()[at:].splitlines() if line in ln]
                c = chest_list(g)
                check(bool(warn) and re.search(r"WARN: script \d+: " + re.escape(CHEST_KEY + line), warn[0])
                      and counter(r, "content.map.script_skipped") > n0, "the gem cannot bind: the WARN line (%s) and "
                      "content.map.script_skipped %d -> %d" % (warn[:1], n0, counter(r, "content.map.script_skipped")))
                check(set(c) == {"meat"} and c["meat"]["taken"] == 0, "the rest of the arrival plays: the meat chest stands "
                      "alone (%s), screenshot %s" % (c, r.shot("unbound")))
            finally:                                          # the stock drops back, whatever happened
                for x, b in zip(held, saved):
                    g.d.write_bytes(b, drops + (x - 128) * L["CONTENT_STRIDE_DIGIMON_DATA"] + 0x21)
            g.warp(HOST)                                      # the drops put back: this load frees the pins
            check(sum(1 for x in range(128, 255) if item_row(g, x)[0]) == 0, "a map load frees the pins")
            v = enter("walking in again")
            c = chest_list(g)
            gem = c.get("gem", {}).get("item")
            check(set(c) == {"meat", "gem"} and gem is not None and gem >= 128, "both chests stand again (%s)" % c)

            # a full bag (Review Focus 1), then a slot freed
            size = f.bag()[90]
            full = [(i, 1) for i in range(1, 64) if i != meat][:size]
            f.set_bag(full)
            before = bytes(f.bag())
            t = take_chest(r, "gem")
            check(t["up"] and t["state"] == 0 and t["item"] == gem and item_name(g, gem) == "Test Gem",
                  "the gem's box names it: take state %d, item %d, ITEM_NAME %r, screenshot %s"
                  % (t["state"], t["item"], item_name(g, gem), t["shot"]))
            c = chest_list(g)
            check(t["end"] == 1 and c["gem"]["taken"] == 0 and flag(r, "chests_gem") == 0 and bytes(f.bag()) == before,
                  "a full bag: the bag is full (take state %d), the chest closed (isTaken %d), the flag %s, the bag "
                  "unchanged" % (t["end"], c["gem"]["taken"], flag(r, "chests_gem")))
            f.set_bag(full[:-1])
            t = take_chest(r, "gem")
            b = f.bag()
            kinds = list(b[:size])
            check(t["state"] == 0 and kinds.count(gem) == 1 and b[30 + kinds.index(gem)] == 1
                  and flag(r, "chests_gem") == 1, "a slot freed: one gem in the bag and the flag prints 1 (%s)"
                  % flag(r, "chests_gem"))
            f.set_bag([])
            t = take_chest(r, "meat")
            b = f.bag()
            check(t["state"] == 0 and t["item"] == meat and b[0] == meat and b[30] == 1 and flag(r, "chests_meat") == 1,
                  "the meat chest gave one meat (bag %s x%d) and its flag prints 1" % (b[0], b[30]))

            # left and walked into again
            before = bytes(f.bag())
            v = enter("walking in after the takes")
            c = chest_list(g)
            check(set(c) == {"meat", "gem"} and all(x["taken"] == 1 and x["tray_z"] == -160 and x["item"] == 0
                                                    for x in c.values()),
                  "both chests stand open, placed with item 0 (Review Focus 2) (%s)" % c)
            t = take_chest(r, "gem")
            check(t["state"] == 2 and bytes(f.bag()) == before, "reopening the gem says empty (take state %d) and "
                  "gives nothing" % t["state"])

            s0, _ = save_anywhere(r)
            check(s0[0x49A] == HOST and f.screen() == v, "saved on the screen, the card naming MAYO03")
        except Exception as e:
            check(False, "session 1: exception: %r" % (e,))
            return finish(r, "chest")

        r = next_session(r, a, "maps_chest_continue")
        g, f, check = r.g, r.f, r.check
        try:
            check(r.wait_filled(), "session 2: dw.content filled the arena")
            f.enter()
            g.advance(30)
            v = row_of(map_rows(r), CHEST_KEY)
            c = chest_list(g)
            check(v in POOL and f.screen() == v, "CONTINUE put the tamer back on the chests screen (row %s)" % v)
            check((flag(r, "chests_meat"), flag(r, "chests_gem")) == (1, 1) and set(c) == {"meat", "gem"}
                  and all(x["taken"] == 1 for x in c.values()), "the flags held: both print 1 and both chests stand "
                  "open (%s)" % c)
        except Exception as e:
            check(False, "session 2: exception: %r" % (e,))
        return finish(r, "chest")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


PICKUP_CELL = {"found": (38, 70), "berry": (62, 70)}     # dw.test/maps/chests; a pickup is offered within 1 cell
DROPPED_ITEMS = 0x8013D4E0                               # DroppedItem[11], 16 B: i32 type +8, i16 cells +12, +14


def field_items(g):
    """DROPPED_ITEMS in use by pickup name (PICKUP_CELL's cells, else the cells): {name: item}."""
    b, out = g.d.read(DROPPED_ITEMS, 11 * 16), {}
    for i in range(11):
        t, cx, cy = struct.unpack_from("<ihh", b, i * 16 + 8)
        if t & 0xFF != 0xFF:
            out[next((n for n, c in PICKUP_CELL.items() if c == (cx, cy)), (cx, cy))] = t & 0xFF
    return out


def take_pickup(r, name, cell=None, home=(0, -3500)):
    """Stand on the pickup's cell (`cell`, default PICKUP_CELL's) and press Cross through its boxes, starting from the
    arrival `home` (the offer latches until the tamer leaves its reach): whether its box came up, the item it named, and
    the take state at the end (1: the bag was full)."""
    from verify_house import move, wait_idle
    g, f = r.g, r.f
    move(g, TAMER, *home)
    g.advance(10)
    cx, cy = cell or PICKUP_CELL[name]
    move(g, TAMER, (cx - 50) * 100 + 50, (50 - cy) * 100 - 50)
    up = f.wait_for(lambda: g.d.read(TAMER_STATE, 1)[0] == 7 and g.d.read(TAMER_SUB_STATE, 1)[0] == 2, 15)
    g.advance(15)
    got = dict(up=bool(up), item=g.d.read(TAKE_CHEST_ITEM, 1)[0], shot=r.shot("pickup_" + name))
    got["idle"] = wait_idle(r)
    got["end"] = g.d.read(TAKE_CHEST_STATE, 1)[0]
    move(g, TAMER, *home)
    g.advance(10)
    print("MEASURE take %s: %s" % (name, got), flush=True)
    return got


def pickup(a):
    """dw.test's chests screen's pickups (dw.test/maps/chests: found, dw.test:item/gem, once by flag chests_found; berry,
    stock:item/sm_recovery (id 0), once = false), the glade off:
      - walked in, both lie on their cells: found a pack value 128-254, berry 0; the flag prints 0;
      - a full bag (no gem, no item 0): found's box names the gem, the bag is full (take state 1), it stays on the field,
        its flag stays 0 and the bag is unchanged; a slot freed, it gives one gem, leaves the field and its flag prints
        1, and dw.content:pickup_item is registered, guarded and called;
      - the berry gives one sm_recovery;
      - left and walked into again: found is gone (its flag still 1), the berry lies there again."""
    from verify_items import wrap_ran
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": chest_pack(tmp)})
    r = None
    try:
        r = Run(a, "maps_pickup", STATE)
        g, f, check = r.g, r.f, r.check

        def enter(label):
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), CHEST_KEY)
            ok = v in POOL and walk_in(r, label, target=v)
            g.advance(30)
            return v if ok else None

        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "pickup")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            f.set_bag([])
            v = enter("walking in")
            if not check(v is not None, "walked into the chests screen (row %s)" % v):
                return finish(r, "pickup")
            items = field_items(g)
            print("MEASURE field: %s" % items, flush=True)
            gem = items.get("found")
            check(set(items) == {"found", "berry"} and gem is not None and 128 <= gem <= 254 and items["berry"] == 0
                  and flag(r, "chests_found") == 0, "both pickups lie on their cells: found the pack value %s, berry %s; "
                  "the flag prints %s" % (gem, items.get("berry"), flag(r, "chests_found")))

            size = f.bag()[90]
            full = [(i, 1) for i in range(1, 64)][:size]
            f.set_bag(full)
            before = bytes(f.bag())
            t = take_pickup(r, "found")
            check(t["up"] and t["item"] == gem and t["end"] == 1 and field_items(g).get("found") == gem
                  and flag(r, "chests_found") == 0 and bytes(f.bag()) == before,
                  "a full bag: the box named %s, the bag is full (take state %d), it stays on the field (%s), the flag %s, "
                  "the bag unchanged, screenshot %s" % (t["item"], t["end"], field_items(g), flag(r, "chests_found"),
                                                        t["shot"]))
            f.set_bag(full[:-1])
            t = take_pickup(r, "found")
            b = f.bag()
            kinds = list(b[:size])
            check(t["up"] and t["end"] == 0 and kinds.count(gem) == 1 and b[30 + kinds.index(gem)] == 1
                  and "found" not in field_items(g) and flag(r, "chests_found") == 1,
                  "a slot freed: one gem in the bag, off the field (%s), and the flag prints %s"
                  % (field_items(g), flag(r, "chests_found")))
            wrap_ran(r, "dw.content:pickup_item", 0x800C5490)
            f.set_bag([])
            t = take_pickup(r, "berry")
            b = f.bag()
            check(t["up"] and t["end"] == 0 and (b[0], b[30]) == (0, 1) and "berry" not in field_items(g),
                  "the berry gave one sm_recovery (bag %s x%d), off the field (%s)" % (b[0], b[30], field_items(g)))

            v = enter("walking in again")
            items = field_items(g)
            check(v is not None and items == {"berry": 0} and flag(r, "chests_found") == 1,
                  "re-entered: found is gone (its flag %s), the berry lies there again (%s), screenshot %s"
                  % (flag(r, "chests_found"), items, r.shot("reentered")))
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "pickup")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


OPS_KEY = "dw.test:map/ops"
OPS_LINES = {"buy": "Here is your meat.", "poor": "Not enough bits.", "sell": "Thanks for the meat.",
             "none": "You have no meat.", "toll": "A toll of 50 bits. Bye!"}   # dw.test/maps/ops/script.txt


def ops_pack(tmp, folder="ops"):
    """packs/dw.test with maps/<folder> (ops or shop) alone, given maps/screen's door, the keeper (record 2, talk 7, stock
    Koromon), idle Tokomon on the other records (their talks end) and AFAC2's built pair."""
    dest = os.path.join(tmp, "dw.test")
    shutil.copytree(TEST_PACK, dest, ignore=maps_only(folder))
    good = open(os.path.join(TEST_PACK, "maps", "screen", "map.toml"), encoding="utf-8").read()
    d = os.path.join(dest, "maps", folder)
    with open(os.path.join(d, "map.toml"), "a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n" + good[good.index("# A door added"):good.index("# A card")]
                 + SERVICE_TOML.replace('"seller"', '"keeper"'))
    with open(os.path.join(d, "script.txt"), "a", newline="\n") as fh:
        fh.write("".join("\nsection talk %d\nend\n" % n for n in (5, 6, 8, 9)))
    for built in ("screen.map", "screen.tfs"):
        shutil.copyfile(os.path.join(AFAC, built), os.path.join(d, built))
    return dest


def ops(a):
    """dw.test's ops screen (dw.test/maps/ops: the keeper's talk 7 is `choice "Buy meat for 500" "Sell meat for 300"
    "Leave"`; buy is `if money < 500` else take 500 bits and give a meat, sell `if item meat == 0` else take the meat and
    give 300 bits, leave takes a 50-bit toll), the glade off. Each talk: the selection is up with the tamer speaking
    (owner 0xFD), the row is picked, and the boxes go by to the script's end:
      - Buy with 1000 bits: 500 bits and one meat; with 400 bits: "Not enough bits.", nothing changes;
      - Sell with one meat: no meat and 700 bits; with none: "You have no meat.", nothing changes;
      - Leave with 30 bits: the toll leaves 0 (take money past the purse);
      - Triangle at the selection (trigger 49 clear) runs the last case: 1000 bits become 950."""
    from field_drive import MONEY, ACTIVE_INSTRUCTION
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": ops_pack(tmp)})
    table = open(os.path.join(ROOT, "content", "content_stock_names.inc"), encoding="utf-8").read().split("STOCK_ITEMS[128] = {")[1]
    meat = re.findall(r'^\s*"([^"]*)",?$', table.split("};")[0], re.M).index("Meat")
    r = None
    try:
        r = Run(a, "maps_ops", STATE)
        g, f, check = r.g, r.f, r.check
        purse = lambda: f.i32(MONEY)
        meats = lambda: sum(f.bag()[30 + i] for i in range(30) if f.bag()[i] == meat)

        def talk(pick, label):
            """Talk to the keeper, pick row `pick` (or press Triangle: None) and go through the boxes to the end: the
            OPS_LINES keys shown."""
            g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
            f.open_talk(vec, (x, 0, z), (x, z - 700))
            up = f.wait_for(lambda: g.d.read(ACTIVE_INSTRUCTION, 1)[0] == 0x10, 20)
            g.advance(20)
            check(up and g.d.read(DIALOG_OWNER, 1)[0] == 0xFD and g.d.read(*TEXT_LINES).find(E.dialog_text(["Leave"])) >= 0,
                  "%s: the selection is up, the tamer speaking (owner %d), screenshot %s"
                  % (label, g.d.read(DIALOG_OWNER, 1)[0], r.shot("ops_" + label)))
            if pick is None:
                check(not f.trigger(49), "%s: trigger 49 is clear, so Triangle may cancel" % label)
                g.route("4:triangle,20:none")
            else:
                g.route(",".join(["4:down,16:none"] * pick + ["4:cross,20:none"]))
            seen, end = [], time.time() + 40
            while time.time() < end and f.i32(IS_SCRIPT_PAUSED) != 1:
                text = g.d.read(*TEXT_LINES)
                seen += [k for k, t in OPS_LINES.items() if k not in seen and text.find(E.dialog_text([t])) >= 0]
                if g.d.read(ACTIVE_INSTRUCTION, 1)[0] == 0x1A:
                    g.route("4:cross,20:none")
                time.sleep(0.2)
            g.advance(60)
            print("MEASURE %s: lines %s, purse %d, meat %d" % (label, seen, purse(), meats()), flush=True)
            return seen

        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "ops")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), OPS_KEY)
            if not check(v in POOL and walk_in(r, "walking in", target=v), "walked into the ops screen (row %s)" % v):
                return finish(r, "ops")
            g.advance(20)
            n = f.npc(2)
            if not check(bool(n) and n["script"] == 7 and n["type"] == KOROMON,
                         "record 2 stands as the keeper: talk 7, Koromon (%s)" % n):
                return finish(r, "ops")
            x, z = n["pos"][0], n["pos"][2]
            vec = f.calibrate()
            set_purse = lambda bits: g.d.write_bytes(struct.pack("<i", bits), MONEY)

            set_purse(1000)
            f.set_bag([])
            seen = talk(0, "buy")
            check(seen == ["buy"] and purse() == 500 and meats() == 1, "Buy with 1000 bits: %s, purse %d (want 500), "
                  "meat %d (want 1)" % (seen, purse(), meats()))
            set_purse(400)
            seen = talk(0, "buy_poor")
            check(seen == ["poor"] and purse() == 400 and meats() == 1, "Buy with 400 bits (`if money < 500`): %s, purse "
                  "%d, meat %d, unchanged" % (seen, purse(), meats()))
            f.set_bag([(meat, 1)])
            seen = talk(1, "sell")
            check(seen == ["sell"] and purse() == 700 and meats() == 0, "Sell one meat: %s, purse %d (want 700), meat %d "
                  "(want 0)" % (seen, purse(), meats()))
            seen = talk(1, "sell_none")
            check(seen == ["none"] and purse() == 700 and meats() == 0, "Sell with no meat (`if item meat == 0`): %s, "
                  "purse %d, meat %d, unchanged" % (seen, purse(), meats()))
            set_purse(30)
            seen = talk(2, "leave")
            check(seen == ["toll"] and purse() == 0, "Leave with 30 bits: %s, the 50-bit toll leaves %d (want 0)"
                  % (seen, purse()))
            set_purse(1000)
            seen = talk(None, "triangle")
            check(seen == ["toll"] and purse() == 950 and meats() == 0, "Triangle runs the last case: %s, purse %d "
                  "(want 950), meat %d" % (seen, purse(), meats()))
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "ops")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


FROST = "dw.test:move/frost_spit"
TEACH_SCRIPT = ('section arrival\nend\n' + "".join("\nsection talk %d\nend\n" % n for n in (5, 6, 8, 9))
                + '\nsection talk 7\nsay "Hello."\nif not knows %s\nsay "Taught."\nteach %s\nendif\nend\n' % (FROST, FROST))


def teach_script(a):
    """dw.test's ops screen's folder with the keeper's talk 7 = TEACH_SCRIPT (`say "Hello."` first, so every talk shows a
    box and the second one has something to confirm; then `if not knows K`, `say "Taught."`, `teach K`, `endif`), K
    dw.test's frost_spit, the glade off:
      - Agumon (a learner), K not known: the first talk shows "Hello." and "Taught." and K's learned bit is set;
      - the second talk shows "Hello." only, the bit still set and content.move.script_taught still 1;
      - Gabumon (not a learner) with the bit clear: a talk shows both lines and teaches nothing, a second talk shows
        both again (`if knows` stays false), the bit clear, content.move.script_teach_none 2; no ERROR line."""
    from field_drive import ACTIVE_INSTRUCTION
    from verify_content import AGUMON, GABUMON, setup
    extra = ARENA + L["CONTENT_OFF_LEARNED_EXTRA"]
    learned = lambda g: g.d.read(extra, 1)[0] & 1
    tmp = tempfile.mkdtemp()
    src = ops_pack(tmp)
    with open(os.path.join(src, "maps", "ops", "script.txt"), "w", newline="\n") as fh:
        fh.write(TEACH_SCRIPT)
    cleanup = install_packs(a, {"dw.test": src})
    r = None
    try:
        r = Run(a, "maps_teach_script", STATE)
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "teach_script")
            f.enter()
            setup(g, AGUMON)
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), OPS_KEY)
            if not check(v in POOL and walk_in(r, "walking in", target=v), "walked into the screen (row %s)" % v):
                return finish(r, "teach_script")
            g.advance(20)
            n = f.npc(2)
            if not check(bool(n) and n["script"] == 7, "record 2 stands as the keeper: talk 7 (%s)" % n):
                return finish(r, "teach_script")
            x, z = n["pos"][0], n["pos"][2]
            vec = f.calibrate()
            lines = {"hello": "Hello.", "taught": "Taught."}

            def talk(label):
                """One talk to the keeper, a press on each box until the script is idle: the lines shown, in order."""
                g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
                f.open_talk(vec, (x, 0, z), (x, z - 700))
                seen, end = [], time.time() + 40
                while time.time() < end and f.i32(IS_SCRIPT_PAUSED) != 1:
                    text = g.d.read(*TEXT_LINES)
                    seen += [k for k, t in lines.items() if k not in seen and text.find(E.dialog_text([t])) >= 0]
                    if g.d.read(ACTIVE_INSTRUCTION, 1)[0] == 0x1A:
                        g.route("4:cross,20:none")
                    time.sleep(0.2)
                g.advance(30)
                print("MEASURE %s: lines %s, learned bit %d" % (label, seen, learned(g)), flush=True)
                return seen

            set_bit = lambda on: g.d.write_bytes(bytes([g.d.read(extra, 1)[0] & 0xFE | on]), extra)
            set_bit(0)
            seen = talk("agumon_first")
            check(seen == ["hello", "taught"] and learned(g) == 1 and counter(r, "content.move.script_taught") == 1,
                  "Agumon, first talk: %s, learned bit %d (want 1), script_taught %d (want 1)"
                  % (seen, learned(g), counter(r, "content.move.script_taught")))
            seen = talk("agumon_second")
            check(seen == ["hello"] and learned(g) == 1 and counter(r, "content.move.script_taught") == 1,
                  "Agumon, second talk shows no teaching: %s, learned bit %d, script_taught %d (want 1)"
                  % (seen, learned(g), counter(r, "content.move.script_taught")))
            setup(g, GABUMON)
            set_bit(0)
            for label in ("gabumon_first", "gabumon_second"):
                seen = talk(label)
                check(seen == ["hello", "taught"] and learned(g) == 0,
                      "%s: not a learner, `if knows` stays false: %s, learned bit %d (want 0)" % (label, seen, learned(g)))
            check(counter(r, "content.move.script_teach_none") == 2 and counter(r, "content.move.script_taught") == 1,
                  "script_teach_none %d (want 2), script_taught %d (want 1)"
                  % (counter(r, "content.move.script_teach_none"), counter(r, "content.move.script_taught")))
            log = [l for l in open(r.log, encoding="utf-8", errors="replace").read().splitlines() if "ERROR" in l and "teach" in l.lower()]
            check(not log, "no ERROR line about the teach: %s" % log)
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "teach_script")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)



MUSIC_SCRIPT = 'section arrival\nend\n\nsection talk 5\nsay "Music."\nmusic 12\nend\n'
CURRENT_SEQ_FONT, ACTIVE_BGM_FONT, MAP_CLUTS = 0x80134D96, 0x80135006, 0x80150C70   # dw_decomp config/us/symbols.txt


def music(a):
    """dw.test's screen (the glade's built pair) with MUSIC_SCRIPT, the glade off. The talk's `music 12` loads font 12
    into GENERAL_BUFFER over the resident TFS, and its `64 24` reads the TFS again (docs/GAME.md 11.1):
      - before the talk the font is not 12 (so the talk loads one) and the TFS is resident;
      - after it the playing font is 12, the TFS was served once more and GENERAL_BUFFER holds the served file whole;
      - after a walk the camera crossed a tile boundary and the TFS is still whole;
      - the clock rolled 15:58 -> 16:00: the dusk palette the time-of-day code loads (VRAM row 480, from MAP_CLUTS[1])
        is the served file's palette 1, the TFS is still whole, and the log has no ERROR line."""
    from field_drive import CURRENT_FRAME, ACTIVE_INSTRUCTION
    spec = glade_spec(a)
    boss, meadow = spec["boss"]["at"], [tuple(t) for t in spec["meadow"]]
    tfs = open(os.path.join(GLADE_MAP, "screen.tfs"), "rb").read()
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": pack_copy(tmp, MUSIC_SCRIPT)})
    r = None
    try:
        r = Run(a, "maps_music", STATE)
        g, f, check = r.g, r.f, r.check
        fonts = lambda: (struct.unpack("<h", g.d.read(CURRENT_SEQ_FONT, 2))[0], g.d.read(ACTIVE_BGM_FONT, 1)[0])

        def whole(label):
            got = b"".join(g.d.read(GENERAL_BUFFER + o, min(0x4000, len(tfs) - o)) for o in range(0, len(tfs), 0x4000))
            first = next((i for i in range(len(tfs)) if got[i] != tfs[i]), None)
            return check(first is None, "%s: GENERAL_BUFFER holds the served TFS whole (%d B; first differing byte %s)"
                         % (label, len(tfs), first))

        def clut():
            h = "".join(g.d.cmd("vram_peek", x=x, y=480, w=128, h=1)["hex"] for x in (0, 128))
            return [int(h[i:i + 4], 16) for i in range(0, 1024, 4)]

        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "music")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), SCREEN_KEY)
            if not check(v in POOL and walk_in(r, "walking in", target=v), "walked into the screen (row %s)" % v):
                return finish(r, "music")
            g.advance(60)
            check(fonts()[0] != 12, "before the talk the font is %d, not 12, so the talk loads one" % fonts()[0])
            whole("before the talk")
            vec = f.calibrate()
            f.open_talk(vec, boss, meadow[1])
            served = counter(r, "content.serve.map_tfs")
            f.wait_for(lambda: g.d.read(ACTIVE_INSTRUCTION, 1)[0] == 0x1A, 10)
            g.route("4:cross,20:none")
            f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1 and fonts()[0] == 12, 20)
            g.advance(30)
            check(fonts() == (12, 12), "after the talk the playing font is 12 (CURRENT_SEQ_FONT, ACTIVE_BGM_FONT %s)"
                  % (fonts(),))
            check(counter(r, "content.serve.map_tfs") == served + 1, "the talk's 64 24 served the TFS again (%d -> %d)"
                  % (served, counter(r, "content.serve.map_tfs")))
            whole("after the talk")
            cam0 = struct.unpack("<2h", g.d.read(CAMERA, 4))
            for leg in (meadow[1], meadow[0]):
                f.go(leg, lambda: f.near(*leg), limit=30, vec=vec)
            cam1 = struct.unpack("<2h", g.d.read(CAMERA, 4))
            check(cam0[0] // 128 != cam1[0] // 128 or cam0[1] // 128 != cam1[1] // 128,
                  "the walk scrolled the camera across a tile boundary (%s -> %s), screenshot %s"
                  % (cam0, cam1, r.shot("music_walked")))
            whole("after the walk")
            g.d.write_bytes(struct.pack("<H", 15 * 1200 + 58 * 20 + 5), CURRENT_FRAME)   # 15:58 -> 16:00, the clock's way
            g.d.write_bytes(struct.pack("<hh", 15, 58), HOUR)
            dusk = list(struct.unpack_from("<256H", tfs, 8 + 512))
            check(f.wait_for(lambda: clut() == dusk, 45) and struct.unpack("<I", g.d.read(MAP_CLUTS + 4, 4))[0]
                  == GENERAL_BUFFER + 8 + 512, "past 16:00 the dusk palette (VRAM row 480, from MAP_CLUTS[1]) is the "
                  "served file's palette 1 (hour %s), screenshot %s" % (struct.unpack("<hh", g.d.read(HOUR, 4)),
                                                                       r.shot("music_dusk")))
            whole("at dusk")
            errors = re.findall(r"ERROR.*", open(r.log, encoding="utf-8", errors="replace").read())
            check(not errors, "the log has no ERROR line (%s)" % errors[:3])
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "music")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


SHOP_KEY, SHOP_STATE = "dw.test:map/shop", 7                # the save state slot
SHOP_ITEM_PRICE = 0x80134F7C                              # i32: the amount box's unit price (createItemMenuAmountBox)
STOCK_ITEM_PARA = 0x801269DC                              # the stock table in guest RAM: the registry's source price


def shop(a):
    """dw.test's shop screen (dw.test/maps/shop: `[[shop]] stall` sells med_recovery at its own price, meat at 30 and
    dw.test:item/gem at 250, its own 100; talk 7 is `shop stall` then a box), the keeper on record 2, the glade off:
      - the buy list is exactly med_recovery, meat, the gem's bound value, in order (not the `found` gate's item 0), each
        arena price word the good's price (the list's column and `content shop open`, pstat 46 = 1), and the gem's
        amount box takes 250 (SHOP_ITEM_PRICE): bought, the purse loses the unit price and the bag holds one gem;
      - with 200 bits the gem's row is grey (flag 0) and refused, the others not;
      - closed (the talk's box after it plays), pstat 46 is 0 and every listed price word is its own again;
      - a save state taken with the list open; closed, then the state loaded in the same process: the list is up, the
        words are the set prices, a meat bought costs 30; then Sell in the same shop: the words are their own, and the
        meat sells for half its own price (not half the shop's 30); Buy again: the set prices; closed, their own;
      - a new process loads the state: pstat 46 = 1, the words the set prices, the amount box takes 250; closed, every
        word is its own again."""
    from field_drive import MONEY
    import verify_items as I
    tmp = tempfile.mkdtemp()
    cleanup = install_packs(a, {"dw.test": ops_pack(tmp, "shop")})
    table = open(os.path.join(ROOT, "content", "content_stock_names.inc"), encoding="utf-8").read().split("STOCK_ITEMS[128] = {")[1]
    names = re.findall(r'^\s*"([^"]*)",?$', table.split("};")[0], re.M)
    med, meat = names.index("med.recovery"), names.index("Meat")
    r = None
    try:
        r = Run(a, "maps_shop", STATE)
        g, f, check = r.g, r.f, r.check
        purse = lambda: f.i32(MONEY)
        word = lambda v: struct.unpack("<i", g.d.read(ARENA + L["CONTENT_OFF_ITEM_PARA"] + 32 * v + 0x14, 4))[0]
        stock_own = lambda v: struct.unpack("<i", g.d.read(STOCK_ITEM_PARA + 32 * v + 0x14, 4))[0]
        set_purse = lambda bits: g.d.write_bytes(struct.pack("<i", bits), MONEY)
        listed = {}                                       # value -> (set price, own price), filled at the first list

        def open_list(label):
            g.d.write_bytes(bytes([0xFF]), I.ITEM_MENU_TYPE)
            f.open_talk(vec, (x, 0, z), (x, z - 700))
            ok = I.routine_until(f, lambda: I.list_open(g, 0), choose=lambda: I.pick(g, 0))
            g.advance(20)
            rows = I.pane(g, I.ITEM_MENU_LEFT) or []
            print("MEASURE %s: rows %s, words %s, pstat 46 %d, shop open: %s" % (
                label, rows, [word(t) for t, _ in rows], f.pstat(46), r.cmd("shop open").strip().replace("\n", " | ")),
                flush=True)
            check(ok and rows, "%s: the buy list is open (%s), screenshot %s"
                  % (label, rows, r.shot("shop_" + label.replace(" ", "_"))))
            return rows

        def words_are(which, label):
            got = {v: word(v) for v in listed}
            want = {v: p[0 if which == "set" else 1] for v, p in listed.items()}
            return check(got == want, "%s: every listed price word is its %s price (%s, want %s)"
                         % (label, "set" if which == "set" else "own", got, want))

        def buy(row, label):
            """Row `row` bought once: SHOP_ITEM_PRICE as the amount box took it, the purse's loss, and the unit price
            with the box up (the Buy pane: the shop's word; the restore puts the own one back once the purchase ends)."""
            m0, took, unit = purse(), None, None
            if I.pane_to(g, I.ITEM_MENU_LEFT, row):
                I.press(g, "cross", 30)
                if check(f.wait_for(lambda: I.box_state(g, 3) == 1, 10), "%s: the amount box is up" % label):
                    took, unit = f.i32(SHOP_ITEM_PRICE), I.unit_price(g, I.pane(g, I.ITEM_MENU_LEFT)[row][0])
                    I.press(g, "cross", 30)
                    f.wait_for(lambda: purse() != m0, 10)
            return took, m0 - purse(), unit

        def close(label):
            I.leave_routine(f)
            g.advance(10)
            check(f.i32(IS_SCRIPT_PAUSED) == 1 and f.pstat(46) == 0 and not f.trigger(0x180),
                  "%s: closed, the talk is over, pstat 46 is 0 and trigger 0x180 clear" % label)

        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "shop")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), SHOP_KEY)
            if not check(v in POOL and walk_in(r, "walking in", target=v), "walked into the shop screen (row %s)" % v):
                return finish(r, "shop")
            g.advance(20)
            n = f.npc(2)
            if not check(bool(n) and n["script"] == 7 and n["type"] == KOROMON,
                         "record 2 stands as the keeper: talk 7, Koromon (%s)" % n):
                return finish(r, "shop")
            x, z = n["pos"][0], n["pos"][2]
            vec = f.calibrate()
            f.set_bag([])
            set_purse(10000)

            rows = open_list("first")
            gem = rows[2][0] if len(rows) == 3 else None
            check([t for t, _ in rows] == [med, meat, gem] and gem is not None and 128 <= gem <= 254
                  and I.item_row(g, gem)[0] == I.GEM_ENTRY and all(fl == 1 for _, fl in rows),
                  "exactly the three goods in order, no item 0: med_recovery %d, meat %d, the gem's value %s, flag 1 "
                  "each (%s)" % (med, meat, gem, rows))
            if gem is None:
                return finish(r, "shop")
            listed.update({med: (stock_own(med), stock_own(med)), meat: (30, stock_own(meat)), gem: (250, 100)})
            check(stock_own(meat) != 30, "meat's own price (%d) is not the set 30, so the swap shows" % stock_own(meat))
            words_are("set", "the list")
            check(f.pstat(46) == 1, "pstat 46 holds the shop's index + 1 (%d)" % f.pstat(46))
            took, paid, unit = buy(2, "the gem")
            b = f.bag()
            check(took == 250 and paid == unit and (b[0], b[30]) == (gem, 1),
                  "the gem bought: the amount box took %s (want 250), the purse lost %d (unit %s), the bag holds %s x%d"
                  % (took, paid, unit, b[0], b[30]))
            close("after the purchase")
            words_are("own", "closed")

            set_purse(200)
            rows = open_list("short")
            check(rows == [(med, 1 if stock_own(med) <= 200 else 0), (meat, 1), (gem, 0)],
                  "with 200 bits each row over 200 is grey (flag 0): med_recovery (%d), the gem (250); meat (30) not "
                  "(%s)" % (stock_own(med), rows))
            I.refused_press(r, I.ITEM_MENU_LEFT, 2, lambda: (bytes(f.bag()), purse()), "the short purse")
            close("short")
            words_are("own", "closed again")

            set_purse(10000)
            open_list("to save")
            words_are("set", "before the save state")
            g.savestate("save", SHOP_STATE)
            close("after the save state")
            words_are("own", "closed after the save state")
            g.savestate("load", SHOP_STATE)
            g.advance(60)
            check(I.list_open(g, 0) and f.pstat(46) == 1, "the state loaded in the same process: the list is up, "
                  "pstat 46 = %d" % f.pstat(46))
            words_are("set", "the state loaded after a close")
            took, paid, unit = buy(1, "a meat after the load")
            check(took == 30 and paid == unit, "a meat bought after the load costs the set price: the "
                  "amount box took %s, the purse lost %d (unit %s)" % (took, paid, unit))
            sold_ok = I.routine_until(f, lambda: I.list_open(g, 1), choose=lambda: I.pick(g, 1))
            g.advance(20)
            right = I.pane(g, I.ITEM_MENU_RIGHT) or []
            row = next((i for i, (t, _) in enumerate(right) if t == meat), None)
            check(sold_ok and row is not None, "Sell after a purchase: the sell list is up, the meat on row %s (%s), "
                  "screenshot %s" % (row, right[:4], r.shot("shop_sell")))
            words_are("own", "the sell pane")
            m0, took = purse(), None
            if row is not None and I.pane_to(g, I.ITEM_MENU_RIGHT, row):
                I.press(g, "cross", 30)
                if check(f.wait_for(lambda: I.box_state(g, 3) == 1, 10), "the meat's sell amount box is up"):
                    took = f.i32(SHOP_ITEM_PRICE)
                    I.press(g, "cross", 30)
                    f.wait_for(lambda: purse() != m0, 10)
            half = stock_own(meat) // 2
            check(took == half and purse() - m0 == half, "a meat sold in the pack shop pays half its own price: the "
                  "amount box took %s, the purse gained %d (want %d, not half the shop's 30)" % (took, purse() - m0, half))
            check(I.routine_until(f, lambda: I.list_open(g, 0), choose=lambda: I.pick(g, 0)), "Buy again after the sale")
            g.advance(20)
            words_are("set", "Buy again after the sale")
            close("the loaded shop")
            words_are("own", "the loaded shop closed")
        except Exception as e:
            check(False, "session 1: exception: %r" % (e,))
            return finish(r, "shop")

        r = next_session(r, a, "maps_shop_new_process")
        g, f, check = r.g, r.f, r.check
        try:
            check(r.wait_filled(), "session 2: dw.content filled the arena")
            g.savestate("load", SHOP_STATE)
            g.advance(90)
            check(f.screen() == v and I.list_open(g, 0) and f.pstat(46) == 1, "a new process loaded the state: on the "
                  "shop screen (row %d), the list up, pstat 46 = %d" % (f.screen(), f.pstat(46)))
            words_are("set", "a new process's loaded state")
            took, _, _ = buy(2, "the gem in the new process")
            check(took == 250, "the gem's amount box takes 250 in the new process (%s)" % took)
            close("the new process's shop")
            words_are("own", "the new process's shop closed")
            errors = re.findall(r"ERROR.*", open(r.log, encoding="utf-8", errors="replace").read())
            check(not errors, "the log has no ERROR line (%s)" % errors[:3])
        except Exception as e:
            check(False, "session 2: exception: %r" % (e,))
        return finish(r, "shop")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


MAPMAKER_KEY = "dw.test:map/made"
MAPMAKER_LAYOUT = os.path.join(HERE, "testdata", "mapmaker", "layout.toml")


def mapmaker_pack(tmp):
    """packs/dw.test with none of its screens, and maps/made built by tools/mapmaker.py from its test layout: the
    skeleton map.toml given maps/screen's door (MAYO03 slot 4, to `start`) and door start's exit stub pointed at
    MAYO03's exit 4; its script.txt is the tool's stub (the spot's talk section), as written."""
    import mapmaker
    dest = os.path.join(tmp, "dw.test")
    shutil.copytree(TEST_PACK, dest, ignore=maps_only())
    d = os.path.join(dest, "maps", "made")
    assert mapmaker.main(["build", MAPMAKER_LAYOUT, d]) == 0, "mapmaker refused its test layout"
    good = open(os.path.join(TEST_PACK, "maps", "screen", "map.toml"), encoding="utf-8").read()
    toml = open(os.path.join(d, "map.toml"), encoding="utf-8").read()
    stub = '[[exit]]\nslot = 0\nto = "stock:map/MAYO03"\narrival = "0"\n'
    assert stub in toml, "the skeleton's exit stub for slot 0"
    toml = toml.replace(stub, stub.replace('"0"', '"4"')) + "\n" + good[good.index("# A door added"):good.index("# A card")]
    with open(os.path.join(d, "map.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(toml)
    script = open(os.path.join(d, "script.txt"), encoding="utf-8").read()    # the tool's stub, served as written
    assert "section talk 5\nend\n" in script, "the stub script.txt has the spot's talk section"
    return dest


def mapmaker_mode(a):
    import mapmaker
    lay = mapmaker.load(MAPMAKER_LAYOUT)
    _, _, sx, sz, _, strip = lay["spawns"][0]
    strip_z = E.cell_centre(0, min(r for r, _ in strip))[1] + 50       # the strip's north edge
    tmp = tempfile.mkdtemp()
    dest = mapmaker_pack(tmp)
    built = {n: open(os.path.join(dest, "maps", "made", n), "rb").read() for n in ("screen.map", "screen.tfs")}
    cleanup = install_packs(a, {"dw.test": dest})
    r = None
    try:
        r = Run(a, "maps_mapmaker", STATE)
        g, f, check = r.g, r.f, r.check
        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "mapmaker")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            g.warp(HOST, SLOT)
            v = row_of(map_rows(r), MAPMAKER_KEY)
            if not check(v in POOL and walk_in(r, "walking in", target=v), "walked into the built screen (row %s)" % v):
                return finish(r, "mapmaker")
            g.advance(20)
            p = f.pos(TAMER)
            check(p is not None and (p[0], p[2]) == (sx, sz), "arrived at the layout's slot 0 spawn (%d, %d): %s"
                  % (sx, sz, p))
            sx0, sz0, _, talk, species = lay["spots"][0]
            n = f.npc(0)
            check(n is not None and n["type"] == species and n["script"] == talk and n["pos"] is not None
                  and abs(n["pos"][0] - sx0) <= 50 and abs(n["pos"][2] - sz0) <= 50,
                  "the layout's spot stands as record 0: species %d, talk %d at (%d, %d): %s" % (species, talk, sx0, sz0, n))
            check(g.d.read(MAP_COLLISION, 10000) == built["screen.map"][-10000:],
                  "the collision grid is the built screen.map's, screenshot %s" % r.shot("mapmaker_arrival"))
            tfs = built["screen.tfs"]
            ram = b"".join(g.d.read(GENERAL_BUFFER + o, min(0x4000, len(tfs) - o)) for o in range(0, len(tfs), 0x4000))
            check(ram == tfs, "the built screen.tfs is resident in GENERAL_BUFFER (%d B, 3 palettes)" % len(tfs))
            vec = f.calibrate()
            check(walk_south(r, v, vec, (sx, 0, sz), strip_z) and f.screen() == HOST,
                  "walking onto door start's strip leads back to MAYO03 (row %d)" % f.screen())
            at_back(r, "walked out")
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "mapmaker")
    finally:
        cleanup()
        shutil.rmtree(tmp, ignore_errors=True)


EXAMPLE = os.path.join(ROOT, "examples", "maps", "example.workshop")
EXAMPLE_LAYOUT = os.path.join(ROOT, "examples", "maps", "layout.toml")
EXAMPLE_KEY, EXAMPLE_PACK = "example.workshop:map/workshop", "example.workshop"
EXAMPLE_LINES = {"shop": "Come again.", "gift": "take 100 bits.", "rich": "You have bits enough.",
                 "given": "I gave you bits once.", "tune": "tune."}    # examples/maps/.../script.txt, cut where E.dialog_text has no glyph (, and ')


def example(a):
    """examples/maps/example.workshop installed as committed (its built pair included), with the port's maps on (the
    glade, the factory and the market, so MAYO03 holds the glade's door on slot 4 beside the example's on slot 5).
    Places come from its map.toml:
      - on MAYO03 both doors are in place (MAP_WARPS slots 4 and 5 and their cells); arriving by exit 5 the tamer
        stands at the entrance's back spot, and walking south into the cells reaches the workshop's row, at door start's
        spawn;
      - both chests stand closed (cog a pack value 128-254); each opened gives its item and sets its flag, and both
        then stand open;
      - the once pickup (a stock item) lies on its cell; standing on it gives the MP Floppy, it leaves the field and its
        flag is 1;
      - the keeper (record 0, talk 5, Guardromon) talks, and his choice is spoken by the tamer: row 1 opens `shop stall`,
        the list is its three goods in order and the cog bought takes 150 from the purse (SHOP_ITEM_PRICE) and is in the
        bag; row 2 with 150 bits says so and gives nothing, with 50 gives 100 (`if money < 100`) and sets the once flag
        workshop_tip, and with 50 again gives nothing (`if flag workshop_tip`); row 3 plays font 12;
      - walking onto door start's strip leads back to MAYO03 at the entrance's back spot; no ERROR line in the log."""
    import tomllib
    import mapmaker
    from field_drive import MONEY, ACTIVE_INSTRUCTION
    from verify_house import move, PARTNER
    import verify_items as I
    toml = tomllib.load(open(os.path.join(EXAMPLE, "maps", "workshop", "map.toml"), "rb"))
    ent, start, door = toml["entrance"][0], toml["arrival"][0], toml["exit"][0]
    back, slot = ent["back"], ent["slot"]
    chests = {c["name"]: c for c in toml["chest"]}
    pick = toml["pickup"][0]
    lay = mapmaker.load(EXAMPLE_LAYOUT)
    strip_z = E.cell_centre(0, min(rr for rr, _ in lay["spawns"][0][5]))[1] + 50       # door start's strip, north edge
    keeper = lay["spots"][0][4]
    pick_cell = ((pick["x"] - 50) // 100 + 50, 50 - (pick["z"] + 50) // 100)       # docs/CONTENT.md, "Chests and pickups"
    table = open(os.path.join(ROOT, "content", "content_stock_names.inc"), encoding="utf-8").read().split("STOCK_ITEMS[128] = {")[1]
    names = re.findall(r'^\s*"([^"]*)",?$', table.split("};")[0], re.M)
    med, meat, floppy = names.index("med.recovery"), names.index("Meat"), names.index("MP Floppy")
    cleanup = install_packs(a, {EXAMPLE_PACK: EXAMPLE})
    r = None
    try:
        r = Run(a, "maps_example", PKG("dw.newmaps", "glade") + FACTORY_MARKET)
        g, f, check = r.g, r.f, r.check
        flag_of = lambda name: r.cmd("flag %s %s" % (EXAMPLE_PACK, name)).strip()
        purse = lambda: f.i32(MONEY)
        set_purse = lambda bits: g.d.write_bytes(struct.pack("<i", bits), MONEY)
        fonts = lambda: (struct.unpack("<h", g.d.read(CURRENT_SEQ_FONT, 2))[0], g.d.read(ACTIVE_BGM_FONT, 1)[0])

        def talk(row, label):
            """Talk to the keeper, through his first box to the choice, and pick `row` (0-2). He stands in the open, so
            a walk at him slides round him (open_talk's way): as verify_house.talk does, the partner is put aside, the
            tamer 300 south of him, the pad held into him until the tamer stops, then Cross."""
            g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
            g.d.write_bytes(bytes([0xFF]), I.ITEM_MENU_TYPE)
            north = max(vec, key=lambda d: vec[d][1])
            for _ in range(3):
                move(g, PARTNER, kx + 700, kz - 700)
                move(g, TAMER, kx, kz - 300)
                g.advance(20)
                f.pad(north)
                last = None
                for _ in range(30):
                    g.advance(3)
                    if f.pos(TAMER) == last:
                        break
                    last = f.pos(TAMER)
                f.pad(0)
                g.advance(4)
                g.route("4:cross,2:none")
                if f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) != 1, 3):
                    break
            end = time.time() + 20
            while time.time() < end and g.d.read(ACTIVE_INSTRUCTION, 1)[0] != 0x10:
                if g.d.read(ACTIVE_INSTRUCTION, 1)[0] == 0x1A:
                    g.route("4:cross,20:none")
                time.sleep(0.2)
            g.advance(20)
            check(g.d.read(ACTIVE_INSTRUCTION, 1)[0] == 0x10 and g.d.read(DIALOG_OWNER, 1)[0] == 0xFD,
                  "%s: the choice is up, the tamer speaking (owner %d), screenshot %s"
                  % (label, g.d.read(DIALOG_OWNER, 1)[0], r.shot("example_" + label)))
            g.route(",".join(["4:down,16:none"] * row + ["4:cross,20:none"]))

        def to_end(label):
            """Through the boxes to the talk's end: the EXAMPLE_LINES keys shown."""
            seen, end = [], time.time() + 40
            while time.time() < end and f.i32(IS_SCRIPT_PAUSED) != 1:
                text = g.d.read(*TEXT_LINES)
                seen += [k for k, t in EXAMPLE_LINES.items() if k not in seen and text.find(E.dialog_text([t])) >= 0]
                if g.d.read(ACTIVE_INSTRUCTION, 1)[0] == 0x1A:
                    g.route("4:cross,20:none")
                time.sleep(0.2)
            g.advance(60)
            print("MEASURE %s: lines %s, purse %d" % (label, seen, purse()), flush=True)
            return seen

        try:
            if not check(r.wait_filled(), "dw.content filled the arena"):
                return finish(r, "example")
            f.enter()
            g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
            f.set_bag([])
            g.warp(HOST, slot)
            g.advance(30)
            v = row_of(map_rows(r), EXAMPLE_KEY)
            glade = row_of(map_rows(r), GLADE_KEY)
            f4, f5 = slot_fields(g, 4), slot_fields(g, slot)
            grid = g.d.read(MAP_COLLISION, 10000)
            check(f4[:4] == [1350, 0, 2350, 0] and f4[4] == glade and glade in POOL and grid[22 * 100 + 62] == 114,
                  "MAYO03 holds the glade's door: slot 4 %s (glade row %s), cell [22, 62] = %d"
                  % (f4, glade, grid[22 * 100 + 62]))
            check(f5 == [back["x"], back["y"], back["z"], back["facing"], v, 0] and v in POOL
                  and all(grid[rr * 100 + cc] == 110 + slot for rr, cc in ent["cells"]),
                  "MAYO03 holds the example's door beside it: slot %d %s (workshop row %s), its %d cells %d"
                  % (slot, f5, v, len(ent["cells"]), 110 + slot))
            p = f.pos(TAMER)
            check(f.screen() == HOST and p is not None and abs(p[0] - back["x"]) <= 100 and abs(p[2] - back["z"]) <= 100,
                  "arrived by exit %d at the entrance's back spot (%s), screenshot %s" % (slot, p, r.shot("village_door")))
            f.pad(DOWN)                                   # pad DOWN is -z on MAYO03 (south_vec): into the cells
            f.wait_for(lambda: f.screen() == v or g.tamer_state == 5, 10)
            f.pad(0)
            ok = f.wait_for(lambda: f.screen() == v and g.tamer_state == 0, 30)
            g.advance(30)
            p = f.pos(TAMER)
            if not check(ok and p is not None and (p[0], p[2]) == (start["x"], start["z"]),
                         "walking south into the door reaches the workshop (row %d, CURRENT_SCREEN %d) at door start's "
                         "spawn %s, screenshot %s" % (v, f.screen(), p, r.shot("workshop_arrival"))):
                return finish(r, "example")

            # the chests, opened from their opening cells (facing 0: 4 cells toward -z), the tamer facing +z from the arrival
            c = chest_list(g, {n: x["x"] for n, x in chests.items()})
            cog = c.get("cog", {}).get("item")
            check(set(c) == set(chests) and c["parts"]["item"] == med and cog is not None and 128 <= cog <= 254
                  and all(x["taken"] == 0 for x in c.values()),
                  "both chests stand closed: parts holds med.recovery %d, cog the pack value %s (%s)" % (med, cog, c))
            check((flag_of("workshop_parts"), flag_of("workshop_cog")) == ("0", "0"), "both chest flags print 0")
            for n in ("parts", "cog"):
                t = take_chest(r, n, (chests[n]["x"], chests[n]["z"] - 400))
                check(t["state"] == 0 and t["end"] == 0 and flag_of("workshop_" + n) == "1",
                      "chest %s opened: its box named item %d, it gave it and its flag prints %s"
                      % (n, t["item"], flag_of("workshop_" + n)))
            b = f.bag()
            held = {b[i]: b[30 + i] for i in range(b[90]) if b[i] != 0xFF}
            check(held == {med: 1, cog: 1}, "the bag holds one med.recovery and one cog (%s)" % held)
            c = chest_list(g, {n: x["x"] for n, x in chests.items()})
            check(all(x["taken"] == 1 for x in c.values()), "both chests stand open (%s)" % c)

            # the once pickup
            items = field_items(g)
            check(items.get(pick_cell) == floppy and flag_of("workshop_floppy") == "0",
                  "the pickup lies on cell %s holding the MP Floppy %d (%s); its flag prints 0" % (pick_cell, floppy, items))
            t = take_pickup(r, "floppy", pick_cell, (start["x"], start["z"]))
            b = f.bag()
            held = {b[i]: b[30 + i] for i in range(b[90]) if b[i] != 0xFF}
            check(t["up"] and t["end"] == 0 and held.get(floppy) == 1 and pick_cell not in field_items(g)
                  and flag_of("workshop_floppy") == "1", "picked up: one MP Floppy in the bag, off the field, its flag "
                  "prints %s (%s)" % (flag_of("workshop_floppy"), held))

            # the keeper's choice
            n = f.npc(0)
            if not check(bool(n) and n["script"] == 5 and n["type"] == keeper,
                         "record 0 stands as the keeper: talk 5, the layout's Guardromon %d (%s)" % (keeper, n)):
                return finish(r, "example")
            kx, kz = n["pos"][0], n["pos"][2]
            move(g, TAMER, kx, kz - 1500)
            g.advance(10)
            vec = f.calibrate()
            set_purse(1000)
            talk(0, "shop")
            ok = I.routine_until(f, lambda: I.list_open(g, 0), choose=lambda: I.pick(g, 0))
            g.advance(20)
            rows = I.pane(g, I.ITEM_MENU_LEFT) or []
            check(ok and [t for t, _ in rows][:2] == [meat, med] and len(rows) == 3 and rows[2][0] == cog,
                  "row 1 opens the stall: meat, med.recovery and the cog in order (%s), screenshot %s"
                  % (rows, r.shot("example_list")))
            m0, took, unit = purse(), None, None
            if I.pane_to(g, I.ITEM_MENU_LEFT, 2):
                I.press(g, "cross", 30)
                if check(f.wait_for(lambda: I.box_state(g, 3) == 1, 10), "the cog's amount box is up"):
                    took, unit = f.i32(SHOP_ITEM_PRICE), I.unit_price(g, cog)
                    I.press(g, "cross", 30)
                    f.wait_for(lambda: purse() != m0, 10)
            b = f.bag()
            held = {b[i]: b[30 + i] for i in range(b[90]) if b[i] != 0xFF}
            check(took == 150 and m0 - purse() == unit and held.get(cog) == 2,
                  "the cog bought: the amount box took %s (want 150), the purse lost %d, the bag holds %s cogs"
                  % (took, m0 - purse(), held.get(cog)))
            I.leave_routine(f)
            g.advance(10)
            check(f.i32(IS_SCRIPT_PAUSED) == 1 and f.pstat(46) == 0, "the shop closed and the talk ended (pstat 46 %d)"
                  % f.pstat(46))

            set_purse(150)
            talk(1, "rich")
            seen = to_end("rich")
            check(seen == ["rich"] and purse() == 150 and flag_of("workshop_tip") == "0",
                  "row 2 with 150 bits: %s, the purse unchanged (%d), workshop_tip %s" % (seen, purse(), flag_of("workshop_tip")))
            set_purse(50)
            talk(1, "gift")
            seen = to_end("gift")
            check(seen == ["gift"] and purse() == 150 and flag_of("workshop_tip") == "1",
                  "row 2 with 50 bits: %s, the purse %d (want 150), workshop_tip %s" % (seen, purse(), flag_of("workshop_tip")))
            set_purse(50)
            talk(1, "given")
            seen = to_end("given")
            check(seen == ["given"] and purse() == 50, "row 2 again with 50 bits pays nothing (the once flag): %s, the "
                  "purse %d (want 50)" % (seen, purse()))
            talk(2, "tune")
            seen = to_end("tune")
            check(seen == ["tune"] and fonts() == (12, 12), "row 3 plays font 12: %s, fonts %s" % (seen, fonts()))

            # out by the exit
            move(g, TAMER, start["x"], start["z"])
            g.advance(20)
            check(door["slot"] == 0 and walk_south(r, v, vec, (start["x"], 0, start["z"]), strip_z)
                  and f.screen() == HOST, "walking onto door start's strip leads back to MAYO03 (row %d)" % f.screen())
            p = f.pos(TAMER)
            check(p is not None and abs(p[0] - back["x"]) <= 100 and abs(p[2] - back["z"]) <= 100,
                  "out: the tamer stands on MAYO03 at the entrance's back spot (%s)" % (p,))
            errors = re.findall(r"ERROR.*", open(r.log, encoding="utf-8", errors="replace").read())
            check(not errors, "the log has no ERROR line (%s)" % errors[:3])
        except Exception as e:
            check(False, "exception: %r" % (e,))
        return finish(r, "example")
    finally:
        cleanup()


MODES = {"entrance_probe": entrance_probe, "entrance_skip": entrance_skip, "entrance_guard": entrance_guard,
         "serve": serve, "rows_exhausted": rows_exhausted, "bad_script": bad_script, "script_warp": script_warp,
         "vanished": vanished, "save_here": save_here, "save_missing": save_missing, "old_card": old_card,
         "flags": flags, "cast": cast, "cast_wide": lambda a: cast(a, True), "service": service, "stock_fight": stock_fight,
         "chest": chest, "pickup": pickup, "ops": ops, "teach_script": teach_script, "music": music, "shop": shop,
         "mapmaker": mapmaker_mode, "example": example, "catchup_glade": lambda a: catchup(a, "glade"),
         "catchup_factory": lambda a: catchup(a, "factory"), "catchup_market": lambda a: catchup(a, "market"),
         "catchup_resume": catchup_resume}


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
