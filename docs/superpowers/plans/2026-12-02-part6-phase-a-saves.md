# Part 6 Phase A (1.5 save conversion) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** every save on `saves/dw15/card{1,2}.mcd` becomes a stock-game save (the 1.5 Digimon pack's) on the stock
card of the same number, automatically at start-up with the 1.5 Digimon toggle on, reported, never overwriting.

**Architecture:** a pure converter core (`content/dw15_saves.{h,cpp}`) over card bytes, the converted pack's
`ids.toml` (1.5 converter v8), the stock catalog and the registry; `dw.content` activation runs it before the cards
open, writing the record entry, then the card, then a marker. Real 1.5 saves are made first, while `dw.1_5` runs.

**Spec:** `docs/superpowers/specs/2026-12-02-dw15-saves-retire-design.md`.

## Global Constraints

- Card: 128 KB; save = one block `BASLUS-01032DMR<hex slot>`, slots 0-14; payload copies at block +0x200 and
  +0x1100; checksum at payload +0x4FC = byte sum of payload 0..0x4E3 + 0xA00 B from +0x500.
- Fields: partner +0x1B8 (i32), learned words +0x1BC (bits 58-113 are 1.5's techniques), moves +0x27C, triggers +0x385
  (trigger N: byte +0x385 + N/8, bit N%8), pstat 4 +0x3ED, pstat 5 +0x3EE, inventory types +0x40C [30], amounts +0x42A,
  names +0x448, size +0x466, registrations +0x500 (40 x 0x40, id +0x1C, moves +0x1D).
- Raised: keep 0x200+s (< 63); 724 -> raised `dw15:digimon/veemon` and cleared; 0x296+s (63-113, roster-15) -> 0x2CD +
  s - 63, reported; the partner's key raised; others left.
- Record: as `content_record_text` writes it (slot, checksum, payload hash, partner/pstat4/pstat5 {key, stand_in,
  moves}, registrations, raised); payload hash = FNV-1a over +000..+4E0 skipping +1B8..+1BB, +27C..+27F, +3ED, +3EE.
- Write order: record, card (`.tmp` + rename, `.bak` once), marker `saves/dw15/converted.toml` (card, slot, checksum,
  payload hash, the stock slot, Glimpup Gems dropped), report `saves/dw15/conversion-report.txt`.
- 1.5 cards are only read. Fixtures live in `C:/Users/boura/dw15-fixtures/`, never committed, never in the build folder.
- Silent game runs; no game data in the repo; guarded patches only.

## Review Focus

- A stock save already on the target card: untouched, the converted one in a free slot. Pinned by the core's tests.
- A converted save in slot 3 is offered and loads (slots past 0). Pinned by the round trip.
- A second start converts nothing; a changed 1.5 save (new checksum) converts again into a new slot.
- Without the toggle the converted save is refused with the missing-pack message, never loaded wrong.
- The Glimpup Gem bag removal leaves a consistent bag.

---

### Task 1: Real 1.5 saves

- [ ] `tools/make_dw15_fixtures.py`: with `dw.1_5` on (and Save Anywhere), from a 1.5 new game, save through the game:
  `veemon` (the start), `champion` (forced to a 1.5 Champion, a 1.5 technique learned), `gem` (item 127 in the bag),
  `roster` (roster-15 on: a roster partner and a raised roster species), each as `<case>/card1.mcd` in
  `C:/Users/boura/dw15-fixtures/`, plus a copy of `saves/dw15/card1.mcd` as `real-veemon`. A parser prints each.

### Task 2: The converter core

- [ ] 1.5 converter v8 writes `ids.toml` into the generated pack. `stand_in()` factored into a pure function the save
  layer and the converter share. `dw15_saves.{h,cpp}`: convert(1.5 card, stock card, ids, catalog, registry) -> new
  card, record entries, report. `content_check convert-saves`.
- [ ] Unit tests on the fixtures: each rule's report line, the checksums, the record entry fields, the bag after the
  Gem removal, a stock save untouched, a full card skipped.

### Task 3: At start-up, and the round trip

- [ ] Activation runs it (after checking it precedes the cards' first open), with the marker, the report, the state
  migration for a dormant `dw.1_5/dw15`, and a debug command.
- [ ] `tools/verify_dw15_saves.py`: per fixture, a game started with the toggle converts it; CONTINUE loads it (partner
  key, stats, money, items, triggers, raised keys); it plays, saves again and continues again; a second start converts
  nothing; without the toggle the save is refused with the missing-pack message.

### Task 4: Docs and the whole check

- [ ] GAME.md (1.5's save facts), INTERNALS "Part 6 Phase A", CONTENT.md/README (what conversion does); every mode;
  final review; fix wave.
