# Part 9 Phase A: a move exists and fights (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a pack move (`moves/<name>/move.toml`), taught by a test-build verb, is equipped on the Tech screen's page 2
and cast in field battles and tournaments, by a stock-model Digimon (through an aliased animation) and by a pack
Digimon that lists it in its own `moves`. It survives a save, a load and a load without its pack. With no move packs,
every game path is stock.

**Architecture:**
- Each fight lends each equipped pack move a regular technique number L (0x00-0x39, minus the special ones and every
  number any fighter has equipped). The port writes the move's row and name into `MOVE_DATA[L]` / `MOVE_NAMES[L]`,
  writes L into a free slot k of the species' arena row, points the equipped slot at `0x2E + k`, repoints the
  fighter's `animPtr` at an arena copy of its table whose entry `0x2E + k` is the animation the move names, and serves
  the move's effect for 0x100 + L.
- Everything is restored at every fight exit, before the finisher restore. The hooks are the finisher lend's
  (`content/content_finisher.cpp`), extended rather than duplicated.
- At rest, an equipped pack move's slot holds 0xFF. The arena and the content record keep it by key.

**Tech Stack:** C/C++ game plugin (CMake + clang toolchain), Python 3 generators and game-run tools, TOML.

**Spec:** `docs/superpowers/specs/2026-12-09-moves-from-files-design.md` (Phase A only; Phases B and C are not in this
plan). The spike behind the alias is GAME.md 7.11, "A move list slot past the model's table, run". Its throwaway
script is not in the repo; Task 4's modes replace it.

## Global Constraints

- Move key `<pack>:move/<name>`, folder `moves/<name>/move.toml`, format 1. Stock moves keep `stock:move/<name>` (ids 0x00-0x39 on page 1).
- `move.toml` fields and ranges are exactly the spec's Section 1 table. `[numbers]` is `[finisher.numbers]` without `multiplier`, and `range` is 1-3. `learn` is accepted and stored in Phase A but does nothing until Phase B: the loader warns `learn: battle learning comes with Part 9 Phase B` when any value is above 0.
- The learner rule (spec Section 1) decides who can equip a move. `learners` narrows it.
- Lend pool: 0x00-0x39 minus `{0x15, 0x1E, 0x22, 0x29, 0x2A, 0x2D, 0x2C, 0x30, 0x37, 0x39}`, minus every technique any fighter has equipped (`entityGetTechFromAnim` of its four `stats.base.moves`). The lowest free number is taken in fighter order, then slot order. One move shared by fighters of one species gets one number.
- Slot k: the species' arena row's lowest 0xFF slot. With none, the last slot whose technique no fighter of that species has equipped is borrowed, and its byte is restored.
- Restore order at every exit: moves first, then finishers (`finisher_byte` stops at the first 0xFF).
- A failed lend (no number, no slot, an unreadable effect) leaves that slot empty for the fight: `ERROR` in the log, counter `content.move.lend_failed`. Never a crash.
- At rest, the equipped pack move's `stats.base.moves[slot]` = 0xFF. A `MOVE_EQUIP` entry records {move index, species}. It counts only while the partner is that species and that slot's byte is 0xFF (spec Ruling M8), so every stock writer of the slots voids it with no hook. The three slots are one budget across both pages.
- Card copy: when every slot 0-2 would be 0xFF because pack moves fill them, slot 0 gets the partner's first learned regular stock move in its row (spec Ruling M9). The record's line puts the pack move back over it at load.
- Record line `moves_equipped = ["<slot 0-2> <pack> <name>"]`. A record holding it is the next record format (one above the newest today: read `CONTENT_RECORD_FORMAT`). Loaded without the move: the slot is empty and the line is carried. Loaded with a partner that cannot learn the move: the line is dropped and the move stays learned.
- Arena: `CONTENT_ARENA_SIZE` stays 0x28000. The new blocks go in `gen_content_core.py`'s `LOW` group after `EVO_PATHS_STOCK`. There is 0xD30 B of padding there below `DIGIMON_DATA`'s 0x8000, so no existing block moves. If they do not fit, stop and report.
- Battle Mode registrations: in Phase A, a registration made with a pack move equipped has that slot empty. CONTENT.md says so until Phase B.
- Game runs are silent (`Game.launch`). Never launch the game by hand. One game test chain at a time. Tests restore `mods/state.toml`; `build-debug/mods/state.toml` md5 `9601ce2354f425a964a51923eb474673` holds after every run (restore from `build-p2-base/mods/state.toml`). Never delete `build-*/mods/packs`.
- Build: `export PATH="/c/Users/boura/AppData/Local/retcomm/toolchains/cmake-clang-v1/v1.0.14/bin:$PATH" && cmake --build build-debug`. Python: `C:/Users/boura/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/Scripts/python.exe`, always with an absolute `--build`. Seed: `C:/Users/boura/hdb-world`.
- Add files by explicit path, never `git add docs`, `-A` or `.`. Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Branch `feat/part9-moves`. Local only: no push, no merge.
- THE INVARIANT (INTERNALS 3.6): no guarded patch inside an overridden function except declining or call-original wraps with an `ALLOW` entry in `tools/check_mod_collisions.py`. Manifests change only through their generators. Game knowledge goes into `docs/GAME.md` with proof tags. No game data in the repo: test packs name stock effects by key, and any `.efe` a test needs is built at run time from the user's disc into a temp folder.
- A new source file goes into `CMakeLists.txt` and DEVELOPING.md's `--project-file` list (`tools/verify_setup_package.py` checks it).
- Historical files stay untouched: `docs/superpowers/**` (except this plan), `docs/investigations/**`, released `CHANGELOG.md` entries.

