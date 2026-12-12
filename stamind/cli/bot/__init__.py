"""The `bot` command family: hidden commands the Telegram bot spawns, never typed by the athlete
(DESIGN_bot_simple_frontend.md §4.2, §5.3, §12). Three shapes and no fourth (§12.1): a **view**
runs fixed argv, a **picker** lets a tap choose the row, a **capture** reads values out of the
message. Anything else is expert work, so nothing here reaches `plan generate`, a model role or
`restart`.

The files: `views` (the views, the Garmin check, `bot changes`), `morning` (the morning message,
`bot today`), `session_questions` (what the morning message and the Garmin check ask once a
session is in), `route` (the intent classifier), `extraction` (what every capture's model call
shares), `capture` (the note inbox, the dispatch between intents), `goal` (a new goal, the
`new_goal` queue kind), `setting` (`change_setting`), `edit` (a change to a row the athlete has,
`edit` and `pick`), `test_result` (a fitness-test result, DESIGN_benchmark_from_chat.md),
`hand_off` (`pass_to_coach`, `adjust_week`), `parser`. `bot queue` is in
`cli/queue_commands.py`, `bot strength_ingest` in `cli/strength_ingest.py`.

Four imports stay inside their functions: the three reads of the OpenRouter client and the one
of `coach.engine.notes`. `stamind_cli` imports this package's parser, so hoisting one puts
`requests` on every command's startup path (ARCHITECTURE.md §14).
"""
