#!/usr/bin/env python3
"""Generate dw.core, the always-on content system's package: its manifest and content/dw_content_layout.inc.

WHAT IT DOES. Every species table grows to 255 rows (ids 0-254; 0xFF means "none") in one fixed block of the
Expansion arena at 0x9F000000 (docs/INTERNALS.md 3.6, decision 4), and every lui/lo16 pair that materialises one of
the stock tables, in the executable and in all sixteen overlays, is retargeted there by a guarded patch. The relocation
used to be the Expanded Roster's (tools/gen_roster_mod.py); the roster is now data on top of this layout. The
dw.content plugin (Task 5) allocates the block and fills it; until it exists the manifest's plugin is unavailable and
the plan refuses to launch.

  - The census is asserted per table and per image (WANT). A different count means the scanner or the disc changed:
    stop and look, never adjust the number to fit.
  - EXCLUDE: no patch lands inside a function a later task replaces (THE INVARIANT, dw_evolution.c:29-31). Sites in
    one are left for the replacement, which reads the arena itself; the generator fails if any patch lands inside.
  - Overlay images and their LBAs come from the disc's file table, and every expected byte from the disc.
  - Every patched lui is checked to feed only retargeted sites, and every rewritten pair is decoded back.

  python tools/gen_content_core.py            # write the manifest and the layout include
  python tools/gen_content_core.py --check    # verify both are current; writes nothing
"""
import bisect
import glob
import os
import re
import struct
import sys
import tomllib
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from mips_reloc import (OVL_BASES, disc_bytes_patch, disc_offset, retarget_hilo, scan_image,  # noqa: E402
                        word_patch)

PKG_ID, PKG_VER, FEATURE = "dw.core", "1.0.0", "core"
MANIFEST = os.path.join(ROOT, "mods", "preloaded", "packages", PKG_ID, PKG_VER, "manifest.toml")
# The 1.5 Digimon toggle (content/dw15_prepare.cpp): its own package, so with it off the plan fingerprint is unchanged.
DW15_PKG = "dw.dw15digimon"
# The 1.5 patch (assets/digimon_world_1_5_test1.bps): the stock disc it reads and the 1.5 image it builds.
DW15_SOURCE_SHA256 = "06084490ea0db34099b31495ccba4ec18fb0ff25c7683c508e9d2db93d4495f4"
DW15_TARGET_SHA256 = "c51099d7b2cf44401eca5a54f7838f85205bccfff207b72dc2de7675ec6b8826"
DW15_MANIFEST = os.path.join(ROOT, "mods", "preloaded", "packages", DW15_PKG, PKG_VER, "manifest.toml")
LAYOUT_INC = os.path.join(ROOT, "content", "dw_content_layout.inc")
SYMBOLS = os.path.normpath(os.path.join(ROOT, "..", "dw_decomp", "config", "us", "symbols.txt"))
LOAD_ADDR, CODE_END = 0x80090800, 0x80113A60     # code subsegments end at CODE_END (dw_decomp main.yaml)

ARENA, ARENA_SIZE = 0x9F000000, 0x28000          # INTERNALS 3.6 decision 4: one size for every pack set
N_ROWS, N_STOCK = 255, 180
N_SLOTS = N_ROWS - N_STOCK
PARTNER_BUFFER = 0x18800                         # the largest model the partner buffer holds
# The per-save raised set, one bit a key: bit 0 unused, bits 1..16384 a pack Digimon's slot entry index (at most
# content_registry.h's CONTENT_LAUNCH_MAX_PACKS x CONTENT_PACK_MAX_FOLDERS entries load; dw_content.cpp asserts it),
# then stock 63-65. A load-time limit, the same block for every pack set.
RAISED_BITS = 1 + 64 * 256 + 3
# The per-save learned moves past the card's 64 bits (dw_moves.cpp): bit i is move-list index 64 + i, one bit for every
# entry a launch can load (each could be a move), the same bound as the raised set; dw_moves.cpp asserts it.
LEARNED_BITS = 64 * 256
N_MAP_FIRST, N_MAP_SLOTS = 239, 14   # MAP_ENTRIES rows 239-252 (docs/GAME.md 3.1): the map-row slot table

