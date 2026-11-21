# The Black Market Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build MetalEtemon's hideout (four screens) and his File City back room, where he sells a forced evolution to any runnable Digimon of the next level for bits and items. It must work on stock and on Digimon World 1.5, with the Expanded Roster on or off, and be tested in the game.

**Architecture:** `tools/gen_market.py` builds a new package, `dw.newmaps.market`, the way `gen_factory.py` builds the factory. MAP/TFS files and DG scripts go in MMM.DAT, served by `dw_newmaps.c`'s two hooks. The five row sections do not fit the MAPHEAD tail: stock has about 142 B left and 1.5 has 32 B. They go into the unread tail of `SCRIPT_OFFSET_TABLE` instead, which sits in RAM right after the MAPHEAD buffer and is reached by its u16 section offsets. The service splits in two:
- **The script** does the talk, the price check and the payment.
- **A new plugin file, `dw_market.c`,** answers the script through unsaved pstats. It works out the next level and the page of names, and starts the evolution the way natural evolution does, once the script has ended.

The names show through text control code `07` (a Digimon name from a pstat), so they come from the player's disc.

**Tech Stack:** Python 3.12 (numpy, Pillow), C plugin code in the port, local ComfyUI for the art, and the TCP debug harness (`tools/dwgame.py`, `tools/field_drive.py`).

**Spec:** `docs/superpowers/specs/2026-11-21-black-market-design.md` (approved 2026-11-21). The patterns to copy are in plans `2026-11-12-factory-screens.md` (screens, cast, reward, saves) and `2026-11-13-factory-dw15.md` (the 1.5 edition).

## Facts this plan rests on (read 2026-11-21)

- **Free rows:** 244-246 and 250-252 on stock (GAME.md 3.1).
- **Free script ids:** 232 and up (GAME.md 4.1).
- **Free MMM.DAT sectors:** from 1016. The glade's script is at sector 1015.
- **Free saved triggers:** 631-639 (GAME.md 4.8).
- **Free unsaved pstats:** 45-99, except 90, which the glade uses (GAME.md 4.7).
- **Section offsets:** `getScriptSection` returns `&script[u16 offset]` with no bound (`script_interp.c:671-689`). MAPHEAD is buffered at 0x801B1D30 (0x61A8 B), and `SCRIPT_OFFSET_TABLE` (0x2000 B) follows at 0x801B7ED8. So MAPHEAD offset `0x61A8 + 4k` is table entry k.
- **What reads the table:** only `getScript` (`script_interp.c:647-668`). Stock asks for ids up to 222 and 1.5 up to 226. Ids 227 and up are served by the hook, so entries 256-511 (DG.SCN bytes 0x400-0x7FF, "stale ASCII and zeros" on stock) are never read.
- **How natural evolution starts:** it writes `EVOLUTION_TARGET`, then calls `tamerSetState(6)` and `partnerSetState(13)` (`evolution.c:920-922`; `partner_impl.c:2142-2145`).
  - `tickConditions` has two early returns before that tail (`isInDaytimeTransition`, the immortal hour).
  - When `PARTNER_STATE == 1` and tamer state is 0, its natural branch reassigns `EVOLUTION_TARGET` for a partner past its evoTimer threshold.
  - So the plugin must not rely on that tail.
- **What blocks the gains:** `EVL_applyEvolution` skips gains, Tamer level and +96 h while `HAS_USED_EVOITEM` (0x80134E52) is set. It calls `addTamerLevel(chance, 1)` only when `IS_SCRIPT_PAUSED == 1`. The chance is a percent: 20 for a level-4 target and 100 for a level-5 target (`evl.c:1362-1416`, `tamer.c:1309`).
- **Sukamon's backup:** the backup species is pstat 5 and the stats are `PARTNER_PARA.sukaBackup*`. Both are written only on the virus-bar path (`partner_impl.c:2128-2143`) and read when Sukamon reverts (`partner.c:1154`).
- **Model sizes and heap.** The heap estimate is MMD bytes in whole sectors, plus bones × 218 per placed Digimon, plus 0x4800. The factory's rule is ≤ 152,000; the real heap is 197,520.

  | Species | MMD bytes | Bones |
  |---|---|---|
  | MetalEtemon (65) | 96,604 | 27 |
  | Goburimon (80) | 55,620 | 23 |
  | Fugamon (89) | 45,368 | 18 |
  | small Goburimon (125, no battle anims) | 31,828 | — |

  | Screen | Estimate |
  |---|---|
  | MetalEtemon alone | about 122.6 KB |
  | MetalEtemon + one Fugamon | about 173.7 KB |
  | MetalEtemon + one Goburimon | about 185 KB |
  | Two Goburimon + two Fugamon, no boss | about 140.8 KB |
- **Species per level** (`build/tables/species.csv`): ids 1-62 have Rookie 9, Champion 29 and Ultimate 15. Ids 1-114 have Rookie 30, Champion 53 and Ultimate 21. Fresh and In-Training have 4 each.
  - Stock's type-indexed partner tables are 61 to 68 entries long (INTERNALS 4.1), so the exact stock bound is measured in Task 6, not assumed.
  - At 3 names a page the worst case is 18 pages (Champions, roster on); on stock it is 10.

