#!/usr/bin/env python3
"""Generate the "Expanded Roster" mod: manifest + plugin data include.

WHAT IT DOES. Makes 52 Digimon raisable: type 114 -- the game's single free slot -- as Machinedramon, and 51 that
shipped as enemies only. The species tables are grown to 255 rows by dw.core (tools/gen_content_core.py), which owns
the arena block, its layout (content/dw_content_layout.inc) and every relocation patch. The roster is data on top:

  1. its rows for the grown partner-line tables (dw_roster_data.inc; dw_roster.c writes them into the core layout);
  2. guarded patches that complete slot 114 (model and skeleton pointers, ORIGINAL_TYPE, the DIGIMON_DATA record),
     wire evolutions, un-gate the three evolution items, and rewrite the cup bracket and versus portrait code;
  3. the memory-card stand-ins (dw_roster_saves.inc).

Everything is guarded equal-length byte patches; switching the feature off restores stock behavior exactly.

  python tools/gen_roster_mod.py            # write manifest + data include + saves include
  python tools/gen_roster_mod.py --check    # verify all three are current; writes nothing
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
EXE = os.path.normpath(os.path.join(ROOT, "..", "game-vanilla", "extracted",
                                    "SLUS_010.32"))
LOAD_ADDR = 0x80090800
HDR = 0x800

PKG_ID = "dw.vanilla.roster"
PKG_VER = "1.0.0"
GAME_ID = "SLUS-01032"

# ---- the core's arena layout (tools/gen_content_core.py) --------------------
# Imported, never duplicated: the core's manifest retargets the game to these
# offsets, and dw_roster.c writes the roster's rows at the same ones.
sys.path.insert(0, HERE)
from mips_reloc import (OVL_BASES, bytes_patch, disc_bytes_patch, disc_offset,  # noqa: E402,F401  (re-exported)
                        word_patch)
import gen_content_core as CORE  # noqa: E402
ARENA = CORE.ARENA
(OFF_EVO_REQ, OFF_RAISE, OFF_EVO_GAINS, OFF_ITEM_TAKE, OFF_EVOCHART, OFF_TRAIN_ANIM, OFF_TRN2_ANIM, OFF_STD_GLYPH,
 OFF_STD_ICONS, OFF_VS_REMAP) = (CORE.LAYOUT[n][0] for n in (
     "EVO_REQ", "RAISE", "EVO_GAINS", "ITEM_TAKE", "EVOCHART", "TRAIN_ANIM", "TRN2_ANIM", "STD_GLYPH", "STD_ICONS",
     "VS_REMAP"))
# The stock-format path copy (11-byte rows), the table the stock chart reads; the wide one is CORE.LAYOUT["EVO_PATHS"].
OFF_EVO_PATHS = CORE.LAYOUT["EVO_PATHS_STOCK"][0]
OVL_BASE = 0x80088800            # TRN_REL.BIN / TRN2_REL.BIN load base
OVL_DIR = os.path.dirname(EXE)

# ---- cup bracket (STD_renderBracketDigimon, STD_REL.BIN) --------------------
# The bracket portrait takes its sheet from type/64 and its cell from type-1, so
# type 64 (Gigadramon) drew sheet 1's empty last cell; the portrait the art has for
# it is sheet 0 cell 63 (Disc: \STDDAT\STDTIM.BIN). Its palette row comes from a
# 112-entry table, so 112 and up read past it. Nine code words, shared with the 1.5
# edition (the function is byte-identical there): the sheet from (type-1)/64, and the
# palette index clamped to 111. 112 keeps its own cell and gets row 0, the value the
# stock past-the-end read returned; 113 and 114 have no portrait in the art and draw
# cells 48 and 49 of sheet 1, the bracket's effect icons, in row 0. No new art.
STD_BRACKET_LBA, STD_BASE = 148157, 0x80052AE0
STD_BRACKET = [   # (vaddr, stock word, new word)
    (0x8005D5B0, 0x0220A021, 0x2E210070),   # addu s4,s1,zero  -> sltiu at,s1,112
    (0x8005D5B4, 0x06210003, 0x14200002),   # bgez s1,+3       -> bne at,zero,D5C0
    (0x8005D5B8, 0x0011C983, 0x0220A021),   # sra t9,s1,6      -> addu s4,s1,zero (delay: index = type)
    (0x8005D5BC, 0x2622003F, 0x2414006F),   # addiu v0,s1,63   -> addiu s4,zero,111 (type >= 112)
    (0x8005D5C0, 0x0002C983, 0x2622FFFF),   # sra t9,v0,6      -> addiu v0,s1,-1
    (0x8005D5C4, 0x00191180, 0x00029983),   # sll v0,t9,6      -> sra s3,v0,6     (sheet)
    (0x8005D5C8, 0x03209821, 0x3042FFC0),   # addu s3,t9,zero  -> andi v0,v0,0xFFC0 (sheet*64)
    (0x8005D5F4, 0x00511021, 0x00541021),   # palette row: table + s1 -> table + s4
    (0x8005D660, 0x2283FFFF, 0x2223FFFF),   # cell: s4-1 -> s1-1
]
# Projectile icons for the three types past the stock table, from a donor's row.
STD_ICON_DONORS = {112: 61, 113: 3, 114: 64}


VS_LBA = 148273                  # VS_REL.BIN, load base 0x80052AE0 (OVL_BASES)


def roster_vs_patches(vs_image):
    """Versus mode: the two portrait renderers map the type through the arena's VS remap first."""
    import roster_cups
    out = []
    for site, va in roster_cups.VS_SITES.items():
        new = roster_cups.vs_words(site, OFF_VS_REMAP)
        for i, (old, w) in enumerate(zip(roster_cups.VS_STOCK[site], new)):
            if old == w:
                continue
            if site == "select":
                out += word_patch(va + 4 * i, old, w)
            else:
                got = struct.unpack_from("<I", vs_image, va + 4 * i - OVL_BASES["VS_REL.BIN"])[0]
                assert got == old, "VS_REL 0x%08X is 0x%08X" % (va + 4 * i, got)
                out += disc_bytes_patch(disc_offset(VS_LBA, va + 4 * i, OVL_BASES["VS_REL.BIN"]),
                                        struct.pack("<I", old), struct.pack("<I", w),
                                        "versus portrait 0x%08X" % (va + 4 * i))
    return out


def cup_runtime_data(exe):
    """roster_cups.runtime_data on the stock disc and EXE (also used by gen_roster_dw15.py)."""
    import roster_cups
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    rec = lambda t: DIGIMON_DATA_VA + (115 if t == 114 else t) * DIGIMON_STRIDE - LOAD_ADDR + HDR
    info = lambda t: (exe[rec(t) + 29], exe[rec(t) + 30])     # level, special[0]; 114 is 115's record
    roster15 = sorted(sp["type"] for sp in NEW_SPECIES)
    return roster_cups.runtime_data(disc.read("DG.SCN"), info, roster15 + [114], roster15)


def roster_cup_include(exe):
    """Cup entry and penalty lists (tools/roster_cups.py): dw_roster.c rebuilds them in guest RAM, so the include
    carries ids, offsets and hashes only. The 1.5 edition shares it (gen_roster_dw15.py checks its scripts)."""
    data = cup_runtime_data(exe)
    print("cup lists: rebuilt at run time for scripts %s" % [d["id"] for d in data])
    lines = ["/* Cup lists (tools/roster_cups.py): rebuilt in the script buffer at run time. Per script: id, slot",
             " * size, probe u16 position and its values {stock, rebuilt, rebuilt on 1.5}, FNV-1a of the whole slot",
             " * {stock, rebuilt, rebuilt on 1.5}, additions [cup, list, n, ids...] ending 0xFF (1.5 skips 114). */",
             "typedef struct { unsigned short id, size, probe_pos, probe[3]; unsigned int hash[3];"
             " const unsigned char* adds; } RosterCupScript;"]
    for d in data:
        lines.append("static const unsigned char k_cup_adds_%d[%d] = { %s };"
                     % (d["id"], len(d["adds"]), ", ".join("%d" % b for b in d["adds"])))
    lines.append("static const RosterCupScript k_cup_scripts[%d] = {" % len(data))
    for d in data:
        lines.append("    { %d, 0x%X, 0x%X, { 0x%04X, 0x%04X, 0x%04X }, { 0x%08Xu, 0x%08Xu, 0x%08Xu }, k_cup_adds_%d },"
                     % ((d["id"], d["size"], d["probe_pos"]) + d["probe"] + d["hash"] + (d["id"],)))
    lines += ["};", ""]
    return lines


def std_bracket_patches(image, feature, lba=STD_BRACKET_LBA):
    """Guarded disc_user patches for STD_BRACKET against one STD_REL.BIN image."""
    out = []
    for va, old, new in STD_BRACKET:
        got = struct.unpack_from("<I", image, va - STD_BASE)[0]
        assert got == old, "STD_REL 0x%08X is 0x%08X, not 0x%08X" % (va, got, old)
        out += disc_bytes_patch(disc_offset(lba, va, STD_BASE), struct.pack("<I", old),
                                struct.pack("<I", new), "cup bracket 0x%08X" % va, feature)
    return out

