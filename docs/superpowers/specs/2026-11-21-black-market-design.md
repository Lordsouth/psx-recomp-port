# The Black Market: design

A third new-maps feature for the Digimon World port, after the Hidden Glade and the
Abandoned Factory (`docs/GAME.md` 3-6; `docs/INTERNALS.md` 3.1-3.4;
`tools/gen_newmap.py`, `tools/gen_factory.py`, `tools/gen_newmap_dw15.py`).

Status: written from the design conversation of 2026-11-21. **Not yet approved by the
owner, and not yet read by a reviewer.** Nothing may be built until the owner approves it.

## Intent

Late-game bits have nowhere to go. The owner wants a money sink that is also new
content: a hideout out in the world whose boss, MetalEtemon, moves to File City once
beaten and runs a black market there. For a hefty price in bits and ordinary items he
forces your partner to evolve into any Digimon of the next stage, something the game
normally forbids. He is sketchy, and he talks like a funny thug.

## Goals

- **A hideout**, one or two new screens off an existing map, found the way the glade
  and the factory are found. Goons stand around (Goburimon and Fugamon fit); MetalEtemon
  is the boss at the back.
- **A boss fight against MetalEtemon.** It starts on confirm, the player can run, and
  it is a hard fight for a fully raised partner. The first win recruits him: he is gone
  from the hideout for good and appears in File City.
- **A back room in File City**: one new screen with a door from the town, where
  MetalEtemon stands once recruited. It looks like a black market, not a shop.
- **The service.** Talking to him offers a forced evolution:
  - Only into the **next stage** of the partner's current stage (Fresh to In-Training,
    In-Training to Rookie, Rookie to Champion, Champion to Ultimate). An Ultimate is
    turned away.
  - The player picks **any raisable Digimon of that next stage**, not only the
    partner's natural branches.
  - It costs **bits and ordinary items the game already has**. The price rises with
    the stage; the Ultimate price is the real money sink.
  - Payment is all or nothing: if the bits or an item are missing he says what is
    missing and takes nothing.
  - It is a real evolution: the evolution scene plays, and the partner gets the normal
    stat gains and lifespan of an evolution. It must **not** set `HAS_USED_EVOITEM`
    (`docs/GAME.md` 12.2), or later natural evolutions lose their gains.
- **The picker is the game's own choice box, in pages** (owner's pick): a few names
  per box with a "More" entry. No port-drawn panel.
- **Thug dialogue**, funny and in character, for MetalEtemon and the goons. Tone
  samples the owner saw:
  `Psst. You. Yeah you.` / `Jijimon dont need to know.` / `Bits up front. Items too.` /
  `No refunds. Ever.` / `Its done. Looks great.` / `You never saw me.`
- **Circuitry in the art.** Every new screen includes the circuit-board motifs the
  original maps have. This is the owner's standing rule for all new areas.
