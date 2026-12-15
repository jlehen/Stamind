// The calendar page's DOM layer (DESIGN_calendar_miniapp.md §1, §3): it draws the snapshot
// the bot packed into the address, draws again as the files from the bucket arrive
// (DESIGN_miniapp_storage.md §7.1), and hands every question to `calendar_logic.js`.
// "?v=dev" becomes the commit at deploy, like the addresses in calendar.html.
import * as logic from "./calendar_logic.js?v=dev";
import * as listLogic from "./calendar_list_logic.js?v=dev";
import { renderList } from "./calendar_list.js?v=dev";
import { element } from "./dom.js?v=dev";
import { encodeSession } from "./logic.js?v=dev";
import { initNav } from "./nav.js?v=dev";
import * as storage from "./storage.js?v=dev";

let nav = null;

const ui = {
  title: document.getElementById("title"),
  prev: document.getElementById("prev"),
  today: document.getElementById("today"),
  next: document.getElementById("next"),
  viewTabs: document.getElementById("view-tabs"),
  tabGrid: document.getElementById("tab-grid"),
  tabList: document.getElementById("tab-list"),
  listSubs: document.getElementById("list-subs"),
  tabDone: document.getElementById("tab-done"),
  tabPlanned: document.getElementById("tab-planned"),
  goal: document.getElementById("goal"),
  stamp: document.getElementById("stamp"),
  stale: document.getElementById("stale"),
  rangeNote: document.getElementById("range-note"),
  gridView: document.getElementById("grid-view"),
  listView: document.getElementById("list-view"),
  grid: document.getElementById("grid"),
  endNote: document.getElementById("end-note"),
  monthNote: document.getElementById("month-note"),
  legend: document.getElementById("legend"),
  legendHead: document.getElementById("legend-head"),
  problem: document.getElementById("problem"),
  sheet: document.getElementById("day-sheet"),
  sheetHead: document.querySelector("#day-sheet .sheet-head"),
  sheetBack: document.getElementById("sheet-back"),
  dayPrev: document.getElementById("day-prev"),
  dayNext: document.getElementById("day-next"),
  sheetBox: document.querySelector("#day-sheet .sheet-box"),
  sheetTitle: document.getElementById("sheet-title"),
  sheetBody: document.getElementById("sheet-body"),
  sheetClose: document.getElementById("sheet-close"),
};

// How far a finger has to travel sideways for a swipe to turn the month.
const SWIPE_PX = 50;

// The one set of data the drawing reads: the button's, then what the files replace.
let snapshot = null;
let months = [];
let shown = 0;
// The page key, the bucket and the folder; null when the button carries none.
let files = null;
// ISO date while a day sheet is open; null when closed or showing the signal form
// (DESIGN_calendar_signals.md §3.1).
let openDay = null;
// Each month's file on its way, so a card can wait for the one its day is in.
const arriving = {};
// The Monday of the week whose sheet is open, or whose card opened the day on screen, which
// the day's ✕ goes back to (DESIGN_calendar_week_sheet.md §2); null otherwise.
let fromWeek = null;
let showingWeek = false;
// Active main tab ("grid" | "list") and last-tapped List sub-tab ("done" | "planned")
// (DESIGN_calendar_list_view.md §3.5).
let activeTab = "grid";
let tappedSub = "done";

function stripClass(index) {
  return index < 0 ? "strip" : `strip meso-${index % logic.STRIPS}`;
}

function metricClass(metric) {
  if (!metric || metric.status === "unknown") {
    return "m-unk";
  }
  return metric.status === "bad" ? "m-bad" : "m-ok";
}

function renderMetrics(metrics) {
  const readout = element("span", "day-head-metrics");
  [metrics.rhr, metrics.hrv].filter(Boolean).forEach((item, idx) => {
    if (idx > 0) {
      readout.append(" · ");
    }
    readout.append(`${item.label} `, element("span", metricClass(item), item.cell));
  });
  return readout;
}

function currentPlace() {
  return {
    mo: months[shown] ? logic.monthKey(months[shown]) : null,
    t: activeTab === "list" ? "list" : null,
    sub: activeTab === "list" && tappedSub === "planned" ? "planned" : null,
    d: openDay,
    w: fromWeek,
  };
}

function openMeso(meso) {
  nav.openLink("plan.html", { m: meso.s });
}

