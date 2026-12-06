"""Circuitry for the port's maps (Part 8 Phase D): the traces and gates are the market's, and a circuit painting changes
the backdrop's pixels and nothing else.

    $PY -m unittest tools.test_circuitry -v

The base build (no circuit art) must be byte for byte the package as committed before Phase D (BASE); once circuit art
is committed, the shipped files may differ from the base build only in the TFS's palettes and tiles and the TIMs' CLUT
and texels, and the art only inside newmap_circuit.band. The layout art, with no traces in it, must fail MIN_LIT: the
control that the gate cannot pass on the classifier alone.
"""
import functools
import hashlib
import os
import struct
import subprocess
import sys
import unittest

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # plain names: tools.gen_factory would be a second copy
import gen_factory as F  # noqa: E402
import gen_market as M  # noqa: E402
import gen_newmap as G  # noqa: E402
import newmap_circuit as C  # noqa: E402
import paint_market as PM  # noqa: E402

ROOT = F.ROOT
BASE = "01c2ff4"                      # the last commit before Phase D
PKGS = "mods/preloaded/packages/"
FOLDERS = ["dw.newmaps.factory/1.0.0/factory-pack/maps/afac%d" % (i + 1) for i in range(4)] + \
          ["dw.newmaps/1.0.0/glade-pack/maps/glade"]
PACKS = ("dw.newmaps.factory/1.0.0/factory-pack/pack.toml", "dw.newmaps/1.0.0/glade-pack/pack.toml")
# sha256 of `git show BASE:<folder>/screen.map` and screen.tfs (the glade's padded across MGEN17's sectors)
BASE_SHA = (("80e4e7f4f2ffdad08bcbd8e03a1a5ee9af796ed1e2a567f419a90d20761bd554",
             "c3f31e9e5fb5b9f250d1f6940d16ab55bbec9fbd7463a07b62d5740dd5db1108"),
            ("3010baf33aba0fa912ab39f66714ed37cd80191f602a7fb540fd2fc960eec678",
             "c2529de48bc70bd90061dcd7307e33b7db8d156bcdc8f76cd8aacaafc05091e5"),
            ("c95e8624cac0eee2efef33219c7dc28d3fc3b314b8051105b97c090e46f9608a",
             "99cf632a77194cfda53c8a8046e6bee36c88a5fbe3cede09532dbf437ca5a4d8"),
            ("b342cf7fa735e6f826131f4b2c5e6b4c17b57b26fb21828c0638ec6c049b6b45",
             "d5cb786079d4524e408b97a28d15c90507137681be24c276e06e6452bd93a64e"),
            ("858369ce8d5e3def667db4306889673d0e40a48a1b31a7af1c0b51a302519b74",
             "11a3c9fbf3743f9452f9808266dbe524477924b120ec23f4008bf15288a130d8"))
GLADE_SCRIPT_SHA = "1b5f642c1218e2de1751479ac64e8aeb565f407ca95fc25751bac3fac0181d30"   # test_content_check's pin


def sha(b):
    return hashlib.sha256(b).hexdigest()


def at_base(path):
    return subprocess.run(["git", "show", "%s:%s" % (BASE, path)], cwd=ROOT, capture_output=True, check=True).stdout


@functools.lru_cache(None)
def glade(circuit):
    return G.build_screen(G.ART, G.CIRCUIT_ART if circuit else None)


def screens():
    """Per screen: (name, Screen, layout art, circuit art, build(circuit) -> (map, tfs, result) as shipped)."""
    out = [(F.NAMES[i], F.SCREENS[i], F.ART % (i + 1), F.CIRCUIT_ART % (i + 1),
            lambda c, i=i: (F.built(i, circuit=c)["map"], F.built(i, circuit=c)["tfs"], F.built(i, circuit=c)))
           for i in range(4)]
    return out + [("glade", G.GLADE, G.ART, G.CIRCUIT_ART, lambda c: G.padded(glade(c)["map"], glade(c)["tfs"]) + (glade(c),))]


def crop(scr, path):
    return np.asarray(Image.open(path).convert("RGB"), np.float32)[scr.crop:scr.crop + scr.bh]


def scene(k):
    """Screen k's prims and its layout art's painted map (as its generator classifies it)."""
    if k < 4:
        return F.SCENES[k]()[0], F.painted_map(k, crop(F.SCREENS[k], F.ART % (k + 1)))[0]
    return glade(False)["prims"], G.classify(crop(G.GLADE, G.ART), glade(False)["lab_map"])


def map_skeleton(b):
    """A MAP with its TIMs' CLUT (bytes 20:532) and texels (after the second header, 544 on) zeroed: blocks are the
    setup, the TIMs, the objects (with TIMs), the entities and the collision."""
    b = bytearray(b)
    n = struct.unpack_from("<i", b)[0] // 4
    offs = struct.unpack_from("<%di" % n, b)
    for k in range(1, n - 3):
        t, end = offs[k], offs[k + 1]
        b[t + 20:t + 532] = bytes(512)
        b[t + 544:end] = bytes(end - t - 544)
    return bytes(b)


