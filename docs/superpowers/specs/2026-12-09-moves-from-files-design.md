# Part 9: moves from files (design)

Status: designed 2026-12-09 from a read of the decompilation, the disc and the port, and one throwaway in-game spike
(GAME.md 7.11, "A move list slot past the model's table, run"). The owner picked this part ("2. Part 9", after the
2026-12-09 handover) and delegated design and approval decisions. Master spec:
`docs/superpowers/specs/2026-11-22-moddable-digimon-design.md`. That spec's "New learnable moves are a later step" and its
section 5 ("modded moves later") are what this part builds. `docs/CONTENT.md` "Moves on the Tech screen" is the
modder-facing section it fills in.

## Intent

A modder adds new techniques with one folder per move: a name, an element, its numbers, the effect it plays and the
animation each Digimon plays it with. Players learn them the way they learn stock moves, from enemies that use them, and
also from items and from people on maps. They equip them on the Tech screen's page 2 and fight with them in field
battles, tournaments and Versus. The port ships a small pack of its own moves, so players meet the feature without
installing anything. The owner's aims apply: a memorable experience, very easy modding, mods compatible with
everything, generous rewards for hard fights, players never lose items, saves or progress.

*Phase C note (2026-12-13):* the port's own moves arrive with the map mods. `dw.moves` loads while the Hidden Glade,
the Abandoned Factory or the Black Market is ticked, the places every one of them is got, and not otherwise (Ruling P2,
section 6's write-back).

## Goals

- **Moves are content.** `moves/<name>/move.toml` in any pack, key `<pack>:move/<name>`. The stock techniques already
  have keys (`stock:move/<name>`, CONTENT.md Appendix).
- **Unlimited moves.** No cap on how many moves packs define. A fight lends each one it needs an unused stock technique
  number for the length of the fight, the way pack finishers already work.
- **Stock and pack Digimon both learn them.** A stock Digimon plays a pack move with one of its own animations (the
  move names which). A pack Digimon with its own model can also list the move in its own `moves` and play its own
  animation for it.
- **Learned three ways (Phase B):** from an enemy that uses it in battle (the stock learning rule, with the move's own
  chances), from an item effect, and from a map script statement.
- **Equipped and fought with everywhere:** field battles (`BTL`), tournaments (`STD`), Versus (`VS`).
- **Saves stay safe.** The card holds stock data only. Learned and equipped pack moves are kept by key in the content
  record. A save loaded without the pack plays, and the moves come back when the pack does.
- **The port's own moves (Phase C):** a `dw.moves` pack shipped with the port, about 14 moves (12, Phase C P1).
  Players get them from the port's existing maps: a shop shelf, the hard fights' rewards, and enemies that use them.
- **Moves that are new to look at (Phase D, Ruling M10).** The owner's word, 2026-12-09: new moves must be possible,
  and a move we create is our own work. The no-game-data rule bars copying the disc's bytes, never making new ones.
  So the port gains a way to build original effects, and `dw.moves` ships moves whose effects are all new.

## Non-goals

- **New buff, Counter or other special-behaviour moves.** The five buffs (techs 21, 30, 34, 41, 42) and Counter (0x2D)
  are recognised by their technique number in the battle code (GAME.md 7.4, 7.9). A pack move behaves as an ordinary
  attack: damage, one of the four stock statuses, its element and numbers.
- **New animations for stock models.** A stock Digimon plays a pack move with an animation it already has. Authoring
  model animations is outside this part.
- **A graphical effect editor, or modern-format model importers** (CONTENT.md's "Planned, no part yet" glTF item).
  Phase D's effect builder is a command-line tool over text sources.
- **Digimon World 1.5's Pyro Sphere** (1.5's only real new technique row, 122). No 1.5 species lists it.
- **New finishers.** `[finisher]` (Part 3) already covers them. A move folder is a regular move.

## Anti-goals (a failure even if it technically works)

- A save that crashes, loses moves or loses equipped slots when a pack is removed, updated or reordered.
- A stock technique taught, cast or named wrongly because its number was lent: a lent number must never leak into
  learning, the learned bits, the Tech grid or a saved card.
- A fight that hangs or crashes when the lend cannot be made. It must fall back loudly (logged, counted) to an empty
  slot.
- Any game data in the repo. The `dw.moves` pack either names stock effects and animations by key, or carries
  effects built in Phase D from our own sources (geometry, textures, scripts). Never a copy of disc bytes.
- Any behaviour change with no move packs loaded: every hook declines and the stock body runs (parity test).

## Constraints (read or run, 2026-12-09)

- **Technique numbers.** `MOVE_DATA` has 122 16-byte rows. Rows 0x00-0x39 are the learnable techniques. Battle code
  treats 0x3A-0x70 as finishers, 0x71-0x78 as baby moves and 0x79 as the flatten attack (GAME.md 7.8, 7.10; the
  converter spec's constraints). The table cannot grow by patch. Relocating it means 133 inline readers plus the
  `< 0x71` tests, and the converter design already rejected that. Per-entity resolution in `entityGetTechFromAnim` is
  bypassed by direct `DIGIMON_DATA[..].moves[]` readers (battle_main.c 423, 976, 1196, 2116, 2163, 2169 and their STD
  copies). **So a fight lends pack moves regular numbers.**
- **What a fight loads.** `loadBattleData` builds the effect list from each fighter's four equipped animations after
  `BTL_initializeEFEEngine`: tech = the species row at `anim - 0x2E`, effect id = tech + 0x100. An animation whose tech
  reads 0xFF is cleared there (GAME.md 7.11). STD and VS do the same in their own copies. The finisher lend already
  hooks all three `*_initializeEFEEngine`, `*_handleEFEFileLoaded` and fight exits (`content/content_finisher.cpp`).
- **An equipped move is an animation id.** `stats.base.moves[i]` holds `0x2E + n`, which names both the species row's
  slot n (the technique) and the model's animation entry `0x2E + n` (GAME.md 7). A stock model's animation table ends
  at its own move list (CONTENT.md, Assets).
- **The spike (run).** A technique written into an empty slot after Agumon's finisher, cast through a copy of the
  partner's animation table with that entry aliased to Spit Fire's, played and hit. `Entity.animPtr` (+8) is read only
  by `startAnimation` and `initializeDigimonObject`, and battle start did not reset it (GAME.md 7.11).
- **Effects anchor per species.** A move's EFE script carries lists of {type, bone, offset}. The caster's effect type
  must be on the list, and the entry says where on that body the effect starts. Off the list, the move animates and
  never hits (GAME.md 7.11, 11.2).
- **How many stock Digimon could learn a variant (disc, 2026-12-09).** For each stock technique, its effect's lists
  cover the effect types of the Digimon that hold it, with two exceptions: Fire Tower's lists miss 13 holders'
  types (the WereGarurumon stub, 116-127 and one with no type) and Spit Fire's misses 76. Holders among the raisable 1-65 run from 1 (Horizontal Kick 57) to 23 (Megaton
  Punch, Dynamite Kick); most techniques have 8-18. 63 of 65 partner-line rows have a free list slot: Digitamamon and
  the WereGarurumon stub are full. So a pack move that "plays like" a stock move reaches a useful set of Digimon
  without any new art.
- **Readers of the species row outside fights.** The evolution's best-move pick (`evl.c:1418-1449`), the finisher pick
  (`partner_impl.c:511`, `evl.c:1462`), the Tech grid's sort (`game_menu.c:3229`), battle learning (`battle_ui.c:255`),
  and the menus (`game_menu.c:2332-2354`, `main_menu.c:3238`). All skip or tolerate a 0xFF hole. None stops at the
  first 0xFF except the port's own `finisher_byte`.
- **Battle learning** (`battleMoveLearning`, `src/main/battle_ui.c:223-276`, main executable) reads `usedMoves` (techs
  below 0x3A an enemy fired), `hasMove`, the move row's element, the partner's species row and `MOVE_LEARN_CHANCES`
  (58x3). A lent number fed to it unchanged could teach the stock move it stands for.
- **Existing rulings that bind** (INTERNALS 3.6 "The move pages"):
  - pack moves live at list index 64 and up, learned bits in `LEARNED_EXTRA`, kept by key as `moves_learned`;
  - `hasMove` and `learnMove` overrides take only ids 64 and up;
  - `unlearnMove` (losing all lives) is given ids below 0x3A only, so pack moves are never forgotten;
  - the native choosers' tech count reads bits 0-63 only (changed below, Ruling M4).
- Savestates, rewind and netplay need every run-time choice in guest memory (the arena) and made deterministically
  (master spec, section 13).
- psxrecomp changes only if generic, in their own commit, with a framework test (INTERNALS section 8). None is expected.

## Approaches

1. **Lend a regular number per fight, with an aliased animation entry** (chosen). At each `*_initializeEFEEngine`,
   each pack move a fighter has equipped borrows a number L from 0x00-0x39 that no fighter has equipped. The port
   then:
   - writes the move's row and name into `MOVE_DATA[L]` and `MOVE_NAMES[L]`;
   - writes L into a slot k of the fighter species' arena row;
   - points the equipped slot at `0x2E + k`;
   - repoints the fighter's `animPtr` at an arena copy of its animation table, where entry `0x2E + k` is the
     animation the move names;
   - serves the move's effect for 0x100 + L.

   Everything is put back at fight end, the way finishers are. Every one of the 133 readers sees the right numbers,
   and the spike proved the alias. There is no cap: at most 16 numbers are equipped in a fight, so at least 32 are
   free.
2. **Relocate and grow `MOVE_DATA`.** Rejected: 133 inline sites, the baby-move rows and the `< 0x71` finisher tests.
   The converter spec rejected it for the same reasons.
3. **Resolve per entity in `entityGetTechFromAnim`.** Rejected: the direct row readers above bypass it.
4. **Overwrite the slot of the stock move the pack move plays like** (no alias). Rejected: a Digimon could not equip
   the variant and the original together, which is the kind of restriction the owner rules out.

## Design

### 1. The move folder

`moves/<name>/move.toml`, schema-checked like every content type, with one complete example in CONTENT.md and in
`content new`.

| Field | Req. | Range | What it is |
|---|---|---|---|
| `name` | yes | 1-16 bytes | Its name: battle shout, Tech screen, learned box. The game font's glyphs (CONTENT.md, Text). |
| `element` | yes | `fire` `battle` `air` `earth` `ice` `mech` `filth` | `Move.special`: damage's type factor, the Tech grid row, the learning rule's element match. |
| `animation` | yes | `stock:move/<name>`, a regular stock move 0x00-0x39 except Counter | Each stock-model Digimon plays its own animation for that stock move. A Digimon can learn the move only if its list holds this move. |
| `effect` | no | `stock:move/<name>` (any regular stock move), or an `.efe` file | The effect it plays, served for its lent number. Default: `animation`'s own effect. A file follows the `[finisher]` effect rules (52 B-20,480 B, header fits). |
| `[numbers]` | yes | as `[finisher.numbers]` without `multiplier` | `distance`, `power`, `mp`, `iframes`, `range` (1-3: 4 is the buff range, a non-goal), `status`, `accuracy`, `status_chance`, `flags`. `special` is `element`. |
| `learn` | no | three whole numbers 0-100 | Its `MOVE_LEARN_CHANCES` row: the chance, by which of the partner's three specials matches `element`, of learning it from an enemy's cast (Phase B). Default `[0, 0, 0]`: not learnable in battle. |
| `learners` | no | list of Digimon keys | Narrows who can learn it. Default: everyone the rule below allows. |

**Who can learn it (the learner rule).** A Digimon (stock, roster or pack) can learn and equip move X when either:
- its own `moves` list names X by key, so it plays its own slot's animation (a pack Digimon with its own model; a
  stock-model Digimon only if that slot's animation exists, which `content_check` already enforces for moves); or
- its live move list holds X's `animation` move, and the effect type it fights with is on one of X's effect's species
  lists.

`learners`, when given, intersects with this. `content_check --disc` prints each move's learners in the mod report, and
warns on a move that no Digimon can learn. Without a disc it says the learners are unknown.

### 2. The lend in a fight

At each `*_initializeEFEEngine`, after the finisher lend (`content_finisher.cpp` `lend_fighters`, extended, not
duplicated):

1. **Collect.** For each fighter (0..ENEMY_COUNT): its equipped pack moves (Section 4 says where they are recorded),
   each with its key.
2. **Pick numbers.** Pool: 0x00-0x39, minus 0x15, 0x1E, 0x22, 0x29, 0x2A (buffs), 0x2D (Counter) and 0x2C, 0x30,
   0x37, 0x39 (paired learned bits, odd Tech grid handling). From the pool, remove every technique any fighter has
   equipped (`entityGetTechFromAnim` of its four slots). Take the lowest free, deterministically, in fighter and slot
   order. One move shared by several fighters of one species uses one number.
3. **Slot.** In the species' arena row take the lowest 0xFF slot k. If the row has none, borrow the last slot whose
   technique no fighter of that species has equipped. Write L there. A borrowed slot's own technique is restored at the
   end, and learning reads the pristine row (Section 5).
4. **Rows.** `MOVE_DATA[L]` = the move's numbers, `MOVE_NAMES[L]` = an arena name buffer (as finishers do).
5. **Animation.**
   - The fighter's `animPtr` points at an arena copy of its table, extended to `0x2E + k`. Entry `0x2E + k` = the
     entry of its `animation` move's slot. Offsets are rebased to the copy, and zero stays zero.
   - A Digimon listing X in its own `moves` needs no alias: its slot is X's.
   - One copy per species in the fight, at most four. Each holds 0x3E entries, u32 offsets as `startAnimation` reads
     them (Phase A ruling: the tables are u32, `src/main/anim.c:212-218`).
6. **Equip.** The fighter's `stats.base.moves[i]` = `0x2E + k`. Guard: after an evolution with no move of the new
   form's element, `evl.c` can leave `moves[0]` at the first 0xFF slot, the slot this step writes into; an equipped
   animation that names an empty slot is cleared before the lend picks k.
7. **Record.** Lend records in the arena: {L, species, slot k, the borrowed slot's old byte, the move's entry index},
   plus the original `animPtr` values.

**Tournament intros (Phase A ruling).** `STD_runMatch` lends a second time, before `STD_runIntro`, which starts the
partner's first equipped move before `STD_initializeEFEEngine` runs (GAME.md 15.2); the EFE init then restores and
lends again. Without it a pack-only loadout stalls in the round intro.

`*_handleEFEFileLoaded` serves effect 0x100 + L: the stock move's EFEDAT bytes from the disc, or the pack file
(`content_finisher_effect`, generalised to both lend kinds).

**Restore.** At every fight exit (the finisher hooks), the move restore runs before the finisher restore (the
port's `finisher_byte` stops at the first 0xFF, so it must see the row at rest):
- rows, names, slot bytes and `animPtr`s go back;
- equipped slots return to their at-rest value (Section 4).

DW1 has no soft reset (GAME.md 10.1), so no reset restore exists (Phase A ruling): the restore runs at every fight
exit and at every lend, and a savestate from other packs is refilled with the lend carried over, its exit restoring.
If no number or slot can be had (it cannot happen by the counts above, but it is still guarded), or the move's effect
cannot be read (probed before anything is written; Phase A ruling), that slot fights empty, with `ERROR` in the log
and `content.move.lend_failed`.

**Hits.** The served effect anchors on the caster's effect type (`getOriginalType`, which the port already answers),
so the learner rule's list test is exactly what makes it hit.

**Damage, status, AI.** Untouched: lent rows are read by the stock code.
- An enemy's AI weights its slots as stock.
- The partner's Attack and Moderate commands rank by the lent row's power and cost, which are the move's own.

### 3. The Tech screen

- Page 2+ cells of learned pack moves that the partner can learn by the rule are equipped and unequipped like stock
  cells. `battle_ok` becomes "has a move folder that resolves". Cells of moves the partner cannot learn show as stock
  shows a move outside its list.
- **TECH DATA panel and Techset names.** These use the same lend-for-the-call trick `moves_view` uses for finishers: a
  per-call lend of a number, restored before the call returns, so nothing lives past a frame.
- Page 1 is unchanged: the stock body over the arena row, quirks included.

### 4. Equipped pack moves at rest, and saves

- **At rest** (outside fights) an equipped pack move's slot in `stats.base.moves` holds 0xFF. The arena records
  {slot, move index}. So the card never holds an animation id that names a slot past the model's table. A stock reader
  outside fights sees an empty slot. The port's Tech screen shows the move.
- **An at-rest record counts only while it is still true (Ruling M8, after the plan review).** It records the
  partner's species with the move. It counts only while the partner is that species and the slot's byte is still
  0xFF. Every stock writer of the slots then voids it without a hook: evolution (`evl.c:1455-1458`, and
  `evolution.c:1069`), rebirth (`partner_impl.c:508-509`), the Black Market's evolution, an item's `evolve` and
  scripts. So the new form starts as stock does. The lend also re-checks the learner rule against the live row.
- **The three slots are one budget across both pages.** The port's `equipMove` (page 1 repeats the stock body over
  the arena row) treats a slot holding a pack move as taken. The stock check that keeps the Tech screen from closing
  with no damaging move equipped (`game_menu.c:1747-1766`) counts a pack move.
- **A card is never left with no move (Ruling M9).** When every slot 0-2 of the card copy would be 0xFF because
  pack moves fill them, the lowest slot that holds a pack line gets the partner's first learned regular stock move in
  its row (Phase A ruling: not literally slot 0, so the line's move goes back over it). "Regular" is a stock move
  0x00-0x39 with power != 0; with none learned, the first learned 0x00-0x39. A
  load with the pack puts the record's move back over it. A load without the pack, or in the unmodded game, can
  fight, and a tournament intro does not wait on CONFIRM (GAME.md 15.7). In the live game a pack-only loadout is fine:
  the lend fills the slots before every fight.
- **Content record:**
  - `moves_equipped = ["<slot> <pack> <name>"]`, slot 0-2;
  - `moves_learned` is already there;
  - a record holding `moves_equipped` is the next record format.

  Loaded without the pack, or with a version that dropped the move, the slot stays empty and the line is kept, so the
  move comes back equipped with the pack. A kept line follows Ruling M8 too (Phase A ruling): it is carried only while
  the partner is still that species and its slot is still 0xFF or holds the recorded fill. Loaded with a partner that
  cannot learn it, the line is dropped and the slot is empty: the move stays learned.
- **Tournaments** use the same at-rest record (the live partner fights).
- **Battle Mode registrations (Ruling M7, after the builder check).** Versus fights a card's registrations (GAME.md
  15.6), which `registerBattleData` copies from the partner's three slots (+0x1D), so an at-rest 0xFF would be
  registered as an empty slot. Phase B makes a registration remember them: a per-registration `moves_equipped` in the
  record (the next format), filled by a hook on `registerBattleData` (and `awardMachinedramonData` where it applies),
  carried like `raised` for registrations left unchanged, and read for both cards in Versus. In Phase A a registration
  made with a pack move equipped has that slot empty, which CONTENT.md says until Phase B lands. A record or pack that
  cannot be read leaves the slot empty: never a crash.
- **Savestates, rewind, netplay:** lend records, alias tables and at-rest records live in the arena, and the choices
  are deterministic.

### 5. Learning (Phase B)

- **In battle.** `battleMoveLearning` is overridden in C (main executable).
  - A fired number that is a live lend L is translated to its pack move before any test, so the stock move L never
    enters the stock path.
  - The pack move is learnable when: the partner lacks it, its element is one of the partner's specials, the partner
    is a learner by the rule (not "in the species row"), and the `learn` chance passes.
  - It joins the stock candidates, and one winner is picked at random as stock does.
  - The learned box names it. Its name is read from the move, not from `MOVE_NAMES[L]`, so it does not matter whether
    the restore has run by then.
  - Stock candidates are tested against the pristine rows (the borrowed slots of Section 2.3 restored first).
  - Firing records (`usedMoves`, `battle_main.c:2551`) are untouched: lends are below 0x3A, so they are recorded.
- **Items.** A new item effect `teach`, field only, with a `move` key field. It teaches the partner if it is a learner.
  Otherwise it is refused with the stock "can't use" path and the item is kept. Effect vocabulary 2.
- **Map scripts.**
  - `teach <move key>` teaches the move (silently if not a learner, setting the condition below false);
  - `if knows <move key>` / `if not knows <move key>` test whether the partner knows it.
- **Map characters.** `[[character]] moves = [<key or stock move>, ...]` (up to 4) overrides the record's equipped moves.
  Pack moves fight through the lend. A stock Digimon with a pack move must pass the learner rule, else the folder is
  refused, naming the move.
- **Evolution's tech count (Ruling M4, a change).** The native choosers' and the Evolution Guide's tech count adds
  learned pack moves. A player who learns new moves gets the same credit as for stock ones. Saves without the pack
  count only what they hold.

**Phase B rulings (written back 2026-12-12, after the build; docs/INTERNALS.md "Part 9 Phase B: players learn").**
- **A replacement over a wrap, and how a lend becomes a pack move.** `battleMoveLearning` is replaced
  (`dw.content:move_learning`), not wrapped, and the replacement declines (the stock body runs) when dw.content is inert or
  nothing was fought with a lend. The lend's {L, move index} pairs are kept in `MOVE_FOUGHT` by the fight's exit
  restore, which runs before the learning (`BTL_removeCombatObjects` before `handleBattleEndBox`): a fired L in
  `usedMoves` that `MOVE_FOUGHT` names is the pack move, never the stock move L, so the stock move never enters the
  stock path. Names come from the move, as designed. The restore having run is what makes stock candidates read the
  pristine rows.
- **The roll limit is read, not fixed.** It is the immediate of the word at 0x800ED528 (stock 100; dw.vanilla.gameplay
  writes 50 or 1), read from guest memory; pack candidates roll against it as stock ones do. The replacement sits in
  `check_mod_collisions.py` `ALLOW` with that site and dw.core's four DIGIMON_DATA words it reads from the arena.
- **Ruling A: `MOVE_FOUGHT` is cleared at every combat start** (BTL, STD, VS), whether or not the fight lends or
  `moves_on()` holds, and when the replacement consumes it. Otherwise a lost pack fight leaves {L, index} that a later won
  stock fight using stock move L would read as the pack move.
- **The cross-set sentinel.** Across a refill (a savestate from another pack set) `MOVE_FOUGHT` keeps each L and gets the
  never-loaded index 0xFFFF; an entry whose move is not loaded is skipped silently and never stands for stock L. The
  cost is one pack move not learned after a cross-set savestate in the victory pose's window.
- **`movesPrio` for a character with `moves`** (Task 1 ruling): a listed slot keeps the record's own weight for that
  slot, or the record's largest weight when its own is 0 (else 1); unlisted slots get 0. A usable listed move with weight
  0 is never picked, and all-zero weights run past `moves[]`.
- **Registration fill (Ruling M9 applied to registrations) and the stamp.** A registration made with only pack moves gets
  the partner's first learned stock move in its lowest pack slot on the card, so the card holds a stock move there and a
  match without the pack plays on. The record line is `<reg> <slot> <stamp> <pack> <name>`; the stamp is the FNV-1a of the
  registration's first 0x20 bytes as written to the card, fill included, and the line counts only while the registration
  still hashes to it (a stock registration has no other proof). The live `REG_EQUIP` rows hash the RAM image instead,
  and the two are never compared.
- **The Versus intro lend.** Versus lends at `VS__runIntro`'s entry as well as at the EFE init: the intro starts the first
  slot that is not 0xFF (a pack-only registration would otherwise wait on CONFIRM) and `VS__combatInit` builds the command
  menu from the slots before the EFE init runs.
- **Ruling M4 as built.** The count is a call-original wrap of `getNumMasteredMoves` plus the native choosers' own
  addition, the popcount of `LEARNED_EXTRA`. Both are held at 127, the top of the game's int8 count (the native
  count too, since the final review's fix wave: unheld, 128 learned moves read -128).
- **The `teach` item and script statements.** `stock:move` keys are refused by the `teach` item at load (only pack moves
  have learned bits) and accepted and inert in a script's `teach` and `if knows`.
- **Map character checks** (Task 1 fix round, with the final review's addition). The load checks of a character's
  `moves` run only with a disc, and skip a Digimon whose `moves`, `model` or `effect_type` an admitted pack's override
  changes: overrides merge at stage 5, after a map can still be refused, so the checked row would not be the served
  one. The lend's own check is the floor.
- **The learner's effect type** (final review, replacing Task 3's "the teach derives the type itself"). Every runtime
  learner check (the Tech screen, battle learning, the `teach` item, a script's `teach` and `if knows`, Versus, a record
  load) asks the rows `getOriginalType` reads, a preloaded mod's patch included (the Expanded Roster's type 114 reads
  115); offline and load-time checks read the disc's table. A stock Digimon keeps its own effect type whatever an
  override names, in the rule as at run time.
