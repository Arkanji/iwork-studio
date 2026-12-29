# iWork Studio — Capability Matrix

What each route does, what it refuses, and what it needs. Works with classic
iWork and the Creator Studio apps. Arabic/RTL content is supported throughout.

## .numbers — numbers-parser 4.23.2 (pure Python, no app needed)

| Capability | Status |
|---|---|
| Read full semantic model (sheets → tables → cells, formulas, styles, formats) | Supported |
| Create a new file from data (sheets → tables → rows), multiple sheets/tables | Supported (never overwrites) |
| Import CSV/TSV (UTF-8, delimiter sniffed; only plain ASCII numbers become numbers) | Supported |
| Insert / delete rows or columns anywhere; every existing cell checked at its new position | Supported |
| … in a table with formulas or merged cells | Append only (references wouldn't be rewritten) |
| Add a table to a sheet / a new sheet; every other table checked unchanged | Supported |
| Numbers stored exactly (12 stays 12, 0.0003 stays 0.0003) | Supported — exact decimal encoding |
| Edit one cell, or up to 2,000 cells of a table in one save (backup → scratch copy → re-parse → atomic swap; every other cell checked unchanged) | Supported |
| Values stored verbatim (`"$1,234.56"`, Arabic-Indic digits, `=…` text stay strings) | Supported |
| Real dates, durations, checkboxes and star ratings; clearing a cell or range | Supported |
| Rename a sheet or table (refused if the name is taken or a formula would break) | Supported |
| Read by sheet, table or range; big files in pages of at most 200 KB | Supported |
| Arabic round-trip, file level and rendered PDF | Supported |
| Cell style: font, size, bold/italic/underline/strike, font colour, fill, alignment, wrap (only requested attributes change) | Supported |
| Number format: number, currency (ISO code), percentage, scientific, fraction, datetime, text; decimals, separators, negative style | Supported |
| Borders: all / outline / inner / per side; width, colour, solid/dashes/dots | Supported |
| Column widths, row heights, header rows/columns | Supported |
| Merge a range (refused if it would hide data or cross the header edge) | Supported |
| Formula in one cell or many in one open/save (Numbers computes them; an error result is reported as an error; every other input checked unchanged) | Supported — needs Numbers + GUI session |
| Sort body rows by a column (checked to be a pure reorder) | Supported — needs Numbers + GUI session. Tables whose formulas read other rows are refused (Numbers' sort breaks them); `to_new_table` puts a sorted values-only copy in a new table instead |
| Apply a design kit to a table (header band, fonts incl. Arabic, banding, right-aligned numbers) | Supported — no app needed |
| Recalculate every formula (Numbers doesn't on open after no-app edits; formulas and inputs checked unchanged; new errors roll back) | Supported — needs Numbers + GUI session |
| Table styles (named table themes) | Not exposed — neither AppleScript nor the parser |
| Render-verify (export PDF via Numbers → text-layer check) | Supported — needs Numbers + GUI session |
| Format-verify (PDF font/size/colour/page size) | Supported — needs the app + GUI session |
| Files containing charts | REFUSED for the parser writes above (a rewrite can break chart links); formulas and sort via the app ARE allowed, with the chart count checked before and after |
| Create or edit Numbers charts | Not offered — scripting can place a chart, but we found no way to give it a table's data |

Equality bar is semantic (file reopens, full model identical); strict zip
byte-equality is impossible with IWA protobuf re-encoding.

numbers-parser API notes: `d.sheets`/`s.tables` are ItemsList properties
(index by int, `.name` lookup); write with `t.write(r, c, val)`; read with
`t.cell(r, c).value`.

## .key text — keynote-parser 1.14.5.0 (pure Python) + AppleScript fallback

| Capability | Status |
|---|---|
| Read slides in deck order (number, layout, text, notes, hidden) | Supported |
| Unpack the full tree (IWA → YAML) + structural schema hash | Supported |
| Deck-wide find/replace, `\r`-paragraph aware, `\u06xx` escape-aware | Supported |
| Structure check on every write (rename-storm gate) + write manifest | Supported |
| File open/locked in Keynote | `FileLockedError` → AppleScript fallback (`object text` of a text item) |
| Render-verify (export PDF via Keynote) | Supported — needs Keynote + GUI session |
| Decks containing charts | REFUSED for find/replace (parser rewrite); use the app-driven ops |

Never use the slide `title`/`body` properties (throw -1700); use `object text`
(see keynote-1700-defect.md).

## .key slides — via Keynote (GUI session)

Each op: gates → slide inventory → backup → op + in-place save → fresh re-read
→ per-slide expectation check → parser re-parse → atomic restore on any
mismatch. On by default; off switch `IWORK_STUDIO_DISABLE_SLIDE_OPS=1`.

| Capability | Status |
|---|---|
| Set presenter notes (Arabic-safe) | Supported |
| Hide / unhide slide | Supported |
| Duplicate slide | Supported |
| Add slide at end or at a position (default layout; master choice not offered) | Supported — AppleScript `make new slide` + `move` |
| Move slide | Supported — AppleScript `move slide n to before/after slide t` |
| Delete slide (never the last one) | Supported |
| Change theme (refused/rolled back if any slide loses text) | Supported |
| Change a slide's layout (master) | Supported — AppleScript (JXA master access throws -1700) |
| Text item font (PostScript name), size, colour | Supported — colour read back after save |
| Transition: effect, duration, delay, auto-advance | Supported — read back after save |
| Place an image on a slide (position, width) | Supported — image count and all text checked |
| Slideshow start / stop / next / previous | Supported (no file change) |
| Text alignment, shape fill/border, editing a theme's masters | Not exposed by Apple's scripting |
| Deck open in Keynote | REFUSED (`DocumentOpenError`) — never closes a user's window |
| App reports "ok" but nothing (or the wrong thing) changed | Rolled back (`SlideOpVerificationError`) |
| Build a new deck from an outline (layouts, titles, bullets, notes, images, transition, design kit); every slide read back | Supported |
| Fill a slide's title / body box (picked by position; Keynote's title/body properties throw -1700) | Supported |
| Apply a design kit (theme, fonts incl. Arabic, sizes, colours); text checked unchanged | Supported |
| Add a chart from data (bar, line, area, pie, scatter, stacked, 3D) | Supported — chart count +1 on that slide only, all text checked |
| Decks containing charts | Allowed — every slide's chart count checked unchanged |
| Chart and table slides in a new deck, from data or straight from a Numbers table | Supported — validated before the deck is created |
| Add a table (≤ 50 × 15; text, numbers, formulas), optionally styled from a design kit | Supported — AppleScript `tell slide n to make new table`; every cell's value, font, colours and alignment read back via JXA |
| Delete a table | Not offered — Keynote refuses (-10000); a failed add is undone from the backup |
| Decks containing tables | Allowed — every table's shape and cells checked unchanged by every other op |
| Design review of the rendered deck (off-slide / overflowing text, overlap, small text, crowded slides) | Supported — PDF export, drawn lines matched to their boxes; read-only |
| One slide as an image | Supported — slide-images export, scaled with `sips`; read-only |

## .pages — via Pages (GUI session; no parser exists anywhere)

| Capability | Status |
|---|---|
| Read body text (+ export to .docx for structure) | Supported |
| `replace_all` across the body | Supported |
| `set_body` (replaces the whole body; resets body formatting) | Supported |
| Preflight for TCC / template-chooser dialogs (one prompt, never retry) | Supported |
| List / fill template placeholders (body checked to change only there) | Supported |
| Read every table (values, shown text, formulas, dates) | Supported — AppleScript (JXA can't see Pages tables) |
| Write cells of an existing table (text, numbers, formulas, clear); every other cell, table size and body text checked | Supported |
| Create a new table | Not possible — broken in Pages 15 scripting |
| Paragraph direction (RTL) after replace / set body | Checked — a flipped RTL paragraph rolls back; Pages writes new paragraphs LTR (not scriptable), so Arabic ones are flagged |
| Render-verify (export PDF via Pages) | Supported |
| Margins / page setup | Planned |
| Anything richer (styles, tables, sections, regex) | OUT OF SCOPE (`PagesOutOfScopeError`) |

`save in <arbitrary path>` is banned for on-disk files (sandbox denial);
in-place save and export only.

## Every format — via the app

| Capability | Status |
|---|---|
| Export: Numbers → PDF/xlsx/csv · Pages → PDF/docx/epub/txt/rtf · Keynote → PDF/pptx/images/movie | Supported — read back by a second tool, source checked unchanged |
| Password-protected PDF/xlsx/docx/pptx export | Supported |
| New document from a built-in template / Keynote theme | Supported — saved to a temp folder, checked, then moved; never overwrites |
| New document from the user's own file | Supported — no app needed |
| Metadata, preview thumbnail, find files (Spotlight) | Supported — no app needed |

## App resolution (classic vs Creator Studio)

| Situation | Behaviour |
|---|---|
| Classic `<App>.app` installed (with or without Creator Studio) | Classic is used |
| Only `Numbers` / `Pages` / `Keynote Creator Studio.app` | Supported |
| Any other, unknown Creator Studio app | REFUSED (`CreatorStudioUnverifiedError`); `IWORK_STUDIO_ALLOW_CREATOR_STUDIO=1` to try it |
| `IWORK_STUDIO_<APP>_APP` set | That exact app name is used |

## Agent surface

| Capability | Status |
|---|---|
| MCP server (stdio): 64 tools with read-only / destructive hints, 4 prompts | Supported |
| Toolsets: load only files / numbers / keynote / pages / design tools (`IWORK_STUDIO_TOOLSETS`, `serve --toolsets`) | Supported — core tools always load; prompts follow their tools |
| Brand kits: extract from a deck or table, save / delete by name (`~/.iwork-studio/kits`, `IWORK_STUDIO_KITS_DIR`) | Supported — contrast checked; presets can't be shadowed |
| Protocol stream kept clean (library output never reaches stdout) | Supported |
| Undo: list + atomic restore of versioned backups (restore is itself backed up) | Supported. Backups are private (`~/.iwork-studio/backups/`), the last 10 per file; older `<file>.backups/` folders are still read |
| Writes to a file open in its app | REFUSED (`DocumentOpenError`): the app's next save would overwrite the change |
| Path fence `IWORK_STUDIO_ROOTS` | Supported |

## Cross-format rules

- Never author in docx/pptx/xlsx and convert to iWork — lossy.
- Every write: versioned backup → scratch write → re-parse check → atomic swap →
  (optional) render-verify. Failure ⇒ target untouched.
- No GUI session: app routes fail fast with guidance.
