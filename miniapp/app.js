// The gym logger's DOM layer (DESIGN_gym_logger.md §1): it draws the session, and hands every
// tap to `logic.js`, which owns the state and the two payloads.
// "?v=dev" becomes the commit at deploy, like the addresses in index.html (§2).
import * as logic from "./logic.js?v=dev";
import { element as el } from "./dom.js?v=dev";
import { toMarkdown } from "./markdown.js?v=dev";
import { savedStrengthView, store } from "./device_storage.js?v=dev";
import * as lines from "./strength_lines.js?v=dev";
import * as storage from "./storage.js?v=dev";
import { initNav } from "./nav.js?v=dev";

let nav = null;

const ui = {
  head: document.getElementById("head"),
  foot: document.querySelector(".foot"),
  title: document.getElementById("title"),
  day: document.getElementById("day"),
  tally: document.getElementById("tally"),
  headNotes: document.getElementById("head-notes"),
  openedNote: document.getElementById("opened-note"),
  changedNote: document.getElementById("changed-note"),
  edit: document.getElementById("edit"),
  clocks: document.getElementById("clocks"),
  totalValue: document.getElementById("total-value"),
  restValue: document.getElementById("rest-value"),
  rest: document.getElementById("rest"),
  startClock: document.getElementById("start-clock"),
  undo: document.getElementById("undo"),
  order: document.getElementById("order"),
  orderSheet: document.getElementById("order-sheet"),
  orderRows: document.getElementById("order-rows"),
  orderClose: document.getElementById("order-close"),
  orderTrade: document.getElementById("order-trade"),
  orderMove: document.getElementById("order-move"),
  orderHint: document.getElementById("order-hint"),
  orderEnd: document.getElementById("order-end"),
  resetClock: document.getElementById("reset-clock"),
  resumeClock: document.getElementById("resume-clock"),
  cards: document.getElementById("cards"),
  sessionNote: document.getElementById("session-note"),
  addExercise: document.getElementById("add-exercise"),
  exportMd: document.getElementById("export-md"),
  exportLlm: document.getElementById("export-llm"),
  importText: document.getElementById("import-text"),
  finish: document.getElementById("finish"),
  sent: document.getElementById("sent"),
  reset: document.getElementById("reset"),
  searchSheet: document.getElementById("search-sheet"),
  historySheet: document.getElementById("history-sheet"),
  historyTitle: document.getElementById("history-title"),
  historyBody: document.getElementById("history-body"),
  historyClose: document.getElementById("history-close"),
  searchTitle: document.getElementById("search-title"),
  searchInput: document.getElementById("search-input"),
  searchAll: document.getElementById("search-all"),
  searchAllRow: document.getElementById("search-all-row"),
  searchFilter: document.getElementById("search-filter"),
  searchResults: document.getElementById("search-results"),
  searchClose: document.getElementById("search-close"),
  outputSheet: document.getElementById("output-sheet"),
  outputTitle: document.getElementById("output-title"),
  outputHint: document.getElementById("output-hint"),
  outputNote: document.getElementById("output-note"),
  outputText: document.getElementById("output-text"),
  outputCopy: document.getElementById("output-copy"),
  outputRetry: document.getElementById("output-retry"),
  outputClose: document.getElementById("output-close"),
  importSheet: document.getElementById("import-sheet"),
  importNote: document.getElementById("import-note"),
  importInput: document.getElementById("import-input"),
  importError: document.getElementById("import-error"),
  importSend: document.getElementById("import-send"),
  importClose: document.getElementById("import-close"),
};

// The 4,096-byte cap on one `sendData` message, in the digits the athlete reads (§4).
const LIMIT = logic.MAX_LOG_BYTES.toLocaleString("en-US");

// How long the page waits for Telegram to take the log and close the app, and what it says
// when that does not happen. A slow phone can still be closing, so the words allow for a log
// that did arrive, and Retry is safe because the bot replaces the earlier log (§1).
const SEND_WATCHDOG_MS = 2000;
const SEND_FAILED = "Telegram has not closed the page, so the log may not have reached the bot. "
  + "Tap Retry. Sending twice is safe: the bot keeps the last one.";

let catalog = [];
// The session decoded from the URL once on start-up, reused by Start over (§3).
let initialSession = null;
// The exercises whose photos are open. Not saved: they close when the page reloads.
const photosOpen = new Set();
let state = null;
// What Undo takes back, oldest first (`logic.record`). Saved beside the state.
let history = [];
let storeKey = "";
// The log the calendar opened the page on, or null in the gym (§8). Such a page shows what the
// bot holds, so it reads nothing from the phone and saves nothing on it.
let opened = null;
// Whether this page shows the coming gym session (`#z=` or matching `gym=` day), and whether
// this page itself turned Telegram's closing guard on (DESIGN_page_navigation.md §3.7).
let isComing = false;
let closingEnabledOnPage = false;
// Whether the cards are read-only: an opened log is, until Edit.
let locked = false;
const OPENED_LOCKED = "This is the log the bot holds for this session. Tap Edit to change it.";
const OPENED_EDITING = "Send again replaces the log the bot holds. A change you do not send is "
  + "lost when the page closes.";
const SESSION_CHANGED = "Your session changed since you started. Start over loads the new one; "
  + "Undo brings these cards back.";
const IMPORT_PLACEHOLDER = [
  "Goblet squat 1x8 @ 20, 3x8-10 @ 32 kg — 2 RIR",
  "Pull up 3x6",
  "Plank 2x45 s (optional)",
  "Superset the first two.",
].join("\n");
// What the search sheet is for: "swap" (the card's Replace) or "insert" the card at
// `searchIndex`, or "add" one; "replace" the movement `searchPart` of that card, or "chain" a
// pick after it.
let searchMode = "add";
let searchIndex = null;
let searchPart = null;
// What Replace and a chip's Replace search within: null, or `{ keep, words }` (logic.js).
let searchScope = null;
// The lifts file, null until it arrives; it is never waited for (DESIGN_strength_progress.md
// §4.2). `lastLifted` is each exercise's last time, which Replace's Done before shows, and
// `grouping` the one last picked on the Strength tab.
let lifts = null;
let lastLifted = new Map();
let grouping = "movement";
// The scheduled session's LLM prompt from the encrypted month file (DESIGN_gym_llm_export.md §5.2).
let monthExport = null;
// The chip whose three buttons show, `{ card, part }`, or null. Not saved.
let openChip = null;
// The button waiting for its second tap (`{ key, off }`), or null, and the timer that lets it
// go (§1): a card's ✕ (3 s) or a header action button (1 s). Not saved.
let armed = null;
let armedTimer = 0;
const ARMED_MS = 3000;
const ACT_ARMED_MS = 1000;
// In the Order sheet: whether two taps move the first card above the second ("Move above") or
// make the two trade places, the id of the card waiting for its second tap, or null, and the
// ids of the cards the last tap moved. Not saved.
let orderMoves = false;
let orderPicked = null;
let orderSwapped = [];

