#!/usr/bin/env python3
"""The evolution chart and the Tech screen, in the game.

Mode `measure15` is the record of how Digimon World 1.5's chart pages and its second Tech page were measured for
Part 2 (docs/GAME.md 16): with only `dw.1_5` ticked it opens the chart, walks the cursor over every cell of every
page, reading the cursor and the box id the game resolves, turns the pages with the page button, and does the same
for the Tech screen's page label. It asserts only the facts GAME.md 16 tags plain [run]: cursor rows per column on
each page, the page button's row and "no box" id, Up and Right from it (page 1), page turning and its wrap, the 61
page-1 ids and column 4's extra row, the detail box refused (pages 1, 4) or opened (page 2) at (0, 0), keeping the
page, and the Tech label's place, kept row and toggle. Box contents are printed and saved (chart15.json), not
checked; geometry and colours are read from the screenshots it saves to --out (keep that outside the repo).

Mode `discart` is the record of GAME.md 16.4: it reads the stock disc (read only) and prints which species have
16x16 bracket portraits (STDTIM.BIN), versus portraits (16TAISEN.TIM), flat sprites (ALLTIM.TIM) and card art
(CARD.ALL). It writes nothing.

    py -3.12 tools/verify_chart.py --mode measure15 --seed <card dir> --out <scratch dir> --port 10110
    py -3.12 tools/verify_chart.py --mode discart --bin "disc/Digimon World (USA).bin"
"""
import argparse
import json
import os
import shutil
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dwgame import Game  # noqa: E402
from field_drive import Field  # noqa: E402
from extract_disc_file import parse_record, read_extent, sector, walk  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE_EXE = 0x800ED2A0                     # 0x8013 stock, 0x801F on 1.5 (verify_evoguide.py)
TRI, MENU_STATE, DIGIMON_MENU, PLAYER_MENU = 0x80134D30, 0x80134D34, 0x80134D36, 0x80134D37
MOVE_Y, MOVE_X = 0x80134D38, 0x80134D3A
CHART_DIGIMON, CHART_COLUMN, CHART_ROW = 0x80134D40, 0x80134D42, 0x80134D44
MENU_CURSOR = 0x80123E8C
CHART_PAGE_15 = 0x801228E0                # u8, 0-3: 1.5's chart page (found by a RAM diff across one turn)
TECH_PAGE_15, TECH_ROW_15, TECH_PAGE_NO_15 = 0x801223F0, 0x801223F2, 0x801223F4   # u8 0/1, i16 saved y, u8 1/2
SPECIES_15 = 0x801F4300                   # 1.5's DIGIMON_DATA, 0x34 per row
TRIGGERS = 0x801BDFCD
BUTTON_ROW, NO_BOX = 8, 385               # the page button's cursor row; the id the cursor reads off any box

