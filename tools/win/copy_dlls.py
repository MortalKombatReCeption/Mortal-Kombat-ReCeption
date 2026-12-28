#!/usr/bin/env python3
"""Copy every DLL a set of Windows programs needs from a runtime's bin folder (used by src/launcher/win/build_win.bat).

  copy_dlls.py <runtime bin> <out dir> <exe or dll>...

Follows the import tables (read by hand, no Windows tools needed) through the DLLs found in <runtime bin>, copies
them to <out dir> and fails when something imported is neither there nor a Windows system DLL (= an MSYS2 package
missing from the runtime). Same rule as the Linux build (src/launcher/win/build.sh), so a newer GTK package that
pulls in a new DLL (e.g. libstdc++-6.dll) is picked up instead of a fixed list going stale.
"""
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))    # the embeddable Python does not add it
from package_tools import pe_imports                               # noqa: E402

WIN = re.compile(r"^(api-ms-|ext-ms-)|^(advapi32|bcrypt|bcryptprimitives|cfgmgr32|comctl32|comdlg32|crypt32|d2d1|"
                 r"d3d\d+|dnsapi|dwmapi|dwrite|dxgi|gdi32|gdiplus|hid|imm32|iphlpapi|kernel32|msimg32|msvcrt|ncrypt|"
                 r"ntdll|ole32|oleaut32|opengl32|rpcrt4|secur32|setupapi|shell32|shlwapi|user32|userenv|usp10|uxtheme|"
                 r"version|winmm|winspool|ws2_32|wsock32|mswsock|ucrtbase|vcruntime140)\.(dll|drv)$")


def main(bindir, out, start):
    have = {f.lower(): f for f in os.listdir(bindir)}
    need, todo = set(), list(start)
    while todo:
        for d in pe_imports(todo.pop()):
            d = d.lower()
            if d in have and d not in need:
                need.add(d)
                todo.append(os.path.join(bindir, have[d]))
    for d in need:
        shutil.copy2(os.path.join(bindir, have[d]), out)
    print("%d runtime DLLs copied" % len(need))
    present = {x.lower() for x in os.listdir(out)}
    bad = set()
    for f in [os.path.join(out, x) for x in os.listdir(out) if x.lower().endswith((".dll", ".exe"))] + start:
        for d in pe_imports(f):
            d = d.lower()
            if d not in present and not WIN.match(d):
                bad.add(d)
    if bad:
        raise SystemExit("MISSING DLLs (their MSYS2 package is not in the runtime): " + " ".join(sorted(bad)))


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
