# Internals

How this port's enhancements actually work: what was built, where it lives in
the game, and how to verify or regenerate any of it.

If you only want to play, read [README.md](../README.md).
If you want to build the port, read [DEVELOPING.md](../DEVELOPING.md).

---

## 1. What this project is

`psxrecomp` translates the game's MIPS code into C ahead of time and compiles
it into a native Windows program. That gives three execution tiers — statically
recompiled functions, background-compiled native overlay shards, and an
interpreter as the safety net — and it is why enhancements here can do things a
patch on an emulator cannot: we can hook a guest function by address, allocate
memory the console never had, and change data the game reads, all while the
rest of the game runs natively.

The project ships **no game content**. Every enhancement is a guarded byte patch
expressed in a text manifest, native C in this repository that runs against the
player's own disc, or a map file built from our own scene and art (§3.2).

**Two golden rules, learned the hard way:**

1. **Never ship a patch or code whose target has not been identified in the
   decompilation.** Guessing an address produces a cheat that silently does
   nothing, or corrupts a save. Several inherited codes were wrong exactly this
   way (§6.3).
2. **Overlay RAM is shared.** The game loads sixteen overlays into nine reused
   memory slots, so a per-frame write into an overlay's address range will
   corrupt whichever overlay happens to be resident. Overlay changes must be
   **disc patches**, never RAM pokes.

---

## 2. The two enhancement mechanisms

### 2.1 Declarative patches (`.psxmod` manifests)

A manifest is TOML listing features and guarded byte writes:

```toml
[[patch]]
feature = "no-hunger"
target  = "main_exe"          # or disc_user / disc_raw
address = 0x800A75DC
expected = "e8 ff bd 27 10 00 bf af"    # must match, or nothing applies
replace  = "08 00 e0 03 00 00 00 00"    # jr $ra ; nop
```

Every write is equal-length and guarded: if `expected` does not match the
player's disc, the patch is refused. Turning a feature off restores the
original bytes exactly.

Three target types matter here:

| Target | Meaning | Used for |
|---|---|---|
| `main_exe` | the loaded PS-EXE image in guest RAM | code and data in `SLUS_010.32` |
| `disc_user` | a byte offset into the disc's user data | overlay files (`*_REL.BIN`) |
| `disc_raw` | raw sector bytes | unused here |

**Disc offset arithmetic** (verified against the physical image):

```
disc_user_offset = lba * 2048 + (vaddr - overlay_load_base)
```

For the training overlays: `TRN_REL.BIN` LBA **148248**, `TRN2_REL.BIN` LBA
**148262**, both loading flat at base **0x80088800**. A disc patch may not
cross a 2048-byte sector boundary — the generators check this.

**Failure mode worth knowing:** if two *enabled* features write the same byte
with different values, the runtime discards the **entire** mod plan — the
player loses every mod including widescreen, with an error naming two features
they cannot be expected to connect. `tools/check_mod_collisions.py` exists
because this happened (§7.2).

### 2.2 Native plugins (C in this repository)

A manifest can also select a statically-linked plugin by id. The plugin gets:

* an **activation callback** before the game boots (host configuration, memory
  reservation),
* a **per-VBlank callback** with full guest-RAM access,
* **function-entry hooks** on any guest address listed in `game.toml`'s
  `[recompiler] mod_function_entry_funcs`, receiving the CPU state — so we can
  read and rewrite argument registers as a guest function is called,
* **function-exit hooks** (`mod_function_exit_funcs`), which fire at the
  function's own `jr $ra`. For state a plugin must perturb for exactly one
  call and then put back,
* **whole-function replacement** (`mod_function_replace_funcs`): the callback
  returns nonzero to claim the call, having written `$v0` and published `$ra`
  into `cpu->pc`. Never combine this with a code patch on the same function —
  patching marks the range executable-dirty, dispatch then refuses the
  compiled body, and the hook lives inside the body that was refused,
* an **Expansion-1 arena**: up to 1 MB of memory the real console never had,
  wired into every generated load/store path. The first allocation is
  deterministically `0x9F000000`, which is what lets a manifest hard-code
  addresses into it.

**A plugin's activation and VBlank callbacks only run if a manifest selects it**
with a `[[plugin]]` block. So do function-entry hooks registered under a plugin
id (`build_function_entry_hooks` only walks the plan's plugins); exit and
replacement hooks fire regardless. Entry hooks used to fire regardless too;
since the framework update (upstream `199cfe01`) they are plan-selected, and
widescreen's `dw.ws.backdrop-align`, `dw.ws.hud-park` and `dw.ws.tile-ladder`
silently stopped running until its manifest named them (0.4.0). That
asymmetry has now cost three evenings: the first time an
activation callback silently did nothing, the second time a VBlank callback
did, and the only symptom was a table in guest RAM still reading its stock
value in a live battle. If a callback appears not to exist, check the manifest
before the code.

Thirteen plugins live here:

| File | What it does |
|---|---|
| `dw_roster.c` | the Expansion-1 arena and the grown tables (§4.1) |
| `dw_roster_flags.c` | re-banks the new species' raised flags off the game's story flags (§4.1) || `dw_evolution.c` | proof of the replacement primitive (ships disabled), and the read-only C copy of the game's evolution chooser that the Evolution Guide uses |
| `dw_evoguide.c` | Evolution Guide: the F2 / Select + L3 panel of the partner's evolutions, read from the live tables and drawn on the host overlay |
| `dw_ws_backdrop.c` | fade plate, parked HUD, the clock and field gauges as single widgets, the battle bars' slide table (§5) |
| `dw_ws_camera.c` | both camera clamps, the tile-ladder shift, the load-time nudge (§5) |
| `dw_ws_sliver.c` | the fifth backdrop tile column, as a VRAM sliver (§5) |
| `dw_ws_world.c` | keeps a field frame wide through a synchronous tile reload (§5.0c) |
| `dw_ws_weather.c` | copies snow and mist into the reveals (§5.0d) |
| `dw_cheats.c` | the cheat list as launcher toggles; the codes stay in `cheats.txt` (§6) |
| `dw_smooth60.c` | Smooth 60 FPS: redraws the field and battles between the 20 Hz ticks with render passes, from `VSync` entry (PENDING, no added delay). Passes restore the RAM kept at `renderObjects` entry, blend camera, bones, the HUD and battle command menu slides and the 2D emitters' arguments (sprites, effects, damage numbers, fades, the text and menu box zoom through `drawLine3P` from `renderUIBoxAnim`, the battle command shout through `GsSortSprite`), and skip `startSound` and off-rect `LoadImage`/`ClearImage`. Field passes cover everything `gameLoop` draws, the evolution (EVL) included; battle passes run in `GAME_STATE` 1 and 2 (the fight, intro and ending). Tournament (STD) and VS loops keep stock frames. Its 12 `game.toml` hooks are owned in `check_dw15_compat.py` (removed in Part 6 Phase B), plus a share of `GsSortSprite` (`docs/investigations/2026-11-13-60fps.md` §6d, §8). It keeps the player's VSync (since 2026-12-06 the runtime no longer forces it off for interpolation and the manifest no longer declares `vsync = "off"`; with VSync on, interpolated presents are synchronized swaps, not adaptive ones, which would tear at 60 presents a second on a faster panel) [run 2026-12-06, `docs/investigations/2026-12-06-smooth60-vsync-flash-lag.md` §1] |
| `dw_buttons.c` | Steam Deck Buttons: the four button glyphs of the text font (`0x80130880`, slots 75 to 78) and two images of ETCTIM.BIN (the text box prompt, the `PUSH` finisher prompt), repainted in RAM from a `LoadImage` override that then runs the stock function. Matches the stock pixels first and changes nothing where they differ |

`codegen_setup.c` is glue for the launcher build, not a plugin.

---

## 3. Map of the game

[GAME.md](GAME.md) is the reference for how the game works. This document is about
the port.

Addresses verified against `dw_decomp` symbols and recomputed from the struct
definitions. The EXE loads at `0x80090800`; `file_offset = vaddr - 0x80090800 + 0x800`.
Citations like `map.c:4265` in this document are `dw_decomp` commit `aaf69a4`.

### Core tables

| Symbol | Address | Shape |
|---|---|---|
| `DIGIMON_DATA` | `0x8012CEB4` | 180 × 0x34 — name, bones, radius/height, attribute, level, drop item/chance, 16 moves |
| `EVOLUTION_REQS` (`EVO_REQ_DATA` in the port's tools and below) | `0x8012ABEC` | 63 × 0x1C — evolution requirements, **indexed by target type** |
| `RAISE_DATA` | `0x801225BC` | 66 × 0x1C — meal times, energy, poop, favourite food, camera |
| `EVOLUTION_STATS_GAINS` (`EVO_GAINS_DATA`) | `0x8012B2D0` | 66 × 0x0E — stat gains on evolving |
| `EVOLUTION_PATHS` (`EVO_PATHS_DATA`) | `0x8012B66C` | 62 × 0x0B — `int8 from[5], to[6]`, `-1` terminated |
| `DIGIMON_SKELETONS` | `0x8011CE60` | 180 pointers |
| `PTR_DIGIMON_FILE_NAMES` | `0x8011D19C` | 180 pointers into the model-code string pool `0x80133B44` |
| `ORIGINAL_DIGIMON_TYPES` (`ORIGINAL_TYPE`) | `0x8012A84C` | 180 × int16 — battle-aura family, and the key every tech's EFE list is searched with: a row must be -1 (the species itself) or a type on the lists of its moves, or those moves abort their effect script |
| `ITEM_PARA` | `0x801269DC` | 128 × 0x20 |
| `MOVE_LEARN_CHANCES` | `0x80125FA4` | 58 × 3 — per **move** and per partner special slot, not per type |

### Live state

| Symbol | Address | Notes |
|---|---|---|
| `PARTNER_PARA` | `0x80138460` | struct size 0x84 (confirmed: the next symbol sits exactly 0x84 later) |
| `PARTNER_ENTITY` | `0x801557A8` | `.type` is an int32 at +0x00 |
| `SCRIPT_STATE` | `0x801BDED8` | `smth[212]`, `cards[33]`, `triggers[100]`, `pstats[256]` |
| `COMBAT_DATA` | `0x8013D640` | fighter stride 0x168; invuln timer +0x26, cooldown +0x28 |
| `NPC_ENTITIES` | `0x80155828` | 8 × 0x68; `bits` at +0x60 |
| `IS_GAMETIME_RUNNING` | `0x80134E20` | one byte; zero stops the hunger, tiredness, ageing and lifespan ticks. Battles and training apply their own lumps of time, food, poop and lifetime regardless (`tamer.c:885-965`, `trn_reward.c:721-804`) |

Selected `PARTNER_PARA` offsets, each recomputed by walking the struct:

```
+0x00 condition (u32: 0x01 sleepy, 0x02 tired, 0x04 hungry, 0x08 poopy,
                 0x10 unhappy, 0x20 injured, 0x40 sick; dw/params.h)
+0x22 tiredness      +0x3C energyLevel     +0x48 remainingLifetime
+0x4C trainBoostFlag +0x4E trainBoostValue +0x50 trainBoostTimer
+0x5E fishCaught     +0x72 upgradeBrainCounter
```

`SCRIPT_STATE` sub-arrays: recycle-shop stock `0x801BDEDE` (`smth[6..83]`, 78
bytes, by `RECYCLABLE_ITEMS` index; items lost on defeat land there), cards
`0x801BDFAC`, triggers `0x801BDFCD` (bit N is byte `base + N/8`, mask
`1 << (N%8)`), pstats `0x801BE031`. Recruitment uses trigger `0xC8 + digimonId`
— and two of those flags *are* the gym upgrades (Kabuterimon → HP/Def/Speed,
Kuwagamon → Off/MP/Brain).

### 3.1 New maps on free rows (M0 spike, verified in game)

`MAP_ENTRIES` (`0x801292D4`, 255 × 16: `filename[10]`, n8bpp, n4bpp, flags,
doorsId, toiletId, loadingName) has 11 rows that are empty on the stock disc: 239–246 and 250–252. A
screen id is a u8, so these 11 are all the empty rows the stock engine offers
without a hook layer. The Black Market patches 244–246, 250 and 251 (the factory patched 240–243 until it became a map
folder, §3.4); every row still empty when
`dw.content` activates is its pool for pack screens (§3.6, `content/content_maps.h`), which is where the Hidden Glade
plays now (§3.2). `docs/GAME.md` 3.1 has the current table. Rows 50 and 61 name files not on the disc and row 65 names
row 232's file. No warp reaches those three, so they may be reusable, though two
`TELEPORT` ops were not traced. The M0 spike filled row 239 with the unused Mt. Infinity floor
MGEN17, walked in through a stock exit, won
a battle, saved on 239, walked out, relaunched, and continued onto 239. Both
runs passed. Its generator (`gen_newmap_spike.py`) and `verify_newmap.py --map spike` were retired in Part 8; the
findings below stand.

What a new row needs, each verified in that run:

- **The row.** The MAP and TFS, like every read through `readFile`, resolve by basename
  only (`lookupFileTable`), so the `\MAP\MAPnn\` folder `buildMapPath` builds never
  matters for them. `DG.SCN`, async overlays, `BOSS_EFE.TMD`, EFE files and movies
  use `CdSearchFile` on the ISO directory instead, and `SHOP_REL` loads both ways.
  n8/n4 must match the
  MAP header word count (3 words means 0/0). Keep flag `0x40` when the TFS has a
  single CLUT, because the day/night swap reads `MAP_CLUTS[1..2]`. Set `0x80` for
  map Digimon. The low 5 bits are the sound bank (< 22). loadingName must be < 70.
- **Its MAPHEAD.SCN section.** `changeMap` runs MAPHEAD section *mapId*, and
  its `FB` op picks the DG script and loads the map. All free rows already have
  a 14-byte filler that binds **script 0xB4, the Factorial Town sewer**. Its
  arrival section plays the fog cutscene and sets T340 (so the real sewer's
  intro never plays). With T341 set and T211 clear it starts the Numemon
  battle. Never ship a free row on the filler. The spike moves the section
  into the zero tail of the file's last sector (MAPHEAD ends at `0x606E`, and
  the buffer is `0x61A8`) and repoints its table entry.
- **Exits.** A MAP's entity block starts with `MapWarps`: six parallel `i16[10]`
  arrays (spawn x, y, z, rotation, targetMap, targetExit), so slot n's fields are
  10 entries apart. Collision is 100×100 bytes. 0 is floor, any byte with bit 7
  is wall, and 110+n fires warp n. 51–79 run a DG section on step and 80–109 only
  on a fresh confirm press; a missing section makes the script pointer NULL. 120
  runs MAPHEAD section `0x4E2` when the partner needs the toilet, and 1–50 and
  121–127 do nothing. MGEN17's spawn 2 is inside a wall.
- **Wild battles** need three parts:
  - map-Digimon records after the 120 bytes of `MapWarps` and an i16 Digimon
    count, which is read only with flag `0x80` (84 bytes plus 6 per waypoint,
    layout in `loadMapDigimon`)
  - `LOAD_DIGIMON` and `SET_DIGIMON type slot autotalk` in the MAPHEAD section
  - a DG section numbered by the record's scriptId that runs `START_BATTLE`

  Contact with autotalk 1 runs that section (autotalk 0 needs a confirm press).
  trackingRange only drives looking and chasing, and starts no fight: 385 stock
  records have 0.

  The spike borrows MGEN11's script `0xB9` and a weakened copy of its Piddomon
  record. That script spawns MGEN11's chest from its arrival section and sets
  trigger 0x11D after the fight. That is fine for a spike, but an authored map
  needs its own DG script.
- **Room to grow.** `readFile` loads whole sectors, so the zero tail of a
  file's last sector is free space. The spike puts MGEN17's new entity block
  there and changes only the header offset. Nothing in `FILE_OFFSET_TABLE`
  changes.
- **Saves** store the screen, the exit and the exact position. Continue reruns
  the MAPHEAD section. A save made on a new row cannot load once the mod is
  off, so a shipped map must keep the row out of the cards' screen bytes (§3.2).

The spike's manifest copied stock bytes (MGEN17's warps, MGEN11's record) and was
never committed. An authored map ships its own MAP/TFS, MAPHEAD section and DG script,
and needs none of those bytes.

### 3.2 An authored map (M1, verified in game)

`gen_newmap.py` builds the "Hidden Glade", the map folder `dw.glade`, from a seeded scene described in
code: a wobbly clearing walled in by foliage masses, trees at its back edge, a
bush island, rocks, a stump, a fallen log, a three-lobed pond and a dirt path,
all in world units. The scene drives every output, so they cannot drift apart:

- **The guide and label map.** The scene is ray-traced from the map's own
  camera with the engine's projection, in flat material colours with sun, sky
  and cast shadows (`build/newmap/guide.png`), plus a per-pixel material map
  (grass, earth, water, foliage, rock, wood).
- **The backdrop.** `paint_newmap.py` paints the guide into finished art with
  local models and writes `art/newmaps/glade.png` (committed, with its seeds
  and prompts in `glade.json`). `gen_newmap.py` checks the art against the
  label map: a per-material Gaussian classifier, fitted on the painting itself
  where the scene's label is unambiguous, must find ground where the scene has
  ground (IoU at least 0.75). The art is then quantised to 255 15-bit colours
  (k-means in Lab over a sample stratified by material, so the rocks and pond
  get colours too) and tinted into the dusk and night palettes. Index 0 is
  reserved for `0x0000`, the transparent texel. The art is painted in a 6×5
  frame (768×640) and the backdrop is its 6×4 centre crop (768×512): six fewer
  tiles leave room for the foreground sprites' image (below). Without painted
  art the flat guide is used.
- **The collision grid.** Floor follows the scene: the clearing and the path,
  minus the pond, foliage and tree footprints and anything outside the painted
  frame. Then the painting decides: a cell stays floor only if the art shows
  ground at 7 of 9 points of a character's footprint. Painted non-ground
  unprojected onto the floor covers a prop's base and the floor hidden behind
  it, so this keeps characters from walking behind anything without a sprite,
  because backdrops always draw behind characters. Foliage and trunks have
  sprites: the next bullet lets characters behind them. The small props (rocks,
  stump, log) have none, and take their collision from the painting alone,
  because the painter may nudge them.
- **Foreground sprites** let characters walk behind the foliage, as on the
  stock maps. Scene foliage and trunks that the painting shows (grown 6 px into
  the painter's leaves) are cut into sprites per clump, but only where they
  overlap a character's box on some walkable cell. Each sprite is drawn over
  characters by depth. Behind a bush, a character may stand under its overhang,
  down to the patch where it touches the floor, and the sprite hides their
  legs. In front, the bush's whole width stays blocked. Each walkable cell is
  sampled over a character's box (378 points, about pixel pitch) and must order
  cleanly against every sprite it overlaps: a point the sprite's surface hides
  needs the sprite's anchor in front (depth − 100), and a visible point on
  sprite pixels needs it behind (depth + 100). Each clump's anchor is the depth
  that satisfies the most cells, and cells that no anchor satisfies stay
  blocked. After the sprites are cut, a dense check (5×10 units, finer than a
  pixel) blocks any cell that would still be drawn wrong. An independent
  review found the thin sprite edges the coarser sampling missed.
- **The MAP.** It holds the setup block (camera, the MAYO maps' character
  lights, a 6×4 grid), the sprites' 8bpp images and object block, and the warp
  table.

**The MAP object section** (`loadMap`, `loadMapObjects`, `renderMapOverlays`)
is read only when `MAP_ENTRIES` n8 or n4 is nonzero. The header words are then:

```
setup, n8 x 8bpp TIM, n4 x 4bpp TIM, objects, entities, collision
```

- Each 8bpp TIM is uploaded at its pixel rect. The stock maps' commonest shape is
  `(384 + 128k, 0)`, 128 halfwords wide (k = 0..2). Some are 64, 256, 320 or 384
  wide, all inside x 384-767, y 0-255 (map tiles stream at x 768 and up).
- A CLUT rect at row 480 (`0x1E0`) is not uploaded. The sprite then samples the
  live palette, so dusk and night apply to it.
- The object block is `i16 nDefs`, then `nDefs` × 9 `i16` (texX, texY, w, h,
  anchor x, y, z, clut, trans), then `i16 nInst`, then `nInst` × 19 `i16`
  (8 sprite ids, 8 frame times, x, y, flag; at most 188). Flag 1 hides an
  instance and is the cleared default.
- texX/256 picks the texture page.
- clut −1 means 8bpp on row 480, 0–15 means 4bpp at `(16*clut, 486)`, and 16 and
  up means 8bpp on row `clut + 468`. trans 4 means opaque.
- x, y is the backdrop pixel of the sprite's top-left corner.
- The OT slot is the anchor's GTE screen z >> 2, the same scale
  `GsSortObject4J` uses for models (shift 2). That is what puts a sprite in
  front of or behind a character. Its minimum is `0x23`, `0x1000` and up becomes
  `0xFF6`, an anchor y of `0x2710` forces `0xFFE`, and instance flag `0x80` forces
  `0x1E` (`overworld.c:449-462`).

The painter (`paint_newmap.py`, ComfyUI through the studio's `comfy.py`
client):
1. **Qwen-Image-Edit 2511** (Q4 GGUF, Lightning 4-step) reads the guide as a
   blockout and renders a detailed 3D scene with every outline kept.
2. **Z-Image-Turbo img2img** enters at step 4 of 8 and adds real materials.
   Step 5 adds too little and step 3 redesigns the layout.
3. **Masked Z-Image** repaints only the scene's foliage (eroded) at step 2,
   with a photographic prompt at 1920×1600, so the leaves land at the stock
   maps' 3–6 px. The clearing is untouched by the mask.
4. **Ground textures.** At backdrop size, a generated grass and a generated
   dirt texture are laid onto the painted ground in the camera's perspective as
   luminance detail, the way the 1999 pre-renders were textured.
5. **Grade and tone.** A grade moves the colour statistics half way toward the
   stock Native Forest maps' Lab mean and standard deviation. A per-material
   tone pass sets turf to the stock olive at half the blade contrast, with
   single-pixel rust and dark-green flecks, sets earth to a darker brown, and
   makes the foliage calmer.

No pixel of the game is read; the targets are a few numbers measured on the
stock maps. Seeds reproduce bit-exactly on the same models and GPU. Plain
prompting alone gives modern stylised art (glossy rosette bushes, smooth
painted grass): blind judges scored those 3–5/10 for style match before steps
3–5 were added.

The camera model, checked against the stock art of all 242 maps:

```
vp = 2*(s0,s1,s2)   vr = 2*(s3,s4,s5)   h = s27   W,H = s36,s37   (s = setup i32 words)
f = norm(vr - vp)   r = norm((f.z, 0, -f.x))   d = f x r          (world +Y down, floor y = 0)
q = P - vp          u = 64W + h*(q.r)/(q.f)    v = 64H + h*(q.d)/(q.f)   (stitched backdrop pixel)
```

Camera follow never changes the view. It scrolls the backdrop and the 3D
layer together, keeping `cameraX + DRAWING_OFFSET_X = 64W`.

The TFS layout is a `u32` the game skips (`W|H<<16` on most stock maps, but not on
13, MAYO10 and TROP03 among them), `u32 nCLUT`, the CLUTs, then for each grid slot
that is not -1 a `u32` the game skips and 128×128 8bpp pixels. A -1 slot takes no
bytes. The file must stay within
241 sectors (`0x78800`), the window from `GENERAL_BUFFER` up to
`TEXTURE_BUFFER`, which allows 30 tiles with 3 CLUTs. Flag `0x40` is needed
when there is only 1 CLUT. Avoid -1 grid slots: `updateTileRow` checks the
wrong row and can blank real tiles.

**Delivery** is a map folder (`docs/CONTENT.md`, "Maps"; §3.6). `gen_newmap.py` writes the pack `dw.glade` into
`mods/preloaded/packages/dw.newmaps/1.0.0/glade-pack/`: `pack.toml` and `maps/glade/` with `map.toml` (the arrival, the
exit back, the entrance, the `[save]`, the music: font 1, bank 0, pstat 0xF5 = 0), `screen.map`, `screen.tfs` and
`script.txt`. The package keeps its id and its feature `glade` (players' `state.toml` files name them) and carries the
folder as a `[[resource]]` (`format = "directory"`, `default = "glade-pack"`, package-relative, `identity =
"contents"` so the plan's fingerprint covers its bytes, `hidden`, `required`); it has no overlay, patch or plugin.
`dw_content.cpp` asks `psx_mod_resource_path("dw.newmaps", "glade", "pack")` at activation and loads the folder as one
more pack beside the 1.5 toggle's generated one, so it is read where the build stages it
(`<exe>/mods/bundled/dw.newmaps/1.0.0/glade-pack`), with no copy into `mods/generated`. With the feature off the plan
has no such resource and the glade does not exist.
From there the glade is any pack screen: the MAYO03 load binds it to a free pool row and applies its entrance, the
row's `MAP_ENTRIES` entry names `PK<row>` and its MAPHEAD section is written in RAM (`fb 00 <script id> <row>`, the
music, `46 3c 47 3c 00 00` for the boss, `fe 00`), `readFile` is answered from the folder's files and `getScript` from
`script.txt`, compiled at the load (`content/content_maps.h`). `screen.map` and `screen.tfs` keep the zero padding of
MGEN17's 247 sectors, which the overlays laid them across before, so they are byte for byte the files the old package
shipped (the same sha256 in `verify_setup_package.py`). The TFS must still stay within 241 sectors.

The disc-patch delivery it replaced (Part 3 to Part 8 Phase A) laid the MAP and TFS over MGEN17's sectors with two
`disc_user` overlays, the script at MMM.DAT sector 1015 (id 231, served by `dw_newmaps.c`'s `getScript` filter), and
patched the row, the two `FILE_OFFSET_TABLE` entries, the ISO directory records (the 21:9 sliver reads the TFS through
them), the MAPHEAD section (at `0x6070`) and MAYO03's slot 4 and cells. The factory's MAPHEAD sections, then still a
DLL package's, started where that section ended (`0x6084`, `gen_factory.py MH_AT`), and sector 1015 stayed unused, so
the factory's and the market's manifests did not change. Its 1.5 edition `glade-15` was retired with Digimon World 1.5 in Part 6 Phase B (§4.4).

**The secret fight.** The MAP's entity block has one record, H-Kabuterimon, which
the game places nowhere, at the end of the dirt path: HP 8800, MP 16000, Off 820,
Def 640, Speed 520, Brains 400 (`BOSS` in `gen_newmap.py`). `tools/fight_sim.py` puts
it between the game's second-hardest fight and its final boss, and real unassisted
fights agree that it is hard (`docs/GAME.md` 7.17, 7.18).
`followMode` 2 turns it to face
the player without walking, and autotalk 0 means only a confirm press next to it
starts the fight, so no one walks into it by accident. Its hit radius is wide: the
tamer stops about 400 units from its centre.

The boss's script is the folder's `script.txt`: a bare `section arrival` and `section talk 5` (the record's DG
section), which says the boss's two lines, starts the battle and pays the haul (below). The compiler
(`content/content_mapscript.cpp`) turns it into exactly `boss_script()`'s bytes: pause, the two lines, close the box,
wait a frame, `START_BATTLE`, then `haul_tail` (`tools/test_content_check.py` compares the two, with the item names
the compiler uses). It is served as the bound row's script id (241-251), so no DG.SCN byte and no MMM.DAT sector is
used. Fleeing stays allowed, which no stock press-to-fight battle does, but it shares the code
path of any other fled battle.

The fight itself sets no triggers. A loss writes what any stock loss writes:
`MAPHEAD` section 0x4DE sets trigger 0x29 (the next map load clears it), and lives
and the battle counters change. The boss is back on every visit: winning only
clears `isOnMap` until the map next loads. The outcomes:

| Outcome | What happens |
|---|---|
| Win | It runs off along the bearing to (3400, 0, 1150), read once: east into the foliage, unless the fight ended east of that. It pays 5000 bits, and the map's art and collision are as they were. Happiness +2, tiredness +5 |
| Flee | `PREVIOUS_SCREEN`/`PREVIOUS_EXIT` send the player to the host's side of the entrance. Happiness -10, discipline -6, tiredness +7 |
| Lose | Happiness -30, discipline -20, `count*30/100` of the filled item slots and one life, then Jijimon's house, as `MAPHEAD` section 0x4DE decides |

Every outcome also moves the clock 20 minutes and runs down food and the poop timer.
`docs/GAME.md` 7.14 has the full table.

`verify_newmap.py` proves the game loaded our files, from memory:
- our TFS is resident in `GENERAL_BUFFER`
- our collision grid is in `MAP_COLLISION_DATA`
- our camera is in `GS_VIEWPOINT`
- our palette is in VRAM row 480, and our dusk and night palettes go live at
  16:00 and 20:00
- our foreground sprites are loaded (`MAP_OBJECT_INSTANCE_COUNT`) and their
  texels are in VRAM
- standing behind the bush island, the screenshot shows the bush, not the
  tamer, under the sprite, and the tamer above it

It also enters through the new exit, walks the meadow (targets the generator
picks from the fitted grid, in `spec.json`), pushes into the pond (the tamer stays
ashore), saves on the map, and walks out. Run 2 continues from that save, which
puts the tamer back on the glade where he saved (the record's map line), walks out, back in and out, and saves next
door. The `off` mode then loads both cards with the mod off, on the stock game. Every mode reads the glade's row from
`content map rows` once the host has loaded, and refuses to run with anything in `mods/packs` (the test pack's
screen holds the same MAYO03 slot). `verify_maps.py old_card` loads a card saved in the glade by the old package. Screenshots
taken against our own backdrop under the live camera match best at offset (0,0) or
within 1 px. It tests the bundled package, so rebuild after regenerating: it stops
if the build's copy differs from `mods/preloaded/packages`.

The `fight` mode plays the secret fight on a fresh card, with a maxed partner so
the outcome is the one under test: standing next to the boss starts nothing,
confirm opens its dialogue, the boss uses all four moves in a real battle (the test
rewrites both sides' HP and MP on every poll, so it is not an unassisted fight), and
then it is beaten (forced to 1 HP first), fled from and lost to in turn. After the win it repeats the map
checks above and saves, and it comes back at full strength on the next visit. It
last visits row 122. `--wide` runs the same at 21:9 with the Expanded Roster on.
It does not judge the difficulty.

**The entrance** adds an exit and takes none away. On MAYO03 (row 2, Native
Forest), floor reaches a notch in the north edge under a lit lane between the
bushes. MapWarps slot 4 (free in stock) gets the return spawn and targets the glade's row,
and collision rows 22-23, columns 62-67 become warp 4 (`0x72`): the folder's `[[entrance]]`, which `dw.content`
applies as MAYO03's MAP is read, only to the stock file and only on a free slot (§3.6). Row 22 is stock
wall and must change too: the wall test runs a radius (100) ahead of the tamer, so
his centre never stands in a row touching a wall, and row 23 alone would not fire.
That is why stock warp strips are two rows deep. MAYO03 is the only row using its
file, so no story variant needs the same edit. The `_2` map files are a trap:
MAYO01_2 and MAYO02_2 (rows 110/111) are variants of each other, the screen between
MAYO01 and MAYO00, picked by trigger 106.

**Saves.** No card ever names the glade's row, so with the mod off every card still loads. A save made on it
names the folder's `[save]`: MAYO03, stock exit 0 and the spot just outside the entrance (1350, 0, 2350), with the
partner 200 on and the waypoint tiles moved (Continue takes the position from the save, not from the exit). These are
the values the old `dw_newmaps.c` hook wrote from slot 1 of the glade's warp table, so cards from before and after
agree, and the record beside the card names the glade and where the tamer stood (record format 6), which puts him back
there on Continue while the feature is on. A pile dropped on the row is freed on the card, a `previousScreen` on it
becomes the current screen, and host exit 4 becomes stock exit 0 (`content/content_saves.cpp`, the remap
`dw_newmaps.c` did for its fixed rows). A separate card folder was the simpler choice and the wrong one: it would hide
a player's existing run behind an optional side area. `save_compatibility = "isolated"` is still set: a state taken on
the glade holds its bound row in RAM and must not load without the plan that has the folder. A state made with the old
package (overlays and patches) is refused like any state whose plan changed.

**It ships** in `mods/preloaded/packages/dw.newmaps/1.0.0/`: the manifest and `glade-pack/`, whose five files are on
`verify_setup_package.py`'s allowlist (`.gitattributes` keeps them byte-exact on every checkout). It keeps the
`disc_sha256` on its `[[target]]`: the entrance's guard needs the stock MAYO03 anyway, and `gen_house.py`,
`gen_factory.py` and `gen_market.py` read the disc hash from it.

Still to do:
- NPCs and items. Anything the DG script sets persists on shared cards and must
  be inert with the mod off. Audit trigger ids with `tools/scan_trigger_ids.py`, but
  it sees only scripts, so it calls the bands C owns free (`docs/GAME.md` 4.8). Ids
  632-639 and 641-649 are free of scripts, C and plugins (627-631 are the new maps')

**The boss's haul.** The glade's win path pays a haul once (GAME.md 7.17): five of each stat chip, five each of two top
medicines, the Bramble Disk (`DISK`, dw.moves' `bramble_snare_disk`, since Part 9 Phase C) and 60,000 bits.
`gen_newmap.py`'s `HAUL` is the one table to tune (item id, amount, the dw_decomp name symbol it is asserted against),
`BITS` the money. `boss_script` ends in `haul_tail` (`tools/newmap_engine.py`), the many-item sibling of
`reward_tail`, which the factory keeps. The factory's one-per-item rollback ladder is not reused because it repeats the
full box at every rollback point: with the glade's three-line full box and its first paid page an 8-item
`reward_tail` measures about 1.46 KB, before the stack and purse checks and the other two paid pages, where the whole
shipped glade script, `haul_tail` included, is about 1.25 KB (measured 2026-12-14 with placeholder item names). The
DLL-era glade script was served from one 2048 B MMM.DAT sector (id 231, sector 1015), which the ladder would have
nearly filled. Today the served folder's limit is the DG script buffer,
0x4000 B (GAME.md 4.1). `haul_tail` checks every stack for the 99 cap first (one OR-ed IF) and that the purse can take
the bits whole (`ADD_MONEY` would clamp at 999,999 and lose the excess), gives item by item, falls into one chain of
`REMOVE_ITEM`s on a failed give, and adds the bits only after the last give. The flag is trigger 630
(`REWARD_TRIGGER`; GAME.md 4.8, 6.2, 7.17). `script.txt` names the items by stock key, from the names in the disc's
`ITEM_PARA` at generation, and the disk by its dw.moves key; the paid boxes are `text paid` lines, so no item name is
encoded when the script is served. Since Part 9 Phase C the win path also sets `dw.glade`'s flag `boss_disk` before
the reward, and the arrival gives the disk to a save that took the haul before it held one (the catch-up, "Part 9
Phase C" in 3.6). `verify_newmap.py reward` and `off --card reward` prove it; `Field.sample_box` reads which box is up
from the script pointer, so the test knows which box and in what order.
- foreground sprites for the rocks, stump and log (their collision comes from
  the painting, so a sprite would need the painted footprint)

### 3.3 Map files and scripts from MMM.DAT (verified in game, 2026-11-11; retired in Part 8 Phase B)

New maps beyond the stock file table needed no table rows and no overlay patches. **Retired:** no package serves a file
or a script from MMM.DAT since Part 8 Phase B, when the Black Market, its last user, became the map folder `dw.market`
(3.5). `dw_newmaps.c`, `dw_newmaps_files.{c,h,inc}`, `dw_newmaps_scripts.inc`, the market's `dw_market_files.inc` and
`dw_market_scripts.inc`, the sliver's sector fallback and `tools/verify_newmap_files.py` were deleted with it; the
`lookupFileTable` hook stays declared in `game.toml` with no plugin filtering it. A pack screen's files and script are
served by `dw.content` from its folder on the pool row it is bound to (3.6). What the route did and showed:

- **Files by name.** `dw_newmaps.c` replaced `lookupFileTable` (0x800A31F8, `src/main/file.c:16`) for plans that
  included a plugin in its `DW_FILE_PLUGINS` (`dw.newmaps.market`; `dw.newmaps.factory` until the factory became a map
  folder), and was inert otherwise. For a name listed in `dw_newmaps_files.inc` (`{"NAME.EXT", lba, size}`, searched by
  `dw_newmaps_files.c`) it wrote the `FileLookup` (the CdlLOC of the LBA, the size) and returned 1; any other name ran
  the stock body. `readFile` then read whole sectors from the LBA, so a file in MMM.DAT (LBA 148668+) loaded like any
  other.
- **The sliver.** The 21:9 backdrop reads the TFS through the ISO directory, which a served name did not have. When
  that missed, `dw_ws_sliver.c` looked the name up in the same table and read the TFS by sector (through a bounce buffer
  when the destination was smaller than the whole sectors). It now reads the disc's own file or a bound pack row's
  `screen.tfs` only.
- **Scripts by id.** `dw_newmaps.c` also filtered `getScript` (0x80106218, `src/main/script_interp.c:647`) for plans
  that included `dw.newmaps.market` (the factory's ids 227-230 and the glade's id 231 were served here until each became
  a map folder, 3.4 and 3.2; the market's 232-236 until it did). For an id listed in `dw_newmaps_scripts.inc` (`{id,
  lba, size}`, whole sectors) and not already `ACTIVE_MAP_SCRIPT`, it read the sectors with
  `psx_mod_read_disc_sectors`, copied them into the buffer `MAP_SCRIPT_PTR` names, set `ACTIVE_MAP_SCRIPT` and returned
  the buffer; a cached id and any other id ran the stock body. A failed read failed closed: the stock body would read
  DG.SCN's table past its end, so the hook wrote an empty section table (`04 00 FF FF`) at the buffer's start, so that
  `getScriptSection` found no section and the previous screen's script could not run, set `ACTIVE_MAP_SCRIPT` to 0xFFFF
  (nothing cached) so no id was served the emptied buffer and the next call read again, and returned the buffer
  (`dw_house.cpp` keeps that rule for its own ids). No DG.SCN table row was written (GAME.md 2.3, 4.1). A DG table row
  223+ pointing into MMM.DAT also runs on stock code, but no package uses that route: on 1.5 no row can reach MMM.DAT.
- **The proof, retired.** Plan 1 proved the route with a local-only package (row 240 `FACT0`, the glade's own files and
  script in MMM.DAT, DG row 223). The Abandoned Factory (3.4) took over its rows, its .inc and its job; the generator and
  the `--proof` half of `verify_newmap_files.py` are gone. What it showed [run 2026-11-11]:
  - `verify_newmap_files.py --proof`: row 240 names FACT0, the TFS and collision are resident after a warp, a savestate
    saved on 240 and loaded from map 2 restores onto 240 (a savestate restores RAM wholesale, so this does not show the files being reloaded through the hook), confirm by the boss starts a battle (DG row 223
    ran), and with an empty `state.toml` row 240 is empty. At 21:9 the arrival screenshots on row 240 and on the glade's row 239 (same art) matched in both slivers (NCC 0.99 and 1.00), which exercised the sliver's sector fallback. `verify_newmap_files.py`'s stock-behaviour half went with the rest
    in Part 8 Phase B.
  - `verify_newmap.py run1 --map proof` and `fight --map proof --wide`: the glade's checks on row 240 (files, camera, palette,
    pond, bush, boss, win, save). The proof has no entrance in the host, so it is reached by warp and runs no walk out,
    flee or lose; a card save on 240 is not remapped (the save remap in `dw_newmaps.c` is for row 239 only).
- **Limits.** A name had to be listed in the .inc to be served. The hook changed a lookup only: the file still had to fit
  its RAM window (GAME.md 2.4).

### 3.4 The Abandoned Factory (verified in game, 2026-11-12)

Four screens walked in a line, built by `tools/gen_factory.py` into `mods/preloaded/packages/dw.newmaps.factory`
(feature `factory`) as the map folder `dw.factory` (Part 8 Phase B; below, "Delivery"). They played on rows 240-243
while the factory was a DLL package (Part 3 to Part 8 Phase A). On 1.5 its edition `factory-15` ran in its
place (below; retired in Part 6 Phase B, 4.4).

- **Scenes.** Each screen is a scene of boxes, cylinders and ellipsoids that `newmap_engine.py` turns into the guide, the
  collision and the MAP/TFS, as the glade's (3.2), on the glade's camera with a 6x4 grid and one CLUT (row flag 0x40).
  The hall is the same on all four: side walls at x +/-3600, the back wall's face at z 1500 (the frame shows the floor
  from z -4000 to about 1950), the way back along the bottom edge round x 0, the way on a doorway in the back wall.
  AFAC1 is an open entry hall; AFAC2 and AFAC3 each have a line of machinery wall to wall with one gap exactly three cells
  wide, the doorway straight behind it, so a guardian on the gap's middle column holds the way; AFAC4 is a sparse chamber
  with no way on and open floor round (0, 600) for the boss. The guide is lit from overhead (the scenes' `SUN`), not by
  the glade's low sun, and its floor has no stains: the painter filled the long wall shadows with invented crates and
  turned the stain blotches into objects and rust-red puddles, which taught the classifier that orange crates are floor.
- **Painted art.** `tools/paint_factory.py` paints each guide into `art/newmaps/factory_<n>.png` (+ `.json`: seeds,
  models, prompts, textures, grade, ground IoU), importing the glade painter's passes from `paint_newmap.py`:
  Qwen-Image-Edit 2511 renders the blockout, Z-Image-Turbo repaints it from step 4 of 8 (factory prompts: a
  pre-rendered 1999 PlayStation field map of an abandoned factory interior, machines still running, dust and dim work
  lights, no people; the doorways lit, or the painter makes them dark corridors that classify as wall and lose their
  warp strip); a concrete and a steel-plate texture (Z-Image, made once, shared) are laid on the painted floor and
  grates in the camera's perspective; the Lab mean/std is pulled half way toward the stock interiors'. It differs from
  the glade's recipe in three ways. There is no foliage pass: that pass exists to bring leaves to the game's scale, and
  the factory has none. There is no per-material tone: the glade's tone moves grass and earth toward the Native Forest
  turf, and passes 1-2 already paint grey metal and concrete well. The grade target is the interiors (the 107 TFS files
  of the 110 rows with flag 0x40, CLUT 0, pooled: L 74.9 +/- 65.4, a 124.9 +/- 14.4, b 135.8 +/- 14.7, measured as the
  glade's forest numbers were), not Factorial Town: what an indoor screen in this game looks like, rather than one
  town's palette. Only those six numbers come from the disc.
- **Art checks.** `gen_factory.py` reads the art when it exists and fails loudly otherwise: the art must be the paint
  frame's size (768x640), its ground IoU against the scene at least 0.75, and the collision is fitted to it (the
  glade's rule: ground painted under 7 of 9 foot samples), with the machines and pipes it shows cut into foreground
  sprites so characters walk behind them. Then every record position, spawn and partner spot is floor, the point the
  test walks onto on each strip is still that strip (the forward one is the doorway's first row: the painter may end a
  doorway's floor short of the scene's), strip 110 loses no cell and strip 112 keeps every row and three cells of its
  first against the flat guide's grid, and each production floor's gap still has exactly one passable column, the
  guardian's. Without art a screen uses its flat guide. Two corrections to the classifier's map, on scene ground only
  (`gen_factory.painted_map`; the engine and the glade are untouched): within 5 px of both scene floor and scene grate
  the scene's label holds, because the blurred-colour feature read every flush grate's seam as machine and walled the
  grates in; and within 10 px of a scene grate, non-ground bits a 3x3 opening removes are ground again, because a
  grate's painted lip (1-2 px) lying along a cell row took three of the nine foot samples and walled the row. Applied
  everywhere, that opening also wore away the speckled edges of invented props and opened cells on an AFAC2 crate.
- **The picks** (sweeps of seeds 1-4 per screen, AFAC2 also 4-9 on earlier prompts; `paint_factory.SEEDS`): AFAC1 4:4,
  AFAC2 3:3, AFAC3 2:2, AFAC4 2:2 (qwen:z), ground IoU 0.858, 0.888, 0.840, 0.870. Each passed the art checks and showed
  the scene's props where they stand; most others lost a doorway strip, a spawn or AFAC4's arena to invented clutter.
  Re-running the painter reproduces each pick bit for bit.
- **Warp slots.** Slot 0 is the arrival walking forward (0, -3500), and cell 110 leads back to the previous screen's exit 2
  (AFAC1: the host's slot 1). Slot 1 is the host gate's spawn, where a save will resume (no cell 111). Slot 2 is the
  arrival walking back, two rows in front of the doorway, and cell 112 leads on to the next screen's exit 0. AFAC4 has no
  slot 2. Arrivals stay two cells off their strips.
- **Delivery** (Part 8 Phase B). The package carries the pack `dw.factory` as a `[[resource]]` (`id = "pack"`, `format =
  "directory"`, `default = "factory-pack"`, `identity = "contents"`, `hidden`, `required`), as the glade does (3.2), and
  has no overlay, patch or plugin. `factory-pack/maps/afac1..afac4/` each hold `map.toml`, `screen.map`, `screen.tfs`
  and `script.txt`; `dw_content.cpp` loads the folder through `psx_mod_resource_path("dw.newmaps.factory", "factory",
  "pack")`. Each `map.toml`: loading name 30, `time_of_day = false`, music font 22, bank 8, variant 0 (the `5D 16` the DLL
  sections wrote), arrivals `forward` (slot 0), `resume` (slot 1) and `back` (slot 2; AFAC4 has none, no door leads back
  into it), the cast by stock key, AFAC2's guardian `when = "not trigger 627"` and AFAC3's `"not trigger 628"`, and a
  `[save]` of `stock:map/GIAS09` exit 0 at the gate's spawn (50, 0, 1750, 1024). AFAC1's `[[entrance]]` is the GIAS09
  door: warp slot 1, cells rows 30-35 x columns 53-54, `back` at the gate's spawn (GAME.md 3.1). Each screen binds a pool
  row when the screen before it (or the GIAS09 load) names it, never a fixed one (3.6). `screen.map` and `screen.tfs` are
  byte for byte the files the DLL package served from MMM.DAT. The row sections dw.content builds are the DLL's MAPHEAD
  sections rebased (`tools/test_content_check.py FactoryFolder`). The scripts compile (`fight`, `set trigger`, `reward`
  without money, with the shipped paid and full lines) to the shipped scripts with one allowed difference: the compiler
  writes the arrival's 0xFA clear (`1E 00 FA 00`) only in a script that has a `fight`, so AFAC1 (workers) and AFAC4
  (the boss is a `battle`) arrive with a bare `FE 00`, 4 bytes shorter. A flee can still land on either (on AFAC1
  from AFAC2, on AFAC4 from AFAC3 after walking back from AFAC4); the generic stale-0xFA clear in `dw_content.cpp`,
  which runs on any screen, clears it there (`verify_factory.py fights` flees onto both). The
  generator still checks the disc (loading name, music, the host slot, strip and spawn, the cast, the reward items,
  the disc hash); `--check` rebuilds in memory and compares the manifest and the folder (the two `.inc` files it wrote,
  a single comment each, went with `dw_newmaps.c` when the market became a folder, 3.5). A card saved inside by the DLL package names GIAS09 exit 0 at the gate's spawn and continues
  there (`verify_factory.py old_card`). A savestate made with the DLL package ticked is refused, because the package's
  plan (its fingerprint) changed [inferred: not run].
- **Disc layout, retired with the DLL package.** MMM.DAT from sector 0: AFAC1.MAP, AFAC1.TFS, ... AFAC4.TFS, then the DG
  scripts, one sector each at sectors 1011-1014, served as ids 227-230 by the `getScript` hook (3.3); sector 1015 stayed
  unused. The MAPHEAD sections (bind the script, pstat 0xF5 = 0, `5D 16` as FACT01, the screen's LOAD_DIGIMON and
  SET_DIGIMON ops, end; 150 B of the 180 B budget) started at 0x6084, `MH_AT` in `gen_factory.py`. The Black Market's
  files started at sector 1016 until it became a map folder too (3.5), so its layout did not move.
- **The cast** (`CAST` in `gen_factory.py`, records as GAME.md 3.8). AFAC1: two Hagurumon and a Tinmon, workers that walk
  a loop and never fire (autotalk 2). AFAC2: two Guardromon pairs and the guardian Giromon (41). AFAC3: two Mamemon pairs
  and the guardian Megadramon (172). AFAC4: Machinedramon (115). The brief preferred a Tankmon pair on AFAC2 and a second
  species on AFAC3, but the heap rules them out (165,550 B and 164,810 B against 152,000), so the cast is what fits.
  `heap_estimate` and `check_cast` assert the heap, at most 8 records and 4 species a screen, every move against the
  species' own list and its EFE lists, MP for at least 30 picks (60 for the boss), and that nothing that fights stands
  within reach of a spawn. Fighter numbers are in the generator's comment, with `tools/fight_sim.py --factory` as the
  estimate (regulars 100 %, guardians 79.5 % and 83.0 %, the boss 62.0 %, against the glade boss's 80.8 %).
- **Fights** (GAME.md 6, 6.1). Every regular and guardian fight is fleeable (trigger 1 clear) and predefined: the talk
  section writes pstat 0xFA = 1 and the group's script ids to 0xFB..0xFD, so only that group fights. A flee never returns
  to the talk section, so every screen's arrival section cleared 0xFA first. Since the folder (Delivery, above) AFAC1's
  and AFAC4's arrivals do not (neither has a `fight`); a flee lands on either, and the port's generic stale-0xFA
  clear, which runs on any screen, covers both. Each guardian stands on the middle column of
  the gap in its machinery wall and holds the way until beaten; its win sets 627 or 628, and the row section's `46`/`47`
  IF then keeps it from loading. The tests read the enemy list only up to `ENEMY_COUNT`, since entries past it are stale.
- **Machinedramon and the reward** (GAME.md 6.2). The boss is not predefined and is fleeable, and it comes back on every
  visit. Its win path gives Metalbanana, the six chips and (since Part 9 Phase C) the Static Disk once, all or nothing:
  each give is tested by trigger 0, a failure takes back what went in and says so (the folder's full box asks for up to
  8 free slots), and 629 is set only after the eighth. Since Phase C the win path also sets `dw.factory`'s flag
  `boss_disk` before the reward, and AFAC4's arrival holds the catch-up (GAME.md 6.2; "Part 9 Phase C" in 3.6). The
  dialogue is narrated with `1B FF`, 28 characters a line. The ids are asserted against the disc's item table and, when
  there is a checkout, `dw_decomp`.
- **Saves.** Each screen's `[save]` makes a card saved inside the factory name the gate on Gear Savanna (GIAS09 exit 0
  at the gate's spawn), so it loads on the stock game (content/content_saves.h, GAME.md 9.3); with the factory ticked,
  the content record beside the card puts the tamer back on the screen where he stood (GAME.md 9.5). The DLL package did the
  same through its own entry in `dw_newmaps.c`'s `k_maps[]` (rows 240-243), which is gone.
- **What ran** [run 2026-11-12]: `verify_factory.py walk` warps to the host, walks east through the gate and checks on each
  screen that it is `CURRENT_SCREEN`, that its served MAP and TFS (LBA and size from the .inc) are the ones in memory, the
  camera, grid and palette; walks three floor spots and the forward strip (through the gap's middle column); then walks
  all the way back, landing at each spawn 2 and at the gate. `walk --wide` repeats it at 21:9 and checks both edges of each
  screen against its backdrop (`Field.slivers`: NCC at least 0.9, lit; measured 1.000 on both edges of all four). With
  `dw_tfs_read_served` made to return 0 in a scratch build, `walk --wide` failed both edges on AFAC1 (NCC 0.53 and 0.26),
  so the check sees the sector fallback.
- **What ran on the painted screens** [run 2026-11-13]: `walk` PASS (77 checks, now also each screen's foreground
  sprites loaded as map objects and their texels in VRAM) and `walk --wide` PASS (both edges NCC 1.000 on all four, with no
  cast on the screens yet; the cast made it fail until the check left characters out, see the sweep below).
  Two earlier `walk` runs failed on walls that existed only in the classifier's map (the grate rims, a grate's 1 px
  lip along a cell row), which led to the two corrections above.
- **The full sweep with the cast** [run 2026-11-13]: factory `walk`, `saves`, `off`, `fights` and `boss` PASS; glade `run1`,
  `run2`, both `off` cards and `fight` PASS; `verify_newmap_files.py`, `verify_dw15_states.py` and `verify_roster15.py` PASS
  (1.5 unharmed); the gates and both `--check`s pass. `walk --wide` failed twice, the same each time (ports 5813, 5814):
  AFAC1's right edge read NCC 0.87-0.88 and AFAC2's left and right edges 0.69 and 0.76 against the 0.9 bar.
- **Why `walk --wide` failed, and the fix** [run 2026-11-13]: the cast stood in the edges, and the sliver was right. Set
  against the backdrop crop, those screenshots differ only where a worker (AFAC1, right) or a Guardromon (AFAC2, both
  edges) is drawn, plus the HUD clock and bars outside the judged rows. Everywhere else the difference is zero.
  Characters in the wide view are what 21:9 is for, so the test changed, not the cast. `Field.slivers` now takes the shot
  itself. Just before and after the shot it projects the tamer, the partner and every on-map NPC through the live camera
  (`GS_VIEWPOINT`, `VIEWPORT_DISTANCE`, `cameraX/Y`, GAME.md 3.4), each as a cylinder of its `DIGIMON_DATA` radius and
  height (the tamer 100 x 350). It leaves those boxes, plus 4 px, out of the edge NCC and the brightness, and fails an edge
  of which under a third remains. With `dw_tfs_read_served` returning 0 in a scratch build, the masked check failed all
  eight edges (NCC 0.37-0.87, port 5921). Restored and rebuilt, `walk --wide` PASS with every edge at NCC 1.000 (AFAC2
  25% and 29% left out; port 5922). Then glade `fight --wide` PASS (5923) and factory `walk` PASS (5924).
- **On 1.5** the factory ran its edition `factory-15` (4.4, retired), written by
  `tools/gen_newmap_dw15.py --package factory` below a marker in the manifest; `gen_factory.py` keeps that block when it
  rewrites the part above. Every write is copied with its guard checked against 1.5. Two things differ. The MAPHEAD
  sections go after `glade-15`'s, at 0x60F2-0x6188, and are rebuilt there by `gen_factory.mh_sections`, because AFAC2's
  and AFAC3's guardian IF jumps to an offset from MAPHEAD's start (+0x6E: row 241's to 0x6140, row 242's to 0x6172). The
  four row pointers move with them. AFAC4's script is `afac4_15.dg`, whose paid line names item 127 as 1.5 does, "Glimpup
  Gem" (GAME.md 6.2). There is no DG.SCN write on either disc: the `getScript` hook serves ids 227-230 (3.3), and 1.5's
  DG.SCN lies past MMM.DAT. The files, the cast and the entrance are the same. `check_dw15_compat.py` (removed in Part 6 Phase B) reports the factory
  as `edition`, and `factory-15` co-owned the three `dw_newmaps.c` hooks.
- **What ran on 1.5** [run 2026-11-13, ports 6632-6640]: `verify_factory.py walk --dw15`, `walk --dw15 --wide`, `saves
  --dw15`, `off --dw15`, `fights --dw15` and `boss --dw15` PASS, the runtime logging `factory-15` "activated implicitly
  (required by dw.newmaps.factory/factory)". The first `walk --dw15 --wide` failed both AFAC2 edges (NCC 0.74 and 0.78,
  1-2% left out, port 6633): the screenshot showed the Guardromon standing in them on a correct backdrop, and
  `Field.figures` had read their size from the stock `DIGIMON_DATA`, which 1.5 moves to `0x801F4300`. With `Field(...,
  dw15=True)` reading 1.5's table it PASS, every edge NCC 1.000, AFAC2 25% and 29% left out as on stock (port 6634). `fights --dw15` beat each guardian, walked on to the next screen and back,
  found it gone, walked back through its gap and pressed confirm where it stood: no fight, play in control (the moved IF
  targets). `boss --dw15` read "Got Glimpup Gem and 6 chips!" in the script AFAC4 ran and found item 127 in the bag. Both
  new maps on together: `walk --dw15 --with-glade` and `verify_newmap.py run1 --map glade --dw15 --with-factory` PASS.
  After them, on stock: `walk`, `fights` and `boss` PASS (ports 6641-6643), the new confirm and paid-line checks included.

### 3.5 The Black Market (screens, fights and service, verified in game, 2026-11-21; full sweep 2026-11-22)

MetalEtemon's hideout (`BMHD1`-`BMHD4`) and his File City back room (`BMBR1`), built by `tools/gen_market.py` into
`mods/preloaded/packages/dw.newmaps.market` (feature `market`) as the map folder `dw.market` (Part 8 Phase B; below,
"Delivery"). They played on rows 244-246, 250 and 251 (files from MMM.DAT, script ids 232-236) while the market was a
DLL package; on 1.5 its edition `market-15` ran in its place until 1.5 was retired (below). Built in plan
`2026-11-21-black-market.md`: the proof screen (Task 1), the service spike (Task 2), the route (Task 3), its painted art
(Task 4), the fights, haul and recruit (Task 5), the full service (Task 6) and the 1.5 edition (Task 7).

- **Delivery** (Part 8 Phase B). The package carries the pack `dw.market` as a `[[resource]]` (`id = "pack"`, `format =
  "directory"`, `default = "market-pack"`, `identity = "contents"`, `hidden`, `required`), as the factory does (3.4),
  and has no overlay, patch or plugin. `market-pack/maps/bmhd1..bmhd4, bmbr1/` each hold `map.toml`, `screen.map`,
  `screen.tfs` and `script.txt`; `dw_content.cpp` loads the folder through `psx_mod_resource_path("dw.newmaps.market",
  "market", "pack")`. The hideout's `map.toml`s: loading name 24, music font 8, bank 6, variant 1; the back room's:
  loading name 49, font 28, bank 12, variant 0 (the `5D`/`1E 00 F5` the DLL sections wrote); arrivals `forward`,
  `resume` and `back` (BMHD4 and BMBR1 have no `back`: no door leads back into them), the cast by stock key, BMBR1's
  goon `when = "not trigger 631"` and its MetalEtemon `"trigger 631"`. BMHD1's `[[entrance]]` is the GCAN07 rock fall
  (warp slot 2, cells rows 47-52 x columns 76-77, `back` (2350, 0, -150, 1024)) and BMBR1's the ROOM07 door (slot 1,
  rows 42-47 x columns 43-44, `back` (-250, 0, 350, 3072)); each screen's `[save]` names its host's stock exit 0 at
  that spawn. Each screen binds a pool row when its host's load or the screen before names it, never a fixed one
  (3.6). `screen.map` and `screen.tfs` are byte for byte the files the DLL package served from MMM.DAT, and the row
  sections dw.content builds are its sections rebased (`tools/test_content_check.py MarketFolder`). The scripts
  compile to the shipped ones (BMHD1-3 byte for byte) with these allowed differences (`test_content_check.py`
  `MarketFolder`): BMHD4's haul counts in scratch pstat 90, the compiler's, where `gen_market.py` used 91 (both unsaved
  and free, GAME.md 4.7); BMBR1 has no `fight`, so its arrival has no `1E 00 FA 00` (the generic stale-0xFA clear in
  `dw_content.cpp` covers it). Since Part 9 Phase C, BMHD4's arrival is the haul's catch-up and MetalEtemon's talk sets
  `boss_disk` while 631 is clear and pays the Meteor Disk as a ninth kind (a paid box line names it); BMBR1's arrival
  holds the same catch-up on `dw.market`'s one flag; the goon's talk 5 keeps his shipped hint, then a `Tech Disks` /
  `Leave` choice; and MetalEtemon's talk 6 is a choice `Evolve` / `Tech Disks` / `Leave` whose Evolve case is `service
  market_evolution`, a jump to script 252 (the shipped bytes held the service talk itself, which dw.content serves as
  252 now) and whose Tech Disks case is `shop disks`, BMBR1's `[[shop]]` of the nine shelf disks. Each changed section
  is asserted equal to a compile of an explicit snippet held in the test. The generator still checks the disc (music, banks and loading
  names, the host slots, strips and spawns, the casts and their heaps, the haul's items, the GCAN07 0xFA fact, the disc
  hash) and writes `content/content_services.inc`; `--check` compares the manifest, the folder and that include. A card
  saved in the back room by the DLL package (ROOM07 exit 0 at the door's spawn) continues there with the folder, and
  BMBR1 shows MetalEtemon alone when it carries trigger 631 (`verify_market.py old_card`). A savestate made with the
  DLL package ticked is refused, because the package's plan (its fingerprint) changed [inferred: not run for the market, nor for the factory (3.4)]. With the market gone from
  `MMM.DAT`, `dw_newmaps.c` and its tables were deleted (3.3).
- **Row sections in the DG table's tail (retired with the DLL package).** Five row sections do not fit the MAPHEAD tail (about 142 B left on stock, 32 B
  on 1.5), so they live in `SCRIPT_OFFSET_TABLE` entries 256-511, from MAPHEAD offset `SECTION_BASE` 0x65A8 (GAME.md 4.1).
  The writes are one guarded patch of DG.SCN at file offset 0x400 (its expected bytes are the stale ASCII read from the
  disc) and one MAPHEAD row pointer per row. The generator asserts the sections end before entry 512, every offset fits
  a u16, no table entry from 227 up is an offset into DG.SCN, and the rows are empty and hold the stock filler. A section
  that jumps is built knowing its offset, as the factory's guardians are: rows 250 and 251 jump (the recruit IFs below).
- **Files and scripts (retired with the DLL package)** in MMM.DAT from sector 1016, sector-aligned: the MAP/TFS pairs,
  then the scripts. `dw_newmaps.c` served them from `dw_market_files.inc` and `dw_market_scripts.inc`, included after
  the factory's tables, and listed the plugin in `DW_FILE_PLUGINS` and the `getScript` registrations. Order from sector 1016: BMHD1..BMHD4 and BMBR1's
  MAP/TFS pairs (sectors 1016-2175), then their scripts as ids 232-236 (2176-2183; BMBR1's service talk takes four).
- **The route** (Task 3). Five flat guides, each the factory's hall (`gen_factory.hall`, its pipes relabelled `wall`)
  on the glade's camera and a 6x4 grid: BMHD1 a vault entrance (racks down the left wall, loot crates, doorway back
  right), BMHD2 a rack hall (doorway back left), BMHD3 a loot store (doorway straight ahead), BMHD4 the boss chamber
  (open arena round (0, 600), no way on) and BMBR1 the back room (shelves down both walls, a counter, a curtain, no way
  on but back). Labels `floor`, `trace`, `rack`, `wall`, `crate`, `counter`; ground is floor and trace; `rack` and
  `counter` are the foreground materials. Circuitry, after File City's plaza paving (pale traces in grey stone,
  parallel bundles, rounded right-angle turns, round pads), is built as bundles of three thin parallel traces
  (`gen_market.trace`): each leg a box raised 2, each bend a quarter arc of small squares (the lines' arcs concentric,
  the middle one radius 150), each end a round pad (a disc on the floor, a flat ellipsoid on a wall), and behind each
  wall bundle a darker plate (label `wall`, group `panel`), the board it is printed on. Traces and plates are labelled
  but kept out of the collision (`E.collision` would wall any box's footprint), and the floor's are asserted to lie on
  walkable cells. Low conduit boxes come out of the floor by the side walls, pipe stubs out of the back wall and the
  hall's two cable runs along it, on cells the walls already block; with the lamps on the back wall they are labelled
  `wall`, not the foreground `rack`, because they are fixed to the walls behind every character and must stay backdrop
  when Task 4 cuts foreground sprites. Warp slots are
  the factory's (3.4); BMHD1's cell 110 and slot 1 name the hideout's host, BMBR1's name the back room's. The entrance
  and the door are written as the factory's is, generalised to a wall on either side of the floor column, with the
  save exit asserted to be a real stock exit (a target), except for the interior host (`TOWN["interior"]`), whose
  exits leave by script, so it need only hold a stock spawn; and every stock record of a
  host kept out of contact with the return spawn (GAME.md 3.1). Music and sound bank: Ogre Fortress's (OGRE00) for the
  hideout, the Secret Item Shop's for the back room, each asserted to be the one `SET_PSTAT 245` and `SET_BGM` its row
  sets. `dw_newmaps.c` had three `k_maps` entries for the package and one callback over every entry of its plugin (GAME.md 9.3), and
  `check_dw15_compat.py` (removed in Part 6 Phase B) lists the market as an owner of the `createSavegameChecksum` hook. `verify_market.py walk`,
  `saves` and `off` are the factory's modes for these five screens; at a host the pad is calibrated with 9-frame steps,
  since the strip is three cells away. [run 2026-11-21, ports 7102-7110: market `walk`, `saves`, `off` and `walk
  --wide` (every edge NCC 1.000 on all five) PASS; then market `spike`, factory `walk` and `saves`, glade `run1` and
  `run2` PASS.]
- **Painted art** (Task 4). `tools/paint_market.py` paints each screen into `art/newmaps/market_<n>.png` (+ `.json`:
  seeds, models, prompts, texture, grade, ground IoU, trace share) with the factory's recipe (3.4), importing its passes
  and steps: Qwen-Image-Edit renders the guide, Z-Image repaints it from step 4 of 8, the factory's concrete texture is
  laid on the painted floor, and the Lab statistics are pulled half way to the stock interiors'. Three things differ.
  - *Denser circuitry.* Task 3's floors had two or three short bundles each; File City's paving is covered with
    traces. `gen_market.circuit` now adds up to 30 bundles a screen at random (a fixed seed per screen): 1-4 lines,
    straight, an L or an S, the pads often staggered, each a cell clear of the walls and props on floor the scene's own
    collision leaves walkable, and 150 clear of every other floor trace. A pad is three crossed squares: the engine's
    cylinders have no caps and a flat ellipsoid's hit is float32 noise, so Task 3's pads never showed in the guide.
  - *The traces keep the painter's strokes and are toned to the plaza's cream.* The texture step blurs what it covers,
    and a trace is 3-5 px wide, so the texture is not laid on the traces as painted (lighter than the 15 px median of the
    paving round them, on scene ground). The painter drew them a greener gold (Lab about 186 119 155); their a and b move
    to the plaza's (TWNB06's traces, 190 127 147, measured as the interiors' numbers were).
  - *Prompts* (the brief's two looks, then what the guide's colours are): the floor is grey stone paving with pale
    cream printed-circuit traces inlaid flush, parallel bundles, rounded corners, round pads; the walls carry circuit
    board panels and cables. "A lit doorway", the factory's words, came out blown to white on all four BMHD1 seeds and
    cut strip 112, so a doorway is told to carry the same paving at the room's own light.
- **Art checks** in `gen_market.built`, the factory's: the art is the paint frame's size, its ground IoU at least 0.75,
  the collision fitted to it with the racks and the counter cut into foreground sprites, then every record, spawn and
  partner spot is floor, every strip target is its strip, strip 110 loses no cell and strip 112 keeps every row and
  three cells of its first, everything is reachable and BMHD4 keeps its arena. Plus two: `MIN_TRACE`, at least 3% of
  the scene's floor-trace pixels must classify as `trace` (the plan's floor), and `MIN_LIT`, at least 15% must
  classify as `trace` and stand `TRACE_LIFT` (L 20) over the 15 px median of the paving round them. The classifier is
  fitted on the painting's own pixels at the scene's traces, so alone it reads a faded smear as trace (BMHD1 41.7%);
  the lift does not: smeared art reads 3.6-8.6% lit on the five screens and fails, the picks 31.3-54.5% and pass. The
  classifier's 9 px erosion left the thin trace no training pixels at all (0% even on the flat guide), so `E.classify`
  takes a per-label erosion and the trace's is 3 px (82-99% on the flat guide). The wall traces are labelled `wall`
  for the classifier and the IoU (`scene_labels`): only the floor's are ground. The factory's two grate corrections are
  not used: label 1 is the trace here, and holding the scene's label near it would make the trace check pass by fiat.
  The floor traces are judged on the scene's own collision, not the art's. Without art a screen uses its flat guide.
  The art is painted over `circuit()`'s random layout, and numpy's Generator stream is not promised stable across
  versions, so `scene` asserts each screen's layout hash (`CIRCUIT_SHA`, laid with numpy 2.4.4, which each art JSON
  records): a changed stream fails loudly, asking for a repaint or a pinned layout.
- **The picks** (seeds 1-4 per screen, qwen = z; `paint_market.SEEDS`): BMHD1 2:2, BMHD2 1:1, BMHD3 3:3, BMHD4 3:3,
  BMBR1 3:3; ground IoU 0.933, 0.901, 0.919, 0.927, 0.927; trace share 64.2%, 74.3%, 67.0%, 86.5%, 65.7%. BMHD1 was
  swept under three prompt versions (the last: trace share 53.2, 64.2, 57.6, 62.8% for 1:1-4:4). Of the other
  candidates, BMHD1 1:1, BMHD2 2:2 and 3:3 and BMHD3 1:1 and 2:2 failed "strip 112 must keep every row" (a doorway
  painted too bright or dark, [inferred] from the BMHD1 overlays under the first door wording), and BMHD4 1:1, 2:2 and
  4:4 failed "needs an open arena" (painted props in it, [inferred]); BMBR1's four all passed, and 3:3 shows shelves of
  goods rather than racks. Trace coverage of the floor (pixels 20 over the 15 px median of the paving round them) is
  11.5-14.8% on the five backdrops against 11.2% on TWNB06's open paving, but the plaza's lines are thinner and more
  numerous. With the traces inpainted away, BMHD1's and BMHD4's art read 0.0% trace and fail both checks; smeared
  (a 15 px median over them, faint cream bands left), all five fail `MIN_LIT` (lit share 3.6-8.6%).
  Re-running the painter with `SEEDS` reproduced all five candidates bit for bit. [run 2026-11-21: market `walk` PASS
  (port 7401; now also each screen's foreground sprites as map objects and their texels in VRAM) and `walk --wide`
  PASS (7403; every edge NCC 1.000, 0% left out). `walk --wide` needs cv2, so it runs on the ComfyUI venv's Python:
  on the retcomm one it stopped at the first edge (7402).]
- **Circuitry for the glade and the factory (Part 8 Phase D).** The Hidden Glade (1 screen) and AFAC1-4 carry the market's
  circuit-board traces in their floors, as art only: walls, exits, characters and scripts are the pre-Phase-D bytes.
  Code: `tools/newmap_circuit.py` (the market's trace builder, gates and the band), `tools/paint_circuit.py` (the
  painter), the `circuit` path of `gen_factory.built` and `gen_newmap.build_screen`; art in
  `art/newmaps/{glade,factory_1..4}_circuit.png` (+ `.json`: seeds, passes, band, gate numbers).
  - *Two arts, and why.* Each screen keeps its layout art (`glade.png`, `factory_<n>.png`) and gains a circuit art.
    Both generators fit the collision grid, the foreground sprites and the object block to the classified layout art, so a
    whole-screen repaint, as the market's, would move all three. Geometry therefore stays on the layout art; the circuit
    art only supplies the backdrop pixels (so the palette and the sprites' texels too).
  - *The band.* `newmap_circuit.band` is the scene's trace pixels grown by `BAND` (4 px, a 9 px dilation), inside the
    layout's painted ground shrunk 2 px, so it never reaches a prop or sprite pixel (the rows outside the backdrop crop,
    in the factory and the glade, use the trace pixels dilated with a `2*BAND+1` square on scene ground,
    `paint_circuit.paint_band`). The painter changes only the band; `paint_circuit.main` and the generators
    assert the circuit art is identical to the layout art outside it, and `test_circuitry` re-checks it per screen.
  - *The market's gates, unchanged.* `gates` is the market's `painted_map` on a gate-only copy of the `Screen` with
    `trace` appended as label 6 (`dataclasses.replace`; never on the screen's own labels, because `foreground_pixels`
    reads labels 1 and 2 and the classify fits must not move): ground IoU >= 0.75, `MIN_TRACE` 3%, `MIN_LIT` 15% at
    `TRACE_LIFT` 20 over the 15 px median, the trace eroded 3 px. `test_circuitry` asserts every constant and
    `floor_bundle` equal `gen_market`'s (and `paint_market.TRACE_LAB`). Only the floor's traces are laid (no wall plates:
    they would widen the band onto walls). The factory lays 30 bundles a screen on label-0 floor the layout grid leaves
    walkable and not under a grate (seed screen + 1); the glade 14 (`gen_newmap.CIRCUIT`, seed 1) on the cells its layout
    grid leaves walkable, grass, earth and path alike, so the pond stays clear. Each layout is pinned by sha
    (`CIRCUIT_SHA`), as the market's.
  - *Palette quota.* `quantise` gets the layout's painted map with the trace pixels set to label 6, so the thin traces
    keep a share of the screen's one 255-colour palette and do not dither away.
  - *The painter.* Z-Image-Turbo alone on the guide (the layout art with the traces flat-coloured `FLAT_TRACE`), entering
    at step 5 of 8 (`--sweep 0:N:5`), at 1152x960, under a mask of the band grown 11 px (about two latent cells:
    `SetLatentNoiseMask` works at 1/8 resolution); then composited as `layout*(1-w) + painted*w` with `w` the
    band blurred 1 px, the traces' Lab a and b toned to `TRACE_LAB` (the market's rule), and everything outside the band
    put back to the layout's. The first recipe, as the market's and the factory's (Qwen-Image-Edit, then Z from step 4),
    passed the gate on AFAC4 but Qwen repainted the band's floor, leaving a darker, smoother sleeve round every bundle
    (trace share 59-71%, lit 19-32%); a low-frequency match to the layout barely reduced it and lost the lit share, so
    the Qwen pass was dropped (the path is kept, `qwen > 0`). Z alone sees the layout's own floor and keeps its grain
    and tone in the band: AFAC4 lit 56-67% over the step-5 seeds against 19-32%. Faint sleeves and a few lost traces
    remain (plan, Task 2 and 3 notes).
  - *The picks* (seeds 1-4 per screen, AFAC3 1-8, AFAC4 1-6; `paint_circuit.SEEDS`, `z`, with `qwen` 0 and `z_start` 5):
    glade 3, AFAC1 3, AFAC2 2, AFAC3 3, AFAC4 6. Gates (ground IoU / trace share / lit): glade 0.798 / 87.2% / 71.8%,
    AFAC1 0.832 / 78.8% / 71.6%, AFAC2 0.870 / 85.8% / 74.8%, AFAC3 0.831 / 88.7% / 80.2%, AFAC4 0.869 / 81.5% /
    66.6%. The layout arts on the same gate score lit 0.0 (AFAC4: IoU 0.868, trace 47.4%), and a flat paste of the
    traces on the glade scores IoU 0.742, under the floor: the painted glade candidates reach 0.789-0.799, so no lever
    (`CIRCUIT`, `CIRCUIT_SHA`) moved. Seeds were rejected by eye at 1x and zoomed: gold or coin pads, dotted or beaded
    or hatched lines, white smears, dark specks, invented red dots, trace bundles redrawn at 45 degrees, tile grout
    erased in the band. Re-running the painter from `SEEDS` reproduces each pick byte for byte (numpy 2.4.4, recorded
    in each JSON). On the glade's night CLUT the traces read as pale blue-grey lines [seen, `build-debug`'s
    `backdrop_night.png`; no metric].
  - *The offline proof* (`tools/test_circuitry.py`, 6 tests): the base build (`circuit` off) of all five screens still
    hashes to the pre-Phase-D `screen.map` and `screen.tfs` shas (`BASE_SHA`); the shipped MAP and TFS differ from the
    base build only in the TIM art (`map_skeleton`, `tfs_skeleton`: the header, collision, object block and sprite order
    equal), `map.toml`, `script.txt` and the packs' manifests are the base's bytes, and the glade's script still compiles
    to its pinned sha; each layout art fails the gate (`MIN_LIT`, not vacuously: at least 200 eroded trace pixels); the
    circuit art equals the layout art outside the band; `floor_bundle` and the constants are the market's. The five
    pairs of payload hashes in `MOD_PAYLOADS` (`verify_setup_package.py`) are refreshed.
  - *In game* [run 2026-12-06, on the branch merged with main `b1fb8bf`, seed `hdb-world`]: `verify_newmap.py run1`
    PASS (port 8723: the glade's TFS resident, its grid live, the pond stops the tamer 300 units short, the bush drawn
    over the tamer, the save names the glade, the warp back), backdrop NCC 0.80-0.97 at the four camera stops;
    `verify_factory.py walk` PASS, 75 checks (port 8726: all four screens there and back, each TFS resident and grid
    live). The first walk (port 8724) failed from AFAC1's worker check on: after the confirm the tamer stood pinned at
    (-2350, -2746) by the worker and every later step failed from there; the lone rerun passed, and the grids are the
    base's bytes, so it is the wandering worker, not the art [run]. The five screens' screenshots show the traces at 1x
    [seen]. A worktree build needs main's `generated/` (a junction is enough) and `overlay_toolchain/`: without
    `generated/` the exe links no static game code and boot dies at frame 205 on an unknown dispatch to 0x800EE800 [run].
  - *Follow-up.* `gen_market` should be folded onto `newmap_circuit` (its `trace`, `circuit` and gates) now that Phase B
    has merged; it was left alone here because it imports `gen_factory` at the top and Phase B was changing it.
- **The proof screen**, row 250 `BMHD4`: since Task 3 the route's boss chamber (above); before it, the factory's hall
  (`gen_factory.hall(None)`) as a flat guide, flags 0xC8, Gear Savanna's arrival card and FACT01's music as stand-ins,
  reached by a debug warp.
  MetalEtemon stands at the factory boss's spot with Machinedramon's stand-in numbers and his own moves (Sonic Jab,
  Megaton Punch, Buster Dive, finisher 92). Task 1 gave him a predefined fight (`1E 00 FA 01`, 0xFB his id, 0xFC/0xFD
  empty): an open fight lets every NPC on screen roll to join (`src/main/btl.c:262-339`), and the small Goburimon
  stand-in has no battle anims. A predefined fight plays music 0, not his own. Task 2 swapped his talk for the service
  spike (below); Task 5 gave him his fight back (next bullet) and moved the spike talk to the back room.
- **Fights, haul and recruit** (Task 5; `CAST`, `PLAN`, `SHOWN`, `boss_talk` in `gen_market.py`).
  - *Goons.* A Goburimon pair and a Fugamon pair on each of BMHD1-BMHD3 and a Fugamon pair beside MetalEtemon on BMHD4,
    each a factory regular (3.4): a Guardromon's numbers with its own moves, autotalk 0, one thug line, then a fleeable
    predefined fight of the pair (`gen_factory.talk_section`, now taking another map's records and lines). They are
    back on every visit. Heap estimates: 140,756 B on BMHD1-3 (75,096 B read free in game), row 250 unchanged at
    177,574 B (38,296 B free with the new load order, the Fugamon first).
  - *A flee from BMHD1 lands on GCAN07*, whose arrival (DG script 42, section 0xFE) never clears pstat 0xFA, so the
    next fight anywhere would run predefined with the pair's stale ids (GAME.md 6.1). `market_vblank` clears 0xFA on row
    42 (`HOST_ROW`) when it reads 1 with no script running: a live predefined setup always has its script running, and
    the generator asserts GCAN07's script never writes 0xFA and that `HOST_ROW` is `HOST`'s row. Without the clear,
    `fights` read 0xFA = 1 on GCAN07 (port 7503); with it, 0 (7504).
  - *MetalEtemon's fight* is kept predefined (0xFA = 1, 0xFB his id, 0xFC/0xFD empty), fleeable (trigger 1 clear), him
    alone. Not predefined, the Fugamon beside him would roll to join (`src/main/btl.c:262-339`), and the music would be
    no better: an open fight plays `ENEMY_MUSIC_MAPPING[type - 0x43]` only for types 0x43..0x6F, and his is 0x41, so it
    would get track 1, the ordinary battle tune (`:360-377`). A predefined fight plays battle font 0x21 track 0,
    stock's scripted-fight track: all 36 DG scripts with `SET_PSTAT 250 1` get it, the boss fights among them (TUNN02's
    Ogremon gang, script 26; WaruMonzaemon on OMOC08, 145; CHKA01's last fights, 63) and small ones too (GCAN05's
    Agumon, MAYO00's Dokunemon). The goons' fights play it as well, as the factory's do. A distinct track would take an
    entry hook on `playMusic` or `loadBattleData` (as `tickConditions` is hooked), scoped to his fight: not built. Numbers: HP 9000, MP 20000, Off 700, Def 600, Speed 480, Brains 400, 9,999 bits; Megaton Punch, Buster Dive,
    Thunder Justice, finisher 92 in slot 3. `fight_sim --market`: 50.3 % against the average Ultimate with 3 x 5000
    heals (glade boss 80.8 %), each goon 100 %. One unpoked fight (`measure`, the default 5500/5000/600/600/450/450
    MetalGreymon, 3 heals) was lost in 101 s with him on 5,273 HP: the partner's MP ran dry at about 60 s while his,
    20,000, still held 12,980 (port 7508). A trained 7000/6500/750/750/600/450 with 3 heals lost too, him on 1,982
    (7514; the sim gives that cell 100 %); a maxed 9999/9999/999/999/999/450 with none won in 70 s on 4,587 HP (7515)
    [run 2026-11-21, one run each; GAME.md 7.18]. The sim is kind here as it is to the glade's and factory's bosses.
  - *The haul* is the glade's `E.haul_tail` (now with an `owner`, so every box is his): `HAUL_ITEMS` (`PRICES[3]`'s
    items, 5 med.recovery and 3 MP Floppy, plus 5 of each stat chip, items 23-28: eight kinds; since Part 9 Phase C the
    Meteor Disk is a ninth, so at most 9 free bag slots, which a player can always clear) and 100,000 bits, refused whole for a full bag, stack or purse (scratch count in
    pstat 90; 91 in the DLL-era bytes), then trigger 631. His exit lines name no stock place, and since Part 9 Phase C
    they name the Meteor Disk ("Take this Meteor Disk too.").
  - *The recruit.* Row 250's section places MetalEtemon inside `IF trigger 631 clear`; the back room's places its hint
    goon (a Goburimon) inside `IF 631 clear` and MetalEtemon inside `IF 631 set`. The goon does not stay once he comes:
    with him it would be about 185 KB, more than `largest_targets` ran with. Back-room MetalEtemon's talk is a menu
    (Part 9 Phase C) whose `Evolve` row is the service (Task 6, below); `verify_market.py`'s service modes poke 631,
    pre-set `dw.market boss_disk` (so the catch-up shows no box) and take `Evolve`.
  - `proof` mode is retired into `boss`, which checks the table tail first; the box_size path (pstat 99) is gone.
  [run 2026-11-21: market `fights` (7504) and `boss` (7505; with the chips added, 7516) PASS; in the boss fight battle font 0x21, track 0,
  `IS_PREDEFINED_BATTLE` 1, enemies exactly his slot; a flee from BMHD4 left 0xFA 0 on BMHD3.]
- **The service hand-over** (`content/content_services.cpp` since Part 8 Phase B; before it `dw_market.c`, plugin
  `dw.newmaps.market`, Tasks 2 and 6). The script and the responder talk through
  unsaved pstats (the plan's table: 92 request, 93 result, 94 stage, 95.. the page, 98 the pick), so a reset clears a
  half-done request and nothing needs savestate care: even the page cursor is found again from pstat 95.
  - Requests 1 (open), 2 (next page) and 4 (check the pick) are answered at VBlank; the script polls with `67 00 01 00`
    and an IF on 92. Request 4 (Task 7) runs after Do it and before anything is taken: 93 = 0 if pstat 98 is in
    `next_level_list(level + 1)` for the partner now, else 1 and the script refuses ("Nothing for ya. Scram.") unpaid.
    The talk also starts with an IF on 92 == 3: a paid request still waiting for the hook (one of its guards holds it,
    game time stopped, say) gets "Patience. Already on it." and the end, so request 1 never overwrites it. The hook's
    own re-check stays and counts a dropped pick as `market.paid_pick_dropped` (`mod_counters`; since Phase B
    `content.service.paid_pick_dropped`).
  - Request 3 (evolve) is answered by an entry hook on `tickConditions` (0x800A8F38, in `game.toml`'s
    `mod_function_entry_funcs`, so `generated/` had to be regenerated). It acts only once the script is over
    (`IS_SCRIPT_PAUSED` 1), with partner state 1 and tamer state 0, and does what natural evolution does: clears
    `HAS_USED_EVOITEM`, writes Sukamon's backups for target 0x27 (pstat 5, `sukaBackup*` and virusBar 0, as
    `partner_impl.c:2128-2143` does), writes `EVOLUTION_TARGET`, calls `tamerSetState(6)` and `partnerSetState(13)`
    through `psx_mod_call_guest` (return address: the hook's own `$ra`). The function's natural branch and tail then see
    partner state 13 and leave the target alone. Since Task 6 it also keeps `tickConditions`' own guards (`GAME_STATE`
    0, `IS_GAMETIME_RUNNING`, `FADE_PROTECTION` not 1; `partner_impl.c:2072-2074`), clears 92 first and evolves only if
    the pick is in `next_level_list(level + 1)` for the partner it sees then, so a stale or poked pick is dropped.
  - *Part 8 Phase B moved it into dw.content* (Task 5), so a pack screen reaches it by name and it never waits on a
    feature that is off. A script's `service market_evolution` (`content_mapscript.cpp`) compiles to `1E 00 2D <talk>`
    (pstat 45, `SERVICE_OWNER_PSTAT`, the owner) and `17 00 FC 00 <talk> 00`, `JUMP_TO_FILE` 252 at the talk's own
    section number; `JUMP_TO_FILE` calls `getScript` itself (`script_interp.c`), so dw.content's filter
    (`map_get_script`, `content_maps.cpp`) serves 252 first, before any row lookup: `content_service_script(owner)`, the
    generator's one-section script (`gen_market.service_script`: section `owner` at offset 8, `service_talk` with every
    `1B` speaker byte `owner`; the generator finds those bytes by diffing two owners, so the picker's `1B FF` stays),
    counted as `content.serve.service` and logged `script 252: service market_evolution served for talk section N`.
    The responder is the same code: requests 1, 2 and 4 from `content_vblank` whenever pstat 92 holds one, request 3
    from dw.content's own `tickConditions` entry hook (`evo_tick`, before the evolution items' work) behind the same
    guards; its counter is now `content.service.paid_pick_dropped`. The bound and deny list are in
    `content/content_services.inc` (`SERVICE_STOCK_BOUND`, `k_service_allow`, `k_service_deny`, `SERVICE_PAGE`, the
    roster gate, the script bytes and owner offsets), which `gen_market.py` writes in place of `dw_market.inc`.
    `dw_market.c`'s clear of a stale 0xFA on GCAN07 (row 42) is gone: dw.content's generic clear does it (GAME.md 6.1).
    The market package kept its manifest: its `[[plugin]]` entry listed no hooks, and `DW_FILE_PLUGINS` in
    `dw_newmaps.c` keyed the market's files, scripts and checksum entry on the plugin id `dw.newmaps.market` until the
    market became a folder (Task 6, Delivery above). `content_check` builds `content_services.cpp` with `CONTENT_OFFLINE`, which
    leaves out the responder, so `content_check service-script <talk>` prints the served bytes offline.
    Tests: `test_content_check.py` `Services` (the compiled bytes, the refusals, the served script equal to the
    generator's but for the owner bytes); `verify_maps.py service` (a dw.test screen with the factory and the market
    off: talk 7's `service market_evolution` is served as 252, every box is talk 7's, the responder answers, the
    purchase is exact, the partner evolves, and a second talk is served as 252 again: a talk start
    asks `getScript` for the screen's own id, which the filter always serves); `verify_market.py boss` now also flees MetalEtemon's fight entered
    straight from GCAN07 and reads 0xFA 0 there with `content.map.stale_fa_cleared` bumped. `Spike.evolved` waits 3,600
    game frames rather than 120 s: on a slow host (CONTINUE about 130 s) the 1,600-frame scene ran past the wall budget.
    [run 2026-12-05: `verify_maps.py service` without the responder wired (8601: served as 252, owner 7, the open
    unanswered, RED), with it 8608 PASS; `verify_market.py market` 8605, `spike` 8609, `boss` 8614; `verify_factory.py
    walk` 8611; `verify_maps.py serve` 8612 and `cast` 8613; with the second talk, `service` 8615; `verify_market.py
    fights` 8616 (a goon's flee onto GCAN07 by the route, 0xFA 0), `spike --roster` 8617; `verify_content.py hooks`
    8618; all PASS.]
  - 1.5 changes only two words of `tickConditions`, the lui/addiu of `&DIGIMON_DATA[0].level` (0x800A9150), so it runs
    interpreted there and the entry hook still fires; `tamerSetState` and `partnerSetState` are identical. The plugin
    reads `DIGIMON_DATA` from that same lui/addiu (0x8012CEB4 stock, 0x801F4300 on 1.5).
  - `next_level_list(level, out, max)`: the species with `DIGIMON_DATA` level == level, in id order, below the running
    setup's bound and not in the deny list (`content_services.inc` since Phase B, `dw_market.inc` before; generated: ids only). The bound is
    `SERVICE_STOCK_BOUND` (was `MARKET_STOCK_BOUND`) 63 plus `k_service_allow` (64, 65) with the roster off, and every id below 0xB4 once its relocation is live, detected as
    `dw_roster.c` does (the word at `ROSTER_DETECT_VADDR` 0x8011D364, `MMD_NAMES[114]`, which only the roster rewrites,
    holds `ROSTER_DETECT_WORD` 0x80133EDC; the generator asserts both; until Task 9's Ruling V it was the versus select
    site's lui). Why 63 and not Task 2's 61: a partner's type indexes `EVO_PATHS_DATA` (62 rows, [type - 1], read
    at levels 2-4) and `EVO_REQ_DATA` (63, [type]); RAISE and gains have 66, ITEM_TAKE 67, the training anims 68, and
    `EVO_CHART_BOXES` (the 61-row table 4.1 calls `EVOCHART_ICONS`) is read by the chart's cursor, not by the partner's
    type. So types 1-62 are covered; Task 2's 1-60 left out MegaSeadramon (61), which stock Seadramon reaches naturally.
    Gigadramon and MetalEtemon are Ultimates, which read no `EVO_PATHS_DATA` row, and ran as partners with the roster off
    (`item_ultimates`); Panjyamon is a Champion (level 4 in `DIGIMON_DATA`), and its row would be index 62, one past the
    table, whose bytes read as targets 25, 85, -128, 105, -62: aged to evoTimer 150 with Vegiemon's requirements met, a
    stock Panjyamon evolved sideways into Vegiemon (25), a Champion. So it is sold only with the roster on. The level
    lui/addiu tells the editions apart (0x8012CED1 stock, 0x801F431D on 1.5; anything else sells nothing). On 1.5 the
    bound is `MARKET_DW15_BOUND` 0xFF (ids a byte pick holds below the pages' end mark; the plugin's lists are
    `MAX_ID` long), and the deny list is
    `k_market_deny_dw15`, or `k_market_deny_dw15_roster` while roster-15 is live: the word at 0x801F0D44, in 1.5's
    `setDigimonRaised`, reads 0x1020000D only after roster-15's rewrite (`gen_roster_dw15.SET_NEW[1]`; plain 1.5 holds
    0x1020000A). The stock roster's 0x9F00 gate reads 0x3C028009 on 1.5, so it never fires there.
  - **The deny list** (`gen_market.partner_lists`, from the disc): a species of level 1-5 with an anim its MMD lacks, a
    move slot on none of its move's EFE species lists, or no gains row (stock's 66 rows, the roster's species and 114).
    The roster's view is its own: 114 is 115's record and `MOVE_FIXES` apply. "On none" rather than the roster
    generator's "on every list": `Disc.efe_lists` also returns junk lists for moves 36, 51 and 52, which the strict rule
    would hold against 15 stock partners (Seadramon, Numemon, Sukamon, Nanimon and others). The generator asserts no
    roster species is denied and every stock natural target is sold. The result is ids 115 and up (56 ids, all for want
    of a gains row), which only the roster's bound could reach.
  - **The 1.5 deny lists** (`gen_market.partner_lists15`, from the 1.5 image, sha-checked; `Disc15` reads it through
    `dw_tables.Disc` with the tables 1.5 moved, each asserted from 1.5's own code: `DIGIMON_DATA` 0x801F4300 from the
    level lui/addiu, the MMD names 0x80120FD4 from `loadMMD`, `ORIGINAL_TYPES` 0x801225A0 with bound 0x17F from
    `getOriginalType`). The same `can_run` test on 1.5's records, MMDs and EFE lists (1.5 changed four moves' EFE
    scripts and one move each of Numemon, Geremon and 135), plus: a gains row in 1.5's `EVO_GAINS` (0x8008BA20; it
    holds ids 1-65, and with roster-15 the roster's 51 too), and a raised flag that is not a trigger 1.5's scripts use.
    1.5's `setDigimonRaised` banks 63-179 at 0x262 + species, so Panjyamon, Gigadramon and MetalEtemon would set
    0x2A1-0x2A3, treasure chests in 1.5's scripts (`scan_trigger_ids.scan` over 1.5's DG.SCN and MAPHEAD.SCN); roster-15
    moves 63-113 to 0x296 + species, clear of them. Ids below 63 keep the stock band 0x200 + species, which scripts test
    by design (script 159 tests Drimogemon's), so it is not held against them; for 180 and up `setDigimonRaised` (1.5's
    and roster-15's) returns before writing anything. The trigger scan must decode with no error but the one known
    stop, `DW15_SCAN_STOP` (opcode 0x42 in script000, undispatched: the game pauses there too); any other error,
    or a second stop, fails the generator; `raw_scan` was tried and over-reports (0x2FD, 0x301, 0x305 in data). 1.5's own
    lines (180-222, 240; Glimhigh, 300, needs two bytes and is out) are read like the rest: their MMDs through 1.5's
    file table at 0x801F1000 (no ISO directory names them), their EFE lists with types up to 0x17F (`efe_max`). What
    1.5's natural evolution reaches, followed on from every species with a row, counts as runnable as 1.5 ships it:
    Veemon (114) has no row (EVL reads row 3 for 66-179), ExVeemon's finisher 92 is on no list of its type. Plain 1.5
    sells 10 / 11 / 24 / 41 / 17 per level, with roster-15 10 / 11 / 45 / 65 / 23; left out are 63-65 (plain only),
    the roster's ids without roster-15, 115-179 but Veemon, and the Angewomon copies 217-219. The generator asserts no
    roster species is denied with roster-15, every natural target of a species sold is sold and below 0xFF, and every
    id sold is below `PICK_TOP` 241, which the talk's setter switch covers (BMBR1.DG 6,838 B, four sectors).
  - The script (`gen_market.service_talk`, a small label assembler `asm`) shows `PAGE` names (3; `SERVICE_PAGE` in
    `content_services.inc`, written from it; `MARKET_PAGE` in the plugin before) and "More" under owner 0xFF: a box holds 4 entries without a speaker (GAME.md 4.5). A short
    page takes a 2- or 1-name box, chosen by IFs on pstats 96 and 97 == 0xFF, so `07` never names an empty entry. A pick
    copies its pstat into 98 through a `18` switch per slot sharing one setter per id below `PICK_TOP` (241; higher ids, 0xFF among them, go to the end). Triangle
    cancels any box (its cancel code jumps to his "Your loss" and the end); the yes/no and confirm boxes also have a No,
    so trigger 49, which blocks Triangle, cannot trap the player. The price items' names come through `09` from pstats
    80-85, which the stage's branch sets. BMBR1's script is 6,838 B, four sectors (5,878 B, three, before Task 7 widened
    the switch to 1.5's own ids).
  - **Tests** (`verify_market.py`): `market` runs the cases `stages`, `short_by_one`, `cancel_takes_nothing`,
    `refusals` (with, since Task 7, a pick poked at the confirm box: refused by request 4, nothing taken), `pending_paid`
    (Task 7: 92 = 3 with game time stopped; the talk sends no request 1 and shows no box, then the pick evolves) and
    `sukamon_backup`, each from a savestate taken on arrival in the back room (GAME.md 8.9 says what
    each checks); `item_ultimates --species N` starts N as natural evolution starts one with the roster off, fights on
    BMHD2, saves and continues on a second launch. The Task 2 cases (`spike`, `ultimate_tamer_level`, `aged_champion`,
    `evofix_off`) buy through the service talk now, and `largest_targets` starts its targets from the harness, since
    the hook drops a pick the partner may not buy. [run 2026-11-21: `market` stock 7613 and `--roster` 7620 PASS;
    `item_ultimates` 64 (7632) and 65 (7633) PASS, 63 (7634) evolved sideways into Vegiemon; `spike` 7640,
    `aged_champion` 7641 (still 0 frames with the guards), `evofix_off` 7652, `boss` 7643, `walk` 7644, `saves` 7645;
    the poked-pick check and the virus bar: RED 7650 with the re-check and the bar write compiled out, GREEN 7651;
    `stages` again paying exactly the price items (every stack emptied) 7660; `ultimate_tamer_level` 7661;
    `largest_targets` 7662 and `--roster` 7663 (heap 93,296 B after each scene). Task 7: RED 7701 on the old build (the
    poked pick was paid for and dropped, the pending request overwritten by request 1 and the offer shown), GREEN in
    `market` 7720 and `--roster` 7721; `walk` 7723; `item_ultimates --species 61` 7724 PASS (MegaSeadramon fought,
    saved and continued as itself; 62 is level 0, WereGarurumon with no model, so it is in no list).]
    `own_line` (Task 7, 1.5 only) buys 1.5's first own Champion through the picker against the same evolution started
    the natural way; since Task 8 it also reads that species' picker row back (its name and the entry's 0x0D line
    end, nothing else) and shoots the page, and `at_page` refuses a blank name. `--renderer software` (`--headless
    --renderer software`) and `--smooth60` (the feature ticked, `--hidden-window`, since the mod forces OpenGL and
    blends only when presenting) run any mode there; every run checks from the runtime's log which backend came up,
    and `--smooth60` that `dw.smooth60.passes` rose. The launcher offers Software and OpenGL only (`game.toml` has no
    `offer_vulkan`). A scene that does not complete now reports the tamer substate and a screenshot. [run 2026-11-22:
    `spike --renderer software` 7801, `spike` 7802, `spike --smooth60` 7803; the sweep in GAME.md 8.9, all PASS; the
    first `market --dw15` (7830) failed only `own_line`'s first, too exact row check, which read `ExVeemon
`, and
    passed whole after (7870).]
    The sweep's two exceptions. `verify_roster_evolution.py` (stock + roster, no market) failed twice (7867, 7871):
    on hdb-rewind, CONTINUE itself goes through Jijimon's opening questions, and `Game.enter_game`'s ten crosses end
    inside them (on the Day / Night box). It now enters with `field_drive.Field.enter`, which presses on until the
    player is in control, and passes [run 2026-11-22: port 7884, exit 0: the game chose 114 as predicted and
    Machinedramon's model bytes are resident]. `verify_roster_triggers.py`, `verify_versus.py` and `ws_sweep.py` still
    call `enter_game` and are likely to stop the same way on this card; they are unchanged (`verify_versus` relies on
    `enter_game` pressing no Cross after the first sign of a partner). The `refusals` flake: once, at port 7753, the
    case stopped in the harness's `force()` step after a savestate load, not in the purchase path: the partner had
    evolved (12, idle), and the tamer stayed in state 20 on an award box. Its cause is not established. It has not
    recurred (five `market` runs in the sweep), and `evolved()` now prints the tamer substate and saves
    `stuck_<target>.png` if it does.
- **On 1.5: `market-15`** (retired in Part 6 Phase B, 4.4; `tools/gen_newmap_dw15.py --package market`, below a marker in the manifest, which
  `gen_market.py` keeps when it rewrites the part above; hidden, `edition_of` the market, `[[requirement]]` on `dw15`,
  plugin `dw.newmaps.market`). Every write is copied with its guard read from the sha-checked 1.5 image. Nothing moves in
  MAPHEAD (the market has no tail section; `build`'s `mh = False`): the five row pointers are copied (1.5 holds the same
  filler pointers), and the section block goes to the same table offset in 1.5's own DG.SCN (LBA 162388, + 0x400), whose
  bytes there equal stock's. `market_checks` asserts on 1.5: the five rows empty with the stock filler, the names in
  neither 1.5's file table (0x801F1000) nor its ISO directory, MMM.DAT zero under every overlay, GCAN07 and ROOM07 with
  their loadingNames, `table[226]` = DG.SCN's size with no entry from 227 up a real offset, the nine price items named as
  on stock, GCAN07's script (read from 1.5's MAPHEAD) writing no 0xFA; and against the stock image (sha-checked too):
  `tickConditions`, `tamerSetState`, `partnerSetState`, `readPStat` and `writePStat` byte-identical but for the level
  lui/addiu, which must read 0x8012CED1 / 0x801F431D, the word at `ROSTER_LUI` not the stock roster's gate, and each
  global `dw_market.c` reads still referenced where stock references it (its lui/lo pairs and `$gp` accesses, gp
  0x8013BB2C: at most a tenth changed; `PARTNER_TYPE` keeps 125 of 126). `check_dw15_compat.py` (removed in Part 6 Phase B) reports the market as
  `edition` and `market-15` as `ok (1.5)` (33 guards). On 1.5 + roster-15, 1.5's own `EVL_applyEvolution` reads gains row
  3 (Agumon's) for every target 66-179 (its hook at 0x801F9B00), so roster-15's gains rows there are never read, by a
  bought evolution or a natural one; `verify_market.py` judges the formula against the row EVL reads.
  [run 2026-11-21: `market --dw15` 7711 (all cases but `pending_paid`, then rerun alone 7719), `market --dw15
  --roster` 7740, `walk --dw15` 7726, `--wide` 7727, `saves --dw15` 7728, `off --dw15` 7729, `fights --dw15` 7730,
  `boss --dw15` 7731, `walk --dw15 --with-factory` 7732 (`factory-15` and `market-15` both activated), and Task 2's
  `spike`, `ultimate_tamer_level`, `aged_champion`, `evofix_off`, `largest_targets` on 1.5, 7733-7737, all PASS.]
- **The heap ladder** (Task 1's `CAST_LADDER` and `verify_market.py proof --rung N`, both gone since Task 5, when `boss`
  took over the table-tail checks: the two buffers 0x61A8 apart, the sections at 0x65A8, row 250's pointer). Rung 1, MetalEtemon + Goburimon + Fugamon (estimate
  236,008 B): the game died loading the warp, seen as a connection reset (port 6802); the heap as the cause is
  [inferred]. Rung 2, MetalEtemon + two Fugamon (177,574 B): PASS on stock
  (6803), stock + roster (6804), 1.5 (6805) and 1.5 + roster (6806), 38,296 B free each time, so row 250's cast is
  MetalEtemon and two Fugamon (`PROOF_HEAP` now). The 1.5 runs used a scratch edition in the staged manifest only: the
  same writes with guards read from the 1.5 image, the section block at 1.5's own DG.SCN + 0x400 (LBA 162388, whose bytes
  there are the same stale ASCII); the runtime logged `market-15` activated. `Field.free_heap` (GAME.md 3.11) is the reading.

### 3.6 Content system

The always-on system that loads content packs from folders (spec
`docs/superpowers/specs/2026-11-22-moddable-digimon-design.md` §13, plan
`docs/superpowers/plans/2026-11-22-content-foundation.md`). Besides `mods/packs/`, `dw_content.cpp` loads extra pack
folders ("Generated pack folders" below), each while its feature is on: the generated `dw15`, the three map folders
(`dw.glade`, `dw.factory`, `dw.market`, 3.2-3.5) and `dw.moves`, the port's own moves, which those three require
("Part 9 Phase C" below).

#### Decisions (foundation spike, 2026-11-22)

Four framework facts the rest is built on. Each was proved in a throwaway
build-debug change (a scratch `dw.core` package, a scratch C++ plugin
`dw.content` in `CODEGEN_SETUP_SOURCES`, the roster's allocation removed), run
headless on the `hdb-rewind` card and entered with `Field.enter`. The scratch
was then reverted. Run tags are `spike_t1_<variant>`, ports 7311-7315.

1. **The always-on core** is a bundled package `dw.core` with one feature
   `core`: `default_enabled = true`, `hidden = true`, owning plugin
   `dw.content`.
   - **Hiding it.** `game.toml` sets `[runtime] hide_hidden_mod_features =
     true`. The launcher's visibility helper (recomp-ui
     `launcher_mod_visibility.c`) then never lists it, and "Enable all" and
     "Disable all" leave it alone. Neither the launcher nor the in-game Mods
     page was opened to watch this: the runs were headless. The port's other
     hidden features are editions and required features, which the player
     never ticks, so they lose nothing.
   - **Giving way to 1.5.** 1.5's feature `dw15` lists `dw.core/core` in its
     `conflicts`. A default-on feature the player never set gives way by
     itself to an enabled feature it conflicts with, and nothing is saved, so
     the core is back when 1.5 is off. Ticking dw15 never writes an explicit
     off for it, because the conflict sweep skips features left at their
     default. Proof:
     - `spike_t1_dw15` (port 7312, dw15 and roster on): no `dw.content`
       activation, 0x9F000000 reads open bus (FF), the 1.5 executable runs
       (0x800ED2A0 = 3C02801F), and roster-15 is implicit;
     - `spike_t1_roster` (7311) and `spike_t1_off` (7313): one activation each,
       logged once per process.
   - **A stale `enabled = false`** really does turn it off (`spike_t1_stale`,
     7314: no activation, arena open bus). The launcher never lists the
     feature, so it is written only by a hand edit. The in-game Mods page was
     not checked, so "hand edit only" is not verified there. No re-enable
     mechanism is built.
     - **The roster's requirement.** The roster's `roster` feature declares
       `[[requirement]] package = "dw.core" requires_feature = "core"`
       (Task 4). A requirement activates the core over an explicit off,
       unsaved (`mod_packages_test`).
     - **With 1.5 on, and no stale entry,** roster-15 replaces `roster` and the
       core still gives way (`mod_packages_test`, edition case).
     - **The hole, closed (Task 4, psxrecomp `40aacc8b`).** With 1.5 and
       roster both on and a stale off, requirements used to be derived before
       editions swapped in: the roster's requirement made the core an explicit
       selection that no longer gave way, and it ran beside dw15 with the plan
       reported ok. The resolver proposal below is now in the framework:
       requirements and editions settle together, so a requirement whose
       owner an edition replaces is not derived, and the conflict check reads
       the effective selection. `mod_packages_test` flipped the pinned check
       (the core stays off, no implicit entry) and refuses a derived conflict.
     - **A constraint cannot stand in for the requirement.** I evaluated the
       port-only fix, a roster `[[constraint]] kind = "requires_feature"` on
       the core, which would refuse a stale off rather than force the core on.
       It does not work: a `requires_feature` constraint names a feature of
       its own package only, and naming another package's feature is a scan
       error (`requires_feature references unknown feature`, pinned in
       `mod_packages_test`). The hole therefore needs a resolver change.
     - **Resolver proposal (framework, generic).**
       - **Behaviour.** A `[[requirement]]` whose owning feature is replaced
         by an active edition (`edition_of`) is not derived; the edition's own
         requirements are. Requirements and editions are settled together to a
         fixed point in `effective_selections`, instead of requirements
         first.
       - **Second rule.** The feature-conflict check in `resolve()` also runs
         on the effective selection. A derived feature that conflicts with an
         enabled one refuses the plan, with the same diagnostic that names
         both features. It must never run beside it silently.
       - **API.** None new; manifests are unchanged. `ModResolution::errors`
         and `diagnostics` gain the derived-conflict case.
       - **Test.** In `mod_packages_test`, the pinned check flips to:
         - with a stale off and the requirer replaced by its edition, the
           default-on feature stays off and the plan is ok, with no implicit
           entry for it;
         - a new case: a requirement that derives a feature conflicting with
           an enabled one makes `resolve()` refuse with the conflict
           diagnostic.
     - **The plugin rule (port, every later task).** `dw.content` runs only on
       the stock executable (until Part 6 Phase B also with dw15 inactive, the flag below, now gone). Otherwise it stays inert: no
       allocation, no fills, and hook, VBlank and savestate bodies return
       immediately.
       - **dw15 check, before allocating.** `dw_dw15.c` gains an activation
         callback for `dw.dw15` that sets a port-wide `dw15_live` flag, and a
         session-reset callback (`psx_mod_register_session_reset_plugin`) that
         clears it at every session start. The 1.5 package activates before `dw.core`
         because plugins activate in package-id order. `dw.content`'s
         activation reads the flag first and returns without allocating if it
         is set.
       - **Stock-executable check, at first entry.** The executable is not in
         guest RAM at activation, so this check runs at the first
         `initializeHeap` entry hook, before any fill. `dw.content` reads the
         stock code word at 0x800ED2A0 (`3C028013`, `lui v0,0x8013`; 1.5 has
         `3C02801F`) and, on any other value, clears its live flag for the
         session. This check cannot undo an allocation already made: the
         block stays zeroed and unused.
         - **0x800ED2A0 is one of the core's own patches (Task 4),** a
           `DIGIMON_DATA` lui that reads `3C029F01` with dw.core applied. So
           Task 5 moved the probe to `CONTENT_STOCK_PROBE` 0x800BC3F0, a
           MOVE_DATA lui (`3C028012`; 1.5 moved MOVE_DATA, so `3C028013`
           there) that no package patches: `gen_content_core.py` asserts the
           disc word and that no preloaded manifest's `main_exe` patch touches
           it, and `check_dw15_compat.py` (removed in Part 6 Phase B) sees the radius cheat's gate on it
           pass on one game each.
       - Every hook, VBlank and savestate body tests the live flag first.
     - **Owner: Task 4. Closed by route (a)**, the resolver change above.
       Route (b) cannot close it: a plugin can refuse to fill, but the roster's
       guarded patches (evolution wiring to 63+, the item un-gate, slot 114's
       record) still apply without an arena. Tasks 4 and 5 implement the plugin
       rule above in `dw_dw15.c` and `dw_content.cpp`.
     - **The session reset runs before every activation (checked, Task 4).**
       `mod_runtime_activate_plugins` (psxrecomp `runtime/src/mod_runtime.cpp`)
       calls `mod_reset_plugin_sessions()` (:3879), which runs every
       registered plugin's session-reset callback whether or not its package
       is in the plan, and returns early only after it when the plan is not
       ok. The activation loop over `plan.plugins` comes after (:3918). So
       `dw15_live` is cleared at every session start before `dw.dw15` sets
       it, and the 1.5 package sorts before `dw.core` ('1' < 'c').
   - **Why not `enabled = true` written explicitly.** An explicit on would
     turn a 1.5 tick into a hard conflict error, or into "last action wins"
     switching dw15 off. Never write the core's state.
   - **Activation order.** Plugins activate in resolution order: packages
     sorted by id, dependencies first. `dw.core` sorts before every other
     active `dw.*` and `psx.*` package (the 1.5 package only conflicts with it), so
     its allocation is the first one.

2. **The packs folder** is a `[[resource]]` on `dw.core`:
   `format = "directory"`, `default = "packs"`, `default_root = "mods"`,
   `identity = "contents"`. It resolves to `<exe>/mods/packs`, beside
   `mods/texture-packs`.
   - **Why not `<exe>/packs`.** A package-relative default lands in
     `mods/bundled/`, which every build wipes, and nothing else could name a
     folder outside the package. `default_root` and `identity` are a generic
     framework addition (format 14, §8). `<exe>/mods/packs` is the nearest
     equivalent, and it follows the texture-pack precedent.
   - **Reading it.** The plugin reads the path with
     `psx_mod_current_resource_path("packs")` and walks it with
     `std::filesystem::u8path` and `_wfopen`. Never call narrow `fopen` on
     the UTF-8 path. A missing folder means no packs. Proof:
     `spike_t1_roster` logged the folder, read `dw.test/pack.toml` (33 B)
     and parsed `id = dw.test`.
   - **The fingerprint, before.** The folder entered the plan fingerprint by
     its absolute path (`canonical_resolution`). Two machines with the same
     packs never matched, two with different packs at the same path did, and
     netplay refused every path-only folder (`netplay_resources_verified`).
   - **The fingerprint, now.** With `identity = "contents"` it enters as a
     SHA-256 of the folder's files: sorted relative paths, sizes and bytes. A
     missing folder hashes the same as an empty one, so both mean stock. The
     same packs under another root match, and any changed byte or rename
     differs (`mod_packages_test`). So the pack set is in the fingerprint,
     and through it in netplay's equality check.
   - **Netplay today.** This title sets no `[netplay] content_negotiation`,
     and the build has `ENABLE_NETPLAY_IF_PRESENT` commented out. A netplay
     session would clear the plan, so the core and every pack would be off on
     both peers: stock against stock, never mismatched. The content
     fingerprint is what makes a negotiated match with packs possible later.
     Netplay with packs has not been run.
   - **Save slots.** `dw.core` (since Task 5's fix round), roster, the new
     maps and 1.5 are `save_compatibility = "isolated"`, so their save-state
     slot namespace follows the fingerprint.
     - Without 1.5, adding the active `dw.core` re-namespaces those slots
       once, and every different pack set gets its own.
     - With 1.5 on, nothing moves: a package that gave way leaves the
       fingerprint exactly as if it were absent (`mod_packages_test`).
     - Memory cards are unaffected.

3. **C++ and TOML in a plugin work as is.** A `.cpp` in
   `CODEGEN_SETUP_SOURCES` compiles into `psx-runtime` with
   `runtime/include` and `recompiler/lib/toml11` on its include path, and
   with exceptions on. The scratch plugin parsed a pack file and caught a
   malformed inline string (`id = [unclosed`) inside the plugin. Every
   `toml::parse` must sit in a `try` in C++: no exception may cross into the
   C callback frame. Use the runtime's `toml.hpp` (toml11), not a C TOML
   library.

4. **The arena block is 0x28000 B (160 KB) at 0x9F000000, allocated once by
   `dw.content` at activation.**
   - **Proof.** `spike_t1_roster`: the core's 0x20000 block came back at
     9F000000 as the first allocation. The roster, with its allocation
     removed and its base pointed at the core's block, filled it
     (`EVO_REQ[114]` read back equal to `k_evo_req_114`).
   - **Measured from Task 4's layout** (scratch `arena_measure.py`), 16-byte
     aligned:
     - 16 species tables at 255 rows, 178 B a row: 45,390 B;
     - the stock-format path copy, rows 0-127: 1,408 B;
     - slot skeleton bones, 75 × 64 × 2: 9,600 B. Stock's largest is 32
       bones, type 115;
     - slot model names, 75 × 16: 1,200 B;
     - the slot table, 75 × 8: 600 B;
     - the registry hash: 32 B;
     - pack variables, 1,024 × i32: 4,096 B (Task 9 reads it as 128 rows of 32 B: a name and an i32 each).
     - Three of these are this spike's own assumptions, not Task 4's: the
       64-bone cap, the 16-byte names and the 1,024 variables. The loader
       must enforce the bone cap.
   - **The term that decides it is the EVL shard scratch.**
     `EVL_buildShardSet` writes 6 B per counted vertex or face. When every
     object owns its own vertex and primitive bytes, each of those takes at
     least 8 B of model file. So an ordinary model of the largest size the
     partner buffer holds (0x18800 B) needs at most 0x18800 × 6/8 =
     75,264 B, and the scratch is sized to that.
     - The measured worst cases are far below it: stock type 115 needs
       8,514 B, 1.5's Gigimon 14,094 B.
     - The bound is not a proof against a crafted model. TMD object headers
       carry independent offsets, so a pack model can share vertex or
       primitive ranges between objects and exceed it. The pack loader must
       compute `shard_demand` for every model and refuse one that exceeds the
       scratch.
   - **Total 137,680 B (0x219D0)**, so 0x20000 is too small. 0x28000 leaves
     26,160 B (16 %) for later tables. A different size rejects every
     existing savestate (`memory.c` compares the allocated total), which is
     why the size is chosen once, with room.
   - **Existing savestates stop loading once.** `memory.c` ties the
     savestate and its layout cookie to `mod_memory_used`, which moves to
     0x28000 when the core lands. So every savestate made before Part 1
     stops loading once, stock and roster alike.
     - Memory cards are unaffected.
     - The owner accepted this: it is unavoidable for an always-on fixed
       arena.
     - The CHANGELOG must say so when Part 1 ships.
   - **`identity = "contents"` keeps pack sets apart in isolated savestates.**
     An isolated package's slots are named by the plan's
     `savestate_fingerprint` (psxrecomp `0ef82339`, §8): the fingerprint,
     with a resource that has no verified identity entered by its declared id
     rather than its path. The packs folder enters by its content hash, so a
     state made under one pack set is never offered under another.
     - Before that commit an isolated plan refused to start with any
       path-only resource in it, and `dw.core` is always on and isolated:
       ticking Bezel Artwork and picking an image stopped the game from
       launching (final review C1, reproduced at Part 1's tip and not at its
       base). Now such a resource neither blocks the session nor renames a
       slot when the game folder moves. Bezel Artwork is also `host_only`
       now (psxrecomp `2e265c69`), so it leaves the fingerprint entirely.
   - **Alternative.** Because the loader checks `shard_demand` anyway, a
     smaller scratch would fit 0x20000. It would turn away ordinary large
     models, so this design keeps the full bound.
   - **Cost.** The whole block is serialized into every savestate. Rewind
     journals it by 4 KB page.
   - **Once per process.** Mod memory is a bump allocator that lives for the
     process. A second activation in the same process, as in a lobby
     rematch, would allocate again and land past 0x9F000000. Netplay is off
     in this build. If it is ever on, `dw.content` must allocate once and
     reuse the block.

#### The schema and `content_check` (Task 2)

- **One table.** `content/content_schema.cpp` defines every content type's fields once (`content_types()`), each with
  its decomp source. The validator (`content_check_file`, run by `content_load`) and the JSON Schema (`content_json_schema`) both read it.
  The modder-facing field list is `docs/CONTENT.md`.
- **Shared sources.** `content_check` is `content_schema.cpp` plus `content/content_check.cpp`, which holds only
  `main`. The `dw.content` plugin compiles `content_schema.cpp` (and the later `content/*.cpp`), never
  `content_check.cpp`. toml11 is the runtime's header-only copy (`psxrecomp/recompiler/lib/toml11`). `check_file` reads
  the file (opened on `fs::u8path`) into a buffer in memory, and toml11 parses that buffer through an
  `std::istringstream`. Every parse and lookup sits in a `try`, and nothing prints.
- **toml11 never sees a hostile shape.** A `try` cannot catch a stack overflow, and toml11 parses and destroys values
  recursively with no limit (500 nested `[` crashed with 0xC00000FD). Its parse time also grows with the square of
  the size of one top-level value. One 131k-entry list took 4.6 s, and one value of 128-170 nested lists of 255
  entries took 11-28 s; the same entries as separate top-level keys take 0.09 s.
  - So `check_file` caps the file at `CONTENT_TOML_MAX_BYTES` (256 KiB) before reading, then `toml_shape_problem`
    scans the bytes, skipping strings and comments.
  - Every limit allows its number and refuses one more:
    - **levels**, at most `CONTENT_TOML_DEPTH` 32. Each `[` and `{` counts 1 plus the extra parts of the dotted key
      that opens it, and the current header adds its parts (a `[[header]]` one more).
    - **parts**: at most 32 in one dotted key, and 32 in one table header. A 32-part `[[header]]` is still refused, as
      33 levels.
    - **entries** in one list or inline table (an inline table's entries are its keys): at most `CONTENT_TOML_ITEMS`
      256.
    - **entries at every depth inside one top-level value**: at most `CONTENT_TOML_VALUE_ITEMS` 512.
    - **values in the file**, those plus top-level keys and headers: at most `CONTENT_TOML_FILE_ITEMS` 4096.
  - toml11 then parses the in-memory text.
  - **Measured on build-debug (RelWithDebInfo).** The slowest file found inside the caps takes about 1.0 s
    (1.05-1.08 s, three runs): one 262,082 B top-level value, `x = [[`, then 130,525 comment lines `#`, then 256
    entries `1`, `]`, 255 more entries `1`, `]` (the Task 2 re-review's shape). Next is 0.45 s: one 248 KB value of
    170 inline tables `{a="<1450 bytes>",b=1}`. Then 0.2-0.4 s: one value of 250 tables holding 1 KB strings, of
    502 strings of 490 bytes, or of 255 strings of 1 KB at 30 levels. Shapes of many small values stay under 0.1 s.
    `test_near_caps_worst_measured` keeps the comment-block file under 3 s, and `test_near_caps_inline_tables` the
    other under 1 s.
  - **Only dots in key position count** as key parts and levels: at a line's start up to `=`, and after `{` or `,`
    inside an inline table up to `=`. A dotted key's count lasts until the bracket it opens. Dots in values (`1.5`,
    dates) never count.
- **Untrusted strings.** No `std::regex` touches pack text: libc++'s matcher recurses per character, so a crafted
  long string could overflow the stack at launch. Formats are checked by hand-written character-class functions
  (`is_pack_id`, `is_key`, `is_semver`, `is_version_range`), after a length cap: `CONTENT_KEY_MAX` 128,
  `CONTENT_ASSET_PATH_MAX` 260, `CONTENT_NAME_MAX` 48, and every `Str` field's own cap. Messages clip echoed values.
  `id` and `content_system` are read for the cross-pack checks only through `content_checked_str`, which returns a value
  only if its field's cap and format check pass. Version parts are parsed by hand: at most 9 digits, or 4 for
  `content_system`, so they never overflow.
  The regex strings in the table are only emitted as JSON Schema `pattern`s.
- **The walk is the fingerprint's walk.** `content_load` lists files with the same
  `recursive_directory_iterator` + `is_regular_file` loop as `folder_content_sha256`. Pack folders, content folders
  and asset-file existence all come from that one list. So file symlinks count, directory symlinks are skipped, and
  the checked set is the hashed set. Changing either loop means changing both (CONTENT.md has the OS-clutter
  proposal).
- **Test types.** `content_check_test` is the same sources built with `CONTENT_TEST_TYPES`, which adds `test_widget`.
  `tools/test_content_check.py` runs both executables against `tests/content/` (packs folders, keys only). The test
  also requires that `content_check new` writes byte for byte what `tests/content/good/` holds, and the same text as
  CONTENT.md's example. `tests/content/**` is `-text` in `.gitattributes`.

#### The loader, registry, stock keys and text (Task 3)

- **Sources.** `content/content_registry.cpp` (the loader and registry), `content_stock.cpp` (the stock naming rule)
  and `content_text.cpp` (the font check), beside `content_schema.cpp`. `content_check check` is `content_load` plus
  printing, so the tool and the game run one loader. The plugin compiles the same four files (Task 5);
  `content_disc.cpp` (a disc image, and the committed name list) is the host's only.
- **One parse path.** The loader reads every file through `content_check_file` (Task 2's caps, scan and toml11 parse);
  nothing else calls `toml::parse`. Every value is checked before anything reads it, but an override is checked
  field by field only: the merged row is not. `[override."stock:digimon/agumon"] moves = <16 ids>` loads although
  Agumon keeps its finisher (17 entries for 16 bytes), and so do `finisher` on a 16-move Digimon and `stats.hp` on one
  with no `[stats]`. The loader cannot see stock rows, so `dw.content` checks the merged row when it writes it (Task 5).
- **The walk** is Task 2's loop, now in `content_load`; it also records each file's size, so the budgets cost no
  parse. Packs are the direct children of the folder. Bundled packs from packages: Task 1 provides none, so there are
  none. Names go through `path_u8`, which never throws: `generic_u8string()` throws on Windows for a name with a lone
  UTF-16 surrogate (NTFS allows one), and that used to drop every pack. Such a unit is written `\uXXXX` and refuses
  only its pack, naming the file. The fingerprint (`path_u8_lossless`, psxrecomp `b5350fe5`, §8) names it the same
  way, so the two walks stay equal. Each pack's stages also run in their own `try`. A file the walk cannot open, or a
  folder it cannot list (another program holding it with no sharing), refuses only its pack, the report naming it;
  the fingerprint hashes it as `<path>\0unreadable\n` (psxrecomp `bf568d9b`, §8) and `folder_sha256` the same, so the
  launch goes on (`verify_content.py unreadable_pack`).
- **The pack budget**, checked from the listing before a pack's files are read: at most `CONTENT_PACK_MAX_FOLDERS` 256
  content folders, and `CONTENT_PACK_MAX_TOML` 512 KiB over `pack.toml` plus every content file. A file over the
  256 KiB file cap is refused unread and does not count. At the worst measured rate (about 1 s per 256 KiB) one pack
  costs at most about 2 s; real Digimon files are about 1.8 KB, so 256 fit.
- **The launch budget**: at most `CONTENT_LAUNCH_MAX_PACKS` 64 packs load, and at most `CONTENT_LAUNCH_MAX_TOML`
  4 MiB of TOML is parsed in all. `pack.toml` files count as they are read, in folder order (the order is not known
  yet); content counts in load order, where a pack past either limit is refused with one line. Measured on
  build-debug, 8 packs of two worst-shape content files each (4,193,824 B) took 15.7-16.0 s: that is the worst launch.
  Problem, conflict and loop lines name at most 8 packs, then "and N more", and `content_report_text` stops at its cap
  with a "... N more lines" marker.
- **Order of the stages**:
  1. in folder order: each pack's own budget and its `pack.toml`;
  2. duplicate ids;
  3. the load order, Kahn's algorithm with ties by id (an ordered ready set): `load_after` is dropped only when
     nothing else is ready, and a dependency loop refuses every pack it holds up;
  4. in load order: dependencies (they come first, so they are settled: a refused one refuses its dependents), the
     launch limits, then the pack's content folders;
  5. keys, by a worklist over a reverse index (key to the entries naming it): an unresolved key refuses its folder,
     and only that folder's referrers are looked at again. 16 packs of 256 Digimon in a chain against key order took
     59 s when every pass re-read every entry (21 s at -O2); it is now under 5 s (`test_key_chain_16x256`);
  6. overrides, in load order.

  Nothing recurses on pack-controlled depth.
- **The registry** (`ContentRegistry`) is the load order (id, version, folder) and the entries by key: each loaded
  entry's checked file as a toml11 value, plus its overrides by field with the pack that set each last. Stock content
  a pack overrides is an entry with pack `stock` and an empty table. Task 5 writes it into guest memory; it never
  changes after load.
- **The registry hash** is FNV-1a 64 over the load order and every entry (key, data, overrides), in `std::map` order:
  the same packs give the same hash on every machine, and no packs give `0xcbf29ce484222325`. It is not a security
  hash; the folder fingerprint (§3.6 decision 2) already covers the bytes.
- **Stock keys.** `content_stock_build` is the one naming rule (lowercase, other characters `_`, a taken or empty
  name `_<id>`), and every `StockCatalog` is filled through it:
  - the host, from a disc: `content_stock_from_disc` (`content/content_disc.cpp`) reads the 180 `DIGIMON_DATA` names
    and the 122 `MOVE_NAMES` from `SLUS_010.32` and the `.MMD` base names from the image's file list, the layout and
    addresses of `tools/extract_disc_file.py` and `tools/dw_tables.py`. `content_check --disc <bin>` names the image;
    the default is `../disc/Digimon World (USA).bin` from the executable's folder;
  - the host, with no disc: `content_stock_committed`, from `content/content_stock_names.inc` (the USA names, which
    the owner allowed in the repo on 2026-11-22; `tools/gen_stock_keys.py` writes it). The report says
    `stock keys using the committed USA name list (no disc)`. The plugin never links it;
  - the game (Task 5): the same lists from guest tables.

  `content_load` still takes a null catalog (stock keys unchecked, said in the report), though `content_check` no
  longer passes one.

  The two agree only if the guest tables still hold the stock names when read. The roster gives row 114 115's record (Machinedramon,
  `tools/gen_roster_mod.py:288`); read after that, 114 would be `machinedramon` and 115 `machinedramon_115`. So Task
  5 reads the names before any patch or fill touches them, or from the disc. Texture and voice keys reuse the Digimon
  names, since both are looked up by species id. `content_check stock-keys` prints CONTENT.md's appendix, and
  `test_appendix_is_generated` holds them equal; `test_disc_and_committed_list_agree` (needs the disc) checks the C++
  disc reader and the generator against the committed list.
- **Text.** `FieldKind::Text` is a string the game draws: `content_text_to_game` must encode it within the field's
  cap. It writes the form stock names have: ASCII for the glyphs both text routines reach that way, and the Shift-JIS
  pair for `'`, `"` and the four button shapes (GAME.md §4.9). A name can therefore hold pair bytes, which no stock
  name does. The 14-byte copies (`registerBattleData`, `main_menu.c:5243`) copy `PartnerEntity.name`, the name the player
  typed (full-width pairs), which no evolution rewrites (Task 5, `verify_content.py overrides`), so a species name never
  reaches them.
- **Test types.** `test_widget` gains a `Text` label and a `friend` key, so `test_widget_keys_overrides_text` proves
  keys, overrides and the font check without Digimon.

#### The core relocation (Task 4)

- **Who owns it.** `tools/gen_content_core.py` writes `dw.core`'s manifest and `content/dw_content_layout.inc`; the
  Expanded Roster (`gen_roster_mod.py`) no longer relocates or allocates, and builds its rows against that layout. The
  shared MIPS helpers (`scan_image`, `retarget_hilo`, `check_pair`, the patch writers, `OVL_BASES`) are in
  `tools/mips_reloc.py`. `retarget_hilo` rounds `%hi` up when `%lo` ≥ 0x8000 and decodes the pair back, so arena offsets
  are no longer limited to 0x8000.
- **The layout** (one block at 0x9F000000, 0x231D0 of 0x28000 used, as `gen_content_core.py` prints it; offsets in
  the include):
  - below 0x8000, so `%hi` stays 0x9F00 (the roster's versus code needs it): EVO_REQ, RAISE, EVO_GAINS, ITEM_TAKE,
    VS_REMAP, the wide EVO_PATHS (16 B rows, Task 6), TRAIN_ANIM, TRN2_ANIM, STD_GLYPH, STD_ICONS, all at 255 rows, and
    the stock-format EVO_PATHS copy (11 B, rows 0-127) the wide paths and the native chart's detail box read (EVOCHART
    left the layout with the native chart, which reads the stock `EVO_CHART_BOXES`, which nothing writes);
  - from 0x8000, in one `%hi` window (0x9F01): DIGIMON_DATA, SKELETONS, MMD_NAMES, ORIGINAL_TYPES, VBALL_SOUND, at 255
    rows;
  - then slot bones (75 × 64 × 2), slot model names (75 × 16), the slot table (75 × 8), the registry hash (32 B), pack
    variables (4,096 B: 128 × 32 since Task 9) and the EVL shard scratch (75,264 B = 0x18800 × 6/8). Measured: stock worst type 115,
    8,514 B over 178 models; 1.5 worst type 222 (Gigimon), 14,094 B over 46 models;
  - then, appended so no earlier offset or manifest byte moved: `RAISED_SET` (2,049 B, "Raised flags" below),
    `SAVE_STAMP` (16 B), `CHART_STATE` (32 B, "The native chart"), `LEARNED_EXTRA` (2,048 B) and `MOVE_STATE` (16 B,
    both "The move pages").
- **The census** is asserted per table and image, every overlay read from the disc's file table (LBAs included):
  `DIGIMON_DATA` 304 (EXE 101, STD 63, BTL 42, VS 39, EVL 30, TRN 10, DOOA 8, MURD 5, TRN2 3, ENDI 2, FISH 1),
  SKELETONS 3, MMD_NAMES 4, ORIGINAL_TYPES 1, VBALL_SOUND 2, and the roster's counts (§4.1). Every patched lui is
  checked to feed only retargeted sites. Every site outside the excluded functions (below) is retargeted: 325
  main_exe and 477 disc_user patches today (`gen_content_core.py` prints both; 62 patch words dropped inside
  `EXCLUDE`, 31 sites).
- **Exclusions follow the replacements.** A function's retargets are excluded only in the commit that replaces it.
  `EXCLUDE` (decomp symbols; each must end in `jr ra`) is empty in Task 4, and the generator asserts THE INVARIANT
  against whatever it holds; `gen_roster_mod.py` checks its own patches the same way.
  - **Task 6** added the four choosers when it registered their replacements and dropped their 18 sites (EVO_REQ 15,
    EVO_PATHS 3; 36 patch words). Before that the choosers read the arena: path reads went to the stock-format copy
    (Ruling B), the rest to the 255-row tables. See "Native choosers (Task 6)" below.
  - **Task 8** added `getOriginalType` and dropped its one site (ORIGINAL_TYPES 1; 2 patch words): its override
    answers a bound slot value, and the stock body reads the stock table for every other (below, "Models, textures
    and voices"). It replaced no model, texture or voice reader: their unpatched callees that read are overridden
    instead, so the MMD_NAMES sites (4: `loadMMD` ×2, `loadMMDAsync`, `applyMMD`) and VBALL_SOUND sites (2:
    `loadDigimonSounds`, `readVBALLSection`) stay retargeted.
  - **The native chart and the move pages** added `renderEvoChartDetail` (EVO_PATHS 6, DIGIMON_DATA 2), `equipMove`
    (DIGIMON_DATA 3) and `renderDigimonMoveBox` (DIGIMON_DATA 1), and EVOCHART left the layout ("The native chart",
    "The move pages" below).
  - **THE INVARIANT still holds for replace hooks (Task 6 checked; Task 4 had wondered).** There are three
    replacement mechanisms, and the interpreter reaches only two of them:
    - `psx_mod_register_function_replace_plugin` (game.toml `mod_function_replace_funcs`): the call
      `psx_mod_function_replace` is emitted only into the static compiled body (`code_generator.cpp:3270-3279`).
      Nothing in `dirty_ram_interp.c` or the overlay ABI calls it, so a patched body, which runs interpreted or from a
      shard, never fires it. Task 4's review saw exactly that.
    - `psx_mod_set_function_replacement` (`mod_function_replacements.c`): what `dirty_ram_interp.c:3281-3293` (an
      interpreted entry) and :3697-3704 (a local transfer) call, as `psx_mod_try_function_replacement`, and what the
      compiled body of an entry-hooked function calls. It is a different table: nothing in the port registers into
      it. So the Task 4 note's "a replacement may run even on a patched function" was true of this table only.
    - `psx_mod_register_function_override` (`func_override.h`): consulted in `psx_dispatch_impl` before every game
      code backend, and by the interpreter's jal/jalr resolution before it enters compiled, overlay-native or
      interpreted code (`dirty_ram_interp.c:1801-1830, 2071-2093`). Call-keyed: a j/jr tail transfer into the address
      does not consult it. Package-gated. This is what Task 6 uses.

    So: a replace hook still needs an unpatched body, an override does not, and `gen_content_core.py` now asserts
    that no core patch lands in a function that is exit-hooked, replace-hooked or overridden (`check_hooked`).
- **Ceilings.** The four `slti 0xB4` ones go to 0xFF (`loadMMD` 0x800A1F98, `getEntityModelComponent` 0x800A258C,
  `loadMMDAsync` 0x800A2840, `applyMMD` 0x800A2A70). That is harmless for stock content: every stock type is below
  0xB4, and every caller in the decomp passes an entity's or a partner's type, so only an id of 180 or more, which no
  stock content has, takes the other branch [decomp].
- **`getOriginalType`'s `slti 0xB1` is held at stock.** Stock returns -1 for 177-179, whose rows hold 66, 5 and 12,
  and no row value gives -1 back (GAME.md §6, "Trap: EFE lists"). Raising it would change stock. Slot species get
  their original type from Task 8's override instead; the ceiling word stays stock.
- **The roster's gate moved** to the versus select site 0x800F9124, whose first word only the roster rewrites
  (`lui at,0x9F00`). The old gate, an EVO_REQ lui at 0x800E2610, was a core retarget that read 0x9F00 whenever
  the core was on, roster or not; Task 6 excluded it with the rest of `getInTrainingEvolutionTarget`. `dw_roster_flags.c`, `dw_market.c` (now `content_services.cpp`) and the verify tools
  follow `ROSTER_DETECT_LUI_VADDR`. Since Task 9 (Ruling V) dw.core owns the versus select site's words, so the gate
  is `MMD_NAMES[114]` (0x8011D364, `ROSTER_DETECT_VADDR`/`ROSTER_DETECT_WORD`), the roster's 114 model pointer:
  `dw_roster.c` reads it, `dw_roster_flags.c` calls `dw_roster_active()`, `content_services.cpp` and the verify tools compare
  the word; `gen_roster_mod.py` asserts dw.core patches none of it.
- **Core patches in hooked functions.** Core patches fall in five functions a `game.toml` entry hook names:
  `loadMMD`, `loadMMDAsync` and `getEntityModelComponent` (the roster's 114→115 remap), `loadSavegame` (roster
  saves) and `tickConditions` (market). The interpreter fires entry hooks on a patched page too
  (`dirty_ram_interp.c:3281`), so these are listed, not excluded; Task 5's runs must confirm all five.
- **Not runnable alone** until Task 5 registered `dw.content`: the plan refused ("trusted plugin is unavailable").

#### The `dw.content` plugin (Task 5)

- **Sources.** `dw_content.cpp` plus `content/content_schema.cpp`, `content_registry.cpp`, `content_stock.cpp` and
  `content_text.cpp`, all in `CODEGEN_SETUP_SOURCES` (DEVELOPING.md's package list names them, and
  `verify_setup_package.py` now follows `.cpp` sources and a subfolder source's own includes).
- **Activation.** (Until Part 6 Phase B it did nothing while `dw15_live` was set, by `dw_dw15.c`; both are gone.) It allocates the block and refuses to run if it is not at 0x9F000000; reads the stock names from the
  mounted disc (`content_stock_from_iso` over `psx_mod_read_disc_sectors`: `SLUS_010.32` as the file is on the disc,
  so the roster's rewrite of row 114 is never seen, and every `.MMD` in the directories; the same code `content_check`
  runs on a `.bin`); loads the packs folder; and computes the hash a savestate must match:
  SHA-256 of `content_registry_hash` (8 bytes, little-endian) and the packs folder's content SHA-256 (the
  `identity = "contents"` walk, asset bytes included). Disc reads work at activation (`parity`: 180 Digimon, 122 moves,
  178 models; the in-game key set equals `content_check stock-keys`, 840 keys).
- **The fill** runs at `initializeHeap`'s entry, or at the first VBlank of a session resumed before it ran. It first
  checks `CONTENT_STOCK_PROBE`: a changed word at `initializeHeap` means another executable (inert for the session); at
  a VBlank it only means the executable is not loaded yet, and a later call decides (final review I2). Then:
  - zeroes the tables and, since Task 7, the slot table, bones and names (nothing is bound after a fill); pack
    variables and the shard scratch are left alone;
  - copies 180 rows from each executable table's stock address in guest RAM, after the manifests' patches (what
    carries the roster's own edits of stock rows), so rows past a short table's end hold the bytes the stock game
    reads there; the stock-format path copy takes its 128 rows the same way;
  - copies the four overlay tables (TRN, TRN2, STD x2) from their files on the disc, since their overlays are not
    resident (the layout include names file and base; the roster's baked copies are gone);
  - calls `dw_roster_write_rows()` (`dw_roster.c`): with the roster's patches applied it clears every row past each
    table's stock length, 0xFF-fills the paths past row 61 and writes its rows, as its own arena always held them;
  - builds the wide paths from the stock-format copy (Task 6, "Native choosers" below);
  - applies the overrides of stock Digimon (below), then stores the hash.
- **Overrides** (stock Digimon; a pack's own Digimon get rows with slots, Task 7): name (encoded by
  `content_text_to_game`), radius, height, type, level, special, drop item and chance, moves and finisher (the
  `DIGIMON_DATA` row), weight and `raise.*` (`RaiseData`, `item_take_distance` at `[id - 1]`), `gains.*` and
  `training_anims.*`. The merged move list is checked first: the row's moves, its finisher (the last entry when it
  is 0x3A-0x70), and what the override sets must fit the 16 bytes, or the whole override of that Digimon is refused
  and reported. Evolution fields: `requirements` go into the stock `EVO_REQ` row, `from` and `into` become the
  chooser's registry candidates (Task 7, "Rotating slots" below). Fields a later task writes (stats, lifespan, egg,
  starter: part 4), and a stock Digimon's model, texture and voice, which keep the stock path (Task 8),
  are listed as "not applied yet", never taken silently. `overrides`: Agumon's radius
  and a name ending in a pair applied, Greymon's 16 moves with his finisher refused.
- **Savestates.** `dw.core` is `save_compatibility = "isolated"` (Task 5 fix round 1, Ruling K; Task 4 had
  "shared"). The slot namespace follows the plan fingerprint, which holds the packs folder's content hash, so a slot
  saved with another pack set is not offered: its file name carries the other plan's hash, and a load of it is
  refused before anything is restored (`verify_content.py overrides`: slot 9 saved with the test pack is refused in a
  session without it and loads again once the same pack is back). Every player's slot paths moved once with this
  (accepted, Ruling D). The savestate callback stays as the backstop for what filename isolation does not cover
  (hand-copied files, explicit blob loads): a restored block whose stored hash is not this session's is refilled
  with this session's rows, reported on the plan log and counted (`content.savestate_other_packs`). A state from
  before the executable loaded (rewind keeps them from every boot) brings the unfilled block: the callback marks it
  unfilled and the fill runs again when the re-booted game reaches `initializeHeap` (not at a VBlank, so never over
  a half-loaded executable); `verify_content.py boot_state` (`content.hook.heap` counts the hook). Before the final
  review's I2 such a restore made the plugin inert for the session, and the game booted on the zeroed block. An
  exception after the block is allocated now plays on with no packs (an empty registry, the stock fill) instead of
  leaving it unfilled, and an activation resets the stock catalog and hash first. That fallback first sets what cannot
  throw (no slots, no saves, the no-packs hash, `g_active` on) and guards the rest: a second failure leaves
  dw.content inert (no packs, slots or saves; `fill` and the sweep skip an unbuilt slot table) with an ERROR, and the
  stock fill still runs (`verify_content.py activation_fail`, through the `DW_CONTENT_FAULT` test seam). Every
  savestate load also resets the saves' refusal state and pending save (`content_saves_savestate`;
  `refusal_state`).
- **The radius cheat** writes the old copy's `DIGIMON_DATA[0].radius` (0x8012CECC, now read by nothing); its gate
  moved to the probe, and every VBlank the plugin carries a change of that word into the live row.
- **Debug command** `content`: `report [from]` (activation and fill text, paged by byte offset: replies stop at 1 KiB),
  `keys [from]` (count and FNV-1a of the stock key set, or the list), `get <key>`.
- **Readers of the old table** decode the live base: `content_services.cpp` (`dw_market.c` until Part 8 Phase B) accepts the arena's level base as stock,
  `dw_roster_saves.c` decodes tickConditions' lui/addiu for the stock edition, `dw_evolution.c` gates on the probe,
  `dwgame.Game.digimon_base()` and `field_drive.Field.species` decode the same site. `dw_smooth60.c` already decoded
  `startAnimation`'s pair, a core retarget, and is unchanged; `dw_evoguide.c`'s 1.5 message still reads 0x800ED2A0,
  which is unpatched whenever 1.5 runs.
- **Hooks on patched bodies** (`verify_content.py hooks`, roster and market on). Each of the five hooks counts its
  calls by the backend running the function (`dw_hook_count.h`, `psx_exec_phase()`): with native shards off all five
  fired from the interpreter (`loadMMD` 1, `loadMMDAsync` 1, `getEntityModelComponent` 630, `tickConditions` 156,
  `loadSavegame` 1 on CONTINUE), and once the rebuilt shards ran all five fired from them, none interpreted, `.static`
  never. The interpreter's per-PC table misses functions entered by a local transfer (getEntityModelComponent never
  appears in it), which is why the hooks count by phase instead.
- **Frame time** (`verify_content.py perf`: turbo, headless OpenGL, wall ms over guest frames from `frame_wall_ring`,
  20 s samples, roster off; the baseline is the same binary with a stale `enabled = false` for the core, which is the
  pre-Task-4 game: no core patch, no plugin). Field / battle: core off 6.09 / 8.14 and 6.92 / 8.69 ms (two runs);
  core on with every shard off (a cold cache's proxy) 7.05 / 8.42 ms at 7,190 / 28,052 interpreted instructions a
  frame; core on once rebuilt 5.75 / 7.99 ms at 1 / 11. The steady state is not worse; the run-to-run spread
  (0.8 ms) is larger than any difference.
- **A shard that cannot link.** The background compiler's batch for region 0x800D5000 fails every time: it holds
  `renderMap` (0x800D57EC), which `game.toml` gives an exit hook, and `psx_mod_function_exit` is not in the overlay
  ABI (`overlay_api.h` forwards `mod_function_entry` only), so ld.lld reports an undefined symbol. The core's patches
  in `entityCheckEntityCollision` and `entityIsOffScreen` are why that page needs a shard now. Which shard ends up
  running them was not traced; the rebuilt samples interpret 1 (field) and 11 (battle) instructions a frame, so it
  costs nothing measurable there, but
  two framework facts follow: a shard containing an exit-hooked function cannot link, and the interpreter never calls
  exit hooks at all, so a patch inside an exit-hooked function would silence that hook. No core or roster patch is
  inside one today (checked over every manifest).

#### Native choosers (Task 6)

- **What.** `dw_evolution.c` replaces `getFreshEvolutionTarget` (0x800E2544), `getInTrainingEvolutionTarget`
  (0x800E2598), `getRookieEvolutionTarget` (0x800E2BB4) and `getChampionEvolutionTarget` (0x800E2F08). The stock
  bodies hold every evolution id in an int8 (the path slots, `calculateRequirementScore`'s `target` and `currentBest`),
  so no id past 127 could be chosen. The replacements read the wide paths and the 255-row arena tables and keep ids
  in ints. Their rules and quirks are the stock ones (the file's header lists them; GAME.md §12.2 and the
  `calculateRequirementScore` notes have the game side).
- **How they run: function overrides, not replace hooks.** Each is a `psx_mod_register_function_override` under
  `dw.content` ("dw.content:fresh" and so on), armed whenever the plan selects `dw.core`. The dispatcher and the
  interpreter's jal resolution consult it before any backend runs the body (Task 4 bullet above, "THE INVARIANT still
  holds for replace hooks"); `tickConditions`, the only caller, calls each by jal. Each override declines, so the
  stock body runs, unless `dw_content_ready()` (the plugin filled the arena this session: never under 1.5) and the
  debug switch `dw_evo_native_off` is clear. A residency guard on the body's first four stock words declines it over
  any other code there too (1.5's `getFreshEvolutionTarget` opens with a jump to its own chooser).
  - **Credit.** The override tier charges a fixed guest-cycle cost per handled call: the stock body's median over
    chooser_parity's roster-off states (Fresh 18, In-Training 3,583, Rookie 5,764, Champion 2,098). The stock cost
    ranges from 1,003 to 9,286 cycles a call roster off, and with the roster In-Training runs 7,182-8,759 and
    Champion up to 10,007, so a decision can be off by up to about 8,000 cycles (0.24 ms), once per decision.
  - **`game.toml`'s replace entry for 0x800E2544 is left listed with no plugin behind it,** so `generated/` needs no
    regenerate. `dw.vanilla.evolution` (the old Fresh-only replacement, off by default) stays loadable and does
    nothing; its 1.5 edition `dw15-native-evolution` was unchanged (retired in Part 6 Phase B).
- **Exclusion.** `gen_content_core.py`'s `EXCLUDE` holds the four, so their 18 sites (EVO_REQ 15, EVO_PATHS 3) are
  not retargeted: 36 patch words fewer (352 main_exe then). The census per table is unchanged. The other 6
  `EVO_PATHS` sites (the stock chart's detail box) stayed retargeted to the stock-format copy until the native chart
  excluded `renderEvoChartDetail`, and `calculateRequirementScore`'s
  retargets (8 patch words: its EVO_REQ, EVO_GAINS and DIGIMON_DATA sites) stay although nothing calls it any more. The roster has no patch in the four (its generator
  asserts it against the same ranges).
  - **Generator asserts.** `check_exclusion` is the dry run: it censuses and retargets with nothing excluded, and
    requires that every excluded function that reads a table would have patches, that this build keeps none of
    them, and that nothing outside them is dropped (36 patch words for the four; 62 today, every `EXCLUDE` entry's,
    as `gen_content_core.py` prints). `check_hooked` requires that no core patch lands in a function `game.toml`
    exit-hooks or replace-hooks, or that a port source overrides (`psx_mod_register_function_override`, address
    literal or `#define`): 36 functions today (the generator's and `check_mod_collisions.py`'s count).
- **The wide paths** (Ruling B). `dw_content.cpp`'s `fill_wide_paths`, after the roster's rows: row t of the 16-byte
  table is the stock-format copy's row t-1 (types 1-128), its non-negative `from` and `to` ids in order and 0xFF after
  them; type 0 and types 129-254 have no path. Stock skips a -1 slot anywhere in a list, so dropping the holes keeps
  every answer. The stock-format copy itself is unchanged (the chart still reads it), and chooser_parity checks the
  two agree after the fill. A bound slot's row is written by its binding (Task 7); a pack's other evolution edges stay
  in the registry and reach the chooser as candidates.
- **The model.** `dw_evo_choose()` is the one chooser: the replacements call it with `$a0` and `$v0`, the Evolution
  Guide (`dw_evo_model`) with the partner's type and level. The guide shows the wide row's targets and, since Task 7, the registry's (up to
  40 in all). It no longer decodes
  table bases from the chooser code: the arena is the only place the tables live, and a data patch of a stock row
  (Evolution Unbound, the roster's wiring) reaches it through the fill. With the arena not filled (1.5) the guide
  reports nothing, as before.
- **chooser_parity** (`tools/verify_content.py`). The harness is in `dw_content.cpp` (`content evo`): states are
  queued over the debug command, and `tickConditions`' next entry (a `dw.content` entry hook, which has a CPU) calls
  the chooser for each state through `psx_mod_call_guest_uncharged`, as the game's jal does. It calls it twice:
  once with `dw_evo_native_off` set, so the stock body runs, then with it clear. Each state sets the partner's six
  stats, care mistakes, weight, discipline, happiness, battles, evoTimer, learned moves and a raised pattern over
  every species, and the harness restores them afterwards. `$v0` enters as 0x7FFF8123, for Fresh's fall-through.
  - **The stock half is exact, roster on or off (Task 6 fix round 1).**
    - Once the four are excluded, their stock bodies read the stock addresses (`EVO_PATHS` 0x8012B66C, `EVO_REQ`
      0x8012ABEC). Those hold no roster row: rows 63+ and the roster's sources' paths live only in the arena.
    - So for the stock call only, the harness lays the rows that call reads over the stock addresses
      (`lay_stock_rows`): the path row of the species (from the arena's stock-format copy) and the `EVO_REQ` row of
      each target in it. It restores the bytes after the call. This is data only, inside the synchronous batch.
    - The stock body then reads exactly what the shipped build's retargeted body read, so the switch alone gives the
      reference, with nothing recorded and nothing in `build-debug/`.
    - Rows past a stock table's end overwrite what follows it in the executable. From row 96 up, `EVO_REQ` reaches the
      stock path table, so a state whose target row overlaps its own path row would not be exact. The harness flags
      such a state; none occurs in either matrix.
    - What each half covers: the stock half, every state whose ids the int8 stock code can index (all matrix states:
      ids below 128); the native half, those plus the id-200 row, which no stock-format row can name.
    - The first form of this test compared with answers recorded on the build before the exclusion
      (`--record`, now removed). The new stock half reproduces those recordings exactly: 2,295 and 4,440 states, 0
      differ (fix round 1).
  - **Matrix.** 2,295 states over the 46 stock species of levels 1-4 (types 1-62, the rows the stock path table
    has), and 4,440 over 91 with the roster (its 63-114 too). Each candidate's thresholds come from its own EVO_REQ
    row: each stat below, at and above its need (HP and MP compare /10), the highest stat for Rookie targets, care and
    weight at and past the +-5 range, each bonus at its threshold, the technique count. Then stats at 0, at the cap and
    negative, raised flags all clear, all set and mixed, and evoTimer at each decision hour (Numemon's 95/96 among
    them). A floor of 45 states per species. Extra checks: Fresh on 7 species that are no stock Fresh, where the
    stock body falls through to -32477 (the caller's `$v0` as an int16) and the replacement picks the first `to[]` of
    the wide row or -1 (1.5's rule, below; both zero evoTimer); a wide row naming 200 is chosen (no 127 limit); and a
    qualifier with no stat requirement. No scored stock row is like that (only the In-Training rows 2, 16, 30, 44,
    which Fresh never scores), so one is written into the arena's `EVO_REQ` row of Agumon's first Rookie target (5),
    and native is compared with the stock body over 60 states. With the count zero the
    carried total is always 0 (a win resets both), so LO = +1 never arises.
  - **The game's own call, each chooser.** After the matrix, the stock tables only the excluded bodies read
    (`EVO_PATHS` 0x8012B66C, `EVO_REQ` 0x8012ABEC) are filled with 0xFF, so a stock In-Training, Rookie or Champion
    body would answer -1; the harness shows it does (its stock half with the rows not laid) and the replacement does
    not. Then the partner is made a Fresh,
    an In-Training, a Rookie and a Champion in turn (forced evolutions), given a matrix state whose answer four raised
    patterns do not change, with the card's own raised flags put back before each decision (each evolution raises
    its target), and the game's natural decision at the hour must pick the stock body's answer: with `tickConditions`
    interpreted, then from its rebuilt shard. `content.chooser.handled.<chooser>` (counted only when the override
    returns 1, so the guest resumed at `$ra` and the body never ran) must move by one each time.
  - **Results.** Every state equal, roster off and on; the stock body never handled a native call nor the replacement
    a stock one. The override's own phase counter reads `.interp` for an interpreted caller and `.other` for a shard
    caller (the shard's jal leaves through the dispatcher); the entry hook names the caller's backend.

#### Rotating slots (Task 7)

- **What.** The byte values stock and the active roster leave unused are slots, each bound to a registry entry (a
  pack Digimon) while the game needs it. `content/content_slots.{h,cpp}` is the allocator over a `SlotTable`
  descriptor: where the slot rows live, which values it has, a fill function (what to write when a value is bound) and
  a scan function (where the game keeps the references). Items and map rows (parts 7-8) get their own descriptor,
  not new allocator code. `dw_content.cpp` registers the Digimon table.
- **State in guest memory.** A slot row is 8 B in the arena's slot table (75 rows, values 180-254): u32 `entry_index`
  (1-based into the pack Digimon in key order; 0 free), u16 `refs`, u8 flags (0x80 reserved), u8 0. The rows a
  binding writes are in the arena too, so savestates, rewind and netplay carry every binding. Host side there is only
  what the immutable registry gives: the entry list and the evolution edges (below), rebuilt at activation. No layout
  change: the slot table, bones (75 × 128 B) and model names (75 × 16 B) were already in Task 4's layout.
- **Which values.** At the fill, after the roster's rows and the overrides, every value from 180 up with a nonzero
  `DIGIMON_DATA` row is marked reserved and never bound; the report says `slots: 75 free Digimon values (180-254)`,
  and names any reserved value as an ERROR (none today: the roster writes up to 114). The fill clears the slot table,
  so a boot, or a block refilled from another pack set, starts with nothing bound.
- **A binding** (`content_slot_bind`, `fill_slot`) clears and writes every row of the value:
  - `DIGIMON_DATA`: name, bone count, radius, height, type, level, special, drop item and chance, moves and finisher
    (through the overrides' `plan_entry`, so the merged-move check is the same);
  - skeleton and MMD name: for a `stock:model/<name>` key, the lowest stock id whose `MMD_NAMES` string is that name
    lends its bone list and name, copied into the slot's own bones and name rows; `SKELETONS[v]` and `MMD_NAMES[v]`
    point at them, and the bone count is the lender's (`ORIGINAL_TYPES`: Task 8 below);
  - `VBALL_SOUND` from a `stock:voice/` key's Digimon;
  - `RAISE` and weight, `EVO_GAINS` (target = v), `EVO_REQ`, the wide path row (its stock `from` and `into` ids, up to
    8 each), `ITEM_TAKE_DISTANCE` at [v - 1] (default 10), `TRAIN_ANIM` and `TRN2_ANIM`.
  - Not written: a chart row (the chart places a pack Digimon by key, "The chart layout" below). Task 8 moved the model, voice and display rows into
    `content_assets_fill` and serves the model and texture files ("Models, textures and voices" below).
  - A second bind of a bound entry returns its value. The plan log says `bound <key> to <v>`.
- **The reference rule.** `refs(v)` is the number of places in guest memory naming v, and it is *recounted*, never
  kept by paired +1/-1 events: one hook instead of ten, and nothing to drift over a missed unload, a savestate or
  rewind. The places (`scan_refs`):
  - the partner's species, `PARTNER_ENTITY.type` (0x801557A8);
  - each map record of the current map, `MAP_DIGIMON_TABLE[0..7].typeId` (0x8013CB50, 0xC4 B, -1 none);
  - each entity on the map or in battle, `ENTITY_TABLE[2..9]->type`: the battle participants are these and the
    partner;
  - each script-loaded model, `LOADED_DIGIMON_MODELS[0..7]` (0x801BE7EC; `LOAD_DIGIMON`). `SET_DIGIMON` succeeds only
    on a map record of the same type (`scriptSetDigimon`), so a map record covers it;
  - the pending evolution target, `EVOLUTION_TARGET` (0x80134E50);
  - the pstats that keep a species byte: 4 (the tournament entry, `script_interp.c:1811`) and 5 (Sukamon's backup,
    which the cure evolves back into: `partner_impl.c:2130`, `partner.c:1153`), and 103 and 200, the only pstats the
    stock scripts' `STORE_DIGIMON_TYPE` writes (every DG and MAPHEAD section decoded with `dis_script`: 103 45 times,
    200 three times, 5 once), read back by `07` text. Pstats sit at `*0x80134FB8 + 345`. 103 and 200 are script
    scratch too, so they hold a binding but are not checked (below); a stale value there or in 4 and 5 can hold a
    slot until it is overwritten, never free one early.
- **The sweep** recounts and frees every bound value with no reference. It runs at every map load, after the new
  map's records are placed and before its collision: `loadMap` calls `loadMapCollisionData` (0x800C0A90) right after
  `loadMapEntities` (`src/main/map.c:4072-4081`), and `dw.content:map_loaded` is a function override on it that always
  declines, so the stock body runs. An override is consulted by the dispatcher before every backend and by the
  interpreter's jal resolution (Task 6 above). `loadMap` has no core patch. Its compiled body's jal is a CPS return
  into the dispatcher (`generated/`: `cpu->pc = 0x800C0A90u; return;`), so that caller reaches the override too.
  Measured (`slots_free`): two map loads with native overlay code off and two with it on all counted
  `content.hook.mapload.other`, the main dispatch loop's phase; an interpreted caller counts `.interp` (Task 6), so
  `loadMap` ran from its compiled body both times. So the old map's records are no longer counted and the new map's are, and a binding whose last reference
  ended mid-map stays until the next map load: a model in flight is never invalidated. A freed value's rows stay
  as they were until it is bound again. No `game.toml` entry is needed (no regenerate), and `check_hooked` now lists
  it among the overridden functions (14).
  - The map's `MAPHEAD` section runs `LOAD_DIGIMON` and `SET_DIGIMON` after `loadMap` returns (GAME.md §3.2), so a
    model a script loads on arrival is not yet counted at that map's sweep. Nothing in Part 1 can make a script name
    a slot; part 8's map scripts must bind by key when they run.
  - `content_slot_ref(v, delta)` adjusts `refs` for a reference the port itself makes between sweeps: the chooser's
    win (below) refs the pending target. The next sweep's recount replaces it.
  - **The assert.** A strict place (all but pstats 103 and 200) naming a value in the slot range that is not bound
    breaks the rule: the sweep logs it and counts `content.slot.unbound_ref`, every build (the check costs one
    compare). The slot tests require it 0.
- **Exhaustion** is a loud error: when no value is free the bind is refused (-1), the plan log says `ERROR: all 75
  Digimon slots are bound; <key> is not bound and nothing was overwritten`, and `content.slot.exhausted` counts it.
  The line, and the callers' skip lines, go through `slot_log_once`: once a launch each, though a shop list is filled
  at every opening (`verify_items buy`: reopened, said once) and a row at every bind; the counter and the refusal's
  reason (`why`) still come every time. Every skip line of those callers goes through it, whatever its cause, not
  only exhaustion: a shop list's `not listed` (an unbindable item, an unreadable field, the 128-row cap, a pack shop's
  "not a stock item"), a Digimon row's `drop_item ... not bound`, and the map rows' fill failures (exhausted, or the
  bind's own refusal).
  A bound value is never reused. The chooser then picks nothing (no evolution) rather than another target.
- **1.5.** Under dw15 the plugin is inert before it allocates, and the overrides are package-gated under `dw.core`,
  which gives way: no slot binds, no sweep runs.
- **The registry's evolution edges (Ruling M').** Pack evolution data stays in the registry, and the native chooser
  reads it:
  - at activation `build_slots` makes, for every source key, the candidate keys: each entry (pack Digimon or stock
    override) whose merged `evolution.from` names the source, and the source's own merged `evolution.into`, sorted by
    key, each once; more than 32 is reported in the activation text;
  - `dw_evo_choose` takes the species' wide row first, then `dw_content_evo_edges` (all four choosers, except a stock
    Fresh, whose pair always wins), skipping any species already a candidate (a repeat would add its stats to the Rookie
    and Champion mean twice). A stock target among them is scored from the arena's rows; a pack Digimon from the
    registry: level, name, and requirements encoded by `encode_req`, the same encoder that writes a slot's `EVO_REQ` row
    (HP and MP /10 except for a Rookie target, whose stats are flags; `previous_form` is a stock id, a bound value or
    -1);
  - a pack Digimon is raised for the raised rule when the per-save raised set holds its entry (`raised_of` asks
    `dw_key_raised(entry)`, "Raised flags" below), never through a trigger: the card's flags are by byte value, and
    a slot's value names another Digimon next session;
  - the game's own call (`replace`, `bind` = 1) binds a winning unbound pack Digimon on the spot, refs it as the
    pending target and returns the value; `tickConditions` stores it in `EVOLUTION_TARGET`. The Evolution Guide calls
    the same chooser with `bind` = 0: it shows the same candidates and pick, an unbound one as
    `DW_EVO_UNBOUND(entry)` (-1 - entry), and writes nothing;
  - a stock override's `evolution.requirements.*` is written into that Digimon's `EVO_REQ` row at the fill; its
    `from` and `into` add candidates, the stock paths stay;
  - `content_schema`'s caps for `evolution.from` and `into` are 32 (were the stock 5 and 6).
  - With no packs there are no edges and `dw_content_evo_edges` returns at once: `chooser_parity` is unchanged.
  - **A pack Fresh (Part 3 Phase A Task 8).** The Fresh chooser keeps the four stock pairs (1, 15, 29, 43). Any other
    species picks its first candidate (since Phase B Task 8 its own `evolution.into` in list order, then the wide row,
    then the other entries' `from` edges in key order: `dw_content_evo_edges`' `own_first`, so another pack whose key
    sorts first cannot redirect it; the guide reads the same list), as 1.5's own `getFreshEvolutionTarget` (its
    jump to `0x801F9940`) takes the first `to[]` entry; with none the pick is -1 and nothing evolves (the stock body
    would return the caller's stale `$v0`: on the unfixed build a pack Fresh's decision wrote 1, Botamon, into
    `EVOLUTION_TARGET`, `verify_dw15.py fresh` port 12800). An unbound pick is bound by the game's own call through the
    same block as the other three (bind, ref 1 for the pending target, -1 with no slot free); the guide's call binds
    nothing. `pick_defined` is therefore always 1. A stock Fresh fetches no edges, so the guide never lists a pack
    Digimon whose `from` names it (that evolution can never happen). Still one owner (`dw.content:fresh`), no patch in
    the body. Test: `tools/verify_dw15.py fresh` (a synthetic pack generated in a temp folder).
- **Debug command** `content slot` (counts), `content slot bind <Digimon or item key>...` (queued, made at the next VBlank on the
  emulation thread) and `content slot log [from]` (the results, paged).
- **Tests** (`tools/verify_content.py`, the test pack `packs/dw.test` copied into `<exe>/mods/packs` for the run):
  `slots_bind`, `slots_free`, `savestate_slots`, `exhaust` (a 76-Digimon pack generated in the run's folder) and
  `slots_evolve`; results in the Task 7 report.

#### Models, textures and voices (Task 8)

- **What.** `content/content_assets.{h,cpp}`: everything a bound slot species needs to be drawn and named, on the field
  and in battle. Nothing is copied at a bind; the game's own reads are answered when it makes them.
- **Where the reads are answered: the four callees that read, not the loaders.** `loadMMD`, `loadMMDAsync`,
  `applyMMD` and `getEntityModelComponent` carry the core's MMD_NAMES retargets and raised ceilings (Task 4), so an
  override or replace hook there would break THE INVARIANT (`check_hooked`). The reads they make go through four
  functions no patch touches, each overridden (`dw.content:read_file`, `file_size`, `read_sectors`, `read_async`):
  - `readFile` (0x800A3410) and `lookupFileSize` (0x800A32CC): `loadMMD`'s model and its size (NPC, Tamer, partner);
  - `readFileSectors` (0x800A361C): the texture, from `loadDigimonTexture` and `loadMMDAsync`;
  - `addFileReadRequestPath` (0x800E3938): `loadMMDAsync`'s model (the evolution scene and the egg); its size comes
    from `lookupFileSize`, and `applyMMD` copies it into the partner buffer, so `applyMMD` reads nothing itself (its
    NPC branch reads `.TMD`/`.MTN` files, but both callers pass 3).
  Each declines anything but a bound slot species' file, so stock reads take the stock path untouched, with one
  exception: `readFile` also wraps the MAP read of a stock screen an entrance names (call-original, then the entrance
  patch; `content/content_maps.h`, GAME.md 3.2). All four also serve a bound pack screen's `PK<row>.MAP` and `.TFS`
  from its folder (Part 8 Phase A Task 4; `addFileReadRequestPath` only without a callback); its rows are the arena's
  `MAP_SLOT_TABLE` (14 x 8 B, values 239-252), and a `getScript` filter (0x80106218, plugin `dw.content`) serves its
  script ids 241-251 (GAME.md 4.1). A bound row's `PK<row>` path never reaches the disc (it is not there and
  `loadMap` has no error path): if its folder file cannot be served the row is turned into stock MAYO03 for that load
  (its `MAP_ENTRIES` row copied from row 2, its load section cut after the music, `\MAP\MAP1\MAYO03.MAP`/`.TFS` read
  from the disc), with an ERROR line and `content.map.serve_failed`; a script that throws is served empty with
  `content.map.script_failed` (a `warp` or `reward` naming a pack key with no value then only skips that statement,
  with a WARN line and `content.map.script_skipped`), and a 21:9 edge read of a bound row that fails draws no edges
  (`content.map.sliver_tfs_failed`):
  - a model path `CHDAT\MMD<v/30>\<name>.MMD` is a slot's only when its folder digit is 6-8 (types 180-254; stock gives
    0-5) and `<name>` is the name row of a bound value in that range;
  - a texture read is a slot's only when the file is `ALLTIM.TIM`, 9 sectors at a multiple of 9 whose quotient is a
    bound value.
  All four are entered by `jal` only (every image scanned: no `j` to any of them), so the call-keyed override sees
  every call. A static caller's `jal` is a CPS return into the dispatcher (`generated/`), like `loadMap`'s (Task 7).
- **The bytes.** A `stock:model/<name>` key: the lender's MMD from the disc (`psx_mod_read_disc_file`, its own ISO path
  `\CHDAT\MMD<lender/30>\<NAME>.MMD`). A `stock:texture/<name>` key: that Digimon's ALLTIM row, 9 sectors at
  `ALLTIM.TIM`'s extent (`psx_mod_disc_file_extent`, `psx_mod_read_disc_sectors`). A file: the pack's file, read once
  a session and kept (it is part of the plan fingerprint, so `lookupFileSize` and `readFile` always agree). The field is
  found by `content_fields`/`content_field` (content_registry.h), the one override-first lookup `fill_slot` uses too, and
  a file another pack set by override is read from that pack's folder (`content_asset_folder`).
- **A slot's read is never declined back to the stock body** (fix round 1). Once a path names MMD6-8 or `P<v>`, or
  ALLTIM at a slot's row, the stock body cannot succeed: `lookupFileSize` would hand `malloc3` an uninitialised size,
  `readFile` reads nothing, and the async request spins in `tickFileReadQueue` forever inside the evolution scene. So
  when a slot's own file cannot be served (missing, unreadable, over its limit) the stock Digimon it falls back to is
  served instead (the model key's lender, else the texture key's Digimon, else Agumon), with an ERROR line and
  `content.serve.failed`. Only when even that disc read fails is the call declined. The one other decline, an async
  request with a completion callback (no caller makes one for a model), is an ERROR line too.
- **Async completion.** Stock sets `*isRunning = 1` when it queues and 0 when `tickFileReadQueue` finishes the CD read
  (`file_queue.c:166-169`), after the completion callback if one was given. The override writes the bytes, clears
  `*isRunning` and queues nothing, so the scene's `while (hasFinishedLoading)` (`evl.c:535`) passes at once. A request
  with a callback is declined (`content.serve.async_callback`): no caller makes one for a model. Without the override
  the evolution into a slot never finished: the queue's `CdSearchFile` finds no `MMD6` folder and retries forever
  (GAME.md §11.2; `model_partner` before Task 8).
- **The rows a bind writes** (`content_assets_fill`, called by `fill_slot`):
  - `MMD_NAMES[v]` points at the slot's name row: the lender's name for a stock model (so the path's name is the
    lender's), `P<v>` for a pack file, which no disc file has;
  - for a stock model, the lowest stock id `d` using that file lends: its bone list (copied into the slot's bones;
    `SKELETONS[v]` points at them) and bone count; `STD_GLYPH[d]` (the battle-banner name, GAME.md §15.5),
    `STD_ICONS[d]` (the bracket's projectile icon, which follows no rule a pack field could give) and `VS_REMAP[d]`
    (the versus portrait cell: the roster's, or since Task 9's Ruling V the fill's stock rows, `d` itself); and `ORIGINAL_TYPES[v]` = what stock
    `getOriginalType(d)` returns (`d` itself when its row is negative, -1 above 0xB0). Task 7 had copied the raw
    row, -1 for Agumon, which would have made the tester's moves fail every EFE list. A lender of 112 or more has no
    stock banner or icon row with the roster off: the arena holds the overlay bytes past the 112-row tables, as stock
    reads them;
  - for a model file, no lender: an empty banner, icon 1, versus cell 66; its bones and original type come from
    `skeleton` and `effect_type` (Part 3, below), else bone count 0 with `SKELETONS[v]` pointing at the slot's zeroed
    bones row and original type -1. The loader and `content_check` warn about a model file missing either
    (`ContentReport::warnings`, printed as `warning: ...`, never refused, Ruling Q). `model_file` evolves the partner
    into one with neither: served, the scene finishes, the game runs on;
  - `VBALL_SOUND[v]` from a `stock:voice/` key, `v` itself for a `[voice]` table with a battle file (below), else 0.
    The partner (field) voice:
    `loadPartnerSounds` (0x800C64E0) and `loadVLALL` (0x800E9154) pick VLALL chunk `DIGIMON_VLALL_SOUND_ID[type]` for
    types 1-65, else 15 (GAME.md §11.1), so stock picks it per species. Two declining overrides
    (`dw.content:voice_field`, `voice_evolve`) put the voice key's Digimon in the type argument for a bound slot, and
    the stock body reads that Digimon's chunk (and the VBALL row the bind copied from it anyway). `model_partner`
    checks the chunk an evolution leaves in `GENERAL_BUFFER`: Agumon's for the tester, against an Agumon control.
  - **A voice of its own (Part 3 Phase C, `content/content_voice.{h,cpp}`).** Both banks are read into
    `GENERAL_BUFFER` and parsed from there, and `loadVLALL` queues the battle read before the field read, so a pack's
    bytes are written where the buffer is consumed, never where a read is queued (an instant serve at queue time would
    be overwritten by the earlier-queued CD read, and the battle request carries a callback only the queue runs):
    - the sync loaders (`loadPartnerSounds`, `loadDigimonSounds`: the field partner, Versus): `read_sectors` asks
      content_voice first. VBALL, 7 sectors at a sentinel offset `v * 7` (`VBALL_SOUND[v] = v`; stock chunks are 0-70,
      `VBALL.VHB` is 497 sectors [disc]) gets slot v's battle bytes; VLALL chunk 15 gets its field bytes while
      `VOICE_PENDING[3]` names it;
    - the async battle bank (`readVBALLSection`: an evolution, a fight's enemies, a cup opponent): `voice_queue`
      (`addFileReadRequestSection`, 0x800E3AF4) rewrites a sentinel offset to chunk 0, so the stock CD read of a real
      chunk runs with stock timing, and marks the bank it fills (`isRunning` = `&SOUND_BUFFERS[vab].isLoading`,
      0x8012BB74 + 8 vab + 6) in `VOICE_PENDING[vab]`; `voice_loaded` (`loadSoundFinishCallback`, 0x800E8C04, which
      the queue runs once the CD read is done and before `loadSoundCompleteCallback` parses) writes the bytes into
      `SOUND_BUFFERS[vab].buffer`;
    - the async field bank (`loadVLALL`: an evolution, a rebirth): `voice_evolve` sets `VOICE_PENDING[3]`, and
      `voice_upload` (`uploadSoundBuffer`, 0x800E8E4C, reached from `waitForSoundBufferLoading(3)`) writes them before
      the upload.
    `VOICE_PENDING` (arena, one byte per vab) is rewritten on every voice request, stock ones included (cleared), and
    cleared when served, so it never leaks into a stock load; it is guest RAM, so a savestate between the queued read
    and its callback still serves [not run: by reading the code]. Any VBALL offset past the file that names no
    servable slot never reaches the disc: it becomes chunk 0, with an ERROR line. A file that cannot be served at
    that moment (`content_voice_file_bytes`: read once a session, `content_voice_problem`) leaves what a slot with no
    voice gets, battle chunk 0 and field chunk 15, with an ERROR line and `content.serve.failed`. Counters:
    `content.serve.voice_battle`, `voice_field`, `voice_queue_rewrite`; `content.hook.voice_queue`, `voice_loaded`,
    `voice_upload` count every call. The three new hooks hold no core patch (`check_mod_collisions.py --all`; the
    core's two VBALL_SOUND retargets, 0x800C659C/A0 in `loadDigimonSounds` and 0x800E8FF8/FFC in `readVBALLSection`,
    lie in functions no hook owns; the sync serve relies on the first). All three
    fired on a stock evolution (queue 4, loaded 3, upload 1) and a stock fight (queue 2, loaded 3) [run 2026-11-30,
    port 17510].
    `tools/verify_voices.py voices` (toggle on, the converted pack; expectations read from both images, never from the
    converter) checks by state: a bank's sound memory from its start (`spu_ram`: vab 3 0x2A000, 4 0x31800, enemy i
    at vab i + 4, 0x34000 + 0x2800 (i - 1)) holds the first 4 KB of the chunk body, and `spu_events` shows a KEYON
    inside the bank. A stock Agumon control matched its own stock chunks first, so the comparison works. Then:
    - the 24 generated pairs equal 1.5's own chunks;
    - the evolution into Veemon (1.5 id 114, value 180) served one field and one battle chunk and one queue
      rewrite, and both banks held its bodies;
    - Save Anywhere, relaunch and Continue (the sync loader) served both again, and both banks held them;
    - evolving into Agumon gave its stock bodies back;
    - in a fight with ExVeemon (182, placed over Rockmon) and a stock Vermilimon, bank 5 held ExVeemon's battle
      body and bank 6 Vermilimon's stock chunk, and a KEYON started at 0x34000 [run 2026-11-30, ports 17610-17611,
      57 checks]. Two pack enemies in one fight each get their own bytes because the queue starts request N+1's CD
      read only once request N's callbacks are done (`src/main/file_queue.c:127`, `:169`) and each bank has its own
      pending byte [not run: by reading the code]; likewise a stock enemy in a later fight on a pack enemy's bank,
      whose request clears that byte.
    Versus is not run on its own: its loader, `loadDigimonSounds`, is the sync VBALL read the Continue check serves.
  - Not written: a chart row (the chart places it by key, "The chart layout" below).
- **`getOriginalType`** (0x800D9A3C) holds the one ORIGINAL_TYPES retarget, so it is in `EXCLUDE` (Ruling I) and its
  site is dropped; its override (`dw.content:original_type`, credit 12 cycles, the stock body's length) answers a
  bound slot value with `ORIGINAL_TYPES[v]` and declines every other value. The stock body then reads the stock table
  at 0x8012A84C, whose rows 0-179 are the arena's: the fill copies them from there after the manifests' patches (the
  roster's 114 = 115 included) and nothing writes those rows after. Its `slti 0xB1` stays stock, so 177-179 still get
  -1. Its callers (EXE `effect_common.c`, BTL, STD and VS effect code) all `jal` it.
- **Validation (Task 3's loader, so `content_check` too).** A `model` file must be 8 B to 100,352 B (0x18800, the
  partner buffer); a `texture` file must be one ALLTIM row: at most 18,432 B, a TIM with flag 8 (4-bit, CLUT), a CLUT
  of 16 colours by 1-16 rows and an image of 1-64 by 1-128 halfwords, inside the file. Those are the bounds of all 180
  stock rows (GAME.md §11.2). `test_content_check.py`: `test_model_fits_the_partner_buffer`,
  `test_texture_is_one_alltim_row` (generated TIMs, no game data).
- **The cup bracket's portrait.** `STD_renderBracketDigimon` (STD_REL 0x8005D550) takes sheet, cell and palette row
  (`STD_DIGIMON_SPRITE_CLUT`, 112 rows, not relocated) from `PARTICIPANT_TYPES[id]` (0x80135150), where the partner's
  own type goes (GAME.md §15.5): for 180 the stock read draws from texture page 0 and a palette byte past the table. A
  wrap (`dw.content:bracket`, `FO_CREDIT_SELF`) runs the original with the model lender in that byte and puts the slot
  value back, so the portrait is the lender's, like its banner and icon rows; the cup keeps the slot value. Guarded by
  the function's first four STD words (the roster's nine bracket words are further in, so it wraps the roster's code
  too). No core patch lies in 0x8005D550-0x8005D7A8 (checked against the manifest; `check_hooked` looks at main
  executable patches only). `verify_cups.py --tester`: the partner's quad is Agumon's.
- **The debug map record** (`content slot place <stock type> <key>`, `content slot place off`; the key must be bound).
  From the next map load on, the map records naming that stock species are rewritten to the key's value at the sweep
  (`content_assets_map_loaded`, before the recount, so the record holds the binding there), and the `MAPHEAD`
  script's `LOAD_DIGIMON` and `SET_DIGIMON` of that species get the value instead: two declining overrides,
  `dw.content:place_load` on `scriptLoadModel` (0x801069C0) and `place_set` on `scriptSetDigimon` (0x800B6118), that
  rewrite the type argument. Host state, set only by the command: a test tool, not a game feature.
- **`check_hooked`** now reads `content/*.cpp` and `content/*.h` too, and lists 24 functions (10 new overrides); no
  core patch lands in any. The manifest has 350 main_exe patches (was 352).
- **Tests** (`tools/verify_content.py`): `slot_rows_display` (the display rows against the lender's, from the disc),
  `model_partner` (an evolution into the tester: the async route; the partner buffer equals Agumon's as the game
  loads it, byte for byte; then once more with native overlay code off and once with it on), `model_enemy` (the debug
  map record on screen 106, a quiet screen whose `MAPHEAD` places one Digimon, native overlay code off and on; then
  the tester fights as the partner, its type written over Agumon's, whose model it borrows, in the battle room, 166,
  entered last because its wild Digimon pull the Tamer into a fight on arrival: `getOriginalType` answers 180 when it
  attacks. A placed enemy tester keeps the stock record's four moves, and getOriginalType never saw its value in a 90 s
  fight, so it does not test that call) and `texture` (the stock row in the partner's VRAM area after the
  evolution; a generated pack's `texture.tim`, the same row's bytes copied from the disc into the build folder, in a
  placed NPC's area). A resident row is matched by the share of its halfwords found in VRAM (at least 99%), not
  exactly: a model's animations copy texture blocks inside its own area as they play (`MoveImage`,
  `src/main/anim.c:324-333`). `model_file` (fix round 1): a generated pack's `model.mmd` (AGUM.MMD's bytes copied
  into the build folder) is warned about at load, gets the zeroed skeleton row, is served on an evolution into it,
  and the game runs on. Results and the backends measured are in the Task 8 report.

#### Saves and pack variables (Task 9)

- **What.** `content/content_saves.{h,cpp}`: the stand-ins a card holds, the content record beside it, the
  missing-pack refusal and the pack variables. `dw_content.cpp` only wires the hooks and the `content var` and
  `content save log` commands.
- **The places a card holds a species byte** (GAME.md §9.1, §9.5): `partnerType` (+1B8) with the equipped move slots
  (+27C, which index the species' own move list), pstat 4 (+3ED, a tournament entry) and pstat 5 (+3EE, Sukamon's
  backup), and each Battle Mode registration's `digimonId` (+500 + 0x40 × n + 0x1C) with its three move slots. Nothing
  else in `SavegamePayload` names one; the pending `EVOLUTION_TARGET` is not saved at all (`main_menu.c:88-138`,
  `writeSavegame` `:5071-5134`), so the record has no entry for it.
- **The save.** At `createSavegameChecksum`'s entry, filtered to the two save calls (ra 0x801114A4 sleep, 0x80112060
  save machine, Save Anywhere and the ending, GAME.md §9.2), every place holding a bound slot value gets a stock
  stand-in of the same level and the key is held. The stand-in is the stock partner (1-61, a real RAISE row, never
  Numemon, Sukamon, Nanimon or Devimon) of that level whose move list shares the most move ids with the slot species
  (lowest id on a tie): the roster's rules 3-4 (`gen_roster_mod.py save_stand_ins`), read from the arena rows at the
  save. The tester gets Agumon (3). Its move slots go through the roster's own translation
  (`dw_roster_saves_remap_moves`, exported from `dw_roster_saves.c`: kept by move id, else the fresh move, the
  stand-in's finisher if its own is not shared). The stand-ins stay in `SAVE_FILE` after the write: the partner and
  pstats are rewritten from the live game at every save, and a registration is meant to stay one (below).
- **The record** is `<card>.content.toml` beside the card file (`card1.mcd` -> `card1.content.toml`; the path is the
  bound card's, `memcard_debug_info`, so a `dw15`-style subfolder or card 2 follows). Its format is
  `content/content_record.{h,cpp}` (host code only, round-tripped offline by `content_check_test record`): TOML,
  `format = 2` to 9 (the lowest that holds what is written: 9 when an entry has `registration_moves`, else 8 when one
  has `moves_equipped`, else 7 when one has `flags`, else 6 when one has a `map` line, else 5 when one has `items`, else
  4 when one has `moves_learned`, else 3 when one has `raised`, else 2, so an older port still reads a card that needs
  nothing newer; 2-9 are read), one
  `[[save]]` table
  per entry: `slot` (the card file's slot digit, `MEMORY_CARD_SLOT`), `checksum`
  (the word the game stored at +4FC, read after the store), `payload` (an FNV-1a of the payload as written, over
  +000..+4E0 less the places a load puts back: +1B8..+1BB, +27C..+27F, +3ED, +3EE; the checksum is a byte sum, so it
  alone collides), `packs` ("id version", every loaded pack), `partner`, `pstat4`, `pstat5` (`{ key, stand_in,
  moves }`, moves the partner's four true slots), `registrations` ("index key stand-in slots-hex hash-hex", the hash
  an FNV-1a of the record's first 0x20 bytes as written), `vars` ("pack name value"), `raised` and `moves_learned`
  (one "<pack> <name>..." string per pack; "Raised flags" and "The move pages" below), `items` ("<bag slot> <key>
  <count>" lines, at most 128 a save; "Part 7 Phase A: items exist" below), `map` and `flags` (Part 8) and
  `moves_equipped` ("<slot 0-2> <pack> <name>", at most 3; "Part 9 Phase A: moves fight" below) and `registration_moves`
  ("<reg 0-39> <slot 0-2> <stamp> <pack> <name>", at most 120; "Part 9 Phase B: players learn" below). An entry matches a save only
  by slot, checksum and payload hash together. Read back through `content_parse_toml` with the record's own caps,
  `CONTENT_RECORD_MAX_BYTES` 57 MiB and `CONTENT_RECORD_FILE_ITEMS` 45,056 (the pack files' depth and list caps kept;
  Part 1's were 48 MiB and 24,576, raised to 52 MiB and 32,768 in Part 7 Phase A for the `items` lines and to 56 MiB and
  36,864 in Part 8 Phase C for the `flags` strings, whose worst card is below in "Part 8 Phase C", and with `moves_equipped` in "Part 9 Phase A"; 57 MiB and 45,056 in Part 9 Phase B for `registration_moves`, "Part 9 Phase B: players learn", worst card 58,729,447 B and 42,181 values). Before the flags:
  fifteen slots of four worst-case entries (`CONTENT_RECORD_PER_SLOT`: a slot keeps its three newest other entries,
  so up to three failed card writes in a row keep the card's save; a fourth loses the oldest; 64 packs with
  64-character ids, 128-character keys, 40 registrations, 128 variables, and every Digimon and move a launch can load
  raised and learned: a pack folder is one Digimon or one move, so the two lists share the registry's 64 × 256
  entries, and 128 `items` lines with 128-character keys in each of the four) are 51,347,287 B and 30,781 values (Part
  1's worst card, without items, was 50,286,907 B and 23,042); its offline round trip took 12-15 s when measured and 41 s in a later
  run, 2026-11-25, cause not looked at (`test_content_check.py` `test_worst_full_card_round_trips` prints it). A whole save, measured through `content_check_test` (`record-load` for
  `content_save_remap`'s read at the checksum call, `record-add` for `content_save_record`: the record read, the new
  text parsed back, two durable writes), cost 0.84 s on the emulation thread on Part 1's worst card (1,591,567 B, no
  raised or learned lists; 2026-11-24), and about 33 s on the 50,024,767 B worst card with every Digimon raised
  (record-load 11.8 s, record-add 21.6 s; a Continue, three reads, about 35 s; measured when `raised` became one string
  per pack, before `moves_learned`). That is the price of no cap on raised Digimon at the registry's maximum: raised
  keys grow only by real evolutions, and real cards are far smaller. Every field is checked; a file past a cap, not TOML, of another format or with
  any bad entry is unreadable as a whole. Written whole to `.tmp`, flushed and closed (and parsed back first), then
  renamed over the old file. Move slots from a record go into guest memory only when they are 0x2E-0x3D or 0xFF.
- **An unreadable record is never written over**: the other slots' keys are in it. A save then writes no entry (an
  ERROR, a toast "Content record unreadable: keys not saved", `content.save.unrecorded`) and leaves the file byte for
  byte; Continue on that card is refused (whether the save needs a pack cannot be told), saying to move the file
  away; Versus mode keeps the stand-ins. `record_unreadable` checks both.
- **When it is written.** At the sync after each save's `MemCardWriteFile` (ra 0x80111528, 0x801120E4), by a function
  override on `MemCardSync` (`dw.content:save_sync`) that declines, so the stock sync runs after it. Not an exit hook
  like the roster's: an override is consulted by the dispatcher before every backend and by the interpreter's jal
  resolution, while an exit hook exists only in a compiled body. Measured: the save menus' caller of the sync runs
  interpreted with native overlay code off and still interpreted after a compile pass with it on (`save_load`: one
  `content.hook.memcardsync.interp` each; an earlier run saved eight times over five minutes with it on and never ran
  from a shard). Writing before the sync runs is safe because each slot keeps its newest older entry beside the new one, so whichever save the card ends
  up holding after one failed or interrupted write (the write failed, or the process died before or after it) finds
  its own entry; older ones are dropped. Two failed writes in a row to one slot leave only the two newest entries, so
  the save the card still holds then has none (it loads with its stand-ins, reported as a mismatch); keeping the
  entry whose checksum the card image holds would close that, not done in Part 1.
  A save with no slot value, no variable and no raised or learned key, in a slot with no entry, writes nothing: with
  no packs no file appears until stock 63-65 are raised with the roster off ("Raised flags" below).
  A save with nothing in a slot that had entries writes an empty entry, so that save matches one and loads silently.
  New Game's file creation (menu 0x11, not a filtered call) writes no entry, so over a slot that had entries its first
  Continue reports a harmless mismatch.
- **The refusal.** Continue compares each copy's stored checksum with `createSavegameChecksum(copy)` (ra 0x80110D98
  copy 0, 0x80110DC8 copy 1; the stored word is loaded before the call, GAME.md §9.2). An override there
  (`dw.content:load_check`) looks the save up (slot, stored word and that copy's payload hash); when the entry's
  partner place still holds its recorded stand-in and the partner key cannot be bound in this session (its pack is not
  loaded, or no longer has it), or the record is unreadable, it answers `stored ^ 1` for that copy and the next, so the game takes
  its own "load failed" path (`result = 2`, `main_menu.c:3757-3776`): `loadSavegame` never runs, nothing is copied and
  nothing writes the card. A second override, on `setMemoryCardReadError` (`dw.content:load_error`), sets the same three
  words as its body but returns the error box to menu 0x14, the card choice that starts the load screen (where
  cancelling the slot list goes, `main_menu.c:3723`). The message names the pack (with the version the save was made with) and
  the key: a host OSD toast through `host_osd_push` (runtime `host_osd.h`, linked into the executable like
  `psx_sha256.h`, so no mod-API addition; one line of 63 characters, "Not loaded: needs pack dw.test
  (dw.test:digimon/tester)", the key dropped when it does not fit, shown 10 s), and in full on the plan log and
  `content save log`. Every other compare declines, so the stock body and its entry hooks
  run. Measured (`missing_pack`): both overrides fired with Continue's caller interpreted (native overlay code off,
  `content.hook.loadcheck.interp` 2) and from the main dispatch loop after a compile pass with it on (`.other` 2), and
  the box ("Data Error", error 2) went back to 0x14 both times.
- **The load.** At `loadSavegame`'s entry (a0 the payload) the variables are cleared (a new game starts with none),
  then the entry for (`MEMORY_CARD_SLOT`, the payload's stored checksum, its payload hash) is found, and for each
  place: its pack loaded,
  the payload still holding the recorded stand-in, the key bound (`slot_bind`, a value that may differ from the
  save's), the value written, and the partner's own move slots put back. A place that fails any of these keeps its
  stand-in, with a WARNING and `content.save.stand_in_kept` (the partner never gets here: Continue refused it). The
  partner holds its binding into the game: `initializePartner(SAVED_STATE.partnerType)` runs before the first map
  load's sweep (`main.c:3459-3466`). Then the variables, the limits asserted.
- **Registrations are bound when Versus mode reads them, not at a load** (Ruling T). In the main game a registration
  stays its stand-in in RAM: `scan_refs` does not count `SAVE_FILE` (40 registrations could pin 40 slots, and a value
  bound at a load would dangle after the first sweep). Its key is carried to every later save while the card's record
  still matches it: index, stand-in and the hash of its first 0x20 bytes (a registration made again rewrites the stats
  and name, so the hash changes and the key is dropped, like the roster's tags, GAME.md §15.6). Versus mode reads the
  card itself into `SAVE_FILE`, copies the registrations into its buffer and calls `countRegisteredDigimon(buffer)`
  (`main_menu.c:4147-4174`): at that entry (`game.toml` already lists it) the copy the game took is found (copy 0 when
  its stored checksum is its byte sum), its entry looked up, and each registration still holding its stand-in and hash
  gets its key bound and its value and own move slots written into the buffer (`content_versus`; a missing pack keeps
  the stand-in). Versus loads no map, so nothing sweeps it away while it plays; the next map load frees it. With the
  roster on, the roster's own hook there runs first (its 114 mask compares the buffer whole) and calls this after.
  - **The portrait (fix round 2, Ruling V): dw.core owns the Versus portrait remap.** Both renderers of a fighter's
    portrait, `VS__renderSelectDigimonPlayer` (main executable, the 13 words at 0x800F9124, `vs_select.c:793-805`) and
    `VS_renderFighterNamePlate` (VS_REL, the 13 words at 0x800574A0, `vs_scene.c:1336-1350`), read the sprite cell and
    the 68-entry palette tables by the id, so a slot value read past them. The roster's guarded words that map the
    type through the arena's `VS_REMAP` first (`roster_cups.vs_words`) are now dw.core's
    (`gen_content_core.py vs_remap_patches`, 13 main-executable and 13 VS_REL patches), and the roster patches none of
    them. Neither function is replaced, hooked or overridden (dw.core already patched the select function at
    0x800F94B4), so `check_hooked` stays green. The fill writes `VS_REMAP`'s stock rows before the roster's: each type
    as itself, but 115 as 66 (`CONTENT_VS_SPECIAL`, `CONTENT_VS_SPECIAL_CELL`), since the new words drop the stock
    115 case; `check_vs_stock_rows` asserts that 66 gives 115's palette byte (0 in both tables) and its fixed cell
    (u, v 0xE0), so with no packs and the roster off every stock type draws as before. With the roster on its own rows
    (`k_vs_remap`) overwrite them, exactly as when the roster carried the words. A bound slot's row is its model
    lender's (Task 8), so the tester shows Agumon's portrait roster on or off (`versus [--roster]`: the frame's GPU
    commands draw cell 0 with Agumon's palette row). The roster's gate moved with it (above, "The roster's gate").
- **A record that does not match** (an entry for the slot exists, none has this checksum and payload hash): the card
  loads as it is, stand-ins included, with a WARNING and `content.save.record_mismatch`, and nothing is refused. No key
  is bound from an entry that does not match, and a matching entry is used only where the payload still holds its
  stand-in (and refuses only then). A slot with no entry is a
  stock save: silent.
- **The roster.** `dw_roster_saves.c` hashes the payload at the same checksum call and judges it at the same
  `loadSavegame` entry, over bytes this rewrites. So with the roster on (`dw_roster_active()`, its patch word read at
  each call, so a session resumed from a savestate needs nothing) the
  roster's hooks call the content system's (`dw_content_save_remap` first, `dw_content_load_restore` and
  `dw_content_versus` last) and the
  content system's own entry hooks there stand aside: the stand-ins are in before the roster hashes, the keys come back
  after it judged. The two touch different values (roster species 63-114, slot values 180-254). The roster's own
  `MemCardSync` exit hook (it puts the 114 registrations back in `SAVE_FILE` after the write) fires although the save
  menus' caller runs interpreted: the exit lives in `MemCardSync`'s compiled body, which has no patch and runs static
  whoever calls it (`save_load --roster`, a 114 registration in slot 1: `roster.hook.memcardsync.static` 1 a save with
  native overlay code off and on, the card holding 115 and both copies 114 after).
  - A savestate made with the roster on is not offered in a roster-off session: dw.core is `isolated`, so slot names
    carry the whole plan's fingerprint, and the two plans differ. A hand-copied file or explicit blob load would bring the
    roster's patch word back with RAM, `dw_roster_active()` would then read 1 with no roster hooks in the plan, and the
    next save would write slot values to the card raw (this is outside filename isolation, like the Ruling K backstop).
- **Pack variables.** The layout's 4,096 B area (`PACK_VARS`, offset 0xEB80) is 128 rows of 32 B (static_assert):
  u8 pack (1-based in the registry's load order, fixed for the session, and the arena belongs to one pack set,
  Ruling K), u8 name length, u16 0, i32 value, char name[24]. Names are `[a-z0-9_]`, 1-24 bytes. Limits: 32 per pack,
  128 in all (CONTENT_VAR_PER_PACK, CONTENT_VAR_ROWS; pack flags take no row since Part 8 Phase C, which gave them
  the bits of `FLAG_BITS`), refused at a set and asserted at a load (a hand-edited record
  holding more loads the first and reports the rest, `content.save.var_over_limit`). A pack that is not loaded keeps
  none (WARNING, `content.save.var_pack_missing`). Guest memory only; the fill does not clear the area, a load does.
  Part 1 exposes them to `content var get|set|list` (sets queued to the next VBlank, like binds) and the tests only.
- **Host state.** The registry (immutable) and, from a save's checksum call to its sync in the same menu tick, the
  keys held for the record (as `dw_roster_saves.c` holds its pending edition). A savestate restored into that window
  from another session loses them: that save then writes no record, and loads with its stand-ins. Continue's refusal
  flags live from copy 0's compare to the error box, in one menu tick.
- **THE INVARIANT.** Three new overrides (`createSavegameChecksum`, `MemCardSync`, `setMemoryCardReadError`, guarded
  by their first words on the disc) and two entry hooks on functions `game.toml` already lists: no `game.toml`
  change, no regenerate. `check_hooked` lists 26 functions; no core patch lands in any (`loadSavegame` carries roster
  patches and has entry hooks only, which fire on both backends).
- **Tests** (`tools/verify_content.py`, Save Anywhere on, the test pack installed): `save_load` [`--roster`] (the
  tester saved as partner, once with native overlay code off and once on: the card names Agumon with its moves on
  Agumon's list, the record keys both saves of slot 0; relaunched and Continued, the partner is the tester bound
  anew with the same stats, moves, learned moves, lives, pstats and PartnerPara (lifetime and age included), its model
  (AGUM.MMD header and animations in the partner buffer) and texture (the ALLTIM row in VRAM) resident, the sync
  partner load served by `readFile` and `readFileSectors`), `stock_reads_card` (that card with `dw.core` stale-off and
  no packs: the stand-in loads, plays and walks; no `dw.content` line), `missing_pack` (no packs: refused with native
  code off and on, the box comes and goes back to 0x14, the message names `dw.test` and the key, the card and the
  record byte for byte unchanged), `record_mismatch` (the record's checksums changed: the stand-in loads, nothing is
  bound, the mismatch is reported) and `vars` (a variable survives a save and a load, one set after the save does
  not; the 33rd name and an unknown pack are refused). Fix round 1: `record_mismatch` changes only the payload hash (a
  checksum collision binds nothing and refuses nothing); `record_unreadable` (Continue refused over an unreadable
  record, nothing changed; a record broken mid-game left byte for byte by the next save); `versus` [`--roster`] (the
  card's registration of the tester is bound when Versus mode reads player 1's card, with its own move slots; the
  fighter list is shot); `save_load --roster` also proves the roster's exit hook; `test_content_check.py` `Record`
  round-trips a worst full card and refuses six kinds of unreadable record whole.


#### The end-to-end proof (Task 10)

- **What.** The test pack `packs/dw.test` (one Rookie, `dw.test:digimon/tester`: Agumon's model, texture, voice and
  move list by key and id, from Koromon, into Greymon) taken through the whole path in the running game: loaded,
  chosen and evolved into by the game's own chooser with the scene played, evolved out of, fought with, saved. It is
  the worked example in CONTENT.md (shown word for word; `test_content_check.py` holds the doc to the files).
- **No glue was needed.** Every step of the path already worked on Task 9's binary; no runtime code changed (the one
  `content/` change is `content_check.cpp`'s `new` template, its move list below). The two things the end-to-end runs
  exposed were in the data and the harness:
  - **The move list's order.** An equipped move is an animation id, `0x2E +` its slot in the species' `moves`, and the
    drawn model plays its own animation of that id (GAME.md §11.2). The tester's list was Agumon's first five moves
    with the finisher in slot 5, so its finisher would draw Agumon's slot-5 animation (move 43's). It fired and won
    anyway; the list is now Agumon's whole list in Agumon's order, finisher in slot 7, and the `content_check new`
    template (and its fixture) the same. CONTENT.md tells modders to keep a stock model's own order.
  - **The harness.** A walk after an evolution could cross an exit; `keeps_running` now checks control, ticking frames
    and a completed warp.
- **The handoff across a played scene** (the open item from Task 7): `evolve_in` writes nothing from the decision on.
  The native In-Training chooser binds the tester at the hour and refs it as the pending target (refs 1); the game
  sets the tamer and partner states itself and plays EVL to its end; the async model read is served once
  (`content.serve.model_async`); afterwards `EVOLUTION_TARGET` is -1, the partner's type is the slot value, the
  partner buffer equals Agumon's byte for byte, and the next map load's sweep counts the partner's type, so the slot
  stays bound with `unbound_ref` 0.
- **Evolving out** (`evolve_out`): the native Rookie chooser takes Greymon from the slot's own path row, with the
  stats shaped to Greymon's live `EVO_REQ` row and `evo_timer` 72 (below 96, where a choice of nobody is Numemon).
  EVL shatters Agumon's model into the arena's shard scratch: every value of EVL's write pointer (`0x8013520C`) seen
  lies in 0x9F00FB80-0x9F022180, the write trace (whose control is that pointer's own writes) sees
  `EVL_buildShardSet` write nothing into the stock array 0x80066274-0x80067994, and no arena byte outside the scratch,
  the slot table and the variables changes. The trace does not see writes to mod memory, so the arena's side is judged
  by the pointer and the bytes. The next map load frees the slot.
- **The fight** (`fight`): the tester, partner by a real scene, in the battle room: its seven moves (equipped three at
  a time) and the finisher (slot 3, the square button) all play, `getOriginalType` answers 180 from the partner's
  casts, the enemies fall, control returns on the room. The banner draws Agumon's glyphs (Ruling P). A placed enemy
  tester is not fought: a map record carries its own moves (Task 8), so the enemy side of `getOriginalType` waits for
  part 8's records.
- **Refusal** (`bad_folder`): a second folder naming `stock:move/nope` is refused as
  `dw.test/digimon/broken/digimon.toml:moves[1]: unknown key 'stock:move/nope'`; the tester loads and binds.
- **The roster** (`roster_parity`): rows 0-179 of every per-species table with the pack installed equal a roster run
  with no packs (`ITEM_TAKE`, read at [type - 1], to 178), bound or not, and `verify_roster_evolution.py` passes with
  the pack in the folder.
- **Every mode, roster off and on.** `--roster` now adds the roster to any mode's plan (`Run`), so the slot, asset,
  save and Versus modes run both ways. `stock_reads_card` has no roster run (it switches `dw.core` off, which the
  roster needs); `hooks` and `roster_parity` always run with it.
- **Debug builds only.** Nothing copies the test pack into a build: the harness installs it into `<exe>/mods/packs`
  for one run and removes it. `packs/` is not a `--project-dir` of the setup package; both packagers drop the
  player's `mods/` folders, `mods/packs` among them, from the stage (§8, `mod_user_folders.py`), so a leftover from a
  killed run does not ship; and `verify_setup_package.py` fails a package carrying any `packs/` or `mods/packs/` path,
  or a repo test pack holding anything but `.toml` files with stock-key assets.

#### Part 1: what is built, the rulings to know, the sweep (Task 11)

- **Built.** The always-on `dw.core` (one fixed 0x28000 B block at 0x9F000000, every species table at 255 rows), the
  `dw.content` plugin that fills it, the pack loader and `content_check` (same sources), stock keys, native evolution
  choosers over wide paths with registry edges, rotating slots 180-254, slot species drawn, named and voiced from a
  stock lender, content records beside the card, pack variables, and the test pack proved end to end. The roster is
  data on top of the core (§4.1). Nothing is loaded from a pack but data.
- **Owner rulings a player or modder will notice** (the ledger's letters):
  - **D.** Every savestate made before Part 1 stops loading once (the block size changed `mod_memory_used`); memory
    cards are unaffected. Said in the CHANGELOG.
  - **K.** `dw.core` is `save_compatibility = "isolated"`: a savestate slot belongs to one pack set (the packs
    folder's content hash is in the plan fingerprint), so another pack set's slots are not offered. The hash check
    and refill in the arena stays as the backstop for a hand-copied file. A refused slot shows only the framework's
    generic "Load failed slot N"; there is no message naming the pack set.
    **Wider than the pack set:** the namespace is the complete plan fingerprint and `dw.core` is always active, so
    every mod selection now has its own slots, where before only a plan with an isolated package (roster, new maps,
    1.5) did. Measured in the sweep: the same stock plan with the Evolution Guide ticked names its slots
    `state_800A4240_mods_b4910d4eb7a07a36_slot*`, unticked `..._mods_074b731f1a2b93df_...`. `verify_evoguide.py
    --phase idle`, which loads an unticked run's slot under the ticked plan, now copies it in under the ticked plan's
    name.
  - **P.** A slot species' battle banner is its model lender's row: the USA banner draws katakana glyph indices
    (`strlen/2` glyphs), so a pack name cannot be encoded into it. Pack banners come with part 3.
  - **Q.** A file-valued `model` with no `skeleton` is served but not drawn (Part 3 added the field, "Part 3 Phase
    A" below): `content_check` and the loader warn, never refuse, and `SKELETONS[v]` points at the zeroed slot bones
    row.
  - **T.** A Battle Mode registration of a pack Digimon is bound on demand when Versus reads the card, so it fights as
    itself (pack installed); in the main game it stays its stand-in, its key carried in the record.
  - **V.** `dw.core` owns the 13 + 13 Versus portrait words (13 at each of the two renderers, the fighter select and
    the name plate), reading the arena `VS_REMAP` (a slot gets its lender's row), roster on or off; the roster dropped
    its duplicates.
  - **The missing-pack refusal.** A save whose partner's key no longer resolves is refused at Continue: the game's
    "load failed" box, back at the card choice, an OSD message naming the pack and key, the card and record untouched.
    A registration, Sukamon's memory or a tournament entry from a missing pack keeps its stand-in instead.
  - **A partner that cannot be bound is refused the same way** (final review I4). At Continue's compare the partner's
    key is bound as the load would bind it; a refusal (another pack's override past 16 moves, no model donor, every
    slot bound) refuses the load with the bind's reason in the message and the OSD, so it never loads as its
    stand-in to be lost at the next save. A bind of a refused load is freed by the next sweep. A record mismatch on a
    slot whose entry named a partner with the save's species as its stand-in is now told on the OSD too.
    Covering run: `verify_content.py partner_unbound`.
  - **The record is durable** (final review I3; `content_record_save` / `content_record_load`, offline tests in
    `tools/test_content_check.py` `RecordFile`). A write goes to `<record>.tmp`, flushed to the disk (`_commit` /
    `fsync`), and is moved over the record (a record that exists and does not read is never written over); once it has
    landed, `<record>.bak` is refreshed to the same text the same way (a `.bak` that does not read is moved aside to
    `<record>.bak.unreadable` first, never written over; a refresh that fails is an ERROR, the save stands). When the
    record cannot be read and the `.bak` can, the bad file is moved aside to `<record>.unreadable` (then `-2` ...
    `-999`; with every name taken nothing moves and the record counts as unreadable, an ERROR), never written over,
    the `.bak` is put back in its place and the player told. When the record reads but has no entry for the save at
    hand, one lookup (`find_save`, for the refusal, the load and Versus mode alike) searches the `.bak` read only.
    Only when both are unreadable is every Continue on the card refused, as before; a save made then writes its own
    entry to `<record>.slot<N>.toml` (a one-entry record the player can rename into place, `content_record_save_new`:
    one already there with other text is moved aside first, no `.bak`) instead of dropping its keys. Covering runs:
    `verify_content.py record_unreadable`, `record_mismatch` (the `.bak` lookup).
- **Moves and a borrowed model (the port side of GAME.md §11.2).** A stock model's animation table holds exactly
  `0x2E +` its own species' move count entries ([disc], eight files). A slot species plays its lender's table, so its
  move slot n plays the lender's animation `0x2E + n`, and a slot past the lender's list reads past the table into
  the first animation's bytes (not an entry of 0). So the move count is checked against the model (final review I1):
  `content_mmd_move_slots` (`content_stock.cpp`, shared by the game and `content_check`) counts a model's table entries
  less 0x2E, and `plan_entry` drops the moves past them from the written row, the finisher kept last, with a warning:
  in the mod report for a stock override (its own model), in the plan log and `content.moves_dropped` at a bind (the
  model field's lender, or a pack file). A model whose count cannot be read keeps every move and is warned about
  too (`content.moves_unknown`; at a bind in the plan log and the mod report). `content_check --disc` warns the same
  way; without a disc it cannot read the
  models and says nothing. The 16-entry refusal comes first. Covering runs: `verify_content.py moves_drop` (a 10-move
  Digimon and an 8-move Agumon override keep 7 and the finisher; the tester keeps its 8) and `fight`.
- **Inert leftovers, kept on purpose.** `game.toml`'s replace entry for 0x800E2544 (no plugin behind it, so
  `generated/` needs no regenerate) and `dw.vanilla.evolution`, off by default and doing nothing on the stock disc
  since the native choosers (above, "Native choosers"); its 1.5 edition `dw15-native-evolution` went with the 1.5 package in Part 6
  Phase B (4.4); Phase B left the two leftovers in place.
- **The Part 1 sweep (2026-11-24, build-debug at the Task 11 tree, `hdb-rewind` card, one game at a time, a fresh port
  each; the per-run table with ports was kept in the task's own notes, outside the repo).** All pass:
  - every `verify_content.py` mode roster off and on (`stock_reads_card` off only; `hooks`, `roster_parity` with the
    roster; `perf` once);
  - `verify_roster_evolution`, `_saves` (save, on), `_battles` (beam, suka), `_training` (all), `_moves`,
    `_triggers`, `verify_roster15` and the 1.5 inert probe (`dw.core` gives way);
  - `verify_market.py` walk, fights, boss, market (roster off and on, the `stages` case included), `verify_factory.py
    walk`, glade `run1`; `verify_evoguide.py` stock, roster, idle, dw15; `verify_market.py fights --smooth60` (Smooth 60
    passes counted) and `walk --wide` (21:9 edges);
  - gates: every generator's `--check` that has its inputs here, `check_mod_collisions`, `check_dw15_compat` (removed in Part 6 Phase B),
    `verify_disc_patches`, `verify_setup_package` on a fresh stage, `test_content_check.py`; psxrecomp
    `test_bundled_release_layout.py` after `cc558fdf` (§8). `gen_vice_mod.py` needs the Vice disc and
    `gen_aot_captures.py` the extracted overlay blobs; neither is here, and neither output is committed.
  - Four runs stopped on the debug connection (a launch that never answered, or a mid-run connect timeout), not on a
    check; each passed when run again on a new port with nothing changed. No retry was added.
- **Harness fixes the sweep needed** (tools only; the game was not changed):
  - `verify_roster_training.py` read the training tables at the roster's old arena offsets (0x4200, 0x4400); they
    are the core's `CONTENT_OFF_TRAIN_ANIM` / `CONTENT_OFF_TRN2_ANIM` now, taken from `gen_roster_mod`. Every session
    had completed with a gain; only that read was wrong.
  - `verify_roster_triggers.py` enters with `Field.enter` (`enter_game` stopped in Jijimon's questions on `hdb-rewind`).
  - `verify_roster_moves.py`: a battle is already under way when the tool looks (two probes: state 1 before its
    approach loop ran), so it waited for the intro (state 2) and caught the ending instead. "The fight is on" is now
    state 1 on two reads 0.5 s apart. What starts the battle that early (a wild Digimon's chase or the settle loop's
    own presses) is not traced, but it is not Part 1's: the Part 1 base (port `4c8ad51`, framework `36f4ad56`, built in
    its own worktree, run with its own tools) fails the old check the same way and logs the same states (state 1 from
    the first look for about 15 s, then the ending, then the field).
  - `verify_evoguide.py --phase idle` copies the unticked run's slot under the ticked plan's name (Ruling K above).
  - `verify_disc_patches.find_disc` reads the image a `.cue` names (§7.3), which also fixed `gen_qol_mods.py --check`.

#### Raised flags

- **The set.** The arena's `RAISED_SET` (2,049 B, after `EVL_SHARDS`): bit 0 unused, bits 1-16,384 a pack Digimon's
  entry index (`CONTENT_LAUNCH_MAX_PACKS` × `CONTENT_PACK_MAX_FOLDERS`, the most a launch can load; a static_assert
  ties them), bits 16,385-16,387 stock 63-65. One size for every pack set. `fill()` clears the pack bits (a savestate
  from another pack set names other entries) and keeps 63-65's; `content_load_restore` clears it all (a load or a New
  Game). A same-pack savestate, rewind and netplay carry it.
- **Who reads it.** `dw_roster_flags.c` stays the one owner of the `setDigimonRaised` and `hasDigimonRaised` hooks
  (§4.1). `dw_content_raised_index(species)` names the set's bit for a slot value (its entry index; 0 when unbound)
  and, with the roster off, for 63-65; every other species, and everything while the arena is not filled (1.5,
  dw.core off), gets -1. The hooks also act with the roster off, but only for those species, through
  `dw_species_raised` / `dw_species_set_raised`. So stock below 63 keeps its trigger (62 too, 0x23E), the roster's
  species keep the roster's bank (63-65 included when it is on), and 63-65 never touch their stock band 0x23F-0x241
  (Jijimon's announcements). The native choosers' `raised_of` asks `dw_key_raised(entry)` for a pack candidate;
  the chart asks `dw_content_key_raised(key)`. `content raised <species|key>` prints one, and `content raised guest
  [set] <species>` runs the game's own call (queued to the next VBlank).
- **The record.** At a save `dw_content_raised_keys()` gives the set's keys, written as `raised`, one
  "<pack> <name>..." string per pack ("stock" for 63-65; with no disc catalog they have no name, a WARNING). At a load
  each key is set (`dw_content_raise_key`); one a session cannot set never blocks the load (a WARNING per pack string).
  A save carries every key this session cannot set (its pack not loaded, a loaded pack that no longer has it, or
  `stock` with no catalog: `content_saves.cpp` `carry` merges the entry's names the session's set lacks) from the
  entry this game came from: `SAVE_STAMP` (16 B after the set: word 0 `1 | card << 8 | slot << 16`, then the checksum
  and the payload hash) names it. `content_load_restore` clears the stamp and sets it when the save's entry is found;
  each recorded save stamps the entry it wrote. The entry is looked up in the stamped card's record, then its `.bak`
  (another card's files are only read; a file over `CONTENT_RECORD_MAX_BYTES` is not read). Once that entry has
  rotated out (four a slot), its carried keys are gone, with a WARNING. A list keeps at most 256 pack strings (`CONTENT_RECORD_RAISED_MAX`, one TOML list's cap: 64
  loaded packs, stock and 191 missing); past that the save keeps the first and logs an ERROR
  (`content.save.raised_over_limit`). `moves_learned` follows the same rules ("The move pages").
- **Tests.** `test_content_check.py` `Record` (round trip, no key cap, a missing pack's string kept);
  `verify_content.py` `raised [--roster]`, `raised_missing_pack`, `raised_savestate` and `raised_cross`.

#### The chart layout

- `content/content_chart.{h,cpp}`: `content_chart_layout(reg, ChartInputs)` is pure; the rule is in its header
  (page 0 the stock 61 boxes at their cursor cells; pages 1+ by level band, 9 columns of 8, a Rookie column 9 but
  column 0, whose row 8 is 1.5's page button). `content_chart_lines` gives the placement, icon-source and raised-flag
  lines that `content_check check` writes with the mod report and `dw_content.cpp`'s fill adds to the game's (with
  the live roster setting; nothing raised at the fill). `content_check_test chart-layout` prints the boxes.
- Warnings: the loader adds one to the report for a `stock:texture/` chart icon with no stock chart icon
  (`content_chart_stock_icon`), keyed by the file or override that sets it. `content_chart_lines` warns of a page-0
  box whose stock cell matches no cursor cell (another executable), which the layout leaves out.
- The stock cells and levels are game data, so they are read from the player's disc: `StockCatalog` gains
  `digimon_level` (`DIGIMON_DATA` +29) and `chart_boxes` (the 61 rows of `EVO_CHART_BOXES` `0x80124544`), and
  `content_load` keeps a copy of the catalog in the registry (`ContentRegistry::stock`, not hashed). With the
  committed name list (no disc) the layout is empty and the lines say so.
- The stock loops run to 62 over a 61-row table (GAME.md 16.1), so species 62 (WereGarurumon) draws off screen and
  page 0 has 61 boxes (Ruling R8). 62 is a pages-1+ candidate like 63-65 (always with the roster on, else once raised;
  its flag is its stock trigger), but its stock row has level 0, so it is placed only when an override gives it a
  level. The roster's 114 takes its level from record 115 (Machinedramon, §4.1).
- `ChartInputs.raised` is asked only for stock 62-65 with the roster off. `disc_art` (Ruling R1) is injected: in the
  game `dw_content_has_disc_art` (`content_disc_art_expected` on the disc's catalog), offline `content_check_test
  --disc-art`.

#### The native chart

- `dw_chart.cpp`: function overrides `dw.content:chart_view`, `chart_detail` and `player_menu` on
  `renderEvoChartView`, `renderEvoChartDetail` and `tickPlayerMenu` (guarded by their first four stock words, credit
  `FO_CREDIT_SELF`). They decline only when dw.content is inert (1.5, another executable); the stock bodies then run on
  the stock tables: `gen_content_core.py` `EXCLUDE`s `renderEvoChartDetail` (its 6 path and 2 `DIGIMON_DATA`
  sites), and `EVOCHART` left the layout, so the 7 `EVO_CHART_BOXES` sites in the three are no longer retargeted
  (30 patch words fewer in all); `check_hooked` and `check_mod_collisions.py` guard all three bodies. The roster's
  chart cursor patch (5 words in `tickPlayerMenu`) moved into the port: an empty cell is no box there. That patch
  had an off-by-one: its delay-slot reorder advanced the table pointer before the first compare, so with the roster
  on every box selected the Digimon before it (seen in the base build: the cursor on Koromon opened Botamon's box).
- Drawing is the game's: `Guest::call` runs a guest function with arguments 5+ at `0x10($sp)` below the caller's stack
  and RECTs in the 0x100 bytes above, as the game's own calls pass them. Page 1 repeats the stock body's calls in
  order (OT order is pixel-visible), the 62nd off-screen box included (Ruling R8). The stock detail box calls
  `renderString` with 8 arguments, so its `hasShadow` is the slot the last `renderBorderBox` left (0x87); the port
  passes 0x87.
- Pages 2+: `content_chart_layout` (now with each box's level) laid out as GAME.md 16.2: bands of 24 px a column plus
  10, 3 px apart, centred; frames 6 px into a band, icons 3 px into a frame. The page button's "GO TO / PAGE n" is a
  5x7 glyph set in the source, written into the text area (VRAM 704 + 192/4, 256 + 176; the detail box's at + 192)
  with `psx_mod_vram_write` and drawn by `renderString`; its 38x20 frame is the cursor texture in two halves. The
  second line shortens to "PG n", then the number alone, so a u16 page number always fits (never clipped). Page 1
  draws a stock Digimon's own icon with the stock call, and any other icon a pack gives it through
  `dw_chart_draw_icon`, the one icon function (Ruling R14).
- Icons (`content/content_icons.cpp`): every non-stock icon is a 16x16 4-bit TIM with one CLUT row, built by
  `content_icon_build` from a pack's file (validated at load:
  `content_icon_problem`, refused otherwise), disc art, or the placeholder (initials in the same 5x7 glyph set as the
  page button, now `content_glyph5x7`; tile colour from an FNV-1a of the name). A box's TIM is built at its first
  draw (`icon_tim`). The layout and the mod report only ask `content_disc_art_expected` (the species in GAME.md 16.4's
  range and the source files on the disc), so the art is cut, and the cache written, only when a chart draw needs a
  disc-art image (Ruling R17; a stock session writes nothing). Disc art is cut from the player's disc then, once per
  activation (`dw_content_disc_art`, under a mutex): frame 0 of the type's 32x32
  cell of STDTIM.BIN with its `STD_DIGIMON_SPRITE_CLUT` row (1-112), and 16TAISEN.TIM's cell 63 with
  `VS_DIGIMON_SPRITE_CLUT[0x73]` for the roster's 114, read through `StockCatalog::files` (every disc file's extent,
  from the ISO walk the catalog already does). It is cached as `chart-icons-<FNV-1a of the four source files>.bin`
  beside memory card 1, where the content record lives (`memcard_debug_info(0)`'s folder): the player's own data,
  never shipped (`verify_setup_package.py` fails on any such file). The key needs the source bytes, so a cache hit
  skips the decode, not the reads (486 KB). The sheets are parsed by `content_tim4`, the one TIM parser: sizes in 64
  bits, the CLUT 1-512 rows, the image 1-1024 halfwords by 1-512 rows, every block inside the buffer, or refused (a
  header whose 32-bit size arithmetic wrapped once passed the old check). Pack icon files go through
  `content_icon_problem`'s fixed offsets, each read bounded by the file's length.
- Blink (Ruling R18): stock draws a selected icon's second frame (u + 16) on `PLAYTIME % 10 < 5`. A non-stock icon has
  one frame, so on those ticks `dw_chart_draw_icon` draws its rows 1-15 at the same place (v + 1, height 15): the
  picture hops up one pixel inside its box.
- The icon block: `dw_chart_draw_icon` writes the icon's 64 pixel halfwords to slot `slot` of VRAM x 576-639, y
  256-351 (16 a row) and its CLUT to x 576 + 16 (slot % 4), y 352 + slot / 4, with `psx_mod_vram_write`, then draws it
  with `renderRectPolyFT4` (tpage 0x19, the CLUT's id). A box's slot is column * 9 + row, the detail box's 81-92, so
  one frame's icons never share a slot (the view still draws under an open detail box). Every draw writes; there is
  no "uploaded" cache to go stale on a savestate, a page turn or the card image. The block is free while the player
  menu is open, and nothing outside it keeps data there:
  - every one of CARD.ALL's 66 TIMs loads its 150x180 8-bit image at VRAM (576, 256), 75 x 180 halfwords, CLUT
    (448, 511) [disc], drawn by `renderCardImage` from `GetTPage(1, 0, 576, 256)` (`game_menu.c:2380-2390`): the
    stock Card tab, in this same menu, writes over all of x 576-650, y 256-435 with no restore, and the block lies
    inside it. So the game already tolerates that area being overwritten from the player menu at any time;
  - a whole-VRAM dump at 11 screens (field, Chart, detail box, Medal, Card, field menu items 0-2, Tech, field again;
    stock, roster off) found x 576-703, y 256-511 zero in all of them [run 2026-11-25, port 10801]; GAME.md 10.3 names
    it the battle effect slots, which a battle loads for itself, and no menu opens in battle;
  - the other writers: the Medal tab's `activateMedalTexture` moves x 518-571 to (512, 432) (`map_object.c:1193`),
    the deep-widescreen sliver writes from x 651 (`dw_ws_sliver.c`), the page-button label the text area at x 704+:
    none touches the block;
  - `tools/verify_chart.py --mode chart --case icons` reads the block back: each drawn icon and its CLUT are there,
    the Card tab's card image replaces them, a savestate restored over the card image brings the page and its icons
    back, and the chart writes them again when it is shown after the card; `stock_63_65` checks that page 1 with no
    packs and the roster off leaves the block untouched (stock writes nothing there).
- Detail box: the arena's stock-format path row slot for slot when packs add nothing and hide nothing; else the row's
  ids then the registry's edges (`evolution.from`/`into` both ways), hidden ones dropped, centred on the stock slot
  tables and paged by 5 and 6. A species whose own `from` row is empty (the roster's) lists the rows naming it.
  Names: the arena row, or for a pack Digimon the registry's name written to `CHART_STATE` + 8 for `drawString`.
- State: the arena's `CHART_STATE` (u16 page, u16 detail page: no cap, Ruling R16; a launch's every Digimon fits); the cursor is the game's. The page resets where
  `drawEvoChartStrings` resets the cursor (a new visit to the tab). A host layout cache is keyed on the registry hash,
  the roster and the raised flags of 62-65, all guest state. `content chart [detail <key>]` prints the layout, page,
  cursor and detail pages (tools/verify_chart.py `chart`).
- `tickPlayerMenu`'s tab, Medal and Card branches are the decomp's. Triangle's exit stores the immediate of the
  guest's `addiu v0, zero, imm` at 0x800B95A4 (`tri_exit_state`: stock 6, Save Anywhere's patch 4; any other word:
  6, logged once), so Save Anywhere's guarded patch applies with the override armed; `check_mod_collisions.py`
  allow-lists it on that ground (Ruling R15).
- `dw_guest.h` holds what the chart and the move pages share: `Guest` (guest calls from an override) and
  `glyph_lines`/`glyph_width` (lines of the 5x7 set written into the text area).

#### The move pages

- `dw_moves.cpp`: function overrides `dw.content:tech_tick`, `tech_slot`, `tech_equip`, `tech_selected`, `tech_box`,
  `has_move` and `learn_move` on `tickDigimonMenu`, `getEquippedSlot`, `equipMove`, `renderDigimonMovesSelected`,
  `renderDigimonMoveBox`, `hasMove` and `learnMove`, guarded by their first four stock words. Each declines when
  dw.content is inert, and also wherever the stock body is already right, so the stock body runs there:
  - `hasMove`/`learnMove` take only ids 64 to 64 + 16,383 (the learned set below) that a move holds (`dw_move_get`
    non-NULL), charged 16 and 24 cycles; every other id, 0-63 with `learnMove`'s paired bits included, is the stock
    body's. So `src/evl/evl.c:1449`'s `learnMove(best)`, with `best` 0xFF when none of the new Digimon's list moves
    is of its element (`:1442-1448`), sets no arena bit for a move added later; with no added move every call is the
    stock body's. **Id space, for the moves part:** the callers pass a battle move id, and the list index equals it
    only below 0x3A. `learnMove`'s callers: `battle_ui.c:274`, `partner_impl.c:501,505` (2, 0x2B),
    `src/trn/trn_reward.c:865`, that evl call, and a script's (`script_interp.c:2479`, a script value); `hasMove`'s:
    `battle_ui.c:239`, `game_menu.c` (2324, 3132, 3282), `script_common.c:2479,2505`, `tamer.c:727` and the script's
    `_hasMove` (`script_interp.c:2681`). The final review found the stock ones below 0x3A (`usedMoves` holds only such
    ids, `battle_main.c:2551`; evl's candidates are at most 0x39) except the script value and that 0xFF. Battle ids
    0x40-0x79 are real stock moves, so before an added move is learned in battle the moves part must map list index
    to battle id (or the reverse) here;
  - `tickDigimonMenu` takes the screen only when a page 2 exists; `getEquippedSlot` and `renderDigimonMovesSelected`
    only on pages 2+ or the page label;
  - `equipMove` and `renderDigimonMoveBox` read the partner's move list, a `DIGIMON_DATA` row, so they take every call
    (credit `FO_CREDIT_SELF`): `gen_content_core.py` `EXCLUDE`s both (their 3 + 1 `DIGIMON_DATA` sites, 8 patch words),
    and page 1 repeats the stock body's calls in order over the arena's row, quirks included (GAME.md 16.5), except
    that since Part 9 Phase A its slot search also skips a slot a live pack move holds (one budget across the pages);
  - `dw.content:moves_text` and `moves_view` wrap `drawDigimonMovesText` and `renderDigimonMovesView`
    (`FO_CREDIT_SELF`; `ov_moves_text` and `ov_moves_view`, both `moves_scope(cpu, text)`: Part 3 Phase B, extended in
    Part 9 Phase A). Around the original:
    - **a pack finisher:** for a partner with a `[finisher]` table, `content_finisher_lend_one` lends it its own id L
      for the call; `EQUIPPED_MOVES[3]` holding the stand_in reads L during it (and goes back to the stand_in after,
      the original's own sub-state-3 write of L included), and the rows are restored after. It refuses while any lend
      is recorded, which keeps a fight's lend whole and makes the nested call (the view calls the text in
      `MENU_STATE` 0 and 9) a pass-through for the finisher;
    - **a pack move's numbers** (`moves_view` only, `lend_for_call`): in `MENU_STATE` 1-6 only, where the view's
      Techset loop runs (GAME.md 16.3), and never while a fight's `MOVE_LEND` record is live, each slot with a live
      `MOVE_EQUIP` entry gets the lowest number of the fight lend's pool that no `EQUIPPED_MOVES[0..3]` names:
      `MOVE_DATA[L]` = the move's row and `EQUIPPED_MOVES[s]` = L for the call, so the stock loop draws its power, MP,
      range and status (`content.moves.pack_scope`). The saved rows are host state inside the call: `unlend()` puts
      `MOVE_DATA[L]` back and writes `EQUIPPED_MOVES[s]` 0xFF. Every nested reader that could see L calls it first
      (`renderDigimonMovesSelected`'s and `renderDigimonMoveBox`'s overrides, and `moves_text`), and the scope's end
      calls it before the finisher restore (moves first, then finishers);
    - **a pack move's name** (`moves_text`): its sub-states 0-2 set `EQUIPPED_MOVES[s]` from a slot byte that is 0xFF
      for a pack slot and draw nothing there, so after the original the wrap draws the live slot's name into that text
      line (`draw_slot_name`, `equipMove`'s own clear and draw), where the Techset loop reads it.

    Nothing lives past the call, so a frame boundary (savestate, rewind, netplay) sees the rows at rest; with none of
    the three to do, the wrap declines. `tools/verify_finishers.py tech_screen` (its `--timing` measures the per-frame
    cost, §9, "Open after Phase B") and `tools/verify_moves.py equip` (a pack move's Techset line pixel-equal with a
    stock move's holding the same values).
  With no packs every Tech screen call is the stock body's except those two, and `tools/verify_moves.py parity`
  compares their frames against a build whose bodies are stock.
- The move list (`dw_moves.h`): `dw_move_count()`, `dw_move_get(i)`, `DwMove {key, name, icon, battle_ok}`. Indices
  0x00-0x39 are the stock techniques (`stock:move/<name>`, the registry's stock catalog; icon = the grid row, battle_ok
  1); the packs' moves follow from index 64 in key order (icon = element, battle_ok 1; `dw_move_pack(i)` gives the
  `ContentMove`, Part 9 Phase A). 0x3A-0x3F hold no move (`dw_move_get` gives NULL), so the card's bits
  58-63 never name a pack's move and every added move is kept by key. Built once per registry (keyed on the arena's
  registry hash), under a mutex.
- Pages 2+ (GAME.md 16.3): the 8x7 grid, a move on its element's row (`icon`), filling the row's columns in list
  order, 8 to a page row. The "PAGE n" label (only with a page 2) is drawn by `renderDigimonMoveBox`'s override at
  (-0x8E, -1), its text at text area u 192, v 176, 48x8 (the chart's spot; the Tech tab's own `drawString` rows end at
  v 0x90, and its title row is v 0xF0), colour 3, blinking with colour 0 while selected (`PLAYTIME_FRAMES % 20 < 10`:
  it runs with the Tech screen up, measured, so the label blinks as the grid's learned icons do). The cursor on the
  label is 1.5's `MOVE_SELECT_BOX` (-71, 166): the stock `renderDigimonMovesView` (not replaced) then draws its frame
  at screen x -71 to -54 and puts the TECH DATA panel on the right. The frame shows nowhere: the presented frame's
  side margins are pixel-equal with the cursor on the label (pages 1 and 2) and on column 1 at 16:9 (53 px a side,
  `verify_moves.py pages`) and at 21:9 (120 px a side, where x -71 would be inside the view: measured once by hand,
  2026-11-25), so nothing is skipped. The row left from is kept in `MOVE_STATE` +2; Right returns to it. X on the
  label turns forward and wraps. On a page-2+ cell (Part 9 Phase A) `getEquippedSlot` answers the slot whose live
  `MOVE_EQUIP` entry holds the cell's move, else -1, so X unequips it (the grid clears `EQUIPPED_MOVES[s]`, the slot
  byte and the entry). Otherwise `equipMove` equips a pack move (`dw_move_pack` non-NULL; a test fake, `battle_ok` 0,
  never is) that is learned and that the partner can learn (`can_learn`: `content_move_learnable` over its live row,
  `getOriginalType`'s answer and its key when a pack Digimon, cached until the partner, its row or the list changes)
  into the first slot whose `EQUIPPED_MOVES` and slot bytes are 0xFF and that no live entry holds: the byte stays
  0xFF, `MOVE_EQUIP` records {index, species} and the name is drawn into the Techset line; anything else is refused
  (sound 4). `renderDigimonMoveBox`'s override draws a cell grey while its `battle_ok` is 0 or the rule says no, and
  each equipped slot's mark; the grid's Cancel counts a live pack move, with its power, as equipped. The TECH DATA
  panel on pages 2+ is `renderDigimonMovesSelected`'s override, which draws the pack move's numbers itself. The page
  returns to 1 in `MENU_STATE` 0 and 9, where `drawDigimonMovesText` puts the cursor back at (0, 0).
- Learned moves: bits 0-63 stay in `learnedMoves[2]`. `LEARNED_EXTRA` (2,048 B, after `CHART_STATE`) holds one bit per
  index 64 and up, one for every entry a launch can load (64 packs x 256 folders; a static_assert ties it), cleared
  in `fill()` and in `content_load_restore` like `RAISED_SET`. `MOVE_STATE` (16 B: u16 page, i16 the kept row) is the
  page. Savestates, rewind and netplay carry both. The tech count (Ruling M4) adds the popcount of `LEARNED_EXTRA` to the 64
  stock bits: `getNumMasteredMoves` is wrapped (`dw.content:tech_count`, call-original; it declines at 0 pack moves) and `dw_evolution.c`'s native choosers call
  `dw_moves_extra_count`; both are held at 127, the int8 count's top. A save without the pack counts only what it
  holds. The saves still copy the 16 bytes, and
  `unlearnMove` (dw.vanilla.qol's tech-wipe fix patches it; not replaced) is given ids below 0x3A only (GAME.md 16.5).
- The record: `moves_learned = ["<pack> <name>..."]` per entry, one string per pack of the keys `<pack>:move/<name>` set
  in `LEARNED_EXTRA`; format 4 when an entry holds one and nothing newer (else 3 with raised, else 2); 2-9 are read since Part 9 Phase B (2-8 since Part 9 Phase A). A save carries
  the stamped entry's keys this session has no move for, as `raised` does (one stamp lookup serves `raised` and
  `moves_learned`); a load sets each key it can and logs the rest ("N learned moves (M kept)"). The caps: a pack folder
  is one Digimon or one move, so the worst full card holds every pack in both lists (50,286,907 B, 23,042 items, within
  the 48 MiB and 24,576 of then; 52 MiB and 32,768 since Part 7 Phase A, 56 MiB and 36,864 since Part 8 Phase C, where the worst card with Part 9 Phase A's three `moves_equipped` lines an
  entry is 57,786,727 B and 34,981 values; 57 MiB and 45,056 since Part 9 Phase B). That worst case counts one name per folder: carried keys of a pack that no longer has
  them (`carry`) can add names past it, with no per-string cap. A record that would pass the caps does
  not read back, so `record_bytes` refuses the write: the record on disk is left as it was, the save logs an ERROR
  and loads with its stand-ins (`content.save.unrecorded`).
- `content moves` prints the list size, pages, page, label and the learned bits set; `content moves oracle` runs, at
  tickConditions' next entry, every `hasMove` (through the game's `_hasMove`), `learnMove`, `getEquippedSlot` and
  `equipMove` case with the overrides switched off (the stock bodies) and on, and the ids past 63: one no move holds
  (64-67, 127, 200, 255 with no added move) the same off and on, with no arena bit set; one a move holds in the
  arena's set, never the 16 bytes (1,129 cases with no added move); `content moves past63` runs only the ids past 63
  (`verify_moves.py pages`, with the fakes at 64-66: 7 cases); `content moves result` prints the mismatches;
  `content moves equipped` (every build, Part 9 Phase A) prints `equipped <a> <b> <c>`, each slot's live `MOVE_EQUIP`
  index (0 none), read only: unlike `dw_move_equipped` it never clears a void entry. The calls are uncharged except `equipMove`'s, which draws
  text and waits on the GPU: an uncharged call advances no device and would wait for ever (the watchdog aborts).
- Fake moves, test builds only (`-DDW_TEST_HOOKS=ON`, DEVELOPING.md): `content move test add <key> <name>` is queued
  like `slot bind` and made at the next VBlank by `dw_move_add_test` (`dw_moves.h`, declared and defined only under
  `#ifdef DW_TEST_HOOKS`), its line in `content slot log` ("... -> <index>" or "... refused"). The n-th fake lands at
  64 + n with icon n % 7, name only, `battle_ok` 0; a key must be `<pack>:move/<name>` with no spaces, not stock and
  not repeated. The list's cache key mixes in the fakes' count, so the add rebuilds it there, on the emulation thread.
  Fakes live until the process exits; a save keeps a learned one by key like any added move. `verify_moves.py pages`
  drives every paged path with three of them (label, turning, page-2 draw and panel, learned icon, refused equip, save
  and Continue, no page 2 without them), and `verify_setup_package.py` fails a staged binary holding the verb's text
  ("move test add") or `dw_move_add_test`. `content move teach <key>` (Part 9 Phase A, test builds too, its usage text
  shared with the fakes' verb) is queued the same way and sets the key's `LEARNED_EXTRA` bit (`dw_content_learn_key`),
  its line "move teach <key> -> <index>" or "... refused". Learning one in the test pokes its `LEARNED_EXTRA` bit; `moves past63`
  proves `learnMove` on a fake's id sets that bit.

#### Part 3 Phase A: file models, generated packs, the 1.5 converter, pack Fresh

Spec `docs/superpowers/specs/2026-11-26-dw15-converter-design.md`; the modder contract is CONTENT.md ("Generated
packs", the Digimon table's `skeleton` and `effect_type`). No new function override and no patch: everything extends
`dw.content`'s existing owners, and the `dw.core` manifest is unchanged. (It once declined under 1.5's feature `dw15` through
`dw15_live`; both are gone since Part 6 Phase B, 4.4.)

- **File models draw and hit (Task 2).** `skeleton` (`FieldKind::IntPair`, 1-34 `[object, parent]`) and `effect_type`
  (a stock Digimon key or id 0-0xB0), both optional. Checked in three places: the schema (`digimon_cross_checks`: a
  parent is -1 or an earlier bone, a skeleton beside a `stock:model/` key is an error, `effect_type` must be stock),
  the loader against the file (`check_bones`: each object below `content_mmd_object_count`, the TMD header's object
  count), and two warnings for a model file without either (`model_warnings`, never a refusal). `content_assets_fill`
  writes a model file's pairs into the slot's bone row (`CONTENT_OFF_SLOT_BONES`, 34 pairs at most, the loader's
  limit) with `SKELETONS[v]` pointing at it, and the count into `DIGIMON_DATA[v]` +20; `initializeDigimonObject`
  (`src/main/model.c:2800`) then links each bone's `PARTNER_POSITION_DATA` object to the TMD's object table + 28 x its
  object (NULL for -1). `effect_type` sets `ORIGINAL_TYPES[v]` to stock `getOriginalType(d)` (-1 past 0xB0, no effect
  tables, as for 177-179) after any lender's answer, and the existing `getOriginalType` override serves the slot's row.
  Tests: `verify_dw15.py thin_slice` (the links as state, a screenshot against a twin with no skeleton, a regular move
  lands) and `smoke42` (all 42 converted Digimon), `test_content_check.py FileModel`.
- **Generated pack folders (Task 6).** `content_load(..., extra_packs)`: each extra folder is one pack, keyed
  `<parent>/<name>` (`generated/dw15`), walked by the same code as `mods/packs/` (budgets, unreadable files and the
  duplicate-id refusal shared, so a player's `mods/packs/mine` with id `dw15` refuses both and names both folders).
  Entries carry their absolute `root`; every asset read joins it (`content_asset_folder`). The arena hash is
  sha256(registry hash || `folder_sha256(packs)` || `folder_sha256(each extra)`): with no extra the bytes, and the
  report, are as before. The report adds `generated pack folder: <path>, folder sha256 <hex>` when one exists.
  `content_check check <dir> --pack <folder>` (repeatable) checks the same way. Test: `GeneratedFolders`.
- **The toggle and its preparer (Task 7).** Package `dw.dw15digimon` (generated by `gen_content_core.py`, `--check`ed):
  its own package because a disabled `dw.core` feature moved the toggle-off fingerprint (measured), and a feature's
  resources reach the fingerprint only while it is on. Feature `dw15-digimon` (it conflicted with 1.5's feature `dw15` until Part 6 Phase B), resource
  `generated` (format 14, a `directory` with `identity = "contents"`, default `generated/dw15` under `mods`, hidden,
  required), preparer `dw.content.dw15` (`content/dw15_prepare.cpp`, a format-9 media preparer: §8 "Feature-owned
  generated folders"). For any other feature it answers true with no output (the preparer is called once per enabled
  feature). A fresh folder (`dw15_pack_state`) is returned as it is. Otherwise it opens 1.5's sectors with
  `mod_runtime_open_patched_disc("dw.dw15digimon", "dw15-patch", disc)` (§8, "A package's patched disc"; since Phase B, 4.4: it read 1.5's feature `dw15` before), checks both hashes, and runs
  `dw15_convert`, which writes `<folder>.tmp` and swaps it in (the old folder moved to `.old` and removed): a failure
  leaves the folder as it was. It replaces or clears the folder, `.tmp` and `.old` only when each is absent, an empty
  folder or a dw15 pack (its `pack.toml` says `[generated] by = "dw15_convert"`); anything else is refused, naming the
  path, with nothing touched. Either refuses the commit with "1.5 Digimon: <cause>". `DW15_CONVERT_FAULT=<lba>` fails
  the 1.5 reader at that sector (a test seam, always compiled). Activation reads the folder with
  `psx_mod_resource_path("dw.dw15digimon", "dw15-digimon", "generated")`, 0 while the feature is off. The **probe**
  (the cached-prepare path) answers only from a fresh folder and never opens the patched disc, but only worker-safe
  titles reach it, and this title builds with `PSX_LAUNCHER_MOD_COMMIT_WORKER_SAFE=OFF` (build-debug, build-setup and
  release caches): no run exercises it. `check_dw15_compat.py` (removed in Part 6 Phase B) lists `dw.dw15digimon` as always exclusive (its slots are the ids 1.5 uses).
  `content select test <package> <feature> <0|1>` (test builds only) drives the selection.
- **The converter (Task 5; Task 9 left it at `converter_version = 1`).** `content/dw15_convert.cpp`, offline through
  `content_check convert-dw15 <out> --disc <stock> --dw15 <1.5 image>`. Both SHA-256s are checked before anything is
  read. 1.5's data is read through its own file table (0x801F1000), never the ISO directory (stale stock ALLTIM, VBALL
  and VLALL entries), and its exe after the entry stub's three copies. The 42 species: 114 and 180-216, 220-222, 240.
  The rules:
  - key: the `DigimonPara.name`, lowercased, non-alphanumerics removed; a clash among the 42 gives the higher id
    `_<id>`;
  - model: a file below LBA 162318 (the stock disc's) is a `stock:model/` key (3 species), anything else is
    `model.mmd` with `skeleton` from 1.5's `DIGIMON_SKELETONS` and its bone count (1-34, objects in the TMD, parents
    earlier); `effect_type` is 1.5's `ORIGINAL_TYPES` row, a stock type for all 42;
  - moves: the row's entries before its finisher, each `MOVE_DATA` row stock's; the finisher is kept when its row is
    stock's, else it is the effect type's stock Digimon's own finisher (the interim rule; since version 2 a remapped
    species' `stand_in`, below), else none;
  - `special` is packed from the first (ruling T5-b: 19 rows have a hole the schema cannot write, so their later
    specials move up a place, which shifts the learn-chance and training-reward slot they index);
  - a negative minimum battles requirement is written 0 (T5-a, always met either way); HP and MP requirements x10,
    except a Rookie's flags; edges are written from the 1.5 side only, and a Fresh whose first `into` would be dropped
    is an error (P8); type 114's gains come from row 3, which 1.5's EVL reads for it;
  - voice: the lowest stock id with the same (VBALL, VLALL) pair, else none (24 species; since version 3 a
    `[voice]` table, below);
    `starter` from 1.5's starting-move table (0x801F9F60); texture: the row of 1.5's ALLTIM copy.

  Any value the rules do not fix is an error naming the species id. The output is deterministic: sorted, LF, binary
  writes, no timestamps or paths; `pack.toml`'s `[generated]` (by, `converter_version`, both SHA-256s) and
  `generated.sha256` (every file's hash, sorted) make `dw15_pack_state` answer fresh or the first stale reason.
  Tests: `test_content_check.py Dw15Convert` (needs both images: two runs byte-identical, the stale reasons, the
  fault leaves the old pack).
- **A pack Fresh evolves (Task 8):** "Rotating slots" above, "A pack Fresh". The guide hides pack edges from a stock
  Fresh.
- **1.5's sleep animation (Task 9)**: GAME.md §11.2 has the measured swap and why a model edit is not equivalent;
  Phase B's converter writes the `sleep_anim` field instead (below).
- **Finishers and sleep (Phase B Task 7, `converter_version = 2`).** A species with a non-zero effect-remap entry
  (GAME.md §11.2) gets `finisher.efe` (its `EFEDAT.EFE` record, all 20,480 B: ruling R2, no header parsing; +0x30
  keeps 1.5's id, the lent id is written when served) and a `[finisher]` table in place of its `finisher = <id>` line:
  `name` from the MMD's last 16 B, `numbers` a stock key when 1.5's row equals stock's byte for byte, else
  `[finisher.numbers]` with byte 15 as `multiplier`, `two_hit` the remap's bit 8, and `stand_in` the finisher version
  1 wrote (Phase A's interim one). The remap's move must be the move list's finisher, the header's id `0x1B2 + slot`,
  byte 14 zero, the model a file; anything else is an error. Each type the sleep stub (0x801F9F80) compares gets
  `sleep_anim` = the id it forces. Other species are as version 1 wrote them. `pack.toml` is written to
  `.tmp/pack.toml.part` and renamed, and a `.tmp` holding only that file is the converter's to clear, so an
  interrupted first write never blocks the next run. `content_check` prints a finisher name's Shift-JIS pair bytes as
  `\xNN`, so its stderr stays text. Tests: `Dw15Convert` `test_finishers_written`, `test_sleep_written`,
  `test_previous_version_rebuilds` (was `test_version_2_rebuilds`), `test_tmp_pack_toml_atomic`.
- **Eggs (Part 4 Phase B, `converter_version = 5`).** 1.5's egg table is found in its egg overlay (LBA 170406, 17
  sectors, loaded where DOOA loads) by its checks: a u16 count of 4-19, a u16, then 8-byte entries `{u16 baby, u8 shape,
  u8 texture, rgb, pad}` whose first four babies are 1, 15, 29, 43. Each later entry's species gets `[egg] shape`; a type
  not converted or a shape past 3 is an error. Tests: `Dw15Convert` `test_eggs_written`.
- **Egg looks (Part 4 Phase C, `converter_version = 6`).** An entry's texture t >= 4 (i = t - 4) gives its species
  `egg_texture.tim` (1.5's TAMA.TIM art u 0-95, v 0-79 with CLUT row i's colours 16-31) and `egg_icon.tim` (the 28 x 32
  picture 1.5's egg box draws, u 28 (i mod 9), v 80 or 112, centred in 32 x 32 with two transparent columns a side, the
  same palette), and `[egg] texture` and `icon` naming them. TAMA.TIM is checked (4-bit, CLUT 32 x 16, image 64 x 144
  halfwords) and read only when an egg has a texture past 3. Tests: `Dw15Convert` `test_egg_looks_written`.
- **The guide (Part 5 Phase A, `converter_version = 7`).** 1.5's 240, Renamon (`renamon_240`, model RNPC), gets
  `guide = true`. Tests: `Dw15Convert` `test_guide_written`.
- **The Glimpup Gem (Part 7 Phase C, `converter_version = 9`).** `Converter::glimpup_gem` writes `items/glimpup_gem/item.toml`
  and `icon.tim`: the name is read from 1.5's `ITEM_PARA[127]` (`0x801269DC`, 32 B rows, relocated 1.5 RAM) and the
  conversion fails unless it reads "Glimpup Gem"; the fields are fixed (description "Digivolve to Veemon!", prices 0,
  `use = "field"`, droppable, `sort = "evolution"`, an `evolve` into `dw15:digimon/veemon` from `stock:digimon/agumon`);
  the icon is cell 127 (u 240, v 112) of the stock disc's `ITEM.TIM`, read through the stock files, its header checked, its
  CLUT row read from `ITEM_CLUT_DATA[127]` and the 16 x 16 cut written by `content_icon_tim`. Nothing from the disc is
  committed. Tests: `Dw15Convert.test_converts_42_and_checks_clean` (still zero output lines with the item) and the
  `gem_item()` check in `tools/test_dw15_saves.py`.
- **Starters (Part 4 Phase A, `converter_version = 4`).** Each species in 1.5's starter table (0x801F9F60, `{u16
  species, u8 move, u8 anim}`) gets `[starter] move = <stock move key>` in place of `starter = true`; the anim must be
  0x2E + the move's slot in its list, else an error. Tests: `Dw15Convert` `test_starters_written`,
  `test_previous_version_rebuilds`.
- **Voices (Phase C, `converter_version = 3`).** Each species `voice()` finds no stock pair for (exactly 24, else an
  error) gets `voice_battle.vhb` (its whole 7-sector chunk of 1.5's `VBALL.VHB`, through 1.5's file table) and
  `voice_field.vhb` (its whole 15-sector chunk of `VLALL.VHB`), each checked by `content_voice_problem`, and a
  `[voice]` table in place of a `voice` key. The chunks are the ones 1.5's own loaders pick (`chunks()`: GAME.md
  §11.1). Tests: `Dw15Convert` `test_voices_written`; an independent Python read of the same chunks by the
  disassembled rule gives the same 48 hashes [run 2026-11-30, `voice_probe.py` in the session scratchpad].
- **Game tests** (`tools/verify_dw15.py`, toggle modes write `state.toml` and remove `mods/generated` after):
  `thin_slice`, `toggle` (off, on, off again; until Part 6 Phase B the off plan was compared with `build-p2-release`'s),
  `stale`, `convert_fault`, `dup_id`,
  `fresh`, and Task 11's three (`with_dw15` ran the toggle beside the 1.5 edition and went in Part 6 Phase B): `smoke42` (all 42 bound in one boot; each row against 1.5's, read by the
  tool from the image; each as the partner, its model resident and drawn), `evolve_15` (an edge into a stock Digimon by
  the native chooser, a converted Fresh into its first `into` at the hour, save and Continue) and `levels_fight` (one
  of each level fights; a regular move lands; the interim finisher's hit is recorded, not judged).
  `--roster` turns the Expanded Roster on in every launch: `smoke42 --roster` passed with the roster's rows filled,
  all 42 bound and drawn, 1.5's species 114 in a pack slot beside the roster's own 114 [run 2026-11-27, port 13520].

#### Part 3 Phase B: signature finishers and the sleep animation

Plan `docs/superpowers/plans/2026-11-27-dw15-finishers-phase-b.md`, spec "Phase B amendments" in
`docs/superpowers/specs/2026-11-26-dw15-converter-design.md`, preflight `.superpowers/sdd/2026-11-26-part3-recon/`
`preflight-b.md`. The modder contract is CONTENT.md (`[finisher]`, `sleep_anim`); the game facts are GAME.md §7.8 (1.5's
multiplier), §11.2 (the effect remap, the sleep stub) and §15.7 (each mode's fighters, effect list and teardown, the
effect id check). Everything is `content/content_finisher.{h,cpp}` plus the Tech screen's scope in `dw_moves.cpp`; every
hook is a `dw.content:` function override, one owner each, each guarded by the disc's first four words of its function
(`tools/scan_hook_guards.py`: each guard only in its own file), and each declines (returns 0, the stock body runs)
unless it acts. The `dw.core` and `dw.dw15digimon` manifests are unchanged; the layout gains `FINISHER_LEND` (256 B).

- **Stock stays stock.** `content_finisher_activate` (every activation) resolves each Digimon entry with a `[finisher]`
  table (`content_finisher_resolve`, shared with `content_check`, which prints a `finisher:` line per table on stderr)
  and collects each `sleep_anim`. Every finisher hook is inert unless at least one table resolved, the verified disc's
  pristine `MOVE_DATA` and `MOVE_NAMES` rows were read (`StockCatalog::move_data`, `move_names`, from `SLUS_010.32`) and
  `dw_content_ready()` (so nothing runs under the 1.5 package or on another executable); the sleep hook is inert while no entry
  has a `sleep_anim`. Then no Phase B hook reads or writes guest memory, and the toggle-off `mod_plan` equals
  `build-p2-release`'s (the overrides are not in the plan).
- **At rest** a table's Digimon holds its `stand_in` as the last entry of its move list (`dw_content.cpp`
  `finisher_at_rest`, for a slot's row and a stock override's). The stand_in chain is `stand_in`, else the `numbers`
  key, else effect_type's stock Digimon's finisher (a stock entry's implicit effect_type is itself), else the stock
  model lender's; with no disc catalog it is unknown, never refused, and such a table is not lent (logged).
- **The lend** (`efe_init_btl/_std/_vs` on `*_initializeEFEEngine`: BTL 0x8006605C, STD 0x8006E744, VS 0x80064814). The
  fighters are `COMBAT_DATA_PTR->player.entityIds[0..ENEMY_COUNT]` (GAME.md §15.7). Restore first, then each distinct
  fighter type with a table, in fighter order, is lent the lowest L in 0x3A-0x6F that no fighter's 16-entry move list
  holds and no earlier lend took (0x70 is never lent: `entityGetTechFromAnim` reaches it for H-Kabuterimon). Up to four
  lends a fight (`CombatData.fighter[4]`). The lend writes `MOVE_DATA[L]` (the numbers), `MOVE_NAMES[L]` (a pointer to
  the arena copy of the name: every fight name site reads `MOVE_NAMES[entityGetTechFromAnim(..)]`, the command shout
  included), the arena `DIGIMON_DATA` finisher byte = L, and the record. L depends only on guest state and the session's
  registry, so peers and a replayed savestate agree. No table in the game is indexed by finisher id (a decomp grep found
  only 0x3A-0x71 range tests).
- **The record** (arena `FINISHER_LEND`): 4 records `{u8 L, u8 type, u8 multiplier (row byte 15), u8 flags (bit 0
  two_hit)}` (L 0: empty), then 4 names of 20 B. A savestate carries it with the rows.
- **The effect** (`efe_loaded_btl/_std/_vs` on `*_handleEFEFileLoaded`: BTL 0x800657EC, STD 0x8006DED4, VS 0x80063FA4,
  entered from the executable's file queue, so their calls never count as `.interp`). The fight's EFE list asks for
  0x100 + L, the stock CD read of slot L runs unchanged (load timing as stock), and the hook writes the pack's effect
  over the buffer, zero-padded to 20,480 B, its header id (+0x30) = 0x100 + L: a mismatch would stop the list at -3
  (GAME.md §15.7). The file is read once per session from the folder that set the finisher
  (`content_finisher_effect_bytes`) and checked for size (52 B-20,480 B) and header (`content_effect_header_problem`:
  the TMD, the five offsets and the sub-effect list inside the file, GAME.md §15.7), as the loader checks it; a file
  that fails at serve time is not served (`content.finisher.effect_failed`, logged) and the stock slot-L effect plays
  [not run: by reading the code; no test changes a pack's file mid-session].
  The setup rewrites part of the buffer in place afterwards (measured: the header and most of the body stay the file's).
- **The restore** (`combat_end_btl/_std/_vs`: `BTL_removeCombatObjects` 0x80058F98, `STD_removeCombatObjects`
  0x80060998, `VS__deinitializeStatusEffects` 0x800F4AA8 in the main executable; every result passes one of them, and
  every lend restores first). Each row 0x3A-0x70 of `MOVE_DATA` and `MOVE_NAMES` that differs from the pristine copy is
  rewritten, every table's finisher byte is set to its stand_in, and the record is cleared. It reads no record, so lent
  rows a savestate brought back without one heal at the next fight at the latest. Rulings: a mid-fight savestate loaded
  in a session with no `[finisher]` pack keeps its lent row until the game restarts (restoring with no tables would
  break "stock stays stock"); a soft reset or quit mid-fight leaves it until the next fight (CONTENT.md, known limits).
  `tools/test_check_mod_collisions.py` `LentRows` asserts that no manifest patches rows 0x00-0x70 of either table
  (0x00-0x39 are the move lend's, Part 9).
- **The multiplier** (`damage_btl/_std/_vs`, wraps of `BTL_calculateDamage` 0x8005BEB8, `STD_calculateDamage`
  0x80063EA0 and `VS_rollAttackOutcome` 0x8005BB24, `FO_CREDIT_SELF`). When the move is a lent L cast by its lender's
  type and k > 1 (k = 2 with two_hit, else max(1, byte 15)), the wrap calls the original (`func_override_call_original`)
  and sets v0 = clamp(v0 x k, 1, 9999); otherwise it declines before anything runs. Each function holds dw.core's
  guarded lui/addiu pair (the arena `DIGIMON_DATA[defender].special`), which runs in the stock body: the three are the
  only new `ALLOW` entries in `tools/check_mod_collisions.py` (six `allowed:` lines, two words each). Versus has no 1.5
  equivalent; the port multiplies there too, for parity.
- **The Tech screen** lends the partner's own id for each draw call only (§3.6 "The move pages", `moves_text` and
  `moves_view`; `content_finisher_lend_one` refuses while any lend is recorded, so a fight's lend is never wiped).
- **The sleep animation** (`dw.content:sleep` on `partnerTickSleep` 0x800DDA08, main executable). It acts only in
  sub-state 2 (int8 0x80134C5C) for a partner whose entry has a `sleep_anim`, once the Tamer's animation has ended
  (`animFrame >= frameCount`, as the stock `slt`), and only when the entry is inside the partner's drawn table, non-zero
  and not an endless loop (the hook scans the instruction stream; the loader refuses such an entry wherever the table is
  readable). Then it runs `startAnimation(partner, sleep_anim)` as the site's own call (`psx_mod_call_guest`, return
  address 0x800DDB38), writes sub-state 3 and returns as the stock body would; otherwise it declines, so stock 11 plays.
  The rest of bedtime and every other index-11 moment stay stock. `[override."stock:digimon/<x>"] sleep_anim` is
  honoured, checked against that Digimon's own model (`StockCatalog::model_anims`, each disc model's entry count).
- **Counters.** `content.finisher.lend`, `.restore`, `.effect` (`.effect_failed`), `content.moves.finisher_scope`,
  and per hook `content.finisher.hook.<name>.<backend>` / `content.sleep.hook.<backend>`. Warm, an overlay hook's calls
  count as `.other` or `.static`; cold (`overlay_native_off`), init and teardown count as `.interp`.
- **The converter** (version 2, "Part 3 Phase A" above) writes `[finisher]` for the species with an effect-remap entry
  and `sleep_anim` for the stub's types.
- **Tests.** Offline: `test_content_check.py` `Finisher` (the effect's header bounds among them), `SleepAnim`,
  `Dw15Convert` (`test_finishers_written`, `test_sleep_written`), `test_check_mod_collisions.py` (the damage wraps'
  entries, `LentRows`). In the game, `tools/verify_finishers.py`: `lend` (a normal fight: the lend, the effect, the
  hit, savestate, record loss, scribbled rows, lose, flee; a no-table launch moves no counter), `lend_std` (a cup's
  rounds) and `lend_vs` (a versus match), both declaring x3 and replaying the cast against a record poked to x1 (3.0
  measured through each wrap [run 2026-11-29, ports 17288, 17233]), `lend_two` (two pack fighters and a stock finisher
  in one fight), `tech_screen`, `multiplier` (x2, x3, x0, the cap, a stock id never multiplied), `sleep` (synthetic),
  and on the converted pack `finishers12` (all twelve, each with its own effect, hit and shout name, rows pristine
  after; [run 2026-11-29, port 17340, the merged build]) and `sleep15` (a stub species sleeps with 20; a stock Digimon overridden with a `[finisher]` table and
  `sleep_anim`). Each mode takes `--cold`.

#### Part 4 Phase A: starters

- **What.** `content/content_starter.{h,cpp}`: a new game can start with a pack Digimon marked `starter` (CONTENT.md),
  beside Agumon and Gabumon. The choice is the arena's `STARTER_STATE` (+0 pending, +1 value, +2-4 the list, +5 stats
  pending), guest RAM, so savestates carry it.
- **Hooks** (no core patch is owned: `initializePartner` 0x800A442C holds dw.core's table retargets and the
  longer-life patch, `newGameStateMachine` 0x8010C7AC dw.core's retargets, so both are wraps that call the original,
  allow-listed in `check_mod_collisions.py`; `newGameScene` 0x800EF1E0 has none):
  - `starter_scene` (declining override of `newGameScene`) clears `STARTER_STATE`, so a choice never outlives its new
    game's scene;
  - `starter_init` (wrap of `initializePartner`): with a choice pending and `MAIN_STATE` 0 (a new game; Continue is 1)
    it puts the chosen value in the type argument and runs the original (the stock body then leaves `moves[0]` and the
    learned moves alone, since its two cases are types 3 and 17). After it: `moves[0] = 0x2E + slot` and
    `learnMove(move)` as a guest call (`content_starter_move`), the lifetime when `lifespan` is given (nothing rewrites
    either later, GAME.md 3.2), and a stats flag. A pending value no longer bound to a starter is dropped
    (`content.starter.stale`, ERROR line) and the stock answer's Digimon starts;
  - the roster flags' `setDigimonRaised` replacement (`dw_roster_flags.c`, its owner) maps its species through
    `content_starter_redirect`, which gives the chosen value while pending on a new game and clears the choice;
  - the stats: the intro script writes the stock starting stats with SET_STAT after `initializePartner` (GAME.md
    3.2), so `content_starter_vblank` waits for the intro's screen (238), then writes the `stats` leaves (and current
    HP/MP) once the field is in control off that screen (`content.starter.stats`). `content_fields` flattens a table
    field, so the leaves are `stats.hp` and so on.
- **The list** (`starter_questions`, only when a pack declares a starter; stock Digimon made starters by an override
  are not listed yet): Jijimon's second question runs as stock; when his answer lands (state 8 or 9, before the
  original writes pstat 0xFE) the list opens on that answer's Digimon (Agumon for 0, Gabumon for 1), then pack
  starters by key, six rows (1.5's four starters and the two stock ones show at once), scrolling past six. While it is open the original is not called and the state waits. X on
  Agumon or Gabumon sets state 8 or 9; on a pack starter it binds the key (`dw_content_bind_key`), chooses it and
  keeps the answer's state, so pstat 0xFE stays Jijimon's answer; the original then runs and the scene goes on. The
  answered selection's box stays open (state 8/9's next dialogue reuses it: closing it stalled the scene), so the list
  is drawn over it, nearer in the ordering table: `renderBorderBox` (screen coordinates) and names put in the text
  area in two columns of three (u 0 and 128, v 0xC0-0xE3: the area's bottom rows did not draw) with `drawString` and drawn with `renderString` (from the screen's centre), the cursor row in colour
  3. `STARTER_STATE` +0 pending, +1 value, +2 open, +3 cursor, +4 top row, +6 the answer's state, +7 answered (it does not reopen).
- **Debug:** `content slot starter <key>` binds and chooses at the next VBlank; `slot starter off` clears.
- **Tests** (`tools/verify_starters.py`, new games on blank cards, one folder per launch): `stock` (no pack: Agumon
  and Gabumon with stock moves, the hooks fired, no `content.starter` counter) [run 2026-11-30, port 17750];
  `forced` (a scratch pack's starter chosen at Jijimon's second selection: its value, raised, Agumon not; `moves[0]`
  0x30 and its move learned, Spit Fire not; stats 111/222/33/44/55/66 and lifetime 500) [run 2026-11-30, port 17800].
  `continue_after_choice` (a choice left pending in RAM before CONTINUE: the save's Agumon, nothing applied) [run
  2026-11-30, port 17830]; `stale_choice` (a pending value bound to nothing: Agumon, `content.starter.stale` 1) [run
  2026-11-30, port 17810]; `no_lifespan_no_write` (a starter with no lifespan under Longer life at 720 hours: 720; its
  first move in slot 0) [run 2026-11-30, port 17850]; `stock` again after these [run 2026-11-30, port 17860].
  `chooser` (the converted 1.5 pack: the list opens on Agumon with Agumon, Gabumon, guilmon, renamon, veemon, wormmon;
  four Downs and X start the game with Veemon, Spit Fire in slot 0) [run 2026-11-30, port 17900]; `many_starters`
  (nine starters: the list scrolls, the ninth is chosen) [run 2026-11-30, port 17890]; `forced` and `stock` again
  with the list in place [run 2026-11-30, ports 17910, 17920]. `save` (the starter's new game saved with Save Anywhere,
  relaunched and continued: bound anew, the same `moves[0]`, learned moves, stats and lifetime) [run 2026-11-30, port
  17930].

#### Part 4 Phase B: eggs

- **What.** `content/content_egg.{h,cpp}`: a rebirth can hatch a pack Digimon marked `egg` (CONTENT.md), beside the
  four stock eggs. The arena's `EGG_STATE` (+0 forced, +1 forced index, +2 pending, +3 the baby's value, +4 its shape;
  +5-7 the egg box) holds the pick, so savestates carry it.
- **The pick** (GAME.md 8.8: a natural death opens the egg box; out of lives `DOOA_getSequenceState` picks
  `rand() % 4`; both then hatch `REINCARNATE_BABY_TYPE[eggSlot]`). `eggSlot` stays an egg shape (0-3) for the visuals.
  Egg `index` (0-3 the stock eggs, then the pack eggs by key): a stock egg sets `eggSlot`; a pack egg binds its key
  (`dw_content_bind_key`), is held until its rebirth has run (`scan_refs` counts `EGG_STATE` +3 while +2 is 1; a +1
  reference covers the frames before the next sweep), writes its value into its shape's row of the table (the other
  rows stock) and sets `eggSlot` to its shape. A key that cannot be bound, or an index past the list, leaves the stock
  pick (`content.egg.stale`, ERROR line). The indices are bytes: past 252 pack eggs the rest are not eggs (ERROR line).
  The out-of-lives draw over all eggs counts `content.egg.drawn`. A savestate made with other packs clears
  `EGG_STATE` and `STARTER_STATE` and puts the table back to stock (`content_egg_reset`, from `content_savestate`), and
  the box hooks drop a box state whose cursor or window falls outside this session's list.
- **Hooks** (guard words checked unique over every `*_REL.BIN` at their addresses; no patch in the overlays):
  - `egg_random` (`DOOA_getSequenceState`, DOOA_REL 0x80084810): only its first call (`isInitialized` 0, the
    rebirth's start, after any egg box and before `loadVLALL`, the first of the three table reads) runs our code,
    after the original: a forced egg (`content slot egg <key>`) is applied, else out of lives with pack eggs one more
    guest `rand()` picks among all eggs. With no pack egg nothing is drawn or written. The ~180 frame queries decline;
  - `egg_rebirth` (wrap of `initializeReincarnatedPartner` 0x800A5198, which holds dw.core's RAISE retargets and the
    longer-life patch, allow-listed): after the original, a picked pack baby gets `setReincarnateStats` as a guest call
    with its `stats` leaves or Botamon's 90/110/10/11/9/10 (the natural-death inheritance and `IS_NATURAL_DEATH` stay
    stock's), its `lifespan` when given, and its slot reference back; then the table is put back to stock,
    compare-and-write on every rebirth (a no-op on stock; it heals a table a foreign savestate brought);
  - `egg_open`, `egg_input`, `egg_icons` (the three DOO2 egg-box functions): the egg box, below.
- **The lifespan, again after the sequence.** The death sequence's end writes `remainingLifetime` 360 after the rebirth
  (GAME.md 8.8), so `egg_rebirth` leaves `EGG_STATE` +2 = 2 when it wrote a lifespan, and `content_egg_vblank` (from
  `content_vblank`, beside the starters') writes it again once the partner is out of dying states 8 and 14 and the
  field is free (game state 0, script idle, tamer state 0), if the partner is still that baby. No hook on the two
  dying ticks; the stock 360 stands from the sequence's end until control returns after the naming.
- **The egg box** (only with pack eggs; with none the three hooks decline and the box is stock's). `egg_open` wraps
  `DOO2_openEggBox` (0x8007189C: eggSlot 0, box 3 made) and starts the list on egg 0 (`EGG_STATE` +5 = 1, cursor +6,
  window top +7). `egg_input` replaces `DOO2_tickEggInput` (0x80071934) while +5 is set: stock's sparkle and box-gone
  checks, then Left and Right (the CHANGED word 0x80134EEC) move over all `4 + N` eggs with wrap and `playSound(0,2)`,
  the window of four follows the cursor, eggSlot follows the cursor's shape (the sparkle and the hatch draw it); X (an
  edge in the CHANGED word, as stock's, so an X held while the box opened does not pick) runs
  `apply_pick`, closes box 3 to the RECT at 0x80134BA4 (`removeAnimatedUIBox`) with `playSound(0,3)`, and +5 = 2 waits
  for the box to go, then returns 1 as stock. `egg_icons` replaces `DOO2_renderEggIcons` (0x800708B0): the window's
  four eggs through stock's icon sprite (0x80071A9C; u from `EGG_ICONS[shape]`, CLUT row 492 + shape), the cursor
  sprite (0x80071AC0) on the picked one, and the picked egg's Digimon named under the icons (text area v 0xC0,
  `renderString` at 100,111), since two eggs can share a shape. Wrapping from the first egg to the last puts the
  window on the last four.
- **The generator:** `gen_content_core.check_hooked` honours `check_mod_collisions.ALLOW`'s dw.core wraps, one list for
  both tools (the starter wraps of Phase A had made the next regeneration fail).
- **Tests** (`tools/verify_eggs.py`, the seed CONTINUEd, a savestate kept on the field; a mode stops once the
  rebirth's partner is made, before the naming): `stock` (both routes: Poyomon from the box's third egg with its
  rebirth stats, a stock baby out of lives; the table stock after) [run 2026-12-01, port 18150]; `forced` (a scratch
  pack's egg of shape 2 forced: its value hatches, drawn as egg 2, its stats with the inheritance, lifetime 400, the
  table stock after) [run 2026-12-01, port 18170]; `random` (out of lives with pack eggs, three draws: each a valid egg
  drawn as its shape, the table stock after; that run drew only stock eggs: 15, 1, 1) [run 2026-12-01, port 18180];
  `stale_egg` (an index past the list: a stock baby, `content.egg.stale` 1) [run 2026-12-01, port 18190]; `no_stats`
  (an egg with no stats or lifespan under Longer life at 720: Botamon's stats, 720 hours) [run 2026-12-01, port 18200];
  `stock` again [run 2026-12-01, port 18210]; `box` (the converted 1.5 pack, a natural death: the box opens on egg 0,
  Left wraps to pabumon 7 and the window to 4, Left again is leafmon 6 with eggSlot 0, X hatches Leafmon 180; the
  screenshot shows the four pack eggs, the cursor on the third and "Leafmon" under them) [run 2026-12-01, port 18240];
  `stock` and `forced` again [run 2026-12-01, port 18240]; `save` (egg1 forced and hatched, the naming's choices
  answered "I'll keep his name", Save Anywhere, a new session CONTINUEs: egg1 again and raised, the same stats, lifetime
  400 before and after; before the vblank write it read 360 on the field) [run 2026-12-01, ports 18280, 18290];
  `other_packs` (a savestate whose registry hash names another pack set, taken with the box open on egg 6, a pick
  pending and the table changed: refilled, `EGG_STATE` zero, the table stock) [run 2026-12-01, port 18400]. After the
  final review's fixes every mode, `verify_starters stock` and `verify_content model_partner` again
  [run 2026-12-01, ports 18410-18500].

#### Part 4 Phase C: egg looks of their own

- **What.** `[egg] texture` and `[egg] icon` (CONTENT.md): a pack egg's 3D egg art and palette, and its box icon. Both
  are small 4-bit TIMs, checked at load by `content_tim4_problem` (`content_icons.cpp`, the chart icon's check made
  generic: one 16-colour CLUT row, w x h pixels) from `content_registry.cpp`'s asset check, files only (the schema
  refuses a `stock:` key where an asset field has no stock type). Read once at activation (`content_egg_activate`,
  from `content_asset_folder(.., "egg")`, so an override's own folder), host side, per pack egg. An `[override]`'s
  `egg = { texture/icon = ... }` is one leaf (`egg` is a bool-or-table field), so the override loop checks its two
  files itself, in the overriding pack's folder.
- **No new hook.** `ov_icons` draws an icon egg from its VRAM slot: slot s = its index mod 4, pixels (576 + 8s, 336)
  8 x 32 and CLUT (608, 336 + s) written with `psx_mod_vram_write` every frame it is drawn, the sprite at u 32s, v 80,
  cx 608, cy 336 + s of the same tpage (576, 256); stock eggs get stock's u, v 0, cx 128, cy 492 + shape, and v and cx
  are put back to stock's after every call. The slots sit in the block x 576-650, y 256-435 the chart already uses as the
  menu's scratch (3.6, the chart's icon block); during the rebirth TAMA itself fills y 256-335, and 1.5's own TAMA.TIM reaches y 399.
  `ov_random`, at the rebirth's start (both routes; the pick final; TAMA.TIM loaded in the dissolve before), writes the
  picked pack egg's texture over TAMA's art (576, 256) 24 x 80 and its shape's CLUT row (128, 488 + shape): nothing in
  DOO2 or DOOA writes there again before the hatch, and the next rebirth reloads TAMA.TIM. `apply_pick` keeps the pack
  egg's index + 1 in `EGG_STATE` +8 for it (a savestate between the box and the rebirth keeps it; 0, as a state from
  before Phase C holds, is none).
- **Tint** is not a field: 1.5's eight tints are all neutral, and a palette recolours fully.
- **Tests:** `test_content_check.Egg` (each field alone and both; wrong size, two CLUT rows, truncated, a stock key, a
  missing file refused with the reason); `Dw15Convert.test_egg_looks_written`; `verify_eggs.py looks` (the test
  pack's egg1 with a texture the test makes, forced: 60 frames into the rebirth TAMA's art and CLUT row 490 are it, and
  380 frames later, the egg on screen, the CLUT still is; screenshots of the banded egg and of the field after) and
  `box` (the converted pack: leafmon's icon in slot 2 with its CLUT; a mixed window of three stock eggs and chicomon,
  each its own icon; chicomon hatched with its egg_texture.tim in TAMA's art and CLUT row 489) [run 2026-12-01, port
  18530]; `stock` and `forced` again [run 2026-12-01, port 18550]. After the final review: `test_override_egg_icon_checked`;
  `looks_lives` (as `looks`, out of lives, no box: the same VRAM reads, the banded egg on screen) [run 2026-12-01, port
  18720]; every mode again [run 2026-12-01, ports 18730-18840].

#### Part 5 Phase A: Jijimon's house, the guide

- **What.** The package `dw.house` (feature `house`, on by default, `conflicts` with 1.5's feature `dw15`; generator
  `tools/gen_house.py`, plugin `dw_house.cpp`) puts an evolution guide in Botamon's spot in Jijimon's house (the small
  house, row 218, and the grown house's back room, 206). Spec: `docs/superpowers/specs/2026-12-01-house-guide-transport-
  design.md`.
- **Trampolines.** The package's three patches are each house row's MAPHEAD `FB` script operand (178 -> 237, 165 ->
  238, 166 -> 239). The plugin filters `getScript` (0x80106218, as `dw_newmaps.c` did until Part 8 Phase B, under its own plugin name) and
  serves those ids: a section table with every stock section id (`dw_house_sections.inc`, read from the disc by the
  generator), each body `JUMP_TO_FILE <stock script> <section>`, so no stock bytecode is copied or moved (GAME.md
  4.11). In 237 and 239 the Botamon record's section (7, 5) is the guide's menu instead.
- **The menu**: `1B <his scriptId>`, a greeting, a three-row `SET_SELECTION`: "How will my partner evolve?" is
  `JUMP_TO_FILE 240 0`, "Any tips?" `JUMP_TO_FILE <stock> <his scriptId>` (his own talk), "Bye." ends; Triangle is Bye.
- **The advice** is script 240, built at every load (an active 240 is rebuilt too): `dw_evo_model` (the chooser the
  game runs) with evoguide's hidden rule; the partner's level, each target's groups met of 4 and each group's need
  against the partner's value, the timer and the pick; an Ultimate, no targets and a Fresh have their own lines. Text:
  fullwidth Shift-JIS for the font's glyphs, "of" for the missing slash, a doubled space after `.` `:` `!` `?` `,`;
  word-wrapped by the glyph widths into rows of at most 236 px, three rows a box; past 0x4000 - 0x600 B of script a
  last box says there are more.
- **The guide's species**: the first Digimon by key with `guide = true`, found at activation (`dw_content.cpp`
  `g_guide_key`). At each map load (`ov_map_loaded`, before the row section's setup ops) in row 218 with script 237 or
  row 206 with 239, the key is bound (slots rotate) and `content_assets_house_place(1, value)` maps Botamon's type in
  the records and in `scriptLoadModel`, `scriptSetDigimon` and `scriptUnloadModel` (a new override, guard words
  27BDFFE8 AFBF0010 00003021 00001821), kept apart from the debug place; elsewhere it is cleared. The converter (v7)
  marks 1.5's 240. Not driven by a test: the Airdramon scene with a pack guide (its story conditions); its
  `UNLOAD_DIGIMON 1` takes the same override as the load and set.
- **Tests** (`tools/verify_house.py`): `trampolines` and `off` (every reachable stock talk, the stock script active,
  the first boxes equal, the exit cell; Jijimon in the grown house's front room is skipped: the harness cannot walk
  into him there, and his talk ran through its trampoline when walked up to); `guide` (greeting, menu, advice is 240,
  tips are the stock script, Bye ends, both rooms); `advice` (read from script 240's bytecode; a Rookie, a Champion and
  an Ultimate; each of evoguide's targets has its met count; the pick); `renamon` (the 1.5 pack's Renamon is the guide
  in both rooms: a pack slot, his model loaded, his menu, his advice; 83,912 B of heap free in 218). [run 2026-12-01,
  ports 19070-19270.]


#### Part 5 Phase B: Biyomon's transport

- **What.** Biyomon (the NPC Biyomon, species 163, scriptId 9) stands in the small house (row 218, slot 4, at (850,
  0, 150), 1.5's spot) and the grown house's front room (row 205, slot 3, at (260, 0, 380)), and offers Birdramon's
  flights once he has joined the city (trigger 221) and Whamon's two trips once Whamon has (224).
- **No map file is patched.** `dw_house_map_loaded()`, called first in `dw_content.cpp`'s `loadMapCollisionData`
  override (the hook's one owner; before the content system's own guard, so it runs whatever its state), writes her
  slot whole in those rows when their served script is bound: the `MapDigimonEntity` and the `NPCEntity` record
  fields `loadMapDigimon` fills (GAME.md 4.11), the stock NPC defaults with her species, place, turn and scriptId. The
  served scripts' arrival (FE) runs `LOAD_DIGIMON 163`, `SET_DIGIMON 163 <slot> 0`, then the stock arrival's
  trampoline. Models: ROOM08 Jijimon, Tokomon, the guide, Biyomon; ROOM10 Jijimon, Angemon once recruited, Tokomon,
  Biyomon (4 at most each). Free heap measured with her: 67,064 B in 218 with Botamon, 52,464 B with 1.5's Renamon as the guide; 43,616 B in 205 with Angemon placed (all four models).
- **Her talk** (section 9 of 237 and 238, not a stock id there): greeting, `SET_SELECTION` Fly like Birdramon / Sail
  like Whamon / Never mind (Triangle: Never mind). Fly: `IF trigger 221 clear` -> her line; else `SET_PSTAT 254 9`,
  `CALL_ROUTINE 10`, Birdramon's routine at his prices. Sail: `IF trigger 224 clear` -> her line; else Factorial Town
  (`WARP_TO 152 1 255`) / Secret Beach Cave (`WARP_TO 142 2 61`) / Never mind, Whamon's own warps.
- **The flight's goodbye.** Two guarded MAPHEAD patches (`tools/gen_house.py`, which checks the stock entry, the stock
  body's bytes and the tail's zeros on the disc): 0x4E3's table entry (0x45A) 0x603E -> 0x611A, and a 48 B body at
  0x611A (past the glade's 0x6070 and the factory's 0x6084-0x6119, inside the 0x61A8 buffer): `IF pstat 254 == 9` ->
  `1B 09`, "Off we go!", `58 F7`, `FE 00`; else `JUMP_TO 0x603E`, the stock body untouched. Birdramon's own flights
  (pstat 254 = 5) take that jump.
- **Tests** (`tools/verify_house.py biyomon`): placed in both rows (type, scriptId, spot, model loaded, on screen);
  with 221 and 224 clear, Fly and Sail give her lines (owner 9) and nothing moves or is paid; with 221 set, Fly from
  row 205 runs routine 10, the speakers after it are hers (9), it lands on GCAN03 and takes 1,000 bits; the running
  MAPHEAD buffer holds the repointed entry, our body's IF and jump, and the intact stock body (Birdramon's own talk is
  not driven: his house's record stands where the harness cannot walk into him); with 224 set, Sail -> Factorial Town
  lands on row 152, Secret Beach Cave on row 142; a flight from row 218 too; her slot planted with garbage before each entry comes back whole (waypoint (10, 0, 0): the frames AI step 0 waits, as every stock house record). [run 2026-12-02, ports 19470-19720.]

#### Part 6 Phase A: 1.5 save conversion

- **What.** Every save on `saves/dw15/card1.mcd` and `card2.mcd` becomes a save of the 1.5 Digimon pack on the stock
  card of the same number, in its first free slot, with its content record entry, as the save layer would have
  written it (`docs/superpowers/specs/2026-12-02-dw15-saves-retire-design.md`; the rules field by field: GAME.md 9.6
  and the header of `content/dw15_saves.h`). The 1.5 cards are only read. Nothing to run: it happens at start-up with
  the 1.5 Digimon toggle on.
- **The core** (`content/dw15_saves.{h,cpp}`, host code, no guest memory): `dw15_saves_convert` (card bytes in, card
  bytes, record entries and report lines out) and `dw15_saves_run` (both cards: per card the record entries first,
  then the stock card's `.bak` once, never overwritten, then the card, then the marker `saves/dw15/converted.toml`;
  the report appended to `saves/dw15/conversion-report.txt`). A converted save is marked by (card, slot, checksum,
  payload hash), so a 1.5 save played again since converts again into a new slot; a start cut short after the card
  write finds its own output on the card (same checksum and hash) and only marks it. A save with neither payload copy
  whole, or no free slot, is reported every start and never marked. An unreadable marker or record converts nothing.
- **Its inputs.** `ids.toml` in the generated pack (1.5 converter v9): per converted 1.5 id its key, level and 16
  move ids, so no 1.5 image is needed once 1.5 retires. The stock species' move lists come from the disc catalog
  (`StockCatalog.digimon_moves`); without a disc nothing converts. Stand-ins are fixed by level (`dw15_stand_in`),
  not the live save layer's most-moves-shared pick: a load only requires the card to hold the record's stand-in.
- **Shared with the save layer** (`content/content_record.h`): `content_payload_hash`, `content_payload_checksum`,
  `content_fnv` and `content_file_replace`; `content_saves.cpp`'s `payload_hash` now copies the payload out of guest
  memory and calls the shared one.
- **At start-up** (`dw_content.cpp` `convert_dw15_saves`): at the first VBlank card 1 has a file (activation precedes
  the cards' init), when the registry holds pack `dw15` with an `ids.toml`, on the emulation thread before the game
  reads a card. Each live card is read and written whole (`memcard_export_raw`, `memcard_import_raw` +
  `memcard_flush`); the record path is the save layer's (`content_saves_record_path`). The lines go to the plan log
  ("1.5 saves: ...") and `content save converted`; an OSD line says when something converted.
- **Rulings.** No Gem refund: 1.5 prices item 127 at 0 bits (GAME.md 9.6); the count stays in the marker, and Part 7
  Phase C hands the Gems back as an item (see "Part 7 Phase C" below).
  The dormant state migration of 1.5's feature `dw15` came with Phase B (in Phase A the package still existed, so its selection
  ran 1.5 and `dw.content` was inert): see "Part 6 Phase B: retiring 1.5" below.
- **Tests.** `tools/test_dw15_saves.py` (offline, `content_check convert-saves`): every rule's report line, both
  copies and the checksum, the record entry against the Python twin of the payload hash, the card's move slots inside
  the stand-in's list, the bag after the Gems, the roster bank and `RS` hash, the marker, a second run, a changed
  save, a stock save untouched with the `.bak`, a full card, copy 0 broken, both broken. `tools/verify_dw15_saves.py`
  (in the game): conversion at start-up, CONTINUE into the slot it went to, money, bag, partner key and raised keys,
  a save through the field menu, a second start converting nothing and loading again, and the refusal without the
  toggle. [run 2026-12-02: `test_dw15_saves.py` 96 checks; `verify_dw15_saves.py` real-veemon and onto-seed (all four
  stages, slot 2 beside the seed's save, the `.bak` equal to the seed card), gemtech, s197, 68: 70 checks, ports
  19840-19856. After the final review's fixes: 107 offline checks (a stale RS block left as it is, a repeated failure
  not written twice) and 78 in game, 68-roster bringing Gotsumon back from the converted block, ports 19860-19873.]

#### Part 6 Phase B: retiring 1.5

- **What.** The standalone Digimon World 1.5 edition is gone (4.4 lists everything removed); the 1.5 Digimon toggle, its
  converter and Phase A's save converter stay. Nothing a player ticks gives them 1.5's game any more.
- **The BPS.** `digimon_world_1_5_test1.bps` and the two OFL licences moved to
  `mods/preloaded/packages/dw.dw15digimon/1.0.0/`, the `[[disc_delta]]` under a hidden, never-enabled feature
  `dw15-patch` (`gen_content_core.py` writes it). A `disc_delta` patches the played disc while its feature is on, so a
  feature that is never on never does; `dw15_prepare.cpp` opens the delta by name through
  `mod_runtime_open_patched_disc("dw.dw15digimon", "dw15-patch", ...)` whatever the state. With the toggle off the
  package has no enabled feature, so it stays out of the plan; with the toggle on the game runs the stock executable
  (the plan text lists `dw15-patch=disabled`, so toggle-on savestates from before the update no longer match). `verify_setup_package.py`'s `MOD_PAYLOADS`
  and `verify_disc_patches.py` follow the files with the same hashes.
- **Shared code lost its 1.5 branch** (`dw_market.c`, `dw_roster.c`, `dw_roster_saves.c`, `dw_newmaps.c`,
  `dw_evoguide.c`, `dw_content.cpp`'s `dw15_live` gate): the stock game runs the same code as before. The
  generators (`gen_newmap.py`, `gen_factory.py`, `gen_market.py`, `gen_roster_mod.py`) no longer keep a 1.5 block
  below a marker; manifests change only through them.
- **Migration** (`dw_content.cpp` `retire_dw15`, 4.4). A `state.toml` enabling 1.5's feature `dw15`, with no
  `<mods root>/dw15-retired.txt`, turns the toggle on once for the next start (so Phase A converts the 1.5 saves) and
  writes the marker, which holds the whole message; the screen shows a 60-character line, the log the full text. If the
  toggle was already on only the marker is written. The 1.5 package's entry stays in `state.toml`, dormant: the runtime
  keeps an unknown package's selection verbatim and logs "mod selection kept but inactive". A failure before the toggle is
  saved is logged and changes nothing (no marker, so the next start tries again). If only the marker write fails, the
  toggle stays on without a marker; the next start takes the "already on" path and writes it. Test:
  `tools/verify_dw15.py retired` (4 cases).
- **A stale `dw.1_5` after an update.** Updating by extracting the setup zip over an old install leaves
  `mods/preloaded/packages/dw.1_5/` behind, and the player's rebuild stages it into `mods/bundled` again; live, its
  conflicts would drop `dw.core` (no `dw.content`, no migration) and 1.5 would run on the stock cards (the old
  manifest's plugin `dw.dw15` is gone, so in fact the commit refuses to launch). `CMakeLists.txt` defines
  `PSX_MOD_DISABLED_PACKAGES="dw.1_5"`, the runtime's trusted-title policy (`mod_runtime.cpp` passes it to
  `ModPackageManager::set_disabled_packages`): `scan_root` skips the id before it enters the catalog, from either root,
  so nothing resolves or conflicts with it, and its `state.toml` selection stays as written, dormant, for
  `retire_dw15`. The folder itself stays on disk (harmless). Test: `tools/verify_dw15.py stale_package` (the old
  package from git `c367b23` in `<build>/mods/bundled`, the owner's real `state.toml`: dormant line, the same
  `mod_plan` as without the folder, the migration runs).
- **Test tools.** `check_dw15_compat.py`, the 1.5 generators and verifiers and `make_dw15_fixtures.py` are deleted
  (4.4), the `--dw15` modes of `verify_bugfixes.py`, `verify_chart.py`, `verify_cups.py`, `verify_evoguide.py`,
  `verify_factory.py`, `verify_market.py`, `verify_newmap.py`, `verify_roster_*.py`, `verify_smooth60.py` and
  `verify_versus.py` with them, and `with_dw15` from `verify_dw15.py`. `tools/dw15_image.py` holds the 1.5 image helpers
  the kept tools still use. `verify_dw15.py toggle` no longer needs a baseline build (below).
#### Part 7 Phase A: items exist

- **What.** A pack's `items/<name>/item.toml` loads, takes a slot in 128-254, is drawn in the bag, the lists and the
  boxes with its name, icon and description, sells, and is saved (CONTENT.md "Items"; spec
  `docs/superpowers/specs/2026-12-02-items-from-files-design.md`; the decomp facts are GAME.md 17.1-17.6). It cannot be
  used, found or bought: Phases B and C. Code: `content/content_items.{h,cpp}`; the schema's `item` type
  (`content_schema.cpp`, `check_item` in `content_registry.cpp`); the record's `items` and the save hooks
  (`content_record.*`, `content_saves.cpp`); the generator side in `tools/gen_content_core.py`.
- **The relocation** (`gen_content_core.py`). `ITEM_PARA` (`0x801269DC`), `ITEM_DESCS` (`0x801279DC`), `ITEM_CLUT_DATA`
  (`0x80127BDC`) and `ITEM_FUNCTIONS` (`0x80127C88`) became 255-row arena copies, every reader retargeted by the census
  (39 sites: 38 retargeted, 31 of them `ITEM_PARA`'s, by field offset; the table is in GAME.md 17.3); `EVOLUTION_ITEM_TARGET`
  (`0x80127C5C`) stays on the stock bytes. The one site left on the stock bytes is the kept alias
  `0x800A745C` in `partnerWillRefuseItem` (`ITEM_CLUT_DATA` + 0x39 + id - 0x80, which lands in `EVOLUTION_ITEM_TARGET`):
  `SITE_KEEP`, which `retarget()` skips and the build and the exclusion dry run share, with the target asserted at exactly
  `0x80127C15` and its lo kept out of the generator's "done" set, so a patched lui feeding it fails the stray check.
  The generator also stops on any word of the executable or an overlay inside 0x801269DC-0x80127E88, on `gp` +- 0x8000
  reaching it (`gp` is `0x8013BB2C`, loaded by `__start`'s `lui`/`lw`), on a patch or cheat that writes there
  (`item_writes`), and on a site inside `handleDoubleFloppy` or `itemKeeperFillItemList`. Four tables share one `%hi`
  window (`0x9F023300-0x9F025BDB`), asserted. `content_items_fill` (called from `fill()` after the `EXE_TABLE` copies; its
  zero loop stops at `REGISTRY_HASH`, so these blocks are cleared only there) copies rows 0-127 of each table and writes
  rows 128-254 as empty items: a zero `ITEM_PARA` row with the gate 0xFF, `ITEM_DESCS` at the slot's own text row,
  `ITEM_CLUT_DATA` 0, `ITEM_FUNCTIONS` `CONTENT_ITEM_HANDLER` (`handleDoubleFloppy`, `0x800C4950`).
- **The arena** (`CONTENT_ARENA_SIZE` stays `0x28000`: a new size would reject every savestate). Blocks appended after
  `EGG_STATE` in this order: `ITEM_PARA` 32 x 255 at `0x23300`, `ITEM_DESCS` 4 x 255 at `0x252E0`, `ITEM_CLUT` 1 x 255 at
  `0x256E0`, `ITEM_FUNCTIONS` 4 x 255 at `0x257E0`, `ITEM_SLOT_TABLE` 8 x 127 at `0x25BE0`, `ITEM_DESC_TEXT` 48 x 127 at
  `0x25FE0` (47 bytes of text and a NUL), `ITEMS_KEPT` 17 rows of 16 B (272 B) at `0x277B0`. The arena ends at `0x278C0`:
  1856 B left (`gen_content_core.py`'s report prints it; the layout is `content/dw_content_layout.inc`).
- **The slot table.** A `SlotTable` named "item" (`content_slots.h`) over values 128-254 (127 slots, 8-byte rows:
  entry index, refs, flags), entries the pack items in key order (so a key's entry index is stable for a session),
  `fill_item` writing a slot's rows (the name in 20 bytes at +0, `price` +0x14, `meritPrice` +0x18, the sort +0x1A with
  food as misc, the gate +0x1C (Phase A: always 0xFF; since Phase B: `use`'s), `droppable` +0x1D) and `scan_items`
  counting the places that name an item. The
  scan: the bag (`INVENTORY` `0x8013D474`, only `types[0..size)`), the item in hand (`TAMER_ITEM` `0x8013D4D0` +8), the 11
  `DROPPED_ITEMS` (`0x8013D4E0`, type at +8), the 8 chests (`CHEST_ARRAY` `0x80150F00`, +50), and the (id, count) pairs of
  the shop and Item Keeper lists (`ITEM_MENU_LEFT`/`ITEM_MENU_RIGHT`, not strict: scratch the next shop reuses), plus
  `SHOP_ITEM_TYPE` (`0x80134F78`) only while one of those boxes exists (it is never cleared after a sale). The sweep runs
  at every map load (`ov_map_loaded` calls `content_items_map_loaded`); binding is done by `content item give`, the
  save's restore (`content_items_restore`) and `content slot bind <key>`. Exhaustion is `slot_bind`'s ERROR and
  `content.slot.exhausted`. Phase C also scans the 255-row `DIGIMON_DATA` `dropItem` (+0x21) bytes. Not scanned: `favorite_food` (a pack
  item key there stays "not applied") and pstats a script holds an item in (no path puts a pack id there).
- **The overrides** (all in `content_items.cpp`'s constructor, each guarded by the function's first four words;
  `check_hooked` reads each address from a `#define`):

  | Name | Function | Kind | Does |
  |---|---|---|---|
  | `dw.content:item_use` | `handleDoubleFloppy` `0x800C4950` | declining, credit 0 | ids 0-127 decline (stock body); ids >= 128 are claimed (Phase A: only logged once a key; since Phase B: logged once a key, and the item's effects run) |
  | `dw.content:item_keeper` | `itemKeeperFillItemList` `0x80107444` | call-original, `FO_CREDIT_SELF` | after the stock fill, clears the 0x80 move flag of every right-pane entry 128-254 |
  | `dw.content:item_icon` | `setItemTexture` `0x800E5DFC` | declining, credit 0 | ids 0-127 decline; 128-254 write the prim's UVs, CLUT and tpage for the borrowed cell and record the prim |
  | `dw.content:item_icon_ot` | `GsDrawOt` `0x80098808` | call-original, `FO_CREDIT_SELF` | splices the recorded prims, then runs the original |

  Only `item_icon` has a core word inside its function (the `ITEM_CLUT_DATA` retarget at `0x800E5E80`/`0x800E5E84`, which
  declining keeps running in the stock body), so it has the one `ALLOW` entry, `("function override
  dw.content:item_icon", "dw.core")` in `tools/check_mod_collisions.py`; `item_use` and `item_keeper` hold no core word
  (the census asserts it), so THE INVARIANT needs no entry. `item_use` is registered and guarded in every run
  (`verify_items.py give`). Phase A: no mode makes the game call it with a pack id, as the gate 0xFF stops every menu
  path first; since Phase B: the gate is `use`'s, and `verify_item_effects.py` calls it through the bag and the battle
  box.
  `item_keeper` runs always, with or without packs, so an id over 127 that reached the bag from any source cannot be
  deposited.
- **The icon block** (GAME.md 17.2 is the survey and the ruling). At activation, once the arena is allocated,
  `content_items_icons_activate` calls `psx_mod_alloc_gpu_dma_memory(56328, 32)` in every session, with packs or not, so
  savestates of both kinds have one layout, and reads ITEM.TIM through `psx_mod_read_disc_file("\ETCDAT\ITEM.TIM")` for
  the 32 + 128 bytes of the borrowed cell and CLUT row that each restore uploads (it checks the TIM's CLUT at (224, 488),
  its 256 x 128 size and 4-bit depth, else logs `ITEM.TIM unreadable: pack item icons are not drawn`). The block: the
  frame's list (a count, a half selector, 256 records of (prim, value)), then two halves of 64 icons' nodes, one half per
  splice pass (double-buffered). An icon's three nodes: load (GP0 0xA0 of the cell, of the CLUT row, then 0x01), the
  POLY_FT4's 9 words, restore (the same two uploads of ITEM.TIM's words). Uploads never share a node with the draw: the
  widescreen pre-pass stops reading a node at its first 0xA0-0xBF word (`gpu_ws_prepass_linked_list`). Borrowed cell and
  row: Giga Hand's (item 125), VRAM cell (372, 112), CLUT row (224, 492). `item_icon`'s list holds 256 prims; the splice
  draws 64 and leaves the rest length 0 (nothing drawn, logged once), as it does a prim of an unbound value or a file that
  broke since loading (icons are read once per key, host side, `content_icon_problem`-checked at load). Past 256 prims a
  frame, or with no block, `item_icon` zeroes the prim's tag length itself (both callers run `SetPolyFT4` before it and
  `AddPrim` keeps the length), so nothing is drawn rather than the borrowed cell (logged once). The restore uploads the
  disc's words, not live VRAM's, so a texture mod's change to Giga Hand's cell is undone in a frame that draws a pack
  icon. The list, the half
  selector and every node are guest memory, so savestates, rewind and the 60 fps redraw carry it. The core's manifest and
  the GPU DMA block changed, so savestates made before this phase are not offered.
- **Saves** (`content_saves.cpp`, `content_record.*`). `content_save_remap` (the `createSavegameChecksum` entry, on the
  staging copy `S0` `0x80131B2C`, before the checksum and the payload hash) calls `content_items_strip`: every bag stack
  of 128-254 becomes an empty slot as `removeItem` leaves one (type 0xFF, amount 0, name 0xFF), so the card holds stock items
  only, and each stack gives a line `"<bag slot> <key> <count>"` (a stack of 0, the pickup's room test, gives none; a count
  over 99 is 99). A value no entry binds is stripped too, with an ERROR and `content.save.item_unbound`. The lines go to
  the record entry's `items` (format 5; `CONTENT_RECORD_ITEMS_MAX` 128 an entry, caps 52 MiB and 32,768 values then: the
  worst full card was 51,358,567 B and 30,841 with a map line an entry, Part 8; 56 MiB and 36,864 since Part 8 Phase C, 57 MiB and 45,056 since Part 9 Phase B). At `loadSavegame` `content_load_restore` puts each line back with
  `content_items_restore` before the game copies the payload: onto the stack of that value if the bag has one (to at most
  99), else into the line's slot if it is free, else the first free slot below the bag's size, with the first name cell
  no slot uses. A line that cannot go in (an unknown key, a failed bind, no room, a stack past 99) never blocks the load: it
  is **kept**. Kept lines live in the arena block `ITEMS_KEPT` so savestates, rewind and a fresh launch carry them with
  the stamp: words 0-2 the stamp's words they are tied to (the entry's card, slot, checksum and payload hash), word 3 the
  count n, then n pairs of `{u8 index into the tied entry's items, u8 count still to put back}` (17 x 16 B holds 128
  pairs, `static_assert`ed). The next save carries them: the tied entry's lines by index with the remaining counts,
  after the bag's own lines, re-tied to the new save, so a line kept for want of room is carried by every save after it. Not
  tied (an older state, a new game): the stamped entry's lines whose key this session lacks are carried instead (the
  rule `raised` follows). Past 128 lines the oldest carried ones go (the end of the list), with an ERROR, the toast
  "Record full: the oldest kept pack items are dropped" and `content.save.items_over_limit`. If the tied entry is no
  longer in the record or its `.bak`, the lines are lost, with an ERROR, the toast "Kept pack items lost: their record
  entry is gone" and `content.save.items_lost`. An unreadable record still resolves them for its side file: the stamped entry is
  looked up in the `.bak`, or the other card's record read only, and its lines go into
  `<record>.slot<N>.toml`; unresolvable, the ERROR says how many are not in it and to keep the old record (the player is
  not to rename over it), the unreadable-record toast becomes "Record unreadable: keep it, kept pack items are in it",
  and `content.save.items_lost` counts them. (The host OSD shows one toast; an unreadable record's replaces the cap's.)
  The load's log line reads `loaded slot N (checksum
  X): ... M items (P in part; K lines kept); ...`; `content.save.items_kept` counts the kept ones.
- **Test builds** (`DW_TEST_HOOKS`; DEVELOPING.md): `content item give <key> <count 1-99>` (queued with the binds,
  made at the next VBlank; its result in `content slot log`) and `content item icon <key|stock>` (writes the borrowed cell
  and CLUT row with a pack icon or ITEM.TIM's words, for the field reference of `verify_items.py icon`). The shipped
  help line lists them only in a test build.
- **Tests.** `test_content_check.py` (the doc-coupled ones included): the item type's schema and a template item,
  loads and warnings, text limits in pixels, the icon check, an override refused, `sold_at` refused, folder budget, the
  item keys and the committed list, the record's items round trip and its worst card. `tools/verify_items.py` (in the game,
  `--build` and `--seed` absolute): `vram_survey` and `stock_probe` (17.1-17.2), `parity` (the relocation; its bag screenshot
  compare is masked outside the figures' boxes, about 90% of the frame), `give`, `release`, `exhaust`, `keeper`, `sell`,
  `icon`, `icon_battle` (each also with `--smooth60`, `--wide` for 16:9 native-wide, and `--renderer software`: the
  launcher's renderers and the display options the icon splice must hold under; `--smooth60` checks the in-between
  images, `render_pass_dump`, for a gem drawn as Giga Hand), `icon_savestate` (icons and their savestates; a state of
  another pack set keeps its stale value reserved), and the save modes `save_strip` (also `--roster`),
  `stock_load`, `missing_pack`, `carry`, `cap`, `side_file`. Neighbours that must still pass:
  `verify_content.py parity load slots_bind slots_free exhaust save_load stock_reads_card missing_pack
  raised_missing_pack versus` and the other verifiers the phase's final check lists. Known failures, at the base commit
  too and not this phase's: `verify_cups.py` stock (the losing-cup legs: schedule cursor row, Grade C registration) and
  `verify_starters.py stock` (the connection closes mid-object after the new game).
- **Not proven.** FISH's seven sites (static only); `item_use`'s claim (never called in Phase A; Phase B runs it); the
  close-up path where
  `renderOverworldItem` cuts the UVs to 15 x 15 (the splice's signature leaves u1-u3, v1-v3 unchecked, so it still applies);
  the icons on Vulkan (the runtime has `--renderer vulkan`, but the launcher does not offer it: `game.toml` has no
  `offer_vulkan`); the icons at the shipped internal resolution with Smooth 60 or 16:9 on (those runs set native, so a
  texel is a pixel); the "Kept pack items lost" toast and the no-block / past-256 transparent prims (no mode reaches
  them: a readable record whose tied entry rotated out of it and its `.bak`, a failed block allocation, 256 pack icons in
  a frame); the dropped-item, hand, chest and open-list references of the scan (decomp offsets
  only: `changeMap` clears dropped items before any sweep sees them); a `.bak` that resolves but cannot restore a line; one
  battle flake in `parity` (a 9999 heal in a scribbled battle failed once and passed on rerun, judged a battle-flow flake in
  older test code, not this diff).
- **Phase C entry (done in Phase C).** The slot scan now reads the Digimon rows' `drop_item`, the kept-items line has its
  toast and a pack shop's list is capped at 128 rows. Moot: `favorite_food` and script pstats (no Phase C path puts a pack
  id there). Still true: a savestate of another pack set leaves the
  values its guest memory still names reserved (`content_items_fill`, so they are stripped at the next save instead of
  turning into another item); they stay reserved until the next fill, one slot fewer each until a relaunch.

#### Part 7 Phase B: items do things

- **What.** A pack item's `use` and `[[effect]]` apply (effect vocabulary 1: `heal`, `cure`, `revive`, `stat`, `food`,
  `evolve`, `set_var`), the partner can refuse it, and items can be overridden, stock ones included (CONTENT.md "Items";
  spec `docs/superpowers/specs/2026-12-02-items-from-files-design.md` Phase B; plan
  `docs/superpowers/plans/2026-12-03-part7-phase-b-items-do-things.md`; the decomp facts are GAME.md 17.7-17.10). The
  `dw.core` manifest and the arena layout are unchanged.

  | File | Holds |
  |---|---|
  | `content/content_effects.{h,cpp}` | the vocabulary: `ItemEffect`, `content_effect_check` (the loader's check of one table) and `content_item_effects` (an entry's effects, overrides merged: what the game and `content_check` read) |
  | `content/content_items.{h,cpp}` | `fill_item`'s gate, `content_effects_run`, `content_items_refuse` and the `item_refuse` wrap, `stock_overrides` and the description block |
  | `content/content_registry.cpp` | `check_item` (the item rules on the merged fields, the warnings), `check_stock_item` (`use` narrowing, `icon` and `effect` warned), `effect_refs` (an evolve's `into` and `from` resolved) |
  | `content/content_stock.{h,cpp}` | `StockCatalog::item_gates`, the disc's `ITEM_PARA` +0x1C bytes (`content_stock_from_iso`) |
  | `content/content_schema.cpp`, `content/content_check.cpp` | the vocabulary text (`content_check schema item`); the `effects: <key>: ...` lines with the mod report, and the template item's heal |
  | `dw_content.cpp` | the mod report's stock item lines (`apply_overrides`); `dw_content_key_of`, the partner's key for `from` |
  | `packs/dw.test/items/*` | eleven effect items; the gem made inert (`use = "none"`) so Phase A's modes keep an item that does nothing |

- **The effect entry point.** `item_use` on `handleDoubleFloppy` stays the only one. It declines every id below 128
  (stock items, and `handleStatusItems(9)`'s own call of it) and, for an id of 128 or more, calls
  `content_effects_run(cpu, entry, GAME_STATE == 1)`; an unbound value is claimed and does nothing. No stock handler
  ever gets a pack id, since each misreads one (GAME.md 17.7). The effects run in file order as the stock handlers'
  arithmetic in C, with the guest calls through `Guest` (`addHealingParticleEffect`, `addEntityText`, `startAnimation`,
  `setFoodTimer`, `removeTamerItem`, `closeInventoryBoxes`, `tamerSetState`, `partnerSetState`). `BTL_healStatusEffect`
  and `BTL_removeDeathCountdown` are called only with `GAME_STATE` 1, the only time their overlay is resident. In battle
  `stat`, `food` and `evolve` are skipped (GAME.md 17.9). A failed effect logs `item <key>: effect <n> (<type>) not
  applied: <why>`, counts `content.item.effect_failed`, and the loop goes on. `content_item_effects` is read inside a
  try, so a throw logs an ERROR instead of unwinding through the guest call. `fill_item` writes `use`'s gate (field 0,
  battle 1, both 2, none 0xFF); `sort = "food"` stays 5, so a pack item never reaches fishing's readers (GAME.md 17.10).
- **The refusal wrap**, `dw.content:item_refuse` on `partnerWillRefuseItem` (`0x800A72B0`; call-original,
  `FO_CREDIT_SELF`). It reads `ITEM_SCOLD_FLAG` (`0x80134C59`), calls the original, and for a result of 0 with
  `TAMER_ITEM`'s type 128-254 asks `content_items_refuse`. A refusal sets `v0` to 1, writes the scold flag 2 back if it
  was 2 (the original spent the grace on the accept it undoes), and logs `refused <key>: <why>` once a key, the set
  cleared at every map load. The original's body holds `dw.core`'s words (the `DIGIMON_DATA` level tests and
  `RAISE_DATA` `favoriteFood`, retargeted to the arena) and `dw.vanilla.roster`'s branch at `0x800A7378` (it skips the
  level tests of 0x7D-0x7F). All of them run on every call, so THE INVARIANT has two `ALLOW` entries in
  `tools/check_mod_collisions.py`: `("function override dw.content:item_refuse", "dw.core")` and `("function override
  dw.content:item_refuse", "dw.vanilla.roster")`. Pack items get no discipline roll (a ruling: the stock roll covers
  ids below 0x26 only, and pack items are meant to be generous).
- **Evolve.** `evolve_refusal` decides in the wrap, in this order: the target is the partner; `from` lacks the partner's
  key (`dw_content_key_of`); with no `from`, the target's level is not the partner's + 1 (`DIGIMON_DATA` +0x1D from the
  arena; for a pack target not bound yet, its registry level through `dw_content_pack_info`, the byte its bind will
  write); and only when all of those pass, the bind (`dw_content_bind_key`), whose failure is the ERROR naming the item
  and the target. So a full slot table reports the level's reason first, and the handler's `evolve_target` reads back
  the value the wrap bound. The handler `content_slot_ref`s it as the pending `EVOLUTION_TARGET` (the sweep counts that
  word anyway), writes `EVOLUTION_TARGET` and `HAS_USED_EVOITEM` = 1, and makes `handleEvoItems`' four guest calls; the
  Evolution Item Fix and the roster's flag clear then run unchanged.
- **The hunger work in the handler.** `partnerHandleFoodFeed` returns at once for an id outside 0x26-0x46, 0x79 and
  0x7A, so it is not overridden. `content_effects_run` does its work (`hunger()`) once, after the loop, when any `food`
  had `hunger = true` and no `evolve` ran: two food effects get one hunger test, on their summed energy, as one feed
  makes one stock call. The handler runs before that stock call and reads the hungry bit and the energy live, and the
  stock call then returns early for the pack id, so nothing applies twice and no third wrap (nor `ALLOW` entry) is
  needed. The loader refuses a `food` beside an `evolve`; the `!evolved` test is the backstop that keeps an animation
  and `setFoodTimer` off a partner already set to evolve.
- **Stock item overrides.** The loader checks the table alone (`check_item`, no item-level rules) and then
  `check_stock_item`: `use` against `StockCatalog::item_gates` (no disc: refused), `icon` and `effect` warned as not
  applied. `content_items_fill` copies the stock rows, then `stock_overrides()` writes each accepted field over them
  (the sort as its real index, so food is 2). A description goes into a 128 x 48 B block that
  `content_items_icons_activate` allocates with `psx_mod_alloc_guest_memory` right after the arena, in every session,
  packs or not, and `ITEM_DESCS[id]` points at its row; the block is cleared at every fill. It is not in the arena,
  which keeps its 1856 B for Part 8 (Phase C used no arena bytes). The mod report (`apply_overrides`) lists `applied: <key>: <fields>` and
  `not applied: <key> icon|effect (...)`; with no stock catalog the table is `refused`.
- **Pack item overrides** are merged by `content_fields`, as a Digimon's are, and apply when the item is bound. The
  loader checks the merged item (`check_item` on the entry's fields with the table's over them), so the one-evolve,
  field-only and no-food-beside-evolve rules hold on what the fill reads; a table that breaks them is refused.
- **Savestates.** The description block changes the guest-memory layout, so a dev-build savestate made after Phase A and
  before this phase is listed but refused at load by the layout check (`Load failed slot N`, the reason only on stderr,
  no crash). States of the last release were already not offered (Phase A).
- **Tests.** `test_content_check.py`: each effect type, field and range; the unknown type and field messages; the
  item-level rules and warnings; the schema's vocabulary text; stock overrides (with the disc, each gate's widening and
  narrowing; without it, `use` refused); pack overrides on the merged item; the test pack's `effects:` lines.
  `tools/verify_item_effects.py` (in the game, a `DW_TEST_HOOKS` build, `--build` and `--seed` absolute; `--roster` adds
  the Expanded Roster): `gate`, `heal`, `cure`, `revive`, `stat`, `set_var`, `food`, `refuse`, `evolve` (a second
  session pins every Digimon slot with `content slot bind` for the failed bind) and `override`. The throwaway packs it
  needs (`dw.xvar`, `dw.xbun`, `dw.xsame`, `dw.xstock`, a pin pack of 75 Digimon) are written per run beside `dw.test`.
  Phase A's 17 `verify_items.py` modes passed on the effect code, and `parity`, `parity --roster`, `icon_savestate` and
  `verify_content.py slots_evolve` on the later tasks' code.
- **Not proven in a run.** Fishing (no tool drives it); `cure`'s particle on an injury alone, which a stock Bandage
  would not draw (source only, a known difference); the handler's failed-bind line and the hunger backstop after an
  evolve (no run reaches either: the wrap binds first, and the loader refuses food beside evolve).

#### Part 7 Phase C: players get items

- **What.** A pack item is sold at the stock shops (`sold_at`), in the merit shop (`merit_price`), dropped by Digimon
  (`drop_item` by key) and, as 1.5's Glimpup Gem, handed back to a converted save (CONTENT.md "Items"; GAME.md
  17.11-17.13; plan `docs/superpowers/plans/2026-12-04-part7-phase-c-players-get-them.md`). `raise.favorite_food` with a
  pack key stays "not applied yet": its x1.4/+2 bonus is in `handleFood`, which a pack food never runs. No new arena block
  (1856 B still free after `ITEMS_KEPT`, `CONTENT_ARENA_SIZE` 0x28000) and no manifest change (the hooks are
  found by `gen_content_core.py` and need no entry).
- **The two wraps** (`content/content_items.cpp`, registered in its constructor beside `item_keeper` and `item_refuse`;
  `gen_content_core.py` finds them there). Both are call-original and `FO_CREDIT_SELF`, and each has an `ALLOW` entry for
  `dw.core` in `tools/check_mod_collisions.py`, because dw.core retargets `ITEM_PARA` words inside the function:
  - `dw.content:shop_buy` on `shopFillBuyItemList` `0x800FA834`, guard `0x27BDFFD0 0xAFBF002C 0xAFB60028 0xAFB50024`;
    dw.core words at `0x800FA8F8`/`0x800FA8FC`.
  - `dw.content:shop_merit` on `shopFillMeritItemList` `0x801072C4`, guard `0x8F859440 0x3C018014 0x9026D4CE
    0x8CA40000`; dw.core words at `0x8010732C`/`0x80107330`.
  Each runs the original, then `pack_rows` appends: buy rows to `ITEM_MENU_LEFT`, merit rows to `ITEM_MENU_RIGHT`, in pack
  item key order, each item bound with `content_items_bind` and its price read from the bound arena row. `list_flag` is
  the stock buy rule (0 over the budget; with a free slot 1 unless a stack holds 99; without one 1 when a stack holds
  under 99), used for merit rows too, which is the stock merit rule plus 0 at a 99 stack (stock merit rows are not
  touched). A failed bind skips the row with `shop <key>: <item> not listed: <why>` (`merit shop: ...` for the merit
  list), once a launch (`slot_log_once`: the list fills at every opening). The list stops at 128 rows with
  one line. The flags are ORed into the return value. With no pack items, or
  `dw.content` inert, the wrap returns right after the original. A listed value is a non-strict reference through the list
  buffer until `destroyItemMenuBox`; a bought stack is a strict bag reference; sweeps run at map loads only, so an unbought
  value is freed at the next one.
- **Which shop.** `content_shop_key(row, pstat24)` maps the row (`CURRENT_SCREEN_ID`) and story value 24
  (`*SCRIPT_STATE_PTR + 345 + 24`) to a key of `content_stock_shops()`, the fixed table of seven; any other row gives "".
  `content_check stock-keys` prints it. The test build's `content shop key` verb prints the key.
- **Drops.** `plan_entry` takes the Digimon's key and binds a pack `drop_item` there, writing the value at +0x21 of the
  arena row; a failed bind writes 0xFF and logs `ERROR: <digimon>: drop_item <item> not bound, it drops nothing: <why>`.
  `scan_items` reads +0x21 of rows 0-179 and of every bound Digimon slot 180-254 (`content_slot_entry` non-null; a freed
  slot keeps a stale row and is skipped); the Digimon sweep runs first, so a pack Digimon's drop is freed in the same map
  load. It reads every stock row because the vanilla executable has no dropItem in 128-254 (GAME.md 17.12). Binding at the
  fill needs no battle hook: dw.core already retargets the end box's re-read. `content_registry.cpp` warns at the 33rd
  distinct pack item pinned by stock overrides, and at the 101st `sold_at` item on one shop key.
- **Marker format 2** (`content/dw15_saves.cpp`). A mark is `"<card> <slot> <checksum> <payload> <stock slot> <gems taken>
  <gems handed> <conv checksum> <conv payload>"`; `gems handed` is 0..gems, or -1 for "could not be handed back, never
  retried", and the conv fields are `-` when unknown. The parser reads formats 1 (handed 0, conv unknown) and 2, and
  refuses extra tokens; the writer writes 2, and rewrites the marker when its text changed, not only when it grew. No
  release contains Part 6, so only development builds wrote format 1; a build older than Phase C refuses format 2 and
  converts nothing.
- **The hand-back.** With the Gem item known (in the game `content_items_known("<pack>:item/glimpup_gem")`; offline
  `content_check convert-saves` finds the pack's `items/glimpup_gem/item.toml`), `convert_payload` writes
  `"<slot it emptied> dw15:item/glimpup_gem <n>"` (99 to a line) into the new entry, the payload bytes being the same with
  or without the item, and the mark gets handed = taken. `hand_back()` handles the marks with `gems > handed >= 0` of a
  card, in `dw15_saves_run` after that card's conversion and writes and before the marker write, only when the 1.5 card
  file is present:
  - a format-1 mark is confirmed first: the 1.5 card's frame for its slot must still hold the 1.5 save (checksum and
    hash), which is then converted again (Gem off) to get the converted checksum and hash; if not, handed -1;
  - the stock card's save in `to_slot` must equal the converted checksum and hash, else handed -1 ("saved over or
    deleted, and nothing is guessed");
  - `content_record_lookup` finds the entry (record or `.bak`). With none, the conversion's own is made from the 1.5
    save converted again (Gem off: its keys and raised list; none for an Agumon holding its Gems, whose `empty()`
    entry Part 6 never wrote), not one of the Gems alone. It is used only when the new conversion's checksum and hash
    equal the mark's converted ones: a pack changed since (ids, stand-ins, move lists) would name keys the save does
    not hold. When they differ, or the 1.5 save is gone from the 1.5 card, the Gems go into an entry of their own and
    a line says any pack keys it held cannot be put back (players never lose items). Only a format-2 mark gets here
    with its 1.5 save gone: a format-1 one is handed -1 at the first step (known: its converted save cannot be
    confirmed, so nothing is handed back);
  - the Gem lines go at the first 0xFF bag slot below the size, else at slot 0 with "the bag has no free slot: they
    come back when it has one"; an entry that already holds a `glimpup_gem` line gets no second one;
  - then `content_record_add` and one `content_record_save`; handed = taken. The record is written before the marker,
    so a crash between them is caught by the existing-line check;
  - an unreadable or unwritable record or `.bak` is transient: the line says "Glimpup Gems wait for the next start" and
    the marks stay as they were.
  `convert_dw15_saves` (`dw_content.cpp`) returns before the pass when no 1.5 card file is left (recon 6.5 step 8): a
  format-1 mark could not be confirmed without it anyway, and every new conversion hands the Gems back at once.
- **The toasts** (`host_osd_push`, one at a time, at most 63 characters). At start the conversion and the hand-back share
  one: "1.5 saves converted; Glimpup Gems handed back" (45), "1.5 saves converted, Glimpup Gems not handed back: see
  report" (61), the old "1.5 saves converted: saves/dw15/conversion-report.txt", "Glimpup Gems handed back: see
  saves/dw15/conversion-report.txt" (58) or "Glimpup Gems not handed back: see conversion-report.txt" (55) when nothing
  converted, "1.5 saves not converted, Glimpup Gems handed back: see report" (61) when a conversion failed but Gems
  were handed back, "Glimpup Gems come at the next start: see conversion-report.txt" (62) when the only lines are
  transient "wait" ones, and the old "1.5 saves not converted: ..." otherwise. So a hand-back toast hides "not
  converted" in a start that did both; the report keeps both lines. The report file itself unwritable (its "the report
  ... could not be written" line) is no failure: the toast says so instead of pointing at it, "1.5 saves converted; the
  report could not be written" (52), "1.5 saves not converted; ..." (56), "Glimpup Gems handed back; ..." (57) or "The
  1.5 save report could not be written: see the log" (53). This toast takes precedence over the "Glimpup Gems not
  handed back" and "come at the next start" notices, which then go to the log only. At load `content_load_restore` pushes "Pack items
  kept for now: they come back next load" (49, 10 s) after its items loop when at least one line was kept for room (not
  for a missing pack), or "Record restored from backup; some pack items kept" (49) when the "Content record restored
  from its backup" toast fired earlier in the same load (`Record::restored`), so neither notice is lost; a partner
  refusal never reaches the restore and the record-mismatch toast returns before the loop, so the three do not stack.
  The hand-back pass returns (marks untouched) unless the conversion's own preconditions hold: both cards formatted
  and the stock move lists known.
- **Tests.** Offline: `test_content_check.py` (shop keys and `sold_at` rules, warnings, `StockKeys.test_shop_keys`, drop
  keys and the pin warning, the worked example); `test_dw15_saves.py` (181 checks since the bug-fix pass: the Gem item against the constraint
  dict and the disc icon, a fresh conversion's lines and marker, the legacy pack's format-1 case, the hand-back run twice,
  an overwritten save, an Agumon with Gems, a full bag; since the bug-fix pass also a lost record entry in either
  marker format and with its 1.5 save gone, and an unwritable report). In the game (`verify_items.py`, a `DW_TEST_HOOKS` build, `--build`
  and `--seed` absolute): `shop_keys` (9 rows), `buy` (39 checks: list, buy, bound across a map load, 99 stack, full bag,
  all 127 slots bound, freed on the next load), `merit`, `drop` (a stock override through a battle's end box and pickup;
  a pack Digimon's drop across map loads; Guaranteed Item Drops), `kept_toast`; `verify_dw15_saves.py --case gemtech`
  (the toast and the Gem fed to Agumon). The test pack gained `sold_at` on the tonic, `merit_price` 30 on the salve and the
  tonic as the tester's `drop_item`; every tool that writes a renamed copy of the tester goes through
  `verify_content.tester_copy()` (drop back to 0), since a key to a pack's item does not resolve in another pack.
- **Not proven in a run.** The 128-row cap (it needs more than 121 `sold_at` items); the bind-failure ERROR on a stock
  override's drop (only the pack Digimon's path is run; the code is shared); `hand_back` on a live card (offline only; the
  game run covers a fresh conversion); the other `verify_dw15_saves.py` cases after the Gem change; a baby partner's 10%
  discount on a pack row.

#### Part 8 Phase C: chests, pickups, shops and the map tool

- **What.** Pack screens gained `[[chest]]`, `[[pickup]]` and `[[shop]]` in `map.toml`; the script language gained
  `give`/`take` item or money, `if item`, `if money`, `choice`/`case`/`endchoice`, `music` and `shop`; pack flags moved
  from variable rows to bits; and `tools/mapmaker.py` builds a screen from a layout file (CONTENT.md "Chests and
  pickups", "Shops on pack screens", "Building a screen", "Map scripts"; GAME.md 4.6, 4.8, 11.1, 17.11; plan
  `docs/superpowers/plans/2026-12-06-part8-phase-c-chests-shops-and-the-map-tool.md`). `examples/maps/` is the
  example pack, built by the tool and committed (its pair is the tool's own procedural art).
- **Not run on DW 1.5.** Every Phase C game run (chests, pickups, the new script statements, `music`, shops, the
  example) was on the USA game; `verify_maps.py` has no 1.5 switch. The pickup wrap's guard words were read in the
  1.5 executable too, but nothing in this phase has been played there, so whether chests, pickups, the ops, `music` and
  pack shops work on 1.5 is unknown [not run].
- **`FLAG_BITS`.** A new arena block, `("FLAG_BITS", 1, 512)` after `FLAG_SCRATCH` in `gen_content_core.py`: 512 B at
  0x27940, 4,096 flags across all packs (bit `n` is byte `n / 8`, mask `1 << (n % 8)`). The arena stays 0x28000
  (`CONTENT_ARENA_SIZE`: a new size would reject every savestate); the layout ends at 0x27B40, so 1,216 B are free.
  Each flag name gets its bit at registry load in the call table's order (load order, then folder, then line), so the
  same packs give the same bits, as they give the same call ids. The `content_flags.cpp` override writes and reads the
  bit for a flag's band id; variables keep their rows and the 32 / 128 caps. Flags are capped at 4,096 in all: the pack
  whose scripts pass it has its maps refused. A New Game and a card with no record entry clear the bits. A savestate
  made with another pack set treats the bits as the rows (keyed by load order).
- **The record, format 7.** A set flag is saved by name as `flags = ["<pack> <name> <name> ..."]`, one string per pack
  (the `raised` pattern), and the record is written as format 7 only when an entry has flags (else the lower format,
  as before); the reader takes 2-7, so a Phase B or older port refuses a record holding a set flag. A format 6 or older
  `vars` line naming a current flag sets its bit when nonzero. `content_record_flags(table, pack_ids, partial, ...)`
  (`content_mapscript.cpp`, shared by the game's load and `content_check_test record-flags`) sorts each string into
  `set`, `dropped` (a loaded pack's name that is no longer one of its flags: one WARNING a load,
  `content.save.flag_dropped`, and never a variable row), `unloaded` (a pack not loaded: carried whole by the next
  save) and `kept` (a pack whose maps were refused at load, `ContentPack::maps_refused`: its unknown names are carried
  too, so a broken script never loses a player's flags). The caps (then `CONTENT_RECORD_MAX_BYTES` 56 MiB and
  `CONTENT_RECORD_FILE_ITEMS` 36,864; 57 MiB and 45,056 since Part 9 Phase B, see there) were set for the worst card with 4,096 set flags (64 packs x 64 names of 24 characters):
  57,764,227 B and 34,741 values, read and written in about 15 s offline (`test_worst_full_card_round_trips`; with Part
  9 Phase A's three `moves_equipped` lines an entry, 57,786,727 B and 34,981). As
  `raised`, a save keeps at most `CONTENT_RECORD_RAISED_MAX` strings, with an ERROR and
  `content.save.flags_over_limit` past it.
- **Chests.** Each `[[chest]]` compiles to `75 item x 0 z facing id` (SPAWN_CHEST) in a head the compiler puts before
  the arrival section's body (an arrival is added when the script has none); `id` is the chest flag's band id
  (0x8000 + call id). A set flag compiles item 0 and never resolves the item (an opened chest binds nothing); an item
  with no value at serve time skips the chest with its WARN line (`content.map.script_skipped`). `check_map` refuses
  what CONTENT.md lists (walls and opening cell on floor; walls clear of spawns, warp cells, records, pickups and other
  chests). **The take path:** `tamerTickTakeChest` (0x800AA654) runs interpreted and calls `setTrigger(id)`; its `jal
  getTriggerOffset` returned to the interpreter as a published pc, which resumed as a plain transfer and ran the stock
  body on 0x8000, writing `triggers[0x1000]` (0x801BEFCD, inside `GLYPH_DRAWING_AREAS`) and never the flag's bit.
- **The runtime fix** (psxrecomp branch `fix/override-on-resume`, `runtime/src/dirty_ram_interp.c`):
  `interp_resume_override(cpu)` is called at the four published-pc exits (`CRES_EC_PC`, `CRES_OV_PC`, `XRES_EC_PC`,
  `XRES_OV_PC`). When a compiled or overlay-native callee returns with `cpu->pc != 0` (its own jal or tail transfer),
  the interpreter consults `g_psx_func_override_hook` on that pc first, in `psx_dispatch_impl`'s terms: handled means
  `cpu->pc = $ra`, unless the override bailed or set a pc of its own, which then stands, as at the jal tier. It does
  nothing during a bail or with no hook installed. So "the dispatcher and the interpreter's jal resolution consult it"
  (Native choosers, above) now holds for a jal made by compiled code that the interpreter resumes, for every override,
  not only the flags. `CRES_NL_PC` is not covered (not seen to publish such a pc; not checked). Proven cold and with
  the field recompiled [run 2026-12-06: Task 2's probe, ports 8866, 8867; before the fix the flag stayed 0 and
  0x801BEFCD went 00 -> 01], with `verify_content.py hooks`, `verify_maps.py flags`, `service`, `verify_factory.py
  boss` and `verify_market.py market` passing on it.
- **Pickups.** Each `[[pickup]]` compiles to `74 item cx cy` (SPAWN_ITEM; the cell by `content_pickup_cell`, the
  inverse of `spawnItem`'s placement) in the arrival head after the chests. A `once` pickup sits in `IF flag clear`
  (`19 00 01 00 <id> 18 00 <to> 19 00`) and compiles to nothing once its flag is set; `chance` below 100 is the stock
  gate, `24 00 5A 63` then `IF pstat 90 <= chance - 1` (DG 1's arrival has the same form). The head's jumps are
  absolute, rebased when the head is emitted (`Section::head_jumps`).
- **The pickup wrap.** `dw.content:pickup_item` on `pickupItem` 0x800C5490 (`content_items.cpp`, guard `27BDFFE8
  00804821 3C028014 AFBF0014`, the same in the 1.5 executable; call-original, `FO_CREDIT_SELF`). It reads
  `DROPPED_ITEMS[a0]` (the item at +8, the cells at +12 and +14) before the original, and when the original returns
  nonzero (the item went into the bag) calls `content_map_picked_up(v, cx, cy)` (`content_maps.cpp`): on a bound pool
  row, every once pickup of that item on that cell gets its flag's bit set, with a log line. No patch lands in
  `pickupItem`, so it needs no `ALLOW` entry. The wrap does not tell a battle drop from the pickup: any item taken
  into the bag from a field slot whose item and cell are a once pickup's sets that pickup's flag. So a battle drop of
  the pickup's item on its cell, taken, sets the flag while the pickup may still lie there; it can still be taken
  that visit, and it is not placed on the next [read from the code, not run].
- **Script statements** (`content_mapscript.cpp`). `give item` `28 00 item n`, `take item` `29 00 item n`, `give money`
  `2A 00 s32`, `take money` `2B 00 s32`; `if item` is IF condition `24` and `if money` `25`, the op mapping `== != < <=
  > >=` to `0 1 5 3 4 2`, with the jump operand at +10 and +12 (the trigger form's is at +8, so the fix-up list stores
  each form's offset). An `if item` on a pack item with no value compiles only the branch that holds with count 0, and
  a `give`/`take` of one is skipped with a WARN line. `choice` emits `1B FD` (the tamer speaks it, as stock does)
  before the selection, at most 3 rows (Task 4's run: a fourth row draws outside the box), and the section's owner is
  set again before its next box; Triangle runs the last case, and a choice is one level of the 8-deep nesting.
  `music <font> [variant <v>]` is `1E 00 F5 v`, `5D font`, then `64 24`, which reads the screen's TFS again: the font
  load overwrites `GENERAL_BUFFER`, and without the re-read the tiles and the dusk palette were wrong (Task 5's run,
  port 8830; GAME.md 11.1). `music 0` is `5D FF`.
- **Shops** (`SHOP_PSTAT` 46, free and not saved, GAME.md 4.7; `SHOP_FOUND` trigger 0x180, item 0's list trigger,
  the `found` gate `openShop` checks). `shop <name>` compiles to `1B <talk>`, `1E 00 2E <k+1>` (k the shop's index on
  the screen), `1C 00 80 01`, `1D 00 03 00`, `1E 00 FE <talk>`, `64 08` (`CALL_ROUTINE 8`, the stock buy shop),
  `1D 00 80 01`, `1E 00 2E 00`. No new override: the existing `dw.content:shop_buy` body (`ov_shop_buy`) gained a
  pool-row path, `pack_shop_rows`: on a pool row with pstat 46 above 0 it replaces the original's rows with the shop's
  goods in order, binding each pack good (one that cannot bind is skipped, `shop <name> of <screen>: <key> not
  listed: <why>`), with `list_flag`'s flags, and writes each listed good's price into its arena `ITEM_PARA` price word
  (+0x14). The keeper's lines are MAPHEAD section 0x4C4's, the game's for a shop with no stock keeper.
- **The price restore.** `content_shops_restore(always)` writes price words back from the price the registry writes
  each row from: a bound pack item's `price`, and for a stock row the word `content_items_fill` wrote, kept host-side
  in `g_stock_price` right after the fill (the stock copy from `CONTENT_SRC_ITEM_PARA` with any `[override]` price
  over it), so the restore and the fill cannot drift and nothing reads the stock table after the fill (the parity run
  scribbles it: reading it there once put 0 in every stock price at a map load). Never from the arena word (the list
  is refilled after every purchase, so a captured "original" would already be the shop's price), binds nothing, and
  leaves a right word alone. It runs:
  - in `content_vblank` and in the save-state load's hash-match branch, over the goods of every `[[shop]]` of the
    screen on view, unless pstat 46 is above 0 **and** the Buy pane is up (`buy_pane()`: `ITEM_MENU_TYPE` 0x80135011
    is 0, `SCRIPT_STATE_2` 0x80134FFA is 1 and `SCRIPT_TEXTBOX_MODE` 0x80135008 is 0 or 3; script_common.c:1618-1725,
    script_textbox.c:969-990). Every way from Buy to Sell passes the Buy/Sell/Quit choice (mode 2), so the words are
    the items' own before Sell reads them, and **selling in a pack shop pays half the item's own price**, not half the
    shop's (the review's money loop, closed); Buy fills and prices its list again, and a purchase's own price is
    already latched in the amount box (`SHOP_ITEM_PRICE` 0x80134F7C) when the restore runs after it. A save state taken
    with the Buy pane up therefore keeps the shop's prices until the pane closes, in the same process or a new one;
  - in `ov_map_loaded`, after the sweep, with `always`: every stock row's word and every bound pack value's, whatever
    pstat 46 holds, so a shop left by a warp keeps no price.
  [run 2026-12-06: `verify_maps.py shop`, ports 8858, 8859: the list, the set prices, the purchase, the grey rows, the
  sale at half the meat's own price, both save-state loads and every close restoring the words; `verify_maps.py
  example`, Task 8: a pack good bought at its set price through a `choice`; 2026-12-07: `verify_items.py parity`,
  port 8850: with the stock tables scribbled right after the fill, the session crossed map loads (the field, a battle,
  the shop), so the map-load sweep ran over every stock row, and the Small Recovery still sold for 50, half its own 100
  (the sweep read the stock table before this fix and wrote its 0).] Not run: the map-load sweep restoring a shop's
  price after a warp (no run leaves a pack shop by a warp with its words swapped), the save-state restore outside the
  Buy pane, an overridden stock price as the source, an unbound good skipped.
- **The map tool.** `tools/mapmaker.py` imports `newmap_engine` and `newmap_circuit` (Phase D) and edits none of the
  port maps' generators. Collision comes from the layout only (`E.collision` over the scene, no foreground sprites);
  traces are `C.lay(grid == 0, seed, density)` on that grid; `--art` changes pixels only and must pass
  `newmap_circuit`'s gates (`gate_check` compares IoU, trace share and lit share itself, so a NaN fails). Every build
  writes three palettes (day, and dusk and night tinted as the glade's). `build` writes `screen.map` and `screen.tfs`
  every time and `map.toml` and `script.txt` only when absent. `tools/test_mapmaker.py` is its offline test (12
  tests), `verify_maps.py mapmaker` its game test.
- **Tests.** Offline: `test_content_check.py` (`FlagBits`, `MapChests`, `MapPickups`, the script statement classes,
  `MapShops`, the record cases), `test_mapmaker.py`, `test_check_tracked_assets.py` (the example's item icon).
  In the game (`verify_maps.py`, a `DW_TEST_HOOKS` build): `flags`, `chest`, `pickup`, `ops`, `music`, `shop`,
  `mapmaker` and `example`; `verify_items.py buy` for the stock shop's unchanged path. The final sweep's results are in
  the Phase C ledger (`.superpowers/sdd/2026-12-06-part8-phase-c-chests-shops-and-the-map-tool/`).

#### Part 9 Phase A: moves fight

- **What.** Packs add learnable techniques (`moves/<name>/move.toml`), which the partner equips on the Tech screen's
  page 2 and up and fights with in field battles and tournaments (CONTENT.md "Moves"; spec
  `docs/superpowers/specs/2026-12-09-moves-from-files-design.md`, rulings M8 and M9; plan
  `docs/superpowers/plans/2026-12-09-part9-phase-a-moves-fight.md`; GAME.md 7.11, 10.1, 15.2, 16.3). Learning in play,
  enemy and map-character moves and Battle Mode registrations are Phase B ("Part 9 Phase B: players learn" below).
- **Files.** `content/content_moves.{h,cpp}`: the type (`content_move_resolve`, shared with `content_check`; host-safe)
  and the learner rule (`content_move_learnable`, `content_move_learners`). `content/content_move_lend.{h,cpp}`: the
  lend, the restore, the effect and the savestate carry. `dw_moves.cpp`: the list's pack entries, page-2 equips, the
  at-rest records and the Techset lend ("The move pages" above). `content/content_finisher.cpp`: the hooks. The record's
  `moves_equipped` is `content/content_record.{h,cpp}` and `content/content_saves.cpp`. `content_check efe-lists` prints
  each stock move's effect species lists (`StockCatalog::efe_types`), `content_check check` each move's learners, and
  `content_check_test move-pick` runs the pool pick.
- **Arena blocks** (`tools/gen_content_core.py`'s `LOW` group, after `EVO_PATHS_STOCK`; `CONTENT_ARENA_SIZE` stays
  0x28000 and no earlier block moves): `MOVE_LEND` 0x7050 (17 rows of 16 B), `MOVE_LEND_NAMES` 0x7160 (16 x 20 B),
  `MOVE_EQUIP` 0x72A0 (16 B), `MOVE_ALIAS` 0x72B0 (4 rows of 0x3E u32 entries, 248 B each), ending at 0x7690: 0x970 B
  (2,416) are left below `DIGIMON_DATA` at 0x8000. `fill()` zeroes them with the rest of the arena below
  `REGISTRY_HASH`.
  - `MOVE_LEND`: row 0 byte 0 the record count; rows 1-16 `{u8 L, u8 species, u8 slot k, u8 the borrowed slot's old
    byte or 0xFF, u16 move index, u8 fighter, u8 equip slot, u32 the entity's own animPtr, u32 the entity}`.
  - `MOVE_EQUIP`: bytes 0-11, three `{u16 move index (0 none), u8 species, u8 pad}` for equip slots 0-2 (the at-rest
    records); bytes 12-15, what the last load kept (`content_saves.cpp` `KEPT_EQUIP`): +12 the partner's species, +13
    the kept lines' slot bits, +14 1 + the slot holding Ruling M9's fill (0 none), +15 that fill byte.
  - `MOVE_ALIAS`: one animation table copy per species, entries 0..0x3D, each a u32 offset from the table's base as
    `startAnimation` reads it (`src/main/anim.c:212-218`). Phase A lends for the partner only, so only row 0 is used (Phase B: one row per species in the fight).
- **At rest** (Ruling M8): an equipped pack move's slot byte and `EQUIPPED_MOVES[slot]` stay 0xFF, and `MOVE_EQUIP`
  records {index, species}. An entry counts while the partner is that species and the byte is 0xFF, or while a
  `MOVE_LEND` record names that equip slot for fighter 0 (`lend_holds`): so every stock writer of the slots
  (evolution, rebirth, item `evolve`, scripts) voids it with no hook, and a fight's own write of 0x2E + k does not.
  `dw_move_equipped` clears a void entry, never while a lend is live; `dw_moves_tick` sweeps all three at
  tickConditions' entry.
- **The lend** (`content_move_lend`, called by `lend_fighters` at `efe_init_btl` and `efe_init_std`, after
  `content_move_restore` and the finisher lend; `efe_init_vs` only restores, since versus fighters are registrations).
  The partner must be fighter 0. (Phase A; since Phase B `efe_init_vs` lends the registrations' moves too and every
  fighter has a source: "Part 9 Phase B: players learn".) For each live `MOVE_EQUIP` slot:
  1. the evolution guard: every fighter's equipped animation naming an empty slot of its row is cleared (evl.c can
     leave `moves[0]` at the first 0xFF slot);
  2. the effect is probed first (`effect_of`); one that cannot be read fails the lend before anything is written;
  3. L = `content_move_pick`: 0x00-0x39 less 0x15, 0x1E, 0x22, 0x29, 0x2A, 0x2D, 0x2C, 0x30, 0x37, 0x39 and every
     technique a fighter has equipped (the raw `entityGetTechFromAnim` read of its four slots), lowest first;
  4. slot k: the move's own slot when the species' `moves` names it by key in a slot the row kept (no alias;
     `content_moves_kept`: `content_lender_move_slots` less the finisher, as `plan_entry` drops the moves past the
     model's animations, read again at each lend), else the row's lowest 0xFF slot, else the last slot no fighter of
     the species has equipped (borrowed: its byte goes into the record). The lend does not ask the learner rule: it
     checks only the own slot, or that the `animation` move is in the live row (Ruling M8 keeps the species fixed);
     the Tech screen and a load ask the rule, its first clause bounded the same way;
  5. `MOVE_DATA[L]` = the move's row, `MOVE_NAMES[L]` = its `MOVE_LEND_NAMES` row, the arena row's slot k = L;
  6. the alias, for a move found by the rule's second branch: the entity's table is copied into `MOVE_ALIAS` row 0
     (offsets rebased, zero kept), entry 0x2E + k = the entry of the `animation` move's slot, and `Entity.animPtr`
     (+8) points at the copy;
  7. `stats.base.moves[slot]` = 0x2E + k, and the record is written; the count goes up at once, so the slot stays live.

  A move with no number, no slot, an `animation` move missing from the live row or no animation table fights empty:
  `ERROR` in the log, `content.move.lend_failed`. Every choice reads guest state and the registry only, so peers and a
  replayed savestate agree. **Tournament intros:** `STD_runMatch` (STD_REL 0x80057510, `dw.content:run_match_std`,
  guard `27BDFFE8 3C018013 AFBF0014 AFB00010`, found at that address in no other overlay) lends for the partner and its
  opponent before `STD_runIntro`, which starts the partner's first equipped move before `STD_initializeEFEEngine` runs
  (GAME.md 15.2); the EFE init then restores and lends again, finishers first, as every mode does.
- **The effect.** `serve` asks `content_move_effect` before `content_finisher_effect`: for 0x100 + L of a live record,
  the stock effect's 10 sectors of `ETCHI\EFEDAT.EFE` or the move's file (`content_finisher_effect_bytes`' checks),
  zero-padded to 20,480 B, +0x30 = the id (`content.move.effect`; a read that fails at serve time logs an ERROR,
  counts `content.move.effect_failed`, and the stock effect plays).
- **The restore** (`content_move_restore`) runs at every lend and at every fight exit, before the finisher restore
  (`restore_all` on `combat_end_btl/_std/_vs`), because `finisher_byte` must see the rows at rest; `finisher_byte` itself
  now skips 0xFF holes and takes the last non-0xFF entry. It reads only the records and the disc catalog's pristine rows,
  never the registry's moves, so a session without the pack heals a state that has them: each row slot gets its byte
  back, `MOVE_DATA[L]` and `MOVE_NAMES[L]` the disc's, the entity's slot 0xFF only while it still holds 0x2E + k, and
  its animPtr its own only while it points into `MOVE_ALIAS`; then the records are cleared (`content.move.restore`).
  DW1 has no soft reset (GAME.md 10.1), so there is no reset restore. A savestate from other packs is refilled through
  `content_move_across_fill`: `[MOVE_LEND, MOVE_EQUIP)` and `MOVE_ALIAS` are kept across `fill()`, the refilled rows are
  lent again (each record keeps the fresh byte to put back), and the fight's exit restores.
- **Hooks** stay inert unless `moves_on()`: dw.content ready and a pack move loaded or a record live, beside the
  finisher's `active()`. No manifest changed and `check_mod_collisions.py` gained no `ALLOW` entry.
- **The record, format 8** (`content_saves.cpp`). A save writes `moves_equipped` from the live entries, then
  `carry_equipped` adds each line the last load kept while Ruling M8 still holds for it: `KEPT_EQUIP`'s species is the
  partner's, its kept bit is set, the session still lacks the move, no line holds the slot, and the card copy's byte is
  0xFF or the recorded fill. Then `card_fill` (Ruling M9): when slots 0-2 of the card copy are all 0xFF and lines
  exist, the lowest slot holding a line gets `fill_move`, the first row entry that is a stock move 0x00-0x39, learned
  and with power, else the first learned one (a row's 0x30 and 0x39 are learned as 0x2C and 0x37). A load puts each
  line back (payload byte 0xFF, `MOVE_EQUIP` {index, payload species}) when the session has the move and the partner can
  learn it; a missing move sets its kept bit and leaves the slot as the card holds it; one the partner cannot learn is
  dropped (both WARNING lines). When none came back, the fill is put in again, and `KEPT_EQUIP` +14/+15 record where
  the fill sits. `MOVE_EQUIP` and `KEPT_EQUIP` are cleared at every load and new game.
- **Counters.** `content.move.lend`, `.restore`, `.lend_failed`, `.effect`, `.effect_failed`,
  `content.moves.pack_scope`, `content.finisher.hook.run_match_std.<backend>`.
- **Tests.** Offline: `test_content_check.py` `Moves` (the schema, the learner rule with and without a disc, effect
  file lists, pack moves in `moves` and refused as finisher or starter, `test_own_slot_past_the_model_is_dropped`,
  `test_move_pick`), `EfeLists`, the record's
  `test_moves_equipped_round_trip` and `test_worst_full_card_round_trips`. In the game, `tools/verify_moves.py`:
  `equip`, `evolve_clears`; `fight_stock`, `fight_pack`, `same_species`, `full_row`, `full_kit`, `exits`, `cup`,
  `savestate_nopack`, `bad_effect`; `save_equipped`, `stock_load`, `pack_only`, `missing_pack`, `save_slot1`,
  `pack_dropped`. Test moves beyond `dw.test:move/frost_spit` are written into a temp copy of the pack at run time, and
  any `.efe` is built from the user's disc then. Not covered by a mode: the full-row borrow with the species' finisher
  equipped, a row with every slot held (code only), an evolution mid-fight.

#### Part 9 Phase B: players learn

- **What.** Pack moves are learned in play (battle, the `teach` item effect, map scripts), map characters fight with them
  and Battle Mode registrations keep them (CONTENT.md "Moves"; spec rulings M4, M7 and the Phase B write-back in
  `docs/superpowers/specs/2026-12-09-moves-from-files-design.md`; plan
  `docs/superpowers/plans/2026-12-12-part9-phase-b-learning.md`; GAME.md 7.4, 7.13, 15.6).
- **Files.** `content/content_move_lend.{h,cpp}` (the per-fighter lend, `MOVE_FOUGHT`), `content/content_maps.cpp`
  (`serve_moves`), `dw_moves.cpp` (`ov_battle_learning`, `dw_move_teach`, `dw_moves_extra_count`, `ov_mastered`,
  `ov_register`), `content/content_effects.{h,cpp}` and `content_items.cpp` (`teach`), `content/content_mapscript.{h,cpp}`
  and `content_flags.cpp` (`teach`, `if knows`), `content/content_saves.{h,cpp}` (`content_registration_made`, the
  registration lines), `content/content_record.{h,cpp}` (format 9), `content/content_finisher.cpp` (the hooks).
  No new source file.
- **Arena blocks** (`gen_content_core.py`'s `LOW` group, after `MOVE_ALIAS`, which ends at 0x7690; `CONTENT_ARENA_SIZE`
  stays 0x28000, no earlier block moves): `CHAR_EQUIP` 0x7690 (0x44 B), `MOVE_FOUGHT` 0x76E0 (0x44 B), `REG_EQUIP` 0x7730
  (40 rows of 10 B, 0x190) and `VS_EQUIP` 0x78C0 (80 rows of 6 B, 0x1E0), ending at 0x7AA0: **0x560 B (1,376) are left
  free** in `LOW` below `DIGIMON_DATA` at 0x8000. `fill()` zeroes them with the rest below `REGISTRY_HASH`.
  - `CHAR_EQUIP`: u16 the map's row id it was served for (0xFFFF after a failed serve), u16 pad, then 8 records x 4 slots
    x u16 pack-move list index (0 none). The lend reads a Record row only while `CURRENT_SCREEN` (u8 0x80134DA8) equals
    the header, so a stock map or a stale block lends nothing.
  - `MOVE_FOUGHT`: u8 count, 3 pad bytes, then 16 x `{u8 L, u8 pad, u16 move index}` from +4 (0x44 B).
  - `REG_EQUIP`: 40 registrations x `{u16 slot 0-2 move index, u32 stamp}`; the stamp sits at row+6 and is unaligned (stride
    10), so it is read and written bytewise.
  - `VS_EQUIP`: 2 cards x 40 registrations x 3 slots x u16 index (card*40 + reg).
  - `MOVE_ALIAS`: one row per species in the fight, at most 4.
- **The per-fighter lend** (`content_move_lend(types, entities, sources, count)`). A `LendSource` per fighter is `None`,
  `Partner` (`dw_move_equipped`, slots 0-2), `Record` (`CHAR_EQUIP[index]`, 4 slots) or `Versus` (`VS_EQUIP[index]`, 3
  slots); a Record or Versus slot is lent only while the fighter's byte is 0xFF. `lend_fighters(Fight)` builds them: BTL
  Partner then Record with `entityIds[i]-2`; STD Partner then None; VS all from `vs_source` (a Versus row only while
  `VS_CURRENT_BATTLE` is within `battleCount`, the registration index is under 40 and the entity's species equals the
  registration's byte in the VS buffer halves; the attract demo gets None). Species state persists across fighters (row,
  own slots, taken numbers, borrowed bytes, alias row and base); a move shared by one species `(species, move index)`
  reuses its L, k and borrowed byte. Each species' alias row is rebased on the first aliasing fighter's table, and each
  fighter's own `animPtr` is captured before any repoint, so two fighters of one species cast their own moves (the
  second plays the first's copy of the same model's animations). `MOVE_LEND` holds 16 rows: a 17th lend fails
  ("every lend record is taken") like any failed lend. Records hold the fighter (+6) and the slot (+7); the restore covers
  slots 0-3 (an enemy's fourth). `content_move_across_fill` re-lend: a duplicate (species, k) copies the first record's
  fresh byte instead of reading the row, which already holds L.
- **Character moves** (`[[character]] moves`, `serve_moves`). The record's `moves[4]` and `movesPrio[4]` are written at
  `.MAP` serve: a stock move becomes 0x2E + its slot, a pack move 0xFF. Ruling (movesPrio): a listed slot keeps the
  record's built weight for that slot, or the record's largest when its own is 0 (else 1); unlisted slots get 0. A
  usable listed move with weight 0 is never picked and all-zero weights run past `moves[]` (`BTL_selectEnemyMove`,
  GAME.md 7.4). A failed pack lend leaves a weighted empty slot, which only waits 80 ticks. The load checks (`refuse_casts`)
  need a disc and skip any character whose Digimon an admitted pack's `[override]` changes `moves` or `model` on.
- **Battle learning: a replacement over a wrap.** `dw.content:move_learning` replaces `battleMoveLearning` (0x800ED3B4,
  guard `27BDFFC8 AFBF0024 AFB40020 AFB3001C`, `FO_CREDIT_SELF`) instead of wrapping it: the stock body's candidate
  loop cannot be told to consider another move number, and a wrap would let the stock leg teach the stock move L a
  pack move stands for. It declines (the stock body runs) when dw.content is inert and when `MOVE_FOUGHT` is empty
  (`content.move.learn_declined`); it is **not** gated on `moves_on()`, since a savestate can carry a lend into a session
  without packs. Taking the call counts `content.move.learn`. It walks `COMBAT_DATA->player.usedMoves` (+0x675, ended by
  0xFF). A fought L is a candidate when its move is loaded (`pack_of`), not learned, its element is one of the partner's
  specials (the first match j, as the stock loop breaks on it), `can_learn` holds and `learn[j] > randomLimit(limit)`;
  an L whose move is not loaded is skipped and never treated as the stock move L. One pack move fought as two Ls (two
  species were lent it) is looked at once, at its first L (a `std::set` of indexes): one roll, one candidate at most;
  each pack roll counts `content.move.learn_roll`. Any other entry is the stock test
  (`hasMove`, the partner's special and moves from the arena's row, `MOVE_LEARN_CHANCES[id][j]`). Every draw is a guest
  `randomLimit` call in `usedMoves` order, then one `randomLimit(count)` picks the winner (also for one candidate); a
  stock winner is `learnMove` + `BTL_appendMoveLearnedText`, a pack winner `dw_content_learn_key` with its name written
  into `MOVE_LEND_NAMES` row 0 and `MOVE_NAMES[L]` pointed there for the text call. **The limit** is the immediate of the
  word at 0x800ED528, which the gameplay mod rewrites (`ALLOW`, below and 7.2): the immediate when the high half is 0x2404,
  else 100. Pack candidates roll against the same limit as stock ones, so `learn = [1, 1, 1]` under the "guaranteed" setting
  (limit 1) always becomes a candidate (and is learned when it is the only one). The `ALLOW` entries: dw.core's four DIGIMON_DATA words and dw.vanilla.gameplay's
  0x800ED528 (§7.2). `gen_content_core.py` `check_hooked` now lets the dw.core words that `ALLOW` names for a read-site
  replacement into its body (without it `--check` fails on `battleMoveLearning`'s core patches); the manifests are
  unchanged.
- **`MOVE_FOUGHT` (Ruling A).** The field battle's exit restore (`ov_combat_end_btl`, BTL_removeCombatObjects, which runs
  before `BTL_handleVictorySequence`'s learning) clears it, then fills it from the lend records, one `{L, move index}`
  per L; STD and VS exits do not fill it. It is **cleared at every combat start** (BTL, STD, VS) by `lend_fighters`'
  first line, before the `active()/moves_on()` gate, whether or not the fight lends: otherwise a lost pack fight leaves
  `{L, index}` behind and the next won stock fight that uses stock move L would treat it as the pack move. The replacement
  clears it when it takes the call. **Across a refill** (`content_move_across_fill`) it is kept with every index replaced
  by the never-loaded sentinel `CONTENT_MOVE_UNKNOWN` 0xFFFF (a static_assert keeps it past every learnable index), L kept:
  the refill runs only for another pack set's block, so the index is unreliable, and keeping L stops the stock body
  from teaching stock L in the pack move's place. The victory pose's window is many frames long
  (`battle_main.c:885-919`), which is why a savestate there matters (`learn_savestate_pose`). The cost: one pack move
  not learned after a cross-set savestate in that window.
- **`teach`.** `CONTENT_EFFECT_VOCABULARY` is 2; `EffectType::Teach`, one `move` field of the new kind `MoveKey`
  (`pack_move_key`: not `stock:`). `dw_move_teach(key)` and `dw_move_teach_check(key)` answer `DW_TEACH_TAUGHT`, `KNOWN`,
  `NOT_LEARNER` or `UNKNOWN` in that order of checks (not loaded, learned, learner rule); the check changes nothing, and
  the item's refusal uses it because `partnerWillRefuseItem` runs before the handler. Ruling: `dw_move_teach` has no CPU, so
  it does not call the guest `getOriginalType`; it reads the rows that function reads (`content_guest_effect_type`, the next bullet). Ruling: a
  `stock:move` key is refused at load because only pack moves have learned bits. The stage-4 refs include a teach's
  `move`, and `check_item` refuses `teach` in an item whose `use` is not `field`.
- **The learner's effect type at run time** (final review fix wave). Every runtime learner check asks the rows
  `getOriginalType` reads: the Tech screen and battle learning call it, and the `teach` item, a script's `teach` and
  `if knows`, Versus (`content_versus`) and a record load's equip check pass `content_guest_effect_type(t)`
  (`content_assets.h`): for a stock value the arena's `ORIGINAL_TYPES` row as `getOriginalType` answers it (the fill
  copies the game's table, a preloaded mod's patch included: the Expanded Roster's 114 reads 115), for a slot value
  `INT_MIN`, so the rule derives it as the override `ov_original_type` serves it. Offline and load-time checks
  (`content_check`, `check_character_moves`) pass `INT_MIN` and read the disc's table. `view_of` takes `effect_type`
  only for a pack Digimon: a stock Digimon keeps its own, as the runtime ignores an override of it (`dw_content.cpp`).
- **Map script.** `CallKind::Teach` and `Knows` in the call band (`CALL_BAND` 0x8000), compiled to SET_TRIGGER and IF
  on the key's call id and run where `content_flags.cpp` runs Flag and VarSet; `CallUse.var` holds the key. Unknown keys
  refuse the folder through stage 4 (`unknown key`), as `give item` does. Counters `content.move.script_taught` and
  `script_teach_none`. A `stock:move/...` key is accepted and inert.
- **The tech count (Ruling M4).** `dw.content:tech_count` wraps `getNumMasteredMoves` (0x800E3510, guard `00001021
  00002021 10000015 00003821`, call-original): it declines at 0 learned pack moves, else the original's int8 result plus
  `dw_moves_extra_count()` (the popcount of `LEARNED_EXTRA`), held at 127. `dw_evolution.c`'s `dw_evo_model` adds the same
  count to `techs` and holds it at 127 too (`techs` is an `int8_t`: without the hold, 128 learned moves read -128). The guest wrap itself is not reached by a game test (the native choosers answer the evolution
  decision); the mode `tech_count` proves the native count.
- **Registrations (Ruling M7).** `dw.content:register_battle` wraps `registerBattleData` (0x801135F4, guard `8F829534
  27BDFFE8 00021980 3C028013`, call-original, `FO_CREDIT_SELF`); after the original it calls
  `content_registration_made(BATTLE_REGISTRATION_SLOT)`, which writes the `REG_EQUIP` row from the live `MOVE_EQUIP`
  and, when all three card bytes are 0xFF, puts Ruling M9's fill into the lowest pack slot (`fill_move(type, learned_at)`,
  shared with `card_fill`). **Registration fill:** the fill is `fill_move`: the partner's first learned stock move in its
  row that has power, else its first learned one (none when nothing is learned), so a
  registration made with only pack moves holds a stock move on the card and a match with the pack removed starts and
  plays with no input wait. The stamp is the FNV-1a of the registration's first 0x20 bytes: `REG_EQUIP`'s hashes the
  RAM image, the record line's the bytes as written to the card (after content's and the roster's remaps); the two are
  never compared. `content_save_remap` judges each row against the RAM image (a stale row is cleared) and re-stamps
  after the pack species remap; `content_save_record` writes the lines `"<reg> <slot> <stamp> <pack> <name>"` and carries
  a stamped entry's lines whose key does not resolve this session while the as-written registration still hashes to
  the stamp and the slot is free; `content_load_restore` clears `REG_EQUIP` at every load or new game and fills it from
  the matched entry's resolvable lines (the entry match, whose checksum covers the registrations, is the proof there).
  `content_versus` zeroes this card's `VS_EQUIP` rows on every path and writes a row only for a line whose stamp
  matches the as-written copy (`copy_taken`), whose registration is not still a stand-in (an unbound pack species or a
  roster tag not read back: 'R', 'V' at +0x20 and a hash at +0x26 equal to the stamp, `restore_reg`'s rule, so a stale
  tag a roster-off re-registration left does not count), whose key resolves and which the buffer's species can learn
  (`content_guest_effect_type`); the buffer slot becomes 0xFF.
  Otherwise it warns and leaves the slot as the card holds it (a stand-in's remap compacts and renumbers slots).
- **Record format 9.** `RecordEntry::registration_moves`; the parse refuses a reg outside 0-39, a slot outside 0-2, a
  duplicate (reg, slot), a stamp that is not exactly 8 lowercase hex digits, a bad key (a non-move key included), extra
  tokens and more than 120 lines. `CONTENT_RECORD_FORMAT` 9, written only when a line exists, as `moves_equipped` is.
  Caps: `CONTENT_RECORD_MAX_BYTES` 57 MiB (the worst card is 58,729,447 B) and `CONTENT_RECORD_FILE_ITEMS` 45,056
  (worst 42,181).
- **The Versus intro lend.** `dw.content:run_intro_vs` is an entry hook on `VS__runIntro` (0x800F23D0, flag 0), modelled
  on STD's `lend_intro`: it lends the registrations' pack moves before the intro and before `VS__combatInit`.
  Needed for two reasons found in the run (GAME.md 15.6): `VS_tickCameraChase` starts the first slot that is not 0xFF
  and the intro waits while that animation plays (`vs_intro.c:395-406`), so a pack-only registration's intro would wait
  on CONFIRM; and `VS__combatInit` builds the command menu from the slots that are not 0xFF, before the EFE-init lend,
  so the pack slot would never be a command (only a 7-command menu, brains 500+, has move commands). The EFE-init lend
  then restores and lends again, as in every mode. `awardMachinedramonData` has no hook.
- **Counters.** `content.move.learn`, `.learn_declined`, `.script_taught`, `.script_teach_none`,
  `content.moves.tech_count`, with Phase A's `content.move.lend`, `.restore`, `.lend_failed`.
- **Tests.** Offline (`test_content_check.py`): `MapCast` (`test_character_moves_load`, `_refused`,
  `_with_an_override_load`), `Moves.test_learn_loads`, `Items` (`test_teach_effect_loads`, `test_teach_refused`),
  `MapScriptFlags.test_teach_*`, `Record` (`test_registration_moves_round_trip`, the worst card). In the game:
  `verify_moves.py` `enemy_casts`, `enemy_same_species`, `learn_battle`, `learn_refused`, `learn_gameplay`,
  `learn_savestate_nopack`, `learn_savestate_pose`, `tech_count` (with 128 pack moves: held at 127);
  `verify_item_effects.py` `teach`, `teach_refused`, `teach_114 --roster` (the roster's type 114 through the arena's
  rows); `verify_maps.py teach_script`; `verify_versus.py` `reg_moves` (with a Continue under the pack and a slot-value
  registration saved twice), `vs_moves`, `vs_stale_tag` (a stale roster tag), `vs_missing_pack`; `learn_gameplay` doubles
  a fought L to pin one roll per pack move. The two savestate modes
  inject: `learn_savestate_nopack` writes an unknown index into the foe's `MOVE_LEND` record (+4; a direct `MOVE_FOUGHT` write
  would be cleared by the exit) because the framework refuses another pack set's slot, so a real no-pack relaunch cannot
  load it. Not covered by a mode: Versus with a roster registration's line with the roster on or off, a Versus match
  under a stand-in, and the guest `getNumMasteredMoves` wrap. Known edges: a savestate loaded across another pack set
  drops the partner's at-rest pack equips (`MOVE_EQUIP`) and the registrations' pack moves (`REG_EQUIP`, `VS_EQUIP`,
  `CHAR_EQUIP`), since `fill()` zeroes them and nothing fills `REG_EQUIP` again: the next save writes no
  `registration_moves` line for them; lines still in the record are carried only while their stamp holds and their key
  does not resolve in the running set (a line whose pack move is loaded is dropped, since its `REG_EQUIP` row is empty). A
  mid-fight state keeps `MOVE_LEND`'s +4 index, which may name another move of the new set (a deferred minor). A
  stage-5 override that changes a character's Digimon's `moves`, `model` or `effect_type` is not seen by the load
  checks (they skip it; the lend's check stands).

#### Part 9 Phase C: the port's own moves

- **What.** `dw.moves`, 12 moves of our own (two per element but filth) and a Tech Disk for each, got three ways: a
  shelf in the Black Market back room, the three hard fights' one-time hauls (with a catch-up for saves that took a
  haul before), and the Abandoned Factory's machines, which fight with the two mech moves (CONTENT.md "The port's own
  moves"; the spec's Phase C write-back; plan `docs/superpowers/plans/2026-12-13-part9-phase-c-dw-moves.md`; GAME.md
  5.6, 6.2, 7.11, 7.13, 8.9).
- **The package.** `mods/preloaded/packages/dw.moves/1.0.0/`: `manifest.toml` (target `SLUS-01032` only, no
  `disc_sha256`; one feature `moves`, `hidden = true`, `default_enabled = false`; resource `pack`, a `directory`
  defaulting to `moves-pack`, `identity = "contents"`, hidden and required; `save_compatibility` left shared) and
  `moves-pack/` (pack id `dw.moves`): `moves/<key>/move.toml` and `items/<key>_disk/{item.toml,icon.tim}`. Effects and
  animations are `stock:move/` keys only; the icons are synthetic 16 x 16 TIMs. Its payload files are in
  `verify_setup_package.py` `MOD_PAYLOADS`, and `check_tracked_assets.py` allows `.tim` only at
  `dw.moves/*/moves-pack/items/<n>/icon.tim`.
- **The requirement.** Each map package's feature (`dw.newmaps/glade`, `dw.newmaps.factory/factory`,
  `dw.newmaps.market/market`) has `[[requirement]] package = "dw.moves" requires_feature = "moves"`, and each map
  `pack.toml` `[[depends]] id = "dw.moves"`. A requirement selects a default-off feature (`mod_packages.cpp`
  `set_feature_selected`), logging `mod feature dw.moves/moves activated implicitly (required by ...)`; with no map
  on, dw.moves is off and the game is stock (no page label, no savestate namespace change). `mods/state.toml` can
  still turn it on alone (`PKG("dw.moves","moves")` in a test state). The only C++ change is one extra-folder entry in
  `dw_content.cpp` (two lines and its comment), `psx_mod_resource_path("dw.moves", "moves", "pack", ...)` added to the
  extras. With it loaded the moves list prints `moves count 76 pages 2` (pack moves from index 64).
- **The generator.** `tools/gen_moves.py` writes the manifest and the folder (`--check` compares them). `MOVES` is the
  table (key, name, element, E, A, power, mp, learn, price); `COPIED` is each E's stock row fields (ruling P4);
  `HAUL_DISK`, `SHELF` and `FACTORY` say where each disk or move is got; `CATCHUP_FLAG`, `win_flag` and
  `catchup_arrival` are the hauls' script lines, imported by `gen_newmap.py`, `gen_factory.py` and `gen_market.py`. A
  disk is `<first word> Disk` (`DISK_WORD` shortens Sunflare to Flare: 98 px > 96). All twelve disks are droppable
  (R7 made the haul disks undroppable; R8 reverted it: it could soft-lock the bag).
- **The hauls and the catch-up.** Each map's boss pays its disk as one more kind in the `reward` line (the glade the
  Bramble Disk, Machinedramon the Static Disk, MetalEtemon the Meteor Disk). The win path sets the map pack's own flag
  `boss_disk` while the haul's trigger (630, 629, 631) is clear, before its reward. The boss screen's arrival section,
  for a save with the trigger set and the flag clear, sets trigger 0, gives the disk, and sets the flag only if trigger
  0 is clear again (the give worked); a full bag gets a box and is asked again next time. The market holds it on BMHD4
  and BMBR1 with one flag.
- **The shelf.** BMBR1's `map.toml` has `[[shop]] name = "disks"` with the nine `SHELF` disks (no `price`: each
  `item.toml`'s). Its talk 5 (the goon) and talk 6 (MetalEtemon) are choice menus with a `shop disks` case (ruling
  P7); `spec.json` keeps the rows (`menu`) for `verify_market.py`.
- **The factory.** `gen_factory.LOADOUT`, keyed by species, gives Guardromon, Mamemon, Megadramon and Machinedramon a
  `moves` list holding Arc Cannon or Pulse Driver (the spec's Phase C write-back lists them); `check_cast` asserts each
  stock entry is the record's own move in that slot and counts a pack move's MP from `gen_moves.MOVES`.
- **Tests.** Offline: `test_content_check.py` `MovesPack` (the table, the manifest, the learner counts, names, copied
  numbers, prices and `droppable`, the four folders and the 1.5 folder loading together, synthetic icons),
  `MapScript`, `FactoryFolder` and `MarketFolder` (the touched script sections against explicit snippets). In game:
  `verify_content.py dwmoves_load`; `verify_moves.py` `dwmoves_cast` (each move lent, its effect served, cast and
  hitting), `dwmoves_off` (a save with a dw.moves move and a disk continues with every map off and gets both back)
  and `factory_learn`; `verify_maps.py` `catchup_glade`, `catchup_factory`, `catchup_market`, `catchup_resume` (the
  catch-up on CONTINUE inside the glade); `verify_market.py shelf`; `verify_factory.py saves` (`boss_disk` over a save
  and CONTINUE); and the haul modes
  (`verify_newmap.py reward`, `verify_factory.py boss`, `verify_market.py boss`).

---

## 4. Mod packages

### 4.1 `dw.vanilla.roster` — 52 raisable Digimon

> **Since the content system's Task 4** the relocation below belongs to `dw.core` (`tools/gen_content_core.py`, §3.6
> "The core relocation"): every table at 255 rows in the core's block, the census over every overlay, the EVL shard
> retarget. The roster keeps its rows, its slot-114 patches, its evolution wiring and its cup and versus code. Since
> Task 5 `dw_roster.c` neither allocates nor fills: `dw.content`'s fill calls `dw_roster_write_rows()`, which writes
> the roster's rows when its patches applied (the arena's stock overlay rows come from the disc, so the roster's baked
> copies are gone). The history below is kept for why each table and site exists.
>
> **After Part 1** the roster writes into the core: `roster` carries 45 patches (evolution wiring, slot 114, the item
> un-gate, cup and versus code) and no relocation, `roster-15` 409; its rows go into the core's 255-row tables at
> `dw.content`'s fill, and it gives up its 13 + 13 Versus portrait words to `dw.core` (Ruling V, §3.6 "Saves and pack
> variables"). Its gate is `MMD_NAMES[114]` 0x8011D364 (`ROSTER_DETECT_VADDR`), the one word only the roster rewrites;
> `verify_market.py`, `verify_evoguide.py` and the `verify_roster_*` tools read it. Its feature text no longer says it
> relocates the tables. The header count below is from before the move.

**1 feature, 246 patches, 1 manifest-declared plugin** (`dw.roster`) **plus a
second plugin source** (`dw_roster_flags.c`) that reaches the game through
`mod_function_replace_funcs` and therefore needs no manifest block.

This began as one Digimon and grew into the whole enemy roster. Slot **114** is
the game's only free type id — a developer stub named `tAKA` — and it becomes
Machinedramon, the complete-but-unobtainable Ultimate; that came first and is
why the table-relocation machinery below is described around it. Types 63-113
are the other 51: finished Digimon the game shipped as enemies only.

Three obstacles, three mechanisms:

**Table relocation.** Eight tables are indexed by type and packed tight against
their neighbours, so they cannot grow in place — and a manifest cannot write
outside the loaded image anyway (the game's own BSS clear would erase it).
Instead `dw_roster.c` reserves a 32 KB Expansion-1 arena at `0x9F000000`,
copies the stock tables in at a function-entry hook on `initializeHeap`
(`0x800EEBDC`, which runs once after the BSS clear and before any consumer),
and appends authored entries for type 114. Guarded patches retarget every
instruction pair that materialises one of those table addresses.

| Table | Stock | Sites | Target |
|---|---|---|---|
| `EVO_REQ_DATA` `0x8012ABEC` | 63 | 16 | `main_exe` |
| `RAISE_DATA` `0x801225BC` | 66 | 44 | `main_exe` |
| `EVO_GAINS_DATA` `0x8012B2D0` | 66 | 4 | `main_exe` |
| `ITEM_TAKE_DISTANCE` `0x80122D24` | 67 | 3 | `main_exe` |
| `EVO_PATHS_DATA` `0x8012B66C` | 62 | 9 | `main_exe` |
| `EVOCHART_ICONS` `0x80124544` | 61 | 7 | `main_exe` |
| `TRAINING_ANIM_IDS` `0x8008F050` | 68 | 5 | `disc_user` (TRN) |
| `TRN2_D_8008DA20` `0x8008DA20` | 68 | 3 | `disc_user` (TRN2) |

Two STD tables are relocated the same way: the battle-intro name glyphs (`0x80079CBC`, 6 sites) and the
cup bracket's projectile icons (`0x8007A50C`, 4 sites, "Cup bracket" below).

All eight are grown to **180 entries**, the engine's hard ceiling (`loadMMD`
rejects type ≥ `0xB4`). That is 91 `lui` + 91 `lo16` retargets. Site counts are
asserted in the generator, because silently patching a different number of
sites is how you ship a half-relocated table.

#### 4.1.1 Patching overlay code

The two training tables live in overlay images, which makes them the only case
here where **executable** bytes are patched on disc rather than data. That is
safe by construction rather than by luck: the runtime keys each compiled
overlay entry by a content hash of its own code ranges plus a page-generation
snapshot (`overlay_loader.c`, the "Inc3" design), so a patched overlay misses
its cache entirely and is recompiled. Executing stale native code for a range
that changed is not possible. The cost is that those functions interpret until
the background compiler rebuilds them.

Disc offsets follow `lba*2048 + (vaddr - <that overlay's load base>)`; the
runtime maps that onto a 2352-byte raw image as `(off/2048)*2352 + 24 +
off%2048`. A patch may not straddle a 2048-byte sector boundary — the runtime
applies writes inside a single sector buffer — and the generator asserts it.

**Overlays do not share a load base.** TRN and TRN2 are `0x80088800`, but EVL,
EAB and ENDI are `0x80060000`, BTL/STD/VS are `0x80052AE0`, and so on;
`OVL_BASES` in the generator has all sixteen. Using one base for all of them
still finds the right table references (the target address is absolute) but
computes wrong site addresses, which is a silent way to patch the wrong bytes.

#### 4.1.1a A relocation must census *every* overlay

This one shipped broken and is worth recording precisely.

The first version of the relocation censused reference sites **in the EXE
only**, plus TRN/TRN2 for the two tables that live there. But overlays
reference the EXE's tables too, and one of them mattered enormously:
**`EVL_REL.BIN` — the evolution overlay — reads `EVO_GAINS_DATA`** at
`lui 0x80063390`. It was still pointing at the stock table, which has **66
entries**. So the moment a partner evolved into any type above 65, EVL computed
the new species from out-of-bounds memory:

| Target | Became |
|---|---|
| 12, 26, 63, 64, 65 | correct |
| 66 | 511 |
| 113 | 12543 |
| 115 | 7730 |
| 149 | 514 |

Five of the seven authored species were affected, Machinedramon included — and
the bug was invisible because every early test target happened to fall below
66. Seven more sites read `RAISE_DATA` (EVL ×1, TRN ×3, TRN2 ×3) and would have
corrupted training the same way.

The census is now per **(overlay, table)** and asserted as an exact set, so a
newly-appearing site is a hard generator failure rather than a silent omission.
The EXE-resident tables are scanned in every overlay; the two overlay-resident
tables are scanned only in the overlay that owns them, because TRN and TRN2
share an address window and would otherwise match each other's unrelated data.

Two properties made the relocation safe, both verified mechanically: every
reference is a plain `lui`/`lo16` pair (no gp-relative access, no mid-table
constants beyond entry-0 field offsets), and **no patched `lui` feeds any
consumer outside the relocated tables**.

**Model and texture.** Slot 114 has no model file and its texture slot merely
duplicates Meteormon's. Both loaders (`loadMMD` `0x800A1F68`, `loadMMDAsync`
`0x800A2810`) derive the model filename *and* the texture sector from the type
in `$a0`, so function-entry hooks rewrite `114 → 115` on entry — redirecting
model, skeleton-compatible animations and texture together, with zero code
bytes patched. This is the same net effect as the Vice hack's four-instruction
entry patch.

**Slot completion.** Guarded data patches: the `DIGIMON_DATA` record (the
game's own Machinedramon data, attribute set to Virus), the skeleton pointer
(`NULL → 0x8011CBC0`), the model-code pointer (`tAKA → MUGE`), the battle-aura
family (`ORIGINAL_TYPE[114] = 115`) and evolution branches (below). The raised-flag
guard at `0x800FF7FC` is not patched: `dw_roster_flags.c` replaces the function (§9). With the roster off its hooks
still answer for the content system's per-save raised set (§3.6, "Raised flags").

#### 4.1.2 Only a Champion can be an evolution source

The evolution dispatch at `0x800A9150` is a level chain on `evoTimer` in hours,
not `age`, which counts days — Fresh (≥ 6), In-Training (≥ 24), Rookie (≥ 72),
Champion (≥ 144, plus a mode 3 special roll at exactly 360) — and it **ends there**.
There is no Ultimate branch, so an Ultimate partner never evolves again.

0.2.0 shipped Machinedramon hung off **Megadramon** and **MetalGreymon**, both
level 5. The route the README described could never fire; only the cheat could
reach slot 114, which is also why its model was never seen on screen. Its
sources are now **Tyrannomon** and **Greymon** — the two Champions that already
lead to the Megadramon/MetalGreymon line, Tyrannomon to both. The generator
asserts every source is level 4, so this cannot be authored again.

#### 4.1.3 The three evolution items

The game ships three finished evolution items that nothing could ever use:

| Item | Id | Description string | Writes `EVOLUTION_TARGET` |
|---|---|---|---|
| Giga Hand | 125 `0x7D` | "Digivolve to Gigadramon!" | `0x40` = 64 |
| Noble Mane | 126 `0x7E` | "Digivolve to Panjyamon!" | `0x3F` = 63 |
| Metalbanana | 127 `0x7F` | "Digivolve to MetalEtemon!" | `0x41` = 65 |

They target three of the unreachable species, and were dead for two reasons —
both now removed. Types 63/64/65 had no partner-line rows (all three are
authored above), and `partnerWillRefuseItem` gates them on the partner's level:
item 126 demands level 3, items 125/127 demand level 4.

`handleEvoItems` (`0x800C3864`) is clean: `slti $at,$a0,0x7D` routes everything
below `0x7D` to the table path, and ids `0x7D`–`0x7F` fall down a straight line
that writes the hardcoded target and drops into the kick
(`jal 0x800AA188` with `$a0 = 6`, i.e. `setTamerState(6)`). **No level check on
that path.**

So the whole fix is one instruction. Two `slti`s at `0x800A7368`/`0x800A7374`
form a range check whose fall-through is reached by exactly those three ids;
turning the second branch unconditional sends them to the same exit as every
other item and skips only the level tests:

```
0x800A7378   beqz $at,0x800A74B8   ->   b 0x800A74B8
             4f 00 20 10                4f 00 00 10
```

Only the `rs` field changes (`$at` → `$zero`) — one byte of the four. Items
below `0x7D` left two instructions earlier and items `0x80`+ take this very
branch already, so nothing else is affected.

**`HAS_USED_EVOITEM` (`0x80134E52`) had to be fixed too.** Every evolution item
that passes its level check sets it (`item.c:2205-2211`), stock items 71-114
included. While it is set, `EVL_scaleBaseStats` returns early (`evl.c:1497`),
skipping the base-stat rescale, and natural evolutions also get no stat gains,
Tamer levels or +96 hour Ultimate bonus (`evl.c:1362`, `1415`). The only clear is
in `initializeStatusObjects` (`partner_impl.c:427`), called once at boot
(`main.c:3408`) — so after one item evolution, every *later* natural evolution
silently skips all of that until the game is reset, in the stock game too.
`dw_roster.c` clears it
from the per-VBlank callback once the sequence is fully over (partner idle,
control returned, game time running) — not mid-sequence, which would rescale
the item evolution itself, the very thing the flag exists to suppress. With the
roster off, Evolution Item Fix (`evo-item-fix`, §4.3) clears it as the evolution ends.

Verified end to end by `tools/dwtest.py item`, which drives the real inventory
UI rather than poking evolution state: all three items fed to a level-5
MetalGreymon, each producing its documented target, with the item consumed,
control returned and the flag cleared.

#### 4.1.4 The six restored Ultimates

| Species | Type | Source Champion | Weight window |
|---|---|---|---|
| Gigadramon | 64 | Airdramon | 45 |
| MetalEtemon | 65 | Sukamon | 50 |
| Myotismon | 66 | Devimon | 20 |
| WaruMonzaemon | 70 | Numemon | 25 |
| Tekkamon | 90 | Kokatorimon | 35 |
| WaruSeadramon | 112 | Seadramon | 40 |

`calculateRequirementScore` (`evolution.c:928`) offers four points and requires
three: care mistakes, a **hard ±5 weight window**, all six stats at once (a level
3 target instead treats its stat fields as flags and tests the partner's highest
stat), and one bonus from digimon/discipline/happiness/battles/techs. Weight is therefore
the game's own steering mechanic, and each new species gets a window distinct
from the ones its source already offers. The four dark variants require care
mistakes as a *minimum* (flags bit4 clear) — a neglect path no stock Ultimate
uses. Everything else is donor-copied from a species sharing family and body
plan, so animation, camera pull-back and appetite suit the model.

**Indexing is not uniform**, and getting it wrong is silent:

| `[type]` | `[type - 1]` |
|---|---|
| `EVO_REQ_DATA`, `RAISE_DATA`, `EVO_GAINS_DATA`, `TRAINING_ANIM_IDS`, `TRN2_D_8008DA20` | `ITEM_TAKE_DISTANCE`, `EVO_PATHS_DATA`, `EVOCHART_ICONS` |

0.2.0 wrote Machinedramon's `ITEM_TAKE_DISTANCE` at `[114]`; the game reads
`[113]`, a zero. Fixed.

Types 64–66 land *inside* the shorter tables' stock extents (`RAISE_DATA` has
66 entries, `ITEM_TAKE_DISTANCE` 67, the training tables 68). Those slots are
dead padding — the highest evolution target the disc ships is **61** — so
authoring them is safe, and the verifier excludes them from its stock diff
rather than reporting them as regressions.

**The training tables** (`TRAINING_ANIM_IDS` `0x8008F050` in `TRN_REL.BIN`,
`TRN2_D_8008DA20` `0x8008DA20` in `TRN2_REL.BIN`) are `s8[68][2]` indexed by
raw type, so any type past 68 reads off the end. Without a fix, offense
training picks an invalid animation, and in TRN2 the frame byte it reads is
zero, which **soft-locks the offense session** (§9). Only the two offense
ticks read these tables (dw_decomp `src/trn/trn_off.c`, `src/trn2/trn2_off.c`);
the old "MP training" label was wrong.

0.2.0 fixed this in place: index 114 lands 92 bytes past the table, inside the
string `"Give it all you "`, and two disc patches rewrote those bytes. Correct
for one slot, unworkable for 51 — and it carried a bug. The patch rewrote only
byte `[0]` of `"e "`, so byte `[1]` silently inherited the string's space
(`0x20`). That byte is the frame the training impact lands on: `trn_off.c:137`
increments a counter per frame and compares it with `==` before firing the hit
FX. Machinedramon's wind-up therefore ran 32 frames where every other user of
animation 46 uses 10, and outside the `0x08..0x1E` range of the whole stock
table. Both tables are relocated now (§4.1.1) and the entry is authored as
`2E 0A`, leaving the string alone.

Requirements as authored: 5000 HP/MP, 500/500/400/400 stats, ≤5 care mistakes,
100 discipline, 50 battles, 35 techniques.

**Savestate hazard, fixed.** A session resumed from a savestate at boot never
runs `initializeHeap`, so the arena stayed empty and retargeted reads hit
zeros — the game died at PC 0 after one to four minutes. A per-VBlank check now
fills the arena on those boots too. Related: a savestate taken under a
*different* mod plan is poisonous on resume, because the old plan's patched code
persists in restored RAM.

**Move data.** The species' `DIGIMON_DATA.moves` are the disc's own, with one byte changed: Tankmon's
`moves[0]` goes from Spit Fire (2) to 1, because the species is not on Spit Fire's EFE list and a new form
starts on its lowest-power move (`MOVE_FIXES` in `gen_roster_mod.py`; `gen_roster_dw15.py` writes the same byte at
1.5's table). Every `gen_roster_mod.py` run, `--check` included, asserts that each non-empty move slot of every
roster species is on its EFE list, read from the disc (GAME.md 12.2); `tools/verify_roster_moves.py` proves it in game.

**Cup bracket.** The bracket portrait (GAME.md 15.5) is fixed by nine guarded code words in `STD_REL.BIN`'s
`STD_renderBracketDigimon` (`STD_BRACKET` in `gen_roster_mod.py`): the sheet comes from `(type-1)/64`, so Gigadramon
draws its own portrait (sheet 0 cell 63, the art's row 6), and the palette index is clamped to 111, so no type reads
past the 112-entry table; 112 keeps its portrait and row 0, the byte the stock read happened to return. 113 and 114
have no portrait in the art and draw sheet 1's effect-icon cells 48 and 49 instead; nothing new was drawn. The
projectile icon table (`STD_PROJ_ICONS`, 112 entries) has its four references retargeted into the arena at `0x5000`
(180 entries; it must end below `0x5100`, where sdd/train's EVL shard area starts, and the generator asserts it). Nothing
is baked: STD's own table stays in place, so `dw_roster.c` copies it into the arena on every VBlank while the patched
`lui` is resident (only during a cup) and adds donor rows for 112-114 (`STD_ICON_DONORS`). Copying every VBlank keeps it
right after a savestate load inside a cup, since the arena is not in the snapshot. The 1.5 edition (retired, 4.4) wrote the same nine
words (the function is unchanged in 1.5) but has no arena, so on 1.5 the projectile icon of 112 reads the next table's
first byte (a valid icon), and 113 its second, which then indexes the palette table at -1 (a junk 8x8 patch, no crash).
Machinedramon's battle-intro banner row (114) is now composed like 112 and 113: ム from Muchomon's row, ゲ from
Geremon's, ン from the "MON" suffix and ドラモン from Megadramon's, each asserted in the generator.
`tools/verify_cups.py --roster N` checks the portrait from the GPU commands; `--revert-fix` is the control.

**Cup eligibility.** Every roster species can register for cups (`tools/roster_cups.py`, data from both generators,
the work in `dw_roster.c`). The lists are in DG.SCN scripts 213 (File City's arena) and 102 (the yearly cup on map
106), reached through u16 offsets from the script's start, packed with no room after them. Nothing is patched on disc
and no stock list is in the package: a filter hook on `getScript` (0x80106218, beside `dw_house.cpp`'s and dw.content's, whose ids are
disjoint) serves a load of 213 or 102 itself, as the stock body would (the offset table row, whole sectors from
DG.SCN's cached start sector, read through the disc view so sector mods and 1.5's delta apply), checks the slot's
FNV-1a hash against the generator's, writes it to the buffer and rebuilds the list area there: stock lists
byte-identical, roster lists with the additions before the terminator, identical lists stored once (the six grade
cups share one entry list), packed from the area's start, every offset rewritten. The include carries per script the
slot size, the probe position, three probe values, three hashes and the added ids, nothing else; every generator
run (`--check` too) rebuilds the lists in Python from exactly those ids over the disc's bytes and fails unless
the result keeps every stock entry and adds only roster ids. Every list read goes through `getScript(ACTIVE_MAP_SCRIPT)`, so the
cached path checks too: a probe word (cup 0's entry offset) tells stock, rebuilt and anything else apart in O(1); a
stock buffer (the stock body loaded it, or a state from before the roster) is rebuilt there, a rebuilt one is left
alone, so a savestate or rewind never double-applies. A slot that is not the stock one (another disc, another mod) is
left as it is and counted (`roster.cups.unknown`): its cups keep the stock lists. The 1.5 edition registers the same
filter under its own plugin id (`dw.roster15`, the 1.5 callback skips 114; retired, 4.4); `gen_roster_dw15.py` checked that 1.5's
scripts 213/102 hash like stock and that 1.5's own species data gives the same additions. Script 213's lists then end
at 0x2F08 of its 0x3000 slot (0x2F00 on 1.5) and 102's at 0x2D18 (0x2D10 on 1.5). A savestate taken with the
other edition or with the roster off keeps that layout (counted as unknown) until the script is loaded again. The rules are the stock ones
of GAME.md 15.3, asserted against the stock partners on every run: grade cups and cup 10 by level and id, the element
cups by `special[0]`, the penalty lists of cups 0 and 1 by Ultimate (every roster Ultimate that may enter,
so Gigadramon and MetalEtemon, stock-listed in Grade C without one, take the Grade C penalty too). The hand-picked cups 18-22 take each species by
the stock look-alike in `CUP_ANALOGUE` (by body shape: Tankmon like Giromon, WaruSeadramon like Seadramon,
Machinedramon like Megadramon, and so on), not by the raise donors, which are gameplay donors. A species already on a
cup's stock list (63-66) keeps its stock place. Pools and unlocks are untouched. `py -3.12 tools/roster_cups.py` prints
the before/after diff of all 23 cups; `tools/verify_cups.py` decodes the lists from guest RAM after the load and checks
the same: every stock entry unchanged, only roster ids added.

**Versus portraits.** A roster partner registered on the save screen reaches versus mode, whose two portrait
renderers (`VS__renderSelectDigimonPlayer` in the EXE at 0x800F9124, `VS_renderFighterNamePlate` in `VS_REL.BIN` at
0x800574A0) take the cell from type-3 and the palette from 68-entry tables. Both first map the type through a 180-byte
table in the arena (`VS_REMAP`; since Task 9's Ruling V the 13 words per site are dw.core's and the table holds the
stock rows when the roster is off, 3.6 "Saves and pack variables"). The roster's rows (ids only, `vs_remap`): types up to 65 unchanged, Machinedramon (114
and the stock 115) to the sheet's Machinedramon cell, every other roster species to its `CUP_ANALOGUE` look-alike's
portrait. The name beside it is the fighter's own. 13 words per site; the type-115 special case is skipped, since cell
63 drawn as 66 is the same quad with an in-table palette. On 1.5 (no arena; both sites are byte-identical to stock
there) the same 13 words clamp every type of 66 and up to 66, the Machinedramon cell, so 1.5's own Veemon (114)
shows Machinedramon's portrait there (before, a garbage cell).

**Versus** (run 2026-11-15, `tools/verify_versus.py`: both pads, two cards, the Save Machine's registration, GAME.md
15.6). Three things the earlier work could not see, because the harness drove one pad and the port had one:
- *Two controllers.* `game.toml` `players = 1` and CMake `MAX_PLAYERS 1` built `PSX_MAX_PLAYERS` 1, so pad 2 did not
  exist and Battle Mode stopped at player 2's card prompt. Now 2 (the framework's default for two-player titles).
- *Machinedramon as player 2.* The `loadMMD` hook makes 114 load as 115; an NPC model slot is keyed by the type it was
  loaded with, so the slot said 115 while the fighter (type 114, `NPC_ENTITIES[0]`) looked for 114 and the match never
  started (black screen; as player 1, the partner slot, it played). `roster_npc_slot_hook` gives the slot's two other
  type-keyed doors the same rewrite for modelType 0 only: `getEntityModelComponent` (`0x800A254C`) and `unloadModel`
  (`0x800A23F4`), two `game.toml` entry hooks. The field never loads a 114 NPC, so nothing there changes.
- *Registrations with the roster off.* The saves only turned 114 into 115; a roster card's 63-113 registrations stayed
  raw and stock Versus mode drew them from palette bytes past its 68-entry tables (and read their move slots against
  another species' list). They are now written as stand-ins too ("Memory cards").
Proven: portraits are judged from the GPU commands (cell and palette row against the table in RAM and the remap): with
the roster, 114 drew cell 63 row 0 (Machinedramon), 105 Garurumon's cell, 112 Seadramon's, 68 and 113 Frigimon's, on
the fighter screen and the name plates, every remap value at most 66; matches 114 v 114, 105 v 114, 105 v 68 (and 114 v 68 on the build before the fix),
112 v 113 played to a result with the fighters loaded as their own types, back to the title, cards unchanged.

**Memory cards** (`dw_roster_saves.c`). A card names its partner by type, and with the roster off a type 63-114
indexes past every stock partner-line table. Control, before this [run 2026-11-15, `verify_roster_saves.py save` then
`off` on a build without it]: a card saved with Machinedramon (114) loaded with no mods with an invisible, nameless
partner whose `RAISE_DATA` row read past the table (`9af70000...`), and about 20 s after Continue it went into the
wild-poop state (7) with the tamer locked (state 6) and never left it (50 s and counting): play was over. A card
with Gotsumon (68) walked for a minute but still read its raise, evolution and gains rows from past the stock tables.

So a card never names a roster species. At the two save calls of `createSavegameChecksum` (filtered by return
address, as dw.content's save remap) the plugin writes the true values into the payload's spare bytes (`unknown4E1`, GAME.md
9.1), with a hash, and rewrites what the stock game would read as a species: the partner becomes its **stand-in**, a
stock partner of the same level from `k_save_stand_in` (`dw_roster_saves.inc`, written by `gen_roster_mod.py`'s
`save_stand_ins`, ids only); pstat 5 (the form Sukamon's cure evolves into, whatever the partner is now) and pstat 4 (a
tournament entry's species, when it is the partner's) become the stand-in of what they name; and a Battle Mode
registration of a roster species becomes its stand-in (114 becomes 115 on the stock edition, stock has no model
for 114; its move slots are translated like the partner's). Stand-in rules, in order: the raise donor when it is
also a stock sibling (a stock target of a stock source the roster wires the species from); else the raise donor (same
level, body plan and care row, asserted); else the sibling, then any stock partner of the level, sharing the most move
ids (114 -> MetalGreymon, 63 -> Leomon, 64 -> Megadramon, 65 -> Etemon, 73 and 87 -> Greymon, 100 -> Garurumon).
Never a special form (Numemon, Sukamon, Nanimon, Devimon, the targets EVL treats apart, `evl.c:1357`): their stock
code reads more state, and a Sukamon stand-in let the stock cure evolve into a stale roster type left in pstat 5. Each
stand-in must have a move a fresh evolution starts on (asserted). No stock species of the same level is wired directly
to or from a roster one, and the card does not know what the partner evolved from, so the brief's first two
preferences cannot apply as written; the generator prints every pick and its reason. Equipped moves are translated by
move id into the stand-in's own list (a slot means a different move under another type), the rest dropped, an empty
set given the move a fresh evolution would, the finisher the stand-in's own if it lacks the roster one. The disc
scripts store a species in no other saved pstat (op 0x22 `STORE_DIGIMON_TYPE` targets only pstats 5, 103 and 200, by
`scan_trigger_ids.py`'s decoder over DG.SCN and MAPHEAD.SCN; 103 and 200 are not saved).

Registrations live only in `SAVE_FILE` (`writeSavegame` never writes them), so a stand-in is in RAM only for the card
write: an exit hook on `MemCardSync`, filtered to the sync after each save's `MemCardWriteFile`, puts the true ids
back in both copies. Each remapped record carries its own proof in its unused tail (`RegisteredDigimon.unk20`, never
read: +0x20 `RV`, the true id, its three slots, an FNV-1a of the record's first 0x20 bytes as written); it is restored
at the sync, at `loadSavegame` and in Versus mode's buffer whenever that hash still matches, independent of the payload
block, so a card saved again on the stock game keeps the registrations it did not touch, and one made again on the
stock game (new stats and name) stays as made; one made again byte for byte the same (same species, stats, name and
moves) is restored, being the same creature. The 40-bit mask of 114s is still written and read, for cards from the
build before this.

*Exit hooks are not gated by the plan.* `psx_mod_function_exit` calls every registered exit callback whether or not
its feature is selected (`mod_runtime.cpp`, unlike entry hooks). The `MemCardSync` exit therefore acts only after a
roster save hook of this same save ran (`g_pending`, set by the checksum entry hook, which the plan does gate, and
cleared at the sync). Before, with the roster off, a stock save of a card carrying the block or tags had the true ids
put back in `SAVE_FILE` afterwards, and the next stock save would have written them raw: run 2026-11-15, `off --card
114` on the build without the gate read "card 115, SAVE_FILE 114/114" after the stock Sleep save.

*Editions.* The stock edition alone stores a 114 (1.5 leaves its own 114, Veemon, alone), so 1.5 never brings a 114
back: on roster-15 a stock Machinedramon registration stays 115 and keeps its tag, the partner and pstats 4/5 keep
their stand-in, and the stock edition restores them later (`foreign()`). Restoring it as Veemon would have let the
next 1.5 save write a raw 114 that the stock game cannot load. A stock Machinedramon *partner* continued and saved on
1.5 is saved there as MetalGreymon (the block is rewritten for the live stand-in), so it does not come back on the
stock edition [inferred, by code]; a registration does [run, below].
At `loadSavegame` (`0x80112D84`), after the caller has checked the sum, the block is applied to both copies (the save
machine later copies `saves[1]` over `saves[0]`) only if each hashes to the stored value: the card is then byte for
byte what the roster save wrote, so nothing newer can be overwritten. Versus mode reads registrations from the card
without `loadSavegame`; an entry hook on `countRegisteredDigimon`, called right after they are copied to the VS buffer,
restores the 114s there when the buffer matches a validated copy. A stock save rewrites the payload from the live game
(playtime, clock, the partner) and carries the block over untouched, so the hash fails and what the player then had
stays. The hash leaves out the spare block, the checksum and what dw.content's save remap rewrites at the same call
(positions, poop piles, screens, waypoint tail), so the hooks may run in either order; any new rewrite of the save
buffer at that call must stay inside those excluded ranges or update `covered()`. A stock partner saved with the roster
on is written exactly as stock writes it, except that a stale block from an earlier roster save is cleared (27 bytes
that stock would have carried over). Cards written by a roster build before this change (raw 63-114, no block) still
break the stock game until saved once with this build. The card title (`DIGIMON_NAME(partnerType)`, written before the
checksum call) still names the roster species; it is display only.

**Digimon World 1.5** got the same (retired in Part 6 Phase B, 4.4), under plugin `dw.roster15` (a `[[plugin]]` line under `roster-15`, from
`gen_roster_dw15.py`). Plain 1.5 does hold rows for every roster-15 species (Agumon's raise and training rows as
placeholders, no evolution paths), but its own `setDigimonRaised` banks species 63-107 at `0x262 + species`, on
treasure-chest triggers, and every evolution calls it (`evl.c:1489`); with roster-15 off, Sukamon's cure into a
roster-15 type marks a chest as taken, and Tankmon's move fix is gone. 1.5 keeps the payload layout and every hooked
site: `gen_roster_dw15.py` asserts that `createSavegameChecksum`, the save, sync and Continue call sites are stock
bytes on 1.5, that `loadSavegame` and `writeSavegame` differ only in `DIGIMON_DATA`'s address, that techniques 0-0x39
of `MOVE_DATA` are stock at 1.5's `0x8012ABEC`, and that every stand-in is a stock partner of the same level on 1.5.
The 1.5 edition reads `DIGIMON_DATA` at `0x801F4300`, leaves 114 alone (Veemon, partner and registrations) and writes registrations of 63-113 as stand-ins like the stock edition (its sync and Versus hooks are registered for `dw.roster15` too; `gen_roster_dw15.py` checks `countRegisteredDigimon` and `MemCardSync` are stock bytes on 1.5).

Proven [run 2026-11-15, `tools/verify_roster_saves.py`, every verdict from guest memory or the card]. Controls first,
on builds without the change: a Machinedramon card loaded on the stock game locks the player out (above); the review's
case, Gotsumon (68) cured of the virus and later evolved into PlatinumSukamon (73) with pstat 5 still 68, saved as a
Sukamon stand-in with pstat 5 = 68, and the stock cure turned it into type 8984 (the gains row read past the table)
without giving control back; on plain 1.5, a roster-15 Sukamon caught from Gotsumon, and a Tankmon saved later in that
game with pstat 5 still 68, both cured into Gotsumon and set trigger 0x2A6, a treasure chest.
With the change: `save --register` with 114, 68, 105, a Sukamon caught from 68 and the review's 73v68 wrote cards
naming 12, 17, 22, Sukamon and Greymon (5), pstat 5 = 17 where it was 68, and the 114 registration as 115 while
`SAVE_FILE` kept 114 in both copies after the write. `off` (no mods) Continued each as that stock partner, every
equipped move on its own list, no saved pstat naming a roster species, the registration reading 115; each walked, won a
battle, opened the field menu, and where pstat 5 was set, the cure (routine 2's two writes) evolved it into Gabumon
(17) with only the stock raised flag 0x211 set; each saved again through Sleep. `on --card T` restored type, `Stats`,
learned moves, name, lives, triggers and pstats exactly (`PartnerPara` but for the field's ticking timers) and the
registration as 114 in both copies; `on --card T_off` found the stale block on the card, the load hook counted it
stale, and the stock partner stayed. A tournament entry (pstat 4 = 105) was saved as 22 and came back as 105. Versus
mode (title, Battle Mode, player 1's card) loaded the registration as 114 with the roster and 115 without; the harness
drives pad 1 only, so player 2's card and the fighter selection screen were not reached. `mkstock` + `stock`: a card
the stock game wrote loads unchanged with the roster on, and a stock partner saved with it is written as the game holds
it, the spare bytes untouched. On 1.5 (`--dw15`): a roster-15 Sukamon caught from Gotsumon and a Tankmon saved with
pstat 5 = 68 were written as Sukamon/Ogremon with pstat 5 = 17; plain 1.5 cured both into Gabumon setting only 0x211,
played and saved; roster-15 back restored both exactly, and kept the stock partner on the re-saved cards. Not run:
savestates and Rewind across a card save (no state is held [inferred]), the roster and the new maps together.

Regenerate: `py -3.12 tools/gen_roster_mod.py` (`--check` verifies only).

### 4.2 `dw.vanilla.trainer` — 15 features

Ten features neuter one raise-sim tick function each by rewriting its first two
instructions to `jr $ra ; nop` (every target returns `void`, so no caller reads
a result): hunger, tiredness, sickness, unhappiness, death, two lifespan
drains, post-battle tiredness, pooping, poop weight loss.

**Battle Stat Gain** — three integer sliders over `STAT_GAIN_FACTORS`
(`0x801344D0`, indexed by enemy count − 1; vanilla ships `{10, 12, 16}`).

**Perfect Training.** The training slot machine *is* the entire grading system
— there is no timing or accuracy check. `TRN_tickSlotMachine` case 5 scores the
three reels into a payout, and the award functions apply it as a straight
percentage: `gain = base × payout / 10`.

| Reels | Payout | Effect |
|---|---|---|
| no match | 5 | **0.5×** |
| any triple | 20 | 2× |
| triple matching the trained stat | 40 | 4× |
| triple 7 | 100 | **10×** |

Rewriting the three lower immediates to 100 makes every session pay the jackpot
rate while reels and sounds behave normally — six `disc_user` patches (three per
overlay). Caveats, both in the feature description: it only affects sessions
that actually run the minigame, and a fully exhausted partner still earns almost
nothing.

**Training Multiplier** (2×/3×/5×/10×). `PARTNER_PARA` carries the game's own
boost trio — flag, value, timer — that boost foods set. The **flag** is a per-stat
bit mask (1 Off, 2 Def, 4 Speed, 8 Brains, 0x10 HP, 0x20 MP), and a stat's gain
scales by `value / 10` while its bit is set (the timer is not consulted).
`tickPartnerNormal`'s expiry block at `0x800A9034` clears flag and timer when
the timer runs out; four patched instructions make it *write* the boost
instead, with all six bits set. The base register is established four instructions earlier and is not
clobbered — verified by disassembly. A real boost item still wins while its own
timer runs.

**Lucky Reels.** Before each spin the machine rolls an assist level from a
ten-byte table (`00 00 00 00 00 01 01 01 01 02`). Half the time (level 0) the third
reel is pushed off a would-be triple, so no triple lands. Level 1 helps the reels
match but pushes the third off 7-7-7. Only one roll in ten (level 2) makes it
actively scan for a seven, and only that can land triple sevens. Filling the table with
the highest level makes it hunt every spin, so the reels genuinely land on
jackpots and the player still stops them. A fair-play alternative to Perfect
Training. Two `disc_user` patches.

**Guaranteed Item Drops.** `dropChance` (+0x22 in each `DIGIMON_DATA` record)
raised to 100 for every species. 157 needed patching; slot 114 is deliberately
skipped because the roster package owns that record (§7.2). The 1.5 edition, `dw15-guaranteed-drops`, was
retired in Part 6 Phase B (§4.4).

Regenerate: `py -3.12 tools/gen_trainer.py`.

### 4.3 `dw.vanilla.qol` and `dw.vanilla.gameplay`

**QoL** — partner lifespan (four `addiu $v0,$zero,360` initialisers; the
immediate is sign-extended, so 9999 is the ceiling) and world-clock speed
(`tickGameClock`'s speed read), plus the three features below. Each has its own
generator (`gen_save_anywhere.py`, `gen_text_speed.py`, `gen_walk_speed.py`);
`gen_qol_mods.py` imports them and owns their player-facing descriptions. All
three are byte-identical in 1.5's executable and run with 1.5's feature `dw15`.

**Save Anywhere** (4 `main_exe` writes). The stock game saves only through
sleep, and the sleep path (`partnerTickSleep` case 5: `sleepRegen`,
`handleSleeping`) skips to the wake hour, ages the partner and resets its timers
before the save menu opens; case 7 also rolls `handleSpecialEvolutions(2)`. The
game already has a save without sleep: `openSaveMachine` (`0x8011381C`, script
op 0x30) and `tickSaveMachine` (`0x801138B0`). Its menu 0x45 "Do you want to
save?" runs 0x3F/0x40/0x41, the same `writeSavegame` + `MemCardWriteFile` path,
card checks and retry screens as the sleep save.

| Address | Function | Change |
|---|---|---|
| `0x800BA2A4` (80 B) | `handleGameMenuSelection` case 6 (Sleep) | not sleepy (`MENU_OPTIONS[6].disabled & 3`, `0x80123ED6`): `openSaveMachine`, `TARGET_MENU` 0x45 unless it chose 0x44 (no card), `TRIANGLE_MENU_STATE` 6. Sleepy: the stock sleep code, moved up three words onto case 5's identical tail |
| `0x800B7FB4` (52 B) | `tickTriangleMenu` state 6 | close UI box 0 as states 2/3/5 do, then tick `tickSaveMachine` each frame; when it returns 1 the stock store sets state 0 and the menu reopens |
| `0x800B95A4` (4 B) | `tickPlayerMenu` exit | stores state 4, not 6; stock state 4 is the same code, so state 6 is free |
| `0x800B7CB8` (4 B) | `addGameMenu` | not sleepy stores 2, not 1, in `MENU_OPTIONS[6].disabled`. `renderGameMenu` greys only on `== 1` and `tickGameMenu` buzzes only on `& 1`, so Sleep draws and sounds enabled |

Every `TRIANGLE_MENU_STATE` writer in both executables and all 16 overlays of
both discs was enumerated: nothing else stores 6, and no branch lands inside a
patched range. The menu stays open, so the clock stays stopped. The gate is the
sleepy bit (`PARTNER_PARA.condition & 1`), not tiredness. The `disabled` byte
has three readers (those two and the gate) and three writers: `addGameMenu`,
`tickGameMenu` (0 when sleepy) and `setSleepDisabled`, which only runs while
game time runs, so never with the menu open. `addGameMenu`'s other caller,
`tickInventoryUI` on Items cancel, runs with the clock stopped and stores the
same values. With the feature on, Sleep no longer looks greyed out when the
partner is not sleepy; the ZZZ bubble is the cue.

**Text Speed** (4 `main_exe` words). There is no typewriter effect.
`tickTextboxHandling` (`0x80100258`) calls `drawTextboxStrings` (`0x800FFA4C`)
once per game tick, which draws one line of a full-width box, and X is ignored
until the page is done. A box built with flag 0x80 then zooms in for five ticks
(`createAnimatedUIBox`) before its first page flips in.

| Address | Function | Change | Option |
|---|---|---|---|
| `0x800FFB10` | `drawTextboxStrings` | lines per tick, full-width boxes: 1 → 16 (the loop still stops at the page end) | Fast, Instant |
| `0x80100FFC` | `setupDialogueBox` | `ori $v0,$s0,0x80` → `0`: no zoom flag | Instant |
| `0x80101E20` | `scriptSetTextboxSize` | same | Instant |
| `0x80109C98` | `setupNewGameDialogueBox` | flags 0x81 → 0x01 | Instant |

Without 0x80 the box takes the `createStaticUIBox` path stock already uses for
dialogue with no owner. The flag is dropped only where dialogue boxes (0x21/0x81)
are built, because they close through `removeStaticUIBox`; menu boxes
(0xE1/0xF1) close through `removeAnimatedUIBox`, which a static box cannot
finish. Measured in VBlanks, vanilla and 1.5 alike: a new message box appears in
21–27 stock, 18 Fast, 3 Instant; an interview page after X in 9–12 stock, 6–9
with either. The text in VRAM is byte-identical to stock. What does move:
non-blocking text (`TEXTBOX_CLOSE_MODE` 1) returns to its script up to ~18
VBlanks sooner, auto-closing text stays up longer (its countdown starts at the
script op), Instant drops the box-open sound, and an X pressed a few frames
after a box opens counts. A whole page per tick pushes more than 50 glyph
uploads through `drawGlyph`'s 50-slot ring at once: fine in this port,
unverified on hardware. A shop (the Market Manager in Gear Savanna: his
question, Buy/Sell, the item list, the amount box, a purchase), the field Item
menu and widescreen dialogue were run with each option on both games: every
page, menu text, branch and the purchase match stock. The shop's 6-row list
draws in 1 call instead of 6. The `scriptSetTextboxSize` site has not been
reached in a test; no caller was found.

**Battle End Freeze Fix** (`end-box-fix`, 4 `disc_user` writes and 1 `main_exe` write). A win whose Brains gain crosses 700, 800, 900 or 999 froze the end-of-battle box, on stock and on 1.5. It is on by default, as are the four fixes below, and `dw15` makes the same writes. The message's row count was wrong, the reader stopped on the digit 0, and the font has no `%`. `GAME.md` 12.1 has the mechanism, every write and what was tested.

**Four more stock bug fixes**, each its own default-on feature in the same `Fixes` group, built from `BUGFIXES` in `tools/gen_qol_mods.py`. Each write is one instruction; the generator checks the stock instruction in the owner's exe (or, for the EVL write, disc) and writes the bytes it read as the guard. `GAME.md` 12.2 has each mechanism and what was run; `tools/verify_bugfixes.py <mode> [--off]` is the proof.

| Feature | Writes | What changes |
|---|---|---|
| Jukebox Freeze Fix (`jukebox-fix`) | 1 `main_exe` | `padWithSpaces` 0x800FF54C: `bne a2,zero` becomes `bgtz a2`, so a count below 0 pads nothing instead of looping until it wraps |
| Lost Techniques Fix (`tech-wipe-fix`) | 6 `main_exe` | `unlearnMove` 0x800E674C-0x800E67A8 keeps the bits to clear in `a0` as a 32-bit value (44/48: bits 12 and 16 of word 1, built by `lui a0,1` in a delay slot and `ori a0,a0,0x1000`; 55/57: `lui a0,0x0280`) and ANDs with `nor a0,a0,zero` |
| Sleep Healing Fix (`sleep-heal-fix`) | 2 `main_exe` | `sleepRegen`'s HP and MP clamps (0x800A6FEC, 0x800A700C) re-read the sum with `lhu`, not `lh`: two non-negative int16 values sum below 65536, so a sum past 32767 now fails `< max` and is clamped |
| Evolution Item Fix (`evo-item-fix`) | 1 `disc_user` | `EVL_REL.BIN` 0x80063AF0, the delay slot of `EVL_applyEvolution`'s last branch: `nop` becomes `sb zero,-27866(gp)`, the address the function reads `HAS_USED_EVOITEM` from. It runs after every check of the flag, so the item's own evolution still skips its gains |

The three `main_exe` fixes byte-patch their functions, which then run interpreted, not compiled; all three are short and rarely called. 1.5 keeps those bytes (`tools/check_dw15_compat.py` (removed in Part 6 Phase B)). The EVL write lands in a sector 1.5's delta owns, though 1.5 keeps that instruction, so `dw15` makes the same write itself (`gen_dw15_extras.py`) and `evo-item-fix` gives way, as `end-box-fix` does.

On 1.5 [run; the `--dw15` mode went with 1.5's retirement], `tools/verify_bugfixes.py --dw15` (each run first confirms 1.5 is the game running: 0x800ED2A0 holds `lui v0,0x801F`, stock `lui v0,0x8013`): all nine `main_exe` words read back fixed from guest memory, and stock with the fix off; the EVL word read `sb zero,-27866(gp)` while the overlay was resident during an evolution. Sleep: HP and MP ended at 9999, and at -29261 with the fix off. Tech wipe: only the picked move went (16), and with the fix off the pick (3) took 16-19 with it. Evolution item: the flag went 1 to 0, the item's evolution skipped its gains and the next one raised them. The jukebox mode was not run on 1.5; its word read back fixed.

The roster's own clear of the flag (`dw_roster.c`, §4.1.3) still runs when the roster is on; both write 0, so they do not collide. `evoitem --roster` [run]: the EVL word read fixed, the flag went 1 to 0, the item's evolution skipped its gains and the next raised them. That run sets the flag after the sequence has begun, as the item does: set while the partner idles, the roster clears it before the evolution starts.

**Run Speed** (`walk-speed`, 3 `main_exe` writes, 2 live). The game already
runs by default: a held direction plays anim 3 (run, 50 units per logic frame),
R1 plays anim 2 (walk, 20). There is no speed variable; movement is root motion
applied by `tickAnimation` (`0x800C1C64`). The feature gives the tamer extra
whole frames of movement while running.

| Address | What |
|---|---|
| `0x80114334` (84 B) | `tamerTickOverworld`'s jump table: the 21 case labels become the callees (tail-call stubs for states 1, 9 and 13, whose delay slot sets an argument) |
| `0x800A9CAC` (240 B, one per speed) | `tamerTickOverworld`: `jr` → `jalr` dispatch, which frees the case blocks. State 0 calls `tamerTickWalkingState`, then at most once, if `TAMER_STATE` 0, `IS_SCRIPT_PAUSED` 1 and the tamer's anim is 3: `tickAnimation`, `tickCameraFollowPlayer`, `tamerTickWalkingState`. 1.5x takes the step only on odd libetc VSync counts (`0x80116B30`) |

Each extra step is a full stock frame, so collision is probed before it and
exits, talk, chests and pickups are checked after it. Only the function itself
and `tamerTick`'s `jal` reference the function and its table (both executables,
every overlay on both discs). Measured: 2x is 99.7 units per logic frame (stock
49.5), 1.5x alternates 100/50, R1 walking stays 19.8, and every 2x position is
every other stock position, wall slides included. With widescreen on, the
tile streaming after every camera call is the same sequence as at 1x. The
partner keeps its own pace: 310–600 units behind after a short run (stock
~230); after a ~7500-unit straight run it is ~3300 behind at 1.5x and ~4400 at
2x. Closing to ~320 took ~3.5 s at 1.5x and ~4.6 s at 2x; in another 2x run
it was still over 350 behind after 5 s. It never gets stuck, and an exit
places it next to you. Scripted walks (`tickEntityWalkTo`, which stops on reaching a tile) are
untouched, since a doubled step could overshoot. The parity trick assumes
3-VBlank logic frames; lagging frames lock 1.5x at 1x or 2x for a while.

**Gameplay** — Tech Mastery (the `random(100)` immediate in the move-learning
roll) and Evolution Unbound (scales the six stat requirements across all 63
`EVO_REQ_DATA` entries; `-1` means "not required" and is preserved, and weight
is deliberately untouched because it is an exact target, not a floor). The 1.5
edition is in §4.4.

### 4.4 `dw.1_5` — Digimon World 1.5 (Test Build 1.3.1), retired

**Retired in Part 6 Phase B.** The package `dw.1_5` is gone: the standalone 1.5 game edition, with its four features
(`dw15`, `dw15-guaranteed-drops`, `dw15-evolution-unbound`, `dw15-native-evolution`), its plugin `dw.dw15`
(`dw_dw15.c`, the cards in `saves/dw15/`), and every 1.5 edition of another package: `glade-15`, `factory-15`,
`market-15` and `roster-15` (with its `dw.roster15` plugin). Gone with them are `check_dw15_compat.py` (it only
compared the original features against the 1.5 disc), `gen_dw15_extras.py`, `gen_newmap_dw15.py`,
`gen_roster_dw15.py`, `verify_roster15.py`, `verify_endfix15.py`, `verify_dw15_states.py`, `make_dw15_fixtures.py` and
the `--dw15` modes of the verify tools. The fixtures that script made are in `C:/Users/boura/dw15-fixtures`, frozen: they
cannot be remade. What 1.5 changes in the game is still documented in `GAME.md` (the 1.5 sections), and the
way it was run and tested is in git history (the commits before `retire 1.5`).

What stays is the **1.5 Digimon toggle** (`dw.dw15digimon`, feature `dw15-digimon`, §3.6 "Part 2"), the converter
behind it (`content/dw15_prepare.cpp`, `dw15_convert.*`, `tools/dw15_image.py`, `dw15_scratch.py`) and the 1.5 save
converter (`content/dw15_saves.*`, §3.6 "Part 6 Phase A").

**Where the BPS went.** `assets/digimon_world_1_5_test1.bps` and its two font licences
(`licenses/LICENSE-OFL-ArkPixel.txt`, `LICENSE-OFL-Cubic11.txt`) moved, byte for byte, to
`mods/preloaded/packages/dw.dw15digimon/1.0.0/`. The package holds the `[[disc_delta]]` under a second feature,
`dw15-patch`: hidden, `default_enabled = false`, never ticked, so the delta never patches the played disc (a
`disc_delta` patches while its feature is on). `content/dw15_prepare.cpp` opens it by name,
`mod_runtime_open_patched_disc("dw.dw15digimon", "dw15-patch", disc)`, whatever the feature's state, to read 1.5's
sectors. With the toggle off the plan is what it was before; with it on the game runs the stock executable and the
stock sectors. `verify_setup_package.py` (`MOD_PAYLOADS`) and `verify_disc_patches.py` pin the files at the new
paths with unchanged hashes. `gen_content_core.py` writes the package.

**Migration** (`dw_content.cpp`, `retire_dw15` and its helpers, at `dw.content` activation). A `state.toml` that enables `dw.1_5/dw15` is a returning 1.5 player. The runtime keeps a selection for a
package it does not know verbatim ("mod selection kept but inactive: dw.1_5") and writes it back, so the entry stays
in the file, dormant. When `<mods root>/dw15-retired.txt` does not exist:
- the toggle is off: `psx_mod_feature_enable("dw.dw15digimon", "dw15-digimon", 1)` and `psx_mod_save_selection()`,
  then the file is read back to check the toggle is there (a netplay match's selection is never written; a failure
  turns the toggle off again, logs "1.5 retired: ... nothing changed" and leaves the marker unwritten so the next start
  tries again). The marker is written, the message goes to the plan log, and the screen shows "1.5 retired: toggle
  on next start, see mods/dw15-retired.txt" for 10 s (the on-screen line holds about 63 characters; the marker and the
  log hold the whole text). The next start builds the pack and Phase A's converter takes the 1.5 saves across;
- the toggle was already on: only the marker is written;
- an unreadable `state.toml` logs and changes nothing.

The marker makes it once: a player who unticks the toggle afterwards keeps it off. A `state.toml` without
`dw.1_5/dw15` never writes anything. Tests: `verify_dw15.py retired` (positional mode, `dw15_verify_toggle.py`;
four cases: the 1.5 player's file and a 1.5 card, over two starts, the second building the pack and converting the
save; the toggle off with the marker staying off; a state without `dw.1_5` writing nothing; `dw.1_5` with the toggle
already on getting only the marker).

**Testing the toggle after the retirement.** `verify_dw15.py toggle` used to compare the toggle-off `mod_plan` with
a `--baseline` build's (`build-p2-release`). Those plans differ, but not because that build bundles `dw.1_5`, as an
earlier note here said: a package with no enabled feature never enters the plan text (`mod_packages.cpp` resolve,
`has_enabled_feature`). The difference most likely predates this branch: packages on by default since that build, such
as `dw.house` (Part 5), are in this tree's plan (not measured). The check is now self-contained and `--baseline` is
gone: the toggle-off plan equals a run's with no `mods/generated` and a run's with `dw.dw15digimon` moved out of
`mods/bundled`; only that package's own entry could tell them apart, so the toggle-off plan has no `dw.dw15digimon`
entry. The kept test modes are `thin_slice`, `toggle`, `stale`, `convert_fault`, `dup_id`, `retired`,
`stale_package`, `fresh`, `smoke42`, `evolve_15` and `levels_fight`; `with_dw15` is gone.

**1.5 disc facts the converter reads** (kept: they describe 1.5's own files).

**The executable.** 1.5's `SLUS_010.32` is 0xB9000 bytes of text against
0xA4800, with 25,189 bytes changed inside the stock range. Its entry point
`0x80135000` is a stub in what the stock game uses as BSS. It copies three
blocks out of that staging area and jumps to the stock entry `0x800A4240`:

| From | To | Bytes |
|---|---|---|
| `0x80135100` | `0x801F0000` | 40960 |
| `0x8013F100` | `0x801FA000` | 12032 |
| `0x80142000` | `0x80089000` | 30720 |

After entry the staging area is ordinary BSS again, so the game's variables
there (`MOVIE_COMPLETED`, `PARTNER_PARA`) keep their stock addresses. Before
entry it is code, which is why the cheat engine now waits for the game's entry
point (`psx_cheats.c`): "Skip all movies" pokes `0x80135304` every frame, and
during the BIOS load that byte is part of the block copied to `0x801F0204`.

**Patching 1.5's data.** `main_exe` patches are applied when the game first
reaches the stock entry `0x800A4240`, after the stub has run. So a patch on
data 1.5 relocated targets the live copy, never the staging area, and is
guarded with 1.5's bytes. Where the tables live in 1.5, read off its code:

| Table | Stock | 1.5 |
|---|---|---|
| `DIGIMON_DATA` | `0x8012CEB4`, 180 × 0x34 | `0x801F4300`, 384 × 0x34 |
| `EVO_REQ_DATA` | `0x8012ABEC`, 63 × 0x1C | `0x80089020`, 0x1C per row, indexed by target |
| `EVO_PATHS_DATA` | `0x8012B66C`, 0x0B per row | `0x8008CF20`, 0x18 per row |
| `EVO_GAINS_DATA` | `0x8012B2D0` | `0x8008BA20` |
| `RAISE_DATA` | `0x801225BC` | `0x801FA01C` |
| `FILE_OFFSET_TABLE` | `0x8011FE1C` | `0x801F1000` |

**The `0x80089000` block is re-read from disc.** It is a 30720-byte block
starting "DTBL". 1.5's executable carries one copy at file offset 0xB2000
(LBA 170423 on the 1.5 disc), which the stub copies at boot. The disc carries
another at LBA 168481, past the stock end and in no ISO9660 directory. The
training overlays load at `0x80088800` and overwrite it; 1.5's guard at
`0x801F9C00` then reloads it with `readFile("MODTBL.BIN")` and bumps a
counter at `0x801F9ED0`. So a change to a table there is two `disc_user`
writes, one per copy, and no `main_exe` write: `main_exe` writes are
re-applied unguarded after a savestate load or rewind, which would poke
whatever overlay is resident.

### 4.5 `dw.evoguide` — Evolution Guide

**1 feature, no patches, no hooks, 1 plugin** (`dw.evoguide`, `dw_evoguide.c`),
off by default. F2 or Select + L3 shows a panel with every evolution target of
the partner, each requirement group the chooser scores (care mistakes, weight,
stats, the one bonus condition) with the partner's value, the needed value and
met or not, the groups met out of the three needed, the evolution timer against
the level's threshold, and the target the chooser would return right now.

**Reading.** The chooser lives in `dw_evolution.c`: `dw_evo_model()` (declared
in `dw_evolution.h`) applies the dispatch thresholds 6/24/72/144
(`partner_impl.c:2111-2122`) and calls `dw_evo_choose()`, the same function the
content system's native choosers run in the game (§3.6, "Native choosers"), so
the panel's pick is the game's pick by construction. Its quirks are the stock
ones: the raised rule compares against the best so far, Rookie and Champion keep
the stat total of a losing qualifier (GAME.md 12.2), the Rookie chooser falls
back to Numemon at evoTimer 96, a qualifier with no stat requirement divides by
zero (no `break` is emitted, so LO reads -1), and a stock Fresh partner gets
`getFreshEvolutionTarget`'s mapping (a pack Fresh its first candidate, §3.6).
`hasDigimonRaised` is `dw_species_raised()` in `dw_roster_flags.c`, the one
function the roster's replacement and the chooser call, so the answer follows
whichever bank is live. Nothing is written to guest memory. Closed, the plugin
computes nothing.

The tables are the content system's arena (§3.6): the wide paths, `EVO_REQ`,
`EVO_GAINS` and `DIGIMON_DATA`. The roster's rows, Evolution Unbound's walls
(data patches of stock rows) and any other rewrite reach them through the fill.
With the arena not filled this session (1.5) the panel says it is not available.

**Digimon World 1.5: unavailable.** 1.5 runs its own choosers (§4.4, seven
targets per row, its own tables), which nobody here has transcribed. The gate
is the item-drop roll's `lui` at `0x800ED2A0` (`0x8013` stock, `0x801F` on 1.5,
the word the cheat engine already gates on); on 1.5 the panel shows one line,
"Not available on Digimon World 1.5."

**Drawing.** The framework's game HUD layer (`psx_host_set_hud_draw_cb`,
OpenGL only; the overlay draw callback and the input sink belong to the
in-game menu). The VBlank callback formats the model into text lines under a
spin lock; the draw callback, on the GL thread, rasterises them with the
public-domain font8x8 set that `host_osd.c` uses, uploads one texture and
blends it at the largest integer scale at which the whole panel fits the window
inside a 16-pixel margin (1x only when 2x does not fit; 2x for a six-target
panel at 1280x720), 16 pixels from the left edge, vertically centred. Its own GL objects are
made on first draw and remade when the context changes; every piece of GL
state it changes is read first and put back. No framework change.

**Input, and no pause.** F2 comes from an SDL event watch (added once, from the
pad transform, so SDL is up), which also sees the debug server's `host_key`.
Select + L3 comes from a pad transform on player 1, so remaps and keyboard-as-
pad count and the debug host pad layer reaches it; while both are held they
read as released to the game, and otherwise the transform returns the stock
pad. F9, the suggested key, is the framework's fast-forward toggle
(`host_keymap.c`); F1-F5 are bound by nothing in the PSX runtime or recomp-ui,
and Select + L3 by none of the framework's pad shortcuts (Select + R3 / R1 /
L1). The game is not paused: the panel takes no input but its toggle, so
nothing can leak, and the values move live. A pause would also need the toggle
read inside the host pause loop, where neither the transform nor the VBlank
runs. The transform's boot type is digital, as `game.toml` `[controller]
default_mode`.

**Tests.** Debug command `evoguide` (`mod_cmd`): `open`, `close`, `state`,
`t <i>` (one target as JSON) and `lines` (the panel text).
`tools/verify_evoguide.py` (phases `stock`, `roster`, `idle`, `dw15`) compares
every target, value and met flag against its own Python transcription of the
decomp reading guest memory, checks the panel's pick against the game's own
`EVOLUTION_TARGET` after shaping the stats, and shoots the composed window at
4:3, 16:9 and 21:9 with `present_shot`. Phase `hidden` runs two games with a pack that sets `chart.hidden` on a stock
Digimon: hiding one of the partner's targets drops it from the model and the text and leaves the rest
in order; hiding the partner replaces the panel with "Not available: this Digimon is hidden."

**Hidden Digimon.** `hide_hidden` runs on the model right after `dw_evo_model`, so the panel text and the
`state`/`t <i>` views agree: it drops each candidate for which `dw_content_hidden_species` (`dw_content.cpp`:
`content_chart_hidden` on the species' key, `DW_EVO_UNBOUND(entry)` for a pack Digimon with no slot) is true, blanks a
hidden "from" name and a hidden pick's name (`pick` becomes -1), and turns a hidden partner into the not-available
panel. Only the display changes; the chooser still scores every candidate. Without packs it returns 0 and the model
is untouched.

---

## 5. Widescreen

**Native-wide is what ships since 0.3.2** (`[widescreen] native_wide = true`).
The defects catalogued in the widescreen survey are fixed by three game
plugins -- `dw_ws_backdrop.c` (fade plate, parked HUD, the clock and the field
gauges each as ONE widget, the battle bars' slide table, and every other
full-screen plate or mask band via one ordering-table walk),
`dw_ws_camera.c` (both camera clamps, the tile-ladder shift, the load-time
nudge, the per-frame clamp, narrow-map centring, the widened visibility
cull, fishing's camera limits), `dw_ws_sliver.c` (on OpenGL, and on
Software at 21:9, the whole backdrop drawn from texture banks built from the tile file read off the disc; elsewhere the fifth
backdrop column, uploaded as a stacked VRAM sliver whenever the game's
four-column ring falls short, from the same host copy) and `dw_ws_world.c` (keeps a field
frame wide through a synchronous tile reload), plus `dw_ws_weather.c` (snow
and mist copied into the reveals) -- and one framework primitive
per need (`mod_function_exit_funcs`, `psx_mod_ws_native_wide_offset`,
`psx_mod_vram_write`, `psx_mod_set_world_scene_predicate`, live-palette
texture banks). Section 5.0c has the 0.4.x pass and its numbers, 5.0d the
plates and weather, 5.0e the codegen culls, 5.0f the bank backdrop, 5.0g why there is no per-map camera table, 5.0h 21:9, 5.0i fishing. The
wider field of view is rendered into a genuinely wider framebuffer (320 -> 426
at 16:9, `EXTRA = 2 * round(W*(3n-4d)/(8d))`) and presented 1:1. Nothing is
stretched, so the entire "screen-space 2D renders stretched" problem class —
which is what W2 below exists to fight — does not arise.

**A player cannot select squash.** It is what shipped through 0.3.1, but the
mode is fixed at codegen (`game.toml [widescreen] native_wide`), and the mod
offers only an aspect. The untitled text at the end of 5.0g and section 5.2
describe squash and are kept
because the code is still there and still gated, not because anyone can turn
it on.

**16:9, 16:10 and 21:9 are offered; 21:9 only through texture banks.** The
reveal per side is `(w*(3n-4d) + 4d) / (8d)`, so at w = 320 that is 32 px,
53 px, and 120 px for 21:9. The tile ring covers 512 px and needs the
origin's leftslack in `[m, 192-m]`, an interval that is EMPTY for `m > 96`;
the 106 px sliver lifts the practical bound to about 78. 21:9 clears neither,
so it is served by the bank backdrop (5.0f) alone: `dw_ws_camera.c` lifts its
margin cap from 64 to 120 (`DW_MARGIN_BANKS_MAX`) only while banks draw the
map on screen (`dw_ws_banks_active(m)`, asked every frame). Where banks are
refused (Vulkan, netplay's CPU-authoritative path) the
framework still presents 21:9 -- there is no runtime fallback to a narrower
aspect -- and the ring tier runs at 64: the inner 64 px of each reveal are
covered as at 16:9 and the outer 56 are not (5.0h). Nothing wider than 21:9 is
offered. The game ships its own copy of the
framework's widescreen manifest, under `mods/preloaded/packages/`, which
declares the game's plugins and repaint patches and carries that text. If the builtin's version is ever bumped past 1.0.0 the override stops
applying silently, because the loader takes the highest semver.

### 5.0 The native-wide measurement (what actually got checked)

Native-wide was tried on this game once before and rejected for "stale side
strips, boundary void and torn menus". Re-measured with `tools/dwgame.py`
(`enter_game()` plus a fixed 14-step walk plan, so the survey reproduces), on
both renderer backends:

* OpenGL and software agree to **0.1%** per scene on every measure below, so
  none of this is a backend artefact. Both present `path=wide, present_w=426,
  wide_fellback=0` for every sampled frame.
* The 4:3 image aligns to wide columns **53..372** (best-match search over
  offsets 0..109; runner-up 52 at a clearly worse score). Both 53-column
  reveals are therefore real new view.
* **Not stale.** Walking with a fixed camera, per-frame pixel delta in the left
  reveal is the same order as in the centre (1.2/0.4/1.1 vs 3.3/2.6/2.7). The
  reveal renders live and crosses the old 4:3 edge with no seam.
* **Menus are not torn and not squashed.** The item window measures 301 px in
  4:3 (columns 9..310) and 303 px in wide (columns 61..364) — same size, same
  centre, native pixel shapes.
* **Boundary void is real, and is missing art.** 3 of the 14 camera setups show
  black in the right reveal, cut flat along the old frustum plane, mid-object.
  It is not a cull: other cameras in the same rooms draw content out to column
  404 (canonical x 351), which any screen-space clip at 320 would forbid. Those
  interiors are simply only modelled as far as the fixed camera could see.

Two knobs were tried and rejected, both recorded in `game.toml`:

* `[widescreen.cull] auto_screen_x` — inert here. It pairs a `sltiu ..,0x140`
  width compare with a `sltiu ..,0xE0` height compare; this game has **neither
  immediate anywhere** (zero in the main EXE and in all 16 overlays; one signed
  `slti ..,320` in `EAB_REL.BIN`). Enabling it emitted zero `psx_ws_x_margin()`
  call sites, i.e. byte-identical codegen.
* `[widescreen] nw_hud_corners` — actively harmful here. It re-anchors
  outer-third 2D prims to the true wide corners, but on this game it shifts
  **world** polygons: two black vertical slabs tear through the scene and the
  HP/MP bars separate from their icons.

### 5.0b Repainted room edges (0.4.0)

Two rooms were pre-rendered only as far as the original camera looked, so
the reveal showed flat black cut through painted objects: ROOM06 (Item Shop,
right; colour index 0 on all 256 rows of its last 37 columns) and ROOM08
(Jijimon's house, the 5x3 one; a diagonal cut down the left). ROOM12 (Birdra
Transport, right of the cage) was tried and dropped: every generated wall fell
off into the room's own shadow, and in game 13 columns still measured void at
16:10. A scan of all 242 maps found 16 with a dark edge run of 6 px or more;
the other 13 are rooms drawn floating in black
(the mansion, caves, the igloo, the curling rink, the Secret Item Shop's
shadowed wall) and are left as designed.

* **Art.** `art/backdrops/<MAP>.png` is the whole map as an 8-bit PNG in the
  map's own CLUT indices. It was made with a local Qwen-Image-Edit 2511
  (ComfyUI, latent noise mask over the dark region connected to the edge,
  Lightning LoRA at 4 steps, full denoise, smooth Telea pre-fill), downscaled,
  feathered into the original and Floyd-Steinberg quantised to the CLUT with
  the transparent entry 0x0000 excluded. Every pixel outside the repainted
  region is the original byte. Asking the model to "keep everything else
  identical" with no mask kept the black too, and 8 steps with the 4-step
  LoRA streaked.
* **Delivery.** `tools/gen_extended_backdrops.py` diffs the PNG against the
  TFS on the disc and writes guarded `disc_user` patches, split per sector,
  into a marked block at the end of the widescreen manifest, under feature
  `widescreen`. The game's own loader and VRAM ring then carry the art, on
  every renderer, and only while widescreen is on. None of the sectors are
  owned by the 1.5 delta (`check_dw15_compat.py` (removed in Part 6 Phase B)).
* **4:3 reach.** With widescreen off, the Item Shop camera reaches CAMERA_X 318
  (view to column 638), so the black strip is not strictly widescreen-only
  there; widescreen just shows it far more often. That is why the art rides
  on the widescreen feature rather than being applied always.
* **HD texture packs** key replacements on the uploaded bytes, so a pack's
  replacement for one of these tiles stops matching while widescreen is on.

### 5.0c Reloads, culls, narrow rooms, panning edges (0.4.x)

Phase 1 of the widescreen plan. Every number below is a live run at 16:9 on a
build-debug copy, widescreen only unless stated, against the same harness
that measured the "before".

* **No 4:3 snap after a won battle or an evolution** (`dw_ws_world.c`). Both
  end with a synchronous `readMapTFS` during which nothing is drawn, and the
  runtime's 45-frame GTE tail ran out. A world-scene predicate now latches
  "the last completed frame drew the map" (renderMap exit, per buffer,
  committed on the ACTIVE_FRAMEBUFFER flip). Battle won: 74 lit 4:3 frames ->
  0 (the 128-frame static reload run stays wide). Evolution: 55 -> 0. The
  title stays 4:3 (2686 of 2686 menu frames) and FMV is still vetoed after the
  predicate.
  Its renderMap exit ignores render passes (`g_psx_render_pass_active`):
  Smooth 60 FPS redraws the frame already shown with ACTIVE_FRAMEBUFFER
  pointing at that buffer, so marking it would leave a stale 1 for the next
  frame drawn there [2026-11-14].
* **Characters and boxes stay drawn in the reveal** (`dw_ws_camera.c`,
  `dw.ws.cull`). isOffScreen's width argument is widened by the cull envelope
  for its two callers only (entityIsOffScreen, isBoxOffScreen, matched by
  return address). In-reveal entities with isOnScreen = 1: 29 of 32 samples
  (was 1 of 6); of the 3 off, two are below the frame and one is at the
  widened edge. 12 of the 13 disagreements with the host model sit within
  12 px of that edge. Under 1.5, where entityIsOffScreen runs interpreted,
  28 of 28 vertically visible in-reveal samples were on, so the hook in the
  compiled isOffScreen still fires. Battle membership follows the flag
  (owner decision D1, option A).
* **Narrow rooms are centred**: the 19 three-tile maps pin CAMERA_X at 32,
  21 px of map-edge black per side at 16:9 (was up to 53 px on one side).
  Measured on 206, 18, 29, 45, 207, 32, 84, 136; 207 shows 33-35 px on the
  right because 12-14 px of its own art there is painted black.
* **Arrivals** (`dw.ws.camera-follow`). The widened clamp and the load-time
  nudge are re-applied at tickCameraFollowPlayer, gated to the plain field
  camera (and off on 6/8/136 while FISH/KAR are resident). The 7-warp chain
  after a savestate load: 5 of 7 bad arrivals -> 0 of 7.
* **No void on the trailing edge while panning.** The frame is drawn with the
  camera it started with, `C_eff = CAMERA_X + DRAWING_OFFSET_X -
  DRAWING_OFFSET_X_COPY`, one step off the camera the ladder and the sliver
  used. The sliver takes the larger deficit and the ladder shift adds the
  lag. gapwalk, 4 walks per map: map 204 36+36 right (+9 arrival left) -> 0,
  map 12 30+30 -> 0, map 69 15+15 right and 3+3 left -> 0. Pairing each
  presented image with the snapshot one game frame earlier (double
  buffering) is what makes the old voids line up with C_eff on 12 and 204;
  69 never fitted that model, but measured 0 after the change too.
* **The sliver reads the tile file from disc, never the tile store**
  (`dw.ws.sliver`). readMapTFS's map id keys a host copy built with
  `psx_mod_read_disc_file` (sector mods included); a savestate load drops it
  and it is rebuilt from CURRENT_SCREEN. With column T+4's tiles overwritten
  in guest RAM, the way a battle's effect heap overwrites them: sliver vs map
  art 78.6 luma before, 0.3 after (0.2 after a savestate load with no warp).

### 5.0d Plates, masks, snow and mist (0.4.x)

Phase 2 of the widescreen plan, same harness and build setup as 5.0c.

* **Full-screen plates and mask bands** (`dw_ws_backdrop.c`, `dw.ws.plates`).
  Almost every producer lives in an overlay no hook reaches, so a GsDrawOt
  (0x80098808) entry hook walks the ordering table once, tracking the draw
  offset (libgs's GsSetOrign origin, then each E5), and moves an edge lying
  EXACTLY on screen X 0 or 320 out by the reveal, for untextured F4/G4/TILE
  and solid-patch FT4 (UV span <= 4) rectangles at least 240 tall. Exact
  equality keeps it idempotent. Measured on a lost battle: the fade-in at
  Jijimon's darkened the centre only (plate strength 180 -> 32 in the centre,
  none in the reveals); after, left reveal = centre within 0-3 at every
  sampled frame, right reveal = centre once its dark art stops clipping
  (F <= 54). The MURD iris left both reveals lit; after, its bands reach the
  wide edge. Under 1.5 the same fade measured 123/123, 69/69, 16/16 (reveal /
  centre) and the iris covers the reveals too.
* **The pause plate needed nothing**: the framework already stretches an
  untextured TILE that covers the display. Reveal/centre dimming ratio 0.99-1.0
  on maps 204, 0 and 69, before and after.
* **Snow** (`dw_ws_weather.c`). buildSnowflakePrim keeps flakes in [0, 320];
  a flake within m of an edge gets a copy 320 px over (renderMap exit), no
  RNG call. Map 88, flakes per column (8 spawns averaged): reveals 0 / 0.10 x
  centre before; 0.99 (left) and 0.76 (right) after. The right reveal equals
  the 4:3 frame's own leftmost 53 columns exactly (13.36/col), which are
  sparser than the centre in vanilla as well; the copies are an exact tiling.
* **Mist** (`dw_ws_weather.c`). Each 320-wide mist quad gets a copy 640 px
  over wherever that copy reaches the wide window (renderMist exit). Maps
  115-119, 20 phases each, the wide window fully covered in 32 of 100 samples
  before (worst layer 0.876), 100 of 100 after; map 116 reveal/centre luma
  0.74 -> 1.00, 119 0.84 -> 0.98.

### 5.0e Codegen culls (0.4.x)

Phase 3: two screen-space culls that still stopped at the 4:3 edge are
widened in the generated code by the live margin `psx_ws_x_margin()` (53 at
16:9; 0 at 4:3, so identity). Config in `game.toml [widescreen.cull]`.

* **Map sprites** (water, torches, doors; renderMapOverlays). Its bounds
  `screenX - 40` / `screenX + 360` are `ADDI` from the camera register, which
  no existing kind accepted, so the framework fork gained
  `[[widescreen.cull.relative_x_bound]]` (full-word guarded, lower/upper edge,
  same rule in native code, overlays and the interpreter). Map 204, 120
  stops of a left/right/left walk: sprites visible in the outer reveal band
  but outside the vanilla window drawn 0 of 32 before, 52 of 54 after (the
  inner band matches at the same ~95%, the limit of the prim-to-instance
  match).
* **Partner reappearance** (isTileOffScreen, used by tickPartnerWaypoints):
  `slti_sites` / `slti_lower_sites`, so the partner is placed beyond
  |u| > 200 + m instead of 200, outside the 213-px half view. The generated
  code calls `psx_ws_cull_slti(.., 201)` and `psx_ws_cull_slti_lower(.., -200)`
  at 0x800D3138 / 0x800D312C. Not reproduced live: relocating the partner
  before a battle left its isOnScreen at 1, so the teleport never ran.
* **Not done**: renderParticleFlash's cell cull (upper bounds ADDI, lower
  bounds against -DRAWING_OFFSET_X with no immediate), never seen cut.

### 5.0f The backdrop from texture banks (0.4.x)

Phase 4 (OpenGL), Phase 5 (Software, through the fork's software bank
sampler, 5.0h). The field backdrop no longer depends on the game's
four-column VRAM tile ring (`dw_ws_sliver.c`, `dw.ws.sliver`).

* **One bank per tile file**, id = map id + 1, built only from
  `psx_mod_read_disc_file` (sector mods included, so the repainted rooms
  follow): the sliver's host copy when it holds that map, a fresh disc read
  when the GPU meets a bank the process never built (a cold savestate
  restore; `psx_mod_set_texture_bank_resolver`). Never from guest RAM: banks
  are immutable for the process. Painted tile k sits in its own texpage slot
  (x = (k mod 16) * 64 halfwords, y = 256 * (k / 16)), so it samples from
  u, v = 0 like a ring slot. The palette is read live from VRAM row 480
  through the fork's new `psx_mod_define_texture_bank_live_clut`, so the
  time-of-day cross-fade and the evolution fades land as on the ring.
* **Emission at renderMap exit**: every tile meeting the wide view plus 128 px
  on every side, two GT3s copying renderMap's FT4 (colour 0x808080, the
  tile's texpage word with the slot's page, the tile's CLUT, V extent 127 for
  ring-row-1 tiles and 128 for the rest), a black F4 for an empty tile. The
  chain goes into ot[0xfff] right behind renderMap's own tile quads (found by
  their ring-slot texpage and CLUT), from a 2 x 2800-byte GPU-DMA packet
  arena allocated at activation, one half per ACTIVE_FRAMEBUFFER. A packet
  the GPU refuses (HD pack switched on later) draws nothing and the ring
  under it still does.
* **The sliver and the load-time nudge stand down while banks draw**; both
  stay, unchanged, for Vulkan and netplay's
  CPU-authoritative path (`psx_mod_texture_banks_supported() == 0`), and for
  the Software renderer at 16:9 and 16:10, where a bank backdrop costs more
  than the ring it replaces (`psx_mod_renderer_accelerated() == 0`, 5.0h). The
  arena makes savestates taken with widescreen on carry an expansion-memory
  section (state format v8): states made with it on and off are not
  interchangeable. Memory-card saves are unaffected.
* **Debug switch**: `{"cmd":"mod_cmd","name":"dw.ws.banks","args":"off"}`
  stops the bank draw only (the nudge keeps following real support), for
  A/B; counters `dw.ws.banks.frames/defined/resolved/failed` in
  `mod_counters`.

Measured at 16:9, OpenGL headless (`--headless-opengl`) unless stated:

* **Inside the 4:3 frame nothing changes.** 29-map walking sweep (934 stops,
  30 steps per direction; map 205 unreachable by warp, Robot House 146 added),
  banks on/off A/B from one savestate every 12th stop, frames paired by guest
  frame counter and displayed buffer: 114 stops paired, 110 with the centre
  320 columns bit-identical in every pair. Of the 4 others, 2 are dialogue
  scenes whose game state diverged between the two replays (different
  character poses; the extra GPU work moves timing), and 2 are on map 25
  where the ring itself shows the wrong tile in one column (banks off 28.9
  luma from the art there, banks on 1.7). Where the old sliver had drawn the
  reveal, its top strip differed from the bank by the ring-row-1 127/128
  stretch the sliver never copied; the bank matches the ring.
* **No uncovered edges.** Sweep: 4613 solid-void reveal columns, every one
  explained: 4452 beyond the map edge (narrow rooms centred at 21/21 px, the
  clamp ends), 142 painted black, 19 on 146 (no RAM dump; the decode below
  shows its reveals equal the art), 0 lit art. 130 stops had the ring short
  on the right: 0 voids. gapwalk 204/12/69, 4 walks each, every presented
  frame: 0 void frames. 7-warp arrival chain: 0/7 bad, with the camera left
  where the game put it (C = 53, 292, 429, 153, 53, 139, 53: no nudge).
* **Reveal equals the art** (independent decode of the vanilla tile file
  with the live palette, aligned on the centre; mean / median abs luma):
  battle on map 69 started at a right-deficit camera (deficit 31-34): left
  2.05 / 0.59, right 0.7-4.7 / 0.0 over 4 battle frames (the same as the
  standing frame before it, 2.02 / 0.59 and 4.5 / 0.0: the means are
  characters in the reveal). After a real flee (FLEE_TIMER 41; the game moved
  the tamer to 204): 0.8-7.0 / 0.0. Evolution on 204: 0.03 / 0.0 and
  0.08 / 0.0 on every field frame of the sequence. Robot House 146 (the id
  `readMapTFS(0x92)` re-reads), 14 stops: medians 0-1.
* **Savestates**: save/load mid-field and mid-battle on 69, and a cold restore
  of both in a new process: 0 void columns, reveal medians 0-0.59, and the
  cold restore rebuilt the bank through the resolver (`resolved` = 1).
* **Fallback = Phase 1.** With an (empty) HD texture pack on, OpenGL:
  `dw.ws.banks.frames` stays 0, gapwalk 0 void frames, the 7-warp chain
  0/7 with exactly the Phase 1 cameras (53, 309, 437, 181, 53, 139, 53), a
  421-stop sweep of 8 maps 0 unexplained voids (50 ring-short stops, all
  covered by the sliver; 206 and 18 at 21/21 px). Software renderer, before
  Phase 5 gave it banks: 48 stops on 204/69/12, 8 ring-short, 0 voids.
* **Cost**: windowed (not headless), process CPU per vblank at one standing
  spot on 204, 8 alternating 8-second windows each: banks on 7.75 ms median,
  off 8.01; paired difference -0.26 ms mean (SD 0.44), so any cost is below
  the measurement noise, upper bound about +0.05 ms at 2 SE. Game frames per
  window identical (160-161 both).
* **With Digimon World 1.5** (retired in Part 6 Phase B; widescreen + the 1.5 package, NEW GAME): plan loads
  with no refusal lines, banks drew (5 defined, 5455 frames), reveals on maps
  0, 69 and 204 at 9 stops: median 0 luma from the art. Savestates could not
  be taken under 1.5 in this build with or without widescreen, so the A/B
  there is not done. That was a Windows path-length limit, fixed since in the
  framework (`fec50795`); the A/B has not been rerun.
* **After a real flee** the shots are the first three field frames on 204;
  walking on from there took the tamer through a door.

### 5.0g Painted-extent camera table: measured, no rows (0.4.x)

Phase 6a planned a hand-verified per-map table that pulls the widened clamp
in to the map's painted extent wherever a hard cut through painted objects
still shows. The safety rule decides it: an entry may move a clamp end by at
most m past the camera position the VANILLA game actually reaches, or the
wide view stops showing something the 4:3 game showed (|C - C_vanilla| <= m).
Today's clamp [m, scroll - m] already sits exactly m inside [0, scroll], so
on any map whose vanilla camera reaches the map edge an entry has no room at
all; the black there is in the 4:3 game too.

`tools/scan_painted_extent.py` (stdlib, reads the disc, `--png` dumps the
candidates) proposes the extents: 16 maps have a dark edge run of 6 px or
more. Classified by eye and then swept (`ws_research/p6a`, 8 walks x 12
stops per map, widescreen off, 16:9, 16:10; door-fade frames excluded):

| map | scan | kind | vanilla C | edge void at the wide clamp ends, 16:9 / 16:10 | entry possible |
|---|---|---|---|---|---|
| 216 Item Shop | R 39 | cut, repainted (5.0b) | 0..270 | R 0 / 0; L 41-43 / 32 is the shadowed pillar, shown at C = 0 in 4:3 | no, and not needed |
| 218 Jijimon (5x3) | L 24 | cut, repainted | 0..275 | 0 / 0 both sides | not needed |
| 207 Birdra Transport | R 13 | cut, not repainted | 0..46 | L 21 / 0, R 33-35 / 12-14 | no: three tiles, the whole map is already in view, re-centring only moves black from one side to the other |
| 205 Jijimon (4x3) | (L 0) | room floats in black | 0..192 | L 11 / 7, R 53 / 32 (below the floor) | no: vanilla reaches both ends |
| 217 Secret Item Shop | L 21 | shadowed wall | 0..192 | L 5 / 5 | no: vanilla reaches C = 0 |
| 26, 54-64, 108, 126, 137, 235 | 6-88 | mansion, caves, igloo, curling | - | - | left as designed (owner decision D2) |

So the table would have no rows and is not in the code. The two hard cuts the
camera could not hide were repainted instead (5.0b), and Birdra Transport's
13 columns stay. Re-run the scanner and a widescreen-off sweep before adding
an entry for a room this table does not list.



The "pre-rendered" room art is a grid of 128×128 tile quads drawn every frame,
scrolling 1:1 with the camera, in the same pre-draw-offset coordinate space the
GTE projects 3D into. In squash mode the 3D was compressed and the tiles were
not, so characters slid against the background — the misalignment players
reported.

`dw_ws_backdrop.c` hooks the shared quad positioner (`setPosDataPolyFT4`,
`0x800E56EC`), filters by **return address** to the two world-anchored callers
(the tile writer and the mode-0 map-object builder), and applies the exact GTE
transform per edge so adjacent tiles cannot seam. It is gated on a fork export
that reports whether the GTE is squashing this frame, so with widescreen off
every byte of behaviour is stock.

Verified numerically: 574 tile quads measure 96 px wide with the squash live
and 128 px with it disabled mid-session, while every UI primitive population is
identical.

### 5.0h 21:9 (0.4.x)

Phase 5. Two pieces, plus the manifest choice.

* **Fork: Software draws texture banks** (F2). The renderer vtable gains
  `texture_banks_supported` / `select_texture_bank`; `gpu.c`'s GT3 and BG2D
  bank paths and `psx_mod_texture_banks_supported()` ask `gr_*` instead of
  testing for OpenGL. The software rasterizer takes a texel source
  (`sw_set_texture_source`): texel words, and palette words unless the bank
  is live-palette, come from the bank, addressed like VRAM and 0 outside it
  (the GL shader's rule), point-sampled whatever the filter setting. It refuses
  under the netplay CPU-authoritative raster (`sw_faithful_authority`) and
  while an HD pack replaces or dumps. Unit test
  `runtime/tests/test_sw_texture_banks.c` (bank draw byte-identical to the
  same words drawn from VRAM, live palette recolours, extent, filter,
  refusals). Vulkan has no hook and still refuses.
* **DW: the camera cap follows the banks.** `dw_margin()` latches any reveal
  up to 120 (`DW_MARGIN_BANKS_MAX`) and serves it while `dw_ws_banks_active()`;
  above 64 without banks it returns 64, so the clamp, nudge, ladder shift and
  sliver run exactly as at 16:9 on the inner 64 px. The tile-ladder shift is
  skipped above 64 (the banks cover the view; the ring keeps the game's own
  origin). The sliver tries the banks first and clamps its own reveal to 64.
* **Software keeps the ring at 16:9 and 16:10** (owner decision, after the
  cost below). Fork: `psx_mod_renderer_accelerated()` (1 on OpenGL and Vulkan,
  0 on Software; asked per frame, since netplay can switch the backend).
  `dw_bank_current(m)` returns no bank when that is 0 and m <= 64, so on
  Software the bank draw, and with it `dw_ws_banks_active(m)`, is on only at
  21:9; there banks are also defined at their first draw rather than at tile
  file load, so Software at 16:9 and 16:10 builds none. OpenGL is unchanged:
  banks at every aspect. Everything else (plates, parked HUD, battle bars, weather,
  culls) already scaled with the presented width.

Measured at 21:9 (m = 120), headless, OpenGL (`--headless-opengl`) and
Software (`--headless --renderer software`, internal scale 4):

* **Broad sweep**, 30 steps per direction, banks on/off A/B from one
  savestate every 12th (GL) / 24th (Software) stop. GL: 33 maps, 1,064 stops
  (238 unreachable by warp this time). Software: 32 maps, 983 stops (209
  unreachable). Every measured stop had the ring short (it cannot cover 560
  px), so every reveal pixel came from the banks. Solid-void reveal columns:
  GL 28,347, of which 27,655 beyond the map edge, 331 painted black, 361 lit
  art; Software 28,057 / 27,214 / 293 / 550. **Every lit-art void is the Item
  Shop (216)'s left strip**, world columns 0-42, which the game itself draws
  black: with widescreen off the 4:3 frame at C = 17 shows world 20-40 at
  luma 8 (max 25) where the tile art is lit (5.0b's "shadowed pillar"). No
  other map has one: **unexplained edge voids = 0** on both renderers.
* **Inside the 4:3 frame** (A/B): GL 130 stops paired, 128 with the centre
  320 columns bit-identical in every pair; the other two are the dialogue
  scenes that diverged in 5.0f too (36, 208). Software at native resolution:
  84 paired, 60 identical, the other 24 differ only on animated sprites, the
  clock needle, speech bubbles and water (checked as a diff montage). At
  internal scale the bank's two triangles and the game's rect-drawn FT4 differ
  in 0.33 % (median) of the centre's sub-samples: native VRAM is identical.
* **Narrow maps centre**: every three-tile map (18, 29, 45, 49, 206, 207) at
  C = 32 with 88 px beyond the map edge on each side; every four-tile map
  reached (157, 205, 209, 211, 213, 214, 215, 222) at C = 96 with 24 px each
  side, on both renderers.
* **gapwalk 204/12/69**, 4 walks each, every presented frame: 0 void frames
  (GL 4,182 images, Software 4,222). **7-warp arrival chain**: 0 unexplained
  voids on both, cameras C = 120, 292, 429, 153, 120, 96, 96 (no nudge); the
  205 and 211 arrivals' dark edges classify as 24-px map-edge bars plus 205's
  own black art.
* **Battle at a ring-deficit camera** (map 69, ring short by 5-13 px, plus the
  whole 120-px left): reveal vs an independent decode of the tile file, mean /
  median abs luma, GL L 2.1 / 0.59, R 2.2-2.4 / 0.0; Software L 4.4 / 3.5,
  R 4.3 / 2.9, the same as its own centre (3.5: Software's colour path against
  the decode). HP/MP bars and the "Your Call" HUD in place, enemy bars parked
  out of frame.
* **Characters in the reveal** (isOnScreen against the widened projection,
  NPCs steered into each reveal): GL 71 of 77 in-reveal samples drawn,
  Software 31 of 33. The ones not drawn that were checked (4 GL, 2 Software)
  are below the frame (v > 120); the game's flag agreed with the widened
  projection in 330 of 335 samples overall.
* **Plates**: pause dims every band alike (median drop L/C/R GL 45/48/45,
  56/53/45, 62/56/51 on maps 0/204/69; Software 50/52/48, 61/58/50,
  67/60/55); the warp fade-out likewise (GL 91/96/91, 112/107/91,
  124/112/102). With the menu open the parked clock leaves no piece in the
  left reveal.
* **Weather**: snow on 88, flakes per column L/C/R 18.3/17.5/17.6 (GL),
  17.9/17.5/16.1 (Software); mist on 115-119 fully covers the 560-px window
  in 100/100 samples on both.
* **Without banks** (empty HD texture pack on, GL): the ring tier at 64. A
  4-map sweep (204, 69, 12, 0; 149 stops): contiguous black at an edge 0-56 px
  per side, never more, changing with the camera; 115 stops had some. That is
  what the manifest text tells the player.
* **16:9 and 16:10 unchanged**: gapwalk 204 (4 walks, every frame) 0 void
  frames at 16:9 GL (1,392 images), 16:10 GL (1,399) and 16:9 Software (1,417,
  on banks at the time; on the ring again since, see below); a battle on 69 at each: reveal medians 0-0.59 on GL, 2.8-3.5
  on Software (equal to its centre).
* **Cost**, windowed, process CPU per vblank, standing on 204, alternating
  8-second windows, banks on vs off (off = the game's own ring only): OpenGL
  at 21:9 10.33 vs 9.60 ms median, paired difference +0.85 ms (8 pairs).
  **Software is expensive**: at supersampling 4 (the game's default) a bank
  backdrop is a second full-screen textured raster on top of the ring it
  covers, +12.2 ms per vblank at 21:9 (30.1 vs 17.5) and +10 ms at 16:9
  (33 vs 23); on this machine the game fell from about 15 to 9 vblanks per
  second at 21:9 and from 17 to 13 at 16:9. So Software draws banks only at
  21:9 now. Measured after the change, same method, Software 16:9 windowed
  on 204: 16.46 ms per vblank median with the debug switch on and 16.66 off
  (4 + 4 windows), against 25.33 on / 16.02 off before it (this run; the
  machine was faster than in the run above); game frames per 8-s window
  150-161 against 89-91 with banks. The camera at the 204 arrival is again
  Phase 1's nudged C = 309 (was 257 with banks). Software 16:9: gapwalk 204
  0 void frames (1,430 images), a 4-map sweep (204, 69, 12, 0; 116 stops) 0
  void columns, `banks.frames` 0. Software 21:9: the same sweep plus 2 and 5
  (143 stops) 0 void columns with `banks.frames` 5,002, gapwalk 204 0 void
  frames. OpenGL 16:9 and 21:9: gapwalk 204 0 void frames, 4-map sweeps 0
  void columns, banks drawing (3,455 / 3,254 frames), A/B centre identical
  8/8 at both.

### 5.0i Fishing camera (0.4.x)

FISH (maps 6 and 8) moves the camera itself. `FISH_scrollCameraTo` clamps
its target to the screen positions the `DRAW_OFFSET_LIMIT_X_MAX/MIN` pair
(0x80134DB6/B8) stands for (fish.c:939-947, 4673-4690) and moves CAMERA_X
and DRAWING_OFFSET_X together; it is overlay code, so no hook reaches it.
Measured before: fishing started at the right shore of map 8 centred the
camera on the tamer at the vanilla 448, leaving all 53 px of the right reveal
past the map edge, and it stayed there until the tamer walked; the left shore
gave 27 (26 px).

* **While FISH is loaded (`FISHING_DATA_PTR` 0x80134E6C non-zero) the pair is
  widened** to the camera clamp range (`dw_fish_limits`, at the existing
  tickCameraFollowPlayer entry hook, before its field-camera gates): MAX - lo
  and MAX - hi in place of MAX and MAX - scroll. FISH's own clamp, the
  circle + D-pad pan and the bobber pan then stay inside [m, scroll - m].
  Nothing moves the camera. setupMap writes the vanilla pair on every map
  load; the plugin puts it back itself only if widescreen is switched off on
  the map.
* **The field clamp no longer reads the pair.** setupMap is its only writer
  (map.c:4265-4268; the decomp has no undecompiled function) and sets
  MAX = w*64, MIN = 320 - w*64, i.e. CAMERA_X + DRAWING_OFFSET_X = w*64 at
  every camera position. `dw_clamp_x` uses that (`dw_offset_limit_max`), so
  the widened values never reach it, and a savestate taken mid-fishing
  restores to the same answer (a host-side cache of the originals would not).
  The pair read live matched w*64 / 320 - w*64 on maps 0, 69, 136 and 204,
  and on 8 with widescreen off.
* The per-frame clamp still skips 6/8/136 (the nudge would fight the
  overlays' pans). Curling (KAR, 136) moves the camera through
  moveCameraByOffset / updateDrawingOffsets / tickCameraMovement, all of
  which end in cameraIsAtEdge, the widened clamp; 136 is a three-tile map, so
  the camera is pinned at 32 with 21 px of map edge per side at 16:9. Walking
  the rink kept C = 32; a curling match itself was not reached (it starts
  from a story script).

Measured (`--headless-opengl`, map 8: right shore = the arrival spot, left
shore walked to; triangle -> FISH -> bait, aim, 600-frame circle + D-pad pans
both ways, a cast and the same pans on the bobber, exit, walk both ways, warp
to 69), 27 states per run, read host-paused:

| | right shore: start, aim, pans, bobber, exit | left shore | limit pair on 8 | reveal voids |
|---|---|---|---|---|
| 16:9 | C = 395 (was 448), pans stop at 395 | C = 53 (was 27), pans stop at 53 | (331, -11) | 0 edge columns, 0 past the map edge, every state |
| 21:9 | C = 328 | C = 120 | (264, 56) | 0 |
| widescreen off | C = 448 (vanilla) | C = 14, pans reach 0 | (384, -64), untouched | (4:3) |

CAMERA_X + DRAWING_OFFSET_X = 384 in every state on map 8, walking resumes
normally after the exit, and the pair read (576, -256) after the warp to 69,
its vanilla values. States read mid-pan (the camera springing back toward
the bobber) score high on the art compare because the frame is drawn one step
behind CAMERA_X; their edge voids are 0 as well.

### 5.0j Narrow maps: the edge fill (0.4.x)

36 maps are narrower than the widened view, read off the disc (`MAP` header
width, every map in `MAP_ENTRIES`): 19 three-tile maps (384 px: 18, 29, 32,
45, 49, 84, 86, 92, 102, 136, 137, 148, 150, 151, 156, 206, 207, 224, 235) and
17 four-tile ones (512 px: 82, 91, 98, 121, 147, 149, 157, 164, 205, 209, 211,
213, 214, 215, 217, 222, 231). No map is narrower than three tiles. The camera
centres them (5.0c), so each side shows an even gap past the map edge: 88 px
(three tiles) and 24 px (four) at 21:9, 21 px (three tiles) at 16:9, none at
16:10. On all but a handful the art is lit right up to the edge (the outer
4 px are lit on 34 of the 36 maps on at least one side), so the gap read as a
hard black bar cutting the room off.

**The fill** (`dw_ws_sliver.c`, edge fill): the bank backdrop draws, after the
map's tiles, the gap from the map's own edge tile in each tile row, mirrored
(world column -1-t shows column t; W+t shows W-1-t) and Gouraud-shaded down
to black at the view edge. Gaps of 32 px or less (16:9, and four tiles at
21:9) take one ramp from 0x80 to 0 over a plain mirror. The 88-px gaps take a
mirror stretched 2x (u = t/2: the gap shows the inner 44 px of the edge,
smeared) and two ramps, 0x80 to 0x38 at 6/16 of the gap, then to 0. The right
side samples u = 127 - t, not 128 - t: the rasteriser samples at the pixel's
left edge, and u = 128 at the seam read the NEXT bank slot, a 1-px line of
another tile's art down the seam (seen on every map before the fix). The
arena half (2,800 bytes) holds the worst case exactly: 15 three-tile tiles x
80 + 5 rows x 320 bytes of edge prims.

**Sides left black.** A side whose own outer 8 columns are half or more dark
(luma under 3 of 31 under the map's first palette, every row, measured once
per map from the disc copy) belongs to a room drawn floating in black: the
black past it is the scene's frame, and a mirror only copied a wall standing
a few dozen px inside out into the void as a detached ghost (the igloo, 137,
grew a second dome). That skips 17 of the 72 sides: 84 L, 137 both, 157 L,
205 both, 206 R, 207 R, 213 both, 214 both, 215 both, 217 L, 231 both, 235 L.
Two more are listed by hand: 32's left, where the game draws a dark rock over
the backdrop's edge as a separate object, so the tile art under it is a lit
cave mouth no player sees and its mirror stood beside the rock with a hard
seam (no other map's visible edge differs from its tiles: mirror residual
0.3-2 on all the rest); and 148, whose high-contrast striped toy walls any
mirror turns into bold zig-zags.

**How the look was chosen.** Every narrow map was shot before and after at
21:9 (36) and 16:9 (19) and reviewed by three independent reviewers, one per
set, each followed by a skeptic re-checking the verdicts. The 24-px and
21-px gaps came out a clear improvement nearly everywhere: on the four-tile
maps the fill was better on 12 of 17, about the same on 4 and worse on 213
(now black); at 16:9 it was better on all but 32 and 137, both now black. The 88-px gaps under a plain mirror at 0x28 by 5/16 were
about the same as the bars on half the rooms: symmetric blots (a face in the
cave wall of 29, a two-headed gargoyle chair in 224, an X of roof beams in
206, the serial number on 206's wall read backwards). Four variants were then
shot on the 12 worst rooms and ranked by two judges, one at normal viewing
distance, one zoomed in hunting artifacts. Dropping faster hides the blots
but the bend in the ramp reads as a vertical pillar on bright rooms (92,
102), the sharper the bend the plainer (slope change 12x at 0x20 by 3/16,
4.8x at 0x28 by 5/16, 2.1x at 0x38 by 6/16). The 2x stretch with the gentle
knee ranked first on 9 of 11 filled rooms for the viewing-distance judge;
the zoomed judge preferred the bars overall but ranked the gentle-knee
variants best among the fills. The skip rule and the two exceptions came out
of the same reviews.

The fill draws wherever texture banks are supported, including Software at
16:9 and 16:10, where the backdrop itself stays on the ring: a few narrow quads
per row are not the full-screen raster that made banks too dear there (5.0h).
Without banks (Vulkan, netplay's CPU raster, Software with an HD pack) the gap
stays black. It is pure presentation: no texture, VRAM or guest state changes,
so an HD texture pack's replacement of an edge tile is mirrored with it, and
the HD Backdrops pack needs no new or changed tiles. `dw.ws.banks edges-off` /
`edges-on` switches the fill alone for A/B, and `dw.ws.edges.frames` counts
the frames the edge path ran.

Measured on the final build (`--headless-opengl`, the framework at its
committed state), arrival at every map by warp, fill off then on, black band
at each screen edge over the HUD-free middle rows (luma under 6):

* **21:9**: 238 of 241 maps measured (110, 165 and 220 did not finish the
  warp: 165 and 220 sit in an arrival event, tamer state 10, with the fill
  off too; 110 passed at 16:9). Every filled side of the 36 narrow maps went
  from its 88 or 24 px bar to the last dark pixels of the fade, 1-14 px on
  most rooms and up to 34 on dark ones (45); the sides left black are exactly
  the ones listed above. The 205 wide maps measured the same with the fill
  on and off; the 7 with an edge band (33, 54, 57, 60, 66, 124, 125) are their
  own black art, as before (5.0g).
* **16:9**: 237 of 241 (165, 220, 229, 230 in the same arrival event; 229
  and 230 passed at 21:9). Every filled side of the 19 three-tile maps went
  from 21 px to 0.5-7 px.
* `dw.ws.edges.frames` over 120 frames standing still: 0 on every wide map
  checked (0, 2, 12, 69, 88, 115, 204, 216, 218) at both aspects while
  `dw.ws.banks.frames` kept counting; on 206 at both, on 98 at 21:9 only.
* The menu still hides the clock and gauges on narrow maps with the fill
  (206, 29, 98 at 21:9; 206, 29 at 16:9). With a Beetle-format pack holding
  six of the maps' HD tiles, the fill mirrors the 4x art. Software draws the
  fill at 21:9 (with its bank backdrop) and at 16:9 (fill alone, on the ring).

**Why not generated art.** Outpainting the 72 strips was tried on the local
ComfyUI before settling on the mirror: Z-Image-Turbo with a latent noise mask
(full denoise invented whole neighbouring rooms beside a room drawn floating
in black; entering at step 2-5 over a stretched edge left streaks), with the
whole map as context and a per-map scene prompt (plausible on toy bricks and
cave rock, wrong on ice, where it drew cartoon snowflakes), and
Qwen-Image-Edit 2511 (kept the grey bands as content and moved the picture).
None was better than the mirror across the set. A generated strip would also
be new tiles that every HD pack lacks, and data the repo would have to ship.

### 5.2 W2 — UI counter-squash (built, **dormant**, not working)

The machinery is committed to the framework fork behind
`[widescreen] ui_offset_squash`, which ships `false`.

What is proven: the game's UI layer begins at its own draw-offset reset packet,
identified by DMA source address (`DRAW_OFFSETS`, `0x8015DB90`) — ordinal
counting does not work because a frame's list carries both buffers' world
passes; the phase must persist across the frame boundary; the transform reaches
the rasteriser (an unconditional test shift visibly moved the dialogue box); and
steady-state submissions are correctly squashed.

What is not working: the UI does not visibly counter-squash. The leading
hypothesis — that the paused-cutscene test scene was to blame — was **tested in
live gameplay and refuted**: a field menu's borders sit on identical columns in
both aspects.

Full evidence, the refutation, and the recommended next step (expose an
engagement counter through the existing debug snapshot instead of continuing
with printf archaeology) were in the lost research archive; not re-checked.

---

## 6. The cheat library

`cheats.txt` holds **57** GameShark-style codes applied per frame by the
runtime's cheat engine. Change `[ ]` to `[x]` and restart.

### 6.1 Engine

Supported: 8-bit (`30`) and 16-bit (`80`) writes, `D0`–`D3`/`E0`–`E3`
conditionals gating the next line, and the `50` repeat block —
`5000CCSS 0000` repeats the **next** line CC times stepping SS bytes, with the
operand as the value step. Writes are restricted to main RAM.

A conditional on a code word the two executables hold differently tells the
games apart. "Shrink your own collision box" uses `0x800ED2A0`, the drop
roll's `lui` of the `DIGIMON_DATA` address (`0x8013` stock, `0x801F` in 1.5,
patched by no mod): `D00ED2A0 8013` gates the stock write to `0x8012CECC`,
`D00ED2A0 801F` the 1.5 write to `0x801F4318`. The engine only runs after the
game's entry point, so the gate word is always the loaded code.

### 6.2 What is new here

The published corpus for this game (36 CMGSCCC codes and everything derived
from it) contains **no training codes at all** — no perfect training, no
multiplier, no gym or boost codes. Everything in the training and city sections
was derived from the decompilation and, as far as we can tell, exists nowhere
else. Highlights: freeze the game clock (one byte stops the hunger, tiredness,
ageing and lifespan ticks; battles and training still apply theirs), perfect condition, always carry the Training
Manual (+10% to every training result), everyone moves to File City (which also
grants both gym upgrades), item shop stocks 99 of everything.

### 6.3 Inherited codes that were wrong

Verifying every address against the decomp found four real defects in codes
this project had been shipping. A second sweep in 0.3.4 went further and
checked the code that READS each field, which found seven more — see 6.3b.
The first four:

* **The standalone Digipine-effect code set the boost flag with value 0** —
  and because gains are multiplied by `value / 10`, that **zeroed all training
  gains**. Replaced with three self-contained 2×/3×/5× codes that set flag and
  value together.
* **"All gyms upgraded" was missing the Brain gym.** `PartnerPara` contains
  both a bugged, never-read brains counter (+0x6C) and the real one (+0x72).
* **"Max Bits" wrote 99,999,999** — overflowing the six-digit renderer and
  never equalling the 999,999 the money medal checks for, so that medal could
  never unlock.
* **"Max Merit Points" wrote 999** where the clamp is 9999.

### 6.3b The 0.3.4 sweep — right address, wrong value

The four above were wrong addresses. These were the opposite, which is why the
first pass missed them: the address resolved to the right field and the value
was still wrong, because nothing had checked what READS it.

| Code | Was | Now | Why |
|---|---|---|---|
| Press Square to lay a pile of poop | `80138460 FFFF` | `30138460 0008` | The write set every condition bit at once — hungry, injured, sick, needs-toilet and nine undefined bits — in a field saved to the memory card. Only 0x08 is "needs the toilet". The pad gate was left alone; see below |
| Always have Finish available | `8013D65A 0AF1` | goal and progress both `0001` | The gate is an EQUALITY (`battle_tick.c:178`, for enemies `battle_main.c:620`) against `finisherGoal = 3000 - Speed` (`battle_setup.c:116`). 2801 matches only at Speed 199; at any other Speed the code made Finish permanently **un**available |
| Partner takes no damage | `8013D666 03E8` | `8013D66E 0000` | `+0x26` is `invulnerableTimer`, the post-hit recovery countdown — pinning it meant the first hit still landed and the fighter never recovered. Damage accumulates in `hpDamageBuffer` (+0x2E) and effective HP is `currentHP - hpDamageBuffer` |
| Best Happiness / Best Discipline | `00AA` (170) | `0064` (100) | `tickConditionBoundaries` clamps both to 100 every frame, and three evolution branches test `== 100` exactly (`evolution.c:885-892`), so 170 silently blocked them |
| Have all cards | `00FF` ×33 | `0099` ×33 | Cards are packed nibbles, two per byte (`script_interp.c:2489`), and the game never counts past 9 (`:1146`). `FF` put 15 in both halves |
| Smaller aggro radius | (name) | renamed | It writes `DIGIMON_DATA[0].radius`, and record 0 is named "main character" — the player's own radius, which is also the drop-shadow size and half the interaction box |

And three were deleted outright rather than fixed:

* **All Digimon in city** wrote `0x801557C5` and `0x801557C6` — the high byte
  of the partner's `anim.animFrame` and its `frameCount`. It corrupted the
  partner's animation every frame and had nothing to do with recruitment;
  "Everyone moves to File City" does the real thing.
* **Speed up the game** wrote libapi's `_vsync_last`, which VSync rewrites in
  its own epilogue (0x80091DE0). A pure no-op.
* **Monochromon shop points** wrote an address with no symbol, written from
  nineteen places. `MERIT` is at `0x80134FC4` and "Max Merit Points" already
  sets it.

### 6.3c The one this sweep got wrong

Recorded because it is the most instructive thing in this section.

The sweep also "corrected" the two pad-gated codes — `D0135450 FFDF` (Circle)
and `FF7F` (Square) — to `DFFF` and `7FFF`, on the reasoning that the pad word
is active low and Circle is bit 0x2000. The first half is right and the second
is wrong, and the result would have shipped a code that ends the player's run
the first time they walk right. It was caught by an independent re-derivation
and reverted the same day.

**`POLLED_INPUT` does not use the raw hardware mask.** The pad buffer is
byte-swapped relative to it, so the game sees the PsyQ layout. Read it off the
game's own code rather than assuming:

| Evidence | Conclusion |
|---|---|
| `inventory.c:1026-1033` `tickInventoryOptionSelector`: 0x1000 moves a menu cursor **up**, 0x4000 moves it **down** | those two are the D-pad, not face buttons |
| `map.c:3764-3778`: newly-pressed 0x40 extends the interaction box along the way the player faces | 0x40 is **Cross** |
| `script_common.c:830-869`: 0x40 confirm, 0x10 cancel, 0x1000/0x4000 up/down, 0x800 Start | the PsyQ PADL/PADR layout throughout |

So: Triangle 0x10, Circle **0x20**, Cross 0x40, Square **0x80**; Up 0x1000,
Right 0x2000, Down 0x4000, Left 0x8000. A `D0` gate on the raw word inverts
that, giving `FFDF` for Circle and `FF7F` for Square — the values that were
already there.

What made the mistake possible is that the wrong reading is *self-consistent*:
under the hardware mask, `map.c:4475-4478`'s 0x1000/0x2000/0x4000/0x8000 reads
as "the camera follows while a face button is held", which is odd but not
obviously absurd. Under the right one it reads as "while a direction is held",
which is obviously correct. **A convention that merely fits is not evidence.**

The lesson generalises past this one code: **an address being right does not
make a value right, and a plausible convention is not a derivation.** Resolve
the symbol, then read the code that consumes the field — and prefer the reading
under which the game makes sense.

### 6.4 Verifying a code before shipping it

Resolve the address to its `dw_decomp` symbol and offset, cross-check the
containing struct's size against where the *next* symbol starts, and check the
value against the game's own clamp — then, separately, check the code that
READS the field, because an address can be right and a value still wrong.
That last step is what the 0.3.4 sweep added, and it is where the remaining
defects were: a finisher code that only worked at one exact Speed, care values
above a clamp the game applies every frame, and two pad-gated codes whose
button masks were the wrong buttons entirely.

The pad buffer is worth knowing because this sweep got it wrong (§6.3c).
`0x80135450` holds the RAW pad word, which is ACTIVE LOW — `PadRead`
(`0x80091BF8`) reads it and `nor`s it to produce `POLLED_INPUT`
(`0x80134EE4`), the active-high value the game's own code tests — **and that
value uses the PsyQ layout, not the raw hardware mask.** Circle is `0x20`,
Square `0x80`, Cross `0x40`, Triangle `0x10`; the D-pad is `0x1000`/`0x2000`/
`0x4000`/`0x8000`. So a `D0` gate on the raw word is the inverse: `0xFFDF`
for Circle. Derive it from `inventory.c:1026-1033` and `map.c:3764-3778`, never from
the hardware convention.

---

## 7. Tooling

### 7.1 Generators

`tools/gen_*.py` produce the mod manifests. **Regenerate rather than
hand-editing** — every `expected` guard is read from this project's own
extracted executable and overlays at generation time, so a drifted constant
fails loudly instead of corrupting. Never copy a manifest between builds of
different executables.

| Tool | Produces |
|---|---|
| `gen_content_core.py` | `dw.core` (the species-table relocation at 255 rows, and the four item tables at 255 rows, §3.6 Part 7 Phase A) + `content/dw_content_layout.inc` (needs the 1.5 image for the shard bound, and numpy through `gen_market.py`; `--check`) |
| `gen_roster_mod.py` | `dw.vanilla.roster` + the plugin's data include, against the core's layout (`--check`) |
| `gen_stock_keys.py` | `content/content_stock_names.inc`, the committed USA name list (Digimon, moves, items) `content_check` falls back to and CONTENT.md's appendix (§3.6; `--check`) |
| `gen_market.py`, `gen_factory.py` | the Black Market package with its map folder `dw.market` and `content/content_services.inc`, and the Abandoned Factory package with its map folder `dw.factory` (§3.5, §3.4; need cv2/numpy; `--check`) |
| `gen_overlay_map.py`, `gen_aot_captures.py` | `overlay_map.jsonl`, then `aot_captures.json`, play-free overlay captures (untracked dev outputs; `gen_aot_captures.py --check` needs the map and the extracted overlay blobs in `overlays/`) |
| `gen_trainer.py` | `dw.vanilla.trainer` |
| `gen_qol_mods.py`, `gen_gameplay_mods.py` | the QoL and gameplay packages |
| `gen_save_anywhere.py`, `gen_text_speed.py`, `gen_walk_speed.py` | Save Anywhere, Text Speed and Run Speed, imported by `gen_qol_mods.py`. Run alone they only verify; `--out` writes a standalone test manifest |
| `dw15_image.py` | the developer's own 1.5 disc and executable as the `Disc`/`Exe` views the converter's verifiers and the content generators compare against (never committed; reads `../dw15-release`) |
| `gen_cheats_mod.py` | `dw.vanilla.cheats` and `dw_cheats_data.inc` from `cheats.txt` (`--check`) |
| `gen_vice_mod.py` | a local-only package that must never be redistributed |
| `gen_newmap.py` | the authored glade (§3.2): renders the guide, checks `art/newmaps/glade.png` against the scene, fits collision to it, and writes the shipped `dw.newmaps` package (its manifest and the map folder `glade-pack/`: `map.toml`,
`screen.map`, `screen.tfs`, `script.txt`) into `mods/preloaded/packages/`, plus previews and a collision overlay in `build/newmap/` (`--preview` renders only) |
| `mapmaker.py` | the public map builder: a pack screen's `screen.map` and `screen.tfs`, and a skeleton `map.toml` and `script.txt` kept once written, from a layout file (§3.6 Part 8 Phase C; CONTENT.md "Building a screen"; `examples/maps/` is built with it). Needs numpy, Pillow and OpenCV; `tools/test_mapmaker.py` is its test |
| `paint_newmap.py` | paints the glade's guide into `art/newmaps/glade.png` with local ComfyUI models (§3.2); `--sweep-foliage` writes candidates to `build/newmap/paint/` |

### 7.1b Verification tools

These drive the game and read guest memory, so a claim in this document can be
re-checked rather than believed. Each takes `--port` and runs against a
sandbox memory card seeded from `saves/`; none of them touches your own saves.

**Seed card and wall time.** Pass `--build` and `--seed` as absolute paths: the game runs from the build folder, so a
relative card path names `build-debug/build-debug/...`, the game finds no save and CONTINUE stalls. The usual seed,
`hdb-rewind`, holds a save made at the very start: every CONTINUE replays Jijimon's opening questions, the name entry
and the arrival scene, about 150 crosses and 78 s per launch. `tools/make_world_seed.py make` plays that opening once
and saves with Save Anywhere the moment the player is in control (at the hour the opening left); `check` continues on
both cards, saves each at once and compares the saves. The new seed (`C:/Users/boura/hdb-world`, outside the repo)
reaches control in 16 crosses, 23 s against 78 s in the same session, and its save differs from the opening's only in
the clocks, the checksum, the partner's position, three partner timers that tick by the minute (`poopLevel`,
`areaEffectTimer`, `foodLevel`) and `npcMaps` (saved, never read: GAME.md 9.1) [run 2026-11-29, ports 17400, 17410].
Every launch prints `TIMING launch` and `TIMING continue` lines, so a run's log shows where its wall time went. The
game runs headless at whatever the machine allows (145 frames/s on the field when idle, under 50 with other work
running, measured the same evening); the debug server's `turbo` adds nothing there [run 2026-11-29, ports 17350,
17450, 17455]. Tests that rely on the opening scene itself still want `hdb-rewind`.

| Tool | Answers |
|---|---|
| `ws_sweep.py` | does the widescreen backdrop cover the frame **while walking**? Stops every 12 frames in four directions. Aspect-agnostic |
| `scan_painted_extent.py` | which maps' tile art goes flat black at an edge, and what clamp would hide it? Offline, reads the disc only; a proposal, not a verdict (§5.0g) |
| `verify_roster_evolution.py` | does the game's own chooser pick a roster species from requirements, and does its model actually stream? |
| `verify_roster_triggers.py` | do the roster's raised flags land clear of the game's story flags? Reads the bits either side of an evolution. Enters with `Field.enter` (`--cards` a copy of the `hdb-rewind` card; `enter_game` ended in Jijimon's opening questions) |
| `verify_content.py` | the content system (§3.6): `parity`, `chooser_parity`, `hooks`, `overrides`, `perf`; slots, models, saves, Versus and pack variables; the end-to-end test pack modes (`load`, `bad_folder`, `evolve_in`, `evolve_out`, `fight`, `roster_parity`). `--roster` adds the Expanded Roster to any mode; the docstring lists every mode |
| `verify_items.py` | items in the game (§3.6 Part 7 Phases A and C): the relocation's parity, the bag, shops, Item Keeper, icons and saves, plus the VRAM survey and the stock-game probe behind GAME.md 17.1-17.2; Phase C's `shop_keys`, `buy`, `merit`, `drop` and `kept_toast` (GAME.md 17.11-17.12); `--roster` for `save_strip` |
| `verify_item_effects.py` | using items (§3.6 Part 7 Phase B): the use gate, each effect, food and hunger, the refusal, evolve and stock item overrides, behind GAME.md 17.7-17.9; Part 9 Phase B's `teach`, `teach_refused` and `teach_114` (`--roster`: the roster's type 114); `--roster` for any mode; the docstring lists every mode |
| `content_check` | offline: `check` loads a packs folder with the game's own loader (with a disc, each move's learners); `new`, `schema`, `stock-keys` (CONTENT.md "Tools"), `efe-lists` (each stock move's effect species lists, §3.6 Part 9 Phase A); `tools/test_content_check.py` is its test |
| `verify_moves.py` | the Tech screen's pages and pack moves (§3.6 "The move pages", Part 9 Phase A): `parity`, `learned_round_trip`, `pages`; page-2 equips (`equip`, `evolve_clears`); the lend in fights and cups (`fight_stock`, `fight_pack`, `same_species`, `full_row`, `full_kit`, `exits`, `cup`, `savestate_nopack`, `bad_effect`); `moves_equipped` in saves (`save_equipped`, `stock_load`, `pack_only`, `missing_pack`, `save_slot1`, `pack_dropped`); Part 9 Phase B: `enemy_casts`, `enemy_same_species`, `learn_battle`, `learn_refused`, `learn_gameplay`, `learn_savestate_nopack`, `learn_savestate_pose`, `tech_count`. A `DW_TEST_HOOKS` build; the docstring lists every mode |
| `verify_versus.py` | Battle Mode with both pads and two cards (GAME.md 15.6): `card`, `match`, `resave`; Part 9 Phase B's `reg_moves` (a registration's pack moves into the record and back, `--mods roster` too), `vs_moves` (the lend in a match, VS_EQUIP, the Your Call menu), `vs_stale_tag` (a stale roster tag) and `vs_missing_pack`; the docstring lists the runs |
| `verify_roster_training.py` | is the relocated training table what a gym actually reads? |
| `verify_model.py` | are a model file's bytes resident in guest RAM? |
| `scan_trigger_ids.py` | which trigger ids do the disc scripts use? Run before widening any guard that writes one |
| `extract_disc_file.py` | pull a file off the disc image by its ISO path, so a probe comes from the same disc as the build |
| `verify_maps.py` | pack screens in the game (Part 8): entrances, serving on pool rows, saves, flags, characters, the service, and Phase C's `chest`, `pickup`, `ops`, `music`, `shop`, `mapmaker` and `example` (the example pack as committed, beside the port's maps), and Part 9 Phase B's `teach_script`; the docstring lists every mode |
| `verify_newmap.py` | does the Hidden Glade (the map folder `dw.glade`, on whichever pool row it is bound to) work like a real map? `run1` walks in, runs the map's checks, saves and walks out; `run2` relaunches and continues (back on the glade, by the record), then walks out, in and out and saves next door; `off --card glade\|host` loads those cards with the mod off; `fight [--wide] [--brains N] [--no-end-fix] [--drops]` wins, flees and loses the secret fight, and `--brains` crosses a stock end-box threshold, which freezes only with `--no-end-fix` (`GAME.md` 12.1); `reward` the one-time haul; `measure --stats ... [--heal N]` plays a real fight, with nothing poked but `--heal`'s stand-in for recovery items, and only prints (§3.2, `GAME.md` 7.18). `--map glade` is still accepted |
| `verify_warp_award.py` | a medal's award box open when `Game.warp` runs: earns medal 7 (`--trigger stats`) or 13 (`money`) just before the warp, wins a wild fight on DGHA01 by a real kill, and checks no UI box world object outlives its box and control comes back; `--raw` forces the warp the old way, the control (§9) |
| `verify_bugfixes.py` | the four stock bug fixes in `dw.vanilla.qol`: `evoitem`, `sleep`, `techwipe [--set word\|pairs\|late]` and `jukebox` each set the bug up and let the game's code run it; `--off` unticks that fix, the control where the stock bug must show; `--dw15` runs on Digimon World 1.5, `--roster` ticks Expanded Roster too; every run first reads each `main_exe` fix's word back from guest memory, and `evoitem` reads the EVL one while the overlay is resident (`GAME.md` 12.2) |
| `dis_script.py` | disassembles a DG script or a MAPHEAD section from your disc; prints only (`GAME.md` 4) |
| `dw_tables.py` | writes the map records, species and moves as CSV under `build/tables/`. Derived game data, so it refuses a tracked folder |
| `make_world_seed.py` | a seed card whose save is in the world, so CONTINUE skips Jijimon's opening; `check` proves it starts where the opening ended |
| `fight_sim.py` | an estimate of a fight against `BOSS`, from your disc's move data, and how the stock bosses compare (`GAME.md` 7.17) |

The pattern they all follow: **a verdict is a guest-memory read, never a**
**screenshot**, and a probe that cannot fail is not a probe. Each one takes a
control measurement first where a control is possible — the model check is
meaningless unless the bytes are absent beforehand, and it says so and stops
rather than reporting a pass.

### 7.2 `check_mod_collisions.py` — run before every release

Two co-enablable features writing the same byte differently makes the runtime
reject the **whole** mod plan. This tool parses every manifest, understands that
patches gated on different values of one option are mutually exclusive, ignores
packages the packager purges, and exits non-zero on a real collision.

It exists because **Machinedramon + Guaranteed Item Drops** did exactly this:
the drop sweep covered all 180 records while the roster rewrites record 114
wholesale, so enabling both cost the player every mod including widescreen.
Both defaulted off and had never been booted together.

It also checks THE INVARIANT (§3.6) for every shipped manifest: no guarded patch inside a function a mod replaces or
overrides (every hooked function of `gen_content_core.hooked_functions`, game.toml's exit and replace hooks and every
registered override, run to the next symbol of the main executable's or that overlay's decomp symbol file; a
`disc_user` patch is placed through the disc's file table, and skipped, said, without the disc). A wrap that calls the
original, or a replacement that reads the patched site from guest memory and applies it, may be allow-listed in
`ALLOW` by hook and package, with why. Today: the roster's nine bracket words inside `STD_renderBracketDigimon` under
`dw.content:bracket` (a wrap; 18 hits, two roster features), Save Anywhere's 0x800B95A4 inside `tickPlayerMenu`
under `dw.content:player_menu` (the replacement stores the immediate it reads there; Ruling R15), and the
`ITEM_CLUT_DATA` retarget inside `setItemTexture` under `dw.content:item_icon` (a declining override: the stock body runs
for every stock id). Part 9 Phase B adds two read-site entries under `dw.content:move_learning`, a replacement of
`battleMoveLearning` (0x800ED3B4): dw.core's four words (0x800ED458, 0x800ED45C, 0x800ED4CC, 0x800ED4D0, the lui/addiu
pairs that move `DIGIMON_DATA`'s `.special` and `.moves` to the arena, which the replacement reads from the arena's
row) and `dw.vanilla.gameplay`'s 0x800ED528 (the roll's limit, `addiu a0, zero, 100` rewritten to 50 or 1, which the
replacement reads from guest memory: the immediate when the high half is 0x2404, else 100). The other two Phase B
hooks need no entry: `dw.content:tech_count` (a call-original wrap of `getNumMasteredMoves`, 0x800E3510) and
`dw.content:register_battle` (a call-original wrap of `registerBattleData`, 0x801135F4) have no guarded patch in
their bodies, and `dw.content:run_intro_vs` (an entry hook on `VS__runIntro`, 0x800F23D0) none either. With no decomp
symbols it prints SKIPPED. `tools/test_check_mod_collisions.py` is its unit test.

```
py -3.12 tools/check_mod_collisions.py
```

### 7.3 `verify_disc_patches.py` — run before every release

`main_exe` patches are guarded when the mod plan is applied, so a bad one fails
loudly at boot. **`disc_user` patches are not.** The runtime checks their
expected bytes lazily, the first time the containing sector is actually read
(`mod_runtime_patch_disc_sector`). A wrong offset therefore survives startup,
survives the menus, and only trips when a player reaches the content — and the
failure is not local: the runtime prints one line to stderr and sets
`disc_guard_failed`, which disables **every** disc patch in the plan, not just
the bad one. Widescreen and the roster would quietly stop working together.

This gate reads the real disc image, reproduces the runtime's physical mapping
exactly, and proves every guard up front. Features that reach a `[[disc_delta]]`
through `requires_feature` (Evolution Unbound (1.5)) are checked against the
patched image instead, hash-checked against the manifest's `target_sha256`:
by default `../dw15-release/patched/digimon_world_1_5_test1.bin`, or the
second argument. Without it those patches fail; they are never skipped.

```
py -3.12 tools/verify_disc_patches.py [stock.bin [patched.bin]]
```

With no argument it takes the disc the launcher remembers (`build-debug/disc.cfg`), else `disc/Digimon World (USA).bin`.
The launcher may remember the `.cue`; `find_disc` then reads the image the cue's `FILE` line names (it used to open the
82-byte cue as the image and stop, and `gen_qol_mods.py --check`, which reads the EVL guards through the same
`find_disc`, failed on an empty read; found in the content system's Part 1 sweep).

### 7.4 Packaging safety

The setup packager purges any staged mod package whose manifest marks itself
non-redistributable, then **asserts** afterwards that no marker and no
never-ship package survived — failing the build rather than silently
redistributing another work's bytes.

`verify_setup_package.py` adds the positive half: under `mods/preloaded/packages` only
`manifest.toml` files may ship, plus the Digimon World 1.5 BPS and its font
licences and the Hidden Glade's MAP, TFS and DG script, each at its exact path and SHA-256.
Any other file there fails the gate.

---

## 8. Framework fork

`github.com/Lordsouth/psxrecomp`, branch `feat/dw15-mod`. Upstream
cannot build this game at all — it rejects the executable because the header's
BSS clear overlaps the sector-rounded code tail. On top of that parser fix the
branch carries: SDL joystick-hint ordering (without which controllers die when
the launcher opens), a Windows `os.utime` crash that killed every rebuild, a
`Path.write_text` call that broke setup on older Python, a
dllexport-on-redeclaration fix without which no overlay compiles under clang, a
frame-pacing guard for monitors where vsync does not actually throttle, the
GameShark cheat engine, the widescreen plugin, the squash-gate export W1 needs,
the dormant W2 machinery, a hash-pinned build toolchain that no longer edits the
user's PATH, the fail-closed packaging guard, and the
`[[widescreen.cull.relative_x_bound]]` cull kind (§5.0e) and live-palette
texture banks (`psx_mod_define_texture_bank_live_clut`, §5.0f), Software
texture banks and `psx_mod_renderer_accelerated` (§5.0h).

Format-14 folder resources (psxrecomp `f33a88ee`, the content system's packs folder, §3.6): a
`[[resource]]` folder may set `default_root = "mods"` (its `default` is beside the executable, not
inside the build-wiped package) and `identity = "contents"` (the plan fingerprint and netplay check
carry a SHA-256 of its files instead of its path). Generic; `mod_packages_test` covers it.

Odd file names in a contents folder (psxrecomp `b5350fe5`): `folder_content_sha256` names files through
`path_u8_lossless`, which writes a lone UTF-16 surrogate as the text `\uXXXX` instead of letting
`generic_u8string()` throw ("locale not supported") out of resolve. Generic; `mod_packages_test` covers it on Windows.

Requirements and editions settle together (psxrecomp `40aacc8b`, the content system's stale-off hole, §3.6): a
`[[requirement]]` whose owning feature an active edition replaces is not derived (`effective_selections` iterates to a
fixed point over the replaced set), and `resolve()`'s feature-conflict check reads the effective selection, so a derived
feature beside one it conflicts with refuses the plan with the conflict diagnostic. Generic; `mod_packages_test` covers
both (the pinned hole check flipped, a new derived-conflict case).

The player's folders never ship (psxrecomp `a98f35a5`, the content system's packs folder, §3.6): a format-14 folder
resource with `default_root = "mods"` defaults to `<exe>/mods/<default>`, the player's data. Both packagers copied
`<exe>/mods` whole (`package_setup_host.sh` dropped only `state.toml` and `installed/`), so a test pack a killed harness
run left in a build dir would have shipped. `tools/mod_user_folders.py` reads the staged catalog (`mods/bundled`) and
removes every such folder from the stage. The release packagers stage their catalog through `release_stage.py`
`stage_mods` (`psx_add_mod_catalog`), which wipes and re-copies `mods/`, so the exclusion lives there (psxrecomp
`280bb5ba`; `a98f35a5` had put a call in `package_game_release.sh` before that re-copy, where it was undone);
`package_setup_host.sh`, `package_release_macos.sh` and `package_release.ps1` copy `mods/` themselves and run the
script on their copy, failing closed (psxrecomp `75bbbb10` for the last two). Generic; `tools/tests/test_mod_user_folders.py`
runs the real `stage_mods` on an exe dir with a leftover folder and pins the three call sites after their copies.

A stale release-template test (psxrecomp `cc558fdf`, found by the content system's Part 1 sweep, §3.6):
`test_bundled_release_layout.py::test_links_committed_bios_backends` still asserted the template's
`BIOS backends linked: .*SCPH1001` gate, which psxrecomp `771ded81` removed on purpose when SCPH-1001 became
local-only (#575), so the test failed on every tree since, upstream's master included. It now asserts the gate is
absent; the OpenBIOS gate stays pinned by `test_configures_a_full_build`. Test only; the template is unchanged.

An unregistered test (psxrecomp `767cd485`, found by the content system's final fix wave): `a98f35a5` added
`tools/tests/test_mod_user_folders.py` and registered it nowhere, so `check_test_registration.cmake` failed every
configure of the runtime test build. It is now `mod_user_folders_test`. Test registration only.

An isolated scope takes an unverified resource by its declared id (psxrecomp `0ef82339`, the content system's final
review C1, §3.6 "The packs folder"): `ModResolution::savestate_fingerprint` is the plan fingerprint with a resource
that has no verified size/SHA-256 or content identity entered as `<format>:unverified` (its id is on the line)
instead of its resolved path, and `mod_runtime_savestate_scope` uses it when the plan has such a resource. Before, an
active isolated package refused to start the session beside any path-only resource, which the always-on, isolated
`dw.core` turned into "a picked bezel image stops the game launching". With every resource verified it equals the
fingerprint, so no existing slot moves; a contents-identified folder still enters by its hash; netplay keeps its
stricter rule. Generic; `mod_packages_test` (same mods under two roots share it, another pack set does not, all
verified equals the fingerprint) and `mod_runtime_test` (the scope is established beside a picked file, the same
under another root, another with other packs: psxrecomp `d3c9d57b`) cover it.

Bezel Artwork is host-only (psxrecomp `2e265c69`): its plugin is `netplay = "host_only"` (format 11), as it only
draws the picked image in the host's margins, so the feature and its image leave the plan fingerprint.
`builtin_mod_manifests_test` checks it.

`MOD_PACKAGES.md` describes the settled resolver (psxrecomp `870e4e96`, docs only): the requirements-and-editions fixed
point and conflicts on the effective selection (`40aacc8b`), and the feature-manifest sample at format 14.

An unreadable entry in a contents folder is hashed, not fatal (psxrecomp `bf568d9b`, the content system's known
issues, §3.6 "The packs folder"): `folder_content_sha256` failed the whole resolve on one file it could not open or one
folder it could not list, so one locked file in `mods/packs` stopped the launch (`dw.core` is always on). Such an entry
is now hashed as `<relative path>\0unreadable\n`: the resolve succeeds, the identity still changes and is the same
every time, and the plugin that reads the folder decides what the entry costs (`content_load` refuses only that pack).
A folder holding more than `PSX_MOD_FOLDER_HASH_MAX_BYTES` (1 GiB of readable files, far above any pack folder) fails
the resolve with an error naming it, before a byte is hashed. Generic; `mod_packages_test` holds a file and a folder
open with no sharing on Windows, and crosses the cap.

A file that reads short is an unreadable entry too (psxrecomp `a83fc018`, fix round 1): `bf568d9b` still failed the
resolve ("cannot read") on a file that opened and then read short (another program's byte-range lock) or one that
could not be opened or sized when it was hashed (changed since the listing). Each is now `<path>\0unreadable\n`: the
hash context is copied before each file and put back, the marker hashed instead; the byte cap is the only per-folder
hard failure left. `folder_sha256` (the port's arena hash) does the same, and `verify_content.py unreadable_pack`
checks it against the formula with a held file, a held folder and a byte-locked file (the launch goes on each time).
Generic; `mod_packages_test` locks a file's bytes and checks the folder hash against the formula.

Feature-owned generated folders (psxrecomp `bca1268e`, `0ffb919c` and `4ff80a0e`, Part 3's converted pack in
`mods/generated/dw15/`): a format-9 preparer may fill a contents-identity folder of its own feature.
`ModPrepareContext::folders` names where each of the feature's `identity = "contents"` folder resources resolves now
(its selection, else its default, mods root applied); the preparer writes there and returns that path with no
`sha256`, the binding becomes the path, and `resolve()` hashes the folder like any contents resource. A folder at its
default (the mods-root default, as `resolve()` computes it) is not written to `state.toml` (psxrecomp `0ffb919c`): an
absolute path there won over the default for good, so a moved install or a `state.toml` copied from another install
sent the preparer into the other install's folder, and prepare-then-off left the path behind; a non-default selection
is kept. Any other path is refused ("preparer output for <id> is not its folder"), and a path-identity folder output is
still refused. With the feature off the folder is not resolved, so its contents reach neither the fingerprint nor
`savestate_fingerprint`: the toggle-off plan stays as before and every save-state slot keeps its namespace
(`bca1268e`). `psx_mod_resource_path(package, feature, id, out, size)` reads a committed plan resource's path by
explicit ids, 0 when that feature is not in the plan, so `dw.content` (package `dw.core`) can read the toggle package's
folder without relying on activation order; `psx_mod_current_resource_path` is now that call with the running plugin's
own ids (`4ff80a0e`). Generic; `mod_packages_test` (the prepared folder hashes by the formula and a changed file moves
the fingerprint; a wrong path and a path-identity output are refused; off, before and after preparing, both
fingerprints equal the package without the folder whatever it holds; the saved state holds no folder path, a state
copied to another mods root binds that root's folder, and prepare-then-off saves the never-prepared state byte for
byte) and `mod_runtime_test` `plan_resource_path` (one package's plugin reads another's folder while it is on, 0 while
it is off, for an unknown id and for a buffer one byte short) cover them.

A package's patched disc can be read whatever its feature's state (psxrecomp `7ca06415`, for Part 3's converter, which
reads 1.5's sectors from a media preparer while 1.5's feature `dw15` is off): the runtime builds the delta cache only for a
delta in the plan (`materialize_disc_delta`). `mod_runtime_open_patched_disc(package, feature, disc, out, &error)` reads
that package's own `[[disc_delta]]` from the manager, never the plan, and checks the disc's SHA-256 against
`source_sha256` on every call, the cache-hit path included, before the cache is looked at (a good cache beside another
disc would mix cached sectors with that disc's). For the committed session disc it reuses the digest
`mod_runtime_commit` and `mod_runtime_prepare_resources` take before any preparer runs, and hashes only another disc. It
then takes the same verified cache file (`mods/cache/disc_delta_<src16>_<tgt16>.sectors`), or applies the BPS, verifies
`target_sha256` and writes the cache, through the existing `load_delta_cache` / `build_delta_sectors` /
`write_delta_cache` (`build_delta_sectors` now takes the disc path instead of the session's). `out` carries both hashes,
both sector counts and raw 2352-byte `read_source` / `read_target` readers (cached sectors, else the source), any
thread, serialized, on the disc's own `ISOReader`, never the overlaid one. Every failure names the package/feature and
its cause and leaves `out` untouched. Generic; `mod_runtime_test` on the synthetic 6-sector delta:
`patched_disc_feature_off` (both images byte for byte with the feature off, appended sectors included, the cache
written, the session still stock), `patched_disc_cache_hit` (the `.bps` deleted, the second call succeeds and the cache
bytes are unchanged), `patched_disc_wrong_source` ("not the source" with that disc's sha256, no cache),
`patched_disc_wrong_source_with_cache` (refused beside a good cache, no reader), `patched_disc_corrupt_cache_rebuilt`
(rebuilt byte for byte) and `patched_disc_unknown_package` (also a feature with no delta).

A nested player's folder leaves no empty parent in the stage (psxrecomp `8899d5db`, Part 3's `mods/generated/dw15`):
`mod_user_folders.py` dropped the folder a `default = "generated/dw15"` names but left `mods/generated/` empty, and
the setup archive carried it. Parents up to `mods/` are now removed once empty; one holding anything else stays.
Generic; `mod_user_folders_test` `test_a_nested_default_leaves_no_empty_parent`.

Rebuilt shards link the function exit and replace hooks (psxrecomp `bba0c35f`, overlay ABI v36). The emitter calls
`psx_mod_function_exit` at the `jr $ra` of every `mod_function_exit_funcs` function and `psx_mod_function_replace` at
the entry of every `mod_function_replace_funcs` one, overlay shards included, but a shard links only against the
dispatch preamble, which forwarded neither. So every shard holding one (renderMap 0x800D57EC's region, 0x800E2544's,
0x800FF7F8's) failed to link with `undefined symbol`, autocompile latched off after three failed runs and the rest of
the overlay code stayed interpreted: `chooser_parity`'s rebuilt half never got a tickConditions shard, in every
`game.log` from 2026-11-25 on. `OverlayCallbacks` gains both (appended last), the preamble forwards them after flushing
cycles (NULL: no exit call, the replacement declines) and `init_callbacks` fills them. Generic; `mod_runtime_test`
`test_rebuilt_shard_hooks` loads `mod_hook_shard_fixture` (a shard built as `compile_overlays.py` builds one, which did
not link before) and calls both hooks through it; `test_overlay_widescreen_callbacks` covers the forwarders. The
change moves the codegen hash, so after building a dev tree rebuild the recompiler (`ninja -C psxrecomp/recompiler/build
psxrecomp-game psxrecomp-bios`) and restage `tools/stage_overlay_toolchain.py build-debug`, or autocompile refuses the
stale emitter (`FATAL: STALE RECOMPILER BINARY`). The stage step also rewrites `overlay_toolchain/compiler.txt` with
the optimising compiler it finds (`psxrecomp_cli.overlay_compiler`), which may be another clang install than the one
named before: put the old line back if a pinned compiler matters. psxrecomp's `docs/MMX6_MODERN_SDK_BRIDGE.md` named
ABI 35 after this change; psxrecomp `ef119741` updates it to 36 (docs only).

The debug server lets the client close first (psxrecomp `1603ec46`). One connection per request with the server
closing first left thousands of TIME_WAIT entries on the server's side, keyed by client ports the client's allocator
knows nothing of; once it wrapped back to 49152, a connect from a port still held there was silently dropped and the
test died on WinError 10060 (about 1 run in 10 in the Phase B sweep, more as tests got faster). The drop was caught
with `tools/dwdbg.py`'s socket report: the port still LISTENING, 6,720 server-side TIME_WAIT entries on consecutive
client ports from 49152 [run 2026-11-29, port 17420]. `psx_debug_socket_finish` waits up to 1 s (cancellable) for the
client's FIN, then closes, so the client holds the TIME_WAIT and its allocator skips the port: 0 server-side, about
7,500 client-side in a run after [run 2026-11-29, port 17430]. A request costs one frame's wait either way (17 ms
measured). Generic; `debug_socket_shutdown_test` covers client-first, a client that holds on (bounded) and a cancel.

---

## 9. Known issues and open work

* **An untraced stall in a glyph-pack market run** (Part 1, Task 5 run 7573). With a debug pack renaming Greymon and
  Devimon with two-byte glyphs, `verify_market.py market --case stages` once stalled in the evolution into 65 at
  tamer state 20 with an empty box; the same step passed in Task 5's 7545, 7572 and 7574, in Task 11's three
  reproductions of that setup (9450, 9453, 9456) and in the Part 1 sweep's `market` runs without a pack. Not traced:
  it has not come back on any binary since. Rerun that setup if a market evolution ever stalls again.
* **The debug connection sometimes fails a harness run** (Part 1: about 4 of 95 game runs in Task 11, and some in Tasks
  9-10): a launch whose debug server never answers within 120 s, or a connect timeout (10060) mid-run. Each passed when
  run again on a new port with nothing changed. The harness has no retry on purpose, so a real hang is never masked; the
  debug server's accept loop has not been looked at. Part 3 Task 11's sweep (2026-11-27) saw more: 7 connect timeouts
  (WinError 10060) in 85 tool runs, at any point of a run (90 s after the arena filled, mid battle, mid `force` loop, in
  a tight state poll), the game still ticking frames when one was checked (heartbeat); the long, request-heavy modes
  (`verify_dw15.py smoke42`, `levels_fight`) hit it most. The harness opens one connection per request and the server
  closes first, so thousands of server-side TIME_WAIT entries pile up on the game's port during a run; whether that is
  the cause is not known.
  Part 3 Phase B Task 1 read the client (`tools/dwdbg.py` `Dbg.raw`) and the server's accept path against that evidence
  and found no cause in the port's own client: it makes one `create_connection` per request with a 35 s timeout (long
  enough that a 10060 is a SYN the kernel never answered, not a slow reply), reads one framed reply, and closes the
  socket on every path, so nothing is left open and there is nothing to retry. The server side is one I/O thread that
  accepts, serves one request at a time (waiting up to 30 s for the emu thread) and closes first, on a listen backlog
  of 16, so a serial client never queues. What fits the evidence is a kernel-level SYN drop: Phase A's runs ended with
  1350 to 4366 server-side TIME_WAIT entries on the game's port, and a new SYN whose client port still has a TIME_WAIT
  entry on the server is ignored until the entry's sequence check passes, which the client sees as a 10060 after its
  35 s. This is a hypothesis: it was not reproduced (about 1 run in 12), and one case (13282, few requests) does not
  fit it. A client that closed first with `SO_LINGER` 0 would stop the pile-up; it was not tried because without a
  reproduction a transport change would only be a guess. Tools do not retry, so a 10060 is rerun once on a fresh port.
* **Content system edges left open by the Part 1 final review** (2026-11-24; the other seven were fixed the same day,
  see the 2026-11-24 known-issues commits):
  - **The isolated save-state scope takes an unhashed resource by its declared id** (psxrecomp 0ef82339, for the
    Bezel Artwork launch failure), by design. Any isolated package with a path-only resource now shares slots across
    different picked files instead of refusing to start; no looser than the shared scope before Part 1.
  - ~~**"Hide from lists" belongs to Part 2.**~~ **CLOSED:** `[chart] hidden` and `chart.hidden` take a Digimon off
    the evolution chart and the Evolution Guide (§3.6 "The chart layout", "Hidden Digimon"; CONTENT.md `[chart]`).
    Other lists (Black Market goods, eggs, starters) honour it when their own part rebuilds them on the registry.
  - ~~**Per-save "raised" flags for pack Digimon have no owner yet.**~~ **CLOSED:** a pack Digimon's flag, and stock
    63-65's with the roster off, is kept by key in the arena's raised set and the save's content record (§3.6
    "Raised flags").
* **Part 3 (the 1.5 converter): Phases A and B closed these, Phase C owns the rest** (§3.6 "Part 3 Phase A",
  "Part 3 Phase B").
  - ~~**A pack's model file is served but not drawn** (Ruling Q).~~ **CLOSED:** `skeleton` draws it and
    `effect_type` makes its moves hit (`verify_dw15.py thin_slice`, `smoke42`).
  - ~~**A pack Fresh does not evolve** (the stock chooser knew only the four stock Freshes).~~ **CLOSED:** it evolves
    into its first candidate (`verify_dw15.py fresh`, `evolve_15`); since Phase B its own `into` comes first.
  - ~~**Open, Phase B:** signature finishers and the `sleep_anim` field.~~ **CLOSED:** a `[finisher]` table is lent a
    free finisher id per fight in field battles, tournaments and versus, its effect served, its name on the Tech screen
    and in the shout, 1.5's x2 and x3 kept; `sleep_anim` replaces bedtime's 11; the converter writes both
    (`verify_finishers.py`, every mode; `finishers12` and `sleep15` on the converted pack).
  - **Open after Phase B (parked):**
    - ~~The converted Ultimate's second move (animation 47, tech 45) never casts. Phase A's two `levels_fight` runs saw 0
      casts, and Phase B Task 1 forced it as a command (COMBAT_DATA currentCommand 8, the move in all three equipped
      slots, 30 s in the battle room): 0 casts, its MP cost 55 against MP 9957, range 1, distance 0, flags 0, so it is
      not MP or distance; the partner played only idle, walk, hit and one other move's animation (33, 34, 36, 37, 40,
      48). `levels_fight` equips only castable moves and leaves it out of the landing.~~
      **CLOSED, not a port bug: Counter only fires as a reaction.** Tech 45 is Counter (0x2D): `BTL_isMoveUsable`
      refuses it for every command and AI pick, and it fires only from `BTL_tickAttackHits` against a melee attack
      (GAME.md §7.9); 1.5's BTL keeps that rule. `verify_dw15.py move47` (2026-12-07): as command 8, 0 casts for the
      stock Andromon and the converted Angewomon; against melee-only enemies, 3 to 23 counters per 60 s across runs
      (the count follows the enemies' misses [inferred]).
      `levels_fight` leaves 0x2D out by that rule. A "never casts" report from a forced command must be checked
      against `BTL_isMoveUsable` first: Counter [run, `move47`]; finishers (techs 0x3A-0x70), range 4 with no buffs
      left, flag bit 0 with no target [read from the code, `src/btl/battle_main.c:2334-2344`].
    - ~~With a converted Digimon (a model file of its own) as the partner, a tournament's round-2 intro waits on the
      partner's stat screen for a button press, with or without a `[finisher]` (GAME.md §15.7). Not established why.~~
      **CLOSED, not a port bug: a harness artifact.** The intro ends on the partner's first equipped regular move
      (`STD_tickCameraChase`); `lend_std`'s round-1 finisher checks had emptied those slots. `verify_finishers.py
      round2` (2026-12-07): a converted Guilmon and the stock Agumon start round 2 with no input; with moves[0..2]
      written 0xFF both wait for CONFIRM (GAME.md §15.7). `lend_std` puts the moves back.
    - ~~The Tech screen lends on each draw call (two full row restores and a lend per `moves_view` call); its
      per-frame cost was unmeasured, and `moves_text` never acts.~~ **CLOSED, under the 1 ms bar: no change.**
      `verify_finishers.py tech_screen --timing` (2026-12-07; the owner's laptop, 165 Hz panel, drawable 1920x1440;
      RelWithDebInfo `build-debug`, 1x OpenGL, the same windowed launch flags as `measure_room_cost.py`, VSync off;
      cases compared inside one launch, as the laptop's ~3x slow state comes and goes, even mid-launch): `moves_view`
      runs 0.33 times a frame (20 Hz), and each call
      restores twice (55 rows, each `spec_of` over 255 species values building a key string) and lends once [read
      from the code]. Emulation-thread busy ms per frame over 10 s, in stage order (lend; declining on a recorded
      lend; declining, the same box drawn; lend again; a stock partner) [run]: slow state 14.42, 14.20, 13.98, 14.26, 14.16
      and 14.02, 13.75, 14.02, 13.22, 13.84; normal 5.68, 6.26, 5.97, 5.93, 6.04. The lend, mean(1, 4) - 3: +0.36 ms
      (noise |1 - 4| 0.16), -0.40 (noise 0.80), -0.17 (0.25) [run]. At most about 0.36 ms a frame on average, so
      about 1 ms on the one frame in three that draws, in the slow state; about a third of that at normal speed
      [inferred]. A fourth
      run saw the slow state switch on after stage 1 (noise 7.4): the tool now FAILs a run whose noise is over 1 ms.
      `moves_text` never acting is by design: the view lends around it (§3.6).
    - An `[override."<key>".finisher]` is checked against the merged entry, and checked again when a later override
      pack sets `effect_type` or `model` (`content_registry.cpp`, the override check); a later pack's other fields
      do not trigger a recheck. None of them feeds the check today.
  - **Done, Phase C:** voices of their own (`[voice]`, "Models, textures and voices"; the converter's version 3).
  - **Open, framework (after Phase A):** more emitted calls no shard can link (datashard, vsync HLE,
    `gte_ws_set_suppress`, `psx_game_option_store`, the widescreen bg2d and mmx6 calls; Digimon World hits none), and
    the interpreter fires neither the exit nor the replace hook, so such plugins now differ by backend (rebuilt and
    static fire, interpreted does not). The preparer's probe is untested until a worker-safe title uses it.

* ~~A battle can halt at its result box after a one-off write of the partner's whole
  stat and HP/MP blocks.~~ **CLOSED 2026-11-15: a test-harness fault, not the port and
  not reachable in play.** The 2026-11-14 integration run wrote Offense, Defense, Speed
  and Brains 999 and max HP, max MP, HP and MP 9999 once in the field, warped to
  DGHA01 with `Game.warp` and won a wild fight; it ended in `FAIL-FAST unknown dispatch
  addr=0x8006306C ra=0x800EDD1C`, with no mods and on older builds alike. The chain:
  1. Those six values at their caps are medal 7's condition (`checkMedalConditions`,
     `src/main/tamer.c:738-746`). The next free-control tick sets tamer state 20, and
     `tamerTickAwardSomething` opens UI box 1 at its substate 4 (`:1798-1812`). Only
     the full set qualifies, so every smaller subset passed.
  2. `Game.warp` then forced tamer state 5 over the open award. The box stayed open
     (state 1) and `MEDAL_AWARD_PENDING` stayed 1, so the award ran again on DGHA01.
     `isUIBoxAvailable(1)` returns yes for an open box (`src/main/game_menu.c:1847-1858`),
     so `createAnimatedUIBox` added a second world object (0x1A4, 1)
     (`src/main/ui.c:216-232`). Write trace on `UI_BOX_DATA[1]` [run]: created at frame
     10506 and again at 10856 with state 1, render `renderAwardSomethingTextbox`.
  3. Each close removes one object (`removeObject`, `src/main/world_object.c:51-79`).
     One survives, with the box's state at 0, so `renderUIBoxAnimated` sends it to
     `renderUIBoxStatic`, which calls the box's render callback every frame
     (`src/main/ui.c:120-137,234-256`). At the halt `WORLD_OBJECTS` slot 15 still held
     (0x1A4, 1) and all six boxes were state 0 [run].
  4. The win's `createBitsBox` set box 1's callback to `renderBitBox`
     (`src/main/battle_ui.c:289`). After the win the field reloads its map data over
     `BTL_REL.BIN` (base 0x80052AE0). A write trace on 0x80063068-0x80063074 showed
     three CD DMA (channel 3) writes to `BTL_renderBattleEndText`: map data at frame
     10707, the battle overlay at 12380, the same map data again at 18189. The leaked
     `renderBitBox` then called `BTL_renderBattleEndText` (`:461-465`; the text buffer
     at 0x80073EA0 is map data by then, so it is not 0) and ran into bytes
     `bf81bc59...` [run].
  The overlay loader's `invalidations 2, stale_blocked 2` were correct: a compiled
  candidate whose live code CRC no longer matches is marked invalid and refused
  (`psxrecomp/runtime/src/overlay_loader.c` `range_candidate_matches`, about line
  3802). RAM really held map data there; a console would have run the same bytes.
  The per-frame max-stats cheat never halted because its medal box opens during
  boot, and `Field.enter` presses cross until the player is in control, which
  closes it before any warp. No stock path that leaves tamer state 20 without the
  award's own close was found: the award stops game time and parks the partner, and
  doors, talk and wild contact are all checked only in free control [inferred]. A
  player who maxes a partner sees the medal box and closes it.
  **Fix:** `Game.warp` (`tools/dwgame.py`) presses cross while the tamer is in a state
  that holds box 1 open (7 pickup, 14 chest, 20 award or sickness) before it forces
  state 5. `tools/verify_warp_award.py` writes the stats (or 999999 bits for medal 13
  with `--trigger money`) just before the warp, wins by a real kill, and checks that no
  box object outlives its box and that control comes back; `--raw` is the old
  warp. Before the fix 4 of 4 halted (two runs of the old `Game.warp`, two `--raw`),
  and `--raw --trigger money` left the same orphan. After it, 5 of 5 passed with no
  orphan and control back [run]. `verify_smooth60.py --fade` still
  flips state 5 itself, with no write that awards a medal first.
* **"Agumon's store" lag (Smooth 60 off), bounded, not fixed**: the Item Keeper costs 1.03-1.17x the plaza in each renderer, resolution and VSync case measured (each once, in a fixed order; 1.25x GPU-bound), with no hotspot; it lags only on a host already near 16.7 ms a frame [inferred] (Software at the default 4x, a slow or power-saving CPU, high resolution on a short GPU; VSync on at 60 Hz may halve such a frame, not run). Table, profile and what a player report needs: `docs/investigations/2026-12-06-smooth60-vsync-flash-lag.md` §4 [run 2026-12-07].
* **W2 UI counter-squash does not work** (§5.2). Dormant.
* ~~Widescreen's entry hooks never ran.~~ **CLOSED (0.4.0)**: the framework
  update made entry hooks plan-selected (§2.2), and the widescreen manifest
  now names `dw.ws.backdrop-align`, `dw.ws.hud-park` and `dw.ws.tile-ladder`.
  With the tile ladder live the tile switches at camera X 195 instead of 141,
  and Run Speed still matches 1x.
* **`main_exe` writes are re-applied unguarded after a savestate load or
  rewind.** A table in overlay-shared RAM must therefore be patched on disc
  (§4.4, `MOD_PACKAGES.md`).
* ~~Machinedramon's model has never been confirmed on screen.~~ **CLOSED
  2026-09-04.** `tools/verify_roster_evolution.py` dumps guest RAM and searches
  it for three byte probes taken from `MUGE.MMD` on the vanilla disc, with a
  control taken while the partner is still the setup species: absent on all
  three before, found at 0x80024800 / 0x80025800 / 0x80028800 after — the file
  loaded contiguously. The body is also on screen in the run's frames.

  Take the probe file off **your own** disc (`tools/extract_disc_file.py`,
  `/CHDAT/MMD3/MUGE.MMD`, 78588 bytes). A copy of the same name from a modified
  disc measured 79774 bytes here and shares no prefix; probing with it would
  have failed for a reason unrelated to the roster.
* ~~Requirement-driven evolution has never been confirmed by play.~~ **CLOSED
  2026-09-04.** Same tool, and it never writes `EVOLUTION_TARGET`. Greymon is
  one of twelve stock species the roster wires to a new target
  (`to[] = [114, -1, 12, 26, -1, -1]`); with the partner's stats shaped to meet
  Machinedramon's requirements and `evoTimer` past the Champion threshold of
  144, the game's own `getChampionEvolutionTarget` wrote 114, and the sequence
  ran to a guest-written `partner_type` of 114. A Python transcription of the
  chooser predicted 114 independently, so the requirement arithmetic is
  understood rather than merely observed.

  Worth knowing for anyone testing this by hand: **Agumon cannot reach any
  roster species.** Its `to[]` is entirely stock. The twelve stock sources that
  can are types 2, 5, 6, 7, 8, 10, 11, 16, 30, 39, 44 and 50.
* ~~**`save_compatibility` does not reach memory cards.**~~ **FIXED 2026-11-15**
  for the roster by `dw_roster_saves.c` (§4.1 "Memory cards"): a card names a
  roster partner's stock stand-in and keeps the true one in spare bytes, so it
  loads on the stock game and Continue with the roster on restores it. Still
  true for savestates: `isolated` scopes their slots to the plan (§3.2).
* ~~The widened raised-flag guard's trigger ids were never audited against the
  disc scripts.~~ **AUDITED 2026-09-04, and it was a real collision. Fixed.**

  `research/roster-band-authoring.md` (now lost) carried a "VERIFY BEFORE SHIPPING" note
  to check that trigger id 0x272 was script-unused. It is not.
  `tools/scan_trigger_ids.py` decodes the shipped bytecode in `DG.SCN` and
  `MAPHEAD.SCN` -- 1834 sections, zero decode errors -- and finds **88 of the
  117 widened ids referenced by disc scripts**, 45 of them in the range this
  roster's 52 species actually reach. They are the "Jijimon announced that X
  joined the city" family at `0x23C + species`, plus treasure-chest flags
  higher up.

  Because trigger flags are memory-card persistent the aliasing ran both ways:
  raising a new species marked a recruitment announcement as already seen, and
  seeing an announcement made `hasDigimonRaised()` true for a species the
  player never owned -- which `evolution.c:1024` uses to score evolution
  targets, so story progress biased what the partner became.

  `dw_roster_flags.c` replaces `setDigimonRaised` and `hasDigimonRaised` and
  re-banks the new species onto ids `0x2CD..`, above the highest id any script
  references (0x2CC) and inside `triggers[100]`'s 800-bit range. The manifest's
  byte patch at 0x800FF7FC is gone and must stay gone -- a patched function is
  refused by native dispatch, and the replacement hook lives inside the body
  that would be refused.

  **Migration:** a save made before this fix keeps whatever the old aliasing
  set. Those announcements stay skipped and species raised under the old scheme
  read as un-raised. Nothing is corrupted; nothing is recovered either.
* ~~**A full training session with a new species is not proven.**~~ **CLOSED
  2026-11-14** by `tools/verify_roster_training.py plan --plan ...` runs
  (`112:0`, then `107:0,78:0,112:68,112:90,107:114,107:68,78:114`; the
  `112:114` row from an `all` run that halted later on the evolution bug)
  [run], for Offense,
  the only training that reads the relocated tables (`TRN_tickOffenseTraining`,
  `TRN2_tickOffenseTraining`; dw_decomp `src/trn/trn_off.c`, `src/trn2/trn2_off.c`).

  *How the test reaches a machine.* No blind search: MAPHEAD row 112 runs DG
  script 108, whose sections 0x51-0x56 are the six signs; each sets pstat 0xFE
  (0 HP .. 5 Brains) and calls routine 7 (`tools/dis_script.py 108`). Offense
  is section 0x53 on map 112 ("Tree Striking"), on map 107 (script 103,
  "Striking", TRN2) and on map 78 (script 75, "Striking Special"). Sections
  80-109 are tile triggers that need CONFIRM on a cell whose collision byte is
  the section number (dw_decomp `src/main/tamer.c:707-711`), so the test reads
  the live collision grid for 0x53 cells, walks onto the nearest and presses
  CROSS through Begin and Normal. The overlay is loaded by routine 39 at the
  section's start, not on arrival.

  *Proven, every session run to its 1200 ticks, results box closed with CROSS,
  control handed back, no counter in state 2 past 127 (the park signature):*

  | Map, overlay | Partner | Relocated entry | Offense |
  |---|---|---|---|
  | 112 TRN | Agumon (3), stock control | anim 0x33, frame 12 | 80 -> 88 |
  | 112 TRN | Machinedramon (114) | 0x2E, 10 | 344 -> 353 |
  | 112 TRN | Gotsumon (68) | 0x2E, 10 | 97 -> 104 |
  | 112 TRN | Tekkamon (90) | 0x2F, 30 | 352 -> 362 |
  | 107 TRN2 | Agumon (3), stock control | | 80 -> 92 |
  | 107 TRN2 | Machinedramon (114) | | 481 -> 495 |
  | 107 TRN2 | Gotsumon (68) | | 500 -> 510 |

  All five TRN read sites read 0x9F00 in the loaded overlay each time. TRN2 is
  the overlay where the stock table hands type 114 frame 0, so the 107 rows are
  the ones that matter most.

  *Not covered.* Map 78's machine (TRN states 7/8, the same relocated entry):
  on the seed card the tamer stands on its 0x53 cells, script 75 with section
  0x53 is loaded and the script is idle, yet CROSS never calls the section and
  no machine is drawn there; cause not found. HP, Defense, Speed, MP and
  Brains training read no per-species *animation* table (they do read
  `RAISE_DATA[type]` and `DIGIMON_DATA[type]` in the shared reward code, both
  roster-filled), so the frame-byte park cannot happen there; not run. The gain formula was not measured. Writing the tamer's
  position does not stick (the game puts it back), so the test only walks.

  The two runs before the evolution fix below crashed on a setup step, not on
  training: forcing Machinedramon to Gotsumon halted the game (same cause).
* ~~**Evolving out of Machinedramon halts the game.**~~ **FIXED 2026-11-14**
  in `tools/gen_roster_mod.py` (`evl_shard_patches`). When a partner evolves,
  EVL shatters the OLD model: per bone, up to 30 shard sets,
  `EVL_buildShardSet` writes 6 bytes per vertex and per leading textured face
  centre, unbounded, from the address `EVL_initEvoSequence` gives
  `EVL_setScratchTop`: `EVL_D_80066274`, a 5,436-byte array, right before the
  flash buffer and the bone-order table the shatter reads next (dw_decomp
  `src/evl/evl.c:1001-1115,1300-1325`, `src/evl/evl_bss_us.c:693`). Stock
  partners need at most 5,292 B (type 60); Machinedramon's model 8,514 B,
  Guardromon's 5,550 B, every other roster species under 5,436 B (the
  generator computes this from the disc's MMDs and asserts it). Seen [run]:
  type 114 through the virus path to Sukamon, the game writing
  `EVOLUTION_TARGET` 39 itself, halted with the runtime's "unknown dispatch
  addr=0x80090CEC ra=0x293C"; the always-on write trace showed
  `EVL_buildShardSet` (pc 0x80061E7C) writing 0x80066274 through 0x8009169B,
  the cascade over the EXE's first page, where a kernel handler node lives
  [inferred from the dispatch's ra 0x293C].
  The fix retargets the one `lui a0`/`addiu a0` pair (EVL 0x80063154,
  0x8006315C) to the roster arena's free tail, 0x9F005100-0x9F007FFF
  (0x5000-0x50B3 is the cup bracket icon table; the generator asserts the
  shards stay above it). After it, three 114 -> Sukamon evolutions completed
  with the shard pointer at 0x9F007242 (8,514 B, as predicted), a stock
  Greymon -> Sukamon control at 0x9F00634E (4,686 B), and 114 -> Gotsumon
  completed in the training run, at the earlier 0x9F005000 placement
  (`tools/verify_roster_battles.py suka`). Guardromon unfixed
  ran 114 B into the flash buffer (pointer 0x80067822) and completed once.
  **1.5 needs no fix: it bounds the shatter itself.** 1.5's EVL jumps from
  0x80061DE0 (inside `EVL_buildShardSet`) to 1.5 code at 0x801F9160, which
  sends a shard set that would cross 0x800677B0 to a spare buffer at
  0x80050000-0x80053FFF, or skips it when that is full too. Seen [run
  2026-11-14, `verify_roster_battles.py suka --dw15 --from-type 92`, twice]:
  a roster-15 Guardromon evolving to Sukamon completed, with a write trace
  armed over 0x80066274-0x80067993 showing at least 2,048 shard writes inside
  the stock array and none past it. Roster-15 therefore leaves the scratch
  where it is (an arena address would fail 1.5's bound every time), and
  `gen_roster_dw15.py` fails if 1.5's jump or bound changes. Machinedramon is
  not in roster-15.
* **Widescreen, not covered by the plate walk** (§5.0d): for the ~10-20
  frames of an iris in which the circle's edge sits inside a reveal, the game
  draws no band on that side, so a lit strip shows there; the STD lose wipe
  (32 narrow columns) and the scrolling star field stay 4:3-wide. Battle
  flashes (BTL POLY_F4), STD/VS and EAB plates match the rule but were not
  reached live. The
  partner-reappearance cull (§5.0e) is verified in the generated code only,
  and particle flashes still cull at the 4:3 edge.
* ~~Widescreen bank backdrop on Software costs a second backdrop raster.~~
  **CLOSED (0.4.0)**: Software keeps the ring at 16:9 and 16:10 and draws
  banks only at 21:9, where it still pays the +12 ms (§5.0h).
* ~~Fishing's camera clamp (B5) shows map-edge black.~~ **CLOSED (0.4.0)**:
  the limit pair is widened while FISH is loaded (§5.0i). A curling match was
  not reached live.
* **Widescreen bank backdrop** (§5.0f, §5.0h): OpenGL, and Software at 21:9;
  Vulkan and netplay's CPU-authoritative path keep the ring and the sliver,
  so at 21:9 they leave the outer 56 px of each reveal uncovered (there is no
  runtime fallback to 16:9). With an HD texture pack on (OpenGL), banks draw
  and use the pack: each bank slot is declared as the 64x128-word tile upload
  it holds (`psx_mod_texture_bank_add_upload`), and the framework matches bank
  draws against that residency. Verified at 21:9 on map 204 with a 30-tile
  Beetle-format test pack (every tile flipped): the reveals changed with the
  pack on/off (mean luma diff 30/38) as the centre did (17), banks drew at
  m = 120. DuckStation-format packs share the code path but were not run.
  Rewind ships since 0.5.0, but the bank path's rewind behaviour is unmeasured;
  save/load and a cold restore are. The ring itself can show a wrong tile in
  a column at some map-25 stops (banks off: 28.9 luma from the art over that
  column, banks on: 1.7); not chased, since the banks paint over it on GL.
  The field walk route never reached map 205 by warp.
* **Widescreen, Birdra Transport (207)** shows 13 columns of black art past
  its cage on the right (12-14 px at 16:10, inside the 33-35 px bar at
  16:9). A repaint failed (§5.0b) and no camera clamp can hide it (§5.0g).
* ~~Four inherited cheats remain suspect.~~ **Stale**: §6.3 names four defects,
  and all four are fixed.
* ~~Prosperity Points ignore new recruits.~~ **Stale — they have counted since
  0.3.0.** The recruit loop's bound WAS widened
  (`tools/gen_roster_mod.py:640`, `0x800EFAD4` `slti 0x3B -> 0x72`), and the
  trigger-id worry that this text records was checked in 0.3.4 and is
  unfounded for THIS band: ids 0x103..0x139 are the same `0xC8 + species`
  recruit family the loop already reads. The band that really did collide was
  the raised-flags one, which is a different guard and is fixed separately
  (above).

### The flagship, as shipped

**This section described future work until 0.3.0, when it was done.** It is
kept because the reasoning still explains the shape of the roster mod, but read
it as history: the 51 species below are raisable today, and what remains is the
short list at the end.

**Fifty-one finished, unreachable Digimon were already on the disc.** Types
63–113 — Panjyamon, Gigadramon, MetalEtemon, Myotismon, Guardromon, Tentomon,
BlueMeramon, Meteormon and more — have complete records, their own models,
textures, skeletons, voices and battle auras. They were enemy-only purely
because the partner-line tables stopped short.

**Every table wall is down.** All eight type-indexed tables that capped the
partner line are relocated and grown to 180 entries (§4.1), verified
byte-identical to the stock images over their stock ranges. The authoring is
done too: per species, an `EVO_REQ_DATA` row (14 fields),
a `RAISE_DATA` row (28 bytes), `EVO_GAINS_DATA` (7 fields), a training-animation
pair in each of the two overlay tables, and evolution branches grafted onto
existing Champions. It came from a donor-copy pass keyed on level, attribute
and family; balance is still playtesting.

Two things are not solved by the relocation:

* ~~**Evo-chart icons — for all 52, not just slot 114.** The chart is a fixed
  61-slot layout with baked screen positions, so there is no free position for
  a new species and copying a donor entry draws the newcomer on top of that
  donor. `EVOCHART_ICONS` is relocated and grown with the other tables, but no
  icon row is authored for **any** of the 52 — the generator has no
  evochart-authoring path, only the relocation and the cursor fix. Slot 114's
  entry is deliberately left zero and what that draws has not been looked at.
  The player-facing consequence is stated in the changelog: the chart still
  shows 62 cells, so the new Digimon do not all appear on it.~~
  **CLOSED (Part 2): the chart lays itself out.** The native chart (`dw_chart.cpp`, laid out by
  `content/content_chart.h`) keeps page 0 as the stock chart and puts species 62, the roster's 63-114 (roster on)
  and pack Digimon on pages 1+ in level bands, each box drawn with disc art, an icon file or the placeholder (§3.6
  "The chart layout"). `verify_chart.py --mode chart` (2026-12-07): case `pages` (the game's boxes equal
  content_check's layout, every box reached on every page) and `icons` (every roster box shows disc art or the
  placeholder) [run].
* ~~Prosperity Points still ignore new recruits.~~ Stale; see above.

Full analysis was in the lost research archive; not re-checked. Tier-3 (type ids beyond 179) was
costed and **rejected**: 304 relocation sites, ALLTIM exactly full, and no
models for the new slots.

---

## 10. Research archive

The `research/` archive is lost. It sat outside this repository, was not packaged,
and a search of the owner's home directory (depth 6, skipping AppData) for
`roster-xref-census*`, `widescreen-w2-dossier*`, `rel_flagship*` and
`roster-band-authoring*` found none of its files. The citations to it were removed
on 2026-11-14. Numbers that came from it are unproven until they are checked against
the decomp or the executable; where they are cited, the text says so.
