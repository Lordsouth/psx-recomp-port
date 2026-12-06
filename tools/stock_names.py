"""Stock key names, exactly as content/content_stock.cpp key_names makes them (docs/CONTENT.md, "Keys").

Byte-wise, as the C++ does: A-Z lowercased, every byte outside a-z and 0-9 made '_'; a name that is empty or already
taken gets "_<id>", and the suffixed name is what is taken. tools/test_content_check.py StockNames pins it against
`content_check stock-keys`.
"""
import codecs
import os
import re

INC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "content", "content_stock_names.inc")


def key_names(names):
    """names: bytes per id -> the key names by id."""
    out, taken = [], set()
    for i, n in enumerate(names):
        s = "".join(chr(b | 0x20) if 65 <= b <= 90 else chr(b) if 97 <= b <= 122 or 48 <= b <= 57 else "_" for b in n)
        if not s or s in taken:
            s += "_%d" % i
        taken.add(s)
        out.append(s)
    return out


def table(name):
    """The names of one of content_stock_names.inc's tables (STOCK_DIGIMON, STOCK_MOVES, STOCK_ITEMS), as bytes."""
    with open(INC, "rb") as fh:
        body = fh.read().split(name.encode() + b"[")[1].split(b"};")[0]
    return [codecs.escape_decode(m)[0] for m in re.findall(rb'^\s*"((?:[^"\\]|\\.)*)",?\s*$', body, re.M)]


def keys(name):
    return key_names(table(name))
