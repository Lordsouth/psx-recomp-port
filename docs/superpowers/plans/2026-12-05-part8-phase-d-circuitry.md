# Part 8 Phase D: Circuitry for the Glade and the Factory, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The glade's screen and the factory's four screens get circuit-board traces inlaid in their floors. The traces are painted with the market's method and must pass the market's gates. Collision, warps, records and sprite geometry stay byte-for-byte the same.

**Architecture:**
- Each screen keeps its committed art (`art/newmaps/glade.png`, `factory_<n>.png`) as the **layout art**: classify, collision, foreground sprites, sprite order and `order_errors` are computed from it exactly as today.
- A second committed file, the **circuit art** (`glade_circuit.png`, `factory_<n>_circuit.png`, each with a `.json`), is the layout art with traces inlaid. It is painted only inside a narrow band round a seeded trace layout.
- When the circuit art exists, the generator:
  1. checks it with the market's gates (ground IoU, `MIN_TRACE`, `MIN_LIT`, a 3 px trace erosion);
  2. asserts it equals the layout art outside the band;
  3. uses its pixels for the backdrop, the palette and the sprite texels.

  So only the TFS, the TIM CLUTs and the TIM texels can change.

**Tech Stack:** Python 3.12 (the ComfyUI venv: numpy 2.4.4, cv2 5.0, PIL 12.2), local ComfyUI (Qwen-Image-Edit 2511 and Z-Image-Turbo through `comfy.py`), and the port's test harness for the in-game runs.

**Spec:** `docs/superpowers/specs/2026-12-04-maps-from-files-design.md`, "Constraints: Circuitry", "The three port maps" and "Phases: D". The method being reused is in `docs/INTERNALS.md`, under the Black Market's "Painted art" and "Art checks" bullets.

## Global Constraints

- Scope, verbatim: "D. Circuitry for the glade and the factory, repainted with the market's method and gates."
- Owner's rule, verbatim: "every new area's art carries circuit-board motifs like the stock maps."
- **Gameplay unchanged.**
  - MAP: offsets, setup block, object block, warps, records, collision grid, and TIM count and headers stay byte-identical.
  - TFS: header and tile coordinates stay byte-identical.
  - `map.toml`, `script.txt` and `pack.toml` stay byte-identical.
  - The glade script sha `1b5f642c1218e2de1751479ac64e8aeb565f407ca95fc25751bac3fac0181d30` does not change.
- **Gates are the market's, unchanged:**
  - `MIN_GROUND_IOU` 0.75, `MIN_TRACE` 0.03, `MIN_LIT` 0.15, `TRACE_LIFT` 20 (L over the 15 px median), and the trace erosion of 3 px.
  - Trace geometry: `TRACE_W` 30, `TRACE_GAP` 90, `PAD_R` 40, `BEND_R` 150.
  - The trace tone `TRACE_LAB` is (190, 127, 147).
- **Files off limits:**
  - `gen_market.py`, `paint_market.py`, `dw_market*`, `dw_newmaps*`, the market packages, `content/`, `dw_content.cpp` and `tools/verify_maps.py`.
  - `gen_market`/`paint_market` may be *imported* (read-only) by tests only, never by the generators.
- **Game runs:**
  - Through the harness only, on ports 8700-8799, one at a time.
  - Pass `--seed C:/Users/boura/hdb-world --port <p> --build <absolute build-debug>`.
  - Rerun a single timing failure once before diagnosing it.
- **No game data in the repo.**
- **Python:** `C:/Users/boura/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/ComfyUI/.venv/Scripts/python.exe` (written `$PY` below).
- **Staging and commits:** stage exact paths only; never `git add docs`, `-A` or `.`. Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Decisions

- **Why not a full repaint.** Both generators fit the grid, the sprites and the object block to the classified art. A full market repaint would move all three, so it would break "collision unchanged". The repaint is therefore masked to a band round the traces, and geometry stays on the layout art. This deviates from the market's whole-screen repaint; it is recorded in INTERNALS.
- **Circuitry module.** The shared circuitry goes in a new `tools/newmap_circuit.py`, not imported from `gen_market`:
  - `gen_market` imports `gen_factory` at the top, so a lazy import would load a second `gen_factory`;
  - `gen_market` is off limits and under change in Phase B.

  A test proves `newmap_circuit.floor_bundle` builds exactly `gen_market.trace("floor", ...)`'s prims, and that the gate constants equal `gen_market`'s and `paint_market`'s. Folding `gen_market` onto the module is a follow-up after Phase B merges.
