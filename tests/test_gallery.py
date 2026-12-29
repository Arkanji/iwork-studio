"""The gallery and the Arabic README: links resolve, and the outlines shown are the ones used."""

from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[1]


def _script(name, monkeypatch):
    monkeypatch.syspath_prepend(str(REPO / "scripts"))
    sys.modules.pop(name, None)
    return importlib.import_module(name)


def test_gallery_shows_the_outlines_the_script_builds(monkeypatch):
    mg = _script("make_gallery", monkeypatch)
    page = (REPO / "gallery" / "README.md").read_text(encoding="utf-8")
    assert [json.loads(b) for b in re.findall(r"```json\n(.*?)```", page, re.S)] == [mg.EN, mg.AR]
    shown = set(re.findall(r"\((\w+)\.webp\)", page))
    assert shown == {p.stem for p in (REPO / "gallery").glob("*.webp")} <= set(mg.PICTURES)


def test_local_links_resolve():
    for page in ("README.ar.md", "gallery/README.md"):
        f = REPO / page
        text = f.read_text(encoding="utf-8")
        for link in re.findall(r'\]\(([^)\s]+)\)|src="([^"]+)"', text):
            target = (link[0] or link[1]).split("#")[0]
            if target and not target.startswith("http"):
                assert (f.parent / target).exists(), f"{page}: {target}"


def test_arabic_readme_is_right_to_left_and_linked():
    ar = (REPO / "README.ar.md").read_text(encoding="utf-8")
    assert ar.startswith('<div dir="rtl">')
    assert ar.count("<div") == ar.count("</div>")
    assert ar.count('<div dir="ltr">') == ar.count("```") // 2  # commands read left to right
    assert "README.ar.md" in (REPO / "README.md").read_text(encoding="utf-8")


def test_compose_skips_pictures_with_missing_slides(tmp_path, monkeypatch):
    mg = _script("make_gallery", monkeypatch)
    for deck in ("console-en", "diwan-ar"):
        (tmp_path / deck).mkdir()
        for n in range(1, 10):
            Image.new("RGB", (192, 108), "navy").save(tmp_path / deck / f"{n:03}.png")
    assert mg.compose(tmp_path, tmp_path / "out") == ["console", "diwan", "tables"]
    with Image.open(tmp_path / "out" / "console.webp") as im:
        assert im.width == 2 * mg.WIDTH + mg.GAP


def test_sample_outline_headlines_match_the_data():
    from numbers_parser import Document

    folder = REPO / "src" / "iwork_studio" / "samples"
    doc = Document(str(folder / "sample-sales.numbers"))
    en, ar = ([r[1:] for r in doc.sheets[i].tables[0].rows(values_only=True)[1:]] for i in (0, 1))

    def growth(rows):
        first, last = sum(r[0] for r in rows), sum(r[-1] for r in rows)
        return last - first, round((last - first) / first * 100)

    assert f"grew {growth(en)[1]}%" in (folder / "sample-outline.md").read_text(encoding="utf-8")
    text = (folder / "sample-outline-ar.md").read_text(encoding="utf-8")
    assert f"نمت {growth(ar)[1]}%" in text
    assert f"**{round((ar[0][-1] - ar[0][0]) / growth(ar)[0] * 100)}%**" in text
    assert all(a < b for r in ar for a, b in zip(r, r[1:], strict=False))
    assert all(r[-1] > r[0] for r in en)


def test_readme_lists_every_tool_with_the_right_counts():
    import asyncio
    from collections import Counter

    from iwork_studio import mcp_server

    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert names <= set(re.findall(r"`(\w+)`", text)) and f"## All {len(names)} tools" in text
    shown = dict(re.findall(r"<summary><b>(Any file|Numbers|Keynote|Pages)</b> \((\d+)\)", text))
    count = Counter(n.split("_")[0] for n in names)
    assert {k: int(v) for k, v in shown.items()} == {
        "Any file": count["iwork"], "Numbers": count["numbers"], "Keynote": count["keynote"], "Pages": count["pages"]}


def test_arabic_readme_paragraphs_start_in_arabic():
    """GitHub sets each block's direction from its first letter, so a Latin first word flips it."""
    text = (REPO / "README.ar.md").read_text(encoding="utf-8")
    text = re.sub(r"```.*?```|<[^>]+>|\]\([^)]*\)", "", text, flags=re.S)
    for line in filter(None, (ln.strip() for ln in text.splitlines())):
        first = re.search(r"&rlm;|[A-Za-z\u0621-\u064A]", line)
        assert not (first and first.group().isascii() and first.group() != "&rlm;" and not line.startswith("|")), line
