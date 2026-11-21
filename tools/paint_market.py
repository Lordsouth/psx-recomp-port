#!/usr/bin/env python3
"""Paint the Black Market's five flat guides into finished pre-rendered-CG art with local models.

The factory's recipe (paint_factory.py), on gen_market.py's scenes. Each guide and its label map are rendered here, in
the paint frame (768x640; gen_market crops the 768x512 backdrop from it):

  1. Qwen-Image-Edit 2511 reads the guide as a blockout and renders a detailed 3D scene, keeping every outline;
  2. Z-Image-Turbo img2img entering at step 4 of 8 repaints that with real materials (paint_newmap.passes_12);
  3. the factory's concrete texture is laid on the painted floor in the camera's perspective, except on the floor's
     traces, which keep the painter's strokes (the texture step blurs what it covers, and a trace is 3-5 px wide);
  4. the colour statistics are pulled half way toward the stock interiors' Lab mean/std (paint_factory.INTERIOR_LAB);
  5. the traces as painted are toned to the plaza's cream (TRACE_LAB: their Lab a and b only).

The circuitry is the owner's standing rule: printed-circuit traces inlaid in the floor, as in File City's plaza (pale
traces in grey paving, parallel bundles, rounded right-angle turns, round pads), and circuit-board panels on the walls.
The guide carries them (gen_market.trace, circuit), the prompts name them, and gen_market fails art whose classifier
reads under MIN_TRACE of the floor's trace pixels as trace.

    py tools/paint_market.py [--screen N]                writes art/newmaps/market_<n>.png + .json
    py tools/paint_market.py --screen N --sweep 1:1,2:2  candidates (qwen:z seeds) in <build>/newmap/market/paint/

Seeds reproduce on the same models, ComfyUI and GPU; the chosen PNGs are committed, so building the screens never
needs the models. Needs ComfyUI running or startable by the comfy.py client in --comfy.
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_market as M  # noqa: E402
import newmap_engine as E  # noqa: E402
import paint_factory as PF  # noqa: E402
import paint_newmap as P  # noqa: E402

HIDEOUT = ("pre-rendered 1999 PlayStation field-map CG, thugs' hideout in a derelict server vault, printed circuit board "
           "traces inlaid in the stone floor, pale traces in parallel bundles with rounded corners and round solder "
           "pads, circuit board panels on the walls, cables coming out of the floor, loot crates, dim lamps, no people")
ROOM = ("pre-rendered 1999 PlayStation field-map CG, a shady back-room black market behind a curtain, counter and "
        "shelves of odd goods, printed circuit board traces inlaid in the floor with round solder pads, circuit board "
        "panels on the walls, no people")
QWEN_PROMPT = (
    "This is a rough colour blockout of a video game screen seen from above at an angle. Render it as a finished, "
    "detailed 3D scene: {look}. The light grey floor with dark seams is worn grey stone paving; the thin pale cream "
    "lines on it are printed circuit board traces inlaid flush in the stone, in parallel bundles with rounded corners, "
    "each ending in a round solder pad: keep every trace and pad exactly where it is, matte pale cream (not gold, not "
    "glowing) and clearly visible, "
    "like the circuit paving of a town square. {props}the dark blocks along the sides and the back are the walls, with "
    "circuit board panels (the dark plates with pale traces) and cables on them{door}; the near-black is darkness "
    "beyond the walls. The open floor stays open and flat, with nothing added on it. Keep the outline, size and "
    "position of every shape exactly; only replace the flat colours with detailed realistic materials. No characters, "
    "no text.")
Z_PROMPT = (
    "Photorealistic {look}, seen from a high fixed camera. Grey stone paving inlaid with pale cream printed circuit "
    "board traces: thin parallel lines in bundles turning at rounded right angles, each ending in a round solder pad, "
    "matte pale cream like old inlaid stone, not gold, not glowing, flush with the stone, all over the floor. "
    "{props}dark walls with circuit board panels and cables{door}. Dim lamps, dusty air, muted greys, fine film grain. "
    "Same layout and shapes as the input picture.")
PROPS = {  # (Qwen, Z): what the screen's props are
    "hideout": ("The dark slate blocks are server racks with small status lights; the orange-brown boxes are loot "
                "crates; ", "Old server racks, loot crates, "),
    "room": ("The dark slate blocks are shelves crowded with odd goods; the brown block at the back is a wooden shop "
             "counter; the tall dark panel at the back right is a heavy curtain; the orange-brown boxes are crates; ",
             "Shelves of odd goods, a wooden counter, a heavy curtain, crates, "),
}
# "a lit doorway" (the factory's words) came out blown to white on every BMHD1 seed, which the classifier reads as wall
# and so cuts the way on; the factory's reason for "lit" stands (a dark doorway reads as wall too), so the doorway is
# told to carry the same paving at the room's own light
DOOR = (", and an open doorway where the back wall has a gap, the same grey stone paving running on through it, lit "
        "like the room, not brighter", " and an open doorway with the same stone paving running through it")
# the plaza's traces (TWNB06, pixels 45 over the 15 px median of the paving, OpenCV Lab): a warm cream. The painter's
# came out a greener gold (about 186 119 155), so their a and b are moved to these; a handful of numbers, no pixel
TRACE_LAB = np.array([190.0, 127.0, 147.0])
# picked from sweeps of seeds 1-4 per screen (qwen:z equal) by the art checks, the trace share and a look
SEEDS = {1: dict(qwen=2, z=2), 2: dict(qwen=1, z=1), 3: dict(qwen=3, z=3), 4: dict(qwen=3, z=3), 5: dict(qwen=3, z=3)}


def prompts(n):
    """(Qwen prompt, Z prompt) for screen n."""
    room = n - 1 == M.ROOM
    look, (pq, pz) = (ROOM, PROPS["room"]) if room else (HIDEOUT, PROPS["hideout"])
    door = M.SCENES[n - 1]()[1] is not None
    return (QWEN_PROMPT.format(look=look, props=pq, door=DOOR[0] if door else ""),
            Z_PROMPT.format(look=look, props=pz, door=DOOR[1] if door else ""))


def paint(comfy, work, tex_dir, guide_name, lab_map, n, seeds, cache):
    """Screen n's guide (an input-folder name) -> finished paint-frame RGB (uint8). Passes and texture are cached."""
    scr = M.SCREENS[n - 1]
    z = P.passes_12(comfy, work, guide_name, seeds, cache, *prompts(n))
    rgb = np.asarray(Image.open(z).convert("RGB").resize((scr.pbw, scr.pbh), Image.LANCZOS), np.float32)
    layer = (0, P.texture(comfy, tex_dir, "concrete", *PF.TEXTURES["concrete"], cache), PF.TEXEL["concrete"],
             PF.DETAIL["concrete"])
    out = P.texture_ground(rgb, lab_map, [layer], scr)
    w = painted_traces(rgb, lab_map)[..., None]                         # the traces keep the painter's strokes
    graded = P.grade(np.clip(out * (1 - w) + rgb * w, 0, 255), PF.GRADE, PF.INTERIOR_LAB)
    lab = cv2.cvtColor(graded, cv2.COLOR_RGB2LAB).astype(np.float32)    # and are toned to the plaza's cream
    lab[..., 1:] += w * (TRACE_LAB[1:] - lab[w[..., 0] > 0.5][:, 1:].mean(0))
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)


