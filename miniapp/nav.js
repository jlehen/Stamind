// Shared page navigation for the five Mini App pages (DESIGN_page_navigation.md §3, §5):
// the bottom tab bar, Telegram's BackButton (←), link/tab addresses, read-only window state,
// place-saving before a link leaves, and Telegram startup settings. Pure helpers sit at the
// top so `node --test` can import this file without a DOM.
import { hashValue } from "./calendar_logic.js?v=dev";
import { element } from "./dom.js?v=dev";
import * as storage from "./storage.js?v=dev";

export const TABS = [
  { key: "calendar", label: "Calendar", icon: "🗓", page: "calendar.html" },
  { key: "plan", label: "Plan", icon: "🎯", page: "plan.html" },
  { key: "progress", label: "Progress", icon: "📈", page: "progress.html" },
  { key: "gym", label: "Gym", icon: "🏋️", page: "index.html" },
];

export function readContext(hash) {
  // Shared navigation state from the URL hash: storage params, the coming gym session (`gym=`
  // or the gym page's own `z=`), read-only window mark (`ro=1`) and link-opened mark (`bk=1`).
  const files = storage.storageFromHash(hash);
  const gym = hashValue(hash, "gym") || hashValue(hash, "z") || null;
  const ro = hashValue(hash, "ro") === "1";
  const bk = hashValue(hash, "bk") === "1";
  return { files, gym, ro, bk };
}

export function canSend(inTelegram, context) {
  // A window opened from an inline button (`ro=1`) cannot call `sendData` (§3.4).
  return Boolean(inTelegram && !(context && context.ro));
}

export function visibleTabs(context) {
  // The tab bar shows only where published; the Gym tab shows when a coming session is
  // carried and the window is not read-only (§3.1).
  if (!context || !context.files) {
    return [];
  }
  return TABS.filter((tab) => tab.key !== "gym" || (Boolean(context.gym) && !context.ro));
}

export function sharedTail(context, { back = false, readOnly = false, includeGym = true } = {}) {
  // Shared hash parameters copied onto links and tabs (§5).
  const parts = [];
  if (context && context.files) {
    parts.push(context.files.query);
  }
  const ro = Boolean((context && context.ro) || readOnly);
  if (includeGym && context && context.gym && !ro) {
    parts.push(`gym=${context.gym}`);
  }
  if (ro) {
    parts.push("ro=1");
  }
  if (back) {
    parts.push("bk=1");
  }
  return parts.join("&");
}

export function linkAddress(page, params, context, { readOnly = false } = {}) {
  // Address for an object link: page keys + shared params + `bk=1` (§5).
  const parts = [];
  for (const [key, value] of Object.entries(params || {})) {
    if (value !== null && value !== undefined && value !== "") {
      parts.push(`${key}=${encodeURIComponent(String(value))}`);
    }
  }
  const tail = sharedTail(context, { back: true, readOnly });
  if (tail) {
    parts.push(tail);
  }
  return `./${page}${parts.length ? `#${parts.join("&")}` : ""}`;
}

export function tabAddress(tabKey, context) {
  // Address for a bottom-tab tap: drops `bk=1` so switching tabs starts fresh (§3.2, §5).
  const tab = TABS.find((one) => one.key === tabKey);
  if (!tab) {
    return "./calendar.html";
  }
  if (tabKey === "gym") {
    const parts = [];
    if (context && context.gym) {
      parts.push(`z=${context.gym}`);
    }
    const tail = sharedTail(context, { back: false, includeGym: false });
    if (tail) {
      parts.push(tail);
    }
    return `./index.html${parts.length ? `#${parts.join("&")}` : ""}`;
  }
  const tail = sharedTail(context, { back: false });
  return `./${tab.page}${tail ? `#${tail}` : ""}`;
}

