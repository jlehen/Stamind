// Shared browser Markdown DOM renderer (DESIGN_plan_markdown.md §4.2): builds DOM nodes
// strictly with createElement, createTextNode, and textContent (never innerHTML), using the
// pure parser in `science_logic.js`. "?v=dev" becomes the commit at deploy.
import { parseMarkdown } from "./science_logic.js?v=dev";

const tg = typeof window !== "undefined" && window.Telegram && window.Telegram.WebApp
  ? window.Telegram.WebApp : null;
// `telegram-web-app.js` loads in a plain browser too, and there it reports platform "unknown".
const openExternal = (
  tg && tg.platform && tg.platform !== "unknown" && typeof tg.openLink === "function"
) ? (url) => tg.openLink(url) : null;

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
      if (openExternal) {
        a.addEventListener("click", (event) => {
          event.preventDefault();
          openExternal(tok.url);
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

function renderBlock(block, headingIds) {
  if (block.kind === "heading") {
    const h = element(`h${block.level}`, "md-h");
    if (headingIds) {
      h.id = block.id;
    }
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

export function appendMarkdownBlocks(parent, blocks, { headingIds = false } = {}) {
  for (const block of blocks) {
    parent.append(renderBlock(block, headingIds));
  }
}

export function renderMarkdownInto(parent, text, { headingIds = false } = {}) {
  parent.replaceChildren();
  const { blocks } = parseMarkdown(text || "");
  appendMarkdownBlocks(parent, blocks, { headingIds });
}

export function renderMarkdown(text, { className = "md", headingIds = false } = {}) {
  const box = element("div", className);
  renderMarkdownInto(box, text, { headingIds });
  return box;
}
