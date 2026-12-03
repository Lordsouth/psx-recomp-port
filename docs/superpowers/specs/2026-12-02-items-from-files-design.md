# Part 7: items from files (design)

Status: designed 2026-12-02 from a read-only recon of the decompilation, the disc and the content system
(`.superpowers/sdd/2026-12-02-part7-recon/items-recon.md`, git-ignored). The owner delegated design and approval
decisions. Master spec: `docs/superpowers/specs/2026-11-22-moddable-digimon-design.md` section 11 ("Items from files"),
with its Text, game interface, Slots and Saves sections; `docs/CONTENT.md` is the modder-facing reference this part
extends.

## Intent

A modder adds new items to the stock game with a folder per item: a name, a description, a price, an icon and what the
item does, chosen from effects the port implements in C. Players buy them in shops, win them from enemies and use them
in the field and in battle like any stock item, and their saves stay loadable in the unmodded game. The owner's aims
for the whole project apply: a memorable experience for players, very easy modding, mods compatible with everything,
generous rewards. The first real pack item is 1.5's Glimpup Gem, handed back to players whose 1.5 saves lost theirs in
Part 6.

## Goals

- **Items are content.** `items/<name>/item.toml` plus an icon, in any pack, named by key
  (`<pack>:item/<name>`); stock items get keys too (`stock:item/<name>`). Unlimited kinds can be defined.
- **Pack items are real items.** In the bag with their name, icon and description; sorted, dropped, sold, given and
  taken by the game's own code; used in the field and in battle through the game's own feed and throw.
- **A vocabulary of effects**, versioned, implemented in the port's C: heal, cure, revive, permanent stat gains, food,
  evolve into a named Digimon, set a pack variable. An item may combine several.
- **Ways to get them before Part 8's maps:** a stock shop or the merit shop lists them, an enemy drops them (pack
  Digimon's `drop_item`, or a stock Digimon's by override), and the port's own giveaways (the Glimpup Gem hand-back).
  Chests and script giveaways by key come with Part 8's map folders.
- **Saves stay safe.** The memory card never holds a pack item; the record beside it does, by key, and a load puts
  them back. A missing pack's items wait in the record, as raised Digimon already do.
- **Stock items can be overridden** for the fields the game reads from its item rows: name, description, price, merit
  price, use, droppable, sort.
- **Works with everything that stays:** Expanded Roster, the new maps, the Black Market, the Evolution Guide,
  Guaranteed Item Drops, the cheats, every renderer, widescreen, Smooth 60 FPS.

## Non-goals

- Held items whose effect is read elsewhere in the game (Training Manual, Rest Pillow, Health Shoe, Repel, Bell): each
  needs a hook at its reader. Later.
