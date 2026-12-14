#!/usr/bin/env python3
"""The content system in the running game (docs/INTERNALS.md 3.6): dw.content's fill, the readers, the hooks.

  parity     empty packs folder (roster off, or --roster): the arena's rows 0-179 of every relocated table equal the
             stock bytes (roster off: the disc's; roster on: the patched executable's own tables in guest RAM, rows
             the roster authors aside), the in-game stock keys equal content_check's, and with the old DIGIMON_DATA
             scribbled over after the fill the world, the partner and a battle still start, no resident code
             materialises the old table's address, and no entity has a type of 180 or more.
  hooks      roster on: each of the five entry hooks on a function with a core patch inside (loadMMD, loadMMDAsync,
             getEntityModelComponent, loadSavegame, dw.content's tickConditions) fires with native overlay code
             off (interpreted) and again once the rebuilt code runs (its interpreter count stays flat).
  overrides  a debug pack (written to build/mods/packs/dw.verify and removed after): a radius and a name with a
             two-byte glyph applied to Agumon, a 16-move override on Greymon (who keeps his finisher) refused whole;
             screenshots of the name where menus copy 14 bytes of it. Then a savestate made with the pack is loaded
             in a session without it.
  perf       CPU ms per frame under turbo on the field and in battle: --core-off (a stale off: the pre-Task-4 game),
             core on with native overlay code off (before the rebuild), core on with it (after).
  chooser_parity  [--roster] every evolution chooser's native answer against the stock body's over 2,000+ partner
             states, then the game's own decisions on both backends (docs/INTERNALS.md 3.6, "Native choosers").
  Rotating slots (docs/INTERNALS.md 3.6, "Rotating slots"), with packs/dw.test copied into build/mods/packs:
  slots_bind       binding the tester fills every row, each equal to its digimon.toml encoded here from the disc.
  slots_free       the partner holds its slot over a map load; changed away, the next map load frees it.
  savestate_slots  a slot bound after a savestate is unbound when it loads; binding again gives the same rows.
  exhaust          a generated 76-Digimon pack: 75 bind, the 76th is refused loudly and nothing changes.
  slots_evolve     Koromon at the decision hour picks the tester through a registry edge and binds it (Ruling M');
                   the Evolution Guide shows it first, binding nothing.
  Slot species on screen (docs/INTERNALS.md 3.6, "Models, textures and voices"):
  slot_rows_display  [--roster] binding the tester writes the rows that draw and name it (STD_GLYPH, STD_ICONS,
                   VS_REMAP, ORIGINAL_TYPES), each equal to the model lender's encoded here from the disc. VS_REMAP is
                   read, and written nonzero, only with the roster on.
  model_partner    the partner evolves into the tester: the async read is served, the evolution finishes and the
                   partner buffer holds AGUM.MMD exactly as the game loads it for Agumon.
  model_enemy      a debug map record places the tester on a stock screen, native overlay code off and on: its model
                   is resident in an NPC slot; a battle against it runs, and getOriginalType answers its slot value.
  texture          the tester's ALLTIM row (stock key) is in VRAM after it evolves in, and a generated pack's
                   texture.tim (file) is in VRAM when that Digimon is placed on a map.
  model_file       a generated pack's model.mmd (file), no skeleton or effect_type: warned at load (both), zeroed
                   skeleton row, served on an evolution into it, and the game keeps running.
  Saves and pack variables (docs/INTERNALS.md 3.6, "Saves and pack variables"), Save Anywhere on:
  save_load        [--roster] the tester as partner is saved: the card names a stock stand-in, the record beside it
                   the key; relaunched and Continued, the partner is the tester with the same stats, moves and
                   lifetime, its model and texture resident.
  stock_reads_card save_load's card with dw.core off and no packs: the stand-in loads and plays.
  missing_pack     save_load's card with no packs: Continue is refused naming dw.test, back on the load screen, the
                   card's bytes unchanged.
  record_mismatch  save_load's card, its record's checksums changed (a crash before the record write): the card loads
                   as it is, the stand-in, and the mismatch is reported.
  record_unreadable  save_load's card with an unreadable record: Continue refused, nothing changed; a record broken
                   mid-game is not written over by a save.
  versus           [--roster] save_load's card in Versus mode: its registration of the tester is bound on demand.
  vars             a pack variable survives a save and a load; the per-pack limit and unknown packs are refused.
  Raised flags by key (spec 3), with packs/dw.test:
  raised           [--roster] evolved into, the tester's slot reads raised (by key, and the game's own call); Panjyamon (63)
                   too (roster off by the set, on by its bank), its trigger band untouched; raised after Continue.
  raised_missing_pack  a save with the tester raised (partner Greymon) loads with no packs, its next save keeps the key;
                   with the pack back the tester is raised.
  raised_savestate a savestate from before the raise brings back "not raised", one from after it "raised"; an
                   unbound slot value reads 0 and the game's own set call writes nothing.
  raised_cross     a state from save A loaded after save B (no packs) saves A's missing-pack keys, not B's; stock 63-65
                   survive a refill (a block with another hash).
  The end to end proof (docs/CONTENT.md, "The test pack"), with packs/dw.test:
  load             the report lists dw.test:digimon/tester with no problem or refusal.
  bad_folder       a copy of the pack with a second folder naming an unknown move: refused with file and field; the
                   tester still loads and binds.
  dwmoves_load     no packs installed: dw.moves (Part 9 Phase C) is not loaded with every map off (58 techniques, no
                   implicit activation); the glade on activates it implicitly (the log says so), its 12 moves and 12
                   disks load beside the glade's folder, the moves list counts 76 on two pages and a disk given lands
                   in the bag; PKG("dw.moves", "moves") alone loads it too; the glade, the factory and the market
                   on together load it once beside their three folders.
  evolve_in        Koromon meets the tester's requirements at the decision hour: the native chooser binds it and the
                   game plays the scene to its end (no force, no savestate); model, name, control, the binding held.
  evolve_out       the tester evolves into Greymon by the native Rookie chooser: the shards stay in the arena's
                   scratch, Greymon's model loads, the next map load frees the slot.
  fight            the tester fights in the battle room: every move and the finisher play and hit (counted until the
                   battle is over, land_moves), getOriginalType answers its value, the battle is won and control returns.
  roster_parity    roster on with the pack: every species keeps its rows 0-179 (against a roster run with no packs),
                   bound or not; verify_roster_evolution.py passes with the pack installed.
  The final review's fixes:
  partner_unbound  save_load's card with a second pack pushing the tester past 16 moves: its key resolves but cannot be
                   bound, so Continue is refused as for a missing pack and no file in the card folder changes.
  moves_drop       moves past the model's animation table are dropped at the fill and the bind (the finisher kept
                   last) and warned about; the tester keeps all its moves; content_check --disc says the same.
  boot_state       a savestate from before the executable loaded, loaded in the world: refilled at initializeHeap.
  The edges the final review left open:
  refusal_state    a savestate load resets the Continue refusal state and the pending save (injected: the window is
                   shorter than a frame).
  activation_fail  a failed activation plays with no packs; a failed fallback leaves dw.content inert with an ERROR, the
                   arena still filled (DW_CONTENT_FAULT, a test seam).
  unreadable_pack  an unreadable file, then folder, in a pack: the game starts, that pack is refused, dw.test loads;
                   a file that reads short: the game starts. The arena's folder hash is the framework's formula.
  --roster turns the Expanded Roster on for every mode (stock_reads_card has none: it switches dw.core off).

  py -3.12 tools/verify_content.py parity [--roster] --seed <card dir> --port 7520
"""
import argparse
import glob
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dwgame import Game, DIGIMON_DATA                      # noqa: E402
from dwdbg import Dead, Wedge                              # noqa: E402
from field_drive import Field, BATTLE, NPC_BASE, NPC_SIZE, PARTNER_MAX_HP, PSTAT_BASE   # noqa: E402
from mips_reloc import scan_image                          # noqa: E402
from verify_roster_training import ROSTER_STATE, force, fresh, seed_cards   # noqa: E402
from verify_evoguide import named                          # noqa: E402


def setup(g, target):
    """A setup force(): one that gives up stops the mode, so it never carries on with the wrong partner."""
    if not force(g, target):
        raise RuntimeError("setup: force(%d) failed, partner %d" % (target, g.partner_type))

ROOT = os.path.dirname(HERE)
LAYOUT = os.path.join(ROOT, "content", "dw_content_layout.inc")
PKG = lambda pid, fid, on=True: ('\n[[package]]\nid = "%s"\nversion = "1.0.0"\n\n[[feature]]\npackage_id = "%s"\nid = "%s"\n'
                                 'enabled = %s\n' % (pid, pid, fid, "true" if on else "false"))
ENTITY_TABLE = 0x8012F344            # Entity*[10]
EXE_TEXT = (0x80090800, 0x80113A60)  # code subsegments (gen_content_core.LOAD_ADDR, CODE_END)
OVL_WINDOW = (0x80052AE0, 0x80090000)  # BTL, STD and VS share it (mips_reloc.OVL_BASES)
DD_STRIDE = 52
BATTLE_ROOM = 166                    # wild Digimon roam here (verify_roster_battles beam)
HOOKS = ["loadMMD", "loadMMDAsync", "getEntityModelComponent", "loadSavegame", "tickConditions"]
COUNTER = {"loadMMD": "roster.hook.loadMMD", "loadMMDAsync": "roster.hook.loadMMDAsync",
           "getEntityModelComponent": "roster.hook.getEntityModelComponent",
           "loadSavegame": "roster.hook.loadSavegame", "tickConditions": "content.hook.tickConditions"}
AGUMON, GREYMON = 3, 5


def layout():
    out = {}
    for m in re.finditer(r"#define (CONTENT_\w+) (0x[0-9A-Fa-f]+|\d+)u", open(LAYOUT, encoding="utf-8").read()):
        out[m.group(1)] = int(m.group(2), 0)
    return out


L = layout()
ARENA = L["CONTENT_ARENA_BASE"]
EXE_TABLES = ["EVO_REQ", "RAISE", "EVO_GAINS", "ITEM_TAKE", "EVO_PATHS_STOCK", "DIGIMON_DATA",
              "SKELETONS", "MMD_NAMES", "ORIGINAL_TYPES", "VBALL_SOUND"]
OVL_TABLES = {"TRAIN_ANIM": "TRN_REL.BIN", "TRN2_ANIM": "TRN2_REL.BIN", "STD_GLYPH": "STD_REL.BIN",
              "STD_ICONS": "STD_REL.BIN"}
OVL_BASE = {"TRN_REL.BIN": 0x80088800, "TRN2_REL.BIN": 0x80088800, "STD_REL.BIN": 0x80052AE0}
STOCK_ROWS = {"EVO_REQ": 63, "RAISE": 66, "EVO_GAINS": 66, "ITEM_TAKE": 67, "EVO_PATHS_STOCK": 62,
              "TRAIN_ANIM": 68, "TRN2_ANIM": 68, "STD_GLYPH": 112, "STD_ICONS": 112}   # the roster clears past these


def rows(t):
    return 128 if t == "EVO_PATHS_STOCK" else 180


def fnv_keys(keys):
    h = 0xcbf29ce484222325
    for c in "".join(k + "\n" for k in sorted(keys)).encode():
        h = ((h ^ c) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h


def content_check_keys(build):
    out = subprocess.run([os.path.join(build, "content_check.exe"), "stock-keys"], capture_output=True, text=True).stdout
    keys = set()
    for k in set(re.findall(r"stock:[a-z]+/[A-Za-z0-9_.]+", out)):
        keys.add(k)
        if k.startswith("stock:digimon/"):
            keys.update(k.replace("digimon/", t + "/") for t in ("texture", "voice"))
    return keys


class Run:
    def __init__(self, a, name, state, env=None, extra=(), cards=None, boot_timeout=120.0):
        self.a, self.fails = a, []
        self.out = os.path.join(a.build, "verify_content", name)
        shutil.rmtree(self.out, ignore_errors=True)
        os.makedirs(self.out)
        if not cards:                      # cards (and the savestates kept beside them) of an earlier run, or fresh
            cards = os.path.join(self.out, "cards")
            if not seed_cards(a.seed, cards):
                raise SystemExit("No memory card to seed from at %s" % a.seed)
        self.cards = cards
        if getattr(a, "roster", False) and 'id = "dw.vanilla.roster"' not in state:   # --roster: every mode
            state += ROSTER_STATE.split("\n", 1)[1]
        state += getattr(a, "extra_state", "")       # a caller's configuration (verify_items --smooth60, --wide)
        with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
            fh.write("format_version = 2\n" + state)
        self.log = os.path.join(self.out, "game.log")
        self.g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port, memcard_dir=cards,
                             extra_args=getattr(a, "view", ["--headless-opengl"]) + list(extra), log_path=self.log,
                             boot_timeout=boot_timeout,
                             env=dict({"PSX_OVERLAY_CAPTURES": os.path.join(self.out, "captures.json")}, **(env or {})))
        self.f = Field(self.g, self.check, lambda n: self.shot(n))

    def check(self, cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            self.fails.append(msg)
        return cond

    def shot(self, name):
        p = os.path.join(self.out, name + ".png")
        self.g.artifact_shot(p)
        return p

    def cmd(self, args):
        return named(self.g, "mod_cmd", name="content", args=args)["reply"]

    def report(self):
        text, at = "", 0
        while True:
            part = self.cmd("report %d" % at)
            if not part:
                return text
            text, at = text + part, at + len(part)

    def counters(self):
        return {c["name"]: c["count"] for c in self.g.d.cmd("mod_counters")["counters"]}

    def wait_filled(self, timeout=120):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if "filled:" in self.report():
                    return True
            except Exception:
                pass
            time.sleep(0.5)
        return False

    def alive(self):
        if self.g.proc.poll() is not None:
            return "process exited, code %s" % self.g.proc.returncode
        try:
            f0 = self.g.d.frame()
            time.sleep(1.0)
            if self.g.d.frame() == f0:
                return "guest frame counter stopped at %d" % f0
        except (Dead, Wedge) as e:
            return "debug server: %s" % e
        return None

    def entity_types(self):
        out = []
        for p in struct.unpack("<10I", self.g.d.read(ENTITY_TABLE, 40)):
            if 0x80000000 <= p < 0x80200000:
                out.append(struct.unpack("<i", self.g.d.read(p, 4))[0])
        return out

    def old_table_refs(self, lo, hi):
        """Resident code in [lo, hi) that still materialises an address in the old DIGIMON_DATA."""
        text = self.g.d.read(lo, hi - lo)
        return scan_image(text, lo, {"DIGIMON_DATA": (DIGIMON_DATA, 180 * DD_STRIDE)})

    def battle(self, timeout=150):
        """Warp to a room with wild Digimon and walk into one until the battle runs (game state 1)."""
        g, f = self.g, self.f
        g.warp(BATTLE_ROOM)
        fresh(g)
        g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)
        end = time.time() + timeout
        while time.time() < end and f.gstate() not in BATTLE:
            npcs = [n for n in map(f.npc, range(8)) if n and n["on_map"] and n["pos"]]
            if npcs:
                e = npcs[0]["pos"]
                f.go((e[0], e[2]), lambda: f.gstate() in BATTLE, limit=20)
            else:
                time.sleep(0.5)
        return f.wait_for(lambda: f.gstate() == 1, 60)

    def finish(self, label):
        self.g.shutdown()
        if self.g.own_exit is not None:        # it died under the test: say how (exit code 2 = starvation watchdog)
            tail = open(self.log, encoding="utf-8", errors="replace").read().splitlines()[-5:]
            self.check(False, "the game exited by itself, code %s; log tail: %s" % (self.g.own_exit, tail))
        if getattr(self.a, "roster", False) and "--roster" not in label:
            label += " --roster"
        label += getattr(self.a, "tags", "")
        print("RESULT %s: %s" % (label, "FAIL %s" % self.fails if self.fails else "PASS"), flush=True)
        return 1 if self.fails else 0


def stock_bytes(table, disc):
    if table in OVL_TABLES:
        fn = OVL_TABLES[table]
        img = disc.read(fn)
        at = L["CONTENT_SRC_" + table] - OVL_BASE[fn]
        b = img[at:at + 180 * L["CONTENT_STRIDE_" + table]]
        return b + bytes(180 * L["CONTENT_STRIDE_" + table] - len(b))
    return disc.ex(L["CONTENT_SRC_" + table], rows(table) * L["CONTENT_STRIDE_" + table])


def parity(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        raise SystemExit("parity needs an empty packs folder: %s holds %s" % (packs, os.listdir(packs)))
    r = Run(a, "parity" + ("_roster" if a.roster else ""), ROSTER_STATE.split("\n", 1)[1] if a.roster else "")
    try:
        parity_checks(r, a, disc)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return r.finish("parity" + (" --roster" if a.roster else ""))


def parity_checks(r, a, disc):
    """parity's checks on a running game (verify_dw15.py toggle runs them with a leftover generated folder)."""
    g, f, check = r.g, r.f, r.check
    if not check(r.wait_filled(), "dw.content filled the arena (content report says filled)"):
        return
    rep = r.report()
    print(rep, flush=True)
    check("stock keys from the disc (180 Digimon, 122 moves, 178 models)" in rep, "stock keys read from the disc")
    check(("the Expanded Roster's rows" in rep) == a.roster, "the roster's rows went in iff the roster is on")
    want = content_check_keys(a.build)
    got = r.cmd("keys")
    check(got.strip() == "%d keys fnv %016x" % (len(want), fnv_keys(want)),
          "in-game stock keys equal content_check stock-keys (%s; content_check %d keys fnv %016x)"
          % (got.strip(), len(want), fnv_keys(want)))
    for t in EXE_TABLES + list(OVL_TABLES):
        s = L["CONTENT_STRIDE_" + t]
        arena = g.d.read(ARENA + L["CONTENT_OFF_" + t], rows(t) * s)
        if not a.roster:
            ref = stock_bytes(t, disc)
            bad = [i for i in range(rows(t)) if arena[i * s:(i + 1) * s] != ref[i * s:(i + 1) * s]]
            check(not bad, "%s: arena rows 0-%d equal the disc's stock bytes%s"
                  % (t, rows(t) - 1, "" if not bad else " (rows %s differ)" % bad[:12]))
        else:                    # the patched executable's own table; past the stock rows and in its own ids
            n = STOCK_ROWS.get(t, rows(t))   # (63-114; ITEM_TAKE is read at [type - 1]) the roster's rows
            ref = stock_bytes(t, disc) if t in OVL_TABLES else g.d.read(L["CONTENT_SRC_" + t], n * s)
            own = range(62, 114) if t == "ITEM_TAKE" else range(63, 115) if t in (
                "EVO_REQ", "RAISE", "EVO_GAINS", "TRAIN_ANIM", "TRN2_ANIM") else ()
            bad = [i for i in range(n) if arena[i * s:(i + 1) * s] != ref[i * s:(i + 1) * s] and i not in own]
            check(not bad, "%s: arena rows 0-%d equal the stock table as the roster's patches left it%s"
                  % (t, n - 1, "" if not bad else " (rows %s differ)" % bad[:12]))
    hash_ = g.d.read(ARENA + L["CONTENT_OFF_REGISTRY_HASH"], 32)
    check(any(hash_), "the registry hash is stored in the arena (%s)" % hash_.hex()[:16])
    # The radius cheat writes the old copy's DIGIMON_DATA[0].radius; dw_content.cpp carries a change into the arena.
    r0 = g.d.read(DIGIMON_DATA + 24, 2)
    live0 = ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + 24
    g.d.write_bytes(b"\0\0", DIGIMON_DATA + 24)
    g.advance(10)
    check(g.d.read(live0, 2) == b"\0\0", "the radius cheat's write reaches the live row 0")
    g.d.write_bytes(r0, DIGIMON_DATA + 24)
    g.advance(10)
    check(g.d.read(live0, 2) == r0, "and its stock value comes back with it (%s)" % r0.hex())
    # The old copy is dead: scribble it (all but the Tamer's radius, which dw_content.cpp mirrors for the cheat).
    g.d.write_bytes(b"\xff" * 24, DIGIMON_DATA)
    for at in range(DIGIMON_DATA + 26, DIGIMON_DATA + 180 * DD_STRIDE, 3000):   # the server takes 8 KiB requests
        g.d.write_bytes(b"\xff" * min(3000, DIGIMON_DATA + 180 * DD_STRIDE - at), at)
    f.enter()
    check(g.partner_type > 0, "into the world with the old table scribbled: partner type %d" % g.partner_type)
    # Bar the bodies a native replacement took over (gen_content_core EXCLUDE: the chart's detail box reads the
    # level and name there), which run only when dw.content is inert.
    import gen_content_core
    ranges = gen_content_core.excluded_ranges(disc.exe)
    live_refs = [x for x in r.old_table_refs(*EXE_TEXT) if not gen_content_core.inside(ranges, x[1])]
    check(not live_refs, "no executable code outside the replaced functions materialises the old DIGIMON_DATA "
          "(%d sites)" % len(live_refs))
    types = r.entity_types()
    check(all(0 <= t < 180 for t in types), "field: every entity type is below 180 (%s)" % types)
    dd = g.digimon_base()
    check(dd == ARENA + L["CONTENT_OFF_DIGIMON_DATA"], "the live DIGIMON_DATA is the arena's (0x%08X)" % dd)
    rec = g.digimon_record(g.partner_type)
    check(rec["bones"] > 0 and rec["name"], "the partner's live row: %s, %d bones" % (rec["name"], rec["bones"]))
    r.shot("field")
    started = r.battle()
    check(started, "a battle started in room %d" % BATTLE_ROOM)
    if started:
        r.shot("battle")
        refs = r.old_table_refs(*OVL_WINDOW)
        check(not refs, "battle: no resident overlay code materialises the old DIGIMON_DATA (%d sites)" % len(refs))
        types = r.entity_types()
        check(all(0 <= t < 180 for t in types), "battle: every entity type is below 180 (%s)" % types)
    dead = r.alive()
    check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))


def hooks(a):
    """Each hook counts its calls by the backend running the hooked function (dw_hook_count.h, psx_exec_phase):
    .interp, .shard (the rebuilt code), .static (the compiled body, stale once a patch is inside: never allowed)."""
    r = Run(a, "hooks", ROSTER_STATE.split("\n", 1)[1])
    g, f, check = r.g, r.f, r.check
    rows_ = []

    def delta(c0, c1, h):
        return {k: c1.get(COUNTER[h] + "." + k, 0) - c0.get(COUNTER[h] + "." + k, 0)
                for k in ("interp", "shard", "static", "other")}

    def phase(label, native, hooks_=HOOKS):
        g.d.cmd("overlay_native_on" if native else "overlay_native_off")
        c0 = r.counters()
        g.warp(112 if g.current_screen != 112 else 106)       # a map load: loadMMD, getEntityModelComponent
        setup(g, 3 if g.partner_type != 3 else 4)               # an evolution: EVL calls loadMMDAsync
        g.advance(120)                                          # the field: tickConditions
        c1 = r.counters()
        row = {h: delta(c0, c1, h) for h in hooks_}
        rows_.append((label, row))
        print("%s: %s" % (label, json.dumps(row)), flush=True)
        return row

    def judge(label, h, d, want):
        check(d[want] > 0 and d["static"] == 0 and (want == "interp" or d["interp"] == 0),
              "%s: %s hook fired %d times from the %s%s (%s)" % (label, h, d[want],
              "interpreter" if want == "interp" else "rebuilt shard", "" if want == "interp" else
              ", none interpreted", d))

    def cont(label, want):
        c0 = r.counters()
        f.enter()
        judge(label, "loadSavegame", delta(c0, r.counters(), "loadSavegame"), want)

    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return r.finish("hooks")
        g.d.cmd("overlay_native_off")
        g.savestate("save", 1)                 # the title screen, for a second CONTINUE once the code is rebuilt
        cont("interpreted", "interp")
        row = phase("interpreted", False, [h for h in HOOKS if h != "loadSavegame"])
        for h, d in row.items():
            judge("interpreted", h, d, "interp")
        # The rebuild: native code on, then wait until the hooked functions run from the rebuilt shard.
        g.d.cmd("overlay_native_on")
        t0 = time.time()
        while time.time() - t0 < a.rebuild_timeout:
            g.d.cmd("autocompile_run")
            c0 = r.counters()
            g.warp(112 if g.current_screen != 112 else 106)
            g.advance(300)
            d = {h: delta(c0, r.counters(), h) for h in HOOKS if h != "loadSavegame"}
            if all(v["interp"] == 0 for v in d.values()) and any(v["shard"] for v in d.values()):
                break
            print("rebuild: %ds, %s" % (time.time() - t0, d), flush=True)
            time.sleep(10)
        print("rebuilt after %ds" % (time.time() - t0), flush=True)
        row = phase("rebuilt", True, [h for h in HOOKS if h != "loadSavegame"])
        for h, d in row.items():
            judge("rebuilt", h, d, "shard")
        g.savestate("load", 1)
        cont("rebuilt", "shard")
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    with open(os.path.join(r.out, "hooks.json"), "w") as fh:
        json.dump(rows_, fh, indent=1)
    return r.finish("hooks")


# ---- chooser_parity ------------------------------------------------------------------------------------------------
P_BASE, P_MOVES, PARA = 0x801557E0, 0x80155800, 0x80138460      # dw_content.cpp's harness writes the same fields
EVOLUTION_TARGET = 0x80134E50
SCRIPT_STATE = 0x80134FB8                                       # triggers[100] at +0xF5 (dw_roster_flags.c)
STOCK_PATHS, STOCK_REQ = 0x8012B66C, 0x8012ABEC                 # the stock tables only the stock choosers read now
CHOOSER = {1: "fresh", 2: "in_training", 3: "rookie", 4: "champion"}
TIMERS = {1: [6, 7, 50], 2: [24, 25, 80], 3: [72, 95, 96, 150], 4: [144, 200, 360]}
NUMEMON = 11


def evo_state(fn, sp, stats, care, weight, disc, happy, battles, timer, moves, raised):
    """dw_content.cpp's 38-byte state: stats = hp, mp (as stored), off, def, speed, brains."""
    v = [max(-32768, min(32767, int(x))) for x in list(stats) + [care, weight, disc, happy, battles, timer]]
    return struct.pack("<BB12h3I", fn, sp, *v, moves & 0xFFFFFFFF, moves >> 32, raised)


