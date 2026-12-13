#!/usr/bin/env python3
"""Pack item effects in the running game (Part 7 Phase B, docs/CONTENT.md "Items"), each mode with packs/dw.test
installed. Every item is used through the bag (field) or the battle's item box, as a player would; values are read
before and after at the recon's offsets (PARTNER_ENTITY, PARTNER_PARA, FighterData).

  gate     ITEM_PARA's gate byte (+0x1C) of the gem (use none) 0xFF, salve and chip (field) 0, antidote (battle) 1,
           tonic (both) 2. In the field the antidote's Use is not taken (the bag and the partner unchanged) and the
           chip's is; in battle the chip's is not and the antidote's is.
  heal     tonic (700 HP, 300 MP): one rise of 700 HP and of 300 MP in the field and in battle, one fewer each time;
           at base HP - 100 it rises 100 (capped at base HP and MP); thrown at a partner fallen in battle (its HP taken
           to 0 through hpDamageBuffer), HP stays 0 and the tonic is gone.
  cure     salve in the field clears condition bits 0x20 and 0x40 and the injury, sickness and area timers; antidote
           thrown at a poisoned partner (fighter[0].flags bit 0) clears it.
  revive   phoenix thrown at the partner fallen in battle: animation 0x2C, HP reaches base HP, the death countdown
           stops and the fight goes on.
  stat     chip in the field: offense +30, base HP +200, current HP unchanged; offense 990 + 30 gives 999. brace
           thrown in battle: HP +500, no base stat changes, and after the fight is won the six base stats are the
           pre-fight ones plus the win's STATS_GAINS (the stat effect does nothing in battle).
  set_var  A throwaway pack dw.xvar beside dw.test, its elixir a set_var then a heal of 300: with 32 variables of
           dw.xvar set, the set_var is refused (logged, content.item.effect_failed +1) and the heal still applies (HP
           +300), the elixir used. A second throwaway pack dw.xover (loaded after dw.test) overrides the salve's effects
           with a set_var of over_used: a salve used in the field makes `content var get dw.xover over_used` 1 and
           leaves dw.test's over_used unset (an override's set_var sets the overriding pack's variable). Then a token
           used in the field and one thrown in battle make `content var get dw.test tokens_used` 2.
  food     A throwaway pack dw.xbun overrides the bun to use "both". Hungry, energy at the threshold - 1: the snack
           clears the hungry bit and runs setFoodTimer, happiness +5 +5, discipline -1 +1, weight +2, tiredness -5,
           lifetime +1, poopLevel -1, the training boost cancelled, animation 0xB. Full: the snack (refuse_when_full)
           is refused (head shake, kept, nothing changed, logged once); the bun is eaten with happiness -3 and
           discipline -2 once; a stock Giant Meat the same, the stock way. dw.xbun's feast (two food effects of energy
           10, hungry at the threshold - 1) gets the hunger work once: +5, +1, the bit cleared, no -3/-2. In battle the thrown bun changes nothing but its
           count. Each feed's changes are read across the two samples its boost flag goes 0x29 -> 0 in.
  refuse   At discipline 0 a stock Small Recovery is refused in 14-20 of 20 tries (the stock roll); a pack tonic in
           none (each try's outcome printed). A full partner refuses the snack twice on one map: one `refused` line;
           after a map load a third refusal logs a second line.
  evolve   Agumon fed evo_greymon becomes Greymon: when the scene starts EVOLUTION_TARGET is 5 and HAS_USED_EVOITEM 1,
           one fewer. Koromon fed evo_greymon is refused (`from`), kept, and with ITEM_SCOLD_FLAG 2 before it the flag
           reads 2 after (a pack refusal does not spend the "after a scold" grace). Koromon fed evo_tester becomes the
           tester: its slot bound (the plan log's "bound" line names that value), and after a map load it is still the
           partner, still bound. Agumon fed evo_tester is refused (the same level), and dw.xsame:item/same (a throwaway
           pack's item, no `from`, into Agumon) is refused because the target is the partner. A second session with a
           generated pack of 75 Digimon, every slot pinned by `content slot bind`: Agumon fed evo_tester is refused for
           the level with no bind tried (no ERROR); Koromon fed evo_tester is refused, kept, an ERROR names the item and
           the target, and nothing evolves.
  teach    Agumon fed the frost_disk (Frost Spit not learned) learns it: its LEARNED_EXTRA bit set, one fewer, no head
           shake, the plan log's `taught` line.
  teach_refused  Agumon fed the frost_disk (taught: one fewer, the bit set), then fed it again: refused, as it knows
           the move; then (after a map load) Gabumon (not a learner) not knowing it: refused. Each refusal a head shake,
           the stack kept, the bit unchanged, and its reason logged.
  teach_114 (--roster) Partner 114 (the roster's ORIGINAL_TYPES row 115: Machinedramon's effect type) fed a temp
           thunder_disk teaching a move with Thunder Justice's animation and effect: taught (getOriginalType's type).
  override A throwaway pack dw.xstock overrides stock:item/sm_recovery (name "Tiny Tonic", description "Restores a
           little HP.", price 60, use "field", an icon) and stock:item/auto_pilot (merit_price 7, sort "food",
           droppable false): ITEM_PARA[0] holds the name, price and gate 0 over the stock row, ITEM_PARA[22] merit 7,
           sort 2 and droppable 0 over its row; ITEM_DESCS[0] points past the arena into the stock description block, reading the description; the
           report lists the fields applied and the icon not applied; the bag draws the name (name_on_screen) and the
           description (its pixels change when the row is blanked); a field use heals the stock 500 once; a savestate
           taken then, its description row scribbled after the save, loads it back; the sell list pays 30; in battle
           its Use is not taken. Relaunched without dw.xstock: ITEM_PARA[0], [22] and ITEM_DESCS[0] are the disc's, the
           block is there and empty, the report names no override, and the battle Use is taken.

  --roster turns the Expanded Roster on (Run adds it).

  python tools/verify_item_effects.py heal --build <abs build> --seed C:/Users/boura/hdb-world --port 7890
"""
import argparse
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dwgame import kept_state                                                   # noqa: E402
from field_drive import PARTNER_ANIM, PARTNER_MAX_HP, PARTNER_STATS     # noqa: E402
from verify_content import (ARENA, FIRST_SLOT, GABUMON, KOROMON, AGUMON, GREYMON, L, N_SLOTS, ROOT, TEST_PACK, TESTER, Run,  # noqa: E402
                            bind, install_packs, relaunch, setup, slot_finish, slot_table, tester_copy, var_get, var_set)
from verify_roster_training import fresh                                        # noqa: E402
from verify_items import (COMBAT_DATA_PTR, HEALING_VALUES, TAMER_ITEM, bag_cursor_to, bag_view, box_state,  # noqa: E402
                          close_bag, give, goto_bag, goto_shop, i16, leave_routine, name_on_screen, outside_figures,
                          pixels, press, sell_price, use_slot0, win_with_drops)

PARA = 0x80138460                         # PARTNER_PARA: condition u32 +0, areaEffectTimer +0x34, sickness +0x36, injury +0x38
DEATH_COUNTDOWN = 0x80134D6A              # i16: the fight ends at 0xAB (BTL_isBattleFinished)
COUNTDOWN_TIMER = 0x80073E78 + 0x26       # BTL_DEATH_COUNTDOWN.data.timer (GsSPRITE, step, timer): -1 = not up
STATS_GAINS = 0x8013D468                  # i16[6]: hp, mp, off, def, speed, brains, added after a win
INITIAL_COMBAT_STATS = 0x8013D610         # i16[6] per fighter, the partner's first: copied at BTL_setup
DEAD = 0x8000                             # FighterData.flags: 0 poisoned, 15 dead
SHAKES = (0x0D, 0x19)                     # partnerTickFeedItem's refusal animations (partner.c:425-515, tamer.c:1648)
ITEM_SCOLD_FLAG = 0x80134C59              # u8: 1 after a discipline refusal, 2 after the scold (the next item taken)
FEAST = "dw.xbun:item/feast"
CURRENT_FRAME = 0x80134F08                # u16: the field frame counter the partner's ticks test (% 200, % 1200)
SM_RECOVERY, GIANT_MEAT = 0x00, 0x27      # stock item ids (Meat, 0x26, is the seed partner's favourite food)


def key(name):
    return name if ":" in name else "dw.test:item/" + name


def gate_of(g, v):
    return g.d.read(ARENA + L["CONTENT_OFF_ITEM_PARA"] + 32 * v + 0x1C, 1)[0]


def base6(g):
    """hp, mp, off, def, speed, brains: STATS_GAINS's order."""
    off, de, spd, brn = struct.unpack("<4h", g.d.read(PARTNER_STATS, 8))
    hp, mp = struct.unpack("<2h", g.d.read(PARTNER_MAX_HP, 4))
    return [hp, mp, off, de, spd, brn]


