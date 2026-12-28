#!/usr/bin/env python3
"""Words for style labels, put together from the letters of Deception's own labels (style_<x>.sec, one 256x32
texture): green for hand-to-hand styles, silver for weapons.

write(xart, sec, "TEXT", name, weapon) -> (label section, width). Letters that exist only in green are turned
silver. Where Deception has a label with the same text, that picture is used as it is."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import khameleon as kh  # noqa: E402

# labels whose picture falls apart into exactly the letters of the text (texture name -> text)
GREEN = {n: n for n in ("SUMO", "ESCRIMA", "FAN_ZI", "HAPKIDO", "KENPO", "LEOPARD", "MI_ZONG", "MONKEY", "SHAOLIN_FIST",
                        "SHORIN_RYU", "SNAKE", "KICKBOXING", "THORAXE", "DRAGON", "BA_SHAN_FAN", "EAGLE_CLAW",
                        "FU_JOW_PAI", "PAO_CHUI", "TAE_KWON_DO", "WING_CHUN", "XING_YI", "ZI_RAN_MEN")}
SILVER = {n: n for n in ("AXE", "BLADES", "BROADSWORD", "DRAGON_TEETH", "IRON_CLUB", "KATANA", "KORI_BLADE", "KRISS",
                         "KWAN_DO", "NAGINATA", "NUNCHAKU", "SAI", "WAR_HAMMER", "YARI", "TONFA")}
SILVER["KANG_SWORD"] = "QUADSPADE"
SAME = {"PAO CHUI": "PAO_CHUI", "ZI RAN MEN": "ZI_RAN_MEN", "MONKEY": "MONKEY", "MIT ZU": "MIT_ZU", "MI TZU": "MIT_ZU",
        "JUDO": "JUDO", "KENPO": "KENPO", "HUA CHUAN": "HUA_CHUAN", "DRAGON": "DRAGON", "YING YEUNG": "YING_YEUNG",
        "MOI FAH": "MOIFAH", "KUO SHOU": "KUO_SHOU", "FU JOW PAI": "FU_JOW_PAI", "BA SHAN FAN": "BA_SHAN_FAN"}
WHERE = {"AXE": ("ermac", 13), "BA_SHAN_FAN": ("hotaru", 10), "BLADES": ("baraka", 12), "BROADSWORD": ("mkda_kunglao", 11),
         "DRAGON": ("subzero", 10), "DRAGON_TEETH": ("kira", 12), "EAGLE_CLAW": ("mkda_kitana", 9),
         "ESCRIMA": ("dairou", 10), "FAN_ZI": ("jade", 8), "FU_JOW_PAI": ("mkda_frost", 7), "HAPKIDO": ("freak", 8),
         "HUA_CHUAN": ("ermac", 9), "IRON_CLUB": ("mkda_drahmin", 7), "JUDO": ("kenshi", 10), "KANG_SWORD": ("kangtomb", 3),
         "KATANA": ("kenshi", 12), "KENPO": ("kira", 10), "KICKBOXING": ("kobra", 10), "KORI_BLADE": ("subzero", 12),
         "KRISS": ("ashrah", 12), "KUO_SHOU": ("jade", 10), "KWAN_DO": ("sindel", 12), "LEOPARD": ("cassius", 10),
         "MIT_ZU": ("noobsmoke", 11), "MI_ZONG": ("limei", 10), "MOIFAH": ("freak", 10), "MONKEY": ("noob", 7),
         "NAGINATA": ("hotaru", 12), "NUNCHAKU": ("liukang", 12), "PAO_CHUI": ("liukang", 10), "SAI": ("mileena", 12),
         "SHAOLIN_FIST": ("mkda_kunglao", 9), "SHORIN_RYU": ("kobra", 8), "SNAKE": ("mkda_shang", 7),
         "SUMO": ("boraicho", 10), "TAE_KWON_DO": ("mkda_sonya", 9), "THORAXE": ("beetlelair", 4), "TONFA": ("mkda_jax", 11),
         "VALTUDO": ("nightwolf", 8), "WAR_HAMMER": ("skytemple", 4), "WING_CHUN": ("dairou", 8), "XING_YI": ("kira", 8),
         "YARI": ("smoke", 10), "YING_YEUNG": ("mileena", 8), "ZI_RAN_MEN": ("tanya", 8)}   # label -> file, section
_A = {}


def atlas(xart):
    """({char: letter} green, {char: letter} silver)"""
    if not _A:
        L = {n: (f + '.ssf', k) for n, (f, k) in WHERE.items()}
        for col, src in (("g", GREEN), ("s", SILVER)):
            A = _A[col] = {}
            for n, text in src.items():
                t = [c for c in text if c.isalnum()]
                g = kh.letters(kh.label_image(xart, *L[n]))
                if len(g) != len(t):
                    continue
                for ch, x in zip(t, g):
                    A.setdefault(ch, x)
        _A["g"].setdefault("V", kh.letters(kh.label_image(xart, *L["VALTUDO"]))[0])
        for ch, (x0, x1, pix) in _A["g"].items():
            if ch not in _A["s"]:
                _A["s"][ch] = (x0, x1, {q: (min(255, int(c[1] * 1.02)),) * 3 + (c[3],) for q, c in pix.items()})
    return _A["g"], _A["s"]


def write(xart, sec, text, name, weapon=False):
    same = SAME.get(text)
    if same and not weapon:
        f, k = WHERE[same]
        im = kh.label_image(xart, f + '.ssf', k)
        px, (W, H) = im.load(), im.size
        xs = [x for x in range(W) for y in range(H) if px[x, y][3]]
        x0 = min(xs)
        word = [(x0, max(xs), {(x - x0, y): px[x, y] for x in range(W) for y in range(H) if px[x, y][3]})]
    else:
        A = atlas(xart)[1 if weapon else 0]
        word = [A[c] if c in A else (0, 5 if c == " " else 2, {}) for c in text.upper()]
    s = kh.write_label(sec, word, name)
    return s, min(kh.LABEL_W[0], 256)


if __name__ == "__main__":
    for a in atlas(sys.argv[1]):
        print(len(a), "".join(sorted(a)))
