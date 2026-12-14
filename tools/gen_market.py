#!/usr/bin/env python3
"""Build the Black Market: MetalEtemon's hideout (rows 244-246, 250) and his File City back room (row 251).

Five screens (docs/superpowers/plans/2026-11-21-black-market.md, Tasks 1-4), each from its painted art (ART, by
tools/paint_market.py; the factory's art checks, plus MIN_TRACE) or, without it, its flat guide:
the hideout dug into a derelict server vault, BMHD1..BMHD3 and the boss chamber BMHD4 walked in a line, entered past a
rock fall on Great Canyon's dead end (HOST); and the back room BMBR1, through a door in the Secret Item Shop's left wall
(TOWN). Every screen is the factory's hall on the glade's camera (gen_factory.py): you enter at the bottom (-z), the
way on is at the top (+z), and the warp slots follow the factory's convention (slot 0 the forward arrival, cell 110
back; slot 1 the host's spawn a save resumes on, no cell 111; slot 2 the back arrival, cell 112 on). BMHD4 has no slot
2 and the back room's only way is back to TOWN. Circuitry is in every scene as `trace` boxes (a ground label), after the
traces inlaid in File City's plaza paving: bundles of thin parallel traces with rounded right-angle bends and round
pads, on the floor (circuit() covers the open floor with them, as the plaza's paving is) and on darker plates on the
walls, so the guide carries the motif for the painter. Goons stand in pairs on BMHD1..BMHD3 and beside MetalEtemon,
the boss, on BMHD4; his first win pays a haul and recruits him to the back room (CAST, Task 5).

The folder (FOLDER, the pack dw.market) holds maps/bmhd1..bmhd4 and maps/bmbr1, each map.toml (arrivals, exits, the
entrances on GCAN07 and ROOM07, the [save] a card names, the cast as [[character]]s by stock key, MetalEtemon and the
back room's goon on trigger 631), screen.map, screen.tfs and script.txt. The package dw.newmaps.market carries it as a
[[resource]] folder its `market` feature turns on, and dw.content loads it as one more pack (dw_content.cpp), binding
each screen to a pool row as it is needed. MetalEtemon's talk in the back room is a menu: Evolve, `service
market_evolution`, which dw.content serves as script 252 from content/content_services.inc, which this script writes
too: the service talk (service_script), the species ids its responder sells by (partner_lists) and the hand-over's
pstats (content/content_services.cpp); and Tech Disks, `shop disks`, the shelf of dw.moves disks (SHELF), which the
goon opens too before MetalEtemon is recruited. No game data goes into the package.

It was a DLL package of disc patches until Part 8 (dw_newmaps.c, files and scripts in MMM.DAT, row sections in the
unread tail of SCRIPT_OFFSET_TABLE): dg_script, section and mh_sections still build the scripts and MAPHEAD sections it
shipped, and test_content_check.py proves the folder reproduces them.

    py -3.12 tools/gen_market.py [--bin disc.bin] [--build build-debug] [--check] [--print-lists]

It writes the package mods/preloaded/packages/dw.newmaps.market/1.0.0/ (manifest.toml and market-pack/; then update
MOD_PAYLOADS in verify_setup_package.py), content/content_services.inc, and build-debug/newmap/market/: spec.json,
which verify_market.py reads, and per screen backdrop_day.png and collision_overlay.png (a failing screen's overlay goes
to failed_<name>.png). --check builds in memory and compares the manifest, the folder and content_services.inc with
what is committed. --print-lists prints what he sells per setup and level.
"""
import argparse
import dataclasses
import functools
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import tomllib

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dw15_image import RELOCATED, Exe  # noqa: E402
from dw_tables import Disc  # noqa: E402
from extract_disc_file import parse_record, read_extent, sector, walk  # noqa: E402
import gen_factory as F  # noqa: E402
import gen_moves  # noqa: E402
import newmap_engine as E  # noqa: E402
import stock_names  # noqa: E402
from newmap_engine import MAX_FILE, Screen, deep_floor  # noqa: E402

ROOT = F.ROOT
PACKAGE, FEATURE = "dw.newmaps.market", "market"
PACK_ID = "dw.market"                 # the folder's pack: keys dw.market:map/bmhd1..bmhd4, bmbr1
FOLDER = "market-pack"                # in the package, its [[resource]] `pack`
ROWS = (244, 245, 246, 250, 251)      # the DLL package's rows (its sections' FB operand); the folder takes pool rows
NAMES = ("BMHD1", "BMHD2", "BMHD3", "BMHD4", "BMBR1")
SCRIPTS = (232, 233, 234, 235, 236)   # the DLL package's script ids (its sections' FB operand)
TABLE_AT = F.MH_BUFFER                # SCRIPT_OFFSET_TABLE, as a MAPHEAD offset: right after its 0x61A8 B buffer
SECTION_BASE = TABLE_AT + 4 * 256     # 0x65A8: where the DLL package put its sections (table entry 256; mh_sections)
PROOF = 3                             # the proof screen: row 250, BMHD4
ROOM = 4                              # the back room: row 251, BMBR1

# The hideout's entrance (docs/GAME.md 3.1). Great Canyon's bottom area (GCAN07) is a dead end, and at its east side a
# rock fall of cut blocks and boulders is heaped against the cliff: the strip runs along its foot, stock wall at column
# 77 (the wall test runs a radius ahead, so the floor column alone would never fire), stock floor at 76, rows 47-52.
# The return spawn faces west, away from it. Records 1 and 4 (species 102 and 68, autotalk 1, followMode 2, range 700)
# walk between (1131, 96) and (2112, 372), 574 units from the spawn: inside GAME.md 3.7's range + 300, but mode 2 only
# turns and its patrol runs west, so main asserts the contact reach instead (radius + tamer + CONTACT_MARGIN).
HOST = dict(file="GCAN07", row=42, warp=2,          # the free MapWarps slot the new exit takes
            cells=((77, 76), range(47, 53)),        # (wall column, floor column), rows
            spawn=(2350, 0, -150, 0x400),           # coming back: x, y, z, rotation (0x400 faces west, away)
            save_exit=0)                            # the stock exit a card names instead (the folder's [save])
# The back room's door: the Secret Item Shop (ROOM07, one row, unchanged by 1.5), a cellar whose near-black left wall
# reads as a wooden door jamb. Stock wall at column 43, floor at 44, rows 42-47; the return spawn faces east.
# The shop itself opens once Devimon, Numemon, Mamemon or Mojyamon is recruited (ROOM06's arrival walls the stairs
# down until trigger 206, 211, 213 or 252 is set); the other one-row interiors open with the town's growth too, and
# ROOM02's door is beyond its walkable floor (docs/GAME.md 3.1).
TOWN = dict(file="ROOM07", row=217, warp=1, cells=((43, 44), range(42, 48)), spawn=(-250, 0, 350, 0xC00), save_exit=0,
            interior=True)                          # its exits leave by script: the save exit has a spawn, no target
CONTACT_MARGIN = 100                  # a host record's reach: its radius + the tamer's 100 + this, from spawn and partner
# Music and sound bank (MAPHEAD's pstat 0xF5 and 5D font, the row flags' low 5 bits; asserted in main): the hideout
# plays Ogre Fortress (OGRE00, row 45, Great Canyon's dungeon), the back room the Secret Item Shop's own.
BGM = ((45, 1, 8, 6), (217, 0, 28, 12))     # (row, pstat 0xF5, font, sound bank): hideout, back room
LOADING = (24, 49)                    # the arrival card: GCAN07's and ROOM07's loadingName (asserted)

# The service's hand-over to dw.content's responder (content/content_services.cpp, which reads these from
# content_services.inc): unsaved pstats.
REQ_PSTAT, RESULT_PSTAT, STAGE_PSTAT, NAME_PSTAT, PICK_PSTAT = 92, 93, 94, 95, 98   # request (1 open, 2 next page, 3
                                      # evolve, 4 check the pick); open's or the check's result (0 can buy); the stage;
                                      # the page's ids; the pick
ITEM_PSTAT = 80                       # 80..85: the stage's price items, for the 09 name code (unsaved, free: GAME.md 4.7)
PAGE = 3                              # names per box: 4 entries at most under no speaker (docs/GAME.md 4.5), less "More";
                                      # Triangle cancels (trigger 49 clear), and the yes/no and confirm boxes have a No.
                                      # content_services.inc carries it to the responder (SERVICE_PAGE)
N_SPECIES = 0xB4                      # every id stock's loadMMD takes (species below 0xB4)
PICK_TOP = 241                        # a pick's switch covers ids below this: up to 240, 1.5's highest species below
                                      # 0xFF, the pages' end mark (a pick is a byte pstat). main asserts every list fits
# The partner-table bound with the Expanded Roster off: the type-indexed tables a partner reads cover types 1..62
# (EVO_PATHS_DATA's 62 rows are read [type - 1] at levels 2-4, EVO_REQ_DATA's 63 [type]; RAISE and gains 66,
# ITEM_TAKE 67 [type - 1], the training anims 68; docs/INTERNALS.md 4.1). EVO_CHART_BOXES (61) is read by the chart's
# cursor, not by the partner's type. With the roster live every table holds N_SPECIES rows.
STOCK_BOUND = 63
ALLOW = (64, 65)                      # past STOCK_BOUND with the roster off: Gigadramon and MetalEtemon, Ultimates, read
                                      # no EVO_PATHS row, and ran as partners (verify_market.py item_ultimates). Panjyamon
                                      # (63) is a Champion: its row is one past EVO_PATHS_DATA's end, and aged to evoTimer
                                      # 150 it evolved sideways into Vegiemon (25), so it is out
LINE = "Psst. You. Yeah you."
OFFER_LINES = ("Want it bigger? I got it.", "Any next stage you like.", "Jijimon dont need to know.")
PRICE_HEAD = "Bits up front. Items too."
DEAL = ("Deal.", "No way.")
REFUSE_ULT = ("Thats top shelf already.", "Nothing higher to sell ya.")
REFUSE_SUKA = ("Not touching that. No.", "Get it cleaned up first.")
REFUSE_NONE = ("Nothing for ya. Scram.",)
PICK_LINES = ("Pick one. Any one.",)
MORE = "More"
CONFIRM = ("So you want", "Last chance to walk.")    # the pick's name (07 98) on the row between
DO_IT = ("Do it.", "Walk away.")
PAID_LINES = ("No refunds. Ever.", "Hold still. This tickles.")
BROKE_LINES = ("Bits short. No credit.", "Come back loaded.")
SHORT_LINES = ("Youre short on", "No items no deal.")  # the item's name (09 pp) on the row between
NEVER_LINES = ("Your loss. Beat it.",)
BUSY_LINES = ("Patience. Already on it.",)            # a paid request still waits for the responder's evolve

# The prices (plan Task 6 sells them): stage -> (bits, ((item, amount), ...)). Item ids in ITEM_PARA, asserted by name
# on the disc in main (ITEM_NAMES; 23-28 are the six stat chips, gen_factory.REWARD_NAMES): small and medium HP
# recovery and the small MP recovery the shops sell. Ids only ship.
SMALL_HP, MEDIUM_HP, SMALL_MP = 0, 1, 4
ITEM_NAMES = ((SMALL_HP, "sm.recovery"), (MEDIUM_HP, "med.recovery"), (SMALL_MP, "MP Floppy"))
PRICES = {1: (2000, ()), 2: (10000, ((SMALL_HP, 3),)), 3: (50000, ((MEDIUM_HP, 5), (SMALL_MP, 3))),
          4: (250000, ((23, 1), (24, 1), (25, 1), (26, 1), (27, 1), (28, 1)))}

