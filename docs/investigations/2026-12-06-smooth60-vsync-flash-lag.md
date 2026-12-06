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
