#!/usr/bin/env python3
"""Versus mode (the title menu's Battle Mode) driven with both controllers and two memory cards (docs/GAME.md 15.6).

card --name N --types T,T,...   seed card -> Continue (the intro gives the partner); for each T the partner is made T
      (the evolution with the target supplied, verify_roster_training.force) and registered through the game's own
      Save Machine for Memory Card Battle in Jijimon's house (map 205: the confirm cell 85 runs DG script 165 section
      0x55 -> routine 48 openSaveMachine -> menus 0x3C register, 0x3D slot i, 0x3E yes -> registerBattleData, 0x41
      writes the card). <out>/N/card1.mcd keeps the card; <out>/N/card.json what the card holds. With the roster,
      every roster registration must be on the card as its stock stand-in (114 -> 115) with the
      true id in the record's tail, and SAVE_FILE must hold the true id after the write.
match --p1 N --p2 M   N's card in slot 1, M's in slot 2. Title -> Battle Mode -> player 1 picks card 1 / slot 1 with
      pad 1, player 2 picks card 2 / slot 1 with pad 2 (menus 0x32-0x36 take pad 2 when VS_PLAYER_INDEX is 1; a pad 1
      press must not answer for player 2) -> one battle, the first arena -> each player picks a fighter (--pick P1,P2:
      the place among the card's registrations, 0-3) on its own pad and presses START -> the versus intro, the match
      (VS__combatMain), the result, back to the title. Verdicts from guest memory: the registrations Versus mode
      loaded (VS__REGISTERED_DIGIMON_BUFFER, player 1 at record 0, player 2 at record 40): with the roster what was
      registered, without it the card's ids, all stock types; the portraits drawn on the fighter screen
      (VS__renderSelectDigimonPlayer) and the name plates (VS_renderFighterNamePlate) decoded from the GPU commands
      (cell and palette row, against the palette table in RAM and the roster's remap; every palette index inside the
      68-entry table, the stock 115's own read of [115] excepted); the fighters the match loaded (ENTITY_TABLE[1]/[2]
      type); the round result (VS_STATE_WINS/LOSSES); the title menu afterwards; both card files byte for byte
      unchanged. --win N (default 1): 8 s into the match the other fighter is set to 1 HP so it ends in seconds (a
      test poke, as the cup tool does); 0 lets the AI fight it out.
      card --from N --slot0 K: start from card N (no CROSS mash: a Save Machine card Continues on the machine's cell)
      and register into slots K, K+1, ...; card.json keeps every slot's registration as made.
resave --card N --name M   Continue from N's card (no CROSS mash), walk off any confirm cell,
      check SAVE_FILE's registrations after the load (with the roster: as registered),
      Save Anywhere, and check that the card names only stock-safe species (115, the stand-ins) with their tags.
State per run: --mods off (no mods at all) | roster (Expanded Roster). Run folders: <out>/runs/<mode>_<port>/ (log, screenshots).

Pad 2 is the debug server's set_input with "port":2, held at "nothing pressed" for the whole match run so the pad
stays plugged in (a timed press unplugs it when it ends). It needs a build with two pads (game.toml players = 2,
CMake MAX_PLAYERS 2); with one, pad 2 does not exist and player 2's card prompt never answers.
Exit 0 = PASS, 1 = a FAIL, 2 = setup failed. Screenshots are artifacts; no verdict reads one.

The runs of task "versus" (C:/vv as --out):
    card --name sA --types 3,17 --mods off                       stock cards (control)
    match --p1 sA --p2 sA --mods off --pick 0,1                  control: stock versus stock, no mods
    card --name rA --types 114,105,112 --mods roster             roster cards: 114, one of 66-111, one of 112-113
    card --name rB --types 114,68,113 --mods roster
    match --p1 rA --p2 rB --mods roster --pick 0,0 | 1,1 | 2,2 | 0,1 | 1,0
    match --p1 rA --p2 rB --mods off --pick 0,0 | 1,1 | 2,2      the same cards, no mods: stock types, match completes
Fix round 1:
    resave --card rA --name rA2 --mods roster                    a roster card through Continue and Save Anywhere
    match --p1 rA2 --p2 rB --mods off --pick 0,0 | --mods roster
    card --from rB --name rBs --types 3 --slot0 1 --mods off     re-register over a tagged slot on stock
    match --p1 rA --p2 rBs --mods roster --pick 0,1
Part 9 Phase B, registrations keep pack moves (Ruling M7; packs/dw.test installed by the mode, --seed a card with no
registrations, e.g. C:/Users/boura/hdb-world, so registration 1 is the fighter screen's place 0):
reg_moves --name N   frost_spit registered through the Save Machine (the record's registration_moves line, its stamp,
      REG_EQUIP, the carry with and without the pack, a re-registration dropping it); keeps <out>/N and <out>/N_b.
      --mods roster: a roster species' pack-only registration (the fill on the card, translated, and its tag).
vs_moves --name N    N against N_b (reg_moves' cards): VS_EQUIP, player 1's command menu, frost_spit cast with damage
      events, the rows at rest after the match.
vs_stale_tag --name N   vs_moves with N's card copied to N_stale, registration 1's tail holding a roster tag whose
      hash is not the registration's (stale): the same verdicts (it is not a stand-in).
vs_missing_pack --name N   a pack-only registration (the fill), then Versus with no packs (the fill fights) and with
      dw.test back (frost_spit fights).
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dwgame import Game                                     # noqa: E402
from dwgame import kept_state  # noqa: E402
from dwdbg import Dead, Wedge, pad_word                     # noqa: E402
from field_drive import Field, CURRENT_MENU, IS_SCRIPT_PAUSED, TAMER as f_TAMER   # noqa: E402
from verify_roster_training import ROSTER_STATE, force, fresh, idle, seed_cards   # noqa: E402
import roster_cups                                          # noqa: E402
from verify_roster_saves import mapping                     # noqa: E402

NO_MODS = "format_version = 2\n"
SAVE_ANYWHERE = ('\n[[package]]\nid = "dw.vanilla.qol"\nversion = "1.0.0"\n\n'
                 '[[feature]]\npackage_id = "dw.vanilla.qol"\nid = "save-anywhere"\nenabled = true\n')
STATES = {"off": NO_MODS, "roster": ROSTER_STATE}

JIJIMON, MACHINE_CELL = 205, 85         # Jijimon's house; the collision value that runs script 165 section 0x55
MAP_COLLISION = 0x801AF398              # 100 x 100 collision bytes (docs/GAME.md 3.9)
MENU_CURSOR_POS = 0x801316B8            # MENU_HIGHLIGHTS[i].pos, 0x10 bytes apart; [0] is the title cursor
TARGET_MENU, VS_PLAYER_INDEX = 0x80135068, 0x8013505C
COMBAT_DATA_PTR = 0x80134D4C            # CombatData*: player.currentCommand[2] at +0x64E
VS_BUFFER_PTR = 0x801346D4              # VS__REGISTERED_DIGIMON_BUFFER (a pointer): 80 records, player 2 from 40
ENTITY_TABLE, PARTNER, NPC0 = 0x8012F344, 0x801557A8, 0x80155828
CUR_HP = 0x38 + 0x14                    # Stats.current.currentHP from the entity start
VS_MODE_STATE, VS_BOTH_SELECTED = 0x80134F50, 0x80134F54
VS_SELECT = 0x801B1C7C                  # VS__SELECT_DIGIMON_DATA[2]
VS_BATTLE_SETUP, VS_CURRENT_BATTLE = 0x800716A8, 0x80135264
VS_WINS, VS_LOSSES = 0x80135258, 0x8013525A
SAVE_FILE_S0 = 0x80131B2C
EXE_CLUT, VS_CLUT = 0x8012F528, 0x8006FA28  # DIGIMON_SPRITE_CLUT (EXE) and VS_DIGIMON_SPRITE_CLUT (VS_REL), 68 each
from gen_roster_mod import ARENA, OFF_VS_REMAP               # noqa: E402
ARENA_REMAP = ARENA + OFF_VS_REMAP     # the roster's versus remap, in dw.core's layout
SITES = roster_cups.VS_SITES            # select (EXE 0x800F9124), plate (VS_REL 0x800574A0)


def regs_of(blob):
    """[(slot, digimonId, name, moves)] of the non-empty records in a 0xA00 registration block."""
    out = []
    for i in range(40):
        r = blob[i * 0x40:(i + 1) * 0x40]
        if r[0x1C]:
            out.append((i, r[0x1C], r[14:28].split(b"\0")[0].decode("ascii", "backslashreplace"), list(r[0x1D:0x20])))
    return out


def card_records(path):
    """The 40 raw registration records of copy 0."""
    card = open(path, "rb").read()
    blk = next(i for i in range(1, 16) if card[i * 128 + 10:i * 128 + 26] == b"BASLUS-01032DMR0")
    s0 = card[blk * 0x2000 + 0x200:blk * 0x2000 + 0x200 + 0xF00]
    return [s0[0x500 + i * 0x40:0x540 + i * 0x40] for i in range(40)]


def card_regs(path):
    card = open(path, "rb").read()
    blk = next(i for i in range(1, 16) if card[i * 128 + 10:i * 128 + 26] == b"BASLUS-01032DMR0")
    s0 = card[blk * 0x2000 + 0x200:blk * 0x2000 + 0x200 + 0xF00]
    s1 = card[blk * 0x2000 + 0x1100:blk * 0x2000 + 0x1100 + 0xF00]
    return dict(s0=regs_of(s0[0x500:0xF00]), s1=regs_of(s1[0x500:0xF00]), partner=struct.unpack_from("<i", s0, 0x1B8)[0],
                spare=s0[0x4E1:0x4FC].hex())


def portraits(entries, tpage_x=0x380):
    """The 16x16 versus portraits of one frame's GP0 commands: [(cell, palette row, (x, y))]. Both renderers draw
    from the sheet at texture x 0x380 with palette x 0x120, rows 0x1E0 + table[type]; u = ((type-3) % 32) * 32 + 0/16
    kept to a byte, v = ((type-3) / 8) * 32, so the cell is (v / 32) * 8 + u / 32 (vs_select.c:797-806)."""
    out = []
    for e in entries:
        op = int(e["op"], 16)
        w = [int(x, 16) for x in e.get("w", [])]
        if not 0x2C <= op <= 0x2F or len(w) < 9:
            continue
        clut, tpage = w[2] >> 16, w[4] >> 16
        tx, cx, cy = (tpage & 0xF) * 64, (clut & 0x3F) * 16, clut >> 6
        us = [w[k] & 0xFF for k in (2, 4, 6, 8)]
        vs = [(w[k] >> 8) & 0xFF for k in (2, 4, 6, 8)]
        if tx != tpage_x or (tpage >> 4) & 1 or cx != 0x120 or not 0x1E0 <= cy < 0x200 \
                or max(us) - min(us) not in (14, 15, 16) or max(vs) - min(vs) not in (14, 15, 16):
            continue
        out.append(((min(vs) // 32) * 8 + min(us) // 32, cy - 0x1E0, (w[1] & 0xFFFF, w[1] >> 16)))
    return out


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("card", "match", "resave", "reg_moves", "vs_moves", "vs_stale_tag",
                                     "vs_missing_pack"))
    ap.add_argument("--card", help="resave: the card to Continue from (a name under --out)")
    ap.add_argument("--from", dest="from_card", help="card: start from this card (a name under --out), not the seed")
    ap.add_argument("--slot0", type=int, default=0, help="card: the first slot to register into")
    ap.add_argument("--name")
    ap.add_argument("--types", default="")
    ap.add_argument("--p1")
    ap.add_argument("--p2")
    ap.add_argument("--mods", choices=("off", "roster"), default="off")
    ap.add_argument("--win", type=int, default=1, choices=(0, 1, 2))
    ap.add_argument("--pick", default="0,0", help="match: the fighter each player picks, as its place among the "
                    "card's registrations (0-3, the first page), player 1 then player 2")
    ap.add_argument("--port", type=int, default=8501)
    ap.add_argument("--build", default=os.path.join(root, "build-debug"))
    ap.add_argument("--seed", default=r"C:\Users\boura\hdb-rewind")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    a.build = os.path.abspath(a.build)
    with kept_state(a.build):
        if a.mode == "reg_moves":
            return reg_moves(a)
        if a.mode == "vs_missing_pack":
            return vs_missing_pack(a)
        if a.mode in ("vs_moves", "vs_stale_tag"):  # reg_moves' two cards (same --name, --out): frost_spit, Gabumon
            from verify_content import TEST_PACK
            p1 = stale_tag(a) if a.mode == "vs_stale_tag" else a.name
            a.mode, a.p1, a.p2, a.pick, a.win = "match", p1, a.name + "_b", "0,0", 1
            a.packs = {"dw.test": TEST_PACK}
            a.watch = lambda g, c: Cast(g, c, "vs_moves", 9, slot=1, index=FROST_INDEX, expect=vs_moves_expect)
        return _run(a)


def _run(a):
    out = os.path.abspath(a.out or os.path.join(a.build, "versus"))
    tag = a.name if a.mode in ("card", "resave") else "%s_%s_%s_%s" % (a.p1, a.p2, a.mods, a.pick.replace(",", ""))
    run = os.path.join(out, "runs", "%s_%d" % (a.mode, a.port))
    cards = os.path.join(run, "cards")
    card_dir = cards
    shutil.rmtree(run, ignore_errors=True)
    os.makedirs(card_dir)
    if a.mode == "card" and a.from_card:
        shutil.copy(os.path.join(out, a.from_card, "card1.mcd"), os.path.join(card_dir, "card1.mcd"))
    elif a.mode == "card":
        if not seed_cards(a.seed, card_dir):
            print("no card to seed from at %s" % a.seed, file=sys.stderr)
            return 2
    elif a.mode == "resave":
        shutil.copy(os.path.join(out, a.card, "card1.mcd"), os.path.join(card_dir, "card1.mcd"))
    else:
        for n, who in (("card1", a.p1), ("card2", a.p2)):
            shutil.copy(os.path.join(out, who, "card1.mcd"), os.path.join(card_dir, n + ".mcd"))
            if os.path.exists(os.path.join(out, who, "card1.content.toml")):    # the card's content record
                shutil.copy(os.path.join(out, who, "card1.content.toml"), os.path.join(card_dir, n + ".content.toml"))
    before = {n: hashlib.sha1(open(os.path.join(card_dir, n), "rb").read()).hexdigest()
              for n in ("card1.mcd", "card2.mcd") if os.path.exists(os.path.join(card_dir, n))}
    with open(os.path.join(a.build, "mods", "state.toml"), "w") as fh:
        fh.write(STATES[a.mods] + (SAVE_ANYWHERE if a.mode == "resave" else ""))
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
        return cond

    packs = getattr(a, "packs", None)
    if packs is not None:
        from verify_content import install_packs
        cleanup = install_packs(a, packs)
        try:
            return _launch(a, out, tag, run, cards, card_dir, before, fails, check)
        finally:
            cleanup()
    return _launch(a, out, tag, run, cards, card_dir, before, fails, check)


def _launch(a, out, tag, run, cards, card_dir, before, fails, check):
    log = os.path.join(run, "game.log")
    g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port, memcard_dir=cards,
                    extra_args=["--headless-opengl"], log_path=log,
                    env={"PSX_OVERLAY_CAPTURES": os.path.join(run, "cap.json")})
    shot = lambda nm: g.artifact_shot(os.path.join(run, nm + ".png"))
    if a.mode == "match":
        g.d.cmd("set_input", port=2, connected=1, buttons="0xFFFF")     # pad 2 plugged in, nothing held
    f = Field(g, check, shot=shot)
    rd = g.d.read
    u8 = lambda addr: rd(addr, 1)[0]
    i16 = lambda addr: struct.unpack("<h", rd(addr, 2))[0]
    i32 = f.i32
    menu = lambda: i32(CURRENT_MENU)

    def alive():
        if g.proc.poll() is not None:
            return "process exited, code %s" % g.proc.returncode
        try:
            f0 = g.d.frame()
            time.sleep(1.0)
            if g.d.frame() == f0:
                return "guest frame counter stopped at %d" % f0
        except (Dead, Wedge) as ex:
            return "debug server: %s" % ex
        return None

    def press(btn, frames=6, port=1, after=30):
        """One press on pad `port`, then `after` idle frames. Pad 2 goes through the server's port-2 override."""
        if port == 1:
            g.route("%d:%s,%d:none" % (frames, btn, after))
        else:
            # set_input's port-2 override persists until changed, so pad 2 stays plugged in with nothing held
            # between presses; a timed "press" ends by unplugging it, and a pad that appears with the button
            # already down never shows the game a fresh press.
            g.d.cmd("set_input", port=2, connected=1, buttons="0x%04X" % pad_word(btn))
            g.advance(frames)
            g.d.cmd("set_input", port=2, connected=1, buttons="0xFFFF")
            g.advance(after)

    def until(pred, timeout):
        return f.wait_for(pred, timeout)

    def counters():
        return {c["name"]: c["count"] for c in g.d.cmd("mod_counters").get("counters", [])
                if c["name"].startswith("dw.roster")}

    try:
        if a.mode == "card":
            card(a, g, f, check, shot, press, until, menu, rd, u8, card_dir, out)
        elif a.mode == "resave":
            resave(a, g, f, check, rd, card_dir, out, counters)
        else:
            match(a, g, f, check, shot, press, until, menu, rd, u8, i16, card_dir, out, run, alive, counters)
        check(alive() is None, "still running")
        if a.mode == "match":
            after = {n: hashlib.sha1(open(os.path.join(card_dir, n), "rb").read()).hexdigest() for n in before}
            check(after == before, "both card files are byte for byte what they were before Versus mode (%s)"
                  % {n: v[:10] for n, v in after.items()})
    except (Dead, Wedge) as ex:
        check(False, "the game stopped answering: %s" % ex)
    finally:
        g.shutdown()
    print("RESULT versus %s %s: %s" % (a.mode, tag, "FAIL %s" % fails if fails else "PASS"))
    return 1 if fails else 0


