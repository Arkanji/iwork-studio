"""iWork Studio — font families and PostScript names, from numbers-parser's font list.

numbers-parser moved these maps between releases, so the rest of the code reads them here.
"""

from __future__ import annotations

from numbers_parser.constants import FONT_FAMILY_DEFAULT, FONT_MAP

__all__ = ["FONT_NAME_TO_FAMILY", "FONT_FAMILY_TO_NAME"]

FONT_NAME_TO_FAMILY: dict[str, str] = {name: font["family"] for name, font in FONT_MAP.items()}
FONT_FAMILY_TO_NAME: dict[str, str] = {family: font["name"] for family, font in FONT_FAMILY_DEFAULT.items()}
