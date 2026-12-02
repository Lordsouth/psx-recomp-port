"""The Digimon World 1.5 image helpers the tools keep after the 1.5 edition is retired: the developer's own 1.5 disc
and executable (read from ../dw15-release, never committed) as the Disc/Exe views the converter's verifiers and the
content generators compare against. Moved unchanged from check_dw15_compat.py."""
import glob
import hashlib
import mmap
import os
import struct
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))

from extract_disc_file import SECTOR, USER_OFF, USER_SIZE, parse_record, walk  # noqa: E402

PKG_GLOB = os.path.join(ROOT, "mods", "preloaded", "packages", "*", "*", "manifest.toml")

# Test Build 1.3.1's entry stub (0x80135000) copies three blocks out of the
# staging area, then jumps to the stock entry 0x800A4240:
#   0x80135100 -> 0x801F0000  (40960 B)
#   0x8013F100 -> 0x801FA000  (12032 B)
#   0x80142000 -> 0x80089000  (30720 B)
# Only valid for that build; the target hash check below pins it.
RELOCATED = [(0x80135100, 0x801F0000, 40960),
             (0x8013F100, 0x801FA000, 12032),
             (0x80142000, 0x80089000, 30720)]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


class Disc:
    def __init__(self, path):
        self.f = open(path, "rb")
        self.m = mmap.mmap(self.f.fileno(), 0, access=mmap.ACCESS_READ)
        pvd = self.user(16 * USER_SIZE, USER_SIZE)
        root = parse_record(pvd[156:156 + 34])
        files = []
        walk(self.m, root["lba"], root["size"], "", files)
        self.files = {n.upper(): (lba, size) for n, lba, size in files}

    def user(self, off, n):
        """disc_user bytes; may span sectors (reads per sector)."""
        out = bytearray()
        while n > 0:
            lba, at = divmod(off, USER_SIZE)
            take = min(n, USER_SIZE - at)
            p = lba * SECTOR + USER_OFF + at
            out += self.m[p:p + take]
            off, n = off + take, n - take
        return bytes(out)

    def raw(self, off, n):
        return self.m[off:off + n]

    def file(self, name):
        lba, size = self.files[name.upper()]
        return self.user(lba * USER_SIZE, size)

    def file_at(self, lba):
        for name, (flba, size) in self.files.items():
            if flba <= lba < flba + (size + USER_SIZE - 1) // USER_SIZE:
                return name
        return None


RAM_BASE, RAM_SIZE = 0x80000000, 0x200000


class Exe:
    """A PS-EXE as loaded: text at t_addr, BSS (zero) everywhere else; `ram`
    is guest RAM at the stock entry point, after `copies` (src, dst, n) ran."""
    def __init__(self, blob, copies=()):
        self.t_addr, t_size = struct.unpack_from("<II", blob, 0x18)
        self.text = blob[0x800:0x800 + t_size]
        self.end = self.t_addr + len(self.text)
        self.ram = bytearray(RAM_SIZE)
        self.ram[self.t_addr - RAM_BASE:self.end - RAM_BASE] = self.text
        for src, dst, n in copies:
            self.ram[dst - RAM_BASE:dst - RAM_BASE + n] = \
                self.ram[src - RAM_BASE:src - RAM_BASE + n]

    def at(self, a, n):
        o = a & 0x1FFFFFFF                  # KUSEG/KSEG0/KSEG1 alias the RAM
        if o + n > RAM_SIZE:
            raise ValueError("0x%08X+%d is outside guest RAM" % (a, n))
        return bytes(self.ram[o:o + n])


def load_manifests():
    out = {}
    for mf in sorted(glob.glob(PKG_GLOB)):
        with open(mf, "rb") as f:
            m = tomllib.load(f)
        out[m["id"]] = m
    return out