def chooser_matrix(g, roster, seed=6):
    """Partner states over every requirement branch of every chooser: each stock (and roster) species of levels 1-4
    with its own chooser; stats at 0, at the cap and around each candidate's thresholds (HP and MP compare /10), care
    and weight in and out of range (+-5), each bonus at its threshold, the highest stat for Rookie targets, techniques
    by learned-move count, raised flags all clear, all set and mixed, evoTimer at the decision hours. Only species
    whose row is a real one: 1-62 (the stock path table), and the roster's 63-114 with --roster."""
    import random
    rng = random.Random(seed)
    dd = g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"], 255 * DD_STRIDE)
    paths = g.d.read(ARENA + L["CONTENT_OFF_EVO_PATHS_STOCK"], 128 * 11)
    reqs = g.d.read(ARENA + L["CONTENT_OFF_EVO_REQ"], 255 * 28)
    level = lambda t: dd[t * DD_STRIDE + 0x1D]
    req = lambda t: struct.unpack_from("<13hBB", reqs, t * 28)
    out = []
    for sp in range(1, 115 if roster else 63):
        fn = level(sp)
        if fn not in CHOOSER:
            continue
        to = [t for t in struct.unpack_from("<6b", paths, (sp - 1) * 11 + 5) if t >= 0]

        def rnd_moves(n=None):
            n = rng.randint(0, 64) if n is None else max(0, min(64, n))
            return sum(1 << b for b in rng.sample(range(64), n))

        def state(stats, care, weight, disc, happy, battles, techs=None, timer=None, raised=None):
            out.append(evo_state(fn, sp, stats, care, weight, disc, happy, battles,
                                 rng.choice(TIMERS[fn]) if timer is None else timer, rnd_moves(techs),
                                 rng.choice([0, 0xFFFFFFFF, rng.getrandbits(32)]) if raised is None else raised))

        def rnd():
            return ([rng.randint(0, 9999), rng.randint(0, 9999)] + [rng.randint(0, 999) for _ in range(4)],
                    rng.randint(0, 30), rng.randint(0, 99), rng.randint(0, 100), rng.randint(0, 100), rng.randint(0, 150))

        for timer in TIMERS[fn]:                                       # the extremes, at every decision hour
            for raised in (0, 0xFFFFFFFF):
                state([0] * 6, 0, 0, 0, 0, 0, 0, timer, raised)
                state([9999, 9999, 999, 999, 999, 999], 99, 99, 100, 100, 999, 64, timer, raised)
            state([-1, -10, -1, -32768, 32767, -5], -1, -1, -1, -100, -1, 0, timer)
        for c in to or [None]:
            r = req(c) if c is not None else None
            for _ in range(10):
                stats, care, weight, disc, happy, battles = rnd()
                techs = None
                if r:
                    for i in range(6):                                 # each stat below, at or above its need
                        if r[1 + i] != -1:
                            need = r[1 + i] * (10 if i < 2 else 1)
                            stats[i] = need + rng.choice([-1, 0, 1, 9 if i < 2 else 2, -10 if i < 2 else -3])
                    if level(c) == 3 and rng.random() < 0.6:           # a Rookie target scores the highest stat
                        hi = rng.randrange(6)
                        top = max(stats[j] // (10 if j < 2 else 1) for j in range(6)) + rng.choice([0, 1])
                        stats[hi] = top * (10 if hi < 2 else 1) + rng.choice([0, 5])
                    care = r[7] + rng.choice([-1, 0, 1]) if r[7] != -1 else care
                    weight = r[8] + rng.choice([-6, -5, 0, 5, 6]) if r[8] != -1 else weight
                    disc = r[9] + rng.choice([-1, 0]) if r[9] != -1 else disc
                    happy = r[10] + rng.choice([-1, 0]) if r[10] != -1 else happy
                    battles = r[11] + rng.choice([-1, 0, 1]) if r[11] != -1 else battles
                    techs = r[12] + rng.choice([-1, 0]) if r[12] != -1 else None
                state(stats, care, weight, disc, happy, battles, techs)
        while sum(1 for s in out if s[1] == sp) < 45:                  # a floor of states per species
            state(*rnd())
    return out


def chooser_run(r, states, batch=130):
    """-> [(stock v0, native v0, flags, stock cycles)] through dw_content.cpp's harness."""
    out = []
    for at in range(0, len(states), batch):
        part = states[at:at + batch]
        for k in range(0, len(part), 13):                             # 1 KiB of arguments a message
            got = r.cmd("evo +" + b"".join(part[k:k + 13]).hex())
            if not got.startswith("queued"):
                raise RuntimeError("evo +: %s" % got)
        r.cmd("evo run")
        end = time.time() + 120
        while (got := r.cmd("evo @0")).startswith("busy"):
            if time.time() > end:
                raise RuntimeError("the harness never ran (is tickConditions running?)")
            time.sleep(0.05)
        n = int(got.split()[1])
        if n != len(part):
            raise RuntimeError("asked %d, answered %d" % (len(part), n))
        blob = ""
        while len(blob) < 26 * n:
            blob += r.cmd("evo @%d" % (len(blob) // 26)).split()[2]
        for i in range(n):
            out.append(struct.unpack("<IIBI", bytes.fromhex(blob[26 * i:26 * i + 26])))
    return out


def chooser_live(r, matrix, results, poison):
    """The game's own jal sites: a natural evolution decision of each chooser (a Fresh, an In-Training, a Rookie and a
    Champion partner, forced into place), with tickConditions interpreted (native overlay code off), then from the
    rebuilt shard. A handled call (content.chooser.handled.*) means the override returned 1, so the guest resumed at
    $ra and the stock body never ran. With `poison` the stock tables only the stock choosers read are 0xFF first, so a
    stock In-Training, Rookie or Champion body would answer -1 (checked through the switch): the right answer is the
    replacement's."""
    from verify_roster_training import force, fresh
    g, check = r.g, r.check
    s16 = lambda v: struct.unpack("<i", struct.pack("<I", v))[0]
    level = lambda t: g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + t * DD_STRIDE + 0x1D, 1)[0]

    # Per chooser, a state whose answer no raised flag changes (the same under four raised patterns), so the live
    # card's own flags stay as they are. Livable values only: run 7624's pick (99 care mistakes, 99 kg, 999 battles)
    # was followed by no tickConditions entry for 4,000 frames; which value did it was not isolated.
    # evoTimer below Numemon's 96 for a Rookie (so a stock body over poisoned tables answers -1, not 11), and not the
    # special-evolution hour 360 for a Champion (handleSpecialEvolutions overwrites the target there).
    def livable(x):
        v = struct.unpack_from("<12h", x, 2)
        return (min(v[:6]) >= 0 and 0 <= v[6] <= 20 and 5 <= v[7] <= 60 and 0 <= v[10] <= 150
                and (x[0] != 3 or v[11] < 96) and v[11] != 360)
    picks = []
    for fn in CHOOSER:
        for sp in sorted({x[1] for x in matrix if x[0] == fn}):
            cand = [i for i, x in enumerate(matrix) if x[1] == sp and x[0] == fn and livable(x)
                    and s16(results[i][0]) not in (-1, NUMEMON)][:12]
            for i in cand:
                variants = [matrix[i][:34] + struct.pack("<I", pat) for pat in (0, 0xFFFFFFFF, 0x12345678, 0x9ABCDEF0)]
                if {s16(x[1]) for x in chooser_run(r, variants)} == {s16(results[i][0])}:
                    picks.append((fn, sp, matrix[i], s16(results[i][0])))
                    break
            if len(picks) and picks[-1][0] == fn:
                break
    check(sorted(p[0] for p in picks) == [1, 2, 3, 4], "a raised-independent live state for each chooser: %s"
          % [(CHOOSER[fn], sp, want) for fn, sp, _s, want in picks])
    if poison:
        g.d.write_bytes(b"\xff" * (62 * 11), STOCK_PATHS)
        g.d.write_bytes(b"\xff" * (63 * 28), STOCK_REQ)
        for fn, sp, s, want in picks:
            got = chooser_run(r, [bytes([s[0] | 0x80]) + s[1:]])[0]   # the stock half over the poisoned tables
            stock_ok = fn == 1 or s16(got[0]) in (-1, NUMEMON)
            check(stock_ok and s16(got[1]) == want, "%s: with the stock tables poisoned the stock body answers %d and "
                  "the replacement still %d" % (CHOOSER[fn], s16(got[0]), want))
    counters = lambda: {k: v for k, v in r.counters().items() if k.startswith("content.")}
    # Each evolution raises its target (setDigimonRaised), which can change a later decision through the raised rule:
    # every decision gets the card's own flags as they were before the first one.
    trig = struct.unpack("<I", g.d.read(SCRIPT_STATE, 4))[0] + 0xF5
    flags = g.d.read(trig, 100)
    for label, native in (("interpreted", False), ("rebuilt", True)):
        g.d.cmd("overlay_native_on" if native else "overlay_native_off")
        if native:                              # until tickConditions runs from the rebuilt shard
            t0 = time.time()
            while time.time() - t0 < r.a.rebuild_timeout:
                g.d.cmd("autocompile_run")
                c0 = counters()
                g.advance(300)
                c1 = counters()
                d = lambda k: c1.get(k, 0) - c0.get(k, 0)
                if d("content.hook.tickConditions.interp") == 0 and d("content.hook.tickConditions.shard"):
                    break
                time.sleep(10)
            print("rebuilt after %ds" % (time.time() - t0), flush=True)
        for fn, sp, s, want in picks:
            name = CHOOSER[fn]
            if g.partner_type != sp and not force(g, sp):
                check(False, "%s %s: the partner could not be made %d (it is %d)" % (label, name, sp, g.partner_type))
                continue
            fresh(g)
            st = struct.unpack_from("<12h", s, 2)
            for i, at in enumerate([P_BASE + 0x10, P_BASE + 0x12, P_BASE, P_BASE + 2, P_BASE + 4, P_BASE + 6,
                                    PARA + 0x52, PARA + 0x42, PARA + 0x28, PARA + 0x2A, PARA + 0x54]):
                g.d.write_bytes(struct.pack("<h", st[i]), at)
            g.d.write_bytes(s[26:34], P_MOVES)
            g.d.write_bytes(flags, trig)
            g.set("evolution_target", -1)
            c0 = counters()
            g.set("evo_timer", st[11])
            chosen = -1
            for _ in range(200):
                g.advance(20)
                if g.evolution_target != -1:
                    chosen = g.evolution_target
                    break
            c1 = counters()
            d = {k: c1.get(k, 0) - c0.get(k, 0) for k in set(c0) | set(c1) if c1.get(k, 0) != c0.get(k, 0)}
            print("MEASURE live %s %s (partner %d): counters %s" % (label, name, sp, json.dumps(d, sort_keys=True)),
                  flush=True)
            handled = d.get("content.chooser.handled." + name, 0)
            check(chosen == want, "%s %s: the game's own decision for %d chose %d (the stock chooser's answer %d)%s"
                  % (label, name, sp, chosen, want, ", stock tables poisoned" if poison and fn > 1 else ""))
            if poison:                          # the RED build's stubs always decline
                check(handled == 1, "%s %s: the replacement handled the game's jal (handled %d, tickConditions %s)"
                      % (label, name, handled, {k.rsplit(".", 1)[1]: v for k, v in d.items()
                                                if k.startswith("content.hook.tickConditions.")}))
            r.live.append(dict(label=label, chooser=name, partner=sp, chosen=chosen, want=want, counters=d))
            for _ in range(200):                # let the evolution finish
                if g.partner_type == chosen and g.tamer_state == 0 and g.partner_state == 1:
                    break
                g.advance(30)
                g.route("4:cross,30:none")


def chooser_no_stat_row(r, matrix):
    """A qualifier with no stat requirement divides by a zero count (the bare div: LO = -1). No scored stock row is
    like that, so one is written into the arena's EVO_REQ row of Agumon's first Rookie target (the harness lays it on
    the stock table for the stock half), then native against the stock body over random states."""
    import random
    g, check = r.g, r.check
    rng = random.Random(7)
    reqs = g.d.read(ARENA + L["CONTENT_OFF_EVO_REQ"], 255 * 28)
    paths = g.d.read(ARENA + L["CONTENT_OFF_EVO_PATHS_STOCK"], 128 * 11)
    cands = {t for x in matrix if x[0] > 1 for t in struct.unpack_from("<6b", paths, (x[1] - 1) * 11 + 5) if t >= 0}
    nostat = sorted(t for t in cands if all(v == -1 for v in struct.unpack_from("<6h", reqs, t * 28 + 2)))
    print("MEASURE scored candidate rows with no stat requirement in the matrix: %s" % nostat, flush=True)
    t = next(v for v in struct.unpack_from("<6b", paths, 2 * 11 + 5) if v >= 0)
    arena = ARENA + L["CONTENT_OFF_EVO_REQ"] + t * 28
    keep = g.d.read(arena, 28)
    g.d.write_bytes(struct.pack("<13hBB", -1, -1, -1, -1, -1, -1, -1, -1, 20, 0, -1, -1, -1, 0, 0), arena)
    states = [evo_state(3, 3, [rng.randint(0, 9999), rng.randint(0, 9999)] + [rng.randint(0, 999) for _ in range(4)],
                        rng.randint(0, 10), rng.choice([15, 20, 25, 40]), rng.randint(0, 100), rng.randint(0, 100),
                        rng.randint(0, 100), rng.choice([72, 96]), rng.getrandbits(64), rng.choice([0, 0xFFFFFFFF]))
              for _ in range(60)]
    got = chooser_run(r, states)
    g.d.write_bytes(keep, arena)
    s16 = lambda v: struct.unpack("<i", struct.pack("<I", v))[0]
    bad = [i for i, x in enumerate(got) if x[0] != x[1] or x[2] & 0x10]
    check(not bad, "a qualifier with no stat requirement (target %d): native equals the stock body over 60 states "
          "(%d differ; answers %s)" % (t, len(bad), sorted({s16(x[1]) for x in got})))


def chooser_parity(a):
    """dw_content.cpp's harness calls each chooser for each state with the replacements off (the stock body, over the
    arena's rows laid on the stock tables) and on: every native answer must equal the stock body's. Then the extra
    checks, and the game's own decisions with the stock tables poisoned. --baseline names an earlier answers file
    (chooser_parity.json of a run) to compare with as well."""
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        raise SystemExit("chooser_parity needs an empty packs folder: %s holds %s" % (packs, os.listdir(packs)))
    tag = "on" if a.roster else "off"
    r = Run(a, "chooser_parity_" + tag, ROSTER_STATE.split("\n", 1)[1] if a.roster else "")
    r.a, r.live = a, []
    g, f, check = r.g, r.f, r.check
    out = dict(roster=a.roster)
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return r.finish("chooser_parity")
        f.enter()
        g.set("evo_timer", 0)
        __import__("verify_roster_training").fresh(g)
        matrix = chooser_matrix(g, a.roster)
        print("states: %d over %d species" % (len(matrix), len({s[1] for s in matrix})), flush=True)
        c0 = r.counters()
        t0 = time.time()
        res = chooser_run(r, matrix)
        print("ran in %.1f s" % (time.time() - t0), flush=True)
        c1 = r.counters()
        print("MEASURE harness counters %s" % json.dumps({k: c1[k] - c0.get(k, 0) for k in c1 if k.startswith(
            "content.") and c1[k] != c0.get(k, 0)}, sort_keys=True), flush=True)
        by_fn = {fn: [res[i][3] for i, s in enumerate(matrix) if s[0] == fn] for fn in CHOOSER}
        print("MEASURE stock cycles per call: %s" % json.dumps({CHOOSER[k]: (min(v), sorted(v)[len(v) // 2], max(v))
                                                                for k, v in by_fn.items() if v}), flush=True)
        s16 = lambda v: struct.unpack("<i", struct.pack("<I", v))[0]
        stock = [x[0] for x in res]
        out.update(states=[s.hex() for s in matrix], stock=stock, native=[x[1] for x in res])
        handled = sum(1 for x in res if x[2] & 1)
        check(handled == len(res), "a replacement handled the native call of every state (%d of %d)" % (handled, len(res)))
        check(not any(x[2] & 2 for x in res), "no replacement ran with the switch off (the stock half)")
        inexact = [i for i, x in enumerate(res) if x[2] & 0x10]
        check(not inexact, "the stock half laid every state's rows exactly (%d states had a target's EVO_REQ row over "
              "the path row)" % len(inexact))
        check(all(bool(x[2] & 4) == bool(x[2] & 8) for x in res), "evoTimer after the call: stock and native agree")
        fresh_states = [i for i, s in enumerate(matrix) if s[0] == 1]
        check(all(res[i][2] & 4 for i in fresh_states), "Fresh zeroes evoTimer (%d states)" % len(fresh_states))
        bad = [i for i, x in enumerate(res) if x[1] != x[0]]
        for i in bad[:20]:
            print("  MISMATCH state %s: stock %d, native %d" % (matrix[i].hex(), s16(res[i][0]), s16(res[i][1])))
        check(not bad, "every native answer equals the stock body's (%d states, %d differ)" % (len(res), len(bad)))
        if a.baseline:
            ref = json.load(open(a.baseline))
            same = ref["states"] == out["states"]
            diff = sum(1 for i, v in enumerate(ref["stock"]) if same and v != stock[i])
            check(same and not diff, "the answers equal %s's (%s states, %d differ)"
                  % (a.baseline, "same" if same else "different", diff))
        # Ruling B: the wide paths and the stock-format copy agree after the fill.
        wide = g.d.read(ARENA + L["CONTENT_OFF_EVO_PATHS"], 255 * 16)
        sfmt = g.d.read(ARENA + L["CONTENT_OFF_EVO_PATHS_STOCK"], 128 * 11)
        badw = []
        for t in range(255):
            row = list(wide[t * 16:t * 16 + 16])
            if 1 <= t <= 128:
                v = struct.unpack_from("<11b", sfmt, (t - 1) * 11)
                fr, to = [x for x in v[:5] if x >= 0], [x for x in v[5:] if x >= 0]
                want = fr + [0xFF] * (8 - len(fr)) + to + [0xFF] * (8 - len(to))
            else:
                want = [0xFF] * 16
            if row != want:
                badw.append(t)
        check(not badw, "the wide paths equal the stock-format copy's non-negative ids, in order (rows %s differ)"
              % badw[:12])
        # Fresh on other species: the stock body falls through (the caller's $v0 as an int16, -32477); the replacement
        # picks the first to[] of the wide row, or -1 with none (1.5's 0x801F9940 rule, Phase A Task 8). Both zero
        # evoTimer. No stock Fresh reaches either.
        sps = (0, 2, 3, 62, 114, 200, 254)
        first = [next((b for b in wide[sp * 16 + 8:sp * 16 + 16] if b != 0xFF), -1) for sp in sps]
        got = chooser_run(r, [evo_state(1, sp, [100] * 6, 0, 20, 50, 50, 0, 6, 0, 0) for sp in sps])
        check(all(s16(x[0]) == -32477 and s16(x[1]) == want and (x[2] & 12) == 12 for x, want in zip(got, first)),
              "Fresh on 7 other species: the stock body returns the caller's $v0 as an int16 (-32477), the "
              "replacement the first to[] or -1 (want %s), both zero evoTimer (%s)"
              % (first, [(s16(x[0]), s16(x[1])) for x in got]))
        # No 127 limit: a wide row naming id 200, whose requirements this state meets, picks it (native only: no
        # stock-format row can name 200).
        wrow = ARENA + L["CONTENT_OFF_EVO_PATHS"] + 3 * 16
        wreq = ARENA + L["CONTENT_OFF_EVO_REQ"] + 200 * 28
        keep = g.d.read(wrow, 16), g.d.read(wreq, 28)
        g.d.write_bytes(bytes([0xFF] * 8 + [200] + [0xFF] * 7), wrow)
        g.d.write_bytes(struct.pack("<13hBB", -1, 0, -1, -1, -1, -1, -1, -1, 20, 0, -1, -1, -1, 0, 0), wreq)
        got = chooser_run(r, [evo_state(3, 3, [500, 100, 50, 50, 50, 50], 0, 20, 50, 50, 0, 72, 0, 0)])[0]
        g.d.write_bytes(keep[0], wrow)
        g.d.write_bytes(keep[1], wreq)
        check(s16(got[1]) == 200, "no 127 limit: Agumon's Rookie chooser over a wide row naming 200 picks %d"
              % s16(got[1]))
        chooser_no_stat_row(r, matrix)
        dist = {}
        for i, x in enumerate(res):
            dist.setdefault(CHOOSER[matrix[i][0]], set()).add(s16(stock[i]))
        print("MEASURE distinct stock answers per chooser: %s" % json.dumps({k: sorted(v) for k, v in dist.items()}),
              flush=True)
        chooser_live(r, matrix, [(s, 0) for s in stock], poison=True)
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    out["live"] = r.live
    with open(os.path.join(r.out, "chooser_parity.json"), "w") as fh:
        json.dump(out, fh)
    return r.finish("chooser_parity" + (" --roster" if a.roster else ""))


# ---- rotating slots (docs/INTERNALS.md 3.6, "Rotating slots") ---------------------------------------------------------
TEST_PACK = os.path.join(ROOT, "packs", "dw.test")
TESTER = "dw.test:digimon/tester"
TONIC_ENTRY = sorted(os.listdir(os.path.join(TEST_PACK, "items"))).index("tonic") + 1   # the tester's drop_item


def tester_copy():
    """The tester's digimon.toml for a generated Digimon: its drop_item (the tonic, a dw.test key, which a pack without
    dw.test's items cannot name) back to 0, so every generated pack is what it was before the tester dropped the tonic."""
    text = open(os.path.join(TEST_PACK, "digimon", "tester", "digimon.toml"), encoding="utf-8").read()
    text, n = re.subn(r'(?m)^drop_item = "dw\.test:item/tonic".*$', "drop_item = 0", text)
    assert n == 1
    return text
SLOTS = L["CONTENT_OFF_SLOT_TABLE"] + ARENA
FIRST_SLOT, N_SLOTS = L["CONTENT_N_STOCK"], L["CONTENT_N_SLOTS"]
PARTNER_TYPE, EVO_TARGET = 0x801557A8, 0x80134E50
KOROMON = 2
# Every per-species table a bind writes: (name, rows of one value as (offset, length) from the value).
SLOT_TABLES = ["DIGIMON_DATA", "RAISE", "EVO_GAINS", "EVO_REQ", "EVO_PATHS", "TRAIN_ANIM", "TRN2_ANIM", "SKELETONS",
               "MMD_NAMES", "ORIGINAL_TYPES", "VBALL_SOUND"]


# the Hidden Glade's built pair (port art, tools/gen_newmap.py): its folder in the dw.newmaps package
GLADE_MAP = os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps", "1.0.0", "glade-pack", "maps", "glade")


def install_packs(a, packs):
    """packs: {folder name: source dir}, copied into <build>/mods/packs; returns the cleanup. packs/dw.test itself is
    copied with maps/screen alone: the glade's built pair given below is the art only that screen was placed for (the
    others are verify_maps.py's, each staged by its mode with its own art, as maps_only there)."""
    root = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(root) and os.listdir(root):
        raise SystemExit("this mode needs an empty packs folder: %s holds %s" % (root, os.listdir(root)))
    for name, src in packs.items():
        same = os.path.abspath(src) == os.path.abspath(TEST_PACK)
        shutil.copytree(src, os.path.join(root, name), ignore=lambda d, names: [n for n in names if n != "screen"]
                        if same and os.path.basename(d) == "maps" else [])
        maps = os.path.join(root, name, "maps")
        for screen in os.listdir(maps) if os.path.isdir(maps) else []:   # packs/dw.test/maps/<n> commits no built files
            for built in ("screen.map", "screen.tfs"):
                if not os.path.exists(os.path.join(maps, screen, built)):   # the glade's built pair (port art)
                    shutil.copyfile(os.path.join(GLADE_MAP, built), os.path.join(maps, screen, built))

    def cleanup():
        for name in os.listdir(root) if os.path.isdir(root) else []:   # it was empty: the packs folder itself stays
            p = os.path.join(root, name)
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
    return cleanup


def slot_rows(g, v):
    """Every row a bind writes for value v, plus its slot table row, bones and model name: {name: bytes}."""
    out = {t: g.d.read(ARENA + L["CONTENT_OFF_" + t] + v * L["CONTENT_STRIDE_" + t], L["CONTENT_STRIDE_" + t])
           for t in SLOT_TABLES}
    out["ITEM_TAKE"] = g.d.read(ARENA + L["CONTENT_OFF_ITEM_TAKE"] + v - 1, 1)
    i = v - FIRST_SLOT
    for t in ("SLOT_BONES", "SLOT_MODEL_NAMES", "SLOT_TABLE"):
        out[t] = g.d.read(ARENA + L["CONTENT_OFF_" + t] + i * L["CONTENT_STRIDE_" + t], L["CONTENT_STRIDE_" + t])
    return out


def slot_table(g):
    """[(value, entry_index, refs, flags)] for all 75 rows."""
    b = g.d.read(SLOTS, N_SLOTS * 8)
    return [(FIRST_SLOT + i,) + struct.unpack_from("<IHB", b, i * 8) for i in range(N_SLOTS)]


def bind(r, keys, timeout=30):
    """`content slot bind` (made at the next VBlank): {key: value or the refusal text}."""
    at = len(r.slot_log())
    for k in range(0, len(keys), 20):                          # 1 KiB of arguments a message
        got = r.cmd("slot bind " + " ".join(keys[k:k + 20]))
        if not got.startswith("queued"):
            raise RuntimeError("slot bind: %s" % got)
    end = time.time() + timeout
    while time.time() < end:
        lines = [ln for ln in r.slot_log()[at:].splitlines() if ln.startswith("bind ")]
        if len(lines) >= len(keys):
            out = {}
            for ln in lines:
                m = re.match(r"bind (\S+) (?:-> (\d+)|refused: (.*))$", ln)
                out[m.group(1)] = int(m.group(2)) if m.group(2) else m.group(3)
            return out
        time.sleep(0.1)
    raise RuntimeError("the binds were never made (%s)" % r.slot_log()[at:])


def slot_log(r):
    text = ""
    for _ in range(1000):
        part = r.cmd("slot log %d" % len(text))
        if not part:
            return text
        if part.startswith("usage:"):
            raise RuntimeError("no `content slot` command: %s" % part.strip())
        text += part
    raise RuntimeError("`content slot log` never ended")


Run.slot_log = slot_log


def bound_item(g, entry):
    """The item value whose item slot row (content_slots.h, values 128-254) holds entry index `entry`, or None."""
    b = g.d.read(ARENA + L["CONTENT_OFF_ITEM_SLOT_TABLE"], L["CONTENT_N_ITEM_SLOTS"] * 8)
    return next((128 + i for i in range(L["CONTENT_N_ITEM_SLOTS"]) if struct.unpack_from("<I", b, 8 * i)[0] == entry),
                None)


def bound_value(log, key):
    """The item value the game log at path `log` last says pack item `key` was bound to (content_items.cpp's
    "bound <key> to item value <v>"), or None: a key's value is the session's, never a constant."""
    text = open(log, encoding="utf-8", errors="replace").read()
    hits = re.findall(r"dw\.content: bound %s to item value (\d+)" % re.escape(key), text)
    return int(hits[-1]) if hits else None


def expected_tester(disc, v, drop=None):
    """The tester's rows at value v, encoded here from its digimon.toml and the disc (independent of the plugin):
    docs/CONTENT.md's field table, include/dw/params.h, partner.h and evl.h. drop: the value its drop_item key (the
    tonic) is bound to, which the caller reads from the item slot table (bound_item)."""
    import tomllib
    t = tomllib.load(open(os.path.join(TEST_PACK, "digimon", "tester", "digimon.toml"), "rb"))
    levels = ["fresh", "in_training", "rookie", "champion", "ultimate"]
    specials = ["fire", "battle", "air", "earth", "ice", "mech", "filth"]
    level = levels.index(t["level"]) + 1
    agumon = disc.ex(L["CONTENT_SRC_DIGIMON_DATA"] + AGUMON * DD_STRIDE, DD_STRIDE)  # the model's owner (AGUM.MMD)
    bones = struct.unpack_from("<i", agumon, 20)[0]
    sp = [specials.index(s) for s in t["special"]] + [0xFF] * (3 - len(t["special"]))
    moves = t["moves"] + [t["finisher"]]
    dd = (t["name"].encode().ljust(20, b"\0") + struct.pack("<ihhBB3BBB", bones, t["radius"], t["height"],
          ["data", "vaccine", "virus"].index(t["type"]) + 1, level, *sp,
          t["drop_item"] if isinstance(t["drop_item"], int) else drop, t["drop_chance"])
          + bytes(moves + [0xFF] * (16 - len(moves))) + b"\0")
    ra = t["raise"]
    raise_ = (bytes([h & 0xFF for h in ra["hunger_hours"]] + [0xFF] * (8 - len(ra["hunger_hours"])))
              + struct.pack("<BBBBhBBBBBBBBhhh", ra["energy_cap"], ra["energy_threshold"], ra["energy_usage"], 0,
                            ra["poop_timer"], 0, 0, ra["poop_size"], ra["favorite_food"], ra["sleep_cycle"],
                            ra["favored_region"], ra["training_type"], t["weight"], ra["view_x"], ra["view_y"],
                            ra["view_z"]))
    gn = t["gains"]
    gains = struct.pack("<7h", gn["hp"], gn["mp"], gn["off"], gn["def"], gn["speed"], gn["brains"], v)
    rq = t["evolution"]["requirements"]
    names = ["previous_form", "hp", "mp", "off", "def", "speed", "brains", "care_mistakes", "weight", "discipline",
             "happiness", "battles", "techs"]
    stock = {"stock:digimon/koromon": KOROMON, "stock:digimon/greymon": GREYMON}
    vals = []
    for i, n in enumerate(names):
        x = rq.get(n, -1)
        if i == 0 and x != -1:
            x = stock[x]
        elif i in (1, 2) and x != -1 and level != 3:
            x //= 10
        vals.append(x)
    flags = (0x10 if rq.get("care_mistakes_is_max") else 0) | (0x01 if rq.get("battles_is_max") else 0)
    req = struct.pack("<13hBB", *vals, flags, 0)
    fr = [stock[k] for k in t["evolution"]["from"]]
    to = [stock[k] for k in t["evolution"]["into"]]
    path = bytes(fr + [0xFF] * (8 - len(fr)) + to + [0xFF] * (8 - len(to)))
    ta = t["training_anims"]
    i = v - FIRST_SLOT
    bones_at = ARENA + L["CONTENT_OFF_SLOT_BONES"] + i * L["CONTENT_STRIDE_SLOT_BONES"]
    name_at = ARENA + L["CONTENT_OFF_SLOT_MODEL_NAMES"] + i * L["CONTENT_STRIDE_SLOT_MODEL_NAMES"]
    skel = struct.unpack("<I", disc.ex(L["CONTENT_SRC_SKELETONS"] + AGUMON * 4, 4))[0]
    mmd = struct.unpack("<I", disc.ex(L["CONTENT_SRC_MMD_NAMES"] + AGUMON * 4, 4))[0]
    return {
        "DIGIMON_DATA": dd, "RAISE": raise_, "EVO_GAINS": gains, "EVO_REQ": req, "EVO_PATHS": path,
        "TRAIN_ANIM": bytes([ta["offense"], ta["offense_hit_frame"]]), "TRN2_ANIM": bytes([ta["mp"], ta["mp_hit_frame"]]),
        "SKELETONS": struct.pack("<I", bones_at), "MMD_NAMES": struct.pack("<I", name_at),
        "ORIGINAL_TYPES": struct.pack("<h", original_answer(disc, AGUMON)),
        "VBALL_SOUND": disc.ex(L["CONTENT_SRC_VBALL_SOUND"] + AGUMON, 1),
        "ITEM_TAKE": bytes([ra["item_take_distance"]]),
        "SLOT_BONES": disc.ex(skel, bones * 2).ljust(L["CONTENT_STRIDE_SLOT_BONES"], b"\0"),
        "SLOT_MODEL_NAMES": disc.ex(mmd, 16).split(b"\0")[0].ljust(L["CONTENT_STRIDE_SLOT_MODEL_NAMES"], b"\0"),
    }


def slot_run(a, name, state="", packs=None):
    cleanup = install_packs(a, packs or {"dw.test": TEST_PACK})
    try:
        r = Run(a, name, state)
    except BaseException:
        cleanup()
        raise
    r.cleanup = cleanup
    return r


def slot_finish(r, label):
    try:
        bad = r.counters().get("content.slot.unbound_ref", 0)
        r.check(bad == 0, "no reference named an unbound value (content.slot.unbound_ref %d)" % bad)
        dead = r.alive()
        r.check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    try:
        return r.finish(label)
    finally:
        r.cleanup()


def slots_bind(a):
    """Binding the test Digimon fills every row; its DIGIMON_DATA row (and every other) equals the encoding of its
    digimon.toml, computed here from the file and the disc. A second bind gives the same value."""
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    r = slot_run(a, "slots_bind")
    g, check = r.g, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "slots_bind")
        rep = r.report()
        check("1 pack Digimon for the slots" in rep and "slots: 75 free Digimon values (180-254)" in rep,
              "the report: one pack Digimon, 75 free values 180-254")
        check(all(e == 0 and f == 0 for _v, e, _r, f in slot_table(g)), "nothing is bound before the first bind")
        got = bind(r, [TESTER, "dw.test:digimon/nope"])
        v = got[TESTER]
        check(v == FIRST_SLOT, "the tester is bound to the first free value (%s)" % v)
        check(isinstance(got["dw.test:digimon/nope"], str), "an unknown key is refused (%s)" % got["dw.test:digimon/nope"])
        if isinstance(v, int):
            row = slot_table(g)[v - FIRST_SLOT]
            check(row[1:] == (1, 0, 0), "its slot row: entry 1, refs 0, flags 0 (%s)" % (row[1:],))
            tonic = bound_item(g, TONIC_ENTRY)
            check(tonic is not None, "its drop_item, the tonic, is bound with it (value %s)" % tonic)
            want, have = expected_tester(disc, v, tonic), slot_rows(g, v)
            for t in want:
                check(have[t] == want[t], "%s row of %d equals the encoding of digimon.toml%s"
                      % (t, v, "" if have[t] == want[t] else " (have %s, want %s)" % (have[t].hex(), want[t].hex())))
            again = bind(r, [TESTER])[TESTER]
            check(again == v and sum(1 for x in slot_table(g) if x[1]) == 1, "a second bind gives the same value (%s)"
                  % again)
            log = open(r.log, encoding="utf-8", errors="replace").read()
            check("bound %s to %d" % (TESTER, v) in log, "the plan log says it was bound")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "slots_bind")


def slots_free(a):
    """The reference rule: the partner holds its slot across a map load; once the partner changes away the slot stays
    bound until the next map load, which frees it. Counts the backend that ran the map-load sweep."""
    r = slot_run(a, "slots_free")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "slots_free")
        f.enter()
        if g.partner_type != AGUMON:          # the tester borrows AGUM.MMD: the resident model must be that one
            setup(g, AGUMON)
        check(g.partner_type == AGUMON, "the partner is Agumon (%d)" % g.partner_type)
        fresh(g)
        v = bind(r, [TESTER])[TESTER]
        check(v == FIRST_SLOT, "the tester is bound to %s" % v)
        tonic = bound_item(g, TONIC_ENTRY)     # its drop_item, bound with it (verify_items.py drop)
        check(tonic is not None, "its drop_item, the tonic, is bound with it (value %s)" % tonic)
        c0 = r.counters()
        g.d.write_bytes(struct.pack("<i", v), PARTNER_TYPE)      # the partner becomes the tester
        g.advance(30)
        g.warp(112 if g.current_screen != 112 else 106)
        row = slot_table(g)[v - FIRST_SLOT]
        check(row[1] == 1 and row[2] >= 1, "a map load with the tester as partner keeps it bound (entry %d, refs %d)"
              % row[1:3])
        g.d.write_bytes(struct.pack("<i", AGUMON), PARTNER_TYPE)  # the partner changes away
        g.advance(30)
        row = slot_table(g)[v - FIRST_SLOT]
        check(row[1] == 1, "with nothing naming it, the slot stays bound until the next map load (entry %d)" % row[1])
        g.warp(112 if g.current_screen != 112 else 106)
        row = slot_table(g)[v - FIRST_SLOT]
        c1 = r.counters()
        d = {k: c1.get(k, 0) - c0.get(k, 0) for k in c1 if k.startswith("content.") and c1[k] != c0.get(k, 0)}
        print("MEASURE counters over the two map loads: %s" % json.dumps(d, sort_keys=True), flush=True)
        check(row[1] == 0 and row[2] == 0, "the next map load frees it (entry %d, refs %d)" % row[1:3])
        check(d.get("content.slot.freed", 0) == 2, "two values freed, the tester's and its drop's (content.slot.freed %d)"
              % d.get("content.slot.freed", 0))
        sweeps = sum(n for k, n in d.items() if k.startswith("content.hook.mapload."))
        check(sweeps >= 2, "the sweep ran at each map load (%d calls: %s)" % (sweeps, {k.rsplit(".", 1)[1]: n for k, n
              in d.items() if k.startswith("content.hook.mapload.")}))
        log = open(r.log, encoding="utf-8", errors="replace").read()
        check("freed Digimon value %d (%s)" % (v, TESTER) in log, "the plan log says it was freed")
        check("freed item value %s (dw.test:item/tonic)" % tonic in log, "and that its drop, the tonic, was freed")
        again = bind(r, [TESTER])[TESTER]
        check(again == v, "the freed value is bound again first (%s)" % again)
        # Which backend makes the sweep's call: native overlay code off (patched pages interpreted), then on (after a
        # compile pass). The override's counter names the phase at the dispatcher (dw_hook_count.h).
        for label, native in (("native code off", False), ("native code on", True)):
            g.d.cmd("overlay_native_on" if native else "overlay_native_off")
            if native:
                g.d.cmd("autocompile_run")
                g.advance(120)
            c0 = r.counters()
            for _ in range(2):
                g.warp(112 if g.current_screen != 112 else 106)
            c1 = r.counters()
            d = {k.rsplit(".", 1)[1]: c1.get(k, 0) - c0.get(k, 0) for k in c1
                 if k.startswith("content.hook.mapload.") and c1[k] != c0.get(k, 0)}
            print("MEASURE sweep calls, %s: %s" % (label, json.dumps(d, sort_keys=True)), flush=True)
            check(sum(d.values()) == 2, "%s: the sweep ran at both map loads (%s)" % (label, d))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "slots_free")


