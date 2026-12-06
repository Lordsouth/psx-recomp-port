"""Circuitry for the port's own maps (Part 8 Phase D): the Black Market's floor traces and art gates (gen_market.py),
for the glade (gen_newmap.py) and the factory (gen_factory.py).

The market lays bundles of thin parallel traces over its open floor (after File City's plaza paving) and its painted
art must show them (MIN_TRACE, MIN_LIT). Here the traces are art only. Each screen's geometry (classify, collision,
foreground sprites, sprite order) stays on its layout art; the traces are laid on cells that geometry leaves walkable;
and a circuit painting may differ from the layout art only in band(), a few px round them. So it can change the
backdrop's pixels, the palette and the sprites' texels, and nothing a character walks on.

`trace` is label 6 on a gate-only copy of the screen (gate_screen), never on the screen itself: foreground_pixels reads
labels 1 and 2 (water, foliage), and the screen's own classify fits must not move. Only the floor traces are laid: the
gate judges the floor, and the market's wall plates would widen the band onto walls.

Kept apart from gen_market, which imports gen_factory at the top (gen_factory importing it back would load a second
gen_factory). test_circuitry.py proves floor_bundle builds gen_market.trace's floor prims and the constants are the
market's (and paint_market's TRACE_LAB).
"""
import dataclasses
import hashlib

import numpy as np

import newmap_engine as E

TRACE_W, TRACE_GAP, PAD_R = 30, 90, 40   # a trace's width, a bundle's pitch, a round pad's radius
BEND_R = 150                          # the bundle's middle line bends on this radius; the others share its centre
MIN_GROUND_IOU = 0.75                 # painted art must show ground where the scene has ground (the traces included)
MIN_TRACE = 0.03                      # of the scene's trace pixels the art must show as trace ...
MIN_LIT, TRACE_LIFT = 0.15, 20        # ... and show as trace standing TRACE_LIFT (L) over the 15 px median round it
TRACE_ERODE = 3                       # classify fits the 3-5 px traces on a 3 px erosion (the default 9 erases them)
TRACE_LAB = np.array([190.0, 127.0, 147.0])   # the plaza's cream, OpenCV Lab: what the painter tones traces to
FLAT_TRACE = (196, 186, 150)          # the traces' flat colour, as the market's guide draws them
BAND = 4                              # px round the traces the painter may change
TRACE = 6                             # the trace label, on the gate screen only
TRIES = 20000                         # lay's draws, as circuit()'s


def _box(x, z, w, d, h):
    """gen_factory.box(x, z, w, d, h, "trace"): the same dict, built here."""
    return dict(kind="box", c=(x, -(0.0 + h / 2), z), r=(w / 2, h / 2, d / 2), mat="trace", tone=0.5, group="trace")


def floor_bundle(pts, n=3, stagger=0):
    """gen_market.trace("floor", pts, n, stagger): n parallel thin traces through the corners `pts` (x, z; right-angle
    turns), each leg a box raised 2 off the floor, each bend a quarter arc of small squares (the lines' arcs concentric),
    each end a round pad of three crossed squares. With `stagger`, line k ends k * stagger short."""
    def pad(a, b):
        return [_box(a, b, *wh, 2) for wh in np.array(((2, 1.2), (1.2, 2), (1.7, 1.7))) * PAD_R]
    legs = list(zip(pts, pts[1:]))
    assert all(a0 == a1 or b0 == b1 for (a0, b0), (a1, b1) in legs), "a trace turns at right angles"
    assert all(abs(a1 - a0) + abs(b1 - b0) >= 2 * BEND_R for (a0, b0), (a1, b1) in legs[1:-1]), "a leg holds two bends"
    unit = [np.sign((a1 - a0, b1 - b0)) for (a0, b0), (a1, b1) in legs]
    left = [np.array((-v[1], v[0])) for v in unit]
    out = []
    for k in range(n):
        d = (k - (n - 1) / 2) * TRACE_GAP
        at = np.array(pts[0], float) + d * left[0]
        for j in range(1, len(pts) - 1):            # a bend: straight to its first tangent point, then the arc
            u, v = unit[j - 1], unit[j]
            c = np.array(pts[j], float) - u * BEND_R + v * BEND_R     # the middle line's centre, shared by all
            r = BEND_R - d * float(left[j - 1] @ v)                   # inside the turn: smaller
            t1 = c - v * r
            out.append(_box(*(at + t1) / 2, abs(t1[0] - at[0]) + TRACE_W, abs(t1[1] - at[1]) + TRACE_W, 2))
            steps = max(2, int(np.ceil(r * np.pi / 2 / (0.6 * TRACE_W))))
            out += [_box(*(c + r * (-v * np.cos(th) + u * np.sin(th))), TRACE_W, TRACE_W, 2)
                    for th in np.linspace(0, np.pi / 2, steps + 1)]
            at = c + u * r
        end = np.array(pts[-1], float) + d * left[-1] - unit[-1] * k * stagger
        out.append(_box(*(at + end) / 2, abs(end[0] - at[0]) + TRACE_W, abs(end[1] - at[1]) + TRACE_W, 2))
        out += pad(*(np.array(pts[0], float) + d * left[0])) + pad(*end)
    return out


