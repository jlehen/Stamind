// Shared browser Markdown DOM renderer tests (DESIGN_plan_markdown.md §4.2).
// Run from the repository root: node --test miniapp/tests/*.test.mjs
import assert from "node:assert/strict";
import fs from "node:fs";
import test, { afterEach } from "node:test";

import { parseMarkdown } from "../science_logic.js";

function fakeElement(tag) {
  const listeners = new Map();
  return {
    tagName: tag.toUpperCase(),
    className: "",
    id: "",
    href: "",
    target: "",
    rel: "",
    children: [],
    set textContent(val) { this.children = [{ kind: "text", text: String(val) }]; },
    get textContent() { return this.children.map((c) => c.text ?? c.textContent).join(""); },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = [...nodes]; },
    addEventListener(type, fn) { listeners.set(type, fn); },
    click() {
      let prevented = false;
      const fn = listeners.get("click");
      if (fn) {
        fn({ preventDefault() { prevented = true; } });
      }
      return prevented;
    },
  };
}

function installFakeDom(telegramWebApp = null) {
  globalThis.document = {
    createElement: (tag) => fakeElement(tag),
    createTextNode: (text) => ({ kind: "text", text: String(text) }),
  };
  globalThis.window = telegramWebApp ? { Telegram: { WebApp: telegramWebApp } } : {};
}

afterEach(() => {
  delete globalThis.document;
  delete globalThis.window;
});

function findAll(node, pred, out = []) {
  if (pred(node)) {
    out.push(node);
  }
  for (const child of node.children || []) {
    findAll(child, pred, out);
  }
  return out;
}

const SAMPLE = [
  "### Weekly focus",
  "",
  "Keep **Z2** easy and read [Zones](https://example.com/zones).",
  "",
  "- Main item",
  "  - Nested item",
  "",
  "> Stay patient.",
  "",
  "| Day | Session |",
  "| --- | --- |",
  "| Tue | `4x8m` |",
].join("\n");

test("renderMarkdown builds DOM nodes with headingIds off by default and plain links", async () => {
  installFakeDom(null);
  const mod = await import("../md_dom.js?test=plain");
  const box = mod.renderMarkdown(SAMPLE, { className: "md md-sheet" });
  assert.equal(box.tagName, "DIV");
  assert.equal(box.className, "md md-sheet");
  const h3 = findAll(box, (n) => n.tagName === "H3")[0];
  assert.equal(h3.id, "");
  assert.equal(h3.textContent, "Weekly focus");
  assert.equal(findAll(box, (n) => n.tagName === "STRONG")[0].textContent, "Z2");
  assert.equal(findAll(box, (n) => n.tagName === "CODE")[0].textContent, "4x8m");
  assert.equal(findAll(box, (n) => n.tagName === "TABLE").length, 1);
  assert.equal(findAll(box, (n) => n.tagName === "BLOCKQUOTE").length, 1);
  const link = findAll(box, (n) => n.tagName === "A")[0];
  assert.equal(link.href, "https://example.com/zones");
  assert.equal(link.target, "_blank");
  assert.equal(link.rel, "noopener");
  assert.equal(link.click(), false);
});

test("renderMarkdownInto clears children and appendMarkdownBlocks sets headingIds", async () => {
  installFakeDom(null);
  const mod = await import("../md_dom.js?test=into");
  const host = fakeElement("div");
  host.append(fakeElement("span"));
  mod.renderMarkdownInto(host, "### First\n\nBody.");
  assert.deepEqual(host.children.map((c) => c.tagName), ["H3", "P"]);
  assert.equal(host.children[0].id, "");

  const article = fakeElement("article");
  mod.appendMarkdownBlocks(article, parseMarkdown("### First\n\n### Second").blocks, {
    headingIds: true,
  });
  assert.deepEqual(article.children.map((c) => c.id), ["s-0", "s-1"]);
});

test("inside Telegram, external links delegate to Telegram.WebApp.openLink", async () => {
  const opened = [];
  installFakeDom({ platform: "ios", openLink: (url) => opened.push(url) });
  const mod = await import("../md_dom.js?test=telegram");
  const box = mod.renderMarkdown("Read [Guide](https://example.com/guide).");
  const link = findAll(box, (n) => n.tagName === "A")[0];
  assert.equal(link.click(), true);
  assert.deepEqual(opened, ["https://example.com/guide"]);
});

test("md_dom.js never assigns innerHTML or insertAdjacentHTML", () => {
  const src = fs.readFileSync(new URL("../md_dom.js", import.meta.url), "utf8");
  assert.equal(/\.innerHTML\b|innerHTML\s*=|insertAdjacentHTML/.test(src), false);
});
