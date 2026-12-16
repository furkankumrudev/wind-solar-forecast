"""Subset the Literata variable fonts to the characters of the site (docs/SITE_DESIGN.md).

Writes src/site/fonts/literata-roman.woff2 and literata-italic.woff2 from the upstream files of
Literata 3.103 (SIL Open Font License 1.1, no reserved font name), downloaded from
https://github.com/google/fonts/tree/main/ofl/literata (commit 4e5f06d):

    Literata[opsz,wght].ttf         sha256 b41138c9373112f32abb589cc22e8674b06ed4048b0c513be922bdd26f274440
    Literata-Italic[opsz,wght].ttf  sha256 d483dfaeba9cbf4ce71d32a52ee65df82f7e35b15fff8d1011cdb242d1fcd465

Run once, not by the site build: python -m src.site.subset_fonts DIR_WITH_THE_TTF_FILES
Needs fontTools (a dependency of matplotlib) and brotli (for WOFF2; not a project dependency).
The optical-size axis is kept whole (7-72); the weight axis is cut to 400-600 in the roman
(text 400, headline 560) and fixed at 400 in the italic (symbols and status labels).
"""

from __future__ import annotations

import hashlib
import io
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

FONT_DIR = Path(__file__).resolve().parent / "fonts"
# upstream file -> (output, sha256 of the upstream file, weight range or fixed weight)
SOURCES: dict[str, tuple[str, str, tuple[int, int] | int]] = {
    "Literata[opsz,wght].ttf": (
        "literata-roman.woff2",
        "b41138c9373112f32abb589cc22e8674b06ed4048b0c513be922bdd26f274440", (400, 600)),
    "Literata-Italic[opsz,wght].ttf": (
        "literata-italic.woff2",
        "d483dfaeba9cbf4ce71d32a52ee65df82f7e35b15fff8d1011cdb242d1fcd465", 400),
}

# Latin, Latin-1, Turkish (Ğğ İı Şş), combining marks (τ̂ is τ + U+0302), lowercase Greek,
# spacing circumflex, spaces, dashes, quotes, ellipsis, prime, minus, ≈ ≠ ≤ ≥.
UNICODES = [
    *range(0x20, 0x7F), *range(0xA0, 0x100),
    0x11E, 0x11F, 0x130, 0x131, 0x15E, 0x15F,
    *range(0x300, 0x309), 0x2C6, *range(0x3B1, 0x3CA),
    0x2009, 0x200A, 0x2011, *range(0x2012, 0x2016), *range(0x2018, 0x2020), 0x2022, 0x2026,
    0x2032, 0x2033, 0x2044, 0x2212, 0x2248, 0x2260, 0x2264, 0x2265,
]
# fractions and figure styles stay; small capitals, stylistic sets and the like go
FEATURES = ["kern", "mark", "mkmk", "liga", "calt", "ccmp", "locl", "rvrn", "case", "cpsp",
            "tnum", "lnum", "pnum", "onum", "frac", "numr", "dnom", "sups", "subs", "sinf",
            "zero"]


def subset_one(src: Path, out: Path, weight: tuple[int, int] | int) -> None:
    cut = instancer.instantiateVariableFont(TTFont(src), {"wght": weight})
    buf = io.BytesIO()
    cut.save(buf)  # reloaded: the subsetter fails on the lazily loaded tables of the instancer
    buf.seek(0)
    font = TTFont(buf)
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = FEATURES
    options.name_IDs = ["*"]  # keeps the copyright and licence entries (OFL)
    options.name_languages = [0x409]
    options.notdef_outline = True
    sub = subset.Subsetter(options)
    sub.populate(unicodes=UNICODES)
    sub.subset(font)
    font.flavor = "woff2"
    font.save(out)


def main() -> None:
    src_dir = Path(sys.argv[1])
    FONT_DIR.mkdir(exist_ok=True)
    for name, (out, sha, weight) in SOURCES.items():
        data = (src_dir / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError(f"{name}: not the upstream file this script was written for")
        subset_one(src_dir / name, FONT_DIR / out, weight)
        print(f"{out}: {(FONT_DIR / out).stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
