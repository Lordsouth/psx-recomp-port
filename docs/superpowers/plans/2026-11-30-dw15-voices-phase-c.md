# DW 1.5 Own Voices (Part 3 Phase C) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pack Digimon can carry its own battle and field voice (`[voice] battle/field`), and the 24 converted 1.5
Digimon with voices of their own use them in the field, in evolutions, in battle, in cups and in Versus.

**Architecture:** The bytes are written where the game consumes `GENERAL_BUFFER`, never where it queues a read: the
existing `readFileSectors` override for the sync loaders, `loadSoundFinishCallback` for the async battle bank,
`uploadSoundBuffer` for the async field bank. A bound slot's `VBALL_SOUND` row holds a sentinel (its own value), an
arena byte per sound bank says which slot the bank waits for, and a declining override on `addFileReadRequestSection`
keeps every sentinel off the disc.

**Tech Stack:** C++17 (port `content/`), the psxrecomp mod API (`func_override.h`, `mod_plugins.h`), Python 3.12
tools, the dw_decomp sources for addresses.

**Spec:** `docs/superpowers/specs/2026-11-26-dw15-converter-design.md`, "Phase C amendments" (and B "Voices").

## Global Constraints

- Every hook is a guarded, declining override with no core patch inside it; THE INVARIANT holds
  (`py -3.12 tools/check_mod_collisions.py --all`, full output read; 0x800E8FF8/FFC are readVBALLSection's, not hooked).
- Addresses (US, `dw_decomp/config/us/symbols.txt`): `addFileReadRequestSection` 0x800E3AF4, `loadSoundFinishCallback`
  0x800E8C04, `uploadSoundBuffer` 0x800E8E4C, `SOUND_BUFFERS` 0x8012BB74 (10 x {u8* buffer +0, i16 vabId +4,
  i8 isLoading +6}), `loadPartnerSounds` 0x800C64E0, `loadVLALL` 0x800E9154, `readFileSectors` 0x800A361C.
- Strides: battle chunk 7 sectors at chunk * 7 of `VBALL.VHB` (stock chunks 0-70); field chunk 15 sectors at
  chunk * 15 of `VLALL.VHB`; a slot's field chunk is 15.
- Limits (validator, loader, `content_check`, converter): u32 vhOffset, u32 vbOffset; `pBAV` at vhOffset;
  vbOffset - vhOffset in 1..0x1000; programs (u16 at vh+0x12) >= 1; body = sum of the VAG size table
  (u16 << 3 each, vs + 1 entries at vh + 32 + 128*16 + ps*16*32) inside the file and at most 0x2800 (battle) or
  0x7800 (field); file at most 14,336 B (battle) or 30,720 B (field).
- A slot with no voice for a bank gets battle chunk 0 / field chunk 15 (today's behaviour); a failed serve leaves
  exactly that, with an ERROR line and `content.serve.failed`.
- No game data in the repo; tests generate their VABs. Converter output deterministic. `DW15_CONVERTER_VERSION` 3.
- Under the 1.5 edition everything declines (as every content hook does).
- Game runs silent (`Game.launch`); `--build`/`--seed` absolute; seed `C:\Users\boura\hdb-world`.
- Docs: GAME.md facts with proof tags; INTERNALS 3.6 "Models, textures and voices" and the converter notes; CONTENT.md
  `voice` row and the 1.5 pack's "Not reproduced yet".

## Review Focus

- A stock Digimon's voice after a slot's: `VOICE_PENDING` cleared on every stock request, so Agumon after a 1.5
  partner (or a stock enemy after a 1.5 enemy in the next fight) gets stock bytes. Pinned in Task 5 (`control`).
- Two pack enemies in one fight (vabs 5 and 6 queued back to back into one buffer): each gets its own bytes. Task 5
  (`battle`, two converted enemies when the screen allows, else one plus a stock enemy after it).
- A savestate between the queued read and its callback: the pending byte is guest RAM, so the load still serves.
  Task 3 keeps all state in the arena (reviewed by reading; not run).
- A pack whose voice file vanished or grew mid-session: files are read once per session (`read_pack_file`), so the
  session keeps its bytes; a file that fails its check at serve time falls back. Task 3.
- A bare `voice = "x.vhb"` from an older pack still loads (warned, not applied). Task 2 test.

---

### Task 1: The voice hooks exist and fire (thin slice)

**Files:**
- Create: `content/content_voice.h`, `content/content_voice.cpp`
- Modify: `tools/gen_content_core.py` (arena row `("VOICE_PENDING", 16, 1)` after `FINISHER_LEND`), regenerate
  `content/dw_content_layout.inc` and the core manifest with the generator (never by hand), `CMakeLists.txt` (source),
  `dw_content.cpp` (call the register function next to `content_assets_map_loaded`'s registration)

**Interfaces:**
- Produces: `void content_voice_register();` registering `dw.content:voice_queue` (0x800E3AF4),
  `dw.content:voice_loaded` (0x800E8C04), `dw.content:voice_upload` (0x800E8E4C), each guarded by its first four
  words read from the stock exe and declining; `CONTENT_OFF_VOICE_PENDING`.

- [ ] **Step 1:** add the arena row, regenerate, build (`cmake --build build-debug`).
- [ ] **Step 2:** the three overrides only count (`content.hook.voice_queue`, `voice_loaded`, `voice_upload`) and
  return 0.
- [ ] **Step 3:** a stock evolution and a stock fight on hdb-world: `verify_content.py model_partner` (its Gabumon
  control evolves) and `model_enemy` (fights a stock enemy) pass, and each run's counter dump shows all three counters
  > 0 (evolution: queue, loaded, upload; fight: queue, loaded). If `voice_loaded` stays 0 (queue-pointer entry not
  seen), stop: the design needs a different consumption point.
- [ ] **Step 4:** `check_mod_collisions.py --all` clean; commit.

### Task 2: The `[voice]` field and its check

**Files:**
- Modify: `content/content_schema.cpp` (`VOICE[]` = `A("battle", false, "voice", ".vhb", ...)`,
  `A("field", false, "voice", ".vhb", ...)`; `voice` becomes an Asset that is a stock key, a bare file, or that table,
  as `finisher` is a Ref or a table), `content/content_registry.cpp` (`check_asset` for `voice.battle`/`voice.field`),
  `content/content_voice.{h,cpp}` (validator), `content/content_assets.cpp` (the bare-file report text)
- Test: `tools/test_content_check.py`
- Docs: `docs/CONTENT.md` (`voice` row, a `[voice]` example, limits)

**Interfaces:**
- Produces: `std::string content_voice_problem(const uint8_t* b, size_t n, bool field);` ("" when it fits) and
  `constexpr uint32_t CONTENT_VOICE_BATTLE_MAX = 14336, CONTENT_VOICE_FIELD_MAX = 30720;`

- [ ] **Step 1: failing tests** (`VoiceField` class, VABs built in the test: header 3,104 B, ps 1, sizes chosen):
  `test_voice_table_accepted` (battle 9,920 B body, field 27,408 B body: exit 0, no warning);
  `test_voice_body_over_window` (battle body 0x2810: refused, message names 0x2800);
  `test_voice_header_over_buffer` (vb - vh 0x1004: refused); `test_voice_bad_magic` (refused);
  `test_voice_file_too_big` (battle 14,337 B: refused); `test_voice_one_bank` (only `field`: accepted);
  `test_voice_bare_file_still_loads` (`voice = "x.vhb"`: exit 0, a warning naming `[voice]`).
- [ ] **Step 2:** run them, see them fail.
- [ ] **Step 3:** implement; a voice file is part of the plan fingerprint like every asset file (check the
  fingerprint walks Asset leaves inside tables; add it if not).
- [ ] **Step 4:** `py -3.12 tools/test_content_check.py` all pass; commit with CONTENT.md.

### Task 3: Serving

**Files:**
- Modify: `content/content_voice.cpp`, `content/content_assets.cpp` (move `ov_voice`/`voice_species` into
  content_voice; `content_assets_fill` writes `VBALL_SOUND[v] = v` for a battle file; `ov_read_sectors` asks
  content_voice before the texture rule)
- Docs: `docs/INTERNALS.md` 3.6 "Models, textures and voices" (the four serve points, the sentinel, `VOICE_PENDING`,
  the fallback), and `content_assets.h`'s header comment

**Interfaces:**
- Consumes: Task 1's overrides and arena row, Task 2's validator.
- Produces: `bool content_voice_read_sectors(CPUState*);` (true = served), counters `content.serve.voice_battle`,
  `voice_field`, `voice_queue_rewrite`.

- [ ] **Step 1:** `voice_field`/`voice_evolve` (one function): set `VOICE_PENDING[3]` = the slot when it has a field
  file, else 0; with a stock key rewrite the type argument as today; with a battle file leave the type (so the
  sentinel row is read).
- [ ] **Step 2:** `readFileSectors`: `VBALL.VHB`, 7 sectors, offset v*7 with v a bound slot whose row is v → write
  its battle bytes zero-padded to 14,336 B; any other VBALL offset at or past 71*7 → rewrite it to 0 and decline
  (ERROR); `VLALL.VHB`, 15 sectors at 225 with `VOICE_PENDING[3]` = v → its field bytes padded to 30,720 B, then
  clear. A serve that fails → decline with chunk 0 / leave chunk 15, ERROR, `content.serve.failed`.
- [ ] **Step 3:** `addFileReadRequestSection`: vab = (isRunning - (SOUND_BUFFERS + 6)) / 8 when 0-9; for `VBALL.VHB`
  set `VOICE_PENDING[vab]` = v for a sentinel offset (and rewrite the offset to 0), else 0. VLALL requests leave
  `VOICE_PENDING[3]` as `voice_evolve` set it.
- [ ] **Step 4:** `loadSoundFinishCallback(vab)` with `VOICE_PENDING[vab]` (vab 4-7) → write the battle bytes at
  `SOUND_BUFFERS[vab].buffer`, clear; `uploadSoundBuffer(3)` with `VOICE_PENDING[3]` → field bytes, clear.
- [ ] **Step 5:** build, `check_mod_collisions.py --all`, `test_content_check.py`, `verify_content.py model_partner`
  (the stock-voice tester unchanged); commit with INTERNALS.

### Task 4: The converter writes the 24 voices

**Files:**
- Modify: `content/dw15_convert.cpp`, `content/dw15_convert.h` (`DW15_CONVERTER_VERSION 3`)
- Test: `tools/test_content_check.py` `Dw15Convert`
- Docs: `docs/INTERNALS.md` converter notes (version 3), `docs/CONTENT.md` (the 1.5 pack's "Not reproduced yet"),
  `docs/GAME.md` §11.1 (1.5's strides and field-chunk stubs, [M])

- [ ] **Step 1: failing tests:** `test_voices_written` (exactly 24 species have `voice_battle.vhb` 14,336 B and
  `voice_field.vhb` 30,720 B and a `[voice]` table, no `voice =` line; the other 18 keep their stock key; each file
  passes `content_check`); `test_version_3_rebuilds` (a version-2 pack is stale with the version reason).
- [ ] **Step 2:** implement: for a species `voice()` answers "" for, read the whole chunk of 1.5's VBALL.VHB at
  vb*7 and VLALL.VHB at vl*15 through 1.5's file table; check each with `content_voice_problem`; count must be 24.
- [ ] **Step 3:** two runs byte-identical (existing determinism test); an independent check: the scratch Python probe
  reads the same chunks by the disassembled rule and its hashes equal the pack files'.
- [ ] **Step 4:** tests pass; commit with docs.

### Task 5: In the game

**Files:**
- Create: `tools/verify_voices.py` (modes below; muted, hdb-world, absolute paths; reuses `verify_content`'s slot run
  and `content slot place`)
- Docs: `docs/INTERNALS.md` (tags with ports and dates), `docs/GAME.md` (anything measured)

Checks by state only: SPU RAM (`spu_ram`) at the bank start (vab 3 0x2A000, vab 4 0x31800, vab 5 0x34000, vab 6
0x36800, vab 7 0x39000) equals the pack body's first 4 KB; KEYON events (`spu_events`) with a start address in that
bank's window; the serve counters.

- [ ] **`field`:** the partner evolves into a converted own-voice species (async): vab 3 and 4 hold its bodies,
  counters `voice_field`/`voice_battle` 1 each, `voice_queue_rewrite` 1.
- [ ] **`reload`:** saved as that partner, relaunched, CONTINUE (sync `loadPartnerSounds`): same bodies.
- [ ] **`battle`:** a converted own-voice enemy placed by `content slot place`; the fight's vab 5 holds its body, and
  a KEYON lands in its window during the fight; the partner's KEYONs land in vab 4's.
- [ ] **`control`:** Agumon partner after the converted one, and a stock enemy in the next fight: stock bodies.
- [ ] **`versus`:** if `verify_content.py versus`'s card setup reaches a fight with the converted partner, vab 4/5
  hold the bodies (sync path); otherwise a ruling.
- [ ] Full `check_mod_collisions.py --all`, `test_content_check.py`, `verify_finishers.py` one mode as a regression;
  commit; final whole-branch review on the most capable model.
