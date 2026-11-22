# Moddable content (Digimon, items, maps): design

Status: written 2026-11-22 from the design conversation of the same day, read by a builder, extended with items, maps
and the locked foundation (section 13) at the owner's request. The owner asked for the plan on 2026-11-22. Part 1's
plan is `docs/superpowers/plans/2026-11-22-content-foundation.md`.
Measurements it rests on: `docs/investigations/2026-11-22-dw15-digimon-import.md` (the measuring pass, cited below as
"the pass"), `docs/INTERNALS.md` §2.2, §4.1 and §4.4, and `psxrecomp/runtime/include/func_override.h`.

## Intent

The Digimon World 1.5 mod is a rewritten executable that moves the game's tables. Every mod the port adds therefore
needs a second "1.5 edition", and each one has been a source of regressions. The owner wants out of that loop:

- Bring the parts of 1.5 they care about onto the stock game.
- Build them so that **anyone can add a new Digimon with files**, without the PS1 game's limits and without a rebuild.

In the owner's words: "I just need to be able to add new Digimon when needed without limitations and mod the game
without limitations."

The port is a static recompilation, and the framework can replace any guest function with hand-written C of any size,
in the executable and in overlays alike (`func_override.h`, INTERNALS §2.2). The decomp (`../dw_decomp`) has readable C
for most of the game. So the hard limits (180 species, evolution ids up to 127, a chart of 62 fixed boxes) are limits
of particular functions, and those functions can be replaced.

## Goals

1. **New Digimon from files.** A modder adds a Digimon by adding a folder. The port reads it at launch with no rebuild
   and no generator. It holds a definition file plus the Digimon's own assets.
2. **No species cap.** Any number of Digimon can be defined. Two mods can never collide on a number, because modded
   Digimon are named by a key, not a number.
3. **1.5 on stock.** These come over and work on the stock game:
   - 1.5's new Digimon, with their signature finishing moves;
   - the extended evolution chart;
   - the second move page;
   - the 8 eggs;
   - the new-game partner choice;
   - the Renamon guide;
   - Biyomon's transport.
4. **A chart and move pages without fixed sizes.** The evolution chart lays itself out over as many pages as the
   defined Digimon need. The move screen has as many pages as a Digimon's moves need.
5. **Eggs and starters are data.** The egg list and the new-game partner list are defined in files, so a modder's
   Digimon can be an egg or a starter.
6. **1.5 saves carry over.** A player's 1.5 saves (`saves/dw15/`) convert to saves for the new system, partner and
   progress kept.
7. **The 1.5 mod retires.** Once the above works and the save converter is verified, `dw.1_5` and every 1.5 edition
   (`roster-15`, `glade-15`, `factory-15`, `market-15`, the `dw15-*` features) are removed. From then on, every mod
   targets the stock game only.
