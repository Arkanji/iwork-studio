"""Probe: build a deck with every slide type in each kit that has its own artwork, then export it.

Needs a Mac with Keynote and a GUI session. Keynote's windows open and close while it runs.
    uv run python scripts/probe_design_kits.py OUT_DIR [kit[:en|ar] ...]
Writes <kit>-<lang>.key and .pdf, plus results.json. Stops at the first kit that fails.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

from iwork_studio import design, exporter, keynote_deck, review

EN = [
    {"title": "A clearer service in fewer steps", "body": "Performance report 2026", "kicker": "Sample report", "marker": "First edition"},
    {"type": "section", "title": "What got better", "number": "2", "kicker": "Section two"},
    {"type": "statement", "title": "A good service needs no manual", "body": "From the report"},
    {"type": "number", "number": "87%", "title": "of requests were finished in one visit", "kicker": "Satisfaction", "note": "Sample data"},
    {"title": "Three steps shortened the road", "body": ["Four forms became one", "A message at every stage", "No document asked for twice"]},
    {"title": "Waiting time fell every quarter",
     "chart": {"type": "bar", "rows": ["Phone", "Online"], "columns": ["Q1", "Q2", "Q3", "Q4"], "data": [[42, 38, 33, 29], [30, 24, 15, 12]]}},
    {"title": "The busiest services got faster",
     "table": {"rows": [["Service", "2025", "2026", "Change"], ["Licences", 12, 4, "−67%"], ["Permits", 9, 3, "−67%"],
                        ["Records", 5, 1, "−80%"], ["Total", 26, 8, "−69%"]]}},
    {"type": "quote", "title": "It used to take three days. Now it takes ten minutes.", "body": "A visitor"},
    {"type": "closing", "title": "Thank you", "body": "report@example.com"},
]
AR = [
    {"title": "خدمة أوضح في خطوات أقل", "body": "تقرير الأداء 2026", "kicker": "تقرير توضيحي", "marker": "الإصدار الأول"},
    {"type": "section", "title": "ما الذي تحسّن", "number": "2", "kicker": "القسم الثاني"},
    {"type": "statement", "title": "الخدمة الجيدة لا تحتاج إلى دليل", "body": "من التقرير"},
    {"type": "number", "number": "87%", "title": "من الطلبات اكتملت في زيارة واحدة", "kicker": "رضا المستفيدين", "note": "بيانات توضيحية"},
    {"title": "ثلاث خطوات اختصرت الطريق", "body": ["دمج أربعة نماذج في نموذج واحد", "إشعار المستفيد عند كل مرحلة", "إلغاء المستندات المكررة"]},
    {"title": "زمن الإنجاز انخفض كل ربع",
     "chart": {"type": "bar", "rows": ["الهاتف", "الموقع"], "columns": ["الربع 1", "الربع 2", "الربع 3", "الربع 4"],
               "data": [[42, 38, 33, 29], [30, 24, 15, 12]]}},
    {"title": "الخدمات الأكثر استخدامًا أصبحت أسرع",
     "table": {"rows": [["الخدمة", "2025", "2026", "التغيّر"], ["التراخيص", 12, 4, "−67%"], ["التصاريح", 9, 3, "−67%"],
                        ["السجلات", 5, 1, "−80%"], ["المجموع", 26, 8, "−69%"]]}},
    {"type": "quote", "title": "كنت أحتاج إلى ثلاثة أيام، واليوم أحتاج إلى عشر دقائق.", "body": "أحد المستفيدين"},
    {"type": "closing", "title": "شكرًا لكم", "body": "report@example.com"},
]


def main(argv: list[str]) -> int:
    out = Path(argv[0]).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    wanted = argv[1:] or [k for k, v in design.KITS.items() if v.get("look")]
    results = {}
    for want in wanted:
        kit, _, lang = want.partition(":")
        lang = lang or ("ar" if kit in ("diwan", "majlis") else "en")
        name = f"{kit}-{lang}"
        deck = out / f"{name}-{time.strftime('%H%M%S')}.key"
        start = time.monotonic()
        try:
            built = keynote_deck.build_deck(deck, AR if lang == "ar" else EN, kit=kit)
            secs = round(time.monotonic() - start)
            exporter.export(deck, "pdf", deck.with_suffix(".pdf"))
            rev = review.review_deck(deck)
            results[name] = {"ok": True, "seconds": secs, "file": deck.name, "types": built["types"],
                             "left_out": built["left_out"], "findings": rev["findings"]}
        except Exception as exc:
            results[name] = {"ok": False, "seconds": round(time.monotonic() - start), "error": str(exc),
                             "trace": traceback.format_exc()[-3000:]}
        (out / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
        print(name, json.dumps(results[name], ensure_ascii=False), flush=True)
        if not results[name]["ok"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
