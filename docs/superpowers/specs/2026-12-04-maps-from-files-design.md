# Part 8: maps from files (design)

Status: designed 2026-12-04 from a read-only recon of the decompilation, the disc and the port
(`.superpowers/sdd/2026-12-04-part8-recon/maps-recon.md`, git-ignored). The owner delegated design and approval
decisions. Master spec: `docs/superpowers/specs/2026-11-22-moddable-digimon-design.md` section 12 ("Maps from files"),
with its game interface, Slots and Saves sections. `docs/CONTENT.md` is the modder-facing reference this part extends.

## Intent

A modder adds new places to the stock game with a folder per screen: the built map files, a readable script and a
`map.toml` saying where its doors lead, who stands there, what plays, what lies in its chests and what its shop sells.
Everything is named by key, so a map can lead to another pack's map, hold another pack's item and cast another pack's
Digimon. The port reads finished folders at run time; no rebuild, no manifest, no native code. The glade, the
Abandoned Factory and the Black Market stop being special cases and become the first map folders, which proves the
format. The owner's aims for the whole project apply: a memorable experience, very easy modding, mods compatible with
everything, generous rewards for hard fights.

## Goals

- **Maps are content.** `maps/<name>/` in any pack, one folder per screen, named `<pack>:map/<name>`. Stock screens
  get keys too: `stock:map/<file>` (`stock:map/MAYO03`), generated from the disc like the other stock keys.
- **Unlimited maps, rotating rows.** A screen is a `MAP_ENTRIES` row and a row is one byte. Pack screens take rows from
  a rotating pool, the way Digimon and items take slots: only the screens reachable from where the player stands hold
  a row. Running out is a loud error, never a silent reuse.
- **Doors by key.** A folder's exits name the screen and arrival they lead to, stock or pack. A folder's entrances into
  a stock screen name the host, the host's warp slot, its cells and the arrival spot; the port adds them at run time,
  checked against the stock bytes. Two packs claiming the same spot are refused, both named.
- **A readable script language**, compiled by the port when the screen is served: talk, choices, branches on flags,
  pack variables, items and money; set flags and variables; give and take items and money; fights; warps; music;
  shops; and the port's own services. Items, Digimon, maps and shops are named by key, resolved to whatever is bound
  at that moment.
- **Chests, pickups and giveaways by key**, with flags owned by the pack, so a chest stays opened and a reward is given
  once.
- **Characters by key:** Digimon placed on the screen with talk and fight settings; fights against teams named by key.
- **Shops on pack maps**, their goods by key, using the item system's shops.
- **Saving on a pack map is safe.** The card names a stock host, as today, so the unmodded game loads it; the record
  beside the card names the screen by key, and a load puts the player back there.
- **The three port maps become packs** (`dw.glade`, `dw.factory`, `dw.market`), behaving as they do today, still
  switched by their launcher toggles. Their cards and progress carry over.
- **A public tool to build the map files**: today's map generators made general. Art and a layout in; `.map`, `.tfs`
  and a `map.toml` skeleton out. Painting the art with the local image models stays optional; a modder can supply art.
- **Works with everything that stays:** Expanded Roster, pack Digimon and items, the Evolution Guide, Guaranteed Item
  Drops, the cheats, every renderer, widescreen (including the 21:9 sliver), Smooth 60 FPS, save states.

## Non-goals

- Adding characters, chests or scripts to stock screens (beyond entrances). A later part, through the same served
  script route the house uses.