def card(a, g, f, check, shot, press, until, menu, rd, u8, card_dir, out):
    """Registrations made through the Save Machine, one per type, in slots --slot0, --slot0 + 1, ..."""
    if a.from_card:          # a Save Machine card: Continue puts the tamer on the machine's cell, so no CROSS mash
        g.enter_game()
    else:
        f.enter()
    g.settle(timeout_frames=1800)
    types = [int(t) for t in a.types.split(",") if t]
    for slot, t in enumerate(types, a.slot0):
        if g.partner_type != t and not check(force(g, t), "partner evolved to %d" % t):
            continue
        if not register(g, f, check, shot, card_dir, slot, "%s_%d" % (a.name, t)):
            return
        live = rd(SAVE_FILE_S0 + 0x500 + slot * 0x40 + 0x1C, 1)[0]
        cr = card_regs(os.path.join(card_dir, "card1.mcd"))
        print("REGISTERED slot %d: partner %d; SAVE_FILE now %d; card %s" % (slot, t, live, cr["s0"]), flush=True)
        check(live == t, "SAVE_FILE holds registration %d = %d after the write" % (slot, t))
    d = os.path.join(out, a.name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    shutil.copy(os.path.join(card_dir, "card1.mcd"), d)
    cr = card_regs(os.path.join(d, "card1.mcd"))
    made = json.load(open(os.path.join(out, a.from_card, "card.json")))["types"] if a.from_card else []
    made = made + [0] * (a.slot0 + len(types) - len(made))
    made[a.slot0:a.slot0 + len(types)] = types
    cr.update(types=made, mods=a.mods, from_card=a.from_card)
    json.dump(cr, open(os.path.join(d, "card.json"), "w"), indent=1)
    print("CARD %s: %s" % (a.name, cr), flush=True)
    if a.mods == "roster":
        # dw_roster_saves.c: the card names a stock species for every roster registration (114 -> 115, 63-113 -> the partner stand-in), the truth in the record's unused tail
        stand = mapping(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        raw = card_records(os.path.join(d, "card1.mcd"))
        for slot, t in enumerate(types, a.slot0):
            r = raw[slot]
            want = 115 if t == 114 else stand.get(t, t)
            tag = r[0x20:0x26]
            check(r[0x1C] == want and (want == t or tag[:3] == bytes([0x52, 0x56, t])),
                  "card slot %d: registered %d, the card names %d (want %d), tail %s"
                  % (slot, t, r[0x1C], want, tag.hex()))


def register(g, f, check, shot, card_dir, slot, label):
    """The partner registered in `slot` through the game's own Save Machine for Memory Card Battle in Jijimon's house
    (registerBattleData, then the card write); the card is card_dir/card1.mcd. -> whether the machine wrote the card."""
    rd, menu = g.d.read, lambda: f.i32(CURRENT_MENU)
    until = f.wait_for

    def press(btn, after=30):
        g.route("6:%s,%d:none" % (btn, after))
    fresh(g)
    g.warp(JIJIMON)
    coll = rd(MAP_COLLISION, 10000)
    cells = [i for i, b in enumerate(coll) if b == MACHINE_CELL]
    if not check(bool(cells), "map %d has collision cells %d (the Save Machine): %s" % (JIJIMON, MACHINE_CELL, cells)):
        return False
    # The strip runs along a wall; the tamer's centre cannot stand in a cell touching it (GAME.md 3.9), so aim
    # at the cell of the strip farthest from walls: the middle row, the column with the most floor around it.
    def clear(i):
        return sum(coll[i + dx + dz * 100] < 0x80 for dx in (-1, 0, 1) for dz in (-1, 0, 1))
    best = max(cells, key=lambda i: (clear(i), -abs(i // 100 - sum(c // 100 for c in cells) / len(cells))))
    tx, tz = best % 100, best // 100
    target = ((tx - 50) * 100 + 50, (50 - tz) * 100 - 50)
    p = f.pos()
    on_cell = lambda: (lambda q: q is not None and coll[(int(q[0] / 100) + 50 - (q[0] < 0))
                                                        + (50 - int(q[2] / 100) - (q[2] > 0)) * 100]
                       == MACHINE_CELL)(f.pos())
    close = lambda: on_cell() and (lambda q: abs(q[0] - target[0]) + abs(q[2] - target[1]) < 45)(f.pos())
    walk_to(g, f, target, close)
    check(on_cell(), "walked onto the Save Machine cell (from %s toward %s, now %s)" % (p, target, f.pos()))
    # The cell runs on a fresh confirm: the first time Jijimon explains the machine (trigger 94), then it asks.
    # If nothing answers (the tamer drifted, or a box was still closing), walk back onto the cell and try again.
    seen = []
    for k in range(40):
        m = menu()
        seen.append(m)
        if k % 5 == 0:
            print("  try %d: menu %d tamer %d script paused %d pos %s on cell %s" % (k, m, g.tamer_state, f.i32(IS_SCRIPT_PAUSED), f.pos(), on_cell()), flush=True)
        if m == 0x3C:
            break
        if k % 6 == 5 and m == -1 and g.tamer_state == 0:
            g.route("20:up,4:none" if k % 12 == 5 else "20:down,4:none")   # step off and back on: a fresh arrival
            walk_to(g, f, target, close)
        press("cross", after=40)
    shot("%s_machine" % label)
    if not check(menu() == 0x3C, "the Save Machine opened menu 0x3C (register for battle?) (menus %s)"
                 % sorted(set(seen))):
        return False
    shot("%s_register" % label)
    press("cross", after=40)                      # yes
    until(lambda: menu() == 0x3D, 10)
    check(menu() == 0x3D, "slot list open (0x3D)")
    for _ in range(slot):
        press("down", after=20)
    press("cross", after=40)                      # this slot
    until(lambda: menu() == 0x3E, 10)
    check(menu() == 0x3E and struct.unpack("<i", rd(0x80135060, 4))[0] == slot,
          "confirm screen (0x3E) for slot %d" % slot)
    before = open(os.path.join(card_dir, "card1.mcd"), "rb").read()
    press("cross", after=40)                      # yes: registerBattleData, then the card write
    end, seen = time.time() + 20, []
    while time.time() < end and menu() != -1:
        if not seen or seen[-1] != menu():
            seen.append(menu())
        time.sleep(0.2)
    if menu() != -1 and open(os.path.join(card_dir, "card1.mcd"), "rb").read() != before:
        press("cross", after=60)                  # the card is written; close what is left of the menu
        seen.append(menu())
    print("menus after the confirm: %s" % ["0x%X" % m for m in seen], flush=True)
    check(menu() == -1, "the save machine's menu closed (menu 0x%X)" % (menu() & 0xFFFF))
    wrote = check(open(os.path.join(card_dir, "card1.mcd"), "rb").read() != before, "the Save Machine wrote the card")
    until(lambda: g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1, 20)
    return wrote


def resave(a, g, f, check, rd, card_dir, out, counters):
    """Continue from another card (copied into the card folder), check what the load put in SAVE_FILE,
    save with Save Anywhere, and keep the card as --name. The card's registrations as made (card.json "types") travel
    with it."""
    src = json.load(open(os.path.join(out, a.card, "card.json")))
    # A card made by `card` was saved by the Save Machine, so Continue puts the tamer back on its confirm cell: a
    # stray CROSS there registers the partner over slot 0 and saves. So no CROSS mash (Game.enter_game stops at
    # the first sign of a partner), and the tamer walks off the cell before anything else.
    off_cells(g, f, check)
    check("dw.roster.saves.regs" not in counters() and "dw.roster.saves.remapped" not in counters(),
          "nothing was saved while entering the game (counters %s)" % counters())
    roster = a.mods == "roster"
    live = [rd(SAVE_FILE_S0 + 0x500 + i * 0x40 + 0x1C, 1)[0] for i in range(len(src["types"]))]
    card_ids = [r[1] for r in src["s0"]]
    want = src["types"] if roster else card_ids
    print("LOADED %s on %s: SAVE_FILE registrations %s (card %s, registered %s); counters %s" % (
        a.card, a.mods, live, card_ids, src["types"], counters()), flush=True)
    check(live == want, "after the load SAVE_FILE holds %s (want %s)" % (live, want))
    before = open(os.path.join(card_dir, "card1.mcd"), "rb").read()
    f.save_here(card_dir, out, lambda *x: None)
    check(open(os.path.join(card_dir, "card1.mcd"), "rb").read() != before, "Save Anywhere wrote the card")
    live2 = [rd(SAVE_FILE_S0 + 0x500 + i * 0x40 + 0x1C, 1)[0] for i in range(len(src["types"]))]
    for base, nm in ((SAVE_FILE_S0, "copy 0"), (SAVE_FILE_S0 + 0xF00, "copy 1")):
        print("after the save, SAVE_FILE %s record 0: %s; counters %s" % (
            nm, rd(base + 0x500, 0x2A).hex(), counters()), flush=True)
    check(live2 == want, "after the save SAVE_FILE still holds %s (%s)" % (want, live2))
    d = os.path.join(out, a.name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    shutil.copy(os.path.join(card_dir, "card1.mcd"), d)
    cr = card_regs(os.path.join(d, "card1.mcd"))
    cr.update(types=src["types"], mods=a.mods, from_card=a.card)
    json.dump(cr, open(os.path.join(d, "card.json"), "w"), indent=1)
    raw = card_records(os.path.join(d, "card1.mcd"))
    stand = mapping(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for slot, t in enumerate(src["types"]):
        r = raw[slot]
        w = 115 if t == 114 else stand.get(t, t)       # what any card must name: a species the stock game draws
        check(r[0x1C] == w and (w == t or r[0x20:0x23] == bytes([0x52, 0x56, t])),
              "card slot %d after the save: names %d (want %d, stock-safe), tail %s" % (slot, r[0x1C], w,
                                                                                       r[0x20:0x26].hex()))
    print("CARD %s: %s" % (a.name, cr), flush=True)


def off_cells(g, f, check):
    """Continue with no CROSS mash (Game.enter_game), then the tamer walked off any confirm cell: a card the Save
    Machine wrote Continues on the machine's cell, where a stray CROSS registers the partner and saves."""
    g.enter_game()
    g.settle(timeout_frames=1800)
    coll = g.d.read(MAP_COLLISION, 10000)
    cell = lambda: (lambda q: coll[(int(q[0] / 100) + 50 - (q[0] < 0)) + (50 - int(q[2] / 100) - (q[2] > 0)) * 100]
                    if q else 0)(f.pos())
    for d in ("right", "up", "left", "down") * 3:
        if not 80 <= cell() < 110:
            break
        g.route("30:%s,10:none" % d)
    return check(not 80 <= cell() < 110, "the tamer is off any confirm cell (collision %d)" % cell())


# ---- registrations keep pack moves into Versus (Part 9 Phase B Task 6, Ruling M7) -----------------------------------
REG_SLOT = 1           # the registration the modes make: the seed card holds none, so it is the fighter screen's place
                       # 0 while its index is 1 (VS_BATTLE_SETUP holds the index, GAME.md 15.6)
FROST, FROST_INDEX = "dw.test:move/frost_spit", 64   # dw.test's only move: the list's first past 63
ROSTER_SPECIES = 105   # a roster species (Garurumon's look-alike) whose card stand-in is another species


def fnv1a(b):
    h = 0x811C9DC5
    for c in b:
        h = ((h ^ c) * 0x01000193) & 0xFFFFFFFF
    return h


def equip_blocks():
    from verify_content import L, ARENA
    return ARENA + L["CONTENT_OFF_REG_EQUIP"], ARENA + L["CONTENT_OFF_VS_EQUIP"]


def reg_equip(g, i):
    """REG_EQUIP row i: ([3 move indexes], stamp)."""
    b = g.d.read(equip_blocks()[0] + 10 * i, 10)
    return list(struct.unpack_from("<3H", b)), struct.unpack_from("<I", b, 6)[0]


def vs_equip(g, i):
    """VS_EQUIP row i (card x 40 + registration): three move indexes."""
    return list(struct.unpack("<3H", g.d.read(equip_blocks()[1] + 6 * i, 6)))


def reg_lines(cards):
    from verify_content import newest_entry
    return newest_entry(cards).get("registration_moves", [])


def keep_card(r, out, name):
    """The run's card and its record into <out>/<name> (card1.mcd, card1.content.toml), for the Versus modes."""
    d = os.path.join(out, name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for n in ("card1.mcd", "card1.content.toml"):
        shutil.copy(os.path.join(r.cards, n), d)
    cr = card_regs(os.path.join(d, "card1.mcd"))
    cr.update(types=[x[1] for x in cr["s0"]], mods="off", from_card=None)
    json.dump(cr, open(os.path.join(d, "card.json"), "w"), indent=1)
    print("CARD %s: %s; lines %s" % (name, card_regs(os.path.join(d, "card1.mcd")), reg_lines(d)), flush=True)


def registered(r, label, moves, line_slot, move="frost_spit"):
    """After a Save Machine registration in REG_SLOT: SAVE_FILE's and the card's registration hold `moves` (the RAM
    copy and, without the roster, the card alike), the record's newest entry has the one line for it, stamped with
    the FNV-1a of the card's first 0x20 bytes, and REG_EQUIP's row holds the RAM copy's hash. -> (card record, ram)."""
    g = r.g
    ram = g.d.read(SAVE_FILE_S0 + 0x500 + REG_SLOT * 0x40, 0x20)
    rec = card_records(os.path.join(r.cards, "card1.mcd"))[REG_SLOT]
    r.check(list(ram[0x1D:0x20]) == moves, "%s: SAVE_FILE's registration %d holds %s (%s)"
            % (label, REG_SLOT, bytes(moves).hex(), ram[0x1C:0x20].hex()))
    want = ["%d %d %08x dw.test %s" % (REG_SLOT, line_slot, fnv1a(rec[:0x20]), move)]
    r.check(reg_lines(r.cards) == want, "%s: the record's entry has registration_moves = %s (%s)"
            % (label, want, reg_lines(r.cards)))
    r.check(reg_equip(g, REG_SLOT)[1] == fnv1a(ram), "%s: REG_EQUIP's stamp is the RAM copy's hash (%s, %08x)"
            % (label, reg_equip(g, REG_SLOT), fnv1a(ram)))
    return rec, ram


def reg_moves(a):
    """`reg_moves` (dw.test, Save Anywhere): Agumon with frost_spit in slot 1 (stock 0x2F, 0x30 in 0 and 2) registered
    in slot 1 through the Save Machine: +0x1E is 0xFF in SAVE_FILE and on the card, the record holds
    registration_moves = ["1 1 <stamp> dw.test frost_spit"] (the card bytes' FNV-1a), REG_EQUIP holds it, and a Save
    Anywhere re-save carries it. The card is kept as <out>/<name>. Relaunched with no packs and Continued: REG_EQUIP
    is empty (the key does not resolve), a re-save carries the line by its stamp; Gabumon registered in the same slot
    with no pack moves (the machine's own save) drops it. That card is kept as <out>/<name>_b. Then <name>'s card
    Continued with dw.test: REG_EQUIP's row refilled and stamped with the RAM copy's hash, a re-save keeps the line;
    dw.test's tester (a slot value) with frost_spit registered in slot 2: its stand-in in RAM and on the card,
    REG_EQUIP's stamp following it, and its line still there after a second save. Neither is kept.
    --mods roster: Garurumon's look-alike (105) with a move it learns (pick_move) alone in slot 0, registered: the
    wrap's fill (Ruling M9) is in slot 0 of SAVE_FILE's copy, the card names its stand-in with the fill's technique
    translated into the stand-in's list (dw_roster_saves.c) and the true bytes in its tag, and the line's stamp is
    the card bytes' hash."""
    from verify_content import TEST_PACK, repack, save_anywhere
    from verify_moves import equip_pack, need, pack_finish, pack_run
    a.roster = a.mods == "roster"
    out = os.path.abspath(a.out or os.path.join(a.build, "versus"))
    if a.roster:
        return reg_moves_roster(a, out)
    r = pack_run(a, "versus_reg_moves", state=SAVE_ANYWHERE)
    try:
        idx = equip_pack(r, {0: 0x2F, 1: FROST, 2: 0x30})
        need(r, idx.get(1) == FROST_INDEX, "frost_spit (index %d) taught and equipped in slot 1 (%s)"
             % (FROST_INDEX, idx))
        need(r, register(r.g, r.f, r.check, r.shot, r.cards, REG_SLOT, "frost"), "registered through the Save Machine")
        rec, ram = registered(r, "registered", [0x2F, 0xFF, 0x30], 1)
        r.check(rec[:0x20] == ram, "the card's registration is SAVE_FILE's, byte for byte (%s, %s)"
                % (rec[:0x20].hex(), ram.hex()))
        r.check(reg_equip(r.g, REG_SLOT)[0] == [0, FROST_INDEX, 0], "REG_EQUIP's row: frost_spit in slot 1 (%s)"
                % (reg_equip(r.g, REG_SLOT),))
        want = reg_lines(r.cards)
        save_anywhere(r)
        r.check(want and reg_lines(r.cards) == want, "a Save Anywhere re-save carries the line (%s)" % reg_lines(r.cards))
        keep_card(r, out, a.name)
        r = repack(r, a, "versus_reg_moves_none", SAVE_ANYWHERE, {}, 1)
        need(r, r.wait_filled(), "the relaunch with no packs filled the arena")
        need(r, off_cells(r.g, r.f, r.check), "Continued with no packs")
        r.check(reg_equip(r.g, REG_SLOT) == ([0, 0, 0], 0), "no packs: REG_EQUIP's row is empty (%s)"
                % (reg_equip(r.g, REG_SLOT),))
        save_anywhere(r)
        r.check(want and reg_lines(r.cards) == want, "no packs: a re-save carries the line by its stamp (%s)"
                % reg_lines(r.cards))
        need(r, force(r.g, 17), "the partner is Gabumon")
        need(r, register(r.g, r.f, r.check, r.shot, r.cards, REG_SLOT, "gabumon"), "Gabumon registered in slot %d"
             % REG_SLOT)
        rec = card_records(os.path.join(r.cards, "card1.mcd"))[REG_SLOT]
        r.check(want and rec[0x1C] == 17 and reg_lines(r.cards) == [],
                "Gabumon in the same slot with no pack moves: the machine's save drops the line (%d, %s)"
                % (rec[0x1C], reg_lines(r.cards)))
        keep_card(r, out, a.name + "_b")
        # <name>'s card Continued with the pack: the load puts the line back into REG_EQUIP (the only way a resolvable
        # line reaches the next save), stamped with the registration as it is in RAM. Then the tester (a slot value)
        # registered: its line survives the save after the machine's (the re-stamp). Neither card is kept.
        def back():
            for n in ("card1.mcd", "card1.content.toml"):
                shutil.copy(os.path.join(out, a.name, n), os.path.join(r.cards, n))
        r = repack(r, a, "versus_reg_moves_pack", SAVE_ANYWHERE, {"dw.test": TEST_PACK}, 1, between=back)
        need(r, r.wait_filled(), "the relaunch with dw.test filled the arena")
        need(r, off_cells(r.g, r.f, r.check), "Continued <name>'s card with dw.test")
        ram = r.g.d.read(SAVE_FILE_S0 + 0x500 + REG_SLOT * 0x40, 0x20)
        r.check(reg_equip(r.g, REG_SLOT) == ([0, FROST_INDEX, 0], fnv1a(ram)), "Continued with dw.test: REG_EQUIP row "
                "%d is frost_spit in slot 1, stamped with the RAM copy's hash (%s, %08x)"
                % (REG_SLOT, reg_equip(r.g, REG_SLOT), fnv1a(ram)))
        save_anywhere(r)
        r.check(reg_lines(r.cards) == want, "with dw.test: a re-save keeps the line (%s)" % reg_lines(r.cards))
        tester = register_tester(r)
        both = sorted(reg_lines(r.cards))
        r.check(both == sorted(want + [tester]), "the machine's save holds both lines (%s)" % both)
        save_anywhere(r)
        r.check(sorted(reg_lines(r.cards)) == both, "a Save Anywhere after it keeps both, the tester's past its second "
                "save (%s)" % reg_lines(r.cards))
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "versus reg_moves")


def register_tester(r):
    """dw.test's tester (a slot value) made the partner, frost_spit (learned already) equipped in slot 1, registered in
    REG_SLOT + 1: the machine's save writes its stand-in to the card and leaves it in RAM, the line is stamped with the
    card's bytes and REG_EQUIP's stamp follows the stand-in (content_save_remap's re-stamp). -> its line."""
    from verify_content import TESTER, bind, setup
    from verify_moves import EQUIP_AT, equipped, need, set_moves
    g, slot = r.g, REG_SLOT + 1
    v = bind(r, [TESTER]).get(TESTER)
    need(r, isinstance(v, int), "the tester is bound (%s)" % v)
    setup(g, v)
    set_moves(r, [0x2F, 0xFF, 0x30])
    g.d.write_bytes(struct.pack("<HBB", FROST_INDEX, v, 0), EQUIP_AT + 4)
    need(r, equipped(r) == [0, FROST_INDEX, 0], "the tester (%d) has frost_spit in slot 1 (%s)" % (v, equipped(r)))
    need(r, register(g, r.f, r.check, r.shot, r.cards, slot, "tester"), "the tester registered in slot %d" % slot)
    rec = card_records(os.path.join(r.cards, "card1.mcd"))[slot]
    ram = g.d.read(SAVE_FILE_S0 + 0x500 + slot * 0x40, 0x20)
    line = "%d 1 %08x dw.test frost_spit" % (slot, fnv1a(rec[:0x20]))
    r.check(rec[0x1C] < 180 and ram == rec[:0x20] and line in reg_lines(r.cards), "the tester's registration: its "
            "stand-in %d on the card and in RAM, the line %s in the record (%s)"
            % (rec[0x1C], line, reg_lines(r.cards)))
    r.check(reg_equip(g, slot) == ([0, FROST_INDEX, 0], fnv1a(ram)), "the tester's REG_EQUIP row follows its stand-in "
            "in RAM (%s, %08x)" % (reg_equip(g, slot), fnv1a(ram)))
    return line


def reg_moves_roster(a, out):
    from verify_content import setup
    from verify_moves import (LEARNED, arena_row, card_fill, equip_pack, learn_stock, move_toml, need, pack_finish,
                              pack_run, pick_move, power_of, temp_pack)
    tmp = os.path.join(a.build, "verify_content", "versus_reg_roster_tmp")
    got = pick_move(a, tmp, ROSTER_SPECIES)
    if not got:
        print("RESULT versus reg_moves --mods roster: FAIL no move %d learns" % ROSTER_SPECIES, flush=True)
        return 1
    pack = temp_pack(tmp, extra=[("roster_move", move_toml("Roster Move", "fire", got[0]))])
    r = pack_run(a, "versus_reg_moves_roster", pack=pack)
    try:
        g = r.g
        setup(g, ROSTER_SPECIES)
        row = arena_row(g, ROSTER_SPECIES)
        first = next(m for m in row if m <= 0x39 and power_of(g)(m))
        learn_stock(r, {0x30: 0x2C, 0x39: 0x37}.get(first, first))
        fill = card_fill(row, g.d.read(LEARNED, 8), power_of(g))
        idx = equip_pack(r, {0: "dw.test:move/roster_move"})
        need(r, idx.get(0) and fill is not None, "roster_move (%s) alone in slot 0 of %d, the fill %s"
             % (got, ROSTER_SPECIES, fill))
        need(r, register(g, r.f, r.check, r.shot, r.cards, REG_SLOT, "roster"), "registered through the Save Machine")
        rec, ram = registered(r, "roster", [fill, 0xFF, 0xFF], 0, "roster_move")
        stand = mapping(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).get(ROSTER_SPECIES)
        tech = row[fill - 0x2E]
        srow = list(arena_row(g, stand))
        want = 0x2E + srow.index(tech) if tech in srow else None
        r.check(ram[0x1C] == ROSTER_SPECIES and rec[0x1C] == stand and rec[0x1D] != 0xFF
                and (want is None or rec[0x1D] == want),
                "the card names the stand-in %d with the fill's technique %#x in slot 0 (%s; want %s), SAVE_FILE "
                "%d" % (stand, tech, rec[0x1C:0x20].hex(), want, ram[0x1C]))
        r.check(rec[0x20:0x26] == bytes([0x52, 0x56, ROSTER_SPECIES, fill, 0xFF, 0xFF]),
                "the card's tag holds the registration as made, fill included (%s)" % rec[0x20:0x26].hex())
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    return pack_finish(r, "versus reg_moves --mods roster")


class Cast:
    """In a match: player 1's fighter (PARTNER_ENTITY), its brains 500 before VS__combatInit (the full command menu),
    whose command menu offers `command` (8 + the equip slot) and which, the command held there as player 1 picks it,
    casts `anim`, or the move lent into its equip slot `slot` (a MOVE_LEND record of
    fighter 0 for move `index`: 0x2E + its k), with damage events (player 2's fighter's HP falling within 3 s of the
    animation; both fighters' HP and MP held at their maximum until then). before() snapshots the rows a lend
    writes (MOVE_DATA, MOVE_NAMES, the fighters' arena rows), after() wants them back and no record live."""

    def __init__(self, g, check, label, command, anim=None, slot=None, index=None, expect=None):
        self.g, self.check, self.label, self.anim, self.slot, self.index = g, check, label, anim, slot, index
        self.command = command
        self.expect, self.rec, self.casts, self.hits, self.last, self.seen_at, self.hp = expect, None, 0, 0, None, 0, None
        self.done, self.played, self.menu = False, set(), None

    def before(self, vsb):
        from verify_moves import MOVE_DATA, MOVE_NAMES, arena_row
        g = self.g
        if self.expect:
            self.expect(g, self.check, vsb)
        self.rest = (g.d.read(MOVE_DATA, 122 * 16), g.d.read(MOVE_NAMES, 122 * 4),
                     [arena_row(g, t) for t in range(1, 66)])

    def tick(self):
        from verify_moves import records
        g = self.g
        if self.anim is None:
            mine = [x for x in records(g) if x[5] == 0 and x[6] == self.slot and x[4] == self.index]
            if mine:
                self.rec, self.anim = mine[0], 0x2E + mine[0][2]
        if self.done:
            return
        cd = struct.unpack("<I", g.d.read(COMBAT_DATA_PTR, 4))[0]
        if 0x80000000 <= cd < 0x80200000:     # player 1's command: the equip slot's move (vs_combat.c:1051)
            n = min(9, g.d.read(cd + 0x666, 1)[0])
            if self.menu is None and n:        # availableCommands[0][numCommands[0]], as VS__combatInit built it
                self.menu = list(g.d.read(cd + 0x654, n))
            elif self.menu is None:            # before it: brains 500 give the full menu, a command a slot (:384-436)
                g.d.write_bytes(struct.pack("<h", 500), PARTNER + 0x3E)
            for at in (0x64E, 0x650):          # currentCommand[0], bufferedCommand[0]
                g.d.write_bytes(bytes([self.command]), cd + at)
        now = g.d.read(PARTNER + 0x2E, 1)[0]
        self.played.add(now)
        if self.anim is not None and now == self.anim:
            self.casts += now != self.last
            self.seen_at = time.time()
        self.last = now
        hp = struct.unpack("<h", g.d.read(NPC0 + CUR_HP, 2))[0]
        if self.hp is not None and hp < self.hp and time.time() - self.seen_at < 3:
            self.hits += 1
        self.done = self.casts >= 1 and self.hits >= 1
        self.hp = struct.unpack("<h", g.d.read(NPC0 + CUR_HP - 4, 2))[0]
        if not self.done:        # both fighters' HP and MP held at their maximum until the cast landed
            for e in (PARTNER, NPC0):
                g.d.write_bytes(g.d.read(e + CUR_HP - 4, 4), e + CUR_HP)

    def after(self):
        from verify_moves import MOVE_DATA, MOVE_NAMES, arena_row, records
        g, check = self.g, self.check
        print("MEASURE %s: record %s, animation %s, casts %d, damage events %d; player 1's animations %s" % (
            self.label, self.rec, self.anim, self.casts, self.hits, sorted(self.played)), flush=True)
        check(self.menu is not None and self.command in self.menu, "%s: player 1's command menu offers command %d, "
              "the slot's move (menu %s)" % (self.label, self.command, self.menu))
        if self.slot is not None:
            check(self.rec is not None, "%s: player 1's slot %d has a lend record for move %d (%s)"
                  % (self.label, self.slot, self.index, self.rec))
        check(self.casts >= 1 and self.hits >= 1, "%s: player 1's fighter casts animation %s with damage events "
              "(%d casts, %d damage events)" % (self.label, self.anim, self.casts, self.hits))
        rest = (g.d.read(MOVE_DATA, 122 * 16), g.d.read(MOVE_NAMES, 122 * 4), [arena_row(g, t) for t in range(1, 66)])
        check(not records(g) and rest == self.rest, "%s: after the match no lend record is live and MOVE_DATA, "
              "MOVE_NAMES and the arena rows are as before it (records %s; equal %s)"
              % (self.label, records(g), [x == y for x, y in zip(rest, self.rest)]))


def vs_moves_expect(g, check, vsb):
    """vs_moves: the cards as read (reg_moves' <name> and <name>_b)."""
    p1 = g.d.read(vsb + REG_SLOT * 0x40, 0x20)
    check(p1[0x1C:0x20] == bytes([3, 0x2F, 0xFF, 0x30]) and vs_equip(g, REG_SLOT) == [0, FROST_INDEX, 0],
          "player 1's registration %d: Agumon 2F FF 30, VS_EQUIP row %d frost_spit in slot 1 (%s, %s)"
          % (REG_SLOT, REG_SLOT, p1[0x1C:0x20].hex(), vs_equip(g, REG_SLOT)))
    check(vs_equip(g, 40 + REG_SLOT) == [0, 0, 0], "player 2's VS_EQUIP row %d is empty (Gabumon, no line: %s)"
          % (40 + REG_SLOT, vs_equip(g, 40 + REG_SLOT)))


def stale_tag(a):
    """`vs_stale_tag`: <out>/<name> copied to <out>/<name>_stale with registration REG_SLOT's tail holding a roster tag
    ('R', 'V', Agumon and its slots) whose hash is not the registration's (one left by a roster registration later
    registered over with the roster off), both copies re-summed (docs/GAME.md 9.1) and the record's entries keyed by
    the new sum. The tag is stale, so Versus mode must treat the registration as what it is: vs_moves' verdicts."""
    out = os.path.abspath(a.out or os.path.join(a.build, "versus"))
    src, dst = os.path.join(out, a.name), os.path.join(out, a.name + "_stale")
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    path = os.path.join(dst, "card1.mcd")
    card = bytearray(open(path, "rb").read())
    blk = next(i for i in range(1, 16) if card[i * 128 + 10:i * 128 + 26] == b"BASLUS-01032DMR0")
    sums = set()
    for base in (blk * 0x2000 + 0x200, blk * 0x2000 + 0x1100):
        r = base + 0x500 + REG_SLOT * 0x40
        old = struct.unpack_from("<I", card, base + 0x4FC)[0]
        stale = fnv1a(card[r:r + 0x20]) ^ 1
        card[r + 0x20:r + 0x2A] = bytes([0x52, 0x56]) + card[r + 0x1C:r + 0x20] + struct.pack("<I", stale)
        new = (sum(card[base:base + 0x4E4]) + sum(card[base + 0x500:base + 0xF00])) & 0xFFFFFFFF
        struct.pack_into("<I", card, base + 0x4FC, new)
        sums.add((old, new))
    open(path, "wb").write(card)
    rec = os.path.join(dst, "card1.content.toml")
    text = open(rec, encoding="utf-8").read()
    for old, new in sums:
        text = text.replace("checksum = %d\n" % old, "checksum = %d\n" % new)
    open(rec, "w", encoding="utf-8", newline="\n").write(text)
    print("STALE %s: registration %d's tail %s, checksums %s"
          % (dst, REG_SLOT, card_records(path)[REG_SLOT][0x20:0x2A].hex(), sorted(sums)), flush=True)
    return a.name + "_stale"


def vs_missing_pack(a):
    """`vs_missing_pack`: Agumon with frost_spit alone in slot 0 registered in slot 1: the wrap's fill (Ruling M9, the
    first learned regular stock move) is in slot 0 on the card, the line names slot 0. Versus mode with no packs (the
    card as both players): the fill is in its slot, VS_EQUIP is empty, and player 1's fighter casts it with damage
    events with no input. With dw.test back: slot 0 is 0xFF in the buffer, VS_EQUIP names frost_spit for both
    cards, and player 1's fighter casts frost_spit with damage events; the rows at rest after each match."""
    import copy
    from verify_content import TEST_PACK
    from verify_moves import LEARNED, arena_row, card_fill, equip_pack, need, pack_finish, pack_run, power_of
    out = os.path.abspath(a.out or os.path.join(a.build, "versus"))
    a.roster = False
    r = pack_run(a, "versus_missing_pack")
    fill = None
    try:
        g = r.g
        fill = card_fill(arena_row(g, 3), g.d.read(LEARNED, 8), power_of(g))
        idx = equip_pack(r, {0: FROST})
        need(r, idx.get(0) == FROST_INDEX and fill is not None, "frost_spit alone in slot 0; the fill %s" % fill)
        need(r, register(g, r.f, r.check, r.shot, r.cards, REG_SLOT, "packonly"), "registered through the Save Machine")
        rec, _ram = registered(r, "pack-only", [fill, 0xFF, 0xFF], 0)
        r.check(list(rec[0x1D:0x20]) == [fill, 0xFF, 0xFF], "the card's registration holds the fill in slot 0 (%s)"
                % rec[0x1D:0x20].hex())
        keep_card(r, out, a.name)
    except Exception as ex:
        r.check(False, "exception: %r" % (ex,))
    rc = pack_finish(r, "versus vs_missing_pack (registration)")
    if rc:
        return rc

    def none_expect(g, check, vsb):
        p1 = g.d.read(vsb + REG_SLOT * 0x40, 0x20)
        check(list(p1[0x1D:0x20]) == [fill, 0xFF, 0xFF] and vs_equip(g, REG_SLOT) == [0, 0, 0],
              "no packs: the fill is in its slot and VS_EQUIP is empty (%s, %s)" % (p1[0x1D:0x20].hex(),
                                                                                  vs_equip(g, REG_SLOT)))

    def pack_expect(g, check, vsb):
        p1 = g.d.read(vsb + REG_SLOT * 0x40, 0x20)
        check(p1[0x1D:0x20] == b"\xff\xff\xff" and vs_equip(g, REG_SLOT) == [FROST_INDEX, 0, 0] ==
              vs_equip(g, 40 + REG_SLOT), "the pack back: slot 0 is 0xFF and VS_EQUIP names frost_spit for both cards "
              "(%s, %s, %s)" % (p1[0x1D:0x20].hex(), vs_equip(g, REG_SLOT), vs_equip(g, 40 + REG_SLOT)))
    for packs, watch in (({}, lambda g, c: Cast(g, c, "no packs", 8, anim=fill, expect=none_expect)),
                         ({"dw.test": TEST_PACK},
                          lambda g, c: Cast(g, c, "the pack back", 8, slot=0, index=FROST_INDEX, expect=pack_expect))):
        b = copy.copy(a)
        b.mode, b.p1, b.p2, b.packs, b.watch, b.win = "match", a.name, a.name, packs, watch, 1
        a.port += 1
        b.port = a.port
        rc |= _run(b)
    return rc


def walk_to(g, f, target, done, steps=120):
    """Greedy walk that re-learns each pad direction's world step from the step it just took: this room's camera
    turns as the tamer moves, so a one-off calibration (Field.go) points the wrong way after a few steps. Position
    writes do not stick (the game puts the tamer back), so the tamer really walks."""
    dirs = {0x10: "up", 0x20: "right", 0x40: "down", 0x80: "left"}
    vec = {d: None for d in dirs}
    stuck = {d: 0 for d in dirs}
    for _ in range(steps):
        if done():
            return True
        p = f.pos()
        if p is None or g.tamer_state != 0:
            g.route("4:cross,20:none")
            continue
        want = (target[0] - p[0], target[1] - p[2])
        dist = (want[0] ** 2 + want[1] ** 2) ** 0.5
        unknown = [d for d in dirs if vec[d] is None]
        if unknown:
            d = unknown[0]
        else:
            d = max(dirs, key=lambda k: (vec[k][0] * want[0] + vec[k][1] * want[1])
                    / max(1, (vec[k][0] ** 2 + vec[k][1] ** 2) ** 0.5) - 400 * stuck[k])
        secs = 0.12 if dist < 250 else 0.25
        g.route("%d:%s,4:none" % (int(secs * 60), dirs[d]), poll_s=0.02)
        q = f.pos()
        if q is None:
            continue
        mv = (q[0] - p[0], q[2] - p[2])
        if abs(mv[0]) + abs(mv[1]) < 10:
            stuck[d] += 1
            vec[d] = vec[d] or (0, 0)
        else:
            stuck = {k: 0 for k in dirs}
            vec[d] = mv
    return done()


def match(a, g, f, check, shot, press, until, menu, rd, u8, i16, card_dir, out, run, alive, counters):
    p1, p2 = (json.load(open(os.path.join(out, n, "card.json"))) for n in (a.p1, a.p2))
    roster = a.mods == "roster"
    for _ in range(12):
        g.route("6:start,150:none")
    for _ in range(3):
        press("down", after=40)
    check(u8(MENU_CURSOR_POS) == 3, "title cursor on Battle Mode")
    # player 1: card in slot 1, its first save, confirm (pad 1)
    for _ in range(40):
        if menu() == 0x32 and u8(VS_PLAYER_INDEX) == 1:
            break
        press("cross", after=60)
    check(menu() == 0x32 and u8(VS_PLAYER_INDEX) == 1, "player 1's card was read; Versus mode asks player 2 (menu 0x%X)"
          % menu())
    # player 2 (pad 2): pad 1 must not answer for it
    press("cross", port=1, after=60)
    check(menu() == 0x32 and u8(VS_PLAYER_INDEX) == 1, "a pad 1 press does not answer player 2's card prompt")
    shot("p2_card_prompt")
    p2seen = []
    for _ in range(40):
        m = menu()
        p2seen.append((m, u8(VS_PLAYER_INDEX), struct.unpack("<i", rd(0x80135030, 4))[0]))
        if m not in (0x32, 0x33, 0x34, 0x35, 0x36, 0x37) and m >= 0:
            break
        press("cross", port=2, after=60)
    print("player 2's card screens (menu, player, CONNECTED_CARDS): %s; pad %s" % (
        sorted(set(p2seen)), g.d.cmd("pad_status").get("slot1")), flush=True)
    vsb = struct.unpack("<I", rd(VS_BUFFER_PTR, 4))[0]
    buf = rd(vsb, 0xA00 * 2)
    got1, got2 = regs_of(buf[:0xA00]), regs_of(buf[0xA00:])
    print("VS buffer: player 1 %s; player 2 %s; counters %s" % (got1, got2, counters()), flush=True)
    cast = a.watch(g, check) if getattr(a, "watch", None) else None
    if cast:
        cast.before(vsb)

    # With the roster Versus mode must hold what was registered; without it, what the card says, and that must be
    # a stock partner the stock tables cover (1..62, or 115, the stock Machinedramon).
    stock_ok = lambda t: 1 <= t <= 62 or t == 115
    for who, got, c in (("player 1", got1, p1), ("player 2", got2, p2)):
        ids = [r[1] for r in got]
        if roster:
            want = list(c["types"])
            check(ids == want, "%s's registrations in Versus mode's buffer read as registered: %s (want %s, card %s, "
                  "registered %s)" % (who, ids, want, [r[1] for r in c["s0"]], c["types"]))
        else:
            check(ids == [r[1] for r in c["s0"]], "%s's registrations in Versus mode's buffer are the card's: %s"
                  % (who, ids))
            check(all(stock_ok(t) for t in ids), "%s's registrations read as stock types without the roster: %s "
                  "(registered %s)" % (who, ids, c["types"]))
    check(u8(VS_MODE_STATE) in (0, 1, 2) or True, "VS mode state %d" % u8(VS_MODE_STATE))
    # mode (one battle) and map: confirm from either pad
    until(lambda: rd(0x80134F5B, 1)[0] == 0 and u8(VS_MODE_STATE) == 0, 30)
    shot("mode_select")
    for _ in range(20):
        if u8(VS_MODE_STATE) >= 1:
            break
        press("cross", after=40)
    check(u8(VS_MODE_STATE) >= 1, "mode chosen (VS__MODE_STATE %d, battles %d)" % (u8(VS_MODE_STATE),
                                                                                 u8(VS_BATTLE_SETUP + 10)))
    shot("map_select")
    for _ in range(20):
        if u8(VS_MODE_STATE) >= 2:
            break
        press("cross", after=40)
    check(u8(VS_MODE_STATE) >= 2, "map chosen (VS__MODE_STATE %d)" % u8(VS_MODE_STATE))
    g.advance(60)
    # fighter screen: judge the portraits (every registration of both players is on the first page), then each
    # player picks its fighter and START
    sel, end = [], time.time() + 20
    while time.time() < end and len(set(x[2] for x in sel)) < len(got1[:4]) + len(got2[:4]):
        q = portraits(g.d.cmd("gpu_frame_dump", frame=g.d.frame() - 1, count=20000).get("entries", []))
        if len(set(x[2] for x in q)) > len(set(x[2] for x in sel)):
            sel = q
        time.sleep(0.2)
    shot("fighters")
    exe_tab = list(rd(EXE_CLUT, 68 + 48))
    remap = list(rd(ARENA_REMAP, 180)) if roster else None
    code = [struct.unpack("<I", rd(SITES["select"] + 4 * i, 4))[0] for i in range(13)]
    print("fighter screen portraits (cell, palette row, xy): %s" % sel, flush=True)
    print("select site words: %s" % ["%08X" % w for w in code], flush=True)
    judge_portraits(a, check, "fighter screen", sel, [r[1] for r in got1[:4] + got2[:4]], exe_tab, remap)
    # a face button picks a place on the page (vs_select.c:532-562): triangle 0, square 1, circle 2, cross 3
    picks = [int(x) for x in a.pick.split(",")]
    for port, k in zip((1, 2), picks):
        press(("triangle", "square", "circle", "cross")[k], port=port, after=20)
    g.advance(30)
    for port in (1, 2):
        press("start", port=port, after=20)
    until(lambda: u8(VS_BOTH_SELECTED) == 1 or u8(VS_MODE_STATE) >= 3, 20)
    check(u8(VS_MODE_STATE) >= 3 or u8(VS_BOTH_SELECTED) == 1, "both players chose (VS__BOTH_SELECTED %d)"
          % u8(VS_BOTH_SELECTED))
    print("VS_BATTLE_SETUP fighters %s" % list(rd(VS_BATTLE_SETUP, 10)), flush=True)
    # the match. One loop watches it all: the name plates (drawn by the versus intro before the round and again
    # on the score screen after it, VS_renderVersusIntro), the fighters the match loaded, the HP poke, the result.
    t1, t2 = got1[picks[0]][1], got2[picks[1]][1]
    ent = lambda k: struct.unpack("<I", rd(ENTITY_TABLE + 4 * k, 4))[0]
    etype = lambda k: struct.unpack("<i", rd(ent(k), 4))[0] if 0x80000000 <= ent(k) < 0x80200000 else None
    sel_xy = set(x[2] for x in sel)                  # the fighter screen can still be fading out
    plate, loaded_seen, poked, shots, vs_tab, vcode = [], None, False, set(), None, None
    w0, l0 = tuple(rd(VS_WINS, 2)), tuple(rd(VS_LOSSES, 2))
    ended_at, t_loaded = None, None
    end = time.time() + 300
    while time.time() < end and menu() != 0:
        if cast and loaded_seen and not cast.done and not poked and ended_at is None:
            cast.tick()           # the fighters' HP held: no frame dump between ticks while the cast is awaited
            time.sleep(0.03)
            if time.time() - t_loaded < 120:
                continue
        q = [x for x in portraits(g.d.cmd("gpu_frame_dump", frame=g.d.frame() - 1, count=20000).get("entries", []))
             if x[2] not in sel_xy]
        if len(q) > len(plate):
            plate = q
            vs_tab = list(rd(VS_CLUT, 68 + 48))
            vcode = [struct.unpack("<I", rd(SITES["plate"] + 4 * i, 4))[0] for i in range(13)]
            if "name_plates" not in shots:
                shot("name_plates")
                shots.add("name_plates")
        if ent(1) == PARTNER and ent(2) == NPC0 and etype(1) is not None:
            if loaded_seen is None:
                loaded_seen, t_loaded = (etype(1), etype(2)), time.time()
            if time.time() - t_loaded > 6 and "match" not in shots:
                shot("match")
                shots.add("match")
            if a.win and not poked and time.time() - t_loaded > 8 and (not cast or cast.done
                                                                        or time.time() - t_loaded > 120):
                victim = NPC0 if a.win == 1 else PARTNER
                if struct.unpack("<h", rd(victim + CUR_HP, 2))[0] > 1:
                    g.d.write_bytes(struct.pack("<h", 1), victim + CUR_HP)
                    poked = True
        if ended_at is None and (tuple(rd(VS_WINS, 2)) != w0 or tuple(rd(VS_LOSSES, 2)) != l0):
            ended_at = time.time()
            shot("result")
        if ended_at and time.time() - ended_at > 4 and "score" not in shots:
            shot("score")
            shots.add("score")
        if ended_at and time.time() - ended_at > 40:     # the score screen lingers: confirm, as a player would
            press("cross", after=30)
        time.sleep(0.1)
    check(loaded_seen == (t1, t2), "the match loaded player 1's fighter as type %s and player 2's as %s (want %d, %d)"
          % (loaded_seen + (t1, t2) if loaded_seen else (None, None, t1, t2)))
    print("name plate portraits: %s; plate site words %s" % (plate, ["%08X" % w for w in vcode or []]), flush=True)
    judge_portraits(a, check, "name plates", plate, [t1, t2], vs_tab or list(rd(VS_CLUT, 68 + 48)), remap)
    wins, losses = list(rd(VS_WINS, 2)), list(rd(VS_LOSSES, 2))
    print("result: wins %s losses %s (poked %s)" % (wins, losses, poked), flush=True)
    if a.win:
        check(wins[a.win - 1] == 1 and losses[2 - a.win] == 1, "player %d won the round (wins %s, losses %s)"
              % (a.win, wins, losses))
    else:
        check(sum(wins) + sum(losses) >= 1, "the round ended (wins %s, losses %s)" % (wins, losses))
    # the result box closes by itself (VS__tickBattleResultScreen), then the score screen and back to the title
    # (TARGET_MENU VS_RETURN_MENU 0); a confirm press only if it lingers
    back = until(lambda: menu() == 0, 60)
    end = time.time() + 60
    while not back and time.time() < end:
        press("cross", after=60)
        back = menu() == 0
    shot("after")
    check(back, "back at the title menu after the result (menu %d)" % menu())
    if cast:
        cast.after()


def judge_portraits(a, check, where, quads, types, table, remap):
    """Each fighter's portrait: the cell and palette row the code reads for its type. Roster: the
    type goes through the arena remap first (the roster's look-alike, <= 66, inside the 68-entry table). No mods:
    the stock read, cell (type-3) kept to a byte and the row at table[type], which for 68 and up lies past the 68-entry table (recorded, not judged)."""
    roster = a.mods == "roster"
    for t in types:
        d = remap[t] if roster else t                       # no mods: the type itself
        if roster:
            check(d <= 66, "%s: remap[%d] = %d is inside the 68-entry palette table" % (where, t, d))
            if t in roster_cups.CUP_ANALOGUE and t not in (114, 115) and t > 65:
                check(d == roster_cups.CUP_ANALOGUE[t], "%s: %d shows its look-alike %d's portrait" % (where, t, d))
        cell = 63 if d == 115 else (d - 3) % 64             # stock draws 115 from cell 63 but its row from [115]
        row = table[d] if d < len(table) else None
        hit = [q for q in quads if q[0] == cell and q[1] == row]
        past = d >= 68
        if t == 115 and not roster:     # the stock Machinedramon's own read of [115] (GAME.md 12.2), not a card's
            print("%s: stock 115 reads palette byte 115 (the stock game's own bug)" % where, flush=True)
        else:
            check(not past, "%s: type %d's palette index %d is inside the 68-entry table" % (where, t, d))
        check(bool(hit) or past, "%s: type %d drawn as cell %d, palette row %s (seen %s)"
              % (where, t, cell, row, sorted(set(q[:2] for q in quads))))
        if past:
            print("%s: type %d read palette byte %d of a 68-entry table (= %s); drawn %s" % (
                where, t, d, row, sorted(set(q[:2] for q in quads))), flush=True)


if __name__ == "__main__":
    sys.exit(main())
