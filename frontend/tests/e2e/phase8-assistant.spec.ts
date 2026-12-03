import { expect, test } from "@playwright/test";

import { advocateWithChamber } from "./helpers";

// The e2e server seeds a small synthetic library and has no AI model switched on, so the
// assistant answers with library sources only (the real model is covered by the evaluation run).
test("advocate asks the assistant, gets labelled library sources, asks a follow-up and exports the research", async ({ page }) => {
  test.setTimeout(120_000);
  await advocateWithChamber(page, "Arjun Assistant", "Assistant Chambers");
  await page.goto("/app");
  await page.getByRole("link", { name: "AI assistant" }).first().click();
  await expect(page.getByRole("heading", { name: "AI legal assistant" })).toBeVisible();
  await expect(page.getByText(/AI output must be checked by the advocate before use/)).toBeVisible();
  await expect(page.getByText(/No AI model is switched on/)).toBeVisible();

  await page.getByLabel("Facts").fill("My client seeks anticipatory bail in a synthetic matter.");
  await page.getByLabel("Question (optional)").fill("Which judgments are relevant?");
  await page.getByRole("button", { name: "Start research" }).click();

  await expect(page.getByRole("heading", { name: "Which judgments are relevant?" }).first()).toBeVisible();
  const judgments = page.getByRole("region", { name: "Relevant judgments and documents" });
  await expect(judgments).toBeVisible({ timeout: 30_000 });
  await expect(judgments.getByText("Verified source").first()).toBeVisible();
  await expect(judgments.getByRole("link", { name: "STATE OF NOWHERE versus K. EXAMPLE" })).toBeVisible();
  await expect(judgments.getByText("The applicant seeks anticipatory bail in a synthetic matter.")).toBeVisible();
  await expect(page.getByText("Library sources only (no AI text)")).toBeVisible();

  // a follow-up question (searched together with the facts already given)
  await page.getByLabel("Ask a follow-up question").fill("Has the applicant shown a reasonable apprehension of arrest?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Has the applicant shown a reasonable apprehension of arrest?" })).toBeVisible();
  await expect(page.getByText("Preparing the answer…")).toHaveCount(0, { timeout: 30_000 });
  await expect(page.getByRole("region", { name: "Relevant judgments and documents" })).toHaveCount(2);

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export Word" }).click();
  expect((await download).suggestedFilename()).toMatch(/^research-.*\.docx$/);

  await page.getByRole("link", { name: "← AI legal assistant" }).click();
  await expect(page.getByRole("link", { name: "Which judgments are relevant?" })).toBeVisible();
});
