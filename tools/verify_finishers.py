#!/usr/bin/env python3
"""A pack Digimon's own finisher in the running game (Part 3 Phase B: docs/CONTENT.md "[finisher]",
content/content_finisher.h). The test pack is built at run time from the developer's own images into a per-run temp
folder, copied into <build>/mods/packs for the run and removed after: nothing 1.5-derived is written to the repo.

  lend    The converted pack's species picked by rule (the lowest 1.5 id at level 3 whose finisher is the 1.5-only
          row 108 and whose effect's compatibility lists all hold its effect_type), copied into a scratch pack with a
          [finisher] from the 1.5 image: its EFEDAT file 178+slot through 1.5's own file table, the name from its
          model's last 16 bytes, its numbers row inline, no stand_in (the effect_type Digimon's stock finisher).
          Bound and made the partner, then in the battle room against stock enemies:
          - at rest: rows 0x3A-0x70 of MOVE_DATA and MOVE_NAMES are the disc executable's, its finisher byte the
            stand_in;
          - the lend: content.finisher.lend moved; the record's L is in 0x3A-0x6F and in no fighter's move list, row
            L is the declared numbers, MOVE_NAMES[L] reads the declared name, the arena finisher byte is L, every other
            row is the disc's (a stock enemy's finisher numbers and name among them);
          - the effect: content.finisher.effect moved; the EFE slot of 0x100 + L holds the pack's header with +0x30 =
            0x100 + L (the stock slot L header differs), its surviving bytes are nearer the pack's than the stock
            file's; every effect of the fight's list is loaded and the list's state is 0, not -3; a stock enemy's
            loaded finisher effect has the stock header;
          - the finisher plays (its animation) with no regular move equipped and an enemy's HP falls after it starts;
            then a regular move lands (verify_content.land_moves); won, the rows are the disc's again and the
            finisher byte the stand_in;
          - a savestate made in that fight, loaded after it ended: the record and the lent rows come back with it, the
            finisher plays and hits again, and the win restores;
          - the record zeroed mid-fight and a finisher row and name scribbled: the win still restores every row (the
            restore reads no record);
          - a row scribbled on the field (lent rows a savestate brought back without their record): the next fight's
            lend leaves every row but L the disc's; lost, every row is the disc's;
          - fled: every row is the disc's;
          - each fight's hook calls by backend: --cold every BTL hook interpreted (efe_loaded's caller is the
            executable's file queue, so it counts as .other); warm, native overlay code on, none interpreted.
          Then a second launch, the same Digimon with no [finisher]: no content.finisher counter moves and the rows
          stay the disc's through a fight.
  --cold  the whole mode with native overlay code off (overlay_native_off).

  Each launch takes the next port up from --port. state.toml is restored and mods/packs removed in a finally.

  py -3.12 tools/verify_finishers.py lend --build <abs build-debug> --seed <card dir> --port 14000 [--cold]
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
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dw15_scratch                                                                          # noqa: E402
from dw15_verify_common import (DW15_MOVE_DATA, FINISHER, ROOT, dw15_species, next_port)    # noqa: E402
from field_drive import (BATTLE, CURRENT_COMMAND, ENEMY_COUNT, ENEMY_IDS, HOVERED_COMMAND,  # noqa: E402
                         IS_SCRIPT_PAUSED, NPC_BASE, NPC_SIZE, PARTNER_ANIM, PARTNER_LIVES, PARTNER_MAX_HP,
                         PARTNER_STATS)
from verify_content import (ARENA, DD_STRIDE, ENTITY_TABLE, L, Run, bind, equip_moves,      # noqa: E402
                            install_packs, land_moves, setup)
from verify_roster_training import fresh                                                     # noqa: E402

MOVE_DATA, MOVE_NAMES = 0x8012623C, 0x80126054
LEND = ARENA + L["CONTENT_OFF_FINISHER_LEND"]   # 4 records {id, type, multiplier, flags}, then 4 names of 20 B
UNKNOWN_MODEL, MODEL_SIZE = 0x80137218, 0x1C    # the EFE ModelComponents[16]: useCount +0, mmdPtr +0xC
EFE_LOADED = 0x80139A0C                         # EFE_LOADED_MOVE_DATA int16[17]
LOAD_EFE_STATE = 0x80134E85                     # BTL_loadMoveEFE's isLoaded (int8): 0 done, -3 an id mismatch
ENTITY_MOVES = 0x44                             # DigimonEntity: stats (+0x38) .base.moves[4] (+12): animations
REMAP = 0x801F07E0                              # 1.5: u16 per type 180..: move b9-15, two-hit b8, EFEDAT slot b0-7
EFE = 0x5000                                    # one EFEDAT entry
HOOKS = ("efe_init", "combat_end", "efe_loaded")
PACK = "fintest"


def u32(b, at=0):
    return struct.unpack_from("<I", b, at)[0]


def efe_lists(b):
    """The species lists of an effect's script (dw_tables.Disc.efe_lists' rule, over bytes)."""
    out = []
    for p in range(0x34, len(b) - 8, 2):
        op, off, head, nxt = struct.unpack_from("<HhhH", b, p)
        if op & 0xFF == 0x0C and head and nxt == 0x000E:
            q, types = 0x34 + off, []
            while 0 <= q < len(b) - 2 and struct.unpack_from("<h", b, q)[0] >= 0:
                types.append(struct.unpack_from("<h", b, q)[0])
                q += 10
            if types and max(types) <= 0x17F:
                out.append(types)
    return out


def pick(a, disc):
    """The test species and its finisher, read here from the 1.5 image: {key, id, slot, two_hit, row, name, effect,
    stand_in}. Picked by rule, never by name."""
    from check_dw15_compat import RELOCATED, Disc as Image, Exe
    img = Image(a.dw15)
    exe = Exe(img.file("/SLUS_010.32"), RELOCATED)
    files = dw15_scratch.file_table(exe)
    sp = {s["id"]: dict(s, key=k) for k, s in dw15_species(a.dw15, disc).items()}
    efedat = files["EFEDAT.EFE"][0]
    for t in sorted(sp):
        r = struct.unpack("<H", exe.at(REMAP + 2 * (t - 180), 2))[0] if t >= 180 else 0
        row = exe.at(dw15_scratch.DIGIMON_DATA + t * DD_STRIDE, DD_STRIDE)
        moves = [m for m in row[35:51] if m != 0xFF]
        fin = moves[-1] if moves and moves[-1] in FINISHER else -1
        if not r or row[29] != 3 or fin != 108 or r >> 9 != fin:
            continue
        numbers = exe.at(DW15_MOVE_DATA + 16 * fin, 16)
        if numbers == disc.ex(MOVE_DATA + 16 * fin, 16):
            continue                                            # a stock row: not the 1.5-only case
        slot = r & 0xFF
        effect = img.user((efedat + (178 + slot) * 10) * 2048, EFE)
        lists, ot = efe_lists(effect), sp[t]["ot"]
        if not any(ot in x for x in lists):        # [21, 143] lists are in every file, dead (preflight Q3)
            continue
        word = struct.unpack("<I", exe.at(dw15_scratch.MMD_NAMES + 4 * t, 4))[0]
        mmd = exe.at(word, 16).split(b"\0")[0].decode("ascii").upper() + ".MMD"
        lba, size = files[mmd]
        name = img.user(lba * 2048 + size - 16, 16).split(b"\0")[0]
        return dict(key=sp[t]["key"], id=t, slot=slot, two_hit=(r >> 8) & 1, row=numbers, name=name, effect=effect,
                    stand_in=sp[t]["finisher"], effect_type=ot, lists=lists)
    raise SystemExit("no level-3 converted species with the 1.5-only finisher row 108 and matching lists")


def build_pack(a, s, tmp, table=True):
    """The scratch pack: the converted folder of s, its evolution edges dropped (they name the converted pack's keys),
    and with table its `finisher = <id>` line replaced by a [finisher] table. -> the pack folder."""
    conv = os.path.join(tmp, "conv")
    if not os.path.isdir(conv):
        out = subprocess.run([os.path.join(a.build, "content_check.exe"), "convert-dw15", conv, "--disc",
                              os.path.join(ROOT, "disc", "Digimon World (USA).bin"), "--dw15", a.dw15],
                             capture_output=True, text=True)
        if out.returncode:
            raise SystemExit("convert-dw15 failed: %s %s" % (out.stdout, out.stderr))
    pack = os.path.join(tmp, "pack_table" if table else "pack_plain")
    shutil.rmtree(pack, ignore_errors=True)
    d = os.path.join(pack, "digimon", s["key"])
    shutil.copytree(os.path.join(conv, "digimon", s["key"]), d)
    with open(os.path.join(pack, "pack.toml"), "w", newline="\n") as fh:
        fh.write('format = 1\nid = "%s"\nversion = "1.0.0"\ncontent_system = "1.0"\n' % PACK)
    text = open(os.path.join(d, "digimon.toml"), encoding="utf-8").read()
    text = re.sub(r"(?m)^(from|into) = .*\n", "", text)
    if table:
        text = re.sub(r"(?m)^finisher = .*\n", "", text)
        r = s["row"]
        text += ('\n[finisher]\neffect = "finisher.efe"\nname = "%s"\ntwo_hit = %s\n\n[finisher.numbers]\n'
                 "distance = %d\npower = %d\nmp = %d\niframes = %d\nrange = %d\nspecial = %d\nstatus = %d\n"
                 "accuracy = %d\nstatus_chance = %d\nflags = %d\nmultiplier = %d\n"
                 % (s["name"].decode("ascii").replace("\\", "\\\\").replace('"', '\\"'),
                    "true" if s["two_hit"] else "false", *struct.unpack_from("<ih", r), *r[6:14], r[15]))
        with open(os.path.join(d, "finisher.efe"), "wb") as fh:
            fh.write(s["effect"])
    with open(os.path.join(d, "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    out = subprocess.run([os.path.join(a.build, "content_check.exe"), "check", os.path.dirname(pack)],
                         capture_output=True, text=True)
    return pack, out


class Fin:
    """One launch's checks."""

    def __init__(self, r, a, s, disc, value):
        self.r, self.g, self.f, self.check, self.a, self.s, self.disc, self.v = r, r.g, r.f, r.check, a, s, disc, value
        self.pristine = disc.ex(MOVE_DATA, 122 * 16), disc.ex(MOVE_NAMES, 122 * 4)
        self.efedat = disc.read("EFEDAT.EFE")
        self.phases = []

    def counters(self, prefix="content.finisher."):
        return {k: v for k, v in self.r.counters().items() if k.startswith(prefix)}

    def rows(self):
        return self.g.d.read(MOVE_DATA, 122 * 16), self.g.d.read(MOVE_NAMES, 122 * 4)

    def differing(self, skip=()):
        """Finisher ids 0x3A-0x70 whose row or name word differs from the disc executable's."""
        (data, names), (pd, pn) = self.rows(), self.pristine
        return [m for m in FINISHER if m not in skip and (data[16 * m:16 * m + 16] != pd[16 * m:16 * m + 16] or
                                                         names[4 * m:4 * m + 4] != pn[4 * m:4 * m + 4])]

    def dd_moves(self, t):
        return list(self.g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + t * DD_STRIDE + 35, 16))

    def fin_byte(self):
        m = self.dd_moves(self.v)
        n = m.index(0xFF) if 0xFF in m else 16
        return m[n - 1] if n else None

    def fighters(self):
        """[(entity address, type)] in fighter order: ENTITY_TABLE[entityIds[i]], i = 0..ENEMY_COUNT."""
        n = struct.unpack("<h", self.g.d.read(ENEMY_COUNT, 2))[0]
        out = []
        for i in self.g.d.read(ENEMY_IDS, 4)[:n + 1]:
            p = u32(self.g.d.read(ENTITY_TABLE + 4 * i, 4))
            out.append((p, struct.unpack("<i", self.g.d.read(p, 4))[0]))
        return out

    def record(self):
        b = self.g.d.read(LEND, 16)
        return [tuple(b[4 * i:4 * i + 4]) for i in range(4) if b[4 * i]]

    def at_rest(self, label):
        bad = self.differing()
        self.check(not bad, "%s: rows 0x3A-0x70 of MOVE_DATA and MOVE_NAMES are the disc executable's (differing %s)"
                   % (label, [hex(m) for m in bad]))
        self.check(self.fin_byte() == self.s["stand_in"], "%s: the partner row's finisher byte is its stand_in %d (%s)"
                   % (label, self.s["stand_in"], self.fin_byte()))
        self.check(not self.record(), "%s: the lend record is clear (%s)" % (label, self.record()))

    def lent(self, label, scribbled=()):
        """The lend in a running fight: -> L or None."""
        rec = self.record()
        types = self.fighters()
        lists = {t: self.dd_moves(t) for _p, t in types}
        mine = [x for x in rec if x[1] == self.v]
        if not self.check(len(mine) == 1, "%s: the record lends the partner's type %d one id (%s; fighters %s)"
                          % (label, self.v, rec, [t for _p, t in types])):
            return None
        Lid = mine[0][0]
        own = lists[self.v][:lists[self.v].index(0xFF) if 0xFF in lists[self.v] else 16][:-1]   # less its finisher
        held = sorted({m for t, ms in lists.items() for m in ms if m != 0xFF and t != self.v} | set(own) |
                      {self.s["stand_in"]})
        self.check(0x3A <= Lid <= 0x6F and Lid not in held and Lid != self.s["stand_in"],
                   "%s: L = %d is in 0x3A-0x6F and in no fighter's move list (held %s)" % (label, Lid, held))
        self.check(mine[0][2:] == (self.s["row"][15], 1 if self.s["two_hit"] else 0),
                   "%s: the record's multiplier and flags (%s)" % (label, mine[0]))
        data, names = self.rows()
        self.check(data[16 * Lid:16 * Lid + 16] == self.s["row"], "%s: row %d is the declared numbers (%s, want %s)"
                   % (label, Lid, data[16 * Lid:16 * Lid + 16].hex(), self.s["row"].hex()))
        p = u32(names, 4 * Lid)
        got = self.g.d.read(p, 17).split(b"\0")[0] if 0x80000000 <= p < 0xA0000000 else b"?"
        self.check(got == self.s["name"], "%s: MOVE_NAMES[%d] (0x%08X) reads the declared name (%r)" % (label, Lid, p, got))
        self.check(self.fin_byte() == Lid, "%s: the partner row's finisher byte is L (%s)" % (label, self.fin_byte()))
        bad = self.differing(skip=(Lid,) + tuple(scribbled))
        self.check(not bad, "%s: every other row 0x3A-0x70 and its name is the disc's, the stock enemies' finishers "
                   "among them (differing %s)" % (label, [hex(m) for m in bad]))
        return Lid

    def effects(self, label, Lid):
        """The fight's effect list after the load."""
        g = self.g
        state = struct.unpack("<b", g.d.read(LOAD_EFE_STATE, 1))[0]
        loaded = set(struct.unpack("<16h", g.d.read(EFE_LOADED, 32)))
        want = set()
        for p, t in self.fighters():
            for anim in g.d.read(p + ENTITY_MOVES, 4):
                if anim != 0xFF and 0 <= anim - 0x2E < 16:
                    m = self.dd_moves(t)[anim - 0x2E]
                    if m != 0xFF:
                        want.add(m + 0x100)
        self.check(state == 0 and want <= loaded and 0x100 + Lid in loaded,
                   "%s: every effect of the fight's list is loaded (state %d, not -3; wanted %s, loaded %s)"
                   % (label, state, sorted(hex(x) for x in want), sorted(hex(x) for x in loaded if x >= 0)))
        comps = {u32(g.d.read(UNKNOWN_MODEL + MODEL_SIZE * i, 4)): u32(g.d.read(UNKNOWN_MODEL + MODEL_SIZE * i + 12, 4))
                 for i in range(16)}
        buf = comps.get(0x100 + Lid)
        if not self.check(buf is not None, "%s: an EFE model slot holds 0x%X" % (label, 0x100 + Lid)):
            return
        mem = g.d.read(buf, EFE)
        pack, stock = self.s["effect"].ljust(EFE, b"\0"), self.efedat[Lid * EFE:(Lid + 1) * EFE]
        hdr_ok = mem[:0x30] == pack[:0x30] and u32(mem, 0x30) == 0x100 + Lid
        self.check(hdr_ok and stock[:0x30] != pack[:0x30],
                   "%s: slot 0x%X holds the pack's header, +0x30 = 0x%X (%s; the stock slot's header differs: %s)"
                   % (label, 0x100 + Lid, u32(mem, 0x30), hdr_ok, stock[:0x30] != pack[:0x30]))
        end = min(EFE, 0x34 + struct.unpack_from("<i", pack, 0x18)[0])     # the heap moves on by tmdEnd + 0x34
        eq_pack = sum(1 for i in range(0x34, end) if mem[i] == pack[i])
        eq_stock = sum(1 for i in range(0x34, end) if mem[i] == stock[i])
        self.check(eq_pack > eq_stock, "%s: the slot's bytes 0x34-0x%X are nearer the pack's (%d equal) than the stock "
                   "file's (%d equal); the setup rewrites parts in place" % (label, end, eq_pack, eq_stock))
        for p, t in self.fighters()[1:]:                                    # a stock enemy's finisher effect
            ms = [m for m in self.dd_moves(t) if m != 0xFF]
            fe = ms[-1] if ms and ms[-1] in FINISHER else None
            if fe is not None and 0x100 + fe in comps:
                sh = self.efedat[fe * EFE:fe * EFE + 0x34]
                self.check(g.d.read(comps[0x100 + fe], 0x34) == sh, "%s: enemy %d's finisher effect 0x%X has the stock "
                           "header" % (label, t, 0x100 + fe))

    def hook_phase(self, label, c0, init=True):
        """Each BTL hook's calls since c0 by backend; init False: a fight loaded from a savestate (no init, no load)."""
        c1 = self.counters("content.finisher.hook.")
        d = {k[len("content.finisher.hook."):]: c1[k] - c0.get(k, 0) for k in c1 if c1[k] != c0.get(k, 0)}
        self.phases.append((label, d))
        print("MEASURE hooks %s: %s" % (label, json.dumps(d, sort_keys=True)), flush=True)
        fired = {h: sum(n for k, n in d.items() if k.startswith(h + ".")) for h in (HOOKS if init else HOOKS[1:2])}
        interp = {h: d.get(h + ".interp", 0) for h in HOOKS}
        self.check(all(fired.values()), "%s: every BTL hook fired (%s)" % (label, fired))
        if self.a.cold:
            self.check((interp["efe_init"] or not init) and interp["combat_end"],
                       "%s: cold, the overlay's hooks were interpreted (%s)" % (label, interp))
        else:
            self.check(not any(interp.values()), "%s: warm, no hook call was interpreted (%s)" % (label, interp))

    def finisher_hit(self, fin_anim, timeout=180):
        """Only the finisher equipped (no regular move can take its damage), the enemies' HP held up: square whenever
        the meter is full, until an enemy's HP falls after the finisher's animation started. -> (casts, damage events)."""
        g = self.g
        h16 = lambda at: struct.unpack("<h", g.d.read(at, 2))[0]
        equip_moves(g, [0xFF] * 3, fin_anim)
        held, casts, hits, last, t0 = {}, 0, 0, None, time.time()
        while time.time() - t0 < timeout and self.f.gstate() in BATTLE and not hits:
            anim = g.d.read(PARTNER_ANIM, 1)[0]
            casts += anim == fin_anim and last != fin_anim
            last = anim
            g.d.write_bytes(struct.pack("<h", 9999), PARTNER_MAX_HP + 4)
            for e in self.f.enemies():
                at = NPC_BASE + NPC_SIZE * e + 0x4C
                hp = h16(at)
                if casts and e in held and hp < held[e]:
                    hits += 1
                if e not in held or hp < 5000:
                    g.d.write_bytes(struct.pack("<h", 9000), at)
                    hp = 9000
                held[e] = hp
            g.route("2:square,2:none", poll_s=0.02)
        return casts, hits

    def start(self, label):
        g = self.g
        g.d.write_bytes(bytes([3]), PARTNER_LIVES)
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), PARTNER_MAX_HP)
        ok = self.r.battle()
        self.check(ok and g.partner_type == self.v, "%s: a battle starts with the pack Digimon (%d) as partner (%s)"
                   % (label, self.v, [t for _p, t in self.fighters()] if ok else None))
        return ok

    def control(self, label, hold=None, timeout=300):
        """Until the battle is over and the Tamer is free on the field."""
        g, f = self.g, self.f
        end = time.time() + timeout
        while time.time() < end and not (f.gstate() == 0 and g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1):
            if hold:
                hold()
            g.route("4:cross,20:none")
        return self.check(f.gstate() == 0 and g.tamer_state == 0, "%s: the battle ended and control returned (state %d, "
                          "tamer %d, room %d)" % (label, f.gstate(), g.tamer_state, f.screen()))

    def win(self):
        if self.f.gstate() in BATTLE:
            self.g.d.write_bytes(struct.pack("<h", 9999), PARTNER_MAX_HP + 4)
        for s in self.f.enemies():
            self.g.d.write_bytes(struct.pack("<h", 1), NPC_BASE + NPC_SIZE * s + 0x4C)

    def lose_hold(self):
        g = self.g
        if self.f.gstate() in BATTLE:     # 1 HP, never back up from 0 (field_drive.Field.lose)
            if struct.unpack("<h", g.d.read(PARTNER_MAX_HP + 4, 2))[0] > 1:
                g.d.write_bytes(struct.pack("<h", 1), PARTNER_MAX_HP + 4)
            for s in self.f.enemies():
                g.d.write_bytes(struct.pack("<h", 9000), NPC_BASE + NPC_SIZE * s + 0x4C)

    def flee(self, label):
        g = self.g
        end = time.time() + 60
        while time.time() < end and g.d.read(HOVERED_COMMAND, 1)[0] != 1 and self.f.gstate() in BATTLE:
            g.route("6:left,12:none")
        end = time.time() + 60
        while time.time() < end and g.d.read(CURRENT_COMMAND, 1)[0] != 1 and self.f.gstate() in BATTLE:
            g.route("6:cross,12:none")
        self.check(g.d.read(CURRENT_COMMAND, 1)[0] == 1, "%s: the Tamer runs" % label)


