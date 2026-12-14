# How Digimon World works

## 1. About this document

This is the reference for how Digimon World works: the USA release, serial SLUS-01032. It covers the game itself: file formats, scripts, rules, formulas, ids and addresses. How the port changes the game, and how its mods are built, is in [INTERNALS.md](INTERNALS.md). Building the port is in [DEVELOPING.md](../DEVELOPING.md).

It exists because this knowledge lived only in session notes, and those get deleted.

It describes layouts and rules and gives single values where a rule needs them. It does not reproduce stock tables or text beyond the short values and strings a rule needs; read the rest from your own disc. Addresses are USA. Code under `VERSION_IS(JP)` does not apply, and EU code is mentioned only where it shows a fix.

### 1.1 How to read a fact

| Mark | Meaning |
|---|---|
| `src/`, `include/` or `config/` path, no tag | Read in the decompilation. These paths are relative to `dw_decomp`; other paths are relative to the port's root unless marked Horizon. |
| `Disc:`, no tag | Bytes read from the stock disc image with a read-only script. |
| `[disc]` | The same as `Disc:`, written as a tag after the sentence it covers. |
| `[run]` | Seen in the real game by the port's tests. |
| `[Horizon]` | From dw1horizon, not rechecked. |
| `[Vice]` | From Vicen04's repo, not rechecked. |
| `[inferred]` | Worked out from other facts, not read directly. |
| `[not run]` | Read in code but never exercised in the game. |
| `[M]` | Measured offline in the Digimon World 1.5 image with a read-only script. |
| `[decomp]` | Read in the decompilation; the same as a bare `src/` path, written out where a section mixes sources. |
| `[run, read from frames]` | Seen in a run's screenshots or by hand over the debug harness, but not asserted by any test. |

Runs tagged `--dw15`, `dw15=True`, or naming `factory-15`, `market-15`, `roster-15`, `glade-15`, `gen_newmap_dw15.py`, `gen_roster_dw15.py` or `verify_endfix15.py` were made on Digimon World 1.5 as a game of its own. The port retired that edition in Part 6 Phase B (`docs/INTERNALS.md` 4.4): those editions, generators and test modes no longer exist, and the git history before `retire 1.5` holds them. What the runs showed about 1.5 stands.

A tag covers the sentence in front of it. A claim that a check refuted is not written as fact; section 12.4 lists the ones most likely to be repeated. Outside pages were read through a summarising model, so anything that mattered was rechecked against the decomp or the disc, and the rest carries its project's tag.

### 1.2 Sources and licences

| Project | Link | Licence shown | What that allows here |
|---|---|---|---|
| dw_decomp | https://github.com/jype0/dw_decomp | MIT (`dw_decomp/LICENSE`) | The primary source. |
| dw1horizon | https://github.com/felixcarmona/dw1horizon | MIT, 2026 felixcarmona, for its own code and content; the decomp and third-party pieces keep their own | Docs and tools can be used with the notice kept. |
| Dw1DataAndPatches (Vice) | https://github.com/Vicen04/Dw1DataAndPatches | None shown | Facts only. Nothing copied; any fix must be written from scratch. |
| DW1-Code | https://github.com/SydMontague/DW1-Code | None shown on the project page (its file list was truncated); archived 2026-10-25 | Facts only. |
| DW1-SydPatches | https://github.com/SydMontague/DW1-SydPatches | None shown on the project page (its file list was truncated) | Facts only. |
| Digimon World 1.5 | Capablemite, https://www.youtube.com/@capablemite | Not recorded by the study | The port ships the author's own BPS unchanged (INTERNALS 4.4). |

### 1.3 The decomp checkout

Commit `aaf69a4491cbf275ffd24df19fe78010151c10f2`, 2026-10-19, "Invert EFE comparison function names", 606 commits, clean tree. Every `src/...:line` here is for that commit; check with `git -C dw_decomp log -1`.

The study compared it with upstream on 2026-11-08: upstream's newest commit was the same one, so the checkout was 0 commits behind. Horizon pins `83f99c5` (2026-10-10), 8 commits behind this checkout, so its citations can be slightly off. `make compare` was not run.

No game code is left as assembly: `src/` has no `INCLUDE_ASM`, and only the PsyQ libraries stay asm (`config/us/main.yaml:64-117`). So a gap in this document means nobody has read that code yet, not that it is missing. The weak spot is names: about 1298 of the 5325 symbols in `config/us/symbols.txt` are unnamed, and some names mislead.

---

## 2. The disc and its files

Citations like `src/main/file.c:28` are relative to `dw_decomp` at commit `aaf69a4`, USA build. LBAs, sizes and
counts of stock rows or cells were read from the stock image and `SLUS_010.32`.

### 2.1 The image
`Digimon World (USA).bin` is 381,771,936 bytes: 162,318 raw Mode 2 sectors of 2352 bytes, with 2048 user bytes at
offset 24 of each. ISO 9660, root directory at LBA 22, 818 files in 36 directories. EXE file offset is
`addr - 0x80090800 + 0x800`. Besides the rows below: `/CARD`, `/DOOR`, `/ETC*` before the maps, `/MOVIE` (134 MB,
LBA 77124) after them, `/SOUND` and `/STDDAT` (LBA 142997-147702) before the overlays.

| LBA | Contents | Notes |
|---|---|---|
| 950-7320 | `/CHDAT` | `ALLTIM.TIM` at 950 (180 x 18,432 B), then 178 `.MMD` |
| 8892-77122 | `/MAP` | 242 MAP/TFS pairs, folders in the order MAP1, MAP10-17, MAP2-9 |
| 142589, 142982 | `/SCN/DG.SCN`, `/SCN/MAPHEAD.SCN` | 804,864 B ending where MAPHEAD starts; 24,686 B (0x606E) |
| 147703-148337 | 16 `*_REL.BIN` overlays | In the root directory |
| 148338 | `SLUS_010.32` | 675,840 B |
| 148668-162167 | `MMM.DAT` | 13,500 sectors, see 2.3 |
| 162168-162317 | Nothing | 150 sectors, subheader 0, no EDC: not mastered data sectors |

### 2.2 Finding a file: two routes
**The table.** `FILE_OFFSET_TABLE` (0x8011FE1C, 12 bytes a row) holds 819 rows of `{sector, size, name pointer}`
(`src/main/file_table_us.c:6`): 817 files, `PSX.EXE` as an alias of `SLUS_010.32`, and a `NULL` row of size 0 that
ends the search. `lookupFileTable` keeps the text after the last `\` and runs `strcmp` down the rows
(`src/main/file.c:16-42`), so folders are ignored and names must be unique. `readFile` reads whole sectors
(`src/main/file.c:85-93`), so a last sector's zero tail is usable. A name not found reads nothing, silently, and the
caller parses stale memory. MAP, TFS, MAPHEAD, TIMs, MMD and sync overlays (`src/main/utils2.c:382`) go this way.

**The ISO directory.** These ignore the table and call `CdSearchFile`: `DG.SCN`, start sector cached once
(`src/main/script_interp.c:2793-2810`); async overlays, `BOSS_EFE.TMD` and the evolving model through the file queue
(`src/main/file_queue.c:128-138`, `src/main/utils2.c:384`, `src/main/script_interp.c:1842`, `src/main/model.c:3635`), though
that model's size still comes from the table (`src/main/model.c:3637`); effect files (`src/main/efe.c:1030`, `src/main/efe_table.c:38`); movies (`src/mov/mov.c:225`).

So moving a file means patching its row, its ISO record, or both: `SHOP_REL` loads both ways
(`src/main/script_common.c:3076,3084`), and the port's `dw_ws_sliver.c` reads the TFS by ISO path (INTERNALS 3.2). The
table cannot grow in place: `SIN_LOOKUP_TABLE` follows it at 0x80122480. String search finds no table reader for 25
rows, which with MGEN17's two could carry 13 new map names by rewriting a name or pointer [inferred]. Scripts and DG
offsets are cached in RAM, so a savestate holds stale copies: test disc changes from a memory card [Horizon].

### 2.3 MMM.DAT: free space, proven in game
**Map files placed in MMM.DAT load in game under a new name [run 2026-11-12].** The Abandoned Factory
(`tools/gen_factory.py`, package `dw.newmaps.factory`) puts its four screens' MAP and TFS files in MMM.DAT as `AFAC1`..`AFAC4`
on rows 240-243, and its DG scripts after them; `verify_factory.py walk` and `walk --wide` pass on it, the 21:9 edges at NCC
1.000 with the cast's boxes left out of the comparison (INTERNALS 3.4) [run 2026-11-13]. A
throwaway proof (the glade's files as `FACT0` on row 240) first showed the route [run 2026-11-11]; the factory
replaced it. Since Part 8 Phase B the factory and the Black Market are the map folders `dw.factory` and `dw.market`
(INTERNALS 3.4, 3.5), so no package reads MMM.DAT any more, and the hooks that served names and ids from it went with
`dw_newmaps.c` (INTERNALS 3.3): what this section says of served files and ids is what the DLL packages showed. The rest
of the file's facts are read from the disc.

LBA 148668, 27,648,000 B, 13,500 sectors, all user bytes zero, Mode 2, submode 0x08 (last sector 0x89). The name appears
only at `src/main/file_table_us.c:824` (row 817) and in the EXE's string pool. No shipped manifest's overlay falls there; the
1.5's BPS delta (the patch in `dw.dw15digimon`) was not walked. It holds 54 pairs the size of MGEN17's 247 sectors (6 MAP at 39734, 241 TFS at 39740), the
only room proven so far [run], or 28 pairs at 241 + 241; the windows in 2.4 still apply. The route:

- Place sector-aligned files and repoint their table rows, with no code change (Horizon's `dwmap.py mmm` plus
  `file-entry`, which it does not use itself [Horizon]). For the glade that moves two rows, two ISO records and two
  overlay offsets; skipping the records brings back black edges at 21:9. It could then keep 30 tiles and 3 sprite pages
  [inferred].
- A new name needed no table row: `dw_newmaps.c`'s hook on `lookupFileTable` answered for the names in `dw_newmaps_files.inc`
  (lba, size) while a plan included the `dw.newmaps.market` plugin (the factory's too, until Phase B), and passed every other
  name to the stock table. The glade never had a served name (its files took MGEN17's row, and it is a map folder now,
  read by `dw.content`, INTERNALS 3.2). The
  widescreen sliver read a served TFS by sector, since it had no ISO record. The factory's eight files sit at MMM.DAT
  sectors 0-1010 (each TFS 193 sectors), were resident in `GENERAL_BUFFER` on each screen, and were drawn at
  21:9 with both edges matching the screen's own backdrop (`verify_factory.py walk --wide`) [run 2026-11-12]. The names
  had to be in neither `FILE_OFFSET_TABLE` nor the ISO directory (the generators asserted it), so the hook never served a
  stock name and the order of the two lookups could not matter. The hook and both `.inc` files were deleted in Part 8 Phase
  B, when the market, the last package with served names, became a folder.
- A new script needed no table row either: `dw_newmaps.c`'s filter hook on `getScript` (0x80106218) answered for the ids in
  `dw_newmaps_scripts.inc` (id, lba, size in whole sectors; the factory's 227-230, the glade's 231 and the market's
  232-236, each until it became a map folder). For a listed id that was not `ACTIVE_MAP_SCRIPT` (0x80134FC2,
  u16) it read the sectors into the buffer `MAP_SCRIPT_PTR` (0x80134FB4) names, set `ACTIVE_MAP_SCRIPT` and returned
  the buffer; a cached id and every other id ran the stock body. A failed read of a listed id ran no stock body (it
  would read the table past its end): the buffer got an empty section table, `04 00 FF FF`, on which `getScriptSection`
  returns 0 for every section (`src/main/script_interp.c:676-688`), and `ACTIVE_MAP_SCRIPT` became 0xFFFF, the interpreter's own nothing-cached value (`:2214-2215`), so no id was served the emptied buffer and the next call read again (`dw_house.cpp` keeps that rule for its ids). The factory's ids 227-230 sat at MMM.DAT sectors
  1011-1014, one sector each, and each screen's arrival ran from them going in and coming back (`verify_factory.py walk`)
  [run 2026-11-13: `verify_factory.py walk`, `fights`, `boss`]. `getScript` is the only reader of `SCRIPT_OFFSET_TABLE` (`src/main/script_interp.c:647-668`), so no DG.SCN row
  is written: on 1.5, whose DG.SCN (LBA 162388) lies past MMM.DAT and whose table holds rows 222-225, no row could reach
  MMM.DAT. On 1.5 the hook served the same ids from the same sectors to the factory's 1.5 edition, `factory-15`, and
  each screen's arrival ran from them [run 2026-11-13: `verify_factory.py walk --dw15`, `fights --dw15`, `boss --dw15`].
- New DG scripts at rows 223+ [run 2026-11-11, row 223]: nothing bounds a row (`src/main/script_interp.c:663-665,2810`), but the 0x2000 B table holds 2048 and rows 512+ are entry 0's bytes. A row is an offset
  from `DG.SCN`'s start, so `(148668-142589)*2048 = 12,449,792` plus the sector offset, in whole sectors, and needs
  both `table[N]` and `table[N+1]`. Never touch `table[222]`: it is the file's end and script 221's size.
  `table[223]` on holds stale ASCII a guard must expect. `tools/scan_trigger_ids.py` stops at row 222.
  The factory's screens ran from rows 223-226 on stock code [run 2026-11-12], and the proof first ran the glade's boss
  dialogue and battle from row 223 [run 2026-11-11]. Since plan 3 no package writes a row: the factory's scripts are
  served by the `getScript` hook (the bullet above), and since Phase B from the map folder, so rows 223-226 are free on stock. Digimon World 1.5 holds 222-225.

### 2.4 Where each file lands in RAM
| File | Destination | Room |
|---|---|---|
| `.MAP`, `.TFS` (`src/main/map.c:4036,4222`) | `GENERAL_BUFFER` 0x80010000 | To `TEXTURE_BUFFER` 0x80088800: 0x78800 B, 241 sectors each, one after the other. The ESALL bank (`src/main/sound.c:723-733`) overwrites the MAP between them when the bank changes. The TFS stays resident: tile pointers aim into it |
| `MAPHEAD.SCN` (`src/main/script_interp.c:2203`) | 0x801B1D30 | 0x61A8 B. The read is 0x6800 B and spills into the next buffer, harmless because the DG table is read next [inferred]. Bytes past 0x61A8 are lost |
| `DG.SCN` table (`src/main/script_interp.c:2204`) | `SCRIPT_OFFSET_TABLE` 0x801B7ED8 | 0x2000 B, u32 offsets by script id; id 0 means MAPHEAD |
| DG script (`src/main/script_interp.c:662-665`) | `MAP_SCRIPT_BUFFER` 0x801B9ED8 | 0x4000 B, then `SCRIPT_STATE`. Largest stock row after entry 0 is 0x3800 |
| Partner, tamer `.MMD` (`src/main/model.c:3437,3429`) | 0x801878DC, 0x801A1398 | 0x18800 B, 0x7800 B. Largest MMD is `ETEM.MMD`, 97,812 B. NPC models: see 3.11 |

Overlay bases (`config/us/overlay.ld`, `src/main/utils2.c:24`): MOV 0x80010000; BTL, STD, VS 0x80052AE0; KAR
0x80053800; EVL, ENDI, EAB 0x80060000; FISH, DOO2 0x80070000; MURD 0x8007C000; DOOA 0x80080000; DGET, SHOP 0x80080800;
TRN, TRN2 0x80088800. That is 16 overlays on 9 bases, most inside the map window.

So modes wipe the backdrop. A battle builds its effects at `GENERAL_BUFFER` (`src/main/btl.c:455`) with a 0x41000 B
heap (`src/btl/battle_effect.c:2144`), so a win re-reads the TFS (`src/main/tamer.c:863`) but not the MAP, whose
collision, warps and records live in their own arrays. The TFS also returns after evolution, death and the jukebox menu
(`src/main/partner.c:779,809`, `src/shop/script_menu.c:966`) and on routine 0x24 (`src/main/script_interp.c:1821`). A map that loads an overlay must keep its TFS below that
base, since the TFS arrives second [inferred]; stock does (FRZL14 460,408 B under 0x70800 for SHOP).

## 3. Maps

A screen is a `MAP_ENTRIES` row, a MAPHEAD section, a DG script, a `.MAP` and a `.TFS`. `tools/gen_newmap.py` builds one.

### 3.1 MAP_ENTRIES
0x801292D4, 255 rows of 16 bytes; the screen id is a u8 (`src/main/map.c:5397`). Rows 239-246 and 250-252 are empty on
the stock disc, and all 11 stay empty in the table: `dw.content` binds pack screens to them as they load, the Hidden
Glade, the Abandoned Factory's four screens and the Black Market's five among them (INTERNALS 3.2, 3.4, 3.5, 3.6) [run
2026-12-05: `verify_factory.py walk` and `walk --with-glade`, each screen on the pool row `content map rows` named, AFAC1
on 239, ports 8552, 8553; run 2026-12-06: `verify_market.py walk` and `walk --with-factory`, each market screen on the pool row
`content map rows` named, ports 8611, 8612]. The market's map folder keeps its rows' looks in its `map.toml`s: the
hideout Ogre Fortress's sound bank 6 and Great Canyon Bot. Area's loadingName 24, the back room the Secret Item Shop's
bank 12 and loadingName 49. As a DLL package (Part 3 to Part 8 Phase A) it held 244-246 and 250 (`BMHD1`..`BMHD4`,
flags 0xC6) and 251 (`BMBR1`, flags 0xCC) [disc, `gen_market.py`'s asserts; run 2026-11-22: `verify_market.py walk` on
stock, `--roster`, `--dw15` and `--dw15 --roster`, ports 7810, 7817, 7824, 7831]. The factory held 240-243 (`AFAC1`..`AFAC4`, flags 0xC8, Gear Savanna's
loadingName 30) while it was a DLL package (Part 3 to Part 8 Phase A). On 1.5 rows 244-246, 250 and 251 are
empty too (`MAP_ENTRIES` zeros, the stock filler in MAPHEAD), their names are in neither 1.5's file table (0x801F1000)
nor its ISO directory, GCAN07 and ROOM07 keep their rows and loadingNames, and GCAN07's script writes no pstat 0xFA
[1.5 image, asserted by `gen_newmap_dw15.py --package market`, 2026-11-21].

The Black Market's hideout entrance is warp slot 2 of row 42 (`GCAN07`, Great Canyon's bottom area), cells 112 at
columns 76-77 (stock floor, then stock wall), rows 47-52; it comes back to spawn (2350, -150) facing west, and the hideout's
`[save]` (its slot 1 while a DLL package) points a save at stock exit 0 (to GCAN06). GCAN07 is a dead end, and at its east side a rock fall of cut blocks
and boulders lies heaped against the cliff, where stock walls you off and no warp goes: the strip runs along its foot.
Two stock records (102 by day, 68 by night, autotalk 1, followMode 2, range 700) patrol between (1131, 96) and (2112,
372), 574 units from that spawn: closer than 3.7's range + 300, but followMode 2 only turns to face, so `gen_market.py`
asserts that every stock record's home and walk waypoints stay farther than its radius + 200 from the spawn and the
partner's spot instead [disc, 2026-11-21]. The back room's door is warp slot 1 of row 217 (`ROOM07`, the Secret Item
Shop, one row, the same bytes on 1.5), cells 111 at columns 43-44 (stock wall, then stock floor), rows 42-47, under
what reads as a wooden door jamb in the cellar's near-black left wall (one board, seen brightened; a reading, not a
measurement); it comes back to spawn (-250, 350) facing east, and a save names stock exit 0 (the stairs' spawn:
interiors leave by script, so that exit has no target). ROOM07 is reached from ROOM06 (the Item Shop) only once
Devimon, Numemon, Mamemon or Mojyamon is recruited, since ROOM06's arrival section walls the way down
(`SET_RECT_IMPASSABLE 0 35 45 2 16`) until trigger 206, 211, 213 or 252 is set [disc, `tools/dis_script.py 176 0xfe`,
2026-11-21]. The other one-row interiors open with the town's growth too: ROOM06's door cell 54 is only on TWNB10-17,
and ROOM02 (the Item Keeper) is warp slot 3 of TWNA02-13 and TEND01-02 but not of TWNA01, the starting town. ROOM02's
grey door stands behind its counter's end, beyond the walkable floor (columns 43-55, rows 49-57), so no wall-then-floor
strip reaches it [disc, warp tables and `ROOM02.MAP`'s grid, 2026-11-21]. Jijimon's house, the one interior open from
the start, is three rows (205, 206, 218) that 1.5 changes. Both hosts' MAP files are the same
bytes on 1.5 [disc, both images, 2026-11-21]. That the tamer walks through both [run 2026-11-21: `verify_market.py walk`;
on 1.5 `walk --dw15`, port 7726].

The factory's entrance is warp slot 1 of row 78 (`GIAS09`, Gear Savanna's dead end with the signs), cells 111 at
columns 53-54 (stock floor, then stock wall), rows 30-35; it comes back to spawn (50, 1750) facing west, and the
factory's `[save]` names stock exit 0 instead (AFAC1's `[[entrance]]` in the map folder `dw.factory`, INTERNALS 3.4). The tamer walks in through it and back out to that spawn
[run 2026-11-13: `verify_factory.py walk`]. This edge was chosen because, past the campfire and its bucket, the grass
visibly runs on between the camp and the boulders toward the open savanna, where stock walls you off and no warp goes.
Gear Savanna's other screens were ruled out: their edges either carry stock exits or show no way on, and rows 75 and 131
are one place in two story states [inferred: row 70 leads to 131]. Their `MAP_ENTRIES` names are `GIAS06A` and `GIAS06B`, two files [disc: `content_check stock-keys`, 2026-12-04]; the only file two rows share is `YAKA25` (rows 65 and 232).
Only MGEN17 has a file and no row. Rows 50 and 61 name files not on the disc and row 65 names `YAKA25`, which belongs
to row 232; no warp reaches those three, so they may be reusable, though two `TELEPORT` ops were not traced [inferred].
Live: `CURRENT_SCREEN` 0x80134DA8 (u8), `PREVIOUS_SCREEN` +1, `CURRENT_EXIT` +2, `PREVIOUS_EXIT` +3, `TARGET_MAP` 0x80134DE0.

| Off | Field | Meaning |
|---|---|---|
| +00 | `filename[10]` | Basename. `buildMapPath` adds `\MAP\MAP<id/15+1>\` (`src/main/map.c:4121`), which the table route ignores |
| +0A, +0B | n8, n4 | TIM counts in the MAP, which does not store them. Stock max 3 and 3 |
| +0C | `flags` | Bits 0-4 sound bank, index into `MAP_SOUND_PARA[22]` (`src/main/map.c:4214`, `src/main/sound.c:310`). Bit 5 is never read and no row sets it. 0x40 no day/night (110 rows). 0x80 read map-Digimon records (223 rows) |
| +0D | `doorsId` | 0 none, else id-1 into `DOOR_MAPDATA` 0x80122E60, 24 rows x 6 models (`src/main/map.c:4070`). All used |
| +0E | `toiletId` | id-1 into `TOILET_DATA` 0x80122E10, 10 rows (`src/main/partner.c:542`). All used. Tile 120 with id 0 would read row -1 [not run] |
| +0F | `loadingName` | Index into `MAP_NAME_PTR` 0x801291BC, 70 names (`src/main/map.c:5327`) |

### 3.2 Load order
1. A warp cell sets tamer state 5: 20 frame fade, name card at fade 10, `changeMap`
   (`src/main/tamer.c:694-702,1367-1384`). Script warps do the same, the name card optional (`src/main/map.c:5277-5319`).
2. `changeMap` unloads the map and NPC models, sets `PREVIOUS_SCREEN = CURRENT_SCREEN` (five screens override it) and
   `CURRENT_EXIT`, and runs MAPHEAD section *id* (`src/main/map.c:5331-5398`).
3. That section's op `FB` stores `CURRENT_SCRIPT_ID` and `CURRENT_SCREEN_ID`, pushes a type 3 stack entry, resets BGM
   and calls `loadMap`, reading nothing from `DG.SCN` (`src/main/script_interp.c:2844-2854`).
4. `loadMap` (`src/main/map.c:4020-4098`): read the MAP; setup; 8bpp TIMs, 4bpp TIMs, objects (only if n8 or n4 is
   nonzero); entity block (warps, tamer and partner at slot `CURRENT_EXIT`, records); doors; collision; sound bank;
   `CURRENT_SCREEN`; waypoints reset; fishing, curling, shop and arena checks.
5. The rest of the MAPHEAD section runs: music, `LOAD_DIGIMON`, `SET_DIGIMON`. Its `FE` pops the type 3 entry:
   `readMapTFS`, `setupMap`, then DG section 0xFE, the arrival section, if any (`src/main/script_interp.c:2697-2707`).
6. After the fade-in, an immediate `checkMapInteraction` (`src/main/tamer.c:1389-1391`): arriving on a trigger fires it.

Continue is the same path with exit 9 (`src/main/map.c:3937`), then saved positions overwrite the spawn
(`src/main/main.c:3463-3466,3802-3803`). No script op reads `CURRENT_EXIT`, so an arrival section cannot branch on it.
New game runs section 0xCC with exit 9 (`src/main/main.c:3455`).

**The MAP read, and where a door can be added at run time.** `loadMap` has one caller, op `FB`, which passes
`CURRENT_SCREEN_ID` (0x80134FFE, u16; `src/main/script_interp.c:2844-2853`), so at the read that is the row being
loaded. `TARGET_MAP` is not: only a warp cell writes it (`src/main/tamer.c:695`), so a script warp or CONTINUE loads a
row it does not name [code]; after CONTINUE onto MAYO03 it read 0 [run 2026-12-04: `tools/verify_maps.py
entrance_skip`, port 7898]. The MAP is the only file read before `loadMapEntities` places the warps and the tamer, so a
wrap on `readFile` that lets the original read and then writes a warp slot and its cells into `GENERAL_BUFFER` is in
time for both: arriving by that slot the tamer stands at its new spawn, and its cells warp. A blocking `readFile` runs
inside an override's `func_override_call_original` without trouble [run 2026-12-04: `tools/verify_maps.py
entrance_probe`, port 7892, MAYO03 slot 4 written at run time]. `SKIP_MAP_FILE_READ` (0x80134DA0), the only way
`loadMap` skips the read, is never set nonzero: the decomp has no writer but its two clears
(`src/main/map.c:3943,4097`), and the two lists naming it at `src/main/map.c:2850,2901` are `map_sbss_order`, a
static array that only orders `.sbss` [code]. A write trace over it saw the clear at the end of every map load and
no other value, across warps, a Goburimon beaten on MAYO03 (trigger 246 set, so its MAPHEAD section places them),
Save Anywhere and CONTINUE [run 2026-12-04: `verify_maps.py entrance_skip`, port 7898]. So every map load reads its
MAP. A battle overwrites `GENERAL_BUFFER` (2.4) but re-reads only the TFS; the warps and collision it does not rebuild
live in `MAP_WARPS` and `MAP_COLLISION_DATA`, which keep the written door [same run]. The buffer's MAP bytes do not
survive the battle and nothing needs them.

**A served MAP's records come before its section places them.** So the port can make a record any Digimon by
writing the record's typeId into the MAP it serves, and `SET_DIGIMON` (which places a record only when its type
matches the record's, 3.8) then finds it. On a pack row, a write trace over `MAP_DIGIMON_TABLE[0].typeId` and
`ENTITY_TABLE[2]` saw, on walking in: the typeId cleared to 0xFFFF, then set to the served file's 0x3C by
`loadMapEntities` (ra 0x800A9BD8), both at frame 4592; then `ENTITY_TABLE[2]` set by the interpreter's `SET_DIGIMON`
(ra 0x80103628) at frame 4618 [run 2026-12-05: a throwaway probe on dw.test's screen with the glade's built pair,
port 8501]. The same order holds with a pack Digimon: record 2 of AFAC2's file, served as the bound slot 0xB4
(0x800A9BD8, frame 4820), then placed (0x80103628, frame 4832) [run 2026-12-05: `tools/verify_maps.py cast`, port
8502]. So a pack screen's cast is bound when its row is bound, its section's `SET_DIGIMON` types are written into
the served records, and nothing is bound at serve time (`content/content_maps.h`, CHARACTERS).

**The first partner.** `newGameScene` runs `newGameStateMachine` every frame (`src/main/main.c:3727-3770`,
`src/shop/script_menu.c:1144-1260`). Its two selections are `showNewGameSelection` (`showMapheadSelection` with 2
options: `SCRIPT_TEXTBOX_MODE` 2, `SCRIPT_NEXT_STATE_2` 4 for the first and 8 for the second); the answer is the next
state plus the cursor (`src/main/script_textbox.c:981`), and the second answer alone writes pstat 0xFE (states 8 and
9). `main` then gives type 3 for pstat 0xFE 0, else 17, to `initializePartner` and `setDigimonRaised`
(`src/main/main.c:3438-3456`) [code]. Measured on a new game from blank cards: answers (0, 0) give Agumon,
`moves[0]` 0x2E and Spit Fire learned; (0, 1) give Gabumon, 0x30 and Little Horn
[run 2026-11-30, `tools/verify_starters.py stock`, port 17750]. Who writes the partner's numbers, by a write trace
over the same new game: `initializePartner` writes `moves[0..3]` (0x800A4640-0x800A46E0), the vab id and the lifetime
360 (0x800A45B4) at frame 4609; nothing rewrites those later. The base stats are written by the intro script's
SET_STAT ops (`scriptInstruction28to3F`, 0x801030DC, `src/main/script_interp.c:1180-1190`) at frame 8309, after
`initializePartner`, so they are the same for either partner; an earlier write at frame 2714 comes from
`loadSavegame` (0x80112E94) [run 2026-11-30, port 17750]. Whether anything reads pstat 0xFE after the questions is not
measured: the debug server's read trace (`rtrace_*`) records MMIO reads only, never RAM
(`psxrecomp/runtime/src/debug_server.c`, `debug_server_trace_mmio_read`, called from the MMIO read wrappers).

### 3.3 MAP container and setup block
Little-endian. u32 offsets from file start, consumed in order by `loadMap`: setup, n8 x 8bpp TIM, n4 x 4bpp TIM,
objects (only if n8 or n4 is nonzero), entities, collision. A row's counts must match the file: wrong ones give a
missing HUD, coordinates near -32640 and dead warps [Horizon]. The setup block is all i32 (`src/main/map.c:4143-4210`):

| Word | Field | Use |
|---|---|---|
| 0-2, 3-5 | `vp`, `vr` x,y,z | Camera position and look-at point, doubled by the game into `GS_VIEWPOINT` 0x80185BA8 |
| 6-23 | 3 lights | vx, vy, vz, r, g, b each. `GsSetFlatLight`, copied to `MAP_LIGHTS` for time of day |
| 24-26 | Ambient | Dead: read and ignored, `GsSetAmbient(0x800,0x800,0x800)` is fixed |
| 27 | Projection | `GsSetProjection`, `VIEWPORT_DISTANCE` 0x80134ED4. 52 stock values, commonest 1813, 927, 772 |
| 28-31, 32-35 | Regions A, B | See below |
| 36, 37, 38+ | W, H, W*H tile ids | Grid in 128 px tiles, int8. Ids sit in `MAP_TILES`, only ever compared with -1; tiles are consumed in order |

**Regions.** `loadMapSetup` checks A0, B0, A1, B1 and so on, stopping at the first slot equal to
`RAISE_DATA[partner].favoredRegion`: A sets `partnerAreaResponse` 1 (liked), B sets 2 (disliked), no match 0
(`src/main/map.c:4187-4200`). -1 never matches, so the glade is neutral. Ids: 0 heat, lava, underground; 1 cold; 2 holy;
3 machines; 4 water, jungle, swamp; 5 plains; 6 dark; 7 insects; 8 safe, baby [Horizon]. Liked: happiness +1, tiredness
-2 per 1200 area ticks, sleep recovery x1.2. Disliked: happiness -1, tiredness +1, recovery x0.8, and sick once
`areaEffectTimer` passes 12000 (`src/main/partner_impl.c:1354-1357,1393-1401,1858-1866`).

### 3.4 Camera
The backdrop is a prerender and the 3D layer must project onto it. INTERNALS 3.2 reports this checked against the stock
art of all 242 maps; the painted glade matches in game within 1 px [run]. World +Y is down, floor y = 0 [run].

```
vp = 2*(s0,s1,s2)   vr = 2*(s3,s4,s5)   h = s27   W,H = s36,s37   (s = setup words)
f = norm(vr - vp)   r = norm((f.z, 0, -f.x))   d = f x r
q = P - vp          u = 64W + h*(q.r)/(q.f)    v = 64H + h*(q.d)/(q.f)   (backdrop pixel)
```

Camera follow never changes the view: it scrolls backdrop and 3D layer together, keeping `cameraX + DRAWING_OFFSET_X =
64W`, and likewise in Y with `64H` (`src/main/map.c:4265-4272,4374-4379`). `cameraX` starts at `64W-160`, shifts to
centre the tamer, and clamps to `0..128W-320`, `cameraY` to `0..128H-240` (`src/main/map.c:4381-4395`). It follows only
in `GAME_STATE` 0, tamer state 0, with `CAMERA_FOLLOW_PLAYER` set and a d-pad direction held (`src/main/map.c:4472-4495`).

**Scripted camera moves.** `MOVE_CAMERA_TO_ENTITY` / `MOVE_CAMERA_TO` put type 7 / 6 in `SCRIPT_MOVEMENT[10]` (0x801BE72C),
and `WAIT_FOR_ENTITY 200` (`4A C8`) waits for that slot (`src/main/script_interp.c:1331-1352,1455-1470`). The move is object
0xFB1 running `tickCameraMovement`. On its first tick it computes the target `CAMERA_MOVE_DIFF_X/Y` (0x80134DD4, a
`DRAWING_OFFSET` value), which centres the entity. That target is clamped to the `DRAW_OFFSET_LIMIT` pair, the drawing offsets
of the two map edges (0x80134DB6..BC). The move then steps by (distance / speed) per frame, plus 1 for the first
|distance % speed| + 1 frames. It ends only on a frame where both axes are either clamped by `cameraIsAtEdge` or exactly on
target (`src/main/map.c:4855-5050`; `checkCameraMovement`, `CAMERA_REACHED_TARGET` 0x80134DAC, `CAMERA_HAS_TARGET` 0x80134DAD).
On stock the two clamps agree, so every move ends. Each recruit ends `"X joins the city!"`, `50 00 FD 0A`, `4A C8`, then the
tamer's next line. A `1A` page whose next op is not `1A` stays on screen after X until the next `1B` (`advanceTextbox`,
`src/main/script_textbox.c:881-910`), so a move that never ends looks like a box that will not close. All 221 DG scripts
together hold 245 `MOVE_CAMERA_TO*` and 229 `4A C8` (decoded).

**Widescreen and the camera clamp.** Native-wide replaces `cameraIsAtEdge` (`dw_ws_camera.c`) and keeps `cameraX` in
[m, 128W-320-m] (m = 53 at 16:9). The move's target is still clamped to the vanilla pair, so it can lie up to m px past the
widened bound. Then:
- Past the bound by at least the speed: the per-frame step crosses the bound every frame, so the clamp reports it and the move ends.
- Past it by 1-8 px: only the +1 remainder steps cross it. After those, the camera sits on the bound and `DRAWING_OFFSET_X` never
  equals the target. If Y needed more frames than that window, the move never ends.

Reproduced on Agumon's recruit (map 109, script 105 section 6), with the tamer moved so the target was 4 px past lo = 53 and
the camera parked on lo, 30 px below the top clamp. After X: `ACTIVE_INSTRUCTION` 0x4A, `WAIT_FOR_ENTITY_ID` 0x0A, slot 10 type 7,
`CAMERA_HAS_TARGET` 1, `CAMERA_REACHED_TARGET` 0, camera X 53, `DRAWING_OFFSET_X` 267 against a target of 271, trigger 203 set,
and "Agumon joins the city!" still on screen. Widescreen off, the same pokes finish [run 2026-11-13:
`tools/verify_ws_camera.py hang`, `hang --off`]. Unforced, on map 109: arriving by exit 1 (west) parks the camera on lo with
the Y offset at up to 12 px, but Agumon meets the tamer where the target is at least 53 px past the bound, so the move finishes.
Exit 2 (east) is the same on hi, and exit 0 has Y clamped. None of 7 meetings hung [run 2026-11-13: `verify_ws_camera.py
natural`]. The fix treats a camera standing on the bound its move's target lies past
as clamped, only while `CAMERA_HAS_TARGET` is 1, so the follow camera is untouched (`dw_move_parked_at_bound`).

### 3.5 TFS, tiles and time of day
Layout (`src/main/map.c:4225-4263`): a u32 the game skips (not `W | H<<16` on 13 stock maps, MAYO10 and TROP03 among them); u32 nCLUT,
truncated to i16; nCLUT x 256 u16 BGR555 palettes, uploaded to VRAM `(0, 481+i)`; then per non -1 grid slot, in order, a
skipped u32 and 128 x 128 bytes of 8bpp pixels. Size = `8 + 512*nCLUT + 16388*tiles`, true of all 241 stock pairs; a -1
slot takes no bytes. Use nCLUT 1 with flag 0x40, or 3: stock has 108 and 130 of those, while MAYO01_2, TWNA02 and
MIST02 have 4-5 and overrun the 3 pointers of `MAP_CLUTS`, and MIHA03 has 1 with no flag, so its dusk and night palettes come from stale pointers [inferred]. Colour 0x0000 is the transparent texel and 0x8000 opaque black (PS1 GPU rule [inferred]),
which is why `tools/gen_newmap.py` reserves index 0. Tile (col, row) goes to VRAM `(768 + 64*(col%4), 128*(row%3))`, drawn
through the live palette at row 480 and at OT 0xFFF, behind everything (`src/main/map.c:4006,4252-4258,4346-4347`). VRAM
holds a 4 x 3 window; `handleTileUpdate` uploads a new column or row from RAM as the camera moves
(`src/main/map.c:4659-4816`). `updateTileRow` tests -1 on the window's top row whichever row it loads, so a -1 slot can
blank a real tile or upload from NULL (`src/main/map.c:5223`): nine stock maps have them, new maps should not.

**Time of day.** `updateTimeOfDay` applies on load (`src/main/map.c:4316-4333`): hour 6-15 CLUT 0, lights x1; 16-19
CLUT 1, r x1, g and b x0.7; 20-5 CLUT 2, all x0.5. Flag 0x40 loads CLUT 0 with no scaling and no fades
(`src/main/map.c:3968,4311`). Otherwise a fade starts when `CURRENT_FRAME % 1200 == 0` at hour 16, 20 or 6, blends row
480 over 25 frames in `GAME_STATE` 0 and then switches the lights (`src/main/map.c:3969-3981,4545-4602`). 1200 frames
are one game hour at time speed 0 (`src/main/clock.c:96-146`). `verify_newmap` sees an authored map's palettes go live at 16:00 and
20:00 [run]. Sprites with clut -1 follow by sampling row 480; sprites with their own CLUT do not [inferred].

### 3.6 Map objects and sprites
TIMs upload to the rect in their own header, and all 580 stock TIMs fall inside x 384-767, y 0-255: three 8bpp pages
128 halfwords wide, or six 4bpp pages 64 wide. An 8bpp CLUT uploads unless its row is 480, which is how a sprite samples
the live palette (`src/main/overworld.c:388`). Only the first 4bpp TIM uploads its CLUT, cut into 16-colour rows at
`(16*i, 486)` (`src/main/overworld.c:405-413`). The object block is i16 with no bounds checks: nDefs, nDefs x {texX,
texY, w, h, x, y, z, clut, trans}, into 180 rows (FACT08B has 186); nInst, nInst x {frames[8], times[8], x, y, flag},
into 188 slots (TRAI00 uses all) (`src/main/overworld.c:331-374`).

| Field | Meaning | Source |
|---|---|---|
| `texX`, `texY` | `texX/256` picks the page, `texX%256`, `texY%256` are the UV | `src/main/overworld.c:753-773` |
| def `x,y,z` | World anchor for depth only. OT = GTE z >> 2 of the first real frame's anchor, minimum 0x23, 0x1000+ becomes 0xFF6, y = 0x2710 forces 0xFFE, flag 0x80 forces 0x1E. Models sort on the same scale (`src/main/model.c:2919`), so anchor where the object meets the ground [inferred] | `src/main/overworld.c:431-462` |
| `clut` | -1: 8bpp, row 480. 0-15: 4bpp, `(16*clut, 486)`. 16+: 8bpp, row `clut+468`. Stock: -1, 0-8, 16-18 | `src/main/overworld.c:762-773` |
| `trans` | 4 opaque, 0-3 GPU blend mode. Blending needs the texel's STP bit [inferred] | `src/main/overworld.c:506-510` |
| `frames`, `times` | Definition ids, -1 ends the loop, -2 a blank frame. Times are frames per step, u8 in RAM | `src/main/overworld.c:490-545`, `include/dw/map.h:41` |
| inst `x, y`, `flag` | Backdrop pixel of the top-left corner. Flag 1 hides (the cleared default), 0x80 snowflake; stock files use 0 and 1, script op 0x57 changes it | `src/main/overworld.c:326,496,737-740` |

### 3.7 Entity block: MapWarps
It comes first, is 120 B, and is **six parallel arrays**, not ten records, copied to `MAP_WARPS` 0x80138730
(`src/main/tamer.c:158-165,390`). There is no warp count. All i16[10]: `spawnX` +00, `spawnY` +14, `spawnZ` +28,
`rotation` +3C, `targetMap` +50, `targetExit` +64. -1 means no target; a live doorway at -1 can fade to black [Horizon].
The warp cell code reads `targetMap` unchecked into `TARGET_MAP`, a u8, so a live cell 110+n on a slot whose target is
-1 asks for map 255 (`src/main/tamer.c:694-698`) [code]: a slot with no target needs its cells to be something else.
The port's pack screens wall them (0x80, 3.9) [run 2026-12-04: `verify_maps.py rows_exhausted`, the walled exit did
nothing].

Slot n is one pair: spawn n is where you appear via exit n, and cell 110+n leaves through n, setting `CURRENT_EXIT =
targetExit[n]`, `PREVIOUS_EXIT = n` (`src/main/tamer.c:694-698`). Fleeing returns to spawn `PREVIOUS_EXIT` of
`PREVIOUS_SCREEN` (`src/main/script_interp.c:1933-1935`); slot `CURRENT_EXIT` aims the tamer's flee run back along its rotation
if he is still on his start cell (`src/main/battle_tick.c:149-163`). The partner lands 200 units behind the tamer by quadrant, facing rotation + 0x800
(`src/main/tamer.c:400-410`). Stock `spawnY` is 0 on 2,402 of 2,410 slots; y 2600 puts the partner above the enemy and
the battle never ends [Horizon]. Keep arrivals 2 cells off their own exit, and wild Digimon farther from any arrival than
tracking range + 300, or a fade-in fight can start with no enemy [Horizon].

### 3.8 Entity block: map-Digimon records
Then an i16 count and the records, all i16, read only with row flag 0x80 (`src/main/overworld.c:1035-1084`); without it
the word is ignored and can be anything (up to 63 on the 18 stock maps without it). Stock has 0-8 per map, 48 maps use all 8, 989 records in
total. 84 B + 6 per waypoint. Slot n is `ENTITY_TABLE[n+2]`, `MAP_DIGIMON_TABLE` 0x8013CB50 (8 x 0xC4), `NPC_ENTITIES`
0x80155828 (8 x 0x68). Everything is re-read from the file on each map load.

| Word | Off | Field | What it really does |
|---|---|---|---|
| 0 | +00 | `typeId` | `SET_DIGIMON`'s type must match or nothing spawns, silently (`src/main/overworld.c:1095`) |
| 1 | +02 | `followMode` | See below. Stock: 12 x441, 1 x372, 2 x175, 16 x1 |
| 2-7 | +04 | pos, rot x,y,z | Spawn, home and centre of the tracking square; starting rotation, y is the facing |
| 8 | +10 | `trackingRange` | Half-width of the square on x and z (`src/main/overworld.c:1391-1394`). Drives looking and chasing only, **not fights**: 385 stock records have 0 |
| 9 | +12 | `unk2` | Dead. No reader outside the loader; 0 on all 989 |
| 10 | +14 | `scriptId` | DG section run on contact, and this NPC's id in scripts (`src/main/script_value.c:131-150`). Stock 5-12 |
| 11-14 | +16 | hp, mp, current HP, current MP | Base, then starting values applied each visit; 15 stock records differ. After any battle on that load, current is reset to base (`src/btl/battle_setup.c:184-193`, `src/btl/battle_main.c:755-762`) |
| 15-18 | +1E | off, def, speed, brain | Battle stats. Brain below 297 can go senile (`src/btl/battle_main.c:546-552`) |
| 19 | +26 | `bits` | Paid on a win, summed over enemies (`src/main/battle_ui.c:306-309`). Stock max 9999. No merit or drop field exists; drops come from `DIGIMON_DATA` |
| 20 | +28 | `chargeMode` | Dead for enemies: replaced at the first decision by random 0 or 1, or 2 off screen (`src/btl/battle_main.c:639-644`) |
| 21 | +2A | `unk1` | Live despite the name. 1: keeps the partner as target, no bonus. 0: 71% retarget at an enemy that hit it, +20 weight on range 3 moves while another enemy lives. Other: retarget, no bonus (`src/btl/battle_main.c:3697-3704,3840-3846`). No effect in a solo fight |
| 22-25 | +2C | `moves[4]` | 0x2E + index into `DIGIMON_DATA.moves`, 0xFF empty; species 60 with 0x3C gets tech 0x70 instead (`src/main/utils2.c:338-341`). Only slot 3 can fire a finisher (`src/btl/battle_main.c:617`) |
| 26-29 | +34 | `movesPrio[4]` | Pick weights (`src/btl/battle_main.c:3820-3873`). Dead on a finisher slot. An empty slot keeps its weight and means an 80 frame wait. Keep one usable slot weighted or the pick reads past the array |
| 30-32 | +3C | flee x,y,z | Not a destination: on a win with trigger 1 clear (`src/btl/battle_main.c:925`), read once as a bearing when anim 0x2C ends. The enemy walks on by root motion, no collision or stop, until all enemies are outside a 320x240 box, with no timeout (`src/btl/battle_main.c:948-961`). Only a species whose anim 0x24 does not loop or has no forward motion can hang here [inferred] |
| 33-41 | +42 | Waypoint count, `aiSections[8]` | Count unchecked, array holds 8, stock max 8 (`src/main/overworld.c:14,1078`). Steps in order: 0 wait, 1 walk (anim 2), 2 run (anim 4), -1 restart; step i uses waypoint i (`src/main/overworld.c:1363-1386`) |
| 42+ | +54 | Waypoints x,y,z | Wait: x is the frame count and the timer is int8, so over 127 never finishes (`src/main/overworld.c:36,1707-1709`); no stock wait exceeds 127. Walk, run: done on reaching the target's collision cell (`src/main/overworld.c:1770-1778`) |

Records appear only when a script places them, normally the MAPHEAD section: `LOAD_DIGIMON type`, then `SET_DIGIMON type slot autotalk`,
which also sets `isOnMap`, so a beaten enemy returns on the next load (`src/main/overworld.c:1114`). Autotalk 1 runs the
section on contact from either side; 0 needs a fresh confirm while touching; other values never fire; all need no script
running (`src/main/tamer.c:669-679`, `src/main/overworld.c:1324-1337`). Contact is a one-step-forward box test of +/-
radius from `DIGIMON_DATA`; a fresh confirm while standing adds 50 units on the facing side (`src/main/map.c:3414,3763-3779`). Contact
only runs the section: a fight comes only from `START_BATTLE` in a script. Waypoints pause while a mode is looking or chasing.

| followMode | Start test | Behaviour (`src/main/overworld.c:1239-1304`) |
|---|---|---|
| 1, any with no case | None | Waypoints only |
| 2, 11 | Square | Idle anim, turns toward the tamer at 0x71 per frame while inside |
| 3, 4, 5, 12, 13, 14 | Square | Walks, then runs, to where the tamer was seen; on arrival or contact waits 40 frames, walks home (`src/main/overworld.c:1548-1624`) |
| 6, 15 and 7, 16 | Radius: `dx + dz`, signed and unsquared, under `(range*6/10)^2`, so a half-plane, always true at range 237+ (`src/main/overworld.c:1454-1459`) | Chases with anim 2 (6, 15) or anim 4 (7, 16) while the test holds, returns home in that anim, waits 80 frames (`src/main/overworld.c:1626-1693`) |
| 8, 9, 17, 18 | Square, then radius | Same with anim 2 |

### 3.9 Collision
Last block: 10,000 bytes, 100 x 100, copied to `MAP_COLLISION_DATA` 0x801AF398, index `tx + tz*100`
(`src/main/map_collision.c:23-30,45`). Triggers need `TAMER_STATE` 0 (`src/main/tamer.c:684-712`).

| Byte | Effect | Gate |
|---|---|---|
| 0 | Floor | |
| 1-50, 121-127 | Nothing | On no stock map |
| 51-79 | Runs the DG section of that number on step | No script running. Fires again whenever idle and still on the cell |
| 80-109 | Runs it on a fresh confirm press | No script running |
| 110-119 | Warp through slot n | Warps do not check for a script |
| 120 | Runs MAPHEAD section 0x4E2 | Partner has `CONDITION_POOPY` (mask 8), no script running |
| 0x80-0xFF | Wall, no trigger | Any byte with bit 7 blocks (`src/main/map_collision.c:95,140`). Stock uses only 0x80 |

Stock values are 0, 51-73, 81-86, 110-114, 116, 120, 0x80. A section missing from the script makes `SCRIPT_POINTER` NULL;
only 0xFE is null-checked (`src/main/script_interp.c:2253-2255,2703`). Op 0x7C walls cells (`src/main/map_collision.c:190-204`).

The wall test looks a full radius ahead and half a radius sideways: moving along z it checks cells across `x +/- r/2` at
`z +/- r`, and the mirror for x (the two functions' names are swapped) (`src/main/map_collision.c:57-146`). The tamer's
radius is 100, so a one-cell lane is impassable, and his centre never stands in a row touching a wall, so a warp strip
against a wall must be two rows deep. The MAYO03 entrance shows this: it fired only with the wall row changed too [run].

### 3.10 Coordinates and rotation
```
tx = x/100 + 50 - (x<0)     tz = 50 - z/100 - (z>0)     (C truncation; src/main/map_collision.c:37-44,150-157)
cell centre = ((tx-50)*100 + 50, (50-tz)*100 - 50)
```

The world spans +/-5000 on x and z, 100 units a cell, +x toward column 99, +z toward row 0 (this project calls them east and north; the camera decides how they look). Rotation is 12-bit, 0x1000 a full
turn (`src/main/map.c:3396`, `src/main/math.c:32-77`): **0 faces -z, 0x400 -x, 0x800 +z, 0xC00 +x**. Horizon's `world.md`
(0 as +Z) and `maps.md` (partner in front) are wrong here. Tamer headings are multiples of 0x200 relative to the camera:
`_atan(vpz-vrz, vpx-vrx)` rounded to 0x200, plus 0 for down, 0x400 left, 0x800 up, 0xC00 right, +/-0x200 for diagonals
(`src/main/tamer.c:558-585,601-603`). `rotateEntity` has no branch for an exact 0x800 difference, so that turn never
finishes (`src/main/overworld.c:1513-1540`): NPC tracking recovers when the tamer moves, but a script waiting with op 0x4A
hangs, and a talk section's first `SET_DIALOG_OWNER` queues a mutual look-at by itself (`src/main/script_interp.c:2741-2747`).

### 3.11 Hard-coded screens and limits on a new map
Screens with special code, none of them a free row: 0x58-0x60, 0x84-0x87 scatter the first 0x23 instances as snow
(`src/main/overworld.c:364-372`); 115-119, 121, 163, 220 mist (`src/main/overworld.c:481-485`); 101-103 warp crystals, 0xA5
training poop (`src/main/map.c:4073-4078`); 6, 8 FISH and 136 KAR (`src/main/fish.c:123`, `src/main/kar.c:10`); 0x83, 0x85,
0x86, 0x8D, 0xCF, 0xD3, 0xD7, 0xDA SHOP and 0xD0, 0xDF DGET (`src/main/script_common.c:257,346`); 18 screens where a
blocked line keeps an NPC out of a fight (`src/main/btl.c:109`); 0x8F no drops (`src/main/battle_ui.c:195`).

| Resource | Limit | Status |
|---|---|---|
| Grid | W*H <= 35: `tiles[35]` and `MAP_TILES` (`include/dw/map.h:49`). W <= 11, H <= 8: `handleTileUpdate` has window cases only up to there (`src/main/map.c:4665-4789`). W >= 3, H >= 2 keeps the clamps positive [inferred] | Read. Stock spans 3x2 to 10x3 and 4x8, max 35 slots (7x5, with 5 -1) |
| TFS, MAP size | 241 sectors, so 30 real tiles with 3 CLUTs (493,184 B of 493,568). Soft: MAYO01_2, TWNA02, MIST02 round to 242 and spill into `TEXTURE_BUFFER`. Largest stock MAP is MIST06, 268,692 B | Read; spill harmless [inferred] |
| Sprites | 3 8bpp pages, 180 definitions, 188 instances, 8 frames each | Read. Nothing checks them |
| Map Digimon | 8 records (`src/main/overworld.c:1161`); species below 0xB4 (`src/main/model.c:3369`) | Read. Count unchecked |
| NPC models | `LOADED_DIGIMON_MODELS` holds 8 and drops the rest (`src/main/script_interp.c:2561-2571`), but `NPC_MODELS` has 5 slots (`src/main/model.c:2698`). Same species shares a slot. Index k maps to page 0x16+k/2, CLUT `((k+2)*16, 488)` (`src/main/model.c:3400-3403`) | Read. Index 4 overlaps `SBOY.TIM`'s pixels and `SYSTEM_W.TIM`'s CLUT, so 4 are clean. A sixth returns NULL [not run] |
| Heap | `_end` to stack: 197,520 B (0x801BFB70-0x801EFF00, `src/main/main.c:3537-3538`). A map needs MMDs in whole sectors, plus bones x (0x88 + 0x52) per placed Digimon (`src/main/model.c:2829-2830`), plus 0x4800 while loading (`src/main/model.c:3299`). A failed `malloc3` reads to NULL (`src/main/model.c:3410-3414`). Only `model.c` and `std_setup.c` call it | Read. Stock free heap is 40.2 KB to 192.9 KB by screen [Horizon]. Vice's randomizer re-rolls two-group areas until combined model weight is at most 152,000, unit not stated [Vice]. The factory's screens by this formula (`heap_estimate` in `tools/gen_factory.py`, bones from `DIGIMON_DATA`, the field `model.c:2815` reads): AFAC1 56,954 B (3 workers), AFAC2 145,942 B (4 Guardromon, Giromon), AFAC3 137,578 B (4 small Mamemon, small Megadramon), AFAC4 105,280 B (Machinedramon, 78,588 B of MMD). Every model loaded, two-enemy fights were won on AFAC2 and AFAC3, and Machinedramon loaded and fought on AFAC4 [run 2026-11-13]. A Guardromon pair, a Tankmon pair and even the small Giromon (161) come to 165,550 B. **Measured** on the Black Market's proof screen (row 250, `tools/verify_market.py proof`, `Field.free_heap`, which walks malloc3's K&R free list from its rover 0x80115A24: headers {next, size in 8-byte units}): with every model loaded the free heap is 197,520 minus the estimate plus the 0x4800 load buffer, minus exactly 82 B: 8 block headers of 8 B (two MMDs, posData and momentum for three placed Digimon), 10 B of 8-byte rounding on the momentum arrays (bones x 0x52) and InitHeap3's 8 B end sentinel. So nothing else lives in this heap on a map: not the partner's model or bones (`applyMMD`, `src/main/model.c:3642`, loads an evolved partner into `PARTNER_MODEL_BUFFER`; its malloc3 branch is for entityType 0, which no caller passes). MetalEtemon (65) and two Fugamon (89): estimate 177,574 B, 38,296 B free in one block on the map, in the fight and after the win (less than any stock screen leaves, 40.2 KB [Horizon]), the same on stock, stock with the Expanded Roster, 1.5 and 1.5 with the roster [run 2026-11-21, ports 6803-6806]. MetalEtemon, Goburimon (80) and Fugamon: estimate 236,008 B, over the heap; the game died during the warp's load, seen as a connection reset [run 2026-11-21, port 6802]; that the heap was the cause is [inferred]. The screen the card resumes on (hdb-rewind's) had 125,728 B free. dw.content's load-time cast check (`CAST_HEAP_MAX`, `content/content_registry.cpp`) caps a pack screen at this measured rung, 177,574 B, over what can stand together under the screen's `when` conditions; Vice's 152,000 stays only as `HEAP_BUDGET`, the factory's own art budget in `tools/gen_factory.py` |
| MAPHEAD tail | 0x6070-0x61A8: 312 B for all new sections; the glade's took 20 until Part 8. Every row has a table entry to repoint. Free rows hold a filler binding script 180, a real cutscene: never ship one | Read. On stock the factory's 150 B were at 0x6084 (`MH_AT` in `tools/gen_factory.py`) until Part 8 Phase B, when its sections became pack-screen sections; 0x6070-0x6083 held the glade's section while it was a disc patch and is unused since Part 8. The glade is now a map folder: its section, like every pack screen's, is written when its row is bound, at MAPHEAD 0x65A8 + 93 x the row's pool index (table entries 256-511, free DG.SCN offset-table entries, 4.1; `SECTIONS` in `content/content_maps.cpp`) [code]. 1.5 puts its own new sections in the tail, up to 0x60DE; `glade-15`'s 20 B go at 0x60DE and `factory-15`'s 150 B at 0x60F2-0x6188, which leaves 32 B. A guardian's IF jumps to an offset from MAPHEAD's start, so `factory-15`'s sections are rebuilt at 0x60F2, not copied (`tools/gen_newmap_dw15.py`): on 1.5 each beaten guardian stayed away on the way back and confirm where it stood started nothing [run 2026-11-13: `verify_factory.py fights --dw15`] |
| DG script | 0x4000 B. No slot is free: MAPHEAD binds 1-198, cross-calls reach 199-221 | Read. Ids 227-236 were served from MMM.DAT by the `getScript` hook until Part 8 Phase B (2.3) [run 2026-11-13: `verify_factory.py walk`, `fights`, `boss`]; pack screens' ids 241-251 are served by dw.content (4.1); rows 223+ in MMM.DAT also run [run 2026-11-11] |

Unknown, and not to be assumed either way:
- What fails first on a busy map: heap, the 0x41000 effect heap, VRAM or SPU. Nobody has measured free memory on row 239
  with its boss loaded, or how many NPCs it can hold.
- `LOAD_DIGIMON` inside a talk: Horizon warns of hangs, but stock runs two in one dialogue section (script 43 section
  0x33) and no cause is known. Loading in MAPHEAD is the safe rule.
- Death scenes on a new row: a search of `src/dooa` and `src/murd` for `CURRENT_SCREEN` and `MAP_ENTRIES` finds nothing, the overlays were not read in full, and no test covers them.

Run: **an evolution on a new row** with the heaviest cast that fits. On row 250 (MMM.DAT files, MetalEtemon and two Fugamon loaded, 38,296 B of heap free) a partner evolved 2 to 4 times per run into the next level's first species and into the largest-MMD species of each level 2-5 below id 61 (Tanemon 44, Penguinmon 57, Kuwagamon 51, Etemon 42: 97,812 B of MMD). Every scene completed, control came back on the row with every NPC model loaded, and the free heap read 38,296 B after each one: the evolution takes nothing from malloc3's heap, and its end reloads the served TFS through the file hook (`partnerTickEvolving`'s `readMapTFS(CURRENT_SCREEN)`, `src/main/partner.c:776-781`) [run 2026-11-21: `verify_market.py` spike cases, stock, stock + roster, 1.5].

---

## 4. Scripts and text
Who stands on a map, what they say and when a fight starts are bytecode in two files, run by
`src/main/script_interp.c`. Every stock op's name and operands are in `include/dw/script.h:21-125`; this section covers
what that list does not say. "Stock decode" means every section of both files walked read-only with the decoder in
`tools/scan_trigger_ids.py`, 0 errors (it stops at `FB`; told to carry on through row bodies it finds no new trigger
ids). A bare `:NNN` stays in the last file named.

### 4.1 MAPHEAD.SCN and DG.SCN
**MAPHEAD.SCN** is at LBA 142982, 0x606E bytes, found through `FILE_OFFSET_TABLE` and read whole at boot into
`MAPHEAD_SCRIPT_BUFFER` 0x801B1D30, 0x61A8 bytes (`src/main/script_interp.c:2203`). It holds 281 sections: rows 0..254 and
26 specials 0x4C4..0x4E5. Its room is the tail 0x6070..0x61A8: 312 bytes for all 11 free rows, of which the glade's
section used 20 while it was a disc patch (until Part 8; now a pack screen's section goes past it, 4.1) and the factory's
150 started at 0x6084 (`MH_AT` in `tools/gen_factory.py`) until it became a map folder (Part 8 Phase B). Boot reads whole sectors, 0x6800 bytes (`src/main/file.c:91`), so anything past
the buffer lands in `SCRIPT_OFFSET_TABLE` and the table read straight after overwrites it [inferred].
It is read once: `initializeScripts` reads MAPHEAD and DG.SCN's table, and `main` calls it once at boot, after
`initializeHeap` (`src/main/main.c:3383,3401`); nothing else reads either file into those buffers [code]. A section
written at run time stays: a write trace over MAPHEAD and the DG table up to 0x6940, from the field on, saw no write
but the port's own across warps, a pack screen's map loads, a battle and its TFS re-read [run 2026-12-04:
`verify_maps.py serve`].

**DG.SCN** is at LBA 142589, 0xC4800 bytes, ending where MAPHEAD starts, so no tail slack. The ISO directory finds it; the
start sector is cached after the first read (`src/main/script_interp.c:2793-2804`). Its first 0x2000 bytes are u32 offsets, read at boot into
`SCRIPT_OFFSET_TABLE` 0x801B7ED8 (`:2204`). `getScript(id)` reads table[id]..table[id+1] in whole sectors, unchecked, into
`MAP_SCRIPT_BUFFER` 0x801B9ED8, 0x4000 bytes, and caches the id in `ACTIVE_MAP_SCRIPT` (`:647-668`, `:2815`). Past 0x4000 a
script runs into `SCRIPT_STATE` [inferred].

- Id 0 means MAPHEAD, already in RAM (`:653`). Its block at 0x800 is a redundant copy; 0x2000..0x6FFF is never read.
- 1..198 are all bound by MAPHEAD rows (stock decode). 199..221 are library scripts, reached only by file jumps (`14`, `17`).
- table[222] = 0xC4800, the file's end, sets script 221's read size: never change it. table[223..511] is stale ASCII and zeros: a guard must expect it.
- **table[256..511] holds row sections.** Boot reads MAPHEAD into its 0x61A8 B buffer and DG.SCN's first 0x2000 B into `SCRIPT_OFFSET_TABLE` right after it (`MAPHEAD_SCRIPT_PTR` 0x801B1D30, `SCRIPT_OFFSET_PTR` 0x801B7ED8 live, on stock and on 1.5), and `getScriptSection` follows a u16 offset with no bound, so MAPHEAD offset 0x61A8 + 4k is entry k. Only `getScript` reads the table, for ids up to 222 (226 on 1.5), and no entry from 227 up is an offset into DG.SCN on either disc, so entries 256-511 (DG.SCN 0x400-0x7FF, MAPHEAD offsets 0x65A8-0x69A7) are free. The Black Market kept its row sections there while it was a DLL package: one guarded patch of DG.SCN at 0x400 (1.5's own DG.SCN at 0x400 on 1.5) and a MAPHEAD row pointer per row (`tools/gen_market.py`). Since it became the map folder `dw.market` (Part 8 Phase B) no package writes DG.SCN; dw.content writes the pool rows' sections from entry 256 (below). Row 250's section ran from there and loaded its cast [run 2026-11-21: `verify_market.py proof`, stock and 1.5; with
the generated `market-15`, every market screen on 1.5: `walk --dw15`, `boss --dw15`, ports 7726, 7731].
- 223..226 are free on stock: no package writes the table. Digimon World 1.5 owns 222-225 (its `table[222..226]`, 0xC5800..0xCD000, the last its file's size).
- 227..230 were the Abandoned Factory's screens, never in the table: `dw_newmaps.c`'s `getScript` hook served them from MMM.DAT sectors 1011-1014 until the factory became the map folder `dw.factory` (Part 8 Phase B); the ids and the sectors are unused now, and each screen's `script.txt` is served as its bound row's id. 231 was the Hidden Glade's boss script, sector 1015, until the glade became a map folder (Part 8); the id and the
sector are unused now, and the glade's `script.txt` is served as its bound row's id. 232..236 were the Black Market's (`dw_market_scripts.inc`, `tools/gen_market.py`), from sector 1016, until it became the map folder `dw.market` (Part 8 Phase B); 235 (row 250) ran [run 2026-11-21]; the ids and the sectors are unused now. 237..240 are Jijimon's house's (`dw_house.cpp`: 237-239 the house rows' served scripts, 240 the guide's advice; 4.11). Later maps start at 241. Each ran on arrival [run 2026-11-13: `verify_factory.py walk`, `fights`, `boss`].
- 241..251 are the pack screens' (`content/content_maps.h`): row 239+k (k 0-7) runs script 241+k, row 250+k (k 0-2)
  script 249+k. dw.content's `getScript` filter consumes those ids whatever is bound and serves the screen's compiled
  `script.txt`, compiled again at every call (the values it names rotate), or an empty section table when the row is
  unbound. A `warp` or `reward` naming a pack key with no value at that call (a screen with no row, an item that cannot
  bind) is compiled to nothing, with a WARN line and `content.map.script_skipped`, and the rest is served [run
  2026-12-05: `verify_maps.py rows_exhausted`; again with the 11 rows held by the screen being served, the one before and
  nine of the port's, run 2026-12-06, port 8640]. A screen whose MAP is read when no row is free first frees the rows
  only the screen being left holds (its exits' and warps' screens: the live warps are still its own then) and keeps what
  the loading screen names: the 11 rows held by a screen naming nine port screens and the next, walking on to that next
  screen freed the nine and bound its exit, whose live warp then led there and was walked through (`content.map.rows_reclaimed`)
  [run 2026-12-06: `verify_maps.py rows_exhausted`, port 8640]. Each pool row's load section is written when the row is bound, at MAPHEAD offset 0x65A8 + 93 x its pool
  index (rows 239-246 then 250-252, so 0x65A8-0x69A6: the whole of entries 256-511 of the table above, 1,024 B, which the DLL market's sections took
  until Part 8 Phase B; 11 x 93 = 1,023 B, one spare, and entry 512 follows). 93 B per row was 64 B in Phase A, when the market's block was held (`SECTIONS`, `SECTION_MAX` in `content/content_maps.cpp`, `CONTENT_MAP_SECTION_MAX`) [run 2026-12-06: `verify_maps.py cast_wide`, port 8660: six Koromon records on three `when`s made an 80 B section, written whole at 0x65A8 and read back, and records 0, 1, 4 and 5 stood; `cast`, `serve`, `flags`, `rows_exhausted`, ports 8661-8664, and the market, factory and glade walks, ports 8665-8667, at the new base], and the row's table entry is repointed there. It is `FB 00`, the script id and the row as u16s,
  `F5` as pstat 0xF5 (`variant`), `5D <font>`, `46 <type>` once per species and `47 <type> <slot> 00` per map-Digimon
  record of the served MAP, then `FE` [run 2026-12-04: `verify_maps.py serve`, row 239].

Both files share one layout: u16 first-body offset (0x468 in MAPHEAD), then {u16 section, u16 offset from the script
start} pairs ended by 0xFFFF, then the bodies. Only `setMapHeadActive` reads the first word (`:671-689`, `:2181-2188`).

No slot is free. The largest are 0x3800. Slot 118 (offset 0x55000, 0x800 bytes) was the cheap room: stock it is one bare END
as section FE, and only row 122 binds it. A row N in 223..254 pointing into `MMM.DAT` (entries 256+ held the Black Market's row sections until Part 8 Phase B, above) gives a script its own slot on stock
code: store (148668-142589)*2048 = 12,449,792 plus the sector offset, in table[N] and table[N+1], whole sectors [run 2026-11-11, row 223].
The scan tool stops at row 222, so it would not audit it. Savestates hold the cached script: test edits from a card [Horizon].

### 4.2 Section numbers
| Section | In | Meaning |
|---|---|---|
| 0..254; 0x4DE; 0x4E2 | MAPHEAD | Row section; lost battle and partner death (`src/main/script_interp.c:1926`, `src/main/partner_impl.c:1912,1943`); toilet tile (`src/main/tamer.c:692`). Other specials: items, tournament, shop, menu text [Horizon] |
| 5..12 | DG | Talk sections by stock convention: the number is the record's `scriptId` (5.4) |
| 51..79, 80..109 | DG | Cell of that value: run on step and while idle on it; run on a fresh confirm (`src/main/tamer.c:703-711`). Also fires on arrival (`:1391`) |
| 0xFE | DG | Arrival, after the map loads. The one section allowed to be missing (`src/main/script_interp.c:2702-2707`) |
| 0x47..0x49; 0x0B | Scripts 165, 178; 102, 168, 209, 213 | Loss continuations on the death rows, which jump to script 212; a species byte list, not code |

Any other section named but missing sets a NULL script pointer: talk, tile, `7B`, file jumps (`:680-684`, `:2711`).

### 4.3 How a row loads
A row section is `FB 00 script:u16 row:u16`, setup ops, `FE 00`; `changeMap` starts it and ticks it once (`src/main/map.c:5397`, `src/main/script_interp.c:2235-2241`).
`FB` stores `CURRENT_SCRIPT_ID` and `CURRENT_SCREEN_ID`, pushes a type 3 stack entry and calls `loadMap`, reading nothing
from DG (`:2844-2854`). The setup ops run music, `LOAD_DIGIMON`, `SET_DIGIMON`. Stock rows branch here, which is how an NPC
appears under a condition: `19 00 01 00 tt tt 18 00 oo oo 19 00` jumps to oo when trigger tt is set. `FE` pops the entry:
`readMapTFS`, `setupMap`, DG section FE (`:2697-2707`). No op reads `CURRENT_EXIT`, so an arrival cannot tell the way in.

### 4.4 The interpreter and the stack
`IS_SCRIPT_PAUSED` == 1 means no script is running, the opposite of its name. `tickScript` runs per frame while one is: text
box, scripted movements, pending map change, wait state (`67`, `64`, `4A`, `10`, `1A`), then ops (`:395-415`, `:600-632`). A
handler ends with `longjmp` 1 for the next op now, 2 to yield a frame, 3 to change map. An opcode outside 0x10-0x3F,
0x46-0x58, 0x5A-0x5F, 0x64-0x7E, 0xFB-0xFF ends the script silently (`:604-618`), so a wrong operand width fails by desync.

`scriptPauseGame`, the first time in a run, locks tamer and partner, stops the camera following, sets pstat 0 to 3 and stops
game time (`:2727-2751`). `1B` calls it; so do most entity ops. At the end boxes close, pstat 0 is restored, and only if a
pause happened do movement, camera and time come back (`:634-641`).

The stack is 8 entries of pointer, script id, type, argument, with no overflow check (`:2368-2374`). END (`FE`, `FF`) pops in
a loop until empty, by type (`:2691-2719`):
- Type 1, pushed by `13`, `14`: discarded. Only `15` returns, so an END inside a call ends the whole script.
- Type 3, pushed by `FB`: loads the TFS, sets up the map, runs section FE.
- Type 4, pushed by `4B`, `58`, `7B`, a fled battle: runs that section of `CURRENT_SCRIPT_ID`, by then the next map's; 0xFF none.

### 4.5 Jumps and calls
| Bytes | Op | Effect (offsets from the script's start) |
|---|---|---|
| `16 00 oo oo`; `13 00 oo oo`, `15 00` | JUMP_TO; JUMP_AND_LINK, JUMP_RETURN | Jump; call and return, in this script |
| `17 00 ss ss nn nn`; `14 ..` same | JUMP_TO_FILE; _AND_LINK | Load script ss over the buffer (a disc read unless cached), enter section nn; as a call, the return re-reads the caller (`:722-737`) |
| `18 pp cc cc oo oo..` | SWITCH | Index by pstat pp; past the end takes the last entry (`:749-758`) |
| `4B ss ee nn` | WARP_TO | Map ss, exit ee, then section nn there (`:1402-1411`) |
| `58 pp`; `7B nn` | TELEPORT; SECTION_ON_EXIT | Map and exit from pstats pp, pp+1; run section nn after the next map change |

**IF** is `19 00`, entries of a condition byte, a pad 00 and operands, then the exact byte `19 00`. Each test updates one
result: bit 0x80 ANDs, 0x40 ORs, neither replaces (`:917-998`). `cond & 0x38` picks the entry:
- 0x00, u16 trigger: low bits 0 tests set, otherwise clear.
- 0x08, u8 pstat, u8 value: low bits pick ==, !=, >=, <=, >, < (`:1001-1027`).
- 0x10, u16 offset: jump if the result is true. 0x18, u16 offset: jump if false; keep the low bits 0, since 0x19 ends the block.
- 0x20, by low bits (`src/main/script_value.c:183-386`): 0 stat, 1 card, 4 item: u8 id, u8 compare, u16. 2 move, 3 condition:
  u8, u8 negate. 5 money: pad, u8 compare, s32. Stat ids are in `include/dw/script.h:128-150`.
- One test and one jump, as dw.content's map scripts compile `if`: the trigger form `19 00 cc 00 tt tt 18 00 oo oo 19 00`
  is 12 B with the jump's u16 at +8; the item count `19 00 24 00 item op nn nn 18 00 oo oo 19 00` is 14 B, jump at +10;
  money `19 00 25 00 00 op s32 18 00 oo oo 19 00` is 16 B, jump at +12 [code; offline: `test_content_check.py
  MapScriptOps`]. The compare byte is `scriptCompareValue`'s: == 0, != 1, >= 2, <= 3, > 4, < 5.

**SET_SELECTION** is `10 nn`, nn u16 offsets, `1A 00`, text, `12 00`, cancel code. Nothing falls through: confirm jumps to
the chosen offset, and Triangle jumps to the end of the text plus 2 bytes unless trigger 0x31 is set
(`src/main/script_textbox.c:243-258,1040-1041`). Without the filler Triangle lands inside the next op. Stock puts a
`16 00` JUMP_TO there (DG 126 section 0x52: `0594 SET_SELECTION ->0614 ->0658 ->0664 cancel ->0610`, `0610 JUMP_TO
->0664`) [disc], and so does dw.content's `choice`, to its last case. A `choice` of 3 rows under `1B FD` took each
row to its case, and Triangle ran the last case (trigger 0x31 clear); the item and money forms above branched both
ways, `2B` past the purse left 0 [run 2026-12-06: `verify_maps.py ops`, port 8811].
- **One entry per row, 4 rows a box.** Box 0 is registered with 4 rows (`src/main/script_textbox.c:926`), and a named owner
  takes row 0 for the name (`cursorOffsetY` 13, `:1043-1047`). So a box draws 4 entries under owner 0xFF and 3 under a named
  speaker. A 5th or 6th entry is not drawn, yet the cursor still moves to it and confirm takes it: boxes of 3-6 entries each
  returned their last index under both owners, and the screenshots show rows 1-4 (no speaker) or the name and rows 1-3
  [run 2026-11-21: `verify_market.py box_size`]. The tamer as owner (`1B FD`, the speaker stock sets before its
  selections) is a named speaker too: his name on row 0, a box of 3 entries drawn whole, and of 4 entries rows 1-3
  drawn while the cursor on the 4th sat below the box and confirm still took index 3 [run 2026-12-06: Part 8 Phase C
  Task 4 step 0, a hand-assembled talk served by `content map test-script`, port 8810]. Stock agrees: it has 327 distinct selections (338 counted once per section that reaches one), 194 with 2 entries, 130 with 3 and 3 with 4, all three of those in script 209 under owner 0xFF [stock decode 2026-11-21: `dis_script.disassemble` over every section of DG scripts 0-221].
- **`07` works inside a selection.** The rows go through the same `showTextbox` as `1A`, so `07 pp` prints the name of the
  species in pstat pp from `DIGIMON_DATA` (`:1124-1133`; 1.5 reads its own moved table), and the cursor width counts its
  glyphs. `07 5F`, `07 60` rows showed Greymon and Devimon, read back from `TEXTBOX_LINES_BUFFER` (0x801BE174) [run
  2026-11-21: `verify_market.py spike`]. A pstat of 0xFF would read past the table: never show an empty entry's code.

### 4.6 Ops new content needs
Groups: 0x10-0x27 flow, text, triggers, pstats. 0x28-0x3F items, bits, dates, moves, cards, merit, stats. 0x46-0x58 entities,
camera, warp. 0x5A-0x5F sound. 0x64-0x7E routines, battle, delay, movement, spawns. Width is bytes after the op; `_` is a pad.

| Op | Name | Width | Operands |
|---|---|---|---|
| 1B, 27 | SET_DIALOG_OWNER, FADEOUT_HUD | 1 | id (4.10); box, 0 is the dialog box |
| 1A | SHOW_TEXTBOX | text | `_`, text (4.9); waits for a press |
| 1C, 1D; 1E, 1F, 20 | SET_, UNSET_TRIGGER; SET_, ADD_TO_, REDUCE_PSTAT | 3 | `_`, u16; `_`, pstat, u8 (add and reduce clamp to 0..255) |
| 28, 29; 2A, 2B | GIVE_, REMOVE_ITEM; ADD_, REDUCE_MONEY | 3; 5 | `_`, item, amount; `_`, s32. A give sets trigger 0 on failure, clears it on success (6.2) |
| 46, 79; 48, 4A | LOAD_, UNLOAD_DIGIMON; UNLOAD_ENTITY, WAIT_FOR_ENTITY | 1 | species; id, 0xFF to wait for every movement |
| 47 | SET_DIGIMON | 3 | species, slot, autotalk |
| 4E, 6C | ENTITY_WALK_TO, ENTITY_MOVE_TO | 7 | id, x, z, anim or duration in frames, u8 |
| 56, 6A | PLAY_ANIMATION, SET_AUTOTALK | 3 | `_`, id, value |
| 74, 75 | SPAWN_ITEM, SPAWN_CHEST | 5, 11 | item, s16 cell x, s16 cell z (0-99, not world units: `spawnItem` puts it at the cell's centre, `src/main/item.c:2437-2457`); item, x, y, z, rot (s16 world units), u16 trigger |
| 5D, 66, 67 | SET_BGM, START_BATTLE, DELAY | 1, 1, 3 | font; u8; `_`, u16 frames |
| 64, 49 | CALL_ROUTINE, CALL_DIGIMON_ROUTINE | 1 | Two number spaces (`src/main/script_interp.c:423-520,1661-1681`) |

**The purse and bag tests, as a price check uses them** (the Black Market's `service_talk`, `tools/gen_market.py`). `19 00 25 00 00 05 <s32 price> 10 00 <to> 19 00` jumps when money < price, and `19 00 24 00 <item> 05 <u16 n> 10 00 <to> 19 00` when the bag holds fewer than n of that item: the compare is the operand byte's low 3 bits (`scriptCompareValue`), money is compared unsigned and an item count is the amount in the first slot holding it (`getItemCount`, `src/main/item.c:2549-2560`; `scriptCompareMoney`, `scriptCompareItemCount`, `src/main/script_value.c:342-386`). Checking every one before taking any, then `2B 00 <s32>` and `29 00 item n`, makes the payment all or nothing [run 2026-11-21: `verify_market.py market`, `short_by_one` and `stages`].

**SPAWN_CHEST** (`75 item x y z rot trigger`, 12 bytes with the op; `src/main/script_interp.c:2122-2128`). `spawnChest`
(0x800E1870, `src/main/map_object.c:841-907`) takes the first of `CHEST_ARRAY`'s 8 entries (0x80150F00, 56 B: location
+0, tray +16, trigger u16 +48, item u8 +50, isTaken +51, the opening cell +52, +53) whose item is 0xFF; a ninth is
dropped silently. y is ignored and the chest snaps to its cell's centre (3.10). It walls the cells x-2..x+1, z-2..z+1
round its own (`setImpassableSquare`, `src/main/map_collision.c:161-186`) and opens from the cell 4 away on its
rotation: 0 z+4 (toward -z), 0x400 x-4, 0x800 z-4, 0xC00 x+4; any other rotation leaves that cell inside its walls.
`isTriggerSet(trigger)` at the spawn stands it open (isTaken 1, the tray at z -160) or closed. Every `changeMap`
empties the array (`emptyChests` from `unloadMap`), so the arrival places the chests again on each load; all 71 stock
chests are in arrival sections, unconditional, on triggers 650-716 [code; disc]. The take (`tamerTickTakeChest`,
0x800AA654, `src/main/tamer.c:1497-1600`; `TAKE_CHEST_STATE` 0x80134C94): an open chest draws the "empty" line (state
2); a closed one draws the item's name, `ITEM_NAME(item)` (state 0), and on Cross tests the room with `giveItem(item,
0)`: no room draws the full-bag line (state 1) and the tray closes with the trigger clear; room sets the trigger, and
the last Cross gives one [code]. A pack item and a pack flag work here: the box named the arena row's "Test Gem", the
bag gained value 128 and the band flag read 1; the chest stood open after re-entry and reopening gave nothing [run
2026-12-06: Task 2 step 0 probe, a hand-assembled `75` served by `content map test-script`, ports 8866 (native code
off) and 8867 (rebuilt)]. A full bag gave take state 1, the chest closed again with its flag clear and the bag as it
was; with a slot free the same chest gave one; an open chest's take state was 2 and gave nothing; chests placed with
stock item 0 on a set flag stood open [run 2026-12-06: `verify_maps.py chest`, port 8874].

**SPAWN_ITEM** (`74 item cx cy`, 6 bytes with the op; `src/main/script_interp.c:2117-2121`). The operands are cells:
`spawnItem` (0x800C4CC0, `src/main/item.c:2437-2457`) takes the first free `DROPPED_ITEMS` entry (0x8013D4E0, 11 of
16 B: sprite location +0, i32 type +8, i16 cell x +12, cell z +14; free when the type is 0xFF), the slots battle drops
also take (`spawnDroppedItems`), and draws it at ((cx - 50) x 100 + 50, (50 - cy) x 100 - 50); a 12th is dropped
silently [code]. The inverse, cx = floor((x - 50) / 100) + 50 and cy = 50 - floor((z + 50) / 100), is what dw.content
compiles a `[[pickup]]`'s x and z to: (-1250, 350) is `74 <item> 25 00 2E 00`. `changeMap` empties the slots
(`clearDroppedItems`), so a field item is placed again by every arrival, and no trigger records one taken. Stock gates
some with STORE_RANDOM into a pstat and an IF on it: DG 1's arrival opens `24 00 6E 63`, `19 00 0B 00 6E 27 18 00 42 00
19 00` (IF pstat 110 <= 39, else past the op), `74 2C 4E 00 1F 00` [disc: read 2026-12-06]; all 241 stock SPAWN_ITEMs
are in arrival sections [disc: the Phase C recon's full count]. The take: `checkItemPickup` (`src/main/tamer.c:618-656`) offers the first entry within one
cell of the tamer's (state 7, once until he leaves its reach), `tamerTickPickupItem` (0x800AA2F4, `:1400-1490`) names it
(`TAKE_CHEST_ITEM`) and on Cross tests the room with `giveItem(type, 0)`: no room says so (`TAKE_CHEST_STATE` 1) and
the item stays; room calls `pickupItem` (0x800C5490, `src/main/item.c:2639-2650`: `giveItem(type, 1)`, then
`deleteDroppedItem`) [code]. The port's call-original wrap `dw.content:pickup_item` on `pickupItem` (guard `27BDFFE8
00804821 3C028014 AFBF0014`) reads the entry first and, when the item was given on a pack screen, sets the pack flag of
every `once` pickup of that item on that cell (`content_map_picked_up`). A pack item lay at its cell with its value; a
full bag kept it on the field with its flag clear; with a slot free it gave one, left the field and set the flag
through the wrap; after re-entry the flagged one was not placed and a `once = false` one lay there again [run
2026-12-06: `verify_maps.py pickup`, port 8890].

Softlocks: a turn of exactly 2048 never finishes, so `4A` on that slot hangs (`src/main/overworld.c:1484-1546`); `ENTITY_MOVE_TO` to a
target ahead on the positive side by less than its duration never finishes, as the delta truncates to 0 (`src/main/tamer.c:1134-1175`).

### 4.7 Pstats
256 u8 at 0x801BE031. A save holds only 0..34: 0x17C bytes of `ScriptState` are 212 + 33 + 100 + 35
(`include/dw/script.h:158-164`, `src/main/main_menu.c:5058,5120`). 35 and up and the stack are cleared only at boot
(`src/main/script_interp.c:2205-2208`), so after the ending a Continue sees old values. "Free": no decoded script, no C constant.

| Pstat | Use |
|---|---|
| 0 | Time speed: 0 normal, 1 double, 2 half, 3 a script holding control. The pause itself comes from `stopGameTime`, and a running clock resets 3 to 0, see 8.1 (`src/main/clock.c:109-131`) |
| 1..6 | Prosperity, tournament day, id, Digimon, Sukamon backup (`include/dw/pstat.h:261-266`), show map name on warp (`src/main/script_interp.c:860-877`) |
| 7..15, 20 | **Free and saved.** Horizon's list agrees |
| 16..19, 21..44 | Scripts; 0x1C..0x1F also rise daily (`src/main/script_common.c:1425-1431`) |
| 45..99 | **Free, not saved.** Raw byte scans here are false hits. Also 104, 114, 115, 118, 124..199, 201..242. 90 is the Hidden Glade script's scratch count (`SCRATCH_PSTAT` in `tools/gen_newmap.py`) and, since Part 8 Phase B, the Black Market haul's too: a compiled `script.txt` counts in the compiler's scratch, 90, where `gen_market.py`'s bytes used 91 (`HAUL_SCRATCH`), free again now [run 2026-12-06: `verify_market.py boss`, the haul paid, port 8619]; 92..98 its service's hand-over to the responder (`content/content_services.cpp` since Part 8 Phase B, `dw_market.c` before; `docs/INTERNALS.md` 3.5) and 80..85 the price items its talk names (`ITEM_PSTAT`) [run 2026-11-22: `verify_market.py market` on stock, `--roster`, `--dw15` and `--dw15 --roster`, ports 7816, 7823, 7870, 7837]. 45 is the service's owner (`SERVICE_OWNER_PSTAT`, `content/content_services.h`): a pack script's `service` statement stores its talk section's number there before it jumps to script 252, whose talk speaks as that section; the lowest free one past 80..85 and 90..98, and no port code read or wrote it before [run 2026-12-05: `verify_maps.py service`, the box spoken by talk 7, port 8608]. 46 is the open pack-screen shop (`SHOP_PSTAT`, `content/content_mapscript.h`): a `shop` statement stores the shop's index + 1 there for `CALL_ROUTINE 8` and clears it after; dw.content's buy-list wrap and price restore read it; the next free one after 45 (17.11) [run 2026-12-06: `verify_maps.py shop`, pstat 46 = 1 with the list up and 0 after, port 8858] |
| 0xC8; 0xF3, 0xF4, 0xF6..0xF9 | Item stacks lost on the last defeat (`src/main/script_common.c:1350-1351`); routine outputs, other C use |
| 0xF5 | Music mode, set before `5D`: 0 day and night variants, 1 fixed, 2..10 forced pairs (`src/main/script_interp.c:1584-1637`) |
| 0xFA; 0xFB..0xFD; 0xFE; 0xFF | Predefined battle; its fighters as script ids, 0xFF none, which `START_BATTLE` turns into entity ids in place before the battle reads them (`src/main/script_interp.c:1902-1911`, `src/main/btl.c:232-241`); routine argument; last outcome: 0xFF lost, 0 fled, 1 won (`src/main/script_interp.c:1918`) |

### 4.8 Triggers
800 bits at 0x801BDFCD: bit N is byte base + N/8, mask 1 << (N%8), all saved. `tools/scan_trigger_ids.py` sees only scripts,
so it calls the bands C owns free.

| Ids | Held by |
|---|---|
| 0..4; 15..40 | Give-item failed (`src/main/script_interp.c:1110-1112`); no-flee fight (6.1); tamerless battle (`src/btl/battle_setup.c:70`); shop modes (`src/main/script_interp.c:430-438`). Cups won, tournament registration (`include/dw/trigger.h:805-828`) |
| 41 (0x29) | Set by section 0x4DE, consumed by `checkShopMap` (`src/main/script_common.c:3070`) |
| 44, 49 (0x31), 50 | No auto-face on the next pause, one shot; blocks cancel on a selection; game beaten once |
| 200..311 | 0xC8 + species, recruited or beaten. **Arena pools and cup unlocks read this band, all of it for a cup with no species list** (`src/main/utils2.c:602-618`, `src/dget/dget.c:375-387`); prosperity reads species 3..58 (`src/main/main.c:3908-3909`) |
| 364..382; 384..511 | Medals; shop stock (`src/main/script_common.c:3026-3036,1636-1641`) |
| 512..574; 575..626 | Raised, 0x200 + species below 63 (`:3011-3024`); Jijimon's recruit lines, 0x23C + species (`dw_roster_flags.c:10-13`) |
| 627, 628 | The Abandoned Factory's floor guardians beaten, AFAC2's and AFAC3's (`GUARD_TRIGGER` in `tools/gen_factory.py`): set in the win path, tested by an IF around the guardian's `46`/`47` in its row section [run 2026-11-13: `verify_factory.py fights` read each clear before its win and set after it] |
| 629 | The Abandoned Factory's reward paid (`REWARD_TRIGGER`): set in Machinedramon's win path only once all its items are in the bag (seven, eight since Part 9 Phase C), tested at its start so a later win pays bits only (6, the all-or-nothing give). The boss itself comes back on every visit [run 2026-11-13: `verify_factory.py boss`]. Since Part 9 Phase C the reward is 8 kinds, the Static Disk (`dw.moves:item/static_tempest_disk`) the eighth; while 629 is clear the win path first sets `dw.factory`'s pack flag `boss_disk`, and AFAC4's arrival gives the disk to a save with 629 set and that flag clear (6.2, the catch-up) [run 2026-12-13: `verify_factory.py boss`, port 12150; `verify_maps.py catchup_factory`, port 12120] |
| 640; 650..716 | Energy threshold met (`src/main/partner_impl.c:1546-1548`); chests opened. 716 is the top id any stock script names |
| 717..799 | **The Expanded Roster's raised flags**, 0x2CD + species - 63 (`dw_roster_flags.c:33-38`). Cards are shared, so a flag here marks a species raised. Horizon's allocator calls 717..788 free: not in this port |

| 630 | The Hidden Glade's haul paid (`REWARD_TRIGGER` in `tools/gen_newmap.py`): set in the glade boss's win path once every item of `HAUL` is in the bag and the bits are added, tested at the start of that path so later wins pay nothing extra. The boss comes back on every visit. A card that has it set loads and plays on the stock game, which never reads the id [run 2026-11-15: `verify_newmap.py reward`, then `off --card reward`, see 7.17]. Since Part 9 Phase C the haul adds the Bramble Disk (`dw.moves:item/bramble_snare_disk`); the win path sets `dw.glade`'s flag `boss_disk` while 630 is clear, and the glade's arrival gives the disk to a save with 630 set and that flag clear (6.2) [run 2026-12-13: `verify_newmap.py reward`, port 12140; `verify_maps.py catchup_glade`, port 12110] |

| 631 | The Black Market's MetalEtemon recruited (`RECRUIT_TRIGGER` in `tools/gen_market.py`): set in his win path on BMHD4 only once the whole haul is in (6.2), so it doubles as "haul paid". BMHD4 places him only while it is clear, the back room places him only once it is set and its goon only while it is clear (5.6; the row sections did it while the market was a DLL package, its `map.toml` casts' `when` lines since Part 8 Phase B) [run 2026-11-21: `verify_market.py boss`, port 7505: clear before, still clear after a refused haul, set after the paid one]. Since Part 9 Phase C the haul adds the Meteor Disk (`dw.moves:item/meteor_fist_disk`); the win path sets `dw.market`'s flag `boss_disk` while 631 is clear, and both BMHD4's and BMBR1's arrivals give the disk to a save with 631 set and that flag clear, one flag for both screens (6.2) [run 2026-12-13: `verify_market.py boss`, port 12160; `verify_maps.py catchup_market`, port 12130; `verify_market.py old_card`, port 12190] |

For a new flag use **632..639 or 641..649** (627..631 are the new maps'): no decoded script, C constant, computed path or plugin reaches them, so they stay
inert on a shared card with the mod off [not run]. `hasDigimonRaised` reaches them only for species 115 up, which stock never asks.

**The reserved band 0x8000-0xFFFE: pack flags and script calls (dw.content).** `getTriggerOffset` (0x80106CA8,
`src/main/script_interp.c:2659-2675`) is the only code that turns an id into a `triggers[]` byte and mask, and only
three jal reach it: `isTriggerSet` (returns to 0x80106450), `setTrigger` (0x801065D4) and `unsetTrigger` (0x80106610);
SET_TRIGGER, UNSET_TRIGGER and IF condition 0 all go through them (`:781,785,926`) [disc recon 2026-12-05: no other
jal or j to it]. Its first words are `00803821 04810004 30820007 10400002`. Each caller only dereferences what it is
handed, so any guest pointer and mask will do. dw.content overrides it (`content/content_flags.cpp`): an id below
0x8000 declines to the stock arithmetic; an id in the band is entry id - 0x8000 of the call table built at pack load
(a pack flag, a variable test or a variable action; `docs/CONTENT.md`, "Map scripts"), told apart by `$ra`, and the
override hands back the arena's `FLAG_SCRATCH` word with mask 1: a test's answer is its bit 0, set and unset of a flag
write the flag's bit themselves, and an action runs from `setTrigger` only. A flag's bit is in the arena's `FLAG_BITS`
(512 B, 4,096 flags across all packs; bit `n` is byte `n / 8`, mask `1 << (n % 8)`), numbered at pack load in the call
table's order; it takes no pack-variable row (Part 8 Phase C) [run 2026-12-06: `verify_maps.py flags`, port 8810: the
talks set and tested the bit with no gate row in the variable area; the bit survived a save state; a gate row holding 1
in a state (as the Phase B build kept flags) went to the bit at its load; a record entry in the Phase B form loaded
with the flag set]. 0xFFFF, the "none" of `src/main/utils2.c:561`, is never handed out. Without the override a band id would address `triggers[4096..]`, far
past the 100 bytes, so a script naming one is only ever served by dw.content. [run 2026-12-05: `verify_maps.py flags`, port 8441: two talks to dw.test's flags screen
showed the shut line, then the open line and the third; the band ids reached the override 4 times from `isTriggerSet`
and 3 from `setTrigger`, from no other `$ra`; the 100 trigger bytes were unchanged; the flag and variable survived a
save state, Save Anywhere and CONTINUE, and read 0 after NEW GAME and after CONTINUE on a card with no record entry]

**The take path reaches the override only through the interpreter's resume check.** Until its page has a rebuilt shard,
the chest take calls `setTrigger` from interpreted code: jal 0x800AA94C to 0x801065C0 (why that page is interpreted is not
measured; a patch in it would do it). `setTrigger` is compiled; its own jal to `getTriggerOffset` is a CPS call that returns to the interpreter
with the target as its published pc. Before psxrecomp `fix/override-on-resume` (a158dd01) the interpreter took that pc
as a plain transfer and ran the stock body: the band id 0x8000's arithmetic set bit 0 of 0x801BEFCD (in
`GLYPH_DRAWING_AREAS`, 0x1000 past the trigger bytes) and the flag stayed 0, so the chest stood closed and full again
after re-entry [run 2026-12-06: Task 2 step 0 probe, port 8865: `xprobe` showed the jal, RES site 3 (`XRES_EC_PC`) with
$ra 0x801065D4, then a branch to 0x80106CA8; `content.flag.set` 0]. The interpreter now consults the override tier on
a compiled callee's published pc as `psx_dispatch_impl` does, and the same probe set the flag with 0x801BEFCD unchanged
[run 2026-12-06: ports 8866 (native code off) and 8867 (rebuilt shards)]. A shard caller reaches it through the
dispatcher either way.

### 4.9 Text
`1A 00`, then pairs of bytes, high byte first: fullwidth Shift-JIS. The US font has 79 glyphs (`src/main/font.c:1391-1401`),
each with its own width (`:1406`):

| Bytes | Glyph | Width px |
|---|---|---|
| 82 60..79; 82 81..9A; 82 4F..58 | A-Z; a-z; 0-9 | 12; 8, but f and j 6, i and l 4; 8 |
| 81 40 | Space | The previous glyph's advance, not its own (`src/main/script_textbox.c:780-804`) |
| 81 42, 43, 49, 46, 47, 75 | . , ! : ; and apostrophe | 5 |
| 81 48, 76, 5F | ? and double quote (stock never uses it), backslash shape | 8 |
| 81 7B, 7C, 81; 81 9B, A0, A2, 7E | + - =; circle, square, cross, triangle | 12 |

Any other pair draws the triangle: the lookup writes it into the table's last slot and matches there (`src/main/font.c:1603-1609`).
Below 0x20 a pair is a control code with one operand byte (`src/main/script_textbox.c:1100-1238`): 01 colour, 04 pstat as a number, 05
tamer name, 06 partner name, 07/08/09 Digimon/move/item name from a pstat, 0A bits, 0B merit, 0C and 0E tabs, 0F half space; 03 takes 3.
- `0D 00` ends a row. `0D 00 00 xx` ends the text (`:1205-1223`). If the next op is `1A` the next page follows in the same
  box; otherwise the page waits for a press and the script continues.
- The dialog box is 262x59 with 4 rows, the first being the speaker's name, so 3 rows of text (`:923-926`, `:1076-1095`).
- Nothing wraps. The limit is pixels: a glyph starting at x >= 244 is not drawn (`src/main/font.c:21,1576`). By these widths
  stock's widest row is 248 px and only 2 rows pass 244 (stock decode, not measured on screen).
- **Names and other stored text** are mixed, as the routines read them: a byte below 0x80 goes through
  `convertAsciiToJis` (`src/main/sjis.c:63`), and a byte with the high bit set starts a Shift-JIS pair. USA stock names
  are plain ASCII. `drawString` maps `.` to 8142 and `'` to 8175 itself (`src/main/font.c:1739-1745`), but the textbox
  converts every ASCII byte (`src/main/script_textbox.c:773-774`), so ASCII `'` (8166) and `"` (8168) have no glyph
  there, and `"` none in `drawString` either. Of ASCII, only letters, digits, space and `. , ! ? : ; + - = \` reach a
  glyph on both. `content_text_to_game` (`content/content_text.h`) writes the pairs 81 75 and 81 76 for the quotes
  [decomp; not run on screen].
- `dialog_text` asserts 28 characters and `[A-Za-z0-9 .!?]` (`tools/newmap_engine.py`, used by `boss_script` and the factory's talk sections); 28 capitals are still 336 px. Its
  encode route cannot reach 81 75, since Shift-JIS has no fullwidth apostrophe. For an apostrophe or hyphen, emit the bytes.

### 4.10 The dialog owner
`1B id` names the speaker. If box 0 is not open the handler first sets the stored owner to id-1, so the first `1B` of a run
always counts as a change (`src/main/script_interp.c:771-777`). `setDialogueOwner` acts only on a change: it calls
`scriptPauseGame(owner)`, then creates box 0 on the owner (`src/main/script_common.c:2960-2969`). To reopen after `27`, send `1B`.

So `1B` must open a talk section. It arms the end of the script to give back movement, camera and time (4.4), and it creates
the box `1A` draws in; `1A` alone has no box [inferred]. 496 of the 625 stock sections 5..12 open with it, and 53 with an IF
(stock decode). A section started by talking also queues a mutual look-at on that first pause, unless trigger 44 is set
(`src/main/script_interp.c:2740-2750`). That turn can be the exact half turn of 4.6, so keep `4A FF` out of a talk.

### 4.11 Jijimon's house
- **Rows** [disc, code]: 218 = ROOM08, the small house (script 178); 205 = ROOM10, the grown house's front (165); 206 =
  ROOM11, its back (166). The town door (script 162 section 0x34) warps to 205 once trigger 220 (Angemon) or 214
  (Monzaemon) is set or prosperity (pstat 1) reaches 50, else to 218. Section ids of their scripts: 178: FE 36 5 6 7
  14 47 48 49 55 52 53 54 56 33; 165: FE 36 5 6 14 47 48 49 55 7 33; 166: FE 3C 5 6 7.
- **Records** (5.2) [disc, read with `tools/gen_house.py`'s reader and `verify_house.py record_count`]: ROOM08 4 (Jijimon s5, Tokomon s6, Botamon s7 at (-496, 0, 228), Airdramon s8, the last placed
  by no script), ROOM10 3 (Jijimon s5, Angemon s6 once recruited, Tokomon s7), ROOM11 4 (Botamon s5 at (-386, 0, 217),
  Monzaemon s6, Airdramon s7, Jijimon s8). The Airdramon scene (166 section 0x3C) runs `UNLOAD_ENTITY 5`,
  `UNLOAD_DIGIMON 1` and places Jijimon in slot 3. Botamon's talk (178 section 7) first jumps to script 209 section
  5, the developer menu (Sound Test, Warp Shop, Exchange), while trigger 54 is clear (it is set when the opening ends);
  then one of three random tips at prosperity 3 or more, else a care lecture; in ROOM11 (166 section 5) one line
  [disc, `tools/dis_script.py 178 7`].
- **A served row script works** [run 2026-12-01, `tools/verify_house.py trampolines`, `off`]: only a row's `FB` sets
  `CURRENT_SCRIPT_ID` (`script_interp.c:2844`); `JUMP_TO_FILE`, its `_AND_LINK` and `JUMP_RETURN` work by
  `ACTIVE_MAP_SCRIPT` and leave it alone; arrival (type 3) and a deferred section (type 4) call `getScript` on it
  (`:2697-2715`). With each house row's script id served as `JUMP_TO_FILE` trampolines, every talk opened the stock
  section's box from the stock script, the same first box as without, in 37-81 frames either way.
- **A talk** is the tamer's collision with the NPC and a fresh confirm while no script runs (`checkMapInteraction`,
  `src/main/tamer.c:659-680`); the partner's collision (10) wins; collision skips an NPC not on screen (5.1). A tamer
  set beside an NPC does not collide, one walking into it does; `TALKED_TO_ENTITY` (0x80134C9C) is slot + 2. Moving an
  entity needs anim.loc (+0x10, << 15) as well as posData's location, which each frame's root motion rewrites from it
  [run 2026-12-01].
- **Flights and trips** [code]: routine 10 is `tickBirdraTransport` (`script_menu.c:987-1045`), listing the
  destinations whose trigger is set (`BIRDRA_TRANSPORT_TARGETS` 0x8013024C: GCAN03 221, GIAS01 190, KODA00 188, FRZL06
  351, MIST05 147, BETL01 210); a pick runs MAPHEAD section 0x4E3, whose lines name speaker 5. Whamon's trips are
  `WARP_TO 152 1 255` and `WARP_TO 142 2 61` (162 section 0x37), behind `IF trigger 224 clear`. Recruit flags are
  trigger 200 + species: Birdramon 21 (221), Whamon 24 (224).
- **A record needs no file** [code; run 2026-12-02, `verify_house.py biyomon`]: `loadMapDigimon` keeps no count in RAM;
  `clearMapDigimon` first resets every slot's type (-1) and path (`overworld.c:1158-1180`), then it fills
  `MAP_DIGIMON_TABLE[i]` and the record fields of `NPC_ENTITIES[i]` for each file record (the rest of a slot past the
  count is as the room before left it), and `scriptSetDigimon` only checks the slot's type (`overworld.c:1025-1097`). A
  slot written whole after the load (from `loadMapCollisionData`, before the row's setup ops) and placed with
  `LOAD_DIGIMON` / `SET_DIGIMON` from an arrival section stands, talks and draws like a file record. The stock NPC
  defaults (Jijimon's and Tokomon's records alike): follow mode 1, tracking 1000, stats 500/500/500/500/50/50/50/50,
  bits 100, charge mode 1, unk1 1, moves 46 51 53 255, priorities 50 30 20 0, flee (2718, 0, 202), one waypoint
  (10, 0, 0), which for AI step 0 is the frames to wait (`tickWaypointWait` compares the wait timer with its x), AI
  sections 0 then -1. MapDigimonEntity: type +0, path +4 (waypoints, AI sections +132, active +148), pos +168, rot
  +174, tracking +180, follow mode +188 (0xC4 B); NPCEntity: flee +0x58, bits +0x60, unk1 +0x62, unk2 +0x64, scriptId
  +0x65, autotalk +0x66 (0x68 B).
- **The flight's goodbye** [disc, `tools/dis_script.py --maphead 0x4E3`]: MAPHEAD section 0x4E3 (table entry 0x45A ->
  0x603E) is `1B 05`, "Hold on tight!", `58 F7` (TELEPORT 247), `FE 00`. Routine 10's own prompt ("Where should I take
  you?") speaks as pstat 254's scriptId, so a talk that sets 254 to its own scriptId and calls routine 10 gets the
  prompt in its own name; only 0x4E3 names 5 [run 2026-12-02, `verify_house.py biyomon`: Biyomon's flight from row 205,
  prompt and goodbye hers, Birdramon's 1,000 bits paid, landed on GCAN03].
- **Text the port writes** [run 2026-12-01, `verify_house.py advice`]: the font has no slash (it draws the
  missing-glyph mark, shown as ?); a space after `.` `:` `,` draws at that glyph's width, so it reads run together
  unless doubled. `TEXTBOX_LINES_BUFFER` holds the next page ahead of the one on screen (page 1 shown while the buffer
  held page 2), so a test reads a served script's text from its bytecode.

## 5. Entities and NPCs
### 5.1 Slots and layouts
`ENTITY_TABLE` 0x8012F344 is 10 pointers, NULL until filled: 0 tamer (`TAMER_ENTITY` 0x8015576C, 0x3C bytes), 1 partner
(`PARTNER_ENTITY` 0x801557A8, 0x80 bytes), 2..9 NPC slots 0..7 (`NPC_ENTITIES` 0x80155828, 8 x 0x68, overworld state in
`MAP_DIGIMON_TABLE` 0x8013CB50, 8 x 0xC4). Layouts: `include/dw/entity.h:25-131`; the test pokes them (`tools/verify_newmap.py`).

| Offset | Field | Notes |
|---|---|---|
| +00, +04 | i32 type, posData* | World x, y, z are i32 at posData+0x78, rotation at +0x70 |
| +2E; +34, +35 | animId u8; isOnMap, isOnScreen i8 | animId is the record's move value while it plays. Collision skips an entity not both on map and on screen (`src/main/map.c:3442`, `src/main/utils2.c:367-373`) |
| +38..+3F; +40, +44 | off, def, speed, brain i16; movesPrio[4], moves[4] u8 | Partner and NPC only from here on |
| +48..+4E; +56 | hp, mp, currentHP, currentMP i16; chargeMode | chargeMode is a stamina rule, not a charge |
| NPC; partner; tamer | +58 flee, +60 bits i16, +62 unk1, +65 scriptId, +66 autotalk; +58 learnedMoves[2], +68 name[20], +7C lives; +38 tamerLevel, +39 raisedCount | |

### 5.2 The map record
After the 120 bytes of `MapWarps` and an i16 count, all i16: 42 words plus 3 per waypoint, read only with row flag 0x80
(`src/main/overworld.c:1035-1084`). Stock's maximum count is 8, unchecked. No merit or drop field. Last column: `BOSS` in `tools/gen_newmap.py`.

| Word | Offset | Field | Notes | Boss |
|---|---|---|---|---|
| 0, 1 | +00 | typeId, followMode | typeId must equal `SET_DIGIMON`'s type or nothing spawns (`src/main/overworld.c:1095`) | 60, 2 |
| 2-7 | +04 | position, rotation | | 350, 0, 1150; 0, 0, 0 |
| 8, 9 | +10 | trackingRange, unk2 | unk2 has no reader | 1200, 0 |
| 10 | +14 | scriptId | Section number and owner id at once. Stock 5..12 | 5 |
| 11-14 | +16 | hp, mp, currentHP, currentMP | Read again on every map load | 8800, 16000, 8800, 16000 |
| 15-19 | +1E | off, def, speed, brain, bits | Brain below 297 can go senile, (300 - brain)/4 percent per check (`src/btl/battle_main.c:546-552`). Bits paid on a win, stock maximum 9999 | 820, 640, 520, 400, 5000 |
| 20 | +28 | chargeMode | Dead for enemies: overwritten at each decision (`:639-643`) | 1 |
| 21 | +2A | unk1 | With a second enemy. 1: keep the partner as target, no area bonus. 0: 71% turn on an attacker, +20 weight on range 3 moves (`:3697-3704,3840-3846`) | 1 |
| 22-25 | +2C | moves | 0x2E + index into `DIGIMON_DATA.moves`, 0xFF empty; invalid ones cleared at battle load (`src/main/btl.c:464-471`) | 50, 56, 55, 60 |
| 26-29 | +34 | weights | An empty slot keeps its weight: picking it idles 80 frames. A finisher's is zeroed (`src/btl/battle_main.c:3820-3873`) | 35, 25, 40, 10 |
| 30-32 | +3C | flee x, y, z | A bearing for the run-off, not a destination | 3400, 0, 1150 |
| 33-41; 42+ | +42; +54 | waypoint count, aiSections[8]; waypoints x, y, z | 0 wait x frames, 1 walk, 2 run, -1 restart. The timer is int8 (`src/main/overworld.c:36,1707-1709`), so a wait above 127 never ends: the boss's 350 stands it still | 1; 0, -1..; 350, 0, 1150 |

### 5.3 followMode and trackingRange
| followMode | Does, while its test passes (`src/main/overworld.c:1247-1303`) | Test |
|---|---|---|
| 1, or no case | Nothing: waypoints only | None |
| 2, 11 | Stands and turns to face the tamer | Square |
| 3, 4, 5, 12, 13, 14 | Runs to the tile where it saw the tamer, stops there or on contact, waits 40 frames, walks home (`:1556-1596`) | Square |
| 8, 9, 17, 18 | Chases with anim 2, then goes home and waits 80 frames | Square, then "radius" |
| 6, 15; 7, 16 | Chases with anim 2; anim 4 | "Radius" |

Stock records use 12 x441, 1 x372, 2 x175, 16 x1. **trackingRange only feeds these tests; it starts no fight**: 60
battle-starting stock records have range 0. The square is the record's position +-range on x and z (`:1389-1398`). The "radius"
compares dx + dz, signed and unsquared, with (range*6/10)^2 (`:1454-1458`): a half-plane below range 237, always true from there.

### 5.4 How talking starts a script
Ids in scripts: 0xFD tamer, 0xFC partner, else the first NPC whose `scriptId` matches (`src/main/script_value.c:131-150`). A talk
is `callScriptSection(CURRENT_SCRIPT_ID, scriptId, 1)` from either of two places, both needing `IS_SCRIPT_PAUSED` == 1:
- Tamer side (`src/main/tamer.c:665-679`): the tamer's forward step hits entity 2..9. autotalk 1 fires; autotalk 0 needs a fresh confirm.
- NPC side (`src/main/overworld.c:1324-1337`, USA path): the NPC's own step hits the tamer, tamer state 0, autotalk 1.

autotalk comes from `SET_DIGIMON`, not the record; `6A` changes it; other values never fire. Boxes are squares of +-radius from
`DIGIMON_DATA`. A fresh confirm while idle grows the tamer's box 50 units on the facing side (`src/main/map.c:3764-3778`), so
confirm needs facing the NPC. H-Kabuterimon stops the tamer about 400 units off [run]. Contact only runs the section; the fight
is `66` in it. Stock decode: row sections hold 476 `SET_DIGIMON` sites with autotalk 1 and 224 with 0; all scripts hold 498 `START_BATTLE`,
45 sites of `1E 00 FA 01`, 47 of `1C 00 01 00`; raw byte scans overcount, because DG slots hold junk. Every map load reads the record again and
`SET_DIGIMON` sets `isOnMap` to 1, so a beaten NPC is back unless the row section skips it (`src/main/overworld.c:1026,1114`).

### 5.5 Model slots
A map has 8 entity slots but only **5 NPC model slots**. `LOAD_DIGIMON` takes one of 8 `LOADED_DIGIMON_MODELS` entries
(`src/main/script_interp.c:2561-2572`), then `loadMMD` shares or takes one of 5 `NPC_MODELS`: the same species shares, a sixth
returns 0 (`src/main/model.c:3374-3398`). **Slot 4 overlaps `SBOY.TIM`'s pixels and `SYSTEM_W`'s CLUT** (page 0x16 + k/2, CLUT x
(k+2)*16, y 488, `:3400-3403`), so 4 models are safe. The VRAM index is k, the first free `NPC_MODEL_TAKEN`, not the `NPC_MODELS` entry: a new species takes the last free entry, so the first one loaded sits in entry 4 with k 0 (`:3376-3399`) [run 2026-11-13]. The boss takes one: the glade has 3 left. The heap they allocate from is 197,520 bytes
(`src/main/main.c:3532-3540`, values from the EXE), with HKAB.MMD at 95,960 and the largest model a stock row section loads at 86,248 (one scene in script 51 loads 88,448); which limit fails first is unknown. Load in the row section: a second
`LOAD_DIGIMON` in a talk is reported to hang [Horizon], but stock loads two in one section after text boxes (scripts 43, 123, section 0x33), so no cause is known.

### 5.6 How File City shows a recruit
A recruit appears in town because the screen's MAPHEAD section loads it behind its recruit flag. Row 205 (ROOM10) reads
`SET_SCRIPT 165 205`, `LOAD_DIGIMON 117`, `SET_DIGIMON 117 0 0`, then `IF trigger 220 set` around `LOAD_DIGIMON 142`,
`SET_DIGIMON 142 1 0` (Angemon, 0xC8 + 20), then `LOAD_DIGIMON 30` [disc, `tools/dis_script.py --maphead 205`, 2026-11-21].
The NPC's place and talk section come from its map record (5.2) as for any NPC.

The Black Market's back room (BMBR1; row 251 while it was a DLL package) did the same on its own row: `IF trigger 631 set` jumps past `LOAD_DIGIMON 80`, `SET_DIGIMON 80 0 0` (a goon who hints at the hideout), and `IF trigger 631 clear` jumps past `LOAD_DIGIMON 65`, `SET_DIGIMON 65 1 0` (MetalEtemon), so the room holds one or the other. The goon goes when he comes: MetalEtemon with a Goburimon is about 185 KB by the heap estimate, over the 177,574 B row 250 was run with (3.11) [run 2026-11-21: `verify_market.py boss`, port 7505: after the recruit the back room placed only species 65, 93,296 B of heap free; before it, `fights` (7504) found the goon alone, 135,128 B free]. As a map folder its `map.toml` casts the goon `when = "not trigger 631"` and MetalEtemon `when = "trigger 631"`, which compile to the same jumps; after the paid haul, and on a card with 631 set, the back room shows MetalEtemon alone [run 2026-12-06: `verify_market.py boss`, `old_card`, ports 8619, 8627]. Since Part 9 Phase C (ruling P7) both talkers open a menu, the Tech Disk shelf on it: the goon says his hint, then `Tech Disks` / `Leave`; MetalEtemon's talk is `Evolve` (his service, 8.9) / `Tech Disks` / `Leave`. Tech Disks opens the folder's shop `disks` (pstat 46 = 1): the nine shelf disks, in `gen_moves.SHELF`'s order, at their own `item.toml` prices (3,000 / 6,000 / 9,000). After a purchase the buy list is not up; the test reopens it through the routine. Betamon fed the Frost Disk learned Frost Burst (one LEARNED_EXTRA bit, the log's `taught`); fed the Arc Disk (not a learner) it gave the head shake, the disk stayed in the bag and sold back for 4,500, half its price [run 2026-12-13: `verify_market.py shelf`, port 12505].

**Outdoor File City has no free record.** TWNA02-13 (rows 168-179) and TWNB01-24 (rows 180-203) each hold 8 records, the
limit (5.1); TWNA01 (row 204) holds 7. The town is those 37 rows, states of the same screens, so anything added to an outdoor
screen is added once per row. Interiors are one row each with room to spare: ROOM13 holds 1 record, ROOM04, ROOM12, ROOM14
and ROOM20 hold 2, ROOM02, ROOM10 and ROOM19 hold 3 [disc, `tools/dw_tables.py`, `records.csv`, 2026-11-21]. Whether a
record or a species can be added to a stock interior has not been tried.

## 6. How to author a fight
The worked example is the glade's fight: `BOSS` and `boss_script` in `tools/gen_newmap.py`. The map row must already exist.

**1. Pick a species that can fight.** Its MMD needs field and battle animations and one per move [inferred]: the second header word is the
animation table's offset, indexed by anim id, and `startAnimation` ignores an id whose entry is 0 (`src/main/model.c:3416`, `src/main/anim.c:216-218`). The boss's check was
0, 2, 4, 0x21-0x25, 0x28-0x2C. On the stock disc 38 species fail it, listed in the `missing_anims` column of `tools/dw_tables.py`'s species.csv, and 62 and 114 have no MMD. Do not patch species 60's drop at 0x8012DB06: `dw.vanilla.trainer` writes it, and an overlap rejects the plan.

**2. Choose the moves.** A slot holds 0x2E + k into `DIGIMON_DATA[type].moves`. The boss's k = 4, 10, 9, 14 are moves 47, 33, 35, 93.
- **Trap: the finisher works only in slot 3.** Only `moves[3]` is read for it, it must map to a tech in 0x3A..0x70, and it fires when
  the meter is full, goal 3000 - speed, never by weight (`src/btl/battle_main.c:617-625,2334-2336`, `src/btl/battle_setup.c:116`).
  The boss's weight 10 does nothing. Keep one usable slot weighted, or the pick reads past `moves[]`.
- **Trap: anim to tech is species-specific.** `entityGetTechFromAnim` returns `moves[anim-0x2E]`, except that type 0x3C with anim 0x3C
  gives tech 0x70 (`src/main/utils2.c:338-341`). So the boss's finisher deals power 218, not move 93's 170: 934..2283 at neutral type.
- **Trap: EFE lists.** The effect file comes from the raw list entry, here 93 (`src/main/btl.c:469`). Each file (EFEDAT.EFE sector +
  id*10, `src/main/efe.c:1043-1052`) has a list of 10-byte entries, i16 type, bone, x, y, z, ended by a negative type. If
  `getOriginalType(type)` is not listed the script aborts (`src/btl/battle_effect.c:4660-4678`): the animation plays, MP is paid, nothing
  can hit [inferred]. The effect-type rule: a species' moves hit as the type `getOriginalType` answers for it, so a species with its own
  model but no effect tables of its own hits when it is answered a stock type whose lists hold its moves. Digimon World 1.5 does
  exactly that: each of the 42 has an `ORIGINAL_DIGIMON_TYPES` row naming a stock type (1 to 57 for the 42 the port
  converts) [M]. The port's pack field `effect_type` is that row: a 1.5 species with its own model, answered its 1.5 row, landed a
  regular move in the battle room, and one of each level did the same [run 2026-11-26, `tools/verify_dw15.py thin_slice` port 12003,
  `levels_fight` port 13125]. `getOriginalType` returns -1 for any type above 0xB0 (`slti at,a0,0xB1` at 0x800D9A44,
  `src/main/effect_common.c:320-334`), so species 177-179 (the battle copies Myotismon, Greymon, MetalGreymon) get -1
  although their `ORIGINAL_DIGIMON_TYPES` rows hold 66, 5 and 12 [code][disc]. Raising that bound would hand them 66/5/12;
  no row value gives -1 back, since a negative row returns the type itself. Moves 47, 33, 35, 93 all list 60. `Disc.efe_lists` in `tools/dw_tables.py` reads a move's lists: each is the list pushed (op 0x0C, offset from the script head at +0x34) just before sub-op 0, `BTL_checkTechCompatibility` (word 0x000E) (`src/btl/battle_effect.c:1093-1112,4765-4796`). It finds Tankmon's Spit Fire off its list, as 12.2 says. `check_cast` in `tools/gen_factory.py` asserts every factory move against it; `gen_newmap.py` still has no assert.

**3. Set the numbers.** All i16. Keep currentHP = HP, currentMP = MP, brain above 296. With no flag the bits repeat: an open decision.
- **Trap: fleeable fights spend the enemy's MP.** With trigger 1 clear each pick costs `mpCost*3` (`src/btl/battle_main.c:2546-2550`):
  258, 354, 96 here, 217 on average. Dry, it backs away in 80-frame waits and only the finisher fires (`:3814-3817`); no NPC MP regen
  was found. 6000 MP, the first value, buys about 27 picks, 16000 about 73 [inferred]. Trigger 1 stops the payment, but usability still
  needs currentMP >= cost (`:2364`). More MP also raises the partner's MP gain (`src/main/battle_ui.c:140-162`).

**4. Place it.** y 0. Keep it farther from every arrival than trackingRange + 300, or an encounter can start during the fade with no
enemy [Horizon]; the boss stands 4672 away. followMode 2 with range 1200 turns it to face the player and never walks.
- **Trap: a stuck run-off.** On a win with trigger 1 clear the victory loop runs, with no timeout, until every enemy has left a 320x240
  box (`src/btl/battle_main.c:943-963`; widened by `dw_ws_camera.c:448-470`). Each plays anim 0x24, turned once toward its flee point, moving by root
  motion with no collision (`src/main/anim.c:475-498`). An on-screen flee point should not hang, since it walks past; a species whose 0x24 does not loop or move forward should [inferred].

**5. Write the row section.** The stock free-row filler binds script 180 and must not ship. The glade's went in the MAPHEAD tail and its
table entry was repointed by patches until Part 8; a map folder's section is now written in RAM by `dw.content` when its row
is bound (INTERNALS 3.2), with the bound row and its script id in place of 239 and 231 below. The row needs flag 0x80. The slot is the record's index.
```
FB 00 E7 00 EF 00   SET_SCRIPT 231, row 239
1E 00 F5 00         pstat 0xF5 = 0: day and night music
5D 01  46 3C        SET_BGM 1; LOAD_DIGIMON 60
47 3C 00 00  FE 00  SET_DIGIMON 60, slot 0, autotalk 0 (press to fight); end
```

**6. Write the DG script.** `boss_script()` in `tools/gen_newmap.py`. It shipped as the 1258 B overlay `assets/glade.dg` until Part 8; a map folder's `script.txt` compiled to the same bytes until Part 9 Phase C added the haul's Tech Disk, and now compiles to them but for the catch-up arrival and the boss's talk (`tools/test_content_check.py` compares them section by section). Section, owner byte and record word 10 must agree. Text: 4.9.
```
0C 00  FE 00 0C 00  05 00 0E 00  FF FF    first body 12; section FE at 12; section 5 at 14
FE 00                                     +12 section FE: the arrival END
1B 05  1A 00 text 0D 00 text 0D 00 00 00  +14 section 5: owner 5, two rows, waits for confirm
27 00  67 00 01 00  66 00                 close the box, wait a frame, START_BATTLE
FE 00  FF 00                              end of section; end of file
```
- **The glade's script was id 231, served from MMM.DAT, until it became a map folder.** It started in DG slot 118 (shared with row 122, so its FE had to stay a bare END),
  but on 1.5 a patch there needed a guard repeating 1.5's own script bytes, so it moved to a `getScript` id like the factory's: sector 1015 of
  MMM.DAT, `SCRIPT_SECTOR` in `tools/gen_newmap.py`, one row of `dw_newmaps_scripts.inc` (written by `gen_factory.py`, which owned the file until it was deleted in Part 8 Phase B). Slot 118 and row 122 are stock again. Jijimon's house has 237-240 (the Black Market's 232-236 went unused when it became a map folder); pack screens run 241-251 (2.3, 4.1).

**7. Decide about flags.** The boss sets none, though a loss still sets trigger 0x29, as any stock battle does. To add one, put
`1C 00 tt tt` straight after `66 00`: a flee and a loss never return there (`src/main/script_interp.c:1919-1941`). To hide the NPC
afterwards, wrap `46`, `47` in the row section with the IF in 4.3, 12 bytes of MAPHEAD's tail.
- **Trap: flags that pollute cups.** Not 200..311: a flag there joins arena pools and raises cup unlock counts. The obvious 260 (200 +
  60) also joins the Ultimate lists in cup scripts. Not 717..799: those mark roster species raised. Use 632..639 or 641..649 (4.8; 627..631 are the new maps').

**8. Generate and test.** Run `tools/gen_newmap.py`, update `MOD_PAYLOADS` in `tools/verify_setup_package.py`, rebuild to stage the package,
then `tools/verify_newmap.py fight --map glade --seed <card dir> [--wide]`. `fight` proves that standing by the boss starts nothing, confirm
opens the dialogue, it plays all four move animations, a win pays the bits and it leaves, it returns next visit, flee reaches the host side, a
loss ends on row 205 or 218, and row 122 still works [run]. It pokes HP and MP, so it cannot see the MP wall, real finisher timing or which tech
dealt the damage; `measure` fights unpoked and only prints. `BOSS`'s "between second-hardest and final" comes from a model without the auto-hit
rules. Never run on row 239: last-life and lifetime 0 losses, natural death, evolution. No test covers audio. A win crossing a Brains threshold
freezes the result box only with Battle End Freeze Fix off, see 12.1 [run]; `fight --brains` sets that up.

### 6.1 Fleeable or not: trigger 1 and predefined fights
| Trigger 1, read at battle start (`src/main/btl.c:231`) | Clear (the glade) | Set (47 stock sites) |
|---|---|---|
| Run command | Offered | Skipped (`src/main/battle_tick.c:91-103`) |
| Enemy MP | Paid | Not paid, still checked (`src/btl/battle_main.c:2547,2364`) |
| Other NPCs on screen | Roll the join table | Join, up to 3 enemies (`src/main/btl.c:323-339`). Either way those left out are off the map when the battle ends (`src/btl/battle_main.c:783-812`) |
| Enemy after a win | Runs off, no timeout | Stays, standing (`src/btl/battle_main.c:925-941`) |
| Script after a win | Camera returns first (`src/main/script_interp.c:1949-1957`) | Continues at once, movement locked (`:1943-1947`); the section must unset trigger 1 itself |
| After a loss | Section 0x4DE | Section 0x4DE, which clears it |

Press-to-fight with fleeing is new: all 9 stock autotalk 0 records whose section reaches `66` set trigger 1 first (rows 1, 2, 27, 40, 86, 95, 139, 220; stock decode). `1E 00 FA 01` with
fighters in 0xFB..0xFD makes a predefined battle: no join rolls, music track 0 (`src/main/btl.c:232-261,360-377`). Stock writes 0xFA back
to 0 after it, and every loss route reaches script 212, which clears it. A flee is the hole: the fled section never resumes and the flee's map change runs no section that clears it (`src/main/script_interp.c:1929-1941`), so a fleeable predefined fight leaves 0xFA at 1 and the next fight anywhere would run predefined with stale fighters [inferred]. The factory's fights are fleeable and predefined, so every factory screen's arrival section (DG 0xFE) was `1E 00 FA 00 FE 00`, AFAC1 included, since a flee lands on the screen before. After flees from AFAC2's pair and both guardians, 0xFA read 0 where they landed [run 2026-11-13]. Since the factory became a map folder (Part 8 Phase B) its scripts are compiled, and the compiler writes that arrival clear only in a script with a `fight`: AFAC1 (workers only) and AFAC4 (the boss is a `battle`, not predefined) arrive with a bare `FE 00`. A flee still lands on both: on AFAC1 from AFAC2, and on AFAC4 from a pair on AFAC3 after walking back from AFAC4. dw.content's generic stale-0xFA clear below runs on any screen and clears it there: 0xFA read 0 on AFAC1 after flees from AFAC2's pair and guardian [run 2026-12-05: `verify_factory.py fights`, port 8557], and 0 on AFAC4 after a flee from AFAC3's pair, with `content.map.stale_fa_cleared` bumped [run 2026-12-05: `verify_factory.py fights`, port 8574]. A flee from the Black Market's BMHD1 lands on stock GCAN07 (row 42), whose arrival leaves 0xFA alone: there it read 1 after a goon pair's fled fight [run 2026-11-21: `verify_market.py fights`, the clear disabled, port 7503], so `dw_market.c` cleared it on row 42 while no script ran [run 2026-11-21: with the clear, `fights` read 0 there, port 7504]. Since Part 8 Phase B that clear is gone and dw.content's generic clear below does it: after MetalEtemon's fled fight, entered straight from GCAN07, 0xFA read 0 there with `content.map.stale_fa_cleared` bumped [run 2026-12-05: `verify_market.py boss`, port 8614], and again with the market a map folder: 0 on GCAN07 after BMHD1's goon pair and MetalEtemon were fled, and 0 on BMHD1's pool row after BMHD2's pair [run 2026-12-06: `verify_market.py fights`, `boss`, ports 8617, 8619; with the factory on too, 8618, 8620]. BMBR1, which has no `fight`, compiles with a bare `FE 00` arrival where the DLL's held `1E 00 FA 00`; nothing there is predefined, and the generic clear covers a flee that lands on it. A pack screen's `fight` (docs/CONTENT.md, "Characters and fights") clears it before its section's end, a `reward` and every `warp` (`WARP_TO` leaves the section, so the end's clear would never run); for a flee, dw.content clears it on any screen while it reads 1, no script runs and the game is on the field (GAME_STATE 0; `content.map.stale_fa_cleared`). Only `btl.c:232` reads 0xFA, at a battle's start, and every predefined fight sets it inside the running script that starts the battle, so the clear never meets one in flight: 0xFA read 1 in a fled `fight` on a pack row and 0 where the flee landed, both on stock MAYO03 and on another pack screen [run 2026-12-05: `tools/verify_maps.py cast`, port 8528]. The clear also leaves a stock predefined fight alone: talking to stock GCAN05's Agumon (row 40, NPC 0, talk 5) set 0xFA to 1 with fighters 2, 255, 255 named, the Agumon stood as the fight's one enemy, and `content.map.stale_fa_cleared` stayed 0 from the talk to the fight (10 samples, then in the fight) [run 2026-12-06: `tools/verify_maps.py stock_fight`, port 8671].

A fight of a group: each member's talk section is the same, `1B id`, one line, `27 00 67 00 01 00`, `1E 00 FA 01`, `1E 00 FB/FC/FD` the group's script ids (0xFF padded), `66 00`, then the win path `1E 00 FA 00 FE 00` (`talk_section` in `tools/gen_factory.py`). The battle's enemy list (`COMBAT_DATA.player.entityIds`, 0x8013DCAC) held exactly the group, never a worker on screen [run 2026-11-13]. Only its first `ENEMY_COUNT` (i16 0x80134D6C) entries after the partner's are this battle's: the rest are stale from the last battle, so a reader must stop there (`Field.enemies` in `tools/field_drive.py`) [run 2026-11-13].

### 6.2 A reward paid once, all or nothing
`GIVE_ITEM` (`28 00 item amount`) sets trigger 0 when `giveItem` fails and clears it when it succeeds, every time (`src/main/script_interp.c:1106-1113`), so nothing need clear trigger 0 before a give. `giveItem` stacks onto the item's slot if the bag has one, failing only when that stack is at 99; otherwise it takes the first free slot (type 0xFF) and the first unused name index, failing when none is free (`src/main/item.c:2562-2614`). So a bag with free slots can still fail a give, when the player already holds 99 of that item: the factory's full box ("Free up to 8 slots", since Part 9 Phase C) then names the wrong cause, and the reward can't be taken until that stack is used [inferred from the code, not run]. `REMOVE_ITEM` (`29 00 item amount`, `src/main/script_interp.c:1115-1118`) takes the amount off that stack and frees the slot when it reaches 0, type and name back to 0xFF, amount 0 (`src/main/item.c:2616-2637`). So taking back what was given leaves the bag byte for byte as it was. The bag is `INVENTORY` 0x8013D474: types[30], amounts[30], names[30], then the size u8 (`include/dw/item.h:39-48`, `config/us/symbols.txt`); only slots below the size are used.

Stock gives one item and, on a failure, says the bag is full, opens the discard menu (routine 0, `openDiscardItem`, `src/main/script_interp.c:423-425`) and gives again. For several items as one reward, Machinedramon's win path (`boss_section` in `tools/gen_factory.py`; the bytes come from `reward_tail` in `tools/newmap_engine.py`, which the glade boss uses too, 7.17):
```
19 00 01 00 75 02 18 00 end 19 00       IF trigger 629 is set, jump to the end: paid already, a win pays bits only
28 00 item 01  19 00 01 00 00 00 18 00 rb_k 19 00    per item k: give it; if trigger 0 is set, jump to rollback k
1C 00 75 02   1B FF 1A 00 text 0D 00 00 00   end: FE 00      all in: set 629, say so
rb_k: 29 00 item_j 01 for each j < k, 1B FF 1A 00 text 0D 00 00 00, FE 00    take back, say the bag is full, 629 clear
```
Jumps are offsets from the script's start, so the section is built knowing where it lands. With one free slot a win left the bag's 0x5B bytes as they were and 629 clear; with room, one of each item went in and 629 was set; a second win changed nothing but the bits [run 2026-11-13]. `1B FF` is the narrator's box, which stock uses for "got the item" lines; after a fight the box of `1B id` is closed (`27`), so text needs a new `1B`.

The Black Market's MetalEtemon pays the glade's kind of haul (`E.haul_tail`, 7.17) once: 5 med.recovery and 3 MP Floppy (the items of the Rookie-to-Champion price, `PRICES[3]`), 5 of each of the six stat chips (items 23-28, the glade's 30) and 100,000 bits, on top of his 9,999 battle bits, then sets 631 (4.8). A stack that would pass 99, a purse that would pass 999,999 or a bag short of slots refuses the whole haul, and his boxes (`1B 05`, his own name, though he has run off) say why; 631 stays clear, so he is back after a reload to be fought again [run 2026-11-21: `verify_market.py boss`, port 7516: with 7 free slots for the 8 kinds the eighth give failed, the seven before were taken back, the bag was unchanged and the purse rose by 9,999 only, and the box read "Needs 8 free slots"; with 8 free the bag gained every item of the haul and the purse 109,999]. Since Part 9 Phase C the haul is 9 kinds, the Meteor Disk added (next paragraph).

**The hauls' Tech Disks and the catch-up (Part 9 Phase C).** Each of the three hauls pays one rare dw.moves disk with its stock items, a pack item in the `reward` line (`DISK` in `tools/gen_newmap.py`, `gen_factory.py`, `gen_market.py`): the glade the Bramble Disk (9 kinds), the factory the Static Disk (8), MetalEtemon the Meteor Disk (9). Being one more kind, the disk raises the free slots a haul needs: a win short of room left the bag unchanged and the trigger clear (the glade with 1 free slot, its full box counting 9 kinds missing, pstat 90 = 9; the factory with 7 free; the market with 8 free, its full box counting 9, pstat 90 = 9 [run 2026-12-13: `verify_market.py boss`, port 12370]), and the next win with room (9, 8 and 9 free) paid everything, the disk once; later wins and visits added no disk [run 2026-12-13: `verify_newmap.py reward`, port 12140; `verify_factory.py boss`, port 12150; `verify_market.py boss`, port 12160]. A save whose haul was paid before the disk existed gets it from the boss screen's arrival section (`gen_moves.catchup_arrival`): with the haul's trigger set and the map pack's own flag `boss_disk` clear, it sets trigger 0, gives the disk and tests trigger 0 (6.2's give rule), so the flag is set only once the disk is in the bag. A `give` and a narrator box in an arrival work in the port: the box holds the Tamer in state 6 (op `1A`) until it is pressed, then control returns [run 2026-12-13: `verify_maps.py catchup_glade`, `catchup_factory`, `catchup_market`, ports 12110-12130]. With a full bag the arrival said "Your bag is full.", changed nothing and left the flag clear; with one free slot it said "Got <disk> x1!", the disk was the bag's only change and the flag was set; later arrivals showed nothing and changed nothing. A card saved inside the glade (Save Anywhere) with 630 set and the flag clear gets the same on CONTINUE, which resumes on the glade and runs its arrival: the box named the disk, the disk was the bag's one item, control came back and the flag was set [run 2026-12-14: `verify_maps.py catchup_resume`, ports 16030-16031]. The flag is a pack flag kept by name in the save's record, so it holds over Save Anywhere and CONTINUE like any other [run 2026-12-05: `verify_maps.py flags`, port 8441, a dw.test flag; run 2026-12-14: `verify_factory.py saves`, port 14380: `dw.factory boss_disk` clear on a fresh card, set, saved on AFAC2, and still set after a relaunch and CONTINUE]. BMHD4 and BMBR1 hold the same catch-up on `dw.market`'s one flag, so a refusal on one and a payment on the other paid it once [run 2026-12-13: `verify_maps.py catchup_market`, port 12130]. On a new save the win path sets the flag (while the trigger is clear) before its reward, so a haul won with room paid exactly one disk and no arrival added another [the same runs]. The flag lives in the save's content record and the trigger on the card, so a card whose record entry is lost or no longer matches (played and saved elsewhere) reads the flag clear with the trigger set, and the next arrival with room gives the disk again: by design, a duplicate, never a loss [inferred from docs/CONTENT.md's record rules, not run]. Setting trigger 0 before the give matters when the disk cannot bind at serve: the give then compiles to nothing, and a stale clear trigger 0 would set the flag with no disk [inferred from `content/content_mapscript.cpp`, not run]. A disk that cannot bind at serve holds back the whole haul too: a `reward` naming an unbindable item compiles to nothing, so the win pays its battle bits only and the trigger stays clear (on BMHD4 MetalEtemon is not recruited); the haul, disk included, is paid by the first win once it binds (`content/content_mapscript.cpp`, the reward's `cannot be bound now` skip) [code, not run].

On Digimon World 1.5 item 127 is named "Glimpup Gem" (its 32 B record is otherwise the same, and items 23-28 are the same six chips; `gen_newmap_dw15.py` asserted the names on the 1.5 image). So `factory-15` ran `afac4_15.dg`, whose paid line read "Got Glimpup Gem and 6 chips!". A first win on 1.5 put item 127 in the bag, and the script AFAC4 ran held that line [run 2026-11-13: `verify_factory.py boss --dw15`].

---

## 7. Battle

Battle code is the `BTL_REL` overlay (`src/btl/`) plus `src/main/btl.c`, `battle_tick.c`, `battle_ui.c` and `tamer.c`. One fight tick is one `VSync(3)`, so 20 ticks per second on NTSC (`src/btl/battle_main.c:2606`); whether a port option changes the tick was not checked. Times are ticks unless they say seconds. Arena and tournament fights (`src/vs/`, `src/std/`) have their own copies of this code, which were not read. A citation that starts with a colon is in the file last named.

`stats.moves[4]` holds **animation ids**, not techs: anim `0x2E + n` means `DIGIMON_DATA[type].moves[n]`, 0xFF is empty (`src/main/utils2.c:333-342`). A **tech** is a row of `MOVE_DATA`, 16 bytes (`include/dw/move.h`): distance i32 +0 (a squared length), power i16 +4, mpCost +6, iframes +7, range +8, special +9, status +0xA, accuracy +0xB, statusChance +0xC, flags +0xD (`unk3` in the header). Range: 1 melee, 2 ranged, 3 wide, 4 self. Flag bit 0 needs a target; bit 1, set on 16 stock techs that are all range 3, locks all bit 1 moves for 110 ticks after a cast (`src/btl/battle_main.c:2342,2469-2471,2487`, stock `MOVE_DATA`). Techs 0..0x39 are normal, 0x3A..0x70 finishers, 0x79 the flat attack.

| Symbol | USA address | Note |
|---|---|---|
| `GAME_STATE` | `0x80134F0A` | i8, see 7.1 |
| `BATTLE_FRAME_COUNT` | `0x80134D66` | i16, starts at 1, +1 per fight tick: the clock to measure with |
| `FLEE_TIMER`, `FLEE_DISABLED` | `0x80134D68`, `0x80134D7C` | Timer counts up once Run is chosen. [0] copies trigger 1; [1] is the wide-move lock, nothing to do with fleeing |
| `NO_AI_FLAG`, `FINISHING_ENTITY` | `0x80134D74`, `0x80134D60` | the finisher freeze |
| `COMBAT_DATA` | `0x8013D640` | 4 fighters of 0x168 bytes, [0] the partner, [1] the first enemy: goal +0x18, progress +0x1A, hpDamageBuffer +0x2E, speedBuffer +0x32, flags +0x34. From the base: hitCount +0x640, blockedCount +0x642, currentCommand +0x64E, hoveredCommand +0x652 |
| `INITIAL_COMBAT_STATS` | `0x8013D610` | HP, MP, Off, Def, Speed, Brains per fighter at battle start |
| `TYPE_FACTORS`, `MOVE_LEARN_CHANCES` | `0x80125F70`, `0x80125FA4` | 7x7 bytes; 58x3 bytes |

Offsets are computed from `include/dw/combat.h`; three match addresses already in use (`CURRENT_COMMAND` and `HOVERED_COMMAND` in `tools/verify_newmap.py`, the finisher cheat at `0x8013D65A`).

### 7.1 Start to end

| Step | `GAME_STATE` | What happens | Code |
|---|---|---|---|
| Field | 0 | A DG section reaches op 0x66 `START_BATTLE`: `BATTLES_STARTED` +1 (cap 9999), pstat 0xFB-0xFD script ids become entity ids if pstat 0xFA is set, BGM stops | `src/main/script_interp.c:1897-1913` |
| `startBattle` | 1, for a moment | Saves the tamer's position, stops game time, picks the fighters | `src/main/tamer.c:837-844`, `src/main/btl.c:210-344` |
| Load | 3 | Battle music and the `BTL_REL` request just before the state is set, then sound bank, enemy voices, one `EFEDAT.EFE` entry per move | `src/main/btl.c:359-500` |
| Setup, intro | 2 | `BTL_initializeCombat`, tamer walks to his start tile, non-joiners run off, start text | `src/main/btl.c:503`, `src/btl/battle_setup.c:43-327` |
| Fight | 1 | Each tick: finished?, partner AI, enemy AI, fighter states, hits, status, frame, pause | `src/btl/battle_setup.c:328`, `src/btl/battle_main.c:1838-1849` |
| Ending | 2 | Enemy HP, MP and stats restored at once; on a win the pose, end box and run-off | `src/btl/battle_main.c:748-816`, `src/main/battle_ui.c:336` |
| Back | 0 | Outcome effects, clock +20 minutes | `src/main/tamer.c:848-881` |
| Script | 0 | pstat 0xFF = outcome (-1 lost, 0 fled, 1 won), then 7.14 | `src/main/script_interp.c:1918-1957` |

States 4 and 5 belong to tournament and VS. [inferred]

A fight ends when `FLEE_TIMER` reaches 41 with the partner alive, when all enemies have finished anim 0x2B with the partner alive, or 171 ticks after the partner's anim 0x2B finishes. That countdown only runs while no item is in flight, and item 0xB (half HP) or 0xC (full) still revives (`src/btl/battle_setup.c:331-390`, `src/main/item.c:2315-2349`).

`tools/verify_newmap.py fight`, which passed at 4:3 and at 21:9 with the roster on, saw state 0 during the boss's dialogue, one of 1, 2, 3 after it, 1 while the boss used its moves, and 0 with tamer state 0 and `IS_SCRIPT_PAUSED` 1 on map 239 after the win. [run] The test polls membership and never logged the order; the order above is from the code. `BATTLE` in `tools/verify_newmap.py` has the same meanings.

### 7.2 Scripted and fleeable fights

Contact only runs the record's DG section; the fight comes from `START_BATTLE` inside it. Autotalk 1 runs it on touch from either side, autotalk 0 on a confirm press while facing and touching. `trackingRange` only drives facing and chasing (`src/main/tamer.c:665-679`, `src/main/overworld.c:1306-1343`). Of the stock records, 442 start a fight on autotalk 1 without trigger 1, and all 9 autotalk 0 fights set it (6.1; `tools/dw_tables.py`).

**Trigger 1** makes a fight scripted. It is copied to `FLEE_DISABLED[0]` at the start (`src/main/btl.c:231`) and changes all of this:

| Rule | Trigger 1 clear | Trigger 1 set | Code |
|---|---|---|---|
| Run in the menu | Offered | Cursor skips it | `src/main/battle_tick.c:91-113` |
| Nearby NPCs joining | Rolled per NPC | Roll forced to 0, so they join, up to 3 enemies, except on a blocked line on a concave screen or with a partner of species type 0xFF (stays 70 %) | `src/main/btl.c:280-339` |
| Enemy MP | Paid per cast | Not paid, but usability still needs `currentMP >= cost` | `src/btl/battle_main.c:2364,2546-2549` |
| Enemies after a win | Run off until out of view | Play anim 0x2C, go idle, stay on the map | `src/btl/battle_main.c:925-963` |
| NPCs as the fight ends | Every NPC with `isOnScreen` 1, a flag only the field tick updates, so as the fight began, gets `isOnMap` 0, the others 1 | Same, but fought enemies are left alone | `src/btl/battle_main.c:783-812`, `src/main/overworld.c:1126-1134,1352` |
| Script after a win | Camera pans back to the tamer, script waits, then continues | Movement locked, no camera return, script continues at once and must handle what follows | `src/main/script_interp.c:1943-1957` |

Trigger 1 is not cleared by a win: stock sections unset it themselves. [inferred] Section 0x4DE clears it on a loss.

**Predefined fights** set pstat 0xFA to 1 and name up to 3 fighters in pstats 0xFB-0xFD. They skip the join logic, and every other visible NPC gets the "fled" bubble (`src/main/btl.c:232-261`). A raw scan finds a `SET_TRIGGER 1` next to all 99 raw 0xFA writes, so predefined fights cannot be fled. [inferred] Raw scans overcount because DG slots hold junk; Horizon's doc counts 45 scripted battles. [Horizon] Section 0x4DE does not clear 0xFA, but every loss route reaches a section in script 212 that does (decoded from the disc), so no stale state reaches the next fight. Trigger 2 makes a tamerless fight: no commands, no items (`src/btl/battle_setup.c:70`, `src/main/battle_tick.c:66-68,249`).

**Joining** in an open fight: `FLEE_CHANCES` is misnamed, it decides who joins, and the "flee bubble" only shows the result. Roll 0..99, +20 with Enemy repel (item 0x23) in the bag, -50 with Enemy bell (0x24), which wins if both are held, and the NPC joins if the roll is below the table value for partner attribute by enemy attribute (`src/main/btl.c:104-107,305-333`). NPCs off screen are removed for the fight and come back after it; on-screen non-joiners run off in the intro (`src/main/btl.c:276-278`, `src/btl/battle_setup.c:228-245`). Music is font 0x21: track 3 if the first enemy is type 0x73, 0 if predefined, a table for types 0x43..0x6F, else 1 (`src/main/btl.c:360-377`).

### 7.3 Command menu

Built once per fight from Brains, before the injury penalty (`src/btl/battle_setup.c:31,124-182`). Run comes first and Your Call last, with the cursor and the command starting on Your Call. Under 100 those are the only two; 100 adds Attack; 200 adds Moderate; 300 adds Distance and Change; 400 adds Defense, giving Run, Change, Defense, Distance, Moderate, Attack, Your Call. From 500 the filled move slots 2, 1, 0 replace Attack and Moderate.

Bits `0x8000` and `0x2000` of `POLLED_INPUT` move the cursor, confirm commits, `0x80` fires the finisher, cancel opens the items (`src/main/battle_tick.c:87-121,177-186,251`). Those are left, right and square by PsyQ's pad layout. [inferred] Left reached Run in the `fight` test. [run] A delay from discipline is computed and then overwritten with 0, so commands act at once (`src/main/battle_tick.c:136-142`).

Commands (`src/btl/battle_main.c:373-437,486-512,1206-1248`): 1 Run, see 7.12. 2 Attack: strongest affordable of slots 0-2 by power, charge mode 0. 3 Your Call: weighted pick, charge mode as saved at battle start. 4 Moderate: cheapest by MP, charge mode 2. 5 Distance: backs out of the target's longest move, no attacks. 6 Defense: stands facing the target, no attacks. 7 Change: switches target, then carries on. 8-10: that slot when usable, otherwise Your Call. 11 finisher: not on the cursor, and it returns to Your Call. Attack or Moderate with nothing affordable waits 80 ticks.

Your Call covers slots 0-2 only. Base weight by charge mode: mode 0 ranks by power 50, 20, 5; mode 2 ranks by MP 50, 20, 10; mode 1 is a flat 20; an empty slot gets +5. Then a bonus for the tech's factor against the target's first special (20, 15, 10, 5, 2 give 10, 7, 5, 3, 1), buffs add `buffPrioTimer`, and at Brains 200 up wide moves add 10 or 15 per living enemy when 2 or more live (`src/btl/battle_main.c:300-303,3415-3584`). Target: Brains 300 up prefers a status-afflicted enemy, else the weakest with a margin of 40; 150 up keeps its target; below that the nearest (`:3686-3767`).

### 7.4 Enemy AI and move picking

Each tick, in order (`src/btl/battle_main.c:539-645`): senility roll, speed buffer, cooldown; nothing while knocked back, attacking, blocking or dead; nothing during a freeze; flat attack if flattened, nothing if stunned, a random usable move if confused; nothing while senile, charging or on cooldown; nothing with a move already queued; finisher if the meter is full; otherwise pick a move. There is no HP-triggered behaviour and there are no phases: the only low-HP effect, shared with poison, is the anims at HP/5 or less, idle 0x22 for 0x21 and walk 0x23 for 0x24 (`src/main/btl.c:189-207`, `src/btl/battle_main.c:1687-1707`).

**Weights** are the record's `movesPrio` (`src/btl/battle_main.c:3820-3866`):
- a slot that fails the usable test gets 0
- an empty slot keeps its weight, and picking it means an 80-tick wait: the knob for idle time
- a range 3 move gets +20 if another enemy lives and the record's `unk1` is 0
- a range 4 move gets +`buffPrioTimer`, which starts at Brains/10+5 and falls by 1 each 20 ticks

**Usable** (`:2318-2369`): slot set; not tech 0x2D (Counter); not a finisher, so a weight on a finisher slot does nothing; range 4 only with buffs left; flag bit 0 needs a target; `currentMP` at least `mpCost*3`. If all four weights end at 0 the pick loop runs off the end and reads past `moves[]` (`:3857-3868`), and a weighted empty slot with no weighted usable one only ever waits, so keep one usable slot weighted.

**What makes a record's move cast.** `BTL_selectEnemyMove` (`:3804-3873`) returns before any weight is read when `BTL_getUsableMoves` finds no usable slot (`:2988-3009`). Otherwise the weights start as `stats.base.movesPrio`, a `u8[4]` (`include/dw/entity.h:68`) that `loadMapDigimon` fills from the record's i16 words at +0x34, truncated (`src/main/overworld.c:1065-1068`). Field battles have no other writer; tournaments set 30, 30, 30, 0 (`src/std/std_main.c:4327-4330`). An unusable set slot is zeroed and an empty slot is skipped, so it keeps its weight. A usable slot with weight 0 is never picked, and when every weight is 0 the pick runs past `moves[]`. So a move in a record casts when its slot is usable and its weight is nonzero. A weighted empty slot only adds 80-tick waits. [decomp]

**No usable move:** charge mode 2 and a cooldown of 80, counted to below 2, so about 79 ticks of backing away, then it tries again (`:3814-3817,558-560,1113-1122`). Only the finisher can still fire. No regen was found: the only other write to enemy MP is the restore at the end (`:758`). [not run]

After a finished attack the cooldown is 40 (`:1556-1557`). Enemies target the partner; a record with `unk1` not 1 turns on another attacker 71 % of the time (`:3697-3704`), which matters only with enemy allies, and a ranged attacker holds fire while its target plays hit anim 0x28 or 0x29 (`:2458-2463`).

**Senility:** at Brains 300 or less, every (Brains/2+1)*20 ticks a roll of (300-Brains)/4 % for enemies, (70-discipline) % for the partner, gives 100 ticks of no action and no speed regen, and auto-hits against it (`:331-337,546-557,1078-1089`). A hit ends it (`:1580-1583`).

**Buffs** act when their attack object reaches the caster (`:1887-1920,2122`), as a percent of the current stat, capped at 999 (`:2229-2240`). Tech 41: Off +30. Tech 42: Off +10, Def +5, Speed +10. Tech 34: Def +20, Speed +10. Tech 21: Off +7, Def +8, Speed +7. Tech 30: Off +25, Def +15, Speed +15. Casts per fight: Brains/100+1 under 400, 4 under 600, else 5 (`src/btl/battle_setup.c:108-114`). These and the meter are the only things that escalate during a fight. [inferred]

### 7.5 Speed buffer, charge modes, MP

**Speed buffer** is a stamina gauge. It starts at 100; every second tick it gains Speed/100+1, up to 100; every executed tech subtracts its power, finishers included, floor -155 (`src/btl/battle_setup.c:105`, `src/btl/battle_main.c:1639-1649,2580-2583`). It does not move during a finisher or senility (`:329,343,544,555`). At 0 or below every hit lands (7.6), so power 100 or more fired from full opens its user, and power 255 or more bottoms out: 52 ticks open at Speed 520, because -155 + 26 steps of 6 gives +1.

**Charge mode** says when a queued tech may fire (`:1102-1153,2400-2419`):

| Mode | Waits while | Moves while waiting | During an 80-tick wait |
|---|---|---|---|
| 0 | buffer <= 0 | stands facing | keeps distance |
| 1 | buffer is not 100 and below power | keeps distance | stands facing |
| 2 | buffer < 100 | backs away | backs away |

After an attack, during the 40-tick cooldown, modes 0 and 1 keep distance and mode 2 backs away (`:1156-1178`). An enemy's record value is overwritten at its first decision and every one after: random 0 or 1, or 2 when off a 200x160 box round the screen centre (`:639-643`). The finisher and confused paths skip the rewrite. So the record's field does nothing for enemies; tune Speed and tech power instead. The partner takes it from the command (7.3).

**Reach:** melee walks to (r1+r2)^2. Ranged and wide fire when the squared distance is within 30 % of `distance + (r1+r2)^2`, or after 80 ticks of trying (`:1250-1330,1337-1376`). Self moves fire at once.

**MP:** enemy cost is `mpCost*3`, paid when the tech executes, so a move interrupted later has still paid (`:2546-2549`). Partner cost is `mpCost*3` less 5, 10, 15, 20 % at Brains 700, 800, 900, 999, and +50 % if injured or sick, paid through `mpDamageBuffer`; the check and the payment round slightly differently (`:2346-2362,2525-2544`). Finishers cost nothing. In one measured fight the boss's MP fell by exactly 4x354+258 = 1674 by the 15 s line, with picks reading 4 Bug and 1 Buster Dive. [run]

### 7.6 Hit chance

`BTL_tickAttackHits` pops one attack object per fighter per tick (`src/btl/battle_main.c:2084-2226`). Objects are dropped from `FLEE_TIMER` 19 on. A defender in a Counter animation aimed at the caster voids the attack, finishers included (`:2116-2121`). A buff applies and stops there. Anything else first ends the defender's running effect and attacking state (`:2126-2127`), then rolls `random(100) < hit`.

`BTL_calculateHitChance` (`:1922-1974`) checks in this order:

| Check | Result |
|---|---|
| Defender species level below 3 | 100 |
| Defender stunned, flattened or senile | 100 |
| The partner is sick (condition 0x40), whoever is defending, so every attack in the fight | 100 |
| Defender speed buffer 0 or below | 100 |
| Defender anim 0x2E or above, so mid-technique | 100 |
| Tech is a finisher: also clears a block | 100 |
| Defender already blocking | 0 |
| Otherwise | the formula |

```
x   = acc/2 * (defSpeed - atkSpeed/10) / 999       each division truncates
x   = x * 6/5                                      if the defender is in idle anim 0x21 or 0x22
hit = clamp(acc - x, 0, 100)
```

The auto-hit checks come before the block check, so they beat a block. A standing target dodges more than a walking one. x goes negative when `defSpeed < atkSpeed/10`, which lifts the chance above accuracy. Speed is the only stat that lowers the chance of being hit, and the attacker's Speed barely counts.

### 7.7 Damage and type factors

```
F      = sum over the defender's 3 specials of TYPE_FACTORS[tech.special][special]; an empty one counts 10
normal = F * (P + d*P/500) / 30 * (90..110) / 100      d = off - def, clamped to -500..+500
finish = (off + P) * F / 30
           partner: * charge / 40, only when charge is 41 or more
           enemy:   * (100..200) / 100
           both:    * (90..110) / 100
```

P is power, each division truncates, the result is clamped to 1..9999, and tech 0x2D uses def*3/10 (`src/btl/battle_main.c:1988-2038`, `src/main/math.c:5-11`). A gap of +500 doubles power and -500 reduces it to 0, which the clamp makes 1: that is why a Rookie's hits on a boss show as 1. Finishers ignore Defense. Damage goes into `hpDamageBuffer`, and each tick takes 900 if above 999, then 80 if above 99, 6 if above 9 and 1 if above 0 (`src/main/utils.c:93-123`). A fighter counts as beaten as soon as current HP is at or below the buffer (`src/btl/battle_main.c:3795-3802`). A hit of 20 % of max HP or more is a "big hit" for the Def gain (`src/btl/battle_main.c:2144-2148`).

`TYPE_FACTORS` is indexed by element, Fire, Battle, Air, Nature, Ice, Mech, Filth (`src/main/item.c:94-102`; names [Horizon]). Stock values are 2, 5, 10, 15 and 20, so F runs from 6 to 60 and 30 is neutral. The same element against itself is not always 10. Horizon's 2.0/1.0/0.2 chart [Horizon] and Vice's rebalance [Vice] are their mods, not stock. No package's `main_exe` patch touches `TYPE_FACTORS`, `MOVE_DATA` or `MOVE_LEARN_CHANCES`; plugins, `disc_user` patches and the 1.5 delta were not scanned. [inferred]

### 7.8 Finishers

**Meter:** goal is `3000 - Speed` from base Speed at battle start, so a later buff does not change it (`src/btl/battle_setup.c:116`). Progress gains 1 every tick, `goal*2/50` when the fighter's own attack finishes (an interrupted one gets nothing), `goal*3/50` to a defender on a block and `goal*4/50` to its attacker (`src/btl/battle_main.c:667,1551-1558,2205-2211`). It is capped at the goal, and only a fighter with a finisher tech in slot 3 gains anything (`:2614-2632`).

**Slot 3:** only `moves[3]` can fire a finisher (`:617`). A finisher in slots 0-2 never fires. The weight on a finisher in slot 3 is dead, because `BTL_isMoveUsable` rejects it (`:2334-2336`).

**Firing:** an enemy fires by itself on the first free tick with a full meter, at the partner; the meter resets at selection (`:616-626`). The partner fires when `0x80` is pressed with progress exactly at the goal (`src/main/battle_tick.c:177-186`). The user faces the target with an aura for 80 ticks, and `NO_AI_FLAG` freezes all AI, status timers, speed regen and cooldowns until its animation ends (`src/btl/battle_main.c:2436-2449,1545-1548`). An attack already in flight that reaches the user removes the aura and lifts the freeze, with the meter already spent (`:2130-2139`). [not run]

**Partner charge:** 80 ticks, starting at 0; each press of input mask 4 or 8 (L1, R1 by PsyQ's layout [inferred]) adds 2, capped at 80 (`src/btl/command_menu.c:360-419`). Below 41 there is no multiplier, so it takes 21 presses to begin and 40 for x2.

**Enemy swing:** 0.9x to 2.2x, from the 100..200 and 90..110 rolls, with no Defense term. A finisher breaks a block and never misses, unless a Counter animation voids it (7.6).

**Species-specific tech:** `entityGetTechFromAnim` has one special case: entity type 0x3C (60, H-Kabuterimon) with anim 0x3C gives tech 0x70 High Electro Shocker, power 218, where `moves[14]` says 93 Electro Shocker, power 170 (`src/main/utils2.c:338-340`, stock `MOVE_DATA`). Damage, usability, the meter and the menu name use that function (`src/btl/battle_main.c:1879,2329,2621`, `src/btl/command_menu.c:351`). The EFE file loaded at battle start uses the raw `moves[]` value, and so does the launch distance (`src/main/btl.c:469`, `src/btl/battle_main.c:1196`). So this species plays 93's effect and deals 0x70's numbers, and an assert on EFE lists has to read the raw field. Tests watching the anim byte cannot tell which tech dealt the damage.

**Digimon World 1.5's damage multiplier** [M]: 1.5 replaces the tail of `BTL_calculateDamage` (0x8005C1DC-0x8005C1E4) and `STD_calculateDamage` (0x800641C4-0x800641CC), the stock `damage at least 1`, with a call to a helper at 0x801F0640, with the damage, the attacker entity and the tech. The helper takes byte 15 of the tech's `MOVE_DATA` row; when that is 0 and the attacker's type is 180 or above, and the type's effect-remap entry (11.2) names this tech, it takes 1 + the entry's second-hit bit instead. It multiplies the damage by that value (0 counting as 1) and keeps it at least 1; the caller's 9999 cap follows. So 1.5's "second hit" is twice the damage of the one hit, and every user of row 112, whose byte 15 is 3, deals three times (Gatomon's). No stock row has a non-zero byte 15, so the helper never changes a stock tech [disc]. Versus (`VS_REL`) has no such call [M]. The port reproduces it for a pack Digimon's own finisher only (INTERNALS 3.6, "Part 3 Phase B") [run 2026-11-27, `tools/verify_finishers.py multiplier`: x2, x3 and the cap].

### 7.9 Blocking and Counter

There is no block button: a block is the result of a failed roll (`src/btl/battle_main.c:2162-2224`).
1. **Counter:** if the tech is range 1, the defender is not blocking and owns tech 0x2D in a slot, has MP 165 or more, and rolls Speed/level %, it counters. This is the only way 0x2D fires. Commands 8-10 and every AI pick refuse it: `BTL_isMoveUsable` returns 0 for 0x2D (`src/btl/battle_main.c:2329-2332`), so a forced command 8 falls back to Your Call. 1.5 keeps both checks (its `BTL_REL` differs in these two functions only in relocated `DIGIMON_DATA` and `MOVE_DATA` addresses) and its Counter row equals stock's, so its Angewomon's animation 47 is Counter too [disc, M, 2026-12-07]. With Counter the only equipped move and Speed 999 (a sure roll), the stock Andromon and the converted Angewomon each cast it 0 times as command 8 in 15 s, and 3 to 23 times per 60 s across runs against enemies cut to a melee tech [run 2026-12-07, `tools/verify_dw15.py move47`]; the count follows how often the enemies miss [inferred].
2. If already blocking with iframes left, it only refreshes iframes to 3. No meter, no damage.
3. A range 1 tech still chips: damage * (10..30) / 100, minimum 1. A ranged tech that fails deals no damage, but steps 4 and 5 still apply.
4. Meter: `goal*3/50` to the defender, `goal*4/50` to the attacker. The partner's `blockedCount` +1.
5. The defender faces the attack, gets the blocking flag, anim 0x25 and 3 iframes.

A landed hit sets iframes from the tech (`:2157`) and plays anim 0x28 or 0x29 (`:3093-3147`).

### 7.10 Status effects

A landed hit rolls the tech's `statusChance` unless the target has `FIGHTER_FLAG_PROTECTED` (`src/btl/battle_main.c:3149-3199`). Only the Protection item (10) sets it, on the partner only, and the battle's end and the next setup clear it (`src/main/item.c:2231-2232`, `src/btl/battle_main.c:764`, `src/btl/battle_setup.c:96`). Enemies and bosses therefore have no immunity. A status already on is not refreshed. Timers pause during a freeze, except a flat timer at 65 or below (`src/btl/battle_main.c:2793-2828`).

| Id | Status | Effect | Length | `src/btl/battle_main.c` |
|---|---|---|---|---|
| 1 | Poison | `base.hp * (1..3) / 100` every 100 ticks | Until the fight ends or an item cures it | `:2792-2808` |
| 2 | Confusion | 70 % no target, else a random one; random usable move | 200..300 | `:3617-3633` |
| 3 | Stun | Stands still, auto-hit | 200..240 | `:1018-1025` |
| 4 | Flatten | Flat attack tech 0x79 every 40 ticks at range, auto-hit | 65 ticks of animation after the hit ends, then 224..304 | `:1367-1369,1577-1578,2825-2887` |

Cures on the partner: item 8, item 9 in battle, and item 0xC (`src/main/item.c:2218-2230,2315-2349`). An injured or sick partner (condition 0x20, 0x40) fights with Off, Def, Speed and Brains at -20 %, from battle start until the stats are restored (`src/btl/battle_setup.c:195-201`).

### 7.11 How a hit is delivered

Read in the decomp on 2026-12-09 for Part 9 (moves from files), and one run.

- **Which effect a move plays.** As a fight loads, `loadBattleData` walks each fighter's four equipped animations: the tech is `DIGIMON_DATA[type].moves[anim - 0x2E]`, its effect id is tech + 0x100, and `getEFEDATEntry` reads `EFEDAT.EFE`'s 10 sectors at (id - 0x100) * 10. An equipped animation whose tech reads 0xFF is cleared from the slot there. This happens after `BTL_initializeEFEEngine`, so anything written to the move rows before that call decides what loads (`src/main/btl.c:455-475`, `src/main/efe.c:1040-1049`). Each fighter's `effectSlot[j]` then names its slot j's loaded effect (`src/main/btl.c:489-498`).
- **The species list is per-species anchor data.** `BTL_checkTechCompatibility` pops a list of 10-byte entries, {i16 type, `EfeBoneOffset` {boneId, x, y, z}}, ended by a negative type, and searches it for `getOriginalType(caster)`. A match makes that entry's bone and offset the place the effect is drawn from (`EFE_BONE_OFFSET`); no match ends the script (`src/btl/battle_effect.c:4660-4678`, `include/dw/efe.h:55-64`). So a list says where on each listed body the effect starts, not just who may use it.
- **Four tests make attack objects.** Each sets the defender's `isHit` to 1 and adds one attack object (`addAttackObject`) for the fighter it found:
  - box: an axis-aligned box of a given extent round the effect instance's position; the first fighter with `isHit` 0 inside it, one per call (`BTL_applyBoxAttackHit`, `src/btl/battle_effect.c:2263-2302`);
  - radius: every fighter on the map with `isHit` 0 whose x-z distance from the instance is within r plus its own radius, several per call (`BTL_applyRadiusAttackHit`, `:2304-2355`);
  - line: from the instance's position to the caster's, against each fighter's radius square and a height check; the first one, one per call (`BTL_applyLineAttackHit`, `:2357-2415`);
  - target: the script's named target, if its `isHit` is 0 (`BTL_addAttackObjectToTarget`, `:4491-4518`).
- **So geometry can miss.** An object exists only when the script tests while the effect's position meets a fighter. A cast makes one object per successful test, and a fighter can be found again only after its `isHit` is cleared: by a reaction, a block, a Counter's void, or its own attack ending (`src/btl/battle_main.c:1565-1567,2118,2123,2224`). How many tests each stock tech's script makes was not tallied [not run].
- **A move list slot past the model's table, run.** Agumon's live row with tech 18 (Winter Blast, whose list holds type 3) in slot 8, after its finisher, and the partner's `animPtr` (`Entity` +8, read only by `startAnimation` and `initializeDigimonObject`: `src/main/anim.c:216`, `src/main/model.c:2834,2851`) pointed at a copy of its table with entry 0x36 (0x2E + 8) set to Spit Fire's entry, the offsets rebased: equipped as 0x36 alone in the battle room, it played twice with two damage events, and battle start left the pointer alone [run 2026-12-09, a throwaway spike on `build-debug`].
- **dw.moves' borrowed animations fire other moves' effects, run.** Each of dw.moves' 12 moves plays one stock move's animation (A) with another's effect (E). Each was equipped alone on a raisable learner (a Rookie where one learns it) in a field fight in the battle room, and each hit. In every fight:
  - the lend took a free slot k of the species' row, and `animPtr` pointed into the port's alias copy, whose entry 0x2E + k was the model's own entry for A;
  - the EFE model slot of 0x100 + L held E's own `EFEDAT.EFE` entry, not the effect of stock tech L;
  - the partner's cast record `stats.current.unk1` (`Entity` +0x50) read 0x100 + L, so the game cast the lent tech;
  - the foes' equipped moves were emptied, and the first foe's HP fell at least once after the partner's animation 0x2E + k had started. The tool holds that HP at 9000 and stops counting once the move has a cast and a fall, so the hit counts are floors.

  The pairs, each pose with the effect it fired:
  - Agumon: Spit Fire's with Magma Bomb (Ember Volley);
  - Betamon: Giga Freeze's with Winter Blast (Frost Burst);
  - Patamon: Dynamite Kick's with Sonic Jab (Rapid Jab), and Wind Cutter's with Spinning Shot (Gale Spiral);
  - Kunemon: Static Elect's with Megalo Spark (Static Tempest), and Poison Powder's with Danger Sting (Thorn Barrage);
  - Kabuterimon: Red Inferno's with Prominence Beam (Sunflare Lance), and Charm Perfume's with Green Trap (Bramble Snare);
  - Garurumon: Ice Statue's with Giga Freeze (Glacier Lance);
  - Andromon: Buster Dive's with Megaton Punch (Meteor Fist), Megaton Punch's with All Range Beam (Arc Cannon), and Metal Sprinter's with Pulse Laser (Pulse Driver).

  So a melee pose fires a wide effect (Megaton Punch's, range 1, with All Range Beam, range 3), and a wide pose a melee one (Poison Powder's, range 3, with Danger Sting, range 1).
  - A control fight, with no move equipped and the foes' moves emptied, saw the foe's HP fall 0 times in 30 s, so the falls were the moves'.
  - With the foes armed, an earlier, uncommitted version of the control saw the foe's HP fall 10 times in 30 s once and 0 times once, against two wild Rockmon (108). With the partner unarmed, the likely source is the other Rockmon's moves [inferred]. So a test that counts a partner's hits by a foe's HP must stop the other foes attacking.
  - `content.move.lend_failed` stayed 0, and after each fight control came back and every row was at rest. Each setup and fight set poopLevel 9999 and cleared the poop bit. Without that, one earlier run never got control back after a win, with the Tamer in state 6. Poop is the likely cause, from the code path (the poop bullets in 8) and these clean replays; that run never recorded the partner's state or the poop bit [inferred]. [run 2026-12-13: `tools/verify_moves.py --mode dwmoves_cast`, three passes on ports 7630-7636, 7640-7646 and 7650-7656, each with the control at 0 falls].
  - `CombatData.player.usedMoves` never holds the partner's casts: only a non-partner caster's tech is added (`src/btl/battle_main.c:2545-2561`) [code]. In these fights it never held the lent L [run, same].
  - A save with a dw.moves move equipped Continues with dw.moves off, and its stock slots 0 and 2 cast with the foes' moves emptied and win the fight. It keeps the record's lines and gets the move back when dw.moves is on again [run 2026-12-13: `tools/verify_moves.py --mode dwmoves_off`, ports 7660-7662 and 7670-7672].

### 7.12 Flee

Choosing Run sets the command at once and cannot be undone (`src/main/battle_tick.c:74-85,144-167`). There is no roll: `handleFleeing` only steers the tamer back along his path (`:189-232`). `FLEE_TIMER` gains 1 per tick while the item box is closed. From 19 attack objects are dropped, though poison still ticks; at 20 the fade starts; at 41 the fight ends, about 2 s in all, if partner HP minus the damage buffer is above 0 (`src/btl/battle_main.c:2111`, `src/btl/battle_setup.c:338`). A partner already at 0 HP loses instead (`src/btl/battle_main.c:1853-1861`).

The script then adds 1 to `BATTLES_FLED` (cap 9999) and changes map to `PREVIOUS_SCREEN`, spawn `PREVIOUS_EXIT`, with no name card (`src/main/script_interp.c:1929-1941`). A fled fight always leaves the map. In the `fight` test the player reached map 2 at (1350, 0, 2350) and the boss was back at full HP on the next visit. [run]

### 7.13 Winning: run-off, gains, bits, drops, learning

`BTL_handleVictorySequence` (`src/btl/battle_main.c:868-964`): pose, end box, anim 0x2C on each enemy, then the run-off unless trigger 1 is set.

**Run-off:** when 0x2C ends the enemy starts anim 0x24, ticked twice per frame, and faces the record's flee point once. It then moves by root motion along that bearing, with no collision and no distance check, past the point if need be (`:948-954`, `src/main/battle_tick.c:308-314`). The loop has no timeout: it waits until all 8 corners of every enemy are outside a 320x240 box round the screen centre in the same pass (`src/btl/battle_main.c:955-961`, `src/main/map.c:3871-3919`). A flee point on screen does not hang it; an anim 0x24 that does not loop or has no forward motion would. [inferred] The test also never reports type 0x98 in anim 0x1C as off screen (`src/main/map.c:3880-3882`). The port's widescreen widens this test through the hooked `isOffScreen` (`dw_ws_camera.c:446-470`). Both 4:3 and 21:9 ended the run-off in the `fight` test. [run]

**Stat gains** (`src/main/battle_ui.c:127-191`), per stat:

```
E = highest starting value among the enemies, P = the partner's starting value
den = P*10 (10 if P is 0), f = 10, 12, 16 for 1, 2, 3 enemies
E >= P: gain = ceil(E*f / den)
E <  P: +1 at E*f*100/den percent
still 0: +1 at a chance from the fight
```

That last chance is HP lost % for HP; hits*10 % for MP and Off; big hits*10 % for Def; blocks*10 + HP lost %/2 for Speed; hits*5 + big hits*5 % for Brains. "Hits" counts the partner's finished attacks, landed or not (`src/btl/battle_main.c:1551-1554`). Caps are 9999 for HP and MP, 999 for the rest (`src/main/battle_ui.c:568-580`).

**Bits:** the sum of the fought NPCs' `bits`, no multiplier, wins only. It counts up 1 per tick unless confirm or cancel skips it, and `MONEY` caps at 999999 (`src/main/battle_ui.c:306-309,427-445`). 5000 bits take 250 s unskipped. **Drops:** each enemy rolls `DIGIMON_DATA.dropChance` % for `dropItem`, never on screen 0x8F; the item lands where the enemy stood (`:193-206,400-407`). The map record has no drop field.

**Learning** (`:223-276`): each tech an enemy fired, below 0x3A, up to 12 distinct (`src/btl/battle_main.c:2551-2561`), that the partner lacks, whose element is one of its 3 specials, and which is in its species list. Roll `MOVE_LEARN_CHANCES[tech][index of the matching special]`; one winner at random.

The details of that roll [decomp]:
- **The matching special.** It is the first of the 3 that matches. The loop breaks there: `bne` at 0x800ED470, then a branch out with `foundIdx = j` in its delay slot.
- **The roll.** A candidate needs `chance > randomLimit(100)`. The 100 is the immediate of `addiu a0, zero, 100` (0x24040064) at 0x800ED528, in the delay slot of `jal randomLimit`; dw.vanilla.gameplay's tech-mastery rewrites it to 50 or 1.
- **The winner.** It is `randomLimit(count)`, drawn even when there is one candidate.
- **The box line.** `BTL_appendMoveLearnedText` strcats yellow, `MOVE_NAMES[move]` and `BTL_STR_LEARNED` (0x80072FE4) into `BTL_END_BOX_TEXTBUFFER` (BTL_REL 0x80073EA0, 0x400 bytes; `src/btl/battle_hud.c:383-390`).
- **Timing.** `handleBattleEndBox` runs the learning (`src/main/battle_ui.c:335`). It is called by `BTL_handleVictorySequence` only after the victory pose's `BTL_battleTickFrame` loops (`src/btl/battle_main.c:885-919`), many frames after `BTL_deinitializeCombat`'s `BTL_removeCombatObjects`.

In the game, the box read `#C7Fire Tower#R#C1learned!#W` [run].

**The Abandoned Factory teaches Arc Cannon, run.** With the factory on and the learning odds guaranteed, the first Guardromon pair on AFAC2 (records 0 and 1) fought with dw.moves' Arc Cannon in slot 3:
- the serve wrote its list index (64) in CHAR_EQUIP records 0-3 slot 3, and both foes were lent it under one L (0, Fire Tower's row) in species slot 5, animation 0x33;
- held to slot 3 (movesPrio 0, 0, 0, 35, slots 0-2 emptied once no stock move was queued, the partner's moves held), the foes cast it with damage events on the partner, their cast records (`Entity` +0x50) read only 0x100, and L entered `usedMoves`;
- in each of the two runs' Andromon fights the second Guardromon went to 0 HP while the partner's moves were held (from 3200, and from 65 at the pin), and in both Devimon fights it lost HP (3200 to 2430, and 3200 to 2563 with its own cast record unchanged), so Arc Cannon's range-3 effect also hits the caster's ally [inferred];
- won with Andromon (specials mech, battle, air), Arc Cannon was learned (LEARNED_EXTRA bit 0) and the box read `#C7Arc Cannon#R#C1learned!#W` after the drop line, the stock learned bits unchanged;
- won with Devimon (battle, air, ice: no mech), nothing was learned and no line named it.

[run 2026-12-13: `tools/verify_moves.py --mode factory_learn`, ports 11560-11561 and 11570-11571]

**Injury:** if the partner is not injured and any hit landed in the fight, on either side, since `HAS_TAKEN_DAMAGE` is set for every defender, chance tiredness minus HP % (`src/main/battle_ui.c:209-221,323-331`, `src/btl/battle_main.c:2143`).

**End box stall:** when a gain carries Brains to 800 or 999, the box text gains "10" or "20", the US reader returns without advancing on the character '0', and the box never reports finished, so the game hangs on the win (`src/btl/battle_hud.c:337-348,463-466,523-530`, `src/main/battle_ui.c:392-398`). Crossing 700 or 900 adds 4 to the line count for text with one row break (`src/btl/battle_hud.c:378`), so the reader runs on past the text until a stray '0' stalls it or stale row breaks make up the count: and it froze in the game at both [run]. A stock bug, with an optional fix in 12.1. The freeze symptom is reported by Vicen [Vice], and Horizon patches a soft lock from this message [Horizon].

### 7.14 What each outcome costs

| | Win | Flee | Loss |
|---|---|---|---|
| Happiness | +2 | -10 | -30 |
| Discipline | none | -6 | -20 |
| Tiredness | +5 | +7 | none |
| Further tiredness if current MP is exactly 0 (an integer division bug) | +10 | +10 | none |
| Food | -35; if hungry -15 and starvation timer -40 | same as win | -20; if hungry starvation timer -40 |
| Poop level, or if poopy the pooping timer | -2, -400 | same | same |
| Partner `battles` (feeds evolution) | +1 | none | none |
| Clock | +20 minutes, `CURRENT_FRAME` +400 | same | same |
| Bits, gains, drops, learning, injury roll | yes | no | no |
| Items | none | none | `count*30/100` filled slots, whole stacks |
| Lives | none | none | -1, and at 0 lifetime becomes 0 |
| Map | stays | `PREVIOUS_SCREEN` | a death map, 7.15 |

Code: `src/main/tamer.c:850-870,885-947`, `src/main/partner_impl.c:2040-2057`, `src/main/script_interp.c:1919-1927`, `src/main/script_common.c:1340-1384`. Lost items reach the recycle shop's stock if recyclable, capped at 99; the others are destroyed; the count goes in pstat 0xC8.

When the +20 minutes crosses an hour, lifetime -1 and the sick, injury and sleep counters tick, but `evoTimer`, age and the daily reset do not (`src/main/tamer.c:892-930`). So about one battle in three costs a lifetime hour with no evolution progress. [inferred] A hungry partner can also take a care mistake here (`:932-938`).

### 7.15 Loss routes

Outcome -1 jumps to MAPHEAD section 0x4DE (`src/main/script_interp.c:1919-1927`), decoded from `MAPHEAD.SCN` 0x5FD6-0x6033. It clears trigger 1, sets trigger 0x29 (consumed by `checkShopMap`), and routes; a routine here is op 0x49 `CALL_DIGIMON_ROUTINE` (`src/main/partner.c:1139-1214`, `src/main/tamer.c:1699-1749`):

| Test, in order | On exit | Routine | What runs |
|---|---|---|---|
| Lives are 0 | section 0x49 | 7 | Tamer state 17: MURD, then DOOA |
| Lifetime is 0 (written as <=0, compared unsigned) | section 0x47 | 3 | Partner state 8: DOOA, natural death |
| Otherwise | section 0x48 | 9 | Tamer state 19: MURD, a life lost |

Sick for 12 hours and natural death reach the same section (`src/main/partner_impl.c:1907-1944`). Sections 0x47-0x49 are not in MAPHEAD: they resolve after the map change, in scripts 165 and 178, which jump to script 212. That clears trigger 1 and pstat 0xFA again and tops up HP and MP. The map is row 205 if trigger 0xDC or 0xD6 is set or pstat 1 (prosperity) is 50 or more, else row 218, exit 1 (`src/murd/murd.c:780-786`, `src/dooa/dooa.c:1734-1740`).

From the glade, a fresh card lost and ended on row 218 at (-87, 0, -528). [run] That is the routine 9 route. [inferred] The last-life and lifetime routes were never run from row 239, and neither has a map dependency in MURD or DOOA that a search found. [inferred] Losing the last life also forgets (10-tamer level)*2*learned/100 moves, rounded, through `lostAllLives`, `CALL_ROUTINE` 0x2F in script 212's section 0x49 (`src/main/script_common.c:2456-2518`, decoded from the disc); `unlearnMove` clears bits 16-31 of the word on every call, so one forgotten move can take up to 16 others (`src/main/utils2.c:519-540`).

**A life lost can evolve the partner.** Script 212's section 0x48 (the routine 9 route) tops up HP and MP, then `STORE_DIGIMON_TYPE 103` and, by species: the Rookies Agumon, Betamon, Gabumon, Elecmon, Patamon, Kunemon, Biyomon and Palmon (3, 4, 17, 18, 31, 32, 45, 46) become Bakemon (37) when `STORE_RANDOM 110 99` gives 9 or less, so 10% (`randomLimit(value + 1)`, `src/main/script_interp.c:820-824`); MetalGreymon and Megadramon (12, 54) become SkullGreymon (26) at 10%; Kokatorimon (50) becomes Phoenixmon (59) at 10%; Angemon (20) becomes Devimon (6) at 50% when stat 10 is 49 or less. Each sets pstat 254 and calls `CALL_DIGIMON_ROUTINE` 10 (`EVOLUTION_TARGET` = pstat 254, partner state 13, `src/main/partner.c:1207-1210`), then shows "has digivolved!" [disc: `tools/dis_script.py 212 0x48`, offsets 0x7E4-0x98A, read 2026-12-13]. The scene is a full evolution, so the new form learns its move (8.9): after a lost fight on a pack screen, Agumon became Bakemon and EVL's `learnMove(12)` (Static Elect, ra 0x8006394C) set stock bit 12 before control returned on row 218 [run 2026-12-13: a write trace on the learned bits, port 12104, caught the write; `tools/verify_moves.py --mode learn_refused` at ports 12140, 12144 and 12324 measured the partner as 37 with new stock bit 12]. That this evolution is section 0x48's roll is [inferred] from the disc script, the species and the lack of another route. A test that loses a fight and compares the learned bits or the species must allow for it.

### 7.16 What is reloaded after a battle

A flee or a loss changes map, which reloads everything. A win re-reads only the tile set (TFS) (`src/main/tamer.c:863`), the likely reason being that the EFE engine and `BTL_REL` overwrote `GENERAL_BUFFER` (`src/main/btl.c:455`). [inferred] The MAP file, collision and warps are not read again. The map's sound bank comes back during the pose and the BGM on return (`src/btl/battle_main.c:892-902`, `src/main/tamer.c:862`). A fought enemy has HP, MP and stats restored before the pose (`src/btl/battle_main.c:755-762`), and `isOnMap` 0 with trigger 1 clear. The partner's base stats come from the start values plus gains, and its current HP and MP are kept (`src/main/battle_ui.c:488-494`).

Records are re-read on every map load, so a record's `curHP` below HP applies again each visit, while a re-fight on the same load comes back full (`src/main/overworld.c:1052-1053`). A map's `SET_DIGIMON` is what puts a beaten NPC back. After a win on the glade the TFS bytes in `GENERAL_BUFFER`, the collision grid, the 28 sprites, the camera and the day palette all matched the package's files, and the boss had left the map; on the next visit it stood at 8800/8800. [run]

### 7.17 Worked example: the secret boss

`BOSS` in `tools/gen_newmap.py`: H-Kabuterimon (species 60, level 5, radius 250, specials Nature, Battle, Fire), HP 8800, MP 16000, Off 820, Def 640, Speed 520, Brains 400, bits 5000. Trigger 1 clear, so it can be fled, it pays MP and it runs off. Autotalk 0, no flags, back every visit. Brains 400 keeps it from going senile, and its kit has no buffs.

| Anim | Tech | Name | Power | MP paid | Acc | Element | Status, chance | Weight |
|---|---|---|---|---|---|---|---|---|
| 50 | 47 | Buster Dive | 500 | 258 | 80 | Battle | Confusion 14 % | 35 |
| 56 | 33 | Bug | 500 | 354 | 80 | Nature | Flatten 35 % | 25 |
| 55 | 35 | Insect Plague | 58 | 96 | 83 | Nature | Poison 90 % | 40 |
| 60 | 0x70 | High Electro Shocker | 218 | 0 | 100 | Fire | none | 10, dead |

- **Picks** are 35:25:40 with no idle share, a mean of 217 MP. 16000 MP buys about 73 picks; Bug drops out below 354, Dive below 258, all below 96. [inferred] Earlier notes that say 6000 MP are stale.
- **Damage at F 30:** Dive or Bug on Def 600 is 648..792, on Def 999 is 288..353, and on Def 320 or less is 900..1100. Plague on Def 600 is 74..91.
- **Finisher:** (820+218)*F/30, so 934..2283 at F 30, 1245..3044 at F 40 (MetalGreymon), 1868..4567 at F 60. A partner with less HP than that can be one-shot.
- **Meter:** goal 2480, so 124 s with nothing else, +99 per finished attack, +148 when it blocks, +198 when its attack is blocked. In three `fight` runs against a maxed partner its anim first appeared at 42, 62 and 82 s by the wall clock. [run]
- **Hit rolls, acc 80:** it hits a defender of Speed 450 at 65 % moving, 62 % standing, and of Speed 999 at 43 % and 36 %. A Speed 450 attacker hits it at 61 % and 58 %. After Dive or Bug its buffer is -155, so every hit lands for 52 ticks; it takes 86 ticks to reach 100.
- **Its element sums:** Ice 50, Fire 45, Battle 35, Air 35, Nature 30, Mech 30, Filth 22. Off 600 with a 500-power Battle tech deals 482..589 to it. Poison on it is 88..264 per 100 ticks, about 35 HP/s.
- **A win** against the default partner of `measure` (5500/5000/600/600/450/450) pays HP +2, MP +4, Off +2, Def +2, Speed +2, Brains +1 at 88 %, 5000 bits and item 0 at 10 %. Learning chances by special slot: Dive 16, 7, 0; Bug 12, 8, 0; Plague 24, 16, 13.
- **The first win pays a haul, once** (`HAUL` and `BITS` in `tools/gen_newmap.py`, `haul_tail` in `tools/newmap_engine.py`; the folder's `script.txt` compiles to it, 1258 B with the boss's talk before Part 9 Phase C; with the Bramble Disk as a ninth kind, its catch-up arrival and the paid boxes as `text paid` lines, 1666 B from `content_check script`). The hardest optional fight in the port pays five of each of the six stat chips (items 23-28: permanent +50 Off, Def, Brain or Speed, +500 HP or MP each, capped 999 / 9999, `handleChips`), five of item 3 (+9999 HP battle heal, merit value 20) and five of item 12 (full revive and cure, merit value 100, the rarest medicine), and 60,000 bits: 30 chips (the factory's reward is a Metalbanana and six chips), 10 top heals and a sum twelve times the 5000 the boss itself pays. Left out on purpose: the evolution items 71-114 and 125-127 (they set `HAS_USED_EVOITEM`, which only boot clears, 12.2), the Omni Disk and the other stock stat disks (a capped disk after an Omni Disk lowers the stat, 12.2; the Bramble Disk the haul pays since Part 9 Phase C is a dw.moves Tech Disk, not a stat disk), the DV Chips 29-31 (-24 h of life and 10 % a tamer level), Auto Pilot (22, runs a story script section) and the Training Manual (33, its effect unread). The generator reads the names from the disc's item table (`ITEM_PARA`, 32 B records) and writes from them both `script.txt`'s stock item keys and, since Part 9 Phase C, its paid boxes as `text paid` lines ("Got Off. Chip x5!" ... "Got Bramble Disk x1!", "Got 60000 bits!"; `PAID_PAGES` in `tools/gen_newmap.py`), so the served script carries those lines as written. Before that the script had no `text paid`, and the served script printed each item's name from its `ITEM_PARA` row in the arena when it was compiled (`map_get_script`, `content/content_maps.cpp`), `content_check script` the stock names (`content/content_stock_names.inc`) [code]. The 1.5 image named all eight ids the same (the 32 B records of all eight ids are equal).
  **The rules for a bag without room or a full purse (`haul_tail`):** trigger 630 set: end. Then two IFs, nothing given if either jumps. (1) One IF over the nine items, OR of `held > 99 - amount` (`24 00 id 04 u16`, item count compare, `64 00` for the rest): any stack that would pass 99 jumps to the stack box. (2) The purse: `25 00 00 04 s32`, money compare (`scriptCompareMoney`, `src/main/script_value.c:375-386`; one pad more than the item compare), `money > 999999 - BITS`: `ADD_MONEY` stops at 999,999 (`src/main/script_interp.c:1119-1125`) and would lose the excess with the flag set, so a purse that cannot take the whole sum jumps to the purse box ("Your purse is too full. Spend some bits first."); the boss's own bits are already in by then, so the limit is on the purse after the fight. Else the nine `GIVE_ITEM`s (the Bramble Disk the ninth, by the item value dw.moves bound it to at serve), each followed by an IF on trigger 0; a failed one (no free slot, since the stack check ruled out the other failure) falls into a chain of `REMOVE_ITEM`s, last given first, so the bag is byte for byte as it was. Then the count: `SET_PSTAT 90 0` and, per kind, an IF on `item == 0` adding 1, so pstat 90 (free, not saved, 4.7) holds how many kinds the bag lacked before the attempt, and the full box prints it with the text control code `04 90` ("Needs N free slots."): the exact number of free slots the haul needs, not a ceiling. It ends with 630 clear. When all nine are in: `ADD_MONEY` (`2A 00 s32`), set 630, four paid boxes (nine item lines and the bits, three lines a box). Bits come with the items, never before. With the disk, a full bag counted pstat 90 = 9, and = 7 with two kinds held; one free slot was refused, the bag unchanged; with 9 free everything arrived, the disk x1, and the four paid boxes showed [run 2026-12-13: `verify_newmap.py reward`, port 12140]. The run below is the 8-kind haul before Part 9 Phase C.
  [run 2026-11-15, `verify_newmap.py reward`, boxes read from the script pointer as above, the bag compared byte for byte, bits from `MONEY`: a full bag, 1, 7 of 8, and (kinds 23 and 24 held with 1 slot free, a rollback over held stacks) each left the bag unchanged and 630 clear, showed only the full box and paid only the fight's 5000, with pstat 90 = 8, and = 6 when two kinds were held; item 23 at 99, and item 12 (the last kind) at 95, showed only the stack box and changed nothing; a purse of 940,000 after the fight (one over the limit) showed only the purse box and changed nothing; with 8 free slots every item arrived x5, the bits rose by 65,000 (5000 + 60000), 630 was set and the three paid boxes showed in order; the next win changed nothing and showed no box; with 630 cleared, item 23 at 94 and the purse exactly at the limit after the fight (939,999) the win left item 23 at 99, the other seven at 5, the bits at 999,999 and the paid boxes shown; a card saved after it loaded on the stock game with 630 and the items on it, `off --card reward`.] Not run: whether the extra chips are wise for balance (they are the owner's to tune in `HAUL`).
- **Flee point** (3400, 0, 1150) is only a bearing. From wherever the fight ended it heads east, or west if it stands east of x=3400, through whatever is in the way. [inferred]
- **Repeats:** 5000 bits beats its item cost, as heals of 500, 1500, 5000, 9999 HP cost 100, 500, 1000, 2500 bits (`src/main/item.c:745-781,2064`), and a partner just below a Brains threshold can hit the end box freeze (12.1). [run]

Scale, from the disc's records as HP/MP/Off/Def/Speed/Brains/bits: Machinedramon on MGEN99 9400/9000/999/650/400/300/9999, MetalGreymon on MGEN98 8600/7800/900/620/400/300/6200. Stock no-escape bosses pay no MP, as they run with trigger 1. [inferred]

**The sim is an estimate, and an optimistic one (7.18).** `tools/fight_sim.py` reads the boss from `BOSS` and the moves from your disc. Win rates, with no items, 2 medium heals and 3 large heals:

| Partner | HP/MP/Off/Def/Speed | No items | 2 x 1500 | 3 x 5000 |
|---|---|---|---|---|
| Fresh MetalGreymon | 4500/4000/550/550/400 | 0.6 % | 2.6 % | 15.6 % |
| Average Ultimate | 5500/5000/600/600/450 | 4.6 % | 24.2 % | 81.2 % |
| Trained | 7000/6500/750/750/600 | 38.8 % | 70.2 % | 99.8 % |
| Maxed | 9999/9999/999/999/999 | 97.8 % | 99.8 % | 100 % |

Champions and Rookies never win. On the same rules, for the fresh, average, trained and maxed partners with no items, stock MetalGreymon on MGEN98 gives 1.2, 8.2, 56.4, 99.4 % and Machinedramon on MGEN99 gives 0, 0.4, 7.8, 85.6 %, so the boss falls between them in this model. Its docstring lists what it leaves out: buffs, flatten acting as stun, the partner's fixed proportions, block state, walking, and everything in 7.11. A partner that heals pays for its moves too, so the fresh partner with 3 large heals runs out of MP in 60 % of fights.

### 7.18 How to measure a fight

```
py -3.12 tools/verify_newmap.py measure --map glade --seed <card dir> --stats hp,mp,off,def,speed,brains [--heal N]
```

It evolves the partner to MetalGreymon, sets the stats and moves once, warps in, talks, then pokes nothing and presses only the finisher button, so the partner stays on Your Call with no items and no charge. `--heal N` is the one exception: it stands in for N large recovery items, adding 5000 HP when the partner falls below 2500, with none of a real item's delay. It prints boss and partner HP and MP and the picks every 15 s, then `MEASURE` lines (`measure_fight` in `tools/verify_newmap.py`). PASS only means it finished. `fight` mode is no measure: it rewrites both sides' HP and MP every poll and forces the boss to 1 HP (`win` there).

Read it with these traps in mind:
- "Boss HP left" is the last sample taken in state 1, because the game restores it as the fight ends (`src/btl/battle_main.c:748-758`). It can miss the last hit.
- Seconds are wall clock, and headless runs are not a speed measure. `BATTLE_FRAME_COUNT` / 20 is game time.
- "MP ran out" is the first time its MP read below 96, its cheapest move.
- Picks count anim changes. MP spent divided by cost is the firmer count, as in 7.5.
- Single runs vary with AI, misses and finisher timing, so take several. [Horizon]
- Tamer state 20 is the game's announcement state, and the warp the test makes cannot finish while it waits for a button. All six stats at their maximum earn medal 7 (`src/main/tamer.c:738-746`), which stopped 4 runs of 4, so use Brains 998. It can also come from other medals, a tamer level or the partner falling sick (`src/main/tamer.c:795-796`, `src/main/partner_impl.c:1898`, `src/main/item.c:3055`); one trained run stopped there for a reason not traced. Run it again.

Real fights on the shipped numbers, with only the finisher button pressed [run]:

| Partner HP/MP/Off/Def/Speed/Brains | Healing | Won | How they went |
|---|---|---|---|
| 5500/5000/600/600/450/450 | 3 x 5000 | 0 of 4 | 106-139 s, boss left on 142, 1856, 2755 and 4779 HP |
| 7000/6500/750/750/600/600 | none | 0 of 4 | 57-88 s, boss left on 3204, 3863, 4628 and 6702 HP |
| 7000/6500/750/750/600/600 | up to 2 x 5000 | 3 of 3 | 73-104 s, 1 or 2 heals used, partner left on 3050-6482 HP |
| 9999/9999/999/999/999/998 | none | 2 of 4 | Wins in 57 and 71 s; losses in 101 and 102 s, boss left on 727 and 511 HP |

So it is a hard fight that a trained partner can win with large heals, and a maxed partner with none about half the time. These are small samples with no commands given, and a real item costs time that `--heal` does not.

The sim is too kind. For these rows it gives 81.2 %, 38.8 %, 99.8 % (its column for 3 heals, the nearest) and 97.8 %. So the stock comparison in 7.17 does not show where the boss falls in the real game; no stock boss has been measured this way.

One of the maxed wins never gave control back. Its Brains of 998 can cross 999 on a win, so that is probably the end box freeze (12.1) [inferred]: the run ended before anything looked at the screen.

The Abandoned Factory's tiers, measured the same way (`tools/verify_factory.py measure --tier guardian|boss`, which shares `Field.measure` in `tools/field_drive.py` with the glade's), one run each on the first row, 5500/5000/600/600/450/450 with 3 x 5000 [run 2026-11-13]:

| Fight | Sim, that cell | Won | How it went |
|---|---|---|---|
| Glade boss, H-Kabuterimon (rerun beside these) | 80.8 % | 0 of 1 | 74 s, boss left on 2757 of 8800 HP, all heals used |
| AFAC2 guardian, Giromon | 79.5 % | 0 of 1 | 64 s, guardian left on 4777 of 7600 HP, all heals used, its finisher once |
| AFAC4 boss, Machinedramon | 62.0 % | 0 of 1 | 87 s, boss left on 3991 of 9000 HP, all heals used, Infinity Cannon once |

Single runs are too few to rank the three. All lost on a cell where the sim gives 62-81 %, as the glade's four runs above did, so the sim is kind to every tier, which the runs here cannot size per tier: the guardian was left on 63 % of its HP, the boss on 44 % and the glade boss on 31 %, out of the order the sim gives [inferred].

The Black Market's MetalEtemon (`tools/verify_market.py measure --stats ...`), one run each [run 2026-11-21]: 5500/5000/600/600/450/450 with 3 x 5000 lost in 101 s, him left on 5273 of 9000 HP, the partner's MP dry at about 60 s (sim 50.3 %); 7000/6500/750/750/600/450 with 3 x 5000 lost in 177 s, him on 1982 (sim 100 %); 9999/9999/999/999/999/450 with none won in 70 s on 4587 HP (sim 100 %). Brains 450 keeps medal 7 away (the maxed run with Brains 999 stopped at tamer state 20 twice).

---

## 8. The partner

Read from `src/main/partner_impl.c` unless another file is cited; a bare `:N` is a line in that file. This is the USA path. No test in this repo exercises the care timers on purpose, so these rates are read, not measured. Horizon's 408 h lifetime, +3/-3 region tiredness and 168 h Champion wait are its own changes, not stock [Horizon]. Stock bugs named here have their detail in section 12.

### 8.1 Time

20 ticks are a game minute (1 s at 20 Hz), 1200 an hour (1 min), 28800 a day (24 min), and 30 days a year. `tickGameClock` (`src/main/clock.c:96-172`) moves `CURRENT_FRAME` only with `GAME_STATE` 0, not fishing, the map layer on and `IS_GAMETIME_RUNNING` set. Pstat 0 sets the speed: 0 normal, 1 double, 2 half. Value 3 blocks pause (`src/main/utils2.c:408`), but the clock rewrites it to 0 on its first running tick (`src/main/clock.c:109-112`), so 3 never stops time and the branch at `src/main/clock.c:115-117` is dead. Each hour: evoTimer +1, lifetime -1. Each midnight: age +1 and `dailyPStatTrigger`. Each year: tamer level +1 at 5% if happiness is 100, -1 at 10% if negative. `tickConditions` (:2059) runs the care ticks only in `PARTNER_STATE` 1, with the clock running and moved and no fade lock (:2072-2074), so "per N ticks" below means clock ticks in the field. Other activities skip the clock and pay a lump:

| Event | Clock | Food, or if hungry | Poop, or if poopy | Lifetime | evoTimer |
|---|---|---|---|---|---|
| Battle, any outcome (`src/main/tamer.c:885-965`) | +20 min | -20, starvation -40 | -2, timer -400 | -1 if the hour rolls | none |
| Training (`src/trn/trn_reward.c:721-804`) | +1 h | -60, starvation -120 | -6, timer -1200 | -1 | +1 |
| Sleep (8.4) | to wake hour | timer reset | no change, or a pile if poopy | -hours slept | +default hours |

The battle lump has no age, daily reset or year check, so three battles cost a lifetime hour with no evolution progress. That matters for any repeatable fight.

### 8.2 Meters

- `PARTNER_PARA` (`0x80138460`, 0x84 bytes, `include/dw/params.h:34-100`) is i16 after the condition word: +00 condition, +04..+0A sleepy and wake h:m, +0C/+0E hours awake/asleep, +10 timeAwakeToday (10-minute units), +12 sicknessCounter, +14 missedSleepHours, +16 tirednessSleepTimer, +18 poopLevel (1 = 200 ticks), +1E virusBar, +20 poopingTimer (ticks), +22 tiredness, +24 subTiredness, +26 tirednessHungerTimer, +28 discipline, +2A happiness, +30 timesBeingSick, +32 sicknessTries, +34 areaEffectTimer, +36 sicknessTimer (hours), +38 injuryTimer (hours), +3A nextHungerHour, +3C energyLevel, +3E foodLevel (minutes), +40 starvationTimer, +42 weight, +48 remainingLifetime (hours), +4A age (days), +4C/+4E/+50 train boost flag/value/timer, +52 careMistakes, +54 battles, +56 evoTimer (hours), +66..+72 gym counters, +76..+80 Sukamon backups.
- Bounds (:868-911): happiness -100..100, discipline and tiredness 0..100, energy 0..energyCap, weight 1..99. Discipline and happiness start at 50. Tamer level is 0..10 (`src/main/tamer.c:1309-1338`).
- `subTiredness` is read and cleared but nothing raises it on USA (only :600, :1403, :1408 in `src`), so tiredness does not grow with time. It comes from battles, training, sickness and disliked maps; food only lowers it (`src/main/item.c:2984-2990`).
- `RAISE_DATA` (`0x801225BC`, by type, 0x1C each, `include/dw/partner.h:6-22`): hungerTimes[8], energyCap +08, energyThreshold +09, energyUsage +0A, poopTimer +0C, poopSize +10, favoriteFood +11, sleepCycle +12, favoredRegion +13, trainingType +14, defaultWeight +15, view xyz +16. +0B is padding and +0E has no stock reader, so both are free per species.
- `DIGIMON_DATA` (`0x8012CEB4`, 180 rows of 0x34, `include/dw/params.h:18-32`): name[20], boneCount +14, radius +18, height +1A, type +1C, level +1D, special[3] +1E, dropItem +21, dropChance +22, moves[16] +23, pad +33. `type` is the attribute: 1 Data, 2 Vaccine, 3 Virus, 0xFF none (Botamon 1, Agumon 2, Betamon 3; `FLEE_CHANCES` is indexed by (attribute - 1) * 3, `src/main/btl.c:329`). `level` is 1 Fresh to 5 Ultimate, 0 on unused rows. Specials are 0 Fire, 1 Battle, 2 Air, 3 Earth, 4 Ice, 5 Mech, 6 Filth, 0xFF empty (Garurumon and SnowAgumon have 4 first). Stock rows have holes (Agumon 0, FF, 1). The damage loop skips 0xFF (`src/btl/battle_main.c:1998`), but special[0] is read without a check (`src/btl/battle_main.c:3082,3348`, `src/evl/evl.c:1418`), so it must be a real element. `moves` holds tech ids (`MOVE_DATA[122]`, `src/main/item.c:124`), 0xFF empty, with no holes and at most 16. A finisher (0x3A-0x70) is always the last entry: 92 named rows end with one, and the other 76 have none (the Fresh and In-Training baby moves 113-120, and NPC-only species). `trainingType` 0-3 gives 9-11 per stat and anything else 8 for every stat (`src/trn/trn_reward.c:603-670`); stock uses 0-4. [disc 2026-11-22: every stock row read from the EXE for `docs/CONTENT.md`]
- Stock names repeat and have gaps: NPC rows reuse partner names (Greymon is rows 5, 129 and 178), row 114 (`tAKA`) has an empty name, and so does `MOVE_NAMES` entry 121. The disc has 178 `.MMD` files for 180 species codes: none for `wEAG` (WereGarurumon, 62) or `tAKA` [disc 2026-11-22, `content_check stock-keys`].
- `PARTNER_STATE` (`src/main/partner.c:218-258`): 1 normal, 3 sleep, 4 scold, 15 praise, 5 feed, 6 toilet, 7 wild poop, 8 dying, 9 eat poop, 10 bubble, 11 idle, 12 scripted, 13 evolving, 14 rebirth.

### 8.3 Conditions, sickness and injury

| Bit | Name | Set when | Cleared by | While set |
|---|---|---|---|---|
| 0x01 | sleepy | HOUR inside sleepy..wake; the minute is not tested (:1021-1034) | sleep, or the wake hour passing | 8.4 |
| 0x02 | tired | tiredness >= 80 (:1415) | tiredness below 80 | happiness -2 per 100 ticks |
| 0x04 | hungry | foodLevel <= 0 (:1516) | a meal with enough energy, starvation at 0, sleep | starvation -1 per 10 ticks |
| 0x08 | poopy | poopLevel <= 0 (:1671) | toilet, wild poop, sleep, porta potty | pooping timer -1 per tick |
| 0x10 | unhappy | condition is 0, happiness < 0, every 200 ticks at chance abs(happiness) - discipline % (:1048-1059) | happiness >= 0, a scold, or another condition's bubble (:1596-1600) | happiness +1 per 15 ticks; every base stat -2% per 300 ticks, floor 1 (:1061-1100) |
| 0x20 | injured | after a won fight with damage taken, at chance tiredness - HP% (`src/main/battle_ui.c:209-221`, `:323-326`, `src/btl/battle_main.c:919`) | medicine, eating poop, or 12 h turning into sickness | battle penalty |
| 0x40 | sick | below | medicine, eating poop | happiness -10, discipline -5, tiredness +5 per hour (:1867-1873); battle penalty |

- Battle penalty for 0x60: Off, Def, Speed and Brains -20% for the fight (`src/btl/battle_setup.c:195-201`), MP cost +50% (`src/btl/battle_main.c:2527-2530`). A sick partner also makes every attack in the fight an auto-hit, in both directions (`src/btl/battle_main.c:1935-1937`).
- Routes into sickness: sicknessCounter >= 10 rolled hourly; more than 12000 ticks on a disliked map (:1858-1866); 12 h injured (:1887-1893); item chance (`src/main/item.c:3035-3055`).
- The hourly roll: tries +1, then chance = (tries-10)*5 + (tiredness-50) stored in a u8 (:1844-1847). A negative sum wraps to 161 or more (the lowest is -95, at tries 1 and tiredness 0), so a roll is certain unless the sum lands in 0..99. Becoming sick this way costs happiness -20.
- Sick for 12 h: lives -1 and MAPHEAD 0x4DE, if the tamer is idle, no script runs and lifetime is not 0 (:1907-1914).
- Item 0x0D cures injury always and sickness at 20%; item 0x0E cures both always (`src/main/item.c:2234-2243`, `:2937-2951`). Evolution and rebirth clear the condition word.

### 8.4 Hunger, energy and sleep

- `foodLevel` is minutes until the next meal time. `setFoodTimer` (:664-756) picks the next even hour at level 1, the next multiple of 3 at level 2, the next `hungerTimes` entry at level 3+. At level 3+ it can land far ahead after a long time skip (:699-711, section 12).
- Not hungry: food -1 per 20 ticks, -3 more per hour once tiredness has held 50+ for 50 ticks (:1503-1505, :1541-1544). A won or fled battle costs -15 (:2056) on top of the 8.1 lump.
- At food 0: hungry, starvation 180, so 90 game minutes (:1516-1520). At starvation 0 hunger passes and the timer restarts. It is a care mistake only if energy is below the species' threshold (:1521-1529).
- Energy: -energyUsage per hour; at 0, weight -1 per 200 ticks (:1508-1513, :1531-1536). Energy at or above the threshold sets trigger 0x280 every tick (:1546-1548).
- `handleFood` (`src/main/item.c:2685-2927`) applies the item's energy, tiredness, happiness, weight, boost, sickness chance and lifetime. Favourite food gives energy x1.4 and happiness +2. Every meal lowers poopLevel by 1. Then `partnerHandleFoodFeed`: hungry with energy at or above the threshold, happiness +5, discipline +1 and hunger clears (:1625-1632). Hungry below it, it stays hungry. Not hungry, any food costs happiness -3, discipline -2 (:1647-1653).
- Refusal (:1431-1492): items 0x21-0x25, and 0x73-0x7C except 0x79 and 0x7A, always; evolution items at the wrong level; items below 0x26 when rand(100) < 110 - (discipline + 10..19), which arms the scold flag; favourite food at 20% when not hungry. After a reasoned scold the next item skips the last two tests.
- `SLEEP_PATTERN` (`0x80122CF4`, 8 x 6 bytes, :184-193) is indexed by sleepCycle. Rows 0-5 are 15 h awake and 9 h asleep at different clock positions; rows 6 and 7 are 1 and 3 h asleep for babies. Levels 1 and 2 stay awake 3 and 7 h; `randomLimit(1)` is always 0, so the roll at :633 adds nothing (`src/main/math.c:5-11`).
- Tiredness moves bedtime: tirednessSleepTimer gains tiredness*3/10 per game minute. At 180 it resets at the next 200-tick mark and timeAwakeToday drops by 1, 10 minutes on paper (:923-949). The hour rounds up and the minute is not tested, so the first drop moves bedtime a whole hour and the next five change nothing.
- While sleepy: level 1 -1 happiness and -1 discipline per 200 ticks, level 2 per 300, level 3+ -2 and -4 per hour (:953-970). sicknessCounter and missedSleepHours +1 per hour except in the sleepy hour (:972-977). Still sleepy at wake hour: the schedule resets, care mistake, tamer level -1 at 1% (:980-1019).
- Going to bed: menu option 6 sets state 3 (`src/main/game_menu.c:2178-2186`, `src/main/partner.c:278-366`). The clock stops. At full fade come `sleepRegen`, `handleSleeping`, then the save menu if a card is known. After the fade in, `handleSpecialEvolutions(2)` rolls.
- `sleepRegen` (:1331-1386): factor = hours slept * 100 / default hours, x1.2 with item 0x22 in the bag, x1.2 on a liked map, x0.8 on a disliked one. HP and MP gain factor% of 70..79% of max. Tiredness falls by factor% of 80..99% of itself. Weight falls by defaultWeight/10. Bedtime exactly at wake hour counts 24 h and can wrap HP past i16 with a multiplier (section 12).
- `handleSleeping` (:1158-1240): the clock jumps to wake hour, with a day and age if it wraps. evoTimer gains the full default hours but lifetime pays only hours slept, so a late bedtime is cheap. Hunger clears and the food timer restarts. A poopy partner drops a pile with no care mistake. Sick costs happiness -20, discipline -10, tiredness +10; injured -10, -5, +5.
- Immortal hour: sleep and Continue set `IMMORTAL_HOUR` to the current HOUR (:1210, `src/main/main.c:3878`). While HOUR matches, the death check, the 12 h sickness checks and evolution checks do not run (:1884, :1919, :2100).

### 8.5 Poop and the pile table

- poopLevel starts at `poopTimer`, stock 18, 24, 36 by stage: 3, 4 and 6 game hours (:40-172). It falls by 1 per 200 ticks. USA doubles it after a toilet or wild poop (:1737-1739, :1766-1768); sleep and the porta potty reset it once.
- At 0: poopy, poopingTimer = (discipline+20)*12 ticks (:1671-1675), so discipline buys time to reach a toilet. These ticks need tamer state 0 (:1660).
- Each battle's time advance takes 400 off poopingTimer when poopy, else 2 off poopLevel (`advanceBattleTime`, `src/main/tamer.c:943-946`) [code]. So a partner left at poopLevel 0 goes poopy at the next field tick. Its timer, (discipline+20)*12 ticks, runs out within 1 battle at discipline 0 (240 ticks) and about 4 at discipline 100 (1440). Wild poop then holds the Tamer in state 6 until the partner is close enough (`src/main/partner.c:593-631,607-612,971-994`) [code].
- Toilet: collision cell 120 runs MAPHEAD 0x4E2 only when poopy (`src/main/tamer.c:688-712`), routine 0 sets state 6, and `handleToilet` gives happiness +2, discipline +2 (:1730-1743).
- Timer at 0: state 7, a pile at the partner's tile, care mistake, happiness -10, discipline -5 (:1757-1772), tamer level -1 at 1% (`src/main/partner.c:632`), and the scold flag is armed (:1684). Toilet, wild poop and porta potty, not sleep, take weight by (rand(4) + poopSize)/4 (:1745-1755). Every pile adds 1 to virusBar unless the partner is Sukamon (:1319-1320).

`WORLD_POOP` is at `0x80138504`, 100 x `{u8 map, u8 x, u8 y, i8 size}` (`include/dw/partner.h:24-29`), saved whole at payload +0x24.

- A free slot has size 0. The save default is map, x and y 0xFF (`src/main/main_menu.c:4931-4936`). An eaten pile becomes map 0xFF, size 0 (:1826-1829).
- `createPoopPile` (:1242-1329) steps one tile in the facing direction, moves at random off an occupied tile, and takes the first free slot. The scan stops once it has counted 16 piles of this map before a free slot; then, or with the table full, it overwrites from `CURRENT_POOP_ID`. Size is `poopSize`. Object 0xFA8 draws `\ETCNA\UNTI.TMD` where size is nonzero and map equals `CURRENT_SCREEN`, at tile centre, scale size/10 (:547-560).
- Numemon (0x0B) and Sukamon (0x27) walk to a pile when the tamer comes within 200 units, or 300 for size 11+ (:1697-1726). Eating heals by size, adds weight, and cures injury and sickness at 2, 7 or 20% (:1774-1830).
- **A pile saves its map byte,** so a pile dropped on a new map would store its row on the card. `content_save_remap` (pack screens, 9.5) writes a free slot there instead, as `dw_newmaps.c` did for its fixed rows until Part 8 Phase B (9.3) [run]. In stock every reader is an equality test (:548, :1264, :1280, :1303, :1704).

### 8.6 Discipline and happiness

| Event | Happiness | Discipline | Also | Source |
|---|---|---|---|---|
| Praise | +discipline/10+2 | -5 | | :1142-1143 |
| Scold, no reason | -10 | +2 | clears unhappy | :1130-1135 |
| Scold after a refusal or wild poop | uninitialised, acts as +3 [Vice] | +8 | next item accepted | :1126-1128 |
| Fed while hungry, energy reached | +5 | +1 | | :1627-1628 |
| Food while not hungry | -3 | -2 | | :1652-1653 |
| Toilet | +2 | +2 | | :1732-1733 |
| Wild poop | -10 | -5 | care mistake | :1761-1762 |
| Battle: win, flee, loss | +2, -10, -30 | 0, -6, -20 | section 7.14 | `src/main/tamer.c:850-870` |
| Training | -1 | | at tiredness 70+, -3 and -3 more | `src/trn/trn_reward.c:725-731` |

`handlePostBattleTiredness` (:2040-2057) adds 5 and means to add more for spent MP, but its integer division adds +10 only when current MP is exactly 0. Discipline sets the pooping timer, refusals, the unhappy chance and the partner's brain-fart chance, (70 - discipline)% (`src/btl/battle_main.c:333`). Happiness sets the lifetime drain (8.8) and the year's tamer level roll. A scold at level 3 with discipline 0 and happiness -100 arms `NANIMON_TRIGGER` (:1151-1154).

### 8.7 Liked regions

Section 3.3 has the setup words. On a liked map: happiness +1 and tiredness -2 per 1200 ticks (:1393-1402), sleep recovery x1.2 (:1354-1357). On a disliked map: happiness -1 and tiredness +1, recovery x0.8, sick past 12000 ticks (:1858-1866). The timer clears on warp (:865) and wraps at 28800 (:2084); the status bar icon flickers (:2179-2184). Listing a region on the glade (`build_map` in `tools/gen_newmap.py` writes -1) would let some partners fall sick while a player waits there [inferred].

### 8.8 Lifetime, lives and death

- Lifetime starts at 360 h and resets to 360 on rebirth (:487, :795). An Ultimate reached naturally gains +96 (`src/evl/evl.c:1415-1417`). Some food adds with no upper clamp (`src/main/item.c:2916`); it wraps at 32767 [Horizon]. Heavy chips cost -24 and tamer level -1 at 10% (`src/main/item.c:2284-2312`). Besides the hourly -1: every 4 game hours with happiness < 80, a further -((happiness-80)/-50 + 1), so 1 to 4 (:2092-2097).
- Lives start at 3 and return to 3 on rebirth (`src/main/evolution.c:1078`). A lost battle costs one, and reaching 0 there also zeroes lifetime (`src/main/script_interp.c:1919-1924`). 12 h sick costs one.
- Lifetime 0 with the tamer idle and no script running sets `IS_NATURAL_DEATH` and runs 0x4DE (:1917-1944). All three reach that MAPHEAD section (7.15): lives 0 runs routine 7, MURD then DOOA; lifetime 0 runs routine 3, DOOA natural death; otherwise routine 9, MURD. Only the last has run from row 239 [run]; the other two have not [not run].
- The next map is row 205 (0xCD) if trigger 0xDC or 0xD6 is set or pstat 1 >= 50, else row 218 (0xDA), exit 1 (`src/murd/murd.c:780-786`, `src/dooa/dooa.c:1734-1740`).
- Rebirth (`src/main/evolution.c:1054-1080`, :758-809): baby by egg slot 1, 15, 29 or 43 (`src/dooa/dooa.c:209`), base stats by egg plus `DEATH_STATS` * tamerLevel/100 on a natural death only (:823-834), age 0, evoTimer 0, condition 0, discipline and happiness 50, raisedCount +1.
- The egg [code, run]: the egg box is MAPHEAD script routine 0x1D (`DOO2_openEggBox`, `src/main/script_interp.c:1765`)
  and 29 (`DOO2_tickEggInput`, every frame until it returns 1, `:483`); it draws four icons (`DOO2_renderEggIcons`,
  `EGG_ICONS` 0x80134BA0, CLUT row 492 + i) and Left/Right move `eggSlot` modulo 4. `DOOA_getSequenceState` sets
  `eggSlot = rand() % 4` when the partner has no lives left (`src/dooa/dooa.c:1760-1765`); it is also called as a
  frame query with `isInitialized` non-zero (about 180 calls a rebirth). The hatch reads
  `REINCARNATE_BABY_TYPE[eggSlot]` (main executable data 0x80134BAC) at `loadVLALL`, `loadMMDAsync` and
  `reincarnatePartner` (`:1073-1103`). Measured, from a savestate on the field with the lifetime written 0: a natural
  death opened the box, then `DOOA_getSequenceState`, then `loadVLALL`, then `initializeReincarnatedPartner`; Right
  twice and X hatched Poyomon (29) with 100/140/12/6/6/8 (tamer level 0: no inheritance). With lives and lifetime 0:
  no box; `DOOA_getSequenceState`, `loadVLALL`, `initializeReincarnatedPartner`, and a stock baby (Punimon that run).
  After the rebirth the partner is named (the new-game state machine's naming, routine 32) before control returns
  [run 2026-12-01, `tools/verify_eggs.py stock`, port 18150]. The naming opens with a map-script choice (a
  `SCRIPT_OP_SET_SELECTION`, cursor `DIALOGUE_SELECTION.current`, not `SCRIPT_TEXTBOX_MODE` 2): "I want a new name" or
  "I'll keep his name", the old name kept by default; a new name ends with "Is <name> okay?" and a second choice, "I
  want another name" or "Okay" [run 2026-12-01, `tools/verify_eggs.py save`]. The rebirth runs in partner
  state 14 on both routes (`partnerTickDying2`, entered by the script's `callDigimonRoutine(4)`, `partner.c:1162-1164`),
  whose end sets `remainingLifetime` to 360 with evoTimer, sickness and injury timers 0 (`src/main/partner.c:811`), after
  `initializeReincarnatedPartner`. `partnerTickDying`'s own 360 (`:674`, state 8, both routes) is written at the
  dissolve's end, before the box (`src/dooa/dooa.c:356-360, 573`). Measured: a lifetime written at `initializeReincarnatedPartner` read
  360 back on the field [run 2026-12-01, port 18280].
- **The egg's looks** [disc, both images; read with `ETCDAT\TAMA.TIM` and `TAMA.TMD` through ISO9660]. TAMA.TIM is one
  4-bit picture, 256 x 80 px at VRAM (576, 256), CLUT 16 x 16 at (128, 488), loaded in the dissolve (`dooa.c:536-545`)
  and nowhere written again before the hatch (every `LoadImage` in DOO2 and DOOA writes x 0, 32 or 48-79). Its u 0-95,
  v 0-79 is the egg models' art, shared by all four shapes; TAMA.TMD's objects shape * 6 + i use CLUT row 488 + shape
  (CBA 0x7A08 + 0x40 * shape, TSB 0x19), so a stock egg's colours are its palette. Each shape samples its own part: shape
  0 v 48-79, shape 1 v 0-63, shape 2 u 64-87, shape 3 u 32-87. The box icons are four 32 x 32 pictures at u 96-223, v
  0-31 (`EGG_ICONS`), drawn with CLUT rows 492 + i, tpage 0x39 (`DOO2_renderEggIcons`, `src/doo2/doo2.c:333-351`).
  1.5 keeps the stock TAMA.TMD and grows TAMA.TIM to 256 x 144 px with 32-colour CLUT rows: textures 4-7 are the second
  16 colours of rows 0-3 over the same art, and its egg box (its overlay's icon loop, 0x80087DFC-0x80087F90) draws a
  28 x 32 sprite: texture t < 4 the stock icon (u 98, 162, 194: stock's cells less 2 px a side), t >= 4 (i = t - 4)
  u 28 (i mod 9), v 80 (112 past 8), CLUT (144, 488 + i), the sprite's r, g, b the entry's tint (all eight 0x80) [code,
  read]. A pack egg's texture and icon written into VRAM drew as written [run 2026-12-01, `tools/verify_eggs.py looks`
  and `box`, port 18530].
- Out of lives: `lostAllLives` (`src/main/script_common.c:2456-2534`) forgets ((10-tamerLevel)*2*learned)/100 moves, rounded, at random among ids below 0x3A. `unlearnMove`'s u16 mask clears bits 16-31 of that learned-move word on every call, so one call can wipe several moves (`src/main/utils2.c:519-540`, section 12).

### 8.9 Evolution

`tickConditions` tests every moved clock tick with `PARTNER_STATE` 1, tamer state 0, no daytime fade and no immortal hour (:2098-2126). Thresholds are evoTimer, not age (:2111-2122):

| Level | evoTimer | Rule | Source |
|---|---|---|---|
| 1 | >= 6 | fixed next form, no score | `src/main/evolution.c:674-688` |
| 2 | >= 24 | best score of 3 or more | `src/main/evolution.c:690-722` |
| 3 | >= 72 | score 3+, then highest mean of the requested stats; none by evoTimer 96 means Numemon (11) | `src/main/evolution.c:724-787` |
| 4 | >= 144 | same, no fallback | `src/main/evolution.c:789-849` |

- Fresh (`getFreshEvolutionTarget`, 0x800E2544) knows only 1, 15, 29 and 43; any other species gets the caller's `$v0`, never set in the body. At `tickConditions`' call that register held 1 in the one run measured (likely the level just compared [inferred]): a level-1 species outside the four, at evoTimer 6, had `EVOLUTION_TARGET` set to 1 (Botamon) [run 2026-11-26, `tools/verify_dw15.py fresh` port 12800, a pack Fresh before Part 3 Task 8]. 1.5's version opens with `j 0x801F9940`, which takes the first `to[]` entry of the species' path row that is not -1 and falls back to the stock chain when there is none [code, `docs/investigations/2026-11-22-dw15-digimon-import.md`; the scan of the row, up to 7 i16 at +10 of the stride-0x18 path row, was read again for Part 3's pre-flight]. The port's chooser does the same for every species but the stock four (`docs/INTERNALS.md` 3.6), giving -1 rather than `$v0` when there is no candidate. With the 1.5 converter's pack the rule holds end to end: a converted 1.5 Fresh evolved at evoTimer 6 into the first entry of its 1.5 path, a converted In-Training bound at that moment, and the scene played to its end [run 2026-11-26, `tools/verify_dw15.py evolve_15` port 13110].
- An Ultimate has no branch. Candidates are `EVOLUTION_PATHS[current-1].to`, 6 slots, -1 empty. `calculateRequirementScore` (`src/main/evolution.c:928-1036`) scores `EVOLUTION_REQS[target]` out of 4: care mistakes (a maximum if flag 0x10, else a minimum); weight within +-5; stats; one bonus from previous form, discipline, happiness, battles (a maximum if flag 0x01) or techs.
- Stats: a level 3 (Rookie) target treats its six stat fields as flags, and the partner's highest stat (HP and MP /10, last tie wins) must have a 1. Other targets need all six at or above the value.
- A raised candidate against an unraised current best drops to 0, and an unraised one against a raised best gets +1. At Rookie and Champion the mean then decides, so a raised best with the higher mean stays. The running total also leaks between candidates (`src/main/evolution.c:773-778`, section 12), so slot order can matter.
- Special mode 2 rolls after sleep (`src/main/partner.c:359`). 30%: from 0x15 or 0x0A with discipline 100, happiness 100, tiredness 0 to 7; from 0x19 with battles >= 50, discipline 100 to 58; from 0x26 with Def >= 500, discipline 100 to 47. 50%: from 0x02, 0x10, 0x1E or 0x2C on screen 1 to 32 (`src/main/evolution.c:883-902`).
- Special mode 3 rolls after praise or scold (`src/main/partner.c:417`) and at Champion evoTimer 360 (:2123). 30%: from 0x18 or 0x23 at evoTimer exactly 200 to 49. Certain: `NANIMON_TRIGGER` to 53. 50%: any level 4 at evoTimer >= 240 to 28 (`src/main/evolution.c:903-916`).
- Sukamon: virusBar >= 16 sets the target to 0x27, stores the old type in pstat 5 and backs up the stats (:2127-2145). Routine 2 returns to pstat 5's type (`src/main/partner.c:1153-1157`). Any evolution out of Sukamon ignores the gains table (`src/evl/evl.c:1357-1360`, `:1509-1514`, section 12).
- Applying (`src/evl/evl.c:1332-1493`): per stat, if stat >= gain then +gain/10, else (gain+stat)/2; caps 9999 and 999. Targets 0x0B, 0x27, 0x35, 6 or level below 3 scale by gains.brains/10 instead. With no script running, a Champion target gives tamer level +1 at 20%, an Ultimate at 100%. Weight goes to default, care mistakes and battles to 0, evoTimer to 0 if the level changed. The new form learns the lowest-power move of its first special, and slot 3 takes its last finisher.
- Mean ties keep the earlier slot (`bestScore < statTotal`): with Agumon shaped for Greymon, Centarumon also qualified at the same mean 100 and Greymon, slot 0, was chosen [run, `tools/verify_evoguide.py`]. A qualifier whose six stat fields are all -1 would divide by a zero count; the choosers emit a bare `div` with no `break` (`0x800E2E68`, `0x800E31BC`), so the R3000 leaves -1 as its mean [inferred; no stock row is like that]. `hasDigimonRaised` is `isTriggerSet((type + 0x200) & 0xFFFF)`, which returns exactly 0 or 1 (`sltu`, `0x80106468`), so the raised rule's `== 1` tests are sound [code]. `setDigimonRaised` sets its flag only for a type below 63: `sltiu at, a0, 63` (0x800FF7FC), then `beq at, zero` past the set (0x800FF800), so the stock game marks no species of 63 or more raised, whatever type an evolution reaches [code].
- Evolution items set `HAS_USED_EVOITEM` (`0x80134E52`, `src/main/item.c:2211`), and only boot clears it (:427). While set, natural evolutions skip gains, tamer levels and the +96 (`src/evl/evl.c:1362`, `:1415`, `:1497`). A stock item below 0x7D must target exactly level+1 or it returns without evolving (`src/main/item.c:2205-2208`). `tools/dwtest.py item` runs only items 0x7D-0x7F end to end, with the port's roster mod unblocking them and clearing the flag (`docs/INTERNALS.md`, "`HAS_USED_EVOITEM` had to be fixed too") [run].
- **A bought evolution gets the full natural gains** (the Black Market's service, `content/content_services.cpp`, `dw_market.c` until Part 8 Phase B; `docs/INTERNALS.md` 3.5). Started the way `tickConditions` starts one, from its entry once the talk script is over (`HAS_USED_EVOITEM` cleared, `EVOLUTION_TARGET` written, `tamerSetState(6)`, `partnerSetState(13)`), `EVL_applyEvolution` takes its normal branch: stock Agumon (HP, MP, Off, Def, Speed, Brains 800, 600, 80, 60, 70, 70) bought Greymon (gains 2000, 1500, 200 x4) and came out 1400, 1050, 140, 130, 135, 135, exactly the formula; that Greymon bought MetalGreymon (gains 5000, 5000, 500 x4) and came out 3200, 3025, 320, 315, 317, 317, with Tamer level 0 to 1 and lifetime 360 to 456 h (+96). The evolution starts in the same frame the script ends, so the natural branch never gets a turn: a Greymon at evoTimer 150 that qualified for nothing bought MetalGreymon with no other pick in between. With `HAS_USED_EVOITEM` set as an item leaves it and Evolution Item Fix off, the purchase still got its gains and so did the next evolution [run 2026-11-21: `verify_market.py spike`, `ultimate_tamer_level`, `aged_champion`, `evofix_off`, `largest_targets`, on stock, stock with the Expanded Roster (its gains table in the arena) and 1.5 (gains at 0x8008BA20; its Veemon, 700, 700, 70, 80, 60, 70, came out of Greymon 1350, 1100, 135, 140, 130, 135), every stat equal to the formula; on 1.5 the fix is its own write and cannot be turned off]. `SOME_SCRIPT_SYNC_BIT` read 1 at every start, so the scene's end gave control back. Moved into dw.content, the same purchases gave the same stats [run 2026-12-05: `verify_market.py spike` on stock, port 8609; `market`, every case, port 8605].
- **MetalEtemon's service** (the Black Market's back room, row 251, once trigger 631 is set; `service_talk` in
  `tools/gen_market.py`, `content/content_services.cpp`, `docs/INTERNALS.md` 3.5). Talking to him sells the partner one evolution to
  any species of the next level the setup can run as a partner. Since Part 9 Phase C his talk is a menu and this is its `Evolve` row (5.6).
  - **Prices**, flat per stage (`PRICES`; items by id, their names shown through `09` from the disc):

    | Stage | Bits | Items |
    |---|---|---|
    | Fresh to In-Training | 2,000 | none |
    | In-Training to Rookie | 10,000 | 3 sm.recovery (item 0) |
    | Rookie to Champion | 50,000 | 5 med.recovery (1), 3 MP Floppy (4) |
    | Champion to Ultimate | 250,000 | one of each stat chip (23-28) |

    1.5 names all nine price items as stock does (asserted on the 1.5 image by `gen_newmap_dw15.py --package market`, which is retired).

  - **Refusals**, each a line and no box: an Ultimate ("Thats top shelf already."), a Sukamon ("Not touching that.
    No."), and a stage with nothing to sell ("Nothing for ya. Scram.": every level 1-4 has species to sell on every setup, so only a 1.5 partner past id 0xFF,
    Glimhigh (300), gets it, its id past a byte). The same line refuses, unpaid,
    a pick that is no longer one the partner may buy when Do it is pressed (request 4). A talk started while a paid
    evolution still waits to start (pstat 92 = 3) says "Patience. Already on it." and ends.
  - **The picker**: 3 names and More a box, under no speaker (4.5); a short last page shows 2 or 1 names and More, and
    More on the last page shows page 1. Then a box naming the pick, Do it or Walk away. Triangle at any box, No way
    and Walk away take nothing. Do it checks the bits, then each item, and on the first shortfall names it ("Bits
    short. No credit." or "Youre short on" and the item) and takes nothing; else it takes them all and the evolution
    plays once the talk ends, with the full natural gains (above).
  - **What he sells**, in id order: the species of that level below the setup's partner-table bound and not on the
    deny list (no gains row, an anim its model lacks, or a move on none of its EFE lists; `gen_market.py
    --print-lists`). With the Expanded Roster off that is types 1-62 plus Gigadramon (64) and MetalEtemon (65);
    Panjyamon (63) is a Champion in `DIGIMON_DATA`, not an Ultimate, and is sold only with the roster on, because with
    it off its `EVOLUTION_PATHS` row is read one past the table's 62 rows (targets 25, 85, -128, 105, -62): aged to
    evoTimer 150 with the first one's requirements met, it evolved sideways into Vegiemon (25), a Champion. Gigadramon
    and MetalEtemon, started as natural evolution starts one with the roster off, fought, saved and continued as
    themselves [run 2026-11-21: `verify_market.py item_ultimates`, ports 7632, 7633, 7634]. Joke forms (Numemon 11, Sukamon 39,
    Nanimon 53, Vademon 28) are sold. **On 1.5** the bound is every id a byte pick can hold below the pages' 0xFF end
    mark, so 1.5's own lines at 180-222 and 240 are sold too (Glimmon, Guilmon, ExVeemon, Renamon, Wormmon, Gatomon,
    Angewomon and the rest); left out are Glimhigh (300), as its id needs two bytes, and the three Angewomon copies
    217-219 (below). The deny list is 1.5's own
    (`partner_lists15`): the same tests on 1.5's data (its MMDs, its own lines' read through 1.5's file table, and its
    EFE lists with 1.5's types), a gains row in 1.5's table (ids 1-65 and its own lines; with roster-15 also the roster's
    51), and a raised flag that is no trigger of 1.5's scripts. What 1.5's own natural evolution reaches counts as
    runnable as 1.5 ships it: Veemon (114) has no gains row of its own, but 1.5's DemiVeemon evolves into it, and
    ExVeemon's finisher (move 92) is on no EFE list of its type. 1.5's `setDigimonRaised` sets 0x262 + species for
    63-179 (INTERNALS 4.4), and 0x2A1-0x2A3 are treasure chests in 1.5's scripts, so plain 1.5 does not sell Panjyamon,
    Gigadramon or MetalEtemon; with roster-15 (0x296 + species) it does. For 180 and up it returns at once and writes no
    flag (both its own code and roster-15's rewrite), so 1.5's own lines touch no trigger. Not sold either: the three
    Angewomon copies 217-219, which fail the EFE test and which nothing evolves into. A partner of 1.5's own buys from
    these lists up to id 0xFF (pstat 5, Sukamon's backup, is a byte), so only a Glimhigh gets "Nothing for ya". 1.5's
    `EVL_applyEvolution` jumps to 0x801F9B00 for the gains index, which reads row 3 (Agumon's) for every target 66-179
    (Veemon included) and a species' own row from 180 up, so with roster-15 a roster species gets Agumon's gains, bought
    or not: started from the harness as natural evolution starts one, 113 to 110 to 70 came out exactly as row 3's
    formula, the same as the purchase [run 2026-11-21: port 7741 (scratch), `market --dw15 --roster` 7722 and 7740].

    | Stage | Roster off: species, pages | Roster on: species, pages |
    |---|---|---|
    | Fresh to In-Training | 4, 2 (3 + 1) | 4, 2 (3 + 1) |
    | In-Training to Rookie | 9, 3 | 30, 10 |
    | Rookie to Champion | 29, 10 (last 2) | 53, 18 (last 2) |
    | Champion to Ultimate | 17, 6 (last 2) | 22, 8 (last 1) |

    On 1.5, Fresh to Ultimate: 10, 11, 24, 41 and 17 species per level (4, 4, 8, 14 and 6 pages); with roster-15 10,
    11, 45, 65 and 23 (4, 4, 15, 22 and 8 pages).

  - **Sukamon's backup**: a bought Sukamon gets the virus-bar path's backups (pstat 5 the species it was bought from,
    `sukaBackup*` its stats, virusBar 0). Poisoned first (pstat 5 = 13, backups 4321 ..., virusBar 15), Agumon (800,
    600, 80, 60, 70, 70) bought Sukamon and the backups read Agumon and those stats, the bar 0; cured as `partner.c:1154`
    does (target pstat 5, partner state 13) it came back as Agumon with exactly 800, 600, 80, 60, 70, 70: the way in
    halves the stats (gains[39].brains is 5) and `EVL_scaleBaseStats`' Sukamon branch gives backup + (stat - backup / 2)
    / 2, which is the backup.
  [run 2026-11-21: `verify_market.py market`, stock port 7613; `--roster` port 7620: each stage bought at the exact
  price (the purse and bag dropped by exactly it, the gains equal the formula, the Ultimate gave Tamer level +1 and
  +96 h), every page read and equal to the generator's list, every natural target at that level (from the live
  `EVOLUTION_PATHS`) in it; bits one short and an item one short refused, nothing taken; Triangle at the yes/no box,
  on page 2 and at the confirm box, No way and Walk away took nothing; the refusals; the backup; a poked pick the
  partner may not buy (a Fresh, request 3) dropped by the hook (port 7651); the stages again with exactly the price
  items in the bag, every stack emptied, and each short last page's box showing only its names and More (7660). On 1.5
  (`market-15`) every case again, each list equal to 1.5's (`market --dw15` 7711 and 7719; with roster-15 7740), the
  Sukamon backup with 1.5's Veemon; a pick poked at the confirm box refused unpaid and a pending paid request left
  alone on stock (7720), roster (7721) and 1.5.]
  - **Both renderers, Smooth 60 FPS and 1.5's own names.** A purchase through his talk (`spike`: the card's Rookie buys
    the first Champion, the stats exactly the formula) passes on both renderers the launcher offers, Software and
    OpenGL (`game.toml` sets no `offer_vulkan`, so the launcher lists no Vulkan), and with Smooth 60 FPS on, which forces
    OpenGL and blends in a presenting hidden window (8,487 passes counted) [run 2026-11-22: `verify_market.py spike
    --renderer software` 7801, `spike` 7802, `spike --smooth60` 7803; the backend read from the runtime's log]. On 1.5
    the picker's `07` code names 1.5's own species from 1.5's `DIGIMON_DATA`: every page of every level read back with
    each name non-empty (Glimkoro 181, DemiVeemon 191, Guilmon 184, Renamon 197 and 240, ExVeemon 182, Gatomon 215,
    Quetzalmon 220, Angewomon 216, Gigimon 222 and the rest), and ExVeemon's row, from a Veemon, read back as exactly its
    name with the page drawn right (`market_own_line_page_182.png`: Nanimon, Ninjamon, ExVeemon, More) [run 2026-11-22:
    `market --dw15` 7870, `--dw15 --roster` 7837]. 1.5 names two species Renamon, 197 (model RENA) and 240 (RNPC), so
    its Rookie pages show that name twice.
  [run 2026-11-22, the full sweep: `walk`, `walk --wide`, `saves`, `off`, `fights`, `boss` and `market` on stock
  (7810-7816), `--roster` (7817-7823), `--dw15` (7824-7829; `market` 7870) and `--dw15 --roster` (7831-7837), and
  `item_ultimates --species 64` (7838, Continue 7839), all PASS.]

### 8.10 Training

Read: `src/trn/trn_reward.c`, `src/trn/trn_slots.c`. Unread: each stat's minigame, tech learning in training, all of `src/trn2/`, and how upgrades unlock.

- A gain is base * v / 10 * payout / 10 (`src/trn/trn_reward.c:169-182`); HP training's bases are 80 HP and 2 Off, and its payout is 10 unless pstat 0xF6 is 1, which runs the slots (`src/trn/trn_hp.c:68`, `:127-130`). `TRN_calculateTrainingMultiplier` (`src/trn/trn_reward.c:594-719`) gives a neutral v of 10: trainingType gives 8..11 per stat; level x0.9 for 1-2, x1.0, x1.1, x1.2 for 5; x1.2 for the gym upgrade (trigger 0xDB for HP, Def, Speed; 0xFB for MP, Off, Brains); x1.2 for a counter of 10+, both only with flag 0 (`src/trn/trn_off.c:234` passes 6, `src/trn/trn_speed.c:110` its instance id); x1.1 with item 0x21. At tiredness 100 gains are 1.
- Boost: a set bit in trainBoostFlag replaces /10 with * value / 100 for that stat. Bits: 1 Off, 2 Def, 4 Speed, 8 Brains, 0x10 HP, 0x20 MP. The timer is duration * 1200 ticks and only clears the flag (`src/main/item.c:3025-3033`, :2087-2091).
- Gym counters rise only while the partner is level 1 or 2 (`src/trn/trn_hp.c:69-71`). Brains training asks for mode 1, the MP row (`src/trn/trn_reward.c:510`), so `upgradeBrainCounter` never reaches the multiplier in TRN.
- Slots (`src/trn/trn_slots.c:180-200`): no match 5, triple 20, triple of the trained stat 40, triple 7 100. With assist 0 (half the rolls) the third reel is pushed off a would-be triple, so a triple is impossible; assist 1 pushes off 7-7-7; only assist 2, one roll in ten, can land it (`src/trn/trn_slots.c:333-343`, `:361-362`).

## 9. Saves

### 9.1 Card file and payload

`BASLUS-01032DMR*` with the last character replaced by the slot's hex digit, one block, 0x2000 bytes (`src/main/main_menu.c:1481`, `:3750`). `SAVE_FILE` is at `0x8013192C`: a 0x200 header ('SC', icon flag 0x13, block 1, title[64], reserved 12, PocketStation 16, icon CLUT, 3 icon frames), then `saves[0]` at `0x80131B2C` and `saves[1]`, 0xF00 each (`src/main/main_menu.c:140-150`). Payload offsets are computed from the struct (`src/main/main_menu.c:88-138`); they agree with Horizon's table and dw.content's save remap (`content/content_saves.cpp`).

| Offset | Field | Offset | Field |
|---|---|---|---|
| +000 | mainState: 0 never saved, 1 field, 2 after the ending | +290 | scriptState, 0x17C |
| +004, +014 | tamer, partner position (VECTOR) | +40C | inventory, 0x5B |
| +024 | worldPoop[100], 0x190 | +467, +47B | tamer name, partner name, 20 each |
| +1B4, +1B8 | money, partner type | +48F..+491 | lives, tamer level, raised count |
| +1BC | learned moves (2 u32) and 2 more u32, 16 | +492 | npcMaps[8] |
| +1CC, +1CE | current frame, last handled frame | +49A..+49D | screen, previous screen, exit, previous exit |
| +1D0..+1DC | year, day, hour, minute, playtime | +49E, +4BC | tamer waypoints X[30], Y[30] |
| +1E0 | PartnerPara, 0x84 | +4DA..+4E0 | previous tile, waypoint state, start tile, active |
| +264 | merit and 5 battle counters | +4FC | checksum |
| +270 | Stats, 0x20 | +500 | RegisteredDigimon[40], 0x40 each |

- **Checksum:** `createSavegameChecksum` (`0x80112D34`, `src/main/main_menu.c:5004-5014`) is the unsigned byte sum of payload bytes 0..0x4E3 plus 0xA00 bytes from +0x500. Bytes +0x4E4..+0x4FB and the checksum itself are not covered. On load, copy 0 is tried, then copy 1, then error 2 (`src/main/main_menu.c:3751-3776`). Offline card edits must re-sum both copies.
- **Spare bytes:** `unknown4E1` (+4E1..+4FB, 27 bytes; +4E4 on lies outside the checksum) has no reader or writer in the stock code: `writeSavegame` does not write it, `loadSavegame` does not read it, and no other function names it (`src/main/main_menu.c:135`, `:5016-5134`). A stock save therefore carries it over from the card it was loaded from, since the save copies the whole payload (`saves[1] = saves[0]`) [code]; a stock load and re-save left the port's roster block there byte for byte [run, `tools/verify_roster_saves.py off`]. `dw_roster_saves.c` keeps the true roster partner there (9.4).
- **Partner fields that name a species:** `partnerType` (+1B8); `Stats.base.moves` (+27C), whose slots index the species' own `DIGIMON_DATA.moves` (`0x2E + i`, `src/evl/evl.c:1450-1476`), so they mean another move under another type; pstat 5 (+3EE) while the partner is Sukamon (8.9); pstat 4 (+3ED), the species a tournament entry was made with (`src/main/script_interp.c:1811`); and a Battle Mode registration's `digimonId` (+500 + 0x40 × n + 0x1C, `registerBattleData`, `src/main/main_menu.c:5230-5245`) with its three move slots (+0x1D). No other saved byte names a species: `PartnerPara` has none (`include/dw/params.h:34-100`), the scriptState pstats 103 and 200 that `STORE_DIGIMON_TYPE` also writes are past the saved 0-34, and the pending `EVOLUTION_TARGET` (`0x80134E50`) is neither in `SavegamePayload` nor written by `writeSavegame` (`src/main/main_menu.c:88-138`, `:5071-5134`), so a pending evolution is not saved [code]. The partner's name is the player's (`src/shop/script_menu.c:1223`), not the species', and evolution never rewrites it [run 2026-11-22, `tools/verify_content.py overrides`: Agumon to Betamon to Agumon with Agumon's `DIGIMON_DATA` name changed, and `PartnerEntity.name` still held the card's full-width name]. So the 14-byte copies of it (`registerBattleData`, `src/main/main_menu.c:5243`, :5312) never see a species name.
- **Pstats:** `scriptState` covers smth[212], cards[33], triggers[100] and pstats 0-34 only (`include/dw/script.h:158-164`). Pstats 35-255 and the script stack are never saved, but Continue does not clear them either: `initializeScripts` does, once at boot (`src/main/script_interp.c:2205-2208`). After the ending a Continue keeps the old RAM values, so session state in 35+ must tolerate stale values.

### 9.2 Writing and Continue

| Menu | Reached from | Payload source (`src/main/main_menu.c`) | Return address at the checksum |
|---|---|---|---|
| 0x11 | new file | `initializeDefaultSavegame`, no `writeSavegame` (`:3580-3632`) | not filtered |
| 0x2B | sleep (`src/main/partner.c:328-338`) | `writeSavegame` (`:3971-3996`) | `0x801114A4` |
| 0x41 | `openSaveMachine` (routine 0x30), the ending's `gameClearSave` | `writeSavegame` (`:4330-4355`) | `0x80112060` |

- The order is `writeSavegame(&saves[0])`, title, checksum, copy to `saves[1]`, `MemCardWriteFile` of the whole 0x2000. `writeSavegame` (`src/main/main_menu.c:5071-5134`) first calls `recalculatePPandArena`, which rebuilds pstat 1 from recruit flags of types 3..0x3A and clears triggers 0x25-0x27 when pstat 3 is out of range (`src/main/main.c:3902-3930`). It stores pstat 0 as 0 if a script had it at 3. The save machine refuses a partner below level 3 (`src/main/main_menu.c:5279-5281`).
- The checksum compare loads the stored sum into a register before calling `createSavegameChecksum` (Continue, `0x80110D8C`: `lw s0, saves[0].checksum`), so an entry hook on the sum cannot rewrite a payload being loaded; `loadSavegame` (`0x80112D84`) runs only after the compare passed, with `a0` the payload [code, generated C].
- Continue (`src/main/main.c:3459-3473`): `initializeMap` sets exit 9 (`src/main/map.c:3936-3937`), `runMapHeadScript(screen)` loads the map, then `initializeLoadedMap` (`src/main/main.c:3791-3899`) overwrites positions and care state from the save and sets the immortal hour. The exit only selects spawn slot 9 until then, and no script condition tests `CURRENT_EXIT`: the one script read is START_BATTLE's flee branch, which copies it to `PREVIOUS_EXIT` (`src/main/script_interp.c:1935`).
- Title menu (`runMainMenu`, `src/main/main.c:3685-3722`): `CURRENT_MENU` (`0x8013504C`) reads 0 from boot, before the menu exists; `runMainMenu` sets it to -1, and `drawMainMenuStrings` sets it to the menu shown and zeroes `MAIN_MENU_TICKS` (`0x80135048`), which `tickMainMenu` counts up every tick (`src/main/main_menu.c:2303-2304`, `:3346`). "Menu 0 is up" is `CURRENT_MENU` 0 with `MAIN_MENU_TICKS` rising. The cursor is `MENU_HIGHLIGHTS[0].pos` (`0x801316B8`, i8: 0 New Game, 1 Continue). Continue does nothing while `CONNECTED_CARDS` (`0x80135030`) is 0 (`src/main/main_menu.c:3363-3367`). [run 2026-11-14].
- `npcMaps` is written and loaded but never applied (`src/main/main_menu.c:5042`, `:5105`), so a beaten boss returns through MAPHEAD's `SET_DIGIMON` [inferred]. An NPC touching the tamer at load is removed, or for some species the tamer moves to the saved exit's spawn (`src/main/main.c:3821-3857`).

### 9.3 What `dw_newmaps.c` rewrote (retired in Part 8 Phase B)

Since Part 8 Phase B no save is remapped this way: the Black Market, its last entries, became the map folder `dw.market`, `dw_newmaps.c` was deleted, and a save on any pack screen takes the pack-screen path (9.5). What it did: an entry hook on `createSavegameChecksum`, filtered to the two return addresses above, ran after `writeSavegame` and before the sum and the copy, so only the buffer changed and play went on where it was.

`k_maps[]` held one entry per map package: plugin id, first and last row, host row, the host's warp slot, and the stock exit a card names instead. Each package registers its own thin entry callback (one hook per address per plugin id), and every callback runs the same `remap` on its entry. "Screen is 239" below reads as screen in the entry's row range (the glade had the first entry, row 239, until it became a map folder; its
saves now take the pack-screen path below; the Abandoned Factory's entry, 240-243 with host row 78 (GIAS09), warp slot 1 and stock exit 0, went the same way when the factory became the map folder `dw.factory` in Part 8 Phase B, and its screens' `[save]` names GIAS09 exit 0 at the gate's spawn, 9.5). The Black Market had three entries under one callback, which ran `remap` on each (it acted only on its own rows): 244-246 and 250 with host row 42 (GCAN07), slot 2, stock exit 0, and 251 with host row 217 (ROOM07), slot 1, stock exit 0; each market screen's slot 1 named its own host, so a card saved in the back room resumed in the Secret Item Shop. As a folder each screen's `[save]` names the same host and exit at the same spawn, so `saves` named GCAN07 or ROOM07 exit 0 and no pool row on every card, and `off` continued the card saved inside on the stock game [run 2026-12-06: `verify_market.py saves`, `off`, ports 8613, 8614; with the factory on too, 8615, 8616]. A card the DLL package wrote in the back room (ROOM07 exit 0 at the door's spawn, trigger 631 set) continues there with the folder, and the tamer walks through the door into BMBR1 [run 2026-12-06: `verify_market.py old_card`, port 8627]. A card saved on BMHD2 after its fight continues there, where the tamer stood (9.5) [run 2026-12-06: `verify_market.py item_ultimates`, port 8623]. Every factory screen's warp slot 1 holds the gate's return spawn plus the host row and stock exit [run 2026-11-12: `verify_factory.py saves` saved on AFAC1..AFAC4 and next door, and every card named map 78, exit 0, the return spawn and no row 240-243; `off` continued the card saved inside on the stock game and it walked]. A card the DLL package wrote inside (GIAS09 exit 0 at the gate's spawn, the partner 200 off by facing, AFAC2's guardian beaten) continues there with the folder and plays on: AFAC2's guardian stays away [run 2026-12-05: `verify_factory.py old_card`, port 8556]. With the folder, `saves` again named map 78, exit 0, the gate's spawn and no pool row on every card, and `off` continued the inside card on the stock game [run 2026-12-05: `verify_factory.py saves`, `off`, ports 8554, 8568]. A card saved on AFAC2 at (-1250, -350), off its spawn, continued with the factory on back on AFAC2 at that spot, the screen bound to a pool row again (the content record, 9.5) [run 2026-12-05: `verify_factory.py saves`, port 8571].

- Screen is 239: +49A and +49C become the host row and stock exit, read from slot 1 of the screen's own warp table. +04..+0C become that spawn, +14..+1C the partner 200 units off by rotation, as a warp places it. +4DA..+4E0 become that spawn's tiles, with waypoint count and active 0.
- Previous screen is 239: +49B and +49D become the current screen and exit. Host row with exit 4, as screen or previous screen: that exit byte becomes stock exit 0.
- It also frees any `worldPoop` slot that names the row (8.5). The pile stays in play and is gone after Continue. Not rewritten: `npcMaps` (no reader), waypoint arrays (count 0), title. `verify_factory.py saves` and `verify_market.py saves` proved it for their rows [run].

### 9.4 What `dw_roster_saves.c` rewrites

With the port's Expanded Roster on (or roster-15 on 1.5), every field the stock game reads as a species and that names a roster species (63-114; 63-113 on 1.5) goes to the card as a stock stand-in of the same level (`docs/INTERNALS.md` 4.1 "Memory cards"): +1B8 and +27C (the equipped moves, translated by move id into the stand-in's list), +3EE pstat 5 whatever the partner, +3ED pstat 4 when it is the partner's type, and a Battle Mode registration of a roster species as its stand-in (114 as 115 on the stock game; on 1.5, 114 is Veemon and stays), its three move slots translated like the partner's, the true id and slots in the record's unused tail (`unk20`, +0x20 `RV`, id, slots, a hash of the record's first 0x20 bytes; 15.6). The true values go into the spare bytes (9.1: +4E1 `RS` 2, +4E4 hash, +4E8 type, +4E9 moves, +4ED pstat 5, +4EE pstat 4, +4EF flags, +4F0 the 40-bit mask of 114 registrations) with an FNV-1a hash of the payload as written, leaving out the spare bytes, the checksum and the fields the save remap rewrites (9.3, 9.5); a new rewrite at that call must stay inside those ranges or change the hash. At `loadSavegame` with the roster on, the true values come back in both copies only if the hash still matches; registrations come back in `SAVE_FILE` right after the write (`MemCardSync` exit), at `loadSavegame`, and in Versus mode's buffer (`countRegisteredDigimon` entry), each record on its own hash, so a card saved again without the roster keeps its untouched registrations. The card title is built from `partnerType` before the checksum call, so it still names the roster species (display only).

- Without it [run 2026-11-15, `tools/verify_roster_saves.py save`/`off` on a build without the plugin]: a card holding type 114 Continued on the stock game with no partner drawn, an empty name and a `RAISE_DATA` row read from past the table; about 20 s in the partner went into wild poop (`PARTNER_STATE` 7) with the tamer in state 6 and stayed there. A card holding 68 played for a minute on rows read from past the stock tables.
- Sukamon's cure reads pstat 5 whatever happened since it was written [run, same tool]: a Gotsumon cured of the virus and later evolved into PlatinumSukamon kept pstat 5 = 68; saved with a Sukamon stand-in and no pstat 5 remap, the stock cure evolved into type 8984 (its gains row read past the table) and never gave control back. On plain 1.5, a cure into a roster-15 type set trigger 0x262 + type, a treasure chest (0x2A6 for Gotsumon).
- With it [run]: cards saved with 114, 68, 105, a Sukamon caught from 68 and that PlatinumSukamon Continued on the stock game as MetalGreymon (12), Gabumon (17), Garurumon (22), Sukamon and Greymon (5), with pstat 5 = 17 where it was 68, every equipped move on its own list, a 114 registration reading 115; each walked, won a battle, opened the field menu, was cured into Gabumon where pstat 5 was set (only the stock flag 0x211 set), and saved again through Sleep. The stock save carried the spare bytes over unchanged, and with the roster back on those re-saved cards kept the stock partner. The cards as first saved, Continued with the roster on, gave back type, `Stats`, learned moves, name, lives, triggers, pstats (a tournament entry's pstat 4 included) and the 114 registration exactly, and `PartnerPara` apart from the timers the field ticks after Continue (+20, +34, +3E). The same held on 1.5 with roster-15 and plain 1.5.

### 9.5 What the content system rewrites

`content/content_saves.cpp` (`docs/INTERNALS.md` 3.6, "Saves and pack variables") writes a stock stand-in of the same level for every place in 9.1 that holds a pack Digimon's slot value (180-254), at the same checksum call as 9.3 and 9.4, and keeps the keys in `<card>.content.toml` beside the card, keyed by slot and by the stored checksum (+4FC). The places and their decomp lines: +1B8 and +27C (`writeSavegame`, `src/main/main_menu.c:5086`, `:5099`), +3ED pstat 4 and +3EE pstat 5 (scriptState, `:5120`; written at `src/main/script_interp.c:1811` and `src/main/partner_impl.c:2130`), and +500 + 0x40 × n + 0x1C with +0x1D..+0x1F (`registerBattleData`, `src/main/main_menu.c:5230-5245`).

- The card state the menus use (decomp `config/us/symbols.txt`): `MEMORY_CARD_SLOT` `0x8013503C` (the file name's slot digit), `MEMORY_CARD_ERROR` `0x80135040`, `MEMORY_CARD_ID` `0x80135044` (0 card 1, 0x10 card 2; -1 after New Game without a card), `TARGET_MENU` `0x80135068`, `MEMORY_CARD_RETURN_MENU` `0x8013506C`. `setMemoryCardReadError(id, returnMenu)` (`0x80112594`) sets `TARGET_MENU` 3 and the other two (`src/main/main_menu.c:4732-4737`); menu 3 shows `MEMORY_CARD_ERROR_MESSAGES[id]` and goes to the return menu on Confirm or Cancel, or after 0x12D ticks (`:3425-3440`).
- Continue's two compares call `createSavegameChecksum` with return addresses `0x80110D98` (copy 0) and `0x80110DC8` (copy 1); New Game's file creation calls it from `0x80110920`, Versus mode from `0x80111A38` and `0x80111A80` [code, `generated/`]. When both fail the game calls `setMemoryCardReadError(2, 0)` (`:3757-3776`): error 2's box reads "Data Error" [run 2026-11-23, `tools/verify_content.py missing_pack`], and returns to the title. Menu 0x14 is Continue's card choice; cancelling the slot list returns there (`:3659-3681`, `:3723`). `MemCardSync` returns after the sleep save's `MemCardWriteFile` to `0x80111528` and after the save machine's to `0x801120E4` (the roster's `DW_RA_*_SYNC`).
- Versus mode (menu 0x36, `src/main/main_menu.c:4147-4174`) reads the chosen card into `SAVE_FILE`, compares copy 0's then copy 1's checksum (return addresses `0x80111A38`, `0x80111A80`), copies the matching copy's 40 registrations into the buffer `VS__REGISTERED_DIGIMON_BUFFER` (a pointer at `0x801346D4`) at `player * 40` records, and calls `countRegisteredDigimon` (`0x8011341C`) on them. No map is loaded in Versus mode. The fighter list's portrait reads `DIGIMON_SPRITE_CLUT[68]` and the sprite sheet cell by the registration's id (`src/vs/vs_select.c:793-805`, `VS__renderSelectDigimonPlayer` `0x800F87E0`, in the main executable), as the fighter name plate does with `VS_DIGIMON_SPRITE_CLUT[68]` (`src/vs/vs_scene.c:1336-1350`) [code]. Stock draws 115 from a fixed cell (u, v 0xE0) with palette byte `[115]`, past both 68-entry tables: that byte is 0, as `[66]` is in both, and type 66's computed cell is also u, v 0xE0, so drawing 115 as 66 is the same quad [disc, `tools/gen_content_core.py check_vs_stock_rows`]. With the port's core the type goes through `VS_REMAP` first (Ruling V), and a pack Digimon draws its model lender's portrait [run 2026-11-23, `verify_content.py versus`].
- On Continue `initializePartner(SAVED_STATE.partnerType)` runs before `runMapHeadScript` loads the map (`src/main/main.c:3459-3466`), so the type `loadSavegame` copied is the partner by the first map load. Its model is `loadMMD(type, 3)`'s partner branch, which reads into the fixed partner buffer without `lookupFileSize` (only the NPC branch asks for the size, `src/main/model.c:3356-3420`), and its texture comes through `loadDigimonTexture` [code; run 2026-11-23, `save_load`: `readFile` and `readFileSectors` answered, `lookupFileSize` not called].
- The save menus' code that calls `MemCardSync` runs interpreted in this port with native overlay code off, and still after a compile pass with it on (eight Save Anywhere saves over five minutes never ran it from a shard); `MemCardSync` itself has no patch and runs its static compiled body, so an exit hook on it fires (`dw_roster_saves.c`'s: `roster.hook.memcardsync.static` once a save); Continue's compares ran interpreted with it off and from the main dispatch loop after a compile pass with it on [run 2026-11-23, `save_load`, `missing_pack`, counters by backend].
- **Pack screens** (Part 8, record format 6): at the same call, before the stand-ins, `content_save_remap` does what 9.3 does with "its row" meaning any pack screen's bound pool row (239-246, 250-252): a save on one names the folder's `[save]` host row, stock exit and spawn (+49A, +49C, +04..+0C, the partner 200 off by the spawn's facing at +14..+1C, the tiles at +4DA..+4E0), a previous screen on one becomes the screen and exit and a host exit that only an entrance adds becomes stock exit 0, and piles on pack rows are freed. These are exactly the fields the roster's hash leaves out (9.4). The sleep save (return address `0x801114A4`) takes the same path [code]; the runs below used Save Anywhere. The record keeps the screen's key and the tamer's x, z and facing (posData +0x72); at `loadSavegame` the key is bound to a row and +49A, the positions and the tiles are put back in the payload after its entry matched, which `initializeLoadedMap` then copies to the tamer and partner (`src/main/main.c:3802-3803`). The facing is not in the payload, so it is not put back. `dw.newmaps` has no hook on row 239 since the glade became a map folder (and with its `glade` feature off none was in the plan before: `build_function_entry_hooks` takes only the plan's plugins), so row 239 is a pool row: the save below bound the screen to row 239 and the card named row 2, not a garbage byte from an empty warp slot [run 2026-12-05, `tools/verify_maps.py save_here`, `save_missing`]: before this, a Save Anywhere on the screen wrote row 239, the tamer's own position and the pile to the card, and CONTINUE stalled on the unbound row (screen 239, the script never ran). With it (a `[save]` of exit 1 and a spawn facing 0x400), the card named MAYO03 (row 2), exit 1, the spawn (1250, 0, 2300) and the partner 200 east at (1450, 0, 2300), no pool row anywhere; CONTINUE put the tamer back on the screen, bound again to 239, at the saved (150, 250). Walked out from there onto MAYO03 (screen 2, previous 239, exit 4), a Save Anywhere wrote screen, previous screen, exit and previous exit as 2, 2, 0, 0. With the screen's folder removed, and then with its whole pack removed, CONTINUE put the tamer at MAYO03's spawn and the log said which ("which the content pack dw.test no longer has", "whose pack is not installed").
- [run 2026-11-23, `save_load`, `stock_reads_card`]: the test pack's Rookie, saved as partner, went to the card as Agumon (3) with its equipped slots translated onto Agumon's list, and Continued on the stock game (`dw.core` off) as that Agumon, stats and `PartnerPara` as saved; Continued with the pack, it was the pack Digimon again with the same stats, moves and lifetime.

### 9.6 Digimon World 1.5's saves

- **Same card, same payload.** 1.5 keeps the stock `SavegamePayload` layout, its size and its checksum (`initializeDefaultSavegame`, `createSavegameChecksum` and the memory card library are unchanged) [diff of both executables as RAM, Part 6 recon]. A card holds 15 saves (`SAVEGAME_SLOT_INFO[15]`, labels No.1-No.15, `src/main/main_menu.c:208`, `:2425`); `MEMORY_CARD_SLOT` is the save's index, the file name's hex digit (`:3750`), not the card port. The block title carries the slot as `SAVEGAME_ID_LABEL[slot + 1]` at title +8, the label's characters with no padding on the USA disc (" 1" ... "15", " 7 " and " 8 " three, `:1126-1143`, `:3611`), and the partner's name at +0x1C [code; disc: a 1.5 card's title reads "Digi 1on..." with "Veemon" at +0x1C]. The port's 1.5 cards were `saves/dw15/card<n>.mcd` (the retired 1.5 edition's `dw_dw15.c` registered the card subfolder); Phase A's converter still reads them from there.
- **Where 1.5 species live in a save:** the partner (+1B8: 114 or 180-222 or 240), pstats 4 and 5 and the 40 registrations (id +0x1C). 1.5's move slots index the 1.5 species' own `DIGIMON_DATA` list (at 0x801F4300 on 1.5), whose ids are all stock move ids for every converted species (the 1.5 converter refuses a row that is not stock's) [code, `content/dw15_convert.cpp` `moves`].
- **Raised flags** [disassembly]: 1.5's `setDigimonRaised` sets trigger 0x200 + s below 63 and 0x262 + s for 63-179 (Veemon: 724), nothing for 180 and up; its `hasDigimonRaised` reads a constant bit table for 112-383 (0x801F9BD0). So a 1.5 card proves raised only for stock species and Veemon. roster-15 keeps its roster species' flags at 0x296 + s (s 63-113: triggers 725-775), which plain 1.5 never sets.
- **Item 127** is named "Glimpup Gem" on 1.5 (it evolves the partner into Veemon) and is Metalbanana on stock. Its `ITEM_PARA` row (0x801269DC + 127 × 32 on both) has price 0 and merit 0 on 1.5 [M: the 1.5 image's executable, 2026-12-02].
- **Learned moves:** 1.5 keeps learned bits for its move ids 122-177 in bits 58-113 of the partner's learned-move words (+1BC..+1CB); the stock game counts all 64 bits of the first two words.
- **The port's conversion** (`content/dw15_saves.h`, `docs/INTERNALS.md` 3.6 "Part 6 Phase A"): each 1.5 save becomes a stock save in a free slot of the stock card of the same number, as the content system's save layer (9.5) would have written it with the 1.5 Digimon pack: a stand-in of the same level (Botamon, Koromon, Agumon, Greymon, MetalGreymon) wherever a 1.5 species sits, its move slots translated by move id into the stand-in's list, the keys and true slots in the content record; bits 58-113 cleared; every Glimpup Gem stack emptied as `removeItem` leaves it (`src/main/item.c:2616`: type and name 0xFF, amount 0, the size byte unchanged) and handed back as a pack item in the content record (17.13; `docs/CONTENT.md` "The Glimpup Gem"); 724 cleared and Veemon a raised key, as is the partner; roster-15's 725-775 moved to the stock roster's bank (0x2CD + s - 63); a roster-15 `RS` block's hash (9.4) recomputed over the converted bytes, so the stock roster still brings its partner back. Offline on the real 1.5 cards and patched cases [run 2026-12-02, `tools/test_dw15_saves.py`, 96 checks]; in the game each converted save Continued from the slot it went to (slot 2 beside a stock save too) as its pack Digimon with the 1.5 save's money and bag less the Gems and Veemon raised, saved again with its key recorded, Continued again, and without the toggle was refused for the missing pack dw15 [run 2026-12-02, `tools/verify_dw15_saves.py`, ports 19840-19856].

## 10. Engine

### 10.1 Boot and the 20 Hz tick

- `main` (`src/main/main.c:3371-3530`): `initializeHeap`, `SsInit`, `ResetGraph`, `GsInitGraph` 320x240, `PadInit`, `CdInit`, memory cards, model and object tables, file queue, scripts (reads MAPHEAD.SCN and the DG.SCN table), view, UI, effects, inventory, clock, status objects. Then forever: movie 0 and a 600-tick landing screen until Start, `runMainMenu`, a switch on `MAIN_STATE`, and `gameLoop` until `MAIN_STATE` is 3, set only by routine 53 (`src/main/script_interp.c:516-519`), whose DG.SCN callers sit beside the ending's routines 0x34 and 0x36 [inferred]. State 0 is a new game (scene, movie 1, partner 3 or 0x11 by pstat 0xFE, MAPHEAD section 0xCC), 1 Continue, 2 Continue after the ending (movie 2 first), 3 `cleanupGame`, movie 3, back to the title. So the game has no soft reset: the return to the title is the ending's, and `initializeHeap` runs once, before the loop (`src/main/main.c:3383,3411`) [code].
- `gameLoop` (`src/main/main.c:3933-3963`): poll pad, clear ordering table, `processInput`, `updateTournamentRegistration`, `tickScript` if `IS_SCRIPT_PAUSED` is 0 (1 means no script is running), set view, `tickObjects`, `renderObjects`, `DrawSync(0)`, `VSync(3)`, swap, `GsDrawOt`, `handlePause`.
- `VSync(3)` waits 3 vblanks, so one tick is 1/20 s on NTSC, taking vblank as 60 Hz [inferred]. The same wait ends the battle, tournament, VS and new-game loops (`src/btl/battle_main.c:2606`, `src/std/std_main.c:6205`, `src/vs/vs_main.c:1008`, `src/main/main.c:3761`); the title and main menu use `VSync(0)` (`src/main/main.c:3656`, `:3712`). The port's Run Speed measurements fit 3-vblank logic frames [run]. The port keeps it: the presenter saw a flip every 3 guest VBlanks in 297-298 of 299 flips each idle, running and in a fight, at 59.9 Hz VBlank and about 20 ticks per second, with no mods on [run 2026-11-13, `docs/investigations/2026-11-13-60fps.md`]. No mod changes the tick; 60 FPS options are compared there.
- Every timer, walk and AI step counts these ticks, so the frame rate cannot change without changing game speed [Horizon]. A battle runs nested inside a script tick: `gameLoop`, `tickScript`, op 0x66, `startBattle`, `BTL_battleMain` (`src/main/script_interp.c:1897`, `:1917`, `src/main/tamer.c:846`).
- `WORLD_OBJECTS` (`0x80137418`, 128 slots) holds everything else: `addObject(id, instance, tick, render)` takes the first free slot and ticks run in slot order (`src/main/world_object.c:19-104`). Fixed ids: 0xFA0 map, 0xFA2 clock, 0xFA8 poop, 0xFB9 playtime, 0x404 file queue. There is no per-map scheduler.

- Everything a field frame shows is added to the ordering table by `renderObjects` (each `WORLD_OBJECTS` slot's render callback: map, models, clock, status bars, text boxes, fades) plus `applyDrawOffset`'s `DR_OFFSET`; `gameLoop` adds only `GsSortClear` after the swap (`src/main/main.c:3954-3961`). So re-running `renderObjects` into a fresh OT redraws the whole frame, which is what `dw_smooth60.c` does between ticks. Text box glyphs are drawn into VRAM by the script tick, not by the OT. Particles, effects and the HUD slide offsets (`CLOCK_OFFSET_X` `0x80134E1E`, `STATUS_UI_OFFSET_X` `0x80134C50`, both i16) are tick state, so a redraw shows them where the last tick left them [run 2026-11-14, `docs/investigations/2026-11-13-60fps.md`].
- Frame order (`gameLoop`, `BTL_battleTickFrame`, `src/btl/battle_main.c:2594-2612`): `renderObjects` fills OT[B], then `DrawSync(0)`, `VSync(3)`, `GsSwapDispBuff`, `GsSortClear` and `GsDrawOt(OT[B])`; battle also calls `GsSetOrign(DRAWING_OFFSET)` after the `VSync`. So the OT a tick builds is drawn after the next swap and shown at the swap after that: at `VSync` entry the previous tick's frame is fully drawn and waiting, and this tick's logic and OT are done. Other callers of `VSync` (timing polls, other loops) run in between and must be told apart by return address [run 2026-11-14].
- Some render callbacks change state, so running `renderObjects` twice is not a pure redraw: `renderFadeIn` increments `FADE_IN_CURRENT` and `renderFadeOut` adds to `FADE_PROGRESS` (`src/main/fade.c:101-142`); `renderEntityText` advances each damage number's `frameId` and adds `ENTITY_TEXT_Y_OFFSETS[frameId]` to its `y` (`src/main/entity_text.c:172-216`), so the bounce is a lookup by an integer frame, not a position; the field menu's render starts sound effects through `startSound` (`0x800C61D4`), whose `getNextFreeChannel` reads SPU key status. Particles are drawn from an integer tick counter too (`renderParticleFX`, `src/main/efe.c:536-596`).
- 2D effects reach the OT through a few shared emitters: `renderSprite(sprite, x, y, distance, w, h)` (`0x800DA36C`: bubbles, butterflies, map effects, EFE, battle effects) and `addFXPrim(prim, x, y, w, h, distance)` (`0x800DA3FC`), plus `renderParticleFlash` (`0x800AF030`), `drawEntityText`/`drawEntityTextIcon` (`0x800E5724`/`0x800E60E0`) and `renderFade(progress)` (`0x800ACF74`) (`src/main/effect_common.c:518-565`).
- Battle object 0x198 (`BTL_renderCommandMenu`) redraws the hovered command's name on every render: a `ClearImage` and one `LoadImage` per glyph into VRAM (`src/btl/command_menu.c:229`, `:341-358`). Measured inside render passes it was 1.5 ms of a 4.1 ms battle redraw; most of the rest is the three models, about 0.55-0.65 ms each (objects 0x0000, 0x0003 and the enemy's 0x0053: an entity's object id looks like its species type [inferred]), then the clock (0xFA2, 0.3 ms) and the map (0xFA0, 0.1-0.2 ms) [run 2026-11-14].
- Text boxes and menus move in only a few ways, all tick state. Every animated box (dialogue `src/main/script_textbox.c:484`, field menu `src/main/game_menu.c:1699`, inventory, battle result boxes `src/main/battle_ui.c:289,538,735`) is a `UIBoxData` (`UI_BOX_DATA` `0x8013D390`, 6 x 0x24: `frame` +16, `state` +18) whose render callback `renderUIBoxAnimated` advances `frame` itself (state 2 counts 0-4 then becomes 1, state 3 counts back to 0 and removes the box) and draws the zoom with `renderUIBoxAnim` (`0x800C366C`) as two `drawLine3P` (`0x800E3D14`) calls lerping start to final rect by `frame / 4` (`src/main/ui.c:234-257,324-348`). The field menu's corners step 16, 15, 16 game px per tick [run 2026-11-14]. Nothing else slides: the dialogue rows render at fixed y (`src/main/script_textbox.c:112-142`), the battle end box scrolls by whole 12-px rows (`src/btl/battle_hud.c:476-480`), cursors jump between options, and the menu highlight (`PLAYTIME_FRAMES % 10 < 5`), the command icon blink (`BTL_COMMAND_MENU_BLINK`, every 8 ticks) and the box's page arrow (`TEXTBOX_OPEN_TIMER / 4 % 3`, `:996-1015`) are deliberate steps.
- The battle command menu slides through `BTL_COMMAND_MENU_X`/`_Y` (`0x80135084`/`0x80135086`, i16; X is used as a y), stepped 7 entries of Y then 7 of X by `BTL_tickCommandMenu` (up to 14 px a tick), in at battle setup and out at the end (`src/btl/command_menu.c:152-214`). Both happen in `GAME_STATE` 2: the intro and the ending (win pose, result boxes, menu slide-out) loop on `BTL_battleTickFrame` too (`src/btl/battle_setup.c:226-327`, `src/btl/battle_main.c:748-779`, `src/main/battle_ui.c:336-380`). The command shout (`BTL_renderCommandShout`, BTL `0x80061258`) draws one `GsSPRITE` twice (text, shadow) at scale 0.2-0.8 for its first four frames and a y from a 20-entry hop or drop table, advancing its `frame` in the render (`src/btl/command_shout.c:115-155`).
- The evolution (EVL overlay, `0x80060000`) runs as world objects inside `gameLoop` (`src/evl/evl.c:800,829,1068,1329`), so it draws through `renderObjects` like any field frame. Its camera lerps `GS_VIEWPOINT` in the tick (`:739-748`); its particle squares grow with an integer timer (`:1176-1220`) and its sparks call `rand()` in the render (`:1222-1262`). STD and VS have their own frame loops, `STD_battleTickFrame` (`0x80065014`) and `VS_tickFrame` (`0x8005D6DC`), line for line the battle one (`src/std/std_main.c:6194-6212`, `src/vs/vs_main.c:996-1012`), with `GAME_STATE` 4, 5 and 0; the STD camera is set in a tick (`STD_tickVSPhase`, object 0x1A8) by `GsSetView2` or `GsSetRefView2` depending on `STD_CAMERA_STATE` (`src/std/std_main.c:2306-2344,2447`).
- `startAnimation` reads the bone count through `lui v0,0x8013 / addiu v0,v0,-0x3138` at `0x800C1A6C` (`DIGIMON_DATA + 20`, then `+ 52 * type`; `src/main/anim.c:222`). Mods that move `DIGIMON_DATA` retarget pairs like this one, so a plugin can take the live table base from it [run 2026-11-14: stock words `0x3C028013 0x2442CEC8`].
- The Item Keeper (ROOM02, row 211; players call it Agumon's store, since MAPHEAD section 0xD3 places Agumon, species 3, there unconditionally) sends more primitives than the plaza outside (row 204): 349 a frame against 235-238. On the port's OpenGL renderer its scene GPU time is not higher (12.4-12.6 ms against 13.1-13.4 ms), and its present GPU time is 20-27% higher. On an idle host both rooms hold 60 fps [run 2026-12-06, `off_hold`, `docs/investigations/2026-12-06-smooth60-vsync-flash-lag.md` §3]. Its script and the SHOP screen cost almost no CPU [run 2026-12-06, `sw_hold`]. In one run under outside load it dropped further than the plaza (36.5 against 44.0 and 42.3 fps with Smooth 60 off) [run 2026-12-06, `ab_off1`]. A player's "horrendous lag" there with Smooth 60 off is not reproduced. The Software renderer fell to 12.9-40.2 fps there in two runs [run 2026-12-06, `sw_vis`, `sw4x`], so it, or a high internal resolution on a weak GPU, is the likely reading [inferred].

### 10.2 File loading and overlays

- Section 2.2 has the two routes. `readFile` blocks, finds the name in `FILE_OFFSET_TABLE` by basename and rounds up to whole sectors (`src/main/file.c:16-42`, `:80-96`). A name not found returns silently, and the caller parses stale data. The async queue has 32 slots, ticked by object 0x404 (`src/main/file_queue.c:99-182`); a request with size -1 uses `CdSearchFile` (`src/main/file_queue.c:127-139`).
- `loadDynamicLibrary(id, ...)` reads `REL_BIN_FILES[id-1]` to `REL_BIN_OFFSETS[id-1]`, sync or queued (`src/main/utils2.c:376-388`). There are 16 overlays on 9 bases, so a RAM write into these ranges hits whichever is resident. Sizes are file sizes without BSS (`src/main/file_table_us.c:807-822`).

| Base | Id, file, size | Loaded at |
|---|---|---|
| `0x80010000` | 7 MOV 0x73428 | `src/main/utils2.c:397` |
| `0x80052AE0` | 1 BTL 0x2349C, 2 STD 0x2D3E8, 6 VS 0x20788 | `src/main/btl.c:379`, `src/main/utils2.c:661`, `src/main/main_menu.c:4194` |
| `0x80053800` | 5 KAR 0x101EC | `src/main/kar.c:11` |
| `0x80060000` | 4 EVL 0x9008, 15 ENDI 0x1534, 16 EAB 0x2054 | `src/main/evl.c:108`, `src/main/script_interp.c:1850`, `:1844` |
| `0x80070000` | 3 FISH 0xD96C, 8 DOO2 0xB6EC | `src/main/fish.c:124`, `src/dooa/dooa.c:365` |
| `0x8007C000` | 14 MURD 0x2960 | `src/main/tamer.c:1703`, `:1738` |
| `0x80080000` | 9 DOOA 0x78AC | `src/main/partner.c:654`, `src/murd/murd.c:788` |
| `0x80080800` | 11 SHOP 0x7E10, 12 DGET 0x14F8 | `src/main/script_common.c:3076`, `:3097` |
| `0x80088800` | 10 TRN 0x6BD4, 13 TRN2 0x54C0 | `src/main/map.c:5460`, `:5466` |

SHOP has no USA yaml and its source is linked into the main EXE (`config/us/main.yaml:132`), so what the file's bytes do is unread. EVL, EAB, ENDI, DGET, DOOA and MURD were opened only at their entry functions; the ending and the Machinedramon sequence are unread.

### 10.3 Memory map and heap

Stock words read from `SLUS_010.32`: text `0x80090800` size 0xA4800, BSS `0x80134C4C` size 0x8B000, `_end` `0x801BFB64`, `_stack_addr` `0x801FFF00`, `_stack_size` 0x40 (KB).

| Range | Use |
|---|---|
| `0x80000000-0x8000FFFF` | BIOS kernel [Horizon] |
| `0x80010000-0x800887FF` | `GENERAL_BUFFER` (`include/dw/main.h:8`): MAP, sound banks, TFS, overlays, battle effects (2.4) |
| `0x80088800-0x8008FFFF` | `TEXTURE_BUFFER`, temporary TIMs; TRN or TRN2 when training |
| `0x80090000-0x800907FF` | PS-X EXE header, as linked (`config/us/main.ld:8`) |
| `0x80090800-0x80134C4B` | code, rodata, data |
| `0x80134C4C-0x801BFB63` | sbss and bss |
| `0x801BFB70-0x801EFEFF` | heap, 197,520 bytes |
| `0x801EFF00-0x801FFEFF` | stack, 64 KB |

- Fixed bss buffers (`config/us/symbols.txt`, `src/main/main.c:3306-3316`, `src/main/sound.c:341`): `SEQ_BUFFER` `0x80148574` (0x5800), `GS_OT_TAGS_0/1` `0x80155B68` (0x4000 each), `GS_WORK_BASES` `0x8015DBA8` (0x14000 each), `PARTNER_MODEL_BUFFER` `0x801878DC` (0x18800), `TAMER_MODEL_BUFFER` `0x801A1398` (0x7800), `MAP_COLLISION_DATA` `0x801AF398`, `MAPHEAD_SCRIPT_BUFFER` `0x801B1D30` (0x61A8), `SCRIPT_OFFSET_TABLE` `0x801B7ED8` (0x2000), `MAP_SCRIPT_BUFFER` `0x801B9ED8` (0x4000).
- Two stock reads overrun, so a strict bounds check would break them. BOYS.MMD is 0xDECC in a 0x7800 buffer and runs into the spare 0x6800 array after it (`src/main/main.c:3314-3315`, `src/main/file_table_us.c:16`). MAPHEAD.SCN rounds to 0x6800 in a 0x61A8 buffer and spills into the offset table, which is read straight after (`src/main/script_interp.c:2203-2204`) [inferred from symbol adjacency].
- After a mode change only some things return: section 2.4 and 7.16 list them. Whether row 239's sprite texels and the 21:9 sliver survive evolution and death scenes (`src/main/partner.c:776-779`, `:808-809`) was not checked.
- VRAM [Horizon; NPC slots and text checked in `src/main/model.c` and `src/main/font.c`]: x 0-319 frame buffers, with CLUTs at y 480-511; x 320-383 icons, tamer and partner textures; x 384-767 y 0-255 map sprites; x 384-575 y 256-511 5 NPC slots of 64x128, `SBOY.TIM` at x 512; x 576-703 y 256-511 16 battle effect slots (the player menu's Card tab also loads each card image there, at x
  576-650, y 256-435: all 66 CARD.ALL TIMs are placed at (576, 256), 75 x 180 halfwords, CLUT (448, 511) [disc], drawn
  by `renderCardImage` from `GetTPage(1, 0, 576, 256)`, `src/main/game_menu.c:2380-2390` [decomp]); x 704-767 y 256-511
  text; x 768-1023 y 0-383 the 4x3 tile window; below it shared effect and HUD TIMs.
- Heap: `initializeHeap` (`src/main/main.c:3532-3540`) calls `InitHeap3` from `(_end & ~15) + 16` to `_stack_addr - _stack_size*1024`. The users found are NPC models (`src/main/model.c:3410`), each placed Digimon's `posData` and `momentum` (`src/main/model.c:2829-2830`), and a temporary 0x4800 texture during a model load (`src/main/model.c:3299`). Tamer and partner use fixed buffers. Battle data does not use `malloc3` [Horizon]. Free heap across stock screens is 40.2 KB minimum (screen 48), 138 KB median [Horizon]. Nobody has measured what is free on row 239 with the boss loaded, how many NPCs a new map can hold, or which of heap, effect heap, VRAM or SPU fails first.

## 11. Sound, models and fonts

Audio has no test: `verify_newmap.py` has no BGM, sound or SPU check, so the glade's bank 0 and `SET_BGM 1` are only as good as someone listening.

### 11.1 Sound banks and music

Nine VAB slots with fixed SPU addresses and RAM headers (`src/main/sound.c:22-56`).

| Slot | File | SPU start | Loaded | Stride |
|---|---|---|---|---|
| 0, 1 | SS.VHB, SL.VHB | `0x01010`, `0x0E800` | `initializeMusic` (`sound.c:526-530`) | whole file |
| 2 | FAALL.VHB | `0x1B800` | music font (`sound.c:738-751`) | 0x27 sectors, 33 fonts |
| 3 | VLALL.VHB | `0x2A000` | partner voice (`sound.c:686`) | 15 sectors, 16 chunks |
| 4 | VBALL.VHB | `0x31800` | partner (`sound.c:703`) | 7 sectors, 71 chunks |
| 5-7 | VBALL.VHB | `0x34000`, `0x36800`, `0x39000` | one per enemy (`src/main/btl.c:411-414`) | same |
| 8 | ESALL.VHB or SB.VHB | `0x3B800` | map bank (`sound.c:729`), or `loadSB` in battle (`src/main/btl.c:408`) | `MAP_SOUND_PARA` |

- A chunk starts with u32 vhOffset and vbOffset (`include/dw/sound.h:8-11`); FAALL's third and fourth words bound its SEQ data (`src/main/sound.c:748`). `MAP_SOUND_PARA` (`0x80127FF4`, 22 rows) holds start and count in half sectors. The bank is the low 5 bits of the row's flags (`src/main/map.c:4212-4214`), and a reload of the current bank is skipped (`src/main/sound.c:723`). `DIGIMON_VLALL_SOUND_ID` and `DIGIMON_VBALL_SOUND_ID` map type to chunk (`src/main/sound.c:58`, `:694-707`). Types outside 1..65 use VLALL chunk 15. So the partner (field) voice is chosen per species for types 1-65 only: `loadPartnerSounds` (`src/main/sound.c:676-692`) and `loadVLALL` (the evolution scene, `src/main/sound_async.c:269-307`) read 15 sectors of VLALL at chunk * 15, then the battle voice through `VBALL_SOUND`. Agumon and Gabumon share chunk 1 [disc]. The file queue keeps a finished request's file name and position until the slot is reused, so the chunk an evolution read can be seen there afterwards: chunk 1 for an evolution into Gabumon; the general buffer did not still hold it after the scene [run 2026-11-23, `t8/probe_voice.py`; `tools/verify_content.py model_partner`].
- Both voice banks go through `GENERAL_BUFFER`: the sync loaders read it with `readFileSectors` and parse it at once
  (`readVHBFileSectors`, `src/main/sound.c:439-470`); `readVBALLSection` queues its read with
  `loadSoundFinishCallback` (`src/main/sound_async.c:217-229`), which the queue runs after the CD read, before
  `loadSoundCompleteCallback` parses the buffer (`src/main/file_queue.c:151-176`); `loadVLALL` queues the battle read
  first, then the field read with no callback, and the scene uploads it later with `waitForSoundBufferLoading(3)`
  (`src/main/sound_async.c:269-307`, `src/evl/evl.c:539`, `src/dooa/dooa.c:1104`) [code]. The three hooks a
  consumption-point serve needs fired on a stock evolution (queue 4, finish callback 3, upload 1) and a stock fight
  (queue 2, finish callback 3) [run 2026-11-30, port 17510].
- Digimon World 1.5 keeps both strides: its `loadDigimonSounds` reads 7 sectors at chunk * 7, its `loadVLALL` 15 at
  chunk * 15 [M: the words at 0x800C6580, 0x800E9154]. For a type outside 1-65 its field chunk comes from two stubs
  (0x801F94C0 from `loadPartnerSounds`, 0x801F9540 from `loadVLALL`): type 114 gets 16; a type of 180 or more the byte
  at `0x801F924C + type`, 0 giving 15, else its low 7 bits; any other 15 [M, disassembled]. Its VBALL.VHB is 665
  sectors (95 chunks), its VLALL.VHB 600 (40 chunks), through its own file table [M]. Every chunk its 42 new species
  use has a 3,104-byte header (one program), battle bodies of at most 9,920 B ending by 13,036 B, and field bodies of
  at most 27,408 B ending by 30,524 B [M].
- `playSound(vab, value)`: on slots 0, 1 and 8, program value/16 and note value%16 + 0x3C; on slots 3-7, program 0 and note value (`src/main/sound.c:641-648`). Effects take voices 10-23 (`src/main/sound.c:567-588`). An animation's sound instruction with bank 4 means the entity's own vab (`src/main/anim.c:339-345`). An oversized VAB body silently overwrites the next bank, and SPU RAM is full by design, about 27 KB slack in pieces, with reverb at `0x7B7C0` [Horizon].
- `SET_BGM` (op 0x5D) takes a font, 1..0x21 (`src/main/sound.c:755`). A font holds several tracks: its SEQ block is copied to `SEQ_BUFFER`, the first word / 4 is the track count, and each word is a track's offset; a track past the end plays track 0 (`src/main/sound.c:480-485`). Fonts 0x1D-0x20 play some tracks once; the rest loop forever (`src/main/sound.c:496-503`).
- **A new font mid-map overwrites the resident TFS.** `playMusic` loads a font only when it differs from
  `CURRENT_SEQ_FONT` (0x80134D96), and `loadMusicFont` reads its 0x27 sectors (79,872 B) of FAALL.VHB into
  `GENERAL_BUFFER` (`src/main/sound.c:738-770`), where the TFS stays resident (2.4). `MAP_CLUTS` (0x80150C70) point
  into that TFS (`src/main/map.c:4236-4242`), the time-of-day code loads its palettes from them (`updateTimeOfDay`,
  `:4301-4340`; the fade, `:4545-4602`), and a camera scroll uploads tiles from it [code]. The jukebox reads the TFS
  again after its font (`src/shop/script_menu.c:964-966`), and so does routine 0x24 (`64 24`, `readMapTFS
  (CURRENT_SCREEN_ID)`, `src/main/script_interp.c:1820-1822`) [code]. Stock DG sections set a font mid-map with no
  re-read (DG 73 section 0x33, DG 140's arrival), and no DG script calls routine 0x24 [disc, Phase C recon §2].
  A pack screen on the glade's 3-palette TFS, a talk running `1E 00 F5 01 5D 0C` with the font at 1 before it
  [run 2026-12-06, ports 8830 and 8831]:
  - with nothing after it, `GENERAL_BUFFER` differed from the served TFS from byte 0 to the 4 KiB block at 77,824,
    after the talk, after a walk that scrolled the camera, and at dusk. Past 16:00 all 256 entries of VRAM row 480
    differed from the served palette 1, and the screen drew as noise;
  - with `64 24` after it, the TFS was served once more. `GENERAL_BUFFER` equalled the served file whole (417,792 B)
    at each of those points, and the dusk palette in VRAM row 480 was the served palette 1.

  So the map scripts' `music` statement emits `64 24` after `5D <font>` (docs/CONTENT.md, "Map scripts"), and
  `verify_maps.py music` checks it the same way [run 2026-12-06, port 8834].
- Pstat 245, set in the opening bytes of 224 of the 239 MAPHEAD row sections on our disc, picks the track (`src/main/script_interp.c:1584-1637`), and `updateBGM` applies it every clock tick (`src/main/clock.c:171`). Mode 0: track 0 at hours 6-20, else 1. Mode 1: track 0. Modes 2-4: fonts 6, 0x0B, 0x0F, track 2. Modes 5-10: fonts 0x15, 0x1A, 0x1B, tracks 0 and 1 in turn.
- Battle music is font 0x21: track 3 if the first enemy is type 0x73; track 0 for a predefined fight (pstat 0xFA); `ENEMY_MUSIC_MAPPING[type-0x43]` for types 0x43..0x6F; else track 1 (`src/main/btl.c:95-102`, `:360-377`). The glade's boss, type 60 in an open battle, gets track 1. Which tune each track is: not checked.
- All 33 font slots hold data, so a new font must replace one or hook `playMusic`. Decoded `SET_BGM` reaches fonts 1-28 and battle uses 33; fonts 29-32 have no proven caller beyond `seqPlay`'s one-shot rule [inferred]. Limits: 39 sectors per chunk, `SEQ_BUFFER` 0x5800, largest stock SEQ 0x55F8 (font 0x0B, read from FAALL.VHB on our disc). SEQ loops are CC99=20, CC6 count, CC99=30 [Horizon].

### 11.2 MMD models

- `loadMMD(type, modelType)` (`src/main/model.c:3356-3453`): type must be below 0xB4. modelType 0 is an NPC (slots in 5.5, on the heap), 2 the tamer, 3 the partner. The path is `CHDAT\MMD<type/30>\<name>.MMD` with the name from `PTR_DIGIMON_FILE_NAMES` (`0x8011D19C`), though only the basename matters for `loadMMD`: `readFile` and `lookupFileSize` go through `lookupFileTable` (2.2).
- The folder does matter on the async path. `loadMMDAsync` (the evolution scene, `src/evl/evl.c:408`, and the egg, `src/dooa/dooa.c:1074`) queues the full path with `addFileReadRequestPath`, and the queue looks it up with `CdSearchFile` (`src/main/file_queue.c:128-138`); `applyMMD` then copies what it read (`src/main/model.c:3724`). Only types 0-179 give a folder the disc has (MMD0-MMD5). A type of 180 or more gives MMD6-8: `CdSearchFile` fails, the request stays in state 2 and is retried every tick, and the scene waits forever with the partner unchanged [run 2026-11-23: `tools/verify_content.py model_partner` before Task 8, a forced evolution into 180 left the partner Gabumon]. The content system answers that read itself (INTERNALS 3.6, "Models, textures and voices").
- Where the async model goes: the evolution scene and the egg both pass 0x80020000 (`EVL_MMD_BUFFER`,
  `src/evl/evl.c:28,199`; `DOOA_MMD_BUFFER`, `src/dooa/dooa.c:33`). `loadMMDAsync` puts the 0x4800-byte texture there
  and the model right after it, at 0x80024800 (`src/main/model.c:3622-3638`). The egg's shard buffer starts at 0x80044800
  (`DOOA_SHARD_BUFFER`, `src/dooa/dooa.c:34`), so a model of up to 0x20000 B fits before it. A partner-buffer model
  (0x18800 B) ends at 0x8003D000; the largest stock one (ETEM, 97,812 B) at 0x8003C614. Nothing else the executable
  names lies between: no main symbol from 0x80010000 to 0x80060000, and `GENERAL_BUFFER` (0x80010000), where the scene
  reads the partner voice first (`loadVLALL`, `src/evl/evl.c:107`), takes 15 sectors, to 0x80017800. EVL itself loads at
  0x80060000 [code]. So the 0x18800-byte cap of a model fits the evolution scene's buffer too.
- Texture rows (ALLTIM.TIM, read from the disc): all 180 are 4-bit TIMs with a 16-colour CLUT of 1-16 rows and an image of at most 64 x 128 halfwords (168 rows 16 x 16 and 64 x 128, 16,928 B); the largest TIM is 16,928 B of the 18,432 B row, the rest zeros [disc]. `uploadModelTexture` ignores the TIM's own coordinates and loads it into the model's area (`src/main/model.c:3557-3578`).
- A file is u32 TMD offset, u32 animation table offset, then both (`src/main/model.c:3415-3416`). The table holds u32 offsets by animation id, 0 empty [Horizon]. The offsets count from the table's own start, not the file's: AGUM.MMD's table is at +0x4FF4 and its first entry is 0xD8, 54 entries of 4 bytes, so the first animation starts right after the table; so a table's length is its lowest non-zero entry / 4 (AGUM 54, GREY 59, NUME 55, MAME 60, as below) [disc, run 2026-11-24 `content_mmd_move_slots` and a Python read of the four files]. Texture: `ALLTIM.TIM` sector type*9, 9 sectors, 0x4800 bytes (`src/main/model.c:3301`). Largest stock files are ETEM 97,812 and HOUO 97,496 bytes; the boss's HKAB is 95,960, MUGE 78,588 (`src/main/file_table_us.c`). There are 178 MMD rows against 180 types, unexplained. Horizon's `mmd.py` reports a byte round trip on all 178, not reproduced [Horizon].
- Animation stream (`src/main/anim.c:303-347`): an instruction's high nibble is 0 keyframe, 1 loop start, 2 loop end, 3 texture copy, 4 sound. Layout: frame count, poses of 9 i16 per bone, then code<<12|frame, ending 0 [Horizon]. The end rule: `startAnimation` sets `animFrame` and `loopEndFrame` to 1, so the first instruction runs at frame 1 whatever its frame (`src/main/anim.c:228-230`, `:302`); after each instruction `tickAnimation` reads the next word's frame into `loopEndFrame` (`:348`) and clears the play bit once `animFrame == frameCount` (`:351-354`). The closing 0x0000 sets `loopEndFrame` 0, which `animFrame` (1 up to `frameCount`) never meets, so nothing after it is read and the animation ends at its frame count, whether the next animation, padding or the file's end follows [decomp]. Every one of the 3,772 animations that another follows in the 178 stock MMD files ends with 0x0000 right before the next one starts; the file's last halfword is 0x0000 in 79 files and 0xCDCD in 99 [disc 2026-12-07, Python read]. `content_anim_ends` (`content/content_stock.cpp`) stops at that word; before 2026-12-07 it walked on into the next animation or off the file, so of the 4,843 entries of the 178 stock files (each with the boneCount of the first type drawn with it), 162 files' last entries read as unreadable (the other 16 loop), 45 other entries as unreadable and DIGI 12 and 13 as looping; no other result changed [disc 2026-12-07, Python mirror of the walk]. Skeletons are `DIGIMON_SKELETONS` (`0x8011CE60`), `{s8 object, s8 parent}` per bone [Horizon]; a partner has 34 bone slots (`src/main/main.c:3309-3310`).
- Animation ids read in code: 0, 1 idle; 2, 3, 4 walks; 8 eat; 9 sleep; 0x0A toilet (`src/main/partner.c`); 0x0E..0x13 condition emotes (`src/main/partner.c:1036-1060`); 0x21, 0x22 battle idle (`src/main/btl.c:189-207`); 0x24 run, as in the enemies' run-off after a win (`src/btl/battle_main.c:940-963`); 0x2E+n move n of the species' list (`src/btl/battle_main.c:423`, `moves[queuedAnim - 0x2e]`). The id indexes the drawn model's own animation table: the file's second word is the table's offset (`src/main/model.c:3415-3416`), an entity's `animPtr` is its model's table (`src/main/model.c:2834`), and `startAnimation` reads `animPtr[id]`, a u32 offset from the table's own address (`uint32_t *animTable`, the animation at `animTable + animTable[id]`), and does nothing for an entry of 0 (`src/main/anim.c:212-219`) [code]. So a type drawn with another species' model plays that model's animation 0x2E+n for its move n [code]; the port saw it play out (INTERNALS §3.6, the end-to-end proof) [run 2026-11-23]. A model's table ends at its own move list: it holds exactly 0x2E + (the species' move count) entries, and the first animation's data follows it. Checked on eight files against their species' `DIGIMON_DATA` move lists: AGUM, BETA and GABU 54 entries (8 moves), NUME 55 (9), SEAD 58 (12), GREY and DEVI 59 (13), MAME 60 (14) [disc]. An id past the list therefore reads the first animation's bytes as an offset (AGUM's id 54 reads 0x11): not an entry of 0, so `startAnimation` does not skip it; what such an id draws was not run [disc, code]. AGUM.MMD's table (at +0x4FF4) holds different, non-empty entries for ids 51 (0xBB60) and 53 (0xB410, the same data as id 50) [disc]. A move also needs the species on that move's EFE list, or the animation plays and costs MP with no attack (`src/btl/battle_effect.c:4660-4678`, `src/btl/battle_main.c:2526-2530`) [inferred].
- 1.5's sleep animation swap [M]: 1.5 retargets the `jal` at `0x800DDB30`, the `startAnimation(partner, 11)` of `partnerTickSleep`'s sub-state 2 (`src/main/partner.c:303-308`), to a stub at `0x801F9F80`. For the types the stub compares against the entity's type word, it replaces the id with 20, then jumps to `startAnimation` (`0x800C1A04`) [M]. That `jal` is the stub's only caller in the image, overlays included [M]. Index 11 is also played on the partner at the end of an evolution, at rebirth and on a liked meal (`src/evl/evl.c:574`, `src/dooa/dooa.c:1156`, `src/main/partner_impl.c:1641`); none of them goes through the stub, whose only caller is that `jal` [decomp, M]. Battle victory plays 11 on the Tamer, not the partner: `BTL_handleVictorySequence` starts 11 on `ENTITY_TABLE[0]` and 0x2A on the partner (`src/btl/battle_main.c:904-905`) [decomp, run 2026-11-27, `tools/verify_finishers.py sleep`: the pair seen in both launches]. The stub is pairs of `li t1, <type>; bne t0, t1; nop; li a1, <anim>` ending in that `j`, so it reads as a table [M]. The converter (`converter_version` 2) writes the `sleep_anim` pack field from it, not a model edit, because a model edit would also change the partner's three other index-11 moments; entry 20 of each compared type's model is a one-shot animation, which `sleep_anim` requires [run 2026-11-28, `content_check --disc` on the converted pack, and a looping entry refused as the control]. In the port a converted species the stub compares, put to bed, played animation 20 (that entry's frame count) in sub-state 3, and bedtime ran through the fade, the save prompt and the wake-up [run 2026-11-28, `tools/verify_finishers.py sleep15`, port 16840].
- 1.5's signature finishers [M]: a u16 per type at `0x801F07E0 + 2 * (type - 180)` (types 180 and up; 0 none) holds the finisher's move id in bits 9-15, a second-hit flag in bit 8 and a slot in bits 0-7. The slot's effect is EFE id `0x1B2 + slot`, which `getEFEDATEntry` (`src/main/efe.c:1043`, `EFEDAT_LBA + (id - 256) * 10`) reads as `EFEDAT.EFE` record `178 + slot`, 10 sectors; each record's header (`effectId`, +0x30) holds that id. The move id is always the last entry of the type's move list, and the name is the last 16 bytes of the type's MMD, NUL-terminated inside them, every byte a `drawString` glyph. 1.5's rows for those moves are either stock's byte for byte or rows only 1.5 has; on 1.5 only one row has a non-zero byte 15 (none in stock), the multiplier 1.5's damage helper reads, and the remapped rows only 1.5 has hold 0 at byte 14 [M, re-read by `convert-dw15` 2026-11-28, which refuses anything else].

### 11.3 Font and glyphs

- USA has 79 glyphs: `CHAR_TO_GLYPH_TABLE` (`0x801307E0`) maps 16-bit codes to `GLYPH_DATA` (`0x80130880`), 11 rows of u16 bitmap plus a width word, USA only, and a 0 bit is ink (`src/main/font.c:13-15`, `:34-39`). Codes cover A-Z `8260`, a-z `8281`, 0-9 `824F`, space `8140`, and a small set of punctuation (`src/main/font.c:1391-1401`).
- `drawGlyph` (`src/main/font.c:1544-1706`) writes one glyph as 4bpp through a 50-slot ring of 72-byte upload buffers into the text area at VRAM (704, 256), 256 pixels square, and returns its width. It skips x or y of 244 and above. The font CLUT is at (208, 488), 16 entries.
- Unknown code: the lookup writes the code into the last table entry and stops there, so it draws the last glyph, a triangle at width 12 (`src/main/font.c:1603-1609`). A character outside the table never errors; it just draws wrong. Section 4.9 has the text format.
- By their bitmaps (`src/main/font.c:1406`), `8175` is the apostrophe, `8176` a double quote, `817C` a hyphen, `817E` a triangle and `81A2` a cross, the last two swapped from their Shift-JIS meanings. Adding glyphs needs a hooked or rebuilt table [Horizon].

---

## 12. Known bugs in the stock game

Status says how far each one is proven: `code` is read in the decomp, `disc` is confirmed in the stock bytes, `claim` is reported elsewhere and not checked here. 12.1 and the tech wipe, sleep heal and evolution-item rows of 12.2 have been run in the game. For the jukebox row, `padWithSpaces` with a count below 0 was run from the naming screen, not from the jukebox menu. Every other code row is also [not run].

### 12.1 The battle end box freezes when Brains crosses 700, 800, 900 or 999

A win whose Brains gain crosses a threshold adds the MP Consumption bonus message to the end box. `BTL_appendMPBonusText`, called once from `src/main/battle_ui.c:334`, compares battle-start Brains with start plus gain and picks the highest threshold crossed (`src/btl/battle_hud.c:324-353`). It then adds 4 to the box's expected row count (`src/btl/battle_hud.c:378`).

The text has only one row break. Disc: `BTL_REL.BIN` (base 0x80052AE0) holds `#C1MP Consumption Bonus!` at 0x80072FBC and `reduced by` at 0x80072FD8, and the EXE holds `%!#W` at 0x8013475C.

The USA reader (`src/btl/battle_hud.c:441-472`) has no stop for NUL. It stops only on byte 0x30, the digit `0`, and returns without advancing (:463-466). Disc: the stock instruction at 0x80062EC8 is `addiu at,zero,0x30`, then a `beq` to the return. The box counts as finished only when rows drawn equals the expected count and the wait timer is 0 (:523-530), and `src/main/battle_ui.c:392-398` loops until it does.

| Crossing | Digits appended | What the reader does | Result |
|---|---|---|---|
| 800 | `10` | Stalls on the `0` before it reaches `#W` | Permanent hang |
| 999 | `20` | Stalls on the `0` before it reaches `#W` | Permanent hang |
| 700 | `5` | Reaches `#W` and waits for a button, then draws NULs and the rest of the buffer | Hung in its one run. Stale `#R` or `#W` bytes could still supply the 3 missing rows, so another run could differ |
| 900 | `15` | Same as 700 | Same as 700 |

Only byte 0 of the buffer is cleared between battles (`src/btl/battle_hud.c:255`), which is why stale bytes can decide the 700 and 900 cases. The hang sits inside the win sequence, before the run-off, so play since the last save is lost.

All four were run in the game, once each, with `fight --brains 699`, `799`, `899` and `998` on the glade boss. Every run paid the bits, showed the bonus text and never gave control back in 240 s [run]:

| Start Brains | On screen when it stopped |
|---|---|
| 699 | Rows of garbage triangles |
| 799 | `MP Consumption Bonu` |
| 899 | `MP Consumption Bonu`, then a row of triangles |
| 998 | `dropped sm.recovery` left from the drop text, then `MP Consumption Bonu` |

Only a battle gain fires it. That call is the only one, and battle-start Brains is captured before the injury penalty (`src/btl/battle_setup.c:184-201`), so passing a threshold by training or items skips the message, which a player can use as a workaround [inferred].

`tools/verify_newmap.py fight --brains N` sets up a crossing. Battle Stat Gain makes it likelier, and so does the repeatable glade boss: with Brains 400 against a partner at 699, the first +1 roll is (400*10*100)/(699*10) = 57 % per win (`src/main/battle_ui.c:158-161`), and a miss gets a second roll from combat counters (:183-190).

**The fix** is Battle End Freeze Fix: `end-box-fix` in `dw.vanilla.qol`, built in `tools/gen_qol_mods.py`. It is the one feature on by default, and a player can untick it. On 1.5 the `dw15` feature makes the same writes itself, because those sectors belong to its delta, so there it cannot be turned off. Five writes:

| Where | Stock | Now | Why |
|---|---|---|---|
| `BTL_REL.BIN` 0x80062D58 | `addi v0,v0,4` | `addi v0,v0,2` | The message has 2 rows |
| `BTL_REL.BIN` 0x80062EC8 | `addiu at,zero,0x30` | `addiu at,zero,0` | The reader stops at the end of the text, and digits draw |
| `BTL_REL.BIN` 0x80072FC2 | `Consumption Bonus!` | `Cost Bonus!#R` | The stock line runs past the box's 156 pixels, so it shows `MP Consumption Bonu`, and it has no row break |
| `BTL_REL.BIN` 0x80072FE2 | NUL | space | `reduced by10` needs its space |
| EXE 0x8013475C | `%!#W` | ` pct!#W` | The USA font has no `%` |

The box now reads `MP Cost Bonus!` and `reduced by 10 pct!`. Stopping on NUL cannot strand another message: on the disc, the drop, injury, command and move messages all have exactly the row breaks they count.

The USA font has 79 glyphs (`CHAR_TO_GLYPH_TABLE` 0x801307E0). `drawGlyph` draws any code it does not find with the last one, a triangle, which is what the garbage rows above are. In ASCII it can draw only letters, digits, space and `! + , - . : ; = ? \` [disc].

Tested in the game [run], with the win's text read from memory:

| Disc | Brains going in | Other messages | Result |
|---|---|---|---|
| Stock | 699, 998 | Drop message first | Finished, control back |
| Stock | 799, 899 | None | Finished, control back |
| Stock | Not near a threshold | None, and a drop alone | Finished, control back |
| 1.5, before the fix was built in | 799 | None | Froze on `MP Consumption Bonu`: the control |
| 1.5 | 699, 799, 899, 998 | None | Finished, control back |
| 1.5 | 799 | A learned move after it | Finished, control back |

Stock runs are `fight --brains N [--drops]` in `tools/verify_newmap.py`; `--no-end-fix` brings the freeze back. 1.5 runs were `tools/verify_endfix15.py N` (retired), a win against a wild Digimon on DGHA01. Horizon lists this bug as fixed by its patch 0094 [Horizon].

### 12.2 Confirmed in code

| Bug | How it works | Status | Matters to the port's mods |
|---|---|---|---|
| **End-box freeze** | See 12.1: one row break against an expected 4, and a reader that halts on the digit `0`. | code, disc, [run] | Yes. Battle End Freeze Fix handles it, on by default. |
| **Jukebox title overflow** | `padWithSpaces` loops until its count is exactly 0 (`src/main/script_common.c:2919-2940`). At width 12 a title over 25 bytes makes the count negative, so it writes spaces until the counter wraps. Disc: 10 of 63 titles are over 25 bytes (tracks 0, 1, 14, 21, 22, 23, 24, 41, 51, 53). The freeze needs such a row to scroll into view [inferred]. | code, disc; a negative count stops the game [run] | Fixed by Jukebox Freeze Fix (`jukebox-fix`, on by default): `bne a2,zero` at 0x800FF54C becomes `bgtz a2`, the `used > 0` guard, cleaner than the EU guard at `src/main/script_common.c:2922-2925`, which skips unwritten bytes. The jukebox menu itself was not reached: `tools/verify_bugfixes.py jukebox` drives the same function from the NEW GAME naming screen (`updateNamingPreview` pads the name to 6 with it, `src/shop/script_menu.c:3010-3013`) with a 16-byte name, count -2. Stock [run]: the guest frame counter stood still for 5 s and the preview row held spaces running on past the name and the row. Fixed [run]: about 600 frames in 5 s, and the row ends with its terminator right after the name. Titles 22 and 24 (55 and 56 bytes) would still overrun the 64-byte row by about 4 bytes; the fix does not change that [inferred]. |
| **Tech wipe on losing all lives** | `unlearnMove` builds a uint16 mask, so the AND clears bits 16-31 of the 32-bit word on every call (`src/main/utils2.c:519-540`). Forgetting a move in word 0 wipes ids 16-31; one in word 1 wipes ids 48-57. Only the chosen move's equipped slot is cleared. Disc: EXE 0x800E67A0-0x800E67D8 agrees, and script 212's section 0x49 calls the routine (`64 2F`). | code, disc, [run] | Fixed by Lost Techniques Fix (`tech-wipe-fix`, on by default): six writes in `unlearnMove` (0x800E674C-0x800E67A8) build a 32-bit mask of the move's bit, or both bits of a pair, and AND with its complement. Run with lives 1, Tamer level 0 and a lost fight on DGHA01 (`tools/verify_bugfixes.py techwipe [--set pairs] [--off]`) [run]: stock, moves 1-3 and 16-19 known, the game picked 16 and all of 16-19 went; moves 44, 48, 50, 55, 57 known, it picked 57 and 48, 50, 55 and 57 went. Fixed: moves 1-3 and 16-19, it picked 19 and only 19 went; 44, 48, 50, 55, 57, it picked 44, then 48, then 44 in three runs and each time 44 and 48 both went and nothing else; 50, 55, 57, it picked 55 and 55 and 57 went, 50 stayed. Who it hits: a rebirth after all lives are lost, on every species, when `lostAllLives` picks a move at all. It picks (10 - Tamer level)*2 % of the known moves, rounded, so none at Tamer level 10 (`src/main/script_common.c:2485-2494`). No Death is no guard: it patches only `tickDeathCondition`, and a last-life battle loss jumps to 0x4DE without it (`src/main/script_interp.c:1919-1926`). Moves 44/48 and 55/57 are learned in pairs, so a fix must clear both bits. |
| **Sleep heal wraps HP negative** | Sleeping at the wake hour counts 24 hours, 25 if MINUTE > 0 (`src/main/partner_impl.c:1341-1347`). The int16 sum can wrap past the `>= maxHP` clamp (:1362-1378). Level 3+ with no multiplier cannot wrap: at 9999 max HP the heal tops out at 21880. Rest pillow (item 0x22) or a liked area (`partnerAreaResponse` 1) multiply by 1.2 each (:1351-1355): one wraps from full HP at about 9046 max HP, both at about 7908. MP has the same sum. | code, computed, [run] | Fixed by Sleep Healing Fix (`sleep-heal-fix`, on by default): the HP and MP clamps (0x800A6FEC, 0x800A700C) re-read the sum with `lhu`, so a wrapped sum counts as 32768 or more and is clamped. Run [run] (`tools/verify_bugfixes.py sleep [--off]`): 9999 max and current HP and MP, a Rest Pillow, 8 hours' usual sleep, a 24-hour sleep in an area with response 0. Stock ended on -29261 HP and -29261 MP; fixed on 9999 and 9999. Who it hits: partners with max HP near those values [inferred]. Save Anywhere does not remove sleep. |
| **Sticky evolution-item flag** | `HAS_USED_EVOITEM` (0x80134E52) is set by every evolution item that passes the level check, stock items 71-114 included (`src/main/item.c:2205-2211`). The only clear is in `initializeStatusObjects` (`src/main/partner_impl.c:416-427`), called once at boot (`src/main/main.c:3408`), so it survives rebirth until the game is reset. While set it blocks natural stat gains, Tamer levels, the +96 hour Ultimate bonus and `EVL_scaleBaseStats` (`src/evl/evl.c:1362,1415,1497`). | code, disc, [run] | Fixed by Evolution Item Fix (`evo-item-fix`, on by default): `EVL_REL.BIN` 0x80063AF0, the delay slot of `EVL_applyEvolution`'s last branch, becomes `sb zero,-27866(gp)`, the address the function reads the flag from, so the flag clears after its last check and the item's own evolution still skips its gains. `dw_roster.c` also clears it when the roster is on. On 1.5, `dw15` makes the same write. Run [run] (`tools/verify_bugfixes.py evoitem [--off]`, flag set to 1 as `handleEvoItems` leaves it, then two evolutions to MetalGreymon from 100 per stat and 1000 HP and MP): both runs skipped the first evolution's gains; stock kept the flag at 1 and the second evolution changed nothing, fixed cleared it and the second raised the stats to 300 and HP and MP to 3000. |
| **Leaving Sukamon ignores gains** | From Sukamon every target takes the backup branch (`src/evl/evl.c:1357-1360,1508-1516`): stat = backup + (current - backup/2)/2, with no `EVOLUTION_STATS_GAINS` and no Tamer level. With `HAS_USED_EVOITEM` set nothing changes at all. Backups are written only on the virus-bar path (`src/main/partner_impl.c:2128-2143`), so other routes in use stale values [inferred]. | code; [not run] | Yes. The restored MetalEtemon gets pre-Sukamon stats plus half of what Sukamon trained, never its authored gains (`tools/gen_roster_mod.py:161-163`). The +96 hour bonus still applies. |
| **Attack that only animates** | A species missing from a move's EFE list plays the animation, then the effect script aborts (`src/btl/battle_effect.c:4660-4678`). MP is charged first and no attack object exists, so it cannot hit [inferred]. Disc: `DIGIMON_DATA[76].moves[0]` at 0x8012DE47 is Spit Fire (2), whose one list lacks 76, and a new form starts on its lowest-power candidate in its special's range (`src/evl/evl.c:1434-1455`). Writing 1 there fixes Tankmon: Prominence Beam (1, power 444) is on its list and out-powers Red Inferno (3, power 210), so the pick falls to Red Inferno. This row used to say ToyAgumon (84) `moves[7]`, Pepper Breath (59), was also broken, with list [3, 31]; the list on the disc is [84, 3, 31], so it is usable and nothing is changed for it. Every slot of every roster species passes the check below (the list finder also returns a spurious second list for Charm Perfume and the Sukamon throws, so seven (species, move) pairs are allow-listed in `SPURIOUS_LIST`, and every other slot must be on every list). | code, disc; the starting move is [run] (Tankmon evolved by the game: animation 0x2F with the byte at 1, 0x2E with it put back to 2, `tools/verify_roster_moves.py`; on 1.5 the byte reads 1 at 0x801F5293). That the old move cannot hit is still [inferred]: in a wild fight the foes' HP fell with it too (1800 to 281 in 40 s), but it also falls with a partner whose moves are all empty, so HP does not tell. Red Inferno killed both foes in 12 s | Yes: Tankmon is a roster species. `MOVE_FIXES` in `tools/gen_roster_mod.py` writes the byte (`tools/gen_roster_dw15.py` at 1.5's table), and every generator run asserts that each non-empty raw `DIGIMON_DATA.moves` slot of every roster species is on its EFE list, the field the EFE load uses (`src/main/btl.c:469`). |
| **Evolution score leak** | The Rookie and Champion choosers reset `statTotal` and `statCount` only when a candidate wins (`src/main/evolution.c:773-778,838-843`), so a loser after a winner carries its mean and count into the next candidate. Vicen's case: Kokatorimon's 216 becomes (103+216)/4 = 79 [Vice]. | code; [not run] | Yes. Roster grafts and Evolution Unbound add qualifiers, so slot order changes results. `tools/verify_roster_evolution.py:39-44` knows this. |
| **Battles burn life without progress** | `advanceBattleTime` adds 20 minutes once per battle on every outcome and takes lifetime only when that crosses an hour (`src/main/tamer.c:885-965`). Unlike the normal clock (`src/main/clock.c:136-162`) it never adds evoTimer or age, and skips the daily reset and month-end checks. | code; [not run] | Yes for repeat fights such as the glade boss. No Lifespan Loss from Battles does not cover it: that option patches `tamerTickBattleLostLife` (0x800AAE44), not this function (0x800ABCCC). |
| **Hunger skipped after a time jump** | The non-JP branch of `setFoodTimer` takes any later table time with no upper bound (`src/main/partner_impl.c:699-711`). Hand trace: times 2, 6, 10, 14, 18, 22 with old next 18 at hour 1 give next 22, so 21 hours until hungry. Level 3+ only. | code, hand trace; [not run] | Care balance for every species; keep it in mind when testing raise rows. |
| **Selection cancel can run data** | Triangle jumps to `endPointer` unless trigger 0x31 is set (`src/main/script_textbox.c:243-258`); `endPointer` is the end of the text plus 2 bytes (:1040-1041). In a `CALL_ROUTINE` menu Triangle picks the last option instead. Disc: of 327 traced selections, 304 follow the text with `12 00` and a cancel path, and 23 have no filler, so Triangle lands 2 bytes into the next op unless 0x31 guards it. Instant tournament wins are reported [Vice]. Piximon's Training Manual sale overwrites prosperity and the tournament day and cup [Horizon]. | code, disc; exploits are claims | Yes for authoring. Rule for any new selection: text, `12 00`, cancel code. `boss_script` has no selection today. |
| **Move-to softlock** | `tickEntityMoveTo` and `tickEntityMoveToAxis` truncate delta = (target-pos)/duration (`src/main/tamer.c:1134-1175,1216-1238`). A target on the positive side by less than the duration gets delta 0 and never finishes; the negative side snaps at once. X and Z are judged separately. Duration 0 divides by zero, but the compiled code does not trap and MIPS gives -1 or +1, so it snaps [inferred]. | code, disc; [not run] | Authored scripts: keep each positive distance at least the duration. |
| **180 degree look-at softlock** | `rotateEntity` has no branch for equal differences (`src/main/overworld.c:1503-1546`), so an exact 2048 offset never finishes. A script hangs only if it waits on that slot with op 0x4A; NPC tracking self-heals. The first `SET_DIALOG_OWNER` of a talk section queues a mutual look-at (`src/main/script_interp.c:2741-2747`), so a script can meet this without writing a look-at. | code; [not run] | Authored scripts: no `4A FF` in a talk section. `boss_script` has no 0x4A wait, so it is safe as built. |
| **Chase radius is not a circle** | The radius test compares dx+dz, unsquared and signed, with (range*6/10)^2 (`src/main/overworld.c:1454-1459`). dx+dz stays near 20000 at most, so any trackingRange of 237 or more passes everywhere; below that it is a half-plane. Stock barely uses it: one record of mode 16. | code, disc; [not run] | Do not give a new NPC follow modes 6, 7, 8, 9, 15, 16, 17 or 18 expecting a circle. |
| **Cup bracket sprites** | The sheet comes from type/64 and the cell from type-1 (`src/std/std_main.c:3363-3367`), so type 64 draws sheet 1 cell 63, which is empty; its portrait is sheet 0 cell 63 (15.5). The partner's own type enters this table (:3472); opponents 63-65 are swapped out (15.2). `STD_DIGIMON_SPRITE_CLUT` and `STD_BRACKET_PROJECTILE_ICONS` have 112 rows, so types 112 and up read past both. Disc: 112 has a portrait (cell 47), 113 and up none. | code, disc; [run: Gigadramon with no mods drew sheet 1 cell 63, `tools/verify_cups.py --partner 64`] | Yes, fixed in the Expanded Roster (INTERNALS 4.1 "Cup bracket"); with it every roster species can enter a cup (15.3). The versus screens have the same kind of bug: their portrait comes from type-3 on a sheet of types 3..65 plus Machinedramon, with 68-entry palette tables (`src/vs/vs_scene.c:1344`, `src/vs/vs_select.c:797`), so 66 and up show another portrait and read past the tables; the type-115 special case reads `[115]` too. A partner reaches versus mode through the Save Machine's battle registration (15.6). [run: with no mods, a card holding 105, 112, 68 and 113 drew them from palette bytes 105, 112, 68 and 113 of the 68-entry table, and the stock 115 reads byte 115, `tools/verify_versus.py`; the roster's remap and its saves keep every read in the table, 15.6] |
| **Slot machine blocks triples** | At assist 0 the third reel is pushed 1 or 2 steps off a would-be triple (`src/trn/trn_slots.c:333-343`). Disc: on that reel a symbol repeats at distance 3 or more, so a triple is impossible. Assist 1 also pushes off 7-7-7 (:361-362), so triple sevens need assist 2, one roll in ten. A loss still pays 5. TRN2 was not checked. | code, disc; [not run] | Lucky Reels and Perfect Training route around it. |
| **Evolution item accepted, nothing happens** | `partnerWillRefuseItem` refuses only same level, level+2 and level-1 (`src/main/partner_impl.c:1460-1467`), so Fresh accepts Champion and Ultimate items, and In-Training accepts Ultimate items. `handleEvoItems` then returns (`src/main/item.c:2205-2208`). Vicen says the item is lost [Vice], but that return comes before `removeTamerItem` at :2212, so check first. | code; [not run] | Low. The port treats only items 125-127. |
| **Omni Disk skips the battle limit** | Case 0x12 adds a flat 20 to Off, Def and Speed without the start-plus-30 % limit (`src/main/main.c:4372-4374`); 999 still holds through `BTL_buffStats`. A later capped disk computes limit minus stat, which is negative, so it lowers the stat (:4328-4352). | code; [not run] | Low. Battle item only. |
| **Valid scold uses an unset value** | With `ITEM_SCOLD_FLAG` 1 the happiness delta is never assigned, then added (`src/main/partner_impl.c:1126-1128,1147`). The leftover register acts as +3 [Vice]. | code; value [Vice] | Low. |
| **`REDUCE_MERIT` sets, not reduces** | The op stores minus the value and clamps to 0, so merit always ends at 0 (`src/main/script_interp.c:1173-1179`). No original script uses it [Horizon]. | code; [not run] | Avoid op 0x33 in authored scripts. |
| **Post-battle tiredness division** | `(diff / base.mp) * 10` is integer division (`src/main/partner_impl.c:2053`; the decomp's comment flags it), so the extra +10 tiredness comes only at exactly 0 MP. | code; [not run] | Low. |
| **Daily card roll allows duplicates** | The duplicate check compares `smth[i]`, not `smth[j]` (`src/main/script_common.c:1418-1422`). | code; [not run] | No. |
| **Save title leftovers** | `_strncpy` stops at NUL without padding or terminating, and the USA writer rewrites only the first bytes of the title before it (`src/main/main_menu.c:3609-3617,4962-4976`), so an old name's tail stays. Horizon also lists it, as patch 0050 [Horizon]. | code; [not run] | Cosmetic. dw.content's save remap rewrites the save buffer but not this title. |
| **Backdrop row test** | `updateTileRow` tests `tiles[base+i]` but loads `tiles[i+base+start]` (`src/main/map.c:5220-5227`), so a -1 tile blanks the wrong slot. | code; [not run] | INTERNALS 3.2 already says to avoid -1 slots. |
| **Move pick can run off the table** | If every usable slot has weight 0 the loop ends at i=4 and reads past `moves[]` (`src/btl/battle_main.c:3857-3873`). | code; [not run] | Authored records: keep one usable slot weighted. |
| **Missing section is a NULL script** | Only section 0xFE is null-checked; talk sections, a 0x7B section and `JUMP_TO_FILE` targets are not (`src/main/script_interp.c:2253-2255,2711`). | code; [not run] | Authored maps: ship every section a tile or record names. |
| **Stock buffers spill** | Boot rounds `MAPHEAD.SCN` up to 0x6800 B into a 0x61A8 buffer, spilling 0x658 B into `SCRIPT_OFFSET_TABLE`, harmless because that is read next (`src/main/script_interp.c:2203-2204`) [inferred]. Disc: the TFS files of MAYO01_2, TWNA02 (494,208 B) and MIST02 (493,696 B) round to 242 sectors, about 2 KB into `TEXTURE_BUFFER`. One stock map has 186 sprite definitions against 180 slots [Horizon]. | code, disc; effects [inferred] | Keep the generator's 0x78800 and 0x61A8 caps: stock getting away with this is no licence. |
| **Evolution shatter overruns its scratch** | When a partner evolves, EVL breaks the OLD model into shards: per bone, at most 30 shard sets, `EVL_buildShardSet` writes 6 bytes per vertex and per leading textured face centre, with no bound, from `EVL_D_80066274`, a 5,436-byte array followed by the flash buffer and the bone-order table the shatter reads next, so an overrun feeds garbage bone ids back in and cascades (`src/evl/evl.c:1001-1115,1300-1325`, `src/evl/evl_bss_us.c:693`). Disc models: stock partners need at most 5,292 B (type 60); Machinedramon 8,514 B, Guardromon 5,550 B. Type 114 evolving out (virus path to Sukamon, and a forced evolution to Gotsumon) halted the port: the write ran from 0x80066274 through 0x8009169B, over the EXE's first page (writer pc 0x80061E7C in the write trace), and a kernel callback then dispatched into it (addr 0x80090CEC, ra 0x293C). Guardromon unfixed ran 114 B into the flash buffer (pointer 0x80067822) and completed. | code, disc, [run 2026-11-14: `verify_roster_battles.py suka`] | Yes. The roster moves the scratch to its arena (0x9F005100, 0x2F00 B), after which three 114 -> Sukamon evolutions completed with the pointer at 0x9F007242 (`docs/INTERNALS.md` section 9). 1.5 bounds the shatter itself (its EVL jumps to 0x801F9160, which moves an overflowing shard set to 0x80050000 or skips it): a roster-15 Guardromon evolving out wrote nothing past the array [run, twice]. |
| **A box opened twice leaks its object** | `isUIBoxAvailable` answers yes when the box is already open (state 1), not only when it is closed (`src/main/game_menu.c:1847-1858`), and the pickup, chest and award states open box 1 through it (`src/main/tamer.c:1428-1440,1528-1546,1798-1812`). A second `createAnimatedUIBox` on an open box adds a second world object (0x1A4, id); each close removes one, and the survivor draws the box with its last render callback for good, because `renderUIBoxAnimated` passes state 0 to `renderUIBoxStatic` (`src/main/ui.c:120-137,216-256`). Reaching it needs the box's own tamer state (7, 14 or 20) ended without its close. No stock path does that: those states stop the player, and the award also stops game time and parks the partner [inferred]. A forced map change does it, which is how a test met it (INTERNALS section 9): a medal box cut off by a warp, then a win, whose `renderBitBox` stayed live after the field reloaded over the battle overlay. | code, [run: harness warp only] | Yes for tools and mods: never force tamer state 5, or any other state change, while the tamer is in state 7, 14 or 20. `Game.warp` closes such a box first. |

### 12.3 Claims only, not checked here

| Bug | Report | Matters to the port's mods |
|---|---|---|
| **Machinedramon and All Range Beam crashes** | A partner Machinedramon can crash when a battle pulls in all four Digimon in a room (Beetle Land, first room of Mt. Infinity), All Range Beam can crash three-Digimon battles, and evolving Machinedramon to Sukamon crashes [Vice]. **The evolution crash is real and root-caused**: any evolution out of Machinedramon overruns EVL's shard scratch (12.2, "Evolution shatter"). **The battle crashes were not reproduced** [run 2026-11-14, `tools/verify_roster_battles.py beam --three`]: roster partner Machinedramon (type 114) with All Range Beam in all three normal slots fought 7 battles against 3 enemies, the battle cap (`src/main/btl.c:256-300`): 4 in room 166 (MGEN01, Mt. Infinity's first room; Digimon 108, 108, 88) and 3 in room 105 (BETL01, Beetle Land; 74, 111, 111), 32 casts in all, every one ending with the player in control on the room. The groups were named through pstats 0xFA-0xFD, the inputs of a scripted group fight; the rooms' own pull-in caught one enemy in the three tries read. Not covered: a room's fourth Digimon in the same battle (the cap is 3), and repeat fights after a room is spent (its Digimon do not come back; naming the beaten ones gave a fight they never fell in, ended as a loss, twice, cause not found). | Yes. Evolution: fixed in the roster (12.2). Battles: not reproduced in 7; the move is kept. Vice removes the move and blocks the evolution. |
| **BlueMeramon and ClearAgumon never fight** | Their dialogue overruns the battle command [Vice]. | No mod depends on it. The decoder in `tools/scan_trigger_ids.py` could confirm it. |
| **Digitamamon restaurant** | A failed hunger check falls into the meal check, so you can eat when not hungry [Vice]. | No. |
| **Jijimon prosperity at 100** | The medal step is nested in the Tamer-level step, so Tamer level 10 exits before the medal [Vice]. | No. |
| **Mojyamon drift** | His dance moves him forward without returning [Vice]. | Cosmetic. |
| **Missing text** | A stray `00 00` inside script text ends it early, as in Myotismon's SkullGreymon line [Vice]. | Authored text must not contain it. |
| **Bank, recycling shop, schedule and Brains-tech text** | Scrolling the bank wipes the bag text, the recycling shop uses the wrong format, schedule rows starting with a space shift, and the learned-tech box clips [Vice]. | Cosmetic. |
| **Shop and flatten odds and ends** | Shogun Gekomon shop memory leak, merit cap compare, black box after shopping, and an enemy left untouchable when the partner revives during its flatten, the last only suspected [Vice]. | None known. |
| **GPU primitive after every cup** | A self-linked primitive after each cup, patch 0023 [Horizon]. | Not seen in the port: a win and a loss in one session, and runs with Widescreen and Smooth 60 FPS, each returned to the lobby with the game running [run: `tools/verify_cups.py`]. The primitive itself was not looked for. |
| **Status page happiness label** | The label reads the wrong texture columns, patch 0220 [Horizon]. | Cosmetic. |
| **Gabumon ambush crash** | A GPU packet overflow from the banner with a fourth NPC, plus an effect-context race, reproduced under a forced layout and not proven as the original report [Horizon]. | Limit NPC counts on new maps. |
| **Care edge cases** | Lifetime has no upper clamp and wraps at 32767; the sickness roll is uint8 and wraps, by Horizon's own inference; bedtime ignores `sleepyMinute` [Horizon]. | Check against the code with item 6 in 14.1. |
| **Item-drop softlock (issue 35)** | Unresolved, and PGXP was the only lead, so it is not a known game bug [Vice]. | No. |

### 12.4 Checked and not bugs

- **Stale pstat 0xFA after a lost fight.** Two studies raised it and it does not hold. Disc: MAPHEAD 0x5FD6-0x6033 exits only to sections 0x47, 0x48 and 0x49; scripts 165 and 178 jump those to script 212, which writes pstat 0xFA = 0. Scripted fights cannot be fled, because trigger 1 is set. No guard is needed.
- **A second `LOAD_DIGIMON` in a talk always hangs.** Refuted: stock runs two in one dialogue section (scripts 43 and 123). Horizon's pages disagree with each other and the cause of its hangs is unknown, so loading in setup stays the safe rule.
- **An on-screen flee point hangs the win.** Refuted: the point is read once to set a facing (`src/btl/battle_main.c:951-953`), and the enemy walks on by root motion with no collision check until it is off screen. A hang needs an anim 0x24 with no forward motion [inferred].
- **The end box reads until memory runs out and crashes.** Not what the code does; see 12.1.
- **Omni Disk has no cap.** 999 still holds; only the per-battle limit is skipped.

## 13. What other projects know

### 13.1 The projects

| Project | What it is | How it is built | Use to a static recompile |
|---|---|---|---|
| dw_decomp | C decompilation for six disc versions (`Makefile:7`), meant to match byte for byte. | CodeWarrior and splat-style yaml. | The primary reference. Never linked in: the port translates the player's own EXE. |
| dw1horizon | Fan mod with a new story, languages, species and screens, and the most complete public format docs found: script assembler, MAP/TFS tool, model, sound and font tools, RAM, VRAM and SPU maps. | The decomp at `83f99c5` plus a linear C patch series (352 patches at v0.0.6), compiled with GCC into a new EXE. The whole disc is rebuilt; a patcher replays it on the player's own discs, checking each file by SHA-1. Story source compiles to DWS and DG.SCN [Horizon]. | Formats, offline tools and ideas, not the engine. Its engine symbols, RAM addresses and overlay layouts belong to one patch series [Horizon]. |
| Vice (Dw1DataAndPatches) | One person's NTSC-U code notes, about 30 small asm patches for stock bugs, the Vice hack on top of them, and a seeded randomizer [Vice]. | Hand asm on the stock EXE. A Godot 4 C# installer applies PPF3 files and byte writes to a raw BIN copy, with no hash and no compare before writing [Vice]. | Facts and bug reports only, since no licence is shown. |
| DW1-Code | Readable, non-compilable pseudo-C plus `memoryMap.txt`. Its README calls it outdated and points to dw_decomp. | Not built. | Superseded for code. `memoryMap.txt` was not opened. |
| DW1-SydPatches | A C++ reimplementation injected piece by piece into the US game, aimed at bug fixes and modding. Its README says it is not ready for the public. | Extract from a US ROM, then rebuild to a patched bin and cue. | Needs a rebuild. Its fixes were not read. |
| Digimon World 1.5 | Capablemite's fan mod, Test Build 1.3.1: new Digimon lines, eggs and special attacks. | A BPS delta. 20 files change; its EXE grows to 0xB9000 B of text with entry 0x80135000, and about 11 MB of new sectors belong to no file. | Already runs as a toggle (INTERNALS 4.4). Not studied for game facts. |

### 13.2 Usable with no rebuilt code

The port translates the stock EXE ahead of time. It can change data, apply guarded equal-length byte patches, overlay disc sectors, and hook or replace functions from a plugin (INTERNALS 2). So anything that is data on stock code, or an offline tool, carries over.

| Item | Where | State |
|---|---|---|
| Format facts: MAP, TFS, entities, sprites, DG, MAPHEAD, text, MMD, VAB, SEQ | Horizon `docs/reference/`, `docs/mods/` | Agree with the decomp where other sections cite them. For stock opcodes cite `include/dw/script.h`, not Horizon: its IF kind 0x28, sub-values 6 and 7, and ops 0x80-0x9F are mod-only. |
| `MMM.DAT` as free disc space | Horizon `docs/reference/disc.md`, `tools/dwmap.py` (`mmm`, `file-entry`) | Disc: LBA 148668, 13,500 all-zero Form 1 sectors, named only in table row 817. A `disc_user` overlay applies there [run 2026-11-11]. Moving a map takes four location patches, not two: skip the two ISO records and 21:9 shows black edges (INTERNALS 3.2); a new name needs none of them (INTERNALS 3.3). |
| DG script rows 223 and up | `src/main/script_interp.c:647-668,2204,2783-2815` | No bounds check, so a row can point into `MMM.DAT` [run 2026-11-11, row 223]. Sizes must be whole sectors, a row needs `table[N]` and `table[N+1]`, `table[222]` must not change, and guards must expect stale ASCII from 223 on. `tools/scan_trigger_ids.py` stops at row 222 and would not audit them. No package uses them since plan 3: the factory's scripts came from the `getScript` hook (2.3), and since Part 8 Phase B from its map folder. |
| More file names | Scan of the decomp and all `*_REL.BIN` | 25 rows have no `lookupFileTable` consumer; with MGEN17's two that is 27 rows, or 13 new map names [inferred]. Overlay rows are not free (`src/main/utils2.c:382`). |
| Relayout of existing rows | Horizon `tools/build-disc.py --relayout` | Rewriting table sectors and sizes, plus ISO records for `CdSearchFile` users, is data on stock code. Only rows past 819 need a rebuilt table. |
| Script assembler | Horizon `tools/dws/bytecode/` | `dis`, `asm`, `check`, `libres`, offline. Not standalone: it imports Horizon's tools package. 105 stock ops and 32 of its own. Byte-exact on all 222 scripts plus MAPHEAD [Horizon]. |
| Story language at its `original` target | Horizon `docs/mods/dws.md` | Emits only stock opcodes; ids above 255 are an error [Horizon]. |
| Map checkers | Horizon `tools/dwmap.py`, `tools/maps/reach.py` | `dump` and `roundtrip` give an independent parse of generated maps, lossless on all 242 stock maps [Horizon]. `reach.py` finds unreachable areas and trap tiles before any run [Horizon]. |
| Model and sound tools | Horizon `tools/mmd.py`, `tools/sound.py` | Offline. MMD byte round trip 178/178 and glTF 177/178 are its reports [Horizon]. Same-size sound chunks fit `disc_user` overlays [inferred]. |
| Literal gate | Horizon `tools/patcher/literal_gate.py` | Fails on any 16-byte match with the disc [Horizon]. Not a cheap add: `glade.map` shares structural runs with all 242 stock maps, and `LIGHTS` deliberately copies MAYO03's 72 bytes. It needs a low-entropy filter and a declared exception. |
| Bug mechanisms | Vicen's wiki and `.asm` patches | Learn the mechanism, write the fix. A guarded byte patch or `mod_function_replace_funcs`, never both on one function (INTERNALS 2.2). Overlay fixes must be disc patches (INTERNALS 1). |

### 13.3 Needs a rebuilt executable

| Feature | Why stock code cannot do it |
|---|---|
| Screens 255 and up (`SCRN.DAT`) | The row table has 255 entries and the screen variable is one byte (`src/main/map.c:458,2792`). |
| File rows past 819 (`NEW_FILES`) | The table address is fixed and other data follows it (`src/main/file.c:21`). `lookupFileTable` could be replaced from a plugin instead (INTERNALS 2.2). |
| Opcodes 0x80-0x9F | Stock marks the script paused and leaves, so the section just ends (`src/main/script_interp.c:604-619,634-642`). |
| Species 180 and up (`DIGI.DAT`) | `loadMMD` rejects types of 0xB4 and above (`src/main/model.c:3369`). |
| Indexed sound and new fonts | Stock fonts run 1 to 0x21 by fixed stride (`src/main/sound.c:755`). |
| TFS streaming, more than 30 tiles | 30 tiles with 3 CLUTs is what fits the load window; Horizon reaches 35 only with its streaming patches [Horizon]. |
| Extra glyphs (F040 and up), font b, a smaller GCC build | All are compiled changes to the EXE [Horizon]. |
| DW1-SydPatches as a whole | It replaces game code with its own build. |

### 13.4 Before copying their numbers

- Horizon's combat and care pages describe the mod unless marked: its 2.0/1.0/0.2 element chart, 150 % bits, raised caps and 408 hour lifetime are not stock. Its heap and BSS figures are for its GCC build [Horizon].
- Horizon's docs disagree with each other or the disc on: where `MMM.DAT` ends (last sector is 162167), MAPHEAD sections (281 on the disc, not 282), how overlays load (only the async path uses `CdSearchFile`), which way rotation 0 faces, and the SEQ buffer (`src/main/sound.c` uses 0x5800).
- Vicen's 8-digit offsets are raw BIN positions: sector = raw/2352, byte = raw%2352-24, and for the EXE vaddr = 0x80090000 + (sector-148338)*2048 + byte. Overlays need their own LBA and base.
- His 0x14D19A84-0x14D19E6C offsets describe code Vice rewrote: on a stock disc they fall inside `getChampionEvolutionTarget`. His type lists start at type 1, so 0x14D6BEB6 is `ORIGINAL_DIGIMON_TYPES`+2.

### 13.5 Ideas worth borrowing

- **A small stock-fixes package, written from scratch:** jukebox guard, `rotateEntity` equal case, move-to zero delta, `unlearnMove` with a 32-bit mask that keeps the slot clear, sleep clamp. `mod_function_replace_funcs` suits these. Mechanisms: https://github.com/Vicen04/Dw1DataAndPatches/wiki/Bugs,-glitches,-exploits-and-improvements.
- **Clear `HAS_USED_EVOITEM` outside the roster,** so stock items are covered. Vicen's store in EVL's last delay slot at 0x80063AF0 shows a VBlank callback is not the only place [Vice].
- **A generator assert on EFE lists,** finishers included, against raw `DIGIMON_DATA.moves` and `ORIGINAL_DIGIMON_TYPES` (`src/btl/battle_effect.c:4660-4678`). A species' row must be -1 or a type on every list of its moves, and the type must be 176 or lower, because `getOriginalType` returns -1 above 0xB0.
- **A test matrix from Vicen's reports:** Machinedramon evolving out and virus bar to Sukamon, four-Digimon rooms, All Range Beam with three Digimon, a new-species partner in a cup. Issues 22 and 3.
- **Put new maps in `MMM.DAT`,** with all 30 tiles and each map's own DG row. Prove it with `tools/verify_newmap.py --map glade` and the `--wide` fight before editing INTERNALS. Horizon `docs/reference/disc.md`.
- **Generate DG bytes from source,** with a real disassembler in `tools/`. The opcode table comes from `include/dw/script.h` (MIT); Horizon's assembler can run offline with its notice.
- **A reachability check and arrival rules in the generator:** 10-unit lattice, one component, arrival not on or beside its own exit, warp y = 0, wild Digimon beyond tracking range + 300 [Horizon]. Horizon `tools/maps/reach.py`, `docs/mods/new-maps.md`.
- **Build boss text from `CHAR_TO_GLYPH_TABLE`** (`src/main/font.c:1391-1401`) and refuse anything outside it, so apostrophes and hyphens work. `boss_script` today only asserts letters, digits, space and `.!?`, which is what keeps symbols from drawing triangles.
- **Data-only map features:** animated or blended sprites and a region word (Horizon `docs/mods/maps.md`, `docs/reference/liked-regions.md`), press-to-inspect tiles 80-109 (`src/main/tamer.c:707-712`), changing walls with op 0x7C (`src/main/script_interp.c:2158-2164`).
- **Measure difficulty in real fights:** stats forced at setup, nothing else forced, repeated runs, HP lost rather than animations seen. Horizon `HARD-DIFFICULTY.md`, `docs/investigations/battle-hits.md`.
- **A one-time identity for a boss:** a Fight / Not now prompt, a win flag, a chest with its own flag. Horizon `story/mods/what-the-island-forgot/arcs/infinity/infinity-engine.py`, `arcs/seam/kennel.py`. Flags must stay outside triggers 200-311 (arena pools) and 717-799 (roster raised flags).
- **Two balance rules:** a repeatable payout must not exceed what it costs to earn, and do not scale enemies to the partner. Horizon `docs/decisions.md`, `HARD-PROPOSAL.md`.
- **More bosses from extra records on stock map files,** as Vicen's `New installer/DataCheck/Bosses2.cs` reads them; his changelog also has new maps, and whether his bosses need new art is unknown [Vice]. Not free: MGEN14 and 15 hold collision where the records go, so the files must be relaid, and rows need flag 0x80. MGEN17 is a candidate again: the glade no longer lays its files over it (Part 8). His randomizer caps two-group areas at a combined model weight of 152000 [Vice].
- **Per-species tech bonus** in `RAISE_DATA` +0x0B and +0x0E, which no stock code reads (`include/dw/partner.h:6-22`). Vicen's `Hack data/Digimon World moves boost.asm`.
- **An evolution requirement viewer,** as Vice's changelog describes, built on the port's own chooser in `tools/verify_roster_evolution.py`.

## 14. What is still unknown

### 14.1 Open questions, most valuable first

| # | Question | Read |
|---|---|---|
| 1 | **What the game does as script data.** For every trigger 0-799 and pstat 0-255, what sets and tests it, from a decode and not a raw scan? What are the main chain, the zone graph, the recruit and prosperity rules, and the 57 routines? Only scripts 3, 118, 0xA5, 0xB2 and 0xB9 of 222 have been decoded. Raw scans overcount: 99 raw `1E 00 FA 01` against 45 scripted battles [Horizon]. This also settles the free trigger ranges. | Horizon `docs/reference/story-engine.md` lines 110-466, `story/base/*`, `docs/reference/world.md`; `CALL_ROUTINE` in `src/main/script_interp.c`; `src/main/script_common.c`; `include/dw/trigger.h`; DG.SCN, MAPHEAD.SCN; `tools/scan_trigger_ids.py` |
| 2 | **Where `research/` is.** Settled: the archive is lost and its citations are removed (see 14.2). | `docs/INTERNALS.md` section 10, `DEVELOPING.md` |
| 3 | **How a hit is delivered.** Answered in part, 7.11: the four tests and the per-species anchor; per-tech test counts are not tallied. Every study read the damage formula, none read delivery. Hits come from effect bytecode testing a box, radius or line. For moves 47, 33, 35, 93 and common finishers: how many attack objects, on which frame, in what shape? Can geometry miss? When is `isHit` reset? How does Your Call pick? Do fighters stay off blocked cells? The one-roll-per-attack model stands or falls on this. | `src/btl/battle_effect.c:2157-2359`, `src/main/efe.c`, `efe_table.c`, `effect_common.c`, `src/btl/battle_main.c:1324-1516`, `src/btl/command_menu.c`, `command_shout.c`, EFEDAT.EFE |
| 4 | **What fails first on a new map:** heap, battle effect heap, VRAM or SPU? How many NPCs or wild species can row 239 hold with the boss loaded? This also bears on the second-`LOAD_DIGIMON` hangs. Answered in part: one limit that is not the heap is EVL's 5,436 B shard scratch, which a large partner model overruns when it evolves out (12.2, "Evolution shatter"); All Range Beam against three enemies with partner Machinedramon completed all 7 battles counted (12.3). | Horizon `docs/reference/memory.md` lines 233-310 and 735-830, `tools/membudget.py`; `src/main/main.c:3534-3539`; `src/main/model.c:2829-2830,3299-3304,3356-3480,3580-3700` |
| 5 | **Does the `MMM.DAT` route work in the game?** One `verify_newmap --map glade` and fight `--wide` pass with the files moved and both ISO records patched. Not one of these routes has run, and the 25 free file rows are string-based only. | `psxrecomp/runtime/src/mod_runtime.cpp`, `disc_path.cpp`; `tools/gen_newmap.py` (`iso_record` and the `file table:` patches); `dw_ws_sliver.c:210-211`; `src/main/file.c` |
| 6 | **Which care numbers are stock?** The design study took them from Horizon. What are the stock rates for food, sleep, poop, discipline, happiness and sickness, and which of Horizon's values are its own changes? | `src/main/partner_impl.c` (`setFoodTimer`, `handleSleeping`, `sleepRegen`, `tickPoopingMechanic`), `src/main/partner.c`; Horizon `docs/reference/partner.md`, `content/tables/care-rules.json` |
| 7 | **Real fights with a player in them.** 7.18 has unassisted fights; none use items, commands or a charged finisher, which is how a person plays. What are real win rates then? | `tools/verify_newmap.py` `measure`; `tools/fight_sim.py`; Horizon `docs/data/hard-difficulty/live-fights.csv`, `tools/battle_audit.py`, `HARD-PROPOSAL.md` |
| 8 | **Text boxes, shops, menus, items.** How does the text box state machine run, where does `DELAY_FRAMES` count down, what are the shop rules, how do item effects and ground pickups work? NPCs and items on new maps need this. | `src/main/script_textbox.c`, `src/shop/script_menu.c`, `src/main/game_menu.c`, `inventory.c`, `main_menu.c`, `item.c`, `world_object.c`; Horizon `docs/reference/items-and-menus.md` |
| 9 | **Which of Vicen's claims are real on this disc,** and which crash the port? All of 12.3, the tournament exploit, and the Machinedramon crashes above all, since the build keeps both triggers. | Decoded DG.SCN, `src/main/script_common.c`, `src/main/tournament.c`; Vicen's wiki bug pages, issues 3 and 22, `Digimon Code/*.asm` |
| 10 | **Cutscene overlays on an authored map.** These scenes run on whatever map the player is on, then reload only sounds and the TFS. Is row 239 intact afterwards: sprite texels at x 384+, collision, palette, the 21:9 sliver? What do the overlays occupy in RAM? Only entry functions were opened. | `src/main/partner.c:776-779,808-809`; `src/evl/evl.c`; `src/dooa/dooa.c`, `src/murd/murd.c`, `src/doo2/doo2.c`, `src/eab/eab.c`, `src/endi/endi.c`, `src/dget/dget.c`, `src/mov/mov.c`; `config/us/*.yaml` |
| 11 | **Tournaments.** Mostly answered in section 15: calendar, registration, pools, unlocks, rewards and medals from the code and the disc, a Grade D win and a loss run in the port. Still open: the match AI in `STD_REL` against the field AI, the yearly cup 22 and Grade R (four-way) were not run, and what the runner-up prize branch pays per cup. | `src/std/std_main.c` (match code), `src/vs/*.c`, DG scripts 102 and 214 |
| 12 | **Training.** The gain formula, grades, gym upgrades and slots. INTERNALS says the maths was in the lost research archive (not re-checked), so it may need redoing. Answered in part: the machines and a full Offense session (states, 1200 ticks, results box) are run-proven on maps 112 and 107 for stock and roster partners, with the gains in `docs/INTERNALS.md` section 9; the formula itself was not measured, and map 78's machine did not open on the test card. | `src/trn/trn_*.c`, `src/trn2/*.c`, `src/main/script_interp.c:1684-1723`, `tools/verify_roster_training.py` |
| 13 | **What DW 1.5, SydMontague and Vicen's spreadsheets know** that these studies do not. 1.5 is local and cheap and was in no study's scope. Record each licence when opened. | `dw15-release/ANALYSIS.md`, `PLAN.md`, `disc_diff.txt` (beside this repo in the workspace); DW1-Code `memoryMap.txt`; DW1-SydPatches source; Horizon `docs/decisions.md`, `docs/mods/compatibility.md` |
| 14 | **Horizon's model and sound claims.** Do the 178/178 and 222/222 round trips reproduce? What explains 178 files against 180 types, and the libsnd overrun and loop meanings? Fonts 29-32 have no proven caller. | `src/main/model.c`, `anim.c`, `sound.c`, `sound_async.c`, `font.c`; Horizon `tools/mmd.py`, `tools/sound.py`, `docs/mods/sound.md`, `docs/mods/models.md` |
| 15 | **Fishing and curling rules,** and what makes a map fishable, which decides whether the glade's pond could ever be fished. Lowest value here: these systems are self-contained. | `src/fish/fish.c`, `fish_model.c`, `src/main/fish.c`, `src/kar/kar.c`, `src/main/kar.c`, `src/main/map.c:4092`; Horizon `docs/reference/minigames.md` |

### 14.2 The lost research archive

The `research/` archive is lost. It sat outside the repository, was not packaged, and a search of the owner's home directory did not find it. Its citations were removed on 2026-11-14. Facts that came from it are unproven until they are re-checked against the decomp or the EXE; the text marks them "lost research archive".

### 14.3 Work that exists only in the session scratch

The session's useful tools moved into `tools/`:

| Tool | What it does |
|---|---|
| `dis_script.py` | Disassembles a DG script or a MAPHEAD section from your disc. All 1834 stock sections decode with no errors |
| `dw_tables.py` | Writes the map records, species and moves as CSV under `build/tables/`. They are derived game data, so never commit them |
| `fight_sim.py` | The fight estimate in 7.17 |
| `verify_newmap.py measure` | A real fight with nothing poked (7.18) |

Left behind on purpose: a save decoder from one debugging session (9.1 has the full payload, and `verify_newmap.py` reads the fields it needs), and small disc probes for `MMM.DAT`, which take minutes to rewrite from 2.3.

### 14.4 Never exercised

The `fight` mode of `tools/verify_newmap.py` does not fight the glade boss at real numbers: it rewrites boss HP and MP and partner HP on every poll and forces boss HP to 1 to win. Its `measure` mode sets the partner's stats and then pokes nothing; 7.18 records what it found. Last-life loss, lifetime-0 loss, natural death and evolution have not run on row 239. `tools/verify_newmap.py` has no audio check. Whether a port option changes the 20-tick battle clock was not checked (`src/btl/battle_main.c:2606`).

## 15. Tournaments

The arena cups run in the `STD_REL` overlay (`src/std/`, load base 0x80052AE0), entered from the main executable's
`startTournament` (`src/main/utils2.c:577-682`); the schedule and its checks are in `DGET_REL` (`src/dget/dget.c`), the
registration clock in `src/main/tournament.c`. `VS_REL` (`src/vs/`) is the two-player versus mode, not read here. A
whole cup was played in the port, a win and a loss, on the stock disc with no mods [run 2026-11-14:
`tools/verify_cups.py`]. A citation that starts with a colon is in the file last named.

### 15.1 Where and when

- **The arena** is the Arena Lobby, map 208, or 223 once trigger 50 is set; both run DG script 168, which hands talk
  section 0x51 (Greymon at the desk) and tile section 0x36 (the waiting-room door, top left) to library script 213.
  Map 106 (script 102) holds a separate yearly cup, id 22, on day 22 [inferred from its text].
- **Calendar.** `TOURNAMENT_SCHEDULE` (`src/main/script_common.c:585`) is 30 days of up to 6 cup ids, indexed by
  `DAY % 30`. The schedule screen shows today and the next four days (`src/dget/dget.c:101-121`), each cup filtered by
  its unlock (15.3). Day 0 offers cups 0 and 1 to an early save [run].
- **Registering** (`CALL_ROUTINE 18`, `initTournamentSchedule`, `:664-741`): today's column takes entries only up to
  10:00 (`minutesOfDay() <= 600`, `:124`), tomorrow's at any time. A cup can be picked when its byte carries 0x80 (the
  partner is on its entry list) or 0x40 (on its penalty list) (`:484-495`). Picking writes trigger 37, triggers 38 and
  39 (the two reminders), pstat 2 = the day (`| 0x80` for tomorrow, cleared by the day rollover,
  `src/main/script_common.c:1432-1435`), pstat 3 = the cup and pstat 4 = the partner's species. A penalty-list partner
  also sets trigger 40. Greymon cancels on request (unsets 37) (Disc: script 213 section 0x51) [not run].
- **The day.** `updateTournamentRegistration` (`src/main/tournament.c:42-120`, every field tick) drops the entry if the
  partner's species is no longer pstat 4, shows MAPHEAD 0x4D9 ("You're entered in today's ... Tournament") once
  between 12:00 and 20:00 and once after, and MAPHEAD 0x4DA (missed) on a later day or after 23:00 [run: the 12:00
  reminder]. Walking through the door runs script 213 section 0x36: not registered, tomorrow's entry, or before 10:00
  sends the tamer back; trigger 40 with Tamer level above 0 costs a level 30 % of the time (Disc: a roll of 0..99
  at most 29) [not run]; then `CALL_ROUTINE 6`
  starts the cup. After it the clock moves on 360 minutes [run: 12:00 to 18:09] and the tamer is warped to 208 (223
  with trigger 50).

### 15.2 The cup

`startTournament` reads pstat 3, draws seven opponents (15.3), loads `STD_REL` and calls `STD_tournamentMain`
(`src/std/std_setup.c:521-616`). That swaps opponents 64, 63 and 65 for 54, 48 and 42 (`:530-539`), so Gigadramon,
Panjyamon and MetalEtemon never appear as opponents; the partner is not swapped. `STD_setupParticipants`
(`src/std/std_main.c:3464-3540`) puts the partner in a random slot of 8 (`PARTICIPANT_TYPES` 0x80135150,
`STD_PLAYER_SLOT` 0x8013514D) and decides the other pairings by a roll on the two levels (`STD_WIN_CHANCES`, 4 x 3,
`:1445`), never by a fight. Each round shows the bracket, then the partner fights its opponent; a loss ends the cup.
`GAME_STATE` is 5 for the intro, bracket and scenes and 4 during a match [run]. Each match is `STD_runMatch` (`src/std/std_setup.c:400-410`): `GAME_STATE` 5, `STD_runIntro` (whose camera chase starts the partner's first non-0xFF move, 15.7), then `STD_combatMain`, whose `STD_initializeCombat` and `STD_combatSetup` (`src/std/std_main.c:5590-5591`) set the fighters and build the EFE list; so the intro runs before `STD_initializeEFEEngine` [code; run 2026-12-10: a partner with only pack moves equipped had moves ffffff35 through the intro, before dw.content's lend at that call]. A match's clock is `STD_TIMER` (0x80135110, u8 seconds): it loses 1 every 20 ticks while neither fighter plays anim 0x2B (`STD_tickFighterCounter`, `src/std/std_main.c:2920-2933`), and at 0 the match is judged on the damage dealt (`:4091-4100`) [code]; a test that holds both fighters' HP up must hold the clock too, or the match goes to the judges [run 2026-12-10, `tools/verify_moves.py cup`: with HP held and the clock running, round one was a loss]. The return value is the number of
wins; 3 wins (2 for cup 5, the four-way Grade R) is a win: `TOURNAMENTS_WON` +1 and trigger 15 + cup, else
`TOURNAMENTS_LOST` +1; `TOURNAMENT_WINS` += wins; pstat 255 = wins (`src/main/utils2.c:661-681`) [run: a win gave
counters (1, 3, 0) and trigger 15, a round-one loss (1, 3, 1) and pstat 255 = 0]. The matches use the overlay's own
copy of the battle code; whether its AI differs from the field's was not read.

### 15.3 Pools and unlocks

Each cup's data is a jump table in script 213 section 0xA, entry `id`, five lists (`getCupDataJumpTable`,
`src/main/tournament.c:146-166`): 0 the schedule text, 1 three requirement bytes, 2 the penalty list, 3 the entry
list, 4 the opponent pool. Lists end at a byte of 0xFE or more; a pool that starts with one means "every species".

- **Opponents** (`src/main/utils2.c:596-651`): the pool's species whose recruit flag (trigger 200 + species) is set;
  an empty pool takes every species 0..111 with the flag, and cup 22 takes its list without flags. Exactly 7 are
  used as they are; fewer are padded with random repeats; more lose the partner's own species and 7 are drawn. An
  early save has no flags, and `randomLimit(0)` would then pick from an uninitialised array [inferred, not run]; the
  test sets Grade D's 18 pool flags first.
- **Unlocks** (`isTournamentEnabled`, `src/dget/dget.c:350-427`): requirement bytes (min recruits, min count, kind).
  Min recruits 0 is always open; otherwise that many of the pool's flags (of the whole band 200..311 for an empty
  pool) must be set. Then kind 0 is open, 1 needs Grade A won (trigger 18), 2 needs min count of script 213 section
  0xB's species (the stock Ultimates) recruited, and any other kind needs min count recruited among the pool's leading
  entries up to that species id. Disc: on stock only cup 0 and the yearly cup 22 need nothing (bytes 00 00 00); most need 8 recruits, Grade B 24, the Mech
  Cup 6 and three of a list, the Filthy Cup 3 and two, Grade A 8 and four Ultimates.
- **Who may enter.** Disc: the entry lists hold only stock partners and the four unused 63-66 (Panjyamon, Gigadramon,
  MetalEtemon, Myotismon); no list holds a species above 66, so on the stock game a species of 67 or more is refused
  by every cup [run: the schedule showed its cups without 0x80 or 0x40 and refused them]. For the stock partners
  (1..62) the lists follow rules, checked against every list (`tools/roster_cups.py` asserts it): the six grade cups
  (0-5) take every partner of level 3 or more, and cups 0 and 1 list exactly the Ultimates as their penalty; the
  version cups 6-9 are id blocks (3-14, 17-28, 31-42, 45-56) and cup 10 is every partner from 57 up; the element cups
  11-17 take the partners whose first special (`DIGIMON_DATA.special[0]`) is Fire, Battle, Air, Ice, Earth, Mech or
  Filth, in that order. The Dino, Wing, Animal, Human and yearly Insect cups (18-22) are hand-picked. The lists of
  63-66 break some of these rules (Myotismon is missing from the Air cup, MetalEtemon sits in the Mech cup and
  Gigadramon does not), which looks like unfinished work. The Expanded Roster adds its species by these rules (INTERNALS
  4.1 "Cup eligibility").

### 15.4 Rewards and medals

- **Prizes** are paid by DG script 214 section 0x33 when the tamer is back in the lobby, keyed on pstat 255 and pstat
  3: a win pays bits and an item per cup; a round-one loss pays a consolation item [run: Grade D won paid 2000 bits
  and item 7; a loss paid item 39]. Reaching the final pays a smaller prize (pstat 255 = 2); Grades B and A also roll
  for a Tamer level (10 % and 20 %), and Grade S picks one of three items (Disc: script 214 section 0x33) [not run].
  The section also clears trigger 37 [run: trigger 37 clear after both cups].
- **Medals** (`checkTournamentMedalConditions`, `src/main/tournament.c:168-240`, `CALL_ROUTINE 22` in scripts 126 and
  209): all six grade cups won, all five version cups, all seven element cups, all four type cups, 100 match wins, or
  every card plus the game beaten; each once. Code; [not run].

### 15.5 The bracket portrait

`STD_renderBracketDigimon` (`src/std/std_main.c:3341-3389`) draws each participant as a 16x16 frame of a 32x32 cell
on two 4-bit sheets that `\STDDAT\STDTIM.BIN` loads at VRAM x 0x380 and 0x3C0, palettes at x 0x120 and 0x130 from
y 0x1E0. Disc: sheet 0 holds types 1..64 in cells 0..63 and sheet 1 types 65..112 in cells 0..47, then effect icons
in cells 48..51, the rest empty (16.4). The code takes the sheet from `type / 64`, so type 64 draws sheet 1 cell 63, an
empty cell, while its portrait is sheet 0 cell 63 [run: Gigadramon with no mods drew (sheet 1, cell 63, row 6)]. The
palette row comes from `STD_DIGIMON_SPRITE_CLUT` (0x8007A49C, 112 entries) and the projectile icon from
`STD_BRACKET_PROJECTILE_ICONS` (0x8007A50C, 112 entries, `:3623-3650`), so types 112 and up read past both. 112
(WaruSeadramon) has a portrait, cell 47, and the byte past the palette table happens to be 0, a fitting row; 113 and
114 have none. The Expanded Roster's fix is in INTERNALS 4.1.

**The projectile icon has no rule.** `STD_BRACKET_PROJECTILE_ICONS` follows neither the finisher (finishers 92, 93,
104 and 108 each have two icons among their users) nor the first special (every special has several icons), so a new
species can only borrow a row [disc: rows 0-111 against `DIGIMON_DATA`'s moves and specials].

**The name banner is katakana, and its length is wrong in the USA build.** The battle-intro name (`STD_renderIntroName`)
and the bracket's names draw glyphs from `STD_INTRO_DIGIMON_NAMES` (0x80079CBC, 112 rows of 14 bytes) in the USA build
too; only EU spells the name from `DIGIMON_DATA` (`src/std/std_main.c:2129-2170`, `:3250-3290`). The rows are katakana
indices: Agumon is `00 1F 0A 34 15`, A, the dakuten 0x1F drawn over the next glyph (0x25 is the handakuten), KU, MO,
N; 0x3D separates the parts of a compound name (MetalGreymon is `33 18 07 3D 1F 0A 0D 01 34 15`) [disc]. The number of
glyphs drawn is `strlen(DIGIMON_DATA name) / 2` (`:2069`, `:2111`, `:3229`), a Shift-JIS character count, so with
ASCII names the USA banner draws half the letter count: three glyphs for "Agumon" [code]. A Latin name cannot be
encoded into these rows; a new species borrows one.

### 15.6 Versus mode

**Entering it.** The title menu's fourth entry, Battle Mode (cursor 3), sets `VS_PLAYER_INDEX` 0 and opens menu 0x32
(`src/main/main_menu.c:3375-3379`). Menus 0x32-0x37 run once per player: card prompt, card check, slot list, confirm,
then 0x36 reads the whole save file into `SAVE_FILE`, takes the 40 registrations (0xA00 bytes at payload +0x500) from
whichever copy passes its checksum into `VS__REGISTERED_DIGIMON_BUFFER` (player 1 at record 0, player 2 at record 40)
and refuses a card with none (`countRegisteredDigimon`, error 8) (`:4059-4189`). Player 1 uses memory card slot 1 and
pad 1; player 2 slot 2 (`MEMORY_CARD_ID` 0x10) and pad 2 only: `tickMenuInput`'s second argument picks the pad half of
`CHANGED_INPUT` (`:4664-4678`). Menu 0x38 loads `VS_REL` and runs `VS__initialize` (EXE `0x800F805C`): battle count
(1, or 3/5 when both cards hold that many), arena, then each player picks fighters on its own pad (face buttons pick
the four entries of the page, START begins, `src/vs/vs_select.c:503-620`), the versus intro with the name plates, the
match (`VS__combatMain`, the fighters in `PARTNER_ENTITY` and `NPC_ENTITIES[0]`, model slots 3 and 0,
`src/vs/vs_scene.c:1194-1260`), the result box, and back to the title menu (`VS_RETURN_MENU` 0). Nothing writes a card.

**What it reads from a registration.** `registerBattleData` (`:5230-5245`, from the Save Machine for Memory Card
Battle in Jijimon's house: map 205, confirm cell 85 runs DG script 165 section 0x55, routine 48 `openSaveMachine`,
menus 0x3C register? / 0x3D slot / 0x3E confirm, then 0x3F-0x41 write the file) stores HP, MP, Offense, Defense, Speed,
Brains, Discipline, the name, `digimonId` (+0x1C) and three move slots (+0x1D); +0x20..+0x3F (`unk20`) is never read [inferred: stock decomp, `include/dw/vs.h:31` has no named use; 1.5 by the versus runs].
Versus mode uses the id for the model, `DIGIMON_DATA` (180 rows) and the two portrait renderers (68-entry palette
tables, 15.5's kind of bug: 12.2 "Cup bracket sprites"), and the slots against that species' own move list. The game
clear awards a Machinedramon registration (115, slots 0x2E/0x30/0x32) in slot 39 (`awardMachinedramonData`, `:5299`).

**Which registration a match's fighter is** [decomp]. Player 1 is memory card slot 1 (`MEMORY_CARD_ID` 0) and its 40
registrations are the buffer's records 0-39; player 2 is card slot 2 (0x10), records 40-79 (`main_menu.c:4160-4196`:
`VS_PLAYER_INDEX * 0x28`, and `VS__initialize(buffer, buffer + 0x28)`). `VS__initialize` keeps the two halves in
`VS_DIGIMON_P1_PTR` (0x8013526C) and `VS_DIGIMON_P2_PTR` (0x80135270) (`src/vs/vs_select.c:446-447`). The fighter
screen lists each card's non-empty registrations by index (`slotIds[]`, `:318-323`) and a pick stores that index,
never the place on the page, in `VS_BATTLE_SETUP.fighters[player][battle]` (VS_REL 0x800716A8, `u8 fighters[2][5]`,
then `stage`, `battleCount`; `:532-562`, refused when already picked, `:365-380`). Each battle,
`VS_loadFighterEntities(VS_CURRENT_BATTLE)` (`VS_CURRENT_BATTLE` i16 0x80135264, 0 to `battleCount - 1` during the
battles; `src/vs/vs_scene.c:1076-1083`) loads `P1_PTR[fighters[0][battle]]` into `PARTNER_ENTITY` (fighter 0, entity 1)
and `P2_PTR[fighters[1][battle]]` into `NPC_ENTITIES[0]` (fighter 1, entity 2), its three move bytes into
`stats.base.moves[0..2]` and the species' first finisher into `moves[3]` (`:1194-1260`). So fighter i fights card i's
registration `fighters[i][VS_CURRENT_BATTLE]`, buffer record `i * 40 + fighters[i][VS_CURRENT_BATTLE]`. Each battle
runs `VS__runIntro` (the main executable's 0x800F23D0, `src/vs/vs_intro.c:360-437`) after `VS_loadFighterEntities`
(`src/vs/vs_scene.c:1083-1095`). Like a tournament's (15.7), the intro needs an equipped move: each fighter's camera
chase starts its first slot that is not 0xFF when it arrives (`src/vs/vs_camera.c:604-611`), and the intro waits while
that animation plays (`vs_intro.c:395-406`); with all three 0xFF the fighter keeps walking (0x23) and the intro waits on
CONFIRM [decomp; run 2026-12-12: a registration whose three slots were 0xFF in Versus mode's buffer stood on its stats
panel until the 300 s cap, `tools/verify_versus.py vs_missing_pack` before the port's intro lend]. `VS__combatInit`
(the main executable's 0x800F2E80, `src/vs/vs_combat.c:280`) builds
each player's command menu before `VS__combatSetup` loads the moves' effects (`:780-813`): brains under 500 give
`VS__COMMANDS[brains / 100]` commands, 500 and up all 7, and only the 7-command menu has move commands, one (10, 9, 8:
`moves[2]`, `[1]`, `[0]`) for each slot that is not 0xFF then (`:384-436`); a held command 8-10 casts
`moves[command - 8]` (`VS__tickDigimonAI`, `:1047-1060`), and `currentCommand` takes `bufferedCommand` each tick while
`commandDelay` is 0 (`:985-990`) [decomp].

**In the port** [run 2026-11-15, `tools/verify_versus.py`, verdicts from guest memory and the card files]:
- The port was built for one controller (`game.toml` `players = 1`, CMake `MAX_PLAYERS 1`, so `PSX_MAX_PLAYERS` 1): pad
  2 did not exist and Battle Mode stopped at player 2's card prompt, for a real second controller and for the debug
  server alike. With two players (this change) the control ran end to end with no mods: two cards with Agumon and
  Gabumon registered through the Save Machine, both players' registrations in the buffer, both portraits drawn from
  their own cells and palette rows on the fighter screen and the name plates, the fighters loaded as 3 and 17, player 1
  won the round (`VS_STATE_WINS`/`LOSSES`), the title menu came back and both card files were byte for byte unchanged.
- The roster's `loadMMD` 114 -> 115 rewrite keys an NPC model slot as 115 while the entity stays 114, so a 114 as
  player 2's fighter loaded and then never started (black screen, the round never ended); as player 1 (the partner slot)
  it played. Fixed in the roster (INTERNALS 4.1 "Versus").
- With no mods, a card written by the roster before this change held 105, 112, 68 and 113 raw: Versus mode read them,
  their portraits came from palette bytes past the table (rows 0, 6, 15 and 0 for 105, 112, 68, 113) on the wrong cells,
  and the match still ran. The roster's saves now write those registrations as stand-ins (9.4).
- After both fixes, with cards registered through the Save Machine with the roster on (player 1: 114, 105, 112; player
  2: 114, 68, 113): the cards name 115, 22, 61 and 115, 17, 3; with the roster on Versus mode's buffer reads 114, 105,
  112 and 114, 68, 113 for the two players, the portraits are Machinedramon's (114) and the look-alikes Garurumon (105),
  Seadramon (112), Frigimon (68, 113), every palette index at most 66; 114 v 114, 105 v 68 and 112 v 113 played to a
  result. With no mods the same cards read 115, 22, 61 / 115, 17, 3, all drawn from in-table rows, and the matches
  (115 v 115, 22 v 17, 61 v 3) completed. Neither session changed a byte of either card file.
- Digimon World 1.5: plain 1.5 ran versus mode with two cards; with roster-15 (105, 112, 113 / 68, 112) the cards name
  22, 61, 3 / 17, 61, the buffer reads the roster ids back, both renderers clamp 66 and up to cell 63 (row 0, inside the
  table), and 105 v 68 and 112 v 112 played to a result; on plain 1.5 the same cards read the stand-ins and played.

### 15.7 A match's fighters and effects, in all three modes

A field battle (`BTL_REL`), a tournament match (`STD_REL`) and a versus match (`VS_REL`) keep their fighters in the
same place and load their move effects the same way:
- **The fighters** are `COMBAT_DATA_PTR` (0x80134D4C) `->player.entityIds[0..ENEMY_COUNT]` (`ENEMY_COUNT` i16
  0x80134D6C), each an index into `ENTITY_TABLE`, the partner's 1 first. A field battle's are picked by `startBattle`
  (`src/main/btl.c:210-344`, 6.1). A tournament round sets `ENEMY_COUNT` 1 and entityIds {1, the opponent's entity} in
  `STD_initializeCombat` (`src/std/std_main.c:4170-4172`), once per round: `STD_combatMain` (`:5582-5614`) is called
  for each match by `STD_runMatch` (`src/std/std_setup.c:409`). Versus sets {1, 2} in `VS__combatInit`
  (`src/vs/vs_combat.c:321-324`): player 1's fighter is `PARTNER_ENTITY`, player 2's `NPC_ENTITIES[0]` (15.6).
- **The effect list.** Each mode then calls its `*_initializeEFEEngine` and right after builds the list from every
  fighter's `stats.base.moves[4]`, as `DIGIMON_DATA[type].moves[anim - 0x2E] + 0x100` (`src/main/btl.c:455-475`,
  `src/std/std_main.c:3966-3980`, `src/vs/vs_combat.c:799-813`; `VS__combatSetup` is main-executable code at 0x800F34F0
  in the USA build, `config/us/symbols.txt`). Each file's CD read ends in the mode's `*_handleEFEFileLoaded` through the
  file queue (BTL 0x800657EC, STD 0x8006DED4, VS 0x80063FA4). `EFE_LOADED_MOVE_DATA` (0x80139A0C) and the effect
  model slots (`UNKNOWN_MODEL` 0x80137218) are the main executable's, shared by all three; `LOAD_EFE_STATE`
  (0x80134E85) is BTL's alone, while STD and VS keep their `isBusy` on the stack (`src/std/std_main.c:3950`).
- **The effect's id.** Each loaded file's header `effectId` (+0x30 of `EfeFileHeader`, `include/dw/efe.h:155-169`)
  must equal the id the list asked for. Each mode's `*_setupLoadedEFEFile` compares them in its state 2 and, on a
  mismatch, sets the list's state to -3 and stops (`src/btl/battle_effect.c:1760-1765`, `src/std/std_effect.c:1868`,
  `src/vs/vs_effect.c:1499`). The wait in `loadBattleData` (`src/main/btl.c:477`) and `STD_combatSetup`
  (`src/std/std_main.c:3984`) then ends with every later effect of the list unloaded [decomp]. 1.5's finisher files
  hold `0x1B2 + slot` there (11.2) [M]. The port writes the lent `0x100 + L` over it when it serves one, and the whole
  list loads (`LOAD_EFE_STATE` 0) [run 2026-11-27, `tools/verify_finishers.py lend`; 2026-11-28, `finishers12`, the
  twelve converted finishers].
- **The effect's header is trusted.** `EfeFileHeader` is 13 i32 words: `startScript`, `initScript`, `uvAnims`,
  `uvAnimsEnd`, `subEffects`, `tmdStart`, `tmdEnd`, `timStart`, `timEnd`, `dataEnd`, an unknown, `numSubEffects`,
  `effectId` (`include/dw/efe.h`). The loader's state 0x15 checks none of them: it moves the EFE heap on by `tmdEnd +
  0x34`, takes the scripts, the UV animations and the sub-effects at `+0x34 +` their offsets, and clears the `inst` of
  each of the `numSubEffects` 28-byte `EfeSubEffect` entries (`src/btl/battle_effect.c:1786-1821`) [decomp]. Every stock
  `EFEDAT.EFE` entry keeps them inside its 20,480 B but the last (index 121, which holds only 0xCD bytes), and so do
  1.5's twelve finisher files [disc, M, 2026-11-29]. The port refuses a pack effect that does not (CONTENT.md,
  `[finisher]`).
- **The end.** Every result passes one teardown: `BTL_removeCombatObjects`, `STD_removeCombatObjects` from
  `STD_deinitializeCombat` for each round's win, loss or draw (`src/std/std_main.c:4531-4532`), and
  `VS__deinitializeStatusEffects` from `VS__deinitializeCombat` for all three versus results
  (`src/vs/vs_combat.c:1267-1268`, `:2474-2512`; main executable 0x800F4AA8 in the USA build). `GAME_STATE` is 4
  during a tournament or versus match (`src/std/std_main.c:4035`, `src/vs/vs_combat.c:868`).
- **Finishers.** A tournament opponent's `moves[3]` is the first entry 0x3A-0x70 of its move list
  (`src/std/std_setup.c:391-397`), so its finisher effect is in the list. The player fires the finisher with input
  0x80 while `fighter[0].finisherProgress` equals `finisherGoal` (FighterData +0x1A and +0x18), in a tournament
  (`src/std/std_hud.c:530-536`) and in versus (`src/vs/vs_combat.c:2662-2672`).
- **Moving a map NPC by hand** (a test poke): each frame's root motion rewrites `posData->location` from the entity's
  `anim.locX/Y/Z` (Entity +0x10, the position << 15; `src/main/anim.c:491-497`), so both must be written; writing the
  location alone is undone on the next frame [run 2026-11-27].
- **In the port** [run 2026-11-27, `tools/verify_finishers.py lend_std`, `lend_vs`, `lend_two`]: a pack Digimon's lent
  finisher was in each mode's effect list and the overrides at the three addresses above fired: once per round at a
  tournament's init and teardown (rounds 1 and 2), once each in a versus match, once each in a field battle with two
  pack fighters and a stock Vermilimon (trigger 1 set; the Vermilimon moved on screen). A versus match's fighters were
  `[pack Digimon, Agumon]` with Agumon's finisher 59 loaded as the stock file. A tournament opponent's finisher effect
  was in the list when its list has one (fighters 180 and 4: 66).
- **A match's intro ends on the partner's first move.** `STD_runIntro` (STD 0x80058E28) waits while the partner's
  `anim.animFlag & 1` is set or until a CONFIRM press (`src/std/std_main.c:1921-1930`), then does the same for the
  opponent (`:1950-1959`). The intro's own animations never clear that bit: 0x21 (`STD_placePlayer1`,
  `STD_startCameraChase`) and 0x23 (the walk `STD_tickIntroName` and `STD_tickCameraChase` start) loop forever (a
  0x1000 loop of count 0xFF), in every stock model checked (Botamon, Koromon, Agumon, Betamon, Greymon, Gabumon,
  Angemon, Tokomon, Andromon, H-Kabuterimon) [disc, M, 2026-12-07; of the stock entries that read 0, the
  closing-0x0000 rule changed only DIGI 12 and 13 (11.2, Animation stream)] and in the 39 converted ones with a model
  file of their own (the other 3 borrow stock KORO, MTGR, BOTA) [files on disk, `build-debug/mods/generated/dw15`,
  2026-12-07: a mirror of `content_anim_ends` gives 0 for both in all 39 under the closing-0x0000 rule and the one
  before it, and 1 for 38 of their 39 move animations 0x2E]. The wait ends in `STD_tickCameraChase` (STD 0x8005AE84,
  `:2700-2708`): once the fighter
  is within 50 of `STD_INTRO_TARGET_POS` (0x8007B6F4; `STD_isPositionNearEntity`, `:2614-2632`) it starts the first
  of `stats.base.moves[0..2]` (DigimonEntity +0x44) that is not 0xFF, sets `animFlag |= 2` and the chase timer
  (`STD_INTRO_CAMERA_CHASE` 0x80135144) to -1, and that one-shot move clears bit 0 as it ends. With no regular move
  equipped nothing is started, the walk loops on the spot and the wait lasts until CONFIRM: the stock code's own
  behaviour [run 2026-12-07, `tools/verify_finishers.py round2` with moves[0..2] written 0xFF after round 1: the stock
  Agumon and a converted Guilmon both walked at their mark for 30 s]. With their moves equipped both start round 2
  with no input: the converted Guilmon (its own model, no `[finisher]`) plays 0x21 (66 frames), 0x23, then its move
  0x2E (27 frames), and the partner's intro ends 7.5 s after its stat screen (`STD_INTRO_STATS_ACTIVE` 0x80135134),
  the match 22.9 s after it, interpreted; 2.3 s and 9.5 s on rebuilt native code; the stock Agumon 2.0 s and 12.0 s,
  1.8 s and 6.4 s [run 2026-12-07, `round2`]. The stall `lend_std` once saw after round 1 was its own: its round-1
  finisher checks equip only the finisher (`Fin.finisher_hit`, `ratio`) and left the regular slots empty for round 2;
  it now puts them back.

## 16. Menus: the evolution chart and the Tech screen

The stock chart and Tech grid from the decomp, and how Digimon World 1.5 pages them, measured for the port's own
paged chart and move pages. Positions are pixels of the 320x240 frame. The 1.5 facts come from sessions with only
the 1.5 package ticked on the `hdb-rewind` card (partner Veemon; of triggers 512-799 only 0x280, energy, and 0x2D4, 1.5's
raised flag for Veemon, are set), driven over the debug harness, first by hand (port 10101) and then recorded by
`tools/verify_chart.py --mode measure15` (ports 10102, 10103) [run 2026-11-24, frames from the `screenshot` command].
In this section a plain `[run]` is asserted by that tool; `[run, read from frames]` was read from the screenshots or
seen by hand and is not asserted; `[run, printed]` is printed by the tool but not checked. GAME.md had no menu section
before this one.

### 16.1 The stock chart

- **Reaching it.** Field menu item 3 (Player), then Right to the Chart tab: `PLAYER_MENU_STATE` (`0x80134D37`) 1,
  `MENU_STATE` (`0x80134D34`) 1. X gives the grid the cursor (`MENU_STATE` 2); Triangle gives it back to the tab row;
  X on a raised box opens the detail box (`MENU_STATE` 3) and Triangle closes it (`src/main/game_menu.c:1873-2040`)
  [decomp].
- **Grid.** Cursor `CHART_SELECTED_COLUMN` (`0x80134D42`, 0-8) and `CHART_SELECTED_ROW` (`0x80134D44`). Columns 0 and
  1 (Baby, In-Training) step by 2 rows (rows 0, 2, 4, 6); column 2 (Rookie) has rows 0-8; 3-6 (Champion) 0-7, 0-6,
  0-6, 0-6; 7-8 (Ultimate) 0-7, 0-6 (`:1925-1958`). That is 4 + 4 + 9 + 29 + 15 = 61 boxes, `EVO_CHART_BOXES`' 61
  rows {i16 x, i16 y, u8 u, v, clut, pad} (`:853`); the draw loops run to 0x3E. Cursor x is `0x1C + 0x25c` for
  columns 0-2, `0x8B + 0x18(c-3)` for 3-6 and `0xF8 + 0x18(c-7)` for 7-8; y is `0x2B + 0x13 row`; a box sits at cursor
  x + 2 (`:1969-1987`) [decomp]. The cursor frame is 22x20 px, at (27, 42) on box (0, 0) [run, read from frames].
- **Ids.** `CHART_SELECTED_DIGIMON` (`0x80134D40`) is the matching row's index + 1; since row i is species i + 1, it
  doubles as the species. A box draws its icon, and opens its detail box, only when `hasDigimonRaised(i + 1)`
  (`:1989`, `:3394-3395`); the icon blinks (u + 16) while selected [decomp].
- **Species 62.** The loops run to 0x3E over the 61-row table (`EVO_CHART_BOXES`, `0x80124544` in the USA
  executable), so species 62 (WereGarurumon) reads the 8 bytes after it: x -146, y -67 on the stock disc, off screen,
  and no cursor cell matches it. It has no visible chart box [disc 2026-11-24, read from `SLUS_010.32`]. The port's
  native chart draws that box from the same bytes, as stock does, and treats it as no box [code: `dw_chart.cpp`]. Its
  `DIGIMON_DATA` row is an empty
  stub: level 0, radius and height 0, and no `.MMD` file (8.2) [disc 2026-11-24]. The port's chart keeps page 1
  at the 61 boxes and puts species 62 on page 2 and up like 63-65 (Ruling R8), once it has a level from a pack
  [code: `content/content_chart.cpp`].

### 16.2 1.5's chart: four pages and a page button

- **Page 1 is the stock chart**, box for box: the same 61 boxes, ids 1-61, and the stock rows per column but one
  (below) [run]; at the same places, with icons only for raised species (all 61 drew with triggers 512-799 set in RAM,
  none on the card as it is) [run, read from frames]. 1.5's table at `0x801215D4` holds the stock 61 rows; its rows
  61-139 are parked at (-146, -67) except row 113 at (621, 62) with a last byte of 2 [run, read from RAM by hand]. Pages
  2-4 do not come from that table; where they come from was not located.
- **One cursor difference on page 1:** column 4 (the second Champion column) has 7 boxes, and the decomp stops its
  cursor at row 6 (`src/main/game_menu.c:1948-1956`; no stock run compared), but 1.5 lets it down to row 7, under the
  last box, where no box is (id 385) [run].
- **The page button.** A two-line label, "GO TO" over "PAGE n" (n the next page; "PAGE 1" on page 4), under the Baby
  column. Its cursor frame is 38x20 px at (22, 199)-(59, 218), wider than a box's frame; its text is white with a dark
  outline, at (24, 201)-(56, 215) on every page [run, read from frames]. The cursor reaches it by moving Down past the
  last box of column 0; it is cursor row 8 on every page (on page 1 Down from row 6), and while on it
  `CHART_SELECTED_DIGIMON` reads 385, the "no box" value [run]. From it, Up goes to the last box of column 0 and Right
  to the last box of column 1, (1, 6) [run, page 1 only]; Left and Down stay [run, read from frames].
- **Turning.** X on the button turns to the next page, 1 -> 2 -> 3 -> 4 -> 1, and the cursor stays on the button; L1,
  R1, L2, R2, Select and Start do not turn it (checked on page 1); the page is a byte at `0x801228E0` (0-3) [run]. There
  is no way back but round. Square and Circle do nothing either, and the byte was found by a RAM diff across one turn
  [run, read from frames].
- **Keeping the page.** Triangle to the tab row and X back keeps the page; another tab and back comes back on page 1
  with the cursor at (0, 0) [run]. The first keeps the cursor too; closing and reopening the menu (it opens on the
  Player tab) also comes back on page 1, though the byte itself is not cleared on close (it read 1 after closing on
  page 2) [run, read from frames].
- **How a page looks.** Each level is a coloured band as on page 1 (Baby pink, In-Training purple, Rookie blue,
  Champion green, Ultimate orange), boxes top-aligned in it. In every band the columns are 24 px apart, between bands
  37 px; rows are 19 px apart and the first cursor frame top is y 42 on every page. Cursor frame left x by column [run,
  read from frames] and rows per column [run, cursor walked over every cell]:

| Page | Bands (columns) | Frame left x, columns 0-8 | Rows per column |
|---|---|---|---|
| 1 | stock: Baby 1, In-Training 1, Rookie 1, Champion 4, Ultimate 2 | 27, 64, 101, 138, 162, 186, 210, 247, 271 | 4, 4, 9, 8, 7 (cursor 8), 7, 7, 8, 7 |
| 2 | Baby 1, In-Training 1, Rookie 4, Champion 3 | 32, 69, 106, 130, 154, 178, 215, 239, 263 | 8, 8, 9, 9, 9, 6, 8, 8, 8 |
| 3 | Champion 8 | 64, 88, 112, 136, 160, 184, 208, 232 | 8 each |
| 4 | Ultimate 4, then a red band 4 | 57, 81, 105, 129, 166, 190, 214, 238 | 8 each |

  Page 1's x are the stock formula's (cursor x - 1). On pages 2-4 columns 0 and 1 step by one row, not two. On every
  page a box's 16x16 grey interior starts 3 px right of and 1 px below its cursor frame (page 1: box (30, 43), frame
  (27, 42)), inside an 18x18 border as stock draws it (`renderBorderBox(x - 1, y - 1, 0x12, 0x12, ...)`, `:3412`)
  [run, read from frames].
- **Bands.** As `renderBorderBox(x, y, w, h)` rectangles, read from the frames (fill colour as drawn, border 1 px
  outside it) [run, read from frames]. Page 1's match stock's five calls exactly (`:3416-3425`), so the reading method
  holds:

| Page | Bands: x, y, w, h (fill) |
|---|---|
| 1 | Baby 21, 39, 34, 159 (#a1566b); In-Training 58, 39, 34, 159 (#662551); Rookie 95, 39, 34, 176 (#074a7b); Champion 132, 39, 106, 159 (#077a3d); Ultimate 241, 39, 56, 159 (#aa5d25) |
| 2 | Baby 26, 39, 34, 159; In-Training 63, 39, 34, 159; Rookie 100, 39, 106, 176; Champion 209, 39, 82, 159 (page 1's colours) |
| 3 | Champion 58, 39, 202, 159 |
| 4 | Ultimate 51, 39, 106, 159; red band 160, 39, 106, 159 (#a23029) |

- **What is on them.** Ids are species ids (Veemon 114, Renamon 197), not box indexes; on page 1 the two coincide.
  Page 2 holds 37 named Digimon: Baby 5 (Pabumon 192, Chicomon 196, Pichimon 200, Leafmon 205, Jyarimon 221), plus a
  box with id 383, no `DIGIMON_DATA` name, that still draws a small icon; In-Training 6; Rookie 14 (two columns
  used); Champion 12 (two columns used). Page 3 is 64 empty boxes. Page 4 holds four boxes with ids 216-219, each
  named Angewomon (level 5) in 1.5's table, in the Ultimate band's first column; the red band is empty and 1.5's table
  has no species above level 5. Glimmeta (183, level 5) has no box. Empty boxes resolve to ids 223-383 counting down
  (one, id 240, reads "Renamon"): fillers, not species [run, printed]. That the id-383 box draws an icon is [run,
  read from frames].
- **Raised.** On the card as it is, X on page 2's Pabumon opens its detail box and X on page 4's first Angewomon is
  refused [run]. Page 2 draws every icon and opens every detail box although none of those species' flags is set, and
  still does with Veemon's flag (0x2D4) cleared; page 4's Angewomon boxes draw nothing and refuse X even with every
  trigger 512-799 set [run, read from frames]. What 1.5 tests for pages 2-4 was not found: there is no MIPS
  disassembler in the toolchain, and the bits `0x262 + species` would name for these ids lie past the 800 triggers
  and read 0.
- **Detail box.** X on a page-2 Digimon opens 1.5's "Tree" box: from-boxes left, into-boxes right, joined by lines,
  level and name along the bottom [run, read from frames].
- The "X Select" hint is hidden on page 2, where the Rookie band covers its place, and shown on 1, 3 and 4 [run, read
  from frames].

### 16.3 1.5's Tech screen and its second page

- **Stock.** Field menu item 2 (Digimon), Right to the Tech tab (`DIGIMON_MENU_STATE` `0x80134D36` 1), X: the grid
  has the cursor at `MENU_STATE` 6. `MOVE_SELECT_BOX_X` (`0x80134D3A`) runs 0x73-0xF1 in steps of 0x12 (8 columns),
  `MOVE_SELECT_BOX_Y` (`0x80134D38`) 0x6F-0xC9 in steps of 0xF (7 rows, one per element); X equips or unequips, Square
  opens Tech help (`MENU_STATE` 7) (`src/main/game_menu.c:1740-1806`) [decomp]. On 1.5 the grid has the cursor at
  `MENU_STATE` 6 and Right stops at column 8 (0xF1) [run]. The cursor frame is 16x16 px at (box x + 1, box y) [run,
  read from frames]. `PLAYTIME_FRAMES` keeps counting with the Tech grid up, about one tick per 3 display frames
  (the 20 Hz tick), so the learned icons' blink (`% 20 < 10`, `renderDigimonMoveBox`) runs there [run 2026-11-25,
  Save Anywhere on, no other mods].
- **The finisher row.** The Tech tab's lower panel is `EQUIPPED_MOVES[3]` (`0x80134237`): `drawDigimonMovesText`'s
  sub-state 3 sets it to `entityGetTechFromAnim(partner, base.moves[3])` and draws `MOVE_NAMES[it]` into the text
  area once as the tab opens (`src/main/game_menu.c:4098-4105`); `renderDigimonMovesView`'s `MENU_STATE` 1 draws
  `MOVE_DATA[it]`'s power, range and status every frame (`:2802-2825`). `drawDigimonMovesText` is called only from
  `renderDigimonMovesView` (`MENU_STATE` 0 and 9) [decomp]. The menu opens only on the field: `addGameMenu` is called
  from `tamerTickWalkingState` and the inventory at `GAME_STATE` 0, and `startBattle` sets `GAME_STATE` 1 and calls
  `closeTriangleMenu` before the fight (`src/main/tamer.c:510-528, 837-841`; `src/main/inventory.c:386-389`) [decomp].
- **The Techset rows.** `renderDigimonMovesView` draws the three Techset lines first, before its `MENU_STATE`
  switch, and only in `MENU_STATE` 1-6: for each slot j whose `EQUIPPED_MOVES[j]` is not 0xFF, the text area's line
  at v = j * 12 + 0x18 and `MOVE_DATA[EQUIPPED_MOVES[j]]`'s power, MP (`mpCost` * 3), range and status
  (`src/main/game_menu.c:2760-2797`). Its own nested calls come after that loop: `drawDigimonMovesText` (states 0
  and 9) and, in state 6, `renderDigimonMovesSelected` then `renderDigimonMoveBox` (`:2798-2800, :2893-2898`)
  [decomp]. `drawDigimonMovesText`'s sub-states 0-2 set `EQUIPPED_MOVES[s]` from `base.moves[s]`: a slot holding 0xFF
  gets 0xFF and nothing is drawn into its text line (`:4048-4100`) [decomp]. So a value written into
  `EQUIPPED_MOVES[j]` and `MOVE_DATA` for the length of one `renderDigimonMovesView` call, with its name drawn into
  line j, shows on the Techset line as a stock move's does, and the nested panel and grid calls run after the line was
  drawn [run 2026-12-09, `verify_moves.py equip`: a pack move's line equals, pixel for pixel, a stock move's whose row
  and name hold the same values].
- **1.5 adds a page label**, "Page n", under the "Techs" heading at the left (text at (18, 119)-(61, 129), in the
  heading's yellow); while selected the grid frame goes away and the label blinks white and yellow [run, read from
  frames]. Left from column 1 puts the cursor on it: `MOVE_SELECT_BOX` reads (-71, 166), and the row it came from is
  kept at `0x801223F2` (i16, the box y); Right goes back to column 1 on the kept row [run, from row 4]. That it works
  from any row, and that Up and Down there do nothing, is [run, read from frames].
- **Turning.** X on the label toggles page 1 and page 2; the page is `0x801223F0` (0, 1) and `0x801223F4` holds the
  number shown (1, 2); L1, R1, L2 and R2 do not turn it [run]. Both bytes were found by a RAM diff across one toggle,
  and Select, Start and Circle do nothing on the grid either [run, read from frames].
- **Page 2's layout** is page 1's: the same 8x7 grid, column numbers and element rows, the same Techset panel above
  and the same TECH DATA panel (it moves to the side away from the cursor, on both pages). On this card every page-2
  cell is empty [run, read from frames]. What fills it, where 1.5 keeps the learned bits for its new techniques and
  whether one can be equipped were not measured: no card here has learned a 1.5 technique. Static evidence only: 1.5
  hooks `equipMove`, `getEquippedSlot`, `hasMove`, `learnMove`, `renderDigimonMovesSelected` and
  `renderDigimonMoveBox`, listed with the care-mistakes and font hooks under "Second tech page, care-mistakes
  display, fonts" in `docs/investigations/2026-11-22-dw15-digimon-import.md` [code]; which hook does what was not
  read.

### 16.4 Per-species small art on the stock disc

Read from the stock image with `tools/extract_disc_file.py`'s reader; `tools/verify_chart.py --mode discart` prints the
coverage below [disc 2026-11-24]. Stock 1-61 already have chart icons, drawn from texture page 0x18, VRAM (512, 256)
(`src/main/game_menu.c:3406`) [decomp], where the sixth TIM of `\ETCDAT\ETCTIM.BIN` (offset 41,280) is placed
[disc]; that it is the one loaded there is [inferred]. What matters for new chart pages is the roster's 63-114.

| Art | File and place | Format | Species it covers |
|---|---|---|---|
| Bracket portraits (15.5) | `\STDDAT\STDTIM.BIN`, its first two TIMs (offsets 0 and 33,312) | 4-bit, 256x256 px each, 16 CLUT rows; one 32x32 cell per species holding four 16x16 frames (2x2); the palette row per type is `STD_DIGIMON_SPRITE_CLUT`, at `STD_REL.BIN` +0x279BC (0x8007A49C) | 1-112 in full colour: sheet 0 cells 0-63 are types 1-64, sheet 1 cells 0-47 types 65-112. Type 64's portrait is sheet 0 cell 63 (the stock code reads sheet 1, 15.5). Sheet 1 cells 48-51 hold effect icons, not portraits; none for 113 or 114 |
| Flat sprites | `\CHDAT\ALLTIM.TIM`, the type's row (0x4800 B each), image pixels x 224-255, y 96-127 | four 16x16 frames of the 4-bit 256x128 texture, drawn with CLUT row 15 (`renderFlatDigimon`: u 0xE0/0xF0, v +0x60/+0x70, clut + 0x3C0, `src/main/model.c:2736-2763`) | Every row 1-115 and 117: two-tone silhouettes on a filled square, a virtual-pet look, not colour. Rows 113 (Meteormon) and 114 (the empty stub) are byte-identical; the roster's 114 is Machinedramon, loaded as 115 (`loadMMD` 114 -> 115, INTERNALS 4.1), and row 115 has its own. Row 62 (WereGarurumon) is byte-identical to row 0 (the tamer). Rows 116 (a 248x120 image), 118, 119, 121, 122 and 123 have none |
| Versus portraits | `\STDDAT\16TAISEN.TIM` (one TIM, loaded at VRAM 896, 0) | 4-bit, 256x256 px, 5 CLUT rows; the same 32x32 cells of four 16x16 frames as the bracket sheets; cell = type - 3, and type 0x73 (115) draws cell 63; palette row from `VS_DIGIMON_SPRITE_CLUT` (68 B, `VS_REL.BIN` +0x1CF48, 0x8006FA28) (`VS_renderFighterNamePlate`, `src/vs/vs_scene.c:1341-1350`) | Colour portraits for types 3-65 in cells 0-62 and Machinedramon in cell 63, all 64 cells drawn. `TAISEN1.TIM` (frames, buttons) and `TAISEN_F.TIM` (fonts, stage select) hold no per-species art |
| Card art | `\CARD\CARD.ALL`, 66 TIMs every 28,672 B (`loadCardImage`: 14 sectors from id x 14, `src/main/game_menu.c:2380-2385`) | 8-bit, 150x180 px, 256-colour CLUT | `CARD_DATA[66].digimonId` (`0x8012FFD8`): 45 of 1-61, and of 63-114 only 66, 67, 68, 69, 70, 76, 80, 84, 92, 109, 110, 111. A whole card; a chart icon would be a downscale |

So for the roster's 52: colour portraits for 63-112 (50) from STDTIM, and for Machinedramon from 16TAISEN's cell 63;
Meteormon (113) has only its two-tone flat sprites (row 113).

The chart icons the port cuts from these (docs/CONTENT.md, `[chart]`) are each cell's frame 0, its top-left 16x16.
STDTIM's two sheets keep their CLUTs at (0x120, 0x1E0) and (0x130, 0x1E0), 16 rows each,
and 16TAISEN's at (0x120, 0x1E0), 5 rows, which the TIM headers say [disc]. Frame 0 of every type 1-112 holds pixels.
ToyAgumon (84) and ClearAgumon (98) have the same frame 0 and the same palette row, so their icons are one picture.
16TAISEN's cell 63 (drawn for Machinedramon) has, in frame 0, the same pixel indexes as WaruSeadramon's (112) bracket
frame 0, under its own palette (`VS_DIGIMON_SPRITE_CLUT[0x73]` reads 0, past the 68-byte table); the other three frames
differ [disc 2026-11-25, `content_check_test disc-art` and a cell-by-cell compare].

### 16.5 Who reads and writes the learned-move bits

`PARTNER_ENTITY.learnedMoves[2]` (0x80155800, PartnerEntity +0x58, `include/dw/entity.h:113`) holds one bit per
technique, bit n for technique n (0x00-0x39; bits 58-63 name none). Every lui/lo16 pair in the executable and the
sixteen overlays that materialises 0x80155800-0x80155807 is in one of six functions, all in the executable, none in an
overlay [disc 2026-11-25, `mips_reloc.scan_image`]; the decomp agrees (`src/` grep for `learnedMoves`, `hasMove`,
`learnMove`, `unlearnMove`):

| Function | Reads or writes | Ids it is given |
|---|---|---|
| `hasMove` (`src/main/utils2.c:311`) | reads bit `move % 32` of word `move / 32` | below 0x3A from every caller: the Tech grid, `equipMove`, battle learning (`src/main/battle_ui.c:239`, `usedMoves` holds only ids below 0x3A, `src/btl/battle_main.c:2551`), `checkMedalConditions` (0-0x38, `src/main/tamer.c:727`), `lostAllLives` (0-0x39), brain training's rewards (`src/trn/trn_reward.c:836`); scripts through `_hasMove` (`src/main/script_interp.c:2677`) pass a byte |
| `learnMove` (`src/main/utils2.c:320`) | sets the bit; 0x2C or 0x30 sets both, 0x37 or 0x39 sets both | the evolution's best move (at most 0x39, `src/evl/evl.c:1418-1449`), battle learning, the new-game Agumon and Gabumon (2, 0x2B), scripts, brain training |
| `unlearnMove` (`src/main/utils2.c:519`) | clears with a 16-bit mask (section 12) | `lostAllLives` only, ids below 0x3A that are set |
| `getNumMasteredMoves` (`src/main/evolution.c:1038`) | counts all 64 bits: the evolutions' tech count. The port adds the learned pack moves to it (Ruling M4): `dw.content:tech_count` is a call-original wrap that adds the popcount of the arena's `LEARNED_EXTRA` to the stock count, held at 127 (`docs/INTERNALS.md` 3.6 "The move pages"), and the native choosers add the same count, held at 127 too; stock saves and a session with no pack move count 64 bits only | - |
| `loadSavegame`, `writeSavegame` (`src/main/main_menu.c:5024, 5088`) | copy the 16 bytes (the two words and the two after them) to and from the save | - |

An id past 63 indexes past the two words: `hasMove` and `learnMove` would read and write `unk1`, `unk2`, the name and
on (`include/dw/entity.h:113-118`). No stock caller passes one [decomp].

The Tech grid's marks (`renderDigimonMoveBox`, `src/main/game_menu.c:3183-3315`) walk the partner's sorted move list
alongside the cells, ids 0x00-0x38 with 0x30 skipped, so a list holding 0x30 stops the walk there and greys every
later cell, its own moves included [decomp]. No stock row holds 0x30 beside any of 0x31-0x38: the rows holding 0x30
or 0x39 are Numemon, SkullGreymon (26 and 148), Unimon, Centarumon, ShimaUnimon and Geremon [disc 2026-11-25].

## 17. Items

An item is an id 0-127, the row index of `ITEM_PARA` (`0x801269DC`, 32 B rows: name, price, merit price, sort
category, use gate `itemColor` +0x1C, `droppable` +0x1D) and of its sibling tables `ITEM_DESCS` (`0x801279DC`, one
`char*` each, US), `ITEM_CLUT_DATA` (`0x80127BDC`, u8) and `ITEM_FUNCTIONS` (`0x80127C88`, the use handler)
(`include/dw/item.h:10-21`, `src/main/item.c:745-2062`). 0xFF means none everywhere an id is kept: the bag, the item
in hand, dropped items, chests, drop rolls, menu lists (`src/main/item.c:2393-2473`, `:2562-2637`). The icons are
`ITEM.TIM`, 128 cells of 16x16 4-bit at VRAM (320, 0), 64 x 128 halfwords; `setItemTexture` (`0x800E5DFC`) samples
cell u = (id % 16) * 16, v = (id / 16) * 16 of the page at (320, 0) with CLUT (224, 488 + `ITEM_CLUT_DATA[id]`)
(`src/main/utils2.c:288-307`) [disc: `ITEM.TIM`'s header; run 2026-12-03, `verify_items.py vram_survey`: its image
is at (320, 0) in every dump].

### 17.1 An id over 127 in the stock game

No stock reader bounds an item id, and every table above has 128 rows, so an id 128-254 reads whatever follows its
table [decomp]:

- **The row.** `ITEM_PARA[130]` (`0x80127A1C`) is `ITEM_DESCS[16..23]`: its name is pointer bytes, its value -2146282280,
  merit price 21748, sort -32750, `itemColor` 16, `droppable` 85 [run 2026-12-03, `verify_items.py stock_probe`, read
  live].
- **The description.** `ITEM_DESCS[130]` is 0x04070608, bytes 8-11 of `ITEM_CLUT_DATA` [run, same]; `ITEM_DESCS[128]`
  is 0x03120100 [disc, the recon]. Neither is a RAM address. On the console that read is past the 8 MB RAM mirror, a
  bus error [inferred from the PS1 memory map, not run on hardware].
- **The rest.** `ITEM_CLUT_DATA[130]` is 0x15 (`EVOLUTION_ITEM_TARGET[2]`), `ITEM_FUNCTIONS[130]` is 0 [run, same].
  `ITEM_FUNCTIONS[128]` is 0x4E554F53 (sound-table text) and `[137]` 0x801474C4 (RAM, not code); of 128-254, 51 rows read
  as usable (`itemColor` 0-2) and 2 as droppable [disc, the recon].

**What the port draws** [run 2026-12-03, `verify_items.py stock_probe`, port 7882, read from frames:
`build-debug/verify_content/items_stock_probe/`]. Bag slot 0 set to (130, 1). Opening the bag puts the cursor on slot
0 (`createInventoryView` resets `INVENTORY_POINTER`, `src/main/inventory.c:501`), so its description is read at once:
the name draws as `HT` followed by triangles and `T`s (the pointer bytes), in a blue text colour (colour
`itemColor` + 5 = 21, `src/main/inventory.c:592-596`); the icon is a red and brown tile of UI art, cell (32, 128) of the
page, below `ITEM.TIM`; the description box stays empty. Moving the cursor off and back on and closing the bag change
nothing, and the game runs on after each step. The port reads 0x04070608 without faulting, where the console would
not (above). Use does nothing: `itemColor` 16 is neither 0 nor 2 (`src/main/inventory.c:887-905`).

**Why a card must never hold one.** On the stock game, whether unmodded or this port with a pack missing:
- hovering it in the bag reads the bad description pointer: a crash on the console (above);
- selling it pays `value >> 1` bits, here -1073141140 (sellable because `droppable` is not 0;
  `src/main/script_common.c:765-790`, `:1982-1995`) [inferred from the row read above];
- Use calls whatever `ITEM_FUNCTIONS[id]` holds: a wild jump for most ids [disc, the recon];
- the Item Keeper keeps 128 counters by id at `scriptState.smth[0x54..0xD3]`, so a deposit of id 128-254 writes into
  the saved card counts and story triggers (`include/dw/script.h:158-164`, `src/shop/script_menu.c:2083-2229`)
  [inferred].

So a pack item must never reach the card as its id: the Part 7 design has the content system's saves write it as an
empty slot and keep it in the record (`docs/superpowers/specs/2026-12-02-items-from-files-design.md`; built in
Part 7 Phase A, 17.6 and docs/CONTENT.md "Saves").

### 17.2 Room in VRAM for pack item icons

A pack item's icon needs a 16x16 4-bit cell (4 x 16 halfwords) in one texture page that `setItemTexture`'s sampler can
reach: x a multiple of 64, y 0 or 256, u and v under 256, and a 16-entry CLUT at x a multiple of 16. The survey looked
for one by dumping the whole of VRAM (1024 x 512 halfwords, `vram_peek` in 128 x 128 tiles) twice, 2 s apart, in each
scene below, into `<build>/verify_items/vram_<scene>_<n>.bin` (n 1, 2; `_gpu` beside each is the same read through
`gl_fbo_peek`) [run 2026-12-03, `verify_items.py vram_survey`, port 7880, stock game, widescreen 16:9, OpenGL]:

| Scene | Dumps |
|---|---|
| the field on row 204 (TWNA01, File City, CONTINUE) | `vram_field_204_*` |
| the bag open (6 stacks set in, so icons show) | `vram_bag_*` |
| the field on row 218 (ROOM08, Jijimon's house: four NPC species, model slots k 0-3) | `vram_field_218_*` |
| the field on row 131 (GIAS06B, Gear Savanna) | `vram_field_131_*` |
| the Market Manager's buy list and sell list (row 131, counter cell (48, 39), DG section 0x52) | `vram_shop_buy_*`, `vram_shop_sell_*` |
| a battle, 600 frames in, its item menu open | `vram_battle_bag_*` |
| an item dropped by the beaten enemy, on the field | `vram_dropped_*` |
| its pickup box | `vram_pickup_*` |
| the field after the pickup | `vram_field_after_battle_*` |
| the Item Keeper's two panes (row 211, ROOM02, counter cell (51, 49), DG section 0x51) | `vram_keeper_left_*`, `vram_keeper_right_*` |

The bag's Drop does not make a dropped item: `tickInventoryUI` case 7 only calls `removeItem`
(`src/main/inventory.c:419-428`), and the run checks that Drop empties the slot and leaves `DROPPED_ITEMS`
(`0x8013D4E0`) as it was. The dropped-item scene comes from a battle drop instead (the enemy's `dropChance` set to 100).

ITEM.TIM's image is at (320, 0) in every dump, matching the disc file byte for byte.

**What the dumps show.** 62,051 halfwords are zero in every dump, none of them in a place that no other user claims:

- x 320-383 is the only column GAME.md 10.3 gives to no other user, and it holds `ITEM.TIM` (y 0-127) and the tamer's
  and partner's textures: 2,082 of its halfwords are zero in every dump, scattered, not one whole cell.
- Every page with zero cells belongs to a user the decomp names, and the dumps catch most of them writing. VRAM is not
  cleared on a map change, so a page once written stays written into later scenes.

| Page | Cells zero in every dump | Largest zero rectangle | Owner | Written in |
|---|---|---|---|---|
| (448, 256) | 0 (256 before row 218) | - | NPC model slots k 2-3: page 0x16 + k/2, k taken from 0 (`src/main/model.c:3392-3403`) | `field_218` and every scene after it, 16,352 of 16,384 halfwords |
| (512, 256) | 12 | 48 x 16 at (528, 416) | NPC slot k 4, `SBOY.TIM` | every dump, 12,953 halfwords |
| (576, 256) | 188 | 48 x 128 at (592, 256) | battle effect slots 0-7: page 0x19 + i/8, 32 rows each, i taken from 0 (`src/btl/battle_effect.c:1726-1742`); the Card tab's image (10.3) | `battle_bag` and after, 3,654 halfwords over rows 256-511 |
| (640, 256) | 214 | 64 x 192 at (640, 320) | battle effect slots 8-15; the Card tab's image at x 640-650, y 256-435 | `battle_bag` and after, rows 256-319 (slots 8 and 9) |
| (704, 256) | 74 | 29 x 99 at (739, 337) | text | the bag, the lists and the boxes |
| (768, 256), (832, 256), (960, 256) | 53, 25, 21 | 30 x 80 at (802, 432) the largest | the tile window (to y 383), effect and HUD TIMs below it | - |
| (0, 256) to (256, 256) | 4 to 16 | 32 x 32 at (288, 480) the largest | the frame buffers and their CLUTs (y 480-511) | - |

The one large area no scene wrote, (640, 320) 64 x 192 (192 cells), passes the brief's test (zero in all 48 dumps)
and is rejected here on the decomp alone: it is battle effect slots 10-15. The survey's battle took ten slots: the
64 x 32 bands of slots 0-9 are written in `vram_battle_bag_1.bin` and those of 10-15 are empty [run, same, read from
the dump], and a battle whose moves load more effect textures takes the rest, up to 16
(`src/btl/battle_effect.c:1727-1731`). The other writer found is the Card tab's `CARD.ALL` image at x 640-650: of
1,021 TIMs on the disc (the four `.STR` movies not scanned), its 66 are the only ones whose header lands in that
rectangle [disc 2026-12-03, a TIM header scan]. Not checked: the texture animations' `MoveImage` targets, which come
from map data (`src/main/anim.c:116`, `:331`). It is also the port's own widescreen sliver column: x 651-703, rows
256-495 (`DW_SLIVER_X`, `DW_SLIVER_Y`, `dw_ws_sliver.c:119-122`) [source]. So the area is free only while no battle has
loaded more than ten effects since the slots were last reset and no sliver is drawn, which a pack icon cannot rely on.

**Decision record.** No free region: no 64 x 160 block and no 32 cells with their CLUT rows are free. Every page the
stock game leaves zero in these scenes belongs to a user that writes it in another scene or on another map, and the
column outside every user (x 320-383) holds the icons and the tamer's and partner's textures. So a pack icon takes no
VRAM of its own: each draw borrows one stock `ITEM.TIM` cell and its CLUT row for the length of that one primitive, by
GP0 0xA0 uploads spliced around the primitive in the ordering table (load the icon, draw, put the stock words back)
[ruling 2026-12-03]. That works because the runtime runs a CPU-to-VRAM copy where it meets it inside a DMA linked list,
in order with the draws around it: the walk hands each node's words to GP0 (`psxrecomp/runtime/src/dma.c:767-771`),
which runs 0xA0-0xBF as `gp0_exec_cpu_to_vram` (`psxrecomp/runtime/src/gpu.c:6679-6696`, dispatched at `:7916-7924`), and the OpenGL pass journals it before its payload lands (`gl_renderer_pass_note_upload_open`, same
function) [source].

- `mode` = borrowed (no free region; ruling 2026-12-03)
- `cell` = (372, 112): Giga Hand's (item 125, u 208, v 112 of the page at (320, 0)), 4 x 16 halfwords
- `clut` = (224, 492): Giga Hand's row, `ITEM_CLUT_DATA[125]` = 4 [disc: `ITEM_CLUT_DATA`, `\ETCDAT\ITEM.TIM`]

Why Giga Hand: a stock cell is only ever borrowed for the length of one pack primitive, so any cell works, including
one drawn in the same frame (each restore puts ITEM.TIM's words back before the next prim in the list): the `icon`
mode draws Giga Hand and the gem in one frame and Giga Hand keeps its stock pixels. Giga Hand is a rare one to have on
screen at all: no enemy drops it and its price is 0 (`ITEM_PARA[125]`), and only the Expanded Roster makes it usable
(`tools/gen_roster_mod.py` step 8). Its column 13 keeps it off the 15-pixel-wide column 15 and its row 7 off the
15-high row 15 (`setItemTexture`'s w/h cut). ITEM.TIM is not at the disc's root: its ISO path is
`\ETCDAT\ITEM.TIM` (LBA 7470, 17184 B) [disc 2026-12-03, ISO directory walk], which the runtime reads at activation for
the restore words.

**How a pack icon is drawn** (`content/content_items.cpp`) [source; run 2026-12-03, `verify_items.py icon`,
`icon_battle`, port 7890, OpenGL, dithering off]:

- `setItemTexture` (`0x800E5DFC`) has two callers: `renderItemSprite` (`src/main/utils2.c:269-286`: the bag and the
  battle item menu, `renderInventoryTop`, `src/main/inventory.c:586-592`; the shop's lists,
  `src/main/script_common.c:965`, `:2338`) and `renderOverworldItem` (`src/main/item.c:2475-2505`: the item in hand,
  `src/main/game_menu.c:2257`, and a dropped item through `renderDroppedItem`, the field object `0x195` that
  `spawnItem` adds to `WORLD_OBJECTS`, `src/main/item.c:2430`, `:2440-2453`). An override (`dw.content:item_icon`) declines for ids 0-127; for
  128-254 it writes the prim's UVs, CLUT and tpage for the borrowed cell and records the prim's address in a list in
  the guest packet block (`psx_mod_alloc_gpu_dma_memory`), so savestates, rewind and the 60 fps redraw carry it. Smooth
  60 FPS's in-between images were dumped (`render_pass_dump`) in the bag, the battle item menu and the field: each shows
  the gem's icon in its cell, never Giga Hand's, and on the field each equals its frame's own image inside the gem's and
  Giga Hand's drawings [run 2026-12-03, `verify_items.py icon --smooth60`, `icon_battle --smooth60`, native internal
  resolution]. The same proofs pass at 16:9 native-wide (the native-wide screenshot; the field HUD's clock sits at the
  screen's left edge there, the 4:3 view on columns 53-372) and on the Software renderer [run 2026-12-03, `icon --wide`,
  `icon_battle --wide`, `icon --renderer software`, `icon_battle --renderer software`].
- `GsDrawOt` (`0x80098808`, `lw a0, 16(a0); jal DrawOTag`) hands the frame's ordering table to the GPU in the field and
  in battle (`gameLoop`, `BTL_battleTickFrame`, 10.1). A call-original override (`dw.content:item_icon_ot`) first
  splices each recorded prim that still carries the borrowed signature: three nodes in half the block (load: GP0 0xA0
  of the icon's cell and of its CLUT row, then GP0 0x01; draw: the POLY_FT4's 9 words; restore: the same two uploads
  of ITEM.TIM's words), the prim's own tag turned length 0 linking to the load node, the restore node linking on to the
  prim's old next. 64 icons a frame; past that, an unbound value, or a file that broke since loading, the prim is left
  length 0 (nothing drawn) and logged once.
- On the field, four tiles east of the tamer on the CONTINUE map, the frames with and without the gem differ in a 25 x 16 px
  box of the 4:3 screenshot (the west Giga Hand's change, its icon swapped, a 16 x 16 box), and the gem's drawing is exactly what a stock Giga
  Hand with the gem's icon loaded draws in its place (the screenshots equal outside the west Giga Hand) [run
  2026-12-03, `verify_items.py icon`]. Not measured: the close-up path where `renderOverworldItem` cuts the UVs to
  15 x 15 (the splice's signature leaves u1-u3, v1-v3 unchecked so it still applies).
- Inside the bag box the screen does not show 5-bit colour widened by `<< 3`: Giga Hand's 24 shows as 18, 80 as 74,
  144 as 141 on the same screenshot, monotonic and the same at every place (tests compare against a reference frame or
  by each colour's consistency and order, never by absolute value); the renderer's dithering (host option, default
  mode 1) is set to 0 for exact pixels [run 2026-12-03, `verify_items.py icon`].

### 17.3 The four tables, their rows and the use gate

**The row** (`ItemPara`, 32 B, `include/dw/item.h:10-21`; `fill_item` in `content/content_items.cpp` writes it)
[decomp]: the name, 20 bytes of game text, at +0; `price` (word) at +0x14; `meritPrice` (u16, 0 = not in the merit shop,
`src/shop/script_menu.c:1501-1509`) at +0x18; the sort group (u16, 0 heal, 1 cure, 2 food, 3 disk, 4 evolution, 5 misc)
at +0x1A; `itemColor`, the use gate, at +0x1C; `droppable` at +0x1D. The use gate: 0 usable in the field, 1 in battle,
2 both, 0xFF none (a key item). The bag's Use is offered only for 0 and 2, the battle's item menu for 1 and 2
(`src/main/inventory.c:880-905`).

**The relocation.** All four tables live in the content arena at 255 rows (`ITEM_PARA` 32 x 255 at arena +0x23300,
`ITEM_DESCS` 4 x 255 at +0x252E0, `ITEM_CLUT_DATA` 1 x 255 at +0x256E0, `ITEM_FUNCTIONS` 4 x 255 at +0x257E0), rows 0-127
copied from the disc's tables at every fill and rows 128-254 the pack slots; `dw.core` retargets every reader. The
census is 39 sites, 38 retargeted and 1 kept, each proven by address and (for `ITEM_PARA`) field offset at
generation (`tools/gen_content_core.py`) [decomp, proof by generator]:

| Table | Executable | Overlays |
|---|---|---|
| `ITEM_PARA` | 24 | battle 1 (`BTL_appendItemDroppedText`), fishing 6 |
| `ITEM_DESCS` | 3 | |
| `ITEM_CLUT_DATA` | 1 retargeted (`setItemTexture`, `0x800E5E84`) and 1 kept | fishing 1 (`FISH_drawBaitSprite`) |
| `ITEM_FUNCTIONS` | 2 (`partnerTickFeedItem`, `tickThrownItem`) | |

Of the 31 `ITEM_PARA` sites, 18 read the name at offset 0, 4 `price`, 3 `meritPrice`, 3 the sort, 2 `droppable` and 1
the gate. The one kept site is `partnerWillRefuseItem` (`0x800A745C`): it reads `EVOLUTION_ITEM_TARGET[id]` as `ITEM_CLUT_DATA` +
0x39 + id - 0x80, the US alias of the table that follows `ITEM_CLUT_DATA` (`0x80127C5C`, `src/main/partner_impl.c:1426-1429`),
which is not relocated; the alias stays on the stock bytes [decomp]. No word of the executable or of any overlay points
into 0x801269DC-0x80127E88 and `gp` +- 0x8000 does not reach it, so there is no hidden reader [disc, `gen_content_core.py`
`check_item_data_refs`, 2026-12-03]. No site lies in `handleDoubleFloppy` or `itemKeeperFillItemList` (so their
overrides may stand, 17.4), and `setItemTexture` holds exactly the one (17.2).

**Proof.** With the stock tables scribbled (names, prices, descriptions, CLUT bytes, handlers) right after the fill,
the bag's screenshot, a Small Recovery used in the field and one thrown in battle, the shop's sell price and the end box's
drop line are the same as in an unscribbled session; no resident code in the executable or in the battle overlay window
materialises a stock table's address but the kept alias [run 2026-12-03, `verify_items.py parity`, port 7900]. So every
image but FISH is proven in the game; FISH's seven sites are proven statically only (the census, their addresses and
field offsets), because no tool drives fishing. The bag's screenshot compare is masked: every figure's box is left out
(the tamer's bag animation runs behind the list), so about 90% of the frame is compared at least (74,796 of 76,800 pixels
in the run), not all of it.

**Rows 128-254 as the fill leaves them** (an unbound slot): a zero `ITEM_PARA` row with the gate 0xFF; `ITEM_DESCS`
pointing at the slot's own empty 48-byte text row (never 0, so reading it cannot fault); `ITEM_CLUT_DATA` 0;
`ITEM_FUNCTIONS` `handleDoubleFloppy` (`0x800C4950`). A bound slot has the item's name, price, merit price, sort (food
as misc, 17.10), droppable and description, its CLUT byte 0 and its handler the same `handleDoubleFloppy` [source,
`content_items.cpp` `fill_item`; run 2026-12-03, `verify_items.py give`: the rows read live]. Its gate was 0xFF whatever
`use` said in Phase A; since Phase B it is `use`'s, field 0, battle 1, both 2, none 0xFF (17.7) [source, `fill_item`;
run 2026-12-04, `verify_item_effects.py gate`: the gem (none) 0xFF, salve and chip (field) 0, antidote (battle) 1, tonic
(both) 2].

### 17.4 Use: the dispatch and the refusal of an id over 127

**Where an item is used** [decomp]:
- In the field the bag's Use (`INVENTORY_ACTION` 5, gated by `itemColor`) calls `startFeedingItem` (`0x800BA418`), which
  sets `TAMER_ITEM`'s type and the tamer and partner states; `partnerWillRefuseItem` (`0x800A72B0`) decides a refusal
  first (`src/main/partner_impl.c:1431-1492`), then `partnerTickFeedItem` (`0x800DDEC0`) sub-state 6 calls
  `ITEM_FUNCTIONS[type](type)`, `removeOneSelectedItem`, `removeTamerItem` and `partnerHandleFoodFeed(type)`
  (`src/main/partner.c:494-510`).
- In battle `startThrowingItem` (`0x800F0490`) starts `tickThrownItem` (`0x800F04F0`), which calls the same function after
  0x18 ticks, then the particles and `removeTamerItem` (`src/main/main.c:4244-4285`).
- Both calls are `lw` and `jalr` (`0x800DE1F8`, `0x800F06B4`) with a null test, so an override placed on a handler's
  address fires from both [disc].

**What the port does with an id of 128 or more.** Every pack row's function is `handleDoubleFloppy` (`src/main/item.c:2351`,
+1500 HP and MP), the one handler with no `dw.core` word inside it. The override `dw.content:item_use` on its first
instruction declines every id below 128 (the stock body runs) and claims every call with an id of 128 or more, so
Double Floppy's heal can never run for a pack item. In Phase A it did nothing but log `used <key>: effects come with
Part 7 Phase B` once per key, and with the use gate 0xFF no menu reached it, nor did anything else call the handler
with such an id: the bag's Use is not offered (`itemColor` 0xFF is neither 0 nor 2), the battle item menu likewise
[decomp; run 2026-12-03, `verify_items.py give`: the override is registered and guarded, 0 guard misses]. Phase B lifts
the gate and runs the item's effects there (17.7), wraps `partnerWillRefuseItem` with a call-original override, and
leaves `partnerHandleFoodFeed` alone, doing its work in the handler (17.8).

### 17.5 The 128-sized stock state a pack item must stay out of

Every structure below holds 128 entries by item id, so an id 128-254 reads or writes past it (17.1). In Phase A the port
keeps a pack item out of each [decomp unless tagged]:

- **The Item Keeper's counters**, `scriptState.smth[0x54..0xD3]` (`include/dw/script.h:158-164`): 128 bytes by id, and
  0x54 + 128 is 0xD4, the end of `smth`, so an id 128-160 would index `cards[]` and 161-254 `triggers[]`, both saved
  [computed from the struct]. The port's wrap on `itemKeeperFillItemList` (`0x80107444`, call-original) takes
  the move flag off every bag entry 128-254, and every move path refuses an entry without it (`src/shop/script_menu.c:2075`,
  `:2096`, `:2129`, `:2156`, `:2195`, `:2218`) [run 2026-12-03, `verify_items.py keeper`: see 17.6].
- **The shop's stock triggers**, 0x180 + id, set by the shop NPC's script (`src/main/script_common.c:719-722`, `:1639-1644`).
  An id of 128 or more would read triggers 0x200 and up, the raised flags (9.6) [computed]. Stock loops stop at 128, and
  a pack row in a buy list asks none: a buy writes no trigger (17.11), nor does the sale [run 2026-12-03,
  `verify_items.py sell`: triggers 0x180-0x27F unchanged; run 2026-12-04, `verify_items.py buy`: the same after buying
  two pack items].
- **The shop's list buffer** is 0x100 bytes, 128 (id, flag) pairs (`openShop`, `src/main/script_common.c:1629-1631`).
  The port does not grow it: its wrap on `shopFillBuyItemList` stops at 128 rows with one logged line. The fullest stock
  shop lists 19, so 109 pack rows fit (17.11) [decomp; the stop is not run: it needs more than 121 `sold_at` items].
- **Mojyamon's trade.** His lists are fixed (`MOJYAMON_ITEMS_GIVE` and `GET`, 12 each, `src/shop/script_menu.c:230-240`), and
  the builder that draws them packs `item | 0x80` and masks `item &= 0x7F` (`calculateItemListStrings`,
  `src/main/script_common.c:1585-1593`): an id of 128 or more cannot appear in that list, so a pack item is never offered
  in a trade [decomp; not run]. The other list builders (`calculateItemMenuStrings`, `:2563-2600`) keep the full id byte and put
  the flag in the count byte, so the buy, sell, merit, Keeper and recycle lists can hold 128-254 [decomp].
- **The merit shop** lists every id below 0x80 whose `meritPrice` is not 0 (`src/shop/script_menu.c:1474-1530`), so a pack
  item is not in it by itself; Phase C's wrap appends the pack items with a `merit_price` (17.11) [decomp; run
  2026-12-04, `verify_items.py merit`].
- **The recycle shop** keeps its stock by `RECYCLABLE_ITEMS` index (78 entries, `0x8012FE78`; `smth[6..83]`), and
  `getRecycleId` returns 0xFF for an id it does not know (`src/main/script_common.c:1327-1397`). An item lost on defeat (30% of
  the filled slots) goes to the shop only if it is recyclable, else it is destroyed: a pack item lost on defeat is destroyed
  by the stock rule, and no port code changes that [decomp; not run].

### 17.6 Where an item id lives, giveItem, the shop and the Item Keeper

**Where an id is kept.** These are every place the content system's item slots count as naming an item (the reference
rule, `content/content_slots.h`; the scan is `content/content_items.cpp`) [decomp]:

- the bag, `INVENTORY` (`0x8013D474`): `types[30]`, `amounts[30]`, `names[30]` (each slot's text cell), `size` at +0x5A;
  only `types[0..size)` count (`include/dw/item.h:41-50`);
- the item in hand, `TAMER_ITEM` (`0x8013D4D0`): its `worldItem.type` at +8, 0xFF none (`removeTamerItem`,
  `src/main/item.c:2655-2661`);
- items on the field, `DROPPED_ITEMS[11]` (`0x8013D4E0`, 16 B: sprite `SVECTOR`, type at +8, `tileX`, `tileY`);
  `changeMap` calls `clearDroppedItems` before the next map loads (`src/main/map.c:5331-5335`), so none outlives a map
  change [run 2026-12-03, `verify_items.py release`: an entry written there was gone after the first door change];
- chests, `CHEST_ARRAY[8]` (`0x80150F00`, 56 B, `item` at +50; 0xFF at every map's reset, `src/main/map_object.c:290`);
- the shop and Item Keeper lists, the (id, count) pairs of `ITEM_MENU_LEFT` / `ITEM_MENU_RIGHT` (`0x80134F68`,
  `0x80134F6C`: `ItemMenuBox*`, `buf` +0, `itemCount` u8 +8, `topRow` +9, `cursor` +10; `include/dw/script.h:194`);
  `destroyItemMenuBox` frees both and zeroes the pointer (`src/main/script_common.c:1750-1755`);
- `SHOP_ITEM_TYPE` (`0x80134F78`), the row last chosen in a list. Nothing clears it after a sale, so it still names a
  sold item when the shop is gone; every reader runs while a list exists (the amount box, its name and icon, the sale,
  `src/main/script_common.c:965`, `:1033`, `:1519`), so it counts only while a list box exists [run 2026-12-03,
  `verify_items.py sell`: it still read the sold gem's value after the shop routine ended];
- the Digimon rows' `drop_item`, `DIGIMON_DATA[type].dropItem` (+0x21, 17.12): a bound row's pinned drop byte, and any
  stock row's, count as naming that item [run 2026-12-04, `verify_items.py drop`].

**giveItem's rule** (`src/main/item.c:2562-2614`) [decomp]. If a bag slot below `size` holds the type, its amount grows
to at most 99, and nothing is added when it already holds 99 (returns 0). Otherwise the first slot below `size` whose
type is 0xFF takes (type, amount), and its name cell is the first cell 0..`size`-1 that no slot's `names` uses. The
field pickup first calls `giveItem(type, 0)` as its room test, which makes a stack of 0 for a new type, then
`pickupItem` gives 1 (`src/main/tamer.c:1449`, `src/main/item.c:2641-2649`). `content item give` (test builds) writes
the bag by this rule [run 2026-12-03, `verify_items.py give`: a hole at slot 1 and name cells 1, -, 0 gave slot 1,
cell 2; 99 more capped the stack at 99]. `removeItem` empties every slot holding
the type once its amount runs out (`:2616-2637`).

**The shop's sell list** (`shopFillSellItemList`, `src/main/script_common.c:764-795`) lists every bag slot and flags a
stack 0x80 (sellable) when its `droppable` is not 0. The sale pays `amount * (value >> 1)` and calls `removeItem`
(`:1985-1993`, `:1512-1519`); no trigger is written [run 2026-12-03, `verify_items.py sell`: a pack item of price
100 sold for 50, triggers 0x180-0x27F unchanged]. A stack whose `droppable` is 0 is listed without the flag, and
`createItemMenuAmountBox` refuses it (`:1988`: no amount box, `playSound(0, 0xb)` instead) [code]. The bag's Drop
also needs `droppable == 1` (`src/main/inventory.c:245`, `:915`) [code]. The loss-on-defeat item loss
(`handleItemLoss`, `src/main/script_common.c` about 1327-1381) does not read `droppable` [code].

**The Item Keeper's panes** (`src/shop/script_menu.c:1536-1608`, `:1965-2229`) [decomp]. The left pane is his 128
counters, `smth[0x54 + id]`, an entry flagged 0x80 when the bag has a free slot or a stack of it under 99. The right
pane is every bag slot: (id, amount), flagged 0x80 unless his counter for the id is 99, and (0xFF, 0) for an empty slot.
Left and right on the pad set the focus, `MAIN_D_80134F90` (`0x80134F90`, 0 his pane, 1 the bag's); confirm moves one,
the alternate button ten, the 0x80 button the stack (`keeperMoveOne`, `keeperMoveTen`, `keeperMoveStack`), each of
which refuses an entry without the 0x80 flag. For an id 128-254 the right pane reads the flag's counter past his 128,
in `cards[]` and `triggers[]`, and a deposit would add to it there (17.1). The content system's wrap of
`itemKeeperFillItemList` takes the flag off every right-pane entry 128-254 after each fill, so the deposit is refused
and those bytes are untouched [run 2026-12-03, `verify_items.py keeper`: a confirm on the pack stack left the bag,
`smth[0x54..0xD3]`, `cards[]` and `triggers[]` byte-identical, its entry still unflagged after the refill a stock
deposit made (the counter byte its flag reads was 0, not 99); the stock stack beside it deposited one].

### 17.7 What the stock handlers do, and the use gate

`ITEM_FUNCTIONS` (`src/main/item.c:1932-2062`) points ids 0-3 at `handleHPHealingItem`, 4-6 at `handleMPHealingItem`, 7
at `handleDoubleFloppy`, 8-10, 13 and 14 at `handleStatusItems`, 11-12 at `handleRestore`, 15-21 at the buff disks,
22-37 at `handleChips`, 38-70 and 121-122 at `handleFood`, 71-114 and 125-127 at `handleEvoItems`, and the rest at
nothing. `addWithLimit(v, amount, limit)` adds and caps on top only (`:2929`). Each handler [decomp]:

- **HP and MP** (`handleHPHealingItem` `:2377`, `handleMPHealingItem` `:2366`, `handleDoubleFloppy` `:2351`): nothing
  when the current HP is 0; else the current HP or MP plus `HEALING_VALUES[idx]` (`0x8013435C`, {500, 1500, 5000,
  9999}), capped at the base (max) HP or MP; a floating number in battle (`GAME_STATE` 1); then
  `addHealingParticleEffect` with `HEAL_EFFECT_VARIANT[idx]` ({0, 0, 1, 1}). Double Floppy ignores its id and adds 1500
  to both.
- **Cures** (`handleStatusItems` `:2218`, `handleMedicineHealing` `:2937`): nothing at HP 0. Various (8) calls
  `BTL_healStatusEffect(1)`; Omnipotent (9) cures in battle, then calls `handleDoubleFloppy(9)`. Bandage (13) and
  Medicine (14) clear `injured` (condition 0x20) with its timer and `sick` (0x40) with the sickness and area timers,
  Bandage the sickness at 20%, and draw the particle only when the sickness was cured.
- **Restore** (`handleRestore` `:2315`, id 0xB half, 0xC full): in battle `BTL_removeDeathCountdown`; at HP 0
  `startAnimation(partner, 0x2C)`, the get-up; base HP / 2, or 9999 with `BTL_healStatusEffect(0)` in battle, capped at
  the base HP; the floating number in battle; particle variant 1. Any other id leaves the amount unset.
- **Chips** (`handleChips` `:2248`): base stats only, off, def, speed and brain capped at 999, HP and MP at 9999; the
  current HP and MP are untouched.
- **Food** (`handleFood` `:2685-2927`): a switch of constants, no table, then 8.4's epilogue: favourite food x1.4 energy
  and +2 happiness, energy capped at `RAISE_DATA[type].energyCap`, `reduceTiredness` (subtracts, floored at 0, no top
  cap), happiness and discipline capped at 100 with no floor, weight kept in 1-99, `poopLevel` - 1, `setTrainingBoost`
  always (a food without a boost cancels a running one), a sickness roll always, lifetime added unclamped.
- **Evolution** (`handleEvoItems` `:2190-2216`): ids 0x7D-0x7F set `EVOLUTION_TARGET` (i16 `0x80134E50`) to 0x40, 0x3F
  and 0x41; a lower id takes `EVOLUTION_ITEM_TARGET[id - 0x47]` and returns without a word unless that target's level -
  1 is the partner's; then `HAS_USED_EVOITEM` (u8 `0x80134E52`) = 1, `removeTamerItem`, `closeInventoryBoxes`,
  `tamerSetState(6)` and `partnerSetState(0xD)`.

None is safe with an id of 128 or more: the HP and MP handlers read `HEALING_VALUES` and `HEAL_EFFECT_VARIANT` far past
their 4 entries, Double Floppy heals 1500 whatever the id, `handleRestore` adds an unset amount, and `handleEvoItems`
leaves `EVOLUTION_TARGET` as it was (-1 from boot, `src/main/partner_impl.c:420-432`) but still sets the flag and starts
the sequence [decomp]. So `item_use` keeps declining every id below 128 (Omnipotent's own call included) and runs a pack
item's effects in C, `content_effects_run` (`content/content_items.cpp`), each the stock rule with the item's numbers
[source]:
- `heal` is the HP and MP rule, its particle variant 1 when the larger amount is 5000 or more [run 2026-12-04,
  `verify_item_effects.py heal`: one rise of 700 HP and of 300 MP in the field and in battle; from base - 100 it rose
  100, capped at base HP and MP; thrown at a fallen partner, HP stayed 0 and the tonic was gone].
- `cure` is Various's and Medicine's at 100%; `status` only in battle, since the field has no status, only the condition
  bits [run 2026-12-04, `verify_item_effects.py cure`: condition 0x20 and 0x40 and their timers cleared in the field, a
  poison cleared in battle]. Unlike Bandage it draws the particle whenever it clears either bit, an injury alone
  included [source; not run].
- `revive` is `handleRestore`'s [run 2026-12-04, `verify_item_effects.py revive`: thrown at a fallen partner, animation
  0x2C, the countdown's object removed, HP to base HP, a poison cured, and the fight went on].
- `stat` is the chips' rule [run 2026-12-04, `verify_item_effects.py stat`: offense +30 and base HP +200, current HP and
  MP unchanged; offense 990 + 30 gave 999].
- `food` is the epilogue without the favourite bonus and the sickness roll, its `tiredness` a delta that adds (+ tires);
  the hunger work follows (17.8).
- `evolve` is `handleEvoItems`' work with the target's value (17.8).
- `set_var` has no stock counterpart. A failed effect logs, counts `content.item.effect_failed` and lets the next one
  run [run 2026-12-04, `verify_item_effects.py set_var`: with the pack's 32 variables set, a set_var was refused, logged
  and counted, and the heal after it still applied].

**The use gate** (`ITEM_PARA` +0x1C, `itemColor`) [decomp, `src/main/inventory.c:209-240` `getItemOptionColor`,
`:879-905` `selectOptionMenu`]: the field's Use is taken only for 0 or 2, the battle's only for 1 or 2, any other byte
never; the bag draws the name in text colour `itemColor` + 5. The stock gates (`src/main/item.c:745-1920`): ids 0-7, 9
and 12 both; 8, 10, 11 and 15-21 battle; 13, 14, 22-120, 122 and 125-127 field; 121 (Rain Plant, which runs `handleFood`
in a fight too) both; 123-124 none. The port writes `use`'s gate in `fill_item` and reads the stock gates from the
disc's `ITEM_PARA` (`content_stock_from_iso`) for a stock override's `use`, which may only narrow it: a stock handler
run where its gate never lets it would start an evolution in a fight or call a battle-overlay function in the field
[source; run 2026-12-04, `verify_item_effects.py gate`: in the field the antidote's Use was not taken and the chip's
was; in battle the chip's was not and the antidote's was].

### 17.8 The feed: refusal, the hunger work and evolution

**`partnerWillRefuseItem`** (`0x800A72B0`, `src/main/partner_impl.c:1431-1495`) draws `randomLimit(10)` first whatever
the id; refuses key items 0x73-0x7C (Rain Plant and Steak excepted) and the passive items 0x21-0x25; tests an evolution
item's level (12.2: it refuses only the same level, +2 and -1); accepts the item right after a scold (`ITEM_SCOLD_FLAG`
`0x80134C59` == 2, then cleared, `:1470`); rolls discipline for ids below 0x26; and refuses the favourite food at 20%
when the partner is not hungry. Refused, the partner shakes its head, the item stays in the bag and the handler never
runs (`src/main/partner.c:425-515`). An id of 128 or more falls in no range, so it is accepted unless it is the
favourite food, which no pack item can be (17.12) [decomp; run 2026-12-04, `verify_item_effects.py refuse`: at
discipline 0 a stock Small Recovery was refused 16 times in 20, the pack tonic never].

The port's wrap `dw.content:item_refuse` calls the original first, so stock ids and the RNG draws are unchanged, and
then may turn the accept of an id 128-254 into a refusal (`content_items_refuse`): a `food` with `refuse_when_full`
while the hungry bit (`PARTNER_PARA.condition & 4`) is clear, or an `evolve` that cannot happen (below). The original
spent the after-scold grace on that accept, so a pack refusal writes `ITEM_SCOLD_FLAG` 2 back [source; run 2026-12-04,
`verify_item_effects.py refuse` and `food`: a full partner refused the snack, kept it with nothing changed, one log line
for two refusals on a map and a second after a map load; `evolve`: the flag read 2 after a refused feed].

**`partnerHandleFoodFeed`** (`0x800A7B94`, `src/main/partner_impl.c:1615-1654`) runs after the handler,
`removeOneSelectedItem` and `removeTamerItem` (`src/main/partner.c:504-510`), and does 8.4's hunger work only for the
food range, ids 0x26-0x46, 0x79 and 0x7A; every other id, a pack id included, returns at once [decomp]. Its animation
test's favourite half compares `TAMER_ITEM`'s type after `removeTamerItem` has set it to 0xFF, so only the energy half
fires [decomp, from the order]. The port does the work in its handler instead, which runs first and reads the condition
and the energy live, so the result is the same and the stock call after it still returns early: once a use, after every
effect, on their summed energy, when any `food` has `hunger = true`. Hungry with energy at
`RAISE_DATA[type].energyThreshold` or more: happiness +5, discipline +1, the bit cleared, `setFoodTimer(type)` (a guest
call), starvation 0 and animation 0xB; hungry below it, nothing; not hungry, happiness -3 and discipline -2 [source; run
2026-12-04, `verify_item_effects.py food`: hungry at the threshold - 1, the snack cleared the bit, set the next hunger
hour, gave happiness +5 +5 and animation 0xB; two food effects of energy 10 got the hunger work once; fed while full,
the bun cost -3 and -2 once, as a stock Giant Meat did].

**Evolution.** The caller eats any item it accepted, so a pack `evolve` that cannot happen must be refused in the wrap,
not in the handler. Refused: a `from` list without the partner's key; with no `from`, a target whose `DIGIMON_DATA`
level (+0x1D; a pack target not bound yet, its registry level) is not the partner's + 1, the stock rule without 12.2's
bug; a target that is the partner; a pack target that cannot be bound (an ERROR). Only an accepted target is bound, in
the wrap, so the handler's lookup right after finds the same value. The handler then refs that slot as the pending
target and writes what `handleEvoItems` writes [source; run 2026-12-04, `verify_item_effects.py evolve`: Agumon fed
evo_greymon, `EVOLUTION_TARGET` 5 and `HAS_USED_EVOITEM` 1 at the scene's start; Koromon refused by `from`, the item
kept; Koromon into the tester, its slot bound and still bound after a map load; Agumon refused for the level and for a
target that is the partner; with all 75 Digimon slots pinned, Koromon refused with an ERROR naming the item and the
target]. A failed bind in the handler, and the hunger work skipped after an evolve, are backstops no run reaches: the
loader refuses a `food` beside an `evolve` [source; not run].

### 17.9 Battle: the throw, and base stats put back

In a fight the item box's Use calls `startThrowingItem` (`0x800F0490`, `src/main/main.c:4237-4242`), which takes the
item out of the bag at once, before `tickThrownItem` runs the handler (17.4); no refusal is on that path, and the target
is always the partner, so an item thrown at a fallen partner is spent even when its handler does nothing. `BTL_setup`
copies the six base stats to `INITIAL_COMBAT_STATS` (`src/btl/battle_setup.c:184-194`), and `resetStatsAfterCombat`
(`0x800EDE58`, `src/main/battle_ui.c:488-496`) writes them back after the fight, a win's `STATS_GAINS` added to them
first (`:565-572`): a base stat raised in a fight is lost [decomp]. So the port's `stat`, `food` and `evolve` do nothing
with `GAME_STATE` 1 (an evolution's partner and tamer states would also break the fight), while `heal`, `cure`, `revive`
and `set_var` apply; the battle-overlay calls (`BTL_healStatusEffect` `0x8005ED08`, `BTL_removeDeathCountdown`
`0x80062874`) and the floating numbers are made only then, as the stock handlers make them [source; run 2026-12-04,
`verify_item_effects.py stat`: the brace thrown raised HP 500 and no stat, and after the win the base stats were the
pre-fight ones plus the win's gains; `food`: a thrown bun changed nothing but its count].

### 17.10 Fishing's bait readers

`hasFoodItem` (`0x800E4CFC`, `src/main/fish.c:32-43`) and `FISH_openBaitMenu` (`src/fish/fish.c:1318`, the test at
`:1339`) take every bag item whose sort (`ITEM_PARA` +0x1A) is 2 as bait. A fish bites only bait of its kind
(`src/fish/fish.c:2757`), stock ids all, and the bait is removed when taken (`:3216`). `FISH_drawBaitSprite`
(`0x8007363C`, `:2244-2290`) builds its own POLY_FT4 from the id: page (320, 0), u = (id % 16) * 16, v = (id / 16) * 16,
CLUT row `ITEM_CLUT_DATA[id]` (`:2278`). It never calls `setItemTexture`, so the icon splice (17.2) does not reach it,
and for an id of 128 or more v is 128-240, below `ITEM.TIM`: UI art [decomp]. So a pack item is never bait: `fill_item`
writes `sort = "food"` as misc (5). A stock item overridden to `sort = "food"` gets the real 2 and is drawn right
[source; not run: no tool drives fishing].

### 17.11 The shops: which one is open, the buy list, the merit shop

**How a shop opens** [decomp]. Script op `CALL_ROUTINE 8` runs `openShop` (`0x800FC508`) when trigger 3 is clear and
`openRecycleShop` (`0x8010B648`) when it is set. `openShop` allocates `ITEM_MENU_LEFT` with a 0x100 B buffer (128
(id, flag) pairs); its Buy state calls `shopFillBuyItemList` (`0x800FA834`), whose only caller it is, and the list is
filled again after every purchase. The recycle shop never calls it.

**The stock set is per shop, and the game never says which shop it is.** Every stock shop script does `SET_TRIGGER
0x180 + id` for its list, `UNSET_TRIGGER 3`, `SET_PSTAT 254 <npc>`, `CALL_ROUTINE 8`, then unsets the same triggers
[disc]. So the triggers at `shopFillBuyItemList` time are exactly the open shop's stock, and nothing else tells the shop
apart: the port keys a shop by the map row (`CURRENT_SCREEN_ID`, `0x80134FFE`) and, on row 217, by story value 24
(`*SCRIPT_STATE_PTR + 345 + 24`). `CALL_ROUTINE 8` is in DG 126, 163, 176, 177 and 209 only (every DG.SCN script and
MAPHEAD section decoded; a raw scan for the opcode found no other) [disc]. A pack screen opens one with `shop <name>` (below).

| Shop key | Row | Stock (item ids) | Keeper / story value |
|---|---|---|---|
| `market_manager` | 131 | 1 5 15 16 17 22 39 (7) | fixed (DG 126 section 0x52) |
| `betamon` | 180-203 | 0 1 4 8 22 38 with triggers 204 and 249 set, else 0 4 38 | Betamon (DG 163) |
| `item_shop` | 216 | by level (story value 26): 1: 0 1 4 8 15 16 17 22 32 38; 2-3: + 2 5; 4: + 7 6 11; 5: + 9 3 10 12; plus the keeper's own (9, 3, 12, 10 by story value 25); 11 to 19 rows | DG 176 |
| `secret_*` | 217 | story value 24: 0 Numemon 35 36; 1 Mojyamon 34 37; 2 Mamemon 18 19 20 21; 3 Devimon 29 30 31 | DG 177 |

[disc; run 2026-12-04, `verify_items.py shop_keys`: the port's key for each row, 131, 180, 203, 216, 217 with story value
24 = 0-3, each warped to directly, and `none` on row 204]. The developer menu's "Shop" (DG 209, reached from rows 204 and
218) lists 62 ids and is not one of them. The market manager's own list on the test seed is 1 5 15 16 17 22 39, item 1
costing 500 bits [run 2026-12-04, `buy`]. The fullest real shop lists 19 (item shop, level 5).

**The buy list's rule** (`shopFillBuyItemList`) [decomp]: for each id 0-127 whose trigger is set, a row (id, flag); the
flag is 0 when `ITEM_PARA[id].value` is above the bits, else with a free bag slot 0 when a stack of it holds 99 and 1
otherwise, without one 1 when a stack of it holds under 99. The amount box refuses a flag of 0. A purchase takes
`amount * unit` (x90/100 for a baby partner, stock babies only), calls `giveItem`, writes no trigger; only the recycle
shop (type 2) writes one. The port's wrap `dw.content:shop_buy` (`FO_CREDIT_SELF`, call-original) runs the original, then
appends each pack item whose `sold_at` names the open shop's key, in key order, with that flag rule over the arena
`ITEM_PARA` price and the bag, and ORs the flags into the return value [run 2026-12-04, `verify_items.py buy`: the
market manager's list was the 7 stock rows then the tonic, flag 1; 2 bought took 200 bits and gave (128, 2); one field
use healed 700; the stack stayed bound across a map load; with a stack at 99 the row's flag was 0 and a confirm opened
nothing; with a full bag it was listed with flag 0 and refused; leaving unbought left the value bound until the next map
load freed it; with all 127 item slots bound the list held the 7 stock rows and a stock row still sold, the log naming
the skipped item].

**A shop on a pack screen** (Part 8 Phase C). `CALL_ROUTINE 8` works from a pool row's script as from a stock one: a
hand-assembled talk on row 239 doing `SET_PSTAT 46 1`, `SET_TRIGGER 0x180`, `UNSET_TRIGGER 3`, `SET_PSTAT 254 <talk>`,
`CALL_ROUTINE 8`, then unsetting 0x180 and pstat 46, opened the buy list holding item 0 alone (the `found` gate, trigger
0x180, is item 0's list trigger), one was bought (5000 to 4900 bits, the bag (0, 1)), and the talk ended with control back,
0x180 clear [run 2026-12-06, Task 6 Step 0 probe, port 8851]. With no stock keeper the keeper's lines are MAPHEAD section
0x4C4's: over the list it says "Shop." [run, same]. The script statement `shop <name>` emits exactly those bytes with
pstat 46 = the shop's index + 1; the wrap, on a pool row with pstat 46 above 0, replaces the list with the screen's
`[[shop]]` goods in order (flag rule as above) and writes each good's set price into the arena `ITEM_PARA` price word
(+0x14); unless that shop's Buy pane is up (pstat 46 above 0, `ITEM_MENU_TYPE` 0, the routine in state 1, text mode 0
or 3) the words go back each vblank to the price the fill wrote (a pack item's `price`; a stock row's word as the arena
fill left it, the stock copy with any `[override]` price, kept host-side then), never a guest table read later: the
parity run scribbles the dead stock table, and the map-load sweep once copied its 0 into every stock price [run
2026-12-07, `verify_items.py parity`: failing on ports 8444 and 8480 before this, passing on port 8850 after, the
scribbled session's Small Recovery selling for 50]. Every way from Buy to Sell
passes the Buy/Sell/Quit choice, so Sell's list and amount box read the own price and a sale pays half of it; Buy fills
and prices its list again [run 2026-12-06, `verify_maps.py shop`, port 8858 (session 2: 8859): the list was
med_recovery 1, meat 38, the gem 128, flag 1 each; meat's word 30 against its own 50; the gem bought took 250; at 200
bits the gem's row was flag 0 and a confirm opened nothing; every close put the words back (500, 50, 100); a save state
taken with the list up and loaded after a close, and in a new process, came back with the list up and the set prices,
a meat costing 30 and the gem's amount box 250; Sell after that purchase in the same shop showed the own words (500, 50,
100), the meat's sell box took 25 and the purse gained 25, half its own 50, not half the shop's 30; Buy again had the set
prices]. The same restore runs at a save-state load; at every map load every stock row and every bound pack value is put
back whatever pstat 46 holds, so a shop left by a warp keeps no price [code; neither exercised: both loads in the run
had the Buy pane up, and no load crossed swapped words], and an overridden stock price as the source is not run either.
A pack good no item slot can take is left out with a log line, and a
list left empty that way is guarded by the tick's itemCount 0 check (`script_common.c`) [decomp; neither run].

**The merit shop** [decomp unless tagged]. DG 135 section 0x51 on row 141 calls `CALL_ROUTINE 1` (`openMeritShop`,
`0x8010BC10`) when trigger 122 is set; the section's other branches run when trigger 116 is set (the costume talk) or
neither. `openMeritShop` allocates the item buffer at 0x100 B (128 pairs) and `shopFillMeritItemList` (`0x801072C4`)
lists each id below 0x80 with a merit price: flag 0 when it is above `MERIT` (`0x80134FC4`), else 1 with a free slot,
else 1 when a stack of it is under 99. It is bought one at a time, `MERIT -= price; giveItem(id, 1)`. The counter is the
cell of value 0x51 at (50, 44) of GKYO02's collision grid; a confirm there with trigger 122 set and 116 clear runs the
section, which also takes the Amazing Rod (117) from the bag if it holds one and sets trigger 46 [run 2026-12-04,
`verify_items.py merit`; disc, DG 135]. The stock list on the test seed with 500 merit points was 3, 12, 23-28, 84, 91,
93, 94, 96, 117 (14 rows; rows 23-28 flag 0) [run].
- **The stock quirk:** with a free slot the row is never checked against a 99 stack, so it can be bought: the merit
  points go and `giveItem` adds nothing at 99 [decomp; run 2026-12-04, `merit`: a stock row at a 99 stack kept flag 1].
  The port does not change it for stock rows. A pack merit row is 0 at a 99 stack.
- `dw.content:shop_merit` (`FO_CREDIT_SELF`, call-original) appends every pack item with `merit_price` above 0 after the
  stock rows [run 2026-12-04, `merit`: one bought took 30 merit points (500 to 470) and gave (128, 1); stacks of it
  and of stock item 3 at 99 with a free slot and 9999 points gave flag 0 for the pack row and 1 for the stock row].

### 17.12 Drops

**The game's rule** [decomp]. `battleStatsGainsAndDrops` (`0x800ECEE8`), per enemy, rolls `DIGIMON_DATA[type].dropChance
> randomLimit(100)` and then stores `dropItem` (+0x21) in `droppedItems[i]`, else 0xFF. The end box
(`handleBattleEndBox`) then names each item through `BTL_appendItemDroppedText` (`0x8006291C`), which **reads
`ITEM_NAME(DIGIMON_DATA[e->type].dropItem)` again** instead of the rolled byte, so the row must still hold the real
value then; `spawnDroppedItems` puts the rolled value into the first free `DROPPED_ITEMS` entry (11; none free loses the
drop), and the pickup gives 1. Nothing else reads `dropItem` or `dropChance`. dw.core already retargets the end box's
`DIGIMON_DATA` and item-name reads to the arena [port code].

**What the port does.** A pack item key as `drop_item` is bound when the Digimon's row is filled, and its value written
to +0x21, so nothing runs on the battle path. A stock override pins the item for the session; a pack Digimon's drop is
held while its slot is bound. The slot scan reads +0x21 of arena rows 0-179 and of each bound Digimon slot 180-254. That
is safe because no stock row holds 128-254 there: the vanilla `SLUS_010.32` has none (the largest is 70, 0xFF in none),
and the Expanded Roster's slot 114 is a copy of stock row 115 [disc]. A failed bind writes 0xFF, logs an ERROR and loads
the Digimon.
- Rockmon's stock row is dropItem 57 (Power Ice), dropChance 1; Guaranteed Item Drops writes 100, and a stock override of
  `drop_item` alone keeps it. The first battle of row 166 (MGEN01) is two Rockmon (type 108), both of which fight [run
  2026-12-04, `verify_items.py drop`, three battles].
- With the override: the row held the tonic's value after the fill and after two map loads, the end box read "Rockmon
  dropped Test Tonic" once per enemy, `DROPPED_ITEMS` held the value, the pickup gave one tonic per entry and a field use
  healed 700 [run].
- A pack Digimon (`dw.test:digimon/tester`) bound with the tonic as its drop held it across a map load as partner and
  freed it with its own slot at the next load; with every item slot pinned it still bound, with 0xFF and the ERROR [run].
- **Favourite food.** The refusal odds and the feed animation compare the favourite food by value, so a pinned pack value
  would be recognised there, but the x1.4 energy and +2 happiness live in `handleFood`, which pack food never runs
  (17.7). The port writes 0xFF for a pack key and says so (`not applied yet: <digimon> raise.favorite_food (a pack item
  cannot be a favourite food)`) [decomp; run 2026-12-04, `drop`: the line in the report].

### 17.13 Item 127 on 1.5: the Glimpup Gem

1.5's item 127 reads "Glimpup Gem" in its `ITEM_PARA` (`0x801269DC + 127 * 32`, in 1.5's relocated RAM) and Metalbanana
on the stock game; the conversion asserts the name [converter run]. Its icon is cell 127 of the stock disc's `ITEM.TIM`
(u 240, v 112) with CLUT row `ITEM_CLUT_DATA[127]`, which is 4 on the stock game; the header read as 4-bit, CLUT 16 x
24, image 64 x 128 halfwords, pixels at byte 800 [converter run]. The converted Gem is bound at load like any pack item,
and fed to Agumon it sets `EVOLUTION_TARGET` to Veemon's bound value and `HAS_USED_EVOITEM` to 1, Veemon follows and the
stack drops by one [run 2026-12-04, `verify_dw15_saves.py --case gemtech`: bag 33 x 99 and 5 Gems, converted bag the
same with the Gems bound to 128, stack 5 to 4]. An entry holding only items lines never refuses a load (the refusal
tests the partner's key only), so a converted Agumon-with-Gems save loads with the 1.5 toggle off and its Gems wait
[port code].
