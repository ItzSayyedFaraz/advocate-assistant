import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";

afterEach(() => vi.unstubAllGlobals());

const base = { "GET /notifications/unread-count/": { body: { unread: 0 } }, "GET /site/config/": { body: { public_directory: false } } };
const admin = { ...base, "GET /auth/me/": { body: meFixture({ account_type: "admin", membership: null }) } };
const feed = {
  public_id: "f1", name: "Bombay HC Aurangabad (this year)", kind: "hc_judgments", config: { year: "current", court: "27_1", bench: "hcaurdb" },
  schedule: "daily", mode: "new_only", per_run_limit: 200, enabled: true, last_synced_at: "2026-12-03T02:05:00+05:30", next_sync: "2026-12-04T02:00:00+05:30",
  busy: false, last_run: { public_id: "r1", source: "hc-open-data", kind: "judgments", feed: "Bombay HC Aurangabad (this year)", trigger: "schedule",
    status: "done", added: 12, updated: 0, skipped: 3, failed: 0, message: "", created_at: "2026-12-03T02:00:00+05:30", finished_at: "2026-12-03T02:05:00+05:30" },
};
const aiSettings = {
  embeddings_engine: "hashing", ollama_url: "http://127.0.0.1:11434", ollama_embed_model: "bge-m3", embedding_dims: 384, embedding_model: "hashing:384",
  llm_provider: "none", chat_model: "", external: false, ollama_chat_model: "llama3", sarvam_model: "sarvam-105b", sarvam_models: ["sarvam-105b", "sarvam-105b-conversations"],
  openai_base_url: "", openai_chat_model: "", openai_embed_model: "", anthropic_model: "claude-opus-5-5", bedrock_region: "ap-south-1", bedrock_model: "",
  chat_context_tokens: 4096, chat_temperature: 0.1,
  keys_configured: { ollama: true, sarvam: false, openai: false, anthropic: true, bedrock: true },
  sarvam_key_configured: false, reembed_running: false,
};
const adminRoutes = {
  ...admin,
  "GET /library/admin/settings/": { body: { auto_sync: true, daily_hour: 2, weekly_weekday: 6 } },
  "GET /library/admin/feeds/": { body: [feed] },
  "GET /library/admin/courts/": { body: [{ code: "27_1", name: "Bombay High Court" }, { code: "7_26", name: "High Court of Delhi" }] },
  "GET /library/admin/runs/": { body: [feed.last_run] },
  "GET /ai/settings/": { body: aiSettings },
};

