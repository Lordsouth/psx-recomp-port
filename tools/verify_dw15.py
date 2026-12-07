#!/usr/bin/env python3
"""Digimon World 1.5's Digimon as an ordinary content pack, in the running game (Part 3, the 1.5 converter:
docs/superpowers/specs/2026-11-26-dw15-converter-design.md). Every 1.5-derived file is built at run time from the
developer's own 1.5 image into a per-run temp folder, copied into <build>/mods/packs for the run and removed after.

  thin_slice  tools/dw15_scratch.py's pack (one own-model 1.5 species, type 207, and its bare twin without a skeleton)
              beside packs/dw.test. Bound and made the partner by a real evolution:
              - the slot's skeleton pointer is its bone row, which holds the pairs; DIGIMON_DATA +20 is the bone count;
                getOriginalType's arena row is effect_type's stock answer; the partner buffer holds model.mmd;
              - it draws, as state: each bone's PARTNER_POSITION_DATA object is the partner TMD's object table + 28 x
                its object (NULL for -1), every link cleared before the evolution; the bare twin, forced in the same
                boot, links none;
              - a screenshot of each (the Tamer walked aside the same way) differs inside the partner's projected screen box by more
                than the measured minimum, the twin against itself a moment later being the noise control;
              - it hits: in the battle room a regular move's animation plays and the enemy's HP falls while it plays,
                and getOriginalType answers its value (verify_content.land_moves).
              If it does not draw, the evidence (bone row, bone count, position data, the tester's in the same boot, the
              TMD header, the first thing initializeDigimonObject needs that differs) is in thin_slice/evidence.json.

  The launcher toggle dw.dw15digimon/dw15-digimon (its media preparer builds the pack into <build>/mods/generated/dw15
  at Play; dw.content loads it beside mods/packs). Each mode writes <build>/mods/state.toml and restores it, and
  removes mods/generated and mods/packs, in a finally. A mode launches several games, each on the next port up from
  --port.
  toggle      off with a junk generated folder: mod_plan equals a run's with no mods/generated and a run's with
              dw.dw15digimon out of mods/bundled (so the plan has no dw.dw15digimon entry), the report names no dw15,
              verify_content parity's checks pass; on: the pack is built during preparation, the report lists dw15
              with 42 Digimon at activation, mod_plan differs, the report's generated folder hash is
              folder_content_sha256's and the arena hash covers it; off again (an explicit enabled = false): the first
              mod_plan.
  stale       a byte changed in one model.mmd and a stray file: the next launch rebuilds it to the clean bytes.
  convert_fault  DW15_CONVERT_FAULT=166798 (the 1.5 reader fails at that sector): with no pack the commit fails naming
              the sector and no folder is left; with a good pack stamped stale (converter_version = 0) the pack is
              byte-identical after the failure.
  dup_id      a player pack mods/packs/mine with id dw15 and the toggle on: both are refused, naming mine and
              generated/dw15; the game plays.
  retired     a returning 1.5 player: the owner's real state.toml (enabling the retired dw.1_5/dw15) and a 1.5 card,
              no marker: start 1 keeps dw.1_5 dormant, turns the toggle on with the message and writes
              mods/dw15-retired.txt; start 2 builds the pack and converts the save. The toggle off with the marker
              stays off; a state without dw.1_5 writes nothing; dw.1_5 with the toggle already on gets only the marker.
  stale_package  an update extracted over an old install left dw.1_5 behind: the old package (git c367b23) in
              <build>/mods/bundled, the owner's real state.toml: dw.1_5 stays out of the catalog (its selection kept,
              inactive; mod_plan as without the folder), dw.content runs the migration (message, marker, toggle on).

  fresh       a synthetic pack dw.freshtest (stock keys only, written to a temp folder): fresh1, a Fresh into Koromon,
              and fresh2, a Fresh into its own In-Training train2, then Koromon; and dw.aheadtest, whose keys sort
              first, with ahead, whose from names both. Each Fresh is bound and made the partner; before the hour the
              Evolution Guide lists its own into, its stock row, then ahead, and shows the target (train2 unbound),
              binding nothing; at the Fresh hour (evoTimer 6) the game's own decision picks the first own into (1.5's
              0x801F9940 rule; another pack's from never redirects it), train2 bound at that moment with
              refs 1; the scene plays to its end and evoTimer is 0. Then Botamon, a stock Fresh: its guide lists only
              Koromon, not the pack's frombota whose from names Botamon (the stock pair always wins).

  The converted pack in the game, toggle on (Task 11). Every expectation is read here from the 1.5 image
  (dw15_species), independently of the converter; species are picked by rule, never by name.
  smoke42     ONE boot: all 42 dw15: keys bound through content slot bind. Right after the bind, each one's
              DIGIMON_DATA row equals 1.5's for every field the converter writes (special packed, the finisher by the
              interim rule), its bone row and count are its skeleton's (a stock model's lender's), getOriginalType's
              arena row is effect_type's stock answer. Then each in turn is forced as the partner: its model is resident
              (the pack's model.mmd, or the stock model's file), each bone links as the TMD's object table + 28 x object
              (Task 2's draw assertion), no content.serve.failed, the game is alive.
  evolve_15   the first converted species whose into is one stock Digimon evolves into it by the native chooser at
              its level's hour (no converted Rookie has an edge into a stock Champion: the 1.5 side's stock edges are
              Champion to Ultimate), the scene plays and the stock model is resident; the first converted Fresh whose
              first into is converted evolves into it at hour 6, bound then; saved, relaunched and Continued, the
              partner is that converted In-Training again.
  levels_fight  one converted species of each level 1-5 (an own model with an interim finisher first) fights in the
              battle room: a regular move lands (verify_content.land_moves) and getOriginalType answers; its finisher
              plays, and its damage events are recorded in levels_fight/finishers.json (a Phase B input), not judged.
  move47      animation 47 (tech 45, Counter), the only move equipped, on the stock Andromon then the converted
              Angewomon: as a command (currentCommand 8, 15 s) neither casts (BTL_isMoveUsable refuses 0x2D); against
              enemies cut to a melee tech, the partner standing at speed 999, each counters within 60 s.

  --roster turns the Expanded Roster on for every mode, as verify_content's --roster does (its Run adds ROSTER_STATE).

  The modes live in dw15_verify_slice.py (thin_slice), dw15_verify_toggle.py (toggle, stale, convert_fault, dup_id,
  retired, stale_package), dw15_verify_fresh.py (fresh) and dw15_verify_converted.py (smoke42, evolve_15,
  levels_fight, move47); their shared helpers are dw15_verify_common.py's. This file is the CLI.

  py -3.12 tools/verify_dw15.py thin_slice --build <abs build-debug> --seed <card dir> --port 12000
"""
import argparse
import hashlib
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dw15_scratch                                                                          # noqa: E402
from dw15_verify_common import ROOT                                                          # noqa: E402
from dw15_verify_converted import evolve_15, levels_fight, move47, smoke42                           # noqa: E402
from dw15_verify_fresh import fresh                                                          # noqa: E402
from dw15_verify_slice import thin_slice                                                     # noqa: E402
from dw15_verify_toggle import convert_fault, dup_id, retired, stale, stale_package, toggle  # noqa: E402


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("thin_slice", "toggle", "stale", "convert_fault", "dup_id",
                                     "retired", "stale_package", "fresh", "smoke42", "evolve_15", "levels_fight",
                                     "move47"))
    ap.add_argument("--port", type=int, default=12000)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--dw15", default=dw15_scratch.DW15_BIN)
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster on in every launch (verify_content.Run)")
    a = ap.parse_args()
    states = [os.path.join(a.build, "mods", "state.toml")]
    keep = {s: open(s, "rb").read() for s in states if os.path.exists(s)}
    absent = [s for s in states if s not in keep]
    try:
        return {"thin_slice": thin_slice, "toggle": toggle, "stale": stale, "convert_fault": convert_fault,
                "dup_id": dup_id, "retired": retired, "stale_package": stale_package, "fresh": fresh,
                "smoke42": smoke42, "evolve_15": evolve_15, "levels_fight": levels_fight, "move47": move47}[a.mode](a)
    finally:
        for s, b in keep.items():
            open(s, "wb").write(b)
        for s in absent:                     # a launch writes one where there was none: remove it again
            if os.path.exists(s):
                os.remove(s)
                print("removed %s (there was none)" % s, flush=True)
        if a.mode != "thin_slice":
            for d in ("generated",):            # packs: each mode's install_packs cleanup removes only its own
                shutil.rmtree(os.path.join(a.build, "mods", d), ignore_errors=True)
            print("state.toml md5 after restore: %s" % ", ".join(
                "%s %s (%s)" % (s, md5(s), "as before" if md5(s) == hashlib.md5(b).hexdigest() else "CHANGED")
                for s, b in keep.items()), flush=True)
        shutil.rmtree(os.path.join(HERE, "__pycache__"), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