def lay(walkable, seed, count):
    """gen_market.circuit on a given walkable mask (100x100, rows z as tile_of): `count` bundles laid at random (the
    seed fixed per screen), 1-4 lines, straight, an L or an S, the pads often staggered; each lies, with 50 to spare, on
    free cells, and 150 clear of every other. The draws are circuit()'s, in its order, but for the start point: one
    walkable cell centre drawn from the whole mask instead of the hall's fixed ranges. circuit() stops on its prim
    count reaching `count` (rarely exact, so it runs all its draws); this counts bundles, as its docstring means."""
    x, z = E.cell_grid()
    near = lambda cx, cz, rx, rz, grow: (np.abs(x - cx) <= rx + grow) & (np.abs(z - cz) <= rz + grow)
    free, cells = walkable.copy(), np.argwhere(walkable)
    rng, out, laid = np.random.default_rng(seed), [], 0
    for _ in range(TRIES):
        if laid == count:
            break
        n, stagger = int(rng.choice((1, 2, 3, 3, 4))), int(rng.choice((0, 60)))
        lens = 50 * rng.integers(8, 26, size=int(rng.choice((1, 2, 2, 3, 3))))   # one leg, an L or an S
        d0 = np.array(((1, 0), (-1, 0), (0, 1), (0, -1))[rng.integers(4)])
        d1 = d0[::-1] * rng.choice((-1, 1))
        tz, tx = cells[rng.integers(len(cells))]
        pts = [np.array(E.cell_centre(tx, tz))]     # cell centres are on the market's 50 grid already
        for k, length in enumerate(lens):
            pts.append(pts[-1] + (d0, d1)[k % 2] * length)
        w = (n - 1) / 2 * TRACE_GAP + PAD_R
        rects = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, abs(b[0] - a[0]) / 2 + w, abs(b[1] - a[1]) / 2 + w)
                 for a, b in zip(pts, pts[1:])]
        if all(free[near(*r, 50)].all() and near(*r, 50).any() for r in rects):
            for r in rects:
                free &= ~near(*r, 150)
            out += floor_bundle([tuple(int(v) for v in q) for q in pts], n, stagger)
            laid += 1
    return out


def layout_sha(traces):
    """The layout's identity, as gen_market.scene hashes circuit(): sha256 of the prims' centres and radii, rounded,
    first 16 hex digits. Pinned per screen, because the circuit art is painted over it and numpy's Generator stream is
    not promised stable across versions (laid with numpy 2.4.4)."""
    return hashlib.sha256(np.array([list(q["c"]) + list(q["r"]) for q in traces], np.float64).round(3)
                          .tobytes()).hexdigest()[:16]


def gate_screen(scr):
    """scr with `trace` appended as label TRACE, a ground label: the gates' copy, never the generator's own."""
    assert len(scr.labels) == TRACE, "%s: the trace label goes after the screen's six" % scr.name
    return dataclasses.replace(scr, labels=scr.labels + ("trace",), mats=dict(scr.mats, trace=TRACE),
                               ground=scr.ground + (TRACE,))


def trace_pixels(scr, prims, traces, frame=None):
    """The backdrop pixels (or `frame`'s) where the scene, with `traces` after its prims, shows a trace."""
    return E.labels(gate_screen(scr), list(prims) + list(traces), frame) == TRACE


def gates(scr, prims, traces, rgb):
    """gen_market.painted_map on the gate screen: what the art (backdrop crop) shows per pixel (classify, the trace
    fitted on a TRACE_ERODE erosion), the IoU of its ground with the scene's, the share of the scene's trace pixels it
    shows as trace, and the share it shows as trace standing TRACE_LIFT over the paving round it (the contrast a
    washed-out painting loses, which the classifier alone reads through)."""
    import cv2
    gate = gate_screen(scr)
    lab = E.labels(gate, list(prims) + list(traces))
    painted = E.classify(gate, rgb, lab, {TRACE: TRACE_ERODE})
    gl, pg = np.isin(lab, gate.ground), np.isin(painted, gate.ground)
    L = cv2.cvtColor(np.clip(rgb, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB)[..., 0]
    lit = L.astype(np.float32) - cv2.medianBlur(L, 15) >= TRACE_LIFT
    t = lab == TRACE
    return dict(iou=float((gl & pg).sum() / (gl | pg).sum()), share=float((painted[t] == TRACE).mean()),
                lit=float(((painted == TRACE) & lit)[t].mean()), painted=painted)


def check_gates(name, g):
    """The market's art checks, its messages (written as >= so a NaN, no trace pixels, fails too)."""
    assert g["iou"] >= MIN_GROUND_IOU, "%s does not match the scene (ground IoU %.3f < %.2f): repaint it" \
        % (name, g["iou"], MIN_GROUND_IOU)
    assert g["share"] >= MIN_TRACE, "%s washed out the circuitry (%.1f%% of the floor's trace pixels read as trace, " \
        "under %d%%): repaint it" % (name, 100 * g["share"], 100 * MIN_TRACE)
    assert g["lit"] >= MIN_LIT, "%s washed out the circuitry (%.1f%% of the floor's trace pixels read as trace " \
        "standing %d over the paving, under %d%%): repaint it" % (name, 100 * g["lit"], TRACE_LIFT, 100 * MIN_LIT)


def band(scr, prims, traces, layout_painted):
    """The pixels (backdrop crop) a circuit painting may change: the trace pixels grown BAND px (a 2 * BAND + 1
    square), inside the ground the layout art shows shrunk 2 px, so the band never reaches a prop, a sprite's pixels or
    the floor's edge, and the geometry classified from the layout art holds for the circuit art."""
    import cv2
    k = 2 * BAND + 1
    near = cv2.dilate(trace_pixels(scr, prims, traces).astype(np.uint8), np.ones((k, k), np.uint8))
    ground = cv2.erode(np.isin(layout_painted, scr.ground).astype(np.uint8), np.ones((5, 5), np.uint8))
    return (near & ground).astype(bool)
