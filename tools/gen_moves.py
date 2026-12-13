#!/usr/bin/env python3
"""Build dw.moves, the port's own moves (Part 9 Phase C): 12 moves and their Tech Disks (docs/CONTENT.md, "Moves").

Each move borrows a stock move's animation (A) and plays another stock move's effect (E), so the learner rule reaches
the Digimon that hold A and that E's effect lists name. The numbers that make the effect travel and land as designed
(distance, range, iframes, flags, accuracy, status, status_chance) are E's stock row, copied as literals (COPIED, ruling
P4); power, mp and learn are ours, from the stock tier bands. Effects and animations are stock keys only: no .efe, no
disc bytes. Each disk's icon is our own 16 x 16 TIM, drawn here (icon_tim).

The package dw.moves carries the folder moves-pack/ (the pack dw.moves) as a [[resource]] of its hidden feature
`moves`, off by default (ruling P2): the map packages' [[requirement]] turns it on while the Hidden Glade, the
Abandoned Factory or the Black Market is on, and dw.content loads it as one more pack (dw_content.cpp).

    py -3.12 tools/gen_moves.py [--check]

Writes mods/preloaded/packages/dw.moves/1.0.0/ (manifest.toml and moves-pack/; commit them, then update the
MOD_PAYLOADS hashes in verify_setup_package.py). Needs no disc. --check builds in memory and compares the manifest and
the folder with what is committed.
"""
import argparse
import os
import shutil
import struct
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PACKAGE, FEATURE, FOLDER, PACK_ID = "dw.moves", "moves", "moves-pack", "dw.moves"

# E's stock row (the disc's move table, read with dw_tables.Disc.move): the fields a move copies (ruling P4).
COPIED = {
    "magma_bomb": dict(distance=640000, range=2, iframes=1, flags=1, accuracy=50, status=2, status_chance=4),
    "prominence_beam": dict(distance=640000, range=2, iframes=1, flags=0, accuracy=75, status=4, status_chance=3),
    "sonic_jab": dict(distance=0, range=1, iframes=1, flags=0, accuracy=53, status=0, status_chance=0),
    "megaton_punch": dict(distance=0, range=1, iframes=1, flags=0, accuracy=70, status=3, status_chance=9),
    "megalo_spark": dict(distance=160000, range=2, iframes=1, flags=0, accuracy=68, status=3, status_chance=23),
    "spinning_shot": dict(distance=640000, range=2, iframes=1, flags=1, accuracy=77, status=0, status_chance=0),
    "danger_sting": dict(distance=0, range=1, iframes=1, flags=0, accuracy=70, status=4, status_chance=26),
    "green_trap": dict(distance=640000, range=2, iframes=1, flags=1, accuracy=82, status=3, status_chance=55),
    "winter_blast": dict(distance=360000, range=3, iframes=1, flags=2, accuracy=90, status=3, status_chance=15),
    "giga_freeze": dict(distance=40000, range=2, iframes=5, flags=0, accuracy=65, status=3, status_chance=10),
    "all_range_beam": dict(distance=360000, range=3, iframes=1, flags=2, accuracy=81, status=0, status_chance=0),
    "pulse_laser": dict(distance=640000, range=2, iframes=1, flags=1, accuracy=72, status=0, status_chance=0),
}


def _m(key, name, element, effect, animation, power, mp, learn, price):
    return dict(key=key, name=name, element=element, effect=effect, animation=animation, power=power, mp=mp,
                learn=learn, numbers_from=effect, price=price)


