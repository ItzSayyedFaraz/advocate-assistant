import { Editor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import "../i18n";
import { fakeApi, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";
import { DictationPanel } from "./dictation/DictationPanel";
import { appendChunk, applyCommands, textToParagraphs } from "./dictation/speech";
import { PhoneticTyping } from "./phonetic/extension";
import { readings, suggestions, transliterate } from "./phonetic/transliterate";

afterEach(() => { vi.unstubAllGlobals(); window.localStorage.clear(); });

describe("phonetic typing", () => {
  it.each([
    ["nyayalay", "न्यायालय"], ["vakil", "वकील"], ["aahe", "आहे"], ["shri", "श्री"], ["sambandh", "संबंध"],
    ["mumbai", "मुंबई"], ["pune", "पुणे"], ["kalam", "कलम"], ["Nyayalay", "न्यायालय"], ["pratidnyapatra", "प्रतिज्ञापत्र"],
    ["kshama", "क्षमा"], ["jamin", "जमीन"], ["yancha", "यांचा"],
  ])("%s → %s", (latin, deva) => {
    expect(transliterate(latin)).toBe(deva);
  });

  it("gives the literal reading for unknown words and keeps other spellings", () => {
    expect(transliterate("ghar")).toBe("घर");
    expect(transliterate("bhadkam")).toBe("भद्कम"); // not in the word list: most literal reading wins
    expect(suggestions("kalam")).toContain("कळम");
    expect(readings("t").sort()).toEqual(["ट", "त"]);
    expect(suggestions("नमस्कार")).toEqual([]);
  });

  it("prefers the spelling the user picked before", () => {
    expect(suggestions("kalam", { kalam: "कळम" })[0]).toBe("कळम");
  });

  it("converts the word before the cursor when space is typed, only while switched on", () => {
    const converted: string[] = [];
    const editor = new Editor({
      extensions: [StarterKit, PhoneticTyping.configure({ onConvert: (c) => converted.push(c.latin) })],
      content: { type: "doc", content: [{ type: "paragraph", content: [{ type: "text", text: "मा. nyayalay" }] }] },
    });
    const type = (text: string) => {
      const { from, to } = editor.state.selection;
      const handled = editor.view.someProp("handleTextInput", (f) => f(editor.view, from, to, text, () => editor.state.tr));
      if (!handled) editor.commands.insertContent(text);
    };
    editor.storage.phoneticTyping.enabled = true;
    editor.commands.setTextSelection(editor.state.doc.content.size - 1);
    type(" ");
    expect(editor.getText()).toBe("मा. न्यायालय ");
    expect(converted).toEqual(["nyayalay"]);
    editor.storage.phoneticTyping.enabled = false;
    editor.commands.insertContent("court");
    type(" ");
    expect(editor.getText()).toBe("मा. न्यायालय court ");
    editor.destroy();
  });
});

describe("dictation text", () => {
  it("turns spoken commands into punctuation and paragraphs", () => {
    expect(applyCommands("the plaintiff appeared full stop new paragraph next date", "en-IN")).toBe("the plaintiff appeared.\n\nnext date");
    expect(applyCommands("अर्जदार हजर पूर्णविराम नवीन परिच्छेद पुढील तारीख", "mr-IN")).toBe("अर्जदार हजर.\n\nपुढील तारीख");
    expect(applyCommands("आवेदक उपस्थित पूर्ण विराम", "hi-IN")).toBe("आवेदक उपस्थित।");
    expect(appendChunk("first", "second comma third", "en-IN")).toBe("first second, third");
    expect(appendChunk("first", "full stop", "en-IN")).toBe("first.");
    expect(appendChunk("one.", "new paragraph two", "en-IN")).toBe("one.\n\ntwo");
  });

  it("makes editor paragraphs from dictated text", () => {
    expect(textToParagraphs("one\n\ntwo\nthree")).toEqual([
      { type: "paragraph", content: [{ type: "text", text: "one" }] },
      { type: "paragraph", content: [{ type: "text", text: "two" }, { type: "hardBreak" }, { type: "text", text: "three" }] },
    ]);
  });
});

class FakeRecognition {
  static last: FakeRecognition | null = null;
  lang = ""; continuous = false; interimResults = false;
  onresult: ((e: unknown) => void) | null = null;
  onerror: ((e: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;
  started = false;
  constructor() { FakeRecognition.last = this; }
  start() { this.started = true; }
  stop() { this.started = false; this.onend?.(); }
  abort() { this.stop(); }
  say(text: string, isFinal: boolean) {
    this.onresult?.({ resultIndex: 0, results: [{ isFinal, 0: { transcript: text } }] });
  }
}

describe("dictation panel", () => {
  it("shows live text, a clear recording indicator, applies commands and inserts", async () => {
    vi.stubGlobal("webkitSpeechRecognition", FakeRecognition);
    const onInsert = vi.fn();
    render(<DictationPanel defaultLang="mr-IN" onInsert={onInsert} />);
    await userEvent.click(screen.getByRole("button", { name: /Start speaking/ }));
    const rec = FakeRecognition.last!;
    expect(rec.lang).toBe("mr-IN");
    expect(rec.continuous && rec.interimResults).toBe(true);
    expect(screen.getByText("Listening… speak now")).toBeInTheDocument();
    act(() => rec.say("अर्जदार हजर", false));
    expect(screen.getByText("अर्जदार हजर")).toBeInTheDocument();
    act(() => rec.say("अर्जदार हजर पूर्णविराम नवीन परिच्छेद पुढील तारीख", true));
    expect(screen.getByLabelText("Text")).toHaveValue("अर्जदार हजर.\n\nपुढील तारीख");
    expect(screen.getByText(/does not record or store any audio/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(screen.queryByText("Listening… speak now")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Insert" }));
    expect(onInsert).toHaveBeenCalledWith("अर्जदार हजर.\n\nपुढील तारीख");
  });

  it("explains microphone refusal and unsupported browsers", async () => {
    vi.stubGlobal("webkitSpeechRecognition", FakeRecognition);
    const { unmount } = render(<DictationPanel />);
    await userEvent.click(screen.getByRole("button", { name: /Start speaking/ }));
    act(() => FakeRecognition.last!.onerror?.({ error: "not-allowed" }));
    expect(screen.getByText(/Microphone permission was refused/)).toBeInTheDocument();
    unmount();
    vi.unstubAllGlobals();
    render(<DictationPanel />);
    expect(screen.getByText(/Dictation needs Chrome or Edge/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Start speaking/ })).toBeDisabled();
  });
});

const common = { "GET /notifications/unread-count/": { body: { unread: 0 } }, "GET /auth/me/": { body: meFixture() } };
const caps = { tools: [], ocr: { available: true, languages: ["eng", "hin", "mar"], engine: "tesseract" }, word_conversion: "builtin", limits: { max_file_mb: 20, max_files: 20, max_pages: 500, ocr_max_pages: 100 } };
const job = (over: object) => ({
  public_id: "j1", tool: "ocr", status: "done", progress: 100, params: {}, warnings: [], error_code: "", error_message: "",
  result_name: "scan (searchable).pdf", result_mime: "application/pdf", result_size: 2048, result_pages: 2, ocr_pages: 2, engine: "tesseract",
  inputs: [{ name: "scan.pdf", mime: "application/pdf", size: 1000, document: { public_id: "d1", title: "Plaint" }, version: 1 }],
  case: { public_id: "c1", title: "Patil vs. Joshi" }, can_save_version: true, created_at: "2026-12-03T10:00:00Z", started_at: null, finished_at: null,
  ...over,
});

describe("PDF tools page", () => {
  it("shows progress, OCR warnings, and saves a result as a new version", async () => {
    const { calls } = fakeApi({
      ...common,
      "GET /tools/capabilities/": { body: caps },
      "GET /tools/jobs/": { body: [
        job({ public_id: "j2", tool: "merge", status: "running", progress: 40, result_name: "", inputs: [{ name: "a.pdf", mime: "application/pdf", size: 10, document: null, version: null }], case: null, can_save_version: false }),
        job({ warnings: [{ code: "low_confidence", params: { pages: "2", threshold: 70 } }, { code: "confidence", params: { average: 64 } }] }),
      ] },
      "POST /tools/jobs/j1/save/": { status: 201, body: { target: "version", case: "c1" } },
    });
    await renderRoute("/app/tools?tool=ocr&version=v1&name=Plaint%20%C2%B7%20v1&mime=application/pdf");
    expect(await screen.findByText("From case files: Plaint · v1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Searchable PDF \(OCR\)/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(/Your original files are never changed/)).toBeInTheDocument();
    const bar = await screen.findByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuenow", "40");
    expect(screen.getByText(/Text recognition was uncertain on page\(s\) 2/)).toBeInTheDocument();
    const row = screen.getByText(/Searchable PDF \(OCR\): Plaint v1/).closest("li")!;
    await userEvent.click(within(row).getByRole("button", { name: "Save…" }));
    expect(within(row).getByLabelText("Save to")).toHaveValue("version");
    await userEvent.click(within(row).getByRole("button", { name: "Save" }));
    expect(await within(row).findByText("Saved to case files.")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/tools/jobs/j1/save/")?.body).toMatchObject({ target: "version" });
  });

  it("starts a job with the case file and the chosen OCR languages", async () => {
    let sent: FormData | null = null;
    fakeApi({
      ...common,
      "GET /tools/capabilities/": { body: caps },
      "GET /tools/jobs/": { body: [] },
      "POST /tools/jobs/": (init) => { sent = init?.body as FormData; return { status: 201, body: job({ status: "queued" }) }; },
    });
    await renderRoute("/app/tools?tool=ocr&version=v1&name=Plaint&mime=application/pdf");
    expect(await screen.findByText("Nothing processed yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("हिन्दी"));
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findByText(/Started/)).toBeInTheDocument();
    const form = sent as unknown as FormData;
    expect(form.get("tool")).toBe("ocr");
    expect(form.get("versions")).toBe("v1");
    expect(JSON.parse(String(form.get("params")))).toEqual({ languages: ["mar", "eng", "hin"] });
  });
});
