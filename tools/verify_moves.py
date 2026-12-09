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
three equipped sets, each with the replacements switched off (the stock body) and on, must be equal; so must
hasMove/learnMove for ids past 63 that no move holds (every one without a pack's move: evl.c's learnMove(0xFF)
included), which set no bit of the arena's set. The overrides' counters show the game's calls reached them.

With --roster the Expanded Roster is on and the partner is forced to Tankmon (76), whose move list exists only in the
arena (the roster's fix makes its moves[0] 1; the stock table says 2): the same drive, frames and state, no oracle.

Mode `learned_round_trip` (no packs, Save Anywhere): no move past 63 exists without a pack that adds one, so every
moves_learned key is one this session cannot set. A record entry seeded for the card's save, holding a key of a pack
that is not installed, is kept: Continue loads, the next save's entry still lists it, a save to card 2 lists it from
card 1's record (card 1's files untouched), and a save from a savestate in a fresh launch lists it.

Mode `pages` (no packs, Save Anywhere; a build with DW_TEST_HOOKS on, DEVELOPING.md): the paged screen, driven with
three fake techniques from the test-only `content move test add <key> <name>`. Without them the grid has no label and
Left from column 1 stays put. With them: page 1 draws as before plus the label; the tab row still turns; Left from
column 1 selects the label (the cursor at (-71, 166), the row kept), the label blinks while selected, Up and Down do
nothing there, X turns and wraps, Right goes back to the kept row; the oracle's ids past 63 (`content moves past63`):
the fakes' ids 64-66 land in the arena's set, never in the 16 bytes at 0x80155800, and 67, 127, 200, 255 (no move
there) answer as the stock body; page 2 draws the fakes (grey boxes; a learned one's
icon over its box), the TECH DATA panel names a learned one, X on it is refused (nothing equipped). A save lists it in
the record's moves_learned; a fresh launch that adds the same fakes before Continue has it learned again (and, with
widescreen 16:9 on, the parked cursor frame shows nowhere in the side margins); a launch without them has one page
and keeps the key.

    py -3.12 tools/verify_moves.py --mode parity --build <abs build> --base <abs build-p2-base> --seed <cards> \
        --out <scratch> --port 11000
    py -3.12 tools/verify_moves.py --mode learned_round_trip --build <abs build> --seed <cards> --port 11010
    py -3.12 tools/verify_moves.py --mode pages --build <abs build-debug> --seed <cards> --port 11020

