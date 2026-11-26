# Part 3 Phase A: file models, pack Fresh evolution and the 1.5 converter — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan
> task-by-task (the execution method is already chosen). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pack Digimon with its own model draws and lands its moves (`skeleton`, `effect_type`), a pack Fresh
evolves, and a launcher toggle builds all 42 of 1.5's new Digimon into one deterministic content pack from the player's
own disc, with stock unchanged while the toggle is off.

**Architecture:** Two new `digimon.toml` fields fill the slot's bone row and `getOriginalType` answer inside
dw.content's existing overrides. A C++ converter (`content/dw15_convert.cpp`) reads 1.5 through two sector readers: the
developer's images offline (`content_check convert-dw15`), and in the game a generic psxrecomp export of `dw.1_5`'s
patched disc. A media preparer on a new one-feature package, `dw.dw15digimon`, runs it at Play into
`mods/generated/dw15/`, a contents-identity folder resource of that feature (a generic psxrecomp upgrade), and
dw.content scans that pack folder beside `mods/packs`.

The toggle has its own package rather than a `dw.core` feature for a measured reason. `canonical_resolution`
(`psxrecomp/runtime/src/mod_packages.cpp:701-753`) writes every feature of an active package into the fingerprint,
disabled ones too (`feature:<id>=disabled`), and `dw.core` is always active and `isolated`. A disabled toggle inside
`dw.core` would therefore change the toggle-off fingerprint and orphan every existing save-state slot. A package with
no enabled feature is not active (`resolve`, `:4225`), so it is absent from the fingerprint.

**Tech Stack:** C/C++17 (`dw_content.cpp`, `dw_evolution.c`, `content/*.cpp`), psxrecomp runtime (`mod_packages.cpp`,
`mod_runtime.cpp`, their tests), Python 3 tools (`tools/test_content_check.py`, `tools/verify_content.py`, new
`tools/verify_dw15.py`, `tools/dw15_scratch.py`, `tools/check_tracked_assets.py`), the TCP debug harness
(`tools/dwgame.py`).

**Spec:** `docs/superpowers/specs/2026-11-26-dw15-converter-design.md`, Phase A only (parent:
`docs/superpowers/specs/2026-11-22-moddable-digimon-design.md`). Measured facts and file:line evidence:
the git-ignored `.superpowers/sdd/2026-11-26-part3-recon/findings.md` and `preflight.md`, scripts in `scripts/`.
Read both before any task that cites them. They hold 1.5-derived facts. Copy addresses, sizes, index rules and hashes
into code; never copy rows, names or skeleton bytes into anything committed.

## Facts this plan rests on (read 2026-11-26)

- **A file model draws nothing today.**
  - `content_assets_fill` (`content/content_assets.cpp:367-415`) points the slot's skeleton at its zeroed
    `CONTENT_OFF_SLOT_BONES` row, writes no bone count, and sets `ORIGINAL_TYPES[v] = 0xFFFF`.
  - `ov_original_type` (`:284-291`) serves that row, so every move animates and never hits.
  - The stock lender path (`:383-398`) shows the fill to copy: bone pairs, `DIGIMON_DATA+20`, and
    `original_answer(d)`.
  - A slot bone row is 128 B, 64 pairs (`dw_content_layout.inc:82-84`).
- **How the game uses the skeleton.** `initializeDigimonObject` (`dw_decomp/src/main/model.c:2800-2850`) walks
  `DIGIMON_DATA[type].boneCount` bones of `DIGIMON_SKELETONS[type]`:
  - `objIndex != -1` links TMD object `objIndex` into `PARTNER_POSITION_DATA[i].obj` (`GsLinkObject4`);
  - `-1` leaves `obj.tmd = NULL`;
  - `parentIndex -1` is a root.
  - Stock skeletons use object -1 (measured offline: 819 bones over the stock table, at most 32 bones per species, every
    parent below its index).
- **Schema.** `content/content_schema.cpp:233-252` defines the `DIGIMON` fields.
  - `model` is an Asset string, so it has no `[model]` table.
  - A list is a property of its field (`L()`, `check_field` `:429-438`), so a list of pairs needs a new kind.
  - The `PACK` fields (`:146-156`) refuse unknown keys.
  - `check_asset` (`content/content_registry.cpp:225-247`) emits the "no skeleton until part 3" warning that
    `tools/test_content_check.py` pins as `MODEL_WARN`.
- **One packs folder.**
  - `content_load(packs_dir, ...)` (`content/content_registry.h:76`) treats every child of `packs_dir` as a pack and
    ignores loose files at a pack's root (`content_registry.cpp:128-136`).
  - `ContentEntry::folder` is relative to the packs folder, and `content_assets` joins `g_packs + folder`
    (`content_assets.cpp:53, :130, :362`).
  - dw.content reads the folder from `psx_mod_current_resource_path("packs")`, then hashes the registry together with
    `folder_sha256(path)` into the arena hash (`dw_content.cpp:815-832`).
  - Two packs with one id are both refused, each naming the other (`content_registry.cpp:347-357`).
- **Preparers (format 9).**
  - `ModPackageManager::prepare_resources` (`psxrecomp/runtime/src/mod_packages.cpp:4144-4196`) calls the package's
    `prepare` provider for every enabled feature, before `resolve()`.
  - It accepts an output only if it is a declared, non-input resource with a `sha256` (`:4182-4186`), so a folder
    cannot be an output today.
  - The cached path calls the probe (`:4176`).
  - `ModPrepareContext` (`mod_packages.h:383-391`) carries the disc path, the cache root, the application dir and the
    inputs. It carries no digest.
  - A contents-identity folder is hashed at resolve (`mod_packages.cpp:4757-4765`).
  - `psx_mod_current_resource_path` (`mod_runtime.cpp:4143-4162`) answers only the running plugin's own feature.
- **Disc delta.**
  - `apply_bps`, `load_delta_cache`, `build_delta_sectors`, `write_delta_cache` and `disc_delta_cache_path` sit in
    `mod_runtime.cpp`'s anonymous namespace (`:107-2152`; `:1100`, `:1225-1260`, `:1314-1373`), and none of them is
    public.
  - The cache name is `<mods>/cache/disc_delta_<src16>_<tgt16>.sectors`.
  - `test_mod_runtime.cpp:467-625` already builds BPS patches (`test_disc_delta`).
  - The `dw.1_5` hashes are source `06084490ea0db34099b31495ccba4ec18fb0ff25c7683c508e9d2db93d4495f4` and target
    `c51099d7b2cf44401eca5a54f7838f85205bccfff207b72dc2de7675ec6b8826` (`mods/preloaded/packages/dw.1_5/1.0.0/manifest.toml:41-46`).
- **Fresh.**
  - `dw_evo_choose` (`dw_evolution.c:236-330`) fetches registry edges only for `which` 2-4 (`:257`).
  - For `which == 1` it picks `dw_evo_fresh_target(current, v0)` (`:267-281`), hard-coded to 1→2, 15→16, 29→30 and
    43→44 (`:100-107`).
  - Binding an unbound winner is `dw_content_slot_bind_entry` (`:310-317`).
- **Sleep.** `partnerTickSleep` (`dw_decomp/src/main/partner.c:278-320`) plays partner animations 2, 0, 11 and then 9.
  1.5's quirk table is at `0x801F9F80` (findings).
