#!/usr/bin/env python3
"""A new game's first partner in the running game (Part 4 Phase A: docs/CONTENT.md "starter",
content/content_starter.h). Silent (Game.launch); --build and --seed absolute.

  stock   No pack starter. Two new games, Jijimon's second answer 0 then 1: the partner is Agumon (3) then Gabumon
          (17), moves[0] 0x2E / 0x30, Spit Fire (2) / Little Horn (0x2B) learned, its raised flag set; the starter
          hooks fired (starter_init once per new game, starter_questions every scene frame, starter_scene once) and
          no content.starter counter moved.

  A scratch pack (dw.st, made here from the test pack's tester: Agumon's model, no game data) declares starters:
  first (`[starter] move = 4`, its third move; stats 111/222/33/44/55/66; lifespan 500) and plain (`starter = true`, no
  stats, no lifespan).
  forced  `content slot starter dw.st:digimon/first` at Jijimon's second selection, then the new game: the partner is
          first's bound value, moves[0] 0x30 (0x2E + slot 2), move 4 learned and Spit Fire not, base stats and current
          HP/MP as declared once in control, lifetime 500, raised set for first and not for Agumon;
          content.starter.applied 1.
  continue_after_choice  a save made first (the stock new game, Save Anywhere); a new session leaves a choice of
          first pending in RAM, as a new game abandoned mid-scene would, and CONTINUEs: the partner is the save's
          Agumon (MAIN_STATE 1: the choice never applies), content.starter.applied 0.
  stale_choice  STARTER_STATE written pending with value 250 (no Digimon) at the second selection: the partner is the
          stock answer's Agumon, content.starter.stale 1.
  no_lifespan_no_write  plain chosen under Longer life (dw.vanilla.qol longer-life, 720 hours): its lifetime is the
          mod's 720; plain starts with its first move.

  chooser  The converted 1.5 pack (toggle on): Jijimon's second answer (0) opens the list on Agumon (row 0) with
          Agumon, Gabumon, then 1.5's guilmon, renamon, veemon, wormmon by key, all six showing (wormmon, row 5, is
          reached without scrolling); five Downs and an Up reach veemon (row 4), X: the
          new game starts with Veemon (raised), Spit Fire learned in slot 0. A screenshot of the open list is kept.
  many_starters  Nine scratch starters (s1-s9, from the tester): the list scrolls (its top row moves past 0) and the
          last row, s9, can be chosen and is the partner.

  save    first chosen and its new game played to the field, then saved (Save Anywhere); relaunched and CONTINUEd: the
          partner is first again (bound anew), with the same moves[0], learned moves, stats and lifetime.

  py -3.12 tools/verify_starters.py stock --build <abs build-debug> --seed <abs card dir> --port 17700
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from verify_content import ARENA, L, ROOT, Run, install_packs, save_anywhere                                               # noqa: E402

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


STARTER_STATE = ARENA + L["CONTENT_OFF_STARTER_STATE"]
TESTER_TOML = os.path.join(ROOT, "packs", "dw.test", "digimon", "tester", "digimon.toml")
FIRST, PLAIN = "dw.st:digimon/first", "dw.st:digimon/plain"
QOL_LONGER = ('\n[[package]]\nid = "dw.vanilla.qol"\nversion = "1.0.0"\n\n[[feature]]\npackage_id = "dw.vanilla.qol"\n'
              'id = "longer-life"\nenabled = true\nvalues = { hours = 720 }\n')


def make_pack(tmp):
    """dw.st: first and plain, from the tester's file (stock keys only)."""
    root = os.path.join(tmp, "dw.st")
    t = open(TESTER_TOML, encoding="utf-8").read()
    for name, starter, stats, life in (("first", "[starter]\nmove = 4\n", (111, 222, 33, 44, 55, 66), 500),
                                       ("plain", "starter = true\n", None, None)):
        d = os.path.join(root, "digimon", name)
        os.makedirs(d)
        x = t.replace('name = "Tester"', 'name = "%s"' % name.capitalize()).replace("starter = false\n", "")
        x = x.replace("lifespan = 360\n", "" if life is None else "lifespan = %d\n" % life)
        head, rest = x.split("[stats]", 1)
        rest = rest.split("\n[", 1)[1]
        stats_toml = "" if stats is None else (
            "[stats]\nhp = %d\nmp = %d\noff = %d\ndef = %d\nspeed = %d\nbrains = %d\n\n" % stats)
        table = starter.startswith("[")
        top = head if table else head + starter
        tables = (starter + "\n" if table else "") + stats_toml + "[" + rest
        open(os.path.join(d, "digimon.toml"), "w", encoding="utf-8", newline="\n").write(top + tables)
    open(os.path.join(root, "pack.toml"), "w", encoding="utf-8", newline="\n").write(
        'format = 1\nid = "dw.st"\nname = "Starter test"\nversion = "1.0.0"\nauthor = "verify_starters"\n'
        'content_system = "1.0"\nload_after = []\n')
    return root


