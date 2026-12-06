#!/usr/bin/env python3
"""Inlay the Black Market's circuit-board traces into the factory's and the glade's painted floors (Part 8 Phase D).

The traces are art only (newmap_circuit.py): the generators keep each screen's geometry on its layout art and accept a
circuit painting only if it equals the layout art outside newmap_circuit.band, a few px round the traces. So this
painter repaints that band and nothing else. Per screen, in the paint frame (768x640):

  1. the guide is the layout art with the traces pasted flat (FLAT_TRACE, the market's guide colour) at their pixels;
  2. Z-Image-Turbo alone (qwen seed 0, no Qwen pass) starts from the guide itself at step 5 of 8 (a seed's z_start)
     with the market's trace wording, masked (paint_newmap.masked) to the band grown by MASK_GROW:
     SetLatentNoiseMask works on the 8x smaller latent, where the band alone is under a cell. The Qwen-Image-Edit
     2511 pass (a nonzero qwen seed, 4 steps, then Z at step 4) is kept in the code but no shipped pick uses it;
  3. composite: out = layout * (1 - w) + painted * w, w = GaussianBlur(band, 1) * band, so outside the band out is the
     layout art exactly (and is set to it again after the tone step, whose Lab round trip is not lossless);
  4. the traces as painted (paint_market.painted_traces' rule, on the band) get their Lab a and b moved to TRACE_LAB,
     the plaza's cream, as the market's are;
  5. the market's gates (newmap_circuit.gates) on the backdrop crop: ground IoU, trace share, lit trace share.

The band inside the backdrop crop is newmap_circuit.band exactly; the paint frame's rows above and below the crop are
never shipped, and there it is the traces grown BAND px on scene ground. The glade's layout art already carries its
tone() and flecks, so tone() is not run again on the composite.

AFAC4 (the spike): with Qwen (seeds 1-3) the traces came out well drawn but Qwen and Z repainted the floor inside the
band in their own darker, smoother concrete, a visible sleeve round every bundle, and moved traces the band then cut
(seed 2 also made the pads glow). Z alone from step 3 redesigned the traces (diagonal hatching, blotches); Z alone from
step 5 keeps the layout's floor as its context, so the floor round the traces keeps its grain and tone and the traces
stay where the guide has them: seeds 1-6 at step 5 all pass (trace 75-82%, lit 56-67%); 6 has the cleanest matte
cream traces and round pads (3 left two traces as dark dotted lines). The glade and AFAC1-3 use the same recipe (Z alone
from step 5, seeds swept per screen); see the plan's Task 3 notes.

    py tools/paint_circuit.py --map factory|glade [--screen N]          writes <art>_circuit.png + .json
    py tools/paint_circuit.py --map factory --screen 4 --sweep 1:1,0:6:5  candidates (qwen:z[:z_start]) in
                                                                           <build>/newmap/circuit/<map>/<n>/

Seeds reproduce on the same models, ComfyUI and GPU; the chosen PNGs are committed, so building never needs the models.
Needs ComfyUI running or startable by the comfy.py client in --comfy.
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_factory as F  # noqa: E402
import gen_newmap as G  # noqa: E402
import newmap_circuit as C  # noqa: E402
import newmap_engine as E  # noqa: E402
import paint_factory as PF  # noqa: E402
import paint_newmap as P  # noqa: E402

FLOOR = dict(factory="worn concrete floor", glade="grass and bare earth")
LOOK = dict(factory=PF.LOOK,
            glade="pre-rendered 3D background from a 1999 PlayStation RPG: a grass clearing walled in by a dense forest")
QWEN_PROMPT = (
    "This is a finished video game screen seen from above at an angle, with thin pale cream lines drawn on its floor. "
    "Make those lines printed circuit board traces inlaid flush in the {floor}, in parallel bundles with rounded "
    "corners, each ending in a round solder pad, matte pale cream, not gold and not glowing, with the floor's own grain "
    "and grime right up to their edges. Keep every line and pad exactly where it is, and keep every other pixel and "
    "shape exactly as it is. No characters, no text.")
Z_PROMPT = (    # the market's trace wording (paint_market.Z_PROMPT)
    "Photorealistic {look}, seen from a high fixed camera. The {floor} is inlaid with pale cream printed circuit board "
    "traces: thin parallel lines in bundles turning at rounded right angles, each ending in a round solder pad, matte "
    "pale cream like old inlaid stone, not gold, not glowing, flush with the floor. Fine film grain. Same layout and "
    "shapes as the input picture.")
MASK_GROW = 11              # px (paint frame) the Z pass's denoise mask reaches past the band: two latent cells at WORK
# picked from sweeps by the gates and a look at the traces (zoomed): see the JSON next to each art
SEEDS = dict(factory={1: dict(qwen=0, z=3, z_start=5), 2: dict(qwen=0, z=2, z_start=5), 3: dict(qwen=0, z=3, z_start=5),
                      4: dict(qwen=0, z=6, z_start=5)},
             glade={1: dict(qwen=0, z=3, z_start=5)})


def screen(m, n):
    """(Screen, prims, traces, layout art (paint frame, uint8), layout art's painted map (backdrop crop), scene labels
    (paint frame), circuit art path, name)."""
    if m == "factory":
        i, scr = n - 1, F.SCREENS[n - 1]
        b = F.built(i, circuit=False)
        art = np.asarray(Image.open(F.ART % n).convert("RGB"))
        painted = F.painted_map(i, art[scr.crop:scr.crop + scr.bh].astype(np.float32))[0]
        return scr, b["prims"], b["traces"], art, painted, E.labels(scr, b["prims"], scr.paint), F.CIRCUIT_ART % n, \
            F.NAMES[i]
    scr, b = G.GLADE, G.build_screen(G.ART, None)
    art = np.asarray(Image.open(G.ART).convert("RGB"))
    painted = G.classify(art[scr.crop:scr.crop + scr.bh].astype(np.float32), b["lab_map"])
    return scr, b["prims"], b["traces"], art, painted, G.labels(b["prims"], scr.paint), G.CIRCUIT_ART, "glade"


def paint_band(scr, prims, traces, painted, lab_map):
    """The band in the paint frame: newmap_circuit.band in the backdrop crop, the traces grown BAND px on scene ground
    in the rows above and below it (never shipped)."""
    k = 2 * C.BAND + 1
    out = cv2.dilate(C.trace_pixels(scr, prims, traces, scr.paint).astype(np.uint8), np.ones((k, k), np.uint8)) \
        .astype(bool) & np.isin(lab_map, scr.ground)
    out[scr.crop:scr.crop + scr.bh] = C.band(scr, prims, traces, painted)
    return out


def prompts(m):
    return QWEN_PROMPT.format(floor=FLOOR[m]), Z_PROMPT.format(look=LOOK[m], floor=FLOOR[m])


def paint(comfy, work, guide_name, mask_name, m, seeds, cache):
    """Passes 2-3 -> the WORK-sized result's path; each pass once per seed per `cache`. Qwen seed 0: no Qwen pass, Z
    starts from the guide (the brief's fallback)."""
    q_prompt, z_prompt = prompts(m)
    tag = "%s_%s" % (m, os.path.basename(work))                     # unique names in ComfyUI's input folder
    q = os.path.join(work, "circuit_qwen_%s_%d.png" % (tag, seeds["qwen"]))
    z = os.path.join(work, "circuit_z_%s_%d_%d_s%d.png" % (tag, seeds["qwen"], seeds["z"], seeds["z_start"]))
    if q not in cache:
        if seeds["qwen"]:
            comfy.run(comfy.qwen_edit_graph(q_prompt, [guide_name], seeds["qwen"], *P.WORK), q, timeout=1800)
        else:
            Image.open(os.path.join(work, "circuit_guide_%s.png" % tag)).resize(P.WORK, Image.LANCZOS).save(q)
        cache[q] = comfy.upload(q)
    comfy.run(P.masked(comfy.zgraph(z_prompt, seeds["z"], *P.WORK, init=cache[q], start_step=seeds["z_start"]),
                       mask_name), z, timeout=1800)
    return z


def finish(layout, painted_path, band, scr):
    """Steps 4-5: the painting composited into the layout art inside the band, its traces toned. uint8."""
    rgb = np.asarray(Image.open(painted_path).convert("RGB").resize((scr.pbw, scr.pbh), Image.LANCZOS), np.float32)
    w = (cv2.GaussianBlur(band.astype(np.float32), (0, 0), 1) * band)[..., None]
    out = np.clip(layout * (1 - w) + rgb * w, 0, 255).astype(np.uint8)
    L = cv2.cvtColor(out, cv2.COLOR_RGB2LAB)[..., 0]                       # paint_market.painted_traces, on the band
    t = (np.clip((L.astype(np.float32) - cv2.medianBlur(L, 15)) / 30 - 0.3, 0, 1) * band)[..., None]
    if (t > 0.5).any():
        lab = cv2.cvtColor(out, cv2.COLOR_RGB2LAB).astype(np.float32)
        lab[..., 1:] += t * (C.TRACE_LAB[1:] - lab[t[..., 0] > 0.5][:, 1:].mean(0))
        out = cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)
    out[~band] = layout[~band]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", choices=("factory", "glade"), required=True)
    ap.add_argument("--build", default=os.path.join(F.ROOT, "build-debug"))
    ap.add_argument("--comfy", default=r"C:\Users\boura\projects\local design and assets studio",
                    help="folder holding the comfy.py ComfyUI client")
    ap.add_argument("--screen", type=int, choices=range(1, 5), help="the factory's screen (default: all with seeds)")
    ap.add_argument("--sweep", help="comma-separated qwen:z[:z_start] seeds (qwen 0: Z alone on the guide): write "
                    "candidates instead of the art")
    a = ap.parse_args()
    sys.path.insert(0, a.comfy)
    import comfy
    todo = ([a.screen] if a.screen else sorted(SEEDS["factory"])) if a.map == "factory" else [1]
    for n in todo:
        if not a.sweep and n not in SEEDS[a.map]:
            raise SystemExit("%s screen %d has no SEEDS entry: sweep it (--sweep) and pick first" % (a.map, n))
    comfy.start()
    cache = {}
    for n in todo:
        scr, prims, traces, layout, painted, lab_map, art_path, name = screen(a.map, n)
        work = os.path.join(a.build, "newmap", "circuit", a.map, str(n))
        os.makedirs(work, exist_ok=True)
        band = paint_band(scr, prims, traces, painted, lab_map)
        guide = layout.copy()
        guide[C.trace_pixels(scr, prims, traces, scr.paint)] = C.FLAT_TRACE
        guide_path, mask_path = (os.path.join(work, "circuit_%s_%s_%d.png" % (s, a.map, n)) for s in ("guide", "mask"))
        Image.fromarray(guide).save(guide_path)
        grow = 2 * MASK_GROW + 1
        mask = cv2.dilate(band.astype(np.uint8) * 255, np.ones((grow, grow), np.uint8))
        Image.fromarray(np.stack([cv2.resize(mask, P.WORK, interpolation=cv2.INTER_NEAREST)] * 3, -1)).save(mask_path)
        guide_name, mask_name = comfy.upload(guide_path), comfy.upload(mask_path)
        runs = [dict(zip(("qwen", "z", "z_start"), map(int, s.split(":")))) for s in a.sweep.split(",")] \
            if a.sweep else [SEEDS[a.map][n]]
        for seeds in runs:
            seeds = dict(dict(z_start=P.Z_START), **seeds)
            out = finish(layout, paint(comfy, work, guide_name, mask_name, a.map, seeds, cache), band, scr)
            assert (out[~band] == layout[~band]).all()
            g = C.gates(scr, prims, traces, out[scr.crop:scr.crop + scr.bh].astype(np.float32))
            path = os.path.join(work, "cand_q%(qwen)d_z%(z)d_s%(z_start)d.png" % seeds) if a.sweep else art_path
            Image.fromarray(out).save(path)
            print("%s: ground IoU %.3f, trace %.1f%%, lit %.1f%%" % (path, g["iou"], 100 * g["share"], 100 * g["lit"]),
                  flush=True)
            if a.sweep:
                continue
            C.check_gates(path, g)
            q_prompt, z_prompt = prompts(a.map)
            meta = dict(screen=n, name=name, seeds=seeds,
                        models=dict(z_image=comfy.Z_MODEL, **(dict(qwen=comfy.QWEN_EDIT, lora=comfy.QWEN_LIGHTNING)
                                                              if seeds["qwen"] else {})),
                        passes=dict(guide=dict(trace_rgb=C.FLAT_TRACE),
                                    qwen=dict(size=P.WORK, steps=4, prompt=q_prompt) if seeds["qwen"] else None,
                                    z=dict(size=P.WORK, start_step=seeds["z_start"], steps=8, prompt=z_prompt,
                                           mask=dict(band=C.BAND, grow=MASK_GROW))),
                        band=dict(px=C.BAND, blur=1, pixels=int(band.sum())), trace_tone=dict(lab=C.TRACE_LAB.tolist()),
                        ground_iou=round(g["iou"], 3), trace_share=round(g["share"], 3), trace_lit=round(g["lit"], 3),
                        numpy=np.__version__)
            with open(os.path.splitext(path)[0] + ".json", "w", newline="\n") as fh:
                json.dump(meta, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
