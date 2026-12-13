// The calendar page's logic, checked against the snapshot in DESIGN_calendar_miniapp.md §5.
// Run from the repository root: node --test miniapp/tests/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";

import * as logic from "../calendar_logic.js";

// A snapshot exactly as `calendar_page.pack` writes it: zlib, then base64url.
const PACKED = "eNqdkc1Kw0AUhV_lclctJDAzobVmp9S90O5CFmlzq6HJDGSSaigBQVy7cSn4bn0CH8E7aU2juHKVmTPn"
  + "uz8ne9xhKD1MKgxRCTX1xaWvJktxEQqFHlYmTZofTyxuSlP02sxXs874rUjpiykrdybJWfv8eH2GRZPvyFZU5km9gc"
  + "PTGxgNi1rDnNYgAxhlGqSEB6KtHZ9Yi2G0x-q_JdJ-HuXLANvYw4Ks6Ypqfruuszxlnx1sJyQLNBACga139F9RaVbZ"
  + "GlaJpSEmxS-MBTnr-pFOB-IxuowXivr60pE9NUWGOG-uvT8nrtztsZs7O4XBkIv2JrGNC4uPZtt1rNnGnzWGohuR_6y9"
  + "J3I9I7zNE62Jd46OiZ47wLKmEFw5KDlRF-5EQJFpjGN2z40mRx3eX6Aj_3DCqDE1pFkKgXL3MaNx27ZfKqWsMw";

// What Telegram does to the address: its own launch parameters around the page's own.
const TELEGRAM_HASH = `#tgWebAppData=query_id%3DAAH&c=${PACKED}&tgWebAppVersion=8.0`
  + "&tgWebAppPlatform=android";

test("c= is read next to Telegram's own parameters", async () => {
  assert.equal(logic.packedFromHash(TELEGRAM_HASH), PACKED);
  assert.equal(logic.packedFromHash(`#c=${PACKED}`), PACKED);
  assert.equal(logic.packedFromHash("#tgWebAppData=abc"), null);
  const snapshot = await logic.snapshotFromHash(TELEGRAM_HASH);
  assert.equal(snapshot.today, "2026-09-25");
  assert.equal(snapshot.meso[1].n, "Aerobic base");
  assert.deepEqual(snapshot.days["2026-09-22"].x, [{ i: "🏃", l: "Easy", g: "ok" }]);
  assert.equal(snapshot.days["2026-09-22"].sheet[1][1][0],
               "✅ 🏃 Easy run — 50 min (you did 32 min)");
});

test("no c= means no snapshot, and another version is refused", async () => {
  assert.equal(await logic.snapshotFromHash("#tgWebAppData=abc"), null);
  const bytes = new TextEncoder().encode(JSON.stringify({ v: 2 }));
  const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate"));
  const packed = Buffer.from(await new Response(stream).arrayBuffer()).toString("base64url");
  await assert.rejects(logic.snapshotFromHash(`#c=${packed}`), /version 2/);
});

test("the tint: green done, red missed, red wins, none ahead", () => {
  assert.deepEqual(logic.fill({ x: [{ i: "🏃", g: "ok" }] }), { kind: "ok", strength: 1 });
  assert.equal(logic.fill({ x: [{ i: "🏃", g: "miss" }] }).kind, "miss");
  assert.equal(logic.fill({ x: [{ i: "🏃", g: "less", r: 0.6 },
                                { i: "🏋️", g: "miss" }] }).kind, "miss");
  assert.equal(logic.fill({ x: [{ i: "🚴", g: "ahead" }] }), null);
  assert.equal(logic.fill(undefined), null);
});

test("a session off its plan is blue for less, orange for more, deeper the further", () => {
  // Tuesday: a 50-minute run cut to 32 minutes. Thursday: a 60-minute ride ridden at double.
  assert.deepEqual(logic.fill({ x: [{ i: "🏃", g: "less", r: 0.64 }] }),
                   { kind: "less", strength: Math.abs(Math.log2(0.64)) });
  assert.deepEqual(logic.fill({ x: [{ i: "🚴", g: "more", r: 2.4 }] }),
                   { kind: "more", strength: 1 });
  // Just past the tolerance still shows; a rest day trained through carries no ratio.
  assert.equal(logic.fill({ x: [{ i: "🚴", g: "more", r: 1.1 }] }).strength, 0.3);
  assert.deepEqual(logic.fill({ x: [{ i: "🛌", g: "more" }] }), { kind: "more", strength: 1 });
  // Two sessions: the one furthest from its plan sets the colour, over a green one.
  assert.deepEqual(logic.fill({ x: [{ i: "🏋️", g: "ok" }, { i: "🏃", g: "less", r: 0.8 },
                                    { i: "🚴", g: "more", r: 1.5 }] }),
                   { kind: "more", strength: Math.log2(1.5) });
});

