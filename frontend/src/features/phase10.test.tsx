import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { fakeApi, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";

const base = {
  "GET /notifications/unread-count/": { body: { unread: 0 } },
  "GET /site/config/": { body: { public_directory: false } },
  "GET /auth/me/": { body: meFixture() },
};
const limits = { active_cases: 20, juniors: 0, storage_mb: 500, ai_queries_month: 20, ocr_pages_month: 50 };
const plan = (code: string, o: Record<string, unknown> = {}) => ({
  code, kind: "base", name_en: code === "free" ? "Free" : `${code[0]?.toUpperCase()}${code.slice(1)}`, name_mr: code,
  description_en: `${code} plan`, description_mr: code, price_monthly: code === "free" ? "0.00" : "499.00",
  price_yearly: code === "free" ? "0.00" : "4990.00", gst_rate: "18.00", limits, is_free: code === "free", ...o,
});
const plans = [plan("free"), plan("solo", { limits: { ...limits, active_cases: 200, juniors: 1 } }),
  plan("ai_addon", { kind: "addon", name_en: "AI add-on", limits: { ai_queries_month: 500, ocr_pages_month: 1000 } })];
const overview = (o: Record<string, unknown> = {}) => ({
  plans, base: null, addon: null, pending: [], limits, enforced: true, provider: "simulated", can_manage: true,
  usage: { active_cases: 20, juniors: 0, storage_mb: 12, ai_queries_month: 3, ocr_pages_month: 0 },
  billing: null, states: ["Karnataka", "Maharashtra"], ...o,
});
const sub = (o: Record<string, unknown> = {}) => ({
  public_id: "s1", plan: plans[1], kind: "base", period: "monthly", status: "created", provider: "simulated",
  provider_subscription_id: "sim_sub_1", checkout_url: "/app/subscription/checkout/s1", starts_at: null,
  current_period_start: null, current_period_end: null, cancel_at_period_end: false, created_at: "2031-03-01T10:00:00+05:30", ...o,
});
const invoices = { invoices: [], payments: [] };

describe("Plan and billing", () => {
  it("shows usage against limits, asks for billing details first, then opens checkout", async () => {
    let billingSaved = false;
    const { calls } = fakeApi({
      ...base,
      "GET /subscription/": () => ({ body: overview(billingSaved ? { billing: { legal_name: "Patil Chambers", gstin: "", address: "Pune", state: "Maharashtra", email: "" } } : {}) }),
      "GET /subscription/invoices/": { body: invoices },
      "PUT /subscription/billing/": () => { billingSaved = true; return { body: {} }; },
      "POST /subscription/checkout/": () => billingSaved
        ? { status: 201, body: { subscription: sub(), checkout: { provider: "simulated", key_id: "", subscription_id: "sim_sub_1", url: "" } } }
        : { status: 400, body: { detail: "Billing details needed", code: "billing_details_required", errors: {} } },
      "GET /subscription/items/s1/": { body: { subscription: sub(), checkout: { provider: "simulated", key_id: "", subscription_id: "sim_sub_1", url: "" } } },
    });
    await renderRoute("/app/subscription");
    expect(await screen.findByText("Test mode: payments here are simulated. No money is charged.")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Open cases" })).toHaveAttribute("aria-valuenow", "20");
    expect(screen.getByText(/Going over a limit never deletes anything/)).toBeInTheDocument();
    expect(await screen.findByText("No invoices yet.")).toBeInTheDocument();

    await userEvent.click(screen.getAllByRole("button", { name: "Choose" })[0]!);
    expect(await screen.findByText(/Fill in the billing details below first/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Name on invoice"), "Patil Chambers");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Billing details saved.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({ legal_name: "Patil Chambers", state: "Maharashtra" });

    await userEvent.click(screen.getByRole("button", { name: "Yearly" }));
    await userEvent.click(screen.getAllByRole("button", { name: "Choose" })[0]!);
    expect(await screen.findByRole("heading", { name: "Payment" })).toBeInTheDocument();
    expect(calls.filter((c) => c.path === "/subscription/checkout/").at(-1)?.body).toEqual({ plan: "solo", period: "yearly" });
  });

  it("completes a simulated payment and reports a failed one", async () => {
    let outcome = "";
    const checkout = { provider: "simulated", key_id: "", subscription_id: "sim_sub_1", url: "" };
    fakeApi({
      ...base,
      "GET /subscription/items/s1/": () => ({ body: { subscription: sub({ status: outcome === "success" ? "active" : "created" }), checkout } }),
      "POST /subscription/items/s1/simulate/": (init) => {
        outcome = (JSON.parse(String(init?.body)) as { outcome: string }).outcome;
        return { body: { subscription: sub({ status: outcome === "success" ? "active" : "created" }), checkout } };
      },
    });
    await renderRoute("/app/subscription/checkout/s1");
    expect(await screen.findByText(/₹499 \+ 18% GST = ₹588\.82/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Simulate failed payment" }));
    expect(await screen.findByText("The payment failed. You can try again.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Simulate successful payment" }));
    expect(await screen.findByText("Payment confirmed. The plan is active.")).toBeInTheDocument();
    expect(outcome).toBe("success");
  });

  it("shows juniors the plan without billing or plan-change buttons", async () => {
    fakeApi({ ...base, "GET /subscription/": { body: overview({ can_manage: false, billing: undefined, states: undefined }) } });
    await renderRoute("/app/subscription");
    expect(await screen.findByText("Only the senior advocate (chamber owner) can change the plan.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Choose" })).not.toBeInTheDocument();
    expect(screen.queryByText("Billing details")).not.toBeInTheDocument();
  });

  it("lists invoices with a PDF link and cancels at period end after confirming", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const active = sub({ status: "active", current_period_end: "2031-04-01T10:00:00+05:30" });
    const { calls } = fakeApi({
      ...base,
      "GET /subscription/": { body: overview({ base: active }) },
      "GET /subscription/invoices/": { body: { invoices: [{ public_id: "i1", number: "AA/2030-31/000001", plan_name: "Solo", period: "monthly",
        issued_at: "2031-03-01T10:00:00+05:30", total: "588.82", taxable_amount: "499.00", cgst: "44.91", sgst: "44.91", igst: "0.00",
        test_mode: true, tax_invoice: false }], payments: [{ at: "2031-03-01T10:00:00+05:30", plan: "Solo", outcome: "paid", amount: "588.82" }] } },
      "POST /subscription/items/s1/cancel/": { body: {} },
    });
    await renderRoute("/app/subscription");
    expect(await screen.findByText(/renews on 01-04-2031/)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "PDF" })).toHaveAttribute("href", "/api/v1/subscription/invoices/i1/pdf/");
    expect(screen.getByText("AA/2030-31/000001")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancel Solo" }));
    await vi.waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/subscription/items/s1/cancel/")).toBe(true));
  });
});

const adminMe = meFixture({ account_type: "admin", membership: null, has_advocate_profile: false });
const person = (name: string) => ({ public_id: name, full_name: name, email: `${name.toLowerCase()}@example.test`, account_type: "advocate" });

describe("Admin console", () => {
  it("is closed to anyone who is not a platform admin", async () => {
    fakeApi(base);
    await renderRoute("/app/admin");
    expect(await screen.findByText("Only platform admins can open the admin console.")).toBeInTheDocument();
  });

  it("shows the overview and decides a verification request", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /auth/me/": { body: adminMe },
      "GET /admin/overview/": { body: { users: { advocate: 3, client: 2 }, chambers: 2, live_subscriptions: { solo: 1 }, pending_verifications: 1,
        open_tickets: 0, open_reports: 0, active_support_grants: 0, payment_errors_24h: 0, shared_feedback_new: 0 } },
      "GET /admin/verifications/": { body: { count: 1, next: null, previous: null, results: [{
        public_id: "v1", status: "pending", created_at: "2031-03-01T10:00:00+05:30", advocate: person("Asha"),
        enrolment_number: "MAH/1234/2020", enrolment_date: "2020-06-01", state_bar_council: "Maharashtra & Goa",
        profile_matches: true, certificate_url: "/api/v1/x", reason: "", reviewed_by: null }] } },
      "POST /admin/verifications/v1/decide/": { body: {} },
    });
    await renderRoute("/app/admin");
    expect(await screen.findByText("verification requests waiting")).toBeInTheDocument();
    expect(screen.getByText(/On solo/)).toBeInTheDocument();
    await userEvent.click(screen.getByText("verification requests waiting"));
    expect(await screen.findByText(/Enrolment MAH\/1234\/2020/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Mark verified" }));
    await vi.waitFor(() => expect(calls.find((c) => c.path === "/admin/verifications/v1/decide/")?.body).toEqual({ decision: "approve", reason: "" }));
  });
});

describe("Help and support", () => {
  it("raises a ticket and warns not to paste client details", async () => {
    let created = false;
    const ticket = { public_id: "t1", subject: "Cannot upload", category: "technical", status: "open", user: person("Senior"),
      chamber: "Patil Chambers", assignee: null, created_at: "2031-03-01T10:00:00+05:30", last_activity_at: "2031-03-01T10:00:00+05:30" };
    const { calls } = fakeApi({
      ...base,
      "GET /support/tickets/": () => ({ body: created ? [ticket] : [] }),
      "POST /support/tickets/": () => { created = true; return { status: 201, body: ticket }; },
      "GET /support/tickets/t1/": { body: { ...ticket, messages: [{ author: "Senior", from_support: false, body: "Upload fails.", created_at: ticket.created_at }] } },
    });
    await renderRoute("/app/support");
    expect(await screen.findByText(/Do not paste client names, case facts or documents here/)).toBeInTheDocument();
    expect(await screen.findByText("No requests yet.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Subject"), "Cannot upload");
    await userEvent.type(screen.getByLabelText("What happened?"), "Upload fails.");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await vi.waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ subject: "Cannot upload", body: "Upload fails." }));
    expect(await screen.findByText("Upload fails.", {}, { timeout: 10_000 })).toBeInTheDocument();
  });
});

