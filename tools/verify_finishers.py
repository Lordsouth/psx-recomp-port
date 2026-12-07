#!/usr/bin/env python3
"""A pack Digimon's own finisher in the running game (Part 3 Phase B: docs/CONTENT.md "[finisher]",
content/content_finisher.h). The test pack is built at run time from the developer's own images into a per-run temp
folder, copied into <build>/mods/packs for the run and removed after: nothing 1.5-derived is written to the repo.

  lend    The converted pack's species picked by rule (the lowest 1.5 id at level 3 whose finisher is the 1.5-only
          row 108 and whose effect's compatibility lists all hold its effect_type), copied into a scratch pack with a
          [finisher] from the 1.5 image: its EFEDAT file 178+slot through 1.5's own file table, the name from its
          model's last 16 bytes, its numbers row inline, no stand_in (the effect_type Digimon's stock finisher).
          Bound and made the partner, then in the battle room against stock enemies:
          - at rest: rows 0x3A-0x70 of MOVE_DATA and MOVE_NAMES are the disc executable's, its finisher byte the
            stand_in;
          - the lend: content.finisher.lend moved; the record's L is in 0x3A-0x6F and in no fighter's move list, row
            L is the declared numbers, MOVE_NAMES[L] reads the declared name, the arena finisher byte is L, every other
            row is the disc's (a stock enemy's finisher numbers and name among them);
          - the effect: content.finisher.effect moved; the EFE slot of 0x100 + L holds the pack's header with +0x30 =
            0x100 + L (the stock slot L header differs), its surviving bytes are nearer the pack's than the stock
            file's; every effect of the fight's list is loaded and the list's state is 0, not -3; a stock enemy's
            loaded finisher effect has the stock header (a visible SKIP when no stock enemy has one loaded);
          - the finisher plays (its animation) with no regular move equipped and an enemy's HP falls after it starts;
            then a regular move lands (verify_content.land_moves); won, the rows are the disc's again and the
            finisher byte the stand_in;
          - a savestate made in that fight, loaded after it ended: the record and the lent rows come back with it, the
            finisher plays and hits again, and the win restores;
          - the record zeroed mid-fight and a finisher row and name scribbled: the win still restores every row (the
            restore reads no record);
          - a row scribbled on the field (lent rows a savestate brought back without their record): the next fight's
            lend leaves every row but L the disc's; lost, every row is the disc's;
          - fled: every row is the disc's;
          - each fight's hook calls by backend: --cold every BTL hook interpreted (efe_loaded's caller is the
            executable's file queue, so it counts as .other); warm, native overlay code on, none interpreted.
          Then a second launch, the same Digimon with no [finisher]: no content.finisher counter moves and the rows
          stay the disc's through a fight.
  --cold  the whole mode with native overlay code off (overlay_native_off), in every mode.
  The modes below check that each fight's hooks fired. lend_two and lend_std's round 2 also judge the backend as lend
  does (warm: none interpreted; --cold: init and teardown interpreted); lend_std's round 1 and the versus match run a
  newly loaded overlay, so only that each hook fired is checked there.
  lend_std  The same species through a Grade D cup (entered as verify_cups' poke writes it): rounds 1 and 2 each lend
          once and restore twice (the lend's own restore and the round's end), the record, row, name and effect slot as
          in lend, the opponent's own finisher effect stock, the rows the disc's between rounds and after the cup; in
          round 1 the finisher plays and the opponent's HP falls after it starts (the meter written full: rounds run on
          a timer). The STD hooks each fire per round. lend_std and lend_vs declare multiplier 3 (no two_hit): replayed
          from a savestate made as the finisher is cast, its hit as lent is 3 x its hit with the record poked to x1, and
          damage_std / damage_vs handles only the multiplied one (the ratio is printed).
          The regular moves are put back after round 1's finisher checks (round 2's intro ends on the first of them).
  round2  A Grade D cup's round 1 won as lend_std wins it, then no input: round 2's partner intro (STD_runIntro) ends
          within 10 s of its stat screen and the match starts within 30 s. The stock partner of the seed (no pack),
          then lend's species converted with no [finisher]. The intro ends on the partner's first equipped regular
          move (STD_tickCameraChase); with none equipped a stock partner waits for CONFIRM too (GAME.md 15.7).
  lend_vs The same species registered in Battle Mode slot 0 (slot 1 Agumon) and saved (Save Anywhere); a new session
          reads the card in Battle Mode (registration 0 bound on demand), player 2 holds the same registrations and
          picks Agumon (pad 2), and in the match: the lend, the served effect, Agumon's own finisher 59 kept stock (the
          lend skips it), the finisher plays and hits; won, the result restores. The VS hooks each fire.
  lend_two  Two pack Digimon with [finisher] (A, the lend species, as partner; B, the lowest other 1.5 id with
          another 1.5-only finisher row, placed over the battle room's Rockmon with `content slot place`) and a stock
          Vermilimon (finisher 104) in one battle (trigger 1: every enemy on screen joins). The two Ls differ and are in
          no fighter's list, each effect slot holds its own pack's bytes, Vermilimon's finisher effect, row and name are
          the disc's, and after the win every row is the disc's and both finisher bytes their stand_ins.

  tech_screen  The lend species as partner on the field, its Tech tab opened (no fight): each draw call lends its own id
          for the call only (content.finisher.lend and .restore move), so between frames and after the screen every
          row is the disc's, the record clear and EQUIPPED_MOVES[3] the stand_in (0 written there before). With a
          lend recorded (as a fight's) the screen lends nothing and leaves the record and rows as they are, and the
          stock code draws the stand_in's row; with that row and name written with the declared ones it draws the
          reference. The pack screen's box equals the reference pixel for pixel and differs from the stand_in's.
          --timing (bug-fix pass Task 4): a visible 1x OpenGL window, VSync off, the frame report on; with the tab
          open, 10 s of emulation-thread busy ms per frame (tools/measure_room_cost.py's read) in each stage: the
          lend (1), the wrap declining on a recorded lend (2, 3: 3 draws the same box), the lend again (4), then a
          stock partner (Agumon). The lend's cost is mean(1, 4) - 3; |1 - 4| is the noise. FAIL over 1 ms per frame,
          or with noise over 1 ms (the host's ~3x slow state can switch on mid-launch).

  multiplier  A lent finisher's damage multiplier, as lent and with its record poked
          (tools/finisher_verify_multiplier.py).
  sleep   A pack Digimon's sleep_anim when put to bed; the other index-11 moments and a Digimon without it stay stock
          (tools/finisher_verify_sleep.py).
  finishers12  The converted pack (toggle on): each of its Digimon with a [finisher] fights with it; its own effect, the
          hit, the shout's name, the rows after. sleep15: a converted species 1.5's sleep stub names goes to bed with
          the stub's animation; a stock Digimon overridden with a [finisher] table and sleep_anim
          (tools/finisher_verify_converted.py).

  Each launch takes the next port up from --port. state.toml is restored and mods/packs removed in a finally.

  py -3.12 tools/verify_finishers.py lend|lend_std|lend_vs|lend_two|tech_screen|multiplier|sleep|finishers12|sleep15|round2
      --build <abs build-debug> --seed <card dir> --port 14000 [--cold]
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dw15_scratch                                                                          # noqa: E402
from dw15_verify_common import FINISHER, ROOT, next_port                                    # noqa: E402
from dwdbg import pad_word                                                                   # noqa: E402
from field_drive import (BATTLE, CURRENT_MENU, IS_SCRIPT_PAUSED, NPC_BASE, NPC_SIZE,        # noqa: E402
                         PARTNER_LIVES, PARTNER_MAX_HP, PARTNER_STATS, PSTAT_BASE)
from finisher_verify_common import (ENTITY_MOVES, LEND, MOVE_DATA, MOVE_NAMES, PACK, Fin,    # noqa: E402
                                    build_pack, candidates, finish, launch, partner_of, pick, resolved, species_key)
from finisher_verify_converted import finishers12, sleep15                                    # noqa: E402
from finisher_verify_multiplier import multiplier, ratio                                            # noqa: E402
from finisher_verify_sleep import sleep                                                      # noqa: E402
from verify_content import (AGUMON, BATTLE_ROOM, PARA, Run, TITLE_CURSOR,                 # noqa: E402
                            VS_BUFFER_PTR, VS_PLAYER_INDEX, bind, equip_moves, install_packs, land_moves, place,
                            read_record, save_anywhere, setup, slot_table)
from verify_roster_saves import SAVE_ANYWHERE                                                # noqa: E402
from verify_roster_training import fresh                                                     # noqa: E402
from verify_versus import PARTNER, TARGET_MENU, VS_MODE_STATE, VS_WINS                       # noqa: E402

SAVE_FILE = 0x80131B2C                                                                       # registrations at +0x500


def lend_run(a, s, disc, pack):
    next_port(a)
    cleanup = install_packs(a, {PACK: pack})
    try:
        r = Run(a, "finishers_lend" + ("_cold" if a.cold else ""), "")
    except BaseException:
        cleanup()
        raise
    g, check = r.g, r.check
    key = "%s:digimon/%s" % (PACK, s["key"])
    try:
        g.d.cmd("overlay_native_off" if a.cold else "overlay_native_on")
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return r.finish("lend")
        rep = r.report()
        check(key in rep and "problem:" not in rep and "refused" not in rep,
              "the report lists %s with no problem" % key)
        r.f.enter()
        fresh(g)
        v = bind(r, [key])[key]
        if not check(isinstance(v, int), "%s is bound (%s)" % (key, v)):
            return r.finish("lend")
        setup(g, v)
        g.set("evo_timer", 0)
        fn = Fin(r, a, s, disc, v)
        fn.at_rest("at rest")
        moves = fn.dd_moves(v)
        regular = [0x2E + i for i, m in enumerate(moves) if m != 0xFF and m not in FINISHER][:3]
        fin_anim = 0x2E + moves.index(s["stand_in"])
        check(fin_anim == 0x2E + len([m for m in moves if m != 0xFF]) - 1,
              "its finisher is the last of its move list (animation 0x%X)" % fin_anim)
        g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
        equip_moves(g, regular, fin_anim)
        if not a.cold:                                  # warm: native overlay code, rebuilt where it is not yet
            g.d.cmd("autocompile_run")
            g.advance(120)
        c0 = fn.counters()
        h0 = fn.counters("content.finisher.hook.")

        # 1. Won, the finisher and a regular move landing; a savestate kept from the middle of it.
        if fn.start("win"):
            c1 = fn.counters()
            check(c1.get("content.finisher.lend", 0) > c0.get("content.finisher.lend", 0) and
                  c1.get("content.finisher.effect", 0) > c0.get("content.finisher.effect", 0),
                  "content.finisher.lend and .effect moved (%s)" % c1)
            Lid = fn.lent("win")
            if Lid:
                fn.effects("win", Lid)
            fn.stock_finishers("win")
            g.savestate("save", 1)
            casts, fhits = fn.finisher_hit(fin_anim)
            check(casts >= 1 and fhits >= 1, "win: the finisher (animation 0x%X) played and the enemies' HP fell after "
                  "it started, no regular move equipped (%d casts, %d damage events)" % (fin_anim, casts, fhits))
            seen, hits = land_moves(r, v, regular, fin_anim)
            print("MEASURE win: casts %s, damage events %s" % (seen, hits), flush=True)
            check(sum(hits.get(x, 0) for x in regular) >= 1, "win: a regular move landed (%s)" % hits)
            fn.control("win", fn.win)
            fn.at_rest("after the win")
            fn.hook_phase("win", h0)

        # 2. The savestate from inside that fight, loaded after it ended.
        g.savestate("load", 1)
        g.advance(30)
        h0 = fn.counters("content.finisher.hook.")    # after the load: a savestate may carry the counters back
        if check(r.f.gstate() in BATTLE, "savestate: back inside the fight (state %d)" % r.f.gstate()):
            Lid = fn.lent("savestate")
            casts, fhits = fn.finisher_hit(fin_anim)
            check(casts >= 1 and fhits >= 1, "savestate: the finisher played and hit (%d casts, %d damage events)"
                  % (casts, fhits))
            seen, hits = land_moves(r, v, regular, fin_anim)
            print("MEASURE savestate: casts %s, damage events %s" % (seen, hits), flush=True)
            fn.control("savestate", fn.win)
            fn.at_rest("after the loaded fight")
            fn.hook_phase("savestate", h0, init=False)

        # 3. The record zeroed mid-fight and a row scribbled: the win restores without it.
        h0 = fn.counters("content.finisher.hook.")
        if fn.start("no record"):
            Lid = fn.lent("no record")
            held = {m for _p, t in fn.fighters() for m in fn.dd_moves(t)}
            junk = next(m for m in range(0x6F, 0x3A, -1) if m != Lid and m not in held)
            g.d.write_bytes(bytes(256), LEND)
            g.d.write_bytes(bytes(range(16)), MOVE_DATA + 16 * junk)
            g.d.write_bytes(struct.pack("<I", 0x80010000), MOVE_NAMES + 4 * junk)
            land_moves(r, v, regular, fin_anim)       # the partner's own moves end it: written HP alone does not
            fn.control("no record", fn.win)
            fn.at_rest("no record: after the win")
            fn.hook_phase("no record", h0)

        # 4. A row scribbled on the field: the next fight's lend heals it; lost, all is the disc's.
        h0 = fn.counters("content.finisher.hook.")
        g.d.write_bytes(bytes(range(16, 32)), MOVE_DATA + 16 * 0x6F)
        g.d.write_bytes(struct.pack("<I", 0x80010000), MOVE_NAMES + 4 * 0x50)
        if fn.start("lose"):
            fn.lent("lose")
            fn.control("lose", fn.lose_hold)
            fn.at_rest("after the loss")
            fn.hook_phase("lose", h0)

        # 5. Fled.
        h0 = fn.counters("content.finisher.hook.")
        if fn.start("flee"):
            fn.lent("flee")
            fn.flee("flee")
            fn.control("flee")
            fn.at_rest("after fleeing")
            fn.hook_phase("flee", h0)
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        print("MEASURE counters %s" % json.dumps(fn.counters(), sort_keys=True), flush=True)
        with open(os.path.join(r.out, "hooks.json"), "w") as fh:
            json.dump(fn.phases, fh, indent=1)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        return r.finish("lend" + (" --cold" if a.cold else ""))
    finally:
        cleanup()


def plain_run(a, s, disc, pack):
    """The same Digimon with no [finisher]: nothing moves, the rows stay the disc's."""
    next_port(a)
    cleanup = install_packs(a, {PACK: pack})
    try:
        r = Run(a, "finishers_plain" + ("_cold" if a.cold else ""), "")
    except BaseException:
        cleanup()
        raise
    g, check = r.g, r.check
    key = "%s:digimon/%s" % (PACK, s["key"])
    try:
        g.d.cmd("overlay_native_off" if a.cold else "overlay_native_on")
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return r.finish("lend (no [finisher])")
        r.f.enter()
        fresh(g)
        v = bind(r, [key])[key]
        setup(g, v)
        g.set("evo_timer", 0)
        fn = Fin(r, a, s, disc, v)
        g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
        c0 = r.counters()
        check(not fn.differing(), "no [finisher]: the rows are the disc's at rest")
        if fn.start("no [finisher]"):
            check(not fn.differing() and not fn.record(), "no [finisher]: in the fight the rows are the disc's and "
                  "there is no record (%s)" % fn.record())
            moves = fn.dd_moves(v)
            regular = [0x2E + i for i, m in enumerate(moves) if m != 0xFF and m not in FINISHER][:3]
            land_moves(r, v, regular)
            fn.control("no [finisher]", fn.win)
        moved = {k: n - c0.get(k, 0) for k, n in r.counters().items() if k.startswith("content.finisher")
                 and n != c0.get(k, 0)}
        check(not moved and not fn.differing(), "no [finisher]: no content.finisher counter moved (%s), the rows are "
              "the disc's" % moved)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        return r.finish("lend (no [finisher])" + (" --cold" if a.cold else ""))
    finally:
        cleanup()


