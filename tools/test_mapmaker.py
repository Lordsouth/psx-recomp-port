"""Tests for tools/mapmaker.py, the public map builder (docs/CONTENT.md, "Building a screen: tools/mapmaker.py").

Build content_check first (cmake --build build-debug --target content_check), then:
    python tools/test_mapmaker.py
"""
import json
import os
import re
import shutil
import sys
import tempfile
import tomllib
import unittest

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mapmaker  # noqa: E402
import newmap_circuit as C  # noqa: E402
import newmap_engine as E  # noqa: E402
from test_content_check import CHECK, run  # noqa: E402

FIXTURE = os.path.join(HERE, "testdata", "mapmaker", "layout.toml")
FILES = ("map.toml", "screen.map", "screen.tfs")


def layout_with(tmp, old, new):
    """The fixture with `old` replaced by `new`, written to tmp/layout.toml."""
    with open(FIXTURE, encoding="utf-8") as fh:
        text = fh.read()
    assert old in text, old
    path = os.path.join(tmp, "layout.toml")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace(old, new))
    return path


class Mapmaker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.out = os.path.join(cls.tmp, "a")
        cls.code = mapmaker.main(["build", FIXTURE, cls.out])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def read(self, name, folder=None):
        with open(os.path.join(folder or self.out, name), "rb") as fh:
            return fh.read()

    def test_build_fixture(self):
        self.assertEqual(self.code, 0)
        self.assertEqual(sorted(os.listdir(self.out)), sorted(FILES))
        tfs = self.read("screen.tfs")
        gw, gh, n = int.from_bytes(tfs[:2], "little"), int.from_bytes(tfs[2:4], "little"), int.from_bytes(tfs[4:8], "little")
        self.assertEqual((gw, gh, n), (6, 4, 3))           # the glade's grid; day, dusk and night palettes
        self.assertEqual(len(tfs), 8 + 512 * n + 16388 * gw * gh)
        with tempfile.TemporaryDirectory() as packs:       # the registry's own checks, on a pack holding the folder
            d = os.path.join(packs, "x", "maps", "a")
            shutil.copytree(self.out, d)
            with open(os.path.join(packs, "x", "pack.toml"), "w", newline="\n") as fh:
                fh.write('format = 1\nid = "x"\nversion = "1.0.0"\ncontent_system = "1.0"\n')
            with open(os.path.join(d, "script.txt"), "w", newline="\n") as fh:
                fh.write("section arrival\nend\n\nsection talk 5\nend\n")
            code, out, err = run(CHECK, "check", packs)
            self.assertEqual((code, out), (0, []), err)
            self.assertIn("map: x:map/a: 'Mapmaker test', screen.map %d B, screen.tfs %d B, 3 arrivals, 2 exits"
                          % (len(self.read("screen.map")), len(tfs)), err)

    def test_unreachable_door_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            # the west door's strip on an island of floor west of the hall, five void cells from it
            path = layout_with(tmp, "ellipses = [[0, 1200, 1800, 700]]\n",
                               "ellipses = [[0, 1200, 1800, 700], [-3150, -1200, 250, 250]]\n")
            with open(path, encoding="utf-8") as fh:
                text = fh.read().replace(
                    "[[60, 26], [60, 27], [61, 26], [61, 27], [62, 26], [62, 27], [63, 26], [63, 27]]",
                    "[[61, 18], [61, 19], [62, 18], [62, 19]]")
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            with self.assertRaises(mapmaker.MapError) as cm:
                mapmaker.build(path)
            self.assertIn("door west", str(cm.exception))
            self.assertIn("cut off from every arrival", str(cm.exception))
            self.assertEqual(mapmaker.main(["check", path]), 1)

    def test_art_without_circuitry_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            flat = os.path.join(tmp, "flat.png")
            Image.new("RGB", (768, 640), (36, 72, 56)).save(flat)
            with self.assertRaises(mapmaker.MapError) as cm:
                mapmaker.build(FIXTURE, art=flat)
            self.assertIn(flat, str(cm.exception))
            self.assertRegex(str(cm.exception), r"\d+\.\d+")       # the gate's numbers
            # the guide rendered without its traces: the ground matches, the circuitry is not there
            lay, scr, _, _ = mapmaker.scene(FIXTURE)
            washed = os.path.join(tmp, "washed.png")
            Image.fromarray(E.guide(scr, lay["prims"], frame=scr.paint).astype(np.uint8)).save(washed)
            with self.assertRaises(mapmaker.MapError) as cm:
                mapmaker.build(FIXTURE, art=washed)
            self.assertIn("washed out the circuitry", str(cm.exception))
            self.assertRegex(str(cm.exception), r"\d+\.\d+%")
            self.assertEqual(mapmaker.main(["check", FIXTURE, "--art", washed]), 1)

    def test_guide_as_art_passes(self):
        """The painter's guide itself is art that passes: the --art path end to end."""
        with tempfile.TemporaryDirectory() as tmp:
            guide = os.path.join(tmp, "guide.png")
            self.assertEqual(mapmaker.main(["guide", FIXTURE, guide]), 0)
            with Image.open(guide) as im:
                self.assertEqual(im.size, (768, 640))
            got = mapmaker.build(FIXTURE, art=guide)
            C.check_gates("guide", got["gates"])
            self.assertEqual(mapmaker.main(["check", FIXTURE, "--art", guide]), 0)

    def test_procedural_passes(self):
        got = mapmaker.build(FIXTURE)
        C.check_gates("procedural", got["gates"])
        self.assertGreaterEqual(got["gates"]["iou"], C.MIN_GROUND_IOU)
        self.assertEqual(mapmaker.main(["check", FIXTURE]), 0)
        with tempfile.TemporaryDirectory() as tmp:     # the density range's ends pass too
            for d in mapmaker.DENSITY:
                C.check_gates("density %d" % d, mapmaker.build(layout_with(tmp, "density = 14", "density = %d" % d))["gates"])

    def test_skeleton_toml(self):
        text = self.read("map.toml").decode("utf-8")
        doc = tomllib.loads(text)
        code, out, err = run(CHECK, "schema", "map")
        self.assertEqual(code, 0, err)
        import jsonschema
        jsonschema.validate(doc, json.loads("\n".join(out)))
        self.assertEqual([a["name"] for a in doc["arrival"]], ["start", "west", "resume"])   # by slot: 0, 1, 2
        self.assertEqual([(a["x"], a["y"], a["z"], a["facing"]) for a in doc["arrival"]],
                         [(-100, 0, -3500, 2048), (-1700, 0, -1150, 3072), (0, 0, -1500, 0)])
        self.assertEqual([e["slot"] for e in doc["exit"]], [0, 1])       # one stub per door
        self.assertTrue(all(e["to"].startswith("stock:map/") for e in doc["exit"]))
        self.assertEqual(set(doc["save"]), {"host", "exit", "spawn"})
        self.assertTrue(doc["time_of_day"])                              # the TFS carries dusk and night
        # a rebuild keeps a map.toml the modder edited
        keep = os.path.join(self.tmp, "keep")
        os.makedirs(keep)
        with open(os.path.join(keep, "map.toml"), "w", newline="\n") as fh:
            fh.write("# mine\n")
        self.assertEqual(mapmaker.main(["build", FIXTURE, keep]), 0)
        self.assertEqual(self.read("map.toml", keep), b"# mine\n")
        self.assertEqual(self.read("screen.map", keep), self.read("screen.map"))

    def test_deterministic(self):
        b = os.path.join(self.tmp, "b")
        self.assertEqual(mapmaker.main(["build", FIXTURE, b]), 0)
        for name in FILES:
            self.assertEqual(self.read(name, b), self.read(name), name)

    def test_layout_errors(self):
        """Unknown keys, a slot gap, a pack Digimon on a spot and a density outside the range are refused by name."""
        with tempfile.TemporaryDirectory() as tmp:
            for old, new, want in (
                    ('camera = "glade"', 'camera = "glade"\ncolour = 1', "layout.toml: unknown key 'colour'"),
                    ('camera = "glade"', 'camera = "market"', "camera: 'market': the only camera is \"glade\""),
                    ("slot = 2", "slot = 3", "slots must be 0 to 2"),
                    ("stock:digimon/koromon", "x:digimon/koromon", "spot[0].digimon: 'x:digimon/koromon'"),
                    ("density = 14", "density = 99", "circuit.density: 99 is not 4 to 40"),
                    ('material = "metal"', 'material = "glass"', "prop[0].material: 'glass'"),
                    ("talk = 5", "talk = 13", "spot[0].talk: 13 is not 5 to 12")):
                with self.assertRaises(mapmaker.MapError, msg=want) as cm:
                    mapmaker.load(layout_with(tmp, old, new))
                self.assertIn(want, str(cm.exception))


if __name__ == "__main__":
    unittest.main()
