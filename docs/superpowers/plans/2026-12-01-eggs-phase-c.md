# Eggs Phase C (egg looks of their own) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a pack egg can have its own 3D egg art and palette (`[egg] texture`) and its own box icon (`[egg] icon`); the
converter gives 1.5's four new eggs theirs.

**Architecture:** both fields are small 4-bit TIM files checked at load (`content_tim4`). The runtime reads them at
activation and writes them into VRAM with `psx_mod_vram_write`: icons each frame they are drawn, into window slots in
the proven menu-scratch block; the hatching egg's texture once, at the rebirth's start, over TAMA's own art and its
shape's CLUT row. No new hook: `ov_icons` and `ov_random` (Phase B) do the writes.

**Tech Stack:** C++17 (content plugin, converter), Python 3.12 (`tools/test_content_check.py`, `tools/verify_eggs.py`).

**Spec:** `docs/superpowers/specs/2026-11-30-eggs-starters-design.md`, "Egg looks of their own (Phase C)" and "Phase C
amendments".

## Global Constraints

- `texture`: a 4-bit TIM, CLUT one row of 16 colours, image 96 x 80 px (24 x 80 halfwords). `icon`: a 4-bit TIM, CLUT
  one row of 16 colours, image 32 x 32 px (8 x 32 halfwords). Bytes past the image are ignored. Files only.
- VRAM: icon slot s (0-3, the egg's index mod 4, Task 3 ruling): pixels (576 + 8s, 336) 8 x 32, CLUT (608, 336 + s);
  sprite u 32s, v 80, cx 608, cy 336 + s; stock icons keep v 0, cx 0x80 (128). Texture: pixels (576, 256) 24 x 80, CLUT (128, 488 + shape).
- With no pack egg, or a pack egg with neither field, nothing is written to VRAM and the box draws as Phase B.
- Guarded hooks only; no new hook; THE INVARIANT; mods compatible with everything; no game data in the repo; silent
  game runs; GAME.md facts carry proof tags.
- `DW15_CONVERTER_VERSION` 6.

## Review Focus

- An egg box window mixing stock, plain pack and pack-with-icon eggs: each icon its own (the sprite's v and cx put back
  for stock icons). Pinned by `box` (the converted pack: four icon eggs next to stock ones when scrolled).
- A savestate loaded while the box is open: icons are rewritten every frame, so the slots come back. Pinned by design;
  `box` takes a screenshot after a scroll.
- A pack egg with an icon but no texture (and the reverse): each field alone works. Pinned by `test_content_check`
  (each accepted alone) and `looks` (texture only, on the test pack).
- A malformed TIM (wrong size, 8-bit, two CLUT rows, truncated): refused at load with the reason. Pinned by
  `test_content_check`.
- The field after the rebirth: the VRAM written belongs to TAMA and the menu scratch, so nothing on the field changes.
  Pinned by `looks`' screenshot back on the field.

---

### Task 1: The `texture` and `icon` fields, checked

**Files:**
- Modify: `content/content_icons.{h,cpp}` (a generic small-TIM check), `content/content_schema.cpp` (EGG fields),
  `content/content_registry.cpp` (check the two files), `docs/CONTENT.md` (the `egg` row)
- Test: `tools/test_content_check.py` (class `Egg`)

**Interfaces:**
- Produces: `std::string content_tim4_problem(const uint8_t* b, size_t n, uint32_t w_px, uint32_t h_px)` — "" or why
  (4-bit with a CLUT, one 16-colour row, image w x h px); `std::vector<uint8_t> content_file_head(const
  std::filesystem::path&, size_t max)`; `#define CONTENT_EGG_TEXTURE_TIM (8 + 12 + 32 + 12 + 96 * 80 / 2)` and
  `CONTENT_EGG_ICON_TIM (8 + 12 + 32 + 12 + 32 * 32 / 2)`.

- [ ] Tests (red): `test_texture_and_icon_accepted` (each alone and both), `test_texture_wrong_size_refused` ("its
  image is not 96 x 80 pixels"), `test_icon_two_clut_rows_refused`, `test_egg_texture_stock_key_refused`,
  `test_egg_icon_missing_file_refused`.
- [ ] Implement; the chart icon's check becomes `content_tim4_problem(b, n, 16, 16)`.
- [ ] Green; the suite; commit.

### Task 2: The converter writes 1.5's egg looks (v6)

**Files:** `content/dw15_convert.cpp`; test `tools/test_content_check.py` (`Dw15Convert`).

- [ ] Test (red): `test_egg_looks_written`: chicomon, leafmon, pabumon, jyarimon each have `[egg] texture = "egg_texture.tim"`
  and `icon = "egg_icon.tim"`, files of `CONTENT_EGG_TEXTURE_TIM` and `CONTENT_EGG_ICON_TIM` bytes that `content_check`
  accepts; the four palettes differ from each other; two runs give the same bytes.
- [ ] Implement: TAMA.TIM from 1.5's file table, checked (4-bit, CLUT 32 x 16, image 64 x 144 halfwords, else Fail);
  texture t >= 4, i = t - 4: palette = CLUT row i, colours 16-31; texture image = u 0-95, v 0-79; icon = the 28 x 32
  picture at u 28 (i mod 9), v 80 (112 when i > 8), centred in 32 x 32 (two transparent columns a side). Version 6.
- [ ] Green; commit.

### Task 3: The runtime draws them

**Files:** `content/content_egg.{h,cpp}`; test `tools/verify_eggs.py`.

- [ ] Tests (red): `box` gains: after the scroll to the last four, `vram_peek` slot 2 (leafmon) pixels and CLUT equal
  its `icon.tim`; a screenshot. New `looks`: the test pack's egg1 gets a texture (built by the test: a 96 x 80 4-bit
  TIM, a palette of its own), forced; once `egg_random` has moved, `vram_peek` (576, 256) and CLUT row (128, 490) equal
  it; a screenshot of the egg; back on the field (`to_field`) a screenshot.
- [ ] Implement: `content_egg_activate` reads each pack egg's two files (pixels and CLUT, host side); `ov_icons` writes
  and draws icon eggs from their slot, stock values put back for others; `ov_random`, after the pick, writes the
  picked pack egg's texture.
- [ ] Green; `stock`, `forced` again; commit.

### Task 4: Docs and the whole check

- [ ] GAME.md 8.8: TAMA.TIM's layout and 1.5's (proof tags); INTERNALS "Part 4 Phase C"; CONTENT.md converter line.
- [ ] Every `verify_eggs` mode, `verify_starters stock`, `verify_content model_partner`, collisions `--all`, the unit
  suite; final review on the most capable model; one fix wave.