# Cursor rows per column, page by page, as measured (GAME.md 16.2). Column 0's row 8 is the page button. Page 1's
# column 4 has 7 boxes but 1.5 lets the cursor down to an eighth row with no box (id 385); stock stops at row 6.
GRID = {0: [4, 4, 9, 8, 8, 7, 7, 8, 7], 1: [8, 8, 9, 9, 9, 6, 8, 8, 8], 2: [8] * 8, 3: [8] * 8}
STATE = 'format_version = 2\n\n[[feature]]\npackage_id = "dw.1_5"\nid = "dw15"\nenabled = true\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="measure15", choices=("measure15", "discart"))
    ap.add_argument("--bin", default=os.path.join(ROOT, "disc", "Digimon World (USA).bin"))
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--port", type=int, default=10110)
    ap.add_argument("--out", help="screenshots and the measured table; not inside the repo")
    a = ap.parse_args()
    if a.mode == "discart":
        return discart(a.bin)
    if not a.out:
        ap.error("--out is required for measure15")
    out = os.path.abspath(a.out)
    shutil.rmtree(out, ignore_errors=True)
    if not os.path.exists(os.path.join(a.seed, "card1.mcd")):
        print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
        return 2
    os.makedirs(os.path.join(out, "cards", "dw15"))
    for n in ("card1.mcd", "card2.mcd"):
        if os.path.exists(os.path.join(a.seed, n)):
            shutil.copy(os.path.join(a.seed, n), os.path.join(out, "cards", "dw15", n))
    state_path = os.path.join(a.build, "mods", "state.toml")
    state_before = open(state_path, "rb").read()
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)

    g = None
    try:
        with open(state_path, "w") as fh:
            fh.write(STATE)
        g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port,
                        memcard_dir=os.path.join(out, "cards"), extra_args=["--headless-opengl"],
                        log_path=os.path.join(out, "game.log"),
                        env={"PSX_OVERLAY_CAPTURES": os.path.join(out, "cap.json")})
        measure15(g, out, check)
    finally:
        if g:
            g.shutdown()
        with open(state_path, "wb") as fh:
            fh.write(state_before)
        print("RESULT chart %s: %s" % (a.mode, "FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


def measure15(g, out, check):
    rd = g.d.read
    i8 = lambda addr: struct.unpack("<b", rd(addr, 1))[0]
    i16 = lambda addr: struct.unpack("<h", rd(addr, 2))[0]
    page = lambda: rd(CHART_PAGE_15, 1)[0]
    cursor = lambda: (i16(CHART_COLUMN), i16(CHART_ROW))

    def box_id():
        # The game sets CHART_SELECTED_DIGIMON to -1 and then to the box in one tick; a read can land between.
        for _ in range(10):
            d = i16(CHART_DIGIMON)
            if d != -1:
                return d
            g.advance(2)
        return d
    name = lambda t: rd(SPECIES_15 + t * 0x34, 20).split(b"\0")[0].decode("ascii", "replace") if 0 < t < 384 else ""
    level = lambda t: rd(SPECIES_15 + t * 0x34 + 29, 1)[0] if 0 < t < 384 else -1

    def press(b, wait=20):
        g.route("4:%s,%d:none" % (b, wait))

    def shot(n):
        g.artifact_shot(os.path.join(out, n + ".png"))

    end = time.time() + 120
    while time.time() < end and struct.unpack("<H", rd(GATE_EXE, 2))[0] != 0x801F:
        time.sleep(1)
    check(struct.unpack("<H", rd(GATE_EXE, 2))[0] == 0x801F, "1.5's executable is running")
    Field(g, check, dw15=True).enter()
    raised = [i - 0x200 for i in range(0x200, 0x320) if rd(TRIGGERS + i // 8, 1)[0] >> (i % 8) & 1]
    print("raised-band triggers set on the card (id - 0x200): %s" % raised, flush=True)

    def field_menu_to(item):
        press("triangle", 40)
        check(struct.unpack("<i", rd(TRI, 4))[0] == -1, "the field menu is open")
        for _ in range(8):
            if i16(MENU_CURSOR) == item:
                break
            press("right")
        press("cross", 40)

    def close_menu():
        for _ in range(4):
            press("triangle", 40)
            if g.tamer_state == 0:
                return
        raise RuntimeError("the menu did not close")

    # ---- the chart ----
    field_menu_to(3)                                       # Player
    press("right", 40)                                     # the Chart tab
    check(i8(PLAYER_MENU) == 1 and i8(MENU_STATE) == 1, "the Chart tab is open")
    press("cross", 30)
    check(i8(MENU_STATE) == 2 and page() == 0, "X puts the cursor on the chart, page 1")

    def to_button():
        for _ in range(10):
            press("left")
        for _ in range(12):
            press("down")

    table = []
    for p in range(4):
        check(page() == p, "on page %d" % (p + 1))
        for _ in range(10):
            press("left")
        rows = []
        for c in range(len(GRID[p])):
            for _ in range(12):
                press("up")
            n = 0
            while True:
                col, row = cursor()
                d = box_id()
                table.append(dict(page=p + 1, col=col, row=row, id=d, name=name(d), level=level(d)))
                n += 1
                press("down")
                if cursor() == (col, row):
                    break
            rows.append(n - (1 if c == 0 else 0))
            press("right")
        check(rows == GRID[p], "page %d: cursor rows per column %s (want %s)" % (p + 1, rows, GRID[p]))
        for _ in range(10):
            press("left")
        for _ in range(12):
            press("up")
        d = box_id()
        press("cross", 40)
        opened = i8(MENU_STATE) == 3
        print("page %d: X on (0, 0), id %d %s: detail box %s" % (p + 1, d, name(d), "opens" if opened else "refused"))
        if opened:
            shot("chart_page%d_detail" % (p + 1))
            press("triangle", 40)
        want = {0: False, 1: True, 3: False}.get(p)
        if want is not None:
            check(opened == want, "page %d: the detail box %s for %s" % (p + 1, "opens" if want else "is refused", name(d)))
        to_button()
        check(cursor() == (0, BUTTON_ROW) and box_id() == NO_BOX,
              "page %d: down past column 0 reaches the page button (row %d, id %d)" % (p + 1, BUTTON_ROW, NO_BOX))
        shot("chart_page%d" % (p + 1))
        if p == 0:
            press("up")
            check(cursor() == (0, 6), "page 1: up from the button lands on the last Baby box (0, 6): %s" % (cursor(),))
            to_button()
            press("right")
            check(cursor() == (1, 6), "page 1: right from the button lands on (1, 6): %s" % (cursor(),))
            to_button()
            for b in ("l1", "r1", "l2", "r2", "select", "start"):
                press(b, 30)
            check(page() == 0, "page 1: shoulders, Select and Start do not turn the page")
        press("cross", 40)
        check(page() == (p + 1) % 4 and cursor() == (0, BUTTON_ROW),
              "X on the button turns to page %d; the cursor stays on the button" % ((p + 1) % 4 + 1))
    with open(os.path.join(out, "chart15.json"), "w") as fh:
        json.dump(table, fh, indent=0)
    named = [r for r in table if r["name"]]
    print("named boxes per page: %s" % {p: sum(1 for r in named if r["page"] == p) for p in (1, 2, 3, 4)})
    for r in named:
        if r["page"] > 1:
            print("  page %(page)d col %(col)d row %(row)d: %(id)d %(name)s (level %(level)d)" % r)
    check(sorted(r["id"] for r in table if r["page"] == 1 and 0 < r["id"] <= 61) == list(range(1, 62)),
          "page 1: the 61 stock boxes, ids 1-61")
    check([r["id"] for r in table if r["page"] == 1 and (r["col"], r["row"]) == (4, 7)] == [NO_BOX],
          "page 1: column 4's eighth cursor row has no box")

    press("cross", 40)                                     # to page 2, then leave the grid and come back
    press("triangle", 40)
    press("cross", 40)
    check(page() == 1, "Triangle to the tab row and X back keeps the page")
    press("triangle", 40)
    press("left", 40)
    press("right", 40)
    press("cross", 40)
    check(page() == 0 and cursor() == (0, 0), "another tab and back: page 1, cursor (0, 0)")
    close_menu()

    # ---- the Tech screen ----
    field_menu_to(2)                                       # Digimon
    press("right", 40)                                     # the Tech tab
    press("cross", 40)
    check(i8(DIGIMON_MENU) == 1 and i8(MENU_STATE) == 6 and rd(TECH_PAGE_15, 1)[0] == 0,
          "the Tech grid has the cursor, page 1 (MENU_STATE 6)")
    g.advance(30)
    shot("tech_page1")
    for _ in range(8):
        press("up")
    for _ in range(9):
        press("right")
    check((i16(MOVE_X), i16(MOVE_Y)) == (0xF1, 0x6F), "right stops at column 8: %s" % ((i16(MOVE_X), i16(MOVE_Y)),))
    for _ in range(3):
        press("down")
    for _ in range(9):
        press("left")
    check((i16(MOVE_X), i16(MOVE_Y)) == (-71, 166), "left past column 1 puts the cursor on the page label (-71, 166)")
    check(i16(TECH_ROW_15) == 0x6F + 3 * 15, "the row left from is kept (%d)" % i16(TECH_ROW_15))
    press("cross", 40)
    check(rd(TECH_PAGE_15, 1)[0] == 1 and rd(TECH_PAGE_NO_15, 1)[0] == 2, "X on the label: page 2")
    g.advance(30)
    shot("tech_page2")
    press("right")
    check((i16(MOVE_X), i16(MOVE_Y)) == (0x73, 0x6F + 3 * 15), "right from the label: column 1, the row kept")
    for b in ("l1", "r1", "l2", "r2"):
        press(b, 30)
    check(rd(TECH_PAGE_15, 1)[0] == 1, "shoulders do not turn the Tech page")
    press("left")
    press("cross", 40)
    check(rd(TECH_PAGE_15, 1)[0] == 0 and rd(TECH_PAGE_NO_15, 1)[0] == 1, "X on the label again: back to page 1")
    close_menu()
    f0 = g.d.frame()
    time.sleep(2)
    check(g.d.frame() > f0 + 60, "the game runs on")


def discart(path):
    """GAME.md 16.4, from the stock image. Prints coverage only; no bytes leave the disc."""
    with open(path, "rb") as f:
        pvd = sector(f, 16)
        root = parse_record(pvd[156:190])
        found = []
        walk(f, root["lba"], root["size"], "", found)
        files = {n: (lba, size) for n, lba, size in found}
        get = lambda name: read_extent(f, *files[name])
        std, alltim, card, rel, exe, vs = (get(n) for n in ("/STDDAT/STDTIM.BIN", "/CHDAT/ALLTIM.TIM", "/CARD/CARD.ALL",
                                                             "/STD_REL.BIN", "/SLUS_010.32", "/STDDAT/16TAISEN.TIM"))
    nib = lambda b, base, stride, x, y: (b[base + y * stride + x // 2] >> (4 * (x & 1))) & 15

    def tim(b, o):
        """(image offset, width in px, height) of a 4/8-bit TIM with a CLUT at o."""
        flag, cl = struct.unpack_from("<II", b, o + 4)
        o += 8 + (cl if flag & 8 else 0)
        n, _, _, w, h = struct.unpack_from("<IHHHH", b, o)
        return o + 12, w * (4 if flag & 3 == 0 else 2), h, o + n

    sheets = [tim(std, 0)]
    sheets.append(tim(std, sheets[0][3]))
    cell = lambda s, c: sum(nib(std, sheets[s][0], sheets[s][1] // 2, (c % 8) * 32 + x, (c // 8) * 32 + y)
                            for y in range(32) for x in range(32))
    portraits = [t for t in range(1, 113) if cell((t - 1) // 64, (t - 1) % 64)]
    print("STDTIM portraits (type t in sheet (t-1)/64, cell (t-1)%%64): %d with art, missing in 1-112: %s" % (
        len(portraits), [t for t in range(1, 113) if t not in portraits]))
    print("STDTIM sheet 1 cells with art past 47 (not portraits; 113 and 114 would land on 48, 49): %s" %
          [c for c in range(48, 64) if cell(1, c)])
    # 0x80052AE0 is where STD_REL and VS_REL load (GAME.md 10.2), so an overlay address minus it is a file offset.
    clut_rows = rel[0x8007A49C - 0x80052AE0:][:112]
    print("STD_DIGIMON_SPRITE_CLUT rows used: %s" % sorted(set(clut_rows)))
    flat = []
    for t in range(180):
        io, w, h, _ = tim(alltim, t * 0x4800)
        if h >= 128 and any(nib(alltim, io, w // 2, 224 + x, 96 + y) for y in range(32) for x in range(32)):
            flat.append(t)
    rows = lambda t: alltim[t * 0x4800:(t + 1) * 0x4800]
    print("ALLTIM flat sprites (image at least 256x128, art in x 224-255, y 96-127): %d rows; missing in 1-125: %s; "
          "rows 113 == 114: %s; 0 == 62: %s" % (len(flat), [t for t in range(1, 126) if t not in flat],
                                                rows(113) == rows(114), rows(0) == rows(62)))
    vio, vw, _, _ = tim(vs, 0)                             # versus: cell type - 3, and 115 draws cell 63
    vcells = [c for c in range(64) if any(nib(vs, vio, vw // 2, (c % 8) * 32 + x, (c // 8) * 32 + y)
                                          for y in range(32) for x in range(32))]
    print("16TAISEN versus portraits: %d of 64 cells drawn (types 3-65 in cells 0-62, Machinedramon in 63)" % len(vcells))
    t_addr = struct.unpack_from("<I", exe, 0x18)[0]          # PS-X EXE header: t_addr, the load address of the text
    ids = [exe[0x8012FFD8 - t_addr + 0x800 + 4 * i] for i in range(66)]   # + 0x800: the header precedes the text
    print("CARD.ALL: %d TIMs; CARD_DATA ids in 1-61: %d, in 63-114: %s" % (
        sum(1 for i in range(66) if struct.unpack_from("<I", card, i * 28672)[0] == 0x10),
        len({i for i in ids if 1 <= i <= 61}), sorted({i for i in ids if 63 <= i <= 114})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
