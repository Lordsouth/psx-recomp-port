"""verify_finishers.py multiplier: a lent finisher's damage multiplier (content_finisher.cpp's damage wraps).

  The lend species with synthetic numbers (two_hit on, multiplier 3, status_chance 0) as partner in the battle room,
  the defenders' def and HP pinned (HP 30000: a capped hit is measured, not a kill). A savestate made after the
  finisher is cast, before it hits, is replayed with no input; damage is each foe's drop of current HP -
  hpDamageBuffer. Two replays with the record poked to x1 agree (else nothing is judged); as lent (two_hit) is exactly
  x2, the record poked to flags 0 (multiplier 3) x3, to multiplier 0 x1, and to an id it does not lend (the cast row is
  no longer the lent L) x1; with the partner's off raised so x1 lands in 5000-9998, two_hit gives 9999. The damage_btl
  wrap handles exactly the multiplied hits (interpreted with --cold, not without).
  Then a second launch, the same species declaring multiplier 3 with no two_hit: as lent, the record reads
  {L, type, 3, 0}, so x3 comes from the declaration, not only from a poked record.
"""
import json
import shutil
import struct
import tempfile
import time

from field_drive import PARTNER_ANIM, PARTNER_STATS
from finisher_verify_common import (COMBAT_DATA_PTR, FINISHER_GOAL, LEND, build_pack, finish, launch, partner_of,
                                    pick, resolved, u32)
from verify_content import equip_moves, land_moves

FIGHTER, DAMAGE_BUFFER = 0x168, 0x2E    # CombatData.fighter[i]: hpDamageBuffer int16 (include/dw/combat.h)
FOE_HP = 30000                         # above any one hit: a capped hit (9999) is measured, never a kill


def synthetic(s):
    """multiplier's numbers: s's row with byte 15 (the multiplier) 3, status_chance 0 (no status drains HP in a
    measured window), two_hit on."""
    row = bytearray(s["row"])
    row[12], row[15] = 0, 3
    return dict(s, row=bytes(row), two_hit=1)


def cast_saved(r, fn, v, fin_anim, slot):
    """In a running fight: the foes' def and HP pinned (HP FOE_HP), only the finisher equipped, the meter written full
    and square pressed until its animation starts; then a savestate in `slot`, before it hits. -> (the foes as (entity,
    its hpDamageBuffer), the lend record's address), or None when it was not cast."""
    g = r.g
    rec = LEND + 4 * next(i for i, x in enumerate(fn.record()) if x[1] == v)
    cd = u32(g.d.read(COMBAT_DATA_PTR, 4))
    foes = [(p, cd + FIGHTER * i + DAMAGE_BUFFER) for i, (p, _t) in enumerate(fn.fighters()) if i]
    for p, _b in foes:                                  # defender stats pinned: def, max and current HP
        g.d.write_bytes(struct.pack("<h", 100), p + 0x3A)
        g.d.write_bytes(struct.pack("<h", FOE_HP), p + 0x48)
        g.d.write_bytes(struct.pack("<h", FOE_HP), p + 0x4C)
    equip_moves(g, [0xFF] * 3, fin_anim)
    t0 = time.time()
    while time.time() - t0 < 60 and g.d.read(PARTNER_ANIM, 1)[0] != fin_anim:
        g.d.write_bytes(g.d.read(cd + FINISHER_GOAL, 2), cd + FINISHER_GOAL + 2)  # the meter full
        g.route("2:square,2:none", poll_s=0.02)
    g.route("1:none", poll_s=0.02)
    if not r.check(g.d.read(PARTNER_ANIM, 1)[0] == fin_anim, "the finisher (animation 0x%X) is cast" % fin_anim):
        return None
    g.savestate("save", slot)
    return foes, rec


