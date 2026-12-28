@echo off
rem Build the D3KOMP Editor for Windows: needs Python 3.11+ from python.org (with "py" launcher).
rem Result: dist\D3KOMP Editor\D3KOMP-Editor.exe (copy the whole "D3KOMP Editor" folder next to the game).
cd /d "%~dp0"
py -3 -m venv build-venv || goto :err
call build-venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install PySide6-Essentials numpy PyOpenGL Pillow pyinstaller || goto :err
pyinstaller --noconfirm --clean d3komp_editor.spec || goto :err
echo.
echo Done: dist\D3KOMP Editor\D3KOMP-Editor.exe
pause
exit /b 0
:err
echo Build failed.
pause
exit /b 1
