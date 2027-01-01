#!/usr/bin/env python3
"""texmod_hash (src/pc/texmod.c) of an Xbox .ssf texture item, as mkd_pc names it (mkd_WxH_<hash>).
P8 textures: hashed bytes = 1024-byte palette + swizzled level-0 indices, fmt 5."""
import os, struct, sys
sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'mkda')]
import mkda_tex

M = (1 << 64) - 1


def texmod_hash(w, h, fmt, data):
    x = (0x9E3779B97F4A7C15 ^ (w << 32) ^ (h << 8) ^ fmt) & M
    n = len(data) // 8 * 8
    for (v,) in struct.iter_unpack('<Q', data[:n]):
        x ^= v
        x = (x * 0xff51afd7ed558ccd) & M
        x ^= x >> 32
    for c in data[n:]:
        x ^= c
        x = (x * 0x100000001b3) & M
    x ^= x >> 33
    x = (x * 0xc4ceb9fe1a85ec53) & M
    x ^= x >> 33
    return x


def item_name(item):
    d = mkda_tex.decode_mkd(item)
    w, h = d['w'], d['h']
    raw = item[d['pix_off']:d['pix_off'] + w * h]
    return 'mkd_%dx%d_%016x' % (w, h, texmod_hash(w, h, 5, d['palette'] + raw))