def lend_run(a, s, disc, pack):
    next_port(a)
    cleanup = install_packs(a, {PACK: pack})
    try:
        r = Run(a, "finishers_lend" + ("_cold" if a.cold else ""), "")
    except BaseException:
        cleanup()
        raise
    g, check = r.g, r.check
    key = "%s:digimon/%s" % (PACK, s["key"])
    try:
        g.d.cmd("overlay_native_off" if a.cold else "overlay_native_on")
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return r.finish("lend")
        rep = r.report()
        check(key in rep and "problem:" not in rep and "refused" not in rep,
              "the report lists %s with no problem" % key)
        r.f.enter()
        fresh(g)
        v = bind(r, [key])[key]
        if not check(isinstance(v, int), "%s is bound (%s)" % (key, v)):
            return r.finish("lend")
        setup(g, v)
        g.set("evo_timer", 0)
        fn = Fin(r, a, s, disc, v)
        fn.at_rest("at rest")
        moves = fn.dd_moves(v)
        regular = [0x2E + i for i, m in enumerate(moves) if m != 0xFF and m not in FINISHER][:3]
        fin_anim = 0x2E + moves.index(s["stand_in"])
        check(fin_anim == 0x2E + len([m for m in moves if m != 0xFF]) - 1,
              "its finisher is the last of its move list (animation 0x%X)" % fin_anim)
        g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
        equip_moves(g, regular, fin_anim)
        if not a.cold:                                  # warm: native overlay code, rebuilt where it is not yet
            g.d.cmd("autocompile_run")
            g.advance(120)
        c0 = fn.counters()
        h0 = fn.counters("content.finisher.hook.")

        # 1. Won, the finisher and a regular move landing; a savestate kept from the middle of it.
        if fn.start("win"):
            c1 = fn.counters()
            check(c1.get("content.finisher.lend", 0) > c0.get("content.finisher.lend", 0) and
                  c1.get("content.finisher.effect", 0) > c0.get("content.finisher.effect", 0),
                  "content.finisher.lend and .effect moved (%s)" % c1)
            Lid = fn.lent("win")
            if Lid:
                fn.effects("win", Lid)
            g.savestate("save", 1)
            casts, fhits = fn.finisher_hit(fin_anim)
            check(casts >= 1 and fhits >= 1, "win: the finisher (animation 0x%X) played and the enemies' HP fell after "
                  "it started, no regular move equipped (%d casts, %d damage events)" % (fin_anim, casts, fhits))
            seen, hits = land_moves(r, v, regular, fin_anim)
            print("MEASURE win: casts %s, damage events %s" % (seen, hits), flush=True)
            check(sum(hits.get(x, 0) for x in regular) >= 1, "win: a regular move landed (%s)" % hits)
            fn.control("win", fn.win)
            fn.at_rest("after the win")
            fn.hook_phase("win", h0)

        # 2. The savestate from inside that fight, loaded after it ended.
        g.savestate("load", 1)
        g.advance(30)
        h0 = fn.counters("content.finisher.hook.")    # after the load: a savestate may carry the counters back
        if check(r.f.gstate() in BATTLE, "savestate: back inside the fight (state %d)" % r.f.gstate()):
            Lid = fn.lent("savestate")
            casts, fhits = fn.finisher_hit(fin_anim)
            check(casts >= 1 and fhits >= 1, "savestate: the finisher played and hit (%d casts, %d damage events)"
                  % (casts, fhits))
            seen, hits = land_moves(r, v, regular, fin_anim)
            print("MEASURE savestate: casts %s, damage events %s" % (seen, hits), flush=True)
            fn.control("savestate", fn.win)
            fn.at_rest("after the loaded fight")
            fn.hook_phase("savestate", h0, init=False)

        # 3. The record zeroed mid-fight and a row scribbled: the win restores without it.
        h0 = fn.counters("content.finisher.hook.")
        if fn.start("no record"):
            Lid = fn.lent("no record")
            held = {m for _p, t in fn.fighters() for m in fn.dd_moves(t)}
            junk = next(m for m in range(0x6F, 0x3A, -1) if m != Lid and m not in held)
            g.d.write_bytes(bytes(256), LEND)
            g.d.write_bytes(bytes(range(16)), MOVE_DATA + 16 * junk)
            g.d.write_bytes(struct.pack("<I", 0x80010000), MOVE_NAMES + 4 * junk)
            land_moves(r, v, regular, fin_anim)       # the partner's own moves end it: written HP alone does not
            fn.control("no record", fn.win)
            fn.at_rest("no record: after the win")
            fn.hook_phase("no record", h0)

        # 4. A row scribbled on the field: the next fight's lend heals it; lost, all is the disc's.
        h0 = fn.counters("content.finisher.hook.")
        g.d.write_bytes(bytes(range(16, 32)), MOVE_DATA + 16 * 0x6F)
        g.d.write_bytes(struct.pack("<I", 0x80010000), MOVE_NAMES + 4 * 0x50)
        if fn.start("lose"):
            fn.lent("lose")
            fn.control("lose", fn.lose_hold)
            fn.at_rest("after the loss")
            fn.hook_phase("lose", h0)

        # 5. Fled.
        h0 = fn.counters("content.finisher.hook.")
        if fn.start("flee"):
            fn.lent("flee")
            fn.flee("flee")
            fn.control("flee")
            fn.at_rest("after fleeing")
            fn.hook_phase("flee", h0)
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
        print("MEASURE counters %s" % json.dumps(fn.counters(), sort_keys=True), flush=True)
        with open(os.path.join(r.out, "hooks.json"), "w") as fh:
            json.dump(fn.phases, fh, indent=1)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        return r.finish("lend" + (" --cold" if a.cold else ""))
    finally:
        cleanup()


