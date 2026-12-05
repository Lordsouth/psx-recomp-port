# Part 8 Phase A: the glade from a folder (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a pack screen (`maps/<name>/` with `map.toml`, `screen.map`, `screen.tfs`, `script.txt`) plays in the stock
game from a rotating map row, reached through an entrance added to a stock screen at run time, with saves that put the
player back on it; the glade ships as the first such folder and plays exactly as it did.

**Architecture:**
- `dw.content` grows a `map` content type. Rows 239-246 and 250-252 that are empty when the plugin activates form a
  map-row `SlotTable`; binding a row writes its `MAP_ENTRIES` row and its MAPHEAD section into guest memory.
- `screen.map`/`screen.tfs` are served by `dw.content`'s existing `readFile` override (and the 21:9 sliver's TFS
  source); `script.txt` is compiled by a new C++ compiler (`content/content_mapscript.{h,cpp}`, shared by the game and
  `content_check`) and served by a new `getScript` filter in `dw.content`.
- Entrances: the `readFile` override becomes a call-original wrap for host MAP reads: after the stock read, if the
  bytes hash to the disc's stock file and the row being loaded is the entrance's host row, the warp slot and door cells
  are written into the buffer before `loadMapEntities` runs.
- Saves: the card names the folder's stock save host (as `dw_newmaps.c` does today); the record (format 6) names the
  screen by key; a load binds it and puts the player back.

**Tech Stack:** C/C++ game plugin (CMake + clang toolchain), Python 3 game-run tools, TOML.

**Spec:** `docs/superpowers/specs/2026-12-04-maps-from-files-design.md` ("The design", "Phases" A).
**Recon (every address, row, file and stock rule below comes from it):**
`.superpowers/sdd/2026-12-04-part8-recon/maps-recon.md` (git-ignored; sections cited as "recon N").

## Global Constraints

- **Keys.** `<pack>:map/<name>` for a folder `maps/<name>/`; `<name>` follows the existing name rule (lowercase
  `a-z0-9_`, CONTENT.md "Keys"). Stock: a file used by exactly one `MAP_ENTRIES` row is `stock:map/<FILE>` (upper case,
  as on the disc: `stock:map/MAYO03`); a file used by several rows is keyed once per row as `stock:map/<FILE>.<row>`
  (`stock:map/YAKA25.65`) and the bare name is not a key. Empty rows have no key. Built from the disc's `MAP_ENTRIES`
  (0x801292D4, 255 rows of 16 B, GAME.md 3.1) and, with no disc, from a committed list made by
  `tools/gen_stock_keys.py` (stock names are allowed in the repo).
- **Stock map hashes.** From a disc only: each stock MAP file's FNV-1a (`content_fnv`) over its whole extent as
  `readFile` delivers it. Used only by the entrance guard.
- **The row pool:** rows 239-246 and 250-252 whose 16-byte `MAP_ENTRIES` row is all zero when `dw.content` activates
  (so rows the factory and market packages still patch in Phase A are excluded; with the factory and market on, the
  pool is 239 and 252). A pack screen holds a row only while bound; exhaustion is a loud error (plan log line
  `ERROR: map rows exhausted: <key> not bound`, counter `content.map.rows_exhausted`), never a reuse.
- **What binds a row:** at every map load (the existing `loadMapCollisionData` override), the current screen if it is
  a pack screen, every map key its `[[exit]]`s and compiled `warp`s name, the previous screen (`PREVIOUS_SCREEN`
  0x80134DA9) if it is a pack row, a record's map key at a load, and (bound by the entrance patch itself, before it
  writes targetMap, since the host's read comes before the map-load hook) the pack screen each applied entrance leads
  to. Everything else bound is swept: the scan names
  `CURRENT_SCREEN` 0x80134DA8, `PREVIOUS_SCREEN`, `TARGET_MAP` 0x80134DE0 and the current screen's exit targets
  (strict) and `WORLD_POOP[100].map` (0x80138504; a pile on a row being freed is removed, as `dw_newmaps.c` does).
- **Test states:** Tasks 1-5's game modes run with the old `glade` feature off (it patches MAYO03 slot 4 and row
  239); `rows_exhausted` turns the factory and market on, so the pool is rows 239 and 252.
- **Script ids** for served pack screens: 241 + (row - 239) for rows 239-246, 249 + (row - 250) for rows 250-252
  (241-251, all free per GAME.md 4.1).
