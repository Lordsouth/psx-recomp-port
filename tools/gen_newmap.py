#!/usr/bin/env python3
"""Build an authored field map (our own art, collision and camera): the Hidden Glade, the map folder dw.glade.

Everything the game loads for the new screen comes from the scene described in
scene() below and the backdrop painted over it: no game art or data is copied,
only numeric constants such as the character lights, set as the MAYO maps set
them. The scene drives all outputs, so they cannot drift apart:

  * a guide render: the scene ray-traced from the map's own game camera with the
    projection the engine uses (INTERNALS.md 3.1: u = 64W + h*Xc/Zc,
    v = 64H + h*Yc/Zc, world +Y down, floor y = 0) in flat colours, plus a
    per-pixel material label map. tools/paint_newmap.py paints the guide into
    finished pre-rendered-CG art with local models and writes art/newmaps/glade.png;
  * the backdrop: that painted art, checked against the label map (it must show
    ground where the scene has ground), quantised to one 255-colour 15-bit
    palette and tinted into the three time-of-day palettes the engine swaps
    between. Without painted art the flat guide is used (playable, plain);
  * the 100x100 collision grid: floor where the scene says ground, blocked under
    props, the pond and anything outside the painted frame, and blocked wherever
    the painting shows something other than ground under a character's feet;
  * the secret fight (BOSS in the entity block; boss_script, the bytes the old package served), which also pays the
    boss's one-time haul (HAUL and BITS, trigger 630); script.txt adds the haul's Tech Disk (DISK) and its catch-up;
  * foreground sprites, cut from the art, so characters can walk behind foliage
    and trunks (backdrops always draw behind characters: anything without a
    sprite may not be walked behind);
  * the MAP setup block (camera, lights, tile grid) and its warp table.

The outputs are a map folder (docs/CONTENT.md, "Maps"): the pack dw.glade in glade-pack/, with maps/glade/ holding
map.toml (the arrival, the exit back, the entrance on Native Forest's north edge, MAYO03 slot 4, which takes no stock
route away, the [save] a card names, the music), screen.map, screen.tfs and script.txt. The package dw.newmaps carries
it as a [[resource]] folder its `glade` feature turns on, and dw.content loads it as one more pack (dw_content.cpp):
no overlay, no patch, no plugin. The game binds it to whichever pool row is free (content/content_maps.h).
screen.map and screen.tfs keep the zero padding of the disc slot they were laid out for (MGEN17's sectors), so their
bytes are the ones the old package shipped.

    py -3.12 tools/gen_newmap.py [--bin disc.bin] [--build build-debug] [--art PNG] [--preview] [--check]

Writes mods/preloaded/packages/dw.newmaps/1.0.0/ (manifest.toml and glade-pack/; commit them, then update the
MOD_PAYLOADS hashes in verify_setup_package.py) and build/newmap/ previews (guide.png is the painter's input). It
reads your disc for the item names the paid boxes show and to check the entrance's guards; no game art or data goes
into the folder. Rebuild to stage it into build/mods/bundled, then verify_newmap.py checks the result in the game.
"""
import argparse
import hashlib
import json
import os
import re
import struct
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_disc_file import parse_record, read_extent, sector, walk  # noqa: E402
import gen_moves  # noqa: E402
import newmap_circuit as C  # noqa: E402
import newmap_engine as E  # noqa: E402
from newmap_engine import MAX_FILE, Screen, cell_centre, deep_floor, mix, noise, sectors  # noqa: E402,F401

# ---- the screen ------------------------------------------------------------
ROW = 239                            # the row the scene is built for (newmap_engine): the game binds any pool row
MAP_SECTORS, TFS_SECTORS = 6, 241    # MGEN17's extents, the disc slot the old package overlaid: the files' padding
BANK = 0                             # sound bank 0 (Native Forest); time of day on
LOADING_NAME = 0                     # "Native Forest" on the arrival card
BGM, BGM_PSTAT = 0x01, 0             # the Native Forest theme, day/night variants as MAYO01/02
NAME = "Hidden Glade"                # map.toml's name
PACK_ID, MAP_NAME = "dw.glade", "glade"   # the map key dw.glade:map/glade
# The entrance: on Native Forest's north edge a lit lane runs on between the bushes, over a notch of floor.
HOST, HOST_ROW, HOST_WARP = "MAYO03", 2, 4   # the host map and the free MapWarps slot the new exit takes
HOST_CELLS = ((22, 23), range(62, 68))       # collision rows and columns that become warp 4. Row 22 is stock wall:
                                             # the wall test runs a radius ahead, so row 23 alone would never fire
