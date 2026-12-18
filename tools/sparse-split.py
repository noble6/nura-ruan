#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Split an Android sparse image into parts no larger than a size limit.

Each part is a complete sparse image of the same partition size: the
blocks it does not carry are "don't care", so flashing all parts one
after the other to the same partition writes the whole image.

    sparse-split.py IMAGE LIMIT_MIB OUT_PREFIX
"""
import struct
import sys

MAGIC = 0xED26FF3A
RAW, FILL, DONT_CARE, CRC = 0xCAC1, 0xCAC2, 0xCAC3, 0xCAC4
HDR = struct.Struct("<IHHHHIIII")
CHUNK = struct.Struct("<HHII")


def main():
    src, limit, prefix = sys.argv[1], int(sys.argv[2]) << 20, sys.argv[3]
    f = open(src, "rb")
    magic, major, minor, fhs, chs, blk, total_blks, total_chunks, _ = \
        HDR.unpack(f.read(HDR.size))
    if magic != MAGIC or major != 1:
        sys.exit("not a sparse image")
    f.seek(fhs)

    # (start block, type, blocks, file offset of the payload, payload size)
    chunks = []
    pos = 0
    for _ in range(total_chunks):
        ctype, _, nblk, tsz = CHUNK.unpack(f.read(CHUNK.size))
        f.seek(chs - CHUNK.size, 1)
        psz = tsz - chs
        if ctype == RAW:
            # cut big raw chunks so a part can always be filled
            step = max(1, (limit // 4) // blk)
            off = f.tell()
            for b in range(0, nblk, step):
                n = min(step, nblk - b)
                chunks.append((pos + b, RAW, n, off + b * blk, n * blk))
        elif ctype == FILL:
            chunks.append((pos, FILL, nblk, f.tell(), psz))
        f.seek(psz, 1)
        if ctype != CRC:
            pos += nblk
    if pos != total_blks:
        sys.exit("block count mismatch")

    parts, cur, size = [], [], HDR.size + 2 * CHUNK.size
    for c in chunks:
        csz = CHUNK.size + c[4]
        if cur and size + csz > limit:
            parts.append(cur)
            cur, size = [], HDR.size + 2 * CHUNK.size
        cur.append(c)
        size += csz
    if cur:
        parts.append(cur)

    for i, part in enumerate(parts):
        out = []
        at = 0
        for start, ctype, nblk, off, psz in part:
            if start > at:
                out.append((DONT_CARE, start - at, None, 0))
            out.append((ctype, nblk, off, psz))
            at = start + nblk
        if at < total_blks:
            out.append((DONT_CARE, total_blks - at, None, 0))
        name = f"{prefix}.{i}"
        with open(name, "wb") as o:
            o.write(HDR.pack(MAGIC, 1, 0, HDR.size, CHUNK.size, blk,
                             total_blks, len(out), 0))
            for ctype, nblk, off, psz in out:
                o.write(CHUNK.pack(ctype, 0, nblk, CHUNK.size + psz))
                if psz:
                    f.seek(off)
                    left = psz
                    while left:
                        d = f.read(min(left, 64 << 20))
                        o.write(d)
                        left -= len(d)
        print(name)


main()
