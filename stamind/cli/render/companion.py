"""The athlete's voice, on top of the expert one (DESIGN_render_persona.md §2, §3).

`CompanionRenderer` extends `ExpertRenderer`, so the set of methods it overrides IS the
list of surfaces companion mode has opted into; anything it does not override falls back
to the expert form. Each override is the *when* — which line builder in
`session_lines.py` or `plan_lines.py` says this, and with what."""
from typing import Any, Dict, List, Optional, Tuple

from stamind import runtime, signals
from stamind.analytics.adherence import MINOR, unplanned_kind
from stamind.coach.proposals import RevisionProposal
from stamind.config import config
from stamind.constraint_ending import ending_words
from stamind.page_files import sync as page_files
from stamind.sentinels import emit_buttons
from stamind.strength.prescription import exercise_lines
from stamind.text import green, wrap_text
from stamind.output import notice
from stamind.clock import shift, today_str as _today_str
from stamind.cli.common import print_strength_notes
from stamind.cli.render.expert import ExpertRenderer
from stamind.cli.render.plan_lines import (
    simple_goal_line, simple_plan_setup_line, simple_plan_shaping_line,
    simple_plan_wrapped_line, simple_preference_words, simple_runway_lines,
)
from stamind.cli.render.proposal_lines import simple_revision_lines, strength_update_text
from stamind.cli.render.session_lines import (
    SIMPLE_SESSION_RULE, simple_benchmark_question, simple_compare_lines, simple_day_lines,
    simple_date_word, simple_day_word, simple_span_words, simple_week_lines,
)


def _short_day(workouts: list, day: str, verdicts: dict) -> None:
    """One day in the chat: each session's short line where the pages are published, and
    "Tell me more" under the day when a line stands for a longer text
    (DESIGN_short_messages.md §4, §5)."""
    short = page_files.pages_published(runtime.db)
    for line in simple_day_lines(workouts, day, verdicts, short=short):
        print(line)
    page = page_files.day_button(runtime.db, workouts, day)
    if page:
        emit_buttons([], page=page)


def _sessions(count: int) -> str:
    return f"{count} session{'s' if count != 1 else ''}"


def _whose_day(day: str, today: str) -> str:
    """Whose session a note is about: "today's", "yesterday's", else the day word's."""
    if day == today:
        return "today's"
    if day == shift(today, -1):
        return "yesterday's"
    return f"{simple_day_word(day, today)}'s"