- **One roll per pack move** (final review). A pack move fought as two lent numbers (two species lent it) rolls once and
  is one candidate at most in the winner draw, as a stock technique is.
- **A stale roster tag** (final review). Versus treats a registration as a roster stand-in only while its tag's hash
  matches the registration (the roster's own rule), so a slot re-registered with the roster off keeps its pack moves.

### 6. The port's own moves (Phase C)

- **The pack.** `dw.moves`, a preloaded pack that loads with the content core, with no launcher toggle (Ruling M5,
  after the builder check: the market, glade and factory folders name its moves and disks, and an unknown key refuses
  a folder, so turning it off would refuse the port's own maps; a move does nothing until a player obtains it). About
  14 moves, two per element.
  - Each is a combination the stock game lacks: an effect played on another move's animation where the lists allow
    it (the spike's Winter Blast on Spit Fire), with its own numbers and status.
  - Names and numbers are ours. In Phase C, effects and animations are stock keys. Phase D adds moves with
    effects of our own (section 7).
  - The builder picks the set by running the learner rule over the disc, so every move reaches at least 6 raisable
    Digimon. Balance follows the effect and power bands of stock moves at each tier.
- **How players get them** (no new maps, so no new art beyond item icons):
  - a "Tech Disk" shelf in the Black Market back room (pack items with `teach`, priced like the market's goods);
  - the hard fights' one-time hauls (the Hidden Glade boss, Machinedramon, MetalEtemon) each add a rare disk, as the
    owner's generous-rewards rule asks. **Catch-up (Ruling M6):** a save that already took a haul before this
    release gets that boss's disk on its next visit to the boss's screen, through a pack flag of its own, so no player
    misses one;
  - the Abandoned Factory's machine enemies use two of the mech moves, so they can also be learned in battle.
- **Docs.** README Mods row, CHANGELOG, CONTENT.md Moves section (built), GAME.md for anything newly read.

**Phase C rulings (written back 2026-12-13, after the build; docs/INTERNALS.md "Part 9 Phase C: the port's own moves";
plan `docs/superpowers/plans/2026-12-13-part9-phase-c-dw-moves.md`).** P1, P2 and P5 replace this section's "About 14
moves", M5's "always loads" and "priced like the market's goods".
- **P1. 12 moves, not 14.** Two per element but filth. The disc gives filth no pair that reaches 6 raisable learners
  (the best real pair reaches 4, and every poison move relabelled filth has no filth-special learner). Filth gets its
  moves in Phase D, whose effects carry their own species lists. The set: Ember Volley, Sunflare Lance (fire); Rapid
  Jab, Meteor Fist (battle); Static Tempest, Gale Spiral (air); Thorn Barrage, Bramble Snare (earth); Frost Burst,
  Glacier Lance (ice); Arc Cannon, Pulse Driver (mech). Each reaches 7 to 16 raisable learners by the rule over the
  disc, and none has a `learners` list.
- **The spec's example pair is not used.** Winter Blast on Spit Fire (section 6, the spike's pair) reaches only 3
  raisable learners (Agumon, Seadramon, Garurumon). Frost Burst plays Winter Blast's effect on Giga Freeze's
  animation instead (14).
- **P2. Off unless a map mod is on (replaces M5's "always loads").** `dw.moves` is a launcher package with one hidden
  feature, `moves`, `default_enabled = false`; each map package's feature has `[[requirement]] package = "dw.moves"
  requires_feature = "moves"`, and each map `pack.toml` `[[depends]] id = "dw.moves"`. A requirement selects a
  default-off feature (`mod_packages.cpp` `set_feature_selected`), logging `mod feature dw.moves/moves activated
  implicitly (required by <package>/<feature>)`. M5's reason still holds, because every folder that names dw.moves keys
  loads only with it. A player with no map mod sees the stock game: no page label, no new savestate namespace, and the
  parity tests unchanged. A modder's pack naming dw.moves keys is refused unless a map mod is on, so CONTENT.md tells
  modders to copy a move instead. The fallback (`default_enabled = true` plus a per-tool off switch) was not needed,
  so README's "with no packs the game is exactly the original" stands (R3).
- **R1. A hidden, default-off feature still obeys `mods/state.toml`.** `PKG("dw.moves","moves")` alone loads the pack
  (`pack dw.moves 1.0.0`, 24 keys, no implicit-activation line); tests load dw.moves that way with no map on.
- **R2/R4. The moves list counts 76 with dw.moves loaded, on 2 pages.** Pack moves start at index 64, so 64 + 12; the
  stock list is `moves count 58 pages 1`. The plan's 70 was wrong.
- **P3. The catch-up flag belongs to each map's own pack** (`dw.glade`, `dw.factory`, `dw.market`), named `boss_disk`,
  since a script's flags are its own pack's. A final name: renaming it would make every save forget it.
- **P4. Numbers.** `distance`, `range`, `iframes`, `flags`, `accuracy`, `status` and `status_chance` are copied from
  the stock row of the move's effect E, so the effect travels and lands as designed; `power`, `mp` and `learn` are
  ours, from the stock tier bands. Only Arc Cannon (16, 13, 0) and Pulse Driver (40, 30, 22) can be learned in battle.
- **P5. Prices are at most 9,999**, the shop's four digits: 3,000, 6,000 or 9,000; `merit_price = 0`, no `sold_at`.
- **P6. The three haul disks are haul-only**: no shop sells them (a player may still sell one back, R8), and they are
  never the factory's two moves.
- **R7, considered and reverted by R8.** R7 made the three haul disks `droppable = false` (never sold or dropped).
  R8 reverted it: two such disks held by a partner who cannot learn them would fill two of ten bag slots for good, so
  the third 9-kind haul would be refused and MetalEtemon's recruit blocked, a soft-lock; and it did not protect the
  disk anyway, since the stock loss-on-defeat `handleItemLoss` ignores `droppable`. All twelve disks are droppable;
  selling one is the player's choice, as with any stock rare item.
- **P-4 (owner follow-up, not built).** `handleItemLoss` (`src/main/script_common.c` about 1327-1381) can destroy pack
  items, the haul disks included, on a defeat.
- **P7. The shelf is a choice menu on both back-room talkers.** The goon, before MetalEtemon is recruited: his hint,
  then `Tech Disks` / `Leave`. MetalEtemon after: `Evolve` (the `market_evolution` service) / `Tech Disks` / `Leave`.
  `Tech Disks` opens BMBR1's `[[shop]] name = "disks"`, the nine shelf disks at their `item.toml` prices. No new map
  record.
- **The catch-up (M6 extended).** Each boss screen's arrival section gives the haul's disk when the haul's trigger is
  set and `boss_disk` is clear, and sets the flag only once the disk is in the bag (trigger 0 set before the `give` and
  tested after it); a full bag says so and asks again at the next arrival. The win path sets the flag before its
  reward, so a new save is paid one disk only. The Black Market holds the catch-up on two screens, BMHD4 (the boss's)
  and BMBR1 (the back room, where a recruited MetalEtemon is met), on `dw.market`'s one flag: a refusal on one and a
  payment on the other pay it once. `give` works in an arrival in the port, so no talk-section fallback was needed.
- **The factory loadouts** (`gen_factory.LOADOUT`, keyed by species; `map.toml` `moves`): Guardromon (92) Prominence
  Beam, Megaton Punch, All Range Beam, Arc Cannon (slot 3 was empty); Mamemon (137) Megaton Punch, Buster Dive, Pulse
  Driver (for Metal Sprinter), Smiley Bomb; Megadramon (172) Arc Cannon (for Megaton Punch), Giga Freeze, DG
  Dimension, Genoside Attack; Machinedramon (115) Megaton Punch, Thunder Justice, Arc Cannon (for All Range Beam),
  Infinity Cannon. Giromon keeps its record's moves. Each stock entry must be the record's own move in that slot
  (`check_cast`), whose MP rule counts a pack move's `numbers.mp` from `gen_moves.MOVES`.
- **Names.** A disk is `<first word> Disk`, but "Sunflare Disk" measured 98 px, past an item name's 96, so Sunflare
  Lance's is the Flare Disk (key `sunflare_lance_disk` unchanged).
- **Packaging.** `dw.moves` keeps the default `save_compatibility` (shared): it loads only beside an isolated map
  package or the isolated dw.core, so its slots already move with the plan. The synthetic disk icons are tracked with
  `git add -f` (`.gitignore` has `*.tim`), and `check_tracked_assets.py` allows `.tim` only at
  `dw.moves/*/moves-pack/items/<n>/icon.tim`.
- **R5. Task 1's review minors were fixed in one round** (wording, the icon-only allow rule, a literal 76 and key list
  in `dwmoves_load`). The game proof that the factory's and market's `[[requirement]]` loads dw.moves was left to
  their own modes, whose folders are refused without it: every factory and market mode loads them.
- **How the moves were proven in game** (Task 2). Each move fights alone (one fight per move, one launch per partner,
  partners a literal `CAST_GROUPS` table checked against `content_check` at run time). The foes are disarmed once the
  fight is on, and a control fight with no move and disarmed foes saw 0 HP falls in 30 s. The effect is proven by the
  served effect bytes, the cast by the partner's cast record (`Entity` +0x50, tech + 0x100), the hit by HP; never by
  `usedMoves`, which holds only non-partner casts. `field_fight` is a local copy of `Run.battle`'s walk plus the
  binding state wait. `dwmoves_off`'s middle launch wins a field fight with slots 0 and 2 on the stock game. The
  control flees: with no move it cannot win.
- **R6. Multi-fight modes set poopLevel 9999 and clear the poop bit before each fight** (`verify_moves.no_poop`), or a
  partner left at poopLevel 0 wild-poops at a win's return and holds the Tamer in state 6. The fix is in verify_moves,
  not in the shared `fresh()`, which has other callers.
- **The factory teaches Arc Cannon** (Task 3). `factory_learn` holds the partner's moves and pins the foes to slot 3
  once no stock move is queued, so every foe cast after the pin is Arc Cannon; the Devimon negative (battle, air, ice:
  no mech) runs in its own launch, since a learned bit persists in a session. No slot-2 fallback was needed: the
  effect heap held with Arc Cannon in Guardromon's slot 3.
- **Test placement** (Tasks 4-5). The catch-up modes are `verify_maps.py` `catchup_glade`, `catchup_factory` and
  `catchup_market`. The market's SPIKE modes pre-set `boss_disk` after setting 631, so BMBR1 shows no box; `old_card`
  and `old_card_room` dismiss the box and assert the disk; the boss modes never reach it (the win path sets the flag
  first). `verify_market.py shelf` is a route mode (fresh card, 631 clear), passing the menu to `Spike` as
  `(rows, row)`, and checks the shelf, a learner's and a non-learner's disk, and the sale. Inside
  it, `f.check` is wrapped to return True on a pass (verify_items' bag helpers branch on the answer), and the pad is
  calibrated once at the arrival and reused (a later calibration walked the Tamer off). Task 5 put the shelf's
  observed behaviour in GAME.md (5.6, 8.9); CONTENT.md followed in Task 6.
- **P-3. Three wall-clock tests** (`Hardening.test_near_caps_inline_tables`, `test_near_caps_worst_measured`,
  `Loader.test_key_chain_16x256`) failed once on a busy host with no C++ change behind them: ruled host speed, not a
  regression. They passed in Tasks 4 and 6 on an idle host; if one fails at the finish, compare against main's build.

### 7. Effects we make (Phase D, Ruling M10)

A pack move's `effect` can already be a `.efe` file (section 1): the lend serves any file that passes
`content_finisher_effect_bytes`' checks. What is missing is a way to make one that is not a copy. Phase D builds it.

- **Recon first, into GAME.md.** An effect file is a header (`EfeFileHeader`, `include/dw/efe.h:155-169`), a TMD,
  scripts run by the battle effect VM (`src/btl/battle_effect.c`), UV animations and a sub-effect list (GAME.md 15.7
  has the header and size rules). Document every script op the stock effects use, with code lines.
- **A disassembler and an assembler, proved by round trip.** `tools/efe_asm.py` turns an effect into text (header
  fields, TMD as its own file, scripts as op lines, UV animations) and back. The proof runs on the user's disc at test
  time: every `EFEDAT.EFE` entry disassembled and reassembled gives the same bytes. Nothing from the disc is
  committed.
- **Original sources.** A new effect is a folder of our own files: a script in the text form, a TMD made by a small
  generator (quads, fans, rings, beams: the shapes stock effects use), textures from PNG through the existing TIM
  writer, and the species list built from the learners we choose. The builder writes the `.efe` beside the move.
  The species list's anchor bones and offsets come from a table per model, read from the stock lists at test time,
  or set by hand for pack models.
- **The `dw.moves` additions.** About six moves with all-new effects, one per element where it fits, each reaching
  at least 6 raisable Digimon through its species list. Each is cast in a real fight by a test mode (damage events,
  no hang), with a screenshot kept for the release notes.
- **Docs.** CONTENT.md gains "Making an effect" (the folder, the text form, the builder, the checks); GAME.md gains
  the VM's ops.

### Order of work

- **Phase A, a move exists and fights:**
  - schema, registry, `content_check` learners and report;
  - the move list's `battle_ok`;
  - Tech screen equip and panels;
  - the lend in BTL, STD and VS;
  - at-rest equips and `moves_equipped`;
  - a test-only `content move teach <key>` command;
  - `tools/verify_moves.py` modes for a stock-model learner and a pack-model learner, both through a real fight.
- **Phase B, players learn them:** battle learning, the `teach` item effect, the script statements, character moves,
  the tech count, Battle Mode registrations that remember pack moves.
- **Phase C, the port's own moves:** `dw.moves`, the shelf, the hauls, the factory enemies, docs, release notes.
- **Phase D, effects we make (Ruling M10):** the effect VM recon, the round-trip assembler, the effect builder, the
  new-effect moves added to `dw.moves`, docs.

Each phase merges on its own, on the owner's word.

## Left to the builder

- Exact arena offsets and sizes: the lend records, four alias tables of 0x3E u32 entries, the at-rest records, name
  buffers. Done through the layout generator.
- Whether the at-rest record lives beside `MOVE_STATE` or in its own arena row.
- The STD and VS addresses of each hook and their four-word guards (the finisher hooks give the pattern), and whether
  `battleMoveLearning` runs before or after the fight-exit restore. The Phase B design already reads names from the
  move either way.
- How Versus reads the second card's content record (Part 6 saves). Empty slots are the floor.
- The precise effect-list read for the learner rule in C (`Disc.efe_lists`' method, in `content_stock.cpp`).
- `dw.moves`' exact list, names, numbers, prices and icons, within Section 6's rules.
- Test seeds and verify-tool modes beyond the two named, and the parity check that no-pack runs are stock.