def cur(g):
    return struct.unpack("<2h", g.d.read(PARTNER_MAX_HP + 4, 4))


def fighter0(g):
    return struct.unpack("<I", g.d.read(COMBAT_DATA_PTR, 4))[0]


def snapshot(r):
    """What an item could change and time does not: the bag, the partner's stats block (base and current), and
    PARTNER_PARA's condition, discipline, happiness and weight."""
    g = r.g
    return (bytes(r.f.bag()), g.d.read(PARTNER_STATS, 0x18), g.d.read(PARA, 4), g.d.read(PARA + 0x28, 4),
            g.d.read(PARA + 0x42, 2))


def session(a, name, items, packs=None):
    """A game with packs/dw.test (and `packs` {folder: source} beside it), in the field, the bag holding only `items`
    [(name or full key, count)] in that order (slot i)."""
    cleanup = install_packs(a, dict({"dw.test": TEST_PACK}, **(packs or {})))
    try:
        r = Run(a, "effects_" + name, "")
    except BaseException:
        cleanup()
        raise
    r.cleanup = cleanup
    r.v = {}
    if not r.check(r.wait_filled(), "dw.content filled the arena"):
        return r
    r.f.enter()
    r.f.set_bag([])
    for i, (n, c) in enumerate(items):
        got = give(r, key(n), c)
        r.check(isinstance(got, tuple) and got[1] == i, "%s x%d given into bag slot %d (%s)" % (n, c, i, got))
        r.v[n] = got[0] if isinstance(got, tuple) else None
    return r


def open_battle_box(r):
    g, f = r.g, r.f
    for _ in range(10):
        if box_state(g, 1) == 1:
            return True
        press(g, "triangle", 30)              # tamerTickBattle: CANCEL (triangle, US) -> addInventoryUI
        f.wait_for(lambda: box_state(g, 1) == 1, 3)
    return r.check(False, "the battle's item menu is open")


def close_battle_box(r):
    for _ in range(6):
        if box_state(r.g, 1) != 1 and box_state(r.g, 2) != 1:
            return
        press(r.g, "triangle", 20)


def use(r, slot, battle, watch=None, frames=900, refusable=False):
    """Bag `slot` used through the item box (verify_items.use_slot0's checked presses, no stat written), the bag or
    the battle's item box already open. False: Use was not taken (the item box stayed up; it is closed again).
    True: then stepped a frame at a time, watch() each frame, until the stack changed and he is idle again (the
    tamer in the field; in battle the item gone from his hand), and 20 frames more. `refusable` (field): a head shake
    (partner animation 13, or 0x19 after a refusal not yet scolded; tamer.c:1648) ends it too, the stack unchanged;
    r.shook says whether one was seen."""
    g, f = r.g, r.f
    amount = lambda: f.bag()[30 + slot]
    before = amount()
    bag_cursor_to(f, slot)
    for _ in range(20):                       # selectRegularInventory -> the item box (box 2), on Use
        if box_state(g, 2) == 1:
            break
        press(g, "cross", 20)
    for _ in range(6):                        # selectOptionMenu: Use -> INVENTORY_ACTION 5, the boxes close
        if box_state(g, 2) != 1:
            break
        press(g, "cross", 10)
    if box_state(g, 2) == 1:
        if battle:
            close_battle_box(r)
        else:
            close_bag(f)
        return False
    settle, r.shook = 0, False
    for _ in range(frames):
        g.advance(1)
        if watch:
            watch()
        if refusable and g.d.read(PARTNER_ANIM, 1)[0] in SHAKES:
            r.shook = True
        idle = (g.d.read(TAMER_ITEM + 8, 1)[0] == 0xFF) if battle else g.tamer_state == 0
        settle = settle + 1 if idle and (amount() != before or r.shook) else 0
        if settle > 20:
            break
    if not battle:
        close_bag(f)
    return True


class Rises:
    """Per-frame rises of HP (net of fighter 0's hpDamageBuffer in battle, as use_slot0 reads it) and of MP."""
    def __init__(self, g, battle):
        self.g, self.battle, self.hp, self.mp = g, battle, [], []
        self.last = self.read()

    def read(self):
        g = self.g
        if not self.battle:
            return cur(g)
        buf = fighter0(g) + 0x2E
        for _ in range(20):
            b0, (h, m), b1 = i16(g, buf), cur(g), i16(g, buf)
            if b0 == b1:
                break
        return h - b1, m

    def __call__(self):
        now = self.read()
        if now[0] > self.last[0]:
            self.hp.append(now[0] - self.last[0])
        if now[1] > self.last[1]:
            self.mp.append(now[1] - self.last[1])
        self.last = now


def fall(r):
    """The partner's HP taken to 0 the game's way: the whole of it into hpDamageBuffer, drained by damageTick, until
    BTL_isBattleFinished sees the death animation (0x2B)."""
    g, f = r.g, r.f
    g.d.write_bytes(struct.pack("<h", cur(g)[0]), fighter0(g) + 0x2E)
    return r.check(f.wait_for(lambda: cur(g)[0] == 0 and g.d.read(PARTNER_ANIM, 1)[0] == 0x2B, 20),
                   "the partner fell: HP 0, animation 0x2B (HP %d, anim 0x%02X)" % (cur(g)[0], g.d.read(PARTNER_ANIM, 1)[0]))


def in_battle(r):
    if not r.check(r.battle(), "a battle runs"):
        return False
    r.g.advance(120)
    return True


def finish(r, label):
    print("COUNTERS %s" % {k: v for k, v in r.counters().items() if k.startswith("content.item")}, flush=True)
    return slot_finish(r, label)


# ---- modes -------------------------------------------------------------------------------------------------------

def gate(a):
    r = session(a, "gate", [("antidote", 3), ("chip", 3), ("tonic", 1), ("salve", 1), ("gem", 1)])
    g, f, check = r.g, r.f, r.check
    try:
        want = {"gem": 0xFF, "salve": 0, "chip": 0, "antidote": 1, "tonic": 2}
        got = {n: gate_of(g, r.v[n]) for n in want if r.v.get(n) is not None}
        check(got == want, "ITEM_PARA gate bytes: %s (want %s)" % (got, want))
        g.d.write_bytes(struct.pack("<h", 100), PARA + 0x28)          # discipline: no stock scold either way
        s0 = snapshot(r)
        if goto_bag(f):
            took = use(r, 0, False)
            check(not took, "field: the antidote's Use is not taken (the item box stays up)")
            g.advance(60)
            check(snapshot(r) == s0, "field: the bag, the partner's stats and PARTNER_PARA are unchanged")
        off = base6(g)[2]
        if goto_bag(f):
            took = use(r, 1, False)
            check(took and f.bag()[31] == 2 and base6(g)[2] == min(off + 30, 999),
                  "field: the chip's Use is taken (chip %d, offense %d -> %d)" % (f.bag()[31], off, base6(g)[2]))
        if in_battle(r):
            stats = base6(g)
            if open_battle_box(r):
                took = use(r, 1, True)
                check(not took, "battle: the chip's Use is not taken")
                check(f.bag()[31] == 2 and base6(g)[2:] == stats[2:], "battle: the chip stack and the base stats "
                      "are unchanged (chip %d)" % f.bag()[31])
            if open_battle_box(r):
                took = use(r, 0, True)
                check(took and f.bag()[30] == 2, "battle: the antidote's Use is taken (antidote %d)" % f.bag()[30])
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "gate")


def heal(a):
    r = session(a, "heal", [("tonic", 6)])
    g, f, check = r.g, r.f, r.check
    try:
        if goto_bag(f):
            rises, left = use_slot0(f, False)         # HP and MP 5000 of 9999 first
            check(rises == [700] and left == 5 and cur(g) == (5700, 5300),
                  "field: one rise of 700 HP (%s), MP 5000 -> %d, 5 left (%s)" % (rises, cur(g)[1], left))
            close_bag(f)
        g.d.write_bytes(struct.pack("<4h", 2000, 1000, 1900, 800), PARTNER_MAX_HP)
        if goto_bag(f):
            use(r, 0, False)
            check(cur(g) == (2000, 1000) and f.bag()[30] == 4, "field, capped: HP 1900 -> %d and MP 800 -> %d (base "
                  "2000, 1000), 4 left (%s)" % (cur(g) + (f.bag()[30],)))
        if in_battle(r):
            g.d.write_bytes(struct.pack("<4h", 9999, 9999, 5000, 5000), PARTNER_MAX_HP)
            if open_battle_box(r):
                w = Rises(g, True)
                use(r, 0, True, w)
                check(w.hp == [700] and w.mp == [300] and f.bag()[30] == 3,
                      "battle: one rise of 700 HP (%s) and of 300 MP (%s), 3 left (%d)" % (w.hp, w.mp, f.bag()[30]))
            if fall(r) and open_battle_box(r):
                seen = []
                use(r, 0, True, lambda: seen.append(cur(g)[0]))
                check(seen and max(seen) == 0 and f.bag()[30] == 2, "battle, fallen: thrown, HP stays 0 (max %s) and "
                      "the tonic is gone (2 left: %d)" % (max(seen) if seen else None, f.bag()[30]))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "heal")