class CompanionRenderer(ExpertRenderer):
    """The athlete's voice: prose, day words, no IDs, no commands they cannot type.

    Overrides only what it words differently; everything else falls through to the
    expert form, which is what makes that fallback structural rather than a discipline
    (DESIGN_bot_simple_frontend.md §6). Tone rule: lead with what is next, state gaps as
    neutral facts after the lead, never open with a miss."""

    # -- workout adapt --

    def adapt_reason(self, reason: str) -> None:
        # No report header: the reason is already prose.
        print(f"\n{wrap_text(reason)}")

    def adapt_strength_update(self, proposal: RevisionProposal) -> None:
        self.adapt_reason(strength_update_text(proposal))

    def adapt_no_change(self) -> None:
        print(green("\nAll clear — the plan stands as it is. 💪"))

    def tweak_no_change(self) -> None:
        print("\nSo I left your week as it is.")

    def adapt_confirm_words(self) -> Tuple[str, str]:
        return "Here's what I'd change:", "Shall I make these changes?"

    def adapt_discarded(self) -> None:
        print("\nOkay — nothing changed.")

    def adapt_applied(self) -> None:
        print(green("Done — your week is updated. 💪"))

    def today_after_change(self, workouts: list, verdicts: dict, today: str) -> None:
        """Today's sessions as the briefing draws them, once a proposal about today was
        answered (DESIGN_waiting_proposal.md §4)."""
        print()
        _short_day(workouts, today, verdicts)

    def session_note_kept(self, session: Dict[str, Any], day: str) -> None:
        print(f"I kept your words as a note on {_whose_day(day, _today_str())} "
              f"“{session['title']}”.")

    def session_note_question(self, text: str, day: str, today: str) -> str:
        return (
            f"You wrote: “{text.strip()}”\n"
            f"Which of {_whose_day(day, today)} sessions was that about?"
        )

    def session_note_not_kept(self) -> None:
        print("Okay — I won't keep it with a session.")

    # -- confirming a note's candidates --
    # The companion's main felt surface once notes stop riding the coach: she says
    # something, and this is what asks before anything is stored
    # (DESIGN_bot_simple_frontend.md §12.3). Day words, no IDs, no ISO spans (§6).

    def constraint_candidate_question(
        self, title: str, start: str, end: str, today: str, ask_training: bool = False,
        no_end_days: Optional[int] = None,
    ) -> str:
        """The no-end-date sentence comes before "Can you train during it?", so the message
        still closes on the question its buttons answer (DESIGN_constraint_ending.md §4.2)."""
        question = (
            f"Shall I remember this constraint? “{title}” — "
            f"{simple_span_words(start, end, today)}"
        )
        after = []
        if no_end_days:
            after.append(f"You gave no end date, so I took {no_end_days} days. "
                         "I'll ask you before it ends.")
        if ask_training:
            after.append("Can you train during it?")
        if not after:
            return question
        return f"{question}. {' '.join(after)}"

    def constraint_captured(
        self, constraint_id: int, title: str, start: str, end: str, today: str
    ) -> None:
        print(green("Noted — I'll work around that 👍"))

    def constraint_candidate_discarded(self) -> None:
        print("Okay — I won't note that one.")

    def constraints_open_ended(self, titles: List[str], text: str) -> None:
        """One forwardable message: her words are quoted so a Telegram forward carries
        the preference to the operator without retyping (§12.3, 2026-09-16)."""
        print(wrap_text(simple_preference_words(text)))

    def constraint_plan_shaping(self, constraint_id: int, impact: Dict[str, Any]) -> None:
        """The same fact, without the commands: the question whether to adjust the week
        follows this capture, and `plan generate` is operator work the athlete cannot run
        (DESIGN_bot_simple_frontend.md §12.10)."""
        print(wrap_text(simple_plan_shaping_line(impact)))

    def signal_candidate_question(
        self, metric: str, value: Optional[float], start: str, end: str, today: str,
        *, new_category: bool,
    ) -> str:
        words = signals.metric_words(metric)
        shown = "" if value is None else f" ({value:g})"
        when = simple_span_words(start, end, today)
        if new_category:
            # The ladder's second rung still reads as one question, but says plainly that
            # this is a kind of note she has not logged before (§6 of the signal design).
            return f"That's a new one for me — log it as “{words}”{shown}, {when}?"
        return f"Shall I log this signal? “{words}”{shown} — {when}"

    def signal_candidate_choice(
        self, near: str, metric: str, value: Optional[float], start: str, end: str,
        today: str,
    ) -> str:
        shown = "" if value is None else f" ({value:g})"
        when = simple_span_words(start, end, today)
        return (
            f"Shall I log this signal?{shown} — {when}\n"
            f"As “{signals.metric_words(near)}”, which I already use, or as "
            f"“{signals.metric_words(metric)}”, which is new?"
        )

    def signal_logged(
        self, metric: str, days: int, start: str, end: str, today: str
    ) -> None:
        print(green("Logged — thanks for telling me 👍"))

    def signal_candidate_discarded(self) -> None:
        print("Okay — I won't log that one.")

    def signal_not_logged(self, metric: str) -> None:
        print("Hmm — that didn't save. Tell me again in a bit?")

    # -- `signal add` / `signal rm` (DESIGN_calendar_signals.md §5.4) --

    def signal_added(
        self, written: List[Dict[str, Any]], metric: str, value: Optional[float],
        label: str, start: str, end: str, missing: List[str],
    ) -> None:
        if not written:
            self.signal_not_logged(metric)
            return
        emoji = signals.signal_emoji(metric)
        words = signals.metric_words(metric)
        shown = "" if value is None else f" ({value:g})"
        when = simple_span_words(start, end, _today_str())
        note = f" — {label}" if label else ""
        print(green(f"Logged {emoji} {words}{shown} for {when}{note} 👍"))
        if missing:
            n = len(missing)
            print(f"Couldn't save {n} day{'s' if n != 1 else ''} to the calendar.")

    def signal_removed(
        self, rows: List[Dict[str, Any]], metric: Optional[str],
        start: Optional[str], end: Optional[str],
    ) -> None:
        if metric and start and end:
            emoji = signals.signal_emoji(metric)
            words = signals.metric_words(metric)
            when = simple_span_words(start, end, _today_str())
            print(green(f"Removed {emoji} {words} from {when} 👍"))
            return
        count = len(rows)
        print(green(f"Removed {count} signal{'s' if count != 1 else ''} 👍"))

    def signal_remove_none(self) -> None:
        print("Nothing to remove — that signal is already gone.")

    # -- listings --

    def workout_list(
        self, workouts: list, verdicts: dict, args, *, start_date: Optional[str],
        end_date: Optional[str], ids: list, names_a_range: bool,
    ) -> None:
        # Single-day windows stay in companion voice ("📅 Today" and `workout show -d <day>`);
        # multi-day or workout-ID calls fall back to the expert table.
        if not (start_date and start_date == end_date):
            super().workout_list(
                workouts, verdicts, args, start_date=start_date, end_date=end_date,
                ids=ids, names_a_range=names_a_range,
            )
            return
        # `workout show` of a day is the day in full, as "Full day in chat" asks
        # (DESIGN_short_messages.md §4).
        if (getattr(args, "verbose", 0) or 0) >= 2:
            for line in simple_day_lines(workouts, start_date, verdicts):
                print(line)
            return
        _short_day(workouts, start_date, verdicts)

    def workout_generate_preview(self, proposal) -> bool:
        # Dated session lines, not a table: the runway button makes this preview reachable
        # by tap in chat (DESIGN_runway_nudge.md §6).
        print(f"\n{wrap_text(proposal.reasoning)}\n")
        if not proposal.workouts:
            notice("The coach proposed no sessions — nothing to apply.")
            return False
        for line in simple_week_lines(list(proposal.workouts)):
            print(line)
        # The kilograms are what the athlete is being asked to accept on a gym day, so they
        # are shown here too (DESIGN_strength_tracking.md §9).
        for w in proposal.workouts:
            for line in exercise_lines(w.get('prescribed_sets') or []):
                print(f"   {line}")
        print_strength_notes(proposal)
        print()
        return True

    def workout_compare(
        self, days: list, *, start_date: str, end_date: str, sport_filter: Optional[str],
        informational: list, covered_ranges: list,
    ) -> None:
        # The discrepancy lines, the load-from-RPE note and the in-mesocycle/off-plan
        # distinction are expert detail: the glyph on each line is the whole verdict here,
        # and an effort under the minor-load bar is not mentioned at all
        # (DESIGN_bot_simple_frontend.md §6). It asks the same question the expert view
        # asks; it just keeps two of the three answers apart only on screen.
        kept = []
        for date_str, results, unplanned in days:
            worth_a_line = [
                a for a in unplanned
                if unplanned_kind(
                    a, date_str, covered_ranges, config.minor_activity_load_threshold
                ) != MINOR
            ]
            if results or worth_a_line:
                kept.append((date_str, results, worth_a_line))
        for line in simple_compare_lines(kept, start_date, end_date, _today_str()):
            print(line)

    def calendar_marked(self, marked: int) -> None:
        # Bookkeeping on the operator's Calendar; chat is not the audit surface (§6).
        return

    def revision_preview(self, proposal: RevisionProposal, heading: str) -> None:
        print(f"\n{heading}")
        for index, entry in enumerate(simple_revision_lines(proposal)):
            if index:
                print(f"\n{SIMPLE_SESSION_RULE}")
            print(f"\n{entry}")
        # The kilograms not being rechecked is hers to know too, in the same words
        # (DESIGN_strength_tracking.md §9).
        if proposal.strength_notice:
            print(f"\n{wrap_text(proposal.strength_notice)}")

    # -- goals a tap can reach --

    def goal_row(self, goal: dict, today: str) -> None:
        from stamind.db.objectives import GOAL_ARCHIVED, goal_state
        # An archived goal was called off and says nothing at all in companion mode
        # (§11 tone rule) — the sentence that follows is the whole of what she hears.
        if goal_state(goal, today) == GOAL_ARCHIVED:
            return
        print(simple_goal_line(goal, today))

    def goal_added(self) -> None:
        print(green("All set 🎯"))
        print(wrap_text(simple_plan_setup_line()))

    def goal_updated(self) -> None:
        print(green("Done — that's updated 👍"))

    def goal_stood_down(self, archived: dict) -> None:
        if archived.get('archived_workouts'):
            print(wrap_text(
                "I've cleared the sessions that were building toward it — nothing else "
                "on your schedule changes."
            ))

    def goal_called_off(self, goal: dict, archived: dict, today: str) -> None:
        # The tone rule does the mourning: this is the last time she hears about it, and
        # nothing here names the reinstate command, which is the operator's (§12.6).
        print(green(f"Okay — {goal['title']} is off the list."))
        self.goal_stood_down(archived)

    # -- constraints an edit can reach --

    def constraint_replan_offer(self, impact: Dict[str, Any]) -> Optional[str]:
        print(wrap_text(simple_plan_shaping_line(impact)))
        return None

    def constraint_honor_hint(self, constraint_id: int) -> None:
        """Draws nothing: every route it names — `workout generate`, `plan generate` —
        is operator work the athlete cannot run (§12.9). The same shape as
        `runway_hint`, and for the same reason."""

    # -- settings --

    def setting_changed(self, name: str, stored: str, before: str) -> None:
        # The confirm already read the change back as its effect; this only says it took
        # (DESIGN_bot_simple_frontend.md §12.7).
        print(green("Done — that's set 👍" if stored != before
                    else "That's already how it is 👍"))

    # -- a test result (DESIGN_benchmark_from_chat.md §1, §3) --

    def benchmark_confirm_question(
        self, kind: str, value: float, prev: Optional[dict], crosses: bool, date: str,
        session: Optional[dict], note: Optional[str],
    ) -> str:
        return simple_benchmark_question(kind, value, prev, date, session, note, _today_str())

    def benchmark_not_recorded(self) -> None:
        print("Okay — nothing written down.")

    def benchmark_recorded(self, row: dict, prev: Optional[dict]) -> None:
        print(green("Written down 💪"))

    def benchmark_replan(self) -> None:
        print(wrap_text(
            "That's a big enough change that your plan should be rebuilt around it — "
            f"{config.telegram_operator_name} takes care of that from the computer."
        ))

    # -- `workout generate --propose`, saved for a tap (DESIGN_long_runs_beside_chat.md §4) --

    def schedule_words(self, count: int, replaced: int, start: str, end: str) -> str:
        words = f"Shall I schedule these {_sessions(count)}?"
        if replaced:
            span = simple_span_words(start, end, _today_str())
            words += f" They replace the {_sessions(replaced)} planned from {span}."
        return words

    def replace_sessions_words(self, count: int, start: str, end: str) -> str:
        span = simple_span_words(start, end, _today_str())
        return (
            f"You already have {_sessions(count)} planned from {span}. New weeks would "
            "replace them if you accept them. Shall I plan these weeks?"
        )

    def weeks_need_a_new_plan(self) -> None:
        print(wrap_text(
            "I can't plan your next weeks yet: your training plan needs rebuilding first, and "
            f"{config.telegram_operator_name} takes care of that from the computer."
        ))

    # -- a doubted learning's answer --

    def learning_kept(self, learning: Dict[str, Any]) -> None:
        print(green("Thanks — good to know, I'll keep that in mind."))

    def learning_demoted(self, learning_id: int, result: Optional[str]) -> None:
        if result == "retired":
            print(green("Got it — I've set that idea aside."))
            return
        print(green("Got it — I'll lean on that less."))

    # -- one-liners --

    def constraint_removed(self, constraint_id: int) -> None:
        print(green("Done — I've dropped that one and will stop working around it 👍"))

    def constraint_ended(self, constraint_id: int, title: str, end: str, was: str) -> None:
        print(green(f"Done — “{title}” ended yesterday, and I'll stop working around it 👍"))

    def constraint_already_ended(self, constraint_id: int, end: str) -> None:
        """No id, no ISO date and no flag: `--purge` is unreachable from chat."""
        print("That one has already ended.")

    def constraint_end_kept(self, constraint_id: int, end: str, today: str) -> str:
        return f"Okay — it {ending_words(end, today)}."

    def constraint_extended(self, constraint_id: int, end: str) -> str:
        return f"Okay — extended through {simple_date_word(end)}."

    def runway_hint(self, state: Optional[Dict[str, Any]], today: str) -> None:
        """Draws nothing: the morning push words this fact itself, and one fact gets one
        wording per message (DESIGN_runway_nudge.md §6)."""

    def adapt_plan_behind(self, state: Optional[Dict[str, Any]], today: str) -> None:
        # The morning push's plan-cliff wording, reached from adapt: the sentence
        # already exists, it just was not reachable from here
        # (DESIGN_render_persona.md §5).
        lines = simple_runway_lines(state, today) if state else [
            simple_plan_wrapped_line()
        ]
        for line in lines:
            print(wrap_text(line))

    def queue_hint(self, questions: int, messages: int) -> None:
        """Draws nothing: the bot brings the questions itself, and a hint about a
        command she cannot type is noise (DESIGN_athlete_queue.md §5.2)."""

    def queue_acted(self, item: Dict[str, Any], action: str, line: Optional[str]) -> None:
        """Only the kind's own line: the tapped message already shows her choice
        (DESIGN_athlete_queue.md §6.1)."""
        if line:
            print(wrap_text(line))
