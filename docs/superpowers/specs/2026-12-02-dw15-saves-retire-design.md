# Part 6: 1.5 save conversion, then retiring 1.5 (design)

Status: designed 2026-12-02 from recon of both executables, the content system's save layer and the real 1.5 cards
(`.superpowers/sdd/2026-12-02-part6-recon/findings.md`, git-ignored). The owner delegated design and approval decisions.
Master spec: `docs/superpowers/specs/2026-11-22-moddable-digimon-design.md` sections 9 and 10.

## Intent

Players who played Digimon World 1.5 in this port (the `dw.1_5` package, saves in `saves/dw15/`) keep their games when
1.5 retires: each 1.5 save becomes a stock-game save running the 1.5 Digimon pack, with the same partner, stats, items,
story and raised Digimon, and anything that cannot come across is said plainly. Then 1.5 itself (the whole-disc patch
and every 1.5 edition) leaves the port, because Parts 1-5 brought its content to the stock game as data.

## Goals

- **Conversion.** Every save on `saves/dw15/card1.mcd` and `card2.mcd` becomes a save on the stock card of the same
  number (`saves/card1.mcd`, `card2.mcd`), in a free slot, with the content record the stock game reads
  (`<card>.content.toml`), as if the stock game with the 1.5 Digimon toggle on had made it.
- **What carries over:** the partner (a 1.5 species becomes its `dw15:digimon/<key>`, stored as the stock save layer
  stores any pack partner: a stand-in in the card, the key in the record), its stats, moves, care, lifetime and name;
  the tamer, money, items, cards, merit, the clock, the map and position; every trigger and saved pstat (the story);
  the raised Digimon; registrations and the tournament and Sukamon pstats when they hold a 1.5 species.
- **Never lose data silently.** The 1.5 cards are only read. Each stock card written is backed up first. A report
  (`saves/dw15/conversion-report.txt`, and the plan log) lists, by card, slot and field, everything changed or dropped.
- **Seamless.** Nothing to run: it happens when the game starts with the 1.5 Digimon toggle on (the pack the converted
  saves need), once per save (a marker beside the 1.5 cards remembers what was converted).
- **Retirement** (after conversion is proven in the game): the `dw.1_5` package and every 1.5 edition go, with the
  tools and test modes that exist only for them; the 1.5 Digimon toggle keeps working (it moves the patch it needs
  into its own package); the save converter stays.

## Non-goals and anti-goals

- Not a way back: a converted save does not become a 1.5 save again.
- Not invented progress: raised flags 1.5 never saved are not guessed (the card holds none for species 180 and up).
- Never overwrite a save on a stock card, never touch a 1.5 card.

## Recon (measured)

- **A card holds 15 saves** [code]: `SAVEGAME_SLOT_INFO[15]` and the labels No.1-No.15 (`main_menu.c:208`, `:2425`);
  `MEMORY_CARD_SLOT` is the save's index and names the file `DMR<hex slot>` (`:3750`), not the card port.
- **The layout is the same** [diff of both executables as RAM]: 1.5 keeps the stock Savegame payload, size and checksum
  (`initializeDefaultSavegame`, `createSavegameChecksum`, the memcard library unchanged). A card is 128 KB, one block a
  save, file `BASLUS-01032DMR<hex slot>`, two copies of the 0xF00 B payload at +0x200 and +0x1100; checksum at payload
  +0x4FC over 0..0x4E3 and 0xA00 B from +0x500 (`main_menu.c:5004-5014`).
- **Partner** +0x1B8 (i32): 114 or 180-222 or 240 on 1.5. pstat 4 (+0x3ED) and 5 (+0x3EE) and the 40 registrations
  (+0x500, id at +0x1C) can hold 1.5 ids.
- **Raised flags** [disassembly]: 1.5's `setDigimonRaised` sets trigger 0x200+s below 63, 0x262+s for 63-179 (Veemon:
  724), nothing at 180 and up; its `hasDigimonRaised` reads a constant table for 112-383. So the card proves raised only
  for stock species and Veemon. roster-15 banks 63-113 at 0x296+s.
