// Pure logic tests for the Calendar page's List tab (DESIGN_calendar_list_view.md §9).
// Run from the repository root: node --test miniapp/tests/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";

import { AS_ASKED, END_NOTE, FAILED, LOADED, LOADING } from "../calendar_logic.js";
import * as list from "../calendar_list_logic.js";
import { renderList } from "../calendar_list.js";

const DEC = { year: 2026, month: 11 };
const NOV = { year: 2026, month: 10 };
const JAN = { year: 2027, month: 0 };

function baseSnapshot(overrides = {}) {
  return {
    v: 1,
    today: "2026-12-15",
    from: "2026-11-17",
    to: "2027-01-26",
    goals: [],
    meso: [],
    loaded: { "2026-11": LOADED, "2026-12": LOADED, "2027-01": LOADED },
    sheets: {},
    days: {},
    ...overrides,
  };
}

test("splitMonthDays splits past, current, future, cross-month, and unloaded months", () => {
  const snap = baseSnapshot({
    sheets: {
      // Week crossing Nov -> Dec: Nov gets 30 Nov only, Dec gets 1 Dec and 2 Dec.
      "2026-11-30": {
        days: [
          ["2026-11-30", [{ i: "🛌", t: "Rest day", w: "As asked", g: "ok", rest: 1 }]],
          ["2026-12-01", [{ i: "🚴", t: "Endurance ride", w: "As asked", g: "ok" }]],
          ["2026-12-02", [{ i: "🏋️", t: "Strength", w: "Fewer sets", g: "less" }]],
        ],
      },
      "2026-11-23": {
        days: [
          ["2026-11-25", [{ i: "🏃", t: "Easy run", w: "As asked", g: "ok" }]],
        ],
      },
      "2026-12-14": {
        days: [
          ["2026-12-14", [{ i: "🏋️", t: "Legs", w: "As asked", g: "ok" }]],
        ],
      },
    },
    days: {
      // Constraint-only / blank days must not appear.
      "2026-12-03": { x: [], u: [], c: 1 },
      "2026-12-18": { x: [], u: [], c: 1 },
      // Today (single-session day before training).
      "2026-12-15": {
        ahead: [{ i: "🚴", t: "Tempo ride", g: "ahead", n: "75 min", sub: "3 × 12 min" }],
      },
      "2026-12-16": {
        ahead: [{ i: "🛌", t: "Rest day", g: "ahead", rest: 1 }],
      },
      "2027-01-04": { ahead: [{ i: "🏃", t: "Long run", g: "ahead", n: "90 min" }] },
      "2027-01-02": { ahead: [{ i: "🚴", t: "Easy ride", g: "ahead", n: "60 min" }] },
    },
  });

  // Past month: Done newest-first, only November days from the cross-month week, Planned empty.
  assert.deepEqual(list.splitMonthDays(snap, NOV), {
    done: ["2026-11-30", "2026-11-25"],
    planned: [],
  });

  // Current month before today's session: Done newest-first, Planned chronological from today.
  assert.deepEqual(list.splitMonthDays(snap, DEC), {
    done: ["2026-12-14", "2026-12-02", "2026-12-01"],
    planned: ["2026-12-15", "2026-12-16"],
  });

  // Future month: Done empty, Planned chronological.
  assert.deepEqual(list.splitMonthDays(snap, JAN), {
    done: [],
    planned: ["2027-01-02", "2027-01-04"],
  });

  // Unloaded, loading, or failed month returns empty lists.
  const notReady = baseSnapshot({
    loaded: { "2026-11": LOADING, "2026-12": FAILED },
    sheets: snap.sheets,
    days: snap.days,
  });
  assert.deepEqual(list.splitMonthDays(notReady, NOV), { done: [], planned: [] });
  assert.deepEqual(list.splitMonthDays(notReady, DEC), { done: [], planned: [] });
  assert.deepEqual(list.splitMonthDays(notReady, JAN), { done: [], planned: [] });
});

