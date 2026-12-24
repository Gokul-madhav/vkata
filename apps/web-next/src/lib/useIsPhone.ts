import { useSyncExternalStore } from "react";

const PHONE = "(max-width: 767px)";

export function useIsPhone() {
  return useSyncExternalStore(
    (changed) => {
      const q = window.matchMedia?.(PHONE);
      q?.addEventListener("change", changed);
      return () => q?.removeEventListener("change", changed);
    },
    () => window.matchMedia?.(PHONE)?.matches ?? false,
  );
}
