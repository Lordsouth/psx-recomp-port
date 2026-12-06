#!/usr/bin/env python3
"""The public map builder: a pack screen's screen.map, screen.tfs, and a skeleton map.toml and script.txt, from a layout
file (docs/CONTENT.md, "Building a screen: tools/mapmaker.py", has the layout format and an example).

    python tools/mapmaker.py build <layout.toml> <out folder> [--art <png>]
    python tools/mapmaker.py check <layout.toml> [<folder>] [--art <png>]
    python tools/mapmaker.py guide <layout.toml> <out.png>

The layout is a scene of boxes, cylinders and ellipsoids on a floor, seen through the Hidden Glade's camera, turned
into collision and files by newmap_engine.py as gen_newmap.py, gen_factory.py and gen_market.py do for the port's own
maps. Circuit-board traces (newmap_circuit.lay, seeded by [circuit]) are laid on the floor's walkable cells. With no
--art the tool renders the art itself: flat material colours, sun and shadows, and the traces. With --art (a painting
over `guide`'s output, 768 x 640) the painting must pass the Black Market's circuitry gates (newmap_circuit.gates):
ground where the scene has ground, and the traces showing. Geometry always comes from the layout, never the art: the
collision is the scene's, a painted rock moves no wall, and nothing can be walked behind (no foreground sprites).

Every build carries three palettes (day, and dusk and night tinted from it as the glade's), so `time_of_day = true`, the
skeleton's, has its dusk and night colours (with false the game loads only the day palette, docs/GAME.md 3.5).
build writes four files; a map.toml or script.txt already in the out folder is kept (it is the modder's). build and
check (given the folder) warn when its script.txt has no `section talk <n>` for a spot's talk id.
"""
import argparse
import os
import re
import struct
import sys
import tomllib
from collections import deque

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import newmap_circuit as C  # noqa: E402
import newmap_engine as E  # noqa: E402
import stock_names  # noqa: E402

# the glade's camera (gen_newmap.py; gen_factory.py takes it too), its lights as the MAYO maps'
VP, VR, H_PROJ = np.array([0.0, -5600.0, -7400.0]), np.array([0.0, 0.0, -1500.0]), 927
GRID, PAINT = (6, 4), (6, 5)          # the backdrop (24 tiles) and the frame art is painted in (768 x 640)
LIGHTS = [(0, 170, -30, 178, 178, 178), (1, 1, 1, 0, 0, 0), (1, 1, 1, 0, 0, 0)]
LABELS = ("floor", "void", "foliage", "stone", "metal", "wood")   # newmap_circuit's trace is label 6
MATERIALS = dict(foliage=(46, 92, 40), stone=(128, 126, 120), metal=(104, 108, 116), wood=(110, 84, 56))
FLOOR_RGB, VOID_RGB = (36, 72, 56), (14, 16, 18)                  # a circuit board's green; outside the floor
DUSK, NIGHT = (1.0, 0.78, 0.62), (0.42, 0.5, 0.78)                # gen_newmap.py's tints
DENSITY = (4, 40)                     # bundles of traces; the glade has 14, the factory's screens 30
TALK = (5, 12)                        # `section talk <5-12>` (content_mapscript.cpp)
SPOT_RANGE = 300                      # a spot turns to face a tamer this near (trackingRange)
XZ = 4999                             # world x and z with a collision cell: tile_of gives 0-99 within +-4999
SAVE_STUB = ('host = "stock:map/MAYO03"', "exit = 0", "spawn = { x = 1350, y = 0, z = 2350, facing = 0 }")
NAME = re.compile(r"[a-z0-9_]+")
KEYS = dict(top={"format", "name", "camera", "ground", "prop", "door", "arrival", "spot", "circuit"},
            ground={"rects", "ellipses"}, prop={"kind", "c", "r", "y0", "y1", "material"},
            door={"slot", "name", "strip", "spawn"}, spawn={"x", "z", "facing"},
            arrival={"name", "slot", "x", "z", "facing"}, spot={"x", "z", "facing", "talk", "digimon"},
            circuit={"seed", "density"})


