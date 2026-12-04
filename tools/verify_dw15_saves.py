#!/usr/bin/env python3
"""In-game checks of the 1.5 save conversion at start-up (content/dw15_saves.h, Part 6 Phase A), silent runs. Each
case puts a real 1.5 save (C:/Users/boura/dw15-fixtures/, frozen: Digimon World 1.5 no longer runs here, so they cannot be remade) in
<cards>/dw15/card1.mcd and
starts the game with the 1.5 Digimon toggle on (and Save Anywhere):

  converts   the start converts it (`content save converted`), into the slot the report names; CONTINUE in that slot
             loads it: the partner its pack Digimon (or the stock species the save held), money, bag, raised keys
  saves      it plays, saves through the field menu (the record keeps the key), and
  again      a second start converts nothing and CONTINUE loads the saved game again
  refused    without the toggle the save is refused with the missing-pack message and the world is not entered

  real-veemon (all four), onto-seed (182 onto the hdb seed card, which holds slot 1: the conversion goes to slot 2;
  all four), gemtech, s197, 68 (converts), 68-roster (converts with the Expanded Roster on: Gotsumon comes back).
  gemtech also: the start toast says the Glimpup Gems were handed back, the bag holds the 5 as the pack item
  dw15:item/glimpup_gem in the slot they were taken from, and one used on Agumon evolves it into Veemon.

  python tools/verify_dw15_saves.py --build <abs build-debug> [--case <name>] [--port 19840]
"""
import argparse
import os
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dw15_cards import fields, saves  # noqa: E402
from dw15_verify_common import BOOT, TOGGLE_ON, next_port  # noqa: E402
from field_drive import CURRENT_MENU, IS_SCRIPT_PAUSED  # noqa: E402
from verify_content import AGUMON, Run, bind, save_log  # noqa: E402
from verify_item_effects import evo_feed, evo_ready  # noqa: E402
from verify_items import osd_says  # noqa: E402
from verify_roster_saves import SAVE_ANYWHERE  # noqa: E402
from verify_roster_training import ROSTER_STATE  # noqa: E402

ROSTER_ON = ROSTER_STATE.split("\n", 1)[1]

FIXTURES = "C:/Users/boura/dw15-fixtures"
SEED = "C:/Users/boura/hdb-world"
MONEY, INVENTORY = 0x80134EB8, 0x8013D474
GEM, GEM_TOAST = "dw15:item/glimpup_gem", "1.5 saves converted; Glimpup Gems handed back"
# case: (fixture, seed the stock card, partner key or None, partner type with no key, the full round trip)
CASES = {
    "real-veemon": ("real-veemon", False, "dw15:digimon/veemon", None, True),
    "onto-seed": ("182", True, "dw15:digimon/exveemon", None, True),
    "gemtech": ("gemtech", False, "dw15:digimon/veemon", None, False),
    "s197": ("s197", False, None, 39, False),
    "68": ("68", False, None, 17, False),
    "68-roster": ("68", False, None, 68, False),   # the Expanded Roster on: it brings back the converted RS partner
}


def fixture(name):
    return os.path.join(FIXTURES, name, "card1.mcd" if name == "real-veemon" else "cards/dw15/card1.mcd")


def converted(r, timeout=60):
    """`content save converted` once the start-up conversion ran: its report lines."""
    end = time.time() + timeout
    while time.time() < end:
        got = r.cmd("save converted")
        if got.startswith("ran"):
            return got.splitlines()[1:]
        time.sleep(0.25)
    raise RuntimeError("the conversion never ran: %r" % got)


LOAD_CURSOR = 0x801316B8 + 7 * 16  # MENU_HIGHLIGHTS[7], the load screen's cursor: slot = pos (+0) + scroll (+3)
MEMORY_CARD_SLOT = 0x8013503C  # the slot the load screen's X picked (main_menu.c case 0x17)


