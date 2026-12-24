import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import * as authApi from "../api/auth";
import type { Me, Membership, RegisterInput } from "../api/auth";
import { firebaseSignOut } from "./firebase";
import { stashedInviteToken } from "./links";
import { onSessionEnded, refreshAccessToken, setAccessToken, setCurrentOrgId } from "../api/client";

const ORG_KEY = "vkata-org";

function readStoredOrg(): string | null {
  try {
    return localStorage.getItem(ORG_KEY);
  } catch {
    return null;
  }
}

/** Whether someone was signed in on this browser (a hint only: the session cookie decides). */
// eslint-disable-next-line react-refresh/only-export-components
export const signedInBefore = (): boolean => readStoredOrg() !== null;

function storeOrg(id: string | null): void {
  try {
    if (id) localStorage.setItem(ORG_KEY, id);
    else localStorage.removeItem(ORG_KEY);
  } catch {
    // storage blocked: the choice lasts for this tab only
  }
}

type Status = "loading" | "anonymous" | "authenticated";

interface AuthValue {
  status: Status;
  /** Why we could not find out who is signed in (no connection, or the server is down). */
  loadError: unknown;
  me: Me | null;
  /** The selected organization (null when the user belongs to none). */
  org: Membership | null;
  selectOrg: (organizationId: string) => void;
  login: (email: string, password: string) => Promise<void>;
  register: (input: RegisterInput) => Promise<void>;
  /** Firebase sign-in: swap its ID token for a Vakta session (new accounts send `extra`). */
  firebaseSignIn: (idToken: string, extra?: authApi.FirebaseSignUp) => Promise<void>;
  logout: () => Promise<void>;
  /** Re-read /auth/me, optionally switching to an org (after create / accept invite). */
  reload: (selectOrganizationId?: string) => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

function pickOrg(me: Me, preferred: string | null): Membership | null {
  return me.memberships.find((m) => m.organization_id === preferred) ?? me.memberships[0] ?? null;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<Status>("loading");
  const [loadError, setLoadError] = useState<unknown>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [orgId, setOrgId] = useState<string | null>(readStoredOrg);

  const org = useMemo(() => (me ? pickOrg(me, orgId) : null), [me, orgId]);
  // The API client sends X-Org-Id from here.
  setCurrentOrgId(org?.organization_id ?? null);

  const applyMe = useCallback((next: Me, preferred: string | null) => {
    const chosen = pickOrg(next, preferred);
    storeOrg(chosen?.organization_id ?? null);
    setOrgId(chosen?.organization_id ?? null);
    setMe(next);
    setLoadError(null);
    setStatus("authenticated");
  }, []);

  const signOutLocally = useCallback(() => {
    setAccessToken(null);
    setMe(null);
    setStatus("anonymous");
    queryClient.clear();
  }, [queryClient]);

  // On load: a valid refresh cookie means the user is still signed in.
  useEffect(() => {
    let cancelled = false;
    refreshAccessToken()
      .then(async (ok) => {
        if (!ok) {
          if (!cancelled) setStatus("anonymous");
          return;
        }
        const next = await authApi.getMe();
        if (!cancelled) applyMe(next, readStoredOrg());
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setLoadError(error);
        setStatus("anonymous");
      });
    return () => {
      cancelled = true;
    };
  }, [applyMe]);

  useEffect(() => onSessionEnded(signOutLocally), [signOutLocally]);

  const value = useMemo<AuthValue>(
    () => ({
      status,
      loadError,
      me,
      org,
      selectOrg: (id) => {
        storeOrg(id);
        setOrgId(id);
        setCurrentOrgId(id);
        queryClient.clear(); // every cached query belongs to the previous org
      },
      login: async (email, password) => {
        await authApi.login(email, password);
        applyMe(await authApi.getMe(), readStoredOrg());
      },
      register: async (input) => {
        await authApi.register(input);
        applyMe(await authApi.getMe(), null);
      },
      firebaseSignIn: async (idToken, extra) => {
        // An invited person joins that business: the api then asks for no business name.
        const invite = stashedInviteToken();
        await authApi.firebaseSignIn(idToken, invite ? { ...extra, invite_token: invite } : extra);
        applyMe(await authApi.getMe(), readStoredOrg());
      },
      logout: async () => {
        try {
          await authApi.logout();
          await firebaseSignOut().catch(() => undefined);
        } finally {
          signOutLocally();
        }
      },
      reload: async (selectOrganizationId) => {
        if (selectOrganizationId) queryClient.clear();
        applyMe(await authApi.getMe(), selectOrganizationId ?? orgId);
      },
    }),
    [status, loadError, me, org, orgId, applyMe, signOutLocally, queryClient],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
