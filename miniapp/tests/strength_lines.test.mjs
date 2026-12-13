// The lifts as lines (DESIGN_strength_progress.md §3, §4): the Strength tab's switch and what
// the phone keeps of it, the span on entering and leaving the tab, a group's days and the order
// of the groups, and a lift's line; on the gym page, the 🕘 sheet's sections and Replace's filter
// and Done before.
// Run from the repository root: node --test miniapp/tests/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";

import * as lines from "../strength_lines.js";
import * as logic from "../logic.js";
import * as progress from "../progress_logic.js";

// The lifts file as `cli/render/strength_page.py` writes it, cut to four groups each way.
function lift(date, key, words, groups, sets, marks = [], extra = {}) {
  return { date, key, words, groups, sets, watch: false, marks, note: "", ...extra };
}
const SQUAT = { movement: ["squat"], muscle: ["GLUTES", "QUADS"] };
const PULLDOWN = { movement: ["pull_vertical"], muscle: ["LATS"] };
const FLYE = { movement: ["CHEST"], muscle: ["CHEST"] };
const FILE = {
  v: 1, at: "2026-12-09T08:00", today: "2026-12-09",
  lifts: [
    lift("2026-11-30", "SQUAT/BELT_SQUAT", "squat: belt squat", SQUAT, "1×6 @ 150",
         [["new", ""]]),
    lift("2026-11-30", "PULL_UP/LAT_PULLDOWN", "pull up: lat pulldown", PULLDOWN, "1×6 @ 120",
         [["new", ""]], { note: "elbow fine" }),
    lift("2026-12-04", "FLYE/ONE_ARM_CABLE_FLYE", "flye: one arm cable flye", FLYE,
         "3×5/side @ 30 (watch)", [], { watch: true }),
    lift("2026-12-07", "SQUAT/BELT_SQUAT", "squat: belt squat", SQUAT, "1×6 @ 140",
         [["▼ 10 kg", "down"], ["▼ 7% vol", "down"]]),
    lift("2026-12-07", "PULL_UP/LAT_PULLDOWN", "pull up: lat pulldown", PULLDOWN, "1×6 @ 120"),
  ],
  days: [
    { date: "2026-11-30", day: "Mon 30 Nov", light: false, note: "tired" },
    { date: "2026-12-04", day: "Fri 4 Dec", light: true, note: "" },
    { date: "2026-12-07", day: "Mon 7 Dec", light: false, note: "" },
  ],
  groups: {
    movement: [
      { id: "pull_vertical", name: "Vertical pull", icon: "💪", isolation: false },
      { id: "CHEST", name: "Chest", icon: "💪", isolation: true },
      { id: "squat", name: "Squat", icon: "🦵", isolation: false },
      { id: "other", name: "Other", icon: "", isolation: false },
    ],
    muscle: [
      { id: "CHEST", name: "Chest", icon: "💪", isolation: false },
      { id: "LATS", name: "Lats", icon: "💪", isolation: false },
      { id: "GLUTES", name: "Glutes", icon: "🦵", isolation: false },
      { id: "QUADS", name: "Quads", icon: "🦵", isolation: false },
      { id: "other", name: "Other", icon: "", isolation: false },
    ],
  },
};

test("the tab opens By date the first time, then on the choice the phone kept", () => {
  const first = lines.viewOf(null);
  assert.deepEqual(first, { by: "date", grouping: "movement",
                            open: { movement: [], muscle: [] } });
  const picked = lines.pickBy(first, "muscle");
  assert.deepEqual([picked.by, picked.grouping], ["muscle", "muscle"]);
  // By date is a Progress view only: the gym keeps the last of the other two (D8).
  const back = lines.pickBy(picked, "date");
  assert.deepEqual([back.by, back.grouping], ["date", "muscle"]);
  assert.deepEqual(lines.viewOf(JSON.parse(JSON.stringify(back))), back);
  // A damaged save opens as the first time.
  assert.deepEqual(lines.viewOf({ by: "weeks", open: "x" }), first);
});

test("groups left open are kept per grouping, several at once", () => {
  let view = lines.toggleOpen(lines.viewOf(null), "movement", "squat");
  view = lines.toggleOpen(view, "movement", "pull_vertical");
  view = lines.toggleOpen(view, "muscle", "LATS");
  assert.deepEqual(view.open, { movement: ["squat", "pull_vertical"], muscle: ["LATS"] });
  assert.deepEqual(lines.toggleOpen(view, "movement", "squat").open.movement, ["pull_vertical"]);
});

test("entering the Strength tab sets 4 weeks, leaving it 3 months, other tabs keep it", () => {
  assert.equal(progress.spanOnTab("fitness", "strength", "all"), "4w");
  assert.equal(progress.spanOnTab("strength", "weeks", "all"), "3m");
  assert.equal(progress.spanOnTab("weeks", "intensity", "all"), "all");
  assert.equal(progress.spanOnTab("strength", "strength", "all"), "all");
  // 4 weeks is this week and the three before it, from Monday.
  const progressFile = { today: "2026-12-09", days: [], mesocycles: [] };
  assert.equal(progress.strengthFrom(progressFile, "4w"), "2026-11-16");
  assert.equal(progress.strengthFrom(progressFile, "all"), null);
});

