# Developing

Building this from source, and producing the setup package players install.
If you only want to play, see [README.md](README.md).
For how the enhancements actually work — every mod, cheat and patch, with
the addresses and the reasoning — see [docs/INTERNALS.md](docs/INTERNALS.md).

## 1. Get the framework

This repo does not vendor the framework. Fetch it first:

```
bash tools/bootstrap.sh
```

That clones two things next to this repo:

* [Lordsouth/psxrecomp](https://github.com/Lordsouth/psxrecomp),
  branch `feat/dw15-mod`
* [Lordsouth/recomp-ui](https://github.com/Lordsouth/recomp-ui), branch
  `feat/dw15-mod` -- mstan/recomp-ui plus the Mods-page message for a toggle
  that turns other features off

The psxrecomp checkout is a **fork, and it has to be**. Upstream cannot build
this game at all: it rejects the executable outright, because the header's BSS
memfill overlaps the sector-rounded code tail. The fork carries that parser fix
plus ten others found while getting this port working — the SDL joystick-hint
ordering that keeps controllers alive through the launcher, a Windows `os.utime`
crash that killed every rebuild, a `Path.write_text` call that broke setup on
Python 3.8/3.9, the dllexport-on-redeclaration fix without which no overlay
compiles under clang, a frame-pacing guard for monitors where vsync does not
actually throttle, the GameShark cheat engine, and the widescreen plugin. The fork also pins the downloaded build toolchain to a fixed release tag and SHA-256 and no longer edits the user's PATH.

## 2. Build

```
cmake -S psxrecomp/recompiler -B psxrecomp/recompiler/build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build psxrecomp/recompiler/build
py -3.12 psxrecomp/psxrecomp_cli.py generate --config game.toml --project-root . --disc "<path to your .cue>"
cmake -S . -B build-release -G Ninja -DCMAKE_BUILD_TYPE=Release -DPSX_RECOMP_UI=ON -DRECOMP_UI_ENABLE_MODS=ON
cmake --build build-release --target psx-runtime
python tools/stage_overlay_toolchain.py build-release
```

`generate` reads your disc and emits ~1.8M lines of C (47 shards); the build
then compiles them. Expect 10–30 minutes the first time. Run `generate` again
after changing a `game.toml` hook list: a build from stale `generated/` lacks the
new hook (without the `getScript` entry hook, a ticked factory makes the stock
body read garbage DG table rows).

The last line puts `overlay_toolchain/` (embedded Python, TinyCC, the
recompiler) beside the exe, which is what the setup wizard's rebuild does for
players. Without it, overlays the static build did not cover stay interpreted.
`game.toml` deliberately has no `overlay_autocompile_cmd`: an explicit command
overrides this bundle, and the old `py -3.12` one failed on every machine
without exactly that interpreter.

Python 3.10 or newer. Some tools want `tomllib` (3.11+); without it they fall
back to `pip install tomli`.

## 3. Producing the setup package

This is what players install: a host exe **without** the generated game C, so it
carries no game code, plus the framework and tools. The player's own disc
produces the game on their machine.

Run it from Git Bash with the pinned toolchain on PATH and a **real** `python3`.
The stage step calls `python3`; on Windows that name is usually the Microsoft
Store stub, which fails with "Python was not found". Put a `python3` wrapper or a
real install first on PATH.

```
TOOLCHAIN="$(cygpath "$LOCALAPPDATA")/retcomm/toolchains/cmake-clang-v1/v1.0.14"
export PATH="$TOOLCHAIN/bin:$PATH"   # plus a directory holding a working python3

cmake -S . -B build-setup -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DPSX_RECOMP_UI=ON -DRECOMP_UI_ENABLE_MODS=ON \
  -DPSXRECOMP_FORCE_SETUP_HOST=ON -DPSX_SETUP_WIZARD=ON
cmake --build build-setup --target psx-runtime

psxrecomp/tools/package_setup_host.sh \
  --build-dir build-setup --artifact windows-x64 \
  --zip-prefix digimon-world \
  --exe-name Digimon_World_Recompiled \
  --display-name "Digimon World Recompiled" \
  --recompiler-build psxrecomp/recompiler/build \
  --runtime-bin "$TOOLCHAIN/x86_64-w64-mingw32/bin" \
  --project-file CMakeLists.txt --project-file game.toml --project-file VERSION \
  --project-file codegen_setup.c --project-file codegen_setup.h \
  --project-file dw_ws_backdrop.c --project-file dw_ws_camera.c \
  --project-file dw_ws_sliver.c --project-file dw_ws_world.c \
  --project-file dw_ws_weather.c --project-file dw_roster_flags.c \
  --project-file dw_roster.c --project-file dw_roster_data.inc \
  --project-file content/dw_content_layout.inc --project-file dw_content.cpp --project-file dw_hook_count.h \
  --project-file content/content_assets.cpp --project-file content/content_assets.h \
  --project-file content/content_chart.cpp --project-file content/content_chart.h \
  --project-file content/content_icons.cpp --project-file content/content_icons.h \
  --project-file dw_chart.cpp --project-file dw_guest.h \
  --project-file dw_moves.cpp --project-file dw_moves.h \
  --project-file content/content_schema.cpp --project-file content/content_schema.h \
  --project-file content/content_registry.cpp --project-file content/content_registry.h \
  --project-file content/content_record.cpp --project-file content/content_record.h \
  --project-file content/content_saves.cpp --project-file content/content_saves.h \
  --project-file content/content_slots.cpp --project-file content/content_slots.h \
  --project-file content/content_stock.cpp --project-file content/content_stock.h \
  --project-file content/content_text.cpp --project-file content/content_text.h \
  --project-file content/content_check.cpp --project-file content/content_disc.cpp \
  --project-file content/content_finisher.cpp --project-file content/content_finisher.h \
  --project-file content/content_move_lend.cpp --project-file content/content_move_lend.h \
  --project-file content/content_voice.cpp --project-file content/content_voice.h \
  --project-file content/content_starter.cpp --project-file content/content_starter.h \
  --project-file content/content_egg.cpp --project-file content/content_egg.h \
  --project-file content/content_effects.cpp --project-file content/content_effects.h \
  --project-file content/content_items.cpp --project-file content/content_items.h \
  --project-file content/content_moves.cpp --project-file content/content_moves.h \
  --project-file content/content_stock_names.inc \
  --project-file content/dw15_convert.cpp --project-file content/dw15_convert.h \
  --project-file content/dw15_prepare.cpp \
  --project-file content/dw15_saves.cpp --project-file content/dw15_saves.h \
  --project-file dw_roster_saves.c --project-file dw_roster_saves.inc \
  --project-file dw_evolution.c --project-file dw_evolution.h \
  --project-file dw_evoguide.c --project-file dw_smooth60.c --project-file dw_buttons.c \
  --project-file dw_cheats.c --project-file dw_cheats_data.inc \
  --project-file content/content_services.cpp --project-file content/content_services.h \
  --project-file content/content_services.inc \
  --project-file content/content_flags.cpp --project-file content/content_flags.h \
  --project-file content/content_maps.cpp --project-file content/content_maps.h \
  --project-file content/content_mapscript.cpp --project-file content/content_mapscript.h \
  --project-file dw_house.cpp --project-file dw_house_sections.inc \
  --project-file README.md --project-file DISC.md --project-file cheats.txt \
  --project-file DEVELOPING.md \
  --project-file CHANGELOG.md \
  --project-dir seeds --project-dir mods --project-dir tools --project-dir docs
```

`--runtime-bin` is only a search directory for MinGW runtime DLLs. The host exe and
the emitters import system DLLs only (checked with `llvm-objdump -p`, on this tree
and on the 0.6.0 release), so nothing is staged from it and the 0.6.0 zip has no DLL
beside the exe; any existing directory works. `mods/`, including the build's
`mods/bundled`, is staged by default. The packager rewrites `VERSION` in the
worktree (line endings only): `git checkout VERSION` afterwards.

`PSXRECOMP_FORCE_SETUP_HOST` is what keeps game code out: the host links without
the generated C (~17 MB, against ~29 MB for the full product).

The packager uses the `zip` binary when there is one and falls back to Python
otherwise, so stock Git Bash without the `zip` package is fine. It says which it
used. That fallback exists because a hand-built archive once shipped without
directory records and a player could not extract it.

### Check the staged tree before archiving

`--project-dir mods` sweeps in **everything** under `mods/preloaded/packages`, including
generated manifests that embed another project's bytes and must never be
redistributed. The framework working tree can also carry stray `.mcd` memory
cards holding real saves. Both were present the first time this was packaged.

Before archiving, confirm the staged tree has no game executable, no disc image,
no `generated/*.c` and no BIOS dump. The four `.mcd` files under
`psxrecomp/runtime/tests` are the framework's test fixtures and ship (they did in
0.6.0; the packager only purges `.mcd` at the psxrecomp root); any other `.mcd` is
a defect. The only `.bin` should be
`psxrecomp/bios/openbios.bin`, which is open source. Delete `tools/__pycache__`
first, or the packager carries your local bytecode along. `--project-dir docs`
takes untracked files too: move any local note that isn't for players out of
`docs/` while packaging (0.8.0 shipped one by mistake).

`--project-dir mods` also carries
`mods/preloaded/packages/dw.dw15digimon/1.0.0/assets/digimon_world_1_5_test1.bps`, the Digimon
World 1.5 patch. It ships on purpose: it is the mod author's own file, holds
only 1.5's changes, and is read at run time by the 1.5 Digimon toggle's converter
(under a hidden, never-ticked feature, so it never patches the played disc). Beside it,
`licenses/` carries the SIL OFL texts for the Ark Pixel and Cubic 11 glyphs the
patch contains, which the OFL requires to travel with them. It also carries
`mods/preloaded/packages/dw.newmaps/1.0.0/glade-pack/` (`pack.toml` and the map folder `maps/glade/`), the
Hidden Glade: this project's own map and art (`tools/gen_newmap.py`, from
`art/newmaps/glade.png`), with no game art or data in them, as are the Abandoned Factory's and the
Black Market's map files (`afac*`, `bm*`, `tools/gen_factory.py`, `gen_market.py`), and
`mods/preloaded/packages/dw.moves/1.0.0/moves-pack/` (`pack.toml`, 12 `moves/<name>/move.toml`, and 12
`items/<name>_disk/` with `item.toml` and `icon.tim`), the port's own moves: stock keys, power/mp/learn of this
project's own, effect numbers copied from the stock move row (ruling P4), and synthetic icons (`tools/gen_moves.py`).
Those 83 files (`MOD_PAYLOADS` in `tools/verify_setup_package.py`) are the only non-manifest files
allowed under `mods/preloaded/packages`; the third gate below fails on anything else there,
on a changed hash, or on one missing.