function openGym(logged) {
  nav.openLink("index.html", { s: encodeSession(logged.s), l: encodeSession(logged.l) });
}

function openGymSession(session) {
  nav.openLink("index.html", { s: encodeSession(session) });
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
  const icons = element("div", "icons");
  if (content.icons.length + content.faded.length >= 3) {
    icons.classList.add("tight");
  }
  for (const icon of content.icons) {
    icons.append(element("span", "", icon));
  }
  for (const faded of content.faded) {
    icons.append(element("span", "faded", faded));
  }
  cell.append(icons);
  cell.append(element("div", "label", content.label));
  const metrics = logic.dayMetrics(day);
  if (metrics) {
    const bar = element("div", "cell-metrics");
    bar.append(
      element("span", metricClass(metrics.rhr), metrics.rhr ? metrics.rhr.cell : "—"),
      element("span", metricClass(metrics.hrv), metrics.hrv ? metrics.hrv.cell : "—"),
    );
    cell.append(bar);
  }
  const deload = logic.deloadOn(snapshot, iso) ? " deload" : "";
  cell.append(element("div", stripClass(logic.mesoIndex(snapshot, iso)) + deload));
  cell.addEventListener("click", () => openSheet(iso));
  return cell;
}

function renderWeek(week) {
  // The eighth column: an ended week's numbers, a short sport in amber
  // (DESIGN_calendar_as_written.md §2). Once a month's file brought the week's sheet, it
  // opens it: "so far" on the week under way, then "›" (DESIGN_calendar_week_sheet.md §2).
  const monday = logic.weekMonday(week);
  const sheet = logic.weekSheet(snapshot, monday);
  const cell = element(sheet ? "button" : "div", "week-cell");
  for (const sport of logic.weekNumbers(snapshot, week)) {
    const line = element("div", sport.short ? "short" : "");
    line.append(element("span", "", sport.icon), element("span", "", sport.words));
    cell.append(line);
  }
  if (!sheet) {
    return cell;
  }
  cell.type = "button";
  if (sheet.now) {
    cell.append(element("div", "", logic.SO_FAR));
  }
  cell.append(element("div", "week-go", "›"));
  cell.addEventListener("click", () => openWeek(monday));
  return cell;
}

function renderTabs(month) {
  const onList = activeTab === "list";
  ui.tabGrid.setAttribute("aria-pressed", String(!onList));
  ui.tabList.setAttribute("aria-pressed", String(onList));
  ui.listSubs.hidden = !onList;
  ui.gridView.hidden = onList;
  ui.listView.hidden = !onList;
  if (!onList) {
    return null;
  }
  const state = listLogic.listState(snapshot, month, Boolean(files), tappedSub);
  ui.tabDone.disabled = state.doneDisabled;
  ui.tabPlanned.disabled = state.plannedDisabled;
  ui.tabDone.setAttribute("aria-pressed", String(state.sub === "done"));
  ui.tabPlanned.setAttribute("aria-pressed", String(state.sub === "planned"));
  return state;
}

function todayMonthIndex() {
  if (!snapshot || !snapshot.today) {
    return -1;
  }
  return logic.findMonth(months, snapshot.today.slice(0, 7));
}

function renderMonth() {
  const month = months[shown];
  ui.title.textContent = logic.monthTitle(month);
  ui.prev.disabled = shown === 0;
  ui.next.disabled = shown === months.length - 1;
  const todayIdx = todayMonthIndex();
  ui.today.hidden = todayIdx < 0 || shown === todayIdx;
  const listState = renderTabs(month);
  if (activeTab === "list") {
    renderList(ui.listView, snapshot, listState, {
      element,
      openSheet,
      openGym,
      openMeso,
      renderCard,
      renderMetrics,
    });
    return;
  }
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
    const swatch = element("span", `swatch meso-${index % logic.STRIPS}`);
    const text = element("span", "", `${meso.n} · ${logic.shortDay(meso.s)} – `
      + logic.shortDay(meso.e));
    if (files) {
      // Published Calendar: tapping a mesocycle opens it in Goals & plan
      // (DESIGN_calendar_clickable_meso.md §3.1).
      const btn = element("button", "legend-meso");
      btn.type = "button";
      const chev = element("span", "list-chev", "›");
      chev.setAttribute("aria-hidden", "true");
      btn.append(swatch, text, chev);
      btn.addEventListener("click", () => openMeso(meso));
      row.append(btn);
    } else {
      row.append(swatch, text);
    }
    ui.legend.append(row);
    if (!logic.deloadTouches(meso, month)) {
      continue;
    }
    const deload = element("li");
    deload.append(element("span", `swatch meso-${index % logic.STRIPS} deload`));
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
  if (openDay) {
    openSheet(openDay, fromWeek, { allowEmpty: true });
  }
}