- Battle-only buff disks as a pack effect (the BTL overlay's handler). Later, on the same vocabulary.
- Pack items in the Item Keeper, the recycle shop and Mojyamon's trade: v1 keeps them out (below).
- Per-language text files: an item's `name` and `description` are the default language, as a Digimon's `name` is.
- Teaching new learnable techniques (the moves part); an effect may name a stock move later.
- Chests, map pickups and script giveaways by key: Part 8.

## Anti-goals

- A card the unmodded game cannot load, or that crashes it. Never.
- A pack item silently changing into another item, or vanishing without a word in the log and the mod report.
- Writing pack ids into stock state sized for 128 items (Item Keeper counters, shop-stock triggers).
- Native code from packs. Effects are data naming the port's reviewed C.

## Constraints (from the recon)

- **An item id is one byte; 0xFF means none everywhere** (bag, hand, drops, chests, lists). Stock uses 0-127. So pack
  items take rotating slots over 128-254: 127 at once.
- **Every item table is 128 rows:** `ITEM_PARA` (0x801269DC, 32 B: 19-byte name, price, merit price, sort, use gate
  "itemColor", droppable), `ITEM_DESCS` (0x801279DC), `ITEM_CLUT_DATA` (0x80127BDC), `ITEM_FUNCTIONS` (0x80127C88).
  Ids 128-254 read whatever follows. The code references are few (31, 3, 2, 2 lui/lo pairs), so the tables can be
  relocated to 255 rows in the content arena (about 15.5 KB of the 19.7 KB free), as Part 1 did for Digimon.
- **Item use dispatches through `ITEM_FUNCTIONS[id](id)`** at two sites (field feed in `partnerTickFeedItem`, battle
  throw in `tickThrownItem`). `partnerWillRefuseItem` accepts any id >= 128. `handleFood`, `partnerWillRefuseItem` and
  `partnerHandleFoodFeed` hold `dw.core` patch words, so the port may only wrap them with overrides that hand stock ids
  to the original (each needs an `ALLOW` entry in `tools/check_mod_collisions.py`; THE INVARIANT).
- **Icons:** `ITEM.TIM` is exactly 128 16x16 4-bit icons on texture page (320,0); one function, `setItemTexture`
  (0x800E5DFC), sets every icon's UV and CLUT (menus and the world). Fishing draws bait with its own path.
- **Stock state sized by item:** Item Keeper counters `smth[0x54 + id]` (full; id >= 128 writes saved cards and story
  triggers), shop stock = trigger 0x180 + id (raised flags beyond 127), Mojyamon's list masks ids with 0x7F, shop list
  buffer 128 (id, flag) pairs.
- **The card:** bag at payload +0x40C (types[30], amounts[30], names[30], size). The stock game given an id >= 128
  shows garbage, follows a bad description pointer and jumps to garbage on use.
- **The save layer** remaps the card's staging copy at `createSavegameChecksum`'s entry, before the checksum and the
  record's payload hash, and restores on load (`content_saves.cpp`); the live bag is never touched.

## Approaches

1. **Relocate the item tables to 255 rows and give pack items rotating slots 128-254** (chosen). The game's own code
   draws, sorts, sells and dispatches pack items; the port fills slot rows when an item is bound and runs effects
   through one handler override. Same machinery as Part 1's Digimon, already proven, and what the master spec decided.
2. **Borrow stock ids** (hide pack items behind rarely used stock items): breaks those stock items and saves; rejected.
3. **A native item system beside the game's** (own bag, own menus): rebuilds the bag, shops and battle menus, and
   would not be the game's items; rejected.

## Design

### The item folder

`items/<name>/item.toml` (format 1) and `icon.tim`:

```toml
name = "Glimpup Gem"            # drawn in the bag's 96-pixel cell: content_check measures it with the font
description = "Digivolve to Glimpup!"   # one line, at most 244 pixels
price = 0                        # buy price in bits; selling pays half (the game's rule)
merit_price = 0                  # 0 = not in the merit shop
use = "field"                    # field | battle | both | none (none = a key item)
droppable = true                 # also sellable
sort = "evolution"               # heal | cure | food | disk | evolution | misc (the game's six bag groups)
icon = "icon.tim"                # 16x16, 4-bit, 16 colours: the chart icon's format and validator
sold_at = ["stock:shop/..."]     # stock shops that list it (keys generated with the shops, below)

[[effect]]
type = "evolve"
into = "dw15:digimon/veemon"
from = ["stock:digimon/agumon"]  # optional: who may use it; default the stock rule (next level up)
```

- Every field is checked by the schema like a Digimon's; `content_check schema item` prints it, `content_check new item`
  writes a template. Item folders count toward a pack's folder budget.
- **Text** goes through Part 1's UTF-8 conversion; a character the font cannot draw, or a name wider than 96 pixels or
  a description wider than 244, refuses the folder with file and field.
- **Stock keys** `stock:item/<name>` are generated from the disc's names by Part 1's key rules and committed with the
  other stock tables; fields that took a stock item id (0-127) take a key too.

### Effects (vocabulary version 1)

Each `[[effect]]` is one of these; an item runs them in order. Values are checked; "both" use means the same effects in
the field and in battle unless an effect says otherwise.

| type | fields | does |
|------|--------|------|
| `heal` | `hp`, `mp` | restores, capped at max (the stock heal items' rule) |
| `cure` | `status`, `injury`, `sickness` (bools) | as the stock cures |
| `revive` | `hp` = `half` or `full` | battle and field, as Recovery Disk/Double Floppy rules |
| `stat` | `offense`, `defense`, `speed`, `brain`, `hp_max`, `mp_max` | permanent gains, capped as the stock chips are |
| `food` | `energy`, `weight`, `happiness`, `discipline`, `tiredness`, `lifetime`, `hunger` (bool), `refuse_when_full` | the stock food vector, applied the stock way |
| `evolve` | `into` (Digimon key), `from` (optional keys) | evolves the partner like the stock evolution items; refused (not eaten) when not allowed |
| `set_var` | `name`, `value` or `add` | sets the pack's own variable (Part 1's pack variables) |

The vocabulary has a version; a pack naming an effect or field this build does not know is refused with a message
naming the version it needs. New effects grow the vocabulary without breaking packs.

### In the game

- **Relocation.** `ITEM_PARA`, `ITEM_DESCS`, `ITEM_CLUT_DATA` and `ITEM_FUNCTIONS` move to 255-row copies in the content
  arena (stock rows copied, then stock overrides applied), every reference retargeted by `gen_content_core.py`'s census,
  as for `DIGIMON_DATA`. The census must be proven complete in the game (every item menu, battle, drops, fishing).
- **Slots.** An item `SlotTable` over 128-254 on Part 1's machinery: bound when a pack item enters a place the game
  reads (given, listed in an open shop, dropped by an enemy, restored from a save), given back at a map load when
  nothing names it. Places scanned: the bag, the item in hand, dropped items, chests, open shop and item-menu lists,
  pstats a script holds an item in, and bound Digimon rows' `drop_item`/`favorite_food`. Exhaustion is a loud error.
  A stock Digimon's override naming a pack item pins it for the session; `content_check` warns past a limit.
- **Filling a slot** writes its rows: name, price, merit price, sort, use gate, droppable, the description pointer
  (strings in the arena), a CLUT row and the handler pointer.
- **Effects** run from one override on a stock handler address with no core patch word inside it
  (`handleDoubleFloppy`, 0x800C4950, or another the plan picks): every slot row points there; the override runs the
  slot's effects and hands stock ids to the original. Wrapping overrides (each with an `ALLOW` entry) on
  `partnerWillRefuseItem` (refuse an evolve that is not allowed, a food when full) and `partnerHandleFoodFeed` (hunger
  for pack food), stock ids untouched.
- **Evolve** binds the target Digimon's slot and holds it as the pending target (the chooser's pattern), and sets the
  game's evolution-item state the stock way, so the Evolution Item Fix and the Expanded Roster still apply.