8. **New items and new maps from files too** (owner, 2026-11-22: "adding new maps new items ... we need to do that
   too"). Digimon, items and maps share one content system: folders, keys, validation, rotating slots and save
   records. Items and maps are built after Digimon, but the shared parts are designed for all three from the start.
9. **Works with everything that stays.** Expanded Roster on or off, the new maps, the Black Market, the Evolution
   Guide, every renderer, widescreen, Smooth 60 FPS.

## Non-goals

- 1.5's rebalanced stats and evolution rules, and its care-mistakes display. The owner did not ask for them; they leave
  with the 1.5 mod.
- Brand-new learnable techniques for modders. A modded Digimon picks its regular moves from the game's move list and
  may bring one signature finisher. New learnable moves are a later step.
- Tools for making models. Modders bring model files in the game's own format (MMD); making them is outside this
  project.
- Content types other than Digimon, items and maps (moves, Battle Mode, music) in this project. The shared system
  keeps them possible.

## Anti-goals (a failure even if it technically works)

- Shipping game data in the repo or in a package. 1.5's assets are converted on the player's machine, from the
  player's own disc and the 1.5 patch the app already ships. Modders ship their own files.
- A modded Digimon that can break a save, the partner, or a stock Digimon. A bad folder must be refused with a message
  that names the file and the field. It must never be half-loaded.
- A fixed cap that comes back in another form: a slot count a player can run out of in normal play, or ids two mods
  can both claim.
- Any feature that needs a separate executable, or a second edition of another mod, to work. That is the 1.5 problem
  again. (Relocating tables into the Expansion arena once, as the roster does, is allowed: every mod then targets one
  layout.)
- Changes to the framework (`psxrecomp/`) that are specific to this game. Generic framework features are allowed when
  needed and should be proposed as such.

## Constraints (measured unless marked)

- **Species is one byte in the game.** It is stored as a byte in:
  - the partner;
  - map records;
  - script calls (`scriptSetDigimon`);
  - battle;
  - memory cards (`CardData.digimonId`, the roster's save block);
  - pstats 4 and 5;
  - `EVOLUTION_ITEM_TARGET`.
  0xFF means "none", so 0-254 is usable. The stock game uses 0-179; the roster adds raisable data to 63-114 (the pass,
  "Byte-size assumptions").
- **Evolution paths are signed bytes.** They are `int8 from[5], to[6]` (`dw_decomp/include/dw/evl.h:40-43`), so stock
  code cannot evolve into or out of a species above 127.
- **Hard ceiling checks:** `loadMMD`, `getEntityModelComponent`, `loadMMDAsync` and `applyMMD` test `< 0xB4`, and
  `getOriginalType` tests `< 0xB1`.
- **Per-species tables that need a row for every species** (stock addresses, from the pass):

  | Table | Address | Reference sites |
  |---|---|---|
  | `DIGIMON_DATA` | `0x8012CEB4`, 180 × 0x34 | 304 |
  | skeleton pointers | | 3 |
  | MMD file-name pointers | | 4 |
  | `ORIGINAL_DIGIMON_TYPES` | | 1 |

  Also the sound-id tables, and the roster's ten relocated tables (INTERNALS §4.1).
- **Per-species files read by row:**
  - ALLTIM.TIM textures, 9 sectors per species, read at `type × 9` (`loadDigimonTexture` `0x800A1D40`);
  - VBALL and VLALL voices.
- **Models are found by base name** through `lookupFileTable` (`0x800A31F8`). `dw_newmaps.c` already answers that
  lookup for its own files out of MMM.DAT.
- **Memory:**
  - The partner model buffer is 0x18800 B. The largest 1.5 model, Terriermon at 100,308 B, fills it exactly.
  - Enemy models come out of the 197,520 B map heap.
  - The evolution shatter needs up to 14,094 B of scratch for 1.5's models; stock gives 5,436 B. This overrun has
    crashed the game before.
  - The framework offers up to 1 MB of extra guest-addressable memory (the Expansion-1 arena).
- **The stock chart** draws 62 fixed boxes (`game_menu.c:3394`). Today even the roster's 52 species are not on it.
- **The game holds only a few species at once:** the partner, at most 4 species per map (INTERNALS §3.4), and the
  fighters of the current battle.

## Approaches

The approach was the builder's call: the owner handed over the how. The three considered:

1. **Rotating slots (picked).** Modded Digimon are named by a key in their files (for example `dw15:digimon/veemon`).
   The free byte values become slots that hold whichever modded Digimon are present right now. Everything that lists
   all species is replaced with C that reads the registry instead of a byte range: the chart, the evolution choice,
   the Black Market lists, the egg and starter lists, raised flags. Unlimited Digimon, no id collisions, and no change
   to the game's byte fields.
2. **Fixed numbers up to 254.** Each modded Digimon gets a permanent id from 180 to 254. Simpler, but it caps modded
   Digimon at 75 for everyone (1.5 alone uses 45), and two mods can claim the same id. Rejected: the cap and the
   collisions are the problems this project exists to remove.
3. **Two-byte species everywhere.** Widen every byte field that holds a species. There would be no cap at all, but it
   touches most of the game, including every battle overlay, and carries the highest regression risk. Rejected for now
   as out of proportion. Rotating slots give the same freedom to modders.

## Decided by the owner (2026-11-22)

- Anyone can add a Digimon with files (not through a generator).
- No limits on how many Digimon can be added.
- These come over from 1.5:
  - the new Digimon;
  - the extended chart;
  - the second move page;
  - the eggs;
  - the new-game partner choice;
  - the Renamon guide;
  - Biyomon's transport.
- 1.5 saves are converted.
- New items and new maps come from files too, through the same system.
- **The system is always on.** It is part of the port, not a switch. Every other mod is written against one game.
  With no content folders and the roster off, the game must look and behave exactly like stock, and the chart, the
  move screen and evolution included.
- Build it locked and future-proof: anything added later must fit without reworking the foundation ("think hard ...
  so we can build a system that is locked and future proof for anything we can add").
- The how was left to the builder.

## Design

### 1. The Digimon folder

One folder per Digimon, inside a pack's `digimon/` folder (packs: section 13). Its key is
`<pack-id>:digimon/<folder>`. It holds:

- `digimon.toml` with:
  - name, level, type/attribute;
  - base stats and lifespan;
  - field and battle data: the fields of a `DIGIMON_DATA` row;
  - the move list (ids from the game's list);
  - the optional signature finisher;
  - raise data;
  - evolution requirements and the Digimon it can evolve into or come from, by key or by stock name;
  - training animations;
  - whether it is an egg or a starter;
  - its voice choice: a stock voice or its own;
  - chart placement hints.
- `model.mmd`: the model in the game's MMD format, with its animations.
- `texture.tim`: its ALLTIM row.
- optionally `finisher.efe`: its finisher effect.
- optionally its voice data, and a chart icon.

A **format version** in `digimon.toml` lets later versions add fields without breaking old folders.

Folders are found in one documented place: the user's mod folder and enabled packages (the exact place is the
builder's call; see "Left to the builder"). Each is validated at launch against the schema and against the game's
real limits:

- the model fits the partner buffer;
- the moves exist and are allowed for its type;
- its evolution targets exist.

A folder that fails is refused whole, with one message naming the folder, the file and the field. The rest still load.

A stock Digimon is referred to by its stock name or its stock id. A modded one is referred to only by key.

### 2. Rotating slots

- **Which values are slots:** byte values not used by stock or by the active roster. Today that is 180-254, which is 75
  slots.
- **When a slot is filled:** when the game needs a modded Digimon: the partner becomes one, a map places one, a battle
  includes one, a script or menu names one. Filling a slot writes its rows in every per-species table, served from the
  registry, and points its model, texture and voice lookups at the folder's files.
- **When a slot is freed:** when nothing references it any more. The partner's slot is never freed while it is the
  partner. The builder defines "references" exactly and asserts it (see "Left to the builder").
- **Running out:** with at most a handful of species alive at once, running out must be impossible in normal play. If
  it ever happens, that is a loud error, never a silent reuse.
- **Saves:** a save stores the slot byte, as the game does, plus the slot-to-key map for every slot the save mentions.
  On load the keys are re-bound to slots. A key whose folder is missing on load is a clear message to the player, and
  the save is not loaded with a broken partner.
- **Tables:** tables the game reads inline (`DIGIMON_DATA`'s 304 sites and the rest) are relocated once into the
  Expansion arena with rows up to 255. That is the roster's method, extended (INTERNALS §4.1). Slot rows are written
  into the arena. Tables whose readers are replaced in C live in the registry, not in guest memory.

### 3. Replaced in C

These functions, or the subsystems around them, are replaced with C from the decomp, rewritten to read the registry and
the slots and with their limits removed:

- **Model, texture and voice loading:** the five ceiling checks, `loadDigimonTexture`'s row read, `loadVLALL` and
  `loadPartnerSounds`. They serve slot species from their folders.
- **The evolution choice:** the In-Training, Rookie, Champion and Fresh choosers. They read evolution paths from the
  registry with no 127 limit, and stock and roster species keep the results they have today. `dw_evolution.c` already
  holds a C copy of the chooser; this finishes that work.
- **The evolution scene's shatter scratch**, sized for the largest model present.
- **Raised flags for modded species**, kept by the port per save rather than in the game's full trigger bank.
- **The signature finisher:** effect lookup (`getEFEDATEntry`), the effect remap at battle setup, the finisher's name
  and data. These are 1.5's per-species finisher mechanism, rebuilt generally. Growlmon's two-hit finisher is a flag in
  its folder.
  - *Builder's call (2026-11-22, after the builder check):* in this project a folder's finisher defines its effect, its
    name and the two-hit flag, and picks its numbers (power, MP, range, status) from a small set of shared finisher
    rows, as 1.5 does with its Rookie, Champion and Triple Finish rows. Battle code fires finishers only for move ids
    0x3A-0x70 (`battle_main.c:620`), and only 110 and 112 are free there. So the third shared row must be found without
    changing any stock Digimon's move or animation: 1.5's move of Numemon and Geremon off 108 is not copied unless it
    is shown to change nothing visible. Per-Digimon finisher numbers mean reworking `MOVE_DATA`'s 133 inline reads, the
    same work as new learnable moves, so they move to that later step.
- **Lists of all species,** which read the registry:
  - the evolution chart;
  - the Black Market;
  - the Evolution Guide;
  - arena cup pools, if modded Digimon are to appear there (the builder states which).

Every replacement is checked against the stock function's results for stock and roster species before it ships.

### 4. The evolution chart

A chart that lays itself out:
- every raisable Digimon (stock, roster, modded) on a page grid grouped by level;
- as many pages as needed;
- page turning with the shoulder buttons, as 1.5 does.

It replaces `renderEvoChartView`, `renderEvoChartDetail` and the chart part of `tickPlayerMenu`. Icons come from the
game's own chart icons for stock species and from each folder's icon for modded ones. A modded Digimon with no icon
gets a generated fallback that is plainly labelled, not a donor's icon. It must work on every renderer, so it is drawn
by the game's own 2D routines, not by the host overlay the Evolution Guide uses.

### 5. The second move page

The move screen (`renderDigimonMovesSelected`, `renderDigimonMoveBox`, `equipMove`, `getEquippedSlot`, `hasMove`,
`learnMove`) is replaced so a Digimon's known moves span as many pages as needed. It matches 1.5's second page in look
and controls, from the game's own 2D routines.

*Builder's call (2026-11-22):* on stock today every learnable move fits the one screen: a 7×8 grid of techniques
0-0x39 (`game_menu.c:3060-3239`), learned moves kept as one bit per technique id (`utils2.c:311-331`). 1.5 needed a
second page because it grew the move list to 178 entries. So:
- The screen pages over the move registry. With stock content it shows exactly the stock page.
- The second page appears as soon as there are moves to put on it (modded moves later, and finishers if they are
  listed).
- What 1.5's second page actually shows is measured in the game at the start of part 2, and matched.
- Learned moves move to a per-save bit set sized from the move registry, so the 0x39 limit goes too.

### 6. Eggs and starters

- **Eggs:** the egg choice reads its list from the registry: stock eggs plus folders marked as eggs. 1.5's eight eggs
  are the four stock eggs plus Chicomon, Leafmon, Pabumon and Jyarimon from the converted folders.
- **Starters:** the new-game partner question reads its list from the registry. 1.5's Veemon, Wormmon, Renamon and
  Guilmon are folders marked as starters, each with its starting moves.

1.5 does both inside its own DOOA overlay and scripts. Here they are rebuilt on the stock game.

### 7. 1.5's content, converted locally

A converter runs on the player's machine:
- **Input:** the player's verified stock disc and the 1.5 patch the app already ships (`dw.1_5`'s BPS).
- **Output:** one folder per 1.5 Digimon, in the user's data folder, never in the repo or a package.

It writes:
- each model;
- each texture row;
- each finisher effect, name and data;
- the voices;
- each Digimon's rows, from 1.5's tables (the pass lists where each lives);
- the egg and starter flags.

Glimhigh (300) and the three Angewomon copies (217-219) are left out as unreachable or unrunnable (the pass, Task 7 of
the Black Market). Veemon keeps no number at all: it is just its key (for example `dw15:digimon/veemon`). The converter's output is
one pack.

The converter checks the 1.5 image's hash before reading anything, and it can be re-run.

### 8. The Renamon guide and Biyomon's transport

These are 1.5's map and script changes. They are rebuilt as an ordinary stock-game map/script mod, the way the new maps
are built (guarded, generated from the disc, no game data shipped). They refer to converted Digimon by key.

### 9. Save conversion

A converter turns each 1.5 memory card (`saves/dw15/card1.mcd`, `card2.mcd`) into a card for the stock game with the
new system. It handles:
- 1.5 species ids (114 and 180+) become keys and slots;
- 1.5's raised flags and its other save fields;
- item 127 (Glimpup Gem on 1.5, Metalbanana on stock);
- story flags 1.5 changed.

It never writes the original 1.5 cards. It reports anything it cannot carry over, by save slot and field. It is
verified against real 1.5 saves taken through the game, not only constructed ones.

### 10. Retiring 1.5

After goals 1-6 pass in the game:
- remove the `dw.1_5` package and every 1.5 edition, with the generators and checks that exist only for them
  (`gen_newmap_dw15.py`, `gen_roster_dw15.py`, `gen_dw15_extras.py`, `check_dw15_compat.py`, the `--dw15` test modes);
- remove the "works on 1.5" rows from the README;
- keep the save converter.

Removing 1.5 is irreversible for players only once a release ships it. Until then it is a branch the owner can revert.

### How the roster fits

The Expanded Roster keeps its 52 species on their stock ids (63-114) with stock models. Its data is unchanged. It gains
a place on the new chart, and its species work in the new choosers. Moving the roster's own data into folders is
allowed later but not required here.

### 11. Items from files

- **The limit:** an item id is one byte in the game. That covers the bag (`uint8_t array[30]`), chests, shops, drops
  and scripts. The stock game uses 0-127 (Metalbanana is 127). So items use the same rotating slots as Digimon, over
  the free values 128-254. The bag holds at most 30 kinds, so a player can't run out in normal play.
- **The folder:** `item.toml` (name, description, price, colour, whether it can be dropped, what it does) and its icon.
- **What an item does:** chosen from a vocabulary of effects the port implements in C. Examples: heal HP or MP, raise a
  stat, change weight or mood, cure, feed, evolve into a named Digimon (by key), teach a move. Each effect is one
  replaced branch of the game's item-use code. The vocabulary is versioned and can grow.
- **How players get them:** shop stock, chest contents and enemy drops are named by key, both in item folders and in
  map folders.

### 12. Maps from files

- **The limit:** a map is a `MAP_ENTRIES` row, and the row is one byte in saves and scripts. One free row is left
  today (252). So maps also use rotating slots: the free rows, plus rows the port can reclaim, hold whichever modded
  maps are reachable from the current one. A save made on a modded map records its key. That generalises today's rule
  of "a save names the host map" (INTERNALS §3.2).
- **The folder:**
  - the built map files: `.MAP`, `.TFS` and the DG script;
  - `map.toml` for:
    - its entrances and exits (which stock or modded map, which warp);
    - its music;
    - its characters (Digimon by key, with talk and fight settings);
    - its chests and shops (items by key);
    - its save rule.
- **Who builds the map files:** a modder builds them with a public tool, which is today's map generators
  (`gen_newmap.py`, `gen_factory.py`, `gen_market.py`) made general: art in, collision, script and files out. The port
  itself only reads finished folders, so no rebuild of the port is ever needed.
- **Scripts:** written in a readable text form that the tool compiles to the game's script bytes. Talk, choices,
  fights, flags, giving items and warps are expressed by key, not by raw ids.
- **Entrances into stock maps:** declared in `map.toml` and applied as the port's own guarded change at the named
  stock spot, the way the glade, the factory and the Black Market add theirs today. Two folders claiming the same spot
  are refused, with both named.
- **The existing new maps:** the glade, the factory and the Black Market are converted to map folders. That proves the
  format, and they stop being special cases.

### 13. The locked foundation: what every future content type gets for free

The owner asked for a system that is locked and future-proof. "Locked" here means the foundation's rules are written
down as a contract (`docs/CONTENT.md`) and only ever grow. A new content type, such as moves, Battle Mode teams,
tournaments, quests or music, plugs into the foundation. It never reworks it. The foundation is built in part 1, with
all of the following in it, even where Digimon alone would not need it yet.

**Packs and keys**
- **A pack** is a folder: `pack.toml` (id, version, author, the content-system version it needs, dependencies on other
  packs with version ranges, optional dependencies, load-after hints) plus content folders by type (`digimon/`,
  `items/`, `maps/`, and later `moves/` and the rest).
- **A key** is `pack-id:type/name`, for example `capablemite.dw15:digimon/veemon`. Keys are the only way content
  refers to content. A key, once published in a pack's version, is never reused for something else.
- **Stock content has keys too:** `stock:digimon/agumon`, `stock:item/meat`, `stock:map/MAYO01`, generated from the
  disc. A pack refers to stock and modded content the same way. The stock key list is part of the contract.
- **The roster and the existing new maps** become packs with keys: `dw.roster`, then `dw.glade`, `dw.factory` and
  `dw.market` when part 8 converts them. So old and new content are one system.

**Changing content, not only adding it**
- A pack can override fields of any content it can name, stock included: a stock Digimon's stats, an item's price, a
  map's shop.
- Overrides apply in one deterministic load order: dependencies first, then load-after hints, then pack id.
- Two packs overriding the same field of the same content is reported by name, every time. The later pack in load
  order wins, and the player can see that.
- Removing stock content is not allowed. A pack can hide content from lists, for example take a Digimon out of the
  chart, but never delete what saves or scripts may refer to.

**Versions**
- Every file carries its format version. The content system has one version number with a policy: additions in minor
  versions, breaking changes only in a major version, and each major version ships a migration for old packs.
- A pack that needs a newer content system than the port has is refused with a message that says so.
- Each content type publishes a machine-readable schema (JSON Schema, generated from the same definitions the port
  validates against). Editors and tools can then check packs without running the game.

**Saves and state**
- **Saves record content by key, never only by slot.** A save also records the packs and versions it was made with.
- **Loading a save whose pack is missing** never silently corrupts it. The player is told which pack is missing. What
  is safe is decided per type: an item can become "unknown item" and be kept, but a partner cannot. The save loads only
  if nothing unsafe is missing.
- **Pack state:** every pack gets its own saved variables (flags, counters, small values), by name, as many as it
  needs. Today new content fights over the game's few free trigger flags (631-639, 641-649). With this, no pack ever
  needs one again.
- **Everything the slots and the registry hold at run time lives in guest memory** (the Expansion arena). That covers
  slot bindings, per-slot rows and pack state. So savestates, rewind and netplay rollback carry it automatically, as
  the framework requires (`mod_plugins.h`). A save-state callback only re-binds host-side caches.
- **Save converters are a general mechanism.** 1.5's converter is the first. A future pack version that changes keys
  ships a key-rename map, and old saves follow it.

**Netplay**
- Both players must run the same packs at the same versions. The pack set's hash is part of the match handshake, and
  a mismatch is refused with the list of differences.

**Text**
- **Names, descriptions and dialogue are keyed text in per-language files.** One language is required; others are
  optional.
- **Text is written in ordinary UTF-8** and converted to the game's text encoding at load. A character the game's font
  cannot draw is a validation error naming the file and line, never a garbled box.
- **A future font pack** extends what can be drawn, and the check follows the active font.

**Behaviour, not only data**
- **Everything content can do goes through one game interface in C:** give and take items, change partner stats, start
  a fight, warp, set and read pack variables, show text and choices, evolve, play music, and query the clock, the
  weather and the partner. It is versioned and documented like the file formats.
- **Today's users of it:** item effects (part 7) and the map script language (part 8). Map scripts compile to calls
  into it, not to raw game script bytes wherever a call exists.
- **Events:** the interface also defines events content can attach to: entering a map, talking to a character, a
  battle ending, an evolution, a day passing, an item used, a save. In this project, events are attached declaratively
  in content files.
- **A later embedded scripting language,** if one is ever added, sits on this same interface and these events. That is
  why they are designed now. Any such language must be sandboxed.

**Safety**
- Packs are data only: no native code, ever. That matches the framework's rule that archives never provide native
  code. A downloaded pack can't run code on the player's machine.
- Native C stays the port's own, trusted and reviewed.

**Rotating slots, generalised**
- **One slot allocator serves every table the game indexes by a byte:** species, items, map rows, and later moves,
  music tracks and character types.
- **Each slot table declares** which values are free, how a reference is counted, and what must be written when a
  slot is filled.
- **Running out is a loud error,** never silent reuse. The allocator's state is in guest memory (above).

**Assets**
- **This project reads game formats only:** MMD models, TIM textures, EFE effects, the game's voice banks and map files.
- **Asset references are typed,** for example `model = "model.mmd"`. A later tool or loader can accept modern formats
  (glTF, PNG, WAV) and convert them without changing the content files' meaning.
- Conversion happens in tools, or once at load into a cache. It never happens per frame.

**Tooling for modders**
- **`content check`:** a command-line validator built from the same code the port uses, so a pack that passes it
  loads.
- **`content new`:** writes a pack template with one complete example of each content type.
- **A mod report in the port:** lists every pack, its contents, its overrides and conflicts, what failed and why. It
  is readable from the launcher's log and from the debug harness.
- **Hot reload of packs while the game runs** is not built now. Nothing in the foundation may make it impossible:
  registries are rebuilt from files, not baked.

**Parity**
- Every stock function the foundation replaces has a parity test against the original, driven by the debug harness
  on stock content. With no packs loaded the game must match stock exactly.

The contract (`docs/CONTENT.md`) is written in part 1, before content types beyond Digimon exist, and reviewed against
this list.

## Order of work

This is one project in eight parts, each planned and verified on its own, in this order:
1. **The shared content system and Digimon folders:** registry, folders, keys, validation, rotating slots and save
   records, all built for every content type. Proven with one test Digimon made from an existing stock model. That
   Digimon loads, is a partner, evolves in and out, fights, saves and loads.
2. **The chart and the move pages.**
3. **The 1.5 converter and the signature finishers.** All of 1.5's Digimon load and fight.
4. **Eggs and starters.**
5. **The Renamon guide and Biyomon's transport.**
6. **Save conversion, then retiring 1.5.**
7. **Items from files.**
8. **Maps from files,** with the glade, the factory and the Black Market converted to map folders.

Parts 5 and 8 meet: the Renamon guide and Biyomon's transport could be the first map folders, if part 8 is built
before part 5.

## Left to the builder

- Where folders live and how they appear in the launcher (plain folders, packages, or both). A modder must be able to
  add one without writing a manifest.
- The exact `digimon.toml` schema and its documentation. It should be written for modders, with one complete example.
- The slot reference rule, the save format for the slot map (in the card or beside it), and the asserts.
- Which subsystems to replace wholesale versus hook, guided by the decomp and the pass's site lists.
- Whether modded Digimon appear as map enemies, arena cup entries or Black Market goods, and how a folder says so. They
  should be able to; the builder states the defaults.
- How the Evolution Guide reads modded species.
- The checks:
  - a test pack;
  - a `verify_*` mode per part;
  - the stock-versus-replacement comparisons;
  - the converted 1.5 Digimon each loading, fighting, evolving and saving;
  - converted 1.5 saves loading with partner and progress intact.