def pack_run(a, name, state=""):
    tmp = tempfile.mkdtemp(prefix="verify_starters_")
    cleanup = install_packs(a, {"dw.st": make_pack(tmp)})
    try:
        r = Run(a, name, state, cards=blank_cards(a, name))
    except BaseException:
        cleanup()
        raise
    r.cleanup = lambda: (cleanup(), shutil.rmtree(tmp, ignore_errors=True))
    return r


def choose(r, key):
    got = r.cmd("slot starter %s" % key)
    r.check(got.startswith("queued"), "slot starter %s queued (%s)" % (key, got.strip()))
    r.g.advance(10)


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


def stats_now(g):
    off, de, spd, brn = struct.unpack("<4h", g.d.read(PARTNER_ENTITY + 0x38, 8))
    hp, mp, chp, cmp_ = struct.unpack("<4h", g.d.read(PARTNER_ENTITY + 0x48, 8))
    return (hp, mp, off, de, spd, brn), (chp, cmp_)


def counter(r, c0, name):
    return sum(v - c0.get(k, 0) for k, v in r.counters().items() if k.startswith(name))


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


def forced(a):
    r = pack_run(a, "starters_forced")
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        c0 = r.counters()
        r.f.new_game((0, 0), at_second=lambda: choose(r, FIRST))
        v = g.partner_type
        check(v >= 180 and r.cmd("raised %d" % v).strip() == "1", "the partner is first's bound value, raised (%d)" % v)
        check(r.cmd("raised 3").strip() == "0", "Agumon is not raised")
        check(g.d.read(MOVES, 1)[0] == 0x30, "moves[0] = 0x30, slot 2 (0x%X)" % g.d.read(MOVES, 1)[0])
        check(learned(g, 4) and not learned(g, 2), "move 4 learned, Spit Fire not")
        g.advance(60)
        print("MEASURE after control: STARTER_STATE %s, screen %d, script paused %d, game state %d, tamer %d, "
              "content.starter %s" % (g.d.read(STARTER_STATE, 8).hex(" "), r.f.screen(),
                                      r.f.i32(0x80134FF4), r.f.gstate(), g.tamer_state,
                                      {k: v for k, v in r.counters().items() if k.startswith("content.starter.")}),
              flush=True)
        base, cur = stats_now(g)
        check(base == (111, 222, 33, 44, 55, 66) and cur == (111, 222), "stats as declared (%s, current %s)" % (base, cur))
        life = struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0]
        check(life == 500, "lifetime 500 (%d)" % life)
        check(counter(r, c0, "content.starter.applied") == 1, "content.starter.applied 1")
        check(g.d.read(STARTER_STATE, 1)[0] == 0, "the choice is no longer pending")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "forced")


def continue_after_choice(a):
    from verify_roster_saves import SAVE_ANYWHERE
    r = pack_run(a, "starters_continue", SAVE_ANYWHERE)
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.new_game((0, 0))
        save_anywhere(r)
        check(g.partner_type == 3, "the save's partner is Agumon")
        r = relaunch_same(r, a, "starters_continue_2", SAVE_ANYWHERE)
        g, check = r.g, r.check
        check(r.wait_filled(), "the new session filled the arena")
        c0 = r.counters()
        choose(r, FIRST)                             # a choice left pending in RAM (as a new game abandoned mid-scene
        check(g.d.read(STARTER_STATE, 1)[0] == 1, "the choice is pending before CONTINUE")   # would leave it)
        r.f.enter()
        check(g.partner_type == 3, "after CONTINUE the partner is the save's Agumon (%d)" % g.partner_type)
        check(counter(r, c0, "content.starter.applied") == 0, "content.starter.applied 0")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "continue_after_choice")


