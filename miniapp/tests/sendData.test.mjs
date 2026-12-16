// What only a browser can show. The Finish watchdog (DESIGN_gym_logger.md §4): Telegram closes
// the app when it takes the log, so a page still open afterwards means the log never left. And
// a past log opened from the calendar's day sheet (§8), and the plan page's deload row.
// Run from the repository root: node --test miniapp/tests/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";

import * as logic from "../logic.js";
import * as storage from "../storage.js";
import { freePort, servePage } from "./serve.mjs";

// A Telegram client that answers every call and then does nothing with the log.
const STUB_TELEGRAM = () => {
  window.__sent = [];
  window.__backButton = false;
  window.__backHandlers = [];
  window.__verticalSwipesOff = false;
  window.__closingConfirm = false;
  window.__closingCalls = [];
  window.__backClick = () => {
    for (const handler of [...window.__backHandlers]) {
      handler();
    }
  };
  window.Telegram = {
    WebApp: {
      platform: "android",
      initData: "",
      isVersionAtLeast: () => true,
      ready: () => {},
      expand: () => {},
      disableVerticalSwipes: () => { window.__verticalSwipesOff = true; },
      enableClosingConfirmation: () => {
        window.__closingConfirm = true;
        window.__closingCalls.push(true);
      },
      disableClosingConfirmation: () => {
        window.__closingConfirm = false;
        window.__closingCalls.push(false);
      },
      showAlert: (message) => { window.__alert = message; },
      BackButton: {
        show: () => { window.__backButton = true; },
        hide: () => { window.__backButton = false; },
        onClick: (handler) => { window.__backHandlers.push(handler); },
        offClick: (handler) => {
          window.__backHandlers = window.__backHandlers.filter((one) => one !== handler);
        },
      },
      MainButton: {
        setText: () => {},
        show: () => { window.__mainButton = true; },
        hide: () => { window.__mainButton = false; },
        onClick: (handler) => { window.__finish = handler; },
      },
      sendData: (text) => { window.__sent.push(text); },
    },
  };
};

async function browser() {
  // Playwright and Chromium are not part of the page; without them there is nothing to run.
  try {
    const { chromium } = await import("playwright");
    return await chromium.launch({ executablePath: "/snap/bin/chromium", headless: true });
  } catch (problem) {
    return null;
  }
}

// Runs `drive(page, site)` on a phone-sized page inside the stub Telegram, with `miniapp/`
// served at `site`. Pass `initScript: null` (or a custom one) for a plain-browser run.
async function onPhone(t, drive, { initScript = STUB_TELEGRAM } = {}) {
  const engine = await browser();
  if (!engine) {
    t.skip("playwright or chromium is missing");
    return;
  }
  const port = await freePort();
  const server = await servePage(port);
  try {
    const page = await (await engine.newContext({ viewport: { width: 390, height: 844 } }))
      .newPage();
    // The real script would replace the stub, and it is not needed to drive the page.
    await page.route("**/telegram-web-app.js", (route) => route.abort());
    if (initScript) {
      await page.addInitScript(initScript);
    }
    await drive(page, `http://127.0.0.1:${port}`);
  } finally {
    await engine.close();
    server.kill();
  }
}

test("a log Telegram does not take comes back as a sheet to copy", async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");

    // Inside Telegram, Finish is the app's own bottom button and the page's one is hidden.
    assert.equal(await page.locator("#finish").isVisible(), false);
    await page.locator(".card").first().locator(".set")
      .nth(0)
      .locator(".tick")
      .click();
    await page.evaluate(() => window.__finish());

    // The log reaches Telegram, and the sheet is not up yet.
    const sent = await page.evaluate(() => window.__sent);
    assert.equal(sent.length, 1);
    assert.equal(JSON.parse(sent[0]).x[0].n, "SQUAT/BELT_SQUAT");
    assert.equal(await page.locator("#output-sheet").isVisible(), false);

    // The app is still open after the watchdog, so the athlete is given the log to copy.
    await page.waitForSelector("#output-sheet:not([hidden])", { timeout: 4000 });
    assert.match(await page.locator("#output-hint").textContent(), /Tap Retry/);
    assert.equal(await page.locator("#output-text").inputValue(), sent[0]);

    // Retry sends the same log again, since the bot keeps only the last one.
    await page.locator("#output-retry").click();
    assert.deepEqual(await page.evaluate(() => window.__sent), [sent[0], sent[0]]);
  });
});

test("a note still being typed when Telegram's button is tapped goes out with the log",
  async (t) => {
    await onPhone(t, async (page, site) => {
      await page.goto(`${site}/`, { waitUntil: "networkidle" });
      await page.waitForSelector(".card");
      const card = page.locator(".card").first();
      await card.locator(".set").nth(0).locator(".tick")
        .click();

      // Telegram's button is not part of the page, so a tap on it leaves the cursor in the
      // field and the field's `change` never fires by itself.
      await card.locator("input.note").pressSequentially("lighter on purpose");
      await page.evaluate(() => window.__finish());
      const [first] = await page.evaluate(() => window.__sent);
      assert.equal(JSON.parse(first).x[0].note, "lighter on purpose");

      await page.locator("#output-sheet:not([hidden])").waitFor({ timeout: 4000 });
      await page.locator("#output-close").click();
      await page.locator("#session-note").pressSequentially("still a bit sick");
      await page.evaluate(() => window.__finish());
      const sent = await page.evaluate(() => window.__sent);
      assert.equal(JSON.parse(sent[1]).note, "still a bit sick");
    });
  });

// The sticky header's reset and resume buttons take two taps within 1 s (§1).
async function tapHeader(page, selector) {
  await page.locator(selector).click();
  await page.locator(selector).click();
}

test("the Order sheet makes two tapped exercises trade places", async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    const names = () => page.locator(".card .chip").allTextContents();
    const before = await names();

    // The sheet covers the page, so Telegram's bottom button hides under it.
    await page.locator("#order").click();
    assert.equal(await page.evaluate(() => window.__mainButton), false);
    const rows = page.locator("#order-rows .order-row");
    assert.equal(await rows.count(), before.length);
    // The belt squat's line shows its heaviest load, not its warm-up's.
    assert.equal(await rows.nth(0).locator(".order-load").textContent(), "140 kg");

    // A tap on the picked line lets it go; two different lines trade places.
    await rows.nth(0).click();
    await rows.nth(0).click();
    assert.deepEqual(await names(), before);
    await rows.nth(0).click();
    await rows.nth(3).click();
    const after = await names();
    assert.equal(after[0], before[3]);
    assert.equal(after[3], before[0]);
    assert.equal(await page.locator("#order-rows .swapped").count(), 2);

    // One swap is one Undo step.
    await page.locator("#order-close").click();
    assert.equal(await page.evaluate(() => window.__mainButton), true);
    await page.locator("#undo").click();
    assert.deepEqual(await names(), before);
  });
});

test("the Order sheet's Move above puts the first tapped exercise above the second", async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    const names = () => page.locator(".card .chip").allTextContents();
    const before = await names();
    const rows = page.locator("#order-rows .order-row");

    // The end line shows only under Move above, once a line is picked.
    await page.locator("#order").click();
    await rows.nth(0).click();
    assert.equal(await page.locator("#order-end").isVisible(), false);
    await page.locator("#order-move").click();
    assert.equal(await page.locator("#order-rows .picked").count(), 0);
    assert.match(await page.locator("#order-hint").textContent(), /goes above/);

    // The fourth exercise goes above the first; the others keep their order.
    await rows.nth(3).click();
    assert.equal(await page.locator("#order-end").isVisible(), true);
    await rows.nth(0).click();
    assert.deepEqual((await names()).slice(0, 4), [before[3], before[0], before[1], before[2]]);
    assert.equal(await page.locator("#order-rows .swapped").count(), 1);

    // The first line goes to the end, and one Undo step takes that back.
    await rows.nth(0).click();
    await page.locator("#order-end").click();
    const moved = await names();
    assert.equal(moved[moved.length - 1], before[3]);

    // The last line put at the end again moves nothing, and stays picked.
    await rows.last().click();
    await page.locator("#order-end").click();
    assert.deepEqual(await names(), moved);
    assert.equal(await page.locator("#order-rows .picked").count(), 1);
    assert.equal(await page.locator("#order-rows .swapped").count(), 0);

    // A reopened sheet is back on Trade places.
    await page.locator("#order-close").click();
    await page.locator("#undo").click();
    assert.deepEqual((await names()).slice(0, 4), [before[3], before[0], before[1], before[2]]);
    await page.locator("#order").click();
    assert.equal(await page.locator("#order-trade").getAttribute("aria-pressed"), "true");
  });
});

// The demo session writes the belt squat as 1×5 @ 120, then 3×4–6 @ 140: one card (§1).
test("a warm-up and its main sets are one card, each row's mark a warm-up switch", async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    const card = page.locator(".card").first();
    const marks = () => card.locator(".mark").allTextContents();
    assert.equal(await card.locator(".card-pres").textContent(), "1×5 @ 120 kg, 3×4–6 @ 140 kg");
    assert.deepEqual(await marks(), ["W", "1", "2", "3"]);

    // A warm-up row goes under the warm-up; a tap on a main row's mark makes it a warm-up.
    await card.getByRole("button", { name: "Add a warm-up set" }).click();
    assert.deepEqual(await marks(), ["W", "W", "1", "2", "3"]);
    await card.locator(".mark").nth(2).click();
    assert.deepEqual(await marks(), ["W", "W", "W", "1", "2"]);

    // The card's ↶ takes back one change at a time.
    await card.locator(".pill.undo").click();
    assert.deepEqual(await marks(), ["W", "W", "1", "2", "3"]);
  });
});

// Each of the two split pills is one cell: its left half takes a row away, its right half adds
// one, and a tap on the word over them lands on the half under it (§1).
test("the split pills' halves add and remove main and warm-up rows", async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    const card = page.locator(".card").first();
    const marks = () => card.locator(".mark").allTextContents();
    const tap = async (pill, side) => {
      const cell = card.locator(".split").nth(pill);
      const box = await cell.boundingBox();
      // Just off the middle, so the tap lands on the word as well as on the half.
      const x = side === "left" ? box.width * 0.4 : box.width * 0.6;
      await cell.click({ position: { x, y: box.height / 2 } });
    };
    assert.deepEqual(await card.locator(".split").allTextContents(), ["−+Warm-up", "−+Set"]);
    await tap(1, "right");
    assert.deepEqual(await marks(), ["W", "1", "2", "3", "4"]);
    await tap(1, "left");
    assert.deepEqual(await marks(), ["W", "1", "2", "3"]);
    await tap(0, "right");
    assert.deepEqual(await marks(), ["W", "W", "1", "2", "3"]);
    await tap(0, "left");
    await tap(0, "left");
    assert.deepEqual(await marks(), ["1", "2", "3"]);
    // With no warm-up row left, the left half of the warm-up pill does nothing.
    await tap(0, "left");
    assert.deepEqual(await marks(), ["1", "2", "3"]);
  });
});

// Thursday 24 September as its month's file brings it: the sheet, and the gym log beside its
// session. The curls were added, the leg press stood for the squat, the pull-ups were not done.
const LOGGED_DAY = {
  x: [{ i: "🏋️", g: "ok" }],
  u: [],
  c: 0,
  s: 0,
  sheet: [["Done", ["✅ 🏋️ Gym: lower body strength — 60 min"]]],
  gym: {
    s: {
      v: 2,
      r: 727,
      d: "2026-09-24",
      t: "Gym: lower body strength",
      x: [{ n: "SQUAT/BELT_SQUAT", s: 3, lo: 4, hi: 6, kg: 140 },
          { n: "PULL_UP/PULL_UP", s: 3, lo: 6, hi: 8, kg: null }],
      notes: "",
    },
    l: {
      v: 2,
      r: 727,
      d: "2026-09-24",
      st: "18:02",
      en: "19:05",
      x: [{ n: "CURL/BARBELL_BICEPS_CURL", sets: [[10, 30, 60]] },
          { n: "SQUAT/LEG_PRESS", p: 1, sets: [[5, 120, 200], [6, 140, 400]] }],
    },
  },
};

const CALENDAR = {
  v: 1,
  at: "2026-09-25T07:02",
  today: "2026-09-25",
  from: "2026-08-28",
  to: "2026-11-06",
  goal: null,
  goals: [],
  meso: [],
  fit: ["2026-08-28", "2026-11-06"],
  days: { "2026-09-24": LOGGED_DAY },
};

async function packed(snapshot) {
  // As `calendar_page.pack` writes the button's data: zlib, then base64url.
  const bytes = new TextEncoder().encode(JSON.stringify(snapshot));
  const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate"));
  return Buffer.from(await new Response(stream).arrayBuffer()).toString("base64url");
}

test("a gym log opens from the calendar locked, and Edit lets it be sent again", async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/calendar.html#c=${await packed(CALENDAR)}`,
                    { waitUntil: "networkidle" });
    await page.locator(".cell:has(.num:text-is('24'))").click();
    await page.getByText("Open the gym log").click();
    await page.waitForSelector(".card");
    assert.match(page.url(), /index\.html#s=/);

    // Locked: the sets as done, no stepper, no bottom button, and a tick that does nothing.
    // The log holds keys, and the cards show their words (DESIGN_exercise_table.md §8) after
    // the icon of their body region (§3.9).
    assert.deepEqual(await page.locator(".card-title").allTextContents(),
                     ["💪 [Curl] Barbell biceps curl", "🦵 [Squat] Leg press", "💪 Pull up"]);
    assert.equal(await page.locator("#tally").textContent(), "· 3 sets done");
    assert.match(await page.locator("#opened-note").textContent(), /Tap Edit/);
    assert.equal(await page.locator(".step").first().isVisible(), false);
    assert.equal(await page.locator("#reset").isVisible(), false);
    assert.equal(await page.locator("#order").isVisible(), false);
    assert.equal(await page.evaluate(() => window.__mainButton), false);
    await page.locator(".tick").first().click({ force: true });
    assert.equal(await page.locator("#tally").textContent(), "· 3 sets done");

    // Edit unlocks the cards on one tap and brings the bottom button back; the log keeps its day.
    await page.locator("#edit").click();
    assert.equal(await page.evaluate(() => window.__mainButton), true);
    assert.equal(await page.locator("#order").isVisible(), true);
    await page.locator(".card").first().locator(".set").first().locator(".step")
      .last()
      .click();
    await page.evaluate(() => window.__finish());
    const sent = JSON.parse((await page.evaluate(() => window.__sent))[0]);
    assert.deepEqual([sent.d, sent.st, sent.en], ["2026-09-24", "18:02", "19:05"]);
    assert.deepEqual(sent.x[0].sets, [[10, 32.5, 60]]);
    // The stored log has no `w`, so the page sends its guess: no warm-up here
    // (DESIGN_strength_progress.md §6).
    assert.deepEqual(sent.x[1], { ...LOGGED_DAY.gym.l.x[1], w: [] });

    // Lock puts the cards out of reach again on one tap, and Telegram's ← returns to the calendar.
    await page.locator("#edit").click();
    assert.equal(await page.locator(".step").first().isVisible(), false);
    assert.equal(await page.evaluate(() => window.__backButton), true);
    await page.evaluate(() => window.__backClick());
    await page.waitForURL(/calendar\.html/);
  });
});

