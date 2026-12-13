"""Which layer is allowed to load which.

A layer is broken by one import line in one file, and nothing notices: the suite stays
green because everything still works, only slower and more tangled. So each rule is a
test that imports a module in a fresh interpreter and reads `sys.modules` afterwards —
what actually got loaded, not what the file says it imports.

Every rule is keyed on a module-name prefix, never on a list of files, so a new file
under a package is covered the day it is written. The rules themselves are written
out in ARCHITECTURE §14, "Which layer may load which".
"""
import glob
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _modules_loaded_by(import_lines: str, prefixes: tuple) -> list:
    """The modules matching `prefixes` that a fresh interpreter has loaded after running
    `import_lines`. Raises if the probe itself fails."""
    probe = (
        f"{import_lines}\n"
        "import sys\n"
        f"hit = sorted(m for m in sys.modules if m.startswith({prefixes!r}))\n"
        "print('LOADED:' + repr(hit))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe], cwd=REPO, capture_output=True, text=True
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    line = [ln for ln in result.stdout.splitlines() if ln.startswith("LOADED:")][-1]
    return eval(line[len("LOADED:"):])       # a repr of a list of strings, from our probe


class TestAnalyticsIsPure(unittest.TestCase):
    """`stamind/analytics/` is training maths over rows it is handed.

    Importing any of it must not pull in the storage layer. The rule is what lets the
    coach, the CLI and the bot share one load model without each of them paying for a
    database package it is not using.

    A module here may still take a database handle as an argument — `adherence_window`
    does. It is being handed one that someone else built; that is not the same as
    importing `stamind.db`.
    """

    def test_no_analytics_module_loads_the_database_package(self):
        offenders = {}
        for path in sorted(glob.glob(os.path.join(REPO, "stamind", "analytics", "*.py"))):
            name = os.path.basename(path)[:-3]
            module = "stamind.analytics" if name == "__init__" else f"stamind.analytics.{name}"
            loaded = _modules_loaded_by(f"import {module}", ("stamind.db",))
            if loaded:
                offenders[module] = loaded
        self.assertEqual(
            offenders, {},
            "these analytics modules load the storage layer; take the rows as an "
            f"argument instead of importing stamind.db: {offenders}",
        )


class TestTheChatPackageNeedsNoTelegram(unittest.TestCase):
    """`stamind/chat/` is the Telegram front-end's own code, apart from the process.

    `chat/telegram_api.py` is the only module that names `python-telegram-bot`, and it
    imports the library inside each function rather than at module scope, so importing
    anything under `stamind/chat/` loads none of it. That is what makes the whole
    front-end — the routing tables, the keyboards, the scheduler and `ChatBot` itself —
    unit-testable without the library, and what lets `sm bot route` read the router's
    intent table out of `chat/routing.py` without a chat front-end turning up on a
    command line.
    """

    def test_no_chat_module_loads_the_telegram_library(self):
        offenders = {}
        for path in sorted(glob.glob(os.path.join(REPO, "stamind", "chat", "*.py"))):
            name = os.path.basename(path)[:-3]
            module = "stamind.chat" if name == "__init__" else f"stamind.chat.{name}"
            loaded = _modules_loaded_by(f"import {module}", ("telegram",))
            if loaded:
                offenders[module] = loaded
        self.assertEqual(
            offenders, {},
            "these chat modules load python-telegram-bot at import; the library is named "
            "in chat/telegram_api.py alone, inside the function that needs it, not here: "
            f"{offenders}",
        )


class TestTheStartupPathLoadsNoClient(unittest.TestCase):
    """Starting the CLI loads neither the model client nor the Garmin or Google libraries
    (ARCHITECTURE §14): a module the dispatcher reaches imports them inside the function that
    calls them."""

    def test_the_cli_entry_point_loads_no_client(self):
        loaded = _modules_loaded_by("import stamind_cli", (
            "requests", "stamind.openrouter", "stamind.garmin", "garminconnect",
            "googleapiclient"))
        self.assertEqual(
            loaded, [],
            "importing stamind_cli loads these; move the import into the function that "
            f"needs it: {loaded}",
        )


if __name__ == "__main__":
    unittest.main()
