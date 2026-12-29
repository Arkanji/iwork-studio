# iWork Studio roadmap tracker

The working tracker for what's planned, done, waiting on a live Mac check, and what to
re-analyse. Specs live in `specs/NNN-*/`; the rules are in `.specify/memory/constitution.md`.
Priorities come from the Attractiveness Playbook (Vision Fit + Market Signals + Financial
Potential vs sprints). **Traps are out. Big Bets are parked for later.**

**Live board:** the private GitHub Project "iWork Studio roadmap" (created from `specs/roadmap.json` by the
Roadmap board workflow). Its Attractiveness and Quadrant columns are computed every hour from Vision Fit,
Market Signals, Financial Potential and Sprints. To change items, edit `specs/roadmap.json`, then run the workflow with
`plan` (shows the changes) and `sync` (applies them). Items added on the board by hand are left alone.

Legend: ✅ done · 🔨 in progress · ⏳ waiting on the owner's live Mac check · 📋 specced · 💤 parked

## Now

| # | Feature | Release | Status | Spec |
|---|---|---|---|---|
| 001 | Trust patch: open-file guard, Pages per-paragraph replace, private bounded backups, deck fence, cell read-back, timeouts without leaks, PyPI install, honest docs | v2.6.1 | ✅ released 2026-10-13 (PyPI, Registry, GitHub .mcpb, plugin) | [spec](001-trust-patch/spec.md) · [plan](001-trust-patch/plan.md) · [tasks](001-trust-patch/tasks.md) |
| 004 | Show it: HyperFrames demo GIF/MP4 (gallery later) | v2.6.1 | ✅ released; GIF (3.2 MB, 15.5 s) + MP4 1080p; rebuild with `assets/demo/render.sh` | [spec](004-show-it/spec.md) |
| 002 | Front door: outcome-first README, samples + try-it, honest capabilities, issue templates, traffic snapshots, listing kit, Numbers chart probe | v2.6.1 | ✅ released (owner actions pending) | [spec](002-front-door/spec.md) · [tasks](002-front-door/tasks.md) |

## Next

Order set 2026-12-28: being found comes before new tools. By the playbook scores, 004b and 005 are Gold Mines;
003 and 006 are Quick Wins.

| # | Feature | Release | Status | Spec |
|---|---|---|---|---|
| — | Clear the failed skills.sh audit: no `curl \| sh` or interpreter switch in the skill, file content is data | v2.6.3 | 🔨 fixed in the repo; done when skills.sh audits it again | — |
| 004b | Gallery of generated decks | v2.8.0 | 🔨 [built](../gallery/README.md) from existing Keynote renders; the before/after restyle needs one short Mac run | [spec](004-show-it/spec.md) |
| 005 | Arabic README + 6 new kits + Pages RTL paragraphs (probe first) | kits v2.7.0, rest v2.8.0 | 🔨 kits released; Arabic README and sample outline written, owner's review next; Pages RTL probe to do | [spec](005-arabic-and-kits/spec.md) |
| — | Update pinned libraries (numbers-parser, mcp), re-run the Mac checks | v2.7.0 | ✅ released; short live run passed 2026-12-29, full Mac suite not re-run | — |
| 003 | Agent efficiency: one-call slides, batch reorder, batch cells, paged reads, truthful formulas | v2.7.0 | ✅ released, live check passed | [spec](003-agent-efficiency/spec.md) |
| 006 | Numbers breadth (dates, rename, clear, checkbox) | v2.7.0 | ✅ released; tested without the app, not opened in Numbers yet | [spec](006-numbers-breadth/spec.md) |

## Owner actions (can't be done from code)

| Action | When | Status |
|---|---|---|
| GitHub About box + topics, Discussions, `TRAFFIC_TOKEN` | — | ✅ all on (checked 2026-12-28) |
| Directory listings, skills.sh | — | ✅ see `docs/listing.md` |
| Hermes plugin catalog | — | ✅ merged 2026-11-02; each release needs a new PR moving the pin |
| awesome-mcp-servers listing | — | ✅ merged 2026-10-08 |
| Live Mac check for each release (aqua tests + probes) | each release | — |

## Waiting on a live check (⏳)

