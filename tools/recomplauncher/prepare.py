#!/usr/bin/env python3
"""RecompLauncher setup step: put the player's MK: Deception Xbox disc into <data>/orig/mkd.

    prepare.py [--game=<disc image (.iso / .xiso) or extracted disc folder>] [--data=<data folder>]

Started without a window by RecompLauncher's Easy Setup (recomplauncher.json "prepare"), through the
Windows starter ("Mortal Kombat ReCeption.exe --prepare ...") or the AppImage ("--prepare ..."). The
data folder is --data, else $RECOMPLAUNCHER_DATA, else $MKD_DATA_DIR, else the current folder; the
game reads orig/mkd, save/ and mods/ there (the same layout the launcher's Extract button makes).

Prints "progress <0..1> <text>" lines; a disc that isn't MK: Deception (USA/PAL Xbox) is refused with
"wrong-input game <reason>" and exit code 2. When the disc is already there (same source, or no
--game given), it prints "progress 1 Already built" and exits with 0, so a new release doesn't ask
for the disc again. Nothing but <data>/orig/mkd (and <data>/mods, <data>/save) is written.
"""
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "importer"))

TITLE_ID = 0x4D570019           # MK: Deception's Xbox title id (XBE certificate +8)
MARKER = ".recomplauncher_source"


def say(p, text):
    print("progress %.3f %s" % (p, text), flush=True)


def refuse(reason):
    print("wrong-input game " + reason, flush=True)
    sys.exit(2)


def xbe_title(data):
    """(title id, title name) of an XBE given as bytes, or None."""
    if len(data) < 0x200 or data[:4] != b"XBEH":
        return None
    base, cert = struct.unpack_from("<I", data, 0x104)[0], struct.unpack_from("<I", data, 0x118)[0]
    o = cert - base
    if o < 0 or o + 0xC + 80 > len(data):
        return None
    name = data[o + 0xC:o + 0xC + 80].decode("utf-16-le", "replace").split("\0")[0]
    return struct.unpack_from("<I", data, o + 8)[0], name


def check_xbe(data):
    t = xbe_title(data)
    if t is None:
        refuse("Its default.xbe isn't an Xbox program. Choose your Mortal Kombat: Deception Xbox disc image.")
    if t[0] != TITLE_ID:
        refuse("That disc is \"%s\" (title id %08X), not Mortal Kombat: Deception for the Xbox." % (t[1], t[0]))


def source_id(game):
    st = os.stat(game)
    return "%s|%d|%d" % (os.path.abspath(game), st.st_size if os.path.isfile(game) else 0, int(st.st_mtime))


def installed(dst):
    x = os.path.join(dst, "default.xbe")
    if not os.path.isfile(x):
        return False
    with open(x, "rb") as f:
        t = xbe_title(f.read(0x10000))
    return t is not None and t[0] == TITLE_ID and os.path.isdir(os.path.join(dst, "art"))


def from_image(game, tmp):
    import xiso
    try:
        x = xiso.XisoReader(game)
    except (ValueError, OSError) as e:
        refuse("It isn't an Xbox disc image (%s). Choose your Mortal Kombat: Deception .iso." % e)
    with x:
        entries = list(x.walk())
        files = [e for e in entries if not e[1]]
        xbe = [e for e in files if e[0].lower() == "default.xbe"]
        if not xbe:
            refuse("There is no default.xbe on that disc image.")
        x.f.seek(x.part_base + xbe[0][2] * xiso.SECTOR)
        check_xbe(x.f.read(min(xbe[0][3], 0x10000)))
        total, done = max(1, sum(e[3] for e in files)), 0
        for rel, is_dir, _, _ in entries:
            if is_dir:
                os.makedirs(os.path.join(tmp, rel), exist_ok=True)
        last = -1
        for rel, _, sec, size in files:
            d = os.path.join(tmp, rel)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            x.f.seek(x.part_base + sec * xiso.SECTOR)
            with open(d, "wb") as o:
                rem = size
                while rem > 0:
                    b = x.f.read(min(rem, 1 << 22))
                    if not b:
                        break
                    o.write(b)
                    rem -= len(b)
                    done += len(b)
                    pct = done * 100 // total
                    if pct != last:
                        last = pct
                        say(0.05 + 0.9 * done / total, "Unpacking your disc (%d%%)" % pct)


