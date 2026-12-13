// Pure logic for the Calendar page's List tab (DESIGN_calendar_list_view.md §3, §4, §6).
// No DOM here, so `node --test` runs it directly.
import {
  END_NOTE, FAILED, LOADED, addDays, cellContent, dayMetrics, endNoteShown, goalsOn, mesoOn,
  monthKey, monthTitle, parseDay, shortDay,
} from "./calendar_logic.js?v=dev";

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function sheetCardsByDate(snapshot, key) {
  // Collects each day's Done cards in `key` ("YYYY-MM") from the week sheets held on the page.
  // A week crossing two months contributes only its days inside `key`.
  const byDate = {};
  for (const sheet of Object.values(snapshot.sheets || {})) {
    for (const [iso, cards] of sheet.days || []) {
      if (iso.slice(0, 7) !== key || !cards || !cards.length) {
        continue;
      }
      byDate[iso] = cards;
    }
  }
  return byDate;
}

export function splitMonthDays(snapshot, month) {
  // Splits a loaded month's dates into Done (newest first, from `snapshot.sheets`) and Planned
  // (chronological, from `day.ahead` plus goals after `today` or on `today` without a Done card;
  // §3.2, §6). Returns empty lists until the month's file has arrived.
  const key = monthKey(month);
  if ((snapshot.loaded || {})[key] !== LOADED) {
    return { done: [], planned: [] };
  }
  const doneMap = sheetCardsByDate(snapshot, key);
  const done = Object.keys(doneMap).sort().reverse();
  const doneSet = new Set(done);

  const plannedSet = new Set();
  for (const [iso, day] of Object.entries(snapshot.days || {})) {
    if (iso.slice(0, 7) !== key) {
      continue;
    }
    if (day && Array.isArray(day.ahead) && day.ahead.length) {
      plannedSet.add(iso);
    }
  }
  for (const goal of snapshot.goals || []) {
    const iso = goal && goal.d;
    if (!iso || iso.slice(0, 7) !== key) {
      continue;
    }
    if (iso > snapshot.today || (iso === snapshot.today && !doneSet.has(iso))) {
      plannedSet.add(iso);
    }
  }
  return { done, planned: Array.from(plannedSet).sort() };
}

export function listState(snapshot, month, hasFiles, tapped) {
  // Resolves the active sub-tab, button disabled states, status note, date lists, and the
  // end-of-schedule note (§3.5, §4.3, §6).
  if (!hasFiles) {
    return {
      sub: null, doneDisabled: true, plannedDisabled: true,
      note: "Switch to Grid to see the days near today.",
      endNote: "", done: [], planned: [],
    };
  }
  const state = (snapshot.loaded || {})[monthKey(month)];
  if (state === FAILED) {
    const note = snapshot.fromIndex
      ? "This month could not be loaded."
      : "This month could not be loaded. Switch to Grid for the days near today.";
    return {
      sub: null, doneDisabled: true, plannedDisabled: true,
      note,
      endNote: "", done: [], planned: [],
    };
  }
  if (state !== LOADED) {
    return {
      sub: tapped, doneDisabled: false, plannedDisabled: false, note: "Loading…",
      endNote: "", done: [], planned: [],
    };
  }
  const { done, planned } = splitMonthDays(snapshot, month);
  if (!done.length && !planned.length) {
    return {
      sub: null, doneDisabled: true, plannedDisabled: true,
      note: `Nothing in ${monthTitle(month)} yet.`, endNote: "", done, planned,
    };
  }
  let sub = tapped === "planned" ? "planned" : "done";
  if (sub === "done" && !done.length) {
    sub = "planned";
  } else if (sub === "planned" && !planned.length) {
    sub = "done";
  }
  const endNote = sub === "planned" && endNoteShown(snapshot, month) ? END_NOTE : "";
  return {
    sub, doneDisabled: !done.length, plannedDisabled: !planned.length, note: "", endNote,
    done, planned,
  };
}

export function monthSummary(days, sub) {
  // Numbers-only summary bar at the top of List (§3.5): `<done>/<due> done` on Done (excluding
  // rest days and extras), `1 session planned` / `<N> sessions planned` on Planned (excluding
  // rest days). Empty string when nothing to count.
  if (sub === "planned") {
    let count = 0;
    for (const day of days) {
      for (const card of day.cards || []) {
        if (!card.rest) {
          count += 1;
        }
      }
    }
    if (count === 0) {
      return "";
    }
    return count === 1 ? "1 session planned" : `${count} sessions planned`;
  }
  let due = 0;
  let done = 0;
  for (const day of days) {
    for (const card of day.cards || []) {
      if (card.rest || card.g === "extra") {
        continue;
      }
      due += 1;
      if (card.g !== "miss") {
        done += 1;
      }
    }
  }
  return due > 0 ? `${done}/${due} done` : "";
}

function dayLabel(iso, today) {
  // `Today · Tue 15 Dec`, `Yesterday · Mon 14 Dec`, `Tomorrow · Wed 16 Dec`, else `Sun 13 Dec`.
  const dateText = `${DAYS[parseDay(iso).getDay()]} ${shortDay(iso)}`;
  if (!today) {
    return dateText;
  }
  if (iso === today) {
    return `Today · ${dateText}`;
  }
  if (iso === addDays(today, -1)) {
    return `Yesterday · ${dateText}`;
  }
  if (iso === addDays(today, 1)) {
    return `Tomorrow · ${dateText}`;
  }
  return dateText;
}

function dayBadges(day) {
  const { signals, constraint } = cellContent(day);
  const badges = Array.isArray(signals) ? [...signals] : [];
  if (constraint) {
    badges.push("◆");
  }
  return badges;
}

export function cardModel(snapshot, iso, sub) {
  // View model for one day card on the List tab (§3.4, §6).
  const day = (snapshot.days || {})[iso] || null;
  const isToday = iso === snapshot.today;
  let cards;
  if (sub === "planned") {
    const word = isToday ? "Still ahead today" : "Planned";
    const raw = (day && Array.isArray(day.ahead)) ? day.ahead : [];
    cards = raw.map((item) => ({ ...item, w: word }));
  } else {
    cards = sheetCardsByDate(snapshot, iso.slice(0, 7))[iso] || [];
  }
  const compact = cards.length === 1 && Boolean(cards[0].rest)
    && (cards[0].g === "ok" || cards[0].g === "ahead");
  const items = cards.map((card) => {
    const showGym = Boolean(day && day.gym && card.sets && !card.rest && card.g !== "extra");
    const hasRows = Boolean(card.sets && Array.isArray(card.sets.rows) && card.sets.rows.length);
    return { card, showGym, showSets: hasRows || showGym };
  });
  return {
    iso,
    label: dayLabel(iso, snapshot.today),
    isToday,
    badges: dayBadges(day),
    meso: mesoOn(snapshot, iso),
    metrics: dayMetrics(day),
    goals: goalsOn(snapshot, iso).map((goal) => goal.t),
    changes: (day && Array.isArray(day.changes)) ? day.changes : [],
    cards,
    items,
    compact,
    gym: (day && day.gym) || null,
  };
}
