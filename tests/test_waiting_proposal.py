"""A proposal that waits for the athlete's answer (DESIGN_waiting_proposal.md).

It is Thursday. A 90-minute ride is planned, and the week planner would cut it to 60 easy
minutes. Each case saves that proposal, or lets a run save it, and checks one rule.
"""
import contextlib
import io
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from tests.helpers import bind_test_db, clear_all_tables, rebind_test_db, run_cli, save_workout
from tests import test_db_path

test_db = bind_test_db(test_db_path("test_waiting_proposal.db"))

import stamind_cli  # noqa: F401 — the CLI binds its handles at import, before the rebind

from stamind import athlete_queue, runtime
from stamind.cli import queue as queue_cli
from stamind.cli.render import proposal_lines
from stamind.cli.render.session_lines import sport_emoji
from stamind.cli.render.session_lines import SIMPLE_DONE_LINE
from stamind.cli.workouts import proposal as saved_proposal
from stamind.cli.workouts.heads_up import WEEK_CHANGED_LINE
from stamind.cli.workouts.heads_up import newest_written
from stamind.coach import picture
from stamind.coach.proposals import RevisionPair, RevisionProposal
from stamind.coach.revisions import pair_revisions
from stamind.config import config
from stamind.sentinels import BUTTONS_SENTINEL, FLUSH_SENTINEL, QUEUE_SENTINEL
from stamind.settings import ADAPT_LAST_SEEN
from stamind.clock import shift, today_str
from stamind.cli.render.proposal_lines import UNCHANGED

THURSDAY_8AM = datetime(2026, 10, 8, 8, 0).astimezone()
THURSDAY, FRIDAY, SATURDAY = "2026-10-08", "2026-10-09", "2026-10-10"


def queue_lines(out):
    """The SM-QUEUE payloads a run wrote, in order."""
    return [json.loads(line[len(QUEUE_SENTINEL):]) for line in out.split("\n")
            if line.startswith(QUEUE_SENTINEL)]


