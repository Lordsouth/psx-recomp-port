#!/usr/bin/env python3
"""MIPS relocation helpers shared by the generators that move a table: find every lui/lo16 pair that materialises an
address (scan_image), rewrite one to a new address (retarget_hilo, decoded back by check_pair), and emit guarded
patches (word_patch, bytes_patch, disc_bytes_patch). Moved here from gen_roster_mod.py, which still uses them.

  python tools/mips_reloc.py      # self-check of the %hi/%lo split
"""
import struct

LOADS = {0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26}
STORES = {0x28, 0x29, 0x2A, 0x2B, 0x2E}

# EVERY overlay's load address. Relocating a table means retargeting every reference to it ANYWHERE, and overlays
# reference the EXE's tables too (docs/INTERNALS.md 4.1.1a). These do NOT all share a base: assuming 0x80088800 for all
# of them (true only for TRN/TRN2) yields correct table hits but wrong site addresses.
OVL_BASES = {
    "BTL_REL.BIN": 0x80052AE0, "DGET_REL.BIN": 0x80080800,
    "DOO2_REL.BIN": 0x80070000, "DOOA_REL.BIN": 0x80080000,
    "EAB_REL.BIN": 0x80060000, "ENDI_REL.BIN": 0x80060000,
    "EVL_REL.BIN": 0x80060000, "FISH_REL.BIN": 0x80070000,
    "KAR_REL.BIN": 0x80053800, "MOV_REL.BIN": 0x80010000,
    "MURD_REL.BIN": 0x8007C000, "SHOP_REL.BIN": 0x80080800,
    "STD_REL.BIN": 0x80052AE0, "TRN2_REL.BIN": 0x80088800,
    "TRN_REL.BIN": 0x80088800, "VS_REL.BIN": 0x80052AE0,
}


def sext16(v):
    return v - 0x10000 if v & 0x8000 else v


def dest_reg(word):
    op = word >> 26
    rt = (word >> 16) & 31
    rd = (word >> 11) & 31
    if op == 0:
        funct = word & 0x3F
        if funct in (0x08, 0x0C, 0x0D, 0x18, 0x19, 0x1A, 0x1B, 0x11, 0x13):
            return None
        if funct == 0x09:
            return rd
        return rd if rd else None
    if op == 1:
        return 31 if rt in (0x10, 0x11) else None
    if op == 3:
        return 31
    if op in (0x02, 0x04, 0x05, 0x06, 0x07):
        return None
    if 0x08 <= op <= 0x0F:
        return rt if rt else None
    if op in LOADS:
        return rt if rt else None
    if op == 0x10 or op == 0x12:
        return rt if ((word >> 21) & 31) in (0x00, 0x02) else None
    return None


def scan_image(text, start_va, tables):
    """Generic lui/lo16 materialization census over one code image.

    tables: name -> (base, size). Returns
    [(table, lui_vaddr, lui_word, lo_vaddr, lo_word, target)].
    """
    words = struct.unpack("<%dI" % (len(text) // 4), text)
    live = {}   # reg -> (hi16, lui_vaddr, lui_word)
    out = []
    for i, w in enumerate(words):
        va = start_va + i * 4
        op = w >> 26
        rs = (w >> 21) & 31
        rt = (w >> 16) & 31
        if op == 0x0F:                       # lui
            live[rt] = (w & 0xFFFF, va, w)
            continue
        if (op == 0x09 or op in LOADS or op in STORES) and rs in live:
            hi, lui_va, lui_w = live[rs]
            tgt = ((hi << 16) + sext16(w & 0xFFFF)) & 0xFFFFFFFF
            for name, (base, size) in tables.items():
                if base <= tgt < base + size or tgt == base:
                    out.append((name, lui_va, lui_w, va, w, tgt))
        d = dest_reg(w)
        if d is not None and d in live:
            # addiu rt,rs,imm with rt==rs keeps the pair usable for chained
            # materializations only when rt is a fresh reg; conservative:
            # invalidate on any write, except the lui itself handled above.
            del live[d]
    return out


def check_pair(new_lui, new_lo, want, where):
    """Decode a rewritten lui/lo16 pair the way the CPU does and assert it
    materializes the intended address. The encoding is the one thing here that
    fails silently: a wrong hi-adjust still assembles, still passes every
    expected-byte guard, and simply points the game at the wrong memory."""
    got = ((new_lui & 0xFFFF) << 16) + sext16(new_lo & 0xFFFF)
    assert got & 0xFFFFFFFF == want, (
        "%s: pair decodes to 0x%08X, wanted 0x%08X" % (where, got, want))


def retarget_hilo(lui_word, lo_word, new_target, where="retarget"):
    """-> (new_lui, new_lo) materialising new_target: %hi is rounded up (hi + 1) when %lo is 0x8000 or more, since the
    lo16 is sign-extended. Decoded back by check_pair, so any offset in the 64 KB window works."""
    new_lui = (lui_word & 0xFFFF0000) | (((new_target + 0x8000) >> 16) & 0xFFFF)
    new_lo = (lo_word & 0xFFFF0000) | (new_target & 0xFFFF)
    check_pair(new_lui, new_lo, new_target, where)
    return new_lui, new_lo


def hexs(bs):
    return " ".join("%02x" % x for x in bs)


def word_patch(vaddr, old, new, feature="roster"):
    return [
        "[[patch]]",
        'feature = "%s"' % feature,
        'target = "main_exe"',
        "address = 0x%08X" % vaddr,
        'expected = "%s"' % hexs(struct.pack("<I", old)),
        'replace = "%s"' % hexs(struct.pack("<I", new)),
        "",
    ]


def bytes_patch(vaddr, old, new, feature="roster"):
    assert len(old) == len(new)
    return [
        "[[patch]]",
        'feature = "%s"' % feature,
        'target = "main_exe"',
        "address = 0x%08X" % vaddr,
        'expected = "%s"' % hexs(old),
        'replace = "%s"' % hexs(new),
        "",
    ]


def disc_bytes_patch(offset, old, new, note, feature="roster"):
    assert len(old) == len(new)
    # A patch may not straddle a 2048-byte sector boundary.
    assert offset // 2048 == (offset + len(old) - 1) // 2048, (
        "patch at %d crosses a sector boundary" % offset)
    return [
        "# %s" % note,
        "[[patch]]",
        'feature = "%s"' % feature,
        'target = "disc_user"',
        "offset = %d" % offset,
        'expected = "%s"' % hexs(old),
        'replace = "%s"' % hexs(new),
        "",
    ]


def disc_offset(lba, vaddr, base):
    """Disc user-data offset of an overlay vaddr. `base` is the overlay's own load address (OVL_BASES)."""
    return lba * 2048 + (vaddr - base)


if __name__ == "__main__":
    lui, addiu = 0x3C048013, 0x24840000          # lui a0,0x8013 / addiu a0,a0,0
    for t in (0x9F000000, 0x9F007FFF, 0x9F008000, 0x9F00FFFC, 0x9F027FFC, 0x9F028000):
        nl, nlo = retarget_hilo(lui, addiu, t)
        assert nl >> 16 == lui >> 16 and nlo >> 16 == addiu >> 16
    assert retarget_hilo(lui, addiu, 0x9F008000)[0] & 0xFFFF == 0x9F01
    assert retarget_hilo(lui, addiu, 0x9F007FFF)[0] & 0xFFFF == 0x9F00
    print("mips_reloc: %hi/%lo split OK")