// Wednesday 4 November, inside a deload (DESIGN_deload_weeks.md §11.1).
test("the plan page's deload row cannot be tapped, and its rail is dashed", async (t) => {
  const snapshot = { v: 1, at: "2026-11-04T07:02", today: "2026-11-04", goals: [],
                     meso: [{ n: "Build", s: "2026-10-19", e: "2026-11-08", d: "2026-11-02" },
                            { n: "Peak", s: "2026-11-09", e: "2026-11-29" }] };
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/plan.html#c=${await packed(snapshot)}`, { waitUntil: "networkidle" });
    assert.equal(await page.evaluate(() => window.__backButton), false);
    assert.equal(await page.locator("#row-sheet").isVisible(), false);
    const row = page.locator(".plan-deload");
    assert.equal(await row.textContent(), "🔋 Deload · 2 Nov – 8 Nov");
    assert.equal(await row.locator("button").count(), 0);
    await row.click();
    assert.equal(await page.locator("#row-sheet").isVisible(), false);

    // Tapping a mesocycle opens its sheet with no chat fallback button underneath.
    await page.locator(".plan-row").first().click();
    assert.equal(await page.locator("#row-sheet").isVisible(), true);
    assert.equal(await page.locator("#sheet-body button").count(), 0);

    // The deload's row and today's are dashed; the two mesocycles' rows are not.
    assert.equal(await page.locator(".rail").count(), 4);
    const rail = page.locator(".plan-deload .rail");
    assert.match(await rail.getAttribute("class"), /\bdeload\b/);
    assert.equal(await page.locator(".rail.deload").count(), 2);
    const mask = await rail.evaluate((node) => getComputedStyle(node).maskImage);
    assert.match(mask, /repeating-linear-gradient/);
    assert.doesNotMatch(mask, /90deg/);
  });
});

// The athlete leaves the app between two sets, and Telegram loads the page again when they come
// back. The exercises' file is slow on the gym's signal: the clock is back before it (§1).
test("a reopened page shows the running clock before the exercises arrive", async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    assert.match(await page.locator("#clocks").getAttribute("class"), /\bidle\b/);
    await page.locator("#start-clock").click();
    assert.doesNotMatch(await page.locator("#clocks").getAttribute("class"), /\bidle\b/);

    let release;
    const held = new Promise((resolve) => { release = resolve; });
    await page.route("**/exercises.json*", async (route) => {
      await held;
      await route.continue();
    });
    await page.reload();
    await page.waitForSelector("#clocks:not([hidden])");
    assert.doesNotMatch(await page.locator("#clocks").getAttribute("class"), /\bidle\b/);
    assert.equal(await page.locator("#start-clock").isVisible(), false);
    assert.equal(await page.locator("#total").isVisible(), true);
    assert.equal(await page.locator("#rest").isVisible(), true);
    assert.equal(await page.locator("#rest-value").textContent(), "00:00");
    assert.equal(await page.locator(".card").count(), 0);
    // Order and Add wait for the exercises' words.
    assert.equal(await page.locator("#order").isVisible(), false);
    assert.equal(await page.locator("#add-exercise").isVisible(), false);

    release();
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#order").isVisible(), true);
    // The header and its timers stay pinned at the top as the cards scroll.
    await page.evaluate(() => window.scrollTo(0, 600));
    assert.ok(await page.evaluate(() => window.scrollY > 0));
    const headTop = await page.locator("#head").evaluate((el) => el.getBoundingClientRect().top);
    assert.equal(Math.round(headTop), 0);
  });
});

test("a Finish tapped by mistake can be resumed, and the next Finish sends again", async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    // Telegram's bottom button is not covered by a sheet, so it hides while the search is up.
    assert.equal(await page.evaluate(() => window.__mainButton), true);
    await page.locator(".card").first().locator(".replace").click();
    assert.equal(await page.evaluate(() => window.__mainButton), false);
    await page.locator("#search-close").click();
    assert.equal(await page.evaluate(() => window.__mainButton), true);

    await page.locator(".card").first().locator(".set").nth(0).locator(".tick").click();
    assert.equal(await page.locator("#total").isVisible(), true);
    assert.equal(await page.locator("#rest").isVisible(), true);
    assert.equal(await page.locator("#resume-clock").isVisible(), false);
    await page.evaluate(() => window.__finish());

    // Telegram closed the page; the athlete opens it again from the same button.
    await page.reload();
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#total").isVisible(), true);
    assert.equal(await page.locator("#rest").isVisible(), false);
    assert.equal(await page.locator("#reset-clock").isVisible(), false);
    await tapHeader(page, "#resume-clock");

    assert.equal(await page.locator("#total").isVisible(), true);
    assert.equal(await page.locator("#rest").isVisible(), true);
    assert.equal(await page.locator("#resume-clock").isVisible(), false);
    assert.equal(await page.locator("#reset-clock").isVisible(), true);
    assert.equal(await page.locator("#sent").isVisible(), false);
    await page.evaluate(() => window.__finish());
    assert.equal((await page.evaluate(() => window.__sent)).length, 1);
  });
});

// It is Monday. The coach rewrote the session after the athlete's button was built, so the
// button the bot sends with the log's summary carries the newer revision (§1).
test("a page reopened on a newer revision of the day shows the log already sent", async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    await page.locator(".card").first().locator(".set").nth(0).locator(".tick").click();
    await page.evaluate(() => window.__finish());

    const rewritten = { ...logic.demoSession(), r: 1 };
    await page.goto(`${site}/index.html#s=${logic.encodeSession(rewritten)}`);
    // A new hash alone keeps the page; Telegram loads it afresh.
    await page.reload();
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#sent").isVisible(), true);
  });
});

// A bench press, whose exercise has photos, and a split squat, whose exercise has none.
const TWO_CARDS = {
  ...logic.demoSession(),
  d: "2026-11-16",
  t: "Gym: upper and legs",
  notes: "",
  x: [{ n: "BENCH_PRESS/BENCH_PRESS", s: 3, lo: 6, hi: 8, kg: 65 },
      { n: "LUNGE/DUMBBELL_BULGARIAN_SPLIT_SQUAT", s: 3, lo: 6, hi: 8, kg: 35 }],
};

async function openTwoCards(page, site) {
  // The photos come from GitHub, which a test does not reach.
  await page.route("**/raw.githubusercontent.com/**", (route) => route.abort());
  await page.goto(`${site}/index.html#s=${logic.encodeSession(TWO_CARDS)}`,
                  { waitUntil: "networkidle" });
  await page.waitForSelector(".card");
}

// It is Tuesday. The athlete reaches for the bench press's ↓ and touches its ✕ (§1).
test("a card's ✕ deletes on the second tap, and a tap elsewhere lets it go", async (t) => {
  await onPhone(t, async (page, site) => {
    await openTwoCards(page, site);
    const names = () => page.locator(".card .chip").allTextContents();
    const before = await names();
    const del = page.locator(".card").first().locator(".del");
    const other = page.locator(".card").nth(1).locator(".del");

    // The first tap arms it and deletes nothing.
    await del.click();
    assert.match(await del.getAttribute("class"), /\barmed\b/);
    assert.equal(await del.getAttribute("aria-label"), "Tap again to delete Bench press");
    assert.deepEqual(await names(), before);

    // A tap in a number box lets it go, and the box keeps its focus and what is typed: the
    // cards were not drawn again.
    const reps = page.locator(".card").nth(1).locator(".num").first();
    await reps.click();
    await reps.pressSequentially("9");
    assert.doesNotMatch(await del.getAttribute("class"), /\barmed\b/);
    assert.equal(await del.getAttribute("aria-label"), "Delete Bench press");
    assert.equal(await reps.evaluate((field) => field === document.activeElement), true);
    assert.equal(await reps.inputValue(), "9");

    // One card is armed at a time.
    await del.click();
    await other.click();
    assert.equal(await page.locator(".del.armed").count(), 1);
    assert.match(await other.getAttribute("class"), /\barmed\b/);

    // Two taps delete the card, and the header's Undo brings it back on one tap.
    await del.click();
    await del.click();
    assert.deepEqual(await names(), before.slice(1));
    await page.locator("#undo").click();
    assert.deepEqual(await names(), before);
  });
});

test("header reset buttons take two taps within 1 second; Start and Order stay one tap",
     async (t) => {
  await onPhone(t, async (page, site) => {
    await openTwoCards(page, site);
    const start = page.locator("#start-clock");
    const resetClock = page.locator("#reset-clock");
    const reset = page.locator("#reset");

    // Start starts the clock on one tap and swaps to Reset timer.
    await start.click();
    assert.doesNotMatch(await page.locator("#clocks").getAttribute("class"), /\bidle\b/);
    assert.equal(await resetClock.isVisible(), true);

    // First tap arms Reset timer without resetting; tapping Start over switches what is armed.
    await resetClock.click();
    assert.match(await resetClock.getAttribute("class"), /\barmed\b/);
    assert.doesNotMatch(await page.locator("#clocks").getAttribute("class"), /\bidle\b/);
    await reset.click();
    assert.doesNotMatch(await resetClock.getAttribute("class"), /\barmed\b/);
    assert.match(await reset.getAttribute("class"), /\barmed\b/);

    // Waiting 1 second disarms the button by itself.
    await page.waitForTimeout(1200);
    assert.doesNotMatch(await reset.getAttribute("class"), /\barmed\b/);

    // Two taps within 1 second reset the clock and disarm Reset timer; Order opens on one tap.
    await tapHeader(page, "#reset-clock");
    assert.match(await page.locator("#clocks").getAttribute("class"), /\bidle\b/);
    assert.equal(await start.isVisible(), true);
    assert.doesNotMatch(await resetClock.getAttribute("class"), /\barmed\b/);
    await page.locator("#order").click();
    assert.equal(await page.locator("#order-sheet").isVisible(), true);
  });
});

test("an armed ✕ lets go by itself after 3 seconds, without drawing the cards again",
     async (t) => {
  await onPhone(t, async (page, site) => {
    await openTwoCards(page, site);
    const del = page.locator(".card").first().locator(".del");
    await del.click();
    // The athlete types a load while the ✕ waits; focus moves with no tap on the page.
    const kg = page.locator(".card").first().locator(".num").nth(1);
    await kg.focus();
    await kg.pressSequentially("70");
    assert.match(await del.getAttribute("class"), /\barmed\b/);
    await page.waitForTimeout(3200);
    assert.doesNotMatch(await del.getAttribute("class"), /\barmed\b/);
    assert.equal(await kg.evaluate((field) => field === document.activeElement), true);
    assert.equal(await kg.inputValue(), "70");
    assert.equal(await page.locator(".card").count(), 2);
  });
});

test("the block beside a card's name: ⇆ replaces, 📷 shows the photos, if any", async (t) => {
  await onPhone(t, async (page, site) => {
    await openTwoCards(page, site);
    const bench = page.locator(".card").first();
    const lunge = page.locator(".card").nth(1);
    const columns = (card) => card.locator(".moves")
      .evaluate((block) => getComputedStyle(block).gridTemplateColumns);

    await bench.locator(".replace").click();
    assert.equal(await page.locator("#search-sheet").isVisible(), true);
    assert.equal(await page.locator("#search-title").textContent(), "Replace Bench press");
    await page.locator("#search-close").click();

    // 📷 opens the photos and looks pressed, and a second tap closes them.
    const pic = bench.locator(".pic");
    assert.equal(await pic.getAttribute("aria-pressed"), "false");
    assert.equal(await pic.getAttribute("aria-label"), "Show the photos of Bench press");
    await pic.click();
    assert.equal(await bench.locator(".photos img").count(), 2);
    assert.equal(await pic.getAttribute("aria-pressed"), "true");
    assert.equal(await pic.getAttribute("aria-label"), "Hide the photos of Bench press");
    assert.notEqual(await pic.evaluate((node) => getComputedStyle(node).backgroundColor),
                    "rgba(0, 0, 0, 0)");
    await pic.click();
    assert.equal(await bench.locator(".photos").count(), 0);
    assert.equal(await pic.getAttribute("aria-pressed"), "false");

    // A card whose exercise has no photos has no 📷, and the same three columns: 🕘 keeps
    // the third (DESIGN_strength_progress.md §4.2).
    assert.equal(await columns(bench), "36px 36px 36px");
    assert.equal(await lunge.locator(".pic").count(), 0);
    assert.equal(await columns(lunge), "36px 36px 36px");
  });
});

// ---------------------------------------------------------------------------------------
// Logging daily signals from the Calendar Mini App (DESIGN_calendar_signals.md §3, §7).
// ---------------------------------------------------------------------------------------

const SIGNAL_CALENDAR = {
  v: 1,
  at: "2026-12-11T08:00",
  today: "2026-12-11",
  from: "2026-11-13",
  to: "2027-01-22",
  goal: null,
  goals: [],
  meso: [],
  sig: ["alcohol", "disturbed_sleep", "illness", "sauna"],
  fit: ["2026-11-13", "2027-01-22"],
  days: {
    "2026-12-10": {
      x: [],
      u: [],
      c: 0,
      s: ["🍷"],
      sig: [{ m: "alcohol", v: 2, t: "dinner" }],
      sheet: [["Constraints", ["Away"]]],
    },
    "2026-12-08": {
      x: [],
      u: [],
      c: 0,
      s: ["🍷", "😴", "🤒", "📌"],
      sig: [
        { m: "alcohol" },
        { m: "disturbed_sleep" },
        { m: "illness" },
        { m: "sauna" },
      ],
    },
  },
};