def savestate_slots(a):
    """A slot bound after a savestate was made is unbound when that state loads; binding again gives the same rows."""
    r = slot_run(a, "savestate_slots")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "savestate_slots")
        f.enter()
        g.savestate("save", 7)
        before = slot_rows(g, FIRST_SLOT)
        v = bind(r, [TESTER])[TESTER]
        check(v == FIRST_SLOT, "bound after the save: %s" % v)
        first = slot_rows(g, v)
        g.savestate("load", 7)
        g.advance(10)
        check(all(e == 0 for _v, e, _r, _f in slot_table(g)), "after the load nothing is bound")
        check(slot_rows(g, FIRST_SLOT) == before, "and value %d's rows are the saved ones again" % FIRST_SLOT)
        check(r.counters().get("content.savestate_other_packs", 0) == 0, "the same pack set: no refill")
        again = bind(r, [TESTER])[TESTER]
        second = slot_rows(g, again) if isinstance(again, int) else {}
        diff = [t for t in first if second.get(t) != first[t]]
        check(again == v and not diff, "binding again gives value %s and identical rows%s"
              % (again, "" if not diff else " (%s differ)" % diff))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "savestate_slots")


def exhaust(a):
    """A throwaway pack of 76 Digimon, generated here: 75 bind, the 76th is refused loudly and nothing is
    overwritten."""
    src = os.path.join(a.build, "verify_content", "exhaust_pack")
    shutil.rmtree(src, ignore_errors=True)
    tester = tester_copy()
    os.makedirs(os.path.join(src, "digimon"))
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.exhaust"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    keys = []
    for i in range(76):
        os.makedirs(os.path.join(src, "digimon", "e%02d" % i))
        with open(os.path.join(src, "digimon", "e%02d" % i, "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(tester.replace('name = "Tester"', 'name = "Exhaust %02d"' % i))
        keys.append("dw.exhaust:digimon/e%02d" % i)
    r = slot_run(a, "exhaust", packs={"dw.exhaust": src})
    g, check = r.g, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "exhaust")
        check("76 pack Digimon for the slots" in r.report(), "the report: 76 pack Digimon")
        got = bind(r, keys[:75])
        check([got[k] for k in keys[:75]] == list(range(FIRST_SLOT, FIRST_SLOT + 75)),
              "75 bind, to 180-254 in key order")
        check([e for _v, e, _r, _f in slot_table(g)] == list(range(1, 76)), "every slot row is bound, entries 1-75")
        snap = g.d.read(ARENA, L["CONTENT_OFF_REGISTRY_HASH"])
        last = bind(r, keys[75:])[keys[75]]
        check(isinstance(last, str) and "ERROR: all 75 Digimon slots are bound" in last,
              "the 76th is refused: %s" % last)
        check(r.counters().get("content.slot.exhausted", 0) == 1, "and counted (content.slot.exhausted)")
        log = open(r.log, encoding="utf-8", errors="replace").read()
        check("ERROR: all 75 Digimon slots are bound; %s is not bound" % keys[75] in log, "and said on the plan log")
        after = g.d.read(ARENA, L["CONTENT_OFF_REGISTRY_HASH"])
        changed = [o for o in range(0, len(snap), 4) if snap[o:o + 4] != after[o:o + 4]]
        check(not changed, "nothing in the arena's tables or slots changed (%d words; first %s)"
              % (len(changed), ["0x%05X" % o for o in changed[:6]]))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    finally:
        shutil.rmtree(src, ignore_errors=True)
    return slot_finish(r, "exhaust")


def slots_evolve(a):
    """Ruling M': a stock In-Training partner (Koromon) meeting the tester's requirements at the decision hour picks
    the tester through a registry edge, and its slot is bound at that moment. Before the hour the Evolution Guide shows
    the tester as the pick with nothing bound. The scene is not played here (model_partner plays one): a savestate made
    just before the hour is loaded back."""
    r = slot_run(a, "slots_evolve", '[[feature]]\npackage_id = "dw.evoguide"\nid = "evoguide"\nenabled = true\n')
    g, f, check = r.g, r.f, r.check
    from verify_evoguide import guide, wait_fresh_model
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "slots_evolve")
        f.enter()
        g.set("evo_timer", 0)
        setup(g, KOROMON)
        check(g.partner_type == KOROMON, "the partner is Koromon (%d)" % g.partner_type)
        fresh(g)
        g.set("evo_timer", 0)
        for at, val in ((P_BASE + 0x10, 900), (P_BASE + 0x12, 600), (P_BASE, 60), (P_BASE + 2, 50), (P_BASE + 4, 40),
                        (P_BASE + 6, 30), (PARA + 0x52, 0), (PARA + 0x42, 46), (PARA + 0x28, 50), (PARA + 0x2A, 50),
                        (PARA + 0x54, 0)):          # weight 46: the tester's 45-55, not the roster ToyAgumon's 49-59
            g.d.write_bytes(struct.pack("<h", val), at)
        guide(g, "open")
        s = wait_fresh_model(g)
        cands = [guide(g, "t %d" % i) for i in range(s["n"])]
        print("MEASURE the guide: pick %d, candidates %s" % (s["pick"], [(c["t"], c["name"], c["pts"], c["score"])
                                                              for c in cands]), flush=True)
        tester = [c for c in cands if c["name"] == "Tester"]
        stock = [c["t"] for c in cands if c["t"] >= 0]
        check((a.roster or stock == [3, 17]) and stock and len(tester) == 1 and tester[0]["t"] < -1
              and cands[-1] == tester[0],
              "the guide lists Koromon's own targets, then the tester, unbound (%s)" % [c["t"] for c in cands])
        check(tester and s["pick"] == tester[0]["t"] and tester[0]["pts"] == 4,
              "the guide's pick is the tester, all four groups met (pick %d)" % s["pick"])
        check(all(e == 0 for _v, e, _r, _f in slot_table(g)), "the guide bound nothing")
        guide(g, "close")
        g.savestate("save", 6)
        g.set("evolution_target", -1)
        g.set("evo_timer", 24)
        chosen, row = -1, None
        for _ in range(200):
            g.advance(10)
            t = struct.unpack("<h", g.d.read(EVO_TARGET, 2))[0]
            if t != -1:
                chosen, row = t, slot_table(g)[0]
                break
        check(chosen == FIRST_SLOT, "the game's own decision at the hour chose value %d (the tester's slot)" % chosen)
        check(row is not None and row[1:3] == (1, 1),
              "the tester was bound at that moment, refs 1 for the pending evolution target (%s)" % (row,))
        c = r.counters()
        check(c.get("content.chooser.handled.in_training", 0) >= 1, "the native In-Training chooser decided")
        g.savestate("load", 6)
        g.advance(10)
        check(all(e == 0 for _v, e, _r, _f in slot_table(g)), "the savestate from before the hour: nothing bound")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "slots_evolve")


# ---- slot species on screen (docs/INTERNALS.md 3.6, "Models, textures and voices") ----------------------------------
NPC_MODELS, PARTNER_MODEL, PARTNER_BUFFER = 0x80137140, 0x801371FC, 0x801878DC   # ModelComponent[5], one, 0x18800 B
MAP_DIGIMON = 0x8013CB50             # MapDigimonEntity[8], 0xC4 B, int16 typeId at +0
GABUMON = 17
FILE_REQUESTS, VLALL_IDS = 0x80154700, 0x80127EFC   # FileRequest[32] (68 B, file_queue.c:13-25); VLALL chunk by type
PLACE_ROOM, HOME = 106, 112          # a quiet stock screen whose MAPHEAD places one Digimon; the screen to leave to
ROW = 0x4800                         # one ALLTIM row: 9 sectors


def original_answer(disc, t):
    """What stock getOriginalType(t) returns (src/main/effect_common.c:320): -1 above 0xB0, else the row, or t when
    the row is negative."""
    if t > 0xB0:
        return -1
    row = struct.unpack("<h", disc.ex(L["CONTENT_SRC_ORIGINAL_TYPES"] + 2 * t, 2))[0]
    return t if row < 0 else row


def expected_display(disc, v, roster):
    """The rows that draw and name the tester at v: the model lender's (stock:model/agum -> Agumon) battle-banner
    glyphs and cup icon from STD_REL.BIN (the roster keeps stock rows below 112), its VS_REMAP row (the fill's stock
    rows and the roster's remap both keep every type up to 65 as itself, roster_cups.vs_remap; Ruling V) and its
    original type as stock getOriginalType answers it."""
    glyph, icons = stock_bytes("STD_GLYPH", disc), stock_bytes("STD_ICONS", disc)
    return {"STD_GLYPH": glyph[AGUMON * 14:AGUMON * 14 + 14], "STD_ICONS": icons[AGUMON:AGUMON + 1],
            "VS_REMAP": bytes([AGUMON]),
            "ORIGINAL_TYPES": struct.pack("<h", original_answer(disc, AGUMON))}


def tim_image(row):
    """(w, h, pixel bytes) of an ALLTIM row: a 4-bit TIM with its CLUT (GAME.md 11.2)."""
    flag, o = struct.unpack_from("<I", row, 4)[0], 8
    if flag & 8:
        o += struct.unpack_from("<I", row, o)[0]
    _bl, _x, _y, w, h = struct.unpack_from("<IHHHH", row, o)
    return w, h, row[o + 12:o + 12 + w * h * 2]


def vram(g, x, y, w, h):
    out = b""
    for r in range(h):
        hx = g.d.cmd("vram_peek", x=x, y=y + r, w=w, h=1)["hex"]
        out += b"".join(struct.pack("<H", int(hx[i:i + 4], 16)) for i in range(0, len(hx), 4))
    return out


def component(g, at):
    """A ModelComponent (include/dw/model.h): useCount, modelPtr, animTablePtr, mmdPtr, pixelPage, clutPage,
    pixelOffsetX, pixelOffsetY, modelId, digiType."""
    return dict(zip(("use", "model", "anim", "mmd", "page", "clut", "ox", "oy", "id", "type"),
                    struct.unpack("<4IHHBBhh", g.d.read(at, 26))))


def texture_match(g, comp, row):
    """The share of the row's pixel halfwords found where uploadModelTexture puts them for this component
    (src/main/model.c:3557). Not all: a model's animations copy texture blocks inside its area as they play (the
    stream's texture-copy instruction, a MoveImage, src/main/anim.c:324-333), so a resident row matches nearly everywhere and
    another species' row does not."""
    w, h, px = tim_image(row)
    x, y = (comp["page"] % 16) * 64 + comp["ox"], (comp["page"] // 16) * 256 + comp["oy"]
    have = vram(g, x, y, w, h)
    return sum(have[i:i + 2] == px[i:i + 2] for i in range(0, len(px), 2)) / (len(px) // 2)


def texture_resident(g, comp, row, label=""):
    m = texture_match(g, comp, row)
    print("MEASURE %stexture match %.4f" % (label, m), flush=True)
    return m >= 0.99


def mmd_same(g, at, mmd):
    """The resident model at `at` has the file's header and animation section. Its TMD half is mapped in place
    (GsMapModelingData, updateTMDTextureData), so it is compared whole only against the same file loaded by the game."""
    _tmd, anim = struct.unpack_from("<II", mmd, 0)
    have = g.d.read(at, len(mmd))
    return have[:8] == mmd[:8] and have[anim:] == mmd[anim:]


def served(r, c0, kind):
    """content.serve.<kind> calls since the counters c0, by backend."""
    c1 = r.counters()
    pre = "content.serve.%s." % kind
    return {k[len(pre):]: c1[k] - c0.get(k, 0) for k in c1 if k.startswith(pre) and c1[k] != c0.get(k, 0)}


def vlall_chunk(disc, t):
    """The partner-voice chunk the stock game reads for type t: DIGIMON_VLALL_SOUND_ID[t] for 1-65, else 15."""
    return disc.ex(VLALL_IDS + t, 1)[0] if 1 <= t <= 65 else 15


def vlall_read(g, disc):
    """The VLALL chunks the file queue's slots last asked for: loadVLALL queues 15 sectors at chunk * 15
    (src/main/sound_async.c:303) and a finished slot keeps its filename and position (CdlLOC, BCD) until reused."""
    lba, q, out = disc.files["VLALL.VHB"][0], g.d.read(FILE_REQUESTS, 32 * 68), []
    bcd = lambda b: (b >> 4) * 10 + (b & 15)
    for i in range(32):
        e = q[i * 68:(i + 1) * 68]
        if e[29:58].split(b"\0")[0] == b"VLALL.VHB":
            sec = (bcd(e[58]) * 60 + bcd(e[59])) * 75 + bcd(e[60]) - 150
            out.append((sec - lba) / 15)
    return out


def place(r, stock_type, key):
    """`content slot place <stock type> <key>` (made at the next VBlank): the reply logged, "-> <value>" or a
    refusal."""
    got = r.cmd("slot place %d %s" % (stock_type, key))
    if not got.startswith("queued"):
        raise RuntimeError("slot place: %s" % got)
    pat = re.compile(r"^place %d %s (.*)$" % (stock_type, re.escape(key)), re.M)
    end = time.time() + 30
    while time.time() < end:
        hits = pat.findall(r.slot_log())
        if hits:
            return hits[-1]
        time.sleep(0.1)
    raise RuntimeError("the placement was never made")


def slot_rows_display(a):
    """Binding the tester writes the rows that draw and name it, each equal to the model lender's from the disc."""
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    r = slot_run(a, "slot_rows_display", ROSTER_STATE.split("\n", 1)[1] if a.roster else "")
    g, check = r.g, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "slot_rows_display" + (" --roster" if a.roster else ""))
        v = bind(r, [TESTER])[TESTER]
        check(v == FIRST_SLOT, "the tester is bound to %s" % v)
        if isinstance(v, int):
            for t, want in expected_display(disc, v, a.roster).items():
                at = ARENA + L["CONTENT_OFF_" + t] + v * L["CONTENT_STRIDE_" + t]
                have = g.d.read(at, len(want))
                check(have == want, "%s row of %d equals the model lender's%s" % (
                    t, v, "" if have == want else " (have %s, want %s)" % (have.hex(), want.hex())))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "slot_rows_display" + (" --roster" if a.roster else ""))