function loadMonth(month) {
  // Settles once the month's file arrived or could not be had; a second call while it is on
  // its way waits for the same one.
  const key = logic.monthKey(month);
  if (snapshot.loaded[key] === logic.LOADED) {
    return Promise.resolve();
  }
  if (!arriving[key]) {
    arriving[key] = fetchMonth(month, key).finally(() => { delete arriving[key]; });
  }
  return arriving[key];
}

async function fetchMonth(month, key) {
  // A file that arrives for a month she has left changes nothing on screen.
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
  if (openDay && openDay.slice(0, 7) === key) {
    openSheet(openDay, fromWeek, { allowEmpty: true });
  }
  if (showingWeek && fromWeek
      && (fromWeek.slice(0, 7) === key || logic.monthKey(months[shown]) === key)) {
    openWeek(fromWeek, { allowPending: true });
  }
}

function renderRecoverySection(metrics) {
  ui.sheetBody.append(element("h3", "part", "Recovery"));
  for (const item of [metrics.rhr, metrics.hrv].filter(Boolean)) {
    const row = element("div", "rec-line");
    const left = element("span", "");
    left.append(`${item.label}: `, element("strong", metricClass(item), item.detail));
    row.append(left);
    if (item.base) {
      row.append(element("span", "rec-base", item.base));
    }
    ui.sheetBody.append(row);
  }
}

function renderSignalsSection(iso, signals) {
  ui.sheetBody.append(element("h3", "part", "Signals"));
  for (const sig of signals) {
    const text = logic.signalLine(sig);
    if (!nav.canSend) {
      ui.sheetBody.append(element("p", "line", text));
      continue;
    }
    const row = element("button", "sig-row");
    row.type = "button";
    row.append(element("span", "sig-row-text", text));
    row.append(element("span", "sig-row-chevron", "›"));
    row.addEventListener("click", () => openSignalForm(iso, sig));
    ui.sheetBody.append(row);
  }
}

function showSheet() {
  // A sheet always opens at its top, whatever was scrolled before
  // (DESIGN_calendar_week_sheet.md §2).
  ui.sheet.hidden = false;
  ui.sheetBox.scrollTop = 0;
  nav.syncBack();
}

function closeSheet() {
  // A day opened from a week card goes back to its week when loaded; else closes the sheet.
  openDay = null;
  if (!showingWeek && fromWeek && logic.weekSheet(snapshot, fromWeek)) {
    openWeek(fromWeek);
    return;
  }
  fromWeek = null;
  showingWeek = false;
  ui.sheet.hidden = true;
  nav.syncBack();
}

function setDayNav(iso) {
  const show = Boolean(iso);
  ui.sheetHead.classList.toggle("day-nav", show);
  ui.dayPrev.hidden = !show;
  ui.dayNext.hidden = !show;
  if (!show) {
    return;
  }
  ui.dayPrev.disabled = !logic.adjacentDay(months, iso, -1);
  ui.dayNext.disabled = !logic.adjacentDay(months, iso, 1);
}

function stepDay(delta) {
  if (!openDay) {
    return;
  }
  const target = logic.adjacentDay(months, openDay, delta);
  if (!target) {
    return;
  }
  const targetMonth = logic.monthOf(months, target);
  if (!fromWeek && targetMonth !== shown) {
    shown = targetMonth;
    renderMonth();
  }
  if (files) {
    loadMonth(months[targetMonth]);
  }
  openSheet(target, fromWeek, { allowEmpty: true });
}