- **Tools.**
  - The dw.core manifest comes from `tools/gen_content_core.py` `manifest_text` (`:517-565`).
  - `check_hooked` (`:503-514`) rejects any core EXE patch inside a hooked function, wraps included.
  - `verify_content.py` has `slot_run`/`bind`/`force`/`mmd_same`/`served`/`fight` (`:914`, `:821`, `:1233`, `:1241`, `:3188`).
  - The debug command `mod_plan` prints the active plan fingerprint (`debug_server.c:5433`).
  - Framework tests are built in `psxrecomp/runtime/build-tests-verify` (Ninja, has `mod_packages_test` and
    `mod_runtime_test`).
  - `psxrecomp/` is its own git repository (branch `feat/dw15-mod`).
- **Measured offline for this plan over the 42 converted ids (114, 180-216, 220-222, 240):**
  - every move list is contiguous (no 0xFF hole), and no id is 122 or above;
  - every regular move's 16-byte `MOVE_DATA` row equals stock's;
  - the finisher, when present, is always the last entry;
  - 13 species have no finisher, 23 have a finisher whose row equals stock's, and 6 have one whose row differs (1.5's
    generic rows);
  - every `ORIGINAL_TYPES` value is 1-57, at most 30 bones, and levels 1-5 all occur.
- **Repository today.** No tracked file is `*.mmd/*.efe/*.vhb/*.vab/*.tim`. No tracked file has a 2048-byte-aligned
  chunk equal to a non-blank user-data sector of either disc image (scanned offline).

## Global Constraints

- **Local only.** Never push, tag or publish (this repo or `psxrecomp/`).
- **No game data in the repo or a package.**
  - The only exception is the committed stock name tables.
  - Test fixtures are generated at test time from the developer's own images (`disc/Digimon World (USA).bin`,
    `../dw15-release/patched/digimon_world_1_5_test1.bin`) or are synthetic.
  - Goldens are hashes.
  - Converter and scratch output goes to a per-run temp folder, never `build-debug/mods/packs` except as a
    copy that the run removes.
- **Plan commits hold no 1.5-derived data.** Rows, names, skeleton bytes, finisher names and per-species tables never
  appear in a commit. Addresses, sizes, index rules and hashes may.
- **Guarded patches only; manifests only from generators** (`gen_content_core.py`). After any change, run
  `gen_content_core.py --check` with the ComfyUI venv python.
- **THE INVARIANT.**
  - `tools/check_mod_collisions.py`: read its FULL output.
  - No guarded patch inside a replaced function, and one owner per hooked function.
  - A hit is resolved, never allow-listed. The only exceptions are a wrap that calls the original, and a replacement
    that reads the patched site from guest memory and applies it.
  - `gen_content_core.check_hooked` rejects dw.core patches inside overridden main-exe functions (preflight §1).
  - Extend dw.content's existing overrides (`getOriginalType`, `loadVLALL`, `addFileReadRequestPath`, the Fresh
    chooser) rather than adding owners. Phase A adds no new function override.
- **psxrecomp changes only if generic.**
  - Each one goes in its own psxrecomp commit with a framework test (`mod_packages_test` / `mod_runtime_test`).
  - Each is recorded in INTERNALS §8 in a port commit that names the psxrecomp hash.
- **Everything declines while `dw.1_5/dw15` is on.** The toggle, preparer, generated folder and every new fill decline.
  `check_dw15_compat.py` passes.
- **Mods are compatible with everything.**
  - No mod, save or edition restriction.
  - The converted pack sits beside every other pack, the roster and the other mods.
  - No cap on how many file-model Digimon there are.
- **Stock stays stock.**
  - With the toggle off: no packs, behaviour as before Phase A, and every existing verify suite unchanged.
  - The fingerprint is unaffected by whatever lies in `mods/generated/`.
  - The toggle-off `mod_plan` equals `build-p2-base`'s, so every existing save-state slot keeps its namespace.
  - The `dw.core` manifest does not change in Phase A.
- **Deterministic output.** Sorted order, LF, binary writes, no timestamps or paths in output, and byte-identical across
  runs and folders.
- **Docs.**
  - Game knowledge goes in `docs/GAME.md` with proof tags.
  - Port internals go in `docs/INTERNALS.md` §3.6 (framework §8).
  - The modder contract is `docs/CONTENT.md`; player-visible changes go in `CHANGELOG.md` Unreleased.
- **Game runs.**
  - `build-debug`, a fresh `--port` per run (never 11001), absolute `--build`, `--seed /c/Users/boura/hdb-rewind`,
    `Field.enter`, `--headless-opengl`.
  - Silent through `Game.launch` (`SDL_AUDIO_DRIVER=dummy`). Strictly one game at a time; kill your processes.
  - Afterwards, restore `build-debug/mods/state.toml` (md5 `9601ce2354f425a964a51923eb474673`; good copy
    `build-p2-base/mods/state.toml`). Leave no `build-debug/mods/packs` and no `build-debug/mods/generated`.
  - Never modify the seed cards.
  - On a host-caused failure, rerun once on a fresh port and record both. Never add retry code.
- **Python.**
  - `%LOCALAPPDATA%\retcomm\toolchains\cmake-clang-v1\v1.0.14\python\python.exe` (no numpy or pytest).
  - numpy tools (`gen_content_core.py`) use
    `C:/Users/boura/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/Scripts/python.exe`.
  - Delete `__pycache__` after runs.
- **Build.** `ninja -C build-debug` with the toolchain's `bin` on PATH. Framework tests:
  `ninja -C psxrecomp/runtime/build-tests-verify mod_packages_test mod_runtime_test`, then run each `.exe` there.
- **Commits.**
  - Never commit `content/dw_content_layout.inc` when it differs only by CRLF.
  - Leave `docs/investigations/2026-11-13-agumon-recruit-hang.md` alone.
  - Messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Toggle off leaves stock byte-identical in behaviour and fingerprint, with a leftover generated folder on disk.**
   Expected:
   - `mod_plan` equals `build-p2-base`'s with the same `state.toml` (the pre-Part-3 baseline);
   - `mod_plan` is the same as with no `mods/generated/` at all;
   - toggling off → on → off returns to it;
   - the mod report names no `dw15`;
   - `verify_content.py parity` passes.

   Test: Task 7 `verify_dw15.py toggle`.
2. **A stale or hand-edited generated folder is rebuilt, not trusted.** A changed byte, a deleted file, a stray file, an
   older `converter_version` or other input hashes all make the pack stale. The next Play rebuilds it to the clean
   bytes. Test: Task 5 `test_hand_edits_make_it_stale`, Task 7 `verify_dw15.py stale`.
3. **Missing 1.5 sectors or the wrong disc.** A clear error names the cause and nothing is half-written: an existing
   pack stays byte-identical, and a missing one stays missing. Test: Task 4 `patched_disc_wrong_source`, Task 5
   `test_wrong_image_refused_nothing_written` and `test_read_failure_leaves_old_pack`, Task 7
   `verify_dw15.py convert_fault`.
4. **Determinism across runs and folders.** Two conversions into different temp folders give identical file hashes. A
   rerun onto the same folder rewrites nothing (mtimes unchanged). No output byte depends on a path. Test: Task 5
   `test_two_runs_identical`, `test_rerun_rewrites_nothing`.
