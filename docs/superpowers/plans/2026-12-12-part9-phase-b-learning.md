# Part 9 Phase B: players learn pack moves (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** players learn pack moves the three ways the spec names: from an enemy that casts one in a field battle, from
a `teach` item, and from a map script. Map characters can fight with pack moves. The evolution tech count credits
learned pack moves. Battle Mode registrations keep their pack moves into Versus. With no move packs, every game path
is stock.

**Architecture:**
- **Enemies.** A map character's `moves` are written into the served record. A pack move's slot holds 0xFF there,
  and the arena block `CHAR_EQUIP` names the move. Phase A's lend, which is partner-only today, becomes per fighter:
  - every fighter's pack moves get lent numbers;
  - each species in the fight gets its own `MOVE_ALIAS` row;
  - one move shared by fighters of one species still uses one number.
- **Battle learning.** The BTL exit restore runs before `battleMoveLearning` (`BTL_deinitializeCombat`,
  `battle_main.c:749` then `:768`). So the restore first copies {L, move index} into `MOVE_FOUGHT`. A replacement of
  `battleMoveLearning` reads that copy and judges stock and pack candidates in one stock-style draw. It declines when
  `MOVE_FOUGHT` is empty, so the stock body runs.
- **Items and scripts.** Both go through one helper, `dw_move_teach`. The item effect is `teach`, under effect
  vocabulary 2. The script forms are the new call kinds `Teach` and `Knows`, in the 0x8000 call band.
- **Registrations.** `registerBattleData` is wrapped. The wrap records the partner's at-rest pack moves per
  registration in `REG_EQUIP`, and a new format-9 record line keeps them. Versus reads both cards' lines into
  `VS_EQUIP`, and the VS lend uses them.

**Tech Stack:** C/C++ game plugin (CMake + clang toolchain), Python 3 generators and game-run tools, TOML.

**Spec:** `docs/superpowers/specs/2026-12-09-moves-from-files-design.md`, Phase B: Section 5, Section 4's
registrations (Ruling M7) and Ruling M4. Phase A is merged (main 0722e98). Its plan,
`docs/superpowers/plans/2026-12-09-part9-phase-a-moves-fight.md`, and INTERNALS "Part 9 Phase A" describe the lend
this plan extends.

## Global Constraints