function openSheet(iso, week = null, { allowEmpty = false } = {}) {
  // The day's sheet; `week` is the Monday of the week whose card opened it.
  const found = logic.sheetFor(snapshot, iso);
  if (!found && !nav.canSend && !allowEmpty) {
    return;
  }
  openDay = iso;
  fromWeek = week;
  showingWeek = false;
  ui.sheetBack.hidden = true;
  ui.sheetBack.onclick = null;
  setDayNav(iso);
  ui.sheetTitle.textContent = logic.shortDay(iso);
  ui.sheetBody.replaceChildren();
  const mesoInfo = files ? logic.mesoOn(snapshot, iso) : null;
  if (mesoInfo) {
    // First line of a published day sheet: its mesocycle, linking to Plan
    // (DESIGN_page_navigation.md §4).
    const { meso, index } = mesoInfo;
    const mesoBtn = element("button", "sheet-meso");
    mesoBtn.type = "button";
    const chev = element("span", "list-chev", "›");
    chev.setAttribute("aria-hidden", "true");
    mesoBtn.append(
      element("span", `swatch meso-${index % logic.STRIPS}`),
      element("span", "sheet-meso-text",
              `${meso.n} · ${logic.shortDay(meso.s)} – ${logic.shortDay(meso.e)}`),
      chev,
    );
    mesoBtn.addEventListener("click", () => openMeso(meso));
    ui.sheetBody.append(mesoBtn);
  }
  const date = logic.parseDay(iso);
  const status = logic.monthNote(snapshot, {
    year: date.getFullYear(), month: date.getMonth(),
  });
  const note = status || (found && found.missing);
  if (note) {
    ui.sheetBody.append(element("p", "sheet-note", note));
  } else if (!found && !nav.canSend) {
    ui.sheetBody.append(element("p", "sheet-note", logic.EMPTY_DAY));
  }
  const metrics = (found && found.metrics) || null;
  if (metrics) {
    renderRecoverySection(metrics);
  }
  const signals = (found && found.signals) || [];
  let signalsShown = false;
  for (const [heading, lines] of (found && found.parts) || []) {
    if (heading === "Constraints" && signals.length && !signalsShown) {
      renderSignalsSection(iso, signals);
      signalsShown = true;
    }
    ui.sheetBody.append(element("h3", "part", heading));
    for (const line of lines) {
      // The page prints the bot's lines and lets the browser wrap them (§5).
      ui.sheetBody.append(element("p", "line", line));
    }
  }
  if (signals.length && !signalsShown) {
    renderSignalsSection(iso, signals);
  }
  // Only a page opened from the keyboard button can send; a browser or `ro=1` window cannot.
  if (nav.canSend && logic.asksForFullDay(snapshot, iso)) {
    const ask = element("button", "full-day", "💬 Full day in chat");
    ask.type = "button";
    ask.addEventListener("click", () => nav.tg.sendData(logic.fullDayMessage(iso)));
    ui.sheetBody.append(ask);
  }
  // A day's gym log comes with its month's file, and opens in the gym logger, locked
  // (DESIGN_gym_logger.md §8). An upcoming unlogged gym day opens live in the gym logger.
  const logged = (snapshot.days[iso] || {}).gym;
  const gymSession = (snapshot.days[iso] || {}).gym_session;
  if (logged) {
    const open = element("button", "full-day", "🏋️ Open the gym log");
    open.type = "button";
    open.addEventListener("click", () => openGym(logged));
    ui.sheetBody.append(open);
  } else if (gymSession) {
    const open = element("button", "full-day", "🏋️ Open the gym logger");
    open.type = "button";
    open.addEventListener("click", () => openGymSession(gymSession));
    ui.sheetBody.append(open);
  }
  const llm = (snapshot.days[iso] || {}).llm;
  if (llm && llm.text) {
    const exp = element("button", "full-day", "📋 Export gym for LLM");
    exp.type = "button";
    exp.addEventListener("click", () => openExportSheet(iso, llm));
    ui.sheetBody.append(exp);
  }
  if (nav.canSend) {
    const loggedMetrics = new Set(signals.map((sig) => sig.m));
    const available = logic.signalCatalog(snapshot)
      .filter((item) => !loggedMetrics.has(item.key));
    if (available.length) {
      const add = element("button", "full-day sig-add-btn", "📌 Add a signal");
      add.type = "button";
      add.addEventListener("click", () => openSignalForm(iso, null));
      ui.sheetBody.append(add);
    }
  }
  showSheet();
}

