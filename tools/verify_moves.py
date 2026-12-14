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

Mode `tech_count` (packs/dw.test + a temp frost_two, DW_TEST_HOOKS; Ruling M4): the Evolution Guide's `techs` is the
stock count with no pack move learned and the stock count + 2 after frost_spit and frost_two are taught; with no stock
tech and 128 pack moves learned it is held at 127.

Mode `evolve_clears` (packs/dw.test, DW_TEST_HOOKS): frost_spit equipped on Agumon, then a forced evolution into
Greymon: `content moves equipped` answers 0 for every slot, the record is cleared at the next field frame, and the move
is still learned. Agumon again, equipped again, then the test pack's evo_greymon fed: the same.

    py -3.12 tools/verify_moves.py --mode equip --build <abs build-debug> --seed <cards> --port 11030 \
        [--base <abs build-p2-base> --out <scratch>]
    py -3.12 tools/verify_moves.py --mode tech_count --build <abs build-debug> --seed <cards> --port 11700
    py -3.12 tools/verify_moves.py --mode evolve_clears --build <abs build-debug> --seed <cards> --port 11040

The lend in a fight (Part 9 Phase A Task 4, content/content_move_lend.h; DW_TEST_HOOKS for the teach verb). Extra test
moves go into a temp copy of packs/dw.test written at run time (temp_pack): frost_file, whose effect is Winter Blast's
20,480 EFEDAT bytes copied from the user's disc, kit_a and kit_b (Fire Tower's and Magma Bomb's animations), and with
tester_own the tester's `moves` listing frost_file (slot 5) and frost_spit (slot 6) and a [finisher] table (Pepper
Breath's numbers and EFEDAT bytes). Nothing derived from the disc is committed.
- `fight_stock`: Agumon, frost_spit equipped in slot 0. In the fight: MOVE_NAMES[L] reads "Frost Spit", MOVE_DATA[L] is
  its row, L is no foe's equipped technique, the row's slot k holds L, slot 0 equips 0x2E + k, animPtr is inside
  MOVE_ALIAS with entry 0x2E + k playing Spit Fire's; it casts with damage events. After the win: every MOVE_DATA and
  MOVE_NAMES row 0x00-0x79 is the disc's, the arena row, animPtr and slot 0 are at rest, MOVE_EQUIP still names it,
  content.move.lend_failed is 0.
- `fight_pack`: the tester casts frost_spit and frost_file from its own slots (6, 5): animPtr unchanged; its finisher is
  lent at slot 7 past the holes; frost_file's EFE slot holds its file's bytes with +0x30 = 0x100 + L.
- `same_species`: the partner made the battle room's wild species (Rockmon or Vermilimon, through the Expanded Roster;
  a fight with neither is fled and the partner remade), with a move it learns (pick_move: content_check's learners):
  one L, only the partner's animPtr repointed, the same-species foe keeps its table and slots.
- `full_row`: Digitamamon (a full list): slot 15 borrowed, its byte back after; the next fight's stock moves hit.
- `full_kit`: the tester with frost_file, frost_spit and kit_a and its [finisher]: four lends, both restores clean.
- `exits`: a flee, then a loss: each exit restores as a win does.
- `cup`: verify_cups.py's Grade D cup (its a.hooks) with frost_spit beside two stock moves, then a pack-only loadout: a
  lent move casts with damage in round one, every round's intro starts by itself, the rows are at rest after.
- `savestate_nopack`: a mid-fight state whose block is another pack set's (the stored hash zeroed: the framework
  refuses a slot saved under another pack set, so this is dw.content's refill backstop), loaded: the fight plays on
  with its lend; won, the rows, the row byte and animPtr are at rest.
- `bad_effect`: frost_file's effect file cut to 40 bytes after it is equipped (the pack loaded whole): in the fight its
  slot stays 0xFF with no record, content.move.lend_failed is 1, the log names the effect; frost_spit beside it is lent.
- `past_kept` (final review I1): the tester lists kit_b at moves[8], past its model's 8 animations (the finisher kept
  last at moves[7]), so its slot is dropped and reads 0xFF: kit_b has no own slot, and the lend aliases Magma Bomb's
  animation into slot 8 instead of playing 0x2E + 8 past the model's table; it casts and hits, and all restores.

    py -3.12 tools/verify_moves.py --mode fight_stock --build <abs build-debug> --seed <cards> --port 11100
    (fight_pack 11110, same_species 11120, full_row 11130, full_kit 11140, exits 11150, cup 11160,
     savestate_nopack 11170, bad_effect 11180, past_kept 11190)