class MapError(Exception):
    """A layout or art the tool refuses; the message says what and where."""


def need(ok, msg):
    if not ok:
        raise MapError(msg)


# ---- the layout ----------------------------------------------------------------
def _keys(table, kind, where):
    need(isinstance(table, dict), "%s: expected a table" % where)
    for k in table:
        need(k in KEYS[kind], "%s: unknown key '%s'" % (where, k))


def _int(v, where, lo, hi):
    need(isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi, "%s: %r is not %d to %d" % (where, v, lo, hi))
    return v


def _num(v, where):
    need(isinstance(v, (int, float)) and not isinstance(v, bool), "%s: %r is not a number" % (where, v))
    return float(v)


def _nums(v, n, where, positive=()):
    """n numbers; those at the indexes in `positive` must be over 0 (radii)."""
    need(isinstance(v, list) and len(v) == n and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v),
         "%s: expected %d numbers" % (where, n))
    need(all(v[i] > 0 for i in positive), "%s: a radius or half size must be over 0" % where)
    return [float(x) for x in v]


def _list(doc, key, where):
    v = doc.get(key, [])
    need(isinstance(v, list), "%s: expected a list" % where)
    return v


def load(path):
    """The layout at `path`, checked: {name, ground, prims, doors, arrivals, spots, seed, density}."""
    try:
        with open(path, "rb") as fh:
            doc = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise MapError("%s: %s" % (path, e))
    _keys(doc, "top", "layout.toml")
    need(doc.get("format") == 1, "format: must be 1")
    name = doc.get("name")
    need(isinstance(name, str) and re.fullmatch(r'[ !#-\[\]-~]{1,20}', name),
         "name: the screen's name, 1 to 20 printable ASCII characters but \" and \\")
    need(doc.get("camera", "glade") == "glade", "camera: %r: the only camera is \"glade\"" % doc.get("camera"))
    ground = doc.get("ground", {})
    _keys(ground, "ground", "ground")
    rects = [_nums(r, 4, "ground.rects[%d]" % i) for i, r in enumerate(_list(ground, "rects", "ground.rects"))]
    ells = [_nums(e, 4, "ground.ellipses[%d]" % i, (2, 3))
            for i, e in enumerate(_list(ground, "ellipses", "ground.ellipses"))]
    need(rects or ells, "ground: needs rects or ellipses, the floor's shape")
    prims = []
    for i, p in enumerate(_list(doc, "prop", "prop")):
        w = "prop[%d]" % i
        _keys(p, "prop", w)
        need(p.get("material") in MATERIALS, "%s.material: %r: one of %s" % (w, p.get("material"), ", ".join(MATERIALS)))
        y0, y1 = _num(p.get("y0", 0), w + ".y0"), _num(p.get("y1", 0), w + ".y1")
        need(y1 > y0 >= 0, "%s: y1 (the top, above the floor) must be over y0 (the base, default 0)" % w)
        x, z = _nums(p.get("c"), 2, w + ".c")
        prim = dict(mat=p["material"], tone=0.5, group=p["material"])
        if p.get("kind") == "cyl":
            need(_num(p.get("r"), w + ".r") > 0, "%s.r: a cylinder's radius must be over 0" % w)
            prim.update(kind="cyl", c=(x, z), r=float(p["r"]), y0=-y1, y1=-y0)
        elif p.get("kind") in ("box", "ell"):
            rx, rz = _nums(p.get("r"), 2, w + ".r", (0, 1))
            prim.update(kind=p["kind"], c=(x, -(y0 + y1) / 2, z), r=(rx, (y1 - y0) / 2, rz))
        else:
            raise MapError("%s.kind: %r: one of box, cyl, ell" % (w, p.get("kind")))
        prims.append(prim)
    spawns = []                                       # (slot, name, x, z, facing, strip or None), doors and arrivals
    for i, d in enumerate(_list(doc, "door", "door")):
        w = "door[%d]" % i
        _keys(d, "door", w)
        _keys(d.get("spawn"), "spawn", w + ".spawn")
        cells = d.get("strip")
        need(isinstance(cells, list) and cells and all(isinstance(c, list) and len(c) == 2 and
                                                        all(isinstance(v, int) and 0 <= v <= 99 for v in c) for c in cells),
             "%s.strip: a list of [row, column] cells, each 0-99" % w)
        sp = d["spawn"]
        spawns.append((_int(d.get("slot"), w + ".slot", 0, 9), d.get("name", "door%s" % d.get("slot")),
                       _int(sp.get("x"), w + ".spawn.x", -XZ, XZ), _int(sp.get("z"), w + ".spawn.z", -XZ, XZ),
                       _int(sp.get("facing"), w + ".spawn.facing", 0, 4095), {tuple(c) for c in cells}))
    for i, a in enumerate(_list(doc, "arrival", "arrival")):
        w = "arrival[%d]" % i
        _keys(a, "arrival", w)
        spawns.append((_int(a.get("slot"), w + ".slot", 0, 9), a.get("name"), _int(a.get("x"), w + ".x", -XZ, XZ),
                       _int(a.get("z"), w + ".z", -XZ, XZ), _int(a.get("facing"), w + ".facing", 0, 4095), None))
    need(any(s[5] for s in spawns), "door: a screen needs at least one [[door]], its way out")
    spawns.sort()
    need([s[0] for s in spawns] == list(range(len(spawns))),
         "door, arrival: slots must be 0 to %d, once each (arrival n is warp slot n's spawn in map.toml)"
         % (len(spawns) - 1))
    for s in spawns:
        need(isinstance(s[1], str) and NAME.fullmatch(s[1]), "slot %d: name %r: a-z, 0-9 and _" % (s[0], s[1]))
    need(len({s[1] for s in spawns}) == len(spawns), "door, arrival: a name used twice")
    strips = [c for s in spawns if s[5] for c in s[5]]
    need(len(strips) == len(set(strips)), "door: two doors' strips share a cell")
    digimon = stock_names.keys("STOCK_DIGIMON")
    spots = []
    listed = _list(doc, "spot", "spot")
    need(len(listed) <= 8, "spot: at most 8 (the map-Digimon records)")
    for i, s in enumerate(listed):
        w = "spot[%d]" % i
        _keys(s, "spot", w)
        key = s.get("digimon")
        need(isinstance(key, str) and key.startswith("stock:digimon/") and key[14:] in digimon,
             "%s.digimon: %r: a stock Digimon key (a pack Digimon stands there by [[character]] in map.toml)" % (w, key))
        spots.append((_int(s.get("x"), w + ".x", -XZ, XZ), _int(s.get("z"), w + ".z", -XZ, XZ),
                      _int(s.get("facing"), w + ".facing", 0, 4095), _int(s.get("talk"), w + ".talk", *TALK),
                      digimon.index(key[14:])))
    need(len({s[3] for s in spots}) == len(spots), "spot: a talk id used twice")
    species = {s[4] for s in spots}
    need(len(species) <= 4, "spot: the spots have %d species: at most 4 share a screen (the game's model slots, "
         "docs/GAME.md 5.5)" % len(species))
    circuit = doc.get("circuit", {})
    _keys(circuit, "circuit", "circuit")
    return dict(name=name, rects=rects, ells=ells, prims=prims, spawns=spawns, spots=spots,
                seed=_int(circuit.get("seed", 1), "circuit.seed", 0, 2 ** 31 - 1),
                density=_int(circuit.get("density", 14), "circuit.density", *DENSITY))


