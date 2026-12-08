#!/usr/bin/env python3
"""Release gate: can the package a player downloads actually be built?

Why this exists. Releases 0.1.6, 0.2.0 and 0.3.0 all shipped a setup package
that could not build AT ALL. The packager staged the framework with
`--exclude 'generated'`; a bare name matches at every depth, so as well as
dropping psxrecomp/generated/ (recompiled OpenBIOS C, correctly excluded) it
dropped lib/rabbitizer/include/generated/ -- 21 headers that are checked-in
SOURCE. Every player's build died on the first file:

    RabbitizerInstrId.h:16: fatal error: 'generated/InstrId_enum.h' file not found

and the launcher surfaced only "psxrecomp generate failed (exit 1)". Nothing in
the release process looked at the package as a compiler sees it, so three
releases went out before a player reported it.

Checks, cheap first (plus a mod-payload check: under mods/preloaded/packages only
manifests ship, and the few allowed files, the Digimon World 1.5 BPS, the Hidden
Glade's, the Abandoned Factory's and the Black Market's map folders,
must match their hashes):

  headers  Every quoted #include in the staged framework's C/C++ resolves to a
           file that is actually in the package. This is the check that would
           have caught the bug, in about a second.

  packs    No packs folder ships (packs/, mods/packs/): the content test pack
           packs/dw.test is debug only, copied into a debug build's mods/packs by
           tools/verify_content.py for one run. Its repo copy must hold stock
           keys only, no game data (TOML, synthetic item icons, and each test
           screen's text script.txt).

  test hooks No staged binary (.exe, .dll) holds the test-only debug verbs
           `content move test add`, dw_move_add_test, `content select test` or the item
           verbs (`content item give`, `content item icon`): they are compiled only
           with -DDW_TEST_HOOKS=ON (DEVELOPING.md), never into a release.

  disc art No chart icon cache ships (chart-icons-*.bin, anywhere): the game
           cuts the evolution chart's icons from the player's own disc and keeps
           them beside their memory cards (content/content_icons.h). One left in
           a build folder by a test run is the disc's art, not ours to ship.

  build    (--build) Configure and compile the recompiler FROM THE STAGED TREE
           in a scratch directory. Slower, and the only thing that proves the
           package builds rather than merely looks complete.

Usage:
    py -3.12 tools/verify_setup_package.py dist/stage-setup-windows-x64
    py -3.12 tools/verify_setup_package.py dist/digimon-world-0.4.0-windows-x64.zip
    py -3.12 tools/verify_setup_package.py <path> --build
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
INCLUDE_RE = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.M)
SRC_EXT = (".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".hxx", ".inc")

# Directories a compiler is given with -I when building the recompiler. Read
# from the staged CMakeLists where possible; this is the fallback, and also the
# set used to decide whether an unresolved include is real.
DEFAULT_ROOTS = (
    "psxrecomp/recompiler/src",
    "psxrecomp/recompiler/include",
    "psxrecomp/recompiler/lib/rabbitizer/include",
    "psxrecomp/recompiler/lib/rabbitizer/cplusplus/include",
    "psxrecomp/recompiler/lib/fmt/include",
    "psxrecomp/runtime/include",
)

# Files whose absence is individually fatal. Kept short on purpose: the include
# scan is the general check, and a canary list that tries to be exhaustive just
# rots. These are the ones a regression has actually reached.
CANARIES = (
    "psxrecomp/recompiler/lib/rabbitizer/include/generated/InstrId_enum.h",
    "psxrecomp/recompiler/lib/rabbitizer/include/generated/InstrId_Names_array.h",
    "psxrecomp/recompiler/lib/rabbitizer/include/generated/"
    "InstrDescriptor_Descriptors_array.h",
    "psxrecomp/recompiler/lib/rabbitizer/cplusplus/include/generated/"
    "UniqueId_enum_class.hpp",
    "psxrecomp/psxrecomp_cli.py",
    # Local rewind's snap ring (psxrecomp submodule lib/retcomm-rbengine).
    # Without it CMake only warns and builds the game with Rewind silently
    # left out -- how 0.4.0 shipped, while the README promised F8 rewind.
    "psxrecomp/lib/retcomm-rbengine/src/snap/rbe_snap_ring.c",
    "psxrecomp/lib/retcomm-rbengine/include/retcomm_rbengine/snap_ring.h",
)


def load_tree(path, full=False):
    """-> (root_dir, set_of_relative_posix_paths, cleanup_callable)."""
    if os.path.isdir(path):
        rel = set()
        for dirpath, _dirs, files in os.walk(path):
            for fn in files:
                full = os.path.join(dirpath, fn)
                rel.add(os.path.relpath(full, path).replace(os.sep, "/"))
        return path, rel, lambda: None

    if not zipfile.is_zipfile(path):
        sys.exit("not a directory and not a zip: %s" % path)

    tmp = tempfile.mkdtemp(prefix="pkgverify-")
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        # Only the framework's source is needed for the header check; a full
        # extract of ~1800 files is wasted IO on a tight disk. The BUILD check
        # needs everything -- the .cmake helpers, fmt's support modules -- and
        # a sources-only extract fails configure with a misleading 'include
        # could not find requested file', which read as a broken package once.
        z.extractall(tmp, members=names if full else
                     [n for n in names
                      if n.lower().endswith(SRC_EXT)
                      or n.endswith("CMakeLists.txt")])
    return tmp, set(names), lambda: shutil.rmtree(tmp, ignore_errors=True)


def include_roots(root, present):
    roots = [r for r in DEFAULT_ROOTS if any(p.startswith(r + "/")
                                             for p in present)]
    return roots


# Quoted includes that legitimately resolve to nothing in the SOURCE package.
GENERATED_AT_BUILD = ("psxrecomp_baked_codegen_hash.h",)
QUOTED_SYSTEM = ("stdio.h", "stdlib.h", "string.h", "assert.h", "stdint.h",
                 "stdbool.h", "math.h", "time.h")


def is_scanned(rel):
    """Files the recompiler build actually compiles.

    Vendored libraries ship their own test suites, and those pull in gtest,
    gmock and absl headers that are not vendored and never will be -- fmt's
    test/ alone accounts for 49 unresolved includes. Scanning them turns a
    gate that must be trusted into 70 lines of noise around the 21 that
    matter, so skip any test tree inside lib/.
    """
    if not rel.startswith("psxrecomp/recompiler/"):
        return False
    if not rel.lower().endswith(SRC_EXT):
        return False
    parts = rel.split("/")
    if "lib" in parts:
        after = parts[parts.index("lib"):]
        if any(p in ("test", "tests", "support", "benchmark", "doc", "docs")
               for p in after):
            return False
    return True


def check_headers(root, present):
    """Every quoted include in the staged framework resolves inside it."""
    roots = include_roots(root, present)
    # Every suffix a quoted include could name, for the fallback below.
    by_suffix = set()
    for p in present:
        parts = p.split("/")
        for i in range(len(parts)):
            by_suffix.add("/".join(parts[i:]))
    missing = {}
    scanned = 0
    for rel in sorted(present):
        if not is_scanned(rel):
            continue
        full = os.path.join(root, rel.replace("/", os.sep))
        if not os.path.exists(full):
            continue                      # zip mode: only sources extracted
        scanned += 1
        try:
            text = open(full, "r", encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        here = os.path.dirname(rel)
        for inc in INCLUDE_RE.findall(text):
            if inc.startswith(("..", "/")):
                continue                  # relative escapes: not our business
            if inc in GENERATED_AT_BUILD or inc in QUOTED_SYSTEM:
                continue
            cands = [os.path.normpath(os.path.join(here, inc)).replace(os.sep, "/")]
            cands += [r + "/" + inc for r in roots]
            if any(c in present for c in cands):
                continue
            # Fall back to "does this file exist ANYWHERE in the package".
            # The question this gate answers is whether the packager DELETED
            # something, not whether the include path is spelled right -- and
            # -I roots vary per vendored library (rabbitizer alone resolves
            # tables/*.inc against lib/rabbitizer/tables/). Suffix matching
            # gets the deletion answer right without a hand-kept root list
            # that would silently rot.
            if inc in by_suffix:
                continue
            missing.setdefault(inc, []).append(rel)
    return scanned, missing


def check_canaries(present):
    return [c for c in CANARIES if c not in present]


# The only non-manifest files allowed under mods/preloaded/packages, by exact path and
# SHA-256: the Digimon World 1.5 author's own BPS (in the 1.5 Digimon toggle's package), the SIL OFL texts its
# Chinese glyphs (Ark Pixel, Cubic 11) require alongside them, and the new maps' folders and
# files, this port's own maps and art (tools/gen_newmap.py, gen_factory.py and gen_market.py write
# them and copy no byte of the game: refresh these hashes when they regenerate them).
# Anything else there is a payload nobody reviewed for redistribution, so it
# fails the gate.
MOD_PAYLOADS = {
    "mods/preloaded/packages/dw.dw15digimon/1.0.0/assets/digimon_world_1_5_test1.bps":
        "be45b36408f473da7200bcf0b120b634521d43ad1fe51e885439db0bc2cd0efe",
    "mods/preloaded/packages/dw.dw15digimon/1.0.0/licenses/LICENSE-OFL-ArkPixel.txt":
        "3ab41567e68e3988ba1ef16dd2644eca95ca5648ea12e7d46e6287fc0bbe5aee",
    "mods/preloaded/packages/dw.dw15digimon/1.0.0/licenses/LICENSE-OFL-Cubic11.txt":
        "2b6e5938e5cffa0b9e183bd05f8c363e174e7ebed1a0556e2855fd1707fa2188",
    # the Hidden Glade's folder, the pack dw.glade (tools/gen_newmap.py)
    "mods/preloaded/packages/dw.newmaps/1.0.0/glade-pack/pack.toml":
        "9d3b6df36405ba6e757b25bdc625f2a34c7808fac1aa07edcf9b6c2ab2b64442",
    "mods/preloaded/packages/dw.newmaps/1.0.0/glade-pack/maps/glade/map.toml":
        "85e58e3497124e1d444b83477dfec5ba472c56cf087ed282179707200427b42b",
    "mods/preloaded/packages/dw.newmaps/1.0.0/glade-pack/maps/glade/script.txt":
        "9ba9e0c7613832ff0fc9b99ea50fb466b73fcdc47dfa63c11e27ce6157bcd15d",
    "mods/preloaded/packages/dw.newmaps/1.0.0/glade-pack/maps/glade/screen.map":
        "0fee13690f820273280fa44b3e7845bbbb52fff48fa7da625599b6dcdbef4210",
    "mods/preloaded/packages/dw.newmaps/1.0.0/glade-pack/maps/glade/screen.tfs":
        "808b81e736b6705d437439020fb80726e184ab3cf74c8e994c00babc2c6c30c9",
    # the Abandoned Factory's folder, the pack dw.factory (tools/gen_factory.py)
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/pack.toml":
        "cc04295fada01efd394d6f288cb014d039ac67bb4db8e5a5a13036cfc6c14b74",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac1/map.toml":
        "a495409be07a42f8dd4378d07bdeb58f8d8905e24bab2b325e5847a5734b17c9",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac1/script.txt":
        "49fc567cf143d818ab2668b5aa2a93d41fe8ec2d12f39f25fe8be8de668c4542",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac1/screen.map":
        "e837f4ca8109754180f8066f32fc8c26b261e28073b610595fa24c7a9cfb6fdc",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac1/screen.tfs":
        "b49fdb4268e7765849a0163ac60dd4e854d8bd4387599ef4c2d4aec3fcd4f2d2",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac2/map.toml":
        "f4dd0dfa85e42f6f7729e993de66edd6d4ba2e322c4f01f28d9dac3cf984cb09",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac2/script.txt":
        "7d3a108574970d227abf1f0be3ee3a7103664dbb8b2d003e2761c71c482d92b0",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac2/screen.map":
        "7c876761d5f5d515e5cad7c27d343598783774454ab416ac20d3751a7bc008b8",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac2/screen.tfs":
        "af4a81ea5adb909d601a012a7b270fa43fc7e59ab9a0e51ac14b2959ea792416",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac3/map.toml":
        "ad6fb84fe7c09d77e63b825d9fd1cde2e7ca275277267f249e56cab8244117a1",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac3/script.txt":
        "7dce5fa5929e6eeb0b5d77606499493b45bac248e8e84178f0789e9c462215a1",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac3/screen.map":
        "779b16f5db96c7245edb1b98566fbff14d084c07998efc6723e6311dd1e4bf99",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac3/screen.tfs":
        "78274aea205437037fc27e7f611d98c5040abf953f4d734b4c8b0a9c6c3a2771",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac4/map.toml":
        "1963e64d4514cd62bc1699c11874fedb2114da2b1255459049cbf96255d5b52e",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac4/script.txt":
        "2c4f1524bb0fbcc8e4181b5fa481aece9d2f5ae026de78bd709a23e12b7b0811",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac4/screen.map":
        "0283a6ff85cda57570705937255650bd82ce027dd5045d4947ccacf359fcb4c2",
    "mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac4/screen.tfs":
        "c3e2eec9750031a46a63f04482b27a538cc7f47ee9dbfa863c374509743c08b3",
    # the Black Market's folder, the pack dw.market (tools/gen_market.py)
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/pack.toml":
        "d3c304bc375cb902f40833e4a31b4941f13ec3547810add007f40f70b599f4b9",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd1/map.toml":
        "791a4f6c2e7c65e8515cd4a3e564e8ddc639b7fbf78384278e72fd11d8f3c9d1",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd1/script.txt":
        "af05abb928427229392c43724be82bda7516464cdc9479ec689629d22925f3f7",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd1/screen.map":
        "a451b8a5abb1f17e22133520c3267995ae7746d50ec95634a48048cd008521f5",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd1/screen.tfs":
        "22ea56dd77e8cc9d91c70daa9bedea686b7528ce1550e2e69eb2eb0cd5ac560e",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd2/map.toml":
        "5d166b69525f44b7159d829108c4cd44533b3dd773b9b122cf6ed3184624b8b6",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd2/script.txt":
        "62348b6189055c284db2edddb29391b08ea52c0780c36b47642c8c05ef0b9d6c",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd2/screen.map":
        "1ecad2bf6adeeabbc83d774e250f352541941ff9f71a14fd4e8a1b36ebceba56",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd2/screen.tfs":
        "cdcc8850764bdb07aa8c24c6c9516becc263efbf12b19539dddac4af024b8a13",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd3/map.toml":
        "c1811508dff759de79d69aed47b01316a59143907b8cfa304776af052d61d343",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd3/script.txt":
        "80dae81b140c36088e5be855a8a91d63241b50a79bc60fbd43fd5ac6efdad198",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd3/screen.map":
        "f007461987a106a21a2c2a55eae5d26b195f165913fe9253a6bee5db87920560",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd3/screen.tfs":
        "cbc69cd59d3d6629787d395451b3aa19a82437377c4738d636c76ef4f1892911",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd4/map.toml":
        "922da75845582427ab8c742da66dd20ee2fc22c1ee7c1f516facdf45d3cd7222",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd4/script.txt":
        "df17d58726ce5bf6f8890edea55fc6d9a50e1e95b8eef1be6bc46b9538cd37e3",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd4/screen.map":
        "246785cf2bb996239e51d9c6c01692a53f7bde5088d8f3cc788b7e1e810a2fe2",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd4/screen.tfs":
        "de4eb2f056333b25fcede0a9d5be7a93360eb22dd0b5548b4c193d80619ea311",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmbr1/map.toml":
        "95089c472661b151641770219afbd1a384a767fb63837d5b5575cabf95a214fe",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmbr1/script.txt":
        "615ccc783b10a3b82cdd05e313fda13b97ffc3efc65f109b33473ec1b4ac3efb",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmbr1/screen.map":
        "3b3f0ceec8c163c9d5c645a328a6a9e245c159b7a00164d76927f616f3f9e462",
    "mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmbr1/screen.tfs":
        "84a10f07d6226465af3579d9c9282d8103f089da5ce5b719451b939ab1759656",
}


def check_mod_payloads(package, root, present):
    """-> list of problems with files under mods/preloaded/packages."""
    bad = []
    for rel in sorted(present):
        if not rel.startswith("mods/preloaded/packages/") or rel.endswith("/manifest.toml"):
            continue
        want = MOD_PAYLOADS.get(rel)
        if want is None:
            bad.append("unexpected mod payload  %s" % rel)
            continue
        if os.path.isdir(package):
            with open(os.path.join(root, rel), "rb") as f:
                data = f.read()
        else:
            with zipfile.ZipFile(package) as z:
                data = z.read(rel)
        if hashlib.sha256(data).hexdigest() != want:
            bad.append("mod payload hash mismatch  %s" % rel)
    for rel in MOD_PAYLOADS:
        # mods/preloaded/packages/<id>/<version>/manifest.toml
        manifest = "/".join(rel.split("/")[:5]) + "/manifest.toml"
        if manifest in present and rel not in present:
            bad.append("mod payload missing  %s" % rel)
    return bad


def is_utf8(data):
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def check_test_pack(present, repo=ROOT):
    """-> problems with the content test pack (docs/CONTENT.md, tools/verify_content.py).

    packs/dw.test is a debug-only tool: the harness copies it into a debug build's mods/packs for one run and removes
    it after. No package may carry it, nor any packs folder (the player's packs folder is theirs). The repo copy must
    hold keys only, no game data: .toml files whose model, texture and voice are stock keys, and synthetic item icons
    (check_tracked_assets.synthetic_icon: a 16 x 16 4-bit TIM in items/<name>/).
    """
    import tomllib
    from check_tracked_assets import synthetic_icon
    bad = ["pack folder in the package  %s" % rel for rel in sorted(present)
           if rel.startswith(("packs/", "mods/packs/")) or "/dw.test/" in rel]
    base = os.path.join(repo, "packs", "dw.test")
    if not os.path.isdir(base):
        return bad + ["no test pack at %s" % base]
    for dirpath, _dirs, files in os.walk(base):
        for name in files:
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, repo).replace(os.sep, "/")
            if not name.endswith(".toml"):
                with open(path, "rb") as f:
                    data = f.read(1 << 16)
                # a test screen's own map script (docs/CONTENT.md: the test pack commits map.toml and script.txt)
                script = re.fullmatch(r"packs/dw\.test/maps/[^/]+/script\.txt", rel) and is_utf8(data)
                if not script and not synthetic_icon(rel, data):
                    bad.append("test pack holds a file that is not TOML (game data?)  %s" % rel)
                continue
            with open(path, "rb") as f:
                doc = tomllib.load(f)
            for field in ("model", "texture", "voice"):
                if field in doc and not str(doc[field]).startswith("stock:"):
                    bad.append("test pack %s is not a stock key  %s: %r" % (field, rel, doc[field]))
    return bad


def check_disc_art(present):
    """-> problems: a chart icon cache in the package (art cut from a player's disc, content/content_icons.h)."""
    return ["disc art in the package  %s" % rel for rel in sorted(present)
            if re.match(r"chart-icons-[0-9a-f]+\.bin(\.tmp)?$", rel.rsplit("/", 1)[-1])]


# The test-only debug verbs (dw_content.cpp, dw_moves.cpp under #ifdef DW_TEST_HOOKS): the move verb's queued text and
# its function's name, the select verb's usage text, the item verbs' usage text. The sources and docs in the package name
# them too; only the binaries must not.
TEST_HOOK_MARKERS = (b"move test add", b"dw_move_add_test", b"select test <package>", b"item give <key>",
                     b"item icon <key|stock>")


def check_test_hooks(package, root, present):
    """-> problems: a staged binary built with DW_TEST_HOOKS on."""
    bad = []
    for rel in sorted(present):
        if not rel.lower().endswith((".exe", ".dll")):
            continue
        if os.path.isdir(package):
            with open(os.path.join(root, rel), "rb") as f:
                data = f.read()
        else:
            with zipfile.ZipFile(package) as z:
                data = z.read(rel)
        bad += ["test-only %r in  %s" % (m.decode(), rel) for m in TEST_HOOK_MARKERS if m in data]
    return bad


def check_project_sources(package, root, present):
    """-> problems with the game-side sources the staged CMakeLists.txt names.

    Every dw_*.c / .cpp / codegen_setup.c it lists (content/*.cpp too), plus every project file those
    include with quotes (recursively; beside the including file first), must be in the package AND in
    DEVELOPING.md's --project-file list, so the documented command cannot
    drift from the build. Includes that are not project files at the root are
    framework headers (checked by check_headers) and are skipped.
    """
    def read(rel):
        if os.path.isdir(package):
            with open(os.path.join(package, rel), "rb") as f:
                return f.read().decode("utf-8", "replace")
        with zipfile.ZipFile(package) as z:
            return z.read(rel).decode("utf-8", "replace")

    if "CMakeLists.txt" not in present:
        return ["CMakeLists.txt is not in the package"]
    cmake = read("CMakeLists.txt")
    need, todo = set(), ["codegen_setup.c"]
    todo += re.findall(r'CMAKE_CURRENT_SOURCE_DIR\}/([\w./]+\.c(?:pp)?)"', cmake)
    bad = []
    while todo:
        rel = todo.pop()
        if rel in need:
            continue
        need.add(rel)
        if rel not in present:
            bad.append("project source not in the package  %s" % rel)
            continue
        for inc in INCLUDE_RE.findall(read(rel)):
            here = os.path.dirname(rel)
            if here and "/" not in inc and here + "/" + inc in present:   # content/x.cpp's "x.h"
                inc = here + "/" + inc
            # A project file in a subfolder (content/dw_content_layout.inc) is named from the root, where every
            # dw_*.c lives; it is a project file when this checkout has it there.
            sub = "/" in inc and ".." not in inc and os.path.isfile(os.path.join(ROOT, inc))
            if ("/" not in inc or sub) and inc.endswith((".h", ".inc")):
                if inc in present:
                    todo.append(inc)
                elif sub or not (re.match(r"^(psx|mod_|cpu_|host_|pgxp|recomp_|interrupts|render_)", inc) or
                                 any(r + "/" + inc in present for r in DEFAULT_ROOTS)):   # a framework header
                    bad.append("project include not in the package  %s  <- %s" % (inc, rel))
    if "DEVELOPING.md" not in present:
        bad.append("DEVELOPING.md is not in the package")
    else:
        listed = set(re.findall(r"--project-file\s+(\S+)", read("DEVELOPING.md")))
        for rel in sorted(need - listed):
            bad.append("not in DEVELOPING.md's --project-file list  %s" % rel)
    return bad


def check_build(root):
    """Configure and build the recompiler from the staged tree."""
    src = os.path.join(root, "psxrecomp", "recompiler")
    if not os.path.isdir(src):
        return 1, "no psxrecomp/recompiler in the package (nothing to build)"
    if not shutil.which("cmake"):
        return 1, "cmake not on PATH; cannot run the build check"
    build = tempfile.mkdtemp(prefix="pkgbuild-")
    gen = ["-G", "Ninja"] if shutil.which("ninja") else []
    try:
        for stage, cmd in (
            # Tests off: a player's setup builds the emitters, never the test
            # suite, and two upstream interp tests do not link on mingw clang.
            ("configure", ["cmake", "-S", src, "-B", build,
                           "-DCMAKE_BUILD_TYPE=Release",
                           "-DBUILD_TESTING=OFF"] + gen),
            ("build", ["cmake", "--build", build]),
        ):
            p = subprocess.run(cmd, capture_output=True, text=True)
            if p.returncode != 0:
                tail = (p.stdout + p.stderr).strip().splitlines()[-25:]
                return p.returncode, "%s failed:\n    %s" % (
                    stage, "\n    ".join(tail))
        return 0, "recompiler configured and built from the staged tree"
    finally:
        shutil.rmtree(build, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("package", help="staged directory or the built .zip")
    ap.add_argument("--build", action="store_true",
                    help="also compile the recompiler from the staged tree")
    args = ap.parse_args()

    root, present, cleanup = load_tree(args.package, full=args.build)
    try:
        print("package: %s (%d files)" % (args.package, len(present)))

        gone = check_canaries(present)
        if gone:
            print("\nFAIL: required files are not in the package")
            for g in gone:
                print("   missing  %s" % g)

        scanned, missing = check_headers(root, present)
        print("\nscanned %d framework source files for quoted includes" % scanned)
        if missing:
            print("FAIL: %d include target(s) do not exist in the package"
                  % len(missing))
            for inc in sorted(missing):
                users = missing[inc]
                print('   #include "%s"  <- %d file(s), e.g. %s'
                      % (inc, len(users), users[0]))
        else:
            print("OK: every quoted include resolves inside the package.")

        payloads = check_mod_payloads(args.package, root, present)
        print("\nchecked mods/preloaded/packages for non-manifest files")
        if payloads:
            print("FAIL: mod packages carry files that must not ship as-is")
            for p in payloads:
                print("   " + p)
        else:
            print("OK: only manifests, plus the allowed Digimon World 1.5 BPS and font licences and the "
                  "new maps' files (Hidden Glade, Abandoned Factory, Black Market).")

        srcs = check_project_sources(args.package, root, present)
        print("\nchecked the game-side sources named by CMakeLists.txt")
        if srcs:
            print("FAIL: the package or its documented file list is incomplete")
            for b in srcs:
                print("   " + b)
        else:
            print("OK: every game-side source and project header is in the package and in DEVELOPING.md's list.")

        tests = check_test_pack(present)
        print("\nchecked that the content test pack (packs/dw.test, debug only) is not in the package")
        if tests:
            print("FAIL: the test pack or a packs folder would ship, or the test pack holds more than keys")
            for b in tests:
                print("   " + b)
        else:
            print("OK: no packs folder in the package; packs/dw.test holds stock keys only.")

        hooks = check_test_hooks(args.package, root, present)
        print("\nchecked that no staged binary carries the test-only debug verb (DW_TEST_HOOKS)")
        if hooks:
            print("FAIL: a binary was built with DW_TEST_HOOKS on")
            for b in hooks:
                print("   " + b)
        else:
            print("OK: no 'move test add', dw_move_add_test, 'select test' or item verb in any staged .exe or .dll.")

        art = check_disc_art(present)
        print("\nchecked that no art cut from a disc (a chart icon cache) is in the package")
        if art:
            print("FAIL: the package carries a player's disc art")
            for b in art:
                print("   " + b)
        else:
            print("OK: no chart-icons-*.bin in the package.")

        rc = 1 if (gone or missing or payloads or srcs or tests or hooks or art) else 0

        if args.build:
            print("\nbuilding the recompiler from the staged tree ...")
            brc, msg = check_build(root)
            print(("OK: " if brc == 0 else "FAIL: ") + msg)
            rc = rc or brc

        if rc == 0:
            print("\nPASS")
        else:
            print("\nFAILED -- do not publish this package.")
        return rc
    finally:
        cleanup()


if __name__ == "__main__":
    sys.exit(main())
