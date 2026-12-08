"""verify_finishers.py sleep: a pack Digimon's sleep animation (docs/CONTENT.md sleep_anim; content_finisher.cpp's
partnerTickSleep override). Synthetic: the test pack's Tester (packs/dw.test, drawn with stock:model/agum) copied to a
per-run temp folder.

  sleep_anim = N, N picked by rule from AGUM.MMD's animation table on the disc: the lowest entry from 12 below 0x2E
  that is non-zero, is not one the field or a fight plays (0x0E-0x13, 0x21, 0x22, 0x24, 0x2A) and whose animation's
  frame count differs from entry 11's. Tester bound and made the partner by an evolution, then:
  - the evolution's end plays 11 on it (src/evl/evl.c:574), never N: an index-11 moment the override leaves alone;
  - put to bed through the field menu's Sleep (src/main/game_menu.c:2178; the clock set to its sleepy hour so the item
    is enabled): in sub-state 3 the partner's animation is N (animId N and entry N's frame count), and
    content.sleep.hook counts exactly one call; sub-states 4 and 5 (the fade) follow, the save prompt comes up (menu
    40), and the partner wakes (state 1) with the Tamer in control;
  - a fight won in the battle room: the victory plays the stock pair, 11 on the Tamer and 0x2A on the partner
    (src/btl/battle_main.c:904-905), and never N.
  - entry N of the partner's table in RAM pointed at entry 0 (its idle, which loops forever), bed again: the hook
    declines (no content.sleep count), stock 11 plays and bedtime ends as stock.
  Then a second launch, the same Tester with no sleep_anim: 11 in sub-state 3, the same evolution end, bed and victory,
  and no content.sleep counter moves (with no pack declaring sleep_anim the override declines before anything).
  --cold: native overlay code off. partnerTickSleep is main-executable code, so its calls count as compiled either way.
"""
import os
import re
import shutil
import struct
import tempfile
import time

from field_drive import CURRENT_COMMAND, MENU_CURSOR, NPC_BASE, NPC_SIZE, PARTNER_ANIM, PARTNER_MAX_HP, TAMER
from finisher_verify_common import finish, launch
from verify_content import PARA, TEST_PACK, TESTER, bind, equip_moves
from verify_roster_training import fresh, idle
from verify_versus import TARGET_MENU

HOUR = 0x80134EBC
PARTNER = 0x801557A8                     # PARTNER_ENTITY: type +0, animId +0x2E, frameCount +0x1E
ANIM_ID, FRAME_COUNT = 0x2E, 0x1E
SLEEP_OPTION = 6                         # MENU_OPTIONS[6]: Sleep (handleGameMenuSelection: partnerSetState(3))
BUSY = set(range(0x0E, 0x14)) | {0x21, 0x22, 0x24, 0x2A}   # condition emotes, battle idles, run, victory (GAME.md 11.2)


def table(mmd):
    """A model's animation table: [entry offset], ending where the lowest non-zero entry points."""
    at = struct.unpack_from("<I", mmd, 4)[0]
    out, end = [], len(mmd) - at
    while 4 * len(out) + 4 <= end:
        e = struct.unpack_from("<I", mmd, at + 4 * len(out))[0]
        out.append(e)
        if e and e < end:
            end = e
    return at, out


def pick_anim(mmd):
    """-> (N, entry N's frame count, entry 11's)."""
    at, t = table(mmd)
    frames = lambda i: struct.unpack_from("<H", mmd, at + t[i])[0] & 0x7FFF
    n = next(i for i in range(12, 0x2E) if t[i] and i not in BUSY and frames(i) != frames(11))
    return n, frames(n), frames(11)


def evolve(r, v):
    """force(v) (verify_roster_training) with the partner's animations polled: -> those played once it is type v."""
    g, seen = r.g, []
    fresh(g)
    if g.script_sync_bit == 0:
        g.set("script_sync_bit", 1)
    g.set("evolution_target", v)
    g.set_atomic(("tamer_state", 6), ("tamer_substate", 0))
    g.set_atomic(("partner_state", 13), ("partner_sub_state", 0))
    end = time.time() + 240
    while time.time() < end and not (g.partner_type == v and idle(g)):
        if g.partner_type == v:
            a = g.d.read(PARTNER_ANIM, 1)[0]
            if not seen or seen[-1] != a:
                seen.append(a)
        if g.tamer_state == 20:                        # an award box waits for CROSS
            g.route("4:cross,30:none")
        time.sleep(0.02)
    g.advance(120)
    r.check(g.partner_type == v and idle(g), "Tester (%d) is the partner after an evolution (partner %d)"
            % (v, g.partner_type))
    return seen


