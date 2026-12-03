# Part 7 Phase B: items do things (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a pack item's `use` and `[[effect]]` work in the game: heal, cure, revive, stat, food, evolve and set_var are
each proven in the field and/or in battle on the test pack. Pack items refuse the stock way, and stock items can be
overridden.

**Architecture:**
- Every effect is the port's own C, run from the one entry Phase A already claims: the override on
  `handleDoubleFloppy` 0x800C4950, every pack row's handler. Stock handlers index tables by id, so they are never
  called with a pack id (recon 10.1).
- Pack rows get their real use gate.
- One new call-original wrap on `partnerWillRefuseItem` refuses what may not be used (an evolve that is not allowed,
  a food when full); a refusal keeps the item.
- The food effect does `partnerHandleFoodFeed`'s hunger work itself: the handler runs first and the stock call then
  returns early for a pack id. So that function needs no wrap.
- Stock item overrides write the arena's rows 0-127.

**Tech Stack:** C/C++ game plugin (CMake + clang toolchain), Python 3 game-run tools, TOML.

**Spec:** `docs/superpowers/specs/2026-12-02-items-from-files-design.md` (Phase B only).
**Recon (read it: every address, struct offset and stock rule below comes from it):**
`.superpowers/sdd/2026-12-03-part7-phase-b-recon/effects-recon.md` (git-ignored; sections cited as "recon N").
Phase A's code is `content/content_items.{h,cpp}`, and docs/CONTENT.md "Items" is the modder reference.

## Global Constraints

- **Effect vocabulary version 1**, exactly these types and fields (an item runs its effects in order; at most 16):

  | type | fields (range) | where it applies |
  |---|---|---|
  | `heal` | `hp` 0-9999, `mp` 0-9999 (at least one above 0) | field and battle |
  | `cure` | `status`, `injury`, `sickness` bools (at least one true) | `status` battle only; `injury` and `sickness` anywhere |
  | `revive` | `hp` = `"half"` or `"full"` | field and battle |
  | `stat` | `offense`, `defense`, `speed`, `brain` 0-999; `hp_max`, `mp_max` 0-9999 (at least one above 0) | field only |
  | `food` | `energy` 0-100, `weight` -99..99, `happiness` -100..100, `discipline` -100..100, `tiredness` -100..100, `lifetime` -999..999 hours, `hunger` bool (default true), `refuse_when_full` bool (default false) | field only |
  | `evolve` | `into` Digimon key (required), `from` list of 1-64 Digimon keys (optional) | field only |
  | `set_var` | `name` (a variable name, CONTENT.md "Pack variables"), and exactly one of `value` or `add` (i32; `add` saturates at the i32 bounds and an unset variable counts as 0) | field and battle |

- **The rules for applying effects** (stock rules cited from the recon):
  - `heal`, `cure`, `revive` and `stat` follow recon 1. heal and cure do nothing at HP 0, with `addWithLimit`'s top
    clamp. A heal reaches HP 9999 or less, capped at base HP/MP. revive `half` gives base.hp/2, `full` gives 9999
    (capped) plus, in battle, a status cure. A stat gain caps at 999, and HP/MP max at 9999.
  - `food` runs handleFood's epilogue order:
    - energy (capped at `RAISE_DATA[type].energyCap`);
    - tiredness, where a positive value adds tiredness and is floored at 0 (so `tiredness = -5` rests the partner 5);
    - happiness and discipline, capped at 100;
    - weight, kept to 1-99;
    - poopLevel - 1;
    - the running training boost cancelled;
    - lifetime added.
    - With `hunger = true` it then does partnerHandleFoodFeed's work (recon 2): hungry with energy at the threshold
      gives happiness +5, discipline +1, the hungry bit cleared, `setFoodTimer(type)` (a guest call), starvation 0
      and animation 0xB; fed while full gives happiness -3 and discipline -2.
    - No sickness roll and no favourite-food bonus: pack items cannot be a favourite food until Phase C pins them.
  - `evolve` does what handleEvoItems does (recon 4):
    - the target bound (a stock key is its id) and ref'd as the pending target;
    - `EVOLUTION_TARGET` (i16 0x80134E50) set to it and `HAS_USED_EVOITEM` (u8 0x80134E52) set to 1;
    - guest calls `removeTamerItem`, `closeInventoryBoxes`, `tamerSetState(6)` and `partnerSetState(0xD)`.
    - The Evolution Item Fix and the roster's flag clear then apply unchanged.
  - **In battle** (`GAME_STATE` 0x80134F0A == 1), `stat`, `food` and `evolve` do nothing, and the floating numbers
    and battle-window calls run only there (recon 10.2).
