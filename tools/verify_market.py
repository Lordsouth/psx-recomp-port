#!/usr/bin/env python3
"""Does the Black Market (tools/gen_market.py) load, fight and sell? Plan Tasks 1 and 2.

    proof  fresh sandbox card. After boot: MAPHEAD's buffer and SCRIPT_OFFSET_TABLE are 0x61A8 apart, the table's tail
           holds the row sections at MAPHEAD offset 0x65A8, and row 250's pointer names it. Warp to row 250 (BMHD4): it
           is CURRENT_SCREEN and the game runs on the served MAP and TFS; every placed record is on the map with its
           model loaded and its bones allocated. Logs malloc3's free heap. Confirm by MetalEtemon starts a fight with
           him alone; won (HP poked), back on row 250 in control. Since Task 2 his talk is the spike talk, so the fight
           step fails until Task 5 gives him his fight back; everything before it still checks the screen.
           --rung N must be the rung the staged package was built with (gen_market.py --proof N, then rebuild).
           --roster also ticks the Expanded Roster. --dw15 runs on Digimon World 1.5 (cards in dw15/): the staged
           manifest is then a scratch edition, so only the assets are compared with the package.

    The service spike (Task 2; MetalEtemon's talk is the spike talk, dw_market.c answers it), on row 250 with the cast:
    spike                 the partner (the card's Rookie) talks to him: a choice box shows the first page of next-level
                          names (pstats 95.., read back from the text buffer against DIGIMON_DATA; a screenshot too);
                          picking the first ends the talk and the evolution plays: the partner becomes it, with the stats
                          of EVL_applyEvolution's formula against EVOLUTION_STATS_GAINS[target], HAS_USED_EVOITEM 0, and
                          control back on row 250 with MetalEtemon's model loaded.
    ultimate_tamer_level  spike, then the Champion buys an Ultimate: Tamer level +1 exactly (chance 100), lifetime +96 h.
    aged_champion         spike, then the Champion at evoTimer 150 failing every natural requirement buys an Ultimate:
                          the bought species starts (partner state 13) within 10 frames of the script ending.
    evofix_off            HAS_USED_EVOITEM set as an evolution item leaves it, then the purchase: it gets its gains; then
                          an evolution started as natural evolution starts it gets its gains too. evo-item-fix is unticked
                          (stock and --roster; on --dw15 it does not exist, dw15 makes its own write).
    largest_targets       the largest-MMD species of each level 2..5 (build/tables/species.csv, ids below the stock
                          bound) bought in turn through the hand-over (pstat 98, 92 = 3): each scene completes and every
                          model stays loaded; logs the heap.
    box_size              pstat 99 = 1 turns his talk into boxes of 3..6 entries, under no speaker and under his name;
                          each box's last entry is picked and must report its index. Screenshots show which draw.

    py -3.12 tools/gen_market.py --proof N
    cmake --build build-debug --target psx-runtime      (stages the bundled package)
    py -3.12 -I tools/verify_market.py proof --rung N --seed <card dir> [--port N] [--roster] [--dw15]
    py -3.12 -I tools/verify_market.py spike --seed <card dir> [--port N] [--roster] [--dw15]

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
from field_drive import Field, IS_SCRIPT_PAUSED, PARTNER, PSTAT_BASE, ACTIVE_INSTRUCTION, TAMER  # noqa: E402
from gen_qol_mods import BUGFIXES  # noqa: E402  Evolution Item Fix's write, to read back
from gen_roster_mod import ARENA, OFF_EVO_GAINS  # noqa: E402

PACKAGE, FEATURE = "dw.newmaps.market", "market"
PKG = lambda pid, fid: '\n[[package]]\nid = "%s"\nversion = "1.0.0"\n\n[[feature]]\npackage_id = "%s"\nid = "%s"\nenabled = true\n' \
    % (pid, pid, fid)
MAPHEAD_SCRIPT_PTR, SCRIPT_OFFSET_PTR = 0x80134FAC, 0x80134FB0   # the buffers boot read MAPHEAD and DG's table into
TABLE_GAP = 0x61A8                                               # MAPHEAD's buffer: the table follows it
SPIKE = ("spike", "ultimate_tamer_level", "aged_champion", "evofix_off", "largest_targets", "box_size")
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

    def box_size(self):
        spec, g = self.spec, self.g
        for n in spec["box_sizes"]:
            self.set_pstat(60 + n, 0xEE)
            self.set_pstat(70 + n, 0xEE)
        self.set_pstat(spec["box_pstat"], 1)
        x, z = self.boss["at"]
        self.f.open_talk(self.vec, (x, 0, z), (x, z - 700))
        for who, base in (("no speaker", 60), ("his name", 70)):
            for n in spec["box_sizes"]:
                self.check(self.at_box(), "the box of %d under %s opens" % (n, who))
                at = self.rows([wide("Entry %d" % (k + 1)) for k in range(n)])
                path = self.shot("box_%s_%d" % (base, n))
                self.pick(n - 1)
                self.f.wait_for(lambda: self.pstat(base + n) != 0xEE, 5)
                got = self.pstat(base + n)
                print("BOX %d entries under %s: rows in the text buffer from %s, last entry picked -> %d (want %d), "
                      "screenshot %s" % (n, who, at, got, n - 1, path), flush=True)
                self.check(got == n - 1, "the box of %d under %s selects its last entry" % (n, who))
        self.set_pstat(spec["box_pstat"], 0)
        self.f.wait_for(lambda: self.f.i32(IS_SCRIPT_PAUSED) == 1, 20)


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("proof",) + SPIKE)
    ap.add_argument("--rung", type=int, help="proof: the CAST_LADDER rung the staged package holds")
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster ticked too")
    ap.add_argument("--dw15", action="store_true", help="on Digimon World 1.5 (a scratch edition staged)")
    ap.add_argument("--build", default=os.path.join(root, "build-debug"))
    ap.add_argument("--port", type=int, default=4460)
    ap.add_argument("--seed", default=os.path.join(root, "saves"))
    a = ap.parse_args()
    if a.mode == "proof" and a.rung is None:
        ap.error("proof needs --rung")
    out = os.path.join(a.build, "newmap_market")
    cards = os.path.join(out, "cards")
    card_dir = os.path.join(cards, "dw15") if a.dw15 else cards
    os.makedirs(out, exist_ok=True)
    src = os.path.join(root, "mods", "preloaded", "packages", PACKAGE, "1.0.0")
    pkg = os.path.join(a.build, "mods", "bundled", PACKAGE, "1.0.0")
    tags = "".join(" --" + t for t in ("roster", "dw15") if getattr(a, t))
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
            raise Stop(msg)                            # each step stands on the last

    def result():
        print("RESULT market %s%s%s: %s" % (a.mode, " --rung %d" % a.rung if a.mode == "proof" else "", tags,
                                            "FAIL %s" % fails if fails else "PASS"), flush=True)
        return 1 if fails else 0

    try:
        check(os.path.exists(os.path.join(pkg, "manifest.toml")), "the market package is staged in %s" % pkg)
        staged = (["manifest.toml"] if not a.dw15 else []) + \
            [os.path.join("assets", n) for n in os.listdir(os.path.join(src, "assets"))]
        stale = [n for n in staged if not os.path.exists(os.path.join(pkg, n))
                 or open(os.path.join(src, n), "rb").read() != open(os.path.join(pkg, n), "rb").read()]
        check(not stale, "the staged package is what gen_market.py wrote (stale: %s)" % stale)
        spec = json.load(open(os.path.join(a.build, "newmap", "market", "spec.json")))
        if a.mode == "proof":
            check(spec["rung"] == a.rung, "the package holds rung %d %s (asked for %d)" % (spec["rung"], spec["species"], a.rung))
    except Stop:
        return result()
    inc = {(n, ext): (int(lba), int(size)) for n, ext, lba, size in
           re.findall(r'\{"(\w+)\.(MAP|TFS)", (\d+), (\d+)\}', open(os.path.join(root, "dw_market_files.inc")).read())}
    overlays = {o["file"]: o["offset"] for o in tomllib.load(open(os.path.join(src, "manifest.toml"), "rb"))["overlay"]}
    shutil.rmtree(cards, ignore_errors=True)
    os.makedirs(card_dir)
    for name in ("card1.mcd", "card2.mcd"):
        if os.path.exists(os.path.join(a.seed, name)):
            shutil.copy(os.path.join(a.seed, name), card_dir)
    if not os.path.exists(os.path.join(card_dir, "card1.mcd")):
        print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
        return 2
    evofix_off = a.mode == "evofix_off" and not a.dw15
    with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
        fh.write("format_version = 2\n" + PKG(PACKAGE, FEATURE)
                 + (PKG("dw.vanilla.roster", "roster") if a.roster else "") + (PKG("dw.1_5", "dw15") if a.dw15 else "")
                 + (PKG("dw.vanilla.qol", "evo-item-fix").replace("enabled = true", "enabled = false") if evofix_off else ""))

    g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port,
                    memcard_dir=cards, extra_args=["--headless-opengl"], log_path=os.path.join(out, "%s.log" % a.mode))
    shot = lambda n: (g.artifact_shot(os.path.join(out, "%s_%s.png" % (a.mode, n))),
                      os.path.join(out, "%s_%s.png" % (a.mode, n)))[1]
    f = Field(g, check, shot, a.dw15)
    row, boss = spec["row"], spec["cast"][0]

    def heap(when):
        blocks = f.free_blocks()
        print("HEAP %s: free %d B in %d blocks, largest %d B; partner species %d; rung %d %s, estimate %d B"
              % (when, sum(blocks), len(blocks), max(blocks, default=0), f.i32(PARTNER), spec["rung"], spec["species"],
                 spec["heap_estimate"]),
              flush=True)

    try:
        f.enter()
        g.settle(timeout_frames=1800)
        # the table tail: where boot put MAPHEAD and DG's table, and what the tail holds
        mh, tab = struct.unpack("<2I", g.d.read(MAPHEAD_SCRIPT_PTR, 8))
        check(tab - mh == TABLE_GAP, "SCRIPT_OFFSET_TABLE (%#x) sits right after MAPHEAD's buffer (%#x)" % (tab, mh))
        want = bytes.fromhex(spec["sections"])
        check(g.d.read(mh + spec["section_base"], len(want)) == want,
              "the table's tail holds the row sections at MAPHEAD offset %#x" % spec["section_base"])
        ptrs = g.d.read(mh + 2, 0x464)
        at = next(struct.unpack_from("<H", ptrs, p + 2)[0] for p in range(0, len(ptrs), 4)
                  if struct.unpack_from("<H", ptrs, p)[0] == row)
        check(at == spec["section_at"], "row %d's MAPHEAD pointer names %#x (%#x)" % (row, spec["section_at"], at))
        heap("on the boot screen")
        check(g.map_record(row)["file"] == spec["name"], "row %d holds %s (is %s enabled?)" % (row, spec["name"], PACKAGE))
        try:
            g.warp(row, 0)
        except (Dead, Wedge) as e:
            check(False, "the warp to row %d completed (%s)" % (row, e))
        check(f.wait_for(lambda: f.screen() == row and g.tamer_state == 0, 120), "on row %d (CURRENT_SCREEN %d)" % (row, f.screen()))
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        g.advance(120)
        shot("arrived")
        for ext in ("MAP", "TFS"):
            lba, size = inc.get((spec["name"], ext), (None, None))
            name = "assets/%s.%s" % (spec["name"].lower(), ext.lower())
            check(lba is not None and overlays.get(name) == lba * 2048 and os.path.getsize(os.path.join(src, name)) == size,
                  "%s.%s is served from LBA %s, %s bytes, as the package lays it out" % (spec["name"], ext, lba, size))
        f.loaded_files(spec, os.path.join(src, "assets"), spec["name"].lower())
        for r in spec["cast"]:                         # placed, with its model and its bones (a failed malloc3 leaves NULL)
            n = f.npc(r["slot"])
            check(bool(n) and n["on_map"] == 1 and n["type"] == r["species"] and n["pos"] is not None
                  and f.model(r["species"]) is not None,
                  "slot %d, the %d (%s): placed %s, model k %s" % (r["slot"], r["species"], r["role"], n, f.model(r["species"])))
        heap("on row %d, every model loaded" % row)
        vec = f.calibrate()
        x, z = boss["at"]
        if a.mode != "proof":
            Spike(a, g, f, check, shot, spec, heap, vec, os.path.join(src, "assets")).run()
            raise Stop("done")
        f.talk(vec, (x, 0, z), (x, z - 700))
        got = f.enemies()
        check(got == [boss["slot"]], "the fight is MetalEtemon alone: enemy slots %s" % got)
        heap("in the fight")
        f.win_group([boss["slot"]], boss["bits"], row)
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        check(f.screen() == row and g.tamer_state == 0 and f.gstate() == 0 and f.i32(IS_SCRIPT_PAUSED) == 1,
              "after the win: on row %d, in control" % row)
        heap("after the win")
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