def plain_run(a, s, disc, pack):
    """The same Digimon with no [finisher]: nothing moves, the rows stay the disc's."""
    next_port(a)
    cleanup = install_packs(a, {PACK: pack})
    try:
        r = Run(a, "finishers_plain" + ("_cold" if a.cold else ""), "")
    except BaseException:
        cleanup()
        raise
    g, check = r.g, r.check
    key = "%s:digimon/%s" % (PACK, s["key"])
    try:
        g.d.cmd("overlay_native_off" if a.cold else "overlay_native_on")
        if not check(r.wait_filled(), "dw.content filled the arena"):
            return r.finish("lend (no [finisher])")
        r.f.enter()
        fresh(g)
        v = bind(r, [key])[key]
        setup(g, v)
        g.set("evo_timer", 0)
        fn = Fin(r, a, s, disc, v)
        g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
        c0 = r.counters()
        check(not fn.differing(), "no [finisher]: the rows are the disc's at rest")
        if fn.start("no [finisher]"):
            check(not fn.differing() and not fn.record(), "no [finisher]: in the fight the rows are the disc's and "
                  "there is no record (%s)" % fn.record())
            moves = fn.dd_moves(v)
            regular = [0x2E + i for i, m in enumerate(moves) if m != 0xFF and m not in FINISHER][:3]
            land_moves(r, v, regular)
            fn.control("no [finisher]", fn.win)
        moved = {k: n - c0.get(k, 0) for k, n in r.counters().items() if k.startswith("content.finisher")
                 and n != c0.get(k, 0)}
        check(not moved and not fn.differing(), "no [finisher]: no content.finisher counter moved (%s), the rows are "
              "the disc's" % moved)
    except Exception as e:
        check(False, "exception: %r" % (e,))
    try:
        return r.finish("lend (no [finisher])" + (" --cold" if a.cold else ""))
    finally:
        cleanup()


