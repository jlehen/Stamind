# Design: Markdown for macrocycle strategy and mesocycle focus

**Status:** Draft · **Date:** 2026-12-12 · **Branch:** `markdown-plan`

Ask the coach inside `plan generate` to write each macrocycle's `strategy` and each mesocycle's
`focus` in Markdown, show each goal's macrocycle `strategy` inside its goal sheet on Telegram's
"Goals & plan" Mini App, and render both fields as Markdown across the Mini Apps, the read-only
Web Dashboard, and the Terminal CLI.

Builds on `DESIGN_calendar_miniapp.md` (§3.7), `DESIGN_miniapp_storage.md` (§4, §7),
`DESIGN_science_page.md` (§3.4), `DESIGN_keep_past_plans.md` (§4.1–§4.2), and
`DESIGN_prompt_structure.md` (§2).

---

## 1. The problem

It is Wednesday evening. The operator runs `sm plan generate` for a four-month ski-mountaineering
goal. The coach writes a 3.5 KB macrocycle `strategy` and six 1.5 KB mesocycle `focus` blocks.

Today the prompt gives no formatting guidance for `strategy` or `focus`. The model invents
ALL-CAPS paragraph headers (`WEEKLY TEMPLATE (about 9 h):`, `KEY RULES THROUGH THE WINTER:`) and
mixed bullet lists in plain text. Every surface displays them poorly:

- On Telegram's **🎯 Goals & plan** (`miniapp/plan.html`) and **📈 Progress** (`progress.html`,
  Intensity → By mesocycle), a mesocycle's `focus` renders inside `<p class="line">` as one plain
  text wall with `white-space: pre-wrap`. Meanwhile, `miniapp/plan.js` already ships a pure
  Markdown parser (`miniapp/science_logic.js`) and DOM renderer for its Guidelines tab.
- A goal's macrocycle `strategy` does not appear anywhere in Telegram's **🎯 Goals & plan**.
  Tapping a goal opens only its one-line summary and description.
- On the read-only Web Dashboard (`static/index.html`), `#strategy-philosophy` and
  `#cycle-details-focus` write raw strings via `.innerText`, so Markdown syntax would show
  literally.
- On the Terminal CLI, `sm plan show -v` prints each mesocycle's `focus` via `print_indented`,
  which calls `textwrap.wrap()` and strips every newline — collapsing all headings and bullet
  lists into a single solid paragraph. `sm status` and `sm plan generate` preserve newlines via
  `wrap_text`, but do not style Markdown or align Markdown tables. `sm progress intensity
  --mesocycles` wraps the entire `focus` inside one quoted header string at 48 columns.

---

## 2. The rule

- **`plan generate` writes Markdown for `strategy` and `mesocycles[].focus`.** It uses `###`
  headings (never `#` or `##`), short paragraphs, bullet or numbered lists, `**bold**` for key
  targets or rules, and a compact Markdown table only when clearer than prose.
- **Short labels stay plain text.** `macrocycles.summary`, `mesocycles.summary`, and
  `mesocycles.name` stay plain text with no Markdown.
- **No schema migration and no backfill.** `macrocycles.strategy` and `mesocycles.focus` are
  already `TEXT` columns. Existing plain-text plans stay untouched and render cleanly as Markdown
  paragraphs and lists; future `plan generate` runs write Markdown.
- **One browser Markdown parser, zero HTML injection.** Both Telegram Mini Apps and the read-only
  Web Dashboard share `miniapp/science_logic.js` and a new DOM builder `miniapp/md_dom.js`. Every
  DOM node is built with `document.createElement` and `textContent`, never `innerHTML`.
- **Goal sheets carry macrocycle strategy on "Goals & plan" (D1).** The encrypted `plan` bucket
  file attaches each goal's active macrocycle `summary` (`m`) and full `strategy` (`s`). Tapping
  any goal (upcoming, completed, or called off) shows its **Plan strategy** rendered as Markdown.
  The keyboard button URL (`plan_url`) stays untouched (zero extra bytes).
- **Terminal CLI renders Markdown with ANSI styling (D2).** A zero-dependency module
  (`stamind/markdown_cli.py`) renders the same Markdown subset with ANSI headings, bold, italic,
  inline code, indented lists, blockquotes, horizontal rules, and aligned tables on a TTY,
  degrading cleanly to structured plain text off-TTY or under `NO_COLOR`.

---

## 3. Coach prompt (`plan generate`)

In `stamind/coach/engine/planning.py::_plan_generate_strategy()`, update `## RESPONSE FORMAT`:

- **`"strategy"`:** Ask for the overall periodization strategy in Markdown using `###` headings
  (never `#` or `##`), short paragraphs, bullet lists, `**bold**` for key targets or rules, and a
  compact Markdown table only when it is clearer than prose.
- **`"focus"`:** Ask for each mesocycle's key focus and description in Markdown using the same
  constructs (`###` headings, never `#` or `##`, bullet lists, `**bold**`, compact tables only
  when helpful).
- **`"summary"` (macrocycle and mesocycle) and `"name"`:** Explicitly keep plain text with no
  Markdown.

**Why headings start at `###` and never `#` or `##`.** `strategy` and `focus` are re-injected
verbatim into downstream prompts (`coach/engine/prompt.py::_build_system_prompt`,
`planning.py::_previous_strategy_section`, `planning.py::_plan_reshape_verdict`, and
`retrospective.py::_retrospective_writer`), where every top-level section uses `## SECTION NAME`
(`DESIGN_prompt_structure.md` §2). Starting plan headings at `###` prevents plan text from
colliding with prompt sections. Visually, both the Mini App sheet header and the Web Dashboard
card header are already `<h2>`, so `###` sits naturally beneath them.

`### SAYING WHAT MOVED` and `### THE MESOCYCLE ALREADY UNDER WAY` stay unchanged: an opening
paragraph before the first `###` heading and an existing plain-text in-flight mesocycle carried
forward verbatim are both valid Markdown. No prompt section heading is added or renamed, so
`DESIGN_prompt_structure.md` §4 stays unchanged.

---

## 4. Plan bucket file and Telegram Mini Apps

### 4.1 Carrying each goal's macrocycle strategy in `plan`

- **`stamind/calendar_days.py`:** Add `macrocycles: Dict[int, Dict[str, Any]] = {}` to `Calendar`
  (keyed by `objective_id`). In `gather()`, look up `dbh.get_macrocycle_for_objective(g["id"])`
  for every goal in `goals` and `called_off_goals`. Calling a goal off archives the objective row
  while keeping its macrocycle `status = 'active'` (`DESIGN_keep_past_plans.md` §2.1), so
  upcoming, completed, and called-off goals all resolve their plan through the same reader.
- **`stamind/cli/render/plan_page.py`:** Add `with_strategy: bool = False` to `_goal_rows(cal,
  with_strategy=False)`:
  - `snapshot()` and `plan_url()` pass `with_strategy=False`, keeping Telegram's 2 KB button URL
    budget untouched.
  - `plan_file()` passes `with_strategy=True`. For each goal that has a macrocycle in
    `cal.macrocycles`, emit `"m": macro["summary"].strip()` when non-empty and
    `"s": macro["strategy"].strip()` when non-empty (unwrapped, matching mesocycle `"f"`).
  - Neither `"m"` nor `"s"` collides with existing goal keys (`t`, `d`, `x`, `k`, `c`).
- `page_files/sync.py::after_command()` fingerprints the unstamped `plan` JSON, so any `plan
  generate` or `plan rollback` uploads the updated `plan` file automatically.

### 4.2 Shared browser Markdown renderer (`miniapp/science_logic.js` + `miniapp/md_dom.js`)

- **`miniapp/science_logic.js`:** Add pure export `stripMarkdown(text)` that walks
  `parseMarkdown(text).blocks` and joins the plain text of every block with single spaces, for
  single-line excerpts.
