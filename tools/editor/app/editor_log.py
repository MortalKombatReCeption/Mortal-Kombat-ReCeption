"""Every editor job's output and errors go to <game>/bugreports/editor_log.txt (pop-ups show only the last lines),
so a failed import can be sent along with its whole log. Kept under 2 MB (older half dropped)."""
import os
import time
import traceback


def write(game, title, lines, error=None):
    try:
        d = os.path.join(game, "bugreports")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "editor_log.txt")
        if os.path.exists(p) and os.path.getsize(p) > 2 << 20:
            keep = open(p, encoding="utf-8", errors="replace").read()[-(1 << 20):]
            open(p, "w", encoding="utf-8").write(keep)
        with open(p, "a", encoding="utf-8") as f:
            f.write("\n==== %s  %s%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), title, "  FAILED" if error else ""))
            f.write("\n".join(str(x) for x in lines) + "\n")
            if error is not None:
                f.write("ERROR: %s\n" % error)
                f.write("".join(traceback.format_exception(type(error), error, error.__traceback__)))
        return p
    except OSError:
        return None