- **Refusal** (wrap `dw.content:item_refuse` on `partnerWillRefuseItem` 0x800A72B0): the original is called first, so
  stock ids and the RNG are unchanged. For an id 128-254 that the original accepted, the wrap returns 1 (refuse; the
  item stays in the bag) in these cases:
  - an `evolve` effect whose `from` list does not hold the partner's key;
  - an `evolve` with no `from`, unless the target's level is the partner's + 1 (the stock rule without its bug,
    GAME.md 12.2);
  - an `evolve` target the same as the partner, or one that cannot be bound (an ERROR in the log);
  - a `food` with `refuse_when_full` when the hungry bit (`PARTNER_PARA.condition & 4`) is clear.

  Pack items get no discipline roll. The wrap needs `ALLOW` entries for `dw.core` and `dw.vanilla.roster`
  (recon 3).
- **Use gate:** `fill_item` writes `use`'s gate: field 0, battle 1, both 2, none 0xFF (recon 6). `sort = "food"`
  stays sorted as misc for good. Fishing lists sort 2 as bait and draws its own sprite (recon 7), so a pack item is
  never bait. The warning becomes "sorted as misc: a pack item cannot be fishing bait".
- **Loader checks** (`content_check` and the game: the same loader). A problem in an `[[effect]]` refuses the item
  with file, `effect[<n>].<field>` and why. The rules:
  - An unknown `type` is refused with "unknown effect type '<t>': this build knows effect vocabulary version 1".
  - An unknown field is refused naming the type's fields.
  - `evolve` with `use` other than `field` is refused, and so are two `evolve` effects.
  - These load with a warning: `use = "none"` with effects ("never used"); `use` other than `none` with no effects
    ("using it does nothing"); `stat` or `food` in an item usable in battle ("does nothing in battle");
    `cure.status` in a field-only item ("status: only cured in battle").
  - `content_check schema item` prints the vocabulary table.
- **Stock item overrides:** `[override."stock:item/<name>"]` may set `name`, `description`, `price`, `merit_price`,
  `use`, `droppable` and `sort`, checked as an item file's fields. They are written into the arena's rows 0-127 when
  the tables are filled.
  - **`use` may only narrow the stock gate.** A stock `both` item takes any value; a `field` item takes field or
    none; a `battle` item takes battle or none; a `none` item takes only none. Any other value is refused, naming the
    stock gate. A stock handler that runs where its stock gate never lets it (an evolution item in battle, Various in
    the field) corrupts the fight or reads an overlay that is not loaded (recon 5, 10.2).
  - `sort = "food"` on a stock item is the real sort 2 (fishing draws stock ids right).
  - A stock item's `icon` and `[[effect]]` are listed by the mod report as not applied (a stock item keeps its icon
    and handler), as for a stock Digimon's `model`.
  - An overridden description's text goes into a 128-row block of 48 B rows (row = stock id).
    `psx_mod_alloc_guest_memory` allocates it at activation in every session, as Phase A's icon block is allocated,
    so savestates of sessions with and without packs share one layout. That means no cap and no arena bytes.
- **Pack item overrides** apply when the item is bound, every field included (`content_fields` merges overrides;
  Task 1 proves it for `[[effect]]`).
  - The item-level rules (evolve only with `use = "field"`, one evolve at most) are checked on the merged item.
  - A violation refuses that override, and the mod report says why, as a Digimon override that leaves a bad row is
    refused.
  - The runtime battle rule stays the backstop.
