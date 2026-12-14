# Content packs

This is the contract for adding content to Digimon World Recompiled from plain folders: new Digimon now, and items, maps
and more later. It is written for modders. Its rules only ever grow: a pack that follows this page keeps working when
the port adds content types or fields.

The design behind it is `docs/superpowers/specs/2026-11-22-moddable-digimon-design.md` (section 13), and the port's side
of it is `docs/INTERNALS.md` §3.6.

**What is built.** Each section says either **Built in Part 1**, **built** for a later part's work, or **Planned, part
N** (the spec's order of work). Part 1, the foundation, is built: the game reads the packs folder at launch, and a pack
Digimon is given a slot, drawn, evolved into and out of, fought with and saved (the test pack below shows it end to
end). Part 2 is built too: the evolution chart's pages with every Digimon on them, hiding a Digimon from the chart and
the Evolution Guide (`[chart]`), per-save raised flags for pack Digimon (Saves), and the Tech screen's pages (Moves). Part 9 Phases A and B are built: a pack can add techniques that the partner
learns (in battle, from an item or from a map script), equips on the Tech screen's page 2 and fights with, and that map
characters and Battle Mode registrations fight with too (Moves). Part 8 Phase A has begun: a `maps/<name>/` folder is defined, checked and played (Maps), and the Hidden Glade is
the first one the port ships (the pack `dw.glade`); the Abandoned Factory (`dw.factory`) is the second and the Black Market (`dw.market`) the third (Phase B). Part 7 Phases A, B and C are built as well: a pack can add items that load, sit in the bag with their
name, icon and description, sell, save and are used, with effects; they are bought at the stock shops and the merit
shop and dropped by Digimon, and a pack can override items (Items). `content_check
check` runs the game's own pack loader, so today it checks:

- which folders are packs, and each pack's budget;
- every `pack.toml`, `digimon.toml`, `item.toml`, `map.toml` and `move.toml` against the schema below: fields, types, ranges and format versions;
- that no two packs share an id;
- dependencies and their versions, and the load order;
- that every key resolves, to stock content (read from your disc: see Tools) or to a loaded pack's;
- overrides, and two packs overriding the same field;
- each item's `[[effect]]` tables, and the rules an item's effects and `use` must keep together (Items);
- that the game's font can draw every name.

Model files are checked against the partner buffer and texture files against the ALLTIM row (see Assets). Not checked
yet: the evolution scene's scratch and a model file's bone cap.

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
4. Put the pack folder in **`<game folder>/mods/packs/`**. No manifest or package is needed. The game reads the folder
   when it starts, so restart it after a change.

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
| `[generated]` | no | Written by a converter, never by hand (Generated packs, below): `by` (the converter, `dw15_convert`), `converter_version`, and `source_sha256` and `target_sha256` (the two disc images it read). |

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

### Generated packs — built in Part 3

A converter can write a pack on your machine, from your own disc. The first is the launcher's **"1.5 Digimon (built
from your disc)"** (Roster group; its own package, `dw.dw15digimon`). Ticked, it builds Digimon World 1.5's 42 new
Digimon at Play, from your disc and the 1.5 patch the app ships, into **`mods/generated/dw15/`** as pack `dw15`. The
game loads it beside `mods/packs/` and every other mod. Nothing from either game ships with the app.

- **When it is built.** At Play, before the game fingerprints its mods, and only when the folder is missing or stale:
  its `[generated]` table names another converter version or other images, or a file differs from what
  `generated.sha256` lists (a changed byte, a missing file, a stray file). The whole folder is then rebuilt. A build
  that fails leaves the folder as it was and the launch is refused with the reason.
- **To edit it, copy it into `mods/packs/` under another id:** change `id` in `pack.toml`, change every `dw15:` key
  in the Digimon files (`from`, `into`, `previous_form`) to the new id, and delete the `[generated]` table and
  `generated.sha256`. A `dw15:` key left in the copy names the generated pack: with the toggle off that folder is
  refused (the key does not resolve), with it on the copy evolves into the generated Digimon. The generated folder is
  output: an edit there is undone at the next Play. The copy's keys are its own (`<id>:digimon/<name>`), so saves keyed
  to `dw15` still need the toggle.
- **The duplicate-id rule applies.** A pack in `mods/packs/` with the id `dw15` is refused together with the generated
  one, and the mod report names both folders (`mine` and `generated/dw15`).
- **Unticked,** the folder is neither loaded nor fingerprinted, and nothing is deleted: save-state slots and the
  netplay pack check are as they were before it was ticked.
- **Digimon World 1.5 itself is retired** (Part 6 Phase B): there is no game edition to exclude, and a player whose
  `state.toml` still enables the old 1.5's feature `dw15` gets the toggle turned on once, with `mods/dw15-retired.txt`
  (`docs/INTERNALS.md` 4.4).
- **Eggs:** 1.5's four new eggs (Chicomon, Leafmon, Pabumon, Jyarimon) get an `[egg]` table with the shape 1.5 draws
  them as, and their own egg texture and box icon (`egg_texture.tim`, `egg_icon.tim`), cut from 1.5's TAMA.TIM
  (`converter_version` 6).
- **The guide:** 1.5's Renamon (its 240, `renamon_240`) gets `guide = true`, so with the toggle on he is the guide in
  Jijimon's house (`converter_version` 7).
- **Starters:** 1.5's four (Veemon, Wormmon, Renamon, Guilmon) get a `[starter]` table naming the move 1.5 starts them
  with (`converter_version` 4).
- **Keys** are the 1.5 name, lowercased, with everything but `a-z` and `0-9` removed. Two converted Digimon with the
  same name: the higher 1.5 id gets `_<id>`.
- **Signature finishers and sleep:** each Digimon 1.5 gives a finisher of its own (1.5's effect remap) gets a
  `[finisher]` table: its effect file, its name, its numbers (a stock key when 1.5's row is that stock row) and
  `two_hit`, with the stock finisher it held before as `stand_in`. The Digimon whose bedtime animation 1.5 swaps get
  `sleep_anim`.
- **Voices:** the 18 Digimon whose voices are a stock Digimon's pair get that stock key; the other 24 get a `[voice]`
  table with their own battle and field chunks, copied whole from 1.5's banks (`converter_version` 3; an older pack
  is rebuilt by itself).
- **Your Digimon World 1.5 saves come along.** With the toggle on, each save on `saves/dw15/card1.mcd` and
  `card2.mcd` (beside a card file you chose: its `dw15/` folder) is converted at start-up into a free slot of
  `saves/card1.mcd` and `card2.mcd` (the same number), with
  the same partner (as its `dw15:` Digimon), stats, items, story and raised Digimon. It happens once per save; your
  1.5 cards are never changed, and each stock card is backed up the first time (`card<n>.mcd.bak`). What changed or could not
  come along is listed, by card, slot and field, in `saves/dw15/conversion-report.txt`: 1.5's new techniques are
  forgotten (the stock game has no such moves), Glimpup Gems come back as a pack item (item 127 is another item in the
  stock game; see "The Glimpup Gem" under Items), and 1.5 never
  saved which of its other new Digimon you raised. A converted save needs the toggle to load, like any save made
  with a pack. The pack's `ids.toml` (`converter_version` 9) is what the conversion reads.

## Keys — built in Part 1

A key names one piece of content: **`<pack-id>:<type>/<name>`**, for example `capablemite.dw15:digimon/veemon`.

- The name is the content folder's name: lowercase `a-z`, `0-9` and `_`.
- Keys are the only way content refers to content. A key, once published in a version of a pack, is never reused for
  something else.
- **Stock content has keys too:** `stock:digimon/agumon`, `stock:move/fire_tower`, `stock:model/agum`,
  `stock:texture/agumon`, `stock:voice/agumon`. A pack refers to stock and modded content the same way. The full stock
  key list is in the appendix, made by these rules from the USA disc's names.
  - A Digimon (ids 0-179), a move (ids 0-121) or an item (ids 0-127) is named by its name in the game, lowercased,
    with every character other than `a-z` and `0-9` turned into `_` (`H-Kabuterimon` is `h_kabuterimon`).
  - A name a lower id already has gets `_<id>`: Greymon 5 is `greymon`, and the second Greymon row, 129, is
    `greymon_129`. A row with no name is `_<id>` (`stock:digimon/_114`).
  - A screen is named by its MAP file's name, upper case as on the disc, and by the row when several rows use the file
    (`stock:map/MAYO03`, `stock:map/YAKA25.65`; Maps).
  - A model is named by its MMD file's base name, from the disc's file list (Agumon's is `AGUM.MMD`, so
    `stock:model/agum`).
  - A texture or a voice is named like the Digimon it belongs to: `stock:texture/agumon` is Agumon's row of ALLTIM
    (`loadDigimonTexture` reads row `id * 9`), and `stock:voice/agumon` is the voice the game gives Agumon.
- A few fields also take a stock id number instead of a key: moves (0-121) and items (0-127).
  A Digimon is named only by key.
- **Every key must resolve**, to stock content or to an entry of a pack that loads. One that does not refuses the
  content folder holding it: `my.pack/digimon/x/digimon.toml:moves[1]: unknown key 'stock:move/nope'`. A refused
  folder's own key is then gone, so a folder naming it is refused too. Loops are fine: two Digimon may name each other.
  A stock item (ids 0-127) is named like a move, by its name in `ITEM_PARA`: `stock:item/sm_recovery`.
- The port's own packs use ids that begin with `dw.`: `dw.roster` when the Expanded Roster becomes a pack, and
  `dw.glade` (the Hidden Glade, a map folder since Part 8), `dw.factory` (the Abandoned Factory, a map folder since
  Part 8 Phase B, keys `dw.factory:map/afac1`..`afac4`) and `dw.market` (the Black Market, a map folder since Part 8
  Phase B, keys `dw.market:map/bmhd1`..`bmhd4` and `dw.market:map/bmbr1`), and `dw.moves` (the port's own moves since
  Part 9 Phase C, keys `dw.moves:move/<name>` and `dw.moves:item/<name>_disk`; it loads only beside a map mod, Moves,
  "The port's own moves").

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
| a Digimon's or an item's `name` | 19 in the game's encoding (the game's own limit; see Text) |
| an item's `description` | 47 in the game's encoding (the 48th byte is the end mark) |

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

A pack can change fields of any content it can name, stock included: a stock Digimon's stats, an item's price, and later
a map's shop. In `pack.toml`:

```toml
[override."stock:digimon/agumon"]
radius = 90
```

- Overrides apply in load order.
- A field is named as in the content's own file, and a sub-table's field by its table: `stats.hp = 900` or
  `[override."stock:digimon/agumon".raise]`. Each value is checked like the file's own, and a key in it must resolve.
  A file asset is looked up from the pack's folder.
- `content_check` checks each field alone. The game checks the row an override leaves behind when it writes it: 16
  `moves` on a Digimon that keeps its finisher, or a `finisher` on one with 16 moves, refuses that Digimon's whole
  override, and the mod report says why.
- In the game today, overrides of stock Digimon write `name`, `radius`, `height`, `type`, `level`, `special`,
  `drop_item`, `drop_chance`, `moves`, `finisher`, `weight`, `raise`, `gains`, `training_anims` and
  `evolution.requirements`; `evolution.from` and `evolution.into` add evolution candidates (see `[evolution]`). The mod
  report lists any other field it was given as not applied yet: a stock Digimon keeps its own `model`, `texture` and
  `voice` (its loads take the stock path untouched), and `stats`, `lifespan`, `egg` and `starter` come with later
  parts. `chart.icon` and `chart.hidden` are read by the chart's layout (see `[chart]`). An override of a pack's own
  Digimon applies when that Digimon is given a slot (Slots, below). Overrides of stock items write `name`,
  `description`, `price`, `merit_price`, `use` (which may only narrow the stock gate), `droppable` and `sort`, and the
  mod report lists `icon` and `[[effect]]` as not applied; an override of a pack item applies when the item takes a
  slot (Items, "Overrides of items").
- One bad field refuses that whole `[override."<key>"]` table; the pack's other overrides and content still load.
  So does a key that does not resolve, or one of a type that cannot be overridden yet (only `digimon` and `item` can be).
- Two packs overriding the same field of the same content are both reported, every time, in one line that names them
  in load order: `two/pack.toml:override."stock:digimon/agumon".radius: set by one, two; two wins`. The later pack
  wins, and the mod report shows which one did. A conflict is not an error: `content_check` still exits 0.