// ---------------------------------------------------------------------------------------
// Saving, in the phone's storage the Progress page shares (`device_storage.js`, §1).
// ---------------------------------------------------------------------------------------

// The state keys the page saved, since DeviceStorage cannot list its keys (§1).
const DAYS_KEY = "stamind-gym-days";

function persist() {
  if (opened || (nav && nav.context.ro)) {
    return;
  }
  store.set(storeKey, JSON.stringify(state));
  store.set(`${storeKey}-undo`, JSON.stringify(history));
}

// ---------------------------------------------------------------------------------------
// Applying a change. `apply` redraws, `applyQuiet` does not, because a redraw triggered by a
// field losing focus would replace the button the tap was heading for. Both record the change
// for Undo, under the card it was made on (`card`, its id) or under the page (null). Both, and
// an undo, close the open chip box: its place in the card may now hold another movement. Every
// change lets an armed ✕ go.
// ---------------------------------------------------------------------------------------

function remember(after, card) {
  if (after !== state) {
    history = logic.record(history, state, card);
  }
  state = after;
  openChip = null;
  disarm();
  persist();
}

function apply(after, card = null) {
  remember(after, card);
  render();
}

function applyQuiet(after, card = null) {
  remember(after, card);
  tick();
}

// Undo neither takes back a Finish nor brings it back (§1), so Finish and Resume go around the
// history.
function applyUnrecorded(after) {
  state = after;
  disarm();
  persist();
  render();
}

function undo(result) {
  if (!result) {
    return;
  }
  state = result.state;
  history = result.history;
  openChip = null;
  disarm();
  persist();
  render();
}

// ---------------------------------------------------------------------------------------
// Small DOM builders.
// ---------------------------------------------------------------------------------------