def lend(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    s = pick(a, disc)
    print("PICK 1.5 id %d (%s): EFEDAT file %d, two_hit %d, stand_in %d, effect_type %d, lists %s"
          % (s["id"], s["key"], 178 + s["slot"], s["two_hit"], s["stand_in"], s["effect_type"], s["lists"]), flush=True)
    tmp = tempfile.mkdtemp(prefix="verify_finishers_")
    try:
        pack, out = build_pack(a, [s], tmp)
        if not resolved(out, [s]):
            return 1
        plain, _ = build_pack(a, [s], tmp, table=False)
        return lend_run(a, s, disc, pack) | plain_run(a, s, disc, plain)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def deltas(fn, c0, names=("lend", "restore", "effect")):
    c1 = fn.counters()
    return {k: c1.get("content.finisher." + k, 0) - c0.get("content.finisher." + k, 0) for k in names}


STD_HOOKS = ("efe_init_std", "combat_end_std", "efe_loaded_std")
VS_HOOKS = ("efe_init_vs", "combat_end_vs", "efe_loaded_vs")
LOBBY_VEC = {0x20: (300, 0), 0x80: (-300, 0), 0x10: (0, 300), 0x40: (0, -300)}   # verify_cups: pad -> world


def enter_cup(r):
    """Grade D today, entered by writing what the schedule writes (verify_cups' poke: the recruit flags of the cup's
    pool read from the disc, pstats 2-4 = day, cup, species, triggers 37-39), then up the Arena Lobby's stairs at
    12:00 into the waiting room, which starts the cup (GAME_STATE 5)."""
    from verify_cups import CUP, DAY, HOUR, LOBBY, STAIRS, cup_pool
    from dw_tables import DEFAULT_BIN
    g, f = r.g, r.f
    free = lambda: g.tamer_state == 0 and f.gstate() == 0 and f.i32(IS_SCRIPT_PAUSED) == 1
    g.warp(LOBBY)
    for t in cup_pool(DEFAULT_BIN, CUP):
        f.set_trigger(200 + t)
    day = struct.unpack("<h", g.d.read(DAY, 2))[0] & 0x7F
    g.d.write_bytes(bytes([day, CUP, g.partner_type]), PSTAT_BASE + 2)
    for n in (37, 38, 39):
        f.set_trigger(n)
    g.d.write_bytes(struct.pack("<hh", 12, 0), HOUR)
    f.go(STAIRS, lambda: f.near(*STAIRS, r=100), limit=60, vec=LOBBY_VEC)
    for _ in range(4):
        for _ in range(10):
            f.walk(0x10, 0.3)
            if not free():
                break
        f.wait_for(lambda: f.gstate() == 5, 6)
        if f.gstate() == 5:
            break
        for _ in range(40):
            if f.gstate() == 5 or free():
                break
            g.route("6:cross,30:none")
    return r.check(f.gstate() == 5, "the cup started (GAME_STATE 5) with the pack Digimon (%d) entered"
                   % g.partner_type)


def press_until(g, cond, timeout):
    """Cross every half second until cond (a match's end shows the partner's stats until a press)."""
    end = time.time() + timeout
    while time.time() < end and not cond():
        g.route("6:cross,24:none")
    return cond()


def std_run(a, s, disc, pack):
    """lend_std: the pack Digimon through a Grade D cup; rounds 1 and 2 each lend and restore."""
    r = launch(a, "finishers_std", pack)
    g, f, check = r.g, r.f, r.check
    try:
        got = partner_of(r, s, disc, hooks=STD_HOOKS, fighting=lambda: f.gstate() == 4)
        if not got:
            return finish(r, "lend_std")
        fn, v, regular, fin_anim = got
        fn.at_rest("at rest")
        g.d.write_bytes(bytes([3]), PARTNER_LIVES)
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), PARTNER_MAX_HP)
        c0, h0 = fn.counters(), fn.counters("content.finisher.hook.")
        if enter_cup(r):
            for n in (1, 2, 3):
                label = "round %d" % n
                if not check(press_until(g, lambda: f.gstate() == 4, 180), "%s: the match runs (GAME_STATE 4)" % label):
                    r.shot("std_round%d_wait" % n)
                    break
                if n <= 2:
                    d = deltas(fn, c0)
                    check(d["lend"] == 1 and d["effect"] == 1, "%s: one lend and one effect served (%s)" % (label, d))
                    Lid = fn.lent(label)
                    if Lid:
                        fn.effects(label, Lid, state=False)
                    fn.stock_finishers(label)
                if n == 1:
                    equipped = g.d.read(PARTNER_STATS + 8, 8)   # ratio and finisher_hit leave only the finisher
                    ratio(r, fn, v, fin_anim, label, "damage_std", s["row"][15])
                    casts, hits = fn.finisher_hit(fin_anim, timeout=60, fill=True)
                    g.d.write_bytes(equipped, PARTNER_STATS + 8)  # back: round 2's intro ends on a regular move
                    check(casts >= 1 and hits >= 1, "%s: the finisher (animation 0x%X) played and the opponent's HP "
                          "fell after it started (%d casts, %d damage events)" % (label, fin_anim, casts, hits))
                if n == 2:
                    check(list(g.d.read(PARTNER_STATS + 12, 3)) == list(equipped[4:7]), "%s: the regular moves are "
                          "equipped again (%s)" % (label, list(g.d.read(PARTNER_STATS + 12, 4))))
                end = time.time() + 120
                while f.gstate() == 4 and time.time() < end:   # won: the opponent to 1 HP (verify_cups' poke)
                    for p in fn.foes():
                        if struct.unpack("<h", g.d.read(p + 0x4C, 2))[0] > 1:
                            g.d.write_bytes(struct.pack("<h", 1), p + 0x4C)
                    g.d.write_bytes(struct.pack("<h", 9999), PARTNER_MAX_HP + 4)
                    time.sleep(0.25)
                if not check(f.gstate() != 4, "%s: the match ended within 120 s" % label):
                    break
                if n <= 2:
                    d = deltas(fn, c0)
                    check(d["restore"] == 2, "%s: restored twice, at the lend and at the round's end (%s)" % (label, d))
                    fn.at_rest("after %s" % label)
                    fn.hook_phase(label, h0, backend=n > 1)   # round 1 runs the newly loaded overlay
                    c0, h0 = fn.counters(), fn.counters("content.finisher.hook.")
                    g.d.cmd("autocompile_run")                  # round 2 on the rebuilt native code
            check(press_until(g, lambda: f.gstate() == 0, 180), "the cup ended and the field is back (state %d)"
                  % f.gstate())
            fn.at_rest("after the cup")
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        print("MEASURE counters %s" % json.dumps(fn.counters(), sort_keys=True), flush=True)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "lend_std")


