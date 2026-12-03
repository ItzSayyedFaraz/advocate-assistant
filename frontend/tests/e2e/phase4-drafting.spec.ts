import { readFileSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { advocateWithChamber } from "./helpers";

async function apiPost(page: Page, path: string, data: object) {
  const csrf = (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  const r = await page.request.post(path, { data, headers: { "X-CSRFToken": csrf } });
  expect(r.ok(), `${path}: ${await r.text()}`).toBeTruthy();
  return r.json() as Promise<Record<string, unknown>>;
}

const PDF = Buffer.from("%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n");

test("case files, Marathi vakalatnama from template, edit, publish, export Word and PDF", async ({ page }) => {
  test.setTimeout(120_000);
  await advocateWithChamber(page, "Meera Joshi", "Joshi Chambers");
  const client = await apiPost(page, "/api/v1/clients/", { name: "श्री. रमेश पाटील", phone: "9876543210" });
  const types = await (await page.request.get("/api/v1/case-types/")).json() as { id: number; code: string }[];
  const civil = types.find((x) => x.code === "civil-suit")!;
  const created = await apiPost(page, "/api/v1/cases/", {
    title: "Patil vs. Joshi", case_type: civil.id, court: "district-pune", court_case_number: "RCS 12/2025",
    opposite_party: "श्री. सुरेश जोशी", clients: [{ client: client.public_id, role: "Plaintiff" }],
  });
  const caseId = String(created.public_id);

  // 1. Case files: folder, upload, preview through a short-lived link
  await page.goto(`/app/cases/${caseId}/files`);
  await page.getByLabel("New folder").fill("Pleadings");
  await page.getByRole("button", { name: "Add folder" }).click();
  await expect(page.getByRole("button", { name: /^Pleadings/ })).toBeVisible();
  await page.getByLabel("Choose a file").setInputFiles({ name: "plaint.pdf", mimeType: "application/pdf", buffer: PDF });
  await page.getByLabel("Title").fill("Plaint");
  await page.getByLabel("Tags (comma separated)").fill("filed");
  await page.getByLabel("Folder", { exact: true }).selectOption({ label: "Pleadings" });
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await page.getByRole("button", { name: /^Plaint/ }).click();
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByTitle("Version 1")).toHaveAttribute("src", /\/api\/v1\/files\//);
  // A bad file is refused by its content, not its name
  await page.getByLabel("Choose a file").setInputFiles({ name: "evil.pdf", mimeType: "application/pdf", buffer: Buffer.from("MZ not a pdf") });
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await expect(page.getByText(/This type of file is not accepted here/)).toBeVisible();

  // 2. New draft from the Marathi vakalatnama skeleton; case details are filled in
  await page.goto(`/app/cases/${caseId}`);
  await page.getByRole("button", { name: "New draft" }).click();
  await page.getByLabel("Draft title").fill("वकीलपत्र");
  await page.getByLabel("Category").selectOption("vakalatnama");
  await page.getByLabel("Start from").selectOption({ label: "वकीलपत्र (आराखडा) — Unverified" });
  await expect(page.getByText(/Unverified template/)).toBeVisible();
  await page.getByRole("button", { name: "Create draft" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "वकीलपत्र" })).toBeVisible();
  const editor = page.getByRole("textbox", { name: "Draft text" });
  await expect(editor).toContainText("श्री. रमेश पाटील");
  await expect(editor).toContainText("RCS 12/2025");
  await expect(page.getByText(/Still to fill: .*\{\{advocate_address\}\}/)).toBeVisible(); // never invented

  // 3. Edit with the toolbar, save a version, publish as official
  await editor.click();
  await page.keyboard.press("Control+End");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Bold" }).click();
  await page.keyboard.type("क्षमा व ज्ञापन");
  await expect(editor.locator("strong", { hasText: "क्षमा व ज्ञापन" })).toBeVisible();
  await page.getByLabel("What did you change?").fill("Added note");
  await page.getByRole("button", { name: "Save version" }).click();
  await expect(page.getByText("Version saved.")).toBeVisible();
  await page.getByRole("button", { name: "Make this the official version" }).click();
  await expect(page.getByText("This is now the official version.")).toBeVisible();

  // 4. Page setup: Legal paper with page numbers
  await page.getByRole("button", { name: "Page setup" }).click();
  await page.getByLabel("Paper").selectOption("Legal");
  await page.getByLabel("Header text").fill("Joshi Chambers");
  await page.getByRole("button", { name: "Save", exact: true }).click();

  // 5. Export Word and PDF of the official version
  const wordPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Word (.docx)" }).click();
  const word = await wordPromise;
  expect(word.suggestedFilename()).toBe("वकीलपत्र.docx");
  expect(readFileSync(await word.path()).subarray(0, 2).toString()).toBe("PK");
  const pdfPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download PDF" }).click();
  const pdf = await pdfPromise;
  expect(readFileSync(await pdf.path()).subarray(0, 5).toString()).toBe("%PDF-");

  // 6. Versions are listed, and the template library marks built-ins as unverified
  await page.getByRole("button", { name: "Versions" }).click();
  await expect(page.getByText("Added note").first()).toBeVisible();
  await page.getByRole("navigation").getByRole("link", { name: "Templates" }).click();
  await expect(page.getByRole("button", { name: "Vakalatnama (skeleton)" })).toBeVisible();
});