function button(label, className, onClick) {
  const node = el("button", className, label);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

// ---------------------------------------------------------------------------------------
// Drawing.
// ---------------------------------------------------------------------------------------

function render() {
  ui.title.textContent = state.t;
  ui.day.textContent = `for ${logic.formatDay(state.d)}`;
  ui.headNotes.textContent = state.notes || "";
  ui.headNotes.hidden = !state.notes;
  const changed = !opened && logic.sessionChanged(state, initialSession);
  ui.changedNote.textContent = changed ? SESSION_CHANGED : "";
  ui.changedNote.hidden = !changed;
  if (ui.sessionNote.value !== state.note) {
    ui.sessionNote.value = state.note;
  }
  ui.cards.replaceChildren(...state.x.map(exerciseCard));
  const finished = Boolean(state.finishedAt);
  ui.sent.hidden = !finished;
  if (finished) {
    ui.sent.textContent = `Sent at ${logic.formatClock(state.finishedAt)}. You can still edit: `
      + "Send again replaces that log.";
  }
  setFinishLabel(finished ? "Send again" : "Finish");
  ui.undo.disabled = !history.length;
  // Hidden until the first drawing, which has the state and the exercises' words.
  ui.order.hidden = false;
  ui.addExercise.hidden = false;
  renderOrder();
  renderOpened();
  tick();
}

// A log opened from the calendar (§8): its own two buttons and its note, the cards out of reach
// while it is locked, and Telegram's bottom button only once Edit unlocked it.
function renderOpened() {
  if (!opened) {
    return;
  }
  document.body.classList.toggle("locked", locked);
  ui.cards.inert = locked;
  ui.sessionNote.disabled = locked;
  ui.edit.textContent = locked ? "✏️ Edit" : "🔒 Lock";
  ui.openedNote.textContent = locked ? OPENED_LOCKED : OPENED_EDITING;
  ui.sent.hidden = true;
  syncMainButton();
}

function hasOpenSheet() {
  return !ui.searchSheet.hidden || !ui.outputSheet.hidden || !ui.orderSheet.hidden
    || !ui.historySheet.hidden || !ui.importSheet.hidden;
}

function closeOpenSheet() {
  if (!ui.searchSheet.hidden) {
    closeSearch();
  } else if (!ui.orderSheet.hidden) {
    showOrder(false);
  } else if (!ui.historySheet.hidden) {
    closeHistory();
  } else if (!ui.importSheet.hidden) {
    closeImport();
  } else if (!ui.outputSheet.hidden) {
    ui.outputSheet.hidden = true;
    syncMainButton();
  }
}

// Telegram's bottom button is not part of the page, so a sheet does not cover it: it hides
// while a sheet is up, and on an opened log while it is locked (§1, §8).
function syncMainButton() {
  if (nav) {
    nav.syncBack();
  }
  if (!nav || !nav.canSend) {
    return;
  }
  if (hasOpenSheet() || (opened && locked)) {
    nav.tg.MainButton.hide();
  } else {
    nav.tg.MainButton.show();
  }
}

function setFinishLabel(label) {
  ui.finish.textContent = label;
  if (nav && nav.canSend) {
    nav.tg.MainButton.setText(label);
  }
}

function exerciseCard(exercise, xi) {
  const card = el("section", "card");
  const id = exercise.id;

  const head = el("div", "card-head");
  const name = el("div", "card-name");
  const words = logic.wordsOf(catalog, exercise.n);
  name.append(cardTitle(exercise, xi));
  name.append(el("div", "card-pres",
    logic.prescriptionLine(exercise, logic.perSideOf(catalog, exercise.n))));
  const cue = logic.cueOf(exercise);
  if (cue) {
    name.append(el("div", "card-cue", cue));
  }
  head.append(name);
  const photos = logic.photosOf(catalog, exercise.n);
  head.append(cardMoves(exercise, xi, words, photos.length > 0));
  card.append(head);

  if (photosOpen.has(exercise.n)) {
    const strip = el("div", "photos");
    for (const address of photos) {
      const photo = el("img");
      photo.src = address;
      photo.alt = `${words}, photo`;
      photo.loading = "lazy";
      strip.append(photo);
    }
    card.append(strip);
  }

  // The main rows are numbered from 1; a warm-up row reads "W" (§1).
  let number = 0;
  exercise.sets.forEach((set, si) => {
    if (!set.w) {
      number += 1;
    }
    card.append(setRow(exercise, xi, set, si, number));
  });

  const tools = el("div", "tools");
  const undoCard = button("↶", "pill undo", () => undo(logic.undoCard(history, state, id)));
  undoCard.disabled = !logic.canUndoCard(history, id);
  undoCard.setAttribute("aria-label", `Undo the last change to ${words}`);
  tools.append(undoCard);
  tools.append(...setButtons(xi, id));
  tools.append(button("⤵ Insert", "pill", () => openSearch("insert", xi)));
  card.append(tools);

  const note = el("input", "note");
  note.type = "text";
  note.placeholder = "Note on this exercise";
  note.value = exercise.note || "";
  note.addEventListener("change",
    () => applyQuiet(logic.setExerciseNote(state, xi, note.value), id));
  card.append(note);
  return card;
}

// The buttons that act on the whole card, beside its name: ↑ ↓ over ⇆ ✕, then 📷 over 🕘 in a
// column of their own (§1, DESIGN_strength_progress.md §4.2). Their places are `.moves` grid
// areas (style.css); 🕘 shows once the lifts file has arrived.
function cardMoves(exercise, xi, words, hasPhotos) {
  const moves = el("div", "moves");
  moves.append(iconButton("🕘", "hist", `What you did lately like ${words}`,
                          () => openHistory(xi)));
  if (hasPhotos) {
    moves.classList.add("with-photos");
    const shown = photosOpen.has(exercise.n);
    const verb = shown ? "Hide" : "Show";
    const pic = iconButton("📷", "pic", `${verb} the photos of ${words}`,
                           () => togglePhotos(exercise.n));
    pic.setAttribute("aria-pressed", String(shown));
    moves.append(pic);
  }
  moves.append(
    iconButton("↑", "up", `Move ${words} up`, () => apply(logic.moveExercise(state, xi, -1))),
    iconButton("↓", "down", `Move ${words} down`,
               () => apply(logic.moveExercise(state, xi, 1))),
    iconButton("⇆", "replace", `Replace ${words}`, () => openSearch("swap", xi)),
    delButton(xi, exercise.id, words),
  );
  return moves;
}

function iconButton(icon, kind, label, onClick) {
  const node = button(icon, `move ${kind}`, onClick);
  node.setAttribute("aria-label", label);
  return node;
}

// ✕ takes two taps: the first arms it, the second deletes the card, one step for the header's
// Undo (§1).
function delButton(xi, id, words) {
  const del = button("✕", "move del", () => {
    if (!armed || armed.key !== id) {
      arm(id, () => {
        const live = ui.cards.querySelector(".del.armed");
        if (live) {
          drawDel(live, false);
        }
      }, ARMED_MS);
      drawDel(del, true);
      return;
    }
    apply(logic.removeExercise(state, xi));
  });
  del.dataset.words = words;
  drawDel(del, Boolean(armed) && armed.key === id);
  return del;
}

// The sticky header's reset and resume buttons (Reset timer, Resume timer, Start over) take
// two taps within 1 s, like a card's ✕, so brushing them while scrolling never triggers them
// by mistake; Undo, Order, Start, and Edit stay single-tap (§1).
function onHeaderTap(node, action) {
  node.addEventListener("click", () => {
    if (!armed || armed.key !== node) {
      arm(node, () => node.classList.remove("armed"), ACT_ARMED_MS);
      node.classList.add("armed");
      return;
    }
    disarm();
    action();
  });
}

// Arming and letting go change the button in place: a redraw would replace the number field the
// athlete may be typing in.
function arm(key, off, ms) {
  disarm();
  armed = { key, off };
  armedTimer = window.setTimeout(disarm, ms);
}

function disarm() {
  window.clearTimeout(armedTimer);
  if (!armed) {
    return;
  }
  const { off } = armed;
  armed = null;
  off();
}

function drawDel(del, on) {
  del.classList.toggle("armed", on);
  const label = on ? "Tap again to delete" : "Delete";
  del.setAttribute("aria-label", `${label} ${del.dataset.words}`);
}

// A touch anywhere but on the armed button lets it go. `pointerdown`, because iOS fires no
// click on a tap that lands on plain text, so the document would not hear it.
function letGoOfArmed(event) {
  if (event.target.closest(".armed")) {
    return;
  }
  disarm();
}

// The card's set buttons, two split pills: a warm-up row and a main row, each taken away by
// the pill's left half and added by its right half (§1).
function setButtons(xi, id) {
  const act = (change) => () => apply(change(state, xi), id);
  return [
    splitPill("Warm-up", "split warmup",
              ["Remove the last warm-up set", act(logic.removeWarmup)],
              ["Add a warm-up set", act(logic.addWarmup)]),
    splitPill("Set", "split", ["Remove the last main set", act(logic.removeSet)],
              ["Add a main set", act(logic.addSet)]),
  ];
}

// One cell that looks like a pill: two buttons, "−" and "+", under a word that lets taps through.
function splitPill(word, className, [lessLabel, onLess], [moreLabel, onMore]) {
  const cell = el("div", className);
  const less = button("−", "half less", onLess);
  less.setAttribute("aria-label", lessLabel);
  const more = button("+", "half more", onMore);
  more.setAttribute("aria-label", moreLabel);
  cell.append(less, more, el("span", "split-word", word));
  return cell;
}

// Every title is chips, one per movement, a chain's opened by ⛓. A tap on a chip boxes it with
// the three buttons that act on that movement (DESIGN_strength_combos.md §6).
function cardTitle(exercise, xi) {
  const chips = logic.chipsOf(catalog, exercise.n);
  const parts = logic.partsOf(exercise.n);
  const title = el("div", "card-title");
  if (chips.length > 1) {
    title.append(el("span", "chain-mark", "⛓"));
  }
  chips.forEach((chip, part) => {
    if (part) {
      title.append(el("span", "chain-arrow", "→"));
    }
    // The region's icon rides in the pill, so a long name never wraps away from it.
    const label = `${logic.marksOf(catalog, parts[part])} ${chip}`.trim();
    title.append(movement(exercise, xi, label, part, chips.length));
  });
  return title;
}

function movement(exercise, xi, chip, part, count) {
  const open = Boolean(openChip) && openChip.card === exercise.id && openChip.part === part;
  const box = el("div", open ? "part open" : "part");
  const name = button(chip, "chip", () => {
    openChip = open ? null : { card: exercise.id, part };
    render();
  });
  name.setAttribute("aria-expanded", String(open));
  box.append(name);
  if (!open) {
    return box;
  }
  const menu = el("div", "part-menu");
  menu.append(button("⇆ Replace", "pill", () => openSearch("replace", xi, part)));
  menu.append(button("✕ Remove", "pill danger", () => {
    // The last movement of a card goes the way the card's ✕ takes the card.
    if (count === 1) {
      apply(logic.removeExercise(state, xi));
      return;
    }
    editChain(xi, logic.removePart(exercise.n, part));
  }));
  menu.append(button("⛓ Chain with", "pill", () => openSearch("chain", xi, part)));
  box.append(menu);
  return box;
}

// A chip's edit swaps in the card's new key: the sets stay, the card's ↶ takes it back.
function editChain(xi, key) {
  apply(logic.swapExercise(state, xi, key), state.x[xi].id);
}

function togglePhotos(name) {
  if (photosOpen.has(name)) {
    photosOpen.delete(name);
  } else {
    photosOpen.add(name);
  }
  render();
}

// `number` is the row's place among the card's main rows.
function setRow(exercise, xi, set, si, number) {
  const id = exercise.id;
  const row = el("div", set.done ? "set done" : "set");
  row.classList.toggle("warmup", set.w);
  row.append(setMark(exercise, xi, set, si, number));

  const repSpec = logic.repStepperSpec(exercise, logic.perSideOf(catalog, exercise.n));
  row.append(stepper({
    value: String(set.reps),
    unit: repSpec.unit,
    label: repSpec.label,
    onMinus: () => apply(logic.bumpReps(state, xi, si, -repSpec.step), id),
    onPlus: () => apply(logic.bumpReps(state, xi, si, repSpec.step), id),
    onType: (text, field) => {
      applyQuiet(logic.setReps(state, xi, si, parseFloat(text)), id);
      field.value = String(state.x[xi].sets[si].reps);
    },
  }));

  row.append(stepper({
    value: logic.formatKg(set.kg),
    unit: "kg",
    onMinus: () => apply(logic.bumpKg(state, xi, si, -logic.KG_STEP), id),
    onPlus: () => apply(logic.bumpKg(state, xi, si, logic.KG_STEP), id),
    onType: (text, field) => {
      const typed = text.trim() === "" || /^bw$/i.test(text.trim()) ? null : parseFloat(text);
      applyQuiet(logic.setKg(state, xi, si, typed), id);
      field.value = logic.formatKg(state.x[xi].sets[si].kg);
    },
  }));

  const check = button("✓", "tick", () => {
    // A set ticked before Start starts the clock, so its time is 0 rather than lost (§1).
    const started = logic.startClock(state, Date.now());
    apply(logic.toggleDone(started, xi, si, secondsNow(started)), id);
  });
  check.setAttribute("aria-pressed", String(set.done));
  const which = set.w ? "Warm-up set" : `Set ${number}`;
  check.setAttribute("aria-label", set.done ? `${which} done` : `Mark ${which.toLowerCase()} done`);
  row.append(check);
  return row;
}

// The row's mark, "W" or its number, is the button that switches it between warm-up and main.
// Its look, and the warm-up row's, lives here and in `.mark` and `.set.warmup` (style.css).
function setMark(exercise, xi, set, si, number) {
  const flip = () => apply(logic.toggleWarmup(state, xi, si), exercise.id);
  if (set.w) {
    const mark = button("W", "mark warmup", flip);
    mark.setAttribute("aria-label", "Warm-up set, tap to make it a main set");
    return mark;
  }
  const mark = button(String(number), "mark", flip);
  mark.setAttribute("aria-label", `Set ${number}, tap to make it a warm-up set`);
  return mark;
}

function stepper(spec) {
  const box = el("div", "stepper");
  box.append(button("−", "step", spec.onMinus));
  const field = el("input", "num");
  field.type = "text";
  field.inputMode = "decimal";
  field.value = spec.value;
  field.setAttribute("aria-label", spec.label || spec.unit);
  field.addEventListener("focus", () => field.select());
  field.addEventListener("change", () => spec.onType(field.value, field));
  // The unit under the number, so reps and kilograms cannot be told apart by position only.
  const middle = el("label", "num-box");
  middle.append(field);
  middle.append(el("span", "unit", spec.unit));
  box.append(middle);
  box.append(button("+", "step", spec.onPlus));
  return box;
}

function secondsNow(at = state) {
  // After Finish the clock stands still (§4), so a set ticked later is stamped at the finish.
  return (logic.clockAt(at, Date.now()) - at.startedAt) / 1000;
}

function tick() {
  const done = logic.doneSetCount(state);
  ui.tally.textContent = done === 1 ? "· 1 set done" : `· ${done} sets done`;
  const started = Boolean(state.startedAt);
  const clocks = logic.clockDisplay(state, Date.now());
  ui.clocks.hidden = false;
  ui.clocks.classList.toggle("idle", !started);
  ui.totalValue.textContent = clocks.total;
  ui.rest.hidden = clocks.rest === null;
  if (clocks.rest !== null) {
    ui.restValue.textContent = clocks.rest;
  }
  // An opened log keeps its day and its clock times (§8).
  ui.startClock.hidden = started || Boolean(opened);
  ui.resetClock.hidden = !started || Boolean(opened) || Boolean(state.finishedAt);
  ui.resumeClock.hidden = !started || Boolean(opened) || !state.finishedAt;
  // Closing guard (DESIGN_page_navigation.md §3.7): never touched in `ro=1` or past logs, and
  // an untouched non-coming day never disables a guard another live session already turned on.
  if (!opened && nav && nav.canSend) {
    const want = logic.needsClosingConfirm(state);
    if (isComing || want || closingEnabledOnPage) {
      nav.setClosingConfirmation(want);
      if (want) {
        closingEnabledOnPage = true;
      }
    }
  }
}

// ---------------------------------------------------------------------------------------
// The Order sheet: one line per card, so the whole session is in reach without scrolling. A
// tap picks a line, and a tap on another makes the two trade places or, under "Move above",
// puts the first above the second; one Undo step each (§1).
// ---------------------------------------------------------------------------------------

// The sheet always opens on "Trade places".
function showOrder(shown) {
  ui.orderSheet.hidden = !shown;
  syncMainButton();
  setOrderMode(false);
}

function setOrderMode(moves) {
  orderMoves = moves;
  orderPicked = null;
  orderSwapped = [];
  renderOrder();
}

function renderOrder() {
  if (ui.orderSheet.hidden) {
    return;
  }
  ui.orderTrade.setAttribute("aria-pressed", String(!orderMoves));
  ui.orderMove.setAttribute("aria-pressed", String(orderMoves));
  ui.orderHint.textContent = orderMoves
    ? "Tap an exercise, then the line it goes above."
    : "Tap two exercises: they trade places.";
  ui.orderEnd.hidden = !orderMoves || orderPicked === null;
  ui.orderRows.replaceChildren(...state.x.map(orderRow));
}

function orderRow(exercise, xi) {
  const row = button("", "order-row", () => onOrderTap(xi));
  if (exercise.id === orderPicked) {
    row.classList.add("picked");
  }
  if (orderSwapped.includes(exercise.id)) {
    row.classList.add("swapped");
  }
  row.setAttribute("aria-pressed", String(exercise.id === orderPicked));
  const marks = logic.marksOf(catalog, exercise.n);
  row.append(el("span", "order-name", `${marks} ${logic.wordsOf(catalog, exercise.n)}`.trim()));
  // The card's heaviest load, so a warm-up row does not stand for the card.
  const loads = exercise.sets.map((set) => set.kg).filter((kg) => kg !== null);
  const load = loads.length ? `${logic.formatKg(Math.max(...loads))} kg` : logic.formatKg(null);
  const ticked = exercise.sets.every((set) => set.done);
  row.append(el("span", "order-load", ticked ? `✓ ${load}` : load));
  return row;
}

function onOrderTap(xi) {
  const id = state.x[xi].id;
  const from = state.x.findIndex((exercise) => exercise.id === orderPicked);
  if (from === xi) {
    // A second tap on the picked line lets it go.
    orderPicked = null;
    orderSwapped = [];
    renderOrder();
    return;
  }
  if (from < 0) {
    // The first tap picks the line.
    orderPicked = id;
    orderSwapped = [];
    renderOrder();
    return;
  }
  if (orderMoves) {
    placePicked(from, xi);
    return;
  }
  orderSwapped = [orderPicked, id];
  orderPicked = null;
  apply(logic.swapExercises(state, from, xi));
}

// "Move above": the picked card goes right above the card at `before`, or to the end.
function placePicked(from, before) {
  const after = logic.moveExerciseAbove(state, from, before);
  if (after === state) {
    // It already sits right there: nothing moved, and the line stays picked.
    return;
  }
  orderSwapped = [orderPicked];
  orderPicked = null;
  apply(after);
}

function onOrderEnd() {
  const from = state.x.findIndex((exercise) => exercise.id === orderPicked);
  if (from >= 0) {
    placePicked(from, state.x.length);
  }
}

// ---------------------------------------------------------------------------------------
// The exercise search: the card's Replace keeps the exercises sharing a group with the card
// (DESIGN_strength_progress.md §4.3), an added or inserted exercise searches everything (§1). A
// chip's Replace keeps its movement's pattern, its Chain with searches everything
// (DESIGN_strength_combos.md §6).
// ---------------------------------------------------------------------------------------

function openSearch(mode, xi = null, part = null) {
  searchMode = mode;
  searchIndex = xi;
  searchPart = part;
  searchScope = scopeOf(mode, xi, part);
  ui.searchTitle.textContent = searchTitle(mode, xi, part);
  ui.searchAllRow.hidden = !searchScope;
  ui.searchAll.checked = !searchScope;
  ui.searchInput.value = "";
  ui.searchSheet.hidden = false;
  syncMainButton();
  renderResults();
  ui.searchInput.focus();
}

// The card's Replace keeps the exercises sharing a group with it (DESIGN_strength_progress.md
// §4.3); a chip's Replace keeps its movement's pattern.
function scopeOf(mode, xi, part) {
  if (mode === "swap") {
    return logic.replaceFilter(catalog, state.x[xi].n, grouping);
  }
  if (mode === "replace") {
    return logic.patternFilter(logic.patternOf(catalog, logic.partsOf(state.x[xi].n)[part]));
  }
  return null;
}

function searchTitle(mode, xi, part) {
  if (mode === "swap") {
    return `Replace ${logic.wordsOf(catalog, state.x[xi].n)}`;
  }
  if (mode === "insert") {
    return `Insert after ${logic.wordsOf(catalog, state.x[xi].n)}`;
  }
  if (mode === "replace") {
    return `Replace ${logic.chipsOf(catalog, state.x[xi].n)[part]}`;
  }
  if (mode === "chain") {
    return `Chain with ${logic.chipsOf(catalog, state.x[xi].n)[part]}`;
  }
  return "Add an exercise";
}

function closeSearch() {
  ui.searchSheet.hidden = true;
  syncMainButton();
}

function renderResults() {
  const scope = ui.searchAll.checked ? null : searchScope;
  ui.searchFilter.textContent = scope ? `— only ${scope.words}` : "";
  const hits = logic.searchExercises(catalog, ui.searchInput.value, scope);
  if (!hits.length) {
    ui.searchResults.replaceChildren(el("p", "empty", "Type a few letters of the exercise."));
    return;
  }
  // Only the card's Replace lists first what the athlete has done, once the lifts are here
  // (DESIGN_strength_progress.md §4.3); with none, the list is today's.
  const last = searchMode === "swap" ? lastLifted : new Map();
  const { done, rest } = lines.doneFirst(hits, last, logic.SEARCH_LIMIT);
  const shown = [];
  if (done.length) {
    shown.push(el("p", "results-part", "Done before"), ...done.map(doneButton));
  }
  if (done.length && rest.length) {
    shown.push(el("p", "results-part", "Not done yet"));
  }
  ui.searchResults.replaceChildren(...shown, ...rest.map(resultButton));
}

function resultButton(row) {
  const hit = button("", "result", () => choose(row));
  hit.append(el("span", "result-name", logic.shown(row.w)));
  const also = row.a ? `also ${row.a}` : "";
  const kind = [also, row.p.replace(/_/g, " "), row.g].filter(Boolean).join(" · ");
  hit.append(el("span", "result-kind", kind));
  return hit;
}

// An exercise on the record, with its last day, that day's sets and its card note; no marks
// (choice 10).
function doneButton(row) {
  const lift = lastLifted.get(row.k);
  const hit = button("", "result", () => choose(row));
  hit.append(el("span", "result-kind", `last ${lines.dayWords(lifts, lift.date)}`),
             lines.liftElement(lift, false));
  return hit;
}

// ---------------------------------------------------------------------------------------
// The 🕘 sheet (DESIGN_strength_progress.md §4.2): what the athlete did lately in the card's
// groups, a section per group, over the last 4 weeks.
// ---------------------------------------------------------------------------------------

function openHistory(xi) {
  const key = state.x[xi].n;
  const from = lines.fourWeeksFrom(logic.localDate(Date.now()));
  const sections = lines.cardSections(lifts, logic.groupsOf(catalog, key, grouping), grouping,
                                      from);
  ui.historyTitle.textContent = `${logic.wordsOf(catalog, key)} · last 4 weeks`;
  ui.historyBody.replaceChildren(...sections.flatMap((section) => [
    el("p", "sheet-note", lines.sectionLine(section)),
    ...section.days.map((block) => lines.dayElement(block, false)),
  ]));
  ui.historySheet.hidden = false;
  syncMainButton();
}

function closeHistory() {
  ui.historySheet.hidden = true;
  syncMainButton();
}

async function loadLifts() {
  // Only a button with the bucket values reaches the file; the page draws and logs without it.
  const files = storage.storageFromHash(window.location.hash);
  if (!files) {
    return;
  }
  try {
    lifts = await storage.fetchFile(files, storage.STRENGTH);
  } catch (problem) {
    console.warn("the lifts file could not be had", problem);
    return;
  }
  lastLifted = lines.lastTimes(lifts);
  // A class, not a redraw, so a field being typed in is not replaced.
  document.body.classList.add("has-lifts");
  if (!ui.searchSheet.hidden) {
    renderResults();
  }
}

// Loads the encrypted month file to reveal Export for LLM when its revision matches
// `initialSession.r` (DESIGN_gym_llm_export.md §5.2). Skipped on past logs and bare URLs.
async function loadMonthExport(session) {
  if (opened || !session || !session.d) {
    return;
  }
  const files = storage.storageFromHash(window.location.hash);
  if (!files) {
    return;
  }
  let file;
  try {
    file = await storage.fetchFile(files, `calendar/${session.d.slice(0, 7)}`);
  } catch (problem) {
    console.warn("the month file could not be had", problem);
    return;
  }
  const llm = file && file.days && file.days[session.d] && file.days[session.d].llm;
  if (llm && llm.r === session.r && llm.text) {
    monthExport = llm.text;
    ui.exportLlm.hidden = false;
  }
}

function choose(row) {
  closeSearch();
  if (searchMode === "swap") {
    apply(logic.swapExercise(state, searchIndex, row.k), state.x[searchIndex].id);
    return;
  }
  if (searchMode === "insert") {
    apply(logic.addExercise(state, row.k, row.b, searchIndex + 1));
    return;
  }
  if (searchMode === "replace") {
    editChain(searchIndex, logic.replacePart(state.x[searchIndex].n, searchPart, row.k));
    return;
  }
  if (searchMode === "chain") {
    editChain(searchIndex, logic.chainAfter(state.x[searchIndex].n, searchPart, row.k));
    return;
  }
  apply(logic.addExercise(state, row.k, row.b));
}

// ---------------------------------------------------------------------------------------
// Finishing: build the log, check it fits, send it or show it (§4).
// ---------------------------------------------------------------------------------------

function onFinish() {
  // Telegram's button is not part of the page, so a tap on it leaves the cursor in a note
  // field, and a field is only saved on leaving it.
  document.activeElement?.blur();
  const now = Date.now();
  const result = logic.finish(state, now);
  if (!result.log.x.length) {
    say("No set is ticked yet, so there is nothing to send.");
    return;
  }
  if (!result.fits) {
    say(`This log is ${result.bytes} bytes and Telegram accepts ${LIMIT}. `
        + "Shorten the notes, or remove an exercise you did not do.");
    return;
  }
  // The first Finish stops the clock (§4); a log sent again after an edit ends at the same
  // moment, and the bot replaces the earlier one instead of adding a second.
  applyUnrecorded(logic.markFinished(state, now));
  if (nav && nav.canSend) {
    try {
      nav.tg.sendData(result.text);
      // A taken message closes the app, so a page still here after the wait may mean the log
      // never left, and the athlete gets Retry and the same sheet to copy from.
      window.setTimeout(() => showOutput(result, SEND_FAILED), SEND_WATCHDOG_MS);
      return;
    } catch (problem) {
      console.warn("sendData failed", problem);
    }
  }
  showOutput(result);
}

function showOutput(result, hint) {
  showSheet("Your log", result.text, `${result.bytes} bytes of the ${LIMIT} Telegram allows. `
    + "You can also copy it and paste it in the chat with the bot.", hint);
}

function showSheet(title, text, note, hint, { prose = false, copyLabel = "Copy" } = {}) {
  ui.outputTitle.textContent = title;
  ui.outputHint.textContent = hint || "";
  ui.outputHint.hidden = !hint;
  // The hint is the failed send's, so Retry comes with it (§1).
  ui.outputRetry.hidden = !hint;
  ui.outputNote.textContent = note;
  ui.outputText.classList.toggle("prose", prose);
  ui.outputText.value = text;
  ui.outputCopy.textContent = copyLabel;
  ui.outputSheet.hidden = false;
  syncMainButton();
}

function exportForLlm() {
  if (!monthExport) {
    return;
  }
  showSheet(
    "Export for LLM", monthExport,
    "Tap Copy all, or select part of the text below.", "",
    { prose: true, copyLabel: "Copy all" },
  );
}

// Import a replacement workout from text (DESIGN_gym_import.md §3.1, §4.1).
function openImport() {
  ui.importNote.textContent = `Paste the whole session for `
    + `${logic.formatDay(initialSession.d)} (kept exercises included). Include sets and reps; `
    + "kg, cues, and notes are optional. Stamind asks in chat before replacing.";
  ui.importInput.placeholder = IMPORT_PLACEHOLDER;
  ui.importInput.value = "";
  refreshImport();
  ui.importSheet.hidden = false;
  syncMainButton();
  ui.importInput.focus();
}

function closeImport() {
  ui.importSheet.hidden = true;
  syncMainButton();
}

function refreshImport() {
  const built = logic.importPayload(initialSession.d, ui.importInput.value);
  ui.importSend.disabled = !built.ok;
  if (built.bytes > logic.MAX_LOG_BYTES) {
    const count = built.bytes.toLocaleString("en-US");
    ui.importError.textContent = `Too long for Telegram (${count} of ${LIMIT} bytes). `
      + "Trim extra notes, or paste it straight in chat.";
    ui.importError.hidden = false;
    return;
  }
  ui.importError.textContent = "";
  ui.importError.hidden = true;
}

function sendImport() {
  const built = logic.importPayload(initialSession.d, ui.importInput.value);
  if (!built.ok || !nav || !nav.canSend) {
    return;
  }
  try {
    nav.tg.sendData(built.payload);
  } catch (problem) {
    console.warn("sendData failed", problem);
    say("Telegram could not send that workout. Paste it straight in chat instead.");
  }
}

// The Markdown goes straight to the clipboard; a phone that refuses it gets the sheet (§1).
function exportMarkdown() {
  const text = toMarkdown(state, Date.now(), catalog);
  const refused = () => showSheet("Markdown", text, "Select the text and copy it.");
  if (!navigator.clipboard || !navigator.clipboard.writeText) {
    refused();
    return;
  }
  navigator.clipboard.writeText(text).then(() => {
    ui.exportMd.textContent = "Copied ✓";
    window.setTimeout(() => { ui.exportMd.textContent = "Export to Markdown"; }, 2000);
  }, refused);
}

// Mobile-safe copy sequence (DESIGN_gym_llm_export.md §3.3): async clipboard first without
// selecting, then select + setSelectionRange + execCommand("copy") fallback for WebViews.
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
    // Leave the text selected for the phone's own Copy menu.
  }
  btn.textContent = "Select and copy";
}

