"""verify_finishers.py finishers12 and sleep15: the converted pack's finishers and sleep animation in the running game,
toggle on (dw.dw15digimon/dw15-digimon: its preparer builds the pack into <build>/mods/generated/dw15 at Play). Every
expectation is read here from the developer's own 1.5 image (finisher_verify_common.remapped, the sleep stub),
independently of the converter; species are picked by rule, never by name.

  finishers12  ONE boot. The generated Digimon with a [finisher] table are exactly the converted species with a
          non-zero effect-remap entry (GAME.md 11.2), and each one's finisher.efe is its EFEDAT record. Each in turn is
          bound, forced as the partner and fights in the battle room with only its finisher equipped:
          - at rest its finisher byte is its stand_in and rows 0x3A-0x70 are the disc's;
          - the lend (Fin.lent): row L its numbers, MOVE_NAMES[L] its name in the game's text, the record's multiplier
            byte and two_hit, the arena finisher byte L, every other row the disc's;
          - its own effect (Fin.effects): the slot of 0x100 + L holds the pack file's header with +0x30 = 0x100 + L,
            and its bytes are nearer the file's than the stock slot's (the setup rewrites some of them in place);
          - the finisher plays and an enemy's HP falls after it starts (Fin.finisher_hit, the meter written full);
          - the shout (BTL_drawCommandShout draws MOVE_NAMES[tech] with width = strlen x 12, src/btl/command_shout.c):
            its width is 12 x the name's length in the game's text, its text row in VRAM equals the row the same code
            draws with MOVE_NAMES[L] pointed at a copy of the declared name, and differs from the stand_in's name's;
          - the enemies fall and control returns; every row is the disc's again, the finisher byte its stand_in, the
            record clear; each fight's hooks by backend (Fin.hook_phase; warm, the first fight loads BTL anew, so
            only that each hook fired).
          The game is alive at the end.
  sleep15  ONE boot. The lowest converted id the 1.5 sleep stub (0x801F9F80) compares is the partner and goes to bed: in
          sub-state 3 it plays the stub's animation (20) with that entry's frame count in its model, content.sleep.hook
          counts one call, and bedtime ends (the fade, the save prompt, awake). In the same boot a scratch pack
          (mods/packs, removed after) overrides stock Agumon with a [finisher] table (inline numbers, no stand_in, so
          its own finisher stands in; the effect of a converted species whose lists hold Agumon's type) and
          sleep_anim N (finisher_verify_sleep.pick_anim): Agumon fights as above with that finisher, then sleeps with N.
"""
import os
import shutil
import struct
import tempfile
import time

from dw15_verify_common import DW, dw15_mmd, dw15_species, dw15_tomls, gen_dir, toggle_ready, toggle_run
from field_drive import PARTNER_ANIM, PARTNER_STATS
from finisher_verify_common import (COMBAT_DATA_PTR, FINISHER_GOAL, LEND, MOVE_DATA, MOVE_NAMES, Fin, game_text,
                                    remapped, u32)
from finisher_verify_sleep import bed, pick_anim, table
from verify_content import AGUMON, DD_STRIDE, L, bind, equip_moves, install_packs, slot_finish
from verify_roster_training import force

SHOUT = 0x80072DAC          # BTL_COMMAND_SHOUT (config/us/symbols_btl.txt): {i32 frame, i16 x, i16 y, u8 width}
TEXT_ROW = (704, 460)       # the shout's text in VRAM: TEXT_VRAM_X, TEXT_VRAM_Y + 204 (src/main/font.c:17-18), 4-bit
SLEEP_STUB = 0x801F9F80     # 1.5: li t1, <type>; bne; nop; li a1, <anim> pairs up to a j (GAME.md 11.2)
OVR = "fin12ovr"


def text_rows(g):
    """The shout's 12 text rows in VRAM, 168 pixels (42 halfwords) each, as hex."""
    hx = g.d.cmd("vram_peek", x=TEXT_ROW[0], y=TEXT_ROW[1], w=42, h=12)["hex"]
    return [hx[168 * y:168 * (y + 1)] for y in range(12)]