# ---- the layout -------------------------------------------------------------------------------------------------
# (name, row bytes, rows). The roster's small tables come first, below 0x8000, so their %hi stays 0x9F00: the roster's
# versus remap code (roster_cups.vs_words) needs that. The species tables start at 0x8000 and share one %hi window.
LOW = [
    ("EVO_REQ", 28, N_ROWS), ("RAISE", 28, N_ROWS), ("EVO_GAINS", 14, N_ROWS), ("ITEM_TAKE", 1, N_ROWS),
    ("VS_REMAP", 1, N_ROWS),
    ("EVO_PATHS", 16, N_ROWS),        # wide: u8 from[8], to[8], 0xFF-terminated, indexed by type: only the native
                                      # choosers read it (dw_evolution.c); dw_content.cpp fills it
    ("TRAIN_ANIM", 2, N_ROWS), ("TRN2_ANIM", 2, N_ROWS), ("STD_GLYPH", 14, N_ROWS),
    ("STD_ICONS", 1, N_ROWS),
    ("EVO_PATHS_STOCK", 11, 128),     # stock format, int8 from[5], to[6], rows 0-127: the source of the wide paths and
                                      # the native chart's detail box (Ruling B)
    # Part 9 Phase A (move lend, dw_moves / content_moves): the arena blocks the learnable-move lend uses
    ("MOVE_LEND", 16, 17),            # row 0 {u8 count}; rows 1-16 {u8 L, u8 species, u8 slot k, u8 borrowed old byte or
    #                                   0xFF, u16 move index, u8 fighter, u8 equip slot, u32 the fighter entity's
    #                                   original animPtr, u32 the fighter entity}
    ("MOVE_LEND_NAMES", 20, 16),      # the lent moves' names, as drawString reads them
    ("MOVE_EQUIP", 16, 1),            # three {u16 move index, 0 none; u8 species; u8 pad} for equip slots 0-2 (dw_moves),
    #                                   then the last load's kept lines (content_saves.cpp KEPT_EQUIP): u8 species,
    #                                   u8 kept slot bits, u8 1 + the fill's slot (0 none), u8 the fill's byte
    ("MOVE_ALIAS", 0x3E * 4, 4),      # one animation table copy per species, entries 0..0x3D: u32 offsets from the
    #                                   table's base, as startAnimation reads them (src/main/anim.c:212-218)
    # Part 9 Phase B (battle learning, registrations; content_move_lend.h LendSource)
    ("CHAR_EQUIP", 0x44, 1),          # u16 the map id it was served for, u16 pad, then 8 records x 4 slots x u16 move
    #                                   index, 0 none: the pack moves of a pack map's characters (content_maps.cpp)
    ("MOVE_FOUGHT", 0x44, 1),         # u8 count, then 16 x {u8 L, u8 pad, u16 move index}: the fight's lent numbers
    ("REG_EQUIP", 10, 40),            # 40 registrations x {3 slots x u16 move index, u32 stamp}
    ("VS_EQUIP", 6, 80),              # 2 cards x 40 registrations x 3 slots x u16 move index
]
SPECIES = [
    ("DIGIMON_DATA", 0x34, N_ROWS), ("SKELETONS", 4, N_ROWS), ("MMD_NAMES", 4, N_ROWS),
    ("ORIGINAL_TYPES", 2, N_ROWS), ("VBALL_SOUND", 1, N_ROWS),
]
REST = [
    ("SLOT_BONES", 64 * 2, N_SLOTS),  # 64 bones of {s8 obj, s8 parent} per slot (the loader enforces the cap)
    ("SLOT_MODEL_NAMES", 16, N_SLOTS),
    ("SLOT_TABLE", 8, N_SLOTS),       # Task 7
    ("REGISTRY_HASH", 32, 1),
    ("PACK_VARS", 4, 1024),           # Task 9
    ("EVL_SHARDS", PARTNER_BUFFER * 6 // 8, 1),   # see shard_bound()
    ("RAISED_SET", 1, (RAISED_BITS + 7) // 8),     # Part 2 Task 3, appended (Part 2 also took EVOCHART out of LOW,
    #                                                which moved every offset after it)
    ("SAVE_STAMP", 4, 4),             # the loaded save's record identity (content_saves.cpp): flags, checksum, payload
    ("CHART_STATE", 32, 1),           # Part 2 Task 4 (dw_chart.cpp): u16 page, u16 detail page, +8 a name for drawString
    ("LEARNED_EXTRA", 1, LEARNED_BITS // 8),   # Part 2 Task 7 (dw_moves.cpp): learned moves 64 and up, one bit each
    ("MOVE_STATE", 16, 1),            # Part 2 Task 7 (dw_moves.cpp): u16 Tech page, i16 the row the page label left
    ("FINISHER_LEND", 256, 1),        # Part 3 Phase B (content_finisher.cpp): this fight's lent finishers, 4 records
    #                                   {u8 id, u8 type, u8 multiplier, u8 flags}, then 4 names of 20 B
    ("VOICE_PENDING", 16, 1),         # Part 3 Phase C (content_voice.cpp): u8 per sound bank (vab 0-9), the slot whose
    #                                   own voice bytes the bank is waiting for; 0 none
    ("STARTER_STATE", 16, 1),         # Part 4 Phase A (content_starter.cpp): u8 pending, u8 value, u8 list open, u8 cursor,
    #                                   u8 top row, u8 stats pending, u8 the answer's state, u8 answered
    ("EGG_STATE", 16, 1),             # Part 4 Phase B (content_egg.cpp): the rebirth's egg pick and the egg box's list
    # Part 7 Phase A (content_items.cpp): the four item tables at 255 rows (ids 0-254; rows 0-127 stock, 128-254 the
    # pack slots), one %hi window, then the slot table and each slot's description text (47 bytes + NUL).
    ("ITEM_PARA", 32, N_ROWS), ("ITEM_DESCS", 4, N_ROWS), ("ITEM_CLUT", 1, N_ROWS), ("ITEM_FUNCTIONS", 4, N_ROWS),
    ("ITEM_SLOT_TABLE", 8, N_ROWS - 128), ("ITEM_DESC_TEXT", 48, N_ROWS - 128),
    ("ITEMS_KEPT", 16, 17),           # Part 7 Task 7 (content_saves.cpp): the record lines a load could not put back,
    #                                   tied to the stamp: u32 x3 the stamp's words, u32 n, then 128 {u8 index, u8 count}
    ("MAP_SLOT_TABLE", 8, N_MAP_SLOTS),  # Part 8 Phase A (content_maps.cpp): the map-row slot table, MAP_ENTRIES rows
    #                                   239-252 (247-249 always reserved: rows the stock disc uses)
    ("FLAG_SCRATCH", 4, 1),           # Part 8 Phase B (content_flags.cpp): the word getTriggerOffset returns for a call
    #                                   id; a test's answer is its bit 0
    ("FLAG_BITS", 1, 512),            # Part 8 Phase C (content_flags.cpp): the pack flags, one bit each, 4,096 across
    #                                   all packs, numbered at registry load in the call table's order
]
N_ITEM_STOCK = 128
N_ITEM_SLOTS = N_ROWS - N_ITEM_STOCK
ITEM_TABLES = ["ITEM_PARA", "ITEM_DESCS", "ITEM_CLUT", "ITEM_FUNCTIONS"]


def build_layout():
    """-> {name: (offset, stride, rows)}, 16-byte aligned."""
    out, off = {}, 0
    for group, start in ((LOW, 0), (SPECIES, 0x8000), (REST, None)):
        if start is not None:
            assert off <= start, "the tables before 0x%X end at 0x%X" % (start, off)
            off = start
        for name, stride, rows in group:
            out[name] = (off, stride, rows)
            off = (off + stride * rows + 15) & ~15
    assert off <= ARENA_SIZE, "layout ends at 0x%X, past the 0x%X block" % (off, ARENA_SIZE)
    for name, (o, s, r) in out.items():
        if any(name == n for n, _s, _r in SPECIES):    # one %hi window, so a lui shared by two fields agrees
            assert (ARENA + o + 0x8000) >> 16 == (ARENA + o + s * r - 1 + 0x8000) >> 16, name
    # The item tables likewise, all four in one window: a lui shared by two of them agrees.
    lo, (o, s, r) = out[ITEM_TABLES[0]][0], out[ITEM_TABLES[-1]]
    assert (ARENA + lo + 0x8000) >> 16 == (ARENA + o + s * r - 1 + 0x8000) >> 16, "the item tables span two %hi windows"
    return out, off


LAYOUT, LAYOUT_END = build_layout()

# ---- the stock tables and where their sites may be ----------------------------------------------------------------
# arena name -> (owning overlay or None for the executable, stock address, stock size). EXE tables sit at 0x8011-
# 0x8012, which no overlay maps, so every image is scanned for them. Overlay tables sit inside an address window
# several overlays share, so each is scanned only in its own overlay.
STOCK = {
    "EVO_REQ": (None, 0x8012ABEC, 63 * 28),
    "RAISE": (None, 0x801225BC, 66 * 28),
    "EVO_GAINS": (None, 0x8012B2D0, 66 * 14),
    "ITEM_TAKE": (None, 0x80122D24, 67),
    "EVO_PATHS_STOCK": (None, 0x8012B66C, 62 * 11),
    "DIGIMON_DATA": (None, 0x8012CEB4, N_STOCK * 0x34),
    "SKELETONS": (None, 0x8011CE60, N_STOCK * 4),          # DIGIMON_SKELETONS
    "MMD_NAMES": (None, 0x8011D19C, N_STOCK * 4),          # PTR_DIGIMON_FILE_NAMES
    "ORIGINAL_TYPES": (None, 0x8012A84C, N_STOCK * 2),     # ORIGINAL_DIGIMON_TYPES
    "VBALL_SOUND": (None, 0x80127F40, N_STOCK),            # DIGIMON_VBALL_SOUND_ID
    "TRAIN_ANIM": ("TRN_REL.BIN", 0x8008F050, 68 * 2),     # TRAINING_ANIM_IDS
    "TRN2_ANIM": ("TRN2_REL.BIN", 0x8008DA20, 68 * 2),     # TRN2_D_8008DA20
    "STD_GLYPH": ("STD_REL.BIN", 0x80079CBC, 112 * 14),    # the battle-intro name banner
    "STD_ICONS": ("STD_REL.BIN", 0x8007A50C, 112),         # the cup bracket's projectile icons
    "ITEM_PARA": (None, 0x801269DC, 128 * 32),
    "ITEM_DESCS": (None, 0x801279DC, 128 * 4),
    "ITEM_CLUT": (None, 0x80127BDC, 128),                  # ITEM_CLUT_DATA
    "ITEM_FUNCTIONS": (None, 0x80127C88, 128 * 4),
}
# The stock item tables' span (EVOLUTION_ITEM_TARGET, 0x80127C5C-0x80127C87, inside it, stays): nothing may point
# into it or write it (check_item_data_refs, item_writes).
ITEM_SPAN = (STOCK["ITEM_PARA"][1], STOCK["ITEM_FUNCTIONS"][1] + STOCK["ITEM_FUNCTIONS"][2])
# Sites counted in WANT that are never retargeted: {(image, lui or lo address): (the target asserted, why)}.
SITE_KEEP = {("EXE", 0x800A745C): (0x80127C15, "partnerWillRefuseItem reads EVOLUTION_ITEM_TARGET[id] as ITEM_CLUT_DATA "
                                               "+ 0x39 + id - 0x80 (the US alias, partner_impl.c:1426-1429); that "
                                               "table is not relocated")}
# The item sites by address (recon items-recon.md 1): {(image, table): addresses, each the site's lui or its lo}, and
# ITEM_PARA's by field offset {offset: sites}.
ITEM_SITES = {("EXE", "ITEM_DESCS"): {0x800DC64C, 0x800FD754, 0x800FD770},
              ("EXE", "ITEM_FUNCTIONS"): {0x800DE1DC, 0x800F0698},
              ("EXE", "ITEM_CLUT"): {0x800E5E84, 0x800A745C}, ("FISH", "ITEM_CLUT"): {0x80073774}}
ITEM_PARA_OFFSETS = {0: 18, 0x14: 4, 0x18: 3, 0x1A: 3, 0x1D: 2, 0x1C: 1}
# No item site in these (Phase A overrides them, or a later task does): {name}. setItemTexture's one is reported.
ITEM_SITE_NEVER = ("handleDoubleFloppy", "itemKeeperFillItemList")
ITEM_TEXTURE_FN, ITEM_TEXTURE_SITE = "setItemTexture", 0x800E5E84

# The stock-executable probe of the plugin rule (docs/INTERNALS.md 3.6): a word that tells the stock executable from
# 1.5's and that no package patches, so it reads the same with every co-enabled feature. The DIGIMON_DATA lui at
# 0x800ED2A0 that used to serve is one of this package's own retargets. This one is a MOVE_DATA lui
# (lui v0,%hi(0x8012623C)); 1.5 moved MOVE_DATA to 0x8012ABEC, so it reads 0x3C028013 there (cheats.txt gates on it).
# main() asserts both facts below.
STOCK_PROBE, STOCK_PROBE_WORD = 0x800BC3F0, 0x3C028012

WS = "psx.enhancement.widescreen/widescreen"
ROSTER = "dw.vanilla.roster/roster"

# Who owns each game.toml hook: a feature, or a tuple of them when several
# features' plugins use it. A hook missing here is an error, so a new hook
# cannot slip past this check unowned.
HOOK_OWNER = {
    0x800E56EC: WS,      # dw_ws_backdrop.c  setPosDataPolyFT4
    0x800B8928: WS,      # dw_ws_backdrop.c  renderRectPolyFT4
    0x80096F90: (WS, "dw.smooth60/smooth60"),  # dw_ws_backdrop.c GsSortSprite; dw_smooth60.c (battle shout)
    0x800D78BC: WS,      # dw_ws_camera.c    handleTileUpdate (entry + exit)
    0x800D6A4C: WS,      # dw_ws_camera.c    second camera X clamp
    0x800D7F68: WS,      # dw_ws_camera.c    cameraIsAtEdge
    0x800D57EC: WS,      # dw_ws_sliver.c    renderMap (+ dw_ws_world.c)
    0x800D5608: WS,      # dw_ws_camera.c    isOffScreen
    0x800D6F64: WS,      # dw_ws_camera.c    tickCameraFollowPlayer
    0x800D6308: WS,      # dw_ws_sliver.c    readMapTFS
    0x80098808: WS,      # dw_ws_backdrop.c  GsDrawOt (full-screen plates)
    0x800B4CF4: WS,      # dw_ws_weather.c   buildSnowflakePrim
    0x800B4780: WS,      # dw_ws_weather.c   renderMist
    0x800EEBDC: ROSTER,  # dw_roster.c       initializeHeap
    0x800A1F68: ROSTER,  # dw_roster.c       loadMMD
    0x800A2810: ROSTER,  # dw_roster.c       loadMMDAsync
    0x800A254C: ROSTER,  # dw_roster.c       getEntityModelComponent (an NPC slot of 114: Versus player 2)
    0x800A23F4: ROSTER,  # dw_roster.c       unloadModel (the same slot)
    0x800FF7F8: ROSTER,  # dw_roster_flags.c setDigimonRaised
    0x800FF824: ROSTER,  # dw_roster_flags.c hasDigimonRaised
    0x800E2544: "dw.vanilla.evolution/native-evolution",  # dw_evolution.c
    # createSavegameChecksum: the roster's entry hook (dw_roster_saves.c: a roster partner is saved as its stock
    # stand-in). The market's, for its save remap, went with dw_newmaps.c in Part 8 Phase B
    0x80112D34: ROSTER,  # createSavegameChecksum (entry)
    0x80112D84: ROSTER,  # dw_roster_saves.c loadSavegame: the true roster partner back from the card
    0x800EB980: ROSTER,  # dw_roster_saves.c MemCardSync (exit): roster registrations back after the write
    0x8011341C: ROSTER,  # dw_roster_saves.c countRegisteredDigimon: roster registrations back in Versus
    # lookupFileTable: no plugin since Part 8 Phase B, when dw_newmaps.c (the market's map names in MMM.DAT) went;
    # the hook stays in game.toml
    0x800A31F8: (),
    # getScript: the roster's filter rebuilding the cup lists of scripts 213/102 in the buffer (dw_roster.c,
    # roster_cups.py) and the house's (dw_house.cpp); dw_newmaps.c's, the market's ids, went in Part 8 Phase B
    0x80106218: ("dw.vanilla.roster/roster", "dw.house/house"),  # getScript (filter)
    0x800A8F38: "dw.core/core",  # dw_content.cpp tickConditions (entry): verify_content.py chooser_parity's harness,
                                 # and content_services.cpp starts the market service's bought evolution
    # Smooth 60 FPS (dw_smooth60.c): entry hooks and filters only
    0x80091CA8: "dw.smooth60/smooth60",  # VSync (pass point)
    0x800A315C: "dw.smooth60/smooth60",  # renderObjects (pre-render snapshot)
    0x800DA36C: "dw.smooth60/smooth60",  # renderSprite
    0x800DA3FC: "dw.smooth60/smooth60",  # addFXPrim
    0x800AF030: "dw.smooth60/smooth60",  # renderParticleFlash
    0x800E5724: "dw.smooth60/smooth60",  # drawEntityText
    0x800E60E0: "dw.smooth60/smooth60",  # drawEntityTextIcon
    0x800ACF74: "dw.smooth60/smooth60",  # renderFade
    0x800C61D4: "dw.smooth60/smooth60",  # startSound (filter)
    0x800948A8: "dw.smooth60/smooth60",  # LoadImage (filter)
    0x80094818: "dw.smooth60/smooth60",  # ClearImage (filter)
    0x800E3D14: "dw.smooth60/smooth60",  # drawLine3P (box zoom)
}


def check_probe(disc, patches):
    """The probe holds its stock word on the disc, and no main_exe patch of any preloaded package, this one's
    included, touches it."""
    word = struct.unpack("<I", disc.ex(STOCK_PROBE, 4))[0]
    assert word == STOCK_PROBE_WORD, "the stock probe 0x%08X reads 0x%08X on the disc" % (STOCK_PROBE, word)
    hits = [("dw.core", va) for tag, va in patches if tag == "EXE" and va < STOCK_PROBE + 4 and STOCK_PROBE < va + 4]
    for mf in sorted(glob.glob(os.path.join(ROOT, "mods", "preloaded", "packages", "*", "*", "manifest.toml"))):
        with open(mf, "rb") as f:
            m = tomllib.load(f)
        if m["id"] == PKG_ID:
            continue
        hits += [(m["id"], q["address"]) for q in m.get("patch", []) if q["target"] == "main_exe"
                 and q["address"] < STOCK_PROBE + 4 and STOCK_PROBE < q["address"] + len(q["expected"].split())]
    assert not hits, "a patch touches the stock probe 0x%08X: %s" % (STOCK_PROBE, hits)


# The census, the measuring pass (docs/investigations/2026-11-22-dw15-digimon-import.md) plus the roster's own counts
# (docs/INTERNALS.md 4.1): {(image, table): sites}.
WANT = {
    ("EXE", "DIGIMON_DATA"): 101, ("STD", "DIGIMON_DATA"): 63, ("BTL", "DIGIMON_DATA"): 42,
    ("VS", "DIGIMON_DATA"): 39, ("EVL", "DIGIMON_DATA"): 30, ("TRN", "DIGIMON_DATA"): 10,
    ("DOOA", "DIGIMON_DATA"): 8, ("MURD", "DIGIMON_DATA"): 5, ("TRN2", "DIGIMON_DATA"): 3,
    ("ENDI", "DIGIMON_DATA"): 2, ("FISH", "DIGIMON_DATA"): 1,
    ("EXE", "SKELETONS"): 1, ("EVL", "SKELETONS"): 1, ("DOOA", "SKELETONS"): 1,
    ("EXE", "MMD_NAMES"): 4, ("EXE", "ORIGINAL_TYPES"): 1, ("EXE", "VBALL_SOUND"): 2,
    ("EXE", "EVO_REQ"): 16, ("EXE", "RAISE"): 44, ("EXE", "EVO_GAINS"): 4, ("EXE", "ITEM_TAKE"): 3,
    ("EXE", "EVO_PATHS_STOCK"): 9,
    ("EVL", "EVO_GAINS"): 1, ("EVL", "RAISE"): 1, ("TRN", "RAISE"): 3, ("TRN2", "RAISE"): 3,
    ("TRN", "TRAIN_ANIM"): 5, ("TRN2", "TRN2_ANIM"): 3, ("STD", "STD_GLYPH"): 6, ("STD", "STD_ICONS"): 4,
    # Part 7 Phase A, the recon's census (items-recon.md 1); EXE ITEM_CLUT holds SITE_KEEP's alias
    ("EXE", "ITEM_PARA"): 24, ("FISH", "ITEM_PARA"): 6, ("BTL", "ITEM_PARA"): 1, ("EXE", "ITEM_DESCS"): 3,
    ("EXE", "ITEM_CLUT"): 2, ("FISH", "ITEM_CLUT"): 1, ("EXE", "ITEM_FUNCTIONS"): 2,
}
# Of those, the sites inside EXCLUDE: {(image, table): sites}. The four choosers hold 15 EVO_REQ and 3 EVO_PATHS sites;
# the native chart's three functions hold the other 6 path sites and 2 DIGIMON_DATA sites (the detail box's level and
# name); they held all 7 EVO_CHART_BOXES sites too, so that table is no longer relocated (Part 2 Task 4: the chart reads
# the stock table, whose 61 rows nothing writes). getOriginalType holds the one ORIGINAL_TYPES site. The Tech screen's
# equipMove (3) and renderDigimonMoveBox (1) hold the other 4 DIGIMON_DATA sites (the partner's move list).
WANT_EXCLUDED = {("EXE", "EVO_REQ"): 15, ("EXE", "EVO_PATHS_STOCK"): 9, ("EXE", "ORIGINAL_TYPES"): 1,
                 ("EXE", "DIGIMON_DATA"): 6}

# Functions a native replacement has taken over (main executable; decomp symbols): [(name, task, why)]. A function's
# retargets are excluded only in the commit that replaces it, which adds it here and its sites to WANT_EXCLUDED:
#   Task 6: the four evolution choosers (done: dw_evolution.c's function overrides read the arena themselves)
#   Task 8: getOriginalType (done: content_assets.cpp's override answers a bound slot value and declines every other,
#           so the stock body runs on the stock table, whose rows are the arena's: the fill copies them from there and
#           nothing writes ORIGINAL_TYPES rows 0-179 after).
#   Part 2 Task 4: the chart's renderEvoChartDetail (done: dw_chart.cpp's overrides of it, renderEvoChartView and
#           tickPlayerMenu read the arena's paths and names and the stock EVO_CHART_BOXES themselves; a declined call,
#           which happens only when dw.content is inert or the stock catalog could not be read from the disc, runs the
#           stock bodies on the stock tables). The other two read only EVO_CHART_BOXES, which is no longer relocated,
#           so nothing is excluded there; check_hooked still guards all three.
#   Part 2 Task 7: the Tech screen's equipMove and renderDigimonMoveBox (done: dw_moves.cpp's overrides read the
#           partner's move list from the arena's DIGIMON_DATA; declined only when dw.content is inert). The other five
#           functions dw_moves.cpp overrides hold no relocated site. The model and texture loaders are not replaced: their
#           unpatched callees that read (readFile, lookupFileSize, readFileSectors, addFileReadRequestPath) are
#           overridden instead, so loadMMD, loadMMDAsync, applyMMD and getEntityModelComponent keep their retargets.
# THE INVARIANT (dw_evolution.c:29-31) is asserted against whatever the list holds: no patch lands inside one.
CHOOSERS = "dw_evolution.c: a dw.content function override reads the wide paths"
CHART = "dw_chart.cpp: the native chart, a dw.content function override (Part 2)"
EXCLUDE = [
    ("getFreshEvolutionTarget", 6, CHOOSERS),
    ("getInTrainingEvolutionTarget", 6, CHOOSERS),
    ("getRookieEvolutionTarget", 6, CHOOSERS),
    ("getChampionEvolutionTarget", 6, CHOOSERS),
    ("getOriginalType", 8, "content_assets.cpp: an override answers bound slot values"),
    ("renderEvoChartDetail", 4, CHART),
    ("equipMove", 7, "dw_moves.cpp: the Tech screen, a dw.content function override (Part 2)"),
    ("renderDigimonMoveBox", 7, "dw_moves.cpp: the Tech screen, a dw.content function override (Part 2)"),
]

# Species ceilings (docs/investigations/2026-11-22-dw15-digimon-import.md, "Byte-size assumptions"): {va: stock word}.
# Raised to 0xFF, except where EXCLUDE leaves them to the replacement, or CEILING_HELD keeps stock parity. The four
# 0xB4 ones are harmless for stock content: every stock type is below 0xB4 either way, so only an id of 180 or more,
# which no stock content passes, takes a different branch.
CEILINGS = {
    0x800A1F98: 0x2A2100B4,    # loadMMD                 slti at,s1,0xB4
    0x800A258C: 0x288100B4,    # getEntityModelComponent slti at,a0,0xB4
    0x800A2840: 0x2A0100B4,    # loadMMDAsync            slti at,s0,0xB4
    0x800A2A70: 0x2A2100B4,    # applyMMD                slti at,s1,0xB4
    0x800D9A44: 0x288100B1,    # getOriginalType         slti at,a0,0xB1
}
# getOriginalType returns -1 for 177-179 on stock (type > 0xB0), but their ORIGINAL_DIGIMON_TYPES rows hold 66, 5 and
# 12, and no row value gives -1 back (a negative one returns the type). Raising the bound would change what stock
# 177-179 get, so it stays: slot species have their own rule (Task 8: getOriginalType is excluded and its override
# answers a bound slot value from the arena). {va: rows 177-179 as asserted}
CEILING_HELD = {0x800D9A44: [66, 5, 12]}

# The evolution shatter's scratch (gen_roster_mod.py's history: EVL_buildShardSet writes 6 B per counted vertex or
# face with no bound, from EVL_D_80066274, 5,436 B): lui a0,0x8006 / (jal delay) addiu a0,a0,0x6274.
EVL_SHARD_LUI, EVL_SHARD_LO, EVL_SHARD_STOCK = 0x80063154, 0x8006315C, 0x80066274
DD_STOCK, FILES_STOCK, SKEL_STOCK = STOCK["DIGIMON_DATA"][1], STOCK["MMD_NAMES"][1], STOCK["SKELETONS"][1]
DW15_TYPES = [114] + list(range(180, 223)) + [240, 300]      # 1.5's new and changed species (the pass)
DW15_DD, DW15_FILES, DW15_SKEL = 0x801F4300, 0x80120FD4, 0x801209D4


def symbols():
    out = []
    for line in open(SYMBOLS, encoding="utf-8"):
        m = re.match(r"\s*(\w+)\s*=\s*(0x[0-9A-Fa-f]+)", line)
        if m:
            out.append((int(m.group(2), 16), m.group(1)))
    return sorted(out)


def excluded_ranges(exe):
    """[(start, end, name, task, why)] from the decomp symbols: a function runs to the next symbol. Each must end in
    jr ra and its delay slot, so a symbol missing inside one cannot shorten it silently."""
    syms = symbols()
    addrs = [a for a, _ in syms]
    out = []
    for name, task, why in EXCLUDE:
        start = next(a for a, n in syms if n == name)
        end = addrs[bisect.bisect_right(addrs, start)]
        last = struct.unpack_from("<I", exe, end - 8 - 0x80090000)[0]
        assert last == 0x03E00008, "%s (0x%08X-0x%08X) does not end in jr ra" % (name, start, end)
        out.append((start, end, name, task, why))
    return out


def inside(ranges, va, n=4):
    return next((r for r in ranges if va < r[1] and va + n > r[0]), None)


def function_of(syms, va):
    i = bisect.bisect_right([a for a, _ in syms], va) - 1
    return syms[i][1] if i >= 0 else "?"


def shard_demand(rd, read_file, model_type, dd=DD_STOCK, files=FILES_STOCK, skel=SKEL_STOCK):
    """Bytes EVL_buildShardSet writes when a partner of this model evolves out: 6 per vertex plus 6 per leading
    textured face (mode 0x34/0x36/0x3C/0x3E; the loop stops advancing at any other mode) of each bone's TMD object,
    bones 1..boneCount-1 in a random order, at most 30 shard sets -- so the worst case is the 30 largest. None when
    the type has no model file."""
    p = struct.unpack("<I", rd(files + model_type * 4, 4))[0]
    sk = struct.unpack("<I", rd(skel + model_type * 4, 4))[0]
    if not p or not sk:
        return None
    try:
        mmd = read_file(rd(p, 16).split(b"\0")[0].decode("ascii") + ".MMD")
    except KeyError:
        return None
    bones = struct.unpack("<i", rd(dd + model_type * 0x34 + 20, 4))[0]
    objs = struct.unpack_from("<I", mmd, 0)[0] + 12
    per = []
    for bone in range(1, bones):
        obj = struct.unpack("<b", rd(sk + bone * 2, 1))[0]
        if obj < 0:
            continue
        _vt, vn, _nt, _nn, pt, pn, _sc = struct.unpack_from("<7I", mmd, objs + obj * 28)
        q, faces = objs + pt, 0
        while faces < pn and mmd[q + 3] in (0x34, 0x36, 0x3C, 0x3E):
            faces += 1
            q += 4 + mmd[q + 1] * 4
        per.append(vn + faces)
    return 6 * sum(sorted(per, reverse=True)[:30])


def shard_bound(disc):
    """The scratch is sized for an ordinary model of the largest size the partner buffer holds: every counted vertex
    or face owns at least 8 B of model, so 0x18800 * 6/8 (INTERNALS 3.6). Measured over every stock model and 1.5's
    models, which must fit. A crafted model can share ranges and exceed it: the pack loader checks shard_demand."""
    from dw15_image import sha256
    from gen_market import DW15_BIN, Disc15
    size = LAYOUT["EVL_SHARDS"][1]
    stock = {t: v for t in range(N_STOCK) if (v := shard_demand(disc.ex, disc.read, t))}
    want = DW15_TARGET_SHA256
    assert os.path.exists(DW15_BIN) and sha256(DW15_BIN) == want, "missing or wrong 1.5 image: %s" % DW15_BIN
    d15 = Disc15(DW15_BIN)
    dw15 = {t: v for t in DW15_TYPES
            if (v := shard_demand(d15.ex, d15.read, t, DW15_DD, DW15_FILES, DW15_SKEL))}
    ws, w15 = max(stock, key=stock.get), max(dw15, key=dw15.get)
    print("EVL shard scratch %d B (0x18800 * 6/8): stock worst type %d %d B over %d models, 1.5 worst type %d %d B over "
          "%d models" % (size, ws, stock[ws], len(stock), w15, dw15[w15], len(dw15)))
    assert size == PARTNER_BUFFER * 6 // 8 and stock[ws] <= size and dw15[w15] <= size
    return "stock type %d %d B (%d models), 1.5 type %d %d B (%d models)" % (
        ws, stock[ws], len(stock), w15, dw15[w15], len(dw15))


def images(disc):
    """-> [(tag, file name or None, base, code bytes, lba)]: the executable's code, then every overlay on the disc."""
    out = [("EXE", None, LOAD_ADDR, disc.exe[0x800:0x800 + (CODE_END - LOAD_ADDR)], None)]
    for fn in sorted(OVL_BASES):
        img = disc.read(fn)
        out.append((fn.split("_")[0], fn, OVL_BASES[fn], img[:len(img) // 4 * 4], disc.files[fn][0]))
    return out


def census(disc, ranges, want_excluded=None):
    """-> (sites, counts): sites [(tag, fn, lba, table, lui_va, lui_w, lo_va, lo_w, tgt, excluded)]."""
    want_excluded = WANT_EXCLUDED if want_excluded is None else want_excluded
    sites = []
    for tag, fn, base, code, lba in images(disc):
        tables = {n: (b, s) for n, (owner, b, s) in STOCK.items() if owner in (None, fn)}
        for name, lui_va, lui_w, lo_va, lo_w, tgt in scan_image(code, base, tables):
            ex = tag == "EXE" and (inside(ranges, lui_va) or inside(ranges, lo_va))
            sites.append((tag, fn, lba, name, lui_va, lui_w, lo_va, lo_w, tgt, ex))
    total = Counter((s[0], s[3]) for s in sites)
    excluded = Counter((s[0], s[3]) for s in sites if s[9])
    # The census is the contract: a different count means the scanner or the disc changed. Stop and look.
    assert dict(total) == WANT, "site census changed.\n  got:    %s\n  wanted: %s" % (dict(total), WANT)
    assert dict(excluded) == want_excluded, "excluded sites changed.\n  got:    %s\n  wanted: %s" % (
        dict(excluded), want_excluded)
    return sites, total, excluded


def kept(site):
    """The SITE_KEEP entry of a census site (by its lui or lo), or None."""
    return SITE_KEEP.get((site[0], site[4])) or SITE_KEEP.get((site[0], site[6]))


def check_item_sites(sites):
    """The item sites where the recon put them (ITEM_SITES, each expected address one site's lui or lo, one to one),
    ITEM_PARA's by field offset, and SITE_KEEP's at exactly its target. A difference stops: never adjust to fit."""
    for (tag, name), want in ITEM_SITES.items():
        got = [s for s in sites if (s[0], s[3]) == (tag, name)]
        match = {a: [s for s in got if a in (s[4], s[6])] for a in want}
        assert len(got) == len(want) and all(len(m) == 1 for m in match.values()) and \
            len({id(m[0]) for m in match.values()}) == len(got), "%s %s sites moved: got %s, wanted %s" % (
                tag, name, ["0x%08X/0x%08X" % (s[4], s[6]) for s in got], ["0x%08X" % a for a in sorted(want)])
    offs = Counter(s[8] - STOCK["ITEM_PARA"][1] for s in sites if s[3] == "ITEM_PARA")
    assert dict(offs) == ITEM_PARA_OFFSETS, "ITEM_PARA sites by offset: got %s, wanted %s" % (
        {hex(k): v for k, v in offs.items()}, {hex(k): v for k, v in ITEM_PARA_OFFSETS.items()})
    for key, (tgt, _why) in SITE_KEEP.items():
        hit = [s for s in sites if key in ((s[0], s[4]), (s[0], s[6]))]
        assert len(hit) == 1 and hit[0][8] == tgt and not hit[0][9], "SITE_KEEP %s 0x%08X: %s" % (
            key[0], key[1], [(s[3], "0x%08X" % s[8], s[9]) for s in hit])


def retarget(disc, sites):
    """-> {(tag, va): (fn, lba, old, new)} for every lui and lo16 rewrite. Each patched lui must feed only
    retargeted sites, and a lui shared by several sites must retarget the same way for all of them. A SITE_KEEP site
    is skipped: neither a patch nor a dropped one, and its lo is not in `done`, so a patched lui feeding it fails."""
    out = {}
    done = {(s[0], s[6]) for s in sites if not s[9] and not kept(s)}
    for tag, fn, lba, name, lui_va, lui_w, lo_va, lo_w, tgt, ex in sites:
        if ex or kept((tag, None, None, None, lui_va, None, lo_va)):
            continue
        _owner, base, _size = STOCK[name]
        off, stride, rows = LAYOUT[name]
        assert 0 <= tgt - base < stride * rows, "%s %s @0x%08X: 0x%08X is outside the arena table" % (tag, name, lo_va, tgt)
        new_lui, new_lo = retarget_hilo(lui_w, lo_w, ARENA + off + (tgt - base), "%s %s @0x%08X" % (tag, name, lo_va))
        prev = out.get((tag, lui_va))
        assert prev is None or prev[3] == new_lui, "shared lui at %s 0x%08X retargets inconsistently" % (tag, lui_va)
        out[(tag, lui_va)] = (fn, lba, lui_w, new_lui)
        out[(tag, lo_va)] = (fn, lba, lo_w, new_lo)
    for tag, fn, base, code, _lba in images(disc):
        uses = {}
        for _n, lui_va, _lw, lo_va, _low, _t in scan_image(code, base, {"*": (0, 1 << 32)}):
            uses.setdefault(lui_va, set()).add(lo_va)
        for (t, va), (_fn, _lba, old, _new) in out.items():
            if t == tag and old >> 26 == 0x0F:
                stray = sorted(u for u in uses.get(va, ()) if (tag, u) not in done)
                assert not stray, "%s lui 0x%08X also feeds 0x%s" % (tag, va, ", 0x".join("%08X" % u for u in stray))
    return out


def check_item_data_refs(disc):
    """No aligned word of the executable file or of any overlay image (code and data) points into ITEM_SPAN, and the
    executable's gp +- 0x8000 does not reach it: the census (lui/lo pairs) is then every way code finds the tables.
    gp comes from __start (pc0 in the header): lui at,%hi(_gp_addr) / lw gp,%lo(_gp_addr)(at), _gp_addr holding it.
    -> gp."""
    lo, hi = ITEM_SPAN
    imgs = [("EXE", 0x80090000, disc.exe)] + [(fn, OVL_BASES[fn], disc.read(fn)) for fn in sorted(OVL_BASES)]
    hits = []
    for name, base, data in imgs:
        words = struct.unpack_from("<%dI" % (len(data) // 4), data)
        hits += ["%s 0x%08X: 0x%08X" % (name, base + 4 * i, w) for i, w in enumerate(words) if lo <= w < hi]
    assert not hits, "words point into the stock item tables (a word patch each, with its reason, or stop): %s" % hits
    pc0 = struct.unpack_from("<I", disc.exe, 0x10)[0]
    code = struct.unpack_from("<16I", disc.exe, pc0 - 0x80090000)
    gp_addr = None
    for a, b in zip(code, code[1:]):
        if a >> 21 == 0x0F << 5 and b >> 26 == 0x23 and (b >> 16) & 31 == 28 and (b >> 21) & 31 == (a >> 16) & 31:
            gp_addr = ((a & 0xFFFF) << 16) + (b & 0xFFFF if b & 0x8000 == 0 else (b & 0xFFFF) - 0x10000)
    assert gp_addr, "no lui/lw gp in __start at 0x%08X" % pc0
    gp = struct.unpack("<I", disc.ex(gp_addr, 4))[0]
    assert gp + 0x8000 <= lo or gp - 0x8000 >= hi, "gp 0x%08X reaches the item tables" % gp
    return gp


def item_writes(disc, patches):
    """[(who, address)] of every write into ITEM_SPAN: this package's patches, every other preloaded manifest's patch
    (disc_user ones placed through the disc's file table, check_mod_collisions.place) and every cheats.txt write (30
    byte, 80 halfword, 50 repeating the next write). A write there would stop reaching the game."""
    from check_mod_collisions import load_patches, place
    lo, hi = ITEM_SPAN
    out = [("dw.core", va) for tag, va in patches if tag == "EXE" and va < hi and va + 4 > lo]
    files = sorted((lba * 2048, lba * 2048 + size, n) for n, (lba, size) in disc.files.items())
    for p in load_patches(True, [os.path.join(ROOT, "mods", "preloaded", "packages")]):
        at = place(p, files) if p["pkg"] != PKG_ID else None
        if at and at[0] == "main" and at[1] < hi and at[1] + p["hi"] - p["lo"] > lo:
            out.append((p["pkg"], at[1]))
    repeat = None
    for line in open(os.path.join(ROOT, "cheats.txt"), encoding="utf-8", errors="replace"):
        m = re.match(r"^([0-9A-Fa-f]{8}) ([0-9A-Fa-f]{4})", line)
        if not m:
            continue
        code, val = int(m.group(1), 16), int(m.group(2), 16)
        kind, at = code >> 24, 0x80000000 | (code & 0xFFFFFF)
        if kind == 0x50:
            repeat = ((code >> 8) & 0xFF, code & 0xFF)
            continue
        if kind in (0x30, 0x80):
            n, step = repeat or (1, 0)
            out += [("cheats.txt", at + k * step) for k in range(n)
                    if at + k * step < hi and at + k * step + (1 if kind == 0x30 else 2) > lo]
        repeat = None
    return out


def item_symbols(tag):
    """The decomp symbols an image's addresses resolve in: main for EXE, symbols_<overlay>.txt for an overlay."""
    if tag == "EXE":
        return symbols()
    from check_mod_collisions import read_symbols
    return read_symbols(os.path.join(os.path.dirname(SYMBOLS), "symbols_%s.txt" % tag.lower()))


def word_at(disc, fn, va):
    if fn is None:
        return struct.unpack_from("<I", disc.exe, va - 0x80090000)[0]
    return struct.unpack_from("<I", disc.read(fn), va - OVL_BASES[fn])[0]


# The Versus portrait (Ruling V): both renderers of a fighter's portrait read the type through the arena's VS_REMAP
# first (roster_cups.vs_words: the words the roster used to patch in, now the core's), so a slot species draws its
# model lender's cell (content_assets_fill writes its row) whether the roster is on or off. With the roster off the
# fill writes the stock rows: each type as itself, but 115, whose special case the new words drop, as 66, the same
# quad (check_vs_stock_rows).
VS_SPECIAL, VS_SPECIAL_CELL = 0x73, 66
VS_TABLES = {"select": (None, 0x8012F528), "plate": ("VS_REL.BIN", 0x8006FA28)}   # DIGIMON_SPRITE_CLUT, VS_'s copy


def vs_remap_patches(disc, patches):
    import roster_cups
    for site, va in roster_cups.VS_SITES.items():
        fn = VS_TABLES[site][0]
        tag = "EXE" if fn is None else fn.split("_")[0]
        new = roster_cups.vs_words(site, LAYOUT["VS_REMAP"][0])
        for i, (old, w) in enumerate(zip(roster_cups.VS_STOCK[site], new)):
            if old == w:
                continue
            key = (tag, va + 4 * i)
            assert key not in patches, "the Versus portrait word 0x%08X is retargeted already" % key[1]
            patches[key] = (fn, None if fn is None else disc.files[fn][0], old, w)


def check_vs_stock_rows(disc):
    """The stock rows are exact: the old code draws type t with palette byte CLUT[t] and, but for 115's fixed cell
    (u, v 0xE0), the cell ((t - 3) % 32 * 32, (t - 3) / 8 * 32) as bytes (vs_select.c:797-805, vs_scene.c:1344-1350); the
    new code draws remap[t] with no special case. Every remap row is t but 115's, and 66 gives 115's palette byte and
    cell in both tables."""
    cell = lambda t: (((t - 3) % 32 * 32) & 0xFF, ((t - 3) // 8 * 32) & 0xFF)
    for site, (fn, va) in VS_TABLES.items():
        tab = disc.ex(va, 256) if fn is None else disc.read(fn)[va - OVL_BASES[fn]:va - OVL_BASES[fn] + 256]
        assert tab[VS_SPECIAL] == tab[VS_SPECIAL_CELL] and cell(VS_SPECIAL_CELL) == (0xE0, 0xE0), \
            "Versus %s: type 66 does not draw 115's quad (palette %d/%d)" % (site, tab[VS_SPECIAL], tab[VS_SPECIAL_CELL])


def build(disc):
    ranges = excluded_ranges(disc.exe)
    sites, total, excluded = census(disc, ranges)
    check_item_sites(sites)
    patches = retarget(disc, sites)
    for va, stock in CEILINGS.items():
        assert word_at(disc, None, va) == stock, "ceiling 0x%08X is 0x%08X" % (va, word_at(disc, None, va))
        if va in CEILING_HELD:
            got = [struct.unpack_from("<h", disc.exe, STOCK["ORIGINAL_TYPES"][1] + 2 * t - 0x80090000)[0]
                   for t in (177, 178, 179)]
            assert got == CEILING_HELD[va], "ORIGINAL_DIGIMON_TYPES[177-179] are %s now: look again" % got
        elif not inside(ranges, va):
            patches[("EXE", va)] = (None, None, stock, (stock & 0xFFFF0000) | 0xFF)
    evl = "EVL_REL.BIN"
    lui, lo = word_at(disc, evl, EVL_SHARD_LUI), word_at(disc, evl, EVL_SHARD_LO)
    assert (lui, lo) == (0x3C048006, 0x24840000 | (EVL_SHARD_STOCK & 0xFFFF)), (hex(lui), hex(lo))
    new_lui, new_lo = retarget_hilo(lui, lo, ARENA + LAYOUT["EVL_SHARDS"][0], "EVL shard scratch")
    patches[("EVL", EVL_SHARD_LUI)] = (evl, disc.files[evl][0], lui, new_lui)
    patches[("EVL", EVL_SHARD_LO)] = (evl, disc.files[evl][0], lo, new_lo)
    vs_remap_patches(disc, patches)
    check_vs_stock_rows(disc)
    # THE INVARIANT: nothing lands inside a function a later task replaces.
    for (tag, va), _p in patches.items():
        hit = tag == "EXE" and inside(ranges, va)
        assert not hit, "patch 0x%08X lands inside %s (Task %d's %s)" % (va, hit[2], hit[3], hit[4])
    for (tag, va), (fn, _lba, old, _new) in patches.items():
        assert word_at(disc, fn, va) == old, "%s 0x%08X is not 0x%08X on the disc" % (tag, va, old)
    CHECKED["dropped"] = check_exclusion(disc, ranges, patches)
    CHECKED["hooked"] = check_hooked(patches)
    CHECKED["gp"] = check_item_data_refs(disc)
    writes = item_writes(disc, patches)
    assert not writes, "writes into the stock item tables 0x%08X-0x%08X: %s" % (
        ITEM_SPAN[0], ITEM_SPAN[1], [(w, "0x%08X" % a) for w, a in writes])
    return sites, total, excluded, ranges, patches


CHECKED = {}


def check_exclusion(disc, ranges, patches):
    """The dry run: census and retarget with nothing excluded. Every function EXCLUDE names that reads a table would
    then carry patches, this build keeps none of them, and it drops nothing outside those functions -- so the
    machinery removes exactly the sites it names. -> the number of patches it drops."""
    full = retarget(disc, census(disc, [], {})[0])
    for start, end, name, _task, _why in ranges:
        would = [va for tag, va in full if tag == "EXE" and start <= va < end]
        kept = sorted(va for tag, va in patches if tag == "EXE" and start <= va < end)
        assert would or name == "getFreshEvolutionTarget", "EXCLUDE names %s, which no retarget touches" % name
        assert not kept, "%s is excluded but still has patches at %s" % (name, ["0x%08X" % v for v in kept])
    dropped = [k for k in full if k not in patches]
    stray = sorted(va for tag, va in dropped if tag != "EXE" or not inside(ranges, va))
    assert not stray, "the exclusion dropped patches outside the excluded functions: %s" % stray
    return len(dropped)


def hooked_functions():
    """{function start: why} for every function whose body must stay unpatched for its hook to fire: game.toml's exit
    and replace hooks (the interpreter calls neither, and a shard holding an exit hook cannot link) and every function
    override a port source registers (psx_mod_register_function_override, its address a literal or a #define)."""
    with open(os.path.join(ROOT, "game.toml"), "rb") as f:
        rc = tomllib.load(f)["recompiler"]
    out = {int(a, 16): "exit hook" for a in rc.get("mod_function_exit_funcs", [])}
    out.update({int(a, 16): "replace hook" for a in rc.get("mod_function_replace_funcs", [])})
    src = {}
    for pat in ("*.c", "*.cpp", "*.h", "content/*.cpp", "content/*.h"):
        for p in glob.glob(os.path.join(ROOT, pat)):
            with open(p, encoding="utf-8", errors="replace") as f:
                src[p] = f.read()
    for oid, a in override_addresses(src):
        out[a] = "function override %s" % oid
    return out


DEFINE = re.compile(r"#define\s+(\w+)\s+(0x[0-9A-Fa-f]+)u?\b")


def override_addresses(src):
    """[(override id, address)] of every psx_mod_register_function_override in src ({path: text}). A #define'd address
    resolves in its own file first, else in the one other file that defines it: two other files defining the name with
    different values fail here rather than let one override take the other's address (two files once each had an
    FN_TICK, and the merged table dropped tickPlayerMenu from the hooked set unseen)."""
    local = {p: {m.group(1): int(m.group(2), 16) for m in DEFINE.finditer(t)} for p, t in src.items()}
    found = []
    for p, t in src.items():
        for m in re.finditer(r'psx_mod_register_function_override\(\s*"([^"]+)"\s*,\s*(\w+)', t):
            name = m.group(2)
            if name.startswith("0x"):
                a = int(name, 16)
            elif name in local[p]:
                a = local[p][name]
            else:
                vals = {d[name] for d in local.values() if name in d}
                assert len(vals) <= 1, "%s: override %s at %s: defined with different values in %s" % (
                    os.path.basename(p), m.group(1), name,
                    sorted(os.path.basename(q) for q, d in local.items() if name in d))
                a = vals.pop() if vals else None
            assert a, "%s: override %s at %s: address not found" % (os.path.basename(p), m.group(1), name)
            found.append((m.group(1), a))
    return found


def check_hooked(patches):
    """No core patch lands inside a function of hooked_functions(); each runs to the next decomp symbol."""
    syms = symbols()
    addrs = [a for a, _ in syms]
    hooked = hooked_functions()
    assert sum(1 for w in hooked.values() if w.startswith("function override")) >= 4, hooked
    # A wrap that calls the original runs dw.core's patches in its body: check_mod_collisions.ALLOW names each one
    # (with why), and that one list is honoured here too.
    # A replacement that reads named sites (ALLOW's address sets) lets those words alone in.
    from check_mod_collisions import ALLOW
    wraps = {hook for (hook, pkg), sites in ALLOW.items() if pkg == "dw.core" and sites is None}
    reads = {hook: sites for (hook, pkg), sites in ALLOW.items() if pkg == "dw.core" and sites is not None}
    for start, why in hooked.items():
        if why in wraps:
            continue
        end = addrs[bisect.bisect_right(addrs, start)]
        hit = sorted(va for tag, va in patches if tag == "EXE" and start <= va < end and va not in reads.get(why, ()))
        assert not hit, "core patches %s land inside %s (0x%08X, %s)" % (
            ["0x%08X" % v for v in hit], function_of(syms, start), start, why)
    return hooked


def manifest_text(patches):
    out = [
        "# Digimon World - the content system's core. Generated by tools/gen_content_core.py; regenerate rather",
        "# than hand-editing.",
        "",
        "format_version = 14",
        'id = "%s"' % PKG_ID,
        'version = "%s"' % PKG_VER,
        'name = "Content system"',
        'author = "DigimonWorldVanilla"',
        'description = "Always on and never listed: grows every species table to 255 rows in enhancement memory and '
        'loads content packs from mods/packs. With no packs the game plays exactly as stock."',
        'resolver = "declarative"',
        # Isolated (Task 5 fix round 1, Ruling K): the plan fingerprint holds the packs folder's content hash, so a
        # save-state slot made with another pack set is not offered; dw_content.cpp's hash check backs it up.
        'save_compatibility = "isolated"',
        "",
        "[[target]]",
        'game_id = "SLUS-01032"',
        "",
        "# Default-on and hidden (docs/INTERNALS.md 3.6). Never write its state.",
        "[[feature]]",
        'id = "%s"' % FEATURE,
        'name = "Content system"',
        'description = "Species tables at 255 rows and the content packs in mods/packs."',
        "default_enabled = true",
        "hidden = true",
        "",
        "[[resource]]",
        'feature = "%s"' % FEATURE,
        'id = "packs"',
        'label = "Content packs"',
        'format = "directory"',
        'default = "packs"',
        'default_root = "mods"',
        'identity = "contents"',
        "",
        "# dw_content.cpp: allocates the arena block at 0x9F000000 and fills it at initializeHeap.",
        "[[plugin]]",
        'feature = "%s"' % FEATURE,
        'id = "dw.content"',
        "",
    ]
    exe = sorted(va for tag, va in patches if tag == "EXE")
    for va in exe:
        _fn, _lba, old, new = patches[("EXE", va)]
        out += word_patch(va, old, new, FEATURE)
    for (tag, va) in sorted(k for k in patches if k[0] != "EXE"):
        fn, lba, old, new = patches[(tag, va)]
        out += disc_bytes_patch(disc_offset(lba, va, OVL_BASES[fn]), struct.pack("<I", old), struct.pack("<I", new),
                                "%s 0x%08X -> arena" % (fn, va), FEATURE)
    return "\n".join(out) + "\n"


def manifest_dw15_text():
    """The 1.5 Digimon toggle: no plugin. The 1.5 patch rides on a hidden feature of its own that is never ticked.
    Its preparer (content/dw15_prepare.cpp) builds the pack into the
    hidden folder at Play, and dw.content loads it beside mods/packs. No [[requirement]] on dw.core/core: deriving core
    beside 1.5 would refuse the plan, and core is on whenever 1.5 is off anyway."""
    return "\n".join([
        "# Digimon World - the 1.5 Digimon toggle. Generated by tools/gen_content_core.py; regenerate rather than",
        "# hand-editing.",
        "",
        "format_version = 14",
        'id = "%s"' % DW15_PKG,
        'version = "%s"' % PKG_VER,
        'name = "1.5 Digimon"',
        'save_compatibility = "isolated"',
        'prepare = "dw.content.dw15"',
        "",
        "[[target]]",
        'game_id = "SLUS-01032"',
        "",
        "[[feature]]",
        'id = "dw15-digimon"',
        'name = "1.5 Digimon (built from your disc)"',
        'group = "Roster"',
        "default_enabled = false",
        'description = "Builds Digimon World 1.5\'s 42 new Digimon from your disc and the 1.5 patch this app ships, '
        'into mods/generated/dw15, at Play. They load beside every other pack."',
        "",
        "# The 1.5 patch's own feature: hidden and never ticked, so the delta never patches the played disc. The",
        "# preparer reads it by name, whatever the feature's state (mod_runtime_open_patched_disc).",
        "[[feature]]",
        'id = "dw15-patch"',
        'name = "1.5 patch (read by the converter)"',
        "default_enabled = false",
        "hidden = true",
        "",
        "[[disc_delta]]",
        'feature = "dw15-patch"',
        'format = "bps"',
        'file = "assets/digimon_world_1_5_test1.bps"',
        'source_sha256 = "%s"' % DW15_SOURCE_SHA256,
        'target_sha256 = "%s"' % DW15_TARGET_SHA256,
        "",
        "[[resource]]",
        'feature = "dw15-digimon"',
        'id = "generated"',
        'label = "1.5 Digimon pack"',
        'format = "directory"',
        'default = "generated/dw15"',
        'default_root = "mods"',
        'identity = "contents"',
        "hidden = true",
        "required = true",
        "",
    ])


def layout_text(std_icons_lui):
    lines = [
        "/* Generated by tools/gen_content_core.py -- regenerate, don't edit.",
        " * The content system's arena block (docs/INTERNALS.md 3.6): offset, row bytes and rows of every table, and",
        " * the stock table it grows, where there is one. The manifest's retargeted addresses come from the same",
        " * numbers. */",
        "#define CONTENT_ARENA_BASE 0x%08Xu" % ARENA,
        "#define CONTENT_ARENA_SIZE 0x%Xu" % ARENA_SIZE,
        "#define CONTENT_LAYOUT_END 0x%Xu" % LAYOUT_END,
        "#define CONTENT_N_ROWS %du" % N_ROWS,
        "#define CONTENT_N_STOCK %du" % N_STOCK,
        "#define CONTENT_N_SLOTS %du" % N_SLOTS,
        "#define CONTENT_N_ITEM_STOCK %du" % N_ITEM_STOCK,
        "#define CONTENT_N_ITEM_SLOTS %du" % N_ITEM_SLOTS,
        "#define CONTENT_MAP_FIRST %du" % N_MAP_FIRST,
        "#define CONTENT_N_MAP_SLOTS %du" % N_MAP_SLOTS,
        "",
    ]
    for name, (off, stride, rows) in LAYOUT.items():
        lines.append("#define CONTENT_OFF_%s 0x%05Xu" % (name, off))
        lines.append("#define CONTENT_STRIDE_%s %du" % (name, stride))
        lines.append("#define CONTENT_ROWS_%s %du" % (name, rows))
        if name in STOCK:
            lines.append("#define CONTENT_SRC_%s 0x%08Xu" % (name, STOCK[name][1]))
            if STOCK[name][0]:                     # an overlay's table: the plugin reads it from the file on the disc
                fn = STOCK[name][0]
                lines.append('#define CONTENT_FILE_%s "\\\\%s"' % (name, fn))
                lines.append("#define CONTENT_FILE_BASE_%s 0x%08Xu" % (name, OVL_BASES[fn]))
    lines += ["",
              "/* The first retargeted STD_ICONS lui: it reads 0x9F00 while STD_REL.BIN is resident. */",
              "#define CONTENT_STD_ICONS_LUI 0x%08Xu" % std_icons_lui,
              "/* The stock-executable probe: a word no package patches, holding this on the stock executable only. */",
              "#define CONTENT_STOCK_PROBE 0x%08Xu" % STOCK_PROBE,
              "#define CONTENT_STOCK_PROBE_WORD 0x%08Xu" % STOCK_PROBE_WORD,
              "/* VS_REMAP's stock rows (the core's Versus portrait words): each type as itself, but this one as that cell. */",
              "#define CONTENT_VS_SPECIAL %du" % VS_SPECIAL,
              "#define CONTENT_VS_SPECIAL_CELL %du" % VS_SPECIAL_CELL, ""]
    return "\n".join(lines)


def report(sites, total, excluded, ranges, patches, bound):
    syms = symbols()
    print("arena: 0x%X of 0x%X used (%d B), %d B left" % (LAYOUT_END, ARENA_SIZE, LAYOUT_END, ARENA_SIZE - LAYOUT_END))
    for name, (off, stride, rows) in LAYOUT.items():
        print("  %-17s 0x%05X  %3d x %-5d = %6d B" % (name, off, stride, rows, stride * rows))
    keep = Counter((s[0], s[3]) for s in sites if kept(s))
    print("census (image, table): total / retargeted / excluded / kept")
    for k in sorted(WANT):
        print("  %-5s %-16s %3d / %3d / %d / %d" % (k + (total[k], total[k] - excluded[k] - keep[k], excluded[k],
                                                         keep[k])))
    print("item sites (image, table, lui, lo, target, function):")
    by_tag = {}
    for s in sorted((s for s in sites if s[3] in ITEM_TABLES), key=lambda s: (s[0], s[3], s[6])):
        fn = function_of(by_tag.setdefault(s[0], item_symbols(s[0])), s[6])
        assert not (s[0] == "EXE" and fn in ITEM_SITE_NEVER), "an item site 0x%08X lies in %s" % (s[6], fn)
        print("  %-5s %-15s 0x%08X 0x%08X 0x%08X %s%s" % (s[0], s[3], s[4], s[6], s[8], fn,
                                                         "  KEPT: " + kept(s)[1] if kept(s) else ""))
    tex = [s for s in sites if s[0] == "EXE" and s[3] in ITEM_TABLES and function_of(syms, s[6]) == ITEM_TEXTURE_FN]
    assert len(tex) == 1 and ITEM_TEXTURE_SITE in (tex[0][4], tex[0][6]), "%s's item sites: %s" % (
        ITEM_TEXTURE_FN, [(s[3], "0x%08X/0x%08X" % (s[4], s[6])) for s in tex])
    print("item sites in %s: %s (Task 6's ALLOW); none in %s; executable gp 0x%08X, item tables outside gp +- 0x8000;"
          " no word of the executable or an overlay points into 0x%08X-0x%08X, no patch or cheat writes there" % (
              ITEM_TEXTURE_FN, ", ".join("%s lui 0x%08X lo 0x%08X" % (s[3], s[4], s[6]) for s in tex),
              " or ".join(ITEM_SITE_NEVER), CHECKED["gp"], ITEM_SPAN[0], ITEM_SPAN[1]))
    print("excluded functions:")
    for start, end, name, task, why in ranges:
        left = Counter(s[3] for s in sites if s[9] and (inside([(start, end)], s[4]) or inside([(start, end)], s[6])))
        ceil = [va for va in CEILINGS if start <= va < end]
        print("  0x%08X-0x%08X %-29s Task %d %-22s sites left: %s%s" % (
            start, end, name, task, why, dict(left) or "none", ", ceiling 0x%08X" % ceil[0] if ceil else ""))
    hooked = {function_of(syms, a): own for a, own in HOOK_OWNER.items()}
    hits = sorted({(function_of(syms, va), str(hooked[function_of(syms, va)]))
                   for tag, va in patches if tag == "EXE" and function_of(syms, va) in hooked})
    print("ceilings held for stock parity: %s" % ", ".join(
        "0x%08X (%s)" % (va, function_of(syms, va)) for va in CEILING_HELD))
    print("core patches inside a function a game.toml hook names: %s" % (hits or "none"))
    print("exclusion dry run: %d patches dropped, all inside EXCLUDE; no core patch inside the %d exit-hooked, "
          "replace-hooked or overridden functions" % (CHECKED["dropped"], len(CHECKED["hooked"])))
    print("patches: %d main_exe, %d disc_user; EVL shard bound: %s" % (
        sum(1 for t, _ in patches if t == "EXE"), sum(1 for t, _ in patches if t != "EXE"), bound))
    return hits


def main():
    check_only = "--check" in sys.argv
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    sites, total, excluded, ranges, patches = build(disc)
    check_probe(disc, patches)
    bound = shard_bound(disc)
    report(sites, total, excluded, ranges, patches, bound)
    std_icons_lui = min(s[4] for s in sites if s[3] == "STD_ICONS")
    texts = {MANIFEST: manifest_text(patches), DW15_MANIFEST: manifest_dw15_text(), LAYOUT_INC: layout_text(std_icons_lui)}
    for path in (MANIFEST, DW15_MANIFEST):
        tomllib.loads(texts[path])                 # never write a manifest that does not parse
    stale = 0
    for path, text in texts.items():
        if check_only:
            same = os.path.exists(path) and open(path, encoding="utf-8").read() == text
            print("--check: %s is %s" % (os.path.relpath(path, ROOT), "current" if same else "STALE"))
            stale += not same
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("wrote %s" % os.path.relpath(path, ROOT))
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