function fallbackCopy(box, btn) {
  box.focus();
  box.select();
  box.setSelectionRange(0, box.value.length);
  try {
    if (document.execCommand("copy")) {
      btn.textContent = "Copied ✓";
      return;
    }
  } catch (_ignored) {
    // Leave the text selected so the athlete can copy manually.
  }
  btn.textContent = "Select and copy";
}

function openExportSheet(iso, llm) {
  // Show the scheduled gym prompt in place inside `#day-sheet` (DESIGN_gym_llm_export.md §3.2).
  openDay = null;
  setDayNav(null);
  ui.sheetBack.hidden = false;
  ui.sheetBack.onclick = () => openSheet(iso, fromWeek, { allowEmpty: true });
  ui.sheetTitle.textContent = `Export for LLM · ${logic.shortDay(iso)}`;
  ui.sheetBody.replaceChildren();
  ui.sheetBody.append(element("p", "sheet-note",
                              "Tap Copy all, or select part of the text below."));
  const box = element("textarea", "export-text");
  box.readOnly = true;
  box.value = llm.text;
  const copyBtn = element("button", "full-day", "Copy all");
  copyBtn.type = "button";
  copyBtn.addEventListener("click", () => {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(box.value).then(
        () => { copyBtn.textContent = "Copied ✓"; },
        () => fallbackCopy(box, copyBtn),
      );
      return;
    }
    fallbackCopy(box, copyBtn);
  });
  ui.sheetBody.append(box, copyBtn);
  showSheet();
}

function signalField(labelText, input) {
  const field = element("label", "sig-field");
  field.append(element("span", "sig-label", labelText), input);
  return field;
}

function openSignalForm(iso, existing) {
  // Add or edit a daily signal in place inside `#day-sheet` (DESIGN_calendar_signals.md §3.3).
  openDay = null;
  setDayNav(null);
  const editing = Boolean(existing);
  let metric = editing ? existing.m : "";
  ui.sheetBack.hidden = false;
  ui.sheetBack.onclick = () => openSheet(iso, fromWeek, { allowEmpty: true });
  ui.sheetTitle.textContent = editing
    ? `${logic.signalEmoji(existing.m)} ${logic.metricTitle(existing.m)} · ${logic.shortDay(iso)}`
    : `Add signal · ${logic.shortDay(iso)}`;
  ui.sheetBody.replaceChildren();

  const form = element("form", "sig-form");
  const valueInput = element("input", "sig-input");
  valueInput.type = "text";
  valueInput.inputMode = "decimal";
  valueInput.id = "sig-value";
  valueInput.placeholder = (editing && logic.SIGNAL_HINTS[existing.m]) || "Optional number";
  if (editing && existing.v != null) {
    valueInput.value = String(existing.v);
  }

  const noteInput = element("input", "sig-input");
  noteInput.type = "text";
  noteInput.id = "sig-note";
  noteInput.placeholder = "Optional note";
  if (editing && existing.t) {
    noteInput.value = existing.t;
  }

  const endInput = element("input", "sig-input");
  endInput.type = "date";
  endInput.id = "sig-end";
  endInput.value = iso;
  endInput.min = iso;
  endInput.max = logic.addDays(iso, logic.MAX_SIGNAL_SPAN_DAYS - 1);

  const spanNote = element("p", "sig-span");
  spanNote.hidden = true;
  const errorNote = element("p", "sig-error");
  errorNote.setAttribute("role", "alert");
  errorNote.hidden = true;
  const submitBtn = element("button", "full-day sig-submit",
                            editing ? "Update signal" : "Log signal");
  submitBtn.type = "submit";

  function refresh() {
    const check = logic.validateSignalForm({
      start: iso, end: endInput.value, metric,
      valueText: valueInput.value, note: noteInput.value,
    });
    errorNote.textContent = check.error;
    errorNote.hidden = !check.error;
    if (!check.error && check.days > 1) {
      spanNote.textContent = `${check.days} days (${logic.shortDay(iso)} – `
        + `${logic.shortDay(check.end)})`;
      spanNote.hidden = false;
      submitBtn.textContent = `Log signal (${check.days} days)`;
    } else {
      spanNote.hidden = true;
      submitBtn.textContent = editing ? "Update signal" : "Log signal";
    }
    submitBtn.disabled = !check.ok;
    return check;
  }

  if (!editing) {
    const daySignals = (snapshot.days[iso] && snapshot.days[iso].sig) || [];
    const loggedMetrics = new Set(daySignals.map((sig) => sig.m));
    const choices = logic.signalCatalog(snapshot)
      .filter((item) => !loggedMetrics.has(item.key));
    const chipsBox = element("div", "sig-chips");
    const chipButtons = [];
    for (const item of choices) {
      const chip = element("button", "sig-chip", `${item.emoji} ${item.label}`);
      chip.type = "button";
      chip.dataset.metric = item.key;
      chip.setAttribute("aria-pressed", "false");
      chip.addEventListener("click", () => {
        metric = item.key;
        for (const btn of chipButtons) {
          btn.setAttribute("aria-pressed", String(btn === chip));
        }
        valueInput.placeholder = item.hint || "Optional number";
        refresh();
      });
      chipButtons.push(chip);
      chipsBox.append(chip);
    }
    const group = element("div", "sig-field");
    group.append(element("span", "sig-label", "Category"), chipsBox);
    form.append(group);
  }

  const endField = signalField("Through (optional)", endInput);
  endField.append(spanNote);
  form.append(
    signalField("Value (optional)", valueInput),
    signalField("Note (optional)", noteInput),
    endField,
    errorNote,
    submitBtn,
  );

  for (const input of [valueInput, noteInput, endInput]) {
    input.addEventListener("input", refresh);
    input.addEventListener("change", refresh);
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const check = refresh();
    if (!check.ok) {
      return;
    }
    nav.tg.sendData(logic.signalAddMessage(
      check.start, check.end, check.metric, check.value, check.note,
    ));
  });

  if (editing) {
    const removeBtn = element("button", "sig-remove", "Remove signal");
    removeBtn.type = "button";
    let armed = false;
    let timer = null;
    function disarmRemove() {
      armed = false;
      removeBtn.classList.remove("armed");
      removeBtn.textContent = "Remove signal";
    }
    removeBtn.addEventListener("click", () => {
      if (armed) {
        clearTimeout(timer);
        disarmRemove();
        nav.tg.sendData(logic.signalRemoveMessage(iso, existing.m));
        return;
      }
      armed = true;
      removeBtn.classList.add("armed");
      removeBtn.textContent = "Tap again to remove";
      timer = setTimeout(disarmRemove, 3000);
    });
    form.append(removeBtn);
  }

  refresh();
  ui.sheetBody.append(form);
  showSheet();
}

