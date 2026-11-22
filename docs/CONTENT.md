# Content packs

This is the contract for adding content to Digimon World Recompiled from plain folders: new Digimon now, and items, maps
and more later. It is written for modders. Its rules only ever grow: a pack that follows this page keeps working when
the port adds content types or fields.

The design behind it is `docs/superpowers/specs/2026-11-22-moddable-digimon-design.md` (section 13), and the port's side
of it is `docs/INTERNALS.md` §3.6.

**What is built.** Each section says either **Built in Part 1** or **Planned, part N** (the spec's order of work).
Part 1 is the foundation and is being built now. `content_check check` runs the game's own pack loader, so today it
checks:

- which folders are packs, and each pack's budget;
- every `pack.toml` and `digimon.toml` against the schema below: fields, types, ranges and format versions;
- that no two packs share an id;
- dependencies and their versions, and the load order;
- that every key resolves, to stock content (read from your disc: see Tools) or to a loaded pack's;
- overrides, and two packs overriding the same field;
- that the game's font can draw every name.

Not checked yet: the model limits (bones, the partner buffer, the evolution scene's scratch; see Assets).

The content system's version is **1.0**. With no packs in the folder, the game behaves exactly as the stock game
does.

## Quick start

1. Make a pack from the template: `content_check new my.pack my.pack`. It writes a folder `my.pack/` holding a
   `pack.toml` and one complete Digimon, the example at the end of this page.
2. Edit it. Every field is explained below.
3. Check it: `content_check check <folder holding my.pack>`. Each problem is one line, in the form
   `<pack folder>/<file>:<field>: <what is wrong>`, for example
   `my.pack/digimon/example/digimon.toml:level: expected one of: fresh, in_training, rookie, champion, ultimate`. A
   line for two packs overriding the same field follows. The exit code is 0 when nothing is refused; an override
   conflict alone does not change it. The mod report, the same one the game writes, goes to the error stream.
4. Put the pack folder in **`<game folder>/mods/packs/`**. No manifest or package is needed. *(Built in Part 1: the
   folder exists from Part 1, and the game reads packs once the loader lands.)*

`content_check schema digimon` (or `pack`) prints the JSON Schema for a file. Editors that understand JSON Schema can
then check a pack as you type. The schema is generated from the same table the port validates against.

## Packs — built in Part 1

A pack is a folder in `mods/packs/`. The folder's name is up to you; the pack's identity is its `id`.

**Locked rule: packs are the direct children of `mods/packs/` only.** Every folder directly inside `mods/packs/` is a
pack and must hold a `pack.toml`; a folder without one is reported. A `pack.toml` deeper down, such as
`mods/packs/collection/a/pack.toml`, is never a pack of its own, so a pack cannot hide inside another pack.

```
mods/packs/
  my.pack/
    pack.toml
    digimon/
      examplemon/
        digimon.toml
        model.mmd        (optional: a file of its own instead of a stock asset)
```

Content goes in one folder per entry, inside a folder named for the type: `digimon/` now; later `items/`, `maps/` and
others. A folder in a pack that is not a content type (`notes/`, `art-sources/`) is ignored.

### `pack.toml`

| Field | Required | What it is |
|---|---|---|
| `format` | yes | The file's format version: `1`. |
| `id` | yes | The pack id: lowercase letters and digits in dot-separated parts, such as `capablemite.dw15`. **Locked rule:** each part is one or more of `a-z` and `0-9`, so no leading, trailing or doubled dots. It is the first part of every key the pack defines. Up to 64 characters. `stock` and `dw` are reserved. |
| `name` | no | A display name for the mod report. |
| `version` | yes | The pack's own version, `MAJOR.MINOR.PATCH`. |
| `author` | no | Shown in the mod report. |
| `content_system` | yes | The content system version the pack needs, `MAJOR.MINOR`: `"1.0"`. |
| `[[depends]]` | no | One table per pack this one needs: `id`, an optional `version` range such as `">=1.0.0, <2.0.0"` (comma means "and"), and `optional = true` to use the pack when present but never refuse without it. Up to 64. |
| `load_after` | no | Pack ids to load before this one when they are present. A hint, not a dependency. |
| `[override."<key>"]` | no | Fields to change on content another pack or the stock game defines (see Overrides). |

Two packs with the same `id` are both reported, by folder, and neither loads.

**A pack's budget.** A pack holds at most **256 content folders** (every type together) and at most **512 KiB of TOML**:
its `pack.toml` plus every content folder's file. A file over the 256 KiB file limit (below) is refused unread and
does not count. Both are checked from the folder listing before any of the pack's files is read. A pack over either is
refused whole, with one line:

- `my.pack: more than 256 content folders (has 300); nothing in it is read`
- `my.pack: its TOML files total more than 512 KiB (600 KiB); nothing in it is read`

The slowest file inside the file limits takes about one second per 256 KiB to check, so 512 KiB keeps one pack under
about two seconds at start-up. A real `digimon.toml` is under 2 KB, so 256 Digimon fit both limits; at most 75 modded
Digimon can be alive at once anyway (Slots).

**The launch's budget**, over all packs together: at most **64 packs** load, and at most **4 MiB of TOML** is read
(about 2,000 typical Digimon). `pack.toml` files count as they are read, in folder order; each pack's content counts
in load order. A pack past either limit is refused, with one line, and so are the packs needing it:

- `p65: past the launch limit of 64 packs; not loaded`
- `big: past the launch budget of 4096 KiB of TOML in all packs; not loaded` (or `...; nothing in it is read` when
  even its `pack.toml` does not fit)

With every file at the slowest shape inside the limits, a whole 4 MiB launch measured about 16 seconds; real packs
take a small fraction of that. A pack whose `pack.toml` is refused is not read further, and neither is any pack
refused before its content is reached (dependencies, these limits).

**A file name that is not valid Unicode** (Windows allows a lone UTF-16 surrogate) refuses its own pack only:
`odd: a file name is not valid Unicode (bad\uD800.txt); nothing in it is read`. The fingerprint hashes it under the
same escaped name.

## Keys — built in Part 1

A key names one piece of content: **`<pack-id>:<type>/<name>`**, for example `capablemite.dw15:digimon/veemon`.

- The name is the content folder's name: lowercase `a-z`, `0-9` and `_`.
- Keys are the only way content refers to content. A key, once published in a version of a pack, is never reused for
  something else.
- **Stock content has keys too:** `stock:digimon/agumon`, `stock:move/fire_tower`, `stock:model/agum`,
  `stock:texture/agumon`, `stock:voice/agumon`. A pack refers to stock and modded content the same way. The port keeps
  no copy of the game's names: the keys are made from your own game, by these rules, and
  `content_check stock-keys --disc <your disc image>` lists every one.
  - A Digimon (ids 0-179) or a move (ids 0-121) is named by its name in the game, lowercased, with every character
    other than `a-z` and `0-9` turned into `_` (`H-Kabuterimon` is `h_kabuterimon`).
  - A name a lower id already has gets `_<id>`: Greymon 5 is `greymon`, and the second Greymon row, 129, is
    `greymon_129`. A row with no name is `_<id>` (`stock:digimon/_114`).
  - A model is named by its MMD file's base name, from the disc's file list (Agumon's is `AGUM.MMD`, so
    `stock:model/agum`).
  - A texture or a voice is named like the Digimon it belongs to: `stock:texture/agumon` is Agumon's row of ALLTIM
    (`loadDigimonTexture` reads row `id * 9`), and `stock:voice/agumon` is the voice the game gives Agumon.
- A few fields also take a stock id number where the game's own list has no keys yet: moves (0-121) and items (0-127).
  A Digimon is named only by key.
- **Every key must resolve**, to stock content or to an entry of a pack that loads. One that does not refuses the
  content folder holding it: `my.pack/digimon/x/digimon.toml:moves[1]: unknown key 'stock:move/nope'`. A refused
  folder's own key is then gone, so a folder naming it is refused too. Loops are fine: two Digimon may name each other.
  There are no item keys yet, so items are named by stock id.
- The port's own packs use ids that begin with `dw.`: `dw.roster` when the Expanded Roster becomes a pack, and
  `dw.glade`, `dw.factory` and `dw.market` when part 8 converts them.

## How the folder is read — built in Part 1

`content_check`, the game's loader and the game's fingerprint of the pack folder all read the same set of files:

- every **regular file** under `mods/packs/`, at any depth;
- a **symbolic link to a file** counts as that file;
- a **symbolic link to a folder is skipped**, with everything under it;
- empty folders do not exist as far as packs go;
- names are matched exactly, case included: `digimon.toml`, not `Digimon.toml`;
- on Windows, a **directory junction** (`mklink /J`) is not a symbolic link: it is read like a real folder, by
  `content_check` and the fingerprint alike.

Every file counts, not only content files. The fingerprint is a SHA-256 of all of them: sorted paths, sizes and bytes.
It decides which save-state slots you see, and it is what two netplay players' pack sets are compared by. So any
change anywhere in `mods/packs/`, even a text file, makes a new pack set. A file directly in `mods/packs/`, outside any
pack folder, is not a pack but still counts.

> **Proposal (not built): ignore operating-system clutter.** Windows writes `desktop.ini` and `Thumbs.db` into
> folders, and macOS writes `.DS_Store`. Each one changes the fingerprint even though no content changed: save-state
> slots move, and two players with the same packs could be told their packs differ. Ignoring these three names would
> need the same rule in the framework's folder hash (`folder_content_sha256` in
> `psxrecomp/runtime/src/mod_packages.cpp`) and in this walk at the same time, otherwise `content_check` and the game
> disagree on the pack set. It is not done yet.

## Versions — built in Part 1

- **The content system** has one version, **1.0** today. Minor versions only add things; a breaking change needs a new
  major version, and each major version ships a migration for older packs.
- A pack whose `content_system` is newer than the port's is refused, with this message:
  `needs content system 2.0, this port has 1.0`. A newer minor version (`1.1` on a 1.0 port) is refused the same way,
  because the pack may use fields this port does not know.
- **Every file carries its format version** in `format`. A file in a newer format than the port reads is refused with
  `format 2 needs a newer port (this port reads digimon format 1)`.
- Unknown fields are errors, not ignored. A typo is never silently dropped.

## Length limits — built in Part 1

Packs are downloaded files, so every piece of text is capped before anything else looks at it. A longer value is an
error naming the file and field (`longer than 128 bytes`), never a crash. Limits are in bytes of UTF-8.

| What | Limit |
|---|---|
| a key, including a `stock:` asset key | 128 |
| a file path inside a content folder | 260 |
| a content folder's name (the key's last part) | 48 |
| a pack `id`, `name`, an entry of `load_after` | 64 |
| `author`, a `version` range in `[[depends]]` | 128 |
| `version` / `content_system` | 32 / 16; at most 9 digits per part of `version` (and of a range), 4 per part of `content_system` |
| a Digimon's `name` | 19 in the game's encoding (the game's own limit; see Text) |

The files themselves have limits too. Each limit allows its number and refuses anything more. A file over a limit
gets one line naming it, and nothing in it is read:

| What | At most | Message when over |
|---|---|---|
| one `pack.toml` or content file such as `digimon.toml` | 256 KiB | `larger than 256 KiB` |
| levels: each `[` and `{` counts 1 plus the extra parts of the dotted key that opens it, and the current `[table]` header adds its parts (a `[[table]]` header one more) | 32 | `nested more than 32 levels deep` |
| parts of one dotted key (`a.b.c` is 3) | 32 | `a dotted key with more than 32 parts` |
| parts of one `[table]` header. A 32-part `[[table]]` is still refused, as 33 levels | 32 | `a table header with more than 32 parts` |
| entries in one list `[...]` or inline table `{...}` (an inline table's entries are its keys) | 256 | `a list or inline table with more than 256 entries` |
| entries at every depth inside one top-level value | 512 | `a top-level value holding more than 512 entries` |
| values in one file: those, plus every top-level key and table header | 4096 | `a file with more than 4096 values` |

These keep the game's start-up fast with any pack: the slowest file found inside them checks in about one second.
No real pack comes near them. Only the dots of keys count; a dot in a value such as `1.5` is not a key part.

## Load order — built in Part 1

Packs load in one fixed order: dependencies first, then `load_after` hints, then pack id. A missing required dependency,
or one outside its version range, refuses the pack that needs it, with both named:

- `b/pack.toml:depends[0]: needs pack 'a', which is not loaded`
- `b/pack.toml:depends[0]: needs 'a' >=2.0.0, found 1.4.2`

A range is comparisons joined by commas, all of which must hold: `>=`, `<=`, `>`, `<`, `=`, or a bare version for
exactly that one. A pack refused for any reason (a bad `pack.toml`, a shared id, its budget) counts as not loaded, so
the packs needing it are refused in turn. An optional dependency that is missing is skipped; one that is present must
match its range. A `load_after` loop is only a hint and gives way to pack id. A dependency loop refuses every pack in it
and every pack waiting on it: `p/pack.toml:depends: its dependencies loop: p, q`.

## Overrides — built in Part 1

A pack can change fields of any content it can name, stock included: a stock Digimon's stats, and later an item's price
or a map's shop. In `pack.toml`:

```toml
[override."stock:digimon/agumon"]
radius = 90
```

- Overrides apply in load order.
- A field is named as in the content's own file, and a sub-table's field by its table: `stats.hp = 900` or
  `[override."stock:digimon/agumon".raise]`. Each value is checked like the file's own, and a key in it must resolve.
  A file asset is looked up from the pack's folder.
- Not checked yet: the content an override leaves behind as a whole, such as 16 `moves` on a Digimon that keeps its
  finisher, or `stats.hp` on a Digimon with no `[stats]`.
- One bad field refuses that whole `[override."<key>"]` table; the pack's other overrides and content still load.
  So does a key that does not resolve, or one of a type that cannot be overridden yet (only `digimon` today).
- Two packs overriding the same field of the same content are both reported, every time, in one line that names them
  in load order: `two/pack.toml:override."stock:digimon/agumon".radius: set by one, two; two wins`. The later pack
  wins, and the mod report shows which one did. A conflict is not an error: `content_check` still exits 0.
- Removing stock content is not allowed. A pack can hide content from lists, such as taking a Digimon off the chart,
  but never delete what saves or scripts may refer to.

## Digimon: `digimon.toml` — built in Part 1

One folder per Digimon in the pack's `digimon/` folder. The folder's name is the Digimon's key name. The complete
example is at the end of this page.

The game stores a Digimon as rows in several tables. The table below maps each field to where the game keeps it. Decomp
paths are relative to the decompilation (`dw_decomp/`). When a field has no stock table behind it, the table says so
and names the part of the work that reads it.

| Field | Req. | Range | Where the game keeps it |
|---|---|---|---|
| `name` | yes | 1-19 bytes | `DigimonPara.name` (`char[20]`, `include/dw/params.h:20`). Written in ordinary UTF-8 and converted at load. A character the game's font cannot draw is an error naming it. |
| `level` | yes | `fresh`, `in_training`, `rookie`, `champion`, `ultimate` | `DigimonPara.level` (`params.h:26`), 1 to 5. |
| `type` | yes | `data`, `vaccine`, `virus` | `DigimonPara.type` (`params.h:25`), 1 to 3. Read from the stock rows: Botamon 1, Agumon 2, Betamon 3. |
| `special` | yes | 1-3 of `fire`, `battle`, `air`, `earth`, `ice`, `mech`, `filth` | `DigimonPara.special[3]` (`params.h:27`): fire 0, battle 1, air 2, earth 3, ice 4, mech 5, filth 6 (`tools/roster_cups.py:28`; Garurumon's first is 4, Ice). Unused places are 0xFF. The first is the main one: the move learned on evolving (`src/evl/evl.c:1418`), the enemy AI's pick (`src/btl/battle_main.c:3082`) and the element cups. The list fills places from the first, so the gaps some stock rows have (Agumon is fire, 0xFF, battle) cannot be written; damage reads all three either way (`src/btl/battle_main.c:1998`). |
| `radius` | yes | 1-32767 | `DigimonPara.radius` (`params.h:23`). |
| `height` | yes | 1-32767 | `DigimonPara.height` (`params.h:24`). |
| `weight` | yes | 1-99 | `RaiseData.defaultWeight` (`include/dw/partner.h:18`): the weight it is given on evolving. The game keeps weight in 1-99 (GAME.md §8.2). |
| `lifespan` | no | 1-32767 hours | Not a stock table. Part 4 reads it for eggs and starters: `PartnerPara.remainingLifetime` (`params.h:70`). Default 360. |
| `drop_item` | no | item key or stock item 0-127 | `DigimonPara.dropItem` (`params.h:28`). |
| `drop_chance` | no | 0-100 % | `DigimonPara.dropChance` (`params.h:29`). Default 0. |
| `stats` | no | `hp`, `mp` 1-9999; `off`, `def`, `speed`, `brains` 1-999 | Not a stock table. Part 4 reads it for eggs and starters. The caps are the game's (`EVL_clampBaseStats`, `src/evl/evl.c:1534-1554`). |
| `moves` | yes | 1-16 move keys or stock moves 0-121 | `DigimonPara.moves[16]` (`params.h:30`). Stock moves are `MOVE_DATA`'s 122 rows (`src/main/item.c:124`). |
| `finisher` | no | move key or stock finisher 58-112 (0x3A-0x70) | The last entry of the same `moves[16]` row. In every stock row that has a finisher, it is the last entry (92 rows, read from the game). `moves` plus the finisher can be 16 at most. |
| `model` | yes | `.mmd` file or `stock:model/<name>` | What `loadMMD` (0x800A1F68) reads. |
| `texture` | yes | `.tim` file or `stock:texture/<name>` | Its row of ALLTIM, as `loadDigimonTexture` (0x800A1D40) reads it. |
| `voice` | no | a file or `stock:voice/<name>` | Its voice. With none, it makes no sound. |
| `egg`, `starter` | no | true/false | Not a stock table. Part 4 reads them: it can hatch from an egg, or be a new game's partner. |
| `[raise]` | yes | see below | `RaiseData` (28 B, `partner.h:6-22`), what a partner needs day to day. |
| `[training_anims]` | yes | see below | The two training animation tables (`src/trn/trn_reward.c:55`, `src/trn2/trn2_off.c:41`). |
| `[evolution]` | no | see below | `EVOLUTION_PATHS` and `EVOLUTION_REQS` (`include/dw/evl.h:40-61`). |
| `[gains]` | no | `hp`, `mp` 0-9999; `off`, `def`, `speed`, `brains` 0-999 | `EvoStatsGains` (14 B, `evl.h:30-38`): what evolving into this Digimon adds. Default all 0. The port fills `targetDigimon` (`evl.h:37`) itself. |
| `[chart]` | no | `icon` (`.tim` file or `stock:texture/<name>`), `hidden` | Not a stock table. Part 2 reads it for the evolution chart. |

**`[raise]`** (all required except `item_take_distance`):

| Field | Range | `RaiseData` field |
|---|---|---|
| `hunger_hours` | 0-8 hours of the day, 0-23 | `hungerTimes` (`int8[8]`, `partner.h:7`). Unused places are -1. |
| `energy_cap`, `energy_threshold`, `energy_usage` | 0-255 | `energyCap`, `energyThreshold`, `energyUsage` (`partner.h:8-10`). |
| `poop_timer` | 0-32767 | `poopTimer` (`partner.h:11`). |
| `poop_size` | 0-255 | `poopSize` (`partner.h:13`). |
| `favorite_food` | item key or stock item 0-127 | `favoriteFood` (`partner.h:14`). |
| `sleep_cycle` | 0-7 | `sleepCycle` (`partner.h:15`), one of the 8 `SLEEP_PATTERN` rows (`src/main/partner_impl.c:184`). |
| `favored_region` | 0-255 | `favoredRegion` (`partner.h:16`), compared with each map's regions (`src/main/map.c:4188`). |
| `training_type` | 0-4 | `trainingType` (`partner.h:17`). It picks which stats train well (`src/trn/trn_reward.c:603`); 4 trains every stat a little worse. |
| `view_x`, `view_y`, `view_z` | -32768-32767 | `viewX`, `viewY`, `viewZ` (`partner.h:19-21`): where the model stands on the status screen (`src/main/game_menu.c:3989`). |
| `item_take_distance` | 1-127 | `ITEM_TAKE_DISTANCE` (`src/main/partner_impl.c:195`), how near it must be to take an item. Default 10. |

The row's `unk2` (`partner.h:12`) is not read by any decompiled function, so it is not a field. The port writes 0.

**`[training_anims]`** (all required). Each entry is two bytes in the game: an animation and the frame the hit lands
on. An animation id of `0x2E + n` (46 + n) plays the Digimon's move `n`.

| Field | Range | Where |
|---|---|---|
| `offense`, `offense_hit_frame` | 0-127, 1-127 | `TRN_TRAINING_ANIM_IDS` (`src/trn/trn_reward.c:55`, in `TRN_REL.BIN`). The animation starts at `src/trn/trn_off.c:118`, and the hit lands when a frame counter equals the hit frame (`:137`). |
| `mp`, `mp_hit_frame` | 0-127, 1-127 | `TRN2_TRAINING_ANIM_IDS` (`src/trn2/trn2_off.c:41`, in `TRN2_REL.BIN`), the same way (`:116`, `:130`). |

**`[evolution]`**:

| Field | Range | Where |
|---|---|---|
| `from` | 0-5 Digimon keys | `EvolutionPath.from` (`int8[5]`, `evl.h:41`). |
| `into` | 0-6 Digimon keys | `EvolutionPath.to` (`int8[6]`, `evl.h:42`). Loops are allowed, as in the game. |
| `[evolution.requirements]` | see below | `EvoRequirements` (28 B, `evl.h:45-61`), how the game scores this Digimon as a target (GAME.md §8.9). |

Every requirement is optional. A field left out is not checked (the game's -1).

| Field | Range | `EvoRequirements` field |
|---|---|---|
| `previous_form` | Digimon key | `digimon` (`evl.h:46`): one bonus point when the partner is this Digimon. |
| `hp`, `mp` | 0-9999 | `hp`, `mp` (`evl.h:47-48`). Write real HP and MP. The game stores them divided by 10. |
| `off`, `def`, `speed`, `brains` | 0-999 | `offense`, `defense`, `speed`, `brain` (`evl.h:49-52`). |
| `care_mistakes`, `care_mistakes_is_max` | 0-32767, true/false | `care` (`evl.h:53`), a minimum unless `care_mistakes_is_max` (flag 0x10, `evl.h:59`). |
| `weight` | 0-32767 | `weight` (`evl.h:54`), met within ±5. |
| `discipline` | 0-100 | `discipline` (`evl.h:55`). |
| `happiness` | -100-100 | `happiness` (`evl.h:56`). |
| `battles`, `battles_is_max` | 0-32767, true/false | `battles` (`evl.h:57`), a minimum unless `battles_is_max` (flag 0x01, `evl.h:59`). |
| `techs` | 0-32767 | `techs` (`evl.h:58`), moves learned. |

**A Rookie target reads its six stats differently.** For a Rookie, the game treats them as flags, and the partner's
highest stat must be one that is marked (GAME.md §8.9). So for a Rookie, write `1` on each stat that may be the
partner's highest, HP and MP included. The port writes these flags as they are and does not divide them by 10.

**Planned for Digimon:** the second move page and the chart's layout (part 2); signature finishers with their own
effect and name (part 3: then `finisher` can name a pack's own finisher); eggs and starters (part 4).

## Assets — built in Part 1

- References are typed by field: `model` is a model, `texture` a texture. Each is either a **file in the Digimon's own
  folder** (`model = "model.mmd"`, or a subfolder: `"anims/model.mmd"`) or a **stock asset key** (`stock:model/agum`).
  A stock key reuses the game's own file, so a pack can make a new Digimon without copying any game data.
- A file path stays inside the folder: forward slashes, no `..`, no drive letters or backslashes. The file must be in
  the folder, matched by exact name. The extension must match the field: `.mmd` for models, `.tim` for textures.
- The formats are the game's own: MMD models with their animations, TIM textures, EFE effects, the game's voice banks
  and, later, its map files.
- The loader will check the game's real limits: the model must fit the partner buffer and have at most 64 bones, and
  the evolution scene's scratch must hold it. *Not checked yet, by `content_check` or the loader.*
- **Planned (no part yet):** a tool or loader that accepts modern formats (glTF, PNG, WAV) and converts them once,
  never per frame. The files' meaning does not change: a `model` stays a model.

## Text — built in Part 1 (names); planned (per-language files)

- Text is written in ordinary UTF-8 and converted to the game's encoding at load. A character the game's font cannot
  draw is an error naming the file, the field and the character, never a garbled box. The US font has 79 glyphs
  (GAME.md §4.9, §11.3). *Built in Part 1.* These are all of them:
  - `A-Z`, `a-z`, `0-9`, the space and `. , ! ? : ; + - = \`: one byte each;
  - `'` and `"`, and the four button shapes `○ □ × △` (U+25CB, U+25A1, U+00D7, U+25B3): two bytes each.
- A name's limit counts these bytes: Digimon names are at most 19 (`longer than 19 bytes in the game's text`).
- Anything else is refused with its code point: `the game's font cannot draw 'é' (U+00E9)`. That includes the
  typographic apostrophe `’` (U+2019): write `'`.
- **Why two kinds.** The game stores a name as bytes and draws an ASCII byte through `convertAsciiToJis`, and a byte
  with its high bit set as the first of a Shift-JIS pair. Stock names are plain ASCII. The ASCII apostrophe and double
  quote convert to codes the font has no glyph for, so the port writes the glyph's own pair for them.
- **Planned (items and maps, parts 7-8):** names, descriptions and dialogue as keyed text in per-language files.
  `name` in `digimon.toml` stays the default language. One language is required and the others are optional. A future
  font pack extends what can be drawn, and the check follows the active font.

## Slots — built in Part 1 (Digimon); planned (items part 7, maps part 8)

The game numbers Digimon, items and maps with one byte. A modded Digimon is given a free number (a *slot*) only while
the game needs it: as the partner, on a map, in a battle, or named by a script or menu. Today the free values are
180-254, which is 75 at once. With at most a handful of Digimon alive at once, running out cannot happen in normal
play. If it ever does, it is a loud error, never a silent reuse. Slots are the port's business: a pack never names a
number, only keys.

## Saves — built in Part 1

- A save records content by key, never only by slot, together with the packs and versions it was made with. It sits
  beside the memory card. The card itself keeps a stock stand-in of the same level, so it always loads in an unmodded
  game.
- Loading a save whose pack is missing never corrupts it. You are told which pack and key are missing. A save whose
  partner came from a missing pack does not load, and the card is left untouched. What is safe to drop is decided per
  content type: an item may later become "unknown item", but a partner cannot.
- Save states and rewind carry all content state automatically. A save state made with a different pack set is refused
  with a message.
- **Save converters** are a general mechanism. The first is 1.5's (part 6). A pack version that renames keys ships a
  rename map, and old saves follow it.

## Pack variables — built in Part 1; used by content from parts 7-8

Every pack gets its own saved variables: whole numbers by name, kept in the save. No pack needs one of the game's few
free trigger flags. Part 1 builds and saves them. Item effects (part 7) and map scripts (part 8) are the first content
that can set and read them.

## Safety — built in Part 1

Packs are data only. The port never loads native code from a pack, so a downloaded pack cannot run code on your
machine. Everything content can do is done by the port's own reviewed C code.

## Netplay — built in Part 1 (the pack check); netplay itself is off

Both players must run the same pack set. The pack folder's fingerprint (above) is part of what the two games compare.
Netplay is not enabled in this build, so it has not been run with packs.

## The game interface and events — planned, parts 7-8

Everything content can *do* will go through one versioned interface in the port's C code: give and take items, change
the partner's stats, start a fight, warp, set and read pack variables, show text and choices, evolve, play music, and
read the clock, the weather and the partner. Content attaches to events declaratively in its files: entering a map,
talking to a character, a battle ending, an evolution, a day passing, an item used, a save. Item effects (part 7) and
the map script language (part 8) are its first users. Any later scripting language would sit on this same interface,
sandboxed.

## Items and maps — planned, parts 7 and 8

- **Items (part 7):** `items/<name>/item.toml` (name, description, price, colour, whether it can be dropped, what it
  does from a vocabulary of effects) and its icon. Item numbers 128-254 are slots.
- **Maps (part 8):** `maps/<name>/` with the built map files and `map.toml` (entrances and exits, music, characters,
  chests and shops by key, save rule). The glade, the factory and the Black Market become map packs.

## Tools — built in Part 1

- `content_check check <packs folder> [--disc <image.bin>]`: loads every pack with the game's own loader, and prints
  what it refuses and which overrides conflict; the mod report goes to the error stream. A pack that passes it loads
  in the game, once the game's plugin uses the loader.
- **The disc.** Stock keys are made from your own Digimon World (USA) disc image (the `.bin`; the port ships no game
  names). `--disc` names it; without it `content_check` uses `disc/Digimon World (USA).bin` when that file exists.
  With no disc at all, stock keys cannot be checked: `content_check` says `stock keys not checked: no disc` on the
  error stream and in the report, and takes any well-formed `stock:` key.
- `content_check schema <type>`: the JSON Schema for `pack` or `digimon`.
- `content_check new <folder> <pack-id>`: a template pack with one complete Digimon.
- `content_check stock-keys [--disc <image.bin>]`: prints every stock key, read from your disc: Digimon and moves
  with their ids, then models. It needs a disc.
- **The mod report** in the game lists every pack, its contents, overrides and conflicts, and what was refused and why.
  It is readable from the launcher's log and the debug harness.
- Hot reload while the game runs is not built. Nothing here rules it out: everything is rebuilt from files.

## The example pack

`content_check new <folder> example` writes exactly these two files.

`example/pack.toml`:

```toml
# A pack. Put this folder in <game folder>/mods/packs/.
# docs/CONTENT.md explains every field.
format = 1
id = "example"
name = "Example pack"
version = "1.0.0"
author = "Your name"
content_system = "1.0"
load_after = []

# A pack this one needs, with the versions it works with:
# [[depends]]
# id = "other.pack"
# version = ">=1.0.0, <2.0.0"
# optional = false
```

`example/digimon/example/digimon.toml`. It uses only stock assets by key, so it holds no game data. Its stats,
moves, finisher and drop are Agumon's, so the moves suit the Agumon model it borrows; the raise, training and gains
numbers are made up:

```toml
# One Digimon. The folder name is its key: example:digimon/example
# docs/CONTENT.md explains every field.
format = 1

name = "Examplemon"
level = "rookie"              # fresh, in_training, rookie, champion, ultimate
type = "vaccine"              # data, vaccine, virus
special = ["fire", "battle"]  # 1 to 3 of: fire, battle, air, earth, ice, mech, filth
radius = 80
height = 250
weight = 20
lifespan = 360                # hours
drop_item = 0                 # a stock item id or an item key
drop_chance = 50              # percent

# Stock move ids or move keys. With the finisher, 16 at most.
moves = [2, 0, 4, 5, 3]
finisher = 59

# Each is a file in this folder or a stock asset key.
model = "stock:model/agum"
texture = "stock:texture/agumon"
voice = "stock:voice/agumon"

egg = false
starter = false

[stats]
hp = 800
mp = 600
off = 80
def = 60
speed = 70
brains = 70

[raise]
hunger_hours = [7, 12, 18]
energy_cap = 30
energy_threshold = 15
energy_usage = 5
poop_timer = 24
poop_size = 6
favorite_food = 0             # a stock item id or an item key
sleep_cycle = 2               # 0 to 7
favored_region = 1
training_type = 0             # 0 to 4
view_x = 0                    # where the model stands on the status screen
view_y = 100
view_z = -400
item_take_distance = 10

[training_anims]
offense = 46
offense_hit_frame = 10
mp = 46
mp_hit_frame = 10

[evolution]
from = ["stock:digimon/koromon"]
into = ["stock:digimon/greymon"]

[evolution.requirements]      # leave a field out and it is not checked
previous_form = "stock:digimon/koromon"
care_mistakes = 3
care_mistakes_is_max = true
weight = 20
discipline = 50
battles = 0
techs = 10

[gains]
hp = 1000
mp = 1000
off = 100
def = 100
speed = 100
brains = 100

[chart]
hidden = false
```