def floor_fn(lay):
    def floor(x, z):
        m = np.zeros(np.shape(x), bool)
        for x0, z0, x1, z1 in lay["rects"]:
            m |= (x >= min(x0, x1)) & (x <= max(x0, x1)) & (z >= min(z0, z1)) & (z <= max(z0, z1))
        for cx, cz, rx, rz in lay["ells"]:
            m |= ((x - cx) / rx) ** 2 + ((z - cz) / rz) ** 2 <= 1
        return m
    return floor


def record(spot):
    """A spot's map-Digimon record (docs/GAME.md 3.8): followMode 2 (stands, turns to face a tamer within SPOT_RANGE),
    one wait step over 127 frames so it never walks, the talk id its section; a fight uses these stats and its first
    move (0x2E, every species has one). Flees east when beaten."""
    x, z, facing, talk, species = spot
    return struct.pack("<45h", species, 2, x, 0, z, 0, facing, 0, SPOT_RANGE, 0, talk, 1000, 2000, 1000, 2000,
                       200, 200, 200, 300, 300, 1, 1, 0x2E, 0xFF, 0xFF, 0xFF, 100, 0, 0, 0, 4900, 0, z,
                       1, 0, -1, -1, -1, -1, -1, -1, -1, 350, 0, z)


def screen(lay):
    floor = floor_fn(lay)
    warps = np.zeros((6, 10), np.int16)
    warps[4:, :] = -1                                 # targets: the [[exit]]s, written when the screen is served
    for slot, _, x, z, facing, _ in lay["spawns"]:
        warps[:4, slot] = (x, 0, z, facing)
    strips = {}
    for slot, _, _, _, _, cells in lay["spawns"]:
        if cells:
            m = np.zeros((100, 100), bool)
            m[tuple(np.array(sorted(cells)).T)] = True
            strips[110 + slot] = lambda x, z, m=m: m      # collision calls it on cell_grid(): [row, column]

    def albedo(x, z):
        col = np.zeros(np.shape(x) + (3,))
        col[:] = VOID_RGB
        col[floor(x, z)] = FLOOR_RGB
        return col
    return E.Screen(name="mapmaker", row=0, vp=VP, vr=VR, h=H_PROJ, grid=GRID, paint=PAINT, lights=LIGHTS,
                    labels=LABELS, ground=(0,), mats={m: 2 + i for i, m in enumerate(MATERIALS)},
                    flat=dict(MATERIALS, trace=C.FLAT_TRACE), fg_mats=(), painted_props=(), floor=floor, strips=strips,
                    warps=warps, records=[record(s) for s in lay["spots"]], albedo=albedo,
                    floor_label=lambda x, z: np.where(floor(x, z), 0, 1).astype(np.uint8))


