"""Terminal CLI Markdown renderer (`stamind/markdown_cli.py`, DESIGN_plan_markdown.md §6.1, §9).

Headings, paragraphs, indented lists with hanging indents, inline styling (keeping snake_case
and code spans literal), per-line ANSI balancing inside wrapped blockquotes, horizontal rules,
fenced code blocks, wide/narrow/ragged pipe tables, width bounds, and TTY vs. plain fallback.
"""
import re
import unittest
from unittest.mock import patch

from stamind.markdown_cli import render_markdown
from stamind.text import ANSI_ESCAPE, RESET, strip_ansi, visible_len


def _assert_balanced_ansi(test: unittest.TestCase, line: str) -> None:
    """Every line that opens an ANSI style must end on a reset so styles never bleed."""
    escapes = ANSI_ESCAPE.findall(line)
    if not escapes:
        return
    test.assertEqual(escapes[-1], RESET, f"unclosed ANSI escape in {line!r}")


class TestMarkdownCliPlain(unittest.TestCase):
    """Non-TTY / NO_COLOR plain structured output."""

    def setUp(self):
        patcher = patch("stamind.text.is_color_enabled", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_empty_and_whitespace_inputs_return_empty(self):
        self.assertEqual(render_markdown(""), "")
        self.assertEqual(render_markdown("   \n\n  \t "), "")

    def test_headings_paragraphs_and_no_trailing_newline(self):
        md = "### Weekly Structure\n\nBuild **aerobic** volume\nacross four weeks.\n\n#### Rules"
        out = render_markdown(md, width=80, indent="  ")
        self.assertFalse(out.endswith("\n"))
        self.assertEqual(
            out,
            "  Weekly Structure\n\n  Build aerobic volume across four weeks.\n\n  Rules",
        )
        self.assertIsNone(ANSI_ESCAPE.search(out))

    def test_unordered_and_ordered_lists_with_indents_and_hanging_wrap(self):
        md = (
            "- First bullet that is intentionally quite long so it wraps cleanly\n"
            "  onto a second line.\n"
            "  * Nested bullet under the first item with enough words to wrap too.\n"
            "1. First ordered step that also wraps onto a continuation line here.\n"
            "2) Second ordered step with paren marker."
        )
        out = render_markdown(md, width=42, indent="  ")
        lines = out.split("\n")
        self.assertTrue(lines[0].startswith("  • First bullet"))
        self.assertTrue(lines[1].startswith("    "))
        nested_idx = next(i for i, ln in enumerate(lines) if "• Nested" in ln)
        self.assertTrue(lines[nested_idx].startswith("    • Nested"))
        self.assertTrue(lines[nested_idx + 1].startswith("      "))
        ordered_idx = next(i for i, ln in enumerate(lines) if "1. First" in ln)
        self.assertTrue(lines[ordered_idx].startswith("  1. First"))
        self.assertTrue(lines[ordered_idx + 1].startswith("     "))
        self.assertTrue(any(ln.startswith("  2. Second") for ln in lines))
        for ln in lines:
            self.assertLessEqual(visible_len(ln), 42, repr(ln))

    def test_inline_keeps_snake_case_and_code_delimiters_literal(self):
        md = (
            "Set `strength_aim` to _build_ (keep strength_aim_two and `foo_bar *baz*`), "
            "hit **Zone 2**, and stay *easy*."
        )
        out = render_markdown(md, width=120)
        self.assertEqual(
            out,
            "Set strength_aim to build (keep strength_aim_two and foo_bar *baz*), "
            "hit Zone 2, and stay easy.",
        )

    def test_blockquote_hr_and_fenced_code(self):
        md = (
            "> First quoted paragraph with enough words to wrap onto two lines.\n"
            ">\n"
            "> Second quoted paragraph.\n\n"
            "---\n\n"
            "```\n"
            "  x = a * b_c\n"
            "```"
        )
        out = render_markdown(md, width=40, indent="  ")
        lines = out.split("\n")
        self.assertTrue(lines[0].startswith("  │ First"))
        self.assertIn("  │", lines)
        self.assertIn("  " + "─" * 38, lines)
        self.assertIn("    x = a * b_c", lines)
        for ln in lines:
            if ln:
                self.assertTrue(ln.startswith("  "), repr(ln))
            self.assertLessEqual(visible_len(ln), 40, repr(ln))

    def test_wide_narrow_ragged_and_header_only_pipe_tables(self):
        wide_md = (
            "| Day | Session | Target |\n"
            "| --- | --- | --- |\n"
            "| **Mon** | Easy Z2 | `60%` FTP |\n"
            "| Tue | Rest | |\n"
        )
        wide_out = render_markdown(wide_md, width=80, indent="  ")
        self.assertIn("Day | Session | Target", wide_out)
        self.assertIn("Mon | Easy Z2 | 60% FTP", wide_out)
        for ln in wide_out.split("\n"):
            self.assertTrue(ln.startswith("  "))
            self.assertLessEqual(visible_len(ln), 80)

        # Narrow width forces card layout via render_table(..., narrow=True).
        narrow_out = render_markdown(wide_md, width=24, indent="  ")
        self.assertNotIn(" | ", narrow_out)
        self.assertIn("  Mon", narrow_out)
        self.assertIn("    Session  Easy Z2", narrow_out)
        self.assertIn("    Target   60% FTP", narrow_out)
        # Blank line between cards has no indent spaces.
        self.assertIn("\n\n", narrow_out)

        # Ragged rows: short rows padded, excess cells dropped, empty rows skipped.
        ragged_md = (
            "| A | B |\n"
            "| --- | --- |\n"
            "| only_a |\n"
            "| | |\n"
            "| one | two | excess |\n"
        )
        ragged_out = render_markdown(ragged_md, width=80)
        self.assertIn("only_a | ", ragged_out)
        self.assertIn("one    | two", ragged_out)
        self.assertNotIn("excess", ragged_out)
        # Header, rule, 2 non-empty body rows = 4 lines total.
        self.assertEqual(len(ragged_out.split("\n")), 4)

        # Header-only table renders columnar header + rule even when narrow.
        header_only = "| Very Long Header One | Very Long Header Two |\n| --- | --- |"
        ho_out = render_markdown(header_only, width=25)
        self.assertIn("Very Long Header One | Very Long Header Two", ho_out)


class TestMarkdownCliAnsi(unittest.TestCase):
    """TTY colour output: ANSI styling, per-line balancing, and visible width bounds."""

    def setUp(self):
        patcher = patch("stamind.text.is_color_enabled", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_headings_inline_styles_and_code_immunity_on_tty(self):
        md = (
            "### Very Long Heading With `code_span` That Must Wrap Across Two Lines\n\n"
            "#### Subheading Level Four\n\n"
            "Check `a *b* _c_` and **bold words** and *italic words* and _under_ and snake_case."
        )
        out = render_markdown(md, width=44, indent="  ")
        blocks = out.split("\n\n")
        # H3 uses bold + cyan on every wrapped line and closes ANSI on each line.
        h3_lines = blocks[0].split("\n")
        self.assertGreaterEqual(len(h3_lines), 2)
        for ln in h3_lines:
            self.assertIn("\033[1m", ln)
            self.assertIn("\033[36m", ln)
            _assert_balanced_ansi(self, ln)
            self.assertLessEqual(visible_len(ln), 44, repr(ln))
        # H4 uses bold only (no cyan).
        self.assertIn("\033[1m", blocks[1])
        self.assertNotIn("\033[36m", blocks[1])
        # Code span stays cyan with literal `*b*` and `_c_` (never italicized).
        para = blocks[2]
        self.assertIn("\033[36m*b*\033[0m", para)
        self.assertIn("\033[36m_c_\033[0m", para)
        self.assertIn("\033[1mbold\033[0m \033[1mwords\033[0m", para)
        # `*italic words*` wraps across the line break with balanced ANSI on both lines.
        self.assertIn("\033[3mitalic\033[0m\n  \033[3mwords\033[0m", para)
        self.assertIn("\033[3munder\033[0m", para)
        self.assertIn("snake_case.", para)
        self.assertNotIn("\033[3msnake", para)
        for ln in para.split("\n"):
            _assert_balanced_ansi(self, ln)
            self.assertLessEqual(visible_len(ln), 44, repr(ln))

    def test_wrapped_blockquote_balances_ansi_on_every_line(self):
        md = (
            "> Keep **all aerobic sessions strictly in zone two** with *very easy recovery* "
            "and `zero_drift` across the whole mesocycle."
        )
        out = render_markdown(md, width=38, indent="  ")
        lines = out.split("\n")
        self.assertGreaterEqual(len(lines), 3)
        for ln in lines:
            self.assertTrue(ln.startswith("  \033[90m│ \033[0m"), repr(ln))
            _assert_balanced_ansi(self, ln)
            self.assertLessEqual(visible_len(ln), 38, repr(ln))
            # Check no unclosed bold/italic/cyan spans precede a reset.
            opens = re.findall(r"\033\[(1|3|36|90)m", ln)
            resets = re.findall(r"\033\[0m", ln)
            self.assertEqual(len(opens), len(resets), repr(ln))

    def test_styled_table_measures_visible_width_not_ansi_bytes(self):
        # Raw string with ANSI codes exceeds 36 bytes, but visible width is <= 36.
        md = (
            "| **Day** | **Plan** |\n"
            "| --- | --- |\n"
            "| **Mon** | `Z2` *easy* |\n"
        )
        out = render_markdown(md, width=36, indent="  ")
        self.assertIn(" | ", strip_ansi(out))
        for ln in out.split("\n"):
            self.assertLessEqual(visible_len(ln), 36, repr(ln))


if __name__ == "__main__":
    unittest.main()