test("calendar signal add flow: empty day, decimal comma, multi-day span, and omitted logged",
     async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/calendar.html#c=${await packed(SIGNAL_CALENDAR)}`,
                    { waitUntil: "networkidle" });

    // Empty day (11 Dec) opens inside Telegram with 📌 Add a signal.
    await page.locator(".cell:has(.num:text-is('11'))").click();
    assert.equal(await page.locator("#day-sheet").isVisible(), true);
    assert.equal(await page.locator("#sheet-title").textContent(), "11 Dec");
    await page.getByRole("button", { name: "📌 Add a signal" }).click();
    assert.equal(await page.locator("#sheet-title").textContent(), "Add signal · 11 Dec");
    assert.equal(await page.locator(".sig-submit").isDisabled(), true);

    // Decimal comma parses cleanly and sends exact single-day payload.
    await page.locator(".sig-chip[data-metric='disturbed_sleep']").click();
    assert.equal(await page.locator("#sig-value").getAttribute("placeholder"),
                 "hours slept (e.g. 5.5)");
    await page.locator("#sig-value").fill("5,5");
    await page.locator("#sig-note").fill("woke early");
    assert.equal(await page.locator(".sig-submit").isDisabled(), false);
    assert.equal(await page.locator(".sig-submit").textContent(), "Log signal");
    await page.locator(".sig-submit").click();
    const first = JSON.parse((await page.evaluate(() => window.__sent))[0]);
    assert.deepEqual(first, {
      calendar_signal: {
        op: "add", start: "2026-12-11", metric: "disturbed_sleep",
        value: 5.5, note: "woke early",
      },
    });

    // Multi-day span on 10 Dec omits already-logged `alcohol` from Add mode.
    await page.locator("#sheet-close").click();
    await page.locator(".cell:has(.num:text-is('10'))").click();
    await page.getByRole("button", { name: "📌 Add a signal" }).click();
    assert.equal(await page.locator(".sig-chip[data-metric='alcohol']").count(), 0);
    assert.equal(await page.locator(".sig-chip[data-metric='illness']").count(), 1);
    await page.locator(".sig-chip[data-metric='illness']").click();
    await page.locator("#sig-end").fill("2026-12-12");
    assert.equal(await page.locator(".sig-span").textContent(), "3 days (10 Dec – 12 Dec)");
    assert.equal(await page.locator(".sig-submit").textContent(), "Log signal (3 days)");
    await page.locator(".sig-submit").click();
    const second = JSON.parse((await page.evaluate(() => window.__sent))[1]);
    assert.deepEqual(second, {
      calendar_signal: {
        op: "add", start: "2026-12-10", end: "2026-12-12", metric: "illness",
      },
    });

    // When every known category is already logged (8 Dec), 📌 Add a signal is hidden.
    await page.locator("#sheet-close").click();
    await page.locator(".cell:has(.num:text-is('8'))").click();
    assert.equal(await page.locator(".sig-add-btn").count(), 0);
  });
});

test("calendar signal edit flow: locked category, pre-filled inputs, back, and two-tap remove",
     async (t) => {
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/calendar.html#c=${await packed(SIGNAL_CALENDAR)}`,
                    { waitUntil: "networkidle" });
    await page.locator(".cell:has(.num:text-is('10'))").click();

    // Signals appear before Constraints, rendered as tappable rows with ›.
    const headings = await page.locator("#sheet-body .part").allTextContents();
    assert.deepEqual(headings, ["Signals", "Constraints"]);
    const sigRow = page.locator(".sig-row").first();
    assert.equal(await sigRow.locator(".sig-row-text").textContent(), "🍷 alcohol: 2 — dinner");
    await sigRow.click();

    // Edit mode locks category (no chip grid), pre-fills value and note, shows Update signal.
    assert.equal(await page.locator("#sheet-title").textContent(), "🍷 Alcohol · 10 Dec");
    assert.equal(await page.locator(".sig-chip").count(), 0);
    assert.equal(await page.locator("#sig-value").inputValue(), "2");
    assert.equal(await page.locator("#sig-note").inputValue(), "dinner");
    assert.equal(await page.locator(".sig-submit").textContent(), "Update signal");

    // Back button returns to the day sheet.
    await page.locator("#sheet-back").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "10 Dec");
    assert.equal(await page.locator("#sheet-back").isVisible(), false);

    // Re-open edit mode and test local two-tap Remove signal guard.
    await page.locator(".sig-row").first().click();
    const rm = page.locator(".sig-remove");
    assert.equal(await rm.textContent(), "Remove signal");
    await rm.click();
    assert.equal(await rm.textContent(), "Tap again to remove");
    assert.equal((await page.evaluate(() => window.__sent)).length, 0);
    await rm.click();
    const sent = JSON.parse((await page.evaluate(() => window.__sent))[0]);
    assert.deepEqual(sent, {
      calendar_signal: { op: "rm", date: "2026-12-10", metric: "alcohol" },
    });
  });
});

// ---------------------------------------------------------------------------------------
// Exporting a scheduled gym session for LLM brainstorming (DESIGN_gym_llm_export.md §7).
// ---------------------------------------------------------------------------------------

async function sealFile(pageKey, content) {
  // Inverse of `storage.unseal` (`DESIGN_miniapp_storage.md §5`): zlib compress + AES-GCM.
  const enc = new TextEncoder();
  const base = await crypto.subtle.importKey("raw", pageKey, "HKDF", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits(
    { name: "HKDF", hash: "SHA-256", salt: new Uint8Array(), info: enc.encode("file-key") },
    base, 32 * 8,
  );
  const key = await crypto.subtle.importKey("raw", new Uint8Array(bits), "AES-GCM", false,
                                            ["encrypt"]);
  const raw = enc.encode(JSON.stringify(content));
  const compressed = new Uint8Array(
    await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream("deflate")))
      .arrayBuffer(),
  );
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const cipher = new Uint8Array(
    await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, compressed),
  );
  const out = new Uint8Array(12 + cipher.length);
  out.set(iv, 0);
  out.set(cipher, 12);
  return Buffer.from(out);
}

const LLM_PROMPT_TEXT = [
  "I am in a new gym and some equipment for this scheduled strength session may not be available.",
  "",
  "## Session",
  "2026-09-24 (Thu) — Gym: lower body strength (60 min)",
  "",
  "### Exercises",
  "- Squat: belt squat — 1×5 @ 120 kg (warm-up), 3×4–6 @ 140 kg",
].join("\n");

test("gym logger Export for LLM: hidden without match, opens sheet with Copy all on match",
     async (t) => {
  await onPhone(t, async (page, site) => {
    // Stub clipboard so Copy all is observable in headless Chromium.
    await page.addInitScript(() => {
      window.__copied = [];
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: {
          writeText: async (text) => { window.__copied.push(text); },
        },
      });
    });

    // 1. Bare demo URL has no bucket params: #export-llm stays hidden.
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#export-llm").isVisible(), false);

    // 2. Mismatched revision `r` in the encrypted month file keeps #export-llm hidden.
    const keyParam = "IiDj40QCoCdJWU3MtQSdXiIUxAfdHa2tsSjfchSeSAg";
    const files = storage.storageFromHash(`#k=${keyParam}&b=test-b&f=123`);
    const monthName = await storage.fileName(files.key, "calendar/2026-09");
    const monthUrl = storage.fileUrl(files, monthName);
    const session = { ...logic.demoSession(), r: 727 };
    const sessionHash = `#z=${await packed(session)}&k=${keyParam}&b=test-b&f=123`;

    let monthBody = await sealFile(files.key, {
      v: 1,
      days: { "2026-09-24": { llm: { r: 999, text: LLM_PROMPT_TEXT } } },
    });
    await page.route("https://storage.googleapis.com/**", (route) => {
      if (route.request().url() === monthUrl) {
        route.fulfill({ status: 200, body: monthBody });
        return;
      }
      route.fulfill({ status: 404 });
    });

    await page.goto(`${site}/index.html${sessionHash}`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#export-llm").isVisible(), false);

    // 3. Matching revision `r: 727` reveals #export-llm; tapping opens prose sheet with Copy all.
    monthBody = await sealFile(files.key, {
      v: 1,
      days: { "2026-09-24": { llm: { r: 727, text: LLM_PROMPT_TEXT } } },
    });
    await page.goto(`${site}/index.html${sessionHash}`, { waitUntil: "networkidle" });
    await page.waitForSelector("#export-llm:not([hidden])");

    // Tick a set first: Export for LLM still exports the scheduled prompt.
    await page.locator(".card").first().locator(".set").first().locator(".tick").click();
    await page.locator("#export-llm").click();
    assert.equal(await page.locator("#output-sheet").isVisible(), true);
    assert.equal(await page.evaluate(() => window.__mainButton), false);
    assert.equal(await page.locator("#output-title").textContent(), "Export for LLM");
    assert.equal(await page.locator("#output-text").getAttribute("readonly"), "");
    const hasProse = () => page.locator("#output-text")
      .evaluate((el) => el.classList.contains("prose"));
    assert.equal(await hasProse(), true);
    assert.equal(await page.locator("#output-text").inputValue(), LLM_PROMPT_TEXT);
    assert.equal(await page.locator("#output-copy").textContent(), "Copy all");

    await page.locator("#output-copy").click();
    assert.equal(await page.locator("#output-copy").textContent(), "Copied ✓");
    assert.deepEqual(await page.evaluate(() => window.__copied), [LLM_PROMPT_TEXT]);

    // Closing restores MainButton; triggering Your log restores monospace and Copy.
    await page.locator("#output-close").click();
    assert.equal(await page.evaluate(() => window.__mainButton), true);
    await page.evaluate(() => window.__finish());
    await page.waitForSelector("#output-sheet:not([hidden])", { timeout: 4000 });
    assert.equal(await page.locator("#output-title").textContent(), "Your log");
    assert.equal(await hasProse(), false);
    assert.equal(await page.locator("#output-copy").textContent(), "Copy");

    // 4. Past log opened from the calendar keeps #export-llm hidden both locked and unlocked.
    const log = {
      v: 2, r: 727, d: "2026-09-24", st: "18:00", en: "19:00",
      x: [{ n: "SQUAT/BELT_SQUAT", p: 2, sets: [[6, 140, 60]], w: [] }],
    };
    const pastUrl = `${site}/index.html#s=${logic.encodeSession(session)}`
      + `&l=${logic.encodeSession(log)}&k=${keyParam}&b=test-b&f=123`;
    await page.goto(pastUrl, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#export-llm").isVisible(), false);
    await page.locator("#edit").click();
    assert.equal(await page.locator("#export-llm").isVisible(), false);
  });
});

test("calendar day sheet Export gym for LLM: in-place text box, Copy all, Back, omitted on past",
     async (t) => {
  await onPhone(t, async (page, site) => {
    await page.addInitScript(() => {
      window.__copied = [];
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: {
          writeText: async (text) => { window.__copied.push(text); },
        },
      });
    });

    const cal = {
      v: 1,
      at: "2026-12-11T08:00",
      today: "2026-12-11",
      from: "2026-11-13",
      to: "2027-01-22",
      goal: null,
      goals: [],
      meso: [],
      sig: ["alcohol"],
      fit: ["2026-11-13", "2027-01-22"],
      days: {
        "2026-12-10": {
          x: [{ i: "🏋️", g: "ok" }], u: [], c: 0,
          sheet: [["Planned", ["🏋️ Past gym"]]],
        },
        "2026-12-12": {
          x: [{ i: "🏋️" }], u: [], c: 0,
          sheet: [["Planned", ["🏋️ Scheduled gym"]]],
          llm: { r: 727, text: LLM_PROMPT_TEXT },
        },
      },
    };
    await page.goto(`${site}/calendar.html#c=${await packed(cal)}`,
                    { waitUntil: "networkidle" });

    // Past day has no export button.
    await page.locator(".cell:has(.num:text-is('10'))").click();
    assert.equal(await page.getByRole("button", { name: "📋 Export gym for LLM" }).count(), 0);
    await page.locator("#sheet-close").click();

    // Upcoming gym day opens Export for LLM in place with textarea, Copy all, and Back.
    await page.locator(".cell:has(.num:text-is('12'))").click();
    await page.getByRole("button", { name: "📋 Export gym for LLM" }).click();
    assert.equal(await page.locator("#sheet-title").textContent(), "Export for LLM · 12 Dec");
    assert.equal(await page.locator("#sheet-back").isVisible(), true);
    const box = page.locator(".export-text");
    assert.equal(await box.getAttribute("readonly"), "");
    assert.equal(await box.inputValue(), LLM_PROMPT_TEXT);

    const copyBtn = page.getByRole("button", { name: "Copy all" });
    await copyBtn.click();
    assert.equal(await page.getByRole("button", { name: "Copied ✓" }).count(), 1);
    assert.deepEqual(await page.evaluate(() => window.__copied), [LLM_PROMPT_TEXT]);

    // Back returns to the day sheet.
    await page.locator("#sheet-back").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "12 Dec");
    assert.equal(await page.locator("#sheet-back").isVisible(), false);
  });
});

test("calendar day sheet arrows step day by day, respect bounds, and hide in sub-views",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const cal = {
      v: 1,
      at: "2026-12-11T08:00",
      today: "2026-12-11",
      from: "2026-12-01",
      to: "2026-12-31",
      goal: null,
      goals: [],
      meso: [],
      sig: ["alcohol"],
      fit: ["2026-12-01", "2026-12-31"],
      days: {
        "2026-12-10": {
          x: [{ i: "🏃", g: "ok" }], u: [], c: 0,
          sheet: [["Planned", ["🏃 Easy run — 40 min"]]],
        },
        "2026-12-12": {
          x: [{ i: "🏋️" }], u: [], c: 0,
          sheet: [["Planned", ["🏋️ Scheduled gym"]]],
          llm: { r: 727, text: LLM_PROMPT_TEXT },
        },
      },
    };
    await page.goto(`${site}/calendar.html#c=${await packed(cal)}`,
                    { waitUntil: "networkidle" });

    // Open 10 Dec and step forward through 11 Dec (empty) to 12 Dec.
    await page.locator(".cell:has(.num:text-is('10'))").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "10 Dec");
    assert.equal(await page.locator("#day-prev").isVisible(), true);
    assert.equal(await page.locator("#day-next").isVisible(), true);
    assert.equal(await page.locator("#day-prev").isDisabled(), false);
    assert.equal(await page.locator("#day-next").isDisabled(), false);
    assert.match(await page.locator("#sheet-body").textContent(), /Easy run/);

    await page.locator("#day-next").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "11 Dec");
    assert.equal(await page.getByRole("button", { name: "📌 Add a signal" }).count(), 1);

    await page.locator("#day-next").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "12 Dec");
    assert.match(await page.locator("#sheet-body").textContent(), /Scheduled gym/);

    // Sub-views hide day arrows and Back restores them.
    await page.getByRole("button", { name: "📋 Export gym for LLM" }).click();
    assert.equal(await page.locator("#day-prev").isVisible(), false);
    assert.equal(await page.locator("#day-next").isVisible(), false);
    await page.locator("#sheet-back").click();
    assert.equal(await page.locator("#day-prev").isVisible(), true);
    assert.equal(await page.locator("#day-next").isVisible(), true);

    await page.getByRole("button", { name: "📌 Add a signal" }).click();
    assert.equal(await page.locator("#day-prev").isVisible(), false);
    assert.equal(await page.locator("#day-next").isVisible(), false);
    await page.locator("#sheet-back").click();
    assert.equal(await page.locator("#day-prev").isVisible(), true);
    assert.equal(await page.locator("#day-next").isVisible(), true);

    // Step backward to 11 Dec, then check first and last reachable day bounds.
    await page.locator("#day-prev").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "11 Dec");
    await page.locator("#sheet-close").click();

    await page.locator(".cell:has(.num:text-is('1'))").click();
    assert.equal(await page.locator("#day-prev").isDisabled(), true);
    assert.equal(await page.locator("#day-next").isDisabled(), false);
    await page.locator("#sheet-close").click();

    await page.locator(".cell:has(.num:text-is('31'))").click();
    assert.equal(await page.locator("#day-prev").isDisabled(), false);
    assert.equal(await page.locator("#day-next").isDisabled(), true);
  });
});

