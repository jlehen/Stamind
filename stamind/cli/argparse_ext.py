"""Argparse extensions for the CLI: the wrap-aware help/parser and the
network-appliance-style dashless-argv translator + command-tree printer.

Extracted from stamind_cli.py; those names are re-imported there so existing
``stamind_cli.<name>`` patch seams keep working."""
import argparse
import re
import sys
import textwrap
from typing import Any, Optional

from stamind.text import (
    bold, cmd, default_wrap_width, dim, format_labeled_paragraph, red, wrap_text, yellow,
)
from stamind.output import warn


class UsageExit(SystemExit):
    """argparse printed usage or help and stopped before any command ran. A SystemExit, so a
    handler of argparse's exit still catches it; the CLI catches it first to keep the run out
    of the journal (DESIGN_logging.md §3)."""


def _fill(text: str, width: int, initial: str = "", subsequent: str = "") -> str:
    """Wrap ``text`` to ``width``, never splitting an option name at a hyphen
    (DESIGN_cli_noargs.md §e)."""
    return textwrap.fill(
        " ".join(text.split()), max(width, 20), initial_indent=initial,
        subsequent_indent=subsequent, break_on_hyphens=False, break_long_words=False,
    )


class WrapAwareHelpFormatter(argparse.HelpFormatter):
    """argparse help wrapped to the client's width (STAMIND_WRAP_WIDTH). Below 70 columns an
    option's help moves to the next line at a shallow indent; a terminal keeps argparse's two
    columns. Usage, descriptions and flag names wrap too (DESIGN_cli_noargs.md §e)."""

    def __init__(self, prog):
        width = default_wrap_width()
        if width >= 70:
            super().__init__(prog)
            self._narrow = False
        else:
            super().__init__(prog, max_help_position=4, width=width)
            self._narrow = True

    def _format_action(self, action):
        # In narrow mode argparse collapses help onto the next line at a single
        # global column (``max_help_position``). That column matches the *option*
        # indent, so options read nicely (name two columns above its help), but
        # sub-command entries are indented one level deeper — their name lands on
        # the very column the help text uses, so name and help collide. Pin the
        # help column to two past the current indent instead, so every entry's
        # help sits one level under its own name regardless of nesting depth.
        if self._narrow:
            saved = self._max_help_position
            self._max_help_position = self._current_indent + self._indent_increment
            try:
                return super()._format_action(action)
            finally:
                self._max_help_position = saved
        return super()._format_action(action)

    def _format_usage(self, usage, actions, groups, prefix):
        text = super()._format_usage(usage, actions, groups, prefix)
        if not self._narrow:
            return text
        # Aligning continuations under the program name leaves too few columns at chat
        # width, so re-flow the line at a flat indent (DESIGN_cli_noargs.md §e).
        head = prefix if prefix is not None else "usage: "
        body = " ".join(text.split()).removeprefix(head.strip()).strip()
        return _fill(body, self._width, head, "  ") + "\n\n"

    def _split_lines(self, text, width):
        # break_on_hyphens would split an option out of its own help ("--out-\nof-date").
        return _fill(text, width).splitlines()

    def _fill_text(self, text, width, indent):
        # Wrap a description/epilog one paragraph at a time, so prose re-flows but a
        # deliberate blank line survives (DESIGN_cli_noargs.md §e). Indented and bulleted
        # paragraphs are left exactly as authored.
        paragraphs = []
        for para in re.split(r"\n[ \t]*\n", text.strip("\n")):
            if any(re.match(r"[ \t]|[-*•]\s", line) for line in para.splitlines()):
                paragraphs.append(textwrap.indent(para, indent))
                continue
            paragraphs.append(_fill(para, width, indent, indent))
        return "\n\n".join(paragraphs)