def model_partner(a):
    """The partner evolves into the tester. The evolution's async read (loadMMDAsync, addFileReadRequestPath) is
    served at once, the scene finishes, and the partner buffer holds AGUM.MMD byte for byte as the game itself left it
    when Agumon was the partner."""
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    agum = disc.read("AGUM.MMD")
    chunk, other_chunk = vlall_chunk(disc, AGUMON), vlall_chunk(disc, FIRST_SLOT)
    r = slot_run(a, "model_partner")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "model_partner")
        f.enter()
        if g.partner_type != AGUMON:
            setup(g, AGUMON)
        check(g.partner_type == AGUMON, "the partner is Agumon (%d)" % g.partner_type)
        snap = g.d.read(PARTNER_BUFFER, len(agum))
        check(mmd_same(g, PARTNER_BUFFER, agum), "Agumon's resident model has AGUM.MMD's header and animations")
        setup(g, GABUMON)
        check(g.partner_type == GABUMON and g.d.read(PARTNER_BUFFER, len(agum)) != snap,
              "the partner is Gabumon, another model (%d)" % g.partner_type)
        got = vlall_read(g, disc)
        check(got == [vlall_chunk(disc, GABUMON)] and chunk != other_chunk,
              "the control: the evolution into Gabumon asked for its partner-voice chunk %d (queue: %s)"
              % (vlall_chunk(disc, GABUMON), got))
        v = bind(r, [TESTER])[TESTER]
        check(v == FIRST_SLOT, "the tester is bound to %s" % v)
        c0 = r.counters()
        done = force(g, v)
        check(done and g.partner_type == v, "the evolution into the tester finished (partner %d)" % g.partner_type)
        have = g.d.read(PARTNER_BUFFER, len(agum))
        check(have == snap, "the partner buffer equals Agumon's, as the game loads AGUM.MMD (%d B)" % len(agum))
        check(mmd_same(g, PARTNER_BUFFER, agum), "its header and animations equal the disc's AGUM.MMD")
        got = vlall_read(g, disc)
        check(got == [chunk], "the tester's partner voice is Agumon's chunk %d (stock:voice/agumon), not the default "
              "%d (queue: %s)" % (chunk, other_chunk, got))
        pm = component(g, PARTNER_MODEL)
        check(pm["mmd"] == PARTNER_BUFFER and pm["model"] == PARTNER_BUFFER + struct.unpack_from("<I", agum, 0)[0],
              "PARTNER_MODEL points into the buffer (%s)" % pm)
        for kind in ("model_async", "size", "texture", "voice"):
            d = served(r, c0, kind)
            check(sum(d.values()) >= 1, "content.serve.%s answered the evolution's read (%s)" % (kind, d))
        print("MEASURE served on the evolution: %s" % {k: served(r, c0, k) for k in ("model_async", "size",
                                                                                   "texture", "model")}, flush=True)
        # The async route on both backends: native overlay code off (patched pages interpreted), then on (after a
        # compile pass). The override's counter names the phase at the dispatcher (dw_hook_count.h).
        for label, native in (("native code off", False), ("native code on", True)):
            g.d.cmd("overlay_native_on" if native else "overlay_native_off")
            if native:
                g.d.cmd("autocompile_run")
                g.advance(120)
            setup(g, GABUMON)
            c0 = r.counters()
            check(force(g, v) and g.partner_type == v and g.d.read(PARTNER_BUFFER, len(agum)) == snap,
                  "%s: the evolution into the tester finished with Agumon's model resident" % label)
            d = served(r, c0, "model_async")
            print("MEASURE %s: model_async %s" % (label, d), flush=True)
            check(sum(d.values()) == 1, "%s: content.serve.model_async answered it once (%s)" % (label, d))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "model_partner")


def model_file(a):
    """A generated pack whose Digimon's model is a file (AGUM.MMD's bytes copied from the disc into the build folder,
    never the repo) with no skeleton and no effect_type: the loader warns of both; bound, its slot's skeleton pointer is
    the zeroed slot bones row; the partner evolves into it, the async read is served from the file, the scene finishes
    and the game keeps running with the 0-bone species as partner (not drawn: verify_dw15.py thin_slice draws one)."""
    from dw_tables import DEFAULT_BIN, Disc
    agum = Disc(DEFAULT_BIN).read("AGUM.MMD")
    src = os.path.join(a.build, "verify_content", "modelfile_pack")
    shutil.rmtree(src, ignore_errors=True)
    os.makedirs(os.path.join(src, "digimon", "filemodel"))
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.modelfile"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    tester = tester_copy()
    with open(os.path.join(src, "digimon", "filemodel", "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(tester.replace('model = "stock:model/agum"', 'model = "model.mmd"')
                 .replace('name = "Tester"', 'name = "Filemodel"'))
    with open(os.path.join(src, "digimon", "filemodel", "model.mmd"), "wb") as fh:
        fh.write(agum)
    key = "dw.modelfile:digimon/filemodel"
    try:
        r = slot_run(a, "model_file", packs={"dw.modelfile": src})
    except BaseException:
        shutil.rmtree(src, ignore_errors=True)
        raise
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "model_file")
        rep = r.report()
        where = "warning: dw.modelfile/digimon/filemodel/digimon.toml:model: 'model.mmd' has no "
        check(where + "skeleton: it is served but not drawn" in rep and where + "effect_type: its moves animate but "
              "never hit" in rep and key in rep, "the pack loads with both model-file warnings in the report")
        f.enter()
        setup(g, GABUMON)
        v = bind(r, [key])[key]
        check(v == FIRST_SLOT, "the file-model Digimon is bound to %s" % v)
        if isinstance(v, int):
            i = v - FIRST_SLOT
            bones_at = ARENA + L["CONTENT_OFF_SLOT_BONES"] + i * L["CONTENT_STRIDE_SLOT_BONES"]
            skel = struct.unpack("<I", g.d.read(ARENA + L["CONTENT_OFF_SKELETONS"] + v * 4, 4))[0]
            bones = struct.unpack("<i", g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + v * DD_STRIDE + 20, 4))[0]
            check(skel == bones_at and bones == 0 and g.d.read(bones_at, L["CONTENT_STRIDE_SLOT_BONES"]) ==
                  bytes(L["CONTENT_STRIDE_SLOT_BONES"]),
                  "its skeleton is the zeroed slot bones row, 0 bones (0x%08X, %d)" % (skel, bones))
            c0 = r.counters()
            check(force(g, v) and g.partner_type == v, "the partner evolved into it (%d)" % g.partner_type)
            check(mmd_same(g, PARTNER_BUFFER, agum), "the partner buffer holds model.mmd's header and animations")
            d = served(r, c0, "model_async")
            check(sum(d.values()) == 1, "content.serve.model_async answered it from the file (%s)" % d)
            check(r.counters().get("content.serve.failed", 0) == 0, "no read fell back (content.serve.failed 0)")
            g.advance(300)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        return slot_finish(r, "model_file")
    finally:
        shutil.rmtree(src, ignore_errors=True)


def model_enemy(a):
    """A debug map record places the tester on a stock screen (screen 106's record 0's species becomes the tester's
    value in the map record, LOAD_DIGIMON and SET_DIGIMON), with native overlay code off and then on. Its model is
    resident in an NPC model slot. Then the tester fights as the partner (its type written over Agumon's, whose model,
    skeleton and texture it borrows) in the battle room, and getOriginalType answers its slot value when it attacks.
    A placed enemy tester keeps the stock record's moves, and getOriginalType never saw its value in a 90 s fight, so
    it is not the one tested. The battle room's wild Digimon pull the Tamer into a fight on arrival, so it is only entered last."""
    from dw_tables import DEFAULT_BIN, Disc
    agum = Disc(DEFAULT_BIN).read("AGUM.MMD")
    r = slot_run(a, "model_enemy")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "model_enemy")
        f.enter()
        fresh(g)
        g.warp(PLACE_ROOM)
        stock = struct.unpack("<h", g.d.read(MAP_DIGIMON, 2))[0]
        g.warp(HOME)
        check(0 < stock < FIRST_SLOT, "screen %d's record 0 is stock species %d" % (PLACE_ROOM, stock))
        v = bind(r, [TESTER])[TESTER]
        check(v == FIRST_SLOT, "the tester is bound to %s" % v)
        got = place(r, stock, TESTER)
        check(got == "-> %d" % v, "species %d's records on the next maps are the tester's (%s)" % (stock, got))
        for label, native in (("native code off", False), ("native code on", True)):
            g.d.cmd("overlay_native_on" if native else "overlay_native_off")
            if native:
                g.d.cmd("autocompile_run")
                g.advance(120)
            again = bind(r, [TESTER])[TESTER]    # the last map load freed it: nothing on HOME names it
            check(again == v, "%s: the tester is bound to %s again" % (label, again))
            c0 = r.counters()
            g.warp(PLACE_ROOM)
            recs = [struct.unpack("<h", g.d.read(MAP_DIGIMON + i * 0xC4, 2))[0] for i in range(8)]
            check(v in recs, "%s: a map record of screen %d is the tester (%s)" % (label, PLACE_ROOM, recs))
            comps = [component(g, NPC_MODELS + i * 0x1C) for i in range(5)]
            mine = [c for c in comps if c["type"] == v and c["use"] > 0]
            check(len(mine) == 1 and mmd_same(g, mine[0]["mmd"], agum),
                  "%s: an NPC model slot holds the tester, AGUM.MMD's header and animations (%s)" % (label, mine))
            check(v in r.entity_types(), "%s: an entity on the map is the tester (%s)" % (label, r.entity_types()))
            row = slot_table(g)[v - FIRST_SLOT]
            check(row[1] == 1 and row[2] >= 1,
                  "%s: the record holds the binding (entry %d, refs %d)" % ((label,) + tuple(row[1:3])))
            for kind in ("model", "size", "texture"):
                d = served(r, c0, kind)
                check(sum(d.values()) >= 1, "%s: content.serve.%s answered the load (%s)" % (label, kind, d))
            print("MEASURE %s served: %s" % (label, {k: served(r, c0, k) for k in ("model", "size", "texture")}),
                  flush=True)
            g.warp(HOME)
        r.cmd("slot place off")
        if g.partner_type != AGUMON:
            setup(g, AGUMON)
        check(bind(r, [TESTER])[TESTER] == v, "the tester is bound to %d again" % v)
        g.d.write_bytes(struct.pack("<i", v), PARTNER_TYPE)      # Agumon's model is the tester's: no reload needed
        g.d.cmd("overlay_native_off")        # the battle overlay interpreted (native code on: an earlier run, report)
        c0 = r.counters()
        check(r.battle(), "a battle starts in the battle room with the tester as partner")
        check(g.partner_type == v and v in r.entity_types(), "the tester is in the battle (%s)" % r.entity_types())
        end, d = time.time() + 90, {}
        while time.time() < end and not d:
            g.advance(30)
            d = served(r, c0, "original_type")
        pre = "content.hook.original_type."
        print("MEASURE getOriginalType calls this session, any value: %s"
              % {k[len(pre):]: n for k, n in r.counters().items() if k.startswith(pre)}, flush=True)
        check(sum(d.values()) >= 1, "getOriginalType answered the tester's value when it attacked (%s)" % d)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "model_enemy")


def texture(a):
    """The tester's texture (stock:texture/agumon) is resident in the partner's VRAM area after it evolves in, and a
    generated pack's texture.tim, the same row's bytes copied from the disc into the build folder (never the repo), is
    resident in an NPC's area when that Digimon is placed on a map."""
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    row = disc.read("ALLTIM.TIM")[AGUMON * ROW:(AGUMON + 1) * ROW]
    src = os.path.join(a.build, "verify_content", "texfile_pack")
    shutil.rmtree(src, ignore_errors=True)
    os.makedirs(os.path.join(src, "digimon", "filetex"))
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.texfile"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    tester = tester_copy()
    with open(os.path.join(src, "digimon", "filetex", "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(tester.replace('texture = "stock:texture/agumon"', 'texture = "texture.tim"')
                 .replace('name = "Tester"', 'name = "Filetex"'))
    with open(os.path.join(src, "digimon", "filetex", "texture.tim"), "wb") as fh:
        fh.write(row)
    try:
        r = slot_run(a, "texture", packs={"dw.test": TEST_PACK, "dw.texfile": src})
    except BaseException:
        shutil.rmtree(src, ignore_errors=True)
        raise
    g, f, check = r.g, r.f, r.check
    filetex = "dw.texfile:digimon/filetex"
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "texture")
        f.enter()
        if g.partner_type == AGUMON:
            setup(g, GABUMON)
        check(texture_match(g, component(g, PARTNER_MODEL), row) < 0.5, "the partner's area does not hold the row yet")
        v = bind(r, [TESTER])[TESTER]
        check(force(g, v) and g.partner_type == v, "the partner evolved into the tester (%d)" % g.partner_type)
        check(texture_resident(g, component(g, PARTNER_MODEL), row, "partner "),
              "the tester's ALLTIM row (stock:texture/agumon) is in the partner's VRAM area")
        fresh(g)
        g.warp(PLACE_ROOM)
        stock = struct.unpack("<h", g.d.read(MAP_DIGIMON, 2))[0]
        g.warp(HOME)
        w = bind(r, [filetex])[filetex]
        check(isinstance(w, int) and w != v, "the file-texture Digimon is bound to %s" % w)
        c0 = r.counters()
        got = place(r, stock, filetex)
        g.warp(PLACE_ROOM)
        mine = [c for c in (component(g, NPC_MODELS + i * 0x1C) for i in range(5)) if c["type"] == w and c["use"]]
        check(len(mine) == 1 and texture_resident(g, mine[0], row, "NPC "),
              "texture.tim is in the placed Digimon's VRAM area (%s, %s)" % (got, mine))
        d = served(r, c0, "texture")
        check(sum(d.values()) >= 1, "content.serve.texture answered it (%s)" % d)
        r.cmd("slot place off")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        return slot_finish(r, "texture")
    finally:
        shutil.rmtree(src, ignore_errors=True)


# ---- Saves (docs/INTERNALS.md 3.6, "Saves and pack variables") ------------------------------------------------------
from verify_roster_saves import SAVE_ANYWHERE, TICKING, card_payload   # noqa: E402
from field_drive import HOUR, TRI_STATE, MENU_CURSOR, CURRENT_MENU, YES_NO, UP, RIGHT   # noqa: E402

SPECIAL_FORMS = {6, 11, 39, 53}       # never a stand-in (gen_roster_mod.SPECIAL_FORMS)
RECORD = "card1.content.toml"


def partner_record(g):
    """The partner as the game holds it, as verify_roster_saves.record: type, Stats (moves included), learned moves,
    name, lives, PartnerPara (lifetime and age among it), the saved pstats."""
    p = g.d.read(PARTNER_TYPE, 0x80)
    st = struct.unpack("<I", g.d.read(SCRIPT_STATE, 4))[0] + 0xF5
    return dict(type=struct.unpack_from("<i", p)[0], stats=p[0x38:0x58].hex(), learned=p[0x58:0x68].hex(),
                name=p[0x68:0x7C].hex(), lives=p[0x7C], para=g.d.read(PARA, 0x84).hex(),
                pstats=g.d.read(st + 100, 35).hex())


def same_partner(r, have, want, what):
    """Stats with the move slots, learned moves, name, lives, pstats, and PartnerPara apart from the timers the field
    ticks after Continue (verify_roster_saves.TICKING): remaining lifetime (+48) and age (+4A) included."""
    for k in ("stats", "learned", "name", "lives", "pstats"):
        r.check(have[k] == want[k], "%s: %s as saved (%s)" % (what, k, have[k]))
    diff = [i // 2 for i in range(0, 0x108, 2) if have["para"][i:i + 2] != want["para"][i:i + 2]]
    ticking = set(TICKING) | {0x18, 0x19}     # and poopLevel, which the poop timer raises (seen once after Continue)
    r.check(set(diff) <= ticking, "%s: PartnerPara as saved (lifetime +48, age +4A) apart from the ticking "
            "timers (differ: %s)" % (what, ["+%02X" % o for o in diff]))


def save_anywhere(r):
    """Save Anywhere from the field menu (verify_roster_saves.save_anywhere), at an hour the partner is awake. Returns
    the card's slot 0 payload and the partner as saved, read while the menu still stops game time."""
    g, f, check, i32 = r.g, r.f, r.check, r.f.i32
    wake = struct.unpack("<h", g.d.read(PARA + 8, 2))[0]
    for _ in range(30):
        g.d.write_bytes(struct.pack("<hh", (wake + 1) % 24, 0), HOUR)
        g.advance(60)
        if not g.para_condition & 1:
            break
    g.route("6:triangle,40:none")
    check(f.wait_for(lambda: i32(TRI_STATE) == -1, 10), "field menu open")
    g.route("6:left,20:none")
    check(struct.unpack("<h", g.d.read(MENU_CURSOR, 2))[0] == 6, "cursor on Save")
    g.route("6:cross,30:none")
    check(f.wait_for(lambda: i32(CURRENT_MENU) == 0x45, 10), "save prompt open")
    if g.d.read(YES_NO, 1)[0] != 0:
        g.route("6:up,20:none")
    g.route("6:cross,30:none")
    f.wait_for(lambda: i32(CURRENT_MENU) in (-1, 3, 0x42, 0x46), 20)
    check(i32(CURRENT_MENU) == -1, "save finished without a card error")
    f.wait_for(lambda: i32(TRI_STATE) == -1, 10)
    rec = partner_record(g)
    g.route("6:triangle,40:none")
    f.wait_for(lambda: g.tamer_state == 0, 10)
    return card_payload(r.cards), rec


def save_log(r):
    """`content save log`: the save, load and refusal lines."""
    text = ""
    for _ in range(1000):
        part = r.cmd("save log %d" % len(text))
        if not part:
            return text
        if part.startswith("usage:"):
            raise RuntimeError("no `content save` command: %s" % part.strip())
        text += part
    raise RuntimeError("`content save log` never ended")


def var_set(r, pack, name, value, timeout=30):
    """`content var set` (made at the next VBlank): "ok" or the refusal."""
    got = r.cmd("var set %s %s %d" % (pack, name, value))
    if not got.startswith("queued"):
        raise RuntimeError("var set: %s" % got.strip())
    pat = re.compile(r"^var %s %s = %d (.*)$" % (re.escape(pack), re.escape(name), value), re.M)
    end = time.time() + timeout
    while time.time() < end:
        hits = pat.findall(r.slot_log())
        if hits:
            return hits[-1]
        time.sleep(0.1)
    raise RuntimeError("the var set was never made")


def var_get(r, pack, name):
    got = r.cmd("var get %s %s" % (pack, name)).strip()
    return int(got) if re.fullmatch(r"-?\d+", got) else got


def read_record(cards):
    import tomllib
    p = os.path.join(cards, RECORD)
    return tomllib.load(open(p, "rb")) if os.path.exists(p) else None


def relaunch(r, a, name, state, n):
    """A new session on the same cards (and the packs r installed), on a fresh port: the earlier fails carried over."""
    r.g.shutdown()
    a.port += n
    r2 = Run(a, name, state, cards=r.cards)
    r2.fails[:0] = r.fails
    r2.cleanup = r.cleanup
    return r2


def stand_in_ok(g, t, level):
    dd = ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + t * DD_STRIDE
    return 1 <= t <= 61 and t not in SPECIAL_FORMS and g.d.read(dd + 29, 1)[0] == level


def moves_on_list(g, t, st):
    """Each equipped slot of Stats (st) names a move on t's own list (verify_roster_saves.moves_ok)."""
    dd = g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + t * DD_STRIDE + 35, 16) if g.d.read(0x800A9150, 4) != \
        struct.pack("<I", 0x3C028013) else g.d.read(DIGIMON_DATA + t * DD_STRIDE + 35, 16)
    bad = [m for m in st[12:15] if m != 0xFF and not (0x2E <= m < 0x3E and dd[m - 0x2E] != 0xFF)]
    if st[15] != 0xFF and not (0x2E <= st[15] < 0x3E and 0x3A <= dd[st[15] - 0x2E] < 0x71):
        bad.append(st[15])
    return not bad and st[12] != 0xFF


def hook_delta(r, c0, name):
    """content.hook.<name> calls since the counters c0, by backend (dw_hook_count.h)."""
    pre = "content.hook.%s." % name
    return {k[len(pre):]: v - c0.get(k, 0) for k, v in r.counters().items() if k.startswith(pre) and v != c0.get(k, 0)}


def save_load(a):
    """The tester as partner is saved (Save Anywhere); the card holds a stock stand-in of its level with its moves on
    the stand-in's list, and the content record beside the card keys it. The game is relaunched and the card loaded
    (Continue): the partner is the tester again (bound anew), with the same stats, moves and lifetime, its model and
    texture resident (the sync partner load, readFile/readFileSectors, served). Before the saves pstat 4 is the
    tester (a tournament entry, script_interp.c:1811, as verify_roster_saves' "t" spec writes it), pstat 5 too (with
    --roster: a roster species, 68), and a Battle Mode registration of the tester sits in slot 0: the card holds
    stand-ins at all of them, the record keys them (the registration in both saves: the second carries it by hash), and
    Continue puts the pstats back. --roster: the roster's saves run too; its block (pstat 5) is restored, not stale."""
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    agum = disc.read("AGUM.MMD")
    row = disc.read("ALLTIM.TIM")[AGUMON * ROW:(AGUMON + 1) * ROW]
    state = SAVE_ANYWHERE + (ROSTER_STATE.split("\n", 1)[1] if a.roster else "")
    label = "save_load" + (" --roster" if a.roster else "")
    r = slot_run(a, "save_load", state)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, label)
        f.enter()
        v = bind(r, [TESTER])[TESTER]
        check(force(g, v) and g.partner_type == v, "the partner evolved into the tester (%d)" % g.partner_type)
        fresh(g)
        g.advance(60)
        st = struct.unpack("<I", g.d.read(SCRIPT_STATE, 4))[0] + 0xF5 + 100      # pstats
        p5 = 68 if a.roster else v
        g.d.write_bytes(bytes([0x95, 0x16, v, p5]), st + 2)                     # pstats 2-4: a tournament entry; 5
        p = g.d.read(PARTNER_TYPE, 0x80)                                        # registerBattleData's record, slot 0
        sts = p[0x38:0x58]                                                      # (verify_roster_saves.register)
        hp, mp = struct.unpack_from("<hh", sts, 0x10)
        off, de, spd, brn = struct.unpack_from("<4h", sts, 0)
        disc = struct.unpack("<h", g.d.read(PARA + 0x28, 2))[0]
        reg = struct.pack("<7h", hp, mp, off, de, spd, brn, disc) + p[0x68:0x76] + bytes([v]) + sts[12:15]
        g.d.write_bytes(reg, 0x80131B2C + 0x500)
        if a.roster:                    # slot 1: Machinedramon, 114, which the roster writes to the card as 115 and
            g.d.write_bytes(reg[:0x1C] + bytes([114, 0x2E, 0xFF, 0xFF]), 0x80131B2C + 0x500 + 0x40)  # puts back after
        # The record is written by an override on MemCardSync: a save with native overlay code off, then one with it
        # on (after a compile pass). The counter names the backend of the caller the override saw. Measured: the save
        # menu's caller runs interpreted in both (six saves over five minutes with it on never ran from a shard).
        sums = []
        for phase, native in (("native code off", False), ("native code on", True)):
            g.d.cmd("overlay_native_on" if native else "overlay_native_off")
            if native:
                g.d.cmd("autocompile_run")
                g.advance(300)
            c0 = r.counters()
            s0, rec = save_anywhere(r)
            d = hook_delta(r, c0, "memcardsync")
            print("MEASURE %s: memcardsync %s" % (phase, d), flush=True)
            check(sum(d.values()) == 1 and struct.unpack_from("<i", s0, 0x1B8)[0] < FIRST_SLOT,
                  "%s: the save wrote a stand-in, and the MemCardSync override saw its sync once (%s)" % (phase, d))
            if a.roster:
                c1 = r.counters()
                ex = {k[len("roster.hook.memcardsync."):]: v - c0.get(k, 0) for k, v in c1.items()
                      if k.startswith("roster.hook.memcardsync.") and v != c0.get(k, 0)}
                ids = [g.d.read(0x80131B2C + off + 0x500 + 0x40 + 0x1C, 1)[0] for off in (0, 0xF00)]
                print("MEASURE %s: the roster's MemCardSync exit %s" % (phase, ex), flush=True)
                check(sum(ex.values()) == 1 and s0[0x540 + 0x1C] == 115 and ids == [114, 114],
                      "%s: the roster's MemCardSync exit hook fired once (%s): the card holds 115, both SAVE_FILE "
                      "copies 114 again (%s)" % (phase, ex, ids))
            sums.append(struct.unpack_from("<I", s0, 0x4FC)[0])
        json.dump(dict(record=rec, card_type=struct.unpack_from("<i", s0, 0x1B8)[0]),
                  open(os.path.join(r.out, "saved.json"), "w"), indent=1)
        t = struct.unpack_from("<i", s0, 0x1B8)[0]
        check(stand_in_ok(g, t, 3), "the card names a stock Rookie stand-in, not the slot value (+1B8 = %d)" % t)
        check(moves_on_list(g, t, s0[0x270:0x290]), "the card's equipped moves are on the stand-in's own list (%s)"
              % s0[0x27C:0x280].hex())
        rd = read_record(r.cards)
        ent = [e for e in (rd or {}).get("save", []) if e.get("slot") == 0
               and e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0]]
        check(len(ent) == 1 and ent[0].get("partner", {}).get("key") == TESTER
              and ent[0]["partner"].get("stand_in") == t and "dw.test 1.0.0" in ent[0].get("packs", []),
              "the content record beside the card keys slot 0's save (its checksum) to %s, stand-in %d, pack set "
              "dw.test 1.0.0 (%s)" % (TESTER, t, ent))
        check(s0[0x3ED] == t and (s0[0x3EE] == t or a.roster) and stand_in_ok(g, s0[0x500 + 0x1C], 3),
              "the card holds stand-ins at pstat 4 (%d), pstat 5 (%d) and the registration (%d)"
              % (s0[0x3ED], s0[0x3EE], s0[0x500 + 0x1C]))
        if a.roster:
            check(s0[0x3EE] != 68, "pstat 5 (68, a roster species) went to the card as the roster's stand-in %d"
                  % s0[0x3EE])
        e0 = ent[0] if ent else {}
        check(e0.get("pstat4", {}).get("key") == TESTER and (a.roster or e0.get("pstat5", {}).get("key") == TESTER),
              "the record keys pstat 4%s to the tester (%s, %s)" % ("" if a.roster else " and pstat 5",
                                                                    e0.get("pstat4"), e0.get("pstat5")))
        regs0 = [[x for x in e.get("registrations", []) if x.startswith("0 " + TESTER + " ")]
                 for e in (rd or {}).get("save", []) if e.get("slot") == 0]
        check(len(regs0) == 2 and all(len(x) == 1 for x in regs0), "both saves' entries key registration 0 to the "
              "tester (the second carried it by the record's hash: it stayed a stand-in in RAM) (%s)" % regs0)
        both = sorted(e.get("checksum") for e in (rd or {}).get("save", []) if e.get("slot") == 0)
        check(both == sorted(sums) and sums[0] != sums[1], "slot 0 keeps the save before it too (%s), so a write that "
              "never lands leaves the card's save its keys" % both)
        r = relaunch(r, a, "save_load_continue", state, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the new session filled the arena")
        c0 = r.counters()
        f.enter()
        bound = [s for s in slot_table(g) if s[1] == 1]
        check(len(bound) == 1 and g.partner_type == bound[0][0],
              "the partner is the tester, bound anew (partner %d, bindings %s)" % (g.partner_type, bound))
        same_partner(r, partner_record(g), rec, "after Continue")
        st = struct.unpack("<I", g.d.read(SCRIPT_STATE, 4))[0] + 0xF5 + 100
        ps = g.d.read(st + 4, 2)
        check(ps[0] == g.partner_type and ps[1] == (68 if a.roster else g.partner_type),
              "pstat 4 and pstat 5 are back (%d, %d)" % (ps[0], ps[1]))
        pm = component(g, PARTNER_MODEL)
        check(mmd_same(g, PARTNER_BUFFER, agum) and pm["mmd"] == PARTNER_BUFFER,
              "the partner's model is resident: AGUM.MMD's header and animations in the partner buffer (%s)" % pm)
        check(texture_resident(g, pm, row, "partner "), "the partner's texture (Agumon's ALLTIM row) is in VRAM")
        for kind in ("model", "texture"):   # the partner branch of loadMMD reads into its fixed buffer: no size
            d = served(r, c0, kind)
            check(sum(d.values()) >= 1, "content.serve.%s answered the Continue's sync partner load (%s)" % (kind, d))
        d = hook_delta(r, c0, "loadcheck")
        print("MEASURE Continue: loadcheck %s" % d, flush=True)
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        check("loaded slot 0" in lg and TESTER in lg, "the load is logged with the key it bound")
        if a.roster:
            cnt = r.counters()
            check(not cnt.get("dw.roster.saves.stale") and cnt.get("dw.roster.saves.restored", 0) >= 1,
                  "the roster's block was restored, not judged stale (%s)" % {
                k: c for k, c in cnt.items() if k.startswith("dw.roster")})
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, label)


