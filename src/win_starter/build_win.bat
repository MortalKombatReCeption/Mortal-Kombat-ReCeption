@echo off
rem The three starters of the Windows package (see starter.c) on Windows: needs llvm-mingw
rem (third_party\win\llvm-mingw or LLVM_MINGW). Output build\win\starters\*.exe
setlocal
set HERE=%~dp0
set REPO=%HERE%..\..
if "%LLVM_MINGW%"=="" set LLVM_MINGW=%REPO%\third_party\win\llvm-mingw
set CC="%LLVM_MINGW%\bin\x86_64-w64-mingw32-clang.exe"
set RC="%LLVM_MINGW%\bin\x86_64-w64-mingw32-windres.exe"
if not exist %CC% ( echo llvm-mingw not found: %LLVM_MINGW% & exit /b 1 )
set O=%REPO%\build\win\starters
set T=%O%\obj
if not exist "%T%" mkdir "%T%"
for %%k in (game editor) do (
  echo 1 ICON "%HERE:\=/%%%k.ico"> "%T%\%%k.rc"
  %RC% "%T%\%%k.rc" -O coff -o "%T%\%%k.res" || exit /b 1
)
%CC% -O2 -s -mwindows -DMKD_START_LAUNCHER "%HERE%starter.c" "%T%\game.res" -o "%O%\Mortal Kombat ReCeption.exe" || exit /b 1
%CC% -O2 -s -mwindows -DMKD_START_PY=\"editor\" "%HERE%starter.c" "%T%\editor.res" -o "%O%\D3KOMP Editor.exe" || exit /b 1
%CC% -O2 -s -mwindows -DMKD_START_PY=\"arena\" "%HERE%starter.c" "%T%\editor.res" -o "%O%\MKD Arena Editor.exe" || exit /b 1
echo built %O%
