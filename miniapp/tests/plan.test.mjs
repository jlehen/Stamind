// The "Goals & plan" page's logic (DESIGN_calendar_miniapp.md §3.7).
// Run from the repository root: node --test miniapp/tests/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";

import * as logic from "../plan_logic.js";

// It is Wednesday 30 September. The build mesocycle is behind, the base one is running, and
// the 10k in October is done while the Sylvesterlauf is ahead.
const SNAPSHOT = {
  v: 1, at: "2026-09-30T07:02", today: "2026-09-30",
  meso: [
    { n: "Build", s: "2026-09-01", e: "2026-09-28" },
    { n: "Aerobic base", s: "2026-09-29", e: "2026-10-25",
      m: "Rebuild the aerobic base and start sprint intervals." },
  ],
  goals: [
    { t: "🏃 Autumn 10k — on Sun Sep 27 (passed)", d: "2026-09-27", k: 1 },
    { t: "🏃 Sylvesterlauf — on Sun Dec 13 (in 11 weeks)", d: "2026-12-13",
      x: "Run under 50 minutes." },
  ],
};

test("mesocycles and goals run in date order around today", () => {
  const rows = logic.planRows(SNAPSHOT);
  assert.deepEqual(rows.map((row) => row.kind), ["meso", "goal", "meso", "today", "goal"]);
  assert.equal(rows[0].span, "1 Sep – 28 Sep");
  // Build ended on the 28th, so it is greyed like the reached goal; base is still running.
  assert.equal(rows[0].done, true);
  assert.equal(rows[2].done, false);
  assert.equal(rows[1].done, true);
  assert.equal(rows[4].done, false);
});

test("the rail keeps a mesocycle's colour through a goal or today inside its dates", () => {
  const rows = logic.planRows(SNAPSHOT);
  // Build: its own stretch, ended. Today falls in the base mesocycle, still running.
  assert.deepEqual(rows[0].rail, { index: 0, done: true, deload: false });
  assert.deepEqual(rows[3].rail, { index: 1, done: false, deload: false });
  // The 10k on 27 September fell in Build. The Sylvesterlauf is past every mesocycle.
  assert.deepEqual(rows[1].rail, { index: 0, done: true, deload: false });
  assert.equal(rows[4].rail, undefined);
});

test("a mesocycle opens its dates and its summary", () => {
  const [build, , base] = logic.planRows(SNAPSHOT);
  assert.deepEqual(logic.rowSheet(base), {
    title: "Aerobic base",
    lines: ["29 Sep – 25 Oct", "Rebuild the aerobic base and start sprint intervals."],
    markdown: "",
    markdownHeading: "",
  });
  assert.deepEqual(logic.rowSheet(build), {
    title: "Build",
    lines: ["1 Sep – 28 Sep"],
    markdown: "",
    markdownHeading: "",
  });
  assert.equal("why" in logic.rowSheet(base), false);
});

test("a goal opens its line, description, and Plan strategy heading", () => {
  const rows = logic.planRows(SNAPSHOT);
  assert.deepEqual(logic.rowSheet(rows[4]), {
    title: "🎯 Goal",
    lines: ["🏃 Sylvesterlauf — on Sun Dec 13 (in 11 weeks)", "Run under 50 minutes."],
    markdown: "",
    markdownHeading: "Plan strategy",
  });
  assert.equal(logic.rowSheet(rows[1]).title, "✅ Goal reached");
  assert.equal(logic.rowSheet(rows[1]).markdown, "");
  assert.equal(logic.rowSheet(rows[1]).markdownHeading, "Plan strategy");
});

test("from the plan file, mesocycles carry focus and goals carry strategy markdown", () => {
  const file = {
    ...SNAPSHOT,
    meso: SNAPSHOT.meso.map((meso) => ({ ...meso, f: "### Focus\n\nWhy it is." })),
    goals: [
      { ...SNAPSHOT.goals[0], s: "### Past plan\n\nReached it." },
      { ...SNAPSHOT.goals[1], s: "### Strategy\n\nBuild **aerobic** base." },
    ],
  };
  const rows = logic.planRows(file);
  const base = rows.find((r) => r.kind === "meso" && r.name === "Aerobic base");
  assert.deepEqual(logic.rowSheet(base), {
    title: "Aerobic base",
    lines: ["29 Sep – 25 Oct", "Rebuild the aerobic base and start sprint intervals."],
    markdown: "### Focus\n\nWhy it is.",
    markdownHeading: "",
  });
  const upcoming = rows[4];
  assert.deepEqual(logic.rowSheet(upcoming), {
    title: "🎯 Goal",
    lines: ["🏃 Sylvesterlauf — on Sun Dec 13 (in 11 weeks)", "Run under 50 minutes."],
    markdown: "### Strategy\n\nBuild **aerobic** base.",
    markdownHeading: "Plan strategy",
  });
  const reached = rows[1];
  assert.deepEqual(logic.rowSheet(reached), {
    title: "✅ Goal reached",
    lines: ["🏃 Autumn 10k — on Sun Sep 27 (passed)"],
    markdown: "### Past plan\n\nReached it.",
    markdownHeading: "Plan strategy",
  });
});