# The plan's table (Phase C, "The move set"): key, name, element, E, A, power, mp, learn, the disk's price (P5).
MOVES = [
    _m("ember_volley", "Ember Volley", "fire", "magma_bomb", "spit_fire", 200, 34, [0, 0, 0], 3000),
    _m("sunflare_lance", "Sunflare Lance", "fire", "prominence_beam", "red_inferno", 420, 66, [0, 0, 0], 6000),
    _m("rapid_jab", "Rapid Jab", "battle", "sonic_jab", "dynamite_kick", 150, 22, [0, 0, 0], 3000),
    _m("meteor_fist", "Meteor Fist", "battle", "megaton_punch", "buster_dive", 480, 78, [0, 0, 0], 9000),
    _m("static_tempest", "Static Tempest", "air", "megalo_spark", "static_elect", 450, 72, [0, 0, 0], 9000),
    _m("gale_spiral", "Gale Spiral", "air", "spinning_shot", "wind_cutter", 210, 36, [0, 0, 0], 3000),
    _m("thorn_barrage", "Thorn Barrage", "earth", "danger_sting", "poison_powder", 170, 28, [0, 0, 0], 3000),
    _m("bramble_snare", "Bramble Snare", "earth", "green_trap", "charm_perfume", 400, 70, [0, 0, 0], 9000),
    _m("frost_burst", "Frost Burst", "ice", "winter_blast", "giga_freeze", 150, 42, [0, 0, 0], 3000),
    _m("glacier_lance", "Glacier Lance", "ice", "giga_freeze", "ice_statue", 380, 60, [0, 0, 0], 6000),
    _m("arc_cannon", "Arc Cannon", "mech", "all_range_beam", "megaton_punch", 540, 108, [16, 13, 0], 9000),
    _m("pulse_driver", "Pulse Driver", "mech", "pulse_laser", "metal_sprinter", 400, 62, [40, 30, 22], 9000),
]
HAUL_DISK = {"glade": "bramble_snare", "factory": "static_tempest", "market": "meteor_fist"}   # haul-only (P6)
# A haul disk is `droppable = false` (ruling R7): one per save, never bought back (P6), so the shop will not buy it and
# the bag will not drop it; using it still uses it up.
SHELF = [m["key"] for m in MOVES if m["key"] not in HAUL_DISK.values()]
FACTORY = {"M1": "arc_cannon", "M2": "pulse_driver"}
# A disk is "<first word of the move's name> Disk"; "Sunflare Disk" is 98 px in the game's font, past an item name's
# 96 (content_check), so that word is shortened (Task 1 ruling).
DISK_WORD = {"sunflare_lance": "Flare"}
# Each element's disk colour, 5-bit R, G, B (our own palette).
COLOURS = {"fire": (31, 9, 4), "battle": (27, 17, 6), "air": (30, 27, 6), "earth": (8, 21, 7), "ice": (11, 23, 31),
           "mech": (15, 16, 20), "filth": (18, 10, 22)}


def move_key(key):
    return "%s:move/%s" % (PACK_ID, key)


def disk_key(move_key_):
    return "%s:item/%s_disk" % (PACK_ID, move_key_)


def disk_name(m):
    return DISK_WORD.get(m["key"], m["name"].split(" ")[0]) + " Disk"


# The hauls' disks (Task 4): each map generator pays its boss's disk with the haul and gives it to a save that took the
# haul before Phase C, at the boss screen's arrival. CATCHUP_FLAG is the map pack's own flag (P3: a script's flags are
# its own pack's), set once the disk is paid either way. A final name: a renamed flag is forgotten by every save.
CATCHUP_FLAG = "boss_disk"


def haul_disk(map_name):
    """(item key, display name) of that map's haul disk."""
    m = next(m for m in MOVES if m["key"] == HAUL_DISK[map_name])
    return disk_key(m["key"]), disk_name(m)


def win_flag(trigger):
    """The boss's win path, before its reward: the flag set while the haul is unpaid, so the catch-up never pays a
    save the reward pays (a refused reward leaves the trigger clear: the next win with room pays the disk)."""
    return ["if not trigger %d" % trigger, "set flag " + CATCHUP_FLAG, "endif"]


