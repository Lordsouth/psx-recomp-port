#!/usr/bin/env python3
"""Every guarded function override in the given sources against the stock disc: for each hook, the main executable
and every overlay whose load range covers its address, and whether the first words there are the guard's. A guard
word set must hold in exactly one file at its address (its own), or a hook could fire in the wrong code. Exit 1 when
any hook's guard is in no file or in more than one.

    py -3.12 tools/scan_hook_guards.py content/content_finisher.cpp dw_moves.cpp
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dw_tables import DEFAULT_BIN, Disc  # noqa: E402
from mips_reloc import OVL_BASES  # noqa: E402

MAIN_LO = 0x80090800   # SLUS_010.32's code (Disc.ex: file offset = address - 0x80090000)

REG = re.compile(r'psx_mod_register_function_override\(\s*"([^"]+)",\s*(\w+),\s*\w+,\s*(\w+),\s*(\d+),')


def hooks(path):
    """[(id, address, guard words)] of the file's guarded registrations (address by #define or literal)."""
    src = open(path, encoding="utf-8").read()
    defs = {m.group(1): int(m.group(2), 16) for m in re.finditer(r"#define\s+(\w+)\s+0x([0-9A-Fa-f]+)u?", src)}
    arrays = {m.group(1): [int(w, 16) for w in re.findall(r"0x([0-9A-Fa-f]+)u?", m.group(2))]
              for m in re.finditer(r"static const uint32_t (\w+)\[\]\s*=\s*\{([^}]*)\}", src)}
    out = []
    for m in REG.finditer(src):
        name, addr, guard, n = m.group(1), m.group(2), m.group(3), int(m.group(4))
        a = defs[addr] if addr in defs else int(addr, 0)
        out.append((name, a, arrays[guard][:n]))
    return out


def files_at(disc, addr, n):
    """[(file, words)] of each file whose image covers addr .. addr + 4n."""
    out = []
    if addr >= MAIN_LO:
        out.append(("SLUS_010.32", struct.unpack("<%dI" % n, disc.ex(addr, 4 * n))))
    for name, base in sorted(OVL_BASES.items()):
        b = disc.read(name)
        if base <= addr and addr + 4 * n <= base + len(b):
            out.append((name, struct.unpack_from("<%dI" % n, b, addr - base)))
    return out


def main(argv):
    disc = Disc(DEFAULT_BIN)
    bad = 0
    for path in argv:
        for name, addr, guard in hooks(path):
            got = files_at(disc, addr, len(guard))
            match = [f for f, w in got if list(w) == guard]
            print("%s 0x%08X guard %s (%s)" % (name, addr, " ".join("%08X" % w for w in guard), os.path.basename(path)))
            for f, w in got:
                print("    %-12s %s  %s" % (f, " ".join("%08X" % x for x in w), "MATCH" if list(w) == guard else "-"))
            others = [f for f, _w in got if f != "SLUS_010.32"]
            if addr >= MAIN_LO and not others:
                print("    no overlay covers this address")
            ok = len(match) == 1
            bad += not ok
            print("    %s: the guard holds in %d file(s) %s" % ("OK" if ok else "FAIL", len(match), match))
    print("RESULT %s" % ("PASS" if not bad else "FAIL (%d hooks)" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
