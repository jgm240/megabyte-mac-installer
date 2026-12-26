#!/usr/bin/env python3
"""Megabyte's icon for the Mac's start-up menu (assets/megabyte.icns): the M of
its boot animation on an evening sky. No other library is needed.

    python3 assets/make-icon.py OUT.icns
    python3 assets/make-icon.py --m1n1 OUT.logo   (what m1n1 shows while it starts,
                                                  to be appended to m1n1.bin)
"""
import struct
import sys
import zlib

M = ["####  ####",
     "####  ####",
     "##########",
     "##########",
     "ooo oo ooo",
     "ooo oo ooo",
     "ooo    ooo",
     "ooo    ooo"]
SKY = [(0x1a, 0x16, 0x33), (0x3a, 0x23, 0x58), (0x7a, 0x30, 0x68), (0xd6, 0x5a, 0x5e)]
COLOURS = {"#": (0xff, 0x7a, 0x59), "o": (0xff, 0xe3, 0xa3)}


def pixel(x, y, n):
    """One of n x n pixels: a rounded square with a margin, as Mac icons have."""
    u, v = (x + 0.5) / n, (y + 0.5) / n
    a, b, r = 0.09, 0.91, 0.18
    if not (a <= u <= b and a <= v <= b):
        return (0, 0, 0, 0)
    dx, dy = max(a + r - u, u - (b - r), 0), max(a + r - v, v - (b - r), 0)
    if dx * dx + dy * dy > r * r:
        return (0, 0, 0, 0)
    col, row = int((u - 0.24) / 0.052), int((v - 0.29) / 0.052)
    if u >= 0.24 and v >= 0.29 and row < len(M) and col < len(M[0]) and M[row][col] != " ":
        return COLOURS[M[row][col]] + (255,)
    return SKY[min(3, int((v - a) / (b - a) * 4))] + (255,)


def png(n):
    raw = b"".join(b"\0" + b"".join(bytes(pixel(x, y, n)) for x in range(n)) for y in range(n))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


if sys.argv[1] == "--m1n1":
    # (as its Makefile makes it: 256 and 128 pixels, on black)
    with open(sys.argv[2], "wb") as f:
        f.write(b"m1n1_logo_256128")
        for n in (256, 128):
            f.write(b"".join(bytes(p if p[3] else (0, 0, 0, 255)) for p in (pixel(x, y, n) for y in range(n) for x in range(n))))
    sys.exit(0)

body = b"".join(kind + struct.pack(">I", len(p) + 8) + p for kind, p in ((k, png(n)) for k, n in ((b"ic07", 128), (b"ic08", 256), (b"ic09", 512), (b"ic13", 256), (b"ic14", 512))))
with open(sys.argv[1], "wb") as f:
    f.write(b"icns" + struct.pack(">I", len(body) + 8) + body)
