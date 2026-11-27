"""Tests for check_tracked_assets.py (unittest; temp git repos, synthetic discs)."""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path

TOOL = Path(__file__).with_name("check_tracked_assets.py")
REPO = TOOL.parent.parent
STOCK = REPO / "disc" / "Digimon World (USA).bin"
DW15 = REPO.parent / "dw15-release" / "patched" / "digimon_world_1_5_test1.bin"



class Case(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.dir = Path(self._t.name)
        self.repo = self.dir / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.secs = [os.urandom(2048) for _ in range(3)]
        self.disc = self.dir / "d.bin"
        self.disc.write_bytes(b"".join(b"\0" * 24 + s + b"\0" * 280 for s in self.secs))

    def tearDown(self):
        self._t.cleanup()

    def git(self, *a):
        subprocess.run(["git", "-C", str(self.repo), *a], check=True, capture_output=True)

    def add(self, rel, data):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        self.git("add", "-f", rel)

    def run_tool(self):
        r = subprocess.run([sys.executable, str(TOOL), "--disc", str(self.disc), "--repo", str(self.repo)],
                           capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_clean_repo_passes(self):
        self.add("a.txt", b"hello")
        self.assertEqual(self.run_tool()[0], 0)

    def test_tracked_mmd_fails(self):
        for ext in ("mmd", "efe", "vhb", "vab", "tim"):
            self.add(f"x/f.{ext}", b"x")
            code, out = self.run_tool()
            self.assertEqual(code, 1)
            self.assertIn(f"x/f.{ext}", out)
            self.assertIn("disc-derived asset type", out)
            self.git("rm", "-q", "-f", f"x/f.{ext}")

    def test_tracked_under_mods_packs_cache_generated_fails(self):
        for d in ("packs", "cache", "generated"):
            self.add(f"mods/{d}/f.txt", b"x")
            code, out = self.run_tool()
            self.assertEqual(code, 1)
            self.assertIn(f"mods/{d}/f.txt", out)
            self.git("rm", "-q", "-f", f"mods/{d}/f.txt")

    def test_synthetic_fixture_allowed(self):
        self.add("tests/x/a.synthetic.tim", os.urandom(5000))
        self.assertEqual(self.run_tool()[0], 0)

    def test_synthetic_fixture_with_disc_sector_fails(self):
        self.add("tests/x/a.synthetic.tim", os.urandom(2048) + self.secs[1])
        code, out = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn("a.synthetic.tim", out)
        self.assertIn("sector", out)

    def test_any_tracked_file_with_disc_sector_fails(self):
        self.add("notes.bin.txt", self.secs[0])
        code, out = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn("notes.bin.txt", out)

    def test_blank_sectors_ignored(self):
        blank = b"\0" * 2048
        one = b"\xff" * 2048
        two = b"\0\xff" * 1024
        self.disc.write_bytes(b"".join(b"\0" * 24 + s + b"\0" * 280 for s in (blank, one, two)))
        self.add("b.dat", blank + one + two)
        self.assertEqual(self.run_tool()[0], 0)

    def test_named_disc_missing_fails(self):
        self.add("a.txt", b"hello")
        gone = self.dir / "gone.bin"
        r = subprocess.run([sys.executable, str(TOOL), "--disc", str(self.disc), "--disc", str(gone), "--repo",
                            str(self.repo)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(str(gone), r.stdout + r.stderr)
        self.assertNotIn("ok:", r.stdout + r.stderr)

    def test_no_disc_scanned_says_so(self):
        """No --disc and neither default image beside a copy of the tool: clean, but it says nothing was scanned."""
        tool = self.dir / "tools" / TOOL.name
        tool.parent.mkdir()
        tool.write_bytes(TOOL.read_bytes())
        self.add("a.txt", b"hello")
        r = subprocess.run([sys.executable, "-B", str(tool), "--repo", str(self.repo)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "ok (no disc scanned)")
        code, out = self.run_tool()
        self.assertEqual((code, out.splitlines()[-1]), (0, "ok: no disc-derived assets tracked"))

    def test_real_repo_passes(self):
        discs = [d for d in (STOCK, DW15) if d.exists()]
        if len(discs) < 2:
            self.skipTest("disc image(s) missing: " + ", ".join(str(d) for d in (STOCK, DW15) if not d.exists()))
        args = [a for d in discs for a in ("--disc", str(d))]
        r = subprocess.run([sys.executable, str(TOOL), *args, "--repo", str(REPO)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