test("splitMonthDays handles single-session after training and two-session split today", () => {
  // Single-session day after training: moves from Planned to Done.
  const afterSingle = baseSnapshot({
    sheets: {
      "2026-12-14": {
        days: [
          ["2026-12-14", [{ i: "🏋️", t: "Legs", w: "As asked", g: "ok" }]],
          ["2026-12-15", [{ i: "🚴", t: "Tempo ride", w: "As asked", g: "ok" }]],
        ],
      },
    },
    days: {
      "2026-12-16": { ahead: [{ i: "🛌", t: "Rest day", g: "ahead", rest: 1 }] },
    },
  });
  assert.deepEqual(list.splitMonthDays(afterSingle, DEC), {
    done: ["2026-12-15", "2026-12-14"],
    planned: ["2026-12-16"],
  });

  // Two-session day (gym done, run still ahead): today appears on both tabs.
  const twoSessions = baseSnapshot({
    sheets: {
      "2026-12-14": {
        days: [
          ["2026-12-15", [{ i: "🏋️", t: "Gym", w: "As asked", g: "ok" }]],
        ],
      },
    },
    days: {
      "2026-12-15": { ahead: [{ i: "🏃", t: "Easy run", g: "ahead", n: "40 min" }] },
    },
  });
  assert.deepEqual(list.splitMonthDays(twoSessions, DEC), {
    done: ["2026-12-15"],
    planned: ["2026-12-15"],
  });
});

test("splitMonthDays goal rules: future goal, today before/after race, and past goal", () => {
  const goals = [
    { d: "2026-12-05", t: "Past 10k" },
    { d: "2026-12-15", t: "Today race" },
    { d: "2026-12-20", t: "Goal A" },
    { d: "2026-12-20", t: "Goal B" },
  ];
  // Before today's race is recorded: today's goal and future deduplicated goal appear on Planned;
  // past goal does not.
  const beforeRace = baseSnapshot({ goals });
  assert.deepEqual(list.splitMonthDays(beforeRace, DEC), {
    done: [],
    planned: ["2026-12-15", "2026-12-20"],
  });

  // Once today has a Done card (race finished), today moves off Planned without leaving a blank.
  const afterRace = baseSnapshot({
    goals,
    sheets: {
      "2026-12-14": {
        days: [["2026-12-15", [{ i: "🏃", t: "Race", w: "As asked", g: "ok" }]]],
      },
    },
  });
  assert.deepEqual(list.splitMonthDays(afterRace, DEC), {
    done: ["2026-12-15"],
    planned: ["2026-12-20"],
  });
});

