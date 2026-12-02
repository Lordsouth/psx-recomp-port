#!/usr/bin/env python3
"""Read Digimon World memory cards as this port writes them (Part 6, docs/superpowers/specs/
2026-12-02-dw15-saves-retire-design.md; docs/GAME.md, the save layout): the saves on a card and the fields the 1.5 save
converter reads. Stock and 1.5 cards share the layout.

  python tools/dw15_cards.py <card.mcd> [...]   prints each save's fields
"""
import os
import struct
import sys

BLOCK = 0x2000
PAYLOAD = (0x200, 0x1100)       # the two copies of the 0xF00 B payload in a save's block


def saves(card):
    """[(slot, block, payload bytes of copy 0)] of a 128 KB card image: directory frames 1-15, state 0x51 in use."""
    out = []
    for n in range(1, 16):
        frame = card[0x80 * n:0x80 * (n + 1)]
        state = struct.unpack_from("<I", frame, 0)[0]
        name = frame[0x0A:0x0A + 20].split(b"\0")[0].decode("ascii", "replace")
        if state == 0x51 and name.startswith("BASLUS-01032DMR"):
            slot = int(name[-1], 16)
            out.append((slot, n, card[n * BLOCK + PAYLOAD[0]:n * BLOCK + PAYLOAD[0] + 0xF00]))
    return out


def checksum(p):
    """createSavegameChecksum: the byte sum of payload 0..0x4E3 and 0xA00 B from +0x500 (main_menu.c:5004-5014)."""
    return sum(p[:0x4E4]) + sum(p[0x500:0xF00]) & 0xFFFFFFFF


def triggers(p):
    return {n for n in range(800) if p[0x385 + n // 8] >> (n % 8) & 1}


def fields(p):
    inv = [(p[0x40C + i], p[0x42A + i]) for i in range(30) if p[0x40C + i] != 0xFF and p[0x42A + i]]
    regs = [p[0x500 + i * 0x40 + 0x1C] for i in range(40)]
    return dict(partner=struct.unpack_from("<i", p, 0x1B8)[0], learned=p[0x1BC:0x1CC].hex(), moves=p[0x27C:0x280].hex(),
                money=struct.unpack_from("<i", p, 0x1B4)[0], pstat4=p[0x3ED], pstat5=p[0x3EE], items=inv,
                inv_size=p[0x466], regs=[r for r in regs if r not in (0, 0xFF)], screen=struct.unpack_from("<h", p, 0x49A)[0],
                triggers=sorted(triggers(p)), checksum_ok=checksum(p) == struct.unpack_from("<I", p, 0x4FC)[0],
                spare=p[0x4E1:0x4FC].hex())


def main():
    for path in sys.argv[1:]:
        card = open(path, "rb").read()
        print("== %s" % path)
        for slot, block, p in saves(card):
            print("slot %d (block %d): %s" % (slot, block, fields(p)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
