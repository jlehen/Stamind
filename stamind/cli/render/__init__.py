"""The voice a CLI process speaks in (DESIGN_render_persona.md). STAMIND_RENDER picks one
renderer at startup (`persona.py`) and `runtime.render` hands it out, so a command says what
happened and never asks which voice hears it. `expert.py` is the terminal's voice, `companion.py`
the bot's, built from the line builders `session_lines.py` and `plan_lines.py`, which `bot
morning` also calls (§3, §7). Command modules never import this package: they reach it through
`runtime.render`, whose builder defers the import (§7).
"""