def stale_choice(a):
    r = pack_run(a, "starters_stale")
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        c0 = r.counters()
        r.f.new_game((0, 0), at_second=lambda: g.d.write_bytes(bytes([1, 250]), STARTER_STATE))
        check(g.partner_type == 3, "the partner is the stock answer's Agumon (%d)" % g.partner_type)
        check(counter(r, c0, "content.starter.stale") == 1, "content.starter.stale 1")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "stale_choice")


def no_lifespan_no_write(a):
    r = pack_run(a, "starters_life", QOL_LONGER)
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.new_game((0, 0), at_second=lambda: choose(r, PLAIN))
        life = struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0]
        check(g.partner_type >= 180, "the partner is plain (%d)" % g.partner_type)
        check(life == 720, "the lifetime is Longer life's 720 hours (%d)" % life)
        check(g.d.read(MOVES, 1)[0] == 0x2E and learned(g, 2), "plain starts with its first move, Spit Fire, slot 0")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "no_lifespan_no_write")


def list_open(g):
    return g.d.read(STARTER_STATE + 2, 1)[0] == 1


def pick(r, downs, seen, ups=0):
    """At the open list: note its state, take a screenshot, press Down `downs` times (noting the state there), then Up
    `ups` times, note the cursor, press X."""
    g = r.g
    g.advance(30)
    seen["open"] = g.d.read(STARTER_STATE, 8)
    seen["shot"] = g.artifact_shot(os.path.join(r.out, "starter_list.png"))
    for _ in range(downs):
        g.route("6:down,12:none")
    seen["deep"] = g.d.read(STARTER_STATE, 8)
    for _ in range(ups):
        g.route("6:up,12:none")
    seen["after"] = g.d.read(STARTER_STATE, 8)
    g.route("6:cross,30:none")


def chooser(a):
    from dw15_verify_common import TOGGLE_ON, launch, toggle_ready
    r = launch(a, "starters_chooser", TOGGLE_ON, cards=blank_cards(a, "starters_chooser"))
    r.cleanup = lambda: None
    g, check = r.g, r.check
    try:
        if not toggle_ready(r):
            return finish(r, "chooser")
        seen, c0 = {}, r.counters()
        r.f.new_game((0, 0), hooks=[(lambda: list_open(g), lambda: pick(r, 5, seen, ups=1))])
        o, af = seen.get("open", b"\0" * 8), seen.get("after", b"\0" * 8)
        print("MEASURE list: open %s, after the Downs %s, shot %s" % (o.hex(" "), af.hex(" "), seen.get("shot")),
              flush=True)
        check(o[2] == 1 and o[3] == 0 and o[6] == 8, "the list opened on Agumon after answer 0 (%s)" % o.hex(" "))
        dp = seen.get("deep", bytes(8))
        check(dp[3] == 5 and dp[4] == 0, "all six rows show: wormmon (row 5) is reached without scrolling (cursor %d, "
                                         "top %d)" % (dp[3], dp[4]))
        check(af[3] == 4, "five Downs and an Up land on row 4, veemon (cursor %d)" % af[3])
        check(g.partner_type >= 180 and r.cmd("raised dw15:digimon/veemon").strip() == "1",
              "the new game starts with Veemon (partner %d)" % g.partner_type)
        check(g.d.read(MOVES, 1)[0] == 0x2E and learned(g, 2), "Spit Fire learned, equipped in slot 0")
        check(counter(r, c0, "content.starter.list_opened") == 1, "the list opened once")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "chooser")


