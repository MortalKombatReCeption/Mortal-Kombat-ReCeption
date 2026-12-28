"""Dark look for the editors on Windows (character editor and arena editor).

Linux desktops give Qt their own (often dark) theme; on Windows Qt draws light grey widgets unless told otherwise,
so there the apps use the Fusion style with a dark palette and ask for a dark title bar. MKD_DARK=1 turns it on on
any system (also for tests on Linux), MKD_DARK=0 turns it off.
"""
import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets


def wanted():
    v = os.environ.get("MKD_DARK")
    if v is not None:
        return v not in ("0", "", "no", "off")
    return sys.platform == "win32"


def apply(app):
    if not wanted():
        return False
    app.setStyle(QtWidgets.QStyleFactory.create("Fusion"))
    try:                                            # Qt 6.8+: dark window frame / title bar on Windows 10 / 11
        app.styleHints().setColorScheme(QtCore.Qt.ColorScheme.Dark)
    except AttributeError:
        pass
    C, R = QtGui.QColor, QtGui.QPalette.ColorRole
    p = QtGui.QPalette()
    base, window, text, dim = C(30, 30, 32), C(45, 45, 48), C(225, 225, 225), C(128, 128, 128)
    accent = C(170, 40, 160)                        # the launcher's purple
    for role, col in ((R.Window, window), (R.WindowText, text), (R.Base, base), (R.AlternateBase, C(38, 38, 41)),
                      (R.ToolTipBase, C(60, 60, 64)), (R.ToolTipText, text), (R.PlaceholderText, dim),
                      (R.Text, text), (R.Button, C(55, 55, 59)), (R.ButtonText, text), (R.BrightText, C(255, 90, 90)),
                      (R.Light, C(75, 75, 80)), (R.Midlight, C(62, 62, 66)), (R.Mid, C(40, 40, 43)),
                      (R.Dark, C(22, 22, 24)), (R.Shadow, C(10, 10, 10)), (R.Highlight, accent),
                      (R.HighlightedText, C(255, 255, 255)), (R.Link, C(120, 170, 255)), (R.LinkVisited, C(190, 140, 255))):
        p.setColor(role, col)
    G = QtGui.QPalette.ColorGroup.Disabled
    for role in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(G, role, dim)
    p.setColor(G, R.Base, C(38, 38, 41))
    p.setColor(G, R.Button, C(48, 48, 51))
    p.setColor(G, R.Highlight, C(80, 80, 84))
    app.setPalette(p)
    app.setStyleSheet("QToolTip { color: #e1e1e1; background-color: #3c3c40; border: 1px solid #555; }")
    return True
