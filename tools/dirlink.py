"""Folder links for the tools' work folders (importer, Kreate-A-Fighter), on Linux and Windows.

link_dir(target, link): Linux = symlink; Windows = directory junction (works without admin rights or developer mode,
unlike a symlink there).
clear_work(path): delete a work folder made with link_dir inside it. Links are removed AS LINKS first, so nothing they
point at (the game files in orig) can ever be deleted through them.
"""
import os
import shutil
import sys


def link_dir(target, link):
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(os.path.abspath(target), os.path.abspath(link))
    else:
        os.symlink(target, link)


def _is_link(p):
    if os.path.islink(p):
        return True
    isj = getattr(os.path, "isjunction", None)          # Python 3.12+
    if isj and isj(p):
        return True
    if sys.platform == "win32":
        try:
            st = os.lstat(p)
            return bool(getattr(st, "st_reparse_tag", 0))
        except OSError:
            return False
    return False


def _unlink(p):
    if sys.platform == "win32" and os.path.isdir(p):
        os.rmdir(p)          # removes a junction / directory symlink itself, never its target's contents
    else:
        os.unlink(p)


def clear_work(path):
    if not os.path.lexists(path):
        return
    for root, dirs, files in os.walk(path, topdown=True, followlinks=False):
        for d in list(dirs):
            p = os.path.join(root, d)
            if _is_link(p):
                _unlink(p)
                dirs.remove(d)
    shutil.rmtree(path, ignore_errors=True)