def cure(a):
    r = session(a, "cure", [("salve", 3), ("antidote", 3)])
    g, f, check = r.g, r.f, r.check
    try:
        cond = struct.unpack("<I", g.d.read(PARA, 4))[0]
        g.d.write_bytes(struct.pack("<I", cond | 0x60), PARA)
        # areaEffect (counts up every tick; 1250 is 1150 ticks short of its next 1200 mark), sickness, injury timers
        g.d.write_bytes(struct.pack("<3h", 1250, 100, 100), PARA + 0x34)
        if goto_bag(f):
            use(r, 0, False)
            c = struct.unpack("<I", g.d.read(PARA, 4))[0]
            t = struct.unpack("<3h", g.d.read(PARA + 0x34, 6))
            check(c & 0x60 == 0 and t[1:] == (0, 0) and t[0] < 1250 and f.bag()[30] == 2, "field: salve cleared injured and sick "
                  "(condition 0x%X), timers (area, sickness, injury) %s, area reset from 1250, 2 left (%d)" % (c, t, f.bag()[30]))
        g.d.write_bytes(struct.pack("<I", cond & ~0x60), PARA)          # the battle half never rests on the field's
        if in_battle(r):
            at = fighter0(g) + 0x34
            g.d.write_bytes(struct.pack("<H", struct.unpack("<H", g.d.read(at, 2))[0] | 1), at)
            check(struct.unpack("<H", g.d.read(at, 2))[0] & 1, "battle: the partner is poisoned (flags bit 0)")
            if open_battle_box(r):
                use(r, 1, True)
                fl = struct.unpack("<H", g.d.read(at, 2))[0]
                check(fl & 1 == 0 and f.bag()[31] == 2, "battle: antidote cleared the poison (flags 0x%04X), 2 left "
                      "(%d)" % (fl, f.bag()[31]))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "cure")


def revive(a):
    r = session(a, "revive", [("phoenix", 3)])
    g, f, check = r.g, r.f, r.check
    try:
        if in_battle(r):
            g.d.write_bytes(struct.pack("<4h", 3000, 9999, 3000, 9999), PARTNER_MAX_HP)
            fell = fall(r)
            check(f.wait_for(lambda: i16(g, DEATH_COUNTDOWN) >= 0x14, 20) and i16(g, COUNTDOWN_TIMER) != -1,
                  "the on-screen death countdown is up (DEATH_COUNTDOWN %d, its timer %d)"
                  % (i16(g, DEATH_COUNTDOWN), i16(g, COUNTDOWN_TIMER)))
            if fell and open_battle_box(r):
                at = fighter0(g) + 0x34
                g.d.write_bytes(struct.pack("<H", struct.unpack("<H", g.d.read(at, 2))[0] | 1), at)   # poisoned too
                anims, hps, timers = set(), [], []

                def watch():
                    a_ = g.d.read(PARTNER_ANIM, 1)[0]
                    if a_ == 0x2C and 0x2C not in anims:   # the frame the handler ran: the timer before and now
                        timers[:] = [timers[-1] if timers else None, i16(g, COUNTDOWN_TIMER)]
                    elif 0x2C not in anims:
                        timers[:] = [i16(g, COUNTDOWN_TIMER)]
                    anims.add(a_)
                    hps.append(cur(g)[0])
                use(r, 0, True, watch)
                check(len(timers) == 2 and timers[0] is not None and timers[0] != -1 and timers[1] == -1,
                      "BTL_removeDeathCountdown: the countdown's timer %s the frame before 0x2C, %s with it"
                      % tuple((timers + [None, None])[:2]))
                fl0 = struct.unpack("<H", g.d.read(at, 2))[0]
                check(fl0 & 1 == 0, "full revive in battle cured the poison too (flags 0x%04X)" % fl0)
                check(0x2C in anims, "the get-up animation 0x2C ran (animations seen %s)" % sorted(anims))
                check(hps and max(hps) == 3000, "HP 0 -> base HP 3000 (max %s)" % (max(hps) if hps else None))
                check(f.bag()[30] == 2, "the phoenix is gone (2 left: %d)" % f.bag()[30])
                g.advance(180)
                fl = struct.unpack("<H", g.d.read(fighter0(g) + 0x34, 2))[0]
                check(f.gstate() == 1 and i16(g, DEATH_COUNTDOWN) == 0 and fl & DEAD == 0 and cur(g)[0] > 0,
                      "3 s later the fight goes on: game state %d, DEATH_COUNTDOWN %d, flags 0x%04X, HP %d"
                      % (f.gstate(), i16(g, DEATH_COUNTDOWN), fl, cur(g)[0]))
                r.shot("revived")
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "revive")


def stat(a):
    r = session(a, "stat", [("chip", 3), ("brace", 3)])
    g, f, check = r.g, r.f, r.check
    try:
        g.d.write_bytes(struct.pack("<h", 100), PARTNER_STATS)
        g.d.write_bytes(struct.pack("<4h", 2000, 1000, 1500, 800), PARTNER_MAX_HP)
        b0 = base6(g)
        if goto_bag(f):
            use(r, 0, False)
            b = base6(g)
            check(b == [2200, 1000, 130] + b0[3:] and cur(g) == (1500, 800) and f.bag()[30] == 2,
                  "field: chip gave offense 100 -> %d, base HP 2000 -> %d, the rest unchanged (%s), current HP/MP "
                  "%s, 2 left (%d)" % (b[2], b[0], b, cur(g), f.bag()[30]))
        g.d.write_bytes(struct.pack("<h", 990), PARTNER_STATS)
        if goto_bag(f):
            use(r, 0, False)
            check(base6(g)[2] == 999 and base6(g)[0] == 2400, "field: offense 990 + 30 gives %d (base HP %d)"
                  % (base6(g)[2], base6(g)[0]))
        pre = base6(g)
        if in_battle(r):
            init = list(struct.unpack("<6h", g.d.read(INITIAL_COMBAT_STATS, 12)))
            check(init == pre, "BTL_setup kept the pre-fight stats %s (%s)" % (pre, init))
            g.d.write_bytes(struct.pack("<2h", pre[0] - 1000, pre[1]), PARTNER_MAX_HP + 4)
            if open_battle_box(r):
                w = Rises(g, True)
                use(r, 1, True, w)
                check(w.hp == [500] and f.bag()[31] == 2, "battle: brace raised HP once by 500 (%s), 2 left (%d)"
                      % (w.hp, f.bag()[31]))
                check(base6(g) == pre, "battle: the base stats are unchanged, defense %d (stat does nothing in "
                      "battle: %s)" % (base6(g)[3], base6(g)))
            gains = [0] * 6

            def watch():                      # the stats box zeroes each STATS_GAINS row as it adds it: keep the most
                now = struct.unpack("<6h", g.d.read(STATS_GAINS, 12))
                gains[:] = [max(x, y) for x, y in zip(gains, now)]
            if win_with_drops(r, f.enemies(), watch):
                caps = [9999, 9999, 999, 999, 999, 999]
                want = [min(p + d, c) for p, d, c in zip(pre, gains, caps)]
                check(base6(g) == want, "after the win: the base stats %s are the pre-fight %s plus the win's "
                      "STATS_GAINS %s, defense not +40" % (base6(g), pre, gains))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "stat")


ELIXIR = "dw.xvar:item/elixir"


def var_pack(a):
    """A throwaway pack beside dw.test, so dw.test's slot order is untouched: dw.xvar:item/elixir (field), a set_var
    (add 1) then a heal of 300 HP, with the gem's synthetic icon. -> its folder."""
    src = os.path.join(a.build, "verify_content", "effects_xvar_pack")
    shutil.rmtree(src, ignore_errors=True)
    d = os.path.join(src, "items", "elixir")
    os.makedirs(d)
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.xvar"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    with open(os.path.join(d, "item.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nname = "Test Elixir"\ndescription = "Counts, then heals 300 HP."\nprice = 100\n'
                 'merit_price = 0\nuse = "field"\ndroppable = true\nsort = "heal"\nicon = "icon.tim"\n\n'
                 '[[effect]]\ntype = "set_var"\nname = "elixirs_used"\nadd = 1\n\n'
                 '[[effect]]\ntype = "heal"\nhp = 300\n')
    shutil.copy(os.path.join(TEST_PACK, "items", "gem", "icon.tim"), d)
    return src


def over_pack(a):
    """A throwaway pack loaded after dw.test, overrides only: `[override."dw.test:item/salve"] effect = [set_var
    over_used add 1]`. -> its folder."""
    src = os.path.join(a.build, "verify_content", "effects_xover_pack")
    shutil.rmtree(src, ignore_errors=True)
    os.makedirs(src)
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.xover"\nversion = "1.0.0"\ncontent_system = "1.0"\nload_after = ["dw.test"]\n\n'
                 '[override."dw.test:item/salve"]\neffect = [{ type = "set_var", name = "over_used", add = 1 }]\n')
    return src


