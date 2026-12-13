// The calendar page's pure logic (DESIGN_calendar_miniapp.md §3, §5): reading the snapshot out
// of the address, the month grid, the tint and the day sheet, and folding in the files from
// the bucket (DESIGN_miniapp_storage.md §7.1). No DOM here, so `node --test` runs it.

export const VERSION = 1;

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
                "Dec"];
const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
                     "September", "October", "November", "December"];

// Shown under every month that holds a day past the end of the schedule (§5).
export const END_NOTE = "That's the end of the current schedule.";

// The strip colours, numbered along the one list of mesocycles (§4). Past six they repeat.
export const STRIPS = 6;

// ---------------------------------------------------------------------------------------
// The snapshot (§5): zlib, then base64url, after `c=` in the part of the address after '#'.
// ---------------------------------------------------------------------------------------

export function hashValue(hash, name) {
  // What follows `name=` after the '#', or null. Telegram adds its own launch parameters
  // there, so it is found among them.
  const match = new RegExp(`(?:^|[#&])${name}=([^&]+)`).exec(hash || "");
  return match ? match[1] : null;
}

export function packedFromHash(hash) {
  return hashValue(hash, "c");
}

export function base64urlBytes(encoded) {
  const padded = encoded.replace(/-/g, "+").replace(/_/g, "/");
  const binary = atob(padded + "=".repeat((4 - (padded.length % 4)) % 4));
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

export async function inflate(bytes) {
  // "deflate" is the zlib format Python's `zlib.compress` writes.
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"));
  return new TextDecoder().decode(await new Response(stream).arrayBuffer());
}

export async function snapshotFromHash(hash) {
  const packed = packedFromHash(hash);
  if (!packed) {
    return null;
  }
  const snapshot = JSON.parse(await inflate(base64urlBytes(packed)));
  if (snapshot.v !== VERSION) {
    throw new Error(`The calendar says version ${snapshot.v}, and this page reads ${VERSION}.`);
  }
  return snapshot;
}

// ---------------------------------------------------------------------------------------
// Dates. Every date is a YYYY-MM-DD string, read at noon so no time zone moves it a day.
// ---------------------------------------------------------------------------------------

export function parseDay(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day, 12);
}

