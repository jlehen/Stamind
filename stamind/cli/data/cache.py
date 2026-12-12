"""`data pull` and `data backfill-tss`: the local Garmin cache, for naming exactly which days
to fetch or recompute; every other command freshens it through `ensure_recent_data`.
"""
import argparse
from stamind import runtime
from stamind.gcal.reconcile import mark_adherence_range
from stamind.text import green, red
from stamind.output import notice, warn
from stamind.cli.windows import resolve_window


def run_data_pull(args: argparse.Namespace) -> None:
    """Pull metrics and activities from Garmin Connect over exactly the range asked for, and
    advance the watermark; the automatic pull is `runtime.garmin.ensure_data`."""
    start_date, end_date = resolve_window(args)

    pulled = False
    try:
        # The sync's own step-by-step narration is side information; its summary is
        # this command's answer, so it prints here (DESIGN_output_verbosity.md §3.1).
        print(green(runtime.garmin.pull(
            start_date, end_date,
            metrics=not args.activities_only,
            activities=not args.metrics_only,
            throttle=args.sleep,
        )))
        pulled = True
    except runtime.garmin.GarminAuthRequired as e:
        notice(f"Garmin authentication required: {e}", red)
        notice("Run this command in an interactive terminal to complete MFA.")
    except Exception as e:
        notice(f"Error pulling from Garmin: {e}", red)

    # Ride-along: with fresh activity data in hand, stamp the adherence verdict
    # onto past Calendar events over the pulled range (best-effort — a Calendar
    # failure never breaks the pull; no-op when no calendar is configured).
    if pulled and not getattr(args, 'no_mark', False):
        try:
            marked = mark_adherence_range(start_date, end_date)
            if marked:
                print(green(f"Marked {marked} past Calendar event(s) with adherence."))
        except Exception as e:
            warn(f"adherence Calendar marking skipped: {e}")


def run_data_backfill_tss(args: argparse.Namespace) -> None:
    """Recomputes stored TSS for all cached activities under the current
    zone-based hierarchy, then refreshes the derived PMC."""
    start_date, end_date = resolve_window(args)
    changed = runtime.garmin.backfill_tss(
        start_date=start_date,
        end_date=end_date,
        verbose=getattr(args, "verbose", False),
    )
    print(green(f"Backfill complete. {changed} activities updated."))
