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
from verify_content import ROOT, Run                                                         # noqa: E402

PARTNER = 0x801557A8
PARA = 0x80138460                                    # PartnerPara (remainingLifetime +0x48)
TAMER_LEVEL = 0x8015576C + 0x38                      # TamerEntity.tamerLevel (after its 0x38-byte Entity)
BABY_TABLE = 0x80134BAC                              # REINCARNATE_BABY_TYPE, i16[4]
STOCK_BABIES = (1, 15, 29, 43)
REBIRTH_STATS = {1: (90, 110, 10, 11, 9, 10), 15: (120, 100, 16, 8, 8, 6), 29: (100, 140, 12, 6, 6, 8),
                 43: (100, 120, 8, 8, 8, 8)}         # hp, mp, off, def, speed, brains (partner_impl.c:776-783)
HOOKS = ("egg_open", "egg_input", "egg_icons", "egg_random", "egg_rebirth")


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
    ap.add_argument("mode", choices=("stock",))
    ap.add_argument("--port", type=int, default=18100)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--roster", action="store_true")
    a = ap.parse_args()
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"stock": stock}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
        shutil.rmtree(os.path.join(a.build, "mods", "generated"), ignore_errors=True)
        print("state.toml md5 after restore: %s" % md5(state), flush=True)


if __name__ == "__main__":
    sys.exit(main())
