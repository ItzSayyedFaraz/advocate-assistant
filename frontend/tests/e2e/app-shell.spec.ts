import { expect, test } from "@playwright/test";

test("public home page shows status card and language switch persists", async ({ page }) => {
  await page.goto("/");
  // The first page of the whole run may wait for the dev server's first compile: allow longer.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Welcome to Advocate Assistant", { timeout: 20_000 });
  await expect(page.getByRole("heading", { name: "System status" })).toBeVisible();
  // Real backend: database is reachable (Redis may not be in local runs).
  await expect(page.getByText("Database")).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: "मराठी" }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "mr");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("ॲडव्होकेट असिस्टंटमध्ये आपले स्वागत आहे");
});

test("unknown URL shows not-found page", async ({ page }) => {
  await page.goto("/no-such-page");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
});