HOST_SPAWN = (1350, 0, 2350, 0)              # coming back: x, y, z, rotation (0 faces south, away from the exit)
HOST_SAVE_EXIT = 0                           # the stock exit a card names instead of slot 4 ([save] exit)
# The secret fight: at the end of the dirt path, turns to face you, and fights when you press confirm next to it.
# tools/fight_sim.py and verify_newmap.py's measure mode show how hard it is. No flags: it is back on every visit.
BOSS_SPECIES, BOSS_DG_SECTION = 60, 5        # H-Kabuterimon, which the game places nowhere
BOSS_AT = (350, 0, 1150)
BOSS = struct.pack("<45h", BOSS_SPECIES, 2, *BOSS_AT,  # type, followMode 2 (turns, never walks), position
                   0, 0, 0, 1200, 0, BOSS_DG_SECTION,  # rotation, tracking range, unused, DG section to run when talked to
                   # HP, MP, current HP, current MP. Fights you can flee spend the enemy's MP (cost x 3, 217 a move on
                   # average), and a dry enemy only backs away, so MP must outlast the longest fight
                   8800, 16000, 8800, 16000,
                   820, 640, 520, 400, 5000,           # offense, defense, speed, brains (at 300 or less it can go senile), bits
                   1, 1,                               # charge mode (reset at its first decision), read only with more enemies
                   # animations, each picking from the species' move list: Buster Dive, Bug, Insect Plague, and in the
                   # only slot a finisher can use, High Electro Shocker (tech 0x70, on this species and animation)
                   50, 56, 55, 60,
                   35, 25, 40, 10,                     # how often it picks each; the finisher ignores this, it fires on its meter
                   3400, 0, 1150,                      # the bearing it runs off on when beaten: east, into the foliage
                   1, 0, -1, -1, -1, -1, -1, -1, -1,   # one AI step, a wait, whose count is the next word
                   *BOSS_AT)
BOSS_LINES = ("So you found my glade.", "Show me your strength!")   # at most 28 characters each
# The boss's one-time haul (docs/GAME.md 6.2, 7.17; E.haul_tail): HAUL is the one table to tune, (item id in ITEM_PARA,
# amount, dw_decomp's ITEM_PARA_NAME symbol main asserts the id against), then BITS paid with it. REWARD_TRIGGER (630,
# docs/GAME.md 4.8) is set once everything is in. The names in the text boxes are read from the disc's item table
# (ITEM_PARA, 32 B records) at generation time.
# No evolution item (they set a flag only boot clears), no Omni Disk, no DV Chip (-24 h of life), no Auto Pilot (story script).
REWARD_TRIGGER = 630
HAUL = ((23, 5, "OFF_CHIP"), (24, 5, "DEF_CHIP"), (25, 5, "BRAIN_CHIP"), (26, 5, "QUICK_CHIP"), (27, 5, "HP_CHIP"),
        (28, 5, "MP_CHIP"),                # each permanent: +50 Off/Def/Brain/Speed, +500 HP/MP per chip
        (3, 5, "SUP_RECOVERY"),            # full-heal-grade recovery (+9999 HP), a battle item
        (12, 5, "SUP_RESTORE"))            # revives and cures, the rarest non-evolution medicine
BITS = 60000
# The haul's Tech Disk (Part 9 Phase C): a dw.moves item, never in HAUL (stock ids, asserted against dw_decomp). The win
# path sets the glade's flag gen_moves.CATCHUP_FLAG while 630 is clear; the arrival gives the disk to a save whose haul
# was paid before (gen_moves.catchup_arrival).
DISK, DISK_NAME = gen_moves.haul_disk("glade")
ITEM_PARA = 0x801269DC
SCRATCH_PSTAT = 90          # free and not saved (docs/GAME.md 4.7): the script counts there the kinds the bag lacks
# the second row of the full box reads that count with the text control code 04 (pstat as a number, docs/GAME.md 4.9)
FULL_LINES = ("Not enough room in the bag.",
              E.dialog_text(["Needs "]) + b"\x04" + bytes([SCRATCH_PSTAT]) + E.dialog_text([" free slots."]),
              "Then win again.")
STACK_LINES = ("An item stack is too full.", "Use some up.", "Then win again.")
PURSE_LINES = ("Your purse is too full.", "Spend some bits first.", "Then win again.")
def PAID_PAGES(names, disk=None):
    """The paid boxes, three lines each: one line per item (names[i] is HAUL[i]'s name in the game), the disk's when
    `disk` names it, then the bits. boss_script's (the old package's) have no disk."""
    lines = ["Got %s x%d!" % (name, n) for name, (_, n, _) in zip(names, HAUL)]
    if disk:
        lines.append("Got %s x1!" % disk)
    lines.append("Got %d bits!" % BITS)
    return [tuple(lines[i:i + 3]) for i in range(0, len(lines), 3)]

PAINT = (6, 5)                       # the frame the art is painted in (768 x 640) ...
GW, GH = 6, 4                        # ... and the backdrop, its centre crop: 768 x 512, 24 tiles. Six fewer
                                     # tiles leave room in the 247 sectors for the foreground sprites' image
CROP = (PAINT[1] - GH) * 64          # rows cut from the top (and from the bottom) of the painted art
VP = np.array([0.0, -5600.0, -7400.0])    # eye; the MAP stores half (the engine doubles it)
VR = np.array([0.0, 0.0, -1500.0])        # look-at point, lands on the backdrop centre
H_PROJ = 927                              # GsSetProjection distance
LIGHTS = [(0, 170, -30, 178, 178, 178), (1, 1, 1, 0, 0, 0), (1, 1, 1, 0, 0, 0)]  # as the MAYO maps
SUN = np.array([0.35, 1.0, -0.55])        # direction the sunlight travels (+Y down): from behind-left
SUN /= np.linalg.norm(SUN)

SPAWN = (-100, 0, -3500)                  # arrival, facing up the path (rotation 0x800 = +z)
SPAWN_ROT = 0x800
WARP_STRIP_Z = -3750                      # path cells nearer the camera than this send you back
MIN_GROUND_IOU = 0.75                     # painted art must show ground where the scene has ground
ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "art", "newmaps", "glade.png")
CIRCUIT_ART = ART[:-4] + "_circuit.png"   # ART with circuitry inlaid (build_screen)
CIRCUIT = 14                              # bundles newmap_circuit.lay puts on the walkable floor: a quiet glade
CIRCUIT_SHA = "7cb018896083f19b"          # lay's layout (newmap_circuit.layout_sha, numpy 2.4.4): the circuit art is
                                          # painted over it
