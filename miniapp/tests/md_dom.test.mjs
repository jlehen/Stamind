// Shared browser Markdown DOM renderer tests (DESIGN_plan_markdown.md §4.2).
// Run from the repository root: node --test miniapp/tests/*.test.mjs
import assert from "node:assert/strict";
import fs from "node:fs";
import test, { afterEach } from "node:test";

import { appendMarkdownBlocks, renderMarkdown, renderMarkdownInto } from "../md_dom.js";
import { parseMarkdown } from "../science_logic.js";

function fakeElement(tag) {
  const listeners = new Map();
  return {
    tagName: tag.toUpperCase(),
    children: [],
    set textContent(val) { this.children = [{ text: String(val) }]; },
    get textContent() { return this.children.map((c) => c.text ?? c.textContent).join(""); },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = [...nodes]; },
    addEventListener(type, fn) { listeners.set(type, fn); },
    click() {
      let prevented = false;
      const fn = listeners.get("click");
      if (fn) { fn({ preventDefault() { prevented = true; } }); }
      return prevented;
    },
  };
}

function installFakeDom(telegramWebApp = null) {
  globalThis.document = {
    createElement: (tag) => fakeElement(tag),
    createTextNode: (text) => ({ text: String(text) }),
  };
  globalThis.window = telegramWebApp ? { Telegram: { WebApp: telegramWebApp } } : {};
}

afterEach(() => {
  delete globalThis.document;
  delete globalThis.window;
});

test("renderMarkdown, renderMarkdownInto, and headingIds behaviour", () => {
  installFakeDom();
  const box = renderMarkdown("### First\n\nBody.", "md md-sheet");
  assert.equal(box.className, "md md-sheet");
  assert.deepEqual(box.children.map((c) => c.tagName), ["H3", "P"]);
  assert.equal(box.children[0].id, undefined);

  renderMarkdownInto(box, "### Replaced");
  assert.deepEqual(box.children.map((c) => c.textContent), ["Replaced"]);

  const article = fakeElement("article");
  appendMarkdownBlocks(article, parseMarkdown("### A\n\n### B").blocks, { headingIds: true });
  assert.deepEqual(article.children.map((c) => c.id), ["s-0", "s-1"]);
});

test("external links open in a browser and via Telegram.WebApp.openLink in Telegram", () => {
  installFakeDom();
  const plainLink = renderMarkdown("See [Zones](https://example.com/z).").children[0].children[1];
  assert.equal(plainLink.href, "https://example.com/z");
  assert.equal(plainLink.target, "_blank");
  assert.equal(plainLink.rel, "noopener");
  assert.equal(plainLink.click(), false);

  const opened = [];
  installFakeDom({ platform: "unknown", openLink: (url) => opened.push(url) });
  const webLink = renderMarkdown("See [Web](https://example.com/w).").children[0].children[1];
  assert.equal(webLink.click(), false);
  assert.deepEqual(opened, []);

  installFakeDom({ platform: "ios", openLink: (url) => opened.push(url) });
  const tgLink = renderMarkdown("See [Guide](https://example.com/guide).").children[0].children[1];
  assert.equal(tgLink.click(), true);
  assert.deepEqual(opened, ["https://example.com/guide"]);
});

test("md_dom.js never assigns innerHTML or insertAdjacentHTML", () => {
  const src = fs.readFileSync(new URL("../md_dom.js", import.meta.url), "utf8");
  assert.equal(/\.innerHTML\b|innerHTML\s*=|insertAdjacentHTML/.test(src), false);
});
