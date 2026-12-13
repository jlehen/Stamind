// The Progress page's pure logic (DESIGN_progress_page.md §3): the spans, what the chart
// draws, the week lines and the record cards. Today is the file's, never the phone's, and
// every word is the one the file carries; the page formats only numbers (choice 9). No DOM
// here, so `node --test` runs it.
import {
  gradeLines, hashValue, isIsoDay, isoDay, parseDay, shortDay,
} from "./calendar_logic.js?v=dev";

// What the page says when it has nothing to show (§3).
export const COULD_NOT_LOAD =
  "Your progress could not be loaded. Close this page and tap again in a moment.";
export const NO_BUTTON = "Open this page from the bot's 📈 Progress button.";

// The line under the chart (§3.1).
export const CHART_NOTE = "Fitness: what your last six weeks of training built. Fatigue: what "
  + "your last week or so cost. Form: fitness minus fatigue; above zero you are fresh.";

export const TABS = [
  { key: "fitness", label: "Fitness" },
  { key: "weeks", label: "Weeks" },
  { key: "mesocycles", label: "Mesocycles" },
  { key: "intensity", label: "Intensity" },
  { key: "strength", label: "Strength" },
];

// Intensity's two grains, one at a time (D9).
export const GRAINS = [
  { key: "week", label: "By week" },
  { key: "meso", label: "By mesocycle" },
];
export const FIRST_GRAIN = "week";

// What Intensity says with no zone data, or a mark on a week needs (§3.4).
export const NO_ZONES = "No time in zone on record yet.";
export const MARKS = {
  "+": "Paler bars: what the plan prescribes",
  "!": "! trained, but the time was not recorded in these zones",
  "~": "~ planned in the other zones",
};

// The spans under the tabs (choice 1). `weeks` counts this week, as `sm progress -w` does.
export const SPANS = [
  { key: "4w", label: "4 weeks", weeks: 4 },
  { key: "3m", label: "3 months", weeks: 13 },
  { key: "plan", label: "This plan" },
  { key: "all", label: "Everything" },
];
export const FIRST_TAB = "fitness";
export const FIRST_SPAN = "3m";
// The Strength tab's own first span, the 🕘 sheet's and the terminal's
// (DESIGN_strength_progress.md §4.1, D21).
export const STRENGTH_SPAN = "4w";

export function spanOnTab(from, to, span) {
  // Entering the Strength tab sets 4 weeks and leaving it 3 months; a switch among the four
  // other tabs keeps the span picked (D21).
  if (to === "strength" && from !== "strength") {
    return STRENGTH_SPAN;
  }
  if (from === "strength" && to !== "strength") {
    return FIRST_SPAN;
  }
  return span;
}

// ---------------------------------------------------------------------------------------
// Dates and numbers.
// ---------------------------------------------------------------------------------------

export function shiftDay(iso, days) {
  const date = parseDay(iso);
  date.setDate(date.getDate() + days);
  return isoDay(date);
}

export function monday(iso) {
  return shiftDay(iso, -((parseDay(iso).getDay() + 6) % 7));
}

export function dayNumber(iso) {
  // Whole days since 1970, free of the phone's time zone.
  const [year, month, day] = iso.split("-").map(Number);
  return Date.UTC(year, month - 1, day) / 86400000;
}

export function hours(seconds) {
  // "1h24", the hours of a week.
  const minutes = Math.round((seconds || 0) / 60);
  return `${Math.floor(minutes / 60)}h${String(minutes % 60).padStart(2, "0")}`;
}

function overlaps(start, end, span) {
  return start <= span.to && end >= span.from;
}

// ---------------------------------------------------------------------------------------
// The spans (§3).
// ---------------------------------------------------------------------------------------

export function governingPlan(file) {
  // The governing goal's span across its kept timeline mesocycles, or null
  // (DESIGN_keep_past_plans.md §4.3).
  return file.plan || null;
}