OPPONENT_PTR, FOCUSED, CHASE = 0x801350E8, 0x80135128, 0x80135144  # STD_OPPONENT_ENTITY, STD_FOCUSED_ENTITY,
TARGET_POS, STATS_ON = 0x8007B6F4, 0x80135134  # STD_INTRO_CAMERA_CHASE {i16 timer, i8 phase, i8 side},
#                                                STD_INTRO_TARGET_POS, STD_INTRO_STATS_ACTIVE (the stat screen)


def round2_run(a, s, disc, pack):
    """round2: a Grade D cup's round 1 won as lend_std wins it (pressing CONFIRM), then no input at all: round 2's
    partner intro (STD_runIntro) must end within 10 s of its stat screen and the match (GAME_STATE 4) start.
    s None: the seed's own (stock) partner, no pack. Each sample of the wait prints the partner's animation."""
    label = "round2 (%s)" % ("stock partner" if s is None else "converted " + s["key"])
    r = launch(a, "finishers_round2_" + ("stock" if s is None else "pack"), pack)
    g, f, check = r.g, r.f, r.check
    i16 = lambda at: struct.unpack("<h", g.d.read(at, 2))[0]
    u32 = lambda at: struct.unpack("<I", g.d.read(at, 4))[0]
    try:
        if s is None:
            g.d.cmd("overlay_native_off" if a.cold else "overlay_native_on")
            r.f.enter()
            fresh(g)
        elif not partner_of(r, s, disc, fighting=lambda: f.gstate() == 4):
            return finish(r, label)
        g.d.write_bytes(bytes([3]), PARTNER_LIVES)
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), PARTNER_MAX_HP)
        print("MEASURE %s: partner type %d, moves %s" % (label, g.partner_type, list(g.d.read(PARTNER + 0x44, 4))),
              flush=True)
        if enter_cup(r) and check(press_until(g, lambda: f.gstate() == 4, 180), "%s: round 1 runs" % label):
            end = time.time() + 120
            while f.gstate() == 4 and time.time() < end:   # won: the opponent to 1 HP (verify_cups' poke)
                opp = u32(OPPONENT_PTR)
                if 0x80000000 <= opp < 0x80200000 and i16(opp + 0x4C) > 1:
                    g.d.write_bytes(struct.pack("<h", 1), opp + 0x4C)
                g.d.write_bytes(struct.pack("<h", 9999), PARTNER_MAX_HP + 4)
                time.sleep(0.25)
            if check(f.gstate() != 4, "%s: round 1 won" % label):
                if not a.cold:
                    g.d.cmd("autocompile_run")             # as lend_std: round 2 on the rebuilt native code
                t0 = t1 = last = None                      # the stat screen; the partner's wait over. No input now.
                end = time.time() + 120
                while f.gstate() != 4 and time.time() < (end if t0 is None else t0 + 30):
                    mine = u32(FOCUSED) == PARTNER
                    if t0 is None and f.gstate() == 5 and mine and i16(CHASE) >= 0 and u32(STATS_ON) == 1:
                        t0 = time.time()
                    if t0 is not None and t1 is None and not mine:
                        t1 = time.time()
                    p = g.d.read(PARTNER, 0x48)
                    now = (mine, i16(CHASE), p[0x2E], p[0x30], struct.unpack_from("<hh", p, 0x1C),
                           tuple(x >> 15 for x in struct.unpack_from("<3i", p, 0x10)), list(p[0x44:0x48]))
                    if now != last:
                        print("SAMPLE %.1f s: partner focused %s, chase timer %d, anim %d flag %d frame/count %s, "
                              "loc %s, moves %s, target %s" % (time.time() - (t0 or time.time()), *now,
                                                               struct.unpack("<3i", g.d.read(TARGET_POS, 12))),
                              flush=True)
                        last = now
                    time.sleep(0.1)
                took = lambda t: "never" if t is None or t0 is None else "%.1f s" % (t - t0)
                ok = check(t0 is not None, "%s: round 2's partner stat screen came up" % label)
                ok &= check(t1 is not None and t1 - t0 <= 10, "%s: with no input the partner's intro gave way to the "
                            "opponent's within 10 s of its stat screen (%s)" % (label, took(t1)))
                ok &= check(f.gstate() == 4, "%s: with no input round 2's match started (GAME_STATE 4, %s after the "
                            "stat screen)" % (label, took(time.time())))
                if not ok:
                    r.shot("round2_stall")
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, label)