class _DescFromHelpSubParsersAction(argparse._SubParsersAction):
    """Copies `help` into `description`, so `<cmd> -h` says what the command does. An
    `advanced=True` command still parses and answers `-h`, but shows in no listing except
    `help --all` (`advanced_choices`, DESIGN_cli_noargs.md §c)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Not argparse's ``{a,b,c,…}``: one unbreakable token, past the edge, re-exposing
        # the hidden commands, saying nothing the listing below doesn't (§c).
        if self.metavar is None:
            self.metavar = "<command>"
        self.advanced_choices: list = []  # (name, help) for hidden sub-commands
        # Prefix resolution (DESIGN_cli_noargs.md §d) matches canonical names only;
        # aliases stay exact-match, which is why they survive at all.
        self.canonical_names: list = []
        self.alias_of: dict = {}

    def add_parser(self, name, advanced=False, aliases=(), **kwargs):
        if "help" in kwargs:
            kwargs.setdefault("description", kwargs["help"])
        self.canonical_names.append(name)
        for alias in aliases:
            self.alias_of[alias] = name
        if advanced:
            # Omit ``help`` so argparse builds no listing entry for this command
            # (leaving it out of both ``-h`` and the ``help`` tree), but keep the
            # description so ``<cmd> <name> -h`` still explains itself.
            self.advanced_choices.append((name, kwargs.get("help", "")))
            kwargs.pop("help", None)
        return self._with_helpall(super().add_parser(name, aliases=aliases, **kwargs))

    @staticmethod
    def _with_helpall(parser):
        """Give every sub-command its own ``--helpall`` (see :class:`_HelpAllAction`),
        so the full-including-hidden listing is reachable at any level, not just root."""
        parser.add_argument(
            "--helpall", action=_HelpAllAction,
            help="Show this command's full sub-tree, hidden maintenance commands included"
        )
        return parser


class WrapAwareArgumentParser(argparse.ArgumentParser):
    """The root parser. argparse gives sub-parsers the parser's class but not its
    `formatter_class`, so the class sets the wrap-aware formatter and the sub-parsers action
    for every level."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("formatter_class", WrapAwareHelpFormatter)
        super().__init__(*args, **kwargs)
        self.register("action", "parsers", _DescFromHelpSubParsersAction)

    def exit(self, status=0, message=None):
        # Every help print and usage error in the tree funnels through argparse's own
        # `exit`, so this is the one place that can say "only help happened"
        # (DESIGN_logging.md §3).
        if message:
            self._print_message(message, sys.stderr)
        raise UsageExit(status)

    def error(self, message):
        # A missing-required-argument error answers itself with the command's own help,
        # then names what is missing last, where the eye lands — except in chat, where
        # a help dump costs a screenful (DESIGN_cli_noargs.md §a).
        if message.startswith("the following arguments are required"):
            from stamind.sentinels import is_json_frontend
            if is_json_frontend():
                self.exit(2, red(f"{self.prog}: error: {message}\n")
                          + dim("Run " + cmd(f"{self.prog} -h") + " for usage.\n"))
            self.print_help(sys.stderr)
            self.exit(2, red(f"\n{self.prog}: error: {message}\n"))
        super().error(message)


# A selector endpoint reaching back from today (`-7d`, `-2w..+1w`) starts with a dash, so
# argparse reads it as an option and reports a missing value. It is glued to its flag as
# `--date=-7d..` instead — the one form argparse takes verbatim (DESIGN_cli_selectors.md §6).
_NEGATIVE_SELECTOR_RE = re.compile(r"-\d+(\.\d+)?[dw](\.\.|$)")


def _needs_equals(value: Optional[str]) -> bool:
    return bool(value) and value.startswith("-") and bool(_NEGATIVE_SELECTOR_RE.match(value))


def pull_flags(default: Any = False) -> argparse.ArgumentParser:
    """The parent parser of every command that reads Garmin: `--no-pull` or `--force-pull`.
    A sub-command of a group that takes them too passes `argparse.SUPPRESS`, else its default
    overwrites the group's and `progress --no-pull weeks` pulls. A new parser per call:
    argparse shares a parent's actions with every child."""
    parser = argparse.ArgumentParser(add_help=False)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--no-pull", action="store_true", dest="no_pull", default=default,
        help="Skip the Garmin/Calendar pull check, reading purely from the SQLite cache"
    )
    group.add_argument(
        "--force-pull", action="store_true", dest="force_pull", default=default,
        help="Force a Garmin/Calendar refresh even within the refresh-minutes window, "
             "bypassing the cache-reuse throttle"
    )
    return parser


