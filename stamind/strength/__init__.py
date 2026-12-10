"""Strength tracking (DESIGN_strength_tracking.md): what the athlete lifted, and what the
next session asks them to lift.

- `vocabulary.py` — the exercise table, read from `exercises.tsv`: the key the database
  stores for an exercise, and the words a person reads (DESIGN_exercise_table.md).
- `sets.py` — a strength activity's sets, read from Garmin once and then frozen.
- `questions.py` — the two questions the athlete is queued: are these sets final, and what
  was this group the watch could not name.
- `history.py` — the recent lifting written out for the strength planner to read.
- `prescription.py` — a strength session's description, built from its prescribed sets.
- `planner_sessions.py` — which sessions the strength planner is asked about, and
  `has_work`, the same test asked by the morning push.
- `planner.py` — the strength planner: the call, and what is done with the answers.
- `planner_prompt.py` — what that call tells the model. `progression.md` beside it is the
  shipped science only this call reads.
- `planner_checks.py` — the checks on what comes back.
"""
