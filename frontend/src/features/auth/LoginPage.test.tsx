import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, loggedOut, meFixture } from "../../test/fakeApi";
import { renderRoute } from "../../test/render";

afterEach(() => vi.unstubAllGlobals());

async function fill(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Email"), "senior@example.test");
  await user.type(screen.getByLabelText("Password"), "Synthetic-Pass-2024!");
  await user.click(screen.getByRole("button", { name: "Log in" }));
}

describe("LoginPage", () => {
  it("validates fields before calling the server", async () => {
    const { calls } = fakeApi({ "GET /auth/me/": loggedOut });
    const user = userEvent.setup();
    await renderRoute("/login");
    await user.click(await screen.findByRole("button", { name: "Log in" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/auth/login/")).toBe(false);
  });

  it("shows the server's error message", async () => {
    fakeApi({
      "GET /auth/me/": loggedOut,
      "POST /auth/login/": { status: 400, body: { detail: "x", code: "invalid_credentials", errors: {} } },
    });
    const user = userEvent.setup();
    await renderRoute("/login");
    await screen.findByRole("button", { name: "Log in" });
    await fill(user);
    expect(await screen.findByRole("alert")).toHaveTextContent("Email or password is incorrect.");
  });

  it("asks for the 2FA code when the server requires it, then logs in", async () => {
    let attempts = 0;
    const { calls } = fakeApi({
      "GET /auth/me/": loggedOut,
      "POST /auth/login/": () => {
        attempts += 1;
        return attempts === 1
          ? { status: 400, body: { detail: "x", code: "otp_required", errors: {} } }
          : { body: meFixture() };
      },
    });
    const user = userEvent.setup();
    await renderRoute("/login");
    await screen.findByRole("button", { name: "Log in" });
    await fill(user);
    const otp = await screen.findByLabelText("6-digit code");
    await user.type(otp, "123456");
    await user.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByRole("heading", { name: "Welcome, Senior Advocate" })).toBeInTheDocument();
    await waitFor(() => expect(calls.filter((c) => c.path === "/auth/login/").at(-1)?.body).toMatchObject({ otp_code: "123456" }));
  });
});

describe("protected pages", () => {
  it("redirect to login when logged out", async () => {
    fakeApi({ "GET /auth/me/": loggedOut });
    await renderRoute("/app/team");
    expect(await screen.findByRole("heading", { name: "Log in" })).toBeInTheDocument();
  });
});

describe("after login", () => {
  it("updates the header navigation immediately (regression)", async () => {
    fakeApi({ "GET /auth/me/": loggedOut, "POST /auth/login/": { body: meFixture() } });
    const user = userEvent.setup();
    await renderRoute("/login");
    await screen.findByRole("button", { name: "Log in" });
    await fill(user);
    const nav = await screen.findByRole("navigation", { name: "Main navigation" });
    expect(await within(nav).findByRole("link", { name: "Team" })).toBeInTheDocument();
    expect(within(nav).queryByRole("link", { name: "Sign up" })).not.toBeInTheDocument();
  });
});