test("calendar day arrows cross months with bucket loading and return to week sheet",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const keyParam = "IiDj40QCoCdJWU3MtQSdXiIUxAfdHa2tsSjfchSeSAg";
    const files = storage.storageFromHash(`#k=${keyParam}&b=test-b&f=123`);
    const indexUrl = storage.fileUrl(files, await storage.fileName(files.key, storage.INDEX));
    const novUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2026-11"));
    const decUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2026-12"));

    const indexBody = await sealFile(files.key, {
      v: 1, at: "2026-12-11T09:00", today: "2026-12-11",
      from: "2026-12-01", to: "2026-12-31", first: "2026-11", last: "2026-12",
      goal: null, goals: [], meso: [], sig: ["alcohol"],
    });
    const novBody = await sealFile(files.key, {
      v: 1,
      days: {
        "2026-11-30": {
          x: [{ i: "🚴", g: "ok" }], u: [], c: 0,
          sheet: [["Planned", ["🚴 November endurance ride — 60 min"]]],
        },
      },
    });
    const decBody = await sealFile(files.key, {
      v: 1,
      days: {
        "2026-12-01": {
          x: [{ i: "🏃", g: "ok" }], u: [], c: 0,
          sheet: [["Planned", ["🏃 December tempo run — 45 min"]]],
        },
      },
      sheets: {
        "2026-11-30": {
          grade: [],
          days: [
            ["2026-11-30", [{ i: "🚴", t: "Endurance ride", w: "As asked", g: "ok" }]],
            ["2026-12-01", [{ i: "🏃", t: "Tempo run", w: "As asked", g: "ok" }]],
          ],
        },
      },
    });

    let releaseIndex;
    const holdIndex = new Promise((resolve) => { releaseIndex = resolve; });
    let releaseNov;
    const holdNov = new Promise((resolve) => { releaseNov = resolve; });

    await page.route("https://storage.googleapis.com/**", async (route) => {
      const url = route.request().url();
      if (url === indexUrl) {
        await holdIndex;
        await route.fulfill({ status: 200, body: indexBody });
        return;
      }
      if (url === novUrl) {
        await holdNov;
        await route.fulfill({ status: 200, body: novBody });
        return;
      }
      if (url === decUrl) {
        await route.fulfill({ status: 200, body: decBody });
        return;
      }
      await route.fulfill({ status: 404 });
    });

    const cal = {
      v: 1, at: "2026-12-11T08:00", today: "2026-12-11",
      from: "2026-12-01", to: "2026-12-31", goal: null, goals: [], meso: [],
      sig: ["alcohol"], fit: ["2026-12-01", "2026-12-31"], days: {},
    };
    const hash = `#c=${await packed(cal)}&k=${keyParam}&b=test-b&f=123`;
    await page.goto(`${site}/calendar.html${hash}`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".cell:has(.num:text-is('1'))");

    // Before calendar/index arrives, 1 Dec is at the left edge so #day-prev is disabled.
    await page.locator(".cell:has(.num:text-is('1'))").click();
    assert.equal(await page.locator("#day-prev").isDisabled(), true);

    // Once calendar/index widens reachable months back to November, #day-prev enables.
    releaseIndex();
    await page.waitForFunction(() => !document.getElementById("day-prev").disabled);

    // Stepping left crosses into November, turns the grid, shows Loading…, then fills in.
    await page.locator("#day-prev").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "30 Nov");
    assert.equal(await page.locator("#title").textContent(), "November 2026");
    assert.match(await page.locator("#sheet-body .sheet-note").textContent(), /Loading/);

    releaseNov();
    await page.waitForFunction(
      () => document.getElementById("sheet-body").textContent.includes("November endurance ride"),
    );
    assert.equal(await page.locator("#sheet-body .sheet-note").count(), 0);

    // Closing lands on November; switch back to December and test week-sheet navigation.
    await page.locator("#sheet-close").click();
    assert.equal(await page.locator("#title").textContent(), "November 2026");
    await page.locator("#next").click();
    assert.equal(await page.locator("#title").textContent(), "December 2026");

    await page.locator("button.week-cell").first().click();
    assert.equal(await page.locator("#sheet-title").textContent(), "Week of 30 Nov");
    assert.equal(await page.locator("#day-prev").isVisible(), false);
    assert.equal(await page.locator("#day-next").isVisible(), false);

    // Open 1 Dec from the week sheet, step to 30 Nov (December grid stays put), ✕ returns to week.
    await page.locator(".day-card").nth(1).click();
    assert.equal(await page.locator("#sheet-title").textContent(), "1 Dec");
    assert.equal(await page.locator("#day-prev").isVisible(), true);
    await page.locator("#day-prev").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "30 Nov");
    assert.equal(await page.locator("#title").textContent(), "December 2026");

    await page.locator("#sheet-close").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "Week of 30 Nov");
    assert.equal(await page.locator("#day-prev").isVisible(), false);
  });
});

test("calendar day arrows step across empty days outside Telegram without closing", async (t) => {
  const engine = await browser();
  if (!engine) {
    t.skip("playwright or chromium is missing");
    return;
  }
  const port = await freePort();
  const server = await servePage(port);
  try {
    const page = await (await engine.newContext({ viewport: { width: 390, height: 844 } }))
      .newPage();
    await page.route("**/telegram-web-app.js", (route) => route.abort());
    const cal = {
      v: 1, at: "2026-12-11T08:00", today: "2026-12-11",
      from: "2026-12-01", to: "2026-12-31", goal: null, goals: [], meso: [],
      fit: ["2026-12-01", "2026-12-31"],
      days: {
        "2026-12-10": { x: [{ i: "🏃", g: "ok" }], sheet: [["Planned", ["🏃 Run"]]] },
        "2026-12-12": { x: [{ i: "🚴" }], sheet: [["Planned", ["🚴 Ride"]]] },
      },
    };
    await page.goto(`http://127.0.0.1:${port}/calendar.html#c=${await packed(cal)}`,
                    { waitUntil: "networkidle" });

    // Tapping an empty cell in a plain browser still does not open the sheet.
    await page.locator(".cell:has(.num:text-is('11'))").click();
    assert.equal(await page.locator("#day-sheet").isVisible(), false);

    // Stepping from 10 Dec through empty 11 Dec reaches 12 Dec cleanly.
    await page.locator(".cell:has(.num:text-is('10'))").click();
    assert.equal(await page.locator("#day-sheet").isVisible(), true);
    await page.locator("#day-next").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "11 Dec");
    assert.equal(await page.locator("#sheet-body .sheet-note").textContent(),
                 "Nothing on this day.");
    await page.locator("#day-next").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "12 Dec");
    assert.match(await page.locator("#sheet-body").textContent(), /Ride/);
  } finally {
    await engine.close();
    server.kill();
  }
});

// ---------------------------------------------------------------------------------------
// Importing a gym workout from text in the Gym Logger (DESIGN_gym_import.md §3, §6).
// ---------------------------------------------------------------------------------------

test("gym logger Import from text: visibility in Telegram, plain browser, and past log",
     async (t) => {
  // 1. Inside Telegram on a live session without bucket files: visible immediately.
  //    On a past log opened from the calendar: hidden both locked and unlocked.
  await onPhone(t, async (page, site) => {
    const session = { ...logic.demoSession(), r: 727, d: "2026-12-12" };
    await page.goto(`${site}/index.html#z=${await packed(session)}`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#import-text").isVisible(), true);

    const log = {
      v: 2, r: 727, d: "2026-12-12", st: "18:00", en: "19:00",
      x: [{ n: "SQUAT/BELT_SQUAT", p: 2, sets: [[6, 140, 60]], w: [] }],
    };
    const pastUrl = `${site}/index.html#s=${logic.encodeSession(session)}`
      + `&l=${logic.encodeSession(log)}`;
    await page.goto(pastUrl, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#import-text").isVisible(), false);
    await page.locator("#edit").click();
    assert.equal(await page.locator("#import-text").isVisible(), false);
  });

  // 2. Plain browser (`platform: "unknown"`, `!inTelegram`): stays hidden.
  const plainBrowser = () => {
    window.Telegram = { WebApp: { platform: "unknown", ready: () => {}, expand: () => {} } };
  };
  await onPhone(t, async (page, site) => {
    await page.goto(`${site}/`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#import-text").isVisible(), false);
  }, { initScript: plainBrowser });
});

test("gym logger Import from text sheet: validation, sendData payload, and MainButton",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const session = { ...logic.demoSession(), r: 42, d: "2026-12-15" };
    await page.goto(`${site}/index.html#z=${await packed(session)}`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    assert.equal(await page.evaluate(() => window.__mainButton), true);

    // Opening the sheet hides MainButton, shows the day's note, and keeps Import disabled.
    await page.locator("#import-text").click();
    assert.equal(await page.locator("#import-sheet").isVisible(), true);
    assert.equal(await page.evaluate(() => window.__mainButton), false);
    assert.equal(
      await page.locator("#import-note").textContent(),
      "Paste the whole session for Tue Dec 15 (kept exercises included). Include sets and reps; "
      + "kg, cues, and notes are optional. Stamind asks in chat before replacing.",
    );
    assert.match(await page.locator("#import-input").getAttribute("placeholder"), /Goblet squat/);
    assert.equal(await page.locator("#import-send").isDisabled(), true);
    assert.equal(await page.locator("#import-error").isVisible(), false);

    // Whitespace-only input keeps Import disabled with no error.
    await page.locator("#import-input").fill("   \n  ");
    assert.equal(await page.locator("#import-send").isDisabled(), true);
    assert.equal(await page.locator("#import-error").isVisible(), false);

    // Oversized paste shows the byte-cap error and keeps Import disabled.
    await page.locator("#import-input").fill("a".repeat(4200));
    assert.equal(await page.locator("#import-send").isDisabled(), true);
    assert.equal(await page.locator("#import-error").isVisible(), true);
    assert.match(
      await page.locator("#import-error").textContent(),
      new RegExp(
        "^Too long for Telegram \\(4,\\d{3} of 4,096 bytes\\)\\. "
        + "Trim extra notes, or paste it straight in chat\\.$",
      ),
    );

    // Valid text clears the error, enables Import, and sends the trimmed gym_import payload.
    await page.locator("#import-input").fill("  Goblet squat 3x10 @ 24 kg\nRow 3x10 @ 40 kg  ");
    assert.equal(await page.locator("#import-error").isVisible(), false);
    assert.equal(await page.locator("#import-send").isDisabled(), false);
    await page.locator("#import-send").click();
    const sent = await page.evaluate(() => window.__sent);
    assert.equal(sent.length, 1);
    assert.deepEqual(JSON.parse(sent[0]), {
      gym_import: {
        d: "2026-12-15",
        text: "Goblet squat 3x10 @ 24 kg\nRow 3x10 @ 40 kg",
      },
    });

    // Closing the sheet restores Telegram's MainButton.
    await page.locator("#import-close").click();
    assert.equal(await page.locator("#import-sheet").isVisible(), false);
    assert.equal(await page.evaluate(() => window.__mainButton), true);
  });
});

test("changed session notice shows on a newer revision, hides on Start over, returns on Undo",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const rev1 = {
      v: 2, r: 10, d: "2026-12-15", t: "Gym: lower", notes: "",
      x: [{ n: "SQUAT/BELT_SQUAT", s: 3, lo: 5, hi: 5, kg: 140 }],
    };
    const rev2 = {
      v: 2, r: 11, d: "2026-12-15", t: "Gym: lower", notes: "",
      x: [{ n: "SQUAT/GOBLET_SQUAT", s: 3, lo: 10, hi: 10, kg: 24 }],
    };

    // Start logging rev 1 and tick one set.
    await page.goto(`${site}/index.html#z=${await packed(rev1)}`, { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    await page.locator(".card").first().locator(".set").first().locator(".tick").click();
    assert.equal(await page.locator("#tally").textContent(), "· 1 set done");
    assert.equal(await page.locator("#changed-note").isVisible(), false);

    // Reopening on the same revision keeps the ticked set and shows no notice.
    await page.reload();
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#tally").textContent(), "· 1 set done");
    assert.equal(await page.locator("#changed-note").isVisible(), false);

    // Reopening on rev 2 keeps the ticked set and shows the changed-session line.
    await page.goto(`${site}/index.html#z=${await packed(rev2)}`);
    await page.reload();
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#tally").textContent(), "· 1 set done");
    assert.deepEqual(await page.locator(".card .chip").allTextContents(), ["🦵 [Squat] Belt squat"]);
    assert.equal(await page.locator("#changed-note").isVisible(), true);
    assert.equal(
      await page.locator("#changed-note").textContent(),
      "Your session changed since you started. Start over loads the new one; Undo brings these "
      + "cards back.",
    );

    // Start over loads rev 2 with zero sets ticked and hides the notice.
    page.once("dialog", (dialog) => dialog.accept());
    await tapHeader(page, "#reset");
    assert.equal(await page.locator("#tally").textContent(), "· 0 sets done");
    assert.deepEqual(await page.locator(".card .chip").allTextContents(),
                     ["🦵 [Squat] Goblet squat"]);
    assert.equal(await page.locator("#changed-note").isVisible(), false);

    // Undo brings back the ticked set on rev 1 and the notice with it.
    await page.locator("#undo").click();
    assert.equal(await page.locator("#tally").textContent(), "· 1 set done");
    assert.deepEqual(await page.locator(".card .chip").allTextContents(), ["🦵 [Squat] Belt squat"]);
    assert.equal(await page.locator("#changed-note").isVisible(), true);

    // Finishing hides the notice (finished cards are a changing-room edit, not a stale draft).
    await page.evaluate(() => window.__finish());
    assert.equal(await page.locator("#changed-note").isVisible(), false);
  });
});

// ---------------------------------------------------------------------------------------
// RHR and HRV on Calendar Mini App grid cells, day sheet and week sheet.
// ---------------------------------------------------------------------------------------

