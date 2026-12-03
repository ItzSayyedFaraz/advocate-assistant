import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { advocateWithChamber, ddmmyyyy, isoDate } from "./helpers";

test("advocate runs a case: client, case, hearing diary, client reminder, fees and receipt", async ({ page }) => {
  test.setTimeout(90_000);
  await advocateWithChamber(page, "Meera Joshi", "Joshi Chambers");
  await page.goto("/app");
  await expect(page.getByText("Total cases")).toBeVisible();

  // 1. Client
  await page.getByRole("navigation").getByRole("link", { name: "Clients" }).click();
  await page.getByRole("button", { name: "Add client" }).click();
  await page.getByLabel("Full name").fill("श्री. रमेश पाटील");
  await page.getByLabel("Mobile").fill("98765 43210");
  await page.getByRole("button", { name: "Add client" }).click();
  await expect(page.getByRole("heading", { name: "श्री. रमेश पाटील" })).toBeVisible();

  // 2. Case
  await page.getByRole("navigation").getByRole("link", { name: "Cases" }).click();
  await page.getByRole("link", { name: "New case" }).click();
  await page.getByLabel("Case title").fill("Patil vs. Joshi");
  await page.getByLabel("Case type").selectOption({ label: "Civil suit" });
  await page.getByLabel("Court", { exact: true }).selectOption({ label: "District and Sessions Court, Pune" });
  await page.getByLabel("Court case number").fill("RCS 12/2025");
  await page.getByLabel("Add a client").fill("रमेश");
  await page.getByRole("button", { name: /श्री. रमेश पाटील/ }).click();
  await page.getByLabel("Fee agreed (₹)").fill("25000");
  await page.getByRole("button", { name: "Create case" }).click();
  await expect(page.getByRole("heading", { name: "Patil vs. Joshi" })).toBeVisible();
  await expect(page.getByText("Entered by advocate", { exact: false })).toBeVisible();

  // 3. Hearing diary: record today's hearing; next date is scheduled automatically
  const today = isoDate(0);
  const next = isoDate(14);
  await page.getByRole("button", { name: "Add hearing date" }).click();
  await page.getByLabel("Hearing date").fill(today);
  await page.getByLabel("Purpose", { exact: true }).fill("Evidence");
  await page.getByLabel("What happened").fill("PW1 examined in chief");
  await page.getByLabel("Next date", { exact: true }).fill(next);
  await page.getByLabel("Purpose of next date").fill("Cross-examination");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("heading", { name: `Next date: ${ddmmyyyy(next)}` })).toBeVisible();
  await expect(page.getByText(`${ddmmyyyy(next)} · Cross-examination`, { exact: true })).toBeVisible();

  // 4. Correct the recorded entry: a reason is required and the old version is kept
  await page.getByRole("button", { name: "Edit" }).last().click();
  await page.getByLabel("What happened").last().fill("PW1 examined in chief; documents exhibited");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Say why you are changing a recorded hearing.")).toBeVisible();
  await page.getByLabel("Reason for change").fill("Added exhibit details");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("button", { name: "Edited (2 versions)" }).click();
  await expect(page.getByText("PW1 examined in chief", { exact: true })).toBeVisible(); // version 1 still visible

  // 5. Send the next date to the client on WhatsApp (opens wa.me with Marathi text; costs nothing)
  await page.getByRole("button", { name: "Send date to client" }).first().click();
  // Never reach the real WhatsApp site from tests: answer wa.me locally.
  await page.context().route("https://wa.me/**", (route) => route.fulfill({ body: "ok" }));
  const popupPromise = page.waitForEvent("popup");
  await page.getByRole("button", { name: "Open in WhatsApp" }).click();
  const popup = await popupPromise;
  expect(popup.url()).toContain("wa.me/919876543210");
  await popup.close();
  await expect(page.getByText(new RegExp(`नमस्कार श्री. रमेश पाटील.*${ddmmyyyy(next)}`))).toBeVisible();
  await expect(page.getByText(/Date reminder prepared for/)).toBeVisible();

  // 6. Fees: record a payment and download the receipt PDF
  await page.getByRole("link", { name: "श्री. रमेश पाटील" }).click();
  await page.getByRole("button", { name: "Record payment" }).click();
  await page.getByLabel("Amount (₹)").fill("10000");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("₹15,000")).toBeVisible(); // outstanding = 25,000 − 10,000
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Receipt PDF" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("receipt-1.pdf");
  expect(readFileSync(await download.path()).subarray(0, 5).toString()).toBe("%PDF-");

  // 7. Dashboard and calendar reflect the real records
  await page.getByRole("navigation").getByRole("link", { name: "Home" }).click();
  await expect(page.getByText("Fees received in period")).toBeVisible();
  await expect(page.getByText("₹10,000", { exact: true })).toBeVisible();
  await page.getByRole("navigation").getByRole("link", { name: "Calendar" }).click();
  await expect(page.getByText("Patil vs. Joshi · Evidence")).toBeVisible();

  // 8. Marathi
  await page.getByRole("button", { name: "मराठी" }).click();
  await page.getByRole("navigation").getByRole("link", { name: "प्रकरणे" }).click();
  await expect(page.getByRole("heading", { name: "प्रकरणे" })).toBeVisible();
  await expect(page.getByText(`पुढील तारीख: ${ddmmyyyy(next)}`)).toBeVisible();
});