// DESIGN_calendar_as_written.md §2, the author's two weeks of November 2026.
test("the fill is against what was written, the corner against what the coach asked", () => {
  // Sunday 8: the 120-minute ride, cut to 40 by the coach, ridden for 72. Blue at full
  // depth against the 80 of load written; an orange corner, 72 minutes for the 40 asked.
  const sunday = { x: [{ i: "🚴", g: "less", r: 0.44 }], k: [{ g: "more", r: 1.3 }] };
  assert.deepEqual(logic.fill(sunday), { kind: "less", strength: 1 });
  assert.deepEqual(logic.corner(sunday), { kind: "more", strength: Math.log2(1.3) });
  // Monday 9: the heavy gym session moved away, a rest day added and kept. No fill, a
  // green corner.
  const monday = { x: [{ i: "🛌" }], k: [{ g: "ok" }] };
  assert.equal(logic.fill(monday), null);
  assert.deepEqual(logic.corner(monday), { kind: "ok", strength: 1 });
  // Friday 6: the light gym session dropped, a rest day in its place. Full blue.
  const friday = { x: [{ i: "🛌" }], d: [{ g: "less" }], k: [{ g: "ok" }] };
  assert.deepEqual(logic.fill(friday), { kind: "less", strength: 1 });
  // Two sessions, one written session dropped: the order of §3.2 runs over both lists, so
  // a missed session still wins and the dropped one beats a green one.
  assert.equal(logic.fill({ x: [{ i: "🏃", g: "miss" }], d: [{ g: "less" }] }).kind, "miss");
  assert.equal(logic.fill({ x: [{ i: "🏃", g: "ok" }], d: [{ g: "less" }] }).kind, "less");
  // Tuesday 10, moved and moved back: no corner. Thursday 12, a written rest kept: none.
  assert.equal(logic.corner({ x: [{ i: "🚴", g: "more", r: 1.4 }] }), null);
  // A missed session on a changed day: a red corner, the colour of the outline.
  assert.equal(logic.corner({ x: [{ i: "🚴", g: "miss" }], k: [{ g: "miss" }] }).kind,
               "miss");
});

test("the eighth column holds an ended week's numbers, a short sport in amber", () => {
  const snapshot = { weeks: { "2026-11-02": [["🚴", "82%", 1], ["🏋️", "2/2", 0]] } };
  // The week of 2 November, in November's grid: its Monday is the first cell.
  const november = logic.monthWeeks({ year: 2026, month: 10 });
  assert.equal(logic.weekMonday(november[0]), "2026-10-26");
  assert.equal(logic.weekMonday(november[1]), "2026-11-02");
  assert.deepEqual(logic.weekNumbers(snapshot, november[1]),
                   [{ icon: "🚴", words: "82%", short: true },
                    { icon: "🏋️", words: "2/2", short: false }]);
  // The week under way, or a page from before the numbers: nothing.
  assert.deepEqual(logic.weekNumbers(snapshot, november[2]), []);
  assert.deepEqual(logic.weekNumbers({}, november[1]), []);
  // October's grid ends on the week of 26 October, whose Sunday is 1 November.
  const october = logic.monthWeeks({ year: 2026, month: 9 });
  assert.equal(logic.weekMonday(october[october.length - 1]), "2026-10-26");
});

test("two sessions show two icons and no label", () => {
  const one = logic.cellContent({ x: [{ i: "🚴", l: "Hills", g: "ahead" }], u: ["🥾"], c: 1 });
  assert.deepEqual(one, { icons: ["🚴"], label: "Hills", faded: ["🥾"], constraint: true,
                          signals: [] });
  const two = logic.cellContent({ x: [{ i: "🏃", l: "Easy", g: "ok" }, { i: "🏋️", g: "miss" }],
                                  s: ["🥵", "🍷"] });
  assert.deepEqual(two.icons, ["🏃", "🏋️"]);
  assert.equal(two.label, "");
  assert.deepEqual(two.signals, ["🥵", "🍷"]);
  assert.deepEqual(logic.cellContent(undefined).icons, []);
  assert.deepEqual(logic.cellContent(undefined).signals, []);
});

test("the grid is Monday first and the window's months only", () => {
  const weeks = logic.monthWeeks({ year: 2026, month: 8 });
  assert.deepEqual(weeks[0], [null, "2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04",
                              "2026-09-05", "2026-09-06"]);
  assert.equal(weeks.at(-1)[2], "2026-09-30");
  assert.equal(weeks.at(-1)[3], null);
  const months = logic.monthsBetween("2026-08-28", "2026-11-06");
  assert.deepEqual(months.map(logic.monthTitle),
                   ["August 2026", "September 2026", "October 2026", "November 2026"]);
  assert.equal(logic.monthOf(months, "2026-09-25"), 1);
});

test("the strip, the end of the schedule, and the header words", async () => {
  const snapshot = await logic.snapshotFromHash(`#c=${PACKED}`);
  assert.equal(logic.mesoIndex(snapshot, "2026-09-30"), 0);
  assert.equal(logic.mesoIndex(snapshot, "2026-10-01"), 1);
  assert.equal(logic.mesoIndex(snapshot, "2026-10-19"), -1);
  assert.equal(logic.endNoteShown(snapshot, { year: 2026, month: 8 }), false);
  assert.equal(logic.endNoteShown(snapshot, { year: 2026, month: 9 }), true);
  assert.equal(logic.stamp(snapshot.at), "as of Fri 07:02");
  assert.equal(logic.END_NOTE, "That's the end of the current schedule.");
});