- **Icons.** An override of `setItemTexture` sends pack ids to the icon's place in VRAM, written there by the port.
  Where that place is (VRAM that stays valid in the field, in battle, in shops and in the pickup box) is found by a game
  run first; the fallback is to write the icon into the stock icon page's slot the item borrows per frame where it is
  drawn. Fishing: a pack item never becomes bait unless fishing draws its icon right (the plan either hooks fishing or
  keeps pack items out of the bait group).
- **Kept out of 128-sized stock state:** the Item Keeper's list does not offer pack items (no move flag), the recycle
  shop destroys a pack item lost on defeat (the stock rule for non-recyclable items), Mojyamon's trade never lists them,
  and shop stock for pack items does not use the shop triggers.

### Getting items

- **Shops.** Stock shops get keys (`stock:shop/<name>`, generated, documented in the appendix). An item's `sold_at`
  appends it to those shops' buy lists, after the stock items; the 128-pair list buffer is checked (or grown). Selling
  follows `droppable`.
- **Merit shop.** `merit_price` above 0 lists the item there.
- **Drops.** A pack Digimon's `drop_item` may name an item key (the schema already allows it); a stock Digimon's
  `drop_item` too, by override. The drop box names it with the relocated row. Guaranteed Item Drops keeps working for
  stock rows.