def replay(r, fn, slot, foes, rec, label, counter="damage_btl", rec_bytes=None, off=400, pinned=True):
    """Load `slot`, poke (the record's id/multiplier/flags, the partner's off), let it play with no input: -> (each
    foe's damage, the damage wrap's calls by backend). pinned: the foes' effective HP at the load must be FOE_HP (no
    hit before the measured one); a tournament round's opponent can take a chip of damage before the savestate."""
    g = r.g
    h16 = lambda at: struct.unpack("<h", g.d.read(at, 2))[0]
    g.savestate("load", slot)
    if rec_bytes:
        g.d.write_bytes(bytes(rec_bytes), rec)
    g.d.write_bytes(struct.pack("<h", off), PARTNER_STATS)
    pre = "content.finisher.hook.%s." % counter
    c0 = fn.counters(pre)
    eff = lambda: [h16(p + 0x4C) - h16(b) for p, b in foes]
    start = prev = eff()
    f0, changed = g.d.frame(), None
    while g.d.frame() - f0 < 1500 and not (changed and g.d.frame() - changed > 120):
        cur = eff()
        if cur != prev:
            prev, changed = cur, g.d.frame()
        time.sleep(0.02)
    c1 = fn.counters(pre)
    d = {k[len(pre):]: c1[k] - c0.get(k, 0) for k in c1 if c1[k] != c0.get(k, 0)}
    dmg = [x - y for x, y in zip(start, prev)]
    print("MEASURE %s: damage %s (start %s), wrap calls %s" % (label, dmg, start, d), flush=True)
    if pinned:
        r.check(start == [FOE_HP] * len(foes), "%s: no hit before the replay is measured (%s)" % (label, start))
    return dmg, d


def cap(d, k):
    return [max(1, min(9999, x * k)) if x else 0 for x in d]


def ratio(r, fn, v, fin_anim, label, counter, k):
    """A lent finisher declaring multiplier k (no two_hit), in this mode's fight: its hit as lent is k x its hit with
    the record poked to x1, and the mode's damage wrap handles only the multiplied one. Leaves the savestate loaded
    (the finisher just cast)."""
    got = cast_saved(r, fn, v, fin_anim, 3)
    if not got:
        return
    foes, rec = got
    Lid = r.g.d.read(rec, 1)[0]
    base, nb = replay(r, fn, 3, foes, rec, "%s: x1 (record multiplier 1)" % label, counter, [Lid, v, 1, 0],
                      pinned=False)                     # both replays load the same state: the same start
    lent, nl = replay(r, fn, 3, foes, rec, "%s: as lent (multiplier %d)" % (label, k), counter, pinned=False)
    print("MEASURE %s: damage ratio as lent / x1 = %s"
          % (label, [round(x / y, 3) if y else None for x, y in zip(lent, base)]), flush=True)
    r.check(any(base) and lent == cap(base, k) and sum(nl.values()) and not sum(nb.values()),
            "%s: the %s wrap multiplied the lent finisher's hit by %d in the game (as lent %s, x1 %s; wrap calls %s, "
            "x1 %s)" % (label, counter, k, lent, base, nl, nb))
    r.g.savestate("load", 3)


