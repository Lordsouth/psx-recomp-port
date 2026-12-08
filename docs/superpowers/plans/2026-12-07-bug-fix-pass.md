# Bug-fix pass Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix or bound the five player-facing problems in the spec, each proven in a game run.

**Architecture:** One task per spec goal, in rank order. Tasks 1-4 open with a reproduction step (Step 0) whose evidence
decides the fix; a bug that does not reproduce is reported (status NEEDS_CONTEXT with the evidence), never fixed blind.
Fixes land where the cause is: the 1.5 converter (`content/dw15_convert.cpp`, `tools/dw15_*`), the content runtime
(`dw_content.cpp`, `content/*`), or the psxrecomp runtime (nested repo, its own branch `fix/bugfix-pass` from
feat/dw15-mod 921f8e64).

**Tech Stack:** C/C++ (port + psxrecomp runtime), Python test harness (`tools/dwgame.py`, `tools/field_drive.py`).

**Spec:** docs/superpowers/specs/2026-12-07-bug-fix-pass-design.md

## Global Constraints

- Branch `fix/bugfix-pass` from main 9870e93. Local only: no push, tag or publish.
- Every game run goes through the harness (SDL_AUDIO_DRIVER=dummy). Never launch the game by hand. One test chain at a
  time; never kill a process you did not start. uvicorn holds ports 8020, 8021, 8765.
