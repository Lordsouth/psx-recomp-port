"""Tests for content_check, the pack validator (docs/CONTENT.md).

Build first:  cmake --build build-debug --target content_check content_check_test
Run:          python tools/test_content_check.py
Each tests/content/<case>/ is a packs folder (what <exe>/mods/packs holds).
CONTENT_CHECK_DIR overrides where the two executables are looked for.
"""
import filecmp
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
FIX = os.path.join(ROOT, "tests", "content")
BIN = os.environ.get("CONTENT_CHECK_DIR", os.path.join(ROOT, "build-debug"))
EXE = ".exe" if os.name == "nt" else ""
CHECK = os.path.join(BIN, "content_check" + EXE)
CHECK_TEST = os.path.join(BIN, "content_check_test" + EXE)

DIGIMON_REQUIRED = {"format", "name", "level", "type", "special", "radius", "height", "weight",
                    "moves", "raise", "training_anims", "model", "texture"}


def run(exe, *args):
    if not os.path.isfile(exe):
        raise AssertionError("%s is not built (cmake --build build-debug --target content_check content_check_test)"
                             % exe)
    p = subprocess.run([exe] + list(args), capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout.splitlines(), p.stderr


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def check(case, exe=CHECK):
    return run(exe, "check", os.path.join(FIX, case))


class Check(unittest.TestCase):
    def test_good(self):
        code, out, err = check("good")
        self.assertEqual(code, 0, out + [err])

    def test_bad_type(self):
        code, out, _ = check("bad_type")
        self.assertEqual(code, 1)
        self.assertEqual(len(out), 1, out)
        self.assertTrue(out[0].startswith("bad_type/digimon/x/digimon.toml:level: "), out)

    def test_bad_key_top_and_nested(self):
        code, out, _ = check("bad_key")
        self.assertEqual(code, 1)
        self.assertEqual(out, ["k/digimon/x/digimon.toml:colour: unknown key",
                               "k/digimon/x/digimon.toml:stats.luck: unknown key"])

    def test_missing_field(self):
        code, out, _ = check("missing_field")
        self.assertEqual(code, 1)
        self.assertEqual(out, ["m/digimon/x/digimon.toml:name: missing required field"])

    def test_future_version(self):
        code, out, _ = check("future_version")
        self.assertEqual(code, 1)
        self.assertEqual(out, ["f1/pack.toml:content_system: needs content system 2.0, this port has 1.0",
                               "f2/pack.toml:content_system: needs content system 1.1, this port has 1.0"])

    def test_dup_key(self):
        code, out, _ = check("dup_key")
        self.assertEqual(code, 1)
        self.assertEqual(out, ["a/pack.toml:id: pack id 'same.pack' is also used by: b",
                               "b/pack.toml:id: pack id 'same.pack' is also used by: a"])

    def test_bad_values(self):
        code, out, _ = check("bad_values")
        self.assertEqual(code, 1)
        where = "v/digimon/x/digimon.toml:"
        fields = [line[len(where):].split(":")[0] for line in out]
        self.assertTrue(all(line.startswith(where) for line in out), out)
        # one line per problem, every problem in the file reported
        self.assertEqual(sorted(fields), ["model", "moves", "special", "stats.hp", "texture"], out)

    def test_bad_key_chars(self):
        code, out, _ = check("bad_key_chars")
        self.assertEqual(code, 1)
        where = "c/digimon/x/digimon.toml:evolution.into"
        self.assertEqual([line.split(": ")[0] for line in out], [where + "[%d]" % i for i in range(4)], out)

    def test_missing_folder_is_no_packs(self):
        code, out, _ = run(CHECK, "check", os.path.join(FIX, "does_not_exist"))
        self.assertEqual(code, 0, out)


def copy_good(tmp, edit=None, pack_edit=None):
    """The good pack copied to tmp/example, with optional text edits; returns the pack folder."""
    pack = os.path.join(tmp, "example")
    shutil.copytree(os.path.join(FIX, "good", "example"), pack)
    for rel, fn in (("digimon/example/digimon.toml", edit), ("pack.toml", pack_edit)):
        if fn:
            path = os.path.join(pack, rel)
            text = fn(read(path))
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
    return pack


class Generated(unittest.TestCase):
    """Cases built in a temp folder: too big to commit, or needing real files."""

    def test_long_strings_refused_cleanly(self):
        # std::regex recursed per character; a 100,000-character key must be a plain error, not a crash
        long_key = "a" * 99990 + ":digimon/x"
        with tempfile.TemporaryDirectory() as tmp:
            copy_good(tmp,
                      lambda t: t.replace('["stock:digimon/greymon"]', '["%s"]' % long_key)
                                 .replace('"stock:model/agum"', '"%s.mmd"' % ("d/" * 150))
                                 .replace('"stock:texture/agumon"', '"stock:texture/%s"' % ("t" * 200)),
                      lambda t: t.replace('"Your name"', '"%s"' % ("n" * 200)))
            code, out, _ = run(CHECK, "check", tmp)
        self.assertEqual(code, 1)
        self.assertEqual(out, ["example/pack.toml:author: longer than 128 bytes",
                               "example/digimon/example/digimon.toml:model: longer than 260 bytes",
                               "example/digimon/example/digimon.toml:texture: longer than 128 bytes",
                               "example/digimon/example/digimon.toml:evolution.into[0]: longer than 128 bytes"])

    def test_file_assets_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = copy_good(tmp, lambda t: t.replace('"stock:model/agum"', '"anims/model.mmd"')
                                             .replace("hidden = false", 'hidden = false\nicon = "icon.tim"'))
            os.makedirs(os.path.join(pack, "digimon", "example", "anims"))
            for rel in ("anims/model.mmd", "icon.tim"):
                open(os.path.join(pack, "digimon", "example", rel), "wb").close()
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual(code, 0, out + [err])

    def test_symlink_walk(self):
        """The fingerprint's walk: a file symlink counts, a folder symlink is skipped."""
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "s"))
            try:
                os.symlink(os.path.join(FIX, "good", "example", "pack.toml"), os.path.join(tmp, "s", "pack.toml"))
                os.symlink(os.path.join(FIX, "bad_type", "bad_type"), os.path.join(tmp, "bad"),
                           target_is_directory=True)
            except (OSError, NotImplementedError) as e:
                self.skipTest("cannot make symlinks here: %s" % e)
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual(code, 0, out)
        self.assertIn("1 pack(s)", err)

    @unittest.skipUnless(os.name == "nt", "directory junctions are Windows only")
    def test_junction_is_a_folder(self):
        """A junction is not a symlink to std::filesystem: the walk (and the fingerprint) reads through it."""
        with tempfile.TemporaryDirectory() as tmp:
            link = os.path.join(tmp, "bad")
            subprocess.run(["cmd", "/c", "mklink", "/J", link, os.path.join(FIX, "bad_type", "bad_type")],
                           check=True, capture_output=True)
            try:
                code, out, _ = run(CHECK, "check", tmp)
            finally:
                os.rmdir(link)  # removes the junction, not its target
        self.assertEqual(code, 1)
        self.assertTrue(out and out[0].startswith("bad/digimon/x/digimon.toml:level: "), out)


