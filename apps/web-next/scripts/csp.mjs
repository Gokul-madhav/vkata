/** Writes the Content-Security-Policy for the built site: which places the pages may load from
 * and talk to. Runs in the Docker build (infra/docker/web-next.Dockerfile).
 *
 *   node scripts/csp.mjs <dist folder> <output file>
 *
 * The api address and the Firebase domain are known now. The voice and file-storage addresses
 * are known only on the server, so they stay as ${CSP_VOICE} and ${CSP_FILES}: nginx fills them
 * in when it starts. */
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

export function policy({ html, api, firebaseDomain = "" }) {
  const origin = new URL(api).origin;
  const inline = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(
    ([, code]) => `'sha256-${createHash("sha256").update(code).digest("base64")}'`,
  );
  const firebase = firebaseDomain
    ? {
        script: ["https://apis.google.com", "https://www.google.com", "https://www.gstatic.com"],
        connect: ["https://identitytoolkit.googleapis.com", "https://securetoken.googleapis.com", "https://www.google.com"],
        frame: [`https://${firebaseDomain}`, "https://www.google.com", "https://recaptcha.google.com"],
      }
    : { script: [], connect: [], frame: [] };
  const pay = "https://*.razorpay.com";
  return Object.entries({
    "default-src": ["'self'"],
    "base-uri": ["'self'"],
    "object-src": ["'none'"],
    "frame-ancestors": ["'none'"],
    "form-action": ["'self'"],
    "script-src": ["'self'", ...inline, "https://checkout.razorpay.com", ...firebase.script],
    // Inline styles: the payment and "I'm not a robot" windows need them.
    "style-src": ["'self'", "'unsafe-inline'"],
    "font-src": ["'self'", "data:"],
    "img-src": ["'self'", "data:", "blob:", origin, "${CSP_FILES}", pay, ...(firebaseDomain ? ["https://www.gstatic.com"] : [])],
    "media-src": ["'self'", "blob:", origin, "${CSP_FILES}"],
    "connect-src": ["'self'", origin, origin.replace(/^http/, "ws"), "${CSP_VOICE}", "${CSP_FILES}", pay, ...firebase.connect],
    "frame-src": [origin, pay, ...firebase.frame],
  })
    .map(([name, sources]) => `${name} ${sources.join(" ")}`)
    .join("; ");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [dist, out] = process.argv.slice(2);
  const csp = policy({
    html: readFileSync(join(dist, "index.html"), "utf8"),
    api: process.env.VITE_API_BASE_URL || "http://localhost:8000",
    firebaseDomain: process.env.VITE_FIREBASE_AUTH_DOMAIN,
  });
  writeFileSync(out, `add_header Content-Security-Policy "${csp}" always;\n`);
}