def set_var_mode(a):
    r = session(a, "set_var", [("token", 3), (ELIXIR, 3), ("salve", 3)],
                packs={"dw.xvar": var_pack(a), "dw.xover": over_pack(a)})
    g, f, check = r.g, r.f, r.check
    try:
        got = [var_set(r, "dw.xvar", "v%02d" % i, i) for i in range(32)]
        check(got == ["ok"] * 32, "32 variables of dw.xvar set (%s)" % sorted(set(got)))
        c0 = r.counters().get("content.item.effect_failed", 0)
        mp = cur(g)[1]
        g.d.write_bytes(struct.pack("<h", 2000), PARTNER_MAX_HP)
        g.d.write_bytes(struct.pack("<h", 1000), PARTNER_MAX_HP + 4)
        if goto_bag(f):
            use(r, 1, False)
            log = open(r.log, encoding="utf-8", errors="replace").read()
            m = re.search(r"dw\.content: item dw\.xvar:item/elixir: effect 0 \(set_var\) not applied: (.*)", log)
            check(m is not None, "the refusal is logged (%s)" % (m.group(0) if m else "no line"))
            check(r.counters().get("content.item.effect_failed", 0) == c0 + 1, "content.item.effect_failed rose by 1 "
                  "(%d -> %d)" % (c0, r.counters().get("content.item.effect_failed", 0)))
            check(cur(g) == (1300, mp), "the next effect still applied: HP 1000 -> %d of 2000 (heal 300), MP %d"
                  % cur(g))
            check(not isinstance(var_get(r, "dw.xvar", "elixirs_used"), int) and f.bag()[31] == 2,
                  "elixirs_used is not set (%r) and the elixir was used (2 left: %d)"
                  % (var_get(r, "dw.xvar", "elixirs_used"), f.bag()[31]))
        if goto_bag(f):
            use(r, 2, False)
            mine, owner = var_get(r, "dw.xover", "over_used"), var_get(r, "dw.test", "over_used")
            check(mine == 1 and not isinstance(owner, int) and f.bag()[32] == 2,
                  "dw.xover's override of the salve: dw.xover over_used %r (want 1), dw.test over_used %r (want unset), "
                  "2 left (%d)" % (mine, owner, f.bag()[32]))
        if goto_bag(f):
            use(r, 0, False)
            check(var_get(r, "dw.test", "tokens_used") == 1, "field: tokens_used %r" % var_get(r, "dw.test", "tokens_used"))
        if in_battle(r) and open_battle_box(r):
            use(r, 0, True)
            check(var_get(r, "dw.test", "tokens_used") == 2 and f.bag()[30] == 1, "thrown in battle: tokens_used %r, "
                  "1 left (%d)" % (var_get(r, "dw.test", "tokens_used"), f.bag()[30]))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "set_var")


# ---- food and refusal (Task 3) -----------------------------------------------------------------------------------

# PARTNER_PARA fields (include/dw/params.h): {name: (offset, format)}
PF = {"cond": (0x00, "<I"), "poop": (0x18, "<h"), "tired": (0x22, "<h"), "disc": (0x28, "<h"), "happy": (0x2A, "<h"),
      "hunger_hour": (0x3A, "<h"), "energy": (0x3C, "<h"), "food": (0x3E, "<h"), "starve": (0x40, "<h"),
      "weight": (0x42, "<h"), "life": (0x48, "<h"), "boost": (0x4C, "<3h")}


def para(g):
    b = g.d.read(PARA, 0x54)
    out = {k: struct.unpack_from(f, b, o) for k, (o, f) in PF.items()}
    return {k: v if len(v) > 1 else v[0] for k, v in out.items()}


def put_para(g, **kw):
    for k, v in kw.items():
        o, f = PF[k]
        g.d.write_bytes(struct.pack(f, *(v if isinstance(v, tuple) else (v,))), PARA + o)


def raise_row(g):
    """The partner's RAISE_DATA row in the arena (dw.core moves the game's reads there): energyCap +8,
    energyThreshold +9, favoriteFood +0x11."""
    b = g.d.read(ARENA + L["CONTENT_OFF_RAISE"] + L["CONTENT_STRIDE_RAISE"] * g.partner_type, 28)
    return {"cap": b[8], "threshold": b[9], "favorite": b[0x11]}


def prep(g, hungry, energy):
    """Mid-range values every food change shows in (discipline 0 would clamp a -2 away; tickConditionBoundaries),
    a training boost running, sleepy clear; hungry: bit 4 with the starvation timer far from 0 and foodLevel 0; full:
    bit 4 clear and foodLevel far from 0. The food timer's two fields hold sentinels setFoodTimer overwrites."""
    c = struct.unpack("<I", g.d.read(PARA, 4))[0] & ~0x05
    put_para(g, cond=c | (4 if hungry else 0), poop=100, tired=20, disc=50, happy=50, hunger_hour=99, energy=energy,
             food=0 if hungry else 500, starve=180 if hungry else 0, weight=20, life=100, boost=(0x29, 12, 6000))


def feed(r, slot):
    """Bag `slot` fed in the field (refusable). -> [(stack, para, partner animation, CURRENT_FRAME)] a sample each
    step, the first before the bag opens; None when the bag does not open. The game runs on while it is sampled
    (Game.advance only waits), so one sample's reads may straddle a frame."""
    g, f = r.g, r.f
    frames = []

    def watch():
        frames.append((f.bag()[30 + slot], para(g), g.d.read(PARTNER_ANIM, 1)[0],
                       struct.unpack("<H", g.d.read(CURRENT_FRAME, 2))[0]))
    watch()
    if not goto_bag(f):
        return None
    use(r, slot, False, watch, refusable=True)
    return frames


def eaten(frames):
    """-> (PARTNER_PARA in the last sample before the feed, in the first after it, animations from then on, whether a
    200-frame tick boundary lies between the two), or None (the stack never dropped, or no feed seen). The handler
    and partnerHandleFoodFeed run in one frame (partnerTickFeedItem sub-state 6), and every food zeroes the training
    boost prep() starts (flag 0x29), so the first sample with the flag 0 is the first after the feed: one PARTNER_PARA
    read, whatever the stack's read saw. Only a few frames lie between the two samples, so the ticks (poopLevel every
    200 frames, energy and lifetime every 1200) almost never fall there; when one may have, it is reported."""
    if frames[-1][0] >= frames[0][0]:
        return None
    for j in range(1, len(frames)):
        if frames[j][1]["boost"][0] == 0 and frames[j - 1][1]["boost"][0] == 0x29:
            f0, f1 = frames[j - 1][3], frames[j][3]
            tick = f1 < f0 or any(n % 200 == 0 for n in range(f0 + 1, f1 + 1))
            return frames[j - 1][1], frames[j][1], {a for _, _, a, _ in frames[j:]}, tick
    return None


def delta(before, at):
    return {k: at[k] - before[k] for k in ("happy", "disc", "weight", "tired", "life", "poop", "energy")}


def feed_check(r, e, want, label):
    d = delta(e[0], e[1])
    return r.check(d == want, "%s: changes %s (want %s)%s" % (
        label, d, want, " -- a 200-frame tick boundary lies between the two samples" if e[3] else ""))


def refused_lines(r, k):
    log = open(r.log, encoding="utf-8", errors="replace").read()
    return re.findall(r"dw\.content: refused %s: (.*)" % re.escape(k), log)


# PARTNER_PARA fields the game itself only lowers while the partner stands in the field (energy and lifetime by the
# hour; weight seen 7 -> 6 mid-refusal after a map load): a refusal check asks only that they never rose, which every
# food that raises one would break (the snack: energy +20, lifetime +1, weight +2).
TIME_LOWERED = ("energy", "life", "weight")
UNCHANGED = ("happy", "disc", "tired", "boost")   # boost: its flag and value (its timer counts down on its own)


def refused(r, frames, label):
    """A refusal: the head shake, the stack kept, the hungry bit kept, UNCHANGED's fields equal on every frame and
    TIME_LOWERED's never above the first frame's (poopLevel, which time lowers every 200 frames as a food would, is
    left out)."""
    check = r.check
    s0 = frames[0][1]
    moved, rose = {}, {}                      # field -> (first value, the first different / higher one, its sample)
    for i, (_, p, _, _) in enumerate(frames):
        for k in UNCHANGED:
            a, b = (s0[k][:2], p[k][:2]) if k == "boost" else (s0[k], p[k])
            if a != b and k not in moved:
                moved[k] = (a, b, i)
        for k in TIME_LOWERED:
            if p[k] > s0[k] and k not in rose:
                rose[k] = (s0[k], p[k], i)
    hunger = {p["cond"] & 4 for _, p, _, _ in frames}
    return check(r.shook and frames[-1][0] == frames[0][0] and not moved and not rose and hunger == {s0["cond"] & 4},
                 "%s: refused (head shake %s, stack %d -> %d, moved %s, rose %s (as {field: (first, then, sample i of "
                 "%d)}), hungry bit %s)" % (label, r.shook, frames[0][0], frames[-1][0], moved, rose, len(frames),
                                            sorted(hunger)))


