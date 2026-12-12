// DOM renderer for the Calendar page's List tab (DESIGN_calendar_list_view.md §3, §6).
// Imports only pure logic modules; `calendar.js` hands in DOM helpers and callbacks.
import { AS_ASKED, STRIPS, metricClass, shortDay } from "./calendar_logic.js?v=dev";
import { cardModel, monthSummary } from "./calendar_list_logic.js?v=dev";

function renderMetricsReadout(metrics, className, element) {
  const items = [metrics.rhr, metrics.hrv].filter(Boolean);
  if (!items.length) {
    return null;
  }
  const readout = element("span", className);
  items.forEach((item, idx) => {
    if (idx > 0) {
      readout.append(" · ");
    }
    readout.append(`${item.label} `, element("span", metricClass(item), item.cell));
  });
  return readout;
}

function renderMesoBanner({ meso, index }, { element, openMeso }) {
  const label = `${meso.n} · ${shortDay(meso.s)} – ${shortDay(meso.e)}`;
  const swatch = element("span", `swatch meso-${index % STRIPS}`);
  const text = element("span", "list-meso-text", label);
  if (!openMeso) {
    const box = element("div", "list-meso");
    box.append(swatch, text);
    return box;
  }
  const btn = element("button", "list-meso");
  btn.type = "button";
  const chev = element("span", "list-chev", "›");
  chev.setAttribute("aria-hidden", "true");
  btn.append(swatch, text, chev);
  btn.addEventListener("click", () => openMeso(meso));
  return btn;
}

function renderSetsBlock(item, gym, { element, openGym }) {
  const details = element("details", "list-sets");
  details.append(element("summary", "list-sets-summary", item.card.sets.h));
  const body = element("div", "list-sets-body");
  for (const row of item.card.sets.rows || []) {
    body.append(element("p", "line list-sets-row", row));
  }
  if (item.showGym) {
    const open = element("button", "full-day list-gym-btn", "🏋️ Open the gym log");
    open.type = "button";
    open.addEventListener("click", () => openGym(gym));
    body.append(open);
  }
  details.append(body);
  return details;
}

function renderDayCard(model, deps) {
  const { element, openSheet, renderCard } = deps;
  const dayNode = element("section", model.meso ? "list-day has-meso" : "list-day");
  if (model.meso) {
    const deload = model.meso.deload ? " deload" : "";
    const bar = element("span", `list-meso-bar meso-${model.meso.index % STRIPS}${deload}`);
    bar.setAttribute("aria-hidden", "true");
    dayNode.append(bar);
  }

  const head = element("button", model.compact ? "list-rest" : "list-day-head");
  head.type = "button";
  const labelHost = model.compact ? element("span", "list-rest-text") : head;
  const labelClass = model.isToday ? "list-day-label list-today" : "list-day-label";
  labelHost.append(element("span", labelClass, model.label));
  if (model.badges.length) {
    if (model.compact) {
      labelHost.append(" ");
    }
    labelHost.append(element("span", "list-badges", model.badges.join(" ")));
  }
  if (model.meso && model.meso.deload) {
    if (model.compact) {
      labelHost.append(" ");
    }
    labelHost.append(element("span", "list-deload", "Deload"));
  }
  if (model.compact) {
    const rest = model.cards[0];
    labelHost.append(` · ${rest.i} ${rest.t} · `,
                     element("span", `list-rest-word g-${rest.g}`, rest.w));
    if (model.metrics) {
      const readout = renderMetricsReadout(model.metrics, "list-rest-metrics", element);
      if (readout) {
        labelHost.append(readout);
      }
    }
    head.append(labelHost);
  } else if (model.metrics) {
    const readout = renderMetricsReadout(model.metrics, "list-day-metrics", element);
    if (readout) {
      head.append(readout);
    }
  }
  const chev = element("span", "list-chev", "›");
  chev.setAttribute("aria-hidden", "true");
  head.append(chev);
  head.addEventListener("click", () => openSheet(model.iso));
  dayNode.append(head);

  for (const goal of model.goals) {
    dayNode.append(element("p", "list-goal", goal));
  }
  for (const note of model.changes) {
    dayNode.append(element("p", "list-change", note));
  }
  if (model.compact) {
    return dayNode;
  }

  for (const item of model.items) {
    const { card } = item;
    dayNode.append(renderCard(card, model.iso));
    if (Array.isArray(card.m) && card.m.length) {
      const chips = element("div", "list-chips");
      for (const chip of card.m) {
        chips.append(element("span", "list-chip", chip));
      }
      dayNode.append(chips);
    }
    if (item.showSets) {
      dayNode.append(renderSetsBlock(item, model.gym, deps));
    }
  }
  return dayNode;
}

export function renderList(container, snapshot, state, deps) {
  const { element } = deps;
  container.replaceChildren();
  if (state.note) {
    container.append(element("p", "end-note", state.note));
    return;
  }
  const dates = state.sub === "planned" ? state.planned : state.done;
  const models = dates.map((iso) => cardModel(snapshot, iso, state.sub));
  const summary = monthSummary(models, state.sub);
  if (summary) {
    container.append(element("p", "list-summary", summary));
  }
  if (state.sub === "done" && models.length) {
    container.append(element("h3", "part list-part", AS_ASKED));
  }
  let lastMeso = null;
  for (const model of models) {
    const mesoKey = model.meso ? `${model.meso.meso.s}..${model.meso.meso.e}` : null;
    if (model.meso && mesoKey !== lastMeso) {
      container.append(renderMesoBanner(model.meso, deps));
    }
    lastMeso = mesoKey;
    container.append(renderDayCard(model, deps));
  }
  if (state.endNote) {
    container.append(element("p", "end-note", state.endNote));
  }
}