def lend(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    s = pick(a, disc)
    print("PICK 1.5 id %d (%s): EFEDAT file %d, two_hit %d, stand_in %d, effect_type %d, lists %s"
          % (s["id"], s["key"], 178 + s["slot"], s["two_hit"], s["stand_in"], s["effect_type"], s["lists"]), flush=True)
    tmp = tempfile.mkdtemp(prefix="verify_finishers_")
    try:
        pack, out = build_pack(a, s, tmp)
        line = [x for x in out.stderr.splitlines() if x.startswith("finisher: ")]
        ok = out.returncode == 0 and len(line) == 1 and "stand_in %d (effect_type's)" % s["stand_in"] in line[0]
        print(("PASS " if ok else "FAIL ") + "content_check loads the scratch pack, its finisher resolved: %s %s"
              % (line, out.stdout.strip()), flush=True)
        if not ok:
            return 1
        plain, _ = build_pack(a, s, tmp, table=False)
        return lend_run(a, s, disc, pack) | plain_run(a, s, disc, plain)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("lend",))
    ap.add_argument("--port", type=int, default=14000)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--dw15", default=dw15_scratch.DW15_BIN)
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster on in every launch (verify_content.Run)")
    ap.add_argument("--cold", action="store_true", help="native overlay code off for the whole mode")
    a = ap.parse_args()
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"lend": lend}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
        for d in ("generated", "packs"):
            shutil.rmtree(os.path.join(a.build, "mods", d), ignore_errors=True)
        print("state.toml md5 after restore: %s" % md5(state), flush=True)
        shutil.rmtree(os.path.join(HERE, "__pycache__"), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
