# Part 5 Phase A (the trampolines and the guide) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Jijimon's house runs its stock talks through port-served trampoline scripts, and Botamon's spot holds a guide
whose menu gives computed evolution advice for the partner; a pack Digimon with `guide = true` can play the guide.

**Architecture:** a generated package `dw.house` patches each house row's `SET_SCRIPT` operand (MAPHEAD) to a served
id; its plugin `dw_house.cpp` serves those ids from `getScript` as trampoline scripts (one `JUMP_TO_FILE` per stock
section) plus the guide's section, and serves script 240, rebuilt from `dw_evo_model` at every load. The guide's species
swap reuses the content system's place machinery, scoped to rows 218 and 206.

**Tech Stack:** C++17 plugin, Python 3.12 generator and game tests.

**Spec:** `docs/superpowers/specs/2026-12-01-house-guide-transport-design.md`.

## Global Constraints

- Rows: 218 (ROOM08, stock script 178), 205 (ROOM10, 165), 206 (ROOM11, 166); served ids 237, 238, 239; the advice 240.
- Stock section ids: 178: FE 36 5 6 7 14 47 48 49 55 52 53 54 56 33; 165: FE 36 5 6 14 47 48 49 55 7 33;
  166: FE 3C 5 6 7 (hex as written). The generator re-reads them from the disc and fails if they differ.
- Script file: u16 first-body offset, then (u16 section, u16 offset) entries, then 0xFFFF; `JUMP_TO_FILE` is
  `17 00 ss ss nn nn`.
- The guide's section is the Botamon record's scriptId: 7 in 237, 5 in 239. 238 has no guide (ROOM10 has no Botamon).
- Text: 3 rows a box, under 244 px a row; a selection under a named speaker shows 3 rows (GAME.md 4.5, 4.9).
- Feature `house` on by default, `conflicts` with `dw.1_5`; guarded patches only; THE INVARIANT; silent game runs; no
  game data in the repo; GAME.md facts with proof tags.

## Review Focus

- A stock talk, step cell, exit, death, egg box, naming, save and CONTINUE in each house row behave as without the
  feature. Pinned by Task 1's run list.
- The advice for a Fresh, In-Training, Rookie, Champion and Ultimate partner, and for a partner with many targets
  (the buffer bound). Pinned by Task 3's modes.
- The guide swapped and the Airdramon scene (row 206). Pinned by Task 4.
- `dw.house` off: the house is stock. Pinned by Task 1's `off` mode.

---

### Task 1: The trampolines (spike, row 218 then all three)

**Files:** create `tools/gen_house.py`, `dw_house.cpp` (+ build wiring), `mods/preloaded/packages/dw.house/...`
(generated), `tools/verify_house.py`.

- [ ] Read `script_interp.c:2690-2720` and the `CURRENT_SCRIPT_ID` readers; record in the ledger that nothing breaks
  with a served id (or the ruling if something does).
- [ ] Generator: locate each house row section in MAPHEAD, assert its `FB` operand is the stock script, emit the 2-byte
  guarded patch; extract each stock script's section list into `dw_house_sections.inc`.
- [ ] Plugin: a `getScript` filter serving 237-239 as trampolines (only while the row operands read the served ids).
- [ ] `verify_house.py trampolines`: in each row, `CURRENT_SCRIPT_ID` is the served id; talking to each stock NPC shows
  its stock text (first text box read back from `TEXTBOX_LINES_BUFFER`); the step cell to the back room and the exits
  work; frame cost of a stock talk measured. `off`: feature off, ids stock.
- [ ] Existing runs with the feature on: `verify_starters stock`, `verify_eggs stock`, `box`, `save`; a save at Jijimon
  and CONTINUE.
- [ ] Commit.

### Task 2: The guide's menu (row 218, 206)

- [ ] The guide's section in 237/239: a three-row `SET_SELECTION` under his speaker: advice (`JUMP_TO_FILE 240 0`),
  tips (`JUMP_TO_FILE <stock> <scriptId>`), bye.
- [ ] Script 240 as a fixed placeholder box; `verify_house.py guide`: the menu shows, tips runs the stock talk, bye
  ends. Commit.

### Task 3: The advice

- [ ] `dw_house_advice(model) -> bytes`: one box per target (name, met groups, each group's need and the partner's
  value), a closing box (the pick now, the age), bounded to the buffer; name and number encoding from the content
  system's text.
- [ ] `verify_house.py advice`: for a Rookie (the seed's partner), the boxes read back match `evoguide`'s `state` for
  the same moment; a Fresh, a Champion and an Ultimate partner (set by the debug commands) give their texts; screenshots.
  Commit.

### Task 4: The guide's species

- [ ] Schema field `guide` (bool); converter (v7) marks `renamon_240`; the plugin binds the first guide at row load and
  places it over Botamon in rows 218/206 (records, `LOAD_DIGIMON`/`SET_DIGIMON`, the scene's `UNLOAD_DIGIMON 1`);
  heap measured; the fallback to Botamon logged.
- [ ] `verify_house.py renamon` (the converted pack): Renamon stands and talks in both rows; the Airdramon scene runs
  with him. Unit tests for the field. Commit.

### Task 5: Docs and the whole check

- [ ] GAME.md (the house rows, records, arrival and talk path, flights), INTERNALS "Part 5 Phase A", CONTENT.md
  (`guide`). Every `verify_house` mode, the egg and starter runs, collisions, the unit suite; final review; fix wave.
