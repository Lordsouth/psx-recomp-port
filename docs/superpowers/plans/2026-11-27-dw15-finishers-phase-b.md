# Part 3 Phase B: signature finishers and the sleep animation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan
> task-by-task (the execution method is already chosen). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pack Digimon can have its own finisher (effect, name, numbers, damage multiplier) and its own sleep
animation, through new `digimon.toml` fields, and the converter gives the 12 signature 1.5 species and the two 1.5
sleep-quirk species theirs, in normal fights, tournaments, versus and on the Tech screen.

**Architecture:** A per-fight lend. At every `*_initializeEFEEngine` dw.content restores the finisher rows from the
verified disc exe, then lends each pack fighter with a `[finisher]` a free finisher id L in 0x3A-0x6F. It writes
`MOVE_DATA[L]` (numbers), `MOVE_NAMES[L]` (an arena string) and the arena `DIGIMON_DATA` finisher byte = L. At
`*_handleEFEFileLoaded` it writes the pack's effect bytes, header id rewritten to 0x100+L, over the slot the stock read
just filled. Teardown restores. A wrap of `*_calculateDamage` applies the multiplier to a lent L only. A scoped lend
around two Tech-screen functions shows the pack finisher there. A partial override of `partnerTickSleep` plays
`sleep_anim`. Every new hook is a `psx_mod_register_function_override` under dw.content, guarded by its function's first
4 words, and declines under 1.5. No guarded patch is added.

**Tech Stack:** C/C++17 (`dw_content.cpp`, new `content/content_finisher.cpp`, `dw_moves.cpp`, `content/*.cpp`), Python 3
tools (`tools/test_content_check.py`, `tools/verify_content.py`, `tools/verify_dw15.py` + its split-out modules,
`tools/gen_content_core.py`, `tools/check_mod_collisions.py`), the TCP debug harness (`tools/dwgame.py`).

**Spec:** `docs/superpowers/specs/2026-11-26-dw15-converter-design.md` (Design A, B "Signature finishers", Phase 2, and
"Phase B amendments"). Measured facts: the git-ignored `.superpowers/sdd/2026-11-26-part3-recon/preflight-b.md`
(Q1-Q11, its hook table and its scripts `scripts/pb_*.py`), plus `findings.md` and `preflight.md`. Read
`preflight-b.md` before any task that cites a Q. It holds 1.5-derived facts. Copy addresses, sizes, index rules and
guard words into code; never copy names, rows or effect bytes into anything committed.

## Facts this plan rests on (measured 2026-11-27, preflight-b)

- **Hooks**, all with 0 guarded patches and no owner unless noted. Each is entered by `jal`/`jalr`, so a function override
  fires both interpreted (cold) and native (warm). Exit and replace hooks do not fire in the interpreter (Q7).
  - `BTL_initializeEFEEngine` 0x8006605C, `STD_` 0x8006E744, `VS_` 0x80064814.
  - `BTL_removeCombatObjects` 0x80058F98, `STD_removeCombatObjects` 0x80060998, `VS__deinitializeStatusEffects`
    0x800F4AA8 (main exe).
  - `BTL_handleEFEFileLoaded` 0x800657EC, `STD_` 0x8006DED4, `VS_` 0x80063FA4. These are reached by `jalr` from the file
    queue: the first overlay override entered that way. In the stock body, `id = ld->moves[-1]`, buffer
    `ld->model->mmdPtr`.
  - `BTL_calculateDamage` 0x8005BEB8, `STD_` 0x80063EA0, `VS_rollAttackOutcome` 0x8005BB24. These hold dw.core patches
    (0x8005BF1C/20, 0x80063F04/08, 0x8005BB78/7C), so they get a wrap that calls the original, plus an ALLOW entry in
    `check_mod_collisions.py`, like `dw.content:bracket`.
  - `partnerTickSleep` 0x800DDA08-0x800DDD03: the `jal startAnimation(partner, 11)` at 0x800DDB30 is sub-state 2 (`src/main/partner.c:303-308`).
  - `drawDigimonMovesText` 0x800BF20C and `renderDigimonMovesView` 0x800BC2E0 (main exe). `STOCK_PROBE` 0x800BC3F0 lies
    inside the latter, unpatched.
  - Do not hook `BTL_loadNextEFEFile`, which is tail-entered. `startAnimation` holds dw.core patches.
  - Guard words: the first 4 words at each overlay address differ between BTL, STD and VS (`pb_guard.py`).