### Test-only debug verbs (`DW_TEST_HOOKS`)

`-DDW_TEST_HOOKS=ON` compiles in debug verbs that only tests use. Among them (the map verbs are in
docs/CONTENT.md, Maps):
`content move test add <key> <name>` adds a fake technique (name and icon only, no battle data) to the Tech
screen's move list, so its pages 2+ can be driven (`tools/verify_moves.py --mode pages`).
`content move teach <key>` sets a loaded pack move learned (queued; its index in `content slot log`;
`tools/verify_moves.py --mode equip`, `evolve_clears`), as battle learning, a `teach` item or a map script's `teach`
does (docs/CONTENT.md "Moves", Ways to learn).
`content select test <package> <feature> <0|1>` ticks a feature in the selection as the launcher does and saves
`mods/state.toml` (`tools/dw15_verify_toggle.py`).
`content item give <key> <count>` binds a pack item and puts it in the bag by giveItem's rule (queued; its result in
`content slot log`; `tools/verify_items.py` give, release, keeper, sell, save_strip, and `tools/verify_item_effects.py`,
which gives every item it uses this way). `content item icon <key|stock>`
loads a pack item's icon, or ITEM.TIM's own words, into the VRAM cell pack icons are drawn through
(`verify_items.py icon`). `content map test-script <key> [<token>...]` serves a loaded pack screen a hand-assembled
script in place of its script.txt, assembled at each serve from its tokens: a hex run is bytes as written,
`flag:<name>` the pack flag's call id (u16), `item:<key>` the item's value (u8; a pack item bound then); no tokens
clears it; a flag the screen's pack does not have, or a hex run that is not whole bytes, is refused and nothing is
kept. It is how a script op is tried in the game before the compiler emits it (Part 8 Phase C's chests: the task's
step 0 probe). `content shop open` prints pstat 46 and, with a pack screen's shop open, each good's value, its arena
price word and the registry's own price for it (`tools/verify_maps.py shop`). The option is OFF by default and must stay off in anything shipped: build the debug build with it on
(`cmake -S . -B build-debug -DDW_TEST_HOOKS=ON`), never `build-setup` or a release. `tools/verify_setup_package.py`
fails a package whose `.exe` or `.dll` holds the text of `move test add`, `select test`, `item give <key>` or
`item icon <key|stock>`, or `dw_move_add_test`.

