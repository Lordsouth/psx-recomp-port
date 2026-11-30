# Starters (Part 4 Phase A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new game can start with any Digimon marked `starter` (beside Agumon and Gabumon), with its starting move,
stats and lifespan; the converted 1.5 pack marks Veemon, Wormmon, Renamon and Guilmon.

**Architecture:** A starter list opens after Jijimon's questions only when a pack declares a starter; the choice lives
in an arena byte. A wrap of `initializePartner` puts the chosen value in its type argument and applies the move, stats
and lifespan after the original runs; the roster flags' `setDigimonRaised` takes the same value. Nothing changes with
no pack starter.

**Tech Stack:** C++17 (`content/`, `dw_roster_flags.c`), the psxrecomp mod API, Python 3.12 tools, dw_decomp.

**Spec:** `docs/superpowers/specs/2026-11-30-eggs-starters-design.md` (Starters, Fields, The converter).

## Global Constraints

- THE INVARIANT: `initializePartner` (0x800A442C, ends 0x800A4750) holds dw.core retargets (0x800A4528/30, 4594/98,
  45B8/BC, 469C/A0) and the longer-life patch (0x800A45AC): only a wrap that calls the original, with ALLOW entries in
  `tools/check_mod_collisions.py`. `newGameStateMachine` (0x8010C7AC) holds core patches (0x8010C7E8/EC, C964/6C):
  the same. `setDigimonRaised` (0x800FF7F8) is `dw_roster_flags.c`'s replace hook: changed there, no second owner.
  `check_mod_collisions.py --all` clean, full output read.
- Addresses (US symbols): `newGameScene` 0x800EF1E0, `learnMove` 0x800E5F14, `MAIN_STATE` 0x80134EB4,
  `SCRIPT_STATE_2` 0x80134FFA, `PARTNER_PARA` 0x80138460 (remainingLifetime +0x48), `PARTNER_ENTITY` 0x801557A8,
  `POLLED_INPUT` 0x80134EE4, `POLLED_INPUT_PREVIOUS` 0x80134EE8, `drawString` 0x8010CF24, `renderString` 0x800E5B50,
  `createMenuBox` 0x800B8E50, pstat 0xFE (`PSTAT_254`).
- Stock: answer 0 → Agumon (3), `moves[0] = 0x2E`, `learnMove(2)`; answer 1 → Gabumon (17), `moves[0] = 0x30`,
  `learnMove(0x2B)` (partner_impl.c:496-503). A pack starter: `moves[0] = 0x2E + index of its move`, `learnMove(id)`.
- 1.5 starters: 114 move 2, 207 move 37, 197 move 43, 184 move 2 (table 0x801F9F60, anim = 0x2E + index).
- With no pack starter: no list opens, no write, no extra guest call; Agumon/Gabumon exactly as stock.
- The choice applies only with `MAIN_STATE == 0` and is cleared on entry to `newGameScene`; all state in the arena.
- Converter: `DW15_CONVERTER_VERSION` 4; deterministic; no game data in the repo.
- Game runs silent (`Game.launch`); absolute `--build`/`--seed`; seed `C:\Users\boura\hdb-world`; probes run through a
  tool's `main` so `state.toml` is restored.
- Docs: CONTENT.md (`starter`, `stats`, `lifespan` rows), INTERNALS 3.6, GAME.md (new game, with proof tags).

## Review Focus

- A new game started, quit to the title, then Continue: the save's partner, never the abandoned choice (Task 3 test
  `continue_after_choice`).
- The chosen pack starter cannot be bound or its pack changed (a refused pack): the stock answer's Digimon, logged
  (Task 3 test `stale_choice`).
- A starter whose move is not one of its `moves`, or a `starter` table on a level it cannot start at: refused by
  `content_check` (Task 2 tests).
- A pack starter with no `lifespan` under the longer-life mod: the mod's lifetime stays (no write when the field is
  absent; Task 3 test `no_lifespan_no_write`).
- More starters than the list shows: it scrolls and every one can be picked (Task 4 test `many_starters`).

---

### Task 1: Drive a new game; measure; the hooks fire

**Files:**
- Modify: `tools/field_drive.py` (`Field.new_game(answers)`), `tools/gen_content_core.py` (arena row
  `("STARTER_STATE", 16, 1)` after `VOICE_PENDING`; regenerate with the generator)