test("calendar shows RHR and HRV on grid cells, day sheet and week sheet at 390px", async (t) => {
  await onPhone(t, async (page, site) => {
    const snap = {
      v: 1, at: "2026-12-12T07:15", today: "2026-12-12",
      from: "2026-11-14", to: "2027-01-23", goal: null, goals: [], meso: [],
      fit: ["2026-11-14", "2027-01-23"],
      sheets: {
        "2026-12-07": {
          now: 1,
          days: [
            ["2026-12-09", [{ i: "🏋️", t: "Strength", w: "As asked", g: "ok" }]],
            ["2026-12-10", [{ i: "🏃", t: "Easy run", w: "Shorter", g: "less",
                              b: [28, 45], n: "28 of 45 min" }]],
          ],
          metrics: {
            "2026-12-09": { r: [45, "ok", 46.2], h: [104, "ok", 98.0] },
            "2026-12-10": { r: [52, "bad", 46.2], h: [41, "bad", 58.0] },
          },
        },
      },
      days: {
        "2026-12-08": { x: [], u: [], c: 0, m: { r: [48] } },
        "2026-12-09": { x: [{ i: "🏋️", l: "Upper", g: "ok" }], u: [], c: 0,
                        m: { r: [45, "ok", 46.2], h: [104, "ok", 98.0] } },
        "2026-12-10": {
          x: [{ i: "🏃", l: "Easy", g: "less", r: 0.62 }], u: [], c: 1,
          s: ["🤒"], sig: [{ m: "illness", t: "sore throat" }],
          m: { r: [52, "bad", 46.2], h: [41, "bad", 58.0] },
          sheet: [["Planned", ["🏃 Easy run — 45 min"]], ["Constraints", ["Rest only"]]],
        },
        "2026-12-12": {
          x: [{ i: "🏃", l: "Easy", g: "ahead" }], u: [], c: 0,
          m: { r: [52, "bad", 46.2], h: [101, "bad", 115.0] },
        },
      },
    };
    await page.goto(`${site}/calendar.html#c=${await packed(snap)}`,
                    { waitUntil: "networkidle" });

    // 3-digit HRV with both arrows on .today (2px border) fits at 390px without overflow.
    const cell12 = page.locator(".cell:has(.num:text-is('12'))");
    assert.deepEqual(await cell12.locator(".cell-metrics span").allTextContents(),
                     ["52↑", "101↓"]);
    const overflow12 = await cell12.locator(".cell-metrics")
      .evaluate((el) => el.scrollWidth > el.clientWidth + 1);
    assert.equal(overflow12, false);

    // 3-digit HRV on 9 Dec fits cleanly inside the 390px phone cell without overflow.
    const cell9 = page.locator(".cell:has(.num:text-is('9'))");
    assert.deepEqual(await cell9.locator(".cell-metrics span").allTextContents(), ["45", "104"]);
    assert.equal(await cell9.locator(".cell-metrics .m-ok").count(), 2);
    const overflow = await cell9.locator(".cell-metrics")
      .evaluate((el) => el.scrollWidth > el.clientWidth + 1);
    assert.equal(overflow, false);

    // Single-metric day (8 Dec) shows neutral RHR and "—" for HRV.
    const cell8 = page.locator(".cell:has(.num:text-is('8'))");
    assert.deepEqual(await cell8.locator(".cell-metrics span").allTextContents(), ["48", "—"]);
    assert.equal(await cell8.locator(".cell-metrics .m-unk").count(), 2);

    // Unusual day (10 Dec) shows red arrows on grid and Recovery at the top of the day sheet.
    const cell10 = page.locator(".cell:has(.num:text-is('10'))");
    assert.deepEqual(await cell10.locator(".cell-metrics span").allTextContents(),
                     ["52↑", "41↓"]);
    assert.equal(await cell10.locator(".cell-metrics .m-bad").count(), 2);
    await cell10.click();
    assert.deepEqual(await page.locator("#sheet-body .part").allTextContents(),
                     ["Recovery", "Planned", "Signals", "Constraints"]);
    assert.deepEqual(await page.locator("#sheet-body .rec-line").allTextContents(), [
      "RHR: 52 bpm ↑ elevatedbase 46.2",
      "HRV: 41 ms ↓ suppressedbase 58.0",
    ]);
    assert.equal(await page.locator("#sheet-body .rec-line .m-bad").count(), 2);
    await page.locator("#sheet-close").click();

    // Week sheet shows compact coloured RHR and HRV beside each day name.
    await page.locator("button.week-cell", { hasText: "so far" }).click();
    assert.deepEqual(await page.locator("#sheet-body .day-head-metrics").allTextContents(), [
      "RHR 45 · HRV 104",
      "RHR 52↑ · HRV 41↓",
    ]);
    assert.equal(await page.locator("#sheet-body .day-head-metrics .m-ok").count(), 2);
    assert.equal(await page.locator("#sheet-body .day-head-metrics .m-bad").count(), 2);
  });
});

test("calendar grid applies .icons.tight for 3+ icons without horizontal clipping at 390px",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const snap = {
      v: 1, at: "2026-12-13T16:10", today: "2026-12-13",
      from: "2026-11-15", to: "2027-01-24", goal: null, goals: [], meso: [],
      fit: ["2026-11-15", "2027-01-24"],
      days: {
        "2026-12-11": { x: [{ i: "🚴", l: "Easy", g: "ok" }], u: ["🏊"], c: 0 },
        "2026-12-12": { x: [{ i: "🏋️", g: "ok" }, { i: "🏃", g: "ok" }], u: ["🚴", "🥾"], c: 0 },
        "2026-12-13": { x: [{ i: "🥾", l: "Walk", g: "ahead" }], u: ["🚴", "🏃"], c: 0 },
      },
    };
    await page.goto(`${site}/calendar.html#c=${await packed(snap)}`,
                    { waitUntil: "networkidle" });

    const cell11 = page.locator(".cell:has(.num:text-is('11')) .icons");
    assert.equal(await cell11.evaluate((el) => el.classList.contains("tight")), false);

    for (const [day, count] of [["12", 4], ["13", 3]]) {
      const icons = page.locator(`.cell:has(.num:text-is('${day}')) .icons`);
      assert.equal(await icons.evaluate((el) => el.classList.contains("tight")), true);
      assert.equal(await icons.locator("span").count(), count);
      const clipped = await icons.evaluate((el) => el.scrollWidth > el.clientWidth + 1);
      assert.equal(clipped, false);
    }
  });
});

// ---------------------------------------------------------------------------------------
// Calendar List tab: [ Grid | List ] and [ Done | Planned ] (DESIGN_calendar_list_view.md).
// ---------------------------------------------------------------------------------------

test("calendar List tab: no-files fallback, Done/Planned cards, chips, sets, and day sheet",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const base = {
      v: 1, at: "2026-12-15T13:15", today: "2026-12-15",
      from: "2026-11-17", to: "2027-01-26", goal: null, goals: [], meso: [],
      fit: ["2026-11-17", "2027-01-26"], days: {},
    };

    // 1. Without bucket files, Grid opens by default; List shows Grid pointer and disables subs.
    await page.goto(`${site}/calendar.html#c=${await packed(base)}`,
                    { waitUntil: "networkidle" });
    assert.equal(await page.locator("#tab-grid").getAttribute("aria-pressed"), "true");
    assert.equal(await page.locator("#list-subs").isVisible(), false);
    assert.equal(await page.locator("#list-view").isVisible(), false);

    await page.locator("#tab-list").click();
    assert.equal(await page.locator("#list-subs").isVisible(), true);
    assert.equal(await page.locator("#grid-view").isVisible(), false);
    assert.equal(await page.locator("#list-view").isVisible(), true);
    assert.equal(await page.locator("#tab-done").isDisabled(), true);
    assert.equal(await page.locator("#tab-planned").isDisabled(), true);
    assert.equal(await page.locator("#list-view .end-note").textContent(),
                 "Switch to Grid to see the days near today.");

    // 2. With encrypted bucket files, Done and Planned render cards, chips, sets, and compact rest.
    const keyParam = "IiDj40QCoCdJWU3MtQSdXiIUxAfdHa2tsSjfchSeSAg";
    const files = storage.storageFromHash(`#k=${keyParam}&b=test-b&f=123`);
    const indexUrl = storage.fileUrl(files, await storage.fileName(files.key, storage.INDEX));
    const decUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2026-12"));
    const novUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2026-11"));

    const indexBody = await sealFile(files.key, {
      v: 1, at: "2026-12-15T13:15", today: "2026-12-15",
      from: "2026-11-17", to: "2027-01-26", first: "2026-11", last: "2026-12",
      goal: null, goals: [], meso: [], sig: ["illness"],
    });
    const novBody = await sealFile(files.key, {
      v: 1,
      days: {
        "2026-11-30": {
          x: [{ i: "🛌", g: "ok" }], u: [], c: 0,
          sheet: [["Planned", ["Rest day — enjoy it 🎉"]]],
        },
      },
      sheets: {
        "2026-11-30": {
          days: [["2026-11-30", [{ i: "🛌", t: "Rest day", w: "As asked", g: "ok", rest: 1 }]]],
        },
      },
    });
    const decBody = await sealFile(files.key, {
      v: 1,
      days: {
        "2026-12-12": {
          x: [{ i: "🛌", g: "ok" }], u: [], c: 0, s: ["🤒"], sig: [{ m: "illness" }],
          sheet: [["Planned", ["Rest day — enjoy it 🎉"]]],
        },
        "2026-12-13": {
          x: [{ i: "🚴", g: "more" }], u: [], c: 0,
          changes: ["Long ride: cut from 150 to 120 min"],
          sheet: [["Done", ["✅ 🚴 Long ride — 120 min (you did 135 min)"]]],
        },
        "2026-12-14": {
          x: [{ i: "🏋️", g: "ok" }], u: [], c: 0,
          gym: LOGGED_DAY.gym,
          sheet: [["Done", ["✅ 🏋️ Strength — Legs — 50 min"]]],
        },
        "2026-12-15": {
          x: [{ i: "🚴", g: "ahead" }], u: [], c: 0,
          ahead: [{ i: "🚴", t: "Tempo Ride", g: "ahead", n: "75 min",
                    sub: "3 × 12 min at tempo" }],
          sheet: [["Planned", ["🚴 Today: Tempo Ride — 75 min"]]],
        },
        "2026-12-16": {
          x: [], u: [], c: 0,
          ahead: [{ i: "🛌", t: "Rest day", g: "ahead", rest: 1 }],
          sheet: [["Planned", ["Rest day — enjoy it 🎉"]]],
        },
      },
      sheets: {
        "2026-12-07": {
          days: [
            ["2026-12-12", [{ i: "🛌", t: "Rest day", w: "As asked", g: "ok", rest: 1 }]],
            ["2026-12-13", [{
              i: "🚴", t: "Long ride", w: "Longer", g: "more", b: [135, 120],
              n: "135 of 120 min · 58.1 km", m: ["↑ 610 m", "HR 131", "RPE 6", "Load 142"],
            }]],
          ],
        },
        "2026-12-14": {
          now: 1,
          days: [
            ["2026-12-14", [{
              i: "🏋️", t: "Strength — Legs", w: "As asked", g: "ok", b: [15, 15],
              n: "15 of 15 sets · 52 min",
              sets: { h: "15 of 15 planned sets · 6 of 6 exercises",
                      rows: ["✅ Back Squat"] },
            }]],
          ],
        },
      },
    });

    await page.route("https://storage.googleapis.com/**", async (route) => {
      const url = route.request().url();
      if (url === indexUrl) {
        await route.fulfill({ status: 200, body: indexBody });
        return;
      }
      if (url === decUrl) {
        await route.fulfill({ status: 200, body: decBody });
        return;
      }
      if (url === novUrl) {
        await route.fulfill({ status: 200, body: novBody });
        return;
      }
      await route.fulfill({ status: 404 });
    });

    const hash = `#c=${await packed(base)}&k=${keyParam}&b=test-b&f=123`;
    await page.goto(`${site}/calendar.html${hash}`, { waitUntil: "networkidle" });
    // A new hash on the same path keeps the document; Telegram loads it afresh.
    await page.reload({ waitUntil: "networkidle" });
    await page.locator("#tab-list").click();
    await page.waitForSelector("#list-view .list-summary");

    // Done tab: summary bar, AS_ASKED heading, newest-first day labels, chips, sets, compact rest.
    assert.equal(await page.locator("#list-view .list-summary").textContent(), "2/2 done");
    assert.equal(await page.locator("#list-view .list-part").textContent(),
                 "Day by day, against what the coach last requested");
    assert.deepEqual(await page.locator("#list-view .list-day-label").allTextContents(),
                     ["Yesterday · Mon 14 Dec", "Sun 13 Dec", "Sat 12 Dec"]);
    assert.deepEqual(await page.locator("#list-view .list-chip").allTextContents(),
                     ["↑ 610 m", "HR 131", "RPE 6", "Load 142"]);
    assert.equal(await page.locator("#list-view .list-change").textContent(),
                 "Long ride: cut from 150 to 120 min");
    assert.equal(await page.locator("#list-view .list-rest-text").textContent(),
                 "Sat 12 Dec 🤒 · 🛌 Rest day · As asked");

    // Strength sets `<details>` opens comparison rows and gym log button (no literal ▾).
    const summary = page.locator("#list-view .list-sets-summary");
    assert.equal(await summary.textContent(), "15 of 15 planned sets · 6 of 6 exercises");
    await summary.click();
    assert.equal(await page.locator("#list-view .list-sets-row").textContent(), "✅ Back Squat");
    assert.equal(await page.locator("#list-view .list-gym-btn").isVisible(), true);

    // Tapping a session card opens the day sheet, and closing returns to List.
    await page.locator("#list-view .day-card").nth(1).click();
    assert.equal(await page.locator("#sheet-title").textContent(), "13 Dec");
    await page.locator("#sheet-close").click();
    assert.equal(await page.locator("#day-sheet").isVisible(), false);
    assert.equal(await page.locator("#list-view").isVisible(), true);

    // Planned tab: summary bar, chronological order, Still ahead today + sub, compact rest.
    await page.locator("#tab-planned").click();
    assert.equal(await page.locator("#list-view .list-summary").textContent(), "1 session planned");
    assert.deepEqual(await page.locator("#list-view .list-day-label").allTextContents(),
                     ["Today · Tue 15 Dec", "Tomorrow · Wed 16 Dec"]);
    assert.equal(await page.locator("#list-view .day-card-word").first().textContent(),
                 "Still ahead today");
    assert.equal(await page.locator("#list-view .day-card-sub").first().textContent(),
                 "3 × 12 min at tempo");
    assert.equal(await page.locator("#list-view .list-rest-text").textContent(),
                 "Tomorrow · Wed 16 Dec · 🛌 Rest day · Planned");

    // Stepping back to November auto-selects Done and disables Planned; stepping back to
    // December restores Planned (last tapped).
    await page.locator("#prev").click();
    await page.waitForFunction(
      () => document.getElementById("list-view").textContent.includes("Mon 30 Nov"),
    );
    assert.equal(await page.locator("#tab-done").getAttribute("aria-pressed"), "true");
    assert.equal(await page.locator("#tab-planned").isDisabled(), true);

    await page.locator("#next").click();
    assert.equal(await page.locator("#tab-planned").getAttribute("aria-pressed"), "true");
    assert.equal(await page.locator("#tab-done").isDisabled(), false);

    // 3. Unreadable calendar hides both header rows and #list-view.
    await page.goto(`${site}/calendar.html`, { waitUntil: "networkidle" });
    assert.equal(await page.locator("#view-tabs").isVisible(), false);
    assert.equal(await page.locator("#list-subs").isVisible(), false);
    assert.equal(await page.locator("#grid-view").isVisible(), false);
    assert.equal(await page.locator("#list-view").isVisible(), false);
  });
});