## Global Constraints

- **No game data in the repo or a package.** Names come from the player's disc at run time (`07`, `09` text codes) or are asserted at generation time. Species and item lists are shipped as ids only. `tools/verify_setup_package.py` passes, with `MOD_PAYLOADS` updated.
- **Guarded writes only.** Every patch's expected bytes are read from the disc. 1.5 guards are read from `../dw15-release/patched/digimon_world_1_5_test1.bin`, sha-checked as `gen_newmap_dw15.py` does. Manifests come only from `tools/gen_market.py` and `tools/gen_newmap_dw15.py`. Do not change `psxrecomp/` or `recomp-ui/`.
- **Rows, names and ids:**

  | Screen | Row | File name | Script id |
  |---|---|---|---|
  | Hideout 1 | 244 | `BMHD1` | 232 |
  | Hideout 2 | 245 | `BMHD2` | 233 |
  | Hideout 3 | 246 | `BMHD3` | 234 |
  | Hideout 4, the boss chamber | 250 | `BMHD4` | 235 |
  | Back room | 251 | `BMBR1` | 236 |

  The generator asserts that the names are in neither `FILE_OFFSET_TABLE` nor the ISO directory, and that the rows are empty, with the stock filler in MAPHEAD, on both images.
- **MMM.DAT:** from sector 1016, sector-aligned, in this order: the five MAP/TFS pairs, then the five scripts. Every sector must be zero on the disc.
- **Row sections** live in `SCRIPT_OFFSET_TABLE` entries 256-511, from MAPHEAD offset 0x65A8. They are written as one guarded DG.SCN patch at file offset 0x400 (1.5's own DG.SCN in the edition), plus five MAPHEAD row pointers. Assert: the sections fit before entry 512, every offset is ≤ 0xFFFF, and on both images no table entry ≥ 227 is a valid offset into DG.SCN.
- **Triggers:** 631 means MetalEtemon is beaten and has paid his haul, so he is recruited. Nothing else is saved. The goons come back on every visit.
- **Hand-over pstats** (unsaved, so a reset clears any half-done request):

  | Pstat | Meaning |
  |---|---|
  | 92 | Request: 1 open, 2 next page, 3 evolve. The plugin sets it to 0 when done |
  | 93 | Result of open: 0 can buy, 1 Ultimate, 2 Sukamon, 3 nothing at the next level |
  | 94 | The stage, 1-4: Fresh to In-Training ... Champion to Ultimate |
  | 95-97 | The page's species ids, 0xFF for an empty entry |
  | 98 | The chosen species |

  The script waits on a request with `67 00 01 00` in a loop while pstat 92 ≠ 0.
- **Every new screen's art includes circuit-board motifs** (owner's standing rule). Art must not recreate any stock map.
- **Text:** a name row and 3 rows of ≤ 28 characters of `[A-Za-z0-9 .!?]` through `newmap_engine.dialog_text`. An apostrophe is the raw pair `81 75`.
- **Everything works with everything:** stock and 1.5, roster on and off, every renderer, 21:9, Smooth 60 FPS. A save made on a new screen resumes outside, and turning the mod off is always safe.
- **Game runs:** use `build-debug`, a fresh `--port` for each run, and `--seed /c/Users/boura/hdb-rewind`. Restore `build-debug/mods/state.toml` afterwards. Never touch another session's build dir.
- `PY=%LOCALAPPDATA%\retcomm\toolchains\cmake-clang-v1\v1.0.14\python\python.exe`. Delete `tools/__pycache__` after runs.
- **Commits** end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, tag or publish. Never use the work GitHub account.
- **Facts go into docs with proof tags:** game facts in `docs/GAME.md`, port internals in `docs/INTERNALS.md` (new section 3.5, "The Black Market").

## Review Focus

1. **Cancel at any box:** Triangle or "Never mind" on the offer, any page, or the price box takes nothing and evolves nothing. Test: Task 6, `cancel_takes_nothing`.
2. **Short by one:** bits one under the price, or one item short, are refused with the missing thing named, and the bag and purse are unchanged. Test: Task 6, `short_by_one`.
3. **A bought Sukamon cured later** goes back to the species it was bought from, with its stats as they were before, not a stale backup. Test: Task 6, `sukamon_backup`.
4. **Paging:** "More" on the last page wraps to the first, and a short last page shows no stale name from an earlier page. Test: Task 6, `page_wrap`.
5. **A purchase with the Evolution Item Fix off** gets its gains, and so does the next natural evolution. Test: Task 2, `evofix_off`.

---

### Task 1: Prove MetalEtemon and goons on a new screen (heap ladder; sections in the table tail)

**Files:**
- Create: `tools/gen_market.py` (proof mode only for now), `tools/verify_market.py`
- Create (generated): `mods/preloaded/packages/dw.newmaps.market/1.0.0/manifest.toml` + `assets/`, `dw_market_files.inc`, `dw_market_scripts.inc`
- Modify: `dw_newmaps.c` and `dw_newmaps_files.c` (include the two new `.inc` files after the existing ones; add `"dw.newmaps.market"` to `DW_FILE_PLUGINS` and to the `getScript` registrations), `tools/field_drive.py` (`free_heap()`), `tools/check_dw15_compat.py` (`HOOK_OWNER` lists the market), `tools/verify_setup_package.py`
- Docs: GAME.md 3.11 (measured free heap and cast per setup, with run tags), 4.1 (ids 232-236, table entries 256-511 hold row sections); INTERNALS 3.5 (new)

