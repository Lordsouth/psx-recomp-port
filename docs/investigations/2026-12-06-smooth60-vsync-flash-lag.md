# Smooth 60 FPS: tearing, battle flashes, Item Keeper lag (2026-12-06)

A player report on the released port, quoted as the owner pasted it: "Having 60fps on disables vsync, and the screen
flashes a lot during combat. ... Turning off 60 fps patch lags horrendously in certain rooms (Agumon's store)."

Every run went through `Game.launch` (muted), OpenGL unless stated otherwise, on the owner's laptop (NVIDIA, 165 Hz
panel, windowed). Probe results are in `build-s60/probe/<tag>/result.json` in worktree `.claude/worktrees/s60fix`. The
probe script is session scratch (`s60probe.py`). Frame rates on this machine swing widely with outside load (the Silent
power plan and other sessions' game instances), so only back-to-back A/B pairs are compared.

## 1. 60 FPS turned vsync off: fixed

**Cause.** `dw.smooth60` calls `psx_mod_set_frame_interpolation`, which set `g_video_vsync = 0`. The swap rule
(`present_effective_swap_interval`) also blocked every interpolated present. The manifest declared `vsync = "off"`, so
the launcher showed the VSync row forced to Off. Every interpolated present was an immediate swap, which tears on a
fixed-refresh panel in fullscreen. In windowed mode the desktop compositor hides it: the swap-gap histograms with swap
interval 1 and 0 were identical [run 2026-12-06, `pt_sync`, `pt_nosync`, `PSX_PRESENT_TIMING=1`].

**Fix.**
- psxrecomp: branch `fix/smooth60-present-vsync`, commit `092e25a1`, in worktree `.claude/worktrees/s60fix/psxrecomp`.
  - Activation keeps the player's VSync choice.
  - The swap rule compares the panel with the interpolation present rate, not the guest VBlank rate.
  - With VSync on, each interpolated present is a synchronized swap (interval 1), so it lands on a refresh.
  - A panel slower than the present rate keeps immediate swaps.
  - Adaptive swaps (-1) were tried and dropped. `WGL_EXT_swap_control_tear` lets a swap tear when more than |interval|
    refreshes passed since the last one. At 60 presents a second on a faster panel that is every swap, so -1 would tear
    like vsync off. The windowed runs cannot show the difference, because the compositor never tears.
- Port: the `vsync = "off"` line is gone from `dw.smooth60`'s manifest. The plan hash did not change, so save states
  are unaffected.

**Proof.**
- Pass counts below are over the battle measuring window, from the difference between its two snapshots.
- Before the fix: swap requested 0, passes 517 of 775 wanted (67%) [run 2026-12-06, `bat_on`].
- After the fix, rate 60 (final build):
  - swap requested 1 in the field and in battle, log "synchronized swaps on 165 Hz panel";
  - guest 60.2 fps in the field and 59.2 in battle;
  - presenter mean 16.66 ms, p99 23.6 ms, no hitches;
  - passes 306 of 306 in the field and 384 of 384 in battle [run 2026-12-06, `final60`].
  - An earlier build with the same swap rule: passes 665 of 798 (83%) [`fix_on`].
- After the fix, rate "Match display" (final build):
  - swap requested 1, same log line;
  - guest 60.0 fps in the field and 59.5 in battle;
  - 117 presents a second on the 165 Hz panel, 177 hitches in 5 s;
  - passes 634 of 1,087 in battle [run 2026-12-06, `finaldisp`].
  - The presenter cannot fill 165 Hz here, and the pass budget is the limit. Display rate before the fix was not
    measured on an idle host, so this is not a regression check.
- Open risk: a synchronized swap can block the presenter when the GPU is short of time. Under a GPU hog, one interval-1
  run fell to 39 / 21.6 fps (field / Item Keeper), against 60.2 / 58.6 with interval 0 [run 2026-12-06, `hog_on_v1`,
  `hog_on_v0`]. A repeat of interval 1 held 60 [`hog_on_v1b`], and so did three rounds of 0 / 1 / -1 [`hr1`-`hr3`],
  where one interval-0 run fell to 35.5 [`hr2_v0`]. So the stall is not established. With VSync off, a player gets the
  old behaviour back.
- Not checked:
  - The value the driver actually applied (`video_info` `gl_swap_interval`) was not read.
  - Fullscreen, where the tearing shows, was not run, because it would take over the owner's display. So "no tearing"
    is proven only for the swap mode chosen, not by looking at the screen (not yet run).

## 2. The battle flashes: not reproduced

- **Present ring, centre pixel** (`gl_present_ring`, `PSX_GL_PRESENT_PROBE=1`):
  - fight with Smooth 60 on: 782 presents, no isolated one-present spikes;
  - stock fight: 2 spikes in 265 presents [run 2026-12-06, `bat_on`, `bat_off`].
- **Tile flicker detector over 1,162 dumped in-between images** (`render_pass_dump`) of a real fight (lightning, glow,
  damage numbers):
  - no tile that flips and flips back;
  - the detector catches a 16x12 px rectangle planted in one frame [run 2026-12-06, `bat_dump`, `bat_dump2`].
- **Starved passes** (`PSX_RENDER_PASS_BUDGET=5`, 2 of 1,184 granted): 728 presents, no spikes [run 2026-12-06,
  `starve`].
- **Post effects**: bloom, user shaders and FXAA are off by default.
- **What does show: uneven present spacing.**
  - Without vsync, presents land every 11-27 ms; starved, the spacing splits into two peaks near 12 ms and 24 ms.
  - On a 60 Hz panel with vsync off, that is tearing plus judder, which a player can read as flashing (inferred).
  - The vsync fix removes the tearing part.
- **Not covered:** big techs and finishers, item use in battle, the intro and the win screen, the "display" rate, and a
  60 Hz panel (not yet run). The next step is the player's renderer, panel refresh, fullscreen setting and a short
  clip.

## 3. "Agumon's store" lag: room found, cause not reproduced

- **The room.** "Agumon's store" is the Item Keeper: ROOM02, map row 211. MAPHEAD section 0xD3 loads Agumon (species 3)
  unconditionally. The counter opens the SHOP overlay's screen [disc, `tools/dis_script.py --maphead`].
- **Draw load**, Smooth 60 off, OpenGL, idle host [run 2026-12-06, `off_hold`, `frame_perf` with rooms 204, 211, 204,
  211]:
  - primitives: 349 a frame against 235-238 on the plaza outside (row 204);
  - scene GPU time: 12.4-12.6 ms against 13.1-13.4 ms, so not higher;
  - present GPU time: 4.1-4.3 ms against 3.4-3.5 ms, 20-27% higher;
  - guest 59.7-59.9 in both rooms.
- **Script and code cost.** The interpreted script cost is negligible, also with the storage menu open, and SHOP is
  native code [run 2026-12-06, `sw_hold`, `host_profile`].
- **Smooth 60 off, idle host, OpenGL:** no lag. Field 60.1, Item Keeper 59.6, plaza 59.7 [run 2026-12-06, `ab_off2`].
- **Under outside load the room dropped further** in the one pair measured:
  - Smooth 60 off: plaza 44.0, Item Keeper 36.5, plaza again 42.3;
  - Smooth 60 on, run right after: 60.1 / 60.0 / 60.0 [run 2026-12-06, `ab_off1`, `ab_on1`].
- **Software renderer:**
  - one visible run: plaza 13.8, Item Keeper 12.9, plaza again 16.1, so the whole game was slow [run 2026-12-06,
    `sw_vis`];
  - another held 60 in the field and fell to 40.2 in the Item Keeper [`sw4x`].
  - Smooth 60 forces OpenGL, so a Software player would see "turning it on fixes it" (inferred).
- **Conclusion.** The player's cause is not proven, so there is no fix. The likely readings are the Software renderer,
  or a weak GPU at a high internal resolution, where the room's extra primitives and present cost tip the frame over
  budget (inferred).
- **Ask the player for:**
  - renderer, internal resolution, VSync and fullscreen settings;
  - their `settings.toml`, and the console log from a session that visits the Item Keeper.

## 4. "Agumon's store" lag, measured per setting (2026-12-07): bounded, no hotspot

Bug-fix pass Task 3. Tool: `tools/measure_room_cost.py`. Raw results are in `build-debug/roomcost/{probe,m1,m2}/<case>/`
(`result.json`, `run.log`).

**Method**
- **Machine:** the owner's laptop: i7-14650HX, RTX 5070 Laptop GPU (NVIDIA GL), 32 GB, 165 Hz panel, Windows power
  plan "Silent".
- **Build:** `build-debug` (RelWithDebInfo, -O2, debug server and the always-on host sampler compiled in) at port
  79b5b42 / psxrecomp 921f8e64. A release build carries less instrumentation; it was not measured.
- **Game setup:** no mod packages, so Smooth 60 is off. Each case is one launch through `Game.launch` (muted), in a
  visible window: 1920x1440, never fullscreen.
- **Order:** plaza (row 204), then the Item Keeper (ROOM02, row 211), then the plaza again. Each room runs 10 s after
  `settle()` + 2 s.
- **Settings:** the runtime's one-run overrides: `--renderer`, `PSX_INTERNAL_RESOLUTION`
  (`native`, `480`, `960`, `8k` = 1x, 2x, 4x, 18x; 8K is the launcher's highest preset), and `PSX_VSYNC`.
  - The applied values were read back (`video_info`, `display_timing`) and all matched.
  - The VSync-on cases used synchronized swaps (`swap_requested` 1). VSync off used immediate swaps.
  - Software caps at 4x, so its 8K case would repeat 4x and was not run.
- **Cost:** emulation-thread busy ms per frame, from the runtime's frame report (`PSX_FRAME_REPORT_MS=1000`: the window
  less its pacer waits), averaged over the room's ~9 one-second lines.
  - A synchronized swap's block counts as busy. It was 0.3-0.65 ms (`latency` `swap_block`).
  - OpenGL rows also carry `frame_perf` (present GPU ms, primitives).

**The host has two speeds.** The absolute numbers depend on a host state that changed between launches, and once
inside one launch (`m1 opengl_native_0`: plaza 6.1 ms, then 15.4 ms on the second plaza visit). Nothing on our side
changed.
- In the fast state, the plaza costs about 5 ms at 1x-18x OpenGL and present GPU time is about 1.0 ms.
- In the slow state, the same plaza costs 14-15 ms and present GPU time is about 3.4 ms.
- The same case in both states [run 2026-12-07]:
  - Software 2x: 21.5 ms at 46 fps (`m1`), against 6.7 ms at 60 fps (`m2`).
  - OpenGL 1x VSync on: 13.9 ms (`m1`), against 6.6 ms (`m2`).
- **The slowdown is host-wide, checked.** In the Software 2x plaza, slow (`m1`) against fast (`m2`), every function
  slows by about the same factor [run 2026-12-07, `--profile`]:
  - the rasterizer: `texel_fetch` 2.8x, `put_textured` 3.0x, `sw_fill_rect` 3.7x;
  - the emulation: `psx_cyc_charge` 3.1x, `psx_cyc_load_word` 3.1x, `psx_check_interrupts` 3.2x;
  - the present copy: `present_image_ring_push_argb` 3.6x.
  - So it is not a runtime mode. The cause is not identified: the power plan (Silent) clocking down, or outside load
    from other sessions (inferred).
- So the measure is the Item Keeper's ratio to the plaza in the same launch, as the plaza figure is the mean of the two
  visits. One row differs: `m1 opengl_native_0`'s ratio uses the first plaza visit alone, as the second ran in the slow
  state.

**Table** [run 2026-12-07]. Cost is busy ms per frame (the worst one-second line in brackets); fps is the room's mean;
x is the Item Keeper over the plaza. For OpenGL, present GPU ms is given as plaza / Item Keeper.

| run | renderer | IR | VSync | state | plaza ms (fps) | Item Keeper ms (fps) | x | present GPU ms |
|---|---|---|---|---|---|---|---|---|
| probe | OpenGL | 1x | off | slow | 14.8 / 15.3 (60) | 16.4 [17.3] (60.1, min 57.8) | 1.09 | 3.5 / 4.3 |
| probe | OpenGL | 18x | off | slow, GPU-bound | 24.1 / 25.2 (41.6 / 39.6) | 30.9 [34.5] (32.4, min 29.0) | 1.25 | 5.8 / 7.4 |
| m1 | OpenGL | 1x | on | slow | 13.9 / 15.0 (59.9) | 15.8 [17.4] (60.0, min 57.5) | 1.09 | 3.2 / 3.9 |
| m1 | OpenGL | 1x | off | fast, slow on return | 6.1 / 15.4 (60) | 7.0 [8.3] (59.9) | 1.15 (first visit) | 1.4 / 1.5 |
| m2 | OpenGL | 1x | on | fast | 6.6 / 6.3 (59.9) | 6.6 [7.1] (59.9) | 1.03 | 1.4 / 1.4 |
| m1 | OpenGL | 2x | on | slow | 15.3 / 14.8 (60) | 16.8 [17.5] (59.7, min 57.1) | 1.11 | 3.6 / 4.2 |
| m1 | OpenGL | 2x | off | slow | 14.0 / 14.3 (60) | 15.9 [17.0] (59.9, min 58.9) | 1.13 | 3.3 / 4.1 |
| m1 | OpenGL | 4x | on | fast | 5.3 / 5.2 (59.9) | 5.9 [6.1] (59.9) | 1.13 | 1.1 / 1.2 |
| m1 | OpenGL | 4x | off | fast | 5.2 / 5.1 (60) | 5.7 [6.1] (60.0) | 1.11 | 1.0 / 1.2 |
| m1 | OpenGL | 18x | on | fast | 5.4 / 5.3 (60) | 5.9 [6.2] (59.9) | 1.09 | 1.0 / 1.1 |
| m1 | OpenGL | 18x | off | fast | 5.4 / 5.6 (59.9) | 6.2 [6.6] (59.9) | 1.12 | 1.0 / 1.1 |
| m1 | Software | 1x | on | fast | 5.0 / 4.9 (59.9) | 5.3 [5.8] (59.9) | 1.07 | - |
| m1 | Software | 1x | off | fast | 4.9 / 4.9 (59.9) | 5.2 [5.4] (59.9) | 1.06 | - |
| m1 | Software | 2x | on | slow | 21.7 / 21.2 (45.9 / 46.9) | 24.4 [24.6] (40.8) | 1.14 | - |
| m1 | Software | 2x | off | slow | 21.5 / 21.0 (46.3 / 47.5) | 24.0 [24.4] (41.5) | 1.13 | - |
| m2 | Software | 2x | on | fast | 6.7 / 6.4 (59.9) | 7.2 [7.6] (59.9) | 1.11 | - |
| m1 | Software | 4x | on | fast | 11.3 / 11.4 (59.9) | 13.3 [13.4] (60.0) | 1.17 | - |
| m1 | Software | 4x | off | fast | 11.1 / 11.2 (59.9) | 13.0 [13.2] (59.9) | 1.16 | - |
| m2 | Software | 4x | on | fast | 11.3 / 11.6 (59.9) | 13.4 [13.7] (60.0) | 1.17 | - |

- **The Item Keeper costs 1.03-1.17x the plaza** in every case, and 1.25x in the one GPU-bound run. It is never near
  2x.
- **VSync was not really exercised.** Windowed on this 165 Hz panel, no swap blocked: `swap_block` was 0.62-0.66 ms
  with interval 1 against 0.63-0.65 ms with interval 0 in the slow state, and about 0.3 ms in the fast state. §1 found
  the same: the compositor never blocks. So VSync on, as a player sees it on a 60 Hz panel or fullscreen, is untested.
- **It passes 16.7 ms only where the plaza was already at 14 ms or more**, which happened in the slow state.
  - Over budget by the mean: Software 2x and OpenGL 18x, where the plaza itself was over (46 / 40 fps there).
  - Over budget in its worst one-second lines (17.0-17.5 ms, min 57 fps): OpenGL 1x and 2x.
- The OpenGL scene draws 345-349 primitives in the Item Keeper against 236-239 in the plaza. Its present GPU time is
  10-25% higher.
- In the GPU-bound 18x probe, scene GPU time rose from 18.3 ms in the plaza to 23.8 ms in the Item Keeper, and present
  GPU time from 5.8 to 7.4 ms (`frame_perf`).

**Profile** (Step 1). `measure_room_cost.py --profile <run>/<case>` gives the host sampler's samples per frame for each
function, Item Keeper minus plaza [run 2026-12-07].
- **Software** (2x slow, 4x fast): the extra is textured fill:
  - `texel_fetch` +0.55 / +0.49 samples per frame, nearly double the plaza's;
  - `put_textured` +0.29 / +0.26;
  - `raster_textured_rect` +0.14;
  - `raster_shaded_textured_triangle` +0.11 / +0.13.
  - That is about 2 ms a frame at 4x (13.3 against 11.3).
  - `texel_fetch` is a plain per-pixel CLUT lookup (`gpu_sw_renderer.c`). The room simply has more textured pixels
    to draw [read from the code].
- **OpenGL** (1x VSync on, slow): unattributed.
  - The executable gains 0.48 samples per frame in the Item Keeper (8.24 to 8.72).
  - The top 400 addresses the sampler reports cover 68% of the plaza's samples but only 62% of the Item Keeper's. So
    the gain lies in the unlisted tail, and no listed function differs by more than 0.1 sample per frame.
  - The extra is about 1-2 ms a frame. The larger present (above) carries part of it.
- **So no hotspot, and no fix.** The room is 10-17% heavier. On Software the cost is textured fill; on OpenGL it is
  not attributed further.

**Reading** (inferred from the table). The lag needs a frame that is already close to 16.7 ms everywhere, which the
Item Keeper then tips over. A player gets there by one of these:
- **The Software renderer at the default internal resolution.** `game.toml` ships `supersampling = 4`, and the
  Internal Resolution mod is off by default ("Game default"), so a fresh install renders at 4x. Software caps at 4x.
  - Software 4x costs 11.3 ms in the plaza and 13.3 in the Item Keeper here in the fast state. That is about twice
    OpenGL's cost.
  - A CPU about 25-30% slower than this laptop's fast state puts the Item Keeper over budget.
  - Smooth 60 forces OpenGL (§3), which fits the report's "turning it off lags".
- **A slow or power-saving CPU** (a laptop on battery, a power-saver plan). This machine's slow state reproduces the
  drops.
- **A high internal resolution on a GPU that is short of time.** In the slow state, 18x OpenGL gave 32 fps in the
  Item Keeper.
- **VSync on at 60 Hz (not run).** In the released build, Smooth 60 on forced VSync off (§1), so the player's toggle
  also switched VSync. With Smooth 60 off, their VSync choice applies.
  - With VSync on and a 60 Hz panel, driver VSync owns the cadence (`present_vsync_owns_cadence`).
  - A frame just over 16.7 ms then waits for the next refresh, so it lasts 33 ms. The Item Keeper's 10-17% could turn
    a frame that just fits into a halved rate.
  - Neither VSync self-heal catches this [read from the code, `main.cpp`]:
    - the one in `sdl_vblank_present` acts only after 3 presents that each blocked more than 250 ms;
    - the "vsync is not limiting presents" check acts only when presents come faster than the period, never slower.

**What a player report needs to give:**
- Renderer: OpenGL, Software or Vulkan.
- Internal resolution: the Internal Resolution mod's choice, or "Game default", which is 4x.
- VSync on or off, and the window mode: windowed, borderless or exclusive fullscreen.
- Panel refresh rate.
- CPU and GPU model, and whether it is a laptop on battery or on a power-saving plan.
- Enabled mods (`mods/state.toml`). Widescreen, HD textures and Internal Resolution change the render cost.
- Their `settings.toml`.
- Ideally, a run with the environment variable `PSX_FRAME_REPORT_MS=1000` that visits the plaza and then the Item
  Keeper. It prints one line a second with fps and `emu_busy`. The runtime documents this report as present in
  release builds too. Whether a release build's console output reaches a file or terminal was not checked (not yet
  run).

**Not covered:**
- Fullscreen, which would take the owner's display.
- A 60 Hz panel.
- Vulkan.
- A release build.
- Mod sets other than none.
- A host held in one power state. The plan was left as the owner set it: changing it is a system setting.