class _Case(unittest.TestCase):
    """Thursday 08:00 in the athlete's chat, with the 90-minute ride planned for today."""

    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        test_db.set_setting("push_morning_time", "08:00")
        test_db.set_setting("push_evening_time", "21:00")
        self.now = THURSDAY_8AM
        moving_clock = patch("stamind.clock.now", side_effect=lambda: self.now)
        moving_clock.start()
        self.addCleanup(moving_clock.stop)
        self.garmin = MagicMock()
        for patcher in (
            patch.object(runtime, "garmin", self.garmin, create=True),
            patch("stamind.runtime.calendar_syncer"),
            patch.dict(os.environ, {"STAMIND_FRONTEND": "json", "STAMIND_RENDER": "simple"}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(runtime.reset, "render", "prompt")
        runtime.reset("render")
        save_workout(test_db, THURSDAY, "cycling", "Intervals",
                     description="[Intervals]\n90 minutes with intervals.",
                     duration_minutes=90, rpe=7, tss=90)

    def at(self, hour, minute=0, days=0):
        self.now = THURSDAY_8AM.replace(hour=hour, minute=minute) + timedelta(days=days)

    def eased(self, day=THURSDAY, title="Easy ride", minutes=60, **fields):
        """The week planner's proposal: the ride of `day` becomes easy minutes."""
        workouts = [{
            "date": day, "sport_type": "cycling", "title": title,
            "description": f"[{title}]\n{minutes} easy minutes.",
            "modification_reason": "Rough night.", "duration_minutes": minutes,
            "rpe": 3, "tss": 30,
        }]
        pairs, removals = pair_revisions(
            workouts, test_db.get_workouts(start_date=day, end_date=day)
        )
        fields.setdefault("week_planner_changed", True)
        return RevisionProposal(
            reason="Rough night.", workouts=workouts, range_start=THURSDAY, range_end=day,
            pairs=pairs, removals=removals, **fields,
        )

    def save(self, **kwargs):
        """A proposal saved and sent, as the athlete has it."""
        item = saved_proposal.save(self.eased(**kwargs), newest_written())
        if item is not None:   # a second save in the same instant queues nothing
            athlete_queue.sent(item)
        return item

    def tap(self, item, action="a1"):
        """A tap on an item's button."""
        _code, out, _err = run_cli(["bot", "queue", str(item["id"]), action])
        return out

    def step(self):
        """What a wake of the bot's scheduler runs when the line has something to send."""
        _code, out, _err = run_cli(["bot", "queue", "--next"])
        return out

    def ride(self, day=THURSDAY):
        return test_db.get_workout(day, "cycling")

    def outcome(self, item):
        return test_db.get_queue_item(item["id"])["outcome"]

    def trained_at(self, time="12:00:00"):
        test_db.save_completed_activity(
            activity_id="a-ride", date=THURSDAY, start_time=f"{THURSDAY} {time}",
            activity_name="Ride", activity_type="cycling", duration_sec=5400,
            distance_km=40.0, elevation_gain_m=0.0, avg_hr=140, max_hr=160, rpe=None,
            tss=90.0,
        )


class AnswerTest(_Case):
    """What each answer does (§4)."""

    def test_change_it_writes_what_was_saved_and_asks_nobody_again(self):
        item = self.save()
        with patch.object(runtime.coach_service, "workout_adapt",
                          side_effect=AssertionError("the week planner was asked again")):
            out = self.tap(item)
        self.assertIn(saved_proposal.APPLIED_LINE, out)
        self.assertEqual((self.ride()["title"], self.ride()["duration_minutes"]),
                         ("Easy ride", 60))
        self.assertEqual(self.outcome(item), athlete_queue.ANSWERED)
        # The athlete watched it happen, so no heads-up line waits (§4).
        self.assertEqual(test_db.waiting_changes(), [])

    def test_change_it_on_today_shows_today_as_it_now_stands(self):
        """The briefing above the proposal shows the 90 minutes, and the proposal may show
        the new session as a summary only, so the reply is where the athlete reads it."""
        out = self.tap(self.save())
        reply = out[out.index(saved_proposal.APPLIED_LINE):]
        self.assertIn("Today: Easy ride — 60 min", reply)
        self.assertIn("60 easy minutes.", reply)

    def test_a_session_done_before_the_change_keeps_its_done_line(self):
        """A run at 06:30, then "Change it" on the proposal that eases the evening ride."""
        save_workout(test_db, THURSDAY, "running", "Easy run", duration_minutes=30)
        test_db.save_completed_activity(
            activity_id="a-run", date=THURSDAY, start_time=f"{THURSDAY} 06:30:00",
            activity_name="Run", activity_type="running", duration_sec=1800,
            distance_km=5.0, elevation_gain_m=0.0, avg_hr=130, max_hr=150, rpe=None,
            tss=25.0,
        )
        out = self.tap(self.save(held=((THURSDAY, "running"),)))
        reply = out[out.index(saved_proposal.APPLIED_LINE):]
        self.assertIn("Today: Easy run — 30 min\n" + SIMPLE_DONE_LINE, reply)
        self.assertIn("Today: Easy ride — 60 min", reply)

    def test_a_move_is_not_told_in_the_terminals_words(self):
        """Thursday's ride moves to Saturday. "Moving Intervals (cycling) from 2026-10-08
        to 2026-10-10" is a line for the terminal and the journal: the chat has read the
        proposal, and the reply opens on "Done"."""
        proposal = self.eased(day=SATURDAY)
        proposal.workouts[0]["replaces_slot"] = (THURSDAY, "cycling")
        out = self.tap(saved_proposal.save(proposal, newest_written()))
        self.assertTrue(self.ride()["removed"])
        self.assertEqual(self.ride(SATURDAY)["title"], "Easy ride")
        self.assertNotIn("Moving", out)
        self.assertIn(saved_proposal.APPLIED_LINE, out)

    def test_change_it_on_another_day_shows_no_session(self):
        save_workout(test_db, SATURDAY, "cycling", "Long ride", duration_minutes=180)
        out = self.tap(self.save(day=SATURDAY))
        reply = out[out.index(saved_proposal.APPLIED_LINE):]
        self.assertNotIn("Today:", reply)

    def test_a_tap_writes_no_picture(self):
        """Thursday evening's run wrote its picture when it saved the proposal. Accepted on
        Friday at 07:00, the tap writes none, so the 08:00 push compares with Thursday's
        (DESIGN_quiet_morning.md §5)."""
        item = self.save(seen=picture.take(test_db, THURSDAY))
        self.assertIsNotNone(test_db.get_setting(ADAPT_LAST_SEEN))
        test_db.clear_setting(ADAPT_LAST_SEEN)
        self.tap(item)
        self.assertIsNone(test_db.get_setting(ADAPT_LAST_SEEN))

    def test_keep_it_as_planned_writes_nothing_and_pulls_nothing(self):
        item = self.save()
        self.at(15)
        out = self.tap(item, "a2")
        # No briefing stood above a proposal about today, so the reply shows today (§4).
        reply = out[out.index(saved_proposal.KEPT_LINE):]
        self.assertIn("Today: Intervals — 90 min", reply)
        self.assertEqual(self.ride()["duration_minutes"], 90)
        self.assertEqual(self.outcome(item), athlete_queue.ANSWERED)
        self.garmin.ensure_data.assert_not_called()


class ShortProposalTest(_Case):
    """The proposal in a published chat: its short text above the question, one message,
    and "Tell me more" (DESIGN_short_messages.md §3, §5)."""

    def three_changes(self):
        """Thursday's ride eased with a change line, Friday's yoga removed, and on Saturday
        a new long ride the planner wrote no change line for."""
        save_workout(test_db, FRIDAY, "yoga", "Mobility yoga", duration_minutes=25,
                     description="[Mobility yoga]\n25 minutes for the hips.")
        workouts = [
            {"date": THURSDAY, "sport_type": "cycling", "title": "Easy ride",
             "description": "[Easy ride]\n60 easy minutes.", "duration_minutes": 60,
             "change": "60 easy minutes", "modification_reason": "Rough night."},
            {"date": SATURDAY, "sport_type": "cycling", "title": "Long ride",
             "description": "[Long ride]\n2 h easy.", "duration_minutes": 120},
        ]
        before = test_db.get_workouts(start_date=THURSDAY, end_date=SATURDAY)
        pairs, _removals = pair_revisions(workouts, before)
        return RevisionProposal(
            reason="Rough night, so the hard days move back.", workouts=workouts,
            range_start=THURSDAY, range_end=SATURDAY, pairs=pairs,
            removals=(test_db.get_workout(FRIDAY, "yoga"),), week_planner_changed=True,
            before=tuple(before),
        )

    def test_each_changed_day_has_an_entry(self):
        self.assertEqual(proposal_lines.simple_change_lines(self.three_changes()), [
            f"{sport_emoji('cycling')} Today · Easy ride, 60 min\n"
            f"    was {sport_emoji('cycling')} Intervals, 90 min",
            f"{sport_emoji('rest')} Fri 09 · nothing planned\n"
            f"    was {sport_emoji('yoga')} Mobility yoga, 25 min → dropped",
            f"{sport_emoji('cycling')} Sat 10 · Long ride, 120 min\n    nothing was planned",
        ])

    def tired_monday(self):
        """The week of 2026-11-09 moved to this Thursday. Tired, the athlete asked for rest
        today: the easy ride goes to Friday, Friday's heavy gym to Monday in place of the
        light one, and the coach swapped the weekend's tempo and long rides on its own."""
        sat, sun, mon, tue, wed = (shift(THURSDAY, n) for n in range(2, 7))
        before = [
            {"date": THURSDAY, "sport_type": "cycling", "title": "Easy Aerobic Ride",
             "duration_minutes": 60},
            {"date": FRIDAY, "sport_type": "strength_training", "title": "Gym (Heavy)",
             "duration_minutes": 90},
            {"date": sat, "sport_type": "cycling", "title": "HIIT", "duration_minutes": 105},
            {"date": sun, "sport_type": "rest", "title": "Rest Day", "duration_minutes": 0},
            {"date": mon, "sport_type": "strength_training", "title": "Gym (Light)",
             "duration_minutes": 60},
            {"date": tue, "sport_type": "cycling", "title": "Tempo", "duration_minutes": 100},
            {"date": wed, "sport_type": "cycling", "title": "Long Ride",
             "duration_minutes": 135},
        ]

        def moved(source, day):
            return {**source, "date": day, "change": "moved here",
                    "replaces_slot": (source["date"], source["sport_type"])}

        workouts = [
            {"date": THURSDAY, "sport_type": "rest", "title": "Rest Day"},
            moved(before[0], FRIDAY), moved(before[1], mon),
            moved(before[6], tue), moved(before[5], wed),
        ]
        pairs, removals = pair_revisions(workouts, before)
        return RevisionProposal(
            reason="As asked, today is rest.", workouts=workouts, range_start=THURSDAY,
            range_end=wed, pairs=pairs, removals=removals, before=tuple(before),
        )

    def test_a_week_of_moves_reads_day_by_day(self):
        """Each day says what it holds now, and under it what it held before and where that
        went; the days in between say they are unchanged (D18)."""
        ride, gym, rest = (sport_emoji(s) for s in ("cycling", "strength_training", "rest"))
        self.assertEqual("\n".join(proposal_lines.simple_change_lines(self.tired_monday())), (
            f"{rest} Today · Rest Day\n"
            f"    was {ride} Easy Aerobic Ride, 60 min → Fri 09\n"
            f"{ride} Fri 09 · Easy Aerobic Ride, 60 min\n"
            f"    was {gym} Gym (Heavy), 90 min → Mon 12\n"
            f"{ride} Sat 10 · HIIT, 105 min (unchanged)\n"
            f"{rest} Sun 11 · Rest Day (unchanged)\n"
            f"{gym} Mon 12 · Gym (Heavy), 90 min\n"
            f"    was {gym} Gym (Light), 60 min → dropped\n"
            f"{ride} Tue 13 · Long Ride, 135 min\n"
            f"    was {ride} Tempo, 100 min → Wed 14\n"
            f"{ride} Wed 14 · Tempo, 100 min\n"
            f"    was {ride} Long Ride, 135 min → Tue 13"
        ))

    def test_unchanged_days_are_left_out_past_a_week(self):
        proposal = self.tired_monday()
        late = {"date": shift(THURSDAY, 7), "sport_type": "cycling", "title": "Recovery spin",
                "duration_minutes": 45}
        pairs, removals = pair_revisions(
            [*proposal.workouts, late], [*proposal.before, {**late, "duration_minutes": 30}])
        later = RevisionProposal(
            reason="", workouts=[*proposal.workouts, late], range_start=THURSDAY,
            range_end=late["date"], pairs=pairs, removals=removals,
            before=(*proposal.before, {**late, "duration_minutes": 30}),
        )
        text = "\n".join(proposal_lines.simple_change_lines(later))
        self.assertNotIn(UNCHANGED, text)
        self.assertIn("Thu 15 · Recovery spin, 45 min\n    was "
                      f"{sport_emoji('cycling')} Recovery spin, 30 min", text)

    def test_a_session_that_keeps_its_title_shows_the_change_line(self):
        gym = {"date": SATURDAY, "sport_type": "strength_training", "title": "Gym",
               "duration_minutes": 60}
        lighter = {**gym, "change": "split squats 40 → 36 kg"}
        proposal = RevisionProposal(
            reason="", workouts=[lighter], range_start=SATURDAY, range_end=SATURDAY,
            pairs=(RevisionPair(lighter, gym, False),), before=(gym,),
        )
        self.assertEqual(proposal_lines.simple_change_lines(proposal), [
            f"{sport_emoji('strength_training')} Sat 10 · Gym, 60 min\n"
            "    split squats 40 → 36 kg",
        ])

    def test_a_rest_day_is_named_and_not_titled(self):
        ride = {"date": SATURDAY, "sport_type": "cycling", "title": "Long ride", "change": "added"}
        rest = {"date": SATURDAY, "sport_type": "rest", "title": "Rest"}
        proposal = RevisionProposal(
            reason="", workouts=[ride], range_start=SATURDAY, range_end=SATURDAY,
            pairs=(RevisionPair(ride, rest, True),), before=(rest,),
        )
        self.assertIn("\n    was a rest day", proposal_lines.simple_change_lines(proposal)[0])

    def test_the_short_text_opens_with_the_reason_and_ends_with_the_list(self):
        text = proposal_lines.short_text(self.three_changes(), saved_proposal.REPLACES_LINE)
        self.assertTrue(text.startswith(saved_proposal.REPLACES_LINE + "\n\nRough night"))
        self.assertTrue(text.endswith("Sat 10 · Long ride, 120 min\n    nothing was planned"))
        self.assertNotIn("[Easy ride]", text)

    def test_the_page_shows_each_session_in_full(self):
        page = proposal_lines.page_content(self.three_changes())
        self.assertEqual(page["summary"], "Rough night, so the hard days move back.")
        thursday, removed, saturday = page["cards"]
        # Each card opens with its day's lines in the chat (D18).
        lines = proposal_lines.simple_change_lines(self.three_changes())
        self.assertEqual([thursday["line"], removed["line"], saturday["line"]], lines)
        self.assertEqual(thursday["why"], "Rough night.")
        # A new title: no passage to read first, so the whole text is shown open (§6.2).
        self.assertEqual((thursday["changes"], thursday["open"]), ([], True))
        self.assertEqual(thursday["text"], "[Easy ride]\n60 easy minutes.")
        # What she gives up is on the page too, before she answers (§6.2, D8).
        self.assertEqual(thursday["before"], "[Intervals]\n90 minutes with intervals.")
        self.assertEqual(removed["text"], "[Mobility yoga]\n25 minutes for the hips.")
        self.assertEqual(saturday["before"], "")
        self.assertEqual(
            [card["d"] for card in page["cards"]],
            [THURSDAY, FRIDAY, SATURDAY],
        )

    def test_the_page_has_a_card_for_each_changed_day(self):
        """A day a session only left gets a card of its lines; a day that did not change
        gets none."""
        page = proposal_lines.page_content(self.tired_monday())
        days = [card["line"].split(" · ")[0].split(" ", 1)[1] for card in page["cards"]]
        self.assertEqual(days, ["Today", "Fri 09", "Mon 12", "Tue 13", "Wed 14"])
        self.assertEqual(
            [card["d"] for card in page["cards"]],
            [THURSDAY, FRIDAY, shift(THURSDAY, 4), shift(THURSDAY, 5), shift(THURSDAY, 6)],
        )

    def test_the_page_gets_a_rewritten_line_word_by_word(self):
        title = {"sport_type": "cycling", "title": "Ride", "date": SATURDAY}
        old = {**title, "description": "[Ride]\nRide 2 h, shorter than last week."}
        new = {**title, "description": "[Ride]\nRide 2 h, deliberately shorter than last week."}
        proposal = RevisionProposal(
            reason="", workouts=[new], range_start=SATURDAY, range_end=SATURDAY,
            pairs=(RevisionPair(new, old, False),),
        )
        card = proposal_lines.page_content(proposal)["cards"][0]
        self.assertFalse(card["open"])
        was, now = card["changes"][0]
        self.assertEqual((was["side"], was["label"]), ("gone", "🔴 Was:"))
        self.assertEqual("".join(text for text, _ in was["parts"]),
                         "Ride 2 h, shorter than last week.")
        self.assertEqual([text for text, changed in was["parts"] if changed], [])
        self.assertEqual((now["side"], now["label"]), ("came", "🟢 Now:"))
        self.assertEqual("".join(text for text, _ in now["parts"]),
                         "Ride 2 h, deliberately shorter than last week.")
        self.assertEqual([text for text, changed in now["parts"] if changed], ["deliberately"])

    def test_a_saved_proposal_keeps_its_short_text_and_its_page(self):
        item = saved_proposal.save(self.three_changes(), newest_written())
        self.assertIn("Fri 09 · nothing planned", item["payload"]["short"])
        self.assertEqual(len(item["payload"]["page"]["cards"]), 3)
        self.assertIn("Here's what I'd change:", item["payload"]["text"])

    def test_strength_update_text_fallbacks_and_stamped_batch_reason(self):
        batch = "Reason one. Reason two."
        proposal = RevisionProposal(
            reason=batch, range_start=THURSDAY, range_end=SATURDAY,
            workouts=[
                {"date": THURSDAY, "change": "Belt squat 140 → 145",
                 "modification_reason": "Reason one."},
                {"date": FRIDAY, "change": None, "modification_reason": "Reason two."},
                {"date": SATURDAY, "change": None, "modification_reason": batch},
            ],
        )
        self.assertEqual(
            proposal_lines.strength_update_text(proposal),
            "🏋️ Strength updated:\n"
            "Today · Belt squat 140 → 145\n"
            "Fri 09 · Reason two.\n"
            "Sat 10 · updated",
        )

    def sent(self, published):
        """`send_alone` in the chat, with the pages published or not."""
        params = "&k=KEY&b=pages&f=123" if published else ""
        upload = MagicMock()
        out = io.StringIO()
        with patch("stamind.page_files.sync.button_params", return_value=params), \
                patch("stamind.page_files.sync.after_command", upload), \
                contextlib.redirect_stdout(out):
            item = saved_proposal.save(self.three_changes(), newest_written())
            queue_cli.send_alone(item)
        return item, out.getvalue(), upload

    def test_published_it_is_one_message_with_tell_me_more(self):
        item, out, upload = self.sent(published=True)
        self.assertNotIn("Here's what I'd change:", out)
        [sent] = queue_lines(out)
        self.assertTrue(sent["text"].startswith("Rough night, so the hard days move back."))
        self.assertTrue(sent["text"].endswith(saved_proposal.QUESTION_LINE))
        self.assertIn("Today · Easy ride, 60 min", sent["text"])
        self.assertEqual(sent["page"], {
            "label": "🔎 Tell me more",
            "url": f"{proposal_lines.PAGE_URL}#p={item['id']}&k=KEY&b=pages&f=123",
        })
        # The files went up before the button, and the address is in no printed line.
        upload.assert_called_once()
        self.assertEqual(out.count("k=KEY"), 1)

    def test_unpublished_the_chat_reads_the_long_text_as_today(self):
        _item, out, upload = self.sent(published=False)
        self.assertIn("Here's what I'd change:", out)
        [sent] = queue_lines(out)
        self.assertEqual(sent["text"], saved_proposal.QUESTION_LINE)
        self.assertNotIn("page", sent)
        upload.assert_not_called()


PARAMS = "&k=KEY&b=pages&f=123"


def buttons_lines(out):
    """The SM-BUTTONS payloads a run wrote, in order."""
    return [json.loads(line[len(BUTTONS_SENTINEL):]) for line in out.split("\n")
            if line.startswith(BUTTONS_SENTINEL)]


class ShortDayTest(_Case):
    """One day in a published chat: each session's short line, and "Tell me more" under the
    day (DESIGN_short_messages.md §4, §5). It is Thursday; the ride has its short line."""

    def setUp(self):
        super().setUp()
        with test_db.workout_change(kind="adapt") as change:
            change.append(date=THURSDAY, sport_type="cycling", title="Intervals",
                          description="[Intervals]\n90 minutes with four intervals.",
                          duration_minutes=90, summary="Four hard blocks of six minutes.")
        self.upload = MagicMock()
        for patcher in (patch("stamind.page_files.sync.button_params", return_value=PARAMS),
                        patch("stamind.page_files.sync.after_command", self.upload)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def page_of(self, day):
        return {"label": "🔎 Tell me more",
                "url": f"{proposal_lines.PAGE_URL}#d={day}{PARAMS}"}

    def push(self, proposal):
        coach = MagicMock()
        coach.workout_adapt.return_value = proposal
        with patch.dict(config.data, {"telegram": {"push": {"adapt_first": True}}}), \
                patch.object(runtime, "coach_service", coach, create=True), \
                patch("stamind.cli.bot.morning.ensure_recent_data"):
            code, out, _err = run_cli(["bot", "morning", "--force"])
        self.assertEqual(code, 0)
        return out

    def test_the_briefing_shows_the_short_line_and_tell_me_more(self):
        out = self.push(RevisionProposal(
            reason="", workouts=[], range_start=THURSDAY, range_end=THURSDAY,
        ))
        self.assertIn("Four hard blocks of six minutes.", out)
        self.assertNotIn("four intervals", out)
        [row] = buttons_lines(out)
        self.assertEqual(row["buttons"][0]["label"], "👍 Got it")
        self.assertEqual(row["page"], self.page_of(THURSDAY))
        self.upload.assert_called()

    def test_on_a_morning_with_a_proposal_the_briefing_keeps_tell_me_more(self):
        """D8: the proposal is about Saturday, so the briefing stands above it, its own row
        holding the page button alone."""
        save_workout(test_db, SATURDAY, "cycling", "Long ride", duration_minutes=180)
        out = self.push(self.eased(day=SATURDAY))
        [row] = buttons_lines(out)
        self.assertEqual((row["buttons"], row["page"]), ([], self.page_of(THURSDAY)))

    def test_where_the_pages_are_not_published_the_day_is_whole_and_has_no_button(self):
        """D9: the briefing and "📅 Today" print the whole text, and no "Tell me more"."""
        with patch("stamind.page_files.sync.button_params", return_value=""):
            out = self.push(RevisionProposal(
                reason="", workouts=[], range_start=THURSDAY, range_end=THURSDAY,
            ))
            _code, today, _err = run_cli(["workout", "list", "-d", "today", "--no-pull"])
        self.assertIn("90 minutes with four intervals.", out)
        [row] = buttons_lines(out)
        self.assertEqual(row["buttons"][0]["label"], "👍 Got it")
        self.assertNotIn("page", row)
        self.assertIn("90 minutes with four intervals.", today)
        self.assertEqual(buttons_lines(today), [])

    def test_today_is_short_and_workout_show_is_the_day_in_full(self):
        _code, out, _err = run_cli(["workout", "list", "-d", "today", "--no-pull"])
        self.assertIn("Four hard blocks of six minutes.", out)
        [row] = buttons_lines(out)
        self.assertEqual(row["page"], self.page_of(THURSDAY))
        _code, out, _err = run_cli(["workout", "show", "-d", "today", "--no-pull"])
        self.assertIn("90 minutes with four intervals.", out)
        self.assertEqual(buttons_lines(out), [])

    def test_a_session_with_no_short_line_shows_its_text_and_brings_no_button(self):
        save_workout(test_db, FRIDAY, "running", "Easy run", description="[Easy run]\n40 min.",
                     duration_minutes=40)
        _code, out, _err = run_cli(["workout", "list", "-d", FRIDAY, "--no-pull"])
        self.assertIn("40 min.", out)
        self.assertEqual(buttons_lines(out), [])

    def test_after_an_answer_today_is_short_with_its_button(self):
        """Keep it as planned: today's ride as planned, in short, under the reply."""
        out = self.tap(self.save(), "a2")
        reply = out[out.index(saved_proposal.KEPT_LINE):]
        self.assertIn("Four hard blocks of six minutes.", reply)
        self.assertNotIn("four intervals", reply)
        self.assertIn(self.page_of(THURSDAY), [row["page"] for row in buttons_lines(out)])


class OutOfDateTest(_Case):
    """A tap that comes too late writes nothing (§4)."""

    def refused(self, item):
        out = self.tap(item)
        self.assertIn(saved_proposal.OUT_OF_DATE_LINE, out)
        self.assertEqual(self.ride()["duration_minutes"], 90)
        self.assertEqual(self.outcome(item), athlete_queue.STALE)

    def test_rule_1_a_later_change_wrote_a_session(self):
        item = self.save()
        save_workout(test_db, SATURDAY, "running", "Long run", duration_minutes=100)
        self.refused(item)

    def test_a_tap_that_waited_reads_its_proposal_again(self):
        """Monday 08:00:02: "Change it" on the 07:59 proposal waits for the morning run,
        which saves its own proposal in its place. The tap then writes nothing
        (DESIGN_long_runs_beside_chat.md §3)."""
        item = self.save()
        real_lock = test_db.week_lock
        replaced = []

        def morning_saves_meanwhile(*args, **kwargs):
            if not replaced:
                replaced.append(self.save(minutes=45))
            return real_lock(*args, **kwargs)

        with patch.object(test_db, "week_lock", side_effect=morning_saves_meanwhile):
            self.refused(item)

    def test_a_run_that_changed_nothing_does_not_put_it_out_of_date(self):
        item = self.save()
        with test_db.workout_change(kind="adapt", summary="held"):
            pass
        self.assertIn(saved_proposal.APPLIED_LINE, self.tap(item))

    def test_rule_2_a_day_it_changes_is_over(self):
        item = self.save()
        self.at(7, days=1)
        self.refused(item)

    def test_rule_3_the_ride_was_done_after_the_proposal_was_made(self):
        """08:00 the proposal, 12:00 the ride, 15:00 the tap. The tap pulls today's
        activities past the throttle before it decides."""
        item = self.save()
        self.garmin.ensure_data.side_effect = lambda *args, **kwargs: self.trained_at()
        self.at(15)
        self.refused(item)
        self.garmin.ensure_data.assert_called_once_with(THURSDAY, THURSDAY, force=True)

    def test_a_tap_within_15_minutes_pulls_nothing(self):
        """08:00 the proposal, 08:14 "Change it": no session was trained since."""
        item = self.save()
        self.at(8, 14)
        self.assertIn(saved_proposal.APPLIED_LINE, self.tap(item))
        self.garmin.ensure_data.assert_not_called()

    def test_a_tap_within_15_minutes_still_reads_what_is_stored(self):
        """An activity already stored that started at 08:03 still puts it out of date."""
        item = self.save()
        self.trained_at("08:03:00")
        self.at(8, 5)
        self.assertTrue(saved_proposal._spoiled_today(item, saved_proposal.out_of_date))
        self.garmin.ensure_data.assert_not_called()

    def test_a_tap_15_minutes_later_pulls(self):
        item = self.save()
        self.at(8, 15)
        self.tap(item)
        self.garmin.ensure_data.assert_called_once_with(THURSDAY, THURSDAY, force=True)

    def test_garmin_out_of_reach_uses_what_is_stored(self):
        item = self.save()
        self.garmin.ensure_data.side_effect = RuntimeError("Garmin down")
        self.at(15)
        self.assertIn(saved_proposal.APPLIED_LINE, self.tap(item))

    def test_a_proposal_about_another_day_pulls_nothing(self):
        save_workout(test_db, SATURDAY, "cycling", "Long ride", duration_minutes=180)
        item = self.save(day=SATURDAY)
        self.at(15)
        self.assertIn(saved_proposal.APPLIED_LINE, self.tap(item))
        self.garmin.ensure_data.assert_not_called()

    def test_a_tap_on_an_answered_proposal_says_it_is_settled(self):
        """Monday 12:30 the athlete types "ok" and the week is written. A tap on the old
        buttons at 12:31 must not say the week was left as it is
        (DESIGN_athlete_queue.md §14.3)."""
        item = self.save()
        self.tap(item, "a1")
        out = self.tap(item, "a2")
        self.assertIn(queue_cli.QUEUE_SETTLED_LINE, out)
        self.assertNotIn(saved_proposal.OUT_OF_DATE_LINE, out)

    def test_a_second_tap_on_a_proposal_that_went_out_of_date_keeps_its_line(self):
        item = self.save()
        save_workout(test_db, SATURDAY, "running", "Long run", duration_minutes=100)
        self.refused(item)
        self.assertIn(saved_proposal.OUT_OF_DATE_LINE, self.tap(item))


class StandAloneTest(_Case):
    """A proposal is sent when saved, is in no line and has no "Not now" (§3)."""

    def test_saving_a_proposal_closes_the_others_that_wait(self):
        first = self.save()
        self.at(8, 5)
        second = self.save(minutes=45)
        self.assertEqual(self.outcome(first), athlete_queue.STALE)
        self.assertEqual([item["id"] for item in saved_proposal.waiting()], [second["id"]])

    def test_it_is_in_no_line_and_not_counted(self):
        self.save()
        self.assertEqual(athlete_queue.line(), [])
        self.assertEqual(athlete_queue.waiting_counts(), (0, 0))
        _code, out, _err = run_cli(["queue", "answer"])
        self.assertEqual(queue_lines(out), [])

    def test_it_goes_out_as_text_then_a_message_with_two_answers(self):
        item = self.save()
        _code, out, _err = run_cli(["queue", "answer", str(item["id"])])
        [sent] = queue_lines(out)
        self.assertEqual(sent["text"], saved_proposal.QUESTION_LINE)
        self.assertEqual([b["label"] for b in sent["buttons"]],
                         ["✅ Change it", "💪 Keep it as planned"])
        text = out[:out.index(QUEUE_SENTINEL)]
        self.assertIn("Rough night.", text)
        self.assertIn("Here's what I'd change:", text)
        self.assertIn("Easy ride", text)

    def test_while_it_is_out_the_line_waits_and_its_answer_lets_the_line_go_on(self):
        """It is in no line, and it is out like any item (DESIGN_athlete_queue.md §13.2
        rule 6)."""
        athlete_queue.tell("Charge your watch tonight.")
        _code, out, _err = run_cli(["queue", "answer", str(self.save()["id"])])
        [sent] = queue_lines(out)
        self.at(9)
        self.assertFalse(athlete_queue.next_due())
        self.assertEqual(queue_lines(self.step()), [])
        [message] = queue_lines(self.tap(sent, "a2"))
        self.assertIn("Charge your watch tonight.", message["text"])

    def test_the_terminal_lists_it_and_answers_it_by_id(self):
        item = self.save()
        with patch.dict(os.environ, {"STAMIND_FRONTEND": "", "STAMIND_RENDER": ""}):
            _code, listed, _err = run_cli(["queue", "list"])
            prompt = MagicMock()
            prompt.choose.return_value = "a1"
            with patch.object(runtime, "prompt", prompt, create=True):
                _code, answered, _err = run_cli(["queue", "answer", str(item["id"])])
        # A terminal gets the one line, without today's sessions under it (§4).
        reply = answered[answered.index(saved_proposal.APPLIED_LINE):]
        self.assertNotIn("60 easy minutes.", reply)
        self.assertIn(f"#{item['id']}", listed)
        self.assertIn("Rough night.", listed)
        self.assertNotIn("Go through them", listed)
        self.assertIn("queue answer <id>", listed)
        _message, choices = prompt.choose.call_args.args
        self.assertEqual([c.value for c in choices], ["a1", "a2", athlete_queue.SKIP])
        self.assertEqual(self.ride()["duration_minutes"], 60)


class MorningPushTest(_Case):
    """With `adapt-first` on, the push proposes and writes no session change (§5, §7)."""

    def push(self, proposal):
        coach = MagicMock()
        coach.workout_adapt.return_value = proposal
        with patch.dict(config.data, {"telegram": {"push": {"adapt_first": True}}}), \
                patch.object(runtime, "coach_service", coach, create=True), \
                patch("stamind.cli.bot.morning.ensure_recent_data"):
            code, out, _err = run_cli(["bot", "morning", "--force"])
        self.assertEqual(code, 0)
        return coach, out

    def test_a_session_that_would_change_is_proposed_and_nothing_is_written(self):
        coach, out = self.push(self.eased())
        coach.workout_revision_apply.assert_not_called()
        self.assertEqual(self.ride()["duration_minutes"], 90)
        self.assertIsNone(test_db.newest_adapt())
        # The proposal changes today, so today as planned is not drawn above it: the
        # proposal's own line for today says both (§5).
        self.assertNotIn(BUTTONS_SENTINEL, out)
        briefing, proposal = out.split(FLUSH_SENTINEL, 1)
        self.assertNotIn("Today:", briefing)
        self.assertIn("Rough night.", proposal)
        self.assertIn("Today: Easy ride — 60 min (was Intervals, 90 min)", proposal)
        [sent] = queue_lines(out)
        self.assertEqual(sent["text"], saved_proposal.QUESTION_LINE)
        [item] = saved_proposal.waiting()
        self.assertEqual(item["payload"]["dates"], [THURSDAY])

    def _deload_plan(self, deload_start):
        """A plan whose first mesocycle ends on Sunday 11 October with a deload. The schedule
        runs on, so the morning has no line about its end either."""
        goal = test_db.add_objective(title="Winter 10k", target_date="2026-12-13",
                                     sport_type="running")
        test_db.save_macrocycle(
            objective_id=goal, strategy="s", goals_hash="g", constraints_hash="c",
            mesocycles=[{"name": "Build", "start_date": "2026-09-14", "end_date": "2026-10-11",
                         "focus": "f", "deload_start": deload_start},
                        {"name": "Peak", "start_date": "2026-10-12", "end_date": "2026-12-13",
                         "focus": "f"}],
        )
        save_workout(test_db, "2026-11-20", "running", "Later run")

    def test_on_a_deload_day_the_first_message_is_the_deload_line_alone(self):
        """A proposal that changes today draws no briefing, so the line stands alone
        (DESIGN_deload_weeks.md §11.1)."""
        self._deload_plan("2026-10-05")
        _coach, out = self.push(self.eased())
        briefing, proposal = out.split(FLUSH_SENTINEL, 1)
        self.assertEqual(briefing.strip(), "🔋 Deload, day 4 of 7.")
        self.assertIn("Rough night.", proposal)

    def test_the_day_before_a_deload_the_first_message_is_the_eve_line_alone(self):
        self._deload_plan("2026-10-09")
        _coach, out = self.push(self.eased())
        briefing, proposal = out.split(FLUSH_SENTINEL, 1)
        self.assertEqual(briefing.strip(), "🔋 Your deload starts tomorrow, until Sun 11 Oct.")
        self.assertIn("Rough night.", proposal)

    def test_a_proposal_about_another_day_comes_under_the_briefing(self):
        save_workout(test_db, SATURDAY, "cycling", "Long ride", duration_minutes=180)
        _coach, out = self.push(self.eased(day=SATURDAY))
        briefing, proposal = out.split(FLUSH_SENTINEL, 1)
        # The flush only ends the briefing's message.
        self.assertEqual(json.loads(proposal.split("\n", 1)[0]), {})
        self.assertIn("Today: Intervals — 90 min", briefing)
        self.assertNotIn("Rough night.", briefing)
        self.assertIn("Rough night.", proposal)

    def test_the_week_is_held_from_the_gate_to_the_save(self):
        """Monday 08:00: the morning run asks the week planner. A tap at 08:00:02 on the
        07:59 proposal waits until this run has saved its own
        (DESIGN_long_runs_beside_chat.md §3)."""
        held = []
        real_save = saved_proposal.save

        def save(*args, **kwargs):
            held.append(test_db.week_busy())
            return real_save(*args, **kwargs)

        with patch.object(saved_proposal, "save", side_effect=save):
            coach, _out = self.push(self.eased())
        self.assertEqual(held, [True])
        self.assertEqual(len(saved_proposal.waiting()), 1)
        self.assertFalse(test_db.week_busy())

    def test_the_question_carries_the_two_answers_then_the_briefings_buttons(self):
        """One keyboard on such a morning. The two answers stand where "Got it" would."""
        _coach, out = self.push(self.eased())
        [sent] = queue_lines(out)
        self.assertEqual([b["label"] for b in sent["buttons"]],
                         ["✅ Change it", "💪 Keep it as planned"])
        self.assertEqual([b["label"] for b in sent["offer"]],
                         ["😴 Should I rest?", "🕐 Can't today"])

    def test_the_button_that_extends_the_schedule_joins_them(self):
        extend = {"label": "📅 Plan more weeks", "send": "workout generate"}
        with patch("stamind.cli.bot.morning.runway_buttons", return_value=[extend]):
            _coach, out = self.push(self.eased())
        self.assertNotIn(BUTTONS_SENTINEL, out)
        [sent] = queue_lines(out)
        self.assertEqual([b["label"] for b in sent["offer"]],
                         ["😴 Should I rest?", "🕐 Can't today", "📅 Plan more weeks"])

    def test_a_proposal_on_a_day_already_trained_brings_no_button_about_today(self):
        """Thursday's ride is done at noon and the push proposes to ease Saturday's."""
        save_workout(test_db, SATURDAY, "cycling", "Long ride", duration_minutes=180)
        self.trained_at()
        self.at(15)
        _coach, out = self.push(self.eased(day=SATURDAY))
        self.assertNotIn(BUTTONS_SENTINEL, out)
        [sent] = queue_lines(out)
        self.assertNotIn("offer", sent)

    def test_a_morning_with_nothing_to_change_keeps_got_it_under_the_briefing(self):
        _coach, out = self.push(RevisionProposal(
            reason="", workouts=[], range_start=THURSDAY, range_end=THURSDAY,
        ))
        self.assertEqual(queue_lines(out), [])
        [row] = [json.loads(line[len(BUTTONS_SENTINEL):]) for line in out.split("\n")
                 if line.startswith(BUTTONS_SENTINEL)]
        self.assertEqual([b["label"] for b in row["buttons"]],
                         ["👍 Got it", "😴 Should I rest?", "🕐 Can't today"])

    def proposed(self, **kwargs):
        """The push with a message queued behind its proposal: the question it sent."""
        athlete_queue.tell("Charge your watch tonight.")
        _coach, out = self.push(self.eased(**kwargs))
        [sent] = queue_lines(out)
        self.assertEqual(sent["text"], saved_proposal.QUESTION_LINE)
        return sent

    def test_the_queued_questions_wait_for_the_answer(self):
        """One question at a time: the push sends the proposal and stops. The proposal is
        out, so no wake sends from the line before its answer."""
        proposal = self.proposed()
        self.at(8, 30)
        self.assertEqual(queue_lines(self.step()), [])
        out = self.tap(proposal, "a2")
        [message] = queue_lines(out)
        self.assertIn("Charge your watch tonight.", message["text"])
        self.assertLess(out.index(saved_proposal.KEPT_LINE), out.index(QUEUE_SENTINEL))

    def test_with_nothing_queued_the_answer_ends_there(self):
        _coach, out = self.push(self.eased())
        [proposal] = queue_lines(out)
        out = self.tap(proposal, "a2")
        self.assertEqual(queue_lines(out), [])
        self.assertNotIn(queue_cli.QUEUE_DONE_LINE, out)

    def test_a_late_tap_on_the_mornings_proposal_still_lets_the_line_go_on(self):
        proposal = self.proposed()
        save_workout(test_db, SATURDAY, "running", "Long run", duration_minutes=100)
        out = self.tap(proposal, "a1")
        self.assertIn(saved_proposal.OUT_OF_DATE_LINE, out)
        [message] = queue_lines(out)
        self.assertIn("Charge your watch tonight.", message["text"])

    def test_a_tap_the_next_day_is_a_tap_like_any_other(self):
        """Thursday's proposal eases Saturday and gets no answer until Friday 09:00. At
        08:00 on Friday nothing counts as out any more, so the queued message went out on
        its own. It is out at 09:00, and the tap brings nothing more
        (DESIGN_athlete_queue.md §13.5)."""
        save_workout(test_db, SATURDAY, "cycling", "Long ride", duration_minutes=180)
        proposal = self.proposed(day=SATURDAY)
        self.at(8, days=1)
        [message] = queue_lines(self.step())
        self.assertIn("Charge your watch tonight.", message["text"])
        self.at(9, days=1)
        out = self.tap(proposal, "a1")
        self.assertIn(saved_proposal.APPLIED_LINE, out)
        self.assertEqual(queue_lines(out), [])

    def test_a_tap_the_next_day_brings_what_was_not_sent(self):
        """The bot was down on Friday morning, so nothing went out at 08:00. The tap at
        09:00 brings the queued message."""
        save_workout(test_db, SATURDAY, "cycling", "Long ride", duration_minutes=180)
        proposal = self.proposed(day=SATURDAY)
        self.at(9, days=1)
        [message] = queue_lines(self.tap(proposal, "a1"))
        self.assertIn("Charge your watch tonight.", message["text"])

    def test_kilograms_that_moved_alone_are_written_at_once(self):
        proposal = self.eased(title="Intervals", minutes=90, week_planner_changed=False)
        coach, out = self.push(proposal)
        coach.workout_revision_apply.assert_called_once_with(proposal)
        self.assertIn("Rough night.", out)
        self.assertEqual(saved_proposal.waiting(), [])

    def test_a_saved_proposal_counts_as_this_mornings_run_whatever_its_answer(self):
        """The 08:00 push saved its proposal, and with it the run's picture. Declined at
        08:10, nothing is new at 08:30 (DESIGN_quiet_morning.md §5)."""
        self.push(self.eased(seen=picture.take(test_db, THURSDAY)))
        [item] = saved_proposal.waiting()
        self.at(8, 10)
        self.tap(item, "a2")
        self.at(8, 30)
        coach, _out = self.push(self.eased())
        coach.workout_adapt.assert_not_called()

    def test_a_proposal_that_stands_leaves_the_morning_quiet(self):
        """Thursday 21:00: a proposal about Saturday, not answered. Friday 08:00: Thursday's
        ride was done as planned and nothing else is new, so the push asks nothing and the
        proposal keeps waiting with its buttons (DESIGN_quiet_morning.md §5)."""
        save_workout(test_db, SATURDAY, "cycling", "Long ride", duration_minutes=180)
        self.trained_at()
        self.at(21)
        evening = self.save(day=SATURDAY, seen=picture.take(test_db, THURSDAY))
        self.at(8, days=1)
        coach, _out = self.push(self.eased())
        coach.workout_adapt.assert_not_called()
        self.assertEqual([item["id"] for item in saved_proposal.waiting()], [evening["id"]])

    def test_the_push_is_shown_the_open_proposal_and_replaces_it(self):
        """Thursday evening's proposal about Saturday is still open on Friday at 08:00."""
        save_workout(test_db, SATURDAY, "cycling", "Long ride", duration_minutes=180)
        self.at(21)
        evening = self.save(day=SATURDAY)
        self.at(8, days=1)
        coach, _out = self.push(self.eased(day=SATURDAY, minutes=120))
        shown = coach.workout_adapt.call_args.kwargs
        self.assertTrue(shown["open_proposal"].startswith(
            f"Proposed on {THURSDAY}. The days it changes: {SATURDAY}.\n"
        ))
        self.assertEqual(shown["open_dates"], (SATURDAY,))
        self.assertEqual(self.outcome(evening), athlete_queue.STALE)
        [item] = saved_proposal.waiting()
        self.assertTrue(item["payload"]["text"].startswith(saved_proposal.REPLACES_LINE))


class ChatRunTest(_Case):
    """A run started from the chat saves its proposal and never asks (§2, §6.2, §7)."""

    def coach_run(
        self, proposal, argv=("workout", "adapt", "-m", "I'm tired"), on_confirm=None,
        think=None,
    ):
        """One run of the coach. `on_confirm` answers its questions, and `think` stands in
        for the week planner when something must happen while it thinks."""
        coach, prompt = MagicMock(), MagicMock()
        self.coach = coach
        coach.workout_adapt.return_value = proposal
        coach.workout_adapt.side_effect = think
        coach.capture_message_constraint.return_value = (None, None)
        prompt.confirm.side_effect = on_confirm
        with patch.object(runtime, "coach_service", coach, create=True), \
                patch.object(runtime, "prompt", prompt, create=True), \
                patch("stamind.cli.workouts.adapt.ensure_recent_data"):
            code, out, _err = run_cli(list(argv))
        self.assertEqual(code, 0)
        return coach, prompt, out

    def nothing_to_change(self):
        return RevisionProposal(
            reason="All fine.", workouts=[], range_start=THURSDAY, range_end=THURSDAY,
        )

    def test_a_run_with_a_message_is_never_gated(self):
        """The message is new by definition, so the picture of a run a minute ago does not
        keep it from asking (DESIGN_quiet_morning.md §2)."""
        test_db.set_setting(ADAPT_LAST_SEEN, json.dumps(picture.take(test_db, THURSDAY)))
        coach, _prompt, _out = self.coach_run(self.nothing_to_change())
        coach.workout_adapt.assert_called_once()

    def test_a_chat_run_saves_its_proposal_and_asks_nothing(self):
        coach, prompt, out = self.coach_run(self.eased())
        prompt.confirm.assert_not_called()
        coach.workout_revision_apply.assert_not_called()
        [sent] = queue_lines(out)
        self.assertEqual(sent["text"], saved_proposal.QUESTION_LINE)
        text = out[:out.index(QUEUE_SENTINEL)]
        self.assertEqual(text.count("Rough night."), 1)
        self.assertIn("Easy ride", text)
        [item] = saved_proposal.waiting()
        self.assertEqual(item["id"], sent["id"])

    def test_a_terminal_run_still_asks_and_writes(self):
        with patch.dict(os.environ, {"STAMIND_FRONTEND": "", "STAMIND_RENDER": ""}):
            coach, prompt, _out = self.coach_run(self.eased())
        prompt.confirm.assert_called_once()
        coach.workout_revision_apply.assert_called_once()
        self.assertEqual(saved_proposal.waiting(), [])

    def test_yes_writes_without_asking_wherever_it_was_typed(self):
        coach, prompt, _out = self.coach_run(self.eased(), ("workout", "adapt", "-y"))
        prompt.confirm.assert_not_called()
        coach.workout_revision_apply.assert_called_once()
        self.assertEqual(saved_proposal.waiting(), [])

    def test_kilograms_that_moved_alone_are_written_at_once(self):
        proposal = self.eased(title="Intervals", minutes=90, week_planner_changed=False)
        proposal.workouts[0]["change"] = "Belt squat 140 → 145"
        coach, prompt, out = self.coach_run(proposal)
        prompt.confirm.assert_not_called()
        coach.workout_revision_apply.assert_called_once_with(proposal)
        self.assertIn("🏋️ Strength updated:\nToday · Belt squat 140 → 145", out)
        self.assertNotIn("Rough night.", out)
        self.assertEqual(saved_proposal.waiting(), [])

    def test_a_run_with_a_proposal_open_is_shown_it_and_replaces_it(self):
        """07:07 the coach proposes 60 easy minutes. 07:30: "no, shorten it instead"."""
        first = self.save()
        self.at(8, 30)
        coach, _prompt, out = self.coach_run(
            self.eased(title="Short intervals", minutes=45),
            ("workout", "tweak", "no, shorten it instead"),
        )
        shown = coach.workout_adapt.call_args.kwargs
        self.assertEqual(shown["open_proposal"], (
            f"Proposed on {THURSDAY}. The days it changes: {THURSDAY}.\n"
            + first["payload"]["text"]
        ))
        self.assertEqual(shown["open_dates"], (THURSDAY,))
        self.assertEqual(self.outcome(first), athlete_queue.STALE)
        [item] = saved_proposal.waiting()
        self.assertTrue(item["payload"]["text"].startswith(saved_proposal.REPLACES_LINE))
        self.assertIn(saved_proposal.REPLACES_LINE, out)

    def test_a_run_that_proposes_nothing_leaves_it_open(self):
        """"What's tomorrow's swim about?" must not withdraw the offer to ease today."""
        first = self.save()
        self.at(8, 30)
        self.coach_run(self.nothing_to_change())
        self.assertEqual([item["id"] for item in saved_proposal.waiting()], [first["id"]])

    CONSTRAINT = ({"title": "no run on Fridays", "start_date": FRIDAY, "end_date": FRIDAY,
                  "can_train": True},)

    def proposed_with_a_constraint(self, constraint=CONSTRAINT):
        """08:30, with a message out and unanswered since 08:00: the run finds a constraint
        in what the athlete wrote and proposes a change. The question about the constraint
        goes out although the message is out, and the proposal waits behind it. Returns
        the one question the run sent."""
        athlete_queue.tell("Charge your watch tonight.")
        [self.message] = queue_lines(self.step())
        self.at(8, 30)
        _coach, prompt, out = self.coach_run(self.eased(new_constraints=constraint))
        prompt.confirm.assert_not_called()
        [question] = queue_lines(out)
        self.assertIn("this constraint?", question["text"])
        self.assertNotIn("Rough night.", out)
        return question

    def test_in_the_chat_the_constraint_question_comes_before_the_proposal(self):
        """One question at a time: the run sends the question about what the athlete wrote
        and ends. Its answer brings the proposal, and the proposal's answer brings nothing:
        the message left since the morning is out (§6.3)."""
        question = self.proposed_with_a_constraint()
        self.assertEqual(
            question["text"],
            "Shall I remember this constraint? “no run on Fridays” — Fri Oct 09",
        )
        self.assertEqual([b["label"] for b in question["buttons"]], ["Yes", "No"])

        out = self.tap(question, "a1")
        self.assertEqual(
            [c["title"] for c in test_db.get_constraints(FRIDAY, FRIDAY)], ["no run on Fridays"]
        )
        self.assertIn("Noted — I'll work around that", out)
        [proposal] = queue_lines(out)
        self.assertEqual(proposal["text"], saved_proposal.QUESTION_LINE)
        self.assertLess(out.index("Noted"), out.index("Rough night."))
        self.assertLess(out.index("Rough night."), out.index(QUEUE_SENTINEL))

        out = self.tap(proposal, "a2")
        self.assertIn(saved_proposal.KEPT_LINE, out)
        # The coach has just read the message: no offer, no next question, no closing line.
        self.assertNotIn(BUTTONS_SENTINEL, out)
        self.assertEqual(queue_lines(out), [])
        self.assertNotIn(queue_cli.QUEUE_DONE_LINE, out)

    def test_the_question_left_since_the_morning_is_asked_again_the_next_morning(self):
        """The message of 08:00 is still out when the run's questions are answered, so it
        is not brought up again on Thursday. On Friday at 08:00 it is
        (DESIGN_athlete_queue.md §13.5 choice 1)."""
        question = self.proposed_with_a_constraint()
        [proposal] = queue_lines(self.tap(question, "a1"))
        self.assertEqual(queue_lines(self.tap(proposal, "a2")), [])
        self.at(20)
        self.assertEqual(queue_lines(self.step()), [])
        self.at(8, days=1)
        [again] = queue_lines(self.step())
        self.assertEqual(again["id"], self.message["id"])

    def test_at_night_the_runs_question_and_its_proposal_do_not_wait_for_a_wake(self):
        """23:30, past the evening time. The run sends the question about what the athlete
        wrote itself, and the tap brings the proposal: no wake is involved
        (DESIGN_athlete_queue.md §13.5, choice 15)."""
        self.at(23, 30)
        _coach, _prompt, out = self.coach_run(self.eased(new_constraints=self.CONSTRAINT))
        [question] = queue_lines(out)
        self.assertIn("this constraint?", question["text"])
        [proposal] = queue_lines(self.tap(question, "a2"))
        self.assertEqual(proposal["text"], saved_proposal.QUESTION_LINE)

    def test_a_date_the_model_left_out_counts_from_the_day_of_the_message(self):
        question = self.proposed_with_a_constraint(
            ({"title": "no run", "start_date": None, "end_date": SATURDAY},)
        )
        self.at(9, days=1)
        self.tap(question, "a1")
        [constraint] = test_db.get_constraints(THURSDAY, SATURDAY)
        self.assertEqual(constraint["start_date"], THURSDAY)

    def test_the_next_morning_the_constraint_question_goes_out_before_the_message(self):
        """Friday 08:00: the constraint question is a confirmation, so it stands at the front
        of the line, before the message left since Thursday (DESIGN_chat_questions.md §2)."""
        self.proposed_with_a_constraint()
        self.at(8, days=1)
        [question] = queue_lines(self.step())
        self.assertIn("this constraint?", question["text"])

    def test_a_proposal_out_of_date_when_its_question_is_answered_is_never_sent(self):
        """Thursday's proposal eases Thursday. The constraint question is left until Friday
        09:00, so the tap brings no proposal, and the proposal is closed (§6.3)."""
        self.proposed_with_a_constraint()
        self.at(8, days=1)
        [question] = queue_lines(self.step())
        self.assertIn("this constraint?", question["text"])
        self.at(9, days=1)
        out = self.tap(question, "a1")
        self.assertNotIn(saved_proposal.QUESTION_LINE, out)
        self.assertNotIn("Rough night.", out)
        self.assertEqual(saved_proposal.waiting(), [])

    def test_a_proposal_held_behind_its_question_is_not_shown_to_the_next_run(self):
        """08:30 the constraint question goes out and the proposal waits behind it. 08:40 the
        athlete writes again. That run is not told of a proposal the athlete never read,
        and its own proposal does not say it replaces one (§6.3)."""
        self.proposed_with_a_constraint()
        [held] = saved_proposal.waiting()
        self.at(8, 40)
        _coach, _prompt, _out = self.coach_run(self.eased(minutes=45))
        self.assertNotIn("open_proposal", self.coach.workout_adapt.call_args.kwargs)
        self.assertEqual(self.outcome(held), athlete_queue.STALE)
        [item] = saved_proposal.waiting()
        self.assertFalse(item["payload"]["text"].startswith(saved_proposal.REPLACES_LINE))

    def test_after_the_runs_questions_an_item_not_sent_yet_follows(self):
        """A message queued at 08:25 has not gone out when the athlete writes at 08:30. It
        follows the run's proposal (DESIGN_athlete_queue.md §13.5)."""
        self.at(8, 25)
        athlete_queue.tell("Bring your pool card.")
        self.at(8, 30)
        _coach, _prompt, out = self.coach_run(self.eased(new_constraints=self.CONSTRAINT))
        [question] = queue_lines(out)
        self.assertIn("this constraint?", question["text"])
        [proposal] = queue_lines(self.tap(question, "a1"))
        self.assertEqual(proposal["text"], saved_proposal.QUESTION_LINE)
        [message] = queue_lines(self.tap(proposal, "a2"))
        self.assertIn("Bring your pool card.", message["text"])

    def test_the_line_waits_for_a_runs_proposal(self):
        """08:00 a message goes out and is left. 08:25 a second one is queued behind it.
        08:30 the athlete writes, and the proposal comes at once. 08:35 "Got it" on the
        first message: the second does not follow, because the proposal is out. It
        follows the proposal's answer (DESIGN_athlete_queue.md §13.2 rule 6)."""
        athlete_queue.tell("Charge your watch tonight.")
        [first] = queue_lines(self.step())
        self.at(8, 25)
        athlete_queue.tell("Bring your pool card.")
        self.at(8, 30)
        _coach, _prompt, out = self.coach_run(self.eased())
        [proposal] = queue_lines(out)
        self.at(8, 35)
        out = self.tap(first, "a1")
        self.assertEqual(queue_lines(out), [])
        self.assertNotIn(queue_cli.QUEUE_DONE_LINE, out)
        [second] = queue_lines(self.tap(proposal, "a2"))
        self.assertIn("Bring your pool card.", second["text"])

    def test_a_question_the_run_queued_for_the_line_follows_its_proposals_answer(self):
        """As on Saturday 3 October 2026 (DESIGN_athlete_queue.md §13.1). At 12:15 the
        athlete writes "I'm tired". The run finds a finished mesocycle and queues the
        question about it, which a message stands in for here, then proposes a change.
        The question used to wait for the next morning. It follows the tap on the
        proposal."""
        def think(*_args, **_kwargs):
            athlete_queue.tell("How did your last three weeks go?")
            return self.eased()

        self.at(12, 15)
        _coach, _prompt, out = self.coach_run(None, think=think)
        [proposal] = queue_lines(out)
        self.at(12, 16)
        self.assertEqual(queue_lines(self.step()), [])
        self.at(12, 17)
        [question] = queue_lines(self.tap(proposal, "a1"))
        self.assertIn("How did your last three weeks go?", question["text"])

    def test_in_the_chat_a_note_that_names_its_session_is_kept_at_once(self):
        _coach, _prompt, out = self.coach_run(
            self.eased(note_date=THURSDAY, note_session="cycling"),
            ("workout", "adapt", "-m", "not on my normal bike"),
        )
        self.assertIn("I kept your words as a note on today's “Intervals”.", out)
        self.assertEqual(
            [note["text"] for note in self.ride()["athlete_notes"]], ["not on my normal bike"]
        )
        [proposal] = queue_lines(out)
        self.assertEqual(proposal["text"], saved_proposal.QUESTION_LINE)

    def unclear_note(self, day=THURSDAY):
        """`day` has a ride and a gym session, and "had to cut it short" does not say
        which. Returns the gym session and the question the run sends."""
        if day != THURSDAY:
            save_workout(test_db, day, "cycling", "Hill reps", duration_minutes=60)
        gym = save_workout(test_db, day, "strength_training", "Gym", duration_minutes=45)
        _coach, prompt, out = self.coach_run(
            self.eased(
                new_constraints=self.CONSTRAINT, note_date=day, note_session="unclear"
            ),
            ("workout", "adapt", "-m", "had to cut it short"),
        )
        prompt.choose.assert_not_called()
        self.assertNotIn("I kept your words", out)
        [question] = queue_lines(out)
        return gym, question

    def test_in_the_chat_an_unclear_note_is_asked_about_before_the_proposal(self):
        """The question quotes the words, offers each session of the day, and comes before
        the constraint question, which comes before the proposal (DESIGN_session_notes.md
        §3, DESIGN_waiting_proposal.md §6.3)."""
        gym, question = self.unclear_note()
        self.assertEqual(
            question["text"],
            "You wrote: “had to cut it short”\nWhich of today's sessions was that about?",
        )
        labels = [b["label"] for b in question["buttons"]]
        self.assertCountEqual(labels[:-1], ["Intervals", "Gym"])
        self.assertEqual(labels[-1], "Not about a session")

        out = self.tap(question, f"a{labels.index('Gym') + 1}")
        self.assertIn("I kept your words as a note on today's “Gym”.", out)
        self.assertEqual(
            [note["text"] for note in test_db.get_lineage_head(gym)["athlete_notes"]],
            ["had to cut it short"],
        )
        self.assertEqual(self.ride()["athlete_notes"], [])
        [constraint] = queue_lines(out)
        self.assertIn("this constraint?", constraint["text"])
        [proposal] = queue_lines(self.tap(constraint, "a2"))
        self.assertEqual(proposal["text"], saved_proposal.QUESTION_LINE)

    def test_an_unclear_note_about_yesterday_offers_yesterdays_sessions(self):
        gym, question = self.unclear_note(day="2026-10-07")
        self.assertIn("Which of yesterday's sessions was that about?", question["text"])
        labels = [b["label"] for b in question["buttons"]]
        self.assertCountEqual(labels[:-1], ["Hill reps", "Gym"])
        out = self.tap(question, f"a{labels.index('Gym') + 1}")
        self.assertIn("I kept your words as a note on yesterday's “Gym”.", out)
        self.assertEqual(
            [note["text"] for note in test_db.get_lineage_head(gym)["athlete_notes"]],
            ["had to cut it short"],
        )

    def test_not_about_a_session_keeps_the_words_nowhere(self):
        gym, question = self.unclear_note()
        out = self.tap(question, "a3")
        self.assertIn("Okay — I won't keep it with a session.", out)
        self.assertEqual(test_db.get_lineage_head(gym)["athlete_notes"], [])
        self.assertEqual(self.ride()["athlete_notes"], [])

    def test_with_nothing_to_change_the_constraint_question_goes_out_at_once(self):
        proposal = RevisionProposal(**{
            **self.nothing_to_change().__dict__, "new_constraints": self.CONSTRAINT,
        })
        _coach, prompt, out = self.coach_run(proposal)
        prompt.confirm.assert_not_called()
        [question] = queue_lines(out)
        self.assertIn("no run on Fridays", question["text"])
        self.assertLess(out.index("All fine."), out.index(QUEUE_SENTINEL))

    def test_a_terminal_run_keeps_the_constraint_question_before_the_preview(self):
        with patch.dict(os.environ, {"STAMIND_FRONTEND": "", "STAMIND_RENDER": ""}):
            _coach, prompt, _out = self.coach_run(
                self.eased(new_constraints=self.CONSTRAINT), on_confirm=lambda *a, **k: False
            )
        constraint_question, apply_question = prompt.confirm.call_args_list
        self.assertIn("no run on Fridays", constraint_question.args[0])
        self.assertNotIn("no run on Fridays", apply_question.args[0])

    def test_the_week_is_held_from_the_reading_to_the_save(self):
        """07:30 "also move Saturday's ride". A tap at 07:30:30 on the 07:07 proposal waits
        until this run has saved its answer (DESIGN_long_runs_beside_chat.md §3)."""
        held = []

        def think(*_args, **_kwargs):
            held.append(test_db.week_busy())
            return self.eased()

        real_save = saved_proposal.save

        def save(*args, **kwargs):
            held.append(test_db.week_busy())
            return real_save(*args, **kwargs)

        with patch.object(saved_proposal, "save", side_effect=save):
            self.coach_run(None, think=think)
        self.assertEqual(held, [True, True])
        self.assertEqual(len(saved_proposal.waiting()), 1)
        self.assertFalse(test_db.week_busy())

    def test_a_terminal_lets_go_of_the_week_while_it_asks(self):
        """A terminal run asks "Apply?". The bot may write while it waits for the answer, and
        a session written meanwhile makes the answer write nothing."""
        held = []

        def answer(*_args, **_kwargs):
            held.append(test_db.week_busy())
            save_workout(test_db, SATURDAY, "running", "Long run", duration_minutes=100)
            return True

        with patch.dict(os.environ, {"STAMIND_FRONTEND": "", "STAMIND_RENDER": ""}):
            coach, _prompt, out = self.coach_run(self.eased(), on_confirm=answer)
        self.assertEqual(held, [False])
        self.assertIn(WEEK_CHANGED_LINE, out)
        coach.workout_revision_apply.assert_not_called()

    def test_a_proposal_out_of_date_is_closed_and_not_shown(self):
        first = self.save()
        save_workout(test_db, SATURDAY, "running", "Long run", duration_minutes=100)
        self.at(8, 30)
        coach, _prompt, _out = self.coach_run(self.eased())
        self.assertNotIn("open_proposal", coach.workout_adapt.call_args.kwargs)
        self.assertEqual(self.outcome(first), athlete_queue.STALE)
        [item] = saved_proposal.waiting()
        self.assertFalse(item["payload"]["text"].startswith(saved_proposal.REPLACES_LINE))


if __name__ == "__main__":
    unittest.main()