def bun_pack(a):
    """A throwaway pack loaded after dw.test: `[override."dw.test:item/bun"] use = "both"` (food usable in battle loads
    with a warning), so the bun can be thrown; and dw.xbun:item/feast, two food effects of energy 10 each (hunger on).
    -> its folder."""
    src = os.path.join(a.build, "verify_content", "effects_xbun_pack")
    shutil.rmtree(src, ignore_errors=True)
    os.makedirs(src)
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.xbun"\nversion = "1.0.0"\ncontent_system = "1.0"\nload_after = ["dw.test"]\n\n'
                 '[override."dw.test:item/bun"]\nuse = "both"\n')
    d = os.path.join(src, "items", "feast")
    os.makedirs(d)
    with open(os.path.join(d, "item.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nname = "Test Feast"\ndescription = "Two foods of energy 10."\nprice = 100\n'
                 'merit_price = 0\nuse = "field"\ndroppable = true\nsort = "misc"\nicon = "icon.tim"\n\n'
                 '[[effect]]\ntype = "food"\nenergy = 10\n\n[[effect]]\ntype = "food"\nenergy = 10\n')
    shutil.copy(os.path.join(TEST_PACK, "items", "gem", "icon.tim"), d)
    return src


def food(a):
    r = session(a, "food", [("snack", 3), ("bun", 3), (FEAST, 3)], packs={"dw.xbun": bun_pack(a)})
    g, f, check = r.g, r.f, r.check
    try:
        rr = raise_row(g)
        print("RAISE partner type %d: %s" % (g.partner_type, rr), flush=True)
        check(rr["favorite"] != GIANT_MEAT, "Giant Meat (0x27) is not the partner's favourite food (%d), so it takes "
              "the plain stock path" % rr["favorite"])
        check(gate_of(g, r.v["bun"]) == 2, "the bun's override use = \"both\" applied: gate %d" % gate_of(g, r.v["bun"]))
        f.set_bag([(r.v["snack"], 3), (r.v["bun"], 3), (GIANT_MEAT, 3), (r.v[FEAST], 3)])
        cap, thr = rr["cap"], rr["threshold"]

        # hungry, energy at the threshold - 1: the snack (energy 20, weight 2, happiness 5, discipline -1,
        # tiredness -5, lifetime 1) and partnerHandleFoodFeed's work
        prep(g, True, thr - 1)
        fr = feed(r, 0)
        e = fr and eaten(fr)
        if check(e, "hungry: the snack was eaten (stack %s)" % (fr and [fr[0][0], fr[-1][0]])):
            b, at, anims, _ = e
            feed_check(r, e, {"happy": 10, "disc": 0, "weight": 2, "tired": -5, "life": 1, "poop": -1,
                              "energy": min(thr - 1 + 20, cap) - (thr - 1)}, "hungry (happiness +5 +5, discipline -1 +1)")
            check(b["cond"] & 4 and not at["cond"] & 4 and at["starve"] == 0,
                  "hungry: the hungry bit cleared (0x%X -> 0x%X), starvation timer %d" % (b["cond"], at["cond"],
                                                                                           at["starve"]))
            check(0 <= at["hunger_hour"] < 24 and at["food"] > 0, "hungry: setFoodTimer ran: next hunger hour 99 -> "
                  "%d, foodLevel 0 -> %d" % (at["hunger_hour"], at["food"]))
            check(at["boost"] == (0, 0, 0), "hungry: the running training boost cancelled (%s)" % (at["boost"],))
            check(0x0B in anims, "hungry: animation 0xB (seen %s)" % sorted(anims))

        # hungry at the threshold - 1, the feast's two food effects: the first already reaches the threshold; the
        # hunger work runs once after both (+5, +1, the bit cleared), never the fed-while-full -3/-2 for the second
        prep(g, True, thr - 1)
        fr = feed(r, 3)
        e = fr and eaten(fr)
        if check(e, "hungry: the feast was eaten (stack %s)" % (fr and [fr[0][0], fr[-1][0]])):
            feed_check(r, e, {"happy": 5, "disc": 1, "weight": 0, "tired": 0, "life": 0, "poop": -2,
                              "energy": min(thr - 1 + 20, cap) - (thr - 1)}, "hungry, two food effects (hunger once)")
            check(e[0]["cond"] & 4 and not e[1]["cond"] & 4, "hungry, feast: the hungry bit cleared")

        # full: the snack (refuse_when_full) is refused, once logged
        prep(g, False, thr)
        fr = feed(r, 0)
        if check(fr, "full: the bag opened for the snack"):
            refused(r, fr, "full, snack")
            lines = refused_lines(r, key("snack"))
            check(len(lines) == 1, "full: the refusal is logged once (%s)" % lines)

        # full: the bun (energy 20, no refuse_when_full) is eaten, with the fed-while-full penalty once
        prep(g, False, thr)
        fr = feed(r, 1)
        e = fr and eaten(fr)
        if check(e, "full: the bun was eaten (stack %s)" % (fr and [fr[0][0], fr[-1][0]])):
            at = e[1]
            feed_check(r, e, {"happy": -3, "disc": -2, "weight": 0, "tired": 0, "life": 0, "poop": -1,
                              "energy": min(thr + 20, cap) - thr}, "full, bun (happiness -3, discipline -2: once)")
            check(at["boost"] == (0, 0, 0) and not at["cond"] & 4, "full: boost cancelled %s, still not hungry"
                  % (at["boost"],))

        # full: a stock Giant Meat (energy 24, weight 2) takes the stock path, its -3 and -2 from partnerHandleFoodFeed
        prep(g, False, thr)
        fr = feed(r, 2)
        e = fr and eaten(fr)
        if check(e, "full: the Giant Meat was eaten (stack %s)" % (fr and [fr[0][0], fr[-1][0]])):
            feed_check(r, e, {"happy": -3, "disc": -2, "weight": 2, "tired": 0, "life": 0, "poop": -1,
                              "energy": min(thr + 24, cap) - thr}, "full, stock Giant Meat")

        # in battle, the bun (use "both" by the override) changes nothing but its count
        if in_battle(r) and open_battle_box(r):
            p0, s0, n0 = para(g), base6(g), f.bag()[31]                 # the base stats: the enemy's hits move HP
            use(r, 1, True)
            p1 = para(g)
            keep = ("cond", "happy", "disc", "weight", "tired", "life", "poop", "energy", "food", "boost")
            check(f.bag()[31] == n0 - 1, "battle: the bun was thrown (%d -> %d)" % (n0, f.bag()[31]))
            check(all(p1[k] == p0[k] for k in keep) and base6(g) == s0, "battle: food changed nothing (%s, base "
                  "stats %s -> %s)" % ({k: (p0[k], p1[k]) for k in keep if p0[k] != p1[k]}, s0, base6(g)))
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "food")


def refuse(a):
    r = session(a, "refuse", [("tonic", 20), ("snack", 3)])
    g, f, check = r.g, r.f, r.check
    try:
        f.set_bag([(SM_RECOVERY, 20), (r.v["tonic"], 20), (r.v["snack"], 3)])
        put_para(g, food=5000)                # never hungry here

        def tries(slot, label):
            no, seq = 0, ""
            for i in range(20):
                g.d.write_bytes(struct.pack("<h", 0), PARA + 0x28)      # discipline 0
                g.d.write_bytes(b"\x00", ITEM_SCOLD_FLAG)               # no "taken after a scold"
                n = f.bag()[30 + slot]
                if not goto_bag(f):
                    check(False, "%s: the bag opened (try %d)" % (label, i))
                    return None
                use(r, slot, False, refusable=True)
                no += f.bag()[30 + slot] == n
                seq += "R" if f.bag()[30 + slot] == n else "a"
            print("TRIES %s: %s (R refused, a accepted)" % (label, seq), flush=True)
            return no
        n = tries(0, "Small Recovery")
        # partnerWillRefuseItem's roll at discipline 0: randomLimit(100) < 100 - randomLimit(10); 16 or 19 of 20 seen, with and without the wrap
        check(n is not None and 14 <= n <= 20, "stock Small Recovery at discipline 0: %s of 20 refused (the stock "
              "band 14-20)" % n)
        n = tries(1, "tonic")
        check(n == 0, "pack tonic at discipline 0: %s of 20 refused (pack items get no discipline roll)" % n)
        put_para(g, cond=struct.unpack("<I", g.d.read(PARA, 4))[0] & ~4, food=5000)
        for i in range(2):
            fr = feed(r, 2)
            if check(fr, "full: the bag opened for the snack (%d)" % i):
                refused(r, fr, "full, snack %d" % i)
        lines = refused_lines(r, key("snack"))
        check(len(lines) == 1, "two refusals on one map, one line: %s" % lines)
        g.warp(112 if g.current_screen != 112 else 106)                  # a map load: content_items_map_loaded
        f.enter()
        put_para(g, cond=struct.unpack("<I", g.d.read(PARA, 4))[0] & ~4, food=5000)
        fr = feed(r, 2)
        if check(fr, "after a map load: the bag opened for the snack"):
            refused(r, fr, "after a map load, snack")
        lines = refused_lines(r, key("snack"))
        check(len(lines) == 2, "after a map load the refusal is logged again: %s" % lines)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "refuse")