test("By date is the days newest first, each with its words, its note and its lifts", () => {
  const blocks = lines.dayBlocks(FILE, lines.liftsFrom(FILE, "2026-12-01"));
  assert.deepEqual(blocks.map((block) => [block.day, block.light, block.lifts.length]),
                   [["Mon 7 Dec", false, 2], ["Fri 4 Dec", true, 1]]);
  assert.equal(lines.dayBlocks(FILE, FILE.lifts)[2].note, "tired");
});

test("groups come most recently trained first, ties in the file's order", () => {
  const rows = lines.groupRows(FILE, "movement", FILE.lifts);
  assert.deepEqual(rows.map((row) => row.id), ["pull_vertical", "squat", "CHEST"]);
  assert.equal(rows[0].sub, "2 sessions, 1 exercise · last Mon 7 Dec");
  assert.equal(rows[2].sub, "isolation · 1 session, 1 exercise · last Fri 4 Dec");
  // A lift with two main muscles is under both.
  const muscles = lines.groupRows(FILE, "muscle", FILE.lifts);
  assert.deepEqual(muscles.map((row) => row.id), ["LATS", "GLUTES", "QUADS", "CHEST"]);
  assert.deepEqual(muscles[1].days.map((day) => day.lifts[0].key),
                   ["SQUAT/BELT_SQUAT", "SQUAT/BELT_SQUAT"]);
});

test("a lift's line: its words, its sets, its marks and its note", () => {
  assert.deepEqual(lines.liftLine(FILE.lifts[3]), {
    words: "[Squat] Belt squat", sets: "1×6 @ 140",
    marks: [{ text: "▼ 10 kg", way: "down" }, { text: "▼ 7% vol", way: "down" }], note: "",
  });
  assert.equal(lines.liftLine(FILE.lifts[2]).sets, "3×5/side @ 30 (watch)");
  // Done before draws no marks (choice 10).
  assert.deepEqual(lines.liftLine(FILE.lifts[3], false).marks, []);
  assert.equal(lines.liftLine(FILE.lifts[1]).note, "elbow fine");
  // A chain's movement whose bare name is shared keeps its category, as on the gym card.
  const chain = { ...FILE.lifts[0], words: "kettlebell swing → olympic lift: clean" };
  assert.equal(lines.liftLine(chain).words, "Kettlebell swing → [Olympic lift] Clean");
});

// ---------------------------------------------------------------------------------------
// The gym page (§4.2, §4.3).
// ---------------------------------------------------------------------------------------

// Catalog rows as `exercises.json` holds them, with their groups.
const CATALOG = [
  { k: "PULL_UP/LAT_PULLDOWN", w: "pull up: lat pulldown", p: "pull_vertical", g: "", b: false,
    mv: ["pull_vertical"], mu: ["LATS"] },
  { k: "PULL_UP/REVERSE_GRIP_PULLDOWN", w: "pull up: reverse grip pulldown", p: "pull_vertical",
    g: "", b: false, mv: ["pull_vertical"], mu: ["LATS", "BICEPS"] },
  { k: "PULL_UP/SINGLE_ARM_LAT_PULLDOWN", w: "pull up: single arm lat pulldown",
    p: "pull_vertical", g: "", b: false, mv: ["pull_vertical"], mu: ["LATS"] },
  { k: "CURL/BARBELL_CURL", w: "curl: barbell curl", p: "accessory", g: "", b: false,
    mv: ["BICEPS"], mu: ["BICEPS"] },
  { k: "ROW/SEATED_CABLE_ROW", w: "row: seated cable row", p: "pull_horizontal", g: "", b: false,
    mv: ["pull_horizontal"], mu: ["LATS", "TRAPS"] },
  { k: "BANDED_EXERCISES/FACE_PULL", w: "banded exercises: face pull", p: "", g: "", b: false,
    mv: ["other"], mu: ["other"] },
  { k: "SQUAT/BELT_SQUAT", w: "squat: belt squat", p: "squat", g: "", b: false,
    mv: ["squat"], mu: ["GLUTES", "QUADS"] },
];

test("Replace by movement keeps the card's pattern, by muscle any shared main muscle", () => {
  const byMovement = logic.replaceFilter(CATALOG, "PULL_UP/REVERSE_GRIP_PULLDOWN", "movement");
  assert.equal(byMovement.words, "pull vertical");
  assert.deepEqual(CATALOG.filter(byMovement.keep).map((row) => row.k),
                   ["PULL_UP/LAT_PULLDOWN", "PULL_UP/REVERSE_GRIP_PULLDOWN",
                    "PULL_UP/SINGLE_ARM_LAT_PULLDOWN"]);
  // D14: the lat pulldowns are there, the curl too, and the row through its lats.
  const byMuscle = logic.replaceFilter(CATALOG, "PULL_UP/REVERSE_GRIP_PULLDOWN", "muscle");
  assert.equal(byMuscle.words, "lats, biceps");
  assert.deepEqual(CATALOG.filter(byMuscle.keep).map((row) => row.k).slice(3),
                   ["CURL/BARBELL_CURL", "ROW/SEATED_CABLE_ROW"]);
  assert.equal(CATALOG.filter(byMuscle.keep).length, 5);
});

