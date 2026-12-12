"""Google Calendar, outbound and inbound (DESIGN_calendar_lineage.md,
DESIGN_calendar_signal_ingest.md, DESIGN_workout_revisions.md §8). Lowest first: `history` (an
event's History section and load line), `event` (what an event says, no Google import),
`client` (the only file that calls the API) and `reconcile` (the pass after a change commits).
Why it is `gcal` and re-exports nothing: ARCHITECTURE.md §15.
"""
