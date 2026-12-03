import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "../i18n";
import { dismissApprovalNotice } from "../lib/approvals";
import { fakeApi, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";
import { DiffView } from "./documents/DocParts";

afterEach(() => {
  vi.unstubAllGlobals();
  dismissApprovalNotice();
});

const common = {
  "GET /notifications/unread-count/": { body: { unread: 0 } },
  "GET /chambers/current/members/": { body: [] },
};
const junior = meFixture({
  public_id: "u2", full_name: "Junior A", account_type: "junior",
  membership: { public_id: "m2", role: "junior", status: "active", permissions: { "hearings.record": true }, chamber: { public_id: "c1", name: "Patil Chambers" } },
});

const task = (over: Record<string, unknown>) => ({
  public_id: "t1", title: "Draft written statement", description: "", case: null,
  assignee: { public_id: "m2", full_name: "Junior A", role: "junior" }, deadline: "2026-12-05", priority: "high",
  status: "todo", requires_review: true, completed_at: null, created_at: "", updated_at: "", created_by_name: "Senior", is_overdue: false,
  ...over,
});

describe("Activity board", () => {
  it("groups tasks into the six columns and never offers a review state as a hand move", async () => {
    fakeApi({
      ...common,
      "GET /auth/me/": { body: junior },
      "GET /tasks/": { body: [task({}), task({ public_id: "t2", title: "Collect documents", status: "submitted" }), task({ public_id: "t3", title: "Old item", status: "done" })] },
    });
    await renderRoute("/app/tasks");
    const todo = await screen.findByRole("region", { name: "To do" });
    expect(within(todo).getByRole("link", { name: "Draft written statement" })).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Submitted for review" })).getByText("Collect documents")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Done" })).getByText("Old item")).toBeInTheDocument();
    const select = within(todo).getByRole("combobox", { name: "Move to…" });
    const options = within(select).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["Move to…", "In progress"]); // no "Done" (needs review), no "Approved"
    // a submitted task has no move control at all
    expect(within(screen.getByRole("region", { name: "Submitted for review" })).queryByRole("combobox")).toBeNull();
  });
});

describe("Review page", () => {
  const review = {
    public_id: "r1", kind: "merge", status: "open", action: "", title: "Written statement", note: "Ready",
    author_name: "Junior A", decided_by_name: "", case: { public_id: "c1", title: "Patil vs. Joshi" }, task: null, summary: {},
    created_at: "2026-12-02T10:00:00Z", updated_at: "", decided_at: null, decisions: [], comments: [],
    result: {}, record: { public_id: "rec1", title: "Written statement" }, copy: "cp1", is_behind: false,
    rows: [{ block_id: "p1", status: "changed", left: [{ op: "equal", text: "श्री. रमेश " }, { op: "delete", text: "दावा" }], right: [{ op: "equal", text: "श्री. रमेश " }, { op: "insert", text: "क्षमा याचिका" }] }],
  };

  it("lets a reviewer approve & merge and sends the decision", async () => {
    const { calls } = fakeApi({
      ...common,
      "GET /auth/me/": { body: meFixture() },
      "GET /reviews/r1/": { body: { ...review, can_decide: true, is_author: false } },
      "POST /reviews/r1/decide/": { body: { ...review, status: "approved" } },
    });
    await renderRoute("/app/reviews/r1");
    expect(await screen.findByText("क्षमा याचिका")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approve & merge" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/reviews/r1/decide/")).toBe(true));
    expect(calls.find((c) => c.path === "/reviews/r1/decide/")?.body).toEqual({ decision: "approve", reason: "" });
  });

  it("never shows decision buttons to the author", async () => {
    fakeApi({
      ...common,
      "GET /auth/me/": { body: junior },
      "GET /reviews/r1/": { body: { ...review, can_decide: false, is_author: true } },
    });
    await renderRoute("/app/reviews/r1");
    expect(await screen.findByText("You submitted this. Someone else must review it.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve & merge" })).toBeNull();
    expect(screen.getByRole("button", { name: "Withdraw" })).toBeInTheDocument();
  });
});

describe("Approval rules in action", () => {
  it("shows 'sent for approval' when a junior records a hearing outcome", async () => {
    const caseDetail = {
      public_id: "c1", internal_ref: "C-2026-0001", title: "Patil vs. Joshi", court_case_number: "", cnr: "", court: null, court_other: "",
      case_type: 1, stage: null, status: "active", outcome: "", disposal_date: null, priority: "normal", source: "own_client",
      next_hearing_date: null, filing_date: null, date_of_offence: null, opposite_party: "", opposite_advocate: "", remarks: "",
      tags: [], clients: [], billing_client: null, assigned_members: [], fee_agreed: null, balance: null, created_at: "", updated_at: "",
    };
    const { calls } = fakeApi({
      ...common,
      "GET /auth/me/": { body: junior },
      "GET /reference/courts/": { body: [] },
      "GET /case-types/": { body: [{ id: 1, code: "civil-suit", name_en: "Civil suit", name_mr: "दिवाणी दावा", is_system: true, stages: [] }] },
      "GET /cases/c1/": { body: caseDetail },
      "GET /cases/c1/hearings/": { body: [] },
      "GET /cases/c1/notes/": { body: [] },
      "GET /cases/c1/timeline/": { body: { count: 0, next: null, previous: null, results: [] } },
      "GET /cases/c1/records/": { body: [] },
      "GET /tasks/": { body: [] },
      "POST /cases/c1/hearings/": { status: 202, body: { approval_required: true, review: { public_id: "rv9" } } },
    });
    await renderRoute("/app/cases/c1");
    await userEvent.click(await screen.findByRole("button", { name: "Add hearing date" }));
    await userEvent.type(screen.getByLabelText("Hearing date"), "2026-11-20");
    await userEvent.type(screen.getByLabelText("What happened"), "Adjourned");
    await userEvent.click(screen.getByRole("button", { name: /^Save$/ }));
    expect(await screen.findByText(/Sent to the senior advocate for approval/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View request" })).toHaveAttribute("href", "/app/reviews/rv9");
    expect(calls.some((c) => c.method === "POST" && c.path === "/cases/c1/hearings/")).toBe(true);
  });
});

describe("Side-by-side diff", () => {
  it("marks inserted and deleted Marathi words without splitting letters", async () => {
    await i18n.changeLanguage("en");
    render(<DiffView rows={[{ block_id: "p1", status: "changed", left: [{ op: "equal", text: "श्री. " }, { op: "delete", text: "ज्ञापन" }], right: [{ op: "equal", text: "श्री. " }, { op: "insert", text: "क्षमा" }] }]} />);
    expect(screen.getByText("ज्ञापन").tagName).toBe("DEL");
    expect(screen.getByText("क्षमा").tagName).toBe("INS");
    expect(screen.getByText("Changed")).toBeInTheDocument();
  });
});
