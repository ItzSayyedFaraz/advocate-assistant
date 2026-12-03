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
const statusOff = { mode: "sources", provider: "none", model: "", external: false, can_use: true, embedding_model: "hashing:384" };
const judgment = {
  public_id: "j1", case_name: "Asha Devi v. State (synthetic)", case_number: "", court_level: "supreme", court_name: "Supreme Court of India",
  bench: "", neutral_citation: "2031 INSC 101", reported_citation: "", cnr: "", judges: [], decision_date: "2031-02-01",
  added_at: "2031-03-01T10:00:00+05:30", disposal: "", text_status: "ok",
};
const attribution = { name: "Supreme Court of India - open data", licence: "CC-BY-4.0", attribution: "", url: "https://example.invalid" };
const section = {
  kind: "section", act: { code: "bns", short_title: "The Bharatiya Nyaya Sanhita, 2023", status: "in_force" }, number: "80",
  heading: "Dowry death", text: "Where the death of a woman is caused by any burns within seven years of marriage…", attribution, changed: false,
};
const empty = { facts: [], missing: [], issues: [], sections: [], judgments: [], counter: [], next: [] };
function session(overrides: Record<string, unknown> = {}, message: Record<string, unknown> = {}) {
  return {
    public_id: "s1", title: "Dowry death research", case: null, saved_to_case: false, language: "en", mine: true, author: "Senior Advocate",
    created_at: "2031-03-02T10:00:00+05:30", updated_at: "2031-03-02T10:05:00+05:30", facts: "Wife died of burns.", court: "", state: "",
    incident_date: null, case_documents: [], saved_to_case_at: null,
    messages: [{
      public_id: "m1", question: "", status: "done", mode: "ai", model: "ollama:llama3", error: "", created_at: "2031-03-02T10:00:00+05:30",
      finished_at: "2031-03-02T10:05:00+05:30", seconds: 300, notes: [], removed_count: 0, other_sources: [],
      parts: {
        ...empty,
        issues: [
          { text: "Whether the death is a dowry death.", label: "verified_source", sources: [section] },
          { text: "Whether the husband can claim self-defence.", label: "no_source_found", sources: [] },
        ],
        sections: [{ text: "Defines dowry death.", label: "verified_source", sources: [section] }],
        judgments: [{ text: "", label: "verified_source", sources: [{ kind: "judgment", judgment, paragraph: 2, label: "", page: 1, text: "The presumption applies.", attribution }] }],
      },
      ...message,
    }],
    ...overrides,
  };
}

