# Part 8 Phase B: the factory and the market from folders — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pack screens gain flags, variables, branches, characters and fights by key, and named port services. The Abandoned Factory and the Black Market then become map folders (`dw.factory`, `dw.market`) that play as they do today, and the `dw_newmaps.c` DLL with its compiled-in tables is retired.

**Architecture:**
- **Flags and variable tests:** one function override on `getTriggerOffset` serves a reserved band of trigger ids. Pack flags are backed by pack-variable rows, and variable tests and actions go through a host-side call table. This makes stock script ops (`1C`, `1D`, and the IF trigger test) read and write pack state.
- **Characters:** bound by key when their row binds. They are written into the row's MAPHEAD section and into the served MAP, and held by the Digimon sweep while the row is bound.
- **The market's evolution service:** stays the proven pstat-mailbox script. It is served at a fixed script id and reached by `service market_evolution`, and its responder moves into `dw.content`.

**Tech Stack:**
- C/C++ runtime: `dw.content` and the psxrecomp mod API (function overrides, entry hooks).
- Python tools: generators, `tools/test_content_check.py`, and the `tools/verify_*.py` game harness.
- TOML packages.

**Spec:** `docs/superpowers/specs/2026-12-04-maps-from-files-design.md`, phase B. Recon, git-ignored, read it for every file:line: `.superpowers/sdd/2026-12-05-part8-phase-b-recon/phase-b-recon.md`. Phase A plan, which defines the base this extends: `docs/superpowers/plans/2026-12-04-part8-phase-a-glade-from-a-folder.md`.

## Global Constraints

- **Phase B scope (spec "Phases" B, plus pack flags moved from A):**
  - chains of screens;
  - casts and fight teams by key;
  - pack flags and pack variables in scripts;
  - the service interface with the market's evolution service;
  - the factory and the market converted.

  Not in scope: chests, pickups, shops, choices, give/take, music statements and the public tool (Phase C), and circuitry (Phase D).
- **The reserved trigger band:** ids `0x8000`-`0xFFFE`. `0xFFFF` is never used (it is a sentinel, `dw_decomp/src/utils2.c:561`). Ids below `0x8000` keep the stock arithmetic (base `0x801BDFCD`).
- **The getTriggerOffset override (0x80106CA8)** masks `a0 & 0xFFFF`. For a band id it tells the caller apart by `ra`:
  - `0x80106450` is isTriggerSet;
  - `0x801065D4` is setTrigger;
  - `0x80106610` is unsetTrigger.

  It returns a pointer to a 4-byte arena scratch word, mask `1`. A band id reached from any other `ra` is treated as a test and changes nothing. Rules:
  - a test writes the result into bit 0 of the scratch word;
  - set and unset of a pack flag write the flag row themselves;
  - actions (variable set or add, a call) run only on set;
  - a test or unset that reaches an action id returns clear and does nothing.
- **Pack flags:**
  - Named per pack. A name follows the pack-variable name rule (CONTENT.md "Pack variables").
  - Each flag is a pack-variable row holding 0 or 1; a missing row reads 0.
  - Flags share the 32-per-pack variable cap. One name used as both a flag and a variable in one pack is refused at load, with both lines named.
  - **Storage is checked at load, never at run time.** The registry counts every flag and variable name a pack's scripts and item `set_var` effects use:
    - more than 32 refuses that pack's maps, naming the count;
    - more than 128 names across all packs refuses the maps of each pack, in registry order, that would exceed it, each named.

    So a `set flag` can never fail to get a row, and a once-only reward can never pay twice.
  - Flags save in the record's existing variables: no new record line and no format bump.
- **The call table** is host memory, built once at registry load:
  - It is made from every pack script's flag, variable and comparison uses, in registry order, then source order.
  - The compiler only looks ids up and never appends, so every recompile emits the same ids.
  - One entry per flag name serves test, set and clear. Each distinct variable comparison or action is one entry.
  - More than 0x7FFF entries is refused at load.
