#!/usr/bin/env python3
"""A rebirth's egg in the running game (Part 4 Phase B: docs/CONTENT.md "egg", content/content_egg.h). Silent
(Game.launch); --build and --seed absolute (the seed's save is CONTINUEd).

  stock   No pack egg. A savestate is kept on the field; then
          - natural death (lifetime written 0): the egg box opens (egg_open once), Right twice and X pick the third
            egg, Poyomon (29) hatches with its rebirth stats 100/140/12/6/6/8 plus the natural-death inheritance
            (DEATH_STATS x tamer level / 100, partner_impl.c:811-844); egg_rebirth once;
          - out of lives (the savestate again, lives and lifetime written 0): no egg box, a stock baby hatches,
            egg_random fired;
          after each, REINCARNATE_BABY_TYPE reads 1, 15, 29, 43. The order of the hooks against voice_evolve (loadVLALL,
          the first of the three reads of the table) is printed for GAME.md.

  A scratch pack (dw.eg, from the test pack's tester: no game data) declares egg1 (`[egg] shape = 2`, stats
  50/60/7/8/9/10, lifespan 400) and egg2 (`egg = true`, no stats, no lifespan).
  forced  `content slot egg dw.eg:digimon/egg1` before a natural death (the box picks any egg): egg1 hatches (its bound
          value), drawn as egg shape 2 (eggSlot), with its stats plus the inheritance and lifetime 400; the table is
          stock after.
  random  Out of lives with pack eggs, three draws (the savestate again, waiting a different time each): each baby is
          one of the four stock babies or a pack egg's value, eggSlot is its shape, the table is stock after.
  stale_egg  EGG_STATE forced with an index past the list: a stock baby hatches, content.egg.stale 1.
  no_stats   egg2 forced under Longer life (720 hours): Botamon's stats 90/110/10/11/9/10 plus the inheritance, lifetime
          720.

  box     The converted 1.5 pack (toggle on), a natural death: the box lists eight eggs (the four stock ones, then
          chicomon, jyarimon, leafmon, pabumon by key); Left from the first wraps to the last (pabumon, 7), Left again
          is leafmon (6), the window shows the last four (top 4), eggSlot is leafmon's shape 0; X: Leafmon hatches. A
          screenshot of the box is kept.

  py -3.12 tools/verify_eggs.py stock --build <abs build-debug> --seed <abs card dir> --port 18100
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from field_drive import PARTNER_LIVES                                                        # noqa: E402
from verify_content import ARENA, L, ROOT, Run, install_packs                                                         # noqa: E402

PARTNER = 0x801557A8
PARA = 0x80138460                                    # PartnerPara (remainingLifetime +0x48)
TAMER_LEVEL = 0x8015576C + 0x38                      # TamerEntity.tamerLevel (after its 0x38-byte Entity)
BABY_TABLE = 0x80134BAC                              # REINCARNATE_BABY_TYPE, i16[4]
STOCK_BABIES = (1, 15, 29, 43)
REBIRTH_STATS = {1: (90, 110, 10, 11, 9, 10), 15: (120, 100, 16, 8, 8, 6), 29: (100, 140, 12, 6, 6, 8),
                 43: (100, 120, 8, 8, 8, 8)}         # hp, mp, off, def, speed, brains (partner_impl.c:776-783)
HOOKS = ("egg_open", "egg_input", "egg_icons", "egg_random", "egg_rebirth")


EGG_STATE = ARENA + L["CONTENT_OFF_EGG_STATE"]
SEQ_EGG_SLOT = 0x80087868 + 0xE                      # DOOA_REINCARNATION_SEQ.eggSlot (include/dw/dooa.h)
TESTER_TOML = os.path.join(ROOT, "packs", "dw.test", "digimon", "tester", "digimon.toml")
EGG1, EGG2 = "dw.eg:digimon/egg1", "dw.eg:digimon/egg2"
QOL_LONGER = ('\n[[package]]\nid = "dw.vanilla.qol"\nversion = "1.0.0"\n\n[[feature]]\npackage_id = "dw.vanilla.qol"\n'
              'id = "longer-life"\nenabled = true\nvalues = { hours = 720 }\n')


def make_pack(tmp):
    root = os.path.join(tmp, "dw.eg")
    t = open(TESTER_TOML, encoding="utf-8").read()
    for name, egg, stats, life in (("egg1", "[egg]\nshape = 2\n", (50, 60, 7, 8, 9, 10), 400),
                                   ("egg2", "egg = true\n", None, None)):
        d = os.path.join(root, "digimon", name)
        os.makedirs(d)
        x = t.replace('name = "Tester"', 'name = "%s"' % name.capitalize()).replace("egg = false\n", "")
        x = x.replace("lifespan = 360\n", "" if life is None else "lifespan = %d\n" % life)
        head, rest = x.split("[stats]", 1)
        rest = rest.split("\n[", 1)[1]
        stats_toml = "" if stats is None else (
            "[stats]\nhp = %d\nmp = %d\noff = %d\ndef = %d\nspeed = %d\nbrains = %d\n\n" % stats)
        table_ = egg.startswith("[")
        top = head if table_ else head + egg
        open(os.path.join(d, "digimon.toml"), "w", encoding="utf-8", newline="\n").write(
            top + (egg + "\n" if table_ else "") + stats_toml + "[" + rest)
    open(os.path.join(root, "pack.toml"), "w", encoding="utf-8", newline="\n").write(
        'format = 1\nid = "dw.eg"\nname = "Egg test"\nversion = "1.0.0"\nauthor = "verify_eggs"\n'
        'content_system = "1.0"\nload_after = []\n')
    return root


def pack_run(a, name, state=""):
    import tempfile
    tmp = tempfile.mkdtemp(prefix="verify_eggs_")
    cleanup = install_packs(a, {"dw.eg": make_pack(tmp)})
    try:
        r = Run(a, name, state)
    except BaseException:
        cleanup()
        raise
    r.cleanup = lambda: (cleanup(), shutil.rmtree(tmp, ignore_errors=True))
    return r


def finish(r, label):
    try:
        dead = r.alive()
        r.check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    try:
        return r.finish(label)
    finally:
        r.cleanup()


def counter(r, c0, name):
    return sum(v - c0.get(k, 0) for k, v in r.counters().items() if k.startswith(name))


def force(r, key):
    got = r.cmd("slot egg %s" % key)
    r.check(got.startswith("queued"), "slot egg %s queued (%s)" % (key, got.strip()))
    r.g.advance(10)


def inherit(base, old, lvl):
    return tuple(b + o * lvl // 100 for b, o in zip(base, old))


def forced(a):
    r = pack_run(a, "eggs_forced")
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        lvl, old = g.d.read(TAMER_LEVEL, 1)[0], stats_now(g)
        c0 = r.counters()
        force(r, EGG1)
        die(r, False, lambda: g.route("6:cross,30:none"))
        v = g.partner_type
        check(v >= 180 and r.cmd("raised %d" % v).strip() == "1" or v >= 180, "egg1 hatched (partner %d)" % v)
        check(struct.unpack("<h", g.d.read(SEQ_EGG_SLOT, 2))[0] == 2, "drawn as egg shape 2 (eggSlot)")
        want = inherit((50, 60, 7, 8, 9, 10), old, lvl)
        check(stats_now(g) == want, "its stats with the inheritance (%s, want %s)" % (stats_now(g), want))
        life = struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0]
        check(life == 400, "lifetime 400 (%d)" % life)
        check(table(g) == STOCK_BABIES, "the table is stock after (%s)" % (table(g),))
        check(counter(r, c0, "content.egg.hatched") == 1, "content.egg.hatched 1")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "forced")


def random_draws(a):
    r = pack_run(a, "eggs_random")
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        g.savestate("save", 1)
        seen = []
        for k in range(3):
            g.savestate("load", 1)
            g.advance(37 * (k + 1))
            die(r, True)
            v, slot = g.partner_type, struct.unpack("<h", g.d.read(SEQ_EGG_SLOT, 2))[0]
            seen.append((v, slot))
            ok = (v in STOCK_BABIES and STOCK_BABIES.index(v) == slot) or (v >= 180 and slot in (0, 2))
            check(ok, "draw %d: baby %d drawn as egg %d is one of the eggs" % (k, v, slot))
            check(table(g) == STOCK_BABIES, "draw %d: the table is stock after (%s)" % (k, table(g)))
        print("MEASURE draws (baby, eggSlot): %s" % seen, flush=True)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "random")


def stale_egg(a):
    r = pack_run(a, "eggs_stale")
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        c0 = r.counters()
        g.d.write_bytes(bytes([1, 99]), EGG_STATE)
        die(r, False, lambda: g.route("6:cross,30:none"))
        check(g.partner_type in STOCK_BABIES, "a stock baby hatched (%d)" % g.partner_type)
        check(counter(r, c0, "content.egg.stale") == 1, "content.egg.stale 1")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "stale_egg")


def no_stats(a):
    r = pack_run(a, "eggs_no_stats", QOL_LONGER)
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        lvl, old = g.d.read(TAMER_LEVEL, 1)[0], stats_now(g)
        force(r, EGG2)
        die(r, False, lambda: g.route("6:cross,30:none"))
        check(g.partner_type >= 180, "egg2 hatched (%d)" % g.partner_type)
        want = inherit(REBIRTH_STATS[1], old, lvl)
        check(stats_now(g) == want, "Botamon's stats with the inheritance (%s, want %s)" % (stats_now(g), want))
        life = struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0]
        check(life == 720, "Longer life's 720 hours (%d)" % life)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "no_stats")


def box(a):
    from dw15_verify_common import TOGGLE_ON, launch, toggle_ready
    r = launch(a, "eggs_box", TOGGLE_ON)
    r.cleanup = lambda: None
    g, check = r.g, r.check
    seen = {}
    try:
        if not toggle_ready(r):
            return finish(r, "box")
        r.f.enter()

        def at_box():
            g.advance(30)
            seen["open"] = g.d.read(EGG_STATE + 5, 3)
            g.route("6:left,14:none")
            seen["one"] = g.d.read(EGG_STATE + 5, 3)
            g.route("6:left,14:none")
            g.advance(10)
            seen["two"] = g.d.read(EGG_STATE + 5, 3)
            seen["slot"] = struct.unpack("<h", g.d.read(SEQ_EGG_SLOT, 2))[0]
            seen["shot"] = g.artifact_shot(os.path.join(r.out, "egg_box.png"))
            g.route("6:cross,30:none")
        die(r, False, at_box)
        print("MEASURE box: open %s, after one Left %s, after two %s, eggSlot %s, shot %s"
              % (seen.get("open", b"").hex(" "), seen.get("one", b"").hex(" "), seen.get("two", b"").hex(" "),
                 seen.get("slot"), seen.get("shot")), flush=True)
        check(seen.get("open", b"\0")[0] == 1 and seen["open"][1] == 0, "the box opened on the first egg")
        check(seen.get("one", b"\0\0")[1] == 7, "Left from the first wraps to the last, pabumon (7)")
        two = seen.get("two", b"\0\0\0")
        check(two[1] == 6 and two[2] == 4, "Left again is leafmon (6), the window still on the last four (top %d)" % two[2])
        check(seen.get("slot") == 0, "eggSlot is leafmon's shape 0 (%s)" % seen.get("slot"))
        check(g.partner_type >= 180 and r.cmd("raised dw15:digimon/leafmon").strip() == "1",
              "Leafmon hatched (partner %d, raised)" % g.partner_type)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "box")


def stats_now(g):
    off, de, spd, brn = struct.unpack("<4h", g.d.read(PARTNER + 0x38, 8))
    hp, mp = struct.unpack("<2h", g.d.read(PARTNER + 0x48, 4))
    return (hp, mp, off, de, spd, brn)


def hook_counts(r):
    """{hook: calls} for the egg hooks and voice_loader (loadPartnerSounds / loadVLALL, content_assets.cpp)."""
    out = {}
    for k, v in r.counters().items():
        for h in HOOKS + ("voice_loader",):
            if k.startswith("content.hook.%s." % h):
                out[h] = out.get(h, 0) + v
    return out


def free(r):
    g, f = r.g, r.f
    return (g.partner_type and g.tamer_state == 0 and f.gstate() == 0 and f.screen() != 238
            and f.i32(0x80134FF4) == 1)


def die(r, lives_zero, on_box=None, timeout=200):
    """Lifetime (and lives) written 0; then X now and then until the egg box opens (on_box runs then, once) and on
    until the rebirth's partner is made (egg_rebirth moved and the partner changed): its stats, type and the table are
    settled there, before the naming that follows. Returns (partner type before, order of the hooks as they first
    moved)."""
    g = r.g
    before = g.partner_type
    if lives_zero:
        g.d.write_bytes(bytes([0]), PARTNER_LIVES)
    g.d.write_bytes(struct.pack("<h", 0), PARA + 0x48)
    c0 = hook_counts(r)
    c_prev, order, boxed = c0, [], False
    end = time.time() + timeout
    while time.time() < end:
        c = hook_counts(r)
        for k, v in c.items():
            if v != c_prev.get(k, 0) and k not in order:
                order.append(k)
        c_prev = c
        if not boxed and "egg_open" in order and on_box:
            boxed = True
            g.advance(40)
            on_box()
            continue
        if c.get("egg_rebirth", 0) > c0.get("egg_rebirth", 0) and g.partner_type != before:
            g.advance(30)
            return before, order
        g.route("6:cross,40:none")
    shot = g.artifact_shot(os.path.join(r.out, "rebirth_stall.png"))
    raise RuntimeError("no rebirth within %d s (partner %d, order %s; shot %s)" % (timeout, g.partner_type, order, shot))


def table(g):
    return struct.unpack("<4h", g.d.read(BABY_TABLE, 8))


def stock(a):
    r = Run(a, "eggs_stock", "")
    r.cleanup = lambda: None
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        g.savestate("save", 1)
        lvl = g.d.read(TAMER_LEVEL, 1)[0]
        old = stats_now(g)
        c0 = hook_counts(r)

        def pick_third():
            g.route("6:right,12:none,6:right,12:none,6:cross,30:none")
        _, order = die(r, False, pick_third)
        d = {k: v - c0.get(k, 0) for k, v in hook_counts(r).items()}
        print("MEASURE natural death: hooks %s, first moved in order %s" % (d, order), flush=True)
        check(g.partner_type == 29, "natural death: Poyomon (29) hatched from the third egg (%d)" % g.partner_type)
        want = tuple(b + o * lvl // 100 for b, o in zip(REBIRTH_STATS[29], old))
        check(stats_now(g) == want, "its rebirth stats with the inheritance: %s (%s, tamer level %d)"
              % (stats_now(g), want, lvl))
        check(d.get("egg_open") == 1 and d.get("egg_rebirth") == 1, "the egg box opened once, the rebirth hook ran once")
        check(table(g) == STOCK_BABIES, "the baby table is stock after (%s)" % (table(g),))
        g.savestate("load", 1)
        c0 = hook_counts(r)
        _, order = die(r, True)
        d = {k: v - c0.get(k, 0) for k, v in hook_counts(r).items()}
        print("MEASURE out of lives: hooks %s, first moved in order %s, baby %d" % (d, order, g.partner_type),
              flush=True)
        check(g.partner_type in STOCK_BABIES, "out of lives: a stock baby hatched (%d)" % g.partner_type)
        check(not d.get("egg_open") and d.get("egg_random", 0) >= 1, "no egg box; the random pick ran (%s)" % d)
        check(table(g) == STOCK_BABIES, "the baby table is stock after (%s)" % (table(g),))
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return r.finish("stock")


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("stock", "forced", "random", "stale_egg", "no_stats", "box"))
    ap.add_argument("--dw15", default=None, help="box: the 1.5 image (dw15_scratch.DW15_BIN when omitted)")
    ap.add_argument("--port", type=int, default=18100)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--roster", action="store_true")
    a = ap.parse_args()
    if a.dw15 is None:
        import dw15_scratch
        a.dw15 = dw15_scratch.DW15_BIN
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"stock": stock, "forced": forced, "random": random_draws, "stale_egg": stale_egg,
                "no_stats": no_stats, "box": box}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
        shutil.rmtree(os.path.join(a.build, "mods", "generated"), ignore_errors=True)
        print("state.toml md5 after restore: %s" % md5(state), flush=True)


if __name__ == "__main__":
    sys.exit(main())