# ---- game tables read during generation -------------------------------------
DIGIMON_DATA_VA, DIGIMON_STRIDE = 0x8012CEB4, 52
DD_MOVES = 35          # offset of DIGIMON_DATA.moves[16] in a record

# DIGIMON_DATA.moves[slot] rewrites, {type: (slot, stock move id, new move id)}.
# Tankmon's slot 0 is Spit Fire (2), which is not in that move's EFE species list,
# so a new Tankmon's starting move (the lowest-power one, src/evl/evl.c:1434-1455)
# animates and can never hit (docs/GAME.md 12.2). Move 1 is on species 76's list and
# is stronger than Red Inferno (3), so the pick falls to Red Inferno.
# Shared with gen_roster_dw15.py, which writes the same byte at 1.5's table.
MOVE_FIXES = {76: (0, 2, 1)}


# (roster type, move) pairs the strict rule rejects only because Disc.efe_lists returns a junk extra list for the move.
# In each the species is on the real list, which was checked by hand; the junk list is not a species list.
SPURIOUS_LIST = {
    (73, 51): "second list is animation data (ends in zeros)",
    (73, 52): "second list is a copy of the first list's tail",
    (77, 36): "first list is junk (a short list with a repeated id, which lacks the move's own users)",
    (86, 36): "same junk first list as 77",
    (91, 36): "same junk first list as 77",
    (99, 36): "same junk first list as 77",
    (111, 36): "same junk first list as 77",
}


def check_moves_usable(rd, bin_path=None):
    """Generator assert: every non-empty raw DIGIMON_DATA.moves slot of every species the
    roster makes raisable is usable by that species. `rd(va, n)` reads the stock EXE.

    Reads the raw field the EFE load uses (src/main/btl.c:469), after MOVE_FIXES. A move
    is usable when getOriginalType(species) is on EVERY species list Disc.efe_lists finds
    for its EFE script. The finder also returns a few junk lists, so exactly the pairs in
    SPURIOUS_LIST are excused (and only for being on at least one list); a pair there that
    the strict rule no longer rejects fails too, so the list cannot rot. Slot 114
    (Machinedramon) takes 115's record and original type, as the patches below make it."""
    sys.path.insert(0, HERE)
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(bin_path or DEFAULT_BIN)
    lists = {}
    bad, used = [], set()
    for t in [s["type"] for s in NEW_SPECIES] + [114]:
        src = 115 if t == 114 else t
        ot = 115 if t == 114 else disc.original_type(t)
        moves = bytearray(rd(DIGIMON_DATA_VA + src * DIGIMON_STRIDE + DD_MOVES, 16))
        if t in MOVE_FIXES:
            slot, old, new = MOVE_FIXES[t]
            assert moves[slot] == old, "type %d slot %d is %d, not %d" % (t, slot, moves[slot], old)
            moves[slot] = new
        for slot, m in enumerate(moves):
            if m == 0xFF:
                continue
            if m not in lists:
                lists[m] = disc.efe_lists(m)
            ls = lists[m]
            if ls and all(ot in l for l in ls):
                continue
            if (t, m) in SPURIOUS_LIST and any(ot in l for l in ls):
                used.add((t, m))
                continue
            bad.append("type %d slot %d: move %d is not usable by original type %d" % (t, slot, m, ot))
    assert not bad, "roster species with a move that only animates: " + "; ".join(bad)
    stale = sorted(set(SPURIOUS_LIST) - used)
    assert not stale, "SPURIOUS_LIST entries no longer needed: %s" % stale
    print("moves: every slot of %d roster species is on its EFE list (%d excused)" % (len(NEW_SPECIES) + 1, len(used)))
SAVES_INC = os.path.join(ROOT, "dw_roster_saves.inc")
SPECIAL_FORMS = {0x0B, 0x27, 0x35, 6}   # never a save stand-in (save_stand_ins)


def save_stand_ins(rd):
    """{roster type: stock type} -- the partner a memory card names while its true species is a roster one
    (dw_roster_saves.c), so the card is valid for the stock game as written. Ids only.

    The card does not know what the partner evolved from, and no stock species of the same level is wired to or from
    a roster one (its sources are a level below, its targets a level above), so the stand-in is chosen per species,
    always of the roster species' level:
      1. its raise donor, when that is also a stock sibling (a stock target of a stock source the roster wires the
         species from): the care rhythm the player had stays, and so does the wiring;
      2. else its raise donor: the stock species its RAISE row, gains and animations were copied from, chosen for
         family and body plan (build_species_rows asserts the level), so the stock game raises it on the same rhythm
         and draws a similar body;
      3. else (114 has no donor; 63-65 use their own padding rows) the stock sibling sharing the most move ids;
      4. else the stock partner of its level sharing the most move ids.
    A stand-in must be a stock partner: type 1..61 with a real RAISE row, and never a special form (SPECIAL_FORMS:
    Numemon, Sukamon, Nanimon, Devimon, the targets EVL treats apart, src/evl/evl.c:1357): the stock code reads more
    state for those (a Sukamon's cure evolves into pstat 5, partner.c:1153-1157), which a card cannot vouch for. It must
    also have a move for a fresh evolution to start on (fresh_move below), which the plugin falls back to. Its moves need no table: the plugin keeps the
    equipped moves the stand-in's own list holds (by move id) and gives the rest what a fresh evolution would, so every
    equipped move is on the stand-in's own list (and so on its EFE lists, as the game's own data)."""
    rec = lambda t: 115 if t == 114 else t      # 114 is a stub in the EXE; the patch gives it 115's record
    name = lambda t: rd(DIGIMON_DATA_VA + rec(t) * DIGIMON_STRIDE, 20).split(b"\0")[0].decode("ascii")
    level = lambda t: rd(DIGIMON_DATA_VA + rec(t) * DIGIMON_STRIDE + 29, 1)[0]
    moves = lambda t: set(rd(DIGIMON_DATA_VA + rec(t) * DIGIMON_STRIDE + DD_MOVES, 16)) - {0xFF}
    to = lambda s: [v for v in struct.unpack("<6b", rd(EVO_PATHS_VA + (s - 1) * EVO_PATHS_STRIDE + 5, 6)) if v > 0]
    real = lambda t: 1 <= t < N_EVO_PATHS_STOCK and t not in SPECIAL_FORMS \
        and any(rd(RAISE_VA + t * RAISE_STRIDE, 8)) and rd(RAISE_VA + t * RAISE_STRIDE + 8, 1)[0] > 0

    def fresh_move(t):
        """EVL_applyEvolution's starting move (src/evl/evl.c:1418-1449): a move of the first special's group."""
        special = rd(DIGIMON_DATA_VA + rec(t) * DIGIMON_STRIDE + 30, 1)[0]
        lo = {0: 0, 1: 40, 2: 8, 3: 32, 4: 16, 5: 24, 6: 49}.get(special, 0)
        return [m for m in moves(t) if lo <= m <= lo + 8]
    most = lambda t, pool: max(pool, key=lambda c: (len(moves(c) & moves(t)), -c))
    specs = [(s["type"], s["src"], s["raise_donor"]) for s in NEW_SPECIES] + [(114, MACHINEDRAMON_SRC, None)]
    table, why = {}, {}
    for t, src, donor in specs:
        sib = [c for _n, s in src if s < N_EVO_PATHS_STOCK for c in to(s) if level(c) == level(t) and real(c)]
        if donor in sib:
            table[t], why[t] = donor, "raise donor, also a sibling"
        elif donor is not None and donor != t and real(donor):
            table[t], why[t] = donor, "raise donor"
        elif sib:
            table[t], why[t] = most(t, sib), "sibling with the most shared moves"
        else:
            table[t] = most(t, [c for c in range(1, N_EVO_PATHS_STOCK) if real(c) and level(c) == level(t)])
            why[t] = "stock partner of its level with the most shared moves"
        st = table[t]
        assert real(st) and level(st) == level(t), "stand-in %d for %d is not a stock partner of level %d" % (st, t, level(t))
        assert fresh_move(st), "stand-in %d has no move a fresh evolution would start on" % st
    for t in sorted(table):
        print("save stand-in: %3d %-15s -> %2d %-13s (%s; %d moves shared)"
              % (t, name(t), table[t], name(table[t]), why[t], len(moves(t) & moves(table[t]))))
    return table


def save_inc_text(table):
    return "\n".join(["/* Generated by tools/gen_roster_mod.py (save_stand_ins) -- regenerate, don't edit.",
                      " * {roster type, stock stand-in}: the partner a card names for a roster species. */",
                      "static const unsigned char k_save_stand_in[][2] = {"]
                     + ["    { %3d, %2d }," % (t, table[t]) for t in sorted(table)] + ["};", ""])


