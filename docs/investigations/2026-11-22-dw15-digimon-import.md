# Moving 1.5's Digimon into the stock game's Expanded Roster: a measuring pass (2026-11-22)

The question: how big a job is it to raise the stock engine's species ceiling from 180 to 256 and serve Digimon World
1.5's new species from 1.5's own data at run time, so the roster carries them on the stock game? This pass only
measured. Nothing in the repo was changed except this file.

How each claim was established:
- `[disc]`: read from the two disc images. The stock image is `disc/Digimon World (USA).bin`; the 1.5 image is the BPS
  applied, read through `tools/dw_tables.py`, `tools/gen_market.py` (`Disc15`) and `tools/check_dw15_compat.py` (`Exe`).
- `[code]`: decoded MIPS from either executable, or a site census made with the roster generator's own `scan_image`.
- `[decomp]`: read in `dw_decomp/src`.
- `[inferred]`: not measured directly.

Scratch scripts are in the session scratchpad (`dw15import/`), not the repo.

## Conclusion

**Go, with two conditions.** The job is real but mostly mechanical. It is not one generator run.

1. **Size: about 9 tasks.** That is one plan the size of the factory plan (8 tasks) plus one framework task. Three of
   the nine are large: relocating `DIGIMON_DATA` (304 reference sites `[code]`), getting evolution past id 127, and the
   in-game sweep. The task list is at the end of this section. The estimate itself is `[inferred]`.
2. **Biggest risks, in order:**
   1. **Evolution ids stop at 127, not 255.** Stock `EVOLUTION_PATHS` rows are `int8 from[5], to[6]`, read with `lb`
      and ended by -1 `[decomp evl.h:40-43]`. The roster's arena copy keeps that format, and `dw_evolution.c` names
      the same 127 cap in its header. No species from 128 up can be a path source or target on stock code. 1.5 fixed
      this by rewriting the readers: 24-byte rows, `lb`→`lh`, `to` at +10 instead of +5, 7 targets instead of 6 `[code]`.
      On stock we need the same rewrite, or the native chooser engine finished. Either one collides with the roster's
      42 retarget patches inside the choosers (`dw_evolution.c`, "THE INVARIANT").
   2. **The data has nowhere to come from yet.** A disc delta loads only while its own feature is on, and then serves
      every sector it changes: 1.5's executable and overlays as well as the new data (`materialize_disc_delta`,
      `mod_runtime.cpp:1378`; MOD_PACKAGES "Disc deltas") `[code]`. "Read it from 1.5's delta with 1.5 off" needs a
      framework mode that serves only the appended sectors (LBA 162318 and up). Everything this import needs lives
      there `[disc]`. Without that mode the plan is no-go, because the alternative is shipping 1.5's data.
   3. **The evolution shatter overruns its buffer.** 41 of the 46 models need more than the stock scratch (5,436 B).
      Gigimon (222) needs 14,094 B, more than even the roster's arena tail (12,032 B) `[code: gen_roster_mod.shard_demand
      on 1.5's data]`. This overrun has crashed the game before (INTERNALS 4.1, EVL shards). 1.5 avoids it with a bound
      in code at `0x801F9160`, not a bigger buffer `[code]`.