function openWeek(monday, { allowPending = false } = {}) {
  // The week's sheet, in the box the day's sheet uses (DESIGN_calendar_week_sheet.md §2):
  // the week's grade, then each day's name above its cards.
  const week = logic.weekSheet(snapshot, monday);
  if (!week) {
    if (!allowPending) {
      return;
    }
    const status = logic.monthNote(snapshot, months[shown]);
    if (!status) {
      if (showingWeek && fromWeek === monday) {
        closeSheet();
      }
      return;
    }
    openDay = null;
    fromWeek = monday;
    showingWeek = true;
    setDayNav(null);
    ui.sheetBack.hidden = true;
    ui.sheetBack.onclick = null;
    ui.sheetTitle.textContent = `Week of ${logic.shortDay(monday)}`;
    ui.sheetBody.replaceChildren(element("p", "sheet-note", status));
    showSheet();
    return;
  }
  openDay = null;
  fromWeek = monday;
  showingWeek = true;
  setDayNav(null);
  ui.sheetBack.hidden = true;
  ui.sheetBack.onclick = null;
  ui.sheetTitle.textContent = week.title;
  ui.sheetBody.replaceChildren();
  if (week.grade.length) {
    ui.sheetBody.append(element("h3", "part", logic.AS_WRITTEN));
    const lines = element("div", "week-lines");
    for (const line of week.grade) {
      const className = ["line", line.short ? "short" : "", line.under ? "under" : ""];
      lines.append(element("p", className.join(" ").trim(), line.text));
    }
    ui.sheetBody.append(lines);
  }
  if (week.days.length) {
    ui.sheetBody.append(element("h3", "part", logic.AS_ASKED));
  }
  for (const day of week.days) {
    const head = element("div", "day-head");
    head.append(element("span", "day-name", day.name));
    if (day.metrics) {
      head.append(renderMetrics(day.metrics));
    }
    ui.sheetBody.append(head);
    for (const card of day.cards) {
      ui.sheetBody.append(renderCard(card, day.iso, monday));
    }
  }
  if (week.empty) {
    ui.sheetBody.append(element("p", "sheet-note", week.empty));
  }
  if (files && !week.now && week.grade.length) {
    const open = element("button", "full-day", "📈 Open in Progress");
    open.type = "button";
    open.addEventListener("click", () => {
      nav.openLink("progress.html", { t: "weeks", w: monday });
    });
    ui.sheetBody.append(open);
  }
  showSheet();
}

