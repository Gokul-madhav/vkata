/** IANA time zones the browser knows, India first. The server validates the choice too. */
function load(): string[] {
  try {
    const all = Intl.supportedValuesOf("timeZone");
    return ["Asia/Kolkata", ...all.filter((z) => z !== "Asia/Kolkata" && z !== "Asia/Calcutta")];
  } catch {
    return ["Asia/Kolkata", "UTC"];
  }
}

export const TIME_ZONES: string[] = load();
