"""Tests for tools/mapmaker.py, the public map builder (docs/CONTENT.md, "Building a screen: tools/mapmaker.py").

Build content_check first (cmake --build build-debug --target content_check), then:
    python tools/test_mapmaker.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from io import StringIO

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mapmaker  # noqa: E402
import newmap_circuit as C  # noqa: E402
import newmap_engine as E  # noqa: E402
from test_content_check import CHECK, run  # noqa: E402

FIXTURE = os.path.join(HERE, "testdata", "mapmaker", "layout.toml")
FILES = ("map.toml", "screen.map", "screen.tfs", "script.txt")


def quiet(*argv):
    """mapmaker.main's exit code and what it printed."""
    buf = StringIO()
    with redirect_stdout(buf):
        code = mapmaker.main(list(argv))
    return code, buf.getvalue()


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
            code, out, err = run(CHECK, "check", packs)           # the script.txt stub included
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
            lay, scr, _, _, _ = mapmaker.scene(FIXTURE)
            washed = os.path.join(tmp, "washed.png")
            Image.fromarray(E.guide(scr, lay["prims"], frame=scr.paint).astype(np.uint8)).save(washed)
            with self.assertRaises(mapmaker.MapError) as cm:
                mapmaker.build(FIXTURE, art=washed)
            self.assertIn("washed out the circuitry", str(cm.exception))
            self.assertRegex(str(cm.exception), r"\d+\.\d+%")
            self.assertEqual(mapmaker.main(["check", FIXTURE, "--art", washed]), 1)
            p = subprocess.run([sys.executable, "-O", os.path.join(HERE, "mapmaker.py"), "check", FIXTURE, "--art", washed],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)            # -O drops asserts, not the gates
            self.assertIn("washed out the circuitry", p.stderr)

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

    def test_skeleton_toml_and_script(self):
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
        # the script.txt stub: the arrival and the spot's talk section, and it compiles
        script = self.read("script.txt").decode("utf-8")
        self.assertIn("section arrival\nend\n", script)
        self.assertIn("section talk 5\nend\n", script)
        self.assertEqual(mapmaker.missing_talks(script, [5]), [])
        code, out, err = run(CHECK, "script", self.out)
        self.assertEqual(code, 0, (out, err))
        # a rebuild keeps a map.toml and a script.txt the modder wrote, and warns of a spot's missing talk section,
        # as check given the folder does
        keep = os.path.join(self.tmp, "keep")
        os.makedirs(keep)
        for name, text in (("map.toml", "# mine\n"), ("script.txt", "section arrival\nend\n")):
            with open(os.path.join(keep, name), "w", newline="\n") as fh:
                fh.write(text)
        code, printed = quiet("build", FIXTURE, keep)
        self.assertEqual(code, 0)
        self.assertEqual(self.read("map.toml", keep), b"# mine\n")
        self.assertEqual(self.read("script.txt", keep), b"section arrival\nend\n")
        self.assertEqual(self.read("screen.map", keep), self.read("screen.map"))
        want = "WARN: %s has no `section talk 5` for its spot" % os.path.join(keep, "script.txt")
        self.assertIn(want, printed)
        code, printed = quiet("check", FIXTURE, keep)
        self.assertEqual(code, 0)
        self.assertIn(want, printed)
        code, printed = quiet("check", FIXTURE, self.out)         # the stub has it: no warning
        self.assertEqual(code, 0)
        self.assertNotIn("WARN", printed)

    def test_reach_does_not_cross_strips(self):
        """A door reachable only across another door's strip is refused: the tamer warps out on the first strip.
        A corridor (columns 40-44, rows 40-60): arrival a, door a's strip across it, arrival b, door b's strip."""
        grid = np.full((100, 100), 0x80, np.uint8)
        grid[40:61, 40:45] = 0
        grid[50:52, 40:45] = 110
        grid[58:60, 40:45] = 111
        x = (42 - 50) * 100 + 50
        lay = dict(spots=[], spawns=[(0, "a", x, (50 - 43) * 100 - 50, 0, {(r, c) for r in (50, 51) for c in range(40, 45)}),
                                     (1, "b", x, (50 - 55) * 100 - 50, 0, {(r, c) for r in (58, 59) for c in range(40, 45)})])
        with self.assertRaises(mapmaker.MapError) as cm:
            mapmaker.check_grid(lay, grid)
        self.assertEqual(str(cm.exception), "door b: its strip cannot be reached from arrival a without crossing another "
                                            "door's strip")
        grid[50:52, 44] = 0                                # a lane past door a's strip: now both reach both
        lay["spawns"][0] = lay["spawns"][0][:5] + ({(r, c) for r in (50, 51) for c in range(40, 44)},)
        self.assertEqual(mapmaker.check_grid(lay, grid), [])

    def test_spots(self):
        """A spot may stand near an arrival (talking starts nothing by proximity) but not on a spawn or partner cell;
        at most 4 species share a screen (docs/GAME.md 5.5)."""
        with tempfile.TemporaryDirectory() as tmp:
            mapmaker.scene(layout_with(tmp, "x = 300\nz = 300", "x = 300\nz = -1500"))     # 300 from arrival resume
            for xz in ("x = 0\nz = -1500", "x = 0\nz = -1300"):                            # resume's cell, its partner's
                with self.assertRaises(mapmaker.MapError) as cm:
                    mapmaker.scene(layout_with(tmp, "x = 300\nz = 300", xz))
                self.assertIn("stands on an arrival's spawn or partner cell", str(cm.exception))
            five = "".join('\n[[spot]]\nx = %d\nz = 600\nfacing = 0\ntalk = %d\ndigimon = "stock:digimon/%s"\n'
                           % (-1200 + 400 * k, 6 + k, name)
                           for k, name in enumerate(("agumon", "gabumon", "patamon", "biyomon")))
            with self.assertRaises(mapmaker.MapError) as cm:
                mapmaker.load(layout_with(tmp, "[circuit]", five + "\n[circuit]"))
            self.assertIn("spot: the spots have 5 species: at most 4 share a screen", str(cm.exception))

    def test_lost_strip_cells_warned(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = layout_with(tmp, "strip = [[88, 46],", "strip = [[88, 10], [88, 46],")
            _, _, _, _, warns = mapmaker.scene(path)
            self.assertEqual(warns, ["door start: strip cells [88, 10] are not walkable floor (outside the floor or the "
                                     "frame, or under a prop) and do not lead out"])
            code, printed = quiet("check", path)
            self.assertEqual(code, 0)
            self.assertIn("WARN: door start: strip cells [88, 10]", printed)

    def test_gates_without_assert(self):
        """The gates are compared in mapmaker, so `python -O` (no asserts) still refuses; a NaN fails."""
        for g, want in ((dict(iou=0.5, share=1.0, lit=1.0), "ground IoU 0.500 < 0.75"),
                        (dict(iou=1.0, share=float("nan"), lit=1.0), "washed out the circuitry (nan%"),
                        (dict(iou=1.0, share=1.0, lit=0.1), "standing 20 over the paving, under 15%")):
            with self.assertRaises(mapmaker.MapError) as cm:
                mapmaker.gate_check("art.png", g)
            self.assertIn(want, str(cm.exception))
        mapmaker.gate_check("art.png", dict(iou=0.8, share=0.03, lit=0.15))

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
                    ("talk = 5", "talk = 13", "spot[0].talk: 13 is not 5 to 12"),
                    # refusals, not tracebacks
                    ("y1 = 400", 'y1 = "tall"', "prop[0].y1: 'tall' is not a number"),
                    ("x = 0\nz = -1500", "x = 5000\nz = -1500", "arrival[0].x: 5000 is not -4999 to 4999"),
                    ("x = 0\nz = -1500", "x = -5000\nz = -1500", "arrival[0].x: -5000 is not -4999 to 4999"),
                    ("rects = [[-2400, -4600, 2400, 1200]]", "rects = 3", "ground.rects: expected a list"),
                    ('camera = "glade"', 'camera = "glade"\nspot = 3', "spot: expected a list"),
                    ("[[0, 1200, 1800, 700]]", "[[0, 1200, 0, 700]]",
                     "ground.ellipses[0]: a radius or half size must be over 0")):
                text = None
                if new.endswith("spot = 3"):                       # the [[spot]] table goes, or the TOML is invalid
                    with open(layout_with(tmp, old, new), encoding="utf-8") as fh:
                        text = fh.read()
                    text = text[:text.index("[[spot]]")] + text[text.index("[circuit]"):]
                    with open(os.path.join(tmp, "layout.toml"), "w", encoding="utf-8", newline="\n") as fh:
                        fh.write(text)
                with self.assertRaises(mapmaker.MapError, msg=want) as cm:
                    mapmaker.load(os.path.join(tmp, "layout.toml") if text else layout_with(tmp, old, new))
                self.assertIn(want, str(cm.exception))
        with self.assertRaises(mapmaker.MapError) as cm:            # a partner cell past the grid's edge
            mapmaker.cell(4999 + 200, 0, "arrival e: the partner's spot behind its spawn")
        self.assertIn("arrival e: the partner's spot behind its spawn (5199, 0) is off the collision grid", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