### The map tool and the example pack

`tools/mapmaker.py` (`build`, `check`, `guide`) makes a pack screen's four files from a layout file; docs/CONTENT.md
("Building a screen") is its manual. It needs numpy, Pillow and OpenCV, and no image model. Its offline tests are
`python tools/test_mapmaker.py` (about 50 s), on the made-up fixture `tools/testdata/mapmaker/layout.toml`.

`examples/maps/` is the public example: `layout.toml` and the pack `example.workshop/`, whose `screen.map` and
`screen.tfs` are mapmaker's own procedural output (no game data) and are committed, so the folder installs as it is.
Its README says how to play and rebuild it. After a change to mapmaker, `newmap_engine.py` or `newmap_circuit.py`,
rebuild it with the README's command (it keeps `map.toml` and `script.txt`): `git status` shows whether the pair
changed, and `content_check check examples/maps` must still print `0 problem(s)`. The cog's `icon.tim` is a synthetic
16 x 16 icon, the one shape `tools/check_tracked_assets.py` allows in an example pack's item folder, as in the test
pack's. The setup package command above stages `docs/` but not `examples/`: the example is in the source tree only.

The game modes of Part 8 Phase C are in `tools/verify_maps.py` (its docstring says what each one checks), all on a
`DW_TEST_HOOKS` build with `--seed` and an absolute `--build`: `chest`, `pickup`, `ops`, `music` and `shop` serve
`packs/dw.test` screens with a port map's built pair copied in at test time; `mapmaker` builds its fixture at test
time and walks through it; `example` installs `examples/maps/example.workshop` as committed, with the Hidden Glade,
the Abandoned Factory and the Black Market on, and plays it through (both doors on the village, the chests, the
pickup, the keeper's choice and shop, the exit).

### When a test run dies

`Dead(...)` from `tools/dwdbg.py` says that the socket closed. It does not say that the game died. Three causes
seen so far [run 2026-12-03]:

- **The game is alive and the reply was cut off.** The debug server sends a reply in 1 MB chunks, with a 2 s
  timeout per chunk and 15 s in all (`send_all_blocking`). A client that reads more slowly gets
  `connection closed mid-object`. While it sends, the emulator waits on `s_io_mutex` and stops. Keep replies
  small: pass `count` (and `addr`) to every `*_dump` verb. `verify_starters stock` used to pull the whole
  `rtrace_dump` ring, 21 MB.
- **The starvation watchdog exited the game: code 2.** The game.log line reads `starvation_watchdog: N us
  without heartbeat`, and `<build>/psx_last_run_report.json` says `exit_origin: starvation_watchdog`. Until
  psxrecomp `e4d09d49` (branch `fix/watchdog-suspend`) a laptop sleep did this: the clock counts Modern
  Standby, so the first check after the wake saw the whole sleep. Compare the System log's Kernel-Power
  506/507 events with the report's time. A 6 s `NtSuspendProcess` reproduces it.
- **A real crash**: the runtime's own exception handler writes the report with `reason: "seh"` and ends the
  process with the exception code (`psxrecomp/runtime/src/crash_trace.c`, `psx_seh_handler`; not seen in a run yet).

`Run.finish` prints the exit code and the log tail when the game itself exited, before `Run` deletes the log on
the next run of that name. `PSX_FREEZE_DUMP_MAX=N` in the environment lets the runtime write up to N freeze dumps
(`psx_freeze_dump_*.json`, about 60 MB each, in the build folder) when frames stop for 2 s. Their `main_stack`
shows where the emulation thread is waiting; symbolize the game's frames with
`llvm-symbolizer --obj=<exe>` at 0x140000000 + rva.

## Notes on the configuration

`text_size` is forced to `0xA4000` in `game.toml`. The header's own value runs
past the start of the BSS memfill, and bounding the sweep below it keeps the
analysis clean.

Widescreen ships in **native-wide** (`native_wide = true`), not squash. Squash
compresses a wider field of view into the 320-wide framebuffer and presents it
stretched, which is what made menus and the HUD look wrong through 0.3.1.
Native-wide renders into a genuinely wider framebuffer (320 -> 426 at 16:9) and
presents 1:1, so nothing is stretched.

The defects that had to be fixed live in `dw_ws_backdrop.c` (fade plate, parked
HUD, the clock and the field gauges as single widgets, the battle bars' slide
table), `dw_ws_camera.c` (both camera clamps, the tile-ladder shift, the
load-time nudge) and `dw_ws_sliver.c` (the fifth backdrop column, uploaded to a
VRAM sliver when the four-column ring falls short) as hooks on the game's own
functions; none of them is a code patch. Do NOT enable `nw_hud_corners` -- it
was tested here and shifts world polygons.

They were measured and recorded in a `research/` archive that is now lost. **That
archive sat outside this repository and was not packaged, and it cannot be found.**
Its citations were removed on 2026-11-14, so these measurements are unproven until
they are re-checked.

**16:9, 16:10 and 21:9 are offered**, via a game-owned copy of the framework's
widescreen manifest under `mods/preloaded/packages/psx.enhancement.widescreen`. 21:9 asks
for 120 px of reveal per side, more than the tile ring holds, so it draws the
backdrop from the room's tile file instead, and the 36 rooms narrower than the
view fill their bars with mirrored edge art (`dw_ws_sliver.c`). If the framework's builtin manifest
version is ever bumped past 1.0.0 that override stops applying silently, since
the loader takes the highest semver -- check the staged manifest, not the source
one.

**Two traps when adding a hook here**, both of which have cost a release:

* A `mod_function_entry_funcs` address must be a function START as the
  recompiler discovered it. `renderGameClock`'s symbol is 0x800DD2A4 but its
  recompiled body begins at 0x800DD2A8, because a gp-relative load was hoisted
  above the prologue. A hook on the symbol is emitted nowhere and never fires,
  with no warning. Check with
  `grep "func_<addr>(CPUState" generated/*.c` before relying on one.
* **Nothing below 0x80090800 is statically recompiled**, so no overlay address
  can carry a hook at all. Reach overlay behaviour through data it reads (the
  battle bars' slide table) or through a main-executable function it calls.

To re-measure coverage after any change here, use a walking sweep, never
arrival frames:

```bash
py -3.12 tools/ws_sweep.py --port 4390 --maps 1,2,5,12 --steps 30
```

It is aspect-agnostic: it reads the reveal from the running game and the
geometry from the frames, so the same command verifies 16:10.

`geometry_correction` stays off: it is framework-withdrawn and measured at 0.2%
coverage here, so it buys nothing.

`[controller] default_mode = "digital"` matters more than it looks. This game
only reads the digital pad response; in analog mode every button is dead.

Overlays are captured and background-compiled to native DLLs via
`[runtime] overlay_autocompile_cmd`, pinned to `py -3.12` because a bare `py -3`
may resolve to a Python without `tomllib`. Without a compiler on PATH the game
still runs correctly — overlay code just stays in the interpreter.

## Mod manifests

`tools/gen_*.py` regenerate the manifests under `mods/preloaded/packages/`, reading every
guard byte from **this project's own extracted executable**. Regenerate rather
than hand-editing, and never copy a manifest between builds of different
executables — the tables are not interchangeable. `gen_newmap.py` also reads the
disc image for its guards, and writes the Hidden Glade's two payloads: when they
change, update their hashes in `MOD_PAYLOADS` in `tools/verify_setup_package.py`,
and rebuild before testing: the game runs the copy staged into `mods/bundled`.

Two failure modes worth knowing, both of which cost hours here:

* A `[[package]]` block in `mods/state.toml` needs an explicit `enabled = true`.
  It defaults to **false**, and a package without it is silently ignored.
* An invalid manifest is dropped **silently** — the package simply never
  applies, with nothing logged. Unescaped quotes in a description are enough to
  do it. `python -c "import tomllib; tomllib.load(open(path,'rb'))"` catches it.

### Trigger ids: run this whenever a guard bound changes

```bash
py -3.12 tools/scan_trigger_ids.py <DG.SCN> <MAPHEAD.SCN>
```

Trigger flags live in `ScriptState.triggers[100]` and are memcpy'd to the
memory card, so an id a mod writes that a disc script also uses is a
save-persistent bug in both directions. The roster shipped one from 0.3.0 to
0.3.3: widening `setDigimonRaised`'s bound put the new species' flags straight
onto the "Jijimon announced X joined the city" family, so raising a new Digimon
ate a story scene and watching that scene biased the evolution chooser.

The tool decodes the shipped bytecode rather than pattern-matching, and reports
every id the scripts touch against the bands a guard change opens up. Extract
the two script files with
`tools/extract_disc_file.py --path /SCN/DG.SCN`. Never widen a
trigger-writing bound without running it: the id space directly above a vanilla
range is exactly where the game put the next family.

### Run all four gates before every release

```bash
py -3.12 tools/check_mod_collisions.py
```

```bash
py -3.12 tools/verify_disc_patches.py
```

```bash
py -3.12 tools/verify_setup_package.py dist/digimon-world-<version>-windows-x64.zip
```

```bash
py -3.12 tools/gen_cheats_mod.py --check
```

The first catches two co-enablable features writing the same byte differently —
a single collision makes the runtime discard the **entire** mod plan, so one
missed overlap costs every mod including widescreen.

The second checks something the runtime will not tell you until it is too late:
`disc_user` expected-bytes are verified lazily, when the containing sector is
first read. A bad offset boots fine, menus fine, and only fails when a player
reaches the content — at which point *every* disc patch in the plan is disabled,
not just the bad one. See `docs/INTERNALS.md` §7.3.

The third answers the question nothing else in this process asked: **can the
package a player downloads actually be compiled?** It resolves every quoted
`#include` in the staged framework against the package's own contents, and with
`--build` it configures and compiles the recompiler from the staged tree.

That check exists because **0.1.6, 0.2.0 and 0.3.0 all shipped unbuildable**.
The packager staged the framework with `--exclude 'generated'`; a bare name
matches at every depth, so besides dropping `psxrecomp/generated/` (recompiled
OpenBIOS C, correctly excluded) it also dropped
`recompiler/lib/rabbitizer/include/generated/` — 21 headers that are
checked-in *source*. Every player's build died on the very first file with
`fatal error: 'generated/InstrId_enum.h' file not found`, and the launcher
showed only "psxrecomp generate failed (exit 1)". Three releases went out
before a player reported it, because the release process looked at the package
as a file list and never as a compiler sees it. The exclusion is now anchored
(`--exclude '/generated'`) and this gate is what keeps it that way; it passes
on 0.1.5 and fails on 0.1.6, 0.2.0 and 0.3.0.

The fourth keeps the cheat mod honest. `dw.vanilla.cheats` turns every cheat
in `cheats.txt` into a launcher toggle, and its manifest is **generated** from
that file by `tools/gen_cheats_mod.py` -- deliberately carrying names and no
codes, so it cannot disagree with the file about an address. What it can do is
go stale: rename or delete a cheat and the option still exists, pointing at a
name nothing matches. `--check` fails on exactly that. Regenerate with the same
tool and no flag, then commit both `mods/preloaded/packages/dw.vanilla.cheats/` and
`dw_cheats_data.inc`.

The first two are also worth running after regenerating any manifest, not only
at release time — they are seconds each. So is the header half of the third;
only `--build` is slow.

## Licence

The psxrecomp framework is PolyForm Noncommercial. This project ships no game
content — only configuration, tools, mod manifests and our own map files.