PACK_HEAD = 'format = 1\nid = "p%d"\nversion = "1.0.0"\ncontent_system = "1.0"\n'


class Hardening(unittest.TestCase):
    """Hostile pack.toml files (generated): each must give exactly one clean line, fast, and never crash.
    Before the pre-parse scan, nesting crashed with 0xC00000FD, a 0.5 MB list took 18.7 s, and one top-level
    value of nested lists took 10-21 s. Every limit allows its number and refuses one more."""

    def check_packs(self, *bodies, head=PACK_HEAD, limit=1.0):
        with tempfile.TemporaryDirectory() as tmp:
            for i, body in enumerate(bodies):
                os.makedirs(os.path.join(tmp, "p%d" % i))
                with open(os.path.join(tmp, "p%d" % i, "pack.toml"), "w", encoding="utf-8", newline="\n") as f:
                    f.write((head % i if "%d" in head else head) + body)
            start = time.monotonic()
            code, out, _ = run(CHECK, "check", tmp)
            took = time.monotonic() - start
        self.assertLess(took, limit, out[:3])
        return code, out

    def one_line(self, body, message):
        code, out = self.check_packs(body)
        self.assertEqual(code, 1, out[:3])
        self.assertEqual(out, ["p0/pack.toml: " + message])

    def shape_ok(self, body, limit=1.0):
        """Inside every cap: only schema problems (unknown keys) may be reported, and fast. The bodies use keys
        pack.toml does not have, so the exit code is 1 exactly when there are lines: a crash fails here."""
        code, out = self.check_packs(body, limit=limit)
        self.assertEqual(code, 1 if out else 0, out[:3])
        self.assertTrue(all(line.endswith(": unknown key") for line in out), out[:3])

    DEEP = "nested more than 32 levels deep"

    # -- levels: 32 allowed, 33 refused --------------------------------------------------------
    def test_array_nesting_500(self):
        self.one_line("x = " + "[" * 500 + "]" * 500 + "\n", self.DEEP)

    def test_array_nesting_32_allowed_33_refused(self):
        self.shape_ok("x = " + "[" * 32 + "]" * 32 + "\n")
        self.shape_ok("x = " + "[" * 32 + "1.5" + "]" * 32 + "\n")  # nor a level
        self.one_line("x = " + "[" * 33 + "]" * 33 + "\n", self.DEEP)

    def test_inline_table_nesting_40(self):
        self.one_line("x = " + "{a=" * 40 + "1" + "}" * 40 + "\n", self.DEEP)

    def test_inline_table_nesting_100k(self):
        # 400 KB: the size cap answers first
        self.one_line("x = " + "{a=" * 100000 + "1" + "}" * 100000 + "\n", "larger than 256 KiB")

    def test_dotted_keys_and_braces_add_up(self):
        # each brace opened by a 2-part key counts 2: 16 make 32 (allowed), 17 make 34
        self.shape_ok("x = " + "{a.a = " * 16 + "1" + "}" * 16 + "\n")
        self.one_line("x = " + "{a.a = " * 17 + "1" + "}" * 17 + "\n", self.DEEP)

    def test_header_parts_count_as_levels(self):
        # a [[header]] counts one more level than [header]: 32 parts allowed as [x...], not as [[x...]]
        self.shape_ok("[x" + ".a" * 31 + "]\n")
        self.one_line("[[x" + ".a" * 31 + "]]\n", self.DEEP)

    # -- parts: 32 allowed, 33 refused -----------------------------------------------------------
    def test_dotted_key_50k_parts(self):
        self.one_line("x" + ".a" * 49999 + " = 1\n", "a dotted key with more than 32 parts")

    def test_dotted_key_32_allowed_33_refused(self):
        self.shape_ok("x" + ".a" * 31 + " = 1\n")
        self.shape_ok("x" + ".a" * 31 + " = 1.5\n")  # a dot in a value is not a key part
        self.one_line("x" + ".a" * 32 + " = 1\n", "a dotted key with more than 32 parts")

    def test_header_1000_parts(self):
        self.one_line("[x" + ".a" * 999 + "]\n", "a table header with more than 32 parts")

    # -- size and counts --------------------------------------------------------------------------
    def test_file_2mb(self):
        self.one_line('name = "%s"\n' % ("a" * (2 * 1024 * 1024)), "larger than 256 KiB")

    def test_long_list(self):
        self.one_line("load_after = [" + "0," * 131000 + "]\n", "a list or inline table with more than 256 entries")

    def test_list_256_allowed_257_refused(self):
        self.shape_ok("x = [" + ",".join(["0"] * 256) + "]\n")
        self.one_line("x = [" + ",".join(["0"] * 257) + "]\n", "a list or inline table with more than 256 entries")

    VALUE = "a top-level value holding more than 512 entries"

    def lst(self, items):
        return "[" + ",".join(items) + "]"

    # The re-review's four stalls (10-21 s before), each one top-level value.
    def test_170_lists_of_255_tables(self):
        self.one_line("x = " + self.lst([self.lst(["{a=1}"] * 255)] * 170) + "\n", self.VALUE)

    def test_156_tables_of_255_keys(self):
        self.one_line("x = " + self.lst(["{" + ",".join("k%d=1" % k for k in range(255)) + "}"] * 156) + "\n",
                      self.VALUE)

    def test_255_lists_of_255_strings(self):
        self.one_line("x = " + self.lst([self.lst(['""'] * 255)] * 255) + "\n", self.VALUE)

    def test_128_lists_of_255_tables(self):
        self.one_line("x = " + self.lst([self.lst(["{a=1}"] * 255)] * 128) + "\n", self.VALUE)

    def test_value_512_allowed_513_refused(self):
        self.shape_ok("x = " + self.lst([self.lst(["0"] * 255)] * 2) + "\n")  # 2 + 510 = 512
        self.one_line("x = " + self.lst([self.lst(["0"] * 255)] * 2 + ["0"]) + "\n", self.VALUE)

    def test_file_4096_values_allowed_4097_refused(self):
        self.shape_ok("".join("k%d = 1\n" % i for i in range(4096 - 4)))  # PACK_HEAD holds 4
        self.one_line("".join("k%d = 1\n" % i for i in range(4096 - 3)), "a file with more than 4096 values")

    # Near the caps: legitimate shapes still load, fast.
    def test_near_caps_inline_tables(self):
        # 0.45 s on build-debug: one 248 KB value of 170 inline tables holding 1450-byte strings
        self.shape_ok("x = " + self.lst(['{a="%s",b=1}' % ("a" * 1450)] * 170) + "\n")

    def test_near_caps_worst_measured(self):
        # the slowest shape found inside the caps (about 1 s on build-debug, content_schema.h), 262,082 B:
        # x = [[ then 130,525 comment lines, 256 entries ], 255 entries ]
        self.shape_ok("x = [\n[\n" + "#\n" * 130525 + ",".join(["1"] * 256) + "]," + ",".join(["1"] * 255) + "]\n",
                      limit=3.0)

    def test_near_caps_many_values(self):
        self.shape_ok("".join("x%d = " % j + self.lst(["{a=1}"] * 255) + "\n" for j in range(7)))

    def test_brackets_in_strings_and_comments_do_not_count(self):
        code, out = self.check_packs('name = "%s"  # %s\nauthor = """%s\n]]]"""\n' % ("[" * 40, "{" * 40, "[" * 40))
        self.assertEqual(code, 0, out)

    def test_unknown_key_name_clipped(self):
        code, out = self.check_packs("k" * 200000 + " = 1\n")
        self.assertEqual(code, 1)
        self.assertEqual(out, ["p0/pack.toml:" + "k" * 45 + "...: unknown key"])

    def test_content_system_overflow(self):
        bodies = ['id = "v%d"\ncontent_system = "%s"\n' % (i, v)
                  for i, v in enumerate(("4294967297.0", "1.4294967296", "2147483648.0"))]
        code, out = self.check_packs(*bodies, head='format = 1\nversion = "1.0.0"\n')
        self.assertEqual(code, 1)
        self.assertEqual(out, ["p%d/pack.toml:content_system: '%s' does not match ^[0-9]{1,4}\\.[0-9]{1,4}$" % (i, v)
                               for i, v in enumerate(("4294967297.0", "1.4294967296", "2147483648.0"))])


