"""How text looks on the way out: colour, width, wrapping and tables. Whether a line prints
is `output.py`. The one app module it imports is `stamind.sentinels`, inside
`asides_enabled` (DESIGN_output_verbosity.md §2).
"""
import os
import re
import shutil
import sys
import textwrap
from typing import Optional

# ANSI escape codes for terminal coloring
ANSI_ESCAPE = re.compile(r'(?:\033|\x1b)\[[0-9;]*m')
RESET = "\033[0m"


def default_wrap_width() -> int:
    """The column width text wrapping targets, default 80.

    Overridable via the STAMIND_WRAP_WIDTH env var, so a client can state its own width:
    the Telegram bot asks for a very wide one, because the chat flows prose itself.
    Floored at 20."""
    raw = os.environ.get("STAMIND_WRAP_WIDTH")
    if not raw:
        return 80
    try:
        return max(20, int(raw))
    except ValueError:
        return 80


def display_width() -> int:
    """How many columns a table may spread over: the terminal's, else the wrap width, which
    also wins when STAMIND_WRAP_WIDTH is set (DESIGN_logging.md §7.2)."""
    if os.environ.get("STAMIND_WRAP_WIDTH") or not sys.stdout.isatty():
        return default_wrap_width()
    return max(40, shutil.get_terminal_size((80, 24)).columns)


def is_color_enabled() -> bool:
    """Checks if color output is supported and not explicitly disabled."""
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def colorize(text: str, color_code: str) -> str:
    """Wraps text in an ANSI code when colour is on. A reset inside `text` re-opens this
    code, so an embedded colour does not drop the rest of the line to the default."""
    if not is_color_enabled():
        return text
    return color_code + text.replace(RESET, RESET + color_code) + RESET


def bold(text: str) -> str:
    return colorize(text, "\033[1m")


def reverse(text: str) -> str:
    return colorize(text, "\033[7m")


def dim(text: str) -> str:
    return colorize(text, "\033[2m")


def green(text: str) -> str:
    return colorize(text, "\033[32m")


def red(text: str) -> str:
    return colorize(text, "\033[31m")


def yellow(text: str) -> str:
    return colorize(text, "\033[33m")


def cyan(text: str) -> str:
    return colorize(text, "\033[36m")


def blue(text: str) -> str:
    return colorize(text, "\033[34m")


def magenta(text: str) -> str:
    return colorize(text, "\033[35m")


def gray(text: str) -> str:
    return colorize(text, "\033[90m")


def asides_enabled() -> bool:
    """Whether side information prints: a terminal reads it live, a chat front-end gets
    it as history above the answer. STAMIND_VERBOSE=1/0 forces either way — no CLI
    flag, `-v` is taken (DESIGN_output_verbosity.md §2/§4)."""
    raw = os.environ.get("STAMIND_VERBOSE")
    if raw:
        return raw.lower() not in ("0", "no", "false")
    from stamind.sentinels import is_json_frontend
    return not is_json_frontend()


def strip_ansi(text: str) -> str:
    """Drops ANSI colour codes and puts back the spaces `keep_whole` marked, for surfaces
    that are not a terminal."""
    return ANSI_ESCAPE.sub("", text).replace(_KEEP, ' ')


def cmd(text: str, *, quote: bool = True) -> str:
    """A command the message tells the athlete to run, bold and single-quoted (no quotes
    with `quote=False`). Nest it inside the line's colour call, which re-opens after it."""
    return bold(f"'{text}'" if quote else text)


def visible_len(s: str) -> int:
    """Calculates visible length of a string, ignoring ANSI escape codes."""
    return len(ANSI_ESCAPE.sub('', s))


def pad_visible(s: str, width: int, align_left: bool = True) -> str:
    """Pads a string considering its visible length (ignoring ANSI codes)."""
    v_len = visible_len(s)
    padding = ' ' * max(0, width - v_len)
    if align_left:
        return s + padding
    else:
        return padding + s


def truncate_visible(s: str, width: int) -> str:
    """`s` clipped to `width` visible columns, ending in an ellipsis when it lost anything.

    ANSI-aware like `pad_visible`: colour codes cost no columns, and a clipped coloured
    string still gets its reset."""
    if visible_len(s) <= width:
        return s
    if width <= 0:
        return ""
    out, used, coloured = [], 0, False
    for piece in re.split(f"({ANSI_ESCAPE.pattern})", s):
        if not piece:
            continue
        if ANSI_ESCAPE.fullmatch(piece):
            out.append(piece)
            coloured = True
            continue
        room = width - 1 - used
        out.append(piece[:room])
        used += min(room, len(piece))
        # Stop at the budget rather than carrying on through the escapes that follow:
        # a reset appended here would leave the ellipsis outside the colour it ends.
        if used >= width - 1:
            break
    return "".join(out) + "…" + (RESET if coloured else "")


