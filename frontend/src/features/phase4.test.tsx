import { Editor } from "@tiptap/react";
import { Table, TableCell, TableHeader, TableRow } from "@tiptap/extension-table";
import TextAlign from "@tiptap/extension-text-align";
import StarterKit from "@tiptap/starter-kit";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";
import { BlockId, findMatches, replaceAll } from "./drafts/extensions";

afterEach(() => vi.unstubAllGlobals());

function makeEditor(content: object) {
  return new Editor({
    extensions: [StarterKit.configure({ link: false }), TextAlign.configure({ types: ["heading", "paragraph"] }), Table, TableRow, TableHeader, TableCell, BlockId],
    content,
  });
}
const para = (text: string, blockId?: string) => ({ type: "paragraph", ...(blockId ? { attrs: { blockId } } : {}), content: [{ type: "text", text }] });

describe("editor helpers", () => {
  it("finds and replaces Marathi words without breaking conjuncts", () => {
    const editor = makeEditor({ type: "doc", content: [para("श्री. रमेश पाटील यांनी क्षमा याचिका दिली"), para("दुसरी क्षमा")] });
    expect(findMatches(editor, "क्षमा")).toHaveLength(2);
    expect(replaceAll(editor, "क्षमा", "ज्ञापन")).toBe(2);
    expect(editor.getText()).toContain("श्री. रमेश पाटील यांनी ज्ञापन याचिका दिली");
    expect(editor.getText()).toContain("दुसरी ज्ञापन");
    expect(findMatches(editor, "क्षमा")).toHaveLength(0);
    editor.destroy();
  });

  it("keeps existing paragraph ids and gives new or split paragraphs unique ones", () => {
    const editor = makeEditor({ type: "doc", content: [para("पहिला", "keep1"), para("दुसरा", "keep2")] });
    editor.commands.setTextSelection(3);
    editor.commands.splitBlock();
    editor.commands.insertContentAt(editor.state.doc.content.size, para("नवीन"));
    const ids = (editor.getJSON().content ?? []).map((n) => (n.attrs as { blockId?: string } | undefined)?.blockId);
    expect(ids[0]).toBe("keep1");
    expect(ids).toContain("keep2");
    expect(ids.every(Boolean)).toBe(true);
    expect(new Set(ids).size).toBe(ids.length);
    editor.destroy();
  });
});

const common = { "GET /notifications/unread-count/": { body: { unread: 0 } }, "GET /chambers/current/members/": { body: [] } };

describe("draft editor page", () => {
  it("shows the unverified warning and the placeholders still to fill", async () => {
    const official = { public_id: "c0", message: "Created", author_name: "Senior A", approved_by_name: "", is_locked: true, on_main: true, created_at: "2026-12-03T10:00:00Z", content: { blocks: [] } };
    fakeApi({
      ...common,
      "GET /auth/me/": { body: meFixture() },
      "GET /drafts/d1/": { body: {
        public_id: "d1", title: "वकीलपत्र", language: "mr", case: { public_id: "c1", title: "Patil vs. Joshi" }, record: "r1",
        preset: null, template: { public_id: "t1", title: "वकीलपत्र (आराखडा)", approval_status: "unverified" },
        page_setup: { paper: "A4", margins: { top: 25, right: 25, bottom: 25, left: 35 }, font_family: "Noto Sans Devanagari", font_size: 12, line_spacing: 1.5, header: "", footer: "", page_numbers: true, letterhead: false },
        created_by_name: "Senior A", main_message: "Created", created_at: "", updated_at: "", official, official_doc: { type: "doc", content: [] },
        can_change_main: true, can_review: true, history: [official],
      } },
      "POST /drafts/d1/my-copy/": { body: {
        copy: "cp1", status: "open", head: "c0", head_message: "Created", is_behind: false, open_review: null, autosave_doc: null, autosaved_at: null,
        doc: { type: "doc", content: [para("मी श्री. रमेश पाटील, पत्ता {{advocate_address}}", "b1")] },
      } },
    });
    await renderRoute("/app/drafts/d1");
    expect(await screen.findByRole("heading", { name: "वकीलपत्र" })).toBeInTheDocument();
    expect(screen.getAllByText(/Unverified template/).length).toBeGreaterThan(0);
    expect(await screen.findByText("Still to fill: {{advocate_address}}")).toBeInTheDocument();
    expect(screen.getByRole("toolbar", { name: "Formatting" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Bold" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download Word (.docx)" })).toHaveAttribute("href", "/api/v1/drafts/d1/export/?fmt=docx&source=official");
    expect(screen.getByRole("button", { name: "Make this the official version" })).toBeEnabled();
  });
});

describe("case files", () => {
  it("lists documents and previews through a short-lived link", async () => {
    const version = { public_id: "v1", number: 1, mime: "application/pdf", size: 2048, original_name: "plaint.pdf", note: "", uploaded_by_name: "Senior A", created_at: "2026-12-03T10:00:00Z", previewable: true, has_text: false };
    const { calls } = fakeApi({
      ...common,
      "GET /auth/me/": { body: meFixture() },
      "GET /cases/c1/": { body: { public_id: "c1", title: "Patil vs. Joshi" } },
      "GET /cases/c1/folders/": { body: [{ public_id: "f1", name: "Pleadings", document_count: 1, created_at: "" }] },
      "GET /cases/c1/documents/": { body: [{ public_id: "doc1", title: "Plaint", tags: ["filed"], folder: { public_id: "f1", name: "Pleadings" }, current_version: version, created_by_name: "Senior A", archived_at: null, created_at: "", updated_at: "2026-12-03T10:00:00Z" }] },
      "GET /documents/doc1/": { body: { public_id: "doc1", title: "Plaint", tags: ["filed"], folder: null, current_version: version, created_by_name: "Senior A", archived_at: null, created_at: "", updated_at: "", versions: [version], can_archive: true } },
      "GET /document-versions/v1/link/": { body: { url: "/api/v1/files/token123/", expires_in: 300 } },
    });
    await renderRoute("/app/cases/c1/files");
    await userEvent.click(await screen.findByRole("button", { name: /Plaint/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Preview" }));
    const frame = await screen.findByTitle("Version 1");
    expect(frame).toHaveAttribute("src", "/api/v1/files/token123/");
    expect(calls.find((c) => c.path === "/document-versions/v1/link/")?.query).toBe("inline=true");
    expect(screen.getByText(/Archiving only hides a document/)).toBeInTheDocument();
  });
});

describe("template library", () => {
  it("labels built-in templates as unverified", async () => {
    fakeApi({
      ...common,
      "GET /auth/me/": { body: meFixture() },
      "GET /templates/": { body: [{ public_id: "t1", category: "vakalatnama", language: "mr", title: "वकीलपत्र (आराखडा)", description: "", approval_status: "unverified", approved_by_name: "", approved_at: null, is_builtin: true, placeholders: ["client_names"], created_at: "", updated_at: "" }] },
    });
    await renderRoute("/app/templates");
    expect(await screen.findByRole("button", { name: "वकीलपत्र (आराखडा)" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("Unverified").length).toBeGreaterThan(0));
    expect(screen.getByText(/A practising advocate must check the wording before use/)).toBeInTheDocument();
  });
});