test("listState handles 1st-of-month, step-to-past-and-back, empty, loading, failed, no-files",
  () => {
    const snap = baseSnapshot({
      today: "2027-01-01",
      loaded: { "2026-11": LOADED, "2026-12": LOADED, "2027-01": LOADED, "2027-02": LOADED },
      sheets: {
        "2026-11-02": { days: [["2026-11-02", [{ i: "🏃", t: "Run", w: "As asked", g: "ok" }]]] },
        "2026-12-14": { days: [["2026-12-14", [{ i: "🚴", t: "Ride", w: "As asked", g: "ok" }]]] },
      },
      days: {
        "2026-12-20": { ahead: [{ i: "🏃", t: "Run", g: "ahead", n: "40 min" }] },
        "2027-01-01": { ahead: [{ i: "🚴", t: "New year ride", g: "ahead", n: "60 min" }] },
      },
    });

    // 1st of the month before training (tapped = "done"): auto-selects Planned, disables Done.
    const jan1 = list.listState(snap, JAN, true, "done");
    assert.equal(jan1.sub, "planned");
    assert.equal(jan1.doneDisabled, true);
    assert.equal(jan1.plannedDisabled, false);
    assert.equal(jan1.note, "");

    // User tapped Planned, steps back to past month (only Done), then back to Dec (both):
    // Planned is restored automatically when back in a month that has Planned.
    const past = list.listState(snap, NOV, true, "planned");
    assert.equal(past.sub, "done");
    assert.equal(past.doneDisabled, false);
    assert.equal(past.plannedDisabled, true);

    const backToBoth = list.listState(snap, DEC, true, "planned");
    assert.equal(backToBoth.sub, "planned");
    assert.equal(backToBoth.doneDisabled, false);
    assert.equal(backToBoth.plannedDisabled, false);

    // Empty loaded month.
    const empty = list.listState(snap, { year: 2027, month: 1 }, true, "done");
    assert.deepEqual(empty, {
      sub: null, doneDisabled: true, plannedDisabled: true,
      note: "Nothing in February 2027 yet.", endNote: "", done: [], planned: [],
    });

    // Loading (`undefined` or `LOADING`): both sub-tabs enabled, last-tapped pressed, Loading….
    const unseen = list.listState(baseSnapshot({ loaded: {} }), DEC, true, "planned");
    assert.equal(unseen.sub, "planned");
    assert.equal(unseen.doneDisabled, false);
    assert.equal(unseen.plannedDisabled, false);
    assert.equal(unseen.note, "Loading…");
    assert.equal(unseen.endNote, "");

    const loading = list.listState(baseSnapshot({ loaded: { "2026-12": LOADING } }), DEC, true,
                                   "done");
    assert.equal(loading.sub, "done");
    assert.equal(loading.doneDisabled, false);
    assert.equal(loading.plannedDisabled, false);
    assert.equal(loading.note, "Loading…");
    assert.equal(loading.endNote, "");

    // Failed download -> Grid pointer, never "Nothing in ... yet."
    const failed = list.listState(baseSnapshot({ loaded: { "2026-12": FAILED } }), DEC, true,
                                  "done");
    assert.deepEqual(failed, {
      sub: null, doneDisabled: true, plannedDisabled: true,
      note: "This month could not be loaded. Switch to Grid for the days near today.",
      endNote: "", done: [], planned: [],
    });

    // No bucket files -> Grid pointer, both disabled.
    const noFiles = list.listState(snap, DEC, false, "done");
    assert.deepEqual(noFiles, {
      sub: null, doneDisabled: true, plannedDisabled: true,
      note: "Switch to Grid to see the days near today.",
      endNote: "", done: [], planned: [],
    });

    // End-of-schedule note shows on Planned when the month passes snapshot.end, never on Done.
    const ending = baseSnapshot({
      ...snap,
      end: "2027-01-18",
    });
    assert.equal(list.listState(ending, JAN, true, "planned").endNote, END_NOTE);
    assert.equal(list.listState(ending, JAN, true, "done").endNote, END_NOTE);
    assert.equal(list.listState(ending, DEC, true, "planned").endNote, "");
    assert.equal(list.listState(ending, DEC, true, "done").endNote, "");
    const endInDec = baseSnapshot({ ...snap, end: "2026-12-20" });
    assert.equal(list.listState(endInDec, DEC, true, "planned").endNote, END_NOTE);
    assert.equal(list.listState(endInDec, DEC, true, "done").endNote, "");
  });

test("monthSummary counts done/due and planned sessions while excluding rest and extra", () => {
  const doneDays = [
    { cards: [{ g: "ok" }, { g: "less" }] },
    { cards: [{ g: "more" }, { g: "miss" }] },
    // Rest kept, rest trained through, and extra activity are never due.
    { cards: [{ g: "ok", rest: 1 }] },
    { cards: [{ g: "more", rest: 1 }] },
    { cards: [{ g: "extra" }] },
  ];
  assert.equal(list.monthSummary(doneDays, "done"), "3/4 done");
  // Only rest and extra cards -> hidden (empty string).
  assert.equal(list.monthSummary(doneDays.slice(2), "done"), "");

  // Planned summary: singular, plural, and empty (rest days excluded).
  assert.equal(list.monthSummary([{ cards: [{ g: "ahead", rest: 1 }] }], "planned"), "");
  assert.equal(
    list.monthSummary([{ cards: [{ g: "ahead" }, { g: "ahead", rest: 1 }] }], "planned"),
    "1 session planned",
  );
  assert.equal(
    list.monthSummary([{ cards: [{ g: "ahead" }] }, { cards: [{ g: "ahead" }] }], "planned"),
    "2 sessions planned",
  );
});

