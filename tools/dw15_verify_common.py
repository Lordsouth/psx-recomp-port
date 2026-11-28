"""Shared pieces of the Digimon World 1.5 verify modes (tools/verify_dw15.py and the modules it dispatches to, and
tools/verify_finishers.py): the launch helpers, the partner's draw state, the 1.5 species table read from the
developer's own 1.5 image (never from the converter), and the toggle-on run."""
import os
import struct
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dw15_scratch                                                                          # noqa: E402
from dwdbg import Dead                                                                       # noqa: E402,F401
from verify_content import (ARENA, DD_STRIDE, EVO_TARGET, FIRST_SLOT, L, PARTNER_MODEL, PKG, ROOT,  # noqa: E402,F401
                            Run, component)

NPC_HP = 0x4C                          # an enemy's HP (i16) in its NPC struct: field_drive.NPC_BASE + NPC_SIZE x slot + 0x4C
POSITION_DATA, POS_STRIDE, POS_TMD, POS_LOCATION = 0x801866CC, 136, 8, 120   # PARTNER_POSITION_DATA: PositionData[]
MAX_BONES = 34                         # the skeleton field's cap: PARTNER_POSITION_DATA's entries
TMD_OBJECT = 28                        # sizeof(TMD_STRUCT): GsLinkObject4 links object n at the table + 28 n
TOGGLE_ON = PKG("dw.dw15digimon", "dw15-digimon")
BOOT = 900                             # the first toggle-on launch applies 1.5's BPS and caches it
N_DW15 = 42
DW = "dw15:digimon/"
CONVERTED = [114] + list(range(180, 217)) + [220, 221, 222, 240]   # dw15_convert.cpp species()
DW15_MOVE_DATA, STOCK_MOVE_DATA = 0x8012ABEC, 0x8012623C            # [move], 16 B rows
STOCK_DISC_END = 162318                # a 1.5 file below this LBA is the stock disc's (its stock model)
FINISHER = range(0x3A, 0x71)
EVO_HOUR = {3: 72, 4: 144}                 # the Rookie and Champion choosers' decision hours (evoTimer)


def i32(g, at):
    return struct.unpack("<i", g.d.read(at, 4))[0]



def clear_links(g):
    """NULL every PARTNER_POSITION_DATA object, as initializeDigimonObject stores for object -1: a 0-bone species links
    nothing, so a stale pointer from the last partner would otherwise read as drawn."""
    for i in range(MAX_BONES):
        g.d.write_bytes(bytes(4), POSITION_DATA + i * POS_STRIDE + POS_TMD)


def partner_state(g, v):
    """What initializeDigimonObject reads for value v as the partner, and what it wrote: {name: value}."""
    i = v - FIRST_SLOT
    row_at = ARENA + L["CONTENT_OFF_SLOT_BONES"] + i * L["CONTENT_STRIDE_SLOT_BONES"] if v >= FIRST_SLOT else None
    skel = struct.unpack("<I", g.d.read(ARENA + L["CONTENT_OFF_SKELETONS"] + v * 4, 4))[0]
    bones = i32(g, ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + v * DD_STRIDE + 20)
    pm = component(g, PARTNER_MODEL)
    tmd = struct.unpack("<3I", g.d.read(pm["model"], 12)) if 0x80000000 <= pm["model"] < 0x80200000 else None
    pos = g.d.read(POSITION_DATA, MAX_BONES * POS_STRIDE)          # one request: smoke42 makes 42 of these
    links = [struct.unpack_from("<I", pos, k * POS_STRIDE + POS_TMD)[0] for k in range(MAX_BONES)]
    return {"value": v, "skeleton_ptr": skel, "bone_row_at": row_at,
            "bone_row": g.d.read(skel, 2 * min(bones, 64)).hex() if bones > 0 else "", "bone_count": bones,
            "original_type": struct.unpack("<h", g.d.read(ARENA + L["CONTENT_OFF_ORIGINAL_TYPES"] + v * 2, 2))[0],
            "partner_model": pm, "tmd_header": tmd, "links": links}


def expected_links(st, pairs):
    """The links initializeDigimonObject makes for these pairs: the TMD's object table + 28 x object, NULL for -1."""
    table = st["partner_model"]["model"] + 12
    return [0 if o == -1 else table + TMD_OBJECT * o for o, _p in pairs]



def gen_dir(build):
    return os.path.join(build, "mods", "generated", "dw15")


def next_port(a):
    """Each launch gets the next port up from --port."""
    a.port = getattr(a, "next_port", a.port)
    a.next_port = a.port + 1
    print("PORT %d" % a.port, flush=True)


def launch(a, name, state, **kw):
    next_port(a)
    return Run(a, name, state, boot_timeout=BOOT, **kw)


def dw15_listed(rep):
    """The report's dw15 pack from the generated folder: the number of Digimon it lists, or None."""
    lines = rep.splitlines()
    if "pack dw15 1.0.0 (generated/dw15)" not in lines:
        return None
    n = 0
    for ln in lines[lines.index("pack dw15 1.0.0 (generated/dw15)") + 1:]:
        if not ln.startswith("  "):
            break
        n += ln.startswith("  dw15:digimon/")
    return n


def wait_evo_target(g, steps=300):
    """Advances the game 10 frames at a time until the evolution chooser has decided: EVOLUTION_TARGET, or -1."""
    chosen = -1
    for _ in range(steps):
        g.advance(10)
        chosen = struct.unpack("<h", g.d.read(EVO_TARGET, 2))[0]
        if chosen != -1:
            break
    return chosen


