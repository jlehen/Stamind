"""The step after every command (DESIGN_miniapp_storage.md §6), and the guard, the fill and
the removal that `sm data publish` and `sm data unpublish` run (§9).
"""
import hashlib
import time
from typing import Any, Dict, List, NamedTuple, Optional, Tuple
from urllib.parse import urlsplit

from stamind import calendar_days, clock, journal, plan_inputs, runtime
from stamind.clock import month_end, month_start, week_start
from stamind.config import config
from stamind.cli.render import (
    calendar_files, calendar_page, plan_page, progress_page, proposal_lines, strength_page,
)
from stamind.output import aside
from stamind.page_files import bucket as _bucket
from stamind.page_files import recipe
from stamind.text import green

# The labels of the files that belong to no month (§4).
INDEX = "calendar/index"
PLAN = "plan"
# The newest proposal saved, whatever its answer (DESIGN_short_messages.md §6.2). The label is
# the name of the queue kind it is read from too, `cli/workouts/proposal.py:KIND`.
PROPOSAL = "proposal"
# The Progress page's file (DESIGN_progress_page.md §4).
PROGRESS = "progress"
# The lifts, which the Strength tab and the gym page read (DESIGN_strength_progress.md §8).
STRENGTH = "strength"
# The files that belong to no month.
NOT_MONTHS = (INDEX, PLAN, PROPOSAL, PROGRESS, STRENGTH)
# The label of the test file `sm data publish` writes. It is never a page's (§9.2).
CHECK = "check"

# What all the uploads of one command share. A first guess, to be measured (§6, §15).
UPLOAD_SECONDS = 3.0

# Hard ceiling on how far ahead of today published calendar month files reach (§4).
MAX_MONTHS_AHEAD = 12

# The site that serves the pages, which `sm data publish` downloads as (§9.2, check 4).
PAGES_ORIGIN = "{0.scheme}://{0.netloc}".format(urlsplit(calendar_page.PAGE_URL))


class Target(NamedTuple):
    """This bot's folder in the operator's bucket, and the page key that opens its files."""
    bucket: str
    folder: str
    key: bytes

    def name(self, label: str) -> str:
        return recipe.file_name(self.key, label)

    def address(self, name: str) -> str:
        """A file's full address, the record's key (§6)."""
        return f"{self.bucket}/{self.folder}/{name}"

    def remote(self) -> "_bucket.Bucket":
        return _bucket.Bucket(self.bucket, self.folder)


def target() -> Optional[Target]:
    """None when the config names no bucket, or when this process knows no bot token."""
    bucket, token = config.storage_bucket, config.telegram_bot_token
    if not bucket or not token:
        return None
    return Target(bucket, recipe.folder(token), recipe.page_key(token))


def published(dbh, where: Target) -> bool:
    """Whether `sm data publish` published this database here: the index file went up once
    (§6, step 1). A failed first try leaves a row with no fingerprint."""
    row = dbh.get_page_file(where.address(where.name(INDEX)))
    return row is not None and row["fingerprint"] is not None


def button_params(dbh) -> str:
    """What storage adds to each page's address, or "" when this database was never
    published here (§8)."""
    where = target()
    if where is None or not published(dbh, where):
        return ""
    return f"&k={recipe.key_param(where.key)}&b={where.bucket}&f={where.folder}"


def _add_months(month: str, delta: int) -> str:
    """`YYYY-MM` shifted by `delta` calendar months."""
    year, num = int(month[:4]), int(month[5:7]) - 1 + delta
    year, num = year + num // 12, num % 12
    return f"{year:04d}-{num + 1:02d}"


def first_month(dbh, today: str) -> str:
    """The earliest `YYYY-MM` month the calendar's files cover (§4)."""
    window_start = calendar_page.window(today)[0]
    return min(dbh.first_training_day() or window_start, window_start)[:7]


def last_month(dbh, today: str) -> str:
    """The latest `YYYY-MM` month the calendar's files cover (§4): at least the window's
    end, extended to the furthest scheduled session, active goal, active mesocycle,
    constraint or signal, capped at `MAX_MONTHS_AHEAD` past today."""
    window_end = calendar_page.window(today)[1][:7]
    furthest = dbh.last_calendar_day()
    if not furthest:
        return window_end
    cap = _add_months(today[:7], MAX_MONTHS_AHEAD)
    return max(window_end, min(furthest[:7], cap))


def _has_missing_past_months(dbh, where: Target, record: Dict[str, Any], today: str) -> bool:
    """Whether any month from `first_month` up to the window's start has no uploaded file."""
    month = first_month(dbh, today)
    stop = calendar_page.window(today)[0][:7]
    while month < stop:
        stored = record.get(where.address(where.name(calendar_page.month_label(month)))) or {}
        if not stored.get("fingerprint"):
            return True
        month = _add_months(month, 1)
    return False