test("cardModel builds labels, badges, goals, changes, compact rest, and gym/sets gating", () => {
  const gymLog = { s: { v: 2, r: 1, d: "2026-12-14", x: [] }, l: { v: 2, r: 1, x: [] } };
  const snap = baseSnapshot({
    goals: [{ d: "2026-12-15", t: "🏃 Race day" }],
    sheets: {
      "2026-12-07": {
        days: [
          ["2026-12-08", [{ i: "🛌", t: "Rest day", w: "As asked", g: "ok", rest: 1 }]],
          ["2026-12-12", [{ i: "🛌", t: "Rest day", w: "Trained", g: "more", rest: 1,
                            m: ["Load 60"], sets: { h: "Logged sets", rows: ["pull up 3×8"] } }]],
          ["2026-12-13", [{ i: "🏃", t: "Bonus lift", w: "Extra", g: "extra",
                            sets: { h: "Logged sets", rows: ["squat 3×5"] } }]],
        ],
      },
      "2026-12-14": {
        days: [
          ["2026-12-14", [
            { i: "🏋️", t: "Legs", w: "As asked", g: "ok",
              sets: { h: "15 of 15 planned sets · 6 of 6 exercises", rows: [] } },
            { i: "🚴", t: "Easy spin", w: "As asked", g: "ok" },
          ]],
          ["2026-12-15", [
            { i: "🏋️", t: "Upper", w: "As asked", g: "ok",
              sets: { h: "0 of 0 planned sets · 0 of 0 exercises", rows: [] } },
          ]],
        ],
      },
    },
    days: {
      "2026-12-08": {
        c: 1, s: ["🤒", "📌"],
        changes: ["Easy ride: replaced by Rest Day"],
      },
      "2026-12-12": { gym: gymLog },
      "2026-12-13": { gym: gymLog },
      "2026-12-14": { gym: gymLog, changes: ["Legs: moved from Sun"] },
      "2026-12-15": {
        ahead: [{ i: "🚴", t: "Tempo ride", g: "ahead", n: "75 min", sub: "3 × 12 min" }],
        changes: ["Tempo ride: cut from 90 to 75 min"],
      },
      "2026-12-16": {
        ahead: [{ i: "🛌", t: "Rest day", g: "ahead", rest: 1 }],
      },
    },
  });

  // Compact kept rest day carries badges and change notes while staying compact.
  const restDone = list.cardModel(snap, "2026-12-08", "done");
  assert.equal(restDone.label, "Tue 8 Dec");
  assert.equal(restDone.isToday, false);
  assert.deepEqual(restDone.badges, ["🤒", "📌", "◆"]);
  assert.deepEqual(restDone.changes, ["Easy ride: replaced by Rest Day"]);
  assert.equal(restDone.compact, true);

  // Broken rest day ("Trained") is a full card, never compact, and never gets the gym button.
  const trained = list.cardModel(snap, "2026-12-12", "done");
  assert.equal(trained.compact, false);
  assert.equal(trained.items[0].showGym, false);
  assert.equal(trained.items[0].showSets, true);

  // Extra card never gets the gym button even when day.gym exists.
  const extra = list.cardModel(snap, "2026-12-13", "done");
  assert.equal(extra.label, "Sun 13 Dec");
  assert.equal(extra.items[0].showGym, false);
  assert.equal(extra.items[0].showSets, true);

  // Yesterday planned gym card with day.gym: gets gym button and shows sets even with empty rows,
  // while a ride on the same day never claims the gym button.
  const yest = list.cardModel(snap, "2026-12-14", "done");
  assert.equal(yest.label, "Yesterday · Mon 14 Dec");
  assert.equal(yest.items[0].showGym, true);
  assert.equal(yest.items[0].showSets, true);
  assert.equal(yest.items[1].showGym, false);
  assert.equal(yest.items[1].showSets, false);

  // Today Done card with empty rows and no day.gym: omits `<details>` toggle.
  const todayDone = list.cardModel(snap, "2026-12-15", "done");
  assert.equal(todayDone.label, "Today · Tue 15 Dec");
  assert.equal(todayDone.isToday, true);
  assert.equal(todayDone.items[0].showGym, false);
  assert.equal(todayDone.items[0].showSets, false);

  // Today Planned card fills `w` with "Still ahead today", includes goals and changes.
  const todayPlanned = list.cardModel(snap, "2026-12-15", "planned");
  assert.equal(todayPlanned.label, "Today · Tue 15 Dec");
  assert.equal(todayPlanned.isToday, true);
  assert.deepEqual(todayPlanned.goals, ["🏃 Race day"]);
  assert.deepEqual(todayPlanned.changes, ["Tempo ride: cut from 90 to 75 min"]);
  assert.equal(todayPlanned.cards[0].w, "Still ahead today");
  assert.equal(todayPlanned.compact, false);

  // Tomorrow Planned rest day fills `w` with "Planned" and renders compact.
  const tomorrow = list.cardModel(snap, "2026-12-16", "planned");
  assert.equal(tomorrow.label, "Tomorrow · Wed 16 Dec");
  assert.equal(tomorrow.cards[0].w, "Planned");
  assert.equal(tomorrow.compact, true);
});