def catchup_arrival(trigger, map_name):
    """The arrival section's catch-up (hauls.md 6(b)): with the haul's trigger set and the flag clear, the disk; the
    flag only once it is in the bag. Trigger 0 is set before the give, so a give that compiles to nothing (the disk
    unbound at serve) reads as a failed one and sets no flag. A full bag (or the disk at 99) says so and is asked again
    at the next arrival."""
    key, name = haul_disk(map_name)
    return ["section arrival", "if trigger %d" % trigger, "if not flag " + CATCHUP_FLAG, "set trigger 0",
            "give item %s 1" % key, "if trigger 0",
            'say "A Tech Disk was left here." "Your bag is full." "Make room and come back."', "else",
            "set flag " + CATCHUP_FLAG, 'say "A Tech Disk was left here." "Got %s x1!"' % name, "endif", "endif",
            "endif", "end"]


def icon_tim(element):
    """A 16 x 16 4-bit TIM, one 16-colour CLUT row (192 B, the item icon shape): a disc with a rim, a highlight, a label
    band and a hub hole, in the element's colours. Colour 0 is transparent."""
    r, g, b = COLOURS[element]
    bgr = lambda r, g, b: max(1, min(31, r)) | max(1, min(31, g)) << 5 | max(1, min(31, b)) << 10
    clut = [0, bgr(r // 3, g // 3, b // 3), bgr(r, g, b), bgr(r + 9, g + 9, b + 9), bgr(29, 29, 27), bgr(18, 18, 20)]
    clut += [0] * (16 - len(clut))
    idx = []
    for y in range(16):
        for x in range(16):
            d2 = (x - 7.5) ** 2 + (y - 7.5) ** 2
            if d2 > 7.6 ** 2 or d2 < 1.3 ** 2:
                idx.append(0)                      # outside, the hole
            elif d2 > 6.6 ** 2:
                idx.append(1)                      # the rim
            elif d2 < 2.6 ** 2:
                idx.append(5)                      # the hub
            elif 3 <= y <= 5:
                idx.append(4)                      # the label band
            elif x + y < 11 and d2 > 4.4 ** 2:
                idx.append(3)                      # the highlight
            else:
                idx.append(2)
    pixels = bytes(idx[i] | idx[i + 1] << 4 for i in range(0, 256, 2))
    return (struct.pack("<II", 0x10, 8) + struct.pack("<IHHHH", 12 + 32, 0, 0, 16, 1) + struct.pack("<16H", *clut) +
            struct.pack("<IHHHH", 12 + len(pixels), 0, 0, 4, 16) + pixels)


def move_toml(m):
    n = dict(COPIED[m["numbers_from"]], power=m["power"], mp=m["mp"])
    return "\n".join([
        "# %s: stock:move/%s's animation, stock:move/%s's effect. Generated by tools/gen_moves.py."
        % (m["name"], m["animation"], m["effect"]),
        "# The folder name is its key: %s" % move_key(m["key"]),
        "format = 1", "",
        'name = "%s"' % m["name"], 'element = "%s"' % m["element"], 'animation = "stock:move/%s"' % m["animation"],
        'effect = "stock:move/%s"' % m["effect"], "learn = [%s]" % ", ".join(map(str, m["learn"])), "",
        "[numbers]"] + ["%s = %d" % (f, n[f]) for f in ("distance", "power", "mp", "iframes", "range", "status",
                                                        "accuracy", "status_chance", "flags")] + [""])


def item_toml(m):
    return "\n".join([
        "# %s: teaches the partner %s." % (disk_key(m["key"]), m["name"]),
        "# Generated by tools/gen_moves.py; its icon is our own, no game data.",
        "format = 1", 'name = "%s"' % disk_name(m), 'description = "Teaches %s."' % m["name"],
        "price = %d" % m["price"],
        "merit_price = 0", 'use = "field"', "droppable = %s" % ("false" if m["key"] in HAUL_DISK.values() else "true"),
        'sort = "disk"', 'icon = "icon.tim"', "",
        "[[effect]]", 'type = "teach"', 'move = "%s"' % move_key(m["key"]), ""])


def folder():
    """{path in FOLDER: bytes}."""
    out = {"pack.toml": "\n".join([
        "# The port's own moves, shipped inside the dw.moves launcher package and loaded as a pack while its hidden",
        "# `moves` feature is on (dw_content.cpp). Generated by tools/gen_moves.py. Stock keys, power/mp/learn of our",
        "# own, effect numbers copied from the stock move row (ruling P4), synthetic icons: no disc bytes.",
        "format = 1", 'id = "%s"' % PACK_ID, 'name = "The port\'s own moves"', 'version = "1.0.0"',
        'author = "DigimonWorldRecomp"', 'content_system = "1.0"', "load_after = []", ""]).encode()}
    for m in MOVES:
        out["moves/%s/move.toml" % m["key"]] = move_toml(m).encode()
        out["items/%s_disk/item.toml" % m["key"]] = item_toml(m).encode()
        out["items/%s_disk/icon.tim" % m["key"]] = icon_tim(m["element"])
    return out


def manifest():
    return "\n".join([
        "# The port's own moves (Part 9 Phase C). Generated by tools/gen_moves.py: regenerate rather than",
        "# hand-editing. %s/ is the pack %s: stock keys, power/mp/learn of our own, effect numbers copied from"
        % (FOLDER, PACK_ID),
        "# the stock move row (ruling P4), synthetic icons, no disc bytes. Regenerating means updating MOD_PAYLOADS",
        "# in tools/verify_setup_package.py. Hidden and off by default",
        "# (ruling P2): each map package's [[requirement]] turns it on while that map is on; mods/state.toml can too.",
        "format_version = 14", 'id = "%s"' % PACKAGE, 'version = "1.0.0"', 'name = "The port\'s own moves"',
        'author = "DigimonWorldRecomp"',
        'description = "Twelve techniques the original game never had, and their Tech Disks, made for this port. It '
        'loads with the Hidden Glade, the Abandoned Factory and the Black Market. No game data is in this package."',
        'resolver = "declarative"', "",
        "[[target]]", 'game_id = "SLUS-01032"', "",
        "# Hidden, never listed: a map feature's [[requirement]] activates it (docs/INTERNALS.md 3.6).",
        "[[feature]]", 'id = "%s"' % FEATURE, 'name = "The port\'s own moves"',
        'description = "Twelve new techniques and their Tech Disks, for the map mods\' shops, hauls and enemies."',
        "default_enabled = false", "hidden = true", "",
        "# dw_content.cpp loads this folder as one more pack while the feature is on (docs/CONTENT.md, \"Moves\").",
        "[[resource]]", 'feature = "%s"' % FEATURE, 'id = "pack"', 'label = "The port\'s own moves"',
        'format = "directory"', 'default = "%s"' % FOLDER, 'identity = "contents"', "hidden = true", "required = true",
        ""])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="build in memory and compare with the committed package")
    a = ap.parse_args()
    pkg = os.path.join(ROOT, "mods", "preloaded", "packages", PACKAGE, "1.0.0")
    man_path, fdir = os.path.join(pkg, "manifest.toml"), os.path.join(pkg, FOLDER)
    files_out, text = folder(), manifest()
    if a.check:
        bad = [FOLDER + "/" + n for n, blob in files_out.items() if not os.path.exists(os.path.join(fdir, n))
               or open(os.path.join(fdir, n), "rb").read() != blob]
        have = {os.path.relpath(os.path.join(d, f), fdir).replace(os.sep, "/")
                for d, _, fs in os.walk(fdir) for f in fs}
        bad += [FOLDER + "/" + n + " (not generated)" for n in sorted(have - set(files_out))]
        old = open(man_path, encoding="utf-8").read().replace("\r\n", "\n") if os.path.exists(man_path) else ""
        if old.rstrip() != text.rstrip():
            bad.append("manifest.toml")
        if bad:
            print("DIFFERS: %s" % ", ".join(bad))
            return 1
        print("moves package and its folder identical to the committed ones")
        return 0
    shutil.rmtree(fdir, ignore_errors=True)
    for name, blob in files_out.items():
        os.makedirs(os.path.dirname(os.path.join(fdir, name)), exist_ok=True)
        with open(os.path.join(fdir, name), "wb") as fh:
            fh.write(blob)
    with open(man_path, "w", newline="\n") as fh:
        fh.write(text)
    print("wrote %s" % pkg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