def mult_run(a, s, disc, pack):
    """multiplier: one fight, a savestate made after the finisher is cast and before it hits, replayed with no input.
    Each replay's damage to each foe is its effective HP drop (current HP - hpDamageBuffer)."""
    r = launch(a, "finishers_multiplier" + ("_cold" if a.cold else ""), pack)
    g, check = r.g, r.check
    try:
        got = partner_of(r, s, disc)
        if not got:
            return finish(r, "multiplier")
        fn, v, regular, fin_anim = got
        if not fn.start("multiplier"):
            return finish(r, "multiplier")
        Lid = fn.lent("multiplier")
        cast = cast_saved(r, fn, v, fin_anim, 2)
        if not cast:
            return finish(r, "multiplier")
        foes, rec = cast
        power = struct.unpack_from("<h", s["row"], 4)[0]
        free = next(m for m in range(0x6F, 0x3A, -1) if m != Lid and m not in
                    {x for _p, t in fn.fighters() for x in fn.dd_moves(t)})

        def rp(label, rec_bytes=None, off=400):
            return replay(r, fn, 2, foes, rec, label, "damage_btl", rec_bytes, off)

        base, nb = rp("x1 (record multiplier 1, flags 0)", [Lid, v, 1, 0])
        again, _ = rp("x1 again", [Lid, v, 1, 0])
        if check(any(base) and base == again, "the replay is deterministic and the finisher hits: two x1 replays "
                 "give the same damage (%s, %s)" % (base, again)):
            lent, nl = rp("as lent (two_hit, multiplier 3)")
            check(lent == cap(base, 2), "two_hit gives exactly x2 (%s, want %s)" % (lent, cap(base, 2)))
            x3, n3 = rp("x3 (flags 0)", [Lid, v, 3, 0])
            check(x3 == cap(base, 3), "multiplier 3 gives x3 (%s, want %s)" % (x3, cap(base, 3)))
            x0, n0 = rp("x0 (multiplier 0, flags 0)", [Lid, v, 0, 0])
            check(x0 == base, "multiplier 0 gives x1 (%s, want %s)" % (x0, base))
            other, no = rp("the same row under an id the record does not lend", [free, v, 3, 1])
            check(other == base, "a finisher of the same row that is not the lent L is never multiplied (%s, want %s)"
                  % (other, base))
            check(sum(nl.values()) and sum(n3.values()) and not sum(nb.values()) and not sum(n0.values()) and
                  not sum(no.values()), "the wrap handles exactly the multiplied hits (as lent %s, x3 %s; x1 %s, x0 "
                  "%s, not lent %s)" % (nl, n3, nb, n0, no))
            interp = sum(n.get("interp", 0) for n in (nl, n3))
            check(interp if a.cold else not interp, "%s, the wrap's calls %s interpreted (%s, %s)"
                  % ("cold" if a.cold else "warm", "were" if a.cold else "were not", nl, n3))
            hi = max(base)
            off = max(1, min(32767, int(6500 * (400 + power) / hi) - power))
            cbase, _ = rp("cap: x1, off %d" % off, [Lid, v, 1, 0], off)
            clent, _ = rp("cap: as lent, off %d" % off, None, off)
            m = max(cbase)
            check(5000 <= m < 9999 and clent == cap(cbase, 2) and max(clent) == 9999,
                  "two_hit is capped at 9999 (x1 %s, as lent %s)" % (cbase, clent))
        g.savestate("load", 2)
        land_moves(r, v, regular, fin_anim)
        fn.control("multiplier", fn.win)
        fn.at_rest("after the fight")
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        print("MEASURE counters %s" % json.dumps(fn.counters(), sort_keys=True), flush=True)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "multiplier" + (" --cold" if a.cold else ""))


def x3_run(a, s, disc, pack):
    """multiplier 3, no two_hit: the as-lent record's multiplier byte is the declared 3 and its flags 0."""
    r = launch(a, "finishers_multiplier_x3" + ("_cold" if a.cold else ""), pack)
    check = r.check
    try:
        got = partner_of(r, s, disc)
        if got and got[0].start("multiplier x3"):
            fn, v = got[0], got[1]
            Lid = fn.lent("multiplier x3")
            mine = [x for x in fn.record() if x[1] == v]
            check(Lid is not None and mine == [(Lid, v, 3, 0)], "as lent, the record of a pack declaring multiplier 3 "
                  "with no two_hit is {L, type, 3, 0} (%s)" % mine)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "multiplier x3" + (" --cold" if a.cold else ""))


def multiplier(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    s = synthetic(pick(a, disc))
    x3 = dict(s, two_hit=0)
    print("PICK 1.5 id %d (%s): EFEDAT file %d, stand_in %d, effect_type %d, lists %s"
          % (s["id"], s["key"], 178 + s["slot"], s["stand_in"], s["effect_type"], s["lists"]), flush=True)
    tmp = tempfile.mkdtemp(prefix="verify_finishers_")
    try:
        pack, out = build_pack(a, [s], tmp)
        if not resolved(out, [s]):
            return 1
        rc = mult_run(a, s, disc, pack)
        pack, out = build_pack(a, [x3], tmp)               # the same folder, rewritten: the first run is over
        if not resolved(out, [x3]):
            return 1
        return rc | x3_run(a, x3, disc, pack)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
