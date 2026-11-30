# Part 3: the 1.5 converter and signature finishers — design

Status: approved 2026-11-26 under the owner's standing delegation ("make the best decision on my behalf ... be
autonomous"). Parent design: `2026-11-22-moddable-digimon-design.md` §3, §7, "Order of work" item 3. This document
amends that design where measurement contradicted it (marked **Amends**).

## Intent

Players get all of Digimon World 1.5's new Digimon in the stock game, as one ordinary content pack that sits beside
every other mod: they hatch, evolve, fight with their own models and signature finishers, and speak with their own
voices. Modders get the same abilities for their own Digimon, because every new capability is a `digimon.toml` field
the converter merely fills in. Nothing from either game enters the repository or a download: the pack is built on the
player's machine from their own disc and the 1.5 patch the app already ships.

## Goals

- All 42 converted 1.5 Digimon load, become partners (by evolution, or by slot verbs in tests), evolve in and out,
  fight, save and load — in the stock game, with or without the Expanded Roster and other packs.
- Their own 3D models draw and their moves land (skeleton and effect-type data, new fields).
- The 12 signature finishers play with their own effect, name, numbers and (Growlmon) second hit.
- The 24 Digimon with their own voices use them, in the field and in battle.
- Pack Fresh Digimon evolve (1.5's four new lines start at a pack Fresh).
- Conversion is automatic and seamless: turn on "1.5 Digimon" in the launcher; at Play the pack is built if missing or
  stale, before the game fingerprints its mods, so savestates and netplay are right from the first session.
- Deterministic: the same inputs give byte-identical output on every machine, every run.

## Non-goals

- Eggs and starters working in game (Part 4). The converter writes `starter` now (Design C); `egg`, `stats`,
  `lifespan` and starting moves come with Part 4.
- The Renamon guide and Biyomon's transport (Part 5). Renamon 240 is converted as an ordinary Digimon folder only.
- Save conversion and retiring 1.5 (Part 6). The whole-game 1.5 edition (`dw.1_5`) keeps working unchanged; while it is
  on, the converted pack and every Part 3 hook decline, as all of `dw.core` does.
- Stock rows 11, 87, 135 (1.5's finisher 108→65 swap) are not touched.
- Glimhigh (300) and Angewomon 217–219 are not converted (unreachable or unrunnable on 1.5).
- New pack moves on the Tech screen's page 2 (a later part). The per-fight finisher lend below is for finishers only.

## Anti-goals (a failure even if it technically works)

- Any game byte, extracted table, skeleton, finisher name, or 1.5-derived golden file committed or packaged.
- A converted pack that changes a stock Digimon's behaviour, a stock save, or anything with the toggle off.
- A cap on how many pack finishers or voiced pack Digimon can exist.
- Output that differs between runs or machines (it would break savestates and netplay).
- A test run that makes sound (owner rule: every game run is silent).
- A guarded patch inside a replaced function (THE INVARIANT), or a second owner for a hooked function.

## Constraints (measured unless marked; evidence in the git-ignored recon `findings.md` and `preflight.md`)

- 1.5 data must be read through 1.5's own file table (0x801F1000), never the ISO directory, which still names stale
  stock ALLTIM/VBALL/VLALL.
- Stock disc + the runtime's disc-delta cache reconstructs a disc whose SHA-256 equals the 1.5 target, so it holds
  everything the converter reads. The cache exists only after 1.5 was enabled once; building it needs `apply_bps`,
  which is internal to psxrecomp.
- The media preparer (format 9) runs before the packs folder is fingerprinted; dw.content activation runs after, so a
  pack written there is seen by the registry but not by that session's savestate/netplay fingerprint.
- Only move id 110 is unused on stock; 112 is H-Kabuterimon's High Electro Shocker (special case in
  `entityGetTechFromAnim`) and 108 the Numemon family's. **Amends** parent §3 ("110 and 112 are free").
- `MOVE_DATA` is read inline at 133 sites (84 on the finisher path); rows 113–120 are baby moves, so the finisher test
  (`< 0x71`, ~32 sites) cannot be widened by patch.
- `gen_content_core.check_hooked` rejects any dw.core patch inside an overridden main-exe function, wraps included;
  `loadBattleData` and `VS__combatSetup` therefore cannot be hooked. `getOriginalType`, `loadVLALL`,
  `addFileReadRequestPath` and the Fresh chooser already belong to dw.content (extend, don't add owners).
  `addFileReadRequest`, `addFileReadRequestSection`, `getEFEDATEntry`, `*_loadNextEFEFile`, `*_initializeEFEEngine`,
  `*_removeCombatObjects`, `initializeHeap` carry no patches.
- Enemy models share the 197,520 B map heap (≈ one new species per enemy screen); every own model fits the 0x18800
  partner buffer; bones ≤ 30.
- psxrecomp changes only if generic, in their own commit, with a framework test, recorded in INTERNALS §8.

## Approaches considered

**Where the converter runs.**
1. *C++ converter run by the media preparer, with two small generic psxrecomp upgrades* (chosen): a preparer may fill
   a `contents`-identity directory resource of its own feature before resolve (`mods/generated/dw15/`), and may ask the runtime for a
   package's BPS-patched sectors. Right fingerprint in the first session; no 1.5 enable needed; generic for any title.
2. *Convert in dw.content activation:* no psxrecomp change, but the first session's savestates and netplay identity
   are wrong, or a forced restart. Rejected: not seamless, and wrong data in saves.
3. *A Python tool:* players have no Python. Rejected. *Shipping a converted pack:* game data. Rejected.

**Finisher numbers and effect.**
1. *Lend one unused finisher-range id (0x3A–0x70) per pack fighter, per fight* (chosen): at `*_initializeEFEEngine`
   write the pack's 16-byte numbers and name into row L, point the fighter's finisher at L, serve its effect for
   0x100+L; restore at `*_removeCombatObjects` (VS: `VS__deinitializeStatusEffects`) and from a boot snapshot at
   `initializeHeap`. Zero patches, every one of the 133 readers sees the right numbers, ≥ 50 ids free per fight, so no
   cap. Lend record lives in the arena (savestates, rewind); L chosen deterministically (netplay).
2. *Relocate `MOVE_DATA` into the arena with extra rows:* blocked by the baby-move rows and the `< 0x71` test.
3. *Resolve per entity in `entityGetTechFromAnim`:* six readers bypass it.

**Fields for file models.** `[model]` gains `skeleton` and `effect_type` (below), instead of a sidecar binary, so a
modder can read and write them in the TOML.

## Design

### A. New `digimon.toml` fields (all optional; documented in CONTENT.md with one complete example)

- `skeleton = [[object, parent], ...]` — one pair per bone, the stock `{s8 object, s8 parent}` format. Checks: 1–34
  bones (partner bone slots), `parent < index` (root −1), `object` < the model's TMD object count. Required for a
  file-valued `model` to draw; a `stock:model/...` model keeps lending its skeleton.
- `effect_type = "stock:digimon/<name>"` — the Digimon whose effect bone tables its moves use (stock
  `ORIGINAL_TYPES`). Without it a file model's moves animate but never hit, as today; `content_check` warns.
- `[finisher]` table (Phase B): `effect` (file, ≤ 20,480 B EFE), `name` (≤ 16 bytes, the game font's glyphs),
  `numbers = "stock:move/<name>"` or an inline table of the 16-byte `MOVE_DATA` fields, `two_hit = true|false`. The
  existing `finisher = "stock:move/..."` stays valid (stock finisher, stock effect).
- `voice` gains `[voice] battle = <file>` (one VBALL section) and `field = <file>` (one VLALL chunk) (Phase C);
  `voice = "stock:voice/<name>"` stays valid.
- `sleep_anim` (u8 animation index for sleep; 1.5's Hawkmon-quirk species 182/209 use 20). Builder may instead edit
  the converted model's sleep entry if that proves equivalent.

### B. Engine changes (port C, all declining under 1.5)

- **File models draw and hit:** write the skeleton into `CONTENT_OFF_SLOT_BONES` / `DIGIMON_DATA+20` and the bone
  count; answer `getOriginalType` for the slot with `effect_type`'s stock type (extend dw.content's existing override).
- **Pack Fresh evolution:** extend dw.content's Fresh override: a pack Fresh's target is its first `into` (1.5's
  `0x801F9940` rule); `dw_evolution.c` Fresh path reads registry edges.
- **Signature finishers (Phase B):** the per-fight lend above; serve pack effect bytes at `getEFEDATEntry` /
  `addFileReadRequest` (override that copies the bytes and calls the guest callback via `psx_mod_call_guest`); the
  Tech-screen name via `dw_moves.cpp`; Growlmon's second hit as a wrap of `BTL/STD_calculateDamage` with an ALLOW
  entry (a wrap that calls the original), or deferred with a ruling if the wrap cannot pass. Pack finishers work in
  versus too (1.5's do not) where the VS hooks allow it.
- **Voices (Phase C):** serve a pack's VBALL section on `readFileSectors` (already hooked) at a per-slot sentinel id
  and its VLALL chunk via `loadVLALL` (dw.content's) and a new hook on `addFileReadRequestSection` for the async bank
  reads; sentinel ids can never collide with real indices.

### C. The converter (C++, `content/dw15_convert.cpp`; testable offline through `content_check convert-dw15`)

- **Inputs:** the verified stock disc and the 1.5 sectors (from the runtime: generic export of a package's patched
  sectors, building or reading the delta cache). Checks both SHA-256s (`dw.1_5` manifest) before reading anything.
- **Reads:** 1.5's exe (from its file table), DIGIMON_DATA (0x801F4300), skeleton/name pointer tables, ORIGINAL_TYPES,
  ALLTIM copy, VBALL/VLALL banks, EFEDAT, the effect remap, MODTBL (EVO_REQ/GAINS/PATHS), RAISE, ITEM_TAKE, training
  anims — addresses and index rules from the recon (committable: addresses, sizes, rules, hashes only).
- **Where the pack lives, and the toggle off:** not in `mods/packs/`, but in `mods/generated/dw15/`, a `directory`
  resource (`identity = "contents"`) of the toggle's own feature. A feature's resources are resolved, hashed and
  mounted only while the feature is on, so with the toggle off the folder is neither loaded nor fingerprinted, and
  nothing is deleted. dw.content scans the packs folder plus every enabled generated pack folder. The folder is
  generated output: the converter records each file's hash and rebuilds when inputs, `converter_version` or any file
  differ (CONTENT.md says: copy it into `mods/packs/` under another id to edit it). A player pack with id `dw15` is
  refused by the registry's existing duplicate-id rule, which names both folders.
- **Writes:** `mods/generated/dw15/pack.toml` and one folder per Digimon: `digimon.toml`, `model.mmd` (own models only),
  `texture.tim`, and later `finisher.efe`, `battle.vab`, `field.vab`. Stock-model species (180, 181, 183) say
  `model = "stock:model/..."`; stock-voice species say `voice = "stock:voice/..."`.
- **Keys (permanent; saves record them):** pack id `dw15`; Digimon key = the 1.5 display name lower-cased with
  non-alphanumerics removed. Keys are pack-scoped, so the clash rule looks only at the 42 converted species: if two
  share a name, the lower id keeps it and the other gets `_<1.5 id>` (Renamon 197 → `renamon`, the guide 240 →
  `renamon_240`; SnowAgumon 198 → `snowagumon`, distinct from `stock:digimon/snowagumon`). Names (and `name`) are read
  from 1.5's `DIGIMON_DATA` row (`DigimonPara.name`) at convert time; no 1.5 name table is committed.
- **Effect types:** every converted species' borrowed `ORIGINAL_TYPES` value is a stock type (1–57, measured), so
  `effect_type` is always a `stock:digimon/<name>` key, mapped through the committed stock name table.
- **Eggs, starters, stats:** `starter = true` comes from 1.5's starting-move table (0x801F9F60, measured: 114, 207,
  197, 184). `egg`, `stats`, `lifespan` are left to Part 4, which locates 1.5's egg data and bumps
  `converter_version`, so the pack is rebuilt automatically.
- **Edges:** written from the 1.5 folder's side only (`into = ["stock:digimon/metalgreymon", ...]`); no stock row is
  overridden.
- **Per-species rules:** Veemon's `[gains]` come from row 3 (1.5's EVL uses row 3 for 66–179); species whose finisher
  is a stock row with a new effect keep that stock row's numbers; until Phase B lands, a signature-finisher species
  gets its effect-type lender's stock finisher.
- **Calls I made from the builder check (2026-11-26):** the generated-folder location and toggle-off behaviour; the
  pack-scoped clash rule; Phase A's silent own-voice species; eggs/stats deferred to Part 4.
- **Determinism:** sorted output order, LF line endings, binary writes, no timestamps, a `converter_version` and both
  input hashes recorded in `pack.toml`; re-running with the same inputs rewrites nothing.
- **When it runs:** a launcher toggle "1.5 Digimon (built from your disc)" (its own package `dw.dw15digimon`, so the toggle-off fingerprint is unchanged) whose preparer runs
  at Play: convert only when the pack is missing or stale (input hashes or converter version differ). A command-line
  mode writes to any folder for tests.

### D. Repository safety (first task)

- `.gitignore` gains `/mods/packs/`, `/mods/cache/`, `*.mmd`, `*.efe`, `*.vhb`, `*.vab`, `*.tim` (with exceptions
  for any tracked synthetic fixtures), and a tool check fails if a disc-derived asset is tracked.
- Tests generate fixtures at run time from the developer's own images (as `DW15_BIN` is used today) or synthetic data;
  goldens are hashes, never content. Converter test output goes to a per-run folder, never `build-debug/mods/packs`.

## Phases (each planned, built and verified on its own)

1. **Phase A — file models, Fresh evolution, the converter.** Thin slice first: one own-model 1.5 Digimon in a scratch
   pack with `skeleton`/`effect_type` draws and lands a regular move in game. Then the two generic psxrecomp upgrades,
   the converter, the toggle, Fresh evolution, the repository guard. Done when all 42 load and fight with interim
   finishers; the 18 species that share a stock voice pair get `voice = "stock:voice/..."`, and the 24 with their own
   voices get no `voice` field (silent, as CONTENT.md defines) until Phase C bumps `converter_version`.
2. **Phase B — signature finishers.** The lend, effect serving, names, the second hit, versus.
3. **Phase C — own voices.** Both banks, both hooks.

Verification for every phase: offline tests (`content_check`, converter determinism: two runs, identical hashes), the
collision checker (full output read), and silent game runs. Smoke all 42 in one boot through the slot verbs, not one
boot per Digimon. Voices are verified by state (the pack's bytes in the loaded bank, key-on events), never by ear; the
owner may listen on their own launcher.

## Phase B amendments (2026-11-27, measured offline; evidence in the git-ignored recon `preflight-b.md`)

- **`[finisher]` table, final shape.** `effect` (file, at most 20,480 B), `name` (1-16 bytes, the game font's glyphs),
  `numbers` (a `stock:move/<name>` key or an inline table `distance, power, mp, iframes, range, special, status,
  accuracy, status_chance, flags, multiplier` = the 16-byte `Move` row, `include/dw/move.h`, with `multiplier` its last
  byte), `two_hit` (bool), and `stand_in` (a stock finisher key). `stand_in` is the id the Digimon's row holds outside
  fights (evolution, the classifiers that test 0x3A-0x70); omitted, it is `numbers` when that is a stock key, else the
  `effect_type` Digimon's stock finisher; if neither exists, `content_check` refuses the table. `finisher` stays valid
  as a plain `stock:move/` key.
- **Amends "the second hit":** 1.5's Growlmon change is a damage multiplier on the same hit (x2 for its finisher), not a
  second hit. The same 1.5 helper also multiplies by a row's last byte: row 112, Gatomon's, is x3. `two_hit = true`
  means x2; otherwise the numbers' `multiplier` (0 or 1 = x1) applies. Only a lent finisher is ever multiplied, so no
  stock damage changes (no stock row has a non-zero last byte).
- **Amends B, effect serving:** pack effect bytes are written at `BTL/STD/VS_handleEFEFileLoaded` (a pre-hook that
  declines), not at `getEFEDATEntry` / `addFileReadRequest`: a synchronous read override stalls the EFE loader. The
  stock CD read of slot L still happens, so load timing is unchanged. The header's effect id (+0x30) becomes `0x100+L`;
  nothing else in the bytes changes.
- **L and the pristine rows (was left to the builder):** at every `*_initializeEFEEngine` the lend first restores, then
  picks, per distinct pack type with a `[finisher]` among the fighters (fighter order), the lowest free id in
  `0x3A-0x6F` that no fighter's move list holds. Restore rewrites every row `0x3A-0x70` of `MOVE_DATA` and
  `MOVE_NAMES` that differs from the verified disc exe's, plus each pack row's `stand_in`; it also runs at
  `*_removeCombatObjects` / `VS__deinitializeStatusEffects`. A savestate loaded mid-fight therefore heals at the next
  fight at the latest. The lend record lives in the arena (`FINISHER_LEND`, 256 B).
- **Tech screen:** a scoped lend around `drawDigimonMovesText` and `renderDigimonMovesView` shows a pack finisher's
  name, power, range and status there too.
- **`sleep_anim` (was left to the builder): a field.** `sleep_anim = <animation index>` replaces animation 11 in
  `partnerTickSleep`'s going-to-sleep step only, as 1.5's stub does; the other four index-11 moments stay stock. A
  partial override of `partnerTickSleep` (0 patches, no owner) handles that one step for a pack Digimon with the field
  and declines otherwise. The converter writes 20 for the two 1.5 species in its quirk table.

## Phase C amendments (2026-11-30, measured offline on both images; the decomp's sound and file-queue code)

- **1.5 keeps the game's strides.** Its `loadDigimonSounds` reads 7 sectors of VBALL at chunk * 7, its `loadVLALL`
  15 of VLALL at chunk * 15 [M: the words at 0x800C6580 and 0x800E9154]. For types outside 1-65 the field chunk comes
  from two 1.5 stubs (0x801F94C0 for `loadPartnerSounds`, 0x801F9540 for `loadVLALL`): type 114 gets 16, a type of
  180 or more the byte at `0x801F924C + type` (0 gives 15, else its low 7 bits), any other 15 [M, disassembled]. That
  is the rule the converter already applies.
- **The 42 chunks fit the game's limits** [M]: every header (`vbOffset - vhOffset`) is 3,104 B, under the 0x1000-byte
  RAM header buffers; battle bodies are at most 9,920 B, under the 0x2800 B SPU window of each battle bank (vab 4-7),
  and end by 13,036 B, inside 7 sectors; field bodies are at most 27,408 B, under vab 3's 0x7800 B window, and end by
  30,524 B, inside 15 sectors.
- **Amends B, voices: served where the game consumes the buffer, not where it queues the read.** Both banks are read
  into `GENERAL_BUFFER`, and `loadVLALL` queues the battle read before the field read, so bytes written at queue time
  would be overwritten before `uploadSoundBuffer(3)` uses them. A bound slot with a battle file gets
  `VBALL_SOUND[v] = v` (a sentinel: stock chunks are 0-70); the arena's `VOICE_PENDING` (one byte per vab) says which
  slot a bank is waiting for, and is rewritten on every voice request, stock ones included (cleared), so it never
  leaks:
  - sync (`loadPartnerSounds`, `loadDigimonSounds`, Versus): the existing `readFileSectors` override serves VBALL at a
    sentinel offset, and VLALL's chunk 15 when `VOICE_PENDING[3]` names a slot (set by `voice_field`);
  - async battle bank (`readVBALLSection`: battle, cup, evolution): a declining override on
    `addFileReadRequestSection` (0x800E3AF4) rewrites a sentinel offset to chunk 0, so the stock CD read of a real
    chunk runs (stock timing) and an out-of-file offset never reaches the disc, and sets `VOICE_PENDING[vab]`; a
    declining override on `loadSoundFinishCallback` (0x800E8C04, entered from the file queue) writes the pack's bytes
    over the buffer before the stock callback parses it;
  - async field bank (`loadVLALL`: evolution, rebirth): `voice_evolve` sets `VOICE_PENDING[3]`; a declining override
    on `uploadSoundBuffer` (0x800E8E4C) writes the bytes before the upload.
  A file that cannot be served at that moment leaves what a slot with no voice gets (battle chunk 0, field chunk 15),
  with an ERROR line and `content.serve.failed`.
- **The field, final shape.** `[voice]` with `battle = <file>` (one VBALL chunk) and `field = <file>` (one VLALL
  chunk), each optional (a missing bank is silent, as with no voice). A chunk is the game's own: u32 vhOffset, u32
  vbOffset, a `pBAV` VAB header with at least one program (`playSound` plays program 0), then the body. Limits: header
  at most 0x1000 B, body inside the file and within the bank's SPU window (battle 0x2800 B, field 0x7800 B), file at
  most 7 sectors (battle) or 15 (field). `voice = "stock:voice/<name>"` stays; a bare `voice = "<file>"` is still
  accepted and not applied, now with a message naming `[voice]`.
- **The converter (`converter_version` 3):** each of the 24 species whose (VBALL, VLALL) pair is no stock Digimon's
  gets `voice_battle.vhb` (its whole 7-sector chunk) and `voice_field.vhb` (its whole 15-sector chunk), each checked
  by the loader's validator; a count other than 24 is an error.

## Left to the builder

- The exact shape of the two generic psxrecomp upgrades (preparer filling its feature's contents-identity
  directory resource; exporting a package's patched sectors), within the §8 rules.
- Whether `sleep_anim` is a field or a converted-model edit.
- How L is chosen (deterministic) and where the boot snapshot of rows 0x3A–0x70 lives.
- Whether Growlmon's second hit ships in Phase B or is deferred by ruling.
- Interim behaviour details, error text, and `content_check` warnings.
- Folding in Part 2's parked items that touch Part 3's files: `content_saves.cpp:281` warning text,
  `content_record.cpp:248` unbounded `.bak` read, the `verify_content` fight tool race.
