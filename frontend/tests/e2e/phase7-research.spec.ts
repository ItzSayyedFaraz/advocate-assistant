import { expect, test } from "@playwright/test";

import { advocateWithChamber } from "./helpers";

// The e2e server seeds a small synthetic library (made-up judgments and a made-up act).
test("advocate searches judgments, reads paragraphs, highlights with a note, follows a topic and opens a mapped section", async ({ page }) => {
  test.setTimeout(90_000);
  await advocateWithChamber(page, "Rina Research", "Research Chambers");
  await page.goto("/app");
  await page.getByRole("link", { name: "Research" }).first().click();
  await expect(page.getByRole("heading", { name: "Research library" })).toBeVisible();

  await page.getByLabel("Search for").fill("oral tenancy proved");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("1 result")).toBeVisible();
  await expect(page.getByText(/Judgment dated 05-07-2023/)).toBeVisible();
  await page.getByRole("button", { name: /^Follow "oral tenancy proved"/ }).click();
  await expect(page.getByRole("status")).toContainText("Following");

  await page.getByRole("link", { name: "ASHA DEMO versus RAMESH SAMPLE" }).click();
  await expect(page.getByRole("heading", { name: "ASHA DEMO versus RAMESH SAMPLE" })).toBeVisible();
  await expect(page.getByText("printed as 2")).toBeVisible();
  await page.getByRole("button", { name: "Highlight paragraph 2" }).click();
  await page.getByLabel("Private note (only you can see it)").fill("Use for the tenancy point");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Your note: Use for the tenancy point")).toBeVisible();
  await expect(page.getByText("Highlighted")).toBeVisible();

  // Saved page lists the highlight and the followed topic
  await page.getByRole("link", { name: "Saved & followed" }).click();
  await expect(page.getByText("Your note: Use for the tenancy point")).toBeVisible();
  await expect(page.getByText("“oral tenancy proved”")).toBeVisible();

  // Bare acts: old section shows its new-code equivalent with the mapping source
  await page.getByRole("link", { name: "Bare acts" }).click();
  await page.getByRole("link", { name: "The Synthetic Old Code, 1900" }).click();
  await page.getByRole("link", { name: "Section 10 — Old cruelty rule" }).click();
  await expect(page.getByText("Corresponding sections in the new code")).toBeVisible();
  await expect(page.getByText(/Source of mapping: Synthetic e2e table/)).toBeVisible();
  await page.getByRole("link", { name: "Section 5 — Cruelty rule" }).click();
  await expect(page.getByText("Whoever is cruel shall be punished (synthetic text).")).toBeVisible();
});