def round2(a):
    """The stock control, then lend's species converted with no [finisher] (its own model)."""
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    s = pick(a, disc)
    tmp = tempfile.mkdtemp(prefix="verify_finishers_")
    try:
        pack, _ = build_pack(a, [s], tmp, table=False)
        return round2_run(a, None, disc, None) | round2_run(a, s, disc, pack)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def register(g, v, slot, rec_type=None):
    """Battle Mode registration `slot` in SAVE_FILE as registerBattleData writes it from the partner (verify_content
    save_load): rec_type None, the partner (type v, its equipped moves); else a stock rec_type with its first move."""
    p = g.d.read(PARTNER, 0x80)
    sts = p[0x38:0x58]
    hp, mp = struct.unpack_from("<hh", sts, 0x10)
    off, de, spd, brn = struct.unpack_from("<4h", sts, 0)
    dsc = struct.unpack("<h", g.d.read(PARA + 0x28, 2))[0]
    tail = bytes([v]) + sts[12:15] if rec_type is None else bytes([rec_type, 0x2E, 0xFF, 0xFF])
    g.d.write_bytes(struct.pack("<7h", hp, mp, off, de, spd, brn, dsc) + p[0x68:0x76] + tail,
                    SAVE_FILE + 0x500 + 0x40 * slot)


