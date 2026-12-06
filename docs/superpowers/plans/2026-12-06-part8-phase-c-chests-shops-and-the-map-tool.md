# Part 8 Phase C: chests, pickups, shops by key, the rest of the script language, the public map tool — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pack screens gain chests, pickups and shops by key, and scripts gain `give`/`take`, `if item`/`if money`,
`choice`, `music` and `shop`. A public tool then builds a screen's files from a layout file and art with circuitry,
shown by one complete example folder for modders.

**Architecture:**
- **Chests and pickups** compile into the screen's arrival section, as all 71 stock chests and 241 stock pickups do
  (SPAWN_CHEST 0x75, SPAWN_ITEM 0x74). A chest's trigger is a pack flag (band id 0x8000+i, the Phase B override), so
  the game's own open path sets it. A one-time pickup is a `pickupItem` call-original wrap that sets its pack flag.
- **Shops** reuse the stock buy/sell code (`CALL_ROUTINE 8`, no overlay). A free, unsaved pstat names the open
  `[[shop]]`, and the existing `dw.content:shop_buy` wrap rewrites the list from it on pool rows. Per-good prices are
  swapped into the arena's price words while the shop is open and restored from host-side originals.
- **The map tool** is a new `tools/mapmaker.py`. It reads a `layout.toml` (primitives, floor, doors, arrivals,
  record spots), renders through `tools/newmap_engine.py` and checks art with Phase D's `tools/newmap_circuit.py`
  gates. It writes `screen.map`, `screen.tfs` and a `map.toml` skeleton.

**Tech Stack:** C/C++ `dw.content` (psxrecomp mod API: function overrides, call-original wraps), Python tools
(`tools/test_content_check.py`, `tools/verify_*.py` harness), TOML.

**Spec:** `docs/superpowers/specs/2026-12-04-maps-from-files-design.md`, phase C. Recon (git-ignored; read it for every
file:line and byte layout): `.superpowers/sdd/2026-12-06-part8-phase-c-recon/phase-c-recon.md`. The plans before this:
`docs/superpowers/plans/2026-12-04-part8-phase-a-glade-from-a-folder.md`, `…/2026-12-05-part8-phase-b-factory-and-market-from-folders.md`.

## Global Constraints

- **Scope (spec "Phases" C):**
  - chests, pickups and giveaways by key;
  - shops on pack screens;
  - the rest of the script language: `choice`, `if` on item count and money, `give`/`take` item or money, `music`,
    `shop`;
  - the public map tool, its documentation and one complete example folder.

  Not in scope: circuitry repaints of the port maps (Phase D), and content on stock screens beyond entrances.
