#!/usr/bin/env python3
"""Does the Black Market (tools/gen_market.py) load, fight and sell? Plan Tasks 1-5.

    The fights (Task 5), on a fresh sandbox card, HP poked as verify_factory.py's fights:
    fights models_loaded: on every screen each record its row places is on the map, at home, with its model loaded
           (the free heap logged). BMHD2's first pair: confirm starts a fight of exactly the pair with Run offered; won
           (bits paid, both run off), back after walking out and in; fled (BMHD1's spawn 2, pstat 0xFA 0:
           flee_clears_predefined); lost (row 205 or 218). BMHD1's first pair, entered from the host: fled onto the host,
           GCAN07, whose arrival leaves 0xFA alone: 0xFA reads 0 there all the same (dw_market.c clears it).
    boss   the row sections in the DG table's tail (the buffers 0x61A8 apart, the sections at 0x65A8, row 250's
           pointer; what proof mode checked). Into BMHD4 from BMHD3: its files and models, the heap. Confirm by
           MetalEtemon starts a fight with him alone, Run offered, battle music font 0x21 track 0; fled (BMHD3's spawn 2,
           0xFA 0). haul_bag_full: with one free bag slot a win leaves the bag as it was, the purse up by his battle bits
           only, trigger 631 clear, and he is back on row 250 after walking out and in. The slots freed, a win: the bag
           gains the haul, the purse the haul's bits and his, 631 set. Then row 250 places no MetalEtemon (his model
           unloaded) and the back room shows him without its goon.
    measure  a real fight against MetalEtemon (docs/GAME.md 7.18): the partner evolved and set to --stats, nothing poked
           but --heal. Prints MEASURE lines and judges nothing.

    The service spike (Task 2; dw_market.c answers it). Since Task 5 it runs in the back room (row 251), MetalEtemon
    recruited (trigger 631 set), whose talk is the spike talk:
    spike                 the partner (the card's Rookie) talks to him: a choice box shows the first page of next-level
                          names (pstats 95.., read back from the text buffer against DIGIMON_DATA; a screenshot too);
                          picking the first ends the talk and the evolution plays: the partner becomes it, with the stats
                          of EVL_applyEvolution's formula against EVOLUTION_STATS_GAINS[target], HAS_USED_EVOITEM 0, and
                          control back on the row with MetalEtemon's model loaded.
    ultimate_tamer_level  spike, then the Champion buys an Ultimate: Tamer level +1 exactly (chance 100), lifetime +96 h.
    aged_champion         spike, then the Champion at evoTimer 150 failing every natural requirement buys an Ultimate:
                          the bought species starts (partner state 13) within 10 frames of the script ending.
    evofix_off            HAS_USED_EVOITEM set as an evolution item leaves it, then the purchase: it gets its gains; then
                          an evolution started as natural evolution starts it gets its gains too. evo-item-fix is unticked
                          (stock and --roster; on --dw15 it does not exist, dw15 makes its own write).
    largest_targets       the largest-MMD species of each level 2..5 (build/tables/species.csv, ids below the stock
                          bound) bought in turn through the hand-over (pstat 98, 92 = 3): each scene completes and every
                          model stays loaded; logs the heap.
    --roster also ticks the Expanded Roster. --dw15 runs on Digimon World 1.5 (cards in dw15/): the staged manifest is
    then a scratch edition, so only the assets are compared with the package.

    The route (Task 3), on a fresh sandbox card:
    walk   warp to the hideout's host (GCAN07) and walk through the rock fall. On each of BMHD1..BMHD4: the row is
           CURRENT_SCREEN, the game runs on its served MAP and TFS, the tamer arrived at spawn 0; walk three floor spots,
           then take the forward strip. From BMHD4 walk back through every screen to the host, landing at each previous
           screen's spawn 2 and at the host's return spawn. Then warp to the back room's host (ROOM07), walk through its
           door onto BMBR1 (the same checks) and back out to its return spawn. --wide does it at 21:9 with each screen's
           edges checked against its backdrop (Field.slivers).
    saves  Save Anywhere on: walk in and save on BMHD1, save on BMHD2..BMBR1. Each card names the host row (ROOM07 for
           the back room), its save exit and its return spawn, and no market row. The back room's card is kept as
           market-inside; then out into ROOM07 and a save there names no market row as the previous screen either.
    off    the market OFF, on the stock game: Continue from market-inside lands on ROOM07 and the player walks.
    At a host the tamer stands three cells from the new strip, so the pad is calibrated there with short steps.

    py -3.12 tools/gen_market.py
    cmake --build build-debug --target psx-runtime      (stages the bundled package)
    py -3.12 -I tools/verify_market.py fights|boss --seed <card dir> [--port N] [--wide]
    py -3.12 -I tools/verify_market.py measure --seed <card dir> [--stats ...] [--heal N]
    py -3.12 -I tools/verify_market.py spike --seed <card dir> [--port N] [--roster] [--dw15]
    py -3.12 -I tools/verify_market.py walk|saves|off --seed <card dir> [--port N] [--wide]

The seed is any card dir whose slot 1 holds a Digimon World file. It writes build/mods/state.toml. Verdicts are
guest-memory reads.
"""
import argparse
import csv
import json
import os
import re
import shutil
import struct
import sys
import time
import tomllib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dwgame import BOX_STATES, Dead, Game, Wedge  # noqa: E402
from field_drive import (Field, IS_SCRIPT_PAUSED, PARTNER, PSTAT_BASE, ACTIVE_INSTRUCTION, TAMER, UP, RIGHT, DOWN,  # noqa: E402
                         LEFT, PREVIOUS_SCREEN, PARTNER_LIVES, MONEY)
from gen_qol_mods import BUGFIXES  # noqa: E402  Evolution Item Fix's write, to read back
from gen_roster_mod import ARENA, OFF_EVO_GAINS  # noqa: E402

PACKAGE, FEATURE = "dw.newmaps.market", "market"
PKG = lambda pid, fid: '\n[[package]]\nid = "%s"\nversion = "1.0.0"\n\n[[feature]]\npackage_id = "%s"\nid = "%s"\nenabled = true\n' \
    % (pid, pid, fid)