5. **A player pack with id `dw15`.** The existing duplicate-id rule refuses both and names both folders
   (`generated/dw15` and the player's). Every other pack loads. Test: Task 6 `test_player_pack_dw15_refused`, Task 7
   `verify_dw15.py dup_id`.
6. **1.5 turned on with the toggle on.** The game never runs both. Ticking either one turns the other off, as for every
   feature `dw.1_5` lists. A hand-edited `state.toml` with both on is refused with the conflict diagnostic naming
   both. dw.content is inert under 1.5, so the folder is never loaded. Test: Task 7 `verify_dw15.py with_dw15`.

---

### Task 1: Repository guard

**Files:**
- Modify: `.gitignore`
- Create: `tools/check_tracked_assets.py`, `tools/test_check_tracked_assets.py`

**Interfaces:**
- Produces:
  - `python tools/check_tracked_assets.py [--disc <bin>]... [--repo <dir>]`. It exits 0 when clean, and 1 with one line
    per offending tracked file.
  - Defaults: `--disc` is the stock image and the 1.5 image when they exist; a missing image skips its scan and says
    so.
  - Later tasks and the final sweep run it.

- [ ] **Step 1: Write failing tests** (`tools/test_check_tracked_assets.py`, unittest, retcomm python). Each case builds
      a temp git repo and a 3-sector synthetic raw "disc" (2352-byte sectors, user data at +24, random bytes):
  - `test_clean_repo_passes`
  - `test_tracked_mmd_fails` (also `.efe .vhb .vab .tim`), with an output line naming the file and "disc-derived
    asset type".
  - `test_tracked_under_mods_packs_cache_generated_fails`
  - `test_synthetic_fixture_allowed`: `tests/x/a.synthetic.tim` with random bytes passes.
  - `test_synthetic_fixture_with_disc_sector_fails`: a `*.synthetic.*` file containing sector 1's user data at offset
    2048 fails, naming the sector match.
  - `test_any_tracked_file_with_disc_sector_fails`: a `.bin.txt` file holding a sector at offset 0.
  - `test_blank_sectors_ignored`: all-zero and one-value sectors never match.
  - `test_real_repo_passes`: the tool on this repo with both images exits 0.
- [ ] **Step 2:** Run `python tools/test_check_tracked_assets.py`. Expect FAIL (no tool).
- [ ] **Step 3: Implement.**
  - `.gitignore` gains `/mods/packs/`, `/mods/cache/`, `/mods/generated/`, `*.mmd`, `*.efe`, `*.vhb`, `*.vab`,
    `*.tim`, then `!/tests/**/*.synthetic.*`.
  - The tool:
    - takes `git ls-files -z`;
    - fails on those extensions unless the name matches `*.synthetic.*` under `tests/`;
    - fails on any path under `mods/packs/`, `mods/cache/` or `mods/generated/`;
    - fails on any tracked file whose 2048-byte chunk at an aligned offset has the SHA-1 of a non-blank user-data
      sector (more than two distinct byte values) of a given disc.
- [ ] **Step 4:** Run the tests and `python tools/check_tracked_assets.py`. All pass.
- [ ] **Step 5:** Commit: `repo: ignore disc-derived assets and generated packs; a check that none is tracked`.

### Task 2: Thin slice — `skeleton` and `effect_type`, one own-model 1.5 Digimon draws and hits

**Files:**
- Modify:
  - `content/content_schema.h/.cpp`: kind `IntPair`, the two fields, and the per-Digimon cross checks.
  - `content/content_registry.cpp` `check_asset`: new warnings and the object-count check.
  - `content/content_stock.h/.cpp`: `content_mmd_object_count`.
  - `content/content_assets.h/.cpp`: the fill.
  - `dw_content.cpp`: pass the fields; add both to `LATER` with "a stock Digimon keeps its own".
  - `tools/test_content_check.py`: `MODEL_WARN` and class `FileModel`.
  - `tools/verify_content.py`: `model_file` now expects the new warning text; `fight`'s hit counting moves into
    `land_moves`.
- Create: `tools/dw15_scratch.py` (test helper), `tools/verify_dw15.py` (mode `thin_slice`)

**Interfaces:**
- Produces:
  ```cpp
  // content_schema.h: FieldKind gains
  IntPair, /* an array of exactly two whole numbers, each in min..max */
  // content_stock.h
  int content_mmd_object_count(const uint8_t* mmd, size_t size);  /* the TMD's object count; -1 if unreadable */
  // content_assets.h (new parameters; nullptr = absent)
  bool content_assets_fill(uint32_t v, const ContentValue* model, const ContentValue* texture,
                           const ContentValue* voice, const ContentValue* skeleton,
                           const ContentValue* effect_type, std::string* why, std::vector<std::string>* later);
  ```
- Field rules:
  - `skeleton`: `L(P("skeleton", false, -1, 127, ...), 1, 34)`, where `P()` is the new `IntPair` constructor beside
    `I()`.
    - Each pair is `[object, parent]`.
    - `object` is -1 (no object) or `0 <= object < content_mmd_object_count(model)`.
    - `parent` is -1 or `< index`.
    - Allowed only with a file `model`; with a `stock:model/` key it is refused: "skeleton is for a model file; a
      stock model lends its own".
    - The JSON Schema emits `{"type":"array","minItems":2,"maxItems":2,"items":{"type":"integer",...}}` inside the
      list.
  - `effect_type`: `R("effect_type", false, "digimon", 0, 0xB0, ...)`.
    - Stock keys or ids only. A pack key is refused: "effect_type must be a stock Digimon (its effect tables are on
      the disc)".
    - It wins over a stock model's lent answer.
- Fill:
  - With a file model and a skeleton: write the pairs to the slot bone row, then
    `DIGIMON_DATA[v]+20 = len(skeleton)`.
  - With `effect_type` d: `ORIGINAL_TYPES[v] = original_answer(d)`.
  - The `later->push_back("skeleton ...")` line goes.
- Warnings (`check_asset` and the mod report):
  - a file model without a skeleton: `"<path>" has no skeleton: it is served but not drawn (add skeleton = [[object,
    parent], ...])`;
  - a file model without `effect_type`: `... no effect_type: its moves animate but never hit (add effect_type =
    "stock:digimon/<name>")`.
- `tools/dw15_scratch.py`:
  - Usage: `python tools/dw15_scratch.py --out <dir> [--type 207] [--no-skeleton] [--dw15 <bin>]`.
  - It writes pack `dw15scratch` with folder `t<type>`, plus `t<type>bare` when `--no-skeleton` (the same minus
    `skeleton`).
  - Read from 1.5 through `check_dw15_compat.Disc`, `Exe` and `RELOCATED`, and through the 1.5 file table at
    0x801F1000 (`{u32 LBA, u32 size, char* path}`, by last path component; never the ISO directory and never
    `gen_market.Disc15`):
    - `model.mmd`: by name from the MMD-name table 0x80120FD4[type].
    - `texture.tim`: ALLTIM copy, LBA 165772 + type×9 sectors, trimmed to the TIM's length.
    - `skeleton`: pointer 0x801209D4[type]; bones from `DIGIMON_DATA` 0x801F4300 + type×0x34 + 20.
    - `effect_type`: the stock key of `ORIGINAL_TYPES` 0x801225A0[type] (i16), through `content_stock_names.inc`'s
      names.
    - `level/type/special/radius/height/moves`: from the 1.5 row. Moves keep the regular moves only, no finisher.
  - Every other required field is copied from `packs/dw.test/digimon/tester/digimon.toml`. `name = "T<type>"`.
  - It asserts the image's SHA-256 is the target hash.
