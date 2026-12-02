#!/usr/bin/env python3
"""Real Digimon World 1.5 saves for the 1.5 save converter's tests (Part 6, docs/superpowers/specs/
2026-12-02-dw15-saves-retire-design.md), made through the game's own save routine while dw.1_5 still runs. They live in
C:/Users/boura/dw15-fixtures/ (never committed, never in the build folder: once dw.1_5 is gone they cannot be remade).

The other fixtures come from tools/verify_roster_saves.py save --dw15 (a 1.5 Champion partner, Sukamon holding a 1.5 id
in pstat 5, a roster-15 partner, each with a registration) and a copy of saves/dw15/card1.mcd (real-veemon).

  gemtech  plain 1.5 with Save Anywhere, from real-veemon's card: 5 Glimpup Gems (item 127) put in the bag and two 1.5
           techniques marked learned (moves 122 and 134: learned bits 58 and 70, the 16 B at PARTNER + 0x58, as 1.5's
           learnMove sets them), then saved through the field menu -> gemtech/cards/dw15/card1.mcd.

  python tools/make_dw15_fixtures.py gemtech --build <abs build-debug> --port 19810
"""
import argparse
import os
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dwgame import Game  # noqa: E402
from field_drive import HOUR, Field, TRI_STATE, MENU_CURSOR, CURRENT_MENU, YES_NO  # noqa: E402
from verify_roster_saves import DW15_ONLY, SAVE_ANYWHERE  # noqa: E402
from verify_roster_training import idle  # noqa: E402

FIXTURES = "C:/Users/boura/dw15-fixtures"
PARTNER, PARA = 0x801557A8, 0x80138460
INVENTORY = 0x8013D474            # types[30], amounts[30], names[30], size (0x5B B)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("case", choices=("gemtech",))
    ap.add_argument("--build", required=True)
    ap.add_argument("--port", type=int, default=19810)
    a = ap.parse_args()
    out = os.path.join(FIXTURES, a.case)
    cards = os.path.join(out, "cards")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(cards, "dw15"))
    shutil.copy(os.path.join(FIXTURES, "real-veemon", "card1.mcd"), os.path.join(cards, "dw15", "card1.mcd"))
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read()
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
        return cond

    try:
        open(state, "w").write(DW15_ONLY + SAVE_ANYWHERE)
        g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port, memcard_dir=cards,
                        extra_args=["--headless-opengl"], log_path=os.path.join(out, "game.log"))
        try:
            f = Field(g, check, dw15=True)
            f.enter()
            check(struct.unpack("<i", g.d.read(PARTNER, 4))[0] == 114, "the real Veemon save continued")
            inv = bytearray(g.d.read(INVENTORY, 0x5B))
            k = next(i for i in range(30) if inv[30 + i] == 0)
            inv[k], inv[30 + k] = 127, 5
            inv[0x5A] = max(inv[0x5A], k + 1)
            g.d.write_bytes(bytes(inv), INVENTORY)
            learned = bytearray(g.d.read(PARTNER + 0x58, 16))
            for bit in (58, 70):
                learned[bit // 8] |= 1 << (bit % 8)
            g.d.write_bytes(bytes(learned), PARTNER + 0x58)
            wake = struct.unpack("<h", g.d.read(PARA + 8, 2))[0]
            for _ in range(30):
                g.d.write_bytes(struct.pack("<hh", (wake + 1) % 24, 0), HOUR)
                g.advance(60)
                if not g.para_condition & 1 and idle(g):
                    break
            g.route("6:triangle,40:none")
            check(f.wait_for(lambda: f.i32(TRI_STATE) == -1, 10), "field menu open")
            g.route("6:left,20:none")
            check(struct.unpack("<h", g.d.read(MENU_CURSOR, 2))[0] == 6, "cursor on Save")
            g.route("6:cross,30:none")
            check(f.wait_for(lambda: f.i32(CURRENT_MENU) == 0x45, 10), "save prompt open")
            if g.d.read(YES_NO, 1)[0] != 0:
                g.route("6:up,20:none")
            g.route("6:cross,30:none")
            f.wait_for(lambda: f.i32(CURRENT_MENU) in (-1, 3, 0x42, 0x46), 20)
            check(f.i32(CURRENT_MENU) == -1, "saved without a card error")
            time.sleep(1)
        finally:
            g.shutdown()
    finally:
        open(state, "wb").write(keep)
    print("RESULT gemtech: %s" % ("PASS" if not fails else "FAIL %s" % fails), flush=True)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
