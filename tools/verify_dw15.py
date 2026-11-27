#!/usr/bin/env python3
"""Digimon World 1.5's Digimon as an ordinary content pack, in the running game (Part 3, the 1.5 converter:
docs/superpowers/specs/2026-11-26-dw15-converter-design.md). Every 1.5-derived file is built at run time from the
developer's own 1.5 image into a per-run temp folder, copied into <build>/mods/packs for the run and removed after.

  thin_slice  tools/dw15_scratch.py's pack (one own-model 1.5 species, type 207, and its bare twin without a skeleton)
              beside packs/dw.test. Bound and made the partner by a real evolution:
              - the slot's skeleton pointer is its bone row, which holds the pairs; DIGIMON_DATA +20 is the bone count;
                getOriginalType's arena row is effect_type's stock answer; the partner buffer holds model.mmd;
              - it draws, as state: each bone's PARTNER_POSITION_DATA object is the partner TMD's object table + 28 x
                its object (NULL for -1), every link cleared before the evolution; the bare twin, forced in the same
                boot, links none;
              - a screenshot of each (the Tamer walked aside the same way) differs inside the partner's projected screen box by more
                than the measured minimum, the twin against itself a moment later being the noise control;
              - it hits: in the battle room a regular move's animation plays and the enemy's HP falls while it plays,
                and getOriginalType answers its value (verify_content.land_moves).
              If it does not draw, the evidence (bone row, bone count, position data, the tester's in the same boot, the
              TMD header, the first thing initializeDigimonObject needs that differs) is in thin_slice/evidence.json.

  The launcher toggle dw.dw15digimon/dw15-digimon (its media preparer builds the pack into <build>/mods/generated/dw15
  at Play; dw.content loads it beside mods/packs). Each mode writes <build>/mods/state.toml and restores it, and
  removes mods/generated and mods/packs, in a finally. A mode launches several games, each on the next port up from
  --port.
  toggle      off with a junk generated folder: mod_plan equals the --baseline build's (build-p2-release) and a
              build-debug run's with no mods/generated, the report names no dw15, verify_content parity's checks
              pass; on: the pack is built during preparation, the report lists dw15 with 42 Digimon at activation, mod_plan differs, the report's
              generated folder hash is folder_content_sha256's and the arena hash covers it; off again (an explicit
              enabled = false): the first mod_plan.
  stale       a byte changed in one model.mmd and a stray file: the next launch rebuilds it to the clean bytes.
  convert_fault  DW15_CONVERT_FAULT=166798 (the 1.5 reader fails at that sector): with no pack the commit fails naming
              the sector and no folder is left; with a good pack stamped stale (converter_version = 0) the pack is
              byte-identical after the failure.
  dup_id      a player pack mods/packs/mine with id dw15 and the toggle on: both are refused, naming mine and
              generated/dw15; the game plays.
  with_dw15   dw.1_5/dw15 and the toggle both on (a hand-edited state.toml): the plan is refused with the feature
              conflict naming both; check_dw15_compat.py passes; ticking either in the selection (psx_mod_feature_enable,
              the test verb `content select test`) turns the other off.

  fresh       a synthetic pack dw.freshtest (stock keys only, written to a temp folder): fresh1, a Fresh into Koromon,
              and fresh2, a Fresh into its own In-Training train2. Each is bound and made the partner; before the hour
              the Evolution Guide shows the target (train2 unbound) and binds nothing; at the Fresh hour (evoTimer 6)
              the game's own decision picks the first into (1.5's 0x801F9940 rule), train2 bound at that moment with
              refs 1; the scene plays to its end and evoTimer is 0. Then Botamon, a stock Fresh: its guide lists only
              Koromon, not the pack's frombota whose from names Botamon (the stock pair always wins).

  The converted pack in the game, toggle on (Task 11). Every expectation is read here from the 1.5 image
  (dw15_species), independently of the converter; species are picked by rule, never by name.
  smoke42     ONE boot: all 42 dw15: keys bound through content slot bind. Right after the bind, each one's
              DIGIMON_DATA row equals 1.5's for every field the converter writes (special packed, the finisher by the
              interim rule), its bone row and count are its skeleton's (a stock model's lender's), getOriginalType's
              arena row is effect_type's stock answer. Then each in turn is forced as the partner: its model is resident
              (the pack's model.mmd, or the stock model's file), each bone links as the TMD's object table + 28 x object
              (Task 2's draw assertion), no content.serve.failed, the game is alive.
  evolve_15   the first converted species whose into is one stock Digimon evolves into it by the native chooser at
              its level's hour (no converted Rookie has an edge into a stock Champion: the 1.5 side's stock edges are
              Champion to Ultimate), the scene plays and the stock model is resident; the first converted Fresh whose
              first into is converted evolves into it at hour 6, bound then; saved, relaunched and Continued, the
              partner is that converted In-Training again.
  levels_fight  one converted species of each level 1-5 (an own model with an interim finisher first) fights in the
              battle room: a regular move lands (verify_content.land_moves) and getOriginalType answers; its finisher
              plays, and its damage events are recorded in levels_fight/finishers.json (a Phase B input), not judged.

  --roster turns the Expanded Roster on for every mode, as verify_content's --roster does (its Run adds ROSTER_STATE).

  py -3.12 tools/verify_dw15.py thin_slice --build <abs build-debug> --seed <card dir> --port 12000
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dw15_scratch                                                                          # noqa: E402
from field_drive import (BATTLE, IS_SCRIPT_PAUSED, LEFT, NPC_BASE, NPC_SIZE, PARTNER_MAX_HP, PARTNER_STATS,  # noqa: E402
                         RIGHT)
from verify_chart import png_pixels                                                          # noqa: E402
from dwdbg import Dead                                                                       # noqa: E402
from verify_content import (ARENA, BATTLE_ROOM, DD_STRIDE, EVO_TARGET, FIRST_SLOT, KOROMON, L, N_SLOTS,  # noqa: E402
                            PARTNER_BUFFER, PARTNER_MODEL, PKG, ROOT, SAVE_ANYWHERE, TEST_PACK, TESTER, Run, bind,
                            component, disc_mmd, equip_moves, folder_hash, force, install_packs, land_moves, mmd_same,
                            original_answer, parity_checks, partner_record, read_record, same_partner, save_anywhere,
                            save_log, scene_to, served, slot_finish, slot_run, slot_table)

T = 207                                # the thin slice's 1.5 species: an own model (findings: not a stock-model one)
KEY, BARE = "dw15scratch:digimon/t%d" % T, "dw15scratch:digimon/t%dbare" % T
POSITION_DATA, POS_STRIDE, POS_TMD, POS_LOCATION = 0x801866CC, 136, 8, 120   # PARTNER_POSITION_DATA: PositionData[]
MAX_BONES = 34                         # the skeleton field's cap: PARTNER_POSITION_DATA's entries
TMD_OBJECT = 28                        # sizeof(TMD_STRUCT): GsLinkObject4 links object n at the table + 28 n
GS_WSMATRIX, VIEWPORT_DISTANCE = 0x80136F84, 0x80134ED4                     # world-screen matrix; GsSetProjection's h
DRAWING_OFFSET = 0x80134EC0            # i32 x, y: the screen origin (GsSetOrign)
DIFF_LEVEL = 32                        # a pixel differs when a channel moves by more than this
# The draw's pixel minimum inside the box. Measured (port 12003): the model 667 pixels against its bare twin, the
# twin against itself 0 inside and 52 outside (the Tamer's idle animation); 300 is under half the model and well over
# any noise seen. The state assertion (the links) is the primary proof.
MIN_PIXELS = 300


def i32(g, at):
    return struct.unpack("<i", g.d.read(at, 4))[0]


def clear_links(g):
    """NULL every PARTNER_POSITION_DATA object, as initializeDigimonObject stores for object -1: a 0-bone species links
    nothing, so a stale pointer from the last partner would otherwise read as drawn."""
    for i in range(MAX_BONES):
        g.d.write_bytes(bytes(4), POSITION_DATA + i * POS_STRIDE + POS_TMD)


def partner_state(g, v):
    """What initializeDigimonObject reads for value v as the partner, and what it wrote: {name: value}."""
    i = v - FIRST_SLOT
    row_at = ARENA + L["CONTENT_OFF_SLOT_BONES"] + i * L["CONTENT_STRIDE_SLOT_BONES"] if v >= FIRST_SLOT else None
    skel = struct.unpack("<I", g.d.read(ARENA + L["CONTENT_OFF_SKELETONS"] + v * 4, 4))[0]
    bones = i32(g, ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + v * DD_STRIDE + 20)
    pm = component(g, PARTNER_MODEL)
    tmd = struct.unpack("<3I", g.d.read(pm["model"], 12)) if 0x80000000 <= pm["model"] < 0x80200000 else None
    pos = g.d.read(POSITION_DATA, MAX_BONES * POS_STRIDE)          # one request: smoke42 makes 42 of these
    links = [struct.unpack_from("<I", pos, k * POS_STRIDE + POS_TMD)[0] for k in range(MAX_BONES)]
    return {"value": v, "skeleton_ptr": skel, "bone_row_at": row_at,
            "bone_row": g.d.read(skel, 2 * min(bones, 64)).hex() if bones > 0 else "", "bone_count": bones,
            "original_type": struct.unpack("<h", g.d.read(ARENA + L["CONTENT_OFF_ORIGINAL_TYPES"] + v * 2, 2))[0],
            "partner_model": pm, "tmd_header": tmd, "links": links}


def expected_links(st, pairs):
    """The links initializeDigimonObject makes for these pairs: the TMD's object table + 28 x object, NULL for -1."""
    table = st["partner_model"]["model"] + 12
    return [0 if o == -1 else table + TMD_OBJECT * o for o, _p in pairs]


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