def build(dbh, today: str, every_month: bool = False) -> Dict[str, Dict[str, Any]]:
    """Each file's content by label: every month from the window's start (or `first_month`
    when `every_month`) through `last_month`, then the index file, the plan file, the
    proposal's, the progress file and the lifts file (§4, §6 step 2)."""
    window = calendar_page.window(today)
    first = first_month(dbh, today)
    last = last_month(dbh, today)
    last_day = month_end(f"{last}-01")
    # Starts on a Monday, so the first built month's first week is whole in its file
    # (DESIGN_calendar_week_sheet.md §6).
    months_from = f"{first}-01" if every_month else month_start(window[0])
    months_cal = calendar_days.gather(dbh, week_start(months_from), last_day, today)
    files = calendar_files.month_files(months_cal)
    at = clock.now()
    files[INDEX] = calendar_files.index_file(months_cal, at, window, first, last)
    files[PLAN] = plan_page.plan_file(
        months_cal, at, plan_inputs.athlete_science_documents(), calendar_last=last,
    )
    proposal = proposal_file(dbh, at)
    if proposal is not None:
        files[PROPOSAL] = proposal
    files[PROGRESS] = progress_page.progress_file(dbh, today, at)
    files[STRENGTH] = strength_page.strength_file(today, at)
    return files


def proposal_file(dbh, at) -> Optional[Dict[str, Any]]:
    """The newest proposal's page, with its number, or None when it was saved without one
    (DESIGN_short_messages.md §6.2)."""
    item = dbh.newest_queue_item(PROPOSAL)
    if item is None or "page" not in item["payload"]:
        return None
    return {"v": calendar_page.VERSION, "at": at.strftime("%Y-%m-%dT%H:%M"), "id": item["id"],
            **item["payload"]["page"]}


def pages_published(dbh) -> bool:
    """Whether pages are published, so the chat can be short (DESIGN_short_messages.md §5, D9)."""
    return bool(button_params(dbh))


def has_page(dbh, item: Dict[str, Any]) -> bool:
    """Whether `item` is read short in the chat: it was saved with its page, and pages are
    published (DESIGN_short_messages.md §5)."""
    return "page" in item["payload"] and pages_published(dbh)


