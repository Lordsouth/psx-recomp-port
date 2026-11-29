#!/usr/bin/env python3
"""Make a seed memory card whose save is IN THE WORLD, so CONTINUE drops straight into Jijimon's house.

The usual seed (hdb-rewind) holds a save made at the very start of the game: every CONTINUE on it plays Jijimon's
opening questions, the name entry and the arrival scene, about 150 crosses and 75 s of wall time per launch. This
plays that opening once on the source seed, saves with Save Anywhere the moment the player is in control (the game's
own save, at the hour the opening left), and writes card1.mcd (and the source's card2.mcd) to --out.

  check: CONTINUE on the source seed and on --out, save each at once, and compare the two saves byte for byte
  (offsets that differ are listed; only the clock and the minute counters should). Proof that the new seed starts
  the game where the old one's opening ended.

  py tools/make_world_seed.py make  --build <abs build-debug> --seed <abs source dir> --out <abs new dir> --port 17400
  py tools/make_world_seed.py check --build <abs build-debug> --seed <abs source dir> --out <abs new dir> --port 17400
Game data stays outside the repo: --out is never inside it. Runs are silent (Game.launch).
"""
import argparse
import os
import shutil
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from field_drive import HOUR                          # noqa: E402
from verify_content import Run                        # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAVES = ('\n[[package]]\nid = "dw.vanilla.qol"\nversion = "1.0.0"\n\n'
         '[[feature]]\npackage_id = "dw.vanilla.qol"\nid = "save-anywhere"\nenabled = true\n')
SAVE_ID = b"BASLUS-01032DMR0"


def slot_save(card):
    """Slot 1's save payload: the directory frame naming the game, then its block from +0x200 (field_drive.save_here)."""
    blk = next(i for i in range(1, 16) if card[i * 128 + 10:i * 128 + 26] == SAVE_ID)
    return card[blk * 0x2000 + 0x200:(blk + 1) * 0x2000]


def continue_and_save(a, seed, name):
    """CONTINUE on seed, Save Anywhere at the hour the game is at, return (card1 bytes, wall s to control)."""
    state = open(os.path.join(a.build, "mods", "state.toml"), "rb").read()
    r = Run(argparse.Namespace(build=a.build, seed=seed, port=a.port), name, SAVES)
    try:
        t0 = time.time()
        r.f.enter()
        took = time.time() - t0
        hour = struct.unpack("<h", r.g.d.read(HOUR, 2))[0]
        r.f.save_here(r.cards, r.out, lambda *x: None, hour=hour)
        if r.fails:
            raise SystemExit("save failed: %s" % r.fails)
        return open(os.path.join(r.cards, "card1.mcd"), "rb").read(), took
    finally:
        r.g.shutdown()
        open(os.path.join(a.build, "mods", "state.toml"), "wb").write(state)
        shutil.rmtree(r.out, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("make", "check"))
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=r"C:\Users\boura\hdb-rewind")
    ap.add_argument("--out", default=r"C:\Users\boura\hdb-world")
    ap.add_argument("--port", type=int, default=17400)
    a = ap.parse_args()
    for p in (a.build, a.seed, a.out):
        if not os.path.isabs(p):
            raise SystemExit("%s: pass an absolute path (the game runs from the build dir)" % p)
    if os.path.abspath(a.out).lower().startswith(ROOT.lower()):
        raise SystemExit("--out is inside the repo: a memory card is game data")
    if a.mode == "make":
        card, took = continue_and_save(a, a.seed, "world_seed")
        os.makedirs(a.out, exist_ok=True)
        open(os.path.join(a.out, "card1.mcd"), "wb").write(card)
        if os.path.exists(os.path.join(a.seed, "card2.mcd")):
            shutil.copy(os.path.join(a.seed, "card2.mcd"), a.out)
        print("RESULT make: wrote %s (the opening took %.1f s)" % (a.out, took), flush=True)
        return 0
    old, t_old = continue_and_save(a, a.seed, "world_seed_old")
    a.port += 1
    new, t_new = continue_and_save(a, a.out, "world_seed_new")
    so, sn = slot_save(old), slot_save(new)
    diff = [i for i in range(min(len(so), len(sn))) if so[i] != sn[i]]
    runs, start = [], None
    for i, j in zip(diff, diff[1:] + [None]):
        start = i if start is None else start
        if j != i + 1:
            runs.append("0x%X-0x%X" % (start, i) if i > start else "0x%X" % i)
            start = None
    print("CONTINUE to control: source %.1f s, new %.1f s" % (t_old, t_new), flush=True)
    print("saves differ at %d bytes in %d runs: %s" % (len(diff), len(runs), ", ".join(runs[:60])), flush=True)
    print("RESULT check: %s" % ("SAME" if not diff else "DIFFERS (read the runs)"), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
