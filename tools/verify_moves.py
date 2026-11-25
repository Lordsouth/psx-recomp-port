#!/usr/bin/env python3
"""The Tech screen and the learned moves, in the game (docs/INTERNALS.md 3.6, "The move pages"; dw_moves.cpp).

Mode `parity` (no packs, roster off): the move screen against stock. The same drive runs on a baseline build of an
earlier commit (--base, build-p2-base: its move screen is the stock bodies) and on --build: the Tech tab, the cursor
over the grid and against its edges (Left from column 1 included: with one page there is no label to reach), a move
equipped, unequipped and refused twice (not learned, not on the partner's list), Tech help and back, leaving the
grid. Every capture is the set of distinct frames the display ring holds (learned icons blink), equal pixel for pixel;
the menu state, the equipped moves and the learned bits after each step equal too. Then on --build the stock bodies
are the oracle (`content moves oracle`): every hasMove (called through the game's own _hasMove) and learnMove result
for ids 0-0x3F over six learnedMoves patterns, getEquippedSlot and equipMove at every cell (and off the grid) over
three equipped sets, each with the replacements switched off (the stock body) and on, must be equal; ids past 63 land
in the arena's set, never in the 16 bytes at 0x80155800. The overrides' counters show the game's calls reached them.

With --roster the Expanded Roster is on and the partner is forced to Tankmon (76), whose move list exists only in the
arena (the roster's fix makes its moves[0] 1; the stock table says 2): the same drive, frames and state, no oracle.

Mode `learned_round_trip` (no packs, Save Anywhere): no move past 63 exists without a pack that adds one, so every
moves_learned key is one this session cannot set. A record entry seeded for the card's save, holding a key of a pack
that is not installed, is kept: Continue loads, the next save's entry still lists it, a save to card 2 lists it from
card 1's record (card 1's files untouched), and a save from a savestate in a fresh launch lists it.

    py -3.12 tools/verify_moves.py --mode parity --build <abs build> --base <abs build-p2-base> --seed <cards> \
        --out <scratch> --port 11000
    py -3.12 tools/verify_moves.py --mode learned_round_trip --build <abs build> --seed <cards> --port 11010
"""
import argparse
import os
import re
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from verify_chart import ROSTER, Session  # noqa: E402
from verify_roster_training import force  # noqa: E402
from verify_content import (L, ARENA, MEMORY_CARD_ID, Run, card_payload_of, newest_entry,  # noqa: E402
                            save_anywhere, save_log, tomllib_load)
from verify_roster_saves import SAVE_ANYWHERE  # noqa: E402
from test_content_check import record_text  # noqa: E402

ROOT = os.path.dirname(HERE)
MENU_STATE, DIGIMON_MENU, MOVE_Y, MOVE_X = 0x80134D34, 0x80134D36, 0x80134D38, 0x80134D3A
EQUIPPED, PARTNER, BASE_MOVES, LEARNED = 0x80134234, 0x801557A8, 0x801557EC, 0x80155800
DD_STRIDE, DD_MOVES = 0x34, 35
PLAYTIME = 0x80134F00                         # PLAYTIME_FRAMES, u16
COUNTERS = ("content.moves.box", "content.moves.equip", "content.moves.slot", "content.moves.has",
            "content.moves.learn")
GONE = "dw.gone fire_ball ice_spike"
TANKMON = 76                                  # with the roster on its arena row's moves[0] is 1, the stock table's 2          # a pack this session does not have: its keys cannot be set


def cell_of(move):
    """The page-1 cursor (x, y) of a stock technique (game_menu.c getEquippedSlot's mapping, inverted): row r of ids
    8r-8r+7 sits on screen row ROW[r]; ids from 0x31 are row 6 one column on; 0x30 and 0x39 share 0x2C's and 0x37's
    cells."""
    move = {0x30: 0x2C, 0x39: 0x37}.get(move, move)
    row, col = (6, move - 0x31) if move >= 0x31 else divmod(move, 8)
    screen_row = {0: 0, 5: 1, 1: 2, 4: 3, 2: 4, 3: 5, 6: 6}[row]
    return 0x73 + col * 0x12, 0x6F + screen_row * 0xF


