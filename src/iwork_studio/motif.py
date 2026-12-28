"""iWork Studio — motifs: the colour signature a design kit adds to a new deck.

Keynote can't script slide backgrounds or shape fills, but it can place pictures. A motif
is a band drawn here as a PNG (standard library only) and placed where no text box is:
along the bottom of a cover, and as a thin strip at the top of the other slides.

A kit asks for one with {"style": "stars", "color": "#14532D", "detail": "#C9A227"}.
"""

from __future__ import annotations

import math
import struct
import zlib

__all__ = ["STYLES", "png", "layout"]

_COVER_SHARE = 0.24     # most of the slide's height a cover band may take
_COVER_LEAST = 0.08     # below this there's no room: leave the cover alone
_STRIP_SHARE = 0.014    # the strip on every other slide
_GAP = 0.03             # clear space kept between text and the band


def _rgba(hexcolor: str) -> bytes:
    return bytes(int(hexcolor[i:i + 2], 16) for i in (1, 3, 5)) + b"\xff"


def _solid(w, h, u):
    return lambda x, y: 1


def _slope(w, h, u):
    """Two crossing diagonals: a colour field with a lighter wedge in front."""
    def at(x, y):
        if y >= h * (0.45 + 0.5 * x / w):
            return 2
        return 1 if y >= h * 0.8 * (1 - x / w) else 0
    return at


def _dots(w, h, u):
    """A dot grid that grows denser toward the bottom edge."""
    step = u / 4

    def at(x, y):
        cx, cy = (x // step + 0.5) * step, (y // step + 0.5) * step
        r = step * 0.4 * min(1.0, 0.25 + cy / h)
        return 1 if (x - cx) ** 2 + (y - cy) ** 2 <= r * r else 0
    return at


def _stars(w, h, u):
    """Eight-point stars (two crossed squares) in outline on a solid field."""
    line = u * 0.035

    def at(x, y):
        dx, dy = abs(x % u - u / 2), abs(y % u - u / 2)
        star = min(max(dx, dy), (dx + dy) / math.sqrt(2))  # union of a square and its 45° turn
        cross = min(dx, dy) <= line / 2 and star >= u * 0.34   # ties each star to the next
        return 2 if abs(star - u * 0.34) <= line / 2 or abs(star - u * 0.16) <= line / 2 or cross else 1
    return at


def _arches(w, h, u):
    """A row of pointed arches along the top edge, with a fine inner line."""
    def edge(x, width):  # height of a pointed arch at x, from its springing line
        d = abs(x % u - u / 2)
        half = width / 2
        return math.sqrt(max(0.0, (2 * half) ** 2 - (d + half) ** 2)) if d < half else None

    def at(x, y):
        spring = u * 0.9
        outer, a, b = edge(x, u), edge(x, u * 0.72), edge(x, u * 0.66)
        if outer is None or y < spring - outer:
            return 0
        d = abs(x % u - u / 2)
        on_leg = y >= spring and u * 0.33 <= d <= u * 0.36
        on_curve = a is not None and spring - a <= y < spring and (b is None or y < spring - b)
        return 2 if on_leg or on_curve else 1
    return at


STYLES = {"solid": _solid, "slope": _slope, "dots": _dots, "stars": _stars, "arches": _arches}


def png(style: str, w: int, h: int, color: str, detail: str | None = None, *, unit: float | None = None) -> bytes:
    """A w × h px PNG of the motif. `unit` is the size of one repeat (default: half the height)."""
    at = STYLES[style](w, h, unit or h / 2)
    ink = (b"\x00\x00\x00\x00", _rgba(color), _rgba(detail or color))
    rows, last, packed = [], None, b""
    for y in range(h):
        row = b"".join(ink[at(x + 0.5, y + 0.5)] for x in range(w)) if style != "solid" or last is None else last
        if row != last:
            last, packed = row, b"\x00" + row
        rows.append(packed)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b""))


def layout(slide: dict, width: float, height: float, cover: bool) -> tuple[float, float] | None:
    """(y, height) in slide points for this slide's motif, or None when text is in the way."""
    boxes = [it for it in slide.get("items", []) if (it.get("text") or "").strip()]
    if any(it.get("y") is None or it.get("h") is None for it in boxes):
        return None  # can't tell where the text is
    if cover:
        free = height - max((it["y"] + it["h"] for it in boxes), default=height / 2) - _GAP * height
        h = min(_COVER_SHARE * height, free)
        return (height - h, h) if h >= _COVER_LEAST * height else None
    h = max(4.0, round(_STRIP_SHARE * height))
    return (0.0, h) if min((it["y"] for it in boxes), default=height) >= h else None
