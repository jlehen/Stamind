// Pure navigation logic tests (DESIGN_page_navigation.md §3, §5, §11).
// Run from the repository root: node --test miniapp/tests/nav.test.mjs
import assert from "node:assert/strict";
import test from "node:test";

import * as nav from "../nav.js";

const KEY = "IiDj40QCoCdJWU3MtQSdXiIUxAfdHa2tsSjfchSeSAg";
const STORAGE = `k=${KEY}&b=pages&f=bot123`;

test("readContext extracts storage, gym or z, ro and bk beside Telegram params", () => {
  const fromCalendar = nav.readContext(
    `#c=snap&${STORAGE}&gym=GYMDATA&bk=1&tgWebAppVersion=7.7`,
  );
  assert.equal(fromCalendar.files.query, STORAGE);
  assert.equal(fromCalendar.gym, "GYMDATA");
  assert.equal(fromCalendar.ro, false);
  assert.equal(fromCalendar.bk, true);

  // On the gym page, its own `z=` counts as `gym=` (§3.3).
  const fromGym = nav.readContext(`#z=PACKEDGYM&${STORAGE}`);
  assert.equal(fromGym.gym, "PACKEDGYM");
  assert.equal(fromGym.bk, false);

  // On a past gym log, explicit `gym=` wins and `s=`/`l=` are not read as `gym=`.
  const fromPastLog = nav.readContext(`#s=OLD&l=LOG&${STORAGE}&gym=NEXT&ro=1&bk=1`);
  assert.equal(fromPastLog.gym, "NEXT");
  assert.equal(fromPastLog.ro, true);
  assert.equal(fromPastLog.bk, true);
});

test("canSend and visibleTabs respect ro=1, published state and gym=", () => {
  const full = nav.readContext(`#${STORAGE}&gym=GYMDATA`);
  assert.equal(nav.canSend(true, full), true);
  assert.equal(nav.canSend(false, full), false);
  assert.deepEqual(nav.visibleTabs(full).map((t) => t.key),
                   ["calendar", "plan", "progress", "gym"]);

  const noGym = nav.readContext(`#${STORAGE}`);
  assert.deepEqual(nav.visibleTabs(noGym).map((t) => t.key),
                   ["calendar", "plan", "progress"]);

  const readOnly = nav.readContext(`#${STORAGE}&gym=GYMDATA&ro=1`);
  assert.equal(nav.canSend(true, readOnly), false);
  assert.deepEqual(nav.visibleTabs(readOnly).map((t) => t.key),
                   ["calendar", "plan", "progress"]);

  const unpublished = nav.readContext("#c=snap");
  assert.deepEqual(nav.visibleTabs(unpublished), []);
});

test("linkAddress sets bk=1 and copies storage, gym and ro", () => {
  const ctx = nav.readContext(`#${STORAGE}&gym=GYMDATA`);
  assert.equal(
    nav.linkAddress("plan.html", { m: "2026-12-07" }, ctx),
    `./plan.html#m=2026-12-07&${STORAGE}&gym=GYMDATA&bk=1`,
  );

  // A details link marks readOnly, drops gym and sets ro=1 and bk=1.
  const detailsCtx = nav.readContext(`#${STORAGE}`);
  assert.equal(
    nav.linkAddress("calendar.html", { d: "2026-12-17" }, detailsCtx, { readOnly: true }),
    `./calendar.html#d=2026-12-17&${STORAGE}&ro=1&bk=1`,
  );

  // Subsequent links in a read-only window keep ro=1 and bk=1.
  const roCtx = nav.readContext(`#${STORAGE}&ro=1&bk=1`);
  assert.equal(
    nav.linkAddress("plan.html", { m: "2026-12-07" }, roCtx),
    `./plan.html#m=2026-12-07&${STORAGE}&ro=1&bk=1`,
  );
});

test("tabAddress drops bk=1 and opens the coming session on z= for Gym", () => {
  const ctx = nav.readContext(`#${STORAGE}&gym=GYMDATA&bk=1`);
  assert.equal(nav.tabAddress("calendar", ctx), `./calendar.html#${STORAGE}&gym=GYMDATA`);
  assert.equal(nav.tabAddress("plan", ctx), `./plan.html#${STORAGE}&gym=GYMDATA`);
  assert.equal(nav.tabAddress("progress", ctx), `./progress.html#${STORAGE}&gym=GYMDATA`);
  assert.equal(nav.tabAddress("gym", ctx), `./index.html#z=GYMDATA&${STORAGE}`);

  const roCtx = nav.readContext(`#${STORAGE}&ro=1&bk=1`);
  assert.equal(nav.tabAddress("plan", roCtx), `./plan.html#${STORAGE}&ro=1`);
});

test("replacePlaceHash keeps #c=, shared params and Telegram launch params verbatim", () => {
  const before = `#mo=2026-11&d=2026-11-10&c=SNAP&${STORAGE}&gym=G&tgWebAppData=foo%3Dbar`;
  const after = nav.replacePlaceHash(
    before,
    ["mo", "t", "sub", "d", "w"],
    { mo: "2026-12", t: "list", sub: "planned", d: null, w: null },
  );
  assert.equal(
    after,
    `#mo=2026-12&t=list&sub=planned&c=SNAP&${STORAGE}&gym=G&tgWebAppData=foo%3Dbar`,
  );
});

test("past gym log hash keeps coming gym session separate from s= and l=", () => {
  const withComing = nav.readContext(`#s=PAST&l=LOG&${STORAGE}&gym=COMING&bk=1`);
  assert.equal(withComing.gym, "COMING");
  assert.equal(nav.tabAddress("gym", withComing), `./index.html#z=COMING&${STORAGE}`);

  const withoutComing = nav.readContext(`#s=PAST&l=LOG&${STORAGE}&bk=1`);
  assert.equal(withoutComing.gym, null);
  assert.deepEqual(nav.visibleTabs(withoutComing).map((t) => t.key),
                   ["calendar", "plan", "progress"]);
});