MAPHEAD_SCRIPT_PTR, SCRIPT_OFFSET_PTR = 0x80134FAC, 0x80134FB0   # the buffers boot read MAPHEAD and DG's table into
TABLE_GAP = 0x61A8                                               # MAPHEAD's buffer: the table follows it
SPIKE = ("spike", "ultimate_tamer_level", "aged_champion", "evofix_off", "largest_targets")
ROUTE = ("walk", "saves", "off", "fights", "boss", "measure")
SEQ_FONT, SEQ_TRACK, PREDEFINED = 0x80134D96, 0x80134D98, 0x80134E84   # CURRENT_SEQ_FONT, _TRACK (i16); IS_PREDEFINED_BATTLE
MAP_SCRIPT_BUFFER = 0x801B9ED8              # the screen's DG script, 0x4000 B (docs/GAME.md 4.1)
TEXT_LINES = (0x801BE174, 0x540)            # TEXTBOX_LINES_BUFFER: the boxes' rows, 64 B each
GAINS = {"stock": 0x8012B2D0, "roster": ARENA + OFF_EVO_GAINS, "dw15": 0x8008BA20}   # EVOLUTION_STATS_GAINS, 14 B each
ROSTER_LUI = 0x800E2610                     # dw_roster.c's detect gate: 0x9F00 once its relocation is live
BASE, PARA = 0x801557E0, 0x80138460         # PARTNER_ENTITY's Stats.base (off def speed brain, +0x10 hp, +0x12 mp); PARA
EVOITEM, PARTNER_STATE, TAMER_STATE = 0x80134E52, 0x80134C5B, 0x80134C91
TAMER_LEVEL, SYNC_BIT = TAMER + 0x38, 0x80134E30   # TAMER_ENTITY.tamerLevel; SOME_SCRIPT_SYNC_BIT
EVL_SITE, EVL_STOCK, EVL_FIXED = next(w for i, _n, _d, w in BUGFIXES if i == "evo-item-fix")[0][1:4]
EVL_BRANCH = 0x10430002                     # beq v0,v1,+2 just before the site: EVL_REL.BIN is resident (verify_bugfixes.py)
STOCK_BOUND = 61                            # dw_market.c's stock rule: ids below the shortest partner table
SPECIES_CSV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "tables", "species.csv")


class Stop(Exception):
    pass


def wide(text):
    """dialog_text's encoding of plain text (fullwidth Shift-JIS), without numpy."""
    return text.translate({32: 0x3000, 46: 0x3002, **{c: c + 0xFEE0 for c in range(33, 127) if c != 46}}).encode("shift_jis")