- **Works with everything** (owner's standing rule): stock and Digimon World 1.5,
  Expanded Roster on or off, every renderer, widescreen, Smooth 60 FPS. With the roster
  on, the roster's Digimon of the next stage are in the picker.
- **Saves never depend on it**: a save made on a new screen resumes on the stock screen
  outside, and turning the mod off is always safe.

## Non-goals

- New Digimon, models, moves, items, music or fonts.
- A shop that sells items, chests, or a multi-step task chain. They were discussed and
  dropped; the area is a one-time trip.
- Skipping stages, devolving, or evolving an Ultimate.
- Putting him on an outdoor File City screen: every one already holds the maximum of
  eight characters (see Constraints).

## Anti-goals (a failure even if it technically works)

- Shipping any game data (bytes, text, names, tables). Digimon names in the picker are
  read from the player's own disc.
- A service that needs OpenGL, or that is missing on 1.5 or with the roster on.
- A partner left in a broken state: wrong model, wrong moves, lost gains on later
  evolutions, or a save the stock game cannot load.
- Taking payment without evolving, or evolving without taking payment.
- Art that looks like a recreation of a stock map, or art with no circuitry.
- Changes to the framework (`psxrecomp/`) or the launcher (`recomp-ui/`).

## Constraints (measured 2026-11-21 unless a doc is cited)

- **Saved state is scarce.** Free saved trigger flags: 631..639 and 641..649. Free saved
  pstats: 7..15 and 20, one byte each (`docs/GAME.md` 4). This feature should need one
  flag (MetalEtemon recruited).
- **How the town shows a recruit** (`docs/GAME.md` 5.6): the screen's MAPHEAD section
  holds `IF trigger N set` / `LOAD_DIGIMON` / `SET_DIGIMON`. The same pattern on our own
  back-room screen needs no change to a stock script.
- **Outdoor File City is full and comes in many rows.** TWNA02-13 and TWNB01-24 each
  hold 8 map records, the limit. The town is 37 rows (states of the same screens), so a
  door on an outdoor screen is a patch per row that shows that screen. Interiors are one
  row each and hold 1 to 7 records.
- **MetalEtemon** is species 65, an Ultimate, with a full move list, finisher 92 and no
  missing animations; his model is 96,604 B. The stock disc has no map record for him;
  the docs know him only from the arena cup lists (`docs/GAME.md` 7, lines on cups).
  Whether a stock script loads him anywhere was not checked. **His model is larger
  than any model a stock map section loads** (86,248 B; `docs/GAME.md` 5.5), and the
  model heap is 197,520 B, so the goons beside him must be few and small, and the
  screen must be run in the game before anything else is built on it.
- **Per screen**: at most 4 species, 8 records, and the heap budget the factory
  generator enforces (`docs/INTERNALS.md` 3.4).
- **Text**: a name row and 3 rows of 28 characters, glyphs `[A-Za-z0-9 .!?]`;
  apostrophes and hyphens need raw bytes (`docs/GAME.md` 4).
- **Scripts**: new DG script ids start at 232, served by the `getScript` hook in
  `dw_newmaps.c`. MAPHEAD tail room is nearly used up (`docs/INTERNALS.md` 3.4).
  `tools/dis_script.py` reads scripts; scripts are written by the generators' own
  helpers (`tools/newmap_engine.py`).
- **Starting an evolution**: stock evolution items go through `handleEvoItems`
  (`src/main/item.c:2205-2212`), which requires the target to be exactly one level up
  and sets `HAS_USED_EVOITEM`. The port already runs items 0x7D-0x7F end to end with
  the roster mod (`docs/INTERNALS.md`, "`HAS_USED_EVOITEM` had to be fixed too").
- **Species counts** on the stock disc (ids up to 113): 30 at the Rookie level code,
  53 Champion, 21 Ultimate, most of them not raisable on stock. The raisable set
  depends on the setup (stock, roster, 1.5, 1.5 with roster).

## Approaches

**Picking the Digimon**

- **A. The game's choice boxes, in pages (picked by the owner).** Looks native, works
  on every renderer and on 1.5. Costs paging through long lists.
- B. A port-drawn list panel like the Evolution Guide. Nicer to use, but needs OpenGL
  and that panel does not work on 1.5 today. Rejected: breaks "works with everything".
- C. A random next-stage Digimon. Cheapest; rejected: not what the owner asked for.

**Where he lives in File City**

- **A. A new back-room screen with a door from town (picked by the owner).** Own art,
  room for goons, no stock script changed. Costs one more painted screen.
- B. Inside an existing building. No new art, but it adds to a stock screen's script
  and records, and would not look like a black market. Rejected.

Either way: talk, price check and payment in the game's script language; a small piece
of port code starts the evolution.

## Decided by the owner

- The job: forced evolution for bits and items, as a money sink.
- Next stage only.
- Ordinary existing items as the item part of the price.
- A sketchy Digimon running a black market, with funny thug dialogue.
- MetalEtemon, who is also the boss of the new area.
- Circuitry in every new screen's art.
- Picker A and location A.

## My calls (the owner has not weighed in on these)

- "Any" means any **raisable** Digimon of the next stage in the current setup.
- The hideout is one or two screens with Goburimon and Fugamon goons. The goons may
  be fightable; they come back on every visit.
- Prices, to be tuned (purse cap 999,999; the glade's haul is 60,000 bits):

  | Evolution | Bits | Items |
  |---|---|---|
  | Fresh to In-Training | 2,000 | none |
  | In-Training to Rookie | 10,000 | a few common healing items |
  | Rookie to Champion | 50,000 | a larger set of healing items |
  | Champion to Ultimate | 250,000 | one of each of the six stat chips |

  The exact items come from the disc's item table at generation time.
- He refuses when the partner cannot evolve safely (for example mid-sickness or as
  Sukamon), with a line that says why. The exact list is the builder's to find.
- No reward haul for beating him: the recruit is the reward. His own bits payout
  follows the factory boss's scale.
- One saved flag for "recruited", from the free pool, not the 200..311 band, so arena
  pools and prosperity are unchanged.

## Left to the builder

- Where the hideout's entrance is, and which town screen or interior carries the back
  room's door (prefer the choice that patches the fewest rows).
- Which free map rows and script ids to use, and where the MAPHEAD sections go.
- How the script hands over to port code to start the evolution, and how that code
  reproduces the evolution-item path without setting `HAS_USED_EVOITEM`, on stock and
  on 1.5.
- How the paged picker gets its lists for each setup (stock, roster, 1.5, 1.5 with
  roster) without shipping names: generated from the disc, or composed at run time.
- The fight's numbers (`tools/fight_sim.py`), the screens' layouts and the dialogue.
- The checks: a `verify_*` run that buys one evolution per stage on stock and on 1.5,
  with a control that shows payment is refused when something is missing.

## Open questions for the owner

1. Are the prices in the right range, and are stat chips acceptable as the Ultimate's
   item price?
2. Should the goons be fightable, or only talk?