test("a card in Other keeps today's pattern filter, a chain has none", () => {
  // The face pull has no pattern either, so it has no filter, as today.
  assert.equal(logic.replaceFilter(CATALOG, "BANDED_EXERCISES/FACE_PULL", "muscle"), null);
  const other = [...CATALOG, { k: "X/Y", w: "x: y", p: "squat", mv: ["other"], mu: ["other"] }];
  assert.equal(logic.replaceFilter(other, "X/Y", "movement").words, "squat");
  assert.equal(logic.replaceFilter(CATALOG, "SQUAT/BELT_SQUAT>CURL/BARBELL_CURL", "muscle"), null);
  // A chain's groups are its movements' (§8).
  assert.deepEqual(logic.groupsOf(CATALOG, "SQUAT/BELT_SQUAT>CURL/BARBELL_CURL", "muscle"),
                   ["GLUTES", "QUADS", "BICEPS"]);
  assert.deepEqual(logic.groupsOf(CATALOG, "MOON/SQUAT", "movement"), ["other"]);
});

test("Done before lists the record's hits, the most recent first; the cap cuts the rest", () => {
  const last = lines.lastTimes(FILE);
  // The flye was named by the watch alone: not on the record.
  assert.deepEqual([...last.keys()], ["SQUAT/BELT_SQUAT", "PULL_UP/LAT_PULLDOWN"]);
  assert.equal(last.get("SQUAT/BELT_SQUAT").date, "2026-12-07");
  const filter = logic.replaceFilter(CATALOG, "PULL_UP/REVERSE_GRIP_PULLDOWN", "muscle");
  const hits = logic.searchExercises(CATALOG, "", filter);
  const { done, rest } = lines.doneFirst(hits, last, 3);
  assert.deepEqual(done.map((row) => row.k), ["PULL_UP/LAT_PULLDOWN"]);
  assert.equal(rest.length, 2);
  // Typed words narrow both parts.
  const typed = lines.doneFirst(logic.searchExercises(CATALOG, "curl", filter), last, 3);
  assert.deepEqual([typed.done.length, typed.rest.map((row) => row.k)],
                   [0, ["CURL/BARBELL_CURL"]]);
  assert.equal(lines.dayWords(FILE, "2026-12-07"), "Mon 7 Dec");
});

test("the 🕘 sheet: a section per group of the card, over the last 4 weeks", () => {
  assert.equal(lines.fourWeeksFrom("2026-12-09"), "2026-11-16");
  assert.equal(lines.fourWeeksFrom("2026-12-07"), "2026-11-16");
  // The belt squat is under Glutes and under Quads by muscle, each with both days.
  const both = lines.cardSections(FILE, ["GLUTES", "QUADS"], "muscle", "2026-11-16");
  assert.deepEqual(both.map((section) => [section.name, section.days.length]),
                   [["Glutes", 2], ["Quads", 2]]);
  assert.equal(lines.sectionLine(both[0]), "In Glutes.");
  // A card never done still has its group, with one line for it.
  const [only] = lines.cardSections(FILE, ["pull_vertical"], "movement", "2026-12-08");
  assert.equal(lines.sectionLine(only), "Nothing in Vertical pull in the last 4 weeks.");
});

test("dayElement renders plain <p> without onDayTap and tappable <button> with › when passed",
     () => {
  function fakeNode(tag) {
    const handlers = {};
    const attrs = {};
    return {
      tagName: tag.toUpperCase(),
      children: [],
      set textContent(v) { this.children = [String(v)]; },
      get textContent() {
        return this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join("");
      },
      setAttribute(k, v) { attrs[k] = v; },
      getAttribute(k) { return attrs[k]; },
      append(...nodes) { this.children.push(...nodes); },
      addEventListener(type, fn) { handlers[type] = fn; },
      click() { if (handlers.click) { handlers.click(); } },
    };
  }
  globalThis.document = { createElement: (tag) => fakeNode(tag) };
  try {
    const block = lines.dayBlocks(FILE, FILE.lifts)[1]; // Fri 4 Dec, light
    const plain = lines.dayElement(block, false);
    assert.equal(plain.children[0].tagName, "P");
    assert.equal(plain.children[0].textContent, "Fri 4 Dec · light");

    const tapped = [];
    const linked = lines.dayElement(block, false, (date) => tapped.push(date));
    assert.equal(linked.children[0].tagName, "BUTTON");
    assert.equal(linked.children[0].textContent, "Fri 4 Dec · light›");
    assert.equal(linked.children[0].children[1].getAttribute("aria-hidden"), "true");
    linked.children[0].click();
    assert.deepEqual(tapped, ["2026-12-04"]);
  } finally {
    delete globalThis.document;
  }
});
