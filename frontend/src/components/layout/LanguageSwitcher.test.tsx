import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderRoute } from "../../test/render";

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {}))); // health stays loading
});

describe("LanguageSwitcher", () => {
  it("switches the interface to Marathi and remembers the choice", async () => {
    const user = userEvent.setup();
    await renderRoute("/");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Welcome to Advocate Assistant");

    await user.click(screen.getByRole("button", { name: "मराठी" }));

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("ॲडव्होकेट असिस्टंटमध्ये आपले स्वागत आहे");
    expect(document.documentElement.lang).toBe("mr");
    expect(window.localStorage.getItem("aa.language")).toBe("mr");
    expect(screen.getByRole("button", { name: "मराठी" })).toHaveAttribute("aria-pressed", "true");
  });
});