def is_narrow_client() -> bool:
    """True when a front-end set STAMIND_WRAP_WIDTH under 70, the argparse help formatter's
    threshold; tables then draw one record per row."""
    return default_wrap_width() < 70


def _column_width(headers: list, rows: list, i: int) -> int:
    """The natural width of one column: its widest cell, or its header."""
    return max(
        [visible_len(str(row[i])) for row in rows] + [visible_len(str(headers[i]))]
    )


def flex_width(
    headers: list, rows: list, flex: int, narrow: Optional[bool] = None
) -> int:
    """How wide `render_table` lets its flexible column be: its natural width, or what
    `display_width` leaves after the others, never under its header. Public so a caller
    can tell the column was clipped (DESIGN_logging.md §7.2)."""
    if narrow is None:
        narrow = is_narrow_client()
    if narrow:
        # One "  LABEL  value" line per column, so only the label column is spent.
        label_w = max((visible_len(h) for h in headers[1:]), default=0)
        spent = 0 if flex == 0 else 4 + label_w
    else:
        spent = sum(
            _column_width(headers, rows, i) for i in range(len(headers)) if i != flex
        ) + 3 * (len(headers) - 1)
    natural = _column_width(headers, rows, flex)
    return max(
        visible_len(str(headers[flex])), min(natural, display_width() - spent)
    )


def render_table(
    headers: list, rows: list, narrow: Optional[bool] = None, flex: Optional[int] = None,
    under: Optional[list] = None,
) -> str:
    """Renders a table for the active client, with no trailing newline. ``rows`` hold
    pre-formatted cells, colour allowed. A narrow client gets one record per row: the first
    column as its heading, the others as ``label  value`` lines. ``flex`` names the one
    column clipped with an ellipsis to fit the width (DESIGN_logging.md §7.2); ``under``
    holds, per row, lines to print beneath it."""
    if narrow is None:
        narrow = is_narrow_client()
    under = under or [[] for _ in rows]

    if flex is not None:
        room = flex_width(headers, rows, flex, narrow)
        rows = [
            [truncate_visible(str(cell), room) if i == flex else cell
             for i, cell in enumerate(row)]
            for row in rows
        ]

    if narrow:
        label_w = max((visible_len(h) for h in headers[1:]), default=0)
        cards = []
        for row, extra in zip(rows, under):
            lines = [str(row[0])]
            for header, cell in zip(headers[1:], row[1:]):
                lines.append(f"  {pad_visible(header, label_w)}  {cell}")
            cards.append("\n".join(lines + extra))
        return "\n\n".join(cards)

    widths = [_column_width(headers, rows, i) for i in range(len(headers))]

    out = [bold(" | ".join(pad_visible(h, widths[i]) for i, h in enumerate(headers)))]
    total = sum(widths) + 3 * (len(widths) - 1)
    out.append(gray("-" * total))
    for row, extra in zip(rows, under):
        out.append(
            " | ".join(pad_visible(str(c), widths[i]) for i, c in enumerate(row))
        )
        out.extend(extra)
    return "\n".join(out)


# A command the text tells the athlete to run: `cmd()` single-quotes it, so a quoted
# run with a space inside is one, and its spaces must survive the wrap — a command
# split over two lines cannot be copied (DESIGN_output_verbosity.md §3.6). Quote
# boundaries keep apostrophes out: in "the athlete's plan" the `'` follows a letter,
# so it opens nothing. An opener has to start the line or follow a space or `(`, or a
# sentence quoting two commands would match from the first one's closing quote and
# swallow the prose between them.
_QUOTED_COMMAND = re.compile(r"(?:^|(?<=[\s(]))'[^\n]*?'(?![A-Za-z0-9])")
_KEEP = '\x00'      # stands in for a space that may not be broken on


def _keep_commands_whole(para: str) -> str:
    """Marks the spaces inside quoted commands as unbreakable."""
    return _QUOTED_COMMAND.sub(
        lambda m: m.group(0).replace(' ', _KEEP) if ' ' in m.group(0) else m.group(0),
        para,
    )