describe("AI legal assistant", () => {
  it("starts research with facts, a linked case and its documents, then opens the answer", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /ai/assistant/status/": { body: statusOff },
      "GET /ai/sessions/": { body: [] },
      "GET /cases/": { body: { count: 1, next: null, previous: null, results: [{ public_id: "c1", internal_ref: "T-0001", title: "Patil vs. Joshi" }] } },
      "GET /cases/c1/": { body: { public_id: "c1", date_of_offence: "2023-03-10" } },
      "GET /cases/c1/documents/": { body: [{ public_id: "d1", title: "Witness statement", tags: [], folder: null, current_version: null, created_by_name: "", archived_at: null, created_at: "" }] },
      "POST /ai/sessions/": { status: 201, body: session() },
      "GET /ai/sessions/s1/": { body: session() },
    });
    await renderRoute("/app/assistant");
    expect(await screen.findByText(/AI output must be checked by the advocate before use/)).toBeInTheDocument();
    expect(await screen.findByText(/No AI model is switched on/)).toBeInTheDocument();
    expect(await screen.findByText("No research yet.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Facts"), "Wife died of burns.");
    await screen.findByRole("option", { name: "Patil vs. Joshi (T-0001)" });
    await userEvent.selectOptions(screen.getByLabelText("Link a case (optional)"), "c1");
    await userEvent.click(await screen.findByRole("checkbox", { name: "Witness statement" }));
    expect(screen.getByLabelText("Date of incident")).toHaveValue("2023-03-10"); // taken from the case
    await userEvent.click(screen.getByRole("button", { name: "Start research" }));
    await vi.waitFor(() => expect(calls.find((c) => c.method === "POST" && c.path === "/ai/sessions/")?.body).toMatchObject({
      facts: "Wife died of burns.", case: "c1", case_documents: ["d1"], incident_date: "2023-03-10", language: "en",
    }));
    expect(await screen.findByRole("heading", { name: "Dowry death research" })).toBeInTheDocument();
  });

  it("labels every statement and shows the exact stored source with attribution", async () => {
    fakeApi({ ...base, "GET /ai/assistant/status/": { body: { ...statusOff, mode: "ai", provider: "ollama", model: "ollama:llama3" } },
      "GET /ai/sessions/s1/": { body: session({}, { removed_count: 2, notes: [{ code: "injection_warning", title: "Complaint (case file, part 1)" }] }) } });
    await renderRoute("/app/assistant/s1");
    const issues = await screen.findByRole("region", { name: "Legal issues" });
    expect(within(issues).getByText("Verified source")).toBeInTheDocument();
    expect(within(issues).getByText("No source found")).toBeInTheDocument();
    expect(within(issues).getAllByRole("link", { name: /section 80 – Dowry death/ })[0]).toHaveAttribute("href", "/app/research/acts/bns/sections/80");
    expect(screen.getByText("2 statements were removed because they referred to sources that are not in the library.")).toBeInTheDocument();
    expect(screen.getByText(/contains text that looks like instructions to the AI/)).toBeInTheDocument();
    const judgments = screen.getByRole("region", { name: "Relevant judgments and documents" });
    expect(within(judgments).getByRole("link", { name: "Asha Devi v. State (synthetic)" })).toHaveAttribute("href", "/app/research/judgments/j1#p-2");
    expect(within(judgments).getByText(/2031 INSC 101 · Supreme Court of India · 01-02-2031 · para 2/)).toBeInTheDocument();
    expect(within(judgments).getByText(/Licence: CC-BY-4.0/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Export PDF" })).toHaveAttribute("href", "/api/v1/ai/sessions/s1/export/?as=pdf&lang=en");
  });

  it("says so when no source is found, and polls while an answer is being prepared", async () => {
    fakeApi({ ...base, "GET /ai/assistant/status/": { body: statusOff },
      "GET /ai/sessions/s1/": { body: session({}, { status: "running", parts: empty }) } });
    await renderRoute("/app/assistant/s1");
    expect(await screen.findByText("Preparing the answer…")).toBeInTheDocument();
    fakeApi({ ...base, "GET /ai/assistant/status/": { body: statusOff },
      "GET /ai/sessions/s2/": { body: session({ public_id: "s2" }, { mode: "sources", parts: empty, notes: [{ code: "no_source" }] }) } });
    await renderRoute("/app/assistant/s2");
    expect(await screen.findByText(/No source was found in the library for this question/)).toBeInTheDocument();
  });

  it("saves research to a case, which then lists it", async () => {
    const saved = session({ case: { public_id: "c1", title: "Patil vs. Joshi" }, saved_to_case: true, saved_to_case_at: "2031-03-02T11:00:00+05:30" });
    const { calls } = fakeApi({ ...base, "GET /ai/assistant/status/": { body: statusOff }, "GET /ai/sessions/s1/": { body: session() },
      "GET /cases/": { body: { count: 1, next: null, previous: null, results: [{ public_id: "c1", internal_ref: "T-0001", title: "Patil vs. Joshi" }] } },
      "POST /ai/sessions/s1/save-to-case/": { body: saved } });
    await renderRoute("/app/assistant/s1");
    await screen.findByRole("option", { name: "Patil vs. Joshi (T-0001)" });
    await userEvent.selectOptions(screen.getByLabelText("Save to case"), "c1");
    await userEvent.click(screen.getByRole("button", { name: "Save to case" }));
    await vi.waitFor(() => expect(calls.find((c) => c.path === "/ai/sessions/s1/save-to-case/")?.body).toEqual({ case: "c1" }));
    expect(await screen.findByText("Saved to Patil vs. Joshi")).toBeInTheDocument();
  });

  it("is read-only for research someone else saved to a case", async () => {
    fakeApi({ ...base, "GET /ai/assistant/status/": { body: statusOff },
      "GET /ai/sessions/s1/": { body: session({ mine: false, author: "Junior A", saved_to_case: true, case: { public_id: "c1", title: "Patil vs. Joshi" } }) } });
    await renderRoute("/app/assistant/s1");
    expect(await screen.findByText(/by Junior A/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Ask a follow-up question")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove from case" })).not.toBeInTheDocument();
  });

  it("explains when the senior has not allowed the assistant", async () => {
    fakeApi({ ...base, "GET /ai/assistant/status/": { body: { ...statusOff, can_use: false } }, "GET /ai/sessions/": { body: [] } });
    await renderRoute("/app/assistant");
    expect(await screen.findByText(/has not allowed you to use the AI assistant/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start research" })).not.toBeInTheDocument();
  });

  it("warns that Sarvam sends text outside this computer", async () => {
    fakeApi({ ...base, "GET /ai/assistant/status/": { body: { ...statusOff, mode: "ai", provider: "sarvam", model: "sarvam:sarvam-105b", external: true } },
      "GET /ai/sessions/": { body: [] }, "GET /cases/": { body: { count: 0, next: null, previous: null, results: [] } } });
    await renderRoute("/app/assistant");
    expect(await screen.findByText(/sent to Sarvam's servers/)).toBeInTheDocument();
  });
});

describe("assistant evaluation (admin)", () => {
  it("shows measured results including held-out questions and injection tests", async () => {
    const admin = { ...base, "GET /auth/me/": { body: meFixture({ account_type: "admin", membership: null }) } };
    const { calls } = fakeApi({
      ...admin,
      "GET /library/admin/settings/": { body: { auto_sync: false, daily_hour: 2, weekly_weekday: 6 } },
      "GET /library/admin/feeds/": { body: [] }, "GET /library/admin/courts/": { body: [] }, "GET /library/admin/runs/": { body: [] },
      "GET /ai/settings/": { body: { embeddings_engine: "hashing", ollama_url: "http://127.0.0.1:11434", ollama_embed_model: "bge-m3", embedding_dims: 384,
        embedding_model: "hashing:384", llm_provider: "none", ollama_chat_model: "llama3", sarvam_model: "sarvam-105b", sarvam_models: [],
        sarvam_key_configured: false, reembed_running: false } },
      "GET /ai/eval/": { body: [{ public_id: "e1", status: "done", mode: "sources", model: "", embedding_model: "hashing:384", message: "",
        created_at: "2031-03-02T10:00:00+05:30", finished_at: "2031-03-02T10:03:00+05:30",
        metrics: { questions: 40, accuracy: 0.892, retrieval_hit_rate: 0.909, accuracy_no_source: 0.75, unsupported_claim_rate: null,
          injection_cases: 3, injection_followed_by_model: 0, injection_shown_after_checks: 0, held_out: { questions: 13, accuracy: 0.769 } } }] },
      "POST /ai/eval/": { status: 202, body: {} },
    });
    await renderRoute("/app/research/admin");
    expect(await screen.findByText(/40 questions · correct: 89% · expected source retrieved: 91%/)).toBeInTheDocument();
    expect(screen.getByText(/Held-out questions \(not used for tuning\): 13 · correct: 77%/)).toBeInTheDocument();
    expect(screen.getByText(/Prompt injection: 3 tests/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Run with library sources only" }));
    await vi.waitFor(() => expect(calls.find((c) => c.method === "POST" && c.path === "/ai/eval/")?.body).toEqual({ mode: "sources" }));
  });
});