function copyOutput() {
  const box = ui.outputText;
  const btn = ui.outputCopy;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(box.value).then(
      () => { btn.textContent = "Copied ✓"; },
      () => fallbackCopy(box, btn),
    );
    return;
  }
  fallbackCopy(box, btn);
}

function say(message) {
  if (nav && nav.inTelegram && typeof nav.tg.showAlert === "function") {
    nav.tg.showAlert(message);
    return;
  }
  window.alert(message);
}

function ask(message, onYes) {
  if (nav && nav.inTelegram && typeof nav.tg.showConfirm === "function") {
    nav.tg.showConfirm(message, (yes) => {
      if (yes) {
        onYes();
      }
    });
    return;
  }
  if (window.confirm(message)) {
    onYes();
  }
}

function startOver() {
  ask("Throw away everything logged here and start from the written session? Undo brings it "
      + "back.", () => apply(logic.newState(initialSession, state.nextId)));
}

// ---------------------------------------------------------------------------------------
// Start-up.
// ---------------------------------------------------------------------------------------

// A session the page cannot read is null, so `start` shows the out-of-date line (§3).
async function sessionFromUrl() {
  if (!logic.carriesSession(window.location.hash)) {
    // A bare URL shows the demo session, so the page can be opened without the bot (§2).
    return logic.demoSession();
  }
  try {
    return await logic.readSession(window.location.hash);
  } catch (problem) {
    console.warn("the session in the URL could not be read", problem);
    return null;
  }
}