# ---- the launcher toggle (dw.dw15digimon) --------------------------------------------------------------------------
BASELINE = os.path.join(ROOT, "build-p2-release")      # --baseline's default: a pre-Part-3 build (Task 7 ruling)
TOGGLE_ON = PKG("dw.dw15digimon", "dw15-digimon")
TOGGLE_OFF = PKG("dw.dw15digimon", "dw15-digimon", False)   # as an untick persists it
DW15_ON = PKG("dw.1_5", "dw15")
FAULT_LBA = 166798                                    # ALLTIM row 114 (165772 + 114 * 9): the converter reads it
BOOT = 900                                            # the first toggle-on launch applies 1.5's BPS and caches it
N_DW15 = 42
JUNK_PACK = 'format = 1\nid = "dw15"\nname = "junk"\nversion = "1.0.0"\ncontent_system = "1.0"\n'


def gen_dir(build):
    return os.path.join(build, "mods", "generated", "dw15")


def next_port(a):
    """Each launch gets the next port up from --port."""
    a.port = getattr(a, "next_port", a.port)
    a.next_port = a.port + 1
    print("PORT %d" % a.port, flush=True)


def launch(a, name, state, **kw):
    next_port(a)
    return Run(a, name, state, boot_timeout=BOOT, **kw)


def refused_launch(a, name, state, env=None):
    """A launch whose mod commit must fail (the process exits before its debug server answers): -> its game.log text,
    or None when the game started (shut down at once)."""
    next_port(a)
    try:
        r = Run(a, name, state, env=env, boot_timeout=BOOT)
    except Dead:
        with open(os.path.join(a.build, "verify_content", name, "game.log"), encoding="utf-8", errors="replace") as f:
            return f.read()
    r.g.shutdown()
    return None


def pack_state(a, d):
    return subprocess.run([os.path.join(a.build, "content_check_test.exe"), "dw15-state", d], capture_output=True,
                          text=True).stdout.strip()