export function isoDay(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function shortDay(iso) {
  // "11 Sep", the words the "did not fit" message and the legend use.
  const date = parseDay(iso);
  return `${date.getDate()} ${MONTHS[date.getMonth()]}`;
}

export function monthTitle(month) {
  return `${MONTH_NAMES[month.month]} ${month.year}`;
}

export function stamp(at) {
  // "as of Fri 07:02": when the bot built the button (§1).
  const [day, time] = at.split("T");
  return `as of ${DAYS[parseDay(day).getDay()]} ${time}`;
}

export function staleNote(snapshot, phoneDay) {
  // A copy from an earlier day than the phone's marks the wrong day as today (§5).
  if (phoneDay <= snapshot.today) {
    return null;
  }
  return `This calendar is from ${DAYS[parseDay(snapshot.today).getDay()]} `
    + `${shortDay(snapshot.today)}.`;
}

export function later(one, other) {
  // The stamp a page shows: the later of the button's time and the file's (storage §7.1).
  return one > other ? one : other;
}

export function monthsBetween(from, to) {
  // The months the page can swipe through: those of the window, no further (§1).
  const months = [];
  const first = parseDay(from);
  const last = parseDay(to);
  let year = first.getFullYear();
  let month = first.getMonth();
  while (year < last.getFullYear() || (year === last.getFullYear() && month <= last.getMonth())) {
    months.push({ year, month });
    month += 1;
    if (month === 12) {
      month = 0;
      year += 1;
    }
  }
  return months;
}

export function reachableMonths(data) {
  // The window's months, or every month that has a file once the index file arrived
  // (storage §7.1).
  if (data.first && data.last) {
    return monthsBetween(`${data.first}-01`, `${data.last}-01`);
  }
  return monthsBetween(data.from, data.to);
}

export function monthOf(months, iso) {
  // Which of `months` holds `iso`; the first when none does.
  const date = parseDay(iso);
  const found = months.findIndex((m) => m.year === date.getFullYear()
    && m.month === date.getMonth());
  return Math.max(0, found);
}

export function findMonth(months, key) {
  // Index of `YYYY-MM` in `months`, or -1 when outside them.
  return months.findIndex((m) => monthKey(m) === key);
}

export function rangePlacement(months, targetMonth) {
  // Where `targetMonth` (`YYYY-MM`) sits among `months`: inside them, or clamped to the first
  // or last month with the range line when outside (DESIGN_page_navigation.md §4, choice 19).
  if (!targetMonth || !months.length) {
    return { index: -1, outOfRange: false, note: "" };
  }
  const found = findMonth(months, targetMonth);
  if (found >= 0) {
    return { index: found, outOfRange: false, note: "" };
  }
  const firstKey = monthKey(months[0]);
  const lastKey = monthKey(months[months.length - 1]);
  const note = `The calendar holds ${monthTitle(months[0])} to `
    + `${monthTitle(months[months.length - 1])}.`;
  if (targetMonth < firstKey) {
    return { index: 0, outOfRange: true, note };
  }
  if (targetMonth > lastKey) {
    return { index: months.length - 1, outOfRange: true, note };
  }
  return { index: -1, outOfRange: false, note: "" };
}

function isMonthKey(raw) {
  if (typeof raw !== "string" || !/^\d{4}-\d{2}$/.test(raw)) {
    return false;
  }
  const month = Number(raw.slice(5, 7));
  return month >= 1 && month <= 12;
}

export function parsePlace(hash) {
  // Calendar place keys from the hash (DESIGN_page_navigation.md §5).
  const mo = hashValue(hash, "mo");
  const d = hashValue(hash, "d");
  const w = hashValue(hash, "w");
  return {
    mo: isMonthKey(mo) ? mo : null,
    tab: hashValue(hash, "t") === "list" ? "list" : "grid",
    sub: hashValue(hash, "sub") === "planned" ? "planned" : "done",
    day: isIsoDay(d) ? d : null,
    week: isIsoDay(w) ? w : null,
  };
}

export function monthWeeks(month) {
  // The month as weeks of seven dates, Monday first; a day of another month is null (§1).
  const first = new Date(month.year, month.month, 1, 12);
  const lead = (first.getDay() + 6) % 7;
  const count = new Date(month.year, month.month + 1, 0, 12).getDate();
  const cells = Array(lead).fill(null);
  for (let day = 1; day <= count; day += 1) {
    cells.push(isoDay(new Date(month.year, month.month, day, 12)));
  }
  while (cells.length % 7) {
    cells.push(null);
  }
  const weeks = [];
  for (let i = 0; i < cells.length; i += 7) {
    weeks.push(cells.slice(i, i + 7));
  }
  return weeks;
}

// ---------------------------------------------------------------------------------------
// One day's cell (§3.1, §3.2).
// ---------------------------------------------------------------------------------------

// The palest a session off its plan gets, so a gap just past the tolerance still shows.
const PALEST = 0.3;

export function gapStrength(session) {
  // 0.3 to 1 as the gap grows: full at half the plan or double it. A rest day trained
  // through carries no ratio and is full.
  if (session.r === undefined) {
    return 1;
  }
  return Math.min(1, Math.max(PALEST, Math.abs(Math.log2(session.r))));
}

export function fill(day) {
  // The cell's colour, against what `workout generate` wrote: its sessions' grades, then a
  // full blue one per written session dropped (DESIGN_calendar_as_written.md §2).
  return tint([...((day && day.x) || []), ...((day && day.d) || [])]);
}

export function corner(day) {
  // The corner of a day the coach changed, against what the coach asked; null on another
  // day, and before the day has a grade (DESIGN_calendar_as_written.md §2).
  return tint(day && day.k);
}

export function tint(grades) {
  // A missed session wins; then the session furthest from its plan; then green; none
  // while everything is ahead (§3.2). A session the fill does not grade has no `g`.
  const sessions = grades || [];
  if (sessions.some((session) => session.g === "miss")) {
    return { kind: "miss", strength: 1 };
  }
  let furthest = null;
  for (const session of sessions) {
    if (session.g !== "less" && session.g !== "more") {
      continue;
    }
    const strength = gapStrength(session);
    if (!furthest || strength > furthest.strength) {
      furthest = { kind: session.g, strength };
    }
  }
  if (furthest) {
    return furthest;
  }
  if (sessions.some((session) => session.g === "ok")) {
    return { kind: "ok", strength: 1 };
  }
  return null;
}

export function cellContent(day) {
  // The icons, and the label only when the day holds one session (§3.1).
  const sessions = (day && day.x) || [];
  return {
    icons: sessions.map((session) => session.i),
    label: sessions.length === 1 ? sessions[0].l || "" : "",
    faded: (day && day.u) || [],
    constraint: Boolean(day && day.c),
    signals: (day && day.s) || [],
  };
}

const METRICS = [
  { label: "RHR", unit: "bpm", arrow: "↑", bad: "↑ elevated" },
  { label: "HRV", unit: "ms", arrow: "↓", bad: "↓ suppressed" },
];

function parseMetric(raw, meta) {
  if (!Array.isArray(raw) || typeof raw[0] !== "number") {
    return null;
  }
  const value = raw[0];
  const status = raw[1] === "ok" || raw[1] === "bad" ? raw[1] : "unknown";
  const cell = status === "bad" ? `${value}${meta.arrow}` : String(value);
  let detail = `${value} ${meta.unit}`;
  if (status === "bad") {
    detail += ` ${meta.bad}`;
  } else if (status === "ok") {
    detail += " · normal";
  }
  const base = typeof raw[2] === "number" ? `base ${raw[2].toFixed(1)}` : "";
  return { label: meta.label, value, status, cell, detail, base };
}

function parseMetrics(raw) {
  if (!raw || typeof raw !== "object") {
    return null;
  }
  const rhr = parseMetric(raw.r, METRICS[0]);
  const hrv = parseMetric(raw.h, METRICS[1]);
  return (rhr || hrv) ? { rhr, hrv } : null;
}

export function dayMetrics(day) {
  // Compact recovery readings from `day.m`: { rhr, hrv } or null when neither is present.
  return parseMetrics(day && day.m);
}

export function recoveryLines(metrics) {
  // Plain-text recovery lines for `details_logic.js` ("RHR: 52 bpm ↑ elevated (base 46.2)").
  return [metrics && metrics.rhr, metrics && metrics.hrv].filter(Boolean)
    .map((item) => `${item.label}: ${item.detail}${item.base ? ` (${item.base})` : ""}`);
}

export function weekMonday(week) {
  // The Monday of a row of `monthWeeks`, whose first days may belong to another month.
  const index = week.findIndex((iso) => iso);
  const date = parseDay(week[index]);
  date.setDate(date.getDate() - index);
  return isoDay(date);
}

export function weekNumbers(snapshot, week) {
  // The eighth column: each graded sport of an ended week, "🚴 82%", a short one in amber
  // (DESIGN_calendar_as_written.md §2). Nothing for the week under way.
  const sports = (snapshot.weeks || {})[weekMonday(week)] || [];
  return sports.map(([icon, words, short]) => ({ icon, words, short: Boolean(short) }));
}

export function legendFor(snapshot, month) {
  // The mesocycles that touch the month shown, each with its place in the full list
  // (`mo` offsets a window-sliced button snapshot, DESIGN_keep_past_plans.md §4.1).
  const first = isoDay(new Date(month.year, month.month, 1, 12));
  const last = isoDay(new Date(month.year, month.month + 1, 0, 12));
  const offset = snapshot.mo || 0;
  return (snapshot.meso || []).map((meso, index) => ({ meso, index: offset + index }))
    .filter(({ meso }) => meso.s <= last && first <= meso.e);
}

export function mesoOn(snapshot, iso) {
  // The mesocycle holding `iso`, its colour slot in the full list (`mo` offsets a
  // window-sliced button snapshot, DESIGN_keep_past_plans.md §4.1), and whether `iso` sits
  // inside its deload week; null outside every mesocycle.
  const list = snapshot.meso || [];
  const index = list.findIndex((meso) => meso.s <= iso && iso <= meso.e);
  if (index < 0) {
    return null;
  }
  const meso = list[index];
  return {
    meso,
    index: (snapshot.mo || 0) + index,
    deload: Boolean(meso.d && meso.d <= iso),
  };
}

export function mesoIndex(snapshot, iso) {
  // The strip's colour is the mesocycle's place in the full list; -1 outside them all
  // (DESIGN_keep_past_plans.md §4.1).
  const found = mesoOn(snapshot, iso);
  return found ? found.index : -1;
}

export function deloadOn(snapshot, iso) {
  // The mesocycle whose deload holds the day, from its `d` to its last day, or null
  // (DESIGN_deload_weeks.md §5.1, §11.2).
  const found = mesoOn(snapshot, iso);
  return found && found.deload ? found.meso : null;
}

export function deloadDates(meso) {
  // "2 Nov – 8 Nov", in the legend, the day sheet and the plan page's row.
  return `${shortDay(meso.d)} – ${shortDay(meso.e)}`;
}

export function deloadTouches(meso, month) {
  // Whether the mesocycle's deload has a day in the month shown: it gets its own legend row.
  const first = isoDay(new Date(month.year, month.month, 1, 12));
  const last = isoDay(new Date(month.year, month.month + 1, 0, 12));
  return Boolean(meso.d) && meso.d <= last && first <= meso.e;
}

export function goalsOn(snapshot, iso) {
  return (snapshot.goals || []).filter((goal) => goal.d === iso);
}

export function pastTheEnd(snapshot, iso) {
  return Boolean(snapshot.end) && iso > snapshot.end;
}

export function endNoteShown(snapshot, month) {
  // The note sits under every month that holds a day past the end of the schedule (§5).
  if (!snapshot.end) {
    return false;
  }
  const last = isoDay(new Date(month.year, month.month + 1, 0, 12));
  return last > snapshot.end;
}

// ---------------------------------------------------------------------------------------
// The day sheet (§1, §5).
// ---------------------------------------------------------------------------------------

export function inWindow(snapshot, iso) {
  return !snapshot.fromIndex && snapshot.from <= iso && iso <= snapshot.to;
}

export function isOutside(snapshot, iso) {
  // A day the page holds no data for: outside the button's window, in a month whose file
  // has not arrived.
  return !inWindow(snapshot, iso) && !monthLoaded(snapshot, iso);
}

// The heading of the part a goal's day opens with (§3.5).
export const GOAL = "Goal";
// The heading of the part a deload day opens with (DESIGN_deload_weeks.md §11.1).
export const DELOAD = "Deload";

export function sheetFor(snapshot, iso) {
  // The day's sheet, opening with the goals set on that day (§3.5), then the deload,
  // carrying structured signals from `day.sig` (DESIGN_calendar_signals.md §4.2).
  const found = daySheet(snapshot, iso);
  const opening = [];
  const goals = goalsOn(snapshot, iso).map((goal) => goal.t);
  if (goals.length) {
    opening.push([GOAL, goals]);
  }
  const deload = deloadOn(snapshot, iso);
  if (deload) {
    opening.push([DELOAD, [deloadDates(deload)]]);
  }
  const parts = [...opening, ...((found && found.parts) || [])];
  const day = snapshot.days && snapshot.days[iso];
  const signals = (day && Array.isArray(day.sig) && day.sig.length) ? day.sig : [];
  const metrics = dayMetrics(day);
  const missing = found && found.missing ? found.missing : undefined;
  if (!parts.length && !signals.length && !metrics && !missing) {
    return null;
  }
  const result = { parts, signals };
  if (metrics) {
    result.metrics = metrics;
  }
  if (missing) {
    result.missing = missing;
  }
  return result;
}

function daySheet(snapshot, iso) {
  // The sheet; or, for a day whose details did not fit, the message saying which days have
  // them; or null for a day with nothing to say.
  const day = snapshot.days[iso];
  if (day && day.sheet) {
    return { parts: day.sheet };
  }
  // A month's file holds every sheet, so a day without one has nothing to say (storage §4).
  if (monthLoaded(snapshot, iso)) {
    return null;
  }
  // An empty day past the end of the schedule never had anything to fit.
  if (!inWindow(snapshot, iso) || (!day && pastTheEnd(snapshot, iso))) {
    return null;
  }
  const fit = snapshot.fit;
  if (fit && fit[0] <= iso && iso <= fit[1]) {
    return null;
  }
  return { missing: didNotFit(fit) };
}

// Word for word the bot's `DAY_REQUEST` and `SIGNAL_REQUEST` (cli/render/calendar_page.py);
// a Python test holds both together.
export const DAY_REQUEST = "calendar_day";
export const SIGNAL_REQUEST = "calendar_signal";
export const MAX_SIGNAL_SPAN_DAYS = 31;

// Pinned to `stamind/signals.py::SIGNAL_EMOJI` by `tests/test_calendar.py`
// (DESIGN_calendar_signals.md §4.1).
export const SIGNAL_EMOJI = {
  alcohol: "🍷",
  disturbed_sleep: "😴",
  illness: "🤒",
  heat: "🥵",
  stress: "🤯",
  travel: "🛫",
  underfuelling: "🍴",
};
export const DEFAULT_SIGNAL_EMOJI = "📌";
export const SIGNAL_HINTS = {
  alcohol: "drinks (e.g. 2)",
  disturbed_sleep: "hours slept (e.g. 5.5)",
  heat: "peak °C (e.g. 34)",
};
const DEFAULT_SIGNAL_METRICS = Object.keys(SIGNAL_EMOJI);

export function signalEmoji(metric) {
  return SIGNAL_EMOJI[metric] || DEFAULT_SIGNAL_EMOJI;
}

export function metricWords(metric) {
  return String(metric || "").replace(/_/g, " ").trim();
}

export function metricTitle(metric) {
  const words = metricWords(metric);
  return words ? words[0].toUpperCase() + words.slice(1) : "";
}

export function signalCatalog(snapshot) {
  // Known categories from the header's `sig`, or the built-in fallback for older snapshots
  // (DESIGN_calendar_signals.md §4.1).
  const raw = snapshot && Array.isArray(snapshot.sig) && snapshot.sig.length
    ? snapshot.sig : DEFAULT_SIGNAL_METRICS;
  const seen = new Set();
  const items = [];
  for (const key of raw) {
    if (typeof key !== "string" || !key || seen.has(key)) {
      continue;
    }
    seen.add(key);
    items.push({
      key,
      emoji: signalEmoji(key),
      label: metricTitle(key),
      hint: SIGNAL_HINTS[key] || "",
    });
  }
  return items;
}

export function signalLine(sig) {
  // `🍷 alcohol: 2 — dinner`, keeping `0` and omitting empty text (§3.2).
  let line = `${signalEmoji(sig.m)} ${metricWords(sig.m)}`;
  if (sig.v != null) {
    line += `: ${sig.v}`;
  }
  if (sig.t) {
    line += ` — ${sig.t}`;
  }
  return line;
}

function utcDayMs(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return Date.UTC(year, month - 1, day);
}

export function isIsoDay(iso) {
  return typeof iso === "string" && /^\d{4}-\d{2}-\d{2}$/.test(iso)
    && isoDay(parseDay(iso)) === iso;
}

export function addDays(iso, days) {
  const date = parseDay(iso);
  date.setDate(date.getDate() + days);
  return isoDay(date);
}

// Shown on an empty day reached via the day-sheet arrows outside Telegram.
export const EMPTY_DAY = "Nothing on this day.";

export function adjacentDay(months, iso, delta) {
  // The day `delta` away if it falls inside the reachable months, else null.
  if (!months.length) {
    return null;
  }
  const first = `${monthKey(months[0])}-01`;
  const lastMonth = months[months.length - 1];
  const last = isoDay(new Date(lastMonth.year, lastMonth.month + 1, 0, 12));
  const target = addDays(iso, delta);
  return first <= target && target <= last ? target : null;
}

export function spanDays(start, end) {
  return Math.round((utcDayMs(end) - utcDayMs(start)) / 86400000) + 1;
}

export function validateSignalForm({ start, end, metric, valueText, note }) {
  // Empty Through date defaults to `start`; commas normalize to `.` (§3.3).
  const resolvedEnd = (end == null || String(end).trim() === "") ? start : String(end).trim();
  if (!isIsoDay(start) || !isIsoDay(resolvedEnd)) {
    return { ok: false, error: "Enter a valid end date.", days: 0, end: resolvedEnd };
  }
  const days = spanDays(start, resolvedEnd);
  if (days < 1) {
    return {
      ok: false, error: "End date must be on or after the start date.", days, end: resolvedEnd,
    };
  }
  if (days > MAX_SIGNAL_SPAN_DAYS) {
    return {
      ok: false, error: `A signal can span at most ${MAX_SIGNAL_SPAN_DAYS} days.`, days,
      end: resolvedEnd,
    };
  }
  const rawVal = valueText == null ? "" : String(valueText).trim();
  let value = null;
  if (rawVal !== "") {
    const parsed = Number(rawVal.replace(/,/g, "."));
    if (!Number.isFinite(parsed)) {
      return { ok: false, error: "Enter a valid number for value.", days, end: resolvedEnd };
    }
    value = parsed;
  }
  const cleanMetric = typeof metric === "string" ? metric.trim() : "";
  if (!cleanMetric) {
    return { ok: false, error: "", days, end: resolvedEnd };
  }
  return {
    ok: true,
    error: "",
    start,
    end: resolvedEnd,
    days,
    metric: cleanMetric,
    value,
    note: note == null ? "" : String(note).trim(),
  };
}

export function signalAddMessage(start, end, metric, value, note) {
  const body = { op: "add", start, metric };
  if (end && end !== start) {
    body.end = end;
  }
  if (value != null) {
    body.value = value;
  }
  const cleanNote = note == null ? "" : String(note).trim();
  if (cleanNote) {
    body.note = cleanNote;
  }
  return JSON.stringify({ [SIGNAL_REQUEST]: body });
}

export function signalRemoveMessage(date, metric) {
  return JSON.stringify({ [SIGNAL_REQUEST]: { op: "rm", date, metric } });
}

export function asksForFullDay(snapshot, iso) {
  // "💬 Full day in chat" sits under a day that holds a session (§6), for as long as its
  // month's file has not arrived (storage §7.1, D4).
  const day = snapshot.days[iso];
  return Boolean(day && day.x && day.x.length) && !monthLoaded(snapshot, iso);
}

export function fullDayMessage(iso) {
  // What `sendData` hands the bot: the one day to post in the chat (§6).
  return JSON.stringify({ [DAY_REQUEST]: iso });
}

export function didNotFit(fit) {
  if (!fit) {
    return "This day's details did not fit.";
  }
  return `This day's details did not fit. Days from ${shortDay(fit[0])} to `
    + `${shortDay(fit[1])} have them.`;
}

// ---------------------------------------------------------------------------------------
// The files from the bucket (DESIGN_miniapp_storage.md §7.1). The page keeps one set of
// data, which starts as the button's; `loaded` holds the state of each month's file.
// ---------------------------------------------------------------------------------------

export const LOADING = "loading";
export const LOADED = "loaded";
export const FAILED = "failed";

export function monthKey(month) {
  return `${month.year}-${String(month.month + 1).padStart(2, "0")}`;
}

export function monthLabel(month) {
  // Word for word `calendar_page.month_label`: the label September's file is named from.
  return `calendar/${monthKey(month)}`;
}

function monthLoaded(snapshot, iso) {
  return (snapshot.loaded || {})[iso.slice(0, 7)] === LOADED;
}

export function fromIndex(index) {
  // Starts the calendar with no `#c=` snapshot, from the bucket's index file alone
  // (DESIGN_page_navigation.md §3.3). `fromIndex` keeps `inWindow` false until each month's
  // file arrives.
  return {
    ...index, mo: index.mo || 0, days: {}, weeks: {}, sheets: {}, loaded: {}, fromIndex: true,
  };
}

export function withIndex(data, index) {
  // The index file's fields replace the button's: today, the goals, the mesocycles, the
  // last day of the schedule, and the months it has files for. The index holds the full
  // mesocycle list, so `mo` clears to 0 (DESIGN_keep_past_plans.md §4.1). The stamp keeps
  // the later of the two times.
  return { ...data, ...index, mo: index.mo || 0, end: index.end, at: later(data.at, index.at) };
}

export function withMonthState(data, key, state) {
  return { ...data, loaded: { ...data.loaded, [key]: state } };
}

export function withMonth(data, key, file) {
  // A month file's days replace that month's days; its weeks' numbers and sheets join those
  // the page holds.
  const days = {};
  for (const [iso, day] of Object.entries(data.days)) {
    if (iso.slice(0, 7) !== key) {
      days[iso] = day;
    }
  }
  const weeks = { ...data.weeks, ...file.weeks };
  const sheets = { ...data.sheets, ...file.sheets };
  return withMonthState({ ...data, weeks, sheets, days: { ...days, ...file.days } }, key,
                        LOADED);
}

export function monthNote(data, month) {
  // What sits under the grid while a month's file is on its way, or when it could not be
  // had; nothing once it arrived, or when the page has no files at all.
  const state = (data.loaded || {})[monthKey(month)];
  if (state === LOADING) {
    return "Loading…";
  }
  if (state === FAILED) {
    return "This month could not be loaded.";
  }
  return "";
}

// ---------------------------------------------------------------------------------------
// The week's sheet (DESIGN_calendar_week_sheet.md §2, §3): opened from the eighth column,
// drawn from the `sheets` the month files carry.
// ---------------------------------------------------------------------------------------

// The two parts, in the words of the calendar's key (§2, choice 7).
export const AS_WRITTEN = "Against what was initially planned for this week";
export const AS_ASKED = "Day by day, against what the coach last requested";
// The eighth column of the week under way (§2).
export const SO_FAR = "so far";
// A week with no card (§2).
export const NOTHING_YET = "Nothing done yet this week.";
export const NOTHING_RECORDED = "Nothing recorded for this week.";
// A card whose day is in a month whose file could not be had (§6).
export const DAY_NOT_LOADED = "That day could not be loaded.";

export function gradeLines(grade) {
  // An ended week's grade as the Progress page's Weeks tab opens it: a line per sport, a
  // short one in amber, then each session no longer as written, under it.
  return grade.flatMap((sport) => [
    { text: `${sport.icon} ${sport.line}`, short: sport.short },
    ...sport.changed.map((text) => ({ text, under: true })),
  ]);
}

export function dayName(iso) {
  // "Mon 30", above the day's cards.
  const date = parseDay(iso);
  return `${DAYS[date.getDay()]} ${date.getDate()}`;
}

export function weekSheet(snapshot, monday) {
  // What the week's sheet draws, or null when the page holds no sheet for that week: no
  // file has brought one yet, or the week is still ahead.
  const sheet = (snapshot.sheets || {})[monday];
  if (!sheet) {
    return null;
  }
  const sheetMetrics = sheet.metrics || {};
  const days = sheet.days.map(([iso, cards]) => {
    const metrics = parseMetrics(sheetMetrics[iso]);
    if (metrics) {
      return { iso, name: dayName(iso), cards, metrics };
    }
    return { iso, name: dayName(iso), cards };
  });
  let empty = "";
  if (!days.length) {
    empty = sheet.now ? NOTHING_YET : NOTHING_RECORDED;
  }
  return {
    title: `Week of ${shortDay(monday)}${sheet.now ? `, ${SO_FAR}` : ""}`,
    now: Boolean(sheet.now),
    grade: gradeLines(sheet.grade || []),
    days,
    empty,
  };
}

export function barParts(done, asked) {
  // A card's bar (§3, D4): green for what was done of what was asked, then a blue end for
  // what was left or an orange end for what was added, each a share of the larger of the
  // two. Null when nothing was asked.
  if (!asked) {
    return null;
  }
  const whole = Math.max(done, asked);
  if (done < asked) {
    return { green: done / whole, end: (asked - done) / whole, kind: "less" };
  }
  if (done > asked) {
    return { green: asked / whole, end: (done - asked) / whole, kind: "more" };
  }
  return { green: 1, end: 0, kind: null };
}
