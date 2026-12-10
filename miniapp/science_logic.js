// Pure Markdown parser for the Guidelines tab inside "Goals & plan" (DESIGN_science_page.md
// §3.2, §3.4). Zero dependencies and no DOM here, so `node --test` runs it directly.

const ESCAPABLE = new Set("\\`*_{}[]()#+-.!~><=|");
const HEADING_RE = /^(#{1,6})\s+(.+?)\s*#*\s*$/;
const HR_RE = /^\s*(?:---+|\*\*\*+|___+)\s*$/;
const FENCE_RE = /^\s*```/;
const QUOTE_RE = /^\s*>\s?(.*)$/;
const UL_RE = /^(\s*)[-*]\s+(.*)$/;
const OL_RE = /^(\s*)\d+[.)]\s+(.*)$/;
const TABLE_SEP_RE = /^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$/;
const SAFE_URL_RE = /^https?:\/\/\S+$/i;
const WORD_CHAR_RE = /[A-Za-z0-9_]/;

function pushText(tokens, text) {
  if (!text) {
    return;
  }
  const prev = tokens[tokens.length - 1];
  if (prev && prev.kind === "text") {
    prev.text += text;
    return;
  }
  tokens.push({ kind: "text", text });
}

function findUnescaped(text, needle, from) {
  for (let i = from; i <= text.length - needle.length; i += 1) {
    if (text[i] === "\\" && i + 1 < text.length && ESCAPABLE.has(text[i + 1])) {
      i += 1;
      continue;
    }
    if (text.startsWith(needle, i)) {
      return i;
    }
  }
  return -1;
}

function findItalicClose(text, marker, from) {
  for (let i = from; i < text.length; i += 1) {
    if (text[i] === "\\" && i + 1 < text.length && ESCAPABLE.has(text[i + 1])) {
      i += 1;
      continue;
    }
    if (text[i] !== marker) {
      continue;
    }
    if (marker === "*" && text[i + 1] === "*") {
      i += 1;
      continue;
    }
    if (marker === "_" && WORD_CHAR_RE.test(text[i + 1] || "")) {
      continue;
    }
    if (i > from && text[i - 1] !== " ") {
      return i;
    }
  }
  return -1;
}

function matchLink(text, from) {
  // `[label](url)` where only http(s) URLs become links (§3.4).
  const closeBracket = findUnescaped(text, "]", from + 1);
  if (closeBracket === -1 || text[closeBracket + 1] !== "(") {
    return null;
  }
  const closeParen = findUnescaped(text, ")", closeBracket + 2);
  if (closeParen === -1) {
    return null;
  }
  const label = text.slice(from + 1, closeBracket);
  const url = text.slice(closeBracket + 2, closeParen).trim();
  if (!label || !SAFE_URL_RE.test(url)) {
    return null;
  }
  return { label, url, end: closeParen + 1 };
}

export function parseInline(text) {
  const tokens = [];
  let i = 0;
  while (i < text.length) {
    const ch = text[i];
    if (ch === "\\" && i + 1 < text.length && ESCAPABLE.has(text[i + 1])) {
      pushText(tokens, text[i + 1]);
      i += 2;
      continue;
    }
    if (ch === "`") {
      const end = text.indexOf("`", i + 1);
      if (end > i + 1) {
        tokens.push({ kind: "code", text: text.slice(i + 1, end) });
        i = end + 1;
        continue;
      }
    }
    if (ch === "[") {
      const link = matchLink(text, i);
      if (link) {
        tokens.push({ kind: "link", url: link.url, children: parseInline(link.label) });
        i = link.end;
        continue;
      }
    }
    if (text.startsWith("**", i)) {
      const end = findUnescaped(text, "**", i + 2);
      if (end > i + 2) {
        tokens.push({ kind: "strong", children: parseInline(text.slice(i + 2, end)) });
        i = end + 2;
        continue;
      }
    }
    if (ch === "*" && text[i + 1] !== "*" && text[i + 1] !== " ") {
      const end = findItalicClose(text, "*", i + 1);
      if (end > i + 1) {
        tokens.push({ kind: "em", children: parseInline(text.slice(i + 1, end)) });
        i = end + 1;
        continue;
      }
    }
    if (ch === "_" && !WORD_CHAR_RE.test(text[i - 1] || "") && text[i + 1] !== " ") {
      const end = findItalicClose(text, "_", i + 1);
      if (end > i + 1) {
        tokens.push({ kind: "em", children: parseInline(text.slice(i + 1, end)) });
        i = end + 1;
        continue;
      }
    }
    pushText(tokens, ch);
    i += 1;
  }
  return tokens;
}

export function plainText(tokens) {
  return tokens.map((tok) => (tok.children ? plainText(tok.children) : tok.text)).join("");
}