def saved_cards(a, name):
    """A copy of save_load's cards (run it first) in <out>/<name>_cards; returns (dir, saved.json)."""
    src = os.path.join(a.build, "verify_content", "save_load")
    if not os.path.exists(os.path.join(src, "saved.json")):
        raise SystemExit("run save_load first: %s has no saved.json" % src)
    dst = os.path.join(a.build, "verify_content", name + "_cards")
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(os.path.join(src, "cards"), dst)
    return dst, json.load(open(os.path.join(src, "saved.json")))


def stock_reads_card(a):
    """save_load's card on the stock game: dw.core switched off (the stale off perf --core-off uses, so no arena and
    no dw.content), no packs. Continue loads the stand-in, a real stock partner with the stats saved and its moves on
    its own list, and the game walks."""
    if a.roster:
        raise SystemExit("stock_reads_card has no --roster run: the roster needs dw.core, which this mode switches off")
    cards, saved = saved_cards(a, "stock_reads_card")
    cleanup = install_packs(a, {})
    r = Run(a, "stock_reads_card", PKG("dw.core", "core", on=False), cards=cards)
    r.cleanup = cleanup
    g, f, check = r.g, r.f, r.check
    try:
        f.enter()
        lui = struct.unpack("<I", g.d.read(0x800A9150, 4))[0]
        check(lui == 0x3C028013, "dw.core is off: 0x800A9150 reads the stock lui (%08X)" % lui)
        rec = partner_record(g)
        t = rec["type"]
        check(t == saved["card_type"] and 1 <= t <= 61, "the partner is the card's stand-in %d (is %d)"
              % (saved["card_type"], t))
        want = saved["record"]
        st = bytes.fromhex(rec["stats"])
        check(rec["stats"][:24] == want["stats"][:24] and rec["stats"][32:] == want["stats"][32:],
              "Stats as saved, but the move slots")
        check(moves_on_list(g, t, st), "every equipped move is on %d's own list (%s)" % (t, st[12:16].hex()))
        diff = [i // 2 for i in range(0, 0x108, 2) if rec["para"][i:i + 2] != want["para"][i:i + 2]]
        check(set(diff) <= set(TICKING), "PartnerPara (lifetime, age) as saved (differ: %s)" % diff)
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
        return r.finish("stock_reads_card")
    finally:
        r.cleanup()


def missing_pack(a):
    """save_load's card with the packs folder empty: Continue is refused with a message naming dw.test and the key,
    the player is back on the load screen (the card choice, menu 0x14) and the card file's bytes (and the record's)
    are unchanged."""
    cards, saved = saved_cards(a, "missing_pack")
    files = {n: open(os.path.join(cards, n), "rb").read() if os.path.exists(os.path.join(cards, n)) else None
             for n in ("card1.mcd", RECORD)}
    cleanup = install_packs(a, {})
    r = Run(a, "missing_pack", "", cards=cards)
    r.cleanup = cleanup
    g, f, check, i32 = r.g, r.f, r.check, r.f.i32

    def attempt(label):
        """Cross through Continue until the error box (menu 3) has come and gone back to the card choice."""
        seen, box = [], None
        end = time.time() + 120
        while time.time() < end:
            g.route("6:cross,30:none")
            time.sleep(0.2)
            m = i32(CURRENT_MENU)
            if not seen or seen[-1] != m:
                seen.append(m)
            if m == 3 and box is None:
                box = g.d.read(0x80131144, 32).split(b"\0")[0]    # MEMORY_CARD_ERROR_MESSAGES[2] (main_menu.c:1422)
                r.shot("refused_box_" + label.replace(" ", "_"))
                try:                                                # the message: a host OSD toast, not guest VRAM
                    osd = g.d.cmd("host_osd_shot", path=os.path.join(r.out, "osd_" + label.replace(" ", "_") + ".png"))
                except Exception as e:
                    osd = {"error": repr(e)}
                check(osd.get("ok") and osd.get("width", 0) > 0, "%s: the message is on screen as a host OSD toast "
                      "(%s)" % (label, osd))
            if 3 in seen and m == 0x14 or m == -1 and g.partner_type:
                break
        print("MENUS %s: %s; the box says %r" % (label, ["0x%X" % m for m in seen], box), flush=True)
        check(3 in seen and seen[-1] == 0x14, "%s: the load was refused through the game's error box and the player "
              "is back on the load screen (menus %s)" % (label, ["0x%X" % m for m in seen]))

    try:
        check(r.wait_filled(), "dw.content filled the arena")
        for _ in range(12):
            g.route("6:start,150:none")
        g.advance(120)
        g.route("6:down,90:none")
        for label, native in (("native code off", False), ("native code on", True)):
            g.d.cmd("overlay_native_on" if native else "overlay_native_off")
            if native:
                g.d.cmd("autocompile_run")
                g.advance(120)
            c0 = r.counters()
            attempt(label)
            d = hook_delta(r, c0, "loadcheck")
            print("MEASURE %s: loadcheck %s" % (label, d), flush=True)
            check(sum(d.values()) == 2, "%s: the createSavegameChecksum override saw both of Continue's compares (%s)"
                  % (label, d))
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        check("dw.test" in lg and TESTER in lg and "refused" in lg, "the refusal names the pack dw.test and the key")
        log = open(r.log, encoding="utf-8", errors="replace").read()
        check(re.search(r"dw\.content: .*refused.*dw\.test", log) is not None, "the plan log says it too")
        check(r.counters().get("content.save.refused", 0) == 2, "content.save.refused counted once a refusal")
        check(g.partner_type != saved["record"]["type"] and i32(CURRENT_MENU) != -1, "the world was not entered")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        r.g.shutdown()
        for n, b in files.items():
            now = open(os.path.join(cards, n), "rb").read() if os.path.exists(os.path.join(cards, n)) else None
            check(b is not None and now == b, "%s's bytes are unchanged" % n)
        return r.finish("missing_pack")
    finally:
        r.cleanup()


def record_mismatch(a):
    """save_load's card with its record entries' payload hashes changed and their checksums kept: an entry for another
    save whose byte sum is the same (the checksum alone collides), as a crash before the record write, or two failed
    card writes in a row, leave it. First its .bak still holds the save's entry: Continue finds it there, read only,
    and the tester loads; no file in the card folder changes. Then the .bak is changed the same way: Continue loads the
    card as it is, the stand-in, binds nothing, refuses nothing and says so."""
    cards, saved = saved_cards(a, "record_mismatch")
    rec = os.path.join(cards, RECORD)
    text = open(rec, encoding="utf-8").read()
    bad = re.sub(r'(?m)^payload = "([0-9a-f]{8})"$', lambda m: 'payload = "%08x"' % (int(m.group(1), 16) ^ 1), text)
    open(rec, "w", encoding="utf-8", newline="\n").write(bad)
    open(rec + ".bak", "w", encoding="utf-8", newline="\n").write(text)   # the record as written: the save's entry
    before = files_of(cards)
    cleanup = install_packs(a, {"dw.test": TEST_PACK})
    r = Run(a, "record_mismatch_bak", SAVE_ANYWHERE, cards=cards)
    r.cleanup = cleanup
    g, f, check = r.g, r.f, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        f.enter()
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        check(g.partner_type >= FIRST_SLOT and "loaded slot 0" in lg and "record's backup" in lg,
              "the record has no entry for the save but its .bak has: the tester loads from it (%d)" % g.partner_type)
        r = relaunch(r, a, "record_mismatch", SAVE_ANYWHERE, 1)
        g, f, check = r.g, r.f, r.check
        now = files_of(cards)
        check(now == before, "reading the .bak changed no file in the card folder (%s)"
              % sorted(set(now) ^ set(before) | {n for n in now if now[n] != before.get(n)}))
        open(rec + ".bak", "w", encoding="utf-8", newline="\n").write(bad)
        check(r.wait_filled(), "dw.content filled the arena")
        f.enter()
        check(g.partner_type == saved["card_type"], "the partner is the card's stand-in %d (is %d)"
              % (saved["card_type"], g.partner_type))
        check(not [s for s in slot_table(g) if s[1]], "nothing is bound")
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        check("matches no entry" in lg and r.counters().get("content.save.record_mismatch", 0) == 1,
              "the mismatch is reported and counted")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "record_mismatch")


def files_of(d):
    """{name: bytes} of every file in d."""
    return {n: open(os.path.join(d, n), "rb").read() for n in sorted(os.listdir(d))
            if os.path.isfile(os.path.join(d, n))}


def continue_until_refused(r):
    """From a fresh launch: the title, Continue, cross until the error box has come and gone back to the card choice
    (or the world is entered). Returns the menus seen."""
    g, i32 = r.g, r.f.i32
    for _ in range(12):
        g.route("6:start,150:none")
    g.advance(120)
    g.route("6:down,90:none")
    seen, end = [], time.time() + 120
    while time.time() < end:
        g.route("6:cross,30:none")
        time.sleep(0.2)
        m = i32(CURRENT_MENU)
        if not seen or seen[-1] != m:
            seen.append(m)
        if 3 in seen and m == 0x14 or m == -1 and g.partner_type:
            break
    return seen


def record_unreadable(a):
    """save_load's card (two saves: its record and <record>.bak, the same record refreshed once the write landed) with
    both made unreadable: Continue is refused (whether the save needs a pack cannot be told) and no file in the card
    folder changes. Then a power loss: the record cut short, its .bak good: Continue is not refused; the cut record is
    moved aside untouched and the .bak put back (the save written last is in it, so the tester loads). Last, with the record readable, Continue; the record and its .bak are broken on disk mid-game,
    and the next save leaves both byte for byte as they are (the other slots' keys are in them) and writes this save's
    keys to a file of their own, with an ERROR."""
    cards, saved = saved_cards(a, "record_unreadable")
    rec = os.path.join(cards, RECORD)
    good, good_bak = open(rec, "rb").read(), open(rec + ".bak", "rb").read()
    bad = good + b"\n[[save]\nthis is not toml\n"
    open(rec, "wb").write(bad)
    open(rec + ".bak", "wb").write(bad)
    before = files_of(cards)
    cleanup = install_packs(a, {"dw.test": TEST_PACK})
    r = Run(a, "record_unreadable", SAVE_ANYWHERE, cards=cards)
    r.cleanup = cleanup
    g, f, check, i32 = r.g, r.f, r.check, r.f.i32
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        seen = continue_until_refused(r)
        lg = save_log(r)
        check(3 in seen and seen[-1] == 0x14 and "cannot be read" in lg and "backup" in lg,
              "Continue was refused: neither the record nor its backup can be read (menus %s)"
              % ["0x%X" % m for m in seen])
        r = relaunch(r, a, "record_unreadable_bak", SAVE_ANYWHERE, 1)
        g, f, check = r.g, r.f, r.check
        now = files_of(cards)
        check(now == before, "the refused load changed no file in the card folder (%s)"
              % sorted(set(now) ^ set(before) | {n for n in now if now[n] != before.get(n)}))
        # A power loss cut the record short; its .bak is good.
        open(rec, "wb").write(good[:len(good) // 2])
        open(rec + ".bak", "wb").write(good_bak)
        check(r.wait_filled(), "the new session filled the arena")
        f.enter()
        lg = save_log(r)
        aside = os.path.join(cards, RECORD + ".unreadable")
        check(os.path.exists(aside) and open(aside, "rb").read() == good[:len(good) // 2],
              "the cut record was moved aside untouched (%s)" % os.path.basename(aside))
        check(open(rec, "rb").read() == good_bak and "put back" in lg
              and r.counters().get("content.save.record_restored", 0) >= 1,
              "its backup was put back in its place, and said so")
        check(g.partner_type >= FIRST_SLOT and "matches no entry" not in lg,
              "the backup is the record as last written, the save written last in it: the tester loads (%d)"
              % g.partner_type)
        r = relaunch(r, a, "record_unreadable_save", SAVE_ANYWHERE, 1)
        g, f, check = r.g, r.f, r.check
        open(rec, "wb").write(good)
        open(rec + ".bak", "wb").write(good_bak)
        os.remove(aside)
        check(r.wait_filled(), "the new session filled the arena")
        f.enter()
        check(g.partner_type >= FIRST_SLOT, "with the record readable the tester loads (%d)" % g.partner_type)
        open(rec, "wb").write(bad)
        open(rec + ".bak", "wb").write(bad)
        c0 = r.counters()
        save_anywhere(r)
        side = rec + ".slot0.toml"
        check(open(rec, "rb").read() == bad and open(rec + ".bak", "rb").read() == bad,
              "the save left the unreadable record and its backup byte for byte as they were")
        import tomllib
        ent = tomllib.load(open(side, "rb")).get("save", []) if os.path.exists(side) else []
        check(len(ent) == 1 and ent[0].get("partner", {}).get("key") == TESTER,
              "this save's keys went to a file of their own (%s: %s)" % (os.path.basename(side), ent))
        check(r.counters().get("content.save.recorded_aside", 0) - c0.get("content.save.recorded_aside", 0) == 1
              and "is left as it is" in save_log(r) and "written to" in save_log(r),
              "and said so (ERROR, content.save.recorded_aside)")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "record_unreadable")


def partner_unbound(a):
    """save_load's card with dw.test and a second pack whose override gives the tester 16 moves beside its finisher,
    past the game's 16-entry list: the key resolves but its row is refused, so the partner cannot be bound. Continue is
    refused through the missing-pack path (the error box, back at the card choice, an OSD message giving the bind's
    reason) and no file in the card folder changes."""
    cards, saved = saved_cards(a, "partner_unbound")
    before = files_of(cards)
    src = os.path.join(a.build, "verify_content", "partner_unbound_src")
    shutil.rmtree(src, ignore_errors=True)
    os.makedirs(src)
    open(os.path.join(src, "pack.toml"), "w", encoding="utf-8").write(
        'format = 1\nid = "dw.over16"\nversion = "1.0.0"\ncontent_system = "1.0"\n\n[[depends]]\nid = "dw.test"\n\n'
        '[override."%s"]\nmoves = [%s]\n' % (TESTER, ", ".join(str(m) for m in range(16))))
    cleanup = install_packs(a, {"dw.test": TEST_PACK, "dw.over16": src})
    r = Run(a, "partner_unbound", SAVE_ANYWHERE, cards=cards)
    r.cleanup = cleanup
    g, f, check, i32 = r.g, r.f, r.check, r.f.i32
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        rep = r.report()
        check(re.search(r"(?m)^pack dw\.over16 ", rep) is not None and re.search(r"(?m)^pack dw\.test ", rep),
              "both packs load (the override is checked alone at load; the merged row only at a bind)")
        seen = continue_until_refused(r)
        try:
            osd = g.d.cmd("host_osd_shot", path=os.path.join(r.out, "osd_refused.png"))
        except Exception as e:
            osd = {"error": repr(e)}
        lg = save_log(r)
        print("SAVE LOG\n" + lg, flush=True)
        check(3 in seen and seen[-1] == 0x14, "Continue was refused through the game's error box and the player is "
              "back on the load screen (menus %s)" % ["0x%X" % m for m in seen])
        check("cannot be given a slot" in lg and "16-entry" in lg and TESTER in lg,
              "the refusal names the partner and the bind's reason")
        check(r.counters().get("content.save.refused", 0) >= 1, "content.save.refused counted")
        check(g.partner_type != saved["record"]["type"] and i32(CURRENT_MENU) != -1, "the world was not entered")
        print("OSD %s" % osd, flush=True)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        r.g.shutdown()
        now = files_of(cards)
        check(now == before, "no file in the card folder changed (%s)"
              % sorted(set(now) ^ set(before) | {n for n in now if now[n] != before.get(n)}))
        return r.finish("partner_unbound")
    finally:
        r.cleanup()


def moves_drop(a):
    """A Digimon whose move list is longer than its model has animations for (AGUM.MMD: 8, GAME.md 11.2) keeps the
    moves that fit, its finisher last: a debug pack (dw.drop) with a 10-move Digimon on stock:model/agum and an override
    giving stock Agumon 8 moves beside its finisher. The report warns for the override and Agumon's row holds 7 moves
    and the finisher; the bind warns and writes the same; the tester (Agumon's 7 and the finisher) keeps all its moves;
    content_check --disc warns for both the same way."""
    import tomllib
    src = os.path.join(a.build, "verify_content", "moves_drop_src", "dw.drop")
    shutil.rmtree(os.path.dirname(src), ignore_errors=True)
    os.makedirs(os.path.join(src, "digimon", "ten"))
    agumon7 = [2, 0, 4, 5, 3, 43, 41]
    open(os.path.join(src, "pack.toml"), "w", encoding="utf-8").write(
        'format = 1\nid = "dw.drop"\nversion = "1.0.0"\ncontent_system = "1.0"\n\n[override."stock:digimon/agumon"]\n'
        'model = "stock:model/mame"\nmoves = [%s]\n' % ", ".join(str(m) for m in agumon7 + [1]))  # MAME.MMD holds
    # 14, but a stock Digimon keeps its own model, so Agumon's 8 still bound the list
    text = tester_copy()
    text = re.sub(r"(?m)^moves = .*$", "moves = [%s]" % ", ".join(str(m) for m in agumon7 + [1, 6, 7]), text)
    open(os.path.join(src, "digimon", "ten", "digimon.toml"), "w", encoding="utf-8").write(text)
    os.makedirs(os.path.join(src, "digimon", "junk"))     # a model file whose animation table cannot be read
    open(os.path.join(src, "digimon", "junk", "digimon.toml"), "w", encoding="utf-8").write(
        re.sub(r'(?m)^model = .*$', 'model = "model.mmd"', text))
    open(os.path.join(src, "digimon", "junk", "model.mmd"), "wb").write(bytes(8))
    fin = tomllib.load(open(os.path.join(TEST_PACK, "digimon", "tester", "digimon.toml"), "rb"))["finisher"]
    want = bytes(agumon7 + [fin] + [0xFF] * 8)
    cc = subprocess.run([os.path.join(a.build, "content_check.exe"), "check", os.path.dirname(src), "--disc",
                         os.path.join(ROOT, "disc", "Digimon World (USA).bin")], capture_output=True, text=True)
    print("CONTENT_CHECK\n" + cc.stdout, flush=True)
    r = slot_run(a, "moves_drop", "", {"dw.test": TEST_PACK, "dw.drop": src})
    g, check = r.g, r.check
    dd = lambda v: g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + v * DD_STRIDE + 35, 16)
    try:
        check(cc.returncode == 0 and "warning: dw.drop:digimon/ten: moves: its model has animations for 8 moves, but "
              "it lists 10 and the finisher" in cc.stdout and "warning: stock:digimon/agumon: moves: its model has "
              "animations for 8 moves, but it lists 8 and the finisher" in cc.stdout
              and "warning: dw.drop:digimon/junk: moves: the move count of its model cannot be read; no moves are "
              "dropped" in cc.stdout,
              "content_check --disc warns for the three, and refuses none")
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "moves_drop")
        rep = r.report()
        check("warning: stock:digimon/agumon: moves: its model has animations for 8 moves; dropped 1" in rep,
              "the report warns that Agumon's override drops move 1")
        check(dd(AGUMON) == want, "Agumon's row holds its 7 moves and the finisher last (%s)" % dd(AGUMON).hex())
        c0 = r.counters()
        got = bind(r, ["dw.drop:digimon/ten", TESTER])
        v, t = got["dw.drop:digimon/ten"], got[TESTER]
        check(isinstance(v, int) and dd(v) == want, "the 10-move Digimon is bound (%s) and its row holds the 7 moves "
              "that fit and the finisher last (%s)" % (v, dd(v).hex() if isinstance(v, int) else ""))
        check(isinstance(t, int) and dd(t) == want, "the tester keeps all of Agumon's moves and its finisher (%s)"
              % (dd(t).hex() if isinstance(t, int) else t))
        check(r.counters().get("content.moves_dropped", 0) - c0.get("content.moves_dropped", 0) == 1,
              "content.moves_dropped counted the one bind that dropped moves")
        log = open(r.log, encoding="utf-8", errors="replace").read()
        check("WARNING: dw.drop:digimon/ten: moves: its model has animations for 8 moves; dropped 1, 6, 7" in log,
              "the plan log names the dropped moves")
        c0 = r.counters()
        j = bind(r, ["dw.drop:digimon/junk"])["dw.drop:digimon/junk"]
        unknown = "WARNING: dw.drop:digimon/junk: moves: the move count of its model cannot be read; no moves are dropped"
        log = open(r.log, encoding="utf-8", errors="replace").read()
        check(isinstance(j, int) and dd(j) == bytes(agumon7 + [1, 6, 7, fin] + [0xFF] * 5),
              "the Digimon whose model's move count cannot be read is bound (%s) with every move it lists (%s)"
              % (j, dd(j).hex() if isinstance(j, int) else ""))
        check(unknown in log and unknown in r.report(), "the plan log and the mod report name it")
        check(r.counters().get("content.moves_unknown", 0) - c0.get("content.moves_unknown", 0) == 1,
              "content.moves_unknown counted it")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "moves_drop")


def boot_state(a):
    """A savestate made before the executable loaded (rewind keeps such states from every boot) is loaded in the
    world: the block it brings is unfilled, and dw.content does not go inert; it fills the block again when the
    re-booted game reaches initializeHeap, and the world is entered on filled tables."""
    cleanup = install_packs(a, {})
    r = Run(a, "boot_state", "")
    r.cleanup = cleanup
    g, f, check = r.g, r.f, r.check
    probe = lambda: struct.unpack("<I", g.d.read(L["CONTENT_STOCK_PROBE"], 4))[0]
    try:
        p0 = probe()
        check(p0 != L["CONTENT_STOCK_PROBE_WORD"], "the state is made before the executable loaded (probe word %08X)"
              % p0)
        g.savestate("save", 5)
        check(r.wait_filled(), "dw.content filled the arena")
        f.enter()
        log = lambda: open(r.log, encoding="utf-8", errors="replace").read()
        fills = log().count("filled: stock rows")
        c0 = r.counters()
        g.savestate("load", 5)
        end = time.time() + 180
        while time.time() < end and log().count("filled: stock rows") == fills:
            time.sleep(0.5)
        check(log().count("filled: stock rows") == fills + 1, "the restored block was filled again (%d fills)"
              % log().count("filled: stock rows"))
        check(r.counters().get("content.hook.heap", 0) - c0.get("content.hook.heap", 0) >= 1,
              "at initializeHeap: the re-boot reached the hook")
        check("inert" not in log(), "dw.content never went inert")
        f.enter()
        check(1 <= g.partner_type < FIRST_SLOT, "the world is entered after the re-boot (partner %d)" % g.partner_type)
        dd3 = g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + AGUMON * DD_STRIDE, DD_STRIDE)
        check(dd3 == g.d.read(DIGIMON_DATA + AGUMON * DD_STRIDE, DD_STRIDE), "the arena's Agumon row is the stock row")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        return r.finish("boot_state")
    finally:
        r.cleanup()


def refusal_state(a):
    """A savestate loaded between a Continue refusal and its error box takes none of that state with it: the refusal
    flags (and the pending save, by the same reset) are reset at every savestate load. The window is shorter than a
    frame, so the state is injected after a savestate is made (`content save flags set`, queued to the next VBlank, the
    emulation thread, and arming no pending save, so no save can record an empty entry), and the savestate loaded."""
    cleanup = install_packs(a, {})
    r = Run(a, "refusal_state", "")
    r.cleanup = cleanup
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        g.savestate("save", 5)
        got = r.cmd("save flags set").strip()
        check(got.startswith("queued"), "the verb is queued to the next VBlank (%s)" % got)
        made, end = None, time.time() + 30
        while made is None and time.time() < end:
            hits = re.findall(r"(?m)^save flags (.*)$", r.slot_log())
            made = hits[-1] if hits else None
            time.sleep(0.1)
        check(made == "refusing 1 error_menu 1 pending 0", "made at the VBlank: the refusal state set, no save "
              "pending (%s)" % made)
        g.savestate("load", 5)
        g.advance(30)
        got = r.cmd("save flags").strip()
        check(got == "refusing 0 error_menu 0 pending 0", "the savestate load reset it (%s)" % got)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        return r.finish("refusal_state")
    finally:
        r.cleanup()


