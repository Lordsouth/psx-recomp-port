"""THE INVARIANT check of check_mod_collisions.py on a tiny fake manifest pair: no disc, no decomp symbols.

  python tools/test_check_mod_collisions.py
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_mod_collisions as c  # noqa: E402

MANIFEST = """format_version = 14
id = "%s"
version = "1.0.0"
name = "Fake"

[[feature]]
id = "f"
name = "F"

[[patch]]
feature = "f"
target = "main_exe"
address = 0x%08X
expected = "00 00 00 00"
replace = "01 00 00 00"
"""
WRAP = "function override fake:wrap"
HOOKED = {0x80100000: WRAP}
SYMBOLS = {"main": [(0x80100000, "wrapped"), (0x80100040, "after")]}   # wrapped runs 0x80100000..0x8010003F


class Invariant(unittest.TestCase):
    def patches(self, pairs):
        with tempfile.TemporaryDirectory() as d:
            for pkg, at in pairs:
                os.makedirs(os.path.join(d, pkg, "1.0.0"))
                with open(os.path.join(d, pkg, "1.0.0", "manifest.toml"), "w", encoding="utf-8") as f:
                    f.write(MANIFEST % (pkg, at))
            return c.load_patches(True, [d])

    def test_patch_inside_an_overridden_function_fails_and_outside_passes(self):
        ranges = c.function_ranges(HOOKED, SYMBOLS)
        self.assertEqual(ranges, [("main", 0x80100000, 0x80100040, WRAP, "wrapped")])
        bad, ok = c.invariant_violations(self.patches([("in.mod", 0x8010003C), ("out.mod", 0x80100040)]), ranges,
                                         None, allow=set())
        self.assertEqual([(p["pkg"], at) for p, at, _ in bad], [("in.mod", ("main", 0x8010003C))])
        self.assertEqual(ok, [])
        bad, ok = c.invariant_violations(self.patches([("out.mod", 0x80100040)]), ranges, None, allow=set())
        self.assertEqual((bad, ok), ([], []))

    def test_allow_list_names_the_hook_and_the_package(self):
        ranges = c.function_ranges(HOOKED, SYMBOLS)
        pats = self.patches([("in.mod", 0x80100000), ("other.mod", 0x80100010)])
        bad, ok = c.invariant_violations(pats, ranges, None, allow={(WRAP, "in.mod"): None})
        self.assertEqual([p["pkg"] for p, _, _ in ok], ["in.mod"])
        self.assertEqual([p["pkg"] for p, _, _ in bad], ["other.mod"])

    def test_a_read_the_site_entry_allows_only_its_address(self):
        """The shipped player_menu entry allows Save Anywhere's word at 0x800B95A4 alone: another dw.vanilla.qol patch
        inside tickPlayerMenu, or one that runs past that word, is one the replacement ignores, so it fails."""
        hook = "function override dw.content:player_menu"
        ranges = c.function_ranges({0x800B94D4: hook}, {"main": [(0x800B94D4, "tickPlayerMenu"), (0x800B9800, "x")]})
        bad, ok = c.invariant_violations(self.patches([("dw.vanilla.qol", 0x800B95A4)]), ranges, None)
        self.assertEqual(([at for _, at, _ in ok], bad), ([("main", 0x800B95A4)], []))
        bad, ok = c.invariant_violations(self.patches([("dw.vanilla.qol", 0x800B95A8)]), ranges, None)
        self.assertEqual(([at for _, at, _ in bad], ok), ([("main", 0x800B95A8)], []))
        wide = dict(self.patches([("dw.vanilla.qol", 0x800B95A4)])[0])   # 8 bytes from the word: past it, so it fails
        wide["hi"] = wide["lo"] + 8
        bad, ok = c.invariant_violations([wide], ranges, None)
        self.assertEqual(([at for _, at, _ in bad], ok), ([("main", 0x800B95A4)], []))

    def test_a_hook_it_cannot_place_fails_the_check(self):
        """A hooked function no symbol file starts (or a file's last symbol) is named and fails the check, never
        dropped: its body could hold a patch nobody looked for."""
        import contextlib
        import io
        hooked = {**HOOKED, 0x80300000: "exit hook", 0x80100040: "replace hook"}   # nowhere; the last symbol
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = c.invariant_report(self.patches([("out.mod", 0x80100040)]), hooked, SYMBOLS, None)
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn("UNPLACED: hooked function 0x80300000 (exit hook)", out.getvalue())
        self.assertIn("UNPLACED: hooked function 0x80100040 (replace hook)", out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(c.invariant_report(self.patches([("out.mod", 0x80100040)]), HOOKED, SYMBOLS, None), 0)

    def test_disc_patch_is_placed_in_its_overlay(self):
        """A disc_user patch lands at its overlay's load address; an overlay hook counts only in its own overlay."""
        files = [(1000 * 2048, 1000 * 2048 + 0x10000, "STD_REL.BIN"), (2000 * 2048, 2000 * 2048 + 0x10000, "VS_REL.BIN")]
        ranges = c.function_ranges({0x8005D550: WRAP}, {"STD_REL.BIN": [(0x8005D550, "std_fn"), (0x8005D7A8, "x")],
                                                        "VS_REL.BIN": [(0x8005D000, "vs_fn"), (0x8005E000, "y")]})
        self.assertEqual(ranges, [("STD_REL.BIN", 0x8005D550, 0x8005D7A8, WRAP, "std_fn")])
        std = {"target": "disc_user", "lo": 1000 * 2048 + 0x8005D5B0 - 0x80052AE0, "pkg": "p", "feature": "f"}
        vs = dict(std, lo=2000 * 2048 + 0x8005D5B0 - 0x80052AE0)
        for p in (std, vs):
            p["hi"] = p["lo"] + 4
        bad, _ = c.invariant_violations([std, vs], ranges, files, allow=set())
        self.assertEqual([at for _, at, _ in bad], [("STD_REL.BIN", 0x8005D5B0)])

    def test_the_damage_wraps_are_allowed_each_by_its_own_entry(self):
        """dw.content's three damage wraps (registered by the port) each hold a dw.core patch: the shipped ALLOW passes
        all three; without one entry the check fails, naming that function."""
        import contextlib
        import io
        from unittest import mock
        import gen_content_core as g
        fns = {"BTL_REL.BIN": (0x8005BEB8, "BTL_calculateDamage", "damage_btl"),
               "STD_REL.BIN": (0x80063EA0, "STD_calculateDamage", "damage_std"),
               "VS_REL.BIN": (0x8005BB24, "VS_rollAttackOutcome", "damage_vs")}
        hooked = g.hooked_functions()
        for _f, (at, _n, oid) in fns.items():
            self.assertEqual(hooked.get(at), "function override dw.content:" + oid)
        files, symbols, pats = [], {}, []
        for k, (f, (at, name, _oid)) in enumerate(sorted(fns.items())):
            lba = 1000 * (k + 1)
            files.append((lba * 2048, lba * 2048 + 0x40000, f))
            symbols[f] = [(at, name), (at + 0x100, "next")]
            p = {"target": "disc_user", "lo": lba * 2048 + at + 0x64 - 0x80052AE0, "pkg": "dw.core", "feature": "core"}
            p["hi"] = p["lo"] + 4
            pats.append(p)
        mine = {at: hooked[at] for at, _n, _o in fns.values()}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(c.invariant_report(pats, mine, symbols, files), 0, out.getvalue())
        self.assertEqual(out.getvalue().count("  allowed: dw.core / core"), 3, out.getvalue())
        for at, name, oid in fns.values():
            with mock.patch.dict(c.ALLOW):
                del c.ALLOW[("function override dw.content:" + oid, "dw.core")]
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(c.invariant_report(pats, mine, symbols, files), 1, out.getvalue())
                bad = out.getvalue().split("VIOLATION")[1]
                self.assertIn(name, bad)
                self.assertEqual(sum(n in bad for _a, n, _o in fns.values()), 1, bad)


# Rows 0x00-0x70 of MOVE_DATA and MOVE_NAMES: content_move_lend.cpp lends 0x00-0x39 to pack moves and
# content_finisher.cpp lends 0x3A-0x70 to pack finishers for each fight, and both put every row back to the disc's at
# the fight's end, so a manifest patching them would be undone (or fight the lend).
LENT_ROWS = [("MOVE_DATA", 0x8012623C, 0x8012623C + 16 * 0x71),
             ("MOVE_NAMES", 0x80126054, 0x80126054 + 4 * 0x71)]


def lent_row_hits(patches, exe=None):
    """The patches writing a byte of LENT_ROWS: a main_exe patch by address, a disc_user one inside SLUS_010.32
    (exe: the (start, end) of its bytes on the disc) by its offset there + MAIN_BASE.
    -> [(table, package, address)]."""
    out = []
    for p in patches:
        lo, hi = p["lo"], p["hi"]
        if p["target"] == "disc_user" and exe and exe[0] <= lo < exe[1]:
            lo, hi = lo - exe[0] + c.MAIN_BASE, hi - exe[0] + c.MAIN_BASE
        elif p["target"] != "main_exe":
            continue
        out += [(name, p["pkg"], lo) for name, a, b in LENT_ROWS if lo < b and hi > a]
    return out


class LentRows(unittest.TestCase):
    def test_the_rule_catches_a_patch_in_the_rows(self):
        pats = Invariant.patches(self, [("in.mod", 0x8012623C + 16 * 0x70 + 12),
                                        ("names.mod", 0x80126054 + 4 * 0x3A),
                                        ("move.mod", 0x8012623C + 16 * 0x10),
                                        ("name0.mod", 0x80126054),
                                        ("before.mod", 0x80126054 - 4),
                                        ("after.mod", 0x80126054 + 4 * 0x71),
                                        ("past.mod", 0x8012623C + 16 * 0x71)])
        self.assertEqual(sorted((t, pkg) for t, pkg, _a in lent_row_hits(pats)),
                         [("MOVE_DATA", "in.mod"), ("MOVE_DATA", "move.mod"), ("MOVE_NAMES", "name0.mod"),
                          ("MOVE_NAMES", "names.mod")])
        at = 5000 + 0x8012623C + 16 * 0x40 - c.MAIN_BASE        # a disc_user patch of the executable at 5000
        disc = [{"target": "disc_user", "lo": at, "pkg": "d", "feature": "f"}]
        disc[0]["hi"] = disc[0]["lo"] + 4
        self.assertEqual([t for t, _p, _a in lent_row_hits(disc, (5000, 5000 + 0x100000))], ["MOVE_DATA"])
        self.assertEqual(lent_row_hits(disc), [])

    def test_no_manifest_patches_the_lent_rows(self):
        """Every manifest, shipped or not; a disc_user patch of the executable too when the disc is here."""
        exe, disc = None, os.path.join(c.ROOT, "disc", "Digimon World (USA).bin")
        if os.path.exists(disc):
            from dw_tables import Disc
            lba, size = Disc(disc).files["SLUS_010.32"]
            exe = (lba * 2048, lba * 2048 + size)
        self.assertEqual(lent_row_hits(c.load_patches(True), exe), [])


class OverrideAddresses(unittest.TestCase):
    """gen_content_core.override_addresses: an override's #define resolves in its own file first."""

    def test_same_name_in_two_files_keeps_each_files_value(self):
        import gen_content_core as g
        reg = 'psx_mod_register_function_override("%s", FN_TICK, f, w, 4, 0);\n'
        src = {"chart.cpp": "#define FN_TICK 0x800B94D4u\n" + reg % "dw.content:player_menu",
               "moves.cpp": "#define FN_TICK 0x800B8F54u\n" + reg % "dw.content:tech_tick"}
        self.assertEqual(sorted(g.override_addresses(src)),
                         [("dw.content:player_menu", 0x800B94D4), ("dw.content:tech_tick", 0x800B8F54)])

    def test_name_from_another_file_must_be_unambiguous(self):
        import gen_content_core as g
        src = {"a.h": "#define FN_X 0x80100000u\n", "b.h": "#define FN_X 0x80100040u\n",
               "c.cpp": 'psx_mod_register_function_override("p:c", FN_X, f, w, 4, 0);\n'}
        with self.assertRaises(AssertionError):
            g.override_addresses(src)
        del src["b.h"]
        self.assertEqual(g.override_addresses(src), [("p:c", 0x80100000)])

    def test_the_ports_overrides_each_have_their_own_address(self):
        """Every override the port registers, each at a function of its own: tickPlayerMenu and tickDigimonMenu both."""
        import gen_content_core as g
        hooked = g.hooked_functions()
        self.assertEqual(hooked.get(0x800B94D4), "function override dw.content:player_menu")
        for a, oid in ((0x800B8F54, "tech_tick"), (0x800BA4D4, "tech_slot"), (0x800BA654, "tech_equip"),
                       (0x800BF4FC, "tech_selected"), (0x800BFCB4, "tech_box"), (0x800E5EB4, "has_move"),
                       (0x800E5F14, "learn_move")):
            self.assertEqual(hooked.get(a), "function override dw.content:" + oid)

if __name__ == "__main__":
    unittest.main()
