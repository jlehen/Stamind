"""The `workout` command family. `parser` binds each handler, so `stamind_cli` imports only
`add_workout_parser`. `listing` (list, show), `compare`, `generate` with `strength_only` and
`proposal` (`--propose`, the `proposal` kind), `adapt` (adapt, tweak), `rollback` (rollback,
batches), `heads_up` (notify), `calendar_sync` (push, prune-calendar), `cut_short` (its queue
kind); `session_line` and `revisions` render what several commands share.
"""