def continue_slot(r, slot, enter=True):
    """Title -> CONTINUE -> the load screen (menu 0x17) -> Down until its cursor is on `slot` -> X, as Field.enter.
    enter=False: until the save log says the slot was refused; -> whether the world was entered."""
    g, f = r.g, r.f
    free = lambda: (g.partner_type and g.tamer_state == 0 and f.gstate() == 0 and f.screen() != 238
                    and f.i32(IS_SCRIPT_PAUSED) == 1)
    on = lambda: (lambda b: struct.unpack("<b", b[0:1])[0] + struct.unpack("<b", b[3:4])[0])(g.d.read(LOAD_CURSOR, 4))
    for _ in range(12):
        g.route("6:start,150:none")
    g.advance(120)
    g.route("6:down,90:none")
    picked = False
    for i in range(600):
        menu = f.i32(CURRENT_MENU)
        if not picked and menu == 0x16:  # the slots are being read: an X now would land on the load screen unseen
            g.advance(5)
            continue
        if menu == 0x18 and f.i32(MEMORY_CARD_SLOT) != slot:  # the confirm prompt for the wrong slot: never load it
            raise RuntimeError("the load screen picked slot %d, not %d" % (f.i32(MEMORY_CARD_SLOT), slot))
        if not picked and menu == 0x17:
            g.advance(30)
            for _ in range(8):  # a Down pressed while the screen settles is dropped: until the cursor is on the slot
                if on() == slot:
                    break
                g.route("6:down,20:none")
            if on() != slot:
                raise RuntimeError("the load screen's cursor never reached slot %d (%d)" % (slot, on()))
            picked = True
        if picked and not enter and "refused slot %d" % slot in save_log(r):
            return False
        g.route("6:cross,30:none" if picked else "2:cross,30:none")  # a short press: never held into the next screen
        if free() and i % 5 == 0:
            g.advance(120)
            if free():
                return True
    return False


def stock_slot(card_path, slot):
    return next((p for s, _b, p in saves(open(card_path, "rb").read()) if s == slot), None)


def run_case(a, name):
    fix, seeded, key, plain, full = CASES[name]
    src = fields(saves(open(fixture(fix), "rb").read())[0][2])
    cards = os.path.join(a.build, "verify_content", "dw15saves_%s_cards" % name)  # beside the runs: Run wipes its own
    shutil.rmtree(cards, ignore_errors=True)
    os.makedirs(os.path.join(cards, "dw15"))
    shutil.copy(fixture(fix), os.path.join(cards, "dw15", "card1.mcd"))
    if seeded:
        shutil.copy(os.path.join(SEED, "card1.mcd"), os.path.join(cards, "card1.mcd"))
    to = 1 if seeded else 0
    fails = []
    card = os.path.join(cards, "card1.mcd")

    def loaded(r, label):
        if not r.check(continue_slot(r, to), "%s: CONTINUE in slot %d entered the world" % (label, to + 1)):
            return
        lg = save_log(r)
        r.check("loaded slot %d" % to in lg, "%s: the save log says slot %d loaded" % (label, to))
        if key:
            v = bind(r, [key])[key]
            r.check(isinstance(v, int) and r.g.partner_type == v, "%s: the partner is %s (type %s, bound %s)"
                    % (label, key, r.g.partner_type, v))
            r.check(r.cmd("raised " + key).strip() == "1", "%s: %s raised" % (label, key))
        else:
            r.check(r.g.partner_type == plain, "%s: the partner is stock %d (%s)" % (label, plain, r.g.partner_type))
        r.check(r.cmd("raised dw15:digimon/veemon").strip() == "1", "%s: Veemon raised" % label)
        return lg

    # converts (+ saves)
    next_port(a)
    extra = ROSTER_ON if name.endswith("-roster") else ""
    r = Run(a, "dw15saves_" + name, TOGGLE_ON + SAVE_ANYWHERE + extra, cards=cards, boot_timeout=BOOT)
    try:
        lines = converted(r)
        print("CONVERTED\n  " + "\n  ".join(lines), flush=True)
        gems = sum(n for t, n in src["items"] if t == 127)
        if gems:
            osd_says(r, GEM_TOAST, "start")
        if not r.check("card 1: 1.5 slot 1 -> stock slot %d" % (to + 1) in lines, "converts: into slot %d" % (to + 1)):
            return r.fails
        p = stock_slot(card, to)
        r.check(p is not None and os.path.exists(os.path.join(cards, "dw15", "converted.toml")),
                "converts: the card holds it, the marker is written")
        if seeded:
            seed = open(os.path.join(SEED, "card1.mcd"), "rb").read()
            r.check(open(card + ".bak", "rb").read() == seed and stock_slot(card, 0) == saves(seed)[0][2],
                    "converts: the seed's save kept, the card backed up")
        if loaded(r, "converts"):
            money = struct.unpack("<i", r.g.d.read(MONEY, 4))[0]
            r.check(money == src["money"], "converts: money %d (the 1.5 save's %d)" % (money, src["money"]))
            inv = r.g.d.read(INVENTORY, 0x5B)
            bag = [(inv[i], inv[30 + i]) for i in range(30) if inv[i] != 0xFF and inv[30 + i]]
            gem = bind(r, [GEM])[GEM] if gems else None
            want = [(gem if t == 127 else t, n) for t, n in src["items"]]
            r.check(bag == want, "converts: the bag %s (the 1.5 bag, its Gems the pack item %s: %s)" % (bag, GEM, want))
            if gems and r.check(isinstance(gem, int), "the Gem is bound (%s)" % gem) and evo_ready(r, AGUMON):
                veemon = bind(r, ["dw15:digimon/veemon"])["dw15:digimon/veemon"]
                got = evo_feed(r, list(inv[:30]).index(gem))
                r.check(got and got[1] == got[0] - 1 and r.g.partner_type == veemon,
                        "a Gem used on Agumon: Veemon (%s, bound %s), the stack %s" % (r.g.partner_type, veemon, got))
            if full:
                lg0 = save_log(r)
                save_field(r)
                lg = save_log(r)[len(lg0):]
                r.check("saved slot %d" % to in lg and (key is None or key in lg),
                        "saves: the save layer recorded slot %d with %s (%s)" % (to, key, lg.strip()[-200:]))
                q = stock_slot(card, to)
                r.check(q is not None and fields(q)["checksum_ok"] and (key is None or struct.unpack_from(
                    "<i", q, 0x1B8)[0] < 180), "saves: the card holds a stand-in again")
    finally:
        r.g.shutdown()
        fails += r.fails
    if not full:
        return fails
    # again
    next_port(a)
    r = Run(a, "dw15saves_%s_again" % name, TOGGLE_ON + SAVE_ANYWHERE, cards=cards, boot_timeout=BOOT)
    try:
        r.check(converted(r) == [], "again: nothing converted")
        loaded(r, "again")
    finally:
        r.g.shutdown()
        fails += r.fails
    # refused
    next_port(a)
    r = Run(a, "dw15saves_%s_refused" % name, SAVE_ANYWHERE, cards=cards, boot_timeout=BOOT)
    try:
        entered = continue_slot(r, to, enter=False)
        lg = save_log(r)
        r.check(not entered and "refused slot %d" % to in lg and "dw15" in lg and "not installed" in lg,
                "refused: without the toggle the save is refused for the missing pack dw15 (%s)" % lg.strip()[-200:])
    finally:
        r.g.shutdown()
        fails += r.fails
    return fails