# ---- the checks ----------------------------------------------------------------
def cell(x, z, what="a point"):
    """The collision cell (row, col) of world (x, z), refused off the 100 x 100 grid."""
    tx, tz = E.tile_of(x, z)
    need(0 <= tz < 100 and 0 <= tx < 100, "%s (%d, %d) is off the collision grid (x and z within -%d to %d)"
         % (what, x, z, XZ, XZ))
    return tz, tx


def reach(grid, start, blocked=()):
    """Cells reachable from `start` (row, col) over walkable cells, 4-connected, not entering `blocked`
    (gen_factory.reach)."""
    seen, todo, blocked = {start}, deque([start]), set(blocked)
    while todo:
        r, c = todo.popleft()
        for n in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
            if 0 <= n[0] < 100 and 0 <= n[1] < 100 and n not in seen and n not in blocked and grid[n] != 0x80:
                seen.add(n)
                todo.append(n)
    return seen


def partner_at(x, z, rot):
    """Where a warp puts the partner (gen_factory.partner_at, docs/GAME.md 3.7)."""
    if rot <= 0x200 or rot > 0xE00:
        return x, z + 200
    return (x + 200, z) if rot <= 0x600 else (x, z - 200) if rot <= 0xA00 else (x - 200, z)


def check_grid(lay, grid):
    """gen_factory.check_screen's rules for a layout: every spawn and the partner behind it on floor, 2 cells off every
    strip; every door keeps strip cells, each reachable from every arrival without crossing another door's strip (the
    tamer would warp out there); every spot on floor and off the spawn and partner cells. Returns warnings: strip cells
    lost off the floor or under a prop."""
    held = set()                                      # spawn and partner cells
    for slot, name, x, z, rot, _ in lay["spawns"]:
        r, c = cell(x, z, "arrival %s: its spawn" % name)
        need(grid[r, c] == 0, "arrival %s: its spawn (%d, %d), cell [%d, %d], is not walkable floor" % (name, x, z, r, c))
        px, pz = partner_at(x, z, rot)
        pc = cell(px, pz, "arrival %s: the partner's spot behind its spawn" % name)
        need(grid[pc] == 0, "arrival %s: the partner's spot (%d, %d) behind its spawn is not walkable floor"
             % (name, px, pz))
        held |= {(r, c), pc}
        near = grid[max(r - 2, 0):r + 3, max(c - 2, 0):c + 3]
        need(not ((near >= 110) & (near < 120)).any(), "arrival %s: its spawn must stay 2 cells off every door's strip"
             % name)
    warns = []
    strips = (grid >= 110) & (grid < 120)
    for slot, name, _, _, _, cells in lay["spawns"]:
        if not cells:
            continue
        live = set(zip(*np.nonzero(grid == 110 + slot)))
        need(live, "door %s: none of its strip cells is walkable floor (outside the floor or the frame, or under a prop)"
             % name)
        lost = sorted(cells - live)
        if lost:
            warns.append("door %s: strip cells %s are not walkable floor (outside the floor or the frame, or under a "
                         "prop) and do not lead out" % (name, ", ".join("[%d, %d]" % rc for rc in lost)))
        others = set(zip(*np.nonzero(strips & (grid != 110 + slot))))
        cut = [s[1] for s in lay["spawns"] if not live & reach(grid, cell(s[2], s[3]), others)]
        need(len(cut) < len(lay["spawns"]), "door %s: its strip is cut off from every arrival" % name)
        need(not cut, "door %s: its strip cannot be reached from arrival %s without crossing another door's strip"
             % (name, ", ".join(cut)))
    for i, (x, z, _, _, _) in enumerate(lay["spots"]):
        rc = cell(x, z, "spot[%d]" % i)
        need(grid[rc] == 0, "spot[%d]: (%d, %d) is not walkable floor" % (i, x, z))
        need(rc not in held, "spot[%d]: (%d, %d) stands on an arrival's spawn or partner cell" % (i, x, z))
    return warns