Mode `equip` (packs/dw.test, a build with DW_TEST_HOOKS on; Part 9 Phase A Task 3): the partner Agumon, a learner of
dw.test:move/frost_spit (index 64, page 2's ice row, column 1). Not taught, X on it is refused and nothing changes;
`content move teach <key>` (test-only, made at a VBlank) teaches it and page 2 draws it learned; X equips it into the
first free slot (slot 1: slot 0 holds a stock move): the arena's MOVE_EQUIP slot 1 = (64, Agumon) and the slot's byte
stays 0xFF; X again unequips it. Its Techset line and the TECH DATA panel (name, power 140, MP, range 3, status) equal,
pixel for pixel, the stock code's drawing of stock moves whose rows and names hold frost_spit's (one equipped into slot
1 from page 1, page 1's ice cell 0x10 under the cursor). One budget across the pages: frost_spit in slot 0 and two
stock moves equipped from page 1, a third stock equip is refused and slot 0 still holds it; with only it equipped
Cancel leaves the grid. Partner Gabumon (no learner) with it taught: refused. With --base and --out, `parity` follows
(no packs: page 1 against the stock bodies).

Mode `evolve_clears` (packs/dw.test, DW_TEST_HOOKS): frost_spit equipped on Agumon, then a forced evolution into
Greymon: `content moves equipped` answers 0 for every slot, the record is cleared at the next field frame, and the move
is still learned. Agumon again, equipped again, then the test pack's evo_greymon fed: the same.

    py -3.12 tools/verify_moves.py --mode equip --build <abs build-debug> --seed <cards> --port 11030 \
        [--base <abs build-p2-base> --out <scratch>]
    py -3.12 tools/verify_moves.py --mode evolve_clears --build <abs build-debug> --seed <cards> --port 11040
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
from verify_chart import ROSTER, Session, png_pixels  # noqa: E402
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
GONE = "dw.gone fire_ball ice_spike"           # a pack this session does not have: its keys cannot be set
TANKMON = 76                                  # with the roster on its arena row's moves[0] is 1, the stock table's 2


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
        """Learned icons blink on PLAYTIME_FRAMES % 20 < 10, and the display ring's frames cover less than a half, so
        each build could show either half: both are captured, PLAYTIME_FRAMES set to 0 and then 10 (put back)."""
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


def oracle(s, check, verb="oracle", least=1129):
    """`content moves oracle`: the stock bodies against the replacements (dw_moves.cpp), made at tickConditions'
    next entry (`moves past63`: its ids past 63 only). The reply: "done <checks> mismatches <n>" and the first
    mismatches."""
    got = s.cmd("moves " + verb).strip()
    if not check(got == "queued", "the move oracle is queued (%s)" % got[:120]):
        return
    end, out = time.time() + 60, ""
    while time.time() < end:
        out = s.cmd("moves result")
        if out.startswith("done"):
            break
        s.g.advance(10)
    m = re.match(r"done (\d+) mismatches (\d+)", out)
    check(m and int(m.group(1)) >= least and m.group(2) == "0",
          ("hasMove, learnMove, getEquippedSlot and equipMove answer as the stock bodies, ids past 63 no move holds "
           "included" if verb == "oracle" else "ids past 63: a fake's in the arena's set, the others as the stock body")
          + " (%s)" % out.strip()[:600])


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


# ---- pages ---------------------------------------------------------------------------------------------------------
FAKES = (("test:move/fake_a", "Fake A"), ("test:move/fake_b", "Fake B"), ("test:move/fake_c", "Fake C"))
GRID_X, GRID_Y, LABEL_XY = 0x73, 0x6F, (-71, 166)
ST_PAGE = ARENA + L["CONTENT_OFF_MOVE_STATE"]      # u16 page, i16 the row the label was reached from
EXTRA = ARENA + L["CONTENT_OFF_LEARNED_EXTRA"]     # bit i: move 64 + i learned
LABEL = (18, 119, 62, 130)                         # the label's text, 4:3 screen px (GAME.md 16.3, 1.5's)
GRID = (110, 105, 270, 225)                        # the 8x7 grid's cells, 4:3 screen px
PANEL = (175, 123, 300, 142)                       # TECH DATA's name box, the cursor on column 1
WIDE = ('\n[[package]]\nid = "psx.enhancement.widescreen"\nversion = "1.0.0"\n\n[[feature]]\n'
        'package_id = "psx.enhancement.widescreen"\nid = "widescreen"\nenabled = true\n[feature.values]\naspect = "16:9"\n')


def cell_rect(col, row):
    """A cell's 12x12 mark (renderDigimonMoveBox: centred (col * 18 - 42, row * 15 - 7)), 4:3 screen px."""
    x, y = 160 + col * 0x12 - 0x2A, 120 + row * 0xF - 7
    return (x, y, x + 12, y + 12)


class MovesRun(Run):
    """verify_content.Run (cards carried between launches, Save Anywhere) with the chart session's menu helpers."""
    field_menu_to, close_menu = Session.field_menu_to, Session.close_menu

    def sample(self, name, n=16):
        """n frames, 3 steps apart, as {k: png}: about 50 PLAYTIME_FRAMES in all, past two blinks (the display ring's
        24 frames cover less than a blink's half, so Session.frames can miss one)."""
        out = {}
        self.g.advance(20)  # the ring's newest frames lag a change by a few frames
        for k in range(n):
            self.g.advance(3)
            p = os.path.join(self.out, "%s_%02d.png" % (name, k))
            self.g.d.cmd("display_ring_get", frame=self.g.d.frame() - 1, path=p)
            out[k] = p
        return out

    def wide_shot(self, name):
        """The presented frame (16:9's side margins included; the display ring holds only 4:3's 320 px)."""
        self.g.advance(20)
        p = os.path.join(self.out, name + ".png")
        self.g.d.cmd("screenshot", path=p)
        return {0: p}

    def press(self, b, wait=20):
        self.g.route("4:%s,%d:none" % (b, wait))

    def i8(self, at):
        return struct.unpack("<b", self.g.d.read(at, 1))[0]

    def i16(self, at):
        return struct.unpack("<h", self.g.d.read(at, 2))[0]

    def xy(self):
        return self.i16(MOVE_X), self.i16(MOVE_Y)

    def to_grid(self):
        self.field_menu_to(2)
        self.press("right", 40)
        self.press("cross", 40)
        return self.check(self.i8(MENU_STATE) == 6 and self.xy() == (GRID_X, GRID_Y),
                          "the Tech grid has the cursor at column 1, row 1 (%s, %s)" % (self.i8(MENU_STATE), self.xy()))

    def add_fakes(self):
        at = len(self.cmd("slot log"))
        for key, name in FAKES:
            got = self.cmd("move test add %s %s" % (key, name)).strip()
            if not self.check(got.startswith("queued"), "`content move test add %s` is queued (%s)" % (key, got)):
                return False
        log = ""
        for _ in range(100):
            log = self.cmd("slot log %d" % at)
            if log.count("\n") >= len(FAKES):
                break
            time.sleep(0.1)
        want = "".join("move test add %s %s -> %d\n" % (k, n, 64 + i) for i, (k, n) in enumerate(FAKES))
        return self.check(log == want, "the fakes are added at 64, 65, 66 at a VBlank (%r)" % log)


def crop(path, rect):
    """The pixels of a 4:3 screen rect (x0, y0, x1, y1) in a display-ring PNG (320 x 240, any scale)."""
    w, h, px = png_pixels(path)
    x0, x1 = int(rect[0] * w / 320), int(rect[2] * w / 320)
    y0, y1 = int(rect[1] * h / 240), int(rect[3] * h / 240)
    return b"".join(px[(y * w + x0) * 3:(y * w + x1) * 3] for y in range(y0, y1))


def crops(frames, rect):
    return {crop(p, rect) for p in frames.values()}


def margins(frames):
    """16:9's side margins (53 px a side of 426) of each presented frame, as one set."""
    out = set()
    for p in frames.values():
        w, h, px = png_pixels(p)
        side = int(53 * w / 426)
        out.add(b"".join(px[y * w * 3:(y * w + side) * 3] + px[(y * w + w - side) * 3:(y + 1) * w * 3] for y in range(h)))
    return out


def pages(a):
    a.roster = False
    packs = os.path.join(a.build, "mods", "packs")
    if os.path.isdir(packs) and os.listdir(packs):
        raise SystemExit("pages needs an empty packs folder: %s" % packs)
    r = MovesRun(a, "moves_pages", SAVE_ANYWHERE)
    check, g = r.check, r.g
    try:
        r.f.enter()
        st = r.cmd("moves").strip()
        check(st.startswith("moves count 58 pages 1 page 0 label 0"), "no fakes: one page (%s)" % st)
        r.to_grid()
        plain = r.sample("plain_grid")
        r.press("left")
        check(r.xy() == (GRID_X, GRID_Y) and r.cmd("moves").strip().startswith("moves count 58 pages 1 page 0 label 0"),
              "no fakes: Left from column 1 stays on column 1, no label (%s)" % (r.xy(),))
        check(r.close_menu(), "the menus are closed")

        if not r.add_fakes():
            raise RuntimeError("no fake moves")
        dup = r.cmd("move test add %s Again" % FAKES[0][0])
        bad = r.cmd("move test add nokey Bad")
        g.advance(5)
        log = r.cmd("slot log")
        check("move test add %s Again refused" % FAKES[0][0] in log and "move test add nokey Bad refused" in log,
              "a key already added and a key that is not <pack>:move/<name> are refused (%s, %s; %r)"
              % (dup.strip(), bad.strip(), log[-200:]))
        st = r.cmd("moves").strip()
        check(st.startswith("moves count 67 pages 2 page 0 label 0 learned 0"), "three fakes: two pages (%s)" % st)
        oracle(r, check, "past63", 7)
        check(r.cmd("moves").strip().endswith("learned 0"), "the oracle put the arena's set back")

        r.field_menu_to(2)
        r.press("right", 40)
        r.press("left", 40)
        tab0 = (r.i8(DIGIMON_MENU), r.i8(MENU_STATE))
        r.press("right", 40)
        check(tab0[0] == 0 and r.i8(DIGIMON_MENU) == 1 and r.i8(MENU_STATE) == 1,
              "with a page 2 the tab row turns as stock (left %s, back %s)" % (tab0, (r.i8(DIGIMON_MENU), r.i8(MENU_STATE))))
        r.press("cross", 40)
        p1 = r.sample("page1_grid")
        check(crops(p1, GRID) == crops(plain, GRID), "page 1's grid draws as with no fakes")
        check(len(crops(p1, LABEL)) == 1 and not crops(p1, LABEL) & crops(plain, LABEL),
              "page 1 has the page label, steady while not selected")
        for _ in range(3):
            r.press("down")
        row = r.xy()[1]
        r.press("left")
        check(r.xy() == LABEL_XY and r.i16(ST_PAGE + 2) == row and r.cmd("moves").strip().endswith("label 1 learned 0"),
              "Left from column 1 selects the label: the cursor at (-71, 166), row %d kept (%s, %d)"
              % (row, r.xy(), r.i16(ST_PAGE + 2)))
        t0 = struct.unpack("<H", g.d.read(PLAYTIME, 2))[0]
        on_label = r.sample("label_p1")
        t1 = struct.unpack("<H", g.d.read(PLAYTIME, 2))[0]
        print("PLAYTIME_FRAMES on the label: %d -> %d" % (t0, t1), flush=True)
        check(t1 > t0 and len(crops(on_label, LABEL)) >= 2, "PLAYTIME_FRAMES runs with the screen up and the "
              "selected label blinks on it (%d -> %d, %d distinct)" % (t0, t1, len(crops(on_label, LABEL))))
        r.press("up")
        r.press("down")
        check(r.xy() == LABEL_XY, "Up and Down do nothing on the label (%s)" % (r.xy(),))
        turns = []
        for _ in range(3):
            r.press("cross", 30)
            turns.append(psx_page(r))
        check(turns == [1, 0, 1], "X on the label turns and wraps: pages %s" % turns)
        r.press("right")
        check(r.xy() == (GRID_X, row) and psx_page(r) == 1, "Right goes back to column 1, row kept (%s)" % (r.xy(),))
        none = r.sample("page2_none")
        check(not crops(none, GRID) & crops(p1, GRID), "page 2's grid is not page 1's")
        g.d.write_bytes(bytes([g.d.read(EXTRA, 1)[0] | 2]), EXTRA)        # fake_b (65) learned
        st = r.cmd("moves").strip()
        learned_now = r.sample("page2_learned")
        check(st.endswith("learned 1") and not crops(learned_now, cell_rect(0, 1)) & crops(none, cell_rect(0, 1))
              and crops(learned_now, cell_rect(0, 0)) == crops(none, cell_rect(0, 0))
              and crops(learned_now, cell_rect(0, 2)) == crops(none, cell_rect(0, 2)),
              "learned, fake_b's cell (column 1, row 2) shows its icon; fake_a's and fake_c's do not change (%s)" % st)
        goto(r, (GRID_X, GRID_Y + 0xF))
        on_b = r.sample("on_fake_b")
        goto(r, (GRID_X, GRID_Y + 0x1E))
        on_c = r.sample("on_fake_c")
        check(not crops(on_b, PANEL) & crops(on_c, PANEL), "the TECH DATA panel names learned fake_b, not unlearned fake_c")
        goto(r, (GRID_X, GRID_Y + 0xF))
        before, c0 = state(r), r.counters()
        r.press("cross", 30)
        c1 = r.counters()
        check(state(r) == before and c1.get("content.moves.equip", 0) > c0.get("content.moves.equip", 0),
              "X on fake_b is refused: nothing equipped (%s)" % state(r))
        check(r.close_menu(), "the menus are closed")
        s0, _rec = save_anywhere(r)
        e = newest_entry(r.cards)
        check(e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and learned(e) == ["test fake_b"],
              "the save's record entry lists test fake_b (%s)" % learned(e))

        # A fresh launch, widescreen on: the fakes added before Continue, so the load sets fake_b again.
        r = relaunch(r, a, "moves_pages_reload", SAVE_ANYWHERE + WIDE)
        check, g = r.check, r.g
        check(r.wait_filled(), "a fresh launch filled the arena")
        r.add_fakes()
        r.f.enter()
        m = re.findall(r"loaded slot 0 .*?(\d+) learned moves \((\d+) kept\)", save_log(r))
        st = r.cmd("moves").strip()
        check(m and m[-1] == ("1", "0") and st.startswith("moves count 67 pages 2") and st.endswith("learned 1")
              and g.d.read(EXTRA, 1)[0] & 2, "Continue sets fake_b again from the record (%s; %s)" % (m, st))
        r.to_grid()
        r.press("down")
        col1 = r.wide_shot("ws_column1")
        r.press("left")
        lab = r.wide_shot("ws_label")
        r.press("cross", 30)
        lab2 = r.wide_shot("ws_label_page2")
        check(psx_page(r) == 1 and margins(lab) == margins(col1) == margins(lab2),
              "16:9: with the cursor parked on the label (pages 1 and 2) the side margins are as on column 1")
        check(r.close_menu(), "the menus are closed")

        # No fakes: one page, the key kept by the record.
        r = relaunch(r, a, "moves_pages_none", SAVE_ANYWHERE)
        check = r.check
        r.f.enter()
        m = re.findall(r"loaded slot 0 .*?(\d+) learned moves \((\d+) kept\)", save_log(r))
        st = r.cmd("moves").strip()
        check(m and m[-1] == ("0", "1") and st.startswith("moves count 58 pages 1") and st.endswith("learned 0"),
              "without the fakes: one page, fake_b kept, not set (%s; %s)" % (m, st))
        r.to_grid()
        r.press("left")
        check(r.xy() == (GRID_X, GRID_Y), "without the fakes Left from column 1 reaches no label (%s)" % (r.xy(),))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return r.finish("moves pages")


def psx_page(r):
    return struct.unpack("<H", r.g.d.read(ST_PAGE, 2))[0]


# ---- equip, evolve_clears (packs/dw.test's frost_spit) ---------------------------------------------------------------
FROST, FROST_NAME = "dw.test:move/frost_spit", "Frost Spit"
FROST_ROW = struct.pack("<ihBBBBBBBBBB", 360000, 140, 20, 1, 3, 4, 3, 90, 20, 2, 0, 0)  # move.toml's numbers, ice
FROST_XY = (GRID_X, GRID_Y + 4 * 0xF)              # page 2: the ice row, column 1 (the list's only move past 63)
EQUIP_AT = ARENA + L["CONTENT_OFF_MOVE_EQUIP"]     # three {u16 index, u8 species, u8 pad}
NAME_ROW = ARENA + L["CONTENT_OFF_MOVE_LEND_NAMES"] + 15 * 20   # a name buffer for the reference (a lend's last row)
MOVE_DATA, MOVE_NAMES = 0x8012623C, 0x80126054
TECHSET_ROW1 = (30, 67, 300, 83)                   # the Techset's slot-1 line: name, power, MP, range, status
PANEL_NUMBERS = (222, 146, 305, 211)               # TECH DATA's numbers box, the cursor on column 1
EVO_GREYMON = "dw.test:item/evo_greymon"


def pack_run(a, name, items=()):
    """packs/dw.test installed, the field entered, the partner Agumon (a frost_spit learner), the bag holding `items`
    [(key, count)] from slot 0."""
    from verify_content import AGUMON, TEST_PACK, install_packs, setup
    from verify_items import give
    cleanup = install_packs(a, {"dw.test": TEST_PACK})
    r = None
    try:
        r = MovesRun(a, name, "")
        r.cleanup = cleanup
        if not r.check(r.wait_filled(), "dw.content filled the arena"):
            raise RuntimeError("no arena")
        r.f.enter()
        if items:
            r.f.set_bag([])
        for i, (key, n) in enumerate(items):
            got = give(r, key, n)
            r.check(isinstance(got, tuple) and got[1] == i, "%s x%d given into bag slot %d (%s)" % (key, n, i, got))
        if r.g.partner_type != AGUMON:
            setup(r.g, AGUMON)
    except BaseException:                          # the game shut and the packs folder emptied before going on
        try:
            if r is not None:
                r.g.shutdown()
        finally:
            cleanup()
        raise
    return r


def pack_finish(r, label):
    try:
        return r.finish(label)
    finally:
        r.cleanup()


def teach(r, key):
    """`content move teach <key>` (test builds; made at a VBlank) -> the move's index, or None when refused."""
    at = len(r.slot_log())
    got = r.cmd("move teach " + key).strip()
    if not r.check(got.startswith("queued"), "`content move teach %s` is queued (%s)" % (key, got)):
        return None
    for _ in range(100):
        m = re.search(r"move teach %s (?:-> (\d+)|refused)\n" % re.escape(key), r.slot_log()[at:])
        if m:
            return int(m.group(1)) if m.group(1) else None
        time.sleep(0.1)
    return None


def equipped(r):
    """`content moves equipped`: dw_move_equipped's answer for slots 0-2 (read only: a void entry is not cleared)."""
    got = r.cmd("moves equipped").split()
    return [int(x) for x in got[1:4]] if got[:1] == ["equipped"] else got


def equip_raw(r):
    return [struct.unpack_from("<HB", r.g.d.read(EQUIP_AT, 12), 4 * i) for i in range(3)]


def set_moves(r, base):
    """The partner's three equipped animations (0xFF empty), its at-rest equip records cleared."""
    r.g.d.write_bytes(bytes(base) + r.g.d.read(BASE_MOVES + 3, 1), BASE_MOVES)
    r.g.d.write_bytes(bytes(16), EQUIP_AT)


def learn_stock(r, *techs):
    q = struct.unpack("<Q", r.g.d.read(LEARNED, 8))[0]
    for t in techs:
        q |= bit(t)
    r.g.d.write_bytes(struct.pack("<Q", q), LEARNED)


def turn_to(r, page, row_y):
    """From the grid, the cursor at column 1 of row_y on `page` (via the label: Left, X until the page, Right)."""
    goto(r, (GRID_X, row_y))
    r.press("left")
    for _ in range(4):
        if psx_page(r) == page:
            break
        r.press("cross", 30)
    r.press("right")
    return r.check(psx_page(r) == page and r.xy() == (GRID_X, row_y), "page %d, column 1 (page %d, %s)"
                   % (page + 1, psx_page(r), r.xy()))


def techs_of(r):
    ptype = struct.unpack("<i", r.g.d.read(PARTNER, 4))[0]
    dd = r.g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + ptype * DD_STRIDE + DD_MOVES, 16)
    return [m for m in dd if m < 0x3A and m not in (0x30, 0x39)], dd


def refused_on_frost(r, label):
    """X on frost_spit's cell (page 2) changes nothing: the stock refusal."""
    before, eq0, c0 = state(r), equip_raw(r), r.counters().get("content.moves.equip", 0)
    r.press("cross", 30)
    r.check(state(r) == before and equip_raw(r) == eq0 and equipped(r) == [0, 0, 0]
            and r.counters().get("content.moves.equip", 0) > c0,
            "%s: X on frost_spit is refused, nothing changes (%s, %s)" % (label, state(r), equip_raw(r)))


def equip(a):
    """`equip`: frost_spit taught, equipped and unequipped from page 2; its Techset line and TECH DATA panel against
    the stock code's drawing of a stock row holding its name and numbers; one budget of three slots across the pages;
    Cancel with only it equipped; refusals (not taught, a partner that cannot learn it)."""
    from verify_content import GABUMON, game_text, setup
    a.roster = False
    r = pack_run(a, "moves_equip")
    check, g = r.check, r.g
    try:
        techs, dd = techs_of(r)
        st = r.cmd("moves").strip()
        check(st.startswith("moves count 65 pages 2") and st.endswith("learned 0"),
              "frost_spit is the list's index 64, on page 2, not learned (%s)" % st)
        check(len(techs) >= 3, "Agumon's list holds three techniques (%s)" % techs)
        learn_stock(r, *techs[:3])
        # Not taught: refused.
        set_moves(r, [0x2E, 0xFF, 0xFF])
        r.to_grid()
        turn_to(r, 1, FROST_XY[1])
        cell = cell_rect(0, 4)
        untaught = r.sample("untaught")
        refused_on_frost(r, "not taught")
        check(r.close_menu(), "the menus are closed")
        # Taught: page 2 shows it learned.
        idx = teach(r, FROST)
        check(idx == 64 and r.cmd("moves").strip().endswith("learned 1"), "taught: frost_spit (64) is learned (%s)" % idx)
        r.to_grid()
        turn_to(r, 1, FROST_XY[1])
        taught = r.sample("taught")
        check(not crops(taught, cell) & crops(untaught, cell), "page 2 draws frost_spit's cell learned (its icon)")
        # X equips it into slot 1 (slot 0 holds a stock move).
        r.press("cross", 30)
        raw = equip_raw(r)
        check(equipped(r) == [0, 64, 0] and raw[1] == (64, 3) and g.d.read(BASE_MOVES, 3)[1] == 0xFF
              and g.d.read(EQUIPPED, 3)[1] == 0xFF, "X equips it: MOVE_EQUIP slot 1 = (64, Agumon), slot 1's byte "
              "0xFF (%s, %s, moves %s, equipped %s)" % (equipped(r), raw, g.d.read(BASE_MOVES, 4).hex(),
                                                          g.d.read(EQUIPPED, 4).hex()))
        pack_view = r.sample("pack_equipped")
        r.press("cross", 30)
        check(equipped(r) == [0, 0, 0] and equip_raw(r)[1] == (0, 0), "X again unequips it (%s)" % equip_raw(r))
        check(r.close_menu(), "the menus are closed")
        # The reference: stock moves holding frost_spit's row and name, drawn by the stock code (page 1).
        name = game_text(a.build, FROST_NAME)
        ref_tech, ref_cell = techs[1], 0x10       # 0x10: page 1's ice row, column 1, FROST_XY's cell
        keep = {t: (g.d.read(MOVE_DATA + 16 * t, 16), g.d.read(MOVE_NAMES + 4 * t, 4)) for t in (ref_tech, ref_cell)}
        keep_learned, keep_row = g.d.read(LEARNED, 8), g.d.read(NAME_ROW, 20)
        try:
            g.d.write_bytes(name + b"\0", NAME_ROW)
            for t in keep:
                g.d.write_bytes(FROST_ROW, MOVE_DATA + 16 * t)
                g.d.write_bytes(struct.pack("<I", NAME_ROW), MOVE_NAMES + 4 * t)
            learn_stock(r, ref_tech, ref_cell)
            set_moves(r, [0x2E, 0xFF, 0xFF])
            r.to_grid()
            goto(r, cell_of(ref_tech))
            r.press("cross", 30)
            check(g.d.read(EQUIPPED, 3)[1] == ref_tech, "reference: stock %#x equipped into slot 1" % ref_tech)
            goto(r, FROST_XY)
            ref_view = r.sample("reference")
            r.press("triangle", 60)
            check(r.close_menu(), "the menus are closed")
        finally:
            for t, (row, ptr) in keep.items():
                g.d.write_bytes(row, MOVE_DATA + 16 * t)
                g.d.write_bytes(ptr, MOVE_NAMES + 4 * t)
            g.d.write_bytes(keep_learned, LEARNED)
            g.d.write_bytes(keep_row, NAME_ROW)
        check(crops(pack_view, TECHSET_ROW1) == crops(ref_view, TECHSET_ROW1),
              "the Techset's slot-1 line shows \"Frost Spit\" and its numbers as the stock code draws them")
        check(crops(pack_view, PANEL) == crops(ref_view, PANEL) and
              crops(pack_view, PANEL_NUMBERS) == crops(ref_view, PANEL_NUMBERS),
              "TECH DATA names it and shows power 140, MP, range 3 and status as the stock code draws them")
        # One budget: frost_spit in slot 0, two stock moves from page 1, a third refused.
        set_moves(r, [0xFF, 0xFF, 0xFF])
        r.to_grid()
        turn_to(r, 1, FROST_XY[1])
        r.press("cross", 30)
        check(equipped(r) == [64, 0, 0], "frost_spit takes slot 0 (%s)" % equipped(r))
        turn_to(r, 0, GRID_Y)
        for t in techs[:2]:
            goto(r, cell_of(t))
            r.press("cross", 30)
        moves = g.d.read(BASE_MOVES, 3)
        check(moves[0] == 0xFF and moves[1] != 0xFF and moves[2] != 0xFF, "two stock moves take slots 1 and 2 (%s)"
              % moves.hex())
        goto(r, cell_of(techs[2]))
        before = state(r)
        r.press("cross", 30)
        check(state(r) == before and equipped(r) == [64, 0, 0],
              "a third stock equip is refused; slot 0 still holds frost_spit (%s, %s)" % (state(r), equipped(r)))
        # Only frost_spit equipped: Cancel leaves the grid.
        for t in techs[:2]:
            goto(r, cell_of(t))
            r.press("cross", 30)
        check(g.d.read(BASE_MOVES, 3) == b"\xff\xff\xff" and equipped(r) == [64, 0, 0],
              "the stock moves unequipped, frost_spit alone (%s)" % g.d.read(BASE_MOVES, 3).hex())
        r.press("triangle", 60)
        check(r.i8(MENU_STATE) != 6, "with only frost_spit equipped Cancel leaves the grid (MENU_STATE %d)"
              % r.i8(MENU_STATE))
        check(r.close_menu(), "the menus are closed")
        # A partner that cannot learn it (Gabumon), taught: refused.
        setup(g, GABUMON)
        set_moves(r, [0x2E, 0xFF, 0xFF])
        r.to_grid()
        turn_to(r, 1, FROST_XY[1])
        refused_on_frost(r, "Gabumon (not a learner)")
        check(r.close_menu(), "the menus are closed")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    rc = pack_finish(r, "moves equip")
    if a.base and a.out:                           # no packs: page 1 against the stock bodies
        a.port += 1
        rc |= parity(a)
    return rc


def evolve_clears(a):
    """`evolve_clears`: frost_spit equipped on Agumon, then a forced evolution into Greymon voids the at-rest record
    (Ruling M8: no hook), the move still learned; the same after the test pack's evolve item."""
    from verify_content import GREYMON, setup
    from verify_item_effects import evo_feed, evo_ready
    a.roster = False
    r = pack_run(a, "moves_evolve", [(EVO_GREYMON, 3)])
    check, g = r.check, r.g

    def equip_frost(label):
        set_moves(r, [0x2E, 0xFF, 0xFF])
        r.to_grid()
        turn_to(r, 1, FROST_XY[1])
        r.press("cross", 30)
        ok = check(equipped(r) == [0, 64, 0], "%s: frost_spit equipped in slot 1 (%s)" % (label, equipped(r)))
        check(r.close_menu(), "the menus are closed")
        return ok

    def voided(label):
        g.advance(30)
        check(equipped(r) == [0, 0, 0] and equip_raw(r) == [(0, 0)] * 3,
              "%s: dw_move_equipped answers 0 for every slot, the record cleared (%s, %s)"
              % (label, equipped(r), equip_raw(r)))
        check(r.cmd("moves").strip().endswith("learned 1") and g.d.read(EXTRA, 1)[0] & 1,
              "%s: frost_spit is still learned" % label)

    try:
        check(teach(r, FROST) == 64, "frost_spit taught")
        if equip_frost("Agumon"):
            setup(g, GREYMON)
            check(g.partner_type == GREYMON, "forced evolution into Greymon (%d)" % g.partner_type)
            voided("forced evolution")
        if evo_ready(r, 3) and equip_frost("Agumon again"):
            got = evo_feed(r, 0)
            check(got and g.partner_type == GREYMON, "evo_greymon fed: the partner is Greymon (%s, %d)"
                  % (got, g.partner_type))
            voided("item evolve")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves evolve_clears")


def relaunch(r, a, name, state_body):
    r.g.shutdown()
    a.port += 1
    r2 = MovesRun(a, name, state_body, cards=r.cards)
    r2.fails[:0] = r.fails
    return r2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=("parity", "learned_round_trip", "pages", "equip", "evolve_clears"))
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--base", help="parity (and equip's last stage, with --out): a baseline build whose move screen is "
                    "stock (build-p2-base)")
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
        if a.mode == "pages":
            return pages(a)
        if a.mode == "equip":
            return equip(a)
        if a.mode == "evolve_clears":
            return evolve_clears(a)
        return learned_round_trip(a)
    finally:
        open(state, "wb").write(keep)
        shutil.rmtree(os.path.join(HERE, "__pycache__"), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