# ---- the cast (plan Task 5) -----------------------------------------------------
# Goons, Goburimon (80) and Fugamon (89), stand in pairs and fight on confirm, fleeable and predefined as the factory's
# regulars (gen_factory.talk_section: pstat 0xFA = 1, the pair's script ids in 0xFB..0xFD, 0xFA cleared in every
# arrival), and they are back on every visit. A flee from BMHD1 lands on the host, GCAN07, whose arrival leaves 0xFA
# set: dw.content's stale-0xFA clear clears it there (main asserts GCAN07's script never writes 0xFA). Row 250 is Task 1's rung
# (docs/GAME.md 3.11): MetalEtemon and a Fugamon pair, run in game with 38,296 B of heap free (PROOF_HEAP); every
# other screen keeps to the factory's HEAP_BUDGET. MetalEtemon's fight is predefined too, with him alone, so the pair
# cannot roll to join (src/main/btl.c:262-339), and it plays battle track 0, stock's scripted-fight track: all 36 DG
# scripts that write pstat 0xFA = 1 get it, the boss fights among them (TUNN02's Ogremon gang, script 26; WaruMonzaemon
# on OMOC08, 145; CHKA01's last fights, 63) but also small ones (GCAN05's Agumon, MAYO00's Dokunemon). An open fight
# would give his type 0x41 track 1, the ordinary one: ENEMY_MUSIC_MAPPING covers types 0x43..0x6F only (:360-377).
# Another track would need an entry hook on playMusic or loadBattleData, as the service hooks tickConditions: not built.
# How hard, from tools/fight_sim.py --market against the average Ultimate with 3 x 5000 heals (2000 fights; the glade
# boss 80.8 %): a goon 100 %, MetalEtemon 50.3 %.
RECRUIT_TRIGGER = 631                 # MetalEtemon beaten and his haul paid: recruited (docs/GAME.md 4.8)
HAUL_BITS = 100000
HAUL_ITEMS = PRICES[3][1] + tuple((chip, 5) for chip in range(23, 29))   # the Rookie-to-Champion price's items and
                                      # 5 of each stat chip (the glade's 30), once: 8 stock kinds; the reward adds
                                      # DISK, so the haul is 9 kinds and needs up to 9 free slots
HAUL_SCRATCH = 91                     # unsaved and free (docs/GAME.md 4.7): E.haul_tail counts the kinds the bag lacks
PROOF_HEAP = 177574                   # row 250's estimate, MetalEtemon + 2 Fugamon (GAME.md 3.11)
GOON = (F.GUARDROMON[0], (35, 35, 30, 0))     # a Guardromon's numbers; each goon's own moves:
GOON_MOVES = {80: (0x2E, 0x2F, 0x30, 0xFF),   # Spit Fire, Magma Bomb, Sonic Jab
              89: (0x2E, 0x2F, 0x30, 0xFF)}   # Spit Fire, Magma Bomb, Megaton Punch
METALETEMON = ((9000, 20000, 700, 600, 480, 400, 9999), (0x30, 0x32, 0x38, 0x3B), (35, 35, 30, 0))
# Megaton Punch, Buster Dive, Thunder Justice, finisher Dark Network & Concert Crush (92); MP for 60 picks of Thunder
# Justice (330 a pick)
BOSS_AT = F.ARENA                     # the factory's boss spot: open floor, out of reach of spawn 0
PLAN = {   # row: [(role, species, (x, z), group, line)], slot by slot; a pair shares a group
    244: [("regular", 80, (-2000, -300), 1, "This aint a tour."), ("regular", 80, (-1500, -300), 1, "Boss says scram."),
          ("regular", 89, (1700, -1700), 2, "Wrong door pal."), ("regular", 89, (2200, -1700), 2, "You lost or something?")],
    245: [("regular", 80, (-2400, -600), 1, "Keep your hands off."), ("regular", 80, (-1900, -600), 1, "Nothing to see here."),
          ("regular", 89, (1800, -600), 2, "Got bits? Hand em over."), ("regular", 89, (2300, -600), 2, "Who let you in?")],
    246: [("regular", 80, (-2000, -2600), 1, "This loot aint yours."), ("regular", 80, (-1500, -2600), 1, "Turn around. Slowly."),
          ("regular", 89, (1500, -2400), 2, "Boss hates visitors."), ("regular", 89, (2000, -2400), 2, "Last chance pal.")],
    250: [("boss", 65, BOSS_AT, 0, None),
          ("regular", 89, (-2200, -1000), 1, "Boss is busy. Beat it."), ("regular", 89, (-1700, -1000), 1, "You wanna dance?")],
    251: [("regular", 80, (800, -300), 1, None), ("boss", 65, (-1400, 100), 0, None)],
}
SHOWN = {(250, 0): False, (251, 0): False, (251, 1): True}   # (row, slot): placed only while RECRUIT_TRIGGER is this
BOSS_LINES = ("So. You found my stash.", "Nobody walks out with it.")
EXIT_PAGES = (("Fine. Fine! You win.", "Take the stash. All of it.", "I need a new line of work."),
              ("Find me in town. Back room.", "Bring bits. Lots of bits."))
FULL_LINES = ("Your bag is stuffed kid.",
              E.dialog_text(["Needs "]) + b"\x04" + bytes([HAUL_SCRATCH]) + E.dialog_text([" free slots."]),
              "Clear room. Then beat me.")
STACK_LINES = ("You got too much of that.", "Use some up.", "Then beat me again.")
PURSE_LINES = ("Your purse is stuffed.", "Spend some bits first.", "Then beat me again.")
HINT = ("Looking for the boss?", "Big canyon. Way down deep.", "Past the rock fall. Shh.")   # no stock place name
# The haul's Tech Disk (Part 9 Phase C): a dw.moves item, never in HAUL_ITEMS (stock ids). The win path sets the
# market's flag gen_moves.CATCHUP_FLAG while 631 is clear; BMHD4's and BMBR1's arrivals give the disk to a save whose
# haul was paid before (gen_moves.catchup_arrival): one dw.market flag, so it cannot be paid twice. The folder's second
# paid box names it on a third line.
DISK, DISK_NAME = gen_moves.haul_disk("market")
DISK_LINE = "Take this %s too." % DISK_NAME
# The Tech Disk shelf (Phase C Task 5, ruling P7): the back room's [[shop]] SHELF sells gen_moves.SHELF's disks at their
# own item.toml prices (no `price`: no warning, and a sale pays half). Both talkers open it from a menu: the goon after
# his hint (before 631), MetalEtemon beside his service (after). spec.json carries the rows for verify_market.py.
SHELF = "disks"
GOON_MENU = ("Tech Disks", "Leave")
BOSS_MENU = ("Evolve", "Tech Disks", "Leave")


def make_cast():
    """{row: [Rec]} from PLAN: every record a fighter (followMode 2, it stands and faces you; scriptId 5 + slot, as stock
    numbers talk sections), running off toward the nearer side wall when beaten."""
    out = {}
    for row, plan in PLAN.items():
        out[row] = []
        for slot, (role, sp, at, group, _) in enumerate(plan):
            stats, moves, weights = METALETEMON if sp == 65 else (GOON[0], GOON_MOVES[sp], GOON[1])
            words = F.fighter(sp, at, 5 + slot, stats, moves, weights, (3400 if at[0] > 0 else -3400, at[1]), F.RANGE[role])
            out[row].append(F.Rec(sp, slot, 5 + slot, role, (at[0], 0, at[1]), words, group))
    return out


CAST = make_cast()


# ---- the five scenes ------------------------------------------------------------
LABELS = ("floor", "trace", "rack", "wall", "crate", "counter")
GROUND = (0, 1)
MATS = dict(trace=1, rack=2, wall=3, crate=4, counter=5)
FLAT = dict(trace=(196, 186, 150), rack=(70, 76, 84), wall=(84, 80, 76), crate=(132, 104, 64), counter=(110, 84, 60))
FG_MATS = ("rack", "counter")
ART = os.path.join(ROOT, "art", "newmaps", "market_%d.png")    # tools/paint_market.py; screen i is %d = i + 1
MIN_TRACE = 0.03                      # of the floor's trace pixels the art must show as trace (the plan's floor) ...
MIN_LIT, TRACE_LIFT = 0.15, 20        # ... and show as trace standing TRACE_LIFT (L) over the 15 px median of the
TRACE_ERODE = {1: 3}                  # paving round it. classify fits its trace on the painting's own pixels at the
                                      # scene's traces, so it reads a faded smear as trace too (BMHD1: 41.7%); the lift
                                      # does not (smears 3.6-8.6%, picks 31.3-54.5%). The trace erosion: 3-5 px traces
# circuit()'s output per screen (sha256 of its prims' centres and radii, rounded, first 16 hex digits), pinned because
# the committed art is painted over it and numpy's Generator stream is not promised stable across versions (laid with
# numpy 2.4.4)
CIRCUIT_SHA = ("14e2959035ded026", "9d2947de35652aa0", "1dd3f22d74ab572f", "152b5332693f0192", "615e6e7d4498dcd6")
TRACE_W, TRACE_GAP, PAD_R = 30, 90, 40   # a trace's width, a bundle's pitch, a round pad's radius
BEND_R = 150                          # the bundle's middle line bends on this radius; the others share its centre


def trace(plane, pts, n=3, stagger=0):
    """A bundle of n parallel thin traces through the corners `pts` (right-angle turns), after File City's plaza
    paving (TWNB01-24: pale traces in grey stone, parallel bundles, rounded right-angle turns, round pads at the ends).
    plane: "floor" (x, z), "back" (x, y on the back wall's face) or "left"/"right" (z, y on a side wall's face). Each
    leg is a box raised 2 off its surface (label `trace`, a ground label); each bend is a quarter arc of small squares,
    the lines' arcs concentric; each end is a round pad, three crossed squares (the engine's cylinders have no caps, and
    a flat ellipsoid's hit is float32 noise). A wall bundle lies on a darker plate (label `wall`, group `panel`), the
    board it is printed on. With `stagger`, line k of the bundle ends k * stagger short, so the pads step back."""
    def piece(a, b, wa, wb):
        if plane == "floor":
            return F.box(a, b, wa, wb, 2, "trace")
        if plane == "back":
            return F.box(a, F.ZB - 1, wa, 2, wb, "trace", y0=b - wb / 2)
        return F.box(F.HX - 1 if plane == "right" else -F.HX + 1, a, 2, wa, wb, "trace", y0=b - wb / 2)

    def pad(a, b):
        return [piece(a, b, *wh) for wh in np.array(((2, 1.2), (1.2, 2), (1.7, 1.7))) * PAD_R]
    legs = list(zip(pts, pts[1:]))
    assert all(a0 == a1 or b0 == b1 for (a0, b0), (a1, b1) in legs), "a trace turns at right angles"
    assert all(abs(a1 - a0) + abs(b1 - b0) >= 2 * BEND_R for (a0, b0), (a1, b1) in legs[1:-1]), "a leg holds two bends"
    unit = [np.sign((a1 - a0, b1 - b0)) for (a0, b0), (a1, b1) in legs]
    left = [np.array((-v[1], v[0])) for v in unit]
    out = []
    for k in range(n):
        d = (k - (n - 1) / 2) * TRACE_GAP
        at = np.array(pts[0], float) + d * left[0]
        for j in range(1, len(pts) - 1):            # a bend: straight to its first tangent point, then the arc
            u, v = unit[j - 1], unit[j]
            c = np.array(pts[j], float) - u * BEND_R + v * BEND_R     # the middle line's centre, shared by all
            r = BEND_R - d * float(left[j - 1] @ v)                   # inside the turn: smaller
            t1 = c - v * r
            out.append(piece(*(at + t1) / 2, abs(t1[0] - at[0]) + TRACE_W, abs(t1[1] - at[1]) + TRACE_W))
            steps = max(2, int(np.ceil(r * np.pi / 2 / (0.6 * TRACE_W))))
            out += [piece(*(c + r * (-v * np.cos(th) + u * np.sin(th))), TRACE_W, TRACE_W)
                    for th in np.linspace(0, np.pi / 2, steps + 1)]
            at = c + u * r
        end = np.array(pts[-1], float) + d * left[-1] - unit[-1] * k * stagger
        out.append(piece(*(at + end) / 2, abs(end[0] - at[0]) + TRACE_W, abs(end[1] - at[1]) + TRACE_W))
        out += pad(*(np.array(pts[0], float) + d * left[0])) + pad(*end)
    if plane != "floor":                            # the plate behind the bundle, its bounds plus a margin
        a, b = np.array(pts, float).T
        m = (n - 1) / 2 * TRACE_GAP + 2 * PAD_R
        a0, a1, b0, b1 = a.min() - m, a.max() + m, b.min() - m, b.max() + m
        if plane == "back":
            plate = F.box((a0 + a1) / 2, F.ZB - 0.5, a1 - a0, 1, b1 - b0, "wall", y0=b0, tone=0.0)
        else:
            plate = F.box(F.HX - 0.5 if plane == "right" else -F.HX + 0.5, (a0 + a1) / 2, 1, a1 - a0, b1 - b0, "wall",
                          y0=b0, tone=0.0)
        out.append(dict(plate, group="panel"))
    return out


