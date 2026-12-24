/** The menu frame and Home are separate files, so visitors of the public pages never download
 * them. For someone who was signed in last time they start loading at once, together with the
 * session check, so nothing waits in line. */
export const loadShell = () => import("./Shell");
export const loadHome = () => import("../pages/OverviewPage");

const PUBLIC = /^\/(welcome|about|contact|pricing|terms|privacy|refunds|delivery|login|register|forgot-password|reset-password|verify-email|invite)(\/|$)/;

/** `signedInBefore`: this browser remembers an organization (AuthProvider stores it). */
export function preload(pathname: string, signedInBefore: boolean): void {
  if (!signedInBefore || PUBLIC.test(pathname)) return;
  const ignore = () => undefined; // the page itself reports a failed download
  loadShell().catch(ignore);
  if (pathname === "/") loadHome().catch(ignore);
}
