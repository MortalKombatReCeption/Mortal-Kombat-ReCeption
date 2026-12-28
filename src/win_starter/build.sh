#!/bin/sh
# The three starters of the Windows package (see starter.c), with icons: build/win/starters/*.exe
# (Windows: build_win.bat does the same.) Icons: game.ico (from tools/appimage/mkd.png), editor.ico.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$HERE/../.."
LM="${LLVM_MINGW:-$REPO/third_party/win/llvm-mingw}"; CC="$LM/bin/x86_64-w64-mingw32-clang"; RC="$LM/bin/x86_64-w64-mingw32-windres"
O="$REPO/build/win/starters"; T="$O/obj"; mkdir -p "$T"
for k in game editor; do echo "1 ICON \"$HERE/$k.ico\"" > "$T/$k.rc"; "$RC" "$T/$k.rc" -O coff -o "$T/$k.res"; done
"$CC" -O2 -s -mwindows -DMKD_START_LAUNCHER "$HERE/starter.c" "$T/game.res" -o "$O/Mortal Kombat ReCeption.exe"
"$CC" -O2 -s -mwindows '-DMKD_START_PY="editor"' "$HERE/starter.c" "$T/editor.res" -o "$O/D3KOMP Editor.exe"
"$CC" -O2 -s -mwindows '-DMKD_START_PY="arena"' "$HERE/starter.c" "$T/editor.res" -o "$O/MKD Arena Editor.exe"
echo "built $O"
