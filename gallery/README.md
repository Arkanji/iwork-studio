# Gallery

Decks made by iWork Studio and rendered by Keynote. Nothing was moved or retouched by hand, all the
text, charts and tables are live, and the data is made up.

[العربية](../README.ar.md) · [Back to the README](../README.md)

![Six cover slides, one per kit](overview.webp)

## One outline, six kits

Every deck below comes from the same nine-slide outline, in [English](#the-english-outline) or
[Arabic](#the-arabic-outline). Only the kit changes. Six of the nine slides are shown.

To make one, paste the outline into your AI app and ask:

> *"Build this deck with iWork Studio in the ledger kit and save it as report.key on my Desktop."*

### `manuscript`

Folded paper and a blue pencil line. Essays, research, strategy. Outline: [English](#the-english-outline).

![Six slides in the manuscript kit: cover, section, statement, number, chart and closing](manuscript.webp)

### `ledger`

Banknote engraving in green and mint. Finance and investor updates. Outline: [English](#the-english-outline).

![Six slides in the ledger kit: cover, section, statement, number, chart and closing](ledger.webp)

### `console`

One-bit dot pictures in amber, black and putty. Demos and technical talks. Outline: [English](#the-english-outline).

![Six slides in the console kit: cover, section, statement, number, chart and closing](console.webp)

### `launch`

A one-colour stage, and something unveiled at the end. Product launches. Outline: [English](#the-english-outline).

![Six slides in the launch kit: cover, section, statement, number, chart and closing](launch.webp)

### `diwan`

Arabic first: one line carved through limestone, lapis and brass. Institutions and reports. Outline: [Arabic](#the-arabic-outline).

![Six slides in the diwan kit: cover, section, statement, number, chart and closing](diwan.webp)

### `majlis`

Arabic first: woven bands in madder, saffron and black. Culture, hospitality, events. Outline: [Arabic](#the-arabic-outline).

![Six slides in the majlis kit: cover, section, statement, number, chart and closing](majlis.webp)

## It mirrors itself for Arabic

The `diwan` kit with the English outline and with the Arabic one. The artwork, the margins and the
reading order all turn around, and each language gets its own typeface.

![Two diwan slides in English next to the same two in Arabic, mirrored](mirror.webp)

## Tables, in both directions

The table slide in `console` (English) and `diwan` (Arabic): a header in the kit's colours, numbers
lined up, the total row picked out, and Arabic columns starting on the right.

![A table slide in the console kit and one in the diwan kit](tables.webp)

## The outlines

This is exactly what `keynote_build_deck` was given, with `kit` set to the name above.

### The English outline

<details>
<summary>Nine slides</summary>

```json
[
 {"title": "A clearer service in fewer steps", "body": "Performance report 2026", "kicker": "Sample report", "marker": "First edition"},
 {"type": "section", "title": "What got better", "number": "2", "kicker": "Section two"},
 {"type": "statement", "title": "A good service needs no manual", "body": "From the report"},
 {"type": "number", "number": "87%", "title": "of requests were finished in one visit", "kicker": "Satisfaction", "note": "Sample data"},
 {"title": "Three steps shortened the road", "body": ["Four forms became one", "A message at every stage", "No document asked for twice"]},
 {"title": "Waiting time fell every quarter", "chart": {"type": "bar", "rows": ["Phone", "Online"], "columns": ["Q1", "Q2", "Q3", "Q4"], "data": [[42, 38, 33, 29], [30, 24, 15, 12]]}},
 {"title": "The busiest services got faster", "table": {"rows": [["Service", "2025", "2026", "Change"], ["Licences", 12, 4, "−67%"], ["Permits", 9, 3, "−67%"], ["Records", 5, 1, "−80%"], ["Total", 26, 8, "−69%"]]}},
 {"type": "quote", "title": "It used to take three days. Now it takes ten minutes.", "body": "A visitor"},
 {"type": "closing", "title": "Thank you", "body": "report@example.com"}
]
```

</details>

### The Arabic outline

<details>
<summary>Nine slides</summary>

```json
[
 {"title": "خدمة أوضح في خطوات أقل", "body": "تقرير الأداء 2026", "kicker": "تقرير توضيحي", "marker": "الإصدار الأول"},
 {"type": "section", "title": "ما الذي تحسّن", "number": "2", "kicker": "القسم الثاني"},
 {"type": "statement", "title": "الخدمة الجيدة لا تحتاج إلى دليل", "body": "من التقرير"},
 {"type": "number", "number": "87%", "title": "من الطلبات اكتملت في زيارة واحدة", "kicker": "رضا المستفيدين", "note": "بيانات توضيحية"},
 {"title": "ثلاث خطوات اختصرت الطريق", "body": ["دمج أربعة نماذج في نموذج واحد", "إشعار المستفيد عند كل مرحلة", "إلغاء المستندات المكررة"]},
 {"title": "زمن الإنجاز انخفض كل ربع", "chart": {"type": "bar", "rows": ["الهاتف", "الموقع"], "columns": ["الربع 1", "الربع 2", "الربع 3", "الربع 4"], "data": [[42, 38, 33, 29], [30, 24, 15, 12]]}},
 {"title": "الخدمات الأكثر استخدامًا أصبحت أسرع", "table": {"rows": [["الخدمة", "2025", "2026", "التغيّر"], ["التراخيص", 12, 4, "−67%"], ["التصاريح", 9, 3, "−67%"], ["السجلات", 5, 1, "−80%"], ["المجموع", 26, 8, "−69%"]]}},
 {"type": "quote", "title": "كنت أحتاج إلى ثلاثة أيام، واليوم أحتاج إلى عشر دقائق.", "body": "أحد المستفيدين"},
 {"type": "closing", "title": "شكرًا لكم", "body": "report@example.com"}
]
```

</details>

## Make the pictures again

On a Mac with Keynote that nobody is using, since its windows open and close while it works:

```bash
uv run python scripts/make_gallery.py build ~/Desktop/gallery-slides
```