def bed(r, want, want_frames, label):
    """Sleep from the field menu; in sub-state 3 the partner plays want with want_frames. -> True when it woke."""
    g, f, check = r.g, r.f, r.check
    i16 = lambda at: struct.unpack("<h", g.d.read(at, 2))[0]
    g.d.write_bytes(struct.pack("<2h", i16(PARA + 4), 0), HOUR)          # its sleepy hour, minute 0
    check(f.wait_for(lambda: g.para_condition & 1, 10), "%s: the partner is sleepy (Sleep is enabled)" % label)
    g.route("4:triangle,40:none")
    for _ in range(10):
        if i16(MENU_CURSOR) == SLEEP_OPTION:
            break
        g.route("4:right,20:none")
    g.route("4:cross,20:none")
    if not check(f.wait_for(lambda: g.partner_state == 3, 10), "%s: Sleep put the partner to bed (state %d)"
                 % (label, g.partner_state)):
        return False
    subs, menus, at3 = [], set(), None
    end = time.time() + 240
    while time.time() < end and not (g.partner_state == 1 and g.tamer_state == 0):
        sub = g.partner_sub_state if g.partner_state == 3 else -1
        if not subs or subs[-1] != sub:
            subs.append(sub)
        if sub == 3 and at3 is None:
            b = g.d.read(PARTNER, 0x30)
            at3 = (b[ANIM_ID], struct.unpack_from("<h", b, FRAME_COUNT)[0])
        menus.add(i16(TARGET_MENU))
        if sub >= 6 or sub == -1:                       # after the fade: the save prompt, the wake-up
            g.route("4:cross,30:none")
        else:
            time.sleep(0.01)
    print("MEASURE %s: sub-states %s, in sub-state 3 (animId, frameCount) %s, target menus %s"
          % (label, subs, at3, sorted(menus)), flush=True)
    check(at3 == (want, want_frames), "%s: in sub-state 3 the partner plays animation %d (frame count %d): %s"
          % (label, want, want_frames, at3))
    run = [s for s in subs if s >= 0]           # from the first poll on (sub-states 0-1 can be over by then)
    check(run and run[0] <= 2 and run == list(range(run[0], run[-1] + 1)) and run[-1] >= 5,
          "%s: the sub-states run in order through 3, 4 and 5 (the fade) (%s)" % (label, subs))
    check(40 in menus, "%s: the save prompt came up (menu 40)" % label)
    woke = check(g.partner_state == 1 and g.tamer_state == 0, "%s: awake again, the Tamer in control" % label)
    g.advance(60)
    return woke


def victory(r, label):
    """A fight in the battle room won: -> (the Tamer's animations, the partner's) seen once the fight has ended
    (GAME_STATE 2: BTL_deinitializeCombat, then BTL_handleVictorySequence), for up to 15 s, polled with no input and
    no sleep, both bytes in one read (the game runs faster than real time)."""
    g, f, check = r.g, r.f, r.check
    equip_moves(g, [0x2E, 0x2F, 0x30], 0x35)          # Agumon's list: its first three moves, the finisher slot 7
    if not check(r.battle(), "%s: a fight starts" % label):
        return set(), set()
    tamer, partner = set(), set()
    end = time.time() + 300
    while time.time() < end and f.gstate() == 1:         # no input: the partner fights on its own (land_moves)
        g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)       # it must not lose
        for s in f.enemies():                              # down to 1, never back up from 0 (that undoes a kill)
            at = NPC_BASE + NPC_SIZE * s + 0x4C
            if struct.unpack("<h", g.d.read(at, 2))[0] > 1:
                g.d.write_bytes(struct.pack("<h", 1), at)
        time.sleep(0.05)
    hp, cmd = struct.unpack("<h", g.d.read(PARTNER_MAX_HP + 4, 2))[0], g.d.read(CURRENT_COMMAND, 1)[0]
    check(f.gstate() == 2 and hp > 0 and cmd != 1, "%s: the fight is won (game state %d, partner HP %d, command %d: "
          "BTL_deinitializeCombat plays the victory sequence)" % (label, f.gstate(), hp, cmd))
    end = time.time() + 15                                 # the victory pair comes before any box waits for CROSS
    while time.time() < end and f.gstate() == 2:
        b = g.d.read(TAMER + ANIM_ID, PARTNER - TAMER + 1)
        tamer.add(b[0])
        partner.add(b[PARTNER - TAMER])
    end = time.time() + 120
    while time.time() < end and not (f.gstate() == 0 and g.tamer_state == 0):
        g.route("4:cross,20:none")
    check(f.gstate() == 0 and g.tamer_state == 0, "%s: won, back on the field" % label)
    return tamer, partner


