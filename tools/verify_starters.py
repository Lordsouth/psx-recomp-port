#!/usr/bin/env python3
"""A new game's first partner in the running game (Part 4 Phase A: docs/CONTENT.md "starter",
content/content_starter.h). Silent (Game.launch); --build and --seed absolute.

  stock   No pack starter. Two new games, Jijimon's second answer 0 then 1: the partner is Agumon (3) then Gabumon
          (17), moves[0] 0x2E / 0x30, Spit Fire (2) / Little Horn (0x2B) learned, its raised flag set; the starter
          hooks fired (starter_init once per new game, starter_questions every scene frame, starter_scene once) and
          no content.starter counter moved.

  py -3.12 tools/verify_starters.py stock --build <abs build-debug> --seed <abs card dir> --port 17700
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from verify_content import ROOT, Run                                               # noqa: E402

PARTNER_ENTITY = 0x801557A8
MOVES = PARTNER_ENTITY + 0x44                    # DigimonEntity stats.base.moves[4] (as verify_content's P_MOVES)
STOCK = {0: (3, 0x2E, 2), 1: (17, 0x30, 0x2B)}   # answer -> type, moves[0], learned move (partner_impl.c:496-503)


def hooks(r, c0):
    c1 = r.counters()
    out = {}
    for k, v in c1.items():
        if k.startswith("content.hook.starter_") or k.startswith("content.starter."):
            n = k.rsplit(".", 1)[0] if k.startswith("content.hook.") else k
            out[n] = out.get(n, 0) + v - c0.get(k, 0)
    return out


def learned(g, move):
    """PARTNER_ENTITY.learnedMoves (+0x58, a bit per move id: learnMove, src/main/utils2.c)."""
    b = g.d.read(PARTNER_ENTITY + 0x58, 8)
    return bool(b[move // 8] >> (move % 8) & 1)


def blank_cards(a, name):
    """An empty card folder for a NEW GAME (a seeded card's slot list takes the title's crosses instead, as
    verify_bugfixes' jukebox runs on blank cards)."""
    d = os.path.join(a.build, "verify_content", name + "_cards")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    return d


PARA, PSTAT_FE = 0x80138460, 0x801BE031 + 0xFE   # PartnerPara (remainingLifetime +0x48); pstat 0xFE (field_drive)


def trace_arm(g):
    g.d.cmd("wtrace_disarm_all")
    g.d.cmd("wtrace_reset")
    g.d.cmd("wtrace_arm", lo="0x%08X" % (PARTNER_ENTITY + 0x38), hi="0x%08X" % (PARTNER_ENTITY + 0x58))
    g.d.cmd("wtrace_arm", lo="0x%08X" % (PARA + 0x48), hi="0x%08X" % (PARA + 0x4A))
    g.d.cmd("rtrace_clear")
    g.d.cmd("rtrace_arm", lo="0x%08X" % PSTAT_FE, hi="0x%08X" % (PSTAT_FE + 1))


def trace_report(g):
    for lo, hi, what in ((PARTNER_ENTITY + 0x38, PARTNER_ENTITY + 0x58, "partner Stats (+0x38-0x57)"),
                         (PARA + 0x48, PARA + 0x4A, "remainingLifetime")):
        e = g.d.cmd("wtrace_dump", addr_lo="0x%08X" % lo, addr_hi="0x%08X" % hi, count=4096).get("entries", [])
        pcs = {}
        for x in e:
            pcs.setdefault(str(x.get("pc")), []).append((x.get("addr"), x.get("value"), x.get("frame")))
        print("MEASURE writes to %s: %d; by pc: %s" % (what, len(e), {k: v[:4] for k, v in pcs.items()}), flush=True)
    rd = g.d.cmd("rtrace_dump")
    print("MEASURE reads of pstat 0xFE: %s" % str(rd)[:1500], flush=True)
    g.d.cmd("wtrace_disarm_all")


def relaunch_blank(r, a, name, state):
    """A new session on new blank cards, on a fresh port: the earlier fails carried over."""
    r.g.shutdown()
    a.port += 1
    r2 = Run(a, name, state, cards=blank_cards(a, name))
    r2.fails[:0] = r.fails
    r2.cleanup = lambda: None
    return r2


def stock(a):
    r = Run(a, "starters_stock", "", cards=blank_cards(a, "starters_stock"))
    r.cleanup = lambda: None                         # relaunch carries it (verify_content.slot_run sets it)
    g, check = r.g, r.check
    try:
        for answer in (0, 1):
            if answer:                               # fresh blank cards: the first new game wrote a save
                r = relaunch_blank(r, a, "starters_stock_1", "")
                g, check = r.g, r.check
            c0 = r.counters()
            if not answer:                           # measure (GAME.md): who writes the starter's stats and lifetime,
                trace_arm(g)                         # and who reads pstat 0xFE after the questions
            r.f.new_game((0, answer))
            if not answer:
                trace_report(g)
            t, m0, mv = STOCK[answer]
            check(g.partner_type == t, "answer %d: the partner is %d (%d)" % (answer, t, g.partner_type))
            check(g.d.read(MOVES, 1)[0] == m0, "answer %d: moves[0] = 0x%X (0x%X)" % (answer, m0, g.d.read(MOVES, 1)[0]))
            check(learned(g, mv), "answer %d: move %d learned" % (answer, mv))
            d = hooks(r, c0)
            print("MEASURE answer %d hooks: %s" % (answer, d), flush=True)
            check(d.get("content.hook.starter_init") == 1 and d.get("content.hook.starter_scene") == 1
                  and d.get("content.hook.starter_questions", 0) > 100,
                  "answer %d: starter_init and starter_scene once, starter_questions every scene frame (%s)" % (answer, d))
            check(not any(k.startswith("content.starter.") and v for k, v in d.items()),
                  "answer %d: no content.starter counter moved (%s)" % (answer, d))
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
    ap.add_argument("--port", type=int, default=17700)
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
        shutil.rmtree(os.path.join(a.build, "mods", "packs"), ignore_errors=True)
        print("state.toml md5 after restore: %s" % md5(state), flush=True)


if __name__ == "__main__":
    sys.exit(main())