def save_field(r):
    """Save Anywhere through the field menu (Field.save_here's steps), to the slot that was loaded."""
    from field_drive import HOUR, MENU_CURSOR, TRI_STATE, YES_NO
    g, f = r.g, r.f
    g.d.write_bytes(struct.pack("<hh", 12, 0), HOUR)
    f.wait_for(lambda: not g.para_condition & 1, 5)
    g.route("6:triangle,40:none")
    r.check(f.wait_for(lambda: f.i32(TRI_STATE) == -1, 10), "saves: field menu open")
    g.route("6:left,20:none")
    r.check(struct.unpack("<h", g.d.read(MENU_CURSOR, 2))[0] == 6, "saves: cursor on Save")
    g.route("6:cross,30:none")
    r.check(f.wait_for(lambda: f.i32(CURRENT_MENU) == 0x45, 10), "saves: save prompt open")
    if g.d.read(YES_NO, 1)[0] != 0:
        g.route("6:up,20:none")
    g.route("6:cross,30:none")
    f.wait_for(lambda: f.i32(CURRENT_MENU) in (-1, 3, 0x42, 0x46), 20)
    r.check(f.i32(CURRENT_MENU) == -1, "saves: saved without a card error")
    time.sleep(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--build", required=True)
    ap.add_argument("--case", choices=sorted(CASES), action="append")
    ap.add_argument("--port", type=int, default=19840)
    a = ap.parse_args()
    a.seed = SEED
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read()
    results = {}
    try:
        for name in a.case or list(CASES):
            try:
                results[name] = run_case(a, name)
            except Exception as e:  # noqa: BLE001 - a case that crashes is a failed case; the others still run
                results[name] = ["crashed: %s" % e]
                print("FAIL %s crashed: %s" % (name, e), flush=True)
    finally:
        open(state, "wb").write(keep)
    for name, fails in results.items():
        print("RESULT %s: %s" % (name, "PASS" if not fails else "FAIL %s" % fails), flush=True)
    return 0 if all(not f for f in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
