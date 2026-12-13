#!/usr/bin/env python3
"""Does the Black Market, the folder dw.market (tools/gen_market.py, docs/CONTENT.md "Maps") the `market` feature loads
as a pack, load, fight and sell? Plan Tasks 1-5.

Each screen plays on whichever pool row dw.content binds it to (content/content_maps.h): the GCAN07 and ROOM07 loads
bind BMHD1 and BMBR1 (their doors), a served screen binds the screens its exits name, and a direct warp binds its target
first (`content map bind`). Every mode reads a screen's row from `content map rows` when it needs it, never a fixed one.

    The fights (Task 5), on a fresh sandbox card, HP poked as verify_factory.py's fights:
    fights models_loaded: on every screen each record its row places is on the map, at home, with its model loaded
           (the free heap logged). BMHD2's first pair: confirm starts a fight of exactly the pair with Run offered; won
           (bits paid, both run off), back after walking out and in; fled (BMHD1's spawn 2, pstat 0xFA 0:
           flee_clears_predefined); lost (row 205 or 218). BMHD1's first pair, entered from the host: fled onto the host,
           GCAN07, whose arrival leaves 0xFA alone: 0xFA reads 0 there all the same (dw.content clears it).
    boss   into BMHD4 from BMHD3: its folder's files and models, the heap. Confirm by
           MetalEtemon starts a fight with him alone, Run offered, battle music font 0x21 track 0; fled (BMHD3's spawn 2,
           0xFA 0). haul_bag_full: the haul is 9 kinds (eight stock and the Meteor Disk); with 8 free bag slots a win
           leaves the bag as it was, the purse up by his battle bits only, trigger 631 clear, and he is back on row 250
           after walking out and in. With 9 free, a win: the bag gains the haul and one disk, the purse the haul's bits
           and his, 631 set. Then BMHD4 places no MetalEtemon (his model unloaded) and the back room shows him
           without its goon, the bag still as the win left it (one disk).
    measure  a real fight against MetalEtemon (docs/GAME.md 7.18): the partner evolved and set to --stats, nothing poked
           but --heal. Prints MEASURE lines and judges nothing.

    The service (Tasks 2 and 6; dw.content's content/content_services.cpp answers his talk), in the back room (BMBR1,
    `service market_evolution` in its script), MetalEtemon recruited (trigger 631 set) and the haul's Tech Disk had
    (dw.market's boss_disk set, so BMBR1's catch-up arrival is silent). A purchase: the purse and bag hold the
    stage's price (PRICES) and a little more; his talk names
    the price (rows read back from the text buffer), Deal opens the picker (pstats 95.. against the setup's list from
    gen_market.py, the names and More read back against DIGIMON_DATA), a name, then Do it.
    market     each case from the same start (a savestate taken on arrival), --case picks one:
               stages: a Fresh partner (started as natural evolution starts one) buys each stage in turn, paying the
                 exact price and taking the last entry of the last page; every page is read (lists: they are the
                 setup's list, and hold every natural target at that level from the live EVOLUTION_PATHS; page_wrap:
                 full pages then a short last one, More past it shows page 1 again). The partner becomes it, the purse
                 and bag drop by exactly the price, the stats follow EVL_applyEvolution (scaled for In-Training and the
                 special forms), and the Ultimate brings Tamer level +1 and lifetime +96.
               short_by_one: bits one short, then one item short: refused naming it, purse and bag unchanged.
               cancel_takes_nothing: Triangle at the yes/no box, on page 2 and at the confirm box, No way and Walk
                 away: each takes nothing and evolves nothing.
               refusals: an Ultimate and a Sukamon get their lines and no box; nothing changes. A pick the partner may
                 not buy (a Fresh) poked at the confirm box is refused before payment (request 4), and poked with
                 request 3 is dropped by the hook.
               pending_paid: a paid request still waiting (pstat 92 = 3 with a pick, game time stopped so the hook
                 holds): his talk says so and ends, sends no request 1 and shows no box; his script's end restarts game
                 time and the pick evolves.
               sukamon_backup: pstat 5, the backups and the virus bar poisoned first; bought Sukamon from the Rookie,
                 the backups are the Rookie and its stats, the bar 0; cured as partner.c:1154 does (target pstat 5,
                 partner state 13), it is that Rookie with EVL_scaleBaseStats' stats from those backups.
    item_ultimates  (stock, roster off, save-anywhere) --species 64, 65 or 63 started as natural evolution starts one,
               a Champion aged to evoTimer 150, then a fight on BMHD2, a save, and Continue on a second launch: it
               resumes on BMHD2 where the save was made (the record's map line), the partner is that species, idle,
               and walks.
    The Task 2 cases below buy through the same talk:
    spike                 the card's Rookie buys the first entry: the stats of EVL_applyEvolution's formula against
                          EVOLUTION_STATS_GAINS[target], HAS_USED_EVOITEM 0, control back on the row with MetalEtemon's
                          model loaded.
    ultimate_tamer_level  spike, then the Champion buys an Ultimate: Tamer level +1 exactly (chance 100), lifetime +96 h.
    aged_champion         spike, then the Champion at evoTimer 150 failing every natural requirement buys an Ultimate:
                          the bought species starts (partner state 13) within 10 frames of the script ending.
    evofix_off            HAS_USED_EVOITEM set as an evolution item leaves it, then the purchase: it gets its gains; then
                          an evolution started as natural evolution starts it gets its gains too. evo-item-fix is unticked
                          (stock and --roster).
    largest_targets       the largest-MMD species of each level 2..5 the setup sells (build/tables/species.csv),
                          each started as natural evolution starts one (the responder drops a pick the partner may not
                          buy): each scene completes and every model stays loaded; logs the heap.
    --roster also ticks the Expanded Roster. --with-factory ticks the Abandoned Factory too.

    The route (Task 3), on a fresh sandbox card:
    walk   warp to the hideout's host (GCAN07) and walk through the rock fall. On each of BMHD1..BMHD4: its pool row
           is CURRENT_SCREEN (bound by the door or the screen before's exit), the game runs on the folder's screen.map
           and screen.tfs (memory and VRAM), the tamer arrived at spawn 0; walk three floor spots,
           then take the forward strip. From BMHD4 walk back through every screen to the host, landing at each previous
           screen's spawn 2 and at the host's return spawn. Then warp to the back room's host (ROOM07), walk through its
           door onto BMBR1 (the same checks) and back out to its return spawn. --wide does it at 21:9 with each screen's
           edges checked against its backdrop (Field.slivers).
    saves  Save Anywhere on: walk in and save on BMHD1, save on BMHD2..BMBR1. Each card names the host row (ROOM07 for
           the back room), its save exit and its return spawn, and no pool row. The back room's card is kept as
           market-inside; then out into ROOM07 and a save there names no market row as the previous screen either.
    off    the market OFF, on the stock game: Continue from market-inside lands on ROOM07 (no pool row holds a market
           screen) and the player walks.
    old_card  a card saved in the hideout by the old DLL package (made from the seed by its rule: GCAN07 exit 0 at the
           rock fall's spawn) with MetalEtemon recruited (trigger 631): CONTINUE resumes there with 631 set and BMHD1
           bound; through ROOM07's door, BMBR1's catch-up arrival gives the haul's Tech Disk (the card has no
           record, so boss_disk is clear): its box, the disk in the emptied bag, the flag set. BMBR1 shows
           MetalEtemon without his goon, and his talk 6 is the service
           (served as 252, the price named, the picker open). old_card_room: the same from a card saved in the back
           room (ROOM07 exit 0 at the door's spawn).
    shelf  the Tech Disk shelf (Phase C Task 5) on a fresh card, 631 clear: the goon's menu, Tech Disks, the buy list
           exactly the nine shelf disks at their item.toml prices (pstat 46 = 1); Betamon buys frost_burst_disk (-3000)
           and arc_cannon_disk (-9000), learns Frost Burst from the first, is refused the second (kept), and sells it
           back for 4500; the Meteor Disk, given beside it, is listed unflagged and the shop will not buy it (R7, a
           haul disk is not droppable). Then 631 and boss_disk set: MetalEtemon's menu opens Evolve (the picker) and
           Tech Disks.
    Every talk to a back-room talker passes its menu (spec.json's menu rows): the service modes take Evolve.
    At a host the tamer stands three cells from the new strip, so the pad is calibrated there with short steps.

    py -3.12 tools/gen_market.py
    cmake --build build-debug --target psx-runtime      (stages the bundled package)
    py -3.12 -I tools/verify_market.py fights|boss --seed <card dir> [--port N] [--wide]
    py -3.12 -I tools/verify_market.py measure --seed <card dir> [--stats ...] [--heal N]
    py -3.12 -I tools/verify_market.py market --seed <card dir> [--case C] [--port N] [--roster]
    py -3.12 -I tools/verify_market.py item_ultimates --seed <card dir> --species 64|65|63 [--port N]
    py -3.12 -I tools/verify_market.py spike --seed <card dir> [--port N] [--roster]
    py -3.12 -I tools/verify_market.py walk|saves|off|old_card|old_card_room --seed <card dir> [--port N] [--wide]
    py -3.12 -I tools/verify_market.py shelf --seed <card dir> [--port N]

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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dwgame import BOX_STATES, Dead, Game, Wedge  # noqa: E402
from dwgame import kept_state  # noqa: E402
from field_drive import (Field, IS_SCRIPT_PAUSED, PARTNER, PSTAT_BASE, ACTIVE_INSTRUCTION, TAMER, UP, RIGHT, DOWN,  # noqa: E402
                         LEFT, PREVIOUS_SCREEN, PARTNER_LIVES, MONEY, TEXT_LINES)
from gen_qol_mods import BUGFIXES  # noqa: E402  Evolution Item Fix's write, to read back
from gen_market import FOLDER, PACK_ID  # noqa: E402
from gen_roster_mod import ARENA, OFF_EVO_GAINS, OFF_EVO_PATHS  # noqa: E402
from verify_evoguide import named  # noqa: E402
from verify_content import bound_value  # noqa: E402

PACKAGE, FEATURE = "dw.newmaps.market", "market"
PKG = lambda pid, fid: '\n[[package]]\nid = "%s"\nversion = "1.0.0"\n\n[[feature]]\npackage_id = "%s"\nid = "%s"\nenabled = true\n' \
    % (pid, pid, fid)
POOL = list(range(239, 247)) + [250, 251, 252]    # the rows a pack screen binds (content/content_maps.h)
SPIKE = ("market", "spike", "ultimate_tamer_level", "aged_champion", "evofix_off", "largest_targets")
ROUTE = ("walk", "saves", "off", "old_card", "old_card_room", "fights", "boss", "measure", "item_ultimates", "shelf")
CASES = ("stages", "short_by_one", "cancel_takes_nothing", "refusals", "pending_paid", "sukamon_backup")
GAMETIME_RUNNING = 0x80134E20               # i8 IS_GAMETIME_RUNNING: 0 holds the responder's evolve (stopGameTime)
SEQ_FONT, SEQ_TRACK, PREDEFINED = 0x80134D96, 0x80134D98, 0x80134E84   # CURRENT_SEQ_FONT, _TRACK (i16); IS_PREDEFINED_BATTLE
GCAN07_EXIT0 = (434, 2306)                                         # GCAN07's spawn for exit 0 (x, z) [run 2026-12-05, port 8610]
MAP_SCRIPT_BUFFER = 0x801B9ED8              # the screen's DG script, 0x4000 B (docs/GAME.md 4.1)
GAINS = {"stock": 0x8012B2D0, "roster": ARENA + OFF_EVO_GAINS}     # EVOLUTION_STATS_GAINS, 14 B
ROSTER_DETECT, ROSTER_DETECT_WORD = 0x8011D364, 0x80133EDC   # dw_roster.c's gate (ROSTER_DETECT_VADDR): MMD_NAMES[114], which only the roster rewrites
BASE, PARA = 0x801557E0, 0x80138460         # PARTNER_ENTITY's Stats.base (off def speed brain, +0x10 hp, +0x12 mp); PARA
EVOITEM, PARTNER_STATE, TAMER_STATE = 0x80134E52, 0x80134C5B, 0x80134C91
TAMER_LEVEL, SYNC_BIT = TAMER + 0x38, 0x80134E30   # TAMER_ENTITY.tamerLevel; SOME_SCRIPT_SYNC_BIT
EVL_SITE, EVL_STOCK = next(w for i, _n, _d, w in BUGFIXES if i == "evo-item-fix")[0][1:3]
EVL_BRANCH = 0x10430002                     # beq v0,v1,+2 just before the site: EVL_REL.BIN is resident (verify_bugfixes.py)
EVO_PATHS = {"stock": (0x8012B66C, 62, 11, 5, "<6b"), "roster": (ARENA + OFF_EVO_PATHS, 180, 11, 5, "<6b")}
# EVOLUTION_PATHS: base, rows, row bytes, the targets' offset and format, read [type - 1]
ITEM_PARA = 0x801269DC                      # 32 B per item, name first
VIRUS, SUKA_BACKUP = PARA + 0x1E, PARA + 0x76   # PARTNER_PARA.virusBar; sukaBackupHP, MP, Off, Def, Speed, Brain
FILLER = 10                                 # a bag item no price names: a purchase leaves it be
# Part 9 Phase C Task 4: MetalEtemon's haul adds this Tech Disk, a dw.moves item (literals, so a generator change shows
# here), its line in his second paid box; its bag value is the session's binding, read from the game log. The catch-up
# arrival on BMHD4 and BMBR1 gives it to a save that took the haul before, keeping dw.market's flag boss_disk.
DISK, DISK_LINE, DISK_FLAG = "dw.moves:item/meteor_fist_disk", "Take this Meteor Disk too.", ("dw.market", "boss_disk")
CATCHUP_GOT = ("A Tech Disk was left here.", "Got Meteor Disk x1!")
# Task 5: both back-room talkers open a menu (spec.json's menu rows); the service modes take Evolve, shelf Tech Disks
EVOLVE, DISKS = "Evolve", "Tech Disks"
BETAMON = 4                                 # a frost_burst learner, not an arc_cannon one (content_check's learner lines)
SHOP_ITEM_PRICE = 0x80134F7C                # i32: the amount box's unit price (verify_maps.py shop)
SPECIES_CSV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "tables", "species.csv")


class Stop(Exception):
    pass


def map_rows(g):
    """`content map rows`: {row: key, or "free" / "reserved"}."""
    reply = named(g, "mod_cmd", name="content", args="map rows")["reply"]
    return {int(w[1]): w[2] for w in (l.split() for l in reply.splitlines()) if len(w) >= 3 and w[0] == "row"}


def bound(g, sc):
    """The row screen sc (a spec screen, by its key) is on now, None when it has none. Never cached: a row the game no
    longer holds is freed at the next map load."""
    return next((v for v, k in map_rows(g).items() if k == sc["key"]), None)


def content_flag(g, pack, name):
    """`content flag <pack> <name>`: 1, 0, or the reply."""
    got = named(g, "mod_cmd", name="content", args="flag %s %s" % (pack, name))["reply"].strip()
    return int(got) if got in ("0", "1") else got


def set_content_flag(g, f, pack, name):
    """`content var set <pack> <name> 1` (a flag's bit, at the next VBlank), then read back."""
    named(g, "mod_cmd", name="content", args="var set %s %s 1" % (pack, name))
    return f.wait_for(lambda: content_flag(g, pack, name) == 1, 30)


def bind(g, f, check, sc):
    """Screen sc's pool row for a direct warp, bound now (`content map bind`) if it has none."""
    if bound(g, sc) is None:
        named(g, "mod_cmd", name="content", args="map bind " + sc["key"])
        f.wait_for(lambda: bound(g, sc) is not None, 30)
    v = bound(g, sc)
    check(v in POOL and g.map_record(v)["file"] == "PK%d" % v, "%s is bound to pool row %s" % (sc["key"], v))
    return v


def wide(text):
    """dialog_text's encoding of plain text (fullwidth Shift-JIS), without numpy."""
    return text.translate({32: 0x3000, 46: 0x3002, **{c: c + 0xFEE0 for c in range(33, 127) if c != 46}}).encode("shift_jis")


class Spike:
    """The service spike's cases (plan Task 2). Each step checks through `check`, which stops the case on a FAIL."""

    def __init__(self, a, g, f, check, shot, spec, heap, vec, assets, menu=None):
        self.a, self.g, self.f, self.check, self.shot, self.spec, self.heap, self.vec = a, g, f, check, shot, spec, heap, vec
        self.assets = assets
        self.menu = menu        # (rows, row): the talk's choice box first (BMBR1's, Task 5) and the row taken; None: none
        self.boss = spec["cast"][0]
        self.setup = "roster" if struct.unpack("<I", self.g.d.read(ROSTER_DETECT, 4))[0] == ROSTER_DETECT_WORD \
            else "stock"
        check(self.setup == ("stock" if not a.roster else "roster"),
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

    def evl_row(self, t):
        """The gains row EVL_applyEvolution reads for target t."""
        return t

    def gains(self, t):
        return struct.unpack("<7h", self.g.d.read(GAINS[self.setup] + 14 * self.evl_row(t), 14))

    def formula(self, before, gains, cur=None):
        """EVL_applyEvolution's stats (src/evl/evl.c:1352-1398, 1495-1514): a target of level < 3, one of 0x0B, 0x27,
        0x35, 6, or a Sukamon evolving is scaled (EVL_scaleBaseStats: stat * brains / 10; out of Sukamon, from its
        backups); else stat >= gain adds gain/10, else (gain + stat)/2 (C division: the sums are positive here). Then
        EVL_clampBaseStats (HP, MP 9999, the rest 999)."""
        target = gains[6]
        if cur == 0x27:
            b = list(struct.unpack("<6h", self.g.d.read(SUKA_BACKUP, 12)))
            out = [k + int((s - int(k / 2)) / 2) for s, k in zip(before, b)]
        elif target in (0x0B, 0x27, 0x35, 6) or self.level(target) < 3:
            pct = struct.unpack("<b", struct.pack("<h", gains[5])[:1])[0]
            out = [int(s * pct / 10) for s in before]
        else:
            out = [s + int(g / 10) if s >= g else int((g + s) / 2) for s, g in zip(before, gains[:6])]
        return [min(v, 9999 if i < 2 else 999) for i, v in enumerate(out)]

    def lst(self, level):
        """What the setup sells at `level` (gen_market.py's lists, from the disc)."""
        lists = self.spec["lists"].get(self.setup)
        self.check(lists is not None, "gen_market.py lists what the %s setup sells" % self.setup)
        return lists[str(level)]

    def item_name(self, i):
        return self.g.d.read(ITEM_PARA + 32 * i, 20).split(b"\0")[0]

    def purse(self):
        return self.f.i32(MONEY)

    def counts(self):
        b = self.f.bag()
        return {t: n for t, n in zip(b[:30], b[30:60]) if t != 0xFF}

    def stock_up(self, stage, bits=0, short=None, over=1):
        """Purse = the stage's bits + `bits`; bag = each price item `over` more than the price (item `short` one under)
        and a FILLER."""
        price, items = self.spec["prices"][str(stage)]
        self.g.d.write_bytes(struct.pack("<i", price + bits), MONEY)
        self.f.set_bag([(t, n + (-1 if t == short else over)) for t, n in items] + [(FILLER, 1)])
        return self.purse(), self.counts()

    def force(self, target):
        """Evolve into `target` as tickConditions' tail starts a natural evolution (verify_bugfixes.py evoitem): a
        setup for a case, not a purchase."""
        self.g.set("script_sync_bit", 1)
        self.g.set("evolution_target", target)
        self.g.set_atomic(("tamer_state", 6), ("tamer_substate", 0))
        self.g.set_atomic(("partner_state", 13), ("partner_sub_state", 0))
        self.evolved(target)

    # ---- driving his talk
    def talk(self):
        """Up to him and confirm, the text buffer cleared first so every row read comes from this talk."""
        self.g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
        self.seen = set()
        x, z = self.boss["at"]
        self.f.open_talk(self.vec, (x, 0, z), (x, z - 700))
        if self.menu:                                     # the back room's menu: its rows, then the row taken
            rows, row = self.menu
            self.check(self.until(self.box(rows)), "the talk's menu shows %s, screenshot %s" % (rows, self.shot("menu")))
            self.choose(rows.index(row))
            self.f.wait_for(lambda: self.u8(ACTIVE_INSTRUCTION) != 0x10, 10)

    def snap(self):
        buf = self.g.d.read(*TEXT_LINES)
        self.seen |= {buf[i:i + 64].rstrip(b"\0") for i in range(0, len(buf), 64)} - {b""}

    def said(self, text):
        """A row of this talk began with `text` (str: dialog text; bytes: as stored, a 07/09 name)."""
        t = wide(text) if isinstance(text, str) else text
        return any(r.startswith(t) for r in self.seen)

    def until(self, want, timeout=40):
        """Through his text boxes (each row kept in `seen`) until a choice box whose rows satisfy want(), or the
        script's end (returns False)."""
        end = time.time() + timeout
        while time.time() < end:
            self.snap()
            if self.f.i32(IS_SCRIPT_PAUSED) == 1:
                return False
            op = self.u8(ACTIVE_INSTRUCTION)
            if op == 0x10 and want():
                self.g.advance(10)
                self.snap()
                return True
            if op == 0x1A:
                self.g.route("4:cross,20:none")
            else:
                time.sleep(0.1)
        return False

    def box(self, texts):
        """want() for a choice box showing `texts` (str or stored bytes) on consecutive rows."""
        return lambda: self.rows([wide(t) if isinstance(t, str) else t for t in texts]) is not None

    def choose(self, k, wait=True):
        """Entry k of the open box, the text buffer cleared so the next box is read fresh."""
        self.g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
        if k:
            self.g.route(",".join(["4:down,16:none"] * k))
        self.g.route("4:cross,20:none", wait=wait)

    def page(self):
        """The picker's page: the species in pstats 95.. up to the first 0xFF."""
        ids = [self.pstat(self.spec["name_pstat"] + i) for i in range(self.spec["page"])]
        return ids[:ids.index(0xFF)] if 0xFF in ids else ids

    def at_page(self):
        """Wait for the picker, check its rows: the page's names, then More. Returns the page."""
        lines = self.spec["lines"]
        ok = self.until(lambda: self.rows([self.name(t) for t in self.page()] + [wide(lines["more"])]) is not None)
        page = self.page()
        self.check(ok and page and all(self.name(t) for t in page), "the picker shows %s then More (pstats 95-97 %s), "
                   "screenshot %s" % ([self.name(t).decode("ascii", "backslashreplace") for t in page],
                                      [self.pstat(self.spec["name_pstat"] + i) for i in range(3)],
                                      self.shot("page_%s" % "_".join(map(str, page)))))
        return page

    def to_picker(self, stage):
        """Talk, the price named (bits and each item's name read back), Deal: the picker's first page."""
        lines, (bits, items) = self.spec["lines"], self.spec["prices"][str(stage)]
        self.talk()
        ok = self.until(self.box(lines["deal"]))
        self.check(ok and self.pstat(93) == 0 and self.pstat(94) == stage, "the yes/no box after the price: open answered "
                   "%d, stage %d (want %d)" % (self.pstat(93), self.pstat(94), stage))
        self.check(self.said(lines["head"]) and self.said("%d bits." % bits)
                   and all(self.said(wide("%d x " % n) + self.item_name(t)) for t, n in items),
                   "he names the price: %d bits and %s" % (bits, [(self.item_name(t).decode(), n) for t, n in items]))
        self.choose(0)
        return self.at_page()

    def pick_at(self, page_no, k):
        """From page 1, More `page_no` times, then entry k. Returns the species picked."""
        for _ in range(page_no):
            self.choose(len(self.page()))
            self.at_page()
        t = self.page()[k]
        self.choose(k)
        return t

    def confirm(self, target, k=0, wait=True):
        """The confirm box names the pick (07 98); entry k (0 Do it, 1 Walk away)."""
        lines = self.spec["lines"]
        ok = self.until(self.box(lines["do_it"]))
        self.check(ok and self.pstat(self.spec["pick_pstat"]) == target and self.said(self.name(target)),
                   "the confirm box names %s (pstat 98 %d)" % (self.name(target).decode("ascii", "backslashreplace"), self.pstat(self.spec["pick_pstat"])))
        self.choose(k, wait)

    def over(self):
        """Through to the end of his talk, then a second for anything that would start."""
        self.until(lambda: False)
        self.g.advance(60)
        return self.f.i32(IS_SCRIPT_PAUSED) == 1

    def unchanged(self, what, before):
        """Nothing taken, nothing evolved: purse, bag, partner and its stats as `before`, request 0."""
        self.check(self.over() and self.purse() == before["purse"] and self.counts() == before["bag"]
                   and self.cur() == before["cur"] and self.stats() == before["stats"] and self.g.partner_state == 1
                   and self.pstat(self.spec["req_pstat"]) == 0,
                   "%s: purse %d (was %d), bag %s, partner %d (was %d, state %d), request %d" % (
                       what, self.purse(), before["purse"], "same" if self.counts() == before["bag"] else self.counts(),
                       self.cur(), before["cur"], self.g.partner_state, self.pstat(self.spec["req_pstat"])))

    def state(self):
        return dict(purse=self.purse(), bag=self.counts(), cur=self.cur(), stats=self.stats(),
                    tamer=struct.unpack("<b", self.g.d.read(TAMER_LEVEL, 1))[0], life=self.i16(PARA + 0x48))

    def rows(self, texts):
        """The first index of `texts` as consecutive 64 B rows of the text buffer, or None."""
        buf = self.g.d.read(*TEXT_LINES)
        for r in range(len(buf) // 64 - len(texts) + 1):
            if all(buf[(r + i) * 64:(r + i + 1) * 64].startswith(t) for i, t in enumerate(texts)):
                return r
        return None

    def buy(self, k=0, before_confirm=None, timed=False, evl=None):
        """Stocked with the exact price: talk, Deal, entry k of page 1, Do it; then the evolution. Returns its target."""
        cur = self.cur()
        level = self.level(cur)
        self.stock_up(level)
        page = self.to_picker(level)
        self.check(page == self.lst(level + 1)[:self.spec["page"]], "the first page at level %d is %s (want %s); "
                   "screenshot %s" % (level + 1, page, self.lst(level + 1)[:self.spec["page"]], self.shot("box_%d" % level)))
        target = self.pick_at(0, k)
        before = dict(stats=self.stats(), gains=self.gains(target), tamer=struct.unpack("<b", self.g.d.read(TAMER_LEVEL, 1))[0],
                      life=self.i16(PARA + 0x48), cur=cur)
        if before_confirm:
            before_confirm()
        self.confirm(target, 0, wait=False)
        self.evolved(target, timed, evl)
        return target, before

    def evolved(self, target, timed=False, evl=None):
        """The talk ends, the evolution starts (partner state 13), the partner becomes `target`, control comes back on
        the row with every model loaded and the row's own files live. `timed`: state 13 within 10 frames of the script
        ending. `evl`, a list, gets Evolution Item Fix's EVL_REL.BIN word whenever the overlay is resident."""
        g, f, check = self.g, self.f, self.check
        t0, ended, started = time.time(), None, None
        pressed = 0
        while time.time() < t0 + 30 and started is None:
            fr = g.d.frame()
            snap = g.d.read(PARTNER_STATE, IS_SCRIPT_PAUSED + 4 - PARTNER_STATE)   # one read: both from the same frame
            if ended is None and struct.unpack_from("<i", snap, IS_SCRIPT_PAUSED - PARTNER_STATE)[0] == 1:
                ended = fr
            if snap[0] == 13:
                started = fr
            elif ended is None and self.u8(ACTIVE_INSTRUCTION) == 0x1A and time.time() > pressed + 0.5:
                if hasattr(self, "seen"):                 # his last words after a purchase wait for a press
                    self.snap()
                g.route("4:cross,4:none", wait=False)
                pressed = time.time()
        print("EVOLVE target %d: script ended at frame %s, partner state 13 at %s; EVOLUTION_TARGET %d, HAS_USED_EVOITEM %d, "
              "SOME_SCRIPT_SYNC_BIT %d" % (target, ended, started, g.evolution_target, self.u8(EVOITEM),
                                           self.f.i32(SYNC_BIT)), flush=True)
        check(started is not None and g.evolution_target == target,
              "the evolution to %d starts after the talk (EVOLUTION_TARGET %d)" % (target, g.evolution_target))
        if timed:
            check(ended is not None and started - ended <= 10, "it starts %s frames after the script ended (at most 10)"
                  % (None if ended is None else started - ended))
        done = lambda: self.cur() == target and g.partner_state == 1 and g.tamer_state == 0
        # game frames, not seconds: the scene is about 1,600 frames, and a slow host (CONTINUE ~130 s) runs it at a
        # third of the speed, past a 120 s wall budget
        end, wall = g.d.frame() + 3600, time.time() + 600
        while g.d.frame() < end and time.time() < wall and not done():
            if evl is not None:
                b = struct.unpack("<2I", g.d.read(EVL_SITE - 4, 8))
                if b[0] == EVL_BRANCH:
                    evl.append(b[1])
            if g.tamer_state in BOX_STATES:              # the Tamer level award
                g.route("4:cross,30:none")
            time.sleep(0.3)
        check(done(), "the scene completes: partner %d (want %d), partner state %d, tamer state %d substate %d, sync bit %d%s"
              % (self.cur(), target, g.partner_state, g.tamer_state, g.get("tamer_substate"), self.f.i32(SYNC_BIT),
                 "" if done() else "; screenshot %s" % self.shot("stuck_%d" % target)))
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        print("PLACED partner %d at %s, tamer at %s, screenshot %s" % (self.cur(), f.pos(PARTNER), f.pos(TAMER),
                                                                     self.shot("evolved_%d" % target)), flush=True)
        n = f.npc(self.boss["slot"])
        models = {r["species"]: f.model(r["species"]) for r in self.spec["cast"]}
        check(f.screen() == self.spec["row"] and g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1
              and bool(n) and n["on_map"] == 1 and n["type"] == self.boss["species"] and None not in models.values(),
              "control is back on row %d (screen %d) with every model loaded: MetalEtemon %s, models %s"
              % (self.spec["row"], f.screen(), n, models))
        if self.assets:                                 # the back room's folder (None: verify_maps service's screen)
            f.loaded_files(self.spec, self.assets, "screen")
        self.heap("after the evolution to %d" % target)

    def gains_arrived(self, target, before):
        g = before["gains"]
        want = self.formula(before["stats"], g, before.get("cur"))
        got = self.stats()
        self.check(g[6] == self.evl_row(target) and got == want, "the stats follow EVL_applyEvolution's formula against "
                   "gains[%d] %s: %s -> %s (want %s)" % (self.evl_row(target), list(g), before["stats"], got, want))
        self.check(self.u8(EVOITEM) == 0, "HAS_USED_EVOITEM reads 0")

    # ---- cases
    def run(self):
        getattr(self, self.a.mode)()

    def market(self):
        """Each case from the arrival's savestate (slot 1): the same card, the same start."""
        self.g.savestate("save", 1)
        for case in self.a.case or CASES:
            print("CASE %s" % case, flush=True)
            self.g.savestate("load", 1)
            self.g.settle()
            self.f.wait_for(lambda: self.f.i32(IS_SCRIPT_PAUSED) == 1, 20)
            self.g.advance(60)
            try:
                getattr(self, case)()
            except Stop:                                  # the next case starts from the savestate all the same
                pass

    def stages(self):
        self.force(self.lst(1)[0])
        for level in (1, 2, 3, 4):
            self.buy_last(level)

    def buy_last(self, level):
        """Every page read (lists, page_wrap), then the last entry of the last page, at the exact price."""
        want, (bits, items) = self.lst(level + 1), self.spec["prices"][str(level)]
        purse, bag = self.stock_up(level, over=0)          # the exact price: every price stack is emptied
        pages = [self.to_picker(level)]
        while True:
            self.choose(len(pages[-1]))                   # More
            page = self.at_page()
            if page == pages[0] or len(pages) > 30:
                break
            pages.append(page)
            if len(page) < 3:
                print("SHORT PAGE %s, screenshot %s" % (page, self.shot("short_page_%d" % (level + 1))), flush=True)
        got, n = sum(pages, []), len(want)
        print("PAGES level %d, %d: %s" % (level + 1, len(pages), pages), flush=True)
        self.check(got == want, "lists: level %d's pages hold the setup's list (%d species, %d pages): %s (want %s)"
                   % (level + 1, len(got), len(pages), got, want))
        self.check(all(len(q) == 3 for q in pages[:-1]) and len(pages[-1]) == (n % 3 or 3) and page == pages[0],
                   "page_wrap: full pages, then %d on the last; More past it shows page 1 %s" % (len(pages[-1]), page))
        base, nrows, size, at, fmt = EVO_PATHS[self.setup]
        lv = lambda t: self.level(t) if 0 < t < 180 else 0
        natural = sorted({t for s_ in range(1, nrows + 1) if lv(s_) == level and s_ in self.lst(level)
                          for t in struct.unpack(fmt, self.g.d.read(base + (s_ - 1) * size + at, struct.calcsize(fmt)))
                          if lv(t) == level + 1})
        self.check(set(natural) <= set(got), "lists: every natural target at level %d from the live EVOLUTION_PATHS is "
                   "sold: %s (missing %s)" % (level + 1, natural, sorted(set(natural) - set(got))))
        target = self.pick_at(len(pages) - 1, len(pages[-1]) - 1)
        self.check(target == want[-1], "the last entry of the last page is %d (want %d)" % (target, want[-1]))
        before = self.state()
        before.update(gains=self.gains(target))
        self.confirm(target, 0, wait=False)
        self.evolved(target)
        self.check(self.said(self.spec["lines"]["paid"]), "he says %r" % self.spec["lines"]["paid"])
        after = self.state()
        left = {t: n - k for t, n in bag.items() for k in [dict(items).get(t, 0)]}
        self.check(after["purse"] == purse - bits and after["bag"] == {t: n for t, n in left.items() if n},
                   "paid exactly: purse %d -> %d (price %d), bag %s -> %s" % (purse, after["purse"], bits, bag, after["bag"]))
        self.gains_arrived(target, before)
        if level == 4:
            self.check(after["tamer"] - before["tamer"] == 1 and after["life"] - before["life"] == 96,
                       "Tamer level %d -> %d (+1), lifetime %d -> %d (+96)" % (before["tamer"], after["tamer"],
                                                                             before["life"], after["life"]))

    def short_by_one(self):
        lines, (bits, items) = self.spec["lines"], self.spec["prices"]["3"]
        self.check(self.level(self.cur()) == 3, "the card's partner %d is a Rookie" % self.cur())
        for what, kw, line in (("bits one short", dict(bits=-1), lines["broke"]),
                               ("item %d one short" % items[-1][0], dict(short=items[-1][0]), self.item_name(items[-1][0]))):
            self.stock_up(3, **kw)
            before = self.state()
            self.to_picker(3)
            target = self.pick_at(0, 0)
            self.confirm(target, 0)
            self.over()
            self.check(self.said(line) and (kw.get("bits") or self.said(lines["short"])),
                       "short_by_one, %s: he names it (%r)" % (what, line))
            self.unchanged("short_by_one, " + what, before)

    def cancel_takes_nothing(self):
        lines = self.spec["lines"]
        tri = lambda: self.g.route("4:triangle,20:none")
        for what in ("Triangle at the yes/no box", "No way", "Triangle on page 2", "Triangle at the confirm box",
                     "Walk away"):
            self.stock_up(3)
            before = self.state()
            self.talk()
            self.check(self.until(self.box(lines["deal"])), "%s: the yes/no box" % what)
            if what == "Triangle at the yes/no box":
                tri()
            elif what == "No way":
                self.choose(1)
            else:
                self.choose(0)
                page = self.at_page()
                if what == "Triangle on page 2":
                    self.choose(len(page))
                    self.at_page()
                    self.shot("page2")
                    tri()
                else:
                    self.pick_at(0, 0)
                    self.check(self.until(self.box(lines["do_it"])), "%s: the confirm box" % what)
                    tri() if what.startswith("Triangle") else self.choose(1)
            self.unchanged("cancel_takes_nothing, " + what, before)
            self.check(self.said(lines["never"]), "cancel_takes_nothing, %s: he says %r" % (what, lines["never"]))

    def refusals(self):
        lines = self.spec["lines"]
        for what, target, result, line in (("an Ultimate", self.lst(5)[0], 1, lines["ult"]),
                                           ("a Sukamon", 0x27, 2, lines["suka"])):
            self.g.savestate("load", 1)
            self.g.settle()
            self.g.advance(60)
            self.force(target)
            before = self.state()
            self.stock_up(4)
            before.update(purse=self.purse(), bag=self.counts())
            self.talk()
            box = self.until(lambda: True)
            self.check(not box and self.pstat(93) == result and self.said(line),
                       "refusals, %s (%d): open answered %d, a box shown %s, he says %r" % (what, target, self.pstat(93),
                                                                                         box, line))
            self.unchanged("refusals, " + what, before)
        self.g.savestate("load", 1)                       # a pick it may not buy, poked at the confirm box: refused unpaid
        self.g.settle()
        self.g.advance(60)
        level = self.level(self.cur())
        self.stock_up(level)
        before = self.state()
        self.to_picker(level)
        self.pick_at(0, 0)
        self.check(self.until(self.box(lines["do_it"])), "refusals, a pick poked at the confirm box: the confirm box")
        self.set_pstat(self.spec["pick_pstat"], self.lst(1)[0])
        self.choose(0)
        self.over()
        self.check(self.said(lines.get("none", "?")) and self.pstat(93) == 1,
                   "refusals, a pick of %d poked at the confirm box: refused (check answered %d), he says %r"
                   % (self.lst(1)[0], self.pstat(93), lines.get("none")))
        self.unchanged("refusals, a pick poked at the confirm box", before)
        self.g.savestate("load", 1)                       # a pick the partner may not buy (a Fresh, poked): dropped
        self.g.settle()
        self.g.advance(60)
        before = self.state()
        self.set_pstat(self.spec["pick_pstat"], self.lst(1)[0])
        self.set_pstat(self.spec["req_pstat"], 3)
        self.g.advance(120)
        self.check(self.pstat(self.spec["req_pstat"]) == 0 and self.g.evolution_target == -1,
                   "refusals, a poked pick of %d from the Rookie %d: the hook clears request 3 (now %d), EVOLUTION_TARGET %d"
                   % (self.lst(1)[0], self.cur(), self.pstat(self.spec["req_pstat"]), self.g.evolution_target))
        self.unchanged("refusals, a poked pick", before)

    def pending_paid(self):
        """A paid request still waiting for the hook (game time stopped, as stopGameTime leaves it, holds it): his talk
        must not overwrite it, so no request 1 (pstat 93 keeps a marker) and no box. His script's end restarts game time
        (script_interp.c:634-641), and the pick evolves."""
        pick = self.lst(self.level(self.cur()) + 1)[0]
        self.g.d.write_bytes(b"\x00", GAMETIME_RUNNING)
        self.set_pstat(self.spec["pick_pstat"], pick)
        self.set_pstat(self.spec["req_pstat"], 3)
        self.set_pstat(93, 0x55)
        self.g.advance(30)
        before = self.state()
        self.check(self.pstat(self.spec["req_pstat"]) == 3 and self.cur() == before["cur"],
                   "pending_paid: with game time stopped the hook holds request 3 (92 = %d)" % self.pstat(self.spec["req_pstat"]))
        self.talk()
        box = self.until(lambda: True)
        self.check(not box and self.said(self.spec["lines"].get("busy", "?")) and self.pstat(93) == 0x55
                   and self.purse() == before["purse"] and self.counts() == before["bag"],
                   "pending_paid: he says %r and ends (a box shown %s), no request 1 sent (pstat 93 %#x, marker 0x55), "
                   "purse and bag as before" % (self.spec["lines"].get("busy"), box, self.pstat(93)))
        self.evolved(pick)

    def sukamon_backup(self):
        rookie, pre = self.cur(), self.stats()
        self.check(self.level(rookie) == 3 and 0x27 in self.lst(4), "the card's Rookie %d, and Sukamon is sold" % rookie)
        self.set_pstat(5, 0x0D)                           # a stale backup: another species, other stats, a high bar
        self.g.d.write_bytes(struct.pack("<6h", 4321, 4321, 432, 432, 432, 432), SUKA_BACKUP)
        self.poke16(VIRUS, 15)
        purse, bag = self.stock_up(3)
        self.to_picker(3)
        i = self.lst(4).index(0x27)
        target = self.pick_at(i // 3, i % 3)
        self.confirm(target, 0, wait=False)
        self.evolved(0x27)
        backup = list(struct.unpack("<6h", self.g.d.read(SUKA_BACKUP, 12)))
        self.check(self.pstat(5) == rookie and backup == pre and self.i16(VIRUS) == 0,
                   "sukamon_backup: pstat 5 %d (want %d), backups %s (want %s), virus bar %d (want 0)"
                   % (self.pstat(5), rookie, backup, pre, self.i16(VIRUS)))
        suka = self.stats()
        want = self.formula(suka, self.gains(rookie), cur=0x27)
        self.g.set("script_sync_bit", 1)                  # partner.c:1153-1157: EVOLUTION_TARGET = pstat 5, state 13
        self.g.set("evolution_target", self.pstat(5))
        self.g.set_atomic(("tamer_state", 6), ("tamer_substate", 0))
        self.g.set_atomic(("partner_state", 13), ("partner_sub_state", 0))
        self.evolved(rookie)
        self.check(self.cur() == rookie and self.stats() == want,
                   "sukamon_backup: cured, the partner is %d again with %s (want %s; before the purchase %s)"
                   % (self.cur(), self.stats(), want, pre))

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
        self.talk()                                       # through the menu's Evolve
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
        print("EVOFIX evo-item-fix unticked", flush=True)
        evl = []
        target, before = self.buy(before_confirm=lambda: self.g.d.write_bytes(b"\x01", EVOITEM), evl=evl)
        want = EVL_STOCK
        self.check(bool(evl) and set(evl) == {want}, "EVL_REL.BIN %#x held %s while resident (%s expected): the fix is %s"
                   % (EVL_SITE, sorted({"%08X" % w for w in evl}), "%08X" % want, "off"))
        self.gains_arrived(target, before)
        # then an evolution started the way natural evolution starts it (tickConditions' tail), into an Ultimate
        nxt = self.lst(self.level(self.cur()) + 1)[0]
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
            t = max(self.lst(level), key=lambda s: mmd[115 if s == 114 else s])   # 114 is 115's record (roster)
            print("LARGEST level %d: %d (%s, %d B of MMD)" % (level, t, self.name(t).decode("ascii", "backslashreplace"), mmd[115 if t == 114 else t]),
                  flush=True)
            self.force(t)


class Route:
    """The route's modes (plan Task 3): walk, saves, off. Steps check through `check`, which stops the mode on a FAIL."""

    def __init__(self, a, g, f, check, shot, spec, out, cards, card_dir, src):
        self.a, self.g, self.f, self.check, self.shot, self.spec = a, g, f, check, shot, spec
        self.out, self.cards, self.card_dir, self.src = out, cards, card_dir, src
        self.host, self.town, self.screens = spec["host"], spec["town"], spec["screens"]
        self.vec = {}

    def bound(self, sc):
        return bound(self.g, sc)

    def row(self, sc):
        return bind(self.g, self.f, self.check, sc)

    def run(self):
        getattr(self, self.a.mode)()

    def pos(self):
        return self.f.pos(TAMER)

    def arrived(self, row, at, what):
        f, g = self.f, self.g
        ok = f.wait_for(lambda: f.screen() == row and g.tamer_state == 0, 120)
        g.advance(20)
        p = self.pos()
        self.check(ok and p is not None and (p[0], p[2]) == (at[0], at[2]), "%s: on map %s at %s (now %s)" % (what, row, at, p))

    def settled_on(self, row):
        f, g = self.f, self.g
        ok = f.wait_for(lambda: f.screen() == row and g.tamer_state == 0, 120)
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        g.advance(120)                                 # the field menu takes input once the arrival has settled
        self.check(ok, "on map %s, in control" % row)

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

    def leave(self, target, row_to, what, vec=None, lines=None):
        """Walk onto the strip at `target`, to map `row_to`: a market screen's row the screen it leaves (or the host's
        load, for a door) bound already. With `lines`, the arrival's boxes are pressed through and the texts of
        `lines` they showed kept in self.boxes (Field.press_boxes)."""
        f, g = self.f, self.g
        self.check(row_to is not None, "%s: the map ahead is bound before the walk" % what)
        ok = f.go(tuple(target), lambda: f.screen() == row_to or g.tamer_state == 5, vec=vec or self.vec)
        if lines is not None:
            f.wait_for(lambda: f.screen() == row_to, 60)
            self.boxes = f.press_boxes(lines)
        self.check(ok and f.wait_for(lambda: f.screen() == row_to and g.tamer_state == 0, 120),
                   "%s: walked onto map %s" % (what, row_to))

    def through(self, who, row_to, lines=None):
        """From a host's return spawn onto its new strip, the pad calibrated there with short steps."""
        self.arrived(who["row"], who["spawn"], "the return spawn on %s" % who["file"])
        self.leave(who["strip"], row_to, "through the new way on %s" % who["file"], self.short_calibrate(), lines)

    def files(self, sc):
        """The game runs on this screen's folder files (screen.map, screen.tfs; the staged copy is checked equal)."""
        self.f.loaded_files(sc, os.path.join(self.src, FOLDER, "maps", sc["name"].lower()), "screen")

    def screen_checks(self, sc):
        """Arrived at spawn 0: the files, the backdrop (or the 21:9 edges), the three floor spots."""
        f = self.f
        self.arrived(self.bound(sc), sc["spawn"][0], "%s, walking in" % sc["name"])
        self.files(sc)
        if self.a.wide:
            self.g.advance(60)
            f.slivers("wide_" + sc["name"], sc["backdrop"], sc["name"])
        else:
            self.shot(sc["name"])
        if not self.vec:                               # one camera for all five screens
            self.vec.update(f.calibrate())
        for t in sc["walk"]:
            self.check(f.go(tuple(t), lambda: f.near(*t), limit=60, vec=self.vec) and f.screen() == self.bound(sc),
                       "%s: walked to %s (at %s)" % (sc["name"], t, self.pos()))

    def walk(self):
        g, f, scs = self.g, self.f, self.screens
        listed = map_rows(g)
        self.check(sorted(listed) == POOL, "`content map rows` lists the pool %s (is %s enabled?)" % (sorted(listed), PACKAGE))
        g.warp(self.host["row"], self.host["exit"])
        self.check(self.bound(scs[0]) in POOL, "the %s load bound %s to pool row %s (its door)"
                   % (self.host["file"], scs[0]["key"], self.bound(scs[0])))
        self.through(self.host, self.bound(scs[0]))
        hideout = scs[:4]
        for i, sc in enumerate(hideout):
            self.screen_checks(sc)
            if sc["strip_fwd"]:
                self.leave(sc["strip_fwd"], self.bound(hideout[i + 1]), "%s, the forward strip" % sc["name"])
        for i in range(len(hideout) - 1, -1, -1):      # and all the way back
            sc = hideout[i]
            at = sc["spawn"][0]
            f.go((at[0], at[2]), lambda: f.near(at[0], at[2]), limit=60, vec=self.vec)
            row_to = self.bound(hideout[i - 1]) if i else self.host["row"]
            self.leave(sc["strip_back"], row_to, "%s, the strip back" % sc["name"])
            if i:
                self.arrived(row_to, hideout[i - 1]["spawn"][2], "%s, walking back" % hideout[i - 1]["name"])
            else:
                self.arrived(row_to, self.host["spawn"], "out at the rock fall on %s" % self.host["file"])
        shot_out = self.shot("out")
        print("SHOT out at the host: %s" % shot_out, flush=True)
        room = scs[4]
        g.warp(self.town["row"], self.town["exit"])
        self.check(self.bound(room) in POOL, "the %s load bound %s to pool row %s (its door)"
                   % (self.town["file"], room["key"], self.bound(room)))
        self.through(self.town, self.bound(room))
        self.screen_checks(room)
        self.leave(room["strip_back"], self.town["row"], "%s, the way back" % room["name"])
        self.arrived(self.town["row"], self.town["spawn"], "out at the door on %s" % self.town["file"])
        self.shot("town")

    def save(self, what, who, hour=12):
        """Save Anywhere here; the card must name `who`'s row, save exit and return spawn, and no pool row."""
        def judge(s0, main_state, at):
            pool = any(s0[i] in POOL for i in (0x49A, 0x49B)) or any(s0[i] in POOL for i in range(0x24, 0x24 + 0x190, 4))
            self.check(main_state == 1 and s0[0x49A] == who["row"] and s0[0x49C] == who["save_exit"] and not pool,
                       "%s: card names map %d exit %d (before: map %d exit %d), no pool row"
                       % (what, s0[0x49A], s0[0x49C], s0[0x49B], s0[0x49D]))
            self.check(tuple(at) == tuple(who["spawn"][:3]), "%s: card position %s is %s's return spawn"
                       % (what, tuple(at), who["file"]))
        self.f.save_here(self.card_dir, self.out, judge, hour=hour)

    def saves(self):
        g, f, scs = self.g, self.f, self.screens
        g.warp(self.host["row"], self.host["exit"])
        self.through(self.host, self.bound(scs[0]))
        for i, sc in enumerate(scs):
            if i:
                g.warp(self.row(sc), 0)                # the walk test covers the way through
            self.settled_on(self.bound(sc))
            self.save("saved inside %s" % sc["name"], self.town if i == 4 else self.host)
            self.check(f.screen() == self.bound(sc), "%s: play stays on map %s after the save" % (sc["name"], self.bound(sc)))
        f.keep_card("market-inside", self.cards, self.out)
        room = scs[4]                                  # out through the door: the live previous screen is its row
        self.vec.update(f.calibrate())
        self.leave(room["strip_back"], self.town["row"], "%s, the way back" % room["name"])
        self.settled_on(self.town["row"])
        live = g.d.read(PREVIOUS_SCREEN, 1)[0]
        self.check(live in POOL and live == self.bound(room), "next door, the live game names the back room: previous "
                   "screen %d" % live)
        self.save("saved out in %s" % self.town["file"], self.town)

    def off(self):
        f, g = self.f, self.g
        saved = json.load(open(os.path.join(self.out, "saved_pos_market-inside.json")))
        p = self.pos()
        self.shot("off")
        listed = map_rows(g)
        held = [k for k in listed.values() if k.startswith(PACK_ID + ":")]
        self.check(sorted(listed) == POOL and not held, "the market is off: `content map rows` lists the pool %s and no "
                   "row holds a market screen (%s)" % (sorted(listed), held))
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
        time.sleep(5)                                  # a liveness check: a slow host runs well under 60 fps
        f1 = g.d.frame()
        self.check(f1 > f0 + 60, "game running (%d frames in 5 s, game state %d, tamer state %d)"
                   % (f1 - f0, f.gstate(), g.tamer_state))

    def old_card(self):
        """A card the old package wrote, MetalEtemon recruited (631 set). old_card: saved in the hideout, so it names
        GCAN07 exit 0 at the rock fall's spawn; CONTINUE resumes there, the GCAN07 load bound BMHD1. old_card_room: saved
        in the back room, ROOM07 exit 0 at the door's spawn. Either way the back room shows MetalEtemon without his goon,
        and his talk 6 is the service: served as script 252, the responder names the price and the picker opens."""
        f, g, room, trig = self.f, self.g, self.screens[4], self.spec["haul"]["trigger"]
        at = self.town if self.a.mode == "old_card_room" else self.host
        self.settled_on(at["row"])
        p = self.pos()
        self.check(p is not None and abs(p[0] - at["spawn"][0]) <= 100 and abs(p[2] - at["spawn"][2]) <= 100,
                   "CONTINUE put the tamer on map %d at the save's spawn %s (%s)" % (at["row"], at["spawn"], p))
        self.check(f.trigger(trig), "the card's trigger %d carried over" % trig)
        # a save that took the haul before Phase C (no record: dw.market's boss_disk clear) meets the catch-up
        self.check(content_flag(g, *DISK_FLAG) == 0, "%s %s is clear on the old card" % DISK_FLAG)
        f.set_bag([])                                  # room for the disk
        g.d.write_bytes(bytes(TEXT_LINES[1]), TEXT_LINES[0])
        lines = list(CATCHUP_GOT) + ["Your bag is full."]
        if at is self.host:
            self.check(self.bound(self.screens[0]) in POOL, "the GCAN07 load bound %s to pool row %s (its rock fall)"
                       % (self.screens[0]["key"], self.bound(self.screens[0])))
            g.warp(self.town["row"], self.town["exit"])
            self.through(self.town, self.bound(room), lines)
        else:
            self.check(self.bound(room) in POOL, "the %s load bound %s to pool row %s (its door)"
                       % (self.town["file"], room["key"], self.bound(room)))
            self.leave(self.town["strip"], self.bound(room), "through the door on %s" % self.town["file"],
                       self.short_calibrate(), lines)
        disk = bound_value(os.path.join(self.out, "%s.log" % self.a.mode), DISK)
        bag = {t: n for t, n in zip(f.bag()[:30], f.bag()[30:60]) if t != 0xFF}
        self.check(self.boxes == list(CATCHUP_GOT) and disk is not None and bag == {disk: 1}
                   and content_flag(g, *DISK_FLAG) == 1,
                   "the catch-up: BMBR1's arrival showed %s, the bag holds %s x1 alone (item value %s: %s), %s %s set"
                   % (self.boxes, DISK, disk, bag, *DISK_FLAG))
        self.arrived(self.bound(room), room["spawn"][0], "%s, walking in" % room["name"])
        self.settled_on(self.bound(room))
        self.shot("bmbr1")
        self.models_loaded(4)
        boss = [r for r in room["cast"] if r["role"] == "boss"]
        self.check([m["species"] for m in self.placed(4)] == [r["species"] for r in boss],
                   "the back room shows MetalEtemon alone: %s" % [m["species"] for m in self.placed(4)])
        folder = os.path.join(self.src, FOLDER, "maps", room["name"].lower())
        s = Spike(self.a, g, f, self.check, self.shot, dict(self.spec, row=self.bound(room), name=room["name"],
                                                             cast=boss), lambda when: None, f.calibrate(), folder,
                  menu=(self.spec["menu"]["boss"], EVOLVE))
        level = s.level(s.cur())
        self.check(1 <= level <= 4, "the card's partner (%d) can buy: level %d" % (s.cur(), level))
        served = lambda: {c["name"]: c["count"] for c in g.d.cmd("mod_counters")["counters"]}.get(  # noqa: E731
            "content.serve.service", 0)
        n = served()
        s.stock_up(level)
        page = s.to_picker(level)                      # the responder answered the open, the price, Deal: the picker
        self.check(served() > n and page, "his talk 6 is the service: content.serve.service %d -> %d, the picker shows %s"
                   % (n, served(), page))
        g.route("4:triangle,20:none")
        self.check(s.over(), "Triangle leaves the picker and ends the talk, play in control")

    old_card_room = old_card

    def shelf(self):
        """The Tech Disk shelf (Task 5, ruling P7) on a fresh card, 631 clear: the goon's menu, Tech Disks, the buy list
        is exactly the nine shelf disks at their item.toml prices (pstat 46 = 1). Betamon buys frost_burst_disk (-3000)
        and arc_cannon_disk (-9000); the frost disk teaches Frost Burst (one LEARNED_EXTRA bit, the log's `taught`); the
        arc disk is refused (head shake, kept, no bit, the log's `cannot learn`) and sells back for half, 4500. The
        market's haul disk (`content item give`) sits beside it in the sell list without the sellable flag, and Cross on
        it opens no amount box (R7). Then 631 and boss_disk set: MetalEtemon's menu opens Evolve (the picker) and Tech
        Disks (the list)."""
        import tomllib
        import types
        import gen_moves
        import verify_items as I
        from verify_content import ARENA, L, setup
        from verify_item_effects import EXTRA, teach_feed
        from verify_moves import no_poop
        f, g, check, room, trig = self.f, self.g, self.check, self.screens[4], self.spec["haul"]["trigger"]
        log = os.path.join(self.out, "%s.log" % self.a.mode)
        disks = [gen_moves.disk_key(k) for k in gen_moves.SHELF]
        items = os.path.join(self.src, "..", "..", gen_moves.PACKAGE, "1.0.0", gen_moves.FOLDER, "items")
        price = {d: tomllib.load(open(os.path.join(items, d.split("/")[1], "item.toml"), "rb"))["price"] for d in disks}
        purse = lambda: f.i32(MONEY)                                                       # noqa: E731
        word = lambda v: struct.unpack("<i", g.d.read(ARENA + L["CONTENT_OFF_ITEM_PARA"] + 32 * v + 0x14, 4))[0]  # noqa: E731
        bits = lambda: sum(bin(b).count("1") for b in g.d.read(EXTRA, 2048))           # noqa: E731
        bag = lambda: {t: n for t, n in zip(f.bag()[:30], f.bag()[30:60]) if t != 0xFF}  # noqa: E731

        check(not f.trigger(trig), "trigger %d is clear on the fresh card" % trig)
        v = self.row(room)
        g.warp(v, 0)
        self.settled_on(v)
        self.models_loaded(4)                                  # the goon alone
        goon = next(r for r in room["cast"] if r["role"] != "boss")
        setup(g, BETAMON)
        no_poop(g)
        check(g.partner_type == BETAMON, "the partner is Betamon (%d)" % g.partner_type)
        f.set_bag([])
        g.d.write_bytes(struct.pack("<i", 20000), MONEY)
        sspec = dict(self.spec, row=v, name=room["name"])
        vec = f.calibrate()                                    # once, at the arrival: a later one can start off

        def shelf(who, rows, kind=0):
            """Talk to `who`, take Tech Disks on his menu, then Buy (kind 0) or Sell (1): the list is up."""
            g.d.write_bytes(bytes([0xFF]), I.ITEM_MENU_TYPE)
            Spike(self.a, g, f, check, self.shot, dict(sspec, cast=[who]), lambda w: None, vec, None,
                  menu=(rows, DISKS)).talk()
            ok = I.routine_until(f, lambda: I.list_open(g, kind), choose=lambda: I.pick(g, kind))
            g.advance(20)
            return ok

        def buy_list(who, rows, what):
            ok = shelf(who, rows)
            f.wait_for(lambda: None not in [bound_value(log, d) for d in disks], 10)
            values = [bound_value(log, d) for d in disks]
            listed = I.pane(g, I.ITEM_MENU_LEFT) or []
            check(ok and [t for t, _ in listed] == values and f.pstat(46) == 1
                  and [word(t) for t in values] == [price[d] for d in disks],
                  "%s: the buy list is the nine shelf disks %s (values %s, listed %s), priced %s (want %s), pstat 46 %d, "
                  "screenshot %s" % (what, gen_moves.SHELF, values, listed, [word(t) for t in values if t is not None],
                                     [price[d] for d in disks], f.pstat(46), self.shot("list_" + what.split()[0])))
            return values

        def close(what):
            I.leave_routine(f)
            g.advance(10)
            check(f.i32(IS_SCRIPT_PAUSED) == 1 and f.pstat(46) == 0 and not f.trigger(0x180),
                  "%s: closed, pstat 46 0, trigger 0x180 clear" % what)

        def amount(pane, row):
            """Row `row` of the open pane, one bought or sold: (the amount box's unit price, the purse's change)."""
            m0, took = purse(), None
            if I.pane_to(g, pane, row):
                I.press(g, "cross", 30)
                check(f.wait_for(lambda: I.box_state(g, 3) == 1, 10), "the amount box is up for row %d" % row)
                took = f.i32(SHOP_ITEM_PRICE)
                I.press(g, "cross", 30)
                f.wait_for(lambda: purse() != m0, 10)
            return took, purse() - m0

        # 1-2: the goon's shelf; Betamon buys both disks
        values = buy_list(goon, self.spec["menu"]["goon"], "goon")
        frost, arc = (values[disks.index(gen_moves.disk_key(k))] for k in ("frost_burst", "arc_cannon"))
        for d, t in ((gen_moves.disk_key("frost_burst"), frost), (gen_moves.disk_key("arc_cannon"), arc)):
            check(I.routine_until(f, lambda: I.list_open(g, 0), choose=lambda: I.pick(g, 0)), "the buy list is up for %s" % d)
            g.advance(20)                                      # a purchase ends at the routine's Buy/Sell choice
            took, paid = amount(I.ITEM_MENU_LEFT, values.index(t))
            check(took == price[d] and paid == -price[d] and bag().get(t) == 1,
                  "%s bought: the amount box took %s, the purse changed %d (want -%d), the bag holds %s"
                  % (d, took, paid, price[d], bag()))
        close("after buying")
        f.check = lambda cond, msg: check(cond, msg) or True      # verify_items' bag helpers branch on check's answer
        r = types.SimpleNamespace(g=g, f=f, check=f.check, shook=False)
        b0, at = bits(), len(open(log, errors="replace").read())
        got = teach_feed(r, f.bag()[:30].index(frost))
        taught = re.findall(r"dw\.content: (taught .*)", open(log, errors="replace").read()[at:])
        check(got is not None and not r.shook and got[1] == got[0] - 1 and bits() == b0 + 1
              and taught == ["taught dw.moves:move/frost_burst (item %s)" % gen_moves.disk_key("frost_burst")],
              "Betamon used frost_burst_disk: %s (head shake %s), LEARNED_EXTRA bits %d -> %d, the log %s"
              % (got, r.shook, b0, bits(), taught))
        # 3: arc_cannon_disk refused and kept, then sold back for half
        b0, at = bits(), len(open(log, errors="replace").read())
        got = teach_feed(r, f.bag()[:30].index(arc))
        refused = re.findall(r"dw\.content: refused %s: (.*)" % re.escape(gen_moves.disk_key("arc_cannon")),
                             open(log, errors="replace").read()[at:])
        check(got is not None and r.shook and got[1] == got[0] and bag().get(arc) == 1 and bits() == b0
              and any("cannot learn dw.moves:move/arc_cannon" in x for x in refused),
              "Betamon used arc_cannon_disk: refused %s (head shake %s), kept %s, bits %d -> %d, the log %s"
              % (got, r.shook, bag(), b0, bits(), refused))
        # R7: the market's haul disk (droppable = false) beside it: listed unflagged, and the shop will not buy it
        named(g, "mod_cmd", name="content", args="item give %s 1" % DISK)
        f.wait_for(lambda: bound_value(log, DISK) in bag(), 10)
        meteor = bound_value(log, DISK)
        check(meteor is not None and bag().get(meteor) == 1, "%s given: value %s, the bag %s" % (DISK, meteor, bag()))
        ok = shelf(goon, self.spec["menu"]["goon"], kind=1)
        right = I.pane(g, I.ITEM_MENU_RIGHT) or []
        row = next((i for i, (t, _) in enumerate(right) if t == arc), None)
        check(ok and row is not None, "Sell: the list is up, the arc disk on row %s (%s)" % (row, right))
        flag = {t: n & 0x80 for t, n in right}
        mrow = next((i for i, (t, _) in enumerate(right) if t == meteor), None)
        check(mrow is not None and flag.get(meteor) == 0 and flag.get(arc) == 0x80,
              "Sell: the haul disk is listed on row %s unflagged (not sellable), the arc disk flagged 0x80 (%s)"
              % (mrow, right))
        m0 = purse()
        if mrow is not None and I.pane_to(g, I.ITEM_MENU_RIGHT, mrow):
            I.press(g, "cross", 30)
        g.advance(30)
        check(I.box_state(g, 3) != 1 and purse() == m0 and bag().get(meteor) == 1,
              "the shop will not buy the haul disk: Cross on its row opens no amount box (box 3 %d), the purse %+d, "
              "the bag %s" % (I.box_state(g, 3), purse() - m0, bag()))
        took, gain = amount(I.ITEM_MENU_RIGHT, row)
        half = price[gen_moves.disk_key("arc_cannon")] // 2
        check(took == half == 4500 and gain == half and arc not in bag(),
              "arc_cannon_disk sold: the amount box took %s, the purse gained %d (want %d), the bag %s"
              % (took, gain, half, bag()))
        close("after selling")
        # 4: MetalEtemon recruited, the haul's disk had (no catch-up box): his menu opens Evolve and Tech Disks
        f.set_trigger(trig)
        check(set_content_flag(g, f, *DISK_FLAG), "%s %s set, as a save that has the haul's disk" % DISK_FLAG)
        g.warp(self.row(room), 0)
        self.settled_on(self.bound(room))
        self.models_loaded(4)                                  # MetalEtemon alone
        boss = next(r for r in room["cast"] if r["role"] == "boss")
        s = Spike(self.a, g, f, check, self.shot, dict(sspec, row=self.bound(room), cast=[boss]), lambda w: None,
                  f.calibrate(), None, menu=(self.spec["menu"]["boss"], EVOLVE))
        level = s.level(s.cur())
        s.stock_up(level)
        page = s.to_picker(level)
        check(page == s.lst(level + 1)[:self.spec["page"]], "MetalEtemon's Evolve opens the picker: %s" % page)
        g.route("4:triangle,20:none")
        check(s.over(), "Triangle leaves the picker and ends the talk")
        buy_list(boss, self.spec["menu"]["boss"], "MetalEtemon")
        close("MetalEtemon's shelf")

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
            self.through(self.host, self.bound(scs[0]))
        else:
            g.warp(self.row(scs[i - 1]), 2)
            self.settled_on(self.bound(scs[i - 1]))
            self.leave(scs[i - 1]["strip_fwd"], self.bound(scs[i]), "%s, the forward strip" % scs[i - 1]["name"])
        self.arrived(self.bound(scs[i]), scs[i]["spawn"][0], "%s, walking in" % scs[i]["name"])
        self.settled_on(self.bound(scs[i]))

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
        row, at = (self.host["row"], self.host["spawn"]) if i == 0 else (self.bound(self.screens[i - 1]), self.screens[i - 1]["spawn"][2])
        self.f.flee(row, (at[0], at[2]))
        self.check(self.f.pstat(0xFA) == 0, "flee_clears_predefined: %s, pstat 0xFA reads %d on map %s"
                   % (what, self.f.pstat(0xFA), row))
        self.settled_on(row)

    def lose(self, i):
        self.g.d.write_bytes(bytes([3]), PARTNER_LIVES)    # a loss costs a life; the last one would end in death
        self.f.lose(self.bound(self.screens[i]))

    def fights(self):
        g, f, scs = self.g, self.f, self.screens
        for i, sc in enumerate(scs):
            g.warp(self.row(sc), 0)
            self.settled_on(self.bound(sc))
            if not self.vec:
                self.vec.update(f.calibrate())
            self.models_loaded(i)
        pair = [r for r in self.placed(1) if r["role"] == "regular" and r["group"] == 1]
        self.check(len(pair) == 2, "BMHD2 has a regular pair: %s" % [r["slot"] for r in pair])
        self.come_in(1)
        self.talk(1, pair[0])
        f.win_group([m["slot"] for m in pair], sum(m["bits"] for m in pair), self.bound(scs[1]))
        self.leave(scs[1]["strip_back"], self.bound(scs[0]), "BMHD2, the strip back")
        self.arrived(self.bound(scs[0]), scs[0]["spawn"][2], "BMHD1, walking back")
        self.settled_on(self.bound(scs[0]))
        self.leave(scs[0]["strip_fwd"], self.bound(scs[1]), "BMHD1, the forward strip")
        self.settled_on(self.bound(scs[1]))
        for m in pair:
            n = f.npc(m["slot"])
            self.check(bool(n) and n["on_map"] == 1 and n["hp"] == m["hp"], "BMHD2: the pair is back after walking out "
                       "and in (slot %d: %s)" % (m["slot"], n))
        self.talk(1, pair[0])
        self.back_at(1, "BMHD2's pair")
        self.leave(scs[0]["strip_fwd"], self.bound(scs[1]), "BMHD1, back to BMHD2")
        self.settled_on(self.bound(scs[1]))
        self.talk(1, pair[0])
        self.lose(1)
        self.come_in(0)                                # BMHD1's flee goes back to the stock host
        self.talk(0, [r for r in self.placed(0) if r["role"] == "regular"][0])
        self.back_at(0, "BMHD1's pair, onto %s" % self.host["file"])

    def boss(self):
        g, f, scs, spec = self.g, self.f, self.screens, self.spec
        haul, sc = spec["haul"], scs[3]
        r = next(m for m in sc["cast"] if m["role"] == "boss")
        g.warp(self.row(scs[0]), 0)
        self.settled_on(self.bound(scs[0]))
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
        # into BMHD4 straight from the host, so his fled fight lands on stock GCAN07, whose arrival leaves 0xFA alone:
        # dw.content's generic stale-0xFA clear (no script running, on the field) clears it there
        stale = lambda: next((c.get("count", 0) for c in g.d.cmd("mod_counters").get("counters", [])
                              if c.get("name") == "content.map.stale_fa_cleared"), 0)
        g.warp(self.host["row"], self.host["exit"])
        self.settled_on(self.host["row"])
        g.warp(self.row(sc), 0)
        self.settled_on(self.bound(sc))
        self.check(g.d.read(PREVIOUS_SCREEN, 1)[0] == self.host["row"], "on BMHD4 straight from %s (the screen before "
                   "%d)" % (self.host["file"], g.d.read(PREVIOUS_SCREEN, 1)[0]))
        n0 = stale()
        self.talk(3, r)
        # the flee lands on GCAN07's spawn for the exit the warp in used (0), not on the hideout's return spawn
        self.f.flee(self.host["row"], GCAN07_EXIT0)
        self.check(self.f.pstat(0xFA) == 0, "flee_clears_predefined: MetalEtemon, onto %s, pstat 0xFA reads %d"
                   % (self.host["file"], self.f.pstat(0xFA)))
        self.settled_on(self.host["row"])
        self.check(stale() > n0, "the generic clear did it: content.map.stale_fa_cleared %d -> %d" % (n0, stale()))
        g.warp(self.row(scs[2]), 2)
        self.settled_on(self.bound(scs[2]))
        self.leave(scs[2]["strip_fwd"], self.bound(sc), "BMHD3, back to BMHD4")
        self.settled_on(self.bound(sc))
        self.check(bool(haul["items"]), "spec.json names the haul: %s" % haul)
        items = {t for t, _ in haul["items"]}
        need = len(items) + 1                              # the stock kinds and the disk
        fillers = [(t, 1) for t in range(128) if t not in items][:size - need + 1]
        counts = lambda b: {t: n for t, n in zip(b[:30], b[30:60]) if t != 0xFF}

        def win(bag, paid):
            """Back in from BMHD3, the bag set to `bag`, a win that pays `paid` bits in all: the bag before and after."""
            self.come_in(3)
            f.set_bag(bag)
            before = f.bag()
            self.talk(3, r)
            f.win_group([r["slot"]], paid, self.bound(sc))
            return before, f.bag()

        before, after = win(fillers, r["bits"])             # a slot short: the last give fails, his battle bits only
        self.check(after == before and not f.trigger(haul["trigger"]), "haul_bag_full: %d free slots for %d kinds, the win "
                   "leaves the bag as it was (%s) and trigger %d clear" % (size - len(fillers), need,
                                                                          "same" if after == before else counts(after),
                                                                          haul["trigger"]))
        # the full box prints pstat 90 ("Needs {free} free slots", the compiler's scratch, docs/GAME.md 6.2): the kinds
        # the bag lacked, every one of the haul's here, the disk counted
        self.check(f.pstat(90) == need, "haul_bag_full: the full box counted %d kinds the bag lacked (pstat 90 = %d)"
                   % (need, f.pstat(90)))
        self.leave(sc["strip_back"], self.bound(scs[2]), "BMHD4, the strip back")
        self.settled_on(self.bound(scs[2]))
        self.leave(scs[2]["strip_fwd"], self.bound(sc), "BMHD3, the forward strip")
        self.settled_on(self.bound(sc))
        n = f.npc(r["slot"])
        self.check(bool(n) and n["on_map"] == 1 and n["type"] == r["species"], "haul_bag_full: MetalEtemon is back on "
                   "row %s after walking out and in (%s)" % (self.bound(sc), n))
        before, after = win(fillers[:-1], r["bits"] + haul["bits"])
        disk = bound_value(os.path.join(self.out, "%s.log" % self.a.mode), DISK)
        want = dict(counts(before))
        for t, k in haul["items"] + [[disk, 1]]:
            want[t] = want.get(t, 0) + k
        self.check(counts(after) == want and f.trigger(haul["trigger"]), "the slots freed, a win: the bag gained %s "
                   "and %s (item value %s; now %s), trigger %d set" % (haul["items"], DISK, disk, counts(after),
                                                                      haul["trigger"]))
        script = g.d.read(MAP_SCRIPT_BUFFER, 0x4000)
        self.check(wide(haul["exit"]) in script and wide(DISK_LINE) in script, "his exit line %r and %r are in the "
                   "script BMHD4 ran" % (haul["exit"], DISK_LINE))
        def one_disk(where):
            self.check(counts(f.bag()) == counts(after), "%s: one %s, the bag as the win left it (%s)"
                       % (where, DISK, counts(f.bag())))
        self.leave(sc["strip_back"], self.bound(scs[2]), "BMHD4, the strip back")
        self.settled_on(self.bound(scs[2]))
        self.leave(scs[2]["strip_fwd"], self.bound(sc), "BMHD3, the forward strip")
        self.settled_on(self.bound(sc))
        self.models_loaded(3)                              # 631 set: no MetalEtemon, his model not loaded
        one_disk("BMHD4 again")                            # a new save that won the haul: no arrival adds a disk
        self.shot("recruited_bmhd4")
        room = scs[4]
        g.warp(self.town["row"], self.town["exit"])
        self.through(self.town, self.bound(room))
        self.arrived(self.bound(room), room["spawn"][0], "%s, walking in" % room["name"])
        self.settled_on(self.bound(room))
        self.models_loaded(4)
        self.check([m["species"] for m in self.placed(4)] == [r["species"]], "the back room shows MetalEtemon alone: %s"
                   % [m["species"] for m in self.placed(4)])
        one_disk("the back room")
        self.shot("recruited_bmbr1")

    def item_ultimates(self):
        """Stock, roster off: --species started as natural evolution starts one (a Champion then aged to evoTimer 150
        with every requirement of its first EVOLUTION_PATHS target met, to see what it picks), a fight with BMHD2's
        first pair, a save there, then Continue on a second launch: the partner is that species, idle, and walks."""
        g, f, t, check = self.g, self.f, self.a.species, self.check
        lv = lambda sp: g.d.read(f.species + sp * 52 + 29, 1)[0]

        def settle_evolution(what):
            end = time.time() + 120
            while time.time() < end and not (g.partner_state == 1 and g.tamer_state == 0
                                             and f.i32(IS_SCRIPT_PAUSED) == 1 and g.evolution_target == -1):
                if g.tamer_state in BOX_STATES:            # the Tamer level award
                    g.route("4:cross,30:none")
                time.sleep(0.3)
            print("PARTNER %s: species %d (level %d), partner state %d, tamer state %d, EVOLUTION_TARGET %d" % (
                what, f.i32(PARTNER), lv(f.i32(PARTNER)), g.partner_state, g.tamer_state, g.evolution_target), flush=True)
        check(struct.unpack("<I", g.d.read(ROSTER_DETECT, 4))[0] != ROSTER_DETECT_WORD, "the Expanded Roster is off")
        g.set("script_sync_bit", 1)
        g.set("evolution_target", t)
        g.set_atomic(("tamer_state", 6), ("tamer_substate", 0))
        g.set_atomic(("partner_state", 13), ("partner_sub_state", 0))
        settle_evolution("started as %d" % t)
        check(f.i32(PARTNER) == t and g.partner_state == 1, "the partner is %d" % t)
        if lv(t) == 4:                                     # a Champion: its natural branch reads EVOLUTION_PATHS[t - 1]
            row = struct.unpack("<11b", g.d.read(EVO_PATHS["stock"][0] + (t - 1) * 11, 11))
            first = next(c for c in row[5:] if c != -1)
            req = struct.unpack("<13hBB", g.d.read(0x8012ABEC + 28 * first, 28))   # EVO_REQ_DATA[first]
            g.d.write_bytes(struct.pack("<4h", 999, 999, 999, 999), BASE)
            g.d.write_bytes(struct.pack("<2h", 9999, 9999), BASE + 0x10)
            g.d.write_bytes(struct.pack("<h", req[8]), PARA + 0x42)               # weight
            g.d.write_bytes(struct.pack("<h", 0 if req[14] & 0x10 else max(req[7], 0)), PARA + 0x52)   # care mistakes
            g.d.write_bytes(struct.pack("<h", 150), PARA + 0x56)
            print("AGED %d at evoTimer 150: its EVOLUTION_PATHS row (index %d, the table has 62) reads %s; first target "
                  "%d's requirements met" % (t, t - 1, list(row), first), flush=True)
            g.advance(900)
            settle_evolution("after evoTimer 150")
            now = f.i32(PARTNER)
            check(now == t, "a %d at evoTimer 150 stays itself (now %d, level %d)" % (t, now, lv(now)))
        sc = self.screens[1]
        g.warp(self.row(sc), 0)
        self.settled_on(self.bound(sc))
        self.vec.update(f.calibrate())
        pair = [r for r in self.placed(1) if r["role"] == "regular" and r["group"] == 1]
        self.talk(1, pair[0])
        f.win_group([m["slot"] for m in pair], sum(m["bits"] for m in pair), self.bound(sc))
        self.settled_on(self.bound(sc))
        at = self.pos()
        check(f.i32(PARTNER) == t, "after the fight the partner is %d (%d)" % (t, f.i32(PARTNER)))
        wake = struct.unpack("<h", g.d.read(PARA + 8, 2))[0]     # PARTNER_PARA.wakeupHour: noon can be its bedtime
        self.save("saved on %s with %d" % (sc["name"], t), self.host, hour=(wake + 1) % 24)
        name = "ultimate_%d" % t
        f.keep_card(name, self.cards, self.out)
        g.shutdown()
        shutil.rmtree(self.cards, ignore_errors=True)
        shutil.copytree(os.path.join(self.out, "cards_" + name), self.cards)
        g = self.g = Game.launch(exe=os.path.join(self.a.build, "Digimon_World_Recompiled.exe"), port=self.a.port + 1,
                                 memcard_dir=self.cards, extra_args=["--headless-opengl"],
                                 log_path=os.path.join(self.out, "%s_continue.log" % self.a.mode))
        try:
            self.shot = lambda n: g.artifact_shot(os.path.join(self.out, "%s_%s.png" % (self.a.mode, n)))
            f = self.f = Field(g, check, self.shot)
            f.enter()
            g.settle(timeout_frames=1800)
            v = self.bound(sc)                          # the record's map line: back on BMHD2, where the save was made
            check(v in POOL, "Continue bound %s to pool row %s" % (sc["key"], v))
            self.settled_on(v)
            p = self.pos()
            check(p is not None and abs(p[0] - at[0]) <= 100 and abs(p[2] - at[2]) <= 100,
                  "Continue resumes on %s where the save was made (%s, now %s)" % (sc["name"], at, p))
            vec = f.calibrate()                         # walks the four ways
            f0 = g.d.frame()
            time.sleep(5)                               # a liveness check: a slow host runs well under 60 fps
            self.shot("continue_%d" % t)
            check(f.i32(PARTNER) == t and g.partner_state in (1, 11) and f.screen() == v
                  and any(dx or dz for dx, dz in vec.values())
                  and g.d.frame() > f0 + 60, "Continue: the partner is %d (%d, state %d: 1 normal, 11 idle) on map %d, the "
                  "tamer walks (calibrate's steps %s), the game runs" % (t, f.i32(PARTNER), g.partner_state, f.screen(),
                                                                         sorted(vec.values())))
        finally:
            g.shutdown()

    def measure(self):
        sc = self.screens[3]
        r = next(m for m in sc["cast"] if m["role"] == "boss")

        def enter():
            self.g.warp(self.row(sc), 0)
            self.settled_on(self.bound(sc))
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
    ap.add_argument("--case", choices=CASES, action="append", help="market: these cases only")
    ap.add_argument("--species", type=int, default=64, help="item_ultimates: 64, 65 or 63")
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster ticked too")
    ap.add_argument("--with-factory", action="store_true", help="the Abandoned Factory ticked too")
    ap.add_argument("--renderer", choices=("opengl", "software"), default="opengl",
                    help="the launcher's two renderers (game.toml offers no Vulkan): OpenGL headless, or Software")
    ap.add_argument("--smooth60", action="store_true", help="Smooth 60 FPS on, in a hidden window (it presents)")
    ap.add_argument("--build", default=os.path.join(root, "build-debug"))
    ap.add_argument("--port", type=int, default=4460)
    ap.add_argument("--seed", default=os.path.join(root, "saves"))
    a = ap.parse_args()
    with kept_state(a.build):
        return _run(a)


def _run(a):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(a.build, "newmap_market")
    cards = os.path.join(out, "cards")
    card_dir = cards
    os.makedirs(out, exist_ok=True)
    src = os.path.join(root, "mods", "preloaded", "packages", PACKAGE, "1.0.0")
    pkg = os.path.join(a.build, "mods", "bundled", PACKAGE, "1.0.0")
    tags = "".join(" --" + t.replace("_", "-") for t in ("roster", "wide", "with_factory", "smooth60") if getattr(a, t)) \
        + ("" if a.renderer == "opengl" else " --renderer " + a.renderer)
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
        staged = ["manifest.toml"] + [os.path.relpath(os.path.join(d, n), src) for d, _, ns in
                                      os.walk(os.path.join(src, FOLDER)) for n in ns]
        stale = [n for n in staged if not os.path.exists(os.path.join(pkg, n))
                 or open(os.path.join(src, n), "rb").read() != open(os.path.join(pkg, n), "rb").read()]
        check(not stale, "the staged package is what gen_market.py wrote (stale: %s)" % stale)
        spec = json.load(open(os.path.join(a.build, "newmap", "market", "spec.json")))
        if a.mode in ROUTE:
            check(all(k in spec for k in ("host", "town", "screens")), "spec.json has the route (host, town, screens)")
        check("menu" in spec, "spec.json has the back room's menu rows (gen_market.py --build)")
    except Stop:
        return result()
    shutil.rmtree(cards, ignore_errors=True)
    if a.mode == "off":                                # a copy of the card the back room's save left
        shutil.copytree(os.path.join(out, "cards_market-inside"), cards)
    elif a.mode in ("old_card", "old_card_room"):      # the old package's save, MetalEtemon recruited
        from verify_maps import old_dll_card
        where, trig = spec["town" if a.mode == "old_card_room" else "host"], spec["haul"]["trigger"]
        at = tuple(where["spawn"][:3]) + ((3072,) if a.mode == "old_card_room" else (1024,))  # the [save] spawns' facing
        tiles = old_dll_card(a.seed, cards, where["row"], at, triggers=(trig,))
        print("MEASURE the old card: map %d exit 0 at %s, tiles %s, trigger %d set" % (where["row"], at[:3], tiles, trig),
              flush=True)
    else:
        os.makedirs(card_dir)
        for name in ("card1.mcd", "card2.mcd"):
            if os.path.exists(os.path.join(a.seed, name)):
                shutil.copy(os.path.join(a.seed, name), card_dir)
    if not os.path.exists(os.path.join(card_dir, "card1.mcd")):
        print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
        return 2
    evofix_off = a.mode == "evofix_off"
    with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
        fh.write("format_version = 2\n" + ("" if a.mode == "off" else PKG(PACKAGE, FEATURE))
                 + (PKG("dw.vanilla.roster", "roster") if a.roster else "")
                 + (PKG("dw.newmaps.factory", "factory") if a.with_factory else "")
                 + (PKG("dw.vanilla.qol", "evo-item-fix").replace("enabled = true", "enabled = false") if evofix_off else "")
                 + (PKG("dw.vanilla.qol", "save-anywhere") if a.mode in ("saves", "item_ultimates") else "")
                 + (PKG("psx.enhancement.widescreen", "widescreen") + '[feature.values]\naspect = "21:9"\n' if a.wide else "")
                 + (PKG("dw.smooth60", "smooth60") if a.smooth60 else ""))

    log_path = os.path.join(out, "%s.log" % a.mode)
    view = ["--hidden-window"] if a.smooth60 else ["--headless", "--renderer", "software"] if a.renderer == "software" \
        else ["--headless-opengl"]
    g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port,
                    memcard_dir=cards, extra_args=view, log_path=log_path)
    shot = lambda n: (g.artifact_shot(os.path.join(out, "%s_%s.png" % (a.mode, n))),
                      os.path.join(out, "%s_%s.png" % (a.mode, n)))[1]
    f = Field(g, check, shot)
    room = spec["screens"][4]

    def heap(when):
        blocks = f.free_blocks()
        print("HEAP %s: free %d B in %d blocks, largest %d B; partner species %d"
              % (when, sum(blocks), len(blocks), max(blocks, default=0), f.i32(PARTNER)), flush=True)

    try:
        f.enter()
        g.settle(timeout_frames=1800)
        if a.mode in ROUTE:
            Route(a, g, f, check, shot, spec, out, cards, card_dir, src).run()
            raise Stop("done")
        # the spike: in the back room with MetalEtemon recruited, his talk the spike talk. The haul's Tech Disk is
        # taken as well (dw.market's boss_disk set), so BMBR1's catch-up arrival shows no box and gives nothing: these
        # modes are about the service (old_card meets the catch-up)
        f.set_trigger(spec["haul"]["trigger"])
        check(set_content_flag(g, f, *DISK_FLAG), "%s %s set, as a save that has the haul's disk" % DISK_FLAG)
        boss = next(r for r in room["cast"] if r["when"] == [spec["haul"]["trigger"], True])
        v = bind(g, f, check, room)                    # is the market enabled? its screens bind only if it loaded
        try:
            g.warp(v, 0)
        except (Dead, Wedge) as e:
            check(False, "the warp to row %d completed (%s)" % (v, e))
        check(f.wait_for(lambda: f.screen() == v and g.tamer_state == 0, 120), "on row %d (CURRENT_SCREEN %d)"
              % (v, f.screen()))
        f.wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        g.advance(120)
        shot("arrived")
        folder = os.path.join(src, FOLDER, "maps", room["name"].lower())
        f.loaded_files(room, folder, "screen")
        n = f.npc(boss["slot"])
        check(bool(n) and n["on_map"] == 1 and n["type"] == boss["species"] and f.model(boss["species"]) is not None,
              "slot %d, MetalEtemon: placed %s, model k %s" % (boss["slot"], n, f.model(boss["species"])))
        heap("on row %d, MetalEtemon recruited" % v)
        sspec = dict(spec, row=v, name=room["name"], cast=[boss], **({"fg": room["fg"]} if "fg" in room else {}))
        Spike(a, g, f, check, shot, sspec, heap, f.calibrate(), folder, menu=(spec["menu"]["boss"], EVOLVE)).run()
    except Stop:
        pass
    except (Dead, Wedge, AssertionError, RuntimeError) as e:
        fails.append("%s: %s" % (type(e).__name__, e))
        print("FAIL %s: %s" % (type(e).__name__, e), flush=True)
    finally:
        try:                                           # the backend that ran, from the runtime's own log lines
            log = open(log_path, errors="replace").read()
            want = "software" if a.renderer == "software" and not a.smooth60 else "opengl"
            check(re.search(r"renderer backend requested: %s\b" % want, log) is not None
                  and ("OpenGL context created" in log) == (want == "opengl"),
                  "the %s renderer ran (%s)" % (want, re.findall(r"renderer backend requested: [^\n]*", log)))
            if a.smooth60:
                cnt = {c["name"]: c.get("count") for c in g.d.cmd("mod_counters").get("counters", [])
                       if "smooth60" in str(c.get("name"))}
                check("temporal blending" in log and cnt.get("dw.smooth60.passes", 0) > 0,
                      "Smooth 60 FPS is active: the temporal-blending line is in the log, its counters %s" % cnt)
        except Stop:
            pass
        except (Dead, Wedge) as e:
            fails.append("%s: %s" % (type(e).__name__, e))
        g.shutdown()
    return result()


if __name__ == "__main__":
    sys.exit(main())
