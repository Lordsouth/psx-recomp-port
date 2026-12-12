#!/usr/bin/env python3
"""Fail if two co-enablable mod features patch the same byte differently.

WHY THIS EXISTS. The runtime rejects the ENTIRE mod plan when two applied
patches disagree over a byte (mod_packages.cpp write_overlap_mismatch), so one
overlap between two independently-toggleable features does not degrade
gracefully -- the player loses every mod, including widescreen, with a message
naming two features they cannot be expected to connect. That is exactly what
happened when "Guaranteed Item Drops" swept all 180 DIGIMON_DATA records while
"Expanded Roster" rewrote record 114 wholesale.

Patches gated on different values of the same option are mutually exclusive by
construction and are not collisions. Packages that are never shipped (the
generated Vice manifest, which the packager purges) are skipped by default
because a collision there cannot reach a player.

THE INVARIANT (docs/INTERNALS.md 3.6). No guarded patch may land inside a function a mod replaces or overrides: a
function override, a replace hook, or an exit hook's body (the interpreter calls neither hook, a shard holding an
exit hook cannot link, and a patched function is refused by native dispatch). The second check walks the same
manifests against every hooked function (gen_content_core.hooked_functions: game.toml's exit and replace hooks and
every override a port source registers), each running to the next symbol of the main executable's or its overlay's
decomp symbol file. A disc_user patch is placed through the disc's file table. A wrap that calls the original
(func_override_call_original) runs the patched body itself and may be allow-listed in ALLOW, each entry with why; so
may a replacement that reads the patched site from guest memory and applies it, so the patch keeps its effect while
the override is armed (that entry names the site's address, so no other patch there passes).

  py -3.12 tools/check_mod_collisions.py           # shipped packages only
  py -3.12 tools/check_mod_collisions.py --all     # include non-shipped ones
"""
import bisect
import glob
import os
import re
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
SEARCH = [
    os.path.join(ROOT, "mods", "preloaded", "packages"),
    os.path.normpath(os.path.join(ROOT, "psxrecomp", "mods", "builtin",
                                  "packages")),
]
# Packages the setup packager purges (their manifests embed another work's
# bytes and must never be redistributed) -- a collision there is a local-only
# concern, not a release blocker.
NOT_SHIPPED = {"dw.vanilla.vice"}


EDITIONS = set()      # {frozenset(("pkg/edition", "pkg/original"))}: the runtime never runs both
NEEDS = {}            # "pkg/feature" -> what it requires: requires_feature, unconditional [[requirement]]
GIVES_WAY = {}        # "pkg/original" -> what its edition requires: while that is on, the original is off
CONFLICTS = {}        # "pkg/feature" -> its feature conflicts (symmetric in the runtime: features_conflict)


