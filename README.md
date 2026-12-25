# Digimon World — Recompiled

**Digimon World** running natively on your PC. Not an emulator: the game's code
is translated into a real Windows program, so you get widescreen, sharp
high-resolution rendering, save states, rewind, and a mod menu.

### Getting it

Check the [Releases](https://github.com/Lordsouth/psx-recomp-port/releases)
page for a setup package (`digimon-world-*-windows-x64.zip`). If none is attached,
build one yourself — see [DEVELOPING.md](DEVELOPING.md).

Either way there is **no playable download**: the port is generated from your
own disc, on your machine. The game itself is never distributed here. The one
optional extra, the [HD Backdrops](#hd-backdrops-optional-download) art pack, is
a separate download.

---

## Before you start

**A Windows PC.** 64-bit.

**Python 3.** If you don't have it: [python.org/downloads](https://www.python.org/downloads/).
Run the installer and **tick "Add Python to PATH"** on the first screen — this
matters, the setup won't find it otherwise.

**Your own copy of the game**, as a `.bin` + `.cue` pair on your PC. Nothing
here includes game data. See [DISC.md](DISC.md) for the exact
version and how to check yours is right.

---

## Installing

These steps assume you have the **setup package**
(`digimon-world-*-windows-x64.zip`) from Releases, or one you built yourself per
[DEVELOPING.md](DEVELOPING.md). It contains no game data either way.

**1. Extract the zip.** Right-click → Extract All. Put it somewhere you'll keep
it, like `C:\Games\Digimon World`. Don't run it from inside the zip.

**2. Run `Digimon_World_Recompiled.exe`.**

Windows may warn you the app is unrecognised. Click **More info** →
**Run anyway**. That warning appears for any program without a paid
code-signing certificate.

**3. Follow the first-run setup.**

It will offer to download build tools (about 100 MB). Leave the box ticked and
click **Next**.

**4. Point it at your game.** Click **Browse Disc** and select your **`.cue`**
file — the small one, not the big `.bin`.

**5. Wait.** It now builds your copy of the game. **This takes 10–30 minutes**
depending on your PC, and it only ever happens once. It's normal for it to look
busy or briefly unresponsive.

**6. Press PLAY.** Every future launch skips all of the above and starts in
seconds.

**Updating.** Extract the new zip over your game folder and run
`Digimon_World_Recompiled.exe`. From 0.8.1 on, it sees the game was built by an
earlier version and opens setup at **Generate & rebuild**: point it at your
`.cue` if asked and wait the 10–30 minutes again. Your memory cards and settings
stay in the folder. Coming from 0.8.0 or earlier? Run the new
`Digimon_World_Recompiled.exe` in the folder itself, not a shortcut to
`build-release\Digimon_World_Recompiled.exe`: the old game there doesn't check.

---

## Why does it have to build?

Because that is what keeps this above board. The download contains none of the
game's data. The build step reads *your* disc on *your* PC and produces your own
personal copy. Nothing game-related is distributed to you, which is exactly why
you have to supply the disc yourself.

---

## Playing

**Saving works like the original.** You can only save by **sleeping**. Your
partner needs the ZZZ bubble over its head — then open the menu and choose
Sleep. The option is greyed out at any other time. There is no save point, and
no save option in the menu otherwise. (The **Save Anywhere** mod changes that.)

**Controller:** plug it in before launching. In the launcher, leave the Player 1
toggle on **D-Pad**. If you switch it to Analog, **every button stops working** —
this game only understands the digital controller, and that is not a bug in the
port.

**Battle Mode** (two players, two memory cards) needs a second controller: assign
one to **Player 2** in the launcher. Register a partner at Jijimon's Save Machine
first. Digimon from the Expanded Roster can be registered too.

**Keyboard:** Enter = Start, X = Cross, S = Circle, A = Triangle, Z = Square,
arrow keys = D-Pad. Rebind them in the launcher's Controls page.

**Handy keys:** `F7` save state, `F8` rewind (turn **Rewind** on in Mods first), `Alt+Enter` fullscreen.

Save states and rewind capture the game **as modded**. If you take a state with
mods on, load it with the same mods on. Ordinary memory-card saves are the ones
to keep for the long term.

---

## Mods

Click **Mods** in the launcher. Everything is off by default — including widescreen from 0.1.7 on — except the five fixes for bugs in the original game, which only stop freezes and lost progress; tick what you want.

| Mod | What it does |
|---|---|
| **1.5 Digimon** | Tick "1.5 Digimon (built from your disc)" under Roster: the 42 new Digimon of Capablemite's Digimon World 1.5 join the original game, built on your machine from your own disc. Your saves from the retired Digimon World 1.5 carry over — see below |
| **Hidden Glade** | A new map to explore: a quiet forest glade with a pond, painted for this port, and a secret fight, with a new exit in Native Forest — see below |
| **Abandoned Factory** | A second new map: four screens of an old factory, entered through a new gap on Gear Savanna, with machine Digimon, two floor guardians and Machinedramon, who pays a one-time reward with a rare Tech Disk in it |
| **Black Market** | MetalEtemon's hideout, four screens dug into a server vault past a rock fall at the bottom of Great Canyon, guarded by thugs. Beat him and he sets up in a back room behind the Secret Item Shop (it opens once Numemon, Devimon, Mamemon or Mojyamon lives in File City), where he sells your partner an evolution to any Digimon of the next stage, for bits and items. Beating him the first time pays a one-time haul with a rare Tech Disk in it, and the back room keeps a shelf of Tech Disks |
| **The port's own moves** | Twelve techniques the original game never had, made for this port, with a Tech Disk for each. Nothing to tick: they come with the Hidden Glade, the Abandoned Factory or the Black Market, and the game is untouched without them. Nine disks are sold on a shelf in the Black Market's back room (3,000 to 9,000 bits), three come only in the three hard fights' one-time hauls, and the factory's machines fight with Arc Cannon and Pulse Driver, so your partner can learn those in battle too. A disk teaches any partner that can learn its move; learned moves go on the Tech screen's page 2. The three haul disks can't be bought or won again and the Item Keeper won't take them, and like any bag item one can be lost in a defeat: use it soon, or keep it knowingly |
| **Expanded Roster** | **Adds 52 Digimon.** Machinedramon fills the game's one unused slot; the other 51 — Tentomon, Myotismon, Guardromon, Gigadramon, Panjyamon, BlueMeramon, Otamamon, Gotsumon and more — are finished Digimon that were on the disc all along as enemies only. All of them become partners you can genuinely raise and evolve into — see below |
| **Trainer** | Fifteen independent toggles: never hungry, tired, sick or dead; no lifespan loss; plus the Training group below |
| **Perfect Training** | Every training session pays the jackpot rate. The slot minigame secretly grades your reels into a reward multiplier, from 0.5x for a miss up to 10x for triple sevens — this makes every spin pay the top rate |
| **Lucky Reels** | The gentler version: the slot machine always tries to help you find the sevens, so the reels really do land on jackpots and you still stop them yourself |
| **Training Multiplier** | Multiply everything training awards, 2x to 10x |
| **Guaranteed Item Drops** | Every Digimon you defeat drops its item |
| **Quality of Life** | Make your partner live longer than the stock 15 in-game days; slow the world clock so hunger, tiredness and ageing all relax together |
| **Save Anywhere** | Save from the field menu without going to sleep: pick Sleep while your partner is not sleepy and the game's own save prompt opens. No time passes and nothing about your partner changes |
| **Text Speed** | Dialogue without the wait. Fast draws each page at once; Instant also opens the box without its zoom-in. The text itself is unchanged |
| **Run Speed** | Your tamer runs 1.5x or 2x faster in the field. Walls, doors, exits and talking work as normal; your partner catches up when you stop |
| **Battle End Freeze Fix** | **On by default.** Fixes a freeze in the original game: a battle hung on its results when the win lifted Brains past 700, 800, 900 or 999, losing everything since your last save |
| **Jukebox Freeze Fix**, **Lost Techniques Fix**, **Sleep Healing Fix**, **Evolution Item Fix** | **On by default.** Four more fixes for the original game: the jukebox freezing on a long song title; losing all lives erasing up to 16 extra techniques; a long sleep leaving very high HP or MP negative; an evolution item stopping later evolutions from raising stats until a reset |
| **Evolution Guide** | An on-screen panel (`F2`, or Select+L3 on a controller) listing what your partner can evolve into and its live progress toward each: care mistakes, weight, stats, the bonus condition, and which one the game would pick now. Off by default: it is a spoiler. Needs the OpenGL renderer |
| **Gameplay** | Better odds of learning techniques in battle; lower the stat requirements for evolutions |
| **Widescreen** | 16:9, 16:10 or 21:9. The wider view is rendered at full width and shown 1:1, so nothing is stretched — menus, text boxes and the HUD keep their original shapes, and the extra width is real extra view on both sides. Two rough edges remain, listed under Mods below |
| **Smooth 60 FPS** | The game draws at 20 frames per second; this draws two extra frames between each of its own, in the field and in battle, so the camera, Digimon, scenery and effects move smoothly, and so do text boxes and menus opening and closing, the battle command menu, the battle's opening and results, and the evolution scene. Tournaments and VS battles stay at the original rate. The game itself still runs at its own speed, with no added input delay. 60 or Match display. Needs the OpenGL renderer |
| **Steam Deck Buttons** | Menus, text boxes and the battle finisher prompt show A, B, X and Y instead of Cross, Circle, Square and Triangle, for the Steam Deck and Xbox-style controllers. Only the pictures change. Off by default |
| **HD Texture Packs** | Loads replacement art. With the free **HD Backdrops** download, every background is redrawn at 4x — see [HD Backdrops](#hd-backdrops-optional-download) |
| **Rewind** | Step back in time: press `F8` (or Select+R3 on a controller), pick a moment from the strip of pictures with Left/Right, and press Cross to carry on from there. Keeps about the last 12 seconds by default; a bigger buffer reaches further back. Off by default because the history lives in memory, about 185 MB at the default size |
| **Cheats** | All 57 GameShark-style codes as toggles, grouped by what they affect — infinite HP, freeze the clock, max stats, every card and item, and more. Off by default; while it is off, `cheats.txt` decides instead |
| **Fast Loading** | Shorter loads. **Off by default and best left off on this game** -- it speeds up real time whenever it thinks a load is happening, and on Digimon World it stays engaged, running the whole game at 4x. |

Turning a mod off restores the original game exactly — every change is a guarded
patch, nothing is permanent. A save made with **Expanded Roster** on also loads
with it off: the card stands a classic Digimon of the same level in for a new one,
and turning the mod back on brings your partner back (see below). One thing a save
can carry across: if you raised one of the new Digimon on 0.3.3 or earlier, the
flags that recorded it stay set. That breaks nothing.

### 1.5 Digimon

**Digimon World 1.5** was Capablemite's fan mod, Test Build 1.3.1: Digimon from
*Adventure 02* and *Tamers* on File Island, four new partner lines, new eggs,
new special attacks. The port no longer runs it as a game of its own. What it
keeps is its Digimon: tick **"1.5 Digimon (built from your disc)"** (Roster) and
its 42 new Digimon join the original game beside every other mod. You do not
need a patched disc. Keep using your normal one; the launcher builds them from
it and from the patch the app ships, each time you play, and your disc file is
never changed.

* **Your 1.5 saves carry over.** Start the game with the toggle ticked and each
  save on your 1.5 cards (`saves/dw15/`) is copied into a free slot of your
  normal card, with your partner, items, story and raised Digimon. Your 1.5 cards
  stay as they are, and `saves/dw15/conversion-report.txt` lists anything that
  could not come along.
* **If you used the old Digimon World 1.5 mod,** the first start after the update
  ticks the toggle for you, once, and says so on screen; the full message is in
  `mods/dw15-retired.txt`. Your 1.5 saves appear from the second start, the next
  one after that message. Untick it afterwards and it stays off.
* **Every other mod works with it**, Expanded Roster, Hidden Glade, the Abandoned
  Factory and the rest, on the original game.
* Report 1.5's own bugs to its author on the
  [Digimon World 1.5 Discord](https://discord.gg/kPwvkk6dV); report anything
  that only happens in this port here.

### Hidden Glade

![Hidden Glade: a forest clearing with a pond, a stump, a log and a dirt path](docs/images/hidden_glade.jpg)

![The glade at day, dusk and night](docs/images/hidden_glade_times.jpg)

*The glade's own backdrop, in the game's day, dusk and night lighting.*

A map the original game never had, with a secret fight at the end of its dirt
path. Its art, walkable ground and bushes you can walk behind are all this port's
own; no game data is in the mod.

* **How to get there:** go to the Native Forest screen where Palmon waits, and
  walk north through the gap in the bushes at the top right. The path at the
  bottom of the glade brings you back.
* **The secret fight** is hard: bring a fully grown, well-trained partner and
  strong healing items. It starts only when you press confirm next to it, you can
  run, and losing costs what any lost battle costs. Win or lose, it is back on your
  next visit.
* **Your saves are safe.** Saving works as usual, but a save made inside the
  glade resumes just outside it, in Native Forest. No memory card ever depends
  on the mod, so you can turn it off at any time. Savestates stay with the mod
  settings they were made under, as they do for Expanded Roster.
* **It needs the exact disc image** listed in [DISC.md](DISC.md). With any other
  image the game will not start while it is ticked: untick it to get back in.
* **Beating the secret fight for the first time pays a big haul**, once: five of
  each stat chip, five Sup.recovery, five Sup.restore, the Bramble Disk (it teaches
  Bramble Snare) and 60,000 bits. Without bag room it pays nothing and says how many
  slots to free; the haul waits for your next win. A save that took the haul before
  the disk was in it finds the disk waiting on its next visit.
* It is small for now: it has no other Digimon.

### What is still rough in Widescreen

Worth knowing before you turn it on, so nothing looks like a fault in your copy:

* For about a second after a wild battle the picture drops back to 4:3 before
  widening again.
* A few interiors were only ever built as far as the original camera could see,
  so their edges can be dark. That is missing scenery on the disc, not a
  rendering fault, and nothing in the port can invent it.
* The smallest rooms are narrower than the picture: 36 of them at 21:9, 19 at
  16:9. Past their edges the room's own art carries on, mirrored, and fades
  into black instead of stopping at a hard black bar. Rooms that are drawn
  floating in black keep their black surround. On Vulkan the bars are still
  plain black.

Anything else you see in widescreen is worth reporting. The picture should not
be stretched, the sides should not go black while you walk, and no piece of the
HUD should sit out on its own.

### HD Backdrops (optional download)

Every one of the game's 242 pre-rendered backgrounds, redrawn at 4x resolution.
The colours match the original at every time of day, and the HD art also fills
the extra width in widescreen. Characters, items and other 3D objects are
unchanged.

It is a separate download because it is large (6.2 GB in four parts):
**[HD Backdrops release](https://github.com/Lordsouth/psx-recomp-port/releases/tag/hd-backdrops-1.0)**.

**1. Download all four parts**, `digimon-world-hd-backdrops-part1of4.zip` to
`part4of4.zip`. You need every part; each one holds a different set of maps.

**2. Extract each part into your game folder**, the folder that has
`Digimon_World_Recompiled.exe` in it. Right-click a part → **Extract All…** →
**Browse** to your game folder → **Extract**.

> Windows suggests a new folder named after the zip, e.g.
> `C:\Games\Digimon World\digimon-world-hd-backdrops-part1of4`. Delete that
> last part so the box ends at your game folder, or the game won't find the pack.

Do the same for all four parts, into the same game folder. If Windows asks
about merging folders, say **Yes**. When you're done you'll have
`mods\texture-packs\SLUS-01032\` in your game folder with about 15,900 files in it.

**3. Turn it on.** Run the game, click **Mods**, tick **HD Texture Packs**
(under Visual), and press **PLAY**. Leave the folder setting as it is; it
already points at `mods\texture-packs\SLUS-01032`.

**It needs the OpenGL renderer**, which is the default. On Vulkan or Software
the game shows the original backgrounds.

**Turning it off:** untick HD Texture Packs. To remove it completely, delete
the `mods\texture-packs\SLUS-01032` folder.

**Not working?** You'll see the original, blocky backgrounds. Check that
`Hashes.ini` sits directly in `mods\texture-packs\SLUS-01032\`, not one folder
deeper, and that all four parts were extracted.

The art was generated with local AI upscaling, from tiles cut out of the
game's own backgrounds. Now and then it adds a small detail that isn't in the
original. The tool that made it is
[`tools/gen_hd_backdrops.py`](tools/gen_hd_backdrops.py).

### Raising the new Digimon

Turn on **Expanded Roster** in the Mods panel before starting. Fifty-two Digimon
the disc has always contained then become partners you can raise — reached the
ordinary way, by how you raise your partner.

They slot into the tree at every stage. Your In-Training partner can now become
one of six Rookies instead of two, those new Rookies grow into new Champions,
and the new Ultimates hang off Champions you already know. As always **weight
decides**, so each new option sits at its own weight; the classic evolutions are
untouched and still happen at the weights they always did.

They are on the evolution chart too, on extra pages: move down past the last
Baby box onto the page button and press X, as in Digimon World 1.5. A raised
one shows the game's own small portrait of it, taken from your disc
(Meteormon, which has none, shows a tile with its initials).

The fifty-two are twenty-one Rookies, twenty-four Champions and seven
Ultimates. Forty-six of them you reach by raising: sixteen Rookies,
twenty-three Champions and all seven Ultimates, Machinedramon included.

Six have no evolution path in. **Panjyamon** is reached with the Noble Mane
item instead, described below. The other five — Sharmamon, ClearAgumon,
Darkrizamon, SandYanmamon and SnowGoburimon — are fully built but genuinely
unreachable: the game has only four In-Training Digimon with four evolution
slots each, and that is a hard limit of the original design, not something the
mod chose.

These evolve from a Champion, the same way any other Ultimate does:

| Raise this Champion | …and you can become |
|---|---|
| Tyrannomon or Greymon | **Machinedramon** |
| Airdramon | **Gigadramon** |
| Devimon | **Myotismon** |
| Seadramon | **WaruSeadramon** |
| Numemon | **WaruMonzaemon** |
| Sukamon | **MetalEtemon** |
| Kokatorimon | **Tekkamon** |

As always, what you get depends on how you raised them — weight matters, and
each of these wants a different build. Four of them are the dark counterparts
of Digimon you already know, and they want what you would expect: they are the
only evolutions in the game that ask you to have made *more* care mistakes
rather than fewer.

### The three evolution items finally work

Digimon World has always contained three items that do nothing:

| Item | What it says |
|---|---|
| **Giga Hand** | "Digivolve to Gigadramon!" |
| **Noble Mane** | "Digivolve to Panjyamon!" |
| **Metalbanana** | "Digivolve to MetalEtemon!" |

They have names, icons, descriptions and prices, and they point at three
Digimon the game never let you have. Feed one to your partner and it now does
exactly what it says — including on an Ultimate, which normally can never
evolve again.

Machinedramon is the demanding one: 5000 HP and MP, 500 Offense and Defense,
400 Speed and Brains, at most 5 care mistakes, 100 discipline, 50 battles won
and 35 techniques learned.

Saves work with this mod on or off. If your partner is
one of the new Digimon, the memory card names a classic Digimon of the same level in
its place (Machinedramon is saved as MetalGreymon), so the save loads on the
original game. Turn the mod back on and your real partner returns exactly as you
left it, unless you saved again without the mod in between: then the classic
partner you went on with stays.

The new Digimon can enter the arena's cups by the same rules as the original
partners. For the hand-picked type cups (Dino, Wing, Animal, Human, Insect) each
follows a close original look-alike.

**Cheats:** tick **Cheats** in the Mods panel and choose from the list — every
code is there, grouped by what it affects. Turning that on hands the whole cheat
list to the launcher.

You can still do it the old way: open `cheats.txt` in Notepad, change `[ ]` to
`[x]` on any code and restart. Leave the Mods entry off and that file keeps
deciding, exactly as it always did.

Many of these codes exist nowhere else — they were derived from a decompilation
of the game rather than copied from published lists, and the published ones were
re-checked against it rather than trusted.

Two worth knowing: **"Skip all movies"** is on by default and takes you
straight to the title instead of the two-minute intro, and **"Freeze the game
clock"** stops hunger, tiredness, ageing and the lifespan countdown at once.

Back up your `saves` folder before using them. Several write things the game
keeps on the memory card, so their effects outlive switching the cheat off. And
if a Mods-panel feature seems to stop working, check here first: a cheat rewrites
memory every frame, so where the two overlap the cheat wins.

---

## Content packs

You can add new Digimon to the game from plain folders, with no code and no game
data of your own to ship. A pack is a folder holding a `pack.toml` and one folder
per Digimon (its stats, moves, evolution rules and which stock model, texture and
voice it borrows). Put it in `mods\packs\` in your game folder and start the game:
the game's own evolution rules can choose your Digimon, and it fights, evolves on
and saves like any other. There is nothing to tick in **Mods**, and with no packs the
game is exactly the original.

- **Start here:** [docs/CONTENT.md](docs/CONTENT.md) explains every field, has a
  complete example to copy, and lists every stock key you can borrow from.
- **Check a pack** with `content_check check <folder holding your packs>`: it runs the
  game's own loader and prints one line per problem, naming the file and field.
  `content_check new my.pack my.pack` writes a template to start from.
- **Saves stay safe:** the memory card only ever holds stock Digimon (a pack Digimon
  is saved as a stand-in, and a `card1.content.toml` beside the card remembers it),
  so the card still loads in an unmodded game. In this game, a save whose partner
  needs a missing pack does not load until the pack is back, and nothing is changed.
- **On the evolution chart:** every pack Digimon gets a box on the chart's extra pages
  (reached as in Digimon World 1.5: Down past the last Baby box onto the page button,
  then X), with its own icon or a tile of its initials, once you have raised it. A pack
  can hide any Digimon from the chart and the Evolution Guide.
- **Not yet:** models of a pack's own (they load but are not drawn), a pack
  Digimon's own battle-banner name (it shows the lender's), items and maps (later
  parts of the plan in CONTENT.md).

## If something goes wrong

**"Python was not found"** — Python isn't installed, or you missed the "Add
Python to PATH" tickbox. Reinstall it with that box ticked.

**"Disc not recognised", or setup rejects your file** — you picked the `.bin`
instead of the `.cue`, or your copy is a different release.
[DISC.md](DISC.md) lists the file size and checksums to compare against.

**The game is running too fast?** Open the Mods panel and make sure
**Fast Loading** is off. It accelerates real time during loads, and on this game
it stays on permanently, running everything at 4x speed. It is off by default
from 0.1.5 onward.

**Controller does nothing** — the Analog/D-Pad toggle is on Analog. Switch it to
**D-Pad**. This is the single most common problem.

**The build failed** — check you have about 5 GB free, and that antivirus isn't
quarantining the compiler. Antivirus is the usual culprit: it sees a program
writing and running new executables.

If the message on screen is not enough to go on, the full compiler output is in
**`psxrecomp-build.log`**, written next to the game. That file is what to attach
when reporting a build problem; the one line the launcher shows is usually not
the line that matters.

**Stuck on the intro movie** — the movie runs about two minutes and only then
shows "Press Start Button" for a short window. The "Skip all movies" cheat is
already on by default and takes you straight to the title; if you are sitting
through the intro, check it has not been switched off in `cheats.txt`.

---

## Reporting a problem

Open an issue on the
[project page](https://github.com/Lordsouth/psx-recomp-port/issues). What
makes a report actionable:

* **Which version**, from the launcher's title bar or the `VERSION` file.
* **Which mods and cheats were on.** Most reports so far have turned out to
  depend on one specific toggle.
* **If the build failed:** attach `psxrecomp-build.log` from next to the game.
  The launcher shows one line and throws the rest away, and the discarded part
  is normally the one that identifies the fault. A player attaching that log is
  what identified the 0.3.0 build failure.
* **If it is something you can see:** a screenshot, and roughly where you were.

Every player-reported bug so far has been fixed in the next release, and the
changelog says who reported what.

---

## Credits

Built with [psxrecomp](https://github.com/mstan/psxrecomp) by mstan — the static
recompiler doing the real work here. Game internals mapped with
[dw_decomp](https://github.com/jype0/dw_decomp) by jype0.

Digimon World 1.5 is by Capablemite
([YouTube](https://www.youtube.com/@capablemite)); the 1.5 Digimon toggle ships the author's
own patch file, unchanged. Its Chinese text uses Ark Pixel Font (TakWolf) and
Cubic 11 (ACh-K), SIL Open Font License 1.1; the licence texts are in
`mods/preloaded/packages/dw.dw15digimon/1.0.0/licenses/`.

Hidden Glade's art is this project's own, painted with local models
(Qwen-Image-Edit 2511 and Z-Image-Turbo) over its own 3D scene; the seeds and
prompts are in the source repository, in `art/newmaps/glade.json`.

Digimon World is © Bandai. This project ships no game content and is not
affiliated with or endorsed by Bandai.

What changed in each release, and what was known to be wrong at the time:
[CHANGELOG.md](CHANGELOG.md).

Building from source: [DEVELOPING.md](DEVELOPING.md). How the enhancements
actually work, with addresses and reasoning: [docs/INTERNALS.md](docs/INTERNALS.md).