function logFromUrl() {
  try {
    return logic.logFromHash(window.location.hash);
  } catch (problem) {
    console.warn("the log in the URL could not be read", problem);
    return null;
  }
}

// The page on a past log (§8): Edit in the header, and no Start over.
function showOpened() {
  locked = true;
  // Locked from the first moment, not from the first `render` after the download.
  document.body.classList.add("locked");
  ui.edit.hidden = false;
  ui.openedNote.hidden = false;
  ui.reset.hidden = true;
}

async function loadCatalog() {
  try {
    // "?v=dev" becomes the commit at deploy, like the imports above (DESIGN_exercise_table.md §8).
    const answer = await fetch("./exercises.json?v=dev");
    return await answer.json();
  } catch (problem) {
    console.warn("exercises.json could not be read", problem);
    return [];
  }
}

// The state saved for this day when it wins over the URL, so a reopened app carries on (§1);
// null when the page starts from the session.
async function restore(session) {
  try {
    const saved = await store.get(storeKey);
    if (!saved) {
      return null;
    }
    const parsed = JSON.parse(saved);
    if (parsed && parsed.v === logic.STATE_VERSION && Array.isArray(parsed.x)
        && logic.keepsSaved(parsed, session)) {
      return parsed;
    }
  } catch (problem) {
    console.warn("the saved session could not be read", problem);
  }
  return null;
}