3. **Go/no-go: go**, if (a) the framework gets an appended-sectors-only delta and (b) evolution past id 127 is solved,
   either with the native choosers or by porting 1.5's widening (at most 75 changed words in the three choosers,
   requirement-table retargets included, plus the chart) `[code]`. The rest goes well:
   - **Almost no remap.** 1.5's ids 180-222 and 240 already fit below 256. Everything 1.5 keys by id works unchanged on
     the same ids: ALLTIM rows, the VBALL and VLALL tables, the per-species finisher table, the species lists inside
     its EFE scripts `[disc][code]`. Glimhigh (300) is referenced by nothing (no path row, no map record, no code
     immediate) and can simply be left out `[disc][code]`. Only **Veemon (114)** has to move, because the roster's 114
     is Machinedramon. Everything that names it by id:
     - path rows: DemiVeemon's and Glimkoro's `to[]`, its own row;
     - its requirement, raise, item-take and training rows;
     - ALLTIM row 114;
     - its skeleton and MMD-name pointers and its `ORIGINAL_TYPE` entry;
     - VBALL entry 114 (section 71) and the VLALL hook's 114 case;
     - item 127's target (`0x72`);
     - the starting-move table.

     Veemon has no gains row on 1.5 (row 114 is all zero, and 1.5's EVL uses a donor row for 66-179), so a moved Veemon
     needs one from somewhere `[disc][code]`.
   - **Moves need no new technique table.** 1.5 adds no technique the new Digimon use. It repurposes three finisher ids
     (108, 110, 112) and adds 12 per-species effect files (Moves, below) `[disc]`. On stock, 110 and 112 are unused by
     any species, and 108 can be freed as 1.5 frees it. 1.5 moves Numemon, Geremon and the other Numemon (11, 87, 135)
     to id 65; stock 65 has the same move data and its effect list accepts all three. Id 121 cannot serve: battle code
     treats only 0x3A-0x70 as finishers `[disc][decomp battle_main.c:620]`.
   - **Models fit, exactly.** The largest new MMD (Terriermon, 100,308 B) is 49 whole sectors, 100,352 B. That is
     exactly the partner buffer (0x18800), with nothing spare `[disc][decomp main.c:3311]`.

**What "Digimon only" leaves behind.** Of the 46 rows below, 24 form 1.5's four new lines. On 1.5 a player enters
those lines only through 1.5 code: the egg box (Chicomon, Leafmon, Pabumon, Jyarimon), the new-game partner question
(Veemon, Wormmon, Renamon, Guilmon) and the Glimpup Gem (Veemon). The egg and starter lists are from 1.5's README.
What was measured is 1.5's rewritten DOOA and its starting-move table for those four starters `[disc][code]`; the
code that picks them was not located `[inferred]`. Seven more are wired but have no way in (the Pichimon line, the
Glim pair). Fifteen are wired to nothing `[disc]`. On stock, the 24 would need another way in: Black Market
sales, roster-style wiring from stock species, or evolution items. Also left behind: the 4-page chart, the second tech
page, the care-mistakes display and the Renamon guide. So if the 1.5 feature is retired, those features go with it. If
it stays, its editions stay too.

**Task list** (work units in the style of `docs/superpowers/plans/2026-11-12-factory-screens.md`):

| # | Task | Size |
|---|---|---|
| 1 | Framework: a delta mode that serves only sectors past the stock end (162318+), owned by a roster feature, using the same shipped BPS and cache. It must be subsumed when `dw15` is on. Tests | medium |
| 2 | Reader/generator (`gen_roster_import.py` or an extension of `gen_roster_mod.py`): check 1.5's target hash and the addresses below; emit ids, LBAs and addresses only, no game data | small |
| 3 | Grow the 180-row tables to 256 in the arena: `DIGIMON_DATA` (304 sites, DOOA's 8 included; DOOA has no entry in the roster generator's `OVL_LBAS` yet), skeleton pointers (3), MMD-name pointers (4), `ORIGINAL_TYPES` (1, plus the bound), VBALL ids (2), VLALL ids (2, plus the 1..0x41 bound). Raise the 5 ceiling checks | large |
| 4 | Grow the roster's ten tables from 180 to 256 rows (`N_TYPES`), re-lay the arena (~64 KB), and either give the shatter ≥14,094 B or bound it | medium |
| 5 | Evolution past id 127: native In-Training, Rookie and Champion choosers over a wide path table (finishing `dw_evolution.c`), with the roster's chooser retargets dropped. Or port 1.5's widening | large |
| 6 | Run-time fill and file serving: copy 1.5's rows for the imported ids from its executable image on the delta into the arena at boot (fixing the skeleton pointers). Answer `lookupFileTable` for the 43 MMD names and ALLTIM/VBALL/VLALL. Remap Veemon at the model loaders and the ALLTIM row read | medium |
| 7 | Techniques and effects: `getEFEDATEntry` for slots ≥122; the effect-id bound in BTL/STD/VS (3 words); the per-(species, move) effect remap at `loadBattleData` and `STD_combatSetup`; Growlmon's double hit; finisher rows 108/110/112 written in place, after moving 11/87/135 from 108 to 65 as 1.5 does | medium |
| 8 | Saves, flags and arena screens: memory-card stand-ins for the new ids; raised flags (none, as on 1.5); clamps for the banner glyphs, bracket portraits and versus portraits; market lists; Evolution Guide | medium |
| 9 | In-game sweep and docs: each imported species loads, fights with its finisher, evolves in and out (shatter) and saves/loads with the roster off; stock and 1.5 editions; INTERNALS/GAME.md | large |

## Per-species table

Columns:
- **lv** and **attr** are `DIGIMON_DATA` level and type byte, read at `0x801F4300` on 1.5 `[disc]`.
- **Model** is the 1.5 file table entry at `0x801F1000`. "new" means it lies in the unindexed region at LBA 162798+ `[disc]`.
- **Moves** gives the number of move slots and the finisher id. "own EFE slot" is the per-species effect from the table
  at `0x801F07E0` `[code]`.
- **Evolution data** comes from 1.5's MODTBL block: requirements `0x80089020`, gains `0x8008BA20`, paths `0x8008CF20`
  `[disc]`. "req blank" means a row of all -1, the Fresh and In-Training pattern. Every row has raise, item-take and
  both training-animation rows `[disc]`.
- **Sound**: "VBALL new" means the species' VBALL section is one of the 24 that 1.5 appended (71-94) `[disc]`.
- **Reach on 1.5** comes from the path rows `[disc]`: "wired" means it is in a path with a way in. "entry: egg",
  "entry: starter" and "no entry" also rest on 1.5's README, because the egg table and the starter pick were not
  located `[inferred]`.
- **1.5-only code** lists the hooks it depends on (see "What else rides on 1.5's code").

Two things are the same for every row and are left out of the table:
- Each species has its own 9-sector ALLTIM texture row (1.5 rows 180-222, 240 and 300; row 114 is rewritten for
  Veemon) `[disc]`.
- None has battle-intro name glyphs or arena/versus portrait data, on 1.5 or anywhere else `[disc][code]`.

| id | name | lv | attr | model | moves | evolution data | sound | reach on 1.5 | 1.5-only code |
|---|---|---|---|---|---|---|---|---|---|
| 114 | Veemon | 3 | 2 | GLIM.MMD, LBA 162798, 85,412 B, new | 8 slots; finisher 59 | req Y, gains none (row all zero), path Y; from DemiVeemon; to ExVeemon, Veedramon, Flamedramon | VBALL new | wired, entry: starter, Glimpup Gem | starter table, Glimpup Gem, VLALL 114 case |
| 180 | Glimmon | 1 | 1 | BOTA.MMD, LBA 2762, 22,092 B, stock model | 1 slot | req blank, gains Y, path Y; to Glimkoro | VBALL stock | wired, no entry | VLALL hook |
| 181 | Glimkoro | 2 | 1 | KORO.MMD, LBA 3082, 22,904 B, stock model | 1 slot | req blank, gains Y, path Y; from Glimmon; to Veemon | VBALL stock | wired, no entry | VLALL hook |
| 182 | ExVeemon | 4 | 2 | EXVM.MMD, LBA 163312, 99,420 B, new | 11 slots; finisher 92; own EFE slot 180 | req Y, gains Y, path Y; from Veemon; to MetalGreymon, SkullGreymon | VBALL new | wired | EFE remap, sleep special case, VLALL hook |
| 183 | Glimmeta | 5 | 3 | MTGR.MMD, LBA 3204, 89,824 B, stock model | 15 slots; finisher 79 | req Y, gains Y, path none | VBALL stock | not wired | VLALL hook |
| 184 | Guilmon | 3 | 3 | GUIL.MMD, LBA 162840, 93,384 B, new | 8 slots; finisher 108 (repurposed); own EFE slot 178 | req Y, gains Y, path Y; from Gigimon; to Growlmon, Tuskmon, DarkTyrannomon | VBALL stock | wired, entry: starter | EFE remap, starter table, VLALL hook |
| 185 | Veedramon | 4 | 2 | VDRA.MMD, LBA 163361, 93,520 B, new | 13 slots; finisher 110 (repurposed); own EFE slot 181 | req Y, gains Y, path Y; from Veemon; to MetalGreymon, SkullGreymon | VBALL new | wired | EFE remap, VLALL hook |
| 186 | Flamedramon | 4 | 2 | FLMD.MMD, LBA 163407, 98,120 B, new | 11 slots; finisher 92; own EFE slot 182 | req Y, gains Y, path Y; from Veemon; to MetalGreymon, SkullGreymon | VBALL new | wired | EFE remap, VLALL hook |
| 187 | Hawkmon | 3 | 2 | HAWK.MMD, LBA 162975, 100,244 B, new | 8 slots; finisher 70 | req Y, gains Y, path none | VBALL stock | not wired | VLALL hook |
| 188 | Growlmon | 4 | 3 | GRAW.MMD, LBA 163455, 99,256 B, new | 11 slots; finisher 58; own EFE slot 183, 2 hits | req Y, gains Y, path Y; from Guilmon | VBALL stock | wired | EFE remap, damage hook, VLALL hook |
| 189 | Kyubimon | 4 | 1 | KYUB.MMD, LBA 163504, 98,176 B, new | 11 slots; finisher 86; own EFE slot 184 | req Y, gains Y, path Y; from Renamon | VBALL new | wired | EFE remap, VLALL hook |
| 190 | Caprimon | 2 | 1 | KAPU.MMD, LBA 162945, 60,724 B, new | 1 slot | req blank, gains Y, path none | VBALL stock | not wired | VLALL hook |
| 191 | DemiVeemon | 2 | 2 | DEMV.MMD, LBA 163024, 88,136 B, new | 1 slot | req Y, gains Y, path Y; from Chicomon; to Veemon | VBALL new | wired | VLALL hook |
| 192 | Pabumon | 1 | 1 | PABU.MMD, LBA 163068, 41,992 B, new | 1 slot | req blank, gains Y, path Y; to Nyaromon | VBALL new | wired, entry: egg | egg (DOOA), VLALL hook |
| 193 | Nyaromon | 2 | 1 | NYAR.MMD, LBA 163089, 48,328 B, new | 1 slot | req blank, gains Y, path Y; from Pabumon; to Renamon | VBALL new | wired | VLALL hook |
| 194 | Salamon | 3 | 2 | SALA.MMD, LBA 163221, 84,972 B, new | 8 slots; finisher 71 | req Y, gains Y, path none | VBALL new | not wired | VLALL hook |
| 195 | Terriermon | 3 | 2 | TERR.MMD, LBA 163263, 100,308 B, new | 8 slots; finisher 71 | req Y, gains Y, path none | VBALL new | not wired | VLALL hook |
| 196 | Chicomon | 1 | 1 | CHIC.MMD, LBA 163199, 44,160 B, new | 1 slot | req blank, gains Y, path Y; to DemiVeemon | VBALL stock | wired, entry: egg | egg (DOOA), VLALL hook |
| 197 | Renamon | 3 | 1 | RENA.MMD, LBA 162886, 86,080 B, new | 8 slots; finisher 108 (repurposed); own EFE slot 179 | req Y, gains Y, path Y; from Nyaromon; to Kyubimon, Grizzlymon, Gatomon | VBALL new | wired, entry: starter | EFE remap, starter table, VLALL hook |
| 198 | SnowAgumon | 3 | 2 | SNAG.MMD, LBA 163113, 77,928 B, new | 6 slots; finisher 59 | req Y, gains Y, path none | VBALL stock | not wired | VLALL hook |
| 199 | Bearmon | 3 | 2 | BEAR.MMD, LBA 163152, 94,764 B, new | 8 slots; finisher 91 | req Y, gains Y, path none | VBALL stock | not wired | VLALL hook |
| 200 | Pichimon | 1 | 1 | PICH.MMD, LBA 163552, 43,896 B, new | 1 slot | req blank, gains Y, path Y; to Bukamon | VBALL new | wired, no entry | VLALL hook |
| 201 | Bukamon | 2 | 1 | BUKA.MMD, LBA 163574, 49,324 B, new | 1 slot | req blank, gains Y, path Y; from Pichimon; to Gomamon, Crabmon, Gizamon | VBALL new | wired, no entry | VLALL hook |
| 202 | Gomamon | 3 | 2 | GOMA.MMD, LBA 163599, 99,712 B, new | 8 slots; finisher 95 | req Y, gains Y, path Y; from Bukamon | VBALL new | wired, no entry | VLALL hook |
| 203 | Crabmon | 3 | 1 | CRAB.MMD, LBA 163648, 67,308 B, new | 8 slots; finisher 66 | req Y, gains Y, path Y; from Bukamon | VBALL new | wired, no entry | VLALL hook |
| 204 | Gizamon | 3 | 3 | GIZA.MMD, LBA 163681, 57,872 B, new | 8 slots; finisher 66 | req Y, gains Y, path Y; from Bukamon | VBALL new | wired, no entry | VLALL hook |
| 205 | Leafmon | 1 | 1 | LEAF.MMD, LBA 163710, 46,560 B, new | 1 slot | req blank, gains Y, path Y; to Minomon | VBALL new | wired, entry: egg | egg (DOOA), VLALL hook |
| 206 | Minomon | 2 | 1 | MINO.MMD, LBA 163733, 71,444 B, new | 1 slot | req blank, gains Y, path Y; from Leafmon; to Wormmon | VBALL new | wired | VLALL hook |
| 207 | Wormmon | 3 | 2 | WORM.MMD, LBA 163768, 97,080 B, new | 8 slots; finisher 76 | req Y, gains Y, path Y; from Minomon; to Stingmon, Shadramon, Quetzalmon | VBALL new | wired, entry: starter | starter table, VLALL hook |
| 208 | Floramon | 3 | 1 | FLOR.MMD, LBA 163816, 98,496 B, new | 8 slots; finisher 98 | req Y, gains Y, path none | VBALL new | not wired | VLALL hook |
| 209 | Monmon | 3 | 1 | MONM.MMD, LBA 163865, 84,912 B, new | 8 slots; finisher 91 | req Y, gains Y, path none | VBALL new | not wired | sleep special case, VLALL hook |
| 210 | Stingmon | 4 | 2 | STNG.MMD, LBA 163907, 92,856 B, new | 11 slots; finisher 110 (repurposed); own EFE slot 185 | req Y, gains Y, path Y; from Wormmon; to H-Kabuterimon | VBALL new | wired | EFE remap, VLALL hook |
| 211 | Shadramon | 4 | 3 | SHDR.MMD, LBA 163953, 87,088 B, new | 11 slots; finisher 110 (repurposed); own EFE slot 186 | req Y, gains Y, path Y; from Wormmon; to H-Kabuterimon | VBALL new | wired | EFE remap, VLALL hook |
| 212 | Tuskmon | 4 | 3 | TUSK.MMD, LBA 164033, 89,024 B, new | 12 slots; finisher 104 | req Y, gains Y, path Y; from Guilmon | VBALL stock | wired | VLALL hook |
| 213 | DarkTyrannomon | 4 | 3 | DTRN.MMD, LBA 164077, 93,452 B, new | 11 slots; finisher 58; own EFE slot 188 | req Y, gains Y, path Y; from Guilmon | VBALL stock | wired | EFE remap, VLALL hook |
| 214 | Grizzlymon | 4 | 2 | GRIZ.MMD, LBA 164123, 89,240 B, new | 8 slots; finisher 91 | req Y, gains Y, path Y; from Renamon | VBALL stock | wired | VLALL hook |
| 215 | Gatomon | 4 | 2 | GATO.MMD, LBA 164167, 99,984 B, new | 11 slots; finisher 112 (repurposed); own EFE slot 189 | req Y, gains Y, path Y; from Renamon | VBALL new | wired | EFE remap, VLALL hook |
| 216 | Angewomon | 5 | 1 | AGW3.MMD, LBA 164216, 99,720 B, new | 11 slots; finisher 82 | req Y, gains Y, path none | VBALL stock | not wired | VLALL hook |
| 217 | Angewomon | 5 | 1 | AGW2.MMD, LBA 164265, 99,872 B, new | 11 slots; finisher 91; 6 moves on no EFE list of its type | req Y, gains Y, path none | VBALL stock | not wired | VLALL hook |
| 218 | Angewomon | 5 | 1 | AGWC.MMD, LBA 164314, 99,236 B, new | as 217 | req Y, gains Y, path none | VBALL stock | not wired | VLALL hook |
| 219 | Angewomon | 5 | 1 | AGWS.MMD, LBA 164363, 100,204 B, new | as 217 | req Y, gains Y, path none | VBALL stock | not wired | VLALL hook |
| 220 | Quetzalmon | 4 | 2 | QTZL.MMD, LBA 163996, 74,736 B, new | 11 slots; finisher 69; own EFE slot 187 | req Y, gains Y, path Y; from Wormmon; to H-Kabuterimon | VBALL stock | wired | EFE remap, VLALL hook |
| 221 | Jyarimon | 1 | 1 | JYAR.MMD, LBA 164412, 34,832 B, new | 1 slot | req blank, gains Y, path Y; to Gigimon | VBALL stock | wired, entry: egg | egg (DOOA), VLALL hook |
| 222 | Gigimon | 2 | 1 | GIGI.MMD, LBA 164430, 70,040 B, new | 1 slot | req blank, gains Y, path Y; from Jyarimon; to Guilmon | VBALL stock | wired | VLALL hook |
| 240 | Renamon (guide NPC) | 3 | 2 | RNPC.MMD, LBA 162929, 30,884 B, new | 8 slots; finisher 59 | req Y, gains Y, path none | VBALL stock | not wired; placed on ROOM08/10/11 | VLALL hook |
| 300 | Glimhigh | 3 | 2 | GLHI.MMD, LBA 164465, 84,972 B, new | 8 slots; finisher 101 | req Y, gains Y, path none | VBALL stock | not wired, no reference found | VLALL hook |

Totals:
- 43 new MMDs (3,457,668 B) and 3 stock models reused (Glimmon, Glimkoro, Glimmeta).
- 43 new skeletons, stored in 1.5's executable at `0x8012CEB4`+ (the space stock `DIGIMON_DATA` vacated). Glimmon,
  Glimkoro and Glimmeta reuse stock skeletons `[disc]`.
- Every move slot in the table is a stock technique id (0-121). Glimhigh's 101 is not new either.
- Species changed below 180: only 114 (Veemon), plus a move swap on 11, 87 and 135 (108 → 65, freeing 108) `[disc]`.

## Evidence

### Moves

- **What "new" means here:**
  - 1.5 grew the technique table from 122 to 178 entries.
  - It moved `MOVE_DATA` from `0x8012623C` to `0x8012ABEC` (stock `EVO_REQ_DATA`'s space) and `MOVE_NAMES` from
    `0x80126054` to `0x8011CE60` (stock `DIGIMON_SKELETONS`' space).
  - It raised `drawMoveName`'s bound from `slti 0x79` to `0xB2` at `0x8010FC0C` `[code]`.
- **Real new rows:** one, id 122 "Pyro Sphere". No species lists it and the learn table is unchanged. Rows 123-177
  copy a Fresh-stage stock move as placeholders `[disc]`.
- **Repurposed rows:** three.
  - 108 becomes "Rookie Finish". Stock: Party time, used by Numemon and Geremon (11, 87, 135); 1.5 moved those three
    to the duplicate at 65.
  - 110 becomes "Champion Finish". Stock: a zero dummy.
  - 112 becomes "Triple Finish". Stock: unused.
  - Each has new data and a generic name. On stock only 110, 112 and 121 are unused by any species `[disc]`.
- **Effects:** EFEDAT.EFE grew from 122 to 190 slots of 10 sectors (+1,392,640 B) `[disc]`.
  - Slot 122 is Pyro Sphere's.
  - 123-177 are all zero.
  - **178-189 are 12 per-species effects.**
  - 1.5 also rewrote the stock slots 59, 108, 110 and 112. So 1.5's EFEDAT cannot be served whole on stock: slots
    below 122 must stay stock and 122+ come from 1.5.
- **How 1.5 picks a per-species effect:**
  - `loadBattleData` (`0x800E7A0C`) and `STD_combatSetup` (`0x8005F108`) call helpers at `0x801F9840` and
    `0x801F98B8`.
  - For a species 180-383 the helpers read a u16 at `0x801F07E0 + 2*(type-180)`: move in bits 9+, a two-hit flag in
    bit 8, slot index in the low byte. On a move match they use effect id `0x1B2 + index` `[code]`.
  - VS has no call to them, so versus mode uses the generic effect even on 1.5 `[code]`.
  - The effect-id bound `slti 0x17A` became `0x2B2` in BTL (`+0x1242C`), STD (`+0x1AB14`) and VS (`+0x10BE4`) `[code]`.
  - The remap entry's bit 8 drives a second hit in `BTL/STD_calculateDamage` (`0x801F0640`); only Growlmon sets it
    `[code]`.
- **List coverage:** each of the 12 remapped effects lists its species' `ORIGINAL_TYPE` `[disc: Disc.efe_lists on slots
  178-189]`. Without the remap:
  - ExVeemon and Flamedramon (92), Stingmon and Shadramon (110) and Gatomon (112) have a finisher on no effect list of
    their type, so it would only animate `[disc]`.
  - Angewomon 217-219 have six moves on no list even with it.
- **Names:** the per-species finisher names ("Pyro Beam", "Koyosetsu" ...) sit in the last 16 bytes of the new MMD
  files `[disc]`. The code that draws them is presumably the move-screen code 1.5 put in the vacated table space
  (`0x801228F0`, `0x801266F8`) `[inferred]`.
- **On stock, no relocation is needed for moves:**
  - Move 11, 87 and 135 from 108 to 65, as 1.5 does. Stock 65 and 108 have identical move data, and 65's effect list
    holds types 11 and 135; Geremon's `ORIGINAL_TYPE` is 11. The effect scripts themselves differ (5,045 bytes), so the
    animation may change `[disc]`.
  - Then write 1.5's 108, 110 and 112 rows and names in place. Id 121 is not an option: battle code fires a finisher
    only for ids 0x3A-0x70 (`battle_main.c:620`), and stock slot 121 has no name and filler effect bytes
    `[decomp][disc]`.
  - Slot 59, which Veemon, SnowAgumon and the guide NPC finish with, was rewritten by 1.5. Its species list is the
    same on both discs (and holds their type, 3), so the stock effect would play `[disc]`.
  - Effects 178-189 come in through a `getEFEDATEntry` hook (`0x800AEFF4`, one function; EFEDAT is located by
    `CdSearchFile`, not the file table: `efe.c:1016-1051`) plus the three bound words `[decomp][code]`.
  - If 1.5's table were relocated instead, it would cost `MOVE_DATA`'s 133 sites (EXE 12, BTL 38, STD 46, VS 36, EVL 1)
    and `MOVE_NAMES`' 18 (EXE 10, BTL 4, STD 1, TRN 2, VS 1) `[code]`.

### Tables indexed by species that the roster does not relocate today

Site counts come from `scan_image` over the stock EXE code and all 16 overlays `[code]`. **Completeness check:** for
every overlay 1.5 changed in place, 1.5 retargeted exactly this many sites: `DIGIMON_DATA` EXE 101, BTL 42, STD 63,
VS 39, EVL 30, TRN 10, MURD 5, TRN2 3, ENDI 2, FISH 1. DOOA's 8 could not be compared, because 1.5 replaced the whole
overlay.

| Table | Stock | Rows | Sites | 1.5 moved it to |
|---|---|---|---|---|
| `DIGIMON_DATA` | `0x8012CEB4` | 180 × 0x34 | **304** (EXE 101, STD 63, BTL 42, VS 39, EVL 30, TRN 10, DOOA 8, MURD 5, TRN2 3, ENDI 2, FISH 1) | `0x801F4300`, 384 rows |
| `DIGIMON_SKELETONS` | `0x8011CE60` | 180 ptrs | 3 (EXE, EVL, DOOA) | `0x801209D4` |
| `PTR_DIGIMON_FILE_NAMES` | `0x8011D19C` | 180 ptrs | 4 (`loadMMD` ×2, `loadMMDAsync`, `applyMMD`) | `0x80120FD4` |
| `ORIGINAL_DIGIMON_TYPES` | `0x8012A84C` | 180 × i16, bound `slti 0xB1` | 1 | `0x801225A0`, bound `0x17F` |
| `DIGIMON_VBALL_SOUND_ID` | `0x80127F40` | 180 × u8 | 2 | `0x8011D19C`, 384 |
| `DIGIMON_VLALL_SOUND_ID` | `0x80127EFC` | 66 × u8, only 1..0x41 read | 2 | not moved; hook at `0x800E91AC` and `loadPartnerSounds` reads `0x801F924C` for 180+ |
| ALLTIM.TIM (disc) | LBA 950 | 180 × 9 sectors, read at type × 9 (`loadDigimonTexture` `0x800A1D40`) | by name | LBA 165772, 301 rows |
| VBALL.VHB / VLALL.VHB (disc) | 71 / 16 sections | by sound id | by name | +24 / +24 sections, append-only |
| MMD dir digit | `type/30 + '0'` inline | | 4 | byte table `0x801FCBC0` |

Notes on these tables:
- **ALLTIM, VBALL, VLALL** are append-only on 1.5 except ALLTIM row 114 `[disc]`. So the file-table hook can hand
  out 1.5's whole files. Veemon needs a row redirect inside `loadDigimonTexture`, because ALLTIM is read by row, not
  by name.
- **The MMD directory digit is harmless on stock.** `lookupFileTable` matches the base name only (`file.c:16-41`), so
  `\MMD6\GUIL.MMD` finds `GUIL.MMD` `[decomp]`.
- **Every other stock table 1.5 moved is a partner-line or menu table.** The roster already relocates the partner-line
  ones: EVO_REQ, GAINS, PATHS, RAISE, ITEM_TAKE, chart boxes, both training-animation tables. The menu ones are the chart
  colours `0x80124A84`, `MOVE_LEARN_CHANCES` and the file table `[code: census of every stock lui/lo pair whose target
  changed]`. Those ten roster tables grow from 180 to 256 rows by changing `N_TYPES`, but the arena does not fit:
  about 31 KB for the ten with 24-byte path rows, ~19 KB for the new tables, ~14 KB of shatter scratch, ~64 KB in all,
  against today's 32 KB. The 1 MiB mod memory (`mod_memory.h`) has room. Other mods' allocations would shift
  `[code][inferred]`.

### Byte-size assumptions

There are two limits, not one.
- **Signed byte, ids ≤ 127:** `EVOLUTION_PATHS` (`int8 from[5], to[6]`, `lb`, -1 terminator). All the roster's species
  are ≤ 114, so they never met this limit. Readers:
  - stock: 9 lui/lo sites in `renderEvoChartDetail` and the In-Training, Rookie and Champion choosers;
  - 1.5's rewrite: 17 + 29 + 29 words in those choosers, plus the chart `[code][decomp]`.
- **Unsigned byte, ids ≤ 254 (0xFF is "none"):**
  - the roster's save block (+4E8 true type, u8);
  - pstats 4 and 5;
  - Battle Mode `RegisteredDigimon.digimonId`;
  - `CardData.digimonId`;
  - `scriptSetDigimon(uint8_t type, ...)`;
  - `EVOLUTION_ITEM_TARGET` (u8);
  - `DIGIMON_DATA.moves` (u8 move ids, 0xFF = empty).

  `[decomp script.h:187, vs.h:29, overworld.c:173, item.c:1923; dw_roster_saves.c]`. The save's `partnerType` is an
  int32 (`main.h:16`). So 180-254 is safe in every byte field. Glimhigh (300) cannot be saved, placed by a script or
  registered on stock. 1.5 itself caps its market at 0xFF for the same reason (`gen_market.py` `DW15_TOP`).
- **Species ceiling checks (0xB4 / 0xB0):**
  - Five are real: `loadMMD` `0x800A1F98`, `getEntityModelComponent` `0x800A258C`, `loadMMDAsync` `0x800A2840`,
    `applyMMD` `0x800A2A70` (all `slti 0xB4`), and `getOriginalType` `0x800D9A44` (`slti 0xB1`). 1.5 raised all five
    `[code]`.
  - The other 20 EXE hits are screen coordinates, text positions and timers (`tickSleepMechanics`,
    `tickHungerMechanics`, menus, `drawString2`).
  - The overlay hits are the HUD bound `cx >= 0xB5` (`battle_hud.c:827`, `std_hud.c:861`, `vs_hud.c:1069`) and UI
    positions in MOV/TRN/TRN2 `[code][decomp]`.
- **Raised flags:** the roster's trigger bank holds 63-145 (`0x2CD`-`0x31F`, the end of `triggers[100]`;
  `dw_roster_flags.c`). There is no free trigger id for 180+. 1.5 records nothing for 180+ either: its
  `setDigimonRaised` (`0x801F0D40`) returns early. So parity means no flag, which only affects the evolution score
  bias and the chart `[code]`.

### Models

- **How a model is found.** `loadMMD` takes the name from `PTR_DIGIMON_FILE_NAMES[type]`, builds
  `\CHDAT\MMD<type/30>\<name>.MMD` and gets the size and LBA from `lookupFileTable`, which walks `FILE_OFFSET_TABLE`
  by base name `[decomp model.c:3356-3440, file.c:16-41]`.
- **The existing filter hook works for MMDs as it does for MMM.DAT maps.** `dw_newmaps.c` hooks `lookupFileTable`
  (`0x800A31F8`) and answers listed names with (LBA, size), and `readFile` reads whole sectors.
  - For the 43 names, answer 1.5's LBAs (162798-164506). A 4-byte name pointer per type in the grown file-name table
    makes `loadMMD` ask for them `[code]`.
  - The hook serves only a lookup. The sectors must exist on the served disc, which brings back risk 2.
  - Partner buffer: 0x18800 B. The largest new MMD is 100,308 B, 49 whole sectors, exactly 0x18800. Enemy models come out of the 197,520 B map heap
    (GAME.md 3.11). Most new models are 85-100 KB, so at most one new species per enemy screen `[inferred]`.

### Sounds and voices

- **VBALL** (praise, scold, sleep and so on; 7 sectors per section) is species-indexed through
  `DIGIMON_VBALL_SOUND_ID`. 1.5 appended sections 71-94 and gives 24 of the 46 their own (114 → 71, the rest marked
  "VBALL new"). The others point at stock sections `[disc]`.
- **VLALL** (15 sectors per entry; read by EVL during evolution and by DOOA) has a stock table for species 1-65 only.
  Every other species gets entry 15. 1.5 appended entries 16-39 and hooks `loadVLALL` and `loadPartnerSounds` to read
  `0x801F924C` for 180+ (bit 7 = use stock entry) and to give 114 entry 16 `[code][disc]`.
- Both files are append-only, so they can be served whole.

### What else rides on 1.5's code

61 jumps lead from stock code into 1.5-only code. That is 54 in the EXE, 4 in EVL, 2 in STD and 1 in BTL, counting
changed `j`/`jal` words whose targets are in the three copied blocks or in stock table space 1.5 vacated (`0x80120400`,
`0x801228F0`, `0x801264CC`-`0x801266F8`, `0x8012A84C`) `[code]`. By purpose:

- **Needed for the new species themselves.** The import must reimplement these:
  - model ceiling and directory digit: `loadMMD`/`loadMMDAsync`/`applyMMD`;
  - flattened-sprite table for 180+ (`renderFlatDigimon` → `0x801F0100`, table `0x801F0200`);
  - VLALL (`loadVLALL`, `loadPartnerSounds`);
  - the effect remap (`loadBattleData`, `STD_combatSetup`) and the two-hit damage (`BTL/STD_calculateDamage`);
  - EVL's gains-row choice for targets 66-179 vs 180+ (`EVL_applyEvolution` ×3, `getEvoSequenceState` ×4);
  - the shatter bound (`EVL_buildShardSet` → `0x801F9160`);
  - a sleep-animation special case for ExVeemon and Monmon (`partnerTickSleep` → `0x801F9F80`);
  - the widened choosers (`get*EvolutionTarget` ×4; the In-Training, Rookie and Champion hooks only reload MODTBL and
    re-enter the widened stock body);
  - `set`/`hasDigimonRaised`.
- **Eggs.** `DOOA_REL.BIN` grew (30,892 → 33,912 B) and moved to LBA 170406 in 1.5's file table. `TAMA.TIM` was
  rewritten and grew. The stock `REINCARNATE_BABY_TYPE` (`0x80134BAC`, four entries) is unchanged, so the 8-egg
  logic is in 1.5's DOOA `[disc][code]`. Reachable only this way: Chicomon, Leafmon, Pabumon, Jyarimon, and everything
  after them for a player who did not start with that line.
- **New-game partner.** `initializePartner` reads a starting-move table at `0x801F9F60` with entries for 114, 207,
  197 and 184 (Veemon, Wormmon, Renamon, Guilmon) `[code]`. Where the new-game answers pick the partner was not
  located; probably DG.SCN `[inferred]`. The jump to `0x80120400` sits in `drawGlyph` (fonts), not in the new-game code.
- **Glimpup Gem.** Item 127 (stock Metalbanana) writes target 114 in `handleEvoItems`. `partnerWillRefuseItem`
  (→ `0x801F0C60`) allows it for Agumon `[code][disc]`. It clashes with the roster's Metalbanana fix.
- **The 4-page chart.** Seven hooks in `renderEvoChartDetail`, six in `renderEvoChartView` and nine in
  `tickPlayerMenu`, into `0x801F0600`, `0x801F91x0` and the `0x8008Fxxx` part of MODTBL. The box table at `0x801215D4`
  has 140 rows. ETCTIM.BIN has 6 sectors changed in place and 17,728 B appended `[code][disc]`. The stock chart draws
  62 boxes only (`i < 0x3E`, `game_menu.c:3394`), so imported species, like the roster's 51, would not appear on it
  `[decomp]`.
- **Second tech page, care-mistakes display, fonts:** `equipMove`, `getEquippedSlot`, `hasMove`, `learnMove`,
  `renderDigimonMovesSelected`, `renderDigimonMoveBox`, `renderDigimonStatsView`, `drawGlyph`. Also the Renamon guide
  and Biyomon transport, which are DG.SCN and map edits. None of these is needed for "Digimon only".
- **Per-species "1.5 chooser" at `0x801F9940`:** it is only `getFreshEvolutionTarget`. It reloads MODTBL, then takes
  the first entry of the path row's `to[]` (type 1 defaults to 2) `[code]`. The In-Training, Rookie and Champion
  choosers are the stock algorithm on 1.5's wide rows. There is no special evolution logic per species: DarkTyrannomon's
  "at least N care mistakes" is the stock flag 0 on its requirement row `[code][disc]`.

### Left open

- Where exactly 1.5 draws the MMD-tail finisher names (`0x801228F0`/`0x801266F8` not disassembled in full).
- What `0x801F9E60` (called from `gameLoop`, compares two words against `"GUAR"`/`"!KTS"`-like constants) guards.
  It does not look species-related.
- The 1.5 DOOA egg table's address (the egg ids are not stored as a plain u8 or i16 array).
- Whether the roster's other Expansion-1 users tolerate a larger arena (allocation order).
- Nothing was run in the game.