// ---------------------------------------------------------------------------------------
// Clickable mesocycle legend on the Calendar (DESIGN_calendar_clickable_meso.md §7).
// ---------------------------------------------------------------------------------------

test("calendar mesocycle legend: unpublished, published Goals & plan sheet, Back, and fetch error",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const meso = {
      n: "Ski Base", s: "2026-12-09", e: "2027-01-03", d: "2026-12-28",
      m: "Build ski-specific aerobic base.",
      f: "Long aerobic volume with strength hold.",
      a: "hold",
    };
    const cal = {
      v: 1, at: "2026-12-12T08:00", today: "2026-12-12",
      from: "2026-12-01", to: "2027-01-10", goal: null, goals: [],
      meso: [{ n: meso.n, s: meso.s, e: meso.e, d: meso.d }],
      fit: ["2026-12-01", "2027-01-10"], days: {},
    };

    // 1. Unpublished Calendar (no storage params): legend rows stay plain non-clickable text.
    const cParam = await packed(cal);
    await page.goto(`${site}/calendar.html#c=${cParam}`, { waitUntil: "networkidle" });
    assert.equal(await page.locator("#legend li").count(), 2);
    assert.equal(await page.locator("#legend button").count(), 0);

    // 2. Published Calendar: mesocycle row is a button with ›; deload row stays plain text.
    const keyParam = "IiDj40QCoCdJWU3MtQSdXiIUxAfdHa2tsSjfchSeSAg";
    const files = storage.storageFromHash(`#k=${keyParam}&b=test-b&f=123`);
    const indexUrl = storage.fileUrl(files, await storage.fileName(files.key, storage.INDEX));
    const decUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2026-12"));
    const planUrl = storage.fileUrl(files, await storage.fileName(files.key, storage.PLAN));

    const indexBody = await sealFile(files.key, {
      v: 1, at: "2026-12-12T08:15", today: "2026-12-12",
      from: "2026-12-01", to: "2027-01-10", first: "2026-12", last: "2027-01",
      goal: null, goals: [], meso: [{ n: meso.n, s: meso.s, e: meso.e, d: meso.d }],
    });
    const decBody = await sealFile(files.key, { v: 1, days: {} });
    const planBody = await sealFile(files.key, {
      v: 1, at: "2026-12-12T08:15", today: "2026-12-12",
      meso: [
        { n: "Peak", s: "2026-11-16", e: "2026-12-08" },
        meso,
      ],
      goals: [{ t: "🎿 Final ski — on Fri Apr 9 (in 17 weeks)", d: "2027-04-09" }],
      docs: [{ name: "guide.md", body: "# Guide\n\nBody." }],
    });

    let planResponse = { status: 200, body: planBody };
    await page.route("https://storage.googleapis.com/**", async (route) => {
      const url = route.request().url();
      if (url === indexUrl) {
        await route.fulfill({ status: 200, body: indexBody });
        return;
      }
      if (url === decUrl) {
        await route.fulfill({ status: 200, body: decBody });
        return;
      }
      if (url === planUrl) {
        await route.fulfill(planResponse);
        return;
      }
      await route.fulfill({ status: 404 });
    });

    await page.goto(`${site}/calendar.html#c=${cParam}&${files.query}`,
                    { waitUntil: "networkidle" });
    await page.reload({ waitUntil: "networkidle" });
    assert.equal(await page.locator("#legend li").count(), 2);
    const mesoBtn = page.locator("#legend button.legend-meso");
    assert.equal(await mesoBtn.count(), 1);
    assert.equal(await mesoBtn.locator(".list-chev").textContent(), "›");
    assert.equal(await page.locator("#legend li").nth(1).locator("button").count(), 0);
    assert.match(await page.locator("#legend li").nth(1).textContent(), /Deload/);

    // Tapping the mesocycle opens plan.html on that mesocycle's sheet with Telegram's ←.
    await mesoBtn.click();
    await page.waitForURL(new RegExp(`plan\\.html#m=${meso.s}&`));
    await page.waitForSelector("#row-sheet:not([hidden])");
    assert.equal(await page.evaluate(() => window.__backButton), true);
    assert.equal(await page.locator("#plan-view").isVisible(), true);
    assert.equal(await page.locator("#problem").isVisible(), false);
    assert.equal(await page.locator("#stamp").textContent(), "as of Sat 08:15");
    assert.equal(await page.locator("#tabs").isVisible(), true);
    assert.equal(await page.locator("#sheet-title").textContent(), "Ski Base");
    assert.deepEqual(await page.locator("#sheet-body .line").allTextContents(), [
      "9 Dec – 3 Jan",
      "Build ski-specific aerobic base.",
      "Long aerobic volume with strength hold.",
    ]);

    // Closing the sheet leaves the full timeline visible; Telegram's ← returns to calendar.html.
    await page.locator("#sheet-close").click();
    assert.equal(await page.locator("#row-sheet").isVisible(), false);
    assert.equal(await page.locator("#plan .plan-row").count(), 3);
    assert.match(await page.locator("#plan").textContent(), /strength holds/);
    await page.evaluate(() => window.__backClick());
    await page.waitForURL(/calendar\.html/);

    // 3. Failed plan fetch shows the load error and keeps Telegram's ← working.
    planResponse = { status: 500 };
    await page.locator("#legend button.legend-meso").click();
    await page.waitForURL(new RegExp(`plan\\.html#m=${meso.s}&`));
    await page.waitForFunction(
      () => document.getElementById("problem").textContent.includes("could not be loaded"),
    );
    assert.equal(await page.locator("#problem").textContent(),
                 "The plan could not be loaded. Try again in a moment.");
    assert.equal(await page.locator("#plan-view").isVisible(), false);
    assert.equal(await page.locator("#row-sheet").isVisible(), false);
    assert.equal(await page.evaluate(() => window.__backButton), true);
    await page.evaluate(() => window.__backClick());
    await page.waitForURL(/calendar\.html/);
  });
});

test("calendar List tab shows mesocycle banners, deload, RHR/HRV, end note, and links to plan",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const baseMeso = {
      n: "Base 1", s: "2026-11-16", e: "2026-12-13", d: "2026-12-07",
      m: "Aerobic base.", f: "Steady volume.", a: "build",
    };
    const buildMeso = {
      n: "Build 1", s: "2026-12-14", e: "2027-01-10",
      m: "Threshold build.", f: "Two quality days per week.", a: "hold",
    };
    const keyParam = "IiDj40QCoCdJWU3MtQSdXiIUxAfdHa2tsSjfchSeSAg";
    const files = storage.storageFromHash(`#k=${keyParam}&b=test-b&f=123`);
    const indexUrl = storage.fileUrl(files, await storage.fileName(files.key, storage.INDEX));
    const decUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2026-12"));
    const planUrl = storage.fileUrl(files, await storage.fileName(files.key, storage.PLAN));

    const cal = {
      v: 1, at: "2026-12-15T08:00", today: "2026-12-15",
      from: "2026-12-01", to: "2026-12-31", end: "2026-12-20",
      goal: null, goals: [],
      meso: [
        { n: baseMeso.n, s: baseMeso.s, e: baseMeso.e, d: baseMeso.d },
        { n: buildMeso.n, s: buildMeso.s, e: buildMeso.e },
      ],
      fit: ["2026-12-01", "2026-12-31"], days: {},
    };
    const indexBody = await sealFile(files.key, {
      v: 1, at: "2026-12-15T08:15", today: "2026-12-15",
      from: "2026-12-01", to: "2026-12-31", first: "2026-12", last: "2026-12",
      end: "2026-12-20", goal: null, goals: [], meso: cal.meso,
    });
    const decBody = await sealFile(files.key, {
      v: 1,
      weeks: {},
      sheets: {
        "2026-12-07": {
          days: [
            ["2026-12-12", [{ i: "🛌", t: "Rest day", w: "As asked", g: "ok", rest: 1 }]],
            ["2026-12-13", [{ i: "🚴", t: "Long ride", w: "As asked", g: "ok" }]],
          ],
        },
        "2026-12-14": {
          now: 1,
          days: [["2026-12-14", [{ i: "🏋️", t: "Legs", w: "As asked", g: "ok" }]]],
        },
      },
      days: {
        "2026-12-12": { x: [], s: ["🤒"], m: { r: [54, "bad", 46], h: [34, "bad", 58] } },
        "2026-12-13": { x: [{ i: "🚴", g: "ok" }], m: { r: [48, "ok", 46] } },
        "2026-12-14": { x: [{ i: "🏋️", g: "ok" }], m: { r: [46, "ok", 46], h: [63, "ok", 58] } },
        "2026-12-15": {
          x: [{ i: "🚴", g: "ahead" }],
          m: { r: [52, "bad", 46], h: [41, "bad", 58] },
          ahead: [{ i: "🚴", t: "Tempo Ride", g: "ahead", n: "75 min" }],
        },
        "2026-12-16": {
          x: [],
          ahead: [{ i: "🛌", t: "Rest day", g: "ahead", rest: 1 }],
        },
      },
    });
    const planBody = await sealFile(files.key, {
      v: 1, at: "2026-12-15T08:15", today: "2026-12-15",
      meso: [baseMeso, buildMeso], goals: [],
    });

    await page.route("https://storage.googleapis.com/**", async (route) => {
      const url = route.request().url();
      if (url === indexUrl) {
        await route.fulfill({ status: 200, body: indexBody });
        return;
      }
      if (url === decUrl) {
        await route.fulfill({ status: 200, body: decBody });
        return;
      }
      if (url === planUrl) {
        await route.fulfill({ status: 200, body: planBody });
        return;
      }
      await route.fulfill({ status: 404 });
    });

    await page.goto(`${site}/calendar.html#c=${await packed(cal)}&${files.query}`,
                    { waitUntil: "networkidle" });
    await page.locator("#tab-list").click();
    await page.waitForSelector("#list-view button.list-meso");

    // Done tab: two mesocycle banners, dashed bars + Deload pill on 13 & 12 Dec, RHR/HRV readouts.
    assert.deepEqual(
      await page.locator("#list-view .list-meso-text").allTextContents(),
      ["Build 1 · 14 Dec – 10 Jan", "Base 1 · 16 Nov – 13 Dec"],
    );
    assert.equal(await page.locator("#list-view .list-meso-bar.deload").count(), 2);
    assert.equal(await page.locator("#list-view .list-deload").count(), 2);
    assert.deepEqual(
      await page.locator("#list-view .list-day-main .day-head-metrics").allTextContents(),
      ["RHR 46 · HRV 63", "RHR 48"],
    );
    assert.equal(
      await page.locator("#list-view .list-rest-text .day-head-metrics").textContent(),
      "RHR 54↑ · HRV 34↓",
    );
    assert.equal(
      await page.locator("#list-view .list-rest-text .day-head-metrics .m-bad").count(), 2,
    );
    assert.equal(await page.locator("#list-view .end-note").count(), 0);

    // Planned tab: Today carries morning RHR/HRV, Tomorrow has none, and end-of-schedule note sits
    // at the bottom.
    await page.locator("#tab-planned").click();
    assert.equal(
      await page.locator("#list-view .list-day-main .day-head-metrics").textContent(),
      "RHR 52↑ · HRV 41↓",
    );
    assert.equal(await page.locator("#list-view .list-rest-text .day-head-metrics").count(), 0);
    assert.equal(await page.locator("#list-view .end-note").textContent(),
                 "That's the end of the current schedule.");

    // Tapping the List mesocycle banner opens plan.html on Build 1's sheet; Telegram's ← closes
    // the sheet first, then returns to calendar.html.
    await page.locator("#list-view button.list-meso").first().click();
    await page.waitForURL(new RegExp(`plan\\.html#m=${buildMeso.s}&`));
    await page.waitForSelector("#row-sheet:not([hidden])");
    assert.equal(await page.locator("#sheet-title").textContent(), "Build 1");
    assert.equal(await page.evaluate(() => window.__backButton), true);
    await page.evaluate(() => window.__backClick());
    assert.equal(await page.locator("#row-sheet").isVisible(), false);
    assert.equal(await page.evaluate(() => window.__backButton), true);
    await page.evaluate(() => window.__backClick());
    await page.waitForURL(/calendar\.html/);
  });
});

// ---------------------------------------------------------------------------------------
// Page navigation: tab bar, BackButton, place saving, ro=1, Gym tab (DESIGN_page_navigation §11).
// ---------------------------------------------------------------------------------------

async function setupNavBucket(page, bodies) {
  const keyParam = "IiDj40QCoCdJWU3MtQSdXiIUxAfdHa2tsSjfchSeSAg";
  const files = storage.storageFromHash(`#k=${keyParam}&b=test-b&f=123`);
  const urls = new Map();
  for (const [label, body] of Object.entries(bodies)) {
    const url = storage.fileUrl(files, await storage.fileName(files.key, label));
    if (body && body.status) {
      urls.set(url, body);
    } else {
      urls.set(url, { status: 200, body: await sealFile(files.key, body) });
    }
  }
  await page.route("https://storage.googleapis.com/**", async (route) => {
    const match = urls.get(route.request().url());
    if (match) {
      await route.fulfill(match);
      return;
    }
    await route.fulfill({ status: 404 });
  });
  return files;
}

const NAV_MESOS = [
  { n: "Base", s: "2026-10-05", e: "2026-11-29", m: "Build base.", f: "Long easy volume." },
  { n: "Ski Base", s: "2026-11-30", e: "2027-01-10", m: "Ski prep.", f: "Steady endurance." },
];

