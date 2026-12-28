#!/bin/sh
# builds layout_test.exe / .dll with the portable llvm-mingw in third_party/win
B="$(dirname "$0")/../../../third_party/win/llvm-mingw/bin"; cd "$(dirname "$0")"
"$B/i686-w64-mingw32-gcc" -O1 -s -nostdlib -o layout_test.exe starter.c -Wl,--image-base=0x10000 -Wl,--large-address-aware \
    -Wl,-e,_start@0 -Wl,--disable-dynamicbase -Wl,--disable-reloc-section -lkernel32
"$B/i686-w64-mingw32-gcc" -O1 -s -shared -static-libgcc -o layout_test.dll core.c -Wl,--image-base=0x60000000 -luser32