describe("AI answer feedback", () => {
  const src = { kind: "section", act: { code: "bns", short_title: "The Bharatiya Nyaya Sanhita, 2023", status: "in_force" }, number: "80",
    heading: "Dowry death", text: "Synthetic text.", changed: false,
    attribution: { name: "India Code", licence: "GODL", attribution: "", url: "https://example.invalid" } };
  const empty = { facts: [], missing: [], issues: [], sections: [], judgments: [], counter: [], next: [] };
  const session = (myFeedback: unknown[]) => ({
    public_id: "s1", title: "Research", case: null, saved_to_case: false, language: "en", mine: true, author: "Senior Advocate",
    created_at: "2031-03-02T10:00:00+05:30", updated_at: "2031-03-02T10:05:00+05:30", facts: "Facts.", court: "", state: "",
    incident_date: null, case_documents: [], saved_to_case_at: null,
    messages: [{ public_id: "m1", question: "", status: "done", mode: "ai", model: "ollama:x", error: "", created_at: "2031-03-02T10:00:00+05:30",
      finished_at: "2031-03-02T10:05:00+05:30", seconds: 10, notes: [], removed_count: 0, other_sources: [], my_feedback: myFeedback,
      parts: { ...empty, sections: [{ text: "Defines dowry death.", label: "verified_source", sources: [src], part: "sections", position: 0 }] } }],
  });

  it("marks a statement and reports a missing law by Act and section only", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /ai/assistant/status/": { body: { mode: "ai", provider: "ollama", model: "ollama:x", external: false, can_use: true, embedding_model: "hashing:384" } },
      "GET /ai/sessions/s1/": { body: session([]) },
      "POST /ai/messages/m1/feedback/": { status: 201, body: {} },
    });
    await renderRoute("/app/assistant/s1");
    const group = await screen.findByRole("group", { name: "Mark this statement" });
    await userEvent.click(within(group).getByRole("button", { name: "Wrong statement" }));
    await vi.waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ kind: "wrong_statement", part: "sections", position: 0 }));
    await userEvent.click(screen.getByText("Is a law missing from this answer?"));
    expect(screen.getByText(/Name only the Act and section – no client details/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Act"), "BNSS");
    await userEvent.type(screen.getByLabelText("Section (optional)"), "482");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    await vi.waitFor(() => expect(calls.filter((c) => c.method === "POST").at(-1)?.body).toEqual({ kind: "missing_law", missing_act: "BNSS", missing_section: "482" }));
  });
});