def bit(move):
    return 1 << move


# ---- parity ------------------------------------------------------------------------------------------------------
def state(s):
    rd = s.g.d.read
    return dict(menu=s.i8(MENU_STATE), tab=s.i8(DIGIMON_MENU), x=s.i16(MOVE_X), y=s.i16(MOVE_Y),
                equipped=rd(EQUIPPED, 4).hex(), moves=rd(BASE_MOVES, 4).hex(), learned=rd(LEARNED, 16).hex())


def goto(s, xy):
    for _ in range(40):
        x, y = s.i16(MOVE_X), s.i16(MOVE_Y)
        if (x, y) == xy:
            break
        s.press("left" if x > xy[0] else "right" if x < xy[0] else "up" if y > xy[1] else "down", 10)
    s.g.advance(10)


def parity_drive(s, partner=None):
    """The same drive on either build: [(label, {frame hash: png}, state)]."""
    rec = []

    def step(label, shot=True):
        """Learned icons blink on PLAYTIME_FRAMES % 20 < 10, and the menu stops game time, so each build would show
        whichever half it opened in: both halves are captured, PLAYTIME_FRAMES set to 0 and then 10 (put back)."""
        frames = {}
        if shot:
            keep = s.g.d.read(PLAYTIME, 2)
            for t in (0, 10):
                s.g.d.write_bytes(struct.pack("<H", t), PLAYTIME)
                frames.update(s.frames("%s_t%d" % (label, t)))
            s.g.d.write_bytes(keep, PLAYTIME)
        rec.append((label, frames, state(s)))

    s.f.enter()
    if partner is not None and not force(s.g, partner):
        raise RuntimeError("the partner never became %d" % partner)
    rd = s.g.d.read
    ptype = struct.unpack("<i", rd(PARTNER, 4))[0]
    dd = rd(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + ptype * DD_STRIDE + DD_MOVES, 16)
    techs = [m for m in dd if m < 0x3A]
    unlearned = next(m for m in range(0x3A) if m not in (0x30, 0x39) and m not in techs and not (0x55AA55AA | 0x03FF5A5A << 32) & bit(m))
    off_list = next(m for m in range(0x3A) if m not in (0x30, 0x39) and m not in techs and (0x55AA55AA | 0x03FF5A5A << 32) & bit(m))
    learned = 0x55AA55AA | 0x03FF5A5A << 32 | bit(techs[0]) | bit(techs[1])
    s.g.d.write_bytes(struct.pack("<Q", learned) + rd(LEARNED + 8, 8), LEARNED)
    s.g.d.write_bytes(bytes([0x2E, 0xFF, 0xFF]) + rd(BASE_MOVES + 3, 1), BASE_MOVES)   # list move 0 equipped only
    print("partner %d, techs %s, equip %#x, unlearned %#x, learned off its list %#x" % (
        ptype, [hex(m) for m in techs], techs[1], unlearned, off_list), flush=True)
    s.field_menu_to(2)                            # Digimon
    s.press("right", 40)                          # the Tech tab
    step("tech_tab")
    s.press("cross", 40)                          # the grid takes the cursor (MENU_STATE 6)
    step("grid")
    walk = (["right"] * 2 + ["down"] * 2 + ["right"] * 6 + ["down"] * 5 + ["left"] * 8 + ["up"] * 7)
    for i, b in enumerate(walk):
        s.press(b)
        step("walk_%02d_%s" % (i, b))
    goto(s, cell_of(techs[1]))
    step("on_move")
    s.press("cross", 30)
    step("equipped")
    s.press("cross", 30)
    step("unequipped")
    goto(s, cell_of(unlearned))
    s.press("cross", 30)
    step("refused_unlearned")
    goto(s, cell_of(off_list))
    s.press("cross", 30)
    step("refused_off_list")
    s.press("square", 60)                         # Tech help (MENU_STATE 7, then 8)
    step("help")
    s.press("triangle", 60)                       # MENU_STATE 9, then 6 with the cursor at (0, 0)
    step("help_closed")
    s.press("triangle", 60)                       # MENU_STATE 4, 5, then 1
    step("left_grid")
    s.press("triangle", 60)
    s.g.advance(60)
    step("closed", shot=False)
    return rec


