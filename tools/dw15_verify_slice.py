"""verify_dw15.py thin_slice: the 1.5 converter's thin slice (its description is verify_dw15.py's header)."""
import json
import os
import shutil
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dw15_scratch                                                                          # noqa: E402
from dw15_verify_common import (POSITION_DATA, POS_LOCATION, clear_links, expected_links, i32,  # noqa: E402
                                partner_state)
from field_drive import LEFT, PARTNER_MAX_HP, PARTNER_STATS, RIGHT                           # noqa: E402
from verify_chart import png_pixels                                                          # noqa: E402
from verify_content import (ARENA, BATTLE_ROOM, DD_STRIDE, L, PARTNER_BUFFER, TEST_PACK, TESTER, bind,  # noqa: E402
                            equip_moves, force, land_moves, mmd_same, original_answer, served, slot_finish, slot_run)

T = 207                                # the thin slice's 1.5 species: an own model (findings: not a stock-model one)
KEY, BARE = "dw15scratch:digimon/t%d" % T, "dw15scratch:digimon/t%dbare" % T
GS_WSMATRIX, VIEWPORT_DISTANCE = 0x80136F84, 0x80134ED4                     # world-screen matrix; GsSetProjection's h
DRAWING_OFFSET = 0x80134EC0            # i32 x, y: the screen origin (GsSetOrign)
DIFF_LEVEL = 32                        # a pixel differs when a channel moves by more than this
# The draw's pixel minimum inside the box. Measured (port 12003): the model 667 pixels against its bare twin, the
# twin against itself 0 inside and 52 outside (the Tamer's idle animation); 300 is under half the model and well over
# any noise seen. The state assertion (the links) is the primary proof.
MIN_PIXELS = 300


def first_difference(st, pairs):
    """The first thing initializeDigimonObject needs (src/main/model.c:2800) that differs, in the order it reads them."""
    tmd = st["tmd_header"]
    wants = [("DIGIMON_SKELETONS[v] is the slot's bone row", st["skeleton_ptr"] == st["bone_row_at"]),
             ("the bone row holds the pairs", st["bone_row"] == bytes(b & 0xFF for p in pairs for b in p).hex()),
             ("DIGIMON_DATA[v].boneCount is the bone count", st["bone_count"] == len(pairs)),
             ("PARTNER_MODEL.modelPtr is in the partner buffer", PARTNER_BUFFER <= st["partner_model"]["model"]
              < PARTNER_BUFFER + 0x18800),
             ("the TMD header is a TMD (0x41) holding every object named", bool(tmd) and tmd[0] == 0x41 and
              tmd[2] > max([o for o, _ in pairs] + [-1])),
             ("each bone's link is its object's", st["links"][:len(pairs)] == expected_links(st, pairs))]
    return next((name for name, ok in wants if not ok), None)