- **Traces on the floor only.** The market's wall panels are left out: the gate judges the floor, and panels would widen the band onto walls.
- **Trace label.** `trace` is *appended* as label 6 on a gate-only copy of each `Screen` (`dataclasses.replace`). It is never added to the screen's own labels, because `foreground_pixels` hardcodes labels 1 and 2, and the classify fits must not move.
- **Where traces go:**
  - factory: label-0 floor that the layout grid makes walkable (`grid == 0`, not under a grate), 30 bundles per screen;
  - glade: grass and earth that the layout grid makes walkable, 14 bundles (a quiet natural screen; the pond and the path are excluded by the walkable mask);
  - the layout is seeded and pinned by sha, as the market's `CIRCUIT_SHA` is.
- **Palette quota.** `quantise` gets the layout's painted map with the trace pixels set to label 6, so the traces get their own palette quota and don't dither away in game.
- **`.gitattributes`.** One line, `mods/preloaded/packages/*/*/factory-pack/** -text`. Without it a Windows checkout turns `factory-pack`'s text files to CRLF and `gen_factory.py --check` fails before any change (found in setup). Phase B may add the same line; the conflict is trivial.

## Review Focus

- **Traces under a sprite or prop edge.** The band must stay off pixels that the layout art classifies as non-ground; the "identical outside the band" assert pins this (Task 1 test).
- **The glade's three time-of-day CLUTs.** The traces must survive dusk and night tints. Check them on the night preview in Task 3.
- **The disc slot.** The glade's MAP+TFS must still fit MGEN17's 247 sectors. The sizes cannot change (same tiles, same TIM sizes); the structural test asserts equal lengths.
- **A changed numpy stream.** A different random layout would no longer match the painted art. Pin the layout sha and fail loudly, as `CIRCUIT_SHA` does.
- **Washed-out art passing the classifier alone.** As the market found, keep `MIN_LIT`. Control: the layout art (with no traces) must fail the gate (Task 1 test).

---

### Task 1: The circuitry module, the generators' circuit path and the structural test

**Files:**
- Create: `tools/newmap_circuit.py`, `tools/test_circuitry.py`
- Modify: `tools/gen_factory.py` (`built`, `ART`, docstring), `tools/gen_newmap.py` (move the screen build out of `main` into `build_screen`), `.gitattributes`

**Interfaces (Produces):**
- `newmap_circuit` constants: `TRACE_W, TRACE_GAP, PAD_R, BEND_R, MIN_TRACE, MIN_LIT, TRACE_LIFT, TRACE_ERODE = 3, TRACE_LAB, FLAT_TRACE = (196, 186, 150), BAND = 4` (px round the traces that the painter may change).
- `floor_bundle(pts, n=3, stagger=0) -> list[dict]`: the floor branch of `gen_market.trace`, with prims built as `gen_factory.box(..., 2, "trace")` dicts are.
- `lay(walkable: np.ndarray[100,100] bool, seed: int, count: int) -> list[dict]`: the `gen_market.circuit` algorithm on a given walkable mask. Start points are any walkable cell centre, not the hall's fixed ranges.
- `layout_sha(traces) -> str`: the first 16 hex digits, hashed as `gen_market.scene` hashes.
- `gate_screen(scr) -> Screen`: `labels + ("trace",)`, `mats` with trace 6, `ground + (6,)`.
- `trace_pixels(scr, prims, traces, frame=None) -> bool array`: the scene's trace pixels, with traces appended after `prims`.
- `gates(scr, prims, traces, rgb) -> dict(iou, share, lit, painted)`: the market's `painted_map` on the gate screen, using `E.classify(gate, rgb, lab, {6: TRACE_ERODE})`.
- `check_gates(name, g)`: raises `AssertionError` with the market's messages when IoU < 0.75, share < `MIN_TRACE` or lit < `MIN_LIT`.
- `band(scr, prims, traces, layout_painted) -> bool array` (backdrop crop): the trace pixels dilated by `BAND`, inside the layout's painted ground eroded by 2.
- `gen_factory.CIRCUIT_ART = art/newmaps/factory_%d_circuit.png`. `gen_factory.built(i, circuit=True)` returns today's dict plus `traces` and `gates`; with `circuit=False` (or no circuit file) it builds exactly what it builds today.
- `gen_factory.CIRCUIT_SHA`: a 4-tuple of strings. `gen_newmap.CIRCUIT_SHA`: a string.
- `gen_newmap.CIRCUIT_ART = art/newmaps/glade_circuit.png`. `gen_newmap.build_screen(art, circuit_art) -> dict(grid, idx, cluts, rects, order, fg, tims, objects, map, tfs, traces, gates, prims, lab_map)`. `main` calls it; passing `circuit_art=None` gives today's bytes.