test("cardModel and monthSummary handle Rest day beside a light Extra activity", () => {
  const snap = baseSnapshot({
    loaded: { "2026-12": LOADED },
    sheets: {
      "2026-12-07": {
        days: [
          ["2026-12-09", [
            { i: "🛌", t: "Rest day", w: "As asked", g: "ok", rest: 1 },
            { i: "🥾", t: "Zurich Walking", w: "Extra", g: "extra", n: "77 min · 4.1 km",
              m: ["Load 13"] },
          ]],
        ],
      },
    },
  });
  const model = list.cardModel(snap, "2026-12-09", "done");
  assert.equal(model.compact, false);
  assert.equal(model.items.length, 2);
  assert.deepEqual(model.items.map((item) => item.card.w), ["As asked", "Extra"]);
  assert.equal(list.monthSummary([model], "done"), "");
});

function fakeNode(tag, className = "", text) {
  const node = {
    tag,
    className,
    children: [],
    attrs: {},
    listeners: {},
    textContent: text !== undefined ? text : "",
    append(...items) {
      for (const item of items) {
        this.children.push(item);
      }
    },
    replaceChildren() {
      this.children = [];
    },
    setAttribute(name, value) {
      this.attrs[name] = value;
    },
    addEventListener(event, fn) {
      this.listeners[event] = fn;
    },
  };
  return node;
}

function collectText(node) {
  if (typeof node === "string") {
    return node;
  }
  if (!node.children.length) {
    return node.textContent;
  }
  return node.children.map(collectText).join("");
}

function findAll(node, pred, out = []) {
  if (typeof node === "string") {
    return out;
  }
  if (pred(node)) {
    out.push(node);
  }
  for (const child of node.children) {
    findAll(child, pred, out);
  }
  return out;
}

