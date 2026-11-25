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

Mode `parity` is Part 2's stock check of the native chart (Task 4; Ruling R3): with no packs it runs the same drive
on a baseline build of the task's base commit (--base, build-p2-base) and on --build, roster off and then on: the
chart tab, the cursor over page 1, detail boxes, the Medal and Card tabs and leaving the menu. Every capture is the
set of distinct frames the display ring holds after the screen settles (the selected icon blinks), and the two builds'
sets must be equal pixel for pixel (roster on: the page button's rect masked, since page 2 exists there). The menu
state after each step must be equal too, and --build's three overrides must have handled the screen
(content.chart.* counters). Frames are written under --out only, never into the repo (game data).

Mode `chart` drives the native chart on --build with the Expanded Roster and packs/dw.test plus a chart pack written
at run time (dw.charttest: a Digimon with seven evolutions, one hiding a raised stock Digimon, one with a chart icon
file), in cases `pages`, `hidden_raised`, `detail_pages`, `savestate`, `icons` and `stock_63_65` (roster off, no packs:
Gigadramon raised -> page 2, the icon block in VRAM untouched, and no disc-art cache until page 2 draws one, R17). The in-game layout is read with `content chart`, and
placement is checked against content_check's. `icons` (Task 5): every roster box shows disc art or the placeholder, the
pack's icon file shows; each drawn icon matches its TIM on screen and sits in dw_chart.cpp's VRAM icon block; a
savestate restore brings the page's icons back; the stock Card tab's card image lands over the block (the stock menu
owns that area) and the chart's icons are back when it returns; a selected non-stock icon blinks as stock ones do
(R18: on stock's second-frame ticks it is drawn from its rows 1-15 one pixel higher).

    py -3.12 tools/verify_chart.py --mode measure15 --seed <card dir> --out <scratch dir> --port 10110
    py -3.12 tools/verify_chart.py --mode discart --bin "disc/Digimon World (USA).bin"
    py -3.12 tools/verify_chart.py --mode parity --build <abs build> --base <abs build-p2-base> --seed <cards> \
        --out <scratch> --port 10550
    py -3.12 tools/verify_chart.py --mode chart --build <abs build> --seed <cards> --out <scratch> --port 10560
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dwgame import Game  # noqa: E402
from field_drive import Field  # noqa: E402
from extract_disc_file import parse_record, read_extent, sector, walk  # noqa: E402
from verify_evoguide import named  # noqa: E402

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
    ap.add_argument("--mode", default="measure15", choices=("measure15", "discart", "parity", "chart"))
    ap.add_argument("--bin", default=os.path.join(ROOT, "disc", "Digimon World (USA).bin"))
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--base", help="parity: the baseline build of the task's base commit (build-p2-base)")
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--port", type=int, default=10110)
    ap.add_argument("--case", action="append", help="chart: run only these cases")
    ap.add_argument("--out", help="screenshots and the measured table; not inside the repo")
    a = ap.parse_args()
    if a.mode == "discart":
        return discart(a.bin)
    if a.mode in ("parity", "chart"):
        if not a.out:
            ap.error("--out is required")
        if not os.path.exists(os.path.join(a.seed, "card1.mcd")):
            print("No memory card to seed from at %s" % a.seed, file=sys.stderr)
            return 2
        if a.mode == "parity" and not a.base:
            ap.error("--base is required for parity")
        return parity(a) if a.mode == "parity" else chart(a)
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


# ---- parity and chart (Part 2, Task 4) ----------------------------------------------------------------------------
TRIGGERS_STOCK = 0x801BDFCD               # triggers[100] on the stock executable (field_drive.TRIGGER_BASE)
MENU_SUB, MEDAL_IDX, MEDAL_SEL, CARD_SEL = 0x80134D35, 0x80134D3D, 0x80134D3C, 0x80134D3E
CHART_BOXES = 0x80124544                  # EVO_CHART_BOXES {i16 x, y; u8 u, v, clut, pad}, 61 rows
ARENA = 0x9F000000
BUTTON = (20, 197, 62, 221)               # the page button's frame and label, with a margin (GAME.md 16.2)
COUNTERS = ("content.chart.view", "content.chart.detail", "content.chart.tick")
ROSTER = ('\n[[package]]\nid = "dw.vanilla.roster"\nversion = "1.0.0"\n\n'
          '[[feature]]\npackage_id = "dw.vanilla.roster"\nid = "roster"\nenabled = true\n')
GIGADRAMON, AGUMON, KOROMON, GREYMON = 64, 3, 2, 12
MEDAL_TRIGGER, SCRIPT_STATE_PTR = 0x16C, 0x80134FB8
MEDAL_SPIN = (244, 74, 290, 119)          # an owned medal turns in the Medal tab (stock too): its rect, masked
# Raised for the runs: icons across every column, the detail boxes' Digimon, and 62's off-screen draw (Ruling R8).
# Not all 61: the game reacts to every page-1 Digimon raised with a scene that keeps the menu shut.
RAISED = [1, 2, 3, 4, 8, 9, 12, 17, 18, 26, 31, 40, 45, 54, 57, 59, 60, 61, 62]


def png_pixels(path):
    """(w, h, RGB bytes) of the runtime's PNG (8-bit RGB, any row filter)."""
    with open(path, "rb") as f:
        b = f.read()
    at, idat, w, h = 8, b"", 0, 0
    while at < len(b):
        n, kind = struct.unpack(">I4s", b[at:at + 8])
        body = b[at + 8:at + 8 + n]
        if kind == b"IHDR":
            w, h, depth, color = struct.unpack(">IIBB", body[:10])
            assert depth == 8 and color == 2, "not an 8-bit RGB png: %s" % path
        elif kind == b"IDAT":
            idat += body
        at += 12 + n
    raw, stride, out, prev = zlib.decompress(idat), w * 3, bytearray(), bytearray(w * 3)
    for y in range(h):
        ft, row = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride if ft else 0):
            a, b, c = (row[i - 3] if i >= 3 else 0), prev[i], (prev[i - 3] if i >= 3 else 0)
            if ft == 4:
                p = a + b - c
                a = a if abs(p - a) <= abs(p - b) and abs(p - a) <= abs(p - c) else b if abs(p - b) <= abs(p - c) else c
            row[i] = (row[i] + {1: a, 2: b, 3: (a + b) // 2, 4: a}[ft]) & 255
        out += row
        prev = row
    return w, h, bytes(out)


def masked(w, h, px, rects):
    if not rects:
        return px
    b = bytearray(px)
    for x0, y0, x1, y1 in rects:
        for y in range(max(0, y0), min(h, y1)):
            b[(y * w + max(0, x0)) * 3:(y * w + min(w, x1)) * 3] = bytes(3 * (min(w, x1) - max(0, x0)))
    return bytes(b)


class Session:
    """One game: the build, a state.toml body (restored after), fresh cards from the seed, the field entered."""

    def __init__(self, a, build, name, state, check):
        self.a, self.build, self.check = a, build, check
        self.out = os.path.join(os.path.abspath(a.out), name)
        shutil.rmtree(self.out, ignore_errors=True)
        os.makedirs(os.path.join(self.out, "cards"))
        for n in ("card1.mcd", "card2.mcd"):
            if os.path.exists(os.path.join(a.seed, n)):
                shutil.copy(os.path.join(a.seed, n), os.path.join(self.out, "cards", n))
        self.state_path = os.path.join(build, "mods", "state.toml")
        self.state_before = open(self.state_path, "rb").read()
        with open(self.state_path, "w") as fh:
            fh.write("format_version = 2\n" + state)
        self.g = Game.launch(exe=os.path.join(build, "Digimon_World_Recompiled.exe"), port=a.port,
                             memcard_dir=os.path.join(self.out, "cards"), extra_args=["--headless-opengl"],
                             log_path=os.path.join(self.out, "game.log"),
                             env={"PSX_OVERLAY_CAPTURES": os.path.join(self.out, "cap.json")})
        a.port += 1
        self.f = Field(self.g, check)

    def close(self):
        self.g.shutdown()
        with open(self.state_path, "wb") as fh:
            fh.write(self.state_before)

    # -- the harness
    def i8(self, at):
        return struct.unpack("<b", self.g.d.read(at, 1))[0]

    def i16(self, at):
        return struct.unpack("<h", self.g.d.read(at, 2))[0]

    def press(self, b, wait=20):
        self.g.route("4:%s,%d:none" % (b, wait))

    def cmd(self, args):
        return named(self.g, "mod_cmd", name="content", args=args)["reply"]

    def paged(self, args):
        """A `content` reply longer than the 1 KiB a reply holds, read on by offset."""
        text = ""
        while True:
            part = self.cmd("%s %d" % (args, len(text)))
            if not part:
                return text
            text += part

    def counters(self):
        return {c["name"]: c["count"] for c in self.g.d.cmd("mod_counters")["counters"]}

    def frames(self, name, rects=(), n=24):
        """The distinct frames of the last n in the display ring, as {sha1 of the masked pixels: png path}."""
        self.g.advance(40)
        f0, got = self.g.d.frame(), {}
        for k in range(2, 2 + n):
            p = os.path.join(self.out, "%s_%02d.png" % (name, k))
            try:
                self.g.d.cmd("display_ring_get", frame=f0 - k, path=p)
            except Exception:
                continue
            w, h, px = png_pixels(p)
            got.setdefault(hashlib.sha1(masked(w, h, px, rects)).hexdigest(), p)
        for p in {os.path.join(self.out, "%s_%02d.png" % (name, k)) for k in range(2, 2 + n)} - set(got.values()):
            if os.path.exists(p):
                os.remove(p)
        return got

    def menu_state(self):
        return dict(menu=self.i8(MENU_STATE), sub=self.i8(MENU_SUB), player=self.i8(PLAYER_MENU),
                    col=self.i16(CHART_COLUMN), row=self.i16(CHART_ROW), digimon=self.i16(CHART_DIGIMON),
                    medal_idx=self.i8(MEDAL_IDX), medal_sel=self.i8(MEDAL_SEL), card=self.i8(CARD_SEL))

    def field_menu_to(self, item):
        self.press("triangle", 40)
        for _ in range(8):
            if self.i16(MENU_CURSOR) == item:
                break
            self.press("right")
        self.press("cross", 40)

    def open_chart(self):
        self.field_menu_to(3)
        self.press("right", 40)
        self.check(self.i8(PLAYER_MENU) == 1 and self.i8(MENU_STATE) == 1, "the Chart tab is open")

    def goto(self, col, row):
        """The cursor to (col, row) on the current page, a press at a time, read back (a press can be missed). On the
        page button (column 0, row 8) Up first: Left and Right turn the page there."""
        for _ in range(60):
            c, r = self.i16(CHART_COLUMN), self.i16(CHART_ROW)
            if (c, r) == (col, row):
                break
            self.press("up" if (c, r) == (0, BUTTON_ROW) else "left" if c > col else "right" if c < col else
                       "down" if r < row else "up", 10)
        self.g.advance(10)

    def raise_species(self, ids):
        for s in ids:
            self.f.set_trigger(0x200 + s)

    def close_menu(self):
        for _ in range(5):
            self.press("triangle", 40)
            if self.g.tamer_state == 0:
                return True
        return False


def stock_boxes(disc_bin):
    """{species 1-61: (x, y)}: the screen place of its 16x16 page-1 icon (EVO_CHART_BOXES, game_menu.c:3398-3405)."""
    from dw_tables import Disc
    b = Disc(disc_bin).ex(CHART_BOXES, 61 * 8)
    return {i + 1: struct.unpack_from("<hh", b, i * 8) for i in range(61)}


def icon_px(png, xy):
    """The 16x16 icon at screen (x, y) of a display-ring frame, as RGB bytes."""
    w, h, px = png_pixels(png)
    return b"".join(px[((xy[1] + r) * w + xy[0]) * 3:((xy[1] + r) * w + xy[0] + 16) * 3] for r in range(16))


def stock_cells(disc_bin):
    """{species 1-61: (column, row)} from the disc's EVO_CHART_BOXES (game_menu.c:1969-1986)."""
    from dw_tables import Disc
    b = Disc(disc_bin).ex(CHART_BOXES, 61 * 8)
    out = {}
    for i in range(61):
        x, y = struct.unpack_from("<hh", b, i * 8)
        for c in range(9):
            cx = c * 0x25 + 0x1C if c < 3 else (c - 3) * 0x18 + 0x8B if c < 7 else (c - 7) * 0x18 + 0xF8
            if cx + 2 == x:
                out[i + 1] = (c, (y - 0x2B) // 0x13)
    return out


def parity_drive(s, cells, rects, roster, shift):
    """The same drive on either build: [(label, {frame hash: png}, menu state)]. shift: the base build with the roster
    on selects the Digimon before the box under the cursor (the roster's old cursor patch advanced the table pointer
    before its first compare), so its detail boxes are opened one box later, and its cursor steps are not compared."""
    rec = []

    def step(label, shot=True):
        mask = list(rects) + ([MEDAL_SPIN] if label.startswith("medal_") else [])
        rec.append((label, s.frames(label, mask) if shot else {}, s.menu_state()))

    s.f.enter()
    s.raise_species(RAISED)
    for m in (1, 7):                               # medals 1 and 7 owned: the Medal steps land on them
        s.f.set_trigger(MEDAL_TRIGGER + m)          # (hasMedal: isTriggerSet(0x16C + medal), script_common.c:3033)
    cards = struct.unpack("<I", s.g.d.read(SCRIPT_STATE_PTR, 4))[0] + 0xD4   # ScriptState.cards, 4 bits a card
    s.g.d.write_bytes(bytes([s.g.d.read(cards + 6, 1)[0] | 0x10]), cards + 6)  # one of card 13: the Card step opens it
    s.open_chart()
    step("tab")
    s.press("cross", 30)
    step("cursor_0_0", shot=not roster)          # roster on: the base blinks the box before (above)
    for b, label in (("down", "c0_r2"), ("down", "c0_r4"), ("right", "c1"), ("right", "c2"), ("down", "c2_d"),
                     ("right", "c3"), ("right", "c4"), ("down", "c4_d"), ("down", "c4_dd"), ("right", "c5"),
                     ("right", "c6"), ("right", "c7"), ("right", "c8"), ("down", "c8_d"), ("down", "c8_dd"),
                     ("right", "c8_stop"), ("up", "c8_u")):
        s.press(b)
        step(label, shot=not roster)
    for sp in (KOROMON, AGUMON, 4, 8, 18, 59, 60):  # holes, centred rows, row 59's -2 and 0
        s.goto(*cells[sp + 1 if shift else sp])
        s.press("cross", 40)
        step("detail_%d" % sp)
        s.press("triangle", 40)
        step("closed_%d" % sp, shot=False)
    s.press("triangle", 30)                       # the tab row, then the Medal and Card tabs
    s.press("right", 40)
    step("medal_tab")
    s.press("cross", 30)
    for i, b in enumerate(("right", "right", "down", "left", "down", "down", "up")):
        s.press(b, 30)
        step("medal_%d_%s" % (i, b))
    s.press("triangle", 30)
    s.press("right", 40)
    step("card_tab")
    s.press("cross", 30)
    for i, b in enumerate(("right", "down", "right", "cross", "triangle", "down", "left")):
        s.press(b, 40)
        step("card_%d_%s" % (i, b))
    if s.i8(MENU_STATE) >= 2:                     # the card grid: Triangle gives the tab row back
        s.press("triangle", 30)
    for b in ("left", "left", "left", "left"):
        s.press(b, 40)
    step("player_tab", shot=False)                # its partner model animates: the state only
    s.press("triangle", 30)
    s.g.advance(90)
    rec.append(("closed", {}, dict(tri=struct.unpack("<i", s.g.d.read(TRI, 4))[0], tamer=s.g.tamer_state)))
    return rec


def parity(a):
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
        return cond

    for d in (a.build, a.base):
        packs = os.path.join(d, "mods", "packs")
        if os.path.isdir(packs) and os.listdir(packs):
            raise SystemExit("parity needs an empty packs folder: %s" % packs)
    cells = stock_cells(a.bin)
    for roster in (False, True):
        tag = "roster" if roster else "stock"
        rects = [BUTTON] if roster else []
        runs = {}
        for which, build in (("base", a.base), ("new", a.build)):
            s = Session(a, build, "parity_%s_%s" % (tag, which), ROSTER if roster else "", check)
            try:
                runs[which] = parity_drive(s, cells, rects, roster, roster and which == "base")
                if which == "new":
                    c = s.counters()
                    check(all(c.get(k, 0) > 0 for k in COUNTERS),
                          "%s: the native chart handled the screen: %s" % (tag, {k: c.get(k, 0) for k in COUNTERS}))
            finally:
                s.close()
        past_cursor = False
        for (label, fb, sb), (label2, fn, sn) in zip(runs["base"], runs["new"]):
            assert label == label2
            past_cursor = past_cursor or label.startswith("detail")
            if fb or fn:
                check(set(fb) == set(fn), "%s %s: the frames match the base build's (%d vs %d distinct)%s" % (
                    tag, label, len(fb), len(fn), "" if set(fb) == set(fn) else
                    " base %s new %s" % (sorted(fb.values())[:1], sorted(fn.values())[:1])))
            if not (1 <= sb.get("digimon", 0) <= 61) or roster and not label.startswith("detail"):
                sb, sn = dict(sb), dict(sn)         # no box: the base leaves 63 (roster off); roster on: shifted
                sb.pop("digimon", None), sn.pop("digimon", None)
            if roster and past_cursor:
                sb, sn = dict(sb), dict(sn)         # the base's cursor is one box on (above)
                for k in ("col", "row"):
                    sb.pop(k, None), sn.pop(k, None)
            check(sb == sn, "%s %s: the menu state matches %s" % (tag, label, sb if sb == sn else "base %s new %s" % (sb, sn)))
    print("RESULT chart parity: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


CHART_PACK = {
    "pack.toml": 'format = 1\nid = "dw.charttest"\nname = "Chart test pack"\nversion = "1.0.0"\n'
                 'author = "DigimonWorldVanilla"\ncontent_system = "1.0"\nload_after = ["dw.test"]\n\n'
                 '[override."stock:digimon/agumon"]\nchart.hidden = true\n\n'
                 '[override."stock:digimon/betamon"]\nchart.icon = "stock:texture/koromon"\n',
    "digimon/wide/digimon.toml": None,      # the tester's file, renamed, with seven evolutions (built below)
}
WIDE = "dw.charttest:digimon/wide"
ICONIC = "dw.charttest:digimon/iconic"     # the tester, renamed, with a chart icon file (ICON_FILE, written below)
ICON_SPECIES = (63, 113, 114)              # roster: Panjyamon (disc art), Meteormon (placeholder), 114 (Machinedramon's art)
# A chart icon file made here (no game data): a 4-bit TIM, one CLUT row of 15 far-apart colours (each channel 0, 15 or
# 31) and transparent 0, a 16x16 pattern.
ICON_FILE = (struct.pack("<IIIHHHH", 0x10, 8, 44, 0, 0, 16, 1) +
             struct.pack("<16H", 0, *[(i % 3 * 15 + (i % 3 > 1)) | (i // 3 % 3 * 15 + (i // 3 % 3 > 1)) << 5 |
                                      (i // 9 * 15 + (i // 9 > 1)) << 10 for i in range(1, 16)]) +
             struct.pack("<IHHHH", 140, 0, 0, 4, 16) +
             bytes(((x + y) % 15 + 1) | (((x + 1 + y * 3) % 15 + 1) << 4) for y in range(16) for x in range(0, 16, 2)))
VRAM_ICONS = (576, 256, 64, 120)            # dw_chart.cpp's icon block: 96 16x16 slots (16 a row), then their CLUTs
WIDE_INTO = ["greymon", "tyrannomon", "meramon", "birdramon", "centarumon", "monochromon", "drimogemon"]


def write_chart_pack(build):
    root = os.path.join(build, "mods", "packs")
    if os.path.isdir(root) and os.listdir(root):
        raise SystemExit("the chart mode needs an empty packs folder: %s holds %s" % (root, os.listdir(root)))
    shutil.copytree(os.path.join(ROOT, "packs", "dw.test"), os.path.join(root, "dw.test"))
    pack = os.path.join(root, "dw.charttest")
    tester = open(os.path.join(ROOT, "packs", "dw.test", "digimon", "tester", "digimon.toml")).read()
    wide = tester.replace('name = "Tester"', 'name = "Wide"').replace(
        'into = ["stock:digimon/greymon"]', "into = [%s]" % ", ".join('"stock:digimon/%s"' % n for n in WIDE_INTO)).replace(
        "hidden = false", 'hidden = false\nicon = "stock:texture/gabumon"')                      # a stock icon on page 2
    iconic = tester.replace('name = "Tester"', 'name = "Iconic"').replace("hidden = false",
                                                                         'hidden = false\nicon = "icon.tim"')
    assert wide != tester and "Wide" in wide and 'icon = "icon.tim"' in iconic
    for rel, text in (("pack.toml", CHART_PACK["pack.toml"]), ("digimon/wide/digimon.toml", wide),
                      ("digimon/iconic/digimon.toml", iconic),
                      ("digimon/iconic/icon.tim", ICON_FILE + bytes(4 << 20))):  # a 4 MiB tail: only the head is read
        os.makedirs(os.path.dirname(os.path.join(pack, rel)), exist_ok=True)
        with open(os.path.join(pack, rel), "wb") as fh:
            fh.write(text if isinstance(text, bytes) else text.encode())
    return root


def vram_block(s):
    """dw_chart.cpp's icon block as halfwords, row by row (VRAM_ICONS' w a row)."""
    x, y, w, h = VRAM_ICONS
    hx = s.g.d.cmd("vram_peek", x=x, y=y, w=w, h=h)["hex"]
    return [int(hx[i:i + 4], 16) for i in range(0, len(hx), 4)]


def tim_parts(tim):
    """(16 CLUT halfwords, 16 image rows of 4 halfwords) of a chart icon TIM."""
    img = struct.unpack_from("<64H", tim, 64)
    return list(struct.unpack_from("<16H", tim, 20)), [list(img[r * 4:r * 4 + 4]) for r in range(16)]


def in_block(block, tim):
    """Whether the block holds tim's image in a slot and its CLUT in a CLUT slot."""
    clut, rows = tim_parts(tim)
    w = VRAM_ICONS[2]
    at = lambda x, y, n: block[y * w + x:y * w + x + n]
    image = any(all(at(i % 16 * 4, i // 16 * 16 + r, 4) == rows[r] for r in range(16)) for i in range(96))
    return image and any(at(j % 4 * 16, 96 + j // 4, 16) == clut for j in range(96))


def icon_matches(png, xy, tim):
    """The share of tim's opaque pixels whose screen colour at (x, y) is nearest its own CLUT entry (among the opaque
    entries the icon uses): 1.0 when the 16x16 drawn there is this icon."""
    clut, _ = tim_parts(tim)
    idx = [tim[64 + i // 2] >> (4 * (i & 1)) & 15 for i in range(256)]
    rgb = {i: ((c & 31) << 3, (c >> 5 & 31) << 3, (c >> 10 & 31) << 3) for i, c in enumerate(clut) if i in idx and c}
    px = icon_px(png, xy)
    hit = n = 0
    for i, k in enumerate(idx):
        if k in rgb:
            p = px[i * 3:i * 3 + 3]
            n += 1
            hit += min(rgb, key=lambda j: sum((p[c] - rgb[j][c]) ** 2 for c in range(3))) == k
    return hit / n if n else 0.0


def icon_tims(a):
    """({species: TIM} of the disc art (content_check_test disc-art, no cache), the placeholder TIM of a name)."""
    exe = os.path.join(a.build, "content_check_test.exe")
    out = subprocess.run([exe, "disc-art", "", "--disc", a.bin], capture_output=True, text=True).stdout.splitlines()
    art = {int(ln.split()[0]): bytes.fromhex(ln.split()[1]) for ln in out[1:]}
    holder = lambda name: bytes.fromhex(subprocess.run([exe, "icon-placeholder", name], capture_output=True,
                                                       text=True).stdout.split()[0])
    return art, holder


def chart_lines(s, xy=None):
    """`content chart`: the head line {page, pages, col, row, key, dpage, dpages} and boxes [(page, col, row, key, raised,
    icon)]; xy, when given a dict, gets each key's icon screen place (x, y)."""
    text = s.paged("chart")
    head, boxes = {}, []
    for ln in text.splitlines():
        m = re.match(r"chart page (\d+) pages (\d+) cursor (-?\d+) (-?\d+) box (\S+) detail (\d+) (\d+)", ln)
        if m:
            head = dict(page=int(m[1]), pages=int(m[2]), col=int(m[3]), row=int(m[4]), key=m[5], dpage=int(m[6]),
                        dpages=int(m[7]))
        m = re.match(r"box (\d+) (\d+) (\d+) (\S+) (\d) (\S+)(?: (-?\d+) (-?\d+))?", ln)
        if m:
            boxes.append((int(m[1]), int(m[2]), int(m[3]), m[4], int(m[5]), m[6]))
            if xy is not None and m[7] is not None:
                xy[m[4]] = (int(m[7]), int(m[8]))
    return head, boxes


def detail_lines(s, key):
    """`content chart detail <key>`: [(from keys, into keys)] per detail page."""
    out = []
    for ln in s.paged("chart detail " + key).splitlines():
        m = re.match(r"page \d+ from (\S*) into (\S*)", ln)
        if m:
            out.append(([k for k in m[1].split(",") if k], [k for k in m[2].split(",") if k]))
    return out


def chart(a):
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            fails.append(msg)
        return cond

    cases = a.case or ["pages", "icon_override", "hidden_raised", "detail_pages", "savestate", "icons",
                       "stock_63_65"]
    cells = stock_cells(a.bin)
    packs = None
    try:
        if set(cases) - {"stock_63_65"}:
            packs = write_chart_pack(a.build)
            want = subprocess.run([os.path.join(a.build, "content_check_test.exe"), "chart-layout", packs, "--roster",
                                   "--disc", a.bin], capture_output=True, text=True).stdout
            want = sorted(tuple(int(x) for x in ln.split()[:3]) + tuple(ln.split()[3:5]) for ln in want.splitlines()
                          if re.match(r"\d+ \d+ \d+ ", ln))
            check(len(want) > 61 + 52, "content_check places %d boxes with the roster and the packs" % len(want))
            s = Session(a, a.build, "chart_roster", ROSTER, check)
            try:
                s.f.enter()
                s.raise_species(RAISED)
                s.g.advance(10)
                if "detail_pages" in cases:           # raised through the game's own call, in the field (tickConditions)
                    v = re.search(r"bind \S+ -> (\d+)", s.cmd("slot bind " + WIDE) + (time.sleep(2) or "") + s.cmd("slot log"))
                    check(v is not None, "the wide Digimon is bound to a slot")
                    if v:
                        s.cmd("raised guest set %s" % v.group(1))
                        s.g.advance(60)
                    check(s.cmd("raised " + WIDE).strip() == "1", "the wide Digimon is raised")
                if "icons" in cases:                  # three roster species and the icon file's Digimon, raised
                    for sp in ICON_SPECIES:
                        s.cmd("raised guest set %d" % sp)
                    s.cmd("slot bind " + ICONIC)
                    time.sleep(2)
                    v = re.search(r"bind %s -> (\d+)" % re.escape(ICONIC), s.cmd("slot log"))
                    check(v is not None, "the icon file's Digimon is bound to a slot")
                    if v:
                        s.cmd("raised guest set %s" % v.group(1))
                    s.g.advance(60)
                    check(s.cmd("raised " + ICONIC).strip() == "1" and
                          all(s.cmd("raised %d" % sp).strip() == "1" for sp in ICON_SPECIES),
                          "the icon file's Digimon and roster species %s are raised" % (ICON_SPECIES,))
                chart_roster_cases(s, cases, want, cells, check)
            finally:
                s.close()
        if "stock_63_65" in cases:
            if packs:
                shutil.rmtree(packs, ignore_errors=True)
                packs = None
            s = Session(a, a.build, "chart_stock_63_65", "", check)
            try:
                s.f.enter()
                block0 = vram_block(s)
                s.open_chart()
                s.press("cross", 30)
                s.goto(2, 3)
                s.g.advance(30)
                check(vram_block(s) == block0, "roster off, no packs: page 1 leaves the VRAM icon block untouched")
                s.close_menu()
                cached = lambda: [n for n in os.listdir(os.path.join(s.out, "cards")) if n.startswith("chart-icons-")]
                check(cached() == [], "roster off, no packs: no disc-art cache beside the cards (R17): %s" % cached())
                head, boxes = chart_lines(s)
                had = s.cmd("raised %d" % GIGADRAMON).strip() == "1"
                check(head.get("pages") == (2 if had else 1), "roster off, no packs: %d page(s) before raising "
                      "Gigadramon (raised already: %s): %s" % (2 if had else 1, had, head))
                for sp in ("botamon", "koromon", "greymon"):   # nothing added: the stock row, slot for slot
                    head1 = s.paged("chart detail stock:digimon/" + sp).splitlines()[0]
                    check(head1 == "pages 1 verbatim", "roster off, no packs: %s's detail is its stock row (%s)" % (
                        sp, head1))
                s.cmd("raised guest set %d" % GIGADRAMON)  # the game's own call, in the field (tickConditions)
                s.g.advance(60)
                s.open_chart()
                s.press("cross", 30)
                head, boxes = chart_lines(s)
                check(head.get("pages") == 2 and any(b[0] == 1 and b[3] == "stock:digimon/gigadramon" and b[4]
                                                     for b in boxes),
                      "Gigadramon raised: page 2 holds it, raised: %s" % [b for b in boxes if b[0] == 1])
                s.goto(0, 6)
                s.press("down")
                head, _ = chart_lines(s)
                check((head.get("col"), head.get("row")) == (0, BUTTON_ROW), "down past column 0 reaches the page "
                      "button: %s" % head)
                s.press("cross", 30)
                head, _ = chart_lines(s)
                check(head.get("page") == 1, "X on the button turns to page 2")
                s.g.artifact_shot(os.path.join(s.out, "page2.png"))
                check(len(cached()) == 1, "page 2 drew Gigadramon's disc art: the art was cut and cached then: %s" %
                      cached())
                s.press("up")
                s.press("cross", 40)
                check(s.i8(MENU_STATE) == 3, "X on page 2's Gigadramon opens its detail box")
                s.g.artifact_shot(os.path.join(s.out, "page2_detail.png"))
                s.press("triangle", 40)
            finally:
                s.close()
    finally:
        if packs:
            shutil.rmtree(packs, ignore_errors=True)
    print("RESULT chart chart: %s" % ("FAIL %s" % fails if fails else "PASS"), flush=True)
    return 1 if fails else 0


def chart_roster_cases(s, cases, want, cells, check):
    s.open_chart()
    s.press("cross", 30)
    head, boxes = chart_lines(s)
    pages = 1 + max(w[0] for w in want)
    if "pages" in cases:
        check(head.get("pages") == pages, "the chart has %d pages: %s" % (pages, head))
        check(sorted(b[:4] + b[5:] for b in boxes) == want, "the game's boxes and icon sources are content_check's "
              "(%d vs %d)" % (len(boxes), len(want)))
        check([b[5] for b in boxes if b[3] == WIDE] == ["stock"], "the wide Digimon's [chart] icon is a stock one")
        s.goto(0, 6)
        s.press("down")
        head, _ = chart_lines(s)
        check((head.get("col"), head.get("row")) == (0, BUTTON_ROW), "page 1: down past (0, 6) reaches the button")
        seen = set()
        for p in range(pages):
            head, _ = chart_lines(s)
            check(head.get("page") == p, "on page %d" % (p + 1))
            s.g.artifact_shot(os.path.join(s.out, "page%d.png" % (p + 1)))
            on = sorted(b for b in boxes if b[0] == p)
            s.press("up")
            for c in sorted({b[1] for b in on}):
                rows = [b[2] for b in on if b[1] == c]
                s.goto(c, 0)
                for r in range(max(rows) + 1):
                    h, _ = chart_lines(s)
                    seen.add((p, h["col"], h["row"], h["key"]))
                    s.press("down", 8)
            want_p = {(b[0], b[1], b[2], b[3]) for b in on}
            check(want_p <= seen, "page %d: the cursor reaches all %d boxes (missing %s)" % (
                p + 1, len(want_p), sorted(want_p - seen)[:4]))
            s.goto(0, max(b[2] for b in on if b[1] == 0))
            s.press("down")
            s.press("cross", 30)
        head, _ = chart_lines(s)
        check(head.get("page") == 0, "X on the last page's button wraps to page 1")
        s.press("left", 30)
        head, _ = chart_lines(s)
        check(head.get("page") == pages - 1, "Left on the button turns back to page %d" % pages)
        s.press("right", 30)
        head, _ = chart_lines(s)
        check(head.get("page") == 0, "Right on the button turns forward to page 1")
    if "icon_override" in cases:                  # R14: a pack's [chart] icon on a stock page-1 Digimon (Betamon,
        boxes_xy = stock_boxes(s.a.bin)           # given Koromon's icon) is drawn through the one icon function
        betamon = [b for b in boxes if b[3] == "stock:digimon/betamon"]
        check(betamon and betamon[0][4] == 1 and betamon[0][5] == "stock", "Betamon is raised, its icon a stock one: "
              "%s" % betamon)
        s.goto(0, 0)
        frames = list(s.frames("icon_override").values())
        same = [p for p in frames if icon_px(p, boxes_xy[4]) == icon_px(p, boxes_xy[KOROMON])]
        check(frames and len(same) == len(frames), "page 1 draws Betamon's box with Koromon's icon in every frame "
              "(%d of %d)" % (len(same), len(frames)))
        check(frames and icon_px(frames[0], boxes_xy[4]) != icon_px(frames[0], boxes_xy[1]), "and not an empty or "
              "other icon (it differs from Botamon's)")
    if "hidden_raised" in cases:
        check(s.cmd("raised stock:digimon/agumon").strip() == "1", "Agumon is raised")
        check(not any(b[3] == "stock:digimon/agumon" for b in boxes), "hidden Agumon has no box")
        s.goto(*cells[AGUMON])
        head, _ = chart_lines(s)
        s.press("cross", 40)
        check(s.i8(MENU_STATE) == 2 and head.get("key") == "-", "X on Agumon's empty box opens nothing: %s" % head)
        s.g.artifact_shot(os.path.join(s.out, "hidden_agumon.png"))
        d = detail_lines(s, "stock:digimon/koromon")
        check(d and not any("stock:digimon/agumon" in f + i for f, i in d), "Koromon's detail leaves Agumon out: %s" % d)
        d = detail_lines(s, "stock:digimon/greymon")
        check(d and not any("stock:digimon/agumon" in f for f, i in d), "Greymon's detail leaves Agumon out: %s" % d)
    if "detail_pages" in cases:
        d = detail_lines(s, WIDE)
        check(len(d) == 2 and len(d[0][1]) == 6 and len(d[1][1]) == 1 and
              sorted(d[0][1] + d[1][1]) == sorted("stock:digimon/" + n for n in WIDE_INTO),
              "the wide Digimon's 7 evolutions over 2 detail pages, 6 and 1, none cut: %s" % d)
        head, boxes = chart_lines(s)
        at = [b for b in boxes if b[3] == WIDE]
        if check(at and at[0][4] == 1, "the wide Digimon is on the chart, raised: %s" % at):
            while chart_lines(s)[0].get("page") != at[0][0]:
                s.goto(0, 0)
                s.goto(0, max(b[2] for b in boxes if b[0] == chart_lines(s)[0]["page"] and b[1] == 0))
                s.press("down")
                s.press("cross", 30)
            s.goto(at[0][1], at[0][2])
            s.press("cross", 40)
            head, _ = chart_lines(s)
            check(s.i8(MENU_STATE) == 3 and head.get("dpages") == 2 and head.get("dpage") == 0,
                  "its detail box opens on detail page 1 of 2: %s" % head)
            s.g.artifact_shot(os.path.join(s.out, "wide_detail1.png"))
            s.press("cross", 30)
            check(chart_lines(s)[0].get("dpage") == 1, "X turns the detail box to page 2")
            s.g.artifact_shot(os.path.join(s.out, "wide_detail2.png"))
            s.press("cross", 30)
            check(chart_lines(s)[0].get("dpage") == 0, "and wraps to page 1")
            s.press("triangle", 40)
            check(s.i8(MENU_STATE) == 2, "Triangle closes it")
    if "savestate" in cases:
        s.goto(0, 0)
        s.goto(0, max(b[2] for b in boxes if b[0] == chart_lines(s)[0]["page"] and b[1] == 0))
        s.press("down")
        while chart_lines(s)[0].get("page") != 1:
            s.press("cross", 30)
        s.g.savestate("save", 7)
        s.press("cross", 30)
        moved = chart_lines(s)[0].get("page")
        s.g.savestate("load", 7)
        s.g.advance(30)
        head, _ = chart_lines(s)
        check(moved != 1 and head.get("page") == 1 and (head.get("col"), head.get("row")) == (0, BUTTON_ROW),
              "a savestate made on page 2 brings back page 2 and the button cursor (turned to %s first): %s" % (
                  moved, head))
        s.press("cross", 30)
        check(chart_lines(s)[0].get("page") == 2 % (1 + max(w[0] for w in want)), "and the page turns on from there")
    if "icons" in cases:
        chart_icons_case(s, check)


def turn_to(s, page):
    """The chart to page (0-based), the cursor left on the page button (so it covers no icon)."""
    for _ in range(64):
        head, boxes = chart_lines(s)
        if (head.get("col"), head.get("row")) != (0, BUTTON_ROW):
            s.goto(0, max(b[2] for b in boxes if b[0] == head["page"] and b[1] == 0))
            s.press("down")
        if chart_lines(s)[0].get("page") == page:
            return True
        s.press("cross", 30)
    return False


def chart_icons_case(s, check):
    art, holder = icon_tims(s.a)
    head, boxes = chart_lines(s)
    icon = {b[3]: b[5] for b in boxes}
    roster = [b[3] for b in boxes if b[0] > 0 and b[3].startswith("stock:digimon/")]  # 62-114: no stock icon
    check(len(roster) >= 52 and all(icon[k] in ("disc_art", "placeholder") for k in roster),
          "every roster box shows disc art or the placeholder: %s" % sorted({icon[k] for k in roster}))
    check(icon.get("stock:digimon/meteormon") == "placeholder" and icon.get("stock:digimon/_114") == "disc_art" and
          icon.get("stock:digimon/panjyamon") == "disc_art", "Meteormon has the placeholder, Panjyamon and the "
          "roster's 114 (Machinedramon) disc art")
    check(icon.get(ICONIC) == "file", "the pack's icon file is its chart icon: %s" % icon.get(ICONIC))
    want = {"stock:digimon/panjyamon": art.get(63), "stock:digimon/meteormon": holder("meteormon"),
            "stock:digimon/_114": art.get(114), ICONIC: ICON_FILE}
    page_of = {b[3]: b[0] for b in boxes}
    for key, tim in want.items():
        if not check(tim is not None and turn_to(s, page_of[key]), "%s's page (%d) is shown" % (key, page_of[key] + 1)):
            continue
        xy = {}
        chart_lines(s, xy)
        frames = list(s.frames("icon_" + key.split("/")[-1]).values())
        score = min((icon_matches(p, xy[key], tim) for p in frames), default=0)
        check(frames and score >= 0.95, "%s: its icon is drawn at %s in every frame (match %.2f)" % (key, xy[key], score))
        check(in_block(vram_block(s), tim), "%s: its icon and CLUT are in the VRAM icon block" % key)
    # The stock Card tab loads its card image over the block (CARD.ALL's TIMs sit at VRAM 576, 256, 75 x 180), so the
    # player menu itself owns the area. A savestate made on the chart, restored over the card image, brings the page
    # and its icons back; and the chart writes its icons again when it is shown after the card.
    cards = struct.unpack("<I", s.g.d.read(SCRIPT_STATE_PTR, 4))[0] + 0xD4   # ScriptState.cards, 4 bits a card
    s.g.d.write_bytes(bytes([s.g.d.read(cards + 6, 1)[0] | 0x10]), cards + 6)  # one of card 13

    def open_card():
        before = vram_block(s)
        s.press("triangle", 30)
        s.press("right", 40)
        s.press("right", 40)
        s.press("cross", 30)
        for b in ("right", "down", "right", "cross"):
            s.press(b, 40)
        card = vram_block(s)
        return s.i8(MENU_STATE) == 3 and card != before and not in_block(card, ICON_FILE)

    def drawn(label):
        xy = {}
        head, _ = chart_lines(s, xy)
        frames = list(s.frames(label).values())
        return (head.get("page") == page_of[ICONIC] and in_block(vram_block(s), ICON_FILE) and frames and
                min(icon_matches(p, xy[ICONIC], ICON_FILE) for p in frames) >= 0.95)

    # R18: the selected box blinks. On stock's blink ticks the icon is drawn from its rows 1-15 one pixel higher.
    turn_to(s, page_of[ICONIC])
    at = [b for b in chart_lines(s)[1] if b[3] == ICONIC][0]
    s.goto(at[1], at[2])
    xy = {}
    chart_lines(s, xy)
    x, y = xy[ICONIC]
    rest = ICON_FILE[:64] + ICON_FILE[64 + 8:] + bytes(8)      # the icon one row higher (rows 1-15, then empty)
    frames = list(s.frames("icon_blink", n=24).values())
    still = [p for p in frames if icon_matches(p, (x, y), ICON_FILE) >= 0.9]
    hop = [p for p in frames if icon_matches(p, (x, y), rest) >= 0.9]
    check(len(frames) >= 2 and still and hop and len(still) + len(hop) == len(frames),
          "the selected icon file's box blinks: %d frames, %d still, %d one pixel higher" % (len(frames), len(still),
                                                                                           len(hop)))
    turn_to(s, page_of[ICONIC])
    s.g.savestate("save", 8)
    check(open_card(), "the Card tab's card image lands over the icon block (menu state %d)" % s.i8(MENU_STATE))
    s.g.savestate("load", 8)
    s.g.advance(30)
    check(drawn("icon_restored"), "a savestate made on the icon file's page, restored over the card image, brings back "
          "the page and its icon (in the block and on screen)")
    check(open_card(), "the card image lands over the block again")
    s.press("triangle", 40)
    s.press("triangle", 30)
    s.press("left", 40)
    s.press("left", 40)
    s.press("cross", 30)
    check(turn_to(s, page_of[ICONIC]) and drawn("icon_after_card"),
          "back on the chart after the card, the icon file's icon is in the block and on screen again")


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