- [ ] **Step 1: Write the failing tests in `tools/test_circuitry.py`** (unittest, run as `$PY -m unittest tools.test_circuitry`):
  - `test_bundle_is_the_markets`: for `pts` in `[[(-2300,-3400),(-2300,-2000),(-300,-2000)], [(-200,-600),(-200,200),(-600,200),(-600,1000)]]` and `(n, stagger)` in `((3,0),(4,60),(1,0))`, `floor_bundle(pts, n, stagger) == gen_market.trace("floor", pts, n, stagger)`.
  - `test_gates_are_the_markets`: `MIN_TRACE, MIN_LIT, TRACE_LIFT, TRACE_W, TRACE_GAP, PAD_R, BEND_R` equal `gen_market`'s, `TRACE_ERODE == gen_market.TRACE_ERODE[1]`, and `TRACE_LAB` equals `paint_market.TRACE_LAB`.
  - `test_base_build_is_unchanged`: the sha256 of `gen_factory.built(i, circuit=False)`'s map and tfs, and of the padded glade files from `build_screen(art, None)`, equal the pre-Phase-D committed blobs. Pin those shas as constants, taken from `git show 01c2ff4:<path> | sha256sum`.
  - `test_only_art_changed` (skipped until the circuit art exists): parse the committed `screen.map`/`screen.tfs` (padded) of all five screens against the base build.
    - MAP: header offsets, every block except the TIM CLUT bytes `[20:532]` and the pixel bytes after the second header, and the lengths are identical.
    - TFS: the first 8 bytes and each tile's 4-byte coordinates are identical.
    - Also `map.toml`, `script.txt`, `pack.toml` equal `git show 01c2ff4:...`, and the glade script compiles to the pinned sha (reuse `test_content_check`'s compile helper if importable, otherwise sha the script.txt bytes).
  - `test_layout_art_fails_the_gate`: the layout art, gated with each screen's traces, fails `MIN_LIT` (all five).
  - `test_circuit_art_differs_only_in_the_band` (skipped until the art exists): outside `band(...)`, the circuit crop equals the layout crop exactly.
- [ ] **Step 2: Run** `$PY -m unittest tools.test_circuitry -v`. Expected: an ImportError for `newmap_circuit`.
- [ ] **Step 3: Implement `newmap_circuit.py`, then the `gen_factory.built` circuit path.**
  - Order inside `built`: base geometry exactly as now, then `traces = C.lay((grid == 0) & (scene floor label == 0), seed=i + 1, count=30)` with the sha assert, then:
    - if the circuit art exists: gates, the band assert, `rgb` = circuit crop, `qmap` = painted with the traces set to 6;
    - then `quantise(rgb, qmap)`, sprites, TIMs and TFS as now.
  - `gen_newmap.build_screen`: the same shape, with `count=14` and `seed=1`, walkable = `grid == 0` (the pond is never walkable).
  - Pin the shas the first run prints.
  - Add the `.gitattributes` line.
- [ ] **Step 4: Run** the tests (the two art tests SKIP; the rest PASS). Then run `$PY tools/gen_factory.py --check --build <abs build-debug>` and `$PY tools/gen_newmap.py --check --build <abs build-debug>`. Expected: both identical, because no circuit art exists yet.
- [ ] **Step 5: Commit** `tools/newmap_circuit.py tools/test_circuitry.py tools/gen_factory.py tools/gen_newmap.py .gitattributes`: "circuitry: the market's traces and gates for the port maps, art-only by construction".

### Task 2: The painter, spiked on AFAC4

**Files:**
- Create: `tools/paint_circuit.py`
- Create: `art/newmaps/factory_4_circuit.png` (+ `.json`)

**Interfaces:**
- Consumes `gen_factory.built(i, circuit=False)["traces"]`, `gen_newmap.build_screen(art, None)`, `newmap_circuit.*` and `paint_newmap.passes_12`/`masked`.
- Produces: `py tools/paint_circuit.py --map factory|glade [--screen N] [--sweep 1:1,2:2]`, which writes `<art>_circuit.png` + `.json`.

Pipeline per screen, at the paint frame (768x640), with the trace pixels and the band computed in the paint frame:
1. **Guide.** The layout art, with `FLAT_TRACE` composited at the trace pixels.
2. **Qwen-Image-Edit** at `paint_newmap.WORK`, 4 steps. Prompt: the guide's thin pale-cream lines become printed-circuit traces inlaid flush in the floor (factory: worn concrete; glade: the grass and earth), in parallel bundles with rounded corners and round solder pads, matte cream, not gold and not glowing; keep every other pixel and shape exactly.
3. **Z-Image** masked to the band (`paint_newmap.masked`) from step 4 of 8, with the market's trace wording.
4. **Composite.** Resize to the paint frame. `out = layout*(1-w) + painted*w`, where `w = GaussianBlur(band, 1) * band`, so outside the band `out` is the layout art exactly.
5. **Tone.** The trace pixels as painted (`paint_market.painted_traces`' rule, recomputed here) get their Lab a and b moved to `TRACE_LAB`.
6. **Gate.** Print the IoU, share and lit (`gates`). The JSON records seeds, models, prompts, band and gate numbers (the market JSON's fields).

- [ ] **Step 1:** `$PY tools/paint_circuit.py --map factory --screen 4 --sweep 1:1,2:2,3:3`. Expected: three candidates with gate numbers, and at least one with share ≥ 3% and lit ≥ 15%.
- [ ] **Step 2: Look at the candidates** (Read the PNGs).
  - If none passes or they look smeared, use the fallback: drop the Qwen pass and run Z alone from step 3 or 5, or widen `BAND` to 6. Record what was tried in the JSON/plan.
  - Pick a candidate, set `SEEDS["factory"][4]`, and write the art.
- [ ] **Step 3:** `$PY tools/gen_factory.py --build <abs>` (writes the package). Then `$PY -m unittest tools.test_circuitry -v`: `test_only_art_changed` and `test_circuit_art_differs_only_in_the_band` PASS for AFAC4.
- [ ] **Step 4: Commit** `tools/paint_circuit.py art/newmaps/factory_4_circuit.png art/newmaps/factory_4_circuit.json` and the regenerated `factory-pack/maps/afac4/screen.{map,tfs}`.

### Task 3: Paint the other four screens

**Files:** `art/newmaps/factory_{1,2,3}_circuit.{png,json}`, `art/newmaps/glade_circuit.{png,json}`, the regenerated screen files, and the `MOD_PAYLOADS` hashes in `tools/verify_setup_package.py`.

- [ ] **Step 1:** Sweep seeds 1:1-3:3 per screen, one screen at a time (the GPU is 8 GB). Pick by the gates and a look: traces visible, no smears, nothing invented on the floor. Check the glade on its night CLUT preview (`build-debug/newmap/backdrop_night.png`).
- [ ] **Step 2:** Regenerate both packages, update the `MOD_PAYLOADS` lines for the changed `screen.map`/`screen.tfs`, then run `$PY tools/verify_setup_package.py` (its hash check mode).
- [ ] **Step 3:** Run `test_circuitry` (all PASS), both `--check`s, `$PY tools/check_mod_collisions.py` (OK) and `$PY -m unittest tools.test_content_check` (the full suite PASS; update a byte pin only for art, with the reason on the pin line).
- [ ] **Step 4: Commit** the art, packages and hashes.

### Task 4: In game

- [ ] **Step 1:** Rebuild `build-debug` (stages the packages).
- [ ] **Step 2:** `$PY tools/verify_newmap.py run1 --seed C:/Users/boura/hdb-world --port 8701 --build <abs>`. Expected: PASS.
- [ ] **Step 3:** `$PY tools/verify_factory.py walk --seed C:/Users/boura/hdb-world --port 8702 --build <abs>`. Expected: PASS.
- [ ] **Step 4:** Review the screenshots both runs write (one per screen) for the traces, sprite seams and colours. If a run writes none for a screen, take one with the harness's `artifact_shot` in a small scratchpad driver.

### Task 5: Docs, changelog, review

- [ ] `docs/INTERNALS.md`: a "Circuitry for the glade and the factory (Part 8 Phase D)" bullet after the market's art checks covering the layout/circuit split and why, the band, the gates, the picks and gate numbers, and the follow-up (fold `gen_market` onto `newmap_circuit`).
- [ ] `docs/CONTENT.md` "Maps": one line saying the port's maps carry circuitry, gated as the market's art is (what the public tool will check).
- [ ] `docs/GAME.md`: nothing (no new game knowledge).
- [ ] `CHANGELOG.md` Unreleased: the glade and the factory now carry circuit-board traces in their floors; gameplay unchanged.
- [ ] Commit with exact paths. Run a final whole-branch review (subagent) and fix what it finds.

## Task 2 notes (AFAC4 spike: the fallback was used)

- Qwen + masked Z (seeds 1:1, 2:2, 3:3, Z from step 4) all passed the gate (trace 71.2 / 59.1 / 69.2 %, lit 19.2 / 32.1 / 31.7 %, IoU 0.87), but repainted the floor inside the band in a darker, smoother concrete (a visible sleeve round every bundle), moved traces the band then clipped, and seed 2 made the pads glow.
- A low-frequency match of the painting to the layout (sigma 3 or 5) before compositing barely hid the sleeve and cost lit (19.2 to 15.0-17.2 %): dropped.
- Fallback, Z alone on the guide: from step 3 (seeds 1, 2) it redesigned the traces (lit 22.8 / 27.9 %); from step 5 (seeds 1-6) the floor keeps the layout's grain and the traces stay registered: trace 75-82 %, lit 56-67 %. Picked seed 6 (trace 81.5 %, lit 66.6 %, IoU 0.869): matte cream lines, round pads; seed 3 (lit 67.0 %) left two traces as dark dotted lines. `paint_circuit.py` keeps the Qwen pass (qwen seed > 0) and takes `qwen=0` as the fallback; `SEEDS["factory"][4] = qwen 0, z 6, z_start 5`. BAND stays 4.

## Task 3 notes (the other four screens, all Z alone from step 5)

- Glade first (the IoU risk: a flat paste of the traces gates at IoU 0.742). Painted, the risk went away: seeds 1-4 gate at IoU 0.789-0.799 (the layout art's own gate IoU is 0.805), so no lever (fewer bundles, another layout seed) was needed and `CIRCUIT`/`CIRCUIT_SHA` are unchanged. Seed 1 had gold-ish pads and specks, 2 gold coin pads, 4 redrew the bundles with 45-degree turns; picked 3 (IoU 0.798, trace 87.2 %, lit 71.8 %). On the night CLUT (`backdrop_night.png`) the traces stay visible as pale blue-grey lines.
- AFAC1 seeds 1-4: IoU 0.832-0.850, trace 79-83 %, lit 70-72 %. 1 beaded traces, gold pads and erased tile seams in the band; 2 beaded traces; 4 dirty smears; picked 3 (IoU 0.832, trace 78.8 %, lit 71.6 %): smooth lines, the tile grid kept best.
- AFAC2 seeds 1-4: IoU 0.869-0.872, trace 85-87 %, lit 70-75 %. 1 left a smudge for a trace and pads without lines; 3 white smears; 4 dark specks; picked 2 (IoU 0.870, trace 85.8 %, lit 74.8 %).
- AFAC3 seeds 1-8: IoU 0.830-0.834, trace 79-90 %, lit 70-80 %. 1 dirt by the grate and missing traces; 2 white smears; 4 hollow outlined traces and a ladder-like bundle; 5 invented red dots; 6 dotted lines; 7 paler, thinner lines with ladder-like segments and stacked pads by the grate; 8 gold specks; picked 3 (IoU 0.831, trace 88.7 %, lit 80.2 %); its flaws: the short trace left of the grate drawn as a ring stub, yellow specks on the three-line bundle right of the grate.

## Task 4 notes (in game, on the branch merged with main)

- Merged main `b1fb8bf` (Phase B) into the branch as `57c587f`: `.gitattributes` and `verify_setup_package.py` conflicted; took main's side (its `*-pack/**` line covers both packs) and rewrote the ten screen hashes from the files' bytes. Offline checks on top: both `--check`s identical, `check_mod_collisions.py` OK, `test_circuitry` 6/6, `test_content_check` 283 of 284 (the one failure, `test_key_chain_16x256`, a 5 s timing budget, fails the same on main's own build under the machine's load: 8.2 s).
- The worktree build had no `generated/` (git-ignored, from the disc), so the exe linked no static game code and boot died at frame 205 on an unknown dispatch to 0x800EE800; the first glade runs (and the skipped baseline walk) were that, not standby. A junction to main's `generated/` and a copy of main's `overlay_toolchain/` fixed it.
- `verify_newmap.py run1` PASS (port 8723). `verify_factory.py walk`: the first run failed from AFAC1's worker check (the tamer pinned by the wandering worker), the lone rerun PASS with 75 checks (port 8726). Screenshots of all five screens show the traces.
