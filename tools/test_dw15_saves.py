#!/usr/bin/env python3
"""Offline tests of the 1.5 save converter (content/dw15_saves.{h,cpp}, Part 6 Phase A) through
`content_check convert-saves`, on the real 1.5 saves in C:/Users/boura/dw15-fixtures/ (tools/make_dw15_fixtures.py)
and cases patched from them: every rule's report line, both payload copies and their checksum, the record entry, the
card's move slots valid for the stand-in, the bag after the Glimpup Gems, the roster bank and 'RS' hash, the marker,
a second run converting nothing, a changed save converting again, a stock save untouched, a full card skipped, copy 0
broken.

  python tools/test_dw15_saves.py --build <abs build-debug> [--dw15 <1.5 image>]
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dw15_cards import BLOCK, PAYLOAD, checksum, fields, saves, triggers  # noqa: E402
from dw_tables import DEFAULT_BIN, Disc  # noqa: E402
from verify_moves import payload_hash  # noqa: E402

FIXTURES = "C:/Users/boura/dw15-fixtures"
DW15_BIN = os.path.normpath(os.path.join(HERE, "..", "..", "dw15-release", "patched", "digimon_world_1_5_test1.bin"))
STAND_IN = {1: 1, 2: 2, 3: 3, 4: 5, 5: 12}
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        fails.append(msg)
    return cond


def fixture(name):
    return os.path.join(FIXTURES, name, "card1.mcd" if name == "real-veemon" else "cards/dw15/card1.mcd")


def put_payload(card, block, p):
    """p into both copies of the save in block, its checksum recomputed."""
    p = bytearray(p)
    struct.pack_into("<I", p, 0x4FC, checksum(p))
    for at in PAYLOAD:
        card[block * BLOCK + at:block * BLOCK + at + 0xF00] = p
    return card


def rs_hash(p):
    h = 2166136261
    for o in range(0xF00):
        if not (0x04 <= o < 0x1B4 or 0x49A <= o < 0x49E or 0x4DA <= o < 0x500):
            h = ((h ^ p[o]) * 16777619) & 0xFFFFFFFF
    return h


class Case:
    def __init__(self, a, tmp, name, src, stock=None):
        self.a, self.dir = a, os.path.join(tmp, name)
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(os.path.join(self.dir, "dw15"))
        os.makedirs(os.path.join(self.dir, "cards"))
        open(os.path.join(self.dir, "dw15", "card1.mcd"), "wb").write(src)
        if stock is not None:
            open(self.card_path, "wb").write(stock)

    card_path = property(lambda s: os.path.join(s.dir, "cards", "card1.mcd"))
    record_path = property(lambda s: os.path.join(s.dir, "cards", "card1.content.toml"))
    marker_path = property(lambda s: os.path.join(s.dir, "dw15", "converted.toml"))

    def run(self):
        p = subprocess.run([os.path.join(self.a.build, "content_check.exe"), "convert-saves",
                            os.path.join(self.dir, "dw15"), os.path.join(self.dir, "cards"), "--pack", self.a.pack],
                           capture_output=True, text=True)
        check(p.returncode == 0, "%s: convert-saves exits 0 (%s)" % (os.path.basename(self.dir), p.stderr.strip()))
        return p.stdout.splitlines()

    def card(self):
        return open(self.card_path, "rb").read()

    def record(self):
        return tomllib.load(open(self.record_path, "rb")) if os.path.exists(self.record_path) else {"save": []}

    def marks(self):
        return tomllib.load(open(self.marker_path, "rb"))["converted"]


def stock_save(card, slot):
    return next(((b, p) for s, b, p in saves(card) if s == slot), (None, None))


def check_save(a, name, card, slot, rec, partner_key=None):
    """Both copies equal and whole, the record entry matching it, the card's move slots in the stand-in's list."""
    b, p = stock_save(card, slot)
    if not check(p is not None, "%s: the stock card holds slot %d" % (name, slot)):
        return None, None
    blk = card[b * BLOCK:(b + 1) * BLOCK]
    check(blk[PAYLOAD[0]:PAYLOAD[0] + 0xF00] == blk[PAYLOAD[1]:PAYLOAD[1] + 0xF00], "%s: both copies equal" % name)
    check(fields(p)["checksum_ok"], "%s: the checksum is right" % name)
    label = "%2d" % (slot + 1)
    check(blk[12:14] == label.encode(), "%s: the title says slot %s" % (name, label.strip()))
    e = next((e for e in rec["save"] if e["slot"] == slot), None)
    if partner_key is not None:
        check(e is not None and e["checksum"] == struct.unpack_from("<I", p, 0x4FC)[0] and
              int(e["payload"], 16) == payload_hash(p), "%s: the record entry matches the save (checksum, payload "
              "hash: the Python twin)" % name)
    t = struct.unpack_from("<i", p, 0x1B8)[0]
    moves = a.disc.species(t)["moves"]
    ok = all(m == 0xFF or (0x2E <= m < 0x3E and moves[m - 0x2E] != 0xFF) for m in p[0x27C:0x280])
    check(ok and p[0x27C] != 0xFF and p[0x27F] != 0xFF, "%s: the card's moves %s are slots of %d's list" %
          (name, p[0x27C:0x280].hex(), t))
    for i in range(40):
        r = p[0x500 + i * 0x40:0x540 + i * 0x40]
        if r[0x1C] not in (0, 0xFF):
            rl = a.disc.species(r[0x1C])["moves"]
            check(all(m == 0xFF or (0x2E <= m < 0x3E and rl[m - 0x2E] != 0xFF) for m in r[0x1D:0x20]),
                  "%s: registration %d's moves are slots of %d's list" % (name, i + 1, r[0x1C]))
    return e, p


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--build", required=True)
    ap.add_argument("--dw15", default=DW15_BIN)
    a = ap.parse_args()
    a.disc = Disc(DEFAULT_BIN)
    tmp = tempfile.mkdtemp(prefix="dw15saves_")
    try:
        a.pack = os.path.join(tmp, "pack", "dw15")
        p = subprocess.run([os.path.join(a.build, "content_check.exe"), "convert-dw15", a.pack, "--disc", DEFAULT_BIN,
                            "--dw15", a.dw15], capture_output=True, text=True)
        if not check(p.returncode == 0, "the 1.5 pack converts (%s)" % p.stderr.strip()):
            return 1
        ids = {int(r.split()[0]): r.split() for r in tomllib.load(open(os.path.join(a.pack, "ids.toml"), "rb"))["species"]}
        check(len(ids) == 42 and ids[114][1:3] == ["veemon", "3"] and len(ids[114]) == 19,
              "ids.toml: 42 species, 114 is veemon, a Rookie, 16 move ids")
        check(all(a.disc.species(s)["level"] == lv for lv, s in STAND_IN.items()), "the stand-ins are of their levels")

        # real-veemon: the partner, raised, idempotent.
        c = Case(a, tmp, "real-veemon", open(fixture("real-veemon"), "rb").read())
        out = c.run()
        check("card 1: 1.5 slot 1 -> stock slot 1" in out, "real-veemon: converted into slot 1")
        check(any("partner: dw15:digimon/veemon (the card holds the stock stand-in 3)" in l for l in out),
              "real-veemon: the partner's report line")
        rec = c.record()
        e, p = check_save(a, "real-veemon", c.card(), 0, rec, "veemon")
        if e:
            check(e["partner"] == {"key": "dw15:digimon/veemon", "stand_in": 3, "moves": [0x2E, 255, 255, 0x35]},
                  "real-veemon: the record keeps the key and the true slots")
            check(e["raised"] == ["dw15 veemon"] and e["packs"] == ["dw15 1.0.0"], "real-veemon: raised, packs")
            check(724 not in triggers(p) and {54, 74, 75, 377, 640} <= triggers(p), "real-veemon: 724 cleared, the "
                  "story kept")
            check(fields(p)["money"] == 999999 and fields(p)["items"] == [(33, 99)], "real-veemon: money, items")
        src = open(fixture("real-veemon"), "rb").read()
        check(open(os.path.join(c.dir, "dw15", "card1.mcd"), "rb").read() == src, "real-veemon: the 1.5 card untouched")
        m = c.marks()
        check(len(m) == 1 and m[0].split()[:2] == ["1", "0"] and m[0].split()[4:] == ["0", "0"], "the marker: %s" % m)
        before = c.card()
        check(c.run() == [] and c.card() == before, "a second run converts nothing")
        report = open(os.path.join(c.dir, "dw15", "conversion-report.txt"), encoding="utf-8").read()
        check(report.count("== Digimon World 1.5 save conversion") == 1, "the report written once")

        # A changed 1.5 save converts again into a new slot; the first one untouched.
        ch = bytearray(src)
        _, blk, pl = saves(src)[0]
        pl = bytearray(pl)
        struct.pack_into("<i", pl, 0x1B4, 1234)
        put_payload(ch, blk, pl)
        open(os.path.join(c.dir, "dw15", "card1.mcd"), "wb").write(ch)
        out = c.run()
        card = c.card()
        check("card 1: 1.5 slot 1 -> stock slot 2" in out, "a changed save converts again, into slot 2")
        check(stock_save(card, 0)[1] == stock_save(before, 0)[1] and card[BLOCK:2 * BLOCK] == before[BLOCK:2 * BLOCK],
              "the earlier conversion untouched")
        check(fields(stock_save(card, 1)[1])["money"] == 1234 and len(c.marks()) == 2, "the new one, marked")
        check(open(c.card_path + ".bak", "rb").read() == before, "the card backed up before its second write")
        check_save(a, "changed", card, 1, c.record(), "veemon")

        # A stock card with a save already: untouched, the .bak made once.
        stock = bytearray(before)
        c = Case(a, tmp, "onto-stock", open(fixture("182"), "rb").read(), stock)
        out = c.run()
        card = c.card()
        check("card 1: 1.5 slot 1 -> stock slot 2" in out and card[BLOCK:2 * BLOCK] == stock[BLOCK:2 * BLOCK],
              "a stock save on the card untouched, the conversion in slot 2")
        check(open(c.card_path + ".bak", "rb").read() == stock, "the stock card backed up first")
        e, p = check_save(a, "182", card, 1, c.record(), "exveemon")
        if e:
            check(e["partner"]["key"] == "dw15:digimon/exveemon" and e["partner"]["stand_in"] == 5,
                  "182: ExVeemon, stand-in Greymon")
            r = e.get("registrations", [])
            check(len(r) == 1 and r[0].split()[:3] == ["0", "dw15:digimon/exveemon", "5"], "182: the registration %s" % r)
            check(e["raised"] == ["dw15 exveemon veemon"], "182: the partner raised too")
            reg = p[0x500:0x540]
            h = 2166136261
            for x in reg[:0x20]:
                h = ((h ^ x) * 16777619) & 0xFFFFFFFF
            check(r and int(r[0].split()[-1], 16) == h and reg[0x1C] == 5, "182: the registration's hash")

        # gemtech: the bag, the learned bits, the marker's Gem count.
        c = Case(a, tmp, "gemtech", open(fixture("gemtech"), "rb").read())
        out = c.run()
        check(any("2 of 1.5's new techniques forgotten" in l for l in out), "gemtech: techniques reported")
        check(any("5 Glimpup Gems taken from the bag" in l for l in out), "gemtech: Gems reported")
        e, p = check_save(a, "gemtech", c.card(), 0, c.record(), "veemon")
        if p:
            i = list(p[0x40C:0x40C + 30]).index(127) if 127 in p[0x40C:0x40C + 30] else None
            check(i is None, "gemtech: no item 127 in the bag")
            src_p = saves(open(fixture("gemtech"), "rb").read())[0][2]
            k = list(src_p[0x40C:0x40C + 30]).index(127)
            check(p[0x40C + k] == 0xFF and p[0x42A + k] == 0 and p[0x448 + k] == 0xFF and p[0x466] == src_p[0x466],
                  "gemtech: the stack emptied as removeItem leaves it (type, amount, name; size kept)")
            learned = int.from_bytes(p[0x1BC:0x1CC], "little")
            check(learned >> 58 == 0 and learned & ((1 << 58) - 1) == int.from_bytes(src_p[0x1BC:0x1CC], "little") &
                  ((1 << 58) - 1), "gemtech: bits 58-113 cleared, the rest kept")
        check(c.marks()[0].split()[5] == "5", "gemtech: the marker keeps 5 Gems")

        # s197: Sukamon's cure holds Renamon.
        c = Case(a, tmp, "s197", open(fixture("s197"), "rb").read())
        out = c.run()
        e, p = check_save(a, "s197", c.card(), 0, c.record(), "")
        if e:
            check(e["pstat5"] == {"key": "dw15:digimon/renamon", "stand_in": 3} and p[0x3EE] == 3 and
                  struct.unpack_from("<i", p, 0x1B8)[0] == 39, "s197: pstat 5 is Renamon's key, the card Agumon; the "
                  "stock partner kept")

        # 68: the roster bank and the 'RS' block.
        c = Case(a, tmp, "68", open(fixture("68"), "rb").read())
        out = c.run()
        e, p = check_save(a, "68", c.card(), 0, c.record(), "")
        if p:
            t = triggers(p)
            check(730 not in t and 0x2CD + 68 - 63 in t and 724 not in t, "68: bank 730 moved to %d" % (0x2CD + 5))
            check(p[0x4E1:0x4E4] == b"RS\x02" and struct.unpack_from("<I", p, 0x4E4)[0] == rs_hash(p) and p[0x4E8] == 68,
                  "68: the RS block's hash recomputed, the roster partner kept")
            check(any("moved to the stock roster's bank: 68" in l for l in out), "68: reported")

        # 68 with its RS block already stale on 1.5 (saved again without the roster: money changed): left as it is.
        st = bytearray(open(fixture("68"), "rb").read())
        _, blk, pl = saves(st)[0]
        pl = bytearray(pl)
        old_hash = struct.unpack_from("<I", pl, 0x4E4)[0]
        struct.pack_into("<i", pl, 0x1B4, 4321)
        put_payload(st, blk, pl)
        c = Case(a, tmp, "68-stale", bytes(st))
        out = c.run()
        e, p = check_save(a, "68-stale", c.card(), 0, c.record(), "")
        if p:
            check(struct.unpack_from("<I", p, 0x4E4)[0] == old_hash and rs_hash(p) != old_hash and
                  any("an old roster partner block, already out of date on 1.5: left as it is" in l for l in out),
                  "68-stale: a stale RS block keeps its old hash (the roster ignores it), reported")

        # Synthetic: 114 in pstat 4 and a registration, an unconverted partner (217), copy 0 broken.
        syn = bytearray(open(fixture("182"), "rb").read())
        _, blk, pl = saves(syn)[0]
        pl = bytearray(pl)
        struct.pack_into("<i", pl, 0x1B8, 217)
        pl[0x3ED] = 114
        pl[0x500 + 0x40 + 0x1C] = 114
        put_payload(syn, blk, pl)
        syn[blk * BLOCK + PAYLOAD[0] + 0x10] ^= 0xFF          # copy 0 broken: copy 1 is taken
        c = Case(a, tmp, "synthetic", bytes(syn))
        out = c.run()
        e, p = check_save(a, "synthetic", c.card(), 0, c.record(), "")
        if e:
            check(any("partner: 1.5 species 217 has no Digimon in the pack: it comes over as Agumon" in l for l in out)
                  and struct.unpack_from("<i", p, 0x1B8)[0] == 3 and "partner" not in e, "217: Agumon, no key")
            check(e["pstat4"] == {"key": "dw15:digimon/veemon", "stand_in": 3} and p[0x3ED] == 3, "114 in pstat 4")
            r = [x.split() for x in e.get("registrations", [])]
            check(["1", "dw15:digimon/veemon", "3"] in [x[:3] for x in r] and p[0x55C] == 3, "114 in registration 2")
            check(p[0x10] == pl[0x10], "copy 1 taken when copy 0 is broken")

        # Neither copy whole: not converted, not marked.
        syn[blk * BLOCK + PAYLOAD[1] + 0x10] ^= 0xFF
        c = Case(a, tmp, "broken", bytes(syn))
        out = c.run()
        check(any("neither copy of the save is whole" in l for l in out) and not os.path.exists(c.card_path) and
              not os.path.exists(c.marker_path), "both copies broken: reported, nothing written")

        # A full stock card: skipped, not marked, the card untouched.
        full = bytearray(before)
        for n in range(1, 16):
            full[n * BLOCK:(n + 1) * BLOCK] = before[BLOCK:2 * BLOCK]
            f = bytearray(before[0x80:0x100])
            f[0x19] = ord("0123456789ABCDE"[n - 1])
            x = 0
            for v in f[:0x7F]:
                x ^= v
            f[0x7F] = x
            full[0x80 * n:0x80 * (n + 1)] = f
        c = Case(a, tmp, "full", open(fixture("182"), "rb").read(), bytes(full))
        out = c.run()
        check(any("the stock card has no free slot" in l for l in out) and c.card() == full and
              not os.path.exists(c.marker_path) and not os.path.exists(c.record_path), "a full card: skipped, untouched")
        again = c.run()
        rep = open(os.path.join(c.dir, "dw15", "conversion-report.txt"), encoding="utf-8").read()
        check(again == out and rep.count("== Digimon World 1.5 save conversion") == 1,
              "a full card again: said again, but not written to the report twice")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("RESULT: %s" % ("PASS" if not fails else "FAIL %d" % len(fails)), flush=True)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
