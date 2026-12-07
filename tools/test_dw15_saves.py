#!/usr/bin/env python3
"""Offline tests of the 1.5 save converter (content/dw15_saves.{h,cpp}, Part 6 Phase A) through
`content_check convert-saves`, on the real 1.5 saves in C:/Users/boura/dw15-fixtures/ (frozen)
and cases patched from them: every rule's report line, both payload copies and their checksum, the record entry, the
card's move slots valid for the stand-in, the bag after the Glimpup Gems, the roster bank and 'RS' hash, the marker,
a second run converting nothing, a changed save converting again, a stock save untouched, a full card skipped, copy 0
broken; the Glimpup Gem item the pack holds and its hand-back (Part 7 Phase C): written at once by a fresh conversion,
the one-time pass over a format-1 marker (a gemtech conversion of a pack with no Gem item), an overwritten save, an
Agumon with Gems (no record entry before the pass), a full bag (format 2), a lost record entry (put back with its
keys, either marker format; with the 1.5 save gone too, or the pack changed since, the Gems alone, handed 5), an
unwritable report (the toast says so, the result stands), and each run again changing nothing.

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

    def run(self, pack=None):
        p = subprocess.run([os.path.join(self.a.build, "content_check.exe"), "convert-saves",
                            os.path.join(self.dir, "dw15"), os.path.join(self.dir, "cards"), "--pack",
                            pack or self.a.pack],
                           capture_output=True, text=True)
        check(p.returncode == 0, "%s: convert-saves exits 0 (%s)" % (os.path.basename(self.dir), p.stderr.strip()))
        out = p.stdout.splitlines()
        self.toast = out.pop()[len("toast: "):] if out and out[-1].startswith("toast: ") else None
        return out

    def card(self):
        return open(self.card_path, "rb").read()

    def record(self):
        return tomllib.load(open(self.record_path, "rb")) if os.path.exists(self.record_path) else {"save": []}

    def marks(self):
        return tomllib.load(open(self.marker_path, "rb"))["converted"]

    def marker(self):
        return tomllib.load(open(self.marker_path, "rb"))

    def write_marks(self, fmt, lines):
        open(self.marker_path, "w", encoding="utf-8", newline="\n").write(
            "format = %d\nconverted = [\n%s]\n" % (fmt, "".join('  "%s",\n' % l for l in lines)))

    def files(self):
        """The card, record and marker bytes: what a run that changes nothing leaves as they were."""
        return [open(p, "rb").read() if os.path.exists(p) else None
                for p in (self.card_path, self.record_path, self.marker_path)]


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


def conv(p):
    """A converted save's "<checksum> <payload hash>" as marker format 2 keeps them."""
    return "%08x %08x" % (struct.unpack_from("<I", p, 0x4FC)[0], payload_hash(p))


def free_slot(p):
    return next((i for i in range(min(p[0x466], 30)) if p[0x40C + i] == 0xFF), 0)


GEM_ITEM = {"format": 1, "name": "Glimpup Gem", "description": "Digivolve to Veemon!", "price": 0, "merit_price": 0,
            "use": "field", "droppable": True, "sort": "evolution", "icon": "icon.tim",
            "effect": [{"type": "evolve", "into": "dw15:digimon/veemon", "from": ["stock:digimon/agumon"]}]}


