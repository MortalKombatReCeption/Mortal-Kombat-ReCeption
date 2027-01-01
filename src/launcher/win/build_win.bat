@echo off
rem Windows build of mkd_launcher on Windows: llvm-mingw (third_party\win\llvm-mingw or LLVM_MINGW) + the MSYS2 GTK3
rem runtime unpacked to third_party\win\gtk3\ucrt64 (or GTK3_WIN). Output build\win\launcher\ (copy its contents into the game folder).
setlocal
set HERE=%~dp0
set L=%HERE%..
set REPO=%HERE%..\..\..
if "%LLVM_MINGW%"=="" set LLVM_MINGW=%REPO%\third_party\win\llvm-mingw
if "%GTK3_WIN%"=="" set GTK3_WIN=%REPO%\third_party\win\gtk3\ucrt64
set CC="%LLVM_MINGW%\bin\x86_64-w64-mingw32-clang.exe"
if not exist %CC% ( echo llvm-mingw not found: %LLVM_MINGW% & exit /b 1 )
set O=%REPO%\build\win\launcher
set T=%O%\obj
if not exist "%T%" mkdir "%T%"
set CF=-I%GTK3_WIN%\include\gtk-3.0 -I%GTK3_WIN%\include\pango-1.0 -I%GTK3_WIN%\include -I%GTK3_WIN%\include\harfbuzz -I%GTK3_WIN%\include\cairo -I%GTK3_WIN%\include\freetype2 -I%GTK3_WIN%\include\pixman-1 -I%GTK3_WIN%\include\gdk-pixbuf-2.0 -I%GTK3_WIN%\include\libpng16 -I%GTK3_WIN%\include\webp -DLIBDEFLATE_DLL -I%GTK3_WIN%\include\atk-1.0 -I%GTK3_WIN%\include\fribidi -I%GTK3_WIN%\include\glib-2.0 -I%GTK3_WIN%\lib\glib-2.0\include
for %%f in (launcher_ui.c launcher_core.c launcher_pads.c xiso_c.c mkda_conv.c ..\pc\mods.c) do (
  %CC% -O2 -w -include "%L%\..\pc\win\pc_compat.h" %CF% -c "%L%\%%f" -o "%T%\%%~nf.o" || exit /b 1
)
%CC% -o "%O%\mkd_launcher.exe" "%T%\*.o" -mwindows -L%GTK3_WIN%/lib -lgtk-3 -lgdk-3 -lgdi32 -limm32 -lshell32 -lole32 -luuid -lwinmm -ldwmapi -lsetupapi -lcfgmgr32 -lhid -lwinspool -lcomctl32 -lcomdlg32 -lpangocairo-1.0 -lpangowin32-1.0 -lpango-1.0 -lcairo-gobject -lcairo -lharfbuzz -lgdk_pixbuf-2.0 -latk-1.0 -lgio-2.0 -lgobject-2.0 -lglib-2.0 -lintl -lz || exit /b 1
set PL=%O%\lib\gdk-pixbuf-2.0\2.10.0\loaders
if not exist "%PL%" mkdir "%PL%"
for %%l in (libpixbufloader-png libpixbufloader-jpeg libpixbufloader-ico pixbufloader_svg) do copy /y "%GTK3_WIN%\lib\gdk-pixbuf-2.0\2.10.0\loaders\%%l.dll" "%PL%\" >nul
set PY=py -3
where py >nul 2>nul || set PY=python
if not "%MKD_WIN_PYTHON%"=="" set PY="%MKD_WIN_PYTHON%"
rem every DLL the exe and the pixbuf loaders need (follows the import tables, as build.sh does; a fixed list went stale)
%PY% "%REPO%\tools\win\copy_dlls.py" "%GTK3_WIN%\bin" "%O%" "%O%\mkd_launcher.exe" "%PL%\libpixbufloader-png.dll" "%PL%\libpixbufloader-jpeg.dll" "%PL%\libpixbufloader-ico.dll" "%PL%\pixbufloader_svg.dll" || exit /b 1
copy /y "%GTK3_WIN%\bin\gspawn-win64-helper.exe" "%O%\" >nul
copy /y "%GTK3_WIN%\bin\gspawn-win64-helper-console.exe" "%O%\" >nul
xcopy /e /i /q /y "%GTK3_WIN%\share\icons\Adwaita" "%O%\share\icons\Adwaita" >nul
xcopy /e /i /q /y "%GTK3_WIN%\share\icons\hicolor" "%O%\share\icons\hicolor" >nul
if not exist "%O%\share\glib-2.0\schemas" mkdir "%O%\share\glib-2.0\schemas"
copy /y "%GTK3_WIN%\share\glib-2.0\schemas\org.gtk.Settings.*.gschema.xml" "%O%\share\glib-2.0\schemas\" >nul
"%GTK3_WIN%\bin\glib-compile-schemas.exe" "%O%\share\glib-2.0\schemas"
echo built %O%\mkd_launcher.exe
