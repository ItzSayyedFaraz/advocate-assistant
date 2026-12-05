import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeApi, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";

const base = {
  "GET /notifications/unread-count/": { body: { unread: 0 } },
  "GET /site/config/": { body: { public_directory: false } },
};
const deletion = (o: Record<string, unknown> = {}) => ({
  pending: null, needs_code: false, confirm_word: "DELETE",
  requirements: { is_owner: true, chamber_export_ready: false, other_members: 2, is_platform_admin: false, grace_days: 30 },
  ...o,
});
const exp = (o: Record<string, unknown> = {}) => ({
  public_id: "e1", scope: "chamber", status: "done", size: 2 * 1024 * 1024, file_count: 3,
  created_at: "2031-03-01T10:00:00+05:30", finished_at: "2031-03-01T10:01:00+05:30",
  expires_at: "2031-03-08T10:01:00+05:30", download_url: "/api/v1/privacy/exports/e1/download/", ...o,
});

describe("Your data and account deletion", () => {
  it("an owner must export the chamber before the delete button works", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /auth/me/": { body: meFixture() },
      "GET /privacy/exports/": { body: { exports: [], can_export_chamber: true } },
      "GET /privacy/deletion/": { body: deletion() },
      "POST /privacy/exports/": { status: 201, body: exp({ status: "pending", download_url: null }) },
    });
    await renderRoute("/app/account");
    expect(await screen.findByText(/First export the whole chamber above/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete my account…" })).toBeDisabled();
    expect(screen.getByText(/2 other members lose access at once/)).toBeInTheDocument();
    expect(screen.getByText("No exports yet.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Export the whole chamber" }));
    expect(calls.find((c) => c.method === "POST" && c.path === "/privacy/exports/")?.body).toEqual({ scope: "chamber" });
  });

  it("shows a ready export and asks for password and DELETE before deleting", async () => {
    let asked = false;
    const { calls } = fakeApi({
      ...base,
      "GET /auth/me/": () => ({ body: meFixture(asked ? { deletion_due_at: "2031-04-01T02:15:00+05:30" } : {}) }),
      "GET /privacy/exports/": { body: { exports: [exp()], can_export_chamber: true } },
      "GET /privacy/deletion/": { body: deletion({ requirements: { ...deletion().requirements, chamber_export_ready: true } }) },
      "POST /privacy/deletion/": () => { asked = true; return { status: 201, body: deletion() }; },
    });
    await renderRoute("/app/account");
    const link = await screen.findByRole("link", { name: "Download (2.0 MB)" });
    expect(link).toHaveAttribute("href", "/api/v1/privacy/exports/e1/download/");

    await userEvent.click(screen.getByRole("button", { name: "Delete my account…" }));
    await userEvent.type(screen.getByLabelText("Your password"), "secret-pass");
    const submit = screen.getByRole("button", { name: "Delete my account" });
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Type DELETE to confirm"), "DELETE");
    await userEvent.click(submit);
    expect(calls.find((c) => c.method === "POST" && c.path === "/privacy/deletion/")?.body)
      .toEqual({ password: "secret-pass", code: "", confirm: "DELETE" });
    expect(await screen.findByRole("heading", { name: "Your account is waiting to be deleted" })).toBeInTheDocument();
  });

  it("a closing account sees only the closing page and can cancel", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /auth/me/": { body: meFixture({ deletion_due_at: "2031-04-01T02:15:00+05:30" }) },
      "GET /privacy/exports/": { body: { exports: [], can_export_chamber: false } },
      "POST /privacy/deletion/cancel/": { body: {} },
    });
    await renderRoute("/app/cases");
    expect(await screen.findByRole("heading", { name: "Your account is waiting to be deleted" })).toBeInTheDocument();
    expect(screen.getByText(/will be erased on/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Cases" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === "/cases/")).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Cancel deletion" }));
    expect(calls.some((c) => c.method === "POST" && c.path === "/privacy/deletion/cancel/")).toBe(true);
  });

  it("a junior of a closing chamber is told the chamber is closing", async () => {
    fakeApi({
      ...base,
      "GET /auth/me/": {
        body: meFixture({
          membership: { public_id: "m2", role: "junior", status: "active", permissions: {},
            chamber: { public_id: "c1", name: "Patil Chambers", closing_due_at: "2031-04-01T02:15:00+05:30" } },
        }),
      },
    });
    await renderRoute("/app");
    expect(await screen.findByText(/Patil Chambers is closing/)).toBeInTheDocument();
  });
});