## Review Focus

1. **Partner and enemy of the same species** (Agumon against a wild Agumon), the partner with a pack move equipped. One L for the species row. Only the partner's `animPtr` is repointed. The enemy's casts and animations are its stock ones (Task 4 `same_species`).
2. **A savestate taken mid-fight, loaded in a session with no move packs.** The fight plays on with the lent rows. At its exit the restore puts every row, name, slot byte and `animPtr` back from the disc and the arena records, without the registry (Task 4 `savestate_nopack`).
3. **Fleeing and losing.** Each exit path restores exactly as a win does (Task 4 `exits`).
4. **Three pack moves equipped, plus a `[finisher]` table on the same Digimon.** Four lends in one fight, finisher L from 0x3A+, regular L's distinct, both restores clean (Task 4 `full_kit`).
5. **A species whose row has no free slot** (Digitamamon). The borrowed slot's technique comes back after the fight, and the partner still casts its stock moves normally in the next fight (Task 4 `full_row`).

---

### Task 1: Stock effect lists and the arena blocks

**Files:**
- Modify `content/content_stock.h`, `content/content_stock.cpp`, `content/content_disc.cpp` (read `EFEDAT.EFE` from the disc), `content/content_check.cpp` (subcommand `efe-lists`), `tools/gen_content_core.py` (three `LOW` blocks).
- Regenerate `content/dw_content_layout.inc` and `mods/preloaded/packages/dw.core/1.0.0/manifest.toml`.
- Test: `tools/test_content_check.py`, new class `EfeLists`.