def decoration(q):
    """Traces and their plates: drawn in the guide and labelled, never in the collision (E.collision walls the footprint
    of any box near the floor)."""
    return q["mat"] == "trace" or q["group"] == "panel"


def vault(door):
    """The factory's hall (side walls, back wall with the doorway `door` or solid), its two pipe runs high on the back
    wall as cable runs, low conduit boxes out of the floor along both side walls and pipe stubs out of the back wall
    away from the doorway, all on cells the walls already block. The cables and pipes are labelled `wall`: they are
    fixed to the walls, behind every character, so they are backdrop and never foreground sprites."""
    p = [dict(q, mat="wall", group="wall", tone=0.8) if q["mat"] == "pipe" else q for q in F.hall(door)]
    p += [F.box(s * (F.HX - 40), z, 80, 500, 90, "wall", tone=0.7) for s in (-1, 1) for z in (-2600, -300)]
    p += [F.box(x, F.ZB - 40, 120, 80, 120, "wall", y0=260, tone=0.9) for x in (-3000, 3000)
          if door is None or abs(x - door[0]) > door[1] + 600]
    return p


def rack(x, z, w, d, h=1100, tone=0.5):
    """A server rack (or a shelf, in the back room): drawn over characters behind it."""
    return F.box(x, z, w, d, h, "rack", tone=tone)


def crate(x, z, s, h=None, y0=0.0, tone=0.5):
    return F.box(x, z, s, s, h or s, "crate", y0=y0, tone=tone)


def lamp(x):
    """A dim lamp on the back wall's face, out of reach (no collision: its bottom is far above a character's head, and
    only wall is behind it, so nothing can be walked behind it): `wall`, like the cables."""
    return F.ell(x, 950, F.ZB - 50, 90, 45, 50, "wall", 1.0)


# Each scene: props (traces included), the doorway (x, half width) or None, three walk spots.
def vault_entrance():
    """BMHD1: racks along the left wall, loot crates by the right, open floor for goon pairs, the way on back right."""
    door = (1200, 450)
    p = vault(door) + [rack(-3150, z, 700, 600, tone=t) for z, t in ((-2200, 0.3), (-1300, 0.6), (-400, 0.4), (500, 0.7))]
    p += [crate(2500, -2900, 420), crate(2950, -2900, 380, 300, tone=0.7), crate(2650, -2500, 360, tone=0.3),
          crate(2600, -2900, 340, y0=420, tone=0.8), lamp(-2600), lamp(2600)]
    p += trace("floor", [(-2300, -3400), (-2300, -2000), (-300, -2000)])
    p += trace("floor", [(800, -3400), (800, -2400), (1800, -2400)])
    p += trace("floor", [(-1600, 400), (-200, 400), (-200, 1200)])
    p += trace("back", [(-3300, 350), (-1700, 350), (-1700, 750), (300, 750)]) + trace("back", [(1900, 450), (3300, 450)])
    p += trace("right", [(-500, 350), (600, 350), (600, 750), (1300, 750)])
    return p, door, [(-1200, -1800), (1300, -600), (400, -2700)]


def rack_hall():
    """BMHD2: racks along the right wall and an island of them at the back, crates front left, the way on back left."""
    door = (-1200, 450)
    p = vault(door) + [rack(3150, z, 700, 600, tone=t) for z, t in ((-2000, 0.4), (-1100, 0.7), (-200, 0.3), (700, 0.6))]
    p += [rack(800, 500, 1600, 500, 1000, 0.5), crate(-2700, -2900, 420, tone=0.4), crate(-2250, -2950, 380, 300, tone=0.7),
          crate(-2600, -2500, 340, tone=0.2), lamp(-2600), lamp(200)]
    p += trace("floor", [(-2600, -1800), (-1000, -1800), (-1000, -200)])
    p += trace("floor", [(400, -3400), (400, -2200), (2000, -2200)])
    p += trace("floor", [(-200, -600), (-200, 200), (-600, 200), (-600, 1000)])
    p += trace("back", [(-500, 400), (400, 400), (400, 800), (3300, 800)]) + trace("back", [(-3300, 600), (-2100, 600)])
    p += trace("left", [(-1800, 400), (-600, 400), (-600, 800), (1200, 800)])
    return p, door, [(-1500, -1500), (1500, -1600), (-300, -2700)]


def loot_store():
    """BMHD3: stacked loot on both sides, racks in the back corners, the way on straight ahead."""
    door = (0, 450)
    p = vault(door) + [rack(-2700, 900, 1200, 700, tone=0.4), rack(2700, 900, 1200, 700, 1000, 0.6)]
    p += [crate(-2700, -1600, 440, tone=0.3), crate(-2250, -1600, 400, tone=0.6), crate(-2500, -1600, 360, y0=440, tone=0.8),
          crate(2600, -1900, 420, tone=0.5), crate(2650, -1450, 380, 320, tone=0.2), crate(2900, -2600, 400, tone=0.7),
          lamp(-1100), lamp(1100)]
    p += trace("floor", [(-1800, -3400), (-1800, -2200), (-500, -2200)])
    p += trace("floor", [(1800, -3200), (1200, -3200), (1200, -500), (1600, -500)])
    p += trace("floor", [(-1200, 200), (-200, 200), (-200, 1200)])
    p += trace("back", [(-1800, 400), (-700, 400), (-700, 800)]) + trace("back", [(700, 800), (700, 400), (1800, 400)])
    p += trace("left", [(-2200, 300), (-1000, 300), (-1000, 700), (0, 700)])
    p += trace("right", [(-2400, 500), (-800, 500), (-800, 900), (100, 900)])
    return p, door, [(-1400, -800), (1400, -500), (0, -2500)]


def boss_chamber():
    """BMHD4: MetalEtemon's vault: great racks in the back corners, loot in the front ones, an open arena round
    BOSS_AT framed by a bundle of traces, no way on."""
    p = vault(None) + [rack(-2700, 900, 1400, 1000, 1200, 0.3), rack(2700, 900, 1400, 1000, 1100, 0.55)]
    p += [crate(-2800, -2900, 440, tone=0.4), crate(-2350, -2950, 380, 320, tone=0.7), crate(2800, -2900, 420, tone=0.5),
          crate(2800, -2900, 360, y0=420, tone=0.8), lamp(-1200), lamp(1200)]
    p += trace("floor", [(-900, 1200), (-900, -300), (900, -300), (900, 1200)])
    p += trace("floor", [(0, -3400), (0, -2200), (-1600, -2200)])
    p += trace("back", [(-1900, 400), (-800, 400), (-800, 800), (800, 800), (800, 400), (1900, 400)])
    p += trace("left", [(-2400, 400), (-1000, 400), (-1000, 800), (100, 800)])
    p += trace("right", [(-2400, 400), (-1000, 400), (-1000, 800), (100, 800)])
    return p, None, [(-2000, -2000), (2000, -1800), (0, -2600)]


def back_room():
    """BMBR1: a cramped black market: shelves of dubious goods down both walls, a counter at the back left, a curtain
    hung at the back right, crates by the door; the middle left open for him to stand and a partner to evolve."""
    p = vault(None) + [rack(s * 3150, z, 700, 600, 1200, t) for s in (-1, 1)
                       for z, t in ((-2300, 0.3), (-1400, 0.6), (-500, 0.4), (400, 0.7))]
    p += [F.box(-1400, 700, 2600, 400, 450, "counter", tone=0.5), F.box(1900, F.ZB - 60, 1600, 120, 1300, "wall", tone=0.9),
          crate(-2400, -3000, 400, tone=0.5), crate(2400, -3100, 380, 320, tone=0.3), lamp(-2600), lamp(400)]
    p += trace("floor", [(-1800, -3400), (-1800, -2000), (400, -2000), (400, -400)])
    p += trace("floor", [(1600, -3200), (1600, -2400)])
    p += trace("back", [(-3300, 650), (-2400, 650), (-2400, 1050), (-500, 1050)])
    return p, None, [(-1200, -1200), (1300, -800), (0, -2600)]


CIRCUIT = 30                          # bundles circuit() adds per screen: the plaza's paving is covered with traces


def circuit(prims, door, seed, count=CIRCUIT):
    """Floor bundles laid at random (a fixed seed per screen) over the open floor, so it is covered with traces as File
    City's plaza paving is: 1-4 lines, straight, one bend or two (an S), the pads often staggered. Each lies, a cell to
    spare, on floor the scene's own collision leaves walkable, and 150 clear of every other floor trace."""
    scr = dataclasses.replace(F.SCREENS[0], floor=F.floor_fn(door), strips={})
    x, z = E.cell_grid()
    free = E.collision(scr, [q for q in prims if not decoration(q)])[0] == 0
    near = lambda cx, cz, rx, rz, grow: (np.abs(x - cx) <= rx + grow) & (np.abs(z - cz) <= rz + grow)
    for cx, cz, rx, rz in floor_traces(prims):
        free &= ~near(cx, cz, rx, rz, 150)
    rng, out = np.random.default_rng(seed), []
    for _ in range(20000):
        if len(out) == count:
            break
        n, stagger = int(rng.choice((1, 2, 3, 3, 4))), int(rng.choice((0, 60)))
        lens = 50 * rng.integers(8, 26, size=int(rng.choice((1, 2, 2, 3, 3))))   # one leg, an L or an S
        d0 = np.array(((1, 0), (-1, 0), (0, 1), (0, -1))[rng.integers(4)])
        d1 = d0[::-1] * rng.choice((-1, 1))
        pts = [50 * np.array((rng.integers(-70, 71), rng.integers(-80, 31)))]
        for k, length in enumerate(lens):
            pts.append(pts[-1] + (d0, d1)[k % 2] * length)
        w = (n - 1) / 2 * TRACE_GAP + PAD_R
        rects = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, abs(b[0] - a[0]) / 2 + w, abs(b[1] - a[1]) / 2 + w)
                 for a, b in zip(pts, pts[1:])]
        if all(free[near(*r, 50)].all() and near(*r, 50).any() for r in rects):
            for r in rects:
                free &= ~near(*r, 150)
            out += trace("floor", [tuple(int(v) for v in q) for q in pts], n, stagger)
    return out