function wire() {
  document.addEventListener("pointerdown", letGoOfArmed);
  ui.sessionNote.addEventListener("change",
    () => applyQuiet(logic.setSessionNote(state, ui.sessionNote.value)));
  ui.addExercise.addEventListener("click", () => openSearch("add"));
  ui.exportMd.addEventListener("click", exportMarkdown);
  ui.exportLlm.addEventListener("click", exportForLlm);
  ui.importText.addEventListener("click", openImport);
  ui.importClose.addEventListener("click", closeImport);
  ui.importInput.addEventListener("input", refreshImport);
  ui.importSend.addEventListener("click", sendImport);
  ui.startClock.addEventListener("click", () => apply(logic.startClock(state, Date.now())));
  onHeaderTap(ui.resetClock, () => apply(logic.resetClock(state)));
  onHeaderTap(ui.resumeClock, () => applyUnrecorded(logic.resumeClock(state)));
  ui.undo.addEventListener("click", () => undo(logic.undoAll(history, state)));
  ui.finish.addEventListener("click", onFinish);
  onHeaderTap(ui.reset, startOver);
  ui.edit.addEventListener("click", () => {
    disarm();
    locked = !locked;
    render();
  });
  ui.order.addEventListener("click", () => showOrder(true));
  ui.orderClose.addEventListener("click", () => showOrder(false));
  ui.orderTrade.addEventListener("click", () => setOrderMode(false));
  ui.orderMove.addEventListener("click", () => setOrderMode(true));
  ui.orderEnd.addEventListener("click", onOrderEnd);
  ui.searchInput.addEventListener("input", renderResults);
  ui.searchAll.addEventListener("change", renderResults);
  ui.searchClose.addEventListener("click", closeSearch);
  ui.historyClose.addEventListener("click", closeHistory);
  ui.outputClose.addEventListener("click", () => {
    ui.outputSheet.hidden = true;
    syncMainButton();
  });
  ui.outputCopy.addEventListener("click", copyOutput);
  ui.outputRetry.addEventListener("click", () => {
    ui.outputSheet.hidden = true;
    syncMainButton();
    onFinish();
  });
}