const NAV_INDEX = {
  v: 1, at: "2026-12-13T08:00", today: "2026-12-13",
  from: "2026-11-15", to: "2027-01-24", first: "2026-10", last: "2027-01",
  goal: "🎿 Final ski", goals: [{ t: "🎿 Final ski", d: "2027-01-20" }], meso: NAV_MESOS,
};

const NAV_WEEK_SHEET = {
  grade: [{ sport: "cycling", icon: "🚴", sessions: false, written: 100, done: 90,
            percent: 90, short: false, line: "cycling: written 100, done 90 (90%)", changed: [] }],
  days: [
    ["2026-11-30", [{ i: "🚴", t: "Easy spin", w: "As planned", g: "ok", n: "60 min" }]],
    ["2026-12-02", [{ i: "🏃", t: "Tempo run", w: "As planned", g: "ok", n: "45 min" }]],
  ],
};

const NAV_NOV = {
  v: 1, weeks: {}, sheets: { "2026-11-30": NAV_WEEK_SHEET },
  days: {
    "2026-11-30": {
      x: [{ i: "🚴", g: "ok", l: "60′" }],
      sheet: [["Done", ["🚴 Easy spin · 60 min"]]],
    },
  },
};

const NAV_DEC = {
  v: 1, weeks: { "2026-11-30": [["🚴", "90%", false]] },
  sheets: { "2026-11-30": NAV_WEEK_SHEET },
  days: {
    "2026-12-02": {
      x: [{ i: "🏃", g: "ok", l: "45′" }],
      sheet: [["Done", ["🏃 Tempo run · 45 min"]]],
    },
    "2026-12-10": {
      x: [{ i: "🏋️", g: "ok", l: "50′" }],
      sheet: [["Done", ["🏋️ Gym A · 50 min"]]],
      gym: LOGGED_DAY.gym,
    },
  },
};

const NAV_PLAN = {
  v: 1, at: "2026-12-13T08:00", today: "2026-12-13",
  meso: NAV_MESOS, goals: [{ t: "🎿 Final ski", d: "2027-01-20" }],
};

const NAV_PROGRESS = {
  v: 1, at: "2026-12-13T08:00", today: "2026-12-13",
  days: [
    { date: "2026-10-05", ctl: 40, atl: 42, tsb: -2 },
    { date: "2026-12-13", ctl: 50, atl: 48, tsb: 2 },
  ],
  weeks: [{
    monday: "2026-11-30", planned: 100, done: 90, hours_planned: 3600, hours_done: 3600,
    meso: "Ski Base", under_way: false, ahead: false, grade: NAV_WEEK_SHEET.grade,
  }],
  records: [{
    name: "Base", start: "2026-10-05", end: "2026-11-29", ended: "finished",
    first: "Sessions 20 of 22", said: "Steady month.", lines: ["Good aerobic growth."],
  }],
  goals: [{ title: "Final ski", date: "2027-01-20" }],
  mesocycles: [{ label: "Ski Base", start_date: "2026-11-30", end_date: "2027-01-10",
                 source: "plan" }],
  plan: { from: "2026-10-05", to: "2027-01-20" },
  zones: [{
    sport: "cycling", currency: "power", tag: "[pwr]",
    zone_labels: ["Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7"],
    weeks: [{ week_commencing: "2026-11-30", future: false,
              seconds: [600, 3000, 0, 0, 0, 0, 0], undercounted: false }],
    mesocycles: [{ name: "Base", start: "2026-10-05", end: "2026-11-29",
                   focus: "Long easy volume.", weeks: 4, seconds: [600, 3000, 0, 0, 0, 0, 0] }],
  }],
};

const NAV_PROPOSAL = {
  v: 1, id: 7,
  summary: "Shifted for fatigue.",
  cards: [{ d: "2026-12-15", line: "Tue 15 · Easy run, 40 min", why: "", changes: [],
            text: "Easy run.", before: "", open: true }],
  notice: "",
};

test("tab bar shows on the four pages with current tab marked, and not on details", async (t) => {
  await onPhone(t, async (page, site) => {
    const gymPacked = await packed(logic.demoSession());
    const files = await setupNavBucket(page, {
      [storage.INDEX]: NAV_INDEX,
      "calendar/2026-12": NAV_DEC,
      [storage.PLAN]: NAV_PLAN,
      [storage.PROGRESS]: NAV_PROGRESS,
      [storage.PROPOSAL]: NAV_PROPOSAL,
    });
    const tail = `${files.query}&gym=${gymPacked}`;

    for (const [path, tab] of [
      [`calendar.html#${tail}`, "calendar"],
      [`plan.html#${tail}`, "plan"],
      [`progress.html#${tail}`, "progress"],
      [`index.html#z=${gymPacked}&${files.query}`, "gym"],
    ]) {
      await page.goto(`${site}/${path}`, { waitUntil: "networkidle" });
      assert.equal(await page.locator("#tab-bar").isVisible(), true);
      assert.equal(await page.locator("#tab-bar .tab-btn").count(), 4);
      assert.equal(
        await page.locator(`#tab-bar .tab-btn[data-tab="${tab}"]`).getAttribute("aria-current"),
        "page",
      );
    }

    await page.goto(`${site}/details.html#p=7&${files.query}`, { waitUntil: "networkidle" });
    assert.equal(await page.locator("#tab-bar").count(), 0);
  });
});

test("calendar opened by a tab draws from index and month without did-not-fit while loading",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const files = await setupNavBucket(page, {
      [storage.INDEX]: NAV_INDEX,
      "calendar/2026-12": NAV_DEC,
    });
    await page.goto(`${site}/calendar.html#${files.query}`, { waitUntil: "networkidle" });
    await page.waitForSelector(".cell");
    assert.equal(await page.locator("#title").textContent(), "December 2026");
    assert.equal((await page.locator("body").textContent()).includes("did not fit"), false);
    await page.locator(".cell:has(.num:text-is('2'))").click();
    assert.equal(await page.locator("#sheet-title").textContent(), "2 Dec");
    assert.match(await page.locator("#sheet-body").textContent(), /Tempo run/);
  });
});

