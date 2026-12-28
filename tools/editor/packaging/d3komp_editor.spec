# PyInstaller spec for the Windows build of the D3KOMP Editor (run build_editor_windows.bat on Windows).
# One folder: dist\D3KOMP Editor\D3KOMP-Editor.exe + _internal\ (Python, Qt, tools\...).
import ast, os, sys
from PyInstaller.utils.hooks import collect_submodules

HERE = os.path.dirname(os.path.abspath(SPEC))
TOOLS = os.path.abspath(os.path.join(HERE, "..", ".."))
SUBS = ("editor", "mkda", "ssf", "gc", "mka")

# the tools run from plain files, so PyInstaller doesn't see their imports: collect the standard-library
# modules they use, and keep the tools' own modules out of the frozen archive
std, own = set(), set()
for sub in SUBS:
    for dp, dn, fn in os.walk(os.path.join(TOOLS, sub)):
        dn[:] = [d for d in dn if d not in ("__pycache__", "packaging")]
        for n in fn:
            if not n.endswith(".py"):
                continue
            own.add(n[:-3])
            try:
                tree = ast.parse(open(os.path.join(dp, n), encoding="utf-8", errors="replace").read())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                        [node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level else []
                for m in names:
                    if m.split(".")[0] in sys.stdlib_module_names:
                        std.add(m)
std -= {"tkinter", "turtle", "idlelib"}

datas = []
for sub in SUBS:
    for dp, dn, fn in os.walk(os.path.join(TOOLS, sub)):
        dn[:] = [d for d in dn if d not in ("__pycache__", "packaging")]
        rel = os.path.relpath(dp, TOOLS)
        for n in fn:
            if not n.endswith((".pyc", ".pkl")):
                datas.append((os.path.join(dp, n), os.path.join("tools", rel)))

a = Analysis([os.path.join(HERE, "win_main.py")],
             datas=datas,
             hiddenimports=sorted(std) + collect_submodules("OpenGL") + ["numpy", "PIL.Image", "PIL.PngImagePlugin",
                            "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtOpenGL",
                            "PySide6.QtOpenGLWidgets"],
             excludes=sorted(own - {"win_main"}) + ["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtQml",
                                                    "PySide6.QtQuick", "PySide6.Qt3DCore"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="D3KOMP-Editor", console=False,
          icon=os.path.join(HERE, "d3komp_editor.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="D3KOMP Editor")