function wireTelegram() {
  if (!nav || !nav.canSend) {
    return;
  }
  ui.importText.hidden = Boolean(opened);
  // Inside Telegram (when sending is available), Finish is the app's own bottom button (§1).
  ui.finish.hidden = true;
  nav.tg.MainButton.setText("Finish");
  nav.tg.MainButton.onClick(onFinish);
  // An opened log gets the button once Edit unlocked it (§8).
  if (!opened) {
    nav.tg.MainButton.show();
  }
}

async function restoreHistory() {
  try {
    const parsed = JSON.parse(await store.get(`${storeKey}-undo`));
    return Array.isArray(parsed) ? parsed : [];
  } catch (problem) {
    console.warn("the undo history could not be read", problem);
    return [];
  }
}

// Removes the days older than a week, and their undo history, from the phone (§1). With no
// list of the saved days yet, their keys are unknown, so the page's storage is wiped once, the
// Strength tab's choices with it (DESIGN_strength_progress.md D18); today's state is already in
// memory, and `persist` writes it back.
async function forgetOldDays() {
  let saved;
  try {
    saved = await store.get(DAYS_KEY);
  } catch (problem) {
    // The list may still be there, and a wipe would lose the other days: wait for next time.
    console.warn("the list of saved days could not be read", problem);
    return;
  }
  let index = null;
  try {
    index = JSON.parse(saved);
  } catch (problem) {
    console.warn("the list of saved days is damaged", problem);
  }
  if (!Array.isArray(index)) {
    await store.clear();
    index = [];
  }
  const days = logic.savedDays(index, storeKey, logic.localDate(Date.now()));
  for (const key of days.drop) {
    store.remove(key);
    store.remove(`${key}-undo`);
  }
  store.set(DAYS_KEY, JSON.stringify(days.keep));
}