def screen_box(g, v):
    """Value v's partner on screen: its root location, its radius and height from its DIGIMON_DATA row, projected
    through GsWSMATRIX as worldPosToScreenPos does (src/main/effect_common.c:504, h = VIEWPORT_DISTANCE, the origin at
    the drawing offset), plus a margin; (x0, y0, x1, y1) clipped to the 320 x 240 screen, and the inputs."""
    loc = struct.unpack("<3i", g.d.read(POSITION_DATA + POS_LOCATION, 12))
    m = struct.unpack("<9h", g.d.read(GS_WSMATRIX, 18))
    t = struct.unpack("<3i", g.d.read(GS_WSMATRIX + 20, 12))
    h = i32(g, VIEWPORT_DISTANCE)
    ox, oy = struct.unpack("<2i", g.d.read(DRAWING_OFFSET, 8))
    radius, height = struct.unpack("<hh", g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + v * DD_STRIDE + 24, 4))
    xs, ys = [], []
    for dx in (-radius, radius):
        for dy in (0, -height):
            for dz in (-radius, radius):
                p = (loc[0] + dx, loc[1] + dy, loc[2] + dz)
                c = [((m[3 * k] * p[0] + m[3 * k + 1] * p[1] + m[3 * k + 2] * p[2]) >> 12) + t[k] for k in range(3)]
                z = max(c[2], 1)
                xs.append(ox + c[0] * h // z)
                ys.append(oy + c[1] * h // z)
    pad = 8
    box = (max(0, min(xs) - pad), max(0, min(ys) - pad), min(320, max(xs) + pad), min(240, max(ys) + pad))
    return box, {"location": loc, "matrix": m, "translation": t, "h": h, "offset": (ox, oy)}


def differing(a, b, box=None, outside=False):
    """Pixels of two same-size screenshots differing by more than DIFF_LEVEL in a channel, inside box (or outside)."""
    (w, h, pa), (_w, _h, pb) = a, b
    x0, y0, x1, y1 = box or (0, 0, w, h)
    n = 0
    for y in range(h):
        for x in range(w):
            if (x0 <= x < x1 and y0 <= y < y1) == outside:
                continue
            k = (y * w + x) * 3
            if max(abs(pa[k] - pb[k]), abs(pa[k + 1] - pb[k + 1]), abs(pa[k + 2] - pb[k + 2])) > DIFF_LEVEL:
                n += 1
    return n


def shot(r, name):
    """A screenshot saved to the run folder, read back: (w, h, RGB) or None."""
    path = r.shot(name)
    return png_pixels(path) if path and os.path.exists(path) else None


def walked_shot(r, v, name):
    """After an evolution the partner stands behind the Tamer, hidden from the camera; and its root location cannot be
    written (its animation's momentum holds it). So the Tamer walks right for a second and the partner, following, comes
    out beside him; settled, its screen box and a screenshot are taken, and the Tamer walks back. (Seen: a written
    location reverted within two frames for the 17-bone model and held for the 0-bone twin; the momentum cause is
    inferred.)"""
    r.f.walk(RIGHT, 1)
    r.g.advance(90)
    box, proj = screen_box(r.g, v)
    img = shot(r, name)
    r.f.walk(LEFT, 1)
    r.g.advance(30)
    return box, proj, img


def thin_slice(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    tmp = tempfile.mkdtemp(prefix="dw15scratch_")
    try:
        pack = os.path.join(tmp, "dw15scratch")
        fields = dw15_scratch.build(pack, T, bare=True, dw15=a.dw15)["t%d" % T]
        pairs = fields["skeleton"]
        effect = dw15_scratch.stock_keys().index(fields["effect_type"])
        mmd = open(os.path.join(pack, "digimon", "t%d" % T, "model.mmd"), "rb").read()
        r = slot_run(a, "thin_slice", packs={"dw15scratch": pack, "dw.test": TEST_PACK})
        try:
            return run_thin_slice(r, disc, pairs, effect, mmd)
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
            return slot_finish(r, "thin_slice")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_thin_slice(r, disc, pairs, effect, mmd):
    g, f, check = r.g, r.f, r.check
    evidence = {"pairs": pairs}

    def save():
        with open(os.path.join(r.out, "evidence.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(evidence, fh, indent=1, sort_keys=True)

    if not check(r.wait_filled(), "dw.content filled the arena"):
        return slot_finish(r, "thin_slice")
    rep = r.report()
    warn = "warning: dw15scratch/digimon/t%d%s/digimon.toml:model: 'model.mmd' has no skeleton"
    check(KEY in rep and BARE in rep and "problem:" not in rep and (warn % (T, "bare")) in rep and
          (warn % (T, "")) not in rep and "has no effect_type" not in rep,
          "the scratch pack loads, the bare twin warned of its missing skeleton, nothing else")
    f.enter()
    g.set("evo_timer", 0)
    got = bind(r, [KEY, BARE])
    v, vb = got[KEY], got[BARE]
    if not check(isinstance(v, int) and isinstance(vb, int), "both are bound (%s)" % got):
        return slot_finish(r, "thin_slice")

    # -- t207: identity and rows, then the draw as state
    clear_links(g)
    check(force(g, v) and g.partner_type == v, "the partner evolved into %s (%d)" % (KEY, g.partner_type))
    g.advance(60)
    st = evidence["t%d" % T] = partner_state(g, v)
    check(st["skeleton_ptr"] == st["bone_row_at"], "its skeleton pointer is its slot bone row (0x%08X)" % st["skeleton_ptr"])
    check(st["bone_row"] == bytes(b & 0xFF for p in pairs for b in p).hex(), "the bone row holds its %d pairs" % len(pairs))
    check(st["bone_count"] == len(pairs), "DIGIMON_DATA +20 is the bone count (%d)" % st["bone_count"])
    want_ot = original_answer(disc, effect)
    check(st["original_type"] == want_ot, "getOriginalType's arena row is effect_type's stock answer (%d, want %d)"
          % (st["original_type"], want_ot))
    check(mmd_same(g, PARTNER_BUFFER, mmd), "the partner buffer holds model.mmd's header and animations")
    want = expected_links(st, pairs)
    drawn = check(st["links"][:len(pairs)] == want and st["partner_model"]["mmd"] == PARTNER_BUFFER,
                  "it draws: each bone's PARTNER_POSITION_DATA object is the partner TMD's object table + 28 x its "
                  "object, NULL for -1 (%d linked of %d bones)" % (sum(1 for x in want if x), len(pairs)))
    box_t, proj_t, img_t = walked_shot(r, v, "t%d" % T)
    evidence["t%d" % T]["screen"] = {"box": box_t, **proj_t}

    # -- the bare twin, same boot
    clear_links(g)
    check(force(g, vb) and g.partner_type == vb, "the partner evolved into %s (%d)" % (BARE, g.partner_type))
    g.advance(60)
    sb = evidence["t%dbare" % T] = partner_state(g, vb)
    check(sb["bone_count"] == 0 and not any(sb["links"]), "the bare twin has 0 bones and links no object (%d, %d linked)"
          % (sb["bone_count"], sum(1 for x in sb["links"] if x)))
    box_b, proj_b, img_b = walked_shot(r, vb, "t%dbare" % T)
    _box, _proj, img_b2 = walked_shot(r, vb, "t%dbare_again" % T)   # the noise control: the same walk, again
    evidence["t%dbare" % T]["screen"] = {"box": box_b, **proj_b}
    if check(img_t and img_b and img_b2, "the three screenshots were saved and read"):
        box = (min(box_t[0], box_b[0]), min(box_t[1], box_b[1]), max(box_t[2], box_b[2]), max(box_t[3], box_b[3]))
        signal, noise = differing(img_t, img_b, box), differing(img_b, img_b2, box)
        outside, noise_out = differing(img_t, img_b, box, outside=True), differing(img_b, img_b2, box, outside=True)
        area = (box[2] - box[0]) * (box[3] - box[1])
        evidence["pixels"] = {"box": box, "area": area, "signal": signal, "noise": noise, "signal_outside": outside,
                              "noise_outside": noise_out, "min": MIN_PIXELS}
        print("MEASURE screen box %s (%d px): t%d vs twin %d differing inside, %d outside; twin vs twin walked again "
              "%d inside, %d outside; locations %s / %s" % (box, area, T, signal, outside, noise, noise_out,
                                                            proj_t["location"], proj_b["location"]), flush=True)
        check(signal > MIN_PIXELS and signal > 4 * noise,
              "the screenshots differ inside the partner's screen box: %d pixels (minimum %d, noise %d)"
              % (signal, MIN_PIXELS, noise))

    if not drawn:
        # Evidence for the report: the stock-model tester in the same boot, and what first differs.
        tv = bind(r, [TESTER])[TESTER]
        clear_links(g)
        if isinstance(tv, int) and force(g, tv):
            g.advance(60)
            evidence["tester"] = partner_state(g, tv)
        evidence["first_difference"] = first_difference(st, pairs)
        save()
        print("BLOCKED: identity and row checks above; the draw state fails. First difference from what "
              "initializeDigimonObject needs: %s (evidence.json)" % evidence["first_difference"], flush=True)
        return slot_finish(r, "thin_slice")
    save()

    # -- it hits: a regular move, in the battle room
    clear_links(g)
    check(force(g, v) and g.partner_type == v, "back to %s for the fight (%d)" % (KEY, g.partner_type))
    moves = list(g.d.read(g.digimon_base() + v * DD_STRIDE + 35, 16))
    regular = [i for i, m in enumerate(moves) if m != 0xFF and not 0x3A <= m <= 0x70]
    anims = [0x2E + i for i in regular][:3]   # one set: an equipped move is its animation, 0x2E + its slot
    check(len(anims) == 3, "its live move list has regular moves (%s)" % moves)
    g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
    equip_moves(g, anims)
    g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), PARTNER_MAX_HP)
    c0 = r.counters()
    started = r.battle()
    check(started, "a battle starts in room %d with %s as partner" % (BATTLE_ROOM, KEY))
    if started:
        seen, hits = land_moves(r, v, anims, timeout=240)
        print("MEASURE casts by animation %s (moves %s); damage events by the move playing %s" % (seen, anims, hits),
              flush=True)
        evidence["fight"] = {"anims": anims, "casts": seen, "hits": {str(k): n for k, n in hits.items()}}
        check(any(seen.get(x) for x in anims), "a regular move's animation played (%s)" % seen)
        check(sum(hits.get(x, 0) for x in anims) >= 1, "the enemy's HP fell while a regular move played: %d damage "
              "events (%s)" % (sum(hits.get(x, 0) for x in anims), hits))
        d = served(r, c0, "original_type")
        check(sum(d.values()) >= 1, "getOriginalType answered its value (%s)" % d)
        r.shot("fight")
    save()
    return slot_finish(r, "thin_slice")
