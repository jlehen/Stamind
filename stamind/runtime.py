"""The process-wide singletons, read as ``runtime.<name>`` at use time (ARCHITECTURE.md §6).
Each is built on first access in ``__getattr__``, with its imports inside its builder: so
importing a module builds nothing (``--help`` never touches the database), and the cycle
``coach`` → ``prompt`` → this module → ``coach`` never forms. Assigning a name
(``runtime.db = fake``) shadows the accessor for the process; tests do that.
"""
from typing import Any

# Name -> how to build it. Every import is deferred into the thunk; see the module
# docstring for why that is load-bearing rather than stylistic.
_BUILDERS = {}


def _builder(name):
    def register(fn):
        _BUILDERS[name] = fn
        return fn
    return register


@_builder("config")
def _build_config():
    from stamind.config import config
    return config


@_builder("db")
def _build_db():
    """The database handle, with the Calendar reconcile attached (DESIGN_workout_revisions.md
    §8). The app builds its handle here alone, so no command misses the pass; a handle
    built directly, as in a unit test, writes nothing to Calendar."""
    from stamind.db import Database
    from stamind.gcal.reconcile import reconcile
    return Database(calendar_hook=reconcile)


@_builder("garmin")
def _build_garmin():
    from stamind import garmin
    return garmin


@_builder("calendar_syncer")
def _build_calendar_syncer():
    """Reads the service-account credentials file, so it is built on first use and not at
    import: an instance with no Calendar configured never touches the file."""
    from stamind.gcal.client import CalendarSyncer
    return CalendarSyncer()


@_builder("coach_service")
def _build_coach_service():
    from stamind.coach.service import coach_service
    return coach_service


@_builder("prompt")
def _build_prompt():
    """The active prompt transport: TtyPrompt on a terminal, JsonPrompt under the bot,
    chosen from STAMIND_FRONTEND (stamind.prompt.make_prompt)."""
    from stamind.prompt import make_prompt
    return make_prompt()


@_builder("render")
def _build_render():
    """The active voice, chosen from STAMIND_RENDER (`cli/render/persona.make_renderer`,
    DESIGN_render_persona.md §2)."""
    from stamind.cli.render.persona import make_renderer
    return make_renderer()


def __getattr__(name: str) -> Any:
    """Builds a singleton on first access and caches it as a real module attribute.

    Caching into globals() means later reads skip this function entirely, so the cost
    is paid once and an assignment from a test still wins.
    """
    builder = _BUILDERS.get(name)
    if builder is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = builder()
    globals()[name] = value
    return value


def reset(*names: str) -> None:
    """Drops the named cached singletons, or all of them, so the next access rebuilds them."""
    for name in names or tuple(_BUILDERS):
        globals().pop(name, None)


__all__ = ["reset"] + sorted(_BUILDERS)
