"""verify_dw15.py toggle, stale, convert_fault, dup_id, retired, stale_package: the launcher toggle dw.dw15digimon
and the retired 1.5 edition."""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dw15_verify_common import BOOT, N_DW15, TOGGLE_ON, Dead, dw15_listed, gen_dir, launch, next_port  # noqa: E402
from verify_content import PKG, ROOT, Run, folder_hash, install_packs, parity_checks                  # noqa: E402

TOGGLE_OFF = PKG("dw.dw15digimon", "dw15-digimon", False)   # as an untick persists it
FAULT_LBA = 166798                                    # ALLTIM row 114 (165772 + 114 * 9): the converter reads it
JUNK_PACK = 'format = 1\nid = "dw15"\nname = "junk"\nversion = "1.0.0"\ncontent_system = "1.0"\n'


def refused_launch(a, name, state, env=None):
    """A launch whose mod commit must fail (the process exits before its debug server answers): -> its game.log text,
    or None when the game started (shut down at once)."""
    next_port(a)
    try:
        r = Run(a, name, state, env=env, boot_timeout=BOOT)
    except Dead:
        with open(os.path.join(a.build, "verify_content", name, "game.log"), encoding="utf-8", errors="replace") as f:
            return f.read()
    r.g.shutdown()
    return None


def pack_state(a, d):
    return subprocess.run([os.path.join(a.build, "content_check_test.exe"), "dw15-state", d], capture_output=True,
                          text=True).stdout.strip()