def gem_item(a):
    """items/glimpup_gem: the constraint's fields, a 16x16 4-bit icon of the stock disc's ITEM.TIM cell 127 with its
    ITEM_CLUT_DATA row, and content_check loads it."""
    from verify_items import stock_icon
    d = os.path.join(a.pack, "items", "glimpup_gem")
    it = tomllib.load(open(os.path.join(d, "item.toml"), "rb")) if os.path.exists(os.path.join(d, "item.toml")) else {}
    check(it == GEM_ITEM, "the pack's items/glimpup_gem/item.toml: %s" % it)
    icon = open(os.path.join(d, "icon.tim"), "rb").read() if os.path.exists(os.path.join(d, "icon.tim")) else b""
    ok = len(icon) == 192 and struct.unpack_from("<IIIHHHH", icon, 0) == (0x10, 8, 44, 0, 0, 16, 1) and \
        struct.unpack_from("<HH", icon, 60) == (4, 16)
    if check(ok, "the Gem's icon is a 16x16 4-bit TIM with one CLUT row (%d B)" % len(icon)):
        clut, px = stock_icon(a.disc.read("ITEM.TIM"), a.disc.ex(0x80127BDC, 128), 127)
        check(list(struct.unpack_from("<16H", icon, 20)) == list(clut) and
              [icon[64 + i // 2] >> (4 * (i & 1)) & 15 for i in range(256)] == px,
              "the Gem's icon is ITEM.TIM's cell 127 with CLUT row %d" % a.disc.ex(0x80127BDC + 127, 1)[0])
    p = subprocess.run([os.path.join(a.build, "content_check.exe"), "check", os.path.dirname(a.pack), "--disc",
                        DEFAULT_BIN], capture_output=True, text=True)
    check(p.returncode == 0 and p.stdout.strip() == "" and "dw15:item/glimpup_gem" in p.stderr,
          "content_check loads the pack with its Gem, no problem or warning (%s)" % p.stdout.strip()[:300])


def legacy_case(a, tmp, name, src, fmt1=True):
    """src converted with the pack lacking its Gem item (handed 0), the marker then as Part 6 wrote it (format 1)."""
    c = Case(a, tmp, name, src)
    c.run(a.legacy)
    if fmt1:
        c.write_marks(1, [" ".join(m.split()[:6]) for m in c.marks()])
    return c


def gem_cases(a, tmp, gt_src, gt_mark, fresh_card):
    item = "dw15:item/glimpup_gem"
    handed = lambda out: any("Glimpup Gems handed back" in l for l in out)

    # gemtech with a format-1 marker: the pass confirms the card's save by converting the 1.5 save again.
    c = legacy_case(a, tmp, "gem-format1", gt_src)
    check(c.card() == fresh_card, "format 1: the converted save is the same with or without the Gem item")
    e0 = next((e for e in c.record()["save"] if e["slot"] == 0), {})
    check(e0 and "items" not in e0 and c.marks() == [gt_mark], "format 1: no items line, the marker %s" % c.marks())
    card2 = "2 0 0001b810 ee1c2016 0 5"      # card 2's 1.5 card is not there: never resolved, kept as unknown
    c.write_marks(1, c.marks() + [card2])
    out = c.run()
    _b, p = stock_save(c.card(), 0)
    e = next((e for e in c.record()["save"] if e["slot"] == 0), {})
    check(handed(out) and not any(" -> stock slot " in l for l in out), "format 1: the hand-back reported %s" % out)
    check(c.toast == "Glimpup Gems handed back: see saves/dw15/conversion-report.txt", "format 1: toast (%s)" % c.toast)
    check(e.get("items") == ["%d %s 5" % (free_slot(p), item)] and dict(e, items=None) == dict(e0, items=None),
          "format 1: the entry gains the Gems at the first free slot, the rest as it was (%s)" % e.get("items"))
    mk = c.marker()
    check(mk["format"] == 2 and mk["converted"] == [gt_mark + " 5 " + conv(p), card2 + " 0 - -"],
          "format 1: rewritten as format 2, handed 5; card 2's line carried, its converted save unknown (%s)" % mk)
    before = c.files()
    check(c.run() == [] and c.files() == before, "format 1: a second run changes nothing")

    # The converted save overwritten on the card since: handed -1, said once, no items line.
    c = legacy_case(a, tmp, "gem-overwritten", gt_src)
    card = bytearray(c.card())
    b, p = stock_save(card, 0)
    p = bytearray(p)
    struct.pack_into("<i", p, 0x1B4, 777)
    open(c.card_path, "wb").write(put_payload(card, b, p))
    out = c.run()
    check(any("Glimpup Gems not handed back" in l for l in out), "overwritten: reported %s" % out)
    check(c.toast == "Glimpup Gems not handed back: see conversion-report.txt", "overwritten: toast (%s)" % c.toast)
    check(c.marks()[0].split()[5:7] == ["5", "-1"], "overwritten: handed -1 (%s)" % c.marks())
    check(not any("items" in e for e in c.record()["save"]), "overwritten: no items line")
    before = c.files()
    check(c.run() == [] and c.files() == before, "overwritten: never retried")

    # The converted save's record entry lost (record and .bak gone): the pass puts back the conversion's own entry,
    # keys included, not a bare one of the Gems alone. Both marker formats (format 2 converts the 1.5 save again).
    def drop_record(c):
        for f in os.listdir(os.path.join(c.dir, "cards")):
            if f.startswith("card1.content.toml"):
                os.remove(os.path.join(c.dir, "cards", f))
    for fmt1 in (True, False):
        name = "gem-lost-entry-f%d" % (1 if fmt1 else 2)
        c = legacy_case(a, tmp, name, gt_src, fmt1)
        e0 = next((e for e in c.record()["save"] if e["slot"] == 0), {})
        drop_record(c)
        out = c.run()
        _b, p = stock_save(c.card(), 0)
        e = next((e for e in c.record()["save"] if e["slot"] == 0), {})
        check(handed(out) and e0.get("partner") and e.get("items") == ["%d %s 5" % (free_slot(p), item)] and
              dict(e, items=None) == dict(e0, items=None),
              "%s: the entry put back with its keys and the Gems (%s)" % (name, e))
        before = c.files()
        check(c.run() == [] and c.files() == before, "%s: a second run changes nothing" % name)
    # ... the pack changed since the conversion (Veemon a Champion now: another stand-in), format 2: converting the
    # 1.5 save again no longer gives the card's save, so its keys are not guessed from it: the Gems alone.
    changed = os.path.join(tmp, "changed", "dw15")
    shutil.copytree(a.pack, changed)
    idp = os.path.join(changed, "ids.toml")
    row = next(r for r in tomllib.load(open(idp, "rb"))["species"] if r.split()[:3] == ["114", "veemon", "3"])
    text = open(idp, encoding="utf-8").read()
    if check(text.count('"%s"' % row) == 1, "changed pack: Veemon's ids row found once"):
        open(idp, "w", encoding="utf-8", newline="\n").write(
            text.replace('"%s"' % row, '"%s"' % row.replace("114 veemon 3 ", "114 veemon 4 ", 1)))
        c = legacy_case(a, tmp, "gem-lost-changed", gt_src, fmt1=False)
        drop_record(c)
        out = c.run(changed)
        _b, p = stock_save(c.card(), 0)
        want = {"slot": 0, "checksum": struct.unpack_from("<I", p, 0x4FC)[0], "payload": "%08x" % payload_hash(p),
                "packs": ["dw15 1.0.0"], "items": ["%d %s 5" % (free_slot(p), item)]}
        check(handed(out) and any("the pack changed since" in l for l in out) and c.record()["save"] == [want] and
              c.marks()[0].split()[5:7] == ["5", "5"], "changed pack: the Gems kept in an entry of their own, no keys "
              "guessed (%s) %s" % (c.record()["save"], out))
    # ... and the 1.5 save gone from the 1.5 card too (format 2): the keys are lost either way, but the Gems are not:
    # an entry of the Gems alone, handed 5, and the line says the keys could not be put back.
    c = legacy_case(a, tmp, "gem-lost-gone", gt_src, fmt1=False)
    drop_record(c)
    d15 = bytearray(open(os.path.join(c.dir, "dw15", "card1.mcd"), "rb").read())
    blk = saves(d15)[0][1]
    struct.pack_into("<I", d15, 0x80 * blk, 0xA1)            # its directory frame free
    open(os.path.join(c.dir, "dw15", "card1.mcd"), "wb").write(bytes(d15))
    out = c.run()
    _b, p = stock_save(c.card(), 0)
    want = {"slot": 0, "checksum": struct.unpack_from("<I", p, 0x4FC)[0], "payload": "%08x" % payload_hash(p),
            "packs": ["dw15 1.0.0"], "items": ["%d %s 5" % (free_slot(p), item)]}
    check(handed(out) and any("any pack keys it held cannot be put back" in l for l in out) and c.record()["save"] == [want] and
          c.marks()[0].split()[5:7] == ["5", "5"], "lost and gone: the Gems kept in an entry of their own, handed 5 "
          "(%s) %s" % (c.record()["save"], out))
    before = c.files()
    check(c.run() == [] and c.files() == before, "lost and gone: a second run changes nothing")

    # The report cannot be written (a folder in its place): the toast says so, and the hand-back stands.
    c = legacy_case(a, tmp, "gem-report-unwritable", gt_src)
    os.remove(os.path.join(c.dir, "dw15", "conversion-report.txt"))
    os.makedirs(os.path.join(c.dir, "dw15", "conversion-report.txt"))
    out = c.run()
    check(handed(out) and c.marks()[0].split()[5:7] == ["5", "5"], "unwritable report: the Gems handed back (%s)" % out)
    check(c.toast == "Glimpup Gems handed back; the report could not be written",
          "unwritable report: toast (%s)" % c.toast)
    c = Case(a, tmp, "report-unwritable", gt_src)
    os.makedirs(os.path.join(c.dir, "dw15", "conversion-report.txt"))
    out = c.run()
    check(c.card() == fresh_card and c.marks() and c.toast == "1.5 saves converted; the report could not be written",
          "unwritable report: a fresh conversion stands, toast (%s)" % c.toast)

    # A stock card without its "MC" magic: the conversion bails out, so the hand-back must not burn the mark.
    c = legacy_case(a, tmp, "gem-unformatted", gt_src)
    card = bytearray(c.card())
    card[0:2] = bytes(2)
    open(c.card_path, "wb").write(bytes(card))
    marks = c.marks()
    out = c.run()
    check(c.marks() == marks and not any("not handed back" in l for l in out),
          "unformatted card: the marker is unchanged (%s) %s" % (c.marks(), out))

    # An unreadable content record (and no backup): the Gems wait for the next start, and the toast says so.
    c = legacy_case(a, tmp, "gem-record-unreadable", gt_src)
    for f in os.listdir(os.path.join(c.dir, "cards")):
        if f.startswith("card1.content.toml"):
            os.remove(os.path.join(c.dir, "cards", f))
    open(c.record_path, "w").write("this is not a record")
    marks = c.marks()
    out = c.run()
    check(any("Glimpup Gems wait for the next start" in l for l in out) and c.marks() == marks,
          "unreadable record: the Gems wait, the marker is unchanged (%s)" % out)
    check(c.toast == "Glimpup Gems come at the next start: see conversion-report.txt",
          "unreadable record: toast (%s)" % c.toast)

    # Agumon holding Gems: a stock partner and nothing raised, so Part 6 wrote no record entry; the pass makes one.
    ag = bytearray(gt_src)
    _, blk, pl = saves(ag)[0]
    pl = bytearray(pl)
    struct.pack_into("<i", pl, 0x1B8, 3)
    mv = a.disc.species(3)["moves"]
    first = next(i for i, m in enumerate(mv) if m != 0xFF and not 0x3A <= m <= 0x70)
    fin = max(i for i, m in enumerate(mv) if m != 0xFF and 0x3A <= m <= 0x70)
    pl[0x27C:0x280] = bytes([0x2E + first, 0xFF, 0xFF, 0x2E + fin])
    for t in range(724, 776):                  # Veemon raised, the roster bank
        pl[0x385 + t // 8] &= ~(1 << t % 8) & 0xFF
    put_payload(ag, blk, pl)
    c = legacy_case(a, tmp, "gem-agumon", bytes(ag))
    check(c.record()["save"] == [], "agumon: no record entry before the pass")
    out = c.run()
    _b, p = stock_save(c.card(), 0)
    want = {"slot": 0, "checksum": struct.unpack_from("<I", p, 0x4FC)[0], "payload": "%08x" % payload_hash(p),
            "packs": ["dw15 1.0.0"], "items": ["%d %s 5" % (free_slot(p), item)]}
    got = c.record()["save"]
    check(handed(out) and got == [want], "agumon: a new entry holds the Gems (%s)" % got)
    check(c.marks()[0].split()[5:7] == ["5", "5"], "agumon: handed 5")
    before = c.files()
    check(c.run() == [] and c.files() == before, "agumon: a second run changes nothing")
    # The same save converted fresh: its entry exists only for the Gems, at the slot they were taken from.
    f = Case(a, tmp, "gem-agumon-fresh", bytes(ag))
    f.run()
    k = list(pl[0x40C:0x40C + 30]).index(127)
    check(f.record()["save"] == [dict(want, items=["%d %s 5" % (k, item)])] and f.card() == c.card(),
          "agumon fresh: an entry of the Gems alone (%s)" % f.record()["save"])

    # A full bag (made on the card, the format-2 mark's converted save set to it: a real conversion always leaves the
    # Gems' slot free): the line is written all the same, kept at load until the bag has room.
    c = legacy_case(a, tmp, "gem-full", bytes(ag), fmt1=False)
    card = bytearray(c.card())
    b, p = stock_save(card, 0)
    p = bytearray(p)
    for i in range(min(p[0x466], 30)):
        if p[0x40C + i] == 0xFF:
            p[0x40C + i], p[0x42A + i], p[0x448 + i] = 1, 1, i
    open(c.card_path, "wb").write(put_payload(card, b, p))
    _b, p = stock_save(c.card(), 0)
    m = c.marks()[0].split()
    check(len(m) == 9 and m[6] == "0", "full: the mark of a pack with no Gem item is format 2, handed 0 (%s)" % m)
    c.write_marks(2, [" ".join(m[:7]) + " " + conv(p)])
    out = c.run()
    check(any("Glimpup Gems handed back" in l and "the bag has no free slot: they come back when it has one" in l
              for l in out), "full: written, the report says they come back when the bag has room (%s)" % out)
    got = c.record()["save"]
    check(len(got) == 1 and got[0].get("items") == ["0 %s 5" % item] and c.marks()[0].split()[6] == "5",
          "full: the items line (%s), handed 5" % got)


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
        gem_item(a)
        # The same pack without its Gem item: the converter of Part 6 (a marker of format 1 is made from its run).
        a.legacy = os.path.join(tmp, "legacy", "dw15")
        os.makedirs(a.legacy)
        for f in ("ids.toml", "pack.toml"):
            shutil.copy(os.path.join(a.pack, f), a.legacy)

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
        check(len(m) == 1 and m[0].split()[:2] == ["1", "0"] and m[0].split()[4:7] == ["0", "0", "0"],
              "the marker: %s" % m)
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

        # gemtech: the bag, the learned bits, the marker's Gem count; the Gems handed back at once.
        gt_src = open(fixture("gemtech"), "rb").read()
        c = Case(a, tmp, "gemtech", gt_src)
        out = c.run()
        check(any("2 of 1.5's new techniques forgotten" in l for l in out), "gemtech: techniques reported")
        check(any("5 Glimpup Gems handed back as dw15:item/glimpup_gem" in l for l in out), "gemtech: Gems reported")
        check(c.toast == "1.5 saves converted; Glimpup Gems handed back", "gemtech: toast (%s)" % c.toast)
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
        if p:
            gt_p = saves(gt_src)[0][2]
            gt_mark = "1 0 %08x %08x 0 5" % (struct.unpack_from("<I", gt_p, 0x4FC)[0], payload_hash(gt_p))
            k = list(gt_p[0x40C:0x40C + 30]).index(127)
            check(e is not None and e.get("items") == ["%d dw15:item/glimpup_gem 5" % k],
                  "gemtech: the record entry holds the Gems at the slot they were taken from (%s)" % (e or {}).get("items"))
            mk = c.marker()
            check(mk["format"] == 2 and mk["converted"] == [gt_mark + " 5 %s" % conv(p)],
                  "gemtech: marker format 2, 5 Gems taken and 5 handed, the converted save's checksum and hash (%s)" % mk)
            fresh_card, kept = c.card(), c.files()
            check(c.run() == [] and c.files() == kept, "gemtech: a second run changes nothing")
            check(c.toast == "none", "gemtech: a second run: no toast (%s)" % c.toast)
            gem_cases(a, tmp, gt_src, gt_mark, fresh_card)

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
