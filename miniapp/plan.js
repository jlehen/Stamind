// The "Goals & plan" page's DOM layer (DESIGN_calendar_miniapp.md §3.7): it draws the
// snapshot the bot packed into the address, draws again from the plan file when it arrives
// (DESIGN_miniapp_storage.md §7.2), and shows the Guidelines tab when the plan file carries
// `docs` (DESIGN_science_page.md §3). "?v=dev" becomes the commit at deploy.
import * as calendar from "./calendar_logic.js?v=dev";
import { appendMarkdownBlocks, renderMarkdown } from "./md_dom.js?v=dev";
import { element } from "./dom.js?v=dev";
import * as logic from "./plan_logic.js?v=dev";
import * as science from "./science_logic.js?v=dev";
import * as storage from "./storage.js?v=dev";
import { initNav } from "./nav.js?v=dev";

let nav = null;

const ui = {
  tabs: document.getElementById("tabs"),
  stamp: document.getElementById("stamp"),
  tocBtn: document.getElementById("toc-btn"),
  planView: document.getElementById("plan-view"),
  plan: document.getElementById("plan"),
  scienceView: document.getElementById("science-view"),
  problem: document.getElementById("problem"),
  sheet: document.getElementById("row-sheet"),
  sheetTitle: document.getElementById("sheet-title"),
  sheetBody: document.getElementById("sheet-body"),
  sheetClose: document.getElementById("sheet-close"),
};

// The calendar's strip colours, numbered along the same list of mesocycles (§4).
const STRIPS = 6;
const TABS = [{ key: "plan", label: "Plan" }, { key: "guidelines", label: "Guidelines" }];
const state = { tab: "plan", docs: [], docIndex: 0, parsed: null, today: "", openRow: null };

function currentPlace() {
  if (ui.sheet.hidden || !state.openRow) {
    return {};
  }
  if (state.openRow.kind === "meso") {
    return { m: state.openRow.date };
  }
  if (state.openRow.kind === "goal") {
    return { goal: state.openRow.date };
  }
  return {};
}

function closeSheet() {
  state.openRow = null;
  ui.sheet.hidden = true;
  if (nav) {
    nav.syncBack();
  }
}

function appendSheetButton(label, targetPage, params) {
  const btn = element("button", "full-day", label);
  btn.type = "button";
  btn.addEventListener("click", () => nav.openLink(targetPage, params));
  ui.sheetBody.append(btn);
}

function openSheet(row) {
  state.openRow = row;
  const found = logic.rowSheet(row);
  ui.sheetTitle.textContent = found.title;
  ui.sheetBody.replaceChildren();
  for (const line of found.lines) {
    ui.sheetBody.append(element("p", "line", line));
  }
  if ((found.markdown || "").trim()) {
    if (found.lines.length) {
      ui.sheetBody.append(element("hr", "sheet-divider"));
    }
    if (found.markdownHeading) {
      ui.sheetBody.append(element("h3", "part", found.markdownHeading));
    }
    ui.sheetBody.append(renderMarkdown(found.markdown, "md md-sheet"));
  }
  if (nav && nav.files) {
    if (row.kind === "meso") {
      const month = logic.mesoCalendarLink(row, state.today);
      if (month) {
        appendSheetButton("🗓 Open in Calendar", "calendar.html", { mo: month });
      }
      const recordStart = logic.mesoRecordLink(row);
      if (recordStart) {
        appendSheetButton("📈 Its record", "progress.html", { t: "mesocycles", m: recordStart });
      }
    } else if (row.kind === "goal") {
      const day = logic.goalCalendarLink(row, state.today);
      if (day) {
        appendSheetButton("🗓 Open the day", "calendar.html", { d: day });
      }
    }
  }
  ui.sheet.hidden = false;
  if (nav) {
    nav.syncBack();
  }
}

function rail(row) {
  // The row's stretch of the rail; none outside every mesocycle, where the grey line shows.
  if (!row.rail) {
    return "";
  }
  const done = row.rail.done ? " done" : "";
  const deload = row.rail.deload ? " deload" : "";
  return element("span", `rail meso-${row.rail.index % STRIPS}${done}${deload}`);
}

