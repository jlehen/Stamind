"""Strength tracking (DESIGN_strength_tracking.md): what the athlete lifted, and what the
next session asks them to lift.

`vocabulary.py` (the exercise table from `exercises.tsv`, DESIGN_exercise_table.md),
`sets.py` (an activity's sets, read from Garmin once, then frozen), `history.py` (the
recent lifting, written for the strength planner), `prescription.py` (a session's
description, built from its prescribed sets), and the strength planner:
`planner_sessions.py` (which sessions it is asked about, and `has_work`, which the morning
push asks too), `planner.py` (the call and what is done with its answers),
`planner_prompt.py` (what the call tells the model; `progression.md` beside it is the
science only it reads) and `planner_checks.py` (the checks on what comes back).
"""