def _canonical_option(action: argparse.Action) -> str:
    """The most explicit spelling of an option (argparse accepts any registered one)."""
    return max(action.option_strings, key=len)

def _build_keyword_spec(parser: argparse.ArgumentParser) -> dict:
    """Map every dashless spelling of one level's options to its action (`--from-date` gives
    `from-date`, `-y` gives `y`). An action marked `dashless = False` is left out: a command at
    its level took the word (`sm progress weeks`, DESIGN_progress_page.md §6)."""
    spec: dict = {}
    for action in parser._actions:
        if isinstance(action, (argparse._HelpAction, argparse._SubParsersAction)):
            continue
        if not action.option_strings:
            continue  # positional — bound by position, not by keyword
        if getattr(action, "dashless", True) is False:
            continue
        for opt in action.option_strings:
            kw = opt.lstrip("-")
            if kw in spec and spec[kw] is not action:
                warn(f"ambiguous dashless keyword '{kw}'")
            spec[kw] = action
    return spec

def _subparsers_action(parser: argparse.ArgumentParser):
    """This level's sub-parsers action, or None for a leaf command."""
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    return None


def _subparser_choices(parser: argparse.ArgumentParser) -> dict:
    """The sub-command/alias -> sub-parser map for this level (empty for leaf commands)."""
    action = _subparsers_action(parser)
    return action.choices if action is not None else {}


def _resolve_subcommand(action, token: str, exact_only: bool = False) -> Optional[str]:
    """A typed sub-command token's canonical name, or None: the exact name or an alias, then
    (unless `exact_only`) a prefix of one canonical name. An ambiguous prefix exits 2
    (DESIGN_cli_noargs.md §d)."""
    names = getattr(action, "canonical_names", None) or list(action.choices)
    if token in names:
        return token
    canonical = getattr(action, "alias_of", {}).get(token)
    if canonical is not None:
        return canonical
    if exact_only:
        return None
    matches = [name for name in names if name.startswith(token)]
    if len(matches) == 1:
        return matches[0]
    if matches:
        print(red(f"Ambiguous command '{token}' — matches: " + ", ".join(sorted(matches))),
              file=sys.stderr)
        raise UsageExit(2)
    return None

def _print_command_tree(
    parser: argparse.ArgumentParser, indent: int = 0, include_advanced: bool = False
) -> None:
    """Print every command below `parser` with its one-line help, where argparse's `-h` shows
    one level. `include_advanced` (`help --all`) adds the hidden commands after their siblings."""
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        for choice_action in action._choices_actions:
            label = "  " * indent + bold(choice_action.metavar)
            print(format_labeled_paragraph(label, choice_action.help or ""))
            _print_command_tree(
                action.choices[choice_action.dest], indent + 1, include_advanced
            )
            if indent == 0:
                print()
        if include_advanced:
            for name, help_text in getattr(action, "advanced_choices", []):
                label = "  " * indent + yellow(name)
                help_line = yellow((help_text or "") + "  [maintenance]")
                print(format_labeled_paragraph(label, help_line))


def _reorder_subparsers_action(action: argparse._SubParsersAction, order: list) -> None:
    """Sort one level's help listing by `order`; names not in it keep their order, last."""
    rank = {name: i for i, name in enumerate(order)}
    end = len(order)
    action._choices_actions.sort(key=lambda ca: rank.get(ca.dest, end))


def sort_command_tree(parser: argparse.ArgumentParser, order_map: dict, path: str = "") -> None:
    """Reorder the whole parser tree's help by usefulness (DESIGN_cli_noargs.md §c).

    ``order_map`` maps a level's key — ``""`` for the top level, else the parent
    command's canonical name — to that level's sub-commands most-useful first.
    """
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        order = order_map.get(path)
        if order:
            _reorder_subparsers_action(action, order)
        seen: set = set()
        for ca in action._choices_actions:
            child = action.choices[ca.dest]
            if id(child) in seen:
                continue
            seen.add(id(child))
            sort_command_tree(child, order_map, ca.dest)