def gate_check(name, g):
    """newmap_circuit.check_gates' rules and messages, compared here so `python -O` (which drops asserts) still
    refuses (written as `not >=`, so a NaN, no trace pixels, fails too)."""
    need(g["iou"] >= C.MIN_GROUND_IOU, "%s does not match the scene (ground IoU %.3f < %.2f): repaint it"
         % (name, g["iou"], C.MIN_GROUND_IOU))
    need(g["share"] >= C.MIN_TRACE, "%s washed out the circuitry (%.1f%% of the floor's trace pixels read as trace, "
         "under %d%%): repaint it" % (name, 100 * g["share"], 100 * C.MIN_TRACE))
    need(g["lit"] >= C.MIN_LIT, "%s washed out the circuitry (%.1f%% of the floor's trace pixels read as trace "
         "standing %d over the paving, under %d%%): repaint it" % (name, 100 * g["lit"], C.TRACE_LIFT, 100 * C.MIN_LIT))


# ---- building --------------------------------------------------------------------
def scene(path):
    """(layout, screen, collision grid, traces, warnings): the geometry, from the layout alone, checked."""
    lay = load(path)
    scr = screen(lay)
    grid, _ = E.collision(scr, lay["prims"])          # nothing walked behind: no sprites
    warns = check_grid(lay, grid)
    traces = C.lay(grid == 0, seed=lay["seed"], count=lay["density"])
    return lay, scr, grid, traces, warns