function renderCard(card, iso, monday = null) {
  // One session against what the coach last asked: its title and word, the bar of done
  // against asked, the numbers (DESIGN_calendar_week_sheet.md §3), and the short line on a
  // Planned card (DESIGN_calendar_list_view.md §3.4). A tap opens its day.
  const box = element("button", `card day-card g-${card.g}`);
  box.type = "button";
  const head = element("span", "day-card-head");
  head.append(element("span", "day-card-title", `${card.i} ${card.t}`),
              element("span", "day-card-word", card.w));
  box.append(head);
  const bar = card.b ? logic.barParts(card.b[0], card.b[1]) : null;
  if (bar) {
    const track = element("span", "bar");
    const done = element("span", "bar-done");
    done.style.flexBasis = `${bar.green * 100}%`;
    track.append(done);
    if (bar.kind) {
      const end = element("span", `bar-${bar.kind}`);
      end.style.flexBasis = `${bar.end * 100}%`;
      track.append(end);
    }
    box.append(track);
  }
  if (card.n) {
    box.append(element("span", "day-card-numbers", card.n));
  }
  if (card.sub) {
    box.append(element("span", "day-card-sub", card.sub));
  }
  box.addEventListener("click", () => {
    if (monday) {
      openCard(iso, monday);
      return;
    }
    openSheet(iso);
  });
  return box;
}

async function openCard(iso, monday) {
  // A day of the other month lives in that month's file, fetched first. Nothing opens if
  // the week's sheet was closed meanwhile; the sheet says so if the file could not be had
  // (DESIGN_calendar_week_sheet.md §6).
  const date = logic.parseDay(iso);
  const month = { year: date.getFullYear(), month: date.getMonth() };
  const key = logic.monthKey(month);
  if (snapshot.loaded[key] !== logic.LOADED) {
    await loadMonth(month);
    if (!showingWeek || fromWeek !== monday) {
      return;
    }
    if (snapshot.loaded[key] !== logic.LOADED) {
      openWeek(monday);
      ui.sheetBody.prepend(element("p", "sheet-note", logic.DAY_NOT_LOADED));
      return;
    }
  }
  openSheet(iso, monday);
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
  if (nav.canSend) {
    const ask = element("button", "full-day", "📅 Today's sessions");
    ask.type = "button";
    ask.addEventListener("click", () => nav.tg.sendData(logic.fullDayMessage(phoneDay)));
    ui.stale.append(ask);
  }
  ui.stale.hidden = false;
}

function setTab(tab) {
  if (activeTab === tab) {
    return;
  }
  activeTab = tab;
  renderMonth();
  window.scrollTo(0, 0);
}

function setSub(sub) {
  if (tappedSub === sub) {
    return;
  }
  tappedSub = sub;
  renderMonth();
  window.scrollTo(0, 0);
}

function showMonth(target) {
  ui.rangeNote.hidden = true;
  ui.rangeNote.textContent = "";
  if (target < 0 || target >= months.length) {
    return;
  }
  shown = target;
  renderMonth();
  window.scrollTo(0, 0);
  if (files) {
    loadMonth(months[shown]);
  }
}

function turn(step) {
  showMonth(shown + step);
}

function goToday() {
  showMonth(todayMonthIndex());
}

