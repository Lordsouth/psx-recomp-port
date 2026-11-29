"""The shared parts of verify_finishers.py's modes: the test species picked from the 1.5 image, the scratch pack built
at run time, a launch with it installed, the partner made of it, and Fin, one launch's checks of the lend, the effect,
the hooks and the fight (content/content_finisher.h). Nothing 1.5-derived is written to the repo: the pack goes to a
per-run temp folder."""
import json
import os
import re
import shutil
import struct
import subprocess
import time

import dw15_scratch
from dw15_verify_common import DW15_MOVE_DATA, FINISHER, ROOT, dw15_species, next_port
from field_drive import (BATTLE, CURRENT_COMMAND, ENEMY_COUNT, HOVERED_COMMAND, IS_SCRIPT_PAUSED, NPC_BASE, NPC_SIZE,
                         PARTNER_ANIM, PARTNER_LIVES, PARTNER_MAX_HP, PARTNER_STATS)
from verify_content import ARENA, DD_STRIDE, ENTITY_TABLE, L, Run, bind, equip_moves, install_packs, setup
from verify_roster_training import fresh

MOVE_DATA, MOVE_NAMES = 0x8012623C, 0x80126054
LEND = ARENA + L["CONTENT_OFF_FINISHER_LEND"]   # 4 records {id, type, multiplier, flags}, then 4 names of 20 B
UNKNOWN_MODEL, MODEL_SIZE = 0x80137218, 0x1C    # the EFE ModelComponents[16]: useCount +0, mmdPtr +0xC
EFE_LOADED = 0x80139A0C                         # EFE_LOADED_MOVE_DATA int16[17] (BTL, STD and VS alike)
LOAD_EFE_STATE = 0x80134E85                     # BTL_loadMoveEFE's isLoaded (int8): 0 done, -3 an id mismatch (BTL
                                                # only: STD and VS keep theirs on the stack)
COMBAT_DATA_PTR, ENTITY_IDS = 0x80134D4C, 0x66C  # CombatData*: player.entityIds[4]
FINISHER_GOAL = 0x18                            # fighter[0].finisherGoal, then finisherProgress (include/dw/combat.h)
ENTITY_MOVES = 0x44                             # DigimonEntity: stats (+0x38) .base.moves[4] (+12): animations
REMAP = 0x801F07E0                              # 1.5: u16 per type 180..: move b9-15, two-hit b8, EFEDAT slot b0-7
EFE = 0x5000                                    # one EFEDAT entry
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


def remapped(a, disc):
    """Every converted species with a non-zero effect-remap entry whose move is its finisher (those the converter gives
    a [finisher] table), read here from the 1.5 image, by 1.5 id: [{key, id, level, fin, slot, two_hit, row, name,
    effect, stand_in, effect_type, lists}]. name is the model's last 16 bytes as 1.5 holds them (ASCII)."""
    from check_dw15_compat import RELOCATED, Disc as Image, Exe
    img = Image(a.dw15)
    exe = Exe(img.file("/SLUS_010.32"), RELOCATED)
    files = dw15_scratch.file_table(exe)
    sp = {s["id"]: dict(s, key=k) for k, s in dw15_species(a.dw15, disc).items()}
    efedat = files["EFEDAT.EFE"][0]
    out = []
    for t in sorted(sp):
        r = struct.unpack("<H", exe.at(REMAP + 2 * (t - 180), 2))[0] if t >= 180 else 0
        row = exe.at(dw15_scratch.DIGIMON_DATA + t * DD_STRIDE, DD_STRIDE)
        moves = [m for m in row[35:51] if m != 0xFF]
        fin = moves[-1] if moves and moves[-1] in FINISHER else -1
        if not r or fin < 0 or r >> 9 != fin:
            continue
        numbers = exe.at(DW15_MOVE_DATA + 16 * fin, 16)
        slot = r & 0xFF
        effect = img.user((efedat + (178 + slot) * 10) * 2048, EFE)
        lists, ot = efe_lists(effect), sp[t]["ot"]
        word = struct.unpack("<I", exe.at(dw15_scratch.MMD_NAMES + 4 * t, 4))[0]
        mmd = exe.at(word, 16).split(b"\0")[0].decode("ascii").upper() + ".MMD"
        lba, size = files[mmd]
        name = img.user(lba * 2048 + size - 16, 16).split(b"\0")[0]
        out.append(dict(key=sp[t]["key"], id=t, level=row[29], fin=fin, slot=slot, two_hit=(r >> 8) & 1, row=numbers,
                        name=name, effect=effect, stand_in=sp[t]["finisher"], effect_type=ot, lists=lists))
    return out


