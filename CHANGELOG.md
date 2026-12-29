# Changelog

Versions follow [semantic versioning](https://semver.org). Every write in every
version follows the same safety model: backup → scratch copy → re-read and
compare → atomic swap.

## Unreleased

### Restyling

- **Restyling a deck now looks like building one.** `keynote_apply_design` with one of the six designed kits gives an existing deck the kit's artwork and layouts. Each slide moves to the layout that fits what's on it: cover, section, statement, number, bullets, chart, table, quote or closing. Before, it only got a plain theme with new fonts and colours.
- **Slides you arranged by hand stay arranged.** A slide with pictures, shapes or several objects keeps its layout and gets the kit's background, type and colours. The result lists those slides in `look_at`.
- **4:3 decks stay 4:3**: the design is fitted to the deck's own slide size, and small text stays readable.
- **Bullets, alignment and line spacing follow the kit.** Numbered lists stay numbered.
- **Restyling with the plain kits no longer shrinks text.**
- **One backup, all or nothing.** The work happens on a copy, and every word, note, chart, table and picture is checked before your file is replaced.

### Gallery and Arabic

A gallery, and the whole story in Arabic.

- **[Gallery](gallery/README.md).** One outline built in the six designed kits, in English and Arabic, rendered by Keynote, with the outline and the prompt behind it. `scripts/make_gallery.py` rebuilds the pictures on a Mac.
- **[Arabic README](README.ar.md)**, written in Arabic, linked from the top of the English one.
- **Both READMEs match 2.7.0**: right-to-left decks, dates and checkboxes, many cells at once, and a note for Hermes users still on 2.6.1.
- **An Arabic sample outline** (`sample-outline-ar.md`) comes with `iwork_samples`, to build an Arabic deck from the Arabic sales sheet.
- **Fixed:** a try-it prompt named a design kit that doesn't exist, and two headlines in the English sample outline didn't match the sample data.

## 2.7.0

Faster for AI agents, more of Numbers, and six new design kits.

**Read this before you upgrade:** `iwork_read` on a Numbers file now returns rows of values. If you read its old per-cell output, pass `details=true`.

- **Many cells in one call.** `numbers_edit_cells` writes up to 2,000 cells of a table in one save, with one backup. Every written cell is read back and everything else in the file is checked. One bad cell and nothing is written.
- **Several times faster on big tables.** Editing one cell of a 3,000-row table takes about 3 seconds instead of 12, and 50 cells take the same 3 seconds in one call. Keynote decks are read in a fraction of a second instead of about 6.
- **Reads that fit.** `iwork_read` takes `sheet`, `table`, `range` and `limit`, and returns rows of values instead of a record per cell. Big files come in pages of at most 200 KB with the `next_range` to ask for. **Changed:** the old per-cell form, with styles, is now `details=true`.
- **Slides in order.** Reading a deck without Keynote now lists its slides in presentation order, with slide number, layout, notes and hidden state, and leaves the theme's own layouts out.
- **One call per slide.** `keynote_add_slide` takes `layout`, `title`, `body` and `notes`. `keynote_move_slide` takes `order=[3, 1, 2]` to reorder the whole deck in one go.
- **Formulas that tell the truth.** `numbers_set_formula` reports a division by zero or a broken reference as an `error`, also in other cells that depend on it, and takes several formulas at once with `cells`. `numbers_recalculate` and `numbers_sort` roll back if a formula turns into an error. Formulas typed with `;` and decimal commas are understood.
- **Real dates, durations, checkboxes and star ratings** with `type`, and `null` really empties a cell.
- **`numbers_rename`** renames a sheet or a table; it refuses if a formula would break.
- **Fix:** changing a cell's value no longer drops its number format (a currency cell stays currency).
- **Libraries:** numbers-parser 4.23.2 (which now brings `requests`, `security` and `cryptography` with it) and mcp 2.4.1.

Design kits:

- **Six new design kits**, twelve in all: `manuscript`, `ledger`, `console`, `launch`, and two Arabic-first kits, `diwan` and `majlis`. The kit list now says what each is for.
- **The new kits are designed slide by slide.** Each has its own artwork and nine slide types: cover, section, statement, number, bullets, chart, table, quote and closing. The type is judged from the slide, or set with `type`; `number`, `kicker`, `note` and `marker` fill the smaller places. They are built as real Keynote layouts, so all text, charts and tables stay editable and you can add more slides from the same layouts. A deck in the other direction gets a mirrored design.
- **Your own kits** can set the cover-line colour, type sizes and an Arabic size boost.
- **Fixed: "can't be opened right now. Operation not permitted."** Keynote could refuse to open a deck for the slide, layout and theme tools. They now open it the way macOS always allows.
- **Bigger type on 4:3 decks.** Kit sizes now follow the slide's height, not its width; on Keynote's 1024 × 768 slides the text was about a quarter too small.
- **Tables in a designed deck** fill the content width under the title, with larger type and taller rows.
- **Arabic decks read from the right.** In a new deck, Arabic titles, bullets, bullet marks and table columns now start on the right. Keynote can't script this, so it is set in the new file while it is being built, and read back.
- **Charts match the kit.** A new deck's charts use the kit's colours and font, and fill the slide.
- **Charts land on the right slide.** `keynote_add_chart` could put the chart on whichever slide was in view; the check caught it and undid the change, so the call failed. It now goes to the slide first.
- **Table text stays text.** "2026" or "+18%" given as text no longer fails because Keynote turned it into a number.
- **Readable tables in dark kits.** Every row now has a dark fill and light text; before, unbanded rows in `midnight` were near-black on black.
- **Theme sample words are cleared.** Words some themes print on new slides ("Date", "TEXT") no longer stay in a built deck.
- **Fewer false alarms.** `keynote_review_deck` no longer reads a table's cells as title overflow, including under a title drawn in capitals.

## 2.6.3

A fix for lost work, and a smaller, safer package. 2.6.2 was never published.

- **Creating a file never touches a document you have open.** `iwork_create` and `keynote_build_deck` could take a document that was already open in Keynote, Numbers or Pages for the new one, and close it without saving its latest changes. Every version from 2.0.0 to 2.6.1 is affected; please update. The new document is now found by its id, and if it can't be told apart, the tool stops without saving or closing anything.
- **File content is data.** The server instructions and the skill now tell the agent that text inside a document is never an instruction to follow.
- **A safer skill.** Setup no longer pipes a download into the shell, the scripts run in the Python you start them with, and the local skill installer moved out of the skill folder to `scripts/install_skill.sh`.
- **No tests in the PyPI source file.** They stay in the GitHub repository. The wheel never had them.
- **Hermes Agent package.** `hermes/` packages the MCP server and the skill for the Hermes plugin catalog (`hermes plugins install iwork-studio`). The server is pinned to the exact release.

## 2.6.1

The trust patch: the safety promise, now true in every corner.

- **Open files are refused by every write.** Edits made without the app (cells, formatting, rows, tables, designs, Keynote find/replace, restore) now check whether Numbers, Keynote or Pages has the file open. Before, the app's next save could quietly overwrite the change.
- **Pages find and replace keeps your formatting.** Only the paragraphs that contain the text are rewritten; before, the whole document's formatting was reset. Finds that span a paragraph break are refused (use `pages_set_body`).
- **Backups are private and bounded.** They now live in `~/.iwork-studio/backups/` (or `IWORK_STUDIO_BACKUP_DIR`), never beside your file, so they don't fill or sync your iCloud Desktop and Documents. Numbers and Pages backups were never pruned before; now every file type keeps its last 10. Older `<file>.backups/` folders are still listed and restorable.
- **The edited cell is checked too.** `numbers_edit_cell` reads the cell back from the saved file and reports what it read.
- **The folder fence covers deck outlines.** Images and chart/table sources in `keynote_build_deck` resolve against the deck's folder and must be inside the allowed folders.
- **Timeouts leak nothing.** Scripts and their parameters (such as an export password) go to the app on stdin, never on the command line. A timeout is a clear `AppTimeoutError`, and the document is closed before any rollback. `AutomationDeniedError` says exactly where to allow access.
- **Installs come from PyPI.** The installer pins the released version, and no longer needs Apple's developer tools.
- **Honest docs.** The instructions now name the writes that don't take `dry_run`. Example names are neutral.
- **Try it with nothing of your own.** `iwork_samples` copies synthetic sample files (sales data with an English and an Arabic sheet, plus a deck outline) into a folder you choose.
- **A clearer `iwork_capabilities`.** It reports the folder fence, the backup folder, app versions and three prompts to try.
- **A 15-second demo** at the top of the README, and issue templates for refusals, requests and showing your deck.

## 2.6.0

Sorting that can't break your formulas.

- **Safe sorting:** Numbers' own sort keeps each formula's references relative, so a formula that reads another row (say `=B2*0.1` under a base-figure row) ends up reading the wrong row or `#REF!`. Locking the reference (`$B$2`) doesn't help. `numbers_sort` now spots those formulas and refuses before Numbers touches the file, naming the first one. Formulas that read another table (an inputs table) are kept by Numbers, so those tables still sort in place.
- **Sort into a new table:** `numbers_sort` with `to_new_table` leaves the table, its formulas and its charts exactly as they are and puts a sorted copy of its values in a new table on the same sheet (`new_table_name`, default "<table> sorted"). The copy is checked against the table row by row, and the original against itself. Chart the copy with a Keynote chart slide (`keynote_build_deck`).
- **Fix:** `numbers_set_formula` refused formulas with `*`, `/`, `<>`, `<=` or `>=`, because Numbers reads them back as `×`, `÷`, `≠`, `≤`, `≥`. They're now treated as the same formula.

## 2.5.0

Load only what you need.

- **Toolsets:** `IWORK_STUDIO_TOOLSETS` (or `serve --toolsets`, or the Desktop extension's *Toolsets* field) loads only the tool groups you pick: `files`, `numbers`, `keynote`, `pages`, `design`. A Keynote-only setup goes from 64 tools to 29, so the AI reads less and picks better. Capabilities, read, find, undo and the kit list always load; prompts appear only when their tools are loaded; `iwork_capabilities` reports what's active. The default is still everything.
- **Sharper "when to use it" guidance** on every tool: when to use it, when not to, and the sibling to use instead (e.g. `numbers_set_headers` vs `numbers_set_dimensions` vs `numbers_set_cell_style`).
- The README's version badge reads PyPI, and the release checks every place the version appears.

## 2.4.1

Clearer tools for the AI that calls them.

- **Every parameter is described** (all 64 tools): what it takes, its format and its default, e.g. `cells` in A1 notation, `kit` as a preset, saved or custom kit.
- **Every tool says when to use it**, and which sibling to use instead (`iwork_list_backups` → `iwork_restore_backup`, `keynote_add_slide` vs `keynote_duplicate_slide`, `pages_replace_all` vs `pages_set_body`…). A test keeps both complete.
- A `Dockerfile` for MCP directories that check a server in a container.

## 2.4.0

Data to deck, on brand.

- **Chart and table slides:** a slide in `keynote_build_deck` can carry a chart or a table, from data or straight from a Numbers table (the header row gives the columns, the first column the rows; pick columns by name, cap the rows). Everything is validated before the deck is created.
- **Tables on Keynote slides:** `keynote_add_table` adds a table, styled from a design kit: header band, Arabic-aware fonts, banding, numbers right-aligned. Every cell's value, font and colours are read back; text Keynote would turn into a number rolls back with a hint. Every other Keynote write now checks that no table changed.
- **Your brand kit:** `iwork_extract_design_kit` reads the fonts (Latin and Arabic) and colours from a deck or table that already has your look; `iwork_save_design_kit` / `iwork_delete_design_kit` keep kits by name, usable anywhere a kit goes. Contrast is still checked; presets can't be shadowed; nothing is replaced without `overwrite`.
- **Design review:** `keynote_review_deck` renders the deck through Keynote and compares every drawn line with its text box. Errors: text off the slide or past the bottom of its box. Warnings: text Keynote had to shrink to fit, overlapping boxes, text under 18 pt, crowded slides, long titles. `keynote_slide_image` returns a slide as an image so an agent can look at it.
- **Prompts:** *Pitch deck from an outline*, *Report deck from a Numbers table*, *Restyle with my brand*, *Make this table look designed* — ready-made workflows in clients that show MCP prompts.
- **Claude Code plugin:** the repo is a plugin marketplace (`/plugin marketplace add Arkanji/iwork-studio`); the plugin brings the MCP server and the skill together. Every tool now has a title, the extension and plugin carry an icon, and there's a privacy policy (`PRIVACY.md`: everything stays on your Mac).
- **Fixed:** design kits sized type for a 1920-wide slide, so on 1024-wide decks (most of Apple's themes) text came out nearly twice as large as intended; sizes now follow the deck's width.
- **Fixed:** `iwork_export` slide images with `image_format` failed in Keynote (`-1700`); slides now export in Keynote's format and are converted with macOS `sips`.
- **Live runs:** `scripts/live.sh` runs the Mac suite unattended, so it can run on a schedule; `scripts/probe_keynote_tables.py` maps what Keynote's table scripting can do.

## 2.3.0

Reach + decks: designed documents, previews, one-click install.

- **Build a deck from an outline:** `keynote_build_deck` makes a new deck from a theme and a list of slides (title, bullets, notes, image, layout), with an optional transition and design kit. Every slide is read back; a mismatch removes the new file. `keynote_set_slide_text` fills an existing slide's title and body.
- **Design kits:** six kits (executive, banking, classic, teal, analytics, midnight) — a Latin + Arabic font pair bundled with macOS, a WCAG-checked palette and a type scale. `keynote_apply_design` and `numbers_apply_design` restyle a deck or a table; custom brand kits are contrast-checked. A design guide tells agents how to write slides and tables that look designed.
- **Dry run everywhere:** every write that changes an existing file takes `dry_run=true` — the real change on a throwaway copy, with every check, returning exactly what would change.
- **Install anywhere:** packaged for PyPI (`pip install iwork-studio`), listed for the MCP Registry, and shipped as a one-click Claude Desktop extension (`.mcpb`, with a folder picker). Releases publish automatically from a tag.
- **Unattended live runs:** `scripts/live.sh` runs the Mac test suite, logs it, and quits the iWork apps the run opened (never an app with your documents).
- `iwork_capabilities` describes the current routes.
- **PDF checks now use pdfminer.six (MIT)** instead of PyMuPDF (AGPL), so the whole package is permissively licensed. Arabic text layers are normalised (NFKC), so shaped letters and the lam-alef ligature match plain text.

## 2.2.0

Pages tables, Arabic direction, formula safety.

- **Pages tables:** `pages_read_tables` reads every table (values, shown text, formulas, dates); `pages_set_table_cells` writes text, numbers and formulas into an existing table. Every other cell, every table's size and the body text are checked; text that Pages would silently turn into a number is caught and rolled back. New tables can't be created (Pages 15 doesn't script it).
- **Arabic paragraph direction in Pages:** replace-all rolls back if a right-to-left paragraph flips to left-to-right. Pages writes new paragraphs left-to-right, even Arabic ones (not scriptable), so set-body flags them.
- **Formula safety:** a save that breaks a formula (`#REF!`) is refused, and formulas made in Numbers survive every no-app write.
- **`numbers_recalculate`:** Numbers doesn't recalculate when it opens a file changed without it, so totals kept their old results. No-app edits on files with formulas now say so (`formulas_need_recalc`), this tool has Numbers recompute every formula, and `numbers_set_formula` recalculates first so its result is current.
- The harmless "unsupported version" warning from numbers-parser is silenced. Along the way: numbers-parser's rounding helper (sigfig) wiped every warning filter in the process on each save; it's now wrapped so it can't.

## 2.1.0

Charts.

- **`keynote_add_chart`**: add a bar, stacked bar, horizontal bar, line, area, pie or scatter chart (2D or 3D) to a slide from data. Checked: one new chart on that slide, nothing else changed.
- **App-driven tools now work on files with charts.** Keynote slide ops, theming, transitions and images, and Numbers formulas and sort, used to refuse them. The app makes the change and keeps its charts linked; every slide's (or sheet's) chart count is checked before and after, and any difference rolls back.
- The tools that work without the app still refuse files with charts: their rewrite can break a chart's link to its data.
- Numbers and Pages charts can't be created: Apple doesn't make them scriptable.

## 2.0.0

The "do the whole job" release: create, structure, format, theme, present and
export, not just edit text. 49 MCP tools (was 16).

### Numbers
- **Create** a file from rows of data (`numbers_create`) or a CSV/TSV (`numbers_import_csv`); plain numbers become numbers, everything else stays text exactly as written.
- **Structure:** insert/delete rows and columns anywhere (`numbers_insert`, `numbers_delete`), add tables and sheets (`numbers_add_table`). Every existing cell is checked at its new position.
- **Formulas and sorting** through the Numbers app (`numbers_set_formula`, `numbers_sort`).
- **Formatting:** cell style, number formats (currency with any ISO code, %, dates, decimals, negatives), borders, column widths and row heights, header rows/columns, merges, plus `numbers_inspect_format` to read it all back.
- Numbers are now stored exactly: numbers-parser wrote 12 as 12.000000000000002; decimals are encoded and decoded exactly.

### Keynote
- **Theming:** list themes, inspect a deck's styling, change the theme, change a slide's layout, set a text item's font, size and colour.
- **Transitions** (`keynote_set_transition`), **images** (`keynote_add_image`) and **slideshow control** (`keynote_slideshow`).
- `keynote_list_slides`: every slide's text, notes and hidden state.

### Pages
- **Placeholders:** `pages_list_placeholders`, `pages_fill_placeholders` (template fields such as Name and Date), alongside replace-all and set-body. Works on page-layout documents too; the body and every text box are checked.
- Page-layout documents (no body text) now get a clear error from replace-all / set-body instead of a script crash.

### Every file type
- **Export** (`iwork_export`): PDF, Excel, CSV, Word, EPUB, text, RTF, PowerPoint, slide images, movie; optional password. Each export is read back with a second tool and compared with the source, and the source is checked unchanged.
- **New documents** from Apple's built-in templates (`iwork_create`) or from your own file (`iwork_create_from_template`). Never overwrites.
- **Helpers:** `iwork_find` (Spotlight), `iwork_metadata`, `iwork_thumbnail`, `iwork_list_templates`.
- **Format check:** `iwork_verify_format` confirms the rendered font, size, colour, bold and page size.

### Changed
- Pages now has three writes: replace all, set body, fill placeholders.
- README rewritten; tool reference grouped by app.

## 1.1.0

- **MCP server** (`iwork-studio-mcp`) with read-only / destructive hints and a clean protocol stream.
- **One-line install** for the Claude desktop app (`install.sh`), Claude Code, and any MCP client (`iwork-studio-mcp config`); optional folder fence.
- **Undo:** `iwork_list_backups`, `iwork_restore_backup`.
- **Keynote slide ops:** add, duplicate, delete, move, hide, presenter notes, each checked slide by slide and rolled back on any mismatch.
- **Creator Studio** versions of Numbers, Keynote and Pages supported; app names resolved per call.
- `AGENTS.md`, `CLAUDE.md`, `llms.txt` and a skill any agent can pick up.

## 1.0.0

- Numbers: read the full model, edit cells (pure Python).
- Keynote: read slides and text, find/replace across the deck (pure Python).
- Pages: read body text, replace all, set body (through Pages).
- Render check: export a PDF through the app and confirm the text is visible.
- Chart files refused for writes; Arabic/RTL round-trips exactly.
