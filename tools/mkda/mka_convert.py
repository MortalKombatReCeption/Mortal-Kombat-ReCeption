#!/usr/bin/env python3
"""MK: Deadly Alliance animation records (MKA1) -> MK: Deception (MKA\\x03).

Record layout (both versions), little endian:
  +0x00 'MKA1' / 'MKA\\x03'
  +0x04 char name[20]                  e.g. "HG_stance.mka" (truncated, zero padded)
  +0x18 u32 frames
  +0x1C u32 ntracks
  MKA3 only: +0x20 u32 state_size, 3 x u32 0     <- the only difference: 16 extra bytes
  then 3 x u32 (zero in every file seen)
  track table: ntracks x {u32 type, u32 bone, u32 data offset} + terminator {0, 0, end offset}
  track data, tail data
Offsets are from the record start, so they all move by +16. Track data is byte-identical
between the two games (8837 of 9011 tracks in 298 same-name pairs; the rest are re-edited anims).
state_size = sum over tracks of a per-type size (fits all 10449 MKD records):
  type 1 -> 8, 3 -> 20, 4 -> 8, 5 -> 12, 6 -> 16, 7 -> 32, 10 -> 8
"""
import struct
import sys

TYPE_SIZE = {1: 8, 3: 20, 4: 8, 5: 12, 6: 16, 7: 32, 10: 8}


def table_start(z):
    return 0x2C if z[3] == ord("1") else 0x3C


def tracks(z):
    n = struct.unpack_from("<I", z, 0x1C)[0]
    t0 = table_start(z)
    return [struct.unpack_from("<3I", z, t0 + 12 * i) for i in range(n + 1)]   # + terminator


def state_size(z):
    return sum(TYPE_SIZE[t] for t, b, o in tracks(z)[:-1])


def convert(z):
    """MKA1 record bytes -> MKA3 record bytes."""
    if z[:4] != b"MKA1":
        raise ValueError("not an MKA1 record")
    n = struct.unpack_from("<I", z, 0x1C)[0]
    out = bytearray(b"MKA\x03" + z[4:0x20] + struct.pack("<4I", state_size(z), 0, 0, 0) + z[0x20:])
    t0 = 0x3C
    for i in range(n + 1):
        typ, bone, off = struct.unpack_from("<3I", out, t0 + 12 * i)
        struct.pack_into("<I", out, t0 + 12 * i + 8, off + 16)
    return bytes(out)


def name(z):
    return z[4:24].split(b"\0")[0].decode("latin1")


if __name__ == "__main__":
    print(__doc__)


def retarget(z, new_name=None, keep=lambda bone: bone < 26 or bone >= 0x10000):
    """MKA1 or MKA3 record -> MKA3 record, optionally renamed, keeping only tracks whose bone
    passes `keep`. Bone numbers are MK's standard numbering (0-25 = body, the same on every
    fighter; higher numbers are per-character extras such as Reptile's tail, mapped by each
    fighter's own *_bones table), so the default keeps the body and special (>= 0x10000) tracks.
    Dropped tracks' data stays in the record as unused bytes."""
    if z[:4] == b"MKA1":
        z = convert(z)
    trk = tracks(z)
    body, term = trk[:-1], trk[-1]
    kept = [t for t in body if keep(t[1])]
    removed = len(body) - len(kept)
    t0 = 0x3C
    head = bytearray(z[:t0])
    struct.pack_into("<I", head, 0x1C, len(kept))
    struct.pack_into("<I", head, 0x20, sum(TYPE_SIZE[t] for t, b, o in kept))
    if new_name is not None:
        nm = new_name.encode("latin1")[:19]
        head[4:24] = nm + b"\0" * (20 - len(nm))
    shift = -12 * removed
    table = b"".join(struct.pack("<3I", t, b, o + shift) for t, b, o in kept + [term])
    rest = z[t0 + 12 * (len(body) + 1):]
    return bytes(head) + table + rest