def sleep_run(a, pack, n, frames_n, frames_11, declared):
    label = "sleep" + ("" if declared else " (no sleep_anim)") + (" --cold" if a.cold else "")
    r = launch(a, "finishers_sleep" + ("" if declared else "_plain") + ("_cold" if a.cold else ""), pack,
               folder="dw.test")
    try:
        sleep_checks(r, a, n, frames_n, frames_11, declared, label)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return finish(r, label)


def sleep_checks(r, a, n, frames_n, frames_11, declared, label):
    g, check = r.g, r.check
    want = n if declared else 11
    g.d.cmd("overlay_native_off" if a.cold else "overlay_native_on")
    if not check(r.wait_filled(), "dw.content filled the arena"):
        return
    rep = r.report()
    check(TESTER in rep and "problem:" not in rep and "refused" not in rep, "the report lists %s with no problem"
          % TESTER)
    r.f.enter()
    fresh(g)
    v = bind(r, [TESTER])[TESTER]
    if not check(isinstance(v, int), "%s is bound (%s)" % (TESTER, v)):
        return
    if not a.cold:
        g.d.cmd("autocompile_run")
    seen = evolve(r, v)
    print("MEASURE %s: the partner's animations from the evolution's end %s" % (label, seen), flush=True)
    check(11 in seen and n not in seen, "%s: the evolution's end plays 11, not %d (%s)" % (label, n, seen))
    c0 = r.counters()
    hook = lambda c: {k: x - c0.get(k, 0) for k, x in c.items() if k.startswith("content.sleep.")
                      and x != c0.get(k, 0)}
    if bed(r, want, frames_n if declared else frames_11, label):
        d = hook(r.counters())
        print("MEASURE %s: content.sleep counters moved %s" % (label, d), flush=True)
        check(sum(d.values()) == 1 if declared else not d, "%s: content.sleep.hook counted %s (%s)"
              % (label, "one handled call" if declared else "nothing", d))
    tamer, partner = victory(r, label)
    print("MEASURE %s: victory fight, the Tamer's animations %s, the partner's %s"
          % (label, sorted(tamer), sorted(partner)), flush=True)
    check(11 in tamer and 0x2A in partner and n not in partner, "%s: the victory plays 11 on the Tamer and 0x2A "
          "on the partner, never %d" % (label, n))
    if not declared:
        check(not any(k.startswith("content.sleep.") for k in r.counters()), "%s: no content.sleep counter exists"
              % label)
    else:   # the hook's own net: entry N of the table in RAM pointed at entry 0 (the idle, which loops forever)
        tbl = struct.unpack("<I", g.d.read(PARTNER + 8, 4))[0]
        keep, idle0 = g.d.read(tbl + 4 * n, 4), g.d.read(tbl, 4)
        g.d.write_bytes(idle0, tbl + 4 * n)
        c1 = r.counters()
        woke = bed(r, 11, frames_11, label + ", entry %d made a loop in RAM" % n)
        d = {k: x - c1.get(k, 0) for k, x in r.counters().items() if k.startswith("content.sleep.")
             and x != c1.get(k, 0)}
        check(woke and not d, "%s: the hook declined a looping entry (stock 11 played, bedtime ended; content.sleep "
              "moved %s)" % (label, d))
        g.d.write_bytes(keep, tbl + 4 * n)
    dead = r.alive()
    check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))


def sleep(a):
    from dw_tables import DEFAULT_BIN, Disc
    n, frames_n, frames_11 = pick_anim(Disc(DEFAULT_BIN).read("AGUM.MMD"))
    print("PICK sleep_anim %d: frame count %d (entry 11's %d)" % (n, frames_n, frames_11), flush=True)
    tmp = tempfile.mkdtemp(prefix="verify_finishers_sleep_")
    try:
        pack = os.path.join(tmp, "dw.test")
        # maps/screen alone, as install_packs copies packs/dw.test itself: the glade art it adds fits that screen only
        shutil.copytree(TEST_PACK, pack, ignore=lambda d, names: [x for x in names if x != "screen"]
                        if os.path.basename(d) == "maps" else [])
        toml = os.path.join(pack, "digimon", "tester", "digimon.toml")
        text = open(toml, encoding="utf-8").read()
        text, k = re.subn(r"(?m)^(lifespan = .*)$", r"\1\nsleep_anim = %d" % n, text, count=1)   # before any [table]
        assert k == 1
        with open(toml, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return sleep_run(a, pack, n, frames_n, frames_11, True) | sleep_run(a, TEST_PACK, n, frames_n, frames_11, False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
