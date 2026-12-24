import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Select } from "./Select";

const at = (top: number, left: number) =>
  vi.spyOn(HTMLButtonElement.prototype, "getBoundingClientRect").mockReturnValue({ top, left, width: 100, height: 32, bottom: top + 32, right: left + 100 } as DOMRect);
const panel = () => document.querySelector(".vk-select-panel") as HTMLElement;
afterEach(() => vi.restoreAllMocks());

function show() {
  render(
    <Select aria-label="Status" defaultValue="on">
      <option value="on">On</option>
      <option value="off">Off</option>
    </Select>,
  );
  fireEvent.click(screen.getByRole("combobox"));
}

describe("the list of a dropdown", () => {
  it("opens above its button near the bottom of the screen, not at the top of the page", () => {
    at(window.innerHeight - 40, 20);
    show();
    expect(panel().style.top).toBe("auto");
    expect(panel().style.bottom).toBe("44px");
  });

  it("stays inside the right edge of the screen", () => {
    at(100, window.innerWidth - 110);
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(300);
    show();
    expect(panel().style.left).toBe(`${window.innerWidth - 308}px`);
  });
});