- Unchanged from Phase A, and binding:
  - No guarded patch inside an overridden function except declining or call-original wraps with an `ALLOW` entry in
    `tools/check_mod_collisions.py` (THE INVARIANT, docs/INTERNALS.md 3.6). Manifests change only through their
    generators.
  - Never call a stock item handler with an id of 128 or more. The `handleDoubleFloppy` override keeps declining
    ids below 128 (handleStatusItems(9) calls it internally).
  - Game runs are silent (`Game.launch` sets `SDL_AUDIO_DRIVER=dummy`); never launch the game by hand. Tests restore
    `mods/state.toml` via `dwgame.kept_state`; never delete `build-*/mods/packs`. `build-debug/mods/state.toml` md5
    `9601ce2354f425a964a51923eb474673` must hold after every run.
  - Build: `export PATH="/c/Users/boura/AppData/Local/retcomm/toolchains/cmake-clang-v1/v1.0.14/bin:$PATH" && cmake --build build-debug`.
    Python: `C:/Users/boura/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/Scripts/python.exe`,
    always with an absolute `--build`. Game-run seed: `C:/Users/boura/hdb-world`; port 7890.
  - Add files by explicit path, never `git add docs`, `-A` or `.` (an untracked file under docs/investigations is
    not ours). Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Local only: no push.
  - Game knowledge goes into `docs/GAME.md` with proof tags. Mods compatible with everything. No game data in the
    repo (test icons are synthetic: `test_content_check.icon_tim`).
  - `CONTENT_ARENA_SIZE` stays 0x28000. This phase needs no new arena block; if one turns out to be needed, it is
    appended after `ITEMS_KEPT`, within the 1856 B left.
  - Historical files stay untouched: `docs/superpowers/**` (except this plan), `docs/investigations/**`, and existing
    `CHANGELOG.md` entries.

## Review Focus

1. **A dead partner in battle hit by a thrown pack heal.** The heal does nothing and the item is gone, as for a stock
   heal (the throw removes it first). A thrown pack `revive` raises the partner: animation 0x2C, the countdown
   removed, HP set (Task 2 `revive`).
2. **An evolve into a pack Digimon when no Digimon slot can be bound.** The feed is refused, the item stays in the bag,
   and an ERROR names the item and the target. Nothing is eaten (Task 4 `evolve`, with every Digimon slot pinned by
   `content slot bind`).
3. **A `both` item with `stat` and `heal` thrown in battle.** HP rises, and after the fight the six base stats are
   what they were before it (Task 2 `stat`).
4. **A pack food fed while full.**
   - With `refuse_when_full`: refused, kept, and happiness unchanged.
   - Without it: happiness -3 and discipline -2 on top of the food's own changes, once and not twice (the stock
     partnerHandleFoodFeed returns early for the pack id).

   (Task 3 `food`.)
5. **A `set_var` past the pack's 32 variables.** The other effects of the item still apply, the log says why, and the
   counter `content.item.effect_failed` rises (Task 2 `set_var`).
6. **A stock evolution item overridden to `use = "both"`, or Various to `use = "field"`.** The override is refused at
   load, naming the stock gate, so no stock handler runs where it cannot (Task 1 `test_stock_item_override`).

---

### Task 1: The effect vocabulary in the loader, and the test pack's items

