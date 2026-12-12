// The "Goals & plan" page's pure logic (DESIGN_calendar_miniapp.md §3.7): the mesocycles and
// goals in date order around a "Today" line, and what a tapped row opens. The snapshot is
// read like the calendar's, and the plan file from the bucket replaces it when it arrives
// (DESIGN_miniapp_storage.md §7.2). No DOM here, so `node --test` runs it.
import { deloadDates, deloadOn, shortDay } from "./calendar_logic.js?v=dev";

export function wantedMeso(hash) {
  // Mesocycle start date carried after `#m=`, as YYYY-MM-DD; null when absent or malformed
  // (DESIGN_calendar_clickable_meso.md §4.2).
  const meso = new URLSearchParams((hash || "").replace(/^#/, "")).get("m");
  if (!meso || !/^\d{4}-\d{2}-\d{2}$/.test(meso)) {
    return null;
  }
  return meso;
}

// Stored aim -> display words (DESIGN_strength_season.md §6).
const AIM_WORDS = new Map([
  ["build", "builds"],
  ["hold", "holds"],
  ["hold_legs", "holds in the legs, builds elsewhere"],
  ["taper", "tapers"],
]);

export function planRows(snapshot) {
  const offset = snapshot.mo || 0;
  const rows = [];
  (snapshot.meso || []).forEach((meso, index) => {
    rows.push({ kind: "meso", date: meso.s, index, name: meso.n,
                span: `${shortDay(meso.s)} – ${shortDay(meso.e)}`, summary: meso.m || "",
                long: meso.f || "", aim: AIM_WORDS.get(meso.a) || "",
                done: meso.e < snapshot.today });
    // Pushed right after its mesocycle, so the stable sort below keeps it there when the
    // deload starts on the mesocycle's first day (DESIGN_deload_weeks.md §11.1).
    if (meso.d) {
      rows.push({ kind: "deload", date: meso.d, text: `🔋 Deload · ${deloadDates(meso)}`,
                  done: meso.e < snapshot.today });
    }
  });
  (snapshot.goals || []).forEach((goal) => {
    const calledOff = Boolean(goal.c);
    rows.push({ kind: "goal", date: goal.d, text: goal.t, description: goal.x || "",
                strategy: goal.s || "", done: Boolean(goal.k) || calledOff, calledOff });
  });
  rows.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  // Today goes after every row that starts on or before it.
  let at = rows.findIndex((row) => row.date > snapshot.today);
  if (at === -1) {
    at = rows.length;
  }
  rows.splice(at, 0, { kind: "today", date: snapshot.today });
  // The rail beside each row: the mesocycle running on its date in that mesocycle's colour,
  // faded once it has ended, and dashed when the row's date falls inside its deload. A goal
  // or today inside a mesocycle keeps its colour.
  const mesos = snapshot.meso || [];
  for (const row of rows) {
    let index = row.index;
    if (row.kind !== "meso") {
      index = mesos.findIndex((meso) => meso.s <= row.date && row.date <= meso.e);
    }
    if (index === -1) {
      continue;
    }
    row.rail = { index: offset + index, done: mesos[index].e < snapshot.today,
                 deload: Boolean(deloadOn(snapshot, row.date)) };
  }
  return rows;
}

export function rowSheet(row) {
  // What a tapped row opens: a mesocycle's dates, summary and focus Markdown (storage §7.2);
  // a goal's line, description and macrocycle strategy Markdown
  // (§3.7, DESIGN_keep_past_plans.md §4.2, DESIGN_plan_markdown.md §4.3).
  if (row.kind === "meso") {
    return { title: row.name, lines: [row.span, row.summary].filter(Boolean),
             markdown: row.long || "", markdownHeading: "" };
  }
  let title = "🎯 Goal";
  if (row.calledOff) {
    title = "🚫 Goal called off";
  } else if (row.done) {
    title = "✅ Goal reached";
  }
  return { title, lines: [row.text, row.description].filter(Boolean),
           markdown: row.strategy || "", markdownHeading: "Plan strategy" };
}
