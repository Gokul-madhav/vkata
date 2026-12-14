/** Firebase Authentication for web-next. Firebase signs the person in (Google, phone code,
 * email link, email + password); then the API swaps Firebase's ID token for a Vakta session
 * (POST /api/v1/auth/firebase). Turned on by the VITE_FIREBASE_* build settings; without them
 * the app keeps Vakta's own email + password login.
 *
 * The SDK is loaded only when a sign-in screen needs it, so the app itself stays small. */
import type { Auth, ConfirmationResult, User } from "firebase/auth";

const config = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY as string | undefined,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN as string | undefined,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID as string | undefined,
  appId: import.meta.env.VITE_FIREBASE_APP_ID as string | undefined,
};

export const firebaseOn = Boolean(config.apiKey && config.authDomain && config.projectId && config.appId);

const EMAIL_KEY = "vkata-email-link";
let authPromise: Promise<Auth> | null = null;

async function auth(): Promise<Auth> {
  authPromise ??= (async () => {
    const [{ initializeApp }, { getAuth }] = await Promise.all([import("firebase/app"), import("firebase/auth")]);
    const a = getAuth(initializeApp(config));
    a.useDeviceLanguage();
    return a;
  })();
  return authPromise;
}

const lib = () => import("firebase/auth");

/** A fresh ID token for the signed-in Firebase user (for the API). */
export async function idToken(user?: User): Promise<string> {
  const u = user ?? (await auth()).currentUser;
  if (!u) throw new Error("Sign-in expired. Please sign in again.");
  return u.getIdToken(true);
}

export async function signInGoogle(): Promise<User> {
  const [a, { GoogleAuthProvider, signInWithPopup }] = await Promise.all([auth(), lib()]);
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: "select_account" });
  return (await signInWithPopup(a, provider)).user;
}

export async function signInPassword(email: string, password: string): Promise<User> {
  const [a, { signInWithEmailAndPassword }] = await Promise.all([auth(), lib()]);
  return (await signInWithEmailAndPassword(a, email, password)).user;
}

/** New email + password account in Firebase. */
export async function signUpPassword(email: string, password: string): Promise<User> {
  const [a, { createUserWithEmailAndPassword }] = await Promise.all([auth(), lib()]);
  // Vakta sends its own "confirm your email" mail once the account exists.
  return (await createUserWithEmailAndPassword(a, email, password)).user;
}

/** Re-send the confirm link to the signed-in Firebase user (email + password sign-up). */
export async function resendFirebaseVerification(): Promise<void> {
  const [a, { sendEmailVerification }] = await Promise.all([auth(), lib()]);
  if (a.currentUser) await sendEmailVerification(a.currentUser, { url: `${window.location.origin}/login` });
}

export async function sendResetEmail(email: string): Promise<void> {
  const [a, { sendPasswordResetEmail }] = await Promise.all([auth(), lib()]);
  await sendPasswordResetEmail(a, email, { url: `${window.location.origin}/login` });
}

export async function sendEmailLink(email: string, next: string | null): Promise<void> {
  const [a, { sendSignInLinkToEmail }] = await Promise.all([auth(), lib()]);
  const url = new URL("/login/email-link", window.location.origin);
  if (next) url.searchParams.set("next", next);
  await sendSignInLinkToEmail(a, email, { url: url.toString(), handleCodeInApp: true });
  localStorage.setItem(EMAIL_KEY, email);
}

/** On the page the email link opens. `email` is needed when the link is opened on another device. */
export async function finishEmailLink(href: string, email?: string): Promise<User | "need_email" | "not_a_link"> {
  const [a, { isSignInWithEmailLink, signInWithEmailLink }] = await Promise.all([auth(), lib()]);
  if (!isSignInWithEmailLink(a, href)) return "not_a_link";
  const address = email || localStorage.getItem(EMAIL_KEY);
  if (!address) return "need_email";
  const user = (await signInWithEmailLink(a, address, href)).user;
  localStorage.removeItem(EMAIL_KEY);
  return user;
}

/** Sends the SMS code. `container` is an empty element for Firebase's invisible reCAPTCHA. */
export async function sendPhoneCode(phone: string, container: HTMLElement): Promise<ConfirmationResult> {
  const [a, { RecaptchaVerifier, signInWithPhoneNumber }] = await Promise.all([auth(), lib()]);
  const verifier = new RecaptchaVerifier(a, container, { size: "invisible" });
  try {
    return await signInWithPhoneNumber(a, phone, verifier);
  } catch (e) {
    verifier.clear();
    throw e;
  }
}

export async function firebaseSignOut(): Promise<void> {
  if (!firebaseOn || !authPromise) return;
  const [a, { signOut }] = await Promise.all([auth(), lib()]);
  await signOut(a);
}

/** Firebase error codes in plain words. */
export function firebaseMessage(err: unknown): string | null {
  const code = (err as { code?: unknown } | null)?.code;
  if (typeof code !== "string" || !code.startsWith("auth/")) return null;
  const words: Record<string, string> = {
    "auth/invalid-credential": "Email or password is incorrect. Had a Vakta password before? Use “Email me a sign-in link” once.",
    "auth/wrong-password": "Email or password is incorrect.",
    "auth/user-not-found": "Email or password is incorrect.",
    "auth/email-already-in-use": "An account with this email already exists. Sign in instead.",
    "auth/weak-password": "Choose a longer password (at least 8 characters).",
    "auth/invalid-email": "That email address doesn't look right.",
    "auth/popup-closed-by-user": "The Google window was closed before signing in.",
    "auth/cancelled-popup-request": "The Google window was closed before signing in.",
    "auth/popup-blocked": "Your browser blocked the Google window. Allow pop-ups for this site and try again.",
    "auth/invalid-phone-number": "Enter the mobile number with the country code, like +91 98123 45678.",
    "auth/invalid-verification-code": "That code is not right. Check the SMS and try again.",
    "auth/code-expired": "The code expired. Send a new one.",
    "auth/too-many-requests": "Too many tries. Wait a few minutes and try again.",
    "auth/quota-exceeded": "SMS sign-in is busy right now. Try another way to sign in.",
    "auth/invalid-action-code": "This link was already used or has expired. Ask for a new one.",
    "auth/expired-action-code": "This link has expired. Ask for a new one.",
    "auth/network-request-failed": "No connection. Check your internet and try again.",
    "auth/unauthorized-domain": "This website address is not allowed in Firebase yet (Authentication → Settings → Authorized domains).",
    "auth/operation-not-allowed": "This sign-in method is switched off in Firebase.",
  };
  return words[code] ?? "Sign-in didn't work. Please try again.";
}