def activation_fail(a):
    """A failed activation (DW_CONTENT_FAULT, a test seam: nothing in a packs folder throws there), with packs/dw.test
    installed. The load failing: dw.content plays with no packs. Its fallback failing too: nothing escapes the
    activation, the report says ERROR and dw.content is inert (no packs, slots or saves) but still fills the arena with
    the stock rows, so dw.core's patches never read an unfilled block. Both times the world is entered."""
    fails, ok = [], 1
    for n, (fault, says) in enumerate((("activate", "playing with no packs"), ("fallback", "ERROR"))):
        a.port += n
        cleanup = install_packs(a, {"dw.test": TEST_PACK})
        try:
            r = Run(a, "activation_fail_" + fault, "", env={"DW_CONTENT_FAULT": fault})
        except BaseException:
            cleanup()
            raise
        r.cleanup = cleanup
        r.fails[:0] = fails
        g, f, check = r.g, r.f, r.check
        try:
            check(r.wait_filled(), "%s: dw.content filled the arena" % fault)
            rep = r.report()
            print("REPORT %s\n%s" % (fault, rep), flush=True)
            check(says in rep and "dw.test:digimon/tester" not in rep, "%s: the report says %r and loads no pack"
                  % (fault, says))
            if fault == "fallback":
                check("inert" in rep, "fallback: dw.content is inert")
            f.enter()
            check(1 <= g.partner_type < FIRST_SLOT, "%s: the world is entered (partner %d)" % (fault, g.partner_type))
            dd3 = g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + AGUMON * DD_STRIDE, DD_STRIDE)
            check(dd3 == g.d.read(DIGIMON_DATA + AGUMON * DD_STRIDE, DD_STRIDE),
                  "%s: the arena's Agumon row is the stock row" % fault)
        except Exception as e:
            check(False, "%s: exception: %r" % (fault, e))
        try:
            dead = r.alive()
            check(dead is None, "%s: the game is still running%s" % (fault, "" if dead is None else ": " + dead))
            fails = list(r.fails)
            ok = r.finish("activation_fail_" + fault)
        finally:
            r.cleanup()
    return ok


LOCK = None


def hold_exclusive(path):
    """Opens path (a file or a folder) with no sharing, as another program can: no one else can read or list it until
    the handle is closed (close_handle)."""
    global LOCK
    import ctypes
    from ctypes import wintypes
    if LOCK is None:
        LOCK = ctypes.WinDLL("kernel32", use_last_error=True)
        LOCK.CreateFileW.restype = wintypes.HANDLE
        LOCK.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                     wintypes.DWORD, wintypes.HANDLE]
    h = LOCK.CreateFileW(path, 0x80000000, 0, None, 3, 0x02000000 if os.path.isdir(path) else 0, None)
    if h in (None, wintypes.HANDLE(-1).value):
        raise RuntimeError("cannot open %s exclusively (%d)" % (path, ctypes.get_last_error()))
    return h


def folder_hash(root, marked):
    """The packs folder's content hash as the framework takes it (mod_packages.cpp folder_content_sha256): every
    regular file in sorted relative-path order as "<path>\0<size>\n<bytes>", and the entry `marked` (a file or a
    folder, not descended into) as "<path>\0unreadable\n"."""
    import hashlib
    items = []
    for dp, dirs, names in os.walk(root):
        rel = os.path.relpath(dp, root).replace(os.sep, "/")
        rel = "" if rel == "." else rel + "/"
        for d in list(dirs):
            if rel + d == marked:
                items.append((rel + d, None))
                dirs.remove(d)
        items += [(rel + n, None if rel + n == marked else os.path.join(dp, n)) for n in names]
    h = hashlib.sha256()
    for rel, path in sorted(items):
        if path is None:
            h.update(rel.encode() + b"\0unreadable\n")
        else:
            b = open(path, "rb").read()
            h.update(rel.encode() + b"\0" + str(len(b)).encode() + b"\n" + b)
    return h.hexdigest()


def unreadable_pack(a):
    """One unreadable file, then one unreadable folder, in mods/packs (held open with no sharing, as another program
    can) no longer stops the launch: the plan resolves, the pack holding it is refused with a report line naming it,
    and the other pack, packs/dw.test, loads. Last a file that opens but reads short (a byte-range lock): the same. Each time the arena's folder hash (dw_content.cpp folder_sha256) is the framework's formula with that
    entry marked unreadable (folder_hash), as psxrecomp's mod_packages_test checks the framework's own."""
    import msvcrt
    src = os.path.join(a.build, "verify_content", "unreadable_src", "dw.lock")
    shutil.rmtree(os.path.dirname(src), ignore_errors=True)
    shutil.copytree(TEST_PACK, src)
    pt = os.path.join(src, "pack.toml")
    text = re.sub(r'(?m)^id = .*$', 'id = "dw.lock"', open(pt, encoding="utf-8").read())
    open(pt, "w", encoding="utf-8").write(text)
    os.makedirs(os.path.join(src, "notes"))
    open(os.path.join(src, "notes", "readme.txt"), "w").write("held open\n")
    fails, ok = [], 1
    packs = os.path.join(a.build, "mods", "packs")
    for n, (held, how) in enumerate((("notes/readme.txt", "held"), ("notes", "held"), ("notes/readme.txt", "locked"))):
        a.port += min(n, 1)
        cleanup = install_packs(a, {"dw.test": TEST_PACK, "dw.lock": src})
        want = folder_hash(packs, "dw.lock/" + held)
        if how == "held":
            h = hold_exclusive(os.path.join(packs, "dw.lock", held))
            release = lambda h=h: LOCK.CloseHandle(h)
        else:
            f = open(os.path.join(packs, "dw.lock", held), "r+b")
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 10)
            release = lambda f=f: (msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 10), f.close())
        label = "unreadable_pack_" + held.replace("/", "_") + ("_locked" if how == "locked" else "")
        entry, held = held, held + (" (bytes locked)" if how == "locked" else "")
        try:
            r = Run(a, label, "")
        except Exception as e:
            release()
            cleanup()
            fails.append("%s: the game did not start: %r" % (held, e))
            print("FAIL " + fails[-1], flush=True)
            continue
        r.fails[:0] = fails
        check = r.check
        try:
            check(r.wait_filled(), "%s: the game started and dw.content filled the arena" % held)
            rep = r.report()
            print("REPORT %s\n%s" % (held, rep), flush=True)
            check(re.search(r"(?m)^pack dw\.test 1\.0\.0 ", rep) is not None and "  " + TESTER + "\n" in rep,
                  "%s: dw.test loads" % held)
            check("refused pack dw.lock" in rep and re.search(r"(?m)^problem: dw\.lock/%s: .*cannot be read"
                                                              % re.escape(entry), rep) is not None,
                  "%s: dw.lock is refused, the line naming it" % held)
            got = re.search(r"folder sha256 ([0-9a-f]{64})", rep)
            check(got is not None and got.group(1) == want, "%s: the arena's folder hash is the framework's formula "
                  "with the entry unreadable (%s, want %s)" % (held, got and got.group(1), want))
        except Exception as e:
            check(False, "%s: exception: %r" % (held, e))
        try:
            dead = r.alive()
            check(dead is None, "%s: the game is still running%s" % (held, "" if dead is None else ": " + dead))
            fails = list(r.fails)
            ok = r.finish(label)
        finally:
            release()
            cleanup()
    if fails and not ok:
        print("RESULT unreadable_pack: FAIL %s" % fails, flush=True)
    return 1 if fails else ok


VS_BUFFER_PTR, VS_PLAYER_INDEX, TITLE_CURSOR = 0x801346D4, 0x8013505C, 0x801316B8


def versus(a):
    """save_load's card in Versus mode (Battle Mode), the test pack installed: when player 1's card is read, its
    registration 0 (the tester's stand-in on the card) is bound on demand and the copied buffer names the tester's slot
    value with its own move slots. The harness drives pad 1 only, so player 2's buffer is a copy of player 1's and the
    menu is sent on to the fighter select (menu 0x38), which is shot. [--roster]: the roster's Versus hook runs first."""
    cards, saved = saved_cards(a, "versus")
    state = ROSTER_STATE.split("\n", 1)[1] if a.roster else ""
    label = "versus" + (" --roster" if a.roster else "")
    cleanup = install_packs(a, {"dw.test": TEST_PACK})
    r = Run(a, "versus", state, cards=cards)
    r.cleanup = cleanup
    g, f, check, i32 = r.g, r.f, r.check, r.f.i32
    entry = [e for e in (read_record(cards) or {}).get("save", []) if e.get("slot") == 0][-1]
    reg0 = [x for x in entry.get("registrations", []) if x.startswith("0 ")][0].split()
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        for _ in range(12):
            g.route("6:start,150:none")
        for _ in range(3):
            g.route("6:down,40:none")
        check(g.d.read(TITLE_CURSOR, 1)[0] == 3, "title cursor on Battle Mode")
        for _ in range(40):
            if i32(CURRENT_MENU) & 0xFFFF == 0x32 and g.d.read(VS_PLAYER_INDEX, 1)[0] == 1:
                break
            g.route("6:cross,60:none")
        check(i32(CURRENT_MENU) & 0xFFFF == 0x32 and g.d.read(VS_PLAYER_INDEX, 1)[0] == 1,
              "player 1's card was read: Versus mode asks player 2 for a card")
        vsb = struct.unpack("<I", g.d.read(VS_BUFFER_PTR, 4))[0]
        vsb = vsb if 0x80000000 <= vsb < 0x80200000 else VS_BUFFER_PTR
        rec0 = g.d.read(vsb, 0x40)
        bound = [s_ for s_ in slot_table(g) if s_[1] == 1]
        name = g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + rec0[0x1C] * DD_STRIDE, 20).split(b"\0")[0]
        print("VERSUS slot 0: id %d moves %s; bound %s; species name %r" % (rec0[0x1C], rec0[0x1D:0x20].hex(), bound,
                                                                           name), flush=True)
        check(len(bound) == 1 and rec0[0x1C] == bound[0][0] and name == b"Tester",
              "registration 0 is the tester, bound on demand (id %d, bound %s, name %r)" % (rec0[0x1C], bound, name))
        check(rec0[0x1D:0x20].hex() == reg0[3], "with its own move slots (%s, recorded %s)"
              % (rec0[0x1D:0x20].hex(), reg0[3]))
        check("versus: slot 0's registrations 0 " + TESTER in save_log(r), "the binding is logged")
        g.d.write_bytes(g.d.read(vsb, 0xA00), vsb + 0xA00)        # player 2: the same card's registrations
        g.d.write_bytes(struct.pack("<i", 0x38), 0x80135068)       # TARGET_MENU: on to the fighter select
        g.advance(600)
        r.shot("versus_select")
        for _ in range(2):                                         # 1 vs 1: player 1's fighter list, portraits drawn
            g.route("6:cross,60:none")
            g.advance(120)
        r.shot("versus_fighters")
        # The portrait (Ruling V): dw.core's words read the type through VS_REMAP, whose row for the tester is its
        # model lender's (Agumon, 3), roster on or off. Judged from the frame's GPU commands as verify_versus.py does:
        # the tester's place draws Agumon's cell (3 - 3 = 0) with Agumon's palette row, DIGIMON_SPRITE_CLUT[3].
        from verify_versus import portraits
        clut = g.d.read(0x8012F528, 68)
        quads, end = [], time.time() + 20
        while time.time() < end and not quads:
            quads = portraits(g.d.cmd("gpu_frame_dump", frame=g.d.frame() - 1, count=20000).get("entries", []))
            time.sleep(0.2)
        cells = sorted(set(q[:2] for q in quads))
        print("VERSUS fighter screen portraits (cell, palette row): %s" % cells, flush=True)
        check((0, clut[AGUMON]) in cells, "the tester's portrait is its model lender's, Agumon's: cell 0, palette row "
              "%d (seen %s)" % (clut[AGUMON], cells))
        dead = r.alive()
        check(dead is None, "the fighter select runs with the tester in both lists%s" % ("" if dead is None else
                                                                                      ": " + dead))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, label)


def vars_mode(a):
    """A pack variable set before a save survives the save and a load; one set after the save is not on the card.
    The per-pack limit (32) refuses the 33rd name, and an unknown pack is refused."""
    r = slot_run(a, "vars", SAVE_ANYWHERE)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "vars")
        f.enter()
        check(var_set(r, "dw.test", "answer", 42) == "ok" and var_get(r, "dw.test", "answer") == 42,
              "dw.test answer = 42 is set and reads back")
        for i in range(31):
            var_set(r, "dw.test", "v%d" % i, i)
        got = var_set(r, "dw.test", "one_too_many", 1)
        check(got.startswith("refused") and "32" in got, "the 33rd variable of a pack is refused (%s)" % got)
        got = var_set(r, "dw.nopack", "x", 1)
        check(got.startswith("refused"), "a pack that is not loaded is refused (%s)" % got)
        save_anywhere(r)
        var_set(r, "dw.test", "answer", 7)
        check(var_get(r, "dw.test", "answer") == 7, "set to 7 after the save")
        rd = read_record(r.cards) or {}
        check(any("dw.test answer 42" in e.get("vars", []) for e in rd.get("save", [])),
              "the record holds dw.test answer 42 (%s)" % [e.get("vars", [])[:3] for e in rd.get("save", [])])
        r = relaunch(r, a, "vars_continue", SAVE_ANYWHERE, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the new session filled the arena")
        f.enter()
        check(var_get(r, "dw.test", "answer") == 42, "after Continue dw.test answer is 42 again (%s)"
              % var_get(r, "dw.test", "answer"))
        check(var_get(r, "dw.test", "v30") == 30, "and v30 is 30")
        lst = r.cmd("var list")
        check(lst.startswith("vars 32 "), "32 variables loaded (%s)" % lst.splitlines()[0])
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "vars")


# ---- raised flags (Part 2, Task 3; spec 3): pack Digimon and stock 63-65 kept by key in the per-save raised set ------
PANJYAMON, STOCK_63 = 63, "stock:digimon/panjyamon"


def raised(r, what):
    """`content raised <key | species>`: 1 or 0, what hasDigimonRaised answers for it (dw_species_raised; a key
    through its species or its place in the set), else the reply as it came."""
    got = r.cmd("raised %s" % what).strip()
    return int(got) if got in ("0", "1") else got


def guest_raised(r, species, timeout=20):
    """hasDigimonRaised(species) called through the guest's dispatch (its hook) at tickConditions' next entry."""
    n = r.cmd("raised guest").count("\n")
    if r.cmd("raised guest %d" % species).strip() != "queued":
        return "not queued"
    end = time.time() + timeout
    while time.time() < end:
        lines = r.cmd("raised guest").splitlines()
        if len(lines) > n and lines[-1].startswith("%d " % species):
            return int(lines[-1].split()[1])
        r.g.advance(10)
    return "no answer"


def guest_set_raised(r, species, timeout=20):
    """setDigimonRaised(species) called through the guest's dispatch (its hook): True once made."""
    n = r.cmd("raised guest").count("\n")
    if r.cmd("raised guest set %d" % species).strip() != "queued":
        return False
    end = time.time() + timeout
    while time.time() < end:
        lines = r.cmd("raised guest").splitlines()
        if len(lines) > n and lines[-1] == "set %d" % species:
            return True
        r.g.advance(10)
    return False


RAISED_SET = ARENA + L["CONTENT_OFF_RAISED_SET"]


def trigger_band(g):
    """triggers 0x23F-0x241, where stock hasDigimonRaised would look for 63-65: Jijimon's announcements of Agumon..."""
    st = struct.unpack("<I", g.d.read(SCRIPT_STATE, 4))[0] + 0xF5
    return g.d.read(st + 0x23F // 8, 2)


MEMORY_CARD_ID = 0x80135044          # 0: card 1, 0x10: card 2 (main_menu.c's saves write MEMORY_CARD_ID)


def tomllib_load(path):
    import tomllib
    return tomllib.load(open(path, "rb")) if os.path.exists(path) else None


def card_payload_of(path):
    """card_payload for any card file: slot 0's payload."""
    card = open(path, "rb").read()
    blk = next(i for i in range(1, 16) if card[i * 128 + 10:i * 128 + 26] == b"BASLUS-01032DMR0")
    return card[blk * 0x2000 + 0x200:blk * 0x2000 + 0x200 + 0xF00]


def newest_entry(cards, slot=0):
    es = [e for e in (read_record(cards) or {}).get("save", []) if e.get("slot") == slot]
    return es[-1] if es else {}


def raised_keys(e):
    """An entry's raised Digimon as keys: its "<pack> <name>..." strings (Ruling R10)."""
    return {"%s:digimon/%s" % (s.split()[0], n) for s in e.get("raised", []) for n in s.split()[1:]}


def repack(r, a, name, state, packs, n, between=None):
    """relaunch with another packs folder: the earlier fails carried over. between() runs with no game running."""
    r.g.shutdown()
    r.cleanup()
    if between:
        between()
    a.port += n
    cleanup = install_packs(a, packs)
    try:
        r2 = Run(a, name, state, cards=r.cards)
    except BaseException:
        cleanup()
        raise
    r2.fails[:0] = r.fails
    r2.cleanup = cleanup
    return r2


def raised_mode(a):
    """The partner evolves into the tester (setDigimonRaised on its slot value): hasDigimonRaised answers 1 for the
    slot and its key, through the debug read and the game's own call (its hook). First into Panjyamon (63): roster off,
    raised through the set by key; roster on, in the roster's bank; its stock trigger band (Jijimon's announcements)
    untouched either way. Saved, the record's entry lists the keys; relaunched and Continued, they are still 1."""
    state = SAVE_ANYWHERE + (ROSTER_STATE.split("\n", 1)[1] if a.roster else "")
    label = "raised" + (" --roster" if a.roster else "")
    r = slot_run(a, "raised", state)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, label)
        f.enter()
        band = trigger_band(g)
        check(raised(r, TESTER) == 0, "the tester is not raised yet (%s)" % raised(r, TESTER))
        if not a.roster:
            check(raised(r, PANJYAMON) == 0, "nor Panjyamon (%s)" % raised(r, PANJYAMON))
        check(force(g, PANJYAMON), "the partner evolved into Panjyamon (%d)" % g.partner_type)
        check(raised(r, PANJYAMON) == 1 and raised(r, STOCK_63) == 1, "hasDigimonRaised(63) answers 1, by key "
              "too (%s, %s)" % (raised(r, PANJYAMON), raised(r, STOCK_63)))
        got = guest_raised(r, PANJYAMON)
        check(got == 1, "the game's own call of hasDigimonRaised(63) answers 1 (%s)" % got)
        check(trigger_band(g) == band, "triggers 0x23F-0x241 (Jijimon's announcements) are untouched (%s, %s)"
              % (band.hex(), trigger_band(g).hex()))
        if a.roster:                        # a roster species: its flag stays in the roster's bank, 0x2CD + 0
            st = struct.unpack("<I", g.d.read(SCRIPT_STATE, 4))[0] + 0xF5
            check(g.d.read(st + 0x2CD // 8, 1)[0] >> (0x2CD & 7) & 1, "with the roster on, Panjyamon's flag is "
                  "the roster bank's trigger 0x2CD")
        v = bind(r, [TESTER])[TESTER]
        check(force(g, v) and g.partner_type == v, "the partner evolved into the tester (%d)" % g.partner_type)
        check(raised(r, v) == 1 and raised(r, TESTER) == 1, "hasDigimonRaised(%s) answers 1, by key too (%s, %s)"
              % (v, raised(r, v), raised(r, TESTER)))
        got = guest_raised(r, v)
        check(got == 1, "the game's own call of hasDigimonRaised(%s) answers 1 (%s)" % (v, got))
        s0, _rec = save_anywhere(r)
        e = newest_entry(r.cards)
        want = {TESTER} | (set() if a.roster else {STOCK_63})
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and want <= raised_keys(e),
              "the save's record entry lists %s as raised (%s)" % (sorted(want), e.get("raised")))
        r = relaunch(r, a, "raised_continue", state, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the new session filled the arena")
        f.enter()
        v = g.partner_type
        check(v >= FIRST_SLOT and raised(r, v) == 1 and raised(r, TESTER) == 1, "after Continue the tester (%d) is "
              "still raised (%s, %s)" % (v, raised(r, v), raised(r, TESTER)))
        got = guest_raised(r, v)
        check(got == 1, "and the game's own call of hasDigimonRaised(%d) answers 1 (%s)" % (v, got))
        check(raised(r, PANJYAMON) == 1, "and Panjyamon (%s)" % raised(r, PANJYAMON))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, label)


def raised_savestate(a):
    """The set lives in the arena, so a savestate carries it: a state from before the tester was raised brings back
    "not raised", one from after it "raised"."""
    r = slot_run(a, "raised_savestate")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "raised_savestate")
        f.enter()
        g.savestate("save", 7)
        v = bind(r, [TESTER])[TESTER]
        check(force(g, v) and raised(r, TESTER) == 1, "the tester (%s) evolved in and is raised (%s)"
              % (v, raised(r, TESTER)))
        g.savestate("save", 8)
        g.savestate("load", 7)
        g.advance(10)
        check(raised(r, TESTER) == 0, "the state from before: not raised (%s)" % raised(r, TESTER))
        g.savestate("load", 8)
        g.advance(10)
        check(raised(r, TESTER) == 1 and raised(r, g.partner_type) == 1, "the state from after: raised, its slot "
              "%d too (%s, %s)" % (g.partner_type, raised(r, TESTER), raised(r, g.partner_type)))
        # An unbound slot value (200; the tester holds 180): reads 0, and the game's own setDigimonRaised writes
        # nothing, in the set or the triggers.
        st = struct.unpack("<I", g.d.read(SCRIPT_STATE, 4))[0] + 0xF5
        before = g.d.read(st, 100), g.d.read(RAISED_SET, L["CONTENT_ROWS_RAISED_SET"])
        got = guest_set_raised(r, 200)
        after = g.d.read(st, 100), g.d.read(RAISED_SET, L["CONTENT_ROWS_RAISED_SET"])
        check(got and after == before and raised(r, 200) == 0 and guest_raised(r, 200) == 0,
              "unbound 200: setDigimonRaised wrote nothing (triggers %s, set %s) and it reads 0 (%s, %s)"
              % (after[0] == before[0], after[1] == before[1], raised(r, 200), guest_raised(r, 200)))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "raised_savestate")


