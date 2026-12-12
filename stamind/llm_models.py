"""Which LLM Stamind talks to (DESIGN_model_selection.md): `config.llm_models` is the menu,
the `settings` row `llm_model` the choice, and a model's number is its menu position, never
stored. `settings set thinking-model` writes the choice; this module reads it.
"""

from typing import Any, Dict, List, Optional

from stamind import runtime
from stamind.config import config
from stamind.text import cmd

LLM_MODEL_SETTING = "llm_model"


def configured_models() -> List[str]:
    """The menu, in display order. Position i is model number i+1."""
    return config.llm_models


def stored_at() -> Optional[str]:
    """UTC ISO instant the stored choice was last written, or None if nothing is stored."""
    row = runtime.db.get_setting_row(LLM_MODEL_SETTING)
    return row["updated_at"] if row else None


def active_model() -> str:
    """The model to query: the stored choice if there is one, else the config default. The
    per-invocation `--llm-model` override sits above both and is applied by the client."""
    # Imported here, not at module scope: stamind.settings imports this module for the
    # menu validator, and it owns the one stored-then-config resolution (DESIGN_settings.md §3).
    from stamind import settings
    return settings.value(settings.THINKING_MODEL)


def active_source() -> str:
    """Where `active_model` came from — 'db' (stored choice) or 'config' (first menu entry)."""
    from stamind import settings
    return settings.resolve(settings.THINKING_MODEL).source


def list_models() -> List[Dict[str, Any]]:
    """The menu as display rows: {number, model, active}. An active model that is no longer in
    the config list is appended with number=None — still used, but it has no menu position to
    show (DESIGN_model_selection.md §3.3)."""
    active = active_model()
    models = configured_models()
    rows: List[Dict[str, Any]] = [
        {"number": i, "model": model, "active": model == active}
        for i, model in enumerate(models, start=1)
    ]
    if active not in models:
        rows.append({"number": None, "model": active, "active": True})
    return rows


def resolve_token(token: str) -> str:
    """Maps a model token, a menu number or a full identifier, to a model id; raises
    ValueError with a printable message when it names nothing on the menu. Off-menu ids are
    refused: `--llm-model` is the one-off escape hatch (DESIGN_model_selection.md §4). Also
    parses `llm.fast_model` from config.yaml, so the token may be an int."""
    token = str(token).strip()
    models = configured_models()
    if token.isdigit():
        number = int(token)
        if not 1 <= number <= len(models):
            raise ValueError(
                f"No model numbered {number} — the list has {len(models)} "
                f"{'entry' if len(models) == 1 else 'entries'}. Run "
                f"{cmd('settings list thinking-model')} to see them."
            )
        return models[number - 1]
    if token in models:
        return token
    raise ValueError(
        f"'{token}' is not in the config list. Run {cmd('settings list thinking-model')} to see "
        "the list, or add it to `llm.models` in config.yaml."
    )