- Removing stock content is not allowed: a pack never deletes what saves or scripts may refer to. Hiding content from
  lists is allowed: `chart.hidden = true` takes a Digimon, stock included, off the evolution chart (see `[chart]`).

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
| `lifespan` | no | 1-32767 hours | Not a stock table: `PartnerPara.remainingLifetime` (`params.h:70`) when it starts a new game as a starter (and, with Part 4's eggs, when it hatches). Omitted: what the game gives, 360, or more with a longer-life mod. |
| `drop_item` | no | item key or stock item 0-127 | `DigimonPara.dropItem` (`params.h:28`). A pack item key binds when the row is filled (Items: Drops). |
| `drop_chance` | no | 0-100 % | `DigimonPara.dropChance` (`params.h:29`). Default 0. |
| `stats` | no | `hp`, `mp` 1-9999; `off`, `def`, `speed`, `brains` 1-999 | Not a stock table: its base stats when it starts a new game as a starter (written once the intro is over: the intro script sets the stock starting stats for any partner, GAME.md §3.2), and, with Part 4's eggs, when it hatches. Omitted: what the game gives. The caps are the game's (`EVL_clampBaseStats`, `src/evl/evl.c:1534-1554`). |
| `moves` | yes | 1-16 move keys or stock moves 0-121 | `DigimonPara.moves[16]` (`params.h:30`). Stock moves are `MOVE_DATA`'s 122 rows (`src/main/item.c:124`). A pack move's key (`<pack>:move/<name>`) leaves its entry empty (0xFF) outside fights and is lent a stock number in a fight; this Digimon can then learn it and plays its own animation for that slot (Moves). |
| `finisher` | no | move key or stock finisher 58-112 (0x3A-0x70), or a `[finisher]` table | The last entry of the same `moves[16]` row. In every stock row that has a finisher, it is the last entry (92 rows, read from the game). `moves` plus the finisher can be 16 at most. A `[finisher]` table (below) gives it a finisher of its own, and the row holds its `stand_in`. |
| `model` | yes | `.mmd` file of at most 100,352 B (0x18800), or `stock:model/<name>` | What `loadMMD` (0x800A1F68) and the evolution scene's `loadMMDAsync` read. A file must fit the partner buffer, or the folder is refused. A file draws with its `skeleton`; a stock model lends its own skeleton and the battle screens' rows (Assets, below). |
| `skeleton` | no | 1-34 `[object, parent]` pairs | Only beside a model file (a stock model lends its own: writing one there is an error). `DIGIMON_SKELETONS[type]`, one `{s8 object, s8 parent}` per bone (`include/dw/model.h:10-13`), read by `initializeDigimonObject` (`src/main/model.c:2800`) when the Digimon becomes the partner or appears on a map; the bone count goes to `DigimonPara.boneCount` (`params.h:22`). Each object is -1 (no mesh) or one of the model's TMD objects, each parent -1 (the root) or an earlier bone. 34 bones at most: the partner's `PARTNER_POSITION_DATA` slots. A model file without one is served but not drawn, and `content_check` and the mod report warn. |
| `effect_type` | no | `stock:digimon/<name>`, or a stock id 0-176 | The stock Digimon whose effect tables its moves use: what `getOriginalType` (0x800D9A3C, `src/main/effect_common.c:320`) answers for it, stock's answer for that Digimon. A move hits only when that type is on the move's effect list (GAME.md §11.2). Omitted: its model lender's; a model file has none, so its moves animate but never hit, and `content_check` warns. Must be a stock Digimon: the effect tables are on the disc. |
| `sleep_anim` | no | 0-255, an entry of its model's animation table | The animation it plays going to bed, in place of 11: `partnerTickSleep` starts 11 in its sub-state 2 (`src/main/partner.c:303-308`, the call at 0x800DDB30). It must be a one-shot animation (below). Default: 11, as stock. |
| `texture` | yes | `.tim` file that is one ALLTIM row, or `stock:texture/<name>` | Its row of ALLTIM, as `loadDigimonTexture` (0x800A1D40) reads it: 9 sectors. A file must be a 4-bit TIM with a 16-colour CLUT of 1-16 rows and an image of at most 256 x 128 pixels (64 x 128 in VRAM halfwords), 18,432 B at most, as every stock row is; anything else refuses the folder. |
| `voice` | no | `stock:voice/<name>`, or a `[voice]` table | Its voice: a stock key gives it that Digimon's battle voice (`VBALL_SOUND`) and, as a partner, its field voice (VLALL, which the game picks per species for types 1-65 and gives every other species chunk 15, GAME.md §11.1). A `[voice]` table (below) gives it voices of its own. With none, it gets battle chunk 0 and field chunk 15, what the game gives a type it has no voice for (whether those are silent is not checked). A bare file (`voice = "x.vhb"`) is accepted but not applied, and `content_check` and the mod report say so. |
| `guide` | no | true/false | It stands in Jijimon's house as the evolution guide, in Botamon's place (the small house and the grown house's back room), when the `dw.house` feature is on (it is by default). The first Digimon by key with `guide = true` wins; with none, Botamon is the guide. The guide's menu gives advice worked out for your partner by the game's own evolution rules, every Digimon from every pack included, or Botamon's own tips. The 1.5 converter marks 1.5's Renamon. Only a pack's own Digimon can be the guide for now (an override setting `guide = true` on a stock Digimon is not used). Its model must load in the small house beside Jijimon, Tokomon and Biyomon: 1.5's Renamon, beside them, leaves 52,464 B of heap free there, and a rebirth in that room also loads the new baby and the egg. The same feature puts Biyomon in the house, who offers Birdramon's flights and Whamon's trips once they have joined the city. |
| `starter` | no | true/false, or a `[starter]` table | A new game can start with it, beside Agumon and Gabumon. When any pack declares a starter, Jijimon's last question opens a list once it is answered: Agumon, Gabumon, then the pack starters by key, the cursor on the Digimon his questions chose; Up and Down move, X picks. With none, the new game is stock. Only a pack's own Digimon can be a starter for now (an override making a stock Digimon one is not listed). `[starter] move = <move key or stock move id>` is the move it starts with, learned and equipped in its slot; it must be one of its `moves`. `true`: its first move. |
| `egg` | no | true/false, or an `[egg]` table | A rebirth can hatch it, beside the four stock eggs: after a natural death the egg box lists it after them, and out of lives it can come up by chance. `[egg] shape = 0-3` is the stock egg it is drawn as (0 Botamon's, 1 Punimon's, 2 Poyomon's, 3 Yuramon's); `true`: 0. Its rebirth stats are its `stats` (before the natural-death inheritance), else Botamon's (90/110/10/11/9/10, as 1.5 gives its new babies); its lifetime its `lifespan`, else what a rebirth gives. `[egg] texture = "<file>.tim"`: its 3D egg's look while it hatches, a 4-bit TIM with one 16-colour CLUT row and a 96 x 80 pixel image, put over the egg art all four shapes share (TAMA.TIM's u 0-95, v 0-79) and used as its shape's palette; each shape samples its own part of that art (shape 0 v 48-79, shape 1 v 0-63, shape 2 u 64-87, shape 3 u 32-87). `[egg] icon = "<file>.tim"`: its egg box icon, a 4-bit TIM with one 16-colour CLUT row and a 32 x 32 pixel image (stock's icons leave two columns empty a side). In both, a palette entry of 0x0000 is transparent (whatever its index, as
everywhere on the PlayStation); use 0x8000 for opaque black. Both are files in its folder (no stock key), checked at load: anything else refuses the folder with the reason. Omitted: its shape's stock art, palette and icon. |
| `[raise]` | yes | see below | `RaiseData` (28 B, `partner.h:6-22`), what a partner needs day to day. |
| `[training_anims]` | yes | see below | The two training animation tables (`src/trn/trn_reward.c:55`, `src/trn2/trn2_off.c:41`). |
| `[evolution]` | no | see below | `EVOLUTION_PATHS` and `EVOLUTION_REQS` (`include/dw/evl.h:40-61`). |
| `[gains]` | no | `hp`, `mp` 0-9999; `off`, `def`, `speed`, `brains` 0-999 | `EvoStatsGains` (14 B, `evl.h:30-38`): what evolving into this Digimon adds. Default all 0. The port fills `targetDigimon` (`evl.h:37`) itself. |
| `[chart]` | no | `icon` (`.tim` file or `stock:texture/<name>`), `hidden` | Not a stock table. The evolution chart (see below). |

**`[chart]`** (built in Part 2). Page 1 of the evolution chart is the stock chart. The pages after it hold the
Expanded Roster's species (with the roster on), Panjyamon, Gigadramon and MetalEtemon once the save has raised them
(with it off), and WereGarurumon (62) the same way once it has a level (its stock row is an empty stub, so only an
override gives it one), then pack Digimon in load order, in the level bands page 1 has (Baby, In-Training, Rookie, Champion, Ultimate). Each
band starts a new column; a column holds 9 Rookies or 8 of any other level (8 in the first column, above the page
button), and a page holds 9 columns. `hidden = true` takes a Digimon off the chart, and a hidden stock Digimon leaves
its page-1 box empty; it still exists for everything else. The Evolution Guide (F2) honours it too: a hidden Digimon
is never listed there, not as one of the partner's evolution targets, not as a "from" requirement (shown as `?`), and
not as the "Now:" pick (shown as `none`); a hidden partner gets "Not available: this Digimon is hidden." The game's
own choosers are not changed: a hidden Digimon can still be what the partner evolves into.

A raised Digimon's box shows its icon (an unraised one is an empty box, as in the stock game). Where the icon comes
from, first match wins:

1. `icon = "<file>.tim"`: the file, relative to the Digimon's folder (an override's, to the overriding pack's
   folder). It must be a **chart icon**: a TIM, 4-bit with a CLUT, the CLUT one row of 16 colours (colour 0 is
   transparent, as everywhere on the PlayStation), the image 16 x 16 pixels (4 x 16 halfwords in the TIM header), 192
   bytes in all; bytes past the image are ignored. Anything else is refused at load with the reason ("its image is not
   16 x 16 pixels", "its CLUT is not one row of 16 colours", ...), so the pack does not load.
2. `icon = "stock:texture/<name>"`: the stock chart icon of stock Digimon 1-61. Any other name,
   `stock:texture/weregarurumon` included, gets the placeholder and a warning in the mod report (where the icon is
   set), never a refusal.
3. A stock Digimon's own stock chart icon (1-61).
4. Art from your disc: the 16 x 16 colour portrait the cup bracket draws (`STDTIM.BIN`, 1-112) or, for the Expanded
   Roster's Machinedramon, the versus screen's (`16TAISEN.TIM`). The port cuts it from your own disc the first time the
   chart draws such an icon and keeps it in `chart-icons-<hash>.bin` beside memory card 1 (your saves' folder), keyed
   by a hash of those files; a session that never draws one writes nothing. Nothing from the disc ships with the game
   or a pack.
5. The placeholder: a framed tile with up to two initials of the Digimon's name (its first two words, else its first
   two letters) in a small font of the port's own, the tile's colour taken from the whole name. Meteormon gets it, as
   does any pack Digimon without an `icon`.

The selected box's icon blinks as a stock one does, whatever its source: a stock icon shows its second frame, any
other icon hops up one pixel inside its box.

`content_check` prints, for each Digimon, its page and column (with the roster off), its icon's source ("the file
...", "the stock icon of ...", "art from your disc", "the placeholder"; art only with your disc) and where its raised
flag is kept; the game's mod report prints the same for its own roster setting. Placement needs your disc: it reads
the stock chart and levels from it. In the game the pages after the first are reached as in Digimon World 1.5: Down
past the last Baby box onto the "GO TO / PAGE n" button, then X (Left and Right on the button also turn back and
forward). A Digimon's detail box lists its evolutions by key, the ones packs add included and hidden Digimon left out,
and pages with the same button when there are more than 5 "from" or 6 "into". The detail box draws each Digimon's icon
from the same source as its box.

**Raised, and stock 62-65.** Only a raised Digimon shows its icon and opens its detail box, on every page, as on the
stock chart. A pack Digimon's raised flag belongs to the save: the save's content record keeps it by key (Saves,
below), and a new game starts with none. Stock 62-65 have no page-1 box, so where they go depends on the Expanded
Roster:

- **Roster off:** Panjyamon, Gigadramon and MetalEtemon (63-65; the Black Market sells two of them) are placed on the
  pages after the first only once this save has raised them, and their flag is kept by key in the content record (the
  stock game kept none: their stock flags are Jijimon's announcements). WereGarurumon (62) is placed once raised too,
  and only when an override gives it a level; its flag is its stock one, on the card.
- **Roster on:** 62 (with a level) and 63-65 are placed on the pages after the first raised or not, as the roster's
  species are (an unraised one is an empty box); 63-65 use the roster's own flags. A flag the record keeps for them is
  carried from save to save while the roster is on and seen again when it is off; one raised with the roster on is
  the roster's and is not seen with it off.

So with no packs, the roster off and none of 62-65 raised, the chart is the stock one page.

**`[raise]`** (all required except `item_take_distance`):

| Field | Range | `RaiseData` field |
|---|---|---|
| `hunger_hours` | 0-8 hours of the day, 0-23 | `hungerTimes` (`int8[8]`, `partner.h:7`). Unused places are -1. |
| `energy_cap`, `energy_threshold`, `energy_usage` | 0-255 | `energyCap`, `energyThreshold`, `energyUsage` (`partner.h:8-10`). |
| `poop_timer` | 0-32767 | `poopTimer` (`partner.h:11`). |
| `poop_size` | 0-255 | `poopSize` (`partner.h:13`). |
| `favorite_food` | stock item 0-127 | `favoriteFood` (`partner.h:14`). A pack item key loads but is not applied. |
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
| `from` | 0-32 Digimon keys | The Digimon that can evolve into this one. The stock table has `EvolutionPath.from` (`int8[5]`, `evl.h:41`); a pack's list is read by the port and has no such limit. |
| `into` | 0-32 Digimon keys | The Digimon this one can evolve into. The stock table has `EvolutionPath.to` (`int8[6]`, `evl.h:42`); a pack's list has no such limit. Loops are allowed, as in the game. |
| `[evolution.requirements]` | see below | `EvoRequirements` (28 B, `evl.h:45-61`), how the game scores this Digimon as a target (GAME.md §8.9). |

The game no longer chooses evolutions with its own code: the content system's native choosers do, with the stock
rules and quirks, over ids up to 254 (the stock code held ids in an int8, so nothing past 127 could be chosen).

**How a pack's evolutions are chosen.** When a Digimon reaches an evolution hour, its candidates are its stock targets
first, in the game's order, then the pack candidates in key order: every Digimon whose `from` names it, and its own
`into`. Each Digimon is a candidate once. Every candidate is scored by the game's own rules, a pack Digimon by its
`[evolution.requirements]`, and the winner is picked as the game picks. A pack Digimon that wins is given a slot at
that moment (Slots, below). Up to 32 pack candidates are considered for one Digimon, the first 32 in key order; the
mod report says when a Digimon has more. Things to know:

- **A Fresh Digimon is never scored.** The four stock Freshes keep the game's fixed rule (Botamon into Koromon and
  so on): naming a stock Fresh in a pack Digimon's `from` has no effect, and neither does an override's `into` on a
  stock Fresh (the Evolution Guide lists neither). A pack Fresh evolves into its first candidate: its own `into`
  first, in the order listed, then every other Digimon whose `from` names it, in key order (Digimon World 1.5's rule:
  the first entry of its path). Another pack's `from` cannot take over a Fresh that has an `into`. A pack target is
  given a slot at that moment. A pack Fresh with no candidate does not evolve.
- **A tie keeps the earlier candidate.** The In-Training chooser takes the highest score, so a pack candidate must
  score more than every stock target. The Rookie and Champion choosers compare the mean of the stats each qualifying
  candidate asks for, as the game does.
- **A pack Digimon is "already raised"** for the raised rule (GAME.md §8.9) once this save has raised it. The
  card keeps raised flags by number, and a slot's number is not the same in the next session, so the content record
  keeps a pack Digimon's by key (Saves, below).
- **An override of a stock Digimon** (`[override."stock:digimon/koromon".evolution]`): `requirements` fields change
  that Digimon's row as a target; `from` and `into` add candidates and the stock paths stay.

Every requirement is optional. A field left out is the game's -1. For most fields that means "not checked", with two
exceptions the game's rules make: a weight of -1 is met only within 5 of -1, so write `weight` for any Digimon that
should be reachable; and for a Rookie target a stat left out is never the "marked" highest stat (below).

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

**`[finisher]`** (built in Part 3). A finisher of its own, with its own effect, name and numbers, in place of a stock
finisher id. `finisher = <key or id>` still names a stock finisher.

| Field | Req. | Range | What it is |
|---|---|---|---|
| `effect` | yes | `.efe` file, 52 B to 20,480 B (0x5000) | The effect its finisher plays: one `EFEDAT.EFE` entry's bytes (`EfeFileHeader`, `include/dw/efe.h:155-169`, then its script). The effect id at +0x30 is rewritten when the file is served, so any value there works. The game trusts the rest of the header, so it must fit the file: its TMD ends at most 0x34 B before the file's end, and its scripts, UV animations and sub-effect list lie in the bytes after the header (GAME.md §15.7). |
| `name` | yes | 1-16 bytes | The name the battle shout and the Tech screen show (`MOVE_NAMES`). UTF-8 the game's font draws, at most 16 bytes in the game's text: `'` and `"` take two bytes each (Text). |
| `numbers` | yes | stock finisher key or id 58-112, or a table | The 16-byte `Move` row it fights with (`include/dw/move.h`): a stock finisher's row, or its own (`[finisher.numbers]`, below). |
| `two_hit` | no | true/false | Digimon World 1.5's "second hit": twice the damage of the one hit. Default false. |
| `stand_in` | no | stock finisher key or id 58-112 | The stock finisher its move list holds outside fights (below). |

`[finisher.numbers]`, every field required except `multiplier`:

| Field | Range | `Move` field |
|---|---|---|
| `distance` | 0-2147483647 | `distance` (int32, +0): the squared reach. |
| `power` | 0-9999 | `power` (+4). Damage is capped at 9999. |
| `mp` | 0-255 | +6: the MP cost / 3. The Tech screen does not show it. |
| `iframes`, `range`, `special`, `status`, `accuracy`, `status_chance`, `flags` | 0-255 | +7 to +13, as a stock row holds them. |
| `multiplier` | 0-255 | +15: Digimon World 1.5's damage multiplier (0 and 1 are x1; its triple finisher is 3). Default 0. |

- **In a fight.** Each fight (a field battle, each tournament round, a versus match) lends every fighter with a
  `[finisher]` a finisher id of its own for that fight: the lowest of 58-111 (0x3A-0x6F) that no fighter's move list
  holds. That id's row, name and effect are the Digimon's own until the fight ends, when every finisher row is put back
  as the game has it. There is no cap on how many pack finishers exist; a fight has four fighters at most. The Tech
  screen shows the finisher's own name and numbers.
- **The stand_in.** Outside fights its move list holds a stock finisher in its place, the one evolution and the game's
  move checks see. It is `stand_in` when given, else `numbers` when that is a key, else the finisher of `effect_type`'s
  stock Digimon (with a `stock:model/` key and no `effect_type`, the model lender's). An override of a stock Digimon
  defaults to that Digimon's own finisher. With none of these the Digimon is refused, naming `finisher.stand_in`.
  Without a disc `content_check` cannot read the stock move lists, so it leaves the stand_in unknown and does not
  refuse it.
- **`two_hit` and `multiplier`** apply only to this finisher, cast by this Digimon: `two_hit` doubles each hit's damage
  and wins over `multiplier`; otherwise `multiplier` multiplies it (0 and 1 leave it as it is). The damage stays within
  1-9999. Digimon World 1.5 lets a non-zero byte 15 win instead, which differs only when both are set, and no converted
  Digimon sets both. With a `numbers` key the row is that stock finisher's, and byte 15 is 0 in every stock row.
- **The effect** is the file, whatever finisher id it is lent. Its script lists the species it hits for, and a move
  hits only when the Digimon's `effect_type` is on one of those lists (GAME.md §11.2): give it an effect that lists
  it. A file outside 52 B-20,480 B, or whose header points past it, refuses the Digimon; if one slips through (the
  file changed after the check), the stock effect of the lent id plays instead (by the code; not yet tested in the
  game). An `[override."<key>".finisher]` replaces the whole table, and its effect is read from the overriding pack's
  folder.

**`sleep_anim`** (built in Part 3). The partner plays this entry of its model's animation table when it goes to bed,
and bedtime waits for it to end, so it must be a one-shot animation. `content_check --disc` and the game's loader
refuse, naming `sleep_anim`, an entry past the table, an empty one, one that loops forever (an idle or a walk) and a
table that cannot be read. If one still gets through (a model file changed after the check), the game plays stock 11
instead. The other moments that play 11 on the partner stay stock: the end of an evolution, rebirth and a liked meal.
An override of a stock Digimon's `sleep_anim` is checked against its own model.

```toml
# A pack Digimon's own finisher and bedtime (values made up; the rest of digimon.toml as in the example below).
sleep_anim = 12                       # a one-shot entry of its model's table

[finisher]
effect = "finisher.efe"               # one EFEDAT.EFE entry, beside digimon.toml
name = "Prism Howl"
two_hit = false
stand_in = "stock:move/pepper_breath" # outside fights its move list holds this stock finisher

[finisher.numbers]
distance = 250000
power = 450
mp = 30
iframes = 1
range = 2
special = 0
status = 0
accuracy = 100
status_chance = 0
flags = 0
multiplier = 0
```

**Known limits of `[finisher]`:**
- A savestate made mid-fight and loaded in a session without the finisher's pack keeps the lent row: that stock
  finisher shows the pack's name and numbers until the game restarts.
- A soft reset or a quit mid-fight leaves the lent row until the next fight, and until then the Tech screen may show
  the stand_in's name and numbers.

**`[voice]`** (built in Part 3). A Digimon's own voices, one file per sound bank, each in the game's own format: a
chunk of the voice banks (u32 vhOffset, u32 vbOffset, a `pBAV` VAB header, then the samples). The game plays
program 0 of it, the note an animation's sound instruction names.
- **`battle`**: one chunk of `VBALL.VHB`, what the game loads for its battle cries: as an enemy, in a cup, in Versus,
  and for the partner in the field too. At most 14,336 B (7 sectors), with a body of at most 10,240 B (0x2800, one
  battle bank's sound memory).
- **`field`**: one chunk of `VLALL.VHB`, the partner's field voice. At most 30,720 B (15 sectors), with a body of at
  most 30,720 B (0x7800, the field bank's sound memory).
- Each is optional: a missing one gets what a Digimon with no voice gets (battle chunk 0, field chunk 15). The header must be at most 4,096 B (0x1000, the
  game's header buffer) and hold at least one program, and the samples must end inside the file. Anything else refuses
  the Digimon, naming `voice.battle` or `voice.field`. If a file still fails when it is needed (it changed after the
  check), that bank gets the same no-voice chunk instead, and the mod log says why. An `[override."<key>".voice]` replaces the whole table,
  and its files are read from the overriding pack's folder.

```toml
# A pack Digimon's own voices, beside digimon.toml.
[voice]
battle = "voice_battle.vhb"
field = "voice_field.vhb"
```

**Built for Digimon in Part 4:** eggs and starters (`egg`, `starter` above).

## Assets — built in Part 1

- References are typed by field: `model` is a model, `texture` a texture. Each is either a **file in the Digimon's own
  folder** (`model = "model.mmd"`, or a subfolder: `"anims/model.mmd"`) or a **stock asset key** (`stock:model/agum`).
  A stock key reuses the game's own file, so a pack can make a new Digimon without copying any game data.
- A file path stays inside the folder: forward slashes, no `..`, no drive letters or backslashes. The file must be in
  the folder, matched by exact name. The extension must match the field: `.mmd` for models, `.tim` for textures.
- The formats are the game's own: MMD models with their animations, TIM textures, EFE effects, the game's voice banks
  and, later, its map files.
- `content_check` and the game's loader check the files against the game's limits: a `model` file must fit the
  partner buffer (8 B to 100,352 B), and a `texture` file must be one ALLTIM row (the `texture` row of the field table). One
  that does not refuses the folder: `my.pack/digimon/x/digimon.toml:texture: 'texture.tim' is not one ALLTIM row: its
  CLUT is not 16 colours by 1 to 16 rows`. A `skeleton` beside a model file is checked
  against it: 1 to 34 bones, each object one of the file's TMD objects, each parent an earlier bone. *Not checked yet:*
  the evolution scene's scratch (GAME.md).
- **How the game gets them (Part 1).** Nothing is copied when a Digimon is given a slot. When the game reads its model
  or texture, the read is answered from the pack's file, or from the game's own file a stock key names, read from the
  player's disc. A stock Digimon's reads are never touched.
- **Moves and a borrowed model.** An equipped move plays the model's animation `0x2E +` that move's slot in `moves`, and the
  finisher's too. With a `stock:model/` key, list the moves in the lender's own order, so each slot plays the lender's
  animation for it: the template and the test pack use Agumon's list, finisher last.
  A model's animation table ends at its own Digimon's move list (Agumon's has 8 moves, so its table stops at slot 7;
  GAME.md §11.2), so a slot past the lender's list has no animation of its own: the game would read past the table
  there. So a Digimon can use only as many moves as its model has animations for (a stock model: as many as the
  lender has; a stock Digimon's override of `moves`: as many as its own model has). The port drops the moves past
  that, keeps the finisher last, and says so: a `warning:` line in the mod report for a stock Digimon, a `WARNING`
  in the log when a pack Digimon is given a slot. `content_check --disc` warns the same way when you check the pack;
  without a disc it cannot read the models and does not check it.
- **What a stock model lends.** `stock:model/<name>` lends the model of the lowest stock id that uses that file, and with
  it that Digimon's skeleton, its battle-banner name and cup bracket icon (the bracket rows), its versus portrait with
  the Expanded Roster on, and the type its moves' effects play as (`getOriginalType`; `effect_type` replaces it). The
  banner cannot spell a pack name: the game draws katakana there and counts half the letters of the name (GAME.md
  §15.5).
- **A model file of its own draws** (Part 3) with its `skeleton`, and its moves hit through `effect_type`; the example
  under "A Digimon with a model of its own" below has both. Without a `skeleton` it is served but not drawn (no
  bones), and without an `effect_type` its moves animate but never hit; `content_check` and the mod report warn about
  each. Its battle-banner name is empty and its cup bracket icon is icon 1: it has no lender for those rows.
- **A file another pack sets by override** (`[override."<key>"] model = "m.mmd"`) is read from that pack's folder, its
  path from the pack's root, and checked there like the Digimon's own files.
- **If a file cannot be read** when the game asks for it (removed, or changed so it no longer fits), the game is given
  a stock Digimon's instead (the model key's lender, else the texture key's Digimon, else Agumon), and the plan log says
  so as an ERROR. A file is read once a session: an edit takes effect at the next launch.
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
- **Built in parts 7-8, in one language:** an item's `name` and `description` are fields of its `item.toml` (Items),
  and a map's dialogue is its script's `say` and `text` lines (Map scripts), each with its own limits there.
- **Planned (no part yet):** keyed text in per-language files, these fields staying the default language. One language
  is required and the others are optional. A future font pack extends what can be drawn, and the check follows the
  active font.

## Slots — built in Part 1 (Digimon), Part 7 Phases A and C (items) and Part 8 Phase A (map rows)

The game numbers Digimon, items and maps with one byte. A modded Digimon is given a free number (a *slot*) only while
the game needs it: as the partner, on a map, in a battle, or named by a script or menu. Today the free values are
180-254, which is 75 at once. With at most a handful of Digimon alive at once, running out cannot happen in normal
play. If it ever does, it is a loud error, never a silent reuse. Slots are the port's business: a pack never names a
number, only keys.

*Built in Part 7 Phase A (items):* a pack item takes a value of its own table, 128-254 (0xFF means none), 127 at once.
- **When a slot is given.** When the game needs the number: `content item give` in a test build, and a save that puts
  a pack item back in the bag, and, since Phase C, a shop list that sells it, the merit shop's list and a Digimon
  row whose `drop_item` names it (Items: Shops, Drops).
- **What it holds.** The item's row in the four item tables: `ITEM_PARA` (name, price, merit price, sort, use gate,
  droppable), its description text, its icon cell and its use handler. Every value 128-254 has a row even when nothing
  is bound; an unbound one is an empty item that no menu offers to use.
- **When it is given back.** At the next map load after nothing names it any more. Named means: in the bag (its
  `size` slots), in the tamer's hand, lying on the field, in a chest, as a Digimon row's `drop_item`, or in an open shop or Item Keeper list. Dropping
  it from the bag, selling it or losing it frees it at the next map load. It is never freed in the middle of a scene.
- **All 127 taken.** The 128th item is refused with an ERROR line, said once a launch for each item however often it is
  asked for again (`content.slot.exhausted` counts every refusal); no row is overwritten.

*Built in Part 1 (Digimon):*
- **When a slot is given.** Today: when a pack Digimon wins an evolution decision. Maps, scripts and menus that name
  pack Digimon come with parts 7-8.
- **What it holds.** Every per-species row the game reads for that number: the `DIGIMON_DATA` row, the skeleton,
  model name, battle-banner name, bracket icon, versus portrait and effect type (from the stock Digimon a
  `stock:model/` key names; for a model file, its own `skeleton` and `effect_type` fields), the voice (from a
  `stock:voice/` key), raise data, evolution requirements and paths,
  gains, the item-take distance and the training animations. Its model and texture are read when the game loads them
  (Assets). Its evolution chart box is the layout's (`[chart]`), whether bound or not. Not yet: a voice file of its
  own (part 3).
- **When it is given back.** At the next map load after nothing names it any more: not the partner, not a Digimon on
  the map or in a battle, not a script's loaded model or stored species (Sukamon's memory of what it was, a tournament
  entry), not a pending evolution. So a Digimon is never taken away in the
  middle of a scene.
- **Save states and rewind** carry the slots with everything else: load an older state and the slots are as they were
  then.

## Saves — built in Part 1

- **The card holds stock Digimon only.** When you save with a pack Digimon as partner (or in a Battle Mode
  registration, or remembered by Sukamon or a tournament entry), the memory card gets a stock stand-in of the same
  level instead: the stock partner whose move list shares the most moves with it (never Numemon, Sukamon, Nanimon or
  Devimon). Its equipped moves are moved onto the stand-in's own list. So the card always loads in an unmodded game,
  which then plays on with the stand-in.
- **The content record** sits beside the card: `card1.mcd` gets `card1.content.toml` in the same folder (card 2:
  `card2.content.toml`). For each save slot it names the packs and versions the save was made with, the key of every
  pack Digimon the card holds a stand-in for, and the pack variables. A save is matched to its entry by slot and by the
  checksum the game writes into the save, so copying the card and the record together keeps them together. The port
  writes it; do not edit it. A save with no pack Digimon, no variables, no pack items and nothing raised or learned
  that the card cannot hold (below) needs no record, and none is written. Raising Panjyamon, Gigadramon or MetalEtemon with the
  Expanded Roster off is such a thing, so that save writes a record even with no packs.
- **Loading.** Each key is given a slot again (it may be another number than before; a pack never sees numbers) and
  takes its stand-in's place. The partner keeps its stats, moves and lifetime.
- **A missing pack.** If the partner's pack is not installed (or no longer has that Digimon), or it is but the partner
  cannot be given its rows (another pack's override makes them invalid, say more than 16 moves), the save does not load:
  the game shows its "load failed" box, you are back at the card choice, a message names the pack and the key, and
  the memory card and the record are not changed. Install the pack and the save loads as before. What is safe to drop
  is decided per content type: a Battle Mode registration, Sukamon's memory or a tournament entry from a missing pack
  keeps its stand-in and the save loads; a pack item stays in the record (below); a partner cannot.
- **Removing a pack for good.** The saves that need it stay on the card, unloadable while the pack is gone; nothing
  deletes or changes them. To keep playing such a save without the pack, load it in the unmodded game, which plays
  the stand-in; save it there and it becomes an ordinary stock save.
- **If the record does not match** (the card was saved by another program since, or the game was closed between the
  card write and the record write), the save loads as the card holds it, with its stand-ins, and the log says so. No
  key is ever bound from a record entry that does not match. Each slot keeps its three previous entries too, so after
  up to three card writes in a row that never land, the save the card still holds finds its keys.
- **Battle Mode registrations** of a pack Digimon are the pack Digimon again in Versus mode: when it reads your card,
  each one's key gets a slot (its pack must be installed; otherwise the stand-in fights). In the main game they stay
  their stand-ins, and their keys stay in the record, carried to every later save while the registration is
  unchanged. Pack moves a registration was made with are kept too (Moves, "Battle Mode"). Its fighter-list portrait is the one of the stock Digimon whose model it borrows, with the Expanded
  Roster on or off.
- **The record's backup.** Once each record write has landed, the port copies it to `card1.content.toml.bak`. If the
  record cannot be read (a damaged disk, say) and its backup can, the port moves the bad file aside to
  `card1.content.toml.unreadable` (never overwriting it), puts the backup back and tells you. When the record reads but
  has no entry for the save you load, the port also looks in the backup, without changing it.
- **A record the port cannot read, with no readable backup** (damaged, or edited by hand into something it does not
  accept) is never written over. Continue on that card is refused with a message until you move the file away (then
  the card loads as it holds itself, with its stand-ins). A save made meanwhile writes its own keys to
  `card1.content.toml.slot<N>.toml` (one already there for another save is moved aside first, never overwritten);
  after moving the bad record away, rename that file to `card1.content.toml` to load that save with its pack Digimon.
  Keep the `.bak`, `.unreadable` and `.slot<N>.toml` files with the card.
- **A pack the port cannot read.** A file in a pack that cannot be opened, or a folder that cannot be listed (another
  program holding it, say), refuses that pack only: the mod report names it and the other packs load.
- **Raised Digimon the card cannot hold** (a pack Digimon this save has raised, and with the Expanded Roster off
  stock 63-65: `[chart]`) are kept by key: `raised = ["<pack> <name> <name>...", "stock <name>..."]`, one string per
  pack, for `<pack>:digimon/<name>`. A record holding one is `format = 3` or later (a record with neither `raised` nor
  `moves_learned` stays `format = 2`, so older ports still read it). A new game starts with none. Loaded without that
  pack, or with a version of it that no longer has that Digimon, the save loads, the key stays in the record and the
  next save carries it, so it comes back with the pack (or the Digimon).
- **Moves learned past the stock grid** (the Tech screen's page 2 and up, see Moves below) do not fit on the card,
  which holds the stock techniques' bits only, so the record keeps them by key: `moves_learned = ["<pack> <name>
  <name>..."]`, one string per pack, for `<pack>:move/<name>`. A record holding one is `format = 4` (older ports read
  only records without it). Loaded without that pack, or with a version of it that no longer has that move, the save
  loads, the move stays in the record and the next save carries it, so it comes back with the pack (or the move).
- **Pack items.** The card holds stock items only: a bag stack of a pack item is written to the card as an empty
  slot, and the record keeps it by key, `items = ["<bag slot> <key> <count>"]`, for example `"2 dw.test:item/gem 3"`
  (slot 0-29, count 1-99, at most 128 lines a save; a record holding one is `format = 5`, and older ports read only
  records without it). A card played in an unmodded game simply has no pack items in it. Loading, each line goes back
  into the bag: onto the stack of that item if the bag has one (99 at most), else into the same slot if it is free,
  else into the first free one. A line that cannot go in does not stop the load: a pack that is not installed, a full bag, or the
  part of a stack past 99 stays in the record, the log says so, and the next save carries it, so it comes back with
  the pack or when there is room. A line kept for want of room (a full bag, a stack at 99) also shows "Pack items kept
  for now: they come back next load" on screen for 10 seconds ("Record restored from backup; some pack items kept" when
  the record was restored from its backup in the same load); a line kept for a missing pack shows nothing.
  If a save would pass 128 lines, the oldest carried lines are dropped, with an ERROR line
  (`content.save.items_over_limit`). A pack item that no pack binds at the moment of the save is lost with an ERROR line (`content.save.item_unbound`); that does not happen in normal play. If the record cannot be read, the
  save's side file (above) takes the item lines the game was holding for it, read from the record's backup or from
  the other card's record; when neither can be read the log says how many lines are not in it and to keep the old
  record, and `content.save.items_lost` counts them.
- **A save made on a pack screen** writes a stock screen to the card and keeps the screen's key and position in the
  record, `map = "<key> - <x> <z> <facing>"`; a record holding one is `format = 6` (Maps, "Saves").
- **Set pack flags** are kept by name, `flags = ["<pack> <name> ..."]`; a record holding one is `format = 7` (Map
  scripts, "Pack flags and variables").
- **Equipped pack moves** are empty slots on the card and kept by key, `moves_equipped = ["<slot 0-2> <pack> <name>"]`,
  at most one line a slot; a record holding one is `format = 8`, which older ports refuse (Moves, "Saves").
- **Pack moves of Battle Mode registrations** are kept by key, `registration_moves = ["<reg 0-39> <slot 0-2> <stamp>
  <pack> <name>"]`, the stamp being 8 hex digits that prove the registration is still the one the move was made with; a
  record holding one is `format = 9`, which older ports refuse (Moves, "Battle Mode"). The record caps are
  `CONTENT_RECORD_MAX_BYTES` 57 MiB and `CONTENT_RECORD_FILE_ITEMS` 45,056, which hold the worst card the tests build
  (58,729,447 B, with every kind of line at its limit).
- Save states and rewind carry all content state automatically. Save-state slots belong to one pack set: add, remove
  or change a pack (any file in it, models included) and the slots you saved before are not offered; put the same
  packs back and they load again. Because the content system is always on, the same goes for the mods you tick: each
  selection of mods and packs has its own slots. Memory cards are not affected.
- **Save converters** are a general mechanism. The first is 1.5's (part 6). A pack version that renames keys ships a
  rename map, and old saves follow it.

## Moves — built in Part 9 Phases A, B and C

A pack can add techniques: `moves/<name>/move.toml`, key `<pack>:move/<name>`, format 1. A pack move is learned and
equipped on the Tech screen's page 2 and up, and fights in field battles and tournaments with a stock technique's
number lent to it for the fight. There are three ways to learn one in play (Ways to learn, below): winning a field
battle against a fighter that cast it, a `teach` item effect, and a map script's `teach`. A map character can fight with
pack moves (`moves` in a `[[character]]`, Maps), and a Battle Mode registration keeps the pack moves it was made with
(Saves, below). A debug build also teaches one with `content move teach` (Testing, below).

| Field | Required | Values | What it is |
|---|---|---|---|
| `name` | yes | 1-16 bytes in the game's font | The name a fight, the Tech screen and the learned box show (see Text). |
| `element` | yes | `fire` `battle` `air` `earth` `ice` `mech` `filth` | The damage's type factor, the Tech grid row, and the learning rule's element match. |
| `animation` | yes | `stock:move/<name>`, a regular stock move (ids 0-57) but not Counter | Each stock-model Digimon plays its own animation for that stock move. A Digimon can learn the move only if its list holds that move (or lists this move itself, below). |
| `effect` | no | `stock:move/<name>` (a regular stock move), or an `.efe` file in the folder | The effect it plays. Omitted: the `animation` move's own. A file follows the `[finisher]` effect rules (52 B to 20,480 B, a header that fits). |
| `[numbers]` | yes | `distance`, `power`, `mp`, `iframes`, `range` (1-3), `status`, `accuracy`, `status_chance`, `flags` | The move's row, as `[finisher.numbers]` (Digimon) without `multiplier`; the element is `element`. Range 4 is the buffs' range, which a pack move does not take: a pack move is an ordinary attack. |
| `learn` | no | three whole numbers 0-100 | Its chances of being learned from an enemy's cast, by which of the partner's three specials matches `element`. Default `[0, 0, 0]`: not learnable in battle (Ways to learn, below). |
| `learners` | no | Digimon keys | Narrows who can learn it to these Digimon, of those the rule allows. Default: everyone the rule allows. |

**Who can learn it.** A Digimon (stock or pack) can learn and equip a move when either its own `moves` list names the
move by key in a slot its model has animations for (it plays its own slot's animation for it), or its move list holds the
move's `animation` move and the effect type it fights with is on one of the species lists of the move's effect
(`getOriginalType`'s answer: `effect_type`, else the model lender's; a stock Digimon's own). A move that plays like Spit
Fire with Winter Blast's effect, for instance, is learnable by exactly the Spit Fire holders that Winter Blast's effect
reaches (Agumon among them). `content_check check` with your disc lists each move's learners, and warns "no Digimon can
learn it" when there are none; without a disc it says they are unknown. An effect file's own species lists count as
the effect's (`content_check` reads them as it reads the disc's). The game asks the same rule of the partner as it is
now (its live move list, and for a stock Digimon the effect type the game's own table gives, a preloaded mod's change
included, such as the Expanded Roster's 114) on the Tech screen, in battle learning, for a `teach`, in Battle Mode and
at a load; `content_check` reads the disc's table. A fight does not ask it again: an equip lasts only while the
partner stays the species it was equipped on, and the lend checks only that the move has its own slot, or that its
`animation` move is in the partner's live move list (In a fight, below).

**In a Digimon's `moves`.** A Digimon can list a pack move by key. Its slot holds nothing (0xFF) outside fights, and
still counts against its model's animations (see Moves and a borrowed model). One listed past them is dropped with the
other moves there (`content_check --disc` names it), so it has no slot of its own: the Digimon can learn it only by the
rule's second branch, and then plays its `animation` move's animation for it. A pack move cannot be a `finisher` or a
starter's move. Pack moves cannot be overridden yet (`[override."<key>"]` of a move is refused, stock moves included).

**Ways to learn.** A pack move is learned in one of three ways, and is never learned by a Digimon the learner rule
(above) rules out. A learned move stays learned (the record keeps it, Saves).
- **In battle.** After a field battle you win, the game's own learning step (the one that teaches stock techniques)
  also considers each pack move an enemy cast in that fight (the game's list of the enemies' techniques) that the
  partner has not learned, in the order they were cast; a pack move two enemy species cast is considered once. A move
  is a candidate when the partner can learn it and its `element` is one of the
  partner's three specials; `learn[j]` for the first special that matches is its chance, rolled exactly as a stock
  technique's is (`learn[j]` beats a roll of 0 to 99, so 100 always passes the roll and 0 never does). Stock techniques the
  fighters cast roll as they always did, in the same pass; if several candidates succeed one of them is picked, as in
  the stock game, and the box shows `<name> learned!`. The `dw.vanilla.gameplay` mod's learning setting changes
  the roll's limit (to 50, or 1) for pack moves as it does for stock ones: with limit 1, a move with `learn` above 0
  in its column always becomes a candidate (one of the candidates is learned). A fight you lose or flee, a tournament round and a Battle Mode match teach nothing. A move an enemy
  cast that this session no longer has (a save state taken with another pack set) is skipped without a line, and never
  stands for a stock technique.
- **From an item.** A `teach` effect (Items, "Teach"): field only, refused with the stock head-shake (the item kept)
  when the partner knows the move or cannot learn it.
- **From a map script.** `teach <move key>` (Map scripts): the same teach, with no refusal: nothing happens when the
  partner cannot learn the move or knows it. `if knows <move key>` / `if not knows <move key>` test it. A
  `stock:move/...` key is accepted in either statement and is inert (it teaches nothing, and `knows` is false for it),
  as stock techniques have no learned bit beyond the card's own; the `teach` item effect refuses a `stock:` key when
  the item loads.

The tech count the Evolution Guide and the evolution rules use (`techs`) counts the pack moves the partner has learned
in this session, one each, on top of the stock count (capped as the game caps it at 127). A save loaded without the
pack counts only what the card holds.

**The Tech screen.**
- **Page 1 is the stock grid:** the 58 stock techniques at their stock places (`stock:move/<name>`, ids 0-57, the
  Appendix), equipped and learned as in the stock game. With no pack move there is one page and no page label: the
  screen is the stock one. The Hidden Glade, the Abandoned Factory and the Black Market each load the port's own
  moves (below), so with any of them ticked the label and page 2 are there, even with no pack installed.
- **Pack moves start at index 64** of the move list, in key order. Indices 58-63 (0x3A-0x3F) hold no move, and the
  card's learned-move bits 0-63 are the stock techniques', so every pack move is saved by key (Saves).
- **Pages 2 and up** appear once a pack move loads (dw.moves' twelve make page 2), laid out as Digimon World 1.5's
  second page: the same 8x7 grid,
  each move on the row of its element, filling that row left to right in key order, eight to a row, the rest on the
  next page. A "PAGE n" label under "Techs" turns them: Left from the first column selects it, X turns the page, Right
  goes back to the grid.
- **A cell** shows its element's icon once learned, and the stock grey box while the partner cannot learn it by the
  rule. X on a learned one the partner can learn equips it into the first free slot; X on an equipped one unequips it.
  The three slots are one budget across all pages: page 1 skips a slot a pack move holds. The Techset line shows its
  name and numbers, and the TECH DATA panel its numbers, as for a stock move. An equipped pack move counts as a
  damaging move for the check that keeps the screen from closing with none.
- **An equip lasts** while the partner stays the species it was equipped on and the slot stays empty in the game's own
  data. Whatever writes that slot (an evolution, a rebirth, an item's `evolve`, a script) ends it, as it would replace
  a stock move there; the move stays learned.

**In a fight.** At the start of every field battle and tournament round, each pack move the partner has equipped is
lent a stock technique number (one of 0-57 that no fighter has equipped and that is not a buff, Counter or one of the
paired ids), with the move's numbers and name in that number's row and its animation and effect behind it. The fight
reads it as any stock move: damage, status, the enemy's AI, and the partner's Attack and Moderate commands, which rank
it by its power and cost. Every lent row is put back when the fight ends (a win, a loss, a flight, each round's end),
so a lent number never shows anywhere else. A tournament also lends before each round's intro, so a partner whose
equipped moves are all pack moves starts its intro as with stock ones.
- **What the lend cannot do** leaves that slot empty for the fight, with an `ERROR` line in the log and the counter
  `content.move.lend_failed`, never a crash: an effect that cannot be read, an `animation` move the partner's list
  no longer holds, a move list with no slot to lend (all 16 entries in use and equipped), or no free number.
- **Who is lent.** The partner's equipped pack moves; each map character's `moves` that are pack moves (Characters and
  fights, Maps); and in Battle Mode each fighter's registration's pack moves (Saves, below). Each fighter gets its own
  lend, in the fight's fighter order, from one pool of 16 lends (4 fighters of 4 slots); a 17th fails like any failed
  lend. Fighters of one species with the same move share one number. An enemy that fights with a pack move plays its
  own slot's animation, so two fighters of one species can each cast their own pack move; an enemy picks among its
  listed moves by their weights (Characters and fights). A tournament's opponents and the stock maps' characters fight
  with stock moves only.
- **Save states** made mid-fight carry the lend. One loaded in a session with other packs plays the fight on as saved,
  and its end puts the rows back.

**Battle Mode.** A registration made with pack moves equipped keeps them. The card still holds a stock Digimon with its
slots empty where a pack move stood (below), and the record keeps the moves by key:
`registration_moves = ["<reg 0-39> <slot 0-2> <stamp> <pack> <name>"]`, one line per registration slot, where `<reg>`
is the registration's place on the card, `<stamp>` is 8 lowercase hex digits (the FNV-1a of the registration's first
0x20 bytes as written to the card, the fill included) and the rest is the move's key. A line counts only while that
registration still hashes to its stamp, so a slot re-registered as another Digimon drops it. A record holding one
is `format = 9`, which older ports refuse; the format is written only when a line exists, and a bad line (a
registration outside 0-39, a slot outside 0-2, a stamp that is not exactly 8 hex digits, the same slot twice, a key
that is not a move, more than 120 lines) refuses the record whole. In Versus mode (the card read with the pack
installed) each fighter's pack moves are lent for the match, and, as a stock move's, the pack slot is a command in the
Your Call menu when the fighter's brains give the full 7-command menu (500 and up). Without the pack the registration fights with the stock move the card holds in that slot: a registration made with only pack
moves holds the partner's first learned stock move there (the fill, below), so the match starts and plays with no input
waiting. A registration whose pack Digimon is not bound fights as its stand-in, with the stand-in's moves, and its lines
are carried unused. With the Expanded Roster on the stamp is of the card's own bytes (the roster's stand-in), so a
roster registration's line stays valid.

**Saves.** On the card an equipped pack move's slot is empty (0xFF), so the card loads anywhere; the record keeps it,
`moves_equipped = ["<slot 0-2> <pack> <name>"]` (Saves, above). A card is never left with no move: when the card's three
slots would all be empty because pack moves hold them, the lowest slot holding a pack move gets the partner's first
move in its list that is learned, a stock technique and has power (else its first learned one). A load with the pack
puts the record's move back over it, so the loadout comes back as saved; the unmodded game, or a load without the
pack, fights with that stock move.
- **Loaded without the pack,** or with a version that no longer has the move, the save loads, the slot stays as the
  card holds it, and the next save keeps the line while the slot is still empty (or still holds that stock move) and
  the partner is still that species. Equip something there, or evolve, and the line is dropped, as an equip is.
- **Loaded with a partner that cannot learn it** (another pack's override changed its list, say), the line is dropped
  and the move stays learned.

**Testing** (debug builds with `DW_TEST_HOOKS`, DEVELOPING.md). `content move teach <key>` teaches the partner a pack
move: queued like `content slot bind` and run at the next VBlank, its line in `content slot log` is
`move teach <key> -> <index>` or `refused` (no such pack move). `content moves equipped` (every build) prints
`equipped <a> <b> <c>`: the list index of the pack move each slot holds at rest, 0 for none.
`tools/verify_moves.py` plays them in the game; its docstring lists every mode.

### The port's own moves — built in Part 9 Phase C

`dw.moves` is the port's own pack: 12 moves and a Tech Disk for each (`tools/gen_moves.py` writes it). It ships inside
a hidden launcher package that the Hidden Glade, the Abandoned Factory and the Black Market each require, so it loads
while any of them is ticked and not otherwise. Each move plays one stock move's animation with another's effect; its
`distance`, `range`, `iframes`, `flags`, `accuracy`, `status` and `status_chance` are the effect's stock row, so the
effect travels and lands as designed, and its power and MP are its own. Each can be learned by at least 6 Digimon a
player can raise, by the rule above (none has a `learners` list). Filth has none yet.

| Move | Key | Element | Animation / effect | Power / MP | Disk | How to get it |
|---|---|---|---|---|---|---|
| Ember Volley | `ember_volley` | fire | `spit_fire` / `magma_bomb` | 200 / 34 | Ember Disk | the shelf, 3,000 bits |
| Sunflare Lance | `sunflare_lance` | fire | `red_inferno` / `prominence_beam` | 420 / 66 | Flare Disk | the shelf, 6,000 bits |
| Rapid Jab | `rapid_jab` | battle | `dynamite_kick` / `sonic_jab` | 150 / 22 | Rapid Disk | the shelf, 3,000 bits |
| Meteor Fist | `meteor_fist` | battle | `buster_dive` / `megaton_punch` | 480 / 78 | Meteor Disk | MetalEtemon's haul (Black Market) |
| Static Tempest | `static_tempest` | air | `static_elect` / `megalo_spark` | 450 / 72 | Static Disk | Machinedramon's haul (Abandoned Factory) |
| Gale Spiral | `gale_spiral` | air | `wind_cutter` / `spinning_shot` | 210 / 36 | Gale Disk | the shelf, 3,000 bits |
| Thorn Barrage | `thorn_barrage` | earth | `poison_powder` / `danger_sting` | 170 / 28 | Thorn Disk | the shelf, 3,000 bits |
| Bramble Snare | `bramble_snare` | earth | `charm_perfume` / `green_trap` | 400 / 70 | Bramble Disk | the Hidden Glade boss's haul |
| Frost Burst | `frost_burst` | ice | `giga_freeze` / `winter_blast` | 150 / 42 | Frost Disk | the shelf, 3,000 bits |
| Glacier Lance | `glacier_lance` | ice | `ice_statue` / `giga_freeze` | 380 / 60 | Glacier Disk | the shelf, 6,000 bits |
| Arc Cannon | `arc_cannon` | mech | `megaton_punch` / `all_range_beam` | 540 / 108 | Arc Disk | the shelf, 9,000 bits; the Abandoned Factory's machines in battle (`learn` 16, 13, 0) |
| Pulse Driver | `pulse_driver` | mech | `metal_sprinter` / `pulse_laser` | 400 / 62 | Pulse Disk | the shelf, 9,000 bits; the Abandoned Factory's machines in battle (`learn` 40, 30, 22) |

- **The shelf.** Both talkers in the Black Market's back room open a menu with `Tech Disks` (Services, below): nine
  disks at their `item.toml` prices. A disk is a `teach` item: a partner that cannot learn its move, or knows it, gets
  the head shake and keeps it, and a shelf disk sells back for half its price.
- **The hauls.** Each hard fight's one-time haul pays its disk as one more kind. A save that took the haul before the
  disk was in it gets the disk at its next arrival on the boss's screen (the map pack's flag `boss_disk`); the Black
  Market's also at the back room's. All twelve disks are droppable: a haul disk sells like any rare item. The three
  haul disks cannot be bought or got again, and the Item Keeper does not take them (it refuses every pack item); like
  any bag item one can be lost in a defeat, so use it soon or keep it knowingly.
- **The factory.** Guardromon, Megadramon and Machinedramon fight with Arc Cannon, Mamemon with Pulse Driver (their
  `[[character]] moves`), so a partner that can learn them may learn them from a win there (In battle, above), by its
  first special that is mech: Pulse Driver's `learn` is 40, 30, 22, but Arc Cannon's third is 0, so a Digimon whose
  only mech special is its third never learns Arc Cannon in battle. The other ten have `learn = [0, 0, 0]`: they are
  learned only from their disks.

**For modders.** Do not name `dw.moves` keys in your own pack. They resolve only while a map mod is ticked (or
`mods/state.toml` turns `dw.moves/moves` on), and a folder naming one is refused otherwise (Keys: every key must
resolve). To use one of these moves, copy its folder (`moves/<name>/move.toml`, and the disk's
`items/<name>_disk/`) into your pack under your own key, and point the disk's `teach` effect (`move = ...`) at your
copy's key. They hold stock keys and no game data: seven of a move's nine numbers are the effect's stock row, as
above, and power and MP are the port's own.

## Pack variables — built in Part 1; used by content from parts 7-8

Every pack gets its own saved variables: whole numbers by name, kept in the save. No pack needs one of the game's few
free trigger flags. Part 1 builds and saves them. An item's `set_var` effect sets or adds to them (Part 7 Phase B,
Items); map scripts set, add to and test them (Part 8 Phase B, Map scripts); pack flags have bits of their own (Part 8
Phase C). The port's debug command (`content var get|set|list`) and its tests reach them too.

- **A variable** is a signed 32-bit whole number, named by its pack's id and a name of 1-24 characters from `a-z`,
  `0-9` and `_`. A pack sees only its own.
- **Limits.** At most **32 variables per pack**, and **128 in all** (the fixed area the game's memory holds them in).
  Setting a 33rd name for a pack, or a 129th in all, is refused and said so; a value can always be changed. The same
  limits are checked when a save loads (a record edited by hand to hold more loads the first ones and reports the
  rest). A pack's flags take no row and do not count (they have 4,096 bits of their own, Map scripts, above); the
  variable names its scripts use are counted when the pack loads. If a pack update renames or removes a variable, the
  old name still loads from a player's record as a row and counts toward the pack's 32 (past 32, or 128 in all, the
  rest are dropped with a line). The load-time count sees only the current names, so renaming many can make `set var`
  fail at run time (`content.flag.write_failed`). Keep names stable. (A renamed flag is forgotten instead: Map
  scripts, above.)
- **Saved** in the content record with the save, loaded with it, cleared by a new game. Save states and rewind carry
  them.
- **A removed pack's variables** are not loaded (the log names them), so the next save of that slot no longer holds
  them.

## Safety — built in Part 1

Packs are data only. The port never loads native code from a pack, so a downloaded pack cannot run code on your
machine. Everything content can do is done by the port's own reviewed C code.

## Netplay — built in Part 1 (the pack check); netplay itself is off

Both players must run the same pack set. The pack folder's fingerprint (above) is part of what the two games compare.
Netplay is not enabled in this build, so it has not been run with packs.

## Items — built in Part 7 Phases A, B and C

A pack adds an item with a folder `items/<name>/` holding `item.toml` and its icon. The folder name is the key's last
part (`my.pack:item/gem`; the rules are under Keys, and an item folder counts toward the pack's 256 content folders,
shared with Digimon and moves). Phase A makes the item *exist*: it loads, takes a slot, shows in the bag with its name,
icon and description, sells at the shop and is saved. Phase B makes it *do* something: `use` and `[[effect]]` apply,
the partner can refuse it, and items can be overridden, stock ones included. Phase C makes it *reachable*: it is sold at
the stock shops and the merit shop (Shops, below), dropped by Digimon (Drops) and, for 1.5's Glimpup Gem, handed back to
a converted save (The Glimpup Gem).

`items/gem/item.toml` (the test pack's gem, `packs/dw.test/items/gem/`, is a real one; it has no effects and is never
used, so Phase A's tests keep an item that does nothing):

```toml
# dw.test:item/gem -- the test pack's item. It holds no game data: its icon is a synthetic 16 x 16 TIM.
format = 1
name = "Test Gem"                 # at most 19 bytes and 96 px
description = "A gem the tests give."   # at most 47 bytes and 244 px
price = 100
merit_price = 0
use = "none"
droppable = true
sort = "misc"
icon = "icon.tim"
```

| Field | Value | What it does |
|---|---|---|
| `format` | `1` | The file's format. |
| `name` | 1-19 bytes in the game's encoding, at most 96 px wide | Drawn in the bag, the lists and the boxes. |
| `description` | 1-47 bytes, at most 244 px wide | The line under the bag. |
| `price` | 0-999999 | What the shop pays you for it, half of it (as for a stock item: `amount * (price >> 1)`), and what a shop that lists it (`sold_at`) charges. |
| `merit_price` | 0-65535 | Its price in merit points: above 0 lists it in the merit shop (Shops, below). |
| `use` | `field`, `battle`, `both` or `none` | Where it can be used: the bag's Use in the field (the partner eats it), the item box in battle (it is thrown), both, or never. `none` with effects loads with the warning `"none" with effects: they are never used`, any other value with none `"<use>" with no effects: using it does nothing`. |
| `droppable` | true or false | False: the shop will not buy it (it is listed, but Cross on it does nothing) and the bag's Drop is greyed. Using it still uses it up. The stock loss-on-defeat item loss does not read it. |
| `sort` | `heal`, `cure`, `food`, `disk`, `evolution` or `misc` | Its group when the bag sorts. **`food` sorts as `misc`**, with the warning `sorted as misc: a pack item cannot be fishing bait` (Fishing, below). |
| `icon` | a `.tim` file in the folder | A 16 x 16 pixel, 4-bit TIM with one row of 16 colours. Anything else refuses the item and says why. |
| `[[effect]]` | at most 16 tables | What using it does, in file order (Effects, below). |

The name and the description are checked in pixels as well as bytes: the game's font is not fixed-width (`WWWWWWWW` is
96 px, an `i` is 4), and a longer text would run out of its box. The message says `97 px wide in the game's font; at
most 96`. Text is UTF-8, converted by the rules under Text.

`sold_at` (optional) lists the shops that sell the item: 1 to 7 of the shop keys in the appendix, which match these
shops:

| Shop key | Matches |
|---|---|
| `stock:shop/market_manager` | the market manager's buy list |
| `stock:shop/betamon` | Betamon's shops |
| `stock:shop/item_shop` | the item shop |
| `stock:shop/secret_numemon`, `secret_mojyamon`, `secret_mamemon`, `secret_devimon` | the four secret shops |

It is for pack items only: an `[override]` of a stock item that names it is refused (`sold_at: pack items only`), and a
key that is not one of the seven is refused (`sold_at[0]: unknown shop key 'stock:shop/x'`). Pack rows follow the stock
rows in a shop's list. A sold item loads with a warning when its `price` is 0 (`free in the shop`) or above 9999, and any
item when its `merit_price` is above 9999 (`the shop prints 4 digits`), and when more than 100 pack items name one shop
key (`a shop lists at most 128 rows; the fullest stock shop has 19`).

**Shops.** The game builds a shop's buy list as it always did; the port then appends the pack rows, so they follow the
stock rows. A row is a pack item whose `sold_at` names the open shop, in pack item key order.
- **Which shop is open.** The map row says (row 131 the market manager, rows 180-203 Betamon's, row 216 the item shop),
  and on row 217 the keeper does, by the story value 24 (0 Numemon, 1 Mojyamon, 2 Mamemon, 3 Devimon). Any other row,
  the developer menu's shop (rows 204 and 218) included, gets no pack rows. The recycle shop is not a buy list. A pack
  screen's row (239-246, 250-252) lists the goods of its own `[[shop]]` instead, at their own prices (Maps, "Shops on
  pack screens"), and no `sold_at` rows.
- **The price column and the greyed rows follow the stock rule.** A row is grey, and the amount box refuses it, when its
  `price` is more than your bits, when a stack of it already holds 99, or when the bag has no free slot and no stack of
  it to grow. Buying takes `amount * price` and gives the item as a stock one is given; it writes no trigger (a stock
  buy writes none either).
- **A row that cannot be bound is skipped** with one line in the log, once a launch however often the list is filled
  again (`shop stock:shop/market_manager: <item> not listed: <why>`, as when all 127 item slots are bound), and the
  list still opens with its stock rows. A listed item
  holds a slot while the list is open and the bought stack holds it as any bag item does; an item you did not buy is
  freed at the next map load.
- **At most 128 rows** a list: past that the list stops, with one logged line naming the first item left out. The
  fullest stock shop lists 19, so 109 pack rows fit.
- **Selling** is as in Phase A: half the price, `droppable` permitting.

**The merit shop** (the counter on map row 141) lists the stock rows, then every pack item with a `merit_price` above 0
in key order. A row is grey when its `merit_price` is more than your merit points, when no slot is free and no stack of
it can grow, or when a stack of it already holds 99. That last test is the pack rows' own: the stock merit shop lets a
stock row at a 99 stack be bought and take the merit points for nothing (GAME.md 17.11), and that stays as it is. One
item is bought at a time.

**Drops.** `drop_item` takes a pack item key on a stock Digimon's override and on a pack Digimon, with `drop_chance` as
before.
- The item is bound when the Digimon's row is filled, so the end box ("Rockmon dropped Test Tonic"), the dropped item on
  the field and its pickup (one per entry) all name it. A stock override pins the item for the whole session. A pack
  Digimon's drop is held while its slot is, and freed with it at the next map load.
- Each pinned item holds one of the 127 item slots. A pack with stock overrides naming more than 32 distinct pack items
  loads with the warning `more than 32 pack items pinned by stock overrides`.
- If the item cannot be bound (every item slot is pinned), the log has `ERROR: <digimon>: drop_item <item> not bound, it
  drops nothing: <why>`; the Digimon still loads, with nothing to drop.
- With Guaranteed Item Drops on, a stock Digimon's `dropChance` is 100, and an override of `drop_item` alone keeps it, so
  the item drops at every win; an override that sets `drop_chance` wins over the mod.
- The favourite food is not a drop: `raise.favorite_food` takes a stock item only, below.

**The Glimpup Gem.** The 1.5 Digimon pack carries `dw15:item/glimpup_gem` (converter version 9), 1.5's item 127: name
"Glimpup Gem" (the converter checks it against 1.5's own item table), description "Digivolve to Veemon!", price 0, merit
price 0, `use = "field"`, droppable, sort `evolution`, and an `evolve` into `dw15:digimon/veemon` from
`stock:digimon/agumon`. Its icon is cut from your own disc's `ITEM.TIM` (cell 127) when the pack is built; nothing from
the disc is stored in the repository. The Gems of a 1.5 save come back with the conversion:
- **A new conversion** writes the Gems into the converted save's record entry, at the bag slot they were taken from, 99
  to a line.
- **A save converted before this version** gets them at the next start, once, if the stock card's save is still the
  converted one (the 1.5 card must still hold the 1.5 save). Saved over or deleted since: they are not handed back, the
  report says so once, and it is never retried (nothing is guessed). Rerunning adds nothing. If the save's record
  entry was lost, it is put back as the conversion wrote it, with the Gems. For a save converted by this version's
  conversion (Part 7 on), if the 1.5 save is gone from its card too, or the pack changed since, its pack keys cannot
  come back, but the Gems still do, in an entry of their own. A save converted by Part 6's builds needs its 1.5 save
  on the card: without it the Gems are not handed back (as above).
- **A full bag** does not refuse them: the line is written, and at load it stays in the record's kept lines, carried by
  every later save and tried again at each load, with the "Pack items kept" line on screen (Saves).
- The report (`saves/dw15/conversion-report.txt`) says "Glimpup Gems handed back" or "Glimpup Gems not handed back", and
  one line on screen says it with the conversion. If the report itself cannot be written, the line on screen says so
  instead (the lines are still in the log). `saves/dw15/converted.toml` is `format = 2` (a count of Gems handed, or
  -1 for not handable); the port reads format 1 too. A development build older than Phase C refuses format 2 and
  converts nothing.

**Effects** (effect vocabulary 2). Each `[[effect]]` table has a `type` and that type's fields; a field left out is 0,
or false, unless the table gives another default. The game runs them in file order on the partner.

| `type` | Fields | Where it applies | What it does |
|---|---|---|---|
| `heal` | `hp` 0-9999, `mp` 0-9999; one above 0 | field and battle | Adds to the current HP and MP, capped at the partner's max HP and MP. A fallen partner (HP 0) is not healed. |
| `cure` | `status`, `injury`, `sickness`: true or false; one true | `status` in battle only; `injury` and `sickness` anywhere | `status` cures a battle status (poison and the others); `injury` and `sickness` clear that condition and its timer. Nothing at HP 0. |
| `revive` | `hp`: `"half"` or `"full"` (required) | field and battle | Raises a fallen partner (it gets up; in battle the death countdown stops) and adds half its max HP, or all of it, capped at the max. `"full"` in battle also cures a status. |
| `stat` | `offense`, `defense`, `speed`, `brain` 0-999; `hp_max`, `mp_max` 0-9999; one above 0 | field only | Adds to the base stats, capped at 999 (max HP and MP at 9999). The current HP and MP stay as they are, as with a stock chip. |
| `food` | `energy` 0-100, `weight` -99 to 99, `happiness`, `discipline` and `tiredness` -100 to 100, `lifetime` -999 to 999 (hours); `hunger` (default true), `refuse_when_full` (default false) | field only | Food and hunger, below. |
| `evolve` | `into`: a Digimon key (required); `from`: a list of 1-64 Digimon keys | field only | Evolve, below. |
| `set_var` | `name`: a pack variable (1-24 of `a-z`, `0-9` and `_`; Pack variables); exactly one of `value` or `add`, a 32-bit whole number | field and battle | Sets the pack's variable to `value`, or adds `add` to it: an unset variable counts as 0, and the sum stops at the 32-bit limits. |
| `teach` | `move`: a pack move key (`<pack>:move/<name>`, not `stock:`; required) | field only | Teach, below. |

A problem in an `[[effect]]` refuses the item, with its file, `effect[<n>].<field>` and why: an unknown type (`unknown
effect type 'x': this build knows effect vocabulary version 2`), a field its type does not have (`unknown key: a heal
effect's fields are hp, mp`), a value out of range, a key that does not resolve, or a table that would do nothing (`a
heal effect needs hp or mp above 0`). An item holds one `evolve` at most, only with `use = "field"`, and never beside a
`food`; a `teach` needs `use = "field"` too. These load with a warning: a `stat` or `food` in an item usable in battle
(`effect[<n>]: a stat effect does nothing in battle`), `status = true` in a field-only item (`only cured in battle, and
this item is used only in the field`), and the two `use` warnings above. `content_check schema item` gives the
vocabulary in `effect`'s description, and `content_check check` prints each pack item's effects as the game reads them
(`effects: <key>: heal hp 700 mp 300`) with the mod report.

**Using an item.** A pack item is used as a stock one is: the bag's Use in the field, the battle's item box. The log
says `used <key>` once a key.
- **In battle** `stat`, `food`, `evolve` and `teach` do nothing: a stat raised in a fight is put back when it ends,
  and an evolution would break the fight. `heal`, `cure`, `revive` and `set_var` apply. A thrown item leaves the bag
  when it is thrown, so one thrown at a fallen partner is lost unless it revives, as a stock one is.
- **An effect that fails** (a `set_var` past the pack's 32 variables) logs `item <key>: effect <n> (<type>) not
  applied: <why>` and counts `content.item.effect_failed`; the effects after it still run.
- **No stock extras.** A pack item gets no discipline roll (an undisciplined partner may refuse a stock heal or chip,
  never a pack item for that), no sickness roll and no favourite-food bonus (a pack item cannot be a favourite food).
- **A known difference:** `cure` shows the healing sparkle whenever it cures an injury or a sickness; a stock Bandage
  shows it only when it cures a sickness.

**Refusal.** In the field the partner may shake its head: the item stays in the bag and nothing happens. The game's own
test runs first, unchanged, so stock items behave as before; then a pack item it accepted is refused when a `food` has
`refuse_when_full = true` and the partner is not hungry, when an `evolve` cannot happen (Evolve, below), or when a
`teach` cannot teach (Teach, below). The log says `refused <key>: <why>`, once a key until the next map. The item right
after a scold is accepted by the stock rule; a pack refusal leaves that grace for the next item. Nothing refuses an item
thrown in battle.

**Food and hunger.** A `food` effect does what a stock food does, with its numbers, in this order: energy (capped at
the Digimon's energy cap); tiredness, where a positive value tires and a negative one rests, floored at 0
(`tiredness = -5` rests the partner 5, the other way round from the stock foods' own numbers); happiness and
discipline (capped at 100); weight (kept within 1-99); one off the poop level; any running training boost cancelled;
`lifetime` hours added. Then, if any `food` of the item has `hunger = true` (the default), the meal counts once, after
all the effects, on their summed energy: a hungry partner whose energy reaches its threshold gets happiness +5 and
discipline +1, is no longer hungry, its next meal time is set and it plays the animation a stock meal plays then; a
hungry partner below the threshold stays hungry; a partner fed while not hungry loses 3 happiness and 2 discipline. With `hunger = false`
on every food the item is a treat: no hunger test, no cost. `refuse_when_full = true` makes the partner refuse it
while not hungry instead of eating it at that cost.

**Evolve.** An `evolve` effect does what a stock evolution item does: the partner evolves into `into`, a stock Digimon
or a pack one (which takes a slot then), with the stock item's rules for the gains (GAME.md 12.2, the Evolution Item
Fix). The feed is refused and the item kept when:
- `from` is given and does not hold the partner's key (with `from` there is no level rule);
- `from` is left out and `into` is not exactly one level above the partner (the stock items' own test lets some wider
  jumps through, and then nothing happens: a stock bug, GAME.md 12.2);
- `into` is the partner already;
- `into` is a pack Digimon and no Digimon slot can be bound: an ERROR names the item and the target.

The target is bound only once the feed is accepted. The loader refuses an `evolve` in an item whose `use` is not
`field`, a second one, and one beside a `food`.

**Teach.** A `teach` effect teaches the partner the pack move `move` (Moves): it is learned, as one learned in battle
is, and the Tech screen can equip it. The log says `taught <move> (item <key>)`. The feed is refused and the item kept
when the partner knows the move already (`teach: the partner knows <move> already`) or cannot learn it by the learner
rule against its moves now (`teach: the partner (<Digimon key>) cannot learn <move>`). The loader refuses a `teach` in
an item whose `use` is not `field`, a key that is not a pack move (`expected a pack move key`), and one that does not
resolve (`unknown key`).

**Fishing.** Fishing offers every bag item of the `food` sort as bait, and draws the bait on the water by a rule that has
no art for an id over 127 (GAME.md 17.10). So a pack item is never bait: `sort = "food"` sorts it as misc, and the
warning says so. Its `food` effects work whatever its sort.

**Overrides of items.** `[override."<item key>"]` in `pack.toml` takes an item's fields, each checked as the file's own
(Overrides, above).
- **A pack item's** override applies when the item takes a slot, every field included; an `[[effect]]` list replaces
  the item's whole list. The item the override leaves is checked as one (one `evolve`, only with `use = "field"`, no
  `food` beside it), and a table that breaks that is refused, with the reason. A `set_var` in an override's
  `[[effect]]` sets the overriding pack's variable.
- **A stock item's** override (`stock:item/<name>`) writes `name`, `description`, `price`, `merit_price`, `use`,
  `droppable` and `sort` into the game's table, and the mod report lists `applied: <key>: <fields>`.
  - `use` may only narrow the stock gate: a stock `both` item takes any value, a `field` item `field` or `none`, a
    `battle` item `battle` or `none`, a `none` item only `none`. Anything else refuses the table, naming the stock gate
    (`"both" widens the stock gate "field": a stock item's use may only narrow it (here field or none)`): a stock item
    used where its own gate never lets it, an evolution item in battle or Various in the field, would break the fight
    or run code that is not loaded.
  - The stock gate is read from the disc, so with no disc `content_check` refuses a `use` override other than `none`
    (`its stock gate is read from the disc, and there is none, so use cannot be checked`), and with it that whole table;
    `use = "none"` narrows every gate, so it loads, and so does a stock item's table that does not set `use`. The game
    always has the disc.
  - `sort = "food"` on a stock item is the real food sort, so fishing offers it as bait (a fish still bites only its own
    bait).
  - `icon` and `[[effect]]` load with a warning, and the mod report lists them as not applied (`not applied: <key> icon
    (a stock item keeps its own icon)`): a stock item keeps its own icon and handler.
  - An overridden description is kept in a block of its own beside the content area, so it costs no room there.

**Where a pack item can be.** Anywhere the game keeps an item id: the bag, the hand, the field, chests. A shop list, a
battle drop, a loaded save and the test build's give verb put one there, and the game's own paths are kept away from it:
- **The Item Keeper** does not take it: its entry in the bag's pane has no "move" flag (his 128 counters have no room for
  it).
- **The shops** list it as Shops and The merit shop say. Mojyamon's trade list (fixed, stock items only) and the shop
  triggers never name a pack item. Selling pays `price / 2` and writes no trigger, and neither does buying.
- **Recycling.** The recycle shop destroys an item lost on defeat, as for a stock one.

**Keys.** `drop_item` and `raise.favorite_food` of a Digimon accept an item key. A `stock:item/<name>` key is its id
(`stock:item/sm_recovery` is 0). `drop_item` takes a pack item key too (Drops, above). `raise.favorite_food` takes stock
items only: a pack key loads, is written as "none", and the mod report says `not applied yet: <digimon>
raise.favorite_food (a pack item cannot be a favourite food)`. The stock favourite-food bonus (x1.4 energy, +2 happiness)
is in the stock food routine, which a pack food never runs.

**Test builds** (`DW_TEST_HOOKS`; DEVELOPING.md): `content item give <key> <count 1-99>` binds the item and puts it in the
bag by the game's own rule (an existing stack grows to 99; else the first free slot below the bag's size), and answers
` -> <value> in bag slot <slot>, <amount>` or ` refused: <why>`, through `content slot log`. `content item icon
<key|stock>` loads the icon into the cell the port draws icons through (below), for the test that compares it with a
stock item's drawing. `content shop key` prints the shop key of the current map row (and pstat 24 on row 217), or
`none`; `content shop open` prints pstat 46 and an open pack screen shop's goods with their price words (Maps, "Shops on
pack screens"). None of them exists in a release.

**Icons.** There is no free video memory for 127 icons, so a pack icon is drawn by borrowing, for the one primitive
that draws it, the cell and colour row of a stock icon (Giga Hand's), and putting the stock pixels back right after.
A frame draws 64 pack icons; more are left out (a transparent cell, logged once). docs/GAME.md 17.2 has the survey and
INTERNALS.md 3.6 the mechanism.

## The game interface and events — planned, parts 7-8

Everything content can *do* will go through one versioned interface in the port's C code: give and take items, change
the partner's stats, start a fight, warp, set and read pack variables, show text and choices, evolve, play music, and
read the clock, the weather and the partner. Content attaches to events declaratively in its files: entering a map,
talking to a character, a battle ending, an evolution, a day passing, an item used, a save. Item effects (part 7) and
the map script language (part 8) are its first users. Any later scripting language would sit on this same interface,
sandboxed.

## Maps — built in Part 8 Phase A (the folder, keys, entrances and the screen playing on a rotating row)

A pack screen is a folder, **`maps/<name>/`**, and its key is `<pack>:map/<name>`. `content_check` reads it with the
game's own loader, and the game plays it from the folder (How a screen plays, below).

```
maps/<name>/map.toml       the screen's fields (below)
maps/<name>/screen.map     the built MAP file (the screen builder writes it)
maps/<name>/screen.tfs     the built TFS file (art)
maps/<name>/script.txt     the screen's script
```

**Circuitry.** The port's own maps (the Hidden Glade, the Abandoned Factory, the Black Market) carry circuit-board
traces in their floors, and each painting is judged by the Black Market's gate: the floor shows the traces. A screen
you build follows the same rule: `tools/mapmaker.py` lays the circuit layer and refuses art that fails the gate
(Building a screen, below).

**The example pack** is `examples/maps/` in the source tree: one screen built with `tools/mapmaker.py` (a door on a
stock screen and the way back, a character who talks, a choice, a shop, two chests, a pickup, money and music), with
its layout and a README that says how to play and rebuild it. Copy `examples/maps/example.workshop/` into
`mods/packs/` to try it.

**The port's own example** is the Hidden Glade, `dw.glade:map/glade`: in the source tree at
`mods/preloaded/packages/dw.newmaps/1.0.0/glade-pack/` (`pack.toml` and `maps/glade/` with the four files), written by
`tools/gen_newmap.py`. The game loads it as one more pack while the `dw.newmaps` package's `glade` feature is ticked
(the package carries the folder as a `[[resource]]`; a player's own screens go in `mods/packs/` instead). Its
`map.toml` has one arrival, one exit back to MAYO03, one entrance on MAYO03's slot 4 and a `[save]`:

```toml
format = 1
name = "Hidden Glade"
loading_name = 0
time_of_day = true

[music]
font = 1
bank = 0
variant = 0

[[arrival]]
name = "start"
x = -100
y = 0
z = -3500
facing = 2048

[[exit]]
slot = 0
to = "stock:map/MAYO03"
arrival = "4"

[[entrance]]
host = "stock:map/MAYO03"
slot = 4
cells = [[22, 62], [22, 63], [22, 64], [22, 65], [22, 66], [22, 67], [23, 62], [23, 63], [23, 64], [23, 65], [23, 66], [23, 67]]
back = { x = 1350, y = 0, z = 2350, facing = 0 }
to = "start"

[save]
host = "stock:map/MAYO03"
exit = 0
spawn = { x = 1350, y = 0, z = 2350, facing = 0 }
```

- **Files.** All four must be there. `screen.map` and `screen.tfs` are at most **0x78800 bytes** (493,568), what the
  game reads a MAP or TFS into. A folder missing a file, or over the limit, is refused whole: `my.pack/maps/a/screen.map:
  missing: a map folder needs a screen.map`. The built files are checked as the game reads them, so a placeholder is
  never served: `screen.map` needs its header (3 or 5-10 offsets in order), its images as TIMs (8-bit before 4-bit, at
  most 3 of each), a tile grid of at most 11 x 8 and 35 tiles, the 120-byte warps and 0-8 map-Digimon records of 0-8
  waypoints, and a collision block of 10,000 bytes (`.../screen.map: not a built MAP: its header (0) is not 3 or 5-10
  offsets`); `screen.tfs` needs 1-5 palettes and at least 8 + 512 x palettes + 16,388 x the MAP's tiles bytes
  (`.../screen.tfs: not this MAP's built TFS: 520 bytes, short of ...`).
- **Keys.** A pack screen's key follows the usual name rule. A stock screen's key is **`stock:map/<FILE>`**, the file's
  name as the disc spells it, upper case (`stock:map/MAYO03`, the village the player starts in). The game's map table
  has 255 rows, 11 of them empty (239-246 and 250-252, which have no key). A file used by exactly one row is keyed by
  its name; a file used by several rows is keyed **once per row**, `<FILE>.<row>`, and its bare name is **not** a key:
  `YAKA25` is used by rows 65 and 232, so the keys are `stock:map/YAKA25.65` and `stock:map/YAKA25.232`. A key names
  one row, and a door goes to exactly that row. The appendix lists every one.
- **Entrances.** An `[[entrance]]` adds a door to a *stock* screen: its `host` is a `stock:map/` key, `slot` the host's
  warp slot (0-9), `cells` the host's floor cells (`[row, column]`, each 0-99) that become the door (warp cell 110 +
  slot), `back` where the player stands in the host on the way back, and `to` this screen's arrival the door leads to.
  The port adds it while the host loads, only if the host file is the stock file and the slot is empty. Refused when
  the folder loads (every folder holding one is named): two entrances on the same host and slot, and two entrances
  sharing a door cell on one host. The port's own map folders are folders like any other here: the factory's door is
  GIAS09 slot 1, the market's GCAN07 slot 2 and ROOM07 slot 1, the glade's MAYO03 slot 4, so with one of them on a pack
  entrance on the same slot or cells is refused as two entrances on the same host and slot, and with it off the slot is
  free.
- **Exits** are the warps in the built file: `slot` (0-9), `to` (a map key, stock or pack) and `arrival`: an arrival name
  of a pack screen (this one's or another's: an unknown name is refused, `exit[0].arrival: 'east' is not an arrival of
  x:map/b`), or the exit number (0-9) of a stock screen.
- **Not overridable.** `[override]` of a map key is refused.

A complete `map.toml` (the test pack's `packs/dw.test/maps/screen/map.toml`):

```toml
format = 1
name = "Test screen"           # at most 20 bytes in the game's text, the area card's text
loading_name = 0               # a stock loading-name index 0-69 (default 0)
time_of_day = true             # follows day and night light (default true)

[music]
font = 0                       # SET_BGM font 1-33; 0 keeps the music that plays
bank = 0                       # sound bank 0-21 (MAP_ENTRIES flags bits 0-4)
variant = 0                    # 0 day and night variants, 1 fixed, 2-10 forced pairs (default 0)

[[arrival]]                    # at most 10: arrival n stands at warp slot n's spawn; names a-z, 0-9, _, once each
name = "start"
x = -100
y = 0
z = -3500
facing = 2048                  # 0-4095

[[exit]]                       # at most 10, one per warp slot
slot = 0
to = "stock:map/MAYO03"
arrival = "4"

[[entrance]]                   # at most 10; up to 100 cells each
host = "stock:map/MAYO03"
slot = 4
cells = [[22, 62], [22, 63], [22, 64], [22, 65], [22, 66], [22, 67], [23, 62], [23, 63], [23, 64], [23, 65], [23, 66], [23, 67]]
to = "start"
back = { x = 1350, y = 0, z = 2350, facing = 0 }

[save]                         # where a card made here puts the player
host = "stock:map/MAYO03"
exit = 0
spawn = { x = 1350, y = 0, z = 2350, facing = 0 }
```

Unknown keys are refused as everywhere. `name` is the only required field, and a screen needs a `[save]` or an
`[[entrance]]` (Saves, below). `content_check schema map` prints the schema.
The test pack commits only `map.toml` and `script.txt`; its tests copy a built pair in, and the game data never goes in
the repository.

### How a screen plays

- **Rows.** A pack screen plays on one of the map table's empty rows, **239-246 and 250-252**, while the game needs it,
  like a Digimon's slot. Rows 247-249 are never used. The port's own map folders (the glade, the factory and the
  market: 10 screens) borrow from the same 11 rows. The row is given when something leads to the screen:
  the host of its `[[entrance]]` loading (before the door is written), or a screen being served whose `[[exit]]` or
  script `warp` names it. It is kept while the game holds it (the screen loaded or loading, the screen before, a warp
  target, a live warp slot, a screen the loaded screen's script warps to) and freed at the first map load after that; a
  poop pile left on a freed row goes with it. Both files are read when the row is given (a folder whose `screen.map` or
  `screen.tfs` can no longer be read is not bound, and says why) and kept for the session.
  A screen loading that needs a row when none is free first frees the rows only the screen being left still holds (its
  exits and warps), keeping what the loading screen names (`content.map.rows_reclaimed`): a chain of screens never
  runs out of rows just because the screen before named many. No free row after that is a loud error, `ERROR: map rows exhausted: <key> not bound` (`content.map.rows_exhausted`): the door or
  exit leading there does nothing, and so does a script's `warp` there (What a row holds, below); the rest of the screen,
  and of its script, plays.
- **What a row holds.** Its map-table row (the file name `PK<row>`, the TIM counts read from `screen.map`, the sound bank
  `bank`, no day and night light when `time_of_day = false`, map Digimon read, the area card `loading_name`) and its
  load section in the game's map header table (`[music]`: `variant` as pstat 0xF5, the `font` the screen plays, and
  each map-Digimon record of `screen.map` placed as Characters and fights, below, says). Its script is `script.txt`, compiled with the values bound at that
  moment each time the game asks for it. A statement naming a key that has no value at that moment (a `warp` to a
  screen that got no row, a `reward` whose pack item cannot be bound) compiles to nothing: the warp does nothing, the
  reward gives nothing and leaves its flag unset (so a later win pays it in full), a line says so each time the script
  is served (`WARN: script <id>: <key>'s script.txt:<line>: ...`, `content.map.script_skipped`), and the rest of the
  script plays.
- **Serving.** The game reads `\MAP\MAP<n>\PK<row>.MAP` and `.TFS`, and gets `screen.map` and `screen.tfs`. Each warp
  slot an `[[exit]]` names leads to its target's row (a pack target bound then); arrival n is where warp slot n's spawn
  puts the player. A slot no exit names, or whose pack target has no row, has no target and its cells are wall. After a
  battle the game reads the TFS again and gets the folder's again; the 21:9 edges are drawn from the same bytes. A
  bound screen whose file still cannot be served is a loud error, `ERROR: row <n> (<key>): its .MAP cannot be served`
  (`content.map.serve_failed`), and the stock village (MAYO03) loads in its place, with no map Digimon.
- **Checked at load.** A script's pack keys (the items of a `reward`, the screens of a `warp`) must be loaded pack
  content: a key no pack loads, or one naming a refused folder, refuses the screen with `script.txt: unknown key
  '<key>'`, and a door to a refused screen is not added.
- **Saves.** A memory card never names a pack screen, so it always loads, with the pack or without it. A save made on
  one (sleep, the save machine or Save Anywhere) writes `[save]` to the card: its `host` screen, its `exit` (a stock
  exit number of the host) and its `spawn`; with no `[save]`, the first `[[entrance]]`'s host at its `back`, exit 0. A
  screen with neither is refused: `save: missing: a screen with no [[entrance]] needs a [save], the stock screen a
  memory card made on it names`. A poop pile on a pack screen is not saved, and a save next door that names the pack
  screen as the screen before names the host instead. The content record beside the card keeps where the player stood
  (`map = "<key> - <x> <z> <facing>"`, record format 6), and CONTINUE puts the player back there, the screen given a
  row again (the height is the spawn's, and the facing is not put back: a card holds none). If
  the screen cannot come back the player stands at the host's spawn and the log says why: `slot 0: saved on
  my.pack:map/cave, whose pack is not installed: back at stock:map/MAYO03` (or `which the content pack my.pack no
  longer has`, `which the content pack my.pack refused at load` when its folder is there but did not load, or `which
  cannot be given a row (...)`).
- **Test builds.** `content map rows` prints each pool row (`row <n> <key|free|reserved> refs <r>`); `content map bind
  <key>` gives a screen a row now (its result in `content slot log`); `content map unbind-character <key> <name>` stops
  that character being placed for the session (a bound screen's load section is written again at once), to see the
  no-slot path; `content map test-script <key> [<token>...]` serves the screen a hand-assembled script
  instead of its script.txt (DEVELOPING.md).

### Characters and fights — built in Part 8 Phase B

Each map-Digimon record of `screen.map` (0-8 of them, in file order) stands on the screen. A record keeps the Digimon
the built file gives it, unless a **`[[character]]`** names it, and then it is that character's Digimon, by key:

```toml
[[character]]                  # at most 8
name = "guard"                 # a-z, 0-9, _, once per screen: what `fight` names
record = 0                     # the record of screen.map (0-7), once per screen: its place, path and talk script id
digimon = "stock:digimon/agumon"   # a Digimon key, stock or pack
moves = ["stock:move/spit_fire", "my.pack:move/frost_spit"]   # optional, 1-4: what it fights with (below; Agumon's
                                                              # list holds Spit Fire, frost_spit's animation)
autotalk = 0                   # 0-255, default 0: 0 talks on confirm, 1 as soon as the player touches it, others never
when = "not flag guard_beaten" # optional: placed only while this holds
```

- **`when`** is `flag <name>`, `trigger <n>` (0-799), or either after `not `. The test is made each time the screen
  loads, so a flag a talk sets shows on the next visit. A `flag` here is one of the pack's flags (Pack flags and
  variables, below) and counts toward the 4,096 flags like a script's. Characters on consecutive records with the same
  `when` share one test (one IF in the load section, as the factory's guards do).
- **What stays the record's.** Its position, facing, path, stats and talk script id (the `section talk <n>` it
  runs) are the built file's; a character changes who stands there and, with `moves`, what it fights with.
- **`moves`** (1-4 entries, optional; it needs `digimon` in the same table). Each entry is a `stock:move/<name>` in
  the character's Digimon's own move list, or a pack move key. The listed moves replace the record's own for the
  fight, in the listed order. A pack move is lent to the character for the fight (Moves, "In a fight") and played with
  its Digimon's own animation for its slot. Every listed move keeps the record's weight for that slot (what the enemy
  AI picks by), or the record's largest weight when its own is 0; unlisted slots have weight 0, so they are never
  cast. A pack move on a stock-model Digimon must pass the learner rule (Moves); a stock move that is not in the
  Digimon's list is refused naming it. Both checks need your disc: without one the folder loads, and a move that
  cannot be lent leaves its slot empty for the fight (`content.move.lend_failed`, never a crash). A stage-5 override
  of the Digimon's `moves`, `model` or `effect_type` skips the load checks for the characters that name it, and the
  lend's own check stands. Only a screen of a pack serves the list; a stock map's characters are never lent anything,
  whatever an old record says.
- **When its Digimon gets a slot.** A pack Digimon is given its slot when the screen's row is given, and keeps it while
  the row is held, on screen or not. If it can get none, that character is not placed, loudly: `ERROR: map <key>:
  character <name> (<digimon>) not placed: no slot` (`content.map.character_unbound`); the rest of the screen plays.
- **Limits, checked when the folder loads.** At most **4 species** on one screen (the records that keep their built
  Digimon count too; they share the game's model slots, docs/GAME.md 5.5): `the cast has 5 species: at most 4 share a
  screen`. The load section holds at most **93 bytes**: 14 fixed, 2 per species placed always and 4 per record placed
  always; then each run of consecutive records on one `when` takes 12 for its test, 4 per record and 2 per species no
  record placed always has. 8 records placed always fit (at most 54 bytes), and so do 5 records on one `when` (at most
  54) and 6 records on three `when`s, two each (80); 5 records whose `when`s alternate do not (104). Past it the folder
  is refused with the size (`the screen's MAPHEAD section would be 104 bytes: at most 93`). The
  models must fit the game's heap: their files plus their bones per record placed, at most **177,574 B** by the formula
  of docs/GAME.md 3.11, the most a screen was run with in game (`the cast's model heap estimate is 335058 B: at most
  177574`). Only what can stand together is added up: the estimate is the heaviest over every way the screen's `when`
  conditions can be set, so a record on `trigger 631` and one on `not trigger 631` never count together, records on one
  condition and records with no `when` always do. With no disc to read the models
  from, `content_check` cannot add them up and warns instead. A Digimon borrowing a large model is heavy: three records
  of the test pack's Rookie (Agumon's model) on the factory's second screen come to 134,176 B beside two Koromon and
  172,176 B beside two of its Guardromon, both under the cap, but 198,278 B beside two Guardromon and a Koromon and
  221,632 B beside a Guardromon and its Giromon, both refused. A name used
  twice, a record used twice, a record the file does not have, or an unknown key is refused with its field.

`fight <character> [<character> [<character>]]` in a script (the table above) starts a fight against up to three of
the screen's characters, as the factory's guards do: it compiles to the game's predefined fight (pstat 0xFA set, the
records' script ids in 0xFB-0xFD). An unknown name or a name given twice refuses the folder with its line. The script
is compiled each time the game asks for it, with who is standing then: a character not standing (no slot, its `when`
false when the screen loaded, or gone) is left out and the others move up, and a fight none of whose characters
stands compiles to nothing, with a line each time it is served (`WARN: script <id>: <key>'s script.txt:<line>: fight
<names>: none of them stands now, so this fight does nothing`, `content.map.script_skipped`), like a skipped `warp`.
The game reads pstat 0xFA as "the next fight is predefined" until something clears it, so a section with a `fight`
clears it before its `end`, its `reward` and every `warp` (a warp leaves the section). A flee leaves the section
unfinished: on the field with no script running, wherever the flee landed, stock screen or pack, the port clears it
(`content.map.stale_fa_cleared`), so the next fight is not the old one.

### Chests and pickups — built in Part 8 Phase C

A **`[[chest]]`** puts a treasure chest on the screen. It is opened once, by the pack flag it sets:

```toml
[[chest]]                      # at most 8 (the game's chest slots)
name = "gem"                   # a-z, 0-9, _, once per screen
item = "my.pack:item/gem"      # what it holds, an item key, stock or pack
x = 650                        # where it stands; the game puts it at the centre of its 100-unit cell
z = -2850
facing = 0                     # 0, 1024, 2048 or 3072: it opens from the cell 4 away that way (0: toward -z)
flag = "cave_gem"              # optional: the pack flag set when it is opened; default <folder>_<name>
```

- **How it plays.** The screen's arrival places every chest each time the screen loads, before the script's own
  `section arrival` (a script with none gets one). A chest whose flag is set stands open and empty; else it stands
  closed with its item. Opening it shows the item's name; with room in the bag it gives one and sets the flag, and with
  a full bag the partner says so, the chest closes again and nothing changes, so it can be opened once there is room.
- **The flag** is one of the pack's flags (Map scripts, "Pack flags and variables"): a script can test it (`if flag
  cave_gem`) or clear it (`clear flag cave_gem`, and the chest is full again from the next visit), a `[[character]]`
  can stand on it, and the player's record keeps it. It counts toward the pack's flags like a script's. The default
  name is the folder's name, `_`, and the chest's, so renaming either makes a new flag (an opened chest would be full
  again); name the flag to keep it. A name that is not 1-24 of a-z, 0-9 and `_` (a long folder name makes a long
  default) is refused with `flag`; so is a flag a script uses as a variable.
- **Where it can stand.** The chest walls the 4 x 4 cells round its own (its cell, 2 more toward -x and +z, 1 toward +x
  and -z) and opens from the cell 4 away on its facing. Those 16 cells and that one must be floor
  (collision 0), and the walls must not cover an arrival's spawn, a warp cell, a record's place, a pickup's cell, or
  another chest's walls or opening cell; each is refused with the cell: `chest[0]: its walls cover arrival[0]'s spawn
  (cell [48, 85])`, `chest[0]: the cell it opens from, [50, 54], is not floor (collision 128)`. Any other facing would
  open from inside its own walls and is refused. Two chests with one name or one flag are refused.
- **A pack item that has no value now.** The item is bound when the screen loads (the pack items section, Slots). If
  every item slot is held then, that chest is not placed, said each time: `WARN: script <id>: <key>'s map.toml: chest
  <name>: <item> has no value now, so this chest is not placed` (`content.map.script_skipped`); the rest of the
  arrival plays, and the chest is back once the item can bind. An opened chest needs no value: it is placed open with
  nothing in it and its item is not bound.

A **`[[pickup]]`** puts an item on the floor, where the tamer picks it up by walking next to it:

```toml
[[pickup]]                     # at most 8 (the game's 11 field slots are shared with battle drops)
name = "shell"                 # a-z, 0-9, _, once per screen
item = "my.pack:item/shell"    # what lies there, an item key, stock or pack
x = -1250                      # where it lies: the cell floor((x - 50) / 100) + 50, 50 - floor((z + 50) / 100)
z = 350
once = true                    # optional: true (the default) lies there until it is picked up; false comes back
# chance = 40                  # with once = false only: the percent chance it is there at an arrival; default 100
flag = "cave_shell"            # optional, once only: the pack flag set when it is picked up; default <folder>_<name>
```

- **How it plays.** The screen's arrival places every pickup each time the screen loads, after the chests. Walking
  within one cell of it shows its name; with room in the bag Cross gives one and it is gone, and with a full bag the
  partner says so and it stays where it is. A `once` pickup is placed only while its flag is clear, and picking it up
  sets the flag (the stock game has no flag for a field item: dw.content sets it when the item is given). One with
  `once = false` is back at every arrival, as the stock game's are; with `chance` below 100 it is there that often
  (the stock game's own gate, a fresh roll at each arrival).
- **Where it lies.** x and z name a 100 x 100 window, and the item is drawn at the centre of the cell they give:
  (-1250, 350) to (-1151, 449) all give cell [37, 46], drawn at (-1250, 350). That cell must be floor (collision 0),
  must not be under a chest's walls, and no two pickups may share one: `pickup[0]: its cell [60, 60] is not floor
  (collision 128)`, `chest[0]: its walls cover pickup[0]'s place (cell [49, 49])`.
- **The flag** works as a chest's (above): a script can test it or clear it (the pickup lies there again from the next
  visit), and a pickup's flag may not be a chest's or another pickup's. `chance` on a `once` pickup and `flag` on one
  with `once = false` are refused.
- **A pack item that has no value now** is not placed, said as for a chest (`map.toml: pickup <name>: <item> has no value
  now, so this pickup is not placed`). A `once` pickup already picked up is not placed at all and its item is not
  bound.

### Shops on pack screens — built in Part 8 Phase C

A **`[[shop]]`** is a buy list a talking Digimon opens with `shop <name>` in its talk section:

```toml
[[shop]]                       # at most 4 a screen
name = "stall"                 # a-z, 0-9, _, once per screen: what `shop` names
goods = [                      # 1 to 32, listed in this order; an item once a shop
  { item = "stock:item/med_recovery" },           # at its own price
  { item = "stock:item/meat", price = 30 },       # at 30 bits here
  { item = "my.pack:item/gem", price = 250 },     # price 1-999999; a stock or pack item key
]
```

```
section talk 7
shop stall
say "Come again."
end
```

- **How it plays.** `shop` opens the game's own buy shop, spoken by the section's Digimon: its greeting, Buy, Sell and
  Quit, the bits box, the amount box. The keeper's lines are the game's for a shop with no stock keeper (MAPHEAD
  section 0x4C4; over the list it says "Shop."). The list is the shop's goods in order, each bought as a stock item is: a row
  is grey, and refused, when its price is more than your bits, when a stack of it holds 99, or when the bag has no free
  slot and no stack of it to grow. When the shop closes the script goes on after `shop`. Sell sells from the bag as any
  shop does, at half each item's own price.
- **Prices.** A good without `price` costs the item's own (`price` in its item.toml, or a stock item's, with any
  `[override]`). With `price`, it costs that here: the list's price column, the amount box and the purchase all charge
  it. Only while the Buy list is up are its goods priced as the shop says; anywhere else, Sell in the same shop
  included, every item is priced as its own, so selling one pays half its own price whatever the shop charges. A map
  load prices every item as its own; a save state taken with the Buy list up comes back with the shop's prices until
  you leave the list. A `price` below half the item's own loads with a warning, since buying and selling it back
  would make bits (`shop[0].goods[1].price: 20 is below half the item's own price (50): selling it back pays 25`);
  a stock item's own price comes from the disc, so with no disc only a pack item's or an `[override]`'s is checked.
- **Price above 9999.** The shop prints 4 digits, so a good's `price` over 9999 loads with a warning, as an item's
  `sold_at` price does.
- **A pack item that has no value now** (every item slot held) is left off the list, with one line in the log the
  first time this launch (`shop <name> of <screen key>: <item> not listed: <why>`); the rest of the list opens. A listed pack
  item holds its slot as a `sold_at` row does (Items, "Shops").
- **Checked at load.** More than 4 shops, a shop with no goods or more than 32, a price outside 1-999999, an unknown
  item key, two shops with one name, or one item twice in a shop (`shop[0].goods[1].item: 'stock:item/meat' is also
  goods[0]'s: one item has one price a shop`) refuses the folder. So does `shop` naming no shop of the screen
  (`unknown shop back (a [[shop]] name of this screen)`) or standing in the arrival (no one is speaking).
- **Under the hood** `shop <name>` stores the shop's place in the list, plus 1, in pstat 46 (free and not saved), sets
  the game's trigger 384 (the first of the stock shops' item triggers, which the game checks before it opens a shop)
  and calls the stock shop routine; after it, both are cleared. dw.content's wrap of the list's fill then lists the
  goods, writing each good's price into the item table, and puts the items' own prices back whenever the Buy list is
  not up (docs/GAME.md 17.11). Test builds print the state with `content shop open`.

### Building a screen: tools/mapmaker.py — built in Part 8 Phase C

`tools/mapmaker.py` builds a screen's `screen.map` and `screen.tfs`, and a `map.toml` and `script.txt` to start from,
out of a layout file: a floor, props, doors, arrivals and the places map Digimon stand. It needs Python 3.11+ with numpy, Pillow and
OpenCV (`opencv-python`), and no image model.

```
python tools/mapmaker.py build <layout.toml> <out folder> [--art <png>]   writes the folder's four files
python tools/mapmaker.py check <layout.toml> [<folder>] [--art <png>]     the same checks, nothing written
python tools/mapmaker.py guide <layout.toml> <out.png>                    the painter's guide, 768 x 640
```

- **The art.** Every new screen carries circuit-board traces in its floor, as the port's own maps do. Without `--art`
  the tool draws the screen itself: flat colours for the floor and each prop's material, sunlight and shadows, and the
  traces. To paint your own, paint over `guide`'s picture (the same scene, traces included, in the 768 x 640 frame;
  the game shows its middle 768 x 512) and pass it as `--art`. Painted art must pass the Black Market's gates: ground
  where the scene has ground (at least 75% overlap) and the traces showing (at least 3% of their pixels read as trace,
  and 15% standing out over the floor round them). Art that fails is refused with its numbers: `art.png washed out
  the circuitry (0.6% of the floor's trace pixels read as trace, under 3%): repaint it`. The gates judge the picture
  as the game will show it, cut to 255 colours.
- **The geometry is the layout's, never the art's.** Collision comes from the floor and the props; a rock you paint
  elsewhere moves no wall. Nothing can be walked behind: a cell from which a prop would hide the tamer is wall.
- **Day and night.** Every build carries three palettes, day and a dusk and a night tinted from it, as the Hidden
  Glade's file does, so `time_of_day = true` (the skeleton's) gets its dusk and night colours. With `false` the game
  loads only the day palette.
- **The traces** are laid at random on the walkable floor from `[circuit]`'s seed. The same layout gives the same
  traces, and `build` and `guide` print the layout's trace id (`traces 9709e5b152a0a31d, numpy 2.4.4`): numpy's random
  stream may change between versions, so if your painting was made over another id, paint again over a new guide.
- **The four files.** `build` writes `screen.map` and `screen.tfs` every time, and `map.toml` and `script.txt` only
  when the out folder has none, so your edits survive a rebuild.
  - `map.toml` has an `[[arrival]]` per door and arrival in slot order (arrival n is warp slot n's spawn), an
    `[[exit]]` stub per door leading to the stock village (set `to` and `arrival`), a `[save]` stub and a comment per
    spot. If the layout's doors or arrivals change, `build` warns that the kept file's `[[arrival]]`s differ; fix them
    by hand.
  - `script.txt` has an empty `section arrival` and an empty `section talk <n>` per spot, to fill in. Talking to a
    Digimon whose section is missing runs no script and is not safe (docs/GAME.md 3.9), so `build`, and `check` given
    the folder, warn of a spot whose talk id has no section in the kept file: ``WARN: .../script.txt has no
    `section talk 5` for its spot``.
- **Warned:** strip cells off the floor or the frame, or under a prop, which do not lead out (`WARN: door start: strip
  cells [88, 10] are not walkable floor ...`).
- **Refused, by name:**
  - an unknown key, a value of the wrong type, a radius of 0, or x or z outside -4999 to 4999 (the collision grid);
  - a door or arrival whose spawn, or the partner's spot behind it (200 back), is not walkable floor, or that stands
    within 2 cells of a strip;
  - a door none of whose strip cells is walkable floor;
  - a door whose strip some arrival cannot walk to without crossing another door's strip, where the tamer would warp
    out first (`door west: its strip is cut off from every arrival`);
  - a spot off the floor or on an arrival's spawn or partner cell (near an arrival is fine: talking starts nothing by
    nearness);
  - spots of more than 4 species (`spot: the spots have 5 species: at most 4 share a screen`, the game's model slots,
    docs/GAME.md 5.5);
  - slots that are not 0 to n - 1 once each;
  - art that fails the gates.

The layout, `layout.toml` (format 1). Units are the world's: 100 is one collision cell, x runs east (right on screen)
and z north (into the screen). A character stands wholly in view from about z -4000 at the bottom edge to z 1900 at
the top, about 2400 either side of x 0 at the bottom and 4100 at the top. Cells are `[row, column]`, the tz and tx of
docs/GAME.md 3.10: a cell's centre is x = (column - 50) * 100 + 50, z = (50 - row) * 100 - 50.

```toml
format = 1
name = "Mapmaker test"         # map.toml's name, at most 20 bytes
camera = "glade"               # the Hidden Glade's camera, the only one (default)

[ground]                       # the floor: the union of these (at least one)
rects = [[-2400, -4600, 2400, 1200]]        # [x0, z0, x1, z1]
ellipses = [[0, 1200, 1800, 700]]           # [x, z, radius x, radius z]

[[prop]]                       # any number; kind box, cyl or ell
kind = "box"
c = [-1000, -2400]             # its centre, [x, z]
r = [300, 250]                 # half its size [x, z] (box, ell), a cylinder's radius (cyl = a number)
y1 = 400                       # its top above the floor; y0 its base (default 0), an ell spans y0 to y1
material = "metal"             # foliage, stone, metal or wood: its colour

[[door]]                       # at least one: a way out
slot = 0                       # the warp slot, 0-9; doors and arrivals take slots 0 to n - 1 once each
name = "start"                 # its arrival's name in map.toml (default door<slot>), a-z, 0-9, _
strip = [[88, 46], [88, 47], [89, 46], [89, 47]]   # the cells that lead out ([row, column]), two deep at a wall
spawn = { x = -100, z = -3500, facing = 2048 }     # where you arrive through it; facing 0-4095, 0 faces -z, 2048 +z

[[arrival]]                    # a spawn with no door: a stock screen's exit or a script's warp leads here
name = "resume"
slot = 1
x = 0
z = -1500
facing = 0

[[spot]]                       # at most 8: a map-Digimon record, in order (record 0, 1, ...)
x = 300
z = 300
facing = 0
talk = 5                       # its talk id, 5-12, once per screen: the `section talk <n>` it runs
digimon = "stock:digimon/koromon"   # a stock Digimon; a pack one stands there by [[character]]

[circuit]
seed = 1                       # default 1
density = 14                   # bundles of traces, 4-40 (default 14; the Hidden Glade has 14, the factory 30)
```

A spot's record stands still and turns to face you; in a `fight` it has 1000 HP, 2000 MP, 200 offense, defense and
speed, 300 brains, pays 300 bits and uses its first move. `tools/testdata/mapmaker/layout.toml` is a complete layout
(two doors, an arrival, three props and a spot), and `examples/maps/` a complete pack built from one (its
`layout.toml` and the folder `build` wrote, then filled in).

## Map scripts — built in Part 8 Phase A; flags, variables and branches in Phase B; items, money, choices and music in Phase C

`maps/<name>/script.txt` is compiled when the pack loads, and a script that does not compile refuses the folder, with
the line (`content_check check` prints it; `content_check script <folder>` prints the compiled bytes as hex, then a
`warp <key>` line per map key it names). One statement a line; `#` starts a comment. The compiled script may be at most
0x4000 bytes.

| Statement | Does |
|---|---|
| `section arrival` | opens the section that runs when the screen loads |
| `section talk <5-12>` | opens the section the talking Digimon of that script number runs (its `scriptId`) |
| `say "<line>" ["<line>" ...]` | one text box of 1 to 3 lines, each at most 28 characters of `A-Z a-z 0-9` space `. , ! ? ' -` |
| `battle` | starts the fight with the talking Digimon |
| `fight <character> [<character> [<character>]]` | starts a fight against up to three of the screen's `[[character]]`s, by name (Characters and fights, above) |
| `text paid\|full\|stack\|purse "<line>" ["<line>" ["<line>"]]` | the lines of the next `reward`'s boxes in this section (1 to 3 lines each, the `say` rules): `paid` is the box after a payout (repeat it for more boxes), `full` the bag-is-full box, `stack` and `purse` the too-much-of-one-item and purse-too-full boxes. `full`, `stack` and `purse` once each; a `full` line may hold `{free}`, which prints how many free bag slots the reward needs. Without `text`, the box lines are the defaults below. A `text` with no `reward` after it in its section is refused |
| `reward flag <trigger> items <key> <n>[, <key> <n>...] [money <bits>] [speaker]` | a one-time reward: it gives every item (1 to 99 each) and, with `money`, the bits, then sets the stock trigger (0-799, as `set trigger`); nothing is given if the bag cannot take it all (with `money`, also an item stack or the purse), and a box says which. Without `money` only the bag is checked and `text stack`, `text purse` and `{free}` are refused. Default boxes: a line per item (`Got <name> x<n>!`, then `Got <bits> bits!`), three to a box; with `money` the refusals are the glade's fixed texts, without it `Your bag is full.` / `Make room and come back.`. The boxes are the narrator's, or with `speaker` the section's talking Digimon's (not in the arrival). Nothing may follow it but `end` |
| `service <name>` | hands the talk to a service the port ships (Services, below); only in a talk section, and nothing may follow it but `end` |
| `warp <map key> <arrival>` | goes to that screen. For a stock key the arrival is the stock exit number (0-255); for a pack screen it is the `name` of one of that screen's `[[arrival]]` tables (any pack's), which an unknown name refuses |
| `set flag <name>`, `clear flag <name>` | sets or clears one of the pack's flags (below) |
| `set trigger <n>`, `clear trigger <n>` | sets or clears the game's own trigger `n` (0-799, docs/GAME.md 4.8) |
| `set var <name> <n>`, `add var <name> <n>` | sets the pack variable to `n`, or adds `n` to it (a 32-bit whole number, a minus sign allowed; an unset variable counts as 0 and a sum stops at the 32-bit limits) |
| `if flag <name>`, `if not flag <name>` | runs what follows while the pack flag is set (or clear) |
| `if trigger <n>`, `if not trigger <n>` | the same for the game's trigger `n` (0-799) |
| `if var <name> <op> <n>` | the same while the variable compares true; `<op>` is one of `== != < <= > >=` |
| `if item <key> <op> <0-99>` | the same while the bag's count of that item compares true (the game counts the first bag slot holding it) |
| `if money <op> <0-999999>` | the same while the purse compares true |
| `if knows <move key>`, `if not knows <move key>` | the same while the partner has learned that pack move (`<pack>:move/<name>`, Moves), or has not; false for a move no loaded pack holds |
| `teach <move key>` | teaches the partner that pack move, as a `teach` item does. It does nothing, with no error, when the partner cannot learn it (the learner rule), already knows it, or the move is not loaded; test with `if not knows` to say so. A key no pack holds refuses the folder at load (`script.txt: unknown key`); a `stock:move/...` key is accepted and inert (it teaches nothing, and `knows` is false for it), unlike the `teach` item effect, which refuses one at load |
| `give item <key> <1-99>`, `take item <key> <1-99>` | puts that many of the item in the bag, or takes them out (a take of more than the bag holds takes all it holds) |
| `give money <1-999999>`, `take money <1-999999>` | adds bits to the purse (it stops at 999,999), or takes them (it stops at 0) |
| `choice "<row>" "<row>" ["<row>"]` | a box of 2 or 3 rows (the `say` rules) the player picks from, spoken by the tamer; each row runs its `case`, in order |
| `case <n>` | starts what row `n` runs (every row has one, `case 1` first, straight after `choice`); a case ends at the next `case` or `endchoice`, and never runs into the next. Triangle runs the last case |
| `endchoice` | closes the `choice`; a choice counts as one level of the 8 an `if` may nest |
| `shop <name>` | opens the screen's `[[shop]]` of that name, spoken by the section's Digimon (Shops on pack screens, above); only in a talk section. The script goes on when the shop closes |
| `music <font 0-33> [variant <0-10>]` | plays music font 1-33 (the numbers of map.toml's `[music] font`), and the next screen loaded plays its own (one whose `[music] font` is 0 keeps this one playing); `variant` is as `[music] variant` (default 0): 0 a day and a night track, 1 one track, 2-10 a forced stock font and track, so the font named does not play. `music 0` stops the music, with no variant |
| `else` | ends the `if`'s branch and starts the one that runs otherwise (optional, once) |
| `endif` | closes the `if`; ifs nest at most 8 deep |
| `end` | closes the section |

**`give item` on a full bag gives nothing** and sets the game's trigger 0, as the game's own scripts do (`if trigger 0`
reads it right after). `give item` then `set flag` can therefore drop the item for good; for anything that must not be
lost, use `reward`, which gives all or nothing. A box after a `choice` is the section's own speaker's again.

**`music` reads the screen's tile file again.** The game loads a music font into the buffer that holds the screen's
`screen.tfs`, and the tiles scrolled into view and the day, dusk and night palettes are taken from that buffer. So
after the font the statement has the game read `screen.tfs` again (docs/GAME.md 11.1). `music 0` loads nothing and
reads nothing.

```
section talk 7
choice "Buy meat for 100" "Sell meat for 20" "Leave"
case 1
if money < 100
say "Not enough bits."
else
give item stock:item/meat 1
if trigger 0
say "Your bag is full."
else
take money 100
say "Here is your meat."
endif
endif
case 2
if item stock:item/meat == 0
say "You have no meat."
else
take item stock:item/meat 1
give money 20
say "Thanks for the meat."
endif
case 3
say "Bye!"
endchoice
end
```

The item is given first and the bits taken only when it went in: `if trigger 0` right after the `give` is the full
bag, so a player with no room keeps the bits. A meat's own price is 50 (the disc's item row) and a shop's Sell pays
half that, 25; the talk pays 20, no more, so buying a meat anywhere and selling it here makes no bits.

The arrival of a script with a `fight` clears pstat 0xFA before its `end` (a section added in front if the script had no arrival), so a fled or won predefined fight does not leave the screen's next arrival one. A script whose every `fight` is skipped (no one in it stands) is served as if it had no fight.

Every section ends with `end`; a section may appear once, and every `if` closes with `endif` before its section's
`end`. Errors name the file, line and reason: an unknown item, map key or arrival name, an item named twice in one
reward, a line over 28 characters, a fourth line, a character with no glyph, a talk section outside 5 to 12, a section
with no `end`, an `if` with no `endif` (its line), an `else` or `endif` with no `if`, a second `else`, a ninth nested
`if`, a trigger past 799, a name that breaks the rule below, a number that is not a 32-bit whole number, an amount
outside 1-99 or bits outside 1-999999 (0-99 and 0-999999 in an `if`), a choice of 1 or of 4 rows (a box under a speaker
draws 3), a statement between `choice` and `case 1`, a `case` out of order or past the rows, a missing `case`, a
`case` or `endchoice` with no `choice` (or inside an `if` still open), a choice with no `endchoice` (its line), a
choice as the ninth level, a music font past 33 or variant past 10, a variant on `music 0`, and a `shop` in the arrival
or naming no `[[shop]]` of the screen. A `reward` ends every
path of its branch, so only `else`, `endif`, `case`, `endchoice` or `end` may follow it. In the game, a `warp`,
`reward`, `give item` or `take item` naming a pack key that has no value at that moment (no free row, an item that
cannot be bound) is skipped with a line and the rest serves (How a screen plays, above). An `if item` on such an item
counts 0: only the branch that holds then is served (`== 0`, `<= n`, and `< n` with n > 0, run the `if` branch; `>= 1`
and `> n` the `else` branch), and what the other branch holds says nothing.

**Pack flags and variables.** A flag is named per pack, by the rule for a pack variable (Pack variables, below), and
reads clear until a script sets it. It has a bit of its own, not a variable's row. It is saved in the content record
with the save, by name (`flags = ["<pack> <name> <name> ..."]`, one string per pack; a record holding one is
`format = 7`, and a card saved by an older port, which kept a set flag as a variable line holding 1, loads with its
flags), loaded with it, and cleared by a New Game or by a save that has no record entry; a pack sees only its own.
**Renaming a flag forgets it:** at the load, a name that no loaded script of its pack uses as a flag any more is
dropped, with a line (`content.save.flag_dropped`). So is renaming what a flag's default name comes from: a chest's
or a once pickup's screen folder or name, when map.toml names no `flag` (it defaults to `<folder>_<name>`). The flags of a pack that is not installed
are kept and written again by the next save, and so are those of a pack with a map refused at load that its loaded
maps do not name (a broken script never loses a player's flags). A save state made with another pack set treats the flag bits as it treats
the variable rows: content the current packs lack is not restored. One name cannot be both a
flag and a variable in one pack: the folder whose script names it second is refused, with both places (`"x" is a
variable here and a flag at maps/a/script.txt line 2`; an item's `set_var` counts as a variable). The game's own
triggers stay usable by number, so the shipped screens keep theirs.

Room is checked when the pack loads, never in play, so a `set flag` always finds its bit, a `set var` its row, and a
one-time reward behind a flag never pays twice. Flags and variables are counted apart:
- **Flags:** at most **4,096 in all**, across every pack, in load order. Scripts' flags that would take the count past
  4,096 refuse the maps of that pack (`<pack>/maps: the scripts loaded before it use 4096 flag names, and its scripts'
  1 more would make 4097: at most 4096 in all, so its maps are refused`). A pack may have as many of them as fit.
- **Variables:** rows are taken first come in play, so every pack's items' `set_var` names (its overrides' included,
  at most 32 a pack) are counted first, whichever pack loads first; then each pack's scripts add their own variable
  names, in load order. More than 32 in one pack's scripts and items refuses that pack's maps (`<pack>/maps: the
  pack's scripts and items use 33 variable names: a pack has at most 32, so its maps are refused`); scripts' names
  that would take the count past 128 refuse the maps of that pack (`<pack>/maps: every pack's items and the scripts
  loaded before it use 128 variable names, and its scripts' 1 more would make 129: at most 128 in all, so its maps are
  refused`). An item-only pack loading last still takes its rows before any script's.

A pack whose maps are refused still has its items, and their names still count.

**How they run** (for the curious): each flag name, and each distinct variable test or action, is one entry of a
table built when the packs load, in load order, then folder, then line order; the script names entry `i` as the
trigger `0x8000 + i`, which the port answers itself (docs/GAME.md 4.8). The same packs always build the same table, so
a script compiles to the same bytes every time; more than 32767 entries in all refuses the map that would pass it.
`content_check script <folder> --packs <packs-dir>` uses the packs' table (the folder's own pack's when it is one of
their maps). The flags' bits are numbered in the same order, so the same packs give each flag the same bit. The debug
command `content flag <pack> <name>` prints a flag, 1 or 0 (`content var get` and `set` reach a flag's bit too).

The Hidden Glade's `script.txt` (`tools/gen_newmap.py` writes it). Until Part 9 Phase C it compiled to the bytes the
glade shipped with before it was a folder. Since then its haul pays the Bramble Disk too, the win path sets the flag
`boss_disk` while the haul is unpaid, and the arrival gives the disk to a save that took the haul before it held one
(trigger 0 set before the `give` and tested after it: still set means the bag was full):

```
section arrival
if trigger 630
if not flag boss_disk
set trigger 0
give item dw.moves:item/bramble_snare_disk 1
if trigger 0
say "A Tech Disk was left here." "Your bag is full." "Make room and come back."
else
set flag boss_disk
say "A Tech Disk was left here." "Got Bramble Disk x1!"
endif
endif
endif
end

section talk 5
say "So you found my glade." "Show me your strength!"
battle
if not trigger 630
set flag boss_disk
endif
text paid "Got Off. Chip x5!" "Got Def. Chip x5!" "Got Brain Chip x5!"
text paid "Got Quick Chip x5!" "Got HP Chip x5!" "Got MP Chip x5!"
text paid "Got sup.recovery x5!" "Got Sup.restore x5!" "Got Bramble Disk x1!"
text paid "Got 60000 bits!"
reward flag 630 items stock:item/off__chip 5, stock:item/def__chip 5, stock:item/brain_chip 5, stock:item/quick_chip 5, stock:item/hp_chip 5, stock:item/mp_chip 5, stock:item/sup_recovery 5, stock:item/sup_restore 5, dw.moves:item/bramble_snare_disk 1 money 60000
end
```

### Services — built in Part 8 Phase B

A service is a talk the port ships, which any pack screen's talking Digimon can run by name: `service <name>` in a
`talk` section hands the rest of the talk to it, spoken by that Digimon. It is always there, whatever features are on,
and it works the same in every pack. There is one:

| Name | Does |
|---|---|
| `market_evolution` | the Black Market's evolution sale. The seller offers the partner's next level at a price set by its present one (a Fresh partner 2,000 bits; In-Training 10,000 bits and 3 small recoveries; Rookie 50,000 bits, 5 medium recoveries and 3 MP floppies; Champion 250,000 bits and one each of stock items 23-28), then lists every species of the next level the running setup can raise, but for a few the generator keeps off the list (three a page and More); a pick is confirmed, paid, and the partner evolves once the talk is over, as natural evolution does (full gains, the Tamer level, +96 hours of life). An Ultimate, a Sukamon and a partner with nothing at the next level are refused; a talk with too little money or a missing item takes nothing. |

```
section talk 7
service market_evolution
end
```

The Black Market's back room reaches it through a choice menu (Part 9 Phase C): MetalEtemon's talk is `Evolve`, the
service, then the Tech Disk shelf (Shops on pack screens) and `Leave`. Inside a `choice` or an `if`, `service` ends that path: what
follows it must close it (`case`, `endchoice`, `else`, `endif`) or be `end`.

```
section talk 6
choice "Evolve" "Tech Disks" "Leave"
case 1
service market_evolution
case 2
shop disks
case 3
endchoice
end
```

`content_check` refuses an unknown name (`unknown service nope (the one service is market_evolution)`), a `service` in
the arrival (no one is speaking), and any statement after it (`a service leaves the script`). The script it runs is
the port's (`content_check service-script <talk>` prints it as hex); its text comes from the player's disc through the
game's own name codes, so a pack ships none of it. Under the hood the statement stores the talk section's number in
pstat 45 and jumps to script 252, which dw.content serves (docs/INTERNALS.md 3.5).

## Tools — built in Part 1

- `content_check check <packs folder> [--disc <image.bin>]`: loads every pack with the game's own loader, and prints
  what it refuses and which overrides conflict; the mod report goes to the error stream, with each Digimon's chart
  placement (`[chart]`). A pack that passes it loads in the game: the game runs the same loader.
- **The disc.** Stock keys are made from your Digimon World (USA) disc image (the `.bin`), so they match your game.
  `--disc` names it; without it `content_check` uses `../disc/Digimon World (USA).bin` from the folder holding
  `content_check` (in the repo, `build-debug/../disc/`) when that file exists. With no disc it uses the USA name list
  committed in `content/content_stock_names.inc` (the appendix), and says
  `using the committed USA name list (no disc)` on the error stream and in the report.
- `content_check schema <type>`: the JSON Schema for `pack`, `digimon`, `item`, `map` or `move`.
- `content_check new <folder> <pack-id>`: a template pack with one complete Digimon, one item and one move.
- `content_check efe-lists [--disc <image.bin>]`: each stock move 0-57 with the effect types its effect's species
  lists hold, the lists the learner rule reads (Moves); `unknown` with no disc.
- `content_check stock-keys [--disc <image.bin>]`: prints every stock key, from the disc or the committed list as
  above: the appendix below, word for word (Digimon, moves, items and models). `tools/gen_stock_keys.py` refreshes the
  committed list from a disc.
- `tools/verify_items.py` runs items in the game (the bag, the shop, the Item Keeper, icons, saves); it needs a
  debug build with `DW_TEST_HOOKS` (DEVELOPING.md) and is how the Items section was checked. `tools/verify_item_effects.py`
  does the same for using them (one mode per effect, the refusal, the use gate and stock overrides; its docstring lists
  them).
- **The mod report** in the game lists every pack, its contents, overrides and conflicts, and what was refused and why.
  It is readable from the launcher's log and the debug harness.
- Hot reload while the game runs is not built. Nothing here rules it out: everything is rebuilt from files.

## The example pack

`content_check new <folder> example` writes exactly these four files, and the item's icon.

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

# Stock move ids or move keys. With the finisher, 16 at most. A move plays the model's animation for its
# slot here, so with a stock model keep that Digimon's order: these are Agumon's.
moves = [2, 0, 4, 5, 3, 43, 41]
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
favorite_food = 0             # a stock item id (a pack item cannot be a favourite food)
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
icon = "stock:texture/agumon" # a .tim file in this folder, or a stock Digimon's chart icon (stock 1-61)
hidden = false                # true: left off the evolution chart
```

`example/items/example/item.toml`, with `icon.tim` beside it (a made-up 16 x 16 tile, no game data):

```toml
# One item. The folder name is its key: example:item/example
# docs/CONTENT.md explains every field.
format = 1

name = "Example Gem"                          # at most 19 bytes and 96 px in the game's font
description = "An item of the example pack."  # at most 47 bytes and 244 px
price = 100                                   # at a shop; 0 to 999999
merit_price = 0                               # in merit points; 0 to 65535
use = "both"                                  # where it is used: field, battle, both or none
droppable = true                              # false: it cannot be thrown away
sort = "heal"                                 # heal, cure, food, disk, evolution or misc
icon = "icon.tim"                             # a 16 x 16 4-bit TIM with one 16-colour CLUT row

# What using it does, in order: at most 16 effects (docs/CONTENT.md lists every type and field).
[[effect]]
type = "heal"
hp = 500                                      # 0 to 9999
```

`example/moves/example/move.toml`:

```toml
# One move. The folder name is its key: example:move/example
# docs/CONTENT.md explains every field.
format = 1

name = "Frost Spit"                   # at most 16 bytes in the game's font
element = "ice"                       # fire, battle, air, earth, ice, mech, filth
animation = "stock:move/spit_fire"    # the stock move whose animation a stock-model Digimon plays for it
effect = "stock:move/winter_blast"    # the effect it plays: any stock move's, or a .efe file here; omitted: the animation's
learn = [0, 0, 0]                     # battle learning chances, 0 to 100 each; 0: not learnable in battle
# learners = ["stock:digimon/agumon"] # narrows who can learn it; omitted: everyone the rule allows

[numbers]
distance = 360000                     # the squared reach
power = 140                           # 0 to 9999
mp = 20                               # the MP cost / 3
iframes = 1
range = 3                             # 1 to 3
status = 3
accuracy = 90
status_chance = 20
flags = 2
```

### A Digimon with a model of its own — built in Part 3

A model file draws once it has a `skeleton`, and its moves hit once it has an `effect_type`. The values below are made
up: write your model's own bones (one pair per bone, in the order its animations move them) and its own move list (a
move plays the model's animation `0x2E +` its slot).

`my.pack/digimon/filemon/digimon.toml`, beside its `model.mmd` and `texture.tim`:

```toml
format = 1

name = "Filemon"
level = "rookie"
type = "data"
special = ["earth"]
radius = 90
height = 260
weight = 25
drop_item = 0
drop_chance = 0

moves = [3, 2, 0, 5]
finisher = 59

model = "model.mmd"           # at most 100,352 B
skeleton = [[0, -1], [1, 0], [2, 1], [3, 1], [-1, 0], [4, 4], [5, 4]]   # [object, parent] per bone, 34 at most
effect_type = "stock:digimon/agumon"   # its moves use Agumon's effect tables
texture = "texture.tim"       # one ALLTIM row
voice = "stock:voice/agumon"

[raise]
hunger_hours = [8, 13, 19]
energy_cap = 30
energy_threshold = 15
energy_usage = 5
poop_timer = 24
poop_size = 6
favorite_food = 0
sleep_cycle = 2
favored_region = 1
training_type = 0
view_x = 0
view_y = 100
view_z = -400

[training_anims]
offense = 46
offense_hit_frame = 10
mp = 47
mp_hit_frame = 10

[evolution]
from = ["stock:digimon/koromon"]

[evolution.requirements]
weight = 25
```

## The test pack: a modded Digimon, end to end — built in Part 1

The port's own test pack, `packs/dw.test` in the repo, is the worked example of a pack Digimon that loads, evolves in
and out, fights and saves. It holds no game data: its model, texture and voice are stock keys, and its move list is
Agumon's, in Agumon's order. It is a debug tool: `tools/verify_content.py` copies it into a debug build's
`mods/packs/` for one run and removes it after, and no package ships it (`tools/verify_setup_package.py` fails a
package that carries any packs folder, or a test pack holding anything but stock keys).

`dw.test/pack.toml`:

```toml
# The port's test pack (docs/CONTENT.md; tools/verify_content.py copies it into <game folder>/mods/packs for its runs).
# It holds no game data: every asset is a stock key. Debug builds only.
format = 1
id = "dw.test"
name = "Test pack"
version = "1.0.0"
author = "DigimonWorldVanilla"
content_system = "1.0"
load_after = []
```

`dw.test/digimon/tester/digimon.toml`:

```toml
# dw.test:digimon/tester -- a Rookie of the test pack. It borrows Agumon's model, texture, voice and move list by key
# and id, evolves from Koromon and into Greymon. Its stats, raise, training and gains numbers are made up.
format = 1

name = "Tester"
level = "rookie"
type = "vaccine"
special = ["fire", "battle"]
radius = 90
height = 240
weight = 20
lifespan = 360
drop_item = "dw.test:item/tonic"  # a pack item: it pins the tonic only while the tester is bound
drop_chance = 25

# Agumon's move list in Agumon's order: an equipped move plays the model's animation 0x2E + its slot in this list,
# so with a borrowed model each slot must be the lender's (the finisher lands on slot 7, Agumon's finisher animation).
moves = [2, 0, 4, 5, 3, 43, 41]
finisher = 59

model = "stock:model/agum"
texture = "stock:texture/agumon"
voice = "stock:voice/agumon"

egg = false
starter = false

[stats]
hp = 900
mp = 700
off = 90
def = 70
speed = 80
brains = 60

[raise]
hunger_hours = [8, 13, 19]
energy_cap = 32
energy_threshold = 16
energy_usage = 6
poop_timer = 30
poop_size = 7
favorite_food = 1
sleep_cycle = 3
favored_region = 2
training_type = 1
view_x = 10
view_y = 110
view_z = -410
item_take_distance = 12

[training_anims]
offense = 47
offense_hit_frame = 11
mp = 48
mp_hit_frame = 12

[evolution]
from = ["stock:digimon/koromon"]
into = ["stock:digimon/greymon"]

# Reachable in a test: as a Rookie target its six stats are flags (each may be the highest), care mistakes are a
# minimum of 0 and discipline 0 is always met, so a Koromon weighing 45-55 at the decision hour scores all four groups.
# Agumon and Gabumon want 10-20, so at that weight neither can score more than three; with the Expanded Roster on,
# ToyAgumon wants 49-59 and wins a tie (it comes first), so a test weighs Koromon 45-48.
[evolution.requirements]
previous_form = "stock:digimon/koromon"
hp = 1
mp = 1
off = 1
def = 1
speed = 1
brains = 1
care_mistakes = 0
weight = 50
discipline = 0

[gains]
hp = 1100
mp = 900
off = 110
def = 90
speed = 100
brains = 80

[chart]
hidden = false
```

What the port proves with it, in the running game (`tools/verify_content.py <mode>`, each with the Expanded Roster off
and on):

| Mode | What it shows |
|---|---|
| `load` | The mod report lists `dw.test:digimon/tester`, no problem, no refusal. |
| `bad_folder` | A second folder whose `moves` names an unknown move is refused with its file and field (`dw.test/digimon/broken/digimon.toml:moves[1]: unknown key 'stock:move/nope'`); the tester still loads and takes a slot. |
| `evolve_in` | A Koromon partner whose stats meet the tester's requirements reaches the decision hour. The game's own chooser picks the tester, gives it a slot, and plays the evolution scene to its end. The partner is then the tester: Agumon's model, the name "Tester", and the game runs on. |
| `evolve_out` | The tester, its stats shaped to Greymon's requirements, evolves into Greymon by the game's own chooser. The old model breaks into shards inside the port's own scratch, Greymon's model loads, and the next map frees the tester's slot. |
| `fight` | The tester fights in a stock battle room: all seven moves and the finisher play, the enemy falls, and the player has control again. The battle banner shows the model lender's name (Agumon's): the banner draws katakana (Assets). |
| `save_load`, `missing_pack`, `versus` | Saving and loading it, a save that needs a pack that is gone, and a Battle Mode registration of it (Saves). |
| `roster_parity` | With the Expanded Roster on and the pack installed, every roster and stock Digimon keeps its rows, and the roster's own evolution check passes. |

**Its items** (Part 7). Beside the gem (Items, above: no effects, never used), twelve items each hold what one
`tools/verify_item_effects.py` mode uses, with a synthetic icon:

| Item | `use` | Effects | Mode |
|---|---|---|---|
| `tonic` | both | heal 700 HP, 300 MP | `heal`, `gate` |
| `antidote` | battle | cure `status` | `cure`, `gate` |
| `salve` | field | cure `injury` and `sickness` | `cure`, `gate` |
| `phoenix` | both | revive `"full"` | `revive` |
| `chip` | field | stat: offense +30, max HP +200 | `stat`, `gate` |
| `brace` | both | stat: defense +40, then heal 500 HP | `stat` |
| `token` | both | set_var `tokens_used`, add 1 | `set_var` |
| `snack` | field | food: energy 20, weight 2, happiness 5, discipline -1, tiredness -5, lifetime 1, `refuse_when_full` | `food`, `refuse` |
| `bun` | field | food: energy 20 | `food` |
| `evo_greymon` | field | evolve into Greymon, from Agumon | `evolve` |
| `evo_tester` | field | evolve into the tester (no `from`: one level up) | `evolve` |
| `frost_disk` | field | teach `dw.test:move/frost_spit` (Part 9 Phase B) | `teach`, `teach_refused` |

**Its move** (Part 9 Phase A). `dw.test/moves/frost_spit/move.toml` is the move `tools/verify_moves.py` teaches the
partner (`content move teach`), equips on page 2 and fights with; the modes that need more moves write them into a
copy of the pack at run time, and an effect file a mode needs is built from your disc then, never committed:

```toml
# One move: Spit Fire's animation with Winter Blast's effect. The folder name is its key: dw.test:move/frost_spit
format = 1

name = "Frost Spit"
element = "ice"
animation = "stock:move/spit_fire"
effect = "stock:move/winter_blast"

[numbers]
distance = 360000
power = 140
mp = 20
iframes = 1
range = 3
status = 3
accuracy = 90
status_chance = 20
flags = 2
```

## Appendix: stock keys — built in Part 1

Generated by `content_check stock-keys` from the USA disc's names (`tools/gen_stock_keys.py` keeps a
copy in `content/content_stock_names.inc`). Every Digimon key name also names its texture and voice:
`stock:texture/<name>` is its row of ALLTIM, as `loadDigimonTexture` reads it, and `stock:voice/<name>`
the voice the game gives it.

### Digimon

| Id | Key |
|---|---|
| 0 | `stock:digimon/main_character` |
| 1 | `stock:digimon/botamon` |
| 2 | `stock:digimon/koromon` |
| 3 | `stock:digimon/agumon` |
| 4 | `stock:digimon/betamon` |
| 5 | `stock:digimon/greymon` |
| 6 | `stock:digimon/devimon` |
| 7 | `stock:digimon/airdramon` |
| 8 | `stock:digimon/tyrannomon` |
| 9 | `stock:digimon/meramon` |
| 10 | `stock:digimon/seadramon` |
| 11 | `stock:digimon/numemon` |
| 12 | `stock:digimon/metalgreymon` |
| 13 | `stock:digimon/mamemon` |
| 14 | `stock:digimon/monzaemon` |
| 15 | `stock:digimon/punimon` |
| 16 | `stock:digimon/tsunomon` |
| 17 | `stock:digimon/gabumon` |
| 18 | `stock:digimon/elecmon` |
| 19 | `stock:digimon/kabuterimon` |
| 20 | `stock:digimon/angemon` |
| 21 | `stock:digimon/birdramon` |
| 22 | `stock:digimon/garurumon` |
| 23 | `stock:digimon/frigimon` |
| 24 | `stock:digimon/whamon` |
| 25 | `stock:digimon/vegiemon` |
| 26 | `stock:digimon/skullgreymon` |
| 27 | `stock:digimon/metalmamemon` |
| 28 | `stock:digimon/vademon` |
| 29 | `stock:digimon/poyomon` |
| 30 | `stock:digimon/tokomon` |
| 31 | `stock:digimon/patamon` |
| 32 | `stock:digimon/kunemon` |
| 33 | `stock:digimon/unimon` |
| 34 | `stock:digimon/ogremon` |
| 35 | `stock:digimon/shellmon` |
| 36 | `stock:digimon/centarumon` |
| 37 | `stock:digimon/bakemon` |
| 38 | `stock:digimon/drimogemon` |
| 39 | `stock:digimon/sukamon` |
| 40 | `stock:digimon/andromon` |
| 41 | `stock:digimon/giromon` |
| 42 | `stock:digimon/etemon` |
| 43 | `stock:digimon/yuramon` |
| 44 | `stock:digimon/tanemon` |
| 45 | `stock:digimon/biyomon` |
| 46 | `stock:digimon/palmon` |
| 47 | `stock:digimon/monochromon` |
| 48 | `stock:digimon/leomon` |
| 49 | `stock:digimon/coelamon` |
| 50 | `stock:digimon/kokatorimon` |
| 51 | `stock:digimon/kuwagamon` |
| 52 | `stock:digimon/mojyamon` |
| 53 | `stock:digimon/nanimon` |
| 54 | `stock:digimon/megadramon` |
| 55 | `stock:digimon/piximon` |
| 56 | `stock:digimon/digitamamon` |
| 57 | `stock:digimon/penguinmon` |
| 58 | `stock:digimon/ninjamon` |
| 59 | `stock:digimon/phoenixmon` |
| 60 | `stock:digimon/h_kabuterimon` |
| 61 | `stock:digimon/megaseadramon` |
| 62 | `stock:digimon/weregarurumon` |
| 63 | `stock:digimon/panjyamon` |
| 64 | `stock:digimon/gigadramon` |
| 65 | `stock:digimon/metaletemon` |
| 66 | `stock:digimon/myotismon` |
| 67 | `stock:digimon/yanmamon` |
| 68 | `stock:digimon/gotsumon` |
| 69 | `stock:digimon/flarerizamon` |
| 70 | `stock:digimon/warumonzaemon` |
| 71 | `stock:digimon/snowagumon` |
| 72 | `stock:digimon/hyogamon` |
| 73 | `stock:digimon/platinumsukamon` |
| 74 | `stock:digimon/dokunemon` |
| 75 | `stock:digimon/shimaunimon` |
| 76 | `stock:digimon/tankmon` |
| 77 | `stock:digimon/redvegiemon` |
| 78 | `stock:digimon/j_mojyamon` |
| 79 | `stock:digimon/nisedrimogemon` |
| 80 | `stock:digimon/goburimon` |
| 81 | `stock:digimon/mudfrigimon` |
| 82 | `stock:digimon/psychemon` |
| 83 | `stock:digimon/modokibetamon` |
| 84 | `stock:digimon/toyagumon` |
| 85 | `stock:digimon/piddomon` |
| 86 | `stock:digimon/aruraumon` |
| 87 | `stock:digimon/geremon` |
| 88 | `stock:digimon/vermilimon` |
| 89 | `stock:digimon/fugamon` |
| 90 | `stock:digimon/tekkamon` |
| 91 | `stock:digimon/morishellmon` |
| 92 | `stock:digimon/guardromon` |
| 93 | `stock:digimon/muchomon` |
| 94 | `stock:digimon/icemon` |
| 95 | `stock:digimon/akatorimon` |
| 96 | `stock:digimon/tsukaimon` |
| 97 | `stock:digimon/sharmamon` |
| 98 | `stock:digimon/clearagumon` |
| 99 | `stock:digimon/weedmon` |
| 100 | `stock:digimon/icedevimon` |
| 101 | `stock:digimon/darkrizamon` |
| 102 | `stock:digimon/sandyanmamon` |
| 103 | `stock:digimon/snowgoburimon` |
| 104 | `stock:digimon/bluemeramon` |
| 105 | `stock:digimon/gururumon` |
| 106 | `stock:digimon/saberdramon` |
| 107 | `stock:digimon/soulmon` |
| 108 | `stock:digimon/rockmon` |
| 109 | `stock:digimon/otamamon` |
| 110 | `stock:digimon/gekomon` |
| 111 | `stock:digimon/tentomon` |
| 112 | `stock:digimon/waruseadramon` |
| 113 | `stock:digimon/meteormon` |
| 114 | `stock:digimon/_114` |
| 115 | `stock:digimon/machinedramon` |
| 116 | `stock:digimon/analogman` |
| 117 | `stock:digimon/jijimon` |
| 118 | `stock:digimon/market_manager` |
| 119 | `stock:digimon/shogungekomon` |
| 120 | `stock:digimon/king_of_sukamon` |
| 121 | `stock:digimon/cherrymon` |
| 122 | `stock:digimon/hagurumon` |
| 123 | `stock:digimon/tinmon` |
| 124 | `stock:digimon/master_tyrannomon` |
| 125 | `stock:digimon/goburimon_125` |
| 126 | `stock:digimon/brachiomon` |
| 127 | `stock:digimon/demimeramon` |
| 128 | `stock:digimon/betamon_128` |
| 129 | `stock:digimon/greymon_129` |
| 130 | `stock:digimon/devimon_130` |
| 131 | `stock:digimon/airdramon_131` |
| 132 | `stock:digimon/tyrannomon_132` |
| 133 | `stock:digimon/meramon_133` |
| 134 | `stock:digimon/seadramon_134` |
| 135 | `stock:digimon/numemon_135` |
| 136 | `stock:digimon/metalgreymon_136` |
| 137 | `stock:digimon/mamemon_137` |
| 138 | `stock:digimon/monzaemon_138` |
| 139 | `stock:digimon/gabumon_139` |
| 140 | `stock:digimon/elecmon_140` |
| 141 | `stock:digimon/kabuterimon_141` |
| 142 | `stock:digimon/angemon_142` |
| 143 | `stock:digimon/birdramon_143` |
| 144 | `stock:digimon/garurumon_144` |
| 145 | `stock:digimon/frigimon_145` |
| 146 | `stock:digimon/whamon_146` |
| 147 | `stock:digimon/vegiemon_147` |
| 148 | `stock:digimon/skullgreymon_148` |
| 149 | `stock:digimon/metalgreymon_149` |
| 150 | `stock:digimon/vademon_150` |
| 151 | `stock:digimon/patamon_151` |
| 152 | `stock:digimon/kunemon_152` |
| 153 | `stock:digimon/unimon_153` |
| 154 | `stock:digimon/ogremon_154` |
| 155 | `stock:digimon/shellmon_155` |
| 156 | `stock:digimon/centarumon_156` |
| 157 | `stock:digimon/bakemon_157` |
| 158 | `stock:digimon/drimogemon_158` |
| 159 | `stock:digimon/sukamon_159` |
| 160 | `stock:digimon/andromon_160` |
| 161 | `stock:digimon/giromon_161` |
| 162 | `stock:digimon/etemon_162` |
| 163 | `stock:digimon/biyomon_163` |
| 164 | `stock:digimon/palmon_164` |
| 165 | `stock:digimon/monochromon_165` |
| 166 | `stock:digimon/leomon_166` |
| 167 | `stock:digimon/coelamon_167` |
| 168 | `stock:digimon/kokatorimon_168` |
| 169 | `stock:digimon/kuwagamon_169` |
| 170 | `stock:digimon/mojyamon_170` |
| 171 | `stock:digimon/nanimon_171` |
| 172 | `stock:digimon/megadramon_172` |
| 173 | `stock:digimon/piximon_173` |
| 174 | `stock:digimon/digitamamon_174` |
| 175 | `stock:digimon/ninjamon_175` |
| 176 | `stock:digimon/penguinmon_176` |
| 177 | `stock:digimon/myotismon_177` |
| 178 | `stock:digimon/greymon_178` |
| 179 | `stock:digimon/metalgreymon_179` |

### Moves

| Id | Key |
|---|---|
| 0 | `stock:move/fire_tower` |
| 1 | `stock:move/prominence_beam` |
| 2 | `stock:move/spit_fire` |
| 3 | `stock:move/red_inferno` |
| 4 | `stock:move/magma_bomb` |
| 5 | `stock:move/heat_laser` |
| 6 | `stock:move/inifinity_burn` |
| 7 | `stock:move/meltdown` |
| 8 | `stock:move/thunder_justice` |
| 9 | `stock:move/spinning_shot` |
| 10 | `stock:move/electric_cloud` |
| 11 | `stock:move/megalo_spark` |
| 12 | `stock:move/static_elect` |
| 13 | `stock:move/wind_cutter` |
| 14 | `stock:move/confused_storm` |
| 15 | `stock:move/hurricane` |
| 16 | `stock:move/giga_freeze` |
| 17 | `stock:move/ice_statue` |
| 18 | `stock:move/winter_blast` |
| 19 | `stock:move/ice_needle` |
| 20 | `stock:move/water_blit` |
| 21 | `stock:move/aqua_magic` |
| 22 | `stock:move/aurora_freeze` |
| 23 | `stock:move/tear_drop` |
| 24 | `stock:move/power_crane` |
| 25 | `stock:move/all_range_beam` |
| 26 | `stock:move/metal_sprinter` |
| 27 | `stock:move/pulse_laser` |
| 28 | `stock:move/delete_program` |
| 29 | `stock:move/dg_dimension` |
| 30 | `stock:move/full_potential` |
| 31 | `stock:move/reverse_prog` |
| 32 | `stock:move/poison_powder` |
| 33 | `stock:move/bug` |
| 34 | `stock:move/mass_morph` |
| 35 | `stock:move/insect_plague` |
| 36 | `stock:move/charm_perfume` |
| 37 | `stock:move/poison_claw` |
| 38 | `stock:move/danger_sting` |
| 39 | `stock:move/green_trap` |
| 40 | `stock:move/tremar` |
| 41 | `stock:move/muscle_charge` |
| 42 | `stock:move/war_cry` |
| 43 | `stock:move/sonic_jab` |
| 44 | `stock:move/dynamite_kick` |
| 45 | `stock:move/counter` |
| 46 | `stock:move/megaton_punch` |
| 47 | `stock:move/buster_dive` |
| 48 | `stock:move/dynamite_kick_48` |
| 49 | `stock:move/odor_spray` |
| 50 | `stock:move/poop_spd_toss` |
| 51 | `stock:move/big_poop_toss` |
| 52 | `stock:move/big_rnd_toss` |
| 53 | `stock:move/poop_rnd_toss` |
| 54 | `stock:move/rnd_spd_toss` |
| 55 | `stock:move/horizontal_kick` |
| 56 | `stock:move/ult_poop_hell` |
| 57 | `stock:move/horizontal_kick_57` |
| 58 | `stock:move/blaze_blast` |
| 59 | `stock:move/pepper_breath` |
| 60 | `stock:move/lovely_attack` |
| 61 | `stock:move/fireball` |
| 62 | `stock:move/death_claw` |
| 63 | `stock:move/mega_flame` |
| 64 | `stock:move/howling_blaster` |
| 65 | `stock:move/party_time` |
| 66 | `stock:move/electric_shock` |
| 67 | `stock:move/abduction_beam` |
| 68 | `stock:move/smiley_bomb` |
| 69 | `stock:move/spnning_needle` |
| 70 | `stock:move/spiral_twister` |
| 71 | `stock:move/boom_bubble` |
| 72 | `stock:move/sweet_breath` |
| 73 | `stock:move/bit_bomb` |
| 74 | `stock:move/deadly_bomb` |
| 75 | `stock:move/drill_spin` |
| 76 | `stock:move/electric_thread` |
| 77 | `stock:move/energy_bomb` |
| 78 | `stock:move/genoside_attack` |
| 79 | `stock:move/giga_scissor_claw` |
| 80 | `stock:move/dark_shot` |
| 81 | `stock:move/pummel_whack` |
| 82 | `stock:move/hand_of_fate` |
| 83 | `stock:move/dark_claw` |
| 84 | `stock:move/aerial_attack` |
| 85 | `stock:move/bone_boomerang` |
| 86 | `stock:move/solar_ray` |
| 87 | `stock:move/hydro_pressure` |
| 88 | `stock:move/ice_blast` |
| 89 | `stock:move/iga_school_knife_throw` |
| 90 | `stock:move/blasting_spout` |
| 91 | `stock:move/fist_of_the_beast_king` |
| 92 | `stock:move/dark_network___concert_crush` |
| 93 | `stock:move/electro_shocker` |
| 94 | `stock:move/meteor_wing` |
| 95 | `stock:move/super_slap` |
| 96 | `stock:move/nightmare_syndromer` |
| 97 | `stock:move/frozen_fire_shot` |
| 98 | `stock:move/poison_ivy` |
| 99 | `stock:move/blue_blaster` |
| 100 | `stock:move/scissor_claw` |
| 101 | `stock:move/super_thunder_strike` |
| 102 | `stock:move/spiral_sword` |
| 103 | `stock:move/variable_darts` |
| 104 | `stock:move/volcanic_strike` |
| 105 | `stock:move/subzero_ice_punch` |
| 106 | `stock:move/infinity_cannon` |
| 107 | `stock:move/party_time_107` |
| 108 | `stock:move/party_time_108` |
| 109 | `stock:move/crimson_flare` |
| 110 | `stock:move/glacial_blast` |
| 111 | `stock:move/mail_strome` |
| 112 | `stock:move/high_electro_shocker` |
| 113 | `stock:move/bubble` |
| 114 | `stock:move/bubble_114` |
| 115 | `stock:move/bubble_115` |
| 116 | `stock:move/bubble_116` |
| 117 | `stock:move/bubble_117` |
| 118 | `stock:move/bubble_118` |
| 119 | `stock:move/bubble_119` |
| 120 | `stock:move/bubble_120` |
| 121 | `stock:move/_121` |

### Items

| Id | Key |
|---|---|
| 0 | `stock:item/sm_recovery` |
| 1 | `stock:item/med_recovery` |
| 2 | `stock:item/lrg_recovery` |
| 3 | `stock:item/sup_recovery` |
| 4 | `stock:item/mp_floppy` |
| 5 | `stock:item/medium_mp` |
| 6 | `stock:item/large_mp` |
| 7 | `stock:item/double_flop` |
| 8 | `stock:item/various` |
| 9 | `stock:item/omnipotent` |
| 10 | `stock:item/protection` |
| 11 | `stock:item/restore` |
| 12 | `stock:item/sup_restore` |
| 13 | `stock:item/bandage` |
| 14 | `stock:item/medicine` |
| 15 | `stock:item/off__disk` |
| 16 | `stock:item/def__disk` |
| 17 | `stock:item/hispeed_dsk` |
| 18 | `stock:item/omni_disk` |
| 19 | `stock:item/s_off_disk` |
| 20 | `stock:item/s_def_disk` |
| 21 | `stock:item/s_speed_disk` |
| 22 | `stock:item/auto_pilot` |
| 23 | `stock:item/off__chip` |
| 24 | `stock:item/def__chip` |
| 25 | `stock:item/brain_chip` |
| 26 | `stock:item/quick_chip` |
| 27 | `stock:item/hp_chip` |
| 28 | `stock:item/mp_chip` |
| 29 | `stock:item/dv_chip_a` |
| 30 | `stock:item/dv_chip_d` |
| 31 | `stock:item/dv_chip_e` |
| 32 | `stock:item/port__potty` |
| 33 | `stock:item/trn__manual` |
| 34 | `stock:item/rest_pillow` |
| 35 | `stock:item/enemy_repel` |
| 36 | `stock:item/enemy_bell` |
| 37 | `stock:item/health_shoe` |
| 38 | `stock:item/meat` |
| 39 | `stock:item/giant_meat` |
| 40 | `stock:item/sirloin` |
| 41 | `stock:item/supercarrot` |
| 42 | `stock:item/hawk_radish` |
| 43 | `stock:item/spiny_green` |
| 44 | `stock:item/digimushrm` |
| 45 | `stock:item/ice_mushrm` |
| 46 | `stock:item/deluxmushrm` |
| 47 | `stock:item/digipine` |
| 48 | `stock:item/blue_apple` |
| 49 | `stock:item/red_berry` |
| 50 | `stock:item/gold_acorn` |
| 51 | `stock:item/big_berry` |
| 52 | `stock:item/sweet_nut` |
| 53 | `stock:item/super_veggy` |
| 54 | `stock:item/pricklypear` |
| 55 | `stock:item/orange_bana` |
| 56 | `stock:item/power_fruit` |
| 57 | `stock:item/power_ice` |
| 58 | `stock:item/speed_leaf` |
| 59 | `stock:item/sage_fruit` |
| 60 | `stock:item/muscle_yam` |
| 61 | `stock:item/calm_berry` |
| 62 | `stock:item/digianchovy` |
| 63 | `stock:item/digisnapper` |
| 64 | `stock:item/digitrout` |
| 65 | `stock:item/black_trout` |
| 66 | `stock:item/digicatfish` |
| 67 | `stock:item/digiseabass` |
| 68 | `stock:item/moldy_meat` |
| 69 | `stock:item/happymushrm` |
| 70 | `stock:item/chain_melon` |
| 71 | `stock:item/grey_claws` |
| 72 | `stock:item/fireball` |
| 73 | `stock:item/flamingwing` |
| 74 | `stock:item/iron_hoof` |
| 75 | `stock:item/mono_stone` |
| 76 | `stock:item/steel_drill` |
| 77 | `stock:item/white_fang` |
| 78 | `stock:item/black_wing` |
| 79 | `stock:item/spike_club` |
| 80 | `stock:item/flamingmane` |
| 81 | `stock:item/white_wing` |
| 82 | `stock:item/torn_tatter` |
| 83 | `stock:item/electo_ring` |
| 84 | `stock:item/rainbowhorn` |
| 85 | `stock:item/rooster` |
| 86 | `stock:item/unihorn` |
| 87 | `stock:item/horn_helmet` |
| 88 | `stock:item/scissor_jaw` |
| 89 | `stock:item/fertilizer` |
| 90 | `stock:item/koga_laws` |
| 91 | `stock:item/waterbottle` |
| 92 | `stock:item/north_star` |
| 93 | `stock:item/red_shell` |
| 94 | `stock:item/hard_scale` |
| 95 | `stock:item/bluecrystal` |
| 96 | `stock:item/ice_crystal` |
| 97 | `stock:item/hair_grower` |
| 98 | `stock:item/sunglasses` |
| 99 | `stock:item/metal_part` |
| 100 | `stock:item/fatal_bone` |
| 101 | `stock:item/cyber_part` |
| 102 | `stock:item/mega_hand` |
| 103 | `stock:item/silver_ball` |
| 104 | `stock:item/metal_armor` |
| 105 | `stock:item/chainsaw` |
| 106 | `stock:item/small_spear` |
| 107 | `stock:item/x_bandage` |
| 108 | `stock:item/ray_gun` |
| 109 | `stock:item/gold_banana` |
| 110 | `stock:item/mysty_egg` |
| 111 | `stock:item/red_ruby` |
| 112 | `stock:item/beetlepearl` |
| 113 | `stock:item/coral_charm` |
| 114 | `stock:item/moon_mirror` |
| 115 | `stock:item/blue_flute` |
| 116 | `stock:item/old_fishrod` |
| 117 | `stock:item/amazing_rod` |
| 118 | `stock:item/leomonstone` |
| 119 | `stock:item/mansion_key` |
| 120 | `stock:item/gear` |
| 121 | `stock:item/rain_plant` |
| 122 | `stock:item/steak` |
| 123 | `stock:item/frig_key` |
| 124 | `stock:item/as_decoder` |
| 125 | `stock:item/giga_hand` |
| 126 | `stock:item/noble_mane` |
| 127 | `stock:item/metalbanana` |

### Shops

| Key |
|---|
| `stock:shop/market_manager` |
| `stock:shop/betamon` |
| `stock:shop/item_shop` |
| `stock:shop/secret_numemon` |
| `stock:shop/secret_mojyamon` |
| `stock:shop/secret_mamemon` |
| `stock:shop/secret_devimon` |

### Models

`stock:model/agum`, `stock:model/aird`, `stock:model/akat`, `stock:model/andr`, `stock:model/ange`, `stock:model/anlg`,
`stock:model/arur`, `stock:model/bake`, `stock:model/beta`, `stock:model/bird`, `stock:model/blmr`, `stock:model/bota`,
`stock:model/boys`, `stock:model/brak`, `stock:model/brik`, `stock:model/cegr`, `stock:model/cemg`, `stock:model/cent`,
`stock:model/clea`, `stock:model/coca`, `stock:model/devi`, `stock:model/digi`, `stock:model/dkrz`, `stock:model/doku`,
`stock:model/dori`, `stock:model/eair`, `stock:model/eand`, `stock:model/eang`, `stock:model/ebak`, `stock:model/ebet`,
`stock:model/ebir`, `stock:model/ecen`, `stock:model/ecoc`, `stock:model/edev`, `stock:model/edig`, `stock:model/edor`,
`stock:model/eele`, `stock:model/eete`, `stock:model/egab`, `stock:model/egar`, `stock:model/egir`, `stock:model/egob`,
`stock:model/egre`, `stock:model/ehoe`, `stock:model/eiga`, `stock:model/ekab`, `stock:model/ekun`, `stock:model/ekuw`,
`stock:model/elec`, `stock:model/eleo`, `stock:model/emam`, `stock:model/emer`, `stock:model/emgd`, `stock:model/emno`,
`stock:model/emoj`, `stock:model/emon`, `stock:model/emtg`, `stock:model/emtm`, `stock:model/enan`, `stock:model/enum`,
`stock:model/eogr`, `stock:model/epal`, `stock:model/epat`, `stock:model/epen`, `stock:model/epic`, `stock:model/epiy`,
`stock:model/escu`, `stock:model/esea`, `stock:model/eshe`, `stock:model/esir`, `stock:model/esku`, `stock:model/etem`,
`stock:model/etyr`, `stock:model/euni`, `stock:model/evan`, `stock:model/eved`, `stock:model/eveg`, `stock:model/eyuk`,
`stock:model/flar`, `stock:model/fuga`, `stock:model/gabu`, `stock:model/gard`, `stock:model/garu`, `stock:model/geco`,
`stock:model/gere`, `stock:model/ggdr`, `stock:model/giro`, `stock:model/gobr`, `stock:model/gole`, `stock:model/gotu`,
`stock:model/grey`, `stock:model/grur`, `stock:model/hagu`, `stock:model/hkab`, `stock:model/hoee`, `stock:model/houo`,
`stock:model/hyog`, `stock:model/icdv`, `stock:model/icem`, `stock:model/igam`, `stock:model/inse`, `stock:model/jiji`,
`stock:model/jmoj`, `stock:model/jure`, `stock:model/kabu`, `stock:model/koro`, `stock:model/kune`, `stock:model/kuwa`,
`stock:model/leom`, `stock:model/mame`, `stock:model/mcho`, `stock:model/mera`, `stock:model/mgdr`, `stock:model/mgsd`,
`stock:model/modo`, `stock:model/moja`, `stock:model/mono`, `stock:model/monz`, `stock:model/mris`, `stock:model/mtet`,
`stock:model/mtgr`, `stock:model/mtma`, `stock:model/muge`, `stock:model/nani`, `stock:model/nise`, `stock:model/nume`,
`stock:model/ogre`, `stock:model/otam`, `stock:model/palm`, `stock:model/panj`, `stock:model/pata`, `stock:model/pcsc`,
`stock:model/penm`, `stock:model/picc`, `stock:model/pidd`, `stock:model/piyo`, `stock:model/poyo`, `stock:model/psyc`,
`stock:model/puni`, `stock:model/puti`, `stock:model/redv`, `stock:model/sabd`, `stock:model/scud`, `stock:model/scum`,
`stock:model/sead`, `stock:model/sham`, `stock:model/shel`, `stock:model/sima`, `stock:model/sira`, `stock:model/skul`,
`stock:model/sndy`, `stock:model/sngb`, `stock:model/soul`, `stock:model/tane`, `stock:model/tank`, `stock:model/tens`,
`stock:model/tent`, `stock:model/tirs`, `stock:model/tkka`, `stock:model/toko`, `stock:model/tono`, `stock:model/toya`,
`stock:model/tuka`, `stock:model/tuno`, `stock:model/tuti`, `stock:model/tyra`, `stock:model/unim`, `stock:model/vand`,
`stock:model/varm`, `stock:model/veda`, `stock:model/vegi`, `stock:model/waru`, `stock:model/wrse`, `stock:model/yanm`,
`stock:model/ykag`, `stock:model/yuki`, `stock:model/yura`, `stock:model/zass`

### Maps

A screen is a row of the game's map table; its key is the file's name as on the disc. A file several rows
use is keyed once per row (`<FILE>.<row>`) and its bare name is no key.

| Row | Key |
|---|---|
| 0 | `stock:map/MAYO01` |
| 1 | `stock:map/MAYO02` |
| 2 | `stock:map/MAYO03` |
| 3 | `stock:map/MAYO04A` |
| 4 | `stock:map/MAYO04B` |
| 5 | `stock:map/MAYO05` |
| 6 | `stock:map/MAYO06` |
| 7 | `stock:map/MAYO11` |
| 8 | `stock:map/MAYO10` |
| 9 | `stock:map/MAYO08A` |
| 10 | `stock:map/MAYO08B` |
| 11 | `stock:map/TROP00` |
| 12 | `stock:map/TROP01` |
| 13 | `stock:map/TROP02` |
| 14 | `stock:map/TROP03` |
| 15 | `stock:map/TROP04` |
| 16 | `stock:map/TROP05` |
| 17 | `stock:map/TROP06` |
| 18 | `stock:map/MIHA00` |
| 19 | `stock:map/MIHA01` |
| 20 | `stock:map/MIHA02` |
| 21 | `stock:map/MIHA03` |
| 22 | `stock:map/MIHA04A` |
| 23 | `stock:map/MIHA04B` |
| 24 | `stock:map/TUNN01` |
| 25 | `stock:map/TUNN02` |
| 26 | `stock:map/TUNN03` |
| 27 | `stock:map/TUNN04` |
| 28 | `stock:map/TUNN05` |
| 29 | `stock:map/TUNN06` |
| 30 | `stock:map/TUNN07` |
| 31 | `stock:map/TUNN08` |
| 32 | `stock:map/TUNN09` |
| 33 | `stock:map/TUNN10` |
| 34 | `stock:map/DGHA01` |
| 35 | `stock:map/DGHA02` |
| 36 | `stock:map/GCAN01` |
| 37 | `stock:map/GCAN02` |
| 38 | `stock:map/GCAN03` |
| 39 | `stock:map/GCAN04` |
| 40 | `stock:map/GCAN05` |
| 41 | `stock:map/GCAN06` |
| 42 | `stock:map/GCAN07` |
| 43 | `stock:map/GCAN08_1` |
| 44 | `stock:map/GCAN09` |
| 45 | `stock:map/OGRE00` |
| 46 | `stock:map/OGRE01` |
| 47 | `stock:map/OGRE02` |
| 48 | `stock:map/OGRE03` |
| 49 | `stock:map/GCAN11` |
| 50 | `stock:map/YAKA01` |
| 51 | `stock:map/YAKA02` |
| 52 | `stock:map/YAKA11A` |
| 53 | `stock:map/YAKA11B` |
| 54 | `stock:map/YAKA12` |
| 55 | `stock:map/YAKA13` |
| 56 | `stock:map/YAKA14` |
| 57 | `stock:map/YAKA15` |
| 58 | `stock:map/YAKA16` |
| 59 | `stock:map/YAKA17` |
| 60 | `stock:map/YAKA18` |
| 61 | `stock:map/YAKA21` |
| 62 | `stock:map/YAKA22` |
| 63 | `stock:map/YAKA23` |
| 64 | `stock:map/YAKA24` |
| 65 | `stock:map/YAKA25.65` |
| 66 | `stock:map/CHKA01` |
| 67 | `stock:map/SAIB01` |
| 68 | `stock:map/SAIB02` |
| 69 | `stock:map/GIAS00` |
| 70 | `stock:map/GIAS01` |
| 71 | `stock:map/GIAS02` |
| 72 | `stock:map/GIAS03` |
| 73 | `stock:map/GIAS04` |
| 74 | `stock:map/GIAS05` |
| 75 | `stock:map/GIAS06A` |
| 76 | `stock:map/GIAS07` |
| 77 | `stock:map/GIAS08` |
| 78 | `stock:map/GIAS09` |
| 79 | `stock:map/KODA00` |
| 80 | `stock:map/KODA01` |
| 81 | `stock:map/KODA02` |
| 82 | `stock:map/KODA03` |
| 83 | `stock:map/KODA04` |
| 84 | `stock:map/KODA05` |
| 85 | `stock:map/KODA06` |
| 86 | `stock:map/KODA07` |
| 87 | `stock:map/KODA08` |
| 88 | `stock:map/FRZL01` |
| 89 | `stock:map/FRZL02` |
| 90 | `stock:map/FRZL03` |
| 91 | `stock:map/FRZL04` |
| 92 | `stock:map/FRZL05` |
| 93 | `stock:map/FRZL06` |
| 94 | `stock:map/FRZL07` |
| 95 | `stock:map/FRZL08` |
| 96 | `stock:map/FRZL12` |
| 97 | `stock:map/ICSA01` |
| 98 | `stock:map/ICSA02` |
| 99 | `stock:map/ICSA03` |
| 100 | `stock:map/ICSA04` |
| 101 | `stock:map/ICSA05` |
| 102 | `stock:map/ICSA06` |
| 103 | `stock:map/ICSA07` |
| 104 | `stock:map/ICSA08` |
| 105 | `stock:map/BETL01` |
| 106 | `stock:map/BETL02` |
| 107 | `stock:map/BETL03` |
| 108 | `stock:map/BETL04` |
| 109 | `stock:map/MAYO00` |
| 110 | `stock:map/MAYO01_2` |
| 111 | `stock:map/MAYO02_2` |
| 112 | `stock:map/TRAI00` |
| 113 | `stock:map/LEOM01` |
| 114 | `stock:map/LEOM02` |
| 115 | `stock:map/MIST01` |
| 116 | `stock:map/MIST02` |
| 117 | `stock:map/MIST03` |
| 118 | `stock:map/MIST04` |
| 119 | `stock:map/MIST05` |
| 120 | `stock:map/MIST06` |
| 121 | `stock:map/MIST07` |
| 122 | `stock:map/TUNN07_2` |
| 123 | `stock:map/TUNN07_3` |
| 124 | `stock:map/TUNN08_2` |
| 125 | `stock:map/TUNN08_3` |
| 126 | `stock:map/TUNN03_2` |
| 127 | `stock:map/GCAN04_2` |
| 128 | `stock:map/GCAN08_2` |
| 129 | `stock:map/GCAN10` |
| 130 | `stock:map/OGRE04` |
| 131 | `stock:map/GIAS06B` |
| 132 | `stock:map/FRZL13` |
| 133 | `stock:map/FRZL14` |
| 134 | `stock:map/FRZL15` |
| 135 | `stock:map/FRZL16` |
| 136 | `stock:map/FRZL17` |
| 137 | `stock:map/FRZL18` |
| 138 | `stock:map/STIC01` |
| 139 | `stock:map/STIC02` |
| 140 | `stock:map/GKYO01` |
| 141 | `stock:map/GKYO02` |
| 142 | `stock:map/OGRE10` |
| 143 | `stock:map/OGRE11` |
| 144 | `stock:map/OMOC01` |
| 145 | `stock:map/OMOC02` |
| 146 | `stock:map/OMOC03` |
| 147 | `stock:map/OMOC04` |
| 148 | `stock:map/OMOC05` |
| 149 | `stock:map/OMOC06` |
| 150 | `stock:map/OMOC07` |
| 151 | `stock:map/OMOC08` |
| 152 | `stock:map/FACT01` |
| 153 | `stock:map/FACT02` |
| 154 | `stock:map/FACT03` |
| 155 | `stock:map/FACT04` |
| 156 | `stock:map/FACT05` |
| 157 | `stock:map/FACT06` |
| 158 | `stock:map/FACT07` |
| 159 | `stock:map/FACT08A` |
| 160 | `stock:map/FACT08B` |
| 161 | `stock:map/FACT09` |
| 162 | `stock:map/FACT10` |
| 163 | `stock:map/FACT11A` |
| 164 | `stock:map/GOMI01` |
| 165 | `stock:map/GOMI02` |
| 166 | `stock:map/MGEN01` |
| 167 | `stock:map/MGEN02` |
| 168 | `stock:map/TWNA02` |
| 169 | `stock:map/TWNA03` |
| 170 | `stock:map/TWNA04` |
| 171 | `stock:map/TWNA05` |
| 172 | `stock:map/TWNA06` |
| 173 | `stock:map/TWNA07` |
| 174 | `stock:map/TWNA08` |
| 175 | `stock:map/TWNA09` |
| 176 | `stock:map/TWNA10` |
| 177 | `stock:map/TWNA11` |
| 178 | `stock:map/TWNA12` |
| 179 | `stock:map/TWNA13` |
| 180 | `stock:map/TWNB01` |
| 181 | `stock:map/TWNB02` |
| 182 | `stock:map/TWNB03` |
| 183 | `stock:map/TWNB04` |
| 184 | `stock:map/TWNB05` |
| 185 | `stock:map/TWNB06` |
| 186 | `stock:map/TWNB07` |
| 187 | `stock:map/TWNB08` |
| 188 | `stock:map/TWNB09` |
| 189 | `stock:map/TWNB10` |
| 190 | `stock:map/TWNB11` |
| 191 | `stock:map/TWNB12` |
| 192 | `stock:map/TWNB13` |
| 193 | `stock:map/TWNB14` |
| 194 | `stock:map/TWNB15` |
| 195 | `stock:map/TWNB16` |
| 196 | `stock:map/TWNB17` |
| 197 | `stock:map/TWNB18` |
| 198 | `stock:map/TWNB19` |
| 199 | `stock:map/TWNB20` |
| 200 | `stock:map/TWNB21` |
| 201 | `stock:map/TWNB22` |
| 202 | `stock:map/TWNB23` |
| 203 | `stock:map/TWNB24` |
| 204 | `stock:map/TWNA01` |
| 205 | `stock:map/ROOM10` |
| 206 | `stock:map/ROOM11` |
| 207 | `stock:map/ROOM12` |
| 208 | `stock:map/ROOM13` |
| 209 | `stock:map/ROOM14` |
| 210 | `stock:map/MGEN03` |
| 211 | `stock:map/ROOM02` |
| 212 | `stock:map/MGEN04` |
| 213 | `stock:map/ROOM04` |
| 214 | `stock:map/ROOM05A` |
| 215 | `stock:map/ROOM05B` |
| 216 | `stock:map/ROOM06` |
| 217 | `stock:map/ROOM07` |
| 218 | `stock:map/ROOM08` |
| 219 | `stock:map/MGEN05` |
| 220 | `stock:map/FACT11B` |
| 221 | `stock:map/SAIB03` |
| 222 | `stock:map/MGEN98` |
| 223 | `stock:map/ROOM19` |
| 224 | `stock:map/YAKA26` |
| 225 | `stock:map/MGEN99` |
| 226 | `stock:map/MGEN11` |
| 227 | `stock:map/MGEN12` |
| 228 | `stock:map/MGEN13` |
| 229 | `stock:map/MGEN14` |
| 230 | `stock:map/MGEN15` |
| 231 | `stock:map/MGEN16` |
| 232 | `stock:map/YAKA25.232` |
| 233 | `stock:map/MIHA05` |
| 234 | `stock:map/MIHA06` |
| 235 | `stock:map/ROOM20` |
| 236 | `stock:map/TEND01` |
| 237 | `stock:map/TEND02` |
| 238 | `stock:map/TOPN01` |
| 247 | `stock:map/MGEN06` |
| 248 | `stock:map/MGEN07` |
| 249 | `stock:map/MGEN08` |
| 253 | `stock:map/MGEN09` |
| 254 | `stock:map/MGEN10` |