describe("library administration", () => {
  it("shows sources with schedule and last result, and syncs on demand", async () => {
    const { calls } = fakeApi({ ...adminRoutes, "POST /library/admin/feeds/f1/sync/": { status: 202, body: feed.last_run } });
    await renderRoute("/app/research/admin");
    expect(await screen.findByText("Bombay HC Aurangabad (this year)")).toBeInTheDocument();
    expect(screen.getByText(/Last synced 03-12-2026/)).toBeInTheDocument();
    expect(screen.getByText(/Done: \+12/)).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Sync sources automatically" })).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Sync now" }));
    await vi.waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/library/admin/feeds/f1/sync/")).toBe(true));
  });

  it("adds a High Court source after finding its benches in the dataset", async () => {
    const { calls } = fakeApi({
      ...adminRoutes,
      "GET /library/admin/benches/": { body: { benches: ["hcaurdb", "nagpurdb"] } },
      "POST /library/admin/feeds/": { status: 201, body: feed },
    });
    await renderRoute("/app/research/admin");
    await userEvent.click(await screen.findByRole("button", { name: "Add a source" }));
    await userEvent.type(screen.getByLabelText("Name"), "Nagpur bench");
    await screen.findByRole("option", { name: "High Court of Delhi" });
    await userEvent.click(screen.getByRole("button", { name: "Find benches" }));
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Bench" }), "nagpurdb");
    const form = screen.getByRole("button", { name: "Save source" }).closest("form")!;
    await userEvent.selectOptions(within(form).getByRole("combobox", { name: "Update" }), "weekly");
    await userEvent.click(screen.getByRole("button", { name: "Save source" }));
    await vi.waitFor(() => expect(calls.find((c) => c.method === "POST" && c.path === "/library/admin/feeds/")?.body).toEqual({
      name: "Nagpur bench", kind: "hc_judgments", config: { year: "current", court: "27_1", bench: "nagpurdb" },
      schedule: "weekly", mode: "new_only", per_run_limit: 200,
    }));
  });

  it("shows AI settings without any key, with the privacy warning, and tests the connection", async () => {
    fakeApi({ ...adminRoutes, "POST /ai/settings/test/": { body: { embeddings: { ok: true, dims: 384, model: "offline" }, llm: null } } });
    await renderRoute("/app/research/admin");
    const provider = await screen.findByRole("combobox", { name: "AI assistant (Phase 8)" });
    expect(screen.getByText(/Every other provider sends the facts, sources and case-file text/)).toBeInTheDocument();
    await userEvent.selectOptions(provider, "sarvam");
    expect(screen.getByText(/Sarvam key: not set \(add SARVAM_API_KEY/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Test connection" }));
    expect(await screen.findByText(/✓ offline \(384\)/)).toBeInTheDocument();
  });

  it("switches the assistant to another provider with only that provider's fields", async () => {
    const { calls } = fakeApi({ ...adminRoutes, "PATCH /ai/settings/": { body: { ...aiSettings, llm_provider: "openai", chat_model: "openai:gpt-x" } } });
    await renderRoute("/app/research/admin");
    const provider = await screen.findByRole("combobox", { name: "AI assistant (Phase 8)" });
    expect(screen.queryByLabelText("Service address")).not.toBeInTheDocument();
    await userEvent.selectOptions(provider, "anthropic");
    expect(screen.getByLabelText("Claude model")).toHaveValue("claude-opus-5-5");
    expect(screen.getByText("Anthropic key: set on the server.")).toBeInTheDocument();
    await userEvent.selectOptions(provider, "openai");
    await userEvent.type(screen.getByLabelText("Service address"), "https://api.example.test/v1");
    await userEvent.type(screen.getByLabelText("Chat model name"), "gpt-x");
    await userEvent.click(screen.getByRole("button", { name: "Save AI settings" }));
    await vi.waitFor(() => expect(calls.find((c) => c.method === "PATCH" && c.path === "/ai/settings/")?.body).toMatchObject({
      llm_provider: "openai", openai_base_url: "https://api.example.test/v1", openai_chat_model: "gpt-x", chat_temperature: 0.1, embeddings_engine: "hashing",
    }));
  });

  it("is closed to other accounts", async () => {
    fakeApi({ ...base, "GET /auth/me/": { body: meFixture() }, "GET /library/search/": { body: { count: 0, page: 1, page_size: 20, results: [] } } });
    await renderRoute("/app/research/admin");
    expect(await screen.findByText("Only platform administrators can manage the library.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Library administration" })).not.toBeInTheDocument();
  });
});

describe("other documents", () => {
  const doc = {
    public_id: "d1", title: "Practice directions on e-filing (synthetic)", doc_type: "circular", authority: "High Court (synthetic)", reference: "PD/1/2026",
    issued_date: "2026-11-01", language: "en", country: "IN", state: "Maharashtra", added_at: "2026-12-03T10:00:00+05:30", text_status: "ok",
  };
  it("are searchable with their type, issuer and dates", async () => {
    fakeApi({ ...base, "GET /auth/me/": { body: meFixture() },
      "GET /library/search/": { body: { count: 1, page: 1, page_size: 20, results: [{ ...doc, paragraph: { number: 2, label: "2" }, snippet: "urgent mentioning", score: null }] } } });
    await renderRoute("/app/research?type=documents&q=urgent");
    expect(await screen.findByRole("link", { name: doc.title })).toHaveAttribute("href", "/app/research/documents/d1#p-2");
    expect(screen.getByText("Circular / practice direction")).toBeInTheDocument();
    expect(screen.getByText(/Issued 01-11-2026/)).toBeInTheDocument();
  });

  it("open the original PDF through a signed link", async () => {
    const open = vi.fn();
    vi.stubGlobal("open", open);
    fakeApi({ ...base, "GET /auth/me/": { body: meFixture() },
      "GET /library/documents/d1/": { body: { ...doc, source: { code: "admin-upload", name: "Added by an administrator", url: "https://example.invalid", licence: "as stated", attribution: "Added by a platform administrator." },
        source_url: "https://example.invalid/pd.pdf", licence: "Government of India", retrieved_at: "2026-12-03T10:00:00+05:30", version: 1,
        origin_note: "Bombay High Court website", page_count: 1, has_file: true, bookmarks: [],
        paragraphs: [{ number: 1, label: "1", page: 1, text: "All petitions shall be filed online." }] } },
      "POST /library/documents/d1/file/": { body: { url: "/api/v1/files/abc/" } } });
    await renderRoute("/app/research/documents/d1");
    expect(await screen.findByText("Source: Bombay High Court website")).toBeInTheDocument();
    expect(screen.getByText(/Licence: Government of India/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Open the original PDF" }));
    await vi.waitFor(() => expect(open).toHaveBeenCalledWith("/api/v1/files/abc/", "_blank", "noopener"));
  });
});