EVO_PATHS_VA, EVO_PATHS_STRIDE = 0x8012B66C, 11
EVO_REQ_VA, EVO_REQ_STRIDE = 0x8012ABEC, 28
RAISE_VA, RAISE_STRIDE = 0x801225BC, 28
EVO_GAINS_VA, EVO_GAINS_STRIDE = 0x8012B2D0, 14
ITEM_TAKE_VA = 0x80122D24
# EVO_PATHS_DATA ends here. A source above this has no row in the EXE, so its
# wiring has to be authored into the arena rather than patched.
N_EVO_PATHS_STOCK = 62

# ---- newly raisable species --------------------------------------------------
# Only a CHAMPION may be an evolution source. The dispatch at 0x800A9150 is a
# level chain -- Fresh, In-Training, Rookie, Champion -- and it simply ends;
# there is no Ultimate branch, so an Ultimate partner never evolves again.
# (This is why the 0.2.0 wiring was dead: it hung Machinedramon off Megadramon
# and MetalGreymon, both level 5.)
#
# Requirement scoring, from calculateRequirementScore (evolution.c:303): four
# possible points, three needed -- care mistakes, a hard +/-5 weight window,
# all six stats at once, and ONE bonus from digimon/discipline/happiness/
# battles/techs. flags bit4 (0x10) makes care a maximum; cleared, it is a
# minimum, which is the "neglect" path the dark variants use below and no stock
# Ultimate uses. Weight is the game's own steering mechanic, so every new
# species gets a window distinct from the others its source already offers.
#
# req = (digimon, hp/10, mp/10, off, def, spd, brn, care, weight,
#        discipline, happiness, battles, techs, flags)
NEW_SPECIES = [
    dict(type=64, name="Gigadramon", src=[("Airdramon", 7)],
         raise_donor=64, gains_donor=64, anim_donor=64,
         req=(-1, 400, 500, 600, 400, 400, 400, 10, 45, -1, -1, 50, 35, 0x10)),
    dict(type=65, name="MetalEtemon", src=[("Sukamon", 39)],
         raise_donor=65, gains_donor=65, anim_donor=65,
         req=(-1, 400, 400, 600, 500, 400, 300, 5, 50, -1, -1, 60, 40, 0x10)),
    dict(type=66, name="Myotismon", src=[("Devimon", 6)],
         raise_donor=26, gains_donor=26, anim_donor=26,
         req=(-1, 400, 600, 500, 300, 400, 500, 15, 20, -1, -1, -1, 40, 0x00)),
    dict(type=70, name="WaruMonzaemon", src=[("Numemon", 11)],
         raise_donor=14, gains_donor=14, anim_donor=14,
         req=(-1, 400, 300, 500, 400, 300, 300, 12, 25, -1, -1, 60, -1, 0x00)),
    dict(type=90, name="Tekkamon", src=[("Kokatorimon", 50)],
         raise_donor=41, gains_donor=41, anim_donor=41,
         req=(-1, 400, 400, 500, 600, 400, 300, 8, 35, -1, -1, 40, 35, 0x10)),
    dict(type=112, name="WaruSeadramon", src=[("Seadramon", 10)],
         raise_donor=61, gains_donor=61, anim_donor=61,
         req=(-1, 500, 400, 500, 400, 400, 300, 12, 40, -1, -1, 50, -1, 0x00)),
    # Panjyamon is a CHAMPION and deliberately has no evolution path: the game
    # ships an item that targets it (Noble Mane, 0x7E -> type 63), which is the
    # only way in by design. It still needs the partner-line rows, or evolving
    # into it via that item lands on empty tables.
    dict(type=63, name="Panjyamon", src=[],
         raise_donor=63, gains_donor=63, anim_donor=63,
         req=(-1, 300, 300, 400, 300, 300, 300, 8, 30, -1, -1, 30, 20, 0x10)),


    dict(type=67, name="Yanmamon", src=[("Tokomon", 30)],
         raise_donor=46, gains_donor=46, anim_donor=46,
         req=(-1, -1, 1, 1, -1, 1, -1, 1, 66, -1, -1, -1, -1, 0x10)),
    # Palmon: dbone 1 (30 vs 31), dsize tie broken by camera (480,260,-1750) for
    # a 360-tall model, and default (46,10). Tokomon slot 0 -> dead bonus.

    dict(type=68, name="Gotsumon", src=[("Tsunomon", 16)],
         raise_donor=17, gains_donor=17, anim_donor=31,
         req=(-1, 1, -1, 1, 1, -1, -1, 2, 30, -1, -1, -1, -1, 0x10)),
    # rock rig 0x8011C750 vs Agumon/Gabumon 0x8011C194: 6 of 44 bytes differ,
    # 22 bones exact. anim off Patamon because Gabumon's (46,20) is non-default.

    dict(type=69, name="Flarerizamon", src=[("Koromon", 2)],
         raise_donor=31, gains_donor=31, anim_donor=31,
         req=(-1, -1, 1, 1, -1, 1, -1, 1, 66, -1, -1, -1, -1, 0x10)),
    # rig 0x8011CB10 is Patamon's with single parent-byte tweaks; radius 130 exact.

    dict(type=71, name="SnowAgumon", src=[("Koromon", 2)],
         raise_donor=3, gains_donor=3, anim_donor=3,
         req=(-1, 1, -1, 1, 1, -1, -1, 1, 42, -1, -1, -1, -1, 0x10)),
    # EXACT: DIGIMON_SKELETONS[71] == [3] == 0x8011C194, height 250 = Agumon.

    dict(type=72, name="Hyogamon", src=[("SnowAgumon", 71)],
         raise_donor=34, gains_donor=34, anim_donor=34,
         req=(-1, 100, -1, -1, 100, -1, -1, 3, 35, 60, -1, -1, 28, 0x10)),
    # EXACT: shared skeleton 0x8011C898, dims 180x390 byte-identical to Ogremon.

    dict(type=73, name="PlatinumSukamon", src=[("Dokunemon", 74)],
         raise_donor=39, gains_donor=39, anim_donor=39,
         req=(-1, 100, -1, -1, -1, -1, -1, 5, 30, -1, -1, 15, 21, 0x00)),
    # EXACT: shared skeleton 0x8011C348, dims 175x290 identical to Sukamon.

    dict(type=74, name="Dokunemon", src=[("Tanemon", 44)],
         raise_donor=32, gains_donor=32, anim_donor=32,
         req=(-1, -1, -1, 1, 1, -1, 1, 3, 66, -1, -1, -1, -1, 0x00)),
    # EXACT: shared skeleton 0x8011C518, dims 120x210 identical to Kunemon.

    dict(type=75, name="ShimaUnimon", src=[("Muchomon", 93)],
         raise_donor=33, gains_donor=33, anim_donor=33,
         req=(-1, -1, -1, -1, -1, 100, 100, 3, 45, 60, -1, -1, 35, 0x10)),
    # EXACT: shared skeleton 0x8011C48C, dims 180x400 identical to Unimon.

    dict(type=76, name="Tankmon", src=[("Tentomon", 111)],
         raise_donor=34, gains_donor=34, anim_donor=52,
         req=(-1, -1, -1, -1, 100, -1, 100, 1, 55, 90, -1, -1, 28, 0x10)),
    # ORPHAN rig 0x8011CCF0. Ogremon: dbone 1, 4/4 move overlap, heavy-eater row
    # for a 200x450 chassis. anim off Mojyamon -- Ogremon's (49,10) is non-default.

    dict(type=77, name="RedVegiemon", src=[("Aruraumon", 86)],
         raise_donor=25, gains_donor=25, anim_donor=25,
         req=(-1, -1, -1, 100, -1, -1, -1, 4, 30, -1, -1, 10, 21, 0x00)),
    # EXACT: shared skeleton 0x8011C4C4, dims 150x270 identical to Vegiemon.

    dict(type=78, name="J-Mojyamon", src=[("Icemon", 94)],
         raise_donor=52, gains_donor=52, anim_donor=52,
         req=(-1, 100, -1, -1, -1, 100, -1, 5, 45, -1, -1, 5, 28, 0x01)),
    # EXACT: shared skeleton 0x8011C7D4, dims 170x300 identical to Mojyamon.
    # flags bit0 keeps Mojyamon's pacifist clause (battles as a MAXIMUM of 5).

    dict(type=79, name="NiseDrimogemon", src=[("Gotsumon", 68)],
         raise_donor=38, gains_donor=38, anim_donor=38,
         req=(-1, 100, -1, 100, -1, -1, -1, 4, 45, -1, -1, 10, 28, 0x00)),
    # EXACT: shared skeleton 0x8011C6C4, dims 200x360 identical to Drimogemon.

    dict(type=80, name="Goburimon", src=[("Tsunomon", 16)],
         raise_donor=17, gains_donor=17, anim_donor=31,
         req=(-1, 1, -1, 1, -1, 1, -1, 2, 54, -1, -1, -1, -1, 0x10)),
    # ORPHAN goblin rig 0x8011C318. Gabumon: dbone 1, dsize 25 (best in pool),
    # 8-meal appetite. anim off Patamon -- Gabumon is (46,20).

    dict(type=81, name="MudFrigimon", src=[("Meteormon", 113)],
         raise_donor=23, gains_donor=23, anim_donor=23,
         req=(-1, 100, -1, -1, -1, -1, 100, 5, 50, -1, 50, -1, 28, 0x10)),
    # EXACT: shared skeleton 0x8011C3AC, dims 160x380 identical to Frigimon.

    dict(type=82, name="Psychemon", src=[("Koromon", 2)],
         raise_donor=17, gains_donor=17, anim_donor=17,
         req=(-1, -1, 1, -1, -1, 1, 1, 1, 30, -1, -1, -2, -1, 0x10)),
    # EXACT: shared skeleton 0x8011C194, dims 130x260 byte-identical to Gabumon
    # (Agumon shares the pointer but is 120x250). Koromon slot 4 -> LIVE bonus.

    dict(type=83, name="ModokiBetamon", src=[("Tanemon", 44)],
         raise_donor=4, gains_donor=4, anim_donor=4,
         req=(-1, 1, 1, -1, 1, -1, -1, 1, 54, -1, -1, -1, -1, 0x10)),
    # EXACT: shared skeleton 0x8011C1C0, dims 160x160 identical to Betamon.

    dict(type=84, name="ToyAgumon", src=[("Koromon", 2)],
         raise_donor=3, gains_donor=3, anim_donor=3,
         req=(-1, 1, -1, -1, 1, 1, -1, 0, 54, -1, -1, -2, -1, 0x10)),
    # EXACT: shared skeleton 0x8011C194; height 250 = Agumon, not Gabumon's 260.

    dict(type=85, name="Piddomon", src=[("Tsukaimon", 96)],
         raise_donor=20, gains_donor=20, anim_donor=20,
         req=(-1, -1, 100, -1, -1, 100, -1, 1, 20, -1, 50, -1, 35, 0x10)),
    # EXACT: shared skeleton 0x8011C418, dims 150x400 identical to Angemon.

    dict(type=86, name="Aruraumon", src=[("Tanemon", 44)],
         raise_donor=46, gains_donor=46, anim_donor=46,
         req=(-1, -1, 1, 1, -1, -1, 1, 2, 30, -1, -1, -2, -1, 0x10)),
    # EXACT: shared skeleton 0x8011C44C, dims 100x260 identical to Palmon.

    dict(type=87, name="Geremon", src=[("Dokunemon", 74)],
         raise_donor=11, gains_donor=11, anim_donor=11,
         req=(-1, -1, 100, -1, -1, -1, -1, 5, 12, -1, -1, 15, 21, 0x00)),
    # EXACT: shared skeleton 0x8011C60C, dims 180x270 identical to Numemon.

    dict(type=88, name="Vermilimon", src=[("Flarerizamon", 69)],
         raise_donor=47, gains_donor=47, anim_donor=47,
         req=(-1, 100, -1, 100, 100, -1, -1, 3, 60, -1, -1, 15, 35, 0x10)),
    # EXACT: shared skeleton 0x8011C984, dims 260x330 identical to Monochromon.

    dict(type=89, name="Fugamon", src=[("Goburimon", 80)],
         raise_donor=34, gains_donor=34, anim_donor=34,
         req=(-1, -1, -1, 100, -1, 100, -1, 5, 35, -1, -1, 15, 28, 0x00)),
    # EXACT: shared skeleton 0x8011C898, dims 180x390 identical to Ogremon.

    dict(type=91, name="MoriShellmon", src=[("ModokiBetamon", 83)],
         raise_donor=35, gains_donor=35, anim_donor=35,
         req=(-1, 100, -1, -1, 100, -1, -1, 5, 65, 60, -1, -1, 35, 0x10)),
    # EXACT: shared skeleton 0x8011CAC0, dims 300x400 identical to Shellmon.

    dict(type=92, name="Guardromon", src=[("ToyAgumon", 84)],
         raise_donor=50, gains_donor=50, anim_donor=52,
         req=(-1, -1, -1, -1, 100, -1, 100, 1, 45, 90, -1, -1, 28, 0x10)),
    # ORPHAN rig 0x8011CB98 (Andromon is the body twin but is Ultimate).
    # Kokatorimon: similarity 0.650, height 320 exact. anim off Mojyamon --
    # Kokatorimon is (52,10), non-default.

    dict(type=93, name="Muchomon", src=[("Tokomon", 30)],
         raise_donor=57, gains_donor=57, anim_donor=57,
         req=(-1, 1, -1, 1, -1, 1, -1, 1, 54, -1, -1, -1, -1, 0x10)),
    # EXACT: shared skeleton 0x8011C7A0, dims 120x250 identical to Penguinmon.

    dict(type=94, name="Icemon", src=[("Tsunomon", 16)],
         raise_donor=3, gains_donor=3, anim_donor=31,
         req=(-1, 1, 1, -1, 1, -1, -1, 2, 42, -1, -1, -2, -1, 0x10)),
    # ORPHAN rock rig 0x8011C750; Agumon has the best pull-back camera in the
    # Rookie pool. anim off Patamon -- Agumon's (51,12) is doubly non-default.

    dict(type=95, name="Akatorimon", src=[("Muchomon", 93)],
         raise_donor=50, gains_donor=50, anim_donor=50,
         req=(-1, 100, -1, -1, -1, 100, -1, 3, 25, -1, -1, 10, 28, 0x00)),
    # EXACT: shared skeleton 0x8011CA94, dims 190x320 identical to Kokatorimon.

    dict(type=96, name="Tsukaimon", src=[("Tokomon", 30)],
         raise_donor=31, gains_donor=31, anim_donor=31,
         req=(-1, -1, 1, -1, -1, 1, 1, 3, 30, -1, -1, -2, -1, 0x00)),
    # EXACT: shared skeleton 0x8011CAE0, dims 130x180 identical to Patamon.

    dict(type=97, name="Sharmamon", src=[],
         raise_donor=17, gains_donor=17, anim_donor=31,
         req=(-1, 1, -1, 1, -1, -1, 1, 2, 20, -1, -1, -2, -1, 0x10)),
    # ORPHAN goblin rig 0x8011C318, same reasoning as Goburimon. NO PATH.

    dict(type=98, name="ClearAgumon", src=[],
         raise_donor=3, gains_donor=3, anim_donor=3,
         req=(-1, -1, 1, -1, 1, 1, -1, 2, 15, -1, -1, -2, -1, 0x10)),
    # EXACT: shared skeleton 0x8011C194, height 250 = Agumon. NO PATH.

    dict(type=99, name="Weedmon", src=[("Aruraumon", 86)],
         raise_donor=25, gains_donor=25, anim_donor=25,
         req=(-1, -1, 100, 100, -1, -1, 100, 3, 18, -1, 50, -1, 21, 0x00)),
    # EXACT: shared skeleton 0x8011C4C4, dims 150x270 identical to Vegiemon.

    dict(type=100, name="IceDevimon", src=[("Tsukaimon", 96)],
         raise_donor=6, gains_donor=6, anim_donor=6,
         req=(-1, -1, 100, -1, -1, -1, 100, 4, 40, -1, -1, 10, 28, 0x00)),
    # EXACT: shared skeleton 0x8011C224, dims 160x400 identical to Devimon.

    dict(type=101, name="Darkrizamon", src=[],
         raise_donor=31, gains_donor=31, anim_donor=31,
         req=(-1, 1, -1, 1, -1, 1, -1, 4, 20, -1, -1, -2, -1, 0x00)),
    # ORPHAN rig 0x8011CB10 shared only with Flarerizamon. NO PATH.

    dict(type=102, name="SandYanmamon", src=[],
         raise_donor=46, gains_donor=46, anim_donor=46,
         req=(-1, -1, -1, 1, 1, 1, -1, 2, 25, -1, -1, -2, -1, 0x10)),
    # ORPHAN dragonfly rig 0x8011C714, same donor as Yanmamon. NO PATH.

    dict(type=103, name="SnowGoburimon", src=[],
         raise_donor=17, gains_donor=17, anim_donor=31,
         req=(-1, 1, 1, -1, 1, -1, -1, 2, 20, -1, -1, -2, -1, 0x10)),
    # ORPHAN goblin rig 0x8011C318. NO PATH.

    dict(type=104, name="BlueMeramon", src=[("Icemon", 94)],
         raise_donor=9, gains_donor=9, anim_donor=9,
         req=(-1, -1, 100, 100, -1, -1, -1, 3, 20, -1, -1, 10, 35, 0x10)),
    # EXACT: shared skeleton 0x8011C294, dims 150x400 identical to Meramon.

    dict(type=105, name="Gururumon", src=[("Psychemon", 82)],
         raise_donor=22, gains_donor=22, anim_donor=22,
         req=(-1, 100, -1, 100, -1, -1, -1, 3, 40, -1, -1, 15, 28, 0x00)),
    # EXACT: shared skeleton 0x8011CCBC, dims 220x290 identical to Garurumon.

    dict(type=106, name="Saberdramon", src=[("Yanmamon", 67)],
         raise_donor=21, gains_donor=21, anim_donor=21,
         req=(-1, -1, 100, -1, -1, 100, -1, 1, 40, -1, -1, -1, 35, 0x10)),
    # EXACT: shared skeleton 0x8011C64C, dims 230x450 identical to Birdramon.

    dict(type=107, name="Soulmon", src=[("Psychemon", 82)],
         raise_donor=37, gains_donor=37, anim_donor=37,
         req=(-1, -1, 100, -1, -1, -1, -1, 5, 8, -1, 50, -1, 21, 0x00)),
    # EXACT: shared skeleton 0x8011C638, dims 150x370 identical to Bakemon.
    # MOVED off Tsukaimon (psyche -> soul) to keep every source at <= 2 targets.

    dict(type=108, name="Rockmon", src=[("Gotsumon", 68)],
         raise_donor=23, gains_donor=23, anim_donor=23,
         req=(-1, -1, -1, -1, 100, -1, -1, 5, 25, -1, -1, 10, 21, 0x00)),
    # EXACT: shared skeleton 0x8011C3AC, dims 160x380 identical to Frigimon.

    dict(type=109, name="Otamamon", src=[("Tanemon", 44)],
         raise_donor=31, gains_donor=31, anim_donor=31,
         req=(-1, 1, 1, -1, -1, 1, -1, 1, 42, -1, -1, -2, -1, 0x10)),
    # ORPHAN: skeleton 0x8011CE1C is unique. Patamon tops the pool at 0.526 and
    # dsize 25 (130x180 vs 145x190) is the closest size match of any of the 44.

    dict(type=110, name="Gekomon", src=[("Otamamon", 109)],
         raise_donor=49, gains_donor=49, anim_donor=49,
         req=(-1, -1, 100, -1, -1, -1, 100, 3, 15, -1, 50, -1, 21, 0x10)),
    # ORPHAN rig 0x8011CDF0. Coelamon: attribute match, 4/4 move overlap
    # (16,18,20,23), ocean favoredRegion 4, default (46,10).

    dict(type=111, name="Tentomon", src=[("Tokomon", 30)],
         raise_donor=32, gains_donor=32, anim_donor=31,
         req=(-1, -1, 1, -1, 1, -1, 1, 1, 42, -1, -1, -2, -1, 0x10)),
    # ORPHAN rig 0x8011CDB8 is unique and nothing in the pool scores above 0.400,
    # so the fallback ladder decides: Kunemon wins bones (28 vs 27), size
    # (dsize 40) and insect family. anim off Patamon -- Kunemon is (46,14).

    dict(type=113, name="Meteormon", src=[("Tsunomon", 16)],
         raise_donor=3, gains_donor=3, anim_donor=31,
         req=(-1, 1, -1, -1, 1, -1, 1, 2, 66, -1, -1, -2, -1, 0x10)),
    # ORPHAN rock rig 0x8011C750. Agumon over Gabumon: same pointer group, same
    # 22 bones, camera (550,230,-1870) vs (420,230,-1610) -- 260 more pull-back
    # for a 400-tall model. anim off Patamon.
]
# Machinedramon keeps its authored requirement row; only its sources move, to
# the two Champions that already lead to the Megadramon / MetalGreymon line the
# feature was always described in terms of. Tyrannomon reaches both.
MACHINEDRAMON_SRC = [("Tyrannomon", 8), ("Greymon", 5)]