# ---- evolve (Task 4) ----------------------------------------------------------------------------------------------

def evo_ready(r, partner):
    """`partner` (forced when it is not), nothing in the raise sim to interrupt, the sync bit 1 (force's rule), the
    evolution-item flag 0 and no evolution pending, so the feed's own writes are the ones read."""
    g = r.g
    g.set("evo_timer", 0)
    if g.partner_type != partner:
        setup(g, partner)
    fresh(g)
    g.set("evo_timer", 0)
    if g.script_sync_bit == 0:
        g.set("script_sync_bit", 1)
    g.set("has_used_evoitem", 0)
    return r.check(g.partner_type == partner and g.evolution_target == -1 and g.has_used_evoitem == 0,
                   "ready: partner %d (want %d), evolution target %d, flag %d" % (g.partner_type, partner,
                                                                                g.evolution_target, g.has_used_evoitem))


def evo_feed(r, slot):
    """Bag `slot` fed in the field (refusable), with room for an evolution scene. -> (stack before, after, (EVOLUTION_TARGET,
    HAS_USED_EVOITEM) at the first sample in partner state 13 or None), or None when the bag does not open. The
    evolution runs to its end: use() waits for the tamer idle again."""
    g, f = r.g, r.f
    start = []

    def watch():
        if not start and g.partner_state == 13:
            start.append((g.evolution_target, g.has_used_evoitem))
    n0 = f.bag()[30 + slot]
    if not goto_bag(f):
        return None
    use(r, slot, False, watch, frames=8000, refusable=True)
    f.wait_for(lambda: g.tamer_state == 0 and g.partner_state == 1, 30)
    return n0, f.bag()[30 + slot], start[0] if start else None


def evo_refused(r, slot, label):
    """A refused evolve: the head shake, the stack kept, no scene, nothing pending, the partner unchanged."""
    g = r.g
    p = g.partner_type
    got = evo_feed(r, slot)
    if not r.check(got, "%s: the bag opened" % label):
        return False
    n0, n1, start = got
    return r.check(r.shook and n1 == n0 and start is None and g.partner_type == p and g.evolution_target == -1
                   and g.has_used_evoitem == 0,
                   "%s: refused (head shake %s, stack %d -> %d, scene %s, partner %d -> %d, target %d, flag %d)"
                   % (label, r.shook, n0, n1, start, p, g.partner_type, g.evolution_target, g.has_used_evoitem))


def log_text(r):
    return open(r.log, encoding="utf-8", errors="replace").read()