- **Stock tables.** `MOVE_DATA` 0x8012623C (122 rows x 16 B) and `MOVE_NAMES` 0x80126054 (122 pointers). The finisher
  ids are 0x3A-0x70. 0x70 is special: H-Kabuterimon reaches it through `utils2.c:338`, so it is never lent. No package
  patches these rows (`pf_q2c`). No stock row has a non-zero byte 14 or 15.
- **Pristine source.** `content_stock_from_iso` already reads `SLUS_010.32` from the verified disc at activation
  (`dw_content.cpp:~810`, `content_stock.cpp:134-160`). `initializeHeap` runs once per boot. US has no mid-fight reset.
  A savestate loaded mid-fight can lose the lend record while the RAM rows stay lent (Q4, Q8).
- **Fight exits.** Every BTL, STD (per round) and VS exit passes the restore point. Only a savestate load or a rewind
  skips it (Q8).
- **EFE.** The header is 13 i32. `effectId` at +0x30 must equal the requested id, or `*isLoaded = -3` and the rest of the
  fight's list never loads (Q3). The 12 converted effects need only that word rewritten (Q3).
- **Names.** All four fight name sites read `MOVE_NAMES[entityGetTechFromAnim(...)]`. A pointer to an arena string
  covers them (Q5). The Tech screen shows the finisher's name, power, range and status icon, not MP (Q5).
- **Multiplier (Q9).** 1.5's helper does `damage *= max(1, row.b15 ?: (remap two-hit ? 2 : 1))`, then `max(1, ...)`, and
  the caller caps at 9999. It gives Growlmon x2 and the row-112 user (Gatomon) x3.
- **The 12 converted species (Q2)** are all level 3-4. Six use a stock numbers row (58, 69, 86, 92) and six use 1.5-only
  rows (108, 110, 112). Each name is at most 15 bytes and every byte is a drawable glyph. The effect is EFEDAT file
  178+slot, read through 1.5's file table. Every model has an entry for its finisher animation. No animation entry is
  missing among the 42 Digimon.
- **Arena.** The layout ends at 0x231D0 of 0x28000. A table appended at the end of `REST` (`gen_content_core.py:75-87`)
  moves no earlier offset, so the `dw.core` manifest is unchanged.
- **Tools.**
  - `verify_content.py` has `fight`, `land_moves`, `force`, `equip_moves`, `slot_run`/`bind`, and the cold/warm phase
    switch (debug `overlay_native_off` / `overlay_native_on`, as `perf` uses at `:3629`).
  - `verify_dw15.py` (1,244 lines) needs splitting before new modes go in.
  - `dw_hook_count.h` `DW_HOOK_COUNT(name)` exposes counters to the harness.

## Global Constraints

These are Phase A's, carried verbatim from `.superpowers/sdd/2026-11-26-dw15-converter-phase-a/global-constraints.md`,
with these Phase B changes:
- **New owners are allowed for exactly the functions in "Facts: Hooks".** Each has one owner, under `dw.content:`.
- The three damage wraps are the only new ALLOW entries. Each is a wrap that calls the original.
- **The `dw.core` manifest and the `dw.dw15digimon` manifest do not change.** If a task finds it must change either one,
  stop and report.
- **Stock stays stock.** With no pack declaring `[finisher]` or `sleep_anim`, no Phase B hook writes guest memory: the
  finisher rows stay pristine and every existing verify suite is unchanged. The toggle-off `mod_plan` equals
  `build-p2-release`'s (`verify_dw15.py toggle`).
- **Netplay and savestates.** L depends only on guest state: fighter order and move lists. The lend record lives in the
  arena. No host time, no host randomness and no pointer value reaches guest memory.
- **No cap.** Any number of pack Digimon may declare finishers. A fight lends up to 4 at once (`fighter[4]`). At least 50
  ids are always free.
- Every game run is silent. One game at a time. Restore `state.toml` (md5 `9601ce2354f425a964a51923eb474673`). Leave no
  `build-debug/mods/packs` and no `build-debug/mods/generated`.
