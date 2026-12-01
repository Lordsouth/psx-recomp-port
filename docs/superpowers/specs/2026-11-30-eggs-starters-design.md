# Part 4: eggs and starters (design)

Owner: delegated all design decisions (2026-11-29). Parent design: `2026-11-22-moddable-digimon-design.md` §6. This
document fixes what that section left open, from recon of the stock code (dw_decomp) and the 1.5 image.

## Intent

The egg list and the new-game partner list become data. A modder's Digimon can hatch from an egg after a partner
dies, or be a new game's first partner, by a field in its file. 1.5's eight eggs and four starters come over through
the converted pack, on the stock game, beside the stock ones: nothing stock is removed.

## Goals

- **Starters.** A new game can start with any Digimon marked `starter`, beside stock Agumon and Gabumon, each with its
  starting move (and starting stats when given).
- **Eggs.** The rebirth egg box offers every Digimon marked `egg`, beside the four stock eggs; the chosen egg hatches
  into it, with its rebirth stats.
- **1.5's lists.** The converter marks 1.5's four starters (Veemon, Wormmon, Renamon, Guilmon) with their starting
  moves and its four new eggs (Chicomon, Leafmon, Pabumon, Jyarimon) with their egg shapes, from 1.5's own data.
- **No caps, compatible with everything:** any number of starters and eggs, from any packs; saves keep working.

## Non-goals and anti-goals

- Not a new-game redesign: Jijimon's scene and questions stay. Anti-goal: with no pack starter or egg, anything a
  player sees or the game computes differs from stock (the choosers do not open; no extra `rand()` call).
- No 1.5 code copied: 1.5's egg box and DOOA replacement are its own code; the port reads only its data.

## Recon (measured; `[code]` dw_decomp, `[M]` the 1.5 image)

- **Stock new game** (`src/main/main.c:3438-3456`): `newGameScene` runs Jijimon's questions
  (`newGameStateMachine`, `src/shop/script_menu.c:1144-1260`: two two-way selections, states 7 and 0xB, then state 8
  writes pstat 0xFE = 0, state 9 = 1), then `main` picks type 3 (Agumon) for pstat 0xFE 0, else 17 (Gabumon), calls
  `initializePartner(type)` and `setDigimonRaised(type)`, then runs MAPHEAD section 0xCC [code].
- **Starting move** (`src/main/partner_impl.c:496-503`, `initializePartner`): type 3 gets `moves[0] = 0x2E` and
  `learnMove(2)`, type 17 `moves[0] = 0x30` and `learnMove(0x2B)`; any other type learns nothing [code].
- **1.5's starters** [M]: `main`'s two-way pick becomes `(0xB8C5CF72 >> (pstat 0xFE * 8)) & 0xFF`: 114, 207, 197, 184
  (Veemon, Wormmon, Renamon, Guilmon); Agumon and Gabumon are gone. Its `initializePartner` loops a table at
  0x801F9F60 of `{u16 species, u8 move, u8 anim}` (ended by species 0): 114 move 2 anim 46, 207 move 37 anim 49,
  197 move 43 anim 48, 184 move 2 anim 46. In each, anim = 0x2E + the move's index in the species' move list
  (checked on the converted pack), as stock's two are.
- **Stock rebirth** (`src/dooa/dooa.c`, `src/doo2/doo2.c`, `src/main/evolution.c:1054-1080`,
  `src/main/partner_impl.c:758-809`): DOOA sets `eggSlot = rand() % 4` (:1764); DOO2's egg box draws four icons and
  moves a cursor over them (`DOO2_openEggBox`, `DOO2_tickEggInput`, `DOO2_renderEggIcons`, 0x8007189C, 0x80071934,
  0x800708B0); DOOA hatches `REINCARNATE_BABY_TYPE[eggSlot]` (main exe 0x80134BAC: 1, 15, 29, 43) through
  `loadVLALL`, `loadMMDAsync` and `reincarnatePartner`; the 3D egg is TAMA.TMD objects `eggSlot * 6 + i` with
  TAMA.TIM; `initializeReincarnatedPartner` sets base stats only for types 1, 15, 29 and 43 (`setReincarnateStats`,
  plus `DEATH_STATS` x tamer level on a natural death) [code].
- **1.5's eggs** [M]: its DOO2 jumps from those three functions into its own egg-scene overlay, 17 sectors at LBA
  170406 ("MWo1" header, loaded at 0x80080000 in place of DOOA). Its egg table, at blob offset 0x78B0 (its egg-box
  code reads the count at 0x800878B0): u16 count 8, u16 3,
  then per egg `{u16 baby type, u8 egg shape 0-3, u8 egg texture 0-7, u8 r, g, b tint, pad}`: 1/0/0, 15/1/1, 29/2/2,
  43/3/3, 196/1/4, 205/0/5, 192/2/6, 221/3/7, tint 0x80 each (neutral). Its box takes 1-19 eggs. Textures 4-7 come
  from its grown TAMA.TIM (+8.5 KB). Its `initializeReincarnatedPartner` gives every type outside 2-65 Botamon's
  rebirth stats (90, 110, 10, 11, 9, 10).

