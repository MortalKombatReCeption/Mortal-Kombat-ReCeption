@echo off
rem Windows build of mkd_pc on Windows: llvm-mingw (third_party\win\llvm-mingw or LLVM_MINGW) + the SDL2 mingw
rem devel kit (third_party\win\sdl2) + FFmpeg win64 shared (third_party\win\ffmpeg). Output: build\win\pc\mkd_pc.exe + DLLs
setlocal enabledelayedexpansion
set HERE=%~dp0
set PC=%HERE%..
set REPO=%HERE%..\..\..
if "%LLVM_MINGW%"=="" set LLVM_MINGW=%REPO%\third_party\win\llvm-mingw
if "%SDL2_WIN%"=="" set SDL2_WIN=%REPO%\third_party\win\sdl2\x86_64-w64-mingw32
if "%FFMPEG_WIN%"=="" set FFMPEG_WIN=%REPO%\third_party\win\ffmpeg
set CC="%LLVM_MINGW%\bin\x86_64-w64-mingw32-clang.exe"
if not exist %CC% ( echo llvm-mingw not found: %LLVM_MINGW% & exit /b 1 )
set O=%REPO%\build\win\pc
set T=%O%\obj
if not exist "%T%" mkdir "%T%"
set F=-O2 -w -include "%HERE%pc_compat.h" -I"%PC%" -I"%PC%\..\recomp" -I"%PC%\third_party" -I"%SDL2_WIN%\include\SDL2" -I"%SDL2_WIN%\include" -I"%FFMPEG_WIN%\include"
for %%f in (main.c recomp_gl.c recomp_sfd.c krnl_shim.c xinput_sdl.c ssf.c sec.c tex_gl.c rw_clump.c audio_sdl.c pselect_pc.c bugreport_pc.c kreate_pc.c mods.c audio_decode.c texmod.c proc.c ctl_route.c ) do (
  %CC% %F% -c "%PC%\%%f" -o "%T%\%%~nf.o" || exit /b 1
)
%CC% -o "%O%\mkd_pc.exe" "%T%\*.o" -mconsole -L"%SDL2_WIN%\lib" -L"%FFMPEG_WIN%\lib" -lmingw32 -lSDL2main -lSDL2 -lavformat -lavcodec -lswscale -lswresample -lavutil -lopengl32 -lws2_32 -ldbghelp -Wl,-Bstatic -lpthread -Wl,-Bdynamic || exit /b 1
copy /y "%SDL2_WIN%\bin\SDL2.dll" "%O%\" >nul
for %%d in (avcodec avformat avutil swresample swscale) do copy /y "%FFMPEG_WIN%\bin\%%d-*.dll" "%O%\" >nul
echo built %O%\mkd_pc.exe
