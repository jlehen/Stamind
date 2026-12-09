// The calendar page's DOM layer (DESIGN_calendar_miniapp.md §1, §3): it draws the snapshot
// the bot packed into the address, draws again as the files from the bucket arrive
// (DESIGN_miniapp_storage.md §7.1), and hands every question to `calendar_logic.js`.
// "?v=dev" becomes the commit at deploy, like the addresses in calendar.html.
import * as logic from "./calendar_logic.js?v=dev";
import { loggedAddress } from "./logic.js?v=dev";
import * as storage from "./storage.js?v=dev";

const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;

const ui = {
  title: document.getElementById("title"),
  prev: document.getElementById("prev"),
  next: document.getElementById("next"),
  goal: document.getElementById("goal"),
  stamp: document.getElementById("stamp"),
  stale: document.getElementById("stale"),
  gridView: document.getElementById("grid-view"),
  grid: document.getElementById("grid"),
  endNote: document.getElementById("end-note"),
  monthNote: document.getElementById("month-note"),
  legend: document.getElementById("legend"),
  legendHead: document.getElementById("legend-head"),
  problem: document.getElementById("problem"),
  sheet: document.getElementById("day-sheet"),
  sheetTitle: document.getElementById("sheet-title"),
  sheetBody: document.getElementById("sheet-body"),
  sheetClose: document.getElementById("sheet-close"),
};

// The strip colours, numbered along the one list of mesocycles (§4). Past six they repeat.
const STRIPS = 6;
// How far a finger has to travel sideways for a swipe to turn the month.
const SWIPE_PX = 50;

// The one set of data the drawing reads: the button's, then what the files replace.
let snapshot = null;
let months = [];
let shown = 0;
// The page key, the bucket and the folder; null when the button carries none.
let files = null;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

function stripClass(index) {
  return index < 0 ? "strip" : `strip meso-${index % STRIPS}`;
}

function renderCell(iso) {
  if (!iso) {
    return element("div", "cell blank");
  }
  const day = snapshot.days[iso];
  const content = logic.cellContent(day);
  const cell = element("button", "cell");
  cell.type = "button";
  const tint = logic.fill(day);
  if (tint) {
    cell.classList.add(tint.kind);
    cell.style.setProperty("--strength", String(tint.strength));
  }
  const corner = logic.corner(day);
  if (corner) {
    const mark = element("span", `corner ${corner.kind}`);
    mark.style.setProperty("--strength", String(corner.strength));
    cell.append(mark);
  }
  if (iso === snapshot.today) {
    cell.classList.add("today");
  }
  if (logic.isOutside(snapshot, iso)) {
    cell.classList.add("outside");
  }
  if (logic.pastTheEnd(snapshot, iso)) {
    cell.classList.add("after-end");
  }
  const top = element("div", "cell-top");
  top.append(element("span", "num", String(logic.parseDay(iso).getDate())));
  if (content.constraint) {
    top.append(element("span", "mark", "◆"));
  }
  if (content.signals.length) {
    const marks = element("span", "sig-mark");
    for (const icon of content.signals) {
      marks.append(element("span", "", icon));
    }
    top.append(marks);
  }
  if (logic.goalsOn(snapshot, iso).length) {
    top.append(element("span", "goal-mark", "🎯"));
  }
  cell.append(top);
  const icons = element("div", "icons", content.icons.join(""));
  for (const faded of content.faded) {
    icons.append(element("span", "faded", faded));
  }
  cell.append(icons);
  cell.append(element("div", "label", content.label));
  const deload = logic.deloadOn(snapshot, iso) ? " deload" : "";
  cell.append(element("div", stripClass(logic.mesoIndex(snapshot, iso)) + deload));
  cell.addEventListener("click", () => openSheet(iso));
  return cell;
}

function renderWeek(week) {
  // The eighth column: an ended week's numbers, a short sport in amber
  // (DESIGN_calendar_as_written.md §2).
  const cell = element("div", "week-cell");
  for (const sport of logic.weekNumbers(snapshot, week)) {
    const line = element("div", sport.short ? "short" : "");
    line.append(element("span", "", sport.icon), element("span", "", sport.words));
    cell.append(line);
  }
  return cell;
}

function renderMonth() {
  const month = months[shown];
  ui.title.textContent = logic.monthTitle(month);
  ui.prev.disabled = shown === 0;
  ui.next.disabled = shown === months.length - 1;
  ui.grid.replaceChildren();
  for (const week of logic.monthWeeks(month)) {
    for (const iso of week) {
      ui.grid.append(renderCell(iso));
    }
    ui.grid.append(renderWeek(week));
  }
  ui.endNote.hidden = !logic.endNoteShown(snapshot, month);
  ui.endNote.textContent = logic.END_NOTE;
  const note = logic.monthNote(snapshot, month);
  ui.monthNote.hidden = !note;
  ui.monthNote.textContent = note;
  renderLegend(month);
}

function renderLegend(month) {
  ui.legend.replaceChildren();
  for (const { meso, index } of logic.legendFor(snapshot, month)) {
    const row = element("li");
    row.append(element("span", `swatch meso-${index % STRIPS}`));
    row.append(element("span", "", `${meso.n} · ${logic.shortDay(meso.s)} – `
      + logic.shortDay(meso.e)));
    ui.legend.append(row);
    if (!logic.deloadTouches(meso, month)) {
      continue;
    }
    const deload = element("li");
    deload.append(element("span", `swatch meso-${index % STRIPS} deload`));
    deload.append(element("span", "", `Deload · ${logic.deloadDates(meso)}`));
    ui.legend.append(deload);
  }
  ui.legendHead.hidden = !ui.legend.children.length;
}

