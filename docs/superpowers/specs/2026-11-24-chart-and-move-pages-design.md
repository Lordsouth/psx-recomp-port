# Part 2: the evolution chart and the move pages — design

Status: approved 2026-11-24. The owner delegated the decision ("make the best decision on my behalf"; aims: a
memorable experience for players, seamless modding), and the two improvements marked *Approval-time call* were added
then. Written 2026-11-24 from the owner's design conversation of that day. It is part 2 of
`docs/superpowers/specs/2026-11-22-moddable-digimon-design.md` (cited as "the spec"), whose sections 4 and 5, its
section 3 "raised flags" line and its section 13 "hide from lists" line this document makes concrete. The spec's
intent, goals, anti-goals and locked foundation still bind.

## Intent

Part 1 made Digimon addable from files, but a pack Digimon (and the Expanded Roster's 52) still has no place on the
evolution chart, cannot be taken off it, and always counts as "never raised". The move screen is one fixed grid. Part 2
gives every raisable Digimon a place on a chart that grows by pages, lets a pack hide a Digimon from it, records which
pack Digimon a save has raised, and turns the move screen into pages so new moves have somewhere to go later. The
owner's standing aim: "add new Digimon when needed without limitations and mod the game without limitations".

## Goals

1. **A chart with no fixed size.** Every raisable Digimon that is not hidden is on it: stock, roster (when on) and
   pack Digimon, over as many pages as they need.
2. **Hide from lists.** A pack can take any Digimon, stock included, off the chart without deleting it.
3. **Raised flags for pack Digimon,** per save, so the chart shows them once raised and the evolution choosers' raised
   rule sees them.
4. **A paged move screen,** built now and empty: page 2 appears only when there are more techniques than page 1 holds.
   Nothing real fills it until new moves exist (a later part). Owner's choice, 2026-11-24: "Build it empty now".
5. **Stock stays stock.** With no packs and the roster off, the chart and the move screen look and behave exactly like
   the stock game: one chart page, no page button, the stock move grid.

## Non-goals

- New learnable moves, moves from files, or any battle use of a page-2 move. They come with the later moves part.
- 1.5's own chart icons and 1.5's Digimon on the chart: they arrive with part 3's converter, as ordinary pack Digimon
  with `[chart] icon` files.
- Hiding from lists other than the chart and the Evolution Guide (Black Market goods, eggs, starters): each list honours
  `hidden` when its own part rebuilds it on the registry.
- Changing the stock chart's page-1 layout, its icons or its rules (only raised Digimon show an icon and open a detail).

## Anti-goals

- Any change to what a stock player sees with no packs and the roster off.
- A chart drawn with the host overlay the Evolution Guide uses: it must be the game's own 2D routines, so every
  renderer, widescreen and Smooth 60 FPS show it.
- A fixed cap coming back: a page count, a box table or a move-bit count a pack can run out of.
- Test-only fake moves reachable in a player's build.
- A save that loses a stock card's meaning: the stock learned-move bits and stock raised triggers stay where the card
  keeps them.

## Constraints (measured unless marked)

- **The stock chart** draws 62 fixed boxes from `EVO_CHART_BOXES` (posX, posY, u, v, clut), `i < 0x3E`
  (`dw_decomp/src/main/game_menu.c:3394`). It draws a box's icon only when `hasDigimonRaised(i + 1)` (`:3395`) and
  opens the detail box only for a raised one (`:1989`). The cursor moves over columns 0-2, 3-6 and 7+ with fixed x
  steps (`:1975-1986`, `:3381-3387`). The detail box is `renderEvoChartDetail` (`:3450`), which reads evolution paths.
  Part 1 retargeted the chart's nine path-reading sites to a stock-format copy in the arena for rows 0-127 (part 1
  plan, line 297) as a stop-gap until this part.
- **Raised flags:** `hasDigimonRaised` is `isTriggerSet(type + 0x200)` and `setDigimonRaised` sets it only for a type
  below 63 (`docs/GAME.md`, section on the choosers). The roster keeps its species' flags in triggers 717-799
  (`dw_roster_flags.c`). Part 1 treats a pack Digimon (slot values 180-254) as never raised (INTERNALS §9).
- **Learned moves** are two words, `PARTNER_ENTITY.learnedMoves[2]` (`include/dw/entity.h:113`), read by `hasMove`
  and written by `learnMove` (`src/main/utils2.c:311-331`). `learnMove` sets paired bits for 0x2C/0x30 and
  0x37/0x39: a stock quirk that stays. The move screen is a 7×8 grid of techniques 0-0x39 (`game_menu.c:3060-3239`).
