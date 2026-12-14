"""Tests for content_check, the pack validator (docs/CONTENT.md).

Build first:  cmake --build build-debug --target content_check content_check_test
Run:          python tools/test_content_check.py
Each tests/content/<case>/ is a packs folder (what <exe>/mods/packs holds).
CONTENT_CHECK_DIR overrides where the two executables are looked for.
"""
import contextlib
import filecmp
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
FIX = os.path.join(ROOT, "tests", "content")
BIN = os.environ.get("CONTENT_CHECK_DIR", os.path.join(ROOT, "build-debug"))
EXE = ".exe" if os.name == "nt" else ""
CHECK = os.path.join(BIN, "content_check" + EXE)
CHECK_TEST = os.path.join(BIN, "content_check_test" + EXE)
# content_check reads stock names from this disc (../disc/ from its folder), or the committed list without it
DISC = os.path.join(ROOT, "disc", "Digimon World (USA).bin")
RECORD_CAP = 57 * 1024 * 1024  # CONTENT_RECORD_MAX_BYTES
# dw.moves, the port's own moves (tools/gen_moves.py): the map folders depend on it
MOVES_PACK = os.path.join(ROOT, "mods", "preloaded", "packages", "dw.moves", "1.0.0", "moves-pack")

# A model file with neither skeleton nor effect_type: two warnings, in this order (content_registry.cpp check_asset).
def model_warns(where, rel):
    return ["%s: '%s' has no skeleton: it is served but not drawn (add skeleton = [[object, parent], ...])" % (where, rel),
            "%s: '%s' has no effect_type: its moves animate but never hit (add effect_type = \"stock:digimon/<name>\")"
            % (where, rel)]


MODEL_WARN = model_warns("example/digimon/example/digimon.toml:model", "anims/model.mmd")
DIGIMON_REQUIRED = {"format", "name", "level", "type", "special", "radius", "height", "weight",
                    "moves", "raise", "training_anims", "model", "texture"}


def run(exe, *args, cwd=ROOT):
    if not os.path.isfile(exe):
        raise AssertionError("%s is not built (cmake --build build-debug --target content_check content_check_test)"
                             % exe)
    p = subprocess.run([exe] + list(args), capture_output=True, text=True, encoding="utf-8", cwd=cwd)
    return p.returncode, p.stdout.splitlines(), p.stderr


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# Phase C Task 4, the hauls' Tech Disks: the catch-up arrival of each boss screen (hauls.md 6(b)), written out here
# rather than read from the generators, and the win path's flag, set before the reward while the haul is unpaid.
CATCHUP = """section arrival
if trigger {n}
if not flag boss_disk
set trigger 0
give item dw.moves:item/{disk} 1
if trigger 0
say "A Tech Disk was left here." "Your bag is full." "Make room and come back."
else
set flag boss_disk
say "A Tech Disk was left here." "Got {name} x1!"
endif
endif
endif
end

"""
WIN_FLAG = "if not trigger {n}\nset flag boss_disk\nendif\n"


def swap_sections(text, snippets):
    """script.txt text with each section whose `section ...` line is a key of `snippets` replaced by that snippet."""
    parts = re.split(r"(?m)^(?=section )", text)
    heads = [p.split("\n", 1)[0] for p in parts]
    assert set(snippets) <= set(heads), (set(snippets), heads)
    return "".join(snippets.get(h, p) for h, p in zip(heads, parts))


def compile_as(packs, folder, text):
    """`content_check script` of map folder `folder` (inside the packs dir `packs`) with its script.txt replaced by
    `text`, in a copy of packs, so the call table (the flags' ids) comes from the same packs: the bytes."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "packs")
        shutil.copytree(packs, copy)
        dest = os.path.join(copy, os.path.relpath(folder, packs))
        with open(os.path.join(dest, "script.txt"), "w", newline="\n") as fh:
            fh.write(text)
        code, out, err = run(CHECK, "script", dest, "--packs", copy)
        assert code == 0, out + [err]
        return bytes.fromhex(out[0])


def raw(path):
    with open(path, "rb") as f:
        return f.read()


def unknown_count(key):
    """content_check's line for a model whose move count cannot be read: only with a disc (the default one here)."""
    return (["warning: %s: moves: the move count of its model cannot be read; no moves are dropped" % key]
            if os.path.isfile(DISC) else [])


def files_in(d):
    return {n: raw(os.path.join(d, n)) for n in sorted(os.listdir(d))}


def tiny_map(w=1, h=1, extra=0):
    """The smallest file content_map_shape takes for a built MAP (docs/GAME.md 3.3): a 3-offset header (no images),
    a setup block whose grid is w x h tiles 0.., the 120-byte warps and no records, a 10000-byte collision block (plus
    extra bytes). Not game data: no image, all zero."""
    setup = struct.pack("<38i", *([0] * 36 + [w, h])) + struct.pack("<%di" % (w * h), *range(w * h))
    ents = b"\0" * 122
    head = struct.pack("<3I", 12, 12 + len(setup), 12 + len(setup) + len(ents))
    return head + setup + ents + b"\0" * (10000 + extra)


def tiny_tfs(tiles=1, cluts=1):
    """A TFS for tiny_map's tiles (docs/GAME.md 3.5's size): 8 + 512 x palettes + 16388 x tiles bytes."""
    return struct.pack("<ii", 0, cluts) + b"\0" * (512 * cluts + 16388 * tiles)


TINY = {"screen.map": tiny_map(), "screen.tfs": tiny_tfs()}


def committed_packs(tmp):
    """A copy of the repo's packs/ in tmp/packs. packs/dw.test/maps/<screen> commits only map.toml and script.txt (game
    data never goes under packs), so the copy gets the stand-ins tiny_map and tiny_tfs beside them."""
    dest = os.path.join(tmp, "packs")
    shutil.copytree(os.path.join(ROOT, "packs"), dest)
    maps = os.path.join(dest, "dw.test", "maps")
    for screen in os.listdir(maps):
        for name, b in TINY.items():
            with open(os.path.join(maps, screen, name), "wb") as f:
                f.write(b)
    return dest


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
                                 .replace('texture = "stock:texture/agumon"',
                                          'texture = "stock:texture/%s"' % ("t" * 200)))
            # a refused pack's content is not read, so the long author is in a pack of its own
            os.makedirs(os.path.join(tmp, "author"))
            with open(os.path.join(tmp, "author", "pack.toml"), "w", encoding="utf-8", newline="\n") as f:
                f.write(pack_toml("author", 'author = "%s"\n' % ("n" * 200)))
            code, out, _ = run(CHECK, "check", tmp)
        self.assertEqual(code, 1)
        self.assertEqual(out, ["author/pack.toml:author: longer than 128 bytes",
                               "example/digimon/example/digimon.toml:model: longer than 260 bytes",
                               "example/digimon/example/digimon.toml:texture: longer than 128 bytes",
                               "example/digimon/example/digimon.toml:evolution.into[0]: longer than 128 bytes"])

    def test_file_assets_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = copy_good(tmp, lambda t: t.replace('"stock:model/agum"', '"anims/model.mmd"')
                                             .replace('icon = "stock:texture/agumon"', 'icon = "icon.tim"'))
            os.makedirs(os.path.join(pack, "digimon", "example", "anims"))
            for rel, b in (("anims/model.mmd", bytes(16)), ("icon.tim", icon_tim())):
                with open(os.path.join(pack, "digimon", "example", rel), "wb") as f:
                    f.write(b)
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual(code, 0, out + [err])
        # a model file loads with a warning (Ruling Q: warned, never refused, until part 3 brings skeletons); with the
        # default disc, these 16 bytes hold no animation table to count moves against, which is said too
        self.assertEqual(out, ["warning: " + w for w in MODEL_WARN] + unknown_count("example:digimon/example"))
        for w in MODEL_WARN:
            self.assertIn("warning: " + w, err)

    def test_override_asset_files_from_the_overriding_pack(self):
        # another pack's file-valued model/texture override is checked in that pack's folder (its root), like a file
        # of the entry's own: a bad texture refuses the override, a model file is warned about
        tim = Generated.tim()
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"a": (pack_toml("a"), {"x": digimon()}),
                              "b": (pack_toml("b", '[[depends]]\nid = "a"\n[override."a:digimon/x"]\n'
                                                   'model = "m.mmd"\ntexture = "t.tim"\n'), {}),
                              "c": (pack_toml("c", '[[depends]]\nid = "a"\n[override."a:digimon/x"]\n'
                                                   'texture = "bad.tim"\n'), {})})
            for folder, rel, b in (("b", "m.mmd", bytes(64)), ("b", "t.tim", tim), ("c", "bad.tim", bytes(64))):
                with open(os.path.join(tmp, folder, rel), "wb") as f:
                    f.write(b)
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual(code, 1, out)
        self.assertEqual(out, ["c/pack.toml:override.\"a:digimon/x\".texture: 'bad.tim' is not one ALLTIM row: not a "
                               "TIM file"] +
                         ["warning: " + w for w in model_warns("b/pack.toml:override.\"a:digimon/x\".model", "m.mmd")] +
                         unknown_count("a:digimon/x"))
        self.assertIn("  override a:digimon/x texture\n", err)

    @staticmethod
    def tim(bpp_flag=8, clut_rows=16, w=64, h=128, pad_to=0):
        """A generated TIM shaped like an ALLTIM row (4-bit, a 16-colour CLUT, w x h halfwords), zero pixels."""
        clut = struct.pack("<IHHHH", 12 + 16 * clut_rows * 2, 0, 480, 16, clut_rows) + bytes(16 * clut_rows * 2)
        img = struct.pack("<IHHHH", 12 + w * h * 2, 320, 0, w, h) + bytes(w * h * 2)
        b = struct.pack("<II", 0x10, bpp_flag) + clut + img
        return b + bytes(max(0, pad_to - len(b)))

    def asset_check(self, model=None, texture=None):
        with tempfile.TemporaryDirectory() as tmp:
            edit = lambda t: (t.replace('"stock:model/agum"', '"model.mmd"') if model is not None else t)
            pack = copy_good(tmp, lambda t: edit(t).replace('texture = "stock:texture/agumon"', 'texture = "texture.tim"')
                             if texture is not None else edit(t))
            for rel, b in (("model.mmd", model), ("texture.tim", texture)):
                if b is not None:
                    with open(os.path.join(pack, "digimon", "example", rel), "wb") as f:
                        f.write(b)
            return run(CHECK, "check", tmp)[:2]

    def test_model_fits_the_partner_buffer(self):
        warn = ["warning: " + w for w in model_warns("example/digimon/example/digimon.toml:model", "model.mmd")]
        self.assertEqual(self.asset_check(model=bytes(0x18800)), (0, warn))
        code, out = self.asset_check(model=bytes(0x18801))
        self.assertEqual((code, out), (1, ["example/digimon/example/digimon.toml:model: 'model.mmd' is 100353 B; a "
                                           "model is 8 B to 100,352 B (0x18800), the partner buffer"]))

    def test_texture_is_one_alltim_row(self):
        self.assertEqual(self.asset_check(texture=self.tim()), (0, []))
        self.assertEqual(self.asset_check(texture=self.tim(pad_to=0x4800)), (0, []))
        self.assertEqual(self.asset_check(texture=self.tim(clut_rows=1, w=62, h=120)), (0, []))
        pre = "example/digimon/example/digimon.toml:texture: 'texture.tim' is not one ALLTIM row: "
        for b, why in ((self.tim(pad_to=0x4801), "more than one ALLTIM row (18,432 B)"),
                       (bytes(64), "not a TIM file"),
                       (self.tim(bpp_flag=9), "not a 4-bit TIM with a CLUT, as every ALLTIM row is"),
                       (self.tim(clut_rows=17), "its CLUT is not 16 colours by 1 to 16 rows"),
                       (self.tim(w=65), "its image is not at most 256 x 128 pixels, or the file ends inside it"),
                       (self.tim()[:-2], "its image is not at most 256 x 128 pixels, or the file ends inside it")):
            self.assertEqual(self.asset_check(texture=b), (1, [pre + why]), why)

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


GOOD_DIGIMON = os.path.join(FIX, "good", "example", "digimon", "example", "digimon.toml")


def pack_toml(pid, extra="", version="1.0.0"):
    return 'format = 1\nid = "%s"\nversion = "%s"\ncontent_system = "1.0"\n%s' % (pid, version, extra)


def digimon(**edits):
    """The good example's digimon.toml with whole lines replaced: field=new value text."""
    text = read(GOOD_DIGIMON)
    for field, value in edits.items():
        text, n = re.subn(r"(?m)^%s = .*$" % field, lambda m: "%s = %s" % (field, value), text, count=1)
        assert n == 1, field
    return text


def icon_tim(w=4, h=16, clut_rows=1, flag=8, pixels=None, clut=None):
    """A chart icon file (docs/CONTENT.md, "[chart] icon"): a 4-bit TIM, one 16-colour CLUT row, 16 x 16 pixels
    (w halfwords by h rows), the image pixels (w * h * 2 bytes, default a ramp) and colours given or generated."""
    clut = clut or [0] + [0x421 * i for i in range(1, 16)]
    pixels = pixels if pixels is not None else bytes((i * 7) & 0xFF for i in range(w * h * 2))
    return (struct.pack("<II", 0x10, flag) + struct.pack("<IHHHH", 12 + 32 * clut_rows, 0, 0, 16, clut_rows) +
            struct.pack("<16H", *clut) * clut_rows +
            struct.pack("<IHHHH", (12 + w * h * 2) & 0xFFFFFFFF, 0, 0, w, h) + pixels)


def decode_icon(b):
    """(16 colours, 256 pixel indexes) of a chart icon TIM."""
    clut = list(struct.unpack_from("<16H", b, 20))
    return clut, [b[64 + i // 2] >> (4 * (i & 1)) & 15 for i in range(256)]


def write_packs(tmp, packs, sub="digimon", file="digimon.toml"):
    """packs: {folder: (pack.toml text, {content folder: file text})}"""
    for folder, (ptext, entries) in packs.items():
        os.makedirs(os.path.join(tmp, folder))
        with open(os.path.join(tmp, folder, "pack.toml"), "w", encoding="utf-8", newline="\n") as f:
            f.write(ptext)
        for name, text in entries.items():
            os.makedirs(os.path.join(tmp, folder, sub, name))
            with open(os.path.join(tmp, folder, sub, name, file), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)


def load(packs, exe=CHECK, **kw):
    with tempfile.TemporaryDirectory() as tmp:
        write_packs(tmp, packs, **kw)
        return run(exe, "check", tmp)


def report_packs(err):
    """The loaded packs in load order, from the mod report: [(id, version)]"""
    return re.findall(r"(?m)^pack (\S+) (\S+) ", err)


class GeneratedFolders(unittest.TestCase):
    """Pack folders beside the packs folder (content_check check --pack <folder>): a generated pack, one pack itself,
    reported as "<parent>/<name>", with the packs folder's rules, budgets and duplicate-id refusal."""

    @staticmethod
    def extra(tmp, pid="gen", model=None, parent="generated", name="dw15"):
        """A pack folder tmp/<parent>/<name> whose Digimon x has the file model model.mmd (a 3-object TMD)."""
        folder = os.path.join(tmp, parent, name)
        os.makedirs(os.path.join(folder, "digimon", "x"))
        with open(os.path.join(folder, "pack.toml"), "w", encoding="utf-8", newline="\n") as f:
            f.write(pack_toml(pid))
        with open(os.path.join(folder, "digimon", "x", "digimon.toml"), "w", encoding="utf-8", newline="\n") as f:
            f.write(digimon(model=model or FILE_MODEL))
        with open(os.path.join(folder, "digimon", "x", "model.mmd"), "wb") as f:
            f.write(tmd_mmd())
        return folder

    @staticmethod
    def packs(tmp, packs):
        d = os.path.join(tmp, "packs")
        os.makedirs(d)
        write_packs(d, packs)
        return d

    def test_extra_pack_folder_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, {"mine": (pack_toml("mine"), {"a": digimon()})})
            code, out, err = run(CHECK, "check", packs, "--pack", self.extra(tmp))
            self.assertEqual((code, out), (0, []), err)
            self.assertIn("pack gen 1.0.0 (generated/dw15)\n  gen:digimon/x\n", err)
            self.assertIn("content: 2 pack(s), 2 loaded", err)
            # its file model's bytes come from its own folder: a skeleton object past the 3 objects it holds is
            # refused, naming the count read there
            bad = self.extra(tempfile.mkdtemp(dir=tmp), model=FILE_MODEL.replace("[2, 1]", "[3, 1]"))
            code, out, err = run(CHECK, "check", packs, "--pack", bad)
            self.assertEqual((code, out), (1, ["generated/dw15/digimon/x/digimon.toml:skeleton[3]: object 3 is not in "
                                               "'model.mmd', which has 3 objects (0 to 2)"]), err)
            # a missing extra folder holds no pack
            code, out, err = run(CHECK, "check", packs, "--pack", os.path.join(tmp, "none", "dw15"))
            self.assertEqual((code, out), (0, []), err)
            self.assertIn("content: 1 pack(s), 1 loaded", err)

    def test_override_reads_the_generated_pack_folder(self):
        # a pack in the packs folder that overrides the skeleton of a generated pack's file model is checked against
        # the model in the generated folder
        ov = '[[depends]]\nid = "gen"\n[override."gen:digimon/x"]\nskeleton = [[-1, -1], [3, 0]]\n'
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, {"mine": (pack_toml("mine", ov), {})})
            code, out, err = run(CHECK, "check", packs, "--pack", self.extra(tmp))
        self.assertEqual((code, out), (1, ["mine/pack.toml:override.\"gen:digimon/x\".skeleton[1]: object 3 is not in "
                                           "'model.mmd', which has 3 objects (0 to 2)"]), err)

    def test_player_pack_dw15_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, {"mine": (pack_toml("dw15"), {"a": digimon()}),
                                     "other": (pack_toml("other"), {"b": digimon()})})
            code, out, err = run(CHECK, "check", packs, "--pack", self.extra(tmp, pid="dw15"))
        self.assertEqual(code, 1)
        self.assertEqual(out, ["generated/dw15/pack.toml:id: pack id 'dw15' is also used by: mine",
                               "mine/pack.toml:id: pack id 'dw15' is also used by: generated/dw15"])
        self.assertEqual(report_packs(err), [("other", "1.0.0")])
        self.assertIn("refused pack mine (dw15 1.0.0)", err)
        self.assertIn("refused pack generated/dw15 (dw15 1.0.0)", err)


class Loader(unittest.TestCase):
    """The pack loader (content_load): keys, dependencies, order, overrides, the font, budgets."""

    @unittest.skipUnless(os.name == "nt", "a byte-range lock that fails another handle's read is Windows behaviour")
    def test_file_that_reads_short_refuses_only_its_pack(self):
        """A file that opens but cannot be read to its size (another program's byte-range lock) is unreadable, as the
        framework's folder hash and folder_sha256 count it: its pack is refused with a problem line, the rest load."""
        import msvcrt
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"a": (pack_toml("a"), {"x": digimon()}), "b": (pack_toml("b"), {"y": digimon()})})
            note = os.path.join(tmp, "b", "notes.txt")
            with open(note, "w") as f:
                f.write("held open\n")
            with open(note, "r+b") as f:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 10)
                try:
                    code, out, err = run(CHECK, "check", tmp)
                finally:
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 10)
        self.assertEqual(code, 1, out)
        self.assertEqual(out, ["b/notes.txt: cannot be read (another program may hold it open); nothing in this pack is "
                               "read"])
        self.assertIn("refused pack b", err)
        self.assertEqual(report_packs(err), [("a", "1.0.0")])

    def test_bad_folders(self):
        code, out, err = load({"bf": (pack_toml("bf"), {"a": digimon(), "b": digimon(name='"Bmon"'),
                                                        "bad": digimon(moves='[2, "stock:move/nope"]')})})
        self.assertEqual(code, 1)
        self.assertEqual(out, ["bf/digimon/bad/digimon.toml:moves[1]: unknown key 'stock:move/nope'"])
        self.assertIn("  bf:digimon/a\n  bf:digimon/b\n", err)
        self.assertNotIn("bf:digimon/bad\n", err)

    def test_keys_between_folders_and_packs(self):
        # a key into another folder or pack resolves; one into a refused folder does not, to a fixed point
        code, out, _ = load({
            "p": (pack_toml("p"), {"a": digimon(into='["q:digimon/b"]'),
                                   "c": digimon(into='["p:digimon/d"]'),
                                   "d": digimon(into='["p:digimon/e"]'),
                                   "e": digimon(level='"mega"')}),
            "q": (pack_toml("q"), {"b": digimon()})})
        self.assertEqual(code, 1)
        self.assertEqual(out, ["p/digimon/e/digimon.toml:level: expected one of: fresh, in_training, rookie, champion, "
                               "ultimate",
                               "p/digimon/d/digimon.toml:evolution.into[0]: unknown key 'p:digimon/e'",
                               "p/digimon/c/digimon.toml:evolution.into[0]: unknown key 'p:digimon/d'"])

    def test_cycle(self):
        code, out, _ = load({"cyc": (pack_toml("cyc"), {
            "a": digimon(**{"into": '["cyc:digimon/b"]', "from": '["cyc:digimon/b"]'}),
            "b": digimon(**{"into": '["cyc:digimon/a"]', "from": '["cyc:digimon/a"]'}),
            "c": digimon(into='["cyc:digimon/nope"]')})})
        self.assertEqual(out, ["cyc/digimon/c/digimon.toml:evolution.into[0]: unknown key 'cyc:digimon/nope'"])

    def test_evolution_lists_hold_32(self):
        # Ruling M': the native choosers read from and into as registry candidates, so the caps are 32, not 5 and 6
        keys = lambda n: "[%s]" % ", ".join(['"stock:digimon/agumon"'] * n)
        code, out, _ = load({"e": (pack_toml("e"), {"a": digimon(**{"into": keys(32), "from": keys(32)})})})
        self.assertEqual((code, out), (0, []))
        for field in ("into", "from"):
            code, out, _ = load({"e": (pack_toml("e"), {"a": digimon(**{field: keys(33)})})})
            self.assertEqual(code, 1, out)
            self.assertEqual([line.split(": ")[0] for line in out], ["e/digimon/a/digimon.toml:evolution." + field], out)

    def test_drop_item_stock_item_key(self):
        _, out, _ = run(CHECK, "stock-keys")
        key = re.search(r"\| 0 \| `(stock:item/[a-z0-9_]+)` \|", chr(10).join(out)).group(1)
        code, out, _ = load({"i": (pack_toml("i"), {"a": digimon(drop_item='"%s"' % key,
                                                                 favorite_food='"%s"' % key)})})
        self.assertEqual((code, out), (0, []))
        code, out, _ = load({"i": (pack_toml("i"), {"a": digimon(drop_item='"stock:item/nope"')})})
        self.assertEqual(out, ["i/digimon/a/digimon.toml:drop_item: unknown key 'stock:item/nope'"])

    def test_unknown_stock_asset(self):
        code, out, _ = load({"s": (pack_toml("s"), {"a": digimon(model='"stock:model/nope"',
                                                                 texture='"stock:texture/nope"')})})
        self.assertEqual(out, ["s/digimon/a/digimon.toml:model: unknown key 'stock:model/nope'",
                               "s/digimon/a/digimon.toml:texture: unknown key 'stock:texture/nope'"])

    def test_dep_missing(self):
        code, out, err = load({
            "dm": (pack_toml("dm", '[[depends]]\nid = "not.here"\n[[depends]]\nid = "opt"\noptional = true\n'), {}),
            "dd": (pack_toml("dd", '[[depends]]\nid = "dm"\n'), {}),
            "ok": (pack_toml("ok", '[[depends]]\nid = "opt"\noptional = true\n'), {})})
        self.assertEqual(code, 1)
        self.assertEqual(out, ["dm/pack.toml:depends[0]: needs pack 'not.here', which is not loaded",
                               "dd/pack.toml:depends[0]: needs pack 'dm', which is not loaded"])
        self.assertEqual(report_packs(err), [("ok", "1.0.0")])
        self.assertIn("refused pack dm (dm 1.0.0)\n", err)

    def test_dep_version(self):
        code, out, err = load({
            "a": (pack_toml("a", version="1.4.2"), {}),
            "b": (pack_toml("b", '[[depends]]\nid = "a"\nversion = ">=2.0.0"\n'), {}),
            "c": (pack_toml("c", '[[depends]]\nid = "a"\nversion = ">=1.4.0, <2.0.0"\n'), {}),
            "d": (pack_toml("d", '[[depends]]\nid = "a"\nversion = "1.4.1"\n'), {})})
        self.assertEqual(out, ["b/pack.toml:depends[0]: needs 'a' >=2.0.0, found 1.4.2",
                               "d/pack.toml:depends[0]: needs 'a' 1.4.1, found 1.4.2"])
        self.assertEqual([p for p, _ in report_packs(err)], ["a", "c"])

    def test_load_order(self):
        # dependencies first, then load_after, then pack id
        code, out, err = load({
            "f1": (pack_toml("aaa", '[[depends]]\nid = "mmm"\n'), {}),
            "f2": (pack_toml("mmm", 'load_after = ["zzz", "absent"]\n'), {}),
            "f3": (pack_toml("zzz"), {}),
            "f4": (pack_toml("bbb"), {})})
        self.assertEqual(code, 0, out)
        self.assertEqual([p for p, _ in report_packs(err)], ["bbb", "zzz", "mmm", "aaa"])

    def test_order_cycles(self):
        # a load_after loop is only a hint and gives way to pack id; a dependency loop refuses its packs
        code, out, err = load({
            "x": (pack_toml("x", 'load_after = ["y"]\n'), {}),
            "y": (pack_toml("y", 'load_after = ["x"]\n'), {}),
            "p": (pack_toml("p", '[[depends]]\nid = "q"\n'), {}),
            "q": (pack_toml("q", '[[depends]]\nid = "p"\n'), {})})
        self.assertEqual(out, ["p/pack.toml:depends: its dependencies loop: p, q",
                               "q/pack.toml:depends: its dependencies loop: p, q"])
        self.assertEqual([p for p, _ in report_packs(err)], ["x", "y"])

    def test_override_conflict(self):
        ov = '[override."stock:digimon/agumon"]\nradius = %d\n'
        code, out, err = load({"one": (pack_toml("one", ov % 90), {}),
                               "two": (pack_toml("two", ov % 95 + "height = 300\n"), {})})
        self.assertEqual(code, 0, out)
        self.assertEqual(out, ['two/pack.toml:override."stock:digimon/agumon".radius: set by one, two; two wins'])
        self.assertIn('  override stock:digimon/agumon height\n', err)
        self.assertIn('conflict: two/pack.toml:override."stock:digimon/agumon".radius: set by one, two', err)

    def test_override_refused(self):
        code, out, err = load({"o": (pack_toml("o", '[override."stock:digimon/nobody"]\nradius = 1\n'
                                                    '[override."stock:digimon/agumon"]\ncolour = 1\nradius = "x"\n'
                                                    '[override."stock:digimon/gabumon"]\nstats.hp = 500\n'
                                                    'evolution.into = ["stock:digimon/nope"]\n'
                                                    '[override."o:digimon/a".raise]\nsleep_cycle = 3\n'
                                                    '[override."stock:move/fire_tower"]\npower = 1\n'),
                                     {"a": digimon()})})
        self.assertEqual(code, 1)
        self.assertEqual(out, ['o/pack.toml:override."stock:digimon/agumon".colour: unknown key',
                               'o/pack.toml:override."stock:digimon/agumon".radius: expected a whole number',
                               'o/pack.toml:override."stock:digimon/gabumon".evolution.into[0]: '
                               "unknown key 'stock:digimon/nope'",
                               'o/pack.toml:override."stock:digimon/nobody": unknown key \'stock:digimon/nobody\'',
                               'o/pack.toml:override."stock:move/fire_tower": move content cannot be overridden yet'])
        self.assertIn("  override o:digimon/a raise.sleep_cycle\n", err)
        self.assertNotIn("stats.hp", err)  # the whole [override."<key>"] table is refused with any bad field

    def test_bad_glyph(self):
        code, out, _ = load({"g": (pack_toml("g"), {"a": digimon(name='"Examplémon"'),
                                                    "b": digimon(name='''"O'M ○□×△ \\"Q\\""'''),
                                                    "c": digimon(name='''"Aaaaaaaaaaaaaaaaaa'"'''),
                                                    "d": digimon(name='"Tab\\tmon"')})})
        self.assertEqual(code, 1)
        self.assertEqual(out, ["g/digimon/a/digimon.toml:name: the game's font cannot draw 'é' (U+00E9)",
                               "g/digimon/c/digimon.toml:name: longer than 19 bytes in the game's text",
                               "g/digimon/d/digimon.toml:name: the game's font cannot draw U+0009"])

    def test_budget_folders(self):
        start = time.monotonic()
        code, out, _ = load({"many": (pack_toml("many"), {"d%d" % i: "format = 1\n" for i in range(257)}),
                             "fine": (pack_toml("fine"), {"d%d" % i: digimon() for i in range(3)})})
        self.assertLess(time.monotonic() - start, 5.0)
        self.assertEqual(out, ["many: more than 256 content folders (has 257); nothing in it is read"])

    def test_budget_bytes(self):
        pad = "#" * 1000 + "\n"
        code, out, _ = load({"big": (pack_toml("big"), {"d%d" % i: digimon() + pad * 200 for i in range(3)})})
        self.assertEqual(out, ["big: its TOML files total more than 512 KiB (593 KiB); nothing in it is read"])

    @unittest.skipUnless(os.name == "nt", "a lone surrogate in a file name is a Windows (NTFS) case")
    def test_odd_file_name(self):
        # a file name with a lone UTF-16 surrogate refuses its own pack only, naming the file
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"odd": (pack_toml("odd"), {}), "fine": (pack_toml("fine"), {"a": digimon()})})
            with open(os.path.join(tmp, "odd", "bad\ud800.txt"), "w") as f:
                f.write("x")
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual(out, ["odd: a file name is not valid Unicode (bad\\uD800.txt); nothing in it is read"])
        self.assertEqual(report_packs(err), [("fine", "1.0.0")])

    def test_launch_packs(self):
        code, out, err = load({"p%02d" % i: (pack_toml("p%02d" % i), {}) for i in range(66)})
        self.assertEqual(out, ["p64: past the launch limit of 64 packs; not loaded",
                               "p65: past the launch limit of 64 packs; not loaded"])
        self.assertEqual(len(report_packs(err)), 64)

    def test_launch_bytes(self):
        # 8 packs of about 500 KB fit 4 MiB; the 9th in load order (not folder order) does not
        pad = "#" * 999 + "\n"
        big = digimon() + pad * 248  # about 250 KB, under the 256 KiB file cap
        packs = {"f%d" % i: (pack_toml("p%d" % i), {"a": big, "b": big}) for i in range(9)}
        packs["f0"] = (pack_toml("p0", '[[depends]]\nid = "p8"\n'), {"a": big, "b": big})  # p0 now loads last
        code, out, err = load(packs)
        self.assertEqual(out, ["f0: past the launch budget of 4096 KiB of TOML in all packs; not loaded"])
        self.assertEqual(len(report_packs(err)), 8)

    def test_key_chain_16x256(self):
        # each Digimon names the next key in order and the last names nothing: one refusal strands all 4096.
        # Re-scanning every entry per refusal took 59 s; the worklist must take a few seconds.
        lean = re.sub(r"(?m)^\s*#.*\n|\s+#.*$", "", digimon())
        lean = re.sub(r"(?ms)^\[(stats|gains|chart|evolution\.requirements)\]\n.*?(?=^\[|\Z)", "", lean)
        keys = ["c%02d:digimon/d%03d" % (i, j) for i in range(16) for j in range(256)]
        packs = {}
        for n, key in enumerate(keys):
            pid, name = key.split(":digimon/")
            nxt = keys[n + 1] if n + 1 < len(keys) else "c15:digimon/nope"
            text = re.sub(r"(?m)^into = .*$", 'into = ["%s"]' % nxt, lean)
            packs.setdefault(pid, (pack_toml(pid), {}))[1][name] = text
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, packs)
            run(CHECK, "check", tmp)  # the first read of 4096 new files is slow on Windows (the file scanner)
            start = time.monotonic()
            code, out, _ = run(CHECK, "check", tmp)
            took = time.monotonic() - start
        self.assertEqual(len(out), 4096, out[:3])
        self.assertEqual(out[0], "c15/digimon/d255/digimon.toml:evolution.into[0]: unknown key 'c15:digimon/nope'")
        self.assertLess(took, 5.0)

    def test_report_cap(self):
        # content_report_text stops at its cap and says how many lines it left out (CONTENT_REPORT_CAP: test build only)
        packs = {"m": (pack_toml("m"), {"d%02d" % i: digimon(level='"mega"') for i in range(40)})}
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, packs)
            p = subprocess.run([CHECK_TEST, "check", tmp], capture_output=True, text=True, encoding="utf-8",
                               env=dict(os.environ, CONTENT_REPORT_CAP="600"))
        self.assertEqual(len(p.stdout.splitlines()), 40)
        report = p.stderr[p.stderr.index("content: "):]
        self.assertLessEqual(len(report.encode("utf-8")), 599)
        self.assertRegex(report, r"\n\.\.\. \d+ more lines\n$")
        shown = report.count("\n") - 1
        self.assertEqual(shown + int(re.search(r"\.\.\. (\d+) more lines", report).group(1)), 1 + 1 + 40)

    def test_conflict_line_clipped(self):
        ov = '[override."p00:digimon/a"]\nradius = 9\n'
        packs = {"p%02d" % i: (pack_toml("p%02d" % i, ov), {}) for i in range(1, 11)}
        packs["p00"] = (pack_toml("p00"), {"a": digimon()})
        code, out, _ = load(packs)
        self.assertEqual(out, ['p10/pack.toml:override."p00:digimon/a".radius: '
                               "set by p01, p02, p03, p04, p05, p06, p07, p08 and 2 more; p10 wins"])

    def test_registry_hash(self):
        def hash_of(packs):
            code, out, err = load(packs)
            self.assertEqual(code, 0, out)
            return re.search(r"registry ([0-9a-f]{16})", err).group(1)
        empty = hash_of({})
        self.assertEqual(empty, "cbf29ce484222325")  # FNV-1a 64 of nothing
        one = hash_of({"p": (pack_toml("p"), {"a": digimon()})})
        self.assertEqual(one, hash_of({"other": (pack_toml("p"), {"a": digimon()})}))  # the folder's name is not content
        self.assertNotEqual(one, hash_of({"p": (pack_toml("p"), {"a": digimon(radius="81")})}))
        self.assertNotEqual(one, empty)


def no_disc_copy(tmp):
    """content_check copied to tmp/bin, so its default disc (../disc/ from its folder) is absent."""
    os.makedirs(os.path.join(tmp, "bin"))
    for name in os.listdir(BIN):
        if name.endswith(".dll") or name == "content_check" + EXE:
            shutil.copy(os.path.join(BIN, name), os.path.join(tmp, "bin"))
    return os.path.join(tmp, "bin", "content_check" + EXE)


class EfeLists(unittest.TestCase):
    """StockCatalog::efe_types: the union of a stock move's species-list types, as tools/dw_tables.py Disc.efe_lists."""

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_matches_python(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from dw_tables import Disc
        d = Disc(DISC)
        want = ["%d%s" % (m, "".join(" %d" % t for t in sorted({t for l in d.efe_lists(m) for t in l})))
                for m in range(0x3A)]
        code, out, err = run(CHECK, "efe-lists", "--disc", DISC)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, want)

    def test_without_disc(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run(no_disc_copy(tmp), "efe-lists")[1], ["unknown"])


class StockKeys(unittest.TestCase):
    """Stock keys come from the player's disc, or from the committed USA name list without one."""

    def test_keys(self):
        code, out, err = run(CHECK, "stock-keys")
        self.assertEqual(code, 0, err)
        for line in ("| 3 | `stock:digimon/agumon` |", "| 5 | `stock:digimon/greymon` |",
                     "| 129 | `stock:digimon/greymon_129` |", "| 0 | `stock:digimon/main_character` |",
                     "| 114 | `stock:digimon/_114` |", "| 0 | `stock:move/fire_tower` |",
                     "| 48 | `stock:move/dynamite_kick_48` |"):
            self.assertIn(line, out)
        keys = re.findall(r"`(stock:[a-z]+/[a-z0-9_]+)`", "\n".join(out))
        self.assertEqual(len(keys), 180 + 122 + 128 + 7 + 178)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn("stock:model/agum", keys)

    def test_item_keys(self):
        # the 128 stock items are keyed like moves, from the committed list, from the disc and by the generator
        def rows(out):
            text = chr(10).join(out)
            self.assertIn("### Items", text)
            return re.findall(r"(?m)^\| (\d+) \| `(stock:item/[a-z0-9_]+)` \|$", text.split("### Items")[1].split("###")[0])
        committed = rows(run(CHECK, "stock-keys")[1])
        self.assertEqual([int(i) for i, _ in committed], list(range(128)))
        self.assertEqual(len({k for _, k in committed}), 128)
        if os.path.isfile(DISC):
            self.assertEqual(rows(run(CHECK, "stock-keys", "--disc", DISC)[1]), committed)

    def test_shop_keys(self):
        code, out, err = run(CHECK, "stock-keys")
        self.assertEqual(code, 0, err)
        text = chr(10).join(out)
        self.assertIn("### Shops", text)
        shops = re.findall(r"`(stock:shop/[a-z_]+)`", text.split("### Shops")[1].split("###")[0])
        self.assertEqual(shops, ["stock:shop/" + n for n in ("market_manager", "betamon", "item_shop", "secret_numemon",
                                                             "secret_mojyamon", "secret_mamemon", "secret_devimon")])
        with tempfile.TemporaryDirectory() as tmp:   # the same without a disc
            self.assertEqual(run(no_disc_copy(tmp), "stock-keys")[1], out)
        self.assertIn(text + chr(10), read(os.path.join(ROOT, "docs", "CONTENT.md")))

    def test_appendix_is_generated(self):
        code, out, _ = run(CHECK, "stock-keys")
        self.assertEqual(code, 0)
        self.assertIn("\n".join(out) + "\n", read(os.path.join(ROOT, "docs", "CONTENT.md")),
                      "docs/CONTENT.md's appendix must be content_check stock-keys' output")

    def test_committed_list_without_disc(self):
        # no disc beside the executable: the committed list checks stock keys, and the report says so
        with tempfile.TemporaryDirectory() as tmp:
            exe = no_disc_copy(tmp)
            write_packs(os.path.join(tmp, "packs"), {"s": (pack_toml("s"), {"a": digimon(moves='[2, "stock:move/nope"]')})})
            code, out, err = run(exe, "check", os.path.join(tmp, "packs"), cwd=tmp)
            self.assertEqual(out, ["s/digimon/a/digimon.toml:moves[1]: unknown key 'stock:move/nope'"], err)
            self.assertIn("content_check: using the committed USA name list (no disc)", err)
            self.assertIn("; stock keys using the committed USA name list (no disc)", err)
            code, _, err = run(exe, "check", tmp, "--disc", os.path.join(tmp, "missing.bin"))
            self.assertEqual(code, 2)
            self.assertIn("cannot read", err)

    def test_chart_placement_needs_the_disc(self):
        # the stock chart's cells and levels are read from the disc: the committed names cannot place anything
        with tempfile.TemporaryDirectory() as tmp:
            exe = no_disc_copy(tmp)
            write_packs(os.path.join(tmp, "packs"), {"s": (pack_toml("s"), {"a": digimon()})})
            code, out, err = run(exe, "check", os.path.join(tmp, "packs"), cwd=tmp)
        self.assertEqual(code, 0, out + [err])
        self.assertIn("\ns:digimon/a: chart: placed only with your disc\n", err)

    @unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s to compare the committed list with" % DISC)
    def test_disc_and_committed_list_agree(self):
        # the C++ disc reader and the generator both give exactly the committed names
        with tempfile.TemporaryDirectory() as tmp:
            committed = run(no_disc_copy(tmp), "stock-keys")
        from_disc = run(CHECK, "stock-keys", "--disc", DISC)
        self.assertEqual(committed[:2], from_disc[:2])
        p = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "tools", "gen_stock_keys.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class Text(unittest.TestCase):
    """content_text_to_game, through content_check_test's text command (stdin UTF-8, stdout hex)."""

    def text(self, data):
        if not os.path.isfile(CHECK_TEST):
            raise AssertionError("%s is not built" % CHECK_TEST)
        p = subprocess.run([CHECK_TEST, "text"], input=data, capture_output=True)
        return p.returncode, p.stdout.decode("utf-8").strip()

    def test_encoding(self):
        self.assertEqual(self.text(b"Ab0 .,!?:;+-=\\"), (0, "41 62 30 20 2e 2c 21 3f 3a 3b 2b 2d 3d 5c"))
        self.assertEqual(self.text("'\"○□×△".encode()), (0, "81 75 81 76 81 9b 81 a0 81 a2 81 7e"))
        self.assertEqual(self.text(b"a/b"), (1, "the game's font cannot draw '/' (U+002F)"))
        self.assertEqual(self.text("’".encode()), (1, "the game's font cannot draw '’' (U+2019)"))
        self.assertEqual(self.text(b"a\xc3"), (1, "not valid UTF-8"))
        self.assertEqual(self.text(b"\xc0\xaf"), (1, "not valid UTF-8"))  # an overlong '/'


def record_text(entries):
    """content_record_text's canonical text (content/content_record.cpp), written here independently."""
    q = lambda s: '"%s"' % s.replace("\\", "\\\\").replace('"', '\\"')
    t = ("# The content record of the memory card beside it, written by the port (docs/CONTENT.md, Saves).\n"
         "# Each save names the packs it was made with and the key of every pack Digimon the card holds a\n"
         "# stock stand-in for. Keyed by slot, checksum and a hash of the save. Do not edit.\nformat = %d\n"
         % (9 if any(e.get("registration_moves") for e in entries)
            else 8 if any(e.get("moves_equipped") for e in entries) else 7 if any(e.get("flags") for e in entries)
            else 6 if any(e.get("map") for e in entries)
            else 5 if any(e.get("items") for e in entries)
            else 4 if any(e.get("moves_learned") for e in entries) else 3 if any(e.get("raised") for e in entries)
            else 2))
    for e in entries:
        t += "\n[[save]]\nslot = %d\nchecksum = %d\npayload = \"%08x\"\n" % (e["slot"], e["checksum"], e["payload"])
        t += "packs = [%s]\n" % ", ".join(q(p) for p in e["packs"])
        for name in ("partner", "pstat4", "pstat5"):
            p = e.get(name)
            if p:
                t += "%s = { key = %s, stand_in = %d%s }\n" % (
                    name, q(p["key"]), p["stand_in"],
                    ", moves = [%s]" % ", ".join(str(m) for m in p["moves"]) if p.get("moves") else "")
        if e.get("regs"):
            t += "registrations = [%s]\n" % ", ".join(q("%d %s %d %s %08x" % r) for r in e["regs"])
        if e.get("vars"):
            t += "vars = [%s]\n" % ", ".join(q(v) for v in e["vars"])
        if e.get("raised"):
            t += "raised = [%s]\n" % ", ".join(q(k) for k in e["raised"])
        if e.get("moves_learned"):
            t += "moves_learned = [%s]\n" % ", ".join(q(k) for k in e["moves_learned"])
        if e.get("items"):
            t += "items = [%s]\n" % ", ".join(q(k) for k in e["items"])
        if e.get("flags"):
            t += "flags = [%s]\n" % ", ".join(q(k) for k in e["flags"])
        if e.get("map"):
            t += "map = %s\n" % q(e["map"])
        if e.get("moves_equipped"):
            t += "moves_equipped = [%s]\n" % ", ".join(q(k) for k in e["moves_equipped"])
        if e.get("registration_moves"):
            t += "registration_moves = [%s]\n" % ", ".join(q(k) for k in e["registration_moves"])
    return t


class Record(unittest.TestCase):
    """The content record beside a memory card (content/content_record.h), through content_check_test's record
    command: read, then written back."""

    def roundtrip(self, text):
        with tempfile.TemporaryDirectory() as d:
            src, dst = os.path.join(d, "card1.content.toml"), os.path.join(d, "out.toml")
            with open(src, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            t0 = time.time()
            code, out, _ = run(CHECK_TEST, "record", src, dst)
            took = time.time() - t0
            back = read(dst) if os.path.exists(dst) else None
        return code, out, back, took

    def worst_card(self):
        """Fifteen slots of four entries each (CONTENT_RECORD_PER_SLOT), every field at its cap: 64 packs with 64-character ids and the longest
        versions, 128-character keys, 40 registrations, 128 variables with 64-character pack ids and 24-character
        names, the largest values, every pack flag set (4,096 names of 24 characters, one string per pack), and every
        entry a launch can load raised or learned. A pack folder is one Digimon
        or one move, so the registry's maximum (64 packs of 256 folders) is shared by the two lists: the most bytes
        are every pack in both, 255 Digimon and one move each, 48-character names, and the three stock Digimon. Each
        entry also holds CONTENT_RECORD_ITEMS_MAX (128) item lines of 128-character keys, two-digit slots and 99, and
        an equipped pack move in each of the three slots (64-character pack ids, 48-character names) and in each slot
        of the 40 registrations (120 registration_moves lines)."""
        pid = lambda i: ("p%02d." % i + "x" * 64)[:64]
        key = lambda i: (pid(i % 64) + ":digimon/" + "k%03d" % i + "y" * 128)[:128]
        raised = ["%s %s" % (pid(p), " ".join(("n%03d" % n + "z" * 48)[:48] for n in range(255))) for p in range(64)]
        raised.append("stock gigadramon metaletemon panjyamon")
        learned = ["%s %s" % (pid(p), ("m255" + "z" * 48)[:48]) for p in range(64)]
        items = ["%d %s 99" % (10 + n % 20, (pid(n % 64) + ":item/" + "i%03d" % n + "w" * 128)[:128]) for n in range(128)]
        # every pack flag set (Part 8 Phase C): 4,096 24-character names, 64 to each of the 64 packs' strings
        flags = ["%s %s" % (pid(p), " ".join(("f%04d" % (p * 64 + n) + "z" * 24)[:24] for n in range(64)))
                 for p in range(64)]
        equipped = ["%d %s %s" % (s, pid(s), ("e%d" % s + "z" * 48)[:48]) for s in range(3)]   # three slots
        # a pack move in every slot of every registration (Part 9 Phase B), stamps the largest
        reg_moves = ["%d %d %08x %s %s" % (i, s, 0xFFFFFFFF - i, pid(i % 64), ("r%02d%d" % (i, s) + "z" * 48)[:48])
                     for i in range(40) for s in range(3)]
        out = []
        for slot in range(15):
            for gen in range(4):
                out.append(dict(
                    slot=slot, checksum=0xFFFFFFFF - slot * 4 - gen, payload=0x80000000 + slot * 4 + gen,
                    packs=["%s 999999999.999999999.999999999" % pid(i) for i in range(64)],
                    partner=dict(key=key(1), stand_in=255, moves=[0x2E, 0x3D, 0xFF, 0x3A]),
                    pstat4=dict(key=key(2), stand_in=61), pstat5=dict(key=key(3), stand_in=3),
                    regs=[(i, key(i + 4), 255, "2e3dff", 0xFFFFFFFF - i) for i in range(40)],
                    vars=["%s %s %d" % (pid(i % 64), ("v%03d" % i + "z" * 24)[:24], -2147483648) for i in range(128)],
                    flags=flags,
                    raised=raised, moves_learned=learned, items=items, moves_equipped=equipped,
                    registration_moves=reg_moves,
                    map=("%s:map/" % pid(slot) + "s" * 128)[:128] + " " + "a" * 32 + " -32768 32767 4095"))
        return out

    def test_worst_full_card_round_trips(self):
        text = record_text(self.worst_card())
        code, out, back, took = self.roundtrip(text)
        print("\nworst full card record: %d bytes, read and written in %.2f s" % (len(text.encode()), took))
        self.assertEqual((code, out), (0, ["entries 60"]))
        self.assertEqual(back, text)                         # every field kept, byte for byte
        self.assertLess(len(text.encode()), RECORD_CAP)

    def test_small_record_round_trips(self):
        e = dict(slot=0, checksum=103672, payload=0x1234abcd, packs=["dw.test 1.0.0"],
                 partner=dict(key="dw.test:digimon/tester", stand_in=3, moves=[46, 255, 255, 51]),
                 regs=[(0, "dw.test:digimon/tester", 3, "2effff", 0xc4cce979)], vars=["dw.test answer 42"])
        text = record_text([e])
        self.assertEqual(self.roundtrip(text)[:3], (0, ["entries 1"], text))

    def test_raised_keys_round_trip(self):
        """An entry's raised Digimon, one string per pack (stock 63-65 as "stock"), read and are written back as they
        were, format 3; a record with none is written as format 2 (older ports read it), and format 2 reads."""
        e = dict(slot=0, checksum=103672, payload=0x1234abcd, packs=["dw.test 1.0.0"],
                 raised=["dw.test tester", "stock panjyamon"])
        text = record_text([e])
        self.assertIn("format = 3\n", text)
        self.assertEqual(self.roundtrip(text)[:3], (0, ["entries 1"], text))
        old = record_text([dict(e, raised=[], vars=["dw.test answer 42"])])
        self.assertIn("format = 2\n", old)
        self.assertEqual(self.roundtrip(old)[:3], (0, ["entries 1"], old))

    def test_raised_by_pack_has_no_key_cap(self):
        """Ruling R10: every Digimon a launch can load raised in one save (64 packs of 256, and stock) is 65 list items,
        each pack's names in one string; it reads and is written back byte for byte."""
        raised = ["p%02d.pack %s" % (p, " ".join("d%03d" % n for n in range(256))) for p in range(64)]
        raised.append("stock gigadramon metaletemon panjyamon")
        e = dict(slot=3, checksum=1, payload=2, packs=["p00.pack 1.0.0"], raised=raised)
        text = record_text([e])
        self.assertEqual(self.roundtrip(text)[:3], (0, ["entries 1"], text))
        self.assertEqual(sum(len(r.split()) - 1 for r in raised), 64 * 256 + 3)

    def test_raised_key_of_missing_pack_is_kept(self):
        """A raised string names a pack the record cannot know is installed: it is kept as it is. Another save recorded
        beside it (content_record_add, then the durable write) leaves that entry's raised list unchanged."""
        e = dict(slot=1, checksum=9, payload=0xf, packs=["dw.gone 2.0.0"],
                 raised=["dw.gone ghost spook", "dw.test tester", "stock gigadramon"])
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            with open(rec, "w", encoding="utf-8", newline="\n") as f:
                f.write(record_text([e]))
            self.assertEqual(run(CHECK_TEST, "record-add", rec, "0", "1", "a")[:2], (0, ["saved 2"]))
            text = read(rec)
        self.assertIn('[[save]]\nslot = 1\nchecksum = 9\npayload = "0000000f"\npacks = ["dw.gone 2.0.0"]\n'
                      'raised = ["dw.gone ghost spook", "dw.test tester", "stock gigadramon"]\n', text)

    def test_moves_learned_round_trip(self):
        """An entry's moves learned past the card's 64 bits, one string per pack ("<pack> <name>..." for
        <pack>:move/<name>), read and are written back as they were, format 4; with none the record stays format 3
        (raised) or 2, so older ports read it. An entry holding only learned moves is an entry, and a string of a pack
        the record cannot know is installed is kept as it is when another save is recorded beside it."""
        e = dict(slot=0, checksum=103672, payload=0x1234abcd, packs=["dw.test 1.0.0"],
                 raised=["dw.test tester"], moves_learned=["dw.gone fire_ball ice_spike", "dw.test zap"])
        text = record_text([e])
        self.assertIn("format = 4\n", text)
        self.assertEqual(self.roundtrip(text)[:3], (0, ["entries 1"], text))
        self.assertIn("format = 3\n", record_text([dict(e, moves_learned=[])]))
        only = dict(slot=1, checksum=9, payload=0xf, packs=[], moves_learned=["dw.gone fire_ball"])
        self.assertEqual(self.roundtrip(record_text([only]))[:3], (0, ["entries 1"], record_text([only])))
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            with open(rec, "w", encoding="utf-8", newline="\n") as f:
                f.write(record_text([only]))
            self.assertEqual(run(CHECK_TEST, "record-add", rec, "0", "1", "a")[:2], (0, ["saved 2"]))
            self.assertIn('slot = 1\nchecksum = 9\npayload = "0000000f"\npacks = []\n'
                          'moves_learned = ["dw.gone fire_ball"]\n', read(rec))

    def test_items_round_trip(self):
        """An entry's pack items, one "<bag slot> <key> <count>" line a stack, read and are written back as they were,
        format 5; with none the record stays format 4, 3 or 2, so older ports read it. An entry holding only items is an
        entry."""
        e = dict(slot=0, checksum=103672, payload=0x1234abcd, packs=["dw.test 1.0.0"], raised=["dw.test tester"],
                 moves_learned=["dw.test zap"], items=["2 dw.test:item/gem 3", "29 dw.gone:item/rock 99"])
        text = record_text([e])
        self.assertIn("format = 5\n", text)
        self.assertIn('items = ["2 dw.test:item/gem 3", "29 dw.gone:item/rock 99"]\n', text)
        self.assertEqual(self.roundtrip(text)[:3], (0, ["entries 1"], text))
        self.assertIn("format = 4\n", record_text([dict(e, items=[])]))
        self.assertIn("format = 3\n", record_text([dict(e, items=[], moves_learned=[])]))
        self.assertIn("format = 2\n", record_text([dict(e, items=[], moves_learned=[], raised=[])]))
        only = dict(slot=1, checksum=9, payload=0xf, packs=[], items=["0 dw.gone:item/rock 1"])
        self.assertEqual(self.roundtrip(record_text([only]))[:3], (0, ["entries 1"], record_text([only])))
        many = dict(only, items=["%d dw.test:item/g%d 1" % (n % 30, n) for n in range(129)])   # past 128 lines
        code, out, back, _ = self.roundtrip(record_text([many]))
        self.assertEqual((code, back), (1, None))
        self.assertTrue(out[0].startswith("unreadable: "), out)

    def test_map_line_round_trips(self):
        """A save made on a pack screen (record format 6): its entry's map line, "<key> <arrival|-> <x> <z> <facing>",
        reads and is written back as it was; with none the record stays format 5 or older, so older ports read it, and
        a format 5 record still reads. An entry holding only a map line is an entry."""
        e = dict(slot=0, checksum=103672, payload=0x1234abcd, packs=["dw.test 1.0.0"], items=["2 dw.test:item/gem 3"],
                 map="dw.test:map/screen - -1234 2050 1024")
        text = record_text([e])
        self.assertIn("format = 6\n", text)
        self.assertIn('map = "dw.test:map/screen - -1234 2050 1024"\n', text)
        self.assertEqual(self.roundtrip(text)[:3], (0, ["entries 1"], text))
        five = record_text([dict(e, map="")])
        self.assertIn("format = 5\n", five)
        self.assertEqual(self.roundtrip(five)[:3], (0, ["entries 1"], five))
        only = dict(slot=1, checksum=9, payload=0xf, packs=[], map="dw.gone:map/cave start 0 0 0")
        self.assertEqual(self.roundtrip(record_text([only]))[:3], (0, ["entries 1"], record_text([only])))

    def test_flags_round_trip(self):
        """An entry's set pack flags (Part 8 Phase C), one string per pack ("<pack> <name>..."), read and are written
        back as they were, format 7; with none the record stays format 6 or older, so older ports read it, and a format
        6 record still reads. A string of a pack the record cannot know is installed is kept as it is when another save
        is recorded beside it."""
        e = dict(slot=0, checksum=103672, payload=0x1234abcd, packs=["dw.test 1.0.0"], vars=["dw.test talks 2"],
                 flags=["dw.gone old_gate", "dw.test gate chest_a"], map="dw.test:map/screen - -1234 2050 1024")
        text = record_text([e])
        self.assertIn("format = 7\n", text)
        self.assertIn('flags = ["dw.gone old_gate", "dw.test gate chest_a"]\n', text)
        self.assertEqual(self.roundtrip(text)[:3], (0, ["entries 1"], text))
        six = record_text([dict(e, flags=[])])
        self.assertIn("format = 6\n", six)
        self.assertEqual(self.roundtrip(six)[:3], (0, ["entries 1"], six))
        only = dict(slot=1, checksum=9, payload=0xf, packs=["dw.gone 2.0.0"], flags=["dw.gone ghost spook"])
        self.assertEqual(self.roundtrip(record_text([only]))[:3], (0, ["entries 1"], record_text([only])))
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            with open(rec, "w", encoding="utf-8", newline="\n") as f:
                f.write(record_text([only]))
            self.assertEqual(run(CHECK_TEST, "record-add", rec, "0", "1", "a")[:2], (0, ["saved 2"]))
            self.assertIn('packs = ["dw.gone 2.0.0"]\nflags = ["dw.gone ghost spook"]\n', read(rec))

    def test_moves_equipped_round_trip(self):
        """An entry's equipped pack moves (Part 9 Phase A), one "<slot 0-2> <pack> <name>" line a slot, read and are
        written back as they were, format 8; with none the record stays format 7 or older, so older ports read it, and
        a format 7 record still reads. An entry holding only equipped moves is an entry, and a line of a pack the record
        cannot know is installed is kept as it is when another save is recorded beside it."""
        e = dict(slot=0, checksum=103672, payload=0x1234abcd, packs=["dw.test 1.0.0"], flags=["dw.test gate"],
                 moves_learned=["dw.test frost_spit"], moves_equipped=["1 dw.test frost_spit", "0 dw.gone ice_spike"])
        text = record_text([e])
        self.assertIn("format = 8\n", text)
        self.assertIn('moves_equipped = ["1 dw.test frost_spit", "0 dw.gone ice_spike"]\n', text)
        self.assertEqual(self.roundtrip(text)[:3], (0, ["entries 1"], text))
        seven = record_text([dict(e, moves_equipped=[])])
        self.assertIn("format = 7\n", seven)
        self.assertEqual(self.roundtrip(seven)[:3], (0, ["entries 1"], seven))
        only = dict(slot=1, checksum=9, payload=0xf, packs=["dw.gone 2.0.0"], moves_equipped=["2 dw.gone ice_spike"])
        self.assertEqual(self.roundtrip(record_text([only]))[:3], (0, ["entries 1"], record_text([only])))
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            with open(rec, "w", encoding="utf-8", newline="\n") as f:
                f.write(record_text([only]))
            self.assertEqual(run(CHECK_TEST, "record-add", rec, "0", "1", "a")[:2], (0, ["saved 2"]))
            self.assertIn('packs = ["dw.gone 2.0.0"]\nmoves_equipped = ["2 dw.gone ice_spike"]\n', read(rec))

    def test_registration_moves_round_trip(self):
        """An entry's registration lines (Part 9 Phase B, Ruling M7), "<reg 0-39> <slot 0-2> <stamp> <pack> <name>" a
        pack move registered in a slot, read and are written back as they were, format 9; with none the record stays
        format 8 or older, so older ports read it, and a format 8 record still reads. An entry holding only them is an
        entry, and a line of a pack the record cannot know is installed is kept when another save is recorded beside
        it."""
        e = dict(slot=0, checksum=103672, payload=0x1234abcd, packs=["dw.test 1.0.0"],
                 moves_equipped=["1 dw.test frost_spit"],
                 registration_moves=["0 1 1a2b3c4d dw.test frost_spit", "39 0 00000000 dw.gone ice_spike"])
        text = record_text([e])
        self.assertIn("format = 9\n", text)
        self.assertIn('registration_moves = ["0 1 1a2b3c4d dw.test frost_spit", "39 0 00000000 dw.gone ice_spike"]\n',
                      text)
        self.assertEqual(self.roundtrip(text)[:3], (0, ["entries 1"], text))
        eight = record_text([dict(e, registration_moves=[])])
        self.assertIn("format = 8\n", eight)
        self.assertEqual(self.roundtrip(eight)[:3], (0, ["entries 1"], eight))
        only = dict(slot=1, checksum=9, payload=0xf, packs=["dw.gone 2.0.0"],
                    registration_moves=["7 2 deadbeef dw.gone ice_spike"])
        self.assertEqual(self.roundtrip(record_text([only]))[:3], (0, ["entries 1"], record_text([only])))
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            with open(rec, "w", encoding="utf-8", newline="\n") as f:
                f.write(record_text([only]))
            self.assertEqual(run(CHECK_TEST, "record-add", rec, "0", "1", "a")[:2], (0, ["saved 2"]))
            self.assertIn('packs = ["dw.gone 2.0.0"]\nregistration_moves = ["7 2 deadbeef dw.gone ice_spike"]\n',
                          read(rec))

    def test_unreadable_records_are_refused_whole(self):
        good = record_text(self.worst_card()[:2])
        m = ("m255" + "z" * 48)[:48]
        cases = {
            "not TOML": "this is [not toml\n",
            "an older format": good.replace("format = 9", "format = 1"),
            "a newer format": good.replace("format = 9", "format = 10"),
            "a registration past 39": good.replace('registration_moves = ["0 0 ', 'registration_moves = ["40 0 ', 1),
            "a registration slot of 3": good.replace('registration_moves = ["0 0 ', 'registration_moves = ["0 3 ', 1),
            "two registration lines of one slot": good.replace('registration_moves = ["0 0 ',
                                                               'registration_moves = ["0 1 ', 1),
            "a registration line of a non-move key": good.replace('registration_moves = ["0 0 ffffffff p00.' + "x" * 60,
                                                                  'registration_moves = ["0 0 ffffffff dw.test:item/x',
                                                                  1),
            "a registration line with a short stamp": good.replace('registration_moves = ["0 0 ffffffff ',
                                                                   'registration_moves = ["0 0 fffffff ', 1),
            "a registration line with more": good.replace('registration_moves = ["0 0 ffffffff ',
                                                          'registration_moves = ["0 0 ffffffff x ', 1),
            "an equipped slot of 3": good.replace('moves_equipped = ["0 ', 'moves_equipped = ["3 ', 1),
            "two equipped lines of one slot": good.replace('moves_equipped = ["0 ', 'moves_equipped = ["1 ', 1),
            "an equipped line of a non-move key": good.replace('moves_equipped = ["0 p00.' + "x" * 60 + " ",
                                                               'moves_equipped = ["0 dw.test:item/', 1),
            "an equipped line of stock": good.replace('moves_equipped = ["0 p00.' + "x" * 60,
                                                      'moves_equipped = ["0 stock', 1),
            "an equipped line with more": good.replace('moves_equipped = ["0 p00.', 'moves_equipped = ["0 x p00.', 1),
            "a flags pack that is not a pack": good.replace('flags = ["', 'flags = ["Bad.Pack x", "', 1),
            "a flags string of stock": good.replace('flags = ["', 'flags = ["stock x", "', 1),
            "a flag name past 24 characters": good.replace("f0000zzzzzzzzzzzzzzzzzzz", "f0000zzzzzzzzzzzzzzzzzzzz", 1),
            "a flags pack with no name": good.replace('flags = ["', 'flags = ["dw.test", "', 1),
            "a map line of another type's key": good.replace(':map/sss', ':item/sss', 1),
            "a map line with no facing": good.replace(' 4095"', '"', 1),
            "a map line with more": good.replace(' 4095"', ' 4095 1"', 1),
            "a map facing past 4095": good.replace(' 4095"', ' 4096"', 1),
            "a map x past an i16": good.replace(' -32768 ', ' -32769 ', 1),
            "a map arrival that is not a name": good.replace(" " + "a" * 32 + " ", " A-b ", 1),
            "an item slot past 29": good.replace('items = ["10 ', 'items = ["30 ', 1),
            "an item count of 0": good.replace(' 99", ', ' 0", ', 1),
            "an item count of 100": good.replace(' 99", ', ' 100", ', 1),
            "an item line with no count": good.replace(' 99", ', '", ', 1),
            "an item line with more": good.replace(' 99", ', ' 99 1", ', 1),
            "a key that is not an item's": good.replace(':item/i000', ':move/i000', 1),
            "an item key past 128 characters": good.replace(':item/i000', ':item/i000w', 1),
            "a learned pack with no name": good.replace(" " + m + '"', '"', 1),
            "a learned name that is not a name": good.replace(" " + m, " " + m[:-1] + "-", 1),
            "a learned pack that is not a pack": good.replace('moves_learned = ["', 'moves_learned = ["Bad.Pack x", "', 1),
            "a raised pack with no name": good.replace('"stock gigadramon metaletemon panjyamon"', '"stock"', 1),
            "a raised name that is not a name": good.replace("stock gigadramon", "stock Giga-dramon", 1),
            "an entry with no payload": good.replace('payload = "80000000"\n', "", 1),
            "a bad registration": good.replace("2e3dff", "2e3d", 1),
            "a slot past 14": good.replace("slot = 0\n", "slot = 15\n", 1),
            "past the byte cap": good + "#" * RECORD_CAP,
        }
        for what, text in cases.items():
            code, out, back, _ = self.roundtrip(text)
            self.assertEqual(code, 1, what)
            self.assertTrue(out and out[0].startswith("unreadable: "), (what, out))
            if what.startswith("a registration") or what.startswith("two registration"):
                self.assertIn("registration_moves", out[0], what)   # refused for the line, not for the format
            self.assertIsNone(back, what)                # nothing of it taken


class RecordFile(unittest.TestCase):
    """The record file as the game reads and writes it (content_record_load, content_record_save): flushed and moved
    into place, the record before each write kept as <record>.bak, and an unreadable record (a power loss cut it short)
    moved aside, never written over, with the backup put back."""

    def entry(self, slot, checksum):
        return dict(slot=slot, checksum=checksum, payload=0x1234abcd, packs=["dw.test 1.0.0"],
                    partner=dict(key="dw.test:digimon/tester", stand_in=3, moves=[46, 255, 255, 51]))

    def write(self, path, text):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def test_save_refreshes_bak_once_the_record_landed(self):
        with tempfile.TemporaryDirectory() as d:
            rec, a, b = os.path.join(d, "card1.content.toml"), os.path.join(d, "a.toml"), os.path.join(d, "b.toml")
            self.write(a, record_text([self.entry(0, 1)]))
            self.write(b, record_text([self.entry(0, 1), self.entry(1, 2)]))
            self.assertEqual(run(CHECK_TEST, "record-save", a, rec)[:2], (0, ["saved 1"]))
            self.assertEqual((read(rec), read(rec + ".bak")), (read(a), read(a)))  # the backup is the newest record
            self.assertEqual(run(CHECK_TEST, "record-save", b, rec)[:2], (0, ["saved 2"]))
            self.assertEqual((read(rec), read(rec + ".bak")), (read(b), read(b)))
            self.assertFalse(os.path.exists(rec + ".tmp") or os.path.exists(rec + ".bak.tmp"))
            # an unreadable backup (both were bad and the record was replaced by hand) is moved aside, not written over
            self.write(rec + ".bak", "this is [not toml\n")
            self.assertEqual(run(CHECK_TEST, "record-save", a, rec)[:2], (0, ["saved 1"]))
            self.assertEqual((read(rec), read(rec + ".bak")), (read(a), read(a)))
            self.assertEqual(read(rec + ".bak.unreadable"), "this is [not toml\n")
            # an unreadable record is never written over by a save either
            self.write(rec, "this is [not toml either\n")
            code, out, _ = run(CHECK_TEST, "record-save", b, rec)
            self.assertEqual(code, 1, out)
            self.assertEqual((read(rec), read(rec + ".bak")), ("this is [not toml either\n", read(a)))

    def test_two_failed_card_writes_keep_the_cards_save(self):
        """Saves A, B and C to one slot, the card writes of B and C failing: the card still holds A while the record
        and its .bak hold B and C, written after it. A's entry is still found (content_record_add keeps the slot's
        three newest other entries; content_record_lookup). A fourth failed write in a row loses it."""
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            find = lambda slot, checksum, payload: run(CHECK_TEST, "record-find", rec, str(slot), str(checksum),
                                                       payload)[1][:1]   # found where, not the warning
            self.assertEqual(run(CHECK_TEST, "record-add", rec, "1", "9", "f")[:2], (0, ["saved 1"]))  # another slot
            for checksum, payload in ((1, "a"), (2, "b"), (3, "c")):
                self.assertEqual(run(CHECK_TEST, "record-add", rec, "0", str(checksum), payload)[0], 0)
            self.assertEqual(read(rec), read(rec + ".bak"))         # the backup refreshed: it holds no more than this
            self.assertEqual([find(0, 2, "b"), find(0, 3, "c"), find(1, 9, "f")], [["record"]] * 3)
            self.assertEqual(find(0, 1, "a"), ["record"])           # the card's save, A, keeps its keys
            run(CHECK_TEST, "record-add", rec, "0", "4", "d")
            self.assertEqual(find(0, 1, "a"), ["record"])           # three failed writes in a row: still there
            run(CHECK_TEST, "record-add", rec, "0", "5", "e")
            self.assertEqual(find(0, 1, "a"), ["missing"])          # the fourth loses the oldest (the ceiling)
            self.assertEqual(find(1, 9, "f"), ["record"])

    def test_backup_that_cannot_be_searched_is_said(self):
        """The lookup falls back to the .bak; one that cannot be read (or a failure reading it) is said, never a silent
        "missing", and the .bak is left as it is."""
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            self.write(rec, record_text([self.entry(0, 1)]))
            self.write(rec + ".bak", "this is [not toml\n")
            code, out, _ = run(CHECK_TEST, "record-find", rec, "0", "7", "1234abcd")
            self.assertEqual(code, 0)
            self.assertEqual(out[0], "missing")
            self.assertEqual(len(out), 2, out)
            self.assertTrue(out[1].startswith("warning: the record entry ") and "; its backup " in out[1] and
                            "not searched" in out[1], out)
            self.assertEqual(read(rec + ".bak"), "this is [not toml\n")
            os.remove(rec + ".bak")                                 # no backup at all: the plain miss
            self.assertEqual(run(CHECK_TEST, "record-find", rec, "0", "7", "1234abcd")[1][0], "missing")

    def test_missing_entry_warning_text(self):
        """A save whose record entry is not found gets one warning naming why: the entry is gone from the record and
        its .bak, or the record (another card's, read only) is over its size cap, so it was never searched; the old
        text said "no longer in" for both (content_record_missing, as content_saves' stamped_entry says it)."""
        tail = ": raised Digimon and learned moves of packs not loaded are not carried into this save"
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            self.write(rec, record_text([self.entry(0, 1)]))
            self.write(rec + ".bak", record_text([self.entry(0, 1)]))
            self.assertEqual(run(CHECK_TEST, "record-find", rec, "0", "7", "1234abcd")[:2], (0, [
                "missing", "warning: the record entry this game came from is gone from %s; its .bak does not hold it "
                           "either%s" % (rec, tail)]))
            with open(rec, "r+b") as f:                             # over the cap: refused by its size, not read
                f.truncate(RECORD_CAP + 1)
            self.assertEqual(run(CHECK_TEST, "record-find", rec, "0", "7", "1234abcd", "--other-card")[:2], (0, [
                "missing", "warning: the record entry this game came from was not searched for: %s cannot be read "
                           "(larger than %d KiB); its .bak does not hold it either%s" % (rec, RECORD_CAP // 1024, tail)]))
            self.assertEqual(os.path.getsize(rec), RECORD_CAP + 1)  # another card's record: read only, left as it is

    def test_bak_over_cap_not_read(self):
        """A .bak 1 B over the record cap is refused by its size before any of it is read, with the cap the primary
        record's read names: beside an unreadable record, the load says the .bak cannot be read and why. The .bak is
        held locked against reads while it loads (Windows), so a read of it would fail with some other reason."""
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            self.write(rec, "this is [not toml\n")
            with open(rec + ".bak", "wb") as f:
                f.truncate(RECORD_CAP + 1)
            with open(rec + ".bak", "r+b") as f:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, RECORD_CAP + 1)
                code, out, _ = run(CHECK_TEST, "record-load", rec)
                if os.name == "nt":
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, RECORD_CAP + 1)
            self.assertEqual(code, 1, out)
            self.assertTrue(out[0].startswith("unreadable: ") and out[0].endswith(
                "; its backup %s.bak cannot be read either (larger than %d KiB)" % (rec, RECORD_CAP // 1024)), out)
            self.assertEqual((read(rec), os.path.getsize(rec + ".bak")), ("this is [not toml\n", RECORD_CAP + 1))

    def test_move_aside_with_no_free_name_writes_nothing(self):
        """move_aside takes <record>.unreadable, then -2 .. -999; with every name taken it moves and writes nothing."""
        with tempfile.TemporaryDirectory() as d:
            rec, a = os.path.join(d, "card1.content.toml"), os.path.join(d, "a.toml")
            self.write(rec + ".bak", record_text([self.entry(0, 1)]))
            self.write(rec, "format = 2\n[[save]]\nslot = 0\n")          # cut short; its .bak reads
            names = [rec + ".unreadable"] + [rec + ".unreadable-%d" % n for n in range(2, 1000)]
            for i, n in enumerate(names):
                self.write(n, "taken %d\n" % i)
            before = files_in(d)
            code, out, _ = run(CHECK_TEST, "record-load", rec)
            self.assertEqual(code, 1, out)
            self.assertTrue(out[0].startswith("unreadable: ") and "no free name" in out[0], out)
            self.assertEqual(files_in(d), before)                          # nothing moved, nothing written over
            os.remove(names[500])                                          # one name free again: it is used
            code, out, _ = run(CHECK_TEST, "record-load", rec)
            self.assertEqual((code, out[-1]), (0, "entries 1"), out)
            self.assertEqual(read(names[500]), "format = 2\n[[save]]\nslot = 0\n")

    def test_side_file_is_never_written_over(self):
        """The side file beside an unreadable record (.slot<N>.toml): one already there that differs or does not read
        is moved aside first; the same keys again leave it as it is; no .bak is made beside it."""
        with tempfile.TemporaryDirectory() as d:
            side, a, b = (os.path.join(d, "card1.content.toml.slot0.toml"), os.path.join(d, "a.toml"),
                          os.path.join(d, "b.toml"))
            self.write(a, record_text([self.entry(0, 1)]))
            self.write(b, record_text([self.entry(0, 2)]))
            self.assertEqual(run(CHECK_TEST, "record-side", a, side)[:2], (0, ["saved 1"]))
            self.assertEqual(run(CHECK_TEST, "record-side", a, side)[:2], (0, ["saved 1"]))
            self.assertEqual(sorted(os.listdir(d)), ["a.toml", "b.toml", "card1.content.toml.slot0.toml"])
            self.assertEqual(run(CHECK_TEST, "record-side", b, side)[:2], (0, ["saved 1"]))
            self.assertEqual((read(side), read(side + ".unreadable")), (read(b), read(a)))   # the other keys kept
            self.write(side, "this is [not toml\n")
            self.assertEqual(run(CHECK_TEST, "record-side", a, side)[:2], (0, ["saved 1"]))
            self.assertEqual((read(side), read(side + ".unreadable-2")), (read(a), "this is [not toml\n"))
            self.assertFalse([n for n in os.listdir(d) if n.endswith(".bak")])

    def test_truncated_record_falls_back_to_bak(self):
        with tempfile.TemporaryDirectory() as d:
            rec, a, b = os.path.join(d, "card1.content.toml"), os.path.join(d, "a.toml"), os.path.join(d, "b.toml")
            self.write(a, record_text([self.entry(0, 1)]))
            self.write(b, record_text([self.entry(0, 1), self.entry(1, 2)]))
            run(CHECK_TEST, "record-save", a, rec)
            run(CHECK_TEST, "record-save", b, rec)
            for cut in (0, 40, len(read(rec)) // 2):           # zero-length, in the header, mid-entry
                whole = read(rec)
                with open(rec, "r+b") as f:
                    f.truncate(cut)
                short = raw(rec)
                code, out, _ = run(CHECK_TEST, "record-load", rec)
                self.assertEqual(code, 0, (cut, out))
                self.assertEqual(out[-1], "entries 2", cut)      # the backup's entries: the record as last written
                self.assertTrue(out[0].startswith("note: the content record ") and "moved to" in out[0], out)
                aside = sorted(n for n in os.listdir(d) if ".unreadable" in n)[-1]
                self.assertEqual(raw(os.path.join(d, aside)), short, cut)  # moved aside untouched
                self.assertEqual(read(rec), read(rec + ".bak"), cut)                    # the backup put back
                self.assertEqual(run(CHECK_TEST, "record-load", rec)[:2], (0, ["entries 2"]))
                self.write(rec, whole)
            self.assertEqual(len([n for n in os.listdir(d) if ".unreadable" in n]), 3)  # none written over
            os.remove(rec)                                        # a put-back cut short: the backup comes back
            code, out, _ = run(CHECK_TEST, "record-load", rec)
            self.assertEqual((code, out[-1]), (0, "entries 2"), out)
            self.assertEqual(read(rec), read(rec + ".bak"))

    def test_both_unreadable_is_refused_and_nothing_changes(self):
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "card1.content.toml")
            self.write(rec, "format = 2\n[[save]]\nslot = 0\n")
            self.write(rec + ".bak", "this is [not toml\n")
            before = sorted(os.listdir(d))
            code, out, _ = run(CHECK_TEST, "record-load", rec)
            self.assertEqual(code, 1)
            self.assertTrue(out[0].startswith("unreadable: ") and "backup" in out[0], out)
            self.assertEqual(sorted(os.listdir(d)), before)
            self.assertEqual(read(rec), "format = 2\n[[save]]\nslot = 0\n")
            os.remove(rec + ".bak")                               # no backup at all: refused as before
            self.assertEqual(run(CHECK_TEST, "record-load", rec)[0], 1)
            self.assertEqual(read(rec), "format = 2\n[[save]]\nslot = 0\n")


@unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s to read the models' animation tables from" % DISC)
class MoveSlots(unittest.TestCase):
    """With the disc, content_check names a Digimon whose move list is longer than its model has animations for, as
    the game drops those moves (docs/CONTENT.md, "Moves and a borrowed model"). AGUM.MMD holds 8 (GAME.md 11.2)."""

    def test_moves_past_the_model(self):
        code, out, err = load({"s": (pack_toml("s"), {"a": digimon(moves="[2, 0, 4, 5, 3, 43, 41, 1, 6, 7]")})})
        self.assertEqual(code, 0, err)
        self.assertEqual(out, ["warning: s:digimon/a: moves: its model has animations for 8 moves, but it lists 10 and "
                               "the finisher; the game drops the moves past 7 and keeps the finisher last"])

    def test_unreadable_count_is_warned(self):
        """A model file whose animation table cannot be read: the moves stay as listed, and that is said."""
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"s": (pack_toml("s"), {"a": digimon(model='"model.mmd"')})})
            with open(os.path.join(tmp, "s", "digimon", "a", "model.mmd"), "wb") as f:
                f.write(bytes(8))
            code, out, err = run(CHECK, "check", tmp, "--disc", DISC)
        self.assertEqual(code, 0, err)
        self.assertIn("warning: s:digimon/a: moves: the move count of its model cannot be read; no moves are dropped",
                      out)

    def test_the_lenders_count_is_fine(self):
        code, out, err = load({"s": (pack_toml("s"), {"a": digimon()})})  # Agumon's 7 and the finisher
        self.assertEqual((code, out), (0, []), err)

    def test_stock_override_past_its_own_model(self):
        ov = '[override."stock:digimon/agumon"]\nmoves = [2, 0, 4, 5, 3, 43, 41, 1]\n'
        code, out, err = load({"s": (pack_toml("s", ov), {})})
        self.assertEqual(code, 0, err)
        self.assertEqual(out, ["warning: stock:digimon/agumon: moves: its model has animations for 8 moves, but it "
                               "lists 8 and the finisher; the game drops the moves past 7 and keeps the finisher last"])

    def test_stock_override_counts_its_own_model_not_the_override(self):
        """A stock Digimon keeps its own model, so an override's model (MAME.MMD holds 14) does not raise its count."""
        ov = '[override."stock:digimon/agumon"]\nmodel = "stock:model/mame"\nmoves = [2, 0, 4, 5, 3, 43, 41, 1]\n'
        code, out, err = load({"s": (pack_toml("s", ov), {})})
        self.assertEqual(code, 0, err)
        self.assertEqual(out, ["warning: stock:digimon/agumon: moves: its model has animations for 8 moves, but it "
                               "lists 8 and the finisher; the game drops the moves past 7 and keeps the finisher last"])


def tmd_mmd(objects=3, slots=8):
    """A synthetic MMD, its header words as loadMMD and applyMMD read them (src/main/model.c:3356, :3642): word 0 the
    TMD's offset, word 1 the animation table's. The TMD is its header {id 0x41, flags 0, nobj} and nobj 28-byte objects;
    the table holds 0x2E + slots entries, each pointing just past it (content_mmd_move_slots counts slots moves)."""
    tmd = struct.pack("<3I", 0x41, 0, objects) + bytes(28 * objects)
    n = 0x2E + slots
    return struct.pack("<II", 8, 8 + len(tmd)) + tmd + struct.pack("<%dI" % n, *[n * 4] * n) + bytes(16)


FILE_MODEL = '"model.mmd"\nskeleton = [[-1, -1], [0, 0], [1, 1], [2, 1]]\neffect_type = "stock:digimon/agumon"'
WHERE = "f/digimon/a/digimon.toml:"


class FileModel(unittest.TestCase):
    """skeleton and effect_type (docs/CONTENT.md): a model file is drawn with its skeleton, and its moves hit through
    effect_type's effect tables."""

    def file_pack(self, model=FILE_MODEL, mmd=None, pack_extra="", files=None):
        """content_check over pack f, whose Digimon a has model = <model> (lines after it allowed) and model.mmd (a
        synthetic 3-object TMD unless given), plus files {path in the pack: bytes}: (code, stdout lines)."""
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"f": (pack_toml("f", pack_extra), {"a": digimon(model=model)})})
            with open(os.path.join(tmp, "f", "digimon", "a", "model.mmd"), "wb") as fh:
                fh.write(tmd_mmd() if mmd is None else mmd)
            for rel, b in (files or {}).items():
                with open(os.path.join(tmp, "f", rel), "wb") as fh:
                    fh.write(b)
            return run(CHECK, "check", tmp)[:2]

    @staticmethod
    def skeleton(pairs, effect='"stock:digimon/agumon"', model='"model.mmd"'):
        return '%s\nskeleton = %s\neffect_type = %s' % (model, json.dumps(pairs), effect)

    def test_skeleton_and_effect_type_load_clean(self):
        self.assertEqual(self.file_pack(), (0, []))

    def test_skeleton_parent_must_precede(self):
        self.assertEqual(self.file_pack(self.skeleton([[-1, -1], [0, 0], [1, 2]])),
                         (1, [WHERE + "skeleton[2]: parent 2 is not an earlier bone (-1, or 0 to 1)"]))
        self.assertEqual(self.file_pack(self.skeleton([[-1, 0]])),
                         (1, [WHERE + "skeleton[0]: parent 0 is not an earlier bone (-1: the first bone has none)"]))

    def test_skeleton_object_past_model(self):
        self.assertEqual(self.file_pack(self.skeleton([[-1, -1], [2, 0], [3, 1]])),
                         (1, [WHERE + "skeleton[2]: object 3 is not in 'model.mmd', which has 3 objects (0 to 2)"]))

    def test_skeleton_object_unreadable_model(self):
        """A model whose TMD header cannot be read has no object to name."""
        code, out = self.file_pack(self.skeleton([[-1, -1], [0, 0]]), mmd=bytes(64))
        self.assertEqual((code, out), (1, [WHERE + "skeleton[1]: object 0 is not in 'model.mmd', whose TMD header "
                                           "cannot be read"]))

    def test_skeleton_minus_one_object_allowed(self):
        self.assertEqual(self.file_pack(self.skeleton([[-1, -1], [-1, 0], [2, 1]])), (0, []))

    def test_skeleton_35_bones_refused(self):
        bones = [[-1, -1]] + [[0, i] for i in range(33)]
        self.assertEqual(self.file_pack(self.skeleton(bones)), (0, []))
        self.assertEqual(self.file_pack(self.skeleton(bones + [[0, 0]])),
                         (1, [WHERE + "skeleton: at most 34 entries (has 35)"]))

    def test_skeleton_pair_shape(self):
        for pair in ([1], [1, 2, 3], [1, "x"], 5):
            code, out = self.file_pack(self.skeleton([[-1, -1], pair]))
            self.assertEqual((code, out), (1, [WHERE + "skeleton[1]: expected two whole numbers [a, b]"]), pair)
        code, out = self.file_pack(self.skeleton([[-1, -1], [128, 0]]))
        self.assertEqual((code, out), (1, [WHERE + "skeleton[1][0]: 128 is out of range -1..127"]))

    def test_skeleton_with_stock_model_refused(self):
        code, out = self.file_pack(self.skeleton([[-1, -1]], model='"stock:model/agum"'))
        self.assertEqual((code, out), (1, [WHERE + "skeleton: skeleton is for a model file; a stock model lends its own"]))

    def test_effect_type_pack_key_refused(self):
        code, out = self.file_pack(self.skeleton([[-1, -1]], effect='"f:digimon/a"'))
        self.assertEqual((code, out), (1, [WHERE + "effect_type: effect_type must be a stock Digimon (its effect tables "
                                           "are on the disc)"]))
        code, out = self.file_pack(self.skeleton([[-1, -1]], effect="177"))
        self.assertEqual((code, out), (1, [WHERE + "effect_type: 177 is out of range 0..176"]))

    def test_effect_type_with_stock_model_ok(self):
        self.assertEqual(self.file_pack('"stock:model/agum"\neffect_type = "stock:digimon/gabumon"'), (0, []))
        self.assertEqual(self.file_pack('"stock:model/agum"\neffect_type = 17'), (0, []))

    def test_file_model_warnings(self):
        w = ["warning: " + x for x in model_warns(WHERE + "model", "model.mmd")]
        self.assertEqual(self.file_pack('"model.mmd"'), (0, w))
        self.assertEqual(self.file_pack('"model.mmd"\nskeleton = [[-1, -1]]'), (0, w[1:]))
        self.assertEqual(self.file_pack('"model.mmd"\neffect_type = 3'), (0, w[:1]))

    def test_override_cross_checks(self):
        """An override's skeleton and effect_type are checked as the file's are, against the override's own model."""
        ov = '[override."f:digimon/a"]\n%s\n'
        code, out = self.file_pack('"stock:model/agum"', pack_extra=ov % 'effect_type = "f:digimon/a"')
        self.assertEqual((code, out), (1, ['f/pack.toml:override."f:digimon/a".effect_type: effect_type must be a stock '
                                           'Digimon (its effect tables are on the disc)']))
        code, out = self.file_pack('"stock:model/agum"', pack_extra=ov % 'skeleton = [[-1, -1], [0, 1]]')
        self.assertEqual((code, out), (1, ['f/pack.toml:override."f:digimon/a".skeleton[1]: parent 1 is not an earlier '
                                           'bone (-1, or 0 to 0)']))
        code, out = self.file_pack('"stock:model/agum"', pack_extra=ov % ('model = "digimon/a/model.mmd"\neffect_type = 3'
                                                                          '\nskeleton = [[-1, -1], [3, 0]]'))
        self.assertEqual((code, out), (1, ['f/pack.toml:override."f:digimon/a".skeleton[1]: object 3 is not in '
                                           "'digimon/a/model.mmd', which has 3 objects (0 to 2)"]))

    def test_override_skeleton_against_the_entrys_model(self):
        """An override setting only skeleton is checked against the model the fill uses: the entry's model file."""
        ov = '[override."f:digimon/a"]\nskeleton = %s\n'
        self.assertEqual(self.file_pack(pack_extra=ov % "[[-1, -1], [2, 0]]"), (0, []))
        self.assertEqual(self.file_pack(pack_extra=ov % "[[-1, -1], [3, 0]]"),
                         (1, ['f/pack.toml:override."f:digimon/a".skeleton[1]: object 3 is not in \'model.mmd\', which '
                              'has 3 objects (0 to 2)']))

    def test_override_skeleton_beside_a_stock_model_refused(self):
        """A skeleton the fill would drop (beside a stock model) is refused, whichever of the two the override set."""
        code, out = self.file_pack('"stock:model/agum"', pack_extra='[override."f:digimon/a"]\nskeleton = [[-1, -1]]\n')
        self.assertEqual((code, out), (1, ['f/pack.toml:override."f:digimon/a".skeleton: skeleton is for a model file; '
                                           'a stock model lends its own']))
        code, out = self.file_pack(pack_extra='[override."f:digimon/a"]\nmodel = "stock:model/agum"\n')
        self.assertEqual((code, out), (1, ['f/pack.toml:override."f:digimon/a".model: skeleton is for a model file; a '
                                           'stock model lends its own']))

    def test_override_model_on_an_entry_with_a_skeleton(self):
        """An override setting only a model file keeps the entry's skeleton and effect_type: no false warning, and the
        skeleton is checked against the new model."""
        ov = '[override."f:digimon/a"]\nmodel = "%s"\n'
        self.assertEqual(self.file_pack(pack_extra=ov % "digimon/a/model.mmd"), (0, []))
        code, out = self.file_pack(pack_extra=ov % "small.mmd", files={"small.mmd": tmd_mmd(objects=2)})
        self.assertEqual((code, out), (1, ['f/pack.toml:override."f:digimon/a".model: \'small.mmd\', which has 2 '
                                           'objects (0 to 1), lacks object 2 that skeleton[3] names']))

    def test_schema_json_skeleton(self):
        code, out, err = run(CHECK, "schema", "digimon")
        self.assertEqual(code, 0, err)
        doc = json.loads("\n".join(out))
        sk = doc["properties"]["skeleton"]
        self.assertEqual((sk["type"], sk["minItems"], sk["maxItems"]), ("array", 1, 34))
        self.assertEqual(sk["items"], {"type": "array", "minItems": 2, "maxItems": 2,
                                       "items": {"type": "integer", "minimum": -1, "maximum": 127}})
        self.assertEqual(doc["properties"]["effect_type"]["anyOf"][1], {"type": "integer", "minimum": 0, "maximum": 176})
        self.assertNotIn("skeleton", doc["required"])
        self.assertNotIn("effect_type", doc["required"])

    @unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s to read the models from" % DISC)
    def test_object_count_of_stock_mmd(self):
        """Every stock MMD that fits the partner buffer, read from the disc at test time into a temp pack: its object
        count as content_check reads it (content_mmd_object_count: object count - 1 accepted, object count refused,
        naming the count) equals the TMD header parsed here, is at least 1, and is greater than the highest object the
        stock skeleton of its first species names."""
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        sys.dont_write_bytecode = True  # dw_tables is imported from tools/: leave no __pycache__
        from dw_tables import Disc
        d = Disc(DISC)
        self.addCleanup(d.f.close)
        skel_ptrs, names_at, data_at = 0x8011CE60, 0x8011D19C, 0x8012CEB4  # DIGIMON_SKELETONS, MMD names, DIGIMON_DATA
        first = {}
        for t in range(180):
            name = d.str_at(names_at, t)
            if name and name + ".MMD" in d.files and name not in first:
                first[name] = t
        entries, want = {}, {}
        for name, t in first.items():
            mmd = d.read(name + ".MMD")
            if len(mmd) > 0x18800:
                continue
            tmd = struct.unpack_from("<I", mmd, 0)[0]
            magic, _flags, count = struct.unpack_from("<3I", mmd, tmd)
            self.assertEqual(magic, 0x41, name)
            self.assertGreaterEqual(count, 1, name)
            bones = struct.unpack_from("<i", d.ex(data_at + 52 * t, 52), 20)[0]
            sk = d.ex(struct.unpack("<I", d.ex(skel_ptrs + 4 * t, 4))[0], 2 * bones)
            pairs = [list(struct.unpack_from("<bb", sk, 2 * i)) for i in range(bones)]
            self.assertLess(max([o for o, _ in pairs] + [-1]), count, name)
            folder = "m%d" % t
            entries[folder] = (mmd, pairs + [[count - 1, -1], [count, -1]])
            want[folder] = ("f/digimon/%s/digimon.toml:skeleton[%d]: object %d is not in 'model.mmd', which has %d "
                            "objects (0 to %d)" % (folder, bones + 1, count, count, count - 1))
        print("MEASURE %d stock MMDs checked (of %d named)" % (len(entries), len(first)), flush=True)
        self.assertGreater(len(entries), 100)
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"f": (pack_toml("f"), {k: digimon(model='"model.mmd"\nskeleton = %s' % json.dumps(p))
                                                    for k, (_m, p) in entries.items()})})
            for k, (mmd, _p) in entries.items():
                with open(os.path.join(tmp, "f", "digimon", k, "model.mmd"), "wb") as fh:
                    fh.write(mmd)
            code, out, err = run(CHECK, "check", tmp)
        problems = [ln for ln in out if not ln.startswith("warning: ")]
        self.assertEqual(code, 1, err)
        self.assertEqual(sorted(problems), sorted(want.values()))


DW15 = os.path.normpath(os.path.join(ROOT, "..", "dw15-release", "patched", "digimon_world_1_5_test1.bin"))
DW15_TARGET_SHA256 = "c51099d7b2cf44401eca5a54f7838f85205bccfff207b72dc2de7675ec6b8826"
DW15_FAULT_LBA = 166798  # the ALLTIM copy's row 114 (165772 + 114 * 9), a sector the converter must read
DW15_VERSION = int(re.search(r"(?m)^#define DW15_CONVERTER_VERSION (\d+)$",
                             read(os.path.join(ROOT, "content", "dw15_convert.h"))).group(1))


def tree(d):
    """{relative path with '/': bytes} of every file under d."""
    out = {}
    for base, _dirs, names in os.walk(d):
        for n in names:
            p = os.path.join(base, n)
            out[os.path.relpath(p, d).replace(os.sep, "/")] = raw(p)
    return out


def git_status():
    return subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=ROOT, capture_output=True,
                          text=True, check=True).stdout


class Dw15Convert(unittest.TestCase):
    """content_check convert-dw15: the 42 Digimon of Digimon World 1.5 as one pack, from the developer's own stock and
    1.5 images. Every output goes to a tempfile.mkdtemp() folder removed afterwards; nothing derived from either disc is
    ever written into the repo."""

    @classmethod
    def setUpClass(cls):
        for need in (DISC, DW15):
            if not os.path.isfile(need):
                print("SKIP: needs %s" % need, file=sys.stderr, flush=True)
                raise unittest.SkipTest("SKIP: needs %s" % need)
        cls.status = git_status()
        cls.tmp = tempfile.mkdtemp(prefix="dw15conv")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.good = None

    @classmethod
    def tearDownClass(cls):
        if git_status() != cls.status:
            raise AssertionError("Dw15Convert left files in the repo:\n" + git_status())

    @staticmethod
    def convert(out, *extra, exe=CHECK, dw15=DW15):
        """(code, stdout lines, stderr) of convert-dw15 into out."""
        return run(exe, "convert-dw15", out, "--disc", DISC, "--dw15", dw15, *extra)

    @staticmethod
    def state(d):
        code, out, err = run(CHECK_TEST, "dw15-state", d)
        assert code == 0 and len(out) == 1, (code, out, err)
        return out[0]

    def built(self):
        """The class's converted pack (<tmp>/packs/dw15), converted once."""
        cls = type(self)
        if cls.good is None:
            out = os.path.join(cls.tmp, "packs", "dw15")
            code, lines, err = self.convert(out)
            self.assertEqual((code, lines), (0, ["built 42 Digimon"]), err)
            cls.good = out
        return cls.good

    def fresh_dir(self):
        d = tempfile.mkdtemp(prefix="dw15t", dir=self.tmp)
        return d

    def test_converts_42_and_checks_clean(self):
        pack = self.built()
        code, out, err = run(CHECK, "check", os.path.dirname(pack), "--disc", DISC)
        self.assertEqual((code, out), (0, []), err)  # no problem and no warning line
        self.assertIn("1 pack(s), 1 loaded, 0 problem(s)", err)
        self.assertIn("pack dw15 1.0.0", err)
        self.assertEqual(len(re.findall(r"^  dw15:digimon/[a-z0-9_]+$", err, re.M)), 42, err)
        files = tree(pack)
        folders = sorted({p.split("/")[1] for p in files if p.startswith("digimon/")})
        self.assertEqual(len(folders), 42)
        self.assertEqual(sum(p.endswith("/model.mmd") for p in files), 39)
        self.assertEqual(sum(p.endswith("/texture.tim") for p in files), 42)
        tomls = {f: files["digimon/%s/digimon.toml" % f].decode() for f in folders}
        voiced = [f for f, t in tomls.items() if re.search(r"^voice = ", t, re.M)]
        self.assertEqual((len(voiced), 42 - len(voiced)), (18, 24))
        for f, t in tomls.items():
            self.assertRegex(t, r"(?m)^effect_type = \"stock:digimon/[a-z0-9_]+\"$", f)
            own = "digimon/%s/model.mmd" % f in files
            self.assertEqual(bool(re.search(r"(?m)^skeleton = \[\[", t)), own, f)
            self.assertEqual(bool(re.search(r'(?m)^model = "model.mmd"$', t)), own, f)

    def test_two_runs_identical(self):
        a = self.built()
        b = os.path.join(self.fresh_dir(), "elsewhere", "dw15")
        os.makedirs(b)  # an empty folder and an empty .old are the converter's to replace
        os.makedirs(b + ".old")
        code, out, err = self.convert(b)
        self.assertEqual((code, out), (0, ["built 42 Digimon"]), err)
        self.assertFalse(os.path.exists(b + ".old"))
        self.assertEqual(raw(os.path.join(a, "generated.sha256")), raw(os.path.join(b, "generated.sha256")))
        self.assertEqual(tree(a), tree(b))

    def test_rerun_rewrites_nothing(self):
        pack = self.built()

        def stamps():
            out = {}
            for base, dirs, names in os.walk(pack):
                for n in dirs + names:
                    p = os.path.join(base, n)
                    out[p] = os.stat(p).st_mtime_ns
            out[pack] = os.stat(pack).st_mtime_ns
            return out

        before = stamps()
        code, out, err = self.convert(pack)
        self.assertEqual((code, out), (0, ["fresh"]), err)
        self.assertEqual(stamps(), before)
        for side in (".tmp", ".old"):
            self.assertFalse(os.path.exists(pack + side))

    def test_hand_edits_make_it_stale(self):
        good = self.built()
        clean = tree(good)
        self.assertEqual(self.state(good), "fresh")
        model = next(p for p in sorted(clean) if p.endswith("/model.mmd"))
        texture = next(p for p in sorted(clean) if p.endswith("/texture.tim"))

        def flip_byte(d):
            with open(os.path.join(d, model), "r+b") as f:
                f.seek(100)
                b = f.read(1)
                f.seek(100)
                f.write(bytes([b[0] ^ 0xFF]))

        def stray(d):
            with open(os.path.join(d, "digimon", "stray.txt"), "wb") as f:
                f.write(b"x")

        def old_version(d):
            p = os.path.join(d, "pack.toml")
            t = raw(p).replace(b"converter_version = %d\n" % DW15_VERSION, b"converter_version = 0\n")
            with open(p, "wb") as f:
                f.write(t)

        def old_version_listed(d):
            """An older converter's own consistent pack: generated.sha256 lists the edited pack.toml's hash."""
            old_version(d)
            sums = os.path.join(d, "generated.sha256")
            h = hashlib.sha256(raw(os.path.join(d, "pack.toml"))).hexdigest()
            t = re.sub(rb"(?m)^[0-9a-f]{64}  pack\.toml$", ("%s  pack.toml" % h).encode(), raw(sums))
            with open(sums, "wb") as f:
                f.write(t)

        edits = {"one byte of a model.mmd": flip_byte, "a deleted texture.tim":
                 lambda d: os.remove(os.path.join(d, texture)), "a stray file": stray,
                 "converter_version = 0": old_version, "converter_version = 0, listed": old_version_listed}
        for what, edit in edits.items():
            with self.subTest(what):
                d = os.path.join(self.fresh_dir(), "dw15")
                shutil.copytree(good, d)
                edit(d)
                self.assertNotEqual(tree(d), clean)
                self.assertTrue(self.state(d).startswith("stale: "), self.state(d))
                if what.endswith("listed"):
                    self.assertEqual(self.state(d), "stale: converter_version 0, now %d" % DW15_VERSION)
                code, out, err = self.convert(d)
                self.assertEqual((code, out), (0, ["built 42 Digimon"]), err)
                self.assertEqual(self.state(d), "fresh")
                self.assertEqual(tree(d), clean)

    def test_refuses_what_it_did_not_write(self):
        """out (or its .tmp / .old sibling) that is neither absent, an empty folder nor a dw15_convert pack is refused,
        the error names it, and nothing is touched."""
        base = self.fresh_dir()

        def keep(d):
            os.makedirs(d)
            with open(os.path.join(d, "keep.txt"), "wb") as f:
                f.write(b"keep")
            return d

        afile = os.path.join(base, "afile")
        with open(afile, "wb") as f:
            f.write(b"keep")
        cases = {"a folder with keep.txt": (keep(os.path.join(base, "mine")),) * 2, "a file": (afile, afile),
                 "a foreign .tmp": (os.path.join(base, "a"), keep(os.path.join(base, "a.tmp"))),
                 "a foreign .old": (os.path.join(base, "b"), keep(os.path.join(base, "b.old")))}
        for what, (out, named) in cases.items():
            with self.subTest(what):
                before = (sorted(os.listdir(base)), tree(base))
                code, lines, err = self.convert(out)
                self.assertEqual(code, 1, lines)
                self.assertIn(named, "\n".join(lines) + err)
                self.assertEqual((sorted(os.listdir(base)), tree(base)), before)

    def test_missing_state(self):
        self.assertEqual(self.state(os.path.join(self.fresh_dir(), "none")), "missing")

    def test_wrong_image_refused_nothing_written(self):
        out = os.path.join(self.fresh_dir(), "dw15")
        code, lines, err = self.convert(out, dw15=DISC)
        self.assertEqual(code, 1)
        self.assertIn(DW15_TARGET_SHA256, "\n".join(lines) + err)
        self.assertIn(DISC, "\n".join(lines) + err)
        self.assertFalse(os.path.exists(out))
        self.assertFalse(os.path.exists(out + ".tmp"))

    def test_read_failure_leaves_old_pack(self):
        d = os.path.join(self.fresh_dir(), "dw15")
        shutil.copytree(self.built(), d)
        p = os.path.join(d, "pack.toml")  # stale first, so the converter runs and reaches the fault
        with open(p, "wb") as f:
            f.write(raw(os.path.join(self.built(), "pack.toml")).replace(
                b"converter_version = %d\n" % DW15_VERSION, b"converter_version = 0\n"))
        self.assertTrue(self.state(d).startswith("stale: "))
        before = tree(d)
        code, out, err = self.convert(d, "--fail-at-lba", str(DW15_FAULT_LBA), exe=CHECK_TEST)
        self.assertEqual(code, 1, out)
        self.assertIn("cannot read 1.5 sector %d" % DW15_FAULT_LBA, "\n".join(out) + err)
        self.assertEqual(tree(d), before)
        for side in (".tmp", ".old"):
            self.assertFalse(os.path.exists(d + side))

    def test_matches_scratch_helper(self):
        """Type 207 through tools/dw15_scratch.py, a second reader of the same addresses."""
        import tomllib
        pack = self.built()
        scratch = os.path.join(self.fresh_dir(), "scratch")
        p = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "tools", "dw15_scratch.py"), "--out", scratch,
                            "--type", "207", "--dw15", DW15], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        want = os.path.join(scratch, "digimon", "t207")
        # 207's folder: its name's key (the converter's rule), "_207" when a lower id took it
        sys.dont_write_bytecode = True
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from dw15_image import RELOCATED, Disc, Exe
        disc = Disc(DW15)
        try:
            name = Exe(disc.file("/SLUS_010.32"), RELOCATED).at(0x801F4300 + 207 * 0x34, 20).split(b"\0")[0]
        finally:
            disc.m.close()
            disc.f.close()
        key = re.sub(rb"[^a-z0-9]", b"", name.lower()).decode()
        got = os.path.join(pack, "digimon", key + "_207" if os.path.isdir(os.path.join(pack, "digimon", key + "_207"))
                           else key)
        for f in ("model.mmd", "texture.tim"):
            self.assertEqual(raw(os.path.join(got, f)), raw(os.path.join(want, f)), f)
        a = tomllib.loads(read(os.path.join(got, "digimon.toml")))
        b = tomllib.loads(read(os.path.join(want, "digimon.toml")))
        for f in ("skeleton", "effect_type"):
            self.assertEqual(a[f], b[f], f)

    @classmethod
    def facts(cls):
        """Read here from the two images, independently of the converter: keys {key: 1.5 id} (the converter's rule),
        remap {id: (move, two_hit, slot)} (the u16 at 0x801F07E0 + 2(id - 180), when not 0), sleep {id: anim} (the stub
        at 0x801F9F80: li t1, <type> ... li a1, <anim> pairs up to its j), efe(slot) (EFEDAT record 178 + slot, 10
        sectors, through 1.5's file table), row15(move) and stock_row(move) (MOVE_DATA)."""
        if getattr(cls, "_facts", None):
            return cls._facts
        sys.dont_write_bytecode = True
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from dw15_image import RELOCATED, Disc, Exe
        from dw15_scratch import file_table
        disc, stock = Disc(DW15), Disc(DISC)
        cls.addClassCleanup(lambda: [x.close() for d in (disc, stock) for x in (d.m, d.f)])
        exe = Exe(disc.file("/SLUS_010.32"), RELOCATED)
        sexe = Exe(stock.file("/SLUS_010.32"))
        u16 = lambda a: struct.unpack("<H", exe.at(a, 2))[0]
        keys = {}
        for t in [114] + list(range(180, 217)) + [220, 221, 222, 240]:
            key = re.sub(rb"[^a-z0-9]", b"", exe.at(0x801F4300 + t * 0x34, 20).split(b"\0")[0].lower()).decode()
            keys[key + "_%d" % t if key in keys else key] = t
        remap = {t: (u16(0x801F07E0 + 2 * (t - 180)) >> 9, u16(0x801F07E0 + 2 * (t - 180)) >> 8 & 1,
                     u16(0x801F07E0 + 2 * (t - 180)) & 0xFF) for t in keys.values() if t >= 180}
        remap = {t: r for t, r in remap.items() if any(r)}
        sleep, a, t = {}, 0x801F9F80, None
        for _ in range(64):  # the converter's SLEEP_STUB_MAX
            w = struct.unpack("<I", exe.at(a, 4))[0]
            if w >> 26 == 2:
                break
            if w >> 16 == 0x2409:
                t = w & 0xFFFF
            elif w >> 16 == 0x2405:
                sleep[t] = w & 0xFFFF
            a += 4
        else:
            raise AssertionError("1.5's sleep stub has no jump within 64 words")
        lba = file_table(exe)["EFEDAT.EFE"][0]
        cls._facts = dict(keys=keys, remap=remap, sleep=sleep,
                          efe=lambda slot: disc.user((lba + (178 + slot) * 10) * 2048, 20480),
                          row15=lambda m: exe.at(0x8012ABEC + 16 * m, 16),
                          stock_row=lambda m: sexe.at(0x8012623C + 16 * m, 16))
        return cls._facts

    def tomls(self):
        pack = self.built()
        return {k: read(os.path.join(pack, "digimon", k, "digimon.toml")) for k in self.facts()["keys"]}

    def test_finishers_written(self):
        """Exactly the species with a remap entry have a [finisher]: effect the EFEDAT record unchanged (+0x30 still
        1.5's id; the lent id is written when served), numbers 1.5's row (a stock key when stock's row is the same),
        two_hit the remap bit, name the MMD's last 16 B, stand_in a stock finisher. content_check resolves each."""
        pack, f, tomls = self.built(), self.facts(), self.tomls()
        want = sorted(k for k, t in f["keys"].items() if t in f["remap"])
        self.assertTrue(want)
        self.assertEqual(sorted(k for k, t in tomls.items() if re.search(r"(?m)^\[finisher\]$", t)), want)
        code, out, err = run(CHECK, "check", os.path.dirname(pack), "--disc", DISC)
        self.assertEqual((code, out), (0, []), err)
        lines = dict(re.findall(r"(?m)^finisher: dw15:digimon/([a-z0-9_]+): (.*)$", err))
        self.assertEqual(sorted(lines), want, err)
        code, out, err = run(CHECK, "stock-keys", "--disc", DISC)  # the disc's names, as the converter reads them
        self.assertEqual(code, 0, err)
        moves = {int(i): k for i, k in re.findall(r"^\| (\d+) \| `(stock:move/[a-z0-9_]+)` \|", "\n".join(out), re.M)}
        for k in want:
            move, two, slot = f["remap"][f["keys"][k]]
            m = re.fullmatch(r"stand_in (\d+) \(given\), two_hit (true|false), name '(.*)', row ([0-9a-f]{32}), "
                             r"effect finisher\.efe (\d+) B", lines[k])
            self.assertTrue(m, lines[k])
            efe = raw(os.path.join(pack, "digimon", k, "finisher.efe"))
            tail = raw(os.path.join(pack, "digimon", k, "model.mmd"))[-16:].split(b"\0")[0].decode("ascii")
            self.assertIn(int(m.group(1)), range(0x3A, 0x71), k)
            self.assertEqual(m.group(2), "true" if two else "false", k)
            self.assertIn('\nname = "%s"\n' % tail, tomls[k].split("\n[finisher]\n")[1], k)  # stderr: game bytes
            self.assertEqual(m.group(4), f["row15"](move).hex(), k)
            self.assertEqual((efe, int(m.group(5))), (f["efe"](slot), 20480), k)
            self.assertEqual(struct.unpack_from("<i", efe, 0x30)[0], 0x1B2 + slot, k)
            keyed = re.findall(r'(?m)^numbers = "(stock:move/[a-z0-9_]+)"$', tomls[k])
            want_keyed = [moves[move]] if f["row15"](move) == f["stock_row"](move) else []
            self.assertEqual(keyed, want_keyed, k)
        for k in set(f["keys"]) - set(want):
            self.assertFalse(os.path.exists(os.path.join(pack, "digimon", k, "finisher.efe")), k)

    def test_sleep_written(self):
        f, tomls = self.facts(), self.tomls()
        self.assertTrue(f["sleep"])
        self.assertEqual(set(f["sleep"].values()), {20})
        got = {k: int(n) for k, t in tomls.items() for n in re.findall(r"(?m)^sleep_anim = (\d+)$", t)}
        self.assertEqual(got, {k: 20 for k, t in f["keys"].items() if t in f["sleep"]})

    def test_voices_written(self):
        """Exactly 24 species (those whose VBALL/VLALL pair is no stock Digimon's) have a [voice] table and no voice key:
        each file the whole chunk (7 and 15 sectors) starting with a pBAV header; the other 18 keep a stock key.
        content_check accepts the pack."""
        pack, tomls = self.built(), self.tomls()
        own = sorted(k for k, t in tomls.items() if re.search(r"(?m)^\[voice\]$", t))
        self.assertEqual(len(own), 24, own)
        for k, t in tomls.items():
            if k not in own:
                self.assertRegex(t, r'(?m)^voice = "stock:voice/[a-z0-9_]+"$', k)
                continue
            self.assertNotRegex(t, r"(?m)^voice = ", k)
            self.assertIn('\n[voice]\nbattle = "voice_battle.vhb"\nfield = "voice_field.vhb"\n', t, k)
            for rel, n in (("voice_battle.vhb", 14336), ("voice_field.vhb", 30720)):
                b = raw(os.path.join(pack, "digimon", k, rel))
                vh = struct.unpack_from("<I", b, 0)[0]
                self.assertEqual((len(b), b[vh:vh + 4]), (n, b"pBAV"), (k, rel))
        code, out, err = run(CHECK, "check", os.path.dirname(pack))
        self.assertEqual((code, out), (0, []), err)

    def test_starters_written(self):
        """Exactly 1.5's four starters have a [starter] table, each naming the move 1.5's starter table gives (Veemon and
        Guilmon Spit Fire, Wormmon Poison Claw, Renamon Sonic Jab, GAME.md 3.2); no `starter = true` is left."""
        tomls = self.tomls()
        got = {k: re.search(r'(?m)^\[starter\]\nmove = "(stock:move/[a-z_]+)"$', t) for k, t in tomls.items()}
        got = {k: m.group(1) for k, m in got.items() if m}
        self.assertEqual(got, {"veemon": "stock:move/spit_fire", "guilmon": "stock:move/spit_fire",
                               "wormmon": "stock:move/poison_claw", "renamon": "stock:move/sonic_jab"})
        self.assertFalse([k for k, t in tomls.items() if re.search(r"(?m)^starter = ", t)])

    def test_eggs_written(self):
        """Exactly 1.5's four new eggs have an [egg] table with the shape 1.5's egg table gives (GAME.md 8.8): chicomon
        1, leafmon 0, pabumon 2, jyarimon 3; no `egg = ` line is written."""
        tomls = self.tomls()
        got = {k: int(m.group(1)) for k, t in tomls.items()
               for m in [re.search(r"(?m)^\[egg\]\nshape = (\d)$", t)] if m}
        self.assertEqual(got, {"chicomon": 1, "leafmon": 0, "pabumon": 2, "jyarimon": 3})
        self.assertFalse([k for k, t in tomls.items() if re.search(r"(?m)^egg = ", t)])

    def test_egg_looks_written(self):
        """1.5's four new eggs each get [egg] texture and icon files (GAME.md 8.8): the texture a 96 x 80 4-bit TIM of
        1.5's egg art with its palette (TAMA.TIM CLUT row t - 4, colours 16-31), the icon a 32 x 32 one, 1.5's 28 x 32
        picture centred (two transparent columns a side); the four palettes differ; content_check takes the pack."""
        pack, tomls = self.built(), self.tomls()
        pals = []
        for k in ("chicomon", "leafmon", "pabumon", "jyarimon"):
            self.assertRegex(tomls[k], r'(?m)^\[egg\]\nshape = \d\ntexture = "egg_texture.tim"\nicon = "egg_icon.tim"$')
            tex = raw(os.path.join(pack, "digimon", k, "egg_texture.tim"))
            ico = raw(os.path.join(pack, "digimon", k, "egg_icon.tim"))
            self.assertEqual((len(tex), len(ico)), (3904, 576))
            self.assertEqual(struct.unpack_from("<IIIHHHH", tex, 0)[1:], (8, 44, 0, 0, 16, 1))
            self.assertEqual(struct.unpack_from("<IHHHH", tex, 52), (12 + 3840, 0, 0, 24, 80))
            self.assertEqual(struct.unpack_from("<IHHHH", ico, 52), (12 + 512, 0, 0, 8, 32))
            self.assertEqual(tex[20:52], ico[20:52], k + ": the icon takes the texture's palette")
            for y in range(32):
                row = ico[64 + 16 * y:64 + 16 * y + 16]
                self.assertEqual((row[0], row[15]), (0, 0), "%s: icon row %d has its two side columns empty" % (k, y))
            self.assertTrue(any(ico[64:]), k + ": the icon has a picture")
            pals.append(tex[20:52])
        self.assertEqual(len(set(pals)), 4, "four palettes of their own")
        self.assertEqual(run(CHECK, "check", os.path.dirname(pack))[:2], (0, []))

    def test_guide_written(self):
        """Exactly 1.5's guide, Renamon 240 (renamon_240), is marked `guide = true` (Part 5)."""
        tomls = self.tomls()
        self.assertEqual([k for k, t in tomls.items() if re.search(r"(?m)^guide = true$", t)], ["renamon_240"])

    def test_previous_version_rebuilds(self):
        """A pack of the previous converter_version (its own consistent generated.sha256) is stale, and the converter
        rebuilds it."""
        good = self.built()
        d = os.path.join(self.fresh_dir(), "dw15")
        shutil.copytree(good, d)
        p, sums = os.path.join(d, "pack.toml"), os.path.join(d, "generated.sha256")
        t = raw(p).replace(b"converter_version = %d\n" % DW15_VERSION,
                           b"converter_version = %d\n" % (DW15_VERSION - 1))
        with open(p, "wb") as fh:
            fh.write(t)
        s = re.sub(rb"(?m)^[0-9a-f]{64}  pack\.toml$", b"%s  pack.toml" % hashlib.sha256(t).hexdigest().encode(),
                   raw(sums))
        with open(sums, "wb") as fh:
            fh.write(s)
        self.assertEqual(self.state(d), "stale: converter_version %d, now %d" % (DW15_VERSION - 1, DW15_VERSION))
        code, out, err = self.convert(d)
        self.assertEqual((code, out), (0, ["built 42 Digimon"]), err)
        self.assertEqual(tree(d), tree(good))

    def test_tmp_pack_toml_atomic(self):
        """A .tmp an interrupted pack.toml write leaves (only pack.toml.part) does not block the next conversion; one
        holding anything else besides is still refused."""
        d = os.path.join(self.fresh_dir(), "dw15")
        os.makedirs(d + ".tmp")
        open(os.path.join(d + ".tmp", "pack.toml.part"), "wb").close()
        code, out, err = self.convert(d)
        self.assertEqual((code, out), (0, ["built 42 Digimon"]), err)
        self.assertFalse(os.path.exists(d + ".tmp"))
        self.assertEqual(tree(d), tree(self.built()))
        e = os.path.join(self.fresh_dir(), "dw15")
        os.makedirs(e + ".tmp")
        for n in ("pack.toml.part", "keep.txt"):
            open(os.path.join(e + ".tmp", n), "wb").close()
        code, out, err = self.convert(e)
        self.assertEqual(code, 1, out)
        self.assertIn(e + ".tmp", "\n".join(out) + err)
        self.assertEqual(sorted(os.listdir(e + ".tmp")), ["keep.txt", "pack.toml.part"])

    def test_no_output_in_repo(self):
        self.built()
        self.assertEqual(git_status(), self.status)


def mon(level, chart=""):
    """The good example Digimon at a level, its [chart] table replaced by chart (TOML lines)."""
    return digimon(level='"%s"' % level).split("\n[chart]\n")[0] + "\n[chart]\n" + chart


@unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s: the chart's stock cells and levels come from it" % DISC)
class Chart(unittest.TestCase):
    """content_chart_layout (content/content_chart.h): page 0 is the stock chart, pages 1+ the roster, stock 62-65 once
    raised and pack Digimon, by level. content_check_test chart-layout prints 'page column row key icon' per box."""

    def layout(self, packs=None, *flags, files=()):
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, packs or {})
            for rel, b in files:
                with open(os.path.join(tmp, rel), "wb") as f:
                    f.write(b)
            code, out, err = run(CHECK_TEST, "chart-layout", tmp, *flags)
        self.assertEqual(code, 0, out + [err])
        boxes = [line.split() for line in out if not line.startswith("warning: ")]
        warnings = [line for line in out if line.startswith("warning: ")]
        return [(int(p), int(c), int(r), k, i) for p, c, r, k, i in boxes], warnings

    @staticmethod
    def stock_keys(lo, hi):
        _, out, _ = run(CHECK, "stock-keys")
        rows = dict(re.findall(r"^\| (\d+) \| `(stock:digimon/[^`]+)` \|$", "\n".join(out), re.M))
        return [rows[str(i)] for i in range(lo, hi + 1)]

    def test_no_packs_roster_off_is_one_page(self):
        boxes, warnings = self.layout()
        # the stock table's 61 rows; its loops' 62nd box lands off screen, so species 62 has no page-0 box (R8)
        self.assertEqual(len(boxes), 61, boxes)
        self.assertEqual({b[0] for b in boxes}, {0})
        self.assertEqual([b[3] for b in boxes], self.stock_keys(1, 61))
        self.assertEqual(boxes[0], (0, 0, 0, "stock:digimon/botamon", "stock"))
        self.assertEqual(len({(b[1], b[2]) for b in boxes}), 61)
        self.assertTrue(all(b[1] >= 0 and b[2] >= 0 for b in boxes), boxes)
        self.assertEqual(warnings, [])

    def test_roster_on_adds_pages_for_the_52(self):
        boxes, _ = self.layout(None, "--roster")
        page1 = [b for b in boxes if b[0] == 1]
        self.assertEqual(len([b for b in boxes if b[0] == 0]), 61)
        # 62 (WereGarurumon) is a candidate too, but its stock row is an empty stub with no level: not placed
        self.assertEqual(sorted(b[3] for b in page1), sorted(self.stock_keys(63, 114)))
        self.assertEqual(len(boxes), 61 + 52, "the 52 fit one page")
        self.assertTrue(all(b[4] == "placeholder" for b in page1), page1)  # no disc art given
        columns = {}
        for p, c, r, k, i in page1:
            columns.setdefault(c, []).append(r)
        self.assertEqual(sorted(columns), list(range(len(columns))))
        self.assertLessEqual(len(columns), 9)
        for c, rows in columns.items():
            self.assertEqual(rows, list(range(len(rows))), c)
            self.assertLessEqual(len(rows), 8 if c == 0 else 9, c)  # column 0's row 8 is the page button

    def test_pack_digimon_go_after_roster_by_level(self):
        levels = {"a": "fresh", "b": "in_training", "c1": "rookie", "c2": "rookie", "d": "champion", "e": "ultimate"}
        packs = {"p": (pack_toml("p"), {n: mon(lv) for n, lv in levels.items()})}
        boxes, _ = self.layout(packs)
        self.assertEqual([b for b in boxes if b[0] > 0],
                         [(1, 0, 0, "p:digimon/a", "placeholder"), (1, 1, 0, "p:digimon/b", "placeholder"),
                          (1, 2, 0, "p:digimon/c1", "placeholder"), (1, 2, 1, "p:digimon/c2", "placeholder"),
                          (1, 3, 0, "p:digimon/d", "placeholder"), (1, 4, 0, "p:digimon/e", "placeholder")])
        # with the roster on, a pack Rookie follows the roster's Rookies and comes before its Champions
        roster, _ = self.layout(None, "--roster")
        both, _ = self.layout({"p": (pack_toml("p"), {"c": mon("rookie")})}, "--roster")
        at = [b[3] for b in both].index("p:digimon/c")
        self.assertEqual(both[:at], roster[:at])
        self.assertTrue(set(self.stock_keys(62, 114)) & {b[3] for b in both[at + 1:]}, "grouped by level, not last")
        self.assertEqual(len(both), len(roster) + 1)

    def test_column_overflows_to_next_page(self):
        # column 0 holds 8 (its row 8 is the page button), the other 8 columns 9 Rookies each: 80 a page
        names = ["r%03d" % i for i in range(81)]
        boxes, _ = self.layout({"p": (pack_toml("p"), {n: mon("rookie") for n in names})})
        packed = [b for b in boxes if b[0] > 0]
        self.assertEqual([b[3] for b in packed], ["p:digimon/" + n for n in names])
        self.assertEqual(packed[7][:3], (1, 0, 7))
        self.assertEqual(packed[8][:3], (1, 1, 0))
        self.assertEqual(packed[79][:3], (1, 8, 8))
        self.assertEqual(packed[80][:3], (2, 0, 0))

    def test_hidden_stock_and_pack_are_absent(self):
        packs = {"p": (pack_toml("p", '[override."stock:digimon/agumon"]\nchart.hidden = true\n'),
                       {"h": mon("rookie", "hidden = true\n"), "v": mon("rookie", "hidden = false\n")})}
        boxes, _ = self.layout(packs)
        keys = [b[3] for b in boxes]
        self.assertEqual(len([b for b in boxes if b[0] == 0]), 60)
        self.assertNotIn("stock:digimon/agumon", keys)
        self.assertNotIn("p:digimon/h", keys)
        self.assertEqual(boxes[-1], (1, 0, 0, "p:digimon/v", "placeholder"))

    def test_non_rookie_column_holds_8(self):
        # past column 0 a Rookie column holds 9, any other band's 8: the 9th Champion starts the next column
        mons = dict([("a", mon("rookie"))] + [("c%d" % i, mon("champion")) for i in range(9)])
        boxes, _ = self.layout({"p": (pack_toml("p"), mons)})
        self.assertEqual([b[:3] for b in boxes if b[3].startswith("p:digimon/c")],
                         [(1, 1, r) for r in range(8)] + [(1, 2, 0)])

    def test_another_packs_override_hides_a_pack_digimon(self):
        packs = {"p": (pack_toml("p"), {"x": mon("rookie"), "y": mon("rookie")}),
                 "q": (pack_toml("q", 'load_after = ["p"]\n[override."p:digimon/x"]\nchart.hidden = true\n'), {})}
        keys = [b[3] for b in self.layout(packs)[0]]
        self.assertNotIn("p:digimon/x", keys)
        self.assertIn("p:digimon/y", keys)

    def test_two_packs_set_hidden_load_order_decides(self):
        hide = '[override."stock:digimon/agumon"]\nchart.hidden = %s\n'
        # ties load by id (a, then b: b wins); load_after puts a last (a wins)
        for after, shown in (("", True), ('load_after = ["b"]\n', False)):
            packs = {"a": (pack_toml("a", after + hide % "true"), {}), "b": (pack_toml("b", hide % "false"), {})}
            keys = [b[3] for b in self.layout(packs)[0]]
            self.assertEqual("stock:digimon/agumon" in keys, shown, after)

    def test_stock_63_65_only_when_raised_with_roster_off(self):
        self.assertEqual(len(self.layout()[0]), 61)
        boxes, _ = self.layout(None, "--raised", "stock:digimon/gigadramon,stock:digimon/koromon")
        self.assertEqual([b for b in boxes if b[0] > 0], [(1, 0, 0, "stock:digimon/gigadramon", "placeholder")])
        boxes, _ = self.layout(None, "--roster", "--raised", "stock:digimon/gigadramon")
        self.assertEqual([b[3] for b in boxes].count("stock:digimon/gigadramon"), 1)
        self.assertEqual(len(boxes), 61 + 52)

    def test_species_62_placed_only_with_a_level(self):
        # Ruling R8: 62 goes on pages 2+ like 63-65. Its stock row is an empty stub (level 0, no model), so it needs a
        # level from a pack to be placed; without one it is never placed, raised or not.
        were = "stock:digimon/weregarurumon"
        self.assertNotIn(were, [b[3] for b in self.layout(None, "--raised", were)[0]])
        packs = {"p": (pack_toml("p", '[override."%s"]\nlevel = "ultimate"\n' % were), {})}
        self.assertNotIn(were, [b[3] for b in self.layout(packs)[0]])
        boxes, _ = self.layout(packs, "--raised", were, "--disc-art", "62")
        self.assertEqual([b for b in boxes if b[0] > 0], [(1, 0, 0, were, "disc_art")])
        boxes, _ = self.layout(packs, "--roster")
        self.assertEqual([(b[0], b[4]) for b in boxes if b[3] == were], [(1, "placeholder")])

    def test_icon_sources(self):
        packs = {"p": (pack_toml("p"), {"f": mon("rookie", 'icon = "icon.tim"\n'),
                                        "s": mon("rookie", 'icon = "stock:texture/agumon"\n'),
                                        "g": mon("rookie", 'icon = "stock:texture/gigadramon"\n'),
                                        "w": mon("rookie", 'icon = "stock:texture/weregarurumon"\n'),
                                        "n": mon("rookie")})}
        boxes, warnings = self.layout(packs, "--roster", "--disc-art", "63,1",
                                      files=[(os.path.join("p", "digimon", "f", "icon.tim"), icon_tim())])
        icon = {b[3]: b[4] for b in boxes}
        self.assertEqual([icon["p:digimon/" + n] for n in "fsgwn"],
                         ["file", "stock", "placeholder", "placeholder", "placeholder"])
        self.assertEqual(icon["stock:digimon/agumon"], "stock")
        self.assertEqual(icon["stock:digimon/botamon"], "stock")  # a stock icon wins over disc art
        self.assertEqual(icon["stock:digimon/panjyamon"], "disc_art")
        self.assertEqual(icon["stock:digimon/gigadramon"], "placeholder")
        # said where the icon is set, as the loader's other warnings are
        self.assertEqual([w.split(": ")[1] for w in warnings],
                         ["p/digimon/g/digimon.toml:chart.icon", "p/digimon/w/digimon.toml:chart.icon"])

    def test_content_check_prints_placement(self):
        packs = {"p": (pack_toml("p", '[override."stock:digimon/agumon"]\nradius = 90\n'
                                      '[override."stock:digimon/weregarurumon"]\nlevel = "ultimate"\n'
                                      '[override."stock:digimon/panjyamon"]\nradius = 90\n'
                                      'chart.icon = "stock:texture/gigadramon"\n'),
                       {"v": mon("champion", 'icon = "icon.tim"\n'), "h": mon("rookie", "hidden = true\n"),
                        "g": mon("rookie", 'icon = "stock:texture/gigadramon"\n')})}
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, packs)
            with open(os.path.join(tmp, "p", "digimon", "v", "icon.tim"), "wb") as f:
                f.write(icon_tim())
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual(code, 0, out + [err])
        self.assertEqual(out, [line for line in out if line.startswith("warning: ")])
        # the loader's warnings, keyed by where the icon is set: on stdout and in the mod report
        warns = ["warning: p/digimon/g/digimon.toml:chart.icon: 'stock:texture/gigadramon' has no stock chart icon "
                 "(stock Digimon 1-61 have one); the placeholder is drawn",
                 "warning: p/pack.toml:override.\"stock:digimon/panjyamon\".chart.icon: 'stock:texture/gigadramon' "
                 "has no stock chart icon (stock Digimon 1-61 have one); the placeholder is drawn"]
        self.assertEqual(sorted(out), sorted(warns))
        for w in warns:
            self.assertIn(w, err)
        for line in ("p:digimon/g: chart: page 2 column 1", "p:digimon/g: chart icon: the placeholder",
                     "p:digimon/v: chart: page 2 column 2", "p:digimon/v: chart icon: the file p/digimon/v/icon.tim",
                     "p:digimon/v: raised flag: the per-save set", "p:digimon/h: chart: hidden",
                     "stock:digimon/agumon: chart: page 1 column 3",
                     "stock:digimon/agumon: chart icon: the stock icon of agumon",
                     "stock:digimon/weregarurumon: chart: shown once raised",
                     "stock:digimon/weregarurumon: raised flag: stock trigger 574",
                     "stock:digimon/panjyamon: chart: shown once raised",
                     "stock:digimon/panjyamon: raised flag: the per-save set",
                     "stock:digimon/agumon: raised flag: stock trigger 515"):
            self.assertIn("\n" + line + "\n", err)


class Icons(unittest.TestCase):
    """content/content_icons.h: a pack's [chart] icon file is validated, the placeholder carries the name's initials,
    and the disc art is built from the player's disc and cached by its hash (content_check_test icon-placeholder,
    disc-art; chart-layout --disc)."""

    def check_icon(self, b, override=False):
        packs = {"p": (pack_toml("p", '[override."stock:digimon/agumon"]\nchart.icon = "o.tim"\n' if override else ""),
                       {"f": mon("rookie", "" if override else 'icon = "icon.tim"\n')})}
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, packs)
            with open(os.path.join(tmp, "p", "o.tim" if override else "digimon/f/icon.tim"), "wb") as f:
                f.write(b)
            return run(CHECK, "check", tmp)

    def test_icon_file_wrong_size_is_refused(self):
        code, out, err = self.check_icon(icon_tim())
        self.assertEqual(code, 0, out + [err])
        self.assertIn("\np:digimon/f: chart icon: the file p/digimon/f/icon.tim\n", err)
        pre = "p/digimon/f/digimon.toml:chart.icon: 'icon.tim' is not a chart icon (a 16 x 16 4-bit TIM with one " \
              "16-colour CLUT row): "
        for b, why in ((icon_tim(w=8, h=32), "its image is not 16 x 16 pixels"),
                       (icon_tim(clut_rows=2), "its CLUT is not one row of 16 colours"),
                       (icon_tim(flag=9), "not a 4-bit TIM with a CLUT"),
                       (bytes(64), "not a TIM file"),
                       (icon_tim()[:150], "the file ends inside its image")):
            code, out, _ = self.check_icon(b)
            self.assertEqual((code, out), (1, [pre + why]), why)
        code, out, _ = self.check_icon(icon_tim(w=8, h=32), override=True)
        self.assertEqual((code, out), (1, ["p/pack.toml:override.\"stock:digimon/agumon\".chart.icon: 'o.tim' is not "
                                           "a chart icon (a 16 x 16 4-bit TIM with one 16-colour CLUT row): its image "
                                           "is not 16 x 16 pixels"]))

    def tim4(self, b):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.tim")
            with open(path, "wb") as f:
                f.write(b)
            return run(CHECK_TEST, "tim4", path)[:2]

    def test_tim_header_that_would_overflow_is_refused(self):
        """content_tim4, the TIM parser the disc art and any shared reader use (a trust boundary): width 0xFFFF
        halfwords by 32769 rows made the old 32-bit `image + width / 2 * height` wrap to 65598, inside this 65600-byte
        file, so the old check passed and a read went megabytes past the buffer. Now: refused, no crash."""
        crafted = icon_tim(w=0xFFFF, h=32769, pixels=b"")
        crafted += bytes(65600 - len(crafted))
        self.assertEqual(64 + (0xFFFF * 4 // 2 * 32769) % 2 ** 32, 65598)   # what the old expression computed
        self.assertEqual(self.tim4(crafted), (1, ["refused"]))
        # within the VRAM caps but longer than the file, a CLUT of 0 or 513 rows, an empty image: refused
        for b in (icon_tim(w=1024, h=512, pixels=bytes(64)), icon_tim(clut_rows=0), icon_tim(clut_rows=513),
                  icon_tim(w=0, h=16, pixels=b""), icon_tim()[:30]):
            self.assertEqual(self.tim4(b), (1, ["refused"]))
        self.assertEqual(self.tim4(icon_tim()), (0, ["clut 0 0 1 image 64 width 16 height 16"]))
        # the same header as a pack's icon file: refused at load with a reason
        code, out, _ = self.check_icon(crafted)
        self.assertEqual(code, 1)
        self.assertTrue(out[0].endswith("its image is not 16 x 16 pixels"), out)

    def test_icon_file_with_a_large_tail_reads_only_its_head(self):
        """A valid 192-byte icon plus 4 MiB: the loader and the builder share content_icon_file_head, which reads the
        head only, so the pack loads and the icon built is exactly the head (no whole-file read at draw time)."""
        b = icon_tim() + bytes(range(256)) * (4 << 12)
        self.assertEqual(len(b), 192 + (4 << 20))
        code, out, err = self.check_icon(b)
        self.assertEqual(code, 0, out + [err])
        self.assertIn("\np:digimon/f: chart icon: the file p/digimon/f/icon.tim\n", err)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "icon.tim")
            with open(path, "wb") as f:
                f.write(b)
            code, out, _ = run(CHECK_TEST, "icon-file", path)
        self.assertEqual((code, out), (0, ["head 192", "tim " + icon_tim().hex()]))

    @staticmethod
    def placeholder(name):
        code, out, err = run(CHECK_TEST, "icon-placeholder", name)
        assert code == 0, out + [err]
        return decode_icon(bytes.fromhex(out[0]))

    # the 5x7 glyphs the placeholder draws (rows top down, bit 4 the left pixel)
    GLYPHS = {"M": (17, 27, 21, 21, 17, 17, 17), "E": (31, 16, 16, 30, 16, 16, 31), "G": (14, 17, 16, 23, 17, 17, 14),
              "W": (17, 17, 17, 21, 21, 21, 10), "I": (14, 4, 4, 4, 4, 4, 14)}

    def letters(self, px):
        """The placeholder's letter pixels as a set of (x, y): the white entry's."""
        return {(i % 16, i // 16) for i, p in enumerate(px) if p == 3}

    def want(self, initials):
        x0 = 2 if len(initials) == 2 else 5
        return {(x0 + 6 * k + b, 4 + y) for k, c in enumerate(initials) for y, row in enumerate(self.GLYPHS[c])
                for b in range(5) if row >> (4 - b) & 1}

    def test_placeholder_has_initials(self):
        for name, initials in (("Meteormon", "ME"), ("MetalGreymon", "MG"), ("Metal Greymon", "MG"), ("Wide", "WI"),
                               ("metal_greymon", "MG")):
            clut, px = self.placeholder(name)
            self.assertEqual(self.letters(px), self.want(initials), name)
            self.assertEqual(clut[3], 0x7FFF, name)                  # white letters
            self.assertTrue(clut[1] and clut[2] and clut[1] != clut[2], name)   # a framed, opaque tile
            self.assertNotIn(0, px, name)                             # nothing transparent: plainly a placeholder
        # it differs per name: other initials, and the same initials on another tile colour
        self.assertNotEqual(self.placeholder("Meteormon"), self.placeholder("Wide"))
        self.assertNotEqual(self.placeholder("MetalGreymon"), self.placeholder("Metal Greymon"))
        self.assertNotEqual(self.placeholder("MetalGreymon")[0], self.placeholder("Metal Greymon")[0])

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_disc_art_cache_is_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = os.path.join(tmp, "cards")
            code, out1, err = run(CHECK_TEST, "disc-art", cache, "--disc", DISC)
            self.assertEqual(code, 0, out1 + [err])
            self.assertEqual(out1[0], "built")
            art = dict(line.split(" ", 1) for line in out1[1:])
            # GAME.md 16.4: colour portraits for 1-112 and the roster's Machinedramon (114), none for Meteormon (113)
            self.assertEqual(sorted(int(s) for s in art), list(range(1, 113)) + [114])
            # each species its own art, but ToyAgumon (84) and ClearAgumon (98), whose frame and palette row are the
            # same on the disc (GAME.md 16.4)
            self.assertEqual(art["84"], art["98"])
            self.assertEqual(len(set(art.values())), len(art) - 1)
            files = os.listdir(cache)
            self.assertEqual(len(files), 1, files)
            self.assertRegex(files[0], r"^chart-icons-[0-9a-f]{16}\.bin$")
            code, out2, _ = run(CHECK_TEST, "disc-art", cache, "--disc", DISC)
            self.assertEqual(out2, ["cached"] + out1[1:])
            # reused, not rebuilt: a changed (but whole) icon in the cache is what comes back
            path = os.path.join(cache, files[0])
            b = bytearray(raw(path))
            b[14 + 2 + 64] ^= 0xFF                                   # species 1's first image byte
            with open(path, "wb") as f:
                f.write(b)
            code, out3, _ = run(CHECK_TEST, "disc-art", cache, "--disc", DISC)
            self.assertEqual(out3[0], "cached")
            self.assertNotEqual(dict(line.split(" ", 1) for line in out3[1:])["1"], art["1"])
            # a cache that does not read whole is built again and written over
            with open(path, "wb") as f:
                f.write(b[:100])
            code, out4, _ = run(CHECK_TEST, "disc-art", cache, "--disc", DISC)
            self.assertEqual(out4, out1)
            self.assertEqual(raw(path)[:14], b"DWCHARTICONS1\n")

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_chart_layout_with_a_disc_uses_its_art(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run(CHECK_TEST, "chart-layout", tmp, "--roster", "--disc", DISC)
        self.assertEqual(code, 0, out + [err])
        icon = {ln.split()[3]: ln.split()[4] for ln in out if not ln.startswith("warning: ")}
        self.assertEqual(icon["stock:digimon/meteormon"], "placeholder")
        roster = [k for k, i in icon.items() if i != "stock"]
        self.assertEqual(len(roster), 52, roster)
        self.assertEqual(sorted(i for k, i in icon.items() if k in roster and k != "stock:digimon/meteormon"),
                         ["disc_art"] * 51)


class Schema(unittest.TestCase):
    def test_digimon_schema_lists_required(self):
        code, out, err = run(CHECK, "schema", "digimon")
        self.assertEqual(code, 0, err)
        doc = json.loads("\n".join(out))
        self.assertEqual(set(doc["required"]), DIGIMON_REQUIRED)
        for name in DIGIMON_REQUIRED:
            self.assertIn(name, doc["properties"])
        self.assertFalse(doc["additionalProperties"])

    def test_item_schema(self):
        code, out, err = run(CHECK, "schema", "item")
        self.assertEqual(code, 0, err)
        doc = json.loads("\n".join(out))
        self.assertEqual(set(doc["required"]), {"format", "name", "description", "price", "merit_price", "use",
                                                "droppable", "sort", "icon"})
        self.assertFalse(doc["additionalProperties"])
        # the effect vocabulary, every type with its fields and ranges (docs/CONTENT.md, "Items")
        vocab = doc["properties"]["effect"]["description"]
        for part in ("effect vocabulary 2", "heal: hp 0-9999, mp 0-9999", "cure: status, injury, sickness",
                     'revive: hp "half" or "full"', "stat: offense, defense, speed, brain 0-999; hp_max, mp_max 0-9999",
                     "food: energy 0-100, weight -99-99, happiness, discipline, tiredness -100-100, lifetime -999-999, "
                     "hunger (default true), refuse_when_full (default false)",
                     "evolve: into (a Digimon key), from (1-64 Digimon keys)", "set_var: name, value or add",
                     "teach: move (a pack move key)"):
            self.assertIn(part, vocab)

    def test_move_schema(self):
        code, out, err = run(CHECK, "schema", "move")
        self.assertEqual(code, 0, err)
        doc = json.loads("\n".join(out))
        self.assertEqual(set(doc["required"]), {"format", "name", "element", "animation", "numbers"})
        for name in ("effect", "learn", "learners"):
            self.assertIn(name, doc["properties"])
        self.assertEqual(set(doc["properties"]["numbers"]["required"]),
                         {"distance", "power", "mp", "iframes", "range", "status", "accuracy", "status_chance", "flags"})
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
            for rel in ("pack.toml", os.path.join("digimon", "example", "digimon.toml"),
                        os.path.join("items", "example", "item.toml"),
                        os.path.join("moves", "example", "move.toml")):
                self.assertTrue(filecmp.cmp(os.path.join(pack, rel), os.path.join(good, rel), shallow=False), rel)
                self.assertIn(read(os.path.join(pack, rel)), read(os.path.join(ROOT, "docs", "CONTENT.md")), "docs/CONTENT.md must show %s exactly as content_check new writes it" % rel)
            rel = os.path.join("items", "example", "icon.tim")
            self.assertTrue(filecmp.cmp(os.path.join(pack, rel), os.path.join(good, rel), shallow=False), rel)

    def test_test_pack_is_the_worked_example(self):
        """docs/CONTENT.md shows packs/dw.test word for word, and the pack loads with no problem."""
        doc = read(os.path.join(ROOT, "docs", "CONTENT.md"))
        for rel in ("pack.toml", os.path.join("digimon", "tester", "digimon.toml"), os.path.join("items", "gem", "item.toml")):
            self.assertIn(read(os.path.join(ROOT, "packs", "dw.test", rel)), doc,
                          "docs/CONTENT.md must show packs/dw.test/%s exactly" % rel)
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run(CHECK, "check", committed_packs(tmp))
        self.assertEqual(code, 0, out + [err])

    def test_template_and_test_pack_carry_one_move_list(self):
        """Both borrow Agumon's model, so both carry Agumon's move list in its order (verify_content.py fight checks it
        against the disc row in the game): the template content_check new writes and packs/dw.test agree."""
        import tomllib
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = run(CHECK, "new", os.path.join(tmp, "example"), "example")
            self.assertEqual(code, 0, err)
            with open(os.path.join(tmp, "example", "digimon", "example", "digimon.toml"), "rb") as f:
                template = tomllib.load(f)
        with open(os.path.join(ROOT, "packs", "dw.test", "digimon", "tester", "digimon.toml"), "rb") as f:
            tester = tomllib.load(f)
        for t in (template, tester):
            self.assertEqual(t["model"], "stock:model/agum")
        self.assertEqual((template["moves"], template["finisher"]), (tester["moves"], tester["finisher"]))

    def test_new_refuses_reserved_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = run(CHECK, "new", os.path.join(tmp, "p"), "stock")
            self.assertNotEqual(code, 0)


NUMBERS = ("distance = 250000\npower = 123\nmp = 7\niframes = 3\nrange = 1\nspecial = 2\nstatus = 4\naccuracy = 90\n"
           "status_chance = 10\nflags = 1\n")   # synthetic: no game row
FWHERE = "p/digimon/a/digimon.toml:"
EFE_CAP = 20480


def vab_chunk(body=9920, header=3104, magic=b"pBAV", programs=1, pad_to=0):
    """A generated voice chunk shaped like the game's (u32 vhOffset 12, u32 vbOffset, a VAB header whose VAG size
    table ends the header, then the body; 3,104 B is the stock header with one program). Zero samples, no game data."""
    vh = 12
    table = vh + 32 + 128 * 16 + programs * 16 * 32
    hdr = bytearray(header)
    hdr[0:4] = magic
    struct.pack_into("<HHH", hdr, 0x12, programs, 3, 3)
    sizes = [0, body // 3 // 8 * 8, body // 3 // 8 * 8]
    sizes.append(body - sum(sizes))
    for i, s in enumerate(sizes):
        if table - vh + 2 * i + 2 <= header:
            struct.pack_into("<H", hdr, table - vh + 2 * i, s >> 3)
    b = struct.pack("<II", vh, vh + header) + bytes(4) + bytes(hdr) + bytes(body)
    return b + bytes(max(0, pad_to - len(b)))


class Starter(unittest.TestCase):
    """A new game's first partner (docs/CONTENT.md, "starter"): true, or a table naming its starting move, which must be
    one of its moves (the fixture's moves are [2, 0, 4, 5, 3, 43, 41])."""
    WHERE = "example/digimon/example/digimon.toml:"

    def check(self, starter_toml):
        with tempfile.TemporaryDirectory() as tmp:
            copy_good(tmp, lambda t: t.replace("starter = false", starter_toml))
            return run(CHECK, "check", tmp)[:2]

    def test_starter_true(self):
        self.assertEqual(self.check("starter = true"), (0, []))

    def test_starter_bare_false(self):
        self.assertEqual(self.check("starter = false"), (0, []))

    def test_starter_table_move(self):
        self.assertEqual(self.check('starter = { move = "stock:move/sonic_jab" }'), (0, []))   # 43, sixth
        self.assertEqual(self.check("starter = { move = 4 }"), (0, []))

    def test_starter_move_not_in_moves(self):
        code, out = self.check('starter = { move = "stock:move/poison_claw" }')            # 37: not in its moves
        self.assertEqual((code, out), (1, [self.WHERE + "starter.move: 'stock:move/poison_claw' is not one of its "
                                                        "moves"]))


class Egg(unittest.TestCase):
    """A rebirth's egg (docs/CONTENT.md, "egg"): true, or a table naming its egg shape 0-3 (the stock eggs' models)."""
    WHERE = "example/digimon/example/digimon.toml:"

    def check(self, egg_toml):
        with tempfile.TemporaryDirectory() as tmp:
            copy_good(tmp, lambda t: t.replace("egg = false", egg_toml))
            return run(CHECK, "check", tmp)[:2]

    def test_egg_true(self):
        self.assertEqual(self.check("egg = true"), (0, []))

    def test_egg_shape(self):
        self.assertEqual(self.check("egg = { shape = 2 }"), (0, []))

    def test_egg_shape_range(self):
        self.assertEqual(self.check("egg = { shape = 4 }"), (1, [self.WHERE + "egg.shape: 4 is out of range 0..3"]))

    def looks(self, egg_toml, files):
        with tempfile.TemporaryDirectory() as tmp:
            pack = copy_good(tmp, lambda t: t.replace("egg = false", egg_toml))
            for rel, b in files.items():
                with open(os.path.join(pack, "digimon", "example", rel), "wb") as f:
                    f.write(b)
            return run(CHECK, "check", tmp)[:2]

    TEXTURE = icon_tim(w=24, h=80)    # 96 x 80 px
    ICON = icon_tim(w=8, h=32)        # 32 x 32 px

    def test_texture_and_icon_accepted(self):
        self.assertEqual(self.looks('egg = { texture = "t.tim" }', {"t.tim": self.TEXTURE}), (0, []))
        self.assertEqual(self.looks('egg = { icon = "i.tim" }', {"i.tim": self.ICON}), (0, []))
        self.assertEqual(self.looks('egg = { shape = 1, texture = "t.tim", icon = "i.tim" }',
                                    {"t.tim": self.TEXTURE, "i.tim": self.ICON}), (0, []))

    def test_texture_wrong_size_refused(self):
        self.assertEqual(self.looks('egg = { texture = "t.tim" }', {"t.tim": icon_tim(w=24, h=64)}),
                         (1, [self.WHERE + "egg.texture: 't.tim' is not an egg texture (a 96 x 80 4-bit TIM with one "
                                           "16-colour CLUT row): its image is not 96 x 80 pixels"]))

    def test_icon_two_clut_rows_refused(self):
        self.assertEqual(self.looks('egg = { icon = "i.tim" }', {"i.tim": icon_tim(w=8, h=32, clut_rows=2)}),
                         (1, [self.WHERE + "egg.icon: 'i.tim' is not an egg icon (a 32 x 32 4-bit TIM with one "
                                           "16-colour CLUT row): its CLUT is not one row of 16 colours"]))

    def test_icon_truncated_refused(self):
        self.assertEqual(self.looks('egg = { icon = "i.tim" }', {"i.tim": self.ICON[:-10]}),
                         (1, [self.WHERE + "egg.icon: 'i.tim' is not an egg icon (a 32 x 32 4-bit TIM with one "
                                           "16-colour CLUT row): the file ends inside its image"]))

    def test_egg_texture_stock_key_refused(self):
        self.assertEqual(self.looks('egg = { texture = "stock:texture/agumon" }', {}),
                         (1, [self.WHERE + "egg.texture: 'stock:texture/agumon' must be a file in this folder (no "
                                           "stock key)"]))

    def test_override_egg_icon_checked(self):
        # an [override] setting egg = { icon = ... } is one leaf: its file is still checked in the overriding pack
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"a": (pack_toml("a"), {"x": digimon()}),
                              "b": (pack_toml("b", '[[depends]]\nid = "a"\n[override."a:digimon/x"]\n'
                                                   'egg = { icon = "i.tim" }\n'), {})})
            with open(os.path.join(tmp, "b", "i.tim"), "wb") as f:
                f.write(icon_tim(w=4, h=16))
            code, out = run(CHECK, "check", tmp)[:2]
        self.assertEqual(code, 1, out)
        self.assertIn("b/pack.toml:override.\"a:digimon/x\".egg.icon: 'i.tim' is not an egg icon (a 32 x 32 4-bit TIM "
                      "with one 16-colour CLUT row): its image is not 32 x 32 pixels", out)

    def test_guide_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy_good(tmp, lambda t: t.replace("egg = false", "egg = false\nguide = true"))
            self.assertEqual(run(CHECK, "check", tmp)[:2], (0, []))
        with tempfile.TemporaryDirectory() as tmp:
            copy_good(tmp, lambda t: t.replace("egg = false", "egg = false\nguide = 1"))
            code, out = run(CHECK, "check", tmp)[:2]
            self.assertEqual(code, 1, out)

    def test_egg_icon_missing_file_refused(self):
        self.assertEqual(self.looks('egg = { icon = "i.tim" }', {}),
                         (1, [self.WHERE + "egg.icon: 'i.tim' is not in this folder"]))


class Items(unittest.TestCase):
    """The item content type (docs/CONTENT.md, "Items"): text within the font's pixels, a 16 x 16 icon, the effect
    vocabulary (Phase B) and its warnings, and overrides of stock and pack items."""
    GEM = os.path.join(ROOT, "packs", "dw.test", "items", "gem")
    W = "x/items/a/item.toml:"

    @staticmethod
    def item(**edits):
        fields = dict(name='"Test Gem"', description='"A gem the tests give."', price="100", merit_price="0",
                      use='"none"', droppable="true", sort='"misc"', icon='"icon.tim"')
        fields.update(edits)
        return "format = 1\n" + "".join("%s = %s\n" % kv for kv in fields.items())

    def check(self, text, icon=None, extra="", move=False):
        """Check a pack x holding one item folder a: text (plus extra lines after it) and its icon file; with move,
        the move x:move/frost_spit (MOVE_TOML) beside it."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "x", "items", "a")
            os.makedirs(folder)
            if move:
                os.makedirs(os.path.join(tmp, "x", "moves", "frost_spit"))
                with open(os.path.join(tmp, "x", "moves", "frost_spit", "move.toml"), "w", newline="\n") as f:
                    f.write(MOVE_TOML)
            with open(os.path.join(tmp, "x", "pack.toml"), "w", newline="\n") as f:
                f.write(pack_toml("x"))
            with open(os.path.join(folder, "item.toml"), "w", encoding="utf-8", newline="\n") as f:
                f.write(text + extra)
            with open(os.path.join(folder, "icon.tim"), "wb") as f:
                f.write(icon_tim() if icon is None else icon)
            return run(CHECK, "check", tmp)

    def test_item_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(self.GEM, os.path.join(tmp, "x", "items", "gem"))
            with open(os.path.join(tmp, "x", "pack.toml"), "w", newline="\n") as f:
                f.write(pack_toml("x"))
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual(code, 0, out + [err])
        self.assertEqual(out, [])   # use = "none", no effects: inert (Phase A's baseline)
        self.assertIn("x:item/gem", err)

    def test_item_text_limits(self):
        for what, edit, expect in (
                ("name 96 px", dict(name='"WWWWWWWW"'), None),
                ("name 97 px", dict(name='"WWWWWWWa."'), "name: 97 px wide in the game's font; at most 96"),
                ("name apostrophe", dict(name='"iiiiiiiiiiiiiiiiiii\'"'),
                 "name: longer than 19 bytes in the game's text"),
                ("description 244 px", dict(description='"WWWWWWWWWWWWWWWWWWWWi"'), None),
                ("description 245 px", dict(description='"WWWWWWWWWWWWWWWWWWWW."'),
                 "description: 245 px wide in the game's font; at most 244"),
                ("description 48 bytes", dict(description='"' + "i" * 48 + '"'),
                 "description: longer than 47 bytes in the game's text")):
            code, out, err = self.check(self.item(**edit))
            if expect is None:
                self.assertEqual((code, out), (0, []), what)
            else:
                self.assertEqual((code, out), (1, [self.W + expect]), what)

    def test_item_icon_checked(self):
        why = "'icon.tim' is not an item icon (a 16 x 16 4-bit TIM with one 16-colour CLUT row): "
        for icon, reason in ((icon_tim(clut_rows=2), "its CLUT is not one row of 16 colours"),
                             (icon_tim(w=8, h=32), "its image is not 16 x 16 pixels"),
                             (icon_tim()[:100], "the file ends inside its image")):
            code, out, err = self.check(self.item(), icon=icon)
            self.assertEqual((code, out), (1, [self.W + "icon: " + why + reason]))

    def test_item_override_accepted(self):
        """Phase B: items can be overridden; a key that does not resolve is still refused."""
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(self.GEM, os.path.join(tmp, "x", "items", "gem"))
            with open(os.path.join(tmp, "x", "pack.toml"), "w", newline="\n") as f:
                f.write(pack_toml("x", '[override."x:item/gem"]\nprice = 1\n[override."stock:item/anything"]\n'
                                       'price = 1\n'))
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual((code, out), (1, ['x/pack.toml:override."stock:item/anything": unknown key '
                                           "'stock:item/anything'"]))
        self.assertIn("  override x:item/gem price", err)

    def test_item_warnings(self):
        code, out, err = self.check(self.item(use='"both"'), extra="")
        self.assertEqual((code, out), (0, ["warning: " + self.W + 'use: "both" with no effects: using it does '
                                                                  "nothing"]))
        code, out, err = self.check(self.item(), extra="".join("[[effect]]\nn = %d\n" % i for i in range(17)))
        self.assertEqual((code, out), (1, [self.W + "effect: at most 16 entries (has 17)"]))

    # ---- Phase B: the effect vocabulary (docs/CONTENT.md, "Items"; content/content_effects.h) ----

    # The test pack's items as content_check reports content_item_effects of each (gem: none).
    TEST_ITEMS = {
        "dw.test:item/antidote": "cure status",
        "dw.test:item/brace": "stat offense 0 defense 40 speed 0 brain 0 hp_max 0 mp_max 0; heal hp 500 mp 0",
        "dw.test:item/bun": "food energy 20 weight 0 happiness 0 discipline 0 tiredness 0 lifetime 0 hunger true "
                            "refuse_when_full false",
        "dw.test:item/chip": "stat offense 30 defense 0 speed 0 brain 0 hp_max 200 mp_max 0",
        "dw.test:item/evo_greymon": "evolve into stock:digimon/greymon from stock:digimon/agumon",
        "dw.test:item/evo_tester": "evolve into dw.test:digimon/tester",
        "dw.test:item/frost_disk": "teach dw.test:move/frost_spit",
        "dw.test:item/gem": None,
        "dw.test:item/phoenix": "revive full",
        "dw.test:item/salve": "cure injury sickness",
        "dw.test:item/snack": "food energy 20 weight 2 happiness 5 discipline -1 tiredness -5 lifetime 1 hunger true "
                              "refuse_when_full true",
        "dw.test:item/token": "set_var tokens_used add 1",
        "dw.test:item/tonic": "heal hp 700 mp 300",
    }

    def effects(self, *tables, move=False, **edits):
        """Check item a holding these [[effect]] tables (TOML body text each); use defaults to field. move: as check."""
        edits.setdefault("use", '"field"')
        return self.check(self.item(**edits), extra="".join("[[effect]]\n%s\n" % t for t in tables), move=move)

    def packs(self, packs, disc=True):
        """packs: {folder: (pack.toml text, {item folder: item.toml text})}; each item folder and each pack folder
        (i.tim) gets a synthetic icon. disc False: content_check with no disc beside it (the committed names)."""
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "packs")
            write_packs(root, packs, sub="items", file="item.toml")
            for folder, (_, items) in packs.items():
                for path in [os.path.join(root, folder, "i.tim")] + [os.path.join(root, folder, "items", n, "icon.tim")
                                                                      for n in items]:
                    with open(path, "wb") as f:
                        f.write(icon_tim())
            return run(CHECK if disc else no_disc_copy(tmp), "check", root, cwd=tmp)

    def test_effects_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run(CHECK, "check", committed_packs(tmp))
        self.assertEqual(code, 0, out + [err])
        self.assertEqual(out, ["warning: dw.test/items/brace/item.toml:effect[0]: a stat effect does nothing in "
                               "battle"])
        for key in self.TEST_ITEMS:
            self.assertIn("  " + key + "\n", err)   # loaded
        self.assertEqual(dict(re.findall(r"(?m)^effects: (\S+): (.*)$", err)),
                         {k: v for k, v in self.TEST_ITEMS.items() if v})

    def test_effect_unknown_type(self):
        self.assertEqual(self.effects('type = "teleport"')[:2],
                         (1, [self.W + "effect[0].type: unknown effect type 'teleport': this build knows effect "
                                       "vocabulary version 2"]))
        self.assertEqual(self.effects("hp = 5")[:2], (1, [self.W + "effect[0].type: missing required field"]))

    def test_effect_unknown_field(self):
        self.assertEqual(self.effects('type = "heal"\nhp = 10\nmp_max = 5', use='"both"')[:2],
                         (1, [self.W + "effect[0].mp_max: unknown key: a heal effect's fields are hp, mp"]))
        self.assertEqual(self.effects('type = "evolve"\ninto = "stock:digimon/greymon"\nlevel = 3')[:2],
                         (1, [self.W + "effect[0].level: unknown key: an evolve effect's fields are into, from"]))

    def test_effect_ranges(self):
        for tables, use, expect in (
                (['type = "heal"\nhp = 10000'], "both", "effect[0].hp: 10000 is out of range 0..9999"),
                (['type = "heal"\nhp = 9999\nmp = 9999'], "both", None),
                (['type = "heal"\nhp = 1', 'type = "food"\nenergy = 101'], "field",
                 "effect[1].energy: 101 is out of range 0..100"),
                (['type = "stat"\noffense = 1000'], "field", "effect[0].offense: 1000 is out of range 0..999"),
                (['type = "stat"\nhp_max = 9999\nbrain = 999'], "field", None),
                (['type = "food"\nweight = -100'], "field", "effect[0].weight: -100 is out of range -99..99"),
                (['type = "food"\nlifetime = 1000'], "field", "effect[0].lifetime: 1000 is out of range -999..999"),
                (['type = "food"\nhunger = 1'], "field", "effect[0].hunger: expected true or false"),
                (['type = "food"'], "field", None),
                (['type = "revive"\nhp = "most"'], "both", 'effect[0].hp: expected "half" or "full"'),
                (['type = "revive"'], "both", "effect[0].hp: missing required field"),
                (['type = "set_var"\nname = "n"\nvalue = 1\nadd = 1'], "both",
                 "effect[0]: a set_var effect takes exactly one of value or add"),
                (['type = "set_var"\nname = "n"'], "both",
                 "effect[0]: a set_var effect takes exactly one of value or add"),
                (['type = "set_var"\nname = "Bad-Name"\nadd = 1'], "both",
                 "effect[0].name: 'Bad-Name' is not a variable name (1 to 24 of a-z, 0-9 and _)"),
                (['type = "set_var"\nname = "n"\nadd = 2147483648'], "both",
                 "effect[0].add: 2147483648 is out of range -2147483648..2147483647"),
                (['type = "set_var"\nname = "n"\nvalue = -2147483648'], "both", None),
                (['type = "heal"'], "both", "effect[0]: a heal effect needs hp or mp above 0"),
                (['type = "stat"\noffense = 0'], "field", "effect[0]: a stat effect needs one of its numbers above 0"),
                (['type = "cure"\nstatus = false'], "battle", "effect[0]: a cure effect needs one of its fields true"),
                (["type = 3"], "both", "effect[0].type: expected text in quotes")):
            code, out, err = self.effects(*tables, use='"%s"' % use)
            if expect is None:
                self.assertEqual((code, out), (0, []), tables)
            else:
                self.assertEqual((code, out), (1, [self.W + expect]), tables)

    def test_evolve_rules(self):
        evolve = 'type = "evolve"\ninto = "stock:digimon/greymon"'
        self.assertEqual(self.effects(evolve)[:2], (0, []))
        self.assertEqual(self.effects(evolve + '\nfrom = ["stock:digimon/agumon", "x:digimon/nobody"]')[:2],
                         (1, [self.W + "effect[0].from[1]: unknown key 'x:digimon/nobody'"]))
        self.assertEqual(self.effects(evolve, use='"both"')[:2],
                         (1, [self.W + 'effect[0]: an evolve effect needs use = "field" (this item\'s use is '
                                       '"both")']))
        self.assertEqual(self.effects(evolve, evolve)[:2], (1, [self.W + "effect[1]: one evolve effect at most"]))
        # food's hunger work would run on a partner already in the evolution state
        self.assertEqual(self.effects(evolve, 'type = "food"')[:2],
                         (1, [self.W + "effect[0]: evolve: an item cannot also have a food effect"]))
        self.assertEqual(self.effects('type = "food"\nenergy = 5', 'type = "heal"\nhp = 5', evolve)[:2],
                         (1, [self.W + "effect[2]: evolve: an item cannot also have a food effect"]))
        self.assertEqual(self.effects('type = "evolve"\ninto = "x:digimon/nobody"')[:2],
                         (1, [self.W + "effect[0].into: unknown key 'x:digimon/nobody'"]))
        self.assertEqual(self.effects(evolve + '\nfrom = ["stock:item/meat"]')[:2],
                         (1, [self.W + "effect[0].from[0]: expected a digimon key (<pack>:digimon/<name>)"]))
        self.assertEqual(self.effects(evolve + "\nfrom = []")[:2],
                         (1, [self.W + "effect[0].from: 1 to 64 Digimon keys (has 0)"]))
        self.assertEqual(self.effects('type = "evolve"')[:2], (1, [self.W + "effect[0].into: missing required field"]))

    TEACH = 'type = "teach"\nmove = "x:move/frost_spit"'

    def test_teach_effect_loads(self):
        code, out, err = self.effects(self.TEACH, move=True)
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("  x:item/a\n", err)
        self.assertIn("effects: x:item/a: teach x:move/frost_spit\n", err)

    def test_teach_refused(self):
        not_move = "effect[0].move: expected a pack move key (<pack>:move/<name>, not stock)"
        needs = 'effect[0]: a teach effect needs use = "field" (this item\'s use is "%s")'
        for tables, use, expect in (
                (['type = "teach"'], "field", "effect[0].move: missing required field"),
                (['type = "teach"\nmove = "stock:item/meat"'], "field", not_move),
                (['type = "teach"\nmove = "x:digimon/frost_spit"'], "field", not_move),
                (['type = "teach"\nmove = "stock:move/spit_fire"'], "field", not_move),
                (['type = "teach"\nmove = 3'], "field", not_move),
                ([self.TEACH], "battle", needs % "battle"),
                ([self.TEACH], "both", needs % "both"),
                (['type = "teach"\nmove = "x:move/nothing"'], "field", "effect[0].move: unknown key 'x:move/nothing'")):
            code, out, err = self.effects(*tables, move=True, use='"%s"' % use)
            self.assertEqual((code, out), (1, [self.W + expect]), tables)

    def test_effect_warnings(self):
        self.assertEqual(self.effects('type = "heal"\nhp = 5', use='"none"')[:2],
                         (0, ["warning: " + self.W + 'use: "none" with effects: they are never used']))
        self.assertEqual(self.effects(use='"field"')[:2],
                         (0, ["warning: " + self.W + 'use: "field" with no effects: using it does nothing']))
        self.assertEqual(self.effects('type = "stat"\nspeed = 5', 'type = "heal"\nhp = 5', 'type = "food"',
                                      use='"both"')[:2],
                         (0, ["warning: " + self.W + "effect[0]: a stat effect does nothing in battle",
                              "warning: " + self.W + "effect[2]: a food effect does nothing in battle"]))
        self.assertEqual(self.effects('type = "food"', use='"battle"')[:2],
                         (0, ["warning: " + self.W + "effect[0]: a food effect does nothing in battle"]))
        self.assertEqual(self.effects('type = "cure"\nstatus = true\ninjury = true', use='"field"')[:2],
                         (0, ["warning: " + self.W + "effect[0].status: only cured in battle, and this item is used "
                                                     "only in the field"]))
        self.assertEqual(self.effects('type = "cure"\nstatus = true', use='"both"')[:2], (0, []))

    def test_food_sort_warning(self):
        self.assertEqual(self.check(self.item(sort='"food"'))[:2],
                         (0, ["warning: " + self.W + "sort: sorted as misc: a pack item cannot be fishing bait"]))

    def test_stock_item_override(self):
        O = 'x/pack.toml:override."stock:item/%s".'
        seven = ('[override."stock:item/sm_recovery"]\nname = "Tiny Tonic"\ndescription = "Restores a little HP."\n'
                 'price = 60\nmerit_price = 5\nuse = "field"\ndroppable = false\nsort = "food"\n')
        code, out, err = self.packs({"x": (pack_toml("x", seven), {})})
        self.assertEqual((code, out), (0, []), err)
        for field in ("name", "description", "price", "merit_price", "use", "droppable", "sort"):
            self.assertIn("  override stock:item/sm_recovery %s\n" % field, err)
        code, out, err = self.packs({"x": (pack_toml("x", '[override."stock:item/sm_recovery"]\n'
                                                          'name = "WWWWWWWa."\n'), {})})
        self.assertEqual((code, out), (1, [O % "sm_recovery" + "name: 97 px wide in the game's font; at most 96"]))
        code, out, err = self.packs({"x": (pack_toml("x", '[override."stock:item/sm_recovery"]\nicon = "i.tim"\n'
                                                          'effect = [{ type = "heal", hp = 5 }]\n'), {})})
        self.assertEqual((code, out), (0, ["warning: " + O % "sm_recovery" + "effect: not applied: a stock item keeps "
                                                                             "its own handler",
                                           "warning: " + O % "sm_recovery" + "icon: not applied: a stock item keeps "
                                                                             "its own icon"]))
        code, out, err = self.packs({"x": (pack_toml("x", '[override."stock:item/sm_recovery"]\n'
                                                          'effect = [{ type = "heal" }]\n'), {})})
        self.assertEqual((code, out), (1, [O % "sm_recovery" + "effect[0]: a heal effect needs hp or mp above 0"]))

    @unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s to read the item gates from" % DISC)
    def test_stock_item_override_gates(self):
        """A stock item's use may only narrow its stock gate (Review Focus 6): an evolution item to both, Various to
        field, refuse the whole table, naming the gate."""
        O = 'x/pack.toml:override."stock:item/%s".'
        for name, use, gate, may in (("grey_claws", "both", "field", "field or none"),
                                     ("various", "field", "battle", "battle or none"),
                                     ("meat", "battle", "field", "field or none"),
                                     ("as_decoder", "field", "none", "none")):
            code, out, err = self.packs({"x": (pack_toml("x", '[override."stock:item/%s"]\nuse = "%s"\nprice = 1\n'
                                                              % (name, use)), {})})
            self.assertEqual((code, out), (1, [O % name + 'use: "%s" widens the stock gate "%s": a stock item\'s use '
                                                          "may only narrow it (here %s)" % (use, gate, may)]), name)
            self.assertNotIn("override stock:item/%s" % name, err)   # the whole table refused
        for name, use in (("sm_recovery", "field"), ("sm_recovery", "battle"), ("sm_recovery", "none"),
                          ("various", "none"), ("meat", "field")):
            code, out, err = self.packs({"x": (pack_toml("x", '[override."stock:item/%s"]\nuse = "%s"\n'
                                                              % (name, use)), {})})
            self.assertEqual((code, out), (0, []), (name, use))

    @unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s to read the item gates from" % DISC)
    def test_stock_gates_from_disc(self):
        """The stock use gates are ITEM_PARA's +0x1C bytes from the disc (content_stock_from_iso): ids 0, 8, 13, 71 and
        123 are both, battle, field, field and none, so each takes these uses and refuses the rest."""
        gates = (("sm_recovery", "both"), ("various", "battle"), ("bandage", "field"), ("grey_claws", "field"),
                 ("frig_key", "none"))
        packs = {"p_%s_%s" % (name, use): (pack_toml("p.%s.%s" % (name.replace("_", ""), use),
                                                     '[override."stock:item/%s"]\nuse = "%s"\n' % (name, use)), {})
                 for name, _ in gates for use in ("field", "battle", "both", "none")}
        code, out, err = self.packs(packs)
        want = []
        for name, gate in gates:
            for use in ("field", "battle", "both", "none"):
                if gate != "both" and use not in (gate, "none"):
                    want.append('p_%s_%s/pack.toml:override."stock:item/%s".use: "%s" widens the stock gate "%s": a '
                                "stock item's use may only narrow it (here %s)"
                                % (name, use, name, use, gate, "none" if gate == "none" else gate + " or none"))
        self.assertEqual(sorted(l for l in out if " set by " not in l), sorted(want))

    def test_stock_use_without_disc(self):
        """No disc, no gates: a stock item's use override is refused, its other fields still load; use = "none"
        narrows every gate, so it loads."""
        code, out, err = self.packs({"x": (pack_toml("x", '[override."stock:item/sm_recovery"]\nuse = "field"\n'
                                                          '[override."stock:item/meat"]\nprice = 3\n'
                                                          '[override."stock:item/various"]\nuse = "none"\n'), {})},
                                    disc=False)
        self.assertEqual((code, out), (1, ['x/pack.toml:override."stock:item/sm_recovery".use: its stock gate is read '
                                           "from the disc, and there is none, so use cannot be checked"]))
        self.assertIn("  override stock:item/meat price\n", err)
        self.assertIn("  override stock:item/various use\n", err)

    def test_pack_item_override(self):
        base = self.item(use='"both"') + '[[effect]]\ntype = "heal"\nhp = 100\n[[effect]]\ntype = "cure"\ninjury = true\n'
        over = ('[[depends]]\nid = "x"\n[override."x:item/a"]\nprice = 7\n'
                '[[override."x:item/a".effect]]\ntype = "heal"\nhp = 42\n')
        code, out, err = self.packs({"x": (pack_toml("x"), {"a": base}), "y": (pack_toml("y", over), {})})
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("  override x:item/a price\n", err)
        self.assertIn("effects: x:item/a: heal hp 42 mp 0\n", err)   # the override's list replaces the item's
        evolve = self.item(use='"field"') + '[[effect]]\ntype = "evolve"\ninto = "stock:digimon/greymon"\n'
        code, out, err = self.packs({"x": (pack_toml("x"), {"a": evolve}),
                                     "y": (pack_toml("y", '[[depends]]\nid = "x"\n[override."x:item/a"]\n'
                                                          'use = "both"\n'), {})})
        self.assertEqual((code, out), (1, ['y/pack.toml:override."x:item/a".effect[0]: an evolve effect needs use = '
                                           '"field" (this item\'s use is "both")']))
        self.assertNotIn("override x:item/a use", err)
        # the merged item gets the food-and-evolve rule too: an override's list adding a food to an evolve
        code, out, err = self.packs({"x": (pack_toml("x"), {"a": evolve}),
                                     "y": (pack_toml("y", '[[depends]]\nid = "x"\n[override."x:item/a"]\neffect = ['
                                                          '{ type = "evolve", into = "stock:digimon/greymon" }, '
                                                          '{ type = "food", energy = 5 }]\n'), {})})
        self.assertEqual((code, out), (1, ['y/pack.toml:override."x:item/a".effect[0]: evolve: an item cannot also '
                                           'have a food effect']))
        # an overridden [[effect]] list is checked as the file's own, its keys resolved
        code, out, err = self.packs({"x": (pack_toml("x"), {"a": base}),
                                     "y": (pack_toml("y", '[[depends]]\nid = "x"\n[override."x:item/a"]\nuse = "field"'
                                                          '\neffect = [{ type = "evolve", into = "x:digimon/no" }]\n'),
                                           {})})
        self.assertEqual((code, out), (1, ['y/pack.toml:override."x:item/a".effect[0].into: unknown key '
                                           "'x:digimon/no'"]))

    SHOPS = ("market_manager", "betamon", "item_shop", "secret_numemon", "secret_mojyamon", "secret_mamemon",
             "secret_devimon")

    def test_item_sold_at(self):
        keys = ["stock:shop/" + n for n in self.SHOPS]
        for key in keys:
            self.assertEqual(self.check(self.item(sold_at='["%s"]' % key))[:2], (0, []), key)
        self.assertEqual(self.check(self.item(sold_at=str(keys).replace("'", '"')))[:2], (0, []))
        self.assertEqual(self.check(self.item(sold_at="[]"))[:2],
                         (1, [self.W + "sold_at: at least 1 entry"]))
        self.assertEqual(self.check(self.item(sold_at=str(keys + keys[:1]).replace("'", '"')))[:2],
                         (1, [self.W + "sold_at: at most 7 entries (has 8)"]))
        self.assertEqual(self.check(self.item(sold_at='["stock:shop/x"]'))[:2],
                         (1, [self.W + "sold_at[0]: unknown shop key 'stock:shop/x'"]))
        self.assertEqual(self.check(self.item(sold_at='["stock:shop/betamon", "x:shop/betamon"]'))[:2],
                         (1, [self.W + "sold_at[1]: unknown shop key 'x:shop/betamon'"]))

    def test_stock_item_sold_at_refused(self):
        code, out, err = self.packs({"x": (pack_toml("x", '[override."stock:item/sm_recovery"]\n'
                                                          'sold_at = ["stock:shop/betamon"]\n'), {})})
        self.assertEqual((code, out), (1, ['x/pack.toml:override."stock:item/sm_recovery".sold_at: pack items '
                                           "only"]))

    def test_shop_warnings(self):
        for what, edits, expect in (
                ("price 0 sold", dict(price="0", sold_at='["stock:shop/betamon"]'), "price: free in the shop"),
                ("price 10000 sold", dict(price="10000", sold_at='["stock:shop/betamon"]'),
                 "price: the shop prints 4 digits"),
                ("merit_price 10000", dict(merit_price="10000"), "merit_price: the shop prints 4 digits"),
                ("merit_price 10000 sold", dict(merit_price="10000", sold_at='["stock:shop/betamon"]'),
                 "merit_price: the shop prints 4 digits"),
                ("price 9999 sold", dict(price="9999", sold_at='["stock:shop/betamon"]'), None),
                ("price 0 unsold", dict(price="0"), None),
                ("price 10000 unsold", dict(price="10000"), None)):
            code, out, err = self.check(self.item(**edits))
            self.assertEqual((code, out), (0, ["warning: " + self.W + expect] if expect else []), what)
        # 101 pack items on one key: the warning is reported against the 101st in key order
        items = {"i%03d" % i: self.item(sold_at='["stock:shop/item_shop", "stock:shop/betamon"]') for i in range(101)}
        code, out, err = self.packs({"x": (pack_toml("x"), items)})
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(l for l in out if "more than 100" in l),
                         ["warning: x/items/i100/item.toml:sold_at: more than 100 pack items on stock:shop/betamon: a "
                          "shop lists at most 128 rows; the fullest stock shop has 19",
                          "warning: x/items/i100/item.toml:sold_at: more than 100 pack items on stock:shop/item_shop: "
                          "a shop lists at most 128 rows; the fullest stock shop has 19"])
        del items["i100"]
        code, out, err = self.packs({"x": (pack_toml("x"), items)})
        self.assertEqual((code, out), (0, []), err)

    # ---- Phase C: drops by key ----

    def test_drop_item_key(self):
        # a pack item key as drop_item on a stock override and on a pack Digimon (raise.favorite_food too) loads with
        # no problem or warning; the fill's "not applied yet" lines are run-time ones (verify_items.py drop)
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"x": (pack_toml("x"), {"t": self.item()})}, sub="items", file="item.toml")
            with open(os.path.join(tmp, "x", "items", "t", "icon.tim"), "wb") as f:
                f.write(icon_tim())
            write_packs(tmp, {"d": (pack_toml("d", '[override."stock:digimon/agumon"]\ndrop_item = "x:item/t"\n'
                                                   'raise.favorite_food = "x:item/t"\n'),
                                    {"a": digimon(drop_item='"x:item/t"', favorite_food='"x:item/t"')})})
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("  override stock:digimon/agumon drop_item\n", err)
        self.assertIn("  override stock:digimon/agumon raise.favorite_food\n", err)

    def test_drop_pin_warning(self):
        # more than 32 distinct pack items as stock Digimon overrides' drop_item: warned at the 33rd key's override, in
        # key order; 32 (or 33 overrides naming 32 items) none
        _, out, _ = run(CHECK, "stock-keys")
        stock = sorted(set(re.findall(r"`(stock:digimon/[a-z0-9_]+)`", chr(10).join(out))))[:33]
        items = {"i%02d" % i: self.item() for i in range(33)}
        over = lambda n, same=False: "".join('[override."%s"]\ndrop_item = "x:item/i%02d"\n' % (k, 0 if same and i == 32
                                                                                                else i)
                                             for i, k in enumerate(stock[:n]))
        code, out, err = self.packs({"x": (pack_toml("x", over(33)), items)})
        self.assertEqual((code, out), (0, ['warning: x/pack.toml:override."%s".drop_item: more than 32 pack items '
                                           "pinned by stock overrides: each pinned item holds one of 127 item slots "
                                           "all session" % stock[32]]), err)
        for text in (over(32), over(33, same=True)):
            code, out, err = self.packs({"x": (pack_toml("x", text), items)})
            self.assertEqual((code, out), (0, []), err)

    def test_items_count_toward_folder_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"many": (pack_toml("many"), {"d%d" % i: "format = 1\n" for i in range(200)})})
            for i in range(57):
                os.makedirs(os.path.join(tmp, "many", "items", "i%d" % i))
                with open(os.path.join(tmp, "many", "items", "i%d" % i, "item.toml"), "w", newline="\n") as f:
                    f.write("format = 1\n")
            code, out, err = run(CHECK, "check", tmp)
        self.assertEqual(out, ["many: more than 256 content folders (has 257); nothing in it is read"])


class Maps(unittest.TestCase):
    """The map type (docs/CONTENT.md, "Maps"): a folder maps/<name>/ with map.toml and the built screen.map, screen.tfs
    and script.txt, its keys, the file limits and the entrance conflicts. screen.map and screen.tfs are the stand-ins
    tiny_map and tiny_tfs here; packs/dw.test/maps/screen holds just map.toml and script.txt."""
    SCREEN = os.path.join(ROOT, "packs", "dw.test", "maps", "screen")
    GOOD = read(os.path.join(SCREEN, "map.toml"))
    DOOR = 'host = "stock:map/MAYO03"\nslot = 4\n'     # the entrance's host and slot
    W = "x/maps/a/map.toml:"

    def check(self, packs, **kw):
        """packs: {pack id: {folder: map.toml text, or (text, {file: bytes, or None to leave it out})}}"""
        with tempfile.TemporaryDirectory() as tmp:
            for pid, folders in packs.items():
                os.makedirs(os.path.join(tmp, pid))
                with open(os.path.join(tmp, pid, "pack.toml"), "w", newline="\n") as f:
                    f.write(pack_toml(pid, kw.get("pack_extra", "")))
                for name, spec in folders.items():
                    text, files = spec if isinstance(spec, tuple) else (spec, {})
                    d = os.path.join(tmp, pid, "maps", name)
                    os.makedirs(d)
                    with open(os.path.join(d, "map.toml"), "w", encoding="utf-8", newline="\n") as f:
                        f.write(text)
                    for n, b in dict({"screen.map": TINY["screen.map"], "screen.tfs": TINY["screen.tfs"],
                                      "script.txt": raw(os.path.join(self.SCREEN, "script.txt"))}, **files).items():
                        if b is not None:
                            with open(os.path.join(d, n), "wb") as f:
                                f.write(b)
            return run(CHECK, "check", tmp)

    def one(self, text, files=None):
        return self.check({"x": {"a": (text, files or {})}})

    def test_good_folder_loads(self):
        code, out, err = self.one(self.GOOD)
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("\n  x:map/a\n", err)
        self.assertIn("map: x:map/a: 'Test screen', screen.map 10290 B, screen.tfs 16908 B, 1 arrivals, 1 exits, "
                      "entrances: stock:map/MAYO03 slot 4\n", err)

    def test_files_are_needed(self):
        for name in ("screen.map", "screen.tfs", "script.txt"):
            code, out, _ = self.one(self.GOOD, {name: None})
            self.assertEqual((code, out), (1, ["x/maps/a/%s: missing: a map folder needs a %s" % (name, name)]), name)

    def test_file_size_limits(self):
        for name in ("screen.map", "screen.tfs"):
            big = {"screen.map": tiny_map(6, 5, 0x78800 - len(tiny_map(6, 5))), "screen.tfs": tiny_tfs(30)}
            self.assertEqual(self.one(self.GOOD, big)[:2], (0, []), name)  # the MAP at 0x78800 B, the TFS 492160 B
            code, out, _ = self.one(self.GOOD, {name: b"\0" * 0x78801})
            self.assertEqual((code, out), (1, ["x/maps/a/%s: 493569 bytes: the game reads it into a 493568 byte "
                                               "buffer (0x78800)" % name]), name)

    def test_map_toml_is_checked(self):
        for what, text, expect in (
                ("unknown key", self.GOOD.replace("format = 1\n", "format = 1\ncolour = 1\n"), "colour: unknown key"),
                ("slot 10", self.GOOD.replace("slot = 4", "slot = 10"), "entrance[0].slot: 10 is out of range 0..9"),
                ("cell 100", self.GOOD.replace("[22, 62]", "[100, 62]"),
                 "entrance[0].cells[0][0]: 100 is out of range 0..99"),
                ("cell -1", self.GOOD.replace("[22, 62]", "[22, -1]"),
                 "entrance[0].cells[0][1]: -1 is out of range 0..99"),
                ("facing", self.GOOD.replace("facing = 2048", "facing = 4096"),
                 "arrival[0].facing: 4096 is out of range 0..4095"),
                ("name", self.GOOD.replace('"Test screen"', '"' + "W" * 21 + '"'), None),
                ("no name", self.GOOD.replace('name = "Test screen"\n', ""), "name: missing required field")):
            code, out, err = self.one(text)
            self.assertEqual(code, 1, (what, out))
            self.assertEqual(len(out), 1, (what, out))
            self.assertTrue(out[0].startswith(self.W + (expect or "name: ")), (what, out))
            if expect:
                self.assertEqual(out[0], self.W + expect, what)
        self.assertEqual(self.one(self.GOOD.replace('"Test screen"', '"' + "W" * 20 + '"'))[:2], (0, []))

    def test_keys_must_resolve(self):
        for what, text, field, key in (
                ("exit to a pack key", self.GOOD.replace('to = "stock:map/MAYO03"', 'to = "x:map/nowhere"'),
                 "exit[0].to", "x:map/nowhere"),
                ("a shared file's bare name", self.GOOD.replace('to = "stock:map/MAYO03"', 'to = "stock:map/YAKA25"'),
                 "exit[0].to", "stock:map/YAKA25"),
                ("a file that has several screens' bare name", self.GOOD.replace(self.DOOR, 'host = "stock:map/GIAS06"\nslot = 4\n'),
                 "entrance[0].host", "stock:map/GIAS06"),
                ("an empty row's name", self.GOOD.replace('exit = 0', 'exit = 0').replace(
                    '[save]\nhost = "stock:map/MAYO03"', '[save]\nhost = "stock:map/NOWHERE"'), "save.host",
                 "stock:map/NOWHERE")):
            code, out, _ = self.one(text)
            self.assertEqual((code, out), (1, [self.W + "%s: unknown key '%s'" % (field, key)]), what)
        for key in ("stock:map/YAKA25.65", "stock:map/YAKA25.232", "stock:map/GIAS06A", "stock:map/GIAS06B"):
            self.assertEqual(self.one(self.GOOD.replace('to = "stock:map/MAYO03"', 'to = "%s"' % key))[:2], (0, []), key)

    def test_a_card_always_has_a_stock_screen(self):
        """A card made on a pack screen names [save], else its first entrance's host: a screen with neither is
        refused; either alone loads."""
        door = self.GOOD[self.GOOD.index("[[entrance]]"):self.GOOD.index("# A card")]
        save = self.GOOD[self.GOOD.index("[save]"):]
        self.assertEqual(self.one(self.GOOD.replace(door, "").replace(save, ""))[:2], (1, [
            self.W + "save: missing: a screen with no [[entrance]] needs a [save], the stock screen a memory card made "
                     "on it names"]))
        self.assertEqual(self.one(self.GOOD.replace(door, ""))[:2], (0, []))
        self.assertEqual(self.one(self.GOOD.replace(save, ""))[:2], (0, []))

    def test_arrivals(self):
        twice = self.GOOD + '\n[[arrival]]\nname = "start"\nx = 0\ny = 0\nz = 0\nfacing = 0\n'
        self.assertEqual(self.one(twice)[:2], (1, [self.W + "arrival[1].name: 'start' is also arrival[0]'s name"]))
        for what, text, expect in (
                ("a stock exit is a number", self.GOOD.replace('arrival = "4"', 'arrival = "start"'),
                 "exit[0].arrival: 'start' is not a stock exit number 0-9 (a stock screen has no named arrivals)"),
                ("an entrance leads to an arrival", self.GOOD.replace('to = "start"', 'to = "nope"'),
                 "entrance[0].to: 'nope' is not an arrival of this screen"),
                ("an exit to this screen", self.GOOD.replace('to = "stock:map/MAYO03"\narrival = "4"',
                                                              'to = "x:map/a"\narrival = "nope"'),
                 "exit[0].arrival: 'nope' is not an arrival of this screen")):
            self.assertEqual(self.one(text)[:2], (1, [self.W + expect]), what)
        self.assertEqual(self.one(self.GOOD.replace('to = "stock:map/MAYO03"\narrival = "4"',
                                                    'to = "x:map/a"\narrival = "start"'))[:2], (0, []))

    def test_built_files_are_checked(self):
        """A placeholder is never served: the MAP must have the shape loadMap reads, the TFS the size its tiles give."""
        for what, files, expect in (
                ("a 100-byte MAP", {"screen.map": b"\0" * 100},
                 "x/maps/a/screen.map: not a built MAP: its header (0) is not 3 or 5-10 offsets"),
                ("a 100-byte TFS", {"screen.tfs": b"\0" * 100},
                 "x/maps/a/screen.tfs: not this MAP's built TFS: 0 palettes, not 1-5"),
                ("a TFS short of its tiles", {"screen.tfs": tiny_tfs(0)},
                 "x/maps/a/screen.tfs: not this MAP's built TFS: 520 bytes, short of 8 + 512 x 1 palettes + 16388 x 1 "
                 "tiles = 16908 (docs/GAME.md 3.5)"),
                ("a grid past 35 tiles", {"screen.map": tiny_map(6, 6)},
                 "x/maps/a/screen.map: not a built MAP: its tile grid 6 x 6 is not within 11 x 8, 35 tiles"),
                ("no collision", {"screen.map": tiny_map()[:-1]},
                 "x/maps/a/screen.map: not a built MAP: its collision block is shorter than 10000 bytes")):
            self.assertEqual(self.one(self.GOOD, files)[:2], (1, [expect]), what)

    def test_exit_to_another_pack_screen_names_its_arrival(self):
        b = Maps.GOOD[:Maps.GOOD.index("# A door added")] + Maps.GOOD[Maps.GOOD.index("# A card"):]  # a second screen, no door
        to_b = lambda arrival: self.GOOD.replace('to = "stock:map/MAYO03"\narrival = "4"',
                                                 'to = "x:map/b"\narrival = "%s"' % arrival)
        self.assertEqual(self.check({"x": {"a": to_b("start"), "b": b}})[:2], (0, []))
        code, out, _ = self.check({"x": {"a": to_b("east"), "b": b}})
        self.assertEqual((code, out), (1, [self.W + "exit[0].arrival: 'east' is not an arrival of x:map/b"]))

    def test_script_pack_keys_must_resolve(self):
        """A script's pack keys (an item it gives, a screen it warps to) are checked at load like map.toml's: a key no
        pack loads refuses the folder, and so does one naming a refused folder."""
        b = Maps.GOOD[:Maps.GOOD.index("# A door added")] + Maps.GOOD[Maps.GOOD.index("# A card"):]
        for what, script, expect in (
                ("an unknown item", 'section talk 5\nreward flag 630 items x:item/nothing 5 money 100\nend\n', "x:item/nothing"),
                ("an unknown screen", 'section arrival\nwarp x:map/nowhere start\nend\n', "x:map/nowhere")):
            code, out, err = self.one(self.GOOD, {"script.txt": script.encode()})
            self.assertEqual(code, 1, (what, out, err))
            self.assertEqual(len(out), 1, (what, out))
            self.assertIn("x/maps/a/script.txt", out[0], what)
            self.assertIn(expect, out[0], what)
        code, out, _ = self.check({"x": {"a": (self.GOOD, {"script.txt": b'section arrival\nwarp x:map/b start\nend\n'}),
                                         "b": (b, {"screen.map": b"\0" * 100})}})
        self.assertEqual(code, 1)
        self.assertEqual(len(out), 2, out)
        self.assertTrue(any(o.startswith("x/maps/a/script.txt") and "x:map/b" in o for o in out), out)

    def test_exits_use_distinct_slots(self):
        twice = self.GOOD + '\n[[exit]]\nslot = 0\nto = "stock:map/MAYO03"\narrival = "0"\n'
        self.assertEqual(self.one(twice)[:2], (1, [self.W + "exit[1].slot: warp slot 0 is also exit[0]'s"]))

    def test_entrance_on_a_stock_screen_only(self):
        code, out, _ = self.one(self.GOOD.replace(self.DOOR, 'host = "x:map/a"\nslot = 4\n'))
        self.assertEqual((code, out), (1, [self.W + "entrance[0].host: 'x:map/a' is not a stock screen "
                                                    "(stock:map/<FILE>)"]))
        code, out, _ = self.one(self.GOOD.replace('[save]\nhost = "stock:map/MAYO03"', '[save]\nhost = "x:map/a"'))
        self.assertEqual((code, out), (1, [self.W + "save.host: 'x:map/a' is not a stock screen (stock:map/<FILE>)"]))

    def test_entrances_conflict_across_packs(self):
        # same host and slot: both folders named, neither loads; different cells so only the slot clashes
        b = self.GOOD.replace("[22, 6", "[32, 6").replace("[23, 6", "[33, 6")
        code, out, err = self.check({"x": {"a": self.GOOD}, "y": {"b": b}})
        self.assertEqual((code, out), (1, [
            "x/maps/a/map.toml:entrance[0]: slot 4 of stock:map/MAYO03 is also taken by y:map/b entrance[0]",
            "y/maps/b/map.toml:entrance[0]: slot 4 of stock:map/MAYO03 is also taken by x:map/a entrance[0]"]))
        self.assertNotIn("\n  x:map/a\n", err)   # neither folder loads
        self.assertNotIn("\n  y:map/b\n", err)
        # overlapping cells on one host, different slots
        c = self.GOOD.replace("slot = 4", "slot = 5").replace("[22, 62]", "[40, 40]").replace("[22, 63]", "[23, 67]")
        code, out, _ = self.check({"x": {"a": self.GOOD}, "y": {"b": c}})
        self.assertEqual((code, out), (1, [
            "x/maps/a/map.toml:entrance[0]: cell [23, 67] of stock:map/MAYO03 is also a door cell of y:map/b entrance[0]",
            "y/maps/b/map.toml:entrance[0]: cell [23, 67] of stock:map/MAYO03 is also a door cell of x:map/a entrance[0]"]))
        # the same cells on another host, and another slot on the host, are no conflict
        other = self.GOOD.replace(self.DOOR, 'host = "stock:map/MAYO02"\nslot = 4\n')
        moved = self.GOOD.replace("slot = 4", "slot = 5").replace("[22, 6", "[32, 6").replace("[23, 6", "[33, 6")
        for second in (other, moved):
            code, out, err = self.check({"x": {"a": self.GOOD}, "y": {"b": second}})
            self.assertEqual((code, out), (0, []), err)

    def test_entrances_conflict_within_a_pack_and_a_folder(self):
        code, out, _ = self.check({"x": {"a": self.GOOD, "b": self.GOOD}})
        self.assertEqual(code, 1)
        self.assertIn("x/maps/a/map.toml:entrance[0]: slot 4 of stock:map/MAYO03 is also taken by x:map/b entrance[0]", out)
        self.assertIn("x/maps/b/map.toml:entrance[0]: slot 4 of stock:map/MAYO03 is also taken by x:map/a entrance[0]", out)
        twin = self.GOOD + ("\n[[entrance]]\nhost = \"stock:map/MAYO03\"\nslot = 4\ncells = [[50, 50]]\nto = \"start\"\n"
                            "back = { x = 0, y = 0, z = 0, facing = 0 }\n")
        code, out, _ = self.one(twin)
        self.assertEqual((code, out), (1, [
            self.W + "entrance[0]: slot 4 of stock:map/MAYO03 is also taken by x:map/a entrance[1]",
            self.W + "entrance[1]: slot 4 of stock:map/MAYO03 is also taken by x:map/a entrance[0]"]))

    def test_refused_folder_takes_its_referrers_with_it(self):
        b = ('format = 1\nname = "B"\n[[exit]]\nslot = 0\nto = "x:map/a"\narrival = "start"\n'
             '[save]\nhost = "stock:map/MAYO03"\nexit = 0\nspawn = { x = 0, y = 0, z = 0, facing = 0 }\n')
        code, out, err = self.check({"x": {"a": self.GOOD}, "y": {"b": self.GOOD.replace("[22, 6", "[32, 6").replace(
            "[23, 6", "[33, 6")}, "z": {"c": b.replace('"x:map/a"', '"y:map/b"')}})
        self.assertEqual(code, 1)
        self.assertEqual(out[-1], "z/maps/c/map.toml:exit[0].to: unknown key 'y:map/b'")

    def test_map_content_is_not_overridden(self):
        code, out, _ = self.check({"x": {"a": self.GOOD}}, pack_extra='[override."x:map/a"]\nname = "Other"\n')
        self.assertEqual((code, out), (1, ['x/pack.toml:override."x:map/a": map content cannot be overridden yet']))

    def test_stock_keys(self):
        code, out, err = run(CHECK, "stock-keys")
        self.assertEqual(code, 0, err)
        text = chr(10).join(out)
        self.assertIn("### Maps", text)
        rows = re.findall(r"(?m)^\| (\d+) \| `stock:map/([A-Z0-9_.]+)` \|$", text.split("### Maps")[1])
        keys = dict((k, int(r)) for r, k in rows)
        # 255 rows, 11 empty (239-246, 250-252); YAKA25 is used by rows 65 and 232
        self.assertEqual((len(rows), len(keys)), (244, 244))
        for key, row in (("MAYO03", 2), ("GCAN07", 42), ("GIAS09", 78), ("GIAS06A", 75), ("GIAS06B", 131),
                         ("YAKA25.65", 65), ("YAKA25.232", 232)):
            self.assertEqual(keys.get(key), row, key)
        for key in ("YAKA25", "GIAS06"):
            self.assertNotIn(key, keys)
        self.assertEqual([int(r) for r, _ in rows], sorted({int(r) for r, _ in rows}))
        self.assertFalse({239, 246, 250, 252} & {int(r) for r, _ in rows})
        with tempfile.TemporaryDirectory() as tmp:   # the same without a disc
            self.assertEqual(run(no_disc_copy(tmp), "stock-keys")[1], out)

    def test_schema(self):
        code, out, err = run(CHECK, "schema", "map")
        self.assertEqual(code, 0, err)
        doc = json.loads("\n".join(out))
        self.assertEqual(set(doc["required"]), {"format", "name"})
        self.assertFalse(doc["additionalProperties"])
        pattern = doc["properties"]["entrance"]["items"]["properties"]["host"]["pattern"]
        for ok in ("stock:map/MAYO03", "stock:map/YAKA25.65", "dw.test:map/screen"):
            self.assertTrue(re.search(pattern, ok), ok)
        for bad in ("stock:map/MAYO03x", "stock:map/YAKA25.", "x:map/A", "stock:item/x"):
            self.assertFalse(re.search(pattern, bad), bad)


class MapScript(unittest.TestCase):
    """The map script compiler (docs/CONTENT.md, "Map scripts"): `content_check script <folder>` prints the bytes of
    <folder>/script.txt as hex, or the error with its line."""
    # the Hidden Glade's folder (docs/CONTENT.md, "Maps"), written by tools/gen_newmap.py
    GLADE = os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps", "1.0.0", "glade-pack", "maps", "glade")

    def compile(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "script.txt"), "w", newline="\n") as f:
                f.write(text)
            return run(CHECK, "script", tmp)

    def bytes_of(self, text):
        code, out, err = self.compile(text)
        self.assertEqual(code, 0, out)
        return bytes.fromhex(out[0])

    def fails(self, text, expect):
        code, out, _ = self.compile(text)
        self.assertEqual((code, out), (1, ["script.txt:" + expect]), text)

    # Phase C Task 4: the folder's script is gen_newmap.boss_script but for these two sections, the catch-up arrival
    # and the boss's talk (its win path sets boss_disk while 630 is clear, the haul adds the Bramble Disk, and the paid
    # boxes are `text paid` lines, so no item name is encoded at serve time).
    GLADE_SNIPPETS = {
        "section arrival": CATCHUP.format(n=630, disk="bramble_snare_disk", name="Bramble Disk"),
        "section talk 5": "\n".join([
            "section talk 5", 'say "So you found my glade." "Show me your strength!"', "battle",
            WIN_FLAG.format(n=630).rstrip("\n"),
            'text paid "Got Off. Chip x5!" "Got Def. Chip x5!" "Got Brain Chip x5!"',
            'text paid "Got Quick Chip x5!" "Got HP Chip x5!" "Got MP Chip x5!"',
            'text paid "Got sup.recovery x5!" "Got Sup.restore x5!" "Got Bramble Disk x1!"',
            'text paid "Got 60000 bits!"',
            "reward flag 630 items stock:item/off__chip 5, stock:item/def__chip 5, stock:item/brain_chip 5, "
            "stock:item/quick_chip 5, stock:item/hp_chip 5, stock:item/mp_chip 5, stock:item/sup_recovery 5, "
            "stock:item/sup_restore 5, dw.moves:item/bramble_snare_disk 1 money 60000",
            "end", ""])}

    def test_glade_script_is_the_generators_boss_script(self):
        """gen_newmap.boss_script is still what the old package served as glade.dg (its hash), its paid boxes naming
        the items as the compiler does (content_stock_names.inc). The shipped glade folder's script.txt, compiled with
        dw.moves beside it, is that script but for GLADE_SNIPPETS: the same sections, the boss's talk starting with the
        same lines and fight. Never skipped: a missing folder fails."""
        self.assertTrue(os.path.isfile(os.path.join(self.GLADE, "script.txt")), "no glade script.txt in %s" % self.GLADE)
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import gen_newmap as G
        table = read(os.path.join(ROOT, "content", "content_stock_names.inc")).split("STOCK_ITEMS[128] = {")[1]
        items = re.findall(r'^\s*"([^"]*)",?$', table.split("};")[0], re.M)
        self.assertEqual(len(items), 128)
        legacy = G.boss_script([items[i] for i, _, _ in G.HAUL])
        # the old package's shipped assets/glade.dg, byte for byte
        self.assertEqual(hashlib.sha256(legacy).hexdigest(),
                         "1b5f642c1218e2de1751479ac64e8aeb565f407ca95fc25751bac3fac0181d30")
        with tempfile.TemporaryDirectory() as tmp:
            packs = os.path.join(tmp, "packs")
            shutil.copytree(os.path.dirname(os.path.dirname(self.GLADE)), os.path.join(packs, "dw.glade"))
            shutil.copytree(MOVES_PACK, os.path.join(packs, "dw.moves"))
            folder = os.path.join(packs, "dw.glade", "maps", "glade")
            code, out, err = run(CHECK, "script", folder, "--packs", packs)
            self.assertEqual(code, 0, out + [err])
            got = bytes.fromhex(out[0])
            want = compile_as(packs, folder, swap_sections(read(os.path.join(folder, "script.txt")),
                                                           self.GLADE_SNIPPETS))
        self.assertEqual(got, want)
        g, s = script_sections(got), script_sections(legacy)
        self.assertEqual(list(g), list(s))
        head = len(s[5]) - len(s[5].split(bytes.fromhex("2700 6700 0100 6600"), 1)[1])   # its lines, then `battle`
        self.assertEqual(g[5][:head], s[5][:head])
        # the haul, independent of the snippets: newmap_engine's haul_tail with the disk as a ninth kind (item 128, a
        # pack key offline) and PAID_PAGES naming it, ending the boss's talk
        import newmap_engine as E
        names = [items[i] for i, _, _ in G.HAUL]
        tail = lambda at: E.haul_tail(at, G.REWARD_TRIGGER, [(i, n) for i, n, _ in G.HAUL] + [(128, 1)], G.BITS,
                                      G.PAID_PAGES(names, "Bramble Disk"), G.FULL_LINES, G.STACK_LINES,
                                      G.PURSE_LINES, G.SCRATCH_PSTAT)
        n = len(tail(0))
        self.assertEqual(g[5][-n:], tail(section_at(got, 5) + len(g[5]) - n))

    def test_warp_compiles_to_4b_and_lists_the_key(self):
        code, out, _ = self.compile("section arrival\nwarp stock:map/MAYO03 0\nend\n")
        self.assertEqual((code, out), (0, ["08 00 fe 00 08 00 ff ff 4b 02 00 ff fe 00", "warp stock:map/MAYO03"]))

    def test_errors_name_the_line(self):
        item = lambda key: ('section talk 5\nreward flag 630 items %s 5 money 100\nend\n' % key)
        for what, text, expect in (
                ("unknown item", item("stock:item/nothing"), "2: unknown item key stock:item/nothing"),
                ("29 characters", 'section arrival\nsay "%s"\nend\n' % ("a" * 29),
                 "2: a line is at most 28 characters (this one has 29)"),
                ("4 lines", 'section arrival\nsay "a" "b" "c" "d"\nend\n',
                 "2: a box is 1 to 3 lines (this one has 4)"),
                ("character", 'section arrival\nsay "a_b"\nend\n',
                 "2: the character '_' has no glyph (use A-Z a-z 0-9 space . , ! ? ' -)"),
                ("talk 13", "section talk 13\nend\n", "1: talk 13: a talk section is 5 to 12"),
                ("talk 4", "section talk 4\nend\n", "1: talk 4: a talk section is 5 to 12"),
                ("no end", "section arrival\nsay \"a\"\n", "1: section arrival has no end"),
                ("no end before next", "section arrival\nsection talk 5\nend\n",
                 "2: section arrival (line 1) has no end before this section"),
                ("outside", "say \"a\"\n", "1: `say` is outside a section (open one with `section`)"),
                ("same section twice", "section talk 5\nend\nsection talk 5\nend\n",
                 "3: this section is also at line 1"),
                ("unknown map", "section arrival\nwarp stock:map/NOPE 0\nend\n", "2: unknown map key stock:map/NOPE"),
                ("after reward", item("stock:item/hp_chip") .replace("end\n", 'say "a"\nend\n'),
                 "3: `say` can never run: every path of a reward ends the script"),
                ("unknown statement", "section arrival\njump 3\nend\n", "2: unknown statement `jump`"),
                ("duplicate item", 'section talk 5\nreward flag 630 items stock:item/hp_chip 5, stock:item/hp_chip 2 '
                 'money 100\nend\n', "2: item key stock:item/hp_chip is named twice in one reward"),
                ("stock warp by name", "section arrival\nwarp stock:map/MAYO03 start\nend\n",
                 "2: expected `warp <map key> <arrival>` (a stock exit number 0-255, or a pack screen's arrival name)")):
            with self.subTest(what):
                self.fails(text, expect)

    def test_script_size_limit(self):
        box = 'say "%s" "%s" "%s"\n' % (("a" * 28,) * 3)
        text = lambda n: "section arrival\n" + box * n + "end\n"
        small = len(self.bytes_of(text(1))) - len(self.bytes_of(text(0)))
        fits = (0x4000 - len(self.bytes_of(text(0)))) // small
        self.assertLessEqual(len(self.bytes_of(text(fits))), 0x4000)
        code, out, _ = self.compile(text(fits + 1))
        self.assertEqual(code, 1)
        self.assertRegex(out[0], r"^script\.txt: the script compiles to \d+ bytes: the game reads at most 16384 \(0x4000\)$")

    def test_a_bad_script_refuses_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(os.path.join(ROOT, "packs", "dw.test"), os.path.join(tmp, "dw.test"))
            with open(os.path.join(tmp, "dw.test", "maps", "screen", "script.txt"), "w", newline="\n") as f:
                f.write('section talk 5\nsay "%s"\nend\n' % ("a" * 29))
            for n in ("screen.map", "screen.tfs"):
                with open(os.path.join(tmp, "dw.test", "maps", "screen", n), "wb") as f:
                    f.write(TINY[n])
            code, out, _ = run(CHECK, "check", tmp)
            self.assertEqual(code, 1)
            self.assertIn("dw.test/maps/screen/script.txt: line 2: a line is at most 28 characters (this one has 29)", out)

    EAST = '\n[[arrival]]\nname = "east"\nx = 0\ny = 0\nz = 0\nfacing = 0\n'

    def packs_with(self, tmp, scripts):
        """A packs folder with pack x: map `a` (the dw.test screen plus a second arrival, "east") and a map per
        {name: script text}. Returns the packs folder."""
        packs = os.path.join(tmp, "packs")
        os.makedirs(os.path.join(packs, "x"))
        with open(os.path.join(packs, "x", "pack.toml"), "w", newline="\n") as f:
            f.write(pack_toml("x", ""))
        for name, script in dict({"a": 'section arrival\nend\n'}, **scripts).items():
            d = os.path.join(packs, "x", "maps", name)
            os.makedirs(d)
            with open(os.path.join(d, "map.toml"), "w", encoding="utf-8", newline="\n") as f:
                # only `a` keeps the door: two folders on one host slot are refused
                door = Maps.GOOD.index("# A door added")
                f.write((Maps.GOOD if name == "a" else Maps.GOOD[:door] + Maps.GOOD[Maps.GOOD.index("# A card"):]) + self.EAST)
            with open(os.path.join(d, "script.txt"), "w", newline="\n") as f:
                f.write(script)
            for n in ("screen.map", "screen.tfs"):
                with open(os.path.join(d, n), "wb") as f:
                    f.write(TINY[n])
        return packs

    def test_warp_to_a_pack_screen_names_an_arrival(self):
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs_with(tmp, {})
            folder = os.path.join(tmp, "b")
            os.makedirs(folder)
            for arrival, expect in (("start", "4b ef 00 ff"), ("east", "4b ef 01 ff")):
                with open(os.path.join(folder, "script.txt"), "w", newline="\n") as f:
                    f.write("section arrival\nwarp x:map/a %s\nend\n" % arrival)
                code, out, err = run(CHECK, "script", folder, "--packs", packs)
                self.assertEqual((code, out[0]), (0, "08 00 fe 00 08 00 ff ff %s fe 00" % expect), err)
            with open(os.path.join(folder, "script.txt"), "w", newline="\n") as f:
                f.write("section arrival\nsay \"a\"\nwarp x:map/a west\nend\n")
            code, out, _ = run(CHECK, "script", folder, "--packs", packs)
            self.assertEqual((code, out), (1, ['script.txt:3: unknown arrival "west" of x:map/a']))

    def test_load_checks_a_warps_arrival_across_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs_with(tmp, {"b": "section arrival\nwarp x:map/a east\nend\n",
                                          "c": "section arrival\nend\nsection talk 5\nwarp x:map/a west\nend\n"})
            code, out, _ = run(CHECK, "check", packs)
            self.assertEqual((code, out), (1, ['x/maps/c/script.txt: line 4: unknown arrival "west" of x:map/a']))

    def test_a_known_key_with_no_value_now_compiles_to_nothing(self):
        """At serve time a known key with no value now (a pack screen with no row, a pack item that cannot bind) skips
        its statement, said with file:line, and the rest serves (content_check_test's script-unbound answers the named
        keys as the game does). A key no pack defines still refuses."""
        if not os.path.isfile(CHECK_TEST):
            raise AssertionError("%s is not built" % CHECK_TEST)
        script = ('section arrival\nend\n'
                  'section talk 5\nsay "Hi"\nwarp x:map/gone start\nend\n'
                  'section talk 6\nbattle\nreward flag 630 items x:item/gone 1 money 100\nend\n')
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "script.txt"), "w", newline="\n") as f:
                f.write(script)
            code, out, err = run(CHECK_TEST, "script-unbound", tmp, "x:map/gone", "x:item/gone")
            self.assertEqual((code, out), (0, [
                # table: arrival at 0x10, talk 5 at 0x12, talk 6 at 0x20
                "10 00 fe 00 10 00 05 00 12 00 06 00 20 00 ff ff"
                " fe 00"                                         # arrival: END
                " 1b 05 1a 00 82 67 82 89 0d 00 00 00 fe 00"     # talk 5: the line, no warp, END
                " 27 00 67 00 01 00 66 00 fe 00",                # talk 6: the fight, no haul, END
                "warp x:map/gone",
                "skip script.txt:5: warp x:map/gone: the screen has no row now, so this warp does nothing",
                "skip script.txt:9: reward: x:item/gone cannot be bound now, so this reward gives nothing and its "
                "flag stays unset"]), err)
            with open(os.path.join(tmp, "script.txt"), "w", newline="\n") as f:
                f.write("section arrival\nwarp stock:map/NOPE 0\nend\n")
            code, out, _ = run(CHECK_TEST, "script-unbound", tmp, "x:map/gone")
            self.assertEqual((code, out), (1, ["script.txt:2: unknown map key stock:map/NOPE"]))

    def test_the_committed_test_screen_script_compiles(self):
        for screen in ("screen", "flags"):
            code, out, _ = run(CHECK, "script", os.path.join(ROOT, "packs", "dw.test", "maps", screen))
            self.assertEqual(code, 0, out)


class MapScriptFlags(unittest.TestCase):
    """Pack flags, pack variables and branches in map scripts (docs/CONTENT.md, "Map scripts"): ids from the call
    table the registry builds at load (0x8000 up, in pack load order, then folder, then source order), stock triggers
    by number, if/else/endif, and the load-time refusals (a name used as a flag and a variable, the storage caps)."""
    BAND = 0x8000

    @staticmethod
    def ops(b):
        """The script's first body as (offset, text, targets) per op, decoded straight through (tools/dis_script.py)."""
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import dis_script as D
        p, out = struct.unpack_from("<H", b, 0)[0], []
        while p < len(b):
            text, nxt, targets = D.decode(b, p)
            out.append((p, text, targets))
            p = nxt if nxt is not None else p + (4 if b[p] == 0x16 else 2)   # past a JUMP_TO or an END_SECTION
        return out

    def compile(self, text, folder=None, packs=None):
        with tempfile.TemporaryDirectory() as tmp:
            folder = folder or tmp
            if text is not None:
                with open(os.path.join(folder, "script.txt"), "w", newline="\n") as f:
                    f.write(text)
            return run(CHECK, "script", folder, *(["--packs", packs] if packs else []))

    def bytes_of(self, text, **kw):
        code, out, err = self.compile(text, **kw)
        self.assertEqual(code, 0, out + [err])
        return bytes.fromhex(out[0])

    @staticmethod
    def packs(tmp, maps, items=None):
        """A packs folder: maps {pack: {folder: script}} (map.toml: the dw.test screen with no door), items {pack:
        [set_var names, one item each]}. Returns its path."""
        root = os.path.join(tmp, "packs")
        good = Maps.GOOD[:Maps.GOOD.index("# A door added")] + Maps.GOOD[Maps.GOOD.index("# A card"):]
        for pid in set(maps) | set(items or {}):
            os.makedirs(os.path.join(root, pid), exist_ok=True)
            with open(os.path.join(root, pid, "pack.toml"), "w", newline="\n") as f:
                f.write(pack_toml(pid))
            for name, script in maps.get(pid, {}).items():
                d = os.path.join(root, pid, "maps", name)
                os.makedirs(d)
                for n, b in dict(TINY, **{"map.toml": good.encode(), "script.txt": script.encode()}).items():
                    with open(os.path.join(d, n), "wb") as f:
                        f.write(b)
            for i, var in enumerate((items or {}).get(pid, [])):
                d = os.path.join(root, pid, "items", "i%d" % i)
                os.makedirs(d)
                with open(os.path.join(d, "item.toml"), "w", newline="\n") as f:
                    f.write(Items.item(use='"field"') + '[[effect]]\ntype = "set_var"\nname = "%s"\nadd = 1\n' % var)
                with open(os.path.join(d, "icon.tim"), "wb") as f:
                    f.write(icon_tim())
        return root

    FLAG_SCRIPT = ('section talk 5\nset flag gate\nif flag gate\nsay "A"\nelse\nsay "B"\nendif\nend\n')

    def test_set_and_test_a_flag(self):
        b = self.bytes_of(self.FLAG_SCRIPT)
        ops = self.ops(b)
        (_, set_, _), (_, if_, (to_b,)), (_, say_a, _), _, (_, jump, (to_end,)), (at_b, say_b, _), _, \
            (at_end, end, _) = ops
        flag = int(re.fullmatch(r"SET_TRIGGER (\d+)", set_).group(1))
        self.assertGreaterEqual(flag, self.BAND)
        self.assertEqual(b[ops[0][0]:ops[0][0] + 4], b"\x1c\x00" + struct.pack("<H", flag))
        self.assertEqual(if_, "IF trigger %d set else->%04x" % (flag, to_b))
        self.assertEqual((say_a, say_b), ("SET_DIALOG_OWNER 5", "SET_DIALOG_OWNER 5"))
        self.assertEqual((to_b, jump), (at_b, "JUMP_TO ->%04x" % at_end))   # else: the "B" box; then: past endif
        self.assertEqual(b[at_b + 2:at_b + 6], bytes.fromhex("1a00 8261"))   # 1A 00 'B'
        self.assertEqual((to_end, end), (at_end, "END_SECTION"))

    def test_ids_are_stable(self):
        """The same script compiles to the same ids twice, and after a pack later in load order adds its own."""
        script = ('section talk 5\nset var coins 2\nif var coins >= 3\nsay "A"\nendif\nset flag gate\nend\n')
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, {"a": {"m": 'section talk 6\nset flag first\nend\n', "n": script}})
            folder = os.path.join(packs, "a", "maps", "n")
            one, two = (self.bytes_of(None, folder=folder, packs=packs) for _ in range(2))
            self.packs(tmp, {"z": {"m": 'section talk 5\nset flag zed\nadd var coins 1\nend\n'}})
            three = self.bytes_of(None, folder=folder, packs=packs)
        self.assertEqual(one, two)
        self.assertEqual(one, three)
        # a's m holds the first entry (first), so n's are the next three: coins = 2, coins >= 3, gate
        ids = [int(t.split()[-1]) for _, t, _ in self.ops(one) if t.startswith("SET_TRIGGER")]
        self.assertEqual(ids, [self.BAND + 1, self.BAND + 3])
        self.assertIn("IF trigger %d set" % (self.BAND + 2), " ".join(t for _, t, _ in self.ops(one)))

    def test_var_compare(self):
        b = self.bytes_of('section talk 5\nadd var coins 1\nif var coins >= 3\nsay "A"\nendif\n'
                          'if var coins >= 3\nsay "B"\nendif\nif var coins < 3\nsay "C"\nendif\nset var coins -7\nend\n')
        trig = [int(re.search(r"(\d+)", t).group(1)) for _, t, _ in self.ops(b) if t.startswith(("SET_TRIGGER", "IF"))]
        add, ge, ge2, lt, set_ = trig
        self.assertEqual(ge, ge2)
        self.assertEqual(len({add, ge, lt, set_}), 4)
        self.assertTrue(all(t >= self.BAND for t in trig))

    def test_clear_flag(self):
        """`clear flag` is CLEAR_TRIGGER (1D 00) on the flag's own id: the id `set flag` and `if flag` use."""
        b = self.bytes_of('section talk 5\nset flag gate\nclear flag gate\nif not flag gate\nsay "A"\nendif\nend\n')
        flag = struct.unpack_from("<H", b, self.ops(b)[0][0] + 2)[0]
        self.assertGreaterEqual(flag, self.BAND)
        self.assertIn(b"\x1c\x00" + struct.pack("<H", flag) + b"\x1d\x00" + struct.pack("<H", flag) +
                      b"\x19\x00\x01\x00" + struct.pack("<H", flag), b)

    def test_teach_compiles(self):
        """`teach <move key>` is SET_TRIGGER on a call id, `if [not] knows <move key>` an IF on one: each in the band,
        the key's own entry (the same id for the same key, the teach's and the test's apart)."""
        key = "x:move/frost_spit"
        b = self.bytes_of('section talk 5\nif knows %s\nsay "A"\nendif\nif not knows %s\nsay "B"\nendif\n'
                          'teach %s\nend\n' % (key, key, key))
        trig = [(t.split()[0], int(re.search(r"(\d+)", t).group(1)))
                for _, t, _ in self.ops(b) if t.startswith(("SET_TRIGGER", "IF"))]
        self.assertEqual([t for t, _ in trig], ["IF", "IF", "SET_TRIGGER"])
        self.assertTrue(all(i >= self.BAND for _, i in trig), trig)
        self.assertEqual(trig[0][1], trig[1][1])          # one test entry for both polarities
        self.assertNotEqual(trig[0][1], trig[2][1])       # teach is its own entry

    def test_teach_unknown_key(self):
        """A key no pack holds refuses the folder at load (stage 4), as an unknown `give item` key does."""
        for line in ("teach x:move/nope", "if knows x:move/nope\nendif"):
            with self.subTest(line):
                with tempfile.TemporaryDirectory() as tmp:
                    packs = self.packs(tmp, {"x": {"a": "section talk 5\n%s\nend\n" % line}})
                    code, out, _ = run(CHECK, "check", packs)
                self.assertEqual((code, out), (1, ["x/maps/a/script.txt: unknown key 'x:move/nope'"]))

    def test_knows_needs_key(self):
        for text, expect in (("section talk 5\nif knows\nendif\nend\n", "2: expected `if [not] knows <move key>`"),
                             ("section talk 5\nif not knows\nendif\nend\n", "2: expected `if [not] knows <move key>`"),
                             ("section talk 5\nteach\nend\n", "2: expected `teach <move key>`"),
                             ("section talk 5\nteach gate\nend\n", "2: expected `teach <move key>`"),
                             ("section talk 5\nif knows x:item/a\nendif\nend\n", "2: expected `if [not] knows <move key>`")):
            with self.subTest(text):
                code, out, _ = self.compile(text)
                self.assertEqual((code, out), (1, ["script.txt:" + expect]))

    def test_stock_trigger(self):
        b = self.bytes_of('section talk 5\nset trigger 627\nclear trigger 628\nif not trigger 629\nsay "A"\nendif\nend\n')
        self.assertIn(bytes.fromhex("1c00 7302 1d00 7402 1900 0100 7502 1800"), b)
        code, out, _ = self.compile('section talk 5\nset trigger 800\nend\n')
        self.assertEqual((code, out), (1, ["script.txt:2: a stock trigger is 0 to 799"]))

    def test_errors_name_the_line(self):
        for what, text, expect in (
                ("bad name", "section talk 5\nset flag Gate\nend\n",
                 "2: a flag or variable name is 1 to 24 of a-z, 0-9 and _"),
                ("bad compare", "section talk 5\nif var c => 3\nendif\nend\n",
                 "2: expected `if var <name> <op> <whole number>`, <op> one of == != < <= > >="),
                ("bad number", "section talk 5\nset var c 2147483648\nend\n",
                 "2: expected `set var <name> <whole number>` (a 32-bit whole number)"),
                ("else alone", "section talk 5\nelse\nend\n", "2: `else` has no `if`"),
                ("endif alone", "section talk 5\nendif\nend\n", "2: `endif` has no `if`"),
                ("two elses", 'section talk 5\nif flag a\nelse\nelse\nendif\nend\n',
                 "4: the `if` at line 2 already has an `else`"),
                ("nine deep", "section talk 5\n" + "if flag a\n" * 9 + "endif\n" * 9 + "end\n",
                 "10: ifs nest at most 8 deep")):
            with self.subTest(what):
                code, out, _ = self.compile(text)
                self.assertEqual((code, out), (1, ["script.txt:" + expect]))
        self.bytes_of("section talk 5\n" + "if flag a\n" * 8 + "endif\n" * 8 + "end\n")

    def test_unclosed_if(self):
        code, out, _ = self.compile('section talk 5\nsay "A"\nif flag gate\nsay "B"\nend\n')
        self.assertEqual((code, out), (1, ["script.txt:3: this `if` has no `endif`"]))

    def test_reward_inside_an_if(self):
        """A reward ends every path of its branch: the `else` and `endif` after it are fine, and the `end` after
        `endif` ends the other path."""
        b = self.bytes_of('section talk 5\nif flag a\nreward flag 630 items stock:item/hp_chip 1 money 10\n'
                          'else\nsay "B"\nendif\nend\n')
        self.assertEqual(b[-2:], b"\xfe\x00")

    def test_name_clash(self):
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, {"x": {"a": 'section talk 5\nset flag x\nset var x 1\nend\n'}})
            code, out, _ = run(CHECK, "check", packs)
        self.assertEqual((code, out), (1, ['x/maps/a/script.txt: line 3: "x" is a variable here and a flag at '
                                           'maps/a/script.txt line 2']))
        with tempfile.TemporaryDirectory() as tmp:  # an item's set_var name is a variable too
            packs = self.packs(tmp, {"x": {"a": 'section talk 5\nif flag x\nendif\nend\n'}}, {"x": ["x"]})
            code, out, _ = run(CHECK, "check", packs)
        self.assertEqual((code, out), (1, ['x/maps/a/script.txt: line 2: "x" is a flag here and a variable at '
                                           'items/i0/item.toml effect[0]']))

    def test_storage_caps(self):
        """Variables only count toward the 32 a pack and 128 in all (flags have their own bits: FlagBits)."""
        names = lambda pre, n: "section talk 5\n" + "".join("set var %s%d 1\n" % (pre, i) for i in range(n)) + "end\n"
        with tempfile.TemporaryDirectory() as tmp:  # 32 in the script and one item: 33
            packs = self.packs(tmp, {"x": {"a": names("v", 32)}}, {"x": ["v31", "w"]})
            code, out, _ = run(CHECK, "check", packs)
        self.assertEqual((code, out), (1, ["x/maps: the pack's scripts and items use 33 variable names: a pack has at "
                                           "most 32, so its maps are refused"]))
        with tempfile.TemporaryDirectory() as tmp:  # 4 x 32 fill the 128; e's one name is the 129th
            packs = self.packs(tmp, dict({p: {"a": names(p, 32)} for p in "abcd"}, e={"a": names("e", 1)}))
            code, out, err = run(CHECK, "check", packs)
        self.assertEqual((code, out), (1, ["e/maps: every pack's items and the scripts loaded before it use 128 "
                                           "variable names, and its scripts' 1 more would make 129: at most 128 in "
                                           "all, so its maps are refused"]))
        self.assertIn("  d:map/a\n", err)
        with tempfile.TemporaryDirectory() as tmp:  # e loads last with items only: its row is counted before d's
            packs = self.packs(tmp, {p: {"a": names(p, 32)} for p in "abcd"}, {"e": ["e0"]})
            code, out, err = run(CHECK, "check", packs)
        self.assertEqual((code, out), (1, ["d/maps: every pack's items and the scripts loaded before it use 97 "
                                           "variable names, and its scripts' 32 more would make 129: at most 128 in "
                                           "all, so its maps are refused"]))
        self.assertIn("  c:map/a\n", err)
        self.assertIn("  e:item/i0\n", err)
        self.assertNotIn("  d:map/a\n", err)


class MapScriptOps(unittest.TestCase):
    """give/take item and money, `if item`/`if money`, and `choice` (docs/CONTENT.md, "Map scripts"): the bytes of
    docs/GAME.md 4.5-4.6, each IF form's own jump offset, the selection's jumps and cancel, and the refusals."""
    TABLE = "08 00 05 00 08 00 ff ff"   # one talk 5 section, its body at 8

    @classmethod
    def setUpClass(cls):
        table = read(os.path.join(ROOT, "content", "content_stock_names.inc")).split("STOCK_ITEMS[128] = {")[1]
        cls.MEAT = re.findall(r'^\s*"([^"]*)",?$', table.split("};")[0], re.M).index("Meat")

    def compile(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "script.txt"), "w", newline="\n") as f:
                f.write(text)
            return run(CHECK, "script", tmp)

    def bytes_of(self, text):
        code, out, err = self.compile(text)
        self.assertEqual(code, 0, out + [err])
        return bytes.fromhex(out[0])

    def fails(self, text, expect):
        code, out, _ = self.compile(text)
        self.assertEqual((code, out), (1, ["script.txt:" + expect]), text)

    @staticmethod
    def ops(b):
        return {p: (t, targets) for p, t, targets in MapScriptFlags.ops(b)}

    def test_give_take_bytes(self):
        m = "%02x" % self.MEAT
        b = self.bytes_of("section talk 5\ngive item stock:item/meat 3\ntake item stock:item/meat 99\n"
                          "give money 1500\ntake money 999999\nend\n")
        self.assertEqual(b.hex(" "), self.TABLE + " 28 00 %s 03 29 00 %s 63 2a 00 dc 05 00 00 2b 00 3f 42 0f 00 fe 00"
                         % (m, m))
        for line, expect in (("give item stock:item/meat 0", "an amount is 1 to 99 (the stack limit)"),
                             ("take item stock:item/meat 100", "an amount is 1 to 99 (the stack limit)"),
                             ("give money 0", "money is 1 to 999999 bits"),
                             ("take money 1000000", "money is 1 to 999999 bits"),
                             ("give item stock:item/nothing 1", "unknown item key stock:item/nothing"),
                             ("give meat 1", "expected `give item <key> <1-99>` or `give money <1-999999>`"),
                             ("take item stock:item/meat", "expected `take item <key> <1-99>` or `take money <1-999999>`")):
            with self.subTest(line):
                self.fails("section talk 5\n%s\nend\n" % line, "2: " + expect)

    def test_if_item_offset(self):
        """The item form is 14 B with its jump at +10, the money form 16 B with its jump at +12 (the trigger form's is
        +8): each lands on the `else` branch's box."""
        for test, head, size in (("item stock:item/meat >= 3", "19 00 24 00 %02x 02 03 00 18 00" % self.MEAT, 14),
                                 ("money < 500", "19 00 25 00 00 05 f4 01 00 00 18 00", 16)):
            with self.subTest(test):
                b = self.bytes_of('section talk 5\nif %s\nsay "A"\nelse\nsay "B"\nendif\nend\n' % test)
                ops = self.ops(b)
                at = 8
                self.assertTrue(ops[at][0].startswith("IF "), ops)
                self.assertEqual(b[at:at + size - 4].hex(" "), head)
                self.assertEqual(b[at + size - 2:at + size], b"\x19\x00")
                to = struct.unpack_from("<H", b, at + size - 4)[0]
                self.assertEqual(ops[at][1], [to])
                self.assertEqual(ops[at + size][0], "SET_DIALOG_OWNER 5")              # the "A" box follows the IF
                self.assertEqual(b[to:to + 6], bytes.fromhex("1b05 1a00 8261"))         # the jump: the "B" box
                self.assertTrue(ops[to - 4][0].startswith("JUMP_TO"))                   # after "A"'s jump past endif

    def test_ops_map(self):
        for op, code in (("==", 0), ("!=", 1), ("<", 5), ("<=", 3), (">", 4), (">=", 2)):
            with self.subTest(op):
                b = self.bytes_of("section talk 5\nif money %s 7\nendif\nif item stock:item/meat %s 7\nendif\nend\n"
                                  % (op, op))
                self.assertEqual((b[8 + 5], b[8 + 16 + 5]), (code, code))

    CHOICE = ('section talk 5\nchoice "One" "Two" "Three"\ncase 1\nsay "A"\ncase 2\nsay "B"\ncase 3\nsay "C"\n'
              'endchoice\nend\n')

    def test_choice_jumps(self):
        """Each row lands on its case's body, Triangle's code (after `12 00`) jumps to the last case, and every case
        ends with a jump past `endchoice`, so nothing falls through."""
        b = self.bytes_of(self.CHOICE)
        ops = self.ops(b)
        self.assertEqual(ops[8][0], "SET_DIALOG_OWNER 253")
        sel, rows = ops[10]
        self.assertRegex(sel, r'^SET_SELECTION ->\w+ ->\w+ ->\w+ cancel ->\w+ "One/Two/Three"$')
        cancel = int(re.search(r"cancel ->(\w+)", sel).group(1), 16)
        self.assertEqual(b[cancel - 2:cancel], b"\x12\x00")
        self.assertEqual(ops[cancel], ("JUMP_TO ->%04x" % rows[2], [rows[2]]))
        end = len(b) - 2
        self.assertEqual(ops[end][0], "END_SECTION")
        for to, letter in zip(rows, "ABC"):
            self.assertEqual(b[to:to + 6], bytes.fromhex("1b05 1a00") + E_wide(letter))
            jump = to + 10                                                       # past the one-line box
            self.assertEqual(ops[jump], ("JUMP_TO ->%04x" % end, [end]), letter)
        self.assertEqual(rows, [cancel + 4, cancel + 18, cancel + 32])          # the cases in order, back to back

    def test_choice_owner(self):
        """`1B FD` (the tamer) before every selection; the box after it is the section's own again."""
        b = self.bytes_of('section talk 5\nsay "Hi"\nchoice "Yes" "No"\ncase 1\ncase 2\nendchoice\nsay "Z"\nend\n'
                          'section arrival\nchoice "Yes" "No"\ncase 1\ncase 2\nendchoice\nsay "Z"\nend\n')
        sels = [p for p in range(len(b) - 1) if b[p] == 0x10 and b[p + 1] == 2 and b[p - 2:p] == b"\x1b\xfd"]
        self.assertEqual(len(sels), 2)
        z = E_wide("Z")
        self.assertIn(b"\x1b\x05\x1a\x00" + z, b)
        self.assertIn(b"\x1b\xff\x1a\x00" + z, b)

    def test_choice_limits(self):
        ok = 'section talk 5\nchoice "A" "B"\ncase 1\ncase 2\nendchoice\nend\n'
        self.bytes_of(ok)
        self.bytes_of("section talk 5\n" + "if flag a\n" * 7 + 'choice "A" "B"\ncase 1\ncase 2\nendchoice\n'
                      + "endif\n" * 7 + "end\n")
        for what, text, expect in (
                ("1 row", 'section talk 5\nchoice "A"\ncase 1\nendchoice\nend\n',
                 '2: a choice has 2 or 3 rows (this one has 1)'),
                ("4 rows", 'section talk 5\nchoice "A" "B" "C" "D"\nend\n', '2: a choice has 2 or 3 rows (this one has 4)'),
                ("row rules", 'section talk 5\nchoice "A" "%s"\nend\n' % ("b" * 29),
                 "2: a line is at most 28 characters (this one has 29)"),
                ("missing case", 'section talk 5\nchoice "A" "B" "C"\ncase 1\ncase 2\nendchoice\nend\n',
                 "5: the choice at line 2 has 3 rows: `case 3` is missing"),
                ("out of order", 'section talk 5\nchoice "A" "B"\ncase 2\ncase 1\nendchoice\nend\n',
                 "3: `case 2` is out of order: the next is `case 1`"),
                ("past the rows", 'section talk 5\nchoice "A" "B"\ncase 1\ncase 2\ncase 3\nendchoice\nend\n',
                 "5: the choice at line 2 has 2 rows: there is no `case 3`"),
                ("before case 1", 'section talk 5\nchoice "A" "B"\nsay "x"\ncase 1\ncase 2\nendchoice\nend\n',
                 "3: after `choice` comes `case 1`"),
                ("case alone", "section talk 5\ncase 1\nend\n", "2: `case` has no `choice`"),
                ("endchoice alone", "section talk 5\nendchoice\nend\n", "2: `endchoice` has no `choice`"),
                ("case in an if", 'section talk 5\nchoice "A" "B"\ncase 1\nif flag a\ncase 2\n',
                 "5: the `if` at line 4 has no `endif` before this `case`"),
                ("endif in a choice", 'section talk 5\nchoice "A" "B"\ncase 1\nendif\n', "4: `endif` has no `if`"),
                ("no endchoice", 'section talk 5\nchoice "A" "B"\ncase 1\ncase 2\nend\n',
                 "2: this `choice` has no `endchoice`"),
                ("nine deep", "section talk 5\n" + "if flag a\n" * 8 + 'choice "A" "B"\n',
                 "10: a choice counts as an if: ifs nest at most 8 deep")):
            with self.subTest(what):
                self.fails(text, expect)

    def test_choice_case_may_end_in_a_reward(self):
        """A reward ends its case's paths: the next `case` and `endchoice` may follow it."""
        b = self.bytes_of('section talk 5\nchoice "A" "B"\ncase 1\nreward flag 630 items stock:item/meat 1\ncase 2\n'
                          'say "B"\nendchoice\nend\n')
        self.assertEqual(b[-2:], b"\xfe\x00")

    def test_unbound_item_test(self):
        """An unbound pack item counts 0 at compile time: only the branch that holds is emitted, and a give or take
        of it is skipped with its line (none for one inside a branch not emitted)."""
        if not os.path.isfile(CHECK_TEST):
            raise AssertionError("%s is not built" % CHECK_TEST)
        script = ('section talk 5\nif item x:item/gone == 0\nsay "A"\nelse\nsay "B"\nendif\n'
                  'if item x:item/gone >= 1\nsay "C"\ngive item x:item/gone 1\nelse\nsay "D"\nendif\n'
                  'give item x:item/gone 1\ntake item x:item/gone 2\nend\n')
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "script.txt"), "w", newline="\n") as f:
                f.write(script)
            code, out, err = run(CHECK_TEST, "script-unbound", tmp, "x:item/gone")
        self.assertEqual((code, out), (0, [
            self.TABLE + " 1b 05 1a 00 82 60 0d 00 00 00 1b 05 1a 00 82 63 0d 00 00 00 fe 00",   # "A", "D", END
            "skip script.txt:13: give item x:item/gone: it cannot be bound now, so this gives nothing",
            "skip script.txt:14: take item x:item/gone: it cannot be bound now, so this takes nothing"]), err)

    def test_the_committed_ops_screen_compiles(self):
        code, out, _ = run(CHECK, "script", os.path.join(ROOT, "packs", "dw.test", "maps", "ops"))
        self.assertEqual(code, 0, out)


class MapScriptMusic(unittest.TestCase):
    """`music <font 0-33> [variant <0-10>]` (docs/CONTENT.md, "Map scripts"): pstat 0xF5, SET_BGM, then CALL_ROUTINE
    0x24 (readMapTFS), because the font load overwrites the resident TFS (docs/GAME.md 11.1). Font 0 is `5D FF`."""
    compile, bytes_of, fails, TABLE = MapScriptOps.compile, MapScriptOps.bytes_of, MapScriptOps.fails, MapScriptOps.TABLE

    def test_music_bytes(self):
        for line, body in (("music 12 variant 1", "1e 00 f5 01 5d 0c 64 24"),
                           ("music 12", "1e 00 f5 00 5d 0c 64 24"),
                           ("music 33 variant 10", "1e 00 f5 0a 5d 21 64 24"),
                           ("music 0", "5d ff")):
            with self.subTest(line):
                self.assertEqual(self.bytes_of("section talk 5\n%s\nend\n" % line).hex(" "),
                                 self.TABLE + " " + body + " fe 00")
        usage = "expected `music <font 0-33> [variant <0-10>]`"
        for line, expect in (("music 34", "a music font is 0 to 33 (0 stops the music)"),
                             ("music 12 variant 11", "a music variant is 0 to 10"),
                             ("music 0 variant 1", "`music 0` stops the music: it takes no variant"),
                             ("music", usage), ("music 12 1", usage), ('music "12"', usage)):
            with self.subTest(line):
                self.fails("section talk 5\n%s\nend\n" % line, "2: " + expect)


def E_wide(text):
    """`text` as the compiler's fullwidth glyphs (newmap_engine.dialog_text)."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import newmap_engine as E
    return E.dialog_text([text])


class FlagBits(unittest.TestCase):
    """Pack flags in the arena's FLAG_BITS (Part 8 Phase C Task 1): one bit per flag name, 4,096 across all packs, given
    in the call table's order (load order, then folder, then line); content_check_test flag-bits prints them as
    "<pack> <name> <bit>". Variables keep their rows and the 32 / 128 caps."""
    packs = staticmethod(MapScriptFlags.packs)

    @staticmethod
    def script(stmt, pre, n, start=0):
        return "section talk 5\n" + "".join("%s %s%d%s\n" % (stmt, pre, i, " 1" if stmt == "set var" else "")
                                              for i in range(start, start + n)) + "end\n"

    def test_caps(self):
        with tempfile.TemporaryDirectory() as tmp:  # 40 flags and 32 variables: the flags take no row
            packs = self.packs(tmp, {"x": {"a": self.script("set flag", "f", 40), "b": self.script("set var", "v", 32)}})
            code, out, err = run(CHECK, "check", packs)
        self.assertEqual((code, out), (0, []), err)
        with tempfile.TemporaryDirectory() as tmp:  # 33 variables beside the flags: refused as before
            packs = self.packs(tmp, {"x": {"a": self.script("set flag", "f", 40), "b": self.script("set var", "v", 33)}})
            code, out, _ = run(CHECK, "check", packs)
        self.assertEqual((code, out), (1, ["x/maps: the pack's scripts and items use 33 variable names: a pack has at "
                                           "most 32, so its maps are refused"]))
        with tempfile.TemporaryDirectory() as tmp:  # a's 4,096 fill the bits; b's one flag is the 4,097th
            packs = self.packs(tmp, {"a": {"m": self.script("set flag", "f", 2048),
                                           "n": self.script("set flag", "f", 2048, 2048)},
                                     "b": {"m": self.script("set flag", "g", 1)}})
            code, out, err = run(CHECK, "check", packs)
        self.assertEqual((code, out), (1, ["b/maps: the scripts loaded before it use 4096 flag names, and its scripts' "
                                           "1 more would make 4097: at most 4096 in all, so its maps are refused"]))
        self.assertIn("  a:map/n\n", err)
        self.assertNotIn("  b:map/m\n", err)

    def bits(self, packs):
        code, out, err = run(CHECK_TEST, "flag-bits", packs)
        self.assertEqual(code, 0, out + [err])
        return out

    def test_bits_stable(self):
        """The same packs give the same bits, and a pack later in load order adds its own after them (as
        MapScriptFlags.test_ids_are_stable for the call ids); variables and tests take no bit."""
        script = 'section talk 5\nset var coins 2\nset flag gate\nif flag other\nendif\nif var coins >= 3\nendif\nend\n'
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, {"a": {"m": 'section talk 6\nset flag first\nend\n', "n": script}})
            one, two = self.bits(packs), self.bits(packs)
            self.packs(tmp, {"z": {"m": 'section talk 5\nset flag zed\nadd var coins 1\nset flag gate\nend\n'}})
            three = self.bits(packs)
        self.assertEqual(one, two)
        self.assertEqual(one, ["a first 0", "a gate 1", "a other 2"])
        self.assertEqual(three, one + ["z zed 3", "z gate 4"])   # z's gate is its own flag, not a's

    def record_flags(self, entries):
        """content_check_test record-flags over packs a (flags first and gate, a variable coins) and a record."""
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, {"a": {"m": 'section talk 6\nset flag first\nset flag gate\nset var coins 1\n'
                                                'end\n'}})
            rec = os.path.join(tmp, "card1.content.toml")
            with open(rec, "w", encoding="utf-8", newline="\n") as f:
                f.write(record_text(entries))
            code, out, err = run(CHECK_TEST, "record-flags", packs, rec)
        self.assertEqual(code, 0, out + [err])
        return out

    def test_record_flags(self):
        """A format 7 entry: each name to its bit; a name that is no longer one of its loaded pack's flags is dropped
        (never a variable row); a pack not loaded is left for the next save to carry, as written."""
        e = dict(slot=2, checksum=1, payload=2, packs=["a 1.0.0"], vars=["a coins 3"],
                 flags=["a gate renamed first", "dw.gone x y"])
        self.assertEqual(self.record_flags([e]), ["slot 2", "set 1", "set 0", "dropped a renamed",
                                                  "unloaded dw.gone x y", "var a coins 3"])

    def test_refused_maps_keep_their_flags(self):
        """A pack with a map refused at load (here a script that no longer compiles) may have flags its table lacks:
        those names are kept for the next save to carry, never dropped; its names the table has are set."""
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, {"a": {"m": 'section talk 6\nset flag first\nset flag gate\nend\n',
                                           "n": 'section talk 5\nset flag chest\nbogus\nend\n'}})
            rec = os.path.join(tmp, "card1.content.toml")
            with open(rec, "w", encoding="utf-8", newline="\n") as f:
                f.write(record_text([dict(slot=0, checksum=1, payload=2, packs=["a 1.0.0"], flags=["a gate chest"])]))
            code, out, err = run(CHECK_TEST, "record-flags", packs, rec)
        self.assertEqual((code, out), (0, ["slot 0", "set 1", "kept a chest"]), err)

    def test_phase_b_vars_line(self):
        """A card from before format 7 (Phase B) kept a set flag as a vars line holding 1: it goes to the bit, a line
        holding 0 sets nothing, and the real variable stays a variable."""
        e = dict(slot=0, checksum=1, payload=2, packs=["a 1.0.0"], vars=["a gate 1", "a first 0", "a coins 3"],
                 map="a:map/m - 0 0 0")
        self.assertIn("format = 6\n", record_text([e]))
        self.assertEqual(self.record_flags([e]), ["slot 0", "set 1", "var a coins 3"])


class MapChests(unittest.TestCase):
    """Chests by key (docs/CONTENT.md, "Chests and pickups"): [[chest]] in map.toml, each a SPAWN_CHEST (75 item x y z
    rot trigger, docs/GAME.md 4.6) at the start of the arrival (one is made for a script with none), its flag a pack
    flag (`<folder>_<name>` when none is named), and the load-time placement rules. screen.map is tiny_map (all floor)
    with the cells a case needs set, or one record added."""
    BAND = 0x8000
    SCRIPT = 'section arrival\nsay "Hi"\nend\n'

    @staticmethod
    def chest(name, item, x, z, facing=0, flag=None):
        return ('\n[[chest]]\nname = "%s"\nitem = "%s"\nx = %d\nz = %d\nfacing = %d\n' % (name, item, x, z, facing)
                + ('flag = "%s"\n' % flag if flag else ""))

    @staticmethod
    def at(tx, tz):
        """x, z of cell (tx, tz)'s centre (docs/GAME.md 3.10)."""
        return (tx - 50) * 100 + 50, (50 - tz) * 100 - 50

    @staticmethod
    def stock_id(name):
        table = read(os.path.join(ROOT, "content", "content_stock_names.inc")).split("STOCK_ITEMS[128] = {")[1]
        return re.findall(r'^\s*"([^"]*)",?$', table.split("};")[0], re.M).index(name)

    @staticmethod
    def screen(cells=None, record=None):
        """tiny_map with collision bytes {(x, z): value}, and with record=(x, z) one map-Digimon record standing there."""
        b = bytearray(tiny_map())
        if record:
            col = len(b) - 10000
            rec = bytearray(84)
            struct.pack_into("<hhhh", rec, 0, 0, 12, record[0], 0)
            struct.pack_into("<h", rec, 8, record[1])
            b[col - 2:col] = struct.pack("<h", 1) + bytes(rec)   # the count after the 120 B of warps, then the record
            words = struct.unpack_from("<I", b)[0] // 4
            struct.pack_into("<I", b, 4 * (words - 1), col + 84)
        col = len(b) - 10000
        for (x, z), v in (cells or {}).items():
            b[col + x + z * 100] = v
        return bytes(b)

    def packs(self, tmp, chests, script=None, folder="c", map_bytes=None):
        root = os.path.join(tmp, "packs")
        d = os.path.join(root, "x", "maps", folder)
        os.makedirs(d)
        with open(os.path.join(root, "x", "pack.toml"), "w", newline="\n") as f:
            f.write(pack_toml("x"))
        for n, b in {"map.toml": (Maps.GOOD + chests).encode(), "script.txt": (script or self.SCRIPT).encode(),
                     "screen.map": map_bytes or tiny_map(), "screen.tfs": tiny_tfs()}.items():
            with open(os.path.join(d, n), "wb") as f:
                f.write(b)
        return root

    def compiled(self, chests, script=None, folder="c"):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.packs(tmp, chests, script, folder)
            code, out, err = run(CHECK, "script", os.path.join(root, "x", "maps", folder), "--packs", root)
        self.assertEqual(code, 0, out + [err])
        return bytes.fromhex(out[0])

    def refused(self, chests, script=None, folder="c", map_bytes=None):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run(CHECK, "check", self.packs(tmp, chests, script, folder, map_bytes))
        self.assertEqual(code, 1, out)
        return out

    def plain(self, text):
        """text compiled with no map.toml: no chests."""
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "script.txt"), "w", newline="\n") as f:
                f.write(text)
            code, out, err = run(CHECK, "script", tmp)
        self.assertEqual(code, 0, out + [err])
        return bytes.fromhex(out[0])

    def test_chest_bytes(self):
        meat = self.stock_id("Meat")
        b = self.compiled(self.chest("meat", "stock:item/meat", 350, -850, 1024, "c1"))
        first = struct.unpack_from("<H", b)[0]
        self.assertEqual(struct.unpack_from("<HH", b, 2), (0xFE, first))         # the arrival is the first section
        op = b[first:first + 12]
        flag = struct.unpack_from("<H", op, 10)[0]
        self.assertGreaterEqual(flag, self.BAND)
        self.assertEqual(op, bytes([0x75, meat, 0x5E, 0x01, 0x00, 0x00, 0xAE, 0xFC, 0x00, 0x04]) + struct.pack("<H", flag))
        self.assertEqual(b[first + 12:], self.plain(self.SCRIPT)[first:])          # then the script's own arrival
        # a script with no arrival gets one: the chest, then END
        b = self.compiled(self.chest("meat", "stock:item/meat", 350, -850, 1024, "c1"), 'section talk 5\nsay "Hi"\nend\n')
        self.assertEqual(struct.unpack_from("<HHHHHH", b), (12, 0xFE, 12, 5, 26, 0xFFFF))
        self.assertEqual(b[12:26], op + b"\xfe\x00")

    def test_auto_flag(self):
        if not os.path.isfile(CHECK_TEST):
            raise AssertionError("%s is not built" % CHECK_TEST)
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run(CHECK_TEST, "flag-bits", self.packs(tmp, self.chest("gem", "stock:item/meat", 50, -50),
                                                                     folder="chests"))
        self.assertEqual((code, out), (0, ["x chests_gem 0"]), err)
        long = "a" * 21                                                             # 21 + "_gem" is 25: one past 24
        self.assertEqual(self.refused(self.chest("gem", "stock:item/meat", 50, -50), folder=long),
                         ["x/maps/%s/map.toml:chest[0].flag: '%s_gem' (<folder>_<name>: map.toml names no flag) is not "
                          "a flag name: 1 to 24 of a-z, 0-9 and _" % (long, long)])

    def test_limits(self):
        meat = "stock:item/meat"
        nine = "".join(self.chest("c%d" % i, meat, *self.at(10 + 9 * i, 20)) for i in range(9))
        self.assertEqual(self.refused(nine), ["x/maps/c/map.toml:chest: at most 8 entries (has 9)"])   # NUM_CHESTS
        W = "x/maps/c/map.toml:chest[0]"
        cases = [
            ("facing 512", self.chest("a", meat, *self.at(50, 50), 512), None,
             W + ".facing: 512 is not 0, 1024, 2048 or 3072: the side it opens from would be inside its own walls"),
            ("a wall cell", self.chest("a", meat, *self.at(50, 50)), self.screen({(49, 49): 0x80}),
             W + ": its walls would cover cell [49, 49], which is not floor (collision 128)"),
            ("the arrival", self.chest("a", meat, -150, -3450), None,   # the arrival stands at (-100, -3500): cell [48, 85]
             W + ": its walls cover arrival[0]'s spawn (cell [48, 85])"),
            ("a warp cell", self.chest("a", meat, *self.at(60, 60)), self.screen({(61, 61): 110, (58, 58): 0x80}),
             W + ": its walls cover warp cell [61, 61]"),
            ("a record", self.chest("a", meat, *self.at(50, 50)), self.screen({(48, 48): 0x80}, record=self.at(49, 51)),
             W + ": its walls cover record 0's place (cell [49, 51])"),
            ("the opening cell", self.chest("a", meat, *self.at(50, 50)), self.screen({(50, 54): 0x80}),
             W + ": the cell it opens from, [50, 54], is not floor (collision 128)"),
            ("another chest's opening cell", self.chest("a", meat, *self.at(50, 50)) + self.chest("b", meat, *self.at(50, 55)),
             None, "x/maps/c/map.toml:chest[1]: its walls cover chest[0]'s opening cell [50, 54]"),
            ("another chest's walls", self.chest("a", meat, *self.at(50, 50)) + self.chest("b", meat, *self.at(53, 50)),
             None, "x/maps/c/map.toml:chest[1]: its walls cover chest[0]'s walls (cell [51, 48])"),
        ]
        for label, chests, map_bytes, want in cases:
            self.assertEqual(self.refused(chests, map_bytes=map_bytes), [want], label)
        # the same chest on clear floor loads
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run(CHECK, "check", self.packs(tmp, self.chest("a", meat, *self.at(50, 50))))
        self.assertEqual((code, out), (0, []), err)

    def test_flag_shared(self):
        b = self.compiled(self.chest("meat", "stock:item/meat", 50, -50, 0, "c1"),
                          'section arrival\nend\nsection talk 5\nif flag c1\nsay "A"\nendif\nend\n')
        flag = struct.unpack_from("<H", b, struct.unpack_from("<H", b)[0] + 10)[0]
        texts = [t for _, t, _ in MapScriptFlags.ops(b)]
        self.assertTrue(any(t.startswith("IF trigger %d set " % flag) for t in texts), texts)
        self.assertEqual(self.refused(self.chest("meat", "stock:item/meat", 50, -50, 0, "talks"),
                                      'section arrival\nend\nsection talk 5\nadd var talks 1\nend\n'),
                         ['x/maps/c/map.toml:chest[0].flag: "talks" is a flag here and a variable at '
                          'maps/c/script.txt line 4'])

    def test_opened_chest_binds_nothing(self):
        """At serve time (content_check_test's script-unbound with --packs: `set:<flag>` a flag set now) an opened
        chest carries stock item 0 and its item is never asked for: the item named unbound gives no skip line. With the
        flag clear the same unbound item is not placed, said with the chest's name."""
        if not os.path.isfile(CHECK_TEST):
            raise AssertionError("%s is not built" % CHECK_TEST)
        with tempfile.TemporaryDirectory() as tmp:
            root = self.packs(tmp, self.chest("meat", "stock:item/meat", 350, -850, 1024, "c1"))
            folder = os.path.join(root, "x", "maps", "c")
            code, out, err = run(CHECK_TEST, "script-unbound", folder, "--packs", root, "stock:item/meat", "set:c1")
            self.assertEqual(code, 0, out + [err])
            b = bytes.fromhex(out[0])
            self.assertEqual(b[8:18], bytes([0x75, 0, 0x5E, 0x01, 0, 0, 0xAE, 0xFC, 0, 0x04]))
            self.assertGreaterEqual(struct.unpack_from("<H", b, 18)[0], self.BAND)
            self.assertEqual(out[1:], [])
            code, out, err = run(CHECK_TEST, "script-unbound", folder, "--packs", root, "stock:item/meat")
            self.assertEqual((code, out[1:]), (0, ["skip map.toml: chest meat: stock:item/meat has no value now, so this "
                                                   "chest is not placed"]), err)
            self.assertEqual(bytes.fromhex(out[0]), self.plain(self.SCRIPT))

    def test_the_committed_chests_screen_compiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = committed_packs(tmp)
            code, out, err = run(CHECK, "script", os.path.join(root, "dw.test", "maps", "chests"), "--packs", root)
        self.assertEqual(code, 0, out + [err])
        b = bytes.fromhex(out[0])
        first = struct.unpack_from("<H", b)[0]
        self.assertEqual((b[first], b[first + 12]), (0x75, 0x75))                  # two chests open the arrival
        self.assertEqual((b[first + 24], b[first + 36], b[first + 42]), (0x19, 0x74, 0x74))  # then the pickups: once, not


class MapPickups(unittest.TestCase):
    """Pickups by key (docs/CONTENT.md, "Chests and pickups"): [[pickup]] in map.toml, each a SPAWN_ITEM (74 item cx cy,
    cells by the inverse of spawnItem's placement, docs/GAME.md 4.6) in the arrival after the chests: under `if not
    flag` when `once` (the default; its flag `<folder>_<name>` when none is named), and under STORE_RANDOM into pstat 90
    and an IF pstat 90 <= chance - 1 when chance < 100. MapChests' packs: tiny_map, all floor."""
    BAND = 0x8000
    SCRIPT = MapChests.SCRIPT
    packs, compiled, refused, plain = MapChests.packs, MapChests.compiled, MapChests.refused, MapChests.plain
    chest, at, screen, stock_id = (staticmethod(MapChests.chest), staticmethod(MapChests.at),
                                   staticmethod(MapChests.screen), staticmethod(MapChests.stock_id))

    @staticmethod
    def pickup(name, item, x, z, **extra):
        return ('\n[[pickup]]\nname = "%s"\nitem = "%s"\nx = %d\nz = %d\n' % (name, item, x, z)
                + "".join("%s = %s\n" % (k, json.dumps(v)) for k, v in extra.items()))

    @staticmethod
    def arrival(b):
        """The arrival's offset in a compiled script, from its section table."""
        p = 2
        while struct.unpack_from("<H", b, p)[0] != 0xFE:
            p += 4
        return struct.unpack_from("<H", b, p + 2)[0]

    def test_pickup_cells(self):
        meat = self.stock_id("Meat")
        op = bytes([0x74, meat, 0x25, 0x00, 0x2E, 0x00])                           # cells 37, 46
        for x, z in ((-1250, 350), (-1151, 449)):                                 # anywhere in the cell's 100 x 100
            b = self.compiled(self.pickup("p", "stock:item/meat", x, z, once=False))
            first = struct.unpack_from("<H", b)[0]
            self.assertEqual(b[first:first + 6], op, (x, z))
            self.assertEqual(b[first + 6:], self.plain(self.SCRIPT)[first:])
        b = self.compiled(self.pickup("p", "stock:item/meat", -1251, 349, once=False))   # past it: cells 36, 47
        self.assertEqual(b[8:14], bytes([0x74, meat, 0x24, 0x00, 0x2F, 0x00]))

    def test_once_wraps_in_flag(self):
        """After the chests, in an arrival that is not the first section: the IF on the pickup's flag (clear, else
        jump) jumps past the op, to an offset from the script's start."""
        meat = self.stock_id("Meat")
        script = 'section talk 5\nsay "A"\nend\nsection arrival\nsay "Hi"\nend\n'
        spawns = self.chest("box", "stock:item/meat", *self.at(50, 50), 0, "c1") + self.pickup("p", "stock:item/meat",
                                                                                                *self.at(60, 60))
        b = self.compiled(spawns, script)
        arr = self.arrival(b)
        self.assertEqual(b[arr], 0x75)
        chest_flag = struct.unpack_from("<H", b, arr + 10)[0]
        at = arr + 12
        flag = struct.unpack_from("<H", b, at + 4)[0]
        self.assertEqual(b[at:at + 18], bytes([0x19, 0, 0x01, 0]) + struct.pack("<H", flag) + bytes([0x18, 0])
                         + struct.pack("<H", at + 18) + bytes([0x19, 0, 0x74, meat, 60, 0, 60, 0]))
        self.assertTrue(flag >= self.BAND and flag != chest_flag, (flag, chest_flag))
        plain = self.plain(script)
        self.assertEqual(b[at + 18:], plain[self.arrival(plain):])
        if not os.path.isfile(CHECK_TEST):
            raise AssertionError("%s is not built" % CHECK_TEST)
        with tempfile.TemporaryDirectory() as tmp:  # the chest's flag, then the pickup's default <folder>_<name>
            code, out, err = run(CHECK_TEST, "flag-bits", self.packs(tmp, spawns, script))
        self.assertEqual((code, out), (0, ["x c1 0", "x c_p 1"]), err)

    def test_chance(self):
        meat = self.stock_id("Meat")
        b = self.compiled(self.pickup("p", "stock:item/meat", -1250, 350, once=False, chance=40))
        first = struct.unpack_from("<H", b)[0]
        self.assertEqual(b[first:first + 22], bytes([0x24, 0, 0x5A, 0x63, 0x19, 0, 0x0B, 0, 0x5A, 39, 0x18, 0])
                         + struct.pack("<H", first + 22) + bytes([0x19, 0, 0x74, meat, 0x25, 0, 0x2E, 0]))

    def test_limits(self):
        meat = "stock:item/meat"
        nine = "".join(self.pickup("p%d" % i, meat, *self.at(10 + 9 * i, 20)) for i in range(9))
        self.assertEqual(self.refused(nine), ["x/maps/c/map.toml:pickup: at most 8 entries (has 9)"])
        W = "x/maps/c/map.toml:pickup[0]"
        cases = [
            ("chance with once", self.pickup("p", meat, *self.at(60, 60), chance=40), None,
             W + ".chance: only with once = false: a once pickup stands until it is picked up"),
            ("chance 0", self.pickup("p", meat, *self.at(60, 60), once=False, chance=0), None,
             W + ".chance: 0 is out of range 1..100"),
            ("flag without once", self.pickup("p", meat, *self.at(60, 60), once=False, flag="f"), None,
             W + ".flag: only with once = true: a pickup with once = false sets no flag"),
            ("a wall cell", self.pickup("p", meat, *self.at(60, 60)), self.screen({(60, 60): 0x80}),
             W + ": its cell [60, 60] is not floor (collision 128)"),
            ("a chest's walls", self.chest("box", meat, *self.at(50, 50)) + self.pickup("p", meat, *self.at(49, 49)),
             None, "x/maps/c/map.toml:chest[0]: its walls cover pickup[0]'s place (cell [49, 49])"),
            ("the same cell", self.pickup("p", meat, *self.at(60, 60)) + self.pickup("q", meat, 1100, -1000), None,
             "x/maps/c/map.toml:pickup[1]: its cell [60, 60] is also pickup[0]'s"),
            ("a chest's flag", self.chest("p", meat, *self.at(50, 50)) + self.pickup("p", meat, *self.at(60, 60)), None,
             W + ".flag: flag 'c_p' is also chest[0]'s"),
            ("an unknown item", self.pickup("p", "x:item/nope", *self.at(60, 60), once=False), None,  # said once
             W + ".item: unknown key 'x:item/nope'"),
        ]
        for label, spawns, map_bytes, want in cases:
            self.assertEqual(self.refused(spawns, map_bytes=map_bytes), [want], label)
        with tempfile.TemporaryDirectory() as tmp:  # clear floor loads
            code, out, err = run(CHECK, "check", self.packs(tmp, self.pickup("p", meat, *self.at(60, 60))
                                                            + self.pickup("q", meat, *self.at(61, 60), once=False,
                                                                          chance=5)))
        self.assertEqual((code, out), (0, []), err)

    def test_a_once_pickup_counts_at_load(self):
        """The load-time size check measures the largest script the game can serve: a once pickup is counted as placed
        (its flag may be clear), so a script it pushes past 0x4000 is refused at load, not served without it."""
        pickup = self.pickup("p", "stock:item/meat", *self.at(60, 60))
        box = 'say "%s" "%s" "%s"\n' % (("a" * 28,) * 3)
        text = lambda n, ks: "section arrival\n" + box * n + "".join('say "%s"\n' % ("a" * k) for k in ks) + "end\n"
        def size(n, ks, spawns=""):
            """The compiled size; past the cap, the size the refusal names."""
            with tempfile.TemporaryDirectory() as tmp:
                root = self.packs(tmp, spawns, text(n, ks))
                code, out, err = run(CHECK, "script", os.path.join(root, "x", "maps", "c"), "--packs", root)
            return len(bytes.fromhex(out[0])) if code == 0 else int(re.search(r"compiles to (\d+) bytes", out[0])[1])
        grows = size(0, [], pickup) - size(0, [])                                 # what the placed pickup adds
        n = (0x4000 - size(0, [])) // (size(1, []) - size(0, [])) - 1
        while size(n + 1, []) <= 0x4000:
            n += 1
        ks = []                                                                   # one-line says to just under the cap
        while 0x4000 - size(n, ks + [28]) >= grows:
            ks.append(28)
        ks.append(next(k for k in range(28, 0, -1) if size(n, ks + [k]) <= 0x4000))
        self.assertLess(0x4000 - grows, size(n, ks))                              # it fits, the pickup's bytes do not
        with tempfile.TemporaryDirectory() as tmp:  # without the pickup it loads
            code, out, err = run(CHECK, "check", self.packs(tmp, "", text(n, ks)))
        self.assertEqual((code, out), (0, []), err)
        out = self.refused(pickup, text(n, ks))
        self.assertEqual(len(out), 1, out)
        self.assertRegex(out[0], r"^x/maps/c/script\.txt: the script compiles to \d+ bytes: the game reads at most 16384")

    def test_picked_up_binds_nothing(self):
        """At serve time (script-unbound --packs): a once pickup whose flag is set compiles to nothing and its item is
        never asked for; with the flag clear an unbound item is not placed, said with the pickup's name."""
        if not os.path.isfile(CHECK_TEST):
            raise AssertionError("%s is not built" % CHECK_TEST)
        with tempfile.TemporaryDirectory() as tmp:
            root = self.packs(tmp, self.pickup("p", "stock:item/meat", *self.at(60, 60)))
            folder = os.path.join(root, "x", "maps", "c")
            for extra in (["set:c_p"], []):
                code, out, err = run(CHECK_TEST, "script-unbound", folder, "--packs", root, "stock:item/meat", *extra)
                self.assertEqual(code, 0, out + [err])
                self.assertEqual(bytes.fromhex(out[0]), self.plain(self.SCRIPT), extra)
                self.assertEqual(out[1:], [] if extra else ["skip map.toml: pickup p: stock:item/meat has no value now, "
                                                            "so this pickup is not placed"])


class MapShops(unittest.TestCase):
    """Shops on pack screens (docs/CONTENT.md, "Shops on pack screens"): [[shop]] in map.toml, and `shop <name>` in a talk
    section, which opens the stock buy shop (CALL_ROUTINE 8) with pstat 46 holding the shop's index + 1 and trigger 0x180
    set for the `found` gate; dw.content's shopFillBuyItemList wrap lists the shop's goods. MapChests' packs."""
    packs, compiled, refused = MapChests.packs, MapChests.compiled, MapChests.refused

    @staticmethod
    def shop(name, goods):
        """[[shop]] `name` with goods [(item, price or None)]."""
        return '\n[[shop]]\nname = "%s"\ngoods = [%s]\n' % (name, ", ".join(
            '{ item = "%s"%s }' % (k, "" if p is None else ", price = %d" % p) for k, p in goods))

    TWO = None

    def setUp(self):
        self.TWO = (self.shop("front", [("stock:item/meat", None)])
                    + self.shop("corner", [("stock:item/meat", 5), ("stock:item/sm_recovery", None)]))

    def test_shop_bytes(self):
        b = self.compiled(self.TWO, 'section talk 6\nshop corner\nend\n')
        self.assertEqual(b.hex(" "), "08 00 06 00 08 00 ff ff"
                         " 1b 06 1e 00 2e 02 1c 00 80 01 1d 00 03 00 1e 00 fe 06 64 08 1d 00 80 01 1e 00 2e 00 fe 00")

    def test_shop_refusals(self):
        talk = 'section talk 6\nshop corner\nend\n'
        meat = ("stock:item/meat", None)
        S = "x/maps/c/script.txt: line 2: "
        W = "x/maps/c/map.toml:shop"
        for label, shops, script, want in (
                ("the arrival", self.TWO, 'section arrival\nshop corner\nend\n',
                 S + "`shop` needs a talk section: the arrival has no one to speak"),
                ("an unknown shop", self.TWO, 'section talk 6\nshop back\nend\n',
                 S + "unknown shop back (a [[shop]] name of this screen)"),
                ("no name", self.TWO, 'section talk 6\nshop\nend\n', S + "expected `shop <name>`"),
                ("33 goods", self.shop("corner", [("stock:item/meat", n + 1) for n in range(33)]), talk,
                 W + "[0].goods: at most 32 entries (has 33)"),
                ("no goods", self.shop("corner", []), talk, W + "[0].goods: at least 1 entry"),
                ("5 shops", "".join(self.shop("s%d" % n, [meat]) for n in range(4)) + self.shop("corner", [meat]), talk,
                 W + ": at most 4 entries (has 5)"),
                ("price 0", self.shop("corner", [("stock:item/meat", 0)]), talk,
                 W + "[0].goods[0].price: 0 is out of range 1..999999"),
                ("an unknown good", self.shop("corner", [("x:item/nope", 9)]), talk,
                 W + "[0].goods[0].item: unknown key 'x:item/nope'"),
                ("a name twice", self.shop("corner", [meat]) + self.shop("corner", [meat]), talk,
                 W + "[1].name: 'corner' is also shop[0]'s name"),
                ("an item twice", self.shop("corner", [meat, ("stock:item/meat", 7)]), talk,
                 W + "[0].goods[1].item: 'stock:item/meat' is also goods[0]'s: one item has one price a shop")):
            with self.subTest(label):
                self.assertEqual(self.refused(shops, script), [want])
        with tempfile.TemporaryDirectory() as tmp:  # four shops of 32 goods load
            sys.path.insert(0, os.path.join(ROOT, "tools"))
            import stock_names
            goods = [("stock:item/%s" % n, None) for n in stock_names.keys("STOCK_ITEMS")[:32]]  # own prices: no warning
            code, out, err = run(CHECK, "check", self.packs(tmp, "".join(self.shop("s%d" % n, goods) for n in range(4)),
                                                            'section talk 6\nshop s3\nend\n'))
        self.assertEqual((code, out), (0, []), err)

    def test_shop_price_warning(self):
        # a price over 9999 loads with a warning, as an item's sold_at price does: the shop prints 4 digits
        for price, want in ((10000, ["warning: x/maps/c/map.toml:shop[0].goods[1].price: the shop prints 4 digits"]),
                            (9999, [])):
            with tempfile.TemporaryDirectory() as tmp:
                shops = self.shop("corner", [("stock:item/meat", None), ("stock:item/sm_recovery", price)])
                code, out, err = run(CHECK, "check", self.packs(tmp, shops, 'section talk 6\nshop corner\nend\n'))
            self.assertEqual((code, out), (0, want), err)

    def test_shop_price_below_half_warning(self):
        """A shop price below half the item's own price loads with a warning: the pack shop sells back at half the own
        price, so buying and selling would make bits. The own price is a pack item's (its overrides included) or the
        disc's stock row's; with no disc a stock good is not checked."""
        W = "warning: x/maps/c/map.toml:shop[0].goods[0].price: "
        talk = 'section talk 6\nshop corner\nend\n'
        cases = [("x:item/gem", 99, [W + "99 is below half the item's own price (200): selling it back pays 100"]),
                 ("x:item/gem", 100, [])]
        if os.path.isfile(DISC):  # meat's own price on the disc is 50
            cases += [("stock:item/meat", 24, [W + "24 is below half the item's own price (50): selling it back pays 25"]),
                      ("stock:item/meat", 25, [])]
        for item, price, want in cases:
            with tempfile.TemporaryDirectory() as tmp:
                root = self.packs(tmp, self.shop("corner", [(item, price)]), talk)
                d = os.path.join(root, "x", "items", "gem")
                os.makedirs(d)
                with open(os.path.join(d, "item.toml"), "w", newline="\n") as f:
                    f.write(Items.item(price="200"))
                with open(os.path.join(d, "icon.tim"), "wb") as f:
                    f.write(icon_tim())
                code, out, err = run(CHECK, "check", root)
            self.assertEqual((code, out), (0, want), (item, price, err))

    def test_the_committed_shop_screen_compiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = committed_packs(tmp)
            code, out, err = run(CHECK, "script", os.path.join(root, "dw.test", "maps", "shop"), "--packs", root)
        self.assertEqual(code, 0, out + [err])
        self.assertIn(bytes.fromhex("1e002e01 1c008001 1d000300"), bytes.fromhex(out[0]))


class MapCast(unittest.TestCase):
    """Characters by key on a pack screen (docs/CONTENT.md, "Characters and fights"): `[[character]]` in map.toml, the
    row's MAPHEAD section `content_check map-section <packs> <key>` prints (the screen bound to row 239, MAPHEAD offset
    0x65A8, a pack Digimon as ff), the load-time cast limits, and `fight`. The built files are the factory's AFAC2
    (records 0-3 Guardromon, script ids 5-8; record 4 Giromon, 9), read from its folder in the source tree, never copied
    under packs/."""
    AFAC = os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps.factory", "1.0.0", "factory-pack", "maps", "afac2")
    GUARDROMON, GIROMON = 92, 41

    @staticmethod
    def char(name, record, digimon, **extra):
        t = '\n[[character]]\nname = "%s"\nrecord = %d\ndigimon = "%s"\n' % (name, record, digimon)
        return t + "".join("%s = %s\n" % (k, json.dumps(v)) for k, v in extra.items())

    CAST = (char.__func__("guard_a", 0, "stock:digimon/guardromon")
            + char.__func__("guard_b", 1, "stock:digimon/guardromon", autotalk=2)
            + char.__func__("giro", 4, "stock:digimon/giromon", when="not trigger 627"))

    @classmethod
    def more_records(cls, n):
        """AFAC2's screen.map with its last record copied up to n records (the section tests need more than 5)."""
        b = bytearray(raw(os.path.join(cls.AFAC, "screen.map")))
        words = struct.unpack_from("<I", b)[0] // 4
        off = struct.unpack_from("<%dI" % words, b)
        count = struct.unpack_from("<h", b, off[-2] + 120)[0]
        at = off[-2] + 122
        for _ in range(count - 1):
            at += 84 + 6 * struct.unpack_from("<h", b, at + 0x42)[0]
        rec = bytes(b[at:off[-1]])
        b[off[-1]:off[-1]] = rec * (n - count)
        struct.pack_into("<h", b, off[-2] + 120, n)
        struct.pack_into("<I", b, 4 * (words - 1), off[-1] + len(rec) * (n - count))
        return bytes(b)

    def packs(self, tmp, cast, script="section arrival\nend\n", map_bytes=None):
        """Pack x with map c: the dw.test screen's map.toml plus `cast`, AFAC2's built pair (or `map_bytes`), `script`."""
        root = os.path.join(tmp, "packs")
        d = os.path.join(root, "x", "maps", "c")
        os.makedirs(d)
        with open(os.path.join(root, "x", "pack.toml"), "w", newline="\n") as f:
            f.write(pack_toml("x"))
        for n, b in {"map.toml": (Maps.GOOD + cast).encode(), "script.txt": script.encode(),
                     "screen.map": map_bytes or raw(os.path.join(self.AFAC, "screen.map")),
                     "screen.tfs": raw(os.path.join(self.AFAC, "screen.tfs"))}.items():
            with open(os.path.join(d, n), "wb") as f:
                f.write(b)
        return root

    def section(self, cast, map_bytes=None):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run(CHECK, "map-section", self.packs(tmp, cast, map_bytes=map_bytes), "x:map/c")
        self.assertEqual(code, 0, out + [err])
        return bytes.fromhex(out[0])

    def refused(self, cast, map_bytes=None):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run(CHECK, "check", self.packs(tmp, cast, map_bytes=map_bytes))
        self.assertEqual(code, 1, out)
        return out

    def test_section_bytes(self):
        """Factory row 241's shape: the base LOAD_DIGIMON per species and SET_DIGIMON per record (record 1 with autotalk
        2), then the IF on trigger 627 clear that jumps past Giromon's LOAD and SET to the section's END, at its
        absolute MAPHEAD offset (docs/GAME.md 4.5)."""
        G, R = self.GUARDROMON, self.GIROMON
        head = bytes([0xFB, 0, 241, 0, 239, 0, 0x1E, 0, 0xF5, 0, 0x5D, 0])
        base = bytes([0x46, G, 0x47, G, 0, 0, 0x47, G, 1, 2, 0x47, G, 2, 0, 0x47, G, 3, 0])
        inner = bytes([0x46, R, 0x47, R, 4, 0])
        end = 0x65A8 + len(head) + len(base) + 12 + len(inner)
        expect = lambda cond, t: (head + base + b"\x19\x00" + bytes([cond, 0]) + struct.pack("<H", t) + b"\x18\x00"
                                  + struct.pack("<H", end) + b"\x19\x00" + inner + b"\xfe\x00")
        self.assertEqual(self.section(self.CAST), expect(1, 627))
        # a pack flag: the call table holds it (the script names none, so it is the first id), tested set
        self.assertEqual(self.section(self.CAST.replace("not trigger 627", "flag open")), expect(0, 0x8000))
        # no [[character]]: every record as built, autotalk 0 (the Phase A section)
        self.assertEqual(self.section(""), head + bytes([0x46, G, 0x46, R]) +
                         b"".join(bytes([0x47, t, i, 0]) for i, t in enumerate([G] * 4 + [R])) + b"\xfe\x00")

    def test_limits(self):
        species = ["agumon", "guardromon", "giromon", "tankmon", "megadramon"]
        five = "".join(self.char("c%d" % i, i, "stock:digimon/" + s) for i, s in enumerate(species))
        out = self.refused(five)
        self.assertEqual(out, ["x/maps/c/map.toml:character: the cast has 5 species: at most 4 share a screen "
                               "(docs/GAME.md 5.5)"])
        nine = "".join(self.char("c%d" % i, i % 5, "stock:digimon/guardromon") for i in range(9))
        self.assertEqual(self.refused(nine), ["x/maps/c/map.toml:character: at most 8 entries (has 9)"])
        for what, cast, expect in (
                ("no such record", self.char("a", 5, "stock:digimon/guardromon"),
                 "character[0].record: screen.map has no record 5 (it has 5, 0-4)"),
                ("record twice", self.char("a", 1, "stock:digimon/guardromon") + self.char("b", 1, "stock:digimon/agumon"),
                 "character[1].record: record 1 is also character[0]'s"),
                ("name twice", self.char("a", 1, "stock:digimon/guardromon") + self.char("a", 2, "stock:digimon/agumon"),
                 "character[1].name: 'a' is also character[0]'s name"),
                ("bad when", self.char("a", 1, "stock:digimon/guardromon", when="trigger 800"),
                 "character[0].when: 'trigger 800' does not match ^(not )?(flag [a-z0-9_]{1,24}|trigger "
                 "([0-9]|[1-9][0-9]|[1-7][0-9][0-9]))$")):
            with self.subTest(what):
                self.assertEqual(self.refused(cast), ["x/maps/c/map.toml:" + expect])
        if os.path.isfile(DISC):  # the model sizes and bone counts come from the disc
            big = "".join(self.char("c%d" % i, i, "stock:digimon/" + s) for i, s in
                          enumerate(["machinedramon", "megadramon", "skullgreymon", "giromon", "giromon"]))
            out = self.refused(big)
            self.assertEqual(len(out), 1, out)
            m = re.fullmatch(r"x/maps/c/map\.toml:character: the cast's model heap estimate is (\d+) B: at most "
                             r"177574 \(docs/GAME\.md 3\.11\)", out[0])
            self.assertTrue(m and int(m.group(1)) > 177574, out)

    disc = None                                   # one Disc for the class's weights, closed after it

    @classmethod
    def tearDownClass(cls):
        if cls.disc:
            cls.disc.f.close()
            cls.disc = None

    @classmethod
    def weight(cls, *names):
        """GAME.md 3.11's estimate of these records standing (stock keys, one per record): 0x4800, each species' MMD in
        whole sectors once, bones x (0x88 + 0x52) per record. From the disc."""
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import stock_names
        from dw_tables import Disc
        if cls.disc is None:
            cls.disc = Disc(DISC)
        d, keys = cls.disc, stock_names.keys("STOCK_DIGIMON")
        sp = [d.species(keys.index(n)) for n in names]
        return 0x4800 + sum(-(-d.files[s["code"].upper() + ".MMD"][1] // 2048) * 2048 for s in
                            {s["code"]: s for s in sp}.values()) + sum(s["bones"] * (0x88 + 0x52) for s in sp)

    def test_heap_counts_what_can_stand_together(self):
        """The estimate is the heaviest over every truth assignment of the screen's `when` conditions: records on one
        condition are summed, a record with no `when` counts in every assignment, and records on opposite sides of one
        condition never together (the market's back room: its goon before trigger 631, MetalEtemon after)."""
        if not os.path.isfile(DISC):
            self.skipTest("the model sizes and bone counts come from the disc")
        k = lambda n: "stock:digimon/" + n
        koro = "".join(self.char("k%d" % i, i, k("koromon")) for i in (2, 3, 4))
        back_room = (self.char("goon", 0, k("goburimon"), when="not trigger 631")
                     + self.char("boss", 1, k("metaletemon"), when="trigger 631"))
        both = self.weight("goburimon", "metaletemon", "koromon", "koromon", "koromon")
        heavier = self.weight("metaletemon", "koromon", "koromon", "koromon")
        self.assertTrue(heavier <= 177574 < both, (heavier, both))
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run(CHECK, "check", self.packs(tmp, back_room + koro))
        self.assertEqual((code, out), (0, []), err)
        estimate = lambda cast: int(re.fullmatch(r".*heap estimate is (\d+) B: at most 177574 .*", self.refused(cast)[0])
                                    .group(1))
        same = "".join(self.char("b%d" % i, i, k("metaletemon"), when="trigger 631") for i in (0, 1))
        same += self.char("s", 2, k("skullgreymon"), when="trigger 631") + self.char("k3", 3, k("koromon"))
        same += self.char("k4", 4, k("koromon"))
        self.assertEqual(estimate(same), self.weight("metaletemon", "metaletemon", "skullgreymon", "koromon", "koromon"))
        always = (self.char("m", 0, k("machinedramon")) + self.char("e", 1, k("metaletemon"), when="flag a")
                  + self.char("s", 2, k("skullgreymon"), when="not flag a")
                  + "".join(self.char("m%d" % i, i, k("machinedramon")) for i in (3, 4)))   # one load: 64 B
        self.assertEqual(estimate(always), max(self.weight("machinedramon", n, "machinedramon", "machinedramon")
                                               for n in ("metaletemon", "skullgreymon")))

    def test_unknown_key(self):
        self.assertEqual(self.refused(self.char("a", 0, "x:digimon/nobody")),
                         ["x/maps/c/map.toml:character[0].digimon: unknown key 'x:digimon/nobody'"])

    def test_fight_bytes(self):
        """`fight` names characters by name: their records' script ids in 0xFB-0xFD, 0xFF padded, between the box's
        close and START_BATTLE; `end` in that section clears 0xFA first. The factory's shipped AFAC2 talk 5 (the first
        Guardromon pair, script ids 5 and 6) ends with the same bytes."""
        script = 'section arrival\nend\n\nsection talk 5\nsay "Intruder."\nfight guard_a guard_b\nend\n'
        fight = bytes.fromhex("2700 6700 0100 1e00 fa01 1e00 fb05 1e00 fc06 1e00 fdff 6600")
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, self.CAST, script)
            folder = os.path.join(packs, "x", "maps", "c")
            code, out, err = run(CHECK, "script", folder, "--packs", packs)
            self.assertEqual(code, 0, out + [err])
            self.assertTrue(bytes.fromhex(out[0]).endswith(fight + bytes.fromhex("1e00 fa00 fe00")), out[0])
            for bad, expect in (("fight guard_a nobody", "unknown character nobody (a [[character]] name)"),
                                ("fight guard_a guard_a", "guard_a is named twice in one fight"),
                                ("fight", "expected `fight <character> [<character> [<character>]]`")):
                with open(os.path.join(folder, "script.txt"), "w", newline="\n") as f:
                    f.write(script.replace("fight guard_a guard_b", bad))
                code, out, _ = run(CHECK, "check", packs)   # the load refuses the folder, naming the line
                self.assertEqual((code, out), (1, ["x/maps/c/script.txt: line 6: " + expect]), bad)
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import gen_factory
        dg = gen_factory.dg_script(1)        # the DLL package's afac2.dg (FactoryFolder pins its hash)
        table = dict(struct.unpack_from("<HH", dg, 2 + 4 * i) for i in range((struct.unpack_from("<H", dg)[0] - 4) // 4))
        talk = dg[table[5]:min(o for o in list(table.values()) + [len(dg)] if o > table[5])]
        self.assertTrue(talk.endswith(fight + bytes.fromhex("1e00 fa00 fe00")), talk.hex(" "))

    def test_section_too_long(self):
        """Five records, each on a condition other than its neighbour's: five IFs, each loading Guardromon inside."""
        five = "".join(self.char("c%d" % i, i, "stock:digimon/guardromon", when="flag " + "ab"[i % 2]) for i in range(5))
        self.assertEqual(self.refused(five), ["x/maps/c/map.toml:character: the screen's MAPHEAD section would be 104 "
                                              "bytes: at most 93"])

    def test_section_fits_93(self):
        """Six records on three `when`s, two to each: three IFs, each loading Koromon inside, is 14 + 3 x (12 + 2 x 4 +
        2) = 80 bytes, over the Phase A pool's 64 and within 93."""
        six = "".join(self.char("c%d" % i, i, "stock:digimon/koromon", when="flag " + "abc"[i // 2]) for i in range(6))
        sec = self.section(six, map_bytes=self.more_records(6))
        self.assertEqual(len(sec), 80, sec.hex(" "))
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run(CHECK, "check", self.packs(tmp, six, map_bytes=self.more_records(6)))
        self.assertEqual(code, 0, out)

    def test_section_groups_one_condition(self):
        """Consecutive records on one `when` share one IF, and a species only they place (Giromon here) loads once
        inside it; records on one `when` with another record between them get an IF each."""
        G, R = self.GUARDROMON, self.GIROMON
        head = bytes([0xFB, 0, 241, 0, 239, 0, 0x1E, 0, 0xF5, 0, 0x5D, 0])
        def guarded(pre, inner, t=0x8000):
            end = 0x65A8 + len(head) + len(pre) + 12 + len(inner)
            return pre + bytes([0x19, 0, 0, 0]) + struct.pack("<H", t) + bytes([0x18, 0]) + struct.pack("<H", end) + bytes([0x19, 0]) + inner
        giro = lambda name, rec: self.char(name, rec, "stock:digimon/giromon", when="flag a")
        base = bytes([0x46, G, 0x47, G, 0, 0, 0x47, G, 1, 0, 0x47, G, 2, 0])
        self.assertEqual(self.section(giro("a", 3) + giro("b", 4)),
                         head + guarded(base, bytes([0x46, R, 0x47, R, 3, 0, 0x47, R, 4, 0])) + bytes([0xFE, 0]))
        base = bytes([0x46, G, 0x47, G, 0, 0, 0x47, G, 1, 0, 0x47, G, 3, 0])
        first = guarded(base, bytes([0x46, R, 0x47, R, 2, 0]))
        self.assertEqual(self.section(giro("a", 2) + giro("b", 4)),
                         head + guarded(first, bytes([0x46, R, 0x47, R, 4, 0])) + bytes([0xFE, 0]))

    def move_packs(self, tmp, cast):
        """packs() with pack x's move frost_spit (MOVE_TOML: Spit Fire's animation) beside the map."""
        root = self.packs(tmp, cast)
        os.makedirs(os.path.join(root, "x", "moves", "frost_spit"))
        with open(os.path.join(root, "x", "moves", "frost_spit", "move.toml"), "w", newline="\n") as f:
            f.write(MOVE_TOML)
        return root

    @staticmethod
    def moves(*keys):
        return "moves = %s\n" % json.dumps(list(keys))

    # records 1-4 as Koromon: AFAC2's Guardromon and Giromon beside an Agumon pass the model heap cap
    LIGHT = "".join('\n[[character]]\nname = "k%d"\nrecord = %d\ndigimon = "stock:digimon/koromon"\n' % (i, i)
                    for i in (1, 2, 3, 4))

    def test_character_moves_load(self):
        """A character's `moves` (Part 9 Phase B): the served record's moves[4] at +0x2C hold 0x2E + k for a stock move
        in its species' row slot k and 0xFF for a pack move (the fight's lend fills it), then 0xFF; its movesPrio at
        +0x34 keep the built weight of a listed slot, its largest where that is 0, and 0 for an unlisted slot
        (docs/GAME.md 7.4). AFAC2's record 0 is built with weights 35, 35, 30, 0. Agumon's row: Spit Fire, Fire Tower,
        Magma Bomb, ... (the disc's)."""
        if not os.path.isfile(DISC):
            self.skipTest("Agumon's move list comes from the disc")
        agumon = self.char("foe", 0, "stock:digimon/agumon")
        for keys, want in (
                (("stock:move/fire_tower", "stock:move/spit_fire", "x:move/frost_spit"),
                 [0x2F, 0x2E, 0xFF, 0xFF, 35, 35, 30, 0]),
                (("x:move/frost_spit", "stock:move/fire_tower", "stock:move/spit_fire", "stock:move/magma_bomb"),
                 [0xFF, 0x2F, 0x2E, 0x30, 35, 35, 30, 35])):
            with self.subTest(keys), tempfile.TemporaryDirectory() as tmp:
                root = self.move_packs(tmp, agumon + self.moves(*keys) + self.LIGHT)
                self.assertEqual(run(CHECK, "check", root)[:2], (0, []))
                code, out, err = run(CHECK_TEST, "map-moves", root, "x:map/c")
                self.assertEqual((code, out), (0, ["record 0 " + struct.pack("<8h", *want).hex()]), err)

    def test_character_moves_refused(self):
        """Each refusal names the field: more than 4 entries, a stock move not in the species' row, `moves` without
        `digimon`, an unknown key (stage 4), and with --disc a pack move the species cannot learn (Gabumon: frost_spit
        plays Spit Fire's animation, which Gabumon's row does not hold)."""
        five = ["stock:move/spit_fire"] * 5
        cases = [("five", self.char("foe", 0, "stock:digimon/agumon") + self.moves(*five),
                  "character[0].moves: at most 4 entries (has 5)"),
                 ("no digimon", '\n[[character]]\nname = "foe"\nrecord = 0\n' + self.moves("stock:move/spit_fire"),
                  "character[0].digimon: missing required field"),
                 ("unknown", self.char("foe", 0, "stock:digimon/agumon") + self.moves("x:move/nobody"),
                  "character[0].moves[0]: unknown key 'x:move/nobody'")]
        if os.path.isfile(DISC):
            cases += [("not in the row", self.char("foe", 0, "stock:digimon/agumon")
                       + self.moves("stock:move/spit_fire", "stock:move/tremar"),
                       "character[0].moves[1]: 'stock:move/tremar' is not in stock:digimon/agumon's move list")]
        for what, cast, expect in cases:
            with self.subTest(what), tempfile.TemporaryDirectory() as tmp:
                code, out, _ = run(CHECK, "check", self.move_packs(tmp, cast + self.LIGHT))
                self.assertEqual((code, out), (1, ["x/maps/c/map.toml:" + expect]))
        if not os.path.isfile(DISC):
            return
        with tempfile.TemporaryDirectory() as tmp:
            root = self.move_packs(tmp, self.char("foe", 0, "stock:digimon/gabumon") + self.moves("x:move/frost_spit")
                                   + self.LIGHT)
            code, out, _ = run(CHECK, "check", root, "--disc", DISC)
        self.assertEqual((code, out), (1, ["x/maps/c/map.toml:character[0].moves[0]: 'x:move/frost_spit' is a move "
                                           "stock:digimon/gabumon cannot learn (the learner rule)"]))

    def test_character_moves_with_an_override_load(self):
        """An admitted pack's [override] of the species' `moves` merges at stage 5, after the cast checks: a character
        naming a move the override adds loads with --disc (the serve reads the live row; the lend is the floor).
        Agumon with tremar put in its list; Gabumon with Spit Fire put in its list, so frost_spit (Spit Fire's
        animation) is one it can learn. The refusals without an override stay (test_character_moves_refused)."""
        if not os.path.isfile(DISC):
            self.skipTest("no disc")
        cases = [("agumon", "moves = [2, 0, 4, 5, 3, 43, 40]",
                  self.char("foe", 0, "stock:digimon/agumon") + self.moves("stock:move/spit_fire", "stock:move/tremar")),
                 ("gabumon", "moves = [2]",
                  self.char("foe", 0, "stock:digimon/gabumon") + self.moves("x:move/frost_spit"))]
        for what, ov, cast in cases:
            with self.subTest(what), tempfile.TemporaryDirectory() as tmp:
                root = self.move_packs(tmp, cast + self.LIGHT)
                with open(os.path.join(root, "x", "pack.toml"), "a", newline="\n") as f:
                    f.write('\n[override."stock:digimon/%s"]\n%s\n' % (what, ov))
                code, out, err = run(CHECK, "check", root, "--disc", DISC)
                self.assertEqual((code, [l for l in out if "map.toml" in l]), (0, []), (out, err))

    def test_character_moves_with_an_effect_type_override_load(self):
        """An admitted pack's [override] of the species' `effect_type` is skipped as `moves` and `model` are: pack y's
        rookie (Agumon's model and list) and frost, whose effect file lists only Gabumon's type (read from the disc);
        pack x overrides y's rookie with Gabumon's effect type, and its map character rookie with y's frost loads."""
        if not os.path.isfile(DISC):
            self.skipTest("no disc")
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        sys.dont_write_bytecode = True
        from dw_tables import Disc
        d = Disc(DISC)
        self.addCleanup(d.f.close)
        with tempfile.TemporaryDirectory() as tmp:
            root = self.packs(tmp, self.char("foe", 0, "y:digimon/rookie") + self.moves("y:move/frost") + self.LIGHT)
            with open(os.path.join(root, "x", "pack.toml"), "w", newline="\n") as f:
                f.write(pack_toml("x", 'depends = [{id = "y"}]\n[override."y:digimon/rookie"]\n'
                                       'effect_type = "stock:digimon/gabumon"\n'))
            write_packs(root, {"y": (pack_toml("y"), {"rookie": digimon()})})
            os.makedirs(os.path.join(root, "y", "moves", "frost"))
            with open(os.path.join(root, "y", "moves", "frost", "move.toml"), "w", newline="\n") as f:
                f.write(MOVE_TOML.replace('"stock:move/winter_blast"', '"e.efe"'))
            with open(os.path.join(root, "y", "moves", "frost", "e.efe"), "wb") as f:
                f.write(efe_with_lists([d.original_type(17)]))  # Gabumon's
            code, out, err = run(CHECK, "check", root, "--disc", DISC)
        self.assertEqual((code, [l for l in out if "map.toml" in l]), (0, []), (out, err))

    def test_fight_with_characters_not_standing(self):
        """At serve time a character not standing (content_check_test's script-unbound: a bare name) is left out of its
        fight, the rest moving up; a fight none of whose characters stands compiles to nothing, with a skip line. In a
        section with a fight, a `warp` clears 0xFA first (WARP_TO leaves the section before its `end`)."""
        if not os.path.isfile(CHECK_TEST):
            raise AssertionError("%s is not built" % CHECK_TEST)
        script = ("section arrival\nend\nsection talk 5\nfight a b c\nwarp x:map/a start\nend\n"
                  "section talk 6\nfight b\nend\n")
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "script.txt"), "w", newline="\n") as f:
                f.write(script)
            code, out, err = run(CHECK_TEST, "script-unbound", tmp, "a=5", "b", "c=7")
            self.assertEqual((code, out), (0, [
                # table: arrival at 0x10, talk 5 at 0x16, talk 6 at 0x3C
                "10 00 fe 00 10 00 05 00 16 00 06 00 3c 00 ff ff"
                " 1e 00 fa 00 fe 00"                                                           # arrival: the clear, END
                " 27 00 67 00 01 00 1e 00 fa 01 1e 00 fb 05 1e 00 fc 07 1e 00 fd ff 66 00"     # a and c, b left out
                " 1e 00 fa 00 4b ef 00 ff"                                                     # the clear, the warp
                " 1e 00 fa 00 fe 00"                                                           # the clear, END
                " fe 00",                                                                      # talk 6: END alone
                "warp x:map/a",
                "skip script.txt:8: fight b: none of them stands now, so this fight does nothing"]), err)


class MapRewards(unittest.TestCase):
    """The reward and text forms (docs/CONTENT.md, "Map scripts"): `text paid|full|stack|purse`, `reward` with and
    without `money`, `speaker`, `{free}`, and the arrival's clear of pstat 0xFA after a `fight`. The references are the
    generators' own functions (tools/newmap_engine.py, gen_factory.py, gen_market.py), never copied bytes."""
    compile, bytes_of, fails = MapScript.compile, MapScript.bytes_of, MapScript.fails
    packs, CAST, AFAC = MapCast.packs, MapCast.CAST, MapCast.AFAC

    @staticmethod
    def key(item):
        """stock:item/<key> of an item id: the game's name, lower-cased, every other character an underscore."""
        table = read(os.path.join(ROOT, "content", "content_stock_names.inc")).split("STOCK_ITEMS[128] = {")[1]
        name = re.findall(r'^\s*"([^"]*)",?$', table.split("};")[0], re.M)[item]
        return "stock:item/" + re.sub(r"[^a-z0-9]", "_", name.lower())

    @staticmethod
    def tools():
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import gen_factory, gen_market, newmap_engine
        return gen_factory, gen_market, newmap_engine

    def table(self, section=5, at=8):
        return struct.pack("<HHHH", at, section, at, 0xFFFF)

    def test_reward_without_money(self):
        """The factory's boss reward: one paid box, the engine's default full box, no purse and no stack check."""
        F, M, E = self.tools()
        items = ", ".join("%s 1" % self.key(i) for i in F.REWARD)
        script = ('section talk 5\ntext paid "%s" "%s"\ntext full "Your bag is full." "Make room and come back."\n'
                  'reward flag 629 items %s\nend\n' % (*F.paid_lines(F.REWARD_NAMES[0][1]), items))
        want = self.table() + E.reward_tail(8, F.REWARD_TRIGGER, [(i, 1) for i in F.REWARD], F.paid_lines(F.REWARD_NAMES[0][1]))
        self.assertEqual(self.bytes_of(script), want)
        # without `text full` the engine's own default stands
        self.assertEqual(self.bytes_of(script.replace('text full "Your bag is full." "Make room and come back."\n', "")), want)

    def test_reward_without_text_pages_the_items(self):
        """No `text paid`: a box line per item, three to a box, as the haul's."""
        script = "section talk 5\nreward flag 629 items %s 1, %s 2\nend\n" % (self.key(0), self.key(1))
        F, M, E = self.tools()
        want = self.table() + E.reward_tail(8, 629, [(0, 1), (1, 2)], ("Got sm.recovery x1!", "Got med.recovery x2!"))
        # the compiler draws every glyph the font has: '.' is the same glyph the engine's dialog_text writes
        self.assertEqual(self.bytes_of(script), want)

    def test_haul_with_text_and_speaker(self):
        """The market boss's haul: gen_market's items, bits, pages and its three refusal boxes, every box in the boss's
        voice (`speaker`: the section's own id). The market's generator counted the missing kinds in pstat 91, the
        compiler counts in 90: the nine operands of the count and the `{free}` code are the only bytes that differ."""
        F, M, E = self.tools()
        items = ", ".join("%s %d" % (self.key(i), n) for i, n in M.HAUL_ITEMS)
        quote = lambda lines: " ".join('"%s"' % l for l in lines)
        script = "section talk 5\n"
        for page in M.EXIT_PAGES:
            script += "text paid %s\n" % quote(page)
        script += 'text full "Your bag is stuffed kid." "Needs {free} free slots." "Clear room. Then beat me."\n'
        script += "text stack %s\ntext purse %s\n" % (quote(M.STACK_LINES), quote(M.PURSE_LINES))
        script += "reward flag %d items %s money %d speaker\nend\n" % (M.RECRUIT_TRIGGER, items, M.HAUL_BITS)
        want = E.haul_tail(8, M.RECRUIT_TRIGGER, M.HAUL_ITEMS, M.HAUL_BITS, M.EXIT_PAGES, M.FULL_LINES, M.STACK_LINES,
                           M.PURSE_LINES, M.HAUL_SCRATCH, owner=5)
        self.assertEqual(M.HAUL_SCRATCH, 91)
        # offsets from the haul's start: the count's first `1E 00 pstat 00`, each kind's `1F 00 pstat 01`, the box's `04 pstat`
        differ = [528 + 18 * k for k in range(9)] + [741]
        want = bytearray(want)
        for o in differ:
            self.assertEqual(want[o], 91, o)
            want[o] = 90
        got = self.bytes_of(script)
        self.assertEqual(got[:8], self.table())
        self.assertEqual(got[8:], bytes(want))

    def test_default_lines_are_the_glades(self):
        """A reward with money and no `text` is the v1 glade haul: owner 0xFF (the glade's sha is pinned in
        MapScript.test_glade_script_is_the_generators_boss_script)."""
        got = self.bytes_of("section talk 5\nreward flag 630 items %s 5 money 100\nend\n" % self.key(0))
        F, M, E = self.tools()
        self.assertEqual(got[0:2], bytes([8, 0]))
        self.assertIn(b"\x04\x5a", got)   # Needs <90> free slots

    def test_arrival_clear(self):
        """A script with a `fight` clears 0xFA in its arrival before `FE 00`, adding the section if the script has none;
        a script with no fight is unchanged. (A fight none of whose characters stands compiles to nothing and counts as
        no fight.)"""
        def compiled(script):
            with tempfile.TemporaryDirectory() as tmp:
                packs = self.packs(tmp, self.CAST, script)
                code, out, err = run(CHECK, "script", os.path.join(packs, "x", "maps", "c"), "--packs", packs)
            self.assertEqual(code, 0, out + [err])
            return bytes.fromhex(out[0])
        clear = bytes.fromhex("1e00 fa00 fe00")
        fight = bytes.fromhex("2700 6700 0100 1e00 fa01 1e00 fb05 1e00 fcff 1e00 fdff 6600 1e00 fa00 fe00")
        # no arrival: added in front, the table's first body is past its four entries
        self.assertEqual(compiled("section talk 5\nfight guard_a\nend\n"),
                         struct.pack("<HHHHHH", 12, 0xFE, 12, 5, 18, 0xFFFF) + clear + fight)
        # an arrival of its own: the clear sits before its END, after what it says
        got = compiled('section arrival\nsay "Hi."\nend\nsection talk 5\nfight guard_a\nend\n')
        arrival = got[struct.unpack_from("<H", got, 4)[0]:struct.unpack_from("<H", got, 8)[0]]
        self.assertTrue(arrival.startswith(bytes([0x1B, 0xFF])) and arrival.endswith(clear), arrival.hex(" "))
        # no fight: no clear, no added section
        self.assertEqual(compiled("section talk 5\nsay \"a\"\nend\n")[2:6], struct.pack("<HH", 5, 8))
        self.assertEqual(compiled("section arrival\nend\n"), bytes.fromhex("0800 fe00 0800 ffff fe00"))

    def test_free_outside_full(self):
        for text, expect in (
                ('section arrival\nsay "Needs {free}."\nend\n', "2: {free} is only for a `text full` line"),
                ('section talk 5\ntext stack "{free}"\nreward flag 1 items %s 1 money 5\nend\n' % self.key(0),
                 "2: {free} is only for a `text full` line"),
                ('section talk 5\ntext paid "{free}"\nend\n', "2: {free} is only for a `text full` line"),
                ('section talk 5\ntext full "Needs {free}."\nreward flag 1 items %s 1\nend\n' % self.key(0),
                 "3: `text stack`, `text purse` and {free} belong to a reward with `money`")):
            self.fails(text, expect)

    def test_text_errors(self):
        item = self.key(0)
        for what, text, expect in (
                ("no reward", 'section talk 5\ntext paid "a"\nend\n',
                 "2: `text` lines are for the `reward` after them: there is none"),
                ("twice", 'section talk 5\ntext full "a"\ntext full "b"\nreward flag 1 items %s 1 money 5\nend\n' % item,
                 "3: `text full` is given twice for one reward"),
                ("kind", 'section talk 5\ntext other "a"\nend\n', None),
                ("speaker in the arrival", "section arrival\nreward flag 1 items %s 1 speaker\nend\n" % item,
                 "2: `speaker` needs a talk section: the arrival has no one to speak"),
                ("stack without money", 'section talk 5\ntext stack "a"\nreward flag 1 items %s 1\nend\n' % item,
                 "3: `text stack`, `text purse` and {free} belong to a reward with `money`")):
            code, out, _ = self.compile(text)
            self.assertEqual(code, 1, what)
            if expect:
                self.assertEqual(out, ["script.txt:" + expect], what)

    def test_speaker_is_the_section_id(self):
        got = self.bytes_of("section talk 7\ntext paid \"a\"\nreward flag 1 items %s 1 speaker\nend\n" % self.key(0))
        self.assertIn(bytes([0x1B, 7, 0x1A, 0]), got)
        self.assertNotIn(bytes([0x1B, 0xFF, 0x1A, 0]), got)

    def test_reward_flag_is_a_stock_trigger(self):
        """A reward's flag is a trigger 0-799, like `set trigger`: 800+ would write past the 100 trigger bytes into
        PSTATS, and 0x8000+ into the pack call table."""
        for n in (800, 40000):
            code, out, _ = self.compile("section talk 5\nreward flag %d items %s 1\nend\n" % (n, self.key(0)))
            self.assertEqual((code, out), (1, ["script.txt:2: a stock trigger is 0 to 799"]), n)
        code, out, _ = self.compile("section talk 5\nreward flag 799 items %s 1\nend\n" % self.key(0))
        self.assertEqual(code, 0, out)


class FactoryFolder(unittest.TestCase):
    """The Abandoned Factory as the map folder dw.factory (docs/CONTENT.md, "Maps"), in the dw.newmaps.factory package's
    factory-pack/, written by tools/gen_factory.py. The references are the generator's own functions that built the DLL
    package's bytes, held to that package by the hashes it shipped: each script.txt compiles to its dg_script, and each
    row section content_check map-section prints is its MAPHEAD section, rebased to where the pool puts it. Never
    skipped: a missing folder fails."""
    PACK = os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps.factory", "1.0.0", "factory-pack")
    KEYS = ["dw.factory:map/afac%d" % n for n in (1, 2, 3, 4)]
    # The DLL package's assets/afac<n>.dg (verify_setup_package.py MOD_PAYLOADS until the folder) and its MAPHEAD patch,
    # the four row sections back to back from 0x6084.
    SHIPPED_DG = ("d44ac74bff958a97676622a75a540fcb7a4038c73f86cba18db129389410f6b6",
                  "0974540f274f910dcd4fe4ce48a546b25c89a71fbc29efe348abafbf1ca2db94",
                  "0d484d61b726f18a591011400ca87e08787eebfc36ba1cc4cb964c4d39a6ed38",
                  "a54111a978138819fbf4af793c3c491d18ecd45a8477f0ea3239364249f3d49b")
    SHIPPED_SECTIONS = "c819ee095ff0c4d8cfc8fbe7982994b663fe74a81df91d2f5a9ea09f0afcc8be"
    # The allowed script differences, by offset in the shipped .dg: the arrival section's `1E 00 FA 00` before its
    # `FE 00`, on the screens with no `fight`. The compiler clears pstat 0xFA in the arrival of a script with a fight
    # only; AFAC1 (workers, who never fight) and AFAC4 (the boss's plain, not predefined `battle`) have none, so their
    # arrival is the bare END and everything after it sits 4 bytes earlier (the table's offsets, AFAC4's reward jumps).
    # A flee can still land on either: on AFAC1 from AFAC2, on AFAC4 from AFAC3 after walking back from AFAC4. What
    # covers both is the generic stale-0xFA clear in dw_content.cpp, which runs on any screen once no script runs
    # (content.map.stale_fa_cleared); verify_factory.py fights reads 0xFA clear after flees onto AFAC1 and AFAC4.
    # AFAC4's arrival is no longer the bare END (Phase C Task 4, AFAC4 below).
    NO_ARRIVAL_CLEAR = {0: 20}
    # Phase C Task 4: AFAC4's script is dg_script(3)'s but for these two sections, the catch-up arrival and the boss's
    # talk (its win path sets boss_disk while 629 is clear, the reward adds the Static Disk and a paid line naming it).
    AFAC4 = {
        "section arrival": CATCHUP.format(n=629, disk="static_tempest_disk", name="Static Disk"),
        "section talk 5": "\n".join([
            "section talk 5", 'say "This factory obeys me alone."', "battle", WIN_FLAG.format(n=629).rstrip("\n"),
            'text paid "The machines fall silent." "Got Metalbanana and 6 chips!" "And a Static Disk!"',
            'text full "Your bag is too full." "Free up to 8 slots," "then come back."',
            "reward flag 629 items stock:item/metalbanana 1, stock:item/off__chip 1, stock:item/def__chip 1, "
            "stock:item/brain_chip 1, stock:item/quick_chip 1, stock:item/hp_chip 1, stock:item/mp_chip 1, "
            "dw.moves:item/static_tempest_disk 1",
            "end", ""])}

    @staticmethod
    def gen():
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import gen_factory
        return gen_factory

    def packs(self, tmp):
        """tmp/packs holding the folder as dw.factory, and dw.moves, which it depends on."""
        self.assertTrue(os.path.isfile(os.path.join(self.PACK, "pack.toml")), "no factory folder at %s" % self.PACK)
        shutil.copytree(self.PACK, os.path.join(tmp, "packs", "dw.factory"))
        shutil.copytree(MOVES_PACK, os.path.join(tmp, "packs", "dw.moves"))
        return os.path.join(tmp, "packs")

    def test_the_generator_builds_what_the_dll_package_shipped(self):
        F = self.gen()
        for i in range(4):
            self.assertEqual(hashlib.sha256(F.dg_script(i)).hexdigest(), self.SHIPPED_DG[i], F.NAMES[i])
        self.assertEqual(hashlib.sha256(b"".join(b for _, b in F.mh_sections(F.MH_AT))).hexdigest(), self.SHIPPED_SECTIONS)

    def test_the_folder_loads_beside_the_glade(self):
        """The folder loads clean, beside dw.moves (which it depends on) alone and with the glade's (no entrance clash,
        every cast within its limits)."""
        glade = os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps", "1.0.0", "glade-pack")
        self.assertTrue(os.path.isfile(os.path.join(self.PACK, "pack.toml")), "no factory folder at %s" % self.PACK)
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "packs"))
            for extra in ([MOVES_PACK, self.PACK], [MOVES_PACK, self.PACK, glade]):
                args = [a for p in extra for a in ("--pack", p)]
                code, out, err = run(CHECK, "check", os.path.join(tmp, "packs"), *args)
                self.assertEqual((code, out), (0, []), err)

    # Phase C Task 3: the machines fight with dw.moves' mech moves, by map.toml `moves`, {screen: {record: moves}} (a
    # record's finisher stays at index 3). AFAC2's guardian Giromon (record 4) keeps its built moves: no line.
    S, P = "stock:move/", "dw.moves:move/"
    GUARDROMON = [S + "prominence_beam", S + "megaton_punch", S + "all_range_beam", P + "arc_cannon"]
    MAMEMON = [S + "megaton_punch", S + "buster_dive", P + "pulse_driver", S + "smiley_bomb"]
    MECH = {"afac2": dict.fromkeys(range(4), GUARDROMON),
            "afac3": {**dict.fromkeys(range(4), MAMEMON),
                      4: [P + "arc_cannon", S + "giga_freeze", S + "dg_dimension", S + "genoside_attack"]},
            "afac4": {0: [S + "megaton_punch", S + "thunder_justice", P + "arc_cannon", S + "infinity_cannon"]}}
    # content_check_test map-moves: the served record +0x2C, moves[4] (0x2E + the species row's slot; 0xFF where the
    # fight's lend puts the pack move) then movesPrio[4] (the built weight; a listed slot weighing 0 takes the largest)
    MECH_SERVED = {"afac2": dict.fromkeys(range(4), "2e002f003100ff00230023001e002300"),
                   "afac3": {**dict.fromkeys(range(4), "2e002f00ff0032002800230019002800"),
                             4: "ff002f00300031002300280019002800"},
                   "afac4": {0: "2e003000ff003400230023001e002300"}}

    def test_machines_name_the_mech_moves(self):
        """The fighters' `moves` lines are the plan's loadouts; with the disc the folder loads clean beside dw.moves
        (the learner rule holds for every character) and each record is served as above."""
        import tomllib
        for name, want in self.MECH.items():
            with open(os.path.join(self.PACK, "maps", name, "map.toml"), "rb") as f:
                got = {c["record"]: c["moves"] for c in tomllib.load(f)["character"] if "moves" in c}
            self.assertEqual(got, want, name)
        if not os.path.isfile(DISC):
            self.skipTest("the learner rule and the served bytes need the disc")
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp)
            self.assertEqual(run(CHECK, "check", packs, "--disc", DISC)[:2], (0, []))
            for name, recs in self.MECH_SERVED.items():
                code, out, err = run(CHECK_TEST, "map-moves", packs, "dw.factory:map/" + name, "--disc", DISC)
                self.assertEqual((code, out), (0, ["record %d %s" % kv for kv in sorted(recs.items())]), err)

    def test_the_mp_rule_counts_pack_moves(self):
        """gen_factory.check_cast's MP rule (MP for MIN_PICKS picks of the dearest served move) reads a pack move's
        numbers.mp: Pulse Driver at mp 87 on Mamemon 137 (7800 MP, 30 picks: at most 86) fails, the real numbers
        pass."""
        from unittest import mock
        if not os.path.isfile(DISC):
            self.skipTest("check_cast reads the species rows from the disc")
        F = self.gen()
        from dw_tables import Disc
        disc = Disc(DISC)
        with mock.patch.dict(F.PACK_MP, {"pulse_driver": 87}), \
                self.assertRaisesRegex(AssertionError, r"Mamemon: MP 7800 is under 30 picks of 261"):
            F.check_cast(disc)
        F.check_cast(disc)

    def test_fight_sim_judges_the_served_moves(self):
        """fight_sim --factory judges each fighter with its LOADOUT as served: Megadramon's slot 0 is Arc Cannon (its
        E All Range Beam's row, power 540, mp 108, mech), Guardromon's empty slot 3 is Arc Cannon at the record's
        largest weight."""
        from unittest import mock
        if not os.path.isfile(DISC):
            self.skipTest("fight_sim reads the moves and species from the disc")
        self.gen()                                  # tools/ on sys.path
        import fight_sim as S
        S.load(DISC)
        made = []
        with mock.patch.object(S, "table"), mock.patch.object(S, "win_rate", lambda make: made.append(make()) or 100), \
                contextlib.redirect_stdout(io.StringIO()):
            S.factory()
        got = {f.name: [(m and (m["name"], m["power"], m["mp"], m["special"]), w) for m, w in zip(f.moves, f.weights)]
               for f in made}
        arc = ("Arc Cannon", 540, 108, 5)
        self.assertEqual(got["Megadramon"][0], (arc, 35))
        self.assertEqual(got["Guardromon"][3], (arc, 35))
        self.assertEqual(got["Mamemon"][2][0], ("Pulse Driver", 400, 62, 5))

    def test_scripts_compile_to_the_shipped_scripts(self):
        F = self.gen()
        import newmap_engine as E
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp)
            for i, key in enumerate(self.KEYS):
                with self.subTest(key):
                    code, out, err = run(CHECK, "script", os.path.join(packs, "dw.factory", "maps", F.NAMES[i].lower()),
                                         "--packs", packs)
                    self.assertEqual(code, 0, out + [err])
                    shipped, want = F.dg_script(i), F.dg_script(i)
                    if i == 3:                      # AFAC4: the listed sections only (AFAC4 above)
                        folder = os.path.join(packs, "dw.factory", "maps", F.NAMES[i].lower())
                        got = bytes.fromhex(out[0])
                        self.assertEqual(got, compile_as(packs, folder, swap_sections(
                            read(os.path.join(folder, "script.txt")), self.AFAC4)))
                        g, s = script_sections(got), script_sections(shipped)
                        self.assertEqual(list(g), list(s))
                        head = len(s[5]) - len(s[5].split(bytes.fromhex("2700 6700 0100 6600"), 1)[1])
                        self.assertEqual(g[5][:head], s[5][:head])        # its line, then `battle`
                        # the reward is newmap_engine's reward_tail with the disk as item 128 (a pack key offline)
                        items = [(t, 1) for t in F.REWARD] + [(128, 1)]
                        lines = F.paid_lines(F.REWARD_NAMES[0][1]) + ("And a Static Disk!",)
                        tail = lambda at: E.reward_tail(at, F.REWARD_TRIGGER, items, lines, F.FULL_LINES)  # noqa: E731
                        n = len(tail(0))
                        self.assertEqual(got[-n:], tail(len(got) - n))
                        continue
                    if i in self.NO_ARRIVAL_CLEAR:
                        at = self.NO_ARRIVAL_CLEAR[i]
                        self.assertEqual(shipped[at:at + 6], bytes.fromhex("1e00 fa00 fe00"))
                        want = F.dg_script(i, arrival=b"\xfe\x00")
                        self.assertEqual((len(want), want[at:at + 2]), (len(shipped) - 4, b"\xfe\x00"))
                    self.assertEqual(bytes.fromhex(out[0]), want)

    def test_row_sections_are_the_shipped_sections(self):
        """content_check map-section binds the screen to row 239, script 241, MAPHEAD offset 0x65A8: the shipped section
        with its FB operands (script id, row) and its IF's absolute jump target moved there, and nothing else."""
        F = self.gen()
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp)
            for i, ((at, shipped), key) in enumerate(zip(F.mh_sections(F.MH_AT), self.KEYS)):
                with self.subTest(key):
                    code, out, err = run(CHECK, "map-section", packs, key)
                    self.assertEqual(code, 0, out + [err])
                    want, ifs = rebased_section(shipped, at, F.SCRIPTS[i], F.ROWS[i])
                    self.assertEqual(ifs, 1 if i in (1, 2) else 0)
                    self.assertEqual(bytes.fromhex(out[0]), want)


def rebased_section(shipped, at, sid, row):
    """A DLL package's MAPHEAD row section (at MAPHEAD offset `at`, FB operands sid and row) as content_check
    map-section prints it: bound to row 239, script 241, at 0x65A8, each IF's absolute jump target moved by the same.
    Returns (bytes, the number of IFs)."""
    want = bytearray(shipped)
    assert struct.unpack_from("<HH", want, 2) == (sid, row), (struct.unpack_from("<HH", want, 2), sid, row)
    struct.pack_into("<HH", want, 2, 241, 239)
    o, ifs = 0, 0
    while want[o] != 0xFE:                         # the ops a row section holds (docs/GAME.md 4.3, 4.5)
        if want[o] == 0x19:                        # 19 00 c 00 id 18 00 <target> 19 00
            struct.pack_into("<H", want, o + 8, struct.unpack_from("<H", want, o + 8)[0] - at + 0x65A8)
            ifs += 1
        o += {0xFB: 6, 0x1E: 4, 0x5D: 2, 0x46: 2, 0x47: 4, 0x19: 12}[want[o]]
    return bytes(want), ifs


def script_sections(dg):
    """{section id: its bytes} of a DG script (u16 first-body offset, {id, offset} pairs, 0xFFFF; bodies in order)."""
    pairs = [struct.unpack_from("<HH", dg, 2 + 4 * i) for i in range((struct.unpack_from("<H", dg)[0] - 4) // 4)]
    ends = [o for _, o in pairs[1:]] + [len(dg)]
    return {sid: dg[o:end] for (sid, o), end in zip(pairs, ends)}


def section_at(dg, sid):
    """The offset of section `sid`'s bytes in DG script dg."""
    pairs = [struct.unpack_from("<HH", dg, 2 + 4 * i) for i in range((struct.unpack_from("<H", dg)[0] - 4) // 4)]
    return dict(pairs)[sid]


class MarketFolder(unittest.TestCase):
    """The Black Market as the map folder dw.market (docs/CONTENT.md, "Maps"), in the dw.newmaps.market package's
    market-pack/, written by tools/gen_market.py. The references are the generator's own functions that built the DLL
    package's bytes, held to that package by the hashes it shipped (its manifest at 1cfe00f: the assets' overlay sha256
    and the DG.SCN patch of the five row sections): each script.txt compiles to its dg_script but for the differences
    listed below, and each row section content_check map-section prints is its MAPHEAD section, rebased. Never skipped:
    a missing folder fails."""
    PACK = os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps.market", "1.0.0", "market-pack")
    NAMES = ("bmhd1", "bmhd2", "bmhd3", "bmhd4", "bmbr1")
    KEYS = ["dw.market:map/" + n for n in NAMES]
    SHIPPED_DG = ("0efa8bb17ef67cce6c37932fd3e71cdf37665915d3f2a871dbf559dcdc985d22",
                  "9d9cd2d5e49cb081707e4c732d83d5094288d05fc09b1313adf9a56ca44273ce",
                  "5ae6cc910eb926fc596cfbe73c10ff1452ba2728ac89621b4cfad82e66a68e2f",
                  "d7d4b23b0d0db989ef9006f4ba6a36ea67d8bba059f5c41cb9abf62cdc8501dc",
                  "8737560915df7368440d47096e949241c9d3378520dbc741c8e566bbbacda1a6")
    SHIPPED_SCREENS = (("a451b8a5abb1f17e22133520c3267995ae7746d50ec95634a48048cd008521f5",
                        "22ea56dd77e8cc9d91c70daa9bedea686b7528ce1550e2e69eb2eb0cd5ac560e"),
                       ("1ecad2bf6adeeabbc83d774e250f352541941ff9f71a14fd4e8a1b36ebceba56",
                        "cdcc8850764bdb07aa8c24c6c9516becc263efbf12b19539dddac4af024b8a13"),
                       ("f007461987a106a21a2c2a55eae5d26b195f165913fe9253a6bee5db87920560",
                        "cbc69cd59d3d6629787d395451b3aa19a82437377c4738d636c76ef4f1892911"),
                       ("246785cf2bb996239e51d9c6c01692a53f7bde5088d8f3cc788b7e1e810a2fe2",
                        "de4eb2f056333b25fcede0a9d5be7a93360eb22dd0b5548b4c193d80619ea311"),
                       ("3b3f0ceec8c163c9d5c645a328a6a9e245c159b7a00164d76927f616f3f9e462",
                        "84a10f07d6226465af3579d9c9282d8103f089da5ce5b719451b939ab1759656"))
    SHIPPED_SECTIONS = "8ee043dd1a3a13c59eeb9408e39d2b728aa936d020686660c537fea22c2b142c"   # 194 B from MAPHEAD 0x65A8
    # The allowed script differences:
    # - BMHD4's haul counts the kinds the bag lacks in scratch pstat 90 (the compiler's), where gen_market used 91: the
    #   count's nine `1E 00 pstat 00` / `1F 00 pstat 01` operands and the full box's `04 pstat`, at these offsets from
    #   the haul's start (MapRewards.test_haul_with_text_and_speaker). Both are unsaved and free (docs/GAME.md 4.7).
    # Re-derived for the 9 kinds of Phase C Task 4 (the Meteor Disk added, the second paid box a line longer): the
    # count's ten operands and the box's, from the haul's start; the 8 kinds before were 528 + 18k and 741.
    HAUL_SCRATCH_AT = [608 + 18 * k for k in range(10)] + [839]
    # - BMBR1 has no `fight`, so the compiler gives its arrival no `1E 00 FA 00` before its `FE 00` (the shipped one
    #   had it): nothing on BMBR1 sets 0xFA, and a stale one is cleared by the generic stale-0xFA clear in
    #   dw_content.cpp, which runs on any screen once no script runs (content.map.stale_fa_cleared).
    # - BMBR1's talk 6, MetalEtemon's, is `service market_evolution`: the owner into pstat 45, then JUMP_TO_FILE 252
    #   (Services); the shipped bytes held the service talk itself, which dw.content now serves as script 252.
    SERVICE_JUMP = bytes.fromhex("1e00 2d06 1700 fc00 0600")
    # Phase C Task 4: BMHD4's script is dg_script(3)'s but for its catch-up arrival and MetalEtemon's talk (his win path
    # sets boss_disk while 631 is clear, the haul adds the Meteor Disk, the second paid box a line naming it); BMBR1's
    # but for the same catch-up arrival on dw.market's one flag, so the disk cannot be paid twice.
    METEOR = CATCHUP.format(n=631, disk="meteor_fist_disk", name="Meteor Disk")
    BMHD4 = {
        "section arrival": METEOR,
        "section talk 5": "\n".join([
            "section talk 5", 'say "So. You found my stash." "Nobody walks out with it."', "fight boss_0",
            WIN_FLAG.format(n=631).rstrip("\n"),
            'text paid "Fine. Fine! You win." "Take the stash. All of it." "I need a new line of work."',
            'text paid "Find me in town. Back room." "Bring bits. Lots of bits." "Take this Meteor Disk too."',
            'text full "Your bag is stuffed kid." "Needs {free} free slots." "Clear room. Then beat me."',
            'text stack "You got too much of that." "Use some up." "Then beat me again."',
            'text purse "Your purse is stuffed." "Spend some bits first." "Then beat me again."',
            "reward flag 631 items stock:item/med_recovery 5, stock:item/mp_floppy 3, stock:item/off__chip 5, "
            "stock:item/def__chip 5, stock:item/brain_chip 5, stock:item/quick_chip 5, stock:item/hp_chip 5, "
            "stock:item/mp_chip 5, dw.moves:item/meteor_fist_disk 1 money 100000 speaker",
            "end", ""])}
    # Phase C Task 5 (ruling P7): the Tech Disk shelf, a choice on both back-room talkers. The goon keeps his hint, then
    # offers the shelf; MetalEtemon's talk 6 is a menu whose case 1 is the service (its jump as before) and case 2 the
    # shelf.
    BMBR1 = {
        "section arrival": METEOR,
        "section talk 5": "\n".join([
            "section talk 5", 'say "Looking for the boss?" "Big canyon. Way down deep." "Past the rock fall. Shh."',
            'choice "Tech Disks" "Leave"', "case 1", "shop disks", "case 2", "endchoice", "end", "", ""]),
        "section talk 6": "\n".join([
            "section talk 6", 'choice "Evolve" "Tech Disks" "Leave"', "case 1", "service market_evolution", "case 2",
            "shop disks", "case 3", "endchoice", "end", ""])}
    SHELF = ["ember_volley", "sunflare_lance", "rapid_jab", "gale_spiral", "thorn_barrage", "frost_burst",
             "glacier_lance", "arc_cannon", "pulse_driver"]

    @staticmethod
    def gen():
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import gen_market
        return gen_market

    def folder(self):
        self.assertTrue(os.path.isfile(os.path.join(self.PACK, "pack.toml")), "no market folder at %s" % self.PACK)
        return self.PACK

    def packs(self, tmp):
        """tmp/packs holding the folder as dw.market, and dw.moves, which it depends on."""
        shutil.copytree(self.folder(), os.path.join(tmp, "packs", "dw.market"))
        shutil.copytree(MOVES_PACK, os.path.join(tmp, "packs", "dw.moves"))
        return os.path.join(tmp, "packs")

    def test_the_generator_builds_what_the_dll_package_shipped(self):
        M = self.gen()
        for i in range(5):
            self.assertEqual(hashlib.sha256(M.dg_script(i)).hexdigest(), self.SHIPPED_DG[i], M.NAMES[i])
        self.assertEqual(M.SECTION_BASE, 0x65A8)
        self.assertEqual(hashlib.sha256(b"".join(b for _, b in M.mh_sections(M.SECTION_BASE))).hexdigest(),
                         self.SHIPPED_SECTIONS)

    def test_the_screen_files_are_the_shipped_ones(self):
        for name, shas in zip(self.NAMES, self.SHIPPED_SCREENS):
            for ext, sha in zip(("map", "tfs"), shas):
                self.assertEqual(hashlib.sha256(raw(os.path.join(self.folder(), "maps", name, "screen." + ext)))
                                 .hexdigest(), sha, "%s screen.%s" % (name, ext))

    def test_the_folder_loads_beside_the_glade_and_the_factory(self):
        """The folder loads clean beside dw.moves (which it depends on), alone and with the glade's and the factory's
        (no entrance clash, every cast within its limits: BMHD4's MetalEtemon and Fugamon pair at the 177,574 B cap,
        BMBR1's goon and MetalEtemon apart)."""
        pkgs = os.path.join(ROOT, "mods", "preloaded", "packages")
        others = [os.path.join(pkgs, "dw.newmaps", "1.0.0", "glade-pack"),
                  os.path.join(pkgs, "dw.newmaps.factory", "1.0.0", "factory-pack")]
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "packs"))
            for extra in ([MOVES_PACK, self.folder()], [MOVES_PACK, self.folder()] + others):
                args = [a for p in extra for a in ("--pack", p)]
                code, out, err = run(CHECK, "check", os.path.join(tmp, "packs"), *args)
                self.assertEqual((code, out), (0, []), err)

    def test_scripts_compile_to_the_shipped_scripts(self):
        M = self.gen()
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp)
            for i, key in enumerate(self.KEYS):
                with self.subTest(key):
                    code, out, err = run(CHECK, "script", os.path.join(packs, "dw.market", "maps", self.NAMES[i]),
                                         "--packs", packs)
                    self.assertEqual(code, 0, out + [err])
                    got, shipped = bytes.fromhex(out[0]), M.dg_script(i)
                    folder = os.path.join(packs, "dw.market", "maps", self.NAMES[i])
                    g, s = script_sections(got), script_sections(shipped)
                    if i < 3:                                   # the goon pairs: identical
                        self.assertEqual(got, shipped)
                    elif i == M.PROOF:                          # the boss: the listed sections (BMHD4)
                        self.assertEqual(got, compile_as(packs, folder, swap_sections(
                            read(os.path.join(folder, "script.txt")), self.BMHD4)))
                        self.assertEqual(list(g), list(s))
                        self.assertEqual((g[6], g[7]), (s[6], s[7]))              # the goons' talks as shipped
                        row, recs = M.ROWS[i], M.CAST[M.ROWS[i]]
                        boss = next(r for r in recs if r.role == "boss")
                        # his lines, then the fight; the fight's 0xFA clear (1E 00 FA 00) and `end` follow the win
                        # path's flag now, the clear right before the reward (content_mapscript.cpp)
                        head = len(M.F.talk_section(row, boss, recs, M.BOSS_LINES)) - 6
                        self.assertEqual(g[5][:head], s[5][:head])
                        clear_fa = bytes.fromhex("1e00fa00")
                        # the haul is newmap_engine's haul_tail with the disk as item 128 (a pack key offline), but
                        # for the scratch pstat
                        items = list(M.HAUL_ITEMS) + [(128, 1)]
                        pages = (M.EXIT_PAGES[0], M.EXIT_PAGES[1] + ("Take this Meteor Disk too.",))
                        tail = lambda at: bytearray(M.E.haul_tail(at, M.RECRUIT_TRIGGER, items, M.HAUL_BITS, pages,
                                                                  M.FULL_LINES, M.STACK_LINES, M.PURSE_LINES,
                                                                  M.HAUL_SCRATCH, owner=boss.script_id))
                        n = len(tail(0))
                        haul = section_at(got, 5) + len(g[5]) - n
                        want = tail(haul)
                        for o in self.HAUL_SCRATCH_AT:
                            self.assertEqual(want[o], M.HAUL_SCRATCH, o)
                            want[o] = 90
                        self.assertEqual(g[5][-n:], bytes(want))
                        self.assertEqual(g[5][-n - 4:-n], clear_fa)              # 0xFA back to 0 before the reward
                    else:                                       # the back room, section by section
                        self.assertEqual(got, compile_as(packs, folder, swap_sections(
                            read(os.path.join(folder, "script.txt")), self.BMBR1)))
                        self.assertEqual(list(g), [0xFE, 5, 6])
                        self.assertTrue(g[5].startswith(s[5][:-2]), "the goon's hint is the shipped bytes")
                        self.assertIn(self.SERVICE_JUMP, g[6])

    def test_back_room_shelf(self):
        """BMBR1's [[shop]] disks sells exactly the nine shelf disks (the haul disks never), each at its item.toml price
        (no `price`, so no warning: test_the_folder_loads_beside_the_glade_and_the_factory loads it clean)."""
        import tomllib
        M = self.gen()
        self.assertEqual(M.gen_moves.SHELF, self.SHELF)
        with open(os.path.join(self.folder(), "maps", "bmbr1", "map.toml"), "rb") as fh:
            shops = tomllib.load(fh).get("shop")
        self.assertEqual(shops, [{"name": "disks", "goods": [{"item": "dw.moves:item/%s_disk" % k} for k in self.SHELF]}])

    def test_row_sections_are_the_shipped_sections(self):
        """content_check map-section binds the screen to row 239, script 241, MAPHEAD offset 0x65A8: the shipped section
        with its FB operands and its IFs' absolute jump targets moved there, and nothing else; each within the 64 B a
        pool row's section has."""
        M = self.gen()
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp)
            for i, ((at, shipped), key) in enumerate(zip(M.mh_sections(M.SECTION_BASE), self.KEYS)):
                with self.subTest(key):
                    code, out, err = run(CHECK, "map-section", packs, key)
                    self.assertEqual(code, 0, out + [err])
                    want, ifs = rebased_section(shipped, at, M.SCRIPTS[i], M.ROWS[i])
                    self.assertEqual(ifs, {3: 1, 4: 2}.get(i, 0))
                    self.assertEqual(bytes.fromhex(out[0]), want)
                    self.assertLessEqual(len(want), 64)


class MovesPack(unittest.TestCase):
    """dw.moves, the port's own moves (Part 9 Phase C): the folder moves-pack/ of the launcher package dw.moves, written
    by tools/gen_moves.py, 12 moves and their Tech Disks. A missing folder fails; the disc tests skip without the disc
    image (and test_loads_beside_dw15 without the 1.5 image)."""
    PKGS = os.path.join(ROOT, "mods", "preloaded", "packages")
    MAPS = [os.path.join(ROOT, "mods", "preloaded", "packages", p, "1.0.0", f)
            for p, f in (("dw.newmaps", "glade-pack"), ("dw.newmaps.factory", "factory-pack"),
                         ("dw.newmaps.market", "market-pack"))]
    # The plan's move table: key -> (name, element, effect E, animation A, power, mp, learn, raisable learners n,
    # disk price). Phase C rulings P4 (numbers) and P5 (prices).
    TABLE = {
        "ember_volley": ("Ember Volley", "fire", "magma_bomb", "spit_fire", 200, 34, [0, 0, 0], 10, 3000),
        "sunflare_lance": ("Sunflare Lance", "fire", "prominence_beam", "red_inferno", 420, 66, [0, 0, 0], 10, 6000),
        "rapid_jab": ("Rapid Jab", "battle", "sonic_jab", "dynamite_kick", 150, 22, [0, 0, 0], 14, 3000),
        "meteor_fist": ("Meteor Fist", "battle", "megaton_punch", "buster_dive", 480, 78, [0, 0, 0], 16, 9000),
        "static_tempest": ("Static Tempest", "air", "megalo_spark", "static_elect", 450, 72, [0, 0, 0], 12, 9000),
        "gale_spiral": ("Gale Spiral", "air", "spinning_shot", "wind_cutter", 210, 36, [0, 0, 0], 12, 3000),
        "thorn_barrage": ("Thorn Barrage", "earth", "danger_sting", "poison_powder", 170, 28, [0, 0, 0], 9, 3000),
        "bramble_snare": ("Bramble Snare", "earth", "green_trap", "charm_perfume", 400, 70, [0, 0, 0], 7, 9000),
        "frost_burst": ("Frost Burst", "ice", "winter_blast", "giga_freeze", 150, 42, [0, 0, 0], 14, 3000),
        "glacier_lance": ("Glacier Lance", "ice", "giga_freeze", "ice_statue", 380, 60, [0, 0, 0], 10, 6000),
        "arc_cannon": ("Arc Cannon", "mech", "all_range_beam", "megaton_punch", 540, 108, [16, 13, 0], 8, 9000),
        "pulse_driver": ("Pulse Driver", "mech", "pulse_laser", "metal_sprinter", 400, 62, [40, 30, 22], 8, 9000),
    }
    HAUL = {"bramble_snare", "static_tempest", "meteor_fist"}
    # Ruling (Task 1): "Sunflare Disk" is 98 px in the game's font, past an item name's 96; the word is shortened.
    DISK_WORD = {"sunflare_lance": "Flare"}

    @staticmethod
    def gen():
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import gen_moves
        return gen_moves

    def toml(self, *parts):
        import tomllib
        path = os.path.join(MOVES_PACK, *parts)
        self.assertTrue(os.path.isfile(path), "no %s" % path)
        with open(path, "rb") as f:
            return tomllib.load(f)

    def check(self, packs=(), disc=True, packs_dir=None):
        """content_check check <empty or packs_dir> --pack moves-pack --pack <each of packs> [--disc]."""
        with tempfile.TemporaryDirectory() as tmp:
            if packs_dir is None:
                packs_dir = os.path.join(tmp, "packs")
                os.makedirs(packs_dir)
            args = [a for p in [MOVES_PACK] + list(packs) for a in ("--pack", p)]
            return run(CHECK, "check", packs_dir, *args, *(("--disc", DISC) if disc else ()))

    def test_generator_check(self):
        p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "gen_moves.py"), "--check"],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    @unittest.skipUnless(os.path.isfile(DISC), "the map generators read the disc")
    def test_map_generators_check(self):
        """The three map folders and manifests (map.toml, script.txt, pack.toml) are their generators' output; these
        are the only guard of the parts no other test pins."""
        for gen in ("gen_newmap.py", "gen_factory.py", "gen_market.py"):
            with self.subTest(gen):
                p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", gen), "--check"],
                                   capture_output=True, text=True, cwd=ROOT)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_the_table(self):
        """The generator's table is the plan's, and the folder holds exactly its 12 moves and 12 disks."""
        G = self.gen()
        self.assertEqual([m["key"] for m in G.MOVES], list(self.TABLE))
        for m in G.MOVES:
            name, el, e, an, power, mp, learn, _n, _price = self.TABLE[m["key"]]
            self.assertEqual((m["name"], m["element"], m["effect"], m["animation"], m["power"], m["mp"], m["learn"],
                              m["numbers_from"]), (name, el, e, an, power, mp, learn, e), m["key"])
            self.assertEqual(G.disk_key(m["key"]), "dw.moves:item/%s_disk" % m["key"])
            self.assertEqual(G.move_key(m["key"]), "dw.moves:move/%s" % m["key"])
        self.assertEqual(G.HAUL_DISK, {"glade": "bramble_snare", "factory": "static_tempest", "market": "meteor_fist"})
        self.assertEqual(G.SHELF, [k for k in self.TABLE if k not in self.HAUL])
        self.assertEqual(G.FACTORY, {"M1": "arc_cannon", "M2": "pulse_driver"})
        self.assertEqual(sorted(os.listdir(os.path.join(MOVES_PACK, "moves"))), sorted(self.TABLE))
        self.assertEqual(sorted(os.listdir(os.path.join(MOVES_PACK, "items"))), sorted(k + "_disk" for k in self.TABLE))
        for k in self.TABLE:
            self.assertEqual(sorted(os.listdir(os.path.join(MOVES_PACK, "items", k + "_disk"))),
                             ["icon.tim", "item.toml"])
        pack = self.toml("pack.toml")
        self.assertEqual((pack["id"], pack["version"], pack.get("depends")), ("dw.moves", "1.0.0", None))

    def test_package_manifest(self):
        """A hidden feature, off by default (P2), the game only (no disc_sha256), no [[dependency]]; and every map
        manifest requires it, every map folder depends on it."""
        import tomllib
        with open(os.path.join(self.PKGS, "dw.moves", "1.0.0", "manifest.toml"), "rb") as f:
            m = tomllib.load(f)
        self.assertEqual(m["target"], [{"game_id": "SLUS-01032"}])
        self.assertEqual([(x["id"], x["hidden"], x["default_enabled"]) for x in m["feature"]], [("moves", True, False)])
        self.assertEqual([(x["feature"], x["id"], x["default"]) for x in m["resource"]],
                         [("moves", "pack", "moves-pack")])
        self.assertNotIn("dependency", m)
        for (pkg, folder), feature in zip((("dw.newmaps", "glade-pack"), ("dw.newmaps.factory", "factory-pack"),
                                          ("dw.newmaps.market", "market-pack")), ("glade", "factory", "market")):
            with open(os.path.join(self.PKGS, pkg, "1.0.0", "manifest.toml"), "rb") as f:
                req = tomllib.load(f).get("requirement")
            self.assertEqual(req, [{"feature": feature, "package": "dw.moves", "requires_feature": "moves"}], pkg)
            with open(os.path.join(self.PKGS, pkg, "1.0.0", folder, "pack.toml"), "rb") as f:
                self.assertEqual(tomllib.load(f).get("depends"), [{"id": "dw.moves"}], pkg)

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_loads_clean(self):
        code, out, err = self.check()
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("1 pack(s), 1 loaded, 0 problem(s)", err)
        self.assertIn("pack dw.moves 1.0.0", err)
        for k in self.TABLE:
            self.assertIn("  dw.moves:move/%s\n" % k, err)
            self.assertIn("  dw.moves:item/%s_disk\n" % k, err)

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_every_move_reaches_six_raisable(self):
        """The learner rule over the disc: each move's learners, mapped to ids by stock-keys, hold at least 6 raisable
        ones (ids 1-65), exactly the table's n."""
        keys = "\n".join(run(CHECK, "stock-keys", "--disc", DISC)[1])
        ids = {m.group(2): int(m.group(1)) for m in re.finditer(r"\| (\d+) \| `(stock:digimon/\w+)` \|", keys)}
        code, out, err = self.check()
        self.assertEqual((code, out), (0, []), err)
        got = {}
        for line in err.splitlines():
            if line.startswith("learners: dw.moves:move/"):
                key, who = line[len("learners: dw.moves:move/"):].split(": ", 1)
                got[key] = sum(1 for w in who.split(", ") if 1 <= ids[w] <= 65)
        self.assertEqual(got, {k: t[7] for k, t in self.TABLE.items()})
        self.assertTrue(all(n >= 6 for n in got.values()), got)

    def test_two_per_element_except_filth(self):
        els = [self.toml("moves", k, "move.toml")["element"] for k in self.TABLE]
        self.assertEqual({e: els.count(e) for e in ("fire", "battle", "air", "earth", "ice", "mech", "filth")},
                         {"fire": 2, "battle": 2, "air": 2, "earth": 2, "ice": 2, "mech": 2, "filth": 0})

    def test_names(self):
        """A move name is at most 14 of A-Z a-z 0-9 space . , ! ? -; a disk is "<first word> Disk" in the same glyphs
        (one word shortened, DISK_WORD); content_check reports no width problem."""
        for k, t in self.TABLE.items():
            move = self.toml("moves", k, "move.toml")
            item = self.toml("items", k + "_disk", "item.toml")
            self.assertRegex(move["name"], r"^[A-Za-z0-9 .,!?-]{1,14}$")
            self.assertEqual(move["name"], t[0])
            word = self.DISK_WORD.get(k, t[0].split(" ")[0])
            self.assertIn(word.lower(), t[0].split(" ")[0].lower())
            self.assertEqual(item["name"], word + " Disk")
            self.assertEqual(item["description"], "Teaches %s." % t[0])
        code, out, err = self.check(disc=False)
        self.assertNotIn(" px wide", err + "\n".join(out))
        self.assertEqual(code, 0, err)

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_copied_numbers_match_the_effect_row(self):
        """distance, range, iframes, flags, accuracy, status and status_chance are the effect move's stock row (P4);
        power, mp and learn are the table's."""
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from dw_tables import Disc
        disc = Disc(DISC)
        self.addCleanup(disc.f.close)
        keys = "\n".join(run(CHECK, "stock-keys", "--disc", DISC)[1])
        ids = {m.group(2): int(m.group(1)) for m in re.finditer(r"\| (\d+) \| `stock:move/(\w+)` \|", keys)}
        for k, t in self.TABLE.items():
            move = self.toml("moves", k, "move.toml")
            self.assertEqual((move["effect"], move["animation"]), ("stock:move/" + t[2], "stock:move/" + t[3]), k)
            row = disc.move(ids[t[2]])
            n = move["numbers"]
            self.assertEqual([n[f] for f in ("distance", "range", "iframes", "flags", "accuracy", "status",
                                             "status_chance")],
                             [row[f] for f in ("dist", "range", "iframes", "flags", "acc", "status", "statusChance")],
                             k)
            self.assertEqual((n["power"], n["mp"], move.get("learn", [0, 0, 0])), (t[4], t[5], t[6]), k)
            self.assertNotIn("learners", move, k)

    def test_prices(self):
        """Shelf disks at 3000, 6000 or 9000, haul disks at 9000 (P5); merit_price 0 and no sold_at; a field teach.
        All 12 are droppable, the haul disks too (R8: R7's undroppable haul disks were reverted)."""
        for k, t in self.TABLE.items():
            item = self.toml("items", k + "_disk", "item.toml")
            self.assertEqual(item["price"], 9000 if k in self.HAUL else t[8], k)
            self.assertIn(item["price"], (3000, 6000, 9000), k)
            self.assertEqual(item["merit_price"], 0, k)
            self.assertNotIn("sold_at", item, k)
            self.assertEqual((item["use"], item["droppable"], item["sort"], item["icon"]),
                             ("field", True, "disk", "icon.tim"), k)
            self.assertEqual(item["effect"], [{"type": "teach", "move": "dw.moves:move/" + k}], k)

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_all_four_folders_load_together(self):
        code, out, err = self.check(self.MAPS)
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("4 pack(s), 4 loaded, 0 problem(s)", err)

    @unittest.skipUnless(os.path.isfile(DISC) and os.path.isfile(DW15), "needs the disc and the 1.5 images")
    def test_loads_beside_dw15(self):
        """Review Focus 5: the 1.5 edition's generated pack (convert-dw15, into a temp dir) loads beside dw.moves and
        the three map folders with no problems."""
        with tempfile.TemporaryDirectory() as tmp:
            dw15_dir = os.path.join(tmp, "packs", "dw15")
            code, lines, err = run(CHECK, "convert-dw15", dw15_dir, "--disc", DISC, "--dw15", DW15)
            self.assertEqual((code, lines), (0, ["built 42 Digimon"]), err)
            code, out, err = self.check(self.MAPS, packs_dir=os.path.dirname(dw15_dir))
            self.assertEqual((code, out), (0, []), err)
            self.assertIn("5 pack(s), 5 loaded, 0 problem(s)", err)

    def test_icons_are_synthetic(self):
        G = self.gen()
        for k, t in self.TABLE.items():
            b = raw(os.path.join(MOVES_PACK, "items", k + "_disk", "icon.tim"))
            self.assertEqual(b, G.icon_tim(t[1]), k)
            self.assertEqual(len(b), 192)
            self.assertEqual(b[:8], icon_tim()[:8])
        self.assertEqual(len({G.icon_tim(e) for e in ("fire", "battle", "air", "earth", "ice", "mech")}), 6)


class Services(unittest.TestCase):
    """Port services (docs/CONTENT.md, "Services"): `service market_evolution` stores the talk's section number (its
    owner) in pstat 45 and jumps to script 252, which dw.content serves as the market's evolution talk with that section
    number and speaker. `content_check service-script <owner>` prints the served bytes as hex."""
    OWNER_PSTAT = 45    # the lowest free, unsaved pstat past 80-85 and 90-98 (docs/GAME.md 4.7)
    compile = MapScript.compile
    bytes_of = MapScript.bytes_of
    fails = MapScript.fails
    packs, CAST, AFAC = MapCast.packs, MapCast.CAST, MapCast.AFAC

    def test_service_stores_the_owner_and_jumps_to_252(self):
        b = self.bytes_of("section talk 7\nservice market_evolution\nend\n")
        table = struct.pack("<HHHH", 8, 7, 8, 0xFFFF)
        self.assertEqual(b, table + bytes([0x1E, 0, self.OWNER_PSTAT, 7]) + bytes([0x17, 0, 252, 0, 7, 0]))

    def test_fight_then_service_clears_0xfa_first(self):
        """In a talk with a `fight`, a won fight comes back with pstat 0xFA still 1: the clear `1E 00 FA 00` comes
        right before the service's `1E 00 2D <owner>`, as before an `end` (JUMP_TO_FILE leaves before the section's end)."""
        script = "section arrival\nend\n\nsection talk 5\nfight guard_a\nservice market_evolution\nend\n"
        with tempfile.TemporaryDirectory() as tmp:
            packs = self.packs(tmp, self.CAST, script)
            code, out, err = run(CHECK, "script", os.path.join(packs, "x", "maps", "c"), "--packs", packs)
        self.assertEqual(code, 0, out + [err])
        talk = script_sections(bytes.fromhex(out[0]))[5]
        self.assertEqual(talk, bytes.fromhex("2700 6700 0100 1e00 fa01 1e00 fb05 1e00 fcff 1e00 fdff 6600")
                         + bytes.fromhex("1e00 fa00") + bytes([0x1E, 0, self.OWNER_PSTAT, 5, 0x17, 0, 252, 0, 5, 0]))

    def test_unknown_service_is_refused(self):
        self.fails("section talk 7\nservice nope\nend\n", "2: unknown service nope (the one service is market_evolution)")
        self.fails("section talk 7\nservice\nend\n", "2: expected `service <name>`")

    def test_service_needs_a_talk_and_ends_the_path(self):
        self.fails("section arrival\nservice market_evolution\nend\n",
                   "2: `service` needs a talk section: the arrival has no one to speak")
        self.fails('section talk 7\nservice market_evolution\nsay "Hi."\nend\n',
                   "3: `say` can never run: a `service` leaves the script")

    def test_served_script_is_the_generators(self):
        """For owners 7 and 9: gen_market.service_script, the generator's service talk with every speaker byte and the
        section number set to the owner."""
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import gen_market as M
        for owner in (7, 9):
            code, out, err = run(CHECK, "service-script", str(owner))
            self.assertEqual(code, 0, out + [err])
            want = M.service_script(owner)
            self.assertEqual(struct.unpack_from("<HHHH", want), (8, owner, 8, 0xFFFF))
            self.assertEqual(bytes.fromhex(out[0]), want)
        a, b = M.service_script(7), M.service_script(9)
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        self.assertTrue(len(diff) > 10 and all(a[i] == 7 and b[i] == 9 for i in diff))
        self.assertTrue(all(i == 2 or a[i - 1] == 0x1B for i in diff), "only the section number and 1B speakers differ")


class VoiceField(unittest.TestCase):
    """A Digimon's own voice (docs/CONTENT.md, "[voice]"): battle and field chunks within the game's limits."""

    def check(self, voice_toml, files):
        with tempfile.TemporaryDirectory() as tmp:
            pack = copy_good(tmp, lambda t: t.replace('voice = "stock:voice/agumon"', voice_toml))
            for rel, b in files.items():
                with open(os.path.join(pack, "digimon", "example", rel), "wb") as f:
                    f.write(b)
            return run(CHECK, "check", tmp)[:2]

    TABLE = 'voice = { battle = "battle.vhb", field = "field.vhb" }'   # mid-file: a [voice] header would take the rest
    WHERE = "example/digimon/example/digimon.toml:voice."

    def test_voice_table_accepted(self):
        self.assertEqual(self.check(self.TABLE, {"battle.vhb": vab_chunk(9920, pad_to=14336),
                                                 "field.vhb": vab_chunk(27408, pad_to=30720)}), (0, []))

    def test_voice_one_bank(self):
        self.assertEqual(self.check('voice = { field = "field.vhb" }',{"field.vhb": vab_chunk(27408)}), (0, []))

    def refused(self, battle, why):
        code, out = self.check(self.TABLE, {"battle.vhb": battle, "field.vhb": vab_chunk(27408)})
        self.assertEqual((code, out), (1, [self.WHERE + "battle: 'battle.vhb' is not a battle voice chunk: " + why]))

    def test_voice_bank_stock_key_refused_plainly(self):
        # a bank is a file; the stock form is the whole voice key, and the message says so
        code, out = self.check('voice = { battle = "stock:voice/agumon" }', {})
        self.assertEqual((code, out), (1, [self.WHERE + "battle: a [voice] bank is a file of its own; a stock "
                                                        "voice is voice = \"stock:voice/<name>\""]))

    def test_voice_body_over_window(self):
        self.refused(vab_chunk(0x2810), "its body is 10256 B; the battle bank's sound memory holds 10,240 B (0x2800)")

    def test_voice_header_over_buffer(self):
        self.refused(vab_chunk(4000, header=0x1004), "its VAB header is 4100 B; the game's header buffer holds 4,096 B "
                                                     "(0x1000)")

    def test_voice_bad_magic(self):
        self.refused(vab_chunk(4000, magic=b"VABp"), "no VAB header (pBAV) at its vhOffset")

    def test_voice_file_too_big(self):
        self.refused(vab_chunk(4000, pad_to=14337), "14337 B is more than one battle chunk, 7 sectors (14,336 B)")

    def test_voice_body_past_the_end(self):
        self.refused(vab_chunk(4000)[:-8], "the file ends inside its body")

    def test_voice_header_past_the_end(self):
        # the VAG size table is never read past the file's end (a serve-time buffer is the file's exact size)
        self.refused(vab_chunk(4000)[:2000], "the file ends inside its VAB header")

    def test_voice_bare_file_still_loads(self):
        code, out = self.check('voice = "x.vhb"', {"x.vhb": vab_chunk(4000)})
        self.assertEqual((code, out), (0, ["warning: example/digimon/example/digimon.toml:voice: 'x.vhb' is not "
                                           "applied: a voice of its own is a [voice] table (battle = <file>, field = "
                                           "<file>)"]))


class Finisher(unittest.TestCase):
    """A Digimon's own finisher (docs/CONTENT.md, "[finisher]"): `finisher` is a stock key, or a table of effect, name,
    numbers, two_hit and stand_in (synthetic packs; the effect bytes are not an effect, only their size is checked)."""

    @staticmethod
    def pack(table, effect=bytes(0x400), extra=None, effect_type='"stock:digimon/agumon"', exe=CHECK, **edits):
        """content_check over pack p, Digimon a: the good example with its `finisher = 59` line replaced by `table`
        (text appended after the file; None: the line stays), effect_type set, other lines edited (digimon()),
        finisher.efe of the given bytes: (code, stdout lines, stderr)."""
        text = digimon(lifespan="360\neffect_type = %s" % effect_type, **edits)
        if table is not None:
            text = re.sub(r"(?m)^finisher = .*\n", "", text) + "\n" + table
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"p": (pack_toml("p"), {"a": text})})
            with open(os.path.join(tmp, "p", "digimon", "a", "finisher.efe"), "wb") as fh:
                fh.write(effect)
            return run(exe, "check", tmp, *(extra or []))

    @staticmethod
    def table(name='"Fire Claw"', numbers=NUMBERS, more='stand_in = "stock:move/blaze_blast"\n', effect='"finisher.efe"'):
        return ("[finisher]\neffect = %s\nname = %s\n%s\n[finisher.numbers]\n%s" % (effect, name, more, numbers)
                if numbers.count("=") > 1 else "[finisher]\neffect = %s\nname = %s\nnumbers = %s\n%s" % (
                    effect, name, numbers, more))

    def test_table_ok(self):
        code, out, err = self.pack(self.table())
        self.assertEqual((code, out), (0, []), err)

    def test_key_form_still_valid(self):
        code, out, err = self.pack(None)
        self.assertEqual((code, out), (0, []), err)
        code, out, err = self.pack(None, finisher='"stock:move/pepper_breath"')
        self.assertEqual((code, out), (0, []), err)

    def test_effect_too_big(self):
        code, out, _ = self.pack(self.table(), effect=bytes(20481))
        self.assertEqual(code, 1)
        self.assertEqual(len(out), 1, out)
        self.assertTrue(out[0].startswith(FWHERE + "finisher.effect: 'finisher.efe' is 20481 B"), out)
        self.assertIn("20,480", out[0])
        self.assertEqual(self.pack(self.table(), effect=bytes(20480))[:2], (0, []))
        code, out, _ = self.pack(self.table(), effect=bytes(0x33))  # shorter than the 13-word header
        self.assertEqual((code, len(out)), (1, 1), out)
        self.assertTrue(out[0].startswith(FWHERE + "finisher.effect: 'finisher.efe' is 51 B"), out)

    def test_effect_header_bounds(self):
        """The loader trusts the header (EfeFileHeader): a TMD, offset or sub-effect list past the file refuses it."""
        def efe(**w):
            fields = ["startScript", "initScript", "uvAnims", "uvAnimsEnd", "subEffects", "tmdStart", "tmdEnd",
                      "timStart", "timEnd", "dataEnd", "unk28", "numSubEffects", "effectId"]
            return struct.pack("<13i", *[w.get(f, 0) for f in fields]) + bytes(0x400 - 0x34)
        data = 0x400 - 0x34
        code, out, _ = self.pack(self.table(), effect=efe(tmdEnd=0x5000))
        self.assertEqual((code, out), (1, [FWHERE + "finisher.effect: 'finisher.efe': its TMD (tmdStart 0, tmdEnd "
                                           "20480) is not inside its %d B after the header; the game's effect loader "
                                           "would read past it" % data]))
        for bad, what in ((dict(tmdStart=8, tmdEnd=4), "its TMD"), (dict(initScript=data), "its initScript"),
                          (dict(subEffects=-4), "its subEffects"), (dict(subEffects=data - 28, numSubEffects=2),
                                                                     "its 2 sub-effects of 28 B")):
            code, out, _ = self.pack(self.table(), effect=efe(**bad))
            self.assertEqual(code, 1, (bad, out))
            self.assertIn(": " + what, out[0])
        ok = efe(tmdStart=0, tmdEnd=data, startScript=data - 2, subEffects=data - 56, numSubEffects=2)
        self.assertEqual(self.pack(self.table(), effect=ok)[:2], (0, []))

    @unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s: the stand_in chain reads its move lists" % DISC)
    def test_override_effect_type_rechecks_the_table(self):
        """A later pack's effect_type feeds the stand_in chain of a table set before: it is checked again."""
        text = re.sub(r"(?m)^finisher = .*\n", "", digimon(lifespan='360\neffect_type = "stock:digimon/agumon"'))
        text += "\n" + self.table(more="")
        for et, want in (('"stock:digimon/greymon"', []),
                         ('"stock:digimon/botamon"', ['o/pack.toml:override."p:digimon/a".finisher.stand_in: none '
                                                      "given, numbers is not a stock key, and effect_type's Digimon "
                                                      "'stock:digimon/botamon' has no finisher: name one (stand_in = "
                                                      '"stock:move/<name>")'])):
            ov = 'depends = [{id = "p"}]\n[override."p:digimon/a"]\neffect_type = %s\n' % et
            with tempfile.TemporaryDirectory() as tmp:
                write_packs(tmp, {"p": (pack_toml("p"), {"a": text}), "o": (pack_toml("o", ov), {})})
                with open(os.path.join(tmp, "p", "digimon", "a", "finisher.efe"), "wb") as fh:
                    fh.write(bytes(0x400))
                code, out, err = run(CHECK, "check", tmp)
            self.assertEqual((code, out), (1 if want else 0, want), err)

    def test_name_glyphs(self):
        code, out, _ = self.pack(self.table(name='"Fire Cléw"'))
        self.assertEqual((code, out), (1, [FWHERE + "finisher.name: the game's font cannot draw 'é' (U+00E9)"]))
        code, out, _ = self.pack(self.table(name='"%s"' % ("A" * 17)))
        self.assertEqual((code, out), (1, [FWHERE + "finisher.name: longer than 16 bytes in the game's text"]))
        self.assertEqual(self.pack(self.table(name='"%s"' % ("A" * 16)))[:2], (0, []))
        code, out, err = self.pack(self.table(name="\"Rex's\""))  # a Shift-JIS pair prints as text
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("name 'Rex\\x81\\x75s'", err)

    def test_numbers_range(self):
        code, out, _ = self.pack(self.table(numbers='"stock:move/spit_fire"'))
        self.assertEqual(code, 1)
        self.assertEqual(out, [FWHERE + "finisher.numbers: 'stock:move/spit_fire' is move 2, not a finisher "
                                        "(58-112, 0x3A-0x70)"])
        code, out, _ = self.pack(self.table(numbers=NUMBERS.replace("power = 123", "power = 10000")))
        self.assertEqual((code, out), (1, [FWHERE + "finisher.numbers.power: 10000 is out of range 0..9999"]))
        self.assertEqual(self.pack(self.table(numbers='"stock:move/high_electro_shocker"', more=""))[:2], (0, []))

    @unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s: a stock Digimon's finisher comes from it" % DISC)
    def test_stand_in_default(self):
        code, out, err = self.pack(self.table(more=""))
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("finisher: p:digimon/a: stand_in 59 (effect_type's)", err)
        code, out, _ = self.pack(self.table(more=""), effect_type='"stock:digimon/botamon"')
        self.assertEqual(code, 1)
        self.assertEqual(out, [FWHERE + "finisher.stand_in: none given, numbers is not a stock key, and effect_type's "
                                        "Digimon 'stock:digimon/botamon' has no finisher: name one "
                                        "(stand_in = \"stock:move/<name>\")"])
        code, out, err = self.pack(self.table(numbers='"stock:move/blaze_blast"', more=""),
                                   effect_type='"stock:digimon/botamon"')
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("finisher: p:digimon/a: stand_in 58 (numbers')", err)

    def test_two_hit_default(self):
        code, out, err = self.pack(self.table())
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("finisher: p:digimon/a: stand_in 58 (given), two_hit false, name 'Fire Claw', row "
                      "90d003007b0007030102045a0a010000, effect finisher.efe 1024 B\n", err)
        code, out, err = self.pack(self.table(more='stand_in = "stock:move/blaze_blast"\ntwo_hit = true\n'))
        self.assertIn("two_hit true", err)
        code, out, err = self.pack(self.table(numbers=NUMBERS + "multiplier = 3\n"))
        self.assertIn("row 90d003007b0007030102045a0a010003", err)

    def test_override_table(self):
        """Another pack's [override] sets the whole table; its effect is read from that pack's folder."""
        ov = '[override."p:digimon/a".finisher]\neffect = "o.efe"\nname = "Other"\nnumbers = "stock:move/blaze_blast"\n'
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"p": (pack_toml("p"), {"a": digimon()}),
                              "o": (pack_toml("o", 'depends = [{id = "p"}]\n' + ov), {})})
            for size, want in ((0x600, 0), (EFE_CAP + 1, 1)):
                with open(os.path.join(tmp, "o", "o.efe"), "wb") as fh:
                    fh.write(bytes(size))
                code, out, err = run(CHECK, "check", tmp)
                self.assertEqual(code, want, out)
                if not want:
                    self.assertIn("finisher: p:digimon/a: stand_in 58 (numbers'), two_hit false, name 'Other', row ", err)
                    self.assertIn("effect o.efe 1536 B\n", err)
                else:
                    self.assertEqual(out, ['o/pack.toml:override."p:digimon/a".finisher.effect: \'o.efe\' is 20481 B; an '
                                           'effect is 52 B to 20,480 B (0x5000), one EFEDAT entry'])

    @staticmethod
    def stock_override(name, no_disc=False):
        """A pack overriding stock Digimon `name` with a [finisher] table of inline numbers, no stand_in and no
        effect_type: (code, stdout lines, stderr)."""
        ov = ('[override."stock:digimon/%s".finisher]\neffect = "o.efe"\nname = "Own"\n\n'
              '[override."stock:digimon/%s".finisher.numbers]\n%s' % (name, name, NUMBERS))
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(os.path.join(tmp, "packs"), {"o": (pack_toml("o", ov), {})})
            with open(os.path.join(tmp, "packs", "o", "o.efe"), "wb") as fh:
                fh.write(bytes(0x400))
            return run(no_disc_copy(tmp) if no_disc else CHECK, "check", os.path.join(tmp, "packs"))

    @unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s: a stock Digimon's finisher comes from it" % DISC)
    def test_stock_override_own_finisher(self):
        """A stock Digimon's implicit effect_type is itself: its own finisher is the stand_in; none, refused."""
        code, out, err = self.stock_override("agumon")
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("finisher: stock:digimon/agumon: stand_in 59 (its own)", err)
        code, out, _ = self.stock_override("botamon")
        self.assertEqual(code, 1)
        self.assertEqual(out, ['o/pack.toml:override."stock:digimon/botamon".finisher.stand_in: none given, numbers is '
                               "not a stock key, and the stock Digimon itself ('stock:digimon/botamon') has no "
                               "finisher: name one (stand_in = \"stock:move/<name>\")"])

    def test_no_disc_unknown(self):
        """No disc (the committed names, no move lists): an effect_type key, a numbers key and a stock Digimon's own
        finisher leave the stand_in unknown, never refused (content_registry.h)."""
        with tempfile.TemporaryDirectory() as tmp:
            exe = no_disc_copy(tmp)
            for table, want in ((self.table(more=""), "stand_in -1 (effect_type's)"),
                                (self.table(numbers='"stock:move/blaze_blast"', more=""), "stand_in 58 (numbers')")):
                code, out, err = self.pack(table, exe=exe)
                self.assertEqual((code, out), (0, []), err)
                self.assertIn("finisher: p:digimon/a: " + want, err)
        code, out, err = self.stock_override("botamon", no_disc=True)
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("finisher: stock:digimon/botamon: stand_in -1 (its own)", err)


MOVE_TOML = """format = 1
name = "Frost Spit"
element = "ice"
animation = "stock:move/spit_fire"
effect = "stock:move/winter_blast"

[numbers]
distance = 360000
power = 140
mp = 20
iframes = 1
range = 3
status = 3
accuracy = 90
status_chance = 20
flags = 2
"""
MWHERE = "x/moves/frost_spit/move.toml:"


def efe_with_lists(*lists):
    """A synthetic effect file: the 13-word header (all zero, which the loader's bounds accept), then one species list
    per `lists` entry as BTL_checkTechCompatibility's script reads it (op 0x0C, offset, nonzero, 0x000E), then the lists
    (10-byte entries, i16 type first, ended by -1). No game bytes."""
    script, data, at = b"", b"", 0x34 + 8 * len(lists)
    for types in lists:
        script += struct.pack("<HhhH", 0x0C, at + len(data) - 0x34, 1, 0x000E)
        data += b"".join(struct.pack("<h8x", t) for t in types) + struct.pack("<h8x", -1)
    return bytes(0x34) + script + data


class Moves(unittest.TestCase):
    """The `move` content type (docs/CONTENT.md, "Moves"): moves/<name>/move.toml, the learner rule."""

    @staticmethod
    def move(**edits):
        """MOVE_TOML with whole lines replaced: field=new value text."""
        text = MOVE_TOML
        for field, value in edits.items():
            text, n = re.subn(r"(?m)^%s = .*$" % field, lambda m: "%s = %s" % (field, value), text, count=1)
            assert n == 1, field
        return text

    @staticmethod
    def top(line):
        """MOVE_TOML with one more top-level line (before its [numbers] table)."""
        return MOVE_TOML.replace("\n[numbers]", line + "\n[numbers]")

    @staticmethod
    def run_pack(text=None, files=None, extra=(), digimons=None, exe=CHECK, pack_extra=""):
        """content_check over pack x with move frost_spit (text, default MOVE_TOML) and the given files beside it:
        (code, stdout lines, stderr)."""
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"x": (pack_toml("x", pack_extra), {"frost_spit": text or MOVE_TOML})},
                        sub="moves", file="move.toml")
            for name, data in (files or {}).items():
                with open(os.path.join(tmp, "x", "moves", "frost_spit", name), "wb") as f:
                    f.write(data)
            for name, d in (digimons or {}).items():
                os.makedirs(os.path.join(tmp, "x", "digimon", name))
                with open(os.path.join(tmp, "x", "digimon", name, "digimon.toml"), "w", encoding="utf-8", newline="\n") as f:
                    f.write(d)
            return run(exe, "check", tmp, *extra)

    def test_move_loads(self):
        code, out, err = self.run_pack()
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("  x:move/frost_spit\n", err)
        self.assertNotIn("warning", err)

    def test_move_fields_refused(self):
        efe51 = {"e.efe": bytes(51)}
        for text, files, field, part in (
                (self.move(range="4"), None, "numbers.range", "out of range"),
                (self.move(animation='"stock:move/counter"'), None, "animation", "Counter"),
                (self.move(animation='"stock:move/blaze_blast"'), None, "animation", "finisher"),
                (self.move(animation='"x:move/frost_spit"'), None, "animation", "not a stock move"),
                (self.move(animation='"x:move/other"'), None, "animation", "not a stock move"),
                (self.move(animation="58"), None, "animation", ""),
                (self.move(name='"Frost Spit Frost!"'), None, "name", ""),
                (self.move(element='"light"'), None, "element", "expected one of"),
                (self.move(effect='"e.efe"'), efe51, "effect", "'e.efe' is 51 B"),
                (self.move(effect='"stock:move/blaze_blast"'), None, "effect", "regular"),
                (self.top('learners = ["x:move/frost_spit"]'), None, "learners[0]", "digimon key")):
            code, out, err = self.run_pack(text, files)
            self.assertEqual(code, 1, (field, out, err))
            self.assertEqual(len(out), 1, (field, out))
            self.assertTrue(out[0].startswith(MWHERE + field + ":"), (field, out))
            self.assertIn(part, out[0])

    def test_learn_loads(self):
        code, out, err = self.run_pack(self.top("learn = [10, 0, 0]"))
        self.assertEqual((code, out), (0, []), err)  # Part 9 Phase B: battle learning is live, no warning
        code, out, err = self.run_pack(self.top("learn = [0, 0, 0]"))
        self.assertEqual((code, out), (0, []), err)
        code, out, _ = self.run_pack(self.top("learn = [0, 101, 0]"))
        self.assertEqual(code, 1)
        self.assertTrue(out[0].startswith(MWHERE + "learn[1]"), out)

    def test_move_override_refused(self):
        for key in ("x:move/frost_spit", "stock:move/spit_fire"):
            code, out, _ = self.run_pack(pack_extra='[override."%s"]\npower = 1\n' % key)
            self.assertEqual(code, 1, key)
            self.assertEqual(out, ['x/pack.toml:override."%s": move content cannot be overridden yet' % key])

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_learners_with_disc(self):
        code, out, err = self.run_pack(extra=("--disc", DISC))
        self.assertEqual((code, out), (0, []), err)
        line = [l for l in err.splitlines() if l.startswith("learners: x:move/frost_spit: ")]
        self.assertEqual(len(line), 1, err)
        who = line[0].split(": ", 2)[2].split(", ")
        self.assertIn("stock:digimon/agumon", who)
        self.assertNotIn("stock:digimon/gabumon", who)
        # narrowed: only the Digimon it names, of those the rule allows
        code, out, err = self.run_pack(self.top('learners = ["stock:digimon/agumon", "stock:digimon/gabumon"]'),
                                       extra=("--disc", DISC))
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("learners: x:move/frost_spit: stock:digimon/agumon\n", err)

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_stock_digimon_keeps_its_own_effect_type(self):
        """An override's effect_type on a stock Digimon is ignored at run time (dw_content.cpp: a stock Digimon keeps
        its own), so the learner rule ignores it too: Agumon stays a learner of frost_spit (Spit Fire's lists) though
        the override names Gabumon, whose type is in none of them."""
        code, out, err = self.run_pack(extra=("--disc", DISC), pack_extra='[override."stock:digimon/agumon"]\n'
                                                                          'effect_type = "stock:digimon/gabumon"\n')
        self.assertEqual(code, 0, (out, err))
        line = [l for l in err.splitlines() if l.startswith("learners: x:move/frost_spit: ")]
        self.assertIn("stock:digimon/agumon", line[0].split(": ", 2)[2].split(", "), err)

    def test_learners_without_disc(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = self.run_pack(exe=no_disc_copy(tmp))
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("learners: x:move/frost_spit: unknown (no disc)\n", err)

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_no_learner_warns(self):
        # Spit Fire's holders and Aurora Freeze's effect lists share no type (read from the disc)
        code, out, err = self.run_pack(self.move(effect='"stock:move/aurora_freeze"'), extra=("--disc", DISC))
        self.assertEqual((code, out), (0, ["warning: x:move/frost_spit: no Digimon can learn it"]), err)

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_effect_file_lists_decide(self):
        """An effect given as a file: its own species lists are the rule's lists, read as the disc's are."""
        def who(efe):
            code, out, err = self.run_pack(self.move(effect='"e.efe"'), {"e.efe": efe}, extra=("--disc", DISC))
            self.assertEqual(code, 0, (out, err))
            line = [l for l in err.splitlines() if l.startswith("learners: x:move/frost_spit: ")]
            return out, line[0].split(": ", 2)[2].split(", ") if line else []
        out, names = who(efe_with_lists([3]))  # Agumon's effect type
        self.assertEqual(out, [])
        self.assertIn("stock:digimon/agumon", names)
        self.assertNotIn("stock:digimon/gabumon", names)
        out, names = who(efe_with_lists([5], [3]))       # two lists: the union
        self.assertIn("stock:digimon/agumon", names)
        out, names = who(efe_with_lists([200]))           # past 176: not a species list
        self.assertEqual(out, ["warning: x:move/frost_spit: no Digimon can learn it"])

    def test_digimon_lists_pack_move(self):
        """A pack Digimon names a pack move in its own `moves`; a key to no move is refused."""
        def digi(last):
            return digimon(moves="[2, 0, 4, 5, 3, 43, %s]" % last)
        code, out, err = self.run_pack(digimons={"a": digi('"x:move/frost_spit"')})
        self.assertEqual((code, out), (0, []), err)
        code, out, _ = self.run_pack(digimons={"a": digi('"x:move/nope"')})
        self.assertEqual(code, 1)
        self.assertEqual(out, ["x/digimon/a/digimon.toml:moves[6]: unknown key 'x:move/nope'"])

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_digimon_own_list_learns(self):
        code, out, err = self.run_pack(digimons={"a": digimon(moves='[2, 0, 4, 5, 3, 43, "x:move/frost_spit"]')},
                                       extra=("--disc", DISC))
        self.assertEqual((code, out), (0, []), err)
        self.assertIn("x:digimon/a", [l for l in err.splitlines() if l.startswith("learners: ")][0].split(", "))

    @unittest.skipUnless(os.path.isfile(DISC), "needs the disc image")
    def test_own_slot_past_the_model_is_dropped(self):
        """AGUM.MMD holds 8 moves, the finisher kept last: a pack move at moves[7] is dropped with the moves past 7,
        named, and has no slot of its own, so the first clause does not hold (its animation, Spit Fire, is not in the
        list, so the second does not either). At moves[6] it is kept and learnable."""
        def learners(moves):
            code, out, err = self.run_pack(digimons={"a": digimon(moves=moves)}, extra=("--disc", DISC))
            self.assertEqual(code, 0, (out, err))
            line = [l for l in err.splitlines() if l.startswith("learners: x:move/frost_spit: ")]
            return out, line[0].split(": ", 2)[2].split(", ") if line else []
        out, who = learners('[0, 4, 5, 3, 43, 41, "x:move/frost_spit"]')
        self.assertEqual(out, [])
        self.assertIn("x:digimon/a", who)
        out, who = learners('[0, 4, 5, 3, 43, 41, 1, "x:move/frost_spit"]')
        self.assertEqual(out, ["warning: x:digimon/a: moves: its model has animations for 8 moves, but it lists 8 and "
                               "the finisher; the game drops the moves past 7 and keeps the finisher last; dropped "
                               "pack moves (no slot of their own): x:move/frost_spit"])
        self.assertNotIn("x:digimon/a", who)

    def run_digimon(self, text, effect=False):
        """Pack x with move frost_spit and Digimon a (text), a finisher.efe beside it when effect."""
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"x": (pack_toml("x"), {"frost_spit": MOVE_TOML})}, sub="moves", file="move.toml")
            d = os.path.join(tmp, "x", "digimon", "a")
            os.makedirs(d)
            with open(os.path.join(d, "digimon.toml"), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            if effect:
                with open(os.path.join(d, "finisher.efe"), "wb") as f:
                    f.write(bytes(0x400))
            return run(CHECK, "check", tmp)

    def test_pack_move_refused_as_finisher(self):
        """Until a phase supports it, a pack move is no finisher, stand_in, numbers key or starter move."""
        pm = '"x:move/frost_spit"'
        no_fin = re.sub(r"(?m)^finisher = .*\n", "", digimon())
        table = '[finisher]\neffect = "finisher.efe"\nname = "Fire Claw"\n%s\n'
        for text, effect, field in (
                (digimon(finisher=pm), False, "finisher"),
                (no_fin + "\n" + table % ("stand_in = %s\n[finisher.numbers]\n" % pm + NUMBERS), True,
                 "finisher.stand_in"),
                (no_fin + "\n" + table % ("numbers = %s\nstand_in = \"stock:move/blaze_blast\"\n" % pm), True,
                 "finisher.numbers"),
                (digimon(starter="true", moves='["x:move/frost_spit", 0, 4]'), False, "starter"),
                (re.sub(r"(?m)^starter = .*\n", "", digimon(moves='[2, 0, "x:move/frost_spit"]')) +
                 "\n[starter]\nmove = %s\n" % pm, False, "starter.move")):
            code, out, err = self.run_digimon(text, effect)
            self.assertEqual(code, 1, (field, out, err))
            self.assertEqual(len(out), 1, (field, out))
            self.assertTrue(out[0].startswith("x/digimon/a/digimon.toml:%s: " % field), (field, out))
            self.assertIn("pack move", out[0])

    def test_stock_effect_lists_bounds(self):
        """content_stock_effect_lists: an unknown move, a negative one, and no disc are all false."""
        code, out, err = run(CHECK_TEST, "efe-bounds")
        self.assertEqual((code, out), (0, ["1 0 1 0 0 0 0 0"]), err)

    def test_move_pick(self):
        """content_move_pick (content_move_lend.h): the fight lend's pool (0x00-0x39 less 0x15, 0x1E, 0x22, 0x29,
        0x2A, 0x2D, 0x2C, 0x30, 0x37, 0x39) less the equipped techniques, lowest first. content_check_test move-pick
        <hex ids, comma-separated, or -> <n> prints the count found, then the numbers in hex."""
        pool = [m for m in range(0x3A) if m not in (0x15, 0x1E, 0x22, 0x29, 0x2A, 0x2D, 0x2C, 0x30, 0x37, 0x39)]
        all_but_two = ",".join("%x" % m for m in pool[:-2])
        for equipped, n, want in (("-", "3", "3 0 1 2"),
                                  (",".join("%x" % m for m in range(0x15)), "3", "3 16 17 18"),
                                  (all_but_two, "3", "2 %x %x" % tuple(pool[-2:]))):
            self.assertEqual(run(CHECK_TEST, "move-pick", equipped, n)[:2], (0, [want]), (equipped, n))

    def test_efe_types_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            for lists, want in (([[3, 7], [5]], "3 5 7"), ([[200]], ""), ([], "")):
                path = os.path.join(tmp, "e.efe")
                with open(path, "wb") as f:
                    f.write(efe_with_lists(*lists))
                self.assertEqual(run(CHECK_TEST, "efe-types", path)[1], [want])


def anim_mmd(slots=8, loop=None, empty=None, bones=4):
    """tmd_mmd's layout with animations tickAnimation can play (src/main/anim.c:276-340) for a Digimon of bones bones:
    each entry a one-shot (frameCount 10, the header startAnimation reads, then a key frame at 11, never reached);
    entry loop instead loops forever (a 0x1000 loop of count 0xFF closed by a 0x2000 at frame 10), entry empty is 0."""
    tmd = struct.pack("<3I", 0x41, 0, 3) + bytes(28 * 3)
    n = 0x2E + slots
    head = struct.pack("<H", 10) + bytes(2 * 6 * (bones - 1))
    once, forever = head + struct.pack("<H", 0x000B), head + struct.pack("<4H", 0x10FF, 0x0001, 0x200A, 0x0001)
    entries = [0 if i == empty else 4 * n + (len(once) if i == loop else 0) for i in range(n)]
    return struct.pack("<II", 8, 8 + len(tmd)) + tmd + struct.pack("<%dI" % n, *entries) + once + forever


class SleepAnim(unittest.TestCase):
    """sleep_anim (docs/CONTENT.md): the entry of its model's animation table the Digimon plays when put to bed, in
    place of 11. It must exist and end: bedtime waits for its end with the clock stopped. A synthetic model file of
    N = 0x2E + 8 entries (anim_mmd, 4 bones as FILE_MODEL's skeleton), or a stock model's table read from the disc
    (AGUM.MMD: 54, GAME.md 11.2; its entries 0-4 are idles and walks, which loop)."""
    WHERE = "s/digimon/a/digimon.toml:sleep_anim: "

    @staticmethod
    def pack(anim, model=FILE_MODEL, ov="", mmd=None):
        """content_check over pack s, Digimon a with sleep_anim = anim (None: no line) on the given model (model.mmd:
        anim_mmd() unless given), pack.toml lines ov: (code, stdout lines)."""
        text = digimon(model=model, lifespan="360" + ("" if anim is None else "\nsleep_anim = %d" % anim))
        with tempfile.TemporaryDirectory() as tmp:
            write_packs(tmp, {"s": (pack_toml("s", ov), {"a": text})})
            with open(os.path.join(tmp, "s", "digimon", "a", "model.mmd"), "wb") as fh:
                fh.write(anim_mmd() if mmd is None else mmd)
            return run(CHECK, "check", tmp)[:2]

    def test_sleep_anim_ok(self):
        self.assertEqual(self.pack(0x2E + 8 - 1), (0, []))     # N - 1, the table's last entry

    def test_sleep_anim_out_of_table(self):
        self.assertEqual(self.pack(0x2E + 8), (1, [self.WHERE + "'model.mmd' has 54 animations (0 to 53): no entry "
                                                   "54"]))

    def test_sleep_anim_loops_forever(self):
        """An entry that loops forever (an idle or a walk) is refused; the same table's one-shot entries load."""
        self.assertEqual(self.pack(53, mmd=anim_mmd(loop=53)),
                         (1, [self.WHERE + "'model.mmd''s animation 53 loops forever (an idle or a walk): sleep_anim "
                                           "must name a one-shot animation, as bedtime waits for its end"]))
        self.assertEqual(self.pack(52, mmd=anim_mmd(loop=53)), (0, []))

    def test_sleep_anim_empty_entry(self):
        self.assertEqual(self.pack(12, mmd=anim_mmd(empty=12)),
                         (1, [self.WHERE + "'model.mmd''s animation 12 is empty or cannot be read"]))

    def test_sleep_anim_last_in_the_file(self):
        """The file's last animation, closed by its 0x0000 word as the file's last two bytes (the 1.5 Angewomon model's
        animation 56), ends: that word's frame 0 never comes, so tickAnimation plays to frameCount
        (src/main/anim.c:348-354). Cut inside its key frame, it cannot be read."""
        last = struct.pack("<H", 10) + bytes(2 * 6 * 3) + struct.pack("<5H", 0x0001, 0xC001, 5, 0x0100, 0x0000)
        mmd = bytearray(anim_mmd())
        table = struct.unpack_from("<I", mmd, 4)[0]
        struct.pack_into("<I", mmd, table + 4 * 53, len(mmd) - table)
        self.assertEqual(self.pack(53, mmd=bytes(mmd + last)), (0, []))
        self.assertEqual(self.pack(53, mmd=bytes(mmd + last[:-4])),
                         (1, [self.WHERE + "'model.mmd''s animation 53 is empty or cannot be read"]))

    def test_sleep_anim_ends_before_the_next(self):
        """A one-shot that another animation follows ends at its 0x0000 whatever comes next: the next animation's header
        and endless loop, with or without 0xCDCD padding first. The walk before 2026-12-07 read on through them both
        times and said "loops forever" (checked with a Python mirror of both walks)."""
        head = struct.pack("<H", 10) + bytes(2 * 6 * 3)
        once = head + struct.pack("<5H", 0x0001, 0xC001, 5, 0x0100, 0x0000)
        forever = head + struct.pack("<4H", 0x10FF, 0x0001, 0x200A, 0x0001)
        for pad in (b"", b"\xCD\xCD"):
            mmd = bytearray(anim_mmd())
            table = struct.unpack_from("<I", mmd, 4)[0]
            struct.pack_into("<I", mmd, table + 4 * 52, len(mmd) - table)
            struct.pack_into("<I", mmd, table + 4 * 53, len(mmd) + len(once) + len(pad) - table)
            mmd = bytes(mmd + once + pad + forever)
            self.assertEqual(self.pack(52, mmd=mmd), (0, []), pad)
            self.assertEqual(self.pack(53, mmd=mmd)[0], 1, pad)   # the next one does loop

    def test_sleep_anim_offset_past_the_file(self):
        """An entry whose offset is near 0xFFFFFFFF (offset + 2 would wrap in 32 bits) is refused, never read."""
        mmd = bytearray(anim_mmd())
        table = struct.unpack_from("<I", mmd, 4)[0]
        struct.pack_into("<I", mmd, table + 4 * 12, 0xFFFFFFFE)
        self.assertEqual(self.pack(12, mmd=bytes(mmd)),
                         (1, [self.WHERE + "'model.mmd''s animation 12 is empty or cannot be read"]))

    def test_sleep_anim_range(self):
        code, out = self.pack(256)
        self.assertEqual(code, 1)
        self.assertTrue(len(out) == 1 and out[0].startswith(self.WHERE), out)

    def test_unreadable_model(self):
        mmd = bytearray(tmd_mmd())
        mmd[4:8] = struct.pack("<I", len(mmd))                 # the table's offset past the file: its TMD still reads
        self.assertEqual(self.pack(11, mmd=bytes(mmd)), (1, [self.WHERE + "the animation table of 'model.mmd' cannot "
                                                             "be read"]))

    def test_oversized_model_is_the_model_check_alone(self):
        """sleep_anim is checked only once the model passed its own asset check: an oversized model file is refused
        there, once, and never read for its table."""
        code, out = self.pack(0x2E + 8, mmd=tmd_mmd() + bytes(0x18800))   # past its table too: not said
        self.assertEqual(code, 1)
        self.assertEqual(len(out), 1, out)
        self.assertTrue(out[0].startswith("s/digimon/a/digimon.toml:model: 'model.mmd' is "), out)

    @unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s to read AGUM.MMD's table from" % DISC)
    def test_stock_model(self):
        self.assertEqual(self.pack(53, model='"stock:model/agum"'), (0, []))
        self.assertEqual(self.pack(12, model='"stock:model/agum"'), (0, []))
        self.assertEqual(self.pack(54, model='"stock:model/agum"'),
                         (1, [self.WHERE + "'stock:model/agum' has 54 animations (0 to 53): no entry 54"]))
        self.assertEqual(self.pack(0, model='"stock:model/agum"'),
                         (1, [self.WHERE + "'stock:model/agum''s animation 0 loops forever (an idle or a walk): "
                                           "sleep_anim must name a one-shot animation, as bedtime waits for its end"]))

    def test_override_of_a_pack_digimon(self):
        """An override is checked on the merged fields: the model the entry draws with."""
        ok = '[override."s:digimon/a"]\nsleep_anim = 53\n'
        self.assertEqual(self.pack(None, ov=ok), (0, []))
        bad = '[override."s:digimon/a"]\nsleep_anim = 54\n'
        self.assertEqual(self.pack(None, ov=bad), (1, ['s/pack.toml:override."s:digimon/a".sleep_anim: \'model.mmd\' '
                                                      "has 54 animations (0 to 53): no entry 54"]))
        smaller = '[override."s:digimon/a"]\nmodel = "m2.mmd"\n'   # the entry's sleep_anim against the new model
        with tempfile.TemporaryDirectory() as tmp:
            text = digimon(model=FILE_MODEL, lifespan="360\nsleep_anim = 50")
            write_packs(tmp, {"s": (pack_toml("s", smaller), {"a": text})})
            with open(os.path.join(tmp, "s", "digimon", "a", "model.mmd"), "wb") as fh:
                fh.write(anim_mmd())
            with open(os.path.join(tmp, "s", "m2.mmd"), "wb") as fh:
                fh.write(tmd_mmd(slots=2))
            code, out = run(CHECK, "check", tmp)[:2]
        self.assertEqual((code, out), (1, ['s/pack.toml:override."s:digimon/a".model: \'m2.mmd\' has 48 animations (0 '
                                           "to 47): no entry 50 (sleep_anim)"]))

    @unittest.skipUnless(os.path.isfile(DISC), "no stock disc at %s: a stock Digimon's own model" % DISC)
    def test_override_of_a_stock_digimon(self):
        """A stock Digimon keeps its own model (Agumon's AGUM.MMD), whatever an override names."""
        code, out = load({"s": (pack_toml("s", '[override."stock:digimon/agumon"]\nsleep_anim = 53\n'), {})})[:2]
        self.assertEqual((code, out), (0, []))
        ov = '[override."stock:digimon/agumon"]\nmodel = "stock:model/mame"\nsleep_anim = 54\n'
        code, out = load({"s": (pack_toml("s", ov), {})})[:2]
        self.assertEqual((code, out), (1, ['s/pack.toml:override."stock:digimon/agumon".sleep_anim: \'stock:model/agum'
                                           "' has 54 animations (0 to 53): no entry 54"]))


class TestTypes(unittest.TestCase):
    """test_widget exists only in content_check_test: the registry is type-generic."""

    def test_widget_validated(self):
        code, out, _ = check("widget", CHECK_TEST)
        self.assertEqual(code, 1)
        self.assertEqual(out, ["w/test_widget/one/widget.toml:count: 99 is out of range 0..9"])

    def test_widget_keys_overrides_text(self):
        """Keys, overrides and the font check are the registry's, not Digimon's."""
        w = 'format = 1\nlabel = "%s"\ncount = 1\nfriend = "%s"\n'
        code, out, err = load({"w": (pack_toml("w", '[override."w:test_widget/a"]\ncount = 2\n'),
                                     {"a": w % ("A", "w:test_widget/b"), "b": w % ("B", "w:test_widget/a"),
                                      "c": w % ("C", "w:test_widget/none"), "d": w % ("D\u00e9", "w:test_widget/a")})},
                              exe=CHECK_TEST, sub="test_widget", file="widget.toml")
        self.assertEqual(out, ["w/test_widget/d/widget.toml:label: the game's font cannot draw '\u00e9' (U+00E9)",
                               "w/test_widget/c/widget.toml:friend: unknown key 'w:test_widget/none'"])
        self.assertIn("  w:test_widget/a\n  w:test_widget/b\n  override w:test_widget/a count\n", err)

    def test_widget_schema_only_in_test_build(self):
        code, out, _ = run(CHECK_TEST, "schema", "test_widget")
        self.assertEqual(code, 0)
        json.loads("\n".join(out))
        code, _, _ = run(CHECK, "schema", "test_widget")
        self.assertNotEqual(code, 0)


class StockNames(unittest.TestCase):
    """tools/stock_names.py is the one Python copy of content_stock.cpp key_names (gen_factory, dw15_scratch use it)."""

    def test_the_tables_match_content_check(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import stock_names
        _, out, _ = run(CHECK, "stock-keys")
        text = "\n".join(out)
        for table, title, kind in (("STOCK_DIGIMON", "Digimon", "digimon"), ("STOCK_MOVES", "Moves", "move"),
                                   ("STOCK_ITEMS", "Items", "item")):
            part = text.split("### " + title)[1].split("###")[0]
            rows = re.findall(r"(?m)^\| (\d+) \| `stock:%s/([^`]+)` \|$" % kind, part)
            self.assertEqual(stock_names.keys(table), [k for _, k in rows], table)
            self.assertEqual([int(r) for r, _ in rows], list(range(len(rows))), table)

    def test_the_suffixed_name_is_taken(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import stock_names
        # key_names inserts the suffixed key: the fourth "a_b_1" meets the second's suffix and is suffixed again.
        # (Adding the base key instead would hand out "a_b_1" twice.) Bytes, as the C++ sees them: a quote escaped in
        # the .inc, and each byte of a UTF-8 letter, become '_'.
        self.assertEqual(stock_names.key_names([b"A b", b"a_b", b"a.b", b"a_b_1", b"", b'X"Y', "é".encode()]),
                         ["a_b", "a_b_1", "a_b_2", "a_b_1_3", "_4", "x_y", "__"])


if __name__ == "__main__":
    unittest.main()
