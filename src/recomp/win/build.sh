#!/bin/sh
# Windows build of mkd_recomp from Linux (the same steps as build_win.bat on Windows), with llvm-mingw only:
#   build/win/recomp/mkd_recomp.exe + mkd_recomp_core.dll
# LLVM_MINGW=<llvm-mingw folder> overrides third_party/win/llvm-mingw.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$HERE/../../.."
LM="${LLVM_MINGW:-$REPO/third_party/win/llvm-mingw}"; CC="$LM/bin/i686-w64-mingw32-clang"
O="$REPO/build/win/recomp"; T="$O/obj"; mkdir -p "$T"
F="-march=i686 -mstackrealign -O2 -ffreestanding -fno-stack-protector -fno-math-errno -w -include $HERE/px.h"
"$CC" $F -c "$HERE/../recomp_host.c" -o "$T/recomp_host.o"
"$CC" $F -c "$HERE/../debug_cheats.c" -o "$T/debug_cheats.o"
"$CC" -O2 -Wall -c "$HERE/px_win.c" -o "$T/px_win.o"
"$CC" -shared -o "$O/mkd_recomp_core.dll" "$T/recomp_host.o" "$T/debug_cheats.o" "$T/px_win.o" \
    -Wl,--image-base=0x60000000 -Wl,--large-address-aware -Wl,--disable-dynamicbase -lsynchronization -lwinmm -luser32
"$CC" -O1 -s -nostdlib -o "$O/mkd_recomp.exe" "$HERE/starter.c" -Wl,--image-base=0x10000 -Wl,--large-address-aware \
    -Wl,-e,_start@0 -Wl,--disable-dynamicbase -Wl,--disable-reloc-section -Wl,--stack,0x1000000 -lkernel32 -luser32
"$CC" -O1 -s -o "$O/mkd_threads.exe" "$HERE/threads.c" -lpsapi
echo "built $O/mkd_recomp.exe + mkd_recomp_core.dll"
