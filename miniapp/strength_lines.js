// The lifts as lines (DESIGN_strength_progress.md §3, §4): the Progress page's Strength tab, a
// gym card's 🕘 sheet and Replace's Done before draw a lift with this one module, so a line
// looks the same in all three. It reads the lifts file (§8) and counts days and lifts; every
// word comes from the file. The pure functions come first, then the DOM, which only a page
// calls, so `node --test` imports this file.
import { isoDay, parseDay } from "./calendar_logic.js?v=dev";
import { element } from "./dom.js?v=dev";
import { shown } from "./logic.js?v=dev";

export const GROUPINGS = ["movement", "muscle"];
export const BYS = [
  { key: "date", label: "By date" },
  { key: "movement", label: "By movement" },
  { key: "muscle", label: "By muscle" },
];
// The grey line under the switch: what the view groups by (§4.1).
export const VIEW_LINES = {
  date: "Every strength day, newest first.",
  movement: "Each lift under its movement pattern; isolation work under its main muscles.",
  muscle: "Each lift under every one of its main muscles.",
};
export const NO_LIFTS = "No lifts on record yet. They appear the morning after a gym session.";
export const NO_LIFTS_HERE = "No lifts in this span.";

// ---------------------------------------------------------------------------------------
// What the phone keeps (§4.1, §4.2): the grouping picked, the last of By movement and By muscle,
// which the gym page uses, and the groups left open under each.
// ---------------------------------------------------------------------------------------

export function viewOf(saved) {
  const view = saved && typeof saved === "object" ? saved : {};
  const open = view.open && typeof view.open === "object" ? view.open : {};
  return {
    by: BYS.some((one) => one.key === view.by) ? view.by : "date",
    grouping: GROUPINGS.includes(view.grouping) ? view.grouping : "movement",
    open: Object.fromEntries(GROUPINGS.map((by) => [by, Array.isArray(open[by]) ? open[by] : []])),
  };
}

export function pickBy(view, by) {
  return { ...view, by, grouping: GROUPINGS.includes(by) ? by : view.grouping };
}

export function toggleOpen(view, by, id) {
  const now = view.open[by];
  const open = now.includes(id) ? now.filter((one) => one !== id) : [...now, id];
  return { ...view, open: { ...view.open, [by]: open } };
}

// ---------------------------------------------------------------------------------------
// The lifts, by day and by group.
// ---------------------------------------------------------------------------------------

export function liftsFrom(file, from) {
  // The lifts on or after `from`; every lift for null.
  return file.lifts.filter((lift) => !from || lift.date >= from);
}

function plural(count, word) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

export function dayBlocks(file, lifts) {
  // The days of `lifts`, newest first, each with its words, whether it was light, its session
  // note and its lifts in the order they were done (§3.1).
  const days = new Map(file.days.map((day) => [day.date, day]));
  const byDate = new Map();
  for (const lift of lifts) {
    if (!byDate.has(lift.date)) {
      byDate.set(lift.date, []);
    }
    byDate.get(lift.date).push(lift);
  }
  return [...byDate.keys()].sort().reverse().map((date) => {
    const day = days.get(date) || { day: date, light: false, note: "" };
    return { date, day: day.day, light: day.light, note: day.note, lifts: byDate.get(date) };
  });
}

export function groupRows(file, by, lifts) {
  // The groups of the grouping `by` that hold a lift of `lifts`: the most recently trained
  // first, ties in the file's fixed order (§3.4, D22). Each has its row's line and its days.
  const rows = file.groups[by].map((group) => {
    const held = lifts.filter((lift) => lift.groups[by].includes(group.id));
    return { ...group, held };
  }).filter((row) => row.held.length);
  const found = rows.map((row) => {
    const days = dayBlocks(file, row.held);
    const exercises = new Set(row.held.map((lift) => lift.key)).size;
    const sub = `${row.isolation ? "isolation · " : ""}${plural(days.length, "session")}, `
      + `${plural(exercises, "exercise")} · last ${days[0].day}`;
    return { id: row.id, name: row.name, icon: row.icon, sub, days };
  });
  // The sort is stable, so groups last trained the same day stay in the file's order.
  found.sort((a, b) => b.days[0].date.localeCompare(a.days[0].date));
  return found;
}

