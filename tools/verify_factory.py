#!/usr/bin/env python3
"""Does the Abandoned Factory, the folder dw.factory (tools/gen_factory.py, docs/CONTENT.md "Maps") the `factory`
feature loads as a pack, play as four connected screens?

Each screen plays on whichever pool row dw.content binds it to (content/content_maps.h): the GIAS09 load binds AFAC1
(its door), a served screen binds the screens its exits name, and a direct warp binds its target first (`content map
bind`). Every mode reads a screen's row from `content map rows` when it needs it, never a fixed one.

    walk   fresh sandbox card: warp to the Gear Savanna host and walk east through the new gate. On each of
           AFAC1..AFAC4: its pool row is CURRENT_SCREEN (bound by the screen before's exit), the game runs on the
           folder's screen.map and screen.tfs (memory and VRAM), the tamer arrived at spawn 0; walk
           to the screen's three floor spots, then take the forward strip (on the production floors through the
           gap). From AFAC4 walk back through every screen to the host, landing at each previous screen's spawn 2
           and at the host's return spawn.
           --wide does it at 21:9 and checks each screen's edges against its backdrop (Field.slivers). It sets both
           guardians' triggers first, so the way through the gaps is open.
    saves  fresh sandbox card, Save Anywhere on: walk in and save on AFAC1, save on AFAC2..AFAC4, then walk out to the
           host and save there. Every card names the host, the stock exit and the gate's return spawn, and no card
           names a pool row. The card saved inside is kept as factory-inside. Last, a save on AFAC2 off its spawn and
           a relaunch: CONTINUE with the factory on puts the tamer back on AFAC2 where he stood, with dw.factory
           boss_disk (set before that save) still set.
    off    the factory OFF, on the stock game: Continue from factory-inside loads the host (no pool row holds a
           factory screen) and the player walks.
    old_card  a card saved inside the factory by the old DLL package (made from the seed by its rule, dw_newmaps.c
           move_save_to_host: GIAS09 exit 0 at the gate's spawn) with AFAC2's guardian beaten (trigger 627): CONTINUE
           lands there with 627 set, the GIAS09 load binds AFAC1 and its door takes the tamer in, and on AFAC2 the
           guardian is absent while its four regulars stand.
    fights fresh sandbox card, HP poked as verify_newmap.py fight does. models_loaded: on AFAC1..AFAC3 every record
           is on the map with its model loaded. no_worker_fights: every fight's enemies are exactly its group, never a
           worker. AFAC2's first regular pair: standing by it starts nothing, confirm starts a 2-enemy fight you can
           run from; won (bits paid, both leave), back after walking out and in; fled (AFAC1's spawn 2, pstat 0xFA
           0: AFAC1's script has no fight, so the port's stale-0xFA clear does it); lost (row 205 or 218). Last, a
           flee from AFAC3's pair after walking back from AFAC4 lands on AFAC4 with 0xFA 0 and
           content.map.stale_fa_cleared bumped (AFAC4's script has no fight either). Each guardian: holding toward the forward strip for 10 s never reaches it; fled (the screen
           before's spawn 2, pstat 0xFA 0: flee_clears_predefined); lost; won (its trigger set, it runs off), then
           through the gap to the next screen and back: it stays away and the gap is open. AFAC3's second pair: won.
    boss   fresh sandbox card, HP poked. Machinedramon on AFAC4: standing by it starts nothing, confirm opens its
           dialogue and a fight with it alone; fled (AFAC3's spawn 2: Run is offered); lost (row 205 or 218).
           reward_bag_full: the reward is 8 kinds (seven stock items and the Static Disk); with 7 free slots a win
           leaves the bag exactly as it was and trigger 629 clear. First win with 8 free: one of each reward item and
           the disk added, 629 set, the bits paid. Two more visits and wins: the bag unchanged (one disk), the bits
           paid, 629 still set. The paid and full boxes' lines are read from the script the game ran on AFAC4: they
           name Metalbanana and the disk, and the 8 free slots the haul needs.
    --with-glade also ticks the Hidden Glade and checks dw.content loaded its map folder (dw.glade:map/glade).
    measure  a real fight (docs/GAME.md 7.18) with --tier guardian (AFAC2's) or boss: the partner evolved and set to
           --stats, nothing poked but --heal. Prints MEASURE lines and judges nothing.

    py -3.12 tools/gen_factory.py
    cmake --build build-debug --target psx-runtime      (stages the bundled package)
    py -3.12 -I tools/verify_factory.py walk --seed <card dir> [--port N] [--wide]
    py -3.12 -I tools/verify_factory.py saves --seed <card dir> [--port N]
    py -3.12 -I tools/verify_factory.py off [--port N]
    py -3.12 -I tools/verify_factory.py old_card --seed <card dir> [--port N]
    py -3.12 -I tools/verify_factory.py fights --seed <card dir> [--port N] [--wide]
    py -3.12 -I tools/verify_factory.py boss --seed <card dir> [--port N] [--wide]
    py -3.12 -I tools/verify_factory.py measure --tier guardian|boss --seed <card dir> [--stats ...] [--heal N]

The seed is any card dir whose slot 1 holds a Digimon World file. It writes build/mods/state.toml. Verdicts are
guest-memory reads (and at 21:9 the screenshot's edges against our own backdrop).
"""
import argparse
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dwgame import Game  # noqa: E402
from dwgame import kept_state  # noqa: E402
from field_drive import Field, TAMER, RIGHT, LEFT, IS_SCRIPT_PAUSED, PREVIOUS_SCREEN, PARTNER_LIVES, BATTLE  # noqa: E402
from gen_factory import FOLDER, FULL_LINES, HOST, PACK_ID, REWARD_NAMES, paid_lines  # noqa: E402
from newmap_engine import dialog_text, tile_of  # noqa: E402
from verify_evoguide import named  # noqa: E402
from verify_maps import old_dll_card  # noqa: E402
from verify_content import bound_value  # noqa: E402

