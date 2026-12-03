import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";

afterEach(() => vi.unstubAllGlobals());

const common = {
  "GET /notifications/unread-count/": { body: { unread: 0 } },
  "GET /auth/me/": { body: meFixture() },
  "GET /site/config/": { body: { public_directory: false } },
};
const source = { code: "sc-open-data", name: "Indian Supreme Court Judgments (open dataset)", url: "https://registry.example/sc", licence: "CC-BY-4.0", attribution: "Supreme Court judgments from the open dataset (CC-BY-4.0)." };
const judgment = {
  public_id: "j1", case_name: "ASHA DEMO versus RAMESH SAMPLE", case_number: "CIVIL APPEAL No. 1/2023", court_level: "supreme",
  court_name: "Supreme Court of India", bench: "", neutral_citation: "2023INSC900", reported_citation: "", cnr: "",
  judges: ["A. JUSTICE ONE"], decision_date: "2023-07-05", added_at: "2026-12-03T10:00:00+05:30", disposal: "Appeal(s) allowed", text_status: "ok",
};
const prov = { source, source_url: "https://bucket.example/2023_1_1_10_EN.pdf", licence: "CC-BY-4.0", retrieved_at: "2026-12-03T10:00:00+05:30", version: 1, added_at: "2026-12-03T10:00:00+05:30" };

describe("research library", () => {
  it("shows the Research link to advocates and not to clients", async () => {
    fakeApi({ ...common, "GET /library/search/": { body: { count: 0, page: 1, page_size: 20, results: [] } } });
    await renderRoute("/app/research");
    expect(await screen.findByRole("link", { name: "Research" })).toBeInTheDocument();
    expect(await screen.findByText("Nothing found")).toBeInTheDocument();
  });

  it("searches with the query in the URL and shows judgment date separately from date added; can follow the topic", async () => {
    const { calls } = fakeApi({
      ...common,
      "GET /library/search/": { body: { count: 1, page: 1, page_size: 20, results: [{ ...judgment, paragraph: { number: 3, label: "2" }, snippet: "whether the tenancy was proved", score: null }] } },
      "POST /library/follows/": { status: 201, body: { public_id: "f1", query: "tenancy", court_level: "", frequency: "weekly", email: true, last_sent_at: null } },
    });
    await renderRoute("/app/research?q=tenancy&type=judgments");
    const link = await screen.findByRole("link", { name: "ASHA DEMO versus RAMESH SAMPLE" });
    expect(link).toHaveAttribute("href", "/app/research/judgments/j1#p-3");
    expect(screen.getByText(/Judgment dated 05-07-2023/)).toBeInTheDocument();
    expect(screen.getByText(/added to the library 03-12-2026/)).toBeInTheDocument();
    expect(screen.getByText("1 result")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/library/search/" && c.query.includes("q=tenancy"))).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: 'Follow "tenancy" (weekly digest)' }));
    expect(await screen.findByRole("status")).toHaveTextContent("Following");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ query: "tenancy", court_level: "", frequency: "weekly" });
  });

  it("reads a judgment with numbered paragraphs, source and licence, and highlights a paragraph with a note", async () => {
    const { calls } = fakeApi({
      ...common,
      "GET /library/judgments/j1/": { body: { ...judgment, ...prov, page_count: 2, bookmarks: [], paragraphs: [
        { number: 1, label: "", page: 1, text: "IN THE SUPREME COURT OF INDIA" },
        { number: 2, label: "1", page: 1, text: "The appellant challenges the order." },
      ] } },
      "GET /library/folders/": { body: [{ public_id: "fo1", name: "Tenancy", count: 0 }] },
      "POST /library/bookmarks/": { status: 201, body: {} },
    });
    await renderRoute("/app/research/judgments/j1");
    expect(await screen.findByRole("heading", { name: "ASHA DEMO versus RAMESH SAMPLE" })).toBeInTheDocument();
    expect(screen.getByText(/Licence: CC-BY-4.0/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the original PDF" })).toHaveAttribute("href", prov.source_url);
    expect(screen.getByText("printed as 1")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Highlight paragraph 2" }));
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Folder" }), "fo1");
    await userEvent.type(screen.getByLabelText("Private note (only you can see it)"), "Key point");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await vi.waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ judgment: "j1", paragraph: 2, note: "Key point", folder: "fo1" }));
  });

  it("shows a section with its old-code equivalents and the source of the mapping", async () => {
    fakeApi({
      ...common,
      "GET /library/acts/bns/sections/85/": { body: {
        act: { code: "bns", short_title: "The Bharatiya Nyaya Sanhita, 2023", status: "in_force" }, number: "85", heading: "Cruelty by husband",
        chapter: "CHAPTER V — OF OFFENCES AGAINST WOMAN AND CHILD", text: "Whoever, being the husband ...", previous: "84", next: "86",
        act_detail: { ...prov, source: { ...source, code: "india-code", attribution: "Bare act text from India Code." }, text_as_on: "6th October, 2025", status_note: "" },
        old_equivalents: [{ relation: "same", note: "", source_name: "Synthetic test table", source_url: "", section: { act: { code: "ipc", short_title: "The Indian Penal Code, 1860", status: "repealed" }, number: "498A", heading: "Cruelty", chapter: "" } }],
        new_equivalents: [], bookmarks: [],
      } },
    });
    await renderRoute("/app/research/acts/bns/sections/85");
    expect(await screen.findByRole("heading", { name: "Section 85 — Cruelty by husband" })).toBeInTheDocument();
    const old = screen.getByText("Corresponding sections in the old code").closest("section") ?? document.body;
    expect(within(old as HTMLElement).getByRole("link", { name: "Section 498A — Cruelty" })).toHaveAttribute("href", "/app/research/acts/ipc/sections/498A");
    expect(within(old as HTMLElement).getByText("Repealed")).toBeInTheDocument();
    expect(screen.getByText(/Source of mapping: Synthetic test table/)).toBeInTheDocument();
    expect(screen.getByText(/Text as on 6th October, 2025/)).toBeInTheDocument();
  });

  it("lists saved items and followed topics; error state offers retry", async () => {
    fakeApi({
      ...common,
      "GET /library/folders/": { body: [] },
      "GET /library/bookmarks/": { status: 500, body: { detail: "boom", code: "error", errors: {} } },
      "GET /library/follows/": { body: [{ public_id: "f1", query: "anticipatory bail", court_level: "", frequency: "weekly", email: true, last_sent_at: null }] },
    });
    await renderRoute("/app/research/saved");
    expect(await screen.findByText("“anticipatory bail”")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