Enemies (Part 9 Phase B Task 1; a map character's `moves`, lent per fighter, content_move_lend.h LendSource). Each
mode writes a temp pack: maps/foe on AFAC2's built pair, record 0 stock Agumon with `moves`, records 1-4 Koromon, talk 5
`fight foe`, reached by MAYO03's door row; the moves are temp_pack's.
- `enemy_casts`: the foe has frost_spit alone (`learn = [0, 0, 0]`): CHAR_EQUIP holds it under the row's id; in the
  fight one record (fighter 1, slot 0), the foe aliased, and frost_spit cast with damage events against the partner;
  after the win every row at rest, CHAR_EQUIP unchanged, content.move.lend_failed 0. Then stock GCAN05's Agumon
  (NPC slot 0, CHAR_EQUIP's record 0 under another id), its slot 0 emptied, is fought: no lend, the slot stays
  empty and it casts only its stock moves.
- `enemy_same_species`: the partner Agumon equips frost_spit, the foe Agumon kit_a: two records, one alias row, each
  fighter's slots name only its own move, both cast with damage events; all at rest after.

    py -3.12 tools/verify_moves.py --mode enemy_casts --build <abs build-debug> --seed <cards> --port 11300
    (enemy_same_species 11310)

Battle learning (Part 9 Phase B Task 2; dw_moves.cpp's battleMoveLearning replacement, MOVE_FOUGHT). foe_pack plus four
moves of Spit Fire's animation (learn_extra): learn_fire (fire) and learn_ice (ice) with learn = [100, 100, 100],
learn_one [1, 1, 1], learn_zero [0, 0, 0]. Each fight sets the foe's CHAR_EQUIP slot to its move, the foe casts it,
the end box's text is read from BTL_END_BOX_TEXTBUFFER.
- `learn_battle` (gameplay odds guaranteed): Agumon wins against learn_fire, whose L is a stock move the stock body
  would teach (the partner's row holds it, its special is the partner's, unlearned, limit 1): learn_fire is learned,
  the box has its line, the stock bits 0-63 are unchanged, MOVE_FOUGHT is empty.
- `learn_refused`: nothing learned, no line: a loss (MOVE_FOUGHT keeps the entry until the next start), learn_zero,
  learn_ice (no special of Agumon's), Gabumon (no learner), learn_fire already known.
- `learn_gameplay`: guaranteed, learn_one is learned; a launch at normal odds: a stock fight's learning declines
  (content.move.learn_declined).
- `learn_savestate_nopack` (Ruling B): savestate_nopack's refill backstop mid-fight, then the foe's record names a move
  index no move holds: won, the rows at rest, the stock L not learned, nothing learned, no ERROR.
- `learn_savestate_pose`: the same backstop in the victory pose (MOVE_FOUGHT filled, the end box not yet made): the
  refill keeps MOVE_FOUGHT as {L, 0xFFFF}; neither stock L nor the pack move is learned, no ERROR.

    py -3.12 tools/verify_moves.py --mode learn_battle --build <abs build-debug> --seed <cards> --port 11400
    (learn_refused 11410, learn_gameplay 11420 and 11421, learn_savestate_nopack 11430, learn_savestate_pose 11490)

Saves (Part 9 Phase A Task 5, content_saves.cpp; the record's moves_equipped, format 8). Each mode makes its own save:
packs/dw.test, Agumon with frost_spit equipped in slot 1 (stock moves in 0 and 2), Save Anywhere; the card's slot 1 is
0xFF, the entry has moves_equipped = ["1 dw.test frost_spit"] and moves_learned names it.
- `save_equipped`: relaunched and Continued, frost_spit is equipped again and is lent and casts in a fight.
- `stock_load`: the card on the stock game (dw.core off, no packs): it loads, slot 1 empty, slots 0 and 2 cast.
- `pack_only`: frost_spit and kit_a in slots 0 and 1, slot 2 empty: the card's slot 0 holds Agumon's first learned
  regular stock move (Ruling M9); with the pack both come back; with no packs slot 0 is that move and a Grade D cup
  plays with no input.
- `missing_pack`: no packs, Continue is not refused and slot 1 is empty; saved again the line is carried; the pack
  back, frost_spit is equipped again. No packs again with a stock move equipped into slot 1: the line is no longer
  carried, and with the pack back slot 1 keeps the stock move (Ruling M8).
- `save_slot1`: frost_spit alone in slot 1: the card's slot 1 holds the fill (the lowest slot with a pack line); with
  the pack FF, frost_spit, FF; with no packs FF, the fill, FF, and it fights. No packs again with a stock move put in
  slot 0 beside the fill, saved: the line is carried, and with the pack back frost_spit is in slot 1 again.
- `pack_dropped`: the tester with frost_spit alone, reloaded with frost_spit narrowed to Agumon's learners: the line is
  dropped and slot 0 holds the fill against the tester's row (put() wrote the record's 0xFF over the card's).

    py -3.12 tools/verify_moves.py --mode save_equipped --build <abs build-debug> --seed <cards> --port 11200
    (stock_load 11210, pack_only 11220, missing_pack 11230, save_slot1 11240, pack_dropped 11250)

dw.moves, the port's own moves (Part 9 Phase C Task 2; tools/gen_moves.py), turned on by mods/state.toml
(`PKG("dw.moves", "moves")`, no map feature), no packs installed:
- `dwmoves_cast`: all 12 moves, a launch per partner (CAST_GROUPS, each checked against content_check's learners
  lines): taught, equipped, cast in a field fight with damage events on the foe, the fight won, all at rest.
- `dwmoves_off`: ember_volley in slot 1 beside two stock moves and a Meteor Disk in the bag, saved; dw.moves off,
  Continue plays and saves again with the record's lines kept; dw.moves on, it is learned and equipped again and the
  disk is back in the bag.
- `factory_learn` (Phase C Task 3; the factory on, so dw.moves by its requirement; learning odds guaranteed): AFAC2's
  first Guardromon pair, both lent Arc Cannon in slot 3 with one L, cast with damage events; won, Andromon (mech) learns
  it with its end-box line. A second launch: Devimon (no mech special) wins the same fight and learns nothing.

    py -3.12 tools/verify_moves.py --mode dwmoves_cast --build <abs build-debug> --seed <cards> --port 11500
    (dwmoves_off 11520, factory_learn 11540; each mode moves to the next port per relaunch)
"""
import argparse
import os
import re
import shutil
import struct
import sys
import tempfile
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


def pack_run(a, name, items=(), pack=None, state=""):
    """packs/dw.test (or `pack`, a folder installed as dw.test) installed, the field entered, the partner Agumon (a
    frost_spit learner), the bag holding `items` [(key, count)] from slot 0. state: the mods/state.toml body."""
    from verify_content import AGUMON, TEST_PACK, install_packs, setup
    from verify_items import give
    cleanup = install_packs(a, {"dw.test": pack or TEST_PACK})
    r = None
    try:
        r = MovesRun(a, name, state)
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
    log = ""
    for _ in range(300):
        log = r.slot_log()[at:]
        m = re.search(r"move teach %s (?:-> (\d+)|refused)\n" % re.escape(key), log)
        if m and m.group(1):
            return int(m.group(1))
        if m:
            break
        time.sleep(0.1)
    print("teach %s: refused or no result in 30 s; slot log since: %r" % (key, log[-300:]), flush=True)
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


def tech_count(a):
    """`tech_count` (Ruling M4): the Evolution Guide's `techs` (dw_evo_model, the native choosers' count) is the stock
    count of bits 0-63 with no pack move learned, and that count + 2 after two pack moves are taught (frost_spit and a
    second ice move, frost_two, written into a temp copy of packs/dw.test at run time)."""
    from verify_content import TEST_PACK
    from verify_evoguide import guide, wait_fresh_model
    tmp = tempfile.mkdtemp(prefix="dw_tech_count_")
    dst = os.path.join(tmp, "dw.test")
    shutil.copytree(TEST_PACK, dst, ignore=lambda d, names: [n for n in names if n != "screen"]
                    if os.path.basename(d) == "maps" else [])
    os.makedirs(os.path.join(dst, "moves", "frost_two"))
    with open(os.path.join(dst, "moves", "frost_two", "move.toml"), "w", newline="\n") as fh:
        fh.write(move_toml("Frost Two", "ice", "spit_fire"))
    r = pack_run(a, "moves_tech_count", pack=dst, state='[[feature]]\npackage_id = "dw.evoguide"\nid = "evoguide"\n'
                 'enabled = true\n')
    check, g = r.check, r.g
    try:
        stock = bin(struct.unpack("<Q", g.d.read(LEARNED, 8))[0]).count("1")
        guide(g, "open")
        t0 = wait_fresh_model(g)["techs"]
        check(t0 == stock, "no pack move learned: techs %d is the stock count %d" % (t0, stock))
        for key in (FROST, "dw.test:move/frost_two"):
            check(teach(r, key) is not None, "%s taught" % key)
        t2 = wait_fresh_model(g)["techs"]
        check(t2 == stock + 2, "two pack moves learned: techs %d is the stock count + 2 (%d)" % (t2, stock + 2))
        check(bin(struct.unpack("<Q", g.d.read(LEARNED, 8))[0]).count("1") == stock, "bits 0-63 are unchanged")
        # no stock tech and 128 learned pack moves: held at 127, as the guest's int8_t count is (ov_mastered)
        g.d.write_bytes(bytes(8), LEARNED)
        g.d.write_bytes(b"\xff" * 16, EXTRA)
        t128 = wait_fresh_model(g)["techs"]
        check(t128 == 127, "0 stock + 128 pack moves learned: techs %d is held at 127" % t128)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return pack_finish(r, "moves tech_count")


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


# ---- the lend in a fight (Part 9 Phase A Task 4; content/content_move_lend.h) --------------------------------------
LEND_AT = ARENA + L["CONTENT_OFF_MOVE_LEND"]       # row 0 {u8 count}; rows 1-16 the records
ALIAS_AT = ARENA + L["CONTENT_OFF_MOVE_ALIAS"]
ALIAS_END = ALIAS_AT + L["CONTENT_ROWS_MOVE_ALIAS"] * L["CONTENT_STRIDE_MOVE_ALIAS"]
FIN_LEND_AT = ARENA + L["CONTENT_OFF_FINISHER_LEND"]   # 4 records {id, type, multiplier, flags}
ENT_ANIM, ENT_MOVES = 8, 0x44                       # Entity.animPtr; DigimonEntity stats.base.moves[4]
OPPONENT = 0x801350E8                               # a tournament match's foe entity (verify_cups)
AGUMON_ANIM_MOVES = {"fire_tower": 0, "magma_bomb": 4}  # kit_a, kit_b: Agumon plays these from its own list
_DISC = []


def the_disc():
    if not _DISC:
        from dw_tables import DEFAULT_BIN, Disc
        _DISC.append(Disc(DEFAULT_BIN))
    return _DISC[0]


def u32(b, at=0):
    return struct.unpack_from("<I", b, at)[0]


def records(g):
    """The live lend records: [(L, species, k, old byte, move index, fighter, equip slot, own animPtr, entity)]."""
    n = g.d.read(LEND_AT, 1)[0]
    return [struct.unpack_from("<BBBBHBBII", g.d.read(LEND_AT + 16 * i, 16)) for i in range(1, n + 1)]


def arena_row(g, t):
    return g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + t * DD_STRIDE + DD_MOVES, 16)


def snapshot(g):
    """What a fight's exit must give back: the move rows and names, the partner's arena row, animPtr and slots."""
    t = g.partner_type
    return dict(t=t, data=g.d.read(MOVE_DATA, 122 * 16), names=g.d.read(MOVE_NAMES, 122 * 4), row=arena_row(g, t),
                anim=u32(g.d.read(PARTNER + ENT_ANIM, 4)), moves=g.d.read(BASE_MOVES, 4))


def toml_row(element):
    """move_toml's 16 MOVE_DATA bytes: distance, power, mp, iframes, range, element (fire 0, ice 4), status, accuracy,
    status chance, flags."""
    return struct.pack("<ihBBBBBBBBBB", 360000, 140, 20, 1, 3, {"fire": 0, "ice": 4}[element], 0, 90, 0, 2, 0, 0)


def move_toml(name, element, anim, effect=None):
    return ('format = 1\nname = "%s"\nelement = "%s"\nanimation = "stock:move/%s"\n%s\n[numbers]\ndistance = 360000\n'
            'power = 140\nmp = 20\niframes = 1\nrange = 3\nstatus = 0\naccuracy = 90\nstatus_chance = 0\nflags = 2\n'
            % (name, element, anim, 'effect = "%s"\n' % effect if effect else ""))


def temp_pack(tmp, tester_own=False, extra=(), past_kept=False):
    """packs/dw.test copied (maps/screen only, as install_packs copies it) into tmp/dw.test, plus moves frost_file
    (effect: winter_blast.efe, Winter Blast's 20,480 EFEDAT bytes from the user's disc), kit_a (Fire Tower's animation),
    kit_b (Magma Bomb's) and extra [(folder, move.toml text)]. tester_own: the tester's `moves` list frost_file (slot 5)
    and frost_spit (slot 6) by key, and its finisher is a [finisher] table (Pepper Breath's numbers and EFEDAT bytes);
    past_kept: then stock move 1 and kit_b after them (moves[7] and [8], past the model's 8 animations).
    Nothing here is committed. -> the folder."""
    from verify_content import TEST_PACK
    dst = os.path.join(tmp, "dw.test")
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(TEST_PACK, dst, ignore=lambda d, names: [n for n in names if n != "screen"]
                    if os.path.basename(d) == "maps" else [])
    efedat = the_disc().read("EFEDAT.EFE")
    entry = lambda m: efedat[m * 0x5000:(m + 1) * 0x5000]
    moves = [("frost_file", move_toml("Frost File", "ice", "spit_fire", "winter_blast.efe")),
             ("kit_a", move_toml("Kit Tower", "fire", "fire_tower")),
             ("kit_b", move_toml("Kit Bomb", "fire", "magma_bomb"))] + list(extra)
    for folder, text in moves:
        os.makedirs(os.path.join(dst, "moves", folder))
        with open(os.path.join(dst, "moves", folder, "move.toml"), "w", newline="\n") as fh:
            fh.write(text)
    with open(os.path.join(dst, "moves", "frost_file", "winter_blast.efe"), "wb") as fh:
        fh.write(entry(18))
    if tester_own:
        path = os.path.join(dst, "digimon", "tester", "digimon.toml")
        text = open(path, encoding="utf-8").read()
        text, n = re.subn(r"(?m)^moves = \[2, 0, 4, 5, 3, 43, 41\]$",
                          'moves = [2, 0, 4, 5, 3, "dw.test:move/frost_file", "dw.test:move/frost_spit"%s]'
                          % (', 1, "dw.test:move/kit_b"' if past_kept else ""), text)
        text, m = re.subn(r"(?m)^finisher = 59\n", "", text)
        assert n == 1 and m == 1, "the tester's moves and finisher lines moved"
        r = the_disc().ex(MOVE_DATA + 16 * 59, 16)
        text += ('\n[finisher]\neffect = "finisher.efe"\nname = "Test Breath"\ntwo_hit = false\n'
                 'stand_in = "stock:move/pepper_breath"\n\n[finisher.numbers]\ndistance = %d\npower = %d\nmp = %d\n'
                 "iframes = %d\nrange = %d\nspecial = %d\nstatus = %d\naccuracy = %d\nstatus_chance = %d\nflags = %d\n"
                 "multiplier = 0\n" % (*struct.unpack_from("<ih", r), *r[6:14]))
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        with open(os.path.join(dst, "digimon", "tester", "finisher.efe"), "wb") as fh:
            fh.write(entry(59))
    return dst


def stock_names(build):
    """content_check stock-keys: (move names by id, Digimon names by id)."""
    import subprocess
    out = subprocess.run([os.path.join(build, "content_check.exe"), "stock-keys"], capture_output=True,
                         text=True).stdout
    return re.findall(r"stock:move/(\w+)", out), re.findall(r"stock:digimon/(\w+)", out)


def pick_move(a, tmp, species):
    """A move a species can learn by the learner rule's second branch: one candidate per regular stock move in its row
    (Counter out), each playing that move's animation and effect; the first whose learners (content_check check
    --disc) name the species. -> (stock move name, its id) or None."""
    import subprocess
    moves, digimon = stock_names(a.build)
    row = list(the_disc().ex(0x8012CEB4 + species * DD_STRIDE + DD_MOVES, 16))
    cands = [m for m in row if m < 0x3A and m != 0x2D]
    pack = os.path.join(tmp, "pick", "dw.pick")
    shutil.rmtree(os.path.dirname(pack), ignore_errors=True)
    for m in cands:
        os.makedirs(os.path.join(pack, "moves", "m%d" % m))
        with open(os.path.join(pack, "moves", "m%d" % m, "move.toml"), "w", newline="\n") as fh:
            fh.write(move_toml("Pick %d" % m, "fire", moves[m]))
    with open(os.path.join(pack, "pack.toml"), "w", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.pick"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    out = subprocess.run([os.path.join(a.build, "content_check.exe"), "check", os.path.dirname(pack), "--disc",
                          os.path.join(ROOT, "disc", "Digimon World (USA).bin")], capture_output=True, text=True)
    text = out.stdout + out.stderr
    for m in cands:
        line = re.search(r"(?m)^learners: dw\.pick:move/m%d: (.*)$" % m, text)
        if line and "stock:digimon/%s" % digimon[species] in line.group(1).split(", "):
            return moves[m], m
    print("pick_move: no candidate for %d (%s): %s" % (species, digimon[species], text[-600:]), flush=True)
    return None


def equip_pack(r, equip, fin_anim=None):
    """equip {slot 0-2: key}: each taught (`content move teach`) and equipped at rest as page 2's equip leaves it
    (MOVE_EQUIP {index, species}, the slot's byte 0xFF); the other slots empty unless `stock` names their animation.
    fin_anim: moves[3] (None keeps it). -> {slot: index}."""
    g = r.g
    idx = {}
    for s, key in sorted(equip.items()):
        if isinstance(key, int):
            continue
        idx[s] = teach(r, key)
        r.check(bool(idx[s]), "%s taught (index %s)" % (key, idx[s]))
    base = [equip[s] if isinstance(equip.get(s), int) else 0xFF for s in range(3)]
    set_moves(r, base)
    if fin_anim is not None:
        g.d.write_bytes(bytes([fin_anim]), BASE_MOVES + 3)
    for s, i in idx.items():
        g.d.write_bytes(struct.pack("<HBB", i or 0, g.partner_type, 0), EQUIP_AT + 4 * s)
    r.check(equipped(r) == [idx.get(s, 0) or 0 for s in range(3)], "equipped at rest: %s (%s)" % (equipped(r), idx))
    return idx


def battle_with(r, equip, fin_anim=None, then=None, start=None):
    """equip_pack, then() if given, the partner's HP and MP full, then start() (default verify_content.Run.battle).
    -> (started, the at-rest snapshot, {slot: index}, counters before)."""
    g = r.g
    idx = equip_pack(r, equip, fin_anim)
    if then:
        then()
    g.d.write_bytes(bytes([3]), PARTNER + 0x7C)                     # lives: a loss must not end the line
    g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), 0x801557E0)
    g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), 0x801557F0)
    rest, c0 = snapshot(g), r.counters()
    ok = r.check((start or r.battle)(), "a battle starts (partner %d)" % g.partner_type)
    return ok, rest, idx, c0


def foes(g):
    """The fight's fighters after the partner: [(entity, type)] (ENTITY_TABLE[entityIds[i]], i = 1..ENEMY_COUNT)."""
    from finisher_verify_common import COMBAT_DATA_PTR, ENTITY_IDS
    from verify_content import ENTITY_TABLE
    n = struct.unpack("<h", g.d.read(0x80134D6C, 2))[0]
    cd = u32(g.d.read(COMBAT_DATA_PTR, 4))
    out = []
    for i in g.d.read(cd + ENTITY_IDS, 4)[1:n + 1]:
        p = u32(g.d.read(ENTITY_TABLE + 4 * i, 4))
        out.append((p, struct.unpack("<i", g.d.read(p, 4))[0]))
    return out


def check_lent(r, label, rest, idx, names, alias):
    """In a running fight: each equipped pack move's record, row, name, slot and animation. names {slot: (name, row
    bytes)}; alias {slot: the source slot of its animation, or None (its own slot)}. -> {slot: (L, k)}."""
    g, check = r.g, r.check
    recs = {rec[6]: rec for rec in records(g)}
    t = rest["t"]
    out = {}
    ptr = u32(g.d.read(PARTNER + ENT_ANIM, 4))
    held = set()
    for p, ft in foes(g):
        row = arena_row(g, ft)
        held |= {row[x - 0x2E] for x in g.d.read(p + ENT_MOVES, 4) if 0x2E <= x < 0x3E and row[x - 0x2E] != 0xFF}
    for s, i in sorted(idx.items()):
        rec = recs.get(s)
        if not check(rec is not None and rec[4] == i and rec[1] == t and rec[5] == 0,
                     "%s: slot %d's move %d has a record for the partner (%s)" % (label, s, i, rec)):
            continue
        Lid, _t, k, old = rec[:4]
        name, want = names[s]
        data = g.d.read(MOVE_DATA + 16 * Lid, 16)
        p = u32(g.d.read(MOVE_NAMES + 4 * Lid, 4))
        got = g.d.read(p, 20).split(b"\0")[0] if 0x80000000 <= p < 0xA0000000 else b"?"
        check(got == name, "%s: MOVE_NAMES[%#x] reads %r (%r)" % (label, Lid, name, got))
        check(data == want, "%s: MOVE_DATA[%#x] is its 16 bytes (%s)" % (label, Lid, data.hex()))
        check(Lid < 0x3A and Lid not in held, "%s: L %#x is no foe's equipped technique (%s)" % (label, Lid,
                                                                                      sorted(held)))
        check(arena_row(g, t)[k] == Lid, "%s: the row's slot %d holds L (%s)" % (label, k, arena_row(g, t).hex()))
        check(g.d.read(BASE_MOVES + s, 1)[0] == 0x2E + k, "%s: slot %d equips animation %#x" % (label, s, 0x2E + k))
        src = alias.get(s)
        e_new = (u32(g.d.read(ptr + 4 * (0x2E + k), 4)) + ptr - rest["anim"]) & 0xFFFFFFFF   # in the model's terms
        if src is None and not any(v is not None for v in alias.values()):
            check(ptr == rest["anim"], "%s: slot %d plays its own slot: animPtr unchanged (%08X)" % (label, s, ptr))
        elif src is None:                     # another slot's alias: the copy keeps this slot's own entry
            check(e_new == u32(g.d.read(rest["anim"] + 4 * (0x2E + k), 4)),
                  "%s: slot %d plays its own slot: entry %#x of the alias copy %08X is the model's" % (label, s,
                                                                                               0x2E + k, ptr))
        else:
            e_src = u32(g.d.read(rest["anim"] + 4 * (0x2E + src), 4))
            check(ALIAS_AT <= ptr < ALIAS_END and e_new == e_src,
                  "%s: animPtr %08X is inside MOVE_ALIAS, entry %#x plays slot %d's animation" % (label, ptr, 0x2E + k,
                                                                                            src))
        out[s] = (Lid, k)
    return out


def at_rest(r, label, rest, slots, equips_kept=True):
    """After a fight: every MOVE_DATA / MOVE_NAMES row 0x00-0x79 the disc's, the partner's arena row, animPtr and
    pack slots as at rest, the records clear, MOVE_EQUIP still live (equips_kept False: cleared, as a refill from
    another pack set leaves it), no lend failed."""
    g, check, d = r.g, r.check, the_disc()
    data, names = g.d.read(MOVE_DATA, 122 * 16), g.d.read(MOVE_NAMES, 122 * 4)
    pd, pn = d.ex(MOVE_DATA, 122 * 16), d.ex(MOVE_NAMES, 122 * 4)
    bad = [m for m in range(122) if data[16 * m:16 * m + 16] != pd[16 * m:16 * m + 16] or
           names[4 * m:4 * m + 4] != pn[4 * m:4 * m + 4]]
    check(not bad, "%s: every MOVE_DATA and MOVE_NAMES row 0x00-0x79 is the disc's (differing %s)"
          % (label, [hex(m) for m in bad]))
    check(arena_row(g, rest["t"]) == rest["row"], "%s: the arena row is at rest (%s, at rest %s)"
          % (label, arena_row(g, rest["t"]).hex(), rest["row"].hex()))
    ptr = u32(g.d.read(PARTNER + ENT_ANIM, 4))
    check(ptr == rest["anim"], "%s: animPtr is the model's (%08X, at rest %08X)" % (label, ptr, rest["anim"]))
    mv = g.d.read(BASE_MOVES, 4)
    check(all(mv[s] == 0xFF for s in slots), "%s: the pack slots %s are 0xFF (%s)" % (label, sorted(slots), mv.hex()))
    check(g.d.read(LEND_AT, 1)[0] == 0 and not any(g.d.read(LEND_AT, 16 * 17)),
          "%s: the lend records are clear" % label)
    live = equipped(r)
    if equips_kept:
        check(all(live[s] == i for s, i in slots.items()), "%s: MOVE_EQUIP still names them (%s, %s)"
              % (label, live, slots))
    else:
        check(live == [0, 0, 0], "%s: MOVE_EQUIP is clear: the refill dropped the other set's equips (%s)" % (label, live))
    check(r.counters().get("content.move.lend_failed", 0) == 0, "%s: content.move.lend_failed is 0" % label)


def win_out(r, label):
    """Every foe to 1 HP until the battle is over and the Tamer is free (Fin.control)."""
    from finisher_verify_common import Fin
    fin = Fin(r, r.a, {}, the_disc(), r.g.partner_type)
    return fin.control(label, hold=fin.win)


def cast_and_hit(r, label, v, anims):
    """land_moves with the lend's slots left as they are: each animation cast, with damage events."""
    from verify_content import land_moves
    seen, hits = land_moves(r, v, anims, equip=False, timeout=240)
    print("MEASURE %s: casts %s, damage events %s" % (label, seen, hits), flush=True)
    for x in anims:
        r.check(seen.get(x, 0) >= 1 and hits.get(x, 0) >= 1, "%s: animation %#x cast with damage events (%d casts, "
                "%d events)" % (label, x, seen.get(x, 0), hits.get(x, 0)))


def fight_stock(a):
    """`fight_stock`: Agumon, frost_spit taught and equipped in slot 0: lent for the fight with an alias of Spit Fire's
    animation; it casts and hits; after the fight everything is at rest."""
    from verify_content import game_text
    a.roster = False
    r = pack_run(a, "moves_fight_stock")
    try:
        ok, rest, idx, c0 = battle_with(r, {0: FROST})
        if ok:
            lent = check_lent(r, "in the fight", rest, idx, {0: (game_text(a.build, FROST_NAME), FROST_ROW)},
                              {0: list(rest["row"]).index(2)})
            if 0 in lent:
                cast_and_hit(r, "frost_spit", rest["t"], [0x2E + lent[0][1]])
            win_out(r, "won")
            at_rest(r, "after the fight", rest, idx)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves fight_stock")


def served_effect(r, label, Lid, want):
    """The EFE model slot of 0x100 + L holds the served bytes: want's header, +0x30 = 0x100 + L, and its body nearer
    want than the stock slot L's file (the setup rewrites parts in place: finisher_verify_common.Fin.effects)."""
    from finisher_verify_common import EFE, MODEL_SIZE, UNKNOWN_MODEL
    g = r.g
    comps = {u32(g.d.read(UNKNOWN_MODEL + MODEL_SIZE * i, 4)): u32(g.d.read(UNKNOWN_MODEL + MODEL_SIZE * i + 12, 4))
             for i in range(16)}
    buf = comps.get(0x100 + Lid)
    if not r.check(buf is not None, "%s: an EFE model slot holds 0x%X" % (label, 0x100 + Lid)):
        return
    mem, stock = g.d.read(buf, EFE), the_disc().read("EFEDAT.EFE")[Lid * EFE:(Lid + 1) * EFE]
    end = min(EFE, 0x34 + struct.unpack_from("<i", want, 0x18)[0])
    near = sum(mem[i] == want[i] for i in range(0x34, end)), sum(mem[i] == stock[i] for i in range(0x34, end))
    r.check(mem[:0x30] == want[:0x30] and u32(mem, 0x30) == 0x100 + Lid and near[0] > near[1],
            "%s: slot 0x%X holds the file's bytes, +0x30 = 0x%X, body %d bytes equal to the file's (%d to stock %#x's)"
            % (label, 0x100 + Lid, u32(mem, 0x30), near[0], near[1], Lid))


def tester_run(a, name, tmp, **kw):
    """temp_pack with tester_own (and kw) installed, the tester bound and made the partner. -> (run, value)."""
    from verify_content import TESTER, bind, setup
    r = pack_run(a, name, pack=temp_pack(tmp, tester_own=True, **kw))
    try:
        v = bind(r, [TESTER]).get(TESTER)
        if not r.check(isinstance(v, int), "the tester is bound (%s)" % v):
            raise RuntimeError("no tester")
        setup(r.g, v)
    except Exception as e:                    # never leave the game running
        r.check(False, "the tester is the partner (%r)" % (e,))
        pack_finish(r, name)
        raise SystemExit(1)
    return r, v


def fin_record(g, v):
    b = g.d.read(FIN_LEND_AT, 16)
    return [tuple(b[4 * i:4 * i + 4]) for i in range(4) if b[4 * i] and b[4 * i + 1] == v]


def fight_pack(a):
    """`fight_pack`: the tester (its `moves` list frost_file in slot 5 and frost_spit in slot 6, its finisher a
    [finisher] table) casts both from its own slots: no alias, animPtr unchanged; its finisher is still lent (the
    finisher byte after the holes, Task 2's finisher_byte); frost_file's served effect is its file's bytes."""
    from verify_content import game_text
    a.roster = False
    tmp = os.path.join(a.build, "verify_content", "moves_fight_pack_tmp")
    r, v = tester_run(a, "moves_fight_pack", tmp)
    try:
        ok, rest, idx, c0 = battle_with(r, {0: FROST, 1: "dw.test:move/frost_file"})
        if ok:
            frow = FROST_ROW
            lent = check_lent(r, "in the fight", rest, idx, {0: (game_text(a.build, FROST_NAME), frow),
                                                             1: (game_text(a.build, "Frost File"), toml_row("ice"))},
                              {0: None, 1: None})
            r.check(lent.get(0, (0, 0))[1] == 6 and lent.get(1, (0, 0))[1] == 5,
                    "each plays its own slot: frost_spit 6, frost_file 5 (%s)" % lent)
            fr = fin_record(r.g, v)
            row = arena_row(r.g, v)
            r.check(len(fr) == 1 and 0x3A <= fr[0][0] <= 0x6F and row[7] == fr[0][0],
                    "the tester's finisher is lent after the pack slots' holes: record %s, slot 7 = %#x" % (fr, row[7]))
            if 1 in lent:
                served_effect(r, "frost_file", lent[1][0], the_disc().read("EFEDAT.EFE")[18 * 0x5000:19 * 0x5000])
            if lent:
                cast_and_hit(r, "own slots", v, sorted(0x2E + k for _L, k in lent.values()))
            win_out(r, "won")
            at_rest(r, "after the fight", rest, idx)
            r.check(not fin_record(r.g, v) and arena_row(r.g, v)[7] == 59, "the finisher is at rest too (slot 7 %d)"
                    % arena_row(r.g, v)[7])
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves fight_pack")


def species_run(a, name, kinds, tmp):
    """A temp pack with, per species in kinds, a move it learns by the second branch (pick_move: dw.test:move/pick_<t>),
    the partner forced to kinds[0] (an enemy-only species through the Expanded Roster).
    -> (run, {species: (move key, its name, its row bytes, the animation's stock id)})."""
    from verify_content import setup
    picks, extra = {}, []
    for t in kinds:
        got = pick_move(a, tmp, t)
        if got is None:
            raise SystemExit("no move for species %d" % t)
        extra.append(("pick_%d" % t, move_toml("Pick %d" % t, "fire", got[0])))
        picks[t] = ("dw.test:move/pick_%d" % t, "Pick %d" % t, toml_row("fire"), got[1])
    a.roster = any(t > 65 for t in kinds)
    r = pack_run(a, name, pack=temp_pack(tmp, extra=extra))
    try:
        setup(r.g, kinds[0])
    except Exception as e:                    # never leave the game running
        r.check(False, "the partner is made species %d (%r)" % (kinds[0], e))
        pack_finish(r, name)
        raise SystemExit(1)
    return r, picks


ROOM_KINDS = (108, 88)                        # BATTLE_ROOM's wild Rockmon and Vermilimon (a run meets either)


def same_species(a):
    """`same_species`: the partner made the wild species it meets (Expanded Roster: both are enemy-only), a move it
    learns equipped: one L for the shared row, only the partner's animPtr repointed, the same-species foe keeps its
    slots and table. A fight with no foe of its species is fled and the partner remade the foe's species."""
    from finisher_verify_common import Fin
    from verify_content import game_text, setup
    a.roster = False
    tmp = os.path.join(a.build, "verify_content", "moves_same_species_tmp")
    r, picks = species_run(a, "moves_same_species", ROOM_KINDS, tmp)
    g = r.g
    try:
        for attempt in range(4):
            key, name, row, m = picks[g.partner_type]
            ok, rest, idx, c0 = battle_with(r, {0: key})
            if not ok:
                break
            kinds = [t for _p, t in foes(g)]
            same = [(p, t) for p, t in foes(g) if t == rest["t"]]
            if not same and attempt < 3 and kinds and kinds[0] in picks:
                print("same_species: met %s as %d; fled, remade %d" % (kinds, rest["t"], kinds[0]), flush=True)
                fin = Fin(r, a, {}, the_disc(), g.partner_type)
                fin.flee("flee")
                fin.control("fled")
                at_rest(r, "after the flight", rest, idx)
                setup(g, kinds[0])
                continue
            r.check(bool(same), "a foe of the partner's species %d is in the fight (%s)" % (rest["t"], kinds))
            before = {p: (u32(g.d.read(p + ENT_ANIM, 4)), g.d.read(p + ENT_MOVES, 4)) for p, _t in same}
            lent = check_lent(r, "in the fight", rest, idx, {0: (game_text(a.build, name), row)},
                              {0: list(rest["row"]).index(m)})
            r.check(len(records(g)) == 1, "one L for the species row (%s)" % records(g))
            for p, _t in same:
                anim = u32(g.d.read(p + ENT_ANIM, 4))
                r.check(not ALIAS_AT <= anim < ALIAS_END, "the same-species foe's animPtr %08X is its own" % anim)
            if 0 in lent:
                cast_and_hit(r, "the pick", rest["t"], [0x2E + lent[0][1]])
            for p, _t in same:
                r.check((u32(g.d.read(p + ENT_ANIM, 4)), g.d.read(p + ENT_MOVES, 4)) == before[p],
                        "the same-species foe kept its animPtr and its stock slots through the fight")
            win_out(r, "won")
            at_rest(r, "after the fight", rest, idx)
            break
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves same_species")


def full_row(a):
    """`full_row`: Digitamamon (56, a full move list) with a move it learns: the lend borrows the last slot no fighter
    of it equips and puts its byte back; in the next fight its stock moves cast as before."""
    from verify_content import game_text, land_moves
    a.roster = False
    tmp = os.path.join(a.build, "verify_content", "moves_full_row_tmp")
    r, picks = species_run(a, "moves_full_row", [56], tmp)
    key, name, row, m = picks[56]
    g = r.g
    try:
        ok, rest, idx, c0 = battle_with(r, {0: key}, fin_anim=0xFF)
        if ok:
            lent = check_lent(r, "in the fight", rest, idx, {0: (game_text(a.build, name), row)},
                              {0: list(rest["row"]).index(m)})
            rec = records(g)
            r.check(len(rec) == 1 and rec[0][2] == 15 and rec[0][3] == rest["row"][15],
                    "the full row lends the last slot no fighter equips (15), its byte %#x kept (%s)"
                    % (rest["row"][15], rec))
            if 0 in lent:
                cast_and_hit(r, "the pick", 56, [0x2E + lent[0][1]])
            win_out(r, "won")
            at_rest(r, "after the fight", rest, idx)
            # The next fight: stock moves only, as before.
            set_moves(r, [0x2E, 0x2F, 0x30])
            g.d.write_bytes(bytes([0xFF]), BASE_MOVES + 3)
            if r.check(r.battle(), "a second battle starts"):
                seen, hits = land_moves(r, 56, [0x2E, 0x2F, 0x30], timeout=240)
                r.check(all(seen.get(x) for x in (0x2E, 0x2F, 0x30)) and sum(hits.values()) >= 1,
                        "the next fight: its stock moves cast and hit (%s, %s)" % (seen, hits))
                win_out(r, "the second fight won")
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves full_row")


def full_kit(a):
    """`full_kit`: the tester with frost_file, frost_spit (its own slots) and kit_a (Fire Tower's animation, an alias)
    equipped, and its [finisher] table: four lends in one fight, the finisher's L from 0x3A, the three regular L's
    distinct; both restores clean."""
    from verify_content import game_text
    a.roster = False
    tmp = os.path.join(a.build, "verify_content", "moves_full_kit_tmp")
    r, v = tester_run(a, "moves_full_kit", tmp)
    g = r.g
    try:
        ok, rest, idx, c0 = battle_with(r, {0: "dw.test:move/frost_file", 1: FROST, 2: "dw.test:move/kit_a"},
                                        fin_anim=0x2E + 7)
        if ok:
            kit = toml_row("fire")
            lent = check_lent(r, "in the fight", rest, idx,
                              {0: (game_text(a.build, "Frost File"), toml_row("ice")), 1: (game_text(a.build, FROST_NAME),
                                                                                     FROST_ROW),
                               2: (game_text(a.build, "Kit Tower"), kit)},
                              {2: list(rest["row"]).index(0)})
            fr = fin_record(g, v)
            Ls = [x[0] for x in lent.values()]
            r.check(len(lent) == 3 and len(set(Ls)) == 3 and len(fr) == 1 and fr[0][0] >= 0x3A,
                    "four lends: regular L's %s distinct, the finisher's %s from 0x3A" % ([hex(x) for x in Ls], fr))
            win_out(r, "won")
            at_rest(r, "after the fight", rest, idx)
            r.check(not fin_record(g, v) and arena_row(g, v)[7] == 59, "the finisher restored too (slot 7 %d)"
                    % arena_row(g, v)[7])
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves full_kit")


def past_kept(a):
    """`past_kept`: the tester's kit_b, listed past its model's animations, is dropped from the row and lent as a
    second-branch move: an alias of Magma Bomb's slot, never its listed slot 8 played from the model's own table."""
    from verify_content import game_text
    a.roster = False
    tmp = os.path.join(a.build, "verify_content", "moves_past_kept_tmp")
    r, v = tester_run(a, "moves_past_kept", tmp, past_kept=True)
    try:
        row = arena_row(r.g, v)
        r.check(row[7] == 59 and row[8] == 0xFF, "at rest the finisher is kept at slot 7 and slot 8 (kit_b) dropped "
                "(%s)" % row.hex())
        ok, rest, idx, c0 = battle_with(r, {0: "dw.test:move/kit_b"})
        if ok:
            lent = check_lent(r, "in the fight", rest, idx, {0: (game_text(a.build, "Kit Bomb"), toml_row("fire"))},
                              {0: list(rest["row"]).index(4)})
            if lent:
                cast_and_hit(r, "past kept", v, [0x2E + lent[0][1]])
            win_out(r, "won")
            at_rest(r, "after the fight", rest, idx)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves past_kept")


def exits(a):
    """`exits`: frost_spit lent, then a flee; lent again, then a loss (HP 1 and a foe's hit): each restores as a win."""
    from finisher_verify_common import Fin
    a.roster = False
    r = pack_run(a, "moves_exits")
    g = r.g
    try:
        ok, rest, idx, c0 = battle_with(r, {0: FROST})
        if ok:
            r.check(len(records(g)) == 1, "lent for the fight (%s)" % records(g))
            fin = Fin(r, a, {}, the_disc(), g.partner_type)
            fin.flee("flee")
            fin.control("fled")
            at_rest(r, "after the flight", rest, idx)
        ok, rest, idx, c0 = battle_with(r, {0: FROST})
        if ok:
            r.check(len(records(g)) == 1, "lent for the second fight (%s)" % records(g))
            fin = Fin(r, a, {}, the_disc(), g.partner_type)
            fin.control("lost", hold=fin.lose_hold)
            r.check(g.d.read(PARTNER + 0x7C, 1)[0] == 2, "it was a loss: a life gone (%d)" % g.d.read(PARTNER + 0x7C, 1)[0])
            at_rest(r, "after the loss", rest, idx)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves exits")


class CupHooks:
    """verify_cups._run's hooks: the partner Agumon with `equip` at rest, the first match held until a pack move
    casts with a damage event, the rows at rest after the cup."""

    def __init__(self, a, name, pack, equip):
        self.a, self.name, self.packs, self.equip = a, name, {"dw.test": pack}, equip
        self.idx, self.rest, self.done, self.checked, self.t0 = {}, None, False, False, None
        self.casts, self.hits, self.held, self.last = {}, 0, None, None

    def cmd(self, g, args):
        from verify_evoguide import named
        return named(g, "mod_cmd", name="content", args=args)["reply"]

    def ready(self, g, f, check):
        from verify_content import AGUMON, setup, slot_log
        from verify_cups import LOBBY
        if g.partner_type != AGUMON:
            setup(g, AGUMON)
            g.warp(LOBBY)
        shim = type("R", (), {})()
        shim.g, shim.cmd = g, lambda args: self.cmd(g, args)
        shim.check = lambda cond, msg: check(cond, msg) or bool(cond)   # verify_cups.check returns None
        shim.slot_log = lambda: slot_log(shim)
        self.shim = shim
        self.idx = equip_pack(shim, self.equip)
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), 0x801557F0)
        self.rest = snapshot(g)
        self.anims = None

    def match(self, g, f, check, matches):
        if self.done or matches != 1:
            return False
        if not self.checked:                      # the round's lend
            self.checked = True
            self.t0 = time.time()
            recs = records(g)
            check(len(recs) == len(self.idx), "cup: the round lends each pack slot (%s)" % recs)
            ptr = u32(g.d.read(PARTNER + ENT_ANIM, 4))
            check(ALIAS_AT <= ptr < ALIAS_END, "cup: the partner's animPtr %08X is inside MOVE_ALIAS" % ptr)
            self.anims = {0x2E + rec[2] for rec in recs}
            check(all(g.d.read(BASE_MOVES + rec[6], 1)[0] == 0x2E + rec[2] for rec in recs),
                  "cup: the slots equip the lent animations (%s)" % g.d.read(BASE_MOVES, 4).hex())
        g.d.write_bytes(struct.pack("<hh", 9999, 9999), 0x801557F0 + 4)
        g.d.write_bytes(bytes([60]), STD_TIMER)    # held: a round judged at 0 would go to the HP lead
        anim = g.d.read(PARTNER_ANIM_AT, 1)[0]
        if anim in self.anims and anim != self.last:
            self.casts[anim] = self.casts.get(anim, 0) + 1
        if anim in self.anims:
            self.held = anim
        self.last = anim
        opp = u32(g.d.read(OPPONENT, 4))
        if 0x80000000 <= opp < 0x80200000:
            hp = struct.unpack("<h", g.d.read(opp + 0x4C, 2))[0]
            if self.held is not None and self.hp is not None and hp < self.hp:
                self.hits += 1
            if hp < 5000:
                g.d.write_bytes(struct.pack("<h", 9000), opp + 0x4C)
                hp = 9000
            self.hp = hp
        if self.hits or time.time() - self.t0 > 150:
            check(self.casts and self.hits, "cup: a lent move cast in the round with damage events (casts %s, %d "
                  "events)" % (self.casts, self.hits))
            self.done = True
            return False
        return True

    hp = None

    def after(self, g, f, check):
        shim = self.shim
        shim.counters = lambda: {c["name"]: c["count"] for c in g.d.cmd("mod_counters")["counters"]}
        at_rest(shim, "after the cup", self.rest, self.idx)


PARTNER_ANIM_AT = PARTNER + 0x2E
STD_TIMER = 0x80135110                      # u8 seconds left in a round (dw_decomp config/us/symbols.txt)


def cup(a):
    """`cup`: a Grade D cup through verify_cups.py's own path with frost_spit equipped (slot 0, two stock moves beside
    it), then again with a pack-only loadout (frost_spit, kit_a, kit_b): a lent move casts in round one, every round's
    intro starts with no input (three matches fought), the rows are at rest after the cup."""
    import argparse as ap
    import verify_cups
    from verify_content import TEST_PACK
    tmp = os.path.join(a.build, "verify_content", "moves_cup_tmp")
    rc = 0
    for name, pack, equip in (("moves_frost", TEST_PACK, {0: FROST, 1: 0x2F, 2: 0x30}),
                              ("moves_packonly", temp_pack(tmp),
                               {0: FROST, 1: "dw.test:move/kit_a", 2: "dw.test:move/kit_b"})):
        ns = ap.Namespace(seed=a.seed, port=a.port, build=a.build, out=None, roster=None, partner=None,
                          revert_fix=False, tester=False, wide=False, smooth60=False, savestate=False, cup=0,
                          refuse=False, desk_state=False, script102=False, bin=None,
                          hooks=CupHooks(a, name, pack, equip))
        rc |= verify_cups._run(ns)
        a.port += 1
    return rc


def savestate_nopack(a):
    """`savestate_nopack`: a mid-fight savestate whose block is another pack set's, loaded. The framework refuses a slot
    saved under another pack set outright (verify_content.py overrides: "slot 9 is not offered"), so the reachable case
    is dw.content's backstop, made the way overrides makes it: the stored registry hash zeroed, saved and loaded in the
    same session, so the block is refilled (content.savestate_other_packs). The lend's records ride through the refill:
    the fight plays on with its lend, and once won the rows, the row byte and animPtr are at rest."""
    a.roster = False
    r = pack_run(a, "moves_savestate_nopack")
    g = r.g
    try:
        ok, rest, idx, c0 = battle_with(r, {0: FROST})
        if ok and r.check(len(records(g)) == 1, "lent for the fight (%s)" % records(g)):
            g.advance(30)
            hash_at = ARENA + L["CONTENT_OFF_REGISTRY_HASH"]
            mine, recs = g.d.read(hash_at, 32), records(g)
            g.d.write_bytes(bytes(32), hash_at)
            g.savestate("save", 3)
            g.savestate("load", 3)
            g.advance(30)
            r.check(r.counters().get("content.savestate_other_packs", 0) - c0.get("content.savestate_other_packs", 0)
                    == 1 and g.d.read(hash_at, 32) == mine, "the loaded block was another set's: refilled and counted")
            t = rest["t"]
            r.check(r.f.gstate() in BATTLE_STATES and records(g) == recs and arena_row(g, t)[recs[0][2]] == recs[0][0],
                    "the fight plays on with its lend: records kept, the refilled row lent again (state %d, %s, %s)"
                    % (r.f.gstate(), records(g), arena_row(g, t).hex()))
            win_out(r, "won after the load")
            at_rest(r, "after the fight", rest, idx, equips_kept=False)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves savestate_nopack")


BATTLE_STATES = (1, 2, 3)


def bad_effect(a):
    """`bad_effect`: temp_pack's frost_file (slot 0) and frost_spit (slot 1) equipped, then frost_file's installed
    effect file cut to 40 bytes (below the 52-byte header; the pack was checked whole at launch and the file is first
    read at the lend). In the fight: slot 0 is 0xFF with no record, content.move.lend_failed rose by 1, the log names
    the effect, slot 1 is lent. After the win the rows are at rest."""
    a.roster = False
    tmp = os.path.join(a.build, "verify_content", "moves_bad_effect_tmp")
    r = pack_run(a, "moves_bad_effect", pack=temp_pack(tmp))
    efe = os.path.join(a.build, "mods", "packs", "dw.test", "moves", "frost_file", "winter_blast.efe")

    def cut():
        with open(efe, "r+b") as fh:
            fh.truncate(40)
        r.check(os.path.getsize(efe) == 40, "frost_file's effect file is cut to 40 bytes")
    try:
        ok, rest, idx, c0 = battle_with(r, {0: "dw.test:move/frost_file", 1: FROST}, then=cut)
        if ok:
            g = r.g
            recs = {rec[6]: rec for rec in records(g)}
            r.check(0 not in recs and g.d.read(BASE_MOVES, 1)[0] == 0xFF,
                    "slot 0 (frost_file) fights empty: no record, its byte 0xFF (%s, %s)" % (recs, g.d.read(BASE_MOVES, 4).hex()))
            r.check(1 in recs and g.d.read(BASE_MOVES + 1, 1)[0] == 0x2E + recs[1][2],
                    "slot 1 (frost_spit) is lent beside it (%s)" % (recs.get(1),))
            n = r.counters().get("content.move.lend_failed", 0) - c0.get("content.move.lend_failed", 0)
            r.check(n == 1, "content.move.lend_failed rose by 1 (%d)" % n)
            log = open(r.log, encoding="utf-8", errors="replace").read()
            r.check("dw.test:move/frost_file (equip slot 0): its effect cannot be read" in log,
                    "the log names frost_file's unreadable effect")
            win_out(r, "won")
            d = the_disc()
            r.check(g.d.read(MOVE_DATA, 122 * 16) == d.ex(MOVE_DATA, 122 * 16) and not records(g) and
                    arena_row(g, rest["t"]) == rest["row"], "after the fight the rows, records and arena row are at rest")
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return pack_finish(r, "moves bad_effect")


# ---- saves (Part 9 Phase A Task 5) ----------------------------------------------------------------------------------
P_MOVES, P_LEARNED = 0x27C, 0x1BC                 # a save payload's partner moves[4], learned moves (GAME.md 9.1)
KIT_A = "dw.test:move/kit_a"


def need(r, cond, msg):
    """check, and stop the mode at the first failure (each later step needs this one)."""
    if not r.check(cond, msg):
        raise RuntimeError("stopped at: " + msg)


def lines(e):
    return e.get("moves_equipped", [])


def learned_keys(e):
    return {"%s:move/%s" % (x.split()[0], n) for x in e.get("moves_learned", []) for n in x.split()[1:]}


def saved_frost(a, name):
    """packs/dw.test, Agumon with frost_spit equipped in slot 1 (stock 0x2F and 0x30 in slots 0 and 2), Save Anywhere.
    -> (run, slot 0 payload, the record's newest entry, frost_spit's index)."""
    from verify_content import save_anywhere as save
    r = pack_run(a, name, state=SAVE_ANYWHERE)
    idx = equip_pack(r, {0: 0x2F, 1: FROST, 2: 0x30})
    need(r, idx.get(1), "frost_spit taught and equipped in slot 1")
    s0, _rec = save(r)
    return r, s0, newest_entry(r.cards), idx[1]


def frost_saved_ok(r, s0, e):
    need(r, s0[P_MOVES:P_MOVES + 3] == bytes([0x2F, 0xFF, 0x30]),
         "the card's slots: 0x2F, 0xFF (frost_spit at rest), 0x30 (%s)" % s0[P_MOVES:P_MOVES + 3].hex())
    need(r, e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0] and lines(e) == ["1 dw.test frost_spit"],
         "the record's entry: moves_equipped = [\"1 dw.test frost_spit\"] (%s)" % lines(e))
    need(r, FROST in learned_keys(e), "its moves_learned names frost_spit (%s)" % e.get("moves_learned"))


def save_equipped(a):
    """`save_equipped`: frost_spit equipped in slot 1, Save Anywhere: the card's slot 1 is 0xFF, the record has
    moves_equipped = ["1 dw.test frost_spit"] and moves_learned names it. Relaunched and Continued: equipped again (slot
    1's byte 0xFF, MOVE_EQUIP live), and in a fight it is lent and casts with damage events."""
    from verify_content import TEST_PACK, repack
    a.roster = False
    r, s0, e, i = saved_frost(a, "moves_save_equipped")
    try:
        frost_saved_ok(r, s0, e)
        r = repack(r, a, "moves_save_equipped_continue", SAVE_ANYWHERE, {"dw.test": TEST_PACK}, 1)
        need(r, r.wait_filled(), "the relaunch filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.partner_type == 3 and g.d.read(BASE_MOVES, 3) == bytes([0x2F, 0xFF, 0x30]) and
             equipped(r) == [0, i, 0], "Continued: Agumon with frost_spit equipped in slot 1 again (%d, %s, %s)"
             % (g.partner_type, g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
        g.d.write_bytes(bytes([3]), PARTNER + 0x7C)
        g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), 0x801557E0)
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), 0x801557F0)
        rest = snapshot(g)
        need(r, r.battle(), "a battle starts")
        recs = {rec[6]: rec for rec in records(g)}
        need(r, 1 in recs and recs[1][4] == i, "slot 1's frost_spit is lent for the fight (%s)" % recs)
        cast_and_hit(r, "frost_spit after the load", rest["t"], [0x2E + recs[1][2]])
        win_out(r, "won")
        at_rest(r, "after the fight", rest, {1: i})
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves save_equipped")


def stock_load(a):
    """`stock_load`: save_equipped's card on the stock game (dw.core off, no packs: verify_content.py
    stock_reads_card's switch): it loads, slot 1 is empty, and in a fight the partner casts slots 0 and 2 with damage
    events."""
    from verify_content import PKG, land_moves, repack
    a.roster = False
    r, s0, e, i = saved_frost(a, "moves_stock_load")
    try:
        frost_saved_ok(r, s0, e)
        r = repack(r, a, "moves_stock_load_core_off", PKG("dw.core", "core", on=False), {}, 1)
        r.f.enter()
        g = r.g
        lui = struct.unpack("<I", g.d.read(0x800A9150, 4))[0]
        need(r, lui == 0x3C028013, "dw.core is off: 0x800A9150 reads the stock lui (%08X)" % lui)
        need(r, g.partner_type == 3 and g.d.read(BASE_MOVES, 3) == bytes([0x2F, 0xFF, 0x30]),
             "the stock game loads the card: Agumon, slot 1 empty (%d, %s)" % (g.partner_type,
                                                                            g.d.read(BASE_MOVES, 3).hex()))
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), 0x801557F0)
        need(r, r.battle(), "a battle starts")
        seen, hits = land_moves(r, 3, [0x2F, 0x30], equip=False, timeout=240)
        print("MEASURE stock: casts %s, damage events %s" % (seen, hits), flush=True)
        r.check(all(seen.get(x) and hits.get(x) for x in (0x2F, 0x30)),
                "the stock game fights with slots 0 and 2: both cast with damage events (%s, %s)" % (seen, hits))
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves stock_load")


def card_fill(row, learned, power):
    """Ruling M9 as content_saves.cpp makes it, written here independently: the animation of the row's first stock move
    (0x00-0x39) with power whose learned bit is set (0x30 is 0x2C's cell, 0x39 0x37's: game_menu.c equipMove), else the
    first learned one with none, else None."""
    for need_power in (True, False):
        for k, m in enumerate(row):
            b = {0x30: 0x2C, 0x39: 0x37}.get(m, m)
            if m <= 0x39 and (power(m) or not need_power) and learned[b // 8] >> (b % 8) & 1:
                return 0x2E + k
    return None


def power_of(g):
    return lambda m: struct.unpack_from("<h", g.d.read(MOVE_DATA + 16 * m + 4, 2))[0] != 0


def save_slot1(a):
    """`save_slot1` (controller ruling, fix round 1): frost_spit alone in slot 1, slots 0 and 2 empty. Saved, the
    card's slot 1 (the lowest slot holding a pack line) holds the fill; loaded with the pack: FF, frost_spit, FF;
    loaded with no packs: FF, the fill, FF, and the fill casts with damage events in a fight."""
    from verify_content import TEST_PACK, land_moves, repack, save_anywhere as save
    a.roster = False
    r = pack_run(a, "moves_save_slot1", state=SAVE_ANYWHERE)
    try:
        g = r.g
        row = arena_row(g, 3)
        idx = equip_pack(r, {1: FROST})
        need(r, idx.get(1), "frost_spit alone in slot 1")
        s0, _rec = save(r)
        fill = card_fill(row, s0[P_LEARNED:P_LEARNED + 8], power_of(g))
        need(r, fill is not None and s0[P_MOVES:P_MOVES + 3] == bytes([0xFF, fill, 0xFF]),
             "the card's slot 1 holds the fill %s (%s)" % (fill, s0[P_MOVES:P_MOVES + 3].hex()))
        e = newest_entry(r.cards)
        need(r, lines(e) == ["1 dw.test frost_spit"], "the record names it in slot 1 (%s)" % lines(e))
        r = repack(r, a, "moves_save_slot1_with_pack", SAVE_ANYWHERE, {"dw.test": TEST_PACK}, 1)
        need(r, r.wait_filled(), "the relaunch filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.d.read(BASE_MOVES, 3) == b"\xff\xff\xff" and equipped(r) == [0, idx[1], 0],
             "loaded with the pack: FF, frost_spit, FF (%s, %s)" % (g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
        r = repack(r, a, "moves_save_slot1_no_packs", SAVE_ANYWHERE, {}, 1)
        need(r, r.wait_filled(), "the relaunch filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.d.read(BASE_MOVES, 3) == bytes([0xFF, fill, 0xFF]) and equipped(r) == [0, 0, 0],
             "loaded with no packs: FF, the fill, FF (%s, %s)" % (g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), 0x801557F0)
        need(r, r.battle(), "a battle starts")
        seen, hits = land_moves(r, 3, [fill], equip=False, timeout=240)
        print("MEASURE fill: casts %s, damage events %s" % (seen, hits), flush=True)
        r.check(seen.get(fill) and hits.get(fill), "the fill casts with damage events (%s, %s)" % (seen, hits))
        # Fix round 2: no packs again, a stock move equipped into free slot 0 beside the fill, saved: the slot-1 line is
        # still carried (its slot holds the fill the load left, whatever the other slots hold), and with the pack back
        # frost_spit is equipped in slot 1 again and slot 0 keeps the stock move.
        r = repack(r, a, "moves_save_slot1_no_packs2", SAVE_ANYWHERE, {}, 1)
        need(r, r.wait_filled(), "the relaunch filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.d.read(BASE_MOVES, 3) == bytes([0xFF, fill, 0xFF]), "FF, the fill, FF again (%s)"
             % g.d.read(BASE_MOVES, 3).hex())
        g.d.write_bytes(bytes([0x2F]), BASE_MOVES)
        s2, _rec = save(r)
        e = newest_entry(r.cards)
        need(r, e.get("checksum") == struct.unpack_from("<I", s2, 0x4FC)[0] and lines(e) == ["1 dw.test frost_spit"]
             and s2[P_MOVES:P_MOVES + 3] == bytes([0x2F, fill, 0xFF]),
             "a stock move in slot 0 beside the fill: the slot-1 line is carried (%s, card %s)"
             % (lines(e), s2[P_MOVES:P_MOVES + 3].hex()))
        r = repack(r, a, "moves_save_slot1_back", SAVE_ANYWHERE, {"dw.test": TEST_PACK}, 1)
        need(r, r.wait_filled(), "the relaunch filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.d.read(BASE_MOVES, 3) == bytes([0x2F, 0xFF, 0xFF]) and equipped(r) == [0, idx[1], 0],
             "the pack back: frost_spit in slot 1 again, slot 0 keeps the stock move (%s, %s)"
             % (g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves save_slot1")


def pack_dropped(a):
    """`pack_dropped` (fix round 1): the tester (a pack Digimon) with frost_spit alone in slot 0, saved. Relaunched
    with a dw.test whose frost_spit has `learners = ["stock:digimon/agumon"]`: the partner comes back as the tester
    (put() writes the record's slots, 0xFF, over the card's fill), the line is dropped (the tester cannot learn it),
    and slot 0 holds the fill against the tester's own row: it never loads with no move (Ruling M9)."""
    from verify_content import TESTER, bind, repack, save_anywhere as save, setup
    a.roster = False
    tmp = os.path.join(a.build, "verify_content", "moves_pack_dropped_tmp")
    r = pack_run(a, "moves_pack_dropped", state=SAVE_ANYWHERE)
    try:
        g = r.g
        v = bind(r, [TESTER]).get(TESTER)
        need(r, isinstance(v, int), "the tester is bound (%s)" % v)
        setup(g, v)
        row = arena_row(g, v)
        first = next(m for m in row if m <= 0x39 and power_of(g)(m))
        learn_stock(r, {0x30: 0x2C, 0x39: 0x37}.get(first, first))
        idx = equip_pack(r, {0: FROST})
        need(r, idx.get(0), "frost_spit alone in slot 0 of the tester")
        s0, _rec = save(r)
        e = newest_entry(r.cards)
        need(r, e.get("partner", {}).get("key") == TESTER and lines(e) == ["0 dw.test frost_spit"],
             "the record names the tester and the line (%s, %s)" % (e.get("partner"), lines(e)))
        narrowed = temp_pack(tmp)
        path = os.path.join(narrowed, "moves", "frost_spit", "move.toml")
        text = open(path, encoding="utf-8").read().replace(
            "format = 1\n", 'format = 1\nlearners = ["stock:digimon/agumon"]\n', 1)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        r = repack(r, a, "moves_pack_dropped_narrowed", SAVE_ANYWHERE, {"dw.test": narrowed}, 1)
        need(r, r.wait_filled(), "the relaunch filled the arena")
        r.f.enter()
        g = r.g
        t = g.partner_type
        m = re.findall(r"loaded slot 0 .*?(\d+) equipped moves \((\d+) kept, (\d+) dropped\)", save_log(r))
        need(r, t >= 180 and m and m[-1] == ("0", "0", "1"), "the tester is back and its line is dropped (%d; %s)"
             % (t, m))
        fill = card_fill(arena_row(g, t), g.d.read(LEARNED, 8), power_of(g))
        need(r, fill is not None and g.d.read(BASE_MOVES, 3) == bytes([fill, 0xFF, 0xFF]) and equipped(r) == [0, 0, 0],
             "slot 0 holds the fill %s against the tester's row, never no move (%s, %s)"
             % (fill, g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves pack_dropped")


class StockCup:
    """verify_cups._run's hooks for a card with no packs: the partner as the card holds it (slot 0 the fill), the cup
    played with no input."""

    def __init__(self, name, fill):
        self.name, self.packs, self.fill = name, {}, fill

    def ready(self, g, f, check):
        check(g.partner_type == 3 and g.d.read(BASE_MOVES, 3) == bytes([self.fill, 0xFF, 0xFF]),
              "cup: Agumon as the card holds it, slot 0 the stock move %#x (%s)" % (self.fill,
                                                                                g.d.read(BASE_MOVES, 3).hex()))

    def match(self, g, f, check, matches):
        return False

    def after(self, g, f, check):
        pass


def pack_only(a):
    """`pack_only`: frost_spit and kit_a (temp_pack) in slots 0 and 1, slot 2 empty, Agumon's row's regular moves all
    unlearned but its second: saved, the card's slot 0 holds that move (Ruling M9), the live slots stay 0xFF. Loaded
    with the pack: slots 0 and 1 are the pack moves. Loaded with no packs: slot 0 is that stock move; a Grade D cup
    (verify_cups.py, the card's .mcd only) fights three matches, each round's intro starting with no input."""
    import argparse as ap
    import verify_cups
    from verify_content import repack, save_anywhere as save
    a.roster = False
    tmp = os.path.join(a.build, "verify_content", "moves_pack_only_tmp")
    pack = temp_pack(tmp)
    r = pack_run(a, "moves_pack_only", pack=pack, state=SAVE_ANYWHERE)
    rc = 1
    try:
        g = r.g
        row = arena_row(g, 3)
        power = lambda m: struct.unpack_from("<h", g.d.read(MOVE_DATA + 16 * m + 4, 2))[0] != 0
        regular = [m for m in row if m <= 0x39 and power(m)]
        need(r, len(regular) >= 2, "Agumon's row has two regular moves (%s)" % row.hex())
        q = struct.unpack("<Q", g.d.read(LEARNED, 8))[0]
        for m in regular:
            q &= ~bit({0x30: 0x2C, 0x39: 0x37}.get(m, m))
        q |= bit({0x30: 0x2C, 0x39: 0x37}.get(regular[1], regular[1]))
        g.d.write_bytes(struct.pack("<Q", q), LEARNED)
        idx = equip_pack(r, {0: FROST, 1: KIT_A})
        need(r, idx.get(0) and idx.get(1), "frost_spit and kit_a taught and equipped in slots 0 and 1 (%s)" % idx)
        s0, _rec = save(r)
        fill = card_fill(row, s0[P_LEARNED:P_LEARNED + 8], power)
        need(r, fill == 0x2E + list(row).index(regular[1]), "the fill is the row's second regular move (%s)" % fill)
        need(r, s0[P_MOVES:P_MOVES + 3] == bytes([fill, 0xFF, 0xFF]),
             "the card's slot 0 holds Agumon's first learned regular stock move %#x (%s)"
             % (fill, s0[P_MOVES:P_MOVES + 3].hex()))
        e = newest_entry(r.cards)
        need(r, lines(e) == ["0 dw.test frost_spit", "1 dw.test kit_a"], "the record names both (%s)" % lines(e))
        need(r, g.d.read(BASE_MOVES, 3) == b"\xff\xff\xff" and equipped(r) == [idx[0], idx[1], 0],
             "the live slots are untouched by the card copy (%s, %s)" % (g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
        r = repack(r, a, "moves_pack_only_with_pack", SAVE_ANYWHERE, {"dw.test": pack}, 1)
        need(r, r.wait_filled(), "the relaunch filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.d.read(BASE_MOVES, 3) == b"\xff\xff\xff" and equipped(r) == [idx[0], idx[1], 0],
             "loaded with the pack: slots 0 and 1 are the pack moves (%s, %s)" % (g.d.read(BASE_MOVES, 3).hex(),
                                                                                  equipped(r)))
        r = repack(r, a, "moves_pack_only_no_packs", SAVE_ANYWHERE, {}, 1)
        need(r, r.wait_filled(), "the relaunch filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.d.read(BASE_MOVES, 3) == bytes([fill, 0xFF, 0xFF]) and equipped(r) == [0, 0, 0],
             "loaded with no packs: slot 0 is the stock move %#x (%s, %s)" % (fill, g.d.read(BASE_MOVES, 3).hex(),
                                                                             equipped(r)))
        cards = r.cards
        rc = 0
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    rc = pack_finish(r, "moves pack_only") or rc
    if rc:
        return rc
    a.port += 1
    ns = ap.Namespace(seed=cards, port=a.port, build=a.build, out=None, roster=None, partner=None, revert_fix=False,
                      tester=False, wide=False, smooth60=False, savestate=False, cup=0, refuse=False, desk_state=False,
                      script102=False, bin=None, hooks=StockCup("moves_packonly_stock", fill))
    return verify_cups._run(ns)


def missing_pack(a):
    """`missing_pack`: save_equipped's save, then no packs: Continue is not refused, slot 1 is empty; saved again, the
    entry still has the line; the pack back, Continue has frost_spit equipped in slot 1 again."""
    from verify_content import TEST_PACK, repack, save_anywhere as save
    a.roster = False
    r, s0, e, i = saved_frost(a, "moves_missing_pack")
    try:
        frost_saved_ok(r, s0, e)
        r = repack(r, a, "moves_missing_pack_none", SAVE_ANYWHERE, {}, 1)
        need(r, r.wait_filled(), "the relaunch with no packs filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.partner_type == 3 and not r.counters().get("content.save.refused") and
             g.d.read(BASE_MOVES, 3) == bytes([0x2F, 0xFF, 0x30]) and equipped(r) == [0, 0, 0],
             "Continue is not refused: Agumon, slot 1 empty (%d, %s, %s)" % (g.partner_type,
                                                                           g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
        s1, _rec = save(r)
        e = newest_entry(r.cards)
        need(r, e.get("checksum") == struct.unpack_from("<I", s1, 0x4FC)[0] and lines(e) == ["1 dw.test frost_spit"],
             "saved with no packs, the entry carries the line (%s)" % lines(e))
        r = repack(r, a, "moves_missing_pack_back", SAVE_ANYWHERE, {"dw.test": TEST_PACK}, 1)
        need(r, r.wait_filled(), "the relaunch with the pack back filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.d.read(BASE_MOVES, 3) == bytes([0x2F, 0xFF, 0x30]) and equipped(r) == [0, i, 0],
             "the pack back: frost_spit equipped in slot 1 again (%s, %s)" % (g.d.read(BASE_MOVES, 3).hex(),
                                                                            equipped(r)))
        # Fix round 1 (Ruling M8 for a carried line): no packs again, a stock move equipped into slot 1, saved: the
        # line is no longer carried, and with the pack back slot 1 keeps the stock move.
        r = repack(r, a, "moves_missing_pack_none2", SAVE_ANYWHERE, {}, 1)
        need(r, r.wait_filled(), "the second relaunch with no packs filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.d.read(BASE_MOVES, 3) == bytes([0x2F, 0xFF, 0x30]), "slot 1 empty again (%s)"
             % g.d.read(BASE_MOVES, 3).hex())
        g.d.write_bytes(bytes([0x2E]), BASE_MOVES + 1)
        s2, _rec = save(r)
        e = newest_entry(r.cards)
        need(r, e.get("checksum") == struct.unpack_from("<I", s2, 0x4FC)[0] and lines(e) == [] and
             s2[P_MOVES:P_MOVES + 3] == bytes([0x2F, 0x2E, 0x30]),
             "a stock move in slot 1: the line is not carried (%s, card %s)" % (lines(e), s2[P_MOVES:P_MOVES + 3].hex()))
        r = repack(r, a, "moves_missing_pack_back2", SAVE_ANYWHERE, {"dw.test": TEST_PACK}, 1)
        need(r, r.wait_filled(), "the second relaunch with the pack back filled the arena")
        r.f.enter()
        g = r.g
        need(r, g.d.read(BASE_MOVES, 3) == bytes([0x2F, 0x2E, 0x30]) and equipped(r) == [0, 0, 0],
             "the pack back: slot 1 keeps the stock move (%s, %s)" % (g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves missing_pack")


# ---- enemies fight with pack moves (Part 9 Phase B Task 1; content_move_lend.h LendSource) --------------------------
FOE_KEY = "dw.test:map/foe"
FOE_AT = (-2000, 0, -2700)                          # AFAC2 record 0 (script id 5), as verify_maps.GUARD_A
CHAR_AT = ARENA + L["CONTENT_OFF_CHAR_EQUIP"]       # u16 map id, u16 pad, 8 records x 4 slots x u16 move index
CHAR_LEN = L["CONTENT_STRIDE_CHAR_EQUIP"]
GCAN05 = 40                                         # stock Great Canyon: its Agumon is NPC slot 0, talk 5 fights


def foe_pack(tmp, moves, extra=()):
    """temp_pack (frost_spit given `learn = [0, 0, 0]`; extra its extra moves) with maps/screen swapped for maps/foe: the
    screen's map.toml (its door on MAYO03 slot 4, the arrival at AFAC2's warp slot 0 spawn) on AFAC2's built pair,
    record 0 stock Agumon with `moves`, records 1-4 Koromon (the model heap's cap), talk 5 `fight foe`. Nothing here is
    committed."""
    from verify_maps import AFAC
    dst = temp_pack(tmp, extra=extra)
    frost = os.path.join(dst, "moves", "frost_spit", "move.toml")
    text = open(frost, encoding="utf-8").read()
    assert "\n[numbers]" in text, "frost_spit's move.toml moved"
    with open(frost, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace("\n[numbers]", "learn = [0, 0, 0]\n\n[numbers]", 1))
    good = open(os.path.join(dst, "maps", "screen", "map.toml"), encoding="utf-8").read()
    shutil.rmtree(os.path.join(dst, "maps", "screen"))
    d = os.path.join(dst, "maps", "foe")
    os.makedirs(d)
    cast = ('\n[[character]]\nname = "foe"\nrecord = 0\ndigimon = "stock:digimon/agumon"\nmoves = [%s]\n'
            % ", ".join('"%s"' % m for m in moves))
    cast += "".join('\n[[character]]\nname = "k%d"\nrecord = %d\ndigimon = "stock:digimon/koromon"\n' % (i, i)
                    for i in (1, 2, 3, 4))
    with open(os.path.join(d, "map.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(good.replace('name = "Test screen"', 'name = "Foe screen"').replace("x = -100\n", "x = 0\n", 1) + cast)
    with open(os.path.join(d, "script.txt"), "w", newline="\n") as fh:
        fh.write('section arrival\nend\n\nsection talk 5\nsay "En garde."\nfight foe\nend\n'
                 + "".join("\nsection talk %d\nend\n" % n for n in (6, 7, 8, 9)))
    for built in ("screen.map", "screen.tfs"):
        shutil.copyfile(os.path.join(AFAC, built), os.path.join(d, built))
    return dst


def foe_run(a, name, moves, extra=(), state=""):
    """foe_pack installed (verify_maps' STATE: the glade off, whose door is MAYO03 slot 4 too; then state), the partner
    Agumon, the foe screen bound by a MAYO03 load. -> (run, its row or None)."""
    from verify_maps import STATE, HOST, SLOT, HOUR, map_rows, row_of
    a.roster = False
    r = pack_run(a, name, pack=foe_pack(os.path.join(a.build, "verify_content", name + "_tmp"), moves, extra),
                 state=STATE + state)
    r.g.d.write_bytes(struct.pack("<hh", 10, 0), HOUR)
    r.g.warp(HOST, SLOT)
    v = row_of(map_rows(r), FOE_KEY)
    r.check(v is not None, "the MAYO03 load bound %s (row %s)" % (FOE_KEY, v))
    return r, v


def full_hp(g):
    g.d.write_bytes(bytes([3]), PARTNER + 0x7C)                     # lives: a loss must not end the line
    g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), 0x801557F0)


def talk_fight(r, at):
    """Talk to the Digimon standing at `at` until its talk's `fight` starts the battle; then the fight is on."""
    from field_drive import BATTLE
    g, f = r.g, r.f
    vec = f.calibrate()
    f.open_talk(vec, at, (at[0], at[2] - 700))
    end = time.time() + 60
    while time.time() < end and f.gstate() not in BATTLE:
        g.route("4:cross,20:none")
    # startBattle sets GAME_STATE 1 for a moment before the load's 3 and the setup's 2 (tamer.c:837, btl.c:391,503):
    # the fight is on at the 1 after them (verify_roster_battles does the same)
    return r.check(f.gstate() in BATTLE and f.wait_for(lambda: f.gstate() in (2, 3), 90)
                   and f.wait_for(lambda: f.gstate() == 1, 90),
                   "the talk at %s starts a battle (game state %d)" % (at, f.gstate()))


def duel(r, foe, partner_anims, foe_anims, timeout=300, tick=None):
    """Until each animation has played with a damage event: the partner's partner_anims and entity foe's foe_anims,
    counted at each start; a damage event is the other side's HP falling below what the tool last wrote, credited to
    the attacker's last listed animation. Both sides' HP are held up meanwhile; tick() runs each poll. -> ({side: {anim:
    casts}}, {side: {anim: damage events}}), side "partner" or "foe"."""
    from field_drive import BATTLE
    g, f = r.g, r.f
    h16 = lambda at: struct.unpack("<h", g.d.read(at, 2))[0]
    sides = {"partner": (PARTNER + 0x2E, partner_anims, foe + 0x4C), "foe": (foe + 0x2E, foe_anims, PARTNER + 0x4C)}
    seen, hits = {s: {} for s in sides}, {s: {} for s in sides}
    last, playing, written = {}, {}, {}
    t0 = time.time()
    while time.time() - t0 < timeout and f.gstate() in BATTLE:
        for s, (anim_at, anims, victim) in sides.items():
            anim = g.d.read(anim_at, 1)[0]
            if anim != last.get(s) and anim in anims:
                seen[s][anim] = seen[s].get(anim, 0) + 1
            if anim in anims:
                playing[s] = anim
            last[s] = anim
            hp = h16(victim)
            if s in written and hp < written[s] and s in playing:
                hits[s][playing[s]] = hits[s].get(playing[s], 0) + 1
            if s not in written or hp < written[s]:
                g.d.write_bytes(struct.pack("<h", 9000), victim)
                written[s] = 9000
        if tick:
            tick()
        if all(seen[s].get(x) and hits[s].get(x) for s, (_a, anims, _v) in sides.items() for x in anims):
            break
        time.sleep(0.02)
    print("MEASURE duel: casts %s, damage events %s" % (seen, hits), flush=True)
    return seen, hits


def by_fighter(g):
    """The live lend records by (fighter, equip slot)."""
    return {(rec[5], rec[6]): rec for rec in records(g)}


def lent_name(g, Lid):
    return g.d.read(u32(g.d.read(MOVE_NAMES + 4 * Lid, 4)), 20).split(b"\0")[0]


def all_rest(r, label, row, char):
    """After a fight: no record, MOVE_DATA / MOVE_NAMES the disc's, Agumon's arena row as before it, CHAR_EQUIP as before
    it, no lend failed."""
    g, d = r.g, the_disc()
    r.check(not records(g) and not any(g.d.read(LEND_AT, 16 * 17)), "%s: the lend records are clear" % label)
    r.check(g.d.read(MOVE_DATA, 122 * 16) == d.ex(MOVE_DATA, 122 * 16) and
            g.d.read(MOVE_NAMES, 122 * 4) == d.ex(MOVE_NAMES, 122 * 4), "%s: MOVE_DATA and MOVE_NAMES are the disc's"
            % label)
    r.check(arena_row(g, AGUMON_T) == row, "%s: Agumon's arena row is at rest (%s)" % (label, arena_row(g, AGUMON_T).hex()))
    got = g.d.read(CHAR_AT, CHAR_LEN)
    r.check(got == char, "%s: CHAR_EQUIP is unchanged (%s)" % (label, got.hex()))
    r.check(r.counters().get("content.move.lend_failed", 0) == 0, "%s: content.move.lend_failed is 0" % label)


AGUMON_T = 3
FOE_MOVES = ("frost_file", "frost_spit", "kit_a", "kit_b")   # foe_pack's moves: dw_moves lists them in key order


def pack_index(key):
    """A foe_pack move's list index: from 64 (DW_MOVE_FIRST_EXTRA), in key order (the learning modes' moves sort after
    FOE_MOVES)."""
    return 64 + (FOE_MOVES + LEARN_MOVES).index(key.rsplit("/", 1)[1])


def served(r, v, slot0):
    """CHAR_EQUIP as the foe screen's serve wrote it: the row's id, record 0 slot 0 = slot0's index, nothing else."""
    char = r.g.d.read(CHAR_AT, CHAR_LEN)
    head, slots = struct.unpack_from("<H", char)[0], struct.unpack_from("<32H", char, 4)
    r.check(head == v and slots[0] == slot0 and not any(slots[1:]),
            "CHAR_EQUIP holds row %d's id and record 0 slot 0's pack move %d alone (%s)" % (v, slot0, char.hex()))
    return char


def enemy_casts(a):
    """`enemy_casts`: the foe screen's record 0 is Agumon with frost_spit alone (learn = [0, 0, 0]); the partner equips
    no pack move. Served: CHAR_EQUIP names frost_spit for record 0 slot 0 under the row's id. Fought: one record, the
    foe's (fighter 1, slot 0); its slot 0 equips 0x2E + k and its animPtr is in MOVE_ALIAS; frost_spit casts with damage
    events against the partner. After the win every row is at rest, CHAR_EQUIP unchanged, content.move.lend_failed 0.
    Then stock GCAN05's Agumon (NPC slot 0: CHAR_EQUIP's record 0, under another map's id) is fought: no lend
    (MOVE_LEND count 0), its slots stay its record's, and it casts only stock moves."""
    from verify_content import game_text
    r, v = foe_run(a, "moves_enemy_casts", [FROST])
    g = r.g
    try:
        if v is None:
            raise RuntimeError("no row")
        frost = pack_index(FROST)
        g.warp(v, 0)
        g.advance(30)
        char = served(r, v, frost)
        row = arena_row(g, AGUMON_T)
        full_hp(g)
        if talk_fight(r, FOE_AT):
            fs = foes(g)
            e = fs[0][0] if fs else 0
            recs = by_fighter(g)
            rec = recs.get((1, 0))
            r.check(len(recs) == 1 and rec is not None and rec[4] == frost and rec[1] == AGUMON_T and rec[8] == e,
                    "one record: fighter 1 (the foe, entity %08X) slot 0, frost_spit (%s)" % (e, recs))
            if rec:
                Lid, k = rec[0], rec[2]
                r.check(lent_name(g, Lid) == game_text(a.build, FROST_NAME) and
                        g.d.read(MOVE_DATA + 16 * Lid, 16) == FROST_ROW,
                        "MOVE_NAMES[%#x] and MOVE_DATA[%#x] are frost_spit's (%r)" % (Lid, Lid, lent_name(g, Lid)))
                anim = u32(g.d.read(e + ENT_ANIM, 4))
                r.check(arena_row(g, AGUMON_T)[k] == Lid and g.d.read(e + ENT_MOVES, 4) == bytes([0x2E + k, 255, 255, 255])
                        and ALIAS_AT <= anim < ALIAS_END,
                        "the row's slot %d holds L; the foe's slots are %s (0x2E + k alone); its animPtr %08X is in "
                        "MOVE_ALIAS" % (k, g.d.read(e + ENT_MOVES, 4).hex(), anim))
                pm = g.d.read(PARTNER + ENT_MOVES, 4)
                r.check(0x2E + k not in pm[:3], "the partner's slots do not name it (%s)" % pm.hex())
                seen, hits = duel(r, e, [], [0x2E + k])
                r.check(seen["foe"].get(0x2E + k, 0) >= 1 and hits["foe"].get(0x2E + k, 0) >= 1,
                        "the foe casts frost_spit (animation %#x) with damage events against the partner (%s, %s)"
                        % (0x2E + k, seen["foe"], hits["foe"]))
            win_out(r, "won")
            all_rest(r, "after the fight", row, char)
            if e:
                anim = u32(g.d.read(e + ENT_ANIM, 4))
                r.check(not ALIAS_AT <= anim < ALIAS_END, "the foe's animPtr %08X is its own again" % anim)
        stock_leg(r, char)
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves enemy_casts")


def stock_leg(r, char):
    """On stock GCAN05, with CHAR_EQUIP still the pack screen's (its record 0 slot 0 names frost_spit): its Agumon (NPC
    slot 0, record 0) has its slot 0 emptied (0xFF, as a served pack move's) before the talk, so only the map-id guard
    keeps the lend from filling it. Fought: no lend (MOVE_LEND count 0), slot 0 still 0xFF, the other slots its
    record's, and it casts only those stock moves."""
    from verify_content import ENTITY_TABLE
    g, f = r.g, r.f
    g.warp(GCAN05, 0)
    g.advance(30)
    n = f.npc(0)
    if not r.check(f.screen() == GCAN05 and bool(n) and n["script"] == 5, "on stock GCAN05, NPC 0 stands (%s)" % (n,)):
        return
    r.check(g.d.read(CHAR_AT, CHAR_LEN) == char, "CHAR_EQUIP is still the foe screen's on GCAN05")
    npc0 = u32(g.d.read(ENTITY_TABLE + 4 * 2, 4))
    g.d.write_bytes(b"\xff", npc0 + ENT_MOVES)
    full_hp(g)
    if not talk_fight(r, n["pos"]):
        return
    fs = foes(g)
    e, t = fs[0] if fs else (0, -1)
    mv = g.d.read(e + ENT_MOVES, 4)
    row = arena_row(g, t)
    stock = [x for x in mv if 0x2E <= x < 0x2E + 16 and row[x - 0x2E] < 0x3A]
    r.check(e == npc0 and g.d.read(LEND_AT, 1)[0] == 0 and not records(g) and mv[0] == 0xFF and
            len(stock) == 3 == len([x for x in mv if x != 0xFF]),
            "on GCAN05 no lend is made (MOVE_LEND count 0): its Agumon's emptied slot 0 stays 0xFF, the rest are stock "
            "moves (%s, entity %08X)" % (mv.hex(), e))
    seen, _hits = duel(r, e, [], list(range(0x2E, 0x2E + 16)), timeout=120)
    r.check(bool(seen["foe"]) and set(seen["foe"]) <= set(stock) and g.d.read(LEND_AT, 1)[0] == 0 and
            g.d.read(e + ENT_MOVES, 4) == mv,
            "GCAN05's Agumon casts only its stock moves %s (%s), its slots unchanged, still no lend"
            % ([hex(x) for x in stock], seen["foe"]))
    win_out(r, "won on GCAN05")


def enemy_same_species(a):
    """`enemy_same_species`: the partner Agumon equips frost_spit (slot 0); the foe screen's record 0 is Agumon with
    kit_a (Fire Tower's animation) alone. Fought: two records, (0, 0) frost_spit and (1, 0) kit_a, each its own L and
    k; one MOVE_ALIAS row holds both entries; each fighter's slots name only its own move. Both cast with damage
    events. After the win every row is at rest, CHAR_EQUIP unchanged, content.move.lend_failed 0."""
    r, v = foe_run(a, "moves_enemy_same_species", [KIT_A])
    g = r.g
    try:
        if v is None:
            raise RuntimeError("no row")
        idx = equip_pack(r, {0: FROST})
        kit = pack_index(KIT_A)
        g.warp(v, 0)
        g.advance(30)
        char = served(r, v, kit)
        row = arena_row(g, AGUMON_T)
        full_hp(g)
        if talk_fight(r, FOE_AT):
            fs = foes(g)
            e = fs[0][0] if fs else 0
            recs = by_fighter(g)
            p, q = recs.get((0, 0)), recs.get((1, 0))
            r.check(len(recs) == 2 and p and q and p[4] == idx.get(0) and q[4] == kit and p[8] == PARTNER and q[8] == e
                    and p[0] != q[0] and p[2] != q[2],
                    "two records: the partner's frost_spit and the foe's kit_a, each its own L and slot (%s)" % recs)
            if p and q:
                kp, kq = p[2], q[2]
                pa, fa = u32(g.d.read(PARTNER + ENT_ANIM, 4)), u32(g.d.read(e + ENT_ANIM, 4))
                print("MEASURE own animPtrs: partner %08X, foe %08X" % (p[7], q[7]), flush=True)
                r.check(pa == fa and ALIAS_AT <= pa < ALIAS_AT + L["CONTENT_STRIDE_MOVE_ALIAS"],
                        "one alias row: both animPtrs are MOVE_ALIAS row 0 (%08X, %08X)" % (pa, fa))
                pm, fm = g.d.read(PARTNER + ENT_MOVES, 3), g.d.read(e + ENT_MOVES, 4)
                r.check(pm[0] == 0x2E + kp and 0x2E + kq not in pm and fm[0] == 0x2E + kq and 0x2E + kp not in fm,
                        "each fighter's slots name only its own move (partner %s, foe %s)" % (pm.hex(), fm.hex()))
                seen, hits = duel(r, e, [0x2E + kp], [0x2E + kq])
                for s, x in (("partner", 0x2E + kp), ("foe", 0x2E + kq)):
                    r.check(seen[s].get(x, 0) >= 1 and hits[s].get(x, 0) >= 1, "the %s casts %#x with damage events "
                            "(%s, %s)" % (s, x, seen[s], hits[s]))
            win_out(r, "won")
            all_rest(r, "after the fight", row, char)
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves enemy_same_species")


# ---- battle learning (Part 9 Phase B Task 2; dw_moves.cpp ov_battle_learning, content_move_lend.h MOVE_FOUGHT) -----
LEARN_MOVES = ("learn_fire", "learn_ice", "learn_one", "learn_zero")   # after FOE_MOVES in key order
LEARN_FIRE, LEARN_ICE, LEARN_ONE, LEARN_ZERO = ("dw.test:move/" + m for m in LEARN_MOVES)
LEARN_NAMES = {LEARN_FIRE: "Learn Fire", LEARN_ICE: "Learn Ice", LEARN_ONE: "Learn One", LEARN_ZERO: "Learn Zero"}
FOUGHT_AT = ARENA + L["CONTENT_OFF_MOVE_FOUGHT"]   # u8 count, pad, then 16 x {u8 L, u8 pad, u16 move index}
FOUGHT_LEN = L["CONTENT_STRIDE_MOVE_FOUGHT"]
EXTRA_AT = ARENA + L["CONTENT_OFF_LEARNED_EXTRA"]  # learned pack moves: bit i is list index 64 + i
BOX_TEXT, LEARNED_STR = 0x80073EA0, 0x80072FE4     # BTL_END_BOX_TEXTBUFFER, BTL_STR_LEARNED (BTL_REL)
USED_MOVES = 0x675                                 # CombatData.player.usedMoves[12], 0xFF-ended (include/dw/combat.h)
LIMIT_WORD, LEARN_CHANCES = 0x800ED528, 0x80125FA4  # battleMoveLearning's `addiu a0, zero, 100`; MOVE_LEARN_CHANCES
GABUMON, BAKEMON = 17, 37
STATIC_ELECT = 12                                  # the move EVL teaches Bakemon (evl.c:1418-1449: its band's lowest power)
UNKNOWN_INDEX = 0xFFFF                             # the never-loaded index (content_move_lend.h CONTENT_MOVE_UNKNOWN)


def odds(value):
    """dw.vanilla.gameplay's tech-mastery feature with its learning odds (gen_gameplay_mods.py TECH_CHOICES)."""
    from verify_content import PKG
    return PKG("dw.vanilla.gameplay", "tech-mastery") + 'values = { odds = "%s" }\n' % value


def learn_extra():
    """The learning modes' moves: Spit Fire's animation and effect (Agumon learns them by the rule's second branch, not
    Gabumon, whose list lacks it), learn_fire of Agumon's first special (fire) and learn_ice of none of its, both
    learn = [100, 100, 100]; learn_one [1, 1, 1], learn_zero [0, 0, 0], both fire."""
    out = []
    for key, element, chance in ((LEARN_FIRE, "fire", 100), (LEARN_ICE, "ice", 100), (LEARN_ONE, "fire", 1),
                                 (LEARN_ZERO, "fire", 0)):
        text = move_toml(LEARN_NAMES[key], element, "spit_fire")
        out.append((key.rsplit("/", 1)[1], text.replace("\n[numbers]", "learn = [%d, %d, %d]\n\n[numbers]"
                                                         % (chance, chance, chance), 1)))
    return out


def extra_bit(g, index):
    i = index - 64
    return g.d.read(EXTRA_AT + i // 8, 1)[0] >> (i % 8) & 1


def learn_run(a, name, state=""):
    """foe_run with the learning moves installed, the foe's served move learn_fire (each fight sets its own)."""
    return foe_run(a, name, [LEARN_FIRE], extra=learn_extra(), state=state)


def stock_slots(r):
    """The partner's slots 0-1 equip its row's techniques from 0x20 up, slot 2 empty: the lend's lowest free number L
    is then a low fire technique of its row (the discriminating case: the stock body would teach stock move L)."""
    row = arena_row(r.g, r.g.partner_type)
    hi = [0x2E + i for i, m in enumerate(row) if 0x20 <= m < 0x3A][:2]
    set_moves(r, hi + [0xFF] * (3 - len(hi)))


def stock_would_teach(r, label, Lid):
    """The four conditions under which the stock body would teach stock move L, from the disc and the game: the
    partner's species row holds L, its specials hold MOVE_DATA[L].special (j, the first match) with a nonzero
    MOVE_LEARN_CHANCES[L][j], L is not learned, and dw.vanilla.gameplay's word is `addiu a0, zero, 1` (guaranteed)."""
    g, d = r.g, the_disc()
    t = g.partner_type
    dd = d.ex(0x8012CEB4 + t * DD_STRIDE, DD_STRIDE)
    special = d.ex(MOVE_DATA + 16 * Lid + 9, 1)[0]
    j = list(dd[30:33]).index(special) if special in dd[30:33] else None
    chance = d.ex(LEARN_CHANCES + 3 * Lid + j, 1)[0] if j is not None else 0
    q = struct.unpack("<Q", g.d.read(LEARNED, 8))[0]
    word = u32(g.d.read(LIMIT_WORD, 4))
    r.check(Lid in dd[DD_MOVES:DD_MOVES + 16] and j is not None and chance > 0 and not q >> Lid & 1 and
            word == 0x24040001,
            "%s: the stock body would teach stock move L %#x: partner %d's row %s holds it, special %d is its special "
            "j %s (chance %d), it is not learned, the limit word is %08X (guaranteed)"
            % (label, Lid, t, dd[DD_MOVES:DD_MOVES + 16].hex(), special, j, chance, word))


def end_fight(r, label, lose=False, pose=None):
    """Fin.control with every foe at 1 HP (or the partner at 1, lose), the end box's text kept as battleMoveLearning
    leaves it (BTL_END_BOX_TEXTBUFFER, read while the battle overlay is in). pose: run once in the victory pose's
    window, the first tick MOVE_FOUGHT is filled (the BTL exit restore ran) while the box is still empty (before
    handleBattleEndBox). -> its bytes, or None when none was made."""
    from finisher_verify_common import Fin
    fin = Fin(r, r.a, {}, the_disc(), r.g.partner_type)
    box, posed = [None], []

    def hold():
        (fin.lose_hold if lose else fin.win)()
        if (pose and not posed and r.f.gstate() in BATTLE_STATES and r.g.d.read(FOUGHT_AT, 1)[0] and
                not r.g.d.read(BOX_TEXT, 1)[0]):
            posed.append(1)
            pose()
        if r.f.gstate() in BATTLE_STATES:
            b = r.g.d.read(BOX_TEXT, 0x200)
            if b[0]:
                box[0] = b.split(b"\0")[0]
    fin.control(label, hold=hold)
    if pose:
        r.check(bool(posed), "%s: the victory pose's window was caught" % label)
    return box[0]


def learn_fight(r, v, key, label, mid=None, lose=False, stock=None, pose=None):
    """The foe screen entered again (its serve rewrites CHAR_EQUIP), record 0 slot 0 set to key's move, the foe talked
    into a fight. In it: the foe is lent the move, MOVE_FOUGHT is empty (Ruling A: cleared at the start), the foe casts
    it so its L enters usedMoves; mid(L) runs; then the fight is won (or lost). stock: a slot i of the foe's row (Agumon,
    record 0, entity 2) it also equips in slot 1 and casts (its weight that of slot 0). -> dict(L, box, learned text)
    or None."""
    from verify_content import ENTITY_TABLE
    g = r.g
    g.warp(v, 0)
    g.advance(30)
    g.d.write_bytes(struct.pack("<H", pack_index(key)), CHAR_AT + 4)
    if stock is not None:
        npc0 = u32(g.d.read(ENTITY_TABLE + 4 * 2, 4))
        g.d.write_bytes(bytes([0x2E + stock]), npc0 + ENT_MOVES + 1)
        g.d.write_bytes(g.d.read(npc0 + ENT_MOVES - 4, 1), npc0 + ENT_MOVES - 3)   # movesPrio[1] = movesPrio[0]
    full_hp(g)
    if not talk_fight(r, FOE_AT):
        return None
    from finisher_verify_common import COMBAT_DATA_PTR
    g.d.write_bytes(b"\0", BOX_TEXT)
    out = None
    fs = foes(g)
    e = fs[0][0] if fs else 0
    rec = by_fighter(g).get((1, 0))
    if r.check(rec is not None and rec[4] == pack_index(key),
               "%s: the foe is lent %s (%s)" % (label, key, by_fighter(g))):
        Lid, k = rec[0], rec[2]
        r.check(not any(g.d.read(FOUGHT_AT, FOUGHT_LEN)), "%s: MOVE_FOUGHT is empty in the fight (%s)"
                % (label, g.d.read(FOUGHT_AT, 8).hex()))
        seen, hits = duel(r, e, [], [0x2E + k] + ([0x2E + stock] if stock is not None else []))
        used = g.d.read(u32(g.d.read(COMBAT_DATA_PTR, 4)) + USED_MOVES, 12).split(b"\xff")[0]
        r.check(Lid in used, "%s: the foe cast it: L %#x is in usedMoves (%s; casts %s)" % (label, Lid, used.hex(),
                                                                                         seen["foe"]))
        out = dict(L=Lid, text=g.d.read(LEARNED_STR, 32).split(b"\0")[0])
        if mid:
            mid(Lid)
    box = end_fight(r, label, lose, pose)
    if out:
        out["box"] = box
        print("MEASURE %s: L %#x, end box %r" % (label, out["L"], box), flush=True)
    return out


def learned_line(out, name):
    return bool(out and out["box"] and name + out["text"] in out["box"])


def learn_battle(a):
    """`learn_battle` (dw.vanilla.gameplay guaranteed): the partner Agumon wins against the foe casting learn_fire
    (fire, its special 0; learn = [100, 100, 100]). The lent L is a stock move the stock body would teach (asserted
    before the win). After it: learn_fire is learned, the end box holds "Learn Fire" with the stock learned text, the
    stock learned bits 0-63 are unchanged (L too), MOVE_FOUGHT is empty. Then stock_leg_learning: the replacement's
    stock half teaches a stock move the foe cast beside learn_fire."""
    from verify_content import game_text
    r, v = learn_run(a, "moves_learn_battle", odds("guaranteed"))
    g = r.g
    try:
        if v is None:
            raise RuntimeError("no row")
        idx = pack_index(LEARN_FIRE)
        stock_slots(r)
        bits = []

        def mid(Lid):
            q = struct.unpack("<Q", g.d.read(LEARNED, 8))[0] & ~bit(Lid)
            g.d.write_bytes(struct.pack("<Q", q), LEARNED)
            stock_would_teach(r, "learn_battle", Lid)
            bits.append(g.d.read(LEARNED, 8))
        r.check(not extra_bit(g, idx), "learn_fire is not learned before the fight")
        out = learn_fight(r, v, LEARN_FIRE, "learn_battle", mid=mid)
        if r.check(bool(out and bits), "the fight ran (%s)" % (out,)):
            r.check(extra_bit(g, idx) == 1, "learn_fire is learned (LEARNED_EXTRA bit %d)" % (idx - 64))
            r.check(learned_line(out, game_text(a.build, LEARN_NAMES[LEARN_FIRE])),
                    "the end box holds learn_fire's learned line (%r)" % (out["box"],))
            r.check(g.d.read(LEARNED, 8) == bits[0], "the stock learned bits 0-63 are unchanged, L %#x not learned "
                    "(%s, before %s)" % (out["L"], g.d.read(LEARNED, 8).hex(), bits[0].hex()))
            r.check(not any(g.d.read(FOUGHT_AT, FOUGHT_LEN)), "MOVE_FOUGHT is empty after (%s)"
                    % g.d.read(FOUGHT_AT, 8).hex())
            stock_leg_learning(r, v)
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves learn_battle")


def stock_leg_learning(r, v):
    """learn_battle's second fight: learn_fire now known, the foe also casts S, a fire technique of Agumon's row the
    partner does not equip, with S and L unlearned: the replacement takes the call (MOVE_FOUGHT holds L) and S is the
    one candidate, judged as the stock body judges it: S is learned with its stock line (MOVE_NAMES[S]), L is not."""
    g, d = r.g, the_disc()
    row = arena_row(g, AGUMON_T)
    equipped_techs = {row[x - 0x2E] for x in g.d.read(BASE_MOVES, 3) if 0x2E <= x < 0x3E}
    spec = d.ex(0x8012CEB4 + AGUMON_T * DD_STRIDE + 30, 3)
    i = next(i for i, m in enumerate(row) if m < 0x3A and m not in equipped_techs and m != 0 and
             d.ex(MOVE_DATA + 16 * m + 9, 1)[0] == spec[0] and d.ex(LEARN_CHANCES + 3 * m, 1)[0] > 0)
    S = row[i]
    c0 = r.counters()
    bits = []

    def mid(Lid):
        q = struct.unpack("<Q", g.d.read(LEARNED, 8))[0] & ~bit(Lid) & ~bit(S)
        g.d.write_bytes(struct.pack("<Q", q), LEARNED)
        bits.append(q)
    out = learn_fight(r, v, LEARN_FIRE, "stock leg", mid=mid, stock=i)
    if not r.check(bool(out and bits), "stock leg: the fight ran (%s)" % (out,)):
        return
    q = struct.unpack("<Q", g.d.read(LEARNED, 8))[0]
    r.check(q == bits[0] | bit(S), "stock leg: stock move S %#x is learned and nothing else (L %#x not): %016x, before "
            "%016x" % (S, out["L"], q, bits[0]))
    name = g.d.read(u32(g.d.read(MOVE_NAMES + 4 * S, 4)), 32).split(b"\0")[0]
    r.check(learned_line(out, name), "stock leg: the end box holds S's stock line %r (%r)" % (name, out["box"]))
    c1 = r.counters()
    took = c1.get("content.move.learn", 0) - c0.get("content.move.learn", 0)
    dec = c1.get("content.move.learn_declined", 0) - c0.get("content.move.learn_declined", 0)
    r.check(took == 1 and dec == 0, "stock leg: the replacement took the call (learn +%d, learn_declined +%d)"
            % (took, dec))


def learn_refused(a):
    """`learn_refused` (the stock odds): five fights against the foe, each with nothing learned (the stock bits 0-63 and
    the pack bits unchanged) and no learned line in the end box: learn_fire lost (MOVE_FOUGHT keeps its L until the next
    fight's start, Ruling A); learn_zero (learn = [0, 0, 0]); learn_ice (ice: none of Agumon's specials); Gabumon
    against learn_fire (fire is its special 2, but not a learner: its list lacks Spit Fire); learn_fire already known.
    The loss's stock route can evolve Agumon into Bakemon (10%, GAME.md 7.15), which teaches its own move: then that one
    bit is allowed and Agumon is set up again."""
    from verify_content import AGUMON, setup
    r, v = learn_run(a, "moves_learn_refused")
    g = r.g
    d = the_disc()
    try:
        if v is None:
            raise RuntimeError("no row")
        def refused(label, key, lose=False):
            before = (g.d.read(LEARNED, 8), g.d.read(EXTRA_AT, 8))
            out = learn_fight(r, v, key, label, lose=lose)
            if not r.check(out is not None, "%s: the fight ran" % label):
                return None
            after = (g.d.read(LEARNED, 8), g.d.read(EXTRA_AT, 8))
            t = g.partner_type
            if lose and t != AGUMON:
                # The stock loss route, not battle learning: script 212's section 0x48 (a life lost) rolls
                # randomLimit(100) <= 9 for a Rookie Agumon and evolves it into Bakemon (37) through routine 10, and
                # the evolution teaches the new form its move (evl.c:1418-1449): Static Elect (12). docs/GAME.md 7.15.
                q0, q1 = (struct.unpack("<Q", x)[0] for x in (before[0], after[0]))
                new = [i for i in range(64) if (q1 & ~q0) >> i & 1]
                row = d.ex(0x8012CEB4 + t * DD_STRIDE + DD_MOVES, 16)
                print("MEASURE %s: the loss route evolved the partner into %d, new stock bits %s" % (label, t, new),
                      flush=True)
                r.check(t == BAKEMON and q1 & q0 == q0 and new == [STATIC_ELECT] and new[0] in row and new[0] != out["L"]
                        and after[1] == before[1],
                        "%s: nothing is learned but the loss route's Bakemon move (partner %d, stock %s, pack %s; "
                        "before %s, %s)" % (label, t, after[0].hex(), after[1].hex(), before[0].hex(), before[1].hex()))
            else:
                r.check(after == before, "%s: nothing is learned (stock %s, pack %s; before %s, %s)"
                        % (label, after[0].hex(), after[1].hex(), before[0].hex(), before[1].hex()))
            r.check(not (out["box"] and out["text"] in out["box"]), "%s: the end box has no learned line (%r)"
                    % (label, out["box"]))
            return out
        out = refused("lost", LEARN_FIRE, lose=True)
        if out:
            got = g.d.read(FOUGHT_AT, 8)
            r.check(got[0] == 1 and got[4] == out["L"] and struct.unpack_from("<H", got, 6)[0] == pack_index(LEARN_FIRE),
                    "lost: MOVE_FOUGHT keeps {L, learn_fire} until the next start (%s)" % got.hex())
        if g.partner_type != AGUMON:                        # the loss route's Bakemon roll: Agumon again
            setup(g, AGUMON)
        refused("learn = [0, 0, 0]", LEARN_ZERO)            # its fight asserts MOVE_FOUGHT empty at the start
        dd = lambda t: d.ex(0x8012CEB4 + t * DD_STRIDE + 30, 3)
        r.check(4 not in dd(AGUMON), "ice is none of Agumon's specials (%s)" % dd(AGUMON).hex())
        refused("ice", LEARN_ICE)
        setup(g, GABUMON)
        r.check(0 in dd(GABUMON) and 2 not in d.ex(0x8012CEB4 + GABUMON * DD_STRIDE + DD_MOVES, 16),
                "Gabumon: fire is one of its specials (%s), Spit Fire not in its list" % dd(GABUMON).hex())
        refused("Gabumon", LEARN_FIRE)
        setup(g, AGUMON)
        r.check(teach(r, LEARN_FIRE) == pack_index(LEARN_FIRE), "learn_fire taught")
        refused("already known", LEARN_FIRE)
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves learn_refused")


def learn_gameplay(a):
    """`learn_gameplay`: dw.vanilla.gameplay guaranteed (limit 1): the foe casts learn_one (learn = [1, 1, 1]), won: it is
    learned, with its line. Its MOVE_FOUGHT entry is doubled before the learning (a second L for the same index, in
    usedMoves too, as two species lent it): one pack roll (content.move.learn_roll), one candidate. Then a launch with the odds normal (the stock word): a stock fight with no pack move lent,
    won: the replacement declines (content.move.learn_declined rises, content.move.learn does not)."""
    from verify_content import game_text
    r, v = learn_run(a, "moves_learn_gameplay", odds("guaranteed"))
    g = r.g
    try:
        if v is None:
            raise RuntimeError("no row")
        idx = pack_index(LEARN_ONE)
        r.check(u32(g.d.read(LIMIT_WORD, 4)) == 0x24040001, "the limit word is guaranteed's (%08X)"
                % u32(g.d.read(LIMIT_WORD, 4)))
        dup = []

        def pose():
            """learn_one fought as two Ls, as when two species were lent it: a second MOVE_FOUGHT entry, L2 -> the same
            index, and L2 in usedMoves, before battleMoveLearning runs."""
            from finisher_verify_common import COMBAT_DATA_PTR
            n = g.d.read(FOUGHT_AT, 1)[0]
            L1, index = struct.unpack_from("<BxH", g.d.read(FOUGHT_AT + 4, 4))
            used_at = u32(g.d.read(COMBAT_DATA_PTR, 4)) + USED_MOVES
            used = g.d.read(used_at, 12).split(b"\xff")[0]
            L2 = next(x for x in range(1, 0x3A) if x != L1 and x not in used)
            g.d.write_bytes(struct.pack("<BxH", L2, index), FOUGHT_AT + 4 + 4 * n)
            g.d.write_bytes(bytes([n + 1]), FOUGHT_AT)
            g.d.write_bytes(bytes([L2, 0xFF]), used_at + len(used))
            dup.extend([L1, L2, index, r.counters().get("content.move.learn_roll", 0)])
        out = learn_fight(r, v, LEARN_ONE, "guaranteed", pose=pose)
        if r.check(out is not None, "the fight ran"):
            r.check(extra_bit(g, idx) == 1 and learned_line(out, game_text(a.build, LEARN_NAMES[LEARN_ONE])),
                    "learn_one is learned, with its line (%r)" % (out["box"],))
            rolls = r.counters().get("content.move.learn_roll", 0) - dup[3] if dup else None
            r.check(dup and dup[2] == idx and rolls == 1, "learn_one fought as two Ls (%s): one pack roll (%s)"
                    % (dup[:3], rolls))
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    fails = list(r.fails)
    pack_finish(r, "moves learn_gameplay (guaranteed)")
    a.port += 1
    r = pack_run(a, "moves_learn_gameplay_normal", state=odds("normal"))
    r.fails[:0] = fails
    g = r.g
    try:
        r.check(u32(g.d.read(LIMIT_WORD, 4)) == 0x24040064, "the limit word is the stock one (%08X)"
                % u32(g.d.read(LIMIT_WORD, 4)))
        c0 = r.counters()
        if r.check(r.battle(), "a stock battle starts"):
            r.check(not records(g), "no pack move is lent (%s)" % records(g))
            win_out(r, "won")
            c1 = r.counters()
            dec = c1.get("content.move.learn_declined", 0) - c0.get("content.move.learn_declined", 0)
            took = c1.get("content.move.learn", 0) - c0.get("content.move.learn", 0)
            r.check(dec >= 1 and took == 0, "the replacement declined (learn_declined +%d, learn +%d)" % (dec, took))
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves learn_gameplay")


def learn_savestate_nopack(a):
    """`learn_savestate_nopack` (Ruling B; guaranteed): the foe casts learn_fire, its L a stock move the stock body would
    teach (asserted before the win). Then savestate_nopack's backstop: the stored registry hash zeroed, saved and loaded
    in one session, so the block is refilled from another pack set's (content.savestate_other_packs). Then the foe's
    record names a move index this session does not have (UNKNOWN_INDEX), which the exit copies into MOVE_FOUGHT: the
    pack move is unknown. Won: the rows are at rest, nothing is learned (stock L included), no learned line, MOVE_FOUGHT
    is empty, no ERROR in the log since the load, and the game runs on."""
    r, v = learn_run(a, "moves_learn_savestate_nopack", odds("guaranteed"))
    g = r.g
    try:
        if v is None:
            raise RuntimeError("no row")
        stock_slots(r)
        row = arena_row(g, AGUMON_T)
        state = {}

        def mid(Lid):
            q = struct.unpack("<Q", g.d.read(LEARNED, 8))[0] & ~bit(Lid)
            g.d.write_bytes(struct.pack("<Q", q), LEARNED)
            stock_would_teach(r, "savestate", Lid)
            c0 = r.counters()
            hash_at = ARENA + L["CONTENT_OFF_REGISTRY_HASH"]
            mine, recs = g.d.read(hash_at, 32), records(g)
            g.d.write_bytes(bytes(32), hash_at)
            g.savestate("save", 3)
            g.savestate("load", 3)
            g.advance(30)
            r.check(r.counters().get("content.savestate_other_packs", 0) - c0.get("content.savestate_other_packs", 0)
                    == 1 and g.d.read(hash_at, 32) == mine and records(g) == recs,
                    "the loaded block was another set's: refilled and counted, the records kept")
            n = [i for i, rec in enumerate(records(g), 1) if rec[5] == 1]
            if r.check(len(n) == 1, "one foe record (%s)" % records(g)):
                g.d.write_bytes(struct.pack("<H", UNKNOWN_INDEX), LEND_AT + 16 * n[0] + 4)
            state.update(bits=g.d.read(LEARNED, 8), extra=g.d.read(EXTRA_AT, 8),
                         log=os.path.getsize(r.log))
        out = learn_fight(r, v, LEARN_FIRE, "savestate", mid=mid)
        if r.check(bool(out and state), "the fight ran (%s)" % (out,)):
            d = the_disc()
            r.check(not records(g) and g.d.read(MOVE_DATA, 122 * 16) == d.ex(MOVE_DATA, 122 * 16) and
                    g.d.read(MOVE_NAMES, 122 * 4) == d.ex(MOVE_NAMES, 122 * 4) and arena_row(g, AGUMON_T) == row,
                    "the rows are at rest: no record, MOVE_DATA and MOVE_NAMES the disc's, Agumon's row (%s)"
                    % arena_row(g, AGUMON_T).hex())
            r.check(g.d.read(LEARNED, 8) == state["bits"] and g.d.read(EXTRA_AT, 8) == state["extra"],
                    "nothing is learned: stock move L %#x not, the unknown pack move not (%s, %s)"
                    % (out["L"], g.d.read(LEARNED, 8).hex(), g.d.read(EXTRA_AT, 8).hex()))
            r.check(not (out["box"] and out["text"] in out["box"]), "no learned line (%r)" % (out["box"],))
            r.check(not any(g.d.read(FOUGHT_AT, FOUGHT_LEN)), "MOVE_FOUGHT is empty after (%s)"
                    % g.d.read(FOUGHT_AT, 8).hex())
            with open(r.log, "rb") as fh:
                fh.seek(state["log"])
                tail = fh.read().decode("utf-8", "replace")
            r.check("ERROR" not in tail, "no ERROR in the log since the load (%s)"
                    % [x for x in tail.splitlines() if "ERROR" in x][:3])
            g.advance(60)
            r.check(r.f.gstate() == 0, "the game runs on (state %d)" % r.f.gstate())
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves learn_savestate_nopack")


def learn_savestate_pose(a):
    """`learn_savestate_pose` (the controller's ruling on Task 2's concern 1; guaranteed): the foe casts learn_fire, its
    L a stock move the stock body would teach (asserted before the win). Won, and in the victory pose's window (the BTL
    exit restore has filled MOVE_FOUGHT, handleBattleEndBox has not run): savestate_nopack's backstop, the stored
    registry hash zeroed, saved and loaded in one session (content.savestate_other_packs + 1). MOVE_FOUGHT is kept across
    the refill with its index replaced by the never-loaded one: {L, 0xFFFF}. Then: the stock move L is not learned,
    learn_fire is not learned, no learned line, MOVE_FOUGHT empty, no ERROR in the log since the load."""
    r, v = learn_run(a, "moves_learn_savestate_pose", odds("guaranteed"))
    g = r.g
    try:
        if v is None:
            raise RuntimeError("no row")
        stock_slots(r)
        state = {}

        def mid(Lid):
            q = struct.unpack("<Q", g.d.read(LEARNED, 8))[0] & ~bit(Lid)
            g.d.write_bytes(struct.pack("<Q", q), LEARNED)
            stock_would_teach(r, "pose", Lid)
            state.update(L=Lid, bits=g.d.read(LEARNED, 8))

        def pose():
            got = g.d.read(FOUGHT_AT, 8)
            r.check(got[0] == 1 and got[4] == state.get("L") and
                    struct.unpack_from("<H", got, 6)[0] == pack_index(LEARN_FIRE),
                    "pose: the exit restore filled MOVE_FOUGHT with {L, learn_fire} (%s)" % got.hex())
            c0 = r.counters()
            hash_at = ARENA + L["CONTENT_OFF_REGISTRY_HASH"]
            mine = g.d.read(hash_at, 32)
            g.d.write_bytes(bytes(32), hash_at)
            g.savestate("save", 3)
            g.savestate("load", 3)
            state.update(log=os.path.getsize(r.log), extra=g.d.read(EXTRA_AT, 8))
            got = g.d.read(FOUGHT_AT, 8)
            r.check(r.counters().get("content.savestate_other_packs", 0) - c0.get("content.savestate_other_packs", 0)
                    == 1 and g.d.read(hash_at, 32) == mine, "pose: the loaded block was another set's: refilled, counted")
            r.check(not g.d.read(BOX_TEXT, 1)[0], "pose: the state was taken before handleBattleEndBox (box empty)")
            r.check(got[0] == 1 and got[4] == state.get("L") and struct.unpack_from("<H", got, 6)[0] == UNKNOWN_INDEX,
                    "pose: MOVE_FOUGHT is kept across the refill as {L %s, %#x} (%s)"
                    % (state.get("L"), UNKNOWN_INDEX, got.hex()))
        out = learn_fight(r, v, LEARN_FIRE, "pose", mid=mid, pose=pose)
        if r.check(bool(out and "log" in state), "the fight ran and the pose was saved and loaded (%s)" % (out,)):
            r.check(g.d.read(LEARNED, 8) == state["bits"], "the stock move L %#x is not learned (%s, before %s)"
                    % (out["L"], g.d.read(LEARNED, 8).hex(), state["bits"].hex()))
            r.check(not extra_bit(g, pack_index(LEARN_FIRE)) and g.d.read(EXTRA_AT, 8) == state["extra"],
                    "the pack move is not learned (%s)" % g.d.read(EXTRA_AT, 8).hex())
            r.check(not (out["box"] and out["text"] in out["box"]), "no learned line (%r)" % (out["box"],))
            r.check(not any(g.d.read(FOUGHT_AT, FOUGHT_LEN)), "MOVE_FOUGHT is empty after (%s)"
                    % g.d.read(FOUGHT_AT, 8).hex())
            with open(r.log, "rb") as fh:
                fh.seek(state["log"])
                tail = fh.read().decode("utf-8", "replace")
            r.check("ERROR" not in tail, "no ERROR in the log since the load (%s)"
                    % [x for x in tail.splitlines() if "ERROR" in x][:3])
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "moves learn_savestate_pose")


# ---- dw.moves, the port's own moves (Part 9 Phase C Task 2) ---------------------------------------------------------
MOVES_PACK = os.path.join(ROOT, "mods", "preloaded", "packages", "dw.moves", "1.0.0", "moves-pack")
# Each dw.moves move by the partner that casts it: a Rookie where its raisable learners hold one (Agumon, Betamon,
# Patamon, Kunemon), else a learner for as many as it can (Kabuterimon, Garurumon, Andromon). Checked against
# content_check's learners lines at run time.
CAST_GROUPS = ((3, ("ember_volley",)), (4, ("frost_burst",)), (31, ("rapid_jab", "gale_spiral")),
               (32, ("static_tempest", "thorn_barrage")), (19, ("sunflare_lance", "bramble_snare")),
               (22, ("glacier_lance",)), (40, ("meteor_fist", "arc_cannon", "pulse_driver")))
LEVEL, ROOKIE = 29, 3          # DigimonPara.level (include/dw/params.h): 3 a Rookie
CAST_AT = PARTNER + 0x50       # stats.current.unk1: tech + 0x100 at each of its casts (battle_main.c:2564)


def dwmoves_learners(build):
    """content_check's learners lines for dw.moves over the disc -> {move name: {stock Digimon id}}."""
    import subprocess
    digimon = stock_names(build)[1]
    with tempfile.TemporaryDirectory() as tmp:
        out = subprocess.run([os.path.join(build, "content_check.exe"), "check", tmp, "--pack", MOVES_PACK, "--disc",
                              os.path.join(ROOT, "disc", "Digimon World (USA).bin")], capture_output=True, text=True)
    return {k: {digimon.index(w.split("/")[1]) for w in who.split(", ")}
            for k, who in re.findall(r"(?m)^learners: dw\.moves:move/(\w+): (.*)$", out.stdout + out.stderr)}


PARA = 0x80138460              # PARTNER_PARA: condition u32 +0, poopLevel i16 +0x18, poopingTimer +0x20 (params.h)
UI_BOX_DATA = 0x8013D390       # UIBoxData[6], 0x24 B each, state i16 at +0x12 (include/dw/ui.h)


def no_poop(g):
    """fresh() (and so force()) leaves poopLevel 0: the next field tick sets the poop bit 8 with poopingTimer =
    (discipline + 20) * 12, each battle takes 400 off it, and at 0 the partner's wild poop (state 7) holds the Tamer in
    state 6 until it is close (partner_impl.c:1671-1675, tamer.c:943-944, partner.c:593-631,971-994). poopLevel 9999 and
    the bit cleared: no poop in a dwmoves run (ruling R6: fresh() has callers in other tools, so here)."""
    g.d.write_bytes(struct.pack("<h", 9999), PARA + 0x18)
    g.d.write_bytes(struct.pack("<I", u32(g.d.read(PARA, 4)) & ~8), PARA)


def no_control(r, label):
    """A fight that never handed control back: what holds the Tamer, logged, and the screenshot copied out of the run
    folder (the next launch wipes it) into <build>/verify_content/dwmoves_no_control."""
    from field_drive import ACTIVE_INSTRUCTION, IS_SCRIPT_PAUSED
    g, rd = r.g, r.g.d.read
    cond, (timer,) = u32(rd(PARA, 4)), struct.unpack("<h", rd(PARA + 0x20, 2))
    boxes = [struct.unpack("<h", rd(UI_BOX_DATA + 0x24 * i + 0x12, 2))[0] for i in range(6)]
    print("MEASURE %s: no control: partner %d, partner_state %d sub %d, tamer_state %d, game state %d, poop bit %d, "
          "poopingTimer %d, poopLevel %d, IS_SCRIPT_PAUSED %d, active op %#x, UI box states %s"
          % (label, g.partner_type, g.partner_state, g.partner_sub_state, g.tamer_state, r.f.gstate(), cond >> 3 & 1,
             timer, g.poop_level, r.f.i32(IS_SCRIPT_PAUSED), rd(ACTIVE_INSTRUCTION, 1)[0], boxes), flush=True)
    keep = os.path.join(r.a.build, "verify_content", "dwmoves_no_control")
    kept = os.path.join(keep, "%s_%s.png" % (os.path.basename(r.out), label))
    shot = r.shot(label + "_no_control")      # the path comes back even when no shot was written
    if os.path.isfile(shot):
        os.makedirs(keep, exist_ok=True)
        shutil.copyfile(shot, kept)
        print("MEASURE %s: no control: shot %s" % (label, kept), flush=True)
    else:
        print("MEASURE %s: no control: no screenshot was written" % label, flush=True)


def field_fight(r, timeout=150):
    """Run.battle's walk into a wild Digimon of the battle room, waiting out startBattle's transient state 1 as
    talk_fight does: the load or setup (3 or 2), then the fight's 1."""
    from field_drive import BATTLE, PARTNER_MAX_HP
    from verify_content import BATTLE_ROOM
    from verify_roster_training import fresh
    g, f = r.g, r.f
    g.warp(BATTLE_ROOM)
    fresh(g)
    no_poop(g)
    g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)
    end = time.time() + timeout
    while time.time() < end and f.gstate() not in BATTLE:
        npcs = [n for n in map(f.npc, range(8)) if n and n["on_map"] and n["pos"]]
        if npcs:
            e = npcs[0]["pos"]
            f.go((e[0], e[2]), lambda: f.gstate() in BATTLE, limit=20)
        else:
            time.sleep(0.5)
    return (f.gstate() in BATTLE and f.wait_for(lambda: f.gstate() in (2, 3), 90)
            and f.wait_for(lambda: f.gstate() == 1, 90))


def disarm_foes(r):
    """Every foe's four equipped moves emptied once the fight is on, then 2 s for a queued cast to end: only the partner
    can lower a foe's HP. Armed, two wild Rockmon lowered each other's: the control saw 10 falls in 30 s once, 0 once
    [run 2026-12-13]."""
    for p, _t in foes(r.g):
        r.g.d.write_bytes(b"\xff" * 4, p + ENT_MOVES)
    time.sleep(2)


def idle_falls(r, secs=30):
    """The control: the partner with no move equipped in a field fight, the foes disarmed, the foe's HP held at 9000 for
    secs: how often it fell (a move's damage events mean nothing unless this is 0). Then the Tamer runs: the foe never
    falls."""
    from finisher_verify_common import Fin
    g = r.g
    set_moves(r, [0xFF] * 3)
    full_hp(g)
    need(r, field_fight(r), "the control: a field fight starts with no move equipped")
    fs = foes(g)
    need(r, bool(fs), "the control: a foe (%s)" % fs)
    disarm_foes(r)
    at, falls = fs[0][0] + 0x4C, 0
    g.d.write_bytes(struct.pack("<h", 9000), at)
    t0 = time.time()
    end = t0 + secs
    while time.time() < end and r.f.gstate() in BATTLE_STATES:
        if struct.unpack("<h", g.d.read(at, 2))[0] < 9000:
            falls += 1
            g.d.write_bytes(struct.pack("<h", 9000), at)
        g.d.write_bytes(struct.pack("<h", 9000), PARTNER + 0x4C)
        time.sleep(0.02)
    print("MEASURE control: no move equipped, the foe's HP fell %d times in %.1f s" % (falls, time.time() - t0),
          flush=True)
    r.check(falls == 0, "the control: with no move equipped the foe's HP never falls (%d)" % falls)
    fin = Fin(r, r.a, {}, the_disc(), g.partner_type)
    fin.flee("the control")
    if not fin.control("the control fled"):
        no_control(r, "control")
        raise RuntimeError("the control fight is over")


def cast_alone(r, t, m, stock_moves):
    """Move m (a gen_moves.MOVES entry) alone in slot 0 of partner t in a field fight: lent; its slot's animation is
    A's from the partner's own table; the EFE slot of 0x100 + L holds E's effect; the foes disarmed, the partner's
    cast record reads 0x100 + L with a damage event on the foe; won, all at rest."""
    import gen_moves
    from finisher_verify_common import COMBAT_DATA_PTR
    g, key = r.g, m["key"]
    ok, rest, idx, c0 = battle_with(r, {0: gen_moves.move_key(key)}, start=lambda: field_fight(r))
    need(r, ok, "%s: partner %d is in a field fight" % (key, t))
    # -1 as the fight starts, as factory_fight resets ENT_CAST: a record read later is a cast of this fight, never a
    # past fight's (reset just before the duel, a cast already playing had written its record and none showed)
    g.d.write_bytes(b"\xff\xff", CAST_AT)
    rec = records(g)
    need(r, len(rec) == 1 and rec[0][4] == idx.get(0) and rec[0][1] == t and rec[0][5:7] == (0, 0),
         "%s: lent to partner %d from slot 0 (%s)" % (key, t, rec))
    Lid, k = rec[0][0], rec[0][2]
    a_id, row = stock_moves.index(m["animation"]), list(rest["row"])
    need(r, a_id in row, "%s: partner %d's row holds A, %s (%#x) (%s)" % (key, t, m["animation"], a_id,
                                                                     rest["row"].hex()))
    ptr = u32(g.d.read(PARTNER + ENT_ANIM, 4))
    e_new = (u32(g.d.read(ptr + 4 * (0x2E + k), 4)) + ptr - rest["anim"]) & 0xFFFFFFFF   # in the model's terms
    e_a = u32(g.d.read(rest["anim"] + 4 * (0x2E + row.index(a_id)), 4))
    r.check(e_new == e_a, "%s: animation %#x plays %s's (the model's entry %#x; animPtr %08X)"
            % (key, 0x2E + k, m["animation"], 0x2E + row.index(a_id), ptr))
    e_id = stock_moves.index(m["effect"])         # E: its EFEDAT entry, as served for 0x100 + L
    served_effect(r, "%s serves %s" % (key, m["effect"]), Lid, the_disc().read("EFEDAT.EFE")[e_id * 0x5000:][:0x5000])
    fs = foes(g)
    need(r, bool(fs), "%s: a foe (%s)" % (key, fs))
    disarm_foes(r)
    casts = set()
    seen, hits = duel(r, fs[0][0], [0x2E + k], [], tick=lambda: casts.add(r.i16(CAST_AT)))
    used = g.d.read(u32(g.d.read(COMBAT_DATA_PTR, 4)) + USED_MOVES, 12).split(b"\xff")[0]
    n = hits["partner"].get(0x2E + k, 0)
    print("MEASURE %s: partner %d, hits %d (L %#x, animation %#x, %d casts; cast records %s, usedMoves %s)"
          % (key, t, n, Lid, 0x2E + k, seen["partner"].get(0x2E + k, 0), sorted(hex(c) for c in casts), used.hex()),
          flush=True)
    r.check(0x100 + Lid in casts and n >= 1, "%s: partner %d cast its L %#x with %d damage events on the foe"
            % (key, t, Lid, n))
    if not win_out(r, "%s won" % key):
        no_control(r, key)
    at_rest(r, "%s after the fight" % key, rest, idx)


def dwmoves_cast(a):
    """`dwmoves_cast` (dw.moves on by mods/state.toml, no packs): a launch per CAST_GROUPS partner, a raisable learner
    of its moves (a Rookie where one learns it). The first launch first fights a control with no move equipped: the
    foe's HP never falls. Then each move alone (cast_alone; alone and the foes disarmed, so a damage event is that
    move's): taught, equipped, a field fight; lent, its slot plays A's animation, its EFE slot holds E's effect, the
    partner's cast record (stats.current.unk1) reads 0x100 + L with a damage event on the foe; won, control back, all
    at rest, no lend failed. usedMoves is printed: the game records only foes' casts there (battle_main.c:2545-2561)."""
    import gen_moves
    from verify_content import PKG, setup
    a.roster = False
    moves = {m["key"]: m for m in gen_moves.MOVES}
    assert sorted(k for _t, ks in CAST_GROUPS for k in ks) == sorted(moves)
    learners, stock_moves = dwmoves_learners(a.build), stock_names(a.build)[0]
    level = lambda t: the_disc().ex(0x8012CEB4 + t * DD_STRIDE + LEVEL, 1)[0]
    r = None
    for t, keys in CAST_GROUPS:
        name = "dwmoves_cast_%d" % t
        first = r is None
        r = MovesRun(a, name, PKG("dw.moves", "moves")) if first else relaunch(r, a, name, PKG("dw.moves", "moves"))
        for k in keys:
            who = {x for x in learners.get(k, ()) if 1 <= x <= 65}
            rookies = {x for x in who if level(x) == ROOKIE}
            r.check(t in (rookies or who), "%s: partner %d is a raisable learner%s (%s)"
                    % (k, t, ", a Rookie" if rookies else " (no Rookie learns it)", sorted(rookies or who)))
        try:
            need(r, r.wait_filled(), "dw.content filled the arena")
            r.f.enter()
            setup(r.g, t)
            no_poop(r.g)
            if first:
                idle_falls(r)
        except Exception as ex:
            r.check(False, "%s: exception: %r" % (name, ex))
            continue
        for k in keys:
            try:
                cast_alone(r, t, moves[k], stock_moves)
            except Exception as ex:
                r.check(False, "%s: exception: %r" % (k, ex))
    return r.finish("moves dwmoves_cast")


def dwmoves_off(a):
    """`dwmoves_off` (Review Focus 1): with dw.moves on (mods/state.toml), Agumon with stock 0x2F and 0x30 in slots 0
    and 2 and ember_volley in slot 1, Save Anywhere: the card's slot 1 is 0xFF (no Ruling M9 fill: a stock move beside
    it), the record has the moves_equipped and moves_learned lines. Relaunched with dw.moves inactive: it is not loaded,
    Continue plays (slot 1 0xFF, a field fight won with slots 0 and 2, the foes disarmed), saved again the entry keeps
    both lines. Relaunched with it on: ember_volley is learned again and equipped in slot 1. A Meteor Disk (a pack
    item) given before the first save is in the bag again after the last relaunch (never lose an item)."""
    import gen_moves
    from verify_content import PKG, bound_value, land_moves, save_anywhere as save, setup
    from verify_items import give
    a.roster = False
    key, on = gen_moves.move_key("ember_volley"), SAVE_ANYWHERE + PKG("dw.moves", "moves")
    disk = "dw.moves:item/meteor_fist_disk"
    want = ["1 dw.moves ember_volley"]
    r = MovesRun(a, "dwmoves_off", on)
    try:
        need(r, r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        if r.g.partner_type != AGUMON_T:
            setup(r.g, AGUMON_T)
        no_poop(r.g)
        i = equip_pack(r, {0: 0x2F, 1: key, 2: 0x30}).get(1)
        need(r, i, "ember_volley taught and equipped in slot 1")
        got = give(r, disk, 1)
        need(r, isinstance(got, tuple), "%s given (%s)" % (disk, got))
        s0, _rec = save(r)
        e = newest_entry(r.cards)
        need(r, s0[P_MOVES:P_MOVES + 3] == bytes([0x2F, 0xFF, 0x30]) and lines(e) == want and key in learned_keys(e),
             "saved with dw.moves: the card's slots %s (2f ff 30), moves_equipped %s, moves_learned %s"
             % (s0[P_MOVES:P_MOVES + 3].hex(), lines(e), e.get("moves_learned")))
        r = relaunch(r, a, "dwmoves_off_none", SAVE_ANYWHERE)
        need(r, r.wait_filled(), "the relaunch with dw.moves off filled the arena")
        r.f.enter()
        g = r.g
        need(r, "pack dw.moves" not in r.report(), "dw.moves is not loaded")
        full_hp(g)
        need(r, g.partner_type == AGUMON_T and not r.counters().get("content.save.refused") and
             g.d.read(BASE_MOVES, 3) == bytes([0x2F, 0xFF, 0x30]) and equipped(r) == [0, 0, 0],
             "Continue is not refused: Agumon, slot 1 reads 0xFF (%d, %s, %s)"
             % (g.partner_type, g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
        need(r, field_fight(r), "a field fight starts with dw.moves off")
        need(r, foes(g), "the fight has a foe")
        disarm_foes(r)
        seen, hits = land_moves(r, AGUMON_T, [0x2F, 0x30], equip=False, timeout=240)
        print("MEASURE dw.moves off: casts %s, damage events %s" % (seen, hits), flush=True)
        r.check(all(seen.get(x) and hits.get(x) for x in (0x2F, 0x30)),
                "dw.moves off: slots 0 and 2 cast with damage events (%s, %s)" % (seen, hits))
        if not win_out(r, "won with dw.moves off"):
            no_control(r, "off")
            raise RuntimeError("the fight never ended (partner %d)" % g.partner_type)
        s1, _rec = save(r)
        e = newest_entry(r.cards)
        need(r, e.get("checksum") == struct.unpack_from("<I", s1, 0x4FC)[0] and lines(e) == want and
             key in learned_keys(e) and s1[P_MOVES:P_MOVES + 3] == bytes([0x2F, 0xFF, 0x30]),
             "saved again with dw.moves off: slot 1 0xFF (%s), the entry keeps moves_equipped %s and moves_learned %s"
             % (s1[P_MOVES:P_MOVES + 3].hex(), lines(e), e.get("moves_learned")))
        r = relaunch(r, a, "dwmoves_off_back", on)
        need(r, r.wait_filled(), "the relaunch with dw.moves back filled the arena")
        r.f.enter()
        g = r.g
        need(r, extra_bit(g, i) == 1 and g.d.read(BASE_MOVES, 3) == bytes([0x2F, 0xFF, 0x30]) and
             equipped(r) == [0, i, 0], "dw.moves back: ember_volley (%d) learned again (%d) and equipped in slot 1 "
             "(%s, %s)" % (i, extra_bit(g, i), g.d.read(BASE_MOVES, 3).hex(), equipped(r)))
        v, bag = bound_value(r.log, disk), r.f.bag()
        r.check(v is not None and bag[:30].count(v) == 1 and bag[30 + bag[:30].index(v)] == 1,
                "dw.moves back: the bag holds %s (item value %s) x1 (%s)" % (disk, v, bag[:60].hex()))
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return r.finish("moves dwmoves_off")


# ---- the Abandoned Factory teaches dw.moves' mech moves (Part 9 Phase C Task 3) --------------------------------------
AFAC2_KEY = "dw.factory:map/afac2"
ANDROMON, DEVIMON = 40, 6      # specials 5 (mech), 1, 2 and 1, 2, 4 (the disc's rows)
GUARDROMON_T, SERVED_RECORDS = 92, 4   # AFAC2's regulars, records 0-3; the first pair (0 and 1) fights at FOE_AT
GUARDROMON_TOP = 35            # Guardromon's largest built weight: what the serve gives its listed slot 3
FIGHTER, F_COOLDOWN, F_FLAGS, F_QUEUED = 0x168, 0x28, 0x34, 0x38   # CombatData.fighter[4] (include/dw/combat.h)
F_BUSY = 0x20 | 0x40           # FIGHTER_FLAG_ATTACKING | FIGHTER_FLAG_TRANSFORMING (a move queued or playing)
ENT_PRIO, ENT_CUR_HP, ENT_CAST, ENT_CHARGE = ENT_MOVES - 4, ENT_MOVES + 8, ENT_MOVES + 0xC, ENT_MOVES + 0x12
# stats.base.movesPrio, stats.current HP (MP after it), the cast record unk1 (tech + 0x100 per cast,
# battle_main.c:2564), chargeMode


def foe_dump(r, label):
    """Each foe's fight state: HP, MP, cast record, chargeMode, movesPrio and moves; its FighterData flags, cooldown,
    queued animation (a diagnostic)."""
    from finisher_verify_common import COMBAT_DATA_PTR
    g = r.g
    cd = u32(g.d.read(COMBAT_DATA_PTR, 4))
    out = []
    for i, (p, _t) in enumerate(foes(g), 1):
        hp, mp, rec = struct.unpack("<hhh", g.d.read(p + ENT_CUR_HP, 6))
        fd = cd + FIGHTER * i
        out.append("foe %d hp %d mp %d cast %#x charge %d prio %s moves %s flags %#x cooldown %d queued %#x"
                   % (i, hp, mp, rec, g.d.read(p + ENT_CHARGE, 1)[0], g.d.read(p + ENT_PRIO, 4).hex(),
                      g.d.read(p + 0x44, 4).hex(),
                      struct.unpack("<H", g.d.read(fd + F_FLAGS, 2))[0],
                      struct.unpack("<h", g.d.read(fd + F_COOLDOWN, 2))[0], g.d.read(fd + F_QUEUED, 1)[0]))
    print("MEASURE %s: game state %d; %s" % (label, r.f.gstate(), "; ".join(out)), flush=True)


def factory_fight(r, v, label):
    """AFAC2 (row v) entered: its serve names arc_cannon in records 0-3 slot 3 of CHAR_EQUIP. The first Guardromon pair
    talked into its fight: both are lent the move in slot 3 with one L (its name Arc Cannon). Then the partner holds
    its moves and each foe keeps only slot 3 (movesPrio 0, 0, 0, 35; once no stock move is queued, slots 0-2 emptied):
    the foes cast it with damage events on the partner, their cast records show nothing else, and its L enters
    usedMoves. Then won. -> dict(L, index, before, text, box)."""
    from finisher_verify_common import COMBAT_DATA_PTR
    g = r.g
    g.warp(v, 0)
    need(r, r.f.wait_for(lambda: r.f.screen() == v and g.tamer_state == 0, 120), "%s: on AFAC2 (row %d)" % (label, v))
    g.advance(30)
    char = g.d.read(CHAR_AT, CHAR_LEN)
    head, slots = struct.unpack_from("<H", char)[0], struct.unpack_from("<32H", char, 4)
    idx = slots[3]
    want = [0, 0, 0, idx] * SERVED_RECORDS + [0] * (32 - 4 * SERVED_RECORDS)
    need(r, head == v and idx >= 64 and list(slots) == want,
         "%s: CHAR_EQUIP holds AFAC2's row and records 0-3 slot 3 alone (%s)" % (label, char.hex()))
    no_poop(g)
    full_hp(g)
    need(r, talk_fight(r, FOE_AT), "%s: the pair's fight starts" % label)
    g.d.write_bytes(b"\0", BOX_TEXT)
    fs = foes(g)
    need(r, [t for _p, t in fs] == [GUARDROMON_T] * 2, "%s: the fight is the Guardromon pair (%s)" % (label, fs))
    lent = sorted(x for x in records(g) if x[4] == idx)
    need(r, len(lent) == 2 and len({x[0] for x in lent}) == 1 and {x[6] for x in lent} == {3}
         and len({x[5] for x in lent}) == 2 and {x[1] for x in lent} == {GUARDROMON_T},
         "%s: both foes are lent move %d in slot 3 with one L (%s)" % (label, idx, records(g)))
    Lid, k = lent[0][0], lent[0][2]
    name = lent_name(g, Lid)
    r.check(name == b"Arc Cannon", "%s: L %#x is named %r" % (label, Lid, name))
    own = g.d.read(PARTNER + ENT_MOVES, 3)        # the partner holds its moves meanwhile: its hits can stun the foes
    g.d.write_bytes(b"\xff" * 3, PARTNER + ENT_MOVES)
    for p, _t in fs:
        r.check(g.d.read(p + ENT_MOVES + 3, 1)[0] == 0x2E + k, "%s: foe %08X's slot 3 plays %#x" % (label, p, 0x2E + k))
        g.d.write_bytes(bytes([0, 0, 0, GUARDROMON_TOP]), p + ENT_PRIO)
    # A stock move a foe queued before is let finish, then slots 0-2 are emptied too: a range-3 slot (All Range Beam's)
    # gains 0x14 over its weight 0 while the other foe lives (BTL_selectEnemyMove). Emptied at once, with the partner
    # armed, neither foe cast anything in 300 s in one run (2026-12-13), cause not isolated.
    cd = u32(g.d.read(COMBAT_DATA_PTR, 4))
    settled = lambda i: (not struct.unpack("<H", g.d.read(cd + FIGHTER * i + F_FLAGS, 2))[0] & F_BUSY
                         or g.d.read(cd + FIGHTER * i + F_QUEUED, 1)[0] == 0x2E + k)
    r.check(r.f.wait_for(lambda: all(settled(i) for i in range(1, len(fs) + 1)), 30),
            "%s: no foe holds a queued stock move" % label)
    for p, _t in fs:
        g.d.write_bytes(b"\xff" * 3, p + ENT_MOVES)
    foe_dump(r, label + " pinned")
    # Each foe's cast record reset to -1 (its value before any cast), so a repeat cast shows. A cast already playing
    # (settled: its queued anim is slot 3's) wrote its record before the reset, so the duel's casts of slot 3 may
    # show no record; the records only prove no other move was cast after the pin.
    for p, _t in fs:
        g.d.write_bytes(b"\xff\xff", p + ENT_CAST)
    last = dict.fromkeys((p for p, _t in fs), -1)
    casts = set()

    def tick():
        for p in last:
            c = r.i16(p + ENT_CAST)
            if c != last[p]:
                casts.add(c)
                last[p] = c
    t0 = time.time()
    live = [p for p, _t in fs if r.i16(p + ENT_CUR_HP) > 0]    # the duel follows one foe: one the other has not killed
    need(r, live, "%s: a foe is alive at the pin" % label)
    seen, hits = duel(r, live[0], [], [0x2E + k], tick=tick)
    foe_dump(r, "%s after %.0f s" % (label, time.time() - t0))
    g.d.write_bytes(own, PARTNER + ENT_MOVES)
    used = g.d.read(u32(g.d.read(COMBAT_DATA_PTR, 4)) + USED_MOVES, 12).split(b"\xff")[0]
    r.check(seen["foe"].get(0x2E + k) and hits["foe"].get(0x2E + k) and Lid in used and casts <= {0x100 + Lid},
            "%s: the foes cast it with damage events on the partner, and nothing else: L %#x in usedMoves, cast "
            "records since %s (casts %s, hits %s, used %s)" % (label, Lid, sorted(hex(c) for c in casts), seen["foe"],
                                                              hits["foe"], used.hex()))
    out = dict(L=Lid, index=idx, before=extra_bit(g, idx), text=g.d.read(LEARNED_STR, 32).split(b"\0")[0])

    def pose():
        """The victory pose, before the learning: MOVE_FOUGHT holds only {L, arc_cannon's index}."""
        got = g.d.read(FOUGHT_AT, FOUGHT_LEN)
        entries = {struct.unpack_from("<BxH", got, 4 + 4 * i) for i in range(got[0])}
        r.check(entries == {(Lid, idx)}, "%s: won, MOVE_FOUGHT holds {L %#x, %d} in the victory pose (%s)"
                % (label, Lid, idx, got[:4 + 4 * got[0]].hex()))
    declined = r.counters().get("content.move.learn_declined", 0)
    out["box"] = end_fight(r, label, pose=pose)
    out["declined"] = r.counters().get("content.move.learn_declined", 0) - declined
    if not (r.f.gstate() == 0 and g.tamer_state == 0):
        no_control(r, label)
    print("MEASURE %s: L %#x, index %d, end box %r" % (label, Lid, idx, out["box"]), flush=True)
    return out


def factory_partner(r, t, label):
    """The field entered, partner t, its species row's stock moves all learned (no stock candidate competes), the
    learning odds guaranteed (dw.vanilla.gameplay's limit word 1), AFAC2 bound and entered. -> AFAC2's row."""
    from verify_content import setup
    from verify_maps import enter_chain
    g = r.g
    need(r, r.wait_filled(), "%s: dw.content filled the arena" % label)
    r.f.enter()
    setup(g, t)
    no_poop(g)
    learn_stock(r, *[m for m in arena_row(g, t) if m < 0x3A])
    need(r, u32(g.d.read(LIMIT_WORD, 4)) == 0x24040001, "%s: the limit word is guaranteed's (%08X)"
         % (label, u32(g.d.read(LIMIT_WORD, 4))))
    v = enter_chain(r, AFAC2_KEY)
    need(r, v is not None, "%s: AFAC2 bound and entered" % label)
    return v


def factory_learn(a):
    """`factory_learn` (Phase C Task 3): the factory on (dw.moves by its [[requirement]]), learning odds guaranteed.
    Andromon (mech, its first special: arc_cannon's learn chance 16) fights AFAC2's first Guardromon pair, both lent
    arc_cannon in slot 3 with one L and casting it with damage events (factory_fight); won, arc_cannon is learned
    (LEARNED_EXTRA) with its end-box line, the stock learned bits unchanged, no lend failed. A second launch: Devimon
    (specials battle, air, ice: no mech) wins the same fight; arc_cannon's bit stays 0, no "Arc Cannon" line, the
    stock learned bits unchanged, content.move.learn_declined not raised. Both: MOVE_FOUGHT holds {L, index} in the
    victory pose."""
    import verify_factory
    from verify_content import PKG, game_text
    a.roster = False
    state = PKG(verify_factory.PACKAGE, verify_factory.FEATURE) + odds("guaranteed")
    line = game_text(a.build, "Arc Cannon")
    r = MovesRun(a, "factory_learn", state)
    try:
        v = factory_partner(r, ANDROMON, "andromon")
        bits = r.g.d.read(LEARNED, 8)
        out = factory_fight(r, v, "andromon")
        r.check(out["before"] == 0 and extra_bit(r.g, out["index"]) == 1 and learned_line(out, line),
                "andromon: the win teaches arc_cannon (LEARNED_EXTRA bit %d: %d before, %d after), the end box names "
                "it (%r)" % (out["index"] - 64, out["before"], extra_bit(r.g, out["index"]), out["box"]))
        r.check(r.g.d.read(LEARNED, 8) == bits, "andromon: the stock learned bits are unchanged (%s, before %s)"
                % (r.g.d.read(LEARNED, 8).hex(), bits.hex()))
        r.check(r.counters().get("content.move.lend_failed", 0) == 0, "andromon: content.move.lend_failed is 0")
    except Exception as ex:
        r.check(False, "andromon: exception: %r" % (ex,))
    r = relaunch(r, a, "factory_learn_devimon", state)
    try:
        v = factory_partner(r, DEVIMON, "devimon")
        bits = r.g.d.read(LEARNED, 8)
        out = factory_fight(r, v, "devimon")
        r.check(out["before"] == 0 and extra_bit(r.g, out["index"]) == 0 and not (out["box"] and line in out["box"]),
                "devimon: arc_cannon is not learned (bit %d before, %d after) and no line names it (%r)"
                % (out["before"], extra_bit(r.g, out["index"]), out["box"]))
        r.check(r.g.d.read(LEARNED, 8) == bits, "devimon: the stock learned bits are unchanged (%s, before %s)"
                % (r.g.d.read(LEARNED, 8).hex(), bits.hex()))
        r.check(out["declined"] == 0, "devimon: content.move.learn_declined did not rise (+%d)" % out["declined"])
        r.check(r.counters().get("content.move.lend_failed", 0) == 0, "devimon: content.move.lend_failed is 0")
    except Exception as ex:
        r.check(False, "devimon: exception: %r" % (ex,))
    return r.finish("moves factory_learn")


SAVE_MODES = {"save_equipped": save_equipped, "stock_load": stock_load, "pack_only": pack_only,
              "missing_pack": missing_pack, "save_slot1": save_slot1, "pack_dropped": pack_dropped,
              "dwmoves_off": dwmoves_off}

FIGHT_MODES = {"fight_stock": fight_stock, "fight_pack": fight_pack, "same_species": same_species,
               "full_row": full_row, "full_kit": full_kit, "exits": exits, "cup": cup,
               "savestate_nopack": savestate_nopack, "bad_effect": bad_effect, "past_kept": past_kept,
               "enemy_casts": enemy_casts, "enemy_same_species": enemy_same_species, "learn_battle": learn_battle,
               "learn_refused": learn_refused, "learn_gameplay": learn_gameplay,
               "learn_savestate_nopack": learn_savestate_nopack, "learn_savestate_pose": learn_savestate_pose,
               "dwmoves_cast": dwmoves_cast, "factory_learn": factory_learn}


def relaunch(r, a, name, state_body):
    r.g.shutdown()
    a.port += 1
    r2 = MovesRun(a, name, state_body, cards=r.cards)
    r2.fails[:0] = r.fails
    return r2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=("parity", "learned_round_trip", "pages", "equip", "evolve_clears",
                                                      "tech_count")
                    + tuple(FIGHT_MODES) + tuple(SAVE_MODES))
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
        if a.mode == "tech_count":
            return tech_count(a)
        if a.mode in FIGHT_MODES:
            return FIGHT_MODES[a.mode](a)
        if a.mode in SAVE_MODES:
            return SAVE_MODES[a.mode](a)
        return learned_round_trip(a)
    finally:
        open(state, "wb").write(keep)
        shutil.rmtree(os.path.join(HERE, "__pycache__"), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