- **1.5** (its README, lines 130-133): the chart has 4 pages, turned by moving the cursor below the last Baby box onto
  a page button and pressing X; the Tech screen has "a second page for new techniques". Its exact look and controls are
  measured in the game before building (Task 1 below), as the spec requires.
- **Under the 1.5 edition `dw.core` gives way** and the content plugin is inert (INTERNALS §3.6, lines ~998 and 1665),
  so 1.5 keeps its own chart and tech page until part 6 retires it. The replacements here are package-gated under
  `dw.core` like Part 1's overrides.
- **THE INVARIANT:** no guarded patch may land inside a function this part replaces. `check_mod_collisions.py` now
  enforces it for every shipped package; any existing patch inside the replaced chart and move-screen functions must
  be found and resolved, never allow-listed unless it is a wrap that calls the original, or a replacement that reads
  the patched site from guest memory and applies it (so the patch still takes effect, stock bytes give stock behaviour).
- Everything held at run time (raised set, learned-move bits beyond the stock two words, the chart's page and cursor)
  lives in guest memory (the Expansion arena), so savestates, rewind and netplay carry it (spec §13).

## Approaches

Decided in conversation (2026-11-24). The how was the builder's call except where marked.

- **The chart.** Picked: replace `renderEvoChartView`, `renderEvoChartDetail` and the chart part of `tickPlayerMenu`
  with native C, page 1 kept box for box as stock and further pages laid out automatically. Rejected: re-laying every
  Digimon on a new uniform grid (it changes the stock screen); enlarging the box table as 1.5 does (a fixed cap again).
- **The move screen.** Picked: replace `renderDigimonMovesSelected`, `renderDigimonMoveBox`, `equipMove`,
  `getEquippedSlot`, `hasMove` and `learnMove` with native C that pages over a move list. Hooking the stock grid cannot
  page, so there was no real alternative.
- **The second page** (owner's call): build it now, empty, rather than with the later moves part.
- **Testing page 2** (owner's call): test-only fake moves added through a debug command that exists only in test
  builds. Rejected: starting move folders now (half a feature, and it would fix a move file format before the moves
  part knows what it needs).

## Design

### 1. The chart

- **Page 1 is the stock chart:** the 62 stock boxes at their stock places with their stock icons, the same cursor
  steps, the same raised rule, the same detail box. A stock Digimon that is hidden leaves its box empty and not
  selectable, as an unraised one is.
- **Pages 2 and up** hold every other raisable Digimon that is not hidden: the roster's species when the roster is on,
  then pack Digimon in registry load order. They are grouped in the same level columns as page 1 (Baby, In-Training,
  Rookie, Champion, Ultimate) and fill as many pages as needed. "Raisable" means the Digimon has raise data (every pack
  Digimon does; the roster's 52 do).
- **Stock 63-65** (Panjyamon, Gigadramon, MetalEtemon) have raise data but no page-1 box. *Builder's call
  (2026-11-24, after the builder check):* with the roster on they are roster species. With it off they go on page 2
  only once the save has raised them (the Black Market sells two of them as partners). Their raised flag is then kept
  in the per-save raised set by key (section 3), never in their stock trigger band, which aliases Jijimon's
  announcements. So with no packs, the roster off and nothing raised past 62, there is still no page 2 (goal 5).
- **The page button** appears only when there is a page 2. Its place, look and control match 1.5's (measured in Task
  1); the spec's "shoulder buttons" line is superseded by what 1.5 actually does.
- **Icons:** unraised shows an empty box, as stock. Raised shows the stock icon (page 1), the folder's `[chart] icon`,
  or a generated fallback that is plainly a placeholder (for the roster's species, which have no chart icons, and for
  pack Digimon without one). The port never picks a donor's icon by itself.
- *Approval-time call:* **real icons for the roster's species.** 52 placeholders on a player's chart is a poor
  experience. Task 1 also looks on the stock disc for per-species small art the game already has (for example the
  card game's Digimon art, or battle or menu portraits). If it exists for a species, the port builds that species' 16×16
  chart icon from the player's own disc at launch, cached in the user's data folder and never shipped. The placeholder
  stays only for species with no such art. The placeholder itself carries the Digimon's name initials so it is still
  readable.
- **`[chart] icon = "stock:texture/<name>"`** (already published in CONTENT.md, read by nothing until now).
  *Builder's call:* it means that stock Digimon's chart icon, a modder's explicit choice. A name with no chart icon
  (above 62) gets the placeholder and a warning in the mod report, never a refusal, so no pack that loaded in Part 1
  is refused now.
- **The detail box** reads the Digimon's evolutions from the registry by key, for every page, and replaces the Part 1
  stop-gap copy for rows 0-127 as the stock chart's source. *Amended (final review M5):* what is removed is the
  chart's 6 sites retargeted to that copy (`renderEvoChartDetail` is excluded; `gen_content_core.py` lists its
  `EVO_PATHS_STOCK` 6 and `DIGIMON_DATA` 2); the arena's `EVO_PATHS_STOCK` copy
  itself stays, because `fill_wide_paths` builds the wide paths the native choosers read from it, and the detail box
  takes its stock edges from it. *Builder's calls:*
  - It shows every edge, including ones packs added to a stock Digimon (parity is promised only with no packs).
  - A Digimon with more than the stock box's 5 "from" or 6 "into" places pages inside the detail box with the same
    page control: no cut-off, no cap.
  - A hidden Digimon is left out of other Digimon's detail boxes too.
- **The Evolution Guide** leaves out hidden Digimon too.

### 2. Hide from lists

- `[chart] hidden = true` in a `digimon.toml`, and `chart.hidden` in an `[override."<key>"]` for stock and pack
  Digimon. The mod report stops listing `chart` as "not applied yet".
- A hidden Digimon is left off the chart and the Evolution Guide. It still exists for everything else: it evolves, is
  a partner, saves and loads, and scripts may name it.
- `docs/CONTENT.md` moves "hide from lists" from planned to built, saying which lists honour it today.

### 3. Raised flags for pack Digimon

- Stock (below 63) and roster flags keep their triggers, unchanged.
- A pack Digimon's flag is kept by key in a per-save raised set: in the arena at run time, written into the save's
  content-record entry (a new `raised` list of keys) and restored when that save loads. A new game starts empty.
- `setDigimonRaised` called for a slot value marks that slot's key; `hasDigimonRaised` for a slot value reads the set.
  Stock and roster results are unchanged, so the evolution choosers' raised rule gives the same answers for them.
- A key in a save's `raised` list whose pack is missing is kept in the record unchanged (it costs nothing and comes
  back with the pack); it never blocks the load.

### 4. The move pages

- **Page 1 is the stock grid,** exactly: techniques 0-0x39 at their stock places, the same equip flow.
- **A move list** feeds the screen: the stock techniques today; the moves part adds to it later. Page 2 and up appear
  only when the list holds more techniques than page 1, laid out the way 1.5's second page is (measured in Task 1),
  turned the way 1.5 turns it.
- **Learned moves:** bits 0-63 stay in `learnedMoves[2]`, with `learnMove`'s paired-bit quirk kept, so stock cards
  keep their meaning. Bits past that are a per-save set in the arena, written into the save's content-record entry by
  move key and restored on load.
- **Equipping a page-2 move** is refused in this part (no page-2 move has battle data yet); the moves part enables it.

### 5. Test-only fake moves

- A debug command adds a few fake techniques (name and icon only) to the move list. It is compiled only into test
  builds: release packaging (DEVELOPING.md §3) must not contain it, and the setup-package check proves its absence.
- With fake moves added, page 2 appears, pages turn, a fake move can be learned and shown, survives save and load, and
  cannot be equipped. With none, there is no page 2.

### 6. Modder visibility

*Approval-time call:* `content_check` and the in-game mod report print, for each Digimon, where it lands on the chart
(page and level column, or "hidden"), where its icon comes from (its file, a stock icon, disc art, or the
placeholder), and its raised-flag storage (stock trigger, roster trigger, or the per-save set). A modder sees the
result without launching the game. The `content new` template's example Digimon gains a complete `[chart]` table.

### 7. Parity and checks

- With no packs and the roster off, the chart and the move screen are compared against stock in the game: same frames
  for the chart's page and detail views and the move grid, same results from the harness for cursor, raised and
  learned state. The existing evolution and roster checks still pass.
- A `verify_*` mode for each goal: the chart with the roster and a test pack (pages, icons, fallback, detail, hidden),
  raised flags across save and load, and the fake-move pages across save and load.

### Task 1 (before any building): measure 1.5

In the game with `dw.1_5`, record 1.5's chart (pages, page button place and control, how a page looks) and its Tech
screen's second page (layout, how it is reached, how it turns). Write the result into `docs/GAME.md` with proof tags.
Pages 2+ of the chart and the move pages follow it. Also find which per-species small art the stock disc holds
(section 1's roster icons) and record where it lives and which species it covers.

## Left to the builder

- The exact layout rule for pages 2+ inside the level columns (box spacing, order within a column, when a column
  overflows to the next page), as long as page 1 is untouched and it follows 1.5's look.
- The fallback icon's look, as long as it reads as a placeholder.
- How the test-build gate is spelled (a compile definition set only for the debug build, or another mechanism the
  build already has), as long as release packaging provably lacks the command.
- The content-record format change for `raised` and the extra learned-move bits, following the record's own version
  rules.
- How the move list is represented internally, as long as the moves part can extend it without reworking the screen.
