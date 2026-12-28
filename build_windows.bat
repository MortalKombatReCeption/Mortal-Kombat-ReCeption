@echo off
rem ===========================================================================================================
rem  Mortal Kombat: ReCeption - one-click Windows 10 / 11 build
rem
rem  Downloads everything needed to compile (llvm-mingw clang, SDL2, FFmpeg, the GTK3 runtime, an embeddable
rem  Python + the editors' wheels), checks every file against the SHA-256 in tools\win\deps.txt (a file that
rem  differs is deleted and the build stops), builds the game, launcher, character editor and arena editor,
rem  and deletes all downloads and the part builds again: only build\win\MKDeception\ is left.
rem
rem    build_windows.bat          build, then delete the downloads
rem    build_windows.bat keep     build and keep the downloads in build\win_deps (faster next time)
rem
rem  Output: build\win\MKDeception\  ->  copy its contents into your game folder and start
rem  "Mortal Kombat ReCeption.exe". About 1.5 GB of downloads / unpacked files are needed while it runs.
rem  Needs only what Windows 10 (1803+) / 11 already has: curl, tar, certutil.
rem ===========================================================================================================
setlocal
set "REPO=%~dp0"
set "REPO=%REPO:~0,-1%"
set "DEPS=%REPO%\build\win_deps"
set "KEEP="
if /i "%~1"=="keep" set "KEEP=1"

for %%t in (curl tar certutil) do (
  where %%t >nul 2>nul || ( echo %%t.exe was not found. Windows 10 version 1803 or newer is needed. & exit /b 1 )
)
if not exist "%DEPS%\dl\py" mkdir "%DEPS%\dl\py"

rem ---- 1. the embeddable Python that runs the rest (checked with certutil before it is run) -------------------
set "PYURL="
for /f "tokens=1,2,3" %%a in ('findstr /b /c:"python " "%REPO%\tools\win\deps.txt"') do (
  set "PYSHA=%%b"
  set "PYURL=%%c"
)
if "%PYURL%"=="" ( echo tools\win\deps.txt has no python line & exit /b 1 )
for %%u in ("%PYURL%") do set "PYZIP=%DEPS%\dl\py\%%~nxu"
echo == Python: %PYURL%
if not exist "%PYZIP%" (
  curl -L --fail --retry 3 -o "%PYZIP%" "%PYURL%" || ( echo download failed & goto :fail )
)
certutil -hashfile "%PYZIP%" SHA256 | findstr /i /c:"%PYSHA%" >nul
if errorlevel 1 (
  echo SHA-256 MISMATCH for %PYZIP% - the file was deleted, nothing was run.
  del /q "%PYZIP%"
  goto :fail
)
echo    sha256 ok
if exist "%DEPS%\python" rmdir /s /q "%DEPS%\python"
mkdir "%DEPS%\python"
tar -xf "%PYZIP%" -C "%DEPS%\python" || goto :fail
set "PYEXE=%DEPS%\python\python.exe"

rem ---- 2. everything else: download, check, unpack ----------------------------------------------------------
echo == Downloading and checking the build tools
"%PYEXE%" "%REPO%\tools\win\fetch_deps.py" "%DEPS%" || goto :fail

rem ---- 3. build -----------------------------------------------------------------------------------------------
set "LLVM_MINGW=%DEPS%\llvm-mingw"
set "SDL2_WIN=%DEPS%\sdl2\x86_64-w64-mingw32"
set "FFMPEG_WIN=%DEPS%\ffmpeg"
set "GTK3_WIN=%DEPS%\gtk3\ucrt64"
set "MKD_WIN_PY_DL=%DEPS%\dl\py"
set "MKD_WIN_PYTHON=%PYEXE%"
echo == Building game, launcher, character editor and arena editor
call "%REPO%\tools\win\package_windows.bat" || goto :fail

rem only the finished package stays: the part builds (recomp, pc, launcher, starters, tools) are copies of what is in it
for %%d in (recomp pc launcher starters tools) do if exist "%REPO%\build\win\%%d" rmdir /s /q "%REPO%\build\win\%%d"

call :cleanup
echo.
echo Done: %REPO%\build\win\MKDeception
echo Copy everything in that folder into your game folder and start "Mortal Kombat ReCeption.exe".
exit /b 0

:fail
echo.
echo BUILD FAILED.
call :cleanup
exit /b 1

:cleanup
if defined KEEP (
  echo Downloads kept in %DEPS%
) else (
  echo Deleting the downloads...
  if exist "%DEPS%" rmdir /s /q "%DEPS%"
)
exit /b 0