- On a WinError 10060 debug-connection drop, rerun once on a fresh port and record both runs. Never add retry code.

## Review Focus

1. **A fight that ends in an unusual way leaves no lent row behind.** Expected: after win, lose, flee, each tournament
   round, a versus result, and a savestate loaded mid-fight followed by the next fight, rows 0x3A-0x70 of `MOVE_DATA`
   and `MOVE_NAMES` equal the disc exe's, and every pack row's finisher byte equals its `stand_in`.
   Test: Task 2 `lend` (win/lose/flee, savestate), Task 3 `lend_std`/`lend_vs`.
2. **Two pack finishers in one fight, and a stock fighter whose own finisher is a low id.** Expected: two different Ls,
   neither in any fighter's move list. The stock fighter's finisher keeps its own numbers, name and effect. Each pack
   fighter's effect slot holds its own bytes. Test: Task 3 `lend_two`.
3. **The other effects of the same fight still load.** Expected: every EFE slot in the fight's list ends loaded
   (`isLoaded` 0, none at -3), and regular moves land. Test: Task 2 `lend` (all slots loaded).
4. **A savestate made inside a fight, loaded later in the same fight.** Expected: the finisher still plays the pack
   effect and its numbers, because the arena record and the RAM rows come back together. Test: Task 2 `lend`
   (savestate step).
5. **Cold start.** Expected: every Phase B override fires with native overlay code off and with it on. The counts are
   recorded per phase. Test: Task 2 `lend --cold`, Task 9 sweep (`finishers12` in both phases).

---

### Task 1: Harness ready for fight work

**Files:**
- Modify: `tools/verify_dw15.py` (split), `tools/verify_content.py` only if a shared helper must move
- Create: `tools/dw15_verify_modes.py` (or a name of your choosing; one module per group of modes)
- Test: the existing modes

**Interfaces:**
- Produces:
  - `verify_dw15.py` keeps its CLI and every mode name, including `--roster`, under 700 lines.
  - Shared helpers live in one importable module that later tasks' new modes use.
  - Phase B's new modes go in a new `tools/verify_finishers.py` with the same CLI conventions: `--port`, `--build`,
    `--seed`, `--dw15`, `--roster`. Task 2 creates it.

- [ ] **Step 1:** Split `verify_dw15.py`. Pure moves: no assertion changes. Remove the duplicates the Task 11 review
      named: `DW15_MMD_NAMES`/`DW15_SKELETONS` and the file-table walk now import from `dw15_scratch`. The
      `run_evolve_15` wait loop becomes one helper, and `dw15_species` is read once.
- [ ] **Step 2:** `levels_fight` level 5: equip only regular moves the species can cast at its MP (Q2, the 216 note), so
      the run never sits on the 360 s timeout.
- [ ] **Step 3: Phase B input, recorded only.** Force 216's move 45 (anim 47) as a command in the battle room once, and
      record whether it casts and lands. Do not change data.
- [ ] **Step 4: WinError 10060, time-boxed to 1 hour.** Read `dwgame.py`'s connect/timeout path and one failed run's
      evidence. Fix it only if the cause is in the port's own client (for example a socket left open per request or a
      too-short connect timeout), with no retry loop. Otherwise record what you found in INTERNALS §9.
- [ ] **Step 5:** Run `smoke42`, `evolve_15`, `levels_fight`, `toggle` and `thin_slice` on fresh ports. All PASS.
- [ ] **Step 6:** Commit `tools: split verify_dw15; levels_fight casts only castable moves`.

### Task 2: The thin slice: one pack finisher in a normal fight

**Files:**
- Modify: `content/content_schema.cpp` (`finisher` takes a key or a table), `content/content_registry.cpp` (checks),
  `content/content_assets.cpp` (effect bytes, at most 20,480 B, served from the pack), `dw_content.cpp` (fill, `stand_in`
  at rest, activation reads the pristine rows), `tools/gen_content_core.py` (`FINISHER_LEND` 256 B appended to `REST`)
- Create: `content/content_finisher.cpp` / `.h` (the lend, the restore, the BTL hooks)
- Test: `tools/test_content_check.py` (class `Finisher`), `tools/verify_finishers.py` mode `lend`