- **Item 127** is the Glimpup Gem on 1.5 (it evolves the partner into Veemon), Metalbanana on stock (MetalEtemon).
- **New techniques**: 1.5 keeps learned bits for its move ids 122-177 in bits 58-113 of the partner's learned-move
  words, saved at +0x1BC..+0x1CB; the stock game counts all 64 bits, and the 1.5 pack has no move keys.
- **Story**: both games use the same trigger and saved-pstat ids in every decoded script flow and in code; 1.5's
  rewritten script000 sections 0x4DD/0x4DE could not be decoded (unknown). The maps 1.5 changed keep their warps and
  collision, so a saved position carries over.
- **The stock save layer** (`content_saves.cpp`): a pack partner is saved as a stand-in species in the card and
  `partner = { key, stand_in, moves }` in the record entry matched by (slot, checksum, payload hash); raised pack
  Digimon are record keys (`raised`); the load binds the key and restores it (`content_load_restore`).
- **Real 1.5 saves**: `saves/dw15/card1.mcd` holds one (a Veemon test save); nothing exercises a 180+ partner, item
  127, a registration or the roster-15 bank. More are made while `dw.1_5` still runs (Phase A).

## Approaches

1. **Convert at start-up into the stock cards, as the stock save layer would have written them** (chosen). A pure
   converter core (card bytes in, card bytes and record entries out) runs at `dw.content` activation when the toggle is
   on, before the cards are opened; it writes each converted save into a free slot of the same-numbered stock card,
   and its record entry, exactly as `content_save_remap` would have. The game then loads it with the existing code.
2. **A separate tool the player runs.** Reliable, but players hate extra steps (the owner's rule: no patchers), and a
   save they never convert is lost with 1.5.
3. **Keep reading 1.5 cards forever** (a 1.5-card load path in the stock game). Keeps 1.5's quirks alive and defeats
   the retirement.

## Design

### The converter core (`content/dw15_saves.{h,cpp}`, pure)

- Input: a 1.5 card image, the stock card image it goes into, the 1.5 id -> key table, the stock catalog and the
  registry (for levels, moves and stand-ins). Output: the new stock card image, the record entries to add, report lines.
- **The id -> key table** comes from the converted pack: the 1.5 converter (v8) also writes `ids.toml` (`114 =
  "veemon"`, ...) into the generated pack, so the save converter needs no 1.5 image.
- **Stand-ins** are chosen by the stock save layer's own rule (`stand_in()`, factored out of `content_saves.cpp` into a
  pure function both use), so a converted save is byte-for-byte what the stock game would have saved.
- **Rules**, field by field:
  - Partner, pstat 4, pstat 5, each registration holding a 1.5 species: the key, the stand-in in the card, the true
    move slots in the record (1.5's slot values name the same positions in the pack row, which keeps 1.5's list order).
    A 1.5 species the pack does not convert (217-219, 300): the save is converted with the stand-in Agumon and reported.
  - Raised: triggers 0x200+s (below 63) stay. Trigger 724 is cleared and Veemon becomes a raised key; the partner's own
    species is raised too (it was raised to become the partner). roster-15's 0x296+s (63-113) move to the stock
    roster's bank (0x2CD + s - 63), reported. Other 0x262+s bits are left as they are (they double as chest flags).
  - Learned bits 58-113 (1.5's new techniques): cleared, reported (the stock game would count them as mastered moves).
  - Item 127 (Glimpup Gem): each stack removed as the game's own removal leaves the bag (types, amounts, names and
    size consistent), refunded at its price in bits (capped at 999,999), and the count kept in the marker so Part 7
    (items from files) can hand the Gems back as a real item; reported.
  - The report says that 1.5 species other than Veemon and the partner come over unraised (1.5 never saved them), so
    the chart starts emptier than it looked on 1.5.
  - Everything else: copied. The checksum is recomputed; the record's payload hash is computed as the save layer does.
- **Slots**: a converted save takes the first free directory slot of the stock card (slots 0-14), so stock saves are
  never overwritten; with no free block it is skipped and reported.

### When it runs