export function spansOffered(file) {
  // "This plan" only when a plan governs today.
  return SPANS.filter((span) => span.key !== "plan" || governingPlan(file));
}

export function spanDates(file, key) {
  // The days a span covers. Under 4 weeks and 3 months the chart ends with next week, under
  // the plan and everything at the last day written (choice 2).
  const days = file.days || [];
  const last = days.length ? days[days.length - 1].date : file.today;
  const span = SPANS.find((one) => one.key === key);
  if (span && span.weeks) {
    const thisMonday = monday(file.today);
    return { from: shiftDay(thisMonday, -7 * (span.weeks - 1)), to: shiftDay(thisMonday, 13) };
  }
  const plan = governingPlan(file);
  if (key === "plan" && plan && plan.from > last) {
    // A plan written but with no session yet: its first day alone, never a span backwards.
    return { from: plan.from, to: plan.from };
  }
  if (key === "plan" && plan) {
    return { from: plan.from, to: last < plan.to ? last : plan.to };
  }
  return { from: days.length ? days[0].date : file.today, to: last };
}

export function strengthFrom(file, key) {
  // The first day of a span's lifts; null for everything, which may hold a gym log from before
  // the first day the progress file counts (DESIGN_strength_progress.md §3).
  return key === "all" ? null : spanDates(file, key).from;
}

export function parsePlace(hash) {
  // Progress place keys from the hash (DESIGN_page_navigation.md §5).
  const rawTab = hashValue(hash, "t");
  const rawSpan = hashValue(hash, "sp");
  const rawWeek = hashValue(hash, "w");
  const rawMeso = hashValue(hash, "m");
  return {
    tab: TABS.some((one) => one.key === rawTab) ? rawTab : null,
    span: SPANS.some((one) => one.key === rawSpan) ? rawSpan : null,
    week: isIsoDay(rawWeek) ? rawWeek : null,
    meso: isIsoDay(rawMeso) ? rawMeso : null,
  };
}

export function narrowestSpan(file, start, end = start) {
  // Picks the narrowest offered span covering `[start, end]`: 4w, 3m, plan (when offered),
  // then everything (DESIGN_page_navigation.md §4, choice 20).
  for (const span of spansOffered(file)) {
    if (overlaps(start, end, spanDates(file, span.key))) {
      return span.key;
    }
  }
  return "all";
}

function targetWindow(file, tab, place) {
  if (tab === "weeks" && place.week) {
    const found = (file.weeks || []).find((w) => w.monday === place.week && w.grade);
    return found ? [found.monday, shiftDay(found.monday, 6)] : null;
  }
  if (tab === "mesocycles" && place.meso) {
    const rec = (file.records || []).find((r) => !r.plan && r.start === place.meso);
    if (rec) {
      return [rec.start, rec.end];
    }
    const cur = (file.mesocycles || []).find((b) => b.source === "plan"
      && b.start_date === place.meso && b.start_date <= file.today && file.today <= b.end_date);
    return cur ? [cur.start_date, cur.end_date] : null;
  }
  if (tab === "intensity" && place.meso) {
    for (const zone of file.zones || []) {
      const meso = (zone.mesocycles || []).find((one) => one.start === place.meso);
      if (meso) {
        return [meso.start, meso.end];
      }
    }
  }
  return null;
}

export function initialState(file, place) {
  // Starting tab, span and intensity grain for an incoming link or return (§4, §5).
  const tab = place.tab || FIRST_TAB;
  const grain = tab === "intensity" && place.meso ? "meso" : FIRST_GRAIN;
  const offered = spansOffered(file);
  if (place.span && offered.some((one) => one.key === place.span)) {
    return { tab, span: place.span, grain };
  }
  if (tab === "strength") {
    return { tab, span: STRENGTH_SPAN, grain };
  }
  const range = targetWindow(file, tab, place);
  if (range) {
    return { tab, span: narrowestSpan(file, range[0], range[1]), grain };
  }
  return { tab, span: FIRST_SPAN, grain };
}