def raised_missing_pack(a):
    """The tester is raised, then the partner becomes Greymon and the game is saved. Relaunched with no packs, Continue
    loads (the partner is stock): the raised key is not refused, and the next save's entry still lists it. Relaunched
    with a dw.test that is loaded but no longer has the tester (its one Digimon is another), the save made then still
    lists it (final review M3). With the pack back, Continue has the tester raised again."""
    lacks = os.path.join(a.build, "verify_content", "raised_missing_pack_lacks_pack")   # not a Run's own folder
    shutil.rmtree(lacks, ignore_errors=True)
    os.makedirs(os.path.join(lacks, "digimon", "other"))
    shutil.copy2(os.path.join(TEST_PACK, "pack.toml"), lacks)
    tester = tester_copy()
    with open(os.path.join(lacks, "digimon", "other", "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(tester.replace('name = "Tester"', 'name = "Other"'))
    r = slot_run(a, "raised_missing_pack", SAVE_ANYWHERE)
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "raised_missing_pack")
        f.enter()
        v = bind(r, [TESTER])[TESTER]
        check(force(g, v) and force(g, GREYMON), "the partner evolved into the tester (%s), then Greymon (%d)"
              % (v, g.partner_type))
        save_anywhere(r)
        check(TESTER in raised_keys(newest_entry(r.cards)), "the record lists the tester as raised (%s)"
              % newest_entry(r.cards).get("raised"))
        cards = r.cards                     # card 2 a copy of card 1 (the run's own copies, never the seed's)
        r = repack(r, a, "raised_missing_pack_none", SAVE_ANYWHERE, {}, 1,
                   between=lambda: shutil.copy2(os.path.join(cards, "card1.mcd"), os.path.join(cards, "card2.mcd")))
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with no packs filled the arena")
        f.enter()
        check(g.partner_type == GREYMON and not r.counters().get("content.save.refused"),
              "Continue loaded, not refused: the partner is Greymon (%d)" % g.partner_type)
        # Continued from card 1, saved to card 2: the key comes from card 1's record, the stamp's card (round 2).
        card1_files = {n: open(os.path.join(cards, n), "rb").read() for n in os.listdir(cards)
                       if n.startswith("card1.content.toml")}
        g.d.write_bytes(struct.pack("<I", 0x10), MEMORY_CARD_ID)
        save_anywhere(r)
        g.d.write_bytes(struct.pack("<I", 0), MEMORY_CARD_ID)
        e2 = [x for x in (tomllib_load(os.path.join(cards, "card2.content.toml")) or {}).get("save", [])
              if x.get("slot") == 0]
        sum2 = struct.unpack_from("<I", card_payload_of(os.path.join(cards, "card2.mcd")), 0x4FC)[0]
        check(e2 and e2[-1].get("checksum") == sum2 and TESTER in raised_keys(e2[-1]),
              "saved to card 2, its new entry lists %s from card 1's record (%s)"
              % (TESTER, e2[-1].get("raised") if e2 else None))
        check(card1_files == {n: open(os.path.join(cards, n), "rb").read() for n in os.listdir(cards)
                              if n.startswith("card1.content.toml")}, "card 1's record files are unchanged")
        s0, _rec = save_anywhere(r)
        e = newest_entry(r.cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and TESTER in raised_keys(e),
              "the save made without the pack still lists %s as raised (%s)" % (TESTER, e.get("raised")))
        # Ruling R11: the key comes from the record entry the arena's stamp names, so a state carries it into a fresh
        # launch that never Continued.
        g.savestate("save", 7)
        r = repack(r, a, "raised_missing_pack_state", SAVE_ANYWHERE, {}, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "a fresh launch with no packs filled the arena")
        g.savestate("load", 7)
        g.advance(120)
        check(g.partner_type == GREYMON, "the state is loaded, no Continue: the partner is Greymon (%d)"
              % g.partner_type)
        s0, _rec = save_anywhere(r)
        e = newest_entry(r.cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and TESTER in raised_keys(e),
              "saved from the state, the new entry still lists %s (%s)" % (TESTER, e.get("raised")))
        r = repack(r, a, "raised_missing_pack_lacks", SAVE_ANYWHERE, {"dw.test": lacks}, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with a dw.test that lacks the tester filled the arena")
        f.enter()
        check(g.partner_type == GREYMON and r.cmd("get dw.test:digimon/other").startswith("pack dw.test")
              and r.cmd("get " + TESTER).startswith("unknown key"),
              "Continue loaded with dw.test loaded but no tester in it (partner %d, tester raised %s)"
              % (g.partner_type, raised(r, TESTER)))
        s0, _rec = save_anywhere(r)
        e = newest_entry(r.cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and TESTER in raised_keys(e),
              "the pack is loaded but lacks the tester: the save still lists %s (%s)" % (TESTER, e.get("raised")))
        r = repack(r, a, "raised_missing_pack_back", SAVE_ANYWHERE, {"dw.test": TEST_PACK}, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with the pack back filled the arena")
        f.enter()
        check(raised(r, TESTER) == 1, "with the pack back the tester is raised (%s)" % raised(r, TESTER))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "raised_missing_pack")


def raised_cross(a):
    """Ruling R11: a state from save A loaded after save B carries A's keys, never B's. With dw.test and a generated
    dw.two: Panjyamon, the tester, then Greymon, save A ({tester}, stock panjyamon); then dw.two's Digimon and Greymon,
    save B ({tester, other}). A savestate only loads under its own pack set, so both states are made with no packs:
    on a copy of the cards taken after save A, Continue loads A and a state is made; on the cards themselves (whose
    record holds both entries) Continue loads B, then A's state (copied over) is loaded, and the next save lists the
    tester and Panjyamon, not dw.two's Digimon. Then a refill (the stored hash zeroed, as a block from another pack
    set: the backstop) keeps Panjyamon raised."""
    two = os.path.join(a.build, "verify_content", "raised_cross_pack")
    shutil.rmtree(two, ignore_errors=True)
    os.makedirs(os.path.join(two, "digimon", "other"))
    with open(os.path.join(two, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.two"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    tester = tester_copy()
    with open(os.path.join(two, "digimon", "other", "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(tester.replace('name = "Tester"', 'name = "Other"'))
    other = "dw.two:digimon/other"
    cards_a = os.path.join(a.build, "verify_content", "raised_cross_cards_a")
    r = slot_run(a, "raised_cross", SAVE_ANYWHERE, packs={"dw.test": TEST_PACK, "dw.two": two})
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "raised_cross")
        f.enter()
        v = bind(r, [TESTER])[TESTER]
        # With the roster on, Panjyamon is a roster species whose flag is the roster's trigger on the card, not the
        # per-save set (docs/INTERNALS.md 3.6, "Raised flags"), so the record lists only the pack keys.
        stock = set() if a.roster else {STOCK_63}
        check(force(g, PANJYAMON) and force(g, v) and force(g, GREYMON), "Panjyamon, the tester (%s), then Greymon "
              "(%d)" % (v, g.partner_type))
        save_anywhere(r)
        a_keys = raised_keys(newest_entry(r.cards))
        check(a_keys == {TESTER} | stock, "save A lists the tester and Panjyamon (%s)" % sorted(a_keys))
        shutil.rmtree(cards_a, ignore_errors=True)
        shutil.copytree(r.cards, cards_a)
        w = bind(r, [other])[other]
        check(force(g, w) and force(g, GREYMON), "dw.two's Digimon (%s), then Greymon (%d)" % (w, g.partner_type))
        save_anywhere(r)
        b_keys = raised_keys(newest_entry(r.cards))
        check(b_keys == {TESTER, other} | stock, "save B adds dw.two's Digimon (%s)" % sorted(b_keys))
        cards_b = r.cards
        r.cards = cards_a                                           # the next session plays the copy
        r = repack(r, a, "raised_cross_a", SAVE_ANYWHERE, {}, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with no packs filled the arena")
        f.enter()
        check(raised(r, PANJYAMON) == 1 and raised(r, TESTER) == 0, "Continue loaded save A: Panjyamon raised, the "
              "tester not loaded (%s, %s)" % (raised(r, PANJYAMON), raised(r, TESTER)))
        g.savestate("save", 7)
        states = [p for p in glob.glob(os.path.join(cards_a, "**", "*slot07*"), recursive=True) if os.path.isfile(p)]
        for p in states:
            dst = os.path.join(cards_b, os.path.relpath(p, cards_a))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(p, dst)
        check(states, "A's state is copied beside the cards that hold save B (%s)"
              % [os.path.relpath(p, cards_a) for p in states])
        r.cards = cards_b
        r = repack(r, a, "raised_cross_b", SAVE_ANYWHERE, {}, 1)
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "the session with no packs filled the arena")
        f.enter()
        check(g.partner_type == GREYMON, "Continue loaded save B (partner %d)" % g.partner_type)
        g.savestate("load", 7)
        g.advance(120)
        s0, _rec = save_anywhere(r)
        e = newest_entry(r.cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and raised_keys(e) == {TESTER} | stock,
              "saved from A's state: the tester and Panjyamon, not dw.two's Digimon (%s)" % e.get("raised"))
        c0 = r.counters().get("content.savestate_other_packs", 0)
        g.d.write_bytes(bytes(32), ARENA + L["CONTENT_OFF_REGISTRY_HASH"])
        g.savestate("save", 8)
        g.savestate("load", 8)
        g.advance(30)
        check(r.counters().get("content.savestate_other_packs", 0) == c0 + 1, "a block with another hash is refilled")
        check(raised(r, PANJYAMON) == 1 and guest_raised(r, PANJYAMON) == 1, "Panjyamon is still raised after the "
              "refill (%s)" % raised(r, PANJYAMON))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "raised_cross")


# ---- the end-to-end proof (Task 10): the test pack loads, evolves in and out, fights; a broken folder is refused ------
from field_drive import IS_SCRIPT_PAUSED, PARTNER_STATS, PARTNER_ANIM   # noqa: E402
from verify_roster_training import idle   # noqa: E402

SCRATCH_TOP = 0x8013520C             # EVL's shard write pointer (MAIN_D_8013520C, src/evl/evl.c:1031,1114)
STOCK_SHARDS, BONE_ORDER = 0x80066274, 0x80067994   # EVL's stock shard array and what follows it (GAME.md 12.2)
SHARD_PC = (0x80061D84, 0x800621CC)  # EVL_buildShardSet (config/us/symbols_evl.txt)
SHARDS = (ARENA + L["CONTENT_OFF_EVL_SHARDS"], ARENA + L["CONTENT_OFF_EVL_SHARDS"] + L["CONTENT_STRIDE_EVL_SHARDS"])
ARENA_SIZE = 0x28000


def report_ok(r, keys):
    """The content report lists every key and says 0 problems; returns the report."""
    rep = r.report()
    r.check(all(("  %s\n" % k) in rep for k in keys) and " 0 problem(s)" in rep and "refused" not in rep
            and "problem:" not in rep, "the report lists %s with no refusal or problem" % ", ".join(keys))
    return rep


def load(a):
    """The test pack as a modder ships it: the report lists dw.test:digimon/tester, no problem, no refusal, and the
    pack gives the slots one Digimon."""
    r = slot_run(a, "load")
    check = r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "load")
        rep = report_ok(r, [TESTER])
        print(rep, flush=True)
        check("content: 1 pack(s), 1 loaded, 0 problem(s), 0 conflict(s)" in rep, "one pack, loaded, no conflict")
        check("1 pack Digimon for the slots" in rep, "the slots have the tester")
        head = next((ln for ln in rep.splitlines() if ln.startswith("content: ")), "")
        check("; stock keys using stock keys from the disc (" in head,
              "the mod report's head line names the stock source (%s)" % head)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "load")


DWMOVES_IMPLICIT = "psxrecomp: mod feature dw.moves/moves activated implicitly (required by dw.newmaps/glade)"


def dwmoves_load(a):
    """dw.moves, the port's own moves (Part 9 Phase C, ruling P2), loads exactly when a map mod is on, or when the state
    turns its hidden feature on; no dw.test installed. Four launches, one after the other: every map off (no `pack
    dw.moves`, no implicit activation, the stock 58 techniques on one page); the glade on (the log's implicit
    activation, the pack with its 12 moves and 12 disks, the glade's folder, the moves list past index 63, and a disk
    given binds an item slot and lands in the bag); PKG("dw.moves", "moves") alone (the pack, no implicit activation);
    the glade, the factory and the market on together (dw.moves once, activated implicitly, the three map folders, 76
    moves; no dw.test, which clashes with the glade on MAYO03). Run folders are dwmoves_load_*, apart from
    verify_moves.py's dwmoves_off."""
    from verify_items import give, item_row
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        raise SystemExit("this mode needs an empty packs folder: %s holds %s" % (packs, os.listdir(packs)))
    # literals, not read from tools/gen_moves.py, so a generator change shows here
    names = ["ember_volley", "sunflare_lance", "rapid_jab", "meteor_fist", "static_tempest", "gale_spiral",
             "thorn_barrage", "bramble_snare", "frost_burst", "glacier_lance", "arc_cannon", "pulse_driver"]
    keys = ["dw.moves:move/" + k for k in names] + ["dw.moves:item/%s_disk" % k for k in names]
    # the pack moves sit from DW_MOVE_FIRST_EXTRA, index 64, on pages 2+ (dw_moves.cpp list()): 64 + 12, two pages
    loaded = "moves count 76 pages 2 "
    disk = "dw.moves:item/ember_volley_disk"
    bad = 0
    maps = PKG("dw.newmaps", "glade") + PKG("dw.newmaps.factory", "factory") + PKG("dw.newmaps.market", "market")
    for name, state, on, implicit in (("dwmoves_load_off", "", False, False),
                                      ("dwmoves_load_glade", PKG("dw.newmaps", "glade"), True, True),
                                      ("dwmoves_load_state", PKG("dw.moves", "moves"), True, False),
                                      ("dwmoves_load_maps", maps, True, True)):
        r = Run(a, name, state)
        check = r.check
        try:
            if check(r.wait_filled(), "dw.content filled the arena"):
                rep = r.report()
                print(rep, flush=True)
                st = r.cmd("moves").strip()
                check(("pack dw.moves 1.0.0" in rep) == on, "the report %s `pack dw.moves 1.0.0`" % ("has" if on else
                                                                                                   "has no"))
                if not on:
                    check(st.startswith("moves count 58 pages 1 "), "the stock 58 techniques, one page (%s)" % st)
                else:
                    missing = [k for k in keys if ("  %s\n" % k) not in rep]
                    check(not missing, "the report lists the 12 dw.moves:move and 12 dw.moves:item keys (missing %s)"
                          % missing)
                    check(" 0 problem(s)" in rep and "refused" not in rep and "problem:" not in rep,
                          "no problem, no refusal")
                    check(st.startswith(loaded), "the moves list: %s(%s)" % (loaded, st))
                # the implicit-activation line is printed at startup, before the arena fills (stdout is line-buffered)
                log = open(r.log, encoding="utf-8", errors="replace").read()
                check(("dw.moves/moves activated implicitly" in log) == implicit
                      and (DWMOVES_IMPLICIT in log or name != "dwmoves_load_glade"),
                      "the game log %s dw.moves' implicit activation (%d lines)"
                      % ("has" if implicit else "has no", log.count("dw.moves/moves activated implicitly")))
                if name == "dwmoves_load_maps":
                    check(rep.count("pack dw.moves 1.0.0") == 1, "`pack dw.moves 1.0.0` once in the report (%d)"
                          % rep.count("pack dw.moves 1.0.0"))
                    check(all("pack %s 1.0.0" % p in rep for p in ("dw.glade", "dw.factory", "dw.market")),
                          "the three map folders load")
                if name == "dwmoves_load_glade":
                    check("pack dw.glade 1.0.0" in rep and "  dw.glade:map/glade\n" in rep, "the glade's folder loads")
                    r.f.enter()
                    r.f.set_bag([])
                    got = give(r, disk, 1)
                    if check(isinstance(got, tuple), "the give is made (%s)" % (got,)):
                        v, slot, n = got
                        b = r.f.bag()
                        entry = item_row(r.g, v)[0]
                        check(128 <= v <= 254 and entry != 0, "%s binds item slot %d (entry %d; 0 is free)"
                              % (disk, v, entry))
                        check((n, b[slot], b[30 + slot]) == (1, v, 1), "bag slot %d holds (%d, %d)"
                              % (slot, b[slot], b[30 + slot]))
            dead = r.alive()
            check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        except Exception as e:
            check(False, "exception: %r" % (e,))
        bad += r.finish("dwmoves_load " + name)
    print("RESULT dwmoves_load: %s" % ("FAIL" if bad else "PASS"), flush=True)
    return 1 if bad else 0


def bad_folder(a):
    """A copy of the test pack (in the build folder, never the repo) with a second folder whose move list names an
    unknown move: that folder is refused, naming its file and field, and the tester still loads and binds."""
    src = os.path.join(a.build, "verify_content", "badfolder_pack")
    shutil.rmtree(src, ignore_errors=True)
    shutil.copytree(TEST_PACK, src)
    os.makedirs(os.path.join(src, "digimon", "broken"))
    tester = tester_copy()
    broken = re.sub(r"(?m)^moves = \[(\d+), ", r'moves = [\1, "stock:move/nope", ', tester)
    assert broken != tester
    with open(os.path.join(src, "digimon", "broken", "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(broken.replace('name = "Tester"', 'name = "Broken"'))
    try:
        r = slot_run(a, "bad_folder", packs={"dw.test": src})
    except BaseException:
        shutil.rmtree(src, ignore_errors=True)
        raise
    check = r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "bad_folder")
        rep = r.report()
        print(rep, flush=True)
        want = "problem: dw.test/digimon/broken/digimon.toml:moves[1]: unknown key 'stock:move/nope'"
        check(want in rep, "the broken folder is refused with its file and field (%s)" % want)
        check(("  %s\n" % TESTER) in rep and "dw.test:digimon/broken" not in rep,
              "the tester is listed, the broken folder is not")
        check("1 pack Digimon for the slots" in rep, "the slots have the tester only")
        got = bind(r, [TESTER, "dw.test:digimon/broken"])
        check(got[TESTER] == FIRST_SLOT, "the tester binds to %s" % got[TESTER])
        check(isinstance(got["dw.test:digimon/broken"], str), "the broken one does not bind (%s)"
              % got["dw.test:digimon/broken"])
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        return slot_finish(r, "bad_folder")
    finally:
        shutil.rmtree(src, ignore_errors=True)


def scene_to(r, target, budget=300):
    """Play an evolution the game has started to its end, writing nothing: wait for the partner to become `target`,
    then press through the scene's boxes until the player has control (tamer 0, partner 1, no script running)."""
    g, f = r.g, r.f
    end = time.time() + budget
    while time.time() < end:
        if g.partner_type == target and idle(g) and f.i32(IS_SCRIPT_PAUSED) == 1:
            return True
        if g.partner_type == target:
            g.route("4:cross,30:none")
        else:
            g.advance(30)
    return False


def keeps_running(r, label):
    """Control has returned and the game runs on: the player has control, frames tick, and a warp (a map load, the
    slot sweep's moment) completes. Not a walk: from where a scene ends a walk can cross an exit."""
    g = r.g
    f0 = g.d.frame()
    ok = idle(g)
    g.advance(60)
    r.check(ok and g.d.frame() > f0, "%s: the player has control and frames tick (%d -> %d)" % (label, f0, g.d.frame()))
    to = HOME if g.current_screen != HOME else PLACE_ROOM
    g.warp(to)
    r.check(g.current_screen == to and idle(g), "%s: a warp to %d completes with control" % (label, to))


def evolve_in(a):
    """The stock In-Training partner (Koromon), its stats poked to meet the tester's requirements, reaches the
    decision hour: the game's own native In-Training chooser picks the tester through its registry edge and binds it,
    and the game plays the evolution scene to its end with nothing written by this tool (no force, no savestate). The
    partner is then the bound value, its buffer holds AGUM.MMD exactly as the game loads it for Agumon (the async model
    path), its species name is the tester's, the game runs on, and a map load keeps the binding (the handoff from
    EVOLUTION_TARGET to the partner's type)."""
    from dw_tables import DEFAULT_BIN, Disc
    agum = Disc(DEFAULT_BIN).read("AGUM.MMD")
    r = slot_run(a, "evolve_in")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "evolve_in")
        f.enter()
        g.set("evo_timer", 0)
        if g.partner_type != AGUMON:          # setup: Agumon's model as the game loads it, the reference
            setup(g, AGUMON)
        check(g.partner_type == AGUMON, "setup: the partner is Agumon (%d)" % g.partner_type)
        snap = g.d.read(PARTNER_BUFFER, len(agum))
        g.set("evo_timer", 0)
        setup(g, KOROMON)                     # setup: a stock In-Training partner
        check(g.partner_type == KOROMON and g.d.read(PARTNER_BUFFER, len(agum)) != snap,
              "setup: the partner is Koromon, another model (%d)" % g.partner_type)
        fresh(g)
        g.set("evo_timer", 0)
        for at, val in ((P_BASE + 0x10, 900), (P_BASE + 0x12, 600), (P_BASE, 60), (P_BASE + 2, 50), (P_BASE + 4, 40),
                        (P_BASE + 6, 30), (PARA + 0x52, 0), (PARA + 0x42, 46), (PARA + 0x28, 50), (PARA + 0x2A, 50),
                        (PARA + 0x54, 0)):          # weight 46: the tester's 45-55, not the roster ToyAgumon's 49-59
            g.d.write_bytes(struct.pack("<h", val), at)
        check(all(e == 0 for _v, e, _r, _f in slot_table(g)), "nothing is bound before the hour")
        c0 = r.counters()
        g.set("evolution_target", -1)
        g.set("evo_timer", 24)
        chosen = -1
        for _ in range(300):
            g.advance(10)
            chosen = struct.unpack("<h", g.d.read(EVO_TARGET, 2))[0]
            if chosen != -1:
                break
        row = slot_table(g)[0]
        check(chosen == FIRST_SLOT, "the game's own decision at the hour chose value %d (the tester's slot)" % chosen)
        check(row[1:3] == (1, 1), "the tester was bound then, refs 1 for the pending target (%s)" % (row,))
        c1 = r.counters()
        d = {k: c1[k] - c0.get(k, 0) for k in c1 if k.startswith("content.chooser.") and c1[k] != c0.get(k, 0)}
        check(d.get("content.chooser.handled.in_training", 0) >= 1, "the native In-Training chooser decided (%s)" % d)
        played = scene_to(r, FIRST_SLOT)
        check(played, "the game played the evolution scene to its end (partner %d, tamer %d, partner state %d)"
              % (g.partner_type, g.tamer_state, g.partner_state))
        g.advance(60)
        check(g.partner_type == FIRST_SLOT, "the partner is the bound value %d (%d)" % (FIRST_SLOT, g.partner_type))
        tgt = struct.unpack("<h", g.d.read(EVO_TARGET, 2))[0]
        check(tgt == -1, "EVOLUTION_TARGET is spent (%d)" % tgt)
        have = g.d.read(PARTNER_BUFFER, len(agum))
        check(have == snap, "the partner buffer equals Agumon's, as the game loads AGUM.MMD (%d B)" % len(agum))
        check(mmd_same(g, PARTNER_BUFFER, agum), "its header and animations equal the disc's AGUM.MMD")
        pm = component(g, PARTNER_MODEL)
        check(pm["mmd"] == PARTNER_BUFFER, "PARTNER_MODEL points at the buffer (%s)" % pm)
        d = served(r, c0, "model_async")
        check(sum(d.values()) == 1, "the scene's async model read was served once (content.serve.model_async %s)" % d)
        name = g.digimon_record(g.partner_type)["name"]
        check(name == "Tester", "the partner's species name is the tester's (%r)" % name)
        keeps_running(r, "after the scene")
        row = slot_table(g)[0]
        check(g.partner_type == FIRST_SLOT and row[1] == 1 and row[2] >= 1,
              "a map load after the scene keeps it bound: the partner's type holds the slot (entry %d, refs %d)"
              % row[1:3])
        r.shot("evolve_in")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "evolve_in")


def tester_partner(r):
    """Setup: the tester bound and made the partner by a real evolution scene (the target supplied, as force does);
    returns its value or None."""
    g, f, check = r.g, r.f, r.check
    f.enter()
    g.set("evo_timer", 0)
    if g.partner_type != AGUMON:
        setup(g, AGUMON)
    v = bind(r, [TESTER])[TESTER]
    check(v == FIRST_SLOT, "setup: the tester is bound to %s" % v)
    ok = isinstance(v, int) and force(g, v) and g.partner_type == v
    check(ok, "setup: the partner evolved into the tester (%d)" % g.partner_type)
    g.set("evo_timer", 0)
    return v if ok else None


def disc_mmd(disc, t):
    """Species t's model file, by its stock MMD_NAMES row."""
    at = struct.unpack("<I", disc.ex(L["CONTENT_SRC_MMD_NAMES"] + 4 * t, 4))[0]
    return disc.read(disc.ex(at, 16).split(b"\0")[0].decode() + ".MMD")


def arena_fixed(g):
    """The arena bytes nothing may write while a stock species evolves: the tables, the bones and names, the
    registry hash, and what follows the shard scratch (the slot table and the pack variables move on their own)."""
    return (g.d.read(ARENA, L["CONTENT_OFF_SLOT_TABLE"]),
            g.d.read(ARENA + L["CONTENT_OFF_REGISTRY_HASH"], L["CONTENT_OFF_PACK_VARS"] - L["CONTENT_OFF_REGISTRY_HASH"]),
            g.d.read(SHARDS[1], ARENA + ARENA_SIZE - SHARDS[1]))


def evolve_out(a):
    """The tester, the partner by a real evolution, its stats shaped to Greymon's live requirements, reaches the
    decision hour: the game's own native Rookie chooser picks Greymon from the tester's bound path row and plays the
    scene. EVL breaks the tester's (Agumon's) model into shards in the arena's shard scratch: every write pointer seen
    stays inside it, EVL_buildShardSet writes nothing into the stock shard array or past it, and no arena byte outside
    the scratch, the slot table and the variables changes. Greymon's model is resident, the game runs on, and the next
    map load frees the tester's slot (nothing names it)."""
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    grey = disc_mmd(disc, GREYMON)
    r = slot_run(a, "evolve_out")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "evolve_out")
        v = tester_partner(r)
        if v is None:
            return slot_finish(r, "evolve_out")
        req = dict(zip(("prev", "hp", "mp", "off", "def", "speed", "brain", "care", "weight", "discipline",
                        "happiness", "battles", "techs", "flags"),
                       struct.unpack("<13hBB", g.d.read(ARENA + L["CONTENT_OFF_EVO_REQ"] + GREYMON * 28, 28))))
        print("MEASURE Greymon's requirements, live: %s" % req, flush=True)
        fresh(g)
        g.set("evo_timer", 0)
        # Meet them: every stat at its requirement (hp, mp are stored /10 for a Champion), care mistakes and battles
        # at theirs (meets a minimum and a maximum alike), weight on it, discipline and happiness full.
        for k, fld in (("hp", "hp"), ("mp", "mp")):
            g.set(fld, max(req[k], 1) * 10)
        for k, fld in (("off", "off"), ("def", "def"), ("speed", "speed"), ("brain", "brain")):
            g.set(fld, max(req[k], 1))
        for fld, val in (("care_mistakes", max(req["care"], 0)), ("weight", max(req["weight"], 0)),
                         ("discipline", 100), ("happiness", 100), ("battles", max(req["battles"], 0))):
            g.set(fld, val)
        fixed = arena_fixed(g)
        g.d.cmd("wtrace_disarm_all")
        g.d.cmd("wtrace_reset")
        g.d.cmd("wtrace_arm", lo="0x%08X" % STOCK_SHARDS, hi="0x%08X" % BONE_ORDER)
        g.d.cmd("wtrace_arm", lo="0x%08X" % SHARDS[0], hi="0x%08X" % (ARENA + ARENA_SIZE))
        g.d.cmd("wtrace_arm", lo="0x%08X" % SCRATCH_TOP, hi="0x%08X" % (SCRATCH_TOP + 4))   # the trace's control
        top0 = struct.unpack("<I", g.d.read(SCRATCH_TOP, 4))[0]
        c0 = r.counters()
        g.set("evolution_target", -1)
        g.set("evo_timer", 72)               # Rookie decides at 72; at 96 a choice of nobody would be Numemon
        chosen, tops = -1, set()
        end = time.time() + 300
        while time.time() < end:
            t = struct.unpack("<h", g.d.read(EVO_TARGET, 2))[0]
            if t != -1 and chosen == -1:
                chosen = t
            top = struct.unpack("<I", g.d.read(SCRATCH_TOP, 4))[0]
            if top != top0:
                tops.add(top)
            if g.partner_type == GREYMON and idle(g) and f.i32(IS_SCRIPT_PAUSED) == 1:
                break
            if g.partner_type == GREYMON:
                g.route("4:cross,30:none")
            else:
                g.advance(5)
        check(chosen == GREYMON, "the game's own decision chose Greymon from the tester's path row (%d)" % chosen)
        c1 = r.counters()
        d = {k: c1[k] - c0.get(k, 0) for k in c1 if k.startswith("content.chooser.") and c1[k] != c0.get(k, 0)}
        check(d.get("content.chooser.handled.rookie", 0) >= 1, "the native Rookie chooser decided (%s)" % d)
        check(g.partner_type == GREYMON and idle(g), "the game played the scene to its end (partner %d)"
              % g.partner_type)
        print("MEASURE shard write pointer: %d values, %s" % (len(tops), ["0x%08X" % x for x in sorted(tops)][-4:]),
              flush=True)
        check(tops and all(SHARDS[0] <= x <= SHARDS[1] for x in tops) and max(tops) > SHARDS[0],
              "every shard write pointer seen lies in the arena's scratch 0x%08X-0x%08X" % SHARDS)

        def dump(lo, hi):
            return g.d.cmd("wtrace_dump", addr_lo="0x%08X" % lo, addr_hi="0x%08X" % hi, count=4096,
                           pc_lo="0x%08X" % SHARD_PC[0], pc_hi="0x%08X" % SHARD_PC[1])["entries"]
        inside, past, stock = dump(*SHARDS), dump(SHARDS[1], ARENA + ARENA_SIZE), dump(STOCK_SHARDS, BONE_ORDER)
        ptr = dump(SCRATCH_TOP, SCRATCH_TOP + 4)
        g.d.cmd("wtrace_disarm_all")
        print("MEASURE EVL_buildShardSet writes traced: scratch %d, past it %d, stock array %d, its pointer %d"
              % (len(inside), len(past), len(stock), len(ptr)), flush=True)
        check(ptr and not stock, "the trace saw EVL_buildShardSet move its pointer (%d writes) and write nothing into "
              "the stock shard array or what follows it (%d)" % (len(ptr), len(stock)))
        # The write trace does not see mod memory (0x9F000000 is not main RAM: 0 writes were traced inside the
        # scratch, where the pointer above shows them), so the arena's side is judged by the pointer and the bytes.
        now = arena_fixed(g)
        check(now == fixed, "no arena byte outside the scratch, the slot table and the variables changed (%s)"
              % [n for n, (x, y) in zip(("tables", "hash", "tail"), zip(now, fixed)) if x != y])
        check(mmd_same(g, PARTNER_BUFFER, grey), "Greymon's model is resident in the partner buffer")
        keeps_running(r, "after the scene")
        row = slot_table(g)[v - FIRST_SLOT]
        check(row[1] == 0, "the next map load frees the tester's slot (entry %d, refs %d)" % row[1:3])
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "evolve_out")