class _HelpAllAction(argparse.Action):
    """`--helpall` on every level: prints this command's whole sub-tree, hidden commands
    included, as `help --all` does; on a leaf it prints the command's `-h`."""

    def __init__(self, option_strings, dest=argparse.SUPPRESS,
                 default=argparse.SUPPRESS, help=None):
        super().__init__(option_strings=option_strings, dest=dest,
                         default=default, nargs=0, help=help)

    def __call__(self, parser, namespace, values, option_string=None):
        has_subcommands = any(
            isinstance(a, argparse._SubParsersAction) for a in parser._actions
        )
        if not has_subcommands:
            parser.print_help()
            parser.exit()
        print(bold(wrap_text(parser.description or "")))
        print()
        _print_command_tree(parser, include_advanced=True)
        parser.exit()


def translate_dashless_argv(parser: argparse.ArgumentParser, tokens: list) -> list:
    """Rewrite dashless options (`workout adapt message "..." no-pull`) into `--flag` form by
    reading the parser tree; `parse_args` still validates, so both syntaxes work, even mixed.
    The loop is the rules in precedence order. A known keyword takes the next token as its
    value whatever it is (a goal titled `date`). Exact sub-commands resolve before keywords,
    prefixes after, each emitted by its canonical name (DESIGN_cli_noargs.md §d)."""
    spec = _build_keyword_spec(parser)
    sub_action = _subparsers_action(parser)
    sub_choices = sub_action.choices if sub_action is not None else {}

    def descend(canonical: str, rest: list) -> list:
        return [canonical] + translate_dashless_argv(sub_choices[canonical], rest)

    out: list = []
    i, n = 0, len(tokens)
    while i < n:
        tok = tokens[i]
        tok_lower = tok.lower()
        if tok.startswith("-"):
            nxt = tokens[i + 1] if i + 1 < n else None
            if tok in parser._option_string_actions and _needs_equals(nxt):
                out.append(f"{tok}={nxt}")
                i += 2
                continue
            out.append(tok)
            i += 1
            continue
        if sub_action is not None:
            canonical = _resolve_subcommand(sub_action, tok_lower, exact_only=True)
            if canonical is not None:
                out.extend(descend(canonical, tokens[i + 1:]))
                return out
        if tok_lower == "help":
            out.append("--help")
            return out
        action = spec.get(tok_lower)
        if action is not None:
            out.append(_canonical_option(action))
            nargs = action.nargs
            nxt = tokens[i + 1] if i + 1 < n else None
            if nargs == 0:
                i += 1
            elif nargs in ("+", "*"):
                if nxt is not None:
                    out.extend(nxt.split(","))
                    i += 2
                else:
                    i += 1
            elif nargs == "?":
                takes = (
                    nxt is not None
                    and not nxt.startswith("-")
                    and nxt.lower() not in spec
                    and nxt.lower() not in sub_choices
                )
                if takes:
                    out.append(nxt)
                    i += 2
                else:
                    i += 1
            else:
                if nxt is not None and _needs_equals(nxt):
                    out[-1] = f"{out[-1]}={nxt}"
                    i += 2
                elif nxt is not None:
                    out.append(nxt)
                    i += 2
                else:
                    i += 1
            continue
        if sub_action is not None:
            canonical = _resolve_subcommand(sub_action, tok_lower)
            if canonical is not None:
                out.extend(descend(canonical, tokens[i + 1:]))
                return out
            fallback = parser.get_default("_fallback_subcommand")
            if fallback is not None and i == 0:
                # A parser may name the sub-command an unrecognised word in the
                # sub-command slot belongs to, so `sm journal 5a0e` reads as
                # `sm journal show 5a0e` while `prune` stays a real sub-command a run id
                # cannot collide with (DESIGN_logging.md §7). argparse cannot express
                # both a positional and sub-commands at one level — the bare token
                # always goes to the latter. Only the first token qualifies: later ones
                # are the values of the dashed options passed through above.
                out.extend(descend(fallback, tokens[i:]))
                return out
        out.append(tok)
        i += 1
    return out
