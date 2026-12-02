# Part 6 Phase B: retiring Digimon World 1.5 (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** remove the `dw.1_5` package, every 1.5 edition and the tools and test modes that exist only for them, while
the 1.5 Digimon toggle, the 1.5 Digimon converter and the 1.5 save converter keep working; a returning 1.5 player's
selection becomes the toggle.

**Architecture:** deletion in an order that keeps the build and every `--check` green after each task: first split the
shared tool helpers out of `check_dw15_compat.py`, then each family of editions (maps, roster), then move the BPS into
the toggle's package (on a hidden feature of its own) and delete the package, then the remaining 1.5 test modes, then
add the state migration, then the docs.

**Tech Stack:** C/C++ (game plugins, CMake + clang toolchain), Python 3 tools and generators, TOML manifests.

**Spec:** `docs/superpowers/specs/2026-12-02-dw15-saves-retire-design.md` ("Retiring 1.5 (Phase B)", "After
retirement"). **Inventory (read it, it has every line number):** `.superpowers/sdd/2026-12-02-part6-recon/retire-inventory.md`
(git-ignored; sections S1-S11 are the traps).

## Global Constraints

- Build: `export PATH="/c/Users/boura/AppData/Local/retcomm/toolchains/cmake-clang-v1/v1.0.14/bin:$PATH" && cmake --build build-debug` in `psx-recomp-port`.
- Python: `/c/Users/boura/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/Scripts/python.exe`. Always pass absolute `--build` paths. Game-run seed: `C:/Users/boura/hdb-world`.
- Every game run is silent (`Game.launch` sets `SDL_AUDIO_DRIVER=dummy`); never launch the game by hand.
- `build-debug/mods/state.toml` md5 must stay `9601ce2354f425a964a51923eb474673` (it enables `dw.1_5/dw15`: after this phase that selection is dormant). Never kill a running test (its `finally` restores state.toml); a copy is at `build-p2-base/mods/state.toml`.
- Test tools must never delete `<build>/mods/packs`.
- Manifests change only through their generators (a generated tail disappears by regenerating once the generator stops preserving it). The `dw.1_5` package is deleted whole.
- Never `git add docs` or `git add -A`: add every file by explicit path (the untracked `docs/investigations/2026-11-13-agumon-recruit-hang.md` is not ours).
- No game data in the repo beyond what is already committed. Local only: no push.
- Historical files stay untouched: `docs/superpowers/**` (except this plan), `docs/investigations/**`, existing `CHANGELOG.md` entries.
- Keep: `content/dw15_convert.*`, `content/dw15_prepare.cpp`, `content/dw15_saves.*`, `memcard_path_in_subdir` (runtime), `tools/test_dw15_saves.py`, `tools/verify_dw15_saves.py`, `tools/dw15_cards.py`, the toggle's test modes, `saves/dw15/` as converter input.
- Commit message trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A file that stays imports a deleted module or symbol (the inventory's importer tables): every kept tool must still import (`python -c "import <mod>"` from `tools/`) and every kept generator's `--check` must pass.
2. The toggle builds its pack from the moved BPS with the toggle on, and the hidden patch feature never patches the played disc (the toggle-off plan is unchanged; with the toggle on, the game runs the stock executable).
3. A returning 1.5 player (state.toml enabling `dw.1_5/dw15`) gets the toggle on the next start, once; unticking it afterwards sticks.
4. Shared runtime code with a 1.5 branch removed (`dw_market.c`, `dw_roster.c`, `dw_roster_saves.c`) behaves exactly as before on the stock game (their stock test modes pass).
5. Committed-asset guards (`verify_setup_package.py` MOD_PAYLOADS, `check_tracked_assets.py`, `verify_disc_patches.py`) follow the moved files with unchanged hashes.

---

### Task 1: Shared tool helpers out of check_dw15_compat.py

**Files:** Create `tools/dw15_image.py`. Modify `tools/check_dw15_compat.py` (imports the moved symbols from the new module until Task 5 deletes it) and every kept importer in inventory 4.1: `dw15_scratch.py`, `dw15_verify_common.py`, `finisher_verify_common.py`, `finisher_verify_converted.py`, `verify_voices.py`, `test_content_check.py`, `gen_content_core.py`, `gen_market.py`.

**Interfaces — Produces:** `tools/dw15_image.py` exporting, unchanged in behaviour, `sha256(path)`, `class Disc`, `class Exe`, `RELOCATED`, `RAM_BASE`, `load_manifests()`. `HOOK_OWNER` moves into `gen_content_core.py` (its only user), with the `dw.1_5`/`roster-15` owners dropped.

- [ ] Move the symbols; repoint the importers (generators importing for deleted 1.5 tails — gen_newmap_dw15, gen_roster_dw15, gen_dw15_extras, roster_cups' `--dw15` branch — may keep importing check_dw15_compat until their own task deletes them).
- [ ] Verify: from `tools/`, `python -c "import dw15_image, dw15_scratch, dw15_verify_common, finisher_verify_common, finisher_verify_converted, verify_voices, gen_content_core, gen_market"` succeeds; `gen_content_core.py --check` and `gen_market.py --check` pass (as they did before: run them on main first to know their baseline); `python tools/test_content_check.py -q` → `OK`.
- [ ] Commit: `tools: dw15_image.py holds the 1.5 image helpers kept after 1.5 retires`.

### Task 2: The map editions go (glade-15, factory-15, market-15)

**Files:** Delete `tools/gen_newmap_dw15.py` and `mods/preloaded/packages/dw.newmaps.factory/1.0.0/assets/afac4_15.dg`. Modify `tools/gen_newmap.py` (marker preserve 563-573, description 515-516, 68-69, 102), `tools/gen_factory.py` (marker preserve 965-971, description 921-922, `DW15_REWARD_NAME`, the afac4_15 asset and its assert at 908), `tools/gen_market.py` (keep `DW15_BIN`, `DW15_TOP`, `DW15_SCAN_STOP`, `Disc15` — gen_content_core imports them; delete `partner_lists15`, `--dw15-bin`, the 1.5 sha check and deny15 at 1014-1034, the 1.5 lines of `dw_market.inc` at 1167-1171, the marker preserve at 1175-1182, the MARKER at 61), `dw_market.c` (the 1.5 branch: `DW15_LEVEL_BASE`, `ROSTER15_GATE`/`ROSTER15_LIVE`, `k_market_deny_dw15*`, `MARKET_DW15_BOUND`), `tools/verify_setup_package.py` (the afac4_15.dg entry), and the `--dw15` paths of `tools/verify_newmap.py`, `tools/verify_factory.py`, `tools/verify_market.py` (including its 1.5-only case `own_line`).

- [ ] Regenerate `dw.newmaps`, `dw.newmaps.factory`, `dw.newmaps.market` manifests and `dw_market.inc`: each manifest ends where its `# ---- generated by tools/gen_newmap_dw15.py below this line` marker was. Every touched generator's `--check` passes.
- [ ] Build passes. Game runs: `verify_newmap.py`, `verify_factory.py`, `verify_market.py` (stock modes, default arguments) pass.
- [ ] Commit: `retire 1.5: the map editions and the market's 1.5 branch`.

### Task 3: The roster edition goes (roster-15)

**Files:** Delete `tools/gen_roster_dw15.py`, `tools/verify_roster15.py`. Modify `tools/gen_roster_mod.py` (marker preserve 974-977, comments 95-100, 133, 853, 949-950), `tools/roster_cups.py` (the `--dw15` branch 340-350 and the `DW15_ICON_*` / `vs_clamp_words` pieces only gen_roster_dw15 and verify_cups' `--dw15` use), `tools/gen_market.py` (its lazy imports of gen_roster_dw15 at 891, 1015 if Task 2 left any), `dw_roster.c` (the `edition` parameter of `cup_load`/`cup_filter`, `roster15_cup_filter` and its `dw.roster15` registration), `dw_roster_saves.c` (`k_dw15`, the `*_dw15` wrappers and their three `dw.roster15` registrations; `Edition.stock`/`foreign()` become constant), and the `--dw15` paths of `verify_roster_battles.py`, `verify_roster_moves.py`, `verify_roster_saves.py` (keep the file: eight tools import from it; `mapping(root, dw15)` loses its 1.5 argument with verify_versus updated), `verify_versus.py` (including the cross-edition `resave`/`match` cases), `verify_cups.py`.

- [ ] Regenerate the `dw.vanilla.roster` manifest (ends at its gen_roster_dw15 marker; comment 24-25 updated); `gen_roster_mod.py --check` passes; `dw_roster_data.inc` may keep its third column (comment fixed) if regenerating it would change roster behaviour.
- [ ] Build passes. Game runs: `verify_roster_saves.py`, `verify_versus.py`, `verify_cups.py`, `verify_roster_battles.py` (default stock modes) pass, and `verify_dw15_saves.py --case 68-roster` (it exercises `dw_roster_saves.c`).
- [ ] Commit: `retire 1.5: the roster edition`.

### Task 4: The BPS moves into the toggle's package; dw.1_5 goes

**Files:** `git mv` `mods/preloaded/packages/dw.1_5/1.0.0/assets/digimon_world_1_5_test1.bps` and `.../licenses/` into `mods/preloaded/packages/dw.dw15digimon/1.0.0/`; `git rm -r mods/preloaded/packages/dw.1_5`. Modify `tools/gen_content_core.py` (`manifest_dw15_text`, the image-hash read at 308-309, the `dw.core` comment at 553), `tools/gen_house.py:126`, `tools/dw15_scratch.py:92`, `content/dw15_prepare.cpp:45,48`, `tools/verify_setup_package.py` (MOD_PAYLOADS paths, comment 206-211, message 481), `CMakeLists.txt:45`, `dw_content.cpp` (19, 63, 841-844), `DEVELOPING.md:116` (`--project-file dw_dw15.c`, checked by verify_setup_package's check_project_sources). Delete `dw_dw15.c`, `tools/gen_dw15_extras.py`, `tools/verify_endfix15.py`, `tools/verify_dw15_states.py`. Remove `with_dw15` from `tools/verify_dw15.py` and `tools/dw15_verify_toggle.py` (it runs check_dw15_compat), and the `dw.1_5` state from `make_dw15_fixtures.py` by deleting that tool (its only case is already frozen in `C:/Users/boura/dw15-fixtures/`; note in `verify_dw15_saves.py`'s docstring that the fixtures cannot be remade).

**Design (inventory S1, binding):** the moved BPS needs its own feature, because a `[[disc_delta]]` patches the played disc while its feature is on. `dw.dw15digimon` gets a second feature `dw15-patch`: `hidden = true`, `default_enabled = false`, nothing but the delta; `[[disc_delta]] feature = "dw15-patch"`, `format = "bps"`, `file = "assets/digimon_world_1_5_test1.bps"`, `source_sha256 = "06084490ea0db34099b31495ccba4ec18fb0ff25c7683c508e9d2db93d4495f4"`, `target_sha256 = "c51099d7b2cf44401eca5a54f7838f85205bccfff207b72dc2de7675ec6b8826"`. `dw15-digimon` loses `conflicts = ["dw.1_5/dw15"]`. `dw15_prepare.cpp` calls `mod_runtime_open_patched_disc("dw.dw15digimon", "dw15-patch", ...)`; its sha check stays; its error text no longer says dw.1_5.

- [ ] Do the moves, deletions and edits; regenerate the touched manifests (`gen_content_core.py`, `gen_house.py`); `--check` passes for both.
- [ ] Build passes. `verify_setup_package.py`'s source/project checks pass (the hashes are unchanged; only paths moved). `tools/check_mod_collisions.py` and `tools/verify_disc_patches.py` pass and the latter finds the delta in `dw.dw15digimon`.
- [ ] Game runs: `tools/verify_dw15.py --build <abs build-debug> --mode toggle` and `--mode stale` pass. If `toggle`'s baseline comparison (build-p2-release, a pre-Part-3 build) now differs only because the catalog lost `dw.1_5`, record a ruling and compare against build-debug alone; any other difference is a bug. `tools/verify_dw15_saves.py --build <abs build-debug> --case real-veemon` passes. The build's catalog really lacks `dw.1_5` (no stale copy under `build-debug/mods`): a run whose state enables `dw.1_5/dw15` logs the runtime's "mod selection kept but inactive: dw.1_5" line.
- [ ] Commit: `retire 1.5: its patch moves into the 1.5 Digimon toggle's package; dw.1_5 removed`.

### Task 5: The last 1.5 test modes and check_dw15_compat.py

**Files:** Delete `tools/check_dw15_compat.py`. Modify `dw_evoguide.c:329-330` (the 1.5 arm), `cheats.txt` (214-215 and the 1.5 explanation 200-207; `tools/gen_cheats_mod.py --check` passes after), `tools/verify_bugfixes.py` (`--dw15`), `tools/verify_chart.py` (delete mode `measure15`; default mode becomes `chart`), `tools/verify_evoguide.py` (phase `dw15`), `tools/verify_smooth60.py` (`--dw15`), `tools/field_drive.py` / `tools/dwgame.py` (the `dw15=` parameter and `SPECIES_15` once no caller passes it), `tools/gen_qol_mods.py` docstring, `dw_newmaps.c:7` comment, `DISC.md:53`.

- [ ] `git grep -n -E 'dw\.1_5|check_dw15_compat|gen_newmap_dw15|gen_roster_dw15|gen_dw15_extras|verify_roster15|dw15_live|dw\.roster15|dw\.dw15\b'` outside `docs/` and `CHANGELOG.md` prints nothing.
- [ ] Every remaining `tools/*.py` imports: `for f in tools/*.py; do python -c "import importlib.util,sys; sys.path.insert(0,'tools'); s=importlib.util.spec_from_file_location('m','$f'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)"`… (or an equivalent loop that imports each module without running `main`) reports no ImportError.
- [ ] Build passes. Game runs: `verify_evoguide.py` (stock phases), `verify_chart.py` (default), `verify_bugfixes.py`, `verify_smooth60.py` pass.
- [ ] Commit: `retire 1.5: the last 1.5 test modes; check_dw15_compat.py removed`.

### Task 6: A returning 1.5 player's selection becomes the toggle

**Files:** Modify `dw_content.cpp`. Add mode `retired` to `tools/verify_dw15.py` (or a function in `tools/dw15_verify_toggle.py` it dispatches to, beside `toggle`).

**Design:** at `dw.content` activation (where the `dw15_live` check was), read `<mods root>/state.toml` with toml11 (the runtime does not expose dormant selections; the mods root is the folder holding state.toml — derive it the way the runtime does, `mods/` beside the executable, and confirm against `psxrecomp`'s ModPackageManager root). When a `[[feature]]` entry has `package_id = "dw.1_5"`, `id = "dw15"`, `enabled = true`, the toggle `dw.dw15digimon/dw15-digimon` is not enabled, and the marker `<mods root>/dw15-retired.txt` does not exist: call `psx_mod_feature_enable("dw.dw15digimon", "dw15-digimon", 1)` then `psx_mod_save_selection()`, write the marker (its text is the message below), log and show on screen (host_osd, as the save conversion does): "Digimon World 1.5 has retired; its Digimon are now the 1.5 Digimon toggle, turned on for your next start, which converts your 1.5 saves". The marker makes it happen once: a player who unticks the toggle afterwards keeps it off (the dormant `dw.1_5` entry stays in state.toml verbatim). Before relying on it, confirm `psx_mod_feature_enable`/`psx_mod_save_selection` (documented "main thread") are safe from the thread activation runs on — the test verb `content select test` already calls them from the emulation thread's poll; if activation is not safe, run the migration from that same poll point. Any failure (unreadable state.toml, enable refused) is logged and changes nothing.

A real 1.5 player's state is the owner's: `build-debug/mods/state.toml` (md5 9601ce23…) enables `dw.1_5/dw15` and has no `dw.core` entry; `dw.core/core` (default on, hidden, owner of the `dw.content` plugin) was never written off because a default-left feature only gives way at resolve time (`ModPackageManager::set_feature_enabled`, mod_packages.cpp:3663-3665), so after retirement it is back on and activation runs.

- [ ] Write mode `retired` first (it fails before the change). Case 1 uses the owner's real state bytes (read from `build-debug/mods/state.toml` at the start of the mode) and a `saves/dw15/card1.mcd` copied from `C:/Users/boura/dw15-fixtures/real-veemon/card1.mcd` into the run's cards folder, no marker: start 1 → the log has "mod selection kept but inactive: dw.1_5" and the message; state.toml now enables `dw.dw15digimon/dw15-digimon` and still holds the dormant `dw.1_5` entry; the marker exists. Start 2 (same state.toml as start 1 left it) → the pack builds and `content save converted` reports the Veemon save converted. Case 2: a state with the toggle explicitly off plus the marker → a start leaves it off. Case 3: no `dw.1_5` in state, no marker → nothing written. The mode restores state.toml's bytes in a `finally`, removes a marker only if it created it (a pre-existing marker is left as found).
- [ ] Implement; build; `verify_dw15.py --mode retired` passes; `--mode toggle` still passes; state.toml md5 is `9601ce2354f425a964a51923eb474673` afterwards.
- [ ] Commit: `content: a 1.5 player's selection turns on the 1.5 Digimon toggle once`.

### Task 7: Docs

**Files (explicit paths only):** `README.md` (inventory section 7: the "With 1.5" column, the "Digimon World 1.5" row and section rewritten around the toggle and the save carry-over, the credit's license path), `DEVELOPING.md` (BPS and license paths, "those six" count, `verify_dw15.py with_dw15`, the `check_dw15_compat.py` paragraph), `docs/CONTENT.md:135`, `docs/INTERNALS.md` (section 4.4 `dw.1_5` shrinks to a retirement note naming where the BPS went, the migration and the marker; section 7.5 check_dw15_compat deleted; file and tool tables; "migration belongs to Phase B" updated; a "#### Part 6 Phase B: retiring 1.5" entry beside Phase A's), `docs/GAME.md` (only tooling claims and `--dw15` run instructions; the 1.5 game knowledge stays), one new `CHANGELOG.md` entry.

- [ ] `git grep -n 'dw\.1_5'` now hits only `docs/superpowers/`, `docs/investigations/`, `CHANGELOG.md`, the INTERNALS retirement note, `dw_content.cpp`'s migration and `tools/verify_dw15.py`'s `retired` mode.
- [ ] Commit: `docs: Part 6 Phase B: 1.5 retired`.

### Final verification (after the final review)

Build; offline: `test_dw15_saves.py`, `test_content_check.py -q`, every generator `--check`, `check_mod_collisions.py`, `verify_disc_patches.py`, `gen_cheats_mod.py --check`; game: `verify_dw15.py` modes `toggle stale retired smoke42`, `verify_dw15_saves.py` (all cases), `verify_content.py` (save_load, stock_reads_card, missing_pack, versus). state.toml md5 checked after.