- Create: `content/content_starter.h`, `content/content_starter.cpp` (count-only wraps), `tools/verify_starters.py`
  (mode `stock`)
- Docs: `docs/GAME.md` (new game: the facts measured here)

**Interfaces:**
- Produces: `Field.new_game(answers: tuple[int, int]) -> None` (title → NEW GAME → Jijimon's two selections answered
  by index → name entry confirmed with the default name → the movie → in control on the field);
  `content_starter_register` with `dw.content:starter_init` (wrap of 0x800A442C), `dw.content:starter_questions`
  (wrap of 0x8010C7AC), `dw.content:starter_scene` (declining override of 0x800EF1E0), each counting
  `content.hook.<name>`; `CONTENT_OFF_STARTER_STATE` (u8 pending, u8 value).

- [ ] **Step 1:** `verify_starters.py stock`: two new games, answers (0, x) and (1, x): partner 3 then 17, `moves[0]`
  0x2E / 0x30, move 2 / 0x2B learned, raised flag set for that type; the three hooks fired (`starter_init` once per
  new game, `starter_questions` every scene frame, `starter_scene` once); run it, see it fail (no driver).
- [ ] **Step 2:** implement `new_game`, the arena row, the count-only hooks; run `stock` until it passes.
- [ ] **Step 3 (measure, GAME.md):** in the same run, trace writes (`wtrace_*`) to the partner's base stats
  (`PARTNER_ENTITY` stats) and `moves[0]` from NEW GAME to control: which code writes them and when (before or after
  `initializePartner`, e.g. section 0xCC); whether anything after the questions reads pstat 0xFE (read trace or the
  0xCC script); whether a slot bound during the scene is still bound at `initializePartner` (bind the test pack's
  tester at state 7, read the slot table at the wrap). Each fact goes in GAME.md with its run tag; if a stats writer
  runs after `initializePartner`, ledger a ruling moving the stats write after it.
- [ ] **Step 4:** `check_mod_collisions.py --all` clean (ALLOW entries for the two wraps, each with why); commit.

### Task 2: The `[starter]` field, its check, the converter

**Files:**
- Modify: `content/content_schema.cpp` (`starter`: a bool or a table `STARTER[] = { R("move", false, "move", 0, 121,
  ...) }`; `stats` and `lifespan` source text "read by Part 4" made exact), `content/content_registry.cpp` (the move
  must be in `moves`), `content/dw15_convert.cpp` + `.h` (version 4)
- Test: `tools/test_content_check.py` (`Starter` class; `Dw15Convert`)
- Docs: `docs/CONTENT.md` (`starter`, `stats`, `lifespan`), INTERNALS converter notes

**Interfaces:**
- Produces: `int content_starter_move(const ContentFields& f)` (content_registry.h): the starting move id (the table's
  `move`, else `moves[0]`), -1 when none; `int content_starter_slot(const ContentFields& f)`: its index in `moves`.

- [ ] **Step 1: failing tests:** `test_starter_true` (accepted); `test_starter_table_move` (`[starter] move =
  "stock:move/sonic_jab"` with sonic_jab third in `moves`: accepted); `test_starter_move_not_in_moves` (refused:
  `starter.move: 'stock:move/x' is not one of its moves`); `test_starter_bare_false` (accepted, not a starter);
  `Dw15Convert.test_starters_written` (exactly the four 1.5 starters have a `[starter]` table, moves spit_fire,
  poison_claw, sonic_jab, spit_fire; no `starter = true` left); `test_previous_version_rebuilds` (passes at 4).
- [ ] **Step 2:** see them fail.
- [ ] **Step 3:** implement; the converter checks 1.5's anim byte equals 0x2E + the move's index (else
  `species N: its starting move's animation is not its slot`).
- [ ] **Step 4:** `test_content_check.py` all pass; commit with docs.

### Task 3: The choice applied

**Files:**
- Modify: `content/content_starter.cpp`, `dw_roster_flags.c` (`setDigimonRaised` takes `content_starter_redirect`),
  `content/content_starter.h`, `dw_content.cpp` (`content starter <key|off>` debug command, test builds and the
  release alike, like `content slot place`)
- Test: `tools/verify_starters.py` modes `forced`, `continue_after_choice`, `stale_choice`, `no_lifespan_no_write`
- Docs: INTERNALS 3.6 (Starters)