def candidates(a, disc):
    """remapped's species whose finisher is a 1.5-only row and whose effect's compatibility lists hold its effect_type
    ([21, 143] lists are in every file, dead: preflight Q3). Picked by rule, never by name."""
    return [s for s in remapped(a, disc) if s["row"] != disc.ex(MOVE_DATA + 16 * s["fin"], 16)
            and any(s["effect_type"] in x for x in s["lists"])]


def game_text(b):
    """ASCII as the game's text (content_text.cpp): ' and " are the Shift-JIS pairs 81 75 and 81 76."""
    return b.replace(b"'", b"\x81\x75").replace(b'"', b"\x81\x76")


def pick(a, disc):
    """lend's species: the lowest 1.5 id at level 3 whose finisher is the 1.5-only row 108."""
    for s in candidates(a, disc):
        if s["level"] == 3 and s["fin"] == 108:
            return s
    raise SystemExit("no level-3 converted species with the 1.5-only finisher row 108 and matching lists")


def build_pack(a, specs, tmp, table=True):
    """The scratch pack: the converted folders of specs, their evolution edges dropped (they name the converted pack's
    keys), the converter's own [finisher] table (converter_version 2) taken back to its `finisher = <stand_in>` line,
    and with table that line replaced by a [finisher] table read here from the image. -> (pack folder, content_check's
    result: the pack alone)."""
    conv = os.path.join(tmp, "conv")
    if not os.path.isdir(conv):
        out = subprocess.run([os.path.join(a.build, "content_check.exe"), "convert-dw15", conv, "--disc",
                              os.path.join(ROOT, "disc", "Digimon World (USA).bin"), "--dw15", a.dw15],
                             capture_output=True, text=True)
        if out.returncode:
            raise SystemExit("convert-dw15 failed: %s %s" % (out.stdout, out.stderr))
    pack = os.path.join(tmp, "table" if table else "plain", PACK)   # its own parent: content_check sees it alone
    shutil.rmtree(pack, ignore_errors=True)
    os.makedirs(pack)
    with open(os.path.join(pack, "pack.toml"), "w", newline="\n") as fh:
        fh.write('format = 1\nid = "%s"\nversion = "1.0.0"\ncontent_system = "1.0"\n' % PACK)
    for s in specs:
        d = os.path.join(pack, "digimon", s["key"])
        shutil.copytree(os.path.join(conv, "digimon", s["key"]), d)
        text = open(os.path.join(d, "digimon.toml"), encoding="utf-8").read()
        text = re.sub(r"(?m)^(from|into) = .*\n", "", text)
        if "[finisher]" in text:              # converter_version 2's own table: back to version 1's stand_in line
            text = re.sub(r"(?ms)^\[finisher(?:\.numbers)?\]\n.*?(?=^\[|\Z)", "", text)
            text = re.sub(r"(?m)^(moves = .*)$", r"\1\nfinisher = %d" % s["stand_in"], text, count=1)
            os.remove(os.path.join(d, "finisher.efe"))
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


def resolved(out, specs):
    """content_check loaded the scratch pack and resolved each spec's finisher with its effect_type's stand_in."""
    lines = [x for x in out.stderr.splitlines() if x.startswith("finisher: ")]
    ok = out.returncode == 0 and len(lines) == len(specs) and all(
        any("%s:digimon/%s: stand_in %d (effect_type's)" % (PACK, s["key"], s["stand_in"]) in x for x in lines)
        for s in specs)
    print(("PASS " if ok else "FAIL ") + "content_check loads the scratch pack, its finishers resolved: %s %s"
          % (lines, out.stdout.strip()), flush=True)
    return ok