- **`miniapp/md_dom.js` (new):** Move `appendInline`, `renderList`, and `renderBlock` out of
  `miniapp/plan.js` (lines 115–215) into one ES module importing `{ parseMarkdown }` from
  `./science_logic.js?v=dev` (cache-busted at deploy by `.github/workflows/pages.yml`).
  - `appendMarkdownBlocks(parent, blocks, { headingIds = false, onOpenLink = null } = {})`
  - `renderMarkdown(text, { className = "md", headingIds = false, onOpenLink = null } = {})`
  - Builds DOM strictly with `document.createElement`, `document.createTextNode`, and
    `textContent` — never `innerHTML`. External `http(s)` links call `onOpenLink(url)` when
    provided (Telegram's `tg.openLink`), else open with `target="_blank" rel="noopener"`.

### 4.3 "Goals & plan" (`miniapp/plan_logic.js`, `plan.js`, `calendar.css`)

- **`miniapp/plan_logic.js`:**
  - `planRows(snapshot)` copies `strategySummary: goal.m || ""` and `strategy: goal.s || ""` onto
    each goal row.
  - `rowSheet(row)` returns structured fields separating plain lines from Markdown:
    - Mesocycle: `{ title: row.name, lines: [row.span, row.summary].filter(Boolean),
      markdown: row.long || "" }`.
    - Goal: `{ title, lines: [row.text, row.description].filter(Boolean), section: row.strategy
      ? { heading: "Plan strategy", summary: row.strategySummary || "", markdown: row.strategy }
      : null }`.
- **`miniapp/plan.js`:**
  - `renderScience()` delegates to `md_dom.appendMarkdownBlocks(..., { headingIds: true,
    onOpenLink })`, removing ~90 duplicated lines.
  - `openSheet(row)` renders `found.lines` as `<p class="line">`. If `found.markdown` is present,
    it appends `<hr class="sheet-divider">` (when preceded by lines) and
    `renderMarkdown(found.markdown, { className: "md md-sheet", onOpenLink })`. If `found.section`
    is present, it appends `<hr class="sheet-divider">`, `<h3 class="part">Plan strategy</h3>`, an
    optional `<p class="line">` for `section.summary`, and `renderMarkdown(section.markdown, {
    className: "md md-sheet", onOpenLink })`.
- **`miniapp/calendar.css`:** Add `.sheet-divider` and `.md-sheet` rules (tight vertical padding,
  zero top margin on first child, `var(--accent)` on `h3`) so Markdown fits cleanly inside bottom
  sheets.

### 4.4 Progress Intensity sheet (`miniapp/progress.js`)

- Import `renderMarkdown` from `./md_dom.js?v=dev`.
- In `showZoneMesocycles()`, pass `{ title: item.name, lines: [item.dates],
  markdown: item.focus || "" }` to `openSheet()`.
- In `openSheet(sheet)`, render `sheet.lines` as `<p class="line">` and, when `sheet.markdown` is
  non-empty, append `<hr class="sheet-divider">` and `renderMarkdown(sheet.markdown, {
  className: "md md-sheet", onOpenLink })`. (`progress.html` already loads `calendar.css`.)

---

## 5. Read-only Web Dashboard

- **`stamind_web.py`:** Add one read-only GET route allow-listing the two shared Markdown modules:
  `GET /miniapp/<filename>` returns `send_from_directory("miniapp", filename)` when `filename in
  ("science_logic.js", "md_dom.js")`, else `404`. Stays GET-only (`tests/test_web.py::TestReadOnly`)
  and adds no forbidden imports (`tests/test_layering.py`).
- **`static/index.html`:**
  - Change `<p id="strategy-philosophy"></p>` to `<div id="strategy-philosophy"
    class="md-body"></div>` (block elements like `<h3>`, `<ul>`, and `<table>` are invalid HTML
    inside `<p>`).
  - Add `md-body` to `<div class="cycle-details-focus md-body" id="cycle-details-focus"></div>`.
  - Add a `<script type="module">` importing `renderMarkdown` from `/miniapp/md_dom.js` and
    `stripMarkdown` from `/miniapp/science_logic.js` and exposing them on `window.stamindMarkdown`.
    Module scripts execute deferred before `DOMContentLoaded`, when `dashboard.js` calls
    `fetchStatus()`.
- **`static/common.js`, `static/dashboard.js`, `static/plan.js`:**
  - `common.js`: add `renderMarkdownInto(el, text)` (renders with `window.stamindMarkdown` when
    ready, falling back to `textContent`) and `plainMarkdownExcerpt(text, maxLen)`.
  - `dashboard.js`: render `data.macrocycle.strategy` into `#strategy-philosophy` with
    `renderMarkdownInto`.
  - `plan.js`: render `m.focus` into `#cycle-details-focus` with `renderMarkdownInto`. In
    `loadPlanVersions()`, prefer `v.summary` when non-empty, else `plainMarkdownExcerpt(v.strategy,
    90)`.
- **`static/style.css`:** Add `.md-body` rules matching the dark glass theme (headings, lists,
  paragraphs, bold, inline `code`, blockquotes, horizontal rules, and scrollable `.md-table-wrap`
  tables).

---

## 6. Terminal CLI and plan diff

### 6.1 `stamind/markdown_cli.py` (new)

Pure standard library plus `stamind.text` (~180 lines, zero new dependencies, no database or
network imports).

- **`render_markdown(text: str, width: Optional[int] = None, indent: str = "") -> str`:**
  Parses the same Markdown subset as `miniapp/science_logic.js`:
  - Headings `#`–`######`: `#`–`###` in `bold(cyan(...))`, `####`–`######` in `bold(...)`.
  - Inline spans: backslash escapes, `` `code` `` in `cyan`, `**bold**` in `bold`, `*italic*` and
    word-boundary `_italic_` in ANSI italic (`colorize(..., "\033[3m")`), `[label](url)` as
    `label (url)` with `cyan` URL (only `http(s)` URLs).
  - Paragraphs: wrapped to `content_width = max(20, width - len(indent))` via ANSI-aware wrapping
    (`visible_len`).
  - Nested unordered (`-`, `*`) and ordered (`1.`, `1)`) lists: bullets drawn as `• ` (nested by
    2 spaces per level) with hanging indent on wrapped continuations.
  - Blockquotes (`> ...`): prefixed with `gray("│ ")` and wrapped cleanly.
  - Horizontal rules (`---`, `***`, `___`): `gray("─" * min(40, content_width))`.
  - Fenced code blocks (` ``` `): indented and colored `gray`, lines kept verbatim.
  - GFM pipe tables: rendered via `stamind.text.render_table` (measuring total natural width
    against `content_width`, switching to `narrow=True` stacked records when the columns would
    overflow `content_width`).
  - Every non-blank output line is prefixed by `indent` and respects `width` (measured by
    `visible_len`). Off-TTY or under `NO_COLOR`, `stamind.text` strips ANSI codes automatically
    while keeping headings, bullets, quotes, rules, and aligned tables readable.
- **`strip_markdown(text: str) -> str`:** Strips Markdown markers into plain text for single-line
  excerpts.

### 6.2 CLI surfaces updated

- **`stamind/cli/plans/show.py`:** Under `-v` (`verbose >= 1`), render `macrocycle['strategy']`
  with `render_markdown(strategy, width=width, indent="  ")` under `Macrocycle Strategy:` and each
  mesocycle's `focus` with `render_markdown(detail, width=width, indent=pad)` (fixing the bug
  where `print_indented` collapsed all newlines). Non-verbose output keeps printing plain
  `summary`.
- **`stamind/cli/plans/generate.py`:** In `print_new_strategy()`, render `strategy` and each
  mesocycle's `focus` with `render_markdown(..., width=width, indent="  ")`.
- **`stamind/cli/status.py`:** Under `Active Mesocycle`, render `active_meso['focus']` with
  `render_markdown(..., width=default_wrap_width(), indent="  ")` under `Cycle Focus:`.
- **`stamind/cli/progress_zones.py`:** In `render_mesocycle_section()` (`sm progress intensity
  --mesocycles`), pass `with_focus=False` to `mesocycle_report(...)` and insert
  `render_markdown(meso["focus"], width=TABLE_WIDTH, indent="  ").splitlines()` right after the
  mesocycle's header line, keeping every line within `TABLE_WIDTH = 48`.
- **`stamind/cli/plans/versions.py`:** In `run_plan_versions()`, build the 70-character excerpt
  from `v.get('summary')` when non-empty, else `strip_markdown(v.get('strategy') or "")`.

### 6.3 Plan diff (`stamind/plan_versions.py`)

In `split_sentences(text)`, split on newline boundaries first, then split each non-empty line on
`_SENTENCE_SPLIT`. Plain single-paragraph prose splits identically to today, while Markdown
headings, bullet items, and table rows diff as separate units in `plan diff` and `/api/plan/diff`
instead of gluing onto the next paragraph.

---

## 7. Not handled

- **Existing plans in the database:** Left untouched; plain text already renders cleanly as
  Markdown paragraphs and lists, and new `plan generate` runs will write Markdown.
- **Unsupported Markdown constructs** (images, LaTeX math, footnotes, task checkboxes, raw HTML):
  Rendered literally as text, matching `DESIGN_science_page.md` §5.
- **Offline button URL (`plan_url`) macrocycle strategy:** Omitted from `#c=` to keep Telegram's
  2 KB budget untouched; full strategy arrives with the `plan` bucket file.
- **`analytics/mesocycle_report.py::format_header`:** Only prompt callers use `with_focus=True`
  once `progress_zones.py` switches to `with_focus=False`; LLMs read Markdown natively.

---

## 8. Touch points

| File | Change |
|---|---|
| `stamind/coach/engine/planning.py` | Ask for Markdown (`###` headings, never `#`/`##`) on `strategy` and `mesocycles[].focus`; keep `summary` and `name` plain text. |
| `stamind/calendar_days.py` | Add `macrocycles` dict to `Calendar`, populated in `gather()` for active, completed, and called-off goals. |
| `stamind/cli/render/plan_page.py` | Include goal macrocycle `m` (summary) and `s` (strategy) in `plan_file()` only (`with_strategy=True`). |
| `miniapp/science_logic.js` | Export `stripMarkdown(text)`. |
| `miniapp/md_dom.js` | New shared DOM Markdown renderer extracted from `miniapp/plan.js`. |
| `miniapp/plan_logic.js` | Carry `strategySummary` / `strategy` on goal rows; return structured `markdown` / `section` from `rowSheet()`. |
| `miniapp/plan.js` | Reuse `md_dom.js` for Guidelines tab, mesocycle `focus` sheet, and goal `Plan strategy` sheet. |
| `miniapp/progress.js` | Reuse `md_dom.js` to render mesocycle `focus` in the Intensity → By mesocycle sheet. |
| `miniapp/calendar.css` | Add `.md-sheet` and `.sheet-divider` styles for bottom sheets. |
| `stamind_web.py` | Add read-only `GET /miniapp/<filename>` allow-listing `science_logic.js` and `md_dom.js`. |
| `static/index.html`, `common.js`, `dashboard.js`, `plan.js`, `style.css` | Render `#strategy-philosophy` (`<div>`) and `#cycle-details-focus` as Markdown via `md_dom.js`; clean version excerpts. |
| `stamind/markdown_cli.py` | New zero-dependency ANSI Markdown renderer and `strip_markdown`. |
| `stamind/cli/plans/show.py`, `generate.py`, `versions.py`, `cli/status.py`, `cli/progress_zones.py` | Render `strategy` and `focus` via `markdown_cli.render_markdown`; clean `plan versions` excerpt. |
| `stamind/plan_versions.py` | Line-aware `split_sentences` so Markdown headings and bullets diff cleanly. |
| `docs/ARCHITECTURE.md`, `designs/DESIGN_miniapp_storage.md`, `designs/DESIGN_calendar_miniapp.md` | Document `markdown_cli.py`, `md_dom.js`, `GET /miniapp/<filename>`, and goal macrocycle strategy in `plan`. |

---

## 9. Tests

- **Python (`tests/test_markdown_cli.py`, new):** Headings, paragraphs, nested lists with hanging
  indents, inline bold/italic/code/escapes/links (keeping `snake_case`), blockquotes, horizontal
  rules, fenced code, wide and narrow pipe tables, `visible_len <= width`, TTY ANSI vs. non-TTY
  plain fallback, and `strip_markdown`.
- **Python (updated):**
  - `tests/test_page_files.py`: `plan_file` carries goal `m` and `s` (upcoming, completed,
    called-off); `plan_url` / `snapshot` omit them.
  - `tests/test_cli_plans.py`: `plan generate` prompt asks for Markdown (`###`, not `#`/`##`) and
    plain summaries; `plan show -v`, `plan generate` preview, `plan versions`, and `plan diff` on
    Markdown text.
  - `tests/test_cli_progress_zones.py`: Markdown `focus` renders under `TABLE_WIDTH = 48`.
  - `tests/test_web.py`: `GET /miniapp/science_logic.js` and `GET /miniapp/md_dom.js` return 200;
    other names return 404; `TestReadOnly` and `test_layering.py` pass.
- **Node (`miniapp/tests/`):**
  - `science.test.mjs`: tests for `stripMarkdown`.
  - `plan.test.mjs`: `planRows` and `rowSheet` return structured `markdown` for mesocycles and
    `section` (`Plan strategy`) for goals (with and without a plan, including called-off goals).

---

## Decisions Log

| # | Topic | Decision | Why | Source | Date |
|---|---|---|---|---|---|
| D1 | Macrocycle strategy on Telegram's "Goals & plan" | Show each goal's macrocycle strategy (rendered as Markdown) inside its goal sheet, loaded from the `plan` bucket file | Supports upcoming, completed, and called-off goals cleanly without cluttering the timeline or adding bytes to the button URL | Author | 2026-12-12 |
| D2 | Terminal CLI Markdown rendering | Zero-dependency ANSI Markdown renderer (`stamind/markdown_cli.py`) with clean non-TTY fallback | Styles headings, bold, code, lists, and tables on terminals without adding packages, and fixes `print_indented` stripping newlines | Author | 2026-12-12 |
| D3 | Existing plans in the database | Leave as-is (no migration, no backfill script) | Plain text already renders cleanly as Markdown paragraphs and lists; future `plan generate` runs write Markdown | Author | 2026-12-12 |