| What | Command (on the Mac, repo on the branch) | Proves | Result |
|---|---|---|---|
| 002 Numbers chart probe | `uv run python scripts/probe_numbers_chart.py` | whether Numbers' scripting dictionary can add a chart (no UI scripting) | ✅ 2026-12-29: `make new chart` adds one that survives save and reopen; `add chart`, the form that takes data, isn't in the dictionary. Not offered (trap L16) |
| 001 trust patch | `uv run --extra test pytest -m aqua -k "trust or pages or sort or formula or keynote_slides"` | open-file refusal on real Numbers; Pages replace keeps other paragraphs' formatting; app routes still pass with the new runner and backup folder | ✅ 2026-10-13: all pass. A first run hit -1712 on Pages template creation; same tests passed on old and new code once a Pages dialog was cleared (environmental). -1712 now maps to AppTimeoutError |

## Re-analyse (decisions to revisit with new evidence)

| Item | Why it's here | Revisit when |
|---|---|---|
| Pages per-paragraph replace keeps formatting (trap P3 "agrees, partly") | Whole feature 001-US2 rests on it; fallback is refuse-unless-`reset_formatting` | after the live check |
| Numbers chart creation | Scripting can place a chart but we found no way to give it a table's data | if Numbers adds `add chart`, or someone shows a data link that works |
| Backup location moved out of synced folders | Users who look for `<file>.backups` in Finder | after a release cycle; consider a "show backups" helper |
| Open-document guard cost | One app query per write when the app runs | if users report slowness |
| Formula checks on comma-decimal locales | Untested; may false-fail | after a live check on such a locale |
| Hermes plugin vs skills.sh only | Small audience; skills.sh may be enough | after 30-day metrics |
| keynote_slides / pages_io runners on `safety.run_jxa` | They carry no secrets, so they kept their own timeout handling in 2.6.1 | next time those modules change |
| Same-second backup numbering | Found by the new prune test and fixed (never reuse a pruned name) | — (fixed, keep the test) |

## Parked: Big Bets (later, probe first)

| Item | Why parked |
|---|---|
| Edit the document while it's open | Biggest friction remover, but needs careful app-state handling |
| Slide shapes, position, align, resize | Real design gap; needs probes for what Keynote scripts reliably |
| Anthropic directory submission (after a clean-Mac `.mcpb` test) | Owner deferred; prerequisite is a clean-Mac install test |

## Out: Traps (not doing)

UI scripting to fake Pages tables or Numbers charts · round-trip conversion to pptx/xlsx/docx
and back · Apple-blocked features (builds/animations, pivots, conditional formatting) ·
chasing the competitor's tool count · default-on telemetry.

Dropped 2026-12-28 (archived on the board): `iwork_feedback` (issue templates and Discussions cover it) · Homebrew tap and docs site.

## 30-day targets (from 2026-10-12)

| Metric | Baseline | Target | Latest |
|---|---|---|---|
| Damaged-file reports | 0 | 0 | 0 |
| GitHub stars | 2 | 50 | 5 |
| Unique visitors / 14 days | 59 | 400 | 25 (2026-12-21) |
| PyPI downloads / month | unknown | 500 | 505 |
| `.mcpb` downloads | 0 | 50 | 27 |
| Directory listings | 3 (Registry, Glama, awesome list) | 9+ | 7 (+ Hermes, skills.sh, mcpservers.org, cursor.directory) |
| Issues/Discussions from others | 0 | 5 | 1 |

## Log

- 2026-10-12: Review by product engineer, PM and CPO agents; constitution 1.0.0; specs 001–006 written; GIF production started.
- 2026-10-12: 001 built (36 regression tests); 002 mostly built. Examples made neutral, with a guard test. New bug found by the prune test: same-second backups reused pruned names (fixed).
- 2026-10-13: v2.6.1 released (trust patch + front door + demo).
- 2026-12-28: Board reviewed against code, releases and directory pages. Three items done, two dropped, two added; launch posts are no longer tracked here; visibility work moved ahead of 003.
- 2026-12-28: Library updates, 003 and the Numbers part of 006 built and tested without the apps. The new slide and formula calls wait for a live run.
- 2026-12-29: Live run passed: a full slide with Arabic text and notes, a deck reorder, a batch of formulas. Numbers chart probe done.
- 2026-12-29: v2.7.0 released: the design kits, 003 and the Numbers part of 006 in one version instead of three.