# ---- authored constants (from the data-authoring work, not read off the disc) --
# Filled by fill_authored() below -- kept in one place on purpose.
AUTHORED = {}


def fill_authored():
    """Slot-114 data, evolution wiring, guard patches. Every 'expected' is a
    byte string read out of the EXE here, so a drifted constant refuses to
    apply rather than corrupting."""
    data = open(EXE, "rb").read()

    def rd(va, n):
        return data[va - LOAD_ADDR + HDR:va - LOAD_ADDR + HDR + n]

    extra = []
    # 1. DIGIMON_DATA[114] := the game's own Machinedramon record (from 115)
    dd = 0x8012CEB4
    stub = rd(dd + 114 * 52, 52)
    donor = rd(dd + 115 * 52, 52)
    assert stub[:20] == bytes(20), "slot 114 no longer a dev stub"
    assert donor[:13] == b"Machinedramon"
    donor = donor[:28] + bytes([3]) + donor[29:]  # attribute: Virus
    extra += bytes_patch(dd + 114 * 52, stub, donor)
    # 2. model pointer: tAKA -> MUGE pool string
    pt = 0x8011D19C + 114 * 4
    assert rd(pt, 4) == struct.pack("<I", 0x80133ED4)
    extra += bytes_patch(pt, struct.pack("<I", 0x80133ED4),
                         struct.pack("<I", 0x80133EDC))
    # 3. skeleton pointer: NULL -> Machinedramon's skeleton
    sk = 0x8011CE60 + 114 * 4
    assert rd(sk, 4) == bytes(4)
    sk115 = rd(0x8011CE60 + 115 * 4, 4)
    assert struct.unpack("<I", sk115)[0] == 0x8011CBC0
    extra += bytes_patch(sk, bytes(4), sk115)
    # 4. ORIGINAL_TYPE[114] = 115 (battle aura family)
    ot = 0x8012A84C + 114 * 2
    assert rd(ot, 2) == bytes([0xFF, 0xFF])
    extra += bytes_patch(ot, bytes([0xFF, 0xFF]), struct.pack("<h", 115))

    extra += authored_research(rd)

    AUTHORED["extra_patches"] = extra
    AUTHORED["hook_vaddr"] = 0x800EEBDC  # initializeHeap