test("a day whose details did not fit says which days have them", async () => {
  const snapshot = await logic.snapshotFromHash(`#c=${PACKED}`);
  assert.equal(logic.sheetFor(snapshot, "2026-09-22").parts[0][0], "Planned");
  assert.equal(logic.sheetFor(snapshot, "2026-09-24"), null);
  assert.equal(logic.sheetFor(snapshot, "2026-08-30").missing,
               "This day's details did not fit. Days from 11 Sep to 16 Oct have them.");
  assert.equal(logic.sheetFor(snapshot, "2026-11-01"), null);
  assert.equal(logic.sheetFor(snapshot, "2026-12-01"), null);
});

test("a goal's day opens with the goal, even with nothing else on it", () => {
  const goal = { t: "🏃 Greifenseelauf — on 18 Oct (in 3 weeks)", d: "2026-10-18" };
  const planned = [["Planned", ["🏃 Today: Race — 60 min"]]];
  const snapshot = { today: "2026-09-25", from: "2026-08-28", to: "2026-11-06",
                     fit: ["2026-08-28", "2026-11-06"], goals: [goal],
                     days: { "2026-10-18": { x: [{ i: "🏃" }], sheet: planned } } };
  assert.deepEqual(logic.sheetFor(snapshot, "2026-10-18").parts,
                   [["Goal", [goal.t]], ...planned]);
  delete snapshot.days["2026-10-18"];
  assert.deepEqual(logic.sheetFor(snapshot, "2026-10-18").parts, [["Goal", [goal.t]]]);
  assert.equal(logic.sheetFor(snapshot, "2026-10-17"), null);
});

test("a day with a session can be asked for in full in the chat", async () => {
  const snapshot = await logic.snapshotFromHash(`#c=${PACKED}`);
  assert.equal(logic.asksForFullDay(snapshot, "2026-09-22"), true);
  assert.equal(logic.asksForFullDay(snapshot, "2026-09-24"), false);
  assert.equal(logic.fullDayMessage("2026-09-22"), '{"calendar_day":"2026-09-22"}');
});

test("a copy from an earlier day than the phone's says so", async () => {
  const snapshot = await logic.snapshotFromHash(`#c=${PACKED}`);
  assert.equal(logic.staleNote(snapshot, "2026-09-25"), null);
  assert.equal(logic.staleNote(snapshot, "2026-09-24"), null);
  assert.equal(logic.staleNote(snapshot, "2026-09-26"), "This calendar is from Fri 25 Sep.");
  // An index file built on the phone's day brings that today, and the note goes (storage §7.1).
  const fresh = logic.withIndex(snapshot, { today: "2026-09-26", at: "2026-09-26T07:02" });
  assert.equal(logic.staleNote(fresh, "2026-09-26"), null);
});

// ---------------------------------------------------------------------------------------
// The files from the bucket (DESIGN_miniapp_storage.md §7.1).
// ---------------------------------------------------------------------------------------

// It is Wednesday 30 September. The button of 07:02 carries ten weeks, and a run on the
// 29th with its short sheet.
function button() {
  return { v: 1, at: "2026-09-30T07:02", today: "2026-09-30", from: "2026-09-02",
           to: "2026-11-11", fit: ["2026-09-20", "2026-10-10"], end: "2026-10-02",
           meso: [{ n: "Summer", s: "2026-08-01", e: "2026-09-01" },
                  { n: "Build", s: "2026-09-02", e: "2026-09-27" },
                  { n: "Taper", s: "2026-09-28", e: "2026-10-18" }],
           goals: [], loaded: {},
           days: { "2026-09-29": { x: [{ i: "🏃", g: "ahead" }],
                                   sheet: [["Planned", ["🏃 Easy run — 40 min"]]] },
                   "2026-10-02": { x: [{ i: "🏃", g: "ahead" }] } } };
}

const SEPTEMBER_FILE = { v: 1, days: {
  "2026-09-29": { x: [{ i: "🏃", g: "ok" }], u: [], c: 0, s: 0,
                  sheet: [["Planned", ["🏃 Easy run — 40 min", "Easy run in zone 2."]]] },
} };

test("a month file replaces that month's days, and its days need no chat", () => {
  const september = { year: 2026, month: 8 };
  const before = button();
  assert.equal(logic.asksForFullDay(before, "2026-09-29"), true);
  const data = logic.withMonth(before, "2026-09", SEPTEMBER_FILE);
  assert.equal(data.days["2026-09-29"].x[0].g, "ok");
  assert.deepEqual(logic.sheetFor(data, "2026-09-29").parts[0][1],
                   ["🏃 Easy run — 40 min", "Easy run in zone 2."]);
  assert.equal(logic.asksForFullDay(data, "2026-09-29"), false);
  // A day of that month the file has nothing for says nothing, instead of "did not fit".
  assert.equal(logic.sheetFor(data, "2026-09-05"), null);
  assert.equal(logic.sheetFor(before, "2026-09-05").missing.startsWith("This day's"), true);
  // October still comes from the button.
  assert.equal(logic.asksForFullDay(data, "2026-10-02"), true);
  assert.equal(logic.monthNote(data, september), "");
});

