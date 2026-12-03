import { expect, test } from "@playwright/test";

import { login } from "./helpers";

// The e2e server seeds a synthetic platform admin (throwaway database).
test("admin turns on automatic sync, uploads an official document, and it becomes searchable and openable", async ({ page, browser }) => {
  test.setTimeout(120_000);
  // A small synthetic PDF made by the browser itself.
  const maker = await (await browser.newContext()).newPage();
  await maker.setContent(
    "<p>1. All petitions shall be filed online through the e-filing portal.</p>" +
    "<p>2. Hard copies are not needed for urgent mentioning before the vacation bench.</p>" +
    "<p>3. These synthetic directions apply from the date of issue.</p>",
  );
  const pdf = await maker.pdf();
  await maker.close();

  await login(page, "library.admin@e2e.test");
  await page.goto("/app/research/admin");
  await expect(page.getByRole("heading", { name: "Library administration" })).toBeVisible();

  await page.getByRole("checkbox", { name: "Sync sources automatically" }).check();
  await expect(page.getByRole("status").filter({ hasText: "Saved." }).first()).toBeVisible();

  const upload = page.locator("form").filter({ has: page.getByRole("button", { name: "Upload" }) });
  await upload.getByLabel("PDF file").setInputFiles({ name: "directions.pdf", mimeType: "application/pdf", buffer: pdf });
  await upload.getByLabel("Title").fill("E-filing practice directions (synthetic)");
  await upload.getByLabel("Licence / reuse basis").fill("Government of India");
  await upload.getByLabel("Where it came from").fill("Synthetic e2e upload");
  await upload.getByLabel("Document type").selectOption("circular");
  await upload.getByLabel("Issued by").fill("High Court (synthetic)");
  await upload.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByText(/Uploaded\. It is being processed/)).toBeVisible();
  await expect(page.locator("li").filter({ hasText: "Upload" }).filter({ hasText: "Done" }).first()).toBeVisible({ timeout: 30_000 });

  // Search other documents
  await page.goto("/app/research?type=documents");
  await page.getByLabel("Search for").fill("urgent mentioning");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByRole("link", { name: "E-filing practice directions (synthetic)" }).click();
  await expect(page.getByText("Source: Synthetic e2e upload")).toBeVisible();
  await expect(page.getByText(/Licence: Government of India/)).toBeVisible();
  const popup = page.waitForEvent("popup");
  await page.getByRole("button", { name: "Open the original PDF" }).click();
  await (await popup).close();
});