test("renderList renders notes, Done cards with chips/sets/gym/rest, and Planned cards", () => {
  const gymLog = { s: { v: 2, r: 7, d: "2026-12-14", x: [] }, l: { v: 2, r: 7, x: [] } };
  const snap = baseSnapshot({
    goals: [{ d: "2026-12-15", t: "🏃 Race day" }],
    sheets: {
      "2026-12-07": {
        days: [
          ["2026-12-12", [{ i: "🛌", t: "Rest day", w: "As asked", g: "ok", rest: 1 }]],
          ["2026-12-13", [{
            i: "🚴", t: "Long ride", w: "Longer", g: "more", b: [135, 120],
            n: "135 of 120 min · 58.1 km", m: ["↑ 610 m", "HR 131", "Load 142"],
          }]],
        ],
      },
      "2026-12-14": {
        days: [
          ["2026-12-14", [{
            i: "🏋️", t: "Legs", w: "As asked", g: "ok", b: [15, 15],
            n: "15 of 15 sets · 52 min",
            sets: { h: "15 of 15 planned sets · 6 of 6 exercises", rows: ["✅ Back Squat"] },
          }]],
        ],
      },
    },
    days: {
      "2026-12-12": { s: ["🤒"], changes: ["Ride: replaced by Rest Day"] },
      "2026-12-14": { gym: gymLog },
      "2026-12-15": {
        ahead: [{ i: "🚴", t: "Tempo Ride", g: "ahead", n: "75 min", sub: "3 × 12 min" }],
      },
      "2026-12-16": { ahead: [{ i: "🛌", t: "Rest day", g: "ahead", rest: 1 }] },
    },
  });

  const openedSheets = [];
  const openedGyms = [];
  const renderedCards = [];
  const deps = {
    element: fakeNode,
    openSheet: (iso) => openedSheets.push(iso),
    openGym: (log) => openedGyms.push(log),
    renderCard: (card, iso, monday) => {
      renderedCards.push({ card, iso, monday });
      return fakeNode("button", `card day-card g-${card.g}`, `${card.i} ${card.t} ${card.w}`);
    },
  };
  const box = fakeNode("main");

  // Note state renders note alone.
  const noFiles = list.listState(snap, DEC, false, "done");
  renderList(box, snap, noFiles, deps);
  assert.equal(box.children.length, 1);
  assert.equal(box.children[0].textContent, "Switch to Grid to see the days near today.");

  // Done state renders summary, AS_ASKED, day cards, chips, sets without ▾, gym btn, compact rest.
  const doneState = list.listState(snap, DEC, true, "done");
  renderList(box, snap, doneState, deps);
  assert.equal(findAll(box, (n) => n.className === "list-summary")[0].textContent, "2/2 done");
  assert.equal(findAll(box, (n) => n.className.includes("list-part"))[0].textContent, AS_ASKED);
  assert.deepEqual(renderedCards.map((c) => [c.iso, c.monday]),
                   [["2026-12-14", undefined], ["2026-12-13", undefined]]);
  assert.deepEqual(findAll(box, (n) => n.className === "list-chip").map((n) => n.textContent),
                   ["↑ 610 m", "HR 131", "Load 142"]);
  assert.deepEqual(findAll(box, (n) => n.className === "list-change").map((n) => n.textContent),
                   ["Ride: replaced by Rest Day"]);

  const [summary] = findAll(box, (n) => n.tag === "summary");
  assert.equal(summary.textContent, "15 of 15 planned sets · 6 of 6 exercises");
  assert.equal(summary.textContent.includes("▾"), false);
  const [gymBtn] = findAll(box, (n) => n.className.includes("list-gym-btn"));
  gymBtn.listeners.click();
  assert.deepEqual(openedGyms, [gymLog]);

  const [headBtn] = findAll(box, (n) => n.className === "list-day-head");
  headBtn.listeners.click();
  const [restBtn] = findAll(box, (n) => n.className === "list-rest");
  assert.equal(collectText(restBtn), "Sat 12 Dec 🤒 · 🛌 Rest day · As asked›");
  restBtn.listeners.click();
  assert.deepEqual(openedSheets, ["2026-12-14", "2026-12-12"]);

  // Planned state renders summary, no AS_ASKED heading, today highlight, and compact rest.
  renderedCards.length = 0;
  const plannedState = list.listState(snap, DEC, true, "planned");
  renderList(box, snap, plannedState, deps);
  assert.equal(findAll(box, (n) => n.className === "list-summary")[0].textContent,
               "1 session planned");
  assert.equal(findAll(box, (n) => n.className.includes("list-part")).length, 0);
  assert.equal(findAll(box, (n) => n.className.includes("list-today")).length, 1);
  assert.deepEqual(findAll(box, (n) => n.className === "list-goal").map((n) => n.textContent),
                   ["🏃 Race day"]);
  assert.equal(renderedCards[0].card.w, "Still ahead today");
  assert.equal(collectText(findAll(box, (n) => n.className === "list-rest")[0]),
               "Tomorrow · Wed 16 Dec · 🛌 Rest day · Planned›");
});