function renderPlan(snapshot, target = null) {
  state.today = snapshot.today || "";
  ui.plan.replaceChildren();
  let match = null;
  for (const row of logic.planRows(snapshot)) {
    if (row.kind === "today") {
      const today = element("li", "plan-today");
      today.append(rail(row));
      if (nav && nav.files) {
        const btn = element("button", "plan-today-link");
        btn.type = "button";
        const chev = element("span", "list-chev", "›");
        chev.setAttribute("aria-hidden", "true");
        btn.append(element("span", "", `Today, ${calendar.shortDay(row.date)}`), chev);
        btn.addEventListener("click", () => nav.openLink("calendar.html", { d: row.date }));
        today.append(btn);
      } else {
        today.append(`Today, ${calendar.shortDay(row.date)}`);
      }
      ui.plan.append(today);
      continue;
    }
    // A deload is a row of its own that cannot be tapped, like today's
    // (DESIGN_deload_weeks.md §11.1).
    if (row.kind === "deload") {
      const deload = element("li", row.done ? "plan-deload done" : "plan-deload", row.text);
      deload.prepend(rail(row));
      ui.plan.append(deload);
      continue;
    }
    // A mesocycle is a stretch of the timeline's rail in its strip colour; a goal is a
    // marker on the rail.
    const item = element("li");
    const button = element("button", row.done ? "plan-row done" : "plan-row");
    button.type = "button";
    button.append(rail(row));
    if (row.kind === "meso") {
      const name = element("span", "plan-name", row.name);
      // What the plan wants of strength in it (DESIGN_strength_season.md §6).
      if (row.aim) {
        name.append(element("span", "plan-aim", `🏋️ strength ${row.aim}`));
      }
      button.append(name);
      button.append(element("span", "plan-when", row.span));
    } else {
      let nodeIcon = "🎯";
      if (row.calledOff) {
        nodeIcon = "🚫";
      } else if (row.done) {
        nodeIcon = "✅";
      }
      button.append(element("span", "node", nodeIcon));
      button.append(element("span", "plan-name goal-name", row.text));
    }
    button.addEventListener("click", () => openSheet(row));
    item.append(button);
    ui.plan.append(item);
    if (!match && target) {
      if (target.meso && row.kind === "meso" && row.date === target.meso) {
        match = { row, button };
      } else if (!target.meso && target.goal && row.kind === "goal" && row.date === target.goal) {
        match = { row, button };
      }
    }
  }
  return match;
}

// ---------------------------------------------------------------------------------------
// Guidelines tab (DESIGN_science_page.md §3).
// ---------------------------------------------------------------------------------------

function openDocSheet() {
  state.openRow = null;
  ui.sheetTitle.textContent = "Guidelines";
  ui.sheetBody.replaceChildren();
  const list = element("ul", "toc-list");
  state.docs.forEach((doc, index) => {
    const li = element("li");
    const btn = element("button", "toc-item", science.docTitle(doc.name, doc.body));
    btn.type = "button";
    if (index === state.docIndex) {
      btn.setAttribute("aria-current", "true");
    }
    btn.addEventListener("click", () => {
      state.docIndex = index;
      closeSheet();
      renderScience();
      window.scrollTo(0, 0);
    });
    li.append(btn);
    list.append(li);
  });
  ui.sheetBody.append(list);
  ui.sheet.hidden = false;
  if (nav) {
    nav.syncBack();
  }
}