PACKAGE, FEATURE = "dw.newmaps.factory", "factory"
STATE = ('format_version = 2\n\n[[package]]\nid = "%s"\nversion = "1.0.0"\n\n'
         '[[feature]]\npackage_id = "%s"\nid = "%s"\nenabled = true\n' % (PACKAGE, PACKAGE, FEATURE))
SAVES = ('\n[[package]]\nid = "dw.vanilla.qol"\nversion = "1.0.0"\n\n'
         '[[feature]]\npackage_id = "dw.vanilla.qol"\nid = "save-anywhere"\nenabled = true\n')
WIDE = ('\n[[package]]\nid = "psx.enhancement.widescreen"\nversion = "1.0.0"\n\n'
        '[[feature]]\npackage_id = "psx.enhancement.widescreen"\nid = "widescreen"\nenabled = true\n'
        '[feature.values]\naspect = "21:9"\n')
GLADE = ('\n[[package]]\nid = "dw.newmaps"\nversion = "1.0.0"\n\n'
         '[[feature]]\npackage_id = "dw.newmaps"\nid = "glade"\nenabled = true\n')
MAP_SCRIPT_BUFFER = 0x801B9ED8       # the screen's DG script, 0x4000 B (docs/GAME.md 4.1)
# Part 9 Phase C Task 4: the reward's Tech Disk, a dw.moves item (literals, so a generator change shows here), and the
# paid box's line naming it; its bag value is the session's binding, read from the game log
DISK, DISK_LINE = "dw.moves:item/static_tempest_disk", "And a Static Disk!"
POOL = list(range(239, 247)) + [250, 251, 252]    # the rows a pack screen binds (content/content_maps.h)


class Stop(Exception):
    pass


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("walk", "saves", "off", "old_card", "fights", "boss", "measure"))
    ap.add_argument("--wide", action="store_true", help="at 21:9, with each screen's edges checked")
    ap.add_argument("--with-glade", action="store_true", help="the Hidden Glade ticked too")
    ap.add_argument("--tier", choices=("guardian", "boss"), default="boss", help="measure: which fight")
    ap.add_argument("--stats", default="5500,5000,600,600,450,450", help="measure: partner HP, MP, off, def, speed, brains")
    ap.add_argument("--heal", type=int, default=3, help="measure: stand-in for N recovery items, +5000 HP each below 2500")
    ap.add_argument("--build", default=os.path.join(root, "build-debug"))
    ap.add_argument("--port", type=int, default=4450)
    ap.add_argument("--seed", default=os.path.join(root, "saves"))
    a = ap.parse_args()
    with kept_state(a.build):
        return _run(a)