class Spike:
    """The service spike's cases (plan Task 2). Each step checks through `check`, which stops the case on a FAIL."""

    def __init__(self, a, g, f, check, shot, spec, heap, vec, assets):
        self.a, self.g, self.f, self.check, self.shot, self.spec, self.heap, self.vec = a, g, f, check, shot, spec, heap, vec
        self.assets = assets
        self.boss = spec["cast"][0]
        self.setup = "dw15" if a.dw15 else "roster" if self.u16(ROSTER_LUI) == 0x9F00 else "stock"
        check(self.setup == ("dw15" if a.dw15 else "roster" if a.roster else "stock"),
              "the running setup is %s (gains table %#x)" % (self.setup, GAINS[self.setup]))

    # ---- memory
    def u16(self, addr):
        return struct.unpack("<H", self.g.d.read(addr, 2))[0]

    def i16(self, addr):
        return struct.unpack("<h", self.g.d.read(addr, 2))[0]

    def poke16(self, addr, v):
        self.g.d.write_bytes(struct.pack("<h", v), addr)

    def u8(self, addr):
        return self.g.d.read(addr, 1)[0]

    def pstat(self, n):
        return self.f.pstat(n)

    def set_pstat(self, n, v):
        self.g.d.write_bytes(bytes([v]), PSTAT_BASE + n)

    def cur(self):
        return self.f.i32(PARTNER)

    def level(self, sp):
        return self.u8(self.f.species + sp * 52 + 29)

    def name(self, sp):
        return self.g.d.read(self.f.species + sp * 52, 20).split(b"\0")[0]

    def stats(self):
        """[hp, mp, off, def, speed, brain]: Stats.base in EvoStatsGains' order."""
        o = struct.unpack("<4h", self.g.d.read(BASE, 8))
        return list(struct.unpack("<2h", self.g.d.read(BASE + 0x10, 4))) + list(o)

    def gains(self, t):
        return struct.unpack("<7h", self.g.d.read(GAINS[self.setup] + 14 * t, 14))

    @staticmethod
    def formula(before, gains):
        """EVL_applyEvolution's gains (src/evl/evl.c:1362-1398): stat >= gain adds gain/10, else (gain + stat)/2 (C
        division: the sums are positive here), then EVL_clampBaseStats (HP, MP 9999, the rest 999)."""
        out = [s + int(g / 10) if s >= g else int((g + s) / 2) for s, g in zip(before, gains[:6])]
        return [min(v, 9999 if i < 2 else 999) for i, v in enumerate(out)]

    def next_level(self, level):
        """dw_market.c's stock rule: DIGIMON_DATA level == `level`, ids 1 .. STOCK_BOUND-1, not the partner."""
        return [s for s in range(1, STOCK_BOUND) if s != self.cur() and self.level(s) == level]

    # ---- driving
    def at_box(self, timeout=30):
        """Through any text box (1A) until a choice box (10) is the active op. False on timeout."""
        g, end = self.g, time.time() + timeout
        while time.time() < end:
            op = self.u8(ACTIVE_INSTRUCTION)
            if op == 0x10 and self.f.i32(IS_SCRIPT_PAUSED) != 1:
                g.advance(40)                             # the rows are typed out first
                return True
            if op == 0x1A:
                g.route("4:cross,20:none")
            else:
                time.sleep(0.2)
        return False

    def open_box(self):
        x, z = self.boss["at"]
        self.f.open_talk(self.vec, (x, 0, z), (x, z - 700))
        ok = self.at_box()
        self.check(ok, "the choice box opens: request 1 answered (pstat 92 = %d, active op %#x)"
                   % (self.pstat(self.spec["req_pstat"]), self.u8(ACTIVE_INSTRUCTION)))

    def rows(self, texts):
        """The first index of `texts` as consecutive 64 B rows of the text buffer, or None."""
        buf = self.g.d.read(*TEXT_LINES)
        for r in range(len(buf) // 64 - len(texts) + 1):
            if all(buf[(r + i) * 64:(r + i + 1) * 64].startswith(t) for i, t in enumerate(texts)):
                return r
        return None

    def pick(self, k):
        """Entry k of the open box: k downs, then confirm without waiting, so the frame the script ends is seen."""
        if k:
            self.g.route(",".join(["4:down,16:none"] * k))
        self.g.route("4:cross,20:none", wait=False)

    def buy(self, k=0, before_confirm=None, timed=False, evl=None):
        """Talk, check the box's page against DIGIMON_DATA, pick entry k; then the evolution. Returns its target."""
        spec, cur = self.spec, self.cur()
        level = self.level(cur)
        self.open_box()
        page = [self.pstat(spec["name_pstat"] + i) for i in range(spec["page"])]
        want = (self.next_level(level + 1) + [0xFF] * spec["page"])[:spec["page"]]
        self.check(self.pstat(93) == 0 and self.pstat(94) == level and page == want,
                   "the box offers the first page at level %d: pstats 93 %d, 94 %d, page %s (want %s)"
                   % (level + 1, self.pstat(93), self.pstat(94), page, want))
        names = [self.name(s) for s in page]
        at = self.rows(names + [wide("Never mind")])
        self.check(at is not None, "the box's rows read %s and Never mind (text buffer row %s)"
                   % ([n.decode("ascii", "replace") for n in names], at))
        print("BOX names %s, rows from %s, screenshot %s" % ([n.decode() for n in names], at, self.shot("box_%d" % level)),
              flush=True)
        target = page[k]
        before = dict(stats=self.stats(), gains=self.gains(target), tamer=struct.unpack("<b", self.g.d.read(TAMER_LEVEL, 1))[0],
                      life=self.i16(PARA + 0x48), cur=cur)
        if before_confirm:
            before_confirm()
        self.pick(k)
        self.evolved(target, timed, evl)
        return target, before

    def evolved(self, target, timed=False, evl=None):
        """The talk ends, the evolution starts (partner state 13), the partner becomes `target`, control comes back on
        the row with every model loaded and the row's own files live. `timed`: state 13 within 10 frames of the script
        ending. `evl`, a list, gets Evolution Item Fix's EVL_REL.BIN word whenever the overlay is resident."""
        g, f, check = self.g, self.f, self.check
        t0, ended, started = time.time(), None, None
        while time.time() < t0 + 30 and started is None:
            fr = g.d.frame()
            snap = g.d.read(PARTNER_STATE, IS_SCRIPT_PAUSED + 4 - PARTNER_STATE)   # one read: both from the same frame
            if ended is None and struct.unpack_from("<i", snap, IS_SCRIPT_PAUSED - PARTNER_STATE)[0] == 1:
                ended = fr
            if snap[0] == 13:
                started = fr
        print("EVOLVE target %d: script ended at frame %s, partner state 13 at %s; EVOLUTION_TARGET %d, HAS_USED_EVOITEM %d, "
              "SOME_SCRIPT_SYNC_BIT %d" % (target, ended, started, g.evolution_target, self.u8(EVOITEM),
                                           self.f.i32(SYNC_BIT)), flush=True)
        check(started is not None and g.evolution_target == target,
              "the evolution to %d starts after the talk (EVOLUTION_TARGET %d)" % (target, g.evolution_target))
        if timed:
            check(ended is not None and started - ended <= 10, "it starts %s frames after the script ended (at most 10)"
                  % (None if ended is None else started - ended))
        done = lambda: self.cur() == target and g.partner_state == 1 and g.tamer_state == 0
        end = time.time() + 120
        while time.time() < end and not done():
            if evl is not None:
                b = struct.unpack("<2I", g.d.read(EVL_SITE - 4, 8))
                if b[0] == EVL_BRANCH:
                    evl.append(b[1])
            if g.tamer_state in BOX_STATES:              # the Tamer level award
                g.route("4:cross,30:none")
            time.sleep(0.3)
        check(done(), "the scene completes: partner %d (want %d), partner state %d, tamer state %d, sync bit %d"
              % (self.cur(), target, g.partner_state, g.tamer_state, self.f.i32(SYNC_BIT)))
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        print("PLACED partner %d at %s, tamer at %s, screenshot %s" % (self.cur(), f.pos(PARTNER), f.pos(TAMER),
                                                                     self.shot("evolved_%d" % target)), flush=True)
        n = f.npc(self.boss["slot"])
        models = {r["species"]: f.model(r["species"]) for r in self.spec["cast"]}
        check(f.screen() == self.spec["row"] and g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1
              and bool(n) and n["on_map"] == 1 and n["type"] == self.boss["species"] and None not in models.values(),
              "control is back on row %d (screen %d) with every model loaded: MetalEtemon %s, models %s"
              % (self.spec["row"], f.screen(), n, models))
        f.loaded_files(self.spec, self.assets, self.spec["name"].lower())
        self.heap("after the evolution to %d" % target)

    def gains_arrived(self, target, before):
        g = before["gains"]
        want = self.formula(before["stats"], g)
        got = self.stats()
        self.check(g[6] == target and got == want, "the stats follow EVL_applyEvolution's formula against gains[%d] %s: "
                   "%s -> %s (want %s)" % (target, list(g), before["stats"], got, want))
        self.check(self.u8(EVOITEM) == 0, "HAS_USED_EVOITEM reads 0")

    # ---- cases
    def run(self):
        getattr(self, self.a.mode)()

    def spike(self):
        self.check(self.level(self.cur()) <= 4, "the partner %d can buy (level %d)" % (self.cur(), self.level(self.cur())))
        target, before = self.buy()
        self.gains_arrived(target, before)
        return target

    def ultimate_tamer_level(self):
        self.spike()
        self.check(self.level(self.cur()) == 4, "the partner %d is a Champion now" % self.cur())
        target, before = self.buy()
        self.gains_arrived(target, before)
        tamer, life = struct.unpack("<b", self.g.d.read(TAMER_LEVEL, 1))[0], self.i16(PARA + 0x48)
        self.check(tamer - before["tamer"] == 1 and life - before["life"] == 96,
                   "Tamer level %d -> %d (+1 expected), lifetime %d -> %d (+96 expected)" % (before["tamer"], tamer,
                                                                                            before["life"], life))
        # now an Ultimate: open answers 1, the talk ends with no box and nothing evolves
        g, f = self.g, self.f
        x, z = self.boss["at"]
        f.open_talk(self.vec, (x, 0, z), (x, z - 700))
        seen, end = False, time.time() + 30
        while time.time() < end and f.i32(IS_SCRIPT_PAUSED) != 1:
            op = self.u8(ACTIVE_INSTRUCTION)
            seen |= op == 0x10
            if op == 0x1A:
                g.route("4:cross,20:none")
            else:
                time.sleep(0.1)
        g.advance(60)
        self.check(not seen and self.pstat(93) == 1 and self.cur() == target and g.partner_state == 1
                   and f.i32(IS_SCRIPT_PAUSED) == 1,
                   "an Ultimate is turned away: open answered %d, box shown %s, partner %d (state %d)"
                   % (self.pstat(93), seen, self.cur(), g.partner_state))

    def aged_champion(self):
        self.spike()
        self.check(self.level(self.cur()) == 4, "the partner %d is a Champion now" % self.cur())
        # every natural requirement failed: stats, weight and care mistakes far off, then evoTimer past 144
        self.g.d.write_bytes(struct.pack("<4h", 1, 1, 1, 1), BASE)
        self.g.d.write_bytes(struct.pack("<2h", 10, 10), BASE + 0x10)
        self.poke16(PARA + 0x42, 99)
        self.poke16(PARA + 0x52, 99)
        self.poke16(PARA + 0x56, 150)
        champ = self.cur()
        self.g.advance(120)
        self.check(self.cur() == champ and self.g.partner_state == 1 and self.i16(PARA + 0x56) >= 144,
                   "at evoTimer %d the Champion %d evolves on its own into nothing (partner state %d)"
                   % (self.i16(PARA + 0x56), self.cur(), self.g.partner_state))
        target, before = self.buy(timed=True)
        self.gains_arrived(target, before)

    def evofix_off(self):
        self.check(self.level(self.cur()) <= 4, "the partner %d can buy" % self.cur())
        print("EVOFIX evo-item-fix %s" % ("is 1.5's own write (dw15)" if self.a.dw15 else "unticked"), flush=True)
        evl = []
        target, before = self.buy(before_confirm=lambda: self.g.d.write_bytes(b"\x01", EVOITEM), evl=evl)
        want = EVL_FIXED if self.a.dw15 else EVL_STOCK          # 1.5 makes the fix's write itself
        self.check(bool(evl) and set(evl) == {want}, "EVL_REL.BIN %#x held %s while resident (%s expected): the fix is %s"
                   % (EVL_SITE, sorted({"%08X" % w for w in evl}), "%08X" % want, "on (1.5)" if self.a.dw15 else "off"))
        self.gains_arrived(target, before)
        # then an evolution started the way natural evolution starts it (tickConditions' tail), into an Ultimate
        nxt = self.next_level(self.level(self.cur()) + 1)[0]
        before = dict(stats=self.stats(), gains=self.gains(nxt))
        for field, value in (("script_sync_bit", 1), ("evolution_target", nxt)):
            self.g.set(field, value)
        self.g.set_atomic(("tamer_state", 6), ("tamer_substate", 0))
        self.g.set_atomic(("partner_state", 13), ("partner_sub_state", 0))
        self.evolved(nxt)
        self.gains_arrived(nxt, before)

    def largest_targets(self):
        rows = list(csv.DictReader(open(SPECIES_CSV)))
        mmd = {int(r["id"]): int(r["mmd_bytes"]) for r in rows}
        for level in (2, 3, 4, 5):
            ids = [s for s in range(1, STOCK_BOUND) if self.level(s) == level]
            t = max(ids, key=lambda s: mmd[s])
            print("LARGEST level %d: %d (%s, %d B of MMD)" % (level, t, self.name(t).decode(), mmd[t]), flush=True)
            self.set_pstat(self.spec["pick_pstat"], t)
            self.set_pstat(self.spec["req_pstat"], 3)
            self.evolved(t)


class Route:
    """The route's modes (plan Task 3): walk, saves, off. Steps check through `check`, which stops the mode on a FAIL."""

    def __init__(self, a, g, f, check, shot, spec, out, cards, card_dir, src, inc, overlays):
        self.a, self.g, self.f, self.check, self.shot, self.spec = a, g, f, check, shot, spec
        self.out, self.cards, self.card_dir, self.src, self.inc, self.overlays = out, cards, card_dir, src, inc, overlays
        self.host, self.town, self.screens = spec["host"], spec["town"], spec["screens"]
        self.rows = {sc["row"] for sc in self.screens}
        self.vec = {}

    def run(self):
        getattr(self, self.a.mode)()

    def pos(self):
        return self.f.pos(TAMER)

    def arrived(self, row, at, what):
        f, g = self.f, self.g
        ok = f.wait_for(lambda: f.screen() == row and g.tamer_state == 0, 120)
        g.advance(20)
        p = self.pos()
        self.check(ok and p is not None and (p[0], p[2]) == (at[0], at[2]), "%s: on map %d at %s (now %s)" % (what, row, at, p))

    def settled_on(self, row):
        f, g = self.f, self.g
        ok = f.wait_for(lambda: f.screen() == row and g.tamer_state == 0, 120)
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        g.advance(120)                                 # the field menu takes input once the arrival has settled
        self.check(ok, "on map %d, in control" % row)

    def short_calibrate(self):
        """Field.calibrate's pad -> world (dx, dz), from 9-frame steps scaled to its 21: at a host the new strip is three
        cells off, and Field.calibrate's 0.35 s steps would walk onto it."""
        vec = {}
        for d in (RIGHT, LEFT, UP, DOWN):
            p = self.pos()
            self.f.walk(d, 0.15)
            time.sleep(0.15)
            q = self.pos()
            vec[d] = ((q[0] - p[0]) * 21 / 9, (q[2] - p[2]) * 21 / 9)
        return vec

    def leave(self, target, row_to, what, vec=None):
        f, g = self.f, self.g
        ok = f.go(tuple(target), lambda: f.screen() == row_to or g.tamer_state == 5, vec=vec or self.vec)
        self.check(ok and f.wait_for(lambda: f.screen() == row_to and g.tamer_state == 0, 120),
                   "%s: walked onto map %d" % (what, row_to))

    def through(self, who, row_to):
        """From a host's return spawn onto its new strip, the pad calibrated there with short steps."""
        self.arrived(who["row"], who["spawn"], "the return spawn on %s" % who["file"])
        self.leave(who["strip"], row_to, "through the new way on %s" % who["file"], self.short_calibrate())

    def files(self, sc):
        """The game runs on this screen's served files: the .inc rows match the package, and memory holds them."""
        for ext in ("MAP", "TFS"):
            name = "assets/%s.%s" % (sc["name"].lower(), ext.lower())
            lba, size = self.inc.get((sc["name"], ext), (None, None))
            self.check(lba is not None and self.overlays.get(name) == lba * 2048
                       and os.path.getsize(os.path.join(self.src, name)) == size,
                       "%s.%s is served from LBA %s, %s bytes, as the package lays it out" % (sc["name"], ext, lba, size))
        self.f.loaded_files(sc, os.path.join(self.src, "assets"), sc["name"].lower())

    def screen_checks(self, sc):
        """Arrived at spawn 0: the files, the backdrop (or the 21:9 edges), the three floor spots."""
        f = self.f
        self.arrived(sc["row"], sc["spawn"][0], "%s, walking in" % sc["name"])
        self.files(sc)
        if self.a.wide:
            self.g.advance(60)
            f.slivers("wide_" + sc["name"], sc["backdrop"], sc["name"])
        else:
            self.shot(sc["name"])
        if not self.vec:                               # one camera for all five screens
            self.vec.update(f.calibrate())
        for t in sc["walk"]:
            self.check(f.go(tuple(t), lambda: f.near(*t), limit=60, vec=self.vec) and f.screen() == sc["row"],
                       "%s: walked to %s (at %s)" % (sc["name"], t, self.pos()))

    def walk(self):
        g, f, scs = self.g, self.f, self.screens
        for sc in scs:
            self.check(g.map_record(sc["row"])["file"] == sc["name"], "row %d holds %s" % (sc["row"], sc["name"]))
        g.warp(self.host["row"], self.host["exit"])
        self.through(self.host, scs[0]["row"])
        hideout = scs[:4]
        for i, sc in enumerate(hideout):
            self.screen_checks(sc)
            if sc["strip_fwd"]:
                self.leave(sc["strip_fwd"], hideout[i + 1]["row"], "%s, the forward strip" % sc["name"])
        for i in range(len(hideout) - 1, -1, -1):      # and all the way back
            sc = hideout[i]
            at = sc["spawn"][0]
            f.go((at[0], at[2]), lambda: f.near(at[0], at[2]), limit=60, vec=self.vec)
            row_to = hideout[i - 1]["row"] if i else self.host["row"]
            self.leave(sc["strip_back"], row_to, "%s, the strip back" % sc["name"])
            if i:
                self.arrived(row_to, hideout[i - 1]["spawn"][2], "%s, walking back" % hideout[i - 1]["name"])
            else:
                self.arrived(row_to, self.host["spawn"], "out at the rock fall on %s" % self.host["file"])
        shot_out = self.shot("out")
        print("SHOT out at the host: %s" % shot_out, flush=True)
        room = scs[4]
        g.warp(self.town["row"], self.town["exit"])
        self.through(self.town, room["row"])
        self.screen_checks(room)
        self.leave(room["strip_back"], self.town["row"], "%s, the way back" % room["name"])
        self.arrived(self.town["row"], self.town["spawn"], "out at the door on %s" % self.town["file"])
        self.shot("town")

    def save(self, what, who):
        """Save Anywhere here; the card must name `who`'s row, save exit and return spawn, and no market row."""
        def judge(s0, main_state, at):
            market = any(s0[i] in self.rows for i in (0x49A, 0x49B)) or \
                any(s0[i] in self.rows for i in range(0x24, 0x24 + 0x190, 4))
            self.check(main_state == 1 and s0[0x49A] == who["row"] and s0[0x49C] == who["save_exit"] and not market,
                       "%s: card names map %d exit %d (before: map %d exit %d), no market row"
                       % (what, s0[0x49A], s0[0x49C], s0[0x49B], s0[0x49D]))
            self.check(tuple(at) == tuple(who["spawn"][:3]), "%s: card position %s is %s's return spawn"
                       % (what, tuple(at), who["file"]))
        self.f.save_here(self.card_dir, self.out, judge)

    def saves(self):
        g, f, scs = self.g, self.f, self.screens
        g.warp(self.host["row"], self.host["exit"])
        self.through(self.host, scs[0]["row"])
        for i, sc in enumerate(scs):
            if i:
                g.warp(sc["row"], 0)                   # the walk test covers the way through
            self.settled_on(sc["row"])
            self.save("saved inside %s" % sc["name"], self.town if i == 4 else self.host)
            self.check(f.screen() == sc["row"], "%s: play stays on map %d after the save" % (sc["name"], sc["row"]))
        f.keep_card("market-inside", self.cards, self.out)
        room = scs[4]                                  # out through the door: the live previous screen is row 251
        self.vec.update(f.calibrate())
        self.leave(room["strip_back"], self.town["row"], "%s, the way back" % room["name"])
        self.settled_on(self.town["row"])
        live = g.d.read(PREVIOUS_SCREEN, 1)[0]
        self.check(live == room["row"], "next door, the live game names the back room: previous screen %d" % live)
        self.save("saved out in %s" % self.town["file"], self.town)

    def off(self):
        f, g = self.f, self.g
        saved = json.load(open(os.path.join(self.out, "saved_pos_market-inside.json")))
        p = self.pos()
        self.shot("off")
        self.check(g.map_record(self.screens[4]["row"])["file"] == "", "the market is off: row %d is empty"
                   % self.screens[4]["row"])
        self.check(f.screen() == self.town["row"], "Continue lands on the stock map %d" % self.town["row"])
        self.check(p is not None and abs(p[0] - saved[0]) < 60 and abs(p[2] - saved[2]) < 60,
                   "at the saved position %s (now %s)" % (saved, p))
        vec = self.short_calibrate()
        wall = self.town["strip"][0] - self.town["spawn"][0]       # toward the door: a stock wall now
        f.walk(max(vec, key=lambda d: vec[d][0] * wall), 2)
        q = self.pos()
        self.check(f.screen() == self.town["row"] and f.gstate() == 0 and q is not None and (q[0], q[2]) != (p[0], p[2]),
                   "the player walks, on the stock map (now %s)" % (q,))
        f0 = g.d.frame()
        time.sleep(2)
        self.check(g.d.frame() > f0 + 60, "game running")

    # ---- the fights (Task 5)
    def placed(self, i):
        """Screen i's records its row section places now: those behind trigger 631 as the trigger stands."""
        return [r for r in self.screens[i].get("cast", []) if r.get("when") is None or self.f.trigger(r["when"][0]) == r["when"][1]]

    def heap(self, when):
        blocks = self.f.free_blocks()
        print("HEAP %s: free %d B in %d blocks, largest %d B" % (when, sum(blocks), len(blocks), max(blocks, default=0)),
              flush=True)

    def models_loaded(self, i):
        """Every record screen i places is on the map, at home, with its model in an NPC model slot; the others are not."""
        f, sc = self.f, self.screens[i]
        on = self.placed(i)
        for r in on:
            n = f.npc(r["slot"])
            self.check(bool(n) and n["on_map"] == 1 and n["type"] == r["species"] and n["script"] == r["script"]
                       and n["pos"] is not None and (n["pos"][0], n["pos"][2]) == tuple(r["at"])
                       and f.model(r["species"]) in (0, 1, 2, 3),
                       "models_loaded: %s slot %d, the %d (%s), placed %s, model k %s"
                       % (sc["name"], r["slot"], r["species"], r["role"], n, f.model(r["species"])))
        for r in sc.get("cast", []):
            if r not in on:
                self.check(f.npc(r["slot"]) is None and r["species"] not in {m["species"] for m in on}
                           and f.model(r["species"]) is None, "models_loaded: %s does not place slot %d, the %d (%s, "
                           "model k %s)" % (sc["name"], r["slot"], r["species"], f.npc(r["slot"]), f.model(r["species"])))
        self.heap("on %s with %s" % (sc["name"], [r["species"] for r in on]))

    def come_in(self, i):
        """Onto screen i walking forward: from the host for BMHD1, else from the screen before's forward strip, so a
        flee lands where it came from."""
        g, scs = self.g, self.screens
        if i == 0:
            g.warp(self.host["row"], self.host["exit"])
            self.through(self.host, scs[0]["row"])
        else:
            g.warp(scs[i - 1]["row"], 2)
            self.settled_on(scs[i - 1]["row"])
            self.leave(scs[i - 1]["strip_fwd"], scs[i]["row"], "%s, the forward strip" % scs[i - 1]["name"])
        self.arrived(scs[i]["row"], scs[i]["spawn"][0], "%s, walking in" % scs[i]["name"])
        self.settled_on(scs[i]["row"])

    def talk(self, i, r):
        """Up to fighter r from below and confirm (Field.talk: standing there starts nothing, Run is offered): the fight
        is exactly its group."""
        x, z = r["at"]
        self.f.talk(self.vec, (x, 0, z), (x, z - 700))
        group = [m for m in self.placed(i) if m["role"] == r["role"] and m["group"] == r["group"]] \
            if r["role"] == "regular" else [r]
        got = self.f.enemies()
        self.check(sorted(got) == sorted(m["slot"] for m in group), "%s: the fight is slots %s (its group: slots %s)"
                   % (self.screens[i]["name"], got, [m["slot"] for m in group]))
        return group

    def back_at(self, i, what):
        """A flee from screen i lands where the tamer came from (the screen before's spawn 2, the host's return spawn
        for BMHD1), with the predefined fight cleared."""
        row, at = (self.host["row"], self.host["spawn"]) if i == 0 else (self.screens[i - 1]["row"], self.screens[i - 1]["spawn"][2])
        self.f.flee(row, (at[0], at[2]))
        self.check(self.f.pstat(0xFA) == 0, "flee_clears_predefined: %s, pstat 0xFA reads %d on map %d"
                   % (what, self.f.pstat(0xFA), row))
        self.settled_on(row)

    def lose(self, i):
        self.g.d.write_bytes(bytes([3]), PARTNER_LIVES)    # a loss costs a life; the last one would end in death
        self.f.lose(self.screens[i]["row"])

    def fights(self):
        g, f, scs = self.g, self.f, self.screens
        for i, sc in enumerate(scs):
            g.warp(sc["row"], 0)
            self.settled_on(sc["row"])
            if not self.vec:
                self.vec.update(f.calibrate())
            self.models_loaded(i)
        pair = [r for r in self.placed(1) if r["role"] == "regular" and r["group"] == 1]
        self.check(len(pair) == 2, "BMHD2 has a regular pair: %s" % [r["slot"] for r in pair])
        self.come_in(1)
        self.talk(1, pair[0])
        f.win_group([m["slot"] for m in pair], sum(m["bits"] for m in pair), scs[1]["row"])
        self.leave(scs[1]["strip_back"], scs[0]["row"], "BMHD2, the strip back")
        self.arrived(scs[0]["row"], scs[0]["spawn"][2], "BMHD1, walking back")
        self.settled_on(scs[0]["row"])
        self.leave(scs[0]["strip_fwd"], scs[1]["row"], "BMHD1, the forward strip")
        self.settled_on(scs[1]["row"])
        for m in pair:
            n = f.npc(m["slot"])
            self.check(bool(n) and n["on_map"] == 1 and n["hp"] == m["hp"], "BMHD2: the pair is back after walking out "
                       "and in (slot %d: %s)" % (m["slot"], n))
        self.talk(1, pair[0])
        self.back_at(1, "BMHD2's pair")
        self.leave(scs[0]["strip_fwd"], scs[1]["row"], "BMHD1, back to BMHD2")
        self.settled_on(scs[1]["row"])
        self.talk(1, pair[0])
        self.lose(1)
        self.come_in(0)                                # BMHD1's flee goes back to the stock host
        self.talk(0, [r for r in self.placed(0) if r["role"] == "regular"][0])
        self.back_at(0, "BMHD1's pair, onto %s" % self.host["file"])

    def boss(self):
        g, f, scs, spec = self.g, self.f, self.screens, self.spec
        # what proof mode checked: where boot put MAPHEAD and DG's table, and what the table's tail holds
        mh, tab = struct.unpack("<2I", g.d.read(MAPHEAD_SCRIPT_PTR, 8))
        self.check(tab - mh == TABLE_GAP, "SCRIPT_OFFSET_TABLE (%#x) sits right after MAPHEAD's buffer (%#x)" % (tab, mh))
        want = bytes.fromhex(spec["sections"])
        self.check(g.d.read(mh + spec["section_base"], len(want)) == want,
                   "the table's tail holds the row sections at MAPHEAD offset %#x" % spec["section_base"])
        ptrs = g.d.read(mh + 2, 0x464)
        at = next(struct.unpack_from("<H", ptrs, p + 2)[0] for p in range(0, len(ptrs), 4)
                  if struct.unpack_from("<H", ptrs, p)[0] == spec["row"])
        self.check(at == spec["section_at"], "row %d's MAPHEAD pointer names %#x (%#x)" % (spec["row"], spec["section_at"], at))
        haul, sc = spec.get("haul", dict(items=[], trigger=631)), scs[3]
        r = next(m for m in sc.get("cast", spec["cast"]) if m["role"] == "boss")
        g.warp(scs[0]["row"], 0)
        self.settled_on(scs[0]["row"])
        self.vec.update(f.calibrate())
        self.come_in(3)
        self.files(sc)
        self.models_loaded(3)
        g.d.write_bytes(struct.pack("<i", 5000), MONEY)   # well inside the purse cap, whatever the card held
        size = f.bag()[90]
        self.check(size > len(haul["items"]) and not f.trigger(haul["trigger"]), "a fresh card: bag size %d, trigger %d "
                   "clear" % (size, haul["trigger"]))
        self.talk(3, r)
        h = lambda addr: struct.unpack("<h", g.d.read(addr, 2))[0]
        print("MUSIC in the boss fight: font %#x track %d, predefined %d" % (h(SEQ_FONT), h(SEQ_TRACK),
                                                                            g.d.read(PREDEFINED, 1)[0]), flush=True)
        self.check((h(SEQ_FONT), h(SEQ_TRACK)) == (0x21, 0) and g.d.read(PREDEFINED, 1)[0] == 1,
                   "the boss fight is predefined and plays battle font 0x21 track 0 (stock's scripted-fight track)")
        self.back_at(3, "MetalEtemon")
        self.leave(scs[2]["strip_fwd"], sc["row"], "BMHD3, back to BMHD4")
        self.settled_on(sc["row"])
        self.check(bool(haul["items"]), "spec.json names the haul: %s" % haul)
        items = {t for t, _ in haul["items"]}
        fillers = [(t, 1) for t in range(128) if t not in items][:size - len(items) + 1]
        counts = lambda b: {t: n for t, n in zip(b[:30], b[30:60]) if t != 0xFF}

        def win(bag, paid):
            """Back in from BMHD3, the bag set to `bag`, a win that pays `paid` bits in all: the bag before and after."""
            self.come_in(3)
            f.set_bag(bag)
            before = f.bag()
            self.talk(3, r)
            f.win_group([r["slot"]], paid, sc["row"])
            return before, f.bag()

        before, after = win(fillers, r["bits"])             # a slot short: the last give fails, his battle bits only
        self.check(after == before and not f.trigger(haul["trigger"]), "haul_bag_full: %d free slots for %d kinds, the win "
                   "leaves the bag as it was (%s) and trigger %d clear" % (size - len(fillers), len(items),
                                                                          "same" if after == before else counts(after),
                                                                          haul["trigger"]))
        self.leave(sc["strip_back"], scs[2]["row"], "BMHD4, the strip back")
        self.settled_on(scs[2]["row"])
        self.leave(scs[2]["strip_fwd"], sc["row"], "BMHD3, the forward strip")
        self.settled_on(sc["row"])
        n = f.npc(r["slot"])
        self.check(bool(n) and n["on_map"] == 1 and n["type"] == r["species"], "haul_bag_full: MetalEtemon is back on "
                   "row %d after walking out and in (%s)" % (sc["row"], n))
        before, after = win(fillers[:-1], r["bits"] + haul["bits"])
        want = dict(counts(before))
        for t, k in haul["items"]:
            want[t] = want.get(t, 0) + k
        self.check(counts(after) == want and f.trigger(haul["trigger"]), "the slots freed, a win: the bag gained %s "
                   "(now %s), trigger %d set" % (haul["items"], counts(after), haul["trigger"]))
        self.check(wide(haul["exit"]) in g.d.read(MAP_SCRIPT_BUFFER, 0x4000), "his exit line %r is in the script BMHD4 "
                   "ran" % haul["exit"])
        self.leave(sc["strip_back"], scs[2]["row"], "BMHD4, the strip back")
        self.settled_on(scs[2]["row"])
        self.leave(scs[2]["strip_fwd"], sc["row"], "BMHD3, the forward strip")
        self.settled_on(sc["row"])
        self.models_loaded(3)                              # 631 set: no MetalEtemon, his model not loaded
        self.shot("recruited_bmhd4")
        room = scs[4]
        g.warp(self.town["row"], self.town["exit"])
        self.through(self.town, room["row"])
        self.arrived(room["row"], room["spawn"][0], "%s, walking in" % room["name"])
        self.settled_on(room["row"])
        self.models_loaded(4)
        self.check([m["species"] for m in self.placed(4)] == [r["species"]], "the back room shows MetalEtemon alone: %s"
                   % [m["species"] for m in self.placed(4)])
        self.shot("recruited_bmbr1")

    def measure(self):
        sc = self.screens[3]
        r = next(m for m in sc["cast"] if m["role"] == "boss")

        def enter():
            self.g.warp(sc["row"], 0)
            self.settled_on(sc["row"])
            self.vec.update(self.f.calibrate())
            x, z = r["at"]
            self.f.talk(self.vec, (x, 0, z), (x, z - 700))
        self.f.measure(self.a.stats, self.a.heal, r["record"], r["slot"], (self.host["row"], self.host["exit"]), enter)


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=SPIKE + ROUTE)
    ap.add_argument("--wide", action="store_true", help="walk: at 21:9, with each screen's edges checked")
    ap.add_argument("--stats", default="5500,5000,600,600,450,450", help="measure: partner HP, MP, off, def, speed, brains")
    ap.add_argument("--heal", type=int, default=3, help="measure: stand-in for N recovery items, +5000 HP each below 2500")
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster ticked too")
    ap.add_argument("--dw15", action="store_true", help="on Digimon World 1.5 (a scratch edition staged)")
    ap.add_argument("--build", default=os.path.join(root, "build-debug"))
    ap.add_argument("--port", type=int, default=4460)
    ap.add_argument("--seed", default=os.path.join(root, "saves"))
    a = ap.parse_args()
    out = os.path.join(a.build, "newmap_market")
    cards = os.path.join(out, "cards")
    card_dir = os.path.join(cards, "dw15") if a.dw15 else cards
    os.makedirs(out, exist_ok=True)
    src = os.path.join(root, "mods", "preloaded", "packages", PACKAGE, "1.0.0")
    pkg = os.path.join(a.build, "mods", "bundled", PACKAGE, "1.0.0")
    tags = "".join(" --" + t for t in ("roster", "dw15", "wide") if getattr(a, t))
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
            raise Stop(msg)                            # each step stands on the last

    def result():
        print("RESULT market %s%s: %s" % (a.mode, tags, "FAIL %s" % fails if fails else "PASS"), flush=True)
        return 1 if fails else 0

    try:
        check(os.path.exists(os.path.join(pkg, "manifest.toml")), "the market package is staged in %s" % pkg)
        staged = (["manifest.toml"] if not a.dw15 else []) + \
            [os.path.join("assets", n) for n in os.listdir(os.path.join(src, "assets"))]
        stale = [n for n in staged if not os.path.exists(os.path.join(pkg, n))
                 or open(os.path.join(src, n), "rb").read() != open(os.path.join(pkg, n), "rb").read()]
        check(not stale, "the staged package is what gen_market.py wrote (stale: %s)" % stale)
        spec = json.load(open(os.path.join(a.build, "newmap", "market", "spec.json")))
        if a.mode in ROUTE:
            check(all(k in spec for k in ("host", "town", "screens")), "spec.json has the route (host, town, screens)")
    except Stop:
        return result()
    inc = {(n, ext): (int(lba), int(size)) for n, ext, lba, size in
           re.findall(r'\{"(\w+)\.(MAP|TFS)", (\d+), (\d+)\}', open(os.path.join(root, "dw_market_files.inc")).read())}
    overlays = {o["file"]: o["offset"] for o in tomllib.load(open(os.path.join(src, "manifest.toml"), "rb"))["overlay"]}
    shutil.rmtree(cards, ignore_errors=True)
    if a.mode == "off":                                # a copy of the card the back room's save left
        shutil.copytree(os.path.join(out, "cards_market-inside"), cards)
    else:
        os.makedirs(card_dir)
        for name in ("card1.mcd", "card2.mcd"):
            if os.path.exists(os.path.join(a.seed, name)):
                shutil.copy(os.path.join(a.seed, name), card_dir)
    if not os.path.exists(os.path.join(card_dir, "card1.mcd")):
        print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
        return 2
    evofix_off = a.mode == "evofix_off" and not a.dw15
    with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
        fh.write("format_version = 2\n" + ("" if a.mode == "off" else PKG(PACKAGE, FEATURE))
                 + (PKG("dw.vanilla.roster", "roster") if a.roster else "") + (PKG("dw.1_5", "dw15") if a.dw15 else "")
                 + (PKG("dw.vanilla.qol", "evo-item-fix").replace("enabled = true", "enabled = false") if evofix_off else "")
                 + (PKG("dw.vanilla.qol", "save-anywhere") if a.mode == "saves" else "")
                 + (PKG("psx.enhancement.widescreen", "widescreen") + '[feature.values]\naspect = "21:9"\n' if a.wide else ""))

    g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port,
                    memcard_dir=cards, extra_args=["--headless-opengl"], log_path=os.path.join(out, "%s.log" % a.mode))
    shot = lambda n: (g.artifact_shot(os.path.join(out, "%s_%s.png" % (a.mode, n))),
                      os.path.join(out, "%s_%s.png" % (a.mode, n)))[1]
    f = Field(g, check, shot, a.dw15)
    room = spec["screens"][4]

    def heap(when):
        blocks = f.free_blocks()
        print("HEAP %s: free %d B in %d blocks, largest %d B; partner species %d"
              % (when, sum(blocks), len(blocks), max(blocks, default=0), f.i32(PARTNER)), flush=True)

    try:
        f.enter()
        g.settle(timeout_frames=1800)
        if a.mode in ROUTE:
            Route(a, g, f, check, shot, spec, out, cards, card_dir, src, inc, overlays).run()
            raise Stop("done")
        # the spike: in the back room with MetalEtemon recruited, his talk the spike talk
        f.set_trigger(spec["haul"]["trigger"])
        boss = next(r for r in room["cast"] if r["when"] == [spec["haul"]["trigger"], True])
        check(g.map_record(room["row"])["file"] == room["name"], "row %d holds %s (is %s enabled?)"
              % (room["row"], room["name"], PACKAGE))
        try:
            g.warp(room["row"], 0)
        except (Dead, Wedge) as e:
            check(False, "the warp to row %d completed (%s)" % (room["row"], e))
        check(f.wait_for(lambda: f.screen() == room["row"] and g.tamer_state == 0, 120), "on row %d (CURRENT_SCREEN %d)"
              % (room["row"], f.screen()))
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        g.advance(120)
        shot("arrived")
        f.loaded_files(room, os.path.join(src, "assets"), room["name"].lower())
        n = f.npc(boss["slot"])
        check(bool(n) and n["on_map"] == 1 and n["type"] == boss["species"] and f.model(boss["species"]) is not None,
              "slot %d, MetalEtemon: placed %s, model k %s" % (boss["slot"], n, f.model(boss["species"])))
        heap("on row %d, MetalEtemon recruited" % room["row"])
        sspec = dict(spec, row=room["row"], name=room["name"], cast=[boss], **({"fg": room["fg"]} if "fg" in room else {}))
        Spike(a, g, f, check, shot, sspec, heap, f.calibrate(), os.path.join(src, "assets")).run()
    except Stop:
        pass
    except (Dead, Wedge, AssertionError, RuntimeError) as e:
        fails.append("%s: %s" % (type(e).__name__, e))
        print("FAIL %s: %s" % (type(e).__name__, e), flush=True)
    finally:
        g.shutdown()
    return result()


if __name__ == "__main__":
    sys.exit(main())