- Reclaiming stock rows 50, 61 and 65 for the pool. Later, once their two untraced `TELEPORT` ops are traced.
- Editing a stock screen's art or collision beyond an entrance's cells.
- Overrides of map content by another pack (its shop goods, chest items, exits), and entrances into another pack's
  screen. Entrances go into stock screens only; pack screens link to each other through their own exits. Overrides
  join the override system later, on the same keys. *(Designer's call, from the builder check.)*
- An embedded general scripting language. The map language compiles to the game's own script ops and the port's
  interface calls; it has no loops, no arithmetic beyond add, and no access outside its pack.
- Per-language text files. Text is the default language, as names are for Digimon and items.
- New music. A map picks a stock track.

## Anti-goals

- A card the unmodded game cannot load, or that crashes it. Never.
- A stock screen changed when its bytes are not the ones the change was written for.
- Two packs silently sharing a door, a row or a flag.
- Native code from packs. Services are the port's reviewed C, reached by name.
- Players losing progress already made in the glade, the factory or the Black Market.

## Constraints (from the recon)

- **Rows.** `MAP_ENTRIES` (0x801292D4) has 255 rows of 16 B. The stock disc leaves 239-246 and 250-252 empty; the port
  maps fill all but 252. Converting them frees the pool to these 11 rows. A screen id is a u8 in saves, `WARP_TO`, the
  MAP warp table, the MAPHEAD `FB` row, poop piles and several row-indexed C tables.
- **Files are served.** MAP and TFS are read through `readFile`, which `dw.content` already overrides for slot models;
  the TFS is read again after battles, evolutions and the jukebox. DG scripts come through `getScript` (an entry
  filter address already in `game.toml`). The 21:9 sliver reads TFS bytes by path and needs the served bytes too.
- **The script buffer is 0x4000 B.** An op outside the dispatched ranges ends a script silently, so the compiler must
  emit exact widths. Item and map operands are u8; triggers are u16.
- **Flags.** Stock ops test only trigger bits, and only 17 trigger ids are free (632-639, 641-649). `getTriggerOffset`
  (0x80106CA8) is the single path to the trigger bytes in the decompilation, including the script IF and chests.
- **MAPHEAD** is read once at boot into 0x801B1D30; each row's `FB` section (script id, music, `LOAD_DIGIMON`,
  `SET_DIGIMON`, arrival) lives there, and some port sections jump to absolute MAPHEAD offsets.
- **Casts.** At most 8 records and 4 species on a screen, and a 197,520 B heap for their models.
- **Entrances.** The host's warps and the arrival spawn are placed by `loadMapEntities` before any existing hook;
  collision is copied by `loadMapCollisionData`. The host MAP bytes arrive through `readFile` first.
- **Saves.** `createSavegameChecksum` is hooked by `dw_newmaps.c`, `dw.content` and the roster; the roster's payload
  hash leaves out exactly the fields `dw_newmaps.c` rewrites.
- **The content arena** has 1,856 B free, kept for this part.
- **MAPHEAD room** for bound rows' sections is about 1.3 KB (entries 256-511 and the 312 B tail, GAME.md 4.1); sections
  are laid out per bound row inside it, and running out is a loud error like any slot.
- **Circuitry.** The owner's rule: every new area's art carries circuit-board motifs like the stock maps. Only the
  Black Market has them today.

## Approaches

1. **Everything at run time, scripts compiled by the port (chosen).** The port binds rows, serves files from the
   folder, adds entrances in the host's file buffer as it loads, and compiles `script.txt` at serve time, so keys
   resolve to the values bound right then. `content_check` runs the same compiler, so a script that passes loads.
   Risk: the entrance hook, proved first.
2. **Run time, scripts compiled by an offline tool.** The tool emits bytes plus relocations the port fills in. The same
   run-time work plus a second format, and a modder reruns the tool after every edit.
3. **Generate launcher packages from folders at start-up.** Reuses guarded patches, but rows cannot rotate (one free
   row), packs would need manifests, and it caps the number of maps at a handful.

Option 1 was chosen (the owner handed the how to the designer): it is the only one that keeps folders data-only and
unlimited, and it removes the relocation format entirely.

## The design

### The folder

```
packs/<pack>/maps/<name>/
  map.toml      the screen's description
  screen.map    built MAP file (tool output)
  screen.tfs    built TFS file (tool output)
  script.txt    the screen's script, readable
```

`map.toml` (format 1), each table checked by `content_check` and the game's loader:
- `name`, `music` (a stock track by name), `area_name` (the loading name, a stock name or the default).
- `[[exit]]`: `slot` (the warp slot in the built file), `to` (a map key), `arrival` (the target's arrival name or
  number). The built file's warp targets are ignored; the port writes them from these lines.