test("a month file's weeks join the button's, which keeps the weeks only it holds", () => {
  const before = { ...button(), weeks: { "2026-09-21": [["🏃", "64%", 1]],
                                         "2026-09-28": [["🏃", "90%", 0]] } };
  const file = { ...SEPTEMBER_FILE, weeks: { "2026-09-21": [["🏃", "70%", 1]],
                                              "2026-08-31": [["🏃", "100%", 0]] } };
  const data = logic.withMonth(before, "2026-09", file);
  assert.deepEqual(data.weeks, { "2026-09-21": [["🏃", "70%", 1]],
                                 "2026-09-28": [["🏃", "90%", 0]],
                                 "2026-08-31": [["🏃", "100%", 0]] });
  // A button from before the numbers, and a file from before them, merge to nothing.
  assert.deepEqual(logic.withMonth(button(), "2026-09", SEPTEMBER_FILE).weeks, {});
});

test("a month is loading, loaded or could not be loaded", () => {
  const october = { year: 2026, month: 9 };
  assert.equal(logic.monthKey(october), "2026-10");
  assert.equal(logic.monthLabel(october), "calendar/2026-10");
  assert.equal(logic.monthNote(button(), october), "");
  const loading = logic.withMonthState(button(), "2026-10", logic.LOADING);
  assert.equal(logic.monthNote(loading, october), "Loading…");
  const failed = logic.withMonthState(loading, "2026-10", logic.FAILED);
  assert.equal(logic.monthNote(failed, october), "This month could not be loaded.");
});

test("the index file widens the months and the stamp takes the later time", () => {
  const index = { v: 1, at: "2026-09-30T14:05", today: "2026-09-30", from: "2026-09-02",
                  to: "2026-11-11", meso: button().meso, goals: [], goal: null,
                  first: "2026-05", last: "2026-11" };
  const data = logic.withIndex(button(), index);
  assert.equal(data.at, "2026-09-30T14:05");
  assert.equal(data.end, undefined);
  assert.deepEqual(logic.reachableMonths(data).map(logic.monthKey),
                   ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10",
                    "2026-11"]);
  assert.deepEqual(logic.reachableMonths(button()).map(logic.monthKey),
                   ["2026-09", "2026-10", "2026-11"]);
  // Nothing changed since the morning, and she sent "Today" at 18:00: the button is newer.
  const evening = { ...button(), at: "2026-09-30T18:00" };
  assert.equal(logic.withIndex(evening, { ...index, at: "2026-09-30T07:02" }).at,
               "2026-09-30T18:00");
});

test("a day outside the window is drawn as having no data until its month arrives", () => {
  const data = logic.withMonthState(button(), "2026-05", logic.LOADED);
  assert.equal(logic.isOutside(button(), "2026-05-10"), true);
  assert.equal(logic.isOutside(data, "2026-05-10"), false);
  assert.equal(logic.isOutside(button(), "2026-09-10"), false);
});

test("a deload day runs from d to the mesocycle's last day", () => {
  const build = { n: "Build", s: "2026-10-19", e: "2026-11-08", d: "2026-11-02" };
  const snapshot = { meso: [build, { n: "Peak", s: "2026-11-09", e: "2026-11-30" }] };
  assert.equal(logic.deloadOn(snapshot, "2026-11-01"), null);
  assert.equal(logic.deloadOn(snapshot, "2026-11-02"), build);
  assert.equal(logic.deloadOn(snapshot, "2026-11-08"), build);
  assert.equal(logic.deloadOn(snapshot, "2026-11-09"), null);
  assert.equal(logic.deloadOn(snapshot, "2026-12-01"), null);
  assert.equal(logic.deloadDates(build), "2 Nov – 8 Nov");
});

test("a deload day's sheet opens with its part, after a goal's and before the sessions", () => {
  const goal = { t: "🏃 Autumn 10k", d: "2026-11-05" };
  const snapshot = {
    today: "2026-11-04", from: "2026-10-01", to: "2026-11-30",
    fit: ["2026-10-01", "2026-11-30"], goals: [goal],
    meso: [{ n: "Build", s: "2026-10-19", e: "2026-11-08", d: "2026-11-02" }],
    days: { "2026-11-05": { x: [], sheet: [["Planned", ["🏃 Today: Easy run"]]] } },
  };
  const deload = ["Deload", ["2 Nov – 8 Nov"]];
  // An empty deload day opens too; a day before the deload still has nothing to say.
  assert.deepEqual(logic.sheetFor(snapshot, "2026-11-04").parts, [deload]);
  assert.equal(logic.sheetFor(snapshot, "2026-11-01"), null);
  assert.deepEqual(logic.sheetFor(snapshot, "2026-11-05").parts,
                   [["Goal", [goal.t]], deload, ["Planned", ["🏃 Today: Easy run"]]]);
});

test("the legend gives a deload in the month shown its own row", () => {
  const meso = { n: "Build", s: "2026-10-19", e: "2026-11-08", d: "2026-11-02" };
  assert.equal(logic.deloadTouches(meso, { year: 2026, month: 10 }), true);
  assert.equal(logic.deloadTouches(meso, { year: 2026, month: 9 }), false);
  assert.equal(logic.deloadTouches({ ...meso, d: undefined }, { year: 2026, month: 10 }), false);
});