MAIN_BASE = 0x80090000   # SLUS_010.32 file offset 0 (its header) sits at 0x80090000, its code at 0x80090800
# (hooked function's why, patching package) -> None (a wrap: any of its patches) or the words allowed (a replacement
# that reads those sites: a patch there must be that one word; any other patch of the package there still fails):
# allowed hits of THE INVARIANT.
ALLOW = {
    # STD_renderBracketDigimon: dw.content's override lends a pack Digimon's model type and calls the original
    # (func_override_call_original, content_assets.cpp ov_bracket) or declines, so the roster's guarded edits inside
    # it always run, in its stock body.
    ("function override dw.content:bracket", "dw.vanilla.roster"): None,
    # BTL_calculateDamage, STD_calculateDamage, VS_rollAttackOutcome: dw.content's damage wraps multiply a lent pack
    # finisher's damage after calling the original (func_override_call_original, content_finisher.cpp DAMAGE_WRAP) or
    # decline, so dw.core's guarded edits inside them (the lui/addiu pair moving DIGIMON_DATA[defender].special to the
    # arena) always run, in their stock bodies.
    ("function override dw.content:damage_btl", "dw.core"): None,
    ("function override dw.content:damage_std", "dw.core"): None,
    ("function override dw.content:damage_vs", "dw.core"): None,
    # tickPlayerMenu: Save Anywhere's 0x800B95A4 rewrites `addiu v0, zero, 6` before Triangle's exit store of
    # TRIANGLE_MENU_STATE to 4 (stock states 4 and 6 run the same code, gen_save_anywhere.py:36), freeing 6 for its
    # save machine. dw.content's player_menu replacement (dw_chart.cpp tri_exit_state) reads that word from guest
    # memory and stores its immediate, so the patch applies with the override armed, and as stock's body under 1.5,
    # where the override declines (Ruling R15, amended). A replacement that stops reading it loses this entry. Only
    # that word: any other qol patch in tickPlayerMenu is one the override would ignore, so it fails.
    ("function override dw.content:player_menu", "dw.vanilla.qol"): {0x800B95A4},
    # initializePartner: dw.content's starter_init wrap (content_starter.cpp) puts a chosen pack starter's value in the
    # type argument and calls the original (func_override_call_original) before writing the starter's move, stats and
    # lifespan, or declines, so dw.core's table retargets and the longer-life patch inside it always run, in its body.
    ("function override dw.content:starter_init", "dw.core"): None,
    ("function override dw.content:starter_init", "dw.vanilla.qol"): None,
    # newGameStateMachine: dw.content's starter_questions wrap calls the original (func_override_call_original) on
    # every frame the starter list is shut, so dw.core's retargets inside it run in its body. While the list is open
    # (only with a pack starter) the state waits at 8 or 9, whose stock code the original runs once a starter is chosen.
    ("function override dw.content:starter_questions", "dw.core"): None,
    # initializeReincarnatedPartner: dw.content's egg_rebirth wrap (content_egg.cpp) calls the original
    # (func_override_call_original) and then gives a pack egg's baby its stats and lifespan, so dw.core's RAISE
    # retargets and the longer-life patch inside it always run, in its body.
    ("function override dw.content:egg_rebirth", "dw.core"): None,
    ("function override dw.content:egg_rebirth", "dw.vanilla.qol"): None,
    # setItemTexture: dw.content's item_icon override (content_items.cpp ov_item_icon) declines for every stock id, so
    # dw.core's ITEM_CLUT_DATA retarget at 0x800E5E80/0x800E5E84 always runs, in its stock body; only an id 128-254
    # (no stock row) is claimed, pointed at the borrowed cell and spliced at GsDrawOt.
    ("function override dw.content:item_icon", "dw.core"): None,
    # partnerWillRefuseItem: dw.content's item_refuse wrap (content_items.cpp ov_item_refuse) calls the original
    # (func_override_call_original) on every call and only then may turn a pack item's (id 128-254) accept into a
    # refusal, so dw.core's retargets inside it (DIGIMON_DATA levels and RAISE_DATA favoriteFood to the arena) always
    # run, in its stock body.
    ("function override dw.content:item_refuse", "dw.core"): None,
    # The same wrap: the roster's branch over the level tests of items 0x7D-0x7F (0x800A7378) runs in the original's
    # body on every call; the wrap reads only its result.
    ("function override dw.content:item_refuse", "dw.vanilla.roster"): None,
    # shopFillBuyItemList: dw.content's shop_buy wrap (content_items.cpp ov_shop_buy) calls the original
    # (func_override_call_original) on every call and only then appends pack rows, so dw.core's ITEM_PARA retarget
    # inside it (0x800FA8F8/0x800FA8FC) always runs, in its stock body.
    ("function override dw.content:shop_buy", "dw.core"): None,
    # shopFillMeritItemList: dw.content's shop_merit wrap (ov_shop_merit) likewise; dw.core's ITEM_PARA retarget inside
    # it is at 0x8010732C/0x80107330.
    ("function override dw.content:shop_merit", "dw.core"): None,
    # battleMoveLearning: dw.content's move_learning replacement (dw_moves.cpp ov_battle_learning) declines when the
    # fight lent no pack move (MOVE_FOUGHT empty), so the stock body runs these patches as they are. When it takes the
    # call it does the body's work itself and reads what each site says:
    #  - dw.core's two lui/addiu pairs move DIGIMON_DATA[partner].special and .moves to the arena: the replacement reads
    #    the partner's row there (DDATA). A replacement that stops reading the arena's row loses this entry.
    ("function override dw.content:move_learning", "dw.core"): {0x800ED458, 0x800ED45C, 0x800ED4CC, 0x800ED4D0},
    #  - tech-mastery's 0x800ED528 rewrites randomLimit's limit (`addiu a0, zero, 100` to 50 or 1): the replacement reads
    #    that word from guest memory and rolls against its immediate (100 for any other word), pack moves included.
    ("function override dw.content:move_learning", "dw.vanilla.gameplay"): {0x800ED528},
}


