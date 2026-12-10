// Unit tests for `miniapp/science_logic.js` (DESIGN_science_page.md §3.2, §3.4, §8).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { docTitle, parseInline, parseMarkdown, plainText } from "../science_logic.js";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "..", "..");

test("headings H1-H6 assign sequential ids and TOC collects only H1-H3", () => {
  const md = [
    "# **1\\. Top**",
    "## Sub *Heading*",
    "### Third `code`",
    "#### Fourth",
    "##### Fifth",
    "###### Sixth",
    "#### Fourth",
  ].join("\n");
  const { blocks, headings } = parseMarkdown(md);
  assert.equal(blocks.length, 7);
  assert.deepEqual(
    blocks.map((b) => [b.level, b.id]),
    [[1, "s-0"], [2, "s-1"], [3, "s-2"], [4, "s-3"], [5, "s-4"], [6, "s-5"], [4, "s-6"]],
  );
  assert.deepEqual(headings, [
    { id: "s-0", level: 1, text: "1. Top" },
    { id: "s-1", level: 2, text: "Sub Heading" },
    { id: "s-2", level: 3, text: "Third code" },
  ]);
});

test("docTitle extracts first H1 skipping code blocks and falls back to filename", () => {
  assert.equal(
    docTitle("hybrid_season_plan.md", "```\n# Not a heading\n```\n# **Hybrid Plan**\n"),
    "Hybrid Plan",
  );
  assert.equal(
    docTitle("strength_integration.md", "## Only H2\n\nBody text."),
    "Strength integration",
  );
  assert.equal(docTitle("deload-rules.md", ""), "Deload rules");
});

test("nested bullet and ordered lists handle multi-space markers and wrapped continuations", () => {
  const md = [
    "*   **Rule 1:** Stay aerobic",
    "    across the whole first hour.",
    "  * Nested bullet",
    "    1) Deep ordered one",
    "    2) Deep ordered two",
    "*   **Rule 2:** Keep Z2 easy",
    "without drifting into Z3.",
  ].join("\n");
  const { blocks } = parseMarkdown(md);
  assert.equal(blocks.length, 1);
  assert.equal(blocks[0].kind, "list");
  assert.equal(blocks[0].ordered, false);
  assert.equal(blocks[0].items.length, 2);
  assert.equal(
    plainText(blocks[0].items[0].children),
    "Rule 1: Stay aerobic across the whole first hour.",
  );
  const subUl = blocks[0].items[0].nested[0];
  assert.equal(subUl.ordered, false);
  assert.equal(plainText(subUl.items[0].children), "Nested bullet");
  const subOl = subUl.items[0].nested[0];
  assert.equal(subOl.ordered, true);
  assert.deepEqual(subOl.items.map((it) => plainText(it.children)), [
    "Deep ordered one", "Deep ordered two",
  ]);
  assert.equal(
    plainText(blocks[0].items[1].children),
    "Rule 2: Keep Z2 easy without drifting into Z3.",
  );
});

test("GFM pipe tables parse headers, rows, and inline formatting", () => {
  const md = [
    "| Day | Session | Notes |",
    "| :---- | :---- | :---- |",
    "| **Mon** | **\\[Str\\]** Full Body | ≥80% 1RM \\+ 2–3 RIR |",
    "| Tue | Easy Z2 | `60–70%` FTP |",
  ].join("\n");
  const { blocks } = parseMarkdown(md);
  assert.equal(blocks.length, 1);
  assert.equal(blocks[0].kind, "table");
  assert.deepEqual(blocks[0].headers.map(plainText), ["Day", "Session", "Notes"]);
  assert.deepEqual(
    blocks[0].rows.map((row) => row.map(plainText)),
    [
      ["Mon", "[Str] Full Body", "≥80% 1RM + 2–3 RIR"],
      ["Tue", "Easy Z2", "60–70% FTP"],
    ],
  );
});

test("blockquotes, horizontal rules, and fenced code blocks parse cleanly", () => {
  const md = [
    "> **AUTHORITY: PRESCRIPTIVE.** Line one",
    "> line two.",
    ">",
    "> Second paragraph.",
    "",
    "---",
    "",
    "```",
    "A -> B",
    "```",
  ].join("\n");
  const { blocks } = parseMarkdown(md);
  assert.deepEqual(blocks.map((b) => b.kind), ["quote", "hr", "code"]);
  assert.deepEqual(blocks[0].paragraphs.map(plainText), [
    "AUTHORITY: PRESCRIPTIVE. Line one line two.",
    "Second paragraph.",
  ]);
  assert.equal(blocks[2].text, "A -> B");
});

test("inline formatting keeps snake_case, unescapes punctuation, and gates URLs", () => {
  const tokens = parseInline(
    "Set `strength_aim` to _build_ (not strength_aim_two), \\>48h, **bold**, *em*, "
    + "[good](https://example.com/a) and [bad](javascript:alert(1)) and [d](data:text/html,x)",
  );
  assert.equal(
    plainText(tokens),
    "Set strength_aim to build (not strength_aim_two), >48h, bold, em, "
    + "good and [bad](javascript:alert(1)) and [d](data:text/html,x)",
  );
  const links = tokens.filter((t) => t.kind === "link");
  assert.equal(links.length, 1);
  assert.equal(links[0].url, "https://example.com/a");
  const ems = tokens.filter((t) => t.kind === "em");
  assert.deepEqual(ems.map((t) => plainText(t.children)), ["build", "em"]);
});

test("raw HTML and LaTeX math render literally as text", () => {
  const md = "<script>alert(1)</script>\n\n$$\\text{A} \\longrightarrow \\text{B}$$";
  const { blocks } = parseMarkdown(md);
  assert.equal(blocks.length, 2);
  assert.equal(plainText(blocks[0].children), "<script>alert(1)</script>");
  assert.equal(plainText(blocks[1].children), "$$\\text{A} \\longrightarrow \\text{B}$$");
});

test("parses every sample document in science.samples/ without errors", () => {
  const root = path.join(REPO, "science.samples");
  const files = [];
  for (const dir of fs.readdirSync(root)) {
    const full = path.join(root, dir);
    if (!fs.statSync(full).isDirectory()) {
      continue;
    }
    for (const name of fs.readdirSync(full)) {
      if (name.endsWith(".md")) {
        files.push([name, fs.readFileSync(path.join(full, name), "utf8")]);
      }
    }
  }
  assert.ok(files.length >= 5);
  for (const [name, body] of files) {
    const { blocks, headings } = parseMarkdown(body);
    assert.ok(blocks.length > 0, `${name} should produce blocks`);
    assert.ok(docTitle(name, body).length > 0, `${name} should produce a title`);
    assert.ok(headings.length >= 1, `${name} should produce headings`);
  }
});