test("back-button chain closes week sheet then hides, and tab switch drops back", async (t) => {
  await onPhone(t, async (page, site) => {
    const files = await setupNavBucket(page, {
      [storage.INDEX]: NAV_INDEX,
      "calendar/2026-12": NAV_DEC,
      [storage.PLAN]: NAV_PLAN,
      [storage.PROGRESS]: NAV_PROGRESS,
    });
    await page.goto(`${site}/calendar.html#${files.query}`, { waitUntil: "networkidle" });
    await page.waitForSelector("button.week-cell");
    assert.equal(await page.evaluate(() => window.__backButton), false);

    // Week sheet -> Progress -> Back returns to Calendar with week sheet open -> Back closes it.
    await page.locator("button.week-cell").first().click();
    await page.waitForSelector("#day-sheet:not([hidden])");
    await page.locator("#sheet-body button", { hasText: "Open in Progress" }).click();
    await page.waitForURL(/progress\.html#t=weeks&w=2026-11-30&/);
    assert.equal(await page.evaluate(() => window.__backButton), true);

    await page.evaluate(() => window.__backClick());
    await page.waitForURL(/calendar\.html#.*w=2026-11-30/);
    await page.waitForSelector("#day-sheet:not([hidden])");
    await page.evaluate(() => window.__backClick());
    assert.equal(await page.locator("#day-sheet").isVisible(), false);
    assert.equal(await page.evaluate(() => window.__backButton), false);

    // Calendar -> (link) Plan -> (tab) Calendar drops bk=1 so Back hides immediately.
    await page.locator("#legend button.legend-meso").first().click();
    await page.waitForURL(/plan\.html#m=/);
    assert.equal(await page.evaluate(() => window.__backButton), true);
    await page.locator('#tab-bar .tab-btn[data-tab="calendar"]').click();
    await page.waitForURL(/calendar\.html#/);
    assert.equal(await page.evaluate(() => window.__backButton), false);
  });
});

test("returning via back restores Intensity meso sheet, cross-month day, and older month",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const files = await setupNavBucket(page, {
      [storage.INDEX]: NAV_INDEX,
      "calendar/2026-10": { v: 1, weeks: {}, sheets: {}, days: {} },
      "calendar/2026-11": NAV_NOV,
      "calendar/2026-12": NAV_DEC,
      [storage.PLAN]: NAV_PLAN,
      [storage.PROGRESS]: NAV_PROGRESS,
    });

    // 1. Intensity By mesocycle sheet -> Plan -> Back restores Intensity sheet.
    await page.goto(`${site}/progress.html#t=intensity&m=2026-10-05&${files.query}`,
                    { waitUntil: "networkidle" });
    await page.waitForSelector("#record-sheet:not([hidden])");
    await page.locator("#sheet-body button", { hasText: "Open in Plan" }).click();
    await page.waitForURL(/plan\.html#m=2026-10-05&/);
    await page.waitForSelector("#row-sheet:not([hidden])");
    await page.evaluate(() => window.__backClick());
    assert.equal(await page.locator("#row-sheet").isVisible(), false);
    await page.evaluate(() => window.__backClick());
    await page.waitForURL(/progress\.html#.*t=intensity.*m=2026-10-05/);
    await page.waitForSelector("#record-sheet:not([hidden])");
    assert.equal(await page.locator("#sheet-title").textContent(), "Base");

    // 2. Cross-month day (2026-12-02) opened from November week (2026-11-30) -> Plan -> Back.
    await page.goto(`${site}/calendar.html#mo=2026-11&w=2026-11-30&d=2026-12-02&${files.query}`,
                    { waitUntil: "networkidle" });
    await page.waitForSelector("#day-sheet:not([hidden])");
    await page.waitForFunction(
      () => document.getElementById("sheet-body").textContent.includes("Tempo run"),
    );
    assert.equal(await page.locator("#title").textContent(), "November 2026");
    assert.equal(await page.locator("#sheet-title").textContent(), "2 Dec");
    await page.locator("#sheet-body .sheet-meso").click();
    await page.waitForURL(/plan\.html#m=2026-11-30&/);
    await page.waitForSelector("#row-sheet:not([hidden])");
    await page.evaluate(() => window.__backClick());
    await page.evaluate(() => window.__backClick());
    await page.waitForURL(/calendar\.html#.*mo=2026-11.*d=2026-12-02/);
    await page.waitForFunction(
      () => document.getElementById("sheet-body").textContent.includes("Tempo run"),
    );

    // 3. Older month on a `#c=` calendar waits for index before placing.
    const snap = {
      v: 1, at: "2026-12-13T07:00", today: "2026-12-13",
      from: "2026-11-15", to: "2027-01-24", goal: null, goals: [], meso: NAV_MESOS,
      fit: ["2026-12-01", "2027-01-01"], days: {},
    };
    await page.goto(`${site}/calendar.html#mo=2026-10&c=${await packed(snap)}&${files.query}`);
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForFunction(
      () => document.getElementById("title").textContent === "October 2026",
    );
  });
});

test("details window sets ro=1: calendar hides sends, no Gym tab, empty day opens sheet",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const files = await setupNavBucket(page, {
      [storage.INDEX]: NAV_INDEX,
      "calendar/2026-12": NAV_DEC,
      [storage.PROPOSAL]: NAV_PROPOSAL,
    });
    // Proposal card link opens the empty day's sheet with ro=1 and no Gym tab.
    await page.goto(`${site}/details.html#p=7&${files.query}`, { waitUntil: "networkidle" });
    await page.locator(".link-row", { hasText: "Open the day" }).click();
    await page.waitForURL(/calendar\.html#d=2026-12-15&.*ro=1/);
    await page.waitForSelector("#day-sheet:not([hidden])");
    await page.waitForFunction(
      () => document.getElementById("sheet-body").textContent.includes("Nothing on this day."),
    );
    assert.equal(await page.locator("#sheet-title").textContent(), "15 Dec");
    assert.equal(await page.locator(".sig-add-btn").count(), 0);
    assert.equal(await page.locator('#tab-bar .tab-btn[data-tab="gym"]').count(), 0);

    // Day view link opens that day's month with ro=1 and keeps the day sheet closed (choice 28).
    await page.goto(`${site}/details.html#d=2026-12-02&${files.query}`,
                    { waitUntil: "networkidle" });
    await page.locator("#details button.full-day", { hasText: "Open in Calendar" }).click();
    await page.waitForURL(/calendar\.html#mo=2026-12&.*ro=1/);
    await page.waitForFunction(
      () => document.getElementById("title").textContent === "December 2026",
    );
    assert.equal(await page.locator("#day-sheet").isVisible(), false);
    assert.equal(await page.locator('#tab-bar .tab-btn[data-tab="gym"]').count(), 0);
  });
});

test("Gym tab opens the session gym= carries and hides when gym= is absent", async (t) => {
  await onPhone(t, async (page, site) => {
    const gymPacked = await packed(logic.demoSession());
    const files = await setupNavBucket(page, {
      [storage.INDEX]: NAV_INDEX,
      "calendar/2026-12": NAV_DEC,
    });
    await page.goto(`${site}/calendar.html#${files.query}`, { waitUntil: "networkidle" });
    assert.equal(await page.locator('#tab-bar .tab-btn[data-tab="gym"]').count(), 0);

    await page.goto(`${site}/calendar.html#${files.query}&gym=${gymPacked}`);
    await page.reload({ waitUntil: "networkidle" });
    await page.locator('#tab-bar .tab-btn[data-tab="gym"]').click();
    await page.waitForURL(/index\.html#z=/);
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#title").textContent(), "Gym: lower body strength");
  });
});

test("every page loaded after the gym page hides Telegram's MainButton", async (t) => {
  await onPhone(t, async (page, site) => {
    const gymPacked = await packed(logic.demoSession());
    const files = await setupNavBucket(page, {
      [storage.INDEX]: NAV_INDEX,
      "calendar/2026-12": NAV_DEC,
      [storage.PLAN]: NAV_PLAN,
      [storage.PROGRESS]: NAV_PROGRESS,
    });
    await page.goto(`${site}/index.html#z=${gymPacked}&${files.query}`,
                    { waitUntil: "networkidle" });
    await page.waitForSelector(".card");
    assert.equal(await page.evaluate(() => window.__mainButton), true);

    await page.locator('#tab-bar .tab-btn[data-tab="calendar"]').click();
    await page.waitForURL(/calendar\.html#/);
    assert.equal(await page.evaluate(() => window.__mainButton), false);

    await page.locator('#tab-bar .tab-btn[data-tab="plan"]').click();
    await page.waitForURL(/plan\.html#/);
    assert.equal(await page.evaluate(() => window.__mainButton), false);

    await page.locator('#tab-bar .tab-btn[data-tab="progress"]').click();
    await page.waitForURL(/progress\.html#/);
    assert.equal(await page.evaluate(() => window.__mainButton), false);
  });
});

test("past gym log shows back and tab bar, Gym tab opens coming session, back closes sheet",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const gymPacked = await packed(logic.demoSession());
    const files = await setupNavBucket(page, {
      [storage.INDEX]: NAV_INDEX,
      "calendar/2026-12": NAV_DEC,
    });
    await page.goto(`${site}/calendar.html#${files.query}&gym=${gymPacked}`,
                    { waitUntil: "networkidle" });
    await page.locator(".cell:has(.num:text-is('10'))").click();
    await page.locator("#sheet-body button", { hasText: "Open the gym log" }).click();
    await page.waitForURL(/index\.html#s=.*bk=1/);
    await page.waitForSelector(".card");
    assert.equal(await page.evaluate(() => window.__backButton), true);
    assert.equal(await page.locator("#tab-bar").isVisible(), true);

    // Opening a gym sheet and pressing ← closes the sheet without leaving the page.
    await page.locator("#edit").click();
    await page.locator("#order").click();
    assert.equal(await page.locator("#order-sheet").isVisible(), true);
    await page.evaluate(() => window.__backClick());
    assert.equal(await page.locator("#order-sheet").isVisible(), false);
    assert.match(page.url(), /index\.html#s=/);

    // Tapping the Gym tab replaces the past log with the coming gym session and reloads.
    await Promise.all([
      page.waitForEvent("load"),
      page.locator('#tab-bar .tab-btn[data-tab="gym"]').click(),
    ]);
    await page.waitForURL(/index\.html#z=/);
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#title").textContent(), "Gym: lower body strength");
  });
});

test("calendar opened by a tab with missing index says Try again without going back",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const files = await setupNavBucket(page, { [storage.INDEX]: { status: 500 } });
    await page.goto(`${site}/calendar.html#${files.query}`, { waitUntil: "networkidle" });
    await page.waitForFunction(
      () => document.getElementById("problem").textContent.includes("could not be loaded"),
    );
    const text = await page.locator("#problem").textContent();
    assert.equal(text, "This could not be loaded. Try again in a moment.");
    assert.equal(text.toLowerCase().includes("go back"), false);
  });
});

test("calendar upcoming gym opens live logger, keeps Export, handles Gym tab and ro=1",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const tuesdaySession = {
      v: 2, r: 901, d: "2026-12-15", t: "Tuesday Strength",
      x: [{ n: "SQUAT/BELT_SQUAT", s: 3, lo: 4, hi: 6, kg: 140 }],
      notes: "Stay crisp.",
    };
    const fridaySession = {
      v: 2, r: 902, d: "2026-12-18", t: "Friday Strength",
      x: [{ n: "PULL_UP/PULL_UP", s: 3, lo: 6, hi: 8, kg: null }],
      notes: "Full range.",
    };
    const dec = {
      v: 1, weeks: {}, sheets: {},
      days: {
        "2026-12-10": {
          x: [{ i: "🏋️", g: "ok", l: "50′" }],
          sheet: [["Done", ["🏋️ Past gym · 50 min"]]],
          gym: LOGGED_DAY.gym,
          gym_session: LOGGED_DAY.gym.s,
        },
        "2026-12-15": {
          x: [{ i: "🏋️", l: "50′" }],
          sheet: [["Planned", ["🏋️ Tuesday Strength — 50 min"]]],
          ahead: [{ i: "🏋️", t: "Tuesday Strength", g: "ahead", n: "50 min" }],
          gym_session: tuesdaySession,
          llm: { r: 901, text: "Prompt for Tuesday" },
        },
        "2026-12-18": {
          x: [{ i: "🏋️", l: "45′" }],
          sheet: [["Planned", ["🏋️ Friday Strength — 45 min"]]],
          ahead: [{ i: "🏋️", t: "Friday Strength", g: "ahead", n: "45 min" }],
          gym_session: fridaySession,
          llm: { r: 902, text: "Prompt for Friday" },
        },
      },
    };
    const gymPacked = await packed(tuesdaySession);
    const files = await setupNavBucket(page, {
      [storage.INDEX]: NAV_INDEX,
      "calendar/2026-12": dec,
    });
    await page.goto(`${site}/calendar.html#${files.query}&gym=${gymPacked}`,
                    { waitUntil: "networkidle" });

    // List -> Planned cards omit the gym logger button directly (reached via the day sheet).
    await page.locator("#tab-list").click();
    await page.locator("#tab-planned").click();
    assert.equal(await page.getByRole("button", { name: "🏋️ Open the gym logger" }).count(), 0);
    await page.locator("#tab-grid").click();

    // A day that already has a saved gym log shows only "Open the gym log", not the logger button.
    await page.locator(".cell:has(.num:text-is('10'))").click();
    assert.equal(await page.getByRole("button", { name: "🏋️ Open the gym log" }).count(), 1);
    assert.equal(await page.getByRole("button", { name: "🏋️ Open the gym logger" }).count(), 0);
    await page.locator("#sheet-close").click();

    // Friday (not the nearest gym day) shows both "Open the gym logger" and "Export gym for LLM".
    await page.locator(".cell:has(.num:text-is('18'))").click();
    assert.equal(await page.getByRole("button", { name: "🏋️ Open the gym logger" }).count(), 1);
    assert.equal(await page.getByRole("button", { name: "📋 Export gym for LLM" }).count(), 1);

    await page.getByRole("button", { name: "🏋️ Open the gym logger" }).click();
    await page.waitForURL(/index\.html#s=.*bk=1/);
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#title").textContent(), "Friday Strength");
    assert.equal(await page.locator("#import-text").isVisible(), true);
    assert.equal(await page.evaluate(() => window.__mainButton), true);
    assert.equal(await page.evaluate(() => window.__backButton), true);
    // Opening an untouched non-coming day never calls disableClosingConfirmation().
    assert.deepEqual(await page.evaluate(() => window.__closingCalls), []);
    await page.waitForFunction(() => !document.getElementById("export-llm").hidden);
    // Gym tab stays unmarked on Friday because Tuesday is the nearest coming session.
    assert.equal(
      await page.locator('#tab-bar .tab-btn[data-tab="gym"]').getAttribute("aria-current"),
      null,
    );

    // ← returns to Calendar with Friday's day sheet open.
    await page.evaluate(() => window.__backClick());
    await page.waitForURL(/calendar\.html#/);
    await page.waitForFunction(
      () => document.getElementById("sheet-title").textContent === "18 Dec",
    );

    // Reopen Friday and tap the Gym tab: switches to Tuesday, drops ←, and marks Gym active.
    await page.getByRole("button", { name: "🏋️ Open the gym logger" }).click();
    await page.waitForURL(/index\.html#s=.*bk=1/);
    await page.waitForSelector(".card");
    await Promise.all([
      page.waitForEvent("load"),
      page.locator('#tab-bar .tab-btn[data-tab="gym"]').click(),
    ]);
    await page.waitForURL(/index\.html#z=/);
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#title").textContent(), "Tuesday Strength");
    assert.equal(await page.evaluate(() => window.__backButton), false);
    assert.equal(
      await page.locator('#tab-bar .tab-btn[data-tab="gym"]').getAttribute("aria-current"),
      "page",
    );

    // Tick a set on live Tuesday so storage holds an in-progress Tuesday session.
    await page.locator(".tick").first().click();
    const liveTueKey = logic.storageKey("2026-12-15");
    const savedLiveTue = await page.evaluate((k) => window.localStorage.getItem(k), liveTueKey);
    assert.ok(savedLiveTue && JSON.parse(savedLiveTue).startedAt !== null);

    // Opening the coming day itself (Tuesday) from Calendar marks Gym active, keeps ←,
    // tapping the marked Gym tab is a no-op, and ← returns to Tuesday's day sheet.
    await page.goto(`${site}/calendar.html#${files.query}&gym=${gymPacked}`,
                    { waitUntil: "networkidle" });
    await page.locator(".cell:has(.num:text-is('15'))").click();
    await page.getByRole("button", { name: "🏋️ Open the gym logger" }).click();
    await page.waitForURL(/index\.html#s=.*bk=1/);
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#title").textContent(), "Tuesday Strength");
    assert.equal(await page.evaluate(() => window.__backButton), true);
    assert.equal(
      await page.locator('#tab-bar .tab-btn[data-tab="gym"]').getAttribute("aria-current"),
      "page",
    );
    const tueUrl = page.url();
    await page.locator('#tab-bar .tab-btn[data-tab="gym"]').click();
    assert.equal(page.url(), tueUrl);
    await page.evaluate(() => window.__backClick());
    await page.waitForURL(/calendar\.html#/);
    await page.waitForFunction(
      () => document.getElementById("sheet-title").textContent === "15 Dec",
    );

    // Read-only window (ro=1 from "Tell me more"): browses Tuesday in memory without reading or
    // overwriting live Tuesday storage, never touches closing confirmation, hides Import and
    // MainButton, and Finish opens the copy sheet without calling sendData.
    await page.goto("about:blank");
    await page.goto(`${site}/calendar.html#${files.query}&ro=1`, { waitUntil: "networkidle" });
    await page.locator(".cell:has(.num:text-is('15'))").click();
    await page.getByRole("button", { name: "🏋️ Open the gym logger" }).click();
    await page.waitForURL(/index\.html#s=.*ro=1.*bk=1/);
    await page.waitForSelector(".card");
    assert.equal(await page.locator("#title").textContent(), "Tuesday Strength");
    assert.equal(await page.locator("#import-text").isVisible(), false);
    assert.equal(await page.locator("#finish").isVisible(), true);
    assert.equal(await page.evaluate(() => window.__mainButton), false);
    assert.equal(await page.evaluate(() => window.__backButton), true);
    assert.equal(await page.locator("#tally").textContent(), "· 0 sets done");
    await page.locator(".tick").first().click();
    assert.deepEqual(await page.evaluate(() => window.__closingCalls), []);
    await page.locator("#finish").click();
    assert.equal(await page.locator("#output-sheet").isVisible(), true);
    assert.equal(await page.locator("#output-title").textContent(), "Your log");
    assert.deepEqual(await page.evaluate(() => window.__sent), []);
    assert.equal(
      await page.evaluate((k) => window.localStorage.getItem(k), liveTueKey),
      savedLiveTue,
    );
  });
});

test("calendar Today button hides on today's month, jumps back in Grid and List, and clears note",
     async (t) => {
  await onPhone(t, async (page, site) => {
    const keyParam = "IiDj40QCoCdJWU3MtQSdXiIUxAfdHa2tsSjfchSeSAg";
    const files = storage.storageFromHash(`#k=${keyParam}&b=test-b&f=123`);
    const indexUrl = storage.fileUrl(files, await storage.fileName(files.key, storage.INDEX));
    const sepUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2026-09"));
    const novUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2026-11"));
    const decUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2026-12"));
    const janUrl = storage.fileUrl(files, await storage.fileName(files.key, "calendar/2027-01"));

    const indexBody = await sealFile(files.key, {
      v: 1, at: "2026-12-15T08:00", today: "2026-12-15",
      from: "2026-11-15", to: "2027-01-15", first: "2026-09", last: "2027-01",
      goal: null, goals: [], meso: [],
    });
    const sepBody = await sealFile(files.key, { v: 1, days: {}, weeks: {}, sheets: {} });
    const novBody = await sealFile(files.key, { v: 1, days: {}, weeks: {}, sheets: {} });
    const decBody = await sealFile(files.key, {
      v: 1, weeks: {}, sheets: {},
      days: {
        "2026-12-15": {
          x: [{ i: "🚴", l: "Tempo", g: "ahead" }],
          ahead: [{ i: "🚴", t: "Tempo Ride", g: "ahead", n: "60 min" }],
          sheet: [["Planned", ["🚴 Tempo Ride — 60 min"]]],
        },
      },
    });
    const janBody = await sealFile(files.key, {
      v: 1, weeks: {}, sheets: {},
      days: {
        "2027-01-05": {
          x: [{ i: "🏃", l: "Easy", g: "ahead" }],
          ahead: [{ i: "🏃", t: "Easy Run", g: "ahead", n: "40 min" }],
          sheet: [["Planned", ["🏃 Easy Run — 40 min"]]],
        },
      },
    });

    await page.route("https://storage.googleapis.com/**", async (route) => {
      const url = route.request().url();
      const map = {
        [indexUrl]: indexBody, [sepUrl]: sepBody, [novUrl]: novBody,
        [decUrl]: decBody, [janUrl]: janBody,
      };
      if (map[url]) {
        await route.fulfill({ status: 200, body: map[url] });
        return;
      }
      await route.fulfill({ status: 404 });
    });

    // Opens on an out-of-range month clamped to September 2026: Today shows and clears the note.
    await page.goto(`${site}/calendar.html#mo=2026-01&${files.query}`,
                    { waitUntil: "networkidle" });
    assert.equal(await page.locator("#title").textContent(), "September 2026");
    assert.equal(await page.locator("#today").isVisible(), true);
    assert.equal(await page.locator("#range-note").isVisible(), true);
    // Longest month title + Today fits inside 390px without horizontal overflow or arrow shift.
    const fit = await page.evaluate(() => {
      const title = document.getElementById("title").getBoundingClientRect();
      const today = document.getElementById("today").getBoundingClientRect();
      const next = document.getElementById("next").getBoundingClientRect();
      return {
        overflow: document.documentElement.scrollWidth > window.innerWidth,
        ordered: title.right <= today.left && today.right <= next.left,
      };
    });
    assert.deepEqual(fit, { overflow: false, ordered: true });

    await page.locator("#today").click();
    await page.waitForFunction(
      () => document.querySelectorAll(".cell.today").length === 1,
    );
    assert.equal(await page.locator("#title").textContent(), "December 2026");
    assert.equal(await page.locator("#today").isVisible(), false);
    assert.equal(await page.locator("#range-note").isVisible(), false);

    // Works in List view too and keeps the active tab and sub-tab.
    await page.locator("#tab-list").click();
    await page.locator("#tab-planned").click();
    await page.locator("#next").click();
    assert.equal(await page.locator("#title").textContent(), "January 2027");
    assert.equal(await page.locator("#today").isVisible(), true);
    await page.locator("#today").click();
    assert.equal(await page.locator("#title").textContent(), "December 2026");
    assert.equal(await page.locator("#today").isVisible(), false);
    assert.equal(await page.locator("#list-view").isVisible(), true);
    assert.equal(await page.locator("#tab-planned").getAttribute("aria-pressed"), "true");

    // Unreadable calendar keeps Today hidden.
    await page.goto(`${site}/calendar.html`, { waitUntil: "networkidle" });
    assert.equal(await page.locator("#today").isVisible(), false);
  });
});