def load_patches(include_all, search=SEARCH):
    out = []
    for base in search:
        for mf in glob.glob(os.path.join(base, "*", "*", "manifest.toml")):
            with open(mf, "rb") as f:
                m = tomllib.load(f)
            pkg = m.get("id") or os.path.basename(mf)
            if not include_all and pkg in NOT_SHIPPED:
                continue
            for c in m.get("constraint", []):
                if c.get("kind") == "requires_feature":
                    NEEDS.setdefault("%s/%s" % (pkg, c["feature"]), set()).add("%s/%s" % (pkg, c["requires_feature"]))
            for r in m.get("requirement", []):
                if not r.get("when"):
                    NEEDS.setdefault("%s/%s" % (pkg, r["feature"]), set()).add(
                        "%s/%s" % (r["package"], r["requires_feature"]))
            for feat in m.get("feature", []):
                for c in feat.get("conflicts", []):
                    CONFLICTS.setdefault("%s/%s" % (pkg, feat["id"]), set()).add(c)
                    CONFLICTS.setdefault(c, set()).add("%s/%s" % (pkg, feat["id"]))
                if feat.get("edition_of"):
                    EDITIONS.add(frozenset(("%s/%s" % (pkg, feat["id"]), feat["edition_of"])))
                    GIVES_WAY.setdefault(feat["edition_of"], set()).add("%s/%s" % (pkg, feat["id"]))
            for p in m.get("patch", []):
                exp = (p.get("expected") or "").replace(" ", "")
                start = p.get("address", p.get("offset"))
                if not exp or start is None:
                    continue
                out.append({
                    "target": p.get("target"), "lo": start,
                    "hi": start + len(exp) // 2, "pkg": pkg,
                    "feature": p.get("feature"),
                    "when": tuple(sorted((p.get("when") or {}).items())),
                    "replace": (p.get("replace") or "").replace(" ", ""),
                })
    return out


def mutually_exclusive(a, b):
    """Two patches of the same feature gated on different values of one option
    can never both be live; nor can a feature and its edition (edition_of), nor
    two features one of which conflicts with the other or with what it needs."""
    ka, kb = "%s/%s" % (a["pkg"], a["feature"]), "%s/%s" % (b["pkg"], b["feature"])
    if frozenset((ka, kb)) in EDITIONS:
        return True
    # An original is off whenever what its edition needs is on, so it never runs
    # beside a feature that needs the same thing (say, anything that needs 1.5).
    for orig, other in ((ka, kb), (kb, ka)):
        need = set().union(*(NEEDS.get(e, set()) for e in GIVES_WAY.get(orig, ())))
        if need and (other in need or NEEDS.get(other, set()) & need):
            return True
    # The runtime never runs two conflicting features together, nor a feature beside one that needs what it
    # conflicts with (say, a stock-only map beside anything that needs 1.5).
    for one, other in ((ka, kb), (kb, ka)):
        if CONFLICTS.get(one, set()) & ({other} | NEEDS.get(other, set())):
            return True
    if a["pkg"] != b["pkg"] or a["feature"] != b["feature"]:
        return False
    wa, wb = dict(a["when"]), dict(b["when"])
    return any(wa[k] != wb[k] for k in set(wa) & set(wb))


def read_symbols(path):
    out = []
    for line in open(path, encoding="utf-8"):
        m = re.match(r"\s*(\w+)\s*=\s*(0x[0-9A-Fa-f]+)", line)
        if m:
            out.append((int(m.group(2), 16), m.group(1)))
    return sorted(out)


def function_ranges(hooked, symbols):
    """[(where, start, end, why, name)]: each hooked function (start: why) as a range to the next symbol of the file it
    is in. symbols: {"main" or an overlay file name: [(address, name)] sorted}. An overlay address is placed in every
    overlay whose symbols start a function there (BTL, STD and VS share a base)."""
    out = []
    for start, why in sorted(hooked.items()):
        for where, syms in symbols.items():
            addrs = [a for a, _ in syms]
            i = bisect.bisect_right(addrs, start)
            if where == "main" and start < MAIN_BASE or where != "main" and (not i or addrs[i - 1] != start):
                continue
            if i < len(addrs):
                out.append((where, start, addrs[i], why, syms[i - 1][1] if i else "?"))
    return out


def place(p, files):
    """(where, address) of a patch: main_exe by address; disc_user through files [(start, end, name)] of the disc, into
    SLUS_010.32 or an overlay at its load address. None for a patch no function holds (data files), or no disc."""
    if p["target"] == "main_exe":
        return "main", p["lo"]
    if p["target"] != "disc_user" or files is None:
        return None
    from mips_reloc import OVL_BASES
    i = bisect.bisect_right([f[0] for f in files], p["lo"]) - 1
    if i < 0 or p["lo"] >= files[i][1]:
        return None
    start, _end, name = files[i]
    if name == "SLUS_010.32":
        return "main", MAIN_BASE + p["lo"] - start
    return (name, OVL_BASES[name] + p["lo"] - start) if name in OVL_BASES else None


def invariant_violations(patches, ranges, files, allow=ALLOW):
    """(violations, allowed): [(patch, (where, address), range)] for each guarded patch overlapping a hooked range."""
    bad, ok = [], []
    for p in patches:
        at = place(p, files)
        if not at:
            continue
        for r in ranges:
            if r[0] == at[0] and at[1] < r[2] and at[1] + (p["hi"] - p["lo"]) > r[1]:
                key = (r[3], p["pkg"])
                fits = key in allow and (allow[key] is None or (at[1] in allow[key] and p["hi"] - p["lo"] <= 4))
                (ok if fits else bad).append((p, at, r))
    return bad, ok


