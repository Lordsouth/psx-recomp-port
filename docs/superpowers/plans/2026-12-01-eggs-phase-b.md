# Eggs (Part 4 Phase B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After a partner dies, the rebirth can hatch any Digimon marked `egg` (beside the four stock eggs): picked in
the egg box on a natural death, by chance out of lives; the converted 1.5 pack adds Chicomon, Leafmon, Pabumon and
Jyarimon.

**Architecture:** `eggSlot` stays an egg shape for the visuals; a picked pack egg's bound baby is written into
`REINCARNATE_BABY_TYPE[shape]` for the rebirth and the table is put back to stock after
`initializeReincarnatedPartner`, whose wrap also gives the baby its stats and lifespan. The egg box and the
out-of-lives pick are overridden only while a pack egg exists.

**Tech Stack:** C++17 (`content/`), the psxrecomp mod API, Python 3.12 tools, dw_decomp.

**Spec:** `docs/superpowers/specs/2026-11-30-eggs-starters-design.md` (Eggs, Fields, Phase B amendments).

## Global Constraints

- Addresses: `DOO2_openEggBox` 0x8007189C, `DOO2_tickEggInput` 0x80071934, `DOO2_renderEggIcons` 0x800708B0,
  `DOO2_EGG_ICON_SPRITE` 0x80071A9C, `DOO2_EGG_CURSOR_SPRITE` 0x80071AC0 (DOO2_REL); `DOOA_getSequenceState`
  0x80084810, `DOOA_REINCARNATION_SEQ` 0x80087868 (DOOA_REL); `initializeReincarnatedPartner` 0x800A5198,
  `setReincarnateStats` 0x800A5444, `removeAnimatedUIBox` 0x800C31FC, `rand` 0x8009127C, `EGG_ICONS` 0x80134BA0,
  `REINCARNATE_BABY_TYPE` 0x80134BAC (i16[4]: 1, 15, 29, 43).
- THE INVARIANT: `initializeReincarnatedPartner` holds dw.core (0x800A53B4/BC) and longer-life (0x800A537C): a wrap
  that calls the original, ALLOW entries. The overlay hooks hold no patch (the collision checker, full output read).
- Stock stays stock with no pack egg: every hook declines, no extra `rand()`. The table restore after
  `initializeReincarnatedPartner` is ungated compare-and-write (as the finisher restore): it writes only rows that
  differ from 1, 15, 29, 43, so it is a no-op on stock and heals a table a foreign savestate brought.
- A picked pack baby holds a slot reference (`content_slot_ref(v, +1)`) from the pick until the rebirth wrap has run
  (`-1` there), so no map load in between frees it.
- The egg box is MAPHEAD script routine 0x1D (`script_interp.c:1765`, opens) and 29 (`:483`, ticks); which death
  route runs it is measured in Task 1, not assumed.
- `DOOA_getSequenceState` runs with `isInitialized` 0 (the pick) and non-zero (a frame query): the extra `rand()` only
  on the first, with lives 0. A replaced `DOO2_tickEggInput` sets v0 (its 0/1 ends routine 29). Every wrap's catch
  still runs the original.
- Botamon's rebirth stats for a pack egg with no `stats`: hp 90, mp 110, off 10, def 11, speed 9, brains 10.
- 1.5 eggs: 196 shape 1, 205 shape 0, 192 shape 2, 221 shape 3 (Chicomon, Leafmon, Pabumon, Jyarimon).
- State in the arena (`EGG_STATE`): savestates carry it. Converter version 5, deterministic, no game data in the repo.
- Silent runs, absolute paths, hdb-world; probes through a tool's `main`; never delete `<build>/mods/packs`.

## Review Focus

- A savestate made mid-rebirth after a pack egg was picked, loaded in a session without that pack: the table is
  stock again at the next rebirth at the latest (Task 3: `table_restored` reads the table after each rebirth).
- The picked pack egg's key cannot be bound (no free slot): the stock egg of that shape hatches, logged (Task 3
  `stale_egg`).