def _run(a):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(a.build, "newmap_factory")
    cards = os.path.join(out, "cards")
    card_dir = cards
    os.makedirs(out, exist_ok=True)
    spec = json.load(open(os.path.join(a.build, "newmap", "factory", "spec.json")))
    host, screens = spec["host"], spec["screens"]
    src = os.path.join(root, "mods", "preloaded", "packages", PACKAGE, "1.0.0")
    pkg = os.path.join(a.build, "mods", "bundled", PACKAGE, "1.0.0")
    maps = lambda i: os.path.join(src, FOLDER, "maps", screens[i]["name"].lower())     # screen i's folder
    fails = []
    tags = "".join(" --" + t.replace("_", "-") for t in ("wide", "with_glade") if getattr(a, t))

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
            if a.mode in ("fights", "boss", "measure"):   # each step plays on what the last left: stop at a failure
                raise Stop(msg)

    staged = os.path.exists(os.path.join(pkg, "manifest.toml"))
    check(staged, "the factory package is staged in %s" % pkg)
    if staged:                                         # the exe serves the staged copy: test what was generated
        names = ["manifest.toml"] + [os.path.relpath(os.path.join(d, n), src) for d, _, ns in
                                     os.walk(os.path.join(src, FOLDER)) for n in ns]
        for name in names:
            if not os.path.exists(os.path.join(pkg, name)) or \
                    open(os.path.join(src, name), "rb").read() != open(os.path.join(pkg, name), "rb").read():
                print("%s in %s is stale: rebuild to stage what gen_factory.py wrote" % (name, pkg), file=sys.stderr)
                return 2
    shutil.rmtree(cards, ignore_errors=True)
    guard = next(r for r in screens[1]["cast"] if r["role"] == "guardian")
    if a.mode == "off":                                # a copy of the card the last inside save left
        shutil.copytree(os.path.join(out, "cards_factory-inside"), cards)
    elif a.mode == "old_card":                         # the old package's save inside, AFAC2's guardian beaten
        tiles = old_dll_card(a.seed, cards, host["row"], HOST["spawn"], triggers=(guard["trigger"],))
        print("MEASURE the old card: map %d exit 0 at %s, tiles %s, trigger %d set"
              % (host["row"], HOST["spawn"][:3], tiles, guard["trigger"]), flush=True)
    else:
        os.makedirs(card_dir)
        for name in ("card1.mcd", "card2.mcd"):
            if os.path.exists(os.path.join(a.seed, name)):
                shutil.copy(os.path.join(a.seed, name), card_dir)
        if not os.path.exists(os.path.join(card_dir, "card1.mcd")):
            print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
            return 2
    packs = os.path.join(a.build, "mods", "packs")
    if a.with_glade and os.path.isdir(packs) and os.listdir(packs):
        print("this needs an empty packs folder (dw.test's screen holds the glade's MAYO03 slot): %s holds %s"
              % (packs, os.listdir(packs)), file=sys.stderr)
        return 2
    with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
        fh.write(("format_version = 2\n" if a.mode == "off"
                  else STATE + (SAVES if a.mode == "saves" else "") + (WIDE if a.wide else "")
                  + (GLADE if a.with_glade else "")))

    g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port,
                    memcard_dir=cards, extra_args=["--headless-opengl"], log_path=os.path.join(out, a.mode + ".log"))
    shot = lambda n: (g.artifact_shot(os.path.join(out, "%s_%s.png" % (a.mode, n))),
                      os.path.join(out, "%s_%s.png" % (a.mode, n)))[1]
    f = Field(g, check, shot)
    screen, pos, near, go, wait_for = f.screen, f.pos, f.near, f.go, f.wait_for
    vec = {}

    def rows():
        """`content map rows`: {row: key, or "free" / "reserved"}."""
        reply = named(g, "mod_cmd", name="content", args="map rows")["reply"]
        return {int(w[1]): w[2] for w in (l.split() for l in reply.splitlines()) if len(w) >= 3 and w[0] == "row"}

    def bound(i):
        """The row screen i (None: the host) is on now, None when it has none. Never cached: a row the game no longer
        holds is freed at the next map load."""
        if i is None:
            return host["row"]
        return next((v for v, k in rows().items() if k == screens[i]["key"]), None)

    def row(i):
        """Screen i's pool row for a direct warp, bound now (`content map bind`) if it has none."""
        if bound(i) is None:
            named(g, "mod_cmd", name="content", args="map bind " + screens[i]["key"])
            wait_for(lambda: bound(i) is not None, 30)
        v = bound(i)
        check(v in POOL and g.map_record(v)["file"] == "PK%d" % v, "%s is bound to pool row %s" % (screens[i]["key"], v))
        return v

    def report():
        rep, at = "", 0
        while True:                                     # the content report, page by page
            part = named(g, "mod_cmd", name="content", args="report %d" % at)["reply"]
            if not part:
                return rep
            rep, at = rep + part, at + len(part)

    def arrived(row, at, what):
        ok = wait_for(lambda: screen() == row and g.tamer_state == 0, 120)   # 21:9 runs at about a third of speed here
        g.advance(20)
        p = pos(TAMER)
        check(ok and p is not None and (p[0], p[2]) == (at[0], at[2]), "%s: on map %s at %s (now %s)" % (what, row, at, p))

    def files(i):
        """The game runs on screen i's folder files (screen.map, screen.tfs; the staged copy is checked equal)."""
        f.loaded_files(screens[i], maps(i), "screen")

    def align(x):
        """The gap passes the tamer's centre in its middle column only (docs/GAME.md 3.9): line up on it by taps."""
        per = {d: abs(vec[d][0]) / 21 for d in (RIGHT, LEFT)}            # units per frame (calibrate walks 21)
        col = lambda: tile_of(pos(TAMER)[0], 0)[0]
        for _ in range(12):
            if col() == tile_of(x, 0)[0]:
                break
            dx = x - pos(TAMER)[0]
            d = RIGHT if (dx > 0) == (vec[RIGHT][0] > 0) else LEFT
            f.walk(d, max(2, int(abs(dx) / max(per[d], 1))) / 60)
            time.sleep(0.1)
        check(col() == tile_of(x, 0)[0], "lined up on the gap's middle column, x %d (at %s)" % (x, pos(TAMER)))

    def leave(target, to, what):
        """Walk onto the strip at `target`, to screen `to` (None: the host). The screen it leaves bound `to` already: a
        served screen binds the screens its exits name."""
        row_to = bound(to)
        check(row_to is not None, "%s: %s is bound to row %s before the walk"
              % (what, "the host" if to is None else screens[to]["key"], row_to))
        ok = go(tuple(target), lambda: screen() == row_to or g.tamer_state == 5, vec=vec)
        check(ok and wait_for(lambda: screen() == row_to and g.tamer_state == 0, 120),
              "%s: walked onto map %s" % (what, row_to))

    def walk_in():
        """From the host's spawn, straight east through the gate onto AFAC1, which the host's load bound (its door)."""
        v = bound(0)
        check(v in POOL, "the %s load bound %s to pool row %s" % (host["file"], screens[0]["key"], v))
        f.pad(RIGHT)                                   # straight east: the walker's calibration would take the gate
        ok = wait_for(lambda: screen() == v or g.tamer_state == 5, 10)
        f.pad(0)
        check(ok, "walked east through the new gate on %s" % host["file"])

    def save(what):
        """Save Anywhere here; the card must name the host, the stock exit and the return spawn, and no factory row."""
        def judge(s0, main_state, at):
            names_pool = any(s0[i] in POOL for i in (0x49A, 0x49B)) or any(s0[i] in POOL for i in range(0x24, 0x24 + 0x190, 4))
            check(main_state == 1 and s0[0x49A] == host["row"] and s0[0x49C] == host["save_exit"] and not names_pool,
                  "%s: card names map %d exit %d (before: map %d exit %d), no pool row"
                  % (what, s0[0x49A], s0[0x49C], s0[0x49B], s0[0x49D]))
            check(tuple(at) == tuple(host["spawn"][:3]), "%s: card position %s is the gate's return spawn" % (what, tuple(at)))
        f.save_here(card_dir, out, judge)

    def settled_on(row):
        ok = wait_for(lambda: screen() == row and g.tamer_state == 0, 120)
        wait_for(lambda: f.i32(IS_SCRIPT_PAUSED) == 1, 20)
        g.advance(120)                                 # the field menu takes input once the arrival has settled
        check(ok, "on map %s, in control" % row)

    def saves():
        g.warp(host["row"], host["exit"])
        arrived(host["row"], host["spawn"], "the gate's spawn on %s" % host["file"])
        walk_in()
        for i, sc in enumerate(screens):
            if i:
                g.warp(row(i), 0)                      # the walk test covers the way through
            settled_on(bound(i))
            save("saved inside %s" % sc["name"])
            check(screen() == bound(i), "%s: play stays on map %s after the save" % (sc["name"], bound(i)))
        f.keep_card("factory-inside", cards, out)
        g.warp(row(0), 0)                              # out through AFAC1's strip: the live previous screen is a factory row
        settled_on(bound(0))
        vec.update(f.calibrate())
        leave(screens[0]["strip_back"], None, "%s, the strip back" % screens[0]["name"])
        settled_on(host["row"])
        live = g.d.read(PREVIOUS_SCREEN, 1)[0]
        check(live in POOL and live == bound(0), "next door, the live game names the factory: previous screen %d" % live)
        save("saved out at the host")
        resume_inside()

    def resume_inside():
        """A card saved inside (AFAC2: no entrance there) off its spawn, then CONTINUE with the factory on: the content
        record beside the card puts the tamer back on AFAC2 where he stood (CHANGELOG; docs/GAME.md 9.5), and keeps
        dw.factory boss_disk, set before the save (the haul's catch-up flag, Phase C)."""
        nonlocal g, f, screen, pos, near, go, wait_for
        g.warp(row(1), 0)
        settled_on(bound(1))
        t = screens[1]["walk"][0]
        go(tuple(t), lambda: near(*t), limit=60, vec=vec)
        at = pos(TAMER)
        def disk_flag():
            return named(g, "mod_cmd", name="content", args="flag %s boss_disk" % PACK_ID)["reply"].strip()
        check(disk_flag() == "0", "%s boss_disk is clear on the fresh card" % PACK_ID)
        named(g, "mod_cmd", name="content", args="var set %s boss_disk 1" % PACK_ID)
        check(wait_for(lambda: disk_flag() == "1", 30), "%s boss_disk set before the save" % PACK_ID)
        save("saved inside AFAC2 at %s" % (at,))       # the card itself still names the gate
        g.shutdown()
        g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port,
                        memcard_dir=cards, extra_args=["--headless-opengl"],
                        log_path=os.path.join(out, a.mode + "_continue.log"))
        f = Field(g, check, shot)
        screen, pos, near, go, wait_for = f.screen, f.pos, f.near, f.go, f.wait_for
        f.enter()
        g.settle(timeout_frames=1800)
        v, p = bound(1), pos(TAMER)
        shot("continued")
        check(v in POOL and screen() == v and p is not None and abs(p[0] - at[0]) <= 60 and abs(p[2] - at[2]) <= 60,
              "CONTINUE with the factory on: back on %s (row %s, map %d) at the saved %s (now %s)"
              % (screens[1]["key"], v, screen(), at, p))
        check(disk_flag() == "1", "CONTINUE: %s boss_disk is still set (the record keeps it)" % PACK_ID)

    def off():
        saved = json.load(open(os.path.join(out, "saved_pos_factory-inside.json")))
        p = pos(TAMER)
        shot("off")
        listed = rows()
        held = [k for k in listed.values() if k.startswith(PACK_ID + ":")]
        check(sorted(listed) == POOL and not held, "the factory is off: `content map rows` lists the pool %s and no row "
              "holds a factory screen (%s)" % (sorted(listed), held))
        check(screen() == host["row"], "Continue lands on the stock map %d" % host["row"])
        check(p is not None and abs(p[0] - saved[0]) < 60 and abs(p[2] - saved[2]) < 60,
              "at the saved position %s (now %s)" % (saved, p))
        f.walk(RIGHT, 3)                               # the walk that enters the factory with it on: a stock wall now
        q = pos(TAMER)
        check(screen() == host["row"] and f.gstate() == 0 and q is not None and q[0] != p[0],
              "the player walks, on the stock map (now %s)" % (q,))
        f0 = g.d.frame()
        time.sleep(5)                                  # a liveness check: a slow host runs well under 60 fps
        f1 = g.d.frame()
        check(f1 > f0 + 60, "game running (%d frames in 5 s, game state %d, tamer state %d)"
              % (f1 - f0, f.gstate(), g.tamer_state))

    def members(i, role, group=0):
        return [r for r in screens[i]["cast"] if r["role"] == role and r["group"] == group]

    def models_loaded(i):
        """Every record of screen i is placed, on the map, with its model in an NPC model slot; fighters stand home."""
        for r in screens[i]["cast"]:
            n = f.npc(r["slot"])
            home = r["role"] == "worker" or (n and n["pos"] and (n["pos"][0], n["pos"][2]) == tuple(r["at"]))
            check(bool(n) and n["on_map"] == 1 and n["type"] == r["species"] and n["script"] == r["script"] and home
                  and f.model(r["species"]) in (0, 1, 2, 3),
                  "models_loaded: %s slot %d, the %d (%s), placed %s, model k %s"
                  % (screens[i]["name"], r["slot"], r["species"], r["role"], n, f.model(r["species"])))

    def come_in(i):
        """Onto screen i from the screen before's forward strip, so a flee goes back to that screen's spawn 2."""
        g.warp(row(i - 1), 2)
        settled_on(bound(i - 1))
        leave(screens[i - 1]["strip_fwd"], i, "%s, the forward strip" % screens[i - 1]["name"])
        arrived(bound(i), screens[i]["spawn"][0], "%s, walking in" % screens[i]["name"])
        settled_on(bound(i))

    def through_gap(i):
        sc = screens[i]
        go(tuple(sc["via"][0]), lambda: near(*sc["via"][0]), limit=60, vec=vec)
        align(sc["via"][0][0])
        check(go(tuple(sc["via"][1]), lambda: near(*sc["via"][1]), limit=30, vec=vec),
              "%s: through the gap to %s (at %s)" % (sc["name"], sc["via"][1], pos(TAMER)))

    def talk(i, r):
        """Up to fighter r from below and press confirm: Field.talk, then no_worker_fights on the battle it starts."""
        x, z = r["at"]
        f.talk(vec, (x, 0, z), (x, z - 700))         # straight to the spot below it, then up
        group = members(i, r["role"], r["group"]) if r["role"] == "regular" else [r]
        got = f.enemies()
        kinds = [(f.npc(s) or {}).get("type") for s in got]
        check(sorted(got) == sorted(m["slot"] for m in group) and not {122, 123} & set(kinds),
              "no_worker_fights: %s's fight is slots %s, species %s (its group: slots %s)"
              % (screens[i]["name"], got, kinds, [m["slot"] for m in group]))
        return group

    def back_at(i, what):
        """A flee from screen i lands on the screen before's spawn 2, with the predefined fight cleared."""
        sc = screens[i - 1]
        f.flee(bound(i - 1), (sc["spawn"][2][0], sc["spawn"][2][2]))
        check(f.pstat(0xFA) == 0, "flee_clears_predefined: %s, pstat 0xFA reads %d on %s" % (what, f.pstat(0xFA), sc["name"]))
        settled_on(bound(i - 1))

    def worker_confirm(i):
        """Up to a worker and press confirm: its line shows, or nothing happens (autotalk 2); the game neither hangs
        nor starts a fight, and the tamer walks on."""
        w = members(i, "worker")[0]
        n = f.npc(w["slot"])
        x, z = n["pos"][0], n["pos"][2]
        go((x, z - 300), lambda: near(x, z - 300, r=250), limit=60, vec=vec)
        g.route("6:cross,20:none")
        time.sleep(1)
        for _ in range(10):                            # a line, if one shows, waits for a press
            if f.gstate() != 0 or f.i32(IS_SCRIPT_PAUSED) == 1:
                break
            g.route("4:cross,20:none")
        check(f.gstate() == 0 and f.i32(IS_SCRIPT_PAUSED) == 1 and screen() == bound(i),
              "worker_confirm: confirm at the %d (slot %d): no fight, play is back in control" % (w["species"], w["slot"]))
        # south, away (the worker stands 300 north and may walk at us), then the two sides: a crate stack or the
        # wandering worker can block one way; never north, toward him
        tried = []
        for d in sorted(vec, key=lambda d: vec[d][1])[:-1]:
            p = pos(TAMER)
            f.walk(d, 1)
            q = pos(TAMER)
            tried.append("pad %s: %s to %s" % (d, p, q))
            if p is not None and q is not None and (p[0], p[2]) != (q[0], q[2]):
                break
        else:
            p = q = None
        check(p is not None, "worker_confirm: the tamer walks on (%s)" % "; ".join(tried))

    def lose(i):
        f.g.d.write_bytes(bytes([3]), PARTNER_LIVES)       # a loss costs a life; the last one would end in death
        f.lose(bound(i))

    def guardian(i):
        sc, r = screens[i], members(i, "guardian")[0]
        come_in(i)
        go(tuple(sc["via"][0]), lambda: near(*sc["via"][0]), limit=60, vec=vec)
        align(sc["via"][0][0])
        north = max(vec, key=lambda d: vec[d][1])
        f.pad(north)
        time.sleep(10)
        f.pad(0)
        p = pos(TAMER)
        check(screen() == bound(i) and p[2] < r["at"][1], "%s: held toward the forward strip for 10 s, stopped by the "
              "guardian at %s (at %s)" % (sc["name"], r["at"], p))
        talk(i, r)
        back_at(i, "the %s guardian" % sc["name"])
        leave(screens[i - 1]["strip_fwd"], i, "%s, back to %s" % (screens[i - 1]["name"], sc["name"]))
        settled_on(bound(i))
        talk(i, r)
        lose(i)
        come_in(i)
        check(not f.trigger(r["trigger"]), "%s: trigger %d still clear before the win" % (sc["name"], r["trigger"]))
        talk(i, r)
        f.win_group([r["slot"]], r["bits"], bound(i))
        check(f.trigger(r["trigger"]), "%s: the win set trigger %d" % (sc["name"], r["trigger"]))
        through_gap(i)
        leave(sc["strip_fwd"], i + 1, "%s, the forward strip" % sc["name"])
        arrived(bound(i + 1), screens[i + 1]["spawn"][0], "%s, walking in" % screens[i + 1]["name"])
        if i + 1 < 3:
            settled_on(bound(i + 1))
            models_loaded(i + 1)
        settled_on(bound(i + 1))
        leave(screens[i + 1]["strip_back"], i, "%s, the strip back" % screens[i + 1]["name"])
        arrived(bound(i), sc["spawn"][2], "%s, walking back" % sc["name"])
        settled_on(bound(i))
        check(f.npc(r["slot"]) is None and f.model(r["species"]) is None,
              "%s: the beaten guardian stays away (slot %d %s, model k %s)"
              % (sc["name"], r["slot"], f.npc(r["slot"]), f.model(r["species"])))
        go(tuple(sc["via"][1]), lambda: near(*sc["via"][1]), limit=60, vec=vec)
        check(go(tuple(sc["via"][0]), lambda: near(*sc["via"][0]), limit=30, vec=vec),
              "%s: the gap is open, walked back through it to %s (at %s)" % (sc["name"], sc["via"][0], pos(TAMER)))
        shot("open_" + sc["name"])
        x, z = r["at"]                                 # where it stood: confirm there starts nothing, and play goes on
        there = go((x, z), lambda: near(x, z, r=150), limit=40, vec=vec)
        p = pos(TAMER)
        g.route("6:cross,20:none")
        f0 = g.d.frame()
        time.sleep(5)                                  # a slow host runs well under 60 fps (off)
        check(there and f.gstate() not in BATTLE and f.i32(IS_SCRIPT_PAUSED) == 1 and screen() == bound(i) and g.d.frame() > f0 + 60
              and f.npc(r["slot"]) is None, "%s: confirm where the beaten guardian stood (%s, at %s) starts nothing, "
              "play is in control" % (sc["name"], r["at"], p))

    def fights():
        g.warp(row(0), 0)
        settled_on(bound(0))
        models_loaded(0)
        vec.update(f.calibrate())
        # AFAC2's first regular pair
        come_in(1)
        models_loaded(1)
        pair = members(1, "regular", 1)
        talk(1, pair[0])
        f.win_group([m["slot"] for m in pair], sum(m["bits"] for m in pair), bound(1))
        leave(screens[1]["strip_back"], 0, "AFAC2, the strip back")
        arrived(bound(0), screens[0]["spawn"][2], "AFAC1, walking back")
        settled_on(bound(0))
        leave(screens[0]["strip_fwd"], 1, "AFAC1, the forward strip")
        settled_on(bound(1))
        for m in pair:
            n = f.npc(m["slot"])
            check(bool(n) and n["on_map"] == 1 and n["hp"] == m["hp"], "AFAC2: the pair is back after walking out and "
                  "in (slot %d: %s)" % (m["slot"], n))
        talk(1, pair[0])
        back_at(1, "AFAC2's pair")
        leave(screens[0]["strip_fwd"], 1, "AFAC1, back to AFAC2")
        settled_on(bound(1))
        talk(1, pair[0])
        lose(1)
        guardian(1)
        # AFAC3: a two-enemy fight on the second floor too, then its guardian
        through_gap(1)
        leave(screens[1]["strip_fwd"], 2, "AFAC2, the forward strip")
        settled_on(bound(2))
        pair = members(2, "regular", 2)
        talk(2, pair[0])
        f.win_group([m["slot"] for m in pair], sum(m["bits"] for m in pair), bound(2))
        guardian(2)
        # A flee that lands on AFAC4: guardian(2) walked back from AFAC4 (its slot-0 strip), so AFAC4 is the screen
        # before. AFAC4's script has no `fight`, so its arrival has no 0xFA clear: the port's stale-0xFA clear does it.
        stale = lambda: {c["name"]: c["count"] for c in g.d.cmd("mod_counters")["counters"]}.get(
            "content.map.stale_fa_cleared", 0)
        n0 = stale()
        for t in (screens[2]["via"][0], (0, -3300)):   # from the guardian's spot back south, where come_in arrives
            go(tuple(t), lambda: near(*t), limit=60, vec=vec)
        talk(2, pair[0])                               # the pair is back: guardian(2) walked out and in
        f.flee(bound(3), (screens[3]["spawn"][0][0], screens[3]["spawn"][0][2]))
        check(screen() == bound(3) and f.pstat(0xFA) == 0 and stale() > n0,
              "flee_clears_predefined: AFAC3's pair, fled onto AFAC4 (map %d), pstat 0xFA reads %d, "
              "content.map.stale_fa_cleared %d -> %d" % (screen(), f.pstat(0xFA), n0, stale()))
        settled_on(bound(3))

    def boss():
        sc, r, reward = screens[3], members(3, "boss")[0], spec["reward"]
        g.warp(row(0), 0)
        settled_on(bound(0))
        vec.update(f.calibrate())
        come_in(3)
        models_loaded(3)
        size, need = f.bag()[90], len(reward) + 1      # the stock kinds and the disk
        check(size > need and not f.trigger(r["trigger"]), "a fresh card: bag size %d, trigger %d clear"
              % (size, r["trigger"]))
        talk(3, r)                                     # standing starts nothing; confirm: its dialogue, it alone
        back_at(3, "the boss")                         # Run is offered
        leave(screens[2]["strip_fwd"], 3, "AFAC3, back to AFAC4")
        settled_on(bound(3))
        talk(3, r)
        lose(3)
        fillers = [(t, 1) for t in range(128) if t not in reward][:size - 1]
        counts = lambda b: {t: n for t, n in zip(b[:30], b[30:60]) if t != 0xFF}

        def win(bag):
            """Back in from AFAC3, the bag set to `bag` (None: as it is), and a win: the bag before and after."""
            come_in(3)
            if bag is not None:
                f.set_bag(bag)
            before = f.bag()
            talk(3, r)
            f.win_group([r["slot"]], r["bits"], bound(3))
            return before, f.bag()

        before, after = win(fillers[:size - need + 1])  # a slot short: the disk's give, the last, fails
        check(after == before and not f.trigger(r["trigger"]), "reward_bag_full: with %d free slots for %d kinds the "
              "win leaves the bag as it was (%s) and trigger %d clear" % (need - 1, need, "same" if after == before
                                                                         else counts(after), r["trigger"]))
        before, after = win(fillers[:size - need])
        disk = bound_value(os.path.join(out, a.mode + ".log"), DISK)
        want = {**counts(before), **{t: counts(before).get(t, 0) + 1 for t in reward}, disk: 1}
        check(counts(after) == want and f.trigger(r["trigger"]), "first win, %d slots free: the bag gained one each "
              "of %s and %s (item value %s; now %s), trigger %d set" % (need, reward, DISK, disk, counts(after),
                                                                       r["trigger"]))
        check(counts(after).get(127, 0) == counts(before).get(127, 0) + 1, "item 127 is in the bag (%d)"
              % counts(after).get(127, 0))
        lines = paid_lines(REWARD_NAMES[0][1]) + (DISK_LINE,)
        check(dialog_text(lines) in g.d.read(MAP_SCRIPT_BUFFER, 0x4000),
              "the paid box in the script AFAC4 ran reads %r" % (lines,))
        check(dialog_text(FULL_LINES) in g.d.read(MAP_SCRIPT_BUFFER, 0x4000),
              "the full box in the script AFAC4 ran reads %r" % (FULL_LINES,))
        for _ in range(2):                             # a new save that won the reward: no arrival adds a disk
            before, after = win(None)
            check(after == before and counts(after).get(disk) == 1 and f.trigger(r["trigger"]),
                  "next visit and win: the bag is unchanged (%s), one %s, trigger %d still set"
                  % ("same" if after == before else counts(after), DISK, r["trigger"]))

    def measure():
        i = 1 if a.tier == "guardian" else 3
        r = members(i, a.tier)[0]

        def enter():
            g.warp(row(i), 0)
            settled_on(bound(i))
            vec.update(f.calibrate())
            talk(i, r)
        f.measure(a.stats, a.heal, r["record"], r["slot"], (host["row"], host["exit"]), enter)

    def old_card():
        p = pos(TAMER)
        check(screen() == host["row"] and p is not None and abs(p[0] - host["spawn"][0]) <= 100
              and abs(p[2] - host["spawn"][2]) <= 100, "CONTINUE put the tamer on map %d at the gate's spawn %s (%s, map %d)"
              % (host["row"], host["spawn"], p, screen()))
        check(f.trigger(guard["trigger"]), "the card's trigger %d carried over" % guard["trigger"])
        walk_in()
        arrived(bound(0), screens[0]["spawn"][0], "%s, walking in" % screens[0]["name"])
        check(bound(1) in POOL, "%s's exit bound %s to row %s" % (screens[0]["name"], screens[1]["key"], bound(1)))
        g.warp(row(1), 0)
        settled_on(bound(1))
        shot("afac2")
        check(f.npc(guard["slot"]) is None and f.model(guard["species"]) is None,
              "%s: the guardian beaten under the old package is absent (slot %d %s, model k %s)"
              % (screens[1]["name"], guard["slot"], f.npc(guard["slot"]), f.model(guard["species"])))
        for r in members(1, "regular", 1) + members(1, "regular", 2):
            n = f.npc(r["slot"])
            check(bool(n) and n["on_map"] == 1 and n["type"] == r["species"], "%s: regular slot %d stands (%s)"
                  % (screens[1]["name"], r["slot"], n))

    try:
        f.enter()
        g.settle(timeout_frames=1800)
        if a.mode in ("saves", "off", "old_card", "fights", "boss", "measure"):
            try:
                {"saves": saves, "off": off, "old_card": old_card, "fights": fights, "boss": boss,
                 "measure": measure}[a.mode]()
            except Stop:
                pass
            print("RESULT factory %s%s: %s" % (a.mode, tags, "FAIL %s" % fails if fails else "PASS"))
            return 1 if fails else 0
        rep = report()
        check(all("  %s\n" % sc["key"] in rep for sc in screens),
              "the content report lists the factory's four screens (is %s enabled?)" % PACKAGE)
        if a.with_glade:
            check("  dw.glade:map/glade\n" in rep, "the content report lists the glade's map folder (is glade enabled?)")
        # the guardians beaten: the route through the gaps is open. Not the boss's 629: a set reward trigger with
        # dw.factory's boss_disk clear is a save owed the Static Disk, and AFAC4's arrival would stop on its box
        for r in (r for sc in screens for r in sc["cast"] if r["role"] == "guardian"):
            f.set_trigger(r["trigger"])
        g.warp(host["row"], host["exit"])
        arrived(host["row"], host["spawn"], "the gate's spawn on %s" % host["file"])
        walk_in()
        for i, sc in enumerate(screens):
            arrived(bound(i), sc["spawn"][0], "%s, walking in" % sc["name"])
            files(i)
            if a.wide:
                g.advance(60)
                f.slivers("wide_" + sc["name"], sc["backdrop"], sc["name"])
            else:
                shot(sc["name"])
            if not vec:                                # one camera for all four screens
                vec.update(f.calibrate())
            for t in sc["walk"]:
                check(go(tuple(t), lambda: near(*t), limit=60, vec=vec) and screen() == bound(i),
                      "%s: walked to %s (at %s)" % (sc["name"], t, pos(TAMER)))
            if i == 0 and not a.wide:
                worker_confirm(0)
            if sc["strip_fwd"] is None:
                continue
            if sc["via"]:
                go(tuple(sc["via"][0]), lambda: near(*sc["via"][0]), limit=60, vec=vec)
                align(sc["via"][0][0])
                check(go(tuple(sc["via"][1]), lambda: near(*sc["via"][1]), limit=30, vec=vec),
                      "%s: through the gap to %s (at %s)" % (sc["name"], sc["via"][1], pos(TAMER)))
            leave(sc["strip_fwd"], i + 1, "%s, the forward strip" % sc["name"])
        for i in range(3, -1, -1):                     # and all the way back
            sc = screens[i]
            for v in sc["via"][::-1]:
                go(tuple(v), lambda: near(*v), limit=30, vec=vec)
            if sc["via"]:
                check(near(*sc["via"][0]), "%s: back through the gap (at %s)" % (sc["name"], pos(TAMER)))
            go((sc["spawn"][0][0], sc["spawn"][0][2]), lambda: near(sc["spawn"][0][0], sc["spawn"][0][2]), limit=60, vec=vec)
            leave(sc["strip_back"], i - 1 if i else None, "%s, the strip back" % sc["name"])
            if i:
                arrived(bound(i - 1), screens[i - 1]["spawn"][2], "%s, walking back" % screens[i - 1]["name"])
            else:
                arrived(host["row"], host["spawn"], "out at the gate on %s" % host["file"])
        shot("out")
    finally:
        g.shutdown()
    print("RESULT factory %s%s: %s" % (a.mode, tags, "FAIL %s" % fails if fails else "PASS"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