function renderHead() {
  ui.goal.textContent = snapshot.goal || "";
  ui.stamp.textContent = logic.stamp(snapshot.at);
  renderStale();
}

async function loadIndex() {
  let index;
  try {
    index = await storage.fetchFile(files, storage.INDEX);
  } catch (problem) {
    console.warn("the index file could not be had", problem);
    return;
  }
  const month = months[shown];
  snapshot = logic.withIndex(snapshot, index);
  months = logic.reachableMonths(snapshot);
  shown = logic.monthOf(months, `${logic.monthKey(month)}-01`);
  renderHead();
  renderMonth();
}

async function loadMonth(month) {
  // A file that arrives for a month she has left changes nothing on screen.
  const key = logic.monthKey(month);
  const state = snapshot.loaded[key];
  if (state === logic.LOADED || state === logic.LOADING) {
    return;
  }
  snapshot = logic.withMonthState(snapshot, key, logic.LOADING);
  if (logic.monthKey(months[shown]) === key) {
    renderMonth();
  }
  try {
    const file = await storage.fetchFile(files, logic.monthLabel(month));
    snapshot = logic.withMonth(snapshot, key, file);
  } catch (problem) {
    console.warn("a month's file could not be had", problem);
    snapshot = logic.withMonthState(snapshot, key, logic.FAILED);
  }
  if (logic.monthKey(months[shown]) === key) {
    renderMonth();
  }
}

function openSheet(iso) {
  const found = logic.sheetFor(snapshot, iso);
  if (!found) {
    return;
  }
  ui.sheetTitle.textContent = logic.shortDay(iso);
  ui.sheetBody.replaceChildren();
  if (found.missing) {
    ui.sheetBody.append(element("p", "sheet-note", found.missing));
  }
  for (const [heading, lines] of found.parts || []) {
    ui.sheetBody.append(element("h3", "part", heading));
    for (const line of lines) {
      // The page prints the bot's lines and lets the browser wrap them (§5).
      ui.sheetBody.append(element("p", "line", line));
    }
  }
  // Only a page opened from the keyboard button can send; a browser has no bot (§6).
  if (tg && logic.asksForFullDay(snapshot, iso)) {
    const ask = element("button", "full-day", "💬 Full day in chat");
    ask.type = "button";
    ask.addEventListener("click", () => tg.sendData(logic.fullDayMessage(iso)));
    ui.sheetBody.append(ask);
  }
  // A day's gym log comes with its month's file, and opens in the gym logger, locked
  // (DESIGN_gym_logger.md §8).
  const logged = (snapshot.days[iso] || {}).gym;
  if (logged) {
    const open = element("button", "full-day", "🏋️ Open the gym log");
    open.type = "button";
    open.addEventListener("click", () => { window.location.href = loggedAddress(logged); });
    ui.sheetBody.append(open);
  }
  ui.sheet.hidden = false;
}

function renderStale() {
  // An old copy says so and offers the phone's today in the chat, whose reply brings a fresh
  // button (§5). Drawn again when the index file brings a later today (storage §7.1).
  ui.stale.replaceChildren();
  ui.stale.hidden = true;
  const phoneDay = logic.isoDay(new Date());
  const note = logic.staleNote(snapshot, phoneDay);
  if (!note) {
    return;
  }
  ui.stale.append(element("p", "stale-note", note));
  if (tg) {
    const ask = element("button", "full-day", "📅 Today's sessions");
    ask.type = "button";
    ask.addEventListener("click", () => tg.sendData(logic.fullDayMessage(phoneDay)));
    ui.stale.append(ask);
  }
  ui.stale.hidden = false;
}

function turn(step) {
  const target = shown + step;
  if (target < 0 || target >= months.length) {
    return;
  }
  shown = target;
  renderMonth();
  if (files) {
    loadMonth(months[shown]);
  }
}

function wire() {
  ui.prev.addEventListener("click", () => turn(-1));
  ui.next.addEventListener("click", () => turn(1));
  ui.sheetClose.addEventListener("click", () => { ui.sheet.hidden = true; });
  ui.sheet.addEventListener("click", (event) => {
    if (event.target === ui.sheet) {
      ui.sheet.hidden = true;
    }
  });
  let startX = null;
  ui.gridView.addEventListener("touchstart", (event) => {
    startX = event.touches[0].clientX;
  }, { passive: true });
  ui.gridView.addEventListener("touchend", (event) => {
    if (startX === null) {
      return;
    }
    const moved = event.changedTouches[0].clientX - startX;
    startX = null;
    if (Math.abs(moved) >= SWIPE_PX) {
      turn(moved < 0 ? 1 : -1);
    }
  });
}

function fail(message) {
  ui.gridView.hidden = true;
  ui.problem.textContent = message;
  ui.problem.hidden = false;
}

async function start() {
  if (tg) {
    tg.ready();
    tg.expand();
  }
  wire();
  try {
    snapshot = await logic.snapshotFromHash(window.location.hash);
  } catch (problem) {
    console.warn("the calendar could not be read", problem);
    fail("This calendar could not be read. Send any message to the bot for a fresh button.");
    return;
  }
  if (!snapshot) {
    fail("Open the calendar from the bot's 🗓 Calendar button.");
    return;
  }
  snapshot.loaded = {};
  months = logic.reachableMonths(snapshot);
  shown = logic.monthOf(months, snapshot.today);
  renderHead();
  renderMonth();
  files = storage.storageFromHash(window.location.hash);
  if (files) {
    loadIndex();
    loadMonth(months[shown]);
  }
}

start();