def dw15_species(path, disc):
    """The 42 converted species read here from the 1.5 image, independently of the converter: {key: facts}. The key
    is the converter's (the name lower-cased, non-alphanumerics removed, a clash gives the higher id "_<id>"). facts:
    id, level, own (a model file, not a stock model), pairs (its skeleton: 1.5's own, or the stock lender's), mmd (the
    stock model's file name, or None), ot (1.5's ORIGINAL_TYPES row: effect_type's stock Digimon), finisher and its
    rule (kept: 1.5's row is stock's; interim: effect_type's stock Digimon's own finisher; none) - the byte its move
    list holds at rest, a remapped species' [finisher] stand_in since converter_version 2 - and dd: the DIGIMON_DATA
    row the bind must write (bytes 0-50), special packed (ruling T5-b), the bone count the skeleton's."""
    from check_dw15_compat import RELOCATED, Disc as Image, Exe
    img = Image(path)
    exe = Exe(img.file("/SLUS_010.32"), RELOCATED)
    word = lambda at: struct.unpack("<I", exe.at(at, 4))[0]
    files = dw15_scratch.file_table(exe)
    stock_mmd = {}                                                 # lower-case MMD name -> lowest stock id
    for s in range(FIRST_SLOT):
        p = struct.unpack("<I", disc.ex(L["CONTENT_SRC_MMD_NAMES"] + 4 * s, 4))[0]
        if 0x80090000 <= p < 0x80200000:
            stock_mmd.setdefault(disc.ex(p, 16).split(b"\0")[0].decode("ascii", "replace").lower(), s)

    def stock_finisher(s):
        b = disc.ex(L["CONTENT_SRC_DIGIMON_DATA"] + s * DD_STRIDE + 35, 16)
        end = b.index(0xFF) if 0xFF in b else 16
        return b[end - 1] if end and b[end - 1] in FINISHER else -1

    out = {}
    for t in CONVERTED:
        row = exe.at(dw15_scratch.DIGIMON_DATA + t * DD_STRIDE, DD_STRIDE)
        name = row[:20].split(b"\0")[0]
        key = "".join(c for c in name.decode("ascii").lower() if c.isalnum())
        if key in out:
            key += "_%d" % t
        moves = list(row[35:51])
        moves = moves[:moves.index(0xFF)] if 0xFF in moves else moves
        fin = moves.pop() if moves and moves[-1] in FINISHER else -1
        rule = "none" if fin < 0 else "kept"
        if fin >= 0 and exe.at(DW15_MOVE_DATA + 16 * fin, 16) != disc.ex(STOCK_MOVE_DATA + 16 * fin, 16):
            ot0 = struct.unpack("<h", exe.at(dw15_scratch.ORIGINAL_TYPES + 2 * t, 2))[0]
            fin, rule = stock_finisher(ot0), "interim"
        mmd = exe.at(word(dw15_scratch.MMD_NAMES + 4 * t), 16).split(b"\0")[0].decode("ascii").upper()
        own = files[mmd + ".MMD"][0] >= STOCK_DISC_END
        if own:
            bones = struct.unpack_from("<i", row, 20)[0]
            sk = exe.at(word(dw15_scratch.SKELETONS + 4 * t), 2 * bones)
        else:
            lender = stock_mmd[mmd.lower()]
            bones = struct.unpack("<i", disc.ex(L["CONTENT_SRC_DIGIMON_DATA"] + lender * DD_STRIDE + 20, 4))[0]
            sk = disc.ex(struct.unpack("<I", disc.ex(L["CONTENT_SRC_SKELETONS"] + 4 * lender, 4))[0], 2 * bones)
        special = [s for s in row[30:33] if s != 0xFF]
        dd = (name.ljust(20, b"\0") + struct.pack("<i", bones) + row[24:30] + bytes(special + [0xFF] * (3 - len(special)))
              + row[33:35] + bytes(moves + ([fin] if fin >= 0 else [])).ljust(16, b"\xff"))
        out[key] = dict(id=t, level=row[29], own=own, mmd=None if own else mmd,
                        pairs=[list(struct.unpack_from("<bb", sk, 2 * i)) for i in range(bones)],
                        ot=struct.unpack("<h", exe.at(dw15_scratch.ORIGINAL_TYPES + 2 * t, 2))[0],
                        finisher=fin, rule=rule, dd=dd)
    return out


def dw15_mmd(a, disc, key, s):
    """The model the partner buffer must hold: the pack's own model.mmd (Ruling P7), or the stock model's file."""
    if s["own"]:
        return open(os.path.join(gen_dir(a.build), "digimon", key, "model.mmd"), "rb").read()
    return disc.read(s["mmd"] + ".MMD")


def dw15_tomls(a):
    return {k: tomllib.load(open(os.path.join(gen_dir(a.build), "digimon", k, "digimon.toml"), "rb"))
            for k in sorted(os.listdir(os.path.join(gen_dir(a.build), "digimon")))}


def toggle_run(a, name, state=""):
    """A launch with the toggle on (mods/generated is removed by main() after the mode)."""
    r = launch(a, name, TOGGLE_ON + state)
    r.cleanup = lambda: None
    return r


def toggle_ready(r):
    """The arena is filled and the report lists the generated pack with 42 Digimon, nothing refused."""
    if not r.check(r.wait_filled(), "dw.content filled the arena"):
        return False
    rep = r.report()
    n = dw15_listed(rep)
    return r.check(n == N_DW15 and "refused pack" not in rep and "problem:" not in rep,
                   "the report lists dw15 from generated/dw15 with %d Digimon (%s), nothing refused, no problem"
                   % (N_DW15, n))