- **`map.toml` format 1 (Phase A fields):** `format = 1`; `name` (string, at most 20 characters, the area card text is
  the stock `loading_name`); `loading_name` (int, a stock loading-name index, default 0); `time_of_day` (bool, default
  true); `[music]` `font` (int), `bank` (int), `variant` (int, the pstat 0xF5 value, default 0); `[[arrival]]` `name`,
  `x`, `y`, `z`, `facing` (0-4095); `[[exit]]` `slot` (0-9, the built file's warp slot), `to` (map key), `arrival`
  (an arrival name of a pack screen, or a stock exit number); `[[entrance]]` `host` (stock map key), `slot` (0-9),
  `cells` (array of `[row, column]`, each 0-99), `back` (`{x, y, z, facing}`: where the player stands in the host on
  the way back), `to` (this screen's arrival name); `[save]` `host` (stock map key), `exit` (the host's stock exit
  number a card names), `spawn` (`{x, y, z, facing}`). Unknown keys are refused, as in every other content file.
- **Script language v1 (Phase A statements).** One statement a line, `#` comments, blocks by keyword:
  `section arrival` | `section talk <5-12>` ... `end` closes a section's body when reached;
  `say "<line>" ["<line>" ...]` (one box, 1-3 lines, each at most 28 characters of `[A-Za-z0-9 .,!?'-]`);
  `battle` (starts the fight with the talking Digimon, `66 00`); `reward flag <stock trigger> items <key> <n>[, <key>
  <n>...] money <bits>` (the glade's haul: room and stack and purse checks, the paid boxes naming each item, the money,
  then the flag; byte-for-byte `newmap_engine.haul_tail`'s output with the glade's own FULL/STACK/PURSE lines, which
  the compiler takes as the fixed v1 texts); `warp <map key> <arrival>`; `end`. Errors name the file, line and
  reason; a script whose compiled size exceeds 0x4000 B is refused.
- **Entrance guard:** applied only when (a) the row `loadMap` is loading (`CURRENT_SCREEN_ID` 0x80134FFE at the read; `TARGET_MAP` reads 0 after CONTINUE, Task 1) is the
  entrance's host row, (b) the bytes just read hash to the host file's stock hash, (c) the host's warp slot is empty in
  those bytes (targetMap -1, as GAME.md 3.1 describes a free slot). Door cells may hold any value and become warp cell
  `110 + slot` (0x72 for slot 4, Task 1). A failed guard logs `entrance <key> -> <host>: not applied: <why>` once per map load, counts
  `content.map.entrance_refused`, and the host loads as read. Conflicts refused at load (both named): two folders on
  the same host row and slot, or overlapping cells on the same host row; a folder on a host spot a shipped package
  patches (the factory's GIAS09 slot 1 and the market's GCAN07 slot 2 and ROOM07 slot 1 in Phase A).
- **Record format 6:** an entry gains an optional `map = "<key> <arrival|-> <x> <z> <facing>"` line. Formats 2-5 still
  read; the writer writes 6. A load with the key's pack missing logs `slot <n>: saved on <key>, whose pack is not
  installed: back at <host>` and loads at the card's host.
- **The glade stays the glade.** The package id `dw.newmaps` and its feature `glade` stay (players' `state.toml`
  files name them); the package carries the folder `dw.glade` (as a pack, loaded only while the feature is on) and no
  overlays or patches. Its trigger stays 630, its row is now any pool row, its script id is served, its art, cast,
  music, rewards and save host are unchanged.
- **Planning rulings** (controller's calls, each with its cost if wrong):
  - Pack flags (the `getTriggerOffset` override) move to Phase B: the glade keeps stock trigger 630 and nothing in
    Phase A sets a pack flag. Wrong: one task added to Phase A.
  - The glade's boss stays in its built MAP file's entity block (as today); characters by key in `map.toml` are
    Phase B. Wrong: none, the glade is unchanged either way.
  - Music is numeric in format 1 (`font`, `bank`, `variant`); names for tracks come with Phase C's tool docs. Wrong:
    an alias table added later; numbers stay valid.
- Unchanged and binding:
  - Every game run goes through the harness (`Game.launch` sets `SDL_AUDIO_DRIVER=dummy`); never launch the game by
    hand. `--seed C:/Users/boura/hdb-world --port <unique> --build <absolute build-debug>`.
  - `build-debug/mods/state.toml` md5 stays `9601ce2354f425a964a51923eb474673`; tools use `dwgame.kept_state`. Never
    stop a running game test partway.
  - THE INVARIANT: no guarded patch inside an overridden function except declining or call-original wraps with an
    `ALLOW` entry (docs/INTERNALS.md 3.6). Manifests change only through their generators.
  - No game data in the repo beyond committed stock name tables. Never `git add docs`, `-A` or `.`; the untracked
    `docs/investigations/2026-11-13-agumon-recruit-hang.md` is not ours.
  - Game knowledge goes in docs/GAME.md with proof tags; modder-facing rules in docs/CONTENT.md.
  - Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A host file changed by something else** (another mod or the 1.5 pack serving MAYO03): the entrance is refused
   with its line, the host plays as read, nothing crashes. Test: Task 1's `entrance_guard` mode.
2. **More pack screens reachable than free rows** (the pool is 2 rows with the factory and market on): the loud error,
   the unbound exit stays inert (its warp cells lead nowhere: the slot is written with targetMap -1), no crash. Test:
   Task 4's `rows_exhausted` mode.
3. **A save made on a pack screen, loaded after the pack is removed:** the player stands at the host and the log says
   why; the card was always loadable. Test: Task 5's `save_missing` mode.
4. **A script that does not compile** (unknown key, a 29-character line, too long): `content_check` names the line;
   the game refuses the folder at load and serves nothing for it (its entrance is not applied). Test: Task 3
   offline cases and Task 4's `bad_script` mode.
5. **A card saved in the glade before this change** (it names MAYO03, as today) loads and plays on; a save state made
   with the old `dw.newmaps` package is refused cleanly ("Load failed slot N"), as Part 7 did for its states. Test:
   Task 6's `old_card` mode; the save-state case is documented in the CHANGELOG.

---

### Task 1: Prove the run-time entrance (the riskiest piece first)

**Files:**
- Create: `content/content_maps.h`, `content/content_maps.cpp` (entrances now; rows and serving join in Task 4)
- Modify: `content/content_assets.cpp` (`ov_read_file` becomes the shared `readFile` entry: slot models as today,
  then entrance patching; registration flag `FO_CREDIT_SELF`), `dw_content.cpp` (a test-build verb),
  `tools/check_mod_collisions.py` (an `ALLOW` entry if the analysis asks for one)
- Create: `tools/verify_maps.py` (modes grow per task; this task adds `entrance_probe`, `entrance_skip`,
  `entrance_guard`)
- Docs: docs/GAME.md (the proven hook point and the `SKIP_MAP_FILE_READ` path, with proof tags)

**Interfaces — Produces:**
- `struct MapEntrance { std::string key; int host_row; int slot; std::vector<std::pair<int,int>> cells; int16_t
  back_x, back_y, back_z, back_facing; int target_row; int target_exit; uint32_t host_hash; };`
- `void content_maps_set_entrances(std::vector<MapEntrance> e);` (replaces the list; Task 4 fills it from folders)
- `bool content_maps_patch_host(uint32_t path_ptr, uint32_t buffer, uint32_t size, std::string* log);` (called by
  `ov_read_file` after the original read; true when it changed the buffer)
- Test-build verb `content map entrance <host row> <slot> <row,col;row,col...> <target row> <target exit>` adds one
  entrance with the host's current stock hash, for tests only.

- [ ] **Write the failing game test** `verify_maps.py entrance_probe`: on the seed, add an entrance on MAYO03 (row 2)
  slot 4, cells rows 22-23 columns 62-67 (the glade's door, recon 2), leading to stock row 1's exit 0; walk the
  partner and tamer into the cells; assert `CURRENT_SCREEN` becomes 1; warp back with the stock return and assert the
  tamer stands on MAYO03 at the entrance's `back` position (within 100 units). `entrance_skip`: the same entrance,
  then a battle on MAYO03 and a return to the field, and a CONTINUE from a card saved on MAYO03: the door still works
  each time (prove which loads skip the MAP read and that the buffer still holds the patched bytes; recon 1.4).
  `entrance_guard`: the verb with a wrong hash: the door is not there (cells stay walls/floor as stock, slot 4 empty)
  and the log has the refusal line.
- [ ] **Run them:** FAIL (no verb).
- [ ] **Implement** the wrap: `ov_read_file` keeps serving slot models first; otherwise, when any entrance names a
  host row, it calls `func_override_call_original(cpu)` and then `content_maps_patch_host`. The warp slot fields are
  the 10-entry columns GAME.md 3.1 gives (x, y, z, rotation, targetMap, targetExit, as `gen_newmap._warps`); door
  cells become `110 + slot` (0x72 for slot 4, Task 1). If `SKIP_MAP_FILE_READ` loads keep the old buffer, prove it and say so in GAME.md; if
  some path rebuilds the host without a read, find a second point and prove it; if no point works, stop and report
  BLOCKED with the evidence (the spec requires this before anything builds on it).
- [ ] **Run them:** PASS. Also `verify_content.py hooks` and `verify_items.py parity` (the `readFile` change must not
  disturb slot models).
- [ ] **Commit** `content: entrances added to a stock screen at run time (proved)`.

### Task 2: The map type, map keys and the folder schema (offline)

**Files:**
- Modify: `content/content_schema.cpp` (type `map`, its rows), `content/content_registry.{h,cpp}` (loading
  `maps/<name>/map.toml`, file presence and size checks, entrance conflicts), `content/content_stock.{h,cpp}`
  (`StockCatalog::maps`, `map_rows`, `map_hashes`), `content/content_check.cpp` (`stock-keys` prints map keys;
  `check` reports maps), `tools/gen_stock_keys.py` and `content/content_stock_names.inc` (committed map names),
  `packs/dw.test/maps/` (a test screen folder; its `screen.map`/`screen.tfs` are copied in by the tests from the
  glade's built files, never committed under packs)
- Test: `tools/test_content_check.py` (new class `Maps`)
- Docs: docs/CONTENT.md "Maps" (replacing "Items and maps — planned" for maps): folder, keys, the Phase A
  `map.toml` fields with one complete example, limits.

**Interfaces — Produces:**
- `StockCatalog::maps` (`std::vector<std::string>`, key names in row order), `map_rows`
  (`std::map<std::string,int>`: key name -> row), `map_hashes` (`std::map<std::string,uint32_t>`: file -> FNV, disc
  only).
- Registry: a `map` entry's fields are reachable through `content_fields`, as for items; `content_map_files(const
  ContentEntry&) -> MapFiles { std::string map_path, tfs_path, script_path; }`.

- [ ] **Write the failing tests** (`Maps`): a good folder loads; refusals with their messages: missing `screen.map`,
  `screen.tfs` or `script.txt`; a MAP or TFS over 0x78800 B; an unknown `map.toml` key; `[[exit]] to` naming an
  unknown key; an arrival named twice; an entrance on a key that is not a stock map; an entrance `slot` outside 0-9 or
  cells outside 0-99; two packs' entrances on the same host and slot (both named); overlapping cells on one host; an
  entrance on GIAS09 slot 1 (a shipped package's spot); `stock-keys` lists `stock:map/MAYO03`, `stock:map/YAKA25.65`
  and `stock:map/YAKA25.232` and not `stock:map/YAKA25` (Task 2 found rows 75/131 are `GIAS06A`/`GIAS06B`).
- [ ] **Run:** FAIL.
- [ ] **Implement** to the Global Constraints' schema.
- [ ] **Run:** PASS; the whole `test_content_check.py` stays green; `gen_content_core.py --check` current.
- [ ] **Commit** `content: the map type, map keys and the folder schema`.

### Task 3: The script compiler (offline)

**Files:**
- Create: `content/content_mapscript.h`, `content/content_mapscript.cpp`
- Modify: `content/content_registry.cpp` (a map's script is compiled at load; failure refuses the folder),
  `CMakeLists.txt` (both the plugin and `content_check` build it)
- Test: `tools/test_content_check.py` (class `MapScript`), using `content_check script <folder>` (new verb: prints the
  compiled bytes as hex, or the error)
- Docs: docs/CONTENT.md "Map scripts" (the v1 statements, one complete example: the glade's script)

**Interfaces — Produces:**
- `struct MapScriptOut { std::vector<uint8_t> bytes; std::vector<std::string> map_keys; };` (`map_keys`: every key a
  `warp` names, for row binding)
- `bool content_mapscript_compile(const std::string& text, const std::string& file, const MapKeyResolver& keys,
  MapScriptOut* out, std::string* err);` with `struct MapKeyResolver { std::function<int(const std::string&)> item;
  std::function<int(const std::string&)> map_row; std::function<std::string(int)> item_name; };` — `item` and
  `map_row` return the bound value or -1; offline (`content_check`) they return a placeholder value (item: its stock
  id, or 128 for a pack item; map: 239) so sizes and errors are checked; `item_name` gives the name the paid boxes
  print.

- [ ] **Write the failing tests:** the glade's script (written as Task 6's `script.txt`: arrival `end`; talk 5 with
  the two boss lines, `battle`, the reward of HAUL and 60000 bits under trigger 630) compiles to bytes equal to the
  shipped `mods/preloaded/packages/dw.newmaps/1.0.0/assets/glade.dg` (trailing zero padding ignored), using the USA
  item names; errors with file and line: an unknown item key, a 29-character line, a 4-line box, a character outside
  the set, `talk 13`, a missing `end`, a script over 0x4000 B; `warp stock:map/MAYO03 0` compiles to `4B 02 00 <sec>`
  per GAME.md 4.6 and lists the key.
- [ ] **Run:** FAIL.
- [ ] **Implement:** the C++ twin of `tools/newmap_engine.py` (`dialog_text`, `say`, `haul_tail`) and the section
  table layout `gen_newmap.boss_script` writes; widths from `tools/dis_script.py`'s `OPS`.
- [ ] **Run:** PASS.
- [ ] **Commit** `content: the map script compiler`.

### Task 4: Rows and serving (the test screen plays)

**Files:**
- Modify: `content/content_maps.{h,cpp}` (the row `SlotTable`, fill and scan, MAPHEAD section writer, the screen
  file server, the `getScript` filter, entrances filled from folders), `content/content_assets.cpp` (`ov_read_file`,
  `ov_file_size`, `ov_read_sectors`, `ov_read_async` serve pack screen files by path), `dw_ws_sliver.c` (a third TFS
  source: the served bytes), `dw_content.cpp` (activation builds the pool; the map-load hook binds and sweeps rows)
- Test: `tools/verify_maps.py` modes `serve`, `rows_exhausted`, `bad_script`; `tools/test_content_check.py` stays
  green

**Interfaces — Consumes:** Task 1's `MapEntrance`/`content_maps_patch_host`; Task 2's catalog and `content_map_files`;
Task 3's `content_mapscript_compile`.
**Produces:**
- `int content_map_row(const std::string& key);` (bound row or -1), `std::string content_map_key(int row);`
  (key of a bound pack row, or empty), `const ContentEntry* content_map_entry(int row);`
- Test-build verbs `content map rows` (each pool row: `row <n> <key|free> refs <r>`) and `content map bind <key>`.

- [ ] **Write the failing game tests:** `serve`: `dw.test` with its test screen (the glade's built files copied in,
  an entrance on MAYO03 slot 4, an exit back to MAYO03, a talk section that says one line): walk in; assert the
  screen's row is a pool row, `content map rows` shows it bound with references, the talk line appears, the TFS is
  served again after a battle (the backdrop is not black: the frame's backdrop region matches the pre-battle shot,
  as `verify_newmap.py fight` checks), the 21:9 sliver draws (widescreen 21:9 on, the sliver region is not blank);
  walk out; after the next map load the row is free. `rows_exhausted`: three test screens chained by exits with the
  factory and market packages on (pool of 2): the third exit is inert, the ERROR line and counter appear, nothing
  crashes. `bad_script`: a test screen whose script names an unknown item: the pack loads without that map (the mod
  report says why), the MAYO03 door is not applied.
- [ ] **Run:** FAIL.
- [ ] **Implement:** fill writes the `MAP_ENTRIES` row (file name from the folder's served name `PK<row>`, flags and
  bank from `[music]`/`time_of_day`, loading name) and a MAPHEAD section (`FB 00 <script id> <row>`, pstat 0xF5 =
  `variant`, `5D <font>`, then FE) laid out in the MAPHEAD tail at 0x801B1D30 + the room GAME.md 4.1 gives, the row's
  pointer repointed; the served MAP's warp slots are written from `[[exit]]` with bound rows (unbound: targetMap -1).
  Prove in the game that MAPHEAD is not re-read after boot (or re-apply after any re-read) and record it in GAME.md.
- [ ] **Run:** PASS; Task 1's modes and `verify_content.py hooks slots_free roster_parity` still PASS.
- [ ] **Commit** `content: pack screens on rotating rows, served from their folders`.

### Task 5: Saves on pack screens

**Files:**
- Modify: `content/content_record.{h,cpp}` (format 6, `RecordEntry::map`), `content/content_saves.{h,cpp}` (the save
  remap for pack rows and the load restore), `dw_content.cpp` (hook order on `createSavegameChecksum` pinned and
  commented), `tools/test_content_check.py` (record format 6 round trip; formats 2-5 still read)
- Test: `tools/verify_maps.py` modes `save_here`, `save_missing`

**Interfaces — Produces:** `RecordEntry::map` (`std::string`, the record's `map` line value, empty when none).

- [ ] **Write the failing tests:** offline: a format 6 entry with `map` round-trips; a format 5 record reads.
  Game `save_here`: save on the test screen (save anywhere on); the card's slot names MAYO03 with the folder's
  `[save] exit` and `spawn` (read the card's +49A/+49C, as `verify_newmap.py run2` does); CONTINUE puts the player on
  the test screen at the saved position (within 100) with the screen's row bound. `save_missing`: the same card with
  `dw.test`'s map folder removed: the player is on MAYO03 at the spawn, the log line names the key.
- [ ] **Run:** FAIL.
- [ ] **Implement:** the remap writes only the payload fields `dw_newmaps.c` writes today (so the roster's payload
  hash stays valid, GAME.md 9.4); the record line carries the key, arrival `-`, and the position.
- [ ] **Run:** PASS; `verify_content.py save_load savestate_slots` and `verify_items.py save_strip carry` still PASS.
- [ ] **Commit** `content: saves on pack screens (record format 6)`.

### Task 6: The glade from a folder

**Files:**
- Create: `mods/preloaded/packages/dw.newmaps/1.0.0/glade-pack/` (the pack `dw.glade`: `pack.toml`,
  `maps/glade/map.toml`, `screen.map`, `screen.tfs`, `script.txt`), generated by `tools/gen_newmap.py` (it now writes
  the folder instead of overlays and patches; the art and scene are unchanged)
- Modify: `mods/preloaded/packages/dw.newmaps/1.0.0/manifest.toml` (through the generator: no overlays, no
  patches, a `[[resource]]` folder loaded as a pack while `glade` is on), `dw_content.cpp` (load the folder as an
  extra pack folder while the feature is on, as the 1.5 toggle's folder), `dw_newmaps.c` (the glade's `k_maps` entry
  and any glade-only code removed; factory and market untouched), `tools/verify_setup_package.py` (`MOD_PAYLOADS`),
  `tools/verify_newmap.py` (its modes run against the folder; `--map spike` and `gen_newmap_spike.py` are retired with
  their docs), `tools/verify_maps.py` (`old_card`)
- Docs: docs/INTERNALS.md 3.1/3.2 rewritten for the folder (and the recon's doc drift fixed: 3.1's row count, 3.2's
  1.5 editions), docs/GAME.md 2.3 (the `lookupFileTable` sentence), docs/CONTENT.md (the glade as the example folder),
  CHANGELOG Unreleased (glade save states from before this change are refused).

- [ ] **Write the failing tests:** `verify_newmap.py run1 run2 fight reward off` against the folder (each asserts what
  it asserts today, with the row read from `content map rows` instead of 239); `verify_maps.py old_card`: a card saved
  in the glade by the old package (made in the test from the seed with the old build's rule: MAYO03 exit 0 and the
  glade spawn) loads at MAYO03 and the door works; `verify_setup_package.py` passes.
- [ ] **Run:** FAIL.
- [ ] **Implement.** If a package `[[resource]]` folder with `default_root = "package"` cannot be read as a pack
  source (recon 1.2, unproven), copy it into `mods/generated/dw.glade/` at activation the way the 1.5 toggle's pack is
  generated, and say so in INTERNALS.
- [ ] **Run:** PASS; `check_mod_collisions.py`, `verify_factory.py walk` and `verify_market.py walk` still PASS
  (rows 240-246, 250-251 untouched).
- [ ] **Commit** `glade: the first map folder`.
