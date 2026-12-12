# Design: Markdown for macrocycle strategy and mesocycle focus

**Status:** Implemented · **Date:** 2026-12-12 · **Branch:** `markdown-plan`

Ask the coach inside `plan generate` to write each macrocycle's `strategy` and each mesocycle's
`focus` in Markdown, show each goal's macrocycle `strategy` inside its goal sheet on Telegram's
"Goals & plan" Mini App, and render both fields as Markdown across the Mini Apps, the read-only
Web Dashboard, and the Terminal CLI.

Builds on `DESIGN_calendar_miniapp.md` (§3.7), `DESIGN_miniapp_storage.md` (§4, §7),
`DESIGN_science_page.md` (§3.4), `DESIGN_keep_past_plans.md` (§2.1, §4.1–§4.2), and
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
  file attaches each goal's active macrocycle `strategy` (`s`). Tapping any goal (upcoming,
  completed, or called off) shows its **Plan strategy** rendered as Markdown. The keyboard button
  URL (`plan_url`) stays untouched (zero extra bytes).
- **Terminal CLI renders Markdown with ANSI styling (D2).** A zero-dependency single-pass module
  (`stamind/markdown_cli.py`) renders the plan Markdown subset with ANSI headings, bold, italic,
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

- **`stamind/calendar_days.py`:** Add `macrocycles: Dict[int, Dict[str, Any]]` (a required field
  matching the existing fields on `Calendar`, keyed by `objective_id`). In `gather()`, look up
  `dbh.get_macrocycle_for_objective(g["id"])` for every goal in `goals` and `called_off_goals`.
  Calling a goal off archives the objective row while keeping its macrocycle `status = 'active'`
  (`DESIGN_keep_past_plans.md` §2.1), so upcoming, completed, and called-off goals all resolve
  their plan through the same reader.
- **`stamind/cli/render/plan_page.py`:** Add `with_strategy: bool = False` to `_goal_rows(cal,
  with_strategy=False)`:
  - `snapshot()` and `plan_url()` pass `with_strategy=False`, keeping Telegram's 2 KB button URL
    budget untouched.
  - `plan_file()` passes `with_strategy=True`. For each goal that has a macrocycle in
    `cal.macrocycles`, emit `"s": strategy` when `(macro.get("strategy") or "").strip()` is
    non-empty (unwrapped, matching mesocycle `"f"`). Do not emit macrocycle `summary` (`"m"`) on
    goal rows: goals only load plan text from the bucket file where full `strategy` is already
    present, so stacking a two-sentence summary above the strategy would repeat its opening
    paragraph.
  - `"s"` does not collide with existing goal keys (`t`, `d`, `x`, `k`, `c`).
- `page_files/sync.py::after_command()` fingerprints the unstamped `plan` JSON, so any `plan
  generate` or `plan rollback` uploads the updated `plan` file automatically.

### 4.2 Shared browser Markdown DOM renderer (`miniapp/md_dom.js`)

- **`miniapp/md_dom.js` (new):** Move `appendInline`, `renderList`, and `renderBlock` out of
  `miniapp/plan.js` (lines 115–215) into one browser-only ES module importing `{ parseMarkdown }`
  from `./science_logic.js?v=dev` (cache-busted at deploy by `.github/workflows/pages.yml`).
  `miniapp/science_logic.js` itself stays untouched, and `md_dom.js` re-exports nothing from it.
  - Check `window.Telegram && window.Telegram.WebApp` once privately at module scope: when
    `tg && tg.platform && tg.platform !== "unknown" && typeof tg.openLink === "function"`, external
    `http(s)` links open via `tg.openLink(url)`; otherwise they open with `target="_blank"
    rel="noopener"`.
  - `appendMarkdownBlocks(parent, blocks, { headingIds = false } = {})` — appends pre-parsed
    blocks (used by `plan.js::renderScience`, which already parses `state.parsed` for its section
    list).
  - `renderMarkdownInto(parent, text, { headingIds = false } = {})` — clears `parent`
    (`replaceChildren()`), parses `text || ""`, and appends the resulting blocks directly into
    `parent`.
  - `renderMarkdown(text, { className = "md", headingIds = false } = {})` — creates `<div
    class="${className}">` and populates it via `renderMarkdownInto`.
  - Builds DOM strictly with `document.createElement`, `document.createTextNode`, and
    `textContent` — never `innerHTML`.

### 4.3 "Goals & plan" (`miniapp/plan_logic.js`, `plan.js`, `calendar.css`)