def build(path, art=None):
    """The screen of the layout at `path`: {map, tfs, toml, script, gates, sha, warns, talks}; art: a painting over
    `guide`'s output."""
    lay, scr, grid, traces, warns = scene(path)
    prims = lay["prims"]
    if art is None:
        rgb = E.guide(scr, prims + traces)
    else:
        try:
            with Image.open(art) as im:
                img = im.convert("RGB")
        except OSError as e:
            raise MapError("%s: %s" % (art, e))
        need(img.size == (scr.pbw, scr.pbh), "%s: art must be %dx%d, the paint frame (guide's size), not %dx%d"
             % ((art, scr.pbw, scr.pbh) + img.size))
        rgb = np.asarray(img, np.float32)[scr.crop:scr.crop + scr.bh]
    idx, day = E.quantise(rgb, E.labels(C.gate_screen(scr), prims + traces))   # palette colours for the traces too
    shown = np.stack([(day & 31) << 3, ((day >> 5) & 31) << 3, ((day >> 10) & 31) << 3], -1)[idx].astype(np.float32)
    gates = C.gates(scr, prims, traces, shown)        # judged on what the game shows, the quantised day image
    gate_check(art or "the procedural art", gates)
    cluts = [day, E.tint(day, DUSK), E.tint(day, NIGHT)]
    return dict(map=E.build_map(scr, grid), tfs=E.build_tfs(scr, idx, cluts), toml=skeleton(lay, path),
                script=script_stub(lay, path), gates=gates, sha=C.layout_sha(traces), warns=warns,
                talks=[s[3] for s in lay["spots"]])


def skeleton(lay, path):
    """map.toml to start from: the arrivals by slot, an [[exit]] stub per door, a [save] stub, the spots as comments."""
    out = ["# Written by tools/mapmaker.py from %s; it is yours to edit (a rebuild never overwrites it)."
           % os.path.basename(path),
           "# screen.map and screen.tfs are the tool's: rebuild them after editing the layout, and keep the [[arrival]]s",
           "# below as the layout's doors and arrivals say (docs/CONTENT.md, \"Maps\" and \"Building a screen\").",
           "format = 1", 'name = "%s"' % lay["name"], "loading_name = 0",
           "time_of_day = true             # the TFS carries day, dusk and night palettes", "",
           "[music]", "font = 0", "bank = 0", "variant = 0", ""]
    for slot, name, x, z, facing, cells in lay["spawns"]:
        out += ["# slot %d: %s" % (slot, "door %s's spawn" % name if cells else "an arrival no door of this screen has"),
                "[[arrival]]", 'name = "%s"' % name, "x = %d" % x, "y = 0", "z = %d" % z, "facing = %d" % facing, ""]
    for slot, name, _, _, _, cells in lay["spawns"]:
        if cells:
            out += ["# door %s: where it leads (a stub: set to and arrival)" % name, "[[exit]]", "slot = %d" % slot,
                    'to = "stock:map/MAYO03"', 'arrival = "0"', ""]
    out += ["# where a card made here puts the player (a stub: the village)", "[save]", *SAVE_STUB, ""]
    for i, (x, z, facing, talk, species) in enumerate(lay["spots"]):
        out += ["# record %d: stock:digimon/%s at (%d, %d), facing %d; script.txt needs its `section talk %d`. To put"
                % (i, stock_names.keys("STOCK_DIGIMON")[species], x, z, facing, talk),
                "# another Digimon there: [[character]] with name, record = %d and digimon." % i, ""]
    return "\n".join(out)