class Fin:
    """One launch's checks. s: the species spec of the partner (value v); others: {value: spec} of other pack
    fighters. fighting: the predicate of a running fight (BTL: GAME_STATE 1-3; a tournament match is 4)."""

    def __init__(self, r, a, s, disc, value, hooks=("efe_init", "combat_end", "efe_loaded"), fighting=None):
        self.r, self.g, self.f, self.check, self.a, self.s, self.disc, self.v = r, r.g, r.f, r.check, a, s, disc, value
        self.pristine = disc.ex(MOVE_DATA, 122 * 16), disc.ex(MOVE_NAMES, 122 * 4)
        self.efedat = disc.read("EFEDAT.EFE")
        self.hooks = hooks
        self.fighting = fighting or (lambda: self.f.gstate() in BATTLE)
        self.specs = {value: s}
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

    def fin_byte(self, v=None):
        m = self.dd_moves(self.v if v is None else v)
        n = m.index(0xFF) if 0xFF in m else 16
        return m[n - 1] if n else None

    def fighters(self):
        """[(entity address, type)] in fighter order: ENTITY_TABLE[entityIds[i]], i = 0..ENEMY_COUNT."""
        n = struct.unpack("<h", self.g.d.read(ENEMY_COUNT, 2))[0]
        cd = u32(self.g.d.read(COMBAT_DATA_PTR, 4))
        out = []
        for i in self.g.d.read(cd + ENTITY_IDS, 4)[:n + 1]:
            p = u32(self.g.d.read(ENTITY_TABLE + 4 * i, 4))
            out.append((p, struct.unpack("<i", self.g.d.read(p, 4))[0]))
        return out

    def foes(self):
        """The partner's foes as entity addresses (fighters 1..ENEMY_COUNT)."""
        return [p for p, _t in self.fighters()[1:]]

    def record(self):
        b = self.g.d.read(LEND, 16)
        return [tuple(b[4 * i:4 * i + 4]) for i in range(4) if b[4 * i]]

    def at_rest(self, label):
        bad = self.differing()
        self.check(not bad, "%s: rows 0x3A-0x70 of MOVE_DATA and MOVE_NAMES are the disc executable's (differing %s)"
                   % (label, [hex(m) for m in bad]))
        for v, s in sorted(self.specs.items()):
            self.check(self.fin_byte(v) == s["stand_in"], "%s: type %d's finisher byte is its stand_in %d (%s)"
                       % (label, v, s["stand_in"], self.fin_byte(v)))
        self.check(not self.record(), "%s: the lend record is clear (%s)" % (label, self.record()))

    def lent(self, label, scribbled=(), v=None):
        """Type v's lend (default the partner's) in a running fight: -> L or None."""
        v = self.v if v is None else v
        s = self.specs[v]
        rec = self.record()
        types = self.fighters()
        lists = {t: self.dd_moves(t) for _p, t in types}
        mine = [x for x in rec if x[1] == v]
        if not self.check(len(mine) == 1, "%s: the record lends type %d one id (%s; fighters %s)"
                          % (label, v, rec, [t for _p, t in types])):
            return None
        Lid = mine[0][0]

        def at_rest(t):          # a fighter's list as the lend saw it: a pack fighter's lent byte is its stand_in
            ms = [m for m in lists[t] if m != 0xFF]
            return ms[:-1] + [self.specs[t]["stand_in"]] if t in self.specs else ms
        held = sorted({m for t in lists for m in at_rest(t)})
        self.check(0x3A <= Lid <= 0x6F and Lid not in held and Lid != s["stand_in"],
                   "%s: type %d's L = %d is in 0x3A-0x6F and in no fighter's move list (held %s)"
                   % (label, v, Lid, held))
        self.check(mine[0][2:] == (s["row"][15], 1 if s["two_hit"] else 0),
                   "%s: the record's multiplier and flags (%s)" % (label, mine[0]))
        data, names = self.rows()
        self.check(data[16 * Lid:16 * Lid + 16] == s["row"], "%s: row %d is type %d's declared numbers (%s, want %s)"
                   % (label, Lid, v, data[16 * Lid:16 * Lid + 16].hex(), s["row"].hex()))
        p = u32(names, 4 * Lid)
        got = self.g.d.read(p, 17).split(b"\0")[0] if 0x80000000 <= p < 0xA0000000 else b"?"
        self.check(got == s["name"], "%s: MOVE_NAMES[%d] (0x%08X) reads type %d's declared name (%r)"
                   % (label, Lid, p, v, got))
        self.check(self.fin_byte(v) == Lid, "%s: type %d's finisher byte is L (%s)" % (label, v, self.fin_byte(v)))
        lent_ids = tuple(x[0] for x in rec)
        bad = self.differing(skip=lent_ids + tuple(scribbled))
        self.check(not bad, "%s: every other row 0x3A-0x70 and its name is the disc's, the stock fighters' finishers "
                   "among them (differing %s)" % (label, [hex(m) for m in bad]))
        return Lid

    def slots(self):
        """{effect id: buffer} of the EFE model slots."""
        g = self.g
        return {u32(g.d.read(UNKNOWN_MODEL + MODEL_SIZE * i, 4)): u32(g.d.read(UNKNOWN_MODEL + MODEL_SIZE * i + 12, 4))
                for i in range(16)}

    def effects(self, label, Lid, v=None, state=True):
        """The fight's effect list after the load, and type v's lent effect slot. state: BTL's LOAD_EFE_STATE is
        read (STD and VS keep theirs on the stack). -> True when the slot holds the pack's effect."""
        g = self.g
        s = self.specs[self.v if v is None else v]
        st = struct.unpack("<b", g.d.read(LOAD_EFE_STATE, 1))[0] if state else 0
        loaded = set(struct.unpack("<16h", g.d.read(EFE_LOADED, 32)))
        want = set()
        for p, t in self.fighters():
            for anim in g.d.read(p + ENTITY_MOVES, 4):
                if anim != 0xFF and 0 <= anim - 0x2E < 16:
                    m = self.dd_moves(t)[anim - 0x2E]
                    if m != 0xFF:
                        want.add(m + 0x100)
        self.check(st == 0 and want <= loaded and 0x100 + Lid in loaded,
                   "%s: every effect of the fight's list is loaded (state %s, not -3; wanted %s, loaded %s)"
                   % (label, st if state else "not read", sorted(hex(x) for x in want),
                      sorted(hex(x) for x in loaded if x >= 0)))
        comps = self.slots()
        buf = comps.get(0x100 + Lid)
        if not self.check(buf is not None, "%s: an EFE model slot holds 0x%X" % (label, 0x100 + Lid)):
            return False
        mem = g.d.read(buf, EFE)
        pack, stock = s["effect"].ljust(EFE, b"\0"), self.efedat[Lid * EFE:(Lid + 1) * EFE]
        hdr_ok = mem[:0x30] == pack[:0x30] and u32(mem, 0x30) == 0x100 + Lid
        self.check(hdr_ok and stock[:0x30] != pack[:0x30],
                   "%s: slot 0x%X holds the pack's header, +0x30 = 0x%X (%s; the stock slot's header differs: %s)"
                   % (label, 0x100 + Lid, u32(mem, 0x30), hdr_ok, stock[:0x30] != pack[:0x30]))
        end = min(EFE, 0x34 + struct.unpack_from("<i", pack, 0x18)[0])     # the heap moves on by tmdEnd + 0x34
        eq_pack = sum(1 for i in range(0x34, end) if mem[i] == pack[i])
        eq_stock = sum(1 for i in range(0x34, end) if mem[i] == stock[i])
        self.check(eq_pack > eq_stock, "%s: the slot's bytes 0x34-0x%X are nearer the pack's (%d equal) than the stock "
                   "file's (%d equal); the setup rewrites parts in place" % (label, end, eq_pack, eq_stock))
        return hdr_ok

    def stock_finishers(self, label, require=False):
        """Each stock fighter whose move list ends in a finisher (an id 0x3A-0x70): its row and name are the disc's
        and, when its effect is loaded, its slot holds the stock file's header. require: at least one such loaded
        effect must be seen, else FAIL; otherwise a visible SKIP when none is exercised. -> how many were checked."""
        comps, seen = self.slots(), 0
        (data, names), (pd, pn) = self.rows(), self.pristine
        for p, t in self.fighters():
            if t in self.specs:
                continue
            ms = [m for m in self.dd_moves(t) if m != 0xFF]
            fe = ms[-1] if ms and ms[-1] in FINISHER else None
            if fe is None or 0x100 + fe not in comps:
                continue
            seen += 1
            sh = self.efedat[fe * EFE:fe * EFE + 0x34]
            self.check(self.g.d.read(comps[0x100 + fe], 0x34) == sh and
                       data[16 * fe:16 * fe + 16] == pd[16 * fe:16 * fe + 16] and
                       names[4 * fe:4 * fe + 4] == pn[4 * fe:4 * fe + 4],
                       "%s: stock fighter %d keeps its own finisher %d: effect 0x%X has the stock header, its row and "
                       "name are the disc's" % (label, t, fe, 0x100 + fe))
        if not seen:
            if require:
                self.check(False, "%s: a stock fighter's own finisher effect was loaded in this fight" % label)
            else:
                print("SKIP %s: no stock fighter's finisher effect is in this fight (fighters %s)"
                      % (label, [t for _p, t in self.fighters()]), flush=True)
        return seen

    def hook_phase(self, label, c0, init=True, cold_interp=None, backend=True):
        """Each hook's calls since c0 by backend; init False: a fight loaded from a savestate (no init, no load).
        cold_interp: the hooks a cold run must see interpreted (default: init and teardown, an overlay's callers).
        backend False: only that each fired (any backend), recorded."""
        c1 = self.counters("content.finisher.hook.")
        d = {k[len("content.finisher.hook."):]: c1[k] - c0.get(k, 0) for k in c1 if c1[k] != c0.get(k, 0)}
        self.phases.append((label, d))
        print("MEASURE hooks %s: %s" % (label, json.dumps(d, sort_keys=True)), flush=True)
        fired = {h: sum(n for k, n in d.items() if k.startswith(h + ".")) for h in
                 (self.hooks if init else self.hooks[1:2])}
        interp = {h: d.get(h + ".interp", 0) for h in self.hooks}
        self.check(all(fired.values()), "%s: every hook fired (%s)" % (label, fired))
        if not backend:
            return
        if self.a.cold:
            need = cold_interp if cold_interp is not None else (self.hooks[:2] if init else self.hooks[1:2])
            self.check(all(interp[h] for h in need), "%s: cold, the overlay's hooks were interpreted (%s)"
                       % (label, interp))
        else:
            self.check(not any(interp.values()), "%s: warm, no hook call was interpreted (%s)" % (label, interp))

    def finisher_hit(self, fin_anim, timeout=180, fill=False):
        """Only the finisher equipped (no regular move can take its damage), the foes' HP held up: square whenever
        the meter is full, until a foe's HP falls after the finisher's animation started. fill: the meter is written
        full (fighter[0].finisherProgress = finisherGoal: a tournament round or a versus match runs on a timer).
        -> (casts, damage events)."""
        g = self.g
        h16 = lambda at: struct.unpack("<h", g.d.read(at, 2))[0]
        equip_moves(g, [0xFF] * 3, fin_anim)
        cd = u32(g.d.read(COMBAT_DATA_PTR, 4))
        held, casts, hits, last, t0 = {}, 0, 0, None, time.time()
        while time.time() - t0 < timeout and self.fighting() and not hits:
            if fill and not casts:
                g.d.write_bytes(g.d.read(cd + FINISHER_GOAL, 2), cd + FINISHER_GOAL + 2)
            anim = g.d.read(PARTNER_ANIM, 1)[0]
            casts += anim == fin_anim and last != fin_anim
            last = anim
            g.d.write_bytes(struct.pack("<h", 9999), PARTNER_MAX_HP + 4)
            for p in self.foes():
                at = p + 0x4C
                hp = h16(at)
                if casts and p in held and hp < held[p]:
                    hits += 1
                if p not in held or hp < 5000:
                    g.d.write_bytes(struct.pack("<h", 9000), at)
                    hp = 9000
                held[p] = hp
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
        for s in self.f.enemies():               # down to 1, never back up from 0: that undoes a kill
            at = NPC_BASE + NPC_SIZE * s + 0x4C
            if struct.unpack("<h", self.g.d.read(at, 2))[0] > 1:
                self.g.d.write_bytes(struct.pack("<h", 1), at)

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


