#!/usr/bin/env python3
"""Clear Shujinko's learned-Konquest-move bits (profile +0x168, 11 bits) in an MK: Deception
'Profiles and Settings' save and re-sign it.

usage: clear_shujinko_moves.py <Profiles and Settings> [profile name]   (default: every used profile)

File layout (found from the game's own XCalculateSignature calls, MKD_DBG_SIG=1): the first 11900
bytes hold 8 profile slots of 0x5C0 bytes from offset 0x78; HMAC-SHA1(XboxSignatureKey, bytes
0..11899) is stored at 11900. The Unlock Everything cheat used to set these bits (Dec 21 2026)."""
import hashlib
import hmac
import struct
import sys

SIG_KEY = bytes.fromhex("a55a4d57001933cc9669f00f12345678")     # XboxSignatureKey (kernel ord 325)
BLOCK, FIRST, SLOT, LEARNED = 11900, 0x78, 0x5C0, 0x168


def main(a):
    path = a[0]
    want = a[1].encode() if len(a) > 1 else None
    d = bytearray(open(path, "rb").read())
    if hmac.new(SIG_KEY, bytes(d[:BLOCK]), hashlib.sha1).digest() != bytes(d[BLOCK:BLOCK + 20]):
        sys.exit("signature does not match: not a file this tool knows, nothing changed")
    n = 0
    for k in range(8):
        o = FIRST + k * SLOT
        name = bytes(d[o + 8:o + 24]).split(b"\0")[0]
        if name == b"EMPTY" or (want and name != want):
            continue
        v = struct.unpack_from("<I", d, o + LEARNED)[0]
        print("%s: learned moves %#x -> 0" % (name.decode("latin1"), v))
        struct.pack_into("<I", d, o + LEARNED, v & ~0x7FF)
        n += 1
    d[BLOCK:BLOCK + 20] = hmac.new(SIG_KEY, bytes(d[:BLOCK]), hashlib.sha1).digest()
    open(path, "wb").write(d)
    print("%d profile(s) changed, file re-signed" % n)


if __name__ == "__main__":
    main(sys.argv[1:])
