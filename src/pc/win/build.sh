#!/bin/sh
# Windows build of mkd_pc from Linux (the same steps as build_win.bat on Windows), with llvm-mingw + the
# Windows SDL2 / FFmpeg kits in third_party/win:  build/win/pc/mkd_pc.exe + the DLLs it needs.
# LLVM_MINGW / SDL2_WIN / FFMPEG_WIN override the folders.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; PC="$HERE/.."; REPO="$HERE/../../.."
LM="${LLVM_MINGW:-$REPO/third_party/win/llvm-mingw}"; CC="$LM/bin/x86_64-w64-mingw32-clang"
SDL="${SDL2_WIN:-$REPO/third_party/win/sdl2/x86_64-w64-mingw32}"; FF="${FFMPEG_WIN:-$REPO/third_party/win/ffmpeg}"
O="$REPO/build/win/pc"; T="$O/obj"; mkdir -p "$T"
F="-O2 -w -include $HERE/pc_compat.h -I$PC -I$PC/../recomp -I$PC/third_party -I$SDL/include/SDL2 -I$SDL/include -I$FF/include"
for f in main.c recomp_gl.c recomp_sfd.c krnl_shim.c xinput_sdl.c ssf.c sec.c tex_gl.c rw_clump.c audio_sdl.c pselect_pc.c bugreport_pc.c kreate_pc.c mods.c audio_decode.c texmod.c proc.c ctl_route.c ; do "$CC" $F -c "$PC/$f" -o "$T/${f%.c}.o"; done
"$CC" -o "$O/mkd_pc.exe" "$T"/*.o -mconsole -L"$SDL/lib" -L"$FF/lib" -lmingw32 -lSDL2main -lSDL2 \
    -lavformat -lavcodec -lswscale -lswresample -lavutil -lopengl32 -lws2_32 -ldbghelp -Wl,-Bstatic -lpthread -Wl,-Bdynamic
cp -f "$SDL/bin/SDL2.dll" "$FF"/bin/avcodec-*.dll "$FF"/bin/avformat-*.dll "$FF"/bin/avutil-*.dll \
      "$FF"/bin/swresample-*.dll "$FF"/bin/swscale-*.dll "$O/"
echo "built $O/mkd_pc.exe"