**Interfaces:**
- Produces in `gen_market.py`:
  - `ROWS = (244, 245, 246, 250, 251)`, `NAMES`, `SCRIPTS = (232, 233, 234, 235, 236)`
  - `SECTION_BASE = 0x65A8`, `mh_sections(base) -> bytes`
  - `CAST_LADDER: list[tuple[int, ...]]`
  - CLI: `$PY tools/gen_market.py [--proof RUNG] [--check]`
- Produces in `field_drive.py`: `Field.free_heap() -> int`. It walks the heap from `_end` (0x801BFB70) to the stack top (0x801EFF00) the way `malloc3`'s blocks are laid out (`src/main/main.c:3532-3540`, `model.c:3410`), and returns the free bytes.
- Produces in `verify_market.py`: mode `proof [--rung N] [--roster] [--dw15]`.

**The proof screen** is row 250 (`BMHD4`). It uses a flat guide only: the factory's boss-chamber hall shape from `newmap_engine`, the glade camera and a 6×4 grid. There is no entrance yet; the test reaches it with a debug warp. Its row section is `FB 00 235 250`, `1E 00 F5 00`, `5D <bgm>`, the rung's `46`/`47` ops, `FE 00`. It sits at `SECTION_BASE`, not in the MAPHEAD tail. MetalEtemon's talk section is `1B 05`, `27 00`, `66 00`. Give him stand-in numbers (the `MACHINEDRAMON` tuple in `gen_factory.py`, his own moves); Task 5 tunes them. Give the goons autotalk 2.

`CAST_LADDER`, richest first:
1. MetalEtemon + Goburimon + Fugamon
2. MetalEtemon + 2 Fugamon
3. MetalEtemon + 1 Fugamon
4. MetalEtemon + small Goburimon 125 (stand-in, autotalk 2)
5. MetalEtemon alone

- [ ] **Step 1: Write the failing test.** `verify_market.py proof --rung N`:
  - warp to row 250 and check that `CURRENT_SCREEN` is 250 and the served `BMHD4` MAP/TFS are loaded;
  - check that every placed record is `isOnMap` with a non-null NPC model;
  - log `free_heap()`;
  - confirm-talk to MetalEtemon starts a battle with him alone;
  - win with poked HP and land back on row 250 in control.

  Run it. Expected: FAIL, because the package does not exist.
- [ ] **Step 2: Build the proof package.** Feature `market` ("Black Market", group "New maps", `default_enabled = false`, `conflicts = ["dw.1_5/dw15"]` until Task 7), with `[[plugin]] id = "dw.newmaps.market"`. Its patches:
  - `MAP_ENTRIES[250]`: flags 0xC8, loadingName as the hideout host's row (Task 3), stand-in Gear Savanna's for now;
  - the DG.SCN table-tail patch;
  - the row-250 MAPHEAD pointer;
  - the MMM.DAT overlays.

  Add every assert from Global Constraints. Run `$PY tools/gen_market.py --proof 1`, then `cmake --build build-debug --target psx-runtime`.
- [ ] **Step 3: Climb the ladder on stock.** For rungs 1 to 5, run `proof --rung N` until one passes. Then run the passing rung with `--roster`. Record the free heap and the outcome of every rung run.
- [ ] **Step 4: The same on 1.5.** Temporarily drop the conflict in a scratch state. Run `proof --rung <best> --dw15` and `--dw15 --roster` with the section copied to 1.5's DG.SCN at the same table offset (a hand-written scratch patch; Task 7 generates it). Expected: PASS. If 1.5 reads its table elsewhere, stop and record it.
- [ ] **Step 5: Decide, and report.** The rung that passed on all four setups sets the cast of row 250 and the back room (Tasks 5-6), with free heap ≥ 4 KB as the margin.
  - Rung 4 or 5 means no fightable goon stands beside the boss. That is allowed: the goons fight on screens 1-3.
  - If rung 5 fails anywhere (MetalEtemon cannot load, or his fight hangs), or the table tail does not work on stock, **stop and take it to the owner**. The approved spec does not survive it.
- [ ] **Step 6: Verify the rest still passes.** `gen_market.py --check`, `gen_factory.py --check`, `gen_newmap.py --check`, `check_mod_collisions.py`, `check_dw15_compat.py` and `verify_setup_package.py`. Then factory `walk` and glade `run1`. Write GAME.md and INTERNALS. Restore state.toml.
- [ ] **Step 7: Commit:** "Black Market: proof screen; MetalEtemon loads and fights on row 250, sections in the DG table tail".

### Task 2: Service spike: a name page in a choice box, and a bought evolution on a new row