def equip_moves(g, s, fin_anim=None):
    """The partner's battle moves (BaseStats.movesPrio and moves, include/dw/entity.h): the animations in s (three),
    then the finisher's, or none (0xFF)."""
    g.d.write_bytes(bytes([34, 33, 33, 0] + s + [0xFF if fin_anim is None else fin_anim]), PARTNER_STATS + 8)


def land_moves(r, v, anims, fin_anim=None, timeout=360, equip=True):
    """In a battle with value v as the partner: its move animations anims, three equipped at a time (fin_anim in the
    finisher slot, pressed with square whenever its meter is full), until each has played. The enemies' HP is held up
    meanwhile; a damage event is an enemy's HP falling below what the tool last wrote, credited to the partner's last
    move animation. Once every move has played the enemies are let fall, and events are still counted until the battle
    state has left the fight, so a hit that lands after its animation (the finisher's) is not lost. Returns (casts by
    animation, damage events by animation). equip False: the slots are left as they are (a fight lend set them)."""
    g, f = r.g, r.f
    h16 = lambda at: struct.unpack("<h", g.d.read(at, 2))[0]
    moves = anims + ([fin_anim] if fin_anim is not None else [])
    sets = [(anims * 2)[k:k + 3] for k in range(0, len(anims), 3)] if equip else [anims]   # three at a time
    if equip:
        equip_moves(g, sets[0], fin_anim)
    enemies = f.enemies()
    seen, last, phase = {}, None, 0
    written, hits, playing = {}, {}, None   # the HP last written per enemy; damage events by animation
    t0 = time.time()
    while time.time() - t0 < timeout and f.gstate() in BATTLE and g.partner_type == v:
        anim = g.d.read(PARTNER_ANIM, 1)[0]
        if anim != last and anim in moves:
            seen[anim] = seen.get(anim, 0) + 1
        if anim in moves:
            playing = anim                  # the partner's last move: the one its hit belongs to
        last = anim
        done = all(seen.get(x) for x in moves)
        if phase + 1 < len(sets) and all(seen.get(x) for x in sets[phase]):
            phase += 1
            equip_moves(g, sets[phase], fin_anim)
        g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)
        for s in enemies:
            at = NPC_BASE + NPC_SIZE * s + 0x4C
            hp = h16(at)
            if s in written and hp < written[s]:
                hits[playing] = hits.get(playing, 0) + 1
                written[s] = hp             # the next drop is counted from here
            if done:                        # let them fall: from 1, the killing blow still counts
                if written.get(s, 2) > 1 and hp > 1:
                    g.d.write_bytes(struct.pack("<h", 1), at)
                    written[s] = 1
            elif s not in written or hp < 5000:
                g.d.write_bytes(struct.pack("<h", 9000), at)
                written[s] = 9000
        if fin_anim is not None:
            g.route("2:square,2:none", poll_s=0.02)    # the finisher, whenever its meter is full
        else:
            time.sleep(0.02)
    return seen, hits


def fight(a):
    """The tester, the partner by a real evolution, fights a stock enemy in the battle room. Each of its seven moves
    (three equipped at a time) and its finisher (the square button when the meter is full) play, the enemies'
    HP falls below what the tool last wrote while they play (the finisher's too, counted until the battle is over:
    land_moves), getOriginalType answers the tester's value, the enemy falls, the battle ends and control returns on
    the room. The battle banner shows the model lender's glyphs (Ruling P), not judged here."""
    r = slot_run(a, "fight")
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return slot_finish(r, "fight")
        v = tester_partner(r)
        if v is None:
            return slot_finish(r, "fight")
        moves = list(g.d.read(g.digimon_base() + v * DD_STRIDE + 35, 16))
        lender = list(g.d.read(g.digimon_base() + AGUMON * DD_STRIDE + 35, 16))
        check(moves == lender, "the tester's live move list is its model lender's, Agumon's, in Agumon's order, finisher "
              "slot included (Ruling W: a move plays the model's animation for its slot) (%s, Agumon %s)"
              % (moves, lender))
        normal = [i for i, m in enumerate(moves) if m != 0xFF and not 0x3A <= m <= 0x70]
        fin = [i for i, m in enumerate(moves) if 0x3A <= m <= 0x70]
        check(len(normal) >= 3 and len(fin) == 1, "the tester's live move list: %s" % moves)
        anims = [0x2E + i for i in normal]   # an equipped move is its animation, 0x2E + its slot in the list
        fin_anim = 0x2E + fin[0]
        g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
        equip_moves(g, anims[:3], fin_anim)
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), PARTNER_MAX_HP)
        c0 = r.counters()
        started = r.battle()
        check(started, "a battle starts in room %d with the tester as partner" % BATTLE_ROOM)
        room = f.screen()
        if started:
            check(g.partner_type == v and f.enemies(), "the tester fights %s" % [f.npc(s)["type"] for s in f.enemies()])
            seen, hits = land_moves(r, v, anims, fin_anim)
            print("MEASURE casts by animation %s (moves %s, finisher %d); damage events by the move playing %s"
                  % (seen, anims, fin_anim, hits), flush=True)
            for i, x in zip(normal, anims):
                check(seen.get(x, 0) >= 1, "move %d (slot %d, animation %d) played" % (moves[i], i, x))
            check(seen.get(fin_anim, 0) >= 1, "the finisher %d (animation %d) played" % (moves[fin[0]], fin_anim))
            moved = sum(n for k, n in hits.items() if k is not None)
            check(moved >= 1, "the enemies' HP fell below the value the tool last wrote while the tester's moves "
                  "played: %d damage events (%s)" % (moved, hits))
            check(hits.get(fin_anim, 0) >= 1, "the finisher (animation %d) did damage (%d events)"
                  % (fin_anim, hits.get(fin_anim, 0)))
            d = served(r, c0, "original_type")
            check(sum(d.values()) >= 1, "getOriginalType answered the tester's value (%s)" % d)
            end = time.time() + 180
            while time.time() < end and not (f.gstate() == 0 and g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1):
                g.route("4:cross,20:none")
            check(f.gstate() == 0 and g.tamer_state == 0 and f.screen() == room,
                  "the battle ended, won, and control returned on room %d (state %d, tamer %d, room %d)"
                  % (room, f.gstate(), g.tamer_state, f.screen()))
            check(g.partner_type == v, "the partner is still the tester (%d)" % g.partner_type)
            r.shot("after_fight")
            keeps_running(r, "after the battle")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "fight")


ROSTER_ROW_TABLES = EXE_TABLES + list(OVL_TABLES) + ["VS_REMAP", "EVO_PATHS"]


def species_rows(g):
    """Rows 0-179 of every per-species table in the arena, as the readers see them: {table: bytes}."""
    out = {}
    for t in ROSTER_ROW_TABLES:
        # ITEM_TAKE is read at [type - 1]: its row 179 is value 180's, a slot's
        s, n = L["CONTENT_STRIDE_" + t], {"EVO_PATHS_STOCK": 128, "ITEM_TAKE": 179}.get(t, 180)
        out[t] = g.d.read(ARENA + L["CONTENT_OFF_" + t], n * s)
    return out


def roster_parity(a):
    """The roster on, with the test pack: every roster and stock species keeps its rows 0-179 (equal to a roster run
    with no packs), before and after the tester is bound, and verify_roster_evolution.py (the roster's own chooser
    picks 114, Machinedramon's model streams) passes with the pack installed."""
    a.roster = True
    from dw_tables import DEFAULT_BIN, Disc
    port, fails = a.port, []
    base = Run(a, "roster_parity_base", "")
    try:
        ok = base.check(base.wait_filled(), "the base run (roster, no packs) filled the arena")
        want = species_rows(base.g) if ok else None
        fails += base.fails
    finally:
        base.finish("roster_parity (the base run)")
    a.port = port + 1
    r = slot_run(a, "roster_parity")
    r.fails[:0] = fails
    g, check = r.g, r.check
    mmd = os.path.join(a.build, "verify_content", "MUGE.MMD")
    try:
        if not check(r.wait_filled(), "dw.content filled the arena") or want is None:
            return slot_finish(r, "roster_parity")
        rep = report_ok(r, [TESTER])
        check("the Expanded Roster's rows" in rep, "the roster's rows went in")
        have = species_rows(g)
        bad = {t: [i for i in range(len(want[t]) // L["CONTENT_STRIDE_" + t]) if
                   have[t][i * L["CONTENT_STRIDE_" + t]:(i + 1) * L["CONTENT_STRIDE_" + t]] !=
                   want[t][i * L["CONTENT_STRIDE_" + t]:(i + 1) * L["CONTENT_STRIDE_" + t]]] for t in want}
        bad = {t: rows_[:8] for t, rows_ in bad.items() if rows_}
        check(not bad, "with the pack, every species keeps its rows 0-179 in %d tables%s"
              % (len(want), "" if not bad else " (differ: %s)" % bad))
        v = bind(r, [TESTER])[TESTER]
        check(v == FIRST_SLOT, "the tester binds to %s with the roster on" % v)
        check(species_rows(g) == want, "binding it changes no row 0-179")
        want_t = expected_tester(Disc(DEFAULT_BIN), v, bound_item(g, TONIC_ENTRY))["DIGIMON_DATA"]
        check(slot_rows(g, v)["DIGIMON_DATA"] == want_t, "its DIGIMON_DATA row equals the encoding of digimon.toml")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    # verify_roster_evolution.py with the pack still installed: its own fresh port, the roster state, MUGE.MMD from
    # the disc written to the build folder (never the repo).
    rc = None
    try:
        try:
            n = r.counters().get("content.slot.unbound_ref", 0)
            check(n == 0, "no reference named an unbound value (content.slot.unbound_ref %d)" % n)
            dead = r.alive()
            check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        except Exception as e:
            check(False, "exception: %r" % (e,))
        finally:
            r.g.shutdown()                  # before the packs go and before the next game, whatever happened
        open(mmd, "wb").write(Disc(DEFAULT_BIN).read("MUGE.MMD"))
        with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
            fh.write(ROSTER_STATE)
        out = os.path.join(a.build, "verify_content", "roster_parity_evolution")
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(os.path.join(out, "cards"))
        seed_cards(a.seed, os.path.join(out, "cards"))
        p = subprocess.run([sys.executable, os.path.join(HERE, "verify_roster_evolution.py"), "--port",
                            str(port + 2), "--mmd", mmd, "--cards", os.path.join(out, "cards"), "--out", out],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        text = p.stdout + p.stderr
        open(os.path.join(out, "run.txt"), "w", encoding="utf-8").write(text)
        rc = p.returncode
        print("\n".join(ln for ln in text.splitlines() if "VERDICT" in ln or "roster active" in ln), flush=True)
        check(rc == 0 and "-> MATCH" in text, "verify_roster_evolution.py passes with the test pack (exit %s)" % rc)
    except Exception as e:
        check(False, "verify_roster_evolution.py: %r" % (e,))
    finally:
        if os.path.exists(mmd):
            os.remove(mmd)
    print("RESULT roster_parity: %s" % ("FAIL %s" % r.fails if r.fails else "PASS"), flush=True)
    r.cleanup()
    return 1 if r.fails else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("parity", "hooks", "overrides", "perf", "chooser_parity", "slots_bind",
                                     "slots_free", "savestate_slots", "exhaust", "slots_evolve", "slot_rows_display",
                                     "model_partner", "model_enemy", "texture", "model_file", "save_load",
                                     "stock_reads_card", "missing_pack", "record_mismatch", "record_unreadable",
                                     "versus", "vars", "load", "evolve_in", "evolve_out", "fight", "bad_folder",
                                     "roster_parity", "partner_unbound", "moves_drop", "boot_state", "refusal_state",
                                     "activation_fail", "unreadable_pack", "raised", "raised_missing_pack",
                                     "raised_savestate", "raised_cross", "dwmoves_load"))
    ap.add_argument("--roster", action="store_true")
    ap.add_argument("--baseline", default=None, help="chooser_parity: an earlier run's chooser_parity.json to compare")
    ap.add_argument("--core-off", action="store_true", help="perf: a stale off for dw.core (the pre-Task-4 game)")
    ap.add_argument("--rebuild-timeout", type=int, default=900)
    ap.add_argument("--seconds", type=int, default=20, help="perf: seconds per sample")
    ap.add_argument("--name", default="Agumonagumona'", help="overrides: Agumon's name (a pair at bytes 13-14)")
    ap.add_argument("--port", type=int, default=7520)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    a = ap.parse_args()
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"parity": parity, "hooks": hooks, "overrides": overrides, "perf": perf,
                "chooser_parity": chooser_parity, "slots_bind": slots_bind, "slots_free": slots_free,
                "savestate_slots": savestate_slots, "exhaust": exhaust, "slots_evolve": slots_evolve,
                "slot_rows_display": slot_rows_display, "model_partner": model_partner, "model_enemy": model_enemy,
                "texture": texture, "model_file": model_file, "save_load": save_load,
                "stock_reads_card": stock_reads_card, "missing_pack": missing_pack,
                "record_mismatch": record_mismatch, "record_unreadable": record_unreadable, "versus": versus,
                "vars": vars_mode, "load": load, "evolve_in": evolve_in, "evolve_out": evolve_out, "fight": fight,
                "bad_folder": bad_folder, "roster_parity": roster_parity, "partner_unbound": partner_unbound,
                "moves_drop": moves_drop, "boot_state": boot_state, "refusal_state": refusal_state,
                "activation_fail": activation_fail, "unreadable_pack": unreadable_pack, "raised": raised_mode,
                "raised_missing_pack": raised_missing_pack, "raised_savestate": raised_savestate,
                "raised_cross": raised_cross, "dwmoves_load": dwmoves_load}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
        shutil.rmtree(os.path.join(HERE, "__pycache__"), ignore_errors=True)


PARTNER_NAME = 0x801557A8 + 0x68       # PartnerEntity.name[20] (include/dw/entity.h)
VERIFY_PACK = """format = 1
id = "dw.verify"
version = "1.0.0"
content_system = "1.0"

[override."stock:digimon/agumon"]
radius = 77
name = "%s"
evolution.requirements.weight = 33

[override."stock:digimon/greymon"]
moves = [%s]
"""


def game_text(build, text):
    """The game's bytes for UTF-8 text, from content_check_test's text command (content_text_to_game)."""
    out = subprocess.run([os.path.join(build, "content_check_test.exe"), "text"], input=text.encode(),
                         capture_output=True).stdout.decode().split()
    return bytes.fromhex("".join(out))


def overrides(a):
    """A debug pack: Agumon's radius and a name with a two-byte glyph applied, a 16-move list on Greymon, who keeps his
    finisher, refused whole. --name sets the name (default: 13 letters, then an apostrophe, whose pair straddles the
    14 bytes registerBattleData copies). Then a savestate made with the pack is loaded in a session without it."""
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    packs = os.path.join(a.build, "mods", "packs")
    pack = os.path.join(packs, "dw.verify")
    if os.path.isdir(packs) and set(os.listdir(packs)) - {"dw.verify"}:
        raise SystemExit("overrides needs a packs folder with nothing else in it: %s" % os.listdir(packs))
    def write_pack():                     # the same bytes every time, so the same content hash
        os.makedirs(pack, exist_ok=True)
        with open(os.path.join(pack, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(VERIFY_PACK % (a.name.replace("\\", "\\\\").replace('"', '\\"'), ", ".join(str(i) for i in range(16))))

    def try_load(g, slot):
        try:
            g.savestate("load", slot)
            return True
        except RuntimeError as e:
            print("the load of slot %d was refused: %s" % (slot, e), flush=True)
            return False

    write_pack()
    name = game_text(a.build, a.name)
    dd = ARENA + L["CONTENT_OFF_DIGIMON_DATA"]
    r = None
    try:
        r = Run(a, "overrides", "")
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "dw.content filled the arena")
        rep = r.report()
        print(rep, flush=True)
        check("applied: stock:digimon/agumon" in rep, "Agumon's override applied")
        check("refused: stock:digimon/greymon: 16 moves plus the finisher is more than the game's 16-entry move list"
              in rep, "Greymon's 16 moves with his finisher kept: refused whole, and said so")
        row = g.d.read(dd + AGUMON * DD_STRIDE, DD_STRIDE)
        check(struct.unpack_from("<h", row, 24)[0] == 77, "Agumon's live radius is 77")
        req = g.d.read(ARENA + L["CONTENT_OFF_EVO_REQ"] + AGUMON * 28, 28)
        stock_req = disc.ex(L["CONTENT_SRC_EVO_REQ"] + AGUMON * 28, 28)
        check(struct.unpack_from("<h", req, 16)[0] == 33 and req[:16] + req[18:] == stock_req[:16] + stock_req[18:],
              "Agumon's EVO_REQ row: weight 33 from evolution.requirements, the rest stock (%s)" % req.hex())
        check(row[:20] == (name + bytes(20))[:20], "Agumon's live name is %s (%s)" % (name.hex(), row[:20].hex()))
        stock = disc.ex(L["CONTENT_SRC_DIGIMON_DATA"] + GREYMON * DD_STRIDE, DD_STRIDE)
        check(g.d.read(dd + GREYMON * DD_STRIDE, DD_STRIDE) == stock, "Greymon's live row is the stock row")
        hash_pack = g.d.read(ARENA + L["CONTENT_OFF_REGISTRY_HASH"], 32)
        f.enter()
        setup(g, 4)
        setup(g, AGUMON)
        # PartnerEntity.name is the name the player gave (the naming screen, full-width pairs; loadSavegame copies it,
        # main_menu.c:5037): an evolution leaves it, so the 14-byte copies (registerBattleData, main_menu.c:5243)
        # never see a species name. Recorded, not judged.
        print("MEASURE the partner, now Agumon again, is still named %s; Agumon's live name is %s"
              % (g.d.read(PARTNER_NAME, 20).hex(), name.hex()), flush=True)
        check(g.partner_type == AGUMON, "the partner evolved back into Agumon")
        r.shot("field")
        g.route("6:triangle,40:none")
        g.advance(60)
        r.shot("field_menu")
        g.route("6:triangle,40:none")
        g.advance(60)
        g.savestate("save", 9)
        g.d.write_bytes(struct.pack("<h", 66), dd + AGUMON * DD_STRIDE + 24)    # changed after the save
        check(try_load(g, 9) and struct.unpack("<h", g.d.read(dd + AGUMON * DD_STRIDE + 24, 2))[0] == 77
              and r.counters().get("content.savestate_other_packs", 0) == 0,
              "same pack set: slot 9 round-trips (Agumon's radius 77 again, no refill)")
        slots = sorted(os.path.relpath(p, r.cards) for p in glob.glob(os.path.join(r.cards, "**", "*slot09*"), recursive=True))
        print("MEASURE slot 9's files with the pack: %s" % slots, flush=True)
        r.finish("overrides (with the pack)")
        prior = r.fails
        shutil.rmtree(pack)
        r = Run(a, "overrides_nopack", "", cards=r.cards)   # the same folder: its savestate slots too
        r.fails[:0] = prior
        g, check = r.g, r.check
        check(r.wait_filled(), "a session without the pack filled the arena")
        hash_none = g.d.read(ARENA + L["CONTENT_OFF_REGISTRY_HASH"], 32)
        check(hash_none != hash_pack, "the two sessions' hashes differ")
        # The backstop: a restored block whose hash is not this session's (a hand-copied file, a blob load) is
        # refilled. Same plan, so the framework takes the state; only the stored hash and a radius are changed.
        g.d.write_bytes(bytes(32), ARENA + L["CONTENT_OFF_REGISTRY_HASH"])
        g.d.write_bytes(struct.pack("<h", 55), dd + AGUMON * DD_STRIDE + 24)
        g.savestate("save", 8)
        g.savestate("load", 8)
        g.advance(30)
        check(r.counters().get("content.savestate_other_packs", 0) == 1
              and g.d.read(ARENA + L["CONTENT_OFF_REGISTRY_HASH"], 32) == hash_none
              and struct.unpack("<h", g.d.read(dd + AGUMON * DD_STRIDE + 24, 2))[0] != 55,
              "a restored block with another hash is refilled with this session's rows and counted")
        loaded = try_load(g, 9)
        g.advance(30)
        after = g.d.read(ARENA + L["CONTENT_OFF_REGISTRY_HASH"], 32)
        radius = struct.unpack("<h", g.d.read(dd + AGUMON * DD_STRIDE + 24, 2))[0]
        check(not loaded and after == hash_none and radius != 77,
              "another pack set: slot 9 is not offered, the load is refused (rows still this session's: hash %s, "
              "radius %d)" % (after.hex()[:16], radius))
        r.finish("overrides (without the pack)")
        prior = r.fails
        write_pack()
        r = Run(a, "overrides_packagain", "", cards=r.cards)
        r.fails[:0] = prior
        g, check = r.g, r.check
        check(r.wait_filled(), "a session with the pack again filled the arena")
        check(g.d.read(ARENA + L["CONTENT_OFF_REGISTRY_HASH"], 32) == hash_pack, "the same pack set gives the same hash")
        check(try_load(g, 9) and struct.unpack("<h", g.d.read(dd + AGUMON * DD_STRIDE + 24, 2))[0] == 77
              and r.counters().get("content.savestate_other_packs", 0) == 0,
              "with the pack again, slot 9 loads (Agumon's radius 77, no refill)")
        return r.finish("overrides (with the pack again)")

    except Exception as e:
        if r:
            r.check(False, "exception: %r" % (e,))
            return r.finish("overrides")
        raise
    finally:
        shutil.rmtree(pack, ignore_errors=True)
        if os.path.isdir(packs) and not os.listdir(packs):
            os.rmdir(packs)


def perf(a):
    """CPU ms per frame with the frame pacing off (turbo): wall time over guest frames from the always-on frame stamp
    ring, with the interpreter's instructions per frame beside it. Field: standing still; battle: a wild fight with
    every fighter's HP held up. Core on: native overlay code off (the state before the rebuild), then on once the
    hooked functions stopped running interpreted."""
    r = Run(a, "perf_core_off" if a.core_off else "perf", PKG("dw.core", "core", on=False) if a.core_off else "")
    g, f, check = r.g, r.f, r.check
    results = []

    def measure(label, seconds=a.seconds, hold=None):
        g.d.cmd("turbo", enabled=1)
        seq = g.d.cmd("frame_wall_ring", n=1)["total"]
        end = time.time() + seconds
        while time.time() < end:
            if hold:
                hold()
            time.sleep(0.25)
        st = g.d.cmd("frame_wall_ring", **{"from": seq, "n": 100000})["f"]
        g.d.cmd("turbo", enabled=0)
        rows = [st[i:i + 6] for i in range(0, len(st) - 5, 6)]
        frames, wall = rows[-1][0] - rows[0][0], rows[-1][1] - rows[0][1]
        ins = (rows[-1][2] - rows[0][2]) & 0xFFFFFFFF
        res = dict(label=label, frames=frames, ms_per_frame=round(wall / 1000.0 / max(frames, 1), 3),
                   interp_insns_per_frame=round(ins / max(frames, 1)))
        results.append(res)
        print("MEASURE %s" % json.dumps(res), flush=True)
        return res

    def hold_battle():
        g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)
        for s in r.f.enemies():
            g.d.write_bytes(struct.pack("<h", 9000), NPC_BASE + NPC_SIZE * s + 0x4C)

    try:
        if not a.core_off:
            check(r.wait_filled(), "dw.content filled the arena")
        f.enter()
        g.advance(120)
        lui = struct.unpack("<I", g.d.read(0x800A9150, 4))[0]       # tickConditions' DIGIMON_DATA lui
        check(lui == (0x3C028013 if a.core_off else 0x3C029F01), "dw.core is %s: 0x800A9150 reads %08X"
              % ("off" if a.core_off else "on", lui))
        if a.core_off:
            check("dw.content:" not in open(r.log, encoding="utf-8", errors="replace").read(), "no dw.content activation")
        phases = [("native", True)] if a.core_off else [("all shards off (a cold cache's proxy)", False), ("native", True)]
        for label, native in phases:
            g.d.cmd("overlay_native_on" if native else "overlay_native_off")
            if native and not a.core_off:   # wait for the rebuilt code: the field's interpreter count stops falling
                t0, best, stale = time.time(), None, 0
                while time.time() - t0 < a.rebuild_timeout and stale < 3:
                    g.d.cmd("autocompile_run")
                    v = measure("probe", 5)["interp_insns_per_frame"]
                    results.pop()
                    best, stale = (v, 0) if best is None or v < best * 0.9 else (best, stale + 1)
                    if v < 1000:
                        break
                    time.sleep(10)
                print("rebuild wait: %ds, interpreter at %s insns/frame" % (time.time() - t0, best), flush=True)
            measure("field, " + label)
            check(r.battle(), "a battle runs for the battle sample")
            measure("battle, " + label, hold=hold_battle)
            end = time.time() + 180                       # end it: the enemies at 1 HP, then through the result
            while time.time() < end and not (f.gstate() == 0 and g.tamer_state == 0):
                for s in r.f.enemies():
                    g.d.write_bytes(struct.pack("<h", 1), NPC_BASE + NPC_SIZE * s + 0x4C)
                g.route("4:cross,20:none")
            g.warp(112)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    with open(os.path.join(r.out, "perf.json"), "w") as fh:
        json.dump(results, fh, indent=1)
    return r.finish("perf" + (" --core-off" if a.core_off else ""))


if __name__ == "__main__":
    sys.exit(main())