RAW_SCENES = (vault_entrance, rack_hall, loot_store, boss_chamber, back_room)


@functools.lru_cache(None)
def scene(i):
    """RAW_SCENES[i] with circuit()'s bundles over its open floor."""
    p, door, walk_at = RAW_SCENES[i]()
    c = circuit(p, door, seed=i + 1)
    sha = hashlib.sha256(np.array([list(q["c"]) + list(q["r"]) for q in c], np.float64).round(3).tobytes()).hexdigest()
    assert sha[:16] == CIRCUIT_SHA[i], "%s: circuit() laid different traces (%s): numpy's random stream changed " \
        "(numpy %s; the art was laid with 2.4.4). Repaint the art (tools/paint_market.py) or pin the layout" \
        % (NAMES[i], sha[:16], np.__version__)
    return p + c, door, walk_at


SCENES = tuple(functools.partial(scene, i) for i in range(len(RAW_SCENES)))


def floor_traces(prims):
    """The floor's traces and pads, as footprints (x, z, half width, half depth)."""
    return [(q["c"][0], q["c"][2], q["r"][0], q["r"][2]) for q in prims if q["mat"] == "trace" and q["c"][1] == -1]


FORWARD = {244: 245, 245: 246, 246: 250}   # the way on, BMHD1 to BMHD4; BMHD4 and the back room have none


def warps(i):
    """The factory's convention (INTERNALS 3.4): slot 0 the forward arrival (cell 110 back: the host's new slot for
    BMHD1 and the back room, else the previous screen's slot 2), slot 1 where a save resumes (the host's return spawn;
    no cell is 111), slot 2 the back arrival (cell 112 on to FORWARD's row, its slot 0) where there is a doorway."""
    w = np.zeros((6, 10), np.int16)
    w[4:, :] = -1
    who = TOWN if i == ROOM else HOST
    back = (who["row"], who["warp"]) if i in (0, ROOM) else (ROWS[i - 1], 2)
    w[:, 0] = F.SPAWN0 + (0x800,) + back
    w[:, 1] = who["spawn"] + (who["row"], who["save_exit"])     # the host's return spawn (the folder's `resume`)
    door = SCENES[i]()[1]
    assert (door is None) == (ROWS[i] not in FORWARD), "%s: a doorway exactly where there is a way on" % NAMES[i]
    if door:
        w[:, 2] = (door[0], 0, F.SPAWN2_Z, 0, FORWARD[ROWS[i]], 0)
    return w


def make_screen(i):
    door = SCENES[i]()[1]
    strips = {110: F.strip_back}
    if door is not None:
        strips[112] = lambda x, z, door=door: F.in_door(x, z, door) & (z > F.ZB)
    recs = CAST[ROWS[i]]
    return Screen(name=NAMES[i].lower(), row=ROWS[i], vp=F.VP, vr=F.VR, h=F.H_PROJ, grid=F.GRID, paint=F.PAINT,
                  lights=F.LIGHTS, labels=LABELS, ground=GROUND, mats=MATS, flat=FLAT, fg_mats=FG_MATS, painted_props=(),
                  floor=F.floor_fn(door), strips=strips, warps=warps(i), regions=(-1,) * 8 if i == ROOM else F.REGIONS,
                  records=[struct.pack("<%dh" % len(r.words), *r.words) for r in recs],
                  albedo=F.albedo_fn([], door), floor_label=F.floor_label_fn([], door), sun=F.SUN)


SCREENS = [make_screen(i) for i in range(len(ROWS))]


def strip_targets(i):
    """{strip value: (x, z)} the walk test steps onto: the back strip's middle, the doorway's first row."""
    door = SCENES[i]()[1]
    return {110: (F.ENTRY_X, F.BACK_STRIP_Z - 150), **({112: (int(door[0]), F.ZB + 50)} if door else {})}


def check_screen(i, scr, grid, flat=None):
    """Every record and walk spot, spawn (and the partner beside it) and strip target is walkable, the arrivals stay two
    cells off the strips, every strip and spawn 2 is reachable from spawn 0, the cells under a floor trace are walkable
    (the motif lies on the floor, not under a prop), and BMHD4 has an open arena out of the boss's reach of spawn 0.
    With art (`flat`: the flat guide's grid) strip 110 loses no cell and strip 112 keeps every row and three cells of
    its first, as the factory's; the traces are judged on the scene's own collision."""
    prims, door, walk_at = SCENES[i]()
    if flat is not None:
        assert ((flat == 110) <= (grid == 110)).all(), "%s: the art blocks cells of strip 110" % NAMES[i]
        rows = sorted({r for r, _ in zip(*np.nonzero(flat == 112))})
        assert not rows or all((grid[r] == 112).any() for r in rows) and (grid[rows[-1]] == 112).sum() >= 3, \
            "%s: strip 112 must keep every row and 3 cells of its first" % NAMES[i]
    for rec in scr.records:
        x, _, z = struct.unpack_from("<3h", rec, 4)
        assert grid[F.cell(x, z)] == 0, "%s: the record at (%d, %d) must stand on floor" % (NAMES[i], x, z)
    for value, (x, z) in strip_targets(i).items():
        assert grid[F.cell(x, z)] == value, "%s: strip %d's target (%d, %d) must be on the strip" % (NAMES[i], value, x, z)
    spots = [(F.SPAWN0[0], F.SPAWN0[2], 0x800)] + ([(door[0], F.SPAWN2_Z, 0)] if door else [])
    for x, z, rot in spots:
        r, c = F.cell(x, z)
        assert grid[r, c] == 0 and grid[F.cell(*F.partner_at(x, z, rot))] == 0, \
            "%s: the spawn at (%d, %d) and the partner's spot must be floor" % (NAMES[i], x, z)
        near = grid[max(r - 2, 0):r + 3, max(c - 2, 0):c + 3]
        assert not ((near >= 110) & (near < 120)).any(), "%s: an arrival must stay 2 cells off the exit strips" % NAMES[i]
    seen = F.reach(grid, F.cell(F.SPAWN0[0], F.SPAWN0[2]))
    for value in scr.strips:
        cells = set(zip(*np.nonzero(grid == value)))
        assert cells and cells <= seen, "%s: strip %d must be reachable floor" % (NAMES[i], value)
    for x, z in [s[:2] for s in spots] + walk_at:
        assert F.cell(x, z) in seen, "%s: (%d, %d) must be reachable from spawn 0" % (NAMES[i], x, z)
    for cx, cz, rx, rz in floor_traces(prims):
        for x in np.arange(cx - rx, cx + rx + 1, 50):
            for z in np.arange(cz - rz, cz + rz + 1, 50):
                assert (grid if flat is None else flat)[F.cell(x, z)] != 0x80, \
                    "%s: the floor trace at (%d, %d) lies on a wall cell" % (NAMES[i], x, z)
    if i == PROOF:
        r, c = F.cell(*BOSS_AT)
        assert (grid[r - 6:r + 7, c - 6:c + 7] == 0).all() and \
            np.hypot(BOSS_AT[0] - F.SPAWN0[0], BOSS_AT[1] - F.SPAWN0[2]) > F.RANGE["boss"] + 300, \
            "BMHD4 needs an open arena out of the boss's reach of spawn 0"
    for rec in scr.records:                          # nothing that fights within reach of an arrival (docs/GAME.md 6)
        w = struct.unpack_from("<9h", rec)           # species, followMode (1: a worker, never fights), x, y, z, .., range
        for x, z, _ in spots:
            assert w[1] == 1 or np.hypot(w[2] - x, w[4] - z) > w[8] + 300, \
                "%s: the %d at (%d, %d) is within its range + 300 of the spawn at (%d, %d)" % (NAMES[i], w[0], w[2], w[4], x, z)


def scene_labels(i, frame=None):
    """The scene's label per pixel, with the wall traces as `wall`: only the floor's traces are ground, and only they
    teach the classifier what a trace looks like."""
    prims = SCENES[i]()[0]
    return E.labels(SCREENS[i], [dict(q, mat="wall") if q["mat"] == "trace" and q["c"][1] != -1 else q for q in prims],
                    frame)


