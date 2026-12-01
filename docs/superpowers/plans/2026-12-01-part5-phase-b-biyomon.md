# Part 5 Phase B (Biyomon's transport) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Biyomon stands in the small house and the grown house's front room and offers Birdramon's flights (once
Birdramon has joined the city) and Whamon's two trips (once Whamon has).

**Architecture:** no map file is patched: `dw_house.cpp` writes her record into `MAP_DIGIMON_TABLE` / `NPC_ENTITIES`
when rows 218 and 205 load (called from `dw_content.cpp`'s map-load override, the one owner of that hook), and the
served scripts' arrival section places her before jumping to the stock arrival. Her talk is a served section. Flights
run routine 10 with pstat 254 = 9; MAPHEAD section 0x4E3 (the flight's goodbye, speaker 5) is repointed by a guarded
patch to a tail body that speaks as Biyomon when pstat 254 is 9 and jumps to the stock body otherwise.

**Spec:** `docs/superpowers/specs/2026-12-01-house-guide-transport-design.md` ("Biyomon").

## Global Constraints

- Biyomon: species 163, scriptId 9; ROOM08 (row 218) slot 4 at (850, 0, 150) rotation y 400; ROOM10 (row 205) slot 3
  at (260, 0, 380) rotation 0. The record's other fields are the stock NPC defaults (follow mode 1, tracking 1000, stats
  500/500/500/500/50/50/50/50, bits 100, charge mode 1, unk1 1, moves 46 51 53 255, priorities 50 30 20 0, flee (2718, 0,
  202), one waypoint at her position, AI sections 0 then -1).
- Flights open with trigger 221 (Birdramon recruited), trips with 224 (Whamon). Prices are Birdramon's.
- MAPHEAD 0x4E3 stock body: `1B 05`, "Hold on tight!", `58 F7` (TELEPORT 247), end; its table entry is repointed to a
  body in the MAPHEAD tail (free range checked by the generator), which jumps back to the stock body for any pstat 254
  but 9.
- Guarded patches only; no new hook; THE INVARIANT; silent game runs; no game data in the repo.

## Review Focus

- Rows 218 and 205 still run every stock talk, the guide and the exits with Biyomon there (four models in 205 with
  Angemon). Pinned by `trampolines`, `guide` and `biyomon`.
- Birdramon's own flight (pstat 254 = 5) still says his line. Pinned by a flight from his house in `biyomon`.
- A stale slot from the room before: her slot is written whole at every load. Pinned by entering 218 from a room with
  more records.
- The heap in 218 with the 1.5 guide, Biyomon and a rebirth. Pinned by `verify_eggs box` (toggle on).

---

### Task 1: Her record and placement

- [ ] `dw_house_map_loaded()`: in row 218 with script 237 or row 205 with 238, write her slot's `MapDigimonEntity`
  and `NPCEntity` record fields; the served scripts' FE: `LOAD_DIGIMON 163`, `SET_DIGIMON 163 <slot> 0`, then the stock
  FE trampoline.
- [ ] `verify_house.py biyomon` (first half): she is placed in both rows (type 163, script 9, her position); the free
  heap printed; `trampolines` and `guide` still pass. Commit.

### Task 2: Her talk, flights and trips

- [ ] Her section 9: greeting, `SET_SELECTION` Fly like Birdramon / Sail like Whamon / Never mind; Fly: trigger 221
  clear -> her line, else `SET_PSTAT 254 9`, `CALL_ROUTINE 10`; Sail: 224 clear -> her line, else Factorial Town /
  Secret Beach Cave / Never mind (Whamon's `WARP_TO`s).
- [ ] Generator: the 0x4E3 repoint and tail body (her goodbye, `TELEPORT 247`), the stock body untouched.
- [ ] `biyomon` (second half): gates hold (no routine, her line); with 221 set the flight menu opens and a pick lands on
  its destination, her goodbye spoken by her; Birdramon's own flight still says his line; with 224 set each trip lands.
  Commit.

### Task 3: Docs and the whole check

- [ ] GAME.md 4.11 additions, INTERNALS "Part 5 Phase B", CONTENT.md feature text; every mode, eggs, starters,
  collisions, dw15 compat, the unit suite; final review; fix wave.
