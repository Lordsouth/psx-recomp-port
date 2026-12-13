# Part 9 Phase C: the port's own moves (dw.moves) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship `dw.moves`, a first-party pack of 12 moves and their Tech Disks. Players get the moves in three ways: from a shelf in the Black Market back room, from the three hard fights' hauls (with a catch-up for saves that already took a haul), and from the Abandoned Factory's machine enemies.

**Architecture:**
- `dw.moves` is a preloaded launcher package with one hidden feature. A new generator, `tools/gen_moves.py`, writes all of its files. The content core loads its `moves-pack` folder as an extra pack folder, the way it loads the map folders.
- The three map packages require it through `[[requirement]]`, so it loads exactly when the Hidden Glade, the Abandoned Factory or the Black Market is on.
- The map generators (`gen_newmap.py`, `gen_factory.py`, `gen_market.py`) gain the disks, the catch-up arrivals, the shelf and the factory loadouts.
- The only C++ change is one extras line in `dw_content.cpp`.

**Tech Stack:** Python generators and tests (`tools/`), TOML content folders, the content core (C++), the in-game verify harness.

**Spec:** `docs/superpowers/specs/2026-12-09-moves-from-files-design.md`, section 6 and Rulings M5 and M6. Phases A and B are built and merged (main a5792b1). The recon reports behind every ruling below (file:line evidence) are in the scratchpad `phasec/` folder (`packaging.md`, `moves.md`, `shelf.md`, `hauls.md`, `factory.md`, `tests_docs.md`, `critic.md`). They are not committed. Where this plan and a report disagree, the plan wins.

## Rulings this plan makes (write back to the spec in Task 6)