- Out of lives with pack eggs: every egg can come up, and the stock four keep their shapes (Task 3 `random`, many
  draws by writing `rand`'s seed).
- An egg box with more eggs than fit: it scrolls both ways and wraps (Task 4 `box`).
- A pack egg with no `stats` and no `lifespan` under Longer life: Botamon's stats, the mod's lifetime (Task 3).

---

### Task 1: The rebirth driven and measured; the hooks fire

**Files:** Create `content/content_egg.h`, `content/content_egg.cpp` (count-only hooks: `dw.content:egg_open`,
`egg_input`, `egg_icons` on the three DOO2 functions, `egg_random` on `DOOA_getSequenceState`, all declining;
`egg_rebirth` wrap of `initializeReincarnatedPartner`); `tools/gen_content_core.py` (`("EGG_STATE", 16, 1)`);
`tools/verify_eggs.py` mode `stock`; `tools/check_mod_collisions.py` (ALLOW for `egg_rebirth`); GAME.md.

- [ ] **Step 1:** `verify_eggs.py stock` (hdb-world, CONTINUE): lifetime written 0 → the natural death runs, the egg
  box opens (`egg_open` 1), Right twice and X → Poyomon (29) hatches with stock stats 100/140/12/6/6/8 (+ inheritance);
  then lives 0 and lifetime 0 → out of lives, no box, a stock baby; `egg_random` 1, `egg_rebirth` once each. Run it,
  see it fail.
- [ ] **Step 2:** hooks, arena row, driver helpers (`die(lives_zero)`, `wait_box`, `wait_rebirth`); run until green.
- [ ] **Step 3 (GAME.md):** which route runs routine 0x1D; the order of the hooks on each route against
  `voice_evolve` (the first of the three table reads, `loadVLALL`); whether a map load falls between the box and the
  hatch; the guard words of the four overlay hooks checked against every `*_REL.BIN` at those addresses (BTL, STD, VS
  share the window); a savestate kept just before each death for later draws.
- [ ] **Step 4:** collisions clean; commit.

### Task 2: The `[egg]` field, its check, the converter

**Files:** `content/content_schema.cpp` (`egg`: bool or table `EGG[] = { I("shape", false, 0, 3, ...) }`),
`content/dw15_convert.cpp/.h` (version 5), `tools/test_content_check.py` (`Egg`, `Dw15Convert`), CONTENT.md, INTERNALS.

- [ ] **Step 1: failing tests:** `test_egg_true`, `test_egg_shape` (`egg = { shape = 2 }`), `test_egg_shape_range`
  (4 refused: `egg.shape: 4 is out of range 0..3`); `Dw15Convert.test_eggs_written` (exactly chicomon 1, leafmon 0,
  pabumon 2, jyarimon 3 have `[egg] shape`; no `egg = true`); `test_previous_version_rebuilds` at 5.
- [ ] **Step 2-4:** see them fail; implement (the converter finds the table by its checks); all pass; commit.

### Task 3: A picked egg hatches

**Files:** `content/content_egg.cpp/.h`, `dw_content.cpp` (activate; `slot egg <key|off>` debug verb),
`tools/verify_eggs.py` modes `forced`, `random`, `stale_egg`, `table_restored`, `no_stats`.

- [ ] **Step 1: failing tests** (scratch pack `dw.eg` from the tester: `egg1` `[egg] shape = 2`, stats
  50/60/7/8/9/10, lifespan 400; `egg2` `egg = true`, no stats, no lifespan):
  - `forced`: `slot egg dw.eg:digimon/egg1` before the natural death, the box confirms on its shape: the baby is
    egg1's value, stats 50/60/7/8/9/10 (natural death: + tamer-level inheritance, read and checked), lifetime 400,
    the table stock after the rebirth;
  - `random`: out of lives with pack eggs, `rand`'s seed written for several draws: each hatch is one of the six,
    the shape matches;
  - `stale_egg`: EGG_STATE pending with a key index past the list: the stock egg of the slot hatches, logged;
  - `table_restored`: after any rebirth the table reads 1, 15, 29, 43;
  - `no_stats`: egg2 under Longer life (720): Botamon's stats, lifetime 720.
- [ ] **Step 2-4:** see them fail; check first that a bound slot's arena `EVO_GAINS` row's `targetDigimon` is its
  own value (`reincarnatePartner` hatches that, evolution.c:1066), on a converted Fresh too; implement: picking writes
  the table (stock rows, then the pack baby in its
  shape's row, bound by key); the wrap of `initializeReincarnatedPartner` runs the original, then for a pack baby
  calls `setReincarnateStats` as a guest call and writes `lifespan`, then writes the table back to stock; the
  out-of-lives override calls `rand()` once more when pack eggs exist; all pass; commit with INTERNALS.

### Task 4: The egg box with every egg

With 1.5's tints all neutral, the 1.5 eggs draw their shapes' stock icons; while pack eggs exist the box also shows
the picked egg's name (the Digimon's), so two eggs of one shape can be told apart until Phase C's textures.

**Files:** `content/content_egg.cpp` (the three DOO2 overrides), `tools/verify_eggs.py` modes `box` (the converted
pack: 8 eggs; Right 5 → Leafmon, index 5, X: Leafmon hatches; Left from 0 wraps to Jyarimon; the name line reads
the picked egg's Digimon), `stock` again.

- [ ] **Step 1: failing tests** as above; see them fail.
- [ ] **Step 2:** implement: open (the original, then the list state), input (Left/Right move and wrap, the window
  of four scrolls, `eggSlot` = the egg's shape, X picks and removes the box as stock does), icons (four from the
  window: `u = EGG_ICONS[shape] * 32 + 96`, CLUT row `492 + shape`, the cursor over the picked one); all pass; commit.

### Task 5: Save and Continue; the whole check

- [ ] `verify_eggs.py save` (a pack baby hatched, saved, continued: bound anew); all modes, the suite, collisions,
  `verify_starters.py stock`, `verify_content.py model_partner`; final review on the most capable model.