// Wednesday 4 November, inside the deload of a mesocycle from 19 October to 8 November.
const DELOAD_SNAPSHOT = {
  v: 1, at: "2026-11-04T07:02", today: "2026-11-04", goals: [],
  meso: [{ n: "Build", s: "2026-10-19", e: "2026-11-08", d: "2026-11-02" },
         { n: "Peak", s: "2026-11-09", e: "2026-11-29" }],
};

test("a deload is a row of its own, in date order, right after its mesocycle", () => {
  const rows = logic.planRows(DELOAD_SNAPSHOT);
  assert.deepEqual(rows.map((row) => row.kind), ["meso", "deload", "today", "meso"]);
  assert.equal(rows[1].text, "🔋 Deload · 2 Nov – 8 Nov");
  assert.equal(rows[1].done, false);
});

test("a row dated inside the deload has its rail dashed", () => {
  const rows = logic.planRows(DELOAD_SNAPSHOT);
  assert.deepEqual(rows.map((row) => row.rail.deload), [false, true, true, false]);
  assert.equal(rows[1].rail.index, 0);
});

test("a deload on its mesocycle's first day still comes after the mesocycle", () => {
  const rows = logic.planRows({
    today: "2026-10-01", goals: [{ t: "🎯 Test", d: "2026-11-02" }],
    meso: [{ n: "Recovery", s: "2026-11-02", e: "2026-11-08", d: "2026-11-02" }],
  });
  assert.deepEqual(rows.map((row) => row.kind), ["today", "meso", "deload", "goal"]);
});

test("a mesocycle maps its strength aim to words and omits unknown ones", () => {
  const aims = [
    ["build", "builds"],
    ["hold", "holds"],
    ["hold_legs", "holds in the legs, builds elsewhere"],
    ["taper", "tapers"],
    [undefined, ""],
    ["maintain", ""],
    ["toString", ""],
  ];
  for (const [stored, words] of aims) {
    const meso = { ...SNAPSHOT.meso[0] };
    if (stored !== undefined) {
      meso.a = stored;
    }
    const rows = logic.planRows({ ...SNAPSHOT, meso: [meso] });
    assert.equal(rows[0].aim, words, `stored=${String(stored)}`);
  }
});

test("mo offsets every rail colour slot so window and plan-file rails match", () => {
  const rows = logic.planRows({ ...SNAPSHOT, mo: 3 });
  assert.equal(rows[0].rail.index, 3);
  assert.equal(rows[1].rail.index, 3);
  assert.equal(rows[2].rail.index, 4);
  assert.equal(rows[3].rail.index, 4);
});

test("a called-off goal sits faded on its last mesocycle's rail with its own sheet title", () => {
  const snap = {
    v: 1, at: "2026-12-12T07:00", today: "2026-12-12",
    meso: [
      { n: "Peak", s: "2026-11-30", e: "2026-12-08" },
      { n: "Ski Base", s: "2026-12-09", e: "2027-01-10" },
    ],
    goals: [
      { t: "🚴 Alpe du Zwift — Tue Dec 8 (called off)", d: "2026-12-08", c: 1,
        x: "Sub 60 min.", s: "### Climb plan\n\nSteady threshold blocks." },
      { t: "🎿 Final ski — on Fri Apr 9 (in 17 weeks)", d: "2027-04-09" },
    ],
  };
  const rows = logic.planRows(snap);
  assert.deepEqual(rows.map((row) => row.kind), ["meso", "goal", "meso", "today", "goal"]);
  const calledOff = rows[1];
  assert.equal(calledOff.calledOff, true);
  assert.equal(calledOff.done, true);
  assert.deepEqual(calledOff.rail, { index: 0, done: true, deload: false });
  assert.deepEqual(logic.rowSheet(calledOff), {
    title: "🚫 Goal called off",
    lines: ["🚴 Alpe du Zwift — Tue Dec 8 (called off)", "Sub 60 min."],
    markdown: "### Climb plan\n\nSteady threshold blocks.",
    markdownHeading: "Plan strategy",
  });
  // Upcoming goal without a plan still returns empty markdown and is not called off.
  assert.equal(rows[4].calledOff, false);
  assert.equal(logic.rowSheet(rows[4]).markdown, "");
});