def press2(g, btn, after=20):
    """One press on pad 2 (the debug server's port-2 override; verify_versus.press keeps it plugged in)."""
    g.d.cmd("set_input", port=2, connected=1, buttons="0x%04X" % pad_word(btn))
    g.advance(6)
    g.d.cmd("set_input", port=2, connected=1, buttons="0xFFFF")
    g.advance(after)


def vs_run(a, s, disc, pack):
    """lend_vs: the pack Digimon registered on the card and saved, then in a new session Battle Mode reads the card
    (registration 0 bound on demand) and it fights a stock registration (Agumon) to the result."""
    r = launch(a, "finishers_vs_card", pack, state=SAVE_ANYWHERE)
    g, f, check = r.g, r.f, r.check
    key = species_key(s)
    try:
        got = partner_of(r, s, disc, hooks=VS_HOOKS, fighting=lambda: f.gstate() == 4)
        if not got:
            return finish(r, "lend_vs")
        fn, v, regular, fin_anim = got
        register(g, v, 0)
        register(g, v, 1, AGUMON)
        save_anywhere(r)
        regs = [x for e in (read_record(r.cards) or {}).get("save", []) if e.get("slot") == 0
                for x in e.get("registrations", []) if x.startswith("0 " + key + " ")]
        check(len(regs) == 1, "the card's record keys registration 0 to %s (%s)" % (key, regs))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    if r.fails:
        return finish(r, "lend_vs")
    r.g.shutdown()
    r2 = launch(a, "finishers_vs", None, cards=r.cards)
    r2.cleanup = r.cleanup
    g, f, check, i32 = r2.g, r2.f, r2.check, r2.f.i32
    try:
        g.d.cmd("set_input", port=2, connected=1, buttons="0xFFFF")     # pad 2 plugged in, nothing held
        g.d.cmd("overlay_native_on")
        check(r2.wait_filled(), "dw.content filled the arena")
        for _ in range(12):
            g.route("6:start,150:none")
        for _ in range(3):
            g.route("6:down,40:none")
        check(g.d.read(TITLE_CURSOR, 1)[0] == 3, "title cursor on Battle Mode")
        for _ in range(40):
            if i32(CURRENT_MENU) & 0xFFFF == 0x32 and g.d.read(VS_PLAYER_INDEX, 1)[0] == 1:
                break
            g.route("6:cross,60:none")
        vsb = struct.unpack("<I", g.d.read(VS_BUFFER_PTR, 4))[0]
        rec = g.d.read(vsb, 0x80)
        bound = [x[0] for x in slot_table(g) if x[1] == 1]
        v = bound[0] if len(bound) == 1 else v
        check(bound == [v] and rec[0x1C] == v and rec[0x40 + 0x1C] == AGUMON,
              "player 1's card was read: registration 0 is %s, bound on demand (%d), registration 1 Agumon (%s, %d, "
              "bound %s)" % (key, v, rec[0x1C], rec[0x40 + 0x1C], bound))
        fn = Fin(r2, a, s, disc, v, hooks=VS_HOOKS, fighting=lambda: f.gstate() == 4)
        g.d.write_bytes(g.d.read(vsb, 0xA00), vsb + 0xA00)        # player 2: the same card's registrations
        g.d.write_bytes(struct.pack("<i", 0x38), TARGET_MENU)      # on to Versus mode's own screens
        g.advance(600)
        c0, h0 = fn.counters(), fn.counters("content.finisher.hook.")
        for want in (1, 2):                                        # one battle; the first arena
            for _ in range(20):
                if g.d.read(VS_MODE_STATE, 1)[0] >= want:
                    break
                g.route("6:cross,40:none")
        g.advance(60)
        g.route("6:triangle,20:none")                              # player 1: place 0, the pack Digimon
        press2(g, "square")                                        # player 2: place 1, Agumon
        g.advance(30)
        g.route("6:start,20:none")
        press2(g, "start")
        check(f.wait_for(lambda: f.gstate() == 4, 120), "the versus match runs (GAME_STATE 4; fighters %s)"
              % [t for _p, t in fn.fighters()])
        check([t for _p, t in fn.fighters()] == [v, AGUMON], "the match's fighters are the pack Digimon and Agumon (%s)"
              % [t for _p, t in fn.fighters()])
        d = deltas(fn, c0)
        check(d["lend"] == 1 and d["effect"] == 1, "versus: one lend and one effect served (%s)" % d)
        Lid = fn.lent("versus")
        if Lid:
            fn.effects("versus", Lid, state=False)
        fn.stock_finishers("versus", require=True)
        ratio(r2, fn, v, fin_anim, "versus", "damage_vs", s["row"][15])
        casts, hits = fn.finisher_hit(fin_anim, timeout=60, fill=True)
        check(casts >= 1 and hits >= 1, "versus: the finisher (animation 0x%X) played and Agumon's HP fell after it "
              "started (%d casts, %d damage events)" % (fin_anim, casts, hits))
        w0 = g.d.read(VS_WINS, 4)
        end = time.time() + 120
        while time.time() < end and g.d.read(VS_WINS, 4) == w0:      # won: player 2's fighter to 1 HP
            for p in fn.foes():
                if struct.unpack("<h", g.d.read(p + 0x4C, 2))[0] > 1:
                    g.d.write_bytes(struct.pack("<h", 1), p + 0x4C)
            time.sleep(0.25)
        check(g.d.read(VS_WINS, 1)[0] == 1, "player 1 won the round (wins %s)" % list(g.d.read(VS_WINS, 2)))
        d = deltas(fn, c0)
        check(d["restore"] == 2, "versus: restored twice, at the lend and on the result (%s)" % d)
        fn.at_rest("after the result")
        fn.hook_phase("versus", h0, backend=False)   # one match a session: VS_REL runs newly loaded (recorded)
        dead = r2.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        print("MEASURE counters %s" % json.dumps(fn.counters(), sort_keys=True), flush=True)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r2, "lend_vs")


