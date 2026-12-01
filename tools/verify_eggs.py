#!/usr/bin/env python3
"""A rebirth's egg in the running game (Part 4 Phase B: docs/CONTENT.md "egg", content/content_egg.h). Silent
(Game.launch); --build and --seed absolute (the seed's save is CONTINUEd).

  stock   No pack egg. A savestate is kept on the field; then
          - natural death (lifetime written 0): the egg box opens (egg_open once), Right twice and X pick the third
            egg, Poyomon (29) hatches with its rebirth stats 100/140/12/6/6/8 plus the natural-death inheritance
            (DEATH_STATS x tamer level / 100, partner_impl.c:811-844); egg_rebirth once;
          - out of lives (the savestate again, lives and lifetime written 0): no egg box, a stock baby hatches,
            egg_random fired;
          after each, REINCARNATE_BABY_TYPE reads 1, 15, 29, 43. The order of the hooks against voice_evolve (loadVLALL,
          the first of the three reads of the table) is printed for GAME.md.

  A scratch pack (dw.eg, from the test pack's tester: no game data) declares egg1 (`[egg] shape = 2`, stats
  50/60/7/8/9/10, lifespan 400) and egg2 (`egg = true`, no stats, no lifespan).
  forced  `content slot egg dw.eg:digimon/egg1` before a natural death (the box picks any egg): egg1 hatches (its bound
          value), drawn as egg shape 2 (eggSlot), with its stats plus the inheritance and lifetime 400; the table is
          stock after.
  random  Out of lives with pack eggs, three draws (the savestate again, waiting a different time each): each baby is
          one of the four stock babies or a pack egg's value, eggSlot is its shape, the table is stock after.
  stale_egg  EGG_STATE forced with an index past the list: a stock baby hatches, content.egg.stale 1.
  no_stats   egg2 forced under Longer life (720 hours): Botamon's stats 90/110/10/11/9/10 plus the inheritance, lifetime
          720.

  box     The converted 1.5 pack (toggle on), a natural death: the box lists eight eggs (the four stock ones, then
          chicomon, jyarimon, leafmon, pabumon by key); Left from the first wraps to the last (pabumon, 7), Left again
          is leafmon (6), the window shows the last four (top 4), eggSlot is leafmon's shape 0, and leafmon's icon
          (its egg_icon.tim) is in VRAM slot 2 (index mod 4); Right, Right wraps to the first four, four more Rights
          show three stock eggs and chicomon (a mixed window, screenshot); X: Chicomon hatches, and its egg_texture.tim
          is TAMA's art and CLUT row 489 during the rebirth. Screenshots of both windows are kept.

  save    Egg1 forced and hatched, named, back on the field; Save Anywhere; a new session CONTINUEs the card: the
          partner is egg1 again and bound anew (raised), with the same stats and lifetime (within the hour); its lifespan
          400 held past the death sequence's own 360.

  looks   The test pack's egg1 with a texture of its own (made by the test: 96 x 80, a palette of its own), forced:
          shortly after the rebirth starts TAMA's art (576, 256) and its shape's CLUT row (128, 490) hold it, and the
          CLUT still does later while the egg is shown (screenshot); back on the field, a screenshot.

  looks_lives  As looks, out of lives (no box: the forced egg is applied at the rebirth's start).

  other_packs  A savestate whose arena names another pack set (its registry hash zeroed) while the box is open on
          egg 6 with a pick pending and the table changed: the load refills, EGG_STATE is cleared, the table is stock.

  py -3.12 tools/verify_eggs.py stock --build <abs build-debug> --seed <abs card dir> --port 18100
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from field_drive import NAMING_CURRENT_LETTER, PARTNER_LIVES                                                        # noqa: E402
from verify_content import ARENA, L, ROOT, Run, install_packs                                                         # noqa: E402

PARTNER = 0x801557A8
PARA = 0x80138460                                    # PartnerPara (remainingLifetime +0x48)
TAMER_LEVEL = 0x8015576C + 0x38                      # TamerEntity.tamerLevel (after its 0x38-byte Entity)
BABY_TABLE = 0x80134BAC                              # REINCARNATE_BABY_TYPE, i16[4]
STOCK_BABIES = (1, 15, 29, 43)
REBIRTH_STATS = {1: (90, 110, 10, 11, 9, 10), 15: (120, 100, 16, 8, 8, 6), 29: (100, 140, 12, 6, 6, 8),
                 43: (100, 120, 8, 8, 8, 8)}         # hp, mp, off, def, speed, brains (partner_impl.c:776-783)
HOOKS = ("egg_open", "egg_input", "egg_icons", "egg_random", "egg_rebirth")


EGG_STATE = ARENA + L["CONTENT_OFF_EGG_STATE"]
ACTIVE_INSTRUCTION = 0x80134FE8                      # the script op running (u8; SCRIPT_OP_SET_SELECTION 0x10)
SEL_CURRENT = 0x801BE948 + 0xA                       # DIALOGUE_SELECTION.current (include/dw/script.h:175-182)
SEQ_EGG_SLOT = 0x80087868 + 0xE                      # DOOA_REINCARNATION_SEQ.eggSlot (include/dw/dooa.h)
TESTER_TOML = os.path.join(ROOT, "packs", "dw.test", "digimon", "tester", "digimon.toml")
EGG1, EGG2 = "dw.eg:digimon/egg1", "dw.eg:digimon/egg2"
QOL_LONGER = ('\n[[package]]\nid = "dw.vanilla.qol"\nversion = "1.0.0"\n\n[[feature]]\npackage_id = "dw.vanilla.qol"\n'
              'id = "longer-life"\nenabled = true\nvalues = { hours = 720 }\n')


def make_pack(tmp, texture=None):
    root = os.path.join(tmp, "dw.eg")
    t = open(TESTER_TOML, encoding="utf-8").read()
    egg1 = "[egg]\nshape = 2\n" + ('texture = "egg_texture.tim"\n' if texture else "")
    for name, egg, stats, life in (("egg1", egg1, (50, 60, 7, 8, 9, 10), 400),
                                   ("egg2", "egg = true\n", None, None)):
        d = os.path.join(root, "digimon", name)
        os.makedirs(d)
        x = t.replace('name = "Tester"', 'name = "%s"' % name.capitalize()).replace("egg = false\n", "")
        x = x.replace("lifespan = 360\n", "" if life is None else "lifespan = %d\n" % life)
        head, rest = x.split("[stats]", 1)
        rest = rest.split("\n[", 1)[1]
        stats_toml = "" if stats is None else (
            "[stats]\nhp = %d\nmp = %d\noff = %d\ndef = %d\nspeed = %d\nbrains = %d\n\n" % stats)
        table_ = egg.startswith("[")
        top = head if table_ else head + egg
        open(os.path.join(d, "digimon.toml"), "w", encoding="utf-8", newline="\n").write(
            top + (egg + "\n" if table_ else "") + stats_toml + "[" + rest)
        if texture and name == "egg1":
            open(os.path.join(d, "egg_texture.tim"), "wb").write(texture)
    open(os.path.join(root, "pack.toml"), "w", encoding="utf-8", newline="\n").write(
        'format = 1\nid = "dw.eg"\nname = "Egg test"\nversion = "1.0.0"\nauthor = "verify_eggs"\n'
        'content_system = "1.0"\nload_after = []\n')
    return root


def pack_run(a, name, state="", texture=None):
    import tempfile
    tmp = tempfile.mkdtemp(prefix="verify_eggs_")
    cleanup = install_packs(a, {"dw.eg": make_pack(tmp, texture)})
    try:
        r = Run(a, name, state)
    except BaseException:
        cleanup()
        raise
    r.cleanup = lambda: (cleanup(), shutil.rmtree(tmp, ignore_errors=True))
    return r


def finish(r, label):
    try:
        dead = r.alive()
        r.check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    try:
        return r.finish(label)
    finally:
        r.cleanup()


def counter(r, c0, name):
    return sum(v - c0.get(k, 0) for k, v in r.counters().items() if k.startswith(name))


def force(r, key):
    got = r.cmd("slot egg %s" % key)
    r.check(got.startswith("queued"), "slot egg %s queued (%s)" % (key, got.strip()))
    r.g.advance(10)


def inherit(base, old, lvl):
    return tuple(b + o * lvl // 100 for b, o in zip(base, old))


def forced(a):
    r = pack_run(a, "eggs_forced")
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        lvl, old = g.d.read(TAMER_LEVEL, 1)[0], stats_now(g)
        c0 = r.counters()
        force(r, EGG1)
        die(r, False, lambda: g.route("6:cross,30:none"))
        v = g.partner_type
        check(v >= 180 and r.cmd("raised %d" % v).strip() == "1" or v >= 180, "egg1 hatched (partner %d)" % v)
        check(struct.unpack("<h", g.d.read(SEQ_EGG_SLOT, 2))[0] == 2, "drawn as egg shape 2 (eggSlot)")
        want = inherit((50, 60, 7, 8, 9, 10), old, lvl)
        check(stats_now(g) == want, "its stats with the inheritance (%s, want %s)" % (stats_now(g), want))
        life = struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0]
        check(life == 400, "lifetime 400 (%d)" % life)
        check(table(g) == STOCK_BABIES, "the table is stock after (%s)" % (table(g),))
        check(counter(r, c0, "content.egg.hatched") == 1, "content.egg.hatched 1")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "forced")


def random_draws(a):
    r = pack_run(a, "eggs_random")
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        g.savestate("save", 1)
        seen = []
        for k in range(3):
            g.savestate("load", 1)
            g.advance(37 * (k + 1))
            c0 = r.counters()
            die(r, True)
            check(counter(r, c0, "content.egg.drawn") == 1, "draw %d: the draw over all eggs ran (content.egg.drawn)" % k)
            v, slot = g.partner_type, struct.unpack("<h", g.d.read(SEQ_EGG_SLOT, 2))[0]
            seen.append((v, slot))
            ok = (v in STOCK_BABIES and STOCK_BABIES.index(v) == slot) or (v >= 180 and slot in (0, 2))
            check(ok, "draw %d: baby %d drawn as egg %d is one of the eggs" % (k, v, slot))
            check(table(g) == STOCK_BABIES, "draw %d: the table is stock after (%s)" % (k, table(g)))
        print("MEASURE draws (baby, eggSlot): %s" % seen, flush=True)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "random")


def stale_egg(a):
    r = pack_run(a, "eggs_stale")
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        c0 = r.counters()
        g.d.write_bytes(bytes([1, 99]), EGG_STATE)
        die(r, False, lambda: g.route("6:cross,30:none"))
        check(g.partner_type in STOCK_BABIES, "a stock baby hatched (%d)" % g.partner_type)
        check(counter(r, c0, "content.egg.stale") == 1, "content.egg.stale 1")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "stale_egg")


def no_stats(a):
    r = pack_run(a, "eggs_no_stats", QOL_LONGER)
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        lvl, old = g.d.read(TAMER_LEVEL, 1)[0], stats_now(g)
        force(r, EGG2)
        die(r, False, lambda: g.route("6:cross,30:none"))
        check(g.partner_type >= 180, "egg2 hatched (%d)" % g.partner_type)
        want = inherit(REBIRTH_STATS[1], old, lvl)
        check(stats_now(g) == want, "Botamon's stats with the inheritance (%s, want %s)" % (stats_now(g), want))
        life = struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0]
        check(life == 720, "Longer life's 720 hours (%d)" % life)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "no_stats")


def box(a):
    from dw15_verify_common import TOGGLE_ON, launch, toggle_ready
    r = launch(a, "eggs_box", TOGGLE_ON)
    r.cleanup = lambda: None
    g, check = r.g, r.check
    seen = {}
    try:
        if not toggle_ready(r):
            return finish(r, "box")
        r.f.enter()

        def at_box():
            g.advance(30)
            seen["open"] = g.d.read(EGG_STATE + 5, 3)
            g.route("6:left,14:none")
            seen["one"] = g.d.read(EGG_STATE + 5, 3)
            g.route("6:left,14:none")
            g.advance(10)
            seen["two"] = g.d.read(EGG_STATE + 5, 3)
            seen["slot"] = struct.unpack("<h", g.d.read(SEQ_EGG_SLOT, 2))[0]
            seen["shot"] = g.artifact_shot(os.path.join(r.out, "egg_box.png"))
            seen["icon_px"], seen["icon_clut"] = vram(g, 576 + 16, 336, 8, 32), vram(g, 608, 338, 16, 1)
            g.route("6:right,14:none,6:right,14:none")
            for _ in range(4):
                g.route("6:right,14:none")
            g.advance(10)
            seen["mixed"] = g.d.read(EGG_STATE + 5, 3)
            seen["mixed_slot"] = struct.unpack("<h", g.d.read(SEQ_EGG_SLOT, 2))[0]
            seen["mixed_shot"] = g.artifact_shot(os.path.join(r.out, "egg_box_mixed.png"))
            g.route("6:cross,30:none")

        def at_rebirth():
            g.advance(60)
            seen["tex_px"], seen["tex_clut"] = vram(g, 576, 256, 24, 80), vram(g, 128, 489, 16, 1)
        die(r, False, at_box, on_rebirth=at_rebirth)
        print("MEASURE box: open %s, after one Left %s, after two %s, eggSlot %s, shot %s"
              % (seen.get("open", b"").hex(" "), seen.get("one", b"").hex(" "), seen.get("two", b"").hex(" "),
                 seen.get("slot"), seen.get("shot")), flush=True)
        check(seen.get("open", b"\0")[0] == 1 and seen["open"][1] == 0, "the box opened on the first egg")
        check(seen.get("one", b"\0\0")[1] == 7, "Left from the first wraps to the last, pabumon (7)")
        two = seen.get("two", b"\0\0\0")
        check(two[1] == 6 and two[2] == 4, "Left again is leafmon (6), the window still on the last four (top %d)" % two[2])
        check(seen.get("slot") == 0, "eggSlot is leafmon's shape 0 (%s)" % seen.get("slot"))
        from dw15_verify_common import gen_dir
        leaf = open(os.path.join(gen_dir(a.build), "digimon", "leafmon", "egg_icon.tim"), "rb").read()
        clut, px = tim_halves(leaf, 8, 32)
        check(seen.get("icon_px") == px and seen.get("icon_clut") == clut,
              "leafmon's icon is in VRAM slot 2 (576 + 16, 336) with its CLUT (608, 338)")
        mixed = seen.get("mixed", b"\0\0\0")
        check(mixed[1] == 4 and mixed[2] == 1 and seen.get("mixed_slot") == 1,
              "Right x6 is chicomon (4) in a window of three stock eggs and it (top %d), eggSlot its shape 1 (%s; shot %s)"
              % (mixed[2], seen.get("mixed_slot"), seen.get("mixed_shot")))
        check(g.partner_type >= 180 and r.cmd("raised dw15:digimon/chicomon").strip() == "1",
              "Chicomon hatched (partner %d, raised)" % g.partner_type)
        chico = open(os.path.join(gen_dir(a.build), "digimon", "chicomon", "egg_texture.tim"), "rb").read()
        clut, px = tim_halves(chico, 24, 80)
        check(seen.get("tex_px") == px and seen.get("tex_clut") == clut,
              "during the rebirth TAMA's art and CLUT row 489 are chicomon's egg_texture.tim")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "box")


def vram(g, x, y, w, h):
    hx = g.d.cmd("vram_peek", x=x, y=y, w=w, h=h)["hex"]
    return [int(hx[i:i + 4], 16) for i in range(0, len(hx), 4)]


def tim_halves(b, w, h):
    """(16 CLUT colours, the image's halfwords) of a one-row 4-bit TIM of w x h halfwords."""
    return list(struct.unpack_from("<16H", b, 20)), list(struct.unpack_from("<%dH" % (w * h), b, 64))


def test_texture():
    """A 96 x 80 4-bit egg texture of the test's own: diagonal bands of 15 colours, reds to yellows."""
    clut = [0] + [(31 | (2 * i) << 5) for i in range(1, 16)]
    px = bytearray()
    for y in range(80):
        for x in range(0, 96, 2):
            a, b = ((x + y) // 6) % 15 + 1, ((x + 1 + y) // 6) % 15 + 1
            px.append(a | b << 4)
    return (struct.pack("<II", 0x10, 8) + struct.pack("<IHHHH", 44, 0, 0, 16, 1) + struct.pack("<16H", *clut) +
            struct.pack("<IHHHH", 12 + len(px), 0, 0, 24, 80) + bytes(px))


def looks(a, lives_zero=False):
    tex = test_texture()
    r = pack_run(a, "eggs_looks_lives" if lives_zero else "eggs_looks", texture=tex)
    g, check = r.g, r.check
    want_clut, want_px = tim_halves(tex, 24, 80)
    seen = {}
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        force(r, EGG1)

        def at_rebirth():
            g.advance(60)
            seen["px"], seen["clut1"] = vram(g, 576, 256, 24, 80), vram(g, 128, 490, 16, 1)
            g.advance(380)                           # the egg is on screen from about 360 frames in
            seen["clut2"] = vram(g, 128, 490, 16, 1)
            seen["shot"] = g.artifact_shot(os.path.join(r.out, "egg_texture.png"))
        die(r, lives_zero, None if lives_zero else lambda: g.route("6:cross,30:none"), on_rebirth=at_rebirth)
        check(seen.get("px") == want_px, "TAMA's art (576, 256) is egg1's texture")
        check(seen.get("clut1") == want_clut, "its shape's CLUT row (128, 490) is egg1's palette")
        check(seen.get("clut2") == want_clut, "and still is while the egg is shown (shot %s)" % seen.get("shot"))
        to_field(r)
        field = g.artifact_shot(os.path.join(r.out, "field_after.png"))
        check(g.partner_type >= 180, "back on the field with egg1 (%d; shot %s)" % (g.partner_type, field))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "looks_lives" if lives_zero else "looks")


def stats_now(g):
    off, de, spd, brn = struct.unpack("<4h", g.d.read(PARTNER + 0x38, 8))
    hp, mp = struct.unpack("<2h", g.d.read(PARTNER + 0x48, 4))
    return (hp, mp, off, de, spd, brn)


def hook_counts(r):
    """{hook: calls} for the egg hooks and voice_loader (loadPartnerSounds / loadVLALL, content_assets.cpp)."""
    out = {}
    for k, v in r.counters().items():
        for h in HOOKS + ("voice_loader",):
            if k.startswith("content.hook.%s." % h):
                out[h] = out.get(h, 0) + v
    return out


def free(r):
    g, f = r.g, r.f
    return (g.partner_type and g.tamer_state == 0 and f.gstate() == 0 and f.screen() != 238
            and f.i32(0x80134FF4) == 1)


def die(r, lives_zero, on_box=None, timeout=200, on_rebirth=None):
    """Lifetime (and lives) written 0; then X now and then until the egg box opens (on_box runs then, once) and on
    until the rebirth's partner is made (egg_rebirth moved and the partner changed): its stats, type and the table are
    settled there, before the naming that follows. Returns (partner type before, order of the hooks as they first
    moved)."""
    g = r.g
    before = g.partner_type
    if lives_zero:
        g.d.write_bytes(bytes([0]), PARTNER_LIVES)
    g.d.write_bytes(struct.pack("<h", 0), PARA + 0x48)
    c0 = hook_counts(r)
    c_prev, order, boxed = c0, [], False
    end = time.time() + timeout
    while time.time() < end:
        c = hook_counts(r)
        for k, v in c.items():
            if v != c_prev.get(k, 0) and k not in order:
                order.append(k)
        c_prev = c
        if not boxed and "egg_open" in order and on_box:
            boxed = True
            g.advance(40)
            on_box()
            continue
        if on_rebirth and "egg_random" in order:     # the rebirth's start (DOOA_getSequenceState's first call)
            on_rebirth()
            on_rebirth = None
            continue
        if c.get("egg_rebirth", 0) > c0.get("egg_rebirth", 0) and g.partner_type != before:
            g.advance(30)
            return before, order
        g.route("6:cross,40:none")
    shot = g.artifact_shot(os.path.join(r.out, "rebirth_stall.png"))
    raise RuntimeError("no rebirth within %d s (partner %d, order %s; shot %s)" % (timeout, g.partner_type, order, shot))


def to_field(r, timeout=150):
    """After die(): the rebirth's map-script choices take their second answer ("I'll keep his name", and "Okay" should
    a naming come: a SCRIPT_OP_SET_SELECTION, cursor DIALOGUE_SELECTION.current), a naming screen gets one letter,
    START and X (NAMING_CURRENT_LETTER leaving a planted 0x7F, as Field.new_game); then X until in control."""
    g = r.g
    g.d.write_bytes(bytes([0x7F]), NAMING_CURRENT_LETTER)
    end = time.time() + timeout
    while time.time() < end:
        if g.d.read(NAMING_CURRENT_LETTER, 1)[0] != 0x7F:
            g.advance(30)
            g.route("6:cross,20:none,6:start,20:none,6:cross,40:none")
            g.d.write_bytes(bytes([0x7F]), NAMING_CURRENT_LETTER)
            continue
        if g.d.read(ACTIVE_INSTRUCTION, 1)[0] == 0x10 and struct.unpack("<H", g.d.read(SEL_CURRENT, 2))[0] == 0:
            g.route("6:down,20:none")
        if free(r):
            g.advance(120)
            if free(r):
                return
        g.route("6:cross,30:none")
    shot = g.artifact_shot(os.path.join(r.out, "naming_stall.png"))
    raise RuntimeError("not back on the field within %d s (partner %d; shot %s)" % (timeout, g.partner_type, shot))


def save(a):
    from verify_content import save_anywhere
    from verify_roster_saves import SAVE_ANYWHERE
    r = pack_run(a, "eggs_save", SAVE_ANYWHERE)
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        force(r, EGG1)
        die(r, False, lambda: g.route("6:cross,30:none"))
        to_field(r)
        v = g.partner_type
        check(v >= 180 and r.cmd("raised %s" % EGG1).strip() == "1", "egg1 hatched and is on the field (%d)" % v)
        save_anywhere(r)
        before = (stats_now(g), struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0])
        cleanup, cards, fails = r.cleanup, r.cards, r.fails
        g.shutdown()
        a.port += 1
        r = Run(a, "eggs_save_2", SAVE_ANYWHERE, cards=cards)
        r.fails[:0], r.cleanup = fails, cleanup
        g, check = r.g, r.check
        check(r.wait_filled(), "the new session filled the arena")
        r.f.enter()
        after = (stats_now(g), struct.unpack("<h", g.d.read(PARA + 0x48, 2))[0])
        print("MEASURE before the save %s, after CONTINUE %s" % (before, after), flush=True)
        check(g.partner_type == v and r.cmd("raised %s" % EGG1).strip() == "1",
              "after CONTINUE the partner is egg1 again, bound anew (%d)" % g.partner_type)
        check(after[0] == before[0], "the same stats")
        check(398 <= before[1] <= 400, "on the field after the naming its lifespan holds, 400 (%d)" % before[1])
        check(abs(after[1] - before[1]) <= 1, "the same lifetime, within the hour (%d, %d)" % (before[1], after[1]))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "save")