def oracle(s, check):
    """`content moves oracle`: the stock bodies against the replacements (dw_moves.cpp), made at tickConditions'
    next entry. The reply: "done <checks> mismatches <n>" and the first mismatches."""
    got = s.cmd("moves oracle").strip()
    if not check(got == "queued", "the move oracle is queued (%s)" % got[:120]):
        return
    end, out = time.time() + 60, ""
    while time.time() < end:
        out = s.cmd("moves result")
        if out.startswith("done"):
            break
        s.g.advance(10)
    m = re.match(r"done (\d+) mismatches (\d+)", out)
    check(m and int(m.group(1)) >= 1127 and m.group(2) == "0",
          "hasMove, learnMove, getEquippedSlot and equipMove answer as the stock bodies, ids past 63 in the arena "
          "(%s)" % out.strip()[:600])


def parity(a):
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
        return cond

    for d in (a.build, a.base):
        packs = os.path.join(d, "mods", "packs")
        if os.path.isdir(packs) and os.listdir(packs):
            raise SystemExit("parity needs an empty packs folder: %s" % packs)
    runs = {}
    tag = "roster" if a.roster else "stock"
    for which, build in (("base", a.base), ("new", a.build)):
        s = Session(a, build, "moves_parity_%s_%s" % (tag, which), ROSTER if a.roster else "", check)
        try:
            runs[which] = parity_drive(s, TANKMON if a.roster else None)
            if which == "new":
                if not a.roster:
                    check(s.close_menu(), "the menus are closed: the field runs tickConditions again")
                    oracle(s, check)
                want = COUNTERS[:4] if a.roster else COUNTERS   # learnMove is called by the oracle
                c = s.counters()
                check(all(c.get(k, 0) > 0 for k in want),
                      "the replacements were reached: %s" % {k: c.get(k, 0) for k in want})
                st = s.cmd("moves").strip()
                check(st.startswith("moves count 58 pages 1 page 0"), "one page, the 58 stock techniques (%s)" % st)
        finally:
            s.close()
    for (label, fb, sb), (label2, fn, sn) in zip(runs["base"], runs["new"]):
        assert label == label2
        if fb or fn:
            check(set(fb) == set(fn), "%s: the frames match the base build's (%d vs %d distinct)%s" % (
                label, len(fb), len(fn), "" if set(fb) == set(fn) else
                " base %s new %s" % (sorted(fb.values())[:1], sorted(fn.values())[:1])))
        check(sb == sn, "%s: the state matches %s" % (label, sb if sb == sn else "base %s new %s" % (sb, sn)))
    check(len(runs["base"]) == len(runs["new"]) > 30, "both drives ran every step (%d, %d)"
          % (len(runs["base"]), len(runs["new"])))
    print("RESULT moves parity%s: %s" % (" --roster" if a.roster else "", "FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


# ---- learned_round_trip --------------------------------------------------------------------------------------------
def payload_hash(p):
    """content_saves.cpp payload_hash: FNV-1a over the payload's first 0x4E1 bytes less the places a stand-in may
    change (the partner type +1B8, its moves +27C, pstats 4 and 5)."""
    h = 2166136261
    for o in range(0x4E1):
        if 0x1B8 <= o < 0x1BC or 0x27C <= o < 0x280 or o in (0x3ED, 0x3EE):
            continue
        h = ((h ^ p[o]) * 16777619) & 0xFFFFFFFF
    return h


def learned(e):
    return e.get("moves_learned", [])


def again(r, a, name, between=None):
    """A new session on the same cards, on a fresh port, the earlier fails carried over; between() runs with no game
    running."""
    r.g.shutdown()
    if between:
        between()
    a.port += 1
    r2 = Run(a, name, SAVE_ANYWHERE, cards=r.cards)
    r2.fails[:0] = r.fails
    return r2


def learned_round_trip(a):
    a.roster = False
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        raise SystemExit("learned_round_trip needs an empty packs folder: %s" % packs)
    r = Run(a, "moves_learned", SAVE_ANYWHERE)
    g, f, check = r.g, r.f, r.check
    try:
        f.enter()
        s0, _rec = save_anywhere(r)
        check(not newest_entry(r.cards), "a stock save with nothing to record writes no entry (%s)"
              % newest_entry(r.cards))
        cards = r.cards

        def seed():  # the entry a session with dw.gone installed would have written for this save
            entry = dict(slot=0, checksum=struct.unpack_from("<I", s0, 0x4FC)[0], payload=payload_hash(s0), packs=[],
                         moves_learned=[GONE])
            with open(os.path.join(cards, "card1.content.toml"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(record_text([entry]))
            shutil.copy2(os.path.join(cards, "card1.mcd"), os.path.join(cards, "card2.mcd"))  # the run's copies only

        r = again(r, a, "moves_learned_continue", seed)
        g, f, check = r.g, r.f, r.check
        f.enter()
        log = save_log(r)
        m = re.findall(r"loaded slot 0 .*?(\d+) learned moves \((\d+) kept\)", log)
        check(m and m[-1] == ("0", "2"), "Continue loads the seeded entry: its two keys kept, none set (%s)"
              % (m or log[-300:]))
        st = r.cmd("moves").strip()
        check(st.startswith("moves count 58 pages 1") and st.endswith("learned 0"),
              "no learned move past 63 is set (%s)" % st)
        s0, _rec = save_anywhere(r)
        e = newest_entry(r.cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and learned(e) == [GONE],
              "the next save's entry still lists %s (%s)" % (GONE, learned(e)))
        card1 = {n: open(os.path.join(cards, n), "rb").read() for n in os.listdir(cards)
                 if n.startswith("card1.content.toml")}
        g.d.write_bytes(struct.pack("<I", 0x10), MEMORY_CARD_ID)
        save_anywhere(r)
        g.d.write_bytes(struct.pack("<I", 0), MEMORY_CARD_ID)
        e2 = [x for x in (tomllib_load(os.path.join(cards, "card2.content.toml")) or {}).get("save", [])
              if x.get("slot") == 0]
        sum2 = struct.unpack_from("<I", card_payload_of(os.path.join(cards, "card2.mcd")), 0x4FC)[0]
        check(e2 and e2[-1].get("checksum") == sum2 and learned(e2[-1]) == [GONE],
              "saved to card 2, its entry lists %s from card 1's record (%s)" % (GONE, learned(e2[-1]) if e2 else None))
        check(card1 == {n: open(os.path.join(cards, n), "rb").read() for n in os.listdir(cards)
                        if n.startswith("card1.content.toml")}, "card 1's record files are unchanged")
        g.savestate("save", 7)
        r = again(r, a, "moves_learned_state")
        g, f, check = r.g, r.f, r.check
        check(r.wait_filled(), "a fresh launch filled the arena")
        g.savestate("load", 7)
        g.advance(120)
        s0, _rec = save_anywhere(r)
        e = newest_entry(r.cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and learned(e) == [GONE],
              "a fresh launch saving from a savestate still lists %s (%s)" % (GONE, learned(e)))
        text = open(os.path.join(cards, "card1.content.toml"), encoding="utf-8").read()
        check("format = 4\n" in text, "the record is format 4 once an entry holds learned moves")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return r.finish("moves learned_round_trip")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=("parity", "learned_round_trip"))
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--base", help="parity: a baseline build whose move screen is stock (build-p2-base)")
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--port", type=int, default=11000)
    ap.add_argument("--out", help="parity: frames; not inside the repo")
    ap.add_argument("--roster", action="store_true", help="parity: the Expanded Roster on and the partner Tankmon "
                    "(76), whose move list is the arena's own row (the roster's fix), not the stock table's; frames and "
                    "state only (the oracle's stock bodies read the stock table)")
    a = ap.parse_args()
    if not os.path.exists(os.path.join(a.seed, "card1.mcd")):
        print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
        return 2
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read()
    try:
        if a.mode == "parity":
            if not a.base or not a.out:
                ap.error("parity needs --base and --out")
            return parity(a)
        return learned_round_trip(a)
    finally:
        open(state, "wb").write(keep)
        shutil.rmtree(os.path.join(HERE, "__pycache__"), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