**Interfaces:**
- Produces:
  - Schema `finisher` is either `"stock:move/<name>"` (unchanged) or a table:
    - `effect`: asset `.efe`, at least 0x34 B and at most 20,480 B;
    - `name`: text, 1-16 bytes, glyph-valid by `content_text`;
    - `numbers`: either `"stock:move/<name>"` with an id in 0x3A-0x70, or an inline table `distance` (i32 >= 0),
      `power` (0-9999), `mp`, `iframes`, `range`, `special`, `status`, `accuracy`, `status_chance`, `flags`,
      `multiplier` (each u8 0-255, `multiplier` omitted = 0);
    - `two_hit`: bool, omitted false;
    - `stand_in`: `"stock:move/<name>"` in 0x3A-0x6F.
    `effect`, `name` and `numbers` are required in a table.
  - `stand_in` resolution, per the spec amendment: explicit, else `numbers` when it is a key, else the stock finisher of
    `effect_type`'s Digimon, else a `content_check` error.
  - `content_finisher_restore(void)`: rewrites every differing row 0x3A-0x70 (16 B) and pointer from the pristine copy,
    and every pack row's finisher byte to its `stand_in`. Idempotent.
  - `content_finisher_lend(const int* fighter_types, int count)`: calls restore first, then lends. L is the lowest id in
    0x3A-0x6F that no fighter's 16-entry move list holds and no earlier lend took, assigned by distinct pack type in
    fighter order. It writes the row, the name pointer (to the arena copy of `name`, NUL-terminated) and the arena
    finisher byte, and records `{L, type, multiplier, flags}` in `FINISHER_LEND`.
  - `content_finisher_effect(int efe_id, uint32_t guest_buf) -> bool`: for 0x100+L of a live lend, writes the pack's
    effect zero-padded to 20,480 B with `+0x30 = efe_id`.
  - Counters `content.finisher.lend`, `content.finisher.restore`, `content.finisher.effect`.
  - Overrides `dw.content:efe_init_btl`, `dw.content:combat_end_btl` and `dw.content:efe_loaded_btl`, each a pre-hook
    that declines.

- [ ] **Step 1: Write failing offline tests** (`Finisher`, synthetic packs):
  - `test_table_ok`: a table with an inline `numbers` and an explicit `stand_in` loads with no problem.
  - `test_key_form_still_valid`: `finisher = "stock:move/..."` is unchanged.
  - `test_effect_too_big`: a 20,481 B effect is refused, and the message names the cap.
  - `test_name_glyphs`: a byte with no glyph is refused. 17 bytes is refused.
  - `test_numbers_range`: `numbers = "stock:move/<a regular move>"` (id < 0x3A) is refused, and `power = 10000` is
    refused.
  - `test_stand_in_default`: there is no `stand_in` and `numbers` is inline. The pack loads when `effect_type`'s Digimon
    has a finisher and is refused (the message names `stand_in`) when it has none.
  - `test_two_hit_default`: an omitted `two_hit` reads as false in `content_check`'s dump.
- [ ] **Step 2: Write the failing game test** `verify_finishers.py lend`:
  - Setup: copy the converted pack's Guilmon (type 184's key; picked by rule, not by name: the level-3 species whose
    finisher uses the 1.5-only row 108) into a scratch pack. Give it a `[finisher]` from the 1.5 image: effect = EFEDAT
    file 178+slot through 1.5's file table, inline numbers and name from the image. Make it the partner and enter the
    battle room against a stock enemy.
  - The lend happened: `content.finisher.lend` >= 1. Row L equals the declared numbers and `MOVE_NAMES[L]` reads the
    declared name. The arena finisher byte is L, and L is in 0x3A-0x6F and in no fighter's move list.
  - The effect is served: `content.finisher.effect` >= 1. The EFE slot for 0x100+L holds the pack bytes, apart from
    +0x30. Every slot of the fight's list ends loaded and none is at -3.
  - The finisher plays (anim 0x35) and the enemy's HP falls during it. A regular move also lands.
  - A savestate made during the fight, then loaded: the finisher still plays and hits.
  - Teardown, for each of win, lose and flee: rows 0x3A-0x70 and their name pointers equal the disc exe's, and the
    partner row's finisher byte equals its `stand_in`.
  - A savestate made mid-fight and loaded after the fight ended: the next fight's lend leaves the rows correct, and the
    one after teardown leaves them pristine.
  - A stock enemy's finisher numbers, name and effect are unchanged.
  - `--cold`: the whole mode runs with `overlay_native_off`, and the counters move.
  - With no pack `[finisher]`: no counter moves and the rows stay pristine.
