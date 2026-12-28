"""Start a mod tool's window on Windows (called by the starters in src/win_starter: pythonw.exe win_start.py <name>).

pythonw.exe has no console: sys.stdout / sys.stderr are None, so output and errors would vanish (and a write to
them crashes the program). This sends both to <game>/bugreports/<name>_log.txt and shows any startup error in a
message box, then runs the tool as __main__.
"""
import os
import runpy
import sys
import time
import traceback

TOOLS = {"editor": ("editor", "app", "mkd_editor.py"), "arena": ("arena", "app", "mkd_arena_editor.py")}


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    here = os.path.dirname(os.path.abspath(__file__))
    game = os.environ.get("MKD_DATA_DIR") or os.getcwd()
    log_dir = os.path.join(game, "bugreports")
    try:
        os.makedirs(log_dir, exist_ok=True)
        log = open(os.path.join(log_dir, "%s_log.txt" % (name or "tool")), "a", encoding="utf-8", buffering=1)
    except OSError:
        log = open(os.devnull, "w")
    if sys.stdout is None or not hasattr(sys.stdout, "write"):
        sys.stdout = log
    if sys.stderr is None or not hasattr(sys.stderr, "write"):
        sys.stderr = log
    print("==== %s started %s" % (name, time.ctime()), file=log)
    try:
        import faulthandler
        faulthandler.enable(file=log)            # native crashes (Qt, OpenGL driver) also leave a trace
    except Exception:
        pass
    if name not in TOOLS:
        raise SystemExit("usage: win_start.py %s" % "|".join(TOOLS))
    script = os.path.join(here, *TOOLS[name])
    sys.argv = [script] + sys.argv[2:]
    sys.path.insert(0, os.path.dirname(script))
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit:
        raise
    except BaseException:
        text = traceback.format_exc()
        print(text, file=log)
        log.flush()
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "%s could not start:\n\n%s\n(also in bugreports\\%s_log.txt)"
                                             % (name, text[-1500:], name), "Mortal Kombat: ReCeption", 0x10)
        except Exception:
            pass
        raise SystemExit(1)


if __name__ == "__main__":
    main()