def painted_map(i, rgb):
    """What painted art (backdrop crop) shows per pixel (E.classify, the thin trace fitted on a 3 px erosion), the IoU of
    its ground with the scene's, the share of the scene's floor-trace pixels it shows as trace, and the share it shows
    as trace standing TRACE_LIFT over the paving round it (the contrast a washed-out painting loses)."""
    import cv2
    lab_map = scene_labels(i)
    painted = E.classify(SCREENS[i], rgb, lab_map, TRACE_ERODE)
    gl, pg = np.isin(lab_map, GROUND), np.isin(painted, GROUND)
    L = cv2.cvtColor(np.clip(rgb, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB)[..., 0]
    lit = L.astype(np.float32) - cv2.medianBlur(L, 15) >= TRACE_LIFT
    t = lab_map == 1
    return painted, (gl & pg).sum() / (gl | pg).sum(), (painted[t] == 1).mean(), ((painted == 1) & lit)[t].mean()


@functools.lru_cache(None)
def built(i):
    """Screen i's grid, MAP and TFS, the backdrop's idx and day palette, its foreground sprites (rects; n8 their texture
    pages, MAP_ENTRIES' TIM count), and the art's ground IoU and trace share (None when flat). From its painted art when
    there is one (as the factory's: the collision fitted to the art, racks and the counter cut into foreground
    sprites), else from the flat guide. Traces and their plates are decoration on a surface: they are in the guide and
    the labels, never in the collision."""
    scr, prims = SCREENS[i], SCENES[i]()[0]
    solid = [q for q in prims if not decoration(q)]
    painted = fg = iou = share = lit = flat = None
    if os.path.exists(ART % (i + 1)):
        art = Image.open(ART % (i + 1)).convert("RGB")
        assert art.size == (scr.pbw, scr.pbh), "%s must be %dx%d (the paint frame)" % (ART % (i + 1), scr.pbw, scr.pbh)
        rgb = np.asarray(art, np.float32)[scr.crop:scr.crop + scr.bh]
        painted, iou, share, lit = painted_map(i, rgb)
        assert iou >= F.MIN_GROUND_IOU, "%s does not match the scene (ground IoU %.3f < %.2f): repaint it" \
            % (ART % (i + 1), iou, F.MIN_GROUND_IOU)
        assert share >= MIN_TRACE, "%s washed out the circuitry (%.1f%% of the floor's trace pixels read as trace, " \
            "under %d%%): repaint it" % (ART % (i + 1), 100 * share, 100 * MIN_TRACE)
        assert lit >= MIN_LIT, "%s washed out the circuitry (%.1f%% of the floor's trace pixels read as trace standing " \
            "%d over the paving, under %d%%): repaint it" % (ART % (i + 1), 100 * lit, TRACE_LIFT, 100 * MIN_LIT)
        fg = E.foreground_pixels(scr, prims, painted)
        flat = E.collision(scr, solid)[0]
    else:
        rgb = E.guide(scr, prims)
    grid, order = E.collision(scr, solid, painted, fg)
    idx, day = E.quantise(rgb, painted)
    assert not (day[idx] == 0).any()
    rects, pages = E.build_sprites(scr, fg, order, idx, prims) if fg is not None else ([], [])
    if rects:                                        # cells the finished sprites would draw wrong
        grid[E.order_errors(scr, grid, fg, order, rects)] = 0x80
    try:
        check_screen(i, scr, grid, flat)
    except AssertionError:                           # show what failed
        path = os.path.join(ROOT, "build-debug", "newmap", "market", "failed_%s.png" % scr.name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        Image.fromarray(F.overlay(scr, grid, F.pal(day)[idx])).save(path)
        print("collision overlay of the failed screen: %s" % path)
        raise
    tims = [E.build_tim(pg, k, day) for k, pg in enumerate(pages)]
    mapb = E.build_map(scr, grid, tims, E.build_objects(rects) if rects else b"")
    tfsb = E.build_tfs(scr, idx, [day])
    assert len(mapb) <= MAX_FILE and len(tfsb) <= MAX_FILE
    return dict(scr=scr, grid=grid, idx=idx, day=day, map=mapb, tfs=tfsb, rects=rects, n8=len(tims), iou=iou,
                share=share, lit=lit)


class L(str):
    """A label in asm's parts: this place."""


class R(str):
    """A u16 offset of that label in asm's parts."""


def asm(at, parts):
    """The bytes of `parts` (bytes, L marks, R u16 offsets) placed at offset `at`, and the labels' offsets."""
    pos, labels = at, {}
    for q in parts:
        if isinstance(q, L):
            assert q not in labels, q
            labels[q] = pos
        pos += 2 if isinstance(q, R) else 0 if isinstance(q, L) else len(q)
    return b"".join(struct.pack("<H", labels[q]) if isinstance(q, R) else b"" if isinstance(q, L) else q
                    for q in parts), labels


def jump(to):
    return [b"\x16\x00", R(to)]


def if_eq(pstat, value, to):
    """IF pstat == value: jump to `to` (docs/GAME.md 4.5)."""
    return [b"\x19\x00" + bytes([0x08, 0, pstat, value]) + b"\x10\x00", R(to), b"\x19\x00"]


def switch(pstat, to):
    """`18`: by pstat into `to`; past the end takes the last."""
    return [bytes([0x18, pstat]) + struct.pack("<H", len(to))] + [R(t) for t in to]


def choice(rows, to, cancel):
    """SET_SELECTION (docs/GAME.md 4.5): one row per entry, confirm jumps to its label; Triangle lands on the cancel
    code, a jump to `cancel`."""
    return ([bytes([0x10, len(rows)])] + [R(t) for t in to]
            + [b"\x1a\x00" + E.dialog_text(rows) + b"\x0d\x00\x00\x00\x12\x00"] + jump(cancel))


def request(n, loop):
    """Pstat 92 = n to the responder, then a frame's wait while it is not 0 (it answers at VBlank)."""
    return [bytes([0x1E, 0, REQ_PSTAT, n]), L(loop), b"\x67\x00\x01\x00",
            b"\x19\x00" + bytes([0x09, 0, REQ_PSTAT, 0]) + b"\x10\x00", R(loop), b"\x19\x00"]


def price_rows(bits, items):
    """The price as rows: the head, the bits as a number, then each item as its count and its name (09 from pstat
    ITEM_PSTAT + k, which the stage's branch sets), so the names come from the disc."""
    return [PRICE_HEAD, "%d bits." % bits] + [E.dialog_text(["%d x " % n]) + bytes([9, ITEM_PSTAT + k])
                                              for k, (_, n) in enumerate(items)]


def service_talk(at, owner):
    """MetalEtemon's talk in the back room (plan Task 6), for a section at offset `at`. His line, then request 1 to
    the responder, and a switch on its result: an Ultimate, a Sukamon and an empty next level each get a refusal and end.
    Else a switch on the stage names its price (PRICES: rows of 3 a page, the items through 09 codes), then Deal or No
    way. Deal opens the picker under no speaker: the page's names (07 from pstats 95..97) and More, 3, 2 or 1 names as
    pstats 96 and 97 hold 0xFF, so an empty entry is never shown; More asks request 2 and shows the next page. A name
    copies its pstat into 98 through a switch per slot (one shared setter per species id; 0xFF and up go to the end).
    A box naming the pick (07 98), then Do it or Walk away. Do it checks the purse (money < bits) and each item (count <
    amount) in turn, and the first failure names what is missing and ends with nothing taken; else it takes the bits
    (2B) and each item (29), sets 92 = 3 and ends: the responder starts the evolution once the script is over. Before
    it pays, request 4 has the responder check the pick is still one the partner may buy, so a pick it would drop is
    refused unpaid. No way, Walk away and Triangle at any box end with nothing taken. A talk that finds a paid request
    still pending (92 = 3: the responder waits for its guards) says so and ends, so it never overwrites it."""
    end = [b"\xfe\x00"]
    say = lambda lines: [E.say(owner, list(lines))]
    p = if_eq(REQ_PSTAT, 3, "busy") + say([LINE]) + request(1, "open") + switch(RESULT_PSTAT, ["offer", "ult", "suka", "none"])
    p += [L("busy")] + say(BUSY_LINES) + end
    p += [L("ult")] + say(REFUSE_ULT) + end + [L("suka")] + say(REFUSE_SUKA) + end + [L("none")] + say(REFUSE_NONE) + end
    p += [L("offer")] + switch(STAGE_PSTAT, ["none"] + ["stage%d" % st for st in PRICES])
    for st, (bits, items) in PRICES.items():
        rows = price_rows(bits, items)
        p += [L("stage%d" % st)] + [bytes([0x1E, 0, ITEM_PSTAT + k, item]) for k, (item, _) in enumerate(items)]
        p += say(OFFER_LINES) + sum((say(rows[i:i + 3]) for i in range(0, len(rows), 3)), []) + jump("deal")
    p += [L("deal")] + choice(DEAL, ["picker", "never"], "never")
    names = [bytes([7, NAME_PSTAT + k]) for k in range(PAGE)]
    p += [L("picker")] + say(PICK_LINES)
    p += [L("page"), bytes([0x1B, 0xFF])] + if_eq(NAME_PSTAT + 1, 0xFF, "page1") + if_eq(NAME_PSTAT + 2, 0xFF, "page2")
    for n in (3, 2, 1):
        p += ([L("page%d" % n)] if n < 3 else []) + choice(names[:n] + [MORE], ["slot%d" % k for k in range(n)] + ["more"],
                                                           "never")
    p += [L("more")] + request(2, "next") + jump("page")
    for k in range(PAGE):
        p += [L("slot%d" % k)] + switch(NAME_PSTAT + k, ["set%d" % sp for sp in range(PICK_TOP)] + ["never"])
    for sp in range(PICK_TOP):
        p += [L("set%d" % sp), bytes([0x1E, 0, PICK_PSTAT, sp])] + jump("confirm")
    p += [L("confirm")] + say([CONFIRM[0], bytes([7, PICK_PSTAT]), CONFIRM[1]]) + choice(DO_IT, ["check", "never"], "never")
    p += [L("check")] + request(4, "valid") + if_eq(RESULT_PSTAT, 0, "pay") + jump("none")
    p += [L("pay")] + switch(STAGE_PSTAT, ["never"] + ["pay%d" % st for st in PRICES])
    for st, (bits, items) in PRICES.items():
        p += [L("pay%d" % st), b"\x19\x00\x25\x00\x00\x05" + struct.pack("<i", bits) + b"\x10\x00", R("broke"), b"\x19\x00"]
        for k, (item, n) in enumerate(items):
            p += [b"\x19\x00" + bytes([0x24, 0, item, 5]) + struct.pack("<H", n) + b"\x10\x00", R("short%d" % k), b"\x19\x00"]
        p += [b"\x2b\x00" + struct.pack("<i", bits)] + [bytes([0x29, 0, item, n]) for item, n in items]
        p += [bytes([0x1E, 0, REQ_PSTAT, 3])] + say(PAID_LINES) + end
    p += [L("broke")] + say(BROKE_LINES) + end
    for k in range(max(len(items) for _, items in PRICES.values())):
        p += [L("short%d" % k)] + say([SHORT_LINES[0], bytes([9, ITEM_PSTAT + k]), SHORT_LINES[1]]) + end
    p += [L("never")] + say(NEVER_LINES) + end
    return asm(at, p)[0]


SERVICE_ID = 252                      # the script id dw.content serves it as (content/content_services.h)
SERVICE_AT = 8                        # its body's offset: u16 first-body offset, one {section, offset} pair, 0xFFFF


def service_script(owner):
    """The script dw.content serves as SERVICE_ID for a `service market_evolution` in talk section `owner`
    (docs/CONTENT.md, "Services"): one section numbered `owner`, service_talk spoken by `owner`."""
    return struct.pack("<4H", SERVICE_AT, owner, SERVICE_AT, 0xFFFF) + service_talk(SERVICE_AT, owner)


def services_inc(deny, roster_detect, roster_word):
    """content/content_services.inc: service_script for owner 0 and the offsets of its speaker bytes (where two
    owners' scripts differ, past the section number at 2), the hand-over's pstats and what the responder sells by."""
    a, b = service_script(0x5A), service_script(0xA5)
    owner_at = [i for i in range(len(a)) if a[i] != b[i] and i != 2]
    assert all(a[i - 1] == 0x1B and (a[i], b[i]) == (0x5A, 0xA5) for i in owner_at), "only 1B speakers follow the owner"
    assert struct.unpack_from("<H", a, 2)[0] == 0x5A and len(a) <= 0x4000
    body = service_script(0)
    rows = ",\n".join("    " + ", ".join("0x%02x" % v for v in body[k:k + 16]) for k in range(0, len(body), 16))
    return ("/* The Black Market's evolution service (content/content_services.cpp). Generated by tools/gen_market.py "
            "from the player's disc:\n * species ids and this port's own script only. */\n"
            "#define SERVICE_PAGE %d           /* names per picker box */\n"
            "#define SERVICE_P_REQ %d          /* request: 1 open, 2 next page, 3 evolve, 4 check the pick; 0 once answered */\n"
            "#define SERVICE_P_RESULT %d       /* open: 0 can buy, 1 an Ultimate, 2 a Sukamon, 3 nothing; check: 0 the pick "
            "may be bought */\n"
            "#define SERVICE_P_STAGE %d        /* the partner's level, 1..4 */\n"
            "#define SERVICE_P_PAGE %d         /* the page's species, SERVICE_PAGE of them, 0xFF an empty entry */\n"
            "#define SERVICE_P_PICK %d         /* the chosen species */\n"
            "#define SERVICE_STOCK_BOUND %d    /* the partner tables' bound with the roster off */\n"
            "#define SERVICE_ROSTER_DETECT %su       /* dw_roster.c's gate (dw_roster_data.inc ROSTER_DETECT_VADDR) ... */\n"
            "#define SERVICE_ROSTER_DETECT_WORD %su  /* ... holds this while the roster is on */\n"
            "static const uint8_t k_service_allow[] = {%s};  /* past the bound, roster off: ran as partners */\n"
            "static const uint8_t k_service_deny[] = {%s};  /* no gains row, missing anims or a move off every EFE list */\n"
            "/* service_script(0): the section number (u16 at 2) and each speaker byte are the owner's */\n"
            "static const uint16_t k_service_owner_at[] = {%s};\n"
            "static const uint8_t k_service_script[] = {\n%s};\n"
            % (PAGE, REQ_PSTAT, RESULT_PSTAT, STAGE_PSTAT, NAME_PSTAT, PICK_PSTAT, STOCK_BOUND, roster_detect, roster_word,
               ", ".join(map(str, ALLOW)), ", ".join(map(str, deny)), ", ".join(map(str, owner_at)), rows))


def boss_talk(rec, at):
    """MetalEtemon's talk section on BMHD4, at offset `at`: his lines, then a fight of him alone, fleeable and predefined
    (gen_factory.talk_section). A flee or a loss never comes back here. A win clears 0xFA and pays his haul once, all or
    nothing, as the glade's (docs/GAME.md 6.2, E.haul_tail): HAUL_ITEMS and HAUL_BITS, refused whole for a full bag, a
    full stack or a full purse, every box in his voice. Only a haul paid sets RECRUIT_TRIGGER, so a refused one leaves
    him to be fought again."""
    head = F.talk_section(ROWS[PROOF], rec, CAST[ROWS[PROOF]], BOSS_LINES)
    assert head.endswith(b"\xfe\x00")
    head = head[:-2]                                 # the win path: 0xFA cleared, then the haul
    return head + E.haul_tail(at + len(head), RECRUIT_TRIGGER, HAUL_ITEMS, HAUL_BITS, EXIT_PAGES, FULL_LINES, STACK_LINES,
                              PURSE_LINES, HAUL_SCRATCH, owner=rec.script_id)


def dg_script(i):
    """Screen i's DG script as the DLL package shipped it: the section table, the arrival section (0xFE: it clears 0xFA, which a fled predefined fight
    leaves set) and a talk section per record. A goon's is its fight (gen_factory.talk_section) and MetalEtemon's on
    BMHD4 his fight and haul (boss_talk); in the back room the goon gives his hint and MetalEtemon sells (service_talk)."""
    row, recs = ROWS[i], CAST[ROWS[i]]
    head = 2 + 4 * (1 + len(recs)) + 2
    table, body = struct.pack("<HH", 0xFE, head), F.ARRIVAL
    for r in recs:
        at = head + len(body)
        table += struct.pack("<HH", r.script_id, at)
        if i == ROOM:
            body += service_talk(at, r.script_id) if r.role == "boss" else E.say(r.script_id, HINT) + b"\xfe\x00"
        elif r.role == "boss":
            body += boss_talk(r, at)
        else:
            body += F.talk_section(row, r, recs, [PLAN[row][r.slot][4]])
    s = struct.pack("<H", head) + table + b"\xff\xff" + body
    assert len(s) <= 0x4000
    return s


def section(i, at):
    """Row i's MAPHEAD section as the DLL package shipped it, at MAPHEAD offset `at` (the folder's [[character]]s make
    the same section, rebased): bind the script, pstat 0xF5 and the music (BGM), load each
    species, place each record (autotalk 0: confirm talks). A record in SHOWN sits, with its species' load, in the IF
    of docs/GAME.md 4.3 on RECRUIT_TRIGGER, which jumps past it (an offset from MAPHEAD's start) unless the trigger
    stands as SHOWN says: on row 250 MetalEtemon until he is recruited; in the back room the goon until then, he after."""
    row, recs = ROWS[i], CAST[ROWS[i]]
    _, pstat, font, _ = BGM[i == ROOM]
    head = bytes([0xFB, 0]) + struct.pack("<HH", SCRIPTS[i], row) + bytes([0x1E, 0, 0xF5, pstat, 0x5D, font])
    plain = [r for r in recs if (row, r.slot) not in SHOWN]
    body = b"".join(bytes([0x46, sp]) for sp in dict.fromkeys(r.species for r in plain))
    body += b"".join(bytes([0x47, r.species, r.slot, 0]) for r in plain)
    for r in recs:
        if (row, r.slot) in SHOWN:
            assert r.species not in {p.species for p in plain}, "a hidden record's species must be its own (its load is skipped)"
            inner = bytes([0x46, r.species, 0x47, r.species, r.slot, 0])
            skip = at + len(head) + len(body) + 12 + len(inner)
            body += (b"\x19\x00" + bytes([0 if SHOWN[row, r.slot] else 1, 0]) + struct.pack("<H", RECRUIT_TRIGGER)
                     + b"\x18\x00" + struct.pack("<H", skip) + b"\x19\x00" + inner)
    return head + body + b"\xfe\x00"


def mh_sections(base):
    """The five row sections back to back from MAPHEAD offset `base` (SECTION_BASE: table entry 256): [(offset, bytes)]
    in ROWS order."""
    out = []
    for i in range(len(ROWS)):
        out.append((base, section(i, base)))
        base += len(out[-1][1])
    return out


# ---- the folder ------------------------------------------------------------------
def key(i):
    return "%s:map/%s" % (PACK_ID, NAMES[i].lower())


def char_name(rec):
    """A record's [[character]] name, what `fight` names: its role and record."""
    return "%s_%d" % (rec.role, rec.slot)


def quote(lines):
    return " ".join('"%s"' % line for line in lines)


def map_toml(i):
    """Screen i's map.toml: the arrivals at the built warps' spawns (so the served slots are the built ones), the exits
    along the line, BMHD1's and BMBR1's entrances, the [save] (the host outside) and the cast by stock key, MetalEtemon
    and the back room's goon on trigger 631 as SHOWN says."""
    w, row, who = SCREENS[i].warps, ROWS[i], TOWN if i == ROOM else HOST
    door, host = SCENES[i]()[1], "stock:map/" + who["file"]
    digimon = stock_names.keys("STOCK_DIGIMON")
    what = ("hideout's entrance vault", "hideout's rack hall", "hideout's loot store", "boss chamber", "back room")[i]
    out = ["# %s, the Black Market's %s (docs/CONTENT.md, \"Maps\")." % (key(i), what),
           "# Generated by tools/gen_market.py: regenerate rather than hand-editing. screen.map and screen.tfs are this",
           "# port's own art and collision (no game data); each record's place, path, stats and talk id are in screen.map,",
           "# who stands there is its [[character]].",
           "format = 1", 'name = "Black Market"', "loading_name = %d" % LOADING[i == ROOM], "time_of_day = false", ""]
    bgm_row, pstat, font, bank = BGM[i == ROOM]
    out += ["# row %d's music; sound bank %d" % (bgm_row, bank), "[music]", "font = %d" % font, "bank = %d" % bank,
            "variant = %d" % pstat, ""]
    arrivals = [("forward", "walking in (on BMHD1 and BMBR1 from the host), facing on"),
                ("resume", "the return spawn on %s, where a save resumes; no door leads here" % who["file"]),
                ("back", "walking back from the screen after, two rows in front of the doorway")][:3 if door else 2]
    for n, (name, why) in enumerate(arrivals):
        out += ["# " + why, "[[arrival]]", 'name = "%s"' % name] + \
               ["%s = %d" % (k, w[t, n]) for t, k in enumerate(("x", "y", "z", "facing"))] + [""]
    out += ["# the bottom edge leads back", "[[exit]]", "slot = 0"]
    out += ['to = "%s"' % host, 'arrival = "%d"' % who["warp"]] if i in (0, ROOM) else ['to = "%s"' % key(i - 1),
                                                                                        'arrival = "back"']
    out += [""]
    if door:
        out += ["# the doorway in the back wall leads on", "[[exit]]", "slot = 2", 'to = "%s"' % key(i + 1),
                'arrival = "forward"', ""]
    if i in (0, ROOM):
        (wall_col, floor_col), rows = who["cells"]
        out += (["# the rock fall on %s's dead end: column %d is stock wall (the wall test runs a radius ahead, so the"
                 % (who["file"], wall_col), "# floor column %d alone would never fire). Coming back the tamer faces west, "
                 "away from it." % floor_col] if i == 0 else
                ["# the door in %s's left wall: column %d is stock wall, %d floor. Coming back the tamer faces east."
                 % (who["file"], wall_col, floor_col)])
        out += ["[[entrance]]", 'host = "%s"' % host, "slot = %d" % who["warp"],
                "cells = [%s]" % ", ".join("[%d, %d]" % (r, c) for r in rows for c in sorted((floor_col, wall_col))),
                "back = " + F.spot(*who["spawn"]), 'to = "forward"', ""]
    out += ["# a card made here names %s: its stock exit %d at the return spawn" % (who["file"], who["save_exit"]),
            "[save]", 'host = "%s"' % host, "exit = %d" % who["save_exit"], "spawn = " + F.spot(*who["spawn"]), ""]
    for r in CAST[row]:
        out += ["# %s, record %d (talk %d)" % (r.role, r.slot, r.script_id), "[[character]]", 'name = "%s"' % char_name(r),
                "record = %d" % r.slot, 'digimon = "stock:digimon/%s"' % digimon[r.species]]
        if (row, r.slot) in SHOWN:
            out.append('when = "%strigger %d"' % ("" if SHOWN[row, r.slot] else "not ", RECRUIT_TRIGGER))
        out.append("")
    if i == ROOM:
        out += ["# the Tech Disk shelf (script.txt: `shop %s` on both talkers' menus), each disk at its own price" % SHELF,
                "[[shop]]", 'name = "%s"' % SHELF, "goods = ["] + \
               ['  { item = "%s" },' % gen_moves.disk_key(k) for k in gen_moves.SHELF] + ["]", ""]
    return "\n".join(out)


def script_txt(i):
    """Screen i's script.txt, the shipped talks (dg_script) in the map script language (docs/CONTENT.md, "Map
    scripts"): a goon pair's fight, MetalEtemon's fight and haul on BMHD4 (the Meteor Disk with it); in the back room
    the goon's hint, then a `Tech Disks` / `Leave` menu, and MetalEtemon's `Evolve` (the service) / `Tech Disks` /
    `Leave` menu, Tech Disks opening the shelf, the `[[shop]]` SHELF (ruling P7). BMHD4 and BMBR1 open with the haul
    disk's catch-up arrival (gen_moves.catchup_arrival)."""
    row, recs, items = ROWS[i], CAST[ROWS[i]], stock_names.keys("STOCK_ITEMS")
    out = ["# %s's script (map script language, docs/CONTENT.md). Generated by tools/gen_market.py." % key(i)] + \
        (gen_moves.catchup_arrival(RECRUIT_TRIGGER, "market") if i in (PROOF, ROOM) else ["section arrival", "end"]) \
        + [""]
    for r in recs:
        out.append("section talk %d" % r.script_id)
        if i == ROOM:                                # the shelf on a menu (P7): the goon's after his hint
            if r.role == "boss":
                out += ["choice " + quote(BOSS_MENU), "case 1", "service market_evolution", "case 2", "shop " + SHELF,
                        "case 3", "endchoice"]
            else:
                out += ["say " + quote(HINT), "choice " + quote(GOON_MENU), "case 1", "shop " + SHELF, "case 2",
                        "endchoice"]
        elif r.role == "boss":                       # a predefined fight of him alone; the haul once, all or nothing
            full = [line if isinstance(line, str) else "Needs {free} free slots." for line in FULL_LINES]
            assert FULL_LINES[1] == E.dialog_text(["Needs "]) + b"\x04" + bytes([HAUL_SCRATCH]) + E.dialog_text([" free slots."])
            out += ["say " + quote(BOSS_LINES), "fight " + char_name(r)] + gen_moves.win_flag(RECRUIT_TRIGGER)
            out += ["text paid " + quote(page) for page in (EXIT_PAGES[0], EXIT_PAGES[1] + (DISK_LINE,))]
            out += ["text full " + quote(full), "text stack " + quote(STACK_LINES), "text purse " + quote(PURSE_LINES),
                    "reward flag %d items %s, %s 1 money %d speaker" % (RECRUIT_TRIGGER, ", ".join(
                        "stock:item/%s %d" % (items[t], n) for t, n in HAUL_ITEMS), DISK, HAUL_BITS)]
        else:                                        # its pair, in record order: the fight's 0xFB..0xFD
            out += ["say " + quote([PLAN[row][r.slot][4]]),
                    "fight " + " ".join(char_name(m) for m in recs if m.role == r.role and m.group == r.group)]
        out += ["end", ""]
    return "\n".join(out)


def folder():
    """{path in FOLDER: bytes}."""
    out = {"pack.toml": "\n".join([
        "# The Black Market, shipped inside the dw.newmaps.market launcher package and loaded as a pack while its",
        "# `market` feature is on (dw_content.cpp). Generated by tools/gen_market.py. No game data: the art is this port's own.",
        "format = 1", 'id = "%s"' % PACK_ID, 'name = "Black Market"', 'version = "1.0.0"',
        'author = "DigimonWorldRecomp"', 'content_system = "1.0"', "load_after = []", "",
        "[[depends]]", 'id = "%s"' % gen_moves.PACK_ID, ""]).encode()}
    for i, name in enumerate(NAMES):
        d = "maps/%s/" % name.lower()
        out.update({d + "map.toml": map_toml(i).encode(), d + "screen.map": built(i)["map"],
                    d + "screen.tfs": built(i)["tfs"], d + "script.txt": script_txt(i).encode()})
    return out


# ---- what he sells ------------------------------------------------------------
GAINS_TABLE = 0x8012B2D0              # EVOLUTION_STATS_GAINS, 66 rows of 14 B on stock, .targetDigimon at +12
EVO_PATHS = 0x8012B66C                # EVOLUTION_PATHS, 62 rows of 11 B read [type - 1], .to[6] at +5


def can_run(disc, rec=lambda t: t, top=N_SPECIES):
    """{t: (level, ok)} for every species of a level 1-5, read through its record rec(t): ok unless its MMD lacks an
    anim (missing_anims) or a move slot is on none of its move's EFE species lists (Disc.efe_lists also returns junk
    lists, for moves 36, 51 and 52 among others, so "on every list" would refuse stock partners such as Seadramon and
    Sukamon). The roster's MOVE_FIXES applied, as the roster (and roster-15) writes them."""
    import gen_roster_mod as R
    efe = functools.lru_cache(None)(disc.efe_lists)
    out = {}
    for t in range(1, top):
        sp = disc.species_row(rec(t))
        if sp["level"] not in (1, 2, 3, 4, 5):
            continue
        moves, ot = list(sp["moves"]), disc.original_type(rec(t))
        if t in R.MOVE_FIXES:
            slot, old, new = R.MOVE_FIXES[t]
            assert moves[slot] == old
            moves[slot] = new
        out[t] = (sp["level"], not sp["missing_anims"] and all(m == 0xFF or any(ot in l for l in efe(m)) for m in moves))
    return out


def partner_lists(disc):
    """What the service sells, from the disc: (deny, {"stock": {level: [ids]}, "roster": {...}}). The deny list holds
    every species of a level 1-5 the game cannot run as a partner in any setup, the roster generator's partner checks:
    can_run, or no gains row (stock's 66 rows, the roster's species and 114). The roster's view is its own: 114 is
    115's record. A list is the species of that level in id order, below the setup's bound (STOCK_BOUND plus ALLOW
    with the roster off, every id with it on), not denied."""
    import gen_roster_mod as R
    roster = {sp["type"] for sp in R.NEW_SPECIES} | {114}
    rows = {t for t in range(66) if struct.unpack("<h", disc.ex(GAINS_TABLE + 14 * t + 12, 2))[0] == t} | roster
    run = can_run(disc, lambda t: 115 if t == 114 else t)
    level = {t: lv for t, (lv, _) in run.items()}
    deny = [t for t, (_, ok) in run.items() if not ok or t not in rows]
    assert not roster & set(deny), "roster species denied: %s" % sorted(roster & set(deny))
    from scan_trigger_ids import scan
    for n in ("DG.SCN", "MAPHEAD.SCN"):           # RECRUIT_TRIGGER is free: no stock script reads or sets it
        refs, _, _, errs = scan(disc.read(n), n)[:4]
        assert not errs and RECRUIT_TRIGGER not in {r.tid for r in refs}, \
            "stock %s uses RECRUIT_TRIGGER %d, or its decode stopped: %s" % (n, RECRUIT_TRIGGER, errs[:3])
    on = {"stock": lambda t: t < STOCK_BOUND or t in ALLOW, "roster": lambda t: True}
    lists = {k: {lv: [t for t in sorted(level) if level[t] == lv and ok(t) and t not in deny] for lv in range(1, 6)}
             for k, ok in on.items()}
    assert all(t >= STOCK_BOUND and level.get(t) == 5 for t in ALLOW), "ALLOW holds stock-unbounded Ultimates only"
    for s in [t for t in level if t < 63 and level[t] < 5]:   # what stock natural evolution reaches is sold, either way
        for t in struct.unpack("<6b", disc.ex(EVO_PATHS + (s - 1) * 11 + 5, 6)):
            assert t < 0 or all(t in lists[k][level[t]] for k in lists), "natural target %d is not sold" % t
    return deny, lists


# ---- the Digimon World 1.5 image (gen_content_core reads it for the toggle's conversion) ------
DW15_BIN = os.path.normpath(os.path.join(ROOT, "..", "dw15-release", "patched", "digimon_world_1_5_test1.bin"))


class Disc15(Disc):
    """The 1.5 image through dw_tables.Disc: guest RAM after 1.5's entry stub (docs/INTERNALS.md 4.4) and the tables it
    moved: DIGIMON_DATA, the MMD names, ORIGINAL_TYPES and its bound."""
    species_at, files_at, ot_at, ot_max = 0x801F4300, 0x80120FD4, 0x801225A0, 0x17F
    efe_max = 0x17F                   # 1.5's EFE scripts list its own types, up to its 384

    def __init__(self, path):
        super().__init__(path)
        self.ram = Exe(self.exe, RELOCATED)
        k = 0                         # files no ISO directory names (1.5's own lines' MMDs, past the stock end): from
        while struct.unpack("<2I", self.ex(0x801F1000 + 12 * k, 8)) != (0, 0):   # its file table (INTERNALS 4.4)
            lba, size, name = struct.unpack("<3I", self.ex(0x801F1000 + 12 * k, 12))
            self.files.setdefault(self.ex(name, 40).split(b"\0")[0].decode("ascii").split("\\")[-1], (lba, size))
            k += 1

    def ex(self, addr, n):
        return self.ram.at(addr, n)


# ---- package -----------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=os.path.join(ROOT, "disc", "Digimon World (USA).bin"))
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--check", action="store_true", help="build in memory and compare with the committed package")
    ap.add_argument("--print-lists", action="store_true", help="print what he sells per setup and level, and exit")
    a = ap.parse_args()

    f = open(a.bin, "rb")
    listing = []
    rr = parse_record(sector(f, 16)[156:190])
    walk(f, rr["lba"], rr["size"], "", listing)
    files = {os.path.basename(n): (lba, size) for n, lba, size in listing}
    rd = lambda n: read_extent(f, *files[n])
    exe = rd("SLUS_010.32")
    ram = lambda addr: addr - struct.unpack_from("<I", exe, 0x18)[0] + 0x800      # PS-X EXE: text at 0x800
    cstr = lambda addr: exe[ram(addr):exe.index(b"\0", ram(addr))].decode("ascii")

    roster_inc = open(os.path.join(ROOT, "dw_roster_data.inc")).read()   # its gate goes to content_services.inc
    detect = re.search(r"#define ROSTER_DETECT_VADDR (0x[0-9A-F]+)u", roster_inc)
    word = re.search(r"#define ROSTER_DETECT_WORD (0x[0-9A-F]+)u", roster_inc)
    assert detect and word, "dw_roster_data.inc names its gate (ROSTER_DETECT_VADDR, ROSTER_DETECT_WORD)"
    mh = rd("MAPHEAD.SCN")
    ptr, p = {}, 2
    while struct.unpack_from("<H", mh, p)[0] != 0xFFFF:
        ptr[struct.unpack_from("<H", mh, p)[0]] = p
        p += 4
    # music, sound bank and arrival card: each one value, read from the stock rows they come from
    from dis_script import disassemble
    for row, pstat, font, bank in BGM:
        ops = disassemble(mh, struct.unpack_from("<H", mh, ptr[row] + 2)[0])
        want = ["SET_PSTAT 245 %d" % pstat, "SET_BGM %d" % font]
        assert [l.split(" ", 1)[1] for l in ops if " SET_BGM " in l or " SET_PSTAT 245 " in l] == want, \
            "row %d's section must set pstat 0xF5 and the music once each: %s" % (row, want)
        assert exe[ram(F.MAP_ENTRIES + row * 16) + 12] & 0x1F == bank, "row %d's sound bank is not %d" % (row, bank)
    for who, name in zip((HOST, TOWN), LOADING):
        assert exe[ram(F.MAP_ENTRIES + who["row"] * 16) + 15] == name, "%s's loadingName moved" % who["file"]
    dg = rd("DG.SCN")
    entries = struct.unpack_from("<512I", dg)
    # the cast: species that can fight, moves they can use (every check of check_cast); the heap of what loads at once,
    # each side of the recruit apart (dw.content's load-time check weighs it the same way): the factory's budget, or
    # for row 250 before it Task 1's rung, run in game
    disc = Disc(a.bin)
    deny, lists = partner_lists(disc)
    assert max(t for by in lists.values() for ids in by.values() for t in ids) < PICK_TOP, "a species past PICK_TOP is sold"
    if a.print_lists:
        for setup, by_level in lists.items():
            for lv, ids in by_level.items():
                print("%s level %d (%d, %d pages): %s" % (setup, lv, len(ids), -(-len(ids) // PAGE), ids))
        print("deny: %s" % deny)
        return 0
    F.check_cast(disc, CAST, budget=None)
    heaps = {}
    for row in ROWS:
        for recruited in (False, True):
            on = [r for r in CAST[row] if SHOWN.get((row, r.slot), recruited) == recruited]
            heaps[row, recruited] = F.heap_estimate(row, disc, on)
            assert heaps[row, recruited] <= (PROOF_HEAP if (row, recruited) == (ROWS[PROOF], False) else F.HEAP_BUDGET), \
                "row %d%s: heap estimate %d B" % (row, " recruited" if recruited else "", heaps[row, recruited])
    print("heap estimates (budget %d B, row 250 %d B): %s" % (F.HEAP_BUDGET, PROOF_HEAP, ", ".join(
        "%d%s %d" % (row, "+" if rec else "", h) for (row, rec), h in heaps.items())))
    # the prices' and the haul's items, by their names in the disc's item table (ids ship, names do not)
    names = [cstr(F.ITEM_PARA + 32 * k) for k in range(128)]
    for item, name in ITEM_NAMES:
        assert names.index(name) == item, "%s is item %d, not %d" % (name, names.index(name), item)
    assert names[23:29] == [n for _, n in F.REWARD_NAMES[1:]], "items 23-28 are not the six stat chips: %s" % names[23:29]
    # a flee from BMHD1 lands on GCAN07, whose arrival leaves pstat 0xFA set: dw.content's stale-0xFA clear clears it
    # there once no script runs, which stays right while GCAN07's own script never writes 0xFA
    host_script = struct.unpack_from("<H", mh, struct.unpack_from("<H", mh, ptr[HOST["row"]] + 2)[0] + 2)[0]
    assert b"\x1e\x00\xfa" not in dg[entries[host_script]:entries[host_script + 1]], "GCAN07's script writes pstat 0xFA"
    h = hashlib.sha256()
    f.seek(0)
    for block in iter(lambda: f.read(1 << 22), b""):
        h.update(block)
    disc_sha = h.hexdigest()
    gm = tomllib.load(open(os.path.join(ROOT, "mods", "preloaded", "packages", "dw.newmaps", "1.0.0", "manifest.toml"), "rb"))
    assert disc_sha == gm["target"][0]["disc_sha256"], "the disc differs from the glade's"

    def door(who, what):
        """The host's new way: a free warp slot, a stock spawn for saves, a wall-then-floor strip, floor to land on away
        from the strip, out of every stock record's reach (the folder's [[entrance]] adds the slot and the cells)."""
        hd = rd(who["file"] + ".MAP")
        assert cstr(F.MAP_ENTRIES + who["row"] * 16) == who["file"]
        hent, hcol = struct.unpack_from("<2i", hd, 4 * (struct.unpack_from("<i", hd)[0] // 4 - 2))
        hw = lambda t, slot: struct.unpack_from("<h", hd, hent + 2 * (10 * t + slot))[0]
        assert [hw(t, who["warp"]) for t in range(6)] == [0, 0, 0, 0, -1, -1], "%s: the warp slot must be free" % what
        s = who["save_exit"]                         # a real stock exit; an interior's leave by script, with no target
        assert (who.get("interior") or hw(4, s) >= 0) and (hw(0, s), hw(2, s)) != (0, 0), \
            "%s: the exit a save names must be a stock one" % what
        (wall, floor), rows = who["cells"]
        side = floor - wall                          # +1: the floor is east of the wall, -1: west
        assert abs(side) == 1, "%s: the strip's two columns must be adjacent" % what
        for r in rows:
            assert (hd[hcol + r * 100 + wall], hd[hcol + r * 100 + floor]) == (0x80, 0), "%s row %d: wall then floor" % (what, r)
        hx, _, hz, hrot = who["spawn"]
        here = [(hx, hz), F.partner_at(hx, hz, hrot)]
        for (x, z), off in zip(here, (3, 1)):        # the spawn 2 cells clear of the strip, the partner beside it
            tz, tx = F.cell(x, z)
            assert hd[hcol + tz * 100 + tx] == 0 and (tx - floor) * side >= off, \
                "%s: the return spawn and the partner's spot must be floor, off the strip" % what
        n, q = struct.unpack_from("<h", hd, hent + 120)[0], hent + 122
        for _ in range(n):                           # every stock record, home and walk waypoints, out of contact
            w = struct.unpack_from("<42h", hd, q)
            stops = [struct.unpack_from("<3h", hd, q + 84 + 6 * k) for k in range(w[33])]
            at = [(w[2], w[4])] + [(x, z) for k, (x, _, z) in enumerate(stops) if k < 8 and w[34 + k] in (1, 2)]
            reach = disc.species(w[0])["radius"] + 100 + CONTACT_MARGIN
            for x, z in at:
                for px, pz in here:
                    assert np.hypot(x - px, z - pz) > reach, "%s: the %d at (%d, %d) can touch the return spawn" \
                        % (what, w[0], x, z)
            q += 84 + 6 * w[33]
    door(HOST, "entrance")
    door(TOWN, "back-room door")

    # the package: the manifest and the folder
    pkg = os.path.join(ROOT, "mods", "preloaded", "packages", PACKAGE, "1.0.0")
    files_out = folder()
    out = ["# The Black Market. Generated by tools/gen_market.py: regenerate rather than hand-editing. %s/ is the map" % FOLDER,
           "# folder %s (this port's own maps and art, no game data); regenerating means updating MOD_PAYLOADS in" % PACK_ID,
           "# tools/verify_setup_package.py. Isolated keeps savestates from crossing into a plan without the map; memory",
           "# cards stay shared, because a card made on the map names its host (the folder's [save]).",
           "format_version = 14", 'id = "%s"' % PACKAGE, 'version = "1.0.0"', 'name = "New Maps: Black Market"',
           'author = "DigimonWorldRecomp"',
           'description = "MetalEtemon\'s hideout and his File City back room, built from this port\'s own art and '
           'collision. No game data is in this package."',
           'resolver = "declarative"', 'save_compatibility = "isolated"', "",
           "[[target]]", 'game_id = "SLUS-01032"', 'disc_sha256 = "%s"' % disc_sha, "",
           "[[feature]]", 'id = "%s"' % FEATURE, 'name = "Black Market"',
           'description = "MetalEtemon\'s hideout and his back room, where he sells your partner a forced evolution to any '
           'Digimon of the next stage, for bits and items, and keeps a shelf of Tech Disks that teach this port\'s own '
           'moves. Find the hideout at the dead end of Great Canyon\'s bottom area, past the heap of cut stone blocks at the foot of the '
           'cliff; the back room is through the door in the Secret Item Shop\'s left wall (the shop opens once Numemon, '
           'Devimon, Mamemon or Mojyamon lives in File City). Needs the '
           'exact disc image listed in DISC.md."',
           'group = "New maps"', "default_enabled = false", "",
           "# dw.moves, the port's own moves, loads while this map is on (Phase C ruling P2, docs/INTERNALS.md 3.6).",
           "[[requirement]]", 'feature = "%s"' % FEATURE, 'package = "%s"' % gen_moves.PACKAGE,
           'requires_feature = "%s"' % gen_moves.FEATURE, "",
           "# dw_content.cpp loads this folder as one more pack while the feature is on (docs/CONTENT.md, \"Maps\").",
           "[[resource]]", 'feature = "%s"' % FEATURE, 'id = "pack"', 'label = "Black Market map folder"',
           'format = "directory"', 'default = "%s"' % FOLDER, 'identity = "contents"', "hidden = true",
           "required = true", ""]
    manifest = "\n".join(out)
    paths = {os.path.join(pkg, "manifest.toml"): manifest,
             os.path.join(ROOT, "content", "content_services.inc"): services_inc(deny, detect.group(1), word.group(1))}
    old = {p: open(p, encoding="utf-8").read().replace("\r\n", "\n") if os.path.exists(p) else "" for p in paths}
    fdir = os.path.join(pkg, FOLDER)
    if a.check:
        bad = [FOLDER + "/" + n for n, blob in files_out.items() if not os.path.exists(os.path.join(fdir, n))
               or open(os.path.join(fdir, n), "rb").read() != blob]
        bad += [os.path.basename(p) for p, text in paths.items() if old[p].rstrip() != text.rstrip()]
        if os.path.exists(os.path.join(pkg, "assets")):
            bad.append("assets/ (the DLL package's files, no longer written)")
        if bad:
            print("DIFFERS: %s" % ", ".join(bad))
            return 1
        print("market package, its folder and content_services.inc identical to the committed ones")
        return 0
    shutil.rmtree(os.path.join(pkg, "assets"), ignore_errors=True)    # the DLL package's overlay files
    for name, blob in files_out.items():
        os.makedirs(os.path.dirname(os.path.join(fdir, name)), exist_ok=True)
        open(os.path.join(fdir, name), "wb").write(blob)
    for p, text in paths.items():
        with open(p, "w", newline="\n") as fh:
            fh.write(text)
    # the test's spec: the service's and the haul's numbers, the hosts and the five screens
    out_dir = os.path.join(a.build, "newmap", "market")
    os.makedirs(out_dir, exist_ok=True)
    camera = dict(vp=F.VP.tolist(), vr=F.VR.tolist(), h=F.H_PROJ, gw=F.GRID[0], gh=F.GRID[1])
    host = lambda who: dict(row=who["row"], exit=who["warp"], spawn=list(who["spawn"][:3]), save_exit=who["save_exit"],
                            file=who["file"], strip=list(E.cell_centre(who["cells"][0][1], who["cells"][1][len(who["cells"][1]) // 2])))
    rec = lambda row, r: dict(species=r.species, slot=r.slot, script=r.script_id, role=r.role, group=r.group,
                              at=[r.xyz[0], r.xyz[2]], hp=r.words[11], bits=r.words[19], record=list(r.words),
                              when=[RECRUIT_TRIGGER, SHOWN[row, r.slot]] if (row, r.slot) in SHOWN else None)
    spec = dict(heap_estimate=heaps[ROWS[PROOF], False], page=PAGE, req_pstat=REQ_PSTAT, name_pstat=NAME_PSTAT, pick_pstat=PICK_PSTAT, camera=camera,
                lists=lists, deny=deny, prices={st: [bits, [list(x) for x in items]] for st, (bits, items) in PRICES.items()},
                lines=dict(deal=DEAL, more=MORE, do_it=DO_IT, ult=REFUSE_ULT[0], suka=REFUSE_SUKA[0], paid=PAID_LINES[0],
                           busy=BUSY_LINES[0], none=REFUSE_NONE[0],
                           broke=BROKE_LINES[0], short=SHORT_LINES[0], never=NEVER_LINES[0], head=PRICE_HEAD),
                spawn=list(F.SPAWN0), cast=[rec(ROWS[PROOF], r) for r in CAST[ROWS[PROOF]]],
                haul=dict(trigger=RECRUIT_TRIGGER, items=[list(x) for x in HAUL_ITEMS], bits=HAUL_BITS, exit=EXIT_PAGES[0][0]),
                menu=dict(goon=list(GOON_MENU), boss=list(BOSS_MENU)),
                host=host(HOST), town=host(TOWN), screens=[])
    for i, name in enumerate(NAMES):
        b, d = built(i), os.path.join(out_dir, name.lower())
        os.makedirs(d, exist_ok=True)
        Image.fromarray(F.pal(b["day"])[b["idx"]]).save(os.path.join(d, "backdrop_day.png"))
        Image.fromarray(F.overlay(b["scr"], b["grid"], F.pal(b["day"])[b["idx"]])).save(os.path.join(d, "collision_overlay.png"))
        w = b["scr"].warps
        spec["screens"].append(dict(
            key=key(i), name=name, spawn=[[int(v) for v in w[:3, k]] if w[4, k] >= 0 else None for k in range(3)],
            strip_back=strip_targets(i)[110], strip_fwd=strip_targets(i).get(112),
            walk=[deep_floor(b["grid"], t) for t in SCENES[i]()[2]], camera=camera,
            backdrop=os.path.join(d, "backdrop_day.png"), cast=[rec(ROWS[i], r) for r in CAST[ROWS[i]]],
            **({"fg": dict(count=len(b["rects"]))} if b["rects"] else {})))
        print("%s: %s, walkable cells %d, strips %s, colours %d, foreground sprites %d (%d pages), MAP %d B, TFS %d B" % (
            name, "flat guide" if b["iou"] is None else "painted, ground IoU %.3f, trace %.1f%% (lit %.1f%%)" % (
                b["iou"], 100 * b["share"], 100 * b["lit"]),
            (b["grid"] == 0).sum(), {v: int((b["grid"] == v).sum()) for v in b["scr"].strips},
            len(np.unique(b["idx"])), len(b["rects"]), b["n8"], len(b["map"]), len(b["tfs"])))
    with open(os.path.join(out_dir, "spec.json"), "w") as fh:
        json.dump(spec, fh, indent=1)
    print("wrote %s, content/content_services.inc and %s"
          % (pkg, os.path.join(out_dir, "spec.json")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