- [ ] **Step 3:** Run both. Expect FAIL. Implement. Run `Finisher` and all of `test_content_check.py`, then `lend` and
      `lend --cold`, `gen_content_core.py --check` (the dw.core manifest is unchanged; only the layout gains
      `FINISHER_LEND`), `check_mod_collisions.py` (full output: still 2718 patches; the hooked ranges include the three
      new ones), and `verify_content.py parity`. PASS.
- [ ] **Step 4:** Commit `content: a pack finisher table, lent per fight (normal battles)`.

### Task 3: Tournaments, versus and two lends

**Files:**
- Modify: `content/content_finisher.cpp` (STD and VS hooks)
- Test: `tools/verify_finishers.py` modes `lend_std`, `lend_vs`, `lend_two`

**Interfaces:**
- Consumes: Task 2's lend, restore and effect functions.
- Produces: overrides `dw.content:efe_init_std`, `efe_init_vs`, `combat_end_std`, `combat_end_vs`
  (`VS__deinitializeStatusEffects`), `efe_loaded_std` and `efe_loaded_vs`, each a pre-hook that declines.

- [ ] **Step 1: Write failing game tests:**
  - `lend_std`: the pack fighter from Task 2 enters a tournament (the `verify_content.py` cup helper). Rounds 1 and 2
    each lend and restore: counters per round, rows pristine between rounds, and the finisher plays the pack effect in
    round 1.
  - `lend_vs`: a versus fight with the pack Digimon as a card-bound registration (as `verify_content.py versus` does).
    It lends, serves, plays, and restores on the result.
  - `lend_two`: two different pack fighters with `[finisher]` in one battle (a pack enemy set through the slot verbs).
    The Ls differ and neither is in any fighter's list. Each effect slot holds its own bytes, and both rows are pristine
    after. A stock fighter in the same fight keeps its own finisher.
- [ ] **Step 2:** Run. Expect FAIL. Implement. Run the three modes, then `lend` and `lend --cold` again, then
      `check_mod_collisions.py`. PASS.
- [ ] **Step 3:** Commit `content: pack finishers in tournaments and versus`.

### Task 4: The Tech screen

**Files:**
- Modify: `dw_moves.cpp` (two wraps with a scoped lend)
- Test: `tools/verify_finishers.py` mode `tech_screen`

**Interfaces:**
- Consumes: Task 2's lend writer. The scope lends one L for the partner and restores before returning.
- Produces: overrides `dw.content:moves_text` (`drawDigimonMovesText`) and `dw.content:moves_view`
  (`renderDigimonMovesView`), FO_CREDIT_SELF wraps. For a partner without `[finisher]` they call the original
  untouched.

- [ ] **Step 1: Write the failing test** `tech_screen`:
  - With the pack partner, open the Tech screen on the finisher row. During the draw, `MOVE_NAMES[EQUIPPED_MOVES[3]]`
    is the pack name, and the row's power, range and status are the declared numbers. Read them in a debugger hook
    inside the wrapped call, or by the drawn glyph ids as `verify_moves.py` does.
  - After the screen closes, the rows are pristine and `EQUIPPED_MOVES[3]` is the `stand_in`.
  - A stock partner's screen is unchanged: the `verify_moves.py` suite passes.
- [ ] **Step 2:** Run. Expect FAIL. Implement. Run `tech_screen`, `verify_moves.py` and `verify_chart.py`. PASS.
- [ ] **Step 3:** Commit `moves: the Tech screen shows a pack finisher's name and numbers`.

### Task 5: The multiplier

