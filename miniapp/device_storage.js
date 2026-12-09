// The phone's storage, which the gym page and the Progress page share (DESIGN_gym_logger.md §1,
// DESIGN_strength_progress.md §4.1): Telegram's own device storage when the app has it, the
// browser's otherwise. Both pages are the same bot's, so both read the same keys.
const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;

// Every key the pages save starts with this, so the browser's wipe takes only theirs.
export const PREFIX = "stamind-gym-";
// The Strength tab's grouping and open groups, which the gym page reads too (§4.1). The gym
// page's one-time wipe takes it with the rest (D18).
export const STRENGTH_VIEW = `${PREFIX}strength-view`;

function deviceStore() {
  // DeviceStorage arrived in Bot API 9.0; its methods answer through a (error, value) callback.
  // The object exists in every client, so the version is what says whether it works.
  const recent = tg && typeof tg.isVersionAtLeast === "function" && tg.isVersionAtLeast("9.0");
  if (!recent || !tg.DeviceStorage) {
    return null;
  }
  return {
    // A refused read rejects, so a caller can tell it from a key the phone does not hold.
    get: (key) => new Promise((resolve, reject) => {
      tg.DeviceStorage.getItem(key, (error, value) => {
        if (error) {
          reject(error);
          return;
        }
        resolve(value);
      });
    }),
    set: (key, value) => {
      try {
        tg.DeviceStorage.setItem(key, value, warnOnError("setItem"));
      } catch (problem) {
        console.warn("DeviceStorage.setItem failed", problem);
      }
    },
    remove: (key) => {
      try {
        tg.DeviceStorage.removeItem(key, warnOnError("removeItem"));
      } catch (problem) {
        console.warn("DeviceStorage.removeItem failed", problem);
      }
    },
    // Every key this bot saved on the phone, and only its pages save any.
    clear: () => new Promise((resolve) => {
      try {
        tg.DeviceStorage.clear((error) => {
          if (error) {
            console.warn("DeviceStorage.clear failed", error);
          }
          resolve();
        });
      } catch (problem) {
        console.warn("DeviceStorage.clear failed", problem);
        resolve();
      }
    }),
  };
}

// The callback of a DeviceStorage write: it says in the console when the phone refused the
// write, as it does once the bot's 5 MB are full (§1).
function warnOnError(method) {
  return (error) => {
    if (error) {
      console.warn(`DeviceStorage.${method} failed`, error);
    }
  };
}

const browserStore = {
  get: async (key) => window.localStorage.getItem(key),
  set: (key, value) => {
    try {
      window.localStorage.setItem(key, value);
    } catch (problem) {
      console.warn("localStorage.setItem failed", problem);
    }
  },
  remove: (key) => {
    try {
      window.localStorage.removeItem(key);
    } catch (problem) {
      console.warn("localStorage.removeItem failed", problem);
    }
  },
  // The pages' own keys only: the browser's storage is shared with other pages of the site.
  clear: () => {
    try {
      Object.keys(window.localStorage)
        .filter((key) => key.startsWith(PREFIX))
        .forEach((key) => window.localStorage.removeItem(key));
    } catch (problem) {
      console.warn("localStorage could not be cleared", problem);
    }
  },
};

export const store = deviceStore() || browserStore;

// The Strength tab's choices as saved, or null when the phone holds none or refuses the read.
export async function savedStrengthView() {
  try {
    return JSON.parse(await store.get(STRENGTH_VIEW));
  } catch (problem) {
    console.warn("the Strength tab's choices could not be read", problem);
    return null;
  }
}

export function keepStrengthView(view) {
  store.set(STRENGTH_VIEW, JSON.stringify(view));
}