def launch(a, name, pack, state="", cards=None, folder=PACK):
    """A Run on the next port with pack installed as <build>/mods/packs/<folder> (pack None: already there);
    r.cleanup removes it."""
    next_port(a)
    cleanup = install_packs(a, {folder: pack}) if pack else (lambda: None)
    try:
        r = Run(a, name, state, cards=cards)
    except BaseException:
        cleanup()
        raise
    r.cleanup = cleanup
    return r


def finish(r, label):
    try:
        return r.finish(label)
    finally:
        r.cleanup()


def species_key(s):
    return "%s:digimon/%s" % (PACK, s["key"])


def partner_of(r, s, disc, **kw):
    """In the world, s bound and made the partner by a real evolution, its regular moves and finisher equipped, then
    native overlay code rebuilt: -> (Fin, value, its first three regular animations, its finisher's) or None."""
    g, check = r.g, r.check
    g.d.cmd("overlay_native_off" if r.a.cold else "overlay_native_on")
    if not check(r.wait_filled(), "dw.content filled the arena"):
        return None
    rep = r.report()
    check(species_key(s) in rep and "problem:" not in rep and "refused" not in rep,
          "the report lists %s with no problem" % species_key(s))
    r.f.enter()
    fresh(g)
    v = bind(r, [species_key(s)])[species_key(s)]
    if not check(isinstance(v, int), "%s is bound (%s)" % (species_key(s), v)):
        return None
    setup(g, v)
    g.set("evo_timer", 0)
    fn = Fin(r, r.a, s, disc, v, **kw)
    moves = fn.dd_moves(v)
    regular = [0x2E + i for i, m in enumerate(moves) if m != 0xFF and m not in FINISHER][:3]
    fin_anim = 0x2E + moves.index(s["stand_in"])
    g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
    equip_moves(g, regular, fin_anim)
    if not r.a.cold:
        g.d.cmd("autocompile_run")
        g.advance(120)
    return fn, v, regular, fin_anim