test("cardModel and renderList render mesocycle banners, bars, deload, RHR/HRV, and endNote",
  () => {
    const baseMeso = { n: "Base 1", s: "2026-11-16", e: "2026-12-13", d: "2026-12-07" };
    const buildMeso = { n: "Build 1", s: "2026-12-14", e: "2027-01-10" };
    const snap = baseSnapshot({
      mo: 1,
      end: "2026-12-20",
      meso: [baseMeso, buildMeso],
      sheets: {
        "2026-11-30": {
          days: [
            ["2026-12-01", [{ i: "🏃", t: "Easy run", w: "As asked", g: "ok" }]],
          ],
        },
        "2026-12-07": {
          days: [
            ["2026-12-12", [{ i: "🛌", t: "Rest day", w: "As asked", g: "ok", rest: 1 }]],
            ["2026-12-13", [{ i: "🚴", t: "Long ride", w: "As asked", g: "ok" }]],
          ],
        },
        "2026-12-14": {
          days: [
            ["2026-12-14", [{ i: "🏋️", t: "Legs", w: "As asked", g: "ok" }]],
          ],
        },
      },
      days: {
        "2026-12-12": { s: ["🤒"], m: { r: [54, "bad", 46.0], h: [34, "bad", 58.0] } },
        "2026-12-13": { m: { r: [48] } },
        "2026-12-14": { m: { r: [46, "ok", 46.0], h: [63, "ok", 58.0] } },
        "2026-12-15": {
          m: { r: [52, "bad", 46.0], h: [41, "bad", 58.0] },
          ahead: [{ i: "🚴", t: "Tempo Ride", g: "ahead", n: "75 min" }],
        },
        "2026-12-16": {
          ahead: [{ i: "🛌", t: "Rest day", g: "ahead", rest: 1 }],
        },
      },
    });

    // cardModel attaches meso (with mo offset and deload) and metrics on both Done and Planned.
    const deloadDay = list.cardModel(snap, "2026-12-13", "done");
    assert.deepEqual(deloadDay.meso, { meso: baseMeso, index: 1, deload: true });
    assert.equal(deloadDay.metrics.rhr.cell, "48");
    assert.equal(deloadDay.metrics.hrv, null);

    const todayPlanned = list.cardModel(snap, "2026-12-15", "planned");
    assert.deepEqual(todayPlanned.meso, { meso: buildMeso, index: 2, deload: false });
    assert.equal(todayPlanned.metrics.rhr.cell, "52↑");
    assert.equal(todayPlanned.metrics.hrv.cell, "41↓");

    const tomorrowPlanned = list.cardModel(snap, "2026-12-16", "planned");
    assert.equal(tomorrowPlanned.metrics, null);

    const openedMesos = [];
    const renderedMetrics = [];
    const deps = {
      element: fakeNode,
      openSheet: () => {},
      openGym: () => {},
      openMeso: (meso) => openedMesos.push(meso),
      renderCard: (card) => fakeNode("button", `card day-card g-${card.g}`, card.t),
      renderMetrics: (metrics) => {
        renderedMetrics.push(metrics);
        const text = [metrics.rhr, metrics.hrv].filter(Boolean)
          .map((item) => `${item.label} ${item.cell}`).join(" · ");
        return fakeNode("span", "day-head-metrics", text);
      },
    };
    const box = fakeNode("main");

    // Done tab: Build 1 banner (14 Dec), then Base 1 banner (13 Dec, 12 Dec, 1 Dec).
    const doneState = list.listState(snap, DEC, true, "done");
    renderList(box, snap, doneState, deps);

    const banners = findAll(box, (n) => n.className === "list-meso");
    assert.equal(banners.length, 2);
    assert.equal(banners[0].tag, "button");
    assert.deepEqual(
      banners.map((b) => b.children[0].className),
      ["swatch meso-2", "swatch meso-1"],
    );
    assert.equal(collectText(banners[0]), "Build 1 · 14 Dec – 10 Jan›");
    assert.equal(collectText(banners[1]), "Base 1 · 16 Nov – 13 Dec›");
    banners[0].listeners.click();
    assert.deepEqual(openedMesos, [buildMeso]);

    // Left bars: 14 Dec solid meso-2, 13 & 12 Dec dashed meso-1 deload, 1 Dec solid meso-1.
    const bars = findAll(box, (n) => n.className.includes("list-meso-bar"));
    assert.deepEqual(bars.map((b) => b.className), [
      "list-meso-bar meso-2",
      "list-meso-bar meso-1 deload",
      "list-meso-bar meso-1 deload",
      "list-meso-bar meso-1",
    ]);
    assert.equal(findAll(box, (n) => n.className === "list-deload").length, 2);

    // RHR/HRV passed to renderMetrics for regular headers (14, 13 Dec) and compact rest (12 Dec).
    const dayMains = findAll(box, (n) => n.className === "list-day-main");
    const dayMetrics = dayMains.flatMap(
      (m) => findAll(m, (n) => n.className === "day-head-metrics"),
    );
    assert.deepEqual(dayMetrics.map(collectText), ["RHR 46 · HRV 63", "RHR 48"]);
    const restTexts = findAll(box, (n) => n.className === "list-rest-text");
    const restMetrics = restTexts.flatMap(
      (r) => findAll(r, (n) => n.className === "day-head-metrics"),
    );
    assert.deepEqual(restMetrics.map(collectText), ["RHR 54↑ · HRV 34↓"]);
    assert.equal(renderedMetrics.length, 3);
    assert.equal(findAll(box, (n) => n.className === "end-note").length, 0);

    // Planned tab: Build 1 banner, Today's RHR/HRV readout, Tomorrow clean, and endNote.
    renderedMetrics.length = 0;
    const plannedState = list.listState(snap, DEC, true, "planned");
    renderList(box, snap, plannedState, deps);
    assert.equal(findAll(box, (n) => n.className === "list-meso").length, 1);
    assert.deepEqual(
      findAll(box, (n) => n.className === "day-head-metrics").map(collectText),
      ["RHR 52↑ · HRV 41↓"],
    );
    assert.equal(renderedMetrics.length, 1);
    assert.deepEqual(
      findAll(box, (n) => n.className === "end-note").map((n) => n.textContent),
      [END_NOTE],
    );

    // Day outside any mesocycle gets no banner and no left bar.
    const noMesoSnap = baseSnapshot({
      meso: [],
      sheets: {
        "2026-12-14": { days: [["2026-12-14", [{ i: "🏋️", t: "Legs", w: "As asked", g: "ok" }]]] },
      },
    });
    renderList(box, noMesoSnap, list.listState(noMesoSnap, DEC, true, "done"), deps);
    assert.equal(findAll(box, (n) => n.className === "list-meso").length, 0);
    assert.equal(findAll(box, (n) => n.className.includes("has-meso")).length, 0);
  });

  test("listState omits Switch to Grid hint when started from index file with no snapshot", () => {
    const snap = baseSnapshot({ fromIndex: true, loaded: { "2026-12": FAILED } });
    const state = list.listState(snap, DEC, true, "done");
    assert.equal(state.note, "This month could not be loaded.");
  });

  test("Planned list cards omit gym logger button even when day.gym_session is present", () => {
    const snap = baseSnapshot({
      days: {
        "2026-12-18": {
          ahead: [{ i: "🏋️", t: "Friday Strength", g: "ahead", n: "45 min" }],
          gym_session: { v: 2, r: 902, d: "2026-12-18", t: "Friday Strength", x: [] },
        },
      },
    });
    const model = list.cardModel(snap, "2026-12-18", "planned");
    assert.equal(model.items.length, 1);
    assert.equal(model.items[0].showGym, false);
    assert.equal(model.items[0].showSets, false);
    const box = fakeNode("main");
    renderList(box, snap, list.listState(snap, DEC, true, "planned"), {
      element: fakeNode,
      openSheet: () => {},
      openGym: () => {},
      openMeso: () => {},
      renderCard: (card) => fakeNode("button", `card day-card g-${card.g}`, card.t),
      renderMetrics: () => fakeNode("span"),
    });
    const buttons = findAll(box, (n) => n.tag === "button").map((n) => n.textContent);
    assert.equal(buttons.some((label) => label.includes("Open the gym logger")), false);
  });