test("the legend lists the mesocycles that touch the month shown", () => {
  const names = (month) => logic.legendFor(button(), month)
    .map(({ meso, index }) => `${index} ${meso.n}`);
  assert.deepEqual(names({ year: 2026, month: 8 }), ["0 Summer", "1 Build", "2 Taper"]);
  assert.deepEqual(names({ year: 2026, month: 9 }), ["2 Taper"]);
  assert.deepEqual(names({ year: 2026, month: 4 }), []);
});

test("mo offsets legend and strip indices, and withIndex clears mo for the full list", () => {
  const sliced = {
    ...button(),
    mo: 4,
    meso: [
      { n: "Build", s: "2026-09-02", e: "2026-09-27", d: "2026-09-21" },
      { n: "Taper", s: "2026-09-28", e: "2026-10-18" },
    ],
  };
  assert.equal(logic.mesoIndex(sliced, "2026-09-15"), 4);
  assert.equal(logic.mesoIndex(sliced, "2026-10-01"), 5);
  assert.equal(logic.mesoIndex(sliced, "2026-10-20"), -1);
  // deloadOn still resolves the mesocycle inside the sliced array when mo > 0.
  assert.equal(logic.deloadOn(sliced, "2026-09-22").n, "Build");
  assert.deepEqual(
    logic.legendFor(sliced, { year: 2026, month: 8 }).map(({ meso, index }) => [index, meso.n]),
    [[4, "Build"], [5, "Taper"]],
  );
  // The index file carries the full list with no `mo`; withIndex clears mo to 0 so slots match.
  const full = {
    v: 1, at: "2026-09-30T14:05", today: "2026-09-30", from: "2026-09-02", to: "2026-11-11",
    first: "2026-05", last: "2026-11", goals: [], goal: null,
    meso: [
      { n: "M0", s: "2026-05-01", e: "2026-05-31" },
      { n: "M1", s: "2026-06-01", e: "2026-06-30" },
      { n: "M2", s: "2026-07-01", e: "2026-07-31" },
      { n: "M3", s: "2026-08-01", e: "2026-09-01" },
      ...sliced.meso,
    ],
  };
  const merged = logic.withIndex(sliced, full);
  assert.equal(merged.mo, 0);
  assert.equal(logic.mesoIndex(merged, "2026-09-15"), 4);
  assert.equal(logic.mesoIndex(merged, "2026-10-01"), 5);
  assert.deepEqual(
    logic.legendFor(merged, { year: 2026, month: 8 }).map(({ meso, index }) => [index, meso.n]),
    [[3, "M3"], [4, "Build"], [5, "Taper"]],
  );
});

// ---------------------------------------------------------------------------------------
// Daily signals in the calendar (DESIGN_calendar_signals.md §3, §4, §5).
// ---------------------------------------------------------------------------------------

test("signalCatalog reads header.sig or falls back to the 7 built-in categories", () => {
  const fromHeader = logic.signalCatalog({ sig: ["alcohol", "disturbed_sleep", "sauna"] });
  assert.deepEqual(fromHeader, [
    { key: "alcohol", emoji: "🍷", label: "Alcohol", hint: "drinks (e.g. 2)" },
    { key: "disturbed_sleep", emoji: "😴", label: "Disturbed sleep",
      hint: "hours slept (e.g. 5.5)" },
    { key: "sauna", emoji: "📌", label: "Sauna", hint: "" },
  ]);
  const fallback = logic.signalCatalog({});
  assert.deepEqual(fallback.map((item) => item.key), Object.keys(logic.SIGNAL_EMOJI));
});

test("signalLine formats emoji, words, value (preserving 0), and optional note", () => {
  assert.equal(logic.signalLine({ m: "alcohol", v: 2, t: "dinner" }), "🍷 alcohol: 2 — dinner");
  assert.equal(logic.signalLine({ m: "alcohol", v: 0 }), "🍷 alcohol: 0");
  assert.equal(logic.signalLine({ m: "disturbed_sleep", v: 5.5 }), "😴 disturbed sleep: 5.5");
  assert.equal(logic.signalLine({ m: "illness" }), "🤒 illness");
  assert.equal(logic.signalLine({ m: "sauna_session", t: "hot" }), "📌 sauna session — hot");
});

test("sheetFor returns structured day.sig, preserves legacy notes, and returns null when empty",
  () => {
    const snap = {
      today: "2026-12-11", from: "2026-11-13", to: "2027-01-22",
      fit: ["2026-11-13", "2027-01-22"], goals: [], meso: [],
      days: {
        "2026-12-10": {
          x: [], s: ["🍷"], sig: [{ m: "alcohol", v: 2, t: "dinner" }],
          sheet: [["Constraints", ["Travel"]]],
        },
        "2026-12-09": { x: [], s: ["🤒"], sig: [{ m: "illness" }] },
        "2026-12-08": {
          x: [], s: ["🥵"],
          sheet: [["Signals and constraints", ["🥵 heat: 34 — hot"]]],
        },
      },
    };
    assert.equal(logic.sheetFor(snap, "2026-12-11"), null);
    assert.deepEqual(logic.sheetFor(snap, "2026-12-10"), {
      parts: [["Constraints", ["Travel"]]],
      signals: [{ m: "alcohol", v: 2, t: "dinner" }],
    });
    assert.deepEqual(logic.sheetFor(snap, "2026-12-09"), {
      parts: [],
      signals: [{ m: "illness" }],
    });
    assert.deepEqual(logic.sheetFor(snap, "2026-12-08"), {
      parts: [["Signals and constraints", ["🥵 heat: 34 — hot"]]],
      signals: [],
    });
  });