- **P1. 12 moves, not 14.** The disc can't give filth 6 raisable learners. The best real filth pair reaches 4, and every relabelled poison move has 0 filth-special learners. Filth gets its moves in Phase D, whose effects carry their own species lists. Cost if wrong: two more folders later.
- **P2. Off unless a map mod is on (replaces M5's "always loads").** The feature `dw.moves/moves` is hidden with `default_enabled = false`. Each map manifest's `[[requirement]]` activates it for the session.
  - A player with no map mod sees a stock game: no page label, no new savestate namespace, and the parity tests need no change.
  - M5's reason still holds, because the folders that name dw.moves keys only load with it.
  - Proof that a requirement selects a default-off feature: `mod_packages.cpp:3996-4012` (`set_feature_selected(derived, required->id, true)` whatever `default_enabled` says) and its tests at `test_mod_packages.cpp:2523-2625`. Task 1's `dwmoves_load` checks the game log line `mod feature dw.moves/moves activated implicitly (required by …)`.
  - A hidden feature still obeys `mods/state.toml`, so a test or a player can turn it on by hand: `PKG("dw.moves","moves")`.
  - Cost: moves reachable only through the map mods, which is where every source lives anyway. A modder's content pack that names dw.moves keys is refused unless a map mod is on (or the state turns dw.moves on), so CONTENT.md tells modders to copy a move rather than name dw.moves keys. If the owner wants dw.moves always on, the fallback is `default_enabled = true` plus a per-tool off switch (`PKG("dw.moves","moves",False)` through `a.extra_state`) for the parity tools.
- **P3. The catch-up flag belongs to each map's own pack** (`dw.glade`, `dw.factory`, `dw.market`), named `boss_disk`. A script's flags are its own pack's (`content_maps.cpp:490,502`), so the flag can't be dw.moves'.
- **P4. Numbers.** `distance`, `range`, `iframes`, `flags`, `accuracy`, `status` and `status_chance` are copied from the stock row of the move's effect, so the effect travels and lands as designed. `power` and `mp` are ours, from the stock tier bands, and `learn` is ours.
- **P5. Prices are at most 9,999**, the shop's 4 digits; the spec's "priced like the market's goods" can't fit. The tiers are 3,000, 6,000 and 9,000. `merit_price = 0` and no `sold_at`.
- **P6. The three haul disks are haul-only**, never sold. They are never the factory's two moves, which the factory already teaches.
- **P7. The shelf is a choice menu on both back-room talkers.** The goon opens it before MetalEtemon is recruited, and MetalEtemon after. No new map record is added.

## Global Constraints

- The 12 moves and 12 disks are exactly the table below. Keys are `dw.moves:move/<key>` and `dw.moves:item/<key>_disk`.
- A move name is at most 14 bytes, using only `A-Z a-z 0-9 space . , ! ? -`. A disk is named `<first word of the move name> Disk` (Ember Disk, Sunflare Disk, Rapid Disk, Meteor Disk, Static Disk, Gale Disk, Thorn Disk, Bramble Disk, Frost Disk, Glacier Disk, Arc Disk, Pulse Disk), same glyphs, and must pass `content_check`'s item-name width check (96 px). If one fails the width check, shorten that word and record a `Ruling:`. Box lines that name a disk are at most 28 characters.
- Each move reaches at least 6 raisable learners (ids 1-65) by the learner rule over the disc. No move has a `learners` list.
- Effects and animations are `stock:move/<key>` only. dw.moves ships no `.efe` and no disc bytes. Icons are our own synthetic 16x16 TIMs, drawn by `gen_moves.py`.
- Package: `mods/preloaded/packages/dw.moves/1.0.0/`, holding `manifest.toml` and `moves-pack/` (pack id `dw.moves`). The target is `game_id = "SLUS-01032"` only, with no `disc_sha256`. Feature `moves`, `hidden = true`, `default_enabled = false` (P2). Resource `pack`, `default = "moves-pack"`. Never use `[[dependency]]`.
- Every map manifest gains `[[requirement]] feature = "<glade|factory|market>"`, `package = "dw.moves"`, `requires_feature = "moves"`. Every map `pack.toml` gains `[[depends]] id = "dw.moves"`.
- Manifests and map folders change only through their generators, and `--check` must pass for `gen_moves`, `gen_newmap`, `gen_factory` and `gen_market`. The map generators import the disk and move keys from `gen_moves.py`.
- Every new or regenerated payload file gets its sha256 in `tools/verify_setup_package.py` `MOD_PAYLOADS`. DEVELOPING.md's payload list and count follow (the count is already stale: 46 files, not 35).
- `tools/check_tracked_assets.py` allows `.tim` files only under `mods/preloaded/packages/dw.moves/*/moves-pack/items/<n>/icon.tim`, besides today's paths. This gets a case in `test_check_tracked_assets.py`.
- The legacy script references (`gen_newmap.boss_script`, `gen_factory.dg_script`, `gen_market.dg_script`) keep their pinned hashes, as proof of what the DLL package shipped. The new folder bytes are asserted section by section: every section Phase C does not touch equals the legacy bytes, and each touched section (the boss talk, the arrival, bmbr1's talks) equals a `content_check script --packs` compile of an explicit expected snippet held in the test.
- `tools/test_circuitry.py` keeps only its art checks (`screen.map`/`.tfs` skeletons). Task 1 drops its `map.toml`, `script.txt` and `pack.toml` pins and its glade compile, which the generators' `--check` and `test_content_check.py` already guard. It runs in every task's offline checks.
- **Loading dw.moves in a game mode.** A map feature on loads it through the requirement. A mode that stages a folder naming dw.moves keys into `mods/packs` with no map feature on, or that only needs the moves, adds `PKG("dw.moves", "moves")` to its state. Turning the glade on beside `dw.test` clashes on the MAYO03 door, so modes that use `dw.test` never turn the glade on.
- **Commands.** `P` = the Python below. `verify_content.py`, `verify_items.py`, `verify_market.py`, `verify_newmap.py` and `verify_factory.py` take the mode as a positional argument; `verify_moves.py`, `verify_item_effects.py` and `verify_finishers.py` take `--mode`. Check each tool's `--help` before writing a run line.
- After every regenerate, `check_mod_payloads(ROOT, ROOT, <git ls-files mods/preloaded/packages>)` from `tools/verify_setup_package.py` returns `[]`.
- THE INVARIANT (INTERNALS 3.6) holds. `check_mod_collisions.py` and `test_check_mod_collisions.py` pass.
- No game data in the repo (bytes copied from the disc). Game knowledge goes into `docs/GAME.md` with proof tags (`[run <date>: tools/… --mode …, port N]`, `[disc: …, read <date>]`, `[inferred]`).
- Session rules:
  - Runs are silent, through `Game.launch`.
  - One game test chain at a time.
  - `build-debug/mods/state.toml` keeps md5 `9601ce2354f425a964a51923eb474673` (restore it from `build-p2-base/mods/state.toml`).
  - Never delete `build-*/mods/packs`.
  - Commit with explicit paths, never `git add docs`, `-A` or `.`, and end each message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - Leave the dw.core and dw.dw15digimon manifest line-ending diffs and `docs/investigations/` uncommitted.
  - Branch `feat/part9-moves-c`, local only.
- Build: `export PATH="/c/Users/boura/AppData/Local/retcomm/toolchains/cmake-clang-v1/v1.0.14/bin:$PATH" && cmake --build build-debug`. Rebuild before game runs, so the new package is staged into `mods/bundled`.
- Python: `C:/Users/boura/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/Scripts/python.exe`. Always pass an absolute `--build`. Seed: `C:/Users/boura/hdb-world`.
- A battle-state wait waits for state 3 or 2, then state 1 (`talk_fight`, commit 89deee6). Never take the first state 1 as the fight.

### The move set

E is the stock move whose effect it plays, A the stock move whose animation it borrows. "n" is the number of raisable learners (`moves.md` §3-§4 and `factory.md` §3, checked with `content_check --disc`). Prices are each disk's `item.toml` price.

| Key | Name | Element | E (effect) | A (animation) | power / mp | learn | n | Source, price |
|---|---|---|---|---|---|---|---|---|
| ember_volley | Ember Volley | fire | magma_bomb | spit_fire | 200 / 34 | 0 0 0 | 10 | shelf 3000 |
| sunflare_lance | Sunflare Lance | fire | prominence_beam | red_inferno | 420 / 66 | 0 0 0 | 10 | shelf 6000 |
| rapid_jab | Rapid Jab | battle | sonic_jab | dynamite_kick | 150 / 22 | 0 0 0 | 14 | shelf 3000 |
| meteor_fist | Meteor Fist | battle | megaton_punch | buster_dive | 480 / 78 | 0 0 0 | 16 | MetalEtemon haul, 9000 |
| static_tempest | Static Tempest | air | megalo_spark | static_elect | 450 / 72 | 0 0 0 | 12 | Machinedramon haul, 9000 |
| gale_spiral | Gale Spiral | air | spinning_shot | wind_cutter | 210 / 36 | 0 0 0 | 12 | shelf 3000 |
| thorn_barrage | Thorn Barrage | earth | danger_sting | poison_powder | 170 / 28 | 0 0 0 | 9 | shelf 3000 |
| bramble_snare | Bramble Snare | earth | green_trap | charm_perfume | 400 / 70 | 0 0 0 | 7 | glade haul, 9000 |
| frost_burst | Frost Burst | ice | winter_blast | giga_freeze | 150 / 42 | 0 0 0 | 14 | shelf 3000 |
| glacier_lance | Glacier Lance | ice | giga_freeze | ice_statue | 380 / 60 | 0 0 0 | 10 | shelf 6000 |
| arc_cannon | Arc Cannon | mech | all_range_beam | megaton_punch | 540 / 108 | 16 13 0 | 8 | shelf 9000, factory M1 |
| pulse_driver | Pulse Driver | mech | pulse_laser | metal_sprinter | 400 / 62 | 40 30 22 | 8 | shelf 9000, factory M2 |

Write the stock keys exactly as `content_check stock-keys` prints them. If a key above differs, use the printed one and say so in the report.

## Review Focus

1. **A player who learned dw.moves moves turns every map mod off, saves, and later turns one back on.** The moves must come back learned and equipped, and the save must play in between. Pinned by Task 2's `dwmoves_off` mode.
2. **A haul with a full bag.** The disk adds a ninth kind. With 8 free slots, the whole haul is refused, the box names the exact count, and the next win with room pays it all, the disk included. Pinned by Task 4's `catchup` and the updated haul modes.
3. **A pre-Phase C save that already took a haul arrives with a full bag.** It gets a bag-full box, no flag is set, and the disk comes on a later arrival with room, exactly once. Pinned by Task 4's `catchup` mode.
4. **A non-learner buys and uses a disk.** The use is refused, the disk is kept, and it sells back for half its price. Pinned by Task 5's `shelf` mode.
5. **The DW 1.5 edition's generated pack folder loads beside dw.moves and the three map folders with no problems.** Pinned by Task 1's `MovesPack.test_loads_beside_dw15`, which builds the 1.5 folder into a temp dir with `content_check convert-dw15 <tmp> --disc DISC --dw15 DW15` (skipped only when either image is missing).

---

### Task 1: dw.moves exists, ships, and loads exactly when a map mod is on

**Files:**
- Create: `tools/gen_moves.py`, `mods/preloaded/packages/dw.moves/1.0.0/manifest.toml`, and `mods/preloaded/packages/dw.moves/1.0.0/moves-pack/` (`pack.toml`, 12 `moves/<key>/move.toml`, 12 `items/<key>_disk/{item.toml,icon.tim}`). All of them are written by the generator.
- Modify: `dw_content.cpp:997-1013` (add `psx_mod_resource_path("dw.moves", "moves", "pack", ...)` to `extras`, and update that comment).
- Modify: `tools/gen_newmap.py`, `tools/gen_factory.py` and `tools/gen_market.py` (the `[[requirement]]` in their manifests and `[[depends]]` in their `pack.toml`), then regenerate the three packages.
- Modify: `tools/check_tracked_assets.py`, `tools/test_check_tracked_assets.py`, `tools/verify_setup_package.py` (`MOD_PAYLOADS`), `DEVELOPING.md:173-180`.
- Modify: `tools/test_circuitry.py` (drop the non-art pins and the glade compile, see Global Constraints).
- Test: `tools/test_content_check.py` (a new class `MovesPack`, plus `dw.moves` added to the "loads beside" tests at `:5015-5024` and `:5148-5158` and to the `packs(tmp)` helpers), and `tools/verify_content.py` (a new mode `dwmoves_load`).

**Interfaces:**
- Produces, in `tools/gen_moves.py`:
  - `MOVES: list[dict]`, the table above. Each entry has the keys `key`, `name`, `element`, `effect`, `animation`, `power`, `mp`, `learn` and `numbers_from`. `numbers_from` is the stock key the copied numbers come from, the same as `effect`.
  - `COPIED: dict[str, dict]`, the literal copied numbers per effect key.
  - `disk_key(move_key: str) -> str`, which returns `"dw.moves:item/<key>_disk"`.
  - `move_key(key: str) -> str`.
  - `HAUL_DISK = {"glade": "bramble_snare", "factory": "static_tempest", "market": "meteor_fist"}`, `SHELF: list[str]` (the other 9 keys, in table order) and `FACTORY = {"M1": "arc_cannon", "M2": "pulse_driver"}`.
  - `icon_tim(element: str) -> bytes`, which returns 192 bytes in the `icon_tim` format of `test_content_check.py:459`: one disk shape in a palette per element.
  - `main()` with `--check`, which builds in memory and compares to the committed files, as `gen_factory.py` does.
- Consumed by Tasks 3-5: `disk_key`, `move_key`, `HAUL_DISK`, `SHELF` and `FACTORY`.

- [ ] **Step 1: Write the failing offline tests** in `tools/test_content_check.py`, class `MovesPack`:
  - `test_generator_check`: `gen_moves.py --check` exits 0.
  - `test_loads_clean`: `content_check check <empty packs dir> --pack <moves-pack> --disc <bin>` (the form the beside tests use) has exit code 0 and no stdout lines.
  - `test_every_move_reaches_six_raisable`: map the `learners:` lines on stderr to ids with `content_check stock-keys`, and assert at least 6 ids in 1-65 per move. Also assert each move's count equals the table's `n`.
  - `test_two_per_element_except_filth`: the element counts are fire, battle, air, earth, ice and mech, 2 each, and filth 0.
  - `test_names`: every move name matches `^[A-Za-z0-9 .,!?-]{1,14}$`, every disk name is `<first word> Disk` with the same glyphs, and `content_check` reports no item-name width problem.
  - `test_copied_numbers_match_the_effect_row` (with the disc): each move's distance, range, iframes, flags, accuracy, status and status_chance equal its E row's.
  - `test_prices`: shelf disks cost 3000, 6000 or 9000 as in the table, the haul disks cost 9000, every disk's `merit_price` is 0, and no disk has `sold_at`.
  - `test_all_four_folders_load_together` (with the disc): dw.moves plus the glade, factory and market folders, exit code 0 and no output.
  - `test_loads_beside_dw15`: the same plus a 1.5 folder built into a temp dir with `content_check convert-dw15` (Review Focus 5).
  - `test_icons_are_synthetic`: every `icon.tim` equals `icon_tim(element)`.
  - Guard each disc test with `@unittest.skipUnless(os.path.isfile(DISC))`, as `:5607-5621` does.

- [ ] **Step 2: Run them.** `P tools/test_content_check.py MovesPack -v`. Expected: they fail, with no module `gen_moves` / no folder.

- [ ] **Step 3: Implement `tools/gen_moves.py`, and generate the package.**
  - Each `move.toml` follows `packs/dw.test/moves/frost_spit/move.toml`'s field order.
  - Each `item.toml` follows `packs/dw.test/items/frost_disk/item.toml`, with these values: `use = "field"`, `droppable = true`, `sort = "disk"`, `merit_price = 0`, the description `"Teaches <Move name>."`, and one `[[effect]] type = "teach"`.
  - The manifest copies dw.core's header and target shape, with P2's feature values. Its description says it loads with the Hidden Glade, the Abandoned Factory and the Black Market.

- [ ] **Step 4: Add the `extras` line** in `dw_content.cpp`, the requirement and depends lines in the three map generators, and regenerate the map packages. Their `--check` must then pass. Update `check_tracked_assets.py` with its test case, `test_circuitry.py`, `MOD_PAYLOADS` and DEVELOPING.md.

- [ ] **Step 5: Run the offline suite.** `P tools/test_content_check.py -q`, `P tools/test_circuitry.py`, `P tools/test_check_tracked_assets.py`, `P tools/check_mod_collisions.py`, `P tools/test_check_mod_collisions.py`, `P tools/gen_content_core.py --check`, and the four generators' `--check`. Expected: all OK.

- [ ] **Step 6: Write and run the game mode `verify_content.py dwmoves_load`** (no `dw.test` installed). It asserts both of these, and must fail before the build and pass after:
  - with all map mods off: no `pack dw.moves 1.0.0` line in the content report, no implicit-activation line in the game log, and `moves count 58 pages 1`;
  - with the glade on: the game log has `mod feature dw.moves/moves activated implicitly (required by dw.newmaps/glade)`, the report has `pack dw.moves 1.0.0` and all 12 `dw.moves:move/…` and 12 `dw.moves:item/…` keys, the moves list counts 70 (`moves count 70`), the glade folder loads, and `content item give dw.moves:item/ember_volley_disk 1` binds a slot and puts it in the bag.

  Rebuild first. Then re-run `verify_moves.py --mode parity` and `verify_items.py parity` unchanged. Expected: PASS, and the state.toml md5 holds.

- [ ] **Step 7: Commit.** Add every file by explicit path, with the message `moves: dw.moves, the port's own moves, loads with the map mods`.

### Task 2: every dw.moves move is cast and hits in a real fight

**Files:**
- Modify: `tools/verify_moves.py` (new modes `dwmoves_cast` and `dwmoves_off`).
- Modify, if a move fails: `tools/gen_moves.py`, swapping in a fallback pair from the `moves.md` §4 table for the same element. Regenerate, and update `MOD_PAYLOADS`.
- Modify: `docs/GAME.md` (cast facts with run tags).

**Interfaces:**
- Consumes `gen_moves.MOVES` and `move_key`. It reuses Phase A/B helpers: `content move teach`, the equip helpers, `learn_fight`/`talk_fight` and the damage-event counters.

- [ ] **Step 1: Write the `dwmoves_cast` mode.** Its state adds `PKG("dw.moves", "moves")` (no map feature, see Global Constraints). This is a characterization proof: it can't fail first, and its value is the cast evidence. For each move:
  - pick one raisable learner, a Rookie where the table's learners hold one, from `content_check`'s `learners:` line, and force it as the partner;
  - teach and equip the move, then fight a field battle;
  - assert that the partner cast the move's lent L (`usedMoves`), at least one damage event lands on the foe, no failed lend happens (`content.move.lend_failed` unchanged), and the battle ends and control returns.

  Batch moves that share a learner into one fight. Andromon covers meteor_fist, arc_cannon and pulse_driver. Log `MEASURE <key>: partner <id>, hits N`.

- [ ] **Step 2: Write the `dwmoves_off` mode** (Review Focus 1).
  The loadout is pinned as `save_equipped` pins it: Agumon with stock moves in slots 0 and 2 and `ember_volley` in slot 1, so slot 1 reads 0xFF at rest (no Ruling M9 fill).
  1. With `PKG("dw.moves", "moves")`: teach and equip, then save.
  2. Relaunch without it (dw.moves inactive): the game plays, slot 1 reads 0xFF, and the record still holds the `moves_learned` and `moves_equipped` lines. Save again.
  3. Relaunch with it: the move is learned again and equipped in slot 1.

- [ ] **Step 3: Run both** (the build is current from Task 1). Expected: `dwmoves_off` fails before its code exists; both PASS after. A move that never hits or that hangs is swapped for a fallback pair: record a `Ruling:` in the report, then re-run that move.

- [ ] **Step 4: Add a GAME.md note** (a short paragraph in the moves section), with run tags. It covers which borrowed melee animations fire which ranged or wide effects (for example, Megaton Punch's pose with All Range Beam).

- [ ] **Step 5: Commit** the tool, GAME.md, and any generator or payload change, with the message `moves: every dw.moves move cast and hit in a fight`.

### Task 3: the Abandoned Factory's machines fight with dw.moves' mech moves

**Files:**
- Modify: `tools/gen_factory.py`, then regenerate `afac2`-`afac4` `map.toml`. `screen.map`, `script.txt` and the sections must stay byte-identical.
- Modify: `tools/verify_setup_package.py` (the afac2-4 map.toml hashes).
- Test: `tools/test_content_check.py` `FactoryFolder` (add dw.moves to `packs()` and to the beside test, plus a `map-moves` byte check); `tools/verify_moves.py` (new mode `factory_learn`); `tools/verify_factory.py` (re-run `fights` and `boss`).

**Interfaces:**
- Consumes `gen_moves.FACTORY` and `move_key`.

The loadouts are pinned, in slot order (a record's finisher stays at index 3; Guardromon's slot 3 is empty today).

| Enemy | `moves` |
|---|---|
| Guardromon (afac2 regulars) | prominence_beam, megaton_punch, all_range_beam, **arc_cannon** |
| Mamemon 137 (afac3 regulars) | megaton_punch, buster_dive, **pulse_driver** (for metal_sprinter), smiley_bomb |
| Megadramon 172 (afac3 guardian) | **arc_cannon** (for megaton_punch), giga_freeze, dg_dimension, genoside_attack (critic Q5's slot choice: the trial dropped DG Dimension instead) |
| Machinedramon (afac4 boss) | megaton_punch, thunder_justice, **arc_cannon** (for all_range_beam), infinity_cannon |
| Giromon (afac2 guardian) | unchanged |

Stock keys as `content_check stock-keys` prints them. `factory.md` §5's trial loadouts passed with the disc for Guardromon and Machinedramon; Mamemon and Megadramon differ from the trial, so Step 1's offline load test is their proof.

- [ ] **Step 1: Write the failing tests.**
  - Offline: `FactoryFolder.test_machines_name_the_mech_moves`. The built `map.toml`s hold the `moves` lines above, and `content_check check` over dw.moves plus the factory with the disc exits 0 with no output.
  - Offline: extend `check_cast`'s MP rule to pack moves' `numbers.mp`. A test feeds it pulse_driver with mp 87 on Mamemon 137 and expects a failure, then the real numbers and expects none.
  - Game: `verify_moves.py --mode factory_learn`, with the factory on, guaranteed odds (the limit word set to 1, as `learn_gameplay` does) and Andromon (40) as partner, all of Andromon's stock moves learned first so arc_cannon is the only candidate.
    - Bind AFAC2 and fight the first Guardromon pair.
    - Assert both foes share one lent L for arc_cannon, it is cast with damage, and the win teaches arc_cannon, with an end-box line naming "Arc Cannon".
    - Negative: with Devimon (no mech special) as partner, arc_cannon's learned-extra bit stays 0 and no "Arc Cannon" line appears.

- [ ] **Step 2: Run them.** Expected: the offline tests fail on the missing `moves` lines, and `factory_learn` fails because nothing is learned.

- [ ] **Step 3: Implement** the `moves` lines in `gen_factory.map_toml` from `FACTORY`, then regenerate. `--check` must pass, `screen.map` and `script.txt` must be unchanged, and the MP rule must hold.

- [ ] **Step 4: Run the checks.**
  - The offline tests, `test_circuitry.py`, `gen_factory.py --check` and `fight_sim --factory`. Note in the report that `fight_sim` can't see pack moves, so the balance is argued from the numbers' closeness: arc_cannon 540/108 against All Range Beam 573/110 and Megaton Punch on Megadramon (against gen_factory's guardian claim at `:242-245`), and pulse_driver 400/62 against Metal Sprinter's slot.
  - The game modes `factory_learn`, then `verify_factory.py` `fights` and `boss`, which check the effect heap holds with a fourth effect on AFAC2. If AFAC2's fight runs out of effect heap, put arc_cannon in place of Guardromon's All Range Beam (slot 2) instead of slot 3, and record a `Ruling:`.
  - Expected: all PASS.

- [ ] **Step 5: Commit**, with the message `maps: the factory's machines fight with dw.moves' mech moves`.

### Task 4: the hauls add a rare disk, and saves that took a haul catch up

**Files:**
- Modify: `tools/gen_newmap.py` (glade), `tools/gen_factory.py` (afac4) and `tools/gen_market.py` (bmhd4 and the bmbr1 **arrival only**), then regenerate the three packages.
- Modify: `tools/newmap_engine.py`, only if its Python twins need a pack item. Offline, a pack item is item 128.
- Modify: `tools/verify_setup_package.py` (the script hashes).
- Test: `tools/test_content_check.py`:
  - `MapScript.test_glade_script_is_the_generators_boss_script`: it now runs with `--packs` and dw.moves beside, keeps the legacy hash on `boss_script`, and asserts the listed difference;
  - `FactoryFolder.test_scripts_compile_to_the_shipped_scripts` and `MarketFolder`'s, with `HAUL_SCRATCH_AT` re-derived for 9 kinds;
- Test: `tools/verify_newmap.py` (`reward`), `tools/verify_market.py` (`boss`), `tools/verify_factory.py` (`boss`), each resolving the disk's bound value at run time. A new mode `catchup` in `tools/verify_maps.py`, or in whichever of the three tools has the save helpers; the report says which. For the factory, `NO_ARRIVAL_CLEAR` no longer holds (AFAC4's arrival is not a bare END).
- Test: every existing mode that enters BMBR1 or BMHD4 (or the glade, AFAC4) with the haul trigger set meets the catch-up box. In each (`verify_market.py market` and all its cases, `spike` and its siblings, `old_card`, `old_card_room`, `item_ultimates`; `verify_newmap.py` and `verify_factory.py` modes that warp in with the trigger set), either dismiss the box and expect the disk (on `old_card`: assert it, that is Review Focus 3's real path), or set the map pack's `boss_disk` flag first through the test build's flag verb or a `FLAG_BITS` poke from the layout.
- Modify: `docs/GAME.md` (rows 629-631, `:1048`, `:1358-1360`).

**Interfaces:**
- Consumes `gen_moves.HAUL_DISK` and `disk_key`. Each generator keeps the disk as its own constant (`DISK`), never inside the stock-id tables `HAUL`, `REWARD` or `HAUL_ITEMS`.

The script design (`hauls.md` §6), per boss screen. N is 630 for the glade, 629 for afac4 and 631 for bmhd4. F is the map pack's own flag `boss_disk`, a final name: renaming it later forgets it.
- **Win path:** right after `battle` (or `fight boss_0`), `if not trigger N` / `set flag boss_disk` / `endif`. Then the `reward flag N items …` line gains `, <DISK> 1`.
- **Paid text:** the glade gets explicit `text paid` lines (no default text that prints item names). The factory and the market each gain a paid line that names the disk. Every line is at most 28 characters.
- **Arrival:** the `section arrival` catch-up from `hauls.md` §6(b), exactly, with `set trigger 0` before `give`. It goes into the glade, afac4, bmhd4 and bmbr1. bmhd4 and bmbr1 share dw.market's one flag, so the disk can't be paid twice.

- [ ] **Step 1: Measure the arrival first.** Use `verify_maps.py`'s `pack_copy(tmp, script=...)` (a `dw.test` copy, not the glade feature) with `PKG("dw.moves", "moves")` in the state; give its arrival a `say` plus a `give item dw.moves:item/bramble_snare_disk 1`. Run it once and read the bag and the box.
  - If an arrival `give` doesn't work in the port, move the catch-up to the top of the boss's talk section (on the market, inside the goon's and MetalEtemon's talks, before the `service` case), and record a `Ruling:`.

- [ ] **Step 2: Write the failing tests.**
  - The offline byte tests above, section by section (Global Constraints): untouched sections equal the legacy bytes, touched sections equal the compiled expected snippets.
  - Game: `reward`, `boss` and `boss` now expect the disk in the bag, `need` = 9 / 9 / 8 kinds, and a refusal at 8 / 8 / 7 free slots that leaves the bag unchanged.
  - Game: `catchup`, run per boss on a card with N set and F clear:
    - arriving gives exactly one disk and sets F;
    - arriving again gives nothing;
    - with a full bag: a box, no change and F clear, then the disk arrives on a later visit with room;
    - a new save that wins the haul has exactly one disk after any number of arrivals.

- [ ] **Step 3: Run them.** Expected: FAIL (old bytes, no disk).

- [ ] **Step 4: Implement** in the three generators, regenerate, and update the payload hashes. All four generators' `--check` must pass.

- [ ] **Step 5: Run the checks.** The offline suite, `test_circuitry.py`, and the game modes `verify_newmap.py reward`, `verify_market.py boss`, `market` (all cases), `spike`, `old_card`, `old_card_room` and `item_ultimates`, `verify_factory.py boss`, and `catchup` for each of the three bosses. Expected: all PASS, and the md5 holds.

- [ ] **Step 6: Update GAME.md** (haul contents, kinds and counts, the flags; tag the catch-up facts with their runs), then commit with the message `maps: the hauls add a Tech Disk; saves that took one catch up`.

### Task 5: the Tech Disk shelf in the Black Market back room

**Files:**
- Modify: `tools/gen_market.py` (`map_toml`: one `[[shop]] name = "disks"`, its goods being `gen_moves.SHELF`'s disks, with no `price`; `script_txt`: talk 5, the goon, keeps his hint `say`, then `choice "Tech Disks" "Leave"`; talk 6, MetalEtemon, becomes `choice "Evolve" "Tech Disks" "Leave"`, where case 1 is `service market_evolution`, case 2 is `shop disks` and case 3 is empty). Then regenerate dw.newmaps.market.
- Modify: `tools/verify_setup_package.py` (the bmbr1 hashes), and the market's launcher description, which `gen_market` writes.
- Test: `tools/test_content_check.py` `MarketFolder` (rewrite the bmbr1 section pins at `:5182-5188`); `tools/verify_market.py`: `Spike` takes an explicit `menu=` argument (default `None` skips the step; the market modes pass the "Evolve" row, which `gen_market.main()` writes into `spec.json`), because `verify_maps.py service` reuses `Spike` on a bare `service`; plus a new mode `shelf`.

**Interfaces:**
- Consumes `gen_moves.SHELF` and `disk_key`. It owns bmbr1's talk sections; Task 4 owns its arrival.

- [ ] **Step 1: Write the failing tests.**
  - Offline: `MarketFolder.test_back_room_shelf`. The bmbr1 `map.toml` has shop `disks` with exactly the 9 shelf disks. Sections 5 and 6 compile to a choice holding `shop` and `service`. Loading beside the glade and the factory with dw.moves gives no output (no price warnings).
  - Game: `verify_market.py shelf`, on a card with 631 clear:
    1. Talk to the goon and choose "Tech Disks": pstat 46 = 1 while the list is up, and the list is exactly the 9 disks with their prices.
    2. Buy `frost_burst_disk` as Betamon (a learner): the purse drops 3000. Use it: the move is learned.
    3. Buy `arc_cannon_disk` as Betamon (not a learner). Using it is refused and the disk is kept (Review Focus 4). Selling it pays 4500.
    4. With 631 set, MetalEtemon's menu opens both "Evolve" (the existing picker) and "Tech Disks".
  - Game: the existing `verify_market.py` modes `market` (all cases, `refusals` and `pending_paid` among them), `spike`, `old_card` and `old_card_room` pass through the new menu step.

- [ ] **Step 2: Run them.** Expected: FAIL (no shop, no menu).

- [ ] **Step 3: Implement** in `gen_market.py`, regenerate (`--check` must pass), and update the payload hashes.

- [ ] **Step 4: Run the checks.** Run `gen_market.py --build <abs build-debug>` first, so `spec.json` carries the menu rows. Then the offline suite, then `verify_market.py` `shelf`, `market`, `spike`, `old_card`, `old_card_room` and `boss`, then `verify_maps.py service`. Expected: all PASS.

- [ ] **Step 5: Commit**, with the message `maps: a Tech Disk shelf in the Black Market back room`.

### Task 6: docs, spec write-back, and the sweep

**Files:**
- Modify `README.md`:
  - a Mods table row for dw.moves, which loads with the three map mods;
  - the haul lines at `:118` and `:199-202`;
  - `:112`, and `:374` if P2's fallback was taken.
- Modify `CHANGELOG.md`, the `## Unreleased` section:
  - a "**New: …**" entry naming the 12 moves, the shelf, the hauls, the catch-up and the factory;
  - the line "Save states made before this update are not offered … memory cards are not affected", scoped to players with a map mod on (P2);
  - no VERSION change.
- Modify `docs/CONTENT.md`:
  - the Moves heading at `:790` says Phases A-C are built;
  - `dw.moves` goes in the Keys list at `:196`;
  - a short "The port's own moves" subsection: the table's names, how to get each, and P2's note for modders (copy a move rather than name dw.moves keys, which load only beside a map mod);
  - `:857-861` (the page label shows once dw.moves loads);
  - `:1827-1838` (the glade script quote is no longer "the bytes the glade shipped with");
  - Services gets the shelf menu.
- Modify `docs/INTERNALS.md`:
  - a "Part 9 Phase C" entry: package, requirement, generator, catch-up, shelf;
  - 3.6 names dw.moves;
  - the haul notes at `:500-508` (also correct the stale "sector" remark: the limit is 0x4000 B) and `:915`.
- Modify `docs/GAME.md`: any facts that Tasks 2-5 left untagged.
- Modify `docs/superpowers/specs/2026-12-09-moves-from-files-design.md`, under a "Phase C rulings (written back …)" heading as Phase B did: P1-P7, every `Ruling:` recorded in Tasks 1-5, the factory loadouts, the bmbr1 catch-up (an extension of M6), an Intent note that the port's moves arrive with the map mods, and a note that the spec's example pair (Winter Blast on Spit Fire) reaches only 3 learners.

- [ ] **Step 1: Write the docs.** Then run `P tools/test_content_check.py -q` (a test ties CONTENT.md, the `content new` template and the example fixture together), `P tools/verify_setup_package.py` if it has an offline mode, and the four generators' `--check`.

- [ ] **Step 2: The sweep, one chain, silent.**
  - Tasks 1-5's modes.
  - Plus the Phase A/B regressions that touch packs: `verify_moves.py` (every mode, `parity` included), `verify_item_effects.py` (all), `verify_finishers.py` `lend` and `lend_vs`, `verify_versus.py` (`card`, `match`, `resave`, `reg_moves`, `vs_moves`), `verify_newmap.py` (all), `verify_factory.py` (all), `verify_market.py` (all), `verify_maps.py` (`shop`, `service`, `flags`), and `verify_content.py` (`fight`, `dwmoves_load`).
  - Re-run a failure alone before calling it a regression. Expected: all PASS, and the md5 holds.

- [ ] **Step 3: Commit.** Name each docs file explicitly, with the message `docs: Part 9 Phase C: the port's own moves`. Put the sweep's results in the commit body.