def pin_pack(a):
    """A throwaway pack of 75 Digimon (the tester renamed), as verify_content's exhaust: enough to bind every Digimon
    slot. -> (its folder, its keys)."""
    src = os.path.join(a.build, "verify_content", "effects_xpin_pack")
    shutil.rmtree(src, ignore_errors=True)
    tester = tester_copy()
    os.makedirs(os.path.join(src, "digimon"))
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.xpin"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    keys = []
    for i in range(N_SLOTS):
        os.makedirs(os.path.join(src, "digimon", "p%02d" % i))
        with open(os.path.join(src, "digimon", "p%02d" % i, "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(tester.replace('name = "Tester"', 'name = "Pin %02d"' % i))
        keys.append("dw.xpin:digimon/p%02d" % i)
    return src, keys


XSAME = "dw.xsame:item/same"


def same_pack(a):
    """A throwaway pack beside dw.test: dw.xsame:item/same, an evolve into Agumon with no `from`. -> its folder."""
    src = os.path.join(a.build, "verify_content", "effects_xsame_pack")
    shutil.rmtree(src, ignore_errors=True)
    d = os.path.join(src, "items", "same")
    os.makedirs(d)
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.xsame"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
    with open(os.path.join(d, "item.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nname = "Test Same"\ndescription = "Evolves into Agumon."\nprice = 100\n'
                 'merit_price = 0\nuse = "field"\ndroppable = true\nsort = "evolution"\nicon = "icon.tim"\n\n'
                 '[[effect]]\ntype = "evolve"\ninto = "stock:digimon/agumon"\n')
    shutil.copy(os.path.join(TEST_PACK, "items", "gem", "icon.tim"), d)
    return src


def evolve(a):
    rc = evolve_main(a)
    return evolve_pinned(a) or rc


def evolve_main(a):
    r = session(a, "evolve", [("evo_greymon", 3), ("evo_tester", 3), (XSAME, 3)], packs={"dw.xsame": same_pack(a)})
    g, f, check = r.g, r.f, r.check
    try:
        # 1: Agumon fed evo_greymon (from = [agumon]) becomes Greymon, the stock way
        if evo_ready(r, AGUMON):
            got = evo_feed(r, 0)
            if check(got, "Agumon, evo_greymon: the bag opened"):
                n0, n1, start = got
                check(start == (GREYMON, 1), "Agumon, evo_greymon: at the scene's start EVOLUTION_TARGET, HAS_USED_EVOITEM "
                      "are %s (want (%d, 1))" % (start, GREYMON))
                check(g.partner_type == GREYMON and n1 == n0 - 1, "Agumon, evo_greymon: the partner is %d after it (want "
                      "%d), stack %d -> %d" % (g.partner_type, GREYMON, n0, n1))
                print("AFTER evo_greymon: evolution target %d, flag %d" % (g.evolution_target, g.has_used_evoitem),
                      flush=True)

        # 2: Koromon fed evo_greymon is refused (`from`); ITEM_SCOLD_FLAG 2 before it still reads 2 after
        if evo_ready(r, KOROMON):
            g.d.write_bytes(b"\x02", ITEM_SCOLD_FLAG)
            evo_refused(r, 0, "Koromon, evo_greymon")
            flag = g.d.read(ITEM_SCOLD_FLAG, 1)[0]
            check(flag == 2, "the refusal kept the \"after a scold\" grace: ITEM_SCOLD_FLAG %d (want 2)" % flag)
            g.d.write_bytes(b"\x00", ITEM_SCOLD_FLAG)
            lines = refused_lines(r, key("evo_greymon"))
            check(len(lines) == 1, "the refusal is logged (%s)" % lines)

        # 3: Koromon fed evo_tester (no `from`: the tester is a Rookie, Koromon In-Training) becomes the tester
        if evo_ready(r, KOROMON):
            at = len(log_text(r))
            got = evo_feed(r, 1)
            if check(got, "Koromon, evo_tester: the bag opened"):
                n0, n1, start = got
                bound = re.findall(r"dw\.content: bound %s to (\d+)" % re.escape(TESTER), log_text(r)[at:])
                v = int(bound[0]) if bound else None
                check(v is not None and FIRST_SLOT <= v, "the tester's slot was bound, the plan log says %s" % bound)
                check(start == (v, 1), "Koromon, evo_tester: at the scene's start EVOLUTION_TARGET, HAS_USED_EVOITEM are "
                      "%s (want (%s, 1))" % (start, v))
                check(g.partner_type == v and n1 == n0 - 1, "Koromon, evo_tester: the partner is %d after it (want %s), "
                      "stack %d -> %d" % (g.partner_type, v, n0, n1))
                g.warp(112 if g.current_screen != 112 else 106)       # a map load: the sweep
                f.enter()
                g.advance(30)
                row = [x for x in slot_table(g) if x[0] == v]
                check(g.partner_type == v and row and row[0][1] != 0 and row[0][2] >= 1,
                      "after a map load the tester is still the partner (%d) and its slot still bound (%s)"
                      % (g.partner_type, row))
                check("freed Digimon value %s" % v not in log_text(r)[at:], "the sweep did not free it")

        # 4: Agumon fed evo_tester is refused: the same level (Rookie), no `from`
        if evo_ready(r, AGUMON):
            evo_refused(r, 1, "Agumon, evo_tester")
            lines = refused_lines(r, key("evo_tester"))
            check(len(lines) == 1, "the refusal is logged (%s)" % lines)

        # 4b: Agumon fed an evolve into Agumon (no `from`) is refused: the target is the partner
        if evo_ready(r, AGUMON):
            evo_refused(r, 2, "Agumon, same (into Agumon)")
            lines = refused_lines(r, XSAME)
            check(lines == ["evolve: the partner is stock:digimon/agumon already"],
                  "refused because the target is the partner (%s)" % lines)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "evolve")


def evolve_pinned(a):
    src, keys = pin_pack(a)
    r = session(a, "evolve_pinned", [("evo_tester", 3)], packs={"dw.xpin": src})
    g, check = r.g, r.check
    try:
        # 5: every Digimon slot pinned (no map load from the binds to the last feed: the sweep would free them)
        if evo_ready(r, AGUMON):
            got = bind(r, keys)
            check(all(isinstance(got[k], int) for k in keys), "%d pins bound" % len(keys))
            check(all(e != 0 for _v, e, _r, _f in slot_table(g)), "every Digimon slot is bound")
            # 5a: Agumon fed evo_tester: refused for the level, which needs no bind (the first refusal of it on this
            # map, so its line is logged)
            at = len(log_text(r))
            evo_refused(r, 0, "every slot pinned, Agumon, evo_tester")
            log = log_text(r)[at:]
            check("ERROR" not in log, "no bind was tried: no ERROR (%s)" % re.findall(r"ERROR.*", log))
            lines = refused_lines(r, key("evo_tester"))
            check(len(lines) == 1 and "is level 3, the partner level 3" in lines[0], "refused for the level (%s)" % lines)
        if evo_ready(r, KOROMON):
            check(all(e != 0 for _v, e, _r, _f in slot_table(g)), "every Digimon slot is still bound")
            at = len(log_text(r))
            evo_refused(r, 0, "every slot pinned, Koromon, evo_tester")
            log = log_text(r)[at:]
            err = re.findall(r"dw\.content: (ERROR: item %s\b.*)" % re.escape(key("evo_tester")), log)
            check(err and TESTER in err[0], "an ERROR names the item and the target: %s" % err)
            check("ERROR: all %d Digimon slots are bound; %s is not bound" % (N_SLOTS, TESTER) in log,
                  "the slot table's ERROR too")
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    finally:
        shutil.rmtree(src, ignore_errors=True)
    return finish(r, "evolve_pinned")


# ---- teach (Part 9 Phase B) -------------------------------------------------------------------------------------

FROST_DISK, FROST = "frost_disk", "dw.test:move/frost_spit"
EXTRA = ARENA + L["CONTENT_OFF_LEARNED_EXTRA"]    # bit i: move 64 + i learned; Frost Spit, dw.test's only move, is 64


def frost_learned(g):
    return g.d.read(EXTRA, 1)[0] & 1


def set_frost(g, on):
    b = g.d.read(EXTRA, 1)[0]
    g.d.write_bytes(bytes([b | 1 if on else b & 0xFE]), EXTRA)


def teach_feed(r, slot):
    """Bag `slot` fed in the field (refusable). -> (stack before, after), or None when the bag does not open."""
    n0 = r.f.bag()[30 + slot]
    r.shook = False                           # use() sets it only once Use is taken
    if not goto_bag(r.f):
        return None
    use(r, slot, False, refusable=True)
    return n0, r.f.bag()[30 + slot]


def teach(a):
    r = session(a, "teach", [(FROST_DISK, 3)])
    g, check = r.g, r.check
    try:
        if evo_ready(r, AGUMON):
            set_frost(g, False)
            check(not frost_learned(g), "Agumon does not know Frost Spit before")
            at = len(log_text(r))
            got = teach_feed(r, 0)
            if check(got, "Agumon, frost_disk: the bag opened"):
                n0, n1 = got
                check(not r.shook and n1 == n0 - 1, "Agumon, frost_disk: used (head shake %s, stack %d -> %d)"
                      % (r.shook, n0, n1))
                check(frost_learned(g), "Agumon learned Frost Spit (LEARNED_EXTRA[0] 0x%02X)" % g.d.read(EXTRA, 1)[0])
                taught = re.findall(r"dw\.content: (taught .*)", log_text(r)[at:])
                check(taught == ["taught %s (item %s)" % (FROST, key(FROST_DISK))], "the log says it: %s" % taught)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "teach")


def teach_refused(a):
    r = session(a, "teach_refused", [(FROST_DISK, 3)])
    g, f, check = r.g, r.f, r.check

    def refused_leg(label, bit):
        got = teach_feed(r, 0)
        if check(got, "%s: the bag opened" % label):
            n0, n1 = got
            check(r.shook and n1 == n0 and frost_learned(g) == bit, "%s: refused (head shake %s, stack %d -> %d, "
                  "learned bit %d, want %d)" % (label, r.shook, n0, n1, frost_learned(g), bit))
    try:
        # 1: Agumon (a learner) taught by the disk, then fed it again: it knows it already
        if evo_ready(r, AGUMON):
            set_frost(g, False)
            got = teach_feed(r, 0)
            if check(got, "Agumon, first frost_disk: the bag opened"):
                n0, n1 = got
                check(not r.shook and n1 == n0 - 1 and frost_learned(g), "Agumon, first frost_disk: taught (head shake "
                      "%s, stack %d -> %d, learned bit %d)" % (r.shook, n0, n1, frost_learned(g)))
            refused_leg("Agumon, Frost Spit known", 1)
            lines = refused_lines(r, key(FROST_DISK))
            check(lines == ["teach: the partner knows %s already" % FROST], "refused as known (%s)" % lines)
        g.warp(112 if g.current_screen != 112 else 106)                  # a map load: the refusal is logged again
        f.enter()
        # 2: Gabumon (Spit Fire not in its list: not a learner), not knowing it
        if evo_ready(r, GABUMON):
            set_frost(g, False)
            if check(not frost_learned(g), "Gabumon does not know Frost Spit before"):
                refused_leg("Gabumon, not a learner", 0)
            lines = refused_lines(r, key(FROST_DISK))
            check(lines[1:] == ["teach: the partner (stock:digimon/gabumon) cannot learn %s" % FROST],
                  "refused as not a learner (%s)" % lines)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    return finish(r, "teach_refused")


def teach_114(a):
    """`teach_114` (--roster): the teach item asks the learner rule with the type getOriginalType answers. The Expanded
    Roster patches ORIGINAL_TYPES[114] to 115, so partner 114 has Machinedramon's effect type, which Thunder Justice's
    effect lists hold. A temp copy of dw.test adds thunder_teach (Thunder Justice's animation and effect, no learners)
    and thunder_disk, which teaches it: fed to partner 114, it is taught (no head shake, one fewer, its LEARNED_EXTRA
    bit, index 65, set)."""
    import tempfile
    from verify_moves import arena_row, move_toml
    if not a.roster:
        print("RESULT teach_114: FAIL needs --roster", flush=True)
        return 1
    tmp = tempfile.mkdtemp(prefix="dw_teach_114_")
    dst = os.path.join(tmp, "dw.test")
    shutil.copytree(TEST_PACK, dst, ignore=lambda d, names: [n for n in names if n != "screen"]
                    if os.path.basename(d) == "maps" else [])
    os.makedirs(os.path.join(dst, "moves", "thunder_teach"))
    with open(os.path.join(dst, "moves", "thunder_teach", "move.toml"), "w", newline="\n") as fh:
        fh.write(move_toml("Thunder Teach", "fire", "thunder_justice", "stock:move/thunder_justice"))
    shutil.copytree(os.path.join(dst, "items", "frost_disk"), os.path.join(dst, "items", "thunder_disk"))
    item = os.path.join(dst, "items", "thunder_disk", "item.toml")
    with open(item, encoding="utf-8") as fh:
        text = fh.read().replace("Frost Disk", "Thunder Disk").replace("Frost Spit", "Thunder Teach")
    with open(item, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace("dw.test:move/frost_spit", "dw.test:move/thunder_teach"))
    r = session(a, "teach_114", [("thunder_disk", 3)], packs={"dw.test": dst})
    g, check = r.g, r.check
    try:
        if evo_ready(r, 114):
            ot = struct.unpack("<h", g.d.read(ARENA + L["CONTENT_OFF_ORIGINAL_TYPES"] + 2 * 114, 2))[0]
            row = arena_row(g, 114)
            check(ot == 115 and 8 in row, "the roster's 114: ORIGINAL_TYPES row %d, its row %s holds Thunder Justice"
                  % (ot, bytes(row).hex()))
            bit = lambda: g.d.read(EXTRA, 1)[0] >> 1 & 1
            check(not bit(), "114 does not know Thunder Teach before")
            at = len(log_text(r))
            got = teach_feed(r, 0)
            if check(got, "114, thunder_disk: the bag opened"):
                n0, n1 = got
                check(not r.shook and n1 == n0 - 1 and bit(), "114, thunder_disk: taught (head shake %s, stack %d -> "
                      "%d, LEARNED_EXTRA[0] 0x%02X)" % (r.shook, n0, n1, g.d.read(EXTRA, 1)[0]))
                taught = re.findall(r"dw\.content: (taught .*)", log_text(r)[at:])
                check(taught == ["taught dw.test:move/thunder_teach (item %s)" % key("thunder_disk")],
                      "the log says it: %s" % taught)
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return finish(r, "teach_114")


# ---- stock item overrides (Task 5) -------------------------------------------------------------------------------

ITEM_PARA_SRC, ITEM_DESCS_SRC = 0x801269DC, 0x801279DC   # the executable's stock tables (the disc's bytes)
TONIC = b"Tiny Tonic"
TONIC_DESC = b"Restores a little HP."
AUTO_PILOT = 22                           # stock: sort 5 (misc), merit 0, droppable 1


def stock_pack(a):
    """A throwaway pack beside dw.test: `[override."stock:item/sm_recovery"]` with a name, a description, price 60,
    use "field" (the stock gate is both) and an icon (not applied); and stock:item/auto_pilot's merit_price 7, sort
    "food" (the real sort 2) and droppable false. -> its folder."""
    src = os.path.join(a.build, "verify_content", "effects_xstock_pack")
    shutil.rmtree(src, ignore_errors=True)
    os.makedirs(src)
    with open(os.path.join(src, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "dw.xstock"\nversion = "1.0.0"\ncontent_system = "1.0"\n\n'
                 '[override."stock:item/sm_recovery"]\nname = "Tiny Tonic"\ndescription = "Restores a little HP."\n'
                 'price = 60\nuse = "field"\nicon = "icon.tim"\n\n'
                 '[override."stock:item/auto_pilot"]\nmerit_price = 7\nsort = "food"\ndroppable = false\n')
    shutil.copy(os.path.join(TEST_PACK, "items", "gem", "icon.tim"), src)   # the loader checks the file is there
    return src


def desc_ptr(g, v):
    return struct.unpack("<I", g.d.read(ARENA + L["CONTENT_OFF_ITEM_DESCS"] + 4 * v, 4))[0]


def drawn_from(r, at, label):
    """The open bag (cursor on slot 0) draws the text at `at`: the pixels outside the figures' boxes change when its
    first byte is zeroed (the bag closed and opened again between). The byte is put back."""
    g, f = r.g, r.f
    keep_byte, views = g.d.read(at, 1), []
    try:
        for step in ("text", "blank"):
            if step == "blank":
                g.d.write_bytes(b"\0", at)
            if not goto_bag(f):
                return False
            g.advance(30)
            views.append(bag_view(r, "bag_%s_%s" % (label, step)))
            close_bag(f)
    finally:
        g.d.write_bytes(keep_byte, at)
    pa, pb = (pixels(x) for x in views)
    keep = outside_figures(pa.shape, *views)
    n = int((keep & (pa != pb).any(axis=2)).sum())
    return r.check(n > 0, "the bag draws its %s from 0x%08X: %d pixels change when it is blanked" % (label, at, n))


def override(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    stock_row = disc.ex(ITEM_PARA_SRC + 32 * SM_RECOVERY, 32)
    stock_desc = struct.unpack("<I", disc.ex(ITEM_DESCS_SRC + 4 * SM_RECOVERY, 4))[0]
    pilot_row = disc.ex(ITEM_PARA_SRC + 32 * AUTO_PILOT, 32)
    pilot = ARENA + L["CONTENT_OFF_ITEM_PARA"] + 32 * AUTO_PILOT
    heal = struct.unpack("<h", disc.ex(HEALING_VALUES, 2))[0]
    src = stock_pack(a)
    r = session(a, "override", [], packs={"dw.xstock": src})
    g, f, check = r.g, r.f, r.check
    para = ARENA + L["CONTENT_OFF_ITEM_PARA"] + 32 * SM_RECOVERY
    try:
        want = bytearray(stock_row)
        want[:20] = TONIC.ljust(20, b"\0")
        want[0x14:0x18] = struct.pack("<i", 60)
        want[0x1C] = 0
        row = g.d.read(para, 32)
        check(row == bytes(want), "ITEM_PARA[0]: name \"Tiny Tonic\", price 60, gate 0 (field), the rest stock (%s)"
              % row.hex())
        want = bytearray(pilot_row)
        want[0x18:0x1C] = struct.pack("<Hh", 7, 2)
        want[0x1D] = 0
        row = g.d.read(pilot, 32)
        check(row == bytes(want), "ITEM_PARA[%d]: merit price 7, sort 2 (food), not droppable, the rest stock (%s)"
              % (AUTO_PILOT, row.hex()))
        p = desc_ptr(g, SM_RECOVERY)
        text = g.d.read(p, 48) if 0x80000000 <= p < 0xA0000000 else b""
        check(p >= ARENA + L["CONTENT_ARENA_SIZE"] and text == TONIC_DESC.ljust(48, b"\0"),
              "ITEM_DESCS[0] = 0x%08X, past the arena (the stock description block), reading %r"
              % (p, text.split(b"\0")[0]))
        rep = r.report()
        lines = [ln for ln in rep.splitlines() if "stock:item/sm_recovery" in ln]
        print("REPORT stock:item lines: %s" % lines, flush=True)
        check(not any(ln.startswith("problem: ") for ln in lines), "the loader accepted the override")
        check(any(ln.startswith("applied: stock:item/sm_recovery: ") and "description (dw.xstock)" in ln
                  and "icon" not in ln for ln in lines), "the report lists the override's fields as applied")
        check("not applied: stock:item/sm_recovery icon (a stock item keeps its own icon)" in lines,
              "the report lists icon as not applied")
        check(not any("applied when its slot is bound" in ln for ln in lines), "no \"applied when its slot is bound\"")
        f.set_bag([(SM_RECOVERY, 5)])
        name_on_screen(r, SM_RECOVERY, 0)
        if p >= ARENA + L["CONTENT_ARENA_SIZE"]:
            drawn_from(r, p, "description")
        if goto_bag(f):                                    # discipline 100 (no stock refusal), HP 5000 of 9999
            rises, left = use_slot0(f, False)
            check(rises == [heal] and left == 4, "field: the stock handler heals %d once (%s), 4 left (%s)"
                  % (heal, rises, left))
        close_bag(f)
        g.savestate("save", 7)
        g.d.write_bytes(b"X" * 47 + b"\0", p)
        g.savestate("load", 7)
        g.advance(60)
        check(desc_ptr(g, SM_RECOVERY) == p and g.d.read(p, 48) == TONIC_DESC.ljust(48, b"\0"),
              "a savestate of the session, its description row scribbled after the save, loads it back: %r"
              % g.d.read(p, 48).split(b"\0")[0])
        if goto_shop(f, sell=True):
            g.advance(20)
            check(sell_price(g, TONIC) == 30, "the sell list pays 30 for the Tiny Tonic (%s)" % sell_price(g, TONIC))
            r.shot("shop_sell")
        leave_routine(f)
        if in_battle(r) and open_battle_box(r):
            took = use(r, 0, True)
            check(not took and f.bag()[30] == 4, "battle: its Use is not taken, 4 left (%d)" % f.bag()[30])
        shutil.rmtree(os.path.join(a.build, "mods", "packs", "dw.xstock"))
        r = relaunch(r, a, "effects_override_nopack", "", 1)
        g, f, check = r.g, r.f, r.check
        if check(r.wait_filled(), "a session without dw.xstock filled the arena"):
            check(g.d.read(para, 32) == stock_row and desc_ptr(g, SM_RECOVERY) == stock_desc,
                  "without the pack: ITEM_PARA[0] and ITEM_DESCS[0] are the disc's (%s, 0x%08X)"
                  % (g.d.read(para, 32).hex(), desc_ptr(g, SM_RECOVERY)))
            check(g.d.read(p, 48) == bytes(48), "the stock description block is there and empty")
            check(g.d.read(pilot, 32) == pilot_row, "without the pack: ITEM_PARA[%d] is the disc's" % AUTO_PILOT)
            check("stock:item/sm_recovery" not in r.report(), "the report names no stock item override")
            f.enter()
            f.set_bag([(SM_RECOVERY, 5)])
            if in_battle(r) and open_battle_box(r):
                took = use(r, 0, True)
                check(took and f.bag()[30] == 4, "battle: the Small Recovery's Use is taken, 4 left (%d)" % f.bag()[30])
    except Exception as e:
        check(False, "exception: %r" % (e,))
        r.shot("exception")
    finally:
        shutil.rmtree(src, ignore_errors=True)
    return finish(r, "override")


MODES = {"gate": gate, "heal": heal, "cure": cure, "revive": revive, "stat": stat, "set_var": set_var_mode,
         "food": food, "refuse": refuse, "evolve": evolve, "override": override, "teach": teach,
         "teach_refused": teach_refused, "teach_114": teach_114}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=MODES)
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster on (Run adds it to every mode)")
    a = ap.parse_args()
    with kept_state(a.build):
        return MODES[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())
