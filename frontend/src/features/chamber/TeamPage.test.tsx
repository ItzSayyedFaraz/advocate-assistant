import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, meFixture } from "../../test/fakeApi";
import { renderRoute } from "../../test/render";

afterEach(() => vi.unstubAllGlobals());

const catalog = [
  { code: "fees.view", description: "See fees ledger", junior_default: false, staff_default: true },
  { code: "cases.create", description: "Create cases", junior_default: true, staff_default: false },
];
const members = [
  { public_id: "m1", full_name: "Senior Advocate", email: "senior@example.test", role: "owner", status: "active", permissions: {}, created_at: "2026-01-01T00:00:00Z" },
  { public_id: "m2", full_name: "Junior One", email: "junior@example.test", role: "junior", status: "active", permissions: { "fees.view": false, "cases.create": true }, created_at: "2026-01-01T00:00:00Z" },
];

describe("TeamPage", () => {
  it("lets the owner invite with role-based default permissions", async () => {
    const { calls } = fakeApi({
      "GET /auth/me/": { body: meFixture() },
      "GET /chambers/current/members/": { body: members },
      "GET /chambers/permission-catalog/": { body: catalog },
      "GET /chambers/current/invites/": { body: [] },
      "POST /chambers/current/invites/": { status: 201, body: {} },
    });
    const user = userEvent.setup();
    await renderRoute("/app/team");
    expect(await screen.findByText("Junior One")).toBeInTheDocument();
    expect(await screen.findByText("No pending invitations.")).toBeInTheDocument();

    const form = screen.getByRole("heading", { name: "Invite a junior or staff member" }).closest("section")!;
    await user.type(within(form).getByLabelText("Email"), "new@example.test");
    await user.selectOptions(within(form).getByLabelText("Role"), "staff");
    expect(within(form).getByLabelText("See fees ledger")).toBeChecked(); // staff default
    await user.click(within(form).getByRole("button", { name: "Send invitation" }));
    expect(await screen.findByText("Invitation sent.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      email: "new@example.test", full_name: "", role: "staff", permissions: { "fees.view": true, "cases.create": false },
    });
  });

  it("does not show management controls to juniors", async () => {
    fakeApi({
      "GET /auth/me/": { body: meFixture({ account_type: "junior", membership: { ...meFixture().membership, role: "junior" } }) },
      "GET /chambers/current/members/": { body: members },
      "GET /chambers/permission-catalog/": { body: catalog },
    });
    await renderRoute("/app/team");
    expect(await screen.findByText("Junior One")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Suspend" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Invite a junior or staff member" })).not.toBeInTheDocument();
  });

  it("shows an error state when members cannot load", async () => {
    fakeApi({
      "GET /auth/me/": { body: meFixture() },
      "GET /chambers/current/members/": { status: 500, body: { detail: "boom", code: "error", errors: {} } },
      "GET /chambers/permission-catalog/": { body: catalog },
      "GET /chambers/current/invites/": { body: [] },
    });
    await renderRoute("/app/team");
    expect(await screen.findByText("Something went wrong on the server. Please try again.")).toBeInTheDocument();
  });
});
