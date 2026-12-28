@echo off
rem Windows build of mkd_recomp on Windows: needs only llvm-mingw (https://github.com/mstorsjo/llvm-mingw,
rem the "ucrt-x86_64" zip for Windows), unpacked to third_party\win\llvm-mingw or named by LLVM_MINGW.
rem Output: build\win\recomp\mkd_recomp.exe + mkd_recomp_core.dll
setlocal
set HERE=%~dp0
set REPO=%HERE%..\..\..
if "%LLVM_MINGW%"=="" set LLVM_MINGW=%REPO%\third_party\win\llvm-mingw
set CC="%LLVM_MINGW%\bin\i686-w64-mingw32-clang.exe"
if not exist %CC% ( echo llvm-mingw not found: %LLVM_MINGW% & exit /b 1 )
set O=%REPO%\build\win\recomp
set T=%O%\obj
if not exist "%T%" mkdir "%T%"
set F=-march=i686 -mstackrealign -O2 -ffreestanding -fno-stack-protector -fno-math-errno -w -include "%HERE%px.h"
%CC% %F% -c "%HERE%..\recomp_host.c" -o "%T%\recomp_host.o" || exit /b 1
%CC% %F% -c "%HERE%..\debug_cheats.c" -o "%T%\debug_cheats.o" || exit /b 1
%CC% -O2 -Wall -c "%HERE%px_win.c" -o "%T%\px_win.o" || exit /b 1
%CC% -shared -o "%O%\mkd_recomp_core.dll" "%T%\recomp_host.o" "%T%\debug_cheats.o" "%T%\px_win.o" -Wl,--image-base=0x60000000 -Wl,--large-address-aware -Wl,--disable-dynamicbase -lsynchronization -lwinmm -luser32 || exit /b 1
%CC% -O1 -s -nostdlib -o "%O%\mkd_recomp.exe" "%HERE%starter.c" -Wl,--image-base=0x10000 -Wl,--large-address-aware -Wl,-e,_start@0 -Wl,--disable-dynamicbase -Wl,--disable-reloc-section -Wl,--stack,0x1000000 -lkernel32 -luser32 || exit /b 1
%CC% -O1 -s -o "%O%\mkd_threads.exe" "%HERE%threads.c" -lpsapi || exit /b 1
echo built %O%\mkd_recomp.exe + mkd_recomp_core.dll
