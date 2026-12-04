# Part 7 Phase C: players get them (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a player buys pack items in stock shops and the merit shop, wins them from enemies and uses them, in an
ordinary game; the 1.5 converter emits the Glimpup Gem and hands back the Gems a 1.5 save lost.

**Architecture:**
- Shops: two new call-original wraps append pack rows after the stock rows: `shopFillBuyItemList` 0x800FA834 (rows
  whose `sold_at` names the open shop's key) and `shopFillMeritItemList` 0x801072C4 (rows with `merit_price` > 0).
  The open shop is the map row (`CURRENT_SCREEN_ID` u16 0x80134FFE), plus pstat 24 on row 217. The rest of the buy
  and merit paths already reads the relocated tables (recon 2.1, 3).
- Drops: `plan_entry` binds a pack `drop_item` key when it writes the row (a stock override pins the slot for the
  session; a pack Digimon pins it while its own slot is bound). The item scan counts live Digimon rows' drop bytes.
  No battle hook: dw.core already retargets the end box's re-read (recon 4.4).
- Glimpup Gem: converter v9 emits `dw15:item/glimpup_gem`; a one-time pass in `dw15_saves_run` writes the Gems as
  record `items` lines; the marker goes to format 2.

**Tech Stack:** C/C++ game plugin (CMake + clang toolchain), Python 3 game-run tools, TOML.

**Spec:** `docs/superpowers/specs/2026-12-02-items-from-files-design.md` (Phase C: "Getting items", "The Glimpup Gem
hand-back", "Phases").
**Recon (read it: every address, guard word, script fact and stock rule below comes from it):**
`.superpowers/sdd/2026-12-04-part7-phase-c-recon/acquire-recon.md` (git-ignored; sections cited as "recon N").
Phase A/B code: `content/content_items.{h,cpp}`, `content/content_effects.{h,cpp}`; modder reference: docs/CONTENT.md
"Items".

## Global Constraints

- **Shop keys** (port-defined, a fixed table; `content_check stock-keys` prints them in the appendix):

  | Key | Matches at the buy-list wrap |
  |---|---|
  | `stock:shop/market_manager` | row 131 |
  | `stock:shop/betamon` | rows 180-203 |
  | `stock:shop/item_shop` | row 216 |
  | `stock:shop/secret_numemon` | row 217, pstat 24 = 0 |
  | `stock:shop/secret_mojyamon` | row 217, pstat 24 = 1 |
  | `stock:shop/secret_mamemon` | row 217, pstat 24 = 2 |
  | `stock:shop/secret_devimon` | row 217, pstat 24 = 3 |

  Any other row (the developer menu's shop on rows 204/218 included) gets no pack rows.
- **`sold_at`**: a list of 1-7 shop keys, pack items only. A stock item override naming it is refused ("sold_at:
  pack items only"). An unknown key is refused (`sold_at[<n>]: unknown shop key '<k>'`).
- **Warnings** (load, not refuse): a sold item with `price` 0 ("free in the shop"), `price` > 9999 or `merit_price`
  > 9999 ("the shop prints 4 digits"), more than 100 pack items on one shop key ("a shop lists at most 128 rows; the
  fullest stock shop has 19"); and (Task 3) more than 32 distinct pack items pinned by stock Digimon overrides'
  `drop_item` ("each pinned item holds one of 127 item slots all session").
- **Row order and flags:** pack rows follow the stock rows, in pack item key order; the flag is the stock rule for
  that list (recon 2.1 step 1 for buy, recon 3 for merit), except a merit pack row is 0 when a stack of it holds 99
  (stock rows unchanged; the stock quirk is documented, not fixed). The list stops at 128 rows with one logged line.
- **A failed bind skips that row** with a logged line (`shop <key>: <item> not listed: <why>`); the list still
  opens. Bought stacks are strict bag references (Phase A scan); unbought listed values are freed at the next sweep.
- **Drops:** `drop_item` takes a pack item key on a stock Digimon override and on a pack Digimon. Bind failure writes
  0xFF with an ERROR naming the Digimon and the item; the Digimon still loads. `raise.favorite_food` with a pack key
  stays "not applied yet" (its stock x1.4/+2 bonus lives in `handleFood`, which pack food never runs; recon 4.4); its
  line and comments stop promising Phase C and say "a pack item cannot be a favourite food".
- **Hooks:** `dw.content:shop_buy` (guard `0x27BDFFD0 0xAFBF002C 0xAFB60028 0xAFB50024`) and `dw.content:shop_merit`
  (guard `0x8F859440 0x3C018014 0x9026D4CE 0x8CA40000`), both call-original, `FO_CREDIT_SELF`, each with an `ALLOW`
  entry for `dw.core` in `tools/check_mod_collisions.py` (recon 2.2, 3).
- **Glimpup Gem item** (`dw15:item/glimpup_gem`, recon 6.2): name "Glimpup Gem" (asserted from 1.5's ITEM_PARA[127]),
  description "Digivolve to Veemon!", price 0, merit 0, `use = "field"`, droppable, `sort = "evolution"`, evolve into
  `dw15:digimon/veemon` from `["stock:digimon/agumon"]`, icon cut from the stock disc's ITEM.TIM cell 127 (u 240,
  v 112) with CLUT row 4. `DW15_CONVERTER_VERSION` 8 -> 9.
- **Marker format 2:** `"<card> <slot> <checksum> <payload> <stock slot> <gems taken> <gems handed> <conv checksum>
  <conv payload>"`; `gems handed` 0..gems, or -1 = could not be handed back (never retried). The parser reads
  formats 1 and 2; the writer writes 2. No release tag contains Part 6 (`git tag --contains e10aae1` is empty), so
  only dev builds ever wrote format 1; a dev build before Phase C refuses format 2 and converts nothing.
- **Hand-back rulings** (controller's calls, each with its cost if wrong):
  - **Overwritten save:** `gems handed` -1, said once, never retried (spec: nothing is guessed). Wrong: one condition.
  - **Full bag:** the items line is written anyway; at load it stays in the kept set (`ITEMS_KEPT`, carried by every
    later save, retried at each load) and the kept-items toast says so. This keeps the Gems instead of refusing
    them, a reading of the spec's "the bag has no room ... say so". Wrong: refuse instead (handed -1).
  - **No 1.5 card file left:** `convert_dw15_saves` returns before the pass (recon 6.5 step 8), so the pass never
    runs once the 1.5 card is gone. Accepted: a format-1 mark cannot be confirmed without the 1.5 card anyway, and
    every new conversion writes the Gems at once. Wrong: move the pass ahead of the `!any` return.
- **On-screen lines** use `host_osd_push` (one toast at a time, at most 63 characters). At start, the conversion and
  hand-back share one toast. At load, the kept-items toast is pushed only when no partner-refusal toast fired.
- Unchanged and binding:
  - THE INVARIANT: no guarded patch inside an overridden function except declining or call-original wraps with an
    `ALLOW` entry (docs/INTERNALS.md 3.6). Manifests change only through their generators (`gen_content_core.py`).
  - Never index a 128-sized stock array with a pack id (GAME.md 17.5). No new arena block unless needed (then after
    `ITEMS_KEPT`, within the 1856 B left); `CONTENT_ARENA_SIZE` stays 0x28000.
  - Game runs are silent (`Game.launch` sets `SDL_AUDIO_DRIVER=dummy`); never launch the game by hand. Tests restore
    `mods/state.toml` via `dwgame.kept_state`; never delete `build-*/mods/packs`. `build-debug/mods/state.toml` md5
    `9601ce2354f425a964a51923eb474673` must hold after every run. Never run a tool with the cwd inside
    `build-debug/verify_content/<mode>`.
  - Build: `export PATH="/c/Users/boura/AppData/Local/retcomm/toolchains/cmake-clang-v1/v1.0.14/bin:$PATH" && cmake --build build-debug`.
    Python: `C:/Users/boura/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/Scripts/python.exe`,
    always with an absolute `--build`. Game-run seed: `C:/Users/boura/hdb-world`; port 7890.
  - Add files by explicit path, never `git add docs`, `-A` or `.` (an untracked file under docs/investigations is not
    ours). Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Local only: no push.
  - Game knowledge goes into `docs/GAME.md` with proof tags. Mods compatible with everything. No game data in the
    repo (test icons synthetic: `test_content_check.icon_tim`; the Gem's icon is cut from the player's disc at run
    time, never committed).
  - Historical files stay untouched: `docs/superpowers/**` (except this plan), `docs/investigations/**`, and existing
    `CHANGELOG.md` entries.

## Review Focus

1. **A shop opened while every item slot is bound.** Pack rows are skipped with one line each, the stock rows still
   list and sell (Task 2 `buy`, slots pinned with `content slot bind`).
2. **Buying a pack row with a full bag, or a stack at 99.** The row's flag is 0 and the amount box refuses it, as for
   stock; a merit pack row with a free slot and a 99-stack is 0 too (Task 2 `buy`, `merit`).
3. **Leaving the shop without buying.** The listed value is free after the next map load; a bought stack stays bound
   (Task 2 `buy`, `content slot log`).
4. **A drop pinned by a stock override across map changes.** The arena row still holds the bound value after two map
   loads, and the end box names the item (Task 3 `drop`).
5. **The hand-back run twice, and on an overwritten save.** The second run adds nothing; an overwritten converted save
   gets `gems handed` -1, a report line and no Gems (Task 5 `test_dw15_saves.py`).

---

### Task 1: Shop keys and `sold_at` in the loader

**Files:**
- Modify: `content/content_stock.h` (+ its builder: a `shops` list of the 7 key names, also in `keys`),
  `content/content_schema.cpp` (`sold_at`: list of `shop` refs, 1-7), `content/content_registry.cpp` (`check_item`:
  resolution, pack-only rule, the three shop warnings), `content/content_check.cpp` (`stock-keys` prints a Shops section), `docs/CONTENT.md` (the
  appendix's shop keys and the `sold_at` paragraph replacing "reserved" at line ~855; doc tests compare them).
- Test: `tools/test_content_check.py`.

**Interfaces — Produces:** `StockCatalog::shops` (`std::vector<std::string>`, the 7 names in the table's order, keys
`stock:shop/<name>`); a loaded pack item's `sold_at` resolved to those keys, read by Task 2 through `content_fields`.

- [ ] **Write the tests first** (`class Items`), replacing `test_item_sold_at_refused`:
  - `test_item_sold_at` (every key accepted; `sold_at = []` and 8 keys refused; `stock:shop/x` refused with
    `sold_at[0]: unknown shop key 'stock:shop/x'`);
  - `test_stock_item_sold_at_refused` (`sold_at: pack items only`);
  - `test_shop_warnings` (price 0 sold, price 10000 sold, merit_price 10000, 101 items on one key: each warning word
    for word);
  - `StockKeys.test_shop_keys` (the 7 keys in `stock-keys` output and the appendix).
- [ ] Run `python tools/test_content_check.py`: the new tests FAIL.
- [ ] Implement; run the suite: all pass. `python tools/gen_content_core.py --check` and
  `python tools/check_mod_collisions.py` still OK.
- [ ] Commit (`content: shop keys and sold_at`).

### Task 2: Pack items in the buy list and the merit shop

**Files:**
- Modify: `content/content_items.{h,cpp}` (the two list wraps' body: the open shop's key, bind, append, flags, cap),
  `dw_content.cpp` (register `dw.content:shop_buy` and `dw.content:shop_merit`), `tools/gen_content_core.py` (if the
  hook declarations are generated there; regenerate, never hand-edit manifests), `tools/check_mod_collisions.py`
  (two `ALLOW` entries), `tools/verify_items.py` (modes `buy`, `merit`), `packs/dw.test/items/tonic/item.toml`
  (`sold_at = ["stock:shop/market_manager"]`; price stays 100), `packs/dw.test/items/salve/item.toml` (`merit_price = 30`).
- Test: `tools/verify_items.py buy`, `tools/verify_items.py merit`; regressions `verify_items.py sell keeper parity`.

**Interfaces:**
- Consumes: Task 1's `StockCatalog::shops`, `sold_at`; Phase A's `content_items_bind`, `content_items_entry`.
- Produces: `std::string content_shop_key(uint16_t row, int pstat24)` (`""` for no key) in `content_items.h`, and
  a test-build debug verb `content shop key` printing the key for the current row and pstat 24 (`none` for none).

- [ ] **Write the game-run modes first:**
  - `shop_keys`: warp to rows 131, 180, 203, 216, 204 and 217 (pstat 24 poked to 0, 1, 2, 3 in turn) and check
    `content shop key` prints the table's key at each (`none` at 204), so the six keys only the table names are
    proven without story setup;
  - `buy`: `goto_shop` (Market Manager, Buy); `*ITEM_MENU_LEFT` has the 7 stock rows then tonic's bound value, flag 1;
    buy 2: bag +2 tonic, `MONEY` (0x80134EB8) -200, triggers 0x180-0x27F unchanged after the routine; the field use
    of a bought tonic heals (the Phase B heal check); a second visit with every item slot pinned lists 7 rows and logs
    `shop stock:shop/market_manager: dw.test:item/tonic not listed: ...`; leave without buying, change map, `content
    slot log` shows the listed value freed; a full bag gives flag 0.
  - `merit`: warp row 141, set trigger 122 and `MERIT` (0x80134FC4), open the merit list (`list_open(g, 7)`); 14 stock
    rows then salve, flag 1; buy one: `MERIT` -30, bag +1; with a free slot and a 99-stack of salve, flag 0.
- [ ] Run the modes: FAIL (no verb, no pack rows).
- [ ] Implement the wraps and the verb; build; `check_mod_collisions.py` and `gen_content_core.py --check` OK.
- [ ] Run `shop_keys`, `buy`, `merit`, then `sell`, `keeper`, `parity`: all PASS; md5 holds.
- [ ] Commit (`content: pack items in stock shops and the merit shop`).

### Task 3: Drops by key

**Files:**
- Modify: `dw_content.cpp` (`plan_entry`/`item_id`: a pack key binds via `content_items_bind`; failure 0xFF and an
  ERROR; the "(a pack item: Part 7 Phase C)" wording goes, favourite food's line becomes "a pack item cannot be a
  favourite food"), `content/content_items.cpp` (`scan_items`: strict references at arena `DIGIMON_DATA` + v * 0x34 +
  0x21 for stock rows 0-179 and for each bound Digimon slot value; the comment at :410), `content/content_registry.cpp`
  (the 32-pin warning: distinct pack keys in stock Digimon overrides' `drop_item` across the registry),
  `tools/test_content_check.py`, `tools/verify_items.py` (`win_with_drops(..., keep_pack=True)` keeps values >= 0x80;
  mode `drop`), `packs/dw.test/digimon/tester/digimon.toml` (`drop_item = "dw.test:item/tonic"`; pins only while
  tester is bound).
- Test: `tools/test_content_check.py`; `tools/verify_items.py drop`; regressions: every mode that binds tester, now
  also binding tonic (`verify_items.py exhaust release icon_savestate carry`, `verify_content.py overrides
  slots_evolve savestate_slots`, `verify_item_effects.py evolve`): expected shifts in slot counts are fixed in the
  tests, never by loosening an assertion's meaning.

**Interfaces:** Consumes `content_items_bind`; produces nothing new for later tasks.

- [ ] **First, check the stock bytes:** dump the 180 stock `DIGIMON_DATA` `dropItem` bytes from the disc (or the
  arena right after fill). If any holds 128-254, the stock-row scan counts only rows an override wrote (a 180-bit
  set kept by `apply_overrides`), not all 0-179; record which in the report.
- [ ] **Write the tests first:**
  - offline: `test_drop_item_key` (a pack key on a stock override and on a pack Digimon loads with no "not applied
    yet" line; favourite food's line reads "a pack item cannot be a favourite food"); `test_drop_pin_warning` (33
    distinct pinned keys: the warning word for word; 32: none).
  - `drop`, with a session override `[override."stock:digimon/<a row-166 species>"] drop_item =
    "dw.test:item/tonic"`, `drop_chance = 100`:
    - after fill, the arena row +0x21 is tonic's bound value; after two map changes it still is (pinned);
    - `Run.battle()` + `win_with_drops(keep_pack=True)`: `BTL_END_BOX_TEXT` holds "Test Tonic", `dropped(g)` lists
      the value, walking onto it adds one tonic to the bag, and using it heals;
    - the pack-Digimon path: bind tester (`content slot bind`): its row +0x21 is tonic's value; tonic stays bound
      across a map load while tester is bound, and is freed at the sweep after tester's slot is freed (with no tonic
      in the bag);
    - a second run with Guaranteed Item Drops on and the override's `drop_chance` left out: the drop still happens.
- [ ] Run: FAIL (row holds 0xFF and the "not applied yet" line).
- [ ] Implement; build; run the offline suite, `drop` and the regressions: PASS; md5 holds.
- [ ] Commit (`content: pack items as Digimon drops`).

### Task 4: The kept-items toast

**Files:** `content/content_saves.cpp` (`content_load_restore`: after the restore loop, when a line was kept for
room, push "Pack items kept: bag full, they come back next load" unless a partner-refusal toast fired this load),
`tools/verify_items.py` (mode `kept_toast`).

- [ ] **Write the mode first:** `kept_toast`: a full bag of stock items, load a save whose record has an items line:
  `host_osd_shot` shows the kept toast and `content save log` still lists the line kept; a load with nothing kept
  shows no such toast.
- [ ] Run: FAIL. Implement; build; run `kept_toast`, `save_strip`, `carry`: PASS; md5 holds.
- [ ] Commit (`content: an on-screen line for pack items kept for want of room`).

### Task 5: The Glimpup Gem and its hand-back

**Files:**
- Modify: `content/dw15_convert.{h,cpp}` (emit `items/glimpup_gem/{item.toml,icon.tim}`; assert 1.5's row-127 name;
  version 9), `content/dw15_saves.{h,cpp}` (`Dw15Mark` gains `handed`, `conv_checksum`, `conv_payload`; format 2
  writer, format 1+2 parser; new conversions write the items line at the slot they emptied and `handed = gems`; the
  one-time pass for marks with `gems > handed >= 0`, recon 6.5 steps 1-7, including creating a record entry when the
  card matches and none exists; the Hand-back rulings above), `dw_content.cpp` (`convert_dw15_saves`: one combined
  start toast), `tools/test_dw15_saves.py`, `tools/verify_dw15_saves.py`.
- Test: `tools/test_dw15_saves.py`; `tools/verify_dw15_saves.py --case gemtech`.

**Interfaces — Consumes:** Phase A's record format 5 `items` lines and `content_items_restore`; `host_osd_push`;
Task 4's kept toast (the full-bag case).

- [ ] **Write the tests first** (`test_dw15_saves.py`, offline, `--build` and `--dw15`):
  - the generated pack holds `items/glimpup_gem/item.toml` with the constraint's fields and a 16x16 4-bit icon, and
    `content_check` loads it;
  - gemtech with a format-1 marker: the record entry gains `"<slot> dw15:item/glimpup_gem 5"`, marker format 2 with
    handed 5; a rerun changes nothing;
  - the converted slot overwritten on the card: handed -1, a report line, no items line;
  - an Agumon-with-Gems save (no record entry before the pass): a new entry with the items line;
  - a converted save whose bag is full: the items line is written all the same, the report says they come back when
    the bag has room, handed = gems;
  - a fresh conversion writes the line directly, marker handed = gems.
- [ ] Write the game-run check: `verify_dw15_saves.py --case gemtech` (CONTINUE: the bag holds 5 of the gem's bound
  value; `host_osd_shot` shows the start toast; using one on Agumon evolves into Veemon).
- [ ] Run: FAIL.
- [ ] Implement; build; run both: PASS; `test_dw15_saves.py`'s existing cases still PASS; md5 holds.
- [ ] Commit (`content: the Glimpup Gem item and its hand-back`).

### Task 6: Docs and changelog

The spec's done criterion, "a player buys, wins and uses pack items in an ordinary game", is proven by Task 2's
`buy` (bought with bits at a stock counter, then used) and Task 3's `drop` (won from a wild fight, picked up, then
used): neither uses the give verb, both run the stock menus on the hdb-world seed. No extra run is added.

**Files:**
- Modify: `docs/CONTENT.md` (Items: shops, merit shop, drops by key, the Glimpup Gem; Phase C status lines),
  `docs/GAME.md` (17.x: the stock shop table of recon 1.3 with the trigger-per-shop fact, the merit shop, the end
  box's re-read, the merit 99-stack quirk; proof tags), `docs/INTERNALS.md` (the two wraps and ALLOW entries, the
  drop pin and scan, marker format 2, the toast order), `CHANGELOG.md` (an Unreleased entry: shops, merit, drops,
  the Glimpup Gem hand-back, the kept-items line).
- Test: `tools/test_content_check.py` (doc-coupled tests), `tools/check_tracked_assets.py`.

- [ ] Write the docs; run `test_content_check.py` and `check_tracked_assets.py`: PASS.
- [ ] Commit (`docs: Part 7 Phase C`).