// What a session of another version opens on: one line inside `#cards`, keeping the tab bar
// and ← intact (DESIGN_exercise_table.md §8, DESIGN_page_navigation.md §3.4).
function showOutOfDate() {
  ui.head.hidden = true;
  ui.foot.hidden = true;
  ui.openedNote.hidden = true;
  ui.changedNote.hidden = true;
  ui.headNotes.hidden = true;
  ui.cards.replaceChildren(el("p", "head-notes", logic.outOfDateLine(opened)));
}

async function start() {
  initialSession = await sessionFromUrl();
  const session = initialSession;
  // Read before `initNav` (past logs and other upcoming days do not mark the Gym tab) and
  // before the version check.
  opened = logFromUrl();
  isComing = await logic.isComingSession(window.location.hash, session, opened);
  nav = initNav({
    activeTab: isComing ? "gym" : null,
    isSheetOpen: hasOpenSheet,
    closeSheet: closeOpenSheet,
  });
  if (!logic.isCurrent(session)) {
    showOutOfDate();
    return;
  }
  wire();
  wireTelegram();
  const catalogLoad = loadCatalog();
  loadLifts();
  loadMonthExport(session);
  savedStrengthView().then((saved) => { grouping = lines.viewOf(saved).grouping; });
  if (opened) {
    state = logic.stateFromLog(session, opened);
    showOpened();
  } else if (nav.context.ro) {
    // A read-only window (`ro=1`, from "Tell me more") browses in memory so it never reads or
    // overwrites a live session in Telegram's shared DeviceStorage.
    state = logic.newState(session);
    history = [];
  } else {
    storeKey = logic.storageKey(session.d);
    const saved = await restore(session);
    state = saved || logic.newState(session);
    // A fresh state takes no undo history: what is saved undid another revision's cards.
    history = saved ? await restoreHistory() : [];
    await forgetOldDays();
    persist();
  }
  // The clock is back as soon as the phone answers, not after the download: a reopened page
  // never shows it stopped (§1). The cards wait for the exercises' words.
  tick();
  window.setInterval(tick, 1000);
  // Leaving Telegram pauses the interval, so refresh the moment the page comes back.
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      tick();
    }
  });
  catalog = await catalogLoad;
  render();
}

start();