def script_stub(lay, path):
    """script.txt to start from: the arrival and an empty talk section per spot (a record whose section is missing is a
    NULL script pointer, docs/GAME.md 3.9)."""
    digimon = stock_names.keys("STOCK_DIGIMON")
    out = ["# Written by tools/mapmaker.py from %s; it is yours to fill in (a rebuild never overwrites it). The map"
           % os.path.basename(path),
           "# script language is in docs/CONTENT.md, \"Map scripts\". Each spot's Digimon runs its talk section.",
           "section arrival", "end", ""]
    for i, (_, _, _, talk, species) in enumerate(lay["spots"]):
        out += ["# record %d: stock:digimon/%s" % (i, digimon[species]), "section talk %d" % talk, "end", ""]
    return "\n".join(out)


def missing_talks(text, talks):
    """The talk ids of `talks` that script text `text` has no `section talk <n>` for."""
    have = {int(n) for n in re.findall(r"(?m)^[ \t]*section[ \t]+talk[ \t]+(\d+)[ \t]*(?:#.*)?$", text)}
    return [t for t in talks if t not in have]


def arrivals_of(text):
    try:
        return [(a.get("name"), a.get("x"), a.get("z"), a.get("facing")) for a in tomllib.loads(text).get("arrival", [])]
    except tomllib.TOMLDecodeError:
        return None


# ---- the command line --------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write screen.map, screen.tfs and (if absent) map.toml and script.txt")
    b.add_argument("layout")
    b.add_argument("out")
    b.add_argument("--art")
    c = sub.add_parser("check", help="build in memory and report; with a folder, check its script.txt too")
    c.add_argument("layout")
    c.add_argument("out", nargs="?")
    c.add_argument("--art")
    g = sub.add_parser("guide", help="the painter's guide: the scene and its traces, 768 x 640")
    g.add_argument("layout")
    g.add_argument("png")
    a = ap.parse_args(argv)
    warn = lambda msg: print("mapmaker: WARN: %s" % msg)
    try:
        if a.cmd == "guide":
            lay, scr, _, traces, warns = scene(a.layout)
            for w in warns:
                warn(w)
            Image.fromarray(E.guide(scr, lay["prims"] + traces, frame=scr.paint).astype(np.uint8)).save(a.png)
            print("mapmaker: wrote %s (traces %s, numpy %s)" % (a.png, C.layout_sha(traces), np.__version__))
            return 0
        got = build(a.layout, a.art)
        for w in got["warns"]:
            warn(w)
        g = got["gates"]
        print("mapmaker: %s passes: ground IoU %.3f, trace %.1f%%, lit %.1f%% (traces %s, numpy %s)"
              % (a.art or "the procedural art", g["iou"], 100 * g["share"], 100 * g["lit"], got["sha"], np.__version__))
        script = os.path.join(a.out, "script.txt") if a.out else None
        if script and os.path.exists(script):
            with open(script, encoding="utf-8", errors="replace") as fh:
                for t in missing_talks(fh.read(), got["talks"]):
                    warn("%s has no `section talk %d` for its spot (talking to it would run no script)" % (script, t))
        if a.cmd == "build":
            os.makedirs(a.out, exist_ok=True)
            for name in ("screen.map", "screen.tfs"):
                with open(os.path.join(a.out, name), "wb") as fh:
                    fh.write(got[name[7:]])
            toml = os.path.join(a.out, "map.toml")
            if os.path.exists(toml):
                with open(toml, encoding="utf-8") as fh:
                    kept = arrivals_of(fh.read())
                print("mapmaker: kept %s" % toml)
                if kept != arrivals_of(got["toml"]):
                    warn("its [[arrival]]s are not the layout's doors and arrivals by slot: %s" % arrivals_of(got["toml"]))
            else:
                with open(toml, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(got["toml"])
            if os.path.exists(script):
                print("mapmaker: kept %s" % script)
            else:
                with open(script, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(got["script"])
            print("mapmaker: wrote %s" % a.out)
        return 0
    except MapError as e:
        print("mapmaker: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