## Approaches

1. **Choosers of our own, opened only when a pack adds to a list** (chosen). The stock scenes run as they are; a
   starter list after Jijimon's questions, and the egg box extended past four, appear only when a pack declares a
   starter or an egg. Stock stays byte-for-byte stock otherwise.
2. Replace Jijimon's questions with a starter list always. Rejected: changes stock for every player.
3. Port 1.5's egg box and DOOA replacement. Rejected: copying 1.5's code, and its 19-egg cap.

## Design

### Fields (`digimon.toml`)

- `starter = true`, or `[starter]` with `move = <move key or stock move id>`. The starting move is learned and
  equipped in its move-list slot (`moves[0] = 0x2E + index`); it must be one of its `moves`. `true` means its first
  move. Starting stats: its `stats` table when given, else what a new game gives (measured in Phase A). Starting
  lifetime: its `lifespan` (hours) when given, else what a new game gives (360 stock, more with a longer-life mod).
- `egg = true`, or `[egg]` with `shape = 0-3` (which stock egg model: 0 Botamon's, 1 Punimon's, 2 Poyomon's,
  3 Yuramon's; `true` means 0), `tint = [r, g, b]` (0-255 each, 128 neutral; omitted: neutral). Phase C adds its own
  `texture` and `icon` files. Rebirth stats: its `stats` table when given (hp and mp as stock, base values before the
  natural-death inheritance), else Botamon's, as 1.5 gives its new babies; its `lifespan` when given, else what a
  rebirth gives.

### Starters (Phase A)

- When at least one pack Digimon is a `starter`, Jijimon's second answer opens a starter list instead of ending the
  questions: every starter (Agumon, Gabumon, then pack starters by key), the cursor on the one his questions chose,
  scrolled when longer than the box. Confirming binds a pack starter's key and records the choice in the arena
  (guest RAM, so a savestate carries it).
- Hooks (measured: `initializePartner` holds dw.core's table retargets and the longer-life mod's lifetime patch, so
  it is wrapped, never replaced; `setDigimonRaised` is already the roster flags' replace hook; `newGameStateMachine`
  holds core patches and is also called from `script_interp.c:512`): a wrap of `initializePartner` puts the chosen
  value in its type argument, runs the original, then applies the move, stats and lifespan; the roster flags'
  `setDigimonRaised` takes the same value while the choice is pending, then clears it. The choice applies only with
  `MAIN_STATE == 0`, and is cleared when a new game's scene starts, so an abandoned new game never reaches a
  Continue.
- `main`'s `initializePartner(type)` and `setDigimonRaised(type)` take the chosen value; the starting move comes from
  the field (stock Agumon and Gabumon keep stock's code); starting stats from `stats` when given.
- With no pack starter, nothing opens and nothing changes.

### Eggs (Phase B)

- When at least one pack Digimon is an `egg`, the egg box lists the four stock eggs then pack eggs by key, scrolled
  past four. A pack egg draws its shape's icon and 3D egg (tinted), and hatches into its Digimon (bound before the
  model and voice loads); its rebirth stats as above. DOOA's random `eggSlot` is left as stock computes it when
  no pack egg exists; with pack eggs the egg box's choice decides (the box always opens before the hatch).
- With no pack egg, nothing changes.
- Recon first (Phase B): whether every death route opens the egg box before the hatch, or DOOA's `rand() % 4` alone
  decides on some (natural death, out of lives); the design follows what the code does.

### Egg looks of their own (Phase C)

- `[egg] texture = <file>` (a TAMA.TIM-format texture for its 3D egg) and `icon = <file>` (its box icon). The
  converter copies 1.5's four new egg textures and icons. Formats and limits are measured in Phase C.

### The converter (`converter_version` 4 in Phase A, 5 in Phase B)

- Starters (Phase A): each species in 1.5's starter table gets `[starter] move = <stock move key>` in place of
  `starter = true`; its anim must be 0x2E + the move's index (else an error).
- Eggs (Phase B): each non-stock entry of 1.5's egg table gets `[egg] shape = <shape>` (tint omitted when 0x80, 0x80, 0x80);
  the table is found by its checks in the egg overlay (blob offset 0x78B0 on the known image) and checked (count 1-19, its first four the stock babies,
  every other type a converted species).

## Phase B amendments (2026-12-01, recon of the decomp and the manifests)

- **Two routes, two pickers** [code]: a natural death opens DOO2's egg box (`DOO2_openEggBox` 0x8007189C,
  `DOO2_tickEggInput` 0x80071934, `DOO2_renderEggIcons` 0x800708B0; four icons from `EGG_ICONS` 0x80134BA0, CLUT row
  492 + i); out of lives, `DOOA_getSequenceState` (0x80084810) picks `eggSlot = rand() % 4` and no box opens. Both
  hatch `REINCARNATE_BABY_TYPE[eggSlot]` (main executable data 0x80134BAC, no patch, no owner), read at the moment of
  each of the three hatch calls, and `eggSlot` also picks the 3D egg (TAMA.TMD objects `eggSlot * 6 + i`).