def tfs_skeleton(b):
    """A TFS with its CLUTs and tile texels zeroed: the header and each tile's coordinates stay."""
    gw, gh, nc = struct.unpack_from("<HHi", b)
    b, at = bytearray(b), 8 + 512 * nc
    b[8:at] = bytes(512 * nc)
    for _ in range(gw * gh):
        b[at + 4:at + 16388] = bytes(16384)
        at += 16388
    return bytes(b)


class Circuitry(unittest.TestCase):
    def test_bundle_is_the_markets(self):
        for pts in ([(-2300, -3400), (-2300, -2000), (-300, -2000)],
                    [(-200, -600), (-200, 200), (-600, 200), (-600, 1000)]):
            for n, stagger in ((3, 0), (4, 60), (1, 0)):
                self.assertEqual(C.floor_bundle(pts, n, stagger), M.trace("floor", pts, n, stagger), (pts, n, stagger))

    def test_gates_are_the_markets(self):
        for k in ("MIN_TRACE", "MIN_LIT", "TRACE_LIFT", "TRACE_W", "TRACE_GAP", "PAD_R", "BEND_R"):
            self.assertEqual(getattr(C, k), getattr(M, k), k)
        self.assertEqual(C.TRACE_ERODE, M.TRACE_ERODE[1])
        self.assertEqual(C.MIN_GROUND_IOU, F.MIN_GROUND_IOU)
        self.assertEqual(C.MIN_GROUND_IOU, G.MIN_GROUND_IOU)
        np.testing.assert_array_equal(C.TRACE_LAB, PM.TRACE_LAB)
        self.assertEqual(C.FLAT_TRACE, M.FLAT["trace"])

    def test_base_build_is_unchanged(self):
        for (name, _, _, _, build), want in zip(screens(), BASE_SHA):
            mapb, tfsb, _ = build(False)
            self.assertEqual((sha(mapb), sha(tfsb)), want, name)

    def test_only_art_changed(self):
        if not any(os.path.exists(s[3]) for s in screens()):
            self.skipTest("no circuit art yet")
        for (name, _, _, _, build), folder in zip(screens(), FOLDERS):
            mapb, tfsb, _ = build(False)
            with open(os.path.join(ROOT, PKGS + folder, "screen.map"), "rb") as f:
                cur_map = f.read()
            with open(os.path.join(ROOT, PKGS + folder, "screen.tfs"), "rb") as f:
                cur_tfs = f.read()
            self.assertEqual(map_skeleton(cur_map), map_skeleton(mapb), name + ": the MAP changed outside the TIM art")
            self.assertEqual(tfs_skeleton(cur_tfs), tfs_skeleton(tfsb), name + ": the TFS changed outside its art")
            for f in ("map.toml", "script.txt"):
                with open(os.path.join(ROOT, PKGS + folder, f), "rb") as fh:
                    self.assertEqual(fh.read(), at_base(PKGS + folder + "/" + f), "%s: %s" % (name, f))
        for p in PACKS:
            with open(os.path.join(ROOT, PKGS + p), "rb") as fh:
                self.assertEqual(fh.read(), at_base(PKGS + p), p)
        import test_content_check as TCC             # the glade script as compiled (the old package's glade.dg), where
        if not os.path.isfile(TCC.CHECK):            # content_check runs; the script.txt bytes are pinned above anyway
            self.skipTest("the glade script compile check needs content_check, which is not built (%s)" % TCC.CHECK)
        code, out, _ = TCC.run(TCC.CHECK, "script", os.path.join(ROOT, PKGS + FOLDERS[4]))
        self.assertEqual(code, 0, "content_check failed or did not start (exit %s; 0xC0000135: a DLL it needs is not "
                         "found): %s" % (code, out))
        self.assertEqual(sha(bytes.fromhex(out[0])), GLADE_SCRIPT_SHA)

    def test_layout_art_fails_the_gate(self):
        """The layout art has no traces: gated on each screen's traces it must fail MIN_LIT, and not vacuously (classify
        fits no class under 200 px of eroded mask, which would fail every painting)."""
        for k, (name, scr, art, _, build) in enumerate(screens()):
            traces, prims = build(False)[2]["traces"], scene(k)[0]
            t = C.trace_pixels(scr, prims, traces)
            kern = np.ones((C.TRACE_ERODE, C.TRACE_ERODE), np.uint8)
            self.assertGreaterEqual(cv2.erode(t.astype(np.uint8), kern).sum(), 200, name + ": too few trace pixels")
            g = C.gates(scr, prims, traces, crop(scr, art))
            self.assertLess(g["lit"], C.MIN_LIT, "%s: the layout art passes MIN_LIT (%.3f)" % (name, g["lit"]))

    def test_circuit_art_differs_only_in_the_band(self):
        done = 0
        for k, (name, scr, art, circuit_art, build) in enumerate(screens()):
            if not os.path.exists(circuit_art):
                continue
            prims, painted = scene(k)
            outside = ~C.band(scr, prims, build(False)[2]["traces"], painted)
            self.assertTrue((crop(scr, circuit_art)[outside] == crop(scr, art)[outside]).all(),
                            name + ": the circuit art differs from the layout art outside the band")
            done += 1
        if not done:
            self.skipTest("no circuit art yet")


if __name__ == "__main__":
    unittest.main()