def build_species_rows(rd, name_of, level_of):
    """Assemble the arena rows for every newly raisable species.

    Everything except the requirement row is donor-copied from a species the
    game already ships partner data for -- chosen for family and body plan, so
    the animation, camera pull-back and appetite all suit the model. The
    requirement row is authored (see NEW_SPECIES).

    INDEXING IS NOT UNIFORM and each row below states which it uses:
      EVO_REQ / RAISE / EVO_GAINS / TRAINING_ANIM / TRN2_ANIM -> [type]
      ITEM_TAKE / EVO_PATHS / EVOCHART                        -> [type - 1]
    """
    trn = open(os.path.join(OVL_DIR, "TRN_REL.BIN"), "rb").read()
    trn2 = open(os.path.join(OVL_DIR, "TRN2_REL.BIN"), "rb").read()

    def anim(img, table_va, t):
        o = table_va - OVL_BASE + t * 2
        return img[o:o + 2]

    rows = []
    for spec in NEW_SPECIES:
        t, d = spec["type"], spec["raise_donor"]
        # Donor and target must share a level: raise curves, evolution gains and
        # the training animation are all level-shaped.
        assert level_of(t) == level_of(d), (
            "%s is level %d but donor %s is level %d"
            % (spec["name"], level_of(t), name_of(d), level_of(d)))
        assert name_of(t) == spec["name"], (
            "type %d is %r, not %r" % (t, name_of(t), spec["name"]))
        # donors must themselves be inside the stock partner-line tables
        assert d < 66 and spec["gains_donor"] < 66 and spec["anim_donor"] < 68

        gains = bytearray(rd(EVO_GAINS_VA + spec["gains_donor"]
                             * EVO_GAINS_STRIDE, EVO_GAINS_STRIDE))
        gains[12:14] = struct.pack("<h", t)   # .targetDigimon is the species
        rows.append(dict(
            type=t, name=spec["name"],
            req=struct.pack("<13hBB", *(spec["req"] + (0,))),
            raise_=rd(RAISE_VA + d * RAISE_STRIDE, RAISE_STRIDE),
            gains=bytes(gains),
            item_take=rd(ITEM_TAKE_VA + (spec["raise_donor"] - 1), 1)[0],
            train=anim(trn, 0x8008F050, spec["anim_donor"]),
            trn2=anim(trn2, 0x8008DA20, spec["anim_donor"]),
        ))
    for r in rows:
        assert len(r["req"]) == 28 and len(r["raise_"]) == 28
        assert len(r["gains"]) == 14
        assert len(r["train"]) == 2 and len(r["trn2"]) == 2
    AUTHORED["species"] = rows


