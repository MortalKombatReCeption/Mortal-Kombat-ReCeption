"""MK: Armageddon name hash (0x392D30 -> 0x390FA0): MD4 of the name (0x395750 init, 0x395800 transform with
MD4's round constants 0x5A827999 / 0x6ED9EBA1 and shifts 3 7 11 19), the four little-endian digest words XOR-ed;
NULL name = 0xC6F640B7. Used by NIS scenes for actor / object / channel names (VICTIM = 0x8F508C49, x = 0x831B3EB1)
and by the scripts' bind calls. Checked against the game's own code run natively (VICTIM, x, outworldspire_stairs)."""
import struct

M = 0xFFFFFFFF


def _rol(x, n):
    return ((x << n) | (x >> (32 - n))) & M


def md4(data):
    msg = bytearray(data)
    n = len(msg) * 8
    msg.append(0x80)
    while len(msg) % 64 != 56:
        msg.append(0)
    msg += struct.pack("<Q", n)
    a, b, c, d = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476
    F = lambda x, y, z: (x & y) | (~x & z)
    G = lambda x, y, z: (x & y) | (x & z) | (y & z)
    H = lambda x, y, z: x ^ y ^ z
    for o in range(0, len(msg), 64):
        X = struct.unpack_from("<16I", msg, o)
        aa, bb, cc, dd = a, b, c, d
        for i in range(16):
            v = (a + F(b, c, d) + X[i]) & M
            a, b, c, d = d, _rol(v, (3, 7, 11, 19)[i % 4]), b, c
        for i in range(16):
            v = (a + G(b, c, d) + X[(i % 4) * 4 + i // 4] + 0x5A827999) & M
            a, b, c, d = d, _rol(v, (3, 5, 9, 13)[i % 4]), b, c
        for i in range(16):
            v = (a + H(b, c, d) + X[(0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15)[i]] + 0x6ED9EBA1) & M
            a, b, c, d = d, _rol(v, (3, 9, 11, 15)[i % 4]), b, c
        a, b, c, d = (a + aa) & M, (b + bb) & M, (c + cc) & M, (d + dd) & M
    return struct.pack("<4I", a, b, c, d)


def h(s):
    if s is None:
        return 0xC6F640B7
    a, b, c, d = struct.unpack("<4I", md4(s.encode("latin1") if isinstance(s, str) else s))
    return a ^ b ^ c ^ d


if __name__ == "__main__":
    import sys
    for s in sys.argv[1:]:
        print("%08X %s" % (h(s), s))
