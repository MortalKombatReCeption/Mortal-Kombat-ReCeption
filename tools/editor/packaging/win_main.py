"""D3KOMP Editor entry point for the frozen Windows build (PyInstaller).

The editor's tools are NOT frozen: they are shipped as plain .py files (tools/editor, mkda, ssf, gc, mka
under the bundle folder) because they find their data files next to themselves (__file__). This stub
only runs app/mkd_editor.py from there with the bundled Python, PySide6, numpy, PyOpenGL and Pillow.
"""
import os
import runpy
import sys

base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.argv[0])))
app = os.path.join(base, "tools", "editor", "app", "mkd_editor.py")
exe_dir = os.path.dirname(os.path.abspath(sys.executable))
# the game folder: next to the .exe (like the Linux AppImage), unless MKD_DATA_DIR says otherwise
if not os.environ.get("MKD_DATA_DIR") and os.path.isdir(os.path.join(exe_dir, "orig", "mkd")):
    os.environ["MKD_DATA_DIR"] = exe_dir
sys.path.insert(0, os.path.dirname(app))
sys.argv[0] = app
runpy.run_path(app, run_name="__main__")