def authored_research(rd):
    """Constants sourced from the data-authoring work (docs/GAME.md 12.2):
    evolution wiring, guard widening, disc fixes, and the 114 entries."""
    extra = []
    # 5. raised-flag guard: DELIBERATELY NOT PATCHED ANY MORE.
    #
    #    This used to widen sltiu $at,$a0,0x3f -> 0xb4 so setDigimonRaised
    #    recorded the new types. The trigger id is species + 0x200, and the
    #    ids above the vanilla range are NOT free: decoding the shipped
    #    bytecode (tools/scan_trigger_ids.py) finds 88 of the 117 widened ids
    #    referenced by disc scripts -- mostly the "Jijimon announced X joined
    #    the city" family at 0x23C + species, which is exactly the range this
    #    roster's 52 species land in. Trigger flags are memory-card
    #    persistent, so raising a new species silently consumed a story scene,
    #    and an announcement made hasDigimonRaised() true for a species the
    #    player never had -- which evolution.c:401 uses to score evolution
    #    targets.
    #
    #    dw_roster_flags.c now REPLACES setDigimonRaised and hasDigimonRaised
    #    (game.toml mod_function_replace_funcs) and re-banks the new species
    #    onto trigger ids 0x2CD.., which no script touches. Do not reinstate
    #    a patch here: patching a function is what stops its replacement hook
    #    from ever running.
    assert rd(0x800FF7FC, 4) == struct.pack("<I", 0x2C81003F), (
        "setDigimonRaised guard is not the stock instruction; the replacement "
        "in dw_roster_flags.c assumes the vanilla body")
    # 6. evolution wiring. to[] slots skip -1 entries, so any free byte works
    #    (evolution.c:73) -- but the SOURCE must be a Champion, since the level
    #    dispatch has no Ultimate branch (see NEW_SPECIES).
    def level_of(t):
        return rd(DIGIMON_DATA_VA + t * DIGIMON_STRIDE + 29, 1)[0]

    def name_of(t):
        return rd(DIGIMON_DATA_VA + t * DIGIMON_STRIDE, 20).split(
            b"\0")[0].decode("ascii", "replace")

    used_slots = {}      # EXE sources: vaddr -> target
    arena_slots = {}     # arena sources: src_type -> [targets in slot order]

    def wire(src_name, src_type, new_type):
        """Give src_type an evolution into new_type.

        TWO DESTINATIONS, and the split is not cosmetic. EVO_PATHS_DATA holds
        only 62 records, so a source of type >= 63 has no row in the EXE at all
        -- patching one would write into TEXT_COLORS at 0x8012B91B. Stock
        sources are patched in the EXE (the plugin copies those 62 rows into the
        arena afterwards, so the edit carries over); newly-authored sources are
        written straight into the arena by the plugin instead.
        """
        # Slot 114 is an empty dev stub in the stock image; the mod fills its
        # DIGIMON_DATA record from Machinedramon (115), so that is the level it
        # actually has in play.
        tgt_level = level_of(115) if new_type == 114 else level_of(new_type)
        tgt_name = name_of(115) if new_type == 114 else name_of(new_type)
        assert level_of(src_type) == tgt_level - 1, (
            "%s (type %d, level %d) cannot evolve into %s (level %d): the "
            "dispatch at 0x800A9150 is a level chain, a source must be exactly "
            "one level below its target"
            % (src_name, src_type, level_of(src_type), tgt_name, tgt_level))
        assert name_of(src_type) == src_name, (
            "type %d is %r, not %r" % (src_type, name_of(src_type), src_name))

        if src_type <= N_EVO_PATHS_STOCK:
            base = EVO_PATHS_VA + (src_type - 1) * EVO_PATHS_STRIDE + 5
            for slot in range(6):
                va = base + slot
                if va in used_slots:
                    continue
                if rd(va, 1) == b"\xFF":
                    used_slots[va] = new_type
                    return bytes_patch(va, b"\xFF", bytes([new_type]))
            raise AssertionError("%s (type %d) has no free to[] slot"
                                 % (src_name, src_type))

        lst = arena_slots.setdefault(src_type, [])
        assert len(lst) < 6, ("%s (type %d) already has 6 evolutions"
                              % (src_name, src_type))
        lst.append(new_type)
        return []

    for spec in NEW_SPECIES:
        for src_name, src_type in spec["src"]:
            extra += wire(src_name, src_type, spec["type"])
    for src_name, src_type in MACHINEDRAMON_SRC:
        extra += wire(src_name, src_type, 114)

    # Every arena source must itself be an authored species, or it can never be
    # reached and its targets are unreachable with it.
    authored = {s["type"] for s in NEW_SPECIES} | {114}
    orphan = sorted(t for t in arena_slots if t not in authored)
    assert not orphan, "arena evolution sources that are not authored: %s" % orphan
    AUTHORED["evo_wire"] = [(t, i, tgt)
                            for t in sorted(arena_slots)
                            for i, tgt in enumerate(arena_slots[t])]

    # 8. The game's own three evolution items, un-gated.
    #
    # Items 125 "Giga Hand", 126 "Noble Mane" and 127 "Metalbanana" are
    # finished: named, described ("Digivolve to Gigadramon!"), priced, with
    # icons and handlers. handleEvoItems (0x800C3864) routes exactly 0x7D-0x7F
    # down a straight-line path that writes EVOLUTION_TARGET (64 / 63 / 65) and
    # falls through to the kick -- no level check anywhere on it.
    #
    # They were unusable for two reasons, and this project has now removed
    # both. Their targets 63/64/65 had no partner-line table rows (fixed: all
    # three are authored above), and partnerWillRefuseItem gates them on the
    # partner's level -- item 126 demands level 3, items 125/127 demand level 4.
    #
    # Two instructions form a range check: everything below 0x7D leaves at
    # 0x800A736C and everything from 0x80 up leaves at 0x800A7378, so the
    # fall-through into the level tests is reached by exactly those three ids.
    # Turning that second branch unconditional sends them to the same exit as
    # every other item, skipping only the level tests. Just the rs field
    # changes, $at -> $zero: one byte of the four.
    g2 = 0x800A7378
    assert rd(g2, 4) == struct.pack("<I", 0x1020004F), "patch site drifted"
    extra += word_patch(g2, 0x1020004F, 0x1000004F)

    # 9. Prosperity Points count the new recruits.
    #
    # recalculatePPandArena (main.c:405) sweeps recruit triggers 0xC8+i over
    # i = 3..0x3A and adds (level - 2) per recruited species, so every species
    # this mod adds was worth nothing to the town's prosperity. Widening the
    # bound fixes that.
    #
    # 114 AND NOT 180. pp is a uint8_t feeding writePStat, and the running
    # total is truncated by `andi $s1,$v0,0xFF` at 0x800EFAA0/0x800EFAC4.
    # Summing (level-2) over the qualifying species gives 100 at the stock
    # bound of 59, 196 at 114 -- and 312 at 180, which wraps and would make a
    # fully-recruited town report a near-empty one. Computed from the real
    # DIGIMON_DATA levels, not estimated.
    pp = 0x800EFAD4
    assert rd(pp, 4) == struct.pack("<I", 0x2A01003B), "PP loop bound drifted"
    extra += word_patch(pp, 0x2A01003B, 0x2A010072)

    # 9b. Moves that only animate (MOVE_FIXES).
    for t, (slot, old, new) in sorted(MOVE_FIXES.items()):
        va = DIGIMON_DATA_VA + t * DIGIMON_STRIDE + DD_MOVES + slot
        assert rd(va, 1) == bytes([old]), "type %d move slot %d drifted" % (t, slot)
        extra += bytes_patch(va, bytes([old]), bytes([new]))

    # 10. Evolution-chart cursor: stop empty cells opening a bogus page.
    #
    # tickPlayerMenu reverse-looks-up the cursor position against the 62 chart
    # cells. It presets selection = -1 (0x800B98B0/B8), then scans a0 = 0..61 --
    # but BOTH the match branch and the loop-exhausted fall-through arrive at
    # the unconditional store at 0x800B992C:
    #
    #     addi $v0,$a0,0x1  ;  sh $v0,-28140($gp)
    #
    # A match can only produce 1..62, so 63 is unambiguously "no match" -- and
    # 63 is Panjyamon under this mod, whose confirm handler gates only on
    # hasDigimonRaised, which the widened raised-flag guard now satisfies. The
    # grid has 20 empty cells, every one of which opens a page for a Digimon
    # the player did not select.
    #
    # The store cannot simply be branched over: it sits one instruction after
    # the loop branch, and the intervening delay slot always executes. So the
    # loop tail is reordered instead -- the bound test moves up one word and
    # the a1 stride becomes the loop branch's delay slot, which frees a whole
    # word for an unconditional jump past the store:
    #
    #   9918  addi $a0,$a0,1        (unchanged)
    #   991C  slti $at,$a0,0x3E     <- moved up
    #   9920  bnez $at,0x800B98E0   <- loop
    #   9924  addi $a1,$a1,8        <- delay slot; must run every iteration
    #   9928  b    0x800B9934       <- exhausted: skip the store entirely
    #   992C  addi $v0,$a0,1        (delay slot, harmless; also the match entry)
    #   9930  sh   $v0,-28140($gp)  (unchanged)
    #
    # The match path still enters at 0x992C and stores, so selection is
    # untouched for every real cell. The loop's initial entry branch at
    # 0x800B98D8 has to follow the bound test up one word.
    chart = [
        (0x800B98D8, 0x10000011, 0x10000010),   # b 0x9920 -> b 0x991C
        (0x800B991C, 0x20A50008, 0x2881003E),   # addi a1 -> slti at
        (0x800B9920, 0x2881003E, 0x1420FFEF),   # slti at -> bnez at,0x98E0
        (0x800B9924, 0x1420FFEE, 0x20A50008),   # bnez    -> addi a1 (delay)
        (0x800B9928, 0x00000000, 0x10000002),   # nop     -> b 0x9934
    ]
    for va, old, new in chart:
        assert rd(va, 4) == struct.pack("<I", old), (
            "chart cursor site 0x%08X drifted: %s" % (va, rd(va, 4).hex()))
        extra += word_patch(va, old, new)

    build_species_rows(rd, name_of, level_of)
    # NOTE the ordering these two patches depend on: they edit EVO_PATHS_DATA
    # in the EXE image, and that table is now relocated. Manifest patches are
    # applied to guest RAM before initializeHeap runs, and the plugin's arena
    # copy is taken at that hook, so the copy inherits them. Keeping them as
    # guarded EXE patches (rather than authoring bytes in the plugin) keeps
    # the drift check: a changed EXE refuses to apply instead of corrupting.

    # 7. Offense/MP training animation ids. Both tables are s8[68][2] in an
    #    overlay indexed by raw type, so type 114 read 92 bytes past the end
    #    (TRN: the string "Give it all you ", giving invalid anim 101; TRN2:
    #    zeros, and threshold 0 soft-locks MP training). 0.2.0 shipped this as
    #    two disc patches that rewrote those string bytes in place. Both
    #    tables are now relocated into the arena instead, so the entry is
    #    authored data and the string is left intact. Anim 46 is the row 60 of
    #    66 partners share, proven present in the MUGE skeleton.
    #    Byte [1] is the frame the impact lands on: a per-frame counter is
    #    compared with == before the hit FX and sound fire (trn_off.c:145).
    #    0.2.0's in-place patch rewrote only byte [0] of "e ", so it inherited
    #    the string's space (0x20 = 32 frames) as the impact frame -- three
    #    times the 0x0A every other user of animation 46 uses, and outside the
    #    0x08..0x1E range of the whole stock table. Authored properly here.
    AUTHORED["train_anim_114"] = bytes([0x2E, 0x0A])
    AUTHORED["trn2_anim_114"] = bytes([0x2E, 0x0A])

    # authored table entries (filled into the arena by dw_roster.c)
    AUTHORED["evo_req_114"] = struct.pack(
        "<13hBB",
        -1,     # digimon: any current form
        500,    # hp/10   -> 5000
        500,    # mp/10   -> 5000
        500,    # offense
        500,    # defense
        400,    # speed
        400,    # brains
        5,      # care mistakes (max, flags bit4)
        50,     # weight +/-5 (Megadramon-profile default weight)
        100,    # discipline
        -1,     # happiness: unchecked
        50,     # battles (min)
        35,     # techniques learned
        0x10, 0)
    # RAISE_DATA donor: Megadramon -- same body plan, biggest appetite tier,
    # deepest camera pull-back (fits the 400x600 model)
    AUTHORED["raise_114"] = bytes.fromhex(
        "02060a0e1216ffff502d0b002400b0040e30040300320000cc0154fc")
    AUTHORED["evo_gains_114"] = struct.pack(
        "<7h", 6000, 6000, 600, 500, 600, 500, 114)
    AUTHORED["item_take_114"] = 0x0F
    AUTHORED["loadmmd_vaddr"] = 0x800A1F68
    AUTHORED["loadmmdasync_vaddr"] = 0x800A2810
    return extra