ROCKMON, VERMILIMON = 108, 88   # the battle room's wild species (MGEN01's records): Vermilimon's finisher is 104


def two_start(r, fn, vb):
    """In the battle room, the placed pack enemies (type vb) given their own moves, its finisher last; a Vermilimon
    moved beside one; trigger 1 set (FLEE_DISABLED: every enemy on screen joins, selectFighters, src/main/btl.c:291);
    then the Tamer walks into the pack enemy. -> the battle runs."""
    g, f = r.g, r.f
    g.warp(BATTLE_ROOM)
    fresh(g)
    g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)
    npcs = {k: n for k in range(8) for n in [f.npc(k)] if n and n["on_map"] and n["pos"]}
    mine = [k for k, n in npcs.items() if n["type"] == vb]
    verm = [k for k, n in npcs.items() if n["type"] == VERMILIMON]
    print("MEASURE room %d: %s" % (BATTLE_ROOM, {k: (n["type"], n["pos"]) for k, n in npcs.items()}), flush=True)
    if not r.check(mine and verm, "the room holds the placed pack enemy (%d) and a Vermilimon (%s)"
                   % (vb, {k: n["type"] for k, n in npcs.items()})):
        return False
    moves = [m for m in fn.dd_moves(vb) if m != 0xFF]
    own = [0x2E + i for i, m in enumerate(moves[:-1]) if m not in FINISHER][:3]
    own = (own + [0xFF] * 3)[:3] + [0x2E + len(moves) - 1]
    for k in mine:
        g.d.write_bytes(bytes(own), NPC_BASE + NPC_SIZE * k + ENTITY_MOVES)
    x, y, z = npcs[mine[0]]["pos"]
    e = NPC_BASE + NPC_SIZE * verm[0]                 # Entity: posData +4 (location +0x78), anim.locX/Y/Z +0x10, << 15
    pd = struct.unpack("<I", g.d.read(e + 4, 4))[0]   # (each frame's root motion rewrites location from anim.loc)
    g.d.write_bytes(struct.pack("<3i", (x + 300) << 15, y << 15, (z + 300) << 15), e + 0x10)
    g.d.write_bytes(struct.pack("<3i", x + 300, y, z + 300), pd + 120)
    f.set_trigger(1)
    g.advance(10)
    print("MEASURE moved Vermilimon: %s, on screen %d" % (f.pos(e), g.d.read(e + 0x35, 1)[0]), flush=True)
    f.go((x, z), lambda: f.gstate() in BATTLE, limit=20)
    return f.wait_for(lambda: f.gstate() == 1, 60)


def two_run(a, sa, sb, disc, pack):
    """lend_two: pack fighters A (the partner) and B (a placed enemy) and a stock Vermilimon in one battle."""
    r = launch(a, "finishers_two", pack)
    g, check = r.g, r.check
    try:
        kb = species_key(sb)
        got = partner_of(r, sa, disc)
        if not got:
            return finish(r, "lend_two")
        fn, va, regular, fin_anim = got
        vb = bind(r, [kb])[kb]
        if not check(isinstance(vb, int) and vb != va, "%s is bound (%s)" % (kb, vb)):
            return finish(r, "lend_two")
        fn.specs[vb] = sb
        check(place(r, ROCKMON, kb) == "-> %d" % vb, "Rockmon's records on the next maps are %s" % kb)
        fn.at_rest("at rest")
        c0, h0 = fn.counters(), fn.counters("content.finisher.hook.")
        g.d.write_bytes(bytes([3]), PARTNER_LIVES)
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), PARTNER_MAX_HP)
        if check(two_start(r, fn, vb), "a battle starts"):
            types = [t for _p, t in fn.fighters()]
            check(types[0] == va and vb in types and VERMILIMON in types,
                  "the fighters are the partner %d, the pack enemy %d and Vermilimon (%s)" % (va, vb, types))
            d = deltas(fn, c0)
            check(d["lend"] == 2 and d["effect"] >= 2, "two lends, their effects served (%s: one per pack enemy's "
                  "load)" % d)
            la, lb = fn.lent("two: the partner", v=va), fn.lent("two: the pack enemy", v=vb)
            check(la and lb and la != lb, "the two Ls differ (%s, %s)" % (la, lb))
            if la:
                fn.effects("two: the partner's", la, v=va)
            if lb:
                fn.effects("two: the pack enemy's", lb, v=vb)
            fn.stock_finishers("two", require=True)
            land_moves(r, va, regular)
            fn.control("two", fn.win)
            fn.at_rest("after the fight")
            fn.hook_phase("two", h0)
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        print("MEASURE counters %s" % json.dumps(fn.counters(), sort_keys=True), flush=True)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "lend_two")


TRI, MENU_STATE, DIGIMON_TAB, MENU_CURSOR = 0x80134D30, 0x80134D34, 0x80134D36, 0x80123E8C   # verify_chart
EQUIPPED = 0x80134234                          # EQUIPPED_MOVES[4]: [3] is the Tech tab's finisher row
BOX = (10, 31, 310, 221)                       # the Digimon menu's box (createMenuBox 1: -0x96, -0x59, 300 x 0xBE)
TIMING_ENV = {"PSX_FRAME_REPORT_MS": "1000", "PSX_INTERNAL_RESOLUTION": "native", "PSX_VSYNC": "0"}