def keep_whole(text: str) -> str:
    """Marks `text`, a bare command the quotes rule cannot recognise, so no wrap splits it
    (§3.6). Only for text printed through `wrap_text` (`notice`, `warn`, `fail`,
    `format_labeled_paragraph`), which clears the marks."""
    return text.replace(' ', _KEEP)


def _wrap_paragraph(para: str, width: int, subsequent_indent: str) -> list:
    """One paragraph wrapped to `width` in visible columns. A coloured paragraph or one
    holding a quoted command takes a greedy wrap on spaces, since textwrap counts ANSI
    bytes and splits words; the rest takes textwrap, kept from breaking on hyphens so
    both branches agree (DESIGN_output_verbosity.md §7.4)."""
    para = _keep_commands_whole(para)
    if _KEEP not in para and not ANSI_ESCAPE.search(para):
        return textwrap.wrap(
            para, width=width, subsequent_indent=subsequent_indent,
            break_on_hyphens=False,
        )
    # The paragraph's own indent belongs to its first word: `split(' ')` hands it back
    # as empty strings, and an empty `cur` below would swallow them.
    lead = para[:len(para) - len(para.lstrip(' '))]
    lines, cur = [], ''
    for word in para[len(lead):].split(' '):
        if not cur:
            cur = (lead if not lines else subsequent_indent) + word
        elif visible_len(cur) + 1 + visible_len(word) <= width:
            cur += ' ' + word
        else:
            lines.append(cur)
            cur = subsequent_indent + word
    if cur:
        lines.append(cur)
    return [line.replace(_KEEP, ' ') for line in lines]


def wrap_text(text: str, width: Optional[int] = None) -> str:
    """Wraps text at the specified width while preserving layout and indentation.

    When width is None it falls back to default_wrap_width() (80, or the
    STAMIND_WRAP_WIDTH override)."""
    if width is None:
        width = default_wrap_width()
    if not text:
        return text
    paragraphs = text.split('\n')
    wrapped_paragraphs = []
    for para in paragraphs:
        if not para.strip():
            wrapped_paragraphs.append('')
            continue
        
        # Detect leading whitespace and list prefix (e.g. "- ", "* ", "1. ")
        match = re.match(r'^(\s*(?:[-*+]\s+|\d+\.\s+)?)(.*)', para)
        if match:
            prefix, content = match.groups()
            indent = ' ' * len(prefix)
            # Wrap the paragraph, using the prefix indent for subsequent lines
            wrapped = _wrap_paragraph(para, width, indent)
            wrapped_paragraphs.extend(wrapped)
        else:
            wrapped_paragraphs.extend(_wrap_paragraph(para, width, ''))
            
    return '\n'.join(wrapped_paragraphs)


def format_labeled_text(
    label: str, text: str, width: Optional[int] = None, color_fn=None
) -> str:
    """Wraps and indents text dynamically under its label, optional coloring."""
    if width is None:
        width = default_wrap_width()
    indent_len = visible_len(label)
    wrapped_width = max(20, width - indent_len)
    wrapped_text = wrap_text(text, width=wrapped_width)
    if color_fn:
        wrapped_text = color_fn(wrapped_text)
    # A blank line stays blank, with no indent on it.
    indented_text = re.sub(r'\n(?!\n)', '\n' + ' ' * indent_len, wrapped_text)
    return f"{label}{indented_text}"


def format_labeled_paragraph(
    label: str, text: str, width: Optional[int] = None, color_fn=None
) -> str:
    """Wraps text on a new line, indented 2 spaces deeper than the label."""
    if width is None:
        width = default_wrap_width()
    if not text:
        return f"{label}"
    match = re.match(r'^(\s*)', label)
    leading_spaces = match.group(1) if match else ""
    paragraph_indent = leading_spaces + "  "
    
    wrapped_width = max(20, width - len(paragraph_indent))
    wrapped_text = wrap_text(text, width=wrapped_width)
    if color_fn:
        wrapped_text = color_fn(wrapped_text)
    
    indented_text = paragraph_indent + wrapped_text.replace('\n', '\n' + paragraph_indent)
    return f"{label}\n{indented_text}"


def capitalized(text: str) -> str:
    """`text` with its first character upper-cased and the rest left alone, unlike
    `str.capitalize()`, so "RDL" survives the head of a sentence."""
    return text[:1].upper() + text[1:]
