@echo off
rem The whole Windows install, built on Windows (same result as package_windows.sh on Linux):
rem game (mkd_pc.exe + mkd_recomp.exe), launcher (GTK3), mod tools (Python bundle), the three starters.
rem Needs: llvm-mingw, SDL2 + FFmpeg kits, the GTK3 runtime and the Python downloads (see README.md;
rem build_windows.bat in the repository root downloads them all), and a Python 3 (py / python, or MKD_WIN_PYTHON).
rem Output build\win\MKDeception\: copy its contents into a game folder (the one with orig\mkd).
setlocal
set REPO=%~dp0..\..
call "%REPO%\src\recomp\win\build_win.bat" || exit /b 1
call "%REPO%\src\pc\win\build_win.bat" || exit /b 1
call "%REPO%\src\launcher\win\build_win.bat" || exit /b 1
call "%REPO%\src\win_starter\build_win.bat" || exit /b 1
if not "%MKD_WIN_PYTHON%"=="" ( set PY="%MKD_WIN_PYTHON%" ) else (
  set PY=py -3
  where py >nul 2>nul || set PY=python
)
%PY% "%REPO%\tools\win\package_tools.py" || exit /b 1
set O=%REPO%\build\win\MKDeception
set RT=%O%\runtime
if exist "%O%" rmdir /s /q "%O%"
mkdir "%RT%"
copy /y "%REPO%\build\win\recomp\mkd_recomp.exe" "%RT%\" >nul
copy /y "%REPO%\build\win\recomp\mkd_recomp_core.dll" "%RT%\" >nul
copy /y "%REPO%\build\win\recomp\mkd_threads.exe" "%RT%\" >nul
copy /y "%REPO%\build\win\pc\*.exe" "%RT%\" >nul
copy /y "%REPO%\build\win\pc\*.dll" "%RT%\" >nul
robocopy "%REPO%\build\win\launcher" "%RT%" /e /xd obj /njh /njs /nfl /ndl >nul
robocopy "%REPO%\build\win\tools" "%RT%" /e /njh /njs /nfl /ndl >nul
copy /y "%REPO%\build\win\starters\*.exe" "%O%\" >nul
mkdir "%O%\mods"
copy /y "%REPO%\MODDING.md" "%O%\mods\" >nul
copy /y "%REPO%\recomplauncher.json" "%O%\" >nul
copy /y "%REPO%\CUSTOM_MOVES.md" "%O%\mods\" >nul
echo built %O%
