"""Stamind's command handlers, one module or package per command family; `stamind_cli` wires
them into argparse. A handler reads its singletons from `stamind.runtime`, which builds each on
first use and is the module a test patches (ARCHITECTURE §6).
"""