**Interfaces — Produces:**
- `StockCatalog::efe_types` (`std::vector<std::vector<int16_t>>`, index = stock regular move 0x00-0x39): the union of the types on that move's species lists, read by `Disc.efe_lists`' method (`tools/dw_tables.py`: op word low byte 0x0C with a nonzero head, the next word 0x000E, 10-byte entries from +0x34 + offset to a negative type, lists with a type above 176 skipped). Empty without a disc.
- `bool content_stock_effect_lists(const StockCatalog&, int move, int16_t type)`.
- Layout blocks:
  - `MOVE_LEND` (16 B x 17 rows: row 0 = header {u8 count}, rows 1-16 = {u8 L, u8 species, u8 slot k, u8 borrowed old byte or 0xFF, u16 move index, u8 fighter, u8 equip slot, u32 the fighter entity's original `animPtr`, u32 pad});
  - `MOVE_ALIAS` (0x3E words x 4 rows: one extended table per species);
  - `MOVE_LEND_NAMES` (20 B x 16 rows);
  - `MOVE_EQUIP` (16 B x 1: three {u16 move index, 0 = none; u8 species; u8 pad} for slots 0-2).

- [ ] Write `EfeLists.test_matches_python`: for every move 0x00-0x39, `content_check efe-lists --disc <bin>` prints `<id> <types space-separated, sorted>`, equal to `Disc.efe_lists`' union for the same id. Also `test_without_disc` (prints `unknown`). Run: fails.
- [ ] Implement the reader and the subcommand; build `content_check content_check_test`; the tests pass.
- [ ] Add the four blocks to `LOW` after `EVO_PATHS_STOCK`; the generator asserts the group still ends at or before 0x8000. Run `gen_content_core.py`, then `--check`; `check_mod_collisions.py` passes; `verify_content.py parity` passes.
- [ ] Commit the listed files: `content: stock effect lists; arena blocks for the move lend`.

### Task 2: The move content type and the learner rule

**Files:**
- Modify `content/content_schema.cpp` (schema `MOVE`, `TYPES` row `{"move", "move.toml", 1, MOVE, N(MOVE), "moves"}`), `content/content_registry.cpp` (move checks; overrides of moves refused), `content/content_registry.h`, `content/content_check.cpp` (`new` writes `moves/example/move.toml`; `check` prints the learners), `tests/content/good/`, `docs/CONTENT.md` (the example pack's move, which `test_new_matches_good_fixture_and_doc` compares).
- Create `content/content_moves.h`, `content/content_moves.cpp`, `packs/dw.test/moves/frost_spit/move.toml`.
- Test: `tools/test_content_check.py`, new class `Moves`.

**Interfaces — Consumes:** Task 1's `StockCatalog::efe_types`, `content_stock_effect_lists`.

**Interfaces — Produces** (`content_moves.h`):
- `struct ContentMove { std::string key, name_game /* game bytes */; uint8_t element; int animation /* stock move id */; int effect_stock /* stock id, or -1 */; std::string effect_file; uint8_t row[16]; uint8_t learn[3]; std::vector<std::string> learners; }`.
- `int content_move_resolve(const ContentFields&, const StockCatalog&, ContentMove* out, std::string* field, std::string* why, const std::string& key)` (1 ok, -1 refused with field and why).
- `bool content_move_learnable(const ContentRegistry&, const StockCatalog&, const ContentMove&, int species, const uint8_t live_row[16])`: the spec's learner rule. The effect type is the species' `getOriginalType` answer, which the port already computes for slots; for stock species it is the catalog's.
- `std::vector<std::string> content_move_learners(const ContentRegistry&, const StockCatalog&, const ContentMove&)`: Digimon keys, stock and pack.
- A Digimon's `moves` accepts a pack move key: its slot holds 0xFF at rest. `content_check` checks the slot's animation exists for a stock model, as it does for stock moves.
- Test pack move `dw.test:move/frost_spit`: `name = "Frost Spit"`, `element = "ice"`, `animation = "stock:move/spit_fire"`, `effect = "stock:move/winter_blast"`, numbers `distance 360000, power 140, mp 20, iframes 1, range 3, status 3, accuracy 90, status_chance 20, flags 2`.

- [ ] Tests first, in class `Moves`:
  - `test_move_loads` (key `x:move/frost_spit`, no warnings);
  - `test_move_fields_refused` (each refused naming file and field: range 4; `animation = "stock:move/counter"`; a finisher id as `animation`; a 17-byte name; an unknown element; an effect file of 51 B; `learners` naming a non-Digimon key);
  - `test_learn_warns` (`learn = [10, 0, 0]` loads with the Phase B warning);
  - `test_move_override_refused`;
  - `test_learners_with_disc` (`content_check check --disc` lists frost_spit's learners: Agumon is in them (Spit Fire holder, type 3 on Winter Blast's lists), Gabumon is not);
  - `test_no_learner_warns` (a move whose `animation` holder set and effect lists do not meet: the warning `no Digimon can learn it`);
  - `test_digimon_lists_pack_move` (a pack Digimon with `moves = [..., "x:move/frost_spit"]` loads; a key to no move is refused);
  - `Schema.test_move_schema`; `Template` passes with the move.

  Run: they fail.
- [ ] Implement. Build `content_check content_check_test`; `test_content_check.py -q` → OK; `content_check check` on `packs` reports no problem for `dw.test`.
- [ ] `git grep -n "entries)"`: every walker of `reg.entries` filters by type, or is fixed to.
- [ ] Game: `verify_content.py load` (the report lists `dw.test:move/frost_spit`), `verify_chart.py`, `verify_items.py give`. All pass.
- [ ] Commit the listed files: `content: the move content type and the learner rule`.

### Task 3: Page 2 equips, at-rest records and the teach verb

**Files:**
- Modify `dw_moves.cpp`, `dw_moves.h` (`DwMove.battle_ok` set from the registry; new functions below), `dw_content.cpp` (a `content move teach <key>` verb with `DW_TEST_HOOKS`, queued to a VBlank; DEVELOPING.md's verb count), `content/content_finisher.cpp` (`moves_view` scope lends the selected pack move for the call too), `DEVELOPING.md`.
- Test: `tools/verify_moves.py` modes `equip`, `evolve_clears`.

**Interfaces — Consumes:** Task 2's `ContentMove`, `content_move_learnable`; Task 1's `MOVE_EQUIP`, `MOVE_LEND_NAMES`.

**Interfaces — Produces** (`dw_moves.h`):
- `int dw_move_equipped(int slot)` (0-2: the at-rest move index, or 0);
- `void dw_move_equip_clear(void)`;
- `const ContentMove* dw_move_pack(uint32_t index)` (C++ only, under `#ifdef __cplusplus`).

Pack moves enter the list at 64 + n in key order, `icon` = element, `battle_ok` 1.

`equipMove` on a page-2+ cell:
- refused (sound 4) unless the move is learned and learnable by the partner's species;
- equipping takes the first slot that is neither a stock move nor a live `MOVE_EQUIP` entry; with none free, it is
  refused (sound 4) as stock refuses;
- it leaves the slot's byte 0xFF and sets `MOVE_EQUIP[slot]` = {index, species};
- unequipping clears it.

Page-1 equip (the port's override repeating the stock body) skips a slot held by a live `MOVE_EQUIP` entry.
`ov_tick`'s Cancel check (`game_menu.c:1747-1766`: the screen stays open while no equipped move has power) counts a
live pack move.

`getEquippedSlot` answers the slot for a pack index.

The Techset names and TECH DATA panel show the pack move's name and numbers through a per-call lend in `ov_moves_scope`: the lowest pool number no equipped slot names, restored before the call returns.

No evolution hook: an entry whose species is no longer the partner's, or whose slot byte is not 0xFF, is void
(`dw_move_equipped` answers 0 and clears it).

- [ ] Write the modes first.
  - `equip`, with `packs/dw.test`:
    - `content move teach dw.test:move/frost_spit` → page 2 shows it learned;
    - X on its cell equips it: `MOVE_EQUIP` slot 1 holds its index, `stats.base.moves[1]` is 0xFF, and the Techset panel shows "Frost Spit" (screenshot text region equals the font render of the name, as `verify_finishers.py tech_screen` checks names);
    - TECH DATA shows power 140 and range 3;
    - X again unequips it;
    - with frost_spit in slot 0 and two stock moves equipped from page 1, a third stock equip is refused and slot 0
      still holds frost_spit;
    - with only frost_spit equipped, Cancel closes the Tech screen;
    - not taught → equip refused, nothing changes;
    - partner Gabumon (not a learner) and taught → refused;
    - no packs → page 1 frames equal `verify_moves.py parity`'s base.
  - `evolve_clears`: equipped, then a forced evolution into Greymon → `dw_move_equipped` answers 0 for every slot,
    and the move is still learned. The same after an item `evolve` (the test pack's evolve item).

  Run: they fail.
- [ ] Implement; build. The two modes pass. `verify_moves.py parity pages learned_round_trip` and `verify_finishers.py tech_screen` still pass.
- [ ] Commit the listed files: `moves: page 2 equips pack moves; at-rest records; the teach verb`.

### Task 4: The lend in a fight

**Files:**
- Create `content/content_move_lend.h`, `content/content_move_lend.cpp`.
- Modify `content/content_finisher.cpp` (`lend_fighters` calls the move lend after the finisher lend; `content_finisher_restore`'s callers call the move restore first; `serve` tries both effect kinds; the boot snapshot covers the move rows), `CMakeLists.txt`, `DEVELOPING.md`.
- Test: `tools/verify_moves.py` modes `fight_stock`, `fight_pack`, `same_species`, `full_row`, `full_kit`, `exits`, `cup`, `savestate_nopack`, `soft_reset`. Offline: `content_check_test move-pick`.

**Interfaces — Consumes:** Task 1's blocks and `efe_types`; Task 2's `ContentMove`; Task 3's `dw_move_equipped`, `dw_move_pack`.

**Interfaces — Produces** (`content_move_lend.h`):
- `int content_move_pick(const bool equipped[0x3A], int n, uint8_t out[16])`: pure. The pool minus `equipped`, lowest first, n numbers. Returns how many it found.
- `void content_move_lend(const int* types, const uint32_t* entities, int count)`, called from `lend_fighters` with the fighters' types and entity addresses.
- `void content_move_restore(void)`: from the `MOVE_LEND` records and the disc's rows, never the registry.
- `bool content_move_effect(int efe_id, uint32_t buf)`: the stock effect's 10 sectors from the disc, or the file, by `content_finisher_effect_bytes`' checks.

**Fighters with equipped pack moves:**
- the partner (fighter 0), from `MOVE_EQUIP`;
- in tournaments, the live partner the same way;
- enemies have none in Phase A.

**Per fighter, the steps:**
1. Clear any equipped animation that names an empty slot (the evolution guard).
2. Pick L and slot k.
3. Write `MOVE_DATA[L]`, `MOVE_NAMES[L]` = its `MOVE_LEND_NAMES` row, and the row byte.
4. Alias, for a move found by the learner rule's second branch (not in the species' own `moves`): build `MOVE_ALIAS[i]`:
   - entries 0 .. `0x2E + k`, copied from the fighter's `animPtr` table;
   - entry `0x2E + k` = the entry of the slot of `animation` in the live row;
   - offsets rebased by `old - new`, zero kept.

   Then set `Entity.animPtr` (+8).
5. Write `stats.base.moves[slot]` = `0x2E + k`.
6. Record the lend.

The restore writes the equipped slot back to 0xFF.

- [ ] Offline test first: `content_check_test move-pick` cases:
  - nothing equipped, n 3 → 0, 1, 2;
  - 0-14 equipped → 16, 17, 18 (0x15 skipped);
  - all of the pool but two equipped, n 3 → returns 2.

  Run: fails; implement `content_move_pick`; passes.
- [ ] Game modes first (a `verify_moves.py` helper `battle_with(r, equip)`, built on `verify_content.Run`, `battle()`, `land_moves`):
  - `fight_stock`: Agumon, frost_spit taught and equipped in slot 0. In the fight:
    - `MOVE_NAMES[L]` reads "Frost Spit";
    - `MOVE_DATA[L]` is its 16 bytes;
    - L is not equipped by any enemy;
    - the row slot holds L;
    - the partner's `animPtr` is inside `MOVE_ALIAS`;
    - `land_moves` sees its animation cast with damage events.

    After the fight: every `MOVE_DATA` / `MOVE_NAMES` row 0x00-0x79 equals the disc's, the arena row equals its at-rest bytes, `animPtr` is the model's, `stats.base.moves[0]` is 0xFF, `MOVE_EQUIP` still names it, and counter `content.move.lend_failed` is 0.
  - `fight_pack`: the test pack's Digimon (`moves` lists frost_spit; its model lends Agumon's table) casts it from its own slot with no alias (`animPtr` unchanged), damage events. A second move in a temp pack written at run time has `effect` as a file: Winter Blast's 20,480 EFEDAT bytes copied from the user's disc into the temp folder, never committed. It casts with damage events, and the served buffer equals the file's bytes with +0x30 rewritten.
  - `same_species`, `full_row` (Digitamamon forced as partner, with a test move whose `animation` is a regular move in Digitamamon's row and whose effect lists its type: picked from `content_check check --disc`'s learners), `full_kit` (a second test move in each slot and the tester's `[finisher]`), `exits` (a flee, then a loss forced by HP 1 and an enemy hit): Review Focus 1, 5, 4, 3.
  - `cup`: a Grade D tournament round (`verify_cups.py`' entry path) with frost_spit equipped, and again with a
    pack-only loadout: it casts, and the round's intro starts with no input. If `animPtr` is reset by
    `STD_combatSetup`, the lend re-applies it after that call. After the round, rows are at rest.
  - `savestate_nopack`: a savestate mid-fight, relaunched with no packs, the state loaded, the fight won → rows, row byte and `animPtr` at rest (Review Focus 2).
  - `soft_reset`: a soft reset mid-fight → after the boot snapshot runs, rows are at rest.

  Run: they fail.
- [ ] Implement; build. `check_mod_collisions.py` and `gen_content_core.py --check` pass. All nine modes pass. Regression runs, which must still pass: `verify_finishers.py` (every mode), `verify_versus.py`, `verify_cups.py`, `verify_content.py fight parity`, `verify_dw15.py levels_fight move47`.
- [ ] Commit the listed files: `moves: the lend: pack moves fight in field battles and tournaments`.

### Task 5: Saves

**Files:**
- Modify `content/content_record.h`, `content/content_record.cpp` (`RecordEntry::moves_equipped`, next format, parse checks), `content/content_saves.cpp` (write from `MOVE_EQUIP`; restore at load through `dw_move_pack` + `content_move_learnable`; carry unknown keys as `raised` does), `tools/test_content_check.py`.
- Test: `tools/verify_moves.py` modes `save_equipped`, `stock_load`, `pack_only`, `missing_pack`.

**Interfaces — Consumes:** Task 3's `MOVE_EQUIP`, `dw_move_pack`; Task 2's `content_move_learnable`.

**Interfaces — Produces:** `RecordEntry::moves_equipped` (`std::vector<std::string>`, each `"<slot 0-2> <pack> <name>"`, at most 3, distinct slots; any bad line refuses the record whole, as `items` does). The format is written only when present. The 1.5 save converter shares the record.

- [ ] Offline tests first:
  - `Record.test_moves_equipped_round_trip` (with it: the new format; without: the format today);
  - `test_unreadable_records_are_refused_whole` gains slot 3, a duplicate slot and a non-move key;
  - "a newer format" bumps by one;
  - `test_worst_full_card_round_trips` still passes.

  Run: fail; implement; pass.
- [ ] Game modes first:
  - `save_equipped`: frost_spit equipped in slot 1, Save Anywhere →
    - the card's slot 1 is 0xFF;
    - the record has `moves_equipped = ["1 dw.test frost_spit"]` and `moves_learned` names it;
    - relaunched and Continued: equipped again, and it casts in a fight.
  - `stock_load`: that card with dw.core off and no packs (`verify_content.py stock_reads_card`'s switch): it loads, slot 1 is empty, the game fights with slots 0 and 2.
  - `pack_only`: frost_spit and a second test move in slots 0 and 1, slot 2 empty, saved → the card's slot 0 holds
    Agumon's first learned regular stock move (Ruling M9). Loaded with the pack: slots 0 and 1 are the pack moves.
    Loaded with no packs: slot 0 is that stock move, and a Grade D cup round starts with no input.
  - `missing_pack`: no packs → Continue is not refused, slot 1 is empty; saved again, the line is carried; the pack back → equipped again.

  Run: fail.
- [ ] Implement; build. The four modes pass. Still passing: `verify_content.py save_load stock_reads_card missing_pack`, `verify_items.py save_strip`, `test_dw15_saves.py`, `verify_dw15_saves.py --case real-veemon`.
- [ ] Commit the listed files: `moves: equipped pack moves in saves`.

### Task 6: Docs and the full sweep

**Files (explicit paths only):**
- `docs/CONTENT.md`:
  - "Moves on the Tech screen" becomes `## Moves — built in Part 9 Phase A`: the folder and fields, the learner rule, the lend and its limits, saves and `moves_equipped`, registrations (Phase B), the teach verb;
  - the Digimon `moves` row (pack move keys);
  - the Saves section.
- `docs/INTERNALS.md`: a `#### Part 9 Phase A: moves fight` entry (the lend, pool, alias, blocks and bytes left in `LOW`, hooks, restore order, records); "The move pages" updated (`battle_ok` now consulted); the file and tool tables.
- `docs/GAME.md`: anything newly read, with tags.
- `CHANGELOG.md`: `## Unreleased` entry.

- [ ] `test_content_check.py -q` → OK (doc-coupled tests). `git grep -n "adding moves planned"` prints nothing.
- [ ] Sweep: every `verify_moves.py` mode of this plan, plus `verify_finishers.py`, `verify_content.py` (default), `verify_items.py` (default), `verify_cups.py`, `verify_versus.py`. Results go in the commit message. `state.toml` md5 holds.
- [ ] Commit the listed files: `docs: Part 9 Phase A: moves fight`.