// ---------------------------------------------------------------------------------------
// Fitness (§3.1): the lines, the bars, the bands and the goals of one span.
// ---------------------------------------------------------------------------------------

function lineSegments(days, field, today) {
  // One run of points per stretch with a value, cut where the value is missing and where
  // the measured past gives way to the projection, which is drawn dashed.
  const segments = [];
  let current = null;
  for (const day of days) {
    const value = day[field];
    if (value === null || value === undefined) {
      current = null;
      continue;
    }
    const dashed = day.date > today;
    if (current && current.dashed !== dashed) {
      const joint = current.points[current.points.length - 1];
      current = { dashed, points: [joint] };
      segments.push(current);
    }
    if (!current) {
      current = { dashed, points: [] };
      segments.push(current);
    }
    current.points.push([day.date, value]);
  }
  return segments;
}

export function chart(file, key, fatigue = false) {
  // `fatigue` adds the ATL line, which the athlete shows with a button (choice 3).
  const span = spanDates(file, key);
  const days = (file.days || []).filter((day) => day.date >= span.from && day.date <= span.to);
  const weeks = (file.weeks || []).filter((week) => overlaps(week.monday,
                                                             shiftDay(week.monday, 6), span));
  const fields = fatigue ? ["ctl", "tsb", "atl"] : ["ctl", "tsb"];
  const values = [0];
  for (const day of days) {
    for (const field of fields) {
      if (day[field] !== null && day[field] !== undefined) {
        values.push(day[field]);
      }
    }
  }
  const bars = weeks.map((week) => ({
    monday: week.monday, planned: week.planned, done: week.ahead ? null : week.done,
    label: week.ahead || !week.hours_done ? "" : hours(week.hours_done),
  }));
  // Each band keeps its place in the file's list, so its colour does not change with the span.
  const bands = [];
  (file.mesocycles || []).forEach((band, index) => {
    if (!overlaps(band.start_date, band.end_date, span)) {
      return;
    }
    const start = [band.start_date, span.from].sort()[1];
    const end = [band.end_date, span.to].sort()[0];
    bands.push({ index, name: band.label, start, end });
  });
  return {
    from: span.from, to: span.to, today: file.today,
    fitness: lineSegments(days, "ctl", file.today),
    form: lineSegments(days, "tsb", file.today),
    fatigue: fatigue ? lineSegments(days, "atl", file.today) : [],
    low: Math.min(...values), high: Math.max(...values),
    bars, most: Math.max(1, ...bars.map((bar) => Math.max(bar.planned || 0, bar.done || 0))),
    bands,
    goals: (file.goals || []).filter((goal) => goal.date >= span.from && goal.date <= span.to)
      .map((goal) => ({ ...goal, text: `🎯 ${goal.title}, ${shortDay(goal.date)}` })),
  };
}

export function xAt(model, iso, width) {
  // Where a day starts across the chart; the day after `to` is the right edge.
  const first = dayNumber(model.from);
  return (dayNumber(iso) - first) / (dayNumber(model.to) + 1 - first) * width;
}

// ---------------------------------------------------------------------------------------
// Weeks (§3.2): newest first, the week under way first and never graded.
// ---------------------------------------------------------------------------------------

function sportWords(sport) {
  if (sport.sessions) {
    return `${sport.icon} ${Math.round(sport.done)} of ${Math.round(sport.written)}`;
  }
  if (sport.percent === null) {
    return `${sport.icon} done ${Math.round(sport.done)}`;
  }
  return `${sport.icon} ${sport.percent}%`;
}

