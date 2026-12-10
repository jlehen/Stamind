"""How a revision lands, and how it is taken back.

The write path for a `RevisionProposal` — what `workout adapt`, `workout tweak` and the
strength pass produce. `workout generate` has its own, in `generate.py`, because a
proposal for a whole span is a different shape.

A move arrives as two halves — the session at its new date, and the slot it left — and
both are resolved before anything is written, so the write sees one uniform list.
Nothing is deleted: a session a pass ends becomes a void revision, and a moved one
becomes a void at the source plus a revision at the destination carrying the same lineage
(DESIGN_workout_revisions.md §4, §11). A date the proposal mentions is read as holding
only the sessions named for it, so a pass that rewrites one session of a day has to say
which of its neighbours to keep; `_hold_around` works that out for the two passes that
need it, `workout_adapt` in `adapt.py` and `workout_generate_strength` in `generate.py`.
`workout_rollback` is the other direction — the sessions as they stood the moment before
a change ran.

It is one mixin of :class:`CoachService` — see coach/service/__init__.py.
"""
from contextlib import nullcontext
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from stamind.types import Workout
from stamind.analytics import intensity
from stamind.sports import canonical_sport
from stamind.output import step
from stamind.gcal.reconcile import verbose_events
from stamind.text import yellow
from stamind.coach import honoring, picture
from stamind.coach.proposals import RevisionProposal
from stamind.clock import today_str as _today_str
from stamind.coach.revisions import pair_revisions, replaces_source, rest_in_place_of
from stamind.strength import planner as strength_planner


