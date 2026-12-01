# Part 5: the guide and Biyomon's transport (design)

Status: designed 2026-12-01 from recon of the decomp and both discs (`.superpowers/sdd/2026-12-01-part5-recon/findings.md`,
git-ignored). The owner delegated design and approval decisions.

## Intent

1.5 put two helpers in Jijimon's house: a Renamon who explains evolution, and a Biyomon who flies and sails you around.
Part 5 brings both to the stock game as part of the content system, so 1.5 can retire (Part 6). They should be
something a player remembers, not a test build's shortcut. Because the game is moddable, the guide has to know every
Digimon a pack adds, not just 1.5's.

## Goals

- **The guide.** Botamon's spot in Jijimon's house (the small house, and the grown house's back room) holds the guide.
  Talking to him opens a menu:
  - **"How will my partner evolve?":** advice worked out from the partner's state right now, by the game's own
    chooser (`dw_evo_model`, the one `dw.evoguide` shows). For each Digimon the partner can evolve into, it says how many
    of the three requirement groups are met, and for each group what is needed against what the partner has: stats,
    care mistakes, weight and the bonus. It ends with the one the partner would become now, and what its age means
    (too young yet, or ready). An Ultimate partner, or one with no targets, gets a line saying so. Hidden Digimon
    (`[chart] hidden`) are left out, as the evoguide panel does.
  - **"Any tips?":** the stock talk of the record, unchanged (Botamon's tips or care lecture; in the back room, his
    line).
  - **"Bye."**
- **Who the guide is.** By default, Botamon himself. A pack Digimon with `guide = true` takes his place in those
  records; the first such Digimon by key wins. The 1.5 converter marks Renamon (1.5's 240, `renamon_240`), so with the
  1.5 Digimon pack on, the guide is 1.5's Renamon.
- **Biyomon.** Biyomon (the NPC Biyomon, species 163) stands in the small house and in the grown house's front room, so
  every version of the house has both helpers. Talking to her opens a menu:
  - **Fly like Birdramon:** Birdramon's own flight menu (routine 10), at his prices, to the destinations it already
    lists. It opens once Birdramon has joined the city (trigger 221); before that she says she does not know the way
    yet.
  - **Sail like Whamon:** Whamon's two trips (Factorial Town, Secret Beach Cave). These open once Whamon has joined
    (trigger 224); before that she says so.
  - **Never mind.**
- **Nothing stock is lost.** Every stock talk, step cell, exit and event in the three rooms runs as before. The Airdramon
  scene in the back room (`UNLOAD_ENTITY 5`) still removes the guide, as it removes Botamon.
- **Compatible with everything.** It works with any packs or none. On Digimon World 1.5 the feature gives way (1.5 has
  its own helpers). Saves are untouched.

## Non-goals and anti-goals

- Not 1.5's text. 1.5's Renamon recites the twelve 1.5 Champions in four languages; the stock game is English, and
  computed advice covers every Digimon a pack adds.
- Not 1.5's free, ungated travel. Biyomon follows the stock game's progression: she is a hub in Jijimon's house, not a
  skip.
- No new maps, and no general NPC placement for packs. That is Part 8 (maps from files).
- No game data in the repo: the manifests carry our own records and bytecode; the stock bytes they guard are what a
  guarded patch always carries.

## Recon (measured)

- **Rows** [disc, code]: 218 = ROOM08, the small house (script 178); 205 = ROOM10, the grown house's front (165);
  206 = ROOM11, its back (166). The town door warps to 205 once trigger 220 or 214 is set or prosperity reaches 50,
  else to 218.
- **Records** live in each MAP file's entity block: warps (120 B), an i16 count, then records of 84 B + 6 per waypoint,
  read by `loadMapDigimon` (`overworld.c:1025-1084`) into `MAP_DIGIMON_TABLE`; a record's scriptId (+0x14) is the
  section its talk runs. Botamon is ROOM08 slot 2 (scriptId 7) and ROOM11 slot 0 (scriptId 5). Free slots: ROOM08
  4-7, ROOM10 3-7. The collision block follows the records and ends the file; its row 0 is all wall in all three files
  and no walkable cell is above row 38. A room shows at most 4 models: ROOM08 has Jijimon, Tokomon, Botamon; ROOM10
  Jijimon, Angemon (once recruited), Tokomon.
- **Arrival** [GAME.md 4.3, code]: a row section (`FB` ... `FE`) stores `CURRENT_SCRIPT_ID`, loads the map and places
  its NPCs; its `FE` then sets the map up and runs DG section FE of `CURRENT_SCRIPT_ID`, so a served script's section FE
  runs on every arrival. DG sections can place NPCs (script 166 section 0x3C places Jijimon in slot 3).
- **Talks** run `callScriptSection(CURRENT_SCRIPT_ID, scriptId)`; `getScript` keeps one script buffer
  (`script_interp.c:647-668`), so a `JUMP_TO_FILE` (op 0x17) swaps it and the next talk reloads the room's script.
  The stock section ids: 178: FE 36 5 6 7 14 47 48 49 55 52 53 54 56 33; 165: FE 36 5 6 14 47 48 49 55 7 33;
  166: FE 3C 5 6 7.
- **Flights** [code]: routine 10 is `tickBirdraTransport` (`script_menu.c:987-1045`); it lists the destinations whose
  trigger is set (`birdraFillTargetList` :1724; `BIRDRA_TRANSPORT_TARGETS` 0x8013024C: GCAN03 221, GIAS01 190, KODA00
  188, FRZL06 351, MIST05 147, BETL01 210) and, on a pick, runs MAPHEAD section 0x4E3, whose lines name speaker 5
  (Birdramon's scriptId in his own room). Whamon's trips are `WARP_TO 152 1 255` and `WARP_TO 142 2 61` (script 162
  section 0x37), gated by `IF trigger 224 clear`.
- **1.5** placed 240 over Botamon in ROOM08 and ROOM11, appended 240 to ROOM10 and Biyomon 163 to ROOM08 only, grew
  DG.SCN for its talks, and repointed MAPHEAD 0x4E3 to a body that picks speaker 9 or 5 by pstat 254.

## Approaches

1. **Trampoline scripts, served by the port** (chosen). Each house row's `SET_SCRIPT` operand (2 B, a guarded MAPHEAD
   patch) names a script id the port serves (237, 238, 239). Its sections are 6-byte `JUMP_TO_FILE <stock script>
   <same section>` trampolines for every stock section id, plus the guide's and Biyomon's sections, so no stock
   bytecode is copied or moved. The guide's advice is a separate served id (240), rebuilt from the partner's state
   every time it is loaded, which is every time it is asked for. Records: Botamon's stay, with their species swapped at
   map load when a pack names a guide; Biyomon's is added at map load (below) and placed by the served script's
   arrival section.
2. **1.5's way:** rewrite the stock section tables and move section FE in DG.SCN, append records by moving the collision
   block, and write static text. It copies stock bytecode, the scripts have no room in their slots, and static text
   cannot know a pack's Digimon.
3. **A `getScriptSection` override** that answers extra section ids from guest memory. It needs a hot-path override and
   a flag to reach Botamon's own section 7, which the guide replaces. Approach 1 reaches it with a plain jump.

## Design

### Package and parts

- A generator `tools/gen_house.py` writes the package `dw.house` (feature `house`, on by default, `conflicts` with
  `dw.1_5`): the guarded patches (three MAPHEAD `SET_SCRIPT` operands; MAPHEAD section 0x4E3's table entry and its tail
  body, below; the ROOM08 and ROOM10 records only if the map-load route below fails) and the plugin `dw.house`
  (`dw_house.cpp`).
- The plugin serves script ids 237-240 from `getScript` (the hook `dw_newmaps.c` already filters at 0x80106218), as a
  filter registered under its own plugin name, built in host memory and written into the script buffer as
  `dw_newmaps_get_script` writes its MMM.DAT scripts. It serves 237-240 whenever the plugin is active; a mod serving
  the same ids would clash, so GAME.md 4.1 marks them taken (final review M3: a gate on the row operand would not
  separate two users of one id).
- **Phases** (as Part 4): **A**, the trampolines and the guide (the field `guide`, the advice, the species swap); **B**,
  Biyomon (her record, talk, flights, sails, section 0x4E3).
- **The trampolines are proven first** (Phase A's first task, row 218 alone, before any guide code): the readers of
  `CURRENT_SCRIPT_ID` (`script_interp.c:2701, 2710`, `tamer.c:677, 705, 710`, `overworld.c:1319, 1334`) still work with
  it at 237, and `JUMP_TO_FILE` leaves it alone; then everything already in that room runs (the opening:
  `verify_starters stock`; death, the egg box and naming: `verify_eggs stock`, `box`, `save`; a save at Jijimon and
  CONTINUE; every exit and the step cell). A stock talk now re-reads its stock script from DG.SCN: if that costs
  frames, the plugin caches the three stock scripts.

### The trampoline scripts (237 = row 218, 238 = row 205, 239 = row 206)

- A section table with one entry per stock section id of the row's stock script, each body `JUMP_TO_FILE <stock id>
  <id>`, plus the house's own sections: in 237 and 239 the guide's (the record's scriptId: 7 in ROOM08, 5 in ROOM11,
  replacing the trampoline of that id), in 237 and 238 Biyomon's (scriptId 9). Built at activation from the stock
  section lists above, checked against the disc's scripts at generation time.

### The guide

- His section: a `SET_SELECTION` of three rows. "How will my partner evolve?" is `JUMP_TO_FILE 240 0`; "Any tips?" is
  `JUMP_TO_FILE <stock script> <his scriptId>`; "Bye" ends.
- Script 240 is built every time it is loaded: text boxes from `dw_evo_model` and the content system's names, in the
  game's text encoding, within the text limits (3 rows, under 244 px a row; GAME.md 4.9), one box per target and a
  closing box, bounded to the 0x4000 B script buffer (past it, a last box says there are more). It runs as his speaker.
- The guide's species: the first Digimon by key with `guide = true` (a new top-level bool field), found at activation
  and bound by key each time row 218 or 206 loads (slots rotate). The plugin then rewrites the Botamon record's species
  and the row's `LOAD_DIGIMON 1` / `SET_DIGIMON 1` to its slot with the content system's place machinery
  (`content_assets.cpp`, `scriptLoadModel` and `scriptSetDigimon`), scoped to those two rows, and the Airdramon scene's
  `UNLOAD_DIGIMON 1` (script 166 section 0x3C) too, so the scene frees the guide's model as it frees Botamon's. With
  none, or when the guide's model does not fit the room's heap (measured with GAME.md 3.11's method on rows 218 and
  206, and during a rebirth in row 218, where the baby's model and TAMA load), Botamon stays and the log says why.

### Biyomon

- Record: species 163, no waypoints (followMode 0), scriptId 9. ROOM08 at (850, 0, 150), facing as 1.5 placed her;
  ROOM10 at (260, 0, 380), the spot 1.5 gave Renamon. Preferred: the plugin writes it into `MAP_DIGIMON_TABLE` slot 4
  (ROOM08) or 3 (ROOM10) when the room's records load, at the point `content_assets.cpp` already rewrites record types,
  so no map file is patched. If the game needs the record in the file (the count), the fallback is count + 1 with the
  84 B record over the first 84 B of collision row 0 (all wall, unreachable), spiked in the game on both files first.
- Placement: the served script's arrival section (FE) runs `LOAD_DIGIMON 163`, `SET_DIGIMON 163 <slot> 0`, then
  `JUMP_TO_FILE <stock script> FE`. ROOM10 then shows Jijimon, Angemon (once recruited), Tokomon and Biyomon: 4 models;
  the heap is measured with Angemon present.
- Talk: `SET_SELECTION` "Fly like Birdramon / Sail like Whamon / Never mind". Fly: `IF trigger 221 clear` → her line;
  else `SET_PSTAT 254 9`, `CALL_ROUTINE 10`. Sail: `IF trigger 224 clear` → her line; else a second selection,
  "Factorial Town / Secret Beach Cave / Never mind", each Whamon's own `WARP_TO`.
- **Section 0x4E3**: its MAPHEAD table entry is repointed (a guarded patch) to a short body in the MAPHEAD tail: `IF
  pstat 254 == 9` → Biyomon's own goodbye and the same teleport as stock's body; else a jump to the stock body, which
  stays where it is. Its exact ops come from decoding stock 0x4E3 in Task 1.

## Verification

Offline: the generator's checks (stock section lists equal the disc's; guarded bytes as expected; records within the
collision row; MAPHEAD tail room). In the game (silent runs, hdb-world seed): each house row loads with every stock NPC
and Biyomon; every stock talk still runs (through the trampolines); the guide's advice matches `evoguide`'s model and
the game's pick; Biyomon's flight (trigger 221 set) teleports from row 218 and from row 205 (not in `SHOP_MAPS`), and
its gate holds (clear); her sail warps (trigger 224) and its gate holds; the Airdramon scene still runs, with Botamon
and with a pack guide; with the 1.5 pack on the guide is Renamon; with `dw.house` off the house is stock; the field
after leaves the house normally; save and continue.

## Left to the builder

The guide's and Biyomon's lines (in character: the guide patient and clear, Biyomon eager); the advice's exact layout;
how a target's name and numbers fit a box.
