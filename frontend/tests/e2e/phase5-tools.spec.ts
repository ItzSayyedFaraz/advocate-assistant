import { expect, test, type Page } from "@playwright/test";

import { advocateWithChamber } from "./helpers";

async function apiPost(page: Page, path: string, data: object) {
  const csrf = (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  const r = await page.request.post(path, { data, headers: { "X-CSRFToken": csrf } });
  expect(r.ok(), `${path}: ${await r.text()}`).toBeTruthy();
  return r.json() as Promise<Record<string, unknown>>;
}

/** A "photo of a document": large printed text rendered to PNG (no text layer). */
async function scanImage(page: Page): Promise<Buffer> {
  const other = await page.context().newPage();
  await other.setViewportSize({ width: 1240, height: 600 });
  await other.setContent(`<body style="margin:60px;font:bold 64px Arial">VAKALATNAMA<br>CIVIL COURT PUNE</body>`);
  const png = await other.screenshot();
  await other.close();
  return png;
}

async function onePagePdf(page: Page, text: string): Promise<Buffer> {
  const other = await page.context().newPage();
  await other.setContent(`<h1>${text}</h1>`);
  const pdf = await other.pdf({ format: "A4" });
  await other.close();
  return pdf;
}

test("OCR a scan from case files, merge PDFs, phonetic typing and dictation into a draft", async ({ page }) => {
  test.setTimeout(180_000);
  // A fake browser speech engine: says one Marathi sentence with spoken commands.
  await page.addInitScript(() => {
    class FakeRecognition {
      lang = ""; continuous = false; interimResults = false;
      onresult: ((e: unknown) => void) | null = null; onerror: unknown = null; onend: (() => void) | null = null;
      start() {
        setTimeout(() => this.onresult?.({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: "अर्जदार हजर पूर्णविराम नवीन परिच्छेद पुढील तारीख" } }] }), 200);
      }
      stop() { this.onend?.(); }
      abort() { this.stop(); }
    }
    const w = globalThis as unknown as { SpeechRecognition: unknown; webkitSpeechRecognition: unknown };
    w.SpeechRecognition = FakeRecognition;
    w.webkitSpeechRecognition = FakeRecognition;
  });

  await advocateWithChamber(page, "Meera Joshi", "Joshi Chambers");
  const client = await apiPost(page, "/api/v1/clients/", { name: "Ramesh Patil", phone: "9876543210" });
  const types = await (await page.request.get("/api/v1/case-types/")).json() as { id: number; code: string }[];
  const created = await apiPost(page, "/api/v1/cases/", {
    title: "Patil vs. Joshi", case_type: types.find((x) => x.code === "civil-suit")!.id, court: "district-pune",
    clients: [{ client: client.public_id, role: "Plaintiff" }],
  });
  const caseId = String(created.public_id);

  // 1. Upload a photo of a document; it has no searchable text yet
  await page.goto(`/app/cases/${caseId}/files`);
  await page.getByLabel("Choose a file").setInputFiles({ name: "vakalatnama.png", mimeType: "image/png", buffer: await scanImage(page) });
  await page.getByLabel("Title").fill("Signed vakalatnama");
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await page.getByRole("button", { name: /^Signed vakalatnama/ }).click();

  // 2. Make it searchable (OCR) in the background; save the result as a new version
  await page.getByRole("link", { name: "Make searchable (OCR)" }).click();
  await expect(page.getByText(/From case files: Signed vakalatnama · v1/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Searchable PDF \(OCR\)/ })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Start" }).click();
  const ocrRow = page.getByRole("listitem").filter({ hasText: "Searchable PDF (OCR): Signed vakalatnama v1" });
  await expect(ocrRow.getByText("Done")).toBeVisible({ timeout: 90_000 });
  await expect(ocrRow.getByText(/Average recognition confidence/)).toBeVisible();
  await ocrRow.getByRole("button", { name: "Save…" }).click();
  await expect(ocrRow.getByLabel("Save to")).toHaveValue("version");
  await ocrRow.getByRole("button", { name: "Save", exact: true }).click();
  await ocrRow.getByRole("link", { name: "Case files" }).click();
  await page.getByLabel("Search").fill("VAKALATNAMA");
  await expect(page.getByRole("button", { name: /^Signed vakalatnama/ })).toBeVisible();
  await page.getByRole("button", { name: /^Signed vakalatnama/ }).click();
  await expect(page.getByText(/^v1 · vakalatnama\.png/)).toBeVisible(); // the original is kept
  await expect(page.getByText(/^v2 · vakalatnama \(searchable\)\.pdf/)).toBeVisible();

  // 3. Merge two PDFs in a chosen order and download the result
  await page.goto("/app/tools");
  await page.getByRole("button", { name: /Merge PDFs/ }).click();
  await page.getByLabel("Choose files").setInputFiles([
    { name: "annexure-b.pdf", mimeType: "application/pdf", buffer: await onePagePdf(page, "Annexure B") },
    { name: "annexure-a.pdf", mimeType: "application/pdf", buffer: await onePagePdf(page, "Annexure A") },
  ]);
  await page.getByRole("button", { name: "Move annexure-a.pdf up" }).click();
  await page.getByRole("button", { name: "Start" }).click();
  const mergeRow = page.getByRole("listitem").filter({ hasText: "Merge PDFs: annexure-a.pdf, annexure-b.pdf" });
  await expect(mergeRow.getByText("Done")).toBeVisible({ timeout: 60_000 });
  await expect(mergeRow.getByText(/annexure-a \(merged\)\.pdf · .* · 2 pages/)).toBeVisible();
  const download = page.waitForEvent("download");
  await mergeRow.getByRole("button", { name: "Download" }).click();
  expect((await download).suggestedFilename()).toBe("annexure-a (merged).pdf");

  // 4. Phonetic Marathi typing and dictation inside a draft
  await page.goto(`/app/cases/${caseId}`);
  await page.getByRole("button", { name: "New draft" }).click();
  await page.getByLabel("Draft title").fill("Note");
  await page.getByRole("button", { name: "Create draft" }).click();
  const editor = page.getByRole("textbox", { name: "Draft text" });
  await page.getByRole("button", { name: /Phonetic Marathi/ }).click();
  await editor.click();
  await page.keyboard.type("maa. nyayalay ");
  await expect(editor).toContainText("न्यायालय");
  await expect(page.getByRole("group", { name: "Other spellings" })).toBeVisible();
  await page.getByRole("button", { name: /Phonetic Marathi/ }).click(); // off again

  await page.getByRole("button", { name: /Dictate/ }).click();
  await page.getByRole("button", { name: /Start speaking/ }).click();
  await expect(page.getByLabel("Text", { exact: true })).toHaveValue("अर्जदार हजर.\n\nपुढील तारीख");
  await page.getByRole("button", { name: "Insert into draft at cursor" }).click();
  await expect(editor).toContainText("अर्जदार हजर.");
  await expect(editor.locator("p", { hasText: "पुढील तारीख" })).toBeVisible();
});