PAINTED_PROPS = ("rock", "stump", "log")  # small props: their collision follows where the painting puts them

BW, BH = GW * 128, GH * 128
PBW, PBH = PAINT[0] * 128, PAINT[1] * 128


# ---- scene -----------------------------------------------------------------
CLEAR_C = np.array([0.0, -700.0])         # the clearing: a wobbly ellipse around this point
PATH = np.array([[-200, -5200], [-150, -3800], [150, -2600], [-100, -1500], [200, -400], [500, 600], [300, 1500]],
                float)
POND = [(-1500, 900, 620, 360), (-1050, 700, 380, 260), (-1850, 1150, 300, 220)]   # union of ellipses (x, z, rx, rz)
LABELS = ("grass", "water", "foliage", "rock", "wood", "earth")
GROUND = (0, 5)                           # labels a character may stand on
MATS = dict(leaf=2, rock=3, bark=4, stump=4, log=4)
FLAT = dict(leaf=(46, 92, 40), bark=(96, 70, 46), rock=(128, 126, 120), stump=(110, 84, 56),
            log=(96, 70, 46))


def half_width(z):
    """Half the floor width the frame shows at depth z. The constants are this camera's
    backdrop corners unprojected onto the floor: (+-2469, -4488) bottom, (+-5284, 4895) top."""
    t = (z + 4488) / (4895 + 4488)
    return 2469 + t * (5284 - 2469)


def clear_r(theta):
    ex, ez = 2700.0, 2900.0
    base = 1 / np.sqrt((np.cos(theta) / ex) ** 2 + (np.sin(theta) / ez) ** 2)
    return base * (1 + 0.10 * np.sin(3 * theta + 1.0) + 0.06 * np.sin(5 * theta + 2.3) + 0.04 * np.sin(9 * theta))


def in_clearing(x, z, grow=0.0):
    dx, dz = x - CLEAR_C[0], z - CLEAR_C[1]
    return np.hypot(dx, dz) <= clear_r(np.arctan2(dz, dx)) + grow


def path_dist(x, z):
    """Distance to the dirt path's centre line."""
    d = np.full(np.shape(x), np.inf)
    for a, b in zip(PATH[:-1], PATH[1:]):
        ab = b - a
        t = np.clip(((x - a[0]) * ab[0] + (z - a[1]) * ab[1]) / (ab @ ab), 0, 1)
        d = np.minimum(d, np.hypot(x - (a[0] + t * ab[0]), z - (a[1] + t * ab[1])))
    return d


def pond_e(x, z, grow=0.0):
    """Smallest normalised ellipse distance over the pond's lobes (< 1 is water)."""
    return np.min([((x - cx) / (rx + grow)) ** 2 + ((z - cz) / (rz + grow)) ** 2 for cx, cz, rx, rz in POND], axis=0)


def earth_patch(x, z, pd):
    """Worn bare-earth patches in the grass (0..1), kept off the path's verge."""
    return np.clip((noise(x, z, 700, 4, 21) - 0.62) / 0.04, 0, 1) * np.clip((pd - 260) / 80, 0, 1)


