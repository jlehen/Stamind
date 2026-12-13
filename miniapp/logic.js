// The gym logger's pure logic (DESIGN_gym_logger.md §3, §4): the two payloads, the state the
// page keeps between taps, and the log it sends back. No DOM here, so `node --test` runs it.
import { base64urlBytes, hashValue, inflate } from "./calendar_logic.js?v=dev";

export const MAX_LOG_BYTES = 4096;
// Top-level key for Import from text messages (DESIGN_gym_import.md §4.1); pinned to
// `stamind/strength/logger.py::IMPORT_REQUEST` by `tests/test_miniapp.py`.
export const IMPORT_REQUEST = "gym_import";
export const KG_STEP = 2.5;
export const REP_STEP = 1;
export const TIMED_STEP = 5;
// An added exercise has no prescription, so it starts at three sets of eight; a loaded one
// starts at 20 kg and the athlete taps the number to type the real load.
export const ADDED_SETS = 3;
export const ADDED_REPS = 8;
export const ADDED_KG = 20;
export const SEARCH_LIMIT = 40;
// The version of both payloads: version 2 names an exercise by its key
// (DESIGN_exercise_table.md §8). The page draws no other session and sends no other log.
export const PAYLOAD_VERSION = 2;
// The version of the state saved on the phone. A state saved under another one is not read.
export const STATE_VERSION = 4;
export const OUT_OF_DATE = "This button is out of date. Send your coach any message and tap "
  + "the new one.";
// The same for a past log opened from the calendar: the athlete tapped a day there, not a button.
export const LOG_OUT_OF_DATE = "This log is out of date and cannot be opened.";
// How many changes Undo can take back, so the saved history stays small.
export const UNDO_DEPTH = 50;

const EN_DASH = "–";
// What follows the reps of an exercise done one side at a time, as in the coach's own lines.
export const SIDE_MARK = "/side";
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
                "Dec"];

// ---------------------------------------------------------------------------------------
// The session payload (§3): base64url of UTF-8 JSON, carried in the URL hash.
// ---------------------------------------------------------------------------------------