def from_folder(game, tmp):
    src = game
    if not os.path.isfile(os.path.join(src, "default.xbe")):        # the folder above an extracted disc
        subs = [os.path.join(game, d) for d in sorted(os.listdir(game)) if os.path.isfile(os.path.join(game, d, "default.xbe"))]
        if len(subs) != 1:
            refuse("That folder has no default.xbe. Choose your extracted Mortal Kombat: Deception disc folder.")
        src = subs[0]
    with open(os.path.join(src, "default.xbe"), "rb") as f:
        check_xbe(f.read(0x10000))
    files = [os.path.join(dp, n) for dp, _, fs in os.walk(src) for n in fs]
    total, done, last = max(1, sum(os.path.getsize(p) for p in files)), 0, -1
    for p in files:
        d = os.path.join(tmp, os.path.relpath(p, src))
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copyfile(p, d)
        done += os.path.getsize(p)
        if done * 100 // total != last:
            last = done * 100 // total
            say(0.05 + 0.9 * done / total, "Copying your disc files (%d%%)" % last)


def guides(data):
    """mods/ with the modding guides (the AppImage and the Windows package keep them in the release)."""
    os.makedirs(os.path.join(data, "mods"), exist_ok=True)
    os.makedirs(os.path.join(data, "save"), exist_ok=True)
    root = os.path.normpath(os.path.join(HERE, "..", ".."))       # AppImage usr/share/mkd, Windows runtime
    for name in ("MODDING.md", "CUSTOM_MOVES.md"):
        dst = os.path.join(data, "mods", name)
        if os.path.exists(dst):
            continue
        for c in (os.path.join(root, name), os.path.join(root, "..", "mods", name), os.path.join(root, "mods", name)):
            if os.path.isfile(c):
                shutil.copyfile(c, dst)
                break


def main(argv):
    game, data = None, None
    for a in argv:
        if a.startswith("--game="):
            game = a[7:] or None
        elif a.startswith("--data="):
            data = a[7:] or None
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            print("unknown argument: " + a)
            return 1
    data = os.path.abspath(data or os.environ.get("RECOMPLAUNCHER_DATA") or os.environ.get("MKD_DATA_DIR") or ".")
    dst = os.path.join(data, "orig", "mkd")
    tmp = dst + ".partial"
    if os.path.isdir(tmp):                       # left over from a run that was stopped
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(data, exist_ok=True)
    guides(data)
    say(0.01, "Checking your disc")
    mark = os.path.join(dst, MARKER)
    if game is None or not os.path.exists(game):
        if installed(dst):
            say(1, "Already built")
            return 0
        print("Your Mortal Kombat: Deception disc is needed once: choose it in Easy Setup and press Set Up again.")
        return 1
    if installed(dst) and os.path.isfile(mark) and open(mark, encoding="utf-8").read() == source_id(game):
        say(1, "Already built")
        return 0
    os.makedirs(tmp)
    try:
        if os.path.isdir(game):
            from_folder(game, tmp)
        else:
            from_image(game, tmp)
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        print("Could not write the game files to %s: %s. The disc needs about 1.6 GB free." % (dst, e.strerror or e))
        return 1
    if not installed(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
        refuse("The disc was unpacked but the game's art folder is missing. Is the image complete?")
    say(0.97, "Putting the game files in place")
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    os.replace(tmp, dst)
    with open(mark, "w", encoding="utf-8") as f:       # written last: a stopped run never looks finished
        f.write(source_id(game))
    say(1, "Your disc is ready")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