def scene():
    """Props as primitives in world units (100 = one collision cell). Seeded: the painted
    art was made over exactly this scene, so changing it means repainting."""
    rng = np.random.default_rng(7)
    p = []

    def blob(x, z, r, h, mat="leaf", tone=0.0, flat=0.85, group=None):
        group = group or "bush %d,%d" % (x // 700, z // 700)        # a clump: one foreground sprite group
        p.append(dict(kind="ell", c=(x, -h, z), r=(r, r * flat, r), mat=mat, tone=tone, group=group))

    def tree(x, z, s, tone):
        group = "tree %d,%d" % (x, z)
        p.append(dict(kind="cyl", c=(x, z), r=60 * s, y0=-520 * s, y1=0, mat="bark", group=group))
        for k in range(6):
            a = k * 1.05 + rng.uniform(0, 0.6)
            rr = rng.uniform(80, 220) * s
            blob(x + np.cos(a) * rr, z + np.sin(a) * rr * 0.6, rng.uniform(230, 330) * s, rng.uniform(650, 900) * s,
                 tone=tone, group=group)
    # foliage outside the clearing on a jittered grid, bigger toward the back
    for gz in np.arange(-5200, 6200, 330):
        for gx in np.arange(-6500, 6600, 330):
            x, z = gx + rng.uniform(-140, 140), gz + rng.uniform(-140, 140)
            if in_clearing(x, z, grow=120) or path_dist(x, z) < 380:
                continue
            if abs(x) > half_width(z) + 700:
                continue
            depth = np.clip((z + 4000) / 9000, 0, 1)
            r = rng.uniform(200, 330) * (1 + 0.6 * depth)
            outside = not in_clearing(x, z, grow=700)
            h = r * (0.55 if not outside else rng.uniform(0.9, 1.6))
            blob(x, z, r, h, tone=rng.uniform(0, 1))
    # broadleaf trees standing at the clearing's back edge
    for x, z, s in ((-2300, 2300, 1.2), (900, 2700, 1.35), (2600, 1500, 1.1), (-200, 3300, 1.4)):
        tree(x, z, s, rng.uniform(0, 1))
    for k in range(14):                         # a bush island right of the path
        blob(1550 + rng.uniform(-450, 450), -900 + rng.uniform(-300, 300), rng.uniform(200, 290),
             rng.uniform(150, 260), tone=rng.uniform(0, 0.5), group="island")
    for x, z, rx, ry, rz in ((-2050, 450, 230, 170, 200), (-850, 1250, 160, 110, 140), (-2300, 1300, 190, 150, 170),
                             (2100, -2700, 200, 150, 180), (-1700, -2300, 240, 170, 210)):
        p.append(dict(kind="ell", c=(x, -ry * 0.35, z), r=(rx, ry, rz), mat="rock"))
    p.append(dict(kind="cyl", c=(-1100, -1200), r=170, y0=-140, y1=0, mat="stump"))   # old stump
    for k in range(5):                                                              # fallen log
        p.append(dict(kind="ell", c=(700 + k * 120, -70, -3000 + k * 40), r=(110, 70, 75), mat="log"))
    return p


def ground_albedo(x, z):
    """Flat guide colours: grass, worn earth, the path, the pond."""
    col = np.zeros(np.shape(x) + (3,))
    col[:] = (104, 140, 60)
    pd = path_dist(x, z)
    col = mix(col, np.array([138, 112, 72]), earth_patch(x, z, pd) * 0.85)
    col = mix(col, np.array([150, 118, 78]), np.clip((180 - pd) / 40, 0, 1))
    water = pond_e(x, z) < 1
    col[water] = (60, 110, 150)
    return col


def shore_spot(grid):
    """A floor cell due south of the pond's main lobe whose way north ends at a flat wall: the
    same blocked row in the columns either side, so a push north stops dead instead of sliding
    along a jagged edge. Returns the spot 4 cells south of the wall, and the wall's z."""
    cx, cz, rx, rz = POND[0]
    best = None
    for tx in range(100):
        x = (tx - 50) * 100 + 50
        if abs(x - cx) > 0.6 * rx:
            continue
        walls = []
        for c in (tx - 1, tx, tx + 1):
            tz = 50 - int((cz - rz - 700) / 100)           # start well south of the water
            while tz > 0 and grid[tz, c] == 0:
                tz -= 1
            walls.append(tz)
        if len(set(walls)) == 1 and grid[walls[0] + 1:walls[0] + 6, tx - 1:tx + 2].min() == 0 == \
                grid[walls[0] + 1:walls[0] + 6, tx - 1:tx + 2].max():
            wall_z = (50 - walls[0]) * 100 - 100                 # the wall cell's south edge
            if best is None or wall_z > best[1]:
                best = ((x, (50 - walls[0] - 4) * 100 - 50), wall_z)
    assert best, "no flat stretch of shore south of the pond"
    return best


def boss_script(names):
    """The glade's DG script: section table, the bare END section map arrival runs, the boss's section.
    Text is fullwidth Shift-JIS. 1B 05 pauses the game (it must come first), 1A 00 shows the text and waits
    for confirm, 27 00 closes the box, 67 00 01 00 waits a frame, 66 00 starts the battle. A flee or a loss never
    comes back; a win runs E.haul_tail (the haul once, then FE 00 ends). names: the haul's item names, for the paid boxes."""
    head = E.say(BOSS_DG_SECTION, BOSS_LINES) + bytes.fromhex("2700 6700 0100 6600")
    table = struct.pack("<6H", 12, 0xFE, 12, BOSS_DG_SECTION, 14, 0xFFFF) + b"\xfe\x00"
    return table + head + E.haul_tail(len(table) + len(head), REWARD_TRIGGER, [(i, n) for i, n, _ in HAUL], BITS,
                                      PAID_PAGES(names), FULL_LINES, STACK_LINES, PURSE_LINES, SCRATCH_PSTAT)


# ---- the glade as an engine Screen -----------------------------------------
def _warps():
    warps = np.zeros((6, 10), np.int16)
    warps[4:, :] = -1                                            # unused targets, as stock
    warps[:, 0] = (SPAWN[0], SPAWN[1], SPAWN[2], SPAWN_ROT, HOST_ROW, HOST_WARP)
    warps[:, 1] = HOST_SPAWN + (HOST_ROW, HOST_SAVE_EXIT)        # where a save resumes (the folder's [save])
    return warps                                                 # No cell is 111, so it never fires as a warp


def _floor_label(x, z):
    pd = path_dist(x, z)
    lab = np.zeros(np.shape(x), np.uint8)
    lab[(pd < 180) | (earth_patch(x, z, pd) > 0.5)] = 5
    lab[pond_e(x, z) < 1] = 1
    return lab


GLADE = Screen(
    name="glade", row=ROW, vp=VP, vr=VR, h=H_PROJ, grid=(GW, GH), paint=PAINT, lights=LIGHTS, labels=LABELS,
    ground=GROUND, mats=MATS, flat=FLAT, fg_mats=("leaf", "bark"), painted_props=PAINTED_PROPS,
    floor=lambda x, z: (in_clearing(x, z) | (path_dist(x, z) < 160)) & (pond_e(x, z, grow=90) > 1),
    strips={110: lambda x, z: (z < WARP_STRIP_Z) & (path_dist(x, z) < 160)},
    warps=_warps(), records=[BOSS], regions=(-1,) * 8,
    albedo=ground_albedo, floor_label=_floor_label, water=lambda x, z: pond_e(x, z) < 1, sun=SUN)


# the painter (paint_newmap.py) works on the glade through these
def rays(width, height, scale, frame=None):
    return E.rays(GLADE, width, height, scale, frame)


def classify(rgb, lab_map):
    return E.classify(GLADE, rgb, lab_map)


def labels(prims, frame=None):
    return E.labels(GLADE, prims, frame)


def build_screen(art, circuit_art):
    """The glade's screen from its painted art `art` (the layout art; without it the flat guide): classify, ground IoU,
    foreground sprites and collision fitted to it, the sprites cut, the MAP and TFS (unpadded). The circuit layout is
    laid on the cells collision leaves walkable (the pond never is; before order_errors, which needs the sprites). With
    `circuit_art` (None: today's bytes) and that file, it must pass the market's gates and equal `art` outside
    newmap_circuit.band, and gives the backdrop and the sprites' texels: the geometry stays the layout art's."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    prims = scene()
    lab_map = labels(prims)
    painted = fg = gates = None
    if os.path.exists(art):
        img = Image.open(art).convert("RGB")
        assert img.size == (PBW, PBH), "painted art must be %dx%d (the paint frame)" % (PBW, PBH)
        rgb = np.asarray(img, np.float32)[CROP:CROP + BH]
        painted = classify(rgb, lab_map)
        gl, pg = np.isin(lab_map, GROUND), np.isin(painted, GROUND)
        iou = (gl & pg).sum() / (gl | pg).sum()
        print("painted art %s: ground IoU %.3f against the scene" % (os.path.relpath(art, root), iou))
        if iou < MIN_GROUND_IOU:
            raise SystemExit("the painted art does not match the scene (ground IoU %.3f < %.2f): repaint it"
                             % (iou, MIN_GROUND_IOU))
        fg = E.foreground_pixels(GLADE, prims, painted)
    else:
        print("no painted art at %s: using the flat guide, without foreground sprites" % art)
        rgb = E.guide(GLADE, prims)
    grid, order = E.collision(GLADE, prims, painted, fg)
    sx, sz = SPAWN[0], SPAWN[2]                  # tile maths as getTileTrigger (C truncation)
    assert grid[50 - int(sz / 100) - (sz > 0), int(sx / 100) + 50 - (sx < 0)] == 0, "spawn must be floor"
    assert (grid == 110).any(), "the warp strip back to the host must be reachable floor"
    traces = C.lay(grid == 0, seed=1, count=CIRCUIT)
    qmap = painted
    if circuit_art and painted is not None and os.path.exists(circuit_art):
        sha = C.layout_sha(traces)               # pinned only where the circuit art is used
        assert sha == CIRCUIT_SHA, "glade: newmap_circuit.lay laid different traces (%s): numpy's random stream or " \
            "the layout art's collision changed (numpy %s; laid with 2.4.4). Repaint the circuit art or pin the " \
            "layout" % (sha, np.__version__)
        img = Image.open(circuit_art).convert("RGB")
        assert img.size == (PBW, PBH), "the circuit art must be %dx%d (the paint frame)" % (PBW, PBH)
        crgb = np.asarray(img, np.float32)[CROP:CROP + BH]
        gates = C.gates(GLADE, prims, traces, crgb)
        C.check_gates(circuit_art, gates)
        outside = ~C.band(GLADE, prims, traces, painted)
        assert (crgb[outside] == rgb[outside]).all(), "%s differs from %s outside the band round the traces" \
            % (circuit_art, art)
        rgb, qmap = crgb, np.where(C.trace_pixels(GLADE, prims, traces), C.TRACE, painted)   # the traces' own colours
    idx, day = E.quantise(rgb, qmap)
    cluts = [day, E.tint(day, (1.0, 0.78, 0.62)), E.tint(day, (0.42, 0.5, 0.78))]
    assert not (day[idx] == 0).any()
    rects, pages = E.build_sprites(GLADE, fg, order, idx, prims) if fg is not None else ([], [])
    if rects:
        bad = E.order_errors(GLADE, grid, fg, order, rects)
        grid[bad] = 0x80
        print("dense order check: %d cells blocked" % bad.sum())
        assert grid[50 - int(sz / 100) - (sz > 0), int(sx / 100) + 50 - (sx < 0)] == 0 and (grid == 110).any()
    bx, bz = BOSS_AT[0], BOSS_AT[2]
    assert grid[50 - int(bz / 100) - (bz > 0), int(bx / 100) + 50 - (bx < 0)] == 0, "the boss must stand on floor"
    tims = [E.build_tim(pg, k, day) for k, pg in enumerate(pages)]
    objects = E.build_objects(rects) if rects else b""
    return dict(grid=grid, idx=idx, cluts=cluts, rects=rects, order=order, fg=fg, tims=tims, objects=objects,
                map=E.build_map(GLADE, grid, tims, objects), tfs=E.build_tfs(GLADE, idx, cluts), traces=traces,
                gates=gates, prims=prims, lab_map=lab_map)


def padded(mapb, tfsb):
    """screen.map and screen.tfs as shipped: our MAP, then our TFS, padded across MGEN17's 247 sectors as the old
    package laid them out."""
    ms = sectors(mapb)
    return mapb.ljust(ms * 2048, b"\0"), tfsb.ljust((MAP_SECTORS + TFS_SECTORS - ms) * 2048, b"\0")


# ---- package ---------------------------------------------------------------
def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=os.path.join(root, "disc", "Digimon World (USA).bin"))
    ap.add_argument("--build", default=os.path.join(root, "build-debug"))
    ap.add_argument("--art", default=ART,
                    help="painted art (paint_newmap.py); the flat guide is used if it does not exist")
    ap.add_argument("--preview", action="store_true", help="render previews only")
    ap.add_argument("--check", action="store_true", help="build in memory and compare with the committed package")
    a = ap.parse_args()
    prev = os.path.join(a.build, "newmap")
    os.makedirs(prev, exist_ok=True)
    pal = lambda c: np.stack([(c & 31) << 3, ((c >> 5) & 31) << 3, ((c >> 10) & 31) << 3], -1).astype(np.uint8)

    Image.fromarray(E.guide(GLADE, scene(), frame=PAINT).astype(np.uint8)).save(os.path.join(prev, "guide.png"))
    built = build_screen(a.art, CIRCUIT_ART if a.art == ART else None)   # the circuit art is laid on ART's collision
    grid, idx, cluts, rects, order, fg = (built[k] for k in ("grid", "idx", "cluts", "rects", "order", "fg"))
    day = cluts[0]
    for name, c in zip(("day", "dusk", "night"), cluts):
        Image.fromarray(pal(c)[idx]).save(os.path.join(prev, "backdrop_%s.png" % name))
    ov = pal(day)[idx].astype(float)
    fgmask = np.zeros(idx.shape, bool)
    for s in rects:
        u, v, w, h = s["rect"]
        fgmask[v:v + h, u:u + w] |= s["mask"]
    Image.fromarray((fgmask * 255).astype(np.uint8)).save(os.path.join(prev, "fg_mask.png"))
    ov[fgmask] = ov[fgmask] * 0.5 + np.array([255, 0, 255]) * 0.5
    tz, tx = np.nonzero(grid != 0x80)
    for cx, cz, g in zip(tx, tz, grid[tz, tx]):
        x, z = cell_centre(cx, cz)
        u, v = E.project(GLADE, (x, 0, z))
        if 0 <= u < BW and 0 <= v < BH:
            ov[int(v) - 1:int(v) + 2, int(u) - 1:int(u) + 2] = (0, 255, 0) if g == 0 else (0, 128, 255)
    u, v = E.project(GLADE, SPAWN)
    ov[int(v) - 3:int(v) + 4, int(u) - 3:int(u) + 4] = (255, 255, 0)
    Image.fromarray(ov.astype(np.uint8)).save(os.path.join(prev, "collision_overlay.png"))
    print("walkable cells %d, warp cells %d, colours %d, foreground sprites %d (%d groups, %d texture pages)"
          % ((grid == 0).sum(), (grid == 110).sum(), len(np.unique(idx)), len(rects),
             len({s["group"] for s in rects}), len(built["tims"])))
    # in-game test targets: three meadow spots, a shore spot due south of the pond, and the floor
    # cell behind the bush island that its sprite hides most of a character on
    meadow = [deep_floor(grid, w) for w in ((-1900, -1000), (300, 300), (1500, -2000))]
    shore, _ = shore_spot(grid)
    spec = dict(row=ROW, host=dict(row=HOST_ROW, exit=HOST_WARP, spawn=HOST_SPAWN[:3], save_exit=HOST_SAVE_EXIT,
                                   strip=(HOST_SPAWN[0], (50 - HOST_CELLS[0][0]) * 100 - 50)),
                spawn=SPAWN, strip_z=WARP_STRIP_Z, camera=dict(vp=VP.tolist(), vr=VR.tolist(), h=H_PROJ, gw=GW, gh=GH),
                path=PATH.tolist(), meadow=meadow, pond=dict(shore=shore, lobes=POND),
                boss=dict(species=BOSS_SPECIES, at=BOSS_AT, record=list(struct.unpack("<45h", BOSS))),
                backdrop=os.path.join(prev, "backdrop_day.png"))
    if rects:
        gi = fg["groups"].index("island")
        hidden = ((order["gid"] == gi) & order["occ"]).sum(1) * order["keep"]
        hx, hz = cell_centre(order["cells"][int(np.argmax(hidden)), 1], order["cells"][int(np.argmax(hidden)), 0])
        spec["fg"] = dict(count=len(rects), behind=(int(hx), int(hz)), via=deep_floor(grid, (hx, hz + 700)),
                          mask=os.path.join(prev, "fg_mask.png"), samples=int(hidden.max()))
    json.dump(spec, open(os.path.join(prev, "spec.json"), "w"), indent=1)
    mapb, tfsb = built["map"], built["tfs"]
    assert sectors(mapb) + sectors(tfsb) <= MAP_SECTORS + TFS_SECTORS, \
        "MAP %d + TFS %d sectors do not fit MGEN17's %d" % (sectors(mapb), sectors(tfsb), MAP_SECTORS + TFS_SECTORS)
    print("MAP %d B (%d sectors), TFS %d B (%d sectors), %d of %d sectors"
          % (len(mapb), sectors(mapb), len(tfsb), sectors(tfsb), sectors(mapb) + sectors(tfsb),
             MAP_SECTORS + TFS_SECTORS))
    if a.preview:
        return 0

    f = open(a.bin, "rb")
    listing = []
    rr = parse_record(sector(f, 16)[156:190])
    walk(f, rr["lba"], rr["size"], "", listing)
    files = {os.path.basename(n): (lba, size) for n, lba, size in listing}
    rd = lambda n: read_extent(f, *files[n])
    exe = rd("SLUS_010.32")
    ram = lambda addr: addr - struct.unpack_from("<I", exe, 0x18)[0] + 0x800      # PS-X EXE: text at 0x800
    cstr = lambda addr: exe[ram(addr):exe.index(b"\0", ram(addr))].decode("ascii")
    names = [cstr(ITEM_PARA + 32 * i) for i, _, _ in HAUL]
    # the decomp sits beside the main checkout; a worktree under wt/ is one level deeper
    item_c = next((c for c in (os.path.join(root, d, "dw_decomp", "src", "main", "item.c") for d in ("..", "../.."))
                   if os.path.exists(c)), os.path.join(root, "..", "dw_decomp", "src", "main", "item.c"))
    if os.path.exists(item_c):
        para = re.findall(r"ITEM_PARA_NAME\((\w+)\)", open(item_c, encoding="utf-8").read().split("Item ITEM_PARA[128]")[1])
        assert len(para) == 128 and [para[i] for i, _, _ in HAUL] == ["STR_ITEM_NAME_" + t for _, _, t in HAUL], \
            "HAUL is not what its symbols say in dw_decomp's ITEM_PARA"
    else:
        print("no dw_decomp checkout at %s: the haul ids are not checked against ITEM_PARA_NAME" % item_c)
    # script.txt says the haul by stock key (docs/CONTENT.md, "Keys": the name lowercased, other characters '_');
    # test_content_check.py proves it compiles to boss_script(names), the bytes the old package served, but for the
    # Tech Disk's sections (the catch-up arrival, the win path's flag, the disk, the paid boxes as text)
    keys = ["stock:item/" + re.sub(r"[^a-z0-9]", "_", n.lower()) for n in names]
    assert len(boss_script(names)) <= 0x4000, "the script must fit the 0x4000 B script buffer"
    hd = rd(HOST + ".MAP")
    hent, hcol = struct.unpack_from("<2i", hd, 4 * (struct.unpack_from("<i", hd)[0] // 4 - 2))
    field = lambda table, slot_: hent + 2 * (10 * table + slot_)
    assert [struct.unpack_from("<h", hd, field(t, HOST_WARP))[0] for t in range(6)] == [0, 0, 0, 0, -1, -1], \
        "the host's warp slot must be free"
    assert struct.unpack_from("<h", hd, field(0, HOST_SAVE_EXIT))[0] != 0, "the exit a save names must be a stock one"
    (wall_row, floor_row), cols = HOST_CELLS
    assert set(hd[hcol + wall_row * 100 + cols[0]:hcol + wall_row * 100 + cols[-1] + 1]) == {0x80}
    assert set(hd[hcol + floor_row * 100 + cols[0]:hcol + floor_row * 100 + cols[-1] + 1]) == {0}
    for x, z in ((HOST_SPAWN[0], HOST_SPAWN[2]), (HOST_SPAWN[0], HOST_SPAWN[2] + 200)):   # tamer, then partner
        assert hd[hcol + (50 - int(z / 100) - (z > 0)) * 100 + int(x / 100) + 50 - (x < 0)] == 0, "spawn must be floor"
    h = hashlib.sha256()
    f.seek(0)
    for block in iter(lambda: f.read(1 << 22), b""):
        h.update(block)
    disc_sha = h.hexdigest()

    pkg = os.path.join(root, "mods", "preloaded", "packages", "dw.newmaps", "1.0.0")
    spot = lambda x, y, z, facing: "{ x = %d, y = %d, z = %d, facing = %d }" % (x, y, z, facing)
    host_key = "stock:map/" + HOST
    map_toml = "\n".join([
        "# %s:map/%s, the Hidden Glade (docs/CONTENT.md, \"Maps\"). Generated by tools/gen_newmap.py: regenerate rather"
        % (PACK_ID, MAP_NAME),
        "# than hand-editing. screen.map and screen.tfs are this port's own art and collision (no game data); the boss",
        "# H-Kabuterimon is in screen.map's entity block and talks through script.txt's talk %d." % BOSS_DG_SECTION,
        "format = 1", 'name = "%s"' % NAME, "loading_name = %d" % LOADING_NAME, "time_of_day = true", "",
        "# the Native Forest theme and sound bank", "[music]", "font = %d" % BGM, "bank = %d" % BANK,
        "variant = %d" % BGM_PSTAT, "",
        "# at the foot of the path, facing up it", "[[arrival]]", 'name = "start"',
        "x = %d" % SPAWN[0], "y = %d" % SPAWN[1], "z = %d" % SPAWN[2], "facing = %d" % SPAWN_ROT, "",
        "# the path's south end leads back out through the entrance (the host's exit %d)" % HOST_WARP,
        "[[exit]]", "slot = 0", 'to = "%s"' % host_key, 'arrival = "%d"' % HOST_WARP, "",
        "# the entrance: a lit lane on Native Forest's north edge, where Palmon waits. Row %d is stock wall: the wall"
        % HOST_CELLS[0][0],
        "# test runs a radius ahead, so row %d alone would never fire. Coming back the tamer faces south, away from it."
        % HOST_CELLS[0][1],
        "[[entrance]]", 'host = "%s"' % host_key, "slot = %d" % HOST_WARP,
        "cells = [%s]" % ", ".join("[%d, %d]" % (r, c) for r in HOST_CELLS[0] for c in cols),
        "back = " + spot(*HOST_SPAWN), 'to = "start"', "",
        "# a card made here names the host's stock exit %d and the entrance's spot, as the old package wrote it"
        % HOST_SAVE_EXIT,
        "[save]", 'host = "%s"' % host_key, "exit = %d" % HOST_SAVE_EXIT, "spawn = " + spot(*HOST_SPAWN), ""])
    quote = lambda lines: " ".join('"%s"' % line for line in lines)    # noqa: E731
    script = "\n".join([
        "# %s:map/%s's script (map script language, docs/CONTENT.md). Generated by tools/gen_newmap.py." % (PACK_ID, MAP_NAME),
        "# the haul's Tech Disk for a save whose haul was paid before it was in the haul (trigger %d set)"
        % REWARD_TRIGGER] + gen_moves.catchup_arrival(REWARD_TRIGGER, "glade") + ["",
        "# the boss: two lines, the fight, and once won with room for it the haul (trigger %d, docs/GAME.md 4.8), the"
        % REWARD_TRIGGER, "# disk with it; the paid boxes as text, so no item name is encoded when it is served",
        "section talk %d" % BOSS_DG_SECTION, "say " + quote(BOSS_LINES), "battle"] + gen_moves.win_flag(REWARD_TRIGGER)
        + ["text paid " + quote(page) for page in PAID_PAGES(names, DISK_NAME)] + [
        "reward flag %d items %s, %s 1 money %d" % (REWARD_TRIGGER, ", ".join("%s %d" % (k, n) for k, (_, n, _) in
                                                                              zip(keys, HAUL)), DISK, BITS),
        "end", ""])
    pack_toml = "\n".join([
        "# The Hidden Glade, shipped inside the dw.newmaps launcher package and loaded as a pack while its `glade`",
        "# feature is on (dw_content.cpp). Generated by tools/gen_newmap.py. No game data: the art is this port's own.",
        "format = 1", 'id = "%s"' % PACK_ID, 'name = "Hidden Glade"', 'version = "1.0.0"',
        'author = "DigimonWorldRecomp"', 'content_system = "1.0"', "load_after = []", "",
        "[[depends]]", 'id = "%s"' % gen_moves.PACK_ID, ""])
    pmap, ptfs = padded(mapb, tfsb)
    folder = {"pack.toml": pack_toml.encode(), "maps/glade/map.toml": map_toml.encode(),
              "maps/glade/screen.map": pmap, "maps/glade/screen.tfs": ptfs, "maps/glade/script.txt": script.encode()}
    out = ["# New maps. Generated by tools/gen_newmap.py: regenerate rather than hand-editing. glade-pack/ is the map",
           "# folder dw.glade (this port's own map and art, no game data); regenerating means updating MOD_PAYLOADS in",
           "# tools/verify_setup_package.py. Isolated keeps savestates from crossing into a plan without the map; memory",
           "# cards stay shared, because a card made on the map names its host (the folder's [save]).",
           "format_version = 14", 'id = "dw.newmaps"', 'version = "1.0.0"', 'name = "New Maps"',
           'author = "DigimonWorldRecomp"',
           'description = "Maps the original game never had, built from this port\'s own art and collision. '
           'No game data is in this package."',
           'resolver = "declarative"', 'save_compatibility = "isolated"', "",
           "[[target]]", 'game_id = "SLUS-01032"', 'disc_sha256 = "%s"' % disc_sha, "",
           "[[feature]]", 'id = "glade"', 'name = "Hidden Glade"',
           'description = "A new map to explore: a quiet forest glade with a pond, painted for this port, and '
           'something strong waiting at the end of the path. Find it '
           'in Native Forest, on the screen where Palmon waits: walk north through the gap in the bushes at the top '
           'right. A save made inside resumes there; with this off it resumes just outside, so your cards stay safe. '
           'Needs the exact disc image listed in DISC.md."',
           'group = "New maps"', "default_enabled = false", "",
           "# dw.moves, the port's own moves, loads while this map is on (Phase C ruling P2, docs/INTERNALS.md 3.6).",
           "[[requirement]]", 'feature = "glade"', 'package = "%s"' % gen_moves.PACKAGE,
           'requires_feature = "%s"' % gen_moves.FEATURE, "",
           "# dw_content.cpp loads this folder as one more pack while the feature is on (docs/CONTENT.md, \"Maps\").",
           "[[resource]]", 'feature = "glade"', 'id = "pack"', 'label = "Hidden Glade map folder"',
           'format = "directory"', 'default = "glade-pack"', 'identity = "contents"', "hidden = true",
           "required = true", ""]
    path = os.path.join(pkg, "manifest.toml")
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    head = "\n".join(out)
    gdir = os.path.join(pkg, "glade-pack")
    if a.check:
        for name, blob in folder.items():
            cur = os.path.join(gdir, name)
            if not os.path.exists(cur) or open(cur, "rb").read() != blob:
                print("DIFFERS: glade-pack/" + name)
                return 1
        cur = old.replace("\r\n", "\n").rstrip()
        head = head.rstrip()
        if cur != head:
            first = next((i for i, (x, y) in enumerate(zip(cur.split("\n"), head.split("\n"))) if x != y), None)
            print("DIFFERS: manifest.toml, first differing line %s" % first)
            if first is not None:
                print("  committed: " + cur.split("\n")[first][:160] + "\n  built:     " + head.split("\n")[first][:160])
            return 1
        print("glade package identical to the committed one")
        return 0
    for name, blob in folder.items():
        os.makedirs(os.path.dirname(os.path.join(gdir, name)), exist_ok=True)
        open(os.path.join(gdir, name), "wb").write(blob)
    with open(path, "w", newline="\n") as fh:
        fh.write(head)
    print("wrote %s" % pkg)
    return 0

if __name__ == "__main__":
    sys.exit(main())
