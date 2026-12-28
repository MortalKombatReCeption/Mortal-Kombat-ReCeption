#!/usr/bin/env python3
"""Inspect .ssf (Midway CES/SEC) archive headers in MK: Deception and MK: Deadly Alliance."""
import struct
import sys


def inspect_ssf(path: str, limit: int = 20):
    d = open(path, "rb").read(4096)
    magic = d[:4]
    if magic != b" CES":
        print(f"{path}: unexpected magic {magic!r}")
        return
    u32 = lambda o: struct.unpack_from("<I", d, o)[0]
    ver_or_sz = d[0x14:0x18]
    print(f"== {path}")
    print(f"  hdr[0x00..0x20]: {[hex(u32(i)) for i in range(0, 0x20, 4)]} ver={ver_or_sz!r}")
    # Deception has "0.2\0" at 0x14, total_size at 0x18, entries start at 0x20 (16B each: off, size, type, flags?)
    start = 0x20 if ver_or_sz == b"0.2\x00" else 0x18
    if start == 0x20:
        count = u32(0x10)
        print(f"  MKD v0.2: count={count}, total_data={u32(0x18):#x}")
        for i in range(min(count, limit)):
            off, sz, typ, unk = struct.unpack_from("<4I", d, 0x20 + i * 16)
            print(f"    [{i:3}] off={off:08X} sz={sz:08X} type={typ:08X} unk={unk:08X}")
    else:
        count = u32(0x10)
        print(f"  MKDA: count={count}, total_data={u32(0x14):#x}")
        for i in range(min(count, limit)):
            off, sz, typ = struct.unpack_from("<3I", d, 0x1C + i * 12)
            print(f"    [{i:3}] off={off:08X} sz={sz:08X} type={typ:08X}")


if __name__ == "__main__":
    for p in sys.argv[1:]:
        inspect_ssf(p)