- **Debug and test:** a test-build verb gives an item by key (`content item give <key> <count>`).

### Saves

- **The card holds stock items only.** At the save layer's existing point the card copy's pack stacks become empty
  slots before the checksum; the record entry gains `items = ["<bag slot> <key> <count>", ...]` (record format bump).
  The unmodded game sees fewer items, nothing else.
- **Load** binds each key and puts the stack back in its bag slot (or the first empty one; a full bag is said in the
  log and the mod report, and the stack stays in the record). A missing pack keeps its entries in the record and
  carries them into the next save, as `raised` does; the log names them.
- Save states and rewind carry slots and rows like Digimon slots.

### The Glimpup Gem hand-back

- Part 6 is merged in full (1.5 retired; the toggle's generated pack and `converted.toml` format 1 are what this
  builds on), so the hand-back depends on nothing still open.
- The 1.5 converter (Part 3's generated pack, `mods/generated/dw15`) also emits `dw15:item/glimpup_gem`: the name
  "Glimpup Gem" from 1.5's row, evolve into `dw15:digimon/veemon` for Agumon, price 0, field use, icon cut from the
  player's own disc (Metalbanana's icon, which 1.5 kept). Its description says what it does: "Digivolve to Veemon!"
  (my call: 1.5's own text names "Glimpup", an earlier name of the Veemon it evolves into, which would mislead).
- A one-time pass: for each line of `saves/dw15/converted.toml` with Gems taken and none handed back, add that many
  Gems to the converted save's record entry (found by card and stock slot, confirmed by the entry's checksum). If the
  save was overwritten since, or the bag has no room, the log and an on-screen line say so and nothing is guessed. The
  marker gains a handed-back count (format 2), so it happens once.

### Tools and docs

- `content_check`: the item schema, template, icon and text-width checks, key resolution, the mod report's item lines.
- `docs/CONTENT.md`: an Items section (folder, fields, effects table, slots, saves, shops and drops) and the stock item
  and shop keys in the appendix. `docs/GAME.md`: an item section with proof tags (tables, dispatch, refusal, the
  stock-state limits). `docs/INTERNALS.md`: the relocation, slots, overrides and save field.
- The test pack (`packs/dw.test`) gains items exercising every effect, a shop listing and a drop.

## Phases (each planned, verified and merged on its own)

- **Phase A, items exist.** Game-run investigations first (icon VRAM, what the stock game does with ids >= 128, the
  census's completeness). Then the relocation, the item content type with schema, stock keys and `content_check`, the
  slot table and scan, icons, names and descriptions, the debug give verb, and saves (strip, record, restore). Done
  when a pack item given by the debug verb shows in the bag with its icon and text, survives save, load and an
  unmodded load, and every stock item behaves as before.
- **Phase B, items do things.** The effect vocabulary in the field and in battle, refusal, food and hunger, evolve,
  stock item overrides, the fishing decision. Done when each effect is proven in the game on the test pack.
- **Phase C, players get them.** Shop keys and `sold_at`, the merit shop, drops by key, the Glimpup Gem item and
  hand-back, the docs. Done when a player buys, wins and uses pack items in an ordinary game and the hand-back has run
  on a converted 1.5 save.

## Left to the builder

- Which clean handler address carries pack effects, and exact caps per effect (match the nearest stock item).
- Where icons live in VRAM (from the Phase A investigation) and how fishing is handled.
- How stock shops are identified and named for keys (map and script), and whether the shop list buffer grows.
- The record line's exact syntax and format number; the converted marker's format 2 layout.
- The census tooling for the item tables and how its completeness is proven in the game.