class Schema(unittest.TestCase):
    def test_digimon_schema_lists_required(self):
        code, out, err = run(CHECK, "schema", "digimon")
        self.assertEqual(code, 0, err)
        doc = json.loads("\n".join(out))
        self.assertEqual(set(doc["required"]), DIGIMON_REQUIRED)
        for name in DIGIMON_REQUIRED:
            self.assertIn(name, doc["properties"])
        self.assertFalse(doc["additionalProperties"])

    def test_pack_schema(self):
        code, out, err = run(CHECK, "schema", "pack")
        self.assertEqual(code, 0, err)
        doc = json.loads("\n".join(out))
        self.assertEqual(set(doc["required"]), {"format", "id", "version", "content_system"})


class Template(unittest.TestCase):
    def test_new_matches_good_fixture_and_doc(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = os.path.join(tmp, "example")
            code, _, err = run(CHECK, "new", pack, "example")
            self.assertEqual(code, 0, err)
            code, out, err = run(CHECK, "check", tmp)
            self.assertEqual(code, 0, out + [err])
            good = os.path.join(FIX, "good", "example")
            for rel in ("pack.toml", os.path.join("digimon", "example", "digimon.toml")):
                self.assertTrue(filecmp.cmp(os.path.join(pack, rel), os.path.join(good, rel), shallow=False), rel)
                self.assertIn(read(os.path.join(pack, rel)), read(os.path.join(ROOT, "docs", "CONTENT.md")), "docs/CONTENT.md must show %s exactly as content_check new writes it" % rel)

    def test_new_refuses_reserved_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = run(CHECK, "new", os.path.join(tmp, "p"), "stock")
            self.assertNotEqual(code, 0)


class TestTypes(unittest.TestCase):
    """test_widget exists only in content_check_test: the registry is type-generic."""

    def test_widget_validated(self):
        code, out, _ = check("widget", CHECK_TEST)
        self.assertEqual(code, 1)
        self.assertEqual(out, ["w/test_widget/one/widget.toml:count: 99 is out of range 0..9"])

    def test_widget_schema_only_in_test_build(self):
        code, out, _ = run(CHECK_TEST, "schema", "test_widget")
        self.assertEqual(code, 0)
        json.loads("\n".join(out))
        code, _, _ = run(CHECK, "schema", "test_widget")
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