def build_clean(a, d):
    """The pack as the converter builds it, made in a temp folder and copied to d."""
    from dw_tables import DEFAULT_BIN
    tmp = tempfile.mkdtemp(prefix="dw15pack_")
    try:
        out = os.path.join(tmp, "dw15")
        p = subprocess.run([os.path.join(a.build, "content_check.exe"), "convert-dw15", out, "--disc", DEFAULT_BIN,
                            "--dw15", a.dw15], capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError("convert-dw15: %s" % (p.stderr or p.stdout).strip())
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(out, d)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def files_of(d):
    """{relative path: bytes} of every file under d."""
    out = {}
    for dp, _dirs, names in os.walk(d):
        for n in names:
            p = os.path.join(dp, n)
            out[os.path.relpath(p, d).replace(os.sep, "/")] = open(p, "rb").read()
    return out


def dw15_listed(rep):
    """The report's dw15 pack from the generated folder: the number of Digimon it lists, or None."""
    lines = rep.splitlines()
    if "pack dw15 1.0.0 (generated/dw15)" not in lines:
        return None
    n = 0
    for ln in lines[lines.index("pack dw15 1.0.0 (generated/dw15)") + 1:]:
        if not ln.startswith("  "):
            break
        n += ln.startswith("  dw15:digimon/")
    return n


def check_on(r, a, label):
    """A toggle-on launch: built during preparation, listed at activation, its folder hash in the arena hash."""
    gen = gen_dir(a.build)
    rep = r.report()                          # written at activation, before the first frame
    n = dw15_listed(rep)
    r.check(n == N_DW15, "%s: the report lists dw15 from generated/dw15 with %d Digimon (%s)" % (label, N_DW15, n))
    log = open(r.log, encoding="utf-8", errors="replace").read()
    at, run = log.find("pack dw15 1.0.0 (generated/dw15)"), log.find("executing from PC")
    r.check(0 <= at < run, "%s: activation listed it before the game ran (game.log offsets %d < %d)" % (label, at, run))
    r.check("refused pack" not in rep and "problem:" not in rep, "%s: no pack refused, no problem" % label)
    prep = r.counters().get("content.dw15.prepare", 0)
    r.check(prep == 1, "%s: the preparer ran once (content.dw15.prepare %d)" % (label, prep))
    st = pack_state(a, gen)
    r.check(st == "fresh", "%s: the generated folder is fresh after preparation (%s)" % (label, st))
    want = folder_hash(gen, None)
    m = re.search(r"generated pack folder: (.+), folder sha256 ([0-9a-f]{64})", rep)
    r.check(bool(m) and os.path.normcase(os.path.normpath(m.group(1))) == os.path.normcase(gen) and m.group(2) == want,
            "%s: the report's generated folder and hash are the folder's folder_content_sha256 (%s, want %s)"
            % (label, m.groups() if m else None, want))
    h = re.search(r"registry hash ([0-9a-f]{16}), folder sha256 ([0-9a-f]{64}), arena hash ([0-9a-f]{16})", rep)
    if r.check(bool(h), "%s: the report has the arena hash line" % label):
        cat = int(h.group(1), 16).to_bytes(8, "little") + bytes.fromhex(h.group(2)) + bytes.fromhex(want)
        got = hashlib.sha256(cat).hexdigest()[:16]
        r.check(got == h.group(3), "%s: arena hash = sha256(registry || packs folder || generated folder) (%s, "
                "report %s)" % (label, got, h.group(3)))
    return rep


def baseline_plan(a):
    """The baseline build's mod_plan with the toggle-off state.toml: from its debug server, or, when the launch dies
    before that answers (build-p2-release exits with code 1 during boot, cause not investigated), from the
    "applied mod plan <fingerprint>" line it prints before then. What the run creates in the baseline build (its
    verify_content folder, mods/texture-packs) is removed after."""
    next_port(a)
    base = argparse.Namespace(**dict(vars(a), build=a.baseline))
    made = [p for p in (os.path.join(a.baseline, "verify_content"), os.path.join(a.baseline, "mods", "texture-packs"))
            if not os.path.exists(p)]
    try:
        try:
            r = Run(base, "toggle_baseline", "", boot_timeout=BOOT)
        except Dead:
            log = open(os.path.join(a.baseline, "verify_content", "toggle_baseline", "game.log"),
                       errors="replace").read()
            m = re.search(r"applied mod plan ([0-9a-f]{64})", log)
            print("the baseline has no debug server; its game.log says %s" % (m.group(0) if m else "no plan"),
                  flush=True)
            return m.group(1) if m else None
        try:
            return r.g.plan()
        finally:
            r.g.shutdown()
    finally:
        for p in made:
            shutil.rmtree(p, ignore_errors=True)


def toggle(a):
    gen = gen_dir(a.build)
    plans = {}
    fails = []
    try:
        # 1. Off. The --baseline build (build-p2-release) and build-debug with no mods/generated, one state.toml.
        shutil.rmtree(os.path.dirname(gen), ignore_errors=True)
        plans["p2"] = baseline_plan(a)
        r = launch(a, "toggle_no_generated", "")
        try:
            plans["none"] = r.g.plan()
        finally:
            r.g.shutdown()
        # ... and with a stale generated folder holding junk: parity's checks too. Stale dw15 output (its pack.toml
        # says [generated] by = "dw15_convert"): the only non-empty folder the converter replaces.
        os.makedirs(gen)
        open(os.path.join(gen, "pack.toml"), "w", newline="\n").write(JUNK_PACK + '[generated]\nby = "dw15_convert"\n')
        open(os.path.join(gen, "junk.bin"), "wb").write(os.urandom(4096))
        r = launch(a, "toggle_off", "")
        try:
            plans["off"] = r.g.plan()
            r.check(plans["off"] == plans["p2"] == plans["none"], "off: mod_plan %s equals the baseline's (%s) %s and "
                    "build-debug's with no mods/generated %s" % (plans["off"][:16], a.baseline, (plans["p2"] or "-")[:16],
                                                                 plans["none"][:16]))
            from dw_tables import DEFAULT_BIN, Disc
            parity_checks(r, argparse.Namespace(**dict(vars(a), roster=False)), Disc(DEFAULT_BIN))
            r.check("dw15" not in r.report(), "off: the report names no dw15")
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
        fails += r.fails
        r.finish("toggle off")

        # 2. On: built during preparation (the junk folder is stale), listed at activation.
        st = pack_state(a, gen)
        print("before the on launch the junk folder is %s" % st, flush=True)
        r = launch(a, "toggle_on", TOGGLE_ON)
        try:
            check_on(r, a, "on")
            plans["on"] = r.g.plan()
            r.check(plans["on"] != plans["off"], "on: mod_plan %s differs from off's %s"
                    % (plans["on"][:16], plans["off"][:16]))
            r.check(not os.path.exists(os.path.join(gen, "junk.bin")), "on: the junk file is gone (rebuilt)")
            r.check(r.wait_filled(), "on: dw.content filled the arena")
            r.f.enter()
            dead = r.alive()
            r.check(dead is None, "on: the game plays%s" % ("" if dead is None else ": " + dead))
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
        fails += r.fails
        r.finish("toggle on")

        # 3. Off again, the built folder left on disk.
        r = launch(a, "toggle_off_again", TOGGLE_OFF)
        try:
            plans["again"] = r.g.plan()
            r.check(plans["again"] == plans["off"], "off again: mod_plan %s equals off's %s"
                    % (plans["again"][:16], plans["off"][:16]))
            r.check("dw15" not in r.report(), "off again: the report names no dw15")
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
        fails += r.fails
        r.finish("toggle off again")
    except Exception as e:
        print("FAIL exception: %r" % (e,), flush=True)
        fails.append(repr(e))
    print("MEASURE mod_plan %s" % json.dumps(plans), flush=True)
    print("RESULT toggle: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


def stale(a):
    gen = gen_dir(a.build)
    build_clean(a, gen)
    clean = files_of(gen)
    mmd = sorted(k for k in clean if k.endswith("/model.mmd"))[0]
    b = bytearray(clean[mmd])
    b[100] ^= 0xFF
    open(os.path.join(gen, mmd), "wb").write(bytes(b))
    open(os.path.join(gen, "stray.txt"), "w").write("not the converter's\n")
    print("hand-edited %s and added stray.txt: %s" % (mmd, pack_state(a, gen)), flush=True)
    r = launch(a, "stale", TOGGLE_ON)
    try:
        check_on(r, a, "stale")
        now = files_of(gen)
        r.check(now.get("generated.sha256") == clean["generated.sha256"], "generated.sha256 equals the clean build's")
        r.check("stray.txt" not in now, "the stray file is gone")
        r.check(now == clean, "every file is the clean build's (%d files)" % len(clean))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return r.finish("stale")


def convert_fault(a):
    gen = gen_dir(a.build)
    env = {"DW15_CONVERT_FAULT": str(FAULT_LBA)}
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)

    def left():
        return [s for s in ("", ".tmp", ".old") if os.path.exists(gen + s)]

    want = "cannot launch with selected mods: 1.5 Digimon: cannot read 1.5 sector %d" % FAULT_LBA
    # No pack: the commit fails naming the sector, and nothing is left behind.
    shutil.rmtree(os.path.dirname(gen), ignore_errors=True)
    log = refused_launch(a, "convert_fault_none", TOGGLE_ON, env)
    check(log is not None, "no pack: the commit is refused")
    check(log is not None and want in log, "no pack: the run's output says %r" % want)
    check(not left(), "no pack: no generated folder, .tmp or .old is left (%s)" % left())
    # A good pack stamped stale: the converter runs, fails, and leaves it byte-identical.
    build_clean(a, gen)
    toml = os.path.join(gen, "pack.toml")
    text = open(toml, encoding="utf-8").read()
    open(toml, "w", encoding="utf-8", newline="\n").write(text.replace("converter_version = 1", "converter_version = 0"))
    before = files_of(gen)
    print("stamped stale: %s" % pack_state(a, gen), flush=True)
    log = refused_launch(a, "convert_fault_stale", TOGGLE_ON, env)
    check(log is not None and want in log, "stale pack: the commit is refused saying %r" % want)
    check(files_of(gen) == before, "stale pack: byte-identical after the failure (%d files)" % len(before))
    check(left() == [""], "stale pack: no .tmp or .old is left (%s)" % left())
    for name in ("convert_fault_none", "convert_fault_stale"):
        p = os.path.join(a.build, "verify_content", name, "game.log")
        if os.path.exists(p):
            print("%s: %s" % (name, " | ".join(ln for ln in open(p, errors="replace").read().splitlines()
                                              if "cannot launch" in ln)), flush=True)
    print("RESULT convert_fault: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


def dup_id(a):
    gen = gen_dir(a.build)
    build_clean(a, gen)
    tmp = tempfile.mkdtemp(prefix="dw15mine_")
    try:
        open(os.path.join(tmp, "pack.toml"), "w", newline="\n").write(JUNK_PACK.replace("junk", "mine"))
        cleanup = install_packs(a, {"mine": tmp})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        r = launch(a, "dup_id", TOGGLE_ON)
        try:
            rep = r.report()
            r.check("refused pack mine (dw15 1.0.0)" in rep and "refused pack generated/dw15 (dw15 1.0.0)" in rep,
                    "both dw15 packs are refused")
            r.check("problem: mine/pack.toml:id: pack id 'dw15' is also used by: generated/dw15" in rep and
                    "problem: generated/dw15/pack.toml:id: pack id 'dw15' is also used by: mine" in rep,
                    "the problems name mine and generated/dw15")
            r.check(r.wait_filled(), "dw.content filled the arena")
            r.f.enter()
            dead = r.alive()
            r.check(dead is None, "the game plays%s" % ("" if dead is None else ": " + dead))
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
        return r.finish("dup_id")
    finally:
        cleanup()


def selection(a):
    with open(os.path.join(a.build, "mods", "state.toml"), "rb") as f:
        st = tomllib.load(f)
    return {"%s/%s" % (x["package_id"], x["id"]): x.get("enabled") for x in st.get("feature", [])}


def with_dw15(a):
    gen = gen_dir(a.build)
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)

    shutil.rmtree(os.path.dirname(gen), ignore_errors=True)
    log = refused_launch(a, "with_dw15", DW15_ON + TOGGLE_ON)
    line = next((ln for ln in (log or "").splitlines() if "conflicts with" in ln and "dw.1_5/dw15" in ln
                 and "dw.dw15digimon/dw15-digimon" in ln), None)
    check(log is not None, "both on: the plan is refused (the game never runs both)")
    check(line is not None, "both on: the feature conflict names dw.1_5/dw15 and dw.dw15digimon/dw15-digimon (%s)"
          % line)
    print("MEASURE both on: refused=%s; %s; generated folder after it: %s" % (
        log is not None, line or ([ln for ln in (log or "").splitlines() if "cannot launch" in ln] or ["-"])[0],
        "built (%s)" % pack_state(a, gen) if os.path.exists(gen) else "absent"), flush=True)
    shutil.rmtree(os.path.dirname(gen), ignore_errors=True)

    p = subprocess.run([sys.executable, "-B", os.path.join(HERE, "check_dw15_compat.py")], capture_output=True,
                       text=True)
    tail = [ln for ln in p.stdout.splitlines() if ln.startswith(("manifests:", "  error:"))]
    check(p.returncode == 0, "check_dw15_compat.py passes (%s)" % tail)

    # Ticking either one in the selection turns the other off (the launcher and the in-game menu call this).
    r = launch(a, "with_dw15_tick", "")
    try:
        for pkg, feat, other in (("dw.1_5", "dw15", None), ("dw.dw15digimon", "dw15-digimon", "dw.1_5/dw15"),
                                 ("dw.1_5", "dw15", "dw.dw15digimon/dw15-digimon")):
            reply = r.cmd("select test %s %s 1" % (pkg, feat)).strip()
            sel = selection(a)
            r.check(sel.get("%s/%s" % (pkg, feat)) is True and (other is None or not sel.get(other)),
                    "ticking %s/%s: on%s (%s; %s)" % (pkg, feat, ", %s off" % other if other else "", reply,
                                                       {k: v for k, v in sel.items() if "dw15" in k}))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    fails += r.fails
    r.finish("with_dw15 tick")
    print("RESULT with_dw15: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


# ---- a pack Fresh evolves into its first into (1.5's 0x801F9940 rule) ----------------------------------------------
FRESH_PACK = "dw.freshtest"
BOTAMON = 1
FRESH1, FRESH2, TRAIN2 =("%s:digimon/%s" % (FRESH_PACK, n) for n in ("fresh1", "fresh2", "train2"))
EVOGUIDE = '[[feature]]\npackage_id = "dw.evoguide"\nid = "evoguide"\nenabled = true\n'


def fresh_pack(d):
    """The synthetic pack, from the test pack's tester (stock model, texture and voice keys; no game data): two Freshes,
    one into Koromon, one into its own In-Training train2; and frombota, an In-Training whose from names Botamon (a
    stock Fresh, whose pair always wins, so the guide must not list it). `into` below is the [evolution] line."""
    tester = open(os.path.join(TEST_PACK, "digimon", "tester", "digimon.toml"), encoding="utf-8").read()
    head, tail = tester[:tester.index("[evolution]")], tester[tester.index("[gains]"):]
    rows = {"fresh1": ("Freshone", "fresh", 'into = ["stock:digimon/koromon"]'),
            "fresh2": ("Freshtwo", "fresh", 'into = ["%s"]' % TRAIN2),
            "train2": ("Traintwo", "in_training", None),
            "frombota": ("Frombota", "in_training", 'from = ["stock:digimon/botamon"]')}
    os.makedirs(d)
    with open(os.path.join(d, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "%s"\nversion = "1.0.0"\ncontent_system = "1.0"\n' % FRESH_PACK)
    for n, (name, level, into) in rows.items():
        os.makedirs(os.path.join(d, "digimon", n))
        text = head.replace('name = "Tester"', 'name = "%s"' % name).replace('level = "rookie"', 'level = "%s"' % level)
        text += ("[evolution]\n%s\n\n" % into if into else "") + tail
        with open(os.path.join(d, "digimon", n, "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)


def fresh(a):
    tmp = tempfile.mkdtemp(prefix="freshtest_")
    try:
        pack = os.path.join(tmp, FRESH_PACK)
        fresh_pack(pack)
        p = subprocess.run([os.path.join(a.build, "content_check.exe"), "check", tmp], capture_output=True, text=True)
        print("content_check: exit %d\n%s" % (p.returncode, (p.stdout + p.stderr).strip()), flush=True)
        if p.returncode:
            print("RESULT fresh: FAIL the synthetic pack does not check", flush=True)
            return 1
        next_port(a)
        r = slot_run(a, "fresh", EVOGUIDE, packs={FRESH_PACK: pack})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        run_fresh(r)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return slot_finish(r, "fresh")


def run_fresh(r):
    from verify_evoguide import guide, wait_fresh_model
    from verify_roster_training import fresh as calm
    g, f, check = r.g, r.f, r.check
    if not check(r.wait_filled(), "dw.content filled the arena"):
        return
    rep = r.report()
    check(all(k in rep for k in (FRESH1, FRESH2, TRAIN2)) and "problem:" not in rep, "the synthetic pack loads")
    f.enter()
    for key, label in ((FRESH1, "fresh1"), (FRESH2, "fresh2")):
        g.set("evo_timer", 0)
        v = bind(r, [key])[key]
        if not check(isinstance(v, int), "%s: bound (%s)" % (label, v)):
            return
        ok = force(g, v) and g.partner_type == v
        if not check(ok, "%s: the partner evolved into it (%d, value %d)" % (label, g.partner_type, v)):
            return
        calm(g)
        g.set("evo_timer", 0)
        # The Evolution Guide, before the hour: the target, nothing bound.
        guide(g, "open")
        s = wait_fresh_model(g)
        cands = [guide(g, "t %d" % i) for i in range(s["n"])]
        lines = guide(g, "lines")
        guide(g, "close")
        print("MEASURE %s guide: pick %d defined %d, candidates %s" % (label, s["pick"], s["defined"],
              [(c["t"], c["name"]) for c in cands]), flush=True)
        want_name = "Koromon" if key == FRESH1 else "Traintwo"
        pick = [c for c in cands if c["t"] == s["pick"]]
        bound_before = {e for _v, e, _r, _f in slot_table(g) if e}
        check(s["defined"] == 1 and pick and pick[0]["name"] == want_name and ("Now: %s" % want_name) in lines,
              "%s: the guide's pick is %s (pick %d, 'Now: %s' drawn)" % (label, want_name, s["pick"], want_name))
        if key == FRESH1:
            check(s["pick"] == KOROMON, "%s: the guide's pick is Koromon's id %d (%d)" % (label, KOROMON, s["pick"]))
        else:
            check(s["pick"] < -1, "%s: the guide shows train2 unbound (pick %d)" % (label, s["pick"]))
        # The game's own decision at the Fresh hour (6).
        c0 = r.counters()
        g.set("evolution_target", -1)
        g.set("evo_timer", 6)
        chosen = -1
        for _ in range(300):
            g.advance(10)
            chosen = struct.unpack("<h", g.d.read(EVO_TARGET, 2))[0]
            if chosen != -1:
                break
        c1 = r.counters()
        handled = c1.get("content.chooser.handled.fresh", 0) - c0.get("content.chooser.handled.fresh", 0)
        print("MEASURE %s decision: EVOLUTION_TARGET %d, handled.fresh %d, evo_timer %d"
              % (label, chosen, handled, g.evo_timer), flush=True)
        check(handled >= 1, "%s: the native Fresh chooser decided (%d)" % (label, handled))
        if key == FRESH1:
            want = KOROMON
            check(chosen == KOROMON, "%s: the game's own decision chose Koromon (%d)" % (label, chosen))
        else:
            row = slot_table(g)[chosen - FIRST_SLOT] if FIRST_SLOT <= chosen < FIRST_SLOT + N_SLOTS else None
            log = open(r.log, encoding="utf-8", errors="replace").read()
            want = chosen
            check(row is not None and row[1] and row[1] not in bound_before and row[2] == 1 and
                  ("bound %s to %d" % (TRAIN2, chosen)) in log,
                  "%s: the game's own decision chose train2, bound then to %d, refs 1 (%s)" % (label, chosen, row))
        if r.fails:                          # a wrong target: never play its scene
            return
        played = scene_to(r, want)
        g.advance(60)
        check(played and g.partner_type == want, "%s: the scene finished, the partner is %d (%d)"
              % (label, want, g.partner_type))
        check(g.evo_timer == 0, "%s: the evolution timer is 0 (%d)" % (label, g.evo_timer))
        if key == FRESH2:
            name = g.digimon_record(g.partner_type)["name"]
            check(name == "Traintwo", "%s: the partner's species name is train2's (%r)" % (label, name))
        r.shot(label)
    # A stock Fresh (Botamon) lists only its stock pair: frombota's from names it, but the pair always wins.
    ok = force(g, BOTAMON) and g.partner_type == BOTAMON
    if not check(ok, "botamon: the partner evolved into Botamon (%d)" % g.partner_type):
        return
    calm(g)
    g.set("evo_timer", 0)
    guide(g, "open")
    s = wait_fresh_model(g)
    cands = [guide(g, "t %d" % i) for i in range(s["n"])]
    lines = guide(g, "lines")
    guide(g, "close")
    print("MEASURE botamon guide: pick %d, candidates %s" % (s["pick"], [(c["t"], c["name"]) for c in cands]), flush=True)
    check([c["t"] for c in cands] == [KOROMON] and s["pick"] == KOROMON and "Frombota" not in lines,
          "botamon: the guide lists only Koromon, its stock pair, not frombota (%s)" % [c["name"] for c in cands])


# ---- the converted pack in the game (toggle on): smoke42, evolve_15, levels_fight -----------------------------------
DW = "dw15:digimon/"
CONVERTED = [114] + list(range(180, 217)) + [220, 221, 222, 240]   # dw15_convert.cpp species()
DW15_MMD_NAMES, DW15_SKELETONS = 0x80120FD4, 0x801209D4             # 1.5: char* [type], SkeletonBone* [type]
DW15_MOVE_DATA, STOCK_MOVE_DATA = 0x8012ABEC, 0x8012623C            # [move], 16 B rows
STOCK_DISC_END = 162318                # a 1.5 file below this LBA is the stock disc's (its stock model)
FINISHER = range(0x3A, 0x71)


def dw15_species(path, disc):
    """The 42 converted species read here from the 1.5 image, independently of the converter: {key: facts}. The key
    is the converter's (the name lower-cased, non-alphanumerics removed, a clash gives the higher id "_<id>"). facts:
    id, level, own (a model file, not a stock model), pairs (its skeleton: 1.5's own, or the stock lender's), mmd (the
    stock model's file name, or None), ot (1.5's ORIGINAL_TYPES row: effect_type's stock Digimon), finisher and its
    rule (kept: 1.5's row is stock's; interim: effect_type's stock Digimon's own finisher, the converter's rule until
    Phase B; none), and dd: the DIGIMON_DATA row the bind must write (bytes 0-50), special packed (ruling T5-b), the
    bone count the skeleton's."""
    from check_dw15_compat import RELOCATED, Disc as Image, Exe
    img = Image(path)
    exe = Exe(img.file("/SLUS_010.32"), RELOCATED)
    word = lambda at: struct.unpack("<I", exe.at(at, 4))[0]
    files, k = {}, 0
    while True:                                                    # 1.5's own file table (dw15_scratch.read_species)
        lba, size, p = struct.unpack("<3I", exe.at(dw15_scratch.FILE_TABLE + 12 * k, 12))
        if (lba, size) == (0, 0):
            break
        files.setdefault(exe.at(p, 64).split(b"\0")[0].decode("ascii").split("\\")[-1].upper(), lba)
        k += 1
    stock_mmd = {}                                                 # lower-case MMD name -> lowest stock id
    for s in range(FIRST_SLOT):
        p = struct.unpack("<I", disc.ex(L["CONTENT_SRC_MMD_NAMES"] + 4 * s, 4))[0]
        if 0x80090000 <= p < 0x80200000:
            stock_mmd.setdefault(disc.ex(p, 16).split(b"\0")[0].decode("ascii", "replace").lower(), s)

    def stock_finisher(s):
        b = disc.ex(L["CONTENT_SRC_DIGIMON_DATA"] + s * DD_STRIDE + 35, 16)
        end = b.index(0xFF) if 0xFF in b else 16
        return b[end - 1] if end and b[end - 1] in FINISHER else -1

    out = {}
    for t in CONVERTED:
        row = exe.at(dw15_scratch.DIGIMON_DATA + t * DD_STRIDE, DD_STRIDE)
        name = row[:20].split(b"\0")[0]
        key = "".join(c for c in name.decode("ascii").lower() if c.isalnum())
        if key in out:
            key += "_%d" % t
        moves = list(row[35:51])
        moves = moves[:moves.index(0xFF)] if 0xFF in moves else moves
        fin = moves.pop() if moves and moves[-1] in FINISHER else -1
        rule = "none" if fin < 0 else "kept"
        if fin >= 0 and exe.at(DW15_MOVE_DATA + 16 * fin, 16) != disc.ex(STOCK_MOVE_DATA + 16 * fin, 16):
            ot0 = struct.unpack("<h", exe.at(dw15_scratch.ORIGINAL_TYPES + 2 * t, 2))[0]
            fin, rule = stock_finisher(ot0), "interim"
        mmd = exe.at(word(DW15_MMD_NAMES + 4 * t), 16).split(b"\0")[0].decode("ascii").upper()
        own = files[mmd + ".MMD"] >= STOCK_DISC_END
        if own:
            bones = struct.unpack_from("<i", row, 20)[0]
            sk = exe.at(word(DW15_SKELETONS + 4 * t), 2 * bones)
        else:
            lender = stock_mmd[mmd.lower()]
            bones = struct.unpack("<i", disc.ex(L["CONTENT_SRC_DIGIMON_DATA"] + lender * DD_STRIDE + 20, 4))[0]
            sk = disc.ex(struct.unpack("<I", disc.ex(L["CONTENT_SRC_SKELETONS"] + 4 * lender, 4))[0], 2 * bones)
        special = [s for s in row[30:33] if s != 0xFF]
        dd = (name.ljust(20, b"\0") + struct.pack("<i", bones) + row[24:30] + bytes(special + [0xFF] * (3 - len(special)))
              + row[33:35] + bytes(moves + ([fin] if fin >= 0 else [])).ljust(16, b"\xff"))
        out[key] = dict(id=t, level=row[29], own=own, mmd=None if own else mmd,
                        pairs=[list(struct.unpack_from("<bb", sk, 2 * i)) for i in range(bones)],
                        ot=struct.unpack("<h", exe.at(dw15_scratch.ORIGINAL_TYPES + 2 * t, 2))[0],
                        finisher=fin, rule=rule, dd=dd)
    return out


def dw15_mmd(a, disc, key, s):
    """The model the partner buffer must hold: the pack's own model.mmd (Ruling P7), or the stock model's file."""
    if s["own"]:
        return open(os.path.join(gen_dir(a.build), "digimon", key, "model.mmd"), "rb").read()
    return disc.read(s["mmd"] + ".MMD")


def dw15_tomls(a):
    return {k: tomllib.load(open(os.path.join(gen_dir(a.build), "digimon", k, "digimon.toml"), "rb"))
            for k in sorted(os.listdir(os.path.join(gen_dir(a.build), "digimon")))}


def toggle_run(a, name, state=""):
    """A launch with the toggle on (mods/generated is removed by main() after the mode)."""
    r = launch(a, name, TOGGLE_ON + state)
    r.cleanup = lambda: None
    return r


def toggle_ready(r):
    """The arena is filled and the report lists the generated pack with 42 Digimon, nothing refused."""
    if not r.check(r.wait_filled(), "dw.content filled the arena"):
        return False
    rep = r.report()
    n = dw15_listed(rep)
    return r.check(n == N_DW15 and "refused pack" not in rep and "problem:" not in rep,
                   "the report lists dw15 from generated/dw15 with %d Digimon (%s), nothing refused, no problem"
                   % (N_DW15, n))


def smoke42(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    sp = dw15_species(a.dw15, disc)
    r = toggle_run(a, "smoke42")
    try:
        run_smoke42(r, a, disc, sp)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return slot_finish(r, "smoke42")


def run_smoke42(r, a, disc, sp):
    g, f, check = r.g, r.f, r.check
    if not toggle_ready(r):
        return
    keys = sorted(sp)
    have = sorted(os.listdir(os.path.join(gen_dir(a.build), "digimon")))
    check(have == keys, "the generated folders are the %d keys this tool reads from the 1.5 image (%d folders)"
          % (len(keys), len(have)))
    f.enter()
    g.set("evo_timer", 0)
    got = bind(r, [DW + k for k in keys])
    vals = {k: got.get(DW + k) for k in keys}
    if not check(all(isinstance(v, int) for v in vals.values()) and len(set(vals.values())) == len(keys),
                 "all %d are bound through content slot bind, each to its own value (%s)"
                 % (len(keys), {k: v for k, v in vals.items() if not isinstance(v, int)})):
        return
    # Rows, right after the bind: DIGIMON_DATA as 1.5's row, the bone row and count, getOriginalType's arena row.
    for k in keys:
        s, v = sp[k], vals[k]
        st = partner_state(g, v)
        row = g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + v * DD_STRIDE, DD_STRIDE)[:51]
        want_ot = original_answer(disc, s["ot"])
        bad = [n for n, ok in (
            ("DIGIMON_DATA row %s != 1.5's %s" % (row.hex(), s["dd"].hex()), row == s["dd"]),
            ("skeleton pointer 0x%08X is not its bone row" % st["skeleton_ptr"], st["skeleton_ptr"] == st["bone_row_at"]),
            ("bone row %s" % st["bone_row"], st["bone_row"] == bytes(b & 0xFF for p in s["pairs"] for b in p).hex()),
            ("bone count %d, want %d" % (st["bone_count"], len(s["pairs"])), st["bone_count"] == len(s["pairs"])),
            ("ORIGINAL_TYPES %d, want %d" % (st["original_type"], want_ot), st["original_type"] == want_ot)) if not ok]
        check(not bad, "%s (%d, 1.5 id %d, %s model, finisher %d %s): rows as 1.5's, %d bones, effect type %d%s"
              % (k, v, s["id"], "own" if s["own"] else "stock", s["finisher"], s["rule"], len(s["pairs"]), want_ot,
                 "" if not bad else ": " + "; ".join(bad)))
    # Each as the partner: its model resident and drawn.
    for k in keys:
        s = sp[k]
        v = bind(r, [DW + k])[DW + k]          # idempotent; a freed slot is bound again
        c0 = r.counters()
        clear_links(g)
        g.set("evo_timer", 0)
        if not check(force(g, v) and g.partner_type == v, "%s: the partner evolved into it (%d, value %s)"
                     % (k, g.partner_type, v)):
            continue
        g.set("evo_timer", 0)
        g.advance(60)
        st = partner_state(g, v)
        want = expected_links(st, s["pairs"])
        resident = mmd_same(g, PARTNER_BUFFER, dw15_mmd(r.a, disc, k, s)) and st["partner_model"]["mmd"] == PARTNER_BUFFER
        drawn = st["links"][:len(s["pairs"])] == want
        failed = r.counters().get("content.serve.failed", 0) - c0.get("content.serve.failed", 0)
        dead = r.alive()
        check(resident and drawn and not failed and dead is None,
              "%s: its model is resident (%s), it draws (%d of %d bones linked as the TMD's object table + 28 x "
              "object: %s), no content.serve.failed (%d), the game is alive (%s)"
              % (k, "the pack's model.mmd" if s["own"] else s["mmd"] + ".MMD", sum(1 for x in want if x),
                 len(want), drawn, failed, dead or "yes"))
        if not resident or not drawn:
            print("EVIDENCE %s: %s" % (k, json.dumps({x: st[x] for x in ("skeleton_ptr", "bone_count", "tmd_header",
                                                                        "partner_model")})), flush=True)


def levels_fight(a):
    from dw_tables import DEFAULT_BIN, Disc
    sp = dw15_species(a.dw15, Disc(DEFAULT_BIN))
    r = toggle_run(a, "levels_fight")
    record = {}
    try:
        run_levels_fight(r, sp, record)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    finally:
        with open(os.path.join(r.out, "finishers.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(record, fh, indent=1, sort_keys=True)
        print("MEASURE finisher record (a Phase B input, not judged): %s" % json.dumps(record, sort_keys=True),
              flush=True)
    return slot_finish(r, "levels_fight")


def run_levels_fight(r, sp, record):
    """One converted species of each level fights in the battle room: picked as the first (key order) with an own
    model and an interim finisher, else an own model, else the first."""
    g, f, check = r.g, r.f, r.check
    if not toggle_ready(r):
        return
    f.enter()
    for level in range(1, 6):
        cands = sorted(k for k in sp if sp[k]["level"] == level)
        k = next((x for x in cands if sp[x]["own"] and sp[x]["rule"] == "interim"),
                 next((x for x in cands if sp[x]["own"]), cands[0]))
        s = sp[k]
        v = bind(r, [DW + k])[DW + k]
        g.set("evo_timer", 0)
        if not check(force(g, v) and g.partner_type == v, "level %d: the partner evolved into %s (%d, value %s)"
                     % (level, k, g.partner_type, v)):
            return
        g.set("evo_timer", 0)
        moves = list(g.d.read(g.digimon_base() + v * DD_STRIDE + 35, 16))
        regular = [0x2E + i for i, m in enumerate(moves) if m != 0xFF and m not in FINISHER][:3]
        fin = [i for i, m in enumerate(moves) if m in FINISHER]
        fin_anim = 0x2E + fin[0] if fin else None
        if not check(regular, "%s: its live move list has a regular move (%s)" % (k, moves)):
            return
        equip = (regular * 3)[:3]             # three slots; fewer regular moves repeat
        g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
        equip_moves(g, equip, fin_anim)
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), PARTNER_MAX_HP)
        c0 = r.counters()
        if not check(r.battle(), "%s: a battle starts in room %d" % (k, BATTLE_ROOM)):
            return
        seen, hits = land_moves(r, v, equip, fin_anim, timeout=360)
        if f.gstate() in BATTLE:            # an equipped move never played in time: land_moves still holds the
            for e in f.enemies():           # enemies up, so let them fall for the battle to end
                g.d.write_bytes(struct.pack("<h", 1), NPC_BASE + NPC_SIZE * e + 0x4C)
        print("MEASURE %s: casts by animation %s (regular %s, finisher %s); damage events by the move playing %s"
              % (k, seen, regular, fin_anim, hits), flush=True)
        check(any(seen.get(x) for x in regular) and sum(hits.get(x, 0) for x in regular) >= 1,
              "%s (level %d): a regular move played and the enemy's HP fell while it played (%s)" % (k, level, hits))
        d = served(r, c0, "original_type")
        check(sum(d.values()) >= 1, "%s: getOriginalType answered its value (%s)" % (k, d))
        rec = record[k] = dict(level=level, value=v, finisher=moves[fin[0]] if fin else None, rule=s["rule"],
                               effect_type=s["ot"], plays=seen.get(fin_anim, 0) if fin else None,
                               damage_events=hits.get(fin_anim, 0) if fin else None)
        if fin:
            check(rec["plays"] >= 1, "%s: its %s finisher %d played (%d times; damage events %d, recorded, not judged)"
                  % (k, s["rule"], rec["finisher"], rec["plays"], rec["damage_events"]))
        r.shot("fight_%d" % level)
        end = time.time() + 180
        while time.time() < end and not (f.gstate() == 0 and g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1):
            g.route("4:cross,20:none")
        if not check(f.gstate() == 0 and g.tamer_state == 0 and g.partner_type == v,
                     "%s: the battle ended and control returned, the partner still it (state %d, tamer %d, partner %d)"
                     % (k, f.gstate(), g.tamer_state, g.partner_type)):
            return


EVO_HOUR = {3: 72, 4: 144}                 # the Rookie and Champion choosers' decision hours (evoTimer)


def evolve_15(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    held = [toggle_run(a, "evolve_15", SAVE_ANYWHERE)]
    try:
        run_evolve_15(held, a, disc)
    except Exception as e:
        held[0].check(False, "exception: %r" % (e,))
    return slot_finish(held[0], "evolve_15")


def run_evolve_15(held, a, disc):
    from verify_roster_training import fresh as calm
    r = held[0]
    g, f, check = r.g, r.f, r.check
    if not toggle_ready(r):
        return
    t = dw15_tomls(a)
    sid = {k: i for i, k in enumerate(dw15_scratch.stock_keys())}
    into = {k: x.get("evolution", {}).get("into", []) for k, x in t.items()}
    # 1. An edge written from the 1.5 side into a stock Digimon, by the native chooser: the first converted species
    #    (key order) whose into is one stock Digimon (a single candidate: the chooser's answer is fixed).
    src = next((k for k in t if len(into[k]) == 1 and into[k][0] in sid), None)
    if not check(src is not None, "a converted species has an edge into a stock Digimon (%s)" % src):
        return
    target, level = sid[into[src][0]], dw15_scratch.LEVELS.index(t[src]["level"]) + 1
    f.enter()
    v = bind(r, [DW + src])[DW + src]
    g.set("evo_timer", 0)
    if not check(force(g, v) and g.partner_type == v, "%s: the partner evolved into it (%d)" % (src, g.partner_type)):
        return
    calm(g)
    g.set("evo_timer", 0)
    req = dict(zip(("prev", "hp", "mp", "off", "def", "speed", "brain", "care", "weight", "discipline",
                    "happiness", "battles", "techs", "flags"),
                   struct.unpack("<13hBB", g.d.read(ARENA + L["CONTENT_OFF_EVO_REQ"] + target * 28, 28))))
    print("MEASURE %s -> %s (%d): requirements, live: %s" % (src, into[src][0], target, req), flush=True)
    tl = g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + target * DD_STRIDE + 29, 1)[0]
    for k in ("hp", "mp"):                    # stored /10 except for a Rookie target
        g.set(k, max(req[k], 1) * (1 if tl == 3 else 10))
    for k, fld in (("off", "off"), ("def", "def"), ("speed", "speed"), ("brain", "brain")):
        g.set(fld, max(req[k], 1))
    for fld, val in (("care_mistakes", max(req["care"], 0)), ("weight", max(req["weight"], 0)),
                     ("discipline", 100), ("happiness", 100), ("battles", max(req["battles"], 0))):
        g.set(fld, val)
    c0 = r.counters()
    g.set("evolution_target", -1)
    g.set("evo_timer", EVO_HOUR[level])
    chosen = -1
    for _ in range(300):
        g.advance(10)
        chosen = struct.unpack("<h", g.d.read(EVO_TARGET, 2))[0]
        if chosen != -1:
            break
    c1 = r.counters()
    name = "content.chooser.handled." + {3: "rookie", 4: "champion"}[level]
    check(chosen == target, "%s: the game's own decision at hour %d chose %s (%d, want %d)"
          % (src, EVO_HOUR[level], into[src][0], chosen, target))
    check(c1.get(name, 0) > c0.get(name, 0), "%s: the native chooser decided (%s)" % (src, name))
    if r.fails:
        return
    played = scene_to(r, target)
    g.advance(60)
    check(played and g.partner_type == target, "the scene finished, the partner is %d (%d)" % (target, g.partner_type))
    check(mmd_same(g, PARTNER_BUFFER, disc_mmd(disc, target)), "its stock model is resident in the partner buffer")

    # 2. A converted Fresh evolves into its first into at the hour, a converted In-Training bound then.
    fr = next((k for k in t if t[k]["level"] == "fresh" and into[k] and into[k][0].startswith(DW)), None)
    if not check(fr is not None, "a converted Fresh's first into is a converted species (%s)" % fr):
        return
    nxt = into[fr][0]
    nk = nxt[len(DW):]
    vf = bind(r, [DW + fr])[DW + fr]
    g.set("evo_timer", 0)
    if not check(force(g, vf) and g.partner_type == vf, "%s: the partner evolved into it (%d)" % (fr, g.partner_type)):
        return
    calm(g)
    bound_before = {e for _v, e, _r, _f in slot_table(g) if e}
    c0 = r.counters()
    g.set("evolution_target", -1)
    g.set("evo_timer", 6)
    chosen = -1
    for _ in range(300):
        g.advance(10)
        chosen = struct.unpack("<h", g.d.read(EVO_TARGET, 2))[0]
        if chosen != -1:
            break
    c1 = r.counters()
    row = slot_table(g)[chosen - FIRST_SLOT] if FIRST_SLOT <= chosen < FIRST_SLOT + N_SLOTS else None
    log = open(r.log, encoding="utf-8", errors="replace").read()
    check(c1.get("content.chooser.handled.fresh", 0) > c0.get("content.chooser.handled.fresh", 0),
          "%s: the native Fresh chooser decided" % fr)
    check(row is not None and row[1] and row[1] not in bound_before and ("bound %s to %d" % (nxt, chosen)) in log,
          "%s: the game's own decision at hour 6 chose its first into %s, bound then to %d (%s)" % (fr, nxt, chosen, row))
    if r.fails:
        return
    played = scene_to(r, chosen)
    g.advance(60)
    check(played and g.partner_type == chosen and g.evo_timer == 0, "the scene finished: the partner is %d (%d), "
          "evoTimer %d" % (chosen, g.partner_type, g.evo_timer))
    check(g.digimon_record(g.partner_type)["name"] == t[nk]["name"], "the partner's species name is %s's" % nk)
    sn = dw15_species(a.dw15, disc)[nk]
    check(mmd_same(g, PARTNER_BUFFER, dw15_mmd(a, disc, nk, sn)), "%s's model is resident" % nk)

    # 3. Saved, relaunched and Continued: the partner is the converted species again.
    s0, rec = save_anywhere(r)
    ent = [e for e in (read_record(r.cards) or {}).get("save", []) if e.get("slot") == 0
           and e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0]]
    check(len(ent) == 1 and ent[0].get("partner", {}).get("key") == nxt,
          "the content record keys slot 0's save to %s (%s)" % (nxt, ent))
    r.g.shutdown()
    r2 = launch(a, "evolve_15_continue", TOGGLE_ON + SAVE_ANYWHERE, cards=r.cards)
    r2.fails[:0], r2.cleanup = r.fails, r.cleanup
    held[0] = r = r2
    g, f, check = r.g, r.f, r.check
    if not toggle_ready(r):
        return
    f.enter()
    bound = [s for s in slot_table(g) if s[1]]
    lg = save_log(r)
    check(len(bound) == 1 and g.partner_type == bound[0][0] and "loaded slot 0" in lg and nxt in lg,
          "after Continue the partner is %s, bound anew (partner %d, bindings %s)" % (nxt, g.partner_type, bound))
    same_partner(r, partner_record(g), rec, "after Continue")
    check(mmd_same(g, PARTNER_BUFFER, dw15_mmd(a, disc, nk, sn)), "after Continue %s's model is resident" % nk)


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("thin_slice", "toggle", "stale", "convert_fault", "dup_id", "with_dw15",
                                     "fresh", "smoke42", "evolve_15", "levels_fight"))
    ap.add_argument("--port", type=int, default=12000)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--dw15", default=dw15_scratch.DW15_BIN)
    ap.add_argument("--baseline", default=BASELINE, help="toggle: the build whose toggle-off mod_plan must equal")
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster on in every launch (verify_content.Run)")
    a = ap.parse_args()
    states = [os.path.join(b, "mods", "state.toml") for b in (a.build, a.baseline)]   # toggle launches the baseline
    keep = {s: open(s, "rb").read() for s in states if os.path.exists(s)}
    absent = [s for s in states if s not in keep]
    try:
        return {"thin_slice": thin_slice, "toggle": toggle, "stale": stale, "convert_fault": convert_fault,
                "dup_id": dup_id, "with_dw15": with_dw15, "fresh": fresh, "smoke42": smoke42, "evolve_15": evolve_15,
                "levels_fight": levels_fight}[a.mode](a)
    finally:
        for s, b in keep.items():
            open(s, "wb").write(b)
        for s in absent:                     # a launch writes one where there was none: remove it again
            if os.path.exists(s):
                os.remove(s)
                print("removed %s (there was none)" % s, flush=True)
        if a.mode != "thin_slice":
            for d in ("generated", "packs"):
                shutil.rmtree(os.path.join(a.build, "mods", d), ignore_errors=True)
            print("state.toml md5 after restore: %s" % ", ".join(
                "%s %s (%s)" % (s, md5(s), "as before" if md5(s) == hashlib.md5(b).hexdigest() else "CHANGED")
                for s, b in keep.items()), flush=True)
        shutil.rmtree(os.path.join(HERE, "__pycache__"), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