- `verify_dw15.py thin_slice` asserts:
  - the slot's skeleton pointer is its bone row and the row holds the pairs;
  - `DIGIMON_DATA[v]+20` equals the bone count;
  - `getOriginalType(v)` answers the effect type;
  - the partner buffer holds `model.mmd` (`mmd_same`);
  - **draws, as state**: for each bone i, `PARTNER_POSITION_DATA[i].obj.tmd` is the partner TMD's object table + 28 ×
    object (NULL for -1), and the bare twin forced in the same boot has none;
  - a screenshot of each, same position and camera, is saved to the run folder. The pixel difference between the two
    inside the partner's screen box is above zero;
  - **hits**: in the battle room a regular move's animation plays and the enemy's HP falls while it plays (`land_moves`).

- [ ] **Step 1: Write failing offline tests** (`test_content_check.py` class `FileModel`). Fixture MMDs are synthetic,
      written by the test: header words as `loadMMD`/`applyMMD` read them (`model.c:3356`, `:3642`), and a TMD that
      declares 3 objects.
  - `test_skeleton_and_effect_type_load_clean`: no warning.
  - `test_skeleton_parent_must_precede`: the problem names `skeleton[2]`.
  - `test_skeleton_object_past_model`: object 3 of 3.
  - `test_skeleton_minus_one_object_allowed`
  - `test_skeleton_35_bones_refused`
  - `test_skeleton_pair_shape`: `[1]` and `[1,2,3]` are refused.
  - `test_skeleton_with_stock_model_refused`
  - `test_effect_type_pack_key_refused`
  - `test_effect_type_with_stock_model_ok`
  - `test_file_model_warnings`: both new texts.
  - `test_schema_json_skeleton`: `content_check schema digimon` holds the pair schema.
  - `test_object_count_of_stock_mmd`: with the disc, every stock MMD's count is greater than the highest object its
    stock skeleton names, read at test time.
- [ ] **Step 2:** Run `python tools/test_content_check.py FileModel`. Expect FAIL.
- [ ] **Step 3:** Implement the schema, check and fill above. Update `MODEL_WARN` and `verify_content.py model_file` to
      the new texts.
- [ ] **Step 4:** Run the whole `test_content_check.py` and `gen_content_core.py --check`. PASS.
- [ ] **Step 5:** Write `verify_dw15.py thin_slice`.
  - It builds the scratch pack into a per-run temp folder (`tempfile.mkdtemp`) and passes it to
    `verify_content.slot_run(packs={"dw15scratch": dir})`, which copies it in and removes it.
  - Then: `Field.enter`, bind both keys, `force` into `t207`, run the checks, `force` into the twin, then fight as
    `t207`.
  - Extract `land_moves(r, v, anims)` from `verify_content.fight`. It counts damage events until the battle state has
    left the fight, not until `done`; this fixes Part 2's parked fight race. `fight` uses it.
- [ ] **Step 6:** Build. Run `verify_dw15.py thin_slice` and `verify_content.py fight` and `model_file`, each on a fresh
      port. PASS.
  - **If the model does not draw:** say all identity and row checks pass but the draw assertion fails. Then stop: no
    workaround, no guessing. Report BLOCKED with these, saved in the run folder:
    - the slot bone row;
    - `DIGIMON_DATA[v]+20`;
    - the `PARTNER_POSITION_DATA` dump for `bones` entries;
    - the same dump for a stock-model slot (the dw.test tester) in the same boot;
    - the partner TMD header as loaded;
    - which of those first differs from what `initializeDigimonObject` needs.
  - **If it draws but the move does not hit:** report the same way with `getOriginalType`'s answer, the move's EFE id
    and `BTL_checkTechCompatibility`'s inputs.
- [ ] **Step 7:** Run `check_mod_collisions.py` (full output) and `check_tracked_assets.py`. Commit:
      `content: skeleton and effect_type, so a model file draws and its moves hit`.

### Task 3: psxrecomp upgrade 1 — feature-owned generated folders

**Files:**
- Modify:
  - `psxrecomp/runtime/include/mod_packages.h`: the `ModPrepareContext` field.
  - `psxrecomp/runtime/src/mod_packages.cpp`: `prepare_resources`.
  - `psxrecomp/runtime/include/mod_plugins.h` and `psxrecomp/runtime/src/mod_runtime.cpp`: the read API.
  - `psxrecomp/docs/MOD_PACKAGES.md`: format 9 section.
  - `psxrecomp/runtime/tests/test_mod_packages.cpp`, `test_mod_runtime.cpp`.
  - Port: `docs/INTERNALS.md` §8.

**Interfaces:**
- Produces:
  ```cpp
  // ModPrepareContext gains: where each of this feature's contents-identity folder resources resolves now
  // (its selection, else its default, mods root applied), by resource id. The preparer fills these.
  std::map<std::string, std::filesystem::path> folders;
  ```
  - A preparer may return an output naming a `format = "directory"`, `identity = "contents"` resource of the
    context's feature without a `sha256`. The binding becomes that path, and `resolve()` hashes the folder as for any
    contents resource.
  - An output path outside the context's `folders` entry for that id is refused: "preparer output for <id> is not its
    folder".
  - Every other output rule is unchanged.
  ```c
  /* mod_plugins.h: the committed plan's resolved path of package_id/feature_id's resource_id; 0 when that feature
   * is not in the committed plan (off, or its package inactive) or the path does not fit. Plugins are linked trusted
   * code; this reads the plan only, like psx_mod_current_resource_path does for the plugin's own feature. */
  int psx_mod_resource_path(const char* package_id, const char* feature_id, const char* resource_id, char* out,
                            uint32_t out_size);
  ```
  - Why it is needed: dw.content (package `dw.core`, feature `core`) must read the toggle package's folder.
    Activation order between two packages' plugins is not something to rely on.

- [ ] **Step 1: Write failing framework tests.**
  - `mod_packages_test`:
    - `prepared_folder_output`: a format-14 package with `prepare`, a feature with a hidden, required
      contents-identity directory resource defaulting under the mods root. The preparer writes two files into
      `context.folders["out"]` and returns it. The plan resolves, the resource's sha256 equals
      `folder_content_sha256` of the folder, and changing a file changes the fingerprint.
    - `prepared_folder_wrong_path_refused`
    - `disabled_feature_folder_not_fingerprinted`: the feature off, the folder present with files. Neither the
      fingerprint nor `savestate_fingerprint` changes when the folder's contents change, and both equal those of the
      package without the folder.
    - `folder_output_needs_contents_identity`: a path-identity directory output is still refused.
  - `mod_runtime_test` `plan_resource_path`:
    - a plugin of package P reads package Q's feature resource while Q's feature is on;
    - it gets 0 while that feature is off (Q is inactive);
    - it gets 0 for an unknown resource id;
    - it gets 0 when `out_size` is too small.
