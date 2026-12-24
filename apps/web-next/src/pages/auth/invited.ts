import { useLocation } from "react-router";

/** The address an invitation was sent to, for the sign-in and sign-up forms it leads to. */
export function useInvitedEmail(): string {
  const state = useLocation().state as { email?: unknown } | null;
  return typeof state?.email === "string" ? state.email : "";
}