export function weekRows(file, key) {
  const span = spanDates(file, key);
  const rows = [];
  const now = (file.weeks || []).find((week) => week.under_way);
  if (now) {
    rows.push({ kind: "now", text: `This week so far: ${hours(now.hours_done)}` });
  }
  for (const week of [...(file.weeks || [])].reverse()) {
    if (!week.grade || !overlaps(week.monday, shiftDay(week.monday, 6), span)) {
      continue;
    }
    rows.push({
      kind: "week", monday: week.monday, label: `${shortDay(week.monday)}:`,
      parts: week.grade.map((sport) => ({ text: sportWords(sport), short: sport.short })),
      lines: gradeLines(week.grade),
    });
  }
  return rows;
}

// ---------------------------------------------------------------------------------------
// Mesocycles (§3.3): every record newest first, under the mesocycle under way.
// ---------------------------------------------------------------------------------------

function dates(start, end) {
  return `${shortDay(start)} – ${shortDay(end)}`;
}

export function recordCards(file, key) {
  const span = spanDates(file, key);
  const cards = [];
  const current = (file.mesocycles || []).find((band) => band.source === "plan"
    && band.start_date <= file.today && file.today <= band.end_date);
  if (current && overlaps(current.start_date, current.end_date, span)) {
    cards.push({ head: `${current.label}, ${dates(current.start_date, current.end_date)}`,
                 status: "under way", start: current.start_date, end: current.end_date,
                 plan: false, lines: [] });
  }
  for (const record of file.records || []) {
    if (!overlaps(record.start, record.end, span)) {
      continue;
    }
    const card = { head: `${record.name}, ${dates(record.start, record.end)}`,
                   status: record.ended, start: record.start, end: record.end,
                   plan: Boolean(record.plan), lines: [] };
    if (!record.first) {
      card.lines = ["not written yet"];
      cards.push(card);
      continue;
    }
    card.lines = [record.first];
    if (record.said) {
      card.lines.push(`“${record.said}”`);
    }
    // A tap opens the whole record, and the athlete's answer under it (choice 15).
    card.sheet = { title: record.name,
                   lines: [record.first, ...record.lines, record.answer].filter(Boolean) };
    cards.push(card);
  }
  return cards;
}

// ---------------------------------------------------------------------------------------
// Intensity (§3.4): one chart per sport, by week or by mesocycle.
// ---------------------------------------------------------------------------------------

export function total(seconds) {
  return (seconds || []).reduce((sum, value) => sum + value, 0);
}

function weekMark(week) {
  // The terminal's marks: trained but not recorded, planned in the other zones, prescribed.
  if (week.undercounted) {
    return "!";
  }
  if (week.currency_mismatch) {
    return "~";
  }
  if (week.future && week.seconds) {
    return "+";
  }
  return "";
}

function perWeek(meso) {
  if (!meso.weeks) {
    return "under a week, its minutes so far";
  }
  return `a week, over ${meso.weeks} week${meso.weeks === 1 ? "" : "s"}`;
}

export function intensity(file, key, grain) {
  // The span picks the weeks, or the mesocycles it overlaps; a sport's zones never change.
  const span = spanDates(file, key);
  return (file.zones || []).map((zone) => {
    let items;
    if (grain === "meso") {
      items = zone.mesocycles.filter((meso) => overlaps(meso.start, meso.end, span))
        .map((meso) => ({ name: meso.name, start: meso.start, end: meso.end,
                          dates: dates(meso.start, meso.end),
                          focus: meso.focus, seconds: meso.seconds, per: perWeek(meso) }));
    } else {
      items = zone.weeks.filter((week) => overlaps(week.week_commencing,
                                                   shiftDay(week.week_commencing, 6), span))
        .map((week) => ({ monday: week.week_commencing, seconds: week.seconds,
                          ahead: week.future, mark: weekMark(week) }));
    }
    return { head: `${zone.sport} ${zone.tag}`, labels: zone.zone_labels, from: span.from,
             to: span.to, items, most: Math.max(1, ...items.map((item) => total(item.seconds))),
             marks: [...new Set(items.map((item) => item.mark).filter(Boolean))] };
  });
}
