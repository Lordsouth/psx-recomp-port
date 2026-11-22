#!/usr/bin/env python3
"""The content system in the running game (docs/INTERNALS.md 3.6): dw.content's fill, the readers, the hooks.

  parity     empty packs folder (roster off, or --roster): the arena's rows 0-179 of every relocated table equal the
             stock bytes (roster off: the disc's; roster on: the patched executable's own tables in guest RAM, rows
             the roster authors aside), the in-game stock keys equal content_check's, and with the old DIGIMON_DATA
             scribbled over after the fill the world, the partner and a battle still start, no resident code
             materialises the old table's address, and no entity has a type of 180 or more.
  hooks      roster and market on: each of the five entry hooks on a function with a core patch inside (loadMMD,
             loadMMDAsync, getEntityModelComponent, loadSavegame, tickConditions) fires with native overlay code
             off (interpreted) and again once the rebuilt code runs (its interpreter count stays flat).
  overrides  a debug pack (written to build/mods/packs/dw.verify and removed after): a radius and a name with a
             two-byte glyph applied to Agumon, a 16-move override on Greymon (who keeps his finisher) refused whole;
             screenshots of the name where menus copy 14 bytes of it. Then a savestate made with the pack is loaded
             in a session without it.
  perf       CPU ms per frame under turbo on the field and in battle: --core-off (a stale off: the pre-Task-4 game),
             core on with native overlay code off (before the rebuild), core on with it (after).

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
           "loadSavegame": "roster.hook.loadSavegame", "tickConditions": "market.hook.tickConditions"}
AGUMON, GREYMON = 3, 5


def layout():
    out = {}
    for m in re.finditer(r"#define (CONTENT_\w+) (0x[0-9A-Fa-f]+|\d+)u", open(LAYOUT, encoding="utf-8").read()):
        out[m.group(1)] = int(m.group(2), 0)
    return out


L = layout()
ARENA = L["CONTENT_ARENA_BASE"]
EXE_TABLES = ["EVO_REQ", "RAISE", "EVO_GAINS", "ITEM_TAKE", "EVOCHART", "EVO_PATHS_STOCK", "DIGIMON_DATA",
              "SKELETONS", "MMD_NAMES", "ORIGINAL_TYPES", "VBALL_SOUND"]
OVL_TABLES = {"TRAIN_ANIM": "TRN_REL.BIN", "TRN2_ANIM": "TRN2_REL.BIN", "STD_GLYPH": "STD_REL.BIN",
              "STD_ICONS": "STD_REL.BIN"}
OVL_BASE = {"TRN_REL.BIN": 0x80088800, "TRN2_REL.BIN": 0x80088800, "STD_REL.BIN": 0x80052AE0}
STOCK_ROWS = {"EVO_REQ": 63, "RAISE": 66, "EVO_GAINS": 66, "ITEM_TAKE": 67, "EVOCHART": 62, "EVO_PATHS_STOCK": 62,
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
    for k in set(re.findall(r"stock:[a-z]+/[a-z0-9_]+", out)):
        keys.add(k)
        if k.startswith("stock:digimon/"):
            keys.update(k.replace("digimon/", t + "/") for t in ("texture", "voice"))
    return keys


class Run:
    def __init__(self, a, name, state, env=None, extra=(), cards=None):
        self.a, self.fails = a, []
        self.out = os.path.join(a.build, "verify_content", name)
        shutil.rmtree(self.out, ignore_errors=True)
        os.makedirs(self.out)
        if not cards:                      # cards (and the savestates kept beside them) of an earlier run, or fresh
            cards = os.path.join(self.out, "cards")
            if not seed_cards(a.seed, cards):
                raise SystemExit("No memory card to seed from at %s" % a.seed)
        self.cards = cards
        with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
            fh.write("format_version = 2\n" + state)
        self.log = os.path.join(self.out, "game.log")
        self.g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port, memcard_dir=cards,
                             extra_args=["--headless-opengl"] + list(extra), log_path=self.log,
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
    g, f, check = r.g, r.f, r.check
    try:
        if not check(r.wait_filled(), "dw.content filled the arena (content report says filled)"):
            return r.finish("parity")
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
        check(not r.old_table_refs(*EXE_TEXT), "no executable code materialises the old DIGIMON_DATA (%d sites)"
              % len(r.old_table_refs(*EXE_TEXT)))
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
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return r.finish("parity" + (" --roster" if a.roster else ""))


def hooks(a):
    """Each hook counts its calls by the backend running the hooked function (dw_hook_count.h, psx_exec_phase):
    .interp, .shard (the rebuilt code), .static (the compiled body, stale once a patch is inside: never allowed)."""
    r = Run(a, "hooks", ROSTER_STATE.split("\n", 1)[1] + PKG("dw.newmaps.market", "market"))
    g, f, check = r.g, r.f, r.check
    rows_ = []

    def delta(c0, c1, h):
        return {k: c1.get(COUNTER[h] + "." + k, 0) - c0.get(COUNTER[h] + "." + k, 0)
                for k in ("interp", "shard", "static", "other")}

    def phase(label, native, hooks_=HOOKS):
        g.d.cmd("overlay_native_on" if native else "overlay_native_off")
        c0 = r.counters()
        g.warp(112 if g.current_screen != 112 else 106)       # a map load: loadMMD, getEntityModelComponent
        force(g, 3 if g.partner_type != 3 else 4)               # an evolution: EVL calls loadMMDAsync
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("parity", "hooks", "overrides", "perf"))
    ap.add_argument("--roster", action="store_true")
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
        return {"parity": parity, "hooks": hooks, "overrides": overrides, "perf": perf}[a.mode](a)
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
        check(row[:20] == (name + bytes(20))[:20], "Agumon's live name is %s (%s)" % (name.hex(), row[:20].hex()))
        stock = disc.ex(L["CONTENT_SRC_DIGIMON_DATA"] + GREYMON * DD_STRIDE, DD_STRIDE)
        check(g.d.read(dd + GREYMON * DD_STRIDE, DD_STRIDE) == stock, "Greymon's live row is the stock row")
        hash_pack = g.d.read(ARENA + L["CONTENT_OFF_REGISTRY_HASH"], 32)
        f.enter()
        force(g, 4)
        force(g, AGUMON)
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