**Files:**
- Modify:
  - `content/content_registry.cpp` (`check_item`: effect checks, gate warnings, stock item overrides allowed);
  - `content/content_schema.cpp` (the `effect` field's description, and `schema item`'s vocabulary table);
  - `content/content_check.cpp` (`new`'s item gets one `heal` effect);
  - `tests/content/good/` (the template's item);
  - `docs/CONTENT.md` (the template text and the gem's block, which the doc tests compare);
  - `packs/dw.test/items/gem/item.toml` (becomes `use = "none"` with no effects, so its gate stays 0xFF and Phase A's
    modes and screenshots stay an untouched baseline).
- Create `content/content_effects.{h,cpp}` (the parsed form; add it to `CMakeLists.txt` and DEVELOPING.md's
  `--project-file` list).
- Create `packs/dw.test/items/<name>/{item.toml,icon.tim}` for: `tonic` (heal hp 700, mp 300; both), `salve` (cure
  injury and sickness; field), `antidote` (cure status; battle), `phoenix` (revive full; both), `chip` (stat offense 30,
  hp_max 200; field), `snack` (food energy 20, weight 2, happiness 5, discipline -1, tiredness -5, lifetime 1,
  refuse_when_full true; field), `bun` (food energy 20; field), `evo_tester` (evolve into `dw.test:digimon/tester`;
  field), `evo_greymon` (evolve into `stock:digimon/greymon`, from `["stock:digimon/agumon"]`; field), `brace`
  (stat defense 40 and heal hp 500; both), `token` (set_var `tokens_used`, add 1; both). Synthetic icons only.
- Test: `tools/test_content_check.py`.

**Interfaces — Produces** (`content_effects.h`), used by Tasks 2-4:
```cpp
enum class EffectType { Heal, Cure, Revive, Stat, Food, Evolve, SetVar };
struct ItemEffect { EffectType type; int32_t hp, mp; bool status, injury, sickness, full;
  int32_t off, def, speed, brain, hp_max, mp_max, energy, weight, happiness, discipline, tiredness, lifetime;
  bool hunger = true, refuse_when_full = false, has_add = false; std::string into, var; std::vector<std::string> from;
  int32_t value; };
#define CONTENT_EFFECT_VOCABULARY 1
/* the entry's effects in file order (its fields with overrides merged); the loader has checked them, so this does
 * not fail on a loaded entry */
std::vector<ItemEffect> content_item_effects(const ContentEntry& e);
/* the loader's check of one [[effect]] table: problems as "effect[<n>].<field>: <why>" */
void content_effect_check(const ContentValue& t, size_t n, std::vector<std::string>* problems);
```

- [ ] **Write the tests first,** in `class Items`:
  - `test_effects_load` (every test pack item loads; `content_item_effects` round trip, checked through
    `content_check`'s report);
  - `test_effect_unknown_type` (the exact vocabulary message);
  - `test_effect_unknown_field`;
  - `test_effect_ranges` (heal hp 10000, food energy 101, stat offense 1000, revive hp "most", set_var with both
    `value` and `add`, set_var with neither, an empty heal);
  - `test_evolve_rules` (`use = "both"` refused, two evolves refused, an unresolved `into` refused, `from` holding a
    non-Digimon key refused);
  - `test_effect_warnings` (the four warnings, word for word);
  - `test_food_sort_warning` (the new text);
  - `test_stock_item_override`:
    - the seven fields are accepted and checked (a 97 px name is refused);
    - `icon` and `effect` are reported not applied;
    - widening `use` is refused, naming the stock gate, for an evolution item set to `both`, Various (8) set to
      `field` and Meat set to `battle`;
    - narrowing Small Recovery to `field` is accepted.
  - `test_pack_item_override`:
    - another pack overriding a pack item's `price` and its `[[effect]]` list is accepted, and
      `content_item_effects` of the merged entry returns the override's list;
    - an override that gives an evolve item `use = "both"` is refused, naming the rule.
  - `Schema.test_item_schema` (it lists the vocabulary).

  Update Phase A's tests whose text changes: the use warning, and `test_item_override_refused`, which is now
  accepted.
- [ ] Run the tests: they fail.
- [ ] Implement `content_effect_check`, `content_item_effects` and the loader changes.
- [ ] Run `test_content_check.py`: it passes.
- [ ] Commit: `content: item effect vocabulary 1 in the loader`.

### Task 2: Pack items used: gate, heal, cure, revive, stat, set_var

**Files:**
- Modify `content/content_items.cpp` (`fill_item` writes the gate; `ov_item_use` runs effects; the battle/field rule).
- Create `tools/verify_item_effects.py`, which imports `verify_items.py`'s helpers (`give`, `goto_bag`, `use_slot0`)
  and `verify_content.py`'s `Run`, `install_packs` and `TEST_PACK`.

**Interfaces — Consumes:** Task 1's `content_item_effects`. Guest calls use `psx_mod_call_guest(cpu, fn, cpu->gpr[31],
a0..a3)` (precedent: dw_market.c:180), and the functions are listed in recon 1. **Produces:**
`void content_effects_run(struct CPUState* cpu, const ContentEntry& e, bool battle)`, in content_items.cpp, for
Tasks 3-4 to extend. A failed effect (set_var refused) logs `item <key>: effect <n> (<type>) not applied: <why>`,
raises `content.item.effect_failed` and goes on. A pack item used once logs `used <key>` (the plan log), and no
longer the Phase A line.

- [ ] **Write the modes first** (packs/dw.test installed; read before/after through `g.d.read` at the recon's
  offsets):
  - `gate`: the gem's ITEM_PARA gate byte is 0 and tonic's is 2; antidote is not offered in the field and chip is not
    offered in battle (the Use option's colour/selection per inventory.c:215-240: pressing Use leaves the bag
    unchanged).
  - `heal`: the field and battle tonic raise HP by 700 and MP by 300 (capped: HP at base.hp - 100 rises 100), with
    one less tonic; a dead partner in battle gets nothing.
  - `cure`:
    - salve in the field clears condition bits 0x20 and 0x40 and their timers;
    - antidote thrown at a poisoned partner (fighter[0].flags bit 0 set) clears it;
    - antidote's status cure does nothing in the field (no option there: proven by the gate).
  - `revive`: phoenix thrown at the partner fallen in battle (its HP taken to 0 through `hpDamageBuffer`, the game's
    way): animation 0x2C, HP = base.hp, the fight goes on.
  - `stat`:
    - chip in the field gives offense +30 and base.hp +200, with current HP unchanged;
    - offense at 990 + 30 gives 999;
    - brace thrown in battle raises HP 500, and after the fight is won the six base stats equal their pre-fight
      values.
  - `set_var`:
    - the token used twice (once in the field, then thrown in battle) makes `content var get dw.test tokens_used` 2;
    - with 32 variables already set for dw.test, a further token logs the refusal and `content.item.effect_failed`
      rises.
- [ ] Run the modes: they fail.
- [ ] Implement.
- [ ] Run each mode twice, and the full Phase A `verify_items.py` list (all 17 modes, because ten more items in
  `dw.test` touch slot order, icons and saves): all pass, and the md5 holds.
- [ ] Commit: `content: pack item effects (heal, cure, revive, stat, set_var) and the use gate`.

### Task 3: Food and refusal

**Files:**
- Modify `content/content_items.cpp` (the `food` effect; the `dw.content:item_refuse` wrap on `partnerWillRefuseItem`
  0x800A72B0, with a `#define` for check_hooked).
- Modify `tools/check_mod_collisions.py` (two `ALLOW` entries, `dw.core` and `dw.vanilla.roster`, each with its why).
- Modify `tools/verify_item_effects.py`.

**Interfaces — Produces:** `bool content_items_refuse(uint8_t v, std::string* why)`, the wrap's decision for a pack
value, which Task 4 extends with evolve. A refusal logs `refused <key>: <why>` once per key per map.

- [ ] **Write the modes first.** `food`:
  - **Hungry** (bit 4 set, energy at threshold - 1): fed snack, the bit is clear and the food timer is set;
    happiness is +5 (the food) +5 (hunger); discipline is -1 +1; weight +2; tiredness -5; lifetime +1;
    poopLevel -1; a running training boost is cancelled.
  - **Full:**
    - snack is refused (head-shake path: the bag still holds it, and no field changed);
    - bun (no `refuse_when_full`) is eaten with happiness -3 and discipline -2 on top of its own changes;
    - the same check with a stock Meat proves the stock path unchanged.
  - **In battle:** a `both` food (an override test item, or bun with a test-only `use` override) changes nothing but
    its count.

  `refuse`: a stock Small Recovery at discipline 0 still rolls refusals (sample 20 tries; the stock rate band). A pack
  tonic at discipline 0 is never refused in 20 tries.
- [ ] Run the modes: they fail.
- [ ] Implement.
- [ ] Run the modes twice each, and `python tools/check_mod_collisions.py` and `gen_content_core.py`'s check: they
  pass.
- [ ] Commit: `content: pack food and refusal`.

### Task 4: Evolve

**Files:**
- Modify `content/content_items.cpp` (the evolve effect and its refusal rules).
- Modify `dw_content.cpp` (export `std::string dw_content_key_of(int32_t v)` next to `dw_content_bind_key`, from its
  `key_of`).
- Modify `tools/verify_item_effects.py`.

**Interfaces — Consumes:** `dw_content_bind_key(key, &why)` (dw_content.cpp:1930), `content_slot_ref(v, 1)`
(content_slots.h:61), and the arena's `DIGIMON_DATA` row level byte for both levels (bound rows are written at bind).
The refusal binds the target (so the handler's bind cannot fail), and the handler binds again (the same value).

- [ ] **Write the modes first.** `evolve`:
  1. Agumon fed evo_greymon becomes Greymon: when the scene starts, `EVOLUTION_TARGET` is Greymon and
     `HAS_USED_EVOITEM` is 1; after it, `partner_type` is Greymon; and the item count goes down by 1.
  2. Koromon fed evo_greymon is refused (`from`) and keeps the item.
  3. Koromon fed evo_tester becomes `dw.test:digimon/tester`, its slot bound and named in the plan log, and survives
     the next map load (the sweep keeps it: the partner).
  4. Agumon fed evo_tester is refused (same level).
  5. With every Digimon slot pinned (`content slot bind` until exhausted), Koromon fed evo_tester is refused, the
     ERROR is logged and the item kept.
  6. Run once with `--roster` (Expanded Roster on): 1 and 3 still evolve.
- [ ] Run the modes: they fail.
- [ ] Implement.
- [ ] Run twice: it passes, and the md5 holds.
- [ ] Commit: `content: pack evolve effect`.

### Task 5: Stock item overrides in the game

**Files:**
- Modify `content/content_items.cpp` (`content_items_fill` applies stock overrides to rows 0-127 after the copy:
  name, description in its own `ITEM_DESC_TEXT`-style text block, price, merit price, gate, droppable, sort).
- Modify `dw_content.cpp` (the mod report's not-applied lines).
- Modify `tools/verify_item_effects.py`.

Overridden descriptions go into the guest-memory block that Global Constraints describes (128 rows of 48 B, row =
stock id).

- [ ] **Write the mode first.** `override`: a test pack override of `stock:item/sm_recovery` (`name = "Tiny Tonic"`,
  `description = "Restores a little HP."`, `price = 60`, `use = "field"`):
  - the bag shows the new name and description;
  - the shop's sell list pays 30;
  - the battle item menu does not offer it;
  - a field use still heals 500 (its stock handler).

  Without the pack, all of it is stock again (a fresh session). The mod report lists `icon` as not applied when the
  override sets it. A savestate taken with the override loaded, then loaded again in the same session, shows the new
  description (the block is guest memory).
- [ ] Run the mode: it fails.
- [ ] Implement.
- [ ] Run twice, plus `verify_items.py parity`: it passes, and the md5 holds.
- [ ] Commit: `content: stock item overrides`.

### Task 6: Docs

**Files (explicit paths only):**
- `docs/CONTENT.md`: "Items" becomes built in Phases A and B, with:
  - `use` applied;
  - the effects table (vocabulary 1, every field, range, default and where it applies);
  - refusal;
  - food and hunger;
  - evolve;
  - fishing (pack items are never bait);
  - overrides of items.

  The Overrides section's list gains items, "Items and maps — planned" is narrowed to Phase C, and the test pack's
  item list is updated.
- `docs/GAME.md`: 17.x gets the stock handlers' rules, the use gate, refusal, partnerHandleFoodFeed's food range,
  battle stat reset and fishing's bait readers. Each claim is tagged `[decomp]` or `[run <date>, verify_item_effects.py <mode>]`.
- `docs/INTERNALS.md`: a `#### Part 7 Phase B: items do things` entry covering the effect entry point, the refusal
  wrap and its two `ALLOW` entries, the food hunger work done in the handler, and the file and tool tables.
- `DEVELOPING.md`: the new tool.
- `CHANGELOG.md`: one new entry.

- [ ] Write them.
- [ ] Run `test_content_check.py`'s doc tests: they pass.
- [ ] Commit: `docs: Part 7 Phase B, items do things`.
