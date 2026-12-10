# Design: Reading `science/` from Telegram

**Status:** Built · **Date:** 2026-12-10 · **Branch:** `science-page`

## 1. The problem

It is Tuesday evening. The athlete is on their phone, planning tomorrow's lift or checking a
deload rule written in their own `science/` guidelines (for example a 36 KB hybrid season manual
with six multi-column tables, or a menopause exercise prescription).

Today those files live only on the host (`config.science_dir`) and in the coach's prompt. In
Telegram the athlete can read their calendar, their goals and mesocycles, and their progress,
all on encrypted Telegram Mini App pages (`DESIGN_miniapp_storage.md`). They have no way to read
their own `science/` files without opening SSH or a laptop.

Dumping a 36 KB Markdown manual into plain chat messages does not work: Telegram caps messages
at 4,096 characters, breaks Markdown tables, and floods the conversation.

## 2. The rule

- **Guidelines live inside "🎯 Goals & plan" as a second tab.** The reply keyboard stays six
  buttons; the rules that govern the plan sit next to the plan itself.
- **Only the athlete's `science/` folder is shown.** Built-in guidelines
  (`stamind/coach/science/`, `stamind/strength/progression.md`) are not included.
- **Nothing changes when `science/` is empty or pages are not published.** No empty tab, no
  error, no extra bytes in the keyboard button's address.
- **Read-only.** The page changes nothing on disk or in the database, like Calendar, Plan and
  Progress.

## 3. The page

`miniapp/plan.html` gains a two-tab bar in its header, using the same `.choices` / `.choice`
strip that `miniapp/progress.html` already styles in `miniapp/calendar.css`:

```
[ Plan | Guidelines ]
```

The page opens on **Plan** at once from the button's `#c=` snapshot, identical to today. The
tab bar is hidden on load. Once `plan.js` downloads the encrypted `plan` file from the bucket
(`storage.PLAN`) and sees a non-empty `file.docs` (§4), the tab bar appears. On an offline open,
on an instance without published pages, or for an athlete whose `science/` folder has no `*.md`
files, the tab bar never appears.

### 3.1 Switching tabs

`file.docs` arrives atomically inside `storage.PLAN`, so **Guidelines** needs no second network
request, no loading spinner, no separate error state, and no second `#stamp` merge.

- Tapping **Guidelines** hides `#plan-view`, shows `#science-view`, renders the active document
  from `file.docs` already in memory, updates **📑 Sections**, and scrolls to the top.
- Tapping **Plan** hides `#science-view` and **📑 Sections**, shows `#plan-view`, and scrolls to
  the top.

### 3.2 One document vs. several documents

- **One `.md` file in `science/`**: the page renders it directly with no file picker.
- **Two or more `.md` files**: a full-width button sits at the top of `#science-view` showing
  the active document's title (`📄 <title> ▾`). Tapping it opens `#row-sheet` (the bottom sheet
  `plan.html` already uses for mesocycle and goal details) listing every document in filename
  order. Tapping a document closes the sheet, renders that document, and scrolls to the top.

Document titles are derived in `miniapp/science_logic.js` (`docTitle(name, body)`): the plain
text of the first `#` heading (using the same parser and inline-stripper that builds the TOC,
skipping fenced code blocks), falling back to `name` without `.md` with `_` and `-` replaced by
spaces and capitalized.

### 3.3 Jump-to-section menu (TOC)

When **Guidelines** is active and the active document has two or more headings (`#`, `##` or
`###`), a **📑 Sections** button appears on the right side of `.head-sub` opposite `#stamp`
(`.head-sub { align-items: center }` and `margin-left: auto` on the button). Switching back to
**Plan** hides the button.

Tapping **📑 Sections** opens `#row-sheet` with every `#`, `##` and `###` heading in document
order, indented by level. Tapping a heading closes the sheet and calls `scrollIntoView` on that
heading, with CSS `scroll-margin-top: 150px` on headings so they clear the sticky header.

### 3.4 Markdown rendering

`miniapp/science_logic.js` parses raw Markdown into a small block/inline tree with zero
third-party libraries and zero build step, matching the rest of `miniapp/`. `miniapp/plan.js`
walks that tree and builds DOM nodes exclusively through `document.createElement` and
`textContent` — never `innerHTML` — so raw HTML inside a document renders as literal text and
cannot inject scripts.

Supported constructs (covering the Markdown features in real `science/` manuals and
`science.samples/`):