- `[[arrival]]`: `name`, position and facing. Exits elsewhere name these.
- `[[entrance]]`: `host` (a stock map key), `slot` (the host's warp slot), `cells` (the host collision cells that
  become the door), `arrival` (where the player stands in the host on the way back), `to` (this screen's arrival).
- `[[character]]`: `digimon` (key), position, facing, `talk` (a script section name), `follow` and `autotalk`
  settings, and `fight` (a team by keys, `fleeable`, `once` flag).
- `[[chest]]` and `[[pickup]]`: `item` (key), position, facing; a chest's flag is named or given automatically.
- `[[shop]]`: `name` and goods by item key with prices, opened from the script.
- `[save]`: `host` (a stock map key) and `host_arrival`: where the card says the player is when they save here.

### Keys and rows

- Map keys join the existing key scheme. `stock:map/<file>` keys are generated from the disc with the other stock
  keys, and `content_check stock-keys` prints them.
- **A stock map key names one row.** The disc does not map files to rows one to one: rows 65 and 232 both name
  `YAKA25`, and a few rows name no file or one not on the disc (rows 75 and 131 are `GIAS06A` and `GIAS06B`). A file
  used by exactly one row is keyed by its name (`stock:map/MAYO03`); a file used by several rows is keyed once per row
  with the row number (`stock:map/YAKA25.65`, `stock:map/YAKA25.232`), and the bare file name is not a key. An exit
  goes to exactly the row it names. An entrance applies only while the game is loading the row it names, so a door in
  one growth state does not appear in the others; a modder wanting it in several lists each. The key set only ever
  grows. *(Designer's call, from the builder check.)*
- A map-row slot table joins the Digimon and item ones. When a screen loads, the port binds rows for it, every screen
  its exits name, the previous screen (the flee target) and its save host if that is a pack screen; at each load it
  frees rows nothing names any more. Binding a row writes the `MAP_ENTRIES` row and the screen's MAPHEAD section into
  guest memory, laid out at its final offset, so save states carry them.
- Everything that names a row by number is either written by the port from keys at bind or serve time (MAP warp
  targets, MAPHEAD sections, compiled `WARP_TO`) or swept as a reference (current and previous screen, poop piles).
  A poop pile on a pack screen whose row is freed is removed, as `dw_newmaps.c` does at save today.

### Serving

- `screen.map` and `screen.tfs` come through `dw.content`'s `readFile` override, for every read including the TFS
  re-reads, and through the sliver's TFS source.
- `script.txt` is compiled when `getScript` asks for the screen's script id, into the 0x4000 B buffer. A script that
  fails to compile is refused at load by `content_check` and the loader; it never reaches the game.

### Entrances into stock screens

- Applied by a call-original wrap on `readFile`: after the host's MAP bytes are read and before `loadMapEntities`
  runs, the port writes the warp slot and the door cells into the buffer.
- **The guard is the whole host file.** The stock keys carry each stock MAP file's hash, made from the player's disc
  with the other stock keys. An entrance is applied only when the bytes just read hash to the stock file's hash (so
  nothing else changed the host) and its warp slot is empty in that file. The door cells may be any value: doors
  overwrite wall cells on purpose (a strip beside a wall must be two rows deep, GAME.md 3.9), and all three port maps
  need that. The folder carries no expected bytes. A failed guard refuses that entrance, logs it and shows it in the
  mod report; the host loads as it was read. Several entrances into one host from different packs all apply to the
  same stock read when they do not overlap. *(Designer's call, from the builder check.)*
- Two folders naming the same host warp slot or overlapping cells are refused at load, both named. So is a folder
  naming a spot a shipped package patches.
- This hook is the least proven piece; the first task of the first phase proves it in the game, including the path
  where the game skips the MAP read (`SKIP_MAP_FILE_READ`). If it cannot be proved, the builder stops and reports
  before building on it.

### The script language

- A text file of sections: `arrival`, named talk sections, and step or confirm sections tied to cells. Lines are
  statements: `say`, `choice` with branches, `if`/`else` on a flag, a pack variable, an item count or money, `set`
  and `clear` flag, `set` and `add` variable, `give` and `take` item or money, `fight` a team, `warp` to a map key,
  `music`, `shop`, `service`, `end`. Labels and jumps are the compiler's business.
- Text follows the game's dialog rules (fullwidth conversion, line length, the item and species name codes).
- Pack variables become readable by scripts here. Ops the game lacks (reading a variable, calling a service) are the
  port's interface calls, the first piece of the game interface the master spec plans. They are versioned in
  `docs/CONTENT.md`.
- **Flags.** A pack's flags are named, owned by the pack, saved in the record and carried by save states. They are
  served to the game as trigger ids from a range the port reserves, by overriding `getTriggerOffset` so those ids
  address the port's flag area. Chests use them too. A script may also read and write a stock trigger by number, as
  stock scripts do; the converted port maps keep their triggers 627-631, so cards already holding them keep their
  progress with no migration.
- **Services** are named entry points into the port's C, listed in `docs/CONTENT.md`. Part 8 has one: the Black
  Market's evolution service. Packs cannot add services.

### Characters, fights, chests, shops

- Characters and fight teams name Digimon by key; their slots are bound when the screen loads, before the screen's
  section places them, and counted by the map sweep while they stand there.
- Casts are checked at load: at most 8 records, 4 species, and the model heap estimate.
- Chests and pickups name items by key; the compiled arrival spawns them with the bound value and the chest's flag.
  An item held in a chest keeps its slot, as the item sweep already does.
- A full bag when opening a chest with a pack item behaves as the stock game does for stock items.
- Shops on pack screens use the item system's shop lists; the shop key comes from the folder. Opening a shop on a row
  the stock game does not list as a shop row is proved in the game in the phase that builds it.

### Saves

- Saving on a pack screen writes the folder's save host and host arrival to the card, as `dw_newmaps.c` does today, so
  the unmodded game loads the card.
- The record gains the screen's key, its arrival and the position (record format 6). A load binds the key to a row and
  puts the player back on the pack screen. If the pack is gone, the player stands at the host and the log says why.
- `dw_newmaps.c`'s fixed table and save hook are retired once the three maps are packs; the generalised rule keeps
  inside the payload fields the roster's hash already leaves out.

### The three port maps

- `dw.glade`, `dw.factory` and `dw.market` are folders shipped inside their launcher packages and loaded as packs only
  while their toggle is on, as the 1.5 toggle's generated pack is. Their files, scripts, music, casts, rewards and save
  hosts stay as they are today; their verify suites move to the folders.
- The compiled-in `.inc` tables, `k_maps[]` and the file-serving plugins are removed.
- The factory and the glade predate the circuitry rule. They are converted unchanged first (that proves the format),
  then repainted with circuitry using the market's method as the last phase of this part.

### The public map tool

- `tools/mapmaker` (name the builder's call) generalises `gen_newmap.py`, `gen_factory.py` and `gen_market.py`: a
  layout (floor, walls, doors, arrivals, character spots, the circuitry guide) and art in; `screen.map`,
  `screen.tfs` and a `map.toml` skeleton out. It checks the circuitry classifier on the art and refuses art without it.
- The image-model painting path stays available for the port's own maps and for modders who have it, but is never
  required.

## Phases

- **A. The folder, rows, serving, entrances, saves; the glade converted.** Map keys, the `map.toml` schema, the row
  table, file and script serving, the entrance hook (proved first), the script compiler for what the glade needs,
  record format 6 (pack flags moved to Phase B, the plan's ruling). Done when the glade plays from `dw.glade` exactly
  as it did.
- **B. Multi-screen areas, scripts by key, services; the factory and the market converted.** Chains of screens, casts
  and fight teams by key, pack variables in scripts, the service interface with the market's evolution service.
- **C. Chests, pickups, giveaways and shops by key; the public tool.** The rest of the language, shops on pack screens,
  and the generalised map tool with its documentation and one complete example folder for modders.
- **D. Circuitry for the glade and the factory**, repainted with the market's method and gates.

Each phase merges separately, on the owner's word.

## Left to the builder

- The exact `map.toml` and script grammar, written for modders with one complete example each.
- The reserved trigger range for pack flags, the flag area's size within the arena, and the record format for flags.
- Script ids for served pack scripts (241 and up are free) and how they map to rows.
- How a toggled package's folder is loaded as a pack (the 1.5 toggle's extra-folder route or a package resource).
- The hook order on `createSavegameChecksum` and how it is pinned.
- The public tool's name, layout input format and how much of the three generators it keeps.