def main():
    check_only = "--check" in sys.argv
    data = open(EXE, "rb").read()
    check_moves_usable(lambda va, n: data[va - LOAD_ADDR + HDR:va - LOAD_ADDR + HDR + n])
    saves_inc = save_inc_text(save_stand_ins(lambda va, n: data[va - LOAD_ADDR + HDR:va - LOAD_ADDR + HDR + n]))
    cup_runtime_data(data)              # the run-time cup rebuild must keep every stock entry (roster_cups.diff)
    print("cup lists: the run-time rebuild keeps every stock entry and adds only roster ids (both editions)")
    fill_authored()

    # The roster's own gate: the versus select site's first word, which only the roster rewrites (lui at,0x9F00).
    # The old gate, an EVO_REQ lui in getInTrainingEvolutionTarget, is no longer patched: Task 6 replaces that function.
    import roster_cups
    detect = roster_cups.VS_SITES["select"]
    assert roster_cups.vs_words("select", OFF_VS_REMAP)[0] == 0x3C019F00 \
        and roster_cups.VS_STOCK["select"][0] >> 16 != 0x3C01, "the versus select site no longer opens with lui at"

    # stock overlay table contents, baked for the plugin (see the .inc note)
    def ovl_stock(name):
        fn, base, size = CORE.STOCK[name]
        img = open(os.path.join(OVL_DIR, fn), "rb").read()
        return img[base - OVL_BASES[fn]:base - OVL_BASES[fn] + size]
    stock_train = ovl_stock("TRAIN_ANIM")
    stock_trn2 = ovl_stock("TRN2_ANIM")
    assert len(stock_train) == 136 and len(stock_trn2) == 136
    stock_glyph = ovl_stock("STD_GLYPH")
    assert len(stock_glyph) == 112 * 14

    # Battle-banner names for the two types that overran the table.
    #
    # These are katakana glyph indices, and both are COMPOSED from rows the
    # game itself renders rather than decoded from a font map -- which is why
    # they can be trusted.
    #
    # 0x3D is a segment separator, visible in every compound name:
    # MegaSeadramon is MEGA|SEADRAMON, SkullGreymon SUKARU|GUREIMON,
    # WaruMonzaemon WARU|MONZAEMON. So WaruSeadramon is exactly
    # WaruMonzaemon's "WARU" + separator, followed by Seadramon's own row.
    #
    # Meteormon (メテオモン) is built from three independently cross-checked
    # glyphs: ME 0x33 (first glyph of MegaSeadramon, and of BlueMeramon's
    # "MERA"), TE 0x1B (Etemon and Tekkamon), O 0x04 (Ogremon), then the
    # "MON" suffix 0x34 0x15 every name in the table ends with.
    def glyph_row(t):
        return stock_glyph[t * 14:(t + 1) * 14]

    waru = glyph_row(70)[:2]              # WA RU
    seadramon = glyph_row(10).rstrip(b"\0")
    row112 = waru + b"\x3d" + seadramon
    row113 = bytes([0x33, 0x1B, 0x04, 0x34, 0x15])
    assert waru == b"\x0f\x07", waru.hex()
    assert seadramon == bytes([0x11, 0x2D, 0x1F, 0x1C, 0x05, 0x34, 0x15])
    assert len(row112) <= 14 and len(row113) <= 14
    AUTHORED["glyph_112"] = row112 + bytes(14 - len(row112))
    AUTHORED["glyph_113"] = row113 + bytes(14 - len(row113))
    # Machinedramon (ムゲンドラモン), now that it can enter a cup: MU from Muchomon's row
    # (ムーチョモン), GE from Geremon's (ゲレモン, dakuten 0x1F + KE), N from the "MON"
    # suffix every row ends with, DORAMON from Megadramon's (メガドラモン).
    mu, ge, n = glyph_row(93)[:1], glyph_row(87)[:2], glyph_row(54).rstrip(b"\0")[-1:]
    doramon = glyph_row(54).rstrip(b"\0")[3:]
    assert (mu, ge, n, doramon) == (b"\x32", b"\x1f\x0b", b"\x15", b"\x1f\x1c\x05\x34\x15"), (mu, ge, n, doramon)
    row114 = mu + ge + n + doramon
    AUTHORED["glyph_114"] = row114 + bytes(14 - len(row114))

    out = [
        "# Digimon World - Expanded Roster. Generated by",
        "# tools/gen_roster_mod.py; regenerate rather than hand-editing.",
        "",
        "format_version = 13",
        'id = "%s"' % PKG_ID,
        'version = "%s"' % PKG_VER,
        'name = "Expanded Roster"',
        'author = "DigimonWorldVanilla"',
        'description = "Grows every type-indexed partner table beyond its '
        'stock size, then makes %d Digimon raisable: %d that shipped on the '
        'disc as enemies only, with finished models, animations, textures, '
        'voices and battle auras the game never let you raise, plus '
        'Machinedramon in the one unused slot. Sixteen new Rookies, '
        'twenty-three new Champions, six new Ultimates. Powered by table '
        'relocation into enhancement memory."'
        % (len(NEW_SPECIES) + 1, len(NEW_SPECIES)),
        'resolver = "declarative"',
        'save_compatibility = "isolated"',
        "",
        "[[target]]",
        'game_id = "%s"' % GAME_ID,
        "",
        "[[feature]]",
        'id = "roster"',
        'name = "%d new raisable Digimon"' % (len(NEW_SPECIES) + 1),
        'description = "Relocates and grows all eight type-indexed partner '
        'tables, then authors %d species into the headroom: model, skeleton, '
        'battle auras, stats, training animations and an evolution path for '
        'each. Weight still decides, and the classic evolutions still happen '
        'exactly as they always did. The touched functions run interpreted '
        'until the background compiler rebuilds them natively."'
        % len(NEW_SPECIES),
        'group = "Roster"',
        "default_enabled = false",
        "",
        "# The tables live in dw.core's arena (tools/gen_content_core.py). The requirement",
        "# activates the core over a stale explicit off; with 1.5 on, roster-15 runs in",
        "# this feature's place and the requirement is not derived (docs/INTERNALS.md 3.6).",
        "[[requirement]]",
        'feature = "roster"',
        'package = "dw.core"',
        'requires_feature = "core"',
        "",
        "# The native side: dw_roster.c writes the roster's rows into the core's",
        "# layout. Activation only fires for manifest-selected ids.",
        "[[plugin]]",
        'feature = "roster"',
        'id = "dw.roster"',
        "",
    ]
    out += std_bracket_patches(open(os.path.join(OVL_DIR, "STD_REL.BIN"), "rb").read(), "roster")
    out += roster_vs_patches(open(os.path.join(OVL_DIR, "VS_REL.BIN"), "rb").read())
    out += AUTHORED["extra_patches"]
    # THE INVARIANT (dw_evolution.c:29-31): no roster code patch inside a function a later task replaces.
    ranges = CORE.excluded_ranges(data)
    for line in out:
        if line.startswith("address = "):
            va = int(line.split("=")[1], 16)
            hit = CORE.inside(ranges, va)
            assert not hit, "roster patch 0x%08X lands inside %s (Task %d)" % (va, hit[2], hit[3])

    dest = os.path.join(ROOT, "mods", "preloaded", "packages", PKG_ID, PKG_VER, "manifest.toml")
    marker = "# ---- generated by tools/gen_roster_dw15.py below this line"
    old = open(dest, encoding="utf-8").read() if os.path.exists(dest) else ""
    tail = marker + old.split(marker, 1)[1] if marker in old else ""     # the 1.5 edition: rerun gen_roster_dw15.py
    # One blank line before the marker, as gen_roster_dw15.py writes it, so the two generators agree.
    manifest = "\n".join(out).rstrip("\n") + "\n\n" + tail if tail else "\n".join(out) + "\n"

    inc = [
        "/* Generated by tools/gen_roster_mod.py -- regenerate, don't edit.",
        " * The arena's offsets and sizes are the core's: content/dw_content_layout.inc. */",
        "#define ROSTER_DETECT_LUI_VADDR 0x%08Xu  /* the versus select site: lui at,0x9F00 with the roster on */"
        % detect,
        "#define ROSTER_HOOK_VADDR 0x%08Xu" % AUTHORED["hook_vaddr"],
        "#define ROSTER_LOADMMD_VADDR 0x%08Xu" % AUTHORED["loadmmd_vaddr"],
        "#define ROSTER_LOADMMDASYNC_VADDR 0x%08Xu"
        % AUTHORED["loadmmdasync_vaddr"],
        "",
        "static const unsigned char k_evo_req_114[28] = { %s };" %
        ", ".join("0x%02X" % b for b in AUTHORED["evo_req_114"]),
        "static const unsigned char k_raise_114[28] = { %s };" %
        ", ".join("0x%02X" % b for b in AUTHORED["raise_114"]),
        "static const unsigned char k_evo_gains_114[14] = { %s };" %
        ", ".join("0x%02X" % b for b in AUTHORED["evo_gains_114"]),
        "static const unsigned char k_item_take_114 = 0x%02X;" %
        AUTHORED["item_take_114"],
        "",
        "/* Stock contents of the two overlay tables. Unlike the EXE tables,",
        " * these cannot be copied out of guest RAM at the fill hook: TRN and",
        " * TRN2 are not resident until the player enters a gym, long after",
        " * initializeHeap. Baked from the overlay images at generation time",
        " * and asserted equal-length. */",
        "static const unsigned char k_train_anim_stock[%d] = { %s };"
        % (len(stock_train), ", ".join("0x%02X" % b for b in stock_train)),
        "static const unsigned char k_trn2_anim_stock[%d] = { %s };"
        % (len(stock_trn2), ", ".join("0x%02X" % b for b in stock_trn2)),
        "static const unsigned char k_train_anim_114[2] = { %s };" %
        ", ".join("0x%02X" % b for b in AUTHORED["train_anim_114"]),
        "static const unsigned char k_trn2_anim_114[2] = { %s };" %
        ", ".join("0x%02X" % b for b in AUTHORED["trn2_anim_114"]),
        "",
        "/* Battle-intro name banner: 112 stock rows of 14, plus the two types",
        " * that used to read the overlay's string pool. Baked, because",
        " * STD_REL.BIN is not resident when the arena is filled. */",
        "static const unsigned char k_std_glyph_stock[%d] = { %s };"
        % (len(stock_glyph), ", ".join("0x%02X" % b for b in stock_glyph)),
        "static const unsigned char k_std_glyph_112[14] = { %s };  /* WaruSeadramon */"
        % ", ".join("0x%02X" % b for b in AUTHORED["glyph_112"]),
        "static const unsigned char k_std_glyph_113[14] = { %s };  /* Meteormon */"
        % ", ".join("0x%02X" % b for b in AUTHORED["glyph_113"]),
        "static const unsigned char k_std_glyph_114[14] = { %s };  /* Machinedramon */"
        % ", ".join("0x%02X" % b for b in AUTHORED["glyph_114"]),
        "",
    ] + roster_cup_include(data) + [
        "static const unsigned char k_vs_remap[180] = { %s };" % ", ".join(
            "%d" % b for b in roster_cups.vs_remap(set([sp["type"] for sp in NEW_SPECIES] + [114]))),
        "/* Cup bracket projectile icons for 112-114, from a donor's row: {type, donor}. */",
        "static const unsigned char k_std_icon_donors[%d][2] = { %s };"
        % (len(STD_ICON_DONORS), ", ".join("{ %d, %d }" % kv for kv in sorted(STD_ICON_DONORS.items()))),
        "",
        "/* Newly raisable species. One row each; the plugin walks this table",
        " * so adding a species is a generator edit, not a plugin edit.",
        " * NOTE the mixed indexing -- item_take is written at [type-1], the",
        " * rest at [type]. */",
        "typedef struct {",
        "    unsigned char type;",
        "    unsigned char req[28];",
        "    unsigned char raise_[28];",
        "    unsigned char gains[14];",
        "    unsigned char item_take;",
        "    unsigned char train[2];",
        "    unsigned char trn2[2];",
        "} RosterSpecies;",
        "",
    ]
    body = []
    for r in AUTHORED["species"]:
        j = lambda bs: ", ".join("0x%02X" % b for b in bs)
        body.append("    { /* %s */ %d," % (r["name"], r["type"]))
        body.append("      { %s }," % j(r["req"]))
        body.append("      { %s }," % j(r["raise_"]))
        body.append("      { %s }," % j(r["gains"]))
        body.append("      0x%02X, { %s }, { %s } },"
                    % (r["item_take"], j(r["train"]), j(r["trn2"])))
    inc += ["static const RosterSpecies k_species[%d] = {"
            % len(AUTHORED["species"])] + body + ["};", ""]

    # Evolution wiring for sources that have no row in the stock EXE table
    # (type > 62). These are written into the arena AFTER the species loop,
    # because that loop terminates a pathless species' own row with 0xFF.
    wire = AUTHORED["evo_wire"]
    inc += [
        "/* Evolution paths whose SOURCE is itself newly authored. Stock",
        " * sources (type <= 62) are patched in the EXE and copied into the",
        " * arena with the rest of the table; these have no EXE row at all, so",
        " * the plugin writes them directly. {source type, to[] slot, target}",
        " * -- the slot index, not the byte offset. */",
        "typedef struct { unsigned char src, slot, target; } RosterWire;",
        "static const RosterWire k_evo_wire[%d] = {" % max(len(wire), 1),
    ]
    if wire:
        inc += ["    { %3d, %d, %3d }," % w for w in wire]
    else:
        inc += ["    { 0, 0, 0 },   /* none */"]
    inc += ["};", ""]

    outputs = {dest: manifest, os.path.join(ROOT, "dw_roster_data.inc"): "\n".join(inc), SAVES_INC: saves_inc}
    stale = 0
    for path, text in outputs.items():
        if check_only:
            same = os.path.exists(path) and open(path, encoding="utf-8").read() == text
            print("--check: %s is %s" % (os.path.basename(path), "current" if same else "STALE"))
            stale += not same
        else:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("wrote %s" % path)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
