/** Loading a screen's code file, safely.
 *
 * Every build gives the files new names. A tab opened before an update still asks for the old
 * names, and the import fails ("Failed to fetch dynamically imported module"). Reloading picks up
 * the new names, so we do that for the user, once. If it still fails, the error page shows. */

const RELOADED_KEY = "vakta-page-reloaded";

/** A screen's code could not be loaded, even after a reload. */
export class PageLoadError extends Error {
  constructor(cause: unknown) {
    super("The page could not be loaded", { cause });
    this.name = "PageLoadError";
  }
}

export interface PageLoadEnv {
  /** Does the web server answer? Reloading while it is down would show the browser's own error. */
  serverUp: () => Promise<boolean>;
  reload: () => void;
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

const browserEnv: PageLoadEnv = {
  // A few tries: the server is away for some seconds while an update is being installed.
  serverUp: async () => {
    for (let i = 0; i < 4; i++) {
      if (i > 0) await wait(1500);
      try {
        if ((await fetch("/", { cache: "no-store" })).ok) return true;
      } catch {
        // not reachable yet
      }
    }
    return false;
  },
  reload: () => window.location.reload(),
};

/** Remember the reload for this tab, so a file that is really missing can't cause a reload loop. */
function claimReload(): boolean {
  try {
    if (sessionStorage.getItem(RELOADED_KEY)) return false;
    sessionStorage.setItem(RELOADED_KEY, "1");
    return true;
  } catch {
    return false; // storage blocked: we could not stop a loop, so don't start one
  }
}

function clearReload(): void {
  try {
    sessionStorage.removeItem(RELOADED_KEY);
  } catch {
    // storage blocked
  }
}

export async function loadPage<T>(load: () => Promise<T>, env: PageLoadEnv = browserEnv): Promise<T> {
  try {
    const page = await load();
    clearReload();
    return page;
  } catch (cause) {
    if ((await env.serverUp()) && claimReload()) {
      env.reload();
      return new Promise<T>(() => undefined); // keep the loading view until the reload happens
    }
    throw new PageLoadError(cause);
  }
}