test("wantedMeso reads a valid m=YYYY-MM-DD and rejects missing or malformed values", () => {
  assert.equal(logic.wantedMeso("#m=2026-12-09&k=abc&b=bucket&f=123"), "2026-12-09");
  assert.equal(
    logic.wantedMeso("#tgWebAppData=foo&m=2026-12-09&k=abc&tgWebAppVersion=8.0"),
    "2026-12-09",
  );
  assert.equal(logic.wantedMeso("#c=abc&k=abc&b=bucket&f=123"), null);
  assert.equal(logic.wantedMeso(""), null);
  assert.equal(logic.wantedMeso(null), null);
  assert.equal(logic.wantedMeso("#m=2026-12-9"), null);
  assert.equal(logic.wantedMeso("#m=not-a-date"), null);
});

test("wantedGoal reads goal=YYYY-MM-DD and rejects malformed dates", () => {
  assert.equal(logic.wantedGoal("#goal=2026-12-13&k=a&b=b&f=1"), "2026-12-13");
  assert.equal(logic.wantedGoal("#goal=2026-02-31"), null);
  assert.equal(logic.wantedGoal("#m=2026-12-09"), null);
});

test("sheetLinks gates calendar range (+42d), running mesocycle, ended record and called-off",
     () => {
  const today = "2026-12-13"; // +42d = 2027-01-24 -> last month is 2027-01
  const rows = logic.planRows({
    today,
    meso: [
      { n: "Past", s: "2026-10-05", e: "2026-11-01" },
      { n: "Running", s: "2026-11-23", e: "2026-12-27" },
      { n: "Near", s: "2027-01-04", e: "2027-01-31" },
      { n: "Far", s: "2027-02-01", e: "2027-03-07" },
    ],
    goals: [
      { t: "Called off", d: "2026-12-20", c: 1 },
      { t: "In range", d: "2027-01-29" },
      { t: "Too far", d: "2027-02-05" },
    ],
  });
  const byName = (name) => rows.find((r) => r.kind === "meso" && r.name === name);
  const byText = (text) => rows.find((r) => r.kind === "goal" && r.text === text);

  assert.deepEqual(logic.sheetLinks(byName("Past"), today), [
    { label: "🗓 Open in Calendar", page: "calendar.html", params: { mo: "2026-10" } },
    { label: "📈 Its record", page: "progress.html", params: { t: "mesocycles", m: "2026-10-05" } },
  ]);
  // Running mesocycle opens today's month and has no record yet (choice 25).
  assert.deepEqual(logic.sheetLinks(byName("Running"), today), [
    { label: "🗓 Open in Calendar", page: "calendar.html", params: { mo: "2026-12" } },
  ]);
  assert.deepEqual(logic.sheetLinks(byName("Near"), today), [
    { label: "🗓 Open in Calendar", page: "calendar.html", params: { mo: "2027-01" } },
  ]);
  // Past today + 42d hides the calendar link (choice 26).
  assert.deepEqual(logic.sheetLinks(byName("Far"), today), []);

  assert.deepEqual(logic.sheetLinks(byText("Called off"), today), []);
  assert.deepEqual(logic.sheetLinks(byText("In range"), today), [
    { label: "🗓 Open the day", page: "calendar.html", params: { d: "2027-01-29" } },
  ]);
  assert.deepEqual(logic.sheetLinks(byText("Too far"), today), []);
});

test("sheetLinks uses plan.last when present and hides targets past it", () => {
  const today = "2026-12-13";
  const rows = logic.planRows({
    today,
    meso: [
      { n: "Spring", s: "2027-03-01", e: "2027-04-09" },
      { n: "Beyond", s: "2027-05-01", e: "2027-06-01" },
    ],
    goals: [
      { t: "April race", d: "2027-04-09" },
      { t: "June race", d: "2027-06-01" },
    ],
  });
  const byName = (name) => rows.find((r) => r.kind === "meso" && r.name === name);
  const byText = (text) => rows.find((r) => r.kind === "goal" && r.text === text);

  assert.deepEqual(logic.sheetLinks(byName("Spring"), today, "2027-04"), [
    { label: "🗓 Open in Calendar", page: "calendar.html", params: { mo: "2027-03" } },
  ]);
  assert.deepEqual(logic.sheetLinks(byName("Beyond"), today, "2027-04"), []);
  assert.deepEqual(logic.sheetLinks(byText("April race"), today, "2027-04"), [
    { label: "🗓 Open the day", page: "calendar.html", params: { d: "2027-04-09" } },
  ]);
  assert.deepEqual(logic.sheetLinks(byText("June race"), today, "2027-04"), []);
});