def crop(rows, n):
    """The first 12 n pixels of each row: n glyphs, each at most 12 pixels (the shout's width is 12 x strlen)."""
    w = 4 * min(42, (12 * n + 3) // 4)
    return [x[:w] for x in rows]


def calm(r, fn, fin_anim, timeout=20):
    """Until the partner's finisher animation is over."""
    end = time.time() + timeout
    while time.time() < end and fn.fighting() and r.g.d.read(PARTNER_ANIM, 1)[0] == fin_anim:
        time.sleep(0.05)


def shout_again(r, fn, timeout=30):
    """The meter written full and square pressed until the shout is drawn again (its width, zeroed first, is set),
    then 4 frames for the text to reach VRAM: -> (width, text rows)."""
    g = r.g
    cd = u32(g.d.read(COMBAT_DATA_PTR, 4))
    g.d.write_bytes(b"\0", SHOUT + 8)
    end = time.time() + timeout
    while time.time() < end and fn.fighting() and not g.d.read(SHOUT + 8, 1)[0]:
        g.d.write_bytes(g.d.read(cd + FINISHER_GOAL, 2), cd + FINISHER_GOAL + 2)
        g.route("2:square,2:none", poll_s=0.02)
    g.advance(4)
    return g.d.read(SHOUT + 8, 1)[0], text_rows(g)


def shout(r, fn, s, Lid, fin_anim, disc):
    """The finisher's shout (drawn at the press that cast it) reads the declared name."""
    g, check, label = r.g, r.check, s["label"]
    g.advance(4)
    width, mine = g.d.read(SHOUT + 8, 1)[0], text_rows(g)
    n, sid = len(s["name"]), s["stand_in"]
    lent_ptr = g.d.read(MOVE_NAMES + 4 * Lid, 4)
    sname = disc.ex(u32(fn.pristine[1], 4 * sid), 32).split(b"\0")[0]
    copy_at = LEND + 16 + 60                       # the 4th name row: no fight here lends four types
    g.d.write_bytes(s["name"] + b"\0", copy_at)
    g.d.write_bytes(struct.pack("<I", copy_at), MOVE_NAMES + 4 * Lid)
    calm(r, fn, fin_anim)
    w_ref, ref = shout_again(r, fn)
    g.d.write_bytes(fn.pristine[1][4 * sid:4 * sid + 4], MOVE_NAMES + 4 * Lid)
    calm(r, fn, fin_anim)
    w_si, si = shout_again(r, fn)
    g.d.write_bytes(lent_ptr, MOVE_NAMES + 4 * Lid)
    print("MEASURE %s shout: width %d (name %d bytes), reference width %d, stand_in %d's name %d bytes width %d"
          % (label, width, n, w_ref, sid, len(sname), w_si), flush=True)
    check(width == (12 * n) & 0xFF, "%s: the finisher's shout measured its name: width %d = 12 x %d bytes"
          % (label, width, n))
    check(w_ref == (12 * n) & 0xFF and crop(mine, n) == crop(ref, n) and "".join(crop(mine, n)).strip("0"),
          "%s: the shout's text is its name: equal to the stock code's drawing of a copy of the name (width %d)"
          % (label, w_ref))
    k = max(n, len(sname))
    check(w_si == (12 * len(sname)) & 0xFF and crop(si, k) != crop(ref, k),
          "%s: and differs from the stand_in %d's name's drawing (width %d)" % (label, sid, w_si))


def end_fight(r, fn, fin_anim, timeout=240):
    """The foes down to 1 HP, the finisher cast whenever the partner is free (no regular move is equipped), until the
    fight is over."""
    g = r.g
    end = time.time() + timeout
    while time.time() < end and fn.fighting():
        fn.win()
        cd = u32(g.d.read(COMBAT_DATA_PTR, 4))
        if g.d.read(PARTNER_ANIM, 1)[0] != fin_anim:
            g.d.write_bytes(g.d.read(cd + FINISHER_GOAL, 2), cd + FINISHER_GOAL + 2)
            g.route("2:square,10:none", poll_s=0.02)
        else:
            time.sleep(0.05)


def fight(r, a, fn, s, v, disc, warm_up):
    """One battle-room fight of value v (spec s, the partner) with only its finisher equipped."""
    g, check, label = r.g, r.check, s["label"]
    fn.s, fn.v, fn.specs = s, v, {v: s}
    fn.at_rest("%s: at rest" % label)
    moves = fn.dd_moves(v)
    if not check(s["stand_in"] in moves, "%s: its move list holds its stand_in %d (%s)"
                 % (label, s["stand_in"], moves)):
        return
    fin_anim = 0x2E + moves.index(s["stand_in"])
    g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
    equip_moves(g, [0xFF] * 3, fin_anim)
    if warm_up and not a.cold:                       # warm: native overlay code, rebuilt where it is not yet
        g.d.cmd("autocompile_run")
        g.advance(120)
    c0, h0 = fn.counters(), fn.counters("content.finisher.hook.")
    if not fn.start(label):
        return
    c1 = fn.counters()
    check(all(c1.get("content.finisher." + x, 0) > c0.get("content.finisher." + x, 0) for x in ("lend", "effect")),
          "%s: content.finisher.lend and .effect moved" % label)
    Lid = fn.lent(label)
    if Lid:
        fn.effects(label, Lid)
    g.d.write_bytes(b"\0", SHOUT + 8)
    casts, hits = fn.finisher_hit(fin_anim, fill=True)
    check(casts >= 1 and hits >= 1, "%s: its finisher (animation 0x%X) played and an enemy's HP fell after it started "
          "(%d casts, %d damage events)" % (label, fin_anim, casts, hits))
    if Lid and fn.fighting():
        shout(r, fn, s, Lid, fin_anim, disc)
    end_fight(r, fn, fin_anim)
    if fn.control(label, fn.win):
        fn.at_rest("%s: after the fight" % label)
    fn.hook_phase(label, h0, backend=a.cold or not warm_up)   # warm: the first fight loads BTL newly (lend_std)


def partner(r, key, label):
    """key bound (again: a freed slot is bound anew) and forced as the partner: -> its value or None."""
    g = r.g
    v = bind(r, [key])[key]
    if not r.check(isinstance(v, int), "%s: %s is bound (%s)" % (label, key, v)):
        return None
    g.set("evo_timer", 0)
    ok = force(g, v) and g.partner_type == v
    g.set("evo_timer", 0)
    return v if r.check(ok, "%s: the partner evolved into it (%d, value %d)" % (label, g.partner_type, v)) else None


def finishers12(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    specs = [dict(s, name=game_text(s["name"]), label="%s (1.5 id %d)" % (s["key"], s["id"]))
             for s in remapped(a, disc)]
    for s in specs:
        print("PICK %s: finisher %d, EFEDAT file %d, two_hit %d, byte 15 %d, stand_in %d, effect_type %d, name %d B"
              % (s["label"], s["fin"], 178 + s["slot"], s["two_hit"], s["row"][15], s["stand_in"], s["effect_type"],
                 len(s["name"])), flush=True)
    label = "finishers12" + (" --cold" if a.cold else "")
    r = toggle_run(a, "finishers12" + ("_cold" if a.cold else ""))
    try:
        run_twelve(r, a, disc, specs)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return slot_finish(r, label)


def run_twelve(r, a, disc, specs):
    g, check = r.g, r.check
    g.d.cmd("overlay_native_off" if a.cold else "overlay_native_on")
    if not toggle_ready(r):
        return
    t = dw15_tomls(a)
    have = sorted(k for k, x in t.items() if isinstance(x.get("finisher"), dict))
    check(have == sorted(s["key"] for s in specs), "the generated Digimon with a [finisher] table are the %d converted "
          "species with an effect-remap entry (%d: %s)" % (len(specs), len(have), have))
    bad = [s["key"] for s in specs if open(os.path.join(gen_dir(a.build), "digimon", s["key"], "finisher.efe"),
                                           "rb").read() != s["effect"]]
    check(not bad, "each generated finisher.efe is its EFEDAT record, read here through 1.5's file table (%s)" % bad)
    r.f.enter()
    fn = None
    for n, s in enumerate(specs):
        v = partner(r, DW + s["key"], s["label"])
        if v is None:
            continue
        fn = fn or Fin(r, a, s, disc, v)
        fight(r, a, fn, s, v, disc, n == 0)


def sleep_stub(a):
    """1.5's sleep stub as {type: animation} (the converter's walk: 64 words at most, up to its j)."""
    from check_dw15_compat import RELOCATED, Disc as Image, Exe
    exe = Exe(Image(a.dw15).file("/SLUS_010.32"), RELOCATED)
    out, t = {}, None
    for i in range(64):
        w = struct.unpack("<I", exe.at(SLEEP_STUB + 4 * i, 4))[0]
        if w >> 26 == 2:
            return out
        if w >> 16 == 0x2409:
            t = w & 0xFFFF
        elif w >> 16 == 0x2405:
            out[t] = w & 0xFFFF
    raise SystemExit("1.5's sleep stub has no jump within 64 words")


def frames(mmd, i):
    at, tb = table(mmd)
    return struct.unpack_from("<H", mmd, at + tb[i])[0] & 0x7FFF


def override_pack(tmp, disc, eff, n):
    """The scratch pack: stock Agumon with a [finisher] table (synthetic name; inline numbers: its own finisher's row
    with power 321; effect eff's file) and sleep_anim n. -> (folder, the row it declares)."""
    own = [m for m in disc.ex(L["CONTENT_SRC_DIGIMON_DATA"] + AGUMON * DD_STRIDE + 35, 16) if m != 0xFF][-1]
    row = bytearray(disc.ex(MOVE_DATA + 16 * own, 16))
    row[4:6] = struct.pack("<h", 321)
    d = os.path.join(tmp, OVR)
    os.makedirs(d)
    k = '[override."stock:digimon/agumon"'
    with open(os.path.join(d, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "%s"\nversion = "1.0.0"\ncontent_system = "1.0"\n\n%s]\nsleep_anim = %d\n\n'
                 '%s.finisher]\neffect = "o.efe"\nname = "Test Flare"\n\n%s.finisher.numbers]\n'
                 "distance = %d\npower = %d\nmp = %d\niframes = %d\nrange = %d\nspecial = %d\nstatus = %d\n"
                 "accuracy = %d\nstatus_chance = %d\nflags = %d\nmultiplier = %d\n"
                 % (OVR, k, n, k, k, *struct.unpack_from("<ih", row), *row[6:14], row[15]))
    with open(os.path.join(d, "o.efe"), "wb") as fh:
        fh.write(eff["effect"])
    return d, bytes(row), own


def sleep15(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    stub = sleep_stub(a)
    sp = dw15_species(a.dw15, disc)
    quirk = sorted((s["id"], k) for k, s in sp.items() if s["id"] in stub)
    if not quirk:
        raise SystemExit("no converted species is in 1.5's sleep stub (%s)" % stub)
    eff = next((s for s in remapped(a, disc) if s["effect_type"] == AGUMON and
                any(AGUMON in x for x in s["lists"])), None)
    n, fr_n, fr_11 = pick_anim(disc.read("AGUM.MMD"))
    tid, key = quirk[0]
    print("PICK sleep: %s (1.5 id %d), the stub's animation %d (stub %s); Agumon's sleep_anim %d (frames %d, 11 "
          "has %d); the override's effect is 1.5 id %s's"
          % (key, tid, stub[tid], stub, n, fr_n, fr_11, eff and eff["id"]), flush=True)
    tmp = tempfile.mkdtemp(prefix="verify_finishers_sleep15_")
    try:
        ovr = override_pack(tmp, disc, eff, n) if eff else None
        cleanup = install_packs(a, {OVR: ovr[0]}) if ovr else (lambda: None)
        try:
            r = toggle_run(a, "sleep15" + ("_cold" if a.cold else ""))
        except BaseException:
            cleanup()
            raise
        r.cleanup = cleanup
        try:
            run_sleep15(r, a, disc, sp, key, stub[tid], ovr, n, fr_n)
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
        return slot_finish(r, "sleep15" + (" --cold" if a.cold else ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def slept(r, want, want_frames, label):
    """bed() with content.sleep.hook counted exactly once."""
    c0 = r.counters()
    woke = bed(r, want, want_frames, label)
    d = {k: x - c0.get(k, 0) for k, x in r.counters().items() if k.startswith("content.sleep.") and x != c0.get(k, 0)}
    r.check(woke and sum(d.values()) == 1, "%s: content.sleep.hook counted one handled call (%s)" % (label, d))


def run_sleep15(r, a, disc, sp, key, anim, ovr, n, fr_n):
    g, check = r.g, r.check
    g.d.cmd("overlay_native_off" if a.cold else "overlay_native_on")
    if not toggle_ready(r):
        return
    t = dw15_tomls(a)
    check(t[key].get("sleep_anim") == anim, "the generated %s has sleep_anim = %d (%s)"
          % (key, anim, t[key].get("sleep_anim")))
    mmd = dw15_mmd(a, disc, key, sp[key])
    want, f11 = frames(mmd, anim), frames(mmd, 11)
    print("MEASURE %s: entry %d has %d frames, entry 11 %d" % (key, anim, want, f11), flush=True)
    r.f.enter()
    if partner(r, DW + key, key) is not None:
        slept(r, anim, want, "%s (converted, the stub's animation %d)" % (key, anim))
    if not ovr:
        print("SKIP the stock override: no converted species' effect lists hold Agumon's type", flush=True)
        return
    rep = r.report()
    check(OVR in rep and "problem:" not in rep, "the report lists %s with no problem" % OVR)
    s = dict(row=ovr[1], name=b"Test Flare", two_hit=0, stand_in=ovr[2], effect=open(os.path.join(ovr[0], "o.efe"),
                                                                                      "rb").read(),
             label="stock Agumon with a [finisher] table and no stand_in")
    g.set("evo_timer", 0)
    if not check(force(g, AGUMON) and g.partner_type == AGUMON, "%s: the partner evolved into it (%d)"
                 % (s["label"], g.partner_type)):
        return
    g.set("evo_timer", 0)
    fight(r, a, Fin(r, a, s, disc, AGUMON), s, AGUMON, disc, True)
    slept(r, n, fr_n, "stock Agumon with sleep_anim %d" % n)
    dead = r.alive()
    check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