- **How a pack egg hatches:** `eggSlot` stays an egg shape (0-3) for the visuals; when a pack egg is picked, its baby
  (bound by key) is written into `REINCARNATE_BABY_TYPE[shape]` for the rebirth, the other three rows set to stock's.
  The table is written back to stock right after `initializeReincarnatedPartner`, so outside a rebirth it is always
  stock. Picks: the box (natural death) lists the four stock eggs then pack eggs by key, four icons at a time,
  scrolling; out of lives, with pack eggs, one extra guest `rand()` picks among all of them (none without pack eggs).
- **Hooks:** the three DOO2 functions and `DOOA_getSequenceState` (overlays) are overridden only while a pack egg
  exists (declining otherwise); `initializeReincarnatedPartner` (0x800A5198) holds dw.core's RAISE retargets and the
  longer-life patch, so it is a wrap: after the original, a pack baby gets `setReincarnateStats` (0x800A5444) as a
  guest call with its `stats` or Botamon's (90, 110, 10, 11, 9, 10), which keeps the natural-death inheritance, and its
  `lifespan` when given; then the table goes back to stock.
- **Tint moves to Phase C** with the textures: Phase B pack eggs draw their shape's stock icon and egg.
- **The converter (`converter_version` 5):** finds 1.5's egg table in its egg overlay (LBA 170406, 17 sectors) by its
  checks (count 1-19 before entries of 8 bytes whose first four types are 1, 15, 29, 43) and gives each other entry's
  species `[egg] shape = <shape>`.

## Verification

Offline: `content_check` tests for every field form and refusal; converter determinism and the new rules. In the
game (silent runs, hdb-world seed, absolute paths): a new game with a pack starter (the list, the choice, its move,
save and Continue); a new game with no pack starter (stock flow, Agumon by the stock answers); a rebirth into a pack
egg (the box past four, the hatch, its stats, save and Continue); a rebirth with no pack egg (stock box).

## Left to the builder

The list box's look and size within the game's UI style; how the egg box scrolls; error texts; whether starting
stats with no `stats` table need any write at all (Phase A measures what a new game gives).

## Phase C amendments (2026-12-01, recon of TAMA.TIM / TAMA.TMD in both images)

- **What an egg's look is** [M, both images]: TAMA.TIM is one 4-bit picture, 256 x 80 px at VRAM (576, 256), CLUT
  16 x 16 at (128, 488). The egg models' art is u 0-95, v 0-79, shared by all four shapes; each shape's TMD objects use
  CLUT row 488 + shape (CBA 0x7A08 + 0x40 * shape, TSB 0x19), so a stock egg's colours are its palette. The box icons
  are four 32 x 32 pictures at u 96-223, v 0-31 (`EGG_ICONS`), drawn with CLUT rows 492 + i. 1.5's TAMA.TMD is the
  stock file; its TAMA.TIM grows to 256 x 144 px with 32-colour CLUT rows: textures 4-7 are the second 16 colours of rows
  0-3 (dark blue, green, olive and white, red: Chicomon, Leafmon, Pabumon, Jyarimon) over the same art, and new icons
  sit from v 80. 1.5's egg box (its overlay's icon loop, 0x80087DFC-0x80087F90) draws a 28 x 32 sprite: texture t < 4
  the stock icon (u from its table 98, 162, 194, i.e. stock's 32 px cells less 2 px a side; CLUT (128, 492 + t)),
  t >= 4 with i = t - 4: u 28 (i mod 9), v 80 (i <= 8, else 112), CLUT (144, 488 + i), the sprite's r, g, b the
  entry's tint [M, code read]. The 3D egg's palette for t >= 4 is taken as the same CLUT (144, 488 + i) [inferred
  from the icon loop and the palette sheet].
- **Fields:** `[egg] texture = "<file>.tim"`: a 4-bit TIM, one 16-colour CLUT row, image 96 x 80 px (24 x 80
  halfwords): the egg's art and palette while it hatches. `[egg] icon = "<file>.tim"`: a 4-bit TIM, one 16-colour CLUT
  row, image 32 x 32 px: its box icon. Files only (no stock keys); anything else refuses the folder with the reason.
  Omitted: its shape's stock art, palette and icon.
- **Tint is dropped:** 1.5's eight tints are all neutral (0x80), and a palette recolours fully.
- **VRAM:** an icon is written every frame it is drawn into the slot s = its index mod 4 (pixels (576 + 8s, 336), CLUT (608,
  336 + s)), inside the block INTERNALS 3.6 proves is menu scratch (x 576-650, y 256-435); the hatching egg's texture is
  written once its pick is final (the rebirth's start, `DOOA_getSequenceState`'s first call, after TAMA.TIM's load in
  the dissolve) over TAMA's own art (576, 256) and its shape's CLUT row (128, 488 + shape), which every rebirth reloads.
- **The converter (`converter_version` 6):** each new egg's texture t >= 4 (i = t - 4) gives `egg_texture.tim` (1.5's art
  u 0-95, v 0-79, CLUT row i colours 16-31) and `egg_icon.tim` (32 x 32: 1.5's 28 x 32 picture at u 28 (i mod 9), v 80 or
  112, centred with two transparent columns a side, as stock's cells are; the same palette).
