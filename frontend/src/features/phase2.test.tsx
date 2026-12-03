import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";

afterEach(() => vi.unstubAllGlobals());

const dashboard = {
  period: { from: "2026-12-01", to: "2026-12-02" },
  counts: { total: 12, active: 8, pending: 2, disposed: 2, disposed_in_period: 1 },
  outcomes: { allowed: 1, dismissed: 0, settled: 1, withdrawn: 0, other: 0 },
  hearings_today: [{ hearing: "h1", hearing_date: "2026-12-02", purpose: "Arguments", is_recorded: false,
    case: { public_id: "c1", title: "Patil vs. Joshi", internal_ref: "C-2026-0001", court_case_number: "RCS 12/2025", court_name_en: "District and Sessions Court, Pune", court_name_mr: "जिल्हा व सत्र न्यायालय, पुणे" } }],
  hearings_next_7_days: [], overdue_diary: { count: 0, items: [] }, recent_activity: [],
  appointments_today: null,
  tasks_today: { due_today: 1, overdue: 0, items: [{ public_id: "t1", title: "File reply", deadline: "2026-12-02", priority: "high", status: "todo", assignee_name: "Junior A", case: null }] },
  pending_reviews: { count: 1, items: [{ public_id: "r1", kind: "action", action: "payment.create", title: "Kulkarni ledger", author_name: "Junior A", created_at: "2026-12-02T10:00:00Z" }] },
  finance: { received_in_period: "5000.00", outstanding: "100000.00", agreed_total: "120000.00" },
};
const common = { "GET /reference/courts/": { body: [] }, "GET /case-types/": { body: [] }, "GET /chambers/current/members/": { body: [] },
  "GET /notifications/unread-count/": { body: { unread: 2 } } };

describe("Dashboard", () => {
  it("shows numbers from the API, Indian money format and 'coming later' instead of fake zeros", async () => {
    fakeApi({ ...common, "GET /auth/me/": { body: meFixture() }, "GET /dashboard/": { body: dashboard } });
    await renderRoute("/app");
    expect(await screen.findByText("Total cases")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("₹1,00,000")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Patil vs. Joshi" })).toHaveAttribute("href", "/app/cases/c1");
    expect(screen.getAllByText("Coming in a later release.")).toHaveLength(1); // appointments only (Phase 6)
    expect(screen.getByRole("link", { name: "File reply" })).toBeInTheDocument();
    expect(screen.getByText("Waiting for your review (1)")).toBeInTheDocument();
    expect(screen.getByText(/Payment record · Junior A/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "2 unread notifications" })).toBeInTheDocument();
  });

  it("shows the setup page when the user has no chamber yet", async () => {
    fakeApi({ ...common, "GET /auth/me/": { body: meFixture({ membership: null }) } });
    await renderRoute("/app");
    expect(await screen.findByRole("link", { name: "Create your chamber" })).toBeInTheDocument();
  });
});

describe("Cases list", () => {
  it("sends filters to the server and shows an empty state", async () => {
    const { calls } = fakeApi({ ...common, "GET /auth/me/": { body: meFixture() }, "GET /tags/": { body: [] }, "GET /saved-filters/": { body: [] },
      "GET /cases/": { body: { count: 0, next: null, previous: null, results: [] } } });
    const user = userEvent.setup();
    await renderRoute("/app/cases");
    expect(await screen.findByText("No cases yet.")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Status"), "pending");
    await waitFor(() => expect(calls.some((c) => c.path === "/cases/" && c.query.includes("status=pending"))).toBe(true));
    expect(await screen.findByText("Nothing matches these filters.")).toBeInTheDocument();
  });
});

const caseDetail = {
  public_id: "c1", internal_ref: "C-2026-0001", title: "Patil vs. Joshi", court_case_number: "RCS 12/2025", cnr: "", court: null,
  court_other: "Civil Court, Baramati", case_type: 1, stage: 11, tags: [], source: "own_client",
  clients: [{ client: "cl1", name: "Ramesh Patil", role: "Plaintiff" }], billing_client: "cl1", opposite_party: "", opposite_advocate: "",
  filing_date: null, date_of_offence: null, status: "active", outcome: "", disposal_date: null, priority: "normal",
  next_hearing_date: "2099-01-10", remarks: "", assigned_members: [], created_at: "", updated_at: "",
};
const recorded = { public_id: "h1", case: { public_id: "c1", title: "", internal_ref: "" }, hearing_date: "2026-11-20", purpose: "Evidence",
  stage: null, stage_name_en: "", stage_name_mr: "", what_happened: "PW1 examined", order_outcome: "", next_date: "2099-01-10",
  next_purpose: "", is_recorded: true, has_order_copy: false, version: 1, updated_by_name: "Senior", updated_at: "" };
const upcoming = { ...recorded, public_id: "h2", hearing_date: "2099-01-10", what_happened: "", next_date: null, is_recorded: false };

describe("Case detail / hearing diary", () => {
  function setup(extra = {}) {
    return fakeApi({
      ...common, "GET /auth/me/": { body: meFixture() }, "GET /cases/c1/": { body: caseDetail },
      "GET /case-types/": { body: [{ id: 1, code: "civil-suit", name_en: "Civil suit", name_mr: "दिवाणी दावा", category: "civil", is_active: true, is_system: true, stages: [{ id: 11, order: 1, name_en: "Filing", name_mr: "दाखल" }] }] },
      "GET /cases/c1/hearings/": { body: [upcoming, recorded] }, "GET /cases/c1/notes/": { body: [] },
      "GET /cases/c1/timeline/": { body: { count: 0, next: null, previous: null, results: [] } }, ...extra,
    });
  }

  it("asks for a reason when editing a recorded hearing", async () => {
    const { calls } = setup({ "PATCH /hearings/h1/": { body: recorded } });
    const user = userEvent.setup();
    await renderRoute("/app/cases/c1");
    expect(await screen.findByText("PW1 examined")).toBeInTheDocument();
    expect(screen.getByText("Entered by advocate", { exact: false })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const reason = screen.getByLabelText("Reason for change");
    await user.type(reason, "Typo");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ change_reason: "Typo" }));
  });

  it("opens WhatsApp with the server-built date reminder (free click-to-send)", async () => {
    const link = "https://wa.me/919876543210?text=Hi";
    const { calls } = setup({ "POST /hearings/h2/client-message/": { body: { text: "नमस्कार Ramesh Patil, 10-01-2099", link, log_id: "l1" } } });
    const open = vi.spyOn(window, "open").mockImplementation(() => null);
    const user = userEvent.setup();
    await renderRoute("/app/cases/c1");
    await user.click(await screen.findByRole("button", { name: "Send date to client" }));
    await user.click(screen.getByRole("button", { name: "Open in WhatsApp" }));
    await waitFor(() => expect(open).toHaveBeenCalledWith(link, "_blank", "noopener"));
    expect(screen.getByText("नमस्कार Ramesh Patil, 10-01-2099")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ client: "cl1", channel: "whatsapp_link" });
    expect(within(screen.getByText("Saved in the case history.").parentElement!).getByRole("link", { name: "Open again" })).toHaveAttribute("href", link);
  });
});