class RevisionApplyMixin:
    @staticmethod
    def _vacated_rest(source: Workout, mover: Dict[str, Any]) -> Dict[str, Any]:
        """The rest day left on the date a move carried a session out of.

        Written here rather than asked of the week planner: the day it left is decided by
        the move itself, and a planner that forgot to name it used to leave a hole
        (DESIGN_workout_revisions.md §11)."""
        return rest_in_place_of(
            source, str(mover.get('change_reason') or ''),
            f"{source['title']} moved to {mover['date']}.",
        )

    @staticmethod
    def _move_source(
        entry: Dict[str, Any], by_slot: Dict[Tuple[str, str], Workout],
        completed_keys: set, claimed: set,
    ) -> Optional[Workout]:
        """The session an entry's `replaces` takes out of another slot, or None.

        Three answers are refused, because honouring half of one loses a session: a source
        no session stands in, a source the athlete has already trained, and a second entry
        claiming a source the first one took. A refused entry is still written where it
        stands — only its claim on the other day is dropped. Each refusal is a line for the
        terminal and the journal, never for the chat (DESIGN_output_verbosity.md §3).

        A destination that already holds a same-sport session is not refused: the moved
        session takes the slot, and apply ends the one standing there
        (DESIGN_workout_revisions.md §4).
        """
        source = replaces_source(entry)
        if source is None:
            return None
        if source not in by_slot:
            step(
                f"The coach says this {entry.get('date')} session came from "
                f"{source[0]}, where no session of yours stands — writing it where it "
                f"is and leaving {source[0]} alone.",
                yellow,
            )
            return None
        if source in completed_keys:
            step(
                f"The coach moved the {source[0]} session to {entry.get('date')}, but "
                f"you have already trained it — writing the new session and leaving "
                f"{source[0]} alone.",
                yellow,
            )
            return None
        if source in claimed:
            step(f"Two sessions came back for the {source[0]} session — keeping the "
                 f"first.", yellow)
            return None
        return by_slot[source]

    def _resolve_moves(
        self, adapted: List[Dict[str, Any]], window_workouts: List[Workout],
        completed_keys: set, trained_days: Set[str],
    ) -> List[Dict[str, Any]]:
        """Turns each accepted `replaces` into the slot the session leaves and the
        lineage it carries there, and fills the day it left
        (DESIGN_workout_revisions.md §11).

        A date a move empties gets a rest day, unless another entry already covers it,
        another session still stands there, or an activity is already recorded on it
        (`trained_days`).
        """
        by_slot = {
            (w['date'], canonical_sport(w['sport_type'])): w for w in window_workouts
        }
        out: List[Dict[str, Any]] = []
        movers: Dict[Tuple[str, str], Dict[str, Any]] = {}   # source slot -> its mover
        for entry in adapted:
            occupant = self._move_source(entry, by_slot, completed_keys, set(movers))
            if occupant is None:
                out.append(entry)
                continue
            entry = {
                **entry,
                'replaces_slot': (occupant['date'], occupant['sport_type']),
                'replaces_lineage': occupant['id'],
            }
            movers[(occupant['date'], canonical_sport(occupant['sport_type']))] = entry
            out.append(entry)

        covered = {w.get('date') for w in out}
        for source, mover in movers.items():
            day = source[0]
            if day in covered:
                continue
            # A rest day written after the athlete trained would be graded broken by what
            # they did before it existed (DESIGN_workout_revisions.md §11).
            if day in trained_days:
                continue
            # Another session still stands on the day it left, so the day is not empty
            # and a rest row there would contradict it.
            if any(
                w['date'] == day
                and (w['date'], canonical_sport(w['sport_type'])) not in movers
                for w in window_workouts
            ):
                continue
            out.append(self._vacated_rest(by_slot[source], mover))
            covered.add(day)
        return out

    @staticmethod
    def _hold_around(
        days: List[str], window_workouts: List[Dict[str, Any]],
        written: Sequence[Dict[str, Any]] = (),
    ) -> List[Tuple[str, str]]:
        """The other sessions of a date the strength planner named on its own.

        Apply reads a date the proposal mentions as holding only the sessions named for it
        and voids the rest (DESIGN_workout_revisions.md §9.1). The week planner knows that
        and names what it keeps; a kilogram change arrives after it has spoken, on a day it
        may never have mentioned, so Thursday's intervals would be removed because the belt
        squat went up 5 kg (DESIGN_strength_tracking.md §9). A date one of the week
        planner's `written` rows names is left out: its answer already says what it keeps.
        """
        strength = canonical_sport('strength_training')
        written_dates = {w['date'] for w in written}
        return [
            (w['date'], canonical_sport(w['sport_type']))
            for w in window_workouts
            if w['date'] in days and w['date'] not in written_dates
            and canonical_sport(w['sport_type']) != strength
        ]

    def workout_revision_apply(
        self, proposal: RevisionProposal
    ) -> None:
        """Appends a revision's sessions under one change, and lets Calendar follow.

        Takes the whole proposal so the range and the displacement decisions are the ones
        the week planner actually made, not a reconstruction.

        A session the pass drops becomes a void revision rather than a `DELETE`, and one it
        moves to another day or substitutes cross-sport becomes a void at the source plus a
        revision at the destination carrying the same lineage — the swap shape, which is
        what keeps the adaptation tally following the session
        (DESIGN_workout_revisions.md §4/§11). The voids go first, so a moved session's
        newest revision is always the copy (§8).
        """
        proposed_workouts = proposal.workouts
        start_date, end_date = proposal.range_start, proposal.range_end
        # Read before the change opens, so every decision below is made against the plan
        # as it stood, not against rows this pass has already appended.
        existing_workouts = self._db.get_workouts(
            start_date=start_date, end_date=end_date
        )
        by_slot = {
            (w['date'], canonical_sport(w['sport_type'])): w for w in existing_workouts
        }

        # The slots a move takes a session OUT of, each named by the entry that takes it
        # there. `pair_revisions` keeps them out of the displacement rule: the session left,
        # so whatever else lands on its date is not what replaced it.
        moved_out: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for pw in proposed_workouts:
            named = pw.get('replaces_slot')
            if named:
                moved_out[(named[0], canonical_sport(named[1]))] = pw

        # The session standing where a move lands, unless it moves out itself (a swap).
        # The moved session takes the slot, so this one ends there (§4).
        landing = sorted(
            {(pw['date'], canonical_sport(pw['sport_type'])) for pw in moved_out.values()}
        )
        taken_over = [
            by_slot[slot] for slot in landing if slot in by_slot and slot not in moved_out
        ]

        # The session each cross-sport substitution continues, and every session a touched
        # date no longer keeps, decided by the rule the preview showed (§4, §9.1).
        pairs, removals = pair_revisions(proposed_workouts, existing_workouts, proposal.held)
        took_over = {id(pair.proposal): pair.original for pair in pairs
                     if pair.is_swap and not pair.proposal.get('replaces_slot')}
        not_kept = [*took_over.values(), *removals]

        # A pass that writes into a range with no session wrote the schedule itself, so it is
        # stored as a `workout generate` (DESIGN_week_as_written.md D5).
        kind = proposal.kind
        if not existing_workouts:
            kind = "generate"
        # The reason is also the athlete's line about this change, in the one column both
        # revision commands use (DESIGN_change_heads_up.md §6).
        with self._db.workout_change(
            kind=kind, summary=proposal.reason, note=proposal.reason,
        ) as change:
            for (day, sport), mover in moved_out.items():
                source = by_slot.get((day, sport))
                if source is None:
                    continue
                step(
                    f"Moving {source['title']} ({source['sport_type']}) from {day} to "
                    f"{mover['date']}",
                )
                change.void(
                    date=source['date'], sport_type=source['sport_type'],
                    reason=mover.get('modification_reason') or proposal.reason,
                )

            for ew in [*not_kept, *taken_over]:
                step(
                    f"Removing overridden workout: {ew['title']} ({ew['sport_type']}) "
                    f"on {ew['date']}",
                )
                change.void(
                    date=ew['date'], sport_type=ew['sport_type'],
                    reason=proposal.reason,
                )

            for w in proposed_workouts:
                slot = (w['date'], canonical_sport(w['sport_type']))
                existing = by_slot.get(slot)
                # A new-sport session continues the one it is paired with (§4); a move
                # carries its source's lineage (§11).
                if w.get('replaces_slot'):
                    lineage_id = w.get('replaces_lineage')
                else:
                    displaced = took_over.get(id(w))
                    lineage_id = displaced['id'] if displaced else None
                zone_currency, zone_sec = intensity.parse_planned_zones(w)
                # The flag belongs to the TEST, not to the slot: a returned change on a
                # benchmark's date that does not re-emit benchmark_type is the model saying
                # this session is no longer that test, so blank it rather than let the
                # carry-forward resurrect it onto a replacement
                # (DESIGN_benchmark_workouts.md §4.2).
                clear_benchmark = bool(
                    existing and existing['benchmark_type'] and not w.get('benchmark_type')
                )
                change.append(
                    date=w['date'],
                    sport_type=w['sport_type'],
                    title=w['title'],
                    short_name=w.get('short_name'),
                    summary=w.get('summary'),
                    description=w['description'],
                    duration_minutes=w.get('duration_minutes'),
                    rpe=w.get('rpe'),
                    tss=w.get('tss'),
                    reason=w.get('modification_reason'),
                    benchmark_type=w.get('benchmark_type'),
                    clear_benchmark=clear_benchmark,
                    lineage_id=lineage_id,
                    # The strength planner's exercises, written with the revision they
                    # belong to (DESIGN_strength_tracking.md §9).
                    prescribed_sets=w.get('prescribed_sets'),
                    # Worked out from the steps (DESIGN_endurance_steps.md §5).
                    planned_zone_currency=zone_currency,
                    planned_zone_sec=zone_sec,
                    steps=w.get('steps'),
                )

        # Stamped on the athlete's `y`, never on a proposal they declined (§8).
        honoring.stamp(self._db, proposal.covered_constraint_ids)
        strength_planner.record_checks(self._db, proposal)
        # What the run read, for the next morning to compare with (DESIGN_quiet_morning.md §3).
        picture.remember(self._db, proposal)

    def workout_revision_record_no_change(self, proposal: RevisionProposal) -> None:
        """Records a pass that proposed nothing. Every revision command's no-change branch
        calls this, and it is the only write on that path.

        Two writes, neither of them a workout. The change row is written even though it
        appends nothing: an adapt that looked at the metrics and held is a real event, and
        `workout batches` reads it back as `(held)` — a run of them then says what it is
        rather than saying nothing (DESIGN_workout_revisions.md §3).

        And the pass still had the constraints in scope with authority over them, which is
        all `honored_at` claims — requiring a *change* would leave "no adaptation needed"
        flagged forever (§8). Separate from `workout_revision_apply` because there is
        nothing to apply, and outside the propose call because a propose writes nothing.
        """
        with self._db.workout_change(kind=proposal.kind, summary=proposal.reason):
            pass
        honoring.stamp(self._db, proposal.covered_constraint_ids)
        # A pass that weighed a session's kilograms and kept them has still weighed them,
        # which is what stops tomorrow asking again (DESIGN_strength_tracking.md §9).
        strength_planner.record_checks(self._db, proposal)
        picture.remember(self._db, proposal)

    def workout_rollback(
        self, change_id: Optional[int] = None, verbose: bool = False
    ) -> Dict[str, Any]:
        """Undoes a workout change — and every change made after it (§10).

        The sibling of `plan_rollback` on the workout axis: it puts the sessions back the
        way they were the moment before `change_id` ran, without touching the active plan
        version, so it also undoes a regeneration that never changed the strategy. With no
        target it undoes the newest change, which is what makes an adapt undoable on its
        own — point-in-time reverts what came AFTER the target, never what came before
        (DESIGN_plan_rollback.md §9, DESIGN_workout_revisions.md §10).

        Returns {change, restored_workouts, first_date, last_date, unhonored}.
        Raises ValueError when there is nothing to undo.
        """
        today_str = _today_str()
        changes = self._db.get_workout_changes(from_date=today_str)
        if not changes:
            raise ValueError(
                "No workout changes to roll back — nothing has been written yet."
            )
        if change_id is None:
            change_id = changes[0]["id"]
        target = next((c for c in changes if c["id"] == change_id), None)
        if target is None:
            raise ValueError(f"No workout change #{change_id}.")

        with verbose_events() if verbose else nullcontext():
            restored, unhonored = self._db.rollback_to_change(
                change_id, today_str,
                summary=f"Undo of change #{change_id} ({target['kind']}).",
            )
        return {
            'change': target,
            'restored_workouts': len(restored),
            'first_date': min((w['date'] for w in restored), default=None),
            'last_date': max((w['date'] for w in restored), default=None),
            # The restored plan predates these honorings, so they are unhonored again and
            # the caller says so (§8).
            'unhonored': unhonored,
        }