export function encodeSession(session) {
  const bytes = new TextEncoder().encode(JSON.stringify(session));
  let binary = "";
  for (const byte of bytes) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function decodeSession(encoded) {
  return JSON.parse(new TextDecoder().decode(base64urlBytes(encoded)));
}

export function sessionFromHash(hash) {
  // The hash is never sent to the host serving the page (§3), so it is where the session rides.
  const encoded = hashValue(hash, "s");
  if (!encoded) {
    return null;
  }
  return decodeSession(encoded);
}

// Whether the address carries a session, read or not: only one with none draws the demo (§3).
export function carriesSession(hash) {
  return /(?:^|[#&])[zs]=/.test(hash || "");
}

// Reads a zlib-compressed session payload (`z=` or `gym=`) from a base64url string.
export async function readPackedSession(packed) {
  if (!packed) {
    return null;
  }
  return JSON.parse(await inflate(base64urlBytes(packed)));
}

// Reads either a zlib-compressed session (`#z=`, §3) or an uncompressed one (`#s=`, used by
// past logs and upcoming gym days opened from the calendar).
export async function readSession(hash) {
  const packed = hashValue(hash, "z");
  if (packed) {
    return readPackedSession(packed);
  }
  return sessionFromHash(hash);
}

// Whether `index.html` shows the coming session that the bottom Gym tab opens
// (DESIGN_page_navigation.md §3.1): true for `#z=` (the Gym button/tab) and for an upcoming
// session opened from the calendar whose date matches `gym=`; false for past logs and other
// days so the Gym tab stays tappable to jump back to the coming session.
export async function isComingSession(hash, session, opened) {
  if (opened) {
    return false;
  }
  if (hashValue(hash, "z")) {
    return true;
  }
  const gym = hashValue(hash, "gym");
  if (!gym || !session || !session.d) {
    return false;
  }
  try {
    const coming = await readPackedSession(gym);
    return Boolean(coming && coming.d === session.d);
  } catch (_ignored) {
    return false;
  }
}

// A past log rides after `l=`, encoded like the session, when the calendar opens the page on
// a day already logged (§8).
export function logFromHash(hash) {
  const encoded = hashValue(hash, "l");
  if (!encoded) {
    return null;
  }
  return decodeSession(encoded);
}

// A button drawn before the exercise names became keys still carries a version 1 session, and
// the page tells the athlete so instead of drawing it (DESIGN_exercise_table.md §8). So does a
// past log from a month file built before then: its session is version 1 too.
export function isCurrent(session) {
  return Boolean(session) && session.v === PAYLOAD_VERSION;
}

// What the page says in place of a session it does not draw. `opened` is the past log the
// calendar opened the page on, or null when the gym button did.
export function outOfDateLine(opened) {
  return opened ? LOG_OUT_OF_DATE : OUT_OF_DATE;
}

export function demoSession() {
  // What the bare URL shows, so the page is testable without the bot (§2).
  return {
    v: PAYLOAD_VERSION,
    r: 0,
    d: "2026-09-24",
    t: "Gym: lower body strength",
    x: [
      { n: "SQUAT/BELT_SQUAT", s: 1, lo: 5, hi: 5, kg: 120 },
      { n: "SQUAT/BELT_SQUAT", s: 3, lo: 4, hi: 6, kg: 140 },
      { n: "DEADLIFT/ROMANIAN_DEADLIFT", s: 3, lo: 6, hi: 8, kg: 90 },
      { n: "SQUAT/LEG_PRESS", s: 3, lo: 8, hi: 10, kg: 200 },
      { n: "PULL_UP/PULL_UP", s: 3, lo: 6, hi: 8, kg: null },
      { n: "ROW/SEATED_CABLE_ROW", s: 3, lo: 10, hi: 12, kg: 57.5 },
      { n: "LUNGE/WALKING_LUNGE", s: 2, lo: 12, hi: 12, kg: 16 },
      { n: "SQUAT/LEG_EXTENSION", s: 3, lo: 12, hi: 15, kg: 45 },
      { n: "CALF_RAISE/CALF_RAISE", s: 3, lo: 12, hi: 15, kg: 60 },
    ],
    notes: "Alternate the belt squat and the pull-ups. Stop two reps short on the last set.",
  };
}

// ---------------------------------------------------------------------------------------
// The state the page keeps: the session, plus what the athlete has done to it.
// ---------------------------------------------------------------------------------------

// The clock does not run until `startClock`, so the athlete can change the exercises first (§1).
// Every card has an `id` that never changes, so a card's own undo finds it wherever it moved;
// "Start over" passes the next free one, so no new card reuses an id the undo history holds.
// A card holds the written `lines` it stands for, and each set the `p` of its line, or null.
export function newState(session, firstId = 1) {
  const rows = session.x || [];
  return stateOf(session, rows.map((row, index) => writtenPiece(rows, index + 1)), firstId);
}

function stateOf(session, pieces, firstId) {
  const x = mergeAdjacent(pieces);
  x.forEach((exercise, index) => { exercise.id = firstId + index; });
  return {
    v: STATE_VERSION,
    r: session.r,
    d: session.d,
    t: session.t || "Gym session",
    notes: session.notes || "",
    startedAt: null,
    // The start a timer reset threw away, which the next Start measures the ticked sets from.
    clockWas: null,
    finishedAt: null,
    note: "",
    nextId: firstId + x.length,
    x,
  };
}

// Pieces next to each other with the same exercise are one card: a warm-up and its main sets
// (§1). The same exercise with another between stays two cards.
function mergeAdjacent(pieces) {
  const cards = [];
  for (const piece of pieces) {
    const last = cards[cards.length - 1];
    if (!last || last.n !== piece.n) {
      cards.push(piece);
      continue;
    }
    last.lines.push(...piece.lines);
    last.sets.push(...piece.sets);
    last.note = [last.note, piece.note].filter(Boolean).join("; ");
  }
  return cards;
}

// Written row `p` (1-based) as a piece of a card, its sets as written.
function writtenPiece(rows, p) {
  const row = rows[p - 1];
  const line = { p, s: Math.max(1, Number(row.s) || 1), lo: row.lo ?? null, hi: row.hi ?? null,
                 kg: row.kg ?? null, u: row.u || null, cue: row.cue || null,
                 opt: Boolean(row.opt) };
  const reps = clampReps(line.hi ?? line.lo ?? ADDED_REPS);
  const w = isWarmup(rows, row.n, line.kg);
  const sets = Array.from({ length: line.s },
    () => ({ reps, kg: line.kg, done: false, t: null, p, w }));
  return { n: row.n, note: "", lines: [line], sets };
}

// A warm-up is a lighter row of the same exercise (stamind/strength/progression.md): a load
// under the heaviest the session writes for `n`.
function isWarmup(rows, n, kg) {
  return kg !== null && rows.some((row) => row.n === n && row.kg != null && row.kg > kg);
}

// The state of a session already logged (§8): what the page would hold had the athlete just
// sent `log`. Each entry is a piece, its sets as done and then the written sets of its line
// that were not; the written lines the log does not hold come last, unticked. Pieces next to
// each other with the same exercise then make one card, as in `newState`. A set's W mark is the
// entry's `w` when the log carries it, else the page's guess from the written session
// (DESIGN_strength_progress.md §6).
export function stateFromLog(session, log) {
  const rows = session.x || [];
  const left = new Map(rows.map((row, index) => [index + 1, row]));
  const pieces = [];
  for (const entry of log.x) {
    const logged = (i, guess) => (Array.isArray(entry.w) ? entry.w.includes(i) : guess);
    if (!left.has(entry.p)) {
      // An exercise the session did not ask for.
      const sets = entry.sets.map(([reps, kg, t], i) => (
        { reps, kg, done: true, t, p: null, w: logged(i, isWarmup(rows, entry.n, kg)) }));
      pieces.push({ n: entry.n, note: entry.note || "", lines: [], sets });
      continue;
    }
    const piece = writtenPiece(rows, entry.p);
    left.delete(entry.p);
    const { w } = piece.sets[0];
    const done = entry.sets.map(([reps, kg, t], i) => (
      { reps, kg, done: true, t, p: entry.p, w: logged(i, w) }));
    piece.sets = [...done, ...piece.sets.slice(done.length)];
    piece.note = entry.note || "";
    if (piece.n !== entry.n) {
      // A swap: the written load and cue were the other exercise's, as in `swapExercise`.
      piece.n = entry.n;
      piece.lines[0].kg = null;
      piece.lines[0].cue = null;
    }
    pieces.push(piece);
  }
  for (const p of left.keys()) {
    pieces.push(writtenPiece(rows, p));
  }
  const state = stateOf(session, pieces, 1);
  state.note = log.note || "";
  state.finishedAt = clockMs(log.d, log.en);
  state.startedAt = clockMs(log.d, log.st);
  if (state.startedAt > state.finishedAt) {
    // The session ran over midnight, and `d` is the day it ended (§4).
    state.startedAt = clockMs(log.d, log.st, -1);
  }
  return state;
}

function clockMs(iso, clock, days = 0) {
  const [year, month, day] = iso.split("-").map(Number);
  const [hours, minutes] = clock.split(":").map(Number);
  return new Date(year, month - 1, day + days, hours, minutes).getTime();
}

// Keyed by the session's date, not its revision: the button can carry a newer revision of the
// day than the one being logged (§1).
export function storageKey(day) {
  return `stamind-gym-v${STATE_VERSION}-d${day}`;
}

// Which of the state keys in `index` start-up keeps on the phone, and which it removes (§1):
// it keeps `todayKey` and this version's days from 7 days before `today` on.
export function savedDays(index, todayKey, today) {
  const [year, month, day] = today.split("-").map(Number);
  const oldest = localDate(new Date(year, month - 1, day - 7).getTime());
  const prefix = storageKey("");
  const others = index.filter((key) => key !== todayKey);
  const recent = (key) => key.startsWith(prefix) && key.slice(prefix.length) >= oldest;
  return {
    keep: [todayKey, ...others.filter(recent)],
    drop: others.filter((key) => !recent(key)),
  };
}

// A state saved for the day wins once the athlete has started logging it, even when the
// button now carries another revision; an untouched one gives way to the coach's new session.
export function keepsSaved(saved, session) {
  return saved.r === session.r || saved.startedAt !== null
    || saved.x.some((card) => card.sets.some((set) => set.done));
}

// Whether the kept cards belong to an older revision of the session and are still in progress,
// so the page points at Start over (DESIGN_gym_import.md §3.3).
export function sessionChanged(state, session) {
  return !state.finishedAt && state.r !== session.r;
}

// Whether Telegram's closing question guards a live coming session: on while the clock was
// started or a set ticked and the log has not been sent (DESIGN_page_navigation.md §3.7).
export function needsClosingConfirm(state) {
  return Boolean(state && !state.finishedAt
    && (state.startedAt !== null || state.x.some((card) => card.sets.some((set) => set.done))));
}

// First prescribed unit ("s" or "m") among the card's lines, or null for ordinary reps (§1).
export function unitOf(exercise) {
  return exercise.lines.find((line) => line.u)?.u || null;
}

// Deduplicated non-empty cues across the card's lines, joined with "; ", or "" (§1).
export function cueOf(exercise) {
  return [...new Set(exercise.lines.map((line) => line.cue).filter(Boolean))].join("; ");
}

const UNIT_WORDS = { s: "seconds", m: "metres" };

// Unit label, accessible name, and tap step for a card's first stepper (§1).
export function repStepperSpec(exercise, perSide = false) {
  const unit = unitOf(exercise);
  const word = UNIT_WORDS[unit];
  if (!word) {
    return {
      unit: perSide ? SIDE_MARK : "reps",
      label: perSide ? "reps per side" : "reps",
      step: REP_STEP,
    };
  }
  return {
    unit: perSide ? `${unit}${SIDE_MARK}` : unit,
    label: perSide ? `${word} per side` : word,
    step: TIMED_STEP,
  };
}

// Every written line of the card, "1×5 @ 120 kg, 3×4–6 @ 140 kg", or "added" for none; a line
// reads "3×8–10/side @ 30 kg" when the exercise is done one side at a time (`perSideOf`), and
// an optional card ends with "· optional" (§1).
export function prescriptionLine(exercise, perSide = false) {
  if (!exercise.lines.length) {
    return "added";
  }
  const text = exercise.lines.map((line) => writtenLine(line, perSide)).join(", ");
  return exercise.lines.every((line) => line.opt) ? `${text} · optional` : text;
}

function writtenLine(line, perSide) {
  const lo = line.lo;
  const hi = line.hi;
  let reps = "";
  if (lo !== null && hi !== null && lo !== hi) {
    reps = `${lo}${EN_DASH}${hi}`;
  } else if (lo !== null || hi !== null) {
    reps = String(hi ?? lo);
  }
  const unit = line.u || "";
  const side = perSide ? SIDE_MARK : "";
  const scheme = reps ? `${line.s}×${reps}${unit}${side}` : `${line.s} sets`;
  if (line.kg === null) {
    return scheme;
  }
  return `${scheme} @ ${formatKg(line.kg)} kg`;
}

export function formatKg(kg) {
  if (kg === null) {
    return "BW";
  }
  return String(Math.round(kg * 100) / 100);
}

function capitalise(name) {
  if (!name) {
    return "";
  }
  return name.charAt(0).toUpperCase() + name.slice(1);
}

function clampReps(reps) {
  const value = Math.round(Number(reps));
  if (!Number.isFinite(value)) {
    return 1;
  }
  return Math.min(999, Math.max(1, value));
}

function clampKg(kg) {
  if (kg === null) {
    return null;
  }
  const value = Number(kg);
  if (!Number.isFinite(value) || value < 0) {
    return null;
  }
  return Math.round(value * 100) / 100;
}

// ---------------------------------------------------------------------------------------
// The actions. Each one takes the state and returns the next one; the page saves it and
// redraws.
// ---------------------------------------------------------------------------------------

function next(state) {
  return structuredClone(state);
}

export function setReps(state, xi, si, reps) {
  const after = next(state);
  after.x[xi].sets[si].reps = clampReps(reps);
  return after;
}

export function bumpReps(state, xi, si, delta) {
  return setReps(state, xi, si, state.x[xi].sets[si].reps + delta);
}

export function setKg(state, xi, si, kg) {
  const after = next(state);
  after.x[xi].sets[si].kg = clampKg(kg);
  return after;
}

export function bumpKg(state, xi, si, delta) {
  const current = state.x[xi].sets[si].kg;
  // Bodyweight is below zero: one tap down from 0 kg goes back to BW, one tap up leaves it.
  if (current === null) {
    return setKg(state, xi, si, delta > 0 ? KG_STEP : null);
  }
  const value = current + delta;
  return setKg(state, xi, si, value < 0 ? null : value);
}

export function toggleDone(state, xi, si, seconds) {
  const after = next(state);
  const set = after.x[xi].sets[si];
  set.done = !set.done;
  set.t = set.done ? Math.max(0, Math.round(seconds)) : null;
  return after;
}

// The "Set" pill's "+": an unticked main row at the end, a copy of the card's last main row, or
// of its last row when it has none (§1).
export function addSet(state, xi) {
  const after = next(state);
  const sets = after.x[xi].sets;
  const model = sets.findLast((set) => !set.w) || sets[sets.length - 1];
  sets.push({ ...model, done: false, t: null, w: false });
  return after;
}

// The "Warm-up" pill's "+": an unticked warm-up row after the card's last one, a copy of it; with
// none, at the top, a copy of the first set that stands for no line (§1).
export function addWarmup(state, xi) {
  const after = next(state);
  const sets = after.x[xi].sets;
  const at = sets.findLastIndex((set) => set.w);
  let model;
  if (at < 0) {
    model = { ...sets[0], p: null };
  } else {
    model = sets[at];
  }
  sets.splice(at + 1, 0, { ...model, done: false, t: null, w: true });
  return after;
}

// The two pills' "−": the card's last main row, or its last warm-up row. Neither takes the
// card's last set.
export function removeSet(state, xi) {
  return removeLast(state, xi, false);
}

export function removeWarmup(state, xi) {
  return removeLast(state, xi, true);
}

function removeLast(state, xi, warmup) {
  const sets = state.x[xi].sets;
  const at = sets.findLastIndex((set) => set.w === warmup);
  if (at < 0 || sets.length <= 1) {
    return state;
  }
  const after = next(state);
  after.x[xi].sets.splice(at, 1);
  return after;
}

export function swapExercise(state, xi, name) {
  const after = next(state);
  const exercise = after.x[xi];
  exercise.n = name;
  // Each set keeps the line it stood for, so the ingest knows what it replaced (§4); the lines'
  // written loads and cues do not carry over, because they were the other exercise's.
  for (const line of exercise.lines) {
    line.kg = null;
    line.cue = null;
  }
  return after;
}

// `at` is the index the new card takes: the end for "Add an exercise", the place after a card
// for that card's "Insert". `bodyweight` is the catalog's word on the exercise.
export function addExercise(state, name, bodyweight, at = state.x.length) {
  const kg = bodyweight ? null : ADDED_KG;
  const sets = [];
  for (let i = 0; i < ADDED_SETS; i += 1) {
    sets.push({ reps: ADDED_REPS, kg, done: false, t: null, p: null, w: false });
  }
  return insertAdded(next(state), at, name, sets);
}

function insertAdded(after, at, name, sets) {
  const id = after.nextId;
  after.nextId += 1;
  after.x.splice(at, 0, { id, n: name, note: "", lines: [], sets });
  return after;
}

// A set's mark, warm-up or main. The page shows it, the Markdown export writes it, and the log
// carries it as each entry's `w` (§1, DESIGN_strength_progress.md §6).
export function toggleWarmup(state, xi, si) {
  const after = next(state);
  const set = after.x[xi].sets[si];
  set.w = !set.w;
  return after;
}

export function removeExercise(state, xi) {
  const after = next(state);
  after.x.splice(xi, 1);
  return after;
}

export function moveExercise(state, xi, delta) {
  const target = xi + delta;
  if (target < 0 || target >= state.x.length) {
    return state;
  }
  const after = next(state);
  const [moved] = after.x.splice(xi, 1);
  after.x.splice(target, 0, moved);
  return after;
}

// The Order sheet's "Trade places": the cards at `a` and `b` trade places (§1).
export function swapExercises(state, a, b) {
  const last = state.x.length - 1;
  if (a === b || a < 0 || b < 0 || a > last || b > last) {
    return state;
  }
  const after = next(state);
  [after.x[a], after.x[b]] = [after.x[b], after.x[a]];
  return after;
}

// The Order sheet's other move: the card at `from` goes right above the card at `before`, or
// to the end when `before` is the number of cards (§1).
export function moveExerciseAbove(state, from, before) {
  const count = state.x.length;
  if (from < 0 || from >= count || before < 0 || before > count) {
    return state;
  }
  if (before === from || before === from + 1) {
    // It is already right above that card.
    return state;
  }
  const after = next(state);
  const [moved] = after.x.splice(from, 1);
  after.x.splice(before > from ? before - 1 : before, 0, moved);
  return after;
}

export function setExerciseNote(state, xi, text) {
  const after = next(state);
  after.x[xi].note = text;
  return after;
}

export function setSessionNote(state, text) {
  const after = next(state);
  after.note = text;
  return after;
}

// ---------------------------------------------------------------------------------------
// Finishing (§4): the first Finish stops the clock. The log, and every set ticked after it,
// carry that moment, so an edited log sent again replaces the first instead of adding one.
// ---------------------------------------------------------------------------------------

// The Start button starts the clock, and so does the first ticked set if the athlete forgot it.
// After a timer reset, the sets already ticked keep their moment and are measured from the new
// start; one ticked before it counts as 0 (§1).
export function startClock(state, now) {
  if (state.startedAt) {
    return state;
  }
  const after = next(state);
  after.startedAt = now;
  if (after.clockWas !== null) {
    const shift = (after.clockWas - now) / 1000;
    for (const exercise of after.x) {
      for (const set of exercise.sets) {
        if (set.done && set.t !== null) {
          set.t = Math.max(0, Math.round(set.t + shift));
        }
      }
    }
    after.clockWas = null;
  }
  return after;
}

// The timer reset brings the Start button back, and takes the Finish with it: the next Finish
// sends a log with the new start and end, which replaces the one already sent (§4).
export function resetClock(state) {
  if (!state.startedAt) {
    return state;
  }
  const after = next(state);
  after.clockWas = after.startedAt;
  after.startedAt = null;
  after.finishedAt = null;
  return after;
}

// Resume after a Finish tapped by mistake: the clock runs on from the same start, as if Finish
// had never been tapped, and the next Finish replaces the log already sent (§1).
export function resumeClock(state) {
  if (!state.finishedAt) {
    return state;
  }
  const after = next(state);
  after.finishedAt = null;
  return after;
}

export function clockAt(state, now) {
  return state.finishedAt ?? now;
}

export function markFinished(state, now) {
  if (state.finishedAt) {
    return state;
  }
  // A Finish after a timer reset starts the clock at `now`, so the session keeps valid times.
  const after = next(startClock(state, now));
  after.finishedAt = now;
  return after;
}

// ---------------------------------------------------------------------------------------
// Undo (§1). The history is a list of `{ state, card }`: the state before a change, and the id
// of the card the change was made on, or null for a change to the page as a whole. Undo never
// takes back a Finish: the sent log stays sent.
// ---------------------------------------------------------------------------------------

export function record(history, before, card) {
  return [...history, { state: before, card }].slice(-UNDO_DEPTH);
}

export function undoAll(history, state) {
  if (!history.length) {
    return null;
  }
  const restored = next(history[history.length - 1].state);
  restored.finishedAt = state.finishedAt;
  return { state: restored, history: history.slice(0, -1) };
}

export function canUndoCard(history, card) {
  return history.some((entry) => entry.card === card);
}

// Puts the card back as it was before its own last change, wherever it sits now, and leaves
// every other card alone. The states saved after that change still hold the card as it was,
// so they get its restored copy too, or an Undo further back would bring the change back.
export function undoCard(history, state, card) {
  const index = history.findLastIndex((entry) => entry.card === card);
  const xi = state.x.findIndex((exercise) => exercise.id === card);
  if (index < 0 || xi < 0) {
    return null;
  }
  const old = history[index].state.x.find((exercise) => exercise.id === card);
  const after = next(state);
  after.x[xi] = structuredClone(old);
  const kept = history.filter((_, i) => i !== index).map((entry, i) => {
    if (i < index) {
      return entry;
    }
    const patched = next(entry.state);
    const at = patched.x.findIndex((exercise) => exercise.id === card);
    if (at >= 0) {
      patched.x[at] = structuredClone(old);
    }
    return { state: patched, card: entry.card };
  });
  return { state: after, history: kept };
}

// ---------------------------------------------------------------------------------------
// The log payload (§4): one entry per written line a card's done sets stand for, and one for
// its done sets that stand for none; the card's note rides on its last entry. Each entry's `w`
// lists the positions of its warm-up sets, `[]` for none (DESIGN_strength_progress.md §6).
// ---------------------------------------------------------------------------------------

export function buildLog(state, now) {
  const ready = startClock(state, now);
  const end = clockAt(ready, now);
  const log = {
    v: PAYLOAD_VERSION,
    r: ready.r,
    // The day the athlete lifted, from the phone's clock, which can differ from the session's
    // date when they train early or late; `r` still says which session this stood for.
    d: localDate(end),
    st: formatClock(ready.startedAt),
    en: formatClock(end),
    x: [],
  };
  for (const exercise of ready.x) {
    const byLine = new Map();
    for (const set of exercise.sets.filter((one) => one.done)) {
      if (!byLine.has(set.p)) {
        byLine.set(set.p, []);
      }
      byLine.get(set.p).push(set);
    }
    if (!byLine.size) {
      continue;
    }
    for (const [p, sets] of byLine) {
      const entry = { n: exercise.n };
      if (p !== null) {
        entry.p = p;
      }
      entry.sets = sets.map((set) => [set.reps, set.kg, set.t ?? 0]);
      entry.w = sets.flatMap((set, i) => (set.w ? [i] : []));
      log.x.push(entry);
    }
    if (exercise.note && exercise.note.trim()) {
      log.x[log.x.length - 1].note = exercise.note.trim();
    }
  }
  if (ready.note && ready.note.trim()) {
    log.note = ready.note.trim();
  }
  return log;
}

export function logText(log) {
  return JSON.stringify(log);
}

export function byteLength(text) {
  return new TextEncoder().encode(text).length;
}

export function finish(state, now) {
  // `sendData` caps the message at 4,096 bytes (§4), so the page checks before it sends.
  const log = buildLog(state, now);
  const text = logText(log);
  const bytes = byteLength(text);
  return { log, text, bytes, fits: bytes <= MAX_LOG_BYTES };
}

// The message Import from text sends to the bot (DESIGN_gym_import.md §4.1): trimmed workout
// text pinned to the opened session's day, checked against Telegram's 4,096-byte cap.
export function importPayload(day, rawText) {
  const text = String(rawText ?? "").trim();
  const payload = JSON.stringify({ [IMPORT_REQUEST]: { d: day, text } });
  const bytes = byteLength(payload);
  return { payload, text, bytes, ok: text.length > 0 && bytes <= MAX_LOG_BYTES };
}

export function doneSetCount(state) {
  let count = 0;
  for (const exercise of state.x) {
    count += exercise.sets.filter((set) => set.done).length;
  }
  return count;
}

export function lastSetSeconds(state) {
  let last = 0;
  for (const exercise of state.x) {
    for (const set of exercise.sets) {
      if (set.done && set.t !== null && set.t > last) {
        last = set.t;
      }
    }
  }
  return last;
}

// What the header shows: the session's total time, and the rest time since the last ticked
// set. Before Start both read 00:00; after Finish the rest timer hides (§1).
export function clockDisplay(state, now) {
  if (!state.startedAt) {
    return { total: formatMMSS(0), rest: formatMMSS(0) };
  }
  const elapsed = (clockAt(state, now) - state.startedAt) / 1000;
  const total = formatMMSS(elapsed);
  if (state.finishedAt) {
    return { total, rest: null };
  }
  if (doneSetCount(state) === 0) {
    return { total, rest: formatMMSS(0) };
  }
  return { total, rest: formatMMSS(elapsed - lastSetSeconds(state)) };
}

// ---------------------------------------------------------------------------------------
// The exercise catalog, `exercises.json` (DESIGN_exercise_table.md §8): one row per class, with
// its key `k`, its words `w`, its pattern `p`, its gear `g`, whether it is bodyweight `b`, its
// photos id `f`, `o` when it is done one side at a time, `a`, the names people use for it
// (§3.2), and its groups under By movement `mv` and By muscle `mu`
// (DESIGN_strength_progress.md §8). The page searches the words and those names, prints the
// words as `shown` writes them, and stores and sends the key.
// ---------------------------------------------------------------------------------------

// The words of "squat: belt squat" after the category, or all of them when there is none.
function nameAfterCategory(words) {
  const colon = words.indexOf(": ");
  return colon < 0 ? words : words.slice(colon + 2);
}

// A name that starts with the first typed word comes first, then a name that holds it, then an
// entry that matched through its category only.
function nameRank(name, first) {
  if (name.startsWith(first)) {
    return 0;
  }
  return name.includes(first) ? 1 : 2;
}

// The word "weighted" is left out of what is typed: a weighted twin is its class with a load.
// The hits are ranked on the name after the category, because every entry starts with its
// category and "curl" would otherwise fill the list with the curl category and hide "leg curl".
// A name people use ranks like the name (§3.2): "back extension" puts "hyperextension" first.
// `filter` is null, or the `{ keep, words }` of `patternFilter` or `replaceFilter`.
export function searchExercises(catalog, query, filter) {
  const tokens = String(query || "").toLowerCase().split(/\s+/)
    .filter((token) => token && token !== "weighted");
  const scoped = filter ? catalog.filter(filter.keep) : catalog;
  if (!tokens.length && !filter) {
    return [];
  }
  const first = tokens.length ? tokens[0] : "";
  // `t` is the words respelled, "single arm" for "one arm" (DESIGN_exercise_table.md §7).
  const holds = (row, token) => row.w.includes(token) || (row.t || "").includes(token)
    || (row.a || "").includes(token);
  const hits = scoped.filter((row) => tokens.every((token) => holds(row, token)))
    .map((row) => {
      const name = nameAfterCategory(row.w);
      const also = row.a ? row.a.split(", ") : [];
      const rank = Math.min(...[name, ...also].map((each) => nameRank(each, first)));
      return { row, name, rank };
    });
  hits.sort((a, b) => {
    if (a.rank !== b.rank) {
      return a.rank - b.rank;
    }
    if (a.name.length !== b.name.length) {
      return a.name.length - b.name.length;
    }
    if (a.row.w.length !== b.row.w.length) {
      return a.row.w.length - b.row.w.length;
    }
    return a.row.w < b.row.w ? -1 : 1;
  });
  return hits.map((hit) => hit.row);
}

// The exercises of one movement pattern, the filter the chip's Replace keeps, named in the
// pattern's words; null for none.
export function patternFilter(pattern) {
  if (!pattern) {
    return null;
  }
  return { keep: (row) => row.p === pattern, words: pattern.replace(/_/g, " ") };
}

// A card's groups under the grouping in force, from its movements' rows: "other" for a key the
// catalog lacks (DESIGN_strength_progress.md §8). The page never works a group out.
export function groupsOf(catalog, key, grouping) {
  const field = grouping === "muscle" ? "mu" : "mv";
  const found = [];
  for (const part of partsOf(key)) {
    for (const group of rowOf(catalog, part)?.[field] || ["other"]) {
      if (!found.includes(group)) {
        found.push(group);
      }
    }
  }
  return found;
}

// The filter of a card's Replace (DESIGN_strength_progress.md §4.3): the exercises sharing a
// group with the card under the grouping in force, named in its ids' words, "lats, biceps". A
// card in Other keeps its pattern's filter, and a chain or a key the catalog lacks has none.
export function replaceFilter(catalog, key, grouping) {
  const row = rowOf(catalog, key);
  if (!row) {
    return null;
  }
  const groups = groupsOf(catalog, key, grouping);
  if (groups.includes("other")) {
    return patternFilter(row.p);
  }
  const field = grouping === "muscle" ? "mu" : "mv";
  return {
    keep: (other) => (other[field] || []).some((group) => groups.includes(group)),
    words: groups.map((group) => group.toLowerCase().replace(/_/g, " ")).join(", "),
  };
}

// Free Exercise DB serves its photos from its public repository (DESIGN_gym_logger.md §2).
export const PHOTO_BASE = "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/exercises/";

// The words as the page prints them (DESIGN_exercise_table.md §8): "squat: belt squat" is
// "[Squat] Belt squat", and words with no category, "pull up", are "Pull up".
export function shown(words) {
  const colon = words.indexOf(": ");
  if (colon < 0) {
    return capitalise(words);
  }
  return `[${capitalise(words.slice(0, colon))}] ${capitalise(nameAfterCategory(words))}`;
}

// The sign between the keys of a chain, several movements done as one set
// (DESIGN_strength_combos.md §3). No key of the catalog holds it.
export const CHAIN_JOINER = ">";
const CHAIN_ARROW = " → ";

// The keys of a chain's movements in order, or the key alone for one exercise.
export function partsOf(key) {
  return key.split(CHAIN_JOINER);
}

// The three edits a tapped chip offers (DESIGN_strength_combos.md §6): each takes the card's key
// and the index of the tapped movement, and gives the key the page hands to `swapExercise`.
export function replacePart(key, part, pick) {
  const parts = partsOf(key);
  parts[part] = pick;
  return parts.join(CHAIN_JOINER);
}

export function removePart(key, part) {
  const parts = partsOf(key);
  parts.splice(part, 1);
  return parts.join(CHAIN_JOINER);
}

export function chainAfter(key, part, pick) {
  const parts = partsOf(key);
  parts.splice(part + 1, 0, pick);
  return parts.join(CHAIN_JOINER);
}

// The words after the category that more than one row reads as, worked out once per catalog.
const sharedNames = new WeakMap();

function sharedOf(catalog) {
  if (sharedNames.has(catalog)) {
    return sharedNames.get(catalog);
  }
  const counts = new Map();
  for (const row of catalog) {
    const name = nameAfterCategory(row.w);
    counts.set(name, (counts.get(name) || 0) + 1);
  }
  const shared = new Set([...counts].filter(([, n]) => n > 1).map(([name]) => name));
  sharedNames.set(catalog, shared);
  return shared;
}

// The catalog's row for one key, or undefined when it lacks the key.
function rowOf(catalog, key) {
  return catalog.find((entry) => entry.k === key);
}

// One name per movement, as the card's chips print them (DESIGN_strength_combos.md §6): a plain
// exercise reads "[Squat] Goblet squat"; a chain's movements drop the category unless their
// name is shared, "[Row] Face pull". A key the catalog lacks shows as it is.
export function chipsOf(catalog, key) {
  const parts = partsOf(key);
  return parts.map((part) => {
    const row = rowOf(catalog, part);
    if (!row) {
      return part;
    }
    const name = nameAfterCategory(row.w);
    if (parts.length === 1 || sharedOf(catalog).has(name)) {
      return shown(row.w);
    }
    return capitalise(name);
  });
}

// What the page prints for a key.
export function wordsOf(catalog, key) {
  return chipsOf(catalog, key).join(CHAIN_ARROW);
}

// A chain shows its first movement's photos.
export function photosOf(catalog, key) {
  const row = rowOf(catalog, partsOf(key)[0]);
  if (!row || !row.f) {
    return [];
  }
  return [0, 1].map((index) => `${PHOTO_BASE}${row.f}/${index}.jpg`);
}

export function patternOf(catalog, key) {
  const row = rowOf(catalog, key);
  return row ? row.p : null;
}

// The marks of the body regions a key's movements work, each once: "🦵💪" for a squat chained
// to a press, "" when none has one (DESIGN_exercise_table.md §3.9).
export function marksOf(catalog, key) {
  const marks = partsOf(key).map((part) => rowOf(catalog, part)?.r).filter(Boolean);
  return [...new Set(marks)].join("");
}

// Whether a key is done one side at a time: its reps are per side and a set is both sides
// (DESIGN_strength_tracking.md §4). A one-sided movement makes it so when it appears an odd
// number of times: twice is once on each side inside a chain's round (DESIGN_strength_combos.md
// §3).
export function perSideOf(catalog, key) {
  const parts = partsOf(key);
  return parts.some((part) => Boolean(rowOf(catalog, part)?.o)
    && parts.filter((other) => other === part).length % 2 === 1);
}

// ---------------------------------------------------------------------------------------
// Clock and date, all local (§4: `st` and `en` are local clock times).
// ---------------------------------------------------------------------------------------

export function formatClock(ms) {
  const when = new Date(ms);
  return `${pad(when.getHours())}:${pad(when.getMinutes())}`;
}

export function localDate(ms) {
  const when = new Date(ms);
  return `${when.getFullYear()}-${pad(when.getMonth() + 1)}-${pad(when.getDate())}`;
}

export function formatDay(iso) {
  const parts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  if (!parts) {
    return String(iso || "");
  }
  const when = new Date(Number(parts[1]), Number(parts[2]) - 1, Number(parts[3]));
  return `${DAYS[when.getDay()]} ${MONTHS[when.getMonth()]} ${when.getDate()}`;
}

export function formatMMSS(seconds) {
  const whole = Math.max(0, Math.round(seconds));
  return `${pad(Math.floor(whole / 60))}:${pad(whole % 60)}`;
}

function pad(value) {
  return String(value).padStart(2, "0");
}