def tech_timing(r, label, timing):
    """--timing: 10 s with the tab open, the guest free-running: the frame report's busy ms per frame
    (measure_room_cost.window_cost) and moves_view's calls in the window, stored under timing[label]."""
    if timing is None:
        return
    from measure_room_cost import window_cost
    d = r.g.d
    calls = lambda: {o["id"]: o["calls"] for o in d.cmd("func_override")["overrides"]
                     if o["id"] in ("dw.content:moves_view", "dw.content:moves_text")}
    time.sleep(2)
    c0, f0 = calls(), d.frame()
    time.sleep(10)
    f1, c1 = d.frame(), calls()
    hp = d.cmd("host_profile", frame_lo=f0, frame_hi=f1, top=400)
    time.sleep(1.2)                                          # the next report line covers f1
    cost = window_cost(r.log, f0, f1)
    cost.update(frames=f1 - f0, calls={k: c1[k] - c0.get(k, 0) for k in c1}, host_profile=hp)   # kept, unread:
    # its samples include the pacer's waits (outside the executable) and its top-400 list drops small functions
    timing[label] = cost
    print("MEASURE timing %s: %s" % (label, json.dumps({k: v for k, v in cost.items() if k != "host_profile"})),
          flush=True)


def tech_frames(r, name):
    """The distinct crops of the Digimon menu's box over the last 24 frames of the display ring: {sha1: png}."""
    from verify_chart import png_pixels
    r.g.advance(40)
    f0, got = r.g.d.frame(), {}
    for k in range(2, 26):
        p = os.path.join(r.out, "%s_%02d.png" % (name, k))
        try:
            r.g.d.cmd("display_ring_get", frame=f0 - k, path=p)
        except Exception:
            continue
        w, h, px = png_pixels(p)
        x0, y0, x1, y1 = (BOX[0] * w // 320, BOX[1] * h // 240, BOX[2] * w // 320, BOX[3] * h // 240)
        crop = b"".join(px[(y * w + x0) * 3:(y * w + x1) * 3] for y in range(y0, y1))
        got.setdefault(hashlib.sha1(crop).hexdigest(), p)
    return got


def hold_quiet(g, tries=40):
    """Hold the guest at a VBlank present (host_pause) where no mod override is live (snapshot_status
    callback_active false), so no Tech-screen draw call is mid-lend: the "between frames" reads then see a whole
    frame's state. A present inside a wrap's original call (the lend in flight) is let go one frame on. -> True with
    the pause held (the caller pops it), False with none held."""
    for _ in range(tries):
        g.d.cmd("host_pause", on=1)
        f0, f1, end = g.d.frame(), None, time.time() + 5
        while f1 != f0 and time.time() < end:           # held once the frame counter stops
            time.sleep(0.1)
            f0, f1 = g.d.frame(), f0
        if f1 == f0 and not g.d.cmd("snapshot_status").get("callback_active"):
            return True
        g.d.cmd("host_pause", on=0)
        g.advance(1)
    return False


def tech_open(r):
    """The field menu's Digimon item, then the Tech tab: -> the tab drew (MENU_STATE 1)."""
    g, i16 = r.g, lambda at: struct.unpack("<h", r.g.d.read(at, 2))[0]
    g.route("4:triangle,40:none")
    for _ in range(8):
        if i16(MENU_CURSOR) == 2:
            break
        g.route("4:right,20:none")
    g.route("4:cross,40:none")
    g.route("4:right,40:none")
    return r.f.wait_for(lambda: r.g.d.read(MENU_STATE, 1)[0] == 1 and r.g.d.read(DIGIMON_TAB, 1)[0] == 1, 10)


def tech_close(r):
    for _ in range(5):
        r.g.route("4:triangle,40:none")
        if r.g.tamer_state == 0:
            return True
    return False


def tech_run(a, s, disc, pack):
    """tech_screen: the pack partner's Tech tab shows its own finisher's name and numbers, pixel for pixel as the stock
    code draws them from a stock row holding them; the rows are pristine around every frame and after."""
    timing = {} if a.timing else None
    if a.timing:                                        # a visible window (never fullscreen), not headless
        a.view = ["--renderer", "opengl"]
        os.environ.update(TIMING_ENV)                   # Game.launch merges os.environ
    r = launch(a, "finishers_tech", pack)
    g, check = r.g, r.check
    try:
        got = partner_of(r, s, disc)
        if not got:
            return finish(r, "tech_screen")
        fn, v, _regular, _fin_anim = got
        sid = s["stand_in"]
        fn.at_rest("at rest")
        g.d.write_bytes(bytes([0]), EQUIPPED + 3)       # what the card left there: the screen sets it (sub-state 3)
        c0 = fn.counters("content.")
        # 1. The scope: the partner's own finisher, lent for each call only.
        check(tech_open(r), "the Tech tab is open (MENU_STATE 1)")
        mine = tech_frames(r, "tech_pack")
        c1 = fn.counters("content.")
        moved = {k: c1.get(k, 0) - c0.get(k, 0) for k in ("content.finisher.lend", "content.finisher.restore",
                                                         "content.moves.finisher_scope")}
        check(all(moved.values()), "the open tab lends and restores at each call (%s)" % moved)
        tech_timing(r, "1_lend", timing)
        if check(hold_quiet(g), "open: the guest is held between frames with no override live"):
            try:
                e3 = g.d.read(EQUIPPED + 3, 1)[0]
                check(e3 == sid, "open: EQUIPPED_MOVES[3] is the stand_in %d between frames (%d)" % (sid, e3))
                fn.at_rest("open, between frames")
            finally:
                g.d.cmd("host_pause", on=0)
        check(tech_close(r), "the menu closed")
        check(g.d.read(EQUIPPED + 3, 1)[0] == sid, "closed: EQUIPPED_MOVES[3] is the stand_in %d (%d)"
              % (sid, g.d.read(EQUIPPED + 3, 1)[0]))
        fn.at_rest("after the screen")
        # 2. A lend recorded (as a fight's): the scope declines, the stock code draws the stand_in's own row.
        fake = bytes([0x6F, 0xFF, 0, 0])
        g.d.write_bytes(fake, LEND)
        c0 = fn.counters("content.")
        check(tech_open(r), "with a lend recorded: the Tech tab is open")
        stock = tech_frames(r, "tech_stock")
        tech_timing(r, "2_declined", timing)
        check(tech_close(r), "the menu closed")
        # 3. The same, the stand_in's stock row and name written with the declared ones: the reference.
        name_at = LEND + 16 + 60                       # the 4th name row, which the scope's single lend never writes
        g.d.write_bytes(s["name"] + b"\0", name_at)
        g.d.write_bytes(s["row"], MOVE_DATA + 16 * sid)
        g.d.write_bytes(struct.pack("<I", name_at), MOVE_NAMES + 4 * sid)
        check(tech_open(r), "with a lend recorded and row %d written: the Tech tab is open" % sid)
        ref = tech_frames(r, "tech_reference")
        tech_timing(r, "3_declined_reference", timing)
        check(tech_close(r), "the menu closed")
        c1 = fn.counters("content.")
        moved = {k: c1.get(k, 0) - c0.get(k, 0) for k in ("content.finisher.lend", "content.finisher.restore",
                                                         "content.moves.finisher_scope")}
        check(not any(moved.values()) and g.d.read(LEND, 16) == fake + bytes(12) and
              g.d.read(MOVE_DATA + 16 * sid, 16) == s["row"],
              "a recorded lend survives the screen: nothing lent or restored, the record and row %d as written (%s)"
              % (sid, moved))
        print("MEASURE frames: pack %s, stock %s, reference %s" % (sorted(mine.values()), sorted(stock.values()),
                                                                 sorted(ref.values())), flush=True)
        check(mine and set(mine) == set(ref), "the Tech tab shows the declared name, power, range and status: its box "
              "equals the stock code's drawing of a row holding them (%d / %d frames)" % (len(mine), len(ref)))
        check(stock and not set(stock) & set(ref), "the reference differs from the stand_in's own row (%d frames)"
              % len(stock))
        # 4. Rows back, record clear; the scope once more, then every row at rest.
        g.d.write_bytes(fn.pristine[0][16 * sid:16 * sid + 16], MOVE_DATA + 16 * sid)
        g.d.write_bytes(fn.pristine[1][4 * sid:4 * sid + 4], MOVE_NAMES + 4 * sid)
        g.d.write_bytes(bytes(16), LEND)
        check(tech_open(r), "the Tech tab is open again")
        again = tech_frames(r, "tech_again")
        tech_timing(r, "4_lend_again", timing)
        check(set(again) == set(mine), "it draws as the first time (%d frames)" % len(again))
        check(tech_close(r), "the menu closed")
        check(g.d.read(EQUIPPED + 3, 1)[0] == sid, "closed: EQUIPPED_MOVES[3] is the stand_in %d" % sid)
        fn.at_rest("at the end")
        if timing is not None:
            tech_cost(r, timing)
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    if timing is not None:
        json.dump(timing, open(os.path.join(r.out, "timing.json"), "w"), indent=1, default=str)
    return finish(r, "tech_screen")


def tech_cost(r, timing):
    """--timing's stock partner (Agumon, by a forced evolution: no [finisher], the wrap declines at its first lookup),
    then the verdict: the lend's busy ms per frame, mean(1, 4) - 3, at most 1."""
    g, check = r.g, r.check
    env = {k: g.d.cmd(k) for k in ("video_info", "display_timing")}      # what the overrides applied
    json.dump(env, open(os.path.join(r.out, "timing_env.json"), "w"), indent=1, default=str)
    print("MEASURE timing env: %s" % json.dumps(env), flush=True)
    setup(g, AGUMON)
    g.set("evo_timer", 0)
    c0 = r.counters().get("content.moves.finisher_scope", 0)
    if check(tech_open(r), "stock partner %d: the Tech tab is open" % g.partner_type):
        tech_timing(r, "5_stock_partner", timing)
        check(r.counters().get("content.moves.finisher_scope", 0) == c0, "stock partner: the scope never lent")
    tech_close(r)
    ms = {k: v.get("busy_ms_per_frame") for k, v in timing.items()}
    for k, v in timing.items():
        check(v.get("lines", 0) >= 5 and v["frames"] >= 5 * v.get("fps", 0),
              "%s: the guest free-ran the window (%s frames, %s report lines)" % (k, v["frames"], v.get("lines")))
    if any(ms.get(k) is None for k in ("1_lend", "3_declined_reference", "4_lend_again")):
        return                                  # a window without report lines: its check above is the failure
    lend = (ms["1_lend"] + ms["4_lend_again"]) / 2 - ms["3_declined_reference"]
    calls = timing["1_lend"]["calls"].get("dw.content:moves_view", 0)
    print("MEASURE tech cost: busy ms/frame %s; lend %+.3f ms/frame (noise |1-4| %.3f), moves_view %.2f calls/frame"
          % (json.dumps(ms), lend, abs(ms["1_lend"] - ms["4_lend_again"]),
             calls / max(1, timing["1_lend"]["frames"])), flush=True)
    check(abs(ms["1_lend"] - ms["4_lend_again"]) <= 1.0, "the windows resolve 1 ms: the two lend windows agree "
          "within it (the host's slow state can switch mid-launch: run again)")
    check(lend <= 1.0, "the lend costs %.3f ms per frame (<= 1 ms)" % lend)


def species_for(a, mode):
    """lend's species (A); lend_two also B: the lowest other 1.5 id whose finisher is another 1.5-only row."""
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    s = pick(a, disc)
    specs = [s] + (
        [next(c for c in candidates(a, disc) if c["fin"] != s["fin"])] if mode == "lend_two" else [])
    for x in specs:
        print("PICK 1.5 id %d (%s): EFEDAT file %d, two_hit %d, stand_in %d, effect_type %d, lists %s"
              % (x["id"], x["key"], 178 + x["slot"], x["two_hit"], x["stand_in"], x["effect_type"], x["lists"]),
              flush=True)
    return disc, specs


def new_mode(run):
    def mode(a):
        disc, specs = species_for(a, a.mode)
        if a.mode in ("lend_std", "lend_vs"):        # x3 declared: the STD / VS damage wrap multiplies its hit
            specs[0] = dict(specs[0], row=specs[0]["row"][:15] + bytes([3]), two_hit=0)
        tmp = tempfile.mkdtemp(prefix="verify_finishers_")
        try:
            pack, out = build_pack(a, specs, tmp)
            if not resolved(out, specs):
                return 1
            return run(a, *specs, disc, pack)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return mode


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("lend", "lend_std", "lend_vs", "lend_two", "tech_screen", "multiplier", "sleep",
                                     "finishers12", "sleep15", "round2"))
    ap.add_argument("--port", type=int, default=14000)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--dw15", default=dw15_scratch.DW15_BIN)
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster on in every launch (verify_content.Run)")
    ap.add_argument("--cold", action="store_true", help="native overlay code off for the whole mode")
    ap.add_argument("--timing", action="store_true", help="tech_screen: the per-frame cost, windowed (Task 4)")
    a = ap.parse_args()
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"lend": lend, "lend_std": new_mode(std_run), "lend_vs": new_mode(vs_run),
                "lend_two": new_mode(two_run), "tech_screen": new_mode(tech_run), "multiplier": multiplier,
                "sleep": sleep, "finishers12": finishers12, "sleep15": sleep15, "round2": round2}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
        for d in ("generated",):                # packs: each mode's install_packs cleanup removes only its own
            shutil.rmtree(os.path.join(a.build, "mods", d), ignore_errors=True)
        print("state.toml md5 after restore: %s" % md5(state), flush=True)
        shutil.rmtree(os.path.join(HERE, "__pycache__"), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
