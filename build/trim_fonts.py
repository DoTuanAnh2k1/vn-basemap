#!/usr/bin/env python3
"""Drop the characters that the map does not have from the glyph files, above U+3000 only.

    python trim_fonts.py <data.osm.pbf> <fonts-dir>

Chinese, Japanese and Korean take 90% of the fonts, and the map has few of them. Everything below U+3000 stays:
Vietnamese, other Latin, Cyrillic, Greek, Khmer, Thai, Lao, Burmese, symbols. Every file stays too, without glyphs
if need be, because the tileserver fails on a missing one. A browser draws these characters with the fonts of
the computer, so a layer that a user adds is not affected.
"""
import os
import sys

FIRST = 0x3000
# What OpenMapTiles makes labels from. name:latin and name:nonlatin come from these.
KEYS = ("name", "name:vi", "name:en", "int_name", "ref", "addr:housenumber")


def varint(b, i):
    value = shift = 0
    while True:
        value |= (b[i] & 0x7F) << shift
        i += 1
        if b[i - 1] < 0x80:
            return value, i
        shift += 7


def encode_varint(n):
    out = bytearray()
    while n > 0x7F:
        out.append(n & 0x7F | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def fields(b):
    """Yield (field number, value, the field as stored) of a protobuf message."""
    i = 0
    while i < len(b):
        start = i
        tag, i = varint(b, i)
        kind = tag & 7
        if kind == 0:
            value, i = varint(b, i)
        elif kind == 2:
            size, i = varint(b, i)
            value, i = b[i:i + size], i + size
        else:
            raise ValueError(f"wire type {kind} is not used in glyph files")
        yield tag >> 3, value, b[start:i]


def trim(data, keep):
    """A glyph file with only the glyphs in `keep`: glyphs { stacks = 1 { name = 1, range = 2, glyphs = 3 { id = 1 } } }"""
    out = b""
    for number, stack, stored in fields(data):
        if number != 1:
            out += stored
            continue
        kept = b"".join(raw for n, value, raw in fields(stack)
                        if n != 3 or next(v for k, v, _ in fields(value) if k == 1) in keep)
        out += b"\x0a" + encode_varint(len(kept)) + kept
    return out


def characters(path):
    import osmium

    found = set()
    for o in osmium.FileProcessor(path).with_filter(osmium.filter.KeyFilter(*KEYS)):
        for key in KEYS:
            found.update(o.tags.get(key, ""))
    return {ord(c) for c in found if ord(c) >= FIRST}


def main(data_path, fonts):
    keep = characters(data_path)
    before = after = 0
    for directory, _, files in os.walk(fonts):
        for file in files:
            if not file.endswith(".pbf"):
                continue
            path = os.path.join(directory, file)
            with open(path, "rb") as f:
                data = f.read()
            before += len(data)
            if int(file.split("-")[0]) >= FIRST:
                data = trim(data, keep)
                with open(path, "wb") as f:
                    f.write(data)
            after += len(data)
    print(f"{len(keep)} characters above U+{FIRST:X} in the map, fonts {before / 1e6:.0f} MB -> {after / 1e6:.0f} MB")


if __name__ == "__main__":
    main(*sys.argv[1:3])