def painted_traces(rgb, lab_map):
    """Soft mask of the traces as painted (the painter moves a few) on scene ground: lighter than the paving round."""
    L = cv2.cvtColor(np.clip(rgb, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB)[..., 0]
    lift = L.astype(np.float32) - cv2.medianBlur(L, 15)
    return np.clip(lift / 30 - 0.3, 0, 1) * np.isin(lab_map, M.GROUND)


def checks(n, rgb):
    """gen_market's ground IoU, trace share and lit trace share on the backdrop crop of paint-frame art."""
    scr = M.SCREENS[n - 1]
    _, iou, share, lit = M.painted_map(n - 1, rgb[scr.crop:scr.crop + scr.bh].astype(np.float32))
    return float(iou), float(share), float(lit)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", default=os.path.join(M.ROOT, "build-debug"))
    ap.add_argument("--comfy", default=r"C:\Users\boura\projects\local design and assets studio",
                    help="folder holding the comfy.py ComfyUI client")
    ap.add_argument("--screen", type=int, choices=range(1, 6), help="one screen (default: all five)")
    ap.add_argument("--sweep", help="comma-separated qwen:z seed pairs: write candidates instead of the art")
    a = ap.parse_args()
    sys.path.insert(0, a.comfy)
    import comfy
    comfy.start()
    prev = os.path.join(a.build, "newmap", "market", "paint")
    cache = {}
    for n in [a.screen] if a.screen else range(1, 6):
        scr, prims = M.SCREENS[n - 1], M.SCENES[n - 1]()[0]
        work = os.path.join(prev, str(n))
        os.makedirs(work, exist_ok=True)
        guide = os.path.join(work, "market_guide_%d.png" % n)
        Image.fromarray(E.guide(scr, prims, frame=scr.paint).astype(np.uint8)).save(guide)
        lab_map = M.scene_labels(n - 1, scr.paint)
        guide_name = comfy.upload(guide)
        pairs = [tuple(map(int, s.split(":"))) for s in a.sweep.split(",")] if a.sweep else \
            [(SEEDS[n]["qwen"], SEEDS[n]["z"])]
        for q, zs in pairs:
            seeds = dict(qwen=q, z=zs)
            rgb = paint(comfy, work, prev, guide_name, lab_map, n, seeds, cache)
            iou, share, lit = checks(n, rgb)
            out = os.path.join(work, "cand_q%d_z%d.png" % (q, zs)) if a.sweep else M.ART % n
            os.makedirs(os.path.dirname(out), exist_ok=True)
            Image.fromarray(rgb).save(out)
            print("%s: ground IoU %.3f, trace %.1f%%, lit %.1f%%" % (out, iou, 100 * share, 100 * lit), flush=True)
            if a.sweep:
                continue
            q_prompt, z_prompt = prompts(n)
            meta = dict(screen=n, name=M.NAMES[n - 1], seeds=seeds,
                        models=dict(qwen=comfy.QWEN_EDIT, lora=comfy.QWEN_LIGHTNING, z_image=comfy.Z_MODEL),
                        passes=dict(qwen=dict(size=P.WORK, steps=4, prompt=q_prompt),
                                    z=dict(size=P.WORK, start_step=P.Z_START, steps=8, prompt=z_prompt),
                                    textures=dict(concrete=dict(seed=PF.TEXTURES["concrete"][1],
                                                                prompt=PF.TEXTURES["concrete"][0], label="floor",
                                                                texel=PF.TEXEL["concrete"],
                                                                detail=PF.DETAIL["concrete"]))),
                        grade=dict(strength=PF.GRADE, lab_mean=PF.INTERIOR_LAB[0].tolist(),
                                   lab_std=PF.INTERIOR_LAB[1].tolist()),
                        trace_tone=dict(lab=TRACE_LAB.tolist()), ground_iou=round(iou, 3), trace_share=round(share, 3),
                        trace_lit=round(lit, 3), numpy=np.__version__)
            with open(os.path.splitext(out)[0] + ".json", "w", newline="\n") as fh:
                json.dump(meta, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
