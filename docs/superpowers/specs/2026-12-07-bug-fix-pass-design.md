# Bug-fix pass after the 8-part content plan: design

The owner chose a bug-fix pass before new content ("Bug-fix pass first", 2026-12-07) and has delegated every design
decision. The goal is what players meet: things that break, stall or feel slow in a normal playthrough with the port's
own content on. Small, verified fixes; nothing new for modders.

## Goals (ranked by what a player meets)

1. **A tournament with a converted Digimon as partner runs round 2 without a button press.** Today the cup stops on the
   partner's stat screen (round 2's intro) until CONFIRM (GAME.md 15.7, INTERNALS 9). `STD_runIntro` waits on
   `animFlag & 1` or CONFIRM; the finisher lend is ruled out (a run with no `[finisher]` stalls too). Working theory:
   a converted model's intro animation never sets its end flag.
2. **The converted Ultimate's second move (animation 47, tech 45) casts.** Today it never does, even forced as a command
   with MP, range and distance ruled out (INTERNALS 9). It may share goal 1's cause (an animation a converted model
   cannot finish or lacks); the fix lands where the cause is (converter, model serving or runtime), and the converter's
   output for every converted Digimon is rechecked if the converter changes.
3. **The Item Keeper lag** (Reddit report: heavy lag in ROOM02, row 211, with Smooth 60 off) is reproduced or bounded:
   measure CPU-ms per frame there against a plain room over the settings a player can pick (renderer, internal
   resolution, VSync). Fix a hotspot if one shows; if none, record the measured bound and what a player report would
   need to say.
4. **The Tech screen's per-frame cost** (the finisher lend on each draw, Part 3 Phase B parked minor) is measured;
   fixed only if it costs a visible share of the frame (over 1 ms at 1x on this machine), else closed with the number.
5. **Part 7's deferred minors that a player can see:** the save-converter hand-back that can leave a bare record entry;
   the "not converted" toast shown when the report file is only unwritable; skip/ERROR log lines repeated on every
   fill when slots run out. Plus stale known-issue text: INTERNALS 9's evo-chart icons entry (the Part 2 chart lays
   itself out), the `moves_text` "never acts" note, CONTENT.md's "Planned (items and maps, parts 7-8)" bullet.

## Non-goals

- New content types, new modder features, a release or push (a release is the owner's word).
- Test-harness transport (the 10060 drops), widescreen's Birdra columns, the untraced glyph-pack stall: not player-facing
  or not reproducible; they stay in INTERNALS 9.

## Anti-goals

- A fix that only masks a symptom (e.g. auto-pressing CONFIRM in round 2) without the cause traced.
- Any change that breaks stock behaviour, saves, or the mods-compatible-with-everything rule.
- A "fixed" claim without a game run that shows it.

## Constraints

The standing project rules (silent harness runs, one test chain at a time, guarded patches, THE INVARIANT, generators own
manifests, game knowledge in GAME.md with proof tags, no game data in the repo, exact-path `git add`, state.toml md5
9601ce2354f425a964a51923eb474673) bind every task; the plan's Global Constraints list them.

## Approach

One branch (`fix/bugfix-pass` from main 9870e93), one task per goal, run subagent-driven with a review per task, a full
sweep and a whole-branch review at the end, merged on the owner's "Merge it". Goals 1 and 2 are investigated in order:
goal 2's task starts from goal 1's finding. Each investigation task begins with a reproduction step and stops to report
if the bug does not reproduce, rather than fixing blind.

Approaches considered: (a) one task per bug, in rank order (picked: each fix is reviewed on its own, and a dead end on
one bug does not hold the others); (b) one combined investigation of goals 1-2 then fixes (rejected: couples an unknown
to a known); (c) fix only goals 1-2 (rejected: the owner asked for a pass, and 3-5 are cheap).
