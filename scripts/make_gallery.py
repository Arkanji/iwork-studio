"""Build the pictures in gallery/ from synthetic data.

    uv run python scripts/make_gallery.py build SLIDES_DIR [name ...]   # a Mac with Keynote and a GUI session
    uv run python scripts/make_gallery.py compose SLIDES_DIR            # anywhere, from the slides built above

`build` makes each deck and exports its slides to SLIDES_DIR/<name>/. Keynote's windows open and
close while it runs, so don't run it on a Mac someone is using. `compose` lays the slides out as
the pictures the gallery shows; a picture whose slides are missing is left as it is.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PIL import Image
from probe_design_kits import AR, EN

GALLERY = Path(__file__).resolve().parents[1] / "gallery"
DECKS = {"manuscript-en": EN, "ledger-en": EN, "console-en": EN, "launch-en": EN, "diwan-en": EN, "diwan-ar": AR, "majlis-ar": AR}
# A deck with no kit, and the same file after one keynote_apply_design call.
RESTYLE_KIT = "ledger"
RESTYLE = [{k: v for k, v in s.items() if k in ("title", "body", "table")} for s in (EN[0], EN[4], EN[6])]

SHEET = (1, 2, 3, 4, 6, 9)  # cover, section, statement, number, chart, closing
# picture → (columns, [(deck, slide), …])
PICTURES = {
    "overview": (3, [(d, 1) for d in ("manuscript-en", "ledger-en", "console-en", "launch-en", "diwan-ar", "majlis-ar")]),
    **{d.split("-")[0]: (2, [(d, n) for n in SHEET])
       for d in ("manuscript-en", "ledger-en", "console-en", "launch-en", "diwan-ar", "majlis-ar")},
    "mirror": (2, [("diwan-en", 1), ("diwan-ar", 1), ("diwan-en", 4), ("diwan-ar", 4)]),
    "tables": (2, [("console-en", 7), ("diwan-ar", 7)]),
    "restyle": (2, [(d, n) for n in (1, 2) for d in ("restyle-before", "restyle-after")]),
}
WIDTH, GAP = 660, 14


def _slides(folder: Path) -> list[Path]:
    return sorted(p for p in folder.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))


def compose(slides_dir: Path, out: Path = GALLERY) -> list[str]:
    """Write each picture whose slides are all there; return their names."""
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for name, (cols, cells) in PICTURES.items():
        have = {d: _slides(slides_dir / d) for d, _ in cells}
        if any(len(have[d]) < n for d, n in cells):
            print(f"left as it is: {name} (slides missing)")
            continue
        with Image.open(have[cells[0][0]][0]) as im:  # Apple's own themes can be 4:3
            height = round(WIDTH * im.height / im.width)
        rows = -(-len(cells) // cols)
        sheet = Image.new("RGBA", (cols * WIDTH + (cols - 1) * GAP, rows * height + (rows - 1) * GAP), (0, 0, 0, 0))
        rtl = all(d.endswith("-ar") for d, _ in cells)  # an Arabic deck's sheet reads from the right
        for i, (d, n) in enumerate(cells):
            col = cols - 1 - i % cols if rtl else i % cols
            with Image.open(have[d][n - 1]) as im:
                cell = im.convert("RGB").resize((WIDTH, height), Image.Resampling.LANCZOS)
            sheet.paste(cell, (col * (WIDTH + GAP), i // cols * (height + GAP)))
        sheet.save(out / f"{name}.webp", quality=88, method=6)
        made.append(name)
    return made


def build(slides_dir: Path, wanted: list[str]) -> None:
    from iwork_studio import design, exporter, keynote_deck

    unknown = set(wanted) - {*DECKS, "restyle"}
    if unknown:
        raise SystemExit(f"unknown: {sorted(unknown)}; choose from {[*DECKS, 'restyle']}")
    slides_dir.mkdir(parents=True, exist_ok=True)

    def export(deck: Path, name: str) -> None:
        shutil.rmtree(slides_dir / name, ignore_errors=True)
        exporter.export(deck, "images", slides_dir / name)

    for name in wanted or [*DECKS, "restyle"]:
        deck = slides_dir / f"{name}.key"
        deck.unlink(missing_ok=True)
        if name == "restyle":
            keynote_deck.build_deck(deck, RESTYLE)
            export(deck, "restyle-before")
            design.apply_to_keynote(deck, RESTYLE_KIT)
            export(deck, "restyle-after")
        else:
            keynote_deck.build_deck(deck, DECKS[name], kit=name.split("-")[0])
            export(deck, name)
        print("built", name, flush=True)


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("build", "compose"):
        raise SystemExit(__doc__)
    slides_dir = Path(argv[1]).expanduser().resolve()
    if argv[0] == "build":
        build(slides_dir, argv[2:])
    print("wrote", compose(slides_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