**Files:**
- Modify: `content/content_finisher.cpp` (three wraps), `tools/check_mod_collisions.py` (three ALLOW entries naming the
  wrap and why, like `dw.content:bracket`'s)
- Test: `tools/test_check_mod_collisions.py` (the entries are honoured), `tools/verify_finishers.py` mode `multiplier`

**Interfaces:**
- Consumes: the lend record's `multiplier` and `flags`. `two_hit` gives x2; otherwise `max(1, multiplier)`.
- Produces: overrides `dw.content:damage_btl`, `damage_std` and `damage_vs`. Each calls the original. When the
  attacker's type has a live lend and the move is its L, the result becomes `max(1, min(9999, v0 * mult))`.

- [ ] **Step 1: Write failing tests:**
  - `test_check_mod_collisions.py`: the three ALLOW entries pass. Removing one makes the checker fail, naming that
    function.
  - `multiplier`, in the battle room, damage of the pack finisher versus the same numbers without the multiplier, with
    the defender's stats pinned:
    - `two_hit = true` gives exactly x2 (capped at 9999);
    - `multiplier = 3` gives x3;
    - `multiplier = 0` gives x1;
    - a stock finisher of the same row is never multiplied.
- [ ] **Step 2:** Run. Expect FAIL. Implement. Run `multiplier`, `lend`, `check_mod_collisions.py` (full output) and
      `test_check_mod_collisions.py`. PASS.
- [ ] **Step 3:** Commit `content: a pack finisher's damage multiplier (1.5's x2 and x3)`.

### Task 6: The sleep animation

**Files:**
- Modify: `content/content_schema.cpp` (`sleep_anim`), `content/content_registry.cpp` (check against the model's
  animation count), `dw_content.cpp` (a per-slot byte, or a field read from the registry at the hook), a new override
  in `content/content_assets.cpp` or `content_finisher.cpp`
- Test: `tools/test_content_check.py` (`SleepAnim`), `tools/verify_finishers.py` mode `sleep`

**Interfaces:**
- Produces:
  - Schema `sleep_anim`, an integer 0-255. It must name an existing entry of the model's animation table (a file model's
    own; a stock model's table for a `stock:model/` key). Omitted means stock 11.
  - Override `dw.content:sleep` on `partnerTickSleep` (0x800DDA08). In sub-state 2, for a pack partner with
    `sleep_anim`, it does what stock does but calls `startAnimation(partner, sleep_anim)` through `psx_mod_call_guest`
    with the site's return address 0x800DDB38, sets sub-state 3, and returns as stock does. Every other case declines.

- [ ] **Step 1: Write failing tests:**
  - `test_sleep_anim_ok` and `test_sleep_anim_out_of_table` (synthetic model with N entries; N is refused, N-1 loads).
  - `sleep`: a pack partner with `sleep_anim` is put to bed through the menu (`game_menu.c:2178`). In sub-state 3 the
    partner's playing animation is entry `sleep_anim`'s data. The fade, the save prompt and the wake-up run as stock.
    The same species without the field plays 11. The four other index-11 moments (battle victory) play 11 for both.
- [ ] **Step 2:** Run. Expect FAIL. Implement. Run `SleepAnim`, `sleep` and `check_mod_collisions.py`. PASS.
- [ ] **Step 3:** Commit `content: a pack Digimon's sleep animation`.

### Task 7: The converter writes finishers and sleep animations

**Files:**
- Modify: `content/dw15_convert.cpp` (`DW15_CONVERTER_VERSION` 2; `[finisher]` for the 12, `sleep_anim` for the
  quirk-table species; `pack.toml` written to a temp name and renamed inside `.tmp`), `docs/CONTENT.md` (drop the "sleep
  not reproduced" line)
- Test: `tools/test_content_check.py` (`Dw15Convert`), `tools/verify_dw15.py smoke42`

**Interfaces:**
- Consumes: the schema of Tasks 2 and 6. 1.5's effect remap is at 0x801F07E0 (u16 per type-180: move b9-15, two-hit
  b8, slot b0-7). EFEDAT is read through 1.5's file table, file 178+slot, 10 sectors. The name is the last 16 B of the
  species' MMD. The quirk table is at 0x801F9F80 (types compared, anim 20).
- Produces, for each remapped species:
  - `finisher.efe` (its EFEDAT file, cut to the header's size or 20,480 B);
  - `[finisher]` `effect = "finisher.efe"`, `name` (from the MMD tail), `numbers`, `two_hit` and `stand_in`.
    `numbers` is a stock key when 1.5's row equals the stock row of the same id byte for byte, otherwise inline from
    1.5's row with `multiplier` =
    its byte 15. `stand_in` is Phase A's interim finisher.
  - The 1.5 sleep-quirk species get `sleep_anim = 20`.
  - Species without a remap entry are unchanged from version 1.

- [ ] **Step 1: Write failing tests:**
  - `test_finishers_written`: exactly the remapped species have a `[finisher]` (count read from the image, not
    hard-coded). Each effect's +0x30 still holds 1.5's id (the rewrite happens at serve time). Numbers match 1.5's row,
    and `two_hit` matches the remap bit.
  - `test_sleep_written`: exactly the quirk-table species have `sleep_anim = 20`.
  - `test_version_2_rebuilds`: a version-1 pack is stale and rebuilt.
  - `test_tmp_pack_toml_atomic`: an interrupted `pack.toml` write (simulate by planting a zero-length
    `.tmp/pack.toml.part`) does not block the next conversion.
  - The existing determinism tests still pass.
- [ ] **Step 2:** Run. Expect FAIL. Implement. Run `Dw15Convert` in full, `content_check` on the converted pack (no
      problem), `smoke42`, and `toggle`. PASS.
- [ ] **Step 3:** Commit `content: the converter gives the 1.5 Digimon their finishers and sleep animation`.

### Task 8: A pack Fresh's own `into` comes first

**Files:**
- Modify: `dw_evolution.c` (`dw_evo_choose`, `which == 1`), `docs/CONTENT.md` (the Fresh bullet)
- Test: `tools/verify_dw15.py fresh` (extended), `verify_content.py chooser_parity`

**Interfaces:**
- Produces: for a pack Fresh the candidates are its own `into` entries in list order, then the stock wide row, then
  foreign registry `from` edges in key order. Stock Freshes are unchanged.

- [ ] **Step 1: Write the failing test:** in `fresh`, a second scratch pack whose key sorts before the first, and whose
      Digimon's `from` names `fresh1`. `fresh1` still evolves into its own first `into`.
- [ ] **Step 2:** Run. Expect FAIL. Implement. Run `fresh`, `chooser_parity` (twice, once cold), `slots_evolve` and
      `verify_evoguide.py`. PASS.
- [ ] **Step 3:** Commit `evolution: a pack Fresh's own into comes before other packs' edges`.

### Task 9: Docs and the full sweep

**Files:**
- Modify:
  - `docs/CONTENT.md`: the `[finisher]` table with one complete synthetic example, `sleep_anim`, the multiplier, and
    the at-rest `stand_in`.
  - `docs/INTERNALS.md` §3.6: the lend, restore, serve, multiplier, Tech scope and sleep; §9: close Phase B and list
    Phase C open.
  - `docs/GAME.md`: the EFE header id rule, the multiplier rule (with Gatomon's x3) and the sleep stub, with proof tags.
  - `CHANGELOG.md` Unreleased.
- Test: `tools/verify_finishers.py` mode `finishers12`

**Interfaces:**
- `finishers12` (one boot, the converted pack, toggle on): each species with a `[finisher]` in turn is forced as the
  partner in the battle room. Its finisher plays its own effect (slot bytes = the pack file, apart from +0x30), the
  enemy's HP falls, and the shout reads its name. Rows are pristine after each fight. The game stays alive.

- [ ] **Step 1:** Write and run `finishers12` in both phases (cold, warm).
- [ ] **Step 2:** Write the docs.
- [ ] **Step 3: Full sweep on the final binary**, with a table of ports and results in the report:
  - every offline gate from Phase A;
  - every `verify_dw15.py` mode, including `smoke42 --roster`;
  - every `verify_finishers.py` mode;
  - every `verify_content.py` mode;
  - `verify_chart.py`, `verify_moves.py`, `verify_evoguide.py`, `verify_cups.py`, the roster suites;
  - `verify_setup_package.py` on a fresh stage.
  Afterwards `state.toml`'s md5 is unchanged, and no packs or generated folder are left.
- [ ] **Step 4:** Commit `docs: Part 3 Phase B, signature finishers and the sleep animation`.