- Every Phase A global constraint holds (its plan's list), except the branch: **`feat/part9-moves-b`**, local only, no push, no merge.
- **Phase A's limits that Phase B lifts:**
  - "enemies have none" ends here: map characters can carry pack moves;
  - "a registration made with a pack move equipped has that slot empty" ends here;
  - the `learn` warning `battle learning comes with Part 9 Phase B` is removed.
- **Arena.** New blocks go in `gen_content_core.py`'s `LOW` group after `MOVE_ALIAS`, which ends at 0x7690. There is 0x970 B free below `DIGIMON_DATA`'s 0x8000. The sizes:

  | Block | Size | Rows |
  |---|---|---|
  | `CHAR_EQUIP` | 0x44 | header u16 map id + pad, then 8 records × 4 slots × u16 move index, 0 = none |
  | `MOVE_FOUGHT` | 0x44 | header u8 count + 16 × {u8 L, u8 pad, u16 move index} |
  | `REG_EQUIP` | 0x190 | 40 registrations × {3 slots × u16 index, u32 stamp} |
  | `VS_EQUIP` | 0x1E0 | 2 cards × 40 registrations × 3 slots × u16 index |

  If they do not fit, stop and report.
- **`MOVE_ALIAS`** already has 4 rows. Phase B uses one row per species in the fight, at most 4. Phase A used row 0 only.
- **Lend pool and slot rules** are Phase A's. `MOVE_LEND`'s 16 rows bound a fight's lends: 4 fighters × 4 slots. A 17th lend fails like any failed lend: `ERROR` in the log, `content.move.lend_failed`, the slot empty.
- **Battle learning.**
  - **USA addresses:**
    - `battleMoveLearning` 0x800ED3B4;
    - `MOVE_LEARN_CHANCES` 0x80125FA4 (58 × 3 u8);
    - `BTL_appendMoveLearnedText` 0x80062D70;
    - `learnMove` 0x800E5F14;
    - `hasMove` 0x800E5EB4;
    - `COMBAT_DATA_PTR->player.usedMoves[12]`, ended by 0xFF (`include/dw/combat.h:106`).
  - **The roll limit is not fixed.** It is the immediate of the word at 0x800ED528. Stock is `addiu a0, zero, 100` (0x24040064), and `dw.vanilla.gameplay` rewrites it to 50 or 1 (`tools/gen_gameplay_mods.py`). The replacement reads that word: the immediate when the high half is 0x2404, else 100. It goes in `check_mod_collisions.py` `ALLOW` as a replacement that reads that site, like `tri_exit_state`.
- **Effect vocabulary 2.**
  - `CONTENT_EFFECT_VOCABULARY` becomes 2. Every "effect vocabulary 1" text changes with it: `content_schema.cpp:360`, `content_effects.h:1`, `docs/CONTENT.md:1024` and `:1038`, `tools/test_content_check.py:2800`.
  - `teach` takes one field, `move`, a `<pack>:move/<name>` key. It is field only: the item must have `use = "field"`, as `evolve` must.
- **Script statements.**
  - `teach <move key>`;
  - `if knows <move key>` / `if not knows <move key>`.
  - Both are `CallKind`s in the call band (`CALL_BAND` 0x8000), run where `content_flags.cpp` runs `Flag` and `VarSet`.
  - An unknown key refuses the folder through stage 4, as `give item` does (`<pack>/<path>/script.txt: unknown key '<k>'`).
- **Character moves.** `[[character]] moves`: 1-4 entries, each a `stock:move/<name>` in the character's species row, or a pack move key.
  - It requires `digimon` in the same table.
  - A stock-model species with a pack move must pass the learner rule. With a disc, a failure refuses the folder, naming the move. Without one, the folder loads and the lend's own check is the floor.
- **Record format 9.** A record holding `registration_moves = ["<reg 0-39> <slot 0-2> <pack> <name>"]` is format 9. The line in full is `"<reg 0-39> <slot 0-2> <stamp> <pack> <name>"`: stamp is 8 hex digits, the FNV-1a of the registration's first 0x20 bytes as written to the card, fill included (the hash `RecordReg` uses). A line counts only while that registration still hashes to its stamp. Stock-species registrations have no `registrations` entry, so the stamp is their only proof, and a slot re-registered as another Digimon drops the line. The format is written only when such a line exists, as `moves_equipped` is. Any bad line refuses the record whole.
- **Ruling M4.** The tech count adds learned pack moves loaded this session: the popcount of `LEARNED_EXTRA`. A save without the pack counts only what it holds.
- **The no-pack floor** holds for every new path. A key that cannot be resolved, or a pack that is missing, leaves the slot empty or the line carried. Never a crash.

## Review Focus

1. **The gameplay mod's learning setting with a pack move fight** (`dw.vanilla.gameplay` "guaranteed", limit 1).
   Pack candidates roll against the same limit as stock ones, so a `learn = [1, 1, 1]` move is always learned
   (Task 2 `learn_gameplay`).
2. **An enemy and the partner of one species with different pack moves.** One species row holds both lent numbers in
   two slots. One alias row serves both fighters. Each fighter casts only its own move (Task 1 `enemy_same_species`).
3. **A `teach` item the partner cannot use**, because it already knows the move or is not a learner. Refused with
   the stock head-shake, and the item stays in the bag (Task 3 `teach_refused`).
4. **A registration made with only pack moves**, then Versus played with the pack removed. The registration has the
   fill move (Ruling M9 applied to it), and the match starts and plays with no input wait (Task 6 `vs_missing_pack`).
5. **A savestate taken mid-fight against an enemy with a pack move, loaded with no packs.**
   - The fight ends at rest.
   - `MOVE_FOUGHT` keeps the lent number, so the stock move it stood for is still not learned.
   - The pack move, unknown in this session, is skipped silently (Task 2 `learn_savestate_nopack`).

---

### Task 1: Enemies fight with pack moves

**Files:**
- Modify `content/content_schema.cpp` (`MAP_CHARACTER` gains `moves`), `content/content_registry.cpp` (character move checks), `content/content_maps.cpp` (`serve_bound` writes the record's moves and `CHAR_EQUIP`), `content/content_move_lend.{h,cpp}` (per-fighter lend), `content/content_finisher.cpp` (`lend_fighters` passes every fighter), `tools/gen_content_core.py` (the four blocks).
- Regenerate `content/dw_content_layout.inc` and `mods/preloaded/packages/dw.core/1.0.0/manifest.toml`.
- Test: `tools/test_content_check.py` class `MapCast`; `tools/verify_moves.py` modes `enemy_casts`, `enemy_same_species`.

**Interfaces — Consumes:** Phase A's `content_move_lend`, `content_move_learnable`, `content_moves_kept`, `dw_move_pack`, `MOVE_LEND`, `MOVE_ALIAS`.

**Interfaces — Produces:**
- `MapCharacter::moves` (`std::vector<std::string>` of keys).
- `CHAR_EQUIP` is filled at each pack map serve, with its header holding the map id. The lend reads a fighter's `Record` row only while the current map id equals the header, so a stock map visited after a pack map lends nothing from a stale table. (`serve_bound` runs for pack maps only, and stock maps are never cleared.)
- `struct LendSource { enum Kind : uint8_t { None, Partner, Record, Versus } kind; uint8_t index; }` (`content_move_lend.h`). Each kind reads a different block:

  | Kind | Reads | `index` |
  |---|---|---|
  | `Partner` | `MOVE_EQUIP` | unused |
  | `Record` | `CHAR_EQUIP[index]` | the map record, `entityIds[i] - 2` (`btl.c:276`) |
  | `Versus` | `VS_EQUIP[index]` | card × 40 + registration (Task 6 fills it) |
  | `None` | nothing | unused |

- `void content_move_lend(const int* types, const uint32_t* entities, const LendSource* sources, int count)`. It replaces Phase A's signature. `lend_fighters` builds the sources: BTL enemies are `Record`. STD enemies are `None`: tournament opponents come from the cup pools, not map records. VS gets `None` until Task 6.
- The served record:
  - the moves are written at `record_at[r] + 0x2C` (4 × i16);
  - a stock move is `0x2E + k`, k its index in the species row;
  - a pack move is 0xFF.

  The record format is GAME.md "map digimon records" (`overworld.c:1061-1068`).

**Steps:**
- [ ] **Recon, into GAME.md 7 with tags.** Find how the field AI picks a slot from `movesPrio` (+0x34). Rule on it and write the ruling in the plan's ledger. The goal is that a listed move is castable: it takes the built record's priority for that slot when nonzero, else the record's largest. Write the priorities at `record_at[r] + 0x34`.
- [ ] **Offline tests first,** in `MapCast`:
  - `test_character_moves_load`: two stock moves of Agumon's row plus `x:move/frost_spit`, with `digimon = "stock:digimon/agumon"`. The served record bytes hold `0x2E+k` for the stock moves and 0xFF for the pack move.
  - `test_character_moves_refused`, refused naming the field each time:
    - five entries;
    - a stock move not in the species row;
    - `moves` without `digimon`;
    - an unknown key (stage 4);
    - with `--disc`, Gabumon with frost_spit (not a learner).

  Run: they fail. Implement the schema, the checks and the serve. Build `content_check content_check_test`. The tests pass.
- [ ] **Blocks.** Add the four blocks. Run `gen_content_core.py`, then `--check`. Then `check_mod_collisions.py` and `verify_content.py parity` must pass.
- [ ] **The lend, per fighter.** The Phase A steps run for each fighter with pack moves:
  - each species gets its own `MOVE_ALIAS` row;
  - an enemy's `animPtr` is repointed only when it casts an aliased move;
  - the restore walks every `MOVE_LEND` row, as today.
- [ ] **Game modes first.** Each writes a temp pack at run time, modeled on `verify_maps.py stock_fight`: a map character fought by the partner.
  - `enemy_casts`: the character is Agumon with frost_spit only, `learn = [0, 0, 0]`. In the fight, frost_spit is cast with damage events against the partner. After the fight, every row is at rest, `CHAR_EQUIP` is unchanged, and `content.move.lend_failed` is 0. Then the partner walks to a stock map and fights a stock enemy there: no lend is made (`MOVE_LEND` count 0), and that enemy casts only stock moves.
  - `enemy_same_species`: the partner is Agumon with frost_spit; the enemy is Agumon with a second test move. Both cast. One alias row is used. Each fighter's slots name only its own move.

  Run: they fail. Implement. The modes pass.
- [ ] **Regressions,** which must still pass: every `verify_moves.py` mode from Phase A, `verify_maps.py stock_fight cast serve`, `verify_finishers.py`, and `verify_cups.py`.
- [ ] Commit the listed files: `moves: map characters fight with pack moves; the lend is per fighter`.

### Task 2: Battle learning

**Files:**
- Modify `content/content_move_lend.{h,cpp}`: the BTL restore fills `MOVE_FOUGHT`, and every lend clears it first.
- Modify `dw_moves.cpp`: the `battleMoveLearning` replacement, registered as `dw.content:move_learning`.
- Modify `content/content_registry.cpp`: the `learn` warning is removed.
- Modify `tools/check_mod_collisions.py`: the `ALLOW` entry.
- Test: `tools/verify_moves.py` modes `learn_battle`, `learn_refused`, `learn_gameplay`, `learn_savestate_nopack`; `tools/test_content_check.py` (`test_learn_warns` becomes `test_learn_loads`).

**Interfaces — Consumes:** Task 1's per-fighter lend; Phase A's `dw_content_learn_key`, `content_move_learnable`, `dw_move_pack`, `MOVE_LEND_NAMES`.

**Interfaces — Produces:** `int content_move_fought(uint8_t L)`, the move index lent as L in the last BTL fight, or 0. It is cleared when consumed.

**Not gated on `moves_on()`.** The `MOVE_FOUGHT` fill and the replacement's registration are always active. Phase A gated every hook on `moves_on()`, which is false with no move packs loaded, but a savestate taken mid-fight can carry lends into a session with no packs (`learn_savestate_nopack`). The replacement still declines whenever `MOVE_FOUGHT` is empty, which keeps the no-pack path stock.

**The replacement:**
1. It declines when `MOVE_FOUGHT` holds nothing.
2. Otherwise it walks `usedMoves` in order until 0xFF.
3. **An entry that is a fought L** is a pack candidate when all of these hold:
   - its move is loaded;
   - its move is not learned;
   - its element is the partner's special j, with j chosen as the stock loop at `battle_ui.c:243-248` chooses it, whether that is the first or the last match;
   - the partner is a learner by `content_move_learnable` against the live, pristine row;
   - `learn[j] > randomLimit(limit)`.
4. **Any other entry** is tested exactly as stock does, `battle_ui.c:236-266`: `hasMove`, the special j, in the species row, then `MOVE_LEARN_CHANCES[id][j] > randomLimit(limit)`. It reads the partner's species row where `dw.core` moved it. `check_mod_collisions.py` names any `dw.core` word inside the function, and each one goes in `ALLOW` as a read site.
5. When there are candidates, one winner is picked with `randomLimit(count)`.
   - A stock winner gets `learnMove(id)` and `BTL_appendMoveLearnedText(id)`.
   - A pack winner gets `dw_content_learn_key(key)`. Its learned box comes from a per-call lend: `MOVE_NAMES[L]` points at a `MOVE_LEND_NAMES` row holding the move's name, `BTL_appendMoveLearnedText(L)` is called, and the pointer is restored.
6. Every random draw is a guest `randomLimit` call, made in `usedMoves` order.
7. Finally it clears `MOVE_FOUGHT`.

**Steps:**
- [ ] **Game modes first.** Each uses a temp pack with an enemy character from Task 1, and a test move of the partner's element with `learn = [100, 100, 100]`.
  - `learn_battle`: the partner is Agumon; the enemy casts the move; the partner wins.
    - The move is learned.
    - The end box text holds its name: read it from the box buffer, or compare the screenshot region against the font render, as `verify_finishers.py tech_screen` does.
    - The stock learned bits 0-63 are unchanged.
    - `MOVE_FOUGHT` is empty.
  - `learn_refused`: in each case nothing is learned and the box has no learned line:
    - the partner already knows it;
    - Gabumon, not a learner;
    - `learn = [0, 0, 0]`;
    - an element that is none of the partner's specials;
    - a loss.
  - `learn_gameplay`: `dw.vanilla.gameplay` set to guaranteed, with `learn = [1, 1, 1]`. The move is learned. With the setting at normal and a stock move fight with no pack moves, the replacement declines: counter `content.move.learn_declined` goes up.
  - `learn_savestate_nopack`: a savestate taken mid-fight, relaunched with no packs, the state loaded, the fight won.
    - Rows are at rest.
    - The stock move numbered L is not learned. This only proves something when the stock body would have taught L: the mode reads L from the lend, uses the disc to choose a partner whose species row holds L and whose specials include `MOVE_DATA[L].special`, leaves L unlearned, and sets `dw.vanilla.gameplay` to guaranteed. It asserts all four before the fight. `learn_battle` checks the same.
    - Nothing crashes, and the log has no `ERROR`.

  Run: they fail.
- [ ] **Implement.** Add the `ALLOW` entries with their why. Build. `check_mod_collisions.py`, `test_check_mod_collisions`, and `test_content_check.py -q` pass. The four modes pass.
- [ ] **Regressions:** `verify_moves.py fight_stock exits savestate_nopack`, `verify_content.py fight`, and `verify_gameplay.py`. If no gameplay tool exists, use the tool that covers the learning-chance setting; `git grep -n TECH_SITE tools` finds it.
- [ ] Commit the listed files: `moves: pack moves are learned in battle`.

### Task 3: The teach helper and the `teach` item effect

**Files:**
- Modify `dw_moves.cpp` and `dw_moves.h` (`dw_move_teach`).
- Modify `content/content_effects.{h,cpp}`: `Teach`, vocabulary 2, the `move` field.
- Modify `content/content_items.cpp`: the use case, and the refusal in `content_items_refuse`.
- Modify `content/content_registry.cpp`: `effect_refs` resolves `move`; `check_item` requires `use = "field"`.
- Modify `content/content_schema.cpp`, `docs/CONTENT.md` (the effect table, vocabulary 2), and `packs/dw.test` (a `teach` item: a Frost Spit disk).
- Test: `tools/test_content_check.py` class `Items`; `tools/verify_item_effects.py` modes `teach`, `teach_refused`.

**Interfaces — Produces** (`dw_moves.h`):
- `enum DwTeach { DW_TEACH_TAUGHT, DW_TEACH_KNOWN, DW_TEACH_NOT_LEARNER, DW_TEACH_UNKNOWN }`;
- `int dw_move_teach(const char* key)`. It teaches the partner when it is a learner (the live row) and lacks the move. Otherwise it changes nothing.

**Steps:**
- [ ] **Offline tests first,** in `Items`:
  - `test_teach_effect_loads`;
  - `test_teach_refused`: a missing `move`; a key that is not a move; `use = "battle"`; an unknown key (stage 4);
  - `test_effect_unknown_type` expects "effect vocabulary version 2".

  Run: they fail.
- [ ] **Game modes first:**
  - `teach`: the dw.test disk is given and used from the field menu on Agumon. The move is learned, and the item is consumed.
  - `teach_refused`: used again (already known), then on Gabumon (not a learner). Each time there is the stock head-shake, the item stays in the bag, and nothing is learned.

  Run: they fail.
- [ ] **Implement.** The refusal goes through `content_items_refuse` (`gpr[2] = 1`, item kept), as `evolve_refusal` does. Build. Offline tests and both modes pass. `verify_item_effects.py` (every mode) still passes.
- [ ] Commit the listed files: `items: the teach effect (effect vocabulary 2)`.

### Task 4: Map script `teach` and `if knows`

**Files:**
- Modify `content/content_mapscript.{h,cpp}`: `CallKind::Teach` and `CallKind::Knows`; the `teach` statement; `knows` in the `if` branch, with `not`.
- Modify `content/content_flags.cpp`: run them. `Teach` calls `dw_move_teach`. `Knows` answers learned for that key, and 0 when the key is not loaded.
- Modify `content/content_registry.cpp`: the script's keys feed stage 4.
- Modify `docs/CONTENT.md`: the statement table.
- Test: `tools/test_content_check.py` class `MapScript`; `tools/verify_maps.py` mode `teach_script`.

**Interfaces — Consumes:** Task 3's `dw_move_teach`.

**Steps:**
- [ ] **Offline tests first:**
  - `test_teach_compiles`: `teach x:move/frost_spit`, `if knows …`, and `if not knows …` each compile to one call id in the band.
  - `test_teach_unknown_key`: the folder is refused with `script.txt: unknown key`.
  - `test_knows_needs_key`: a bare `if knows` fails, naming the line.

  Run: they fail.
- [ ] **Game mode first.** `teach_script` uses a temp pack map whose character's talk script is: `if not knows K`, `say "taught"`, `teach K`, `endif`. Talk twice.
  - The first talk shows the text and teaches.
  - The second talk shows nothing.
  - With Gabumon as partner, talking teaches nothing and `if knows` stays false.

  Run: it fails.
- [ ] **Implement.** Build. Tests and the mode pass. `verify_maps.py flags ops service` still pass.
- [ ] Commit the listed files: `maps: script teach and if knows`.

### Task 5: The tech count credits pack moves (Ruling M4)

**Files:**
- Modify `dw_evolution.c` (`dw_evo_model`'s `techs`, :235-238).
- Modify `dw_moves.cpp`: `int dw_moves_extra_count(void)`, the popcount of `LEARNED_EXTRA`. Also an override of `getNumMasteredMoves` (0x800E3510) that declines when the count is 0 and otherwise returns stock + extra. Remove the comment at :51-53 that says the count is left alone.
- Modify `docs/INTERNALS.md:2546`.
- Test: `tools/verify_moves.py` mode `tech_count`.

**Steps:**
- [ ] **Mode first.** `tech_count`: teach two pack moves. The Evolution Guide's JSON (`dw_evoguide.c:713`) reports `techs` as the stock count + 2. With no packs, it reports the stock count. Run: it fails.
- [ ] **Implement.** Build. The mode passes. `verify_evolution.py` (or the evolution chooser tool `git grep -n getRookieEvolutionTarget tools` finds) still passes.
- [ ] Commit the listed files: `evolution: learned pack moves count as techs`.

### Task 6: Registrations keep pack moves into Versus (Ruling M7)

**Files:**
- Modify `dw_moves.cpp` or `content/content_saves.cpp`: a call-original wrap of `registerBattleData` (0x801135F4). After the original runs, the wrap does two things:
  - it sets `REG_EQUIP[BATTLE_REGISTRATION_SLOT]` from the live `MOVE_EQUIP` entries;
  - when all three registration bytes +0x1D are then 0xFF, it applies M9's fill to the registration: the lowest pack-move slot gets the partner's first learned regular stock move.
- Modify `content/content_record.{h,cpp}`: `RecordEntry::registration_moves`, format 9, and the writer's format ladder.
- Modify `content/content_saves.cpp`:
  - at a save, write the lines from `REG_EQUIP`;
  - carry each line whose registration still hashes to its stamp, including keys this session cannot resolve;
  - at a load, fill `REG_EQUIP`;
  - in `content_versus(buf)`, fill `VS_EQUIP[card]` for that card. The mechanism that puts a pack move back over the M9 fill byte works per line:
    - when the line's key resolves and its stamp matches, write 0xFF into that slot of the buffer (at rest, as the partner's slot is), and the VS lend fills it;
    - when the key does not resolve, leave the fill byte, so the fighter fights with the stock move.
- Modify `content/content_finisher.cpp`: `lend_fighters` gives VS fighters `LendSource{Versus, card * 40 + reg}` (Task 1's `LendSource`).
- Modify `docs/GAME.md` 15.6: how a VS fighter maps to its card and registration index.
- Test: `tools/test_content_check.py` class `Record`; `tools/verify_versus.py` modes `reg_moves`, `vs_moves`, `vs_missing_pack`.

`awardMachinedramonData` writes fixed stock moves and needs no hook.

**Steps:**
- [ ] **Recon, into GAME.md 15.6 with tags.** Find which variables name the registration each VS fighter fights with, and which card is player 1 and which player 2. If no guest variable links them, stop and report.
- [ ] **Offline tests first:**
  - `Record.test_registration_moves_round_trip`: format 9 with the line, format 8 without it.
  - The refusals: reg 40, slot 3, a duplicate (reg, slot), a non-move key.
  - "A newer format" goes up by one.
  - `test_worst_full_card_round_trips` passes with 40 × 3 lines.

  Run: they fail.
- [ ] **Game modes first** (`verify_versus.py`):
  - `reg_moves`: frost_spit is equipped in slot 1 and registered through the Save Machine (the `card` path). The registration's +0x1E is 0xFF, the record holds `registration_moves = ["<reg> 1 <stamp> dw.test frost_spit"]`, and a re-save carries it. Then Gabumon is registered in the same slot with no pack moves: the re-save drops the line. Run the mode once more with the Expanded Roster on and a roster species registered: the stand-in translation of the move bytes keeps the fill, and the line's stamp matches the bytes as written.
  - `vs_moves`: that card as player 1. In the match, P1's fighter casts frost_spit with damage events, and rows are at rest after the match.
  - `vs_missing_pack`: a pack-only registration, then Versus with no packs. The fill move is in its slot and the match starts with no input wait. The pack back: frost_spit fights again.

  Run: they fail.
- [ ] **Implement.** Build. Tests and modes pass. `verify_versus.py card match resave`, `verify_content.py versus save_load`, `test_dw15_saves.py` and `verify_moves.py save_equipped pack_only` still pass.
- [ ] Commit the listed files: `moves: registrations keep pack moves into Versus`.

### Task 7: Docs and the full sweep

**Files (explicit paths only):**
- `docs/CONTENT.md`:
  - the Moves section becomes `## Moves — built in Part 9 Phase B`: the three ways to learn, `learn` live, the character `moves`, registrations;
  - the item effect table;
  - the script statement table;
  - the map character table;
  - the Saves section (format 9).
- `docs/INTERNALS.md`: a `#### Part 9 Phase B: players learn` entry (the per-fighter lend, `MOVE_FOUGHT`, the learning replacement and its `ALLOW`, the blocks and the bytes left in `LOW`, `REG_EQUIP`/`VS_EQUIP`); "The move pages" updated for Ruling M4; the file and tool tables.
- `docs/GAME.md`: 7.13 (battle learning, the limit word at 0x800ED528) and anything newly read, with tags.
- `CHANGELOG.md`: the `## Unreleased` entry.
- The spec: write back each ruling this phase made (the replacement over a wrap, the priorities rule, the registration fill).

**Steps:**
- [ ] `test_content_check.py -q` → OK. `git grep -n "comes with Part 9 Phase B"` prints nothing outside `docs/superpowers` and released CHANGELOG entries.
- [ ] **Sweep:** every `verify_moves.py` mode (Phase A's and this plan's), plus `verify_item_effects.py`, `verify_maps.py` (default), `verify_versus.py`, `verify_finishers.py`, `verify_content.py` (default), `verify_items.py` (default) and `verify_cups.py`. Results go in the commit message. The `state.toml` md5 holds.
- [ ] Commit the listed files: `docs: Part 9 Phase B: players learn moves`.