- **`miniapp/plan_logic.js`:**
  - `planRows(snapshot)` copies `strategy: goal.s || ""` onto each goal row.
  - `rowSheet(row)` returns one flat shape for both mesocycles and goals: `{ title, lines,
    markdown, markdownHeading }`:
    - Mesocycle: `{ title: row.name, lines: [row.span, row.summary].filter(Boolean),
      markdown: row.long || "", markdownHeading: "" }`.
    - Goal: `{ title, lines: [row.text, row.description].filter(Boolean),
      markdown: row.strategy || "", markdownHeading: "Plan strategy" }`.
- **`miniapp/plan.js`:**
  - Import `{ appendMarkdownBlocks, renderMarkdown }` from `./md_dom.js?v=dev` and remove the
    now-unused `inTelegram` variable.
  - `renderScience()` delegates to `appendMarkdownBlocks(article, state.parsed.blocks, {
    headingIds: true })`, removing ~90 duplicated lines.
  - `openSheet(row)` renders `found.lines` as `<p class="line">`. When `(found.markdown ||
    "").trim()` is non-empty, it appends `<hr class="sheet-divider">` (when `found.lines.length`),
    an optional `<h3 class="part">` (when `found.markdownHeading` is non-empty), and
    `renderMarkdown(found.markdown, { className: "md md-sheet" })`.
- **`miniapp/calendar.css`:** Add `.sheet-divider` and `.md-sheet` rules (tight vertical padding,
  zero top margin on first child, `var(--accent)` on `h3`, and `.md-sheet h1, .md-sheet h2`
  clamped to `15px` so stray `#` or `##` headings never outsize `.sheet-head h2`).

### 4.4 Progress Intensity sheet (`miniapp/progress.js`)

- Import `{ renderMarkdown }` from `./md_dom.js?v=dev`.
- In `showZoneMesocycles()`, pass `{ title: item.name, lines: [item.dates],
  markdown: item.focus || "" }` to `openSheet()`.
- In `openSheet(sheet)`, render `sheet.lines` as `<p class="line">` and, when
  `(sheet.markdown || "").trim()` is non-empty, append `<hr class="sheet-divider">` and
  `renderMarkdown(sheet.markdown, { className: "md md-sheet" })`. Retrospective record cards
  (`recordCards`) omit `markdown` and render unchanged with no divider. (`progress.html` already
  loads `calendar.css`.)

---

## 5. Read-only Web Dashboard

- **`stamind_web.py`:** Add one read-only GET route allow-listing the two shared Markdown modules:
  `GET /miniapp/<filename>` returns `send_from_directory("miniapp", filename,
  mimetype="application/javascript")` when `filename in ("science_logic.js", "md_dom.js")`, else
  `404`. Stays GET-only (`tests/test_web.py::TestReadOnly`) and adds no forbidden imports
  (`tests/test_layering.py`).
- **`static/index.html`:**
  - Change `<p id="strategy-philosophy"></p>` to `<div id="strategy-philosophy"
    class="md-body"></div>` (block elements like `<h3>`, `<ul>`, and `<table>` are invalid HTML
    inside `<p>`).
  - Add `md-body` to `<div class="cycle-details-focus md-body" id="cycle-details-focus"></div>`.
  - Add one `<script type="module">` importing `{ renderMarkdownInto }` from `/miniapp/md_dom.js`
    and exposing it on `window.stamindRenderMarkdownInto`. Module scripts execute deferred before
    `DOMContentLoaded`, when `dashboard.js` calls `fetchStatus()`.
- **`static/common.js`, `static/dashboard.js`, `static/plan.js`:**
  - `common.js`: add `renderMarkdownInto(el, text)` calling `window.stamindRenderMarkdownInto(el,
    text)` when loaded (rendering blocks directly inside `el`, no nested `.md` wrapper) and
    falling back to `el.textContent = text || ""` if unavailable.
  - `dashboard.js`: render `data.macrocycle.strategy` into `#strategy-philosophy` with
    `renderMarkdownInto`.
  - `plan.js`: render `m.focus` into `#cycle-details-focus` with `renderMarkdownInto`. In
    `loadPlanVersions()`, prefer plain `v.summary` over `v.strategy`:
    `let excerpt = (v.summary || v.strategy || "").replace(/\s+/g, " ").trim();`.
