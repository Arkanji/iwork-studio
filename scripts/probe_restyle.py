"""Probe: restyle existing decks into kits with their own look, then export the slides.

Needs a Mac with Keynote and a GUI session. Keynote's windows open and close while it runs.
    uv run python scripts/probe_restyle.py OUT_DIR [kit ...]        (default: ledger diwan)
For each kit: a plain deck is built, exported, restyled and exported again. results.json has the
outcome. Stops at the first failure. Arabic-first kits get an Arabic deck.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from probe_design_kits import AR, EN  # noqa: E402

from iwork_studio import design, exporter, keynote_deck, keynote_restyle, review  # noqa: E402


def plain(slides: list[dict]) -> list[dict]:
    """The outline as someone without a kit would have made it: titles, text, a chart and a table."""
    out = []
    for i, s in enumerate(slides):
        kind = s.get("type")
        if kind == "number":
            continue  # Apple's layout for it has no title box to build from
        new = {k: s[k] for k in ("title", "body", "chart", "table") if s.get(k)}
        if i == 0 or kind == "closing":
            new["layout"] = "Title"
        elif kind in ("section", "statement"):
            new = {"title": s["title"], "layout": "Section"} if kind == "section" else {"body": s["title"], "layout": "Statement"}
        elif kind == "quote":
            new = {"body": s["title"], "layout": "Quote"}
        out.append(new)
    return out


def main(argv: list[str]) -> int:
    if not argv:
        raise SystemExit(__doc__)
    out = Path(argv[0]).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    for kit in argv[1:] or ["ledger", "diwan"]:
        slides = plain(AR if kit in ("diwan", "majlis") else EN)
        deck = out / f"{kit}-{time.strftime('%H%M%S')}.key"
        start = time.monotonic()
        try:
            keynote_deck.build_deck(deck, slides)
            exporter.export(deck, "images", out / f"{kit}-before")
            done = design.apply_to_keynote(deck, kit)
            exporter.export(deck, "images", out / f"{kit}-after")
            results[kit] = {"ok": True, "result": done, "size": keynote_restyle.read_shape(deck)["size"],
                            "review": review.review_deck(deck)}
        except Exception as exc:  # noqa: BLE001
            results[kit] = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-1500:]}
        results[kit]["seconds"] = round(time.monotonic() - start)
        (out / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(kit, "ok" if results[kit]["ok"] else results[kit]["error"], flush=True)
        if not results[kit]["ok"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
