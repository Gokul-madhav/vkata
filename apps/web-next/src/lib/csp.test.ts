import { describe, expect, it } from "vitest";

// @ts-expect-error a plain build script without types
import { policy } from "../../scripts/csp.mjs";

const html = "<html><script>let a = 1;</script></html>";
const rule = (csp: string, name: string) => csp.split("; ").find((r) => r.startsWith(`${name} `)) ?? "";

describe("content security policy", () => {
  it("lets the pages reach the api, its live updates, the voice server and stored recordings", () => {
    const csp = policy({ html, api: "https://api.example.com/", firebaseDomain: "x.firebaseapp.com" }) as string;
    expect(rule(csp, "connect-src")).toContain("https://api.example.com wss://api.example.com ${CSP_VOICE} ${CSP_FILES}");
    expect(rule(csp, "media-src")).toContain("${CSP_FILES}");
    expect(rule(csp, "frame-src")).toContain("https://x.firebaseapp.com");
  });

  it("allows only our own scripts: no unsafe-inline, no eval", () => {
    const csp = policy({ html, api: "http://localhost:8000" }) as string;
    const scripts = rule(csp, "script-src");
    expect(scripts).toMatch(/'sha256-[^']+'/);
    expect(scripts).not.toMatch(/unsafe|blob:|google/);
    expect(rule(csp, "frame-ancestors")).toBe("frame-ancestors 'none'");
  });
});