function wire() {
  ui.prev.addEventListener("click", () => turn(-1));
  ui.today.addEventListener("click", goToday);
  ui.next.addEventListener("click", () => turn(1));
  ui.tabGrid.addEventListener("click", () => setTab("grid"));
  ui.tabList.addEventListener("click", () => setTab("list"));
  ui.tabDone.addEventListener("click", () => setSub("done"));
  ui.tabPlanned.addEventListener("click", () => setSub("planned"));
  ui.dayPrev.addEventListener("click", () => stepDay(-1));
  ui.dayNext.addEventListener("click", () => stepDay(1));
  ui.sheetClose.addEventListener("click", closeSheet);
  ui.sheet.addEventListener("click", (event) => {
    if (event.target === ui.sheet) {
      closeSheet();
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
  ui.today.hidden = true;
  ui.viewTabs.hidden = true;
  ui.listSubs.hidden = true;
  ui.gridView.hidden = true;
  ui.listView.hidden = true;
  ui.problem.textContent = message;
  ui.problem.hidden = false;
}

function applyPlace(place) {
  const targetMonth = place.mo
    || (place.day ? place.day.slice(0, 7) : null)
    || (place.week ? place.week.slice(0, 7) : null);
  const placed = logic.rangePlacement(months, targetMonth);
  ui.rangeNote.textContent = placed.outOfRange ? placed.note : "";
  ui.rangeNote.hidden = !placed.outOfRange;
  shown = placed.index >= 0 ? placed.index : logic.monthOf(months, snapshot.today);
  renderHead();
  renderMonth();
  if (files) {
    loadMonth(months[shown]);
  }
  if (placed.outOfRange) {
    return;
  }
  if (place.day && logic.findMonth(months, place.day.slice(0, 7)) >= 0) {
    const dayDate = logic.parseDay(place.day);
    if (files) {
      loadMonth({ year: dayDate.getFullYear(), month: dayDate.getMonth() });
    }
    openSheet(place.day, place.week, { allowEmpty: true });
    return;
  }
  if (place.week) {
    if (files && logic.findMonth(months, place.week.slice(0, 7)) >= 0) {
      const weekDate = logic.parseDay(place.week);
      loadMonth({ year: weekDate.getFullYear(), month: weekDate.getMonth() });
    }
    openWeek(place.week, { allowPending: true });
  }
}

async function start() {
  nav = initNav({
    activeTab: "calendar",
    isSheetOpen: () => !ui.sheet.hidden,
    closeSheet: () => {
      if (!ui.sheetBack.hidden && ui.sheetBack.onclick) {
        ui.sheetBack.onclick();
        return;
      }
      closeSheet();
    },
    placeKeys: ["mo", "t", "sub", "d", "w"],
    getPlace: currentPlace,
  });
  wire();
  const place = logic.parsePlace(window.location.hash);
  activeTab = place.tab;
  tappedSub = place.sub;
  files = nav.files;
  try {
    snapshot = await logic.snapshotFromHash(window.location.hash);
  } catch (problem) {
    console.warn("the calendar could not be read", problem);
    fail("This calendar could not be read. Send any message to the bot for a fresh button.");
    return;
  }
  if (!snapshot && !files) {
    fail("Open the calendar from the bot's 🗓 Calendar button.");
    return;
  }
  if (!snapshot) {
    // Started from a tab or link with no `#c=`: load the index file first (§3.3).
    fail("Loading…");
    let index;
    try {
      index = await storage.fetchFile(files, storage.INDEX);
    } catch (problem) {
      console.warn("the index file could not be had", problem);
      fail("This could not be loaded. Try again in a moment.");
      return;
    }
    snapshot = logic.fromIndex(index);
    ui.problem.hidden = true;
    ui.viewTabs.hidden = false;
    months = logic.reachableMonths(snapshot);
    applyPlace(place);
    return;
  }
  snapshot.loaded = {};
  months = logic.reachableMonths(snapshot);
  const wantedMonth = place.mo
    || (place.day ? place.day.slice(0, 7) : null)
    || (place.week ? place.week.slice(0, 7) : null);
  const dayMonth = place.day ? place.day.slice(0, 7) : null;
  const inSnapshot = (!wantedMonth || logic.findMonth(months, wantedMonth) >= 0)
    && (!dayMonth || logic.findMonth(months, dayMonth) >= 0);
  if (files && !inSnapshot) {
    // Saved place lies outside `#c=`: wait for the index before drawing or clamping (§4).
    fail("Loading…");
    try {
      snapshot = logic.withIndex(snapshot, await storage.fetchFile(files, storage.INDEX));
      months = logic.reachableMonths(snapshot);
    } catch (problem) {
      console.warn("the index file could not be had", problem);
    }
    ui.problem.hidden = true;
    ui.viewTabs.hidden = false;
    applyPlace(place);
    return;
  }
  applyPlace(place);
  if (files) {
    loadIndex();
  }
}

start();