- **Blocks**: headings `#`–`######` (each assigned a deterministic id `s-0`, `s-1`, …; `#`–`###`
  collected into the TOC), paragraphs, unordered lists (`[-*]\s+`) and ordered lists
  (`\d+[.)]\s+`) with arbitrary nesting by indentation and soft-wrapped continuation lines, GFM
  pipe tables, blockquotes (`> ...`), horizontal rules (`---`, `***`, `___`), and fenced code
  blocks (` ``` `).
- **Inline**: backslash escapes (`\.`, `\+`, `\=`, `\>`, `\<`, `\[`, `\]`, `\-`, `\~`, `\#`,
  `\*`, `\_`, `` \` ``, `\\`, common in Google Docs Markdown exports), `**bold**`, `*italic*`
  and word-boundary `_italic_` (so snake_case identifiers like `strength_aim` stay literal),
  `` `inline code` ``, and `[label](url)` links restricted to `http://` and `https://`.
- **Tables**: every `<table>` sits inside `<div class="md-table-wrap">` with `overflow-x: auto`
  so wide schedules (6–9 columns) scroll sideways cleanly on a phone.
- **External links**: detect Telegram via
  `const inTelegram = Boolean(tg && tg.platform && tg.platform !== "unknown")` (as
  `miniapp/app.js` does); clicking an `http(s)` link calls `tg.openLink(url)` when
  `inTelegram && typeof tg.openLink === "function"`, else opens with
  `target="_blank" rel="noopener"`.

## 4. Bucket file and freshness

### 4.1 One reader for coach and Telegram

`stamind/page_files/sync.py::build()` reads `science/` via
`stamind.plan_inputs.athlete_science_documents()` — the exact reader used by the coach prompts
and the plan staleness check (`DESIGN_plan_staleness.md §11`). It reads top-level `*.md` files
in `config.science_dir` in sorted filename order.

### 4.2 Inside the existing `plan` bucket file

`plan_page.plan_file(cal, at, docs=None)` already builds the encrypted `plan` bucket file
(`storage.PLAN`) with `"today": cal.today`, so `plan` already uploads once a day at midnight
(plus goal or mesocycle edits). `science/` is bounded by the coach's system prompt context —
even a 36 KB manual compresses to ~14.5 KB with `zlib`, smaller than a calendar month file
(15.6 KB) and half of `progress` (29 KB) — and only `plan.html` reads it. Because `plan.js`
draws **Plan** immediately from the button's `#c=` snapshot while `storage.PLAN` downloads in
the background, carrying `docs` inside `plan` adds zero first-paint delay and eliminates a
second file, a presence flag, an upload-order race, and a second fetch.

- When `docs` is non-empty, `plan_file` adds:
  ```json
  "docs": [
    { "name": "hybrid_season_plan.md", "body": "..." }
  ]
  ```
- When `docs` is empty or `None`, `"docs"` is omitted. Deleting the last file in `science/`
  drops `"docs"` from `plan` on the next command, immediately overwriting the bucket blob so no
  old text remains.
- `plan_url()` is untouched, so the Telegram reply keyboard's 9.9 KB URL budget pays zero bytes.

### 4.3 How edits reach Telegram

It is Wednesday morning. The athlete edits `science/hybrid_season_plan.md` on `vm`.

`stamind_cli.py::_dispatch_then_refresh` runs `page_files.after_command()` after every CLI
command, including the bot's daytime `sm bot garmin-check` poll (every `garmin.poll_minutes`).
`sync._upload_changes` hashes the unstamped `plan` JSON (`fingerprint()`), sees the change, and
uploads the updated `plan` blob. When nothing in `plan` or `science/` changed, `plan` is skipped
and costs zero network calls. At night, an edit lands on the next command (for example
`./sm status` or the morning push).

## 5. Not handled

- **Subdirectories under `science/`**: `plan_inputs.science_documents()` reads top-level `*.md`
  only, and Telegram matches what the coach reads.
- **Empty, non-UTF-8, or unreadable `.md` files in `science/`**: handled as
  `plan_inputs.science_documents()` handles them (empty files render blank; unreadable files are
  skipped and reported on stdout).
- **Unsupported Markdown constructs** (in-page text search, images, LaTeX math `$...$` /
  `$$...$$`, footnotes, task checkboxes, raw HTML): rendered literally as text.
- **Chat router intent**: tabs inside existing pages (such as Progress's Intensity or Strength
  tabs) have no dedicated router intent; the athlete opens **🎯 Goals & plan** directly.
- **Live file watcher on `vm`**: updates ride along `after_command()`.

## 6. Build order

One landing. Every piece is small and self-contained; shipping `docs` in `plan` without the tab
shows nothing, and shipping the tab without `docs` leaves the tab hidden.

1. **Test isolation**: pin `config.data["science_dir"]` to an empty temp directory in
   `tests/__init__.py` so tests never read the operator's live `science/` symlink.
2. **Bucket payload**: pass `athlete_science_documents()` into `plan_page.plan_file()` in
   `stamind/page_files/sync.py`.
3. **Markdown parser and Guidelines tab**: `miniapp/science_logic.js`, `miniapp/plan.html`,
   `miniapp/plan.js`, `miniapp/calendar.css`.
4. **Docs and tests**: `docs/ARCHITECTURE.md`, `designs/DESIGN_miniapp_storage.md`, Python
   tests, Node tests.

## 7. Code

- **`tests/__init__.py`**: point `config.data["science_dir"]` at an empty temp directory cleaned
  up at exit, matching `logging.dir` and `google.storage_bucket`.
- **`stamind/cli/render/plan_page.py`**: add optional `docs: Optional[Dict[str, str]] = None`
  to `plan_file()`; include `"docs": [{"name": k, "body": v} for k, v in sorted(docs.items())]`
  when non-empty.
- **`stamind/page_files/sync.py`**: pass `plan_inputs.athlete_science_documents()` into
  `plan_page.plan_file()` inside `build()`.
- **`miniapp/science_logic.js`** (new): pure Markdown parser (`parseMarkdown`) returning
  `{ blocks, headings }` plus `docTitle(name, body)`, under `node --test`, imported by
  `miniapp/plan.js` as `./science_logic.js?v=dev` so `.github/workflows/pages.yml` cache-busts
  it at deploy.
- **`miniapp/plan.html`**, **`miniapp/plan.js`**, **`miniapp/calendar.css`**: tab bar (shown
  when `file.docs` is non-empty), DOM Markdown renderer, `inTelegram` link opener, scrollable
  table wrapper, Sections TOC sheet with `scroll-margin-top: 150px`, and multi-document picker
  sheet.
- **Docs**: `docs/ARCHITECTURE.md` (§17 `plan.html` / `plan_page.py`) and
  `designs/DESIGN_miniapp_storage.md` (§4 `plan` row updated to mention `science/` documents).

## 8. Tests

- **Python (`tests/test_page_files.py`)**:
  - `plan_file` includes sorted `docs` (`name` and `body`) when `science/` has files and omits
    `"docs"` when empty.
  - `after_command()` re-uploads `plan` when a file in `science/` is added, edited or removed,
    and omits `"docs"` when the last file is removed.
- **Node (`miniapp/tests/science.test.mjs`, new)**:
  - `docTitle`: first `#` heading with inline markup stripped (ignoring `#` inside fenced code
    blocks), and filename fallback when no `#` heading exists.
  - Headings (`#`–`######`) and TOC extraction (`#`–`###`, stripped inline markup, stable ids).
  - Paragraphs, nested bullet and ordered lists (multi-space markers and soft-wrapped
    continuations), GFM pipe tables, blockquotes, horizontal rules, fenced code blocks.
  - Inline bold, italic, word-boundary `_italic_`, inline code, Google Docs backslash escapes,
    `http(s)` links, and rejection of non-http(s) URLs (`javascript:`, `data:`).
  - Raw HTML and LaTeX math rendered as plain text tokens.
  - Parsing real fixtures from `science.samples/`.

## 9. After landing

Pushing `main` publishes the updated `miniapp/` files to GitHub Pages
(`.github/workflows/pages.yml`). On `vm`, pull `main` and run `./sm status --no-pull` (and
`./piupiu-sm.sh status --no-pull`) so the `plan` file re-uploads with `docs`. No bot restart,
no `sm data publish`, and no schema migration are needed.

## Decisions Log

| # | Topic | Decision | Why | Source | Date |
|---|---|---|---|---|---|
| D1 | Entry point in Telegram | Second tab ("Guidelines") inside "🎯 Goals & plan" | Keeps the 6-button keyboard clean; rules sit beside the plan they govern; hidden when empty | Athlete | 2026-12-10 |
| D2 | Document scope | Only the athlete's `science/` folder (`config.science_dir`) | Matches what the athlete asked to read; built-in docs stay out | Athlete | 2026-12-10 |
| D3 | Long-doc navigation | Rendered Markdown + jump-to-section sheet (TOC) | 36 KB manuals with wide tables need clean formatting and quick jumps without search bloat | Athlete | 2026-12-10 |
| D4 | Bucket storage | Embed `docs` inside the existing `plan` bucket file | `plan` already uploads daily; 36 KB compresses to ~14.5 KB; eliminates a second file, upload-order races, and a lazy fetch state machine | Design | 2026-12-10 |
| D5 | Markdown parser | Pure JS in `miniapp/science_logic.js`, DOM built with `textContent` | Zero new Python or JS dependencies; matches `miniapp/*_logic.js` pattern; safe against HTML injection | Design | 2026-12-10 |