function openTocSheet() {
  if (!state.parsed) {
    return;
  }
  state.openRow = null;
  ui.sheetTitle.textContent = "Sections";
  ui.sheetBody.replaceChildren();
  const list = element("ul", "toc-list");
  for (const h of state.parsed.headings) {
    const li = element("li");
    const btn = element("button", `toc-item toc-l${h.level}`, h.text);
    btn.type = "button";
    btn.addEventListener("click", () => {
      closeSheet();
      const target = document.getElementById(h.id);
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
    li.append(btn);
    list.append(li);
  }
  ui.sheetBody.append(list);
  ui.sheet.hidden = false;
  if (nav) {
    nav.syncBack();
  }
}

function renderScience() {
  const doc = state.docs[state.docIndex] || state.docs[0];
  if (!doc) {
    return;
  }
  state.parsed = science.parseMarkdown(doc.body);
  ui.scienceView.replaceChildren();
  if (state.docs.length > 1) {
    const label = `📄 ${science.docTitle(doc.name, doc.body)} ▾`;
    const picker = element("button", "doc-picker", label);
    picker.type = "button";
    picker.addEventListener("click", openDocSheet);
    ui.scienceView.append(picker);
  }
  const article = element("article", "md");
  appendMarkdownBlocks(article, state.parsed.blocks, { headingIds: true });
  ui.scienceView.append(article);
  ui.tocBtn.hidden = state.parsed.headings.length < 2;
}

function renderTabs() {
  ui.tabs.replaceChildren();
  for (const tab of TABS) {
    const btn = element("button", "choice", tab.label);
    btn.type = "button";
    btn.setAttribute("aria-pressed", String(tab.key === state.tab));
    btn.addEventListener("click", () => selectTab(tab.key));
    ui.tabs.append(btn);
  }
}

function selectTab(tab) {
  state.tab = tab;
  renderTabs();
  const showScience = tab === "guidelines";
  ui.planView.hidden = showScience;
  ui.scienceView.hidden = !showScience;
  if (showScience) {
    renderScience();
  } else {
    ui.tocBtn.hidden = true;
  }
  window.scrollTo(0, 0);
}

function wire() {
  ui.tocBtn.addEventListener("click", openTocSheet);
  ui.sheetClose.addEventListener("click", closeSheet);
  ui.sheet.addEventListener("click", (event) => {
    if (event.target === ui.sheet) {
      closeSheet();
    }
  });
}

function fail(message) {
  ui.planView.hidden = true;
  ui.scienceView.hidden = true;
  ui.problem.textContent = message;
  ui.problem.hidden = false;
}

async function start() {
  nav = initNav({
    page: "plan",
    isSheetOpen: () => !ui.sheet.hidden,
    closeSheet,
    placeKeys: ["m", "goal"],
    getPlace: currentPlace,
  });
  wire();
  const hash = window.location.hash;
  const target = { meso: logic.wantedMeso(hash), goal: logic.wantedGoal(hash) };
  const files = nav.files;
  let snapshot;
  try {
    snapshot = await calendar.snapshotFromHash(hash);
  } catch (problem) {
    console.warn("the plan could not be read", problem);
    fail("This page could not be read. Send any message to the bot for a fresh button.");
    return;
  }
  if (!snapshot && !files) {
    fail("Open this page from the bot's 🎯 Goals & plan button.");
    return;
  }
  if (snapshot) {
    ui.stamp.textContent = calendar.stamp(snapshot.at);
    renderPlan(snapshot);
  } else {
    ui.planView.hidden = true;
    ui.problem.textContent = "Loading…";
    ui.problem.hidden = false;
  }
  if (!files) {
    return;
  }
  let file;
  try {
    file = await storage.fetchFile(files, storage.PLAN);
  } catch (problem) {
    console.warn("the plan file could not be had", problem);
    if (!snapshot) {
      fail("The plan could not be loaded. Try again in a moment.");
    }
    return;
  }
  const at = snapshot ? calendar.later(snapshot.at, file.at) : file.at;
  ui.stamp.textContent = calendar.stamp(at);
  ui.planView.hidden = false;
  ui.problem.hidden = true;
  if (Array.isArray(file.docs) && file.docs.length > 0) {
    state.docs = file.docs;
    ui.tabs.hidden = false;
    renderTabs();
  }
  const match = renderPlan({ ...file, at }, target);
  if (match) {
    match.button.scrollIntoView({ block: "center" });
    openSheet(match.row);
  }
}

start();