export function liftLine(lift, marks = true) {
  // A lift as one line: its words, each movement of a chain as the gym card prints it; its
  // sets as the file words them, "(watch)" included; its marks (none for Done before, choice
  // 10); and its card note under it. No region icon (D24).
  return {
    words: lift.words.split(" → ").map(shown).join(" → "),
    sets: lift.sets,
    marks: marks ? lift.marks.map(([text, way]) => ({ text, way })) : [],
    note: lift.note,
  };
}

// ---------------------------------------------------------------------------------------
// The gym page (§4.2, §4.3): a card's 🕘 sheet, and Replace's Done before.
// ---------------------------------------------------------------------------------------

export function fourWeeksFrom(today) {
  // The 🕘 sheet's span: this week and the three before it, from Monday, as the Strength tab's
  // 4 weeks (§3, D16).
  const date = parseDay(today);
  date.setDate(date.getDate() - ((date.getDay() + 6) % 7) - 21);
  return isoDay(date);
}

export function cardSections(file, groups, grouping, from) {
  // A section per group of the card, in the file's fixed order, each with its days since
  // `from`; a group the file lacks is left out.
  return file.groups[grouping].filter((group) => groups.includes(group.id)).map((group) => {
    const held = liftsFrom(file, from).filter((lift) => lift.groups[grouping].includes(group.id));
    return { ...group, days: dayBlocks(file, held) };
  });
}

export function sectionLine(section) {
  // What heads a section: "In Vertical pull.", or the whole of an empty one (§8).
  if (!section.days.length) {
    return `Nothing in ${section.name} in the last 4 weeks.`;
  }
  return `In ${section.name}.`;
}

export function lastTimes(file) {
  // Each exercise's last lift on record over the whole record; a name only the watch guessed is
  // not on it (§4.3, D11).
  const last = new Map();
  for (const lift of file.lifts) {
    if (!lift.watch) {
      last.set(lift.key, lift);
    }
  }
  return last;
}

export function doneFirst(hits, last, limit) {
  // Replace's two parts (§4.3): Done before, the hits on the record, the most recently done
  // first; then Not done yet in the search's order, cut so the list holds `limit` rows unless
  // Done before alone holds more.
  const done = hits.filter((row) => last.has(row.k))
    .sort((a, b) => last.get(b.k).date.localeCompare(last.get(a.k).date));
  const rest = hits.filter((row) => !last.has(row.k));
  return { done, rest: rest.slice(0, Math.max(0, limit - done.length)) };
}

export function dayWords(file, date) {
  // "Mon 30 Nov", the file's words for a day.
  const day = file.days.find((one) => one.date === date);
  return day ? day.day : date;
}

// ---------------------------------------------------------------------------------------
// The DOM: a lift's line and a day's block, the same on both pages (strength_lines.css).
// ---------------------------------------------------------------------------------------

export function liftElement(lift, marks = true) {
  const line = liftLine(lift, marks);
  const box = element("div", "lift");
  const head = element("p", "lift-line");
  head.append(element("span", "lift-name", line.words), " ",
              element("span", "lift-sets", line.sets));
  for (const mark of line.marks) {
    // Orange more, blue less, grey new: always words with an arrow, never a colour alone (§5).
    head.append(" ", element("span", `lift-mark ${mark.way || "grey"}`, mark.text));
  }
  box.append(head);
  if (line.note) {
    box.append(element("p", "lift-note", line.note));
  }
  return box;
}

export function dayElement(block, sessionNote, onDayTap = null) {
  // A day's heading, "light" after a light one; its session note in By date only (choice 16).
  // Progress passes `onDayTap` so the heading links to the calendar with a trailing `›`; the
  // gym page's 🕘 sheet omits it (DESIGN_page_navigation.md §4).
  const box = element("section", "lift-day");
  let head;
  if (onDayTap) {
    head = element("button", "lift-day-head lift-day-link");
    head.type = "button";
    const text = element("span", "", block.day);
    if (block.light) {
      text.append(element("span", "lift-light", " · light"));
    }
    const chev = element("span", "list-chev", "›");
    chev.setAttribute("aria-hidden", "true");
    head.append(text, chev);
    head.addEventListener("click", () => onDayTap(block.date));
  } else {
    head = element("p", "lift-day-head", block.day);
    if (block.light) {
      head.append(element("span", "lift-light", " · light"));
    }
  }
  box.append(head);
  if (sessionNote && block.note) {
    box.append(element("p", "lift-note", block.note));
  }
  for (const lift of block.lifts) {
    box.append(liftElement(lift));
  }
  return box;
}