def unplaced(hooked, ranges):
    """{start: why} of the hooked functions function_ranges placed nowhere (no symbol file starts a function there, or
    it is a file's last symbol): their bodies cannot be checked, so the check fails on them."""
    placed = {r[1] for r in ranges}
    return {s: w for s, w in hooked.items() if s not in placed}


def invariant_report(patches, hooked, symbols, files, disc="the disc"):
    """THE INVARIANT on given inputs, printed: 0 when it holds, 1 on a violation or a hooked function it cannot place."""
    ranges = function_ranges(hooked, symbols)
    bad, ok = invariant_violations(patches, ranges, files)
    lost = unplaced(hooked, ranges)
    print("THE INVARIANT: %d guarded patches against %d hooked function ranges%s" % (
        len(patches), len(ranges), "" if files else "; disc_user patches SKIPPED (no disc at %s)" % disc))
    for p, (where, va), r in ok:
        print("  allowed: %s / %s 0x%08X in %s %s (%s)" % (p["pkg"], p["feature"], va, where, r[4], r[3]))
    for start, why in sorted(lost.items()):
        print("  UNPLACED: hooked function 0x%08X (%s): no symbol file starts a function there, so its body is not "
              "checked" % (start, why))
    if not bad and not lost:
        print("OK: no guarded patch lands inside a replaced or overridden function." if files else
              "OK for main_exe patches only.")
        return 0
    if bad:
        print("\n%d VIOLATION(S) of THE INVARIANT:" % len(bad))
    for p, (where, va), r in bad:
        print("  %s / %s 0x%08X in %s %s 0x%08X..0x%08X (%s)" % (p["pkg"], p["feature"], va, where, r[4], r[1],
                                                                 r[2] - 1, r[3]))
    return 1


def check_invariant(patches):
    """THE INVARIANT over the shipped manifests (invariant_report): SKIPPED (0) without the decomp symbols, and
    disc_user patches unchecked without the disc."""
    import gen_content_core
    dec = os.path.dirname(gen_content_core.SYMBOLS)
    if not os.path.exists(gen_content_core.SYMBOLS):
        print("THE INVARIANT: SKIPPED, no decomp symbols at %s" % dec)
        return 0
    symbols = {"main": read_symbols(gen_content_core.SYMBOLS)}
    for p in glob.glob(os.path.join(dec, "symbols_*.txt")):
        symbols[os.path.basename(p)[8:-4].upper() + "_REL.BIN"] = read_symbols(p)
    files, disc = None, os.path.join(ROOT, "disc", "Digimon World (USA).bin")
    try:
        from dw_tables import Disc
        if os.path.exists(disc):
            files = sorted((lba * 2048, lba * 2048 + size, n) for n, (lba, size) in Disc(disc).files.items())
    except Exception as e:                  # an unreadable disc: the overlay half is skipped, said below
        print("THE INVARIANT: the disc cannot be read (%r)" % (e,))
    return invariant_report(patches, gen_content_core.hooked_functions(), symbols, files, disc)


def main():
    include_all = "--all" in sys.argv
    patches = load_patches(include_all)
    inv = check_invariant(patches)
    by_target = {}
    for p in patches:
        by_target.setdefault(p["target"], []).append(p)

    blockers, benign = [], []
    for items in by_target.values():
        items.sort(key=lambda p: p["lo"])
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                if b["lo"] >= a["hi"]:
                    break
                if mutually_exclusive(a, b):
                    continue
                lo, hi = max(a["lo"], b["lo"]), min(a["hi"], b["hi"])
                ao, bo, ln = (lo - a["lo"]) * 2, (lo - b["lo"]) * 2, (hi - lo) * 2
                same = a["replace"][ao:ao + ln] == b["replace"][bo:bo + ln]
                (benign if same else blockers).append((lo, hi, a, b))

    scope = "all" if include_all else "shipped"
    print("checked %d patches across %d %s package(s)"
          % (len(patches), len({p["pkg"] for p in patches}), scope))
    if benign:
        print("%d overlapping pair(s) write identical bytes (harmless)"
              % len(benign))
    if not blockers:
        print("OK: no co-enablable feature writes the same byte differently.")
        return inv
    print("\n%d COLLISION(S) -- enabling both features rejects the WHOLE mod "
          "plan:" % len(blockers))
    for lo, hi, a, b in blockers:
        print("  %s 0x%08X..0x%08X" % (a["target"], lo, hi - 1))
        print("      %s / %s" % (a["pkg"], a["feature"]))
        print("      %s / %s" % (b["pkg"], b["feature"]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
