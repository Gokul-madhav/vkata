import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AgentConfig, Catalog, LanguageCode, VoiceDetail } from "../../api/agents";
import i18n from "../../i18n";
import { recommendedVoices, weakLanguages } from "../../lib/voiceFit";
import { VoiceLibrary } from "./VoiceLibrary";

const LANGS: LanguageCode[] = ["en-IN", "hi-IN", "te-IN", "ta-IN", "kn-IN", "ml-IN"];
const voice = (name: string, native: string, recommended_for: LanguageCode[]): VoiceDetail => ({
  name, native, recommended_for, style: "conversation", gender: "female", category: "conversation", made_for: [native],
});
const VOICES: Record<string, VoiceDetail> = {
  simran: voice("Simran", "en-IN", ["en-IN"]),
  ritu: voice("Ritu", "hi-IN", ["hi-IN"]),
  chaitra: voice("Chaitra", "kn-IN", ["kn-IN"]),
  kavitha: voice("Kavitha", "te-IN", ["te-IN", "ta-IN", "ml-IN"]),
  pooja: voice("Pooja", "te-IN", ["te-IN", "ta-IN", "ml-IN"]),
  ...Object.fromEntries(Array.from({ length: 40 }, (_, i) => [`v${i}`, voice(`Extra${i}`, "mr-IN", [])])),
};
const catalog = {
  voices: { m: Object.fromEntries(LANGS.map((l) => [l, Object.keys(VOICES)])) },
  voice_details: { m: VOICES },
} as unknown as Catalog;

let saved: AgentConfig["voices"] = {};
function Picker({ languages, voices }: { languages: LanguageCode[]; voices: AgentConfig["voices"] }) {
  const [config, setConfig] = useState({ languages, voices, providers: { tts: { provider: "sarvam", model: "m" } } } as AgentConfig);
  return (
    <VoiceLibrary
      config={config}
      catalog={catalog}
      set={(patch) => {
        saved = patch.voices ?? saved;
        setConfig((c) => ({ ...c, ...patch }));
      }}
    />
  );
}
const recommended = () => within(screen.getByRole("radiogroup", { name: "Recommended" }));
const all = (langs: LanguageCode[], id: string) => Object.fromEntries(langs.map((l) => [l, id]));

describe("voice picker", () => {
  beforeEach(() => {
    saved = {};
    localStorage.clear();
    void i18n.changeLanguage("en");
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(null, { status: 404 }))));
  });

  it("one language: recommends Kavitha and Pooja for Telugu, with no choice of mode", () => {
    render(<Picker languages={["te-IN"]} voices={{ "te-IN": "kavitha" }} />);
    expect(recommended().getAllByRole("radio")).toHaveLength(2);
    expect(recommended().getByRole("radio", { name: /Pooja/ })).toBeInTheDocument();
    expect(screen.queryByRole("radiogroup", { name: "How many voices" })).not.toBeInTheDocument();
    expect(screen.queryByText(/was not made for/)).not.toBeInTheDocument();
  });

  it("lets one voice speak all six languages, and says where it may have an accent", () => {
    render(<Picker languages={LANGS} voices={all(LANGS, "simran")} />);
    fireEvent.click(recommended().getByRole("radio", { name: /Pooja/ }));
    expect(saved).toEqual(all(LANGS, "pooja"));
    expect(screen.getByText("This voice was not made for Hindi, Kannada")).toBeInTheDocument();
  });

  it("offers a better single voice, or a separate voice for the weak language", () => {
    const langs: LanguageCode[] = ["en-IN", "te-IN"];
    const first = render(<Picker languages={langs} voices={all(langs, "simran")} />);
    expect(screen.getByText("This voice was not made for Telugu")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use Kavitha (conversation) for all languages" }));
    expect(saved).toEqual(all(langs, "kavitha"));
    expect(screen.queryByText(/was not made for/)).not.toBeInTheDocument();
    first.unmount();

    render(<Picker languages={langs} voices={all(langs, "simran")} />);
    fireEvent.click(screen.getByRole("button", { name: "Use a voice made for Telugu" }));
    expect(saved).toEqual({ "en-IN": "simran", "te-IN": "kavitha" });
    expect(screen.getByRole("radio", { name: /A voice for each language/ })).toBeChecked();
  });

  it("a voice for each language: the pick changes only the chosen language", () => {
    render(
      <Picker languages={["en-IN", "hi-IN", "te-IN"]} voices={{ "en-IN": "simran", "hi-IN": "ritu", "te-IN": "kavitha" }} />,
    );
    fireEvent.click(screen.getByRole("button", { name: /^Telugu/ }));
    fireEvent.click(recommended().getByRole("radio", { name: /Pooja/ }));
    expect(saved).toEqual({ "en-IN": "simran", "hi-IN": "ritu", "te-IN": "pooja" });
  });

  it("goes back to one voice, keeping the one that suits the languages best", () => {
    render(<Picker languages={["en-IN", "te-IN"]} voices={{ "en-IN": "simran", "te-IN": "kavitha" }} />);
    fireEvent.click(screen.getByRole("radio", { name: /One voice for all languages/ }));
    expect(saved).toEqual({ "en-IN": "kavitha", "te-IN": "kavitha" });
  });

  it("every combination of languages has a recommended voice, and its fix leaves the fewest accents", () => {
    for (let mask = 1; mask < 64; mask++) {
      const langs = LANGS.filter((_, i) => mask & (1 << i));
      const best = recommendedVoices(VOICES, langs);
      expect(best.length, langs.join()).toBeGreaterThan(0);
      const weakest = Math.min(...Object.values(VOICES).map((d) => weakLanguages(d, langs).length));
      expect(weakLanguages(VOICES[best[0] ?? ""] as VoiceDetail, langs).length, langs.join()).toBe(weakest);
    }
  });

  it("shows the long list a part at a time, and clears a search that finds nothing", () => {
    render(<Picker languages={["te-IN"]} voices={{ "te-IN": "kavitha" }} />);
    expect(screen.queryByText("Extra39")).not.toBeInTheDocument();
    const search = screen.getByRole("searchbox");
    fireEvent.change(search, { target: { value: "Extra39" } });
    expect(screen.getByText("Extra39")).toBeInTheDocument();
    fireEvent.change(search, { target: { value: "zzz" } });
    expect(screen.getByText(/No voice matches/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(screen.getByRole("button", { name: "Load more" })).toBeInTheDocument();
  });
});
