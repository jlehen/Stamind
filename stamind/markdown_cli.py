"""Single-pass ANSI Markdown renderer for terminal plan prose (DESIGN_plan_markdown.md §6.1).

Zero external dependencies: uses only the Python standard library plus `stamind.text` for
wrapping, ANSI colour, and tables. Off-TTY or under `NO_COLOR`, `stamind.text` strips ANSI
escapes automatically while preserving headings, bullets, quotes, rules, and aligned tables.
"""
import re
from typing import List, Optional, Tuple

from stamind.text import (
    _wrap_paragraph, bold, colorize, cyan, default_wrap_width, gray, render_table, visible_len,
)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+#+)?\s*$")
_HR_RE = re.compile(r"^\s*(?:---+|\*\*\*+|___+)\s*$")
_FENCE_RE = re.compile(r"^\s*```")
_QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")
_UL_RE = re.compile(r"^(\s*)[-*]\s+(.*)$")
_OL_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$")

# Combined single-pass inline alternation: `code` comes first so `*` and `_` inside code
# spans are never touched by emphasis on either TTY or non-TTY (§6.1).
_INLINE_RE = re.compile(
    r"`([^`\n]+)`"
    r"|\*\*(?=\S)(.+?)(?<=\S)\*\*"
    r"|(?<!\*)\*(?![*\s])([^*\n]*?\S)\*(?!\*)"
    r"|(?<![A-Za-z0-9_])_(?![_\s])([^_\n]*?\S)_(?![A-Za-z0-9_])"
)


def _italic(text: str) -> str:
    return colorize(text, "\033[3m")


def _style_words(inner: str, style_fn) -> str:
    return " ".join(style_fn(w) if w else "" for w in inner.split(" "))


def _style_inline(text: str) -> str:
    def _replace(match: re.Match) -> str:
        if match.group(1) is not None:
            return _style_words(match.group(1), cyan)
        if match.group(2) is not None:
            return _style_words(match.group(2), bold)
        inner = match.group(3) if match.group(3) is not None else match.group(4)
        return _style_words(inner, _italic)
    return _INLINE_RE.sub(_replace, text)


def _split_table_row(line: str) -> List[str]:
    trimmed = line.strip()
    if trimmed.startswith("|"):
        trimmed = trimmed[1:]
    if trimmed.endswith("|") and not trimmed.endswith("\\|"):
        trimmed = trimmed[:-1]
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", trimmed)]


def _is_table_start(lines: List[str], i: int) -> bool:
    return i + 1 < len(lines) and "|" in lines[i] and bool(_TABLE_SEP_RE.match(lines[i + 1]))


def _list_match(line: str) -> Optional[Tuple[str, str, str]]:
    ul = _UL_RE.match(line)
    if ul:
        return ul.group(1).replace("\t", "  "), "• ", ul.group(2)
    ol = _OL_RE.match(line)
    if ol:
        return ol.group(1).replace("\t", "  "), f"{ol.group(2)}. ", ol.group(3)
    return None


def _is_block_start(lines: List[str], i: int) -> bool:
    line = lines[i]
    return bool(
        _FENCE_RE.match(line)
        or _HEADING_RE.match(line)
        or _HR_RE.match(line)
        or _QUOTE_RE.match(line)
        or _is_table_start(lines, i)
        or _list_match(line)
    )


def _render_quote(
    lines: List[str], i: int, content_width: int, indent: str
) -> Tuple[List[str], int]:
    paragraphs: List[List[str]] = []
    current: List[str] = []
    while i < len(lines):
        quoted = _QUOTE_RE.match(lines[i])
        if not quoted:
            break
        text = quoted.group(1).strip()
        if not text:
            if current:
                paragraphs.append(current)
                current = []
        else:
            current.append(text)
        i += 1
    if current:
        paragraphs.append(current)
    quote_width = max(20, content_width - 2)
    bar = indent + gray("│ ")
    out: List[str] = []
    for p_idx, para in enumerate(paragraphs):
        if p_idx:
            out.append(indent + gray("│"))
        styled = _style_inline(" ".join(para))
        for wrapped in _wrap_paragraph(styled, quote_width, ""):
            out.append(bar + wrapped)
    return out, i