- **`static/style.css`:** Add `.md-body` rules matching the dark glass theme: explicitly set
  margins and padding on `p`, `ul`, `ol`, `li`, `h1`–`h6`, `blockquote`, `pre`, `hr`, `th`, and
  `td` (to counter the global `* { margin: 0; padding: 0 }` reset), explicitly reset
  `.card .md-body h2` (`display: block; border-bottom: none; padding-bottom: 0;`) and size
  `h1`/`h2` at `h3` scale, and style inline `code` and scrollable `.md-table-wrap` tables.

---

## 6. Terminal CLI, mesocycle report, and plan diff

### 6.1 `stamind/markdown_cli.py` (new)

Single-pass, line-by-line renderer (~110–140 lines) using only the Python standard library plus
`stamind.text` (zero new dependencies, no database or network imports). Exports one public
function:

- **`render_markdown(text: str, width: Optional[int] = None, indent: str = "") -> str`:**
  `width=None` defaults to `default_wrap_width()` (matching `wrap_text`). Returns a string with no
  trailing newline (matching `wrap_text` and `render_table`). Handles the Markdown constructs that
  `plan generate` writes plus common block shapes:
  - Headings `#`–`######`: style inline spans and wrap to `content_width` first, then apply
    `bold(cyan(line))` (`#`–`###`) or `bold(line)` (`####`–`######`) to each wrapped line so every
    line closes its ANSI codes (`colorize` re-opens the outer code after any inner reset).
  - Inline spans via one combined alternation regex in a single `re.sub` pass (`` `code` `` first,
    then `**bold**`, `*italic*`, and word-boundary `_italic_`): matching `` `code` `` as the first
    branch advances the cursor past the closing backtick so `*` and `_` inside code spans are never
    touched by emphasis on either TTY or non-TTY. Style `` `code` `` in `cyan`, `**bold**` in
    `bold`, and `*italic*`/`_italic_` in ANSI italic (`colorize(..., "\033[3m")`). Inside each
    match, style every non-empty space-separated word individually (`" ".join(style_fn(w) if w else
    "" for w in inner.split(" "))`) so `stamind.text._wrap_paragraph` wraps cleanly at any space
    while every line closes every ANSI code it opens and a `gray("│ ")` blockquote prefix never
    cancels an active span.
  - Paragraphs: wrapped to `content_width = max(20, width - len(indent))` via
    `stamind.text._wrap_paragraph`.
  - Unordered (`-`, `*`) and ordered (`1.`, `1)`) lists: use leading-space indent directly to set
    the bullet prefix (`• ` or `1. `) and hanging wrap indent, with no recursive list tree.
  - Blockquotes (`> ...`): wrapped at `max(20, content_width - 2)` and prefixed with
    `indent + gray("│ ")`.
  - Horizontal rules (`---`, `***`, `___`): `gray("─" * min(40, content_width))`.
  - Fenced code blocks (` ``` `): indented and colored `gray`, lines kept verbatim.
  - GFM pipe tables: normalize every body row to `len(headers)` (pad missing cells with `""`, drop
    excess cells) and skip empty rows. Style inline spans in each header and body cell before
    measuring natural columnar width (`sum(widths) + 3 * (len(widths) - 1)` using `visible_len`),
    and call `stamind.text.render_table(headers, rows, narrow=not fits and bool(rows))` directly.
  - Every non-blank output line is prefixed by `indent`. Prose, headings, list items, and
    blockquotes wrap to `width` (measured by `visible_len`). Unbreakable single tokens, verbatim
    fenced code lines, and single wide cells inside `render_table(..., narrow=True)` may exceed
    `width`. Off-TTY or under `NO_COLOR`, `stamind.text` strips ANSI codes automatically while
    keeping headings, bullets, quotes, rules, and aligned tables readable.

### 6.2 CLI surfaces and mesocycle report updated

- **`stamind/cli/plans/show.py`:** Under `-v` (`verbose >= 1`), render `macrocycle['strategy']`
  with `render_markdown(strategy, width=width, indent="  ")` under `Macrocycle Strategy:` (compute
  `rendered` first and print the label plus `rendered` only if `rendered` is non-empty) and each
  mesocycle's `focus` with `render_markdown(detail, width=width, indent=pad)` (fixing the bug
  where `print_indented` collapsed all newlines), guarding `if rendered:` before printing.
  Non-verbose output keeps printing plain `summary`.
- **`stamind/cli/plans/generate.py`:** In `print_new_strategy()`, render `strategy` and each
  mesocycle's `focus` with `render_markdown(..., width=width, indent="  ")` (guarded with `if
  rendered:`), with a blank line between consecutive mesocycles so multi-paragraph Markdown
  focuses do not run into the next `- Phase Name`.
- **`stamind/cli/status.py`:** Under `Active Mesocycle`, compute `rendered =
  render_markdown(active_meso['focus'], width=default_wrap_width(), indent="  ")` first and print
  `Cycle Focus:` plus `rendered` only if `rendered` is non-empty.
- **`stamind/analytics/mesocycle_report.py`:** In `format_header()`, prefer the plain one-sentence
  `summary` over full `focus`: `focus = (meso.get("summary") or "").strip() or (meso.get("focus")
  or "").strip() or "unstated"`. Every new plan with Markdown `focus` writes a plain `summary` (at
  most 90 characters), so `sm progress intensity --mesocycles` (which wraps to 48 columns) and
  prompt headers stay clean and compact without touching `stamind/cli/progress_zones.py` or
  importing `markdown_cli` into `analytics/`. Existing plans without `summary` and finished
  retrospective records (`record['intent']`) fall back to `focus` unchanged. Normal prompt callers
  (`workout generate`, `workout adapt`, `plan generate` without `--fresh`, and
  `retrospective_writer`) already receive full `focus` in their plan or mesocycle section; `plan
  generate --fresh` intentionally withholds the previous plan.
- **`stamind/cli/plans/versions.py`:** In `run_plan_versions()`, build the 70-character excerpt
  from plain `summary` first, falling back to `strategy`:
  `excerpt = " ".join((v.get('summary') or v.get('strategy') or "").split())`.

### 6.3 Plan diff (`stamind/plan_versions.py`)

In `split_sentences(text)`, split on newline boundaries first, then split each non-empty line on
`_SENTENCE_SPLIT`. Plain single-paragraph prose splits identically to today, while Markdown
headings, bullet items, and table rows diff as separate units in `plan diff` and `/api/plan/diff`
instead of gluing onto the next paragraph.

---

## 7. Not handled

- **Existing plans in the database:** Left untouched; plain text already renders cleanly as
  Markdown paragraphs and lists, and future `plan generate` runs will write Markdown.
- **Unsupported Markdown constructs:** Images, LaTeX math, footnotes, task checkboxes, and raw
  HTML render literally as text everywhere (`DESIGN_science_page.md` §5); on the Terminal CLI,
  hyperlinks (`[label](url)`) and backslash escapes also render literally.
- **Offline button URL (`plan_url`) macrocycle strategy:** Omitted from `#c=` to keep Telegram's
  2 KB budget untouched; full strategy arrives with the `plan` bucket file.
- **Tapping a row before the `plan` file finishes downloading:** An already-open sheet on
  "Goals & plan" does not redraw in place when the bucket file arrives; closing and tapping the
  row again shows the loaded strategy or focus.
- **Malformed plans missing `summary`:** If the coach ever omits `summary` on a new Markdown plan
  (or in a finished retrospective record whose `intent` holds Markdown), single-line excerpts (`sm
  plan versions`, the Web Dashboard version list, and `mesocycle_report`'s quoted header) fall
  back to `strategy` or `focus` as raw text rather than stripping Markdown.

---

## 8. Touch points

| File | Change |
|---|---|
| `stamind/coach/engine/planning.py` | Ask for Markdown (`###` headings, never `#`/`##`) on `strategy` and `mesocycles[].focus`; keep `summary` and `name` plain text. |
| `stamind/calendar_days.py` | Add required `macrocycles` dict to `Calendar`, populated in `gather()` for active, completed, and called-off goals. |
| `stamind/cli/render/plan_page.py` | Include goal macrocycle `s` (strategy) in `plan_file()` only (`with_strategy=True`). |
| `miniapp/md_dom.js` | New shared browser DOM Markdown renderer (`appendMarkdownBlocks`, `renderMarkdownInto`, `renderMarkdown`), extracted from `miniapp/plan.js`, with internal Telegram `openLink` handling. |
| `miniapp/plan_logic.js` | Copy `strategy` onto goal rows; return unified `{ title, lines, markdown, markdownHeading }` from `rowSheet()`. |
| `miniapp/plan.js` | Reuse `md_dom.js` for Guidelines tab, mesocycle `focus` sheet, and goal `Plan strategy` sheet; remove unused `inTelegram`. |
| `miniapp/progress.js` | Reuse `md_dom.js` (`renderMarkdown`) to render mesocycle `focus` in the Intensity → By mesocycle sheet. |
| `miniapp/calendar.css` | Add `.md-sheet` (including clamped `h1`/`h2`) and `.sheet-divider` styles for bottom sheets. |
| `stamind_web.py` | Add read-only `GET /miniapp/<filename>` allow-listing `science_logic.js` and `md_dom.js` with `mimetype="application/javascript"`. |
| `static/index.html`, `common.js`, `dashboard.js`, `plan.js`, `style.css` | Render `#strategy-philosophy` (`<div>`) and `#cycle-details-focus` as Markdown via `/miniapp/md_dom.js`; prefer `v.summary` for version excerpts; counter global CSS reset and `.card h2`. |
| `stamind/markdown_cli.py` | New zero-dependency single-pass ANSI Markdown renderer (`render_markdown`) using `stamind.text` for wrapping and tables. |
| `stamind/cli/plans/show.py`, `generate.py`, `versions.py`, `cli/status.py` | Render `strategy` and `focus` via `markdown_cli.render_markdown`; prefer `summary` in `plan versions`. |
| `stamind/analytics/mesocycle_report.py` | Prefer plain `summary` over `focus` in `format_header()`. |
| `stamind/plan_versions.py` | Line-aware `split_sentences` so Markdown headings and bullets diff cleanly. |
| `docs/ARCHITECTURE.md`, `designs/DESIGN_miniapp_storage.md`, `designs/DESIGN_calendar_miniapp.md` | Document `markdown_cli.py`, `md_dom.js`, `GET /miniapp/<filename>`, and goal macrocycle strategy in `plan`. |

---

## 9. Tests

- **Python (`tests/test_markdown_cli.py`, new):** Headings, paragraphs, indented unordered and
  ordered lists with hanging indents, inline bold/italic/code (keeping `snake_case` and code
  containing `*`/`_` literal), per-line ANSI balancing inside wrapped blockquotes, horizontal
  rules, fenced code, wide and narrow pipe tables (via `render_table`), ragged tables, `visible_len
  <= width` on prose/lists/quotes/headings, and TTY ANSI vs. non-TTY plain fallback.
- **Python (updated):**
  - `tests/test_page_files.py`: `plan_file` carries goal `s` (upcoming, completed, and called-off
    goals with a plan; omitted when no plan); `plan_url` / `snapshot` omit `s`.
  - `tests/test_past_mesocycles.py`: split the `snap` vs. `pfile` assertion on the called-off
    "Alpe du Zwift" goal so `snap` omits `"s"` and `pfile` includes `"s": "strategy"`.
  - `tests/test_cli_plans.py`: `plan generate` prompt asks for Markdown (`###`, not `#`/`##`) and
    plain summaries; `plan show -v`, `plan generate` preview, `plan versions` (preferring
    `summary`), and `plan diff` on Markdown text.
  - `tests/test_mesocycle_report.py`: `format_header()` prefers `summary` over `focus` and falls
    back to `focus` when `summary` is absent.
  - `tests/test_web.py`: `GET /miniapp/science_logic.js` and `GET /miniapp/md_dom.js` return 200
    with JavaScript MIME type; other names return 404; `TestReadOnly` and `test_layering.py` pass.
- **Node (`miniapp/tests/plan.test.mjs`):** `planRows` and `rowSheet` return unified `{ title,
  lines, markdown, markdownHeading }` for mesocycles and goals (with and without a plan, including
  called-off goals).

---

## Decisions Log

| # | Topic | Decision | Why | Source | Date |
|---|---|---|---|---|---|
| D1 | Macrocycle strategy on Telegram's "Goals & plan" | Show each goal's macrocycle strategy (rendered as Markdown) inside its goal sheet, loaded from the `plan` bucket file | Supports upcoming, completed, and called-off goals cleanly without cluttering the timeline or adding bytes to the button URL | Author | 2026-12-12 |
| D2 | Terminal CLI Markdown rendering | Zero-dependency single-pass ANSI Markdown renderer (`stamind/markdown_cli.py`) with clean non-TTY fallback | Styles headings, bold, code, lists, and tables on terminals without adding packages, and fixes `print_indented` stripping newlines | Author | 2026-12-12 |
| D3 | Existing plans in the database | Leave as-is (no migration, no backfill script) | Plain text already renders cleanly as Markdown paragraphs and lists; future `plan generate` runs write Markdown | Author | 2026-12-12 |