export function replacePlaceHash(currentHash, pageKeys, place) {
  // Replaces only `pageKeys` in `currentHash` with `place`, preserving `#c=`, shared params
  // and Telegram's raw `tgWebApp*` launch parameters verbatim (§3.5).
  const drop = new Set(pageKeys || []);
  const raw = (currentHash || "").replace(/^#/, "");
  const kept = raw
    ? raw.split("&").filter((seg) => seg && !drop.has(seg.split("=", 1)[0]))
    : [];
  const next = [];
  for (const [key, value] of Object.entries(place || {})) {
    if (value !== null && value !== undefined && value !== "") {
      next.push(`${key}=${encodeURIComponent(String(value))}`);
    }
  }
  const all = [...next, ...kept];
  return all.length ? `#${all.join("&")}` : "";
}

// ---------------------------------------------------------------------------------------
// Runtime wiring for a live page: Telegram settings, ←, back-cache reload and the tab bar.
// ---------------------------------------------------------------------------------------

function telegramHas(tg, version) {
  return Boolean(tg && typeof tg.isVersionAtLeast === "function" && tg.isVersionAtLeast(version));
}

export function linkRow(label, onClick, className = "link-row") {
  // Quiet secondary row button with a decorative trailing `›` (DESIGN_page_navigation.md §4).
  const btn = element("button", className);
  btn.type = "button";
  const chev = element("span", "list-chev", "›");
  chev.setAttribute("aria-hidden", "true");
  btn.append(element("span", "", label), chev);
  btn.addEventListener("click", onClick);
  return btn;
}

export function initNav({
  activeTab = null,
  isSheetOpen = () => false,
  closeSheet = () => {},
  getPlace = null,
  placeKeys = [],
} = {}) {
  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  const inTelegram = Boolean(tg && tg.platform && tg.platform !== "unknown");
  const context = readContext(window.location.hash);
  const sendAllowed = canSend(inTelegram, context);

  if (tg) {
    tg.ready();
    tg.expand();
    if (telegramHas(tg, "7.7") && typeof tg.disableVerticalSwipes === "function") {
      tg.disableVerticalSwipes();
    }
  }
  if (inTelegram && tg.MainButton && typeof tg.MainButton.hide === "function") {
    tg.MainButton.hide();
  }

  // A page restored from the back cache reloads itself so Telegram's cached ← and bottom
  // button state cannot linger from the page just left (§3.5).
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
      window.location.reload();
    }
  });

  let leaving = false;

  function syncBack() {
    if (!inTelegram || !tg.BackButton) {
      return;
    }
    if (isSheetOpen() || context.bk) {
      tg.BackButton.show();
    } else {
      tg.BackButton.hide();
    }
  }

  function onBack() {
    if (leaving) {
      return;
    }
    if (isSheetOpen()) {
      closeSheet();
      syncBack();
      return;
    }
    if (context.bk) {
      leaving = true;
      window.history.back();
    }
  }

  if (inTelegram && tg.BackButton && typeof tg.BackButton.onClick === "function") {
    tg.BackButton.onClick(onBack);
  }
  syncBack();

  // Bottom tab bar (§3.1): shown on the four main pages when published.
  const bar = document.getElementById("tab-bar");
  const tabs = bar ? visibleTabs(context) : [];
  if (bar && tabs.length) {
    bar.replaceChildren();
    for (const tab of tabs) {
      const btn = element("button", "tab-btn");
      btn.type = "button";
      btn.dataset.tab = tab.key;
      if (tab.key === activeTab) {
        btn.setAttribute("aria-current", "page");
      }
      btn.append(
        element("span", "tab-icon", tab.icon),
        element("span", "tab-label", tab.label),
      );
      btn.addEventListener("click", () => {
        if (tab.key === activeTab) {
          return;
        }
        const next = tabAddress(tab.key, context);
        const samePage = new URL(next, window.location.href).pathname === window.location.pathname;
        window.location.replace(next);
        // Switching from another session on index.html to the live Gym tab changes only the hash.
        if (samePage) {
          window.location.reload();
        }
      });
      bar.append(btn);
    }
    bar.hidden = false;
    document.body.classList.add("has-tab-bar");
  }

  function savePlace(extra = null) {
    if (!placeKeys.length) {
      return;
    }
    const place = { ...(getPlace ? getPlace() : {}), ...(extra || {}) };
    const nextHash = replacePlaceHash(window.location.hash, placeKeys, place);
    const url = nextHash || (window.location.pathname + window.location.search);
    window.history.replaceState(null, "", url);
  }

  function openLink(targetPage, params = {}, options = {}) {
    savePlace(options.place);
    window.location.href = linkAddress(targetPage, params, context, options);
  }

  let closingConfirm = null;

  function setClosingConfirmation(on) {
    const want = Boolean(on);
    if (want === closingConfirm) {
      return;
    }
    closingConfirm = want;
    if (!inTelegram || !telegramHas(tg, "6.2")) {
      return;
    }
    if (want && typeof tg.enableClosingConfirmation === "function") {
      tg.enableClosingConfirmation();
    } else if (!want && typeof tg.disableClosingConfirmation === "function") {
      tg.disableClosingConfirmation();
    }
  }

  return {
    tg,
    inTelegram,
    context,
    files: context.files,
    canSend: sendAllowed,
    syncBack,
    openLink,
    setClosingConfirmation,
  };
}