**Interfaces:**
- Consumes: Task 1's hooks and arena row, Task 2's `content_starter_move` / `content_starter_slot`.
- Produces: `uint32_t content_starter_redirect(uint32_t type)` (C linkage; the chosen value while pending, else
  `type`); `void content_starter_choose(uint32_t value)` (sets pending; the list and the debug command call it);
  counters `content.starter.applied`, `content.starter.stale`.

- [ ] **Step 1: failing game tests** (generated scratch pack, no game data: a starter on Agumon's model with
  `[starter] move` its third move, `stats` 111/222/33/44/55/66, `lifespan` 500; a second with neither):
  - `forced`: `content starter <key>` during the questions, new game: partner = its bound value, `moves[0]` =
    0x2E + 2, that move learned, the stock answer's move not learned, base stats and lifetime as declared, raised flag
    on its value and not on Agumon's; `content.starter.applied` 1;
  - `continue_after_choice`: choose, quit to the title before `initializePartner`, CONTINUE: the save's partner;
  - `stale_choice`: choose a value then unbind it (debug), new game: the stock answer's Digimon,
    `content.starter.stale` 1, an ERROR line;
  - `no_lifespan_no_write`: the second starter under the longer-life mod: lifetime = the mod's value.
- [ ] **Step 2:** see them fail.
- [ ] **Step 3:** implement: the scene override clears STARTER_STATE; the wrap substitutes a0 when pending and
  `MAIN_STATE == 0` and the value is bound to a starter entry, runs the original, then writes `moves[0]`, calls
  `learnMove` as the site's own call (`psx_mod_call_guest`), writes stats (base and current HP/MP) and lifetime only
  for fields given (per Task 1's measured order); `setDigimonRaised`'s replacement maps through
  `content_starter_redirect` and clears pending.
- [ ] **Step 4:** the four modes and `stock` pass; collisions clean; commit with INTERNALS.

### Task 4: The starter list

**Files:**
- Modify: `content/content_starter.cpp` (the list in the `starter_questions` wrap), `content/content_starter.h`
- Test: `tools/verify_starters.py` modes `chooser`, `many_starters`, `stock` (the list never opens)
- Docs: INTERNALS 3.6, CONTENT.md (what the player sees)

**Interfaces:**
- Consumes: Task 3's `content_starter_choose`.
- Produces: the list state in STARTER_STATE (+2 u8 open, +3 u8 cursor, +4 u8 top row).

- [ ] **Step 1: failing game tests:**
  - `chooser` (toggle on, the converted pack): at Jijimon's second selection the list opens with Agumon, Gabumon,
    then the four 1.5 starters by key (read from the drawn text area or the list state), the cursor on the stock
    answer's Digimon; Down to Veemon, X: new game with Veemon (its value), Spit Fire learned in slot 0;
  - `many_starters` (scratch pack with 9 starters): the list scrolls; the ninth can be picked and is the partner;
  - `stock` still passes (no pack starter: the list never opens, `content.starter.*` unchanged).
- [ ] **Step 2:** see them fail.
- [ ] **Step 3:** implement: with at least one pack starter, the wrap intercepts states 7 and 0xB before the stock
  selection shows; draws a box (`createMenuBox`) and names (`drawString`, the game's encoding) through guest calls,
  6 rows, cursor on the stock answer (pstat 0xFE after state 7's question: Agumon for 0, Gabumon for 1); Up/Down
  move and scroll, X confirms (`content_starter_choose`, binding a pack key), then `SCRIPT_STATE_2 = 0x11` as states
  8/9 do; stock text and states otherwise untouched.
- [ ] **Step 4:** tests pass; collisions clean; commit with docs.

### Task 5: Save and Continue; the whole check

**Files:**
- Test: `tools/verify_starters.py` mode `save` (a pack starter's new game, Save Anywhere, relaunch, CONTINUE: bound
  anew, same move, stats, lifetime)
- Docs: INTERNALS (run tags), memory

- [ ] **Step 1:** `save` fails or passes on the first run (Part 1's save records should already carry it); if it
  fails, debug with systematic-debugging before changing code.
- [ ] **Step 2:** all `verify_starters.py` modes, `test_content_check.py`, `check_mod_collisions.py --all`,
  `verify_content.py model_partner` regression; commit; final review on the most capable model.