test("validateSignalForm handles decimal commas, empty Through, and span/value bounds", () => {
  // Decimal comma and empty Through date default cleanly.
  const okSingle = logic.validateSignalForm({
    start: "2026-12-10", end: "", metric: "disturbed_sleep", valueText: " 5,5 ", note: " woke ",
  });
  assert.deepEqual(okSingle, {
    ok: true, error: "", start: "2026-12-10", end: "2026-12-10", days: 1,
    metric: "disturbed_sleep", value: 5.5, note: "woke",
  });
  // Zero value and 31-day span are both valid.
  const maxEnd = logic.addDays("2026-12-01", 30);
  assert.equal(maxEnd, "2026-12-31");
  const okSpan = logic.validateSignalForm({
    start: "2026-12-01", end: maxEnd, metric: "alcohol", valueText: "0", note: "",
  });
  assert.equal(okSpan.ok, true);
  assert.equal(okSpan.days, 31);
  assert.equal(okSpan.value, 0);
  // Missing category disables submit without an error banner.
  const noCat = logic.validateSignalForm({
    start: "2026-12-10", end: "2026-12-12", metric: "", valueText: "", note: "",
  });
  assert.equal(noCat.ok, false);
  assert.equal(noCat.error, "");
  assert.equal(noCat.days, 3);
  // End before start, span > 31, and non-numeric values produce inline errors.
  assert.ok(logic.validateSignalForm({
    start: "2026-12-10", end: "2026-12-09", metric: "illness", valueText: "", note: "",
  }).error);
  assert.ok(logic.validateSignalForm({
    start: "2026-12-01", end: "2027-01-01", metric: "travel", valueText: "", note: "",
  }).error);
  assert.ok(logic.validateSignalForm({
    start: "2026-12-10", end: "2026-12-10", metric: "heat", valueText: "hot", note: "",
  }).error);
});

test("signalAddMessage and signalRemoveMessage encode calendar_signal payloads", () => {
  assert.deepEqual(
    JSON.parse(logic.signalAddMessage("2026-12-10", "2026-12-10", "alcohol", 0, "")),
    { calendar_signal: { op: "add", start: "2026-12-10", metric: "alcohol", value: 0 } },
  );
  assert.deepEqual(
    JSON.parse(logic.signalAddMessage(
      "2026-12-10", "2026-12-12", "illness", 38.5, "sore throat",
    )),
    {
      calendar_signal: {
        op: "add", start: "2026-12-10", end: "2026-12-12",
        metric: "illness", value: 38.5, note: "sore throat",
      },
    },
  );
  assert.deepEqual(
    JSON.parse(logic.signalRemoveMessage("2026-12-10", "alcohol")),
    { calendar_signal: { op: "rm", date: "2026-12-10", metric: "alcohol" } },
  );
});

// ---------------------------------------------------------------------------------------
// The week's sheet (DESIGN_calendar_week_sheet.md §2, §3, §6).
// ---------------------------------------------------------------------------------------

// It is Friday 11 December. November's file and December's both carry the week of Monday
// 30 November; December's also the week under way.
const ENDED = {
  grade: [{ icon: "🚴", line: "cycling: written 190, done 181 (95%)", short: false,
            changed: [] },
          { icon: "🏋️", line: "strength_training: written 2 sessions, done 1, short",
            short: true, changed: ["Wed 2 Dec Upper body: dropped, changed Tue 1 Dec"] }],
  days: [["2026-11-30", [{ i: "🛌", t: "Rest day", w: "As asked", g: "ok" }]],
         ["2026-12-01", [{ i: "🚴", t: "Endurance ride", w: "As asked", g: "ok", b: [58, 60],
                           n: "58 of 60 min · 26.9 km" }]]],
};
const UNDER_WAY = { now: 1, days: [] };

test("the bar: green done, then a blue end left or an orange end added", () => {
  assert.deepEqual(logic.barParts(30, 40), { green: 0.75, end: 0.25, kind: "less" });
  assert.deepEqual(logic.barParts(60, 60), { green: 1, end: 0, kind: null });
  assert.deepEqual(logic.barParts(200, 150), { green: 0.75, end: 0.25, kind: "more" });
  assert.equal(logic.barParts(35, 0), null);
  assert.equal(logic.barParts(35, undefined), null);
});

test("a month file's week sheets join those the page holds", () => {
  const november = { ...SEPTEMBER_FILE, sheets: { "2026-11-23": UNDER_WAY,
                                                  "2026-11-30": ENDED } };
  const december = { ...SEPTEMBER_FILE, sheets: { "2026-11-30": ENDED,
                                                  "2026-12-07": UNDER_WAY } };
  const data = logic.withMonth(logic.withMonth(button(), "2026-11", november), "2026-12",
                               december);
  assert.deepEqual(Object.keys(data.sheets).sort(),
                   ["2026-11-23", "2026-11-30", "2026-12-07"]);
});