- **Giveaways** are `give item`/`give money` plus the existing `reward`. No other statement.
- **`map.toml` format 1 additions.** Unknown keys are refused, as everywhere.
  - `[[chest]]`, at most 8 a screen (`NUM_CHESTS`):
    - `name` (`a-z0-9_`, once a screen);
    - `item` (an item key, stock or pack);
    - `x`, `z` (world units; the game snaps them to the cell and ignores y);
    - `facing`, one of 0, 1024, 2048, 3072 (any other leaves it unopenable, recon §1);
    - `flag` (optional; default `<screen folder name>_<chest name>`, refused with a pointer to `flag` when that breaks
      the flag name rule).

    The chest's 4×4 blocked cells and its opening cell (4 cells in front, recon §1) must be floor in `screen.map`'s
    collision. The block (written at arrival) must also cover none of these: an `[[arrival]]` spawn's cell, a warp
    strip cell, a map-Digimon record's position cell, another chest's block or opening cell, or a pickup's cell.
    Otherwise the folder is refused, naming the chest and what it covers.
  - `[[pickup]]`, at most 8 a screen (the game's 11 field slots are shared with battle drops):
    - `name`, `item`, `x`, `z` (world units). They convert to the op's cells by the inverse of spawnItem's placement:
      cx = floor((x − 50) / 100) + 50, cy = 50 − floor((z + 50) / 100), so (−1250, 350) is (37, 46). Any x/z inside
      a cell gives that cell, and the item is drawn at the cell's spawnItem point. The cell must be floor;
    - `once` (default true: a pack flag `flag`, defaulting as for chests);
    - `chance` (1-100, default 100; only with `once = false`, as stock's STORE_RANDOM gate).
  - `[[shop]]`, at most 4 a screen:
    - `name` (`a-z0-9_`);
    - `goods`, 1 to 32 tables of `item` (a key) and an optional `price` (1-999999; default the item's own price).
- **Chest and pickup flags are pack flags,** registered in `refuse_bad_scripts` exactly as `[[character]] when` flags
  are (recon §4). A script may test or set them by name.
- **Ruling: pack flags move to a bit area (Task 1)** so chests don't use up a pack.
  - Today a flag takes one of 128 variable rows (32 a pack, `CONTENT_VAR_PER_PACK`), and four screens of chests fill a
    pack. The arena cannot grow (`CONTENT_ARENA_SIZE` 0x28000; a new size rejects every savestate), and 1,728 B are
    free.
  - The new arena block `FLAG_BITS` is 512 B, 4,096 flags across all packs. Each flag name gets a bit at registry load,
    in the call table's order (load order, then folder, then line), so the same packs give the same bits, as the call
    ids do.
  - Variables keep the rows and the 32 / 128 caps. Flags no longer count toward them; they are capped at 4,096 in all,
    with the refusal naming the pack that passes it.
  - **The record is unchanged:** a set flag is still saved as a variable line holding 1, by name, so it survives edits
    and reorders, and cards from Phase B builds load. On load, a known flag name goes to its bit. A line whose name no
    loaded script names any more is handled as an unknown variable is today.
  - A New Game and a card with no record entry clear the bits. The name rule and the "a name is a flag or a variable,
    not both" refusal stay.
  - Cost if wrong: one more record migration. Taking the 32-name ceiling instead would be permanent once chest flags
    sit in players' records.
- **Script language additions** (errors name file, line and reason):
  - `give item <key> <1-99>` → `28 00 item n`;
  - `take item <key> <1-99>` → `29 00 item n`;
  - `give money <1-999999>` → `2A 00 s32`;
  - `take money <1-999999>` → `2B 00 s32`;
  - `if item <key> <op> <0-99>` → IF cond `24`, and `if money <op> <0-999999>` → IF cond `25`. The op maps
    `== != < <= > >=` to the game's `0 1 5 3 4 2`. The jump operand sits at +10 (item) and +12 (money), not the
    trigger form's +8, so the fix-up list stores each form's offset;
  - **Pack items with no value at serve time:**
    - `if item` evaluates its comparison at compile time with count 0, and emits only the branch that holds: `== 0`,
      `<= n` and `< n` (n > 0) take the true branch.
    - `give item`, `take item`, a chest with its flag clear, and a pickup are skipped with a WARN line, as `warp` and
      `reward` are (`content.map.script_skipped`).
  - `give item` on a full bag gives nothing and sets trigger 0, as stock does (`if trigger 0` reads it). CONTENT.md says
    so, and says to use `reward` for anything that must not be lost: `give` then `set flag` can drop it.
  - `choice "<row>" "<row>" ["<row>"]` then `case 1` … `case n` … `endchoice`, with 2 or 3 rows.
    - The compiler emits `1B FD` (the tamer speaks the selection, as stock does) before the selection in every
      section. A named speaker draws 3 rows, so the cap is 3 everywhere, confirmed in the game in Task 4's first step.
      After the choice, the section's own owner is set again before its next box.
    - Rows follow the `say` rules. Every row has exactly one `case`, in order. Triangle runs the last case.
    - A choice counts as one level of the 8-deep `if` nesting.
  - `music <font 0-33> [variant <0-10>]` → `1E 00 F5 v`, `5D font`, then `64 24` (re-read the screen's TFS, which the
    font load overwrites, recon §2) **if Task 5's first step shows it is needed**. Font 0 is `5D FF` (reset);
  - `shop <name>`, talk sections only.
- **Shops on pool rows:**
  - `SHOP_PSTAT = 46` (free, unsaved: GAME.md 4.7; 45 is the service owner).
  - `shop <name>` compiles to: `1B <talk id>`, `1E 00 2E <k+1>` (k = the shop's index in the screen's `[[shop]]`s),
    `1C 00 80 01` (trigger 0x180, the `found` gate), `1D 00 03 00`, `1E 00 FE <talk id>`, `64 08`,
    `1D 00 80 01`, `1E 00 2E 00`.
  - In `ov_shop_buy`, when `CURRENT_SCREEN_ID` is a pool row and pstat 46 > 0, the original's rows are replaced by the
    shop's goods in order (stock values and bound pack values, `list_flag`). A good whose pack item cannot bind is
    skipped with one log line.
  - **Prices:** each time the wrap builds the list (bind first, then swap), the arena price word (+0x14) of each
    listed item takes the good's price.
    - The original is never captured from guest memory. It is always the price the registry writes that row from: the
      bound pack item's `price`, an override's, or the stock row's source. The list is refilled after every purchase,
      and a captured "original" would then already be swapped.
    - **Restore:** whenever pstat 46 is 0 (checked in `content_vblank`), and at every map-load sweep and save-state
      load, every goods row of every `[[shop]]` on the current screen is rewritten from that source. Restoring an
      already-correct word does nothing.
    - So restore needs no host memory of what was swapped, and a save state taken in a shop, loaded in a fresh
      process, comes back right.
  - The keeper's lines are MAPHEAD section 0x4C4's, as for any species the stock list lacks (recon §3).
- **The map tool** is a new file, `tools/mapmaker.py`. It imports `newmap_engine` and `newmap_circuit` (Phase D) and
  does not edit `gen_factory.py`, `gen_newmap.py` or `gen_market.py`.
  - Its input is `layout.toml` (schema owned by Task 7).
  - Its output is `screen.map`, `screen.tfs` and `map.toml`, with `[[arrival]]`, `[[exit]]` stubs per door and a
    `[save]` stub.
  - It refuses art that fails `newmap_circuit.check_gates`.
  - It needs no image model: with no painting it renders the guide with procedural circuitry that passes the gates.
- **Prove first.** Three mechanisms have never run in the game:
  - a chest on a band flag holding a pack item (Task 2);
  - `64 24` after a mid-script font load (Task 5);
  - `CALL_ROUTINE 8` on a pool row (Task 6).

  Each of those tasks runs a hand-assembled script first, before any schema or compiler work, served through a
  test-only path (`DW_TEST_HOOKS`). If the mechanism fails, the implementer stops and reports BLOCKED with the log.
- **Phase D dependency:** Task 7 needs `tools/newmap_circuit.py` on main. When Task 7 is due, the controller checks
  `git log main -- tools/newmap_circuit.py`. If it is absent, the controller asks the owner to merge Phase D (the
  owner's call), then merges main into `feat/part8-phase-c` before dispatching Task 7.
- **Phase D conflict zones:** don't touch `tools/gen_factory.py`, `tools/gen_newmap.py`, `tools/gen_market.py`,
  `tools/verify_setup_package.py` or the "Maps" intro paragraph of `docs/CONTENT.md`. Edit `docs/INTERNALS.md` and
  `CHANGELOG.md` only in Task 8.
- **Unchanged and binding:**
  - Every game run goes through the harness (`Game.launch` sets `SDL_AUDIO_DRIVER=dummy`); never launch the game by
    hand. Use `--seed C:/Users/boura/hdb-world --port <unique in 8800-8899> --build <absolute build-debug>`, and never
    ports 8020 or 8765.
  - Run one test chain at a time.
  - `build-debug/mods/state.toml` md5 stays `9601ce2354f425a964a51923eb474673`.
  - Test tools empty `<build>/mods/packs` and never delete it. Never run a tool with its cwd inside
    `build-debug/verify_content/<mode>`. Never stop a game or process you did not start.
  - THE INVARIANT: no guarded patch inside an overridden function, except declining or call-original wraps with an
    `ALLOW` entry in `tools/check_mod_collisions.py` (docs/INTERNALS.md 3.6). Manifests change only through their
    generators.
  - No game data in the repo beyond committed stock name tables. Test art is copied from built port-map files at test
    time, never committed under `packs/`. The example folder's art is the tool's own procedural output, which is
    original and may be committed.
  - Never run `git add docs`, `-A` or `.`; add exact paths. The untracked
    `docs/investigations/2026-11-13-agumon-recruit-hang.md` is not ours.
  - Game knowledge goes in docs/GAME.md with proof tags, and claims not yet run are marked so. Modder-facing rules go in
    docs/CONTENT.md, updated by the task that adds each feature.
  - Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **Test screens:** use `packs/dw.test` screens entered at MAYO03 slot 4 (the glade's door), so the glade is off.
  Copy a built pair with floor room (AFAC2, as `verify_maps.py service_pack` does) at test time.

## Review Focus

1. **A full bag at a chest:** the chest stays closed, its flag stays clear and nothing is lost. Emptying the bag and
   opening it again gives the item once. Test: Task 2 `chest` mode, full-bag case.
2. **A pack item in a chest whose pack item cannot bind:** the chest compiles to nothing with a WARN line, and the rest
   of the arrival plays. A chest whose flag is already set shows open and empty, binds nothing (it compiles item 0)
   and still plays when the item cannot bind. Test: Task 2 offline `test_opened_chest_binds_nothing`, plus the `chest`
   mode's forced-unbound case.
3. **A save state taken while a pack shop is open,** loaded after the shop closed or on another screen: every listed
   item's price is its own again. Test: Task 6 `shop` mode, save-state case.
4. **Triangle on a `choice`** runs the last case, and nothing falls through between cases. Test: Task 4 offline jump
   targets, plus the `choice` mode's cancel press.
5. **`music` on a scrolling screen across a time-of-day change:** tiles and palettes are intact after the font change.
   Test: Task 5 `music` mode, with the camera scrolled after the change and the clock pushed past 16:00.

---

### Task 1: Pack flags in a bit area

**Files:**
- Modify:
  - `tools/gen_content_core.py` LAYOUT: append `("FLAG_BITS", 1, 512)` after `FLAG_SCRATCH`, regenerated into
    `content/dw_content_layout.inc`. The size stays 0x28000, so `--check` passes after regeneration.
  - `content/content_flags.{h,cpp}`: each flag call entry gets a bit index; the override's flag test, set and clear
    read and write `FLAG_BITS`.
  - `content/content_registry.cpp`: `refuse_storage` counts variables only toward 32 / 128 and flags toward 4,096.
  - `content/content_saves.{h,cpp}`: the record write emits set flags as `name = 1` variable lines; the load and the
    New Game / no-entry clears route known flag names to their bits.
  - `dw_content.cpp`: the test verb `content flag <pack> <name>` reads the bit.
  - `docs/CONTENT.md` "Pack flags and variables" (the caps), `docs/GAME.md` 4.8 (the band's storage).
- Test: `test_content_check.py` class `MapScriptFlags` (existing: update the cap tests) and `FlagBits` (new);
  `verify_maps.py flags` (existing mode, extended).

**Interfaces:**
- Consumes: Phase B's call table and override.
- Produces: `int content_flag_bit(int pack, const std::string& name)` (-1 if unknown), and the guarantee that every
  flag, including Tasks 2-3's chest and pickup flags, lives in `FLAG_BITS`.

- [ ] **Step 1: Offline tests:**
  - `FlagBits.test_caps`: a pack using 40 flag names and 32 variables loads; 33 variables are refused as before;
    4,097 flags across packs are refused, naming the pack.
  - `FlagBits.test_bits_stable`: the same packs give the same bits, as `test_ids_are_stable` does.
  - Update `MapScriptFlags.test_storage_caps` to the new rule.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Game test** `verify_maps.py flags`:
  - Every existing case passes.
  - New: a card written by the Phase B build (fixture: write the record with a flag as a variable line holding 1)
    loads with the flag set.
  - New: a save state taken with a flag set and loaded after clearing it shows it set.
  - Also `verify_factory.py boss` and `verify_market.py boss`: their reward flags are stock triggers, unaffected, but
    they prove that the flagged talks still run.
  - Expected: all PASS.
- [ ] **Step 5: Commit** `content: pack flags in their own bit area`.

### Task 2: Chests by key

**Files:**
- Modify:
  - `content/content_schema.cpp`: `MAP_CHEST`;
  - `content/content_registry.cpp`: `check_map` (count, facing, floor cells, flag name), and flag interning in
    `refuse_bad_scripts`;
  - `content/content_mapscript.{h,cpp}`: a `MapSpawns` input whose chests compile into the arrival, synthesising it
    when absent;
  - the four compile sites (recon §4): the registry check, the activation pre-compile, `map_get_script` and
    `content_check script`;
  - `docs/CONTENT.md` (a new "Chests and pickups" subsection under Maps);
  - `docs/GAME.md` 4.6 (SPAWN_CHEST facts, and the SPAWN_ITEM operands are cells), with proof tags.
- Test:
  - `tools/test_content_check.py`, class `MapChests`;
  - `tools/verify_maps.py`, new mode `chest`;
  - a new `packs/dw.test/maps/chests/` (`map.toml` and `script.txt` only).

**Interfaces:**
- Consumes: `content_call_find(calls, pack, {CallKind::Flag, name})` (Phase B), `content_items_bind`, `content_var_get`,
  `content_map_shape()` collision.
- Produces:
  - `struct MapChest { std::string name, item, flag; int x, z, facing; }`;
  - `struct MapPickup { std::string name, item, flag; int x, z; bool once; int chance; }` (filled in Task 3);
  - `struct MapShop { std::string name; std::vector<std::pair<std::string,int>> goods; }` (filled in Task 6; price 0 =
    the item's own);
  - all three in the registry's map entry, and `struct MapSpawns { const std::vector<MapChest>* chests; const
    std::vector<MapPickup>* pickups; const std::vector<MapShop>* shops; }` passed to `content_mapscript_compile`
    (null members allowed).

- [ ] **Step 0: Prove it in the game first.** Serve a hand-assembled arrival with `75 <gem value> …
  <flag id>` on dw.test's screen, through a `DW_TEST_HOOKS` path. Open it: the box names the pack item, the bag gains
  it and the flag reads 1. Re-enter: it shows open. If any part fails, stop and report BLOCKED with the log.
- [ ] **Step 1: Offline tests** in `MapChests`:
  - `test_chest_bytes`: one chest of `stock:item/meat` at (350, -850), facing 1024, flag `c1`, gives an arrival whose
    first op is `75 <meat id> 5E 01 00 00 AE FC 00 04 <flag id>`, flag id ≥ 0x8000, before the script's own arrival
    body.
  - `test_auto_flag`: no `flag` on chest `gem` in folder `chests` gives the name `chests_gem`. A folder name that makes
    it longer than the rule allows is refused, naming `flag`.
  - `test_limits`: each refused with its reason: 9 chests, facing 512, a chest on a wall cell, a block covering an
    arrival spawn, a warp strip cell, a record's position or another chest's opening cell.
  - `test_flag_shared`: a script's `if flag <chest flag>` uses the chest's id, and a chest flag named like a variable
    is refused.
  - `test_opened_chest_binds_nothing`: through the serve compile with the flag reading 1, the chest op carries item 0
    and no bind is asked for.
- [ ] **Step 2: Run** `python tools/test_content_check.py MapChests`. Expected: FAIL.
- [ ] **Step 3: Implement** the schema, checks, spawns input and compile sites. A chest whose pack item cannot bind
  at serve, with its flag clear, is skipped with
  `WARN: script <id>: <key>'s map.toml: chest <name>: <item> has no value now, so this chest is not placed`
  (`content.map.script_skipped`).
- [ ] **Step 4: Game test** `verify_maps.py chest`, with dw.test's `chests` screen (two chests: a stock item, and
  `dw.test:item/gem`):
  - Open both. The bag gains each item, `content flag dw.test <flag>` prints 1, and the box names the pack item.
  - Leave and re-enter. Both chests show open (`CHEST_ARRAY[i].isTaken` = 1), and reopening says empty.
  - Full bag (`set_bag`): the chest stays closed, its flag stays 0 and the bag is unchanged. Free a slot: it gives the
    item once.
  - Card round trip: the flags hold.
  - Expected: `RESULT chest: PASS`.
- [ ] **Step 5: Commit** `content: chests by key on pack screens`.

### Task 3: Pickups by key

**Files:**
- Modify:
  - `content_schema.cpp` (`MAP_PICKUP`);
  - `content_registry.cpp` (checks, flags);
  - `content_mapscript.cpp`: each pickup compiles in the arrival as `SPAWN_ITEM`, under `if not flag` when `once`,
    and under `24 00 <PSTAT_SCRATCH> 99` with an IF `pstat <= chance-1` when `chance < 100`;
  - `content/content_items.cpp` or a new small file: a call-original wrap on `pickupItem` (0x800C5490). It reads
    `DROPPED_ITEMS[a0]` (type, cells) first. When v0 != 0 on a pool row, it matches the screen's `once` pickups by
    cells and item, and sets that flag's bit (`content_flag_bit`, Task 1).
  - `docs/CONTENT.md`, `docs/GAME.md` (pickups: no flag in stock, the cell operands, the wrap).
- Test: `MapPickups` in `test_content_check.py`; `verify_maps.py` mode `pickup` (extend dw.test's `chests` screen).

**Interfaces:**
- Consumes: Task 2's `MapPickup` and `MapSpawns`.
- Produces: none for later tasks.

- [ ] **Step 1: Offline tests** in `MapPickups`:
  - `test_pickup_cells`: (−1250, 350) gives `74 <id> 25 00 2E 00` (cells 37, 46: spawnItem puts cell (cx, cy) at ((cx-50)*100+50, (50-cy)*100-50), recon §1).
  - `test_once_wraps_in_flag`: the IF on the flag jumps past the op.
  - `test_chance`: `once = false`, `chance = 40` gives `24 00 5A 63` then an IF pstat 90 ≤ 39.
  - `test_limits`: 9 pickups, `chance` with `once = true`, and chance 0 are each refused.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** Run `tools/check_mod_collisions.py`, and add an `ALLOW` entry only if it asks for one.
- [ ] **Step 4: Game test** `verify_maps.py pickup`:
  - Pick up a `once` pack-item pickup. Bag +1, the flag is 1, and after re-entering it is gone.
  - Full bag: it stays on the field and the flag stays 0.
  - A `once = false` pickup respawns on re-entry.
  - Expected: `RESULT pickup: PASS`.
- [ ] **Step 5: Commit** `content: pickups by key, one-time by flag`.

### Task 4: give, take, item and money tests, choices

**Files:**
- Modify:
  - `content/content_mapscript.{h,cpp}`: the statements, the per-form IF jump offset in the fix-up list, and the
    choice block;
  - `docs/CONTENT.md` "Map scripts" table and errors;
  - `docs/GAME.md` 4.3/4.5 (IF forms 0x24/0x25 with their jump offsets, SET_SELECTION cancel), with proof tags.
- Test:
  - `MapScriptOps` in `test_content_check.py`;
  - `verify_maps.py` mode `ops`, with a dw.test screen `ops` whose talk offers a choice (buy / sell / leave) that
    gives or takes an item and money behind `if money`/`if item`.

**Interfaces:**
- Consumes: Phase B's block stack and `MapKeyResolver::item`.
- Produces: none for later tasks (Task 6's `shop` is a separate statement).

- [ ] **Step 0: Confirm the row cap.** Serve a hand-assembled `1B FD` selection of 3 rows, and one of 4, through the
  test path. Screenshot or read each box: 3 rows are drawn and the 4th is not. If 4 draw, the cap becomes 4 (record
  the ruling in the report).
- [ ] **Step 1: Offline tests** in `MapScriptOps`:
  - `test_give_take_bytes`: the four statements emit the Global Constraints bytes. `give item x 0` and `100` are
    refused.
  - `test_if_item_offset`: `if item stock:item/meat >= 3` / `say "A"` / `else` / `say "B"` / `endif`. The IF is 14 B,
    and its jump (at +10) lands on `say "B"`. For `if money < 500`, the IF is 16 B with its jump at +12.
  - `test_ops_map`: each `<op>` emits its game code (`== 0`, `!= 1`, `< 5`, `<= 3`, `> 4`, `>= 2`).
  - `test_choice_jumps`: three cases. Each row's offset lands on its case body, the cancel target runs the last case,
    each case ends with a jump past `endchoice`, and nothing falls through.
  - `test_choice_owner`: the selection is preceded by `1B FD`, and a talk section's next box sets its owner again.
  - `test_choice_limits`: each refused with the line: 1 row, 4 rows, a missing `case`, a `case` out of order, and a
    ninth nesting level.
  - `test_unbound_item_test`: with an unbound pack item, `if item <k> == 0` emits only its true branch and
    `if item <k> >= 1` only its false branch. `give item <k> 1` is skipped with a WARN line.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Game test** `verify_maps.py ops`:
  - Pick each choice row. Money and bag change as the branches say, and `take money` past the purse leaves 0.
  - A Triangle press runs the last case.
  - Expected: `RESULT ops: PASS`.
- [ ] **Step 5: Commit** `content: give, take, item and money tests, choices in map scripts`.

### Task 5: music

**Files:**
- Modify:
  - `content/content_mapscript.cpp`;
  - `docs/CONTENT.md`;
  - `docs/GAME.md` (the font load overwrites the resident TFS, and the re-read; proof tags).
- Test: `MapScriptMusic` in `test_content_check.py`; `verify_maps.py` mode `music`.

**Interfaces:**
- Consumes: nothing new.
- Produces: nothing.

- [ ] **Step 0: Prove it in the game first.** Run a hand-assembled talk, `1E 00 F5 01 5D 0C`, with and without a
  following `64 24`, through the test path, on the dw.test screen.
  - After each talk, hash the resident TFS (0x80010000, the served length) against the served file.
  - Walk so the camera scrolls, and push the clock past 16:00. Compare the palettes the time-of-day code loads with
    the served file's.
  - Record both outcomes for GAME.md. If the `64 24` form is not intact, stop and report BLOCKED with the log.
  - If the plain form is intact too, the ruling is to drop `64 24`: the statement emits the shorter form, and the
    report says so.
- [ ] **Step 1: Offline test** `test_music_bytes`: `music 12 variant 1` emits `1E 00 F5 01 5D 0C` followed by `64 24`
  if Step 0 kept it, `music 0` emits `5D FF`, and font 34 is refused.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Game test** `verify_maps.py music`, on the dw.test screen with a talk that runs `music 12`:
  - After the talk, the playing font is 12.
  - Hash the resident TFS (0x80010000, the served length) against the served file after the talk: equal.
  - Walk so the camera scrolls, and push the clock past 16:00. No error is logged, and the palettes the time-of-day
    code loads equal the served file's.
  - Expected: `RESULT music: PASS`.
- [ ] **Step 5: Commit** `content: music in map scripts`.

### Task 6: Shops on pack screens

**Files:**
- Modify:
  - `content_schema.cpp` (`MAP_SHOP`);
  - `content_registry.cpp` (checks: goods keys, price range, 32 goods, 4 shops, unique names);
  - `content_mapscript.cpp` (`shop`);
  - `content/content_items.cpp` (`ov_shop_buy` on pool rows; the price swap, and the restore from the registry's
    source price, Global Constraints);
  - `dw_content.cpp` (`content_vblank`: restore when pstat 46 is 0; the map-load sweep restore; the test verb
    `content shop open` prints pstat 46 and the swapped values);
  - `docs/CONTENT.md` (a "Shops on pack screens" subsection; "Items: Shops" gains pool rows);
  - `docs/GAME.md` 17.11 (a shop opened on a pool row, the `found` gate, the keeper section 0x4C4, the price swap;
    proof tags).
- Test: `MapShops` in `test_content_check.py`; `verify_maps.py` mode `shop` (dw.test screen `shop`: one shop with a
  stock good at its own price, a stock good at a set price and `dw.test:item/gem` at a set price).

**Interfaces:**
- Consumes: Task 2's `MapShop`/`MapSpawns`, and `pack_rows`/`list_flag` in `content_items.cpp`.
- Produces: nothing for later tasks.

- [ ] **Step 0: Prove it in the game first.** On dw.test's screen, serve a hand-assembled talk with the Global
  Constraints `shop` bytes (pstat 46 set, trigger 0x180, `64 08`), through the test path. The shop opens with the
  stock list (item 0), a purchase works, and the talk ends with control back. If it fails, stop and report BLOCKED
  with the log.
- [ ] **Step 1: Offline tests** in `MapShops`:
  - `test_shop_bytes`: `shop corner` in talk 6, with `corner` the second shop, emits the Global Constraints sequence
    with `<k+1>` = 2 and talk id 6.
  - `test_shop_refusals`: `shop` in the arrival, an unknown shop name, 33 goods, price 0 and an unknown good key are
    each refused with the reason.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Game test** `verify_maps.py shop`, using `verify_items.py`'s list helpers:
  - The list has exactly the three goods in order (not item 0), with the set prices in the list and the amount box.
  - Buying the gem takes the set price and adds it to the bag. A purse short of the price greys the row.
  - Close the shop. Every listed item's price word is its own again.
  - Save a state with the shop open, then quit the game and start a fresh one (a new process). Load the state and close
    the shop: every listed item's price word is its own again. Also load it after the shop was closed in the same
    process: the same.
  - A stock shop (row 216) still lists as before (`verify_items.py buy` passes).
  - Expected: `RESULT shop: PASS`.
- [ ] **Step 5: Commit** `content: shops on pack screens`.

### Task 7: The public map tool

**Precondition:** `tools/newmap_circuit.py` is on this branch (Global Constraints, Phase D dependency).

**Files:**
- Create:
  - `tools/mapmaker.py` (CLI: `build <layout.toml> <out folder> [--art <png>]`, `check <layout.toml> [--art <png>]`,
    `guide <layout.toml> <out.png>` for painters);
  - `tools/test_mapmaker.py` (unittest).
- Modify: `docs/CONTENT.md` (a "Building a screen: tools/mapmaker.py" subsection, with the layout schema and an
  example).

**Interfaces:**
- Consumes:
  - `newmap_engine.Screen`, `trace`, `guide`, `labels`, `classify`, `collision`, `build_map`, `build_tfs`, sprites;
  - `newmap_circuit.lay`, `gates`, `check_gates`;
  - the glade camera, as `gen_factory.py` takes it. Read `gen_factory.make_screen`/`warps`/`check_screen` for the
    door-strip and reach rules and reimplement what the tool needs; don't import gen_factory.
- Produces: `layout.toml` format 1, owned and documented here:
  - `camera = "glade"` (the only one);
  - `[ground]`, the floor shape: rectangles and ellipses in world units;
  - `[[prop]]`: `box`/`cyl`/`ell`, with `c`, `r`, `y0`/`y1`, `material`;
  - `[[door]]`: `slot` 0-9, `strip` cells, `spawn` x/z/facing;
  - `[[arrival]]` (named spawns);
  - `[[spot]]`: map-Digimon record places, with x/z/facing/talk id, and `digimon` as a stock key for the built record;
  - `[circuit]`: `seed`, and `density` within the gate's range.

- [ ] **Step 1: Tests** in `test_mapmaker.py`:
  - `test_build_fixture`: with a small fixture
    `tools/testdata/mapmaker/layout.toml`. `build` writes three files. The MAP passes the registry's checks
    (`content_check check` on a temp pack holding it), and the TFS length matches the tiles.
  - `test_unreachable_door_refused`: a door strip cut off from every arrival is refused, naming the door.
  - `test_art_without_circuitry_refused`: a flat-colour `--art` fails `check_gates` with its numbers.
  - `test_procedural_passes`: no `--art` passes the gates.
  - `test_skeleton_toml`: the written `map.toml` parses under `content_check schema map`, with one arrival per door,
    `[[exit]]` stubs and a `[save]` stub.
  - `test_deterministic`: two builds are byte-identical.
- [ ] **Step 2: Run** `python tools/test_mapmaker.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Game smoke test:** copy the fixture's build into a temp pack with an entrance at MAYO03 slot 4, then
  walk in and out with `verify_maps.py`'s `walk_in` (a new mode `mapmaker`). Expected: `RESULT mapmaker: PASS`.
- [ ] **Step 5: Commit** `tools: mapmaker, the public map builder`.

### Task 8: The example folder, docs and the sweep

**Files:**
- Create: `examples/maps/` (README.md, `layout.toml`, and the pack `example.workshop/` with `pack.toml` and
  `maps/workshop/`: the four files built by mapmaker, plus `script.txt`).
  - The example showcases one `[[character]]` with talk, a `choice`, a `[[shop]]` with `shop`, two chests (one stock
    item, one pack item the pack defines with a synthetic icon), a `once` pickup, `music`, `give`/`if money`, an exit
    and an entrance on a stock screen.
  - The entrance host and slot are chosen so that no shipped package uses them; check with `content_check`, every port
    map on.
- Modify:
  - `docs/CONTENT.md` (remove "Items and maps — planned", point Maps at the example);
  - `docs/INTERNALS.md` (the shop price swap, the pickup wrap);
  - `CHANGELOG.md` (unreleased: Phase C);
  - `DEVELOPING.md` (the new tools and the example).
- Test: `verify_maps.py` mode `example`. Install `examples/maps/example.workshop` and enter by its entrance, then:
  - open both chests;
  - buy one good;
  - take the pickup;
  - run the choice;
  - leave by the exit.

- [ ] **Step 1: Build the example** with `python tools/mapmaker.py build examples/maps/layout.toml
  examples/maps/example.workshop/maps/workshop`. `content_check check examples/maps` reports no refusals, with and
  without the port maps' packs beside it.
- [ ] **Step 2: Game test** `verify_maps.py example`. Expected: `RESULT example: PASS`.
- [ ] **Step 3: Docs.**
- [ ] **Step 4: The sweep:** rerun the full Phase B sweep (scratchpad `final_verify_b.sh`'s list) plus Phase C's modes
  `chest`, `pickup`, `ops`, `music`, `shop`, `mapmaker` and `example`. Known flakes (memory) get one rerun.
- [ ] **Step 5: Commit** `docs, example: Part 8 Phase C`.
