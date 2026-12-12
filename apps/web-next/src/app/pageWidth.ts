import { useEffect, useSyncExternalStore } from "react";

/** Pages are centred at a reading width. A page with a wide working area (the agent's voice
 * picker) asks the shell for the full window width while it is shown. */
let wide = false;
const listeners = new Set<() => void>();
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};
function setWide(on: boolean) {
  if (wide === on) return;
  wide = on;
  listeners.forEach((l) => l());
}

/** Read by the shell. */
export const useIsWidePage = () => useSyncExternalStore(subscribe, () => wide);

/** Call from a page: full width while `on`, back to normal when it is off or the page closes. */
export function useWidePage(on: boolean) {
  useEffect(() => {
    setWide(on);
    return () => setWide(false);
  }, [on]);
}