- Game runs: `--seed C:/Users/boura/hdb-world --build C:/Users/boura/projects/digimon-world-recomp/psx-recomp-port/build-debug --port <p>`; each task uses its own port block (Task N: 9N00-9N99).
- Build: `export PATH="/c/Users/boura/AppData/Local/retcomm/toolchains/cmake-clang-v1/v1.0.14/bin:$PATH" && cmake --build build-debug`.
- Python: `C:/Users/boura/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/Scripts/python.exe`.
- build-debug/mods/state.toml md5 must be 9601ce2354f425a964a51923eb474673 after every run (restore from build-p2-base/mods/state.toml). Test tools never delete <build>/mods/packs.
- Guarded patches only. THE INVARIANT: no guarded patch inside an overridden function, except declining or call-original wraps with ALLOW entries in tools/check_mod_collisions.py.
- Manifests change only through their generators.
- Game knowledge goes in docs/GAME.md with proof tags ([run], [read from the code], [inferred]); unrun claims say so. Modder rules go in docs/CONTENT.md. Closed known issues are struck through in INTERNALS §9 with the closing evidence.
- Never `git add docs`, `-A` or `.`; add exact paths. docs/investigations/2026-11-13-agumon-recruit-hang.md is not ours. docs/superpowers/** stays untouched except this plan and its spec.
- No game data in the repo (stock name tables excepted).
- Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Implementers never dispatch subagents.

## Review Focus

- A fix for goal 1 or 2 that changes the converter changes all 1.5 Digimon: every converted Digimon must still load,
  fight and evolve (`verify_dw15.py smoke42`, `levels_fight`).
- A stock-model partner must behave exactly as before in tournaments and battles (stock parity).
- A save made before the fix must still load (converted packs are rebuilt locally from the player's 1.5 files).
- Performance claims (Tasks 3-4) state the machine, renderer, resolution and the measured numbers, with a control.
- A known issue closed in docs must cite the run that closes it.

---

### Task 1: Tournament round 2 starts without a button press (converted partner)

**Files:** found in Step 0 (likely `content/dw15_convert.cpp` or the model serving path); test: a new mode
`round2` in `tools/verify_finishers.py` (it already drives tournaments: `lend_std`).

- [ ] **Step 0: Reproduce and trace.** With a converted Digimon partner (no `[finisher]`) enter a tournament, win
  round 1, and record: whether `STD_runIntro`'s wait sees `animFlag & 1` (the partner entity's anim flags), which
  animation the partner plays on the stat screen, its frame count and whether the converted model file has that
  animation. Do the same with a stock partner as the control. Write the finding (cause, addresses, proof tags) to
  GAME.md 15.7.
- [ ] **Step 1: Write the failing test** `round2`: converted partner, round 1 won by the harness's usual means, then
  assert round 2's fight starts within 10 s of the stat screen with NO input sent (a CONFIRM-free wait); stock partner
  control passes the same assert.
- [ ] **Step 2: Run it, see it fail** on the converted partner.
- [ ] **Step 3: Fix the cause** found in Step 0, where it lives.
- [ ] **Step 4: Run `round2` (both partners) and `verify_finishers.py lend_std`** — PASS.
- [ ] **Step 5: If the converter changed, run `verify_dw15.py smoke42` and `levels_fight`** — PASS.
- [ ] **Step 6: Docs and commit:** GAME.md 15.7 finding, INTERNALS §9 entry struck through with the run, CHANGELOG line.

### Task 2: The converted Ultimate's second move casts

**Files:** found in Step 0; test: extend `verify_dw15.py levels_fight` (it equips only castable moves today and
leaves this move out) or a new mode `move47`.

**Interfaces:** Consumes Task 1's finding (its GAME.md 15.7 paragraph and commit).

- [ ] **Step 0: Reproduce and trace.** Force the move (as Phase B did: COMBAT_DATA currentCommand 8, the move in all
  three slots) and trace why the cast never starts: whether animation 47 exists in the converted model file and has
  frames, what the battle AI or command path checks before casting (tech 45's data, effect, animation lookup). Decide
  whether Task 1's cause covers it. Record the finding in GAME.md.
- [ ] **Step 1: Failing test:** the converted Ultimate, the move as its only equipped move, a field fight; assert the
  move is cast at least once in 60 s (cast counter or the animation id seen on the partner).
- [ ] **Step 2: Run it, see it fail.**
- [ ] **Step 3: Fix the cause.**
- [ ] **Step 4: Run the test, `levels_fight` (now equipping the move), `smoke42`** — PASS.
- [ ] **Step 5: Docs and commit:** GAME.md, INTERNALS §9 struck through, CHANGELOG.

### Task 3: The Item Keeper lag, reproduced or bounded

**Files:** a measuring mode in `tools/verify_smooth60.py` or a small new `tools/measure_room_cost.py`; docs
`docs/investigations/2026-12-06-smooth60-vsync-flash-lag.md` (append).

- [ ] **Step 0: Measure.** Smooth 60 off. In ROOM02 (the Item Keeper, row 211) and in a plain room as control, read
  the runtime's per-frame CPU time (windowed; the framework's frame timing, not headless wall time) for: OpenGL and
  Software renderer; internal resolution 1x, 2x, 4x (and the highest the launcher offers); VSync on and off. 10 s per
  case after the room settles.
- [ ] **Step 1: If one case shows ROOM02 over 16.7 ms or more than 2x the control,** profile that case (which guest
  function or renderer stage carries the time) and fix it with a failing-first check (the measurement, under a bound
  you state). Else go to Step 2.
- [ ] **Step 2: Record** the table (machine, case, ms/frame both rooms) in the investigation file, and the exact
  settings a player report would need to give. INTERNALS §9 gets a one-line entry pointing there.
- [ ] **Step 3: Commit.**

### Task 4: The Tech screen's per-frame cost

**Files:** `dw_content.cpp` / `content/content_finisher.cpp` (`ov_moves_scope`, `content_finisher_lend_one`) if a fix
is needed; measurement by `verify_finishers.py tech_screen` extended with a timing read.

- [ ] **Step 0: Measure** CPU-ms per frame on the Tech screen with a `[finisher]` partner, with a stock partner, and
  with the `moves_view` wrap declining (control), 10 s each, 1x OpenGL.
- [ ] **Step 1: If the lend costs over 1 ms per frame,** cut it (e.g. cache the lend's lookups for the screen's life,
  invalidated on partner change) with the timing as the failing check; `tech_screen` and `lend` must still PASS.
  Else record the numbers and close the parked minor in INTERNALS (and the `moves_text` "never acts" note: harmless
  by design, the view lends).
- [ ] **Step 2: Commit.**

### Task 5: Part 7's visible minors and stale known-issue text

**Files:** `content/dw15_saves.cpp` (hand-back, report toast), the slot-fill logging (find with grep for the skip/ERROR
lines), `tools/test_content_check.py` or the content_check unit tests, docs INTERNALS §9 and CONTENT.md.

- [ ] **Step 1: Failing tests (offline where the code allows):** (a) a hand-back that finds nothing to confirm leaves
  no bare record entry; (b) an unwritable report path shows a toast that says the report could not be written, not
  "not converted", and the conversion result stands; (c) exhausted slots log each skip once per launch, not per fill.
- [ ] **Step 2: Run them, see them fail.**
- [ ] **Step 3: Fix each.**
- [ ] **Step 4: Run the offline suite and `verify_dw15_saves.py` (its 6 cases)** — PASS.
- [ ] **Step 5: Docs:** strike INTERNALS §9's evo-chart icons entry if the Part 2 chart supersedes it (check: the chart
  lays out pages from the registry; cite the mode that proves new Digimon appear), fix CONTENT.md's
  "Planned (items and maps, parts 7-8)" bullet to say what shipped. Commit.

### Task 6: A model's last animation is readable (added 2026-12-07 from Task 2's side finding)

`content_anim_ends` (`content/content_stock.cpp:111`) walks an animation's data to its end; for the LAST entry in a
model's animation table it runs off the end of the file and answers "unreadable", while the game plays it to its frame
count (Task 2: the converted Angewomon's finisher animation 56 is its file's last entry and plays). So a pack whose
`sleep_anim` (`content/content_registry.cpp:533`) or finisher check (`content/content_finisher.cpp:319`) names the
model's last animation is refused with "is empty or cannot be read" though the game would play it — a valid mod refused.

**Files:** `content/content_stock.cpp`; tests in the content unit tests (`content_check_test`) or
`tools/test_content_check.py`, whichever already covers `content_anim_ends`.

- [ ] **Step 1: Failing test:** a synthetic model whose last animation is well-formed and ends exactly at the file's
  end must read as ending (== 1); a truncated last animation (bytes cut mid-frame) must still read as unreadable.
- [ ] **Step 2: Run it, see it fail** on the well-formed case.
- [ ] **Step 3: Fix** the bound so the last entry is measured against the file's end the way the game reads it (read the
  game's animation reader in the decomp first and cite it); every other entry unchanged.
- [ ] **Step 4: Run the offline suite, `verify_finishers.py sleep` and `verify_dw15.py levels_fight`** — PASS.
- [ ] **Step 5: Commit.** GAME.md gets the reader's end rule with a proof tag if it is not there.
