#!/usr/bin/env python3
"""A new fighter made from scratch: no copied character.

The game needs a skeleton, animations and script modules that fit together, so a new fighter still
starts from a fighter pack. With the Kreate-a-Fighter library installed (mod mka_kreate, importer: MK: Armageddon
Xbox) that is a neutral fighter that is nobody (tools/mka/cap_fighter.py: own stance and attacks, one style, two
free style places). Without it: the disc's own Deadly Alliance version of Johnny Cage (male body) or Sonya
(female body), which have no special moves, no fatality, no portraits, no select-screen name and no
win call. Everything of the base character is then taken out or replaced:
  - name                 the user's
  - body                 the user's model (OBJ / glTF), auto-rigged on the base skeleton (autorig.py),
                         both costumes; without a model the base body stays as a stand-in
  - fighting styles      three styles chosen from any fighter (fighter_mod.EditMod.replace_style); a style
                         from a mod makes the new fighter need that mod
  - special moves        none (the move list's SPECIAL page is emptied); add them in the Moves tab
  - voice                the voice lines of a chosen fighter (audio.EditAudio.take_voices)
  - pictures             a "?" grid square and an empty preview until the user gives their own
  - name call            none (Audio tab)

usage: new_fighter.py <game> <mod id> <NAME> male|female [--model <file>] [--style <fighter>:<slot>]x3
                      [--voice <fighter>]
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("mkda", "ssf", "mka", "gc"):
    sys.path.insert(0, os.path.join(HERE, "..", sub))
sys.path.insert(0, HERE)

import fighters       # noqa: E402
import fighter_mod    # noqa: E402

BASES = {"male": 34, "female": 35}       # Johnny Cage / Sonya, the disc's MKDA versions


class NewFighterError(Exception):
    pass


def placeholder_pictures(name):
    """(head png, body png) paths: a dark grid square with "?", an empty preview"""
    from PIL import Image, ImageDraw, ImageFont
    d = tempfile.mkdtemp(prefix="mkd_newfighter_")
    head = Image.new("RGB", (124, 92), (34, 34, 40))
    dr = ImageDraw.Draw(head)
    try:
        font = ImageFont.load_default(size=64)
    except TypeError:                                       # Pillow < 10.1: small font, scaled
        font = None
    if font:
        dr.text((62, 46), "?", fill=(200, 200, 210), font=font, anchor="mm")
    else:
        small = Image.new("RGB", (16, 16), (34, 34, 40))
        ImageDraw.Draw(small).text((5, 2), "?", fill=(200, 200, 210))
        head = small.resize((124, 92), Image.NEAREST)
    hp, bp = os.path.join(d, "head.png"), os.path.join(d, "body.png")
    head.save(hp)
    Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(bp)
    return hp, bp


def clear_specials(m_edit, log=print):
    """empty the SPECIAL MOVES page (category 3) of the move list in both costumes"""
    for path, secs in ((m_edit.main, m_edit.sections), (m_edit.alt, m_edit.alt_sections)):
        if not path:
            continue
        d = open(path, "rb").read()
        mk, m = fighter_mod.main_module(d, secs, m_edit.module)
        pi, ml = fighter_mod.movelist(m)
        if pi and any(e[0] == 3 for e in ml):
            fighter_mod.set_movelist(m, pi, [e for e in ml if e[0] != 3])
            import mkd_model
            open(path, "wb").write(mkd_model.rebuild_ssf(d, {mk: m.build()}))
            log("%s: special-move list emptied" % os.path.basename(path))


def create(game, mod_id, name, body="male", model=None, styles=(), voice=None, log=print, sidekick_model=None):
    """styles = [(donor Fighter, donor slot 1-3) or None] x 3, voice = Fighter or None,
    sidekick_model = a second character's model (two characters in one fighter, sidekick.py)"""
    if sidekick_model and not model:
        raise NewFighterError("a sidekick fighter needs the first character's model too")
    if body not in BASES:
        raise NewFighterError("body must be male or female")
    base = fighters.neutral_fighter(game, body)
    log("base: " + ("neutral %s fighter (Kreate-a-Fighter library)" % body if base else
                    "the disc's plain %s body (import MK: Armageddon for a neutral one)" % body))
    base = base or fighters.disc_fighter(game, BASES[body])
    mdir = fighter_mod.copy_fighter(game, base, mod_id, name, log=log)
    try:
        m = fighter_mod.EditMod(game, mod_id)
        # the copy is a character of its own, not "a copy of Cage"
        m.roster.head = ["; made from scratch by the MKD character editor (%s body base)" % body]
        m.roster.save()
        import build
        build.write_mod_details(game, mod_id, name=name.title(), version="0.1", author="",
                                description="New fighter %s made from scratch with the D3KOMP Editor." % name.upper())
        import json
        info = json.load(open(os.path.join(mdir, "editor.json")))
        info["from_scratch"] = {"body": body}
        info.pop("copied_from", None)
        json.dump(info, open(os.path.join(mdir, "editor.json"), "w"), indent=1)
        clear_specials(m, log)
        # body model
        if model:
            import autorig
            for p in (m.main, m.alt):
                if p:
                    tmp = p + ".rig.ssf"
                    autorig.build(model, p, tmp, log=log)
                    os.replace(tmp, p)
            log("body: %s rigged onto the %s skeleton" % (os.path.basename(model), body))
        # styles
        for slot, st in enumerate(styles, 1):
            if st:
                donor, dslot = st
                m = fighter_mod.EditMod(game, mod_id)
                m.replace_style(slot, donor, dslot, log=log)
        # voice
        if voice is not None:
            import audio
            a = audio.EditAudio(game, mod_id)
            a.take_voices(voice, log, save=True)
            reqs = fighter_mod.EditMod(game, mod_id).requires()
            for q in voice.requires:
                if q not in reqs:
                    reqs.append(q)
            fighter_mod.EditMod(game, mod_id).set_requires(reqs)
        if sidekick_model:
            import sidekick
            sidekick.make(game, mod_id, model, sidekick_model, log=log)
        # pictures
        import pictures
        hp, bp = placeholder_pictures(name)
        P = pictures.Pictures(game, mod_id)
        P.set("head", hp, log=log)
        P.set("body", bp, log=log)
    except Exception:
        log("failed: mods/%s is left as it is so you can look at it" % mod_id)
        raise
    log("made mods/%s: %s, a new fighter of its own" % (mod_id, name.upper()))
    return mdir


def main(a):
    if len(a) < 4:
        print(__doc__)
        return 1
    game, mid, name, body = a[:4]
    model, styles, voice = None, [], None
    i = 4
    while i < len(a):
        if a[i] == "--model":
            model = a[i + 1]
        elif a[i] == "--style":
            fn, sl = a[i + 1].rsplit(":", 1)
            styles.append((fighter_mod.find_fighter(game, fn), int(sl)))
        elif a[i] == "--voice":
            voice = fighter_mod.find_fighter(game, a[i + 1])
        i += 2
    create(game, mid, name, body, model, styles, voice)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
