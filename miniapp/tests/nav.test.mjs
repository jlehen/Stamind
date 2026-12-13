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

test("initNav wires BackButton, tab bar, place saving, same-page reload and Telegram settings",
     () => {
  function fakeNode(tag) {
    const handlers = {};
    const attrs = {};
    return {
      tagName: tag.toUpperCase(),
      hidden: true,
      dataset: {},
      children: [],
      classList: { added: [], add(name) { this.added.push(name); } },
      set textContent(v) { this.children = [String(v)]; },
      get textContent() {
        return this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join("");
      },
      setAttribute(k, v) { attrs[k] = v; },
      getAttribute(k) { return attrs[k]; },
      append(...nodes) { this.children.push(...nodes); },
      replaceChildren(...nodes) { this.children = [...nodes]; },
      addEventListener(type, fn) { handlers[type] = fn; },
      click() { if (handlers.click) { handlers.click(); } },
    };
  }
  const bar = fakeNode("nav");
  const body = fakeNode("body");
  const calls = { backShown: false, mainHidden: 0, swipesOff: 0, closing: [],
                  replaced: [], reloaded: 0, historyBack: 0, stateReplaced: [] };
  let backHandler = null;
  let pageshowHandler = null;
  const location = {
    href: `https://example.test/miniapp/index.html#s=P&l=L&${STORAGE}&gym=G1&bk=1`,
    pathname: "/miniapp/index.html",
    search: "",
    hash: `#s=P&l=L&${STORAGE}&gym=G1&bk=1`,
    replace(url) { calls.replaced.push(url); },
    reload() { calls.reloaded += 1; },
  };
  globalThis.document = {
    body,
    createElement: (tag) => fakeNode(tag),
    getElementById: (id) => (id === "tab-bar" ? bar : null),
  };
  globalThis.window = {
    location,
    history: {
      back() { calls.historyBack += 1; },
      replaceState(_s, _t, url) { calls.stateReplaced.push(url); },
    },
    addEventListener(type, fn) {
      if (type === "pageshow") {
        pageshowHandler = fn;
      }
    },
    Telegram: {
      WebApp: {
        platform: "android",
        isVersionAtLeast: () => true,
        ready() {},
        expand() {},
        disableVerticalSwipes() { calls.swipesOff += 1; },
        enableClosingConfirmation() { calls.closing.push(true); },
        disableClosingConfirmation() { calls.closing.push(false); },
        MainButton: { hide() { calls.mainHidden += 1; } },
        BackButton: {
          show() { calls.backShown = true; },
          hide() { calls.backShown = false; },
          onClick(fn) { backHandler = fn; },
        },
      },
    },
  };
  try {
    let sheetOpen = true;
    const handle = nav.initNav({
      activeTab: null,
      isSheetOpen: () => sheetOpen,
      closeSheet: () => { sheetOpen = false; },
      placeKeys: ["mo", "w"],
      getPlace: () => ({ mo: "2026-12" }),
    });
    assert.equal(calls.swipesOff, 1);
    assert.equal(calls.mainHidden, 1);
    assert.equal(calls.backShown, true);
    assert.equal(bar.hidden, false);
    assert.equal(bar.children.length, 4);
    assert.deepEqual(body.classList.added, ["has-tab-bar"]);

    // First Back closes the open sheet; second leaves once; third is ignored by leaving guard.
    backHandler();
    assert.equal(sheetOpen, false);
    assert.equal(calls.historyBack, 0);
    backHandler();
    backHandler();
    assert.equal(calls.historyBack, 1);

    // Tapping Gym tab from a past log on index.html replaces hash and reloads same pathname.
    bar.children[3].click();
    assert.deepEqual(calls.replaced, [`./index.html#z=G1&${STORAGE}`]);
    assert.equal(calls.reloaded, 1);

    // openLink merges per-link place override onto getPlace before navigating.
    handle.openLink("calendar.html", { d: "2026-12-13" }, { place: { w: "2026-12-07" } });
    assert.match(calls.stateReplaced[0], /^#mo=2026-12&w=2026-12-07&s=P&l=L&/);
    assert.equal(location.href, `./calendar.html#d=2026-12-13&${STORAGE}&gym=G1&bk=1`);

    // linkRow builds a quiet row button with an aria-hidden › chevron.
    let rowClicks = 0;
    const row = nav.linkRow("Open", () => { rowClicks += 1; });
    assert.equal(row.tagName, "BUTTON");
    assert.equal(row.textContent, "Open›");
    assert.equal(row.children[1].getAttribute("aria-hidden"), "true");
    row.click();
    assert.equal(rowClicks, 1);

    handle.setClosingConfirmation(true);
    handle.setClosingConfirmation(true);
    handle.setClosingConfirmation(false);
    assert.deepEqual(calls.closing, [true, false]);

    pageshowHandler({ persisted: false });
    assert.equal(calls.reloaded, 1);
    pageshowHandler({ persisted: true });
    assert.equal(calls.reloaded, 2);
  } finally {
    delete globalThis.document;
    delete globalThis.window;
  }
});