function splitTableRow(line) {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) {
    trimmed = trimmed.slice(1);
  }
  if (trimmed.endsWith("|") && !trimmed.endsWith("\\|")) {
    trimmed = trimmed.slice(0, -1);
  }
  const cells = [];
  let current = "";
  for (let i = 0; i < trimmed.length; i += 1) {
    if (trimmed[i] === "\\" && trimmed[i + 1] === "|") {
      current += "\\|";
      i += 1;
      continue;
    }
    if (trimmed[i] === "|") {
      cells.push(current.trim());
      current = "";
      continue;
    }
    current += trimmed[i];
  }
  cells.push(current.trim());
  return cells;
}

function isTableStart(lines, i) {
  return i + 1 < lines.length
    && lines[i].includes("|")
    && TABLE_SEP_RE.test(lines[i + 1]);
}

function listMatch(line) {
  const ul = UL_RE.exec(line);
  if (ul) {
    return { ordered: false, indent: ul[1].length, text: ul[2] };
  }
  const ol = OL_RE.exec(line);
  if (ol) {
    return { ordered: true, indent: ol[1].length, text: ol[2] };
  }
  return null;
}

function isBlockStart(lines, i) {
  const line = lines[i];
  return FENCE_RE.test(line)
    || HEADING_RE.test(line)
    || HR_RE.test(line)
    || QUOTE_RE.test(line)
    || isTableStart(lines, i)
    || Boolean(listMatch(line));
}

function parseList(lines, start, baseIndent, ordered) {
  const items = [];
  let i = start;
  while (i < lines.length) {
    if (!lines[i].trim()) {
      break;
    }
    const match = listMatch(lines[i]);
    if (!match || match.indent !== baseIndent || match.ordered !== ordered) {
      break;
    }
    const textParts = [match.text.trim()];
    const nested = [];
    i += 1;
    while (i < lines.length && lines[i].trim()) {
      const nextList = listMatch(lines[i]);
      if (nextList) {
        if (nextList.indent > baseIndent) {
          const sub = parseList(lines, i, nextList.indent, nextList.ordered);
          nested.push(sub.block);
          i = sub.next;
          continue;
        }
        break;
      }
      if (isBlockStart(lines, i)) {
        break;
      }
      textParts.push(lines[i].trim());
      i += 1;
    }
    items.push({ children: parseInline(textParts.join(" ")), nested });
  }
  return { block: { kind: "list", ordered, items }, next: i };
}

export function parseMarkdown(text) {
  const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
  const blocks = [];
  const headings = [];
  let headingCount = 0;
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i += 1;
      continue;
    }
    if (FENCE_RE.test(line)) {
      const codeLines = [];
      i += 1;
      while (i < lines.length && !FENCE_RE.test(lines[i])) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) {
        i += 1;
      }
      blocks.push({ kind: "code", text: codeLines.join("\n") });
      continue;
    }
    const heading = HEADING_RE.exec(line);
    if (heading) {
      const level = heading[1].length;
      const children = parseInline(heading[2]);
      const id = `s-${headingCount}`;
      headingCount += 1;
      const plain = plainText(children).trim();
      if (level <= 3 && plain) {
        headings.push({ id, level, text: plain });
      }
      blocks.push({ kind: "heading", level, id, children });
      i += 1;
      continue;
    }
    if (HR_RE.test(line)) {
      blocks.push({ kind: "hr" });
      i += 1;
      continue;
    }
    if (QUOTE_RE.test(line)) {
      const paragraphs = [];
      let current = [];
      while (i < lines.length) {
        const quoted = QUOTE_RE.exec(lines[i]);
        if (!quoted) {
          break;
        }
        if (!quoted[1].trim()) {
          if (current.length) {
            paragraphs.push(parseInline(current.join(" ")));
            current = [];
          }
        } else {
          current.push(quoted[1].trim());
        }
        i += 1;
      }
      if (current.length) {
        paragraphs.push(parseInline(current.join(" ")));
      }
      blocks.push({ kind: "quote", paragraphs });
      continue;
    }
    if (isTableStart(lines, i)) {
      const headers = splitTableRow(lines[i]).map(parseInline);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        rows.push(splitTableRow(lines[i]).map(parseInline));
        i += 1;
      }
      blocks.push({ kind: "table", headers, rows });
      continue;
    }
    const list = listMatch(line);
    if (list) {
      const parsed = parseList(lines, i, list.indent, list.ordered);
      blocks.push(parsed.block);
      i = parsed.next;
      continue;
    }
    const parts = [line.trim()];
    i += 1;
    while (i < lines.length && lines[i].trim() && !isBlockStart(lines, i)) {
      parts.push(lines[i].trim());
      i += 1;
    }
    blocks.push({ kind: "paragraph", children: parseInline(parts.join(" ")) });
  }

  return { blocks, headings };
}

export function docTitle(name, body) {
  // First `#` heading with inline markup stripped, else the filename formatted (§3.2).
  const { headings } = parseMarkdown(body);
  const first = headings.find((h) => h.level === 1 && h.text);
  if (first) {
    return first.text;
  }
  const stem = String(name || "").replace(/\.md$/i, "").replace(/[_-]+/g, " ").trim();
  if (!stem) {
    return "Guidelines";
  }
  return stem[0].toUpperCase() + stem.slice(1);
}
