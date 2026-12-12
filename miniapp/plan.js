// The "Goals & plan" page's DOM layer (DESIGN_calendar_miniapp.md §3.7): it draws the
// snapshot the bot packed into the address, draws again from the plan file when it arrives
// (DESIGN_miniapp_storage.md §7.2), and shows the Guidelines tab when the plan file carries
// `docs` (DESIGN_science_page.md §3). "?v=dev" becomes the commit at deploy.
import * as calendar from "./calendar_logic.js?v=dev";
import * as logic from "./plan_logic.js?v=dev";
import * as science from "./science_logic.js?v=dev";
import * as storage from "./storage.js?v=dev";

const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
// `telegram-web-app.js` loads in a plain browser too, and there it reports platform "unknown".
const inTelegram = Boolean(tg && tg.platform && tg.platform !== "unknown");

const ui = {
  back: document.getElementById("back"),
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
const state = { tab: "plan", docs: [], docIndex: 0, parsed: null };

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

function openSheet(row) {
  const found = logic.rowSheet(row);
  ui.sheetTitle.textContent = found.title;
  ui.sheetBody.replaceChildren();
  for (const line of found.lines) {
    ui.sheetBody.append(element("p", "line", line));
  }
  ui.sheet.hidden = false;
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
  ui.plan.replaceChildren();
  let match = null;
  for (const row of logic.planRows(snapshot)) {
    if (row.kind === "today") {
      const today = element("li", "plan-today", `Today, ${calendar.shortDay(row.date)}`);
      today.prepend(rail(row));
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
        name.append(element("span", "plan-aim", `🏋️ strength ${row.aim}s`));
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
    if (!match && target && row.kind === "meso" && row.date === target) {
      match = { row, button };
    }
  }
  return match;
}

// ---------------------------------------------------------------------------------------
// Guidelines tab (DESIGN_science_page.md §3).
// ---------------------------------------------------------------------------------------

function appendInline(parent, tokens) {
  for (const tok of tokens) {
    if (tok.kind === "text") {
      parent.append(document.createTextNode(tok.text));
      continue;
    }
    if (tok.kind === "code") {
      parent.append(element("code", "", tok.text));
      continue;
    }
    if (tok.kind === "link") {
      const a = element("a");
      a.href = tok.url;
      a.target = "_blank";
      a.rel = "noopener";
      appendInline(a, tok.children);
      if (inTelegram && typeof tg.openLink === "function") {
        a.addEventListener("click", (event) => {
          event.preventDefault();
          tg.openLink(tok.url);
        });
      }
      parent.append(a);
      continue;
    }
    const node = element(tok.kind === "strong" ? "strong" : "em");
    appendInline(node, tok.children);
    parent.append(node);
  }
}

function renderList(block) {
  const list = element(block.ordered ? "ol" : "ul");
  for (const item of block.items) {
    const li = element("li");
    appendInline(li, item.children);
    for (const sub of item.nested) {
      li.append(renderList(sub));
    }
    list.append(li);
  }
  return list;
}

function renderBlock(block) {
  if (block.kind === "heading") {
    const h = element(`h${block.level}`, "md-h");
    h.id = block.id;
    appendInline(h, block.children);
    return h;
  }
  if (block.kind === "paragraph") {
    const p = element("p");
    appendInline(p, block.children);
    return p;
  }
  if (block.kind === "list") {
    return renderList(block);
  }
  if (block.kind === "quote") {
    const quote = element("blockquote");
    for (const para of block.paragraphs) {
      const p = element("p");
      appendInline(p, para);
      quote.append(p);
    }
    return quote;
  }
  if (block.kind === "hr") {
    return element("hr");
  }
  if (block.kind === "code") {
    const pre = element("pre");
    pre.append(element("code", "", block.text));
    return pre;
  }
  const wrap = element("div", "md-table-wrap");
  const table = element("table");
  const thead = element("thead");
  const headRow = element("tr");
  for (const cell of block.headers) {
    const th = element("th");
    appendInline(th, cell);
    headRow.append(th);
  }
  thead.append(headRow);
  table.append(thead);
  const tbody = element("tbody");
  for (const row of block.rows) {
    const tr = element("tr");
    for (const cell of row) {
      const td = element("td");
      appendInline(td, cell);
      tr.append(td);
    }
    tbody.append(tr);
  }
  table.append(tbody);
  wrap.append(table);
  return wrap;
}

function openDocSheet() {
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
      ui.sheet.hidden = true;
      renderScience();
      window.scrollTo(0, 0);
    });
    li.append(btn);
    list.append(li);
  });
  ui.sheetBody.append(list);
  ui.sheet.hidden = false;
}

function openTocSheet() {
  if (!state.parsed) {
    return;
  }
  ui.sheetTitle.textContent = "Sections";
  ui.sheetBody.replaceChildren();
  const list = element("ul", "toc-list");
  for (const h of state.parsed.headings) {
    const li = element("li");
    const btn = element("button", `toc-item toc-l${h.level}`, h.text);
    btn.type = "button";
    btn.addEventListener("click", () => {
      ui.sheet.hidden = true;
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
  for (const block of state.parsed.blocks) {
    article.append(renderBlock(block));
  }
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
  ui.back.addEventListener("click", () => window.history.back());
  ui.tocBtn.addEventListener("click", openTocSheet);
  ui.sheetClose.addEventListener("click", () => { ui.sheet.hidden = true; });
  ui.sheet.addEventListener("click", (event) => {
    if (event.target === ui.sheet) {
      ui.sheet.hidden = true;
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
  if (tg) {
    tg.ready();
    tg.expand();
  }
  wire();
  const hash = window.location.hash;
  const target = logic.wantedMeso(hash);
  const files = storage.storageFromHash(hash);
  // Opened from a Calendar legend mesocycle: show Back and wait for the plan file
  // (DESIGN_calendar_clickable_meso.md §3.2).
  ui.back.hidden = !target;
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
      fail("The plan could not be loaded. Go back and tap again in a moment.");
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