test("an ended week: its grade as the Weeks tab opens it, then each day's cards", () => {
  const week = logic.weekSheet({ sheets: { "2026-11-30": ENDED } }, "2026-11-30");
  assert.equal(week.title, "Week of 30 Nov");
  assert.equal(week.now, false);
  assert.deepEqual(week.grade, [
    { text: "🚴 cycling: written 190, done 181 (95%)", short: false },
    { text: "🏋️ strength_training: written 2 sessions, done 1, short", short: true },
    { text: "Wed 2 Dec Upper body: dropped, changed Tue 1 Dec", under: true },
  ]);
  assert.deepEqual(week.days.map((day) => [day.iso, day.name, day.cards.length]),
                   [["2026-11-30", "Mon 30", 1], ["2026-12-01", "Tue 1", 1]]);
  assert.equal(week.empty, "");
});

test("the week under way is so far, and a week with no card says so", () => {
  const week = logic.weekSheet({ sheets: { "2026-12-07": UNDER_WAY } }, "2026-12-07");
  assert.equal(week.title, "Week of 7 Dec, so far");
  assert.deepEqual(week.grade, []);
  assert.equal(week.empty, logic.NOTHING_YET);
  const ended = logic.weekSheet({ sheets: { "2026-10-26": { days: [] } } }, "2026-10-26");
  assert.equal(ended.empty, logic.NOTHING_RECORDED);
});

test("no sheet, no button: a week no file brought, or still ahead", () => {
  assert.equal(logic.weekSheet(button(), "2026-09-28"), null);
  assert.equal(logic.weekSheet({ sheets: { "2026-12-07": UNDER_WAY } }, "2026-12-14"), null);
});

test("adjacentDay steps across days, months, years, and leap days inside reachable months", () => {
  const autumn = [{ year: 2026, month: 8 }, { year: 2026, month: 9 }];
  assert.equal(logic.adjacentDay(autumn, "2026-09-15", -1), "2026-09-14");
  assert.equal(logic.adjacentDay(autumn, "2026-09-15", 1), "2026-09-16");
  assert.equal(logic.adjacentDay(autumn, "2026-09-30", 1), "2026-10-01");
  assert.equal(logic.adjacentDay(autumn, "2026-10-01", -1), "2026-09-30");
  assert.equal(logic.adjacentDay(autumn, "2026-09-01", -1), null);
  assert.equal(logic.adjacentDay(autumn, "2026-10-31", 1), null);
  assert.equal(logic.adjacentDay([], "2026-09-15", 1), null);

  const rollover = [{ year: 2026, month: 11 }, { year: 2027, month: 0 }];
  assert.equal(logic.adjacentDay(rollover, "2026-12-31", 1), "2027-01-01");
  assert.equal(logic.adjacentDay(rollover, "2027-01-01", -1), "2026-12-31");

  const leap = [{ year: 2028, month: 1 }];
  assert.equal(logic.adjacentDay(leap, "2028-02-28", 1), "2028-02-29");
  assert.equal(logic.adjacentDay(leap, "2028-02-29", 1), null);
});

// ---------------------------------------------------------------------------------------
// RHR and HRV recovery readings on cells, day sheet and week sheet.
// ---------------------------------------------------------------------------------------

test("dayMetrics and recoveryLines handle normal, unusual, unknown and partial readings", () => {
  assert.equal(logic.dayMetrics(undefined), null);
  assert.equal(logic.dayMetrics({ m: {} }), null);
  const bad = logic.dayMetrics({ m: { r: [52, "bad", 46.2], h: [41, "bad", 58] } });
  assert.deepEqual(bad, {
    rhr: { label: "RHR", value: 52, status: "bad", cell: "52↑",
           detail: "52 bpm ↑ elevated", base: "base 46.2" },
    hrv: { label: "HRV", value: 41, status: "bad", cell: "41↓",
           detail: "41 ms ↓ suppressed", base: "base 58.0" },
  });
  assert.deepEqual(logic.recoveryLines(bad), [
    "RHR: 52 bpm ↑ elevated (base 46.2)",
    "HRV: 41 ms ↓ suppressed (base 58.0)",
  ]);

  const ok = logic.dayMetrics({ m: { r: [46, "ok", 46.2], h: [63, "ok", 58] } });
  assert.equal(ok.rhr.cell, "46");
  assert.equal(ok.hrv.cell, "63");
  assert.deepEqual(logic.recoveryLines(ok), [
    "RHR: 46 bpm · normal (base 46.2)",
    "HRV: 63 ms · normal (base 58.0)",
  ]);

  const rhrOnly = logic.dayMetrics({ m: { r: [48] } });
  assert.equal(rhrOnly.rhr.status, "unknown");
  assert.equal(rhrOnly.rhr.cell, "48");
  assert.equal(rhrOnly.hrv, null);
  assert.deepEqual(logic.recoveryLines(rhrOnly), ["RHR: 48 bpm"]);

  const hrvOnly = logic.dayMetrics({ m: { h: [60, "ok", 58] } });
  assert.equal(hrvOnly.rhr, null);
  assert.equal(hrvOnly.hrv.cell, "60");
  assert.deepEqual(logic.recoveryLines(hrvOnly), ["HRV: 60 ms · normal (base 58.0)"]);

  const partialBase = logic.dayMetrics({ m: { r: [46, "ok", 46.2], h: [55] } });
  assert.deepEqual(logic.recoveryLines(partialBase), [
    "RHR: 46 bpm · normal (base 46.2)",
    "HRV: 55 ms",
  ]);
});