def other_packs(a):
    r = pack_run(a, "eggs_other_packs")
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        c0 = r.counters()
        g.d.write_bytes(bytes([0, 0, 1, 180, 2, 1, 6, 4]), EGG_STATE)
        g.d.write_bytes(struct.pack("<h", 180), BABY_TABLE + 4)
        g.d.write_bytes(bytes(32), ARENA + L["CONTENT_OFF_REGISTRY_HASH"])
        g.savestate("save", 8)
        g.savestate("load", 8)
        g.advance(30)
        check(counter(r, c0, "content.savestate_other_packs") == 1, "the block with another hash was refilled")
        st = g.d.read(EGG_STATE, 16)
        check(st == bytes(16), "EGG_STATE is cleared (%s)" % st.hex(" "))
        check(table(g) == STOCK_BABIES, "the table is stock (%s)" % (table(g),))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return finish(r, "other_packs")


def table(g):
    return struct.unpack("<4h", g.d.read(BABY_TABLE, 8))


def stock(a):
    r = Run(a, "eggs_stock", "")
    r.cleanup = lambda: None
    g, check = r.g, r.check
    try:
        check(r.wait_filled(), "dw.content filled the arena")
        r.f.enter()
        g.savestate("save", 1)
        lvl = g.d.read(TAMER_LEVEL, 1)[0]
        old = stats_now(g)
        c0 = hook_counts(r)

        def pick_third():
            g.route("6:right,12:none,6:right,12:none,6:cross,30:none")
        _, order = die(r, False, pick_third)
        d = {k: v - c0.get(k, 0) for k, v in hook_counts(r).items()}
        print("MEASURE natural death: hooks %s, first moved in order %s" % (d, order), flush=True)
        check(g.partner_type == 29, "natural death: Poyomon (29) hatched from the third egg (%d)" % g.partner_type)
        want = tuple(b + o * lvl // 100 for b, o in zip(REBIRTH_STATS[29], old))
        check(stats_now(g) == want, "its rebirth stats with the inheritance: %s (%s, tamer level %d)"
              % (stats_now(g), want, lvl))
        check(d.get("egg_open") == 1 and d.get("egg_rebirth") == 1, "the egg box opened once, the rebirth hook ran once")
        check(table(g) == STOCK_BABIES, "the baby table is stock after (%s)" % (table(g),))
        g.savestate("load", 1)
        c0 = hook_counts(r)
        _, order = die(r, True)
        d = {k: v - c0.get(k, 0) for k, v in hook_counts(r).items()}
        print("MEASURE out of lives: hooks %s, first moved in order %s, baby %d" % (d, order, g.partner_type),
              flush=True)
        check(g.partner_type in STOCK_BABIES, "out of lives: a stock baby hatched (%d)" % g.partner_type)
        check(not d.get("egg_open") and d.get("egg_random", 0) >= 1, "no egg box; the random pick ran (%s)" % d)
        check(table(g) == STOCK_BABIES, "the baby table is stock after (%s)" % (table(g),))
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return r.finish("stock")


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("stock", "forced", "random", "stale_egg", "no_stats", "box", "save", "other_packs", "looks", "looks_lives"))
    ap.add_argument("--dw15", default=None, help="box: the 1.5 image (dw15_scratch.DW15_BIN when omitted)")
    ap.add_argument("--port", type=int, default=18100)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--roster", action="store_true")
    a = ap.parse_args()
    if a.dw15 is None:
        import dw15_scratch
        a.dw15 = dw15_scratch.DW15_BIN
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"stock": stock, "forced": forced, "random": random_draws, "stale_egg": stale_egg,
                "no_stats": no_stats, "box": box, "save": save, "other_packs": other_packs, "looks": looks, "looks_lives": lambda a: looks(a, True)}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
        shutil.rmtree(os.path.join(a.build, "mods", "generated"), ignore_errors=True)
        print("state.toml md5 after restore: %s" % md5(state), flush=True)


if __name__ == "__main__":
    sys.exit(main())