def make_many(tmp, n=9):
    root = os.path.join(tmp, "dw.st")
    t = open(TESTER_TOML, encoding="utf-8").read()
    for i in range(1, n + 1):
        d = os.path.join(root, "digimon", "s%d" % i)
        os.makedirs(d)
        x = t.replace('name = "Tester"', 'name = "S%d"' % i).replace("starter = false", "starter = true")
        open(os.path.join(d, "digimon.toml"), "w", encoding="utf-8", newline="\n").write(x)
    open(os.path.join(root, "pack.toml"), "w", encoding="utf-8", newline="\n").write(
        'format = 1\nid = "dw.st"\nname = "Starter test"\nversion = "1.0.0"\nauthor = "verify_starters"\n'
        'content_system = "1.0"\nload_after = []\n')
    return root


def many_starters(a):
    tmp = tempfile.mkdtemp(prefix="verify_starters_")
    cleanup = install_packs(a, {"dw.st": make_many(tmp)})
    try:
        r = Run(a, "starters_many", "", cards=blank_cards(a, "starters_many"))
    except BaseException:
        cleanup()
        raise
    r.cleanup = lambda: (cleanup(), shutil.rmtree(tmp, ignore_errors=True))
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        seen = {}
        r.f.new_game((0, 0), hooks=[(lambda: list_open(g), lambda: pick(r, 10, seen))])   # 11 rows: the last is s9
        af = seen.get("after", b"\0" * 8)
        check(af[3] == 10 and af[4] > 0, "the cursor reached row 10 and the list scrolled (cursor %d, top %d)"
              % (af[3], af[4]))
        check(g.partner_type >= 180 and r.cmd("raised dw.st:digimon/s9").strip() == "1",
              "the new game starts with s9 (partner %d)" % g.partner_type)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "many_starters")


def save(a):
    from verify_roster_saves import SAVE_ANYWHERE
    r = pack_run(a, "starters_save", SAVE_ANYWHERE)
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.new_game((0, 0), at_second=lambda: choose(r, FIRST))
        v = g.partner_type
        check(v >= 180, "the partner is first (%d)" % v)
        save_anywhere(r)
        before = (g.d.read(MOVES, 1)[0], g.d.read(PARTNER_ENTITY + 0x58, 8), stats_now(g),
                  struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0])
        r = relaunch_same(r, a, "starters_save_2", SAVE_ANYWHERE)
        g, check = r.g, r.check
        check(r.wait_filled(), "the new session filled the arena")
        r.f.enter()
        after = (g.d.read(MOVES, 1)[0], g.d.read(PARTNER_ENTITY + 0x58, 8), stats_now(g),
                 struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0])
        print("MEASURE before the save %s, after CONTINUE %s" % (before, after), flush=True)
        check(g.partner_type >= 180 and r.cmd("raised %s" % FIRST).strip() == "1",
              "after CONTINUE the partner is first again, bound anew (%d)" % g.partner_type)
        check(after[:3] == before[:3], "the same moves[0], learned moves and stats")
        check(abs(after[3] - before[3]) <= 1, "the same lifetime, within the hour the clock may tick (%d, %d)"
              % (before[3], after[3]))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "save")


def relaunch_same(r, a, name, state):
    """A new session on the same cards (the save), fresh port, the earlier fails carried over."""
    cleanup = r.cleanup
    r.g.shutdown()
    a.port += 1
    r2 = Run(a, name, state, cards=r.cards)
    r2.fails[:0] = r.fails
    r2.cleanup = cleanup
    return r2


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("stock", "forced", "continue_after_choice", "stale_choice",
                                     "no_lifespan_no_write", "chooser", "many_starters", "save"))
    ap.add_argument("--port", type=int, default=17700)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--roster", action="store_true")
    ap.add_argument("--dw15", default=None, help="chooser: the 1.5 image (dw15_scratch.DW15_BIN when omitted)")
    a = ap.parse_args()
    if a.dw15 is None:
        import dw15_scratch
        a.dw15 = dw15_scratch.DW15_BIN
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"stock": stock, "forced": forced, "continue_after_choice": continue_after_choice,
                "stale_choice": stale_choice, "no_lifespan_no_write": no_lifespan_no_write, "chooser": chooser,
                "many_starters": many_starters, "save": save}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
        for d in ("generated",):                # packs: each mode's install_packs cleanup removes only its own
            shutil.rmtree(os.path.join(a.build, "mods", d), ignore_errors=True)
        print("state.toml md5 after restore: %s" % md5(state), flush=True)


if __name__ == "__main__":
    sys.exit(main())