def page_button(dbh, item: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """The "Tell me more" button under a saved proposal, or None when it has no page. The
    step after a command runs first, the proposal's file first in it, so the file is up
    before the button (DESIGN_short_messages.md §5)."""
    if not has_page(dbh, item):
        return None
    after_command()
    return {"label": proposal_lines.PAGE_LABEL,
            "url": f"{proposal_lines.PAGE_URL}#p={item['id']}{button_params(dbh)}"}


def day_button(dbh, workouts: List[Dict[str, Any]], day: str) -> Optional[Dict[str, str]]:
    """The "Tell me more" button under a day drawn short, or None where the pages are not
    published or no session of the day has a short line, so nothing was left out. The step
    after a command runs first, so the day's month file is up before the button
    (DESIGN_short_messages.md §5, §6.1)."""
    if not pages_published(dbh) or not any((w.get("summary") or "").strip() for w in workouts):
        return None
    after_command()
    return {"label": proposal_lines.PAGE_LABEL,
            "url": f"{proposal_lines.PAGE_URL}#d={day}{button_params(dbh)}"}


def rebuilt(dbh, label: str, today: str, has_fingerprint: bool = True) -> bool:
    """Whether the step after a command builds this file: one that belongs to no month, a
    month from the window's start through `last_month`, or a never-uploaded past month from
    `first_month` onward (§6 step 2)."""
    if label in NOT_MONTHS:
        return True
    start = calendar_page.window(today)[0]
    first = first_month(dbh, today) if not has_fingerprint else start[:7]
    last = last_month(dbh, today)
    return calendar_page.month_label(first) <= label <= calendar_page.month_label(last)


def fingerprint(content: Dict[str, Any]) -> str:
    """What the record compares: the content before encryption, without the stamp (§6)."""
    unstamped = {key: value for key, value in content.items() if key != "at"}
    return hashlib.sha256(recipe.dumps(unstamped)).hexdigest()


def _upload(dbh, where: Target, remote, label: str, content: Dict[str, Any],
            seconds: float) -> bool:
    """Uploads one file and writes its record. A failure goes to the journal and the
    record, never to the screen (§6 step 5, §10)."""
    name = where.name(label)
    try:
        remote.upload(name, recipe.seal(where.key, content), seconds)
    except Exception as exc:
        error = _bucket.describe(exc)
        journal.note(f"{label} was not uploaded: {error}", lvl="warn", label=label,
                     error=error)
        dbh.record_page_error(where.address(name), label, error)
        return False
    dbh.record_page_upload(where.address(name), label, fingerprint(content))
    return True


def _month_ord(label: str) -> int:
    """Monotonic month number for a `calendar/YYYY-MM` label."""
    month = label.split("/", 1)[1]
    return int(month[:4]) * 12 + int(month[5:7])


def _in_upload_order(labels, this_month: str) -> List[str]:
    """The proposal first, then the month holding today, then other months nearest today
    first (future before past on ties), then the index file, the plan, the progress file,
    and the lifts file last (DESIGN_short_messages.md §5, DESIGN_progress_page.md §10,
    DESIGN_strength_progress.md §8)."""
    centre = _month_ord(this_month)

    def rank(label: str) -> Tuple[int, int, int, str]:
        if label == PROPOSAL:
            return -1, 0, 0, label
        if label == this_month:
            return 0, 0, 0, label
        if label == INDEX:
            return 2, 0, 0, label
        if label == PLAN:
            return 3, 0, 0, label
        if label == PROGRESS:
            return 4, 0, 0, label
        if label == STRENGTH:
            return 5, 0, 0, label
        diff = _month_ord(label) - centre
        return 1, abs(diff), 0 if diff > 0 else 1, label
    return sorted(labels, key=rank)


def after_command() -> None:
    """The step after every command, whatever its outcome (§6). Never raises: a command
    never fails because of an upload. A terminal reads one line when files went up."""
    try:
        where = target()
        if where is None or not published(runtime.db, where):
            return
        uploaded = _upload_changes(runtime.db, where)
        if uploaded:
            aside(f"Pages' files updated: {uploaded} file(s) uploaded to the bucket.", green)
    except Exception as exc:
        journal.note("the pages' files were not refreshed", lvl="warn",
                     error=_bucket.describe(exc))


def _upload_changes(dbh, where: Target) -> int:
    """Steps 2 to 5 of §6, within `UPLOAD_SECONDS`. Returns how many files went up."""
    today = clock.today_str()
    record = dbh.get_page_files()
    every_month = _has_missing_past_months(dbh, where, record, today)
    files = build(dbh, today, every_month=every_month)
    missing_months = {
        label for label in files
        if label not in NOT_MONTHS
        and not (record.get(where.address(where.name(label))) or {}).get("fingerprint")
    }
    this_month = calendar_page.month_label(today[:7])
    deadline = time.monotonic() + UPLOAD_SECONDS
    remote = where.remote()
    count = 0
    calendar_uploaded = False
    for label in _in_upload_order(files, this_month):
        if label == INDEX and missing_months:
            continue
        if label == PLAN and any(m > this_month for m in missing_months):
            continue
        stored = record.get(where.address(where.name(label))) or {}
        # A file whose last upload failed goes again, even with the same content (§6 step 3).
        due = stored.get("error") or stored.get("fingerprint") != fingerprint(files[label])
        if label == INDEX and calendar_uploaded:
            due = True
        if not due:
            continue
        left = deadline - time.monotonic()
        if left <= 0:
            break
        if not _upload(dbh, where, remote, label, files[label], left):
            continue
        count += 1
        if label not in NOT_MONTHS:
            calendar_uploaded = True
            missing_months.discard(label)
    return count


def strangers(dbh, where: Target, remote) -> List[str]:
    """The files in this bot's folder that the record does not know, the test file of
    `sm data publish` aside (§9.1)."""
    known = dbh.get_page_files()
    check = where.name(CHECK)
    return [name for name in remote.names()
            if name != check and where.address(name) not in known]


def fill(dbh, where: Target, remote) -> Tuple[List[str], int, int]:
    """Uploads every file with no time limit, then deletes every other file in the folder
    and forgets its row (§9.2). Returns the labels that failed, how many files were
    uploaded, and how many were deleted, the test file of `sm data publish` aside; nothing
    is deleted when an upload failed."""
    files = build(dbh, clock.today_str(), every_month=True)
    written, failed = set(), []
    # The plan and index files go last and are skipped if an earlier upload failed: commands
    # upload once the index row exists (§6, step 1), and neither file may advertise a missing
    # month.
    for label in sorted(files, key=lambda label: (label == INDEX, label == PLAN, label)):
        if label in (INDEX, PLAN) and failed:
            continue
        if not _upload(dbh, where, remote, label, files[label], _bucket.SECONDS):
            failed.append(label)
            continue
        written.add(where.name(label))
    if failed:
        return failed, len(written), 0
    check = where.name(CHECK)
    deleted = 0
    for name in remote.names():
        if name in written:
            continue
        remote.delete(name)
        dbh.forget_page_file(where.address(name))
        if name != check:
            deleted += 1
    # Also forget local error rows for files that never reached the bucket (e.g. a failed
    # upload for a future month whose goal was later removed).
    prefix = where.address("")
    for address in dbh.get_page_files():
        if address.startswith(prefix) and address[len(prefix):] not in written:
            dbh.forget_page_file(address)
    return [], len(written), deleted


def remove(dbh, where: Target, remote) -> int:
    """The three steps of §9.3: the index file, every other file in the folder, then the
    rows left. Returns how many files are left; their rows stay, so running it again
    removes them."""
    index = where.name(INDEX)
    remote.delete(index)
    dbh.forget_page_file(where.address(index))
    left = 0
    for name in remote.names():
        try:
            remote.delete(name)
        except Exception:
            left += 1
            continue
        dbh.forget_page_file(where.address(name))
    if not left:
        dbh.forget_page_files()
    return left


def failures(dbh, where: Target) -> List[Dict[str, Any]]:
    """The rows of this folder whose last upload failed (§10)."""
    prefix = where.address("")
    return [row for address, row in dbh.get_page_files().items()
            if address.startswith(prefix) and row["error"]]