- At `dw.content` activation, with the 1.5 Digimon toggle's generated pack fresh (its `ids.toml` readable): for each
  save on `saves/dw15/card{1,2}.mcd` whose (card, slot, checksum, payload hash) is not in `saves/dw15/converted.toml`,
  convert. Order: the record entry first (a card save without its record would load as the bare stand-in and lose the
  key at the next save), then the stock card through `.tmp` and a rename, after a `.bak` made once and never
  overwritten, then the marker and the report. Activation must precede the memory card's first open (checked in Phase A's first
  task; if not, the conversion runs as a pre-boot step of the toggle's preparer instead).
- A debug command (`content saves convert`) and a `content_check convert-saves` command run the same core, for tests.

### After retirement: the toggle a 1.5 player had

- State selections for a package the catalog no longer holds are dormant (`psxrecomp/docs/MOD_PACKAGES.md`, "State and
  migration"), so a returning player's `dw.1_5/dw15` would silently do nothing, and conversion needs the 1.5 Digimon
  toggle. At activation, when `state.toml` enables `dw.1_5/dw15` and `dw.dw15digimon/dw15-digimon` is not enabled, the
  plugin enables it in `state.toml` for the next start (the only state write it makes, logged: "Digimon World 1.5 has
  retired; its Digimon are now the 1.5 Digimon toggle, turned on for your next start, which converts your 1.5 saves").

### Real 1.5 saves (Phase A, while `dw.1_5` runs)

- A test tool makes saves in 1.5 through the game's own save routine (Save Anywhere): the existing Veemon save; a 1.5
  Champion partner (forced evolution, as the evoguide test forces one) with a 1.5 technique learned; item 127 in the
  bag; a raised roster-15 species when the roster edition is on; a registration if the game offers one on that path.
  A roster-15 partner (the 'RS' block) too. They live beside the hdb seeds (`C:/Users/boura/dw15-fixtures/`), never in
  the build folder (test runs wipe it) and never committed: once `dw.1_5` is gone they cannot be remade. A genuinely
  played 1.5 card from the owner, if one exists, is added to them.

### Retiring 1.5 (Phase B)

- Move `dw.1_5`'s patch (`.bps`) and its license into `dw.dw15digimon`, and point `dw15_prepare.cpp` at it.
- Remove: the `dw.1_5` package; every 1.5 edition (`glade-15`, `factory-15`, `market-15`, `roster-15` and any other
  `-15` feature) with its generator code (`gen_newmap_dw15.py`, `gen_roster_dw15.py`, `gen_dw15_extras.py`); the
  1.5-only runtime (`dw_dw15.c`'s card move, the 1.5 gates where they only serve the package); `check_dw15_compat.py`
  and every `--dw15` test mode and `conflicts` entry naming `dw.1_5`; the README's "works on 1.5" rows.
- Keep: the 1.5 Digimon converter and toggle, the save converter, `saves/dw15/` as the converter's input.
- Before each deletion, grep its importers: `gen_market.py` imports `RELOCATED`, `Exe` and `sha256` from
  `check_dw15_compat.py` (move what stays); `dw.house`, `dw.core` and `dw.dw15digimon` declare conflicts with
  `dw.1_5/dw15`; the new-maps manifests carry `-15` editions below a marker line.
- Phases A (conversion) and B (retirement) are merged separately, so B can be reverted alone.

## Verification

Offline: the core on the real Veemon card and the Phase A cards (every rule's report line; the checksum; the record
entry's fields); a stock save on the target card untouched; a full card skipped. The stand-in need not equal what the
live save layer would pick (it reads arena rows a roster changes): the load requires only that the card holds the
record's stand-in, so the round trip below is the test. In the game (silent runs): each converted save CONTINUEs with the toggle on (the partner its pack
Digimon, stats, money, items, triggers, raised keys), plays, saves again and continues again; without the toggle the
save is refused with the stock message for a missing pack; a second start converts nothing. After retirement: the
toggle still builds its pack, every remaining test mode passes, and no file names `dw.1_5`.

## Left to the builder

The report's wording; the refund price lookup; whether `ids.toml` sits in `generated.sha256`.