- **Stock triggers by number** stay valid in scripts (ids 0-799). The factory keeps 627, 628 and 629, and the market keeps 631, with no migration.
- **`map.toml` format 1 additions:** `[[character]]` with:
  - `name` (`a-z0-9_`);
  - `record` (0-7, an index into the built file's entity block);
  - `digimon` (a key);
  - `autotalk` (optional int, default 0): the third operand of the row section's `47 type slot autotalk` (shipped row 240's AFAC1 workers use 2; verify the range against the decomp's SET_DIGIMON handler);
  - `when` (optional: `flag <name>`, `not flag <name>`, `trigger <n>`, or `not trigger <n>`).

  Unknown keys are refused. Position and talk id stay in the built file's record. A record with no `[[character]]` keeps its built species and is always placed, as in Phase A.
- **Cast limits** are checked at load against the resolved keys: at most 8 records, at most 4 species, and a model-heap estimate of at most 152000 B (gen_factory's `heap_estimate`/`HEAP_BUDGET`).
- **Script language additions:**
  - `set flag <name>`, `clear flag <name>`;
  - `set trigger <n>`, `clear trigger <n>`;
  - `set var <name> <int>`, `add var <name> <int>`;
  - `if flag <name>`, `if not flag <name>`, `if trigger <n>`, `if not trigger <n>`, and `if var <name> <op> <int>`, where `<op>` is one of `== != < <= > >=`, each closed by `endif`, with an optional `else`, nesting at most 8 deep;
  - `fight <character> [<character> [<character>]]`;
  - `text paid|full|stack|purse "<line>" ["<line>" ["<line>"]]`;
  - `reward flag <n> items <key> <n>[, ...] [money <bits>] [speaker]`;
  - `service <name>`;
  - the text token `{free}` inside a `text full` line.

  Errors name the file, line and reason.
- **Services:** the only one is `market_evolution`. Packs cannot add services.
  - Its script is served at script id **252** by `dw.content`'s getScript filter, from bytes generated by `tools/gen_market.py` into a committed `.inc`.
  - `service market_evolution` stores the calling section's owner into one unsaved pstat and then emits `JUMP_TO_FILE 252 <owner>`. The pstat is the lowest one GAME.md 4.7 lists as free and unsaved, other than 80-85 and 90-98.
  - The filter serves a one-section script whose section number and speaker bytes are that owner.
- **The toggles stay:**
  - package ids and features `dw.newmaps.factory`/`factory` and `dw.newmaps.market`/`market` stay, because players' `state.toml` names them;
  - each package carries its folder (`dw.factory`, `dw.market`) as a `[[resource]]` (`format = "directory"`, no overlays, patches or plugin), loaded as a pack only while the toggle is on, exactly as the glade does;
  - map keys are `dw.factory:map/afac1`..`afac4`, `dw.market:map/bmhd1`..`bmhd4` and `dw.market:map/bmbr1`.
- **Unchanged and binding:**
  - Every game run goes through the harness: `Game.launch` sets `SDL_AUDIO_DRIVER=dummy`. Never launch the game by hand. Use `--seed C:/Users/boura/hdb-world --port <unique> --build <absolute build-debug>`, and never ports 8020 or 8765.
  - `build-debug/mods/state.toml` md5 stays `9601ce2354f425a964a51923eb474673`. Tools use `dwgame.kept_state`. Never stop a running game test partway. Test tools empty `<build>/mods/packs` and never delete it.
  - THE INVARIANT: no guarded patch inside an overridden function, except declining or call-original wraps with an `ALLOW` entry (docs/INTERNALS.md 3.6). Manifests change only through their generators.
  - No game data in the repo beyond committed stock name tables. Never run `git add docs`, `-A` or `.`. The untracked `docs/investigations/2026-11-13-agumon-recruit-hang.md` is not ours. Leave the line-ending-only `M` files uncommitted.
  - Game knowledge goes in docs/GAME.md with proof tags. Modder-facing rules go in docs/CONTENT.md, updated in the task that adds each feature.
  - Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **Test states:**
  - Until Task 4 the factory and market DLL packages reserve their manifest rows, so Tasks 1, 2, 3 and 5 run their test screens with the factory and market toggles off.
  - `packs/dw.test`'s screen enters at MAYO03 slot 4, the glade's spot, so the glade is off whenever dw.test's screen is installed.
  - Test art that needs several records is copied from the factory's built AFAC files at test time and never committed under `packs/`.

## Review Focus

1. **Pack flags and the stock triggers stay apart.** Setting and clearing band ids leaves the 100-byte trigger area unchanged. A New Game and a card with no record entry read every pack flag as clear. Test: Task 1 `flags` mode.
2. **An old card saved inside the factory or market under the DLL build** (it names GIAS09, GCAN07 or ROOM07) loads under the folder build at that host and plays on. Its trigger progress (627-631) carries over. Test: the Task 4 and Task 6 `old_card` cases, using a card fixture written the way `dw_newmaps.c` wrote it.
3. **A character whose Digimon cannot bind** (slots exhausted) is left off the screen with an ERROR line naming the key, and the rest of the screen plays. A key that no pack defines is refused at load. Test: Task 2 offline refusal, plus the `cast` mode's forced-unbound case through a test verb.
4. **Fleeing a predefined pack fight onto a stock screen** leaves pstat 0xFA clear once no script runs, so the next stock talk is not a predefined fight. Test: Task 2 `cast` mode flee case.
5. **Every port map plus a third-party chain on at once** (glade 1, factory 4, market 5, and dw.test's screens, all on 11 pool rows): rows bind on demand, and running out is the loud error with the unbound exit inert. Test: Task 6 reworks `rows_exhausted` to run with all three folders on.

---

### Task 1: Pack flags, variables and branches

**Files:**
- Modify:
  - `content/content_mapscript.{h,cpp}`: statements, blocks and label fixups;
  - `content/content_registry.cpp`: call-table build and flag/variable name refusals;
  - `content/content_saves.{h,cpp}`: flag read/write through the variable rows;
  - `tools/gen_content_core.py` LAYOUT: a 4-byte `FLAG_SCRATCH` row, regenerated into `content/dw_content_layout.inc`;
  - `dw_content.cpp`: register the override, plus the test verb `content flag <pack> <name>`;
  - `content/content_check.cpp`: compile with the call table;
  - `docs/CONTENT.md` ("Map scripts", "Pack variables");
  - `docs/GAME.md` 4.8: the band, with proof tags.
- Create: `content/content_flags.{h,cpp}`, holding the override and the call table.
- Test:
  - `tools/test_content_check.py`: class `MapScriptFlags`;
  - `tools/verify_maps.py`: new mode `flags`;
  - a new `packs/dw.test/maps/flags/` folder, using the glade's art copied at test time as `serve` does.

**Interfaces:**
- Consumes (Phase A):
  - `content_mapscript_compile(text, file, keys, out, err)`;
  - `MapKeyResolver`;
  - `content_var_get/set` (content_saves.h);
  - the registry's script refusal stage `refuse_bad_scripts`.
- Produces:
  - `int content_flag_id(int pack, const std::string& name)`, which returns the band id or -1;
  - `int content_call_id(int pack, CallKind kind, const std::string& var, Cmp cmp, int32_t value)`, with `CallKind` one of `{Flag, VarTest, VarSet, VarAdd}`;
  - `MapKeyResolver` gains `std::function<int(const CallUse&)> call` (it returns the id, or -1 when unknown);
  - `void content_flags_install()`, called with the other hook registrations.

  Task 2's `when` and Task 3 use `content_flag_id`.

- [ ] **Step 1: Offline tests** in `MapScriptFlags`:
  - `test_set_and_test_a_flag` compiles `section talk 5` / `set flag gate` / `if flag gate` / `say "A"` / `else` / `say "B"` / `endif` / `end`. Assert, by disassembling with `tools/dis_script.py`'s `OPS`, that it emits `1C 00 <id>` and then an IF on `<id>` whose jump targets land on the `say "B"` box and on the op after `endif`. `<id>` must be ≥ 0x8000.
  - `test_ids_are_stable` compiles the same script twice, and once more after an unrelated pack is added later in registry order. All three emit the same ids.
  - `test_var_compare` checks that `if var coins >= 3` and `add var coins 1` get distinct ids, and that the same comparison written twice gets one id.
  - `test_stock_trigger` checks that `set trigger 627` emits `1C 00 73 02` and that `set trigger 800` is refused with the line named.
  - `test_name_clash` checks that `set flag x` together with `set var x 1` in one pack is refused, naming both lines.
  - `test_unclosed_if` checks that a missing `endif` is refused, naming the `if` line.
  - `test_storage_caps` checks that a pack whose scripts and items use 33 names is refused, naming 33, and that the pack holding the 129th name across packs is refused, named.
- [ ] **Step 2: Run** `python tools/test_content_check.py MapScriptFlags`. Expected: FAIL with "unknown statement".
- [ ] **Step 3: Implement the compiler.** Add statements and a block stack, with label fixups in the style of `dw_house.cpp:108-188`. IF bytes follow GAME.md 4.5. Call-table lookups go through `keys.call`, and offline compilation uses the registry's table.
- [ ] **Step 4: Implement `content_flags`.** It holds the table built in the registry and the `getTriggerOffset` override per Global Constraints. Install it with the other `dw.content` overrides. Add an `ALLOW` entry only if `check_mod_collisions.py` asks for one; the recon found no patch at 0x80106CA8-0x80106CF0.
- [ ] **Step 5: Game test** `verify_maps.py flags`, with the factory, market and glade off and dw.test's `flags` screen installed:
  - **Talk twice:** the second talk shows the flag-set text, and `content flag dw.test gate` prints `1`. The 100 trigger bytes at 0x801BDFCD are unchanged.
  - **Card round trip:** save to card, CONTINUE, talk again. The flag holds.
  - **New Game:** the flag reads 0.
  - **Card with no record entry:** the flag reads 0.
  - **Save state:** save a state, set a variable, load the state. The variable is back to its value in the state.
  - Expected: `RESULT flags: PASS`. Also run `verify_content.py hooks` and `tools/check_mod_collisions.py`; both pass.
- [ ] **Step 6: Commit** `content: pack flags and variables in map scripts`.

### Task 2: Characters and fights by key

**Files:**
- Modify:
  - `content/content_schema.cpp`: `[[character]]`;
  - `content/content_registry.cpp`: `check_map` cast limits and heap estimate, and key refusal;
  - `content/content_maps.cpp`:
    - `fill_row` writes `46`/`47` from the resolved characters, with conditional records under `19 00 ...` IFs that jump to absolute MAPHEAD offsets (as factory rows 241/242 do);
    - a species used only by conditional records loads inside its IF;
    - the section is refused if it exceeds `SECTION_MAX`;
  - the slot sweep in `dw_content.cpp`/`content_slots`: every bound row's character keys are references;
  - `content/content_assets.cpp` `ov_read_file`: the served `screen.map` records get the bound typeIds;
  - `content/content_mapscript.cpp`: `fight`, and the FA rules;
  - `dw_content.cpp` `content_vblank`: the generic stale-FA clear;
  - `docs/CONTENT.md` "Maps";
  - `docs/GAME.md` 3.x: the serve order, with proof tags.
- Test: `test_content_check.py` class `MapCast`, plus a new `verify_maps.py` mode `cast`. The test folder uses the factory's built AFAC2 files, copied at test time.

**Interfaces:**
- Consumes:
  - `content_flag_id` (Task 1) for `when = "flag x"`;
  - the Digimon slot binding API that `dw_house`'s by-key placement uses;
  - `content_map_shape().record_types`.
- Produces:
  - `struct MapCharacter { std::string name; int record; std::string digimon; std::string when; }` in the registry's map entry;
  - `int content_map_character_sid(const MapEntry&, const std::string& name)`, which returns the record's talk script id (Task 3, Task 6).

- [ ] **Step 1: Offline tests** in `MapCast`:
  - `test_section_bytes`: three characters, one with `when = "not trigger 627"`, one with `autotalk = 2`. The written section equals the factory row-241 shape: base `46`/`47` (the autotalk character's `47` ends in `02`), then the IF on 627 jumping past `46 41`/`47 41 04 00` to the section's absolute end.
  - `test_limits`: 9 records, 5 species and a heap over 152000 B are each refused with the reason named.
  - `test_unknown_key`: a `digimon` key no pack defines is refused at load.
  - `test_fight_bytes`: `fight guard_a guard_b` in talk 5 emits `27 00 67 00 01 00 1E 00 FA 01 1E 00 FB <sid_a> 1E 00 FC <sid_b> 1E 00 FD FF 66 00`, and `end` in that section emits `1E 00 FA 00 FE 00`. These match the factory's shipped regular-fighter talk.
  - `test_section_too_long`: a cast that needs more than 64 B is refused with the byte count.
- [ ] **Step 2: Run** `python tools/test_content_check.py MapCast`. Expected: FAIL.
- [ ] **Step 3: Prove the serve order in the game before building on it.** Log whether the row's FB section runs after `screen.map` is served on a pack row. If the section runs first, stop and report BLOCKED with the log. The binding plan assumes a character's slot is bound when its row binds, which happens before either step.
- [ ] **Step 4: Implement** schema, registry, fill_row, sweep, serve and compiler per Files.
  - A character whose Digimon cannot bind is omitted: its `47`, and its `46` if no other record needs it. Log `ERROR: map <key>: character <name> (<digimon>) not placed: no slot` and count `content.map.character_unbound`.
  - The stale-FA clear: when the current screen is stock, `PREVIOUS_SCREEN` is a pack row, no script is running and pstat 0xFA is 1, set it to 0.
- [ ] **Step 5: Game test** `verify_maps.py cast`, with the factory, market and glade off:
  - **Before the flag:** walk in with the flag clear. The screen shows 2 characters, `content slots` holds their keys, and a pack-Digimon character shows its slot species.
  - **After the flag:** set the flag in talk, leave and re-enter. The screen shows 3 characters.
  - **Fight and flee:** start the predefined fight, flee to the stock host, and wait 30 frames. 0xFA reads 0.
  - **Forced unbound:** use the test verb `content map unbind-character <key> <name>`. The ERROR line appears, and the other characters stand.
  - Expected: `RESULT cast: PASS`, then `verify_content.py slots_free` passes.
- [ ] **Step 6: Commit** `content: characters and fights by key on pack screens`.

### Task 3: Reward and text forms

**Files:**
- Modify: `content/content_mapscript.cpp`, `docs/CONTENT.md` "Map scripts".
- Test: `test_content_check.py` class `MapRewards`.

**Interfaces:**
- Consumes: Task 2's `fight` (for the automatic arrival clear).
- Produces: none new. Tasks 4 and 6 write these forms.

- [ ] **Step 1: Offline tests** in `MapRewards`. The references are the generators' own functions, imported from `tools/`:
  - `test_reward_without_money`: `text paid ...`, `text full ...` and `reward flag 629 items stock:item/Metalbanana 1, <the six chips> 1` compile to exactly `newmap_engine.reward_tail(...)`, called with gen_factory's arguments.
  - `test_haul_with_text_and_speaker`: the market boss haul (gen_market's HAUL_ITEMS, 100000 bits, its FULL/STACK/PURSE lines with `{free}`, `speaker`) compiles to gen_market's haul bytes. The only allowed difference is the scratch-pstat operand (the compiler uses 90; the market's generator used 91). The test lists each such offset explicitly.
  - `test_arrival_clear`: a script with any `fight` emits `1E 00 FA 00` before `FE 00` in its arrival, adding `section arrival` if absent. A script without `fight` is unchanged, and the glade's sha `1b5f642c...0181d30` still holds.
  - `test_free_outside_full`: `{free}` outside a `text full` line is refused.
- [ ] **Step 2: Run** `python tools/test_content_check.py MapRewards`. Expected: FAIL.
- [ ] **Step 3: Implement.** `text` statements set the next `reward`'s lines inside one section; without them, the v1 glade texts stand. `reward` without `money` emits the reward_tail form, and with it the haul_tail form. `speaker` makes the owner the section id instead of 0xFF.
- [ ] **Step 4: Run** the full `test_content_check.py`. Expected: OK.
- [ ] **Step 5: Commit** `content: reward and text forms for the port maps`.

### Task 4: The factory as the folder `dw.factory`

**Files:**
- Modify:
  - `tools/gen_factory.py`: it writes `mods/preloaded/packages/dw.newmaps.factory/1.0.0/factory-pack/maps/afac1..afac4/` (`map.toml`, `screen.map`, `screen.tfs`, `script.txt`) and a manifest with one `[[resource]]` (feature `factory`, id `pack`, `format = "directory"`). It drops the overlays, patches, plugin and its rows of `dw_newmaps_files.inc` and `dw_newmaps_scripts.inc`.
  - `dw_content.cpp`: add the folder beside the glade's (`psx_mod_resource_path("dw.newmaps.factory","factory","pack",...)`).
  - `content/content_registry.cpp`: remove the GIAS09 entry from `SHIPPED_SPOTS`.
  - `dw_newmaps.c`: remove the factory's `k_maps` row and file plugin.
  - `tools/verify_factory.py`: read rows from `content map rows` (as `verify_newmap.py` does); drop the `.inc` parsing (l.125) and the "no card names 240-243" checks; add `old_card`.
  - `tools/verify_setup_package.py`: update MOD_PAYLOADS.
  - `tools/verify_maps.py`: the `cast` mode's AFAC2 copy reads from the new `factory-pack/maps/afac2/` folder (the `GLADE_ASSETS` trap from Phase A).
  - The factory manifest and `dw_newmaps_files.inc` sit on the "leave uncommitted, line endings only" list. This task regenerates the manifest and the `.inc` through the generator, so commit their real changes. That rule covers only line-ending-only diffs.
  - `docs/INTERNALS.md` 3.4, `docs/GAME.md` (3.1 rows, 4.1 ids, 9.3 saves), `CHANGELOG.md` (Unreleased: the factory is a folder, and old factory save states are refused).
- Test:
  - `test_content_check.py` class `FactoryFolder`;
  - `verify_factory.py` modes walk, saves, off, fights, boss, `old_card`, and walk `--with-glade`.

**Interfaces:**
- Consumes: Tasks 1-3 (statements, `[[character]]`, reward forms) and the Phase A `[save]`/`[[entrance]]`/`[[exit]]`.
- Produces: the folder `dw.factory` and the keys `dw.factory:map/afac1..afac4`. Task 6 needs no more from it.

The folder content, all derived from gen_factory's constants:
- **Each screen:**
  - `loading_name = 30`, `time_of_day = false`, `[music] font = 22, bank = 8, variant = 0`;
  - arrivals `forward` (slot 0), `resume` (slot 1) and `back` (slot 2);
  - `[save] host = "stock:map/GIAS09", exit = 0, spawn = {x = 50, y = 0, z = 1750, facing = 1024}`.
- **AFAC1:** `[[entrance]] host = "stock:map/GIAS09", slot = 1`, cells rows 30-35 × columns 53-54, back `{50, 0, 1750, 1024}`, to `forward`. Its slot-0 exit goes to `stock:map/GIAS09` arrival 1.
- **AFAC2-4:** the slot-0 exit goes to the previous screen's `back`.
- **AFAC1-3:** the slot-2 exit goes to the next screen's `forward`.
- **Casts** come from gen_factory's `CAST`, as stock keys. The guardians are `when = "not trigger 627"` (AFAC2) and `when = "not trigger 628"` (AFAC3).
- **Scripts** reproduce the shipped talks with `fight`, `set trigger 627`/`628`, and the AFAC4 reward (`reward flag 629 ...` without money, with the shipped paid and full lines).

- [ ] **Step 1: Offline tests** in `FactoryFolder`. Each `script.txt` compiles to exactly the generator's `.dg` bytes for that screen (the generator keeps a function that returns them). Each row section `fill_row` writes for the folder equals the decoded shipped section, except for the operands that depend on where the pool puts it: the `FB` script id and row, and the absolute IF jump targets. Any other byte difference is allowed only where the test lists its offset with a reason.
- [ ] **Step 2: Run them.** Expected: FAIL (no folder yet).
- [ ] **Step 3: Implement** the generator, manifest, wiring and retirement per Files. Run `gen_factory.py --check` and `check_mod_collisions.py`.
- [ ] **Step 4: Game tests**, each expecting PASS:
  - `verify_factory.py walk`, `walk --with-glade`, `saves`, `off`, `fights` and `boss`;
  - `old_card`: a card fixture that names GIAS09 with trigger 627 set, written the way `dw_newmaps.c:63-88` wrote it, loads at GIAS09, and the AFAC2 guardian is absent;
  - `verify_market.py walk`, with the market DLL still on.
- [ ] **Step 5: Commit** `factory: the second map folder`.

### Task 5: The market's evolution service

**Files:**
- Create: `content/content_services.{h,cpp}` (the responder and the id-252 serve), and `content/content_services.inc`, generated by `tools/gen_market.py` (the service script bytes, the owner offsets, and the deny list now in `dw_market.inc`).
- Modify:
  - `dw_content.cpp`: call the responder from `content_vblank`, and request 3 from `evo_tick`;
  - `content/content_maps.cpp`: the getScript filter also serves 252;
  - `content/content_mapscript.cpp`: `service`;
  - `tools/gen_market.py`: generate the `.inc`. Before dropping the market manifest's `dw.newmaps.market` plugin hooks, check what `dw_newmaps.c`'s file serving (`DW_FILE_PLUGINS`) keys on. If it keys on that plugin entry, keep the entry, minus the vblank and tickConditions hooks, until Task 6, or the BMHD files stop being served;
  - `dw_market.c`: delete it once moved;
  - `docs/CONTENT.md`: "Services", a new section;
  - `docs/GAME.md` 4.7 (the owner pstat) and `docs/INTERNALS.md` 3.5.
- Test:
  - `test_content_check.py` class `Services`;
  - `verify_maps.py` mode `service`, on a dw.test screen whose talk 7 runs `service market_evolution`, with the factory and market off;
  - `verify_market.py` `market`, `spike` and every CASES mode, with the market DLL still serving its screens.

**Interfaces:**
- Consumes: the getScript filter (`map_get_script`) and the `evo_tick` entry hook.
- Produces:
  - `constexpr int SERVICE_SCRIPT_ID = 252`;
  - `bool content_service_known(const std::string&)`;
  - the statement `service market_evolution`, used by Task 6.

- [ ] **Step 1: Offline tests** in `Services`:
  - `service market_evolution` in talk 7 emits `1E 00 <owner pstat> 07` and then `JUMP_TO_FILE 252 7`;
  - `service nope` is refused;
  - the served id-252 script for owner 7 equals the generator's service bytes with every owner offset set to 7 and the section number 7.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Prove in the game that `JUMP_TO_FILE` to a served id reaches the getScript filter and the talk continues** (a log line on the 252 serve). Then move the responder:
  - requests 1, 2 and 4 are answered in `content_vblank` whenever pstat 92 holds one;
  - request 3 is handled in `evo_tick` behind the same guards `dw_market.c` uses;
  - delete `dw_market.c`'s HOST_ROW 0xFA clear, since Task 2's generic clear replaces it.
- [ ] **Step 4: Game tests**, each expecting PASS:
  - `verify_maps.py service`: talk 7 opens the evolution menu spoken by the talk-7 Digimon, and evolving works;
  - `verify_market.py market`, `spike`, and every CASES mode;
  - one added case that flees the market boss to GCAN07 and checks 0xFA = 0.
- [ ] **Step 5: Commit** `content: the market's evolution service, reachable by name`.

### Task 6: The market as the folder `dw.market`; the DLL retired

**Files:**
- Modify:
  - `tools/gen_market.py`: write `mods/preloaded/packages/dw.newmaps.market/1.0.0/market-pack/maps/bmhd1..bmhd4, bmbr1/` and a manifest with one `[[resource]]` (feature `market`, id `pack`); drop the overlays and patches; keep the `content_services.inc` output.
  - `dw_content.cpp`: add the folder beside the others.
  - `content/content_registry.cpp`: delete `SHIPPED_SPOTS` and its check.
  - `dw_ws_sliver.c`: delete the MMM.DAT fallback at 190-201.
  - `tools/verify_market.py`: rows from `content map rows`; drop the `.inc` and manifest-overlay parsing (l.1208-1209); add `old_card`.
  - `tools/verify_maps.py`: `rows_exhausted` runs with the glade, factory and market folders on, plus dw.test's screens.
  - `tools/newmap_engine.py`: drop `assert_in_k_maps`.
  - `tools/verify_setup_package.py`: MOD_PAYLOADS.
  - `CMakeLists.txt`: drop lines 45-47.
  - Docs: `docs/INTERNALS.md` 3.3-3.5 and the 3.1 tools table, `docs/GAME.md` (2.3, 3.1, 4.1, 9.3), `docs/CONTENT.md`, and `CHANGELOG.md` (the market is a folder; old market save states are refused).
- Delete:
  - `dw_newmaps.c`, `dw_newmaps_files.{c,h}`, `dw_newmaps_files.inc`, `dw_newmaps_scripts.inc`;
  - `dw_market_files.inc`, `dw_market_scripts.inc`, `dw_market.inc`;
  - `tools/verify_newmap_files.py`.
- Test:
  - `test_content_check.py` class `MarketFolder`;
  - `verify_market.py` walk, saves, off, fights, boss, market, item_ultimates and `old_card`, each also with `--with-factory`;
  - `verify_maps.py rows_exhausted` and `serve`;
  - `verify_factory.py walk`.

The folder content, from gen_market's constants:
- **Hideout BMHD1-4:** `loading_name = 24`, `[music] font = 8, bank = 6, variant = 1`.
  - BMHD1 has `[[entrance]] host = "stock:map/GCAN07", slot = 2`, cells rows 47-52 × columns 76-77, back `{2350, 0, -150, 1024}`.
  - `[save]` is GCAN07, exit 0, with that spawn.
- **Back room BMBR1:** `loading_name = 49`, `[music] font = 28, bank = 12, variant = 0`.
  - `[[entrance]] host = "stock:map/ROOM07", slot = 1`, cells rows 42-47 × columns 43-44, back `{-250, 0, 350, 3072}`.
  - `[save]` is ROOM07, exit 0.
- **Casts and talks:**
  - casts come from `PLAN`, with `when = "trigger 631"` or `"not trigger 631"` as `SHOWN` says;
  - BMHD4 talk 5 is the boss: `fight`, then the haul with the market's lines and `speaker`, setting 631; talks 6 and 7 are the Fugamon pair;
  - BMBR1 talk 5 is the hint, and talk 6 is `service market_evolution`.

- [ ] **Step 1: Offline tests** in `MarketFolder`. The hideout scripts and BMBR1's talk 5 compile to the generator's bytes; listed offsets may differ (the scratch pstat). BMBR1's talk 6 is the service jump. Each row section equals the decoded shipped section, except for the `FB` script id and row and the absolute IF jump targets, and fits the 64 B SECTION_MAX.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement** the generator, manifest, wiring and deletions per Files. `dw_newmaps_files.inc` and the market manifest are on the line-ending list; deleting the one and regenerating the other are this task's real changes. Run `gen_market.py --check`, `gen_factory.py --check`, `gen_newmap.py --check` and `check_mod_collisions.py`, and rebuild from clean.
- [ ] **Step 4: Game tests**, each expecting PASS:
  - every `verify_market.py` mode in Files, plus `--with-factory`;
  - `old_card`: a card naming GCAN07 with 631 set loads there, the back room shows its recruited cast, and the service works;
  - `verify_maps.py rows_exhausted`, `serve` and `flags`;
  - `verify_factory.py walk --with-glade`;
  - `verify_newmap.py run1`.
- [ ] **Step 5: Commit** `market: the third map folder; the newmaps DLL retired`.

### Task 7: Room for larger casts

Every shipped section fits the Phase A pool's 64 B, so this is not needed for the conversion. It raises the per-row room once the market's MAPHEAD block is free (recon §6: 0x65A8-0x69A7, 1024 B, after Task 6).

**Files:**
- Modify:
  - `content/content_maps.{h,cpp}`: `SECTIONS = 0x65A8`, `SECTION_MAX = 93`;
  - `docs/GAME.md` 4.1 (the pool's MAPHEAD sections);
  - `docs/CONTENT.md` (the section limit stated to modders).
- Test: `test_content_check.py` `MapCast.test_section_too_long` moves its limit to 93; the new `MapCast.test_section_fits_93` passes a 6-conditional-record cast.

**Interfaces:** consumes Task 2's `fill_row`; produces nothing new.

- [ ] **Step 1: Update the two tests.** Run them. Expected: FAIL (64 B still in force).
- [ ] **Step 2: Change the constants.** Check that no shipped package patches MAPHEAD in 0x65A8-0x69A7 (`check_mod_collisions.py` and a grep of the manifests).
- [ ] **Step 3: Game tests**, each expecting PASS:
  - `verify_maps.py cast` with a 6-conditional-record variant;
  - `verify_market.py walk`;
  - `verify_factory.py walk --with-glade`;
  - `verify_newmap.py run1`.
- [ ] **Step 4: Commit** `content: room for larger casts on pack screens`.