def _render_table_block(
    lines: List[str], i: int, content_width: int, indent: str
) -> Tuple[List[str], int]:
    headers = [_style_inline(c) for c in _split_table_row(lines[i])]
    ncols = len(headers)
    i += 2
    rows: List[List[str]] = []
    while i < len(lines) and lines[i].strip() and "|" in lines[i]:
        raw = _split_table_row(lines[i])
        i += 1
        if not any(raw):
            continue
        norm = raw[:ncols] + [""] * max(0, ncols - len(raw))
        rows.append([_style_inline(c) for c in norm])
    widths = [
        max([visible_len(headers[c])] + [visible_len(r[c]) for r in rows])
        for c in range(ncols)
    ]
    natural = sum(widths) + 3 * (len(widths) - 1)
    fits = natural <= content_width
    rendered = render_table(headers, rows, narrow=not fits and bool(rows))
    return [indent + ln if ln else "" for ln in rendered.split("\n")], i


def _render_list(
    lines: List[str], i: int, content_width: int, indent: str
) -> Tuple[List[str], int]:
    out: List[str] = []
    while i < len(lines) and lines[i].strip():
        matched = _list_match(lines[i])
        if not matched:
            break
        lead, marker, first = matched
        parts = [first.strip()] if first.strip() else []
        i += 1
        while i < len(lines) and lines[i].strip() and not _is_block_start(lines, i):
            parts.append(lines[i].strip())
            i += 1
        prefix = lead + marker
        styled = _style_inline(" ".join(parts))
        if not styled:
            out.append(indent + prefix.rstrip())
            continue
        item_width = max(20, content_width - len(prefix))
        for idx, wrapped in enumerate(_wrap_paragraph(styled, item_width, "")):
            head = prefix if idx == 0 else " " * len(prefix)
            out.append(indent + head + wrapped)
    return out, i


def render_markdown(text: str, width: Optional[int] = None, indent: str = "") -> str:
    """Renders plan Markdown to ANSI-styled terminal text with no trailing newline (§6.1)."""
    if not text or not text.strip():
        return ""
    if width is None:
        width = default_wrap_width()
    content_width = max(20, width - len(indent))
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: List[List[str]] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if _FENCE_RE.match(line):
            code_lines: List[str] = []
            i += 1
            while i < len(lines) and not _FENCE_RE.match(lines[i]):
                code_lines.append(indent + gray(lines[i]) if lines[i].strip() else "")
                i += 1
            if i < len(lines):
                i += 1
            if code_lines:
                blocks.append(code_lines)
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            styled = _style_inline(heading.group(2).strip())
            style_fn = (lambda s: bold(cyan(s))) if level <= 3 else bold
            wrapped = _wrap_paragraph(styled, content_width, "")
            blocks.append([indent + style_fn(w) for w in wrapped])
            i += 1
            continue
        if _HR_RE.match(line):
            blocks.append([indent + gray("─" * min(40, content_width))])
            i += 1
            continue
        if _QUOTE_RE.match(line):
            block, i = _render_quote(lines, i, content_width, indent)
            if block:
                blocks.append(block)
            continue
        if _is_table_start(lines, i):
            block, i = _render_table_block(lines, i, content_width, indent)
            blocks.append(block)
            continue
        if _list_match(line):
            block, i = _render_list(lines, i, content_width, indent)
            blocks.append(block)
            continue
        parts = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not _is_block_start(lines, i):
            parts.append(lines[i].strip())
            i += 1
        styled = _style_inline(" ".join(parts))
        blocks.append([indent + w for w in _wrap_paragraph(styled, content_width, "")])

    return "\n\n".join("\n".join(b) for b in blocks if b)