test("sheetFor opens a metrics-only day and keeps metrics alongside missing details", () => {
  const snap = {
    today: "2026-12-12", from: "2026-11-14", to: "2027-01-23",
    fit: ["2026-12-01", "2027-01-01"], goals: [], meso: [],
    days: {
      "2026-12-10": { x: [], m: { r: [52, "bad", 46.2], h: [41, "bad", 58] } },
      "2026-11-20": { x: [], m: { r: [46, "ok", 46.2] } },
    },
  };
  assert.deepEqual(logic.sheetFor(snap, "2026-12-10"), {
    parts: [],
    signals: [],
    metrics: logic.dayMetrics(snap.days["2026-12-10"]),
  });
  const far = logic.sheetFor(snap, "2026-11-20");
  assert.equal(far.missing.startsWith("This day's"), true);
  assert.deepEqual(far.metrics, logic.dayMetrics(snap.days["2026-11-20"]));
});

test("weekSheet reads sheet.metrics and handles legacy sheets without metrics", () => {
  const withMetrics = {
    ...ENDED,
    metrics: { "2026-11-30": { r: [51, "bad", 46.0], h: [44, "bad", 58.0] } },
  };
  const week = logic.weekSheet({ sheets: { "2026-11-30": withMetrics } }, "2026-11-30");
  assert.deepEqual(week.days[0].metrics,
                   logic.dayMetrics({ m: withMetrics.metrics["2026-11-30"] }));
  assert.equal(week.days[1].metrics, undefined);
  const legacy = logic.weekSheet({ sheets: { "2026-11-30": ENDED } }, "2026-11-30");
  assert.equal(legacy.days[0].metrics, undefined);
});

test("mesoOn resolves mesocycle colour, mo offset, and deload flag", () => {
  const snap = {
    mo: 2,
    meso: [
      { n: "Base 1", s: "2026-11-16", e: "2026-12-13", d: "2026-12-07" },
      { n: "Build 1", s: "2026-12-14", e: "2027-01-10" },
    ],
  };
  assert.equal(logic.mesoOn(snap, "2026-11-15"), null);
  assert.deepEqual(logic.mesoOn(snap, "2026-12-06"), {
    meso: snap.meso[0], index: 2, deload: false,
  });
  assert.deepEqual(logic.mesoOn(snap, "2026-12-07"), {
    meso: snap.meso[0], index: 2, deload: true,
  });
  assert.deepEqual(logic.mesoOn(snap, "2026-12-14"), {
    meso: snap.meso[1], index: 3, deload: false,
  });
});

test("fromIndex starts with no snapshot so unloaded days stay outside without did-not-fit", () => {
  const index = {
    v: 1, at: "2026-12-13T08:00", today: "2026-12-13",
    from: "2026-11-15", to: "2027-01-24", first: "2026-10", last: "2027-01",
    goal: null, goals: [], meso: [],
  };
  const data = logic.fromIndex(index);
  assert.equal(data.fromIndex, true);
  assert.deepEqual(data.days, {});
  assert.equal(logic.inWindow(data, "2026-12-13"), false);
  assert.equal(logic.isOutside(data, "2026-12-13"), true);
  assert.equal(logic.sheetFor(data, "2026-12-13"), null);

  const loaded = logic.withMonth(data, "2026-12", {
    weeks: {}, sheets: {},
    days: { "2026-12-13": { x: [{ i: "🏃", g: "ok" }], sheet: [["Planned", ["Easy run"]]] } },
  });
  assert.equal(logic.isOutside(loaded, "2026-12-13"), false);
  assert.deepEqual(logic.sheetFor(loaded, "2026-12-13").parts, [["Planned", ["Easy run"]]]);
});

test("parsePlace and findMonth read calendar place keys and ignore malformed values", () => {
  assert.deepEqual(
    logic.parsePlace("#mo=2026-11&t=list&sub=planned&d=2026-11-15&w=2026-11-09"),
    { mo: "2026-11", tab: "list", sub: "planned", day: "2026-11-15", week: "2026-11-09" },
  );
  assert.deepEqual(
    logic.parsePlace("#mo=2026-13&d=not-a-date&w=2026-02-31"),
    { mo: null, tab: "grid", sub: "done", day: null, week: null },
  );
  const months = logic.monthsBetween("2026-10-01", "2027-01-01");
  assert.equal(logic.findMonth(months, "2026-11"), 1);
  assert.equal(logic.findMonth(months, "2026-09"), -1);
});

test("rangePlacement clamps out-of-range months on both sides with the range note", () => {
  const months = logic.monthsBetween("2026-10-01", "2027-01-01");
  assert.deepEqual(logic.rangePlacement(months, null),
                   { index: -1, outOfRange: false, note: "" });
  assert.deepEqual(logic.rangePlacement(months, "2026-12"),
                   { index: 2, outOfRange: false, note: "" });
  assert.deepEqual(logic.rangePlacement(months, "2026-08"), {
    index: 0, outOfRange: true, note: "The calendar holds October 2026 to January 2027.",
  });
  assert.deepEqual(logic.rangePlacement(months, "2027-04"), {
    index: 3, outOfRange: true, note: "The calendar holds October 2026 to January 2027.",
  });
});
