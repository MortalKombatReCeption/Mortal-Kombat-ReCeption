#!/usr/bin/env python3
"""
Convert MK: Deadly Alliance character .ssf archives into MK: Deception (v0.2) .ssf format.

Usage:
  python3 mkda_import.py <mkda_artxbox_dir> <mkd_art_dir>
"""
import os
import struct
import sys

SECTOR = 2048
KIND_MAP = {6: 1, 7: 2, 8: 3, 0: 0}

# MKDA fighters missing from Deception's shipped mkda_*.ssf set:
MISSING_MKDA_FIGHTERS = {
    "mavado": "mkda_mavado.ssf",
    "reptile": "mkda_reptile.ssf",
    "cyrax": "mkda_cyrax.ssf",
    "moloch": "mkda_moloch.ssf",
    "khan": "mkda_shaokahn.ssf",
}


def align(x: int, a: int) -> int:
    return (x + a - 1) & ~(a - 1)


def convert_mkda_ssf(src_path: str, dst_path: str) -> int:
    d = open(src_path, "rb").read()
    if d[:4] != b" CES":
        raise ValueError(f"{src_path}: not a CES/SSF archive")
    if d[0x14:0x18] == b"0.2\x00":
        open(dst_path, "wb").write(d)
        return os.path.getsize(dst_path)

    cnt = struct.unpack_from("<I", d, 0x10)[0]
    unk1 = struct.unpack_from("<I", d, 0x04)[0]
    unk3 = struct.unpack_from("<I", d, 0x0C)[0]

    entries = []
    for i in range(cnt):
        kind, off, sz = struct.unpack_from("<3I", d, 0x18 + i * 12)
        entries.append((KIND_MAP.get(kind, 1), d[off:off + sz]))

    hdr_end = align(0x20 + cnt * 16, SECTOR)
    cur = hdr_end
    table = bytearray()
    body = bytearray()

    for mkd_kind, chunk in entries:
        pad = align(len(chunk), SECTOR) - len(chunk)
        table += struct.pack("<4I", cur, len(chunk), 0x00350000, mkd_kind)
        body += chunk + (b"\x00" * pad)
        cur += len(chunk) + pad

    total_data = cur - hdr_end
    hdr = struct.pack("<4sIIII4sII", b" CES", unk1, 0, unk3, cnt, b"0.2\x00", total_data, 1)
    hdr_pad = b"\x00" * (hdr_end - len(hdr) - len(table))

    os.makedirs(os.path.dirname(dst_path), exist_ok=True)
    with open(dst_path, "wb") as wf:
        wf.write(hdr)
        wf.write(table)
        wf.write(hdr_pad)
        wf.write(body)
    return cur


def import_all(mkda_art_dir: str, mkd_art_dir: str) -> list[str]:
    imported = []
    for src_base, dst_name in MISSING_MKDA_FIGHTERS.items():
        src = os.path.join(mkda_art_dir, f"{src_base}.ssf")
        if os.path.isfile(src):
            dst = os.path.join(mkd_art_dir, dst_name)
            convert_mkda_ssf(src, dst)
            imported.append(dst_name)
    return imported


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: mkda_import.py <mkda_artxbox_dir> <mkd_art_dir>")
    res = import_all(sys.argv[1], sys.argv[2])
    print(f"Imported {len(res)} MKDA fighters: {res}")