- [ ] **Step 2:** Build them in `psxrecomp/runtime/build-tests-verify` and run. Expect FAIL.
- [ ] **Step 3:** Implement and document in `MOD_PACKAGES.md` (format 9: "a preparer may fill a contents-identity folder
      of its own feature").
- [ ] **Step 4:** Run `mod_packages_test`, `mod_runtime_test` and `builtin_mod_manifests_test`. All pass.
- [ ] **Step 5:** Make two commits in `psxrecomp/`: `mod packages: a preparer may fill a contents-identity folder of
      its own feature` and `mod plugins: read a committed plan resource's path by package, feature and id`.
- [ ] **Step 6:** Write the INTERNALS §8 entry (both hashes, generic, the tests). Port commit:
      `docs: framework fork, feature-owned generated folders`.

### Task 4: psxrecomp upgrade 2 — export a package's patched disc

**Files:**
- Modify: `psxrecomp/runtime/include/mod_runtime.h`, `psxrecomp/runtime/src/mod_runtime.cpp`,
  `psxrecomp/docs/MOD_PACKAGES.md` (disc delta section), `psxrecomp/runtime/tests/test_mod_runtime.cpp`, port
  `docs/INTERNALS.md` §8

**Interfaces:**
- Produces:
  ```cpp
  struct ModPatchedDisc {
      std::string source_sha256, target_sha256;           /* from the package's [[disc_delta]], both verified */
      uint32_t source_sectors = 0, target_sectors = 0;
      std::function<bool(uint32_t lba, uint8_t* raw2352)> read_source, read_target;  /* any thread, serialized */
  };
  /* The patched disc of an installed package's [[disc_delta]] for feature_id, whether or not that feature is on:
   * the verified delta cache (the same file materialize_disc_delta uses), else the BPS applied to disc_path and the
   * cache written. False with *error naming the cause: no such package/feature/delta, the disc is not the
   * source (sha256 shown), the patched image is not the target, the cache cannot be read or written. */
  bool mod_runtime_open_patched_disc(const std::string& package_id, const std::string& feature_id,
                                     const std::filesystem::path& disc_path, ModPatchedDisc& out,
                                     std::string* error = nullptr);
  ```
  - It reads the package's declaration from the manager, never `plan.disc_deltas`.
  - It compares the disc's SHA-256 with `source_sha256` on every call, the cache-hit path included. Otherwise a wrong
    disc beside a good cache would mix cached sectors with wrong stock ones.
  - It reuses the runtime's digest of the session disc when `disc_path` is the committed one: `mod_runtime_commit`
    sets `s.disc_sha256` before `mod_runtime_prepare_resources`, `mod_runtime.cpp:2995-3007`; verify that. It hashes
    only when no digest exists.
  - `read_target` serves cached sectors and otherwise the source.
  - It may be called from a preparer.

- [ ] **Step 1: Write failing tests** (`mod_runtime_test`, reusing `test_disc_delta`'s BPS helpers on a synthetic
      6-sector image):
  - `patched_disc_feature_off`: the package's feature disabled. `read_target` gives the patched sectors, including
    appended ones, and `read_source` the stock ones. The cache file appears.
  - `patched_disc_cache_hit`: the second call does not apply the patch. Prove it by deleting the package's `.bps`
    after the first call: the second call still succeeds, and the cache file's bytes are unchanged.
  - `patched_disc_wrong_source`: a different image fails with "not the source" and writes no cache.
  - `patched_disc_wrong_source_with_cache`: a good cache exists, and a different image still fails with "not the
    source". No reader is returned.
  - `patched_disc_corrupt_cache_rebuilt`
  - `patched_disc_unknown_package`
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Implement on top of the existing `load_delta_cache` / `build_delta_sectors` / `write_delta_cache`.
      Document it.
- [ ] **Step 4:** Run `mod_runtime_test` and `mod_packages_test`. PASS.
- [ ] **Step 5:** psxrecomp commit `mod runtime: export a package's patched disc (source and target sector readers)`.
      INTERNALS §8 entry. Port commit `docs: framework fork, patched-disc export`.

### Task 5: The converter, offline

**Files:**
- Create: `content/dw15_convert.h`, `content/dw15_convert.cpp`
- Modify:
  - `content/content_schema.cpp`: `PACK` gains the optional `generated` table.
  - `content/content_check.cpp`: verb `convert-dw15`; `content_check_test` gains `--fail-at-lba`.
  - `CMakeLists.txt`: the new source in the plugin list (`:53-62`) and both `content_check` targets.
  - `tools/test_content_check.py`: class `Dw15Convert`.

**Interfaces:**
- Consumes: the Task 2 fields; `ContentSectorReader`-style readers; the committed stock names.
- Produces:
  ```cpp
  #define DW15_CONVERTER_VERSION 1
  #define DW15_SOURCE_SHA256 "06084490ea0db34099b31495ccba4ec18fb0ff25c7683c508e9d2db93d4495f4"
  #define DW15_TARGET_SHA256 "c51099d7b2cf44401eca5a54f7838f85205bccfff207b72dc2de7675ec6b8826"
  using Dw15Read = std::function<bool(uint32_t lba, uint8_t* raw2352)>;
  struct Dw15Inputs {
      Dw15Read stock, dw15;                  /* raw 2352-byte sector readers */
      std::string source_sha256, target_sha256;  /* as verified by whoever opened them */
  };
  /* "fresh", "missing" or "stale: <why>" (generated.sha256 vs the files, no extra or missing file,
   * [generated] equal to DW15_CONVERTER_VERSION and both constants). Reads only the folder. */
  std::string dw15_pack_state(const std::filesystem::path& out_dir);
  /* Checks both hashes against the constants before reading a sector. Fresh: writes nothing, returns true.
   * Otherwise builds the pack in "<out_dir>.tmp", then swaps it in (old to "<out_dir>.old", tmp to out_dir, old
   * removed). On any failure nothing at out_dir changes and the temp folder is removed. */
  bool dw15_convert(const Dw15Inputs& in, const std::filesystem::path& out_dir, std::string* error,
                    const std::function<bool(float)>& progress = {});
  ```
  - `content_check convert-dw15 <out-dir> --disc <stock.bin> --dw15 <1.5.bin>` hashes both files (refusing a mismatch
    by name and hash), converts, and prints `fresh` / `built <n> Digimon` or the error. Exit 0, or 1 on error.
- **Output** (`<out-dir>` is one pack, so `content_check check <parent>` loads it):
  - `pack.toml`: `format = 1`, `id = "dw15"`, `name = "Digimon World 1.5 Digimon"`, `version = "1.0.0"`,
    `author = "Capablemite (Digimon World 1.5), converted on your machine"`, `content_system = "1.0"`, then
    `[generated] by = "dw15_convert"`, `converter_version`, `source_sha256`, `target_sha256`.
  - `generated.sha256`: `<hex>  <relative path>\n` for every other file, sorted by path.
  - `digimon/<key>/digimon.toml`, plus `model.mmd` (own models) and `texture.tim` (every species).
- **Reading 1.5:**
  - The exe is the `BOOT` file of `SYSTEM.CNF` through the ISO directory. Assert LBA 170423 and 759,808 B.
  - Load it at its header's `t_addr` and apply `RELOCATED` (`tools/check_dw15_compat.py:181`).
  - Every data file goes by name through the file table at 0x801F1000. Addresses and index rules are in findings'
    "Where data lives".
  - The species are 114, 180-216, 220-222 and 240.
- **Rules (each computed at convert time, never a table):**
  - **Keys.**
    - The key is the row's `name` lower-cased with non-alphanumerics removed. The name must be printable ASCII, or
      the converter fails naming the id.
    - Clashes are pack-scoped among the 42: the lower id keeps the key and the other gets `_<id>`.
  - **`level`, `type`, `special`, `radius`, `height`, `drop_item`, `drop_chance` and `name`** come from the row at
    `dw_content.cpp`'s `FIELDS` offsets.
  - **Moves.**
    - `moves` are the row's entries before the finisher.
    - Each must have a `MOVE_DATA` row equal to stock's (1.5 0x8012ABEC, stock 0x8012623C, 16 B), or the converter
      fails naming id and move.
  - **`finisher`.**
    - Kept when its 1.5 row equals stock's.
    - Otherwise the interim finisher is `effect_type`'s stock Digimon's own finisher (from `StockCatalog`).
    - When that Digimon has none, the field is omitted.
  - **Model and skeleton.**
    - A file-table LBA below 162,318 (the stock disc's end) gives `model = "stock:model/<mmd name lower-cased>"`
      and no skeleton.
    - Otherwise `model = "model.mmd"`, and `skeleton` from 0x801209D4.
  - **`effect_type`:** for every species, from `ORIGINAL_TYPES`.
  - **`texture.tim`:** the ALLTIM copy row, trimmed. It must pass `texture_problem`.
  - **`voice`.**
    - The pair (VBALL `u8[0x8011D19C+t]`; VLALL `u8[0x801F924C+t]`, where 0 means 15 and otherwise `&0x7F`; 114 is
      16) equals some stock species' pair (stock VBALL `u8[0x80127F40+t]`; VLALL `u8[0x80127EFC+t]` for 1-65,
      else 15; recon `scripts/m11.py`).
    - On a match, write `voice = "stock:voice/<lowest such stock id's name>"`. Otherwise omit it.
  - **`raise`, `weight` and `training_anims`:** RAISE 0x801FA01C[t], ITEM_TAKE 0x801FCA40[t-1], TRAINING
    0x8012ED14[t] / TRN2 0x8012F014[t].
  - **`gains`:** EVO_GAINS 0x8008BA20[t], 14 B; type 114 uses row 3.
  - **`evolution`.**
    - `from` = EVO_PATHS 0x8008CF20[t-1] i16 ×5 at +0, and `into` = i16 ×7 at +10 (stride 0x18).
    - Each id maps to a `dw15:` key if converted, to `stock:digimon/<name>` if below 180, and is otherwise dropped.
    - `requirements` come from EVO_REQ 0x80089020[t] (0x1C), at the schema's offsets.
  - **`starter = true`** for each species in the starting-move table 0x801F9F60 (4 × `{u16 species, u8, u8}`).
  - No `egg`, `stats` or `lifespan` (Part 4).
- **Determinism.** Folders and fields go in a fixed order, with LF, decimal integers and no floats or paths.

- [ ] **Step 1: Write failing tests** (`test_content_check.py` class `Dw15Convert`). They need both images, and are
      skipped loudly ("SKIP: needs <path>") when one is missing; the final sweep requires them run. Each converts
      into `tempfile.mkdtemp()` folders:
  - `test_converts_42_and_checks_clean`:
    - exit 0, and `content_check check <parent> --disc <stock>` reports pack `dw15` loaded with 42 Digimon;
    - no problem and no warning line. Any warning is either a converter defect or a ruling to report, never a test
      to loosen;
    - 39 `model.mmd` and 42 `texture.tim`;
    - 18 `voice =` lines and 24 without;
    - every own model has `skeleton` and every Digimon `effect_type`.
  - `test_two_runs_identical`: two folders, identical `generated.sha256`, and every file's bytes equal.
  - `test_rerun_rewrites_nothing`: a second run prints `fresh` and no mtime changes.
  - `test_hand_edits_make_it_stale`: one byte of a `model.mmd`, a deleted `texture.tim`, a stray file, and
    `converter_version = 0` each make `dw15_pack_state` stale (through `content_check_test dw15-state <dir>`). A rerun
    restores the clean hashes.
  - `test_wrong_image_refused_nothing_written`: `--dw15 <stock.bin>` fails naming the expected target hash. The out
    folder does not exist afterwards, and no `.tmp` folder is left.
  - `test_read_failure_leaves_old_pack`: `content_check_test convert-dw15 ... --fail-at-lba 165772` on a folder holding
    a good pack fails with "cannot read 1.5 sector 165772". The old pack is byte-identical and no `.tmp` is left.
  - `test_matches_scratch_helper`: for type 207, the converted `model.mmd` and `texture.tim` bytes and the `skeleton`
    and `effect_type` values equal `tools/dw15_scratch.py`'s. These are two independent readers of the same
    addresses.
  - `test_no_output_in_repo`: after the class runs, `git status --porcelain` shows nothing new under the repo.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Implement. Any value the rules do not fix (an edge case the measurement did not hit) is a converter
      error naming the id, never a silent default.
- [ ] **Step 4:** Run the whole `test_content_check.py`, `check_tracked_assets.py` and `gen_content_core.py --check`.
      PASS. Delete `__pycache__`.
- [ ] **Step 5:** Commit: `content: the 1.5 converter (content_check convert-dw15), deterministic, offline`.

### Task 6: Generated pack folders in the loader

**Files:**
- Modify:
  - `content/content_registry.h/.cpp`: extra pack folders, and a `root` on each pack and entry.
  - `content/content_assets.cpp`: read through the entry's root, not `g_packs`.
  - `content/content_check.cpp`: `check` takes `--pack <folder>` (repeatable).
  - `dw_content.cpp`: the arena hash covers every scanned folder.
  - `tools/test_content_check.py`: class `GeneratedFolders`.

**Interfaces:**
- Produces:
  ```cpp
  /* packs_dir as before, then each extra pack folder (itself one pack, e.g. mods/generated/dw15), reported as
   * "<parent name>/<name>" ("generated/dw15"). Same rules, budgets and duplicate-id refusal across all of them. */
  int content_load(const char* packs_dir, const StockCatalog* stock, ContentRegistry* out, ContentReport* report,
                   const std::vector<std::string>& extra_packs = {});
  ```
  - `ContentPack` and `ContentEntry` gain `std::string root`, the absolute folder that `folder` is relative to.
  - `content_asset_folder` returns `root + "/" + folder`. Every reader that joined `g_packs` uses it.
  - dw.content: the arena hash is `sha256(registry hash ‖ folder_sha256(packs) ‖ folder_sha256(each extra, in
    order))`.

- [ ] **Step 1: Write failing tests:**
  - `test_extra_pack_folder_loads`: a synthetic pack outside the packs dir is loaded and reported as `<parent>/<name>`.
    Its file model's bytes are served from its own folder: `content_check check` reads its model's object count.
  - `test_player_pack_dw15_refused`: packs dir holds `mine/` with `id = "dw15"`, and the extra holds a pack
    `id = "dw15"`. Both are refused, the problem lines name `mine` and `generated/dw15`, and other packs load.
  - `test_no_extra_is_unchanged`: every existing `Loader` case passes as is.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the whole `test_content_check.py`. Build, then run `verify_content.py load` and `model_file`. PASS.
- [ ] **Step 5:** Commit: `content: the loader reads generated pack folders beside mods/packs`.

### Task 7: The launcher toggle and its preparer

**Files:**
- Modify:
  - `tools/gen_content_core.py`: a second manifest `manifest_dw15_text()`, written to
    `mods/preloaded/packages/dw.dw15digimon/1.0.0/manifest.toml` and compared by `--check`. The `dw.core` manifest is
    unchanged.
  - `tools/gen_content_core.py:180-181`: the Part 2 parked comment fix (declines also on an unreadable catalog).
  - `dw_content.cpp`: read the generated folder at activation.
  - `CMakeLists.txt`: the new source in the plugin list.
  - `tools/check_dw15_compat.py` / `dw.1_5`'s conflicts list: only if the compat tool reports the new feature. Resolve
    it by that tool's own rules.
- Create: `content/dw15_prepare.cpp` (preparer and probe, registered in a static constructor), the generated
  `dw.dw15digimon` manifest
- Test: `tools/verify_dw15.py` modes `toggle`, `stale`, `convert_fault`, `dup_id`, `with_dw15`

**Interfaces:**
- Consumes:
  - `ModPrepareContext::folders` and `psx_mod_resource_path` (Task 3);
  - `mod_runtime_open_patched_disc` (Task 4);
  - `dw15_pack_state` and `dw15_convert` (Task 5);
  - `content_load(..., extra_packs)` (Task 6).
- Produces (generated manifest, its own package; no plugin, no patch):
  ```toml
  format_version = 14  id = "dw.dw15digimon"  version = "1.0.0"  name = "1.5 Digimon"
  save_compatibility = "isolated"  prepare = "dw.content.dw15"  [[target]] game_id = "SLUS-01032"
  [[feature]]  id = "dw15-digimon"  name = "1.5 Digimon (built from your disc)"  group = "Roster"
               default_enabled = false  conflicts = ["dw.1_5/dw15"]
               description = "Builds Digimon World 1.5's 42 new Digimon from your disc and the 1.5 patch this app
               ships, into mods/generated/dw15, at Play. They load beside every other pack."
  [[resource]] feature = "dw15-digimon"  id = "generated"  label = "1.5 Digimon pack"  format = "directory"
               default = "generated/dw15"  default_root = "mods"  identity = "contents"  hidden = true  required = true
  ```
  - No `[[requirement]]` on `dw.core/core`. Deriving `core` beside 1.5 would refuse the plan, and `core` is on
    whenever 1.5 is off anyway.
  - Preparer `dw.content.dw15`, registered with `mod_register_media_preparer`. It is only ever called for
    `dw15-digimon`, the package's one feature:
    - When `dw15_pack_state(folders["generated"]) == "fresh"`: outputs `{"generated": folder}` and returns true.
    - Otherwise it calls `mod_runtime_open_patched_disc("dw.1_5", "dw15", disc_path)`, checks that both hashes equal
      the converter's constants (else "dw.1_5's patch is not the one this converter reads"), runs `dw15_convert` with
      progress, then outputs the folder.
    - Errors come back as reason `1.5 Digimon: <cause>`.
    - The test seam `DW15_CONVERT_FAULT=<lba>` makes the target reader fail at that LBA, as `DW_CONTENT_FAULT` does.
    - Each call adds 1 to counter `content.dw15.prepare`.
  - Probe: when fresh, the same outputs as the preparer and true. The output and required-resource checks run after
    the probe too (`mod_packages.cpp:4181-4190`). Otherwise false, which only means full preparation.
  - dw.content activation: `psx_mod_resource_path("dw.dw15digimon", "dw15-digimon", "generated")` gives the extra
    pack folder for `content_load`. 0 means none.

- [ ] **Step 1: Write failing tests** in `tools/verify_dw15.py`. Each enables the toggle by writing
      `build-debug/mods/state.toml` and restores it (md5 checked) in a `finally`:
  - `toggle`:
    1. Off with a stale `build-debug/mods/generated/dw15` holding junk:
       - `mod_plan` equals `build-p2-base`'s with the same `state.toml` (one extra launch of that build), and equals a
         `build-debug` run with no `mods/generated` at all;
       - the report has no `dw15`;
       - `parity` checks pass (call `verify_content.parity`'s body).
    2. On:
       - the pack is built during preparation;
       - before the first frame the report lists `dw15` with 42 Digimon;
       - `mod_plan` differs and contains the folder's hash (equal to `folder_content_sha256` recomputed by the tool).
    3. Off again: `mod_plan` equals step 1.
  - `stale`: a byte changed in one `model.mmd` and a stray file added. The next launch rebuilds, so
    `generated.sha256` equals the clean run's and the stray file is gone.
  - `convert_fault`:
    - with `DW15_CONVERT_FAULT=165772` and no pack, the commit fails with the message in the run's output and no
      `mods/generated/dw15` (or `.tmp`) exists;
    - with a good pack present and a forced stale stamp, the pack is byte-identical after the failure.
  - `dup_id`: a player pack `mods/packs/mine` with `id = "dw15"` and the toggle on. The report refuses both, naming
    `mine` and `generated/dw15`, and the game plays.
  - `with_dw15`: a hand-edited `state.toml` with `dw.1_5/dw15` and the toggle both on.
    - The plan is refused with the feature-conflict diagnostic naming both (`resolve`, `mod_packages.cpp:4245-4250`),
      or one of the two gives way. Either way the game never runs both: `mod_plan` never holds the folder beside
      `dw15`.
    - Record which happens.
    - `check_dw15_compat.py` passes.
    - Ticking either one in the selection (`psx_mod_feature_enable`) turns the other off.
- [ ] **Step 2:** Run (fresh port each). Expect FAIL.
- [ ] **Step 3:** Implement. Run `gen_content_core.py` to regenerate and `--check`.
- [ ] **Step 4:** Run these, all PASS:
  - the five modes;
  - `verify_content.py parity` and `load`;
  - `check_dw15_compat.py`;
  - `check_mod_collisions.py` (full output);
  - `test_content_check.py`;
  - `verify_setup_package.py` on a fresh `build-setup` stage: no `mods/generated` is staged, because
    `mod_user_folders.py` drops it as a `default_root = "mods"` folder, and the new manifest is in the catalog.
- [ ] **Step 5:** Commit: `content: the 1.5 Digimon toggle builds its pack at Play (dw.dw15digimon, media preparer)`.

### Task 8: Pack Fresh evolution

**Files:**
- Modify: `dw_evolution.c` (`dw_evo_choose`)
- Test: `tools/verify_dw15.py` mode `fresh` (synthetic pack, no 1.5 data), `verify_content.py chooser_parity`

**Interfaces:**
- Produces, in `dw_evo_choose`:
  - Edges are fetched for `which` 1-4.
  - For `which == 1`: when `dw_evo_fresh_target(current, -1) == -1` (not a stock Fresh), the pick is the first
    `to[]` entry (wide row, then registry edges in order: 1.5's 0x801F9940 rule). `pick_defined = 1`.
  - An unbound pick is bound through `dw_content_slot_bind_entry` when `bind` is set, exactly as for 2-4.
  - With no candidate, the pick is -1 and nothing evolves.
  - Stock Freshes keep the hard-coded pairs.

- [ ] **Step 1: Write failing tests.** `fresh` writes a pack `dw.freshtest` into a temp folder: a Fresh `fresh1`
      (stock model and texture keys) with `into = ["stock:digimon/koromon"]`, and `fresh2` with
      `into = ["dw.freshtest:digimon/train2"]` where `train2` is an In-Training. For each:
  - bind it, make it the partner, and set its evolution timer to the Fresh threshold;
  - at the decision the partner becomes Koromon for `fresh1`, and `train2` bound to a slot for `fresh2`;
  - the scene finishes and the timer is 0;
  - the Evolution Guide shows the target without binding it.
- [ ] **Step 2:** Run. Expect FAIL (no evolution).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `fresh`, `verify_content.py chooser_parity` (stock Fresh answers unchanged), `slots_evolve`,
      `tools/verify_evoguide.py` and `check_mod_collisions.py`. PASS.
- [ ] **Step 5:** Commit: `evolution: a pack Fresh evolves into its first into`.

### Task 9: The sleep animation of the two quirk species

**Files:**
- Modify: `docs/GAME.md` (the measured rule), `content/dw15_convert.cpp` (bump `DW15_CONVERTER_VERSION` to 2)
- Create: `.superpowers/sdd/2026-11-26-part3-recon/scripts/pa_sleep.py` (git-ignored measurement)
- Test: `tools/test_content_check.py` `Dw15Convert.test_sleep_entry`, `tools/verify_dw15.py` mode `sleep`

**Interfaces:**
- Decision (the spec's builder choice): **a converted-model edit, not a field.** A field would need a new owner on the
  sleep path. In each listed species' `model.mmd` the converter copies animation-table entry 20 over the entry 1.5
  replaces. The species list is read from 1.5's table at 0x801F9F80 at convert time.

- [ ] **Step 1: Measure** offline with `pa_sleep.py`, disassembling 1.5's SLUS around 0x801F9F80 and its callers. Find
      which stock `startAnimation` index (2, 0, 11 or 9, `partner.c:278-320`) 1.5 swaps, and whether the swap is global
      (every call for that species) or only in `partnerTickSleep`. Grep the decomp for other partner uses of that
      index. Record the rule in GAME.md with `[M]` tags.
  - **Equivalent** when the swap is global, or when no other code plays that index for a partner. Then implement as
    above.
  - **Not equivalent:** stop and report the measurement (call sites, other uses) for a ruling. Add no hook in this
    task.
- [ ] **Step 2: Write failing tests.**
  - `test_sleep_entry`: in the converted pack, each listed species' table entry at the swapped index equals its entry
    20, and every other byte equals the disc MMD's.
  - `sleep`: one listed species as partner is put to sleep through `partnerTickSleep`, and the partner's playing
    animation pointer is entry 20's data.
- [ ] **Step 3:** Run. Expect FAIL. Implement. Run both, plus `Dw15Convert` whole. PASS.
- [ ] **Step 4:** Commit: `content: the converter gives the two 1.5 quirk species their sleep animation`.

### Task 10: Part 2's parked items

**Files:**
- Modify: `content/content_saves.cpp:281-283` (warning text), `content/content_record.cpp:248-254` (bounded `.bak`
  read), `tools/test_content_check.py` (`RecordFile`)

**Interfaces:**
- Produces:
  - The warning names the real cause each time: the entry is gone from the record or its `.bak`, or the record is
    over its size cap (the over-48-MiB reason the old text hid).
  - `slurp` refuses a file over the record cap before reading it, using the same cap and error as the primary
    record's read.

- [ ] **Step 1: Write failing tests.**
  - `test_bak_over_cap_not_read`: a sparse `.bak` 1 B over the cap, beside an unreadable record. `record-load` reports
    the `.bak` unreadable with the size-cap reason (the text names the cap), so the size was checked before any read.
  - `test_missing_entry_warning_text`: through `record-find`'s report, the new text.
- [ ] **Step 2:** Run. Expect FAIL. Implement. Run the whole `test_content_check.py`, then build and run
      `verify_content.py record_mismatch`. PASS.
- [ ] **Step 3:** Commit: `content: the record's .bak read is bounded; the missing-entry warning names its cause`.

### Task 11: Docs and the full sweep

**Files:**
- Modify:
  - `docs/CONTENT.md`:
    - `skeleton` and `effect_type` rows in the Digimon table;
    - "Assets": a model file now draws;
    - one complete file-model `digimon.toml` example (synthetic values, with skeleton and effect_type);
    - a "Generated packs" section: the toggle, `mods/generated/dw15`, "copy it into `mods/packs/` under another id to
      edit it", the duplicate-id rule;
    - a pack Fresh evolves into its first `into`;
    - the `[generated]` pack table.
  - `docs/INTERNALS.md` §3.6: file models, generated folders, preparer, converter rules and Fresh; §9: close the
    file-model and Fresh items, and list Phase B/C open.
  - `docs/GAME.md`: the 1.5 Fresh rule and the effect-type rule, with proof tags.
  - `CHANGELOG.md` Unreleased: the 1.5 Digimon toggle, file models draw, pack Fresh evolution.
- Test: `tools/verify_dw15.py` modes `smoke42`, `evolve_15`, `levels_fight`

**Interfaces:**
- Consumes everything above. The game modes run with the toggle on (state.toml written and restored, generated folder
  removed after):
  - `smoke42` (ONE boot): bind all 42 `dw15:` keys through `content slot bind`. For each in turn:
    - force it as partner;
    - its model is resident (`mmd_same` for own models; the lender's for stock models);
    - the bone row and count match its `skeleton` and the draw assertion of Task 2 holds;
    - `getOriginalType` answers its `effect_type`;
    - its `DIGIMON_DATA` slot row equals the 1.5 row (read by the tool from the image) for every field the converter
      writes, and the finisher is the interim rule's;
    - no `content.serve.failed`, and the game is alive.
  - `evolve_15`: a converted Rookie evolves into a stock Champion (one of the edges written from the 1.5 side) by the
    native chooser, and a converted Fresh evolves into its first `into` at the hour. Both scenes finish; save and
    Continue keep the partner.
  - `levels_fight`: one converted species of each level 1-5 fights in the battle room. A regular move lands
    (`land_moves`), and the interim finisher plays; whether it hits is recorded per species as a Phase B input, not
    judged.

- [ ] **Step 1:** Write the three modes. Run them. Fix only real defects; each gets a test in its owning task's style.
- [ ] **Step 2:** Write the docs.
- [ ] **Step 3: Full sweep on the final binary.** Record a table of ports and results in the task report.
  - Offline: `test_content_check.py` (every class, `Dw15Convert` not skipped), `test_check_tracked_assets.py`,
    `check_tracked_assets.py`, `test_check_mod_collisions.py`, `check_mod_collisions.py` (full output),
    `gen_content_core.py --check`, `check_dw15_compat.py`, `mod_packages_test`, `mod_runtime_test`.
  - Game, each on a fresh port:
    - every `verify_dw15.py` mode (`thin_slice`, `toggle` off/on/off, `stale`, `convert_fault`, `dup_id`, `with_dw15`,
      `fresh`, `sleep`, `smoke42`, `evolve_15`, `levels_fight`);
    - every `verify_content.py` mode;
    - `verify_chart.py`, `verify_moves.py`, `verify_evoguide.py`, the roster suites;
    - `verify_setup_package.py` on a fresh stage.
  - After the sweep: `build-debug/mods/state.toml` md5 is `9601ce2354f425a964a51923eb474673`, with no
    `build-debug/mods/packs` and no `build-debug/mods/generated`.
- [ ] **Step 4:** Commit: `docs: Part 3 Phase A, file models, pack Fresh evolution and the 1.5 Digimon toggle`.