def build_clean(a, d):
    """The pack as the converter builds it, made in a temp folder and copied to d."""
    from dw_tables import DEFAULT_BIN
    tmp = tempfile.mkdtemp(prefix="dw15pack_")
    try:
        out = os.path.join(tmp, "dw15")
        p = subprocess.run([os.path.join(a.build, "content_check.exe"), "convert-dw15", out, "--disc", DEFAULT_BIN,
                            "--dw15", a.dw15], capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError("convert-dw15: %s" % (p.stderr or p.stdout).strip())
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(out, d)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def files_of(d):
    """{relative path: bytes} of every file under d."""
    out = {}
    for dp, _dirs, names in os.walk(d):
        for n in names:
            p = os.path.join(dp, n)
            out[os.path.relpath(p, d).replace(os.sep, "/")] = open(p, "rb").read()
    return out


def check_on(r, a, label):
    """A toggle-on launch: built during preparation, listed at activation, its folder hash in the arena hash."""
    gen = gen_dir(a.build)
    rep = r.report()                          # written at activation, before the first frame
    n = dw15_listed(rep)
    r.check(n == N_DW15, "%s: the report lists dw15 from generated/dw15 with %d Digimon (%s)" % (label, N_DW15, n))
    log = open(r.log, encoding="utf-8", errors="replace").read()
    at, run = log.find("pack dw15 1.0.0 (generated/dw15)"), log.find("executing from PC")
    r.check(0 <= at < run, "%s: activation listed it before the game ran (game.log offsets %d < %d)" % (label, at, run))
    r.check("refused pack" not in rep and "problem:" not in rep, "%s: no pack refused, no problem" % label)
    prep = r.counters().get("content.dw15.prepare", 0)
    r.check(prep == 1, "%s: the preparer ran once (content.dw15.prepare %d)" % (label, prep))
    st = pack_state(a, gen)
    r.check(st == "fresh", "%s: the generated folder is fresh after preparation (%s)" % (label, st))
    want = folder_hash(gen, None)
    m = re.search(r"generated pack folder: (.+), folder sha256 ([0-9a-f]{64})", rep)
    r.check(bool(m) and os.path.normcase(os.path.normpath(m.group(1))) == os.path.normcase(gen) and m.group(2) == want,
            "%s: the report's generated folder and hash are the folder's folder_content_sha256 (%s, want %s)"
            % (label, m.groups() if m else None, want))
    h = re.search(r"registry hash ([0-9a-f]{16}), folder sha256 ([0-9a-f]{64}), arena hash ([0-9a-f]{16})", rep)
    if r.check(bool(h), "%s: the report has the arena hash line" % label):
        cat = int(h.group(1), 16).to_bytes(8, "little") + bytes.fromhex(h.group(2)) + bytes.fromhex(want)
        got = hashlib.sha256(cat).hexdigest()[:16]
        r.check(got == h.group(3), "%s: arena hash = sha256(registry || packs folder || generated folder) (%s, "
                "report %s)" % (label, got, h.group(3)))
    return rep


def plan_without_package(a):
    """mod_plan with no state and dw.dw15digimon taken out of the catalog (moved from <build>/mods/bundled to the run's
    folder and put back after)."""
    bundled = os.path.join(a.build, "mods", "bundled", "dw.dw15digimon")
    aside = os.path.join(a.build, "verify_content", "toggle_aside", "dw.dw15digimon")
    shutil.rmtree(os.path.dirname(aside), ignore_errors=True)
    os.makedirs(os.path.dirname(aside))
    os.replace(bundled, aside)
    try:
        r = launch(a, "toggle_no_package", "")
        try:
            return r.g.plan()
        finally:
            r.g.shutdown()
    finally:
        os.replace(aside, bundled)


def toggle(a):
    gen = gen_dir(a.build)
    plans = {}
    fails = []
    try:
        # 1. Off: no state, no mods/generated; and dw.dw15digimon out of the catalog. A package with no enabled feature
        # never enters the plan text (mod_packages.cpp resolve: has_enabled_feature), and only its entry could tell the
        # two apart: equal fingerprints say the toggle-off plan has no dw.dw15digimon entry.
        shutil.rmtree(os.path.dirname(gen), ignore_errors=True)
        plans["no_package"] = plan_without_package(a)
        r = launch(a, "toggle_no_generated", "")
        try:
            plans["none"] = r.g.plan()
        finally:
            r.g.shutdown()
        # ... and with a stale generated folder holding junk: parity's checks too. Stale dw15 output (its pack.toml
        # says [generated] by = "dw15_convert"): the only non-empty folder the converter replaces.
        os.makedirs(gen)
        open(os.path.join(gen, "pack.toml"), "w", newline="\n").write(JUNK_PACK + '[generated]\nby = "dw15_convert"\n')
        open(os.path.join(gen, "junk.bin"), "wb").write(os.urandom(4096))
        r = launch(a, "toggle_off", "")
        try:
            plans["off"] = r.g.plan()
            r.check(plans["off"] == plans["none"] == plans["no_package"], "off: mod_plan %s equals the one with no "
                    "mods/generated %s and the one without dw.dw15digimon in the catalog %s (no dw.dw15digimon entry)"
                    % (plans["off"][:16], plans["none"][:16], plans["no_package"][:16]))
            from dw_tables import DEFAULT_BIN, Disc
            parity_checks(r, argparse.Namespace(**dict(vars(a), roster=False)), Disc(DEFAULT_BIN))
            r.check("dw15" not in r.report(), "off: the report names no dw15")
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
        fails += r.fails
        r.finish("toggle off")

        # 2. On: built during preparation (the junk folder is stale), listed at activation.
        st = pack_state(a, gen)
        print("before the on launch the junk folder is %s" % st, flush=True)
        r = launch(a, "toggle_on", TOGGLE_ON)
        try:
            check_on(r, a, "on")
            plans["on"] = r.g.plan()
            r.check(plans["on"] != plans["off"], "on: mod_plan %s differs from off's %s"
                    % (plans["on"][:16], plans["off"][:16]))
            r.check(not os.path.exists(os.path.join(gen, "junk.bin")), "on: the junk file is gone (rebuilt)")
            r.check(r.wait_filled(), "on: dw.content filled the arena")
            r.f.enter()
            died = r.alive()
            r.check(died is None, "on: the game plays%s" % ("" if died is None else ": " + died))
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
        fails += r.fails
        r.finish("toggle on")

        # 3. Off again, the built folder left on disk.
        r = launch(a, "toggle_off_again", TOGGLE_OFF)
        try:
            plans["again"] = r.g.plan()
            r.check(plans["again"] == plans["off"], "off again: mod_plan %s equals off's %s"
                    % (plans["again"][:16], plans["off"][:16]))
            r.check("dw15" not in r.report(), "off again: the report names no dw15")
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
        fails += r.fails
        r.finish("toggle off again")
    except Exception as e:
        print("FAIL exception: %r" % (e,), flush=True)
        fails.append(repr(e))
    print("MEASURE mod_plan %s" % json.dumps(plans), flush=True)
    print("RESULT toggle: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


def stale(a):
    gen = gen_dir(a.build)
    build_clean(a, gen)
    clean = files_of(gen)
    mmd = sorted(k for k in clean if k.endswith("/model.mmd"))[0]
    b = bytearray(clean[mmd])
    b[100] ^= 0xFF
    open(os.path.join(gen, mmd), "wb").write(bytes(b))
    open(os.path.join(gen, "stray.txt"), "w").write("not the converter's\n")
    print("hand-edited %s and added stray.txt: %s" % (mmd, pack_state(a, gen)), flush=True)
    r = launch(a, "stale", TOGGLE_ON)
    try:
        check_on(r, a, "stale")
        now = files_of(gen)
        r.check(now.get("generated.sha256") == clean["generated.sha256"], "generated.sha256 equals the clean build's")
        r.check("stray.txt" not in now, "the stray file is gone")
        r.check(now == clean, "every file is the clean build's (%d files)" % len(clean))
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return r.finish("stale")


def convert_fault(a):
    gen = gen_dir(a.build)
    env = {"DW15_CONVERT_FAULT": str(FAULT_LBA)}
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)

    def left():
        return [s for s in ("", ".tmp", ".old") if os.path.exists(gen + s)]

    want = "cannot launch with selected mods: 1.5 Digimon: cannot read 1.5 sector %d" % FAULT_LBA
    # No pack: the commit fails naming the sector, and nothing is left behind.
    shutil.rmtree(os.path.dirname(gen), ignore_errors=True)
    log = refused_launch(a, "convert_fault_none", TOGGLE_ON, env)
    check(log is not None, "no pack: the commit is refused")
    check(log is not None and want in log, "no pack: the run's output says %r" % want)
    check(not left(), "no pack: no generated folder, .tmp or .old is left (%s)" % left())
    # A good pack stamped stale: the converter runs, fails, and leaves it byte-identical.
    build_clean(a, gen)
    toml = os.path.join(gen, "pack.toml")
    text = open(toml, encoding="utf-8").read()
    open(toml, "w", encoding="utf-8", newline="\n").write(re.sub(r"(?m)^converter_version = \d+$", "converter_version = 0", text))
    before = files_of(gen)
    print("stamped stale: %s" % pack_state(a, gen), flush=True)
    log = refused_launch(a, "convert_fault_stale", TOGGLE_ON, env)
    check(log is not None and want in log, "stale pack: the commit is refused saying %r" % want)
    check(files_of(gen) == before, "stale pack: byte-identical after the failure (%d files)" % len(before))
    check(left() == [""], "stale pack: no .tmp or .old is left (%s)" % left())
    for name in ("convert_fault_none", "convert_fault_stale"):
        p = os.path.join(a.build, "verify_content", name, "game.log")
        if os.path.exists(p):
            print("%s: %s" % (name, " | ".join(ln for ln in open(p, errors="replace").read().splitlines()
                                              if "cannot launch" in ln)), flush=True)
    print("RESULT convert_fault: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


def dup_id(a):
    gen = gen_dir(a.build)
    build_clean(a, gen)
    tmp = tempfile.mkdtemp(prefix="dw15mine_")
    try:
        open(os.path.join(tmp, "pack.toml"), "w", newline="\n").write(JUNK_PACK.replace("junk", "mine"))
        cleanup = install_packs(a, {"mine": tmp})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        r = launch(a, "dup_id", TOGGLE_ON)
        try:
            rep = r.report()
            r.check("refused pack mine (dw15 1.0.0)" in rep and "refused pack generated/dw15 (dw15 1.0.0)" in rep,
                    "both dw15 packs are refused")
            r.check("problem: mine/pack.toml:id: pack id 'dw15' is also used by: generated/dw15" in rep and
                    "problem: generated/dw15/pack.toml:id: pack id 'dw15' is also used by: mine" in rep,
                    "the problems name mine and generated/dw15")
            r.check(r.wait_filled(), "dw.content filled the arena")
            r.f.enter()
            died = r.alive()
            r.check(died is None, "the game plays%s" % ("" if died is None else ": " + died))
        except Exception as e:
            r.check(False, "exception: %r" % (e,))
        return r.finish("dup_id")
    finally:
        cleanup()


RETIRED = ("Digimon World 1.5 has retired; its Digimon are now the 1.5 Digimon toggle, turned on for your next start, "
           "which converts your 1.5 saves")
TOGGLE = ("dw.dw15digimon", "dw15-digimon")
OLD = "c367b23"                                       # main before the 1.5 edition retired: its dw.1_5 package


def body(b):
    """A state.toml's bytes after its format_version line (Run writes format_version + this)."""
    return b.decode("utf-8").replace("\r\n", "\n").split("\n", 1)[1]


def features(path, whole=False):
    """{(package_id, id): enabled} of a state.toml; whole: {(package_id, id): its whole [[feature]] table}."""
    import tomllib
    with open(path, "rb") as f:
        return {(x["package_id"], x["id"]): x if whole else x["enabled"] for x in tomllib.load(f).get("feature", [])}


def retired(a):
    """A returning 1.5 player (state.toml enabling the retired dw.1_5/dw15) gets the toggle once (dw_content.cpp)."""
    from verify_dw15_saves import converted, fixture
    mods = os.path.join(a.build, "mods")
    state, marker = os.path.join(mods, "state.toml"), os.path.join(mods, "dw15-retired.txt")
    real = open(state, "rb").read()                    # the owner's real 1.5-player state: case 1's input
    aside = marker + ".before-retired"                 # a marker found here waits beside it during the mode
    cards = os.path.join(a.build, "verify_content", "retired_cards")
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
        return cond

    def start(name, text, **kw):
        r = launch(a, name, text, **kw)
        r.g.shutdown()                                 # the migration runs at activation, before the debug server
        return open(r.log, encoding="utf-8", errors="replace").read()

    try:
        if os.path.exists(marker):
            shutil.copy2(marker, aside)
            os.remove(marker)
        # 1. The real state, a 1.5 card beside the cards, no marker.
        shutil.rmtree(cards, ignore_errors=True)
        os.makedirs(os.path.join(cards, "dw15"))
        shutil.copy(fixture("real-veemon"), os.path.join(cards, "dw15", "card1.mcd"))
        before = features(state, whole=True)
        log = start("retired_1", body(real), cards=cards)
        check("mod selection kept but inactive: dw.1_5" in log, "1: the runtime keeps dw.1_5 dormant")
        check(RETIRED in log, "1: the log has the message")
        after = features(state, whole=True)
        on = after.get(TOGGLE, {}).get("enabled")
        check(on is True, "1: state.toml enables %s/%s (%s)" % (TOGGLE + (on,)))
        check(after.get(("dw.1_5", "dw15"), {}).get("enabled") is True,
              "1: the dormant dw.1_5/dw15 entry is still there, enabled")
        changed = {k: (before.get(k), after.get(k)) for k in set(before) | set(after)
                   if k != TOGGLE and before.get(k) != after.get(k)}
        check(not changed, "1: every other feature as it was, options included (%s)" % changed)
        check(os.path.exists(marker) and open(marker, encoding="utf-8").read().strip() == RETIRED,
              "1: the marker holds the message")
        next_port(a)
        r = Run(a, "retired_2", body(open(state, "rb").read()), cards=cards, boot_timeout=BOOT)
        try:
            n = dw15_listed(r.report())
            check(n == N_DW15, "1, start 2: the pack built, listed with %d Digimon (%s)" % (N_DW15, n))
            lines = converted(r)
            print("CONVERTED\n  " + "\n  ".join(lines), flush=True)
            check("card 1: 1.5 slot 1 -> stock slot 1" in lines, "1, start 2: the pack built, the Veemon save converted")
        except Exception as e:
            check(False, "1, start 2: exception %r" % (e,))
        finally:
            r.g.shutdown()
        check(RETIRED not in open(r.log, encoding="utf-8", errors="replace").read(), "1, start 2: no message again")
        # 2. The toggle explicitly off, the marker there: it stays off.
        open(marker, "w", encoding="utf-8").write(RETIRED + "\n")
        mark = open(marker, "rb").read()
        log = start("retired_2_off", body(real) + TOGGLE_OFF)
        check(RETIRED not in log, "2: no message")
        check(features(state).get(TOGGLE) is False, "2: the toggle stays off (%s)" % features(state).get(TOGGLE))
        check(open(marker, "rb").read() == mark, "2: the marker as it was")
        os.remove(marker)
        # 3. No dw.1_5, no marker: nothing written.
        log = start("retired_3", "")
        want = ("format_version = 2\n").replace("\n", os.linesep).encode()   # as Run writes it
        check(RETIRED not in log, "3: no message")
        check(open(state, "rb").read() == want, "3: state.toml as written before the start")
        check(not os.path.exists(marker), "3: no marker")
        # 4. dw.1_5 and the toggle already ticked, no marker: only the marker, so a later untick sticks.
        log = start("retired_4", body(real) + TOGGLE_ON)
        check(RETIRED not in log, "4: no message")
        check(features(state).get(TOGGLE) is True, "4: the toggle still on")
        check(os.path.exists(marker) and open(marker, encoding="utf-8").read().strip() == RETIRED,
              "4: the marker holds the message")
    except Exception as e:
        check(False, "exception: %r" % (e,))
    finally:
        open(state, "wb").write(real)
        if os.path.exists(marker):
            os.remove(marker)
        if os.path.exists(aside):
            os.replace(aside, marker)
        shutil.rmtree(cards, ignore_errors=True)
    print("RESULT retired: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


def stale_package(a):
    """An update extracted over an old install leaves mods/preloaded/packages/dw.1_5 behind, and the player's rebuild
    stages it into <build>/mods/bundled. PSX_MOD_DISABLED_PACKAGES (CMakeLists.txt) keeps it out of the catalog: with
    the old package (from git, OLD) where the staging puts it, the owner's real state.toml starts as `retired` case 1
    does, with the same mod_plan as without the folder (no dw.1_5 entry, no 1.5 disc delta)."""
    mods = os.path.join(a.build, "mods")
    state, marker = os.path.join(mods, "state.toml"), os.path.join(mods, "dw15-retired.txt")
    old = os.path.join(mods, "bundled", "dw.1_5")
    real = open(state, "rb").read()
    aside = marker + ".before-stale-package"
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
        return cond

    def start(name):
        """-> (mod_plan or None when the launch died, game.log text)."""
        try:
            r = launch(a, name, body(real))
        except Dead:
            plan = None
        else:
            try:
                plan = r.g.plan()
            finally:
                r.g.shutdown()
        with open(os.path.join(a.build, "verify_content", name, "game.log"), encoding="utf-8", errors="replace") as f:
            return plan, f.read()

    if os.path.exists(old):
        print("RESULT stale_package: FAIL %s exists already (not this mode's; left alone)" % old, flush=True)
        return 1
    try:
        if os.path.exists(marker):
            shutil.copy2(marker, aside)
            os.remove(marker)
        clean, _log = start("stale_package_clean")
        check(clean is not None, "without the folder: the game starts (mod_plan %s)" % (clean or "-")[:16])
        open(state, "wb").write(real)                  # undo that start's migration
        if os.path.exists(marker):
            os.remove(marker)
        tar = subprocess.run(["git", "archive", "--format=tar", OLD, "mods/preloaded/packages/dw.1_5"], cwd=ROOT,
                             capture_output=True, check=True).stdout
        tmp = tempfile.mkdtemp(prefix="dw15old_")
        try:
            with tarfile.open(fileobj=io.BytesIO(tar)) as t:
                t.extractall(tmp, filter="data")
            shutil.move(os.path.join(tmp, "mods", "preloaded", "packages", "dw.1_5"), old)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        check(os.path.exists(os.path.join(old, "1.0.0", "manifest.toml")), "the old dw.1_5 is in %s" % old)
        plan, log = start("stale_package")
        check(plan is not None, "with the folder: the game starts")
        check("mod selection kept but inactive: dw.1_5" in log, "dw.1_5 is not in the catalog: its selection kept, "
              "inactive")
        check(plan == clean, "mod_plan %s as without the folder %s" % ((plan or "-")[:16], (clean or "-")[:16]))
        check("dw.content: packs folder:" in log, "dw.content activated")
        check(RETIRED in log, "the log has the retirement message")
        check(os.path.exists(marker) and open(marker, encoding="utf-8").read().strip() == RETIRED,
              "the marker holds the message")
        check(features(state).get(TOGGLE) is True, "state.toml enables %s/%s" % TOGGLE)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    finally:
        shutil.rmtree(old, ignore_errors=True)
        open(state, "wb").write(real)
        if os.path.exists(marker):
            os.remove(marker)
        if os.path.exists(aside):
            os.replace(aside, marker)
    print("RESULT stale_package: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0
