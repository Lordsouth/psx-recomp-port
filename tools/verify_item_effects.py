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
           +300), the elixir used. Then a token used in the field and one thrown in battle make
           `content var get dw.test tokens_used` 2.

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
from verify_content import (ARENA, L, ROOT, TEST_PACK, Run, install_packs, slot_finish, var_get,  # noqa: E402
                            var_set)
from verify_items import (COMBAT_DATA_PTR, TAMER_ITEM, bag_cursor_to, box_state, close_bag, give, goto_bag, i16,  # noqa: E402
                          press, use_slot0, win_with_drops)

PARA = 0x80138460                         # PARTNER_PARA: condition u32 +0, areaEffectTimer +0x34, sickness +0x36, injury +0x38
DEATH_COUNTDOWN = 0x80134D6A              # i16: the fight ends at 0xAB (BTL_isBattleFinished)
COUNTDOWN_TIMER = 0x80073E78 + 0x26       # BTL_DEATH_COUNTDOWN.data.timer (GsSPRITE, step, timer): -1 = not up
STATS_GAINS = 0x8013D468                  # i16[6]: hp, mp, off, def, speed, brains, added after a win
INITIAL_COMBAT_STATS = 0x8013D610         # i16[6] per fighter, the partner's first: copied at BTL_setup
DEAD = 0x8000                             # FighterData.flags: 0 poisoned, 15 dead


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


def use(r, slot, battle, watch=None, frames=900):
    """Bag `slot` used through the item box (verify_items.use_slot0's checked presses, no stat written), the bag or
    the battle's item box already open. False: Use was not taken (the item box stayed up; it is closed again).
    True: then stepped a frame at a time, watch() each frame, until the stack changed and he is idle again (the
    tamer in the field; in battle the item gone from his hand), and 20 frames more."""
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
    settle = 0
    for _ in range(frames):
        g.advance(1)
        if watch:
            watch()
        idle = (g.d.read(TAMER_ITEM + 8, 1)[0] == 0xFF) if battle else g.tamer_state == 0
        settle = settle + 1 if idle and amount() != before else 0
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


def set_var_mode(a):
    r = session(a, "set_var", [("token", 3), (ELIXIR, 3)], packs={"dw.xvar": var_pack(a)})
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


MODES = {"gate": gate, "heal": heal, "cure": cure, "revive": revive, "stat": stat, "set_var": set_var_mode}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=MODES)
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    a = ap.parse_args()
    with kept_state(a.build):
        return MODES[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())