**Files:**
- Create: `dw_market.c` (the plugin side of the hand-over)
- Modify: `tools/gen_market.py` (a spike talk section for MetalEtemon on row 250), `tools/verify_market.py` (mode `spike`), `game.toml` (hook entries, as for the other filter and entry hooks), `tools/check_dw15_compat.py`
- Docs: GAME.md 3.11 (an evolution on a new row, now run), 4.5 (`07` inside a selection, and how many entries a box holds), 8.9 (a bought evolution's gains)

**Interfaces:**
- Produces in `dw_market.c`:
  - `static void market_vblank(void)`, registered with `psx_mod_register_vblank_plugin("dw.newmaps.market", ...)`. It serves requests 1 and 2: it fills pstats 93-97 and clears 92.
  - `static void market_tick_conditions(struct CPUState*, uint32_t)`, an entry hook on `tickConditions`, which runs in the game's own partner tick. Take the address from US `symbols.txt`; on 1.5, check it is identical or read it from the 1.5 image. When request 3 is pending, `IS_SCRIPT_PAUSED == 1`, `PARTNER_STATE == 1` and tamer state is 0, it does what `evolution.c:920-922` does, in this order:
    1. clear `HAS_USED_EVOITEM`;
    2. if the target is 0x27, write the Sukamon backups: pstat 5 = the current species, and `sukaBackup*` = the current base stats, as `partner_impl.c:2128-2143` does;
    3. write `EVOLUTION_TARGET` = pstat 98;
    4. call `tamerSetState(6)` and `partnerSetState(13)` through `psx_mod_call_guest`;
    5. clear 92.

    With `PARTNER_STATE` now 13, the function's natural branch and its tail leave the target alone.
  - `static int next_level_list(uint8_t level, uint8_t* out, int max)`: the runnable species at `level`, in id order (rule in Task 6). In this task: the stock rule only.
- Consumes: pstat layout (Global Constraints), proof screen (Task 1).

- [ ] **Step 1: Write the failing test.** `verify_market.py spike`, on row 250 with the Task 1 cast, partner a Rookie:
  - talking to MetalEtemon shows a choice box whose entries read three Champion names from `DIGIMON_DATA` (text buffer read, plus a screenshot as evidence);
  - picking the first ends the talk, then the evolution scene plays and the partner becomes that species;
  - the stats match `EVL_applyEvolution`'s formula against `EVOLUTION_STATS_GAINS[target]`;
  - `HAS_USED_EVOITEM` reads 0;
  - control returns on row 250 with MetalEtemon's model still non-null.

  Also these variants:
  - `ultimate_tamer_level`: a Champion buys an Ultimate. Tamer level rises by exactly 1 (chance 100), and remaining lifetime gains 96 h.
  - `aged_champion`: a Champion at evoTimer ≥ 144 that fails every natural requirement buys an Ultimate. The bought species, not a natural pick or Numemon, starts within 10 frames of the talk ending.
  - `evofix_off`: the same purchase with `evo-item-fix` off, then a forced natural evolution afterwards (evoTimer poked), which must also get its gains.
  - `largest_targets`: with Task 1's cast loaded, buy the largest-MMD species of each level (from `species.csv`). Each scene completes and every model is non-null afterwards. This case, not Task 1's fight, sets the back room's cast after recruitment. If it fails with the goon loaded, the back room holds MetalEtemon alone.
  - `box_size`: show boxes of 3, 4, 5 and 6 entries and record the largest that draws and selects correctly.

  Run it. Expected: FAIL, because nothing serves request 1.
- [ ] **Step 2: Implement** `dw_market.c` and the spike talk section. The script sends request 1, waits, then `10 04 ...` with the entries `07 5F`, `07 60`, `07 61` and "Never mind". On a pick it writes pstat 98 from 95-97 through a `18` switch, writes 92 = 3, and ends. Rebuild.
- [ ] **Step 3: Verify.** Run `spike`, `ultimate_tamer_level`, `aged_champion`, `evofix_off` and `largest_targets` on stock, with `--roster`, and with `--dw15` (scratch conflict drop as in Task 1). All pass. Then run `box_size`, and set `PAGE = largest - 2` names (leaving room for "More" and "Never mind") in `gen_market.py`.
  - If the evolution hangs or breaks on the new row with MetalEtemon loaded, stop and take it to the owner with the evidence.
- [ ] **Step 4: Commit:** "Black Market: service spike; disc names in a choice box, a bought evolution with full gains on row 250".

### Task 3: The route: five flat screens, the hideout entrance, the back-room door, saves

**Files:**
- Modify: `tools/gen_market.py` (all five scenes and warps, `HOST`, `TOWN`), `tools/verify_market.py` (modes `walk`, `saves`, `off`), `dw_newmaps.c` (`k_maps[]`)
- Docs: GAME.md 3.1 (rows 244-246, 250, 251 taken; the entrance's and the door's row, slot and cells), 9.3; INTERNALS 3.5

**Interfaces:**
- Produces in `gen_market.py`:
  - `HOST = dict(file, row, warp, cells, spawn, save_exit)` for the hideout's entrance;
  - `TOWN = dict(...)`, the same shape, for the back-room door;
  - `SCREENS: list[Screen]` in `ROWS` order;
  - `build-debug/newmap/market/spec.json`, shaped like the factory's.
- Produces in `dw_newmaps.c`: three `k_maps[]` entries under `"dw.newmaps.market"`: `{244, 246, HOST...}`, `{250, 250, HOST...}` and `{251, 251, TOWN...}`. One callback, `dw_newmaps_market_pre_checksum`, calls `remap` on each of the three; `remap` acts only on its own rows. Both generators assert their rows against the table.

**Warp slots** follow the factory's convention (INTERNALS 3.4):
- slot 0 is the forward arrival, and cell 110 leads back;
- slot 1 is the host's spawn for a save (no cell 111);
- slot 2 is the back arrival, and cell 112 leads on.

The hideout runs 244 → 245 → 246 → 250; 250 has no slot 2. The back room has one way, back to `TOWN`.

- [ ] **Step 1: Pick the two hosts** with the factory's rule: a stock screen edge where the art already shows a way on and no stock warp goes, with a two-row strip of wall then floor, and the spawns on floor. Render the candidates with collision overlays into `build-debug/newmap/market/hosts/`.
  - **Hideout:** any outdoor area except File City, GIAS09 slot 1 and the glade's MAYO03 entrance. Pick one whose writes pass on 1.5 (`check_dw15_compat.py`).
  - **Back room:** a File City **interior** (one row each, GAME.md 5.6) with a free warp slot and a doorway or passage in its art. Prefer one whose bytes 1.5 does not change.

  Write each choice and its one-line reason into GAME.md 3.1.
- [ ] **Step 2: Write the failing tests.**
  - `walk`: enter from `HOST`; on each hideout screen check the row and the served files, walk three floor spots and take the forward strip; then walk all the way back to `HOST`. Enter the back room from `TOWN` and leave again. `--wide` adds the sliver check.
  - `saves`: Save Anywhere on each of the five screens. Each card names the host row, `save_exit` and the return spawn. Keep the back room's card as `market-inside`.
  - `off`: with the feature off, Continue from `market-inside` lands on `TOWN`'s row and the player walks.

  Run them. Expected: FAIL.
- [ ] **Step 3: Write the scenes.** Each screen uses the glade's camera convention: entry at the bottom (-z), the way on at the top (+z), and a 6×4 grid unless the layout needs more (≤ 30 tiles).
  - **Hideout:** a thug hideout dug into a derelict server vault: racks, cable runs, crates of loot, dim lamps. Screens 1-3 have open floor for goon pairs, and screen 4 has an open arena for MetalEtemon (radius 130) farther than his range + 300 from spawn 0.
  - **Back room:** a cramped black market, with a counter, shelves of dubious goods and a curtain.
  - **Circuitry in every scene:** inlaid trace boxes on the floor and walls (thin, raised 2 units, label `trace`, a ground label), laid out in the 90°/45° runs of a circuit board, so the guide carries the motif and the painter keeps it.
  - **Match the stock maps' circuitry: literal circuit-board traces.** All 236 stock backdrops were looked at on 2026-11-21. The original game draws real printed-circuit patterns into its maps:
    - **File City's plaza** (TWNB01-24): pale cream traces inlaid in grey stone paving. They run straight, turn with rounded 90° corners, run in parallel bundles and end in round pads. They are matte, with grass in the cracks. This is the closest model for our floors.
    - **Ice Sanctuary** (ICSA02-05): circuit boards with traces and chips seen through ice floors and walls.
    - **Mt. Infinity / Back Dimension** (MGEN11-16, 98, 99): blocks and floors covered in green glowing circuit mazes. This is the only place it glows.

    Also around the world, as supporting detail: cables and pipes coming out of ground and rock (GIAS09, STIC01, TUNN03_2), and pipes and cables on interior walls (YAKA15-18).

    So the floor `trace` runs are inlaid traces in the File City style: parallel bundles, rounded corners, round pads. Put trace panels on the walls too, and a few cables and pipes coming out of floor and walls.
  - Labels: `floor`, `trace` (ground), `rack`, `wall`, `crate`, `counter`; `fg_mats = ("rack", "counter")`.
- [ ] **Step 4: Implement** the scenes, warps, host writes, `k_maps[]` and every factory-style assert:
  - every spawn is floor;
  - every strip is reachable;
  - each host slot is free and its save exit real;
  - each MAP and TFS is ≤ 0x78800;
  - each script is ≤ 0x4000.

  BGM: read the `5D` operand and pstat-0xF5 value of one stock dungeon row's MAPHEAD section for the hideout, and of a File City interior for the back room; assert each is one value. Regenerate and rebuild.
- [ ] **Step 5: Verify.** `walk`, `walk --wide`, `saves` and `off` pass. Factory `walk` and `saves`, glade `run1` and `run2`, all `--check`s, `check_mod_collisions.py`, `check_dw15_compat.py` and `verify_setup_package.py` pass. Restore state.toml.
- [ ] **Step 6: Commit:** "Black Market: five screens, the hideout entrance and the back-room door; saves resume outside".

### Task 4: Painted art for the five screens, with circuitry

**Files:**
- Create: `tools/paint_market.py`, `art/newmaps/market_1.png` .. `market_5.png` (+ `.json` as `factory_<n>.json`)
- Modify: `tools/gen_market.py` (reads the art, as `gen_factory.py` does), the regenerated package, `tools/verify_setup_package.py`
- Docs: INTERNALS 3.5 (the recipe, the picks, the IoUs)

**Interfaces:**
- Consumes: `paint_newmap.py`'s passes 1-2 and `paint_factory.py`'s texture and grade steps, imported rather than copied.
- Produces: `$PY tools/paint_market.py [--screen N]`.

- [ ] **Step 1: Write the art checks** in `gen_market.py`, copied from the factory's:
  - each screen's art matches its paint frame size;
  - its ground IoU against the scene is ≥ 0.75;
  - every record, spawn and strip cell is floor after the art-fitted collision.

  Add one more: on each screen the classifier labels ≥ 3 % of scene `trace` cells as `trace`, so a painting that washed out the circuitry fails loudly. With no art the flat guide is used.
- [ ] **Step 2: Paint.** Prompts:
  - hideout: "pre-rendered 1999 PlayStation field-map CG, thugs' hideout in a derelict server vault, printed circuit board traces inlaid in the stone floor, pale traces in parallel bundles with rounded corners and round solder pads, circuit board panels on the walls, cables coming out of the floor, loot crates, dim lamps, no people";
  - back room: the same style, "a shady back-room black market behind a curtain, counter and shelves of odd goods, printed circuit board traces inlaid in the floor with round solder pads, circuit board panels on the walls".
  - Before painting, open the stock backdrops named in Task 3's circuitry note and compare against them, File City's plaza above all. Dump them with `gen_hd_backdrops.parse_map`/`stitch`/`palette_rgb` into `build-debug/`, never the repo. The traces must read like theirs: real circuit-board patterns, clearly visible on the floor.

  Grade toward the stock interiors' Lab numbers, as the factory does. Use fixed seeds per screen, and sweep seeds 1-4. Pick by the checks and a look at each one. Commit the PNG and JSON.
- [ ] **Step 3: Regenerate and retest.** `walk` and `walk --wide` pass on the painted screens. Look at the five `backdrop_day.png` previews and an in-game screenshot of each screen: circuitry visible on every screen and in the stock maps' style (put one stock render beside each in a side-by-side sheet), no recreated stock map. These are MEASURE evidence. `--check` passes.
- [ ] **Step 4: Commit:** "Black Market: painted art with circuitry for the five screens".

### Task 5: The goons, MetalEtemon's fight, the haul and the recruit

**Files:**
- Modify: `tools/gen_market.py` (the `CAST`, talk and arrival sections, row 250's IF, the back room's IF), `tools/verify_market.py` (modes `fights`, `boss`), `tools/fight_sim.py` (`--market`)
- Docs: GAME.md 4.8 (trigger 631), 5.6 (the back room shows the recruit), 6.2 (the haul)

**Interfaces:**
- Consumes: the factory's script builders and `Rec` shape (`gen_factory.py`, imported or moved to `newmap_engine.py` if both need them), `Field.win/flee/lose/talk/battle/pstat/trigger`.
- Produces:
  - `CAST: dict[int, list[Rec]]`;
  - `RECRUIT_TRIGGER = 631`;
  - `HAUL_BITS = 100000`;
  - `HAUL_ITEMS`: the items of the Rookie-to-Champion price (Task 6's `PRICES[3]`), once.

**Cast:**
- Screens 1-3 (rows 244-246): Goburimon (80) and Fugamon (89) regular pairs, fleeable predefined fights (pstat 0xFA = 1, fighters in 0xFB-0xFD, 0xFA cleared in every arrival section). They come back every visit. Each regular wins ≥ 90 % on `fight_sim --market` against the "Ultimate partner, 3 × 5000 heals" row.
- Row 250: MetalEtemon (65) with Task 1's rung. His record and its `46`/`47` sit inside `IF trigger 631 clear`.
  - He is fleeable, not predefined, followMode 2, range 1200, autotalk 0.
  - Moves come from his own list, with finisher 92 in slot 3 only. MP covers ≥ 60 picks, and bits are 9999.
  - On `fight_sim --market` his win rate is ≥ 10 points below the glade boss's and above 0.
- Back room (row 251):
  - `IF trigger 631 clear`: a Goburimon whose talk hints at the hideout in plain words (a direction or landmark), never quoting a stock place name, since that would ship game text;
  - `else`: MetalEtemon, plus the goon if Task 2's `largest_targets` passed with it loaded.

  Every check in `check_cast` applies:
  - field and battle anims;
  - moves on their own lists and on their EFE lists;
  - currentHP = HP and currentMP = MP;
  - brain ≥ 297;
  - nothing that fights within reach of a spawn.

**MetalEtemon's win path**, all or nothing as GAME.md 6.2, with 631 doubling as "paid":
1. Give each `HAUL_ITEMS` item, testing trigger 0 after each. On a failure, take back what went in, say the bag is full in his voice, and end with 631 still clear: he stays and can be fought again.
2. When every item is in: `2A 00 <100000>`, `1C 00 77 02` (631), then his exit lines. Example tone: `Fine. Fine! You win.` / `Come see me in File City.` / `Bring bits.`

The goons' lines are funny thug talk, one line each, ≤ 28 characters, for example `This aint a tour.` and `Boss says scram.`

- [ ] **Step 1: Write the failing tests.**
  - `fights`:
    - `models_loaded` on every screen;
    - a regular pair on screen 2 fights on confirm with Run offered;
    - a win pays and they come back after a reload;
    - a flee lands at screen 1's spawn 2, and `flee_clears_predefined` reads pstat 0xFA = 0;
    - a loss ends on row 205 or 218.
  - `boss`:
    - confirm starts MetalEtemon alone, fleeable;
    - `haul_bag_full`: with one free bag slot, a win leaves the bag and purse except battle bits unchanged, and 631 clear; he is still on row 250 after a reload;
    - free the slots and win: the bag gains `HAUL_ITEMS`, the purse gains 100,000 plus battle bits, and 631 is set;
    - row 250 then has no MetalEtemon, the back room shows him, and its goon is gone (or stays, per rung).

  Run them. Expected: FAIL.
- [ ] **Step 2: Implement.** Regenerate and rebuild.
- [ ] **Step 3: Verify.**
  - `fights`, `boss` and `walk` pass;
  - `fights --wide` passes once;
  - one unpoked measure fight against MetalEtemon is logged as MEASURE;
  - all `--check`s pass, and factory `fights` passes.

  Restore state.toml.
- [ ] **Step 4: Commit:** "Black Market: thug goons, MetalEtemon's fight, the haul and his move to File City".

### Task 6: The full service: lists, prices, payment, refusals

**Files:**
- Modify: `dw_market.c` (`next_level_list` for every setup, the refusals, paging), `tools/gen_market.py` (MetalEtemon's back-room talk script, `PRICES`, the generated deny list), `tools/verify_market.py` (mode `market`)
- Create (generated): `dw_market.inc` (deny ids per edition, ids only)
- Docs: GAME.md 8.9 (the service: lists per setup with page counts, prices, refusals, Sukamon's backup), 4.6 (the item and money IFs as used)

**Interfaces:**
- Produces in `gen_market.py`: `PRICES = {1: (2000, ()), 2: (10000, ((SMALL_HP, 3),)), 3: (50000, ((MEDIUM_HP, 5), (SMALL_MP, 3))), 4: (250000, ((23, 1), (24, 1), (25, 1), (26, 1), (27, 1), (28, 1)))}`.
  - `SMALL_HP`, `MEDIUM_HP` and `SMALL_MP` are the item ids of the shop's small and medium HP recovery and small MP recovery items, found by name in the disc's item table (`ITEM_PARA` 0x801269DC).
  - The names are asserted on both images, and items 23-28 are asserted to be the six chips.
- Produces in `dw_market.c`: `next_level_list(level, out, max)`. It returns species s in id order with `DIGIMON_DATA[s].level == level`, s ≥ 1 and s below the running setup's partner-table bound, s not in the deny list, and s not the partner's current species.
  - The bound is the smallest live length of the type-indexed partner tables of INTERNALS 4.1: stock lengths when the roster is off, 180 when its relocation is live. Detect this as `dw_roster.c`'s patch-detect gate does, not by plugin id.
  - The deny list holds every id below the bound that fails the roster generator's partner checks: `missing_anims` non-empty, a move slot off its EFE list, or no gains row. It is computed per edition by `gen_market.py` from the disc.
  - On 1.5 the live tables are 1.5's (`DIGIMON_DATA` at 0x801F4300).
- Request 1 sets pstat 93:
  - 1 when the partner is level 5;
  - 2 when it is Sukamon (0x27);
  - 3 when the list is empty;
  - otherwise 0, with 94 = level and page 0 in 95-97.
- Request 2 advances the page and wraps after the last.

**MetalEtemon's talk (back room)** is a `18` switch on pstat 93:
- 1: refusal for an Ultimate, e.g. `Thats top shelf already.`
- 2: refusal for a Sukamon, e.g. `Not touching that. No.`
- 3: `Nothing for ya. Scram.`
- 0, the offer:
  1. Name the stage's price: the bits as a number line, and each item through a `09` name code from a pstat.
  2. A yes/no box.
  3. The paged picker: `PAGE` names, "More" and "Never mind". Triangle equals "Never mind".
  4. A confirm box naming the pick with `07 98`.
  5. The checks, in order: the money IF (`0x20` low 5, ≥ price), then each item IF (`0x20` low 4, ≥ count). On the first failure, name what is missing (`Bits short. No credit.`, or the item by `09`), take nothing and end.
  6. Payment: `2B` for the bits, then `29` for each item.
  7. Write 98 and 92 = 3, say `No refunds. Ever.`, and end. The evolution starts after the script ends (Task 2's hook).

- [ ] **Step 1: Write the failing tests.** `verify_market.py market`, on a card with MetalEtemon recruited (631 set), each test from a fresh card:
  - **one purchase per stage on stock**: Fresh to In-Training, In-Training to Rookie, Rookie to Champion and Champion to Ultimate. Each one: pay the exact price, pick the last entry of the last page (so paging is exercised), and check that the partner becomes it, the purse and bag drop by exactly the price, and the gains arrive. On Champion to Ultimate the Tamer level and the +96 h arrive too (Task 2's checks).
  - `short_by_one`: bits at price - 1, then separately one item short. Each is refused with the right line, and the purse and bag are unchanged.
  - `cancel_takes_nothing`: cancel at the yes/no box, at page 2, and at the confirm box. Each takes nothing and evolves nothing.
  - `page_wrap`: "More" past the last page shows page 1. On the last page, entries past the list read empty with no stale name.
  - `refusals`: an Ultimate partner and a Sukamon partner get their lines, and nothing changes.
  - `sukamon_backup`: buy Sukamon from a Rookie, then cure it as `partner.c:1154` does (the stock cure path). It returns to that Rookie species with its pre-purchase base stats.
  - `lists`: for each setup run (stock, `--roster`), the page entries collected across all pages equal `next_level_list` computed offline from the disc by `gen_market.py --print-lists`.
    - An independent check: every species the setup can reach by natural evolution at that level (from its own evolution data) is in the list.
    - Joke forms are in the lists. With the roster on, Gigadramon, Panjyamon and MetalEtemon are among the Ultimates.
  - `item_ultimates_stock`: with the roster off, buy each of Gigadramon (64), Panjyamon (63) and MetalEtemon (65) through a poked target, then fight one battle, save, and Continue. If all three run, they go on an allow list past the bound. If any breaks, it stays out, and the report tells the owner, because the spec names them as included.

  Run them. Expected: FAIL.
- [ ] **Step 2: Implement.** Regenerate and rebuild.
- [ ] **Step 3: Verify.**
  - `market` passes on stock and with `--roster`;
  - Task 2's `spike` and `evofix_off` still pass (or are retired into `market`, saying so);
  - `boss`, `walk` and `saves` pass;
  - all `--check`s, `check_mod_collisions.py` and `verify_setup_package.py` pass.

  Record the page counts per stage and setup in GAME.md. Restore state.toml.
- [ ] **Step 4: Commit:** "Black Market: the full service; paged picker, prices, all-or-nothing payment, refusals".

### Task 7: `market-15`, the Digimon World 1.5 edition

**Files:**
- Modify: `tools/gen_newmap_dw15.py` (`--package market`), `tools/gen_market.py` (drop the 1.5 conflict; keep the text above the marker on rewrite, as `gen_factory.py` does; a 1.5 deny list in `dw_market.inc`), the regenerated manifest, `tools/verify_market.py` (`--dw15`, `--with-factory`), `tools/check_dw15_compat.py`, `tools/verify_setup_package.py`
- Docs: GAME.md (1.5 rows, the table tail on 1.5, item names on 1.5), INTERNALS 3.5 and 4.4, `README.md` (a Black Market row: "Yes: on 1.5 it switches to a 1.5 edition by itself"), `CHANGELOG.md` Unreleased

**Interfaces:**
- Consumes: `gen_newmap_dw15.build(...)`, generalised for the factory. The market's spec gives:
  - feature `market`, edition `market-15` ("Black Market (1.5)", `hidden = true`, `[[requirement]]` on `dw.1_5/dw15`, `[[plugin]] id = "dw.newmaps.market"`);
  - no MAPHEAD tail move: the sections stay at table entry 256, written into 1.5's DG.SCN (LBA 162388) with 1.5 guards;
  - the host and town writes copied with 1.5 guards.

- [ ] **Step 1: Failing check.** `$PY tools/gen_newmap_dw15.py --package market --check` fails with "STALE". The glade and factory `--check`s still pass.
- [ ] **Step 2: Generate.** Assert on the 1.5 image:
  - rows 244-246, 250 and 251 are empty;
  - every copied guard matches;
  - table entries ≥ 227 in 1.5's DG.SCN are not valid offsets;
  - the price items' names match;
  - `tickConditions` and the addresses `dw_market.c` reads are identical or mapped.

  Offline: `check_dw15_compat.py` shows market as `edition` and market-15 as `ok (1.5)`, and `check_mod_collisions.py` and `verify_setup_package.py` pass.
- [ ] **Step 3: Verify in game on 1.5**, each run on a fresh port:
  - `walk --dw15`, `walk --dw15 --wide`, `saves --dw15`, `off --dw15`, `fights --dw15`, `boss --dw15`;
  - `market --dw15` and `market --dw15 --roster`;
  - `walk --dw15 --with-factory`.

  Then on stock: `walk` and `market`. All pass. Restore state.toml and kill every process you started.
- [ ] **Step 4: Commit:** "Black Market: market-15, the Digimon World 1.5 edition".

### Task 8: Docs and the full sweep

**Files:**
- Modify: `docs/GAME.md` (every Black Market fact carries a `[run 2026-..]` tag), `docs/INTERNALS.md` 3.5 (complete), `CHANGELOG.md`

- [ ] **Step 1: Run the whole suite, one run at a time on new ports.**
  - Market: `walk`, `walk --wide`, `saves`, `off`, `fights`, `boss`, `market` on stock, `--roster`, `--dw15` and `--dw15 --roster`.
  - One `market` purchase with each renderer the launcher offers, and one with Smooth 60 FPS on.
  - Factory: `walk`, `fights`, `boss`. Glade: `run1`, `fight`.
  - `verify_dw15_states.py`, `verify_roster15.py`, `verify_roster_evolution.py`.
  - The gates, `verify_setup_package.py`, `verify_disc_patches.py` and every generator's `--check`.

  Expected: all PASS. List the runs with ports in the report.
- [ ] **Step 2: Update the docs** from these runs.
- [ ] **Step 3: Commit:** "Black Market: docs and full test sweep".
