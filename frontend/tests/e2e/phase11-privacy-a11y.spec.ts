import { expect, test, type Page } from "@playwright/test";

import { a11yProblems } from "./a11y";
import { advocateWithChamber, login } from "./helpers";

async function check(page: Page, path: string, heading?: RegExp | string) {
  await page.goto(path);
  if (heading) await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  await page.waitForLoadState("networkidle");
  const problems = await a11yProblems(page);
  return problems.map((p) => `${path}: ${p}`);
}

test("main pages pass the basic accessibility check in English and Marathi", async ({ page, browser }) => {
  test.setTimeout(240_000);
  const problems: string[] = [];
  for (const [path, h] of [["/", "Welcome to Advocate Assistant"], ["/login", "Log in"], ["/signup", undefined],
    ["/how-it-works", undefined], ["/privacy", undefined]] as const) {
    problems.push(...(await check(page, path, h)));
  }

  await advocateWithChamber(page, "Meera Kulkarni", "Kulkarni Chambers");
  for (const path of ["/app", "/app/cases", "/app/clients", "/app/calendar", "/app/tasks", "/app/reviews", "/app/templates",
    "/app/tools", "/app/research", "/app/assistant", "/app/forum", "/app/subscription", "/app/settings", "/app/team",
    "/app/support", "/app/notifications", "/app/account", "/app/advocate-profile"]) {
    problems.push(...(await check(page, path)));
  }
  // Marathi: same checks with the other language
  await page.getByRole("button", { name: "मराठी" }).click();
  for (const path of ["/app", "/app/cases", "/app/account"]) problems.push(...(await check(page, path)));

  const admin = await (await browser.newContext()).newPage();
  await login(admin, "platform.admin@e2e.test");
  for (const path of ["/app/admin", "/app/admin?tab=plans", "/app/admin?tab=users"]) problems.push(...(await check(admin, path)));

  expect(problems, problems.join("\n")).toEqual([]);
});

test("an owner exports the chamber, asks to delete the account, sees the closing page and cancels", async ({ page, browser }) => {
  test.setTimeout(150_000);
  const run = Date.now();
  await advocateWithChamber(page, `Ravi Deshpande ${run}`, `Deshpande Chambers ${run}`);
  await page.goto("/app/account");

  // the owner must export the chamber first
  await expect(page.getByText(/First export the whole chamber above/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete my account…" })).toBeDisabled();
  await page.getByRole("button", { name: "Export the whole chamber" }).click();
  const download = page.getByRole("link", { name: /^Download \(/ });
  await expect(download).toBeVisible({ timeout: 60_000 });
  const zip = await page.request.get((await download.getAttribute("href"))!);
  expect(zip.headers()["content-type"]).toContain("application/zip");
  expect((await zip.body()).subarray(0, 2).toString()).toBe("PK");

  // personal export too
  await page.getByRole("button", { name: "Export my data" }).click();
  await expect(page.getByRole("link", { name: /^Download \(/ })).toHaveCount(2, { timeout: 60_000 });

  // a second browser of the same person will be logged out
  const other = await (await browser.newContext()).newPage();
  const email = await page.evaluate(async () => (await (await fetch("/api/v1/auth/me/")).json()).email as string);
  await login(other, email);

  await page.reload();
  await page.getByRole("button", { name: "Delete my account…" }).click();
  await page.getByLabel("Your password").fill("Synthetic-Pass-2024!");
  await page.getByLabel("Type DELETE to confirm").fill("DELETE");
  await page.getByRole("button", { name: "Delete my account", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your account is waiting to be deleted" })).toBeVisible();
  await expect(page.getByText(/will be erased on/)).toBeVisible();
  // only the closing page: the cases list is refused by the server
  const r = await page.request.get("/api/v1/cases/");
  expect(r.status()).toBe(403);
  await other.goto("/app");
  await expect(other).toHaveURL(/\/login/);

  await page.getByRole("button", { name: "Cancel deletion" }).click();
  await expect(page.getByRole("heading", { name: "Your account is waiting to be deleted" })).toHaveCount(0);
  await page.goto("/app/cases");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect((await page.request.get("/api/v1/cases/")).status()).toBe(200);
});

test("the app can be installed: manifest, icons and service worker files are served", async ({ request }) => {
  const manifest = await (await request.get("/manifest.webmanifest")).json();
  expect(manifest.start_url).toBe("/app");
  expect(manifest.icons.some((i: { purpose?: string }) => i.purpose === "maskable")).toBe(true);
  for (const icon of manifest.icons as { src: string }[]) expect((await request.get(icon.src)).ok()).toBe(true);
  const sw = await request.get("/sw.js");
  expect(await sw.text()).toContain("offline.html");
  expect((await request.get("/offline.html")).ok()).toBe(true);
});

test("the accessibility check itself finds planted problems", async ({ page }) => {
  await page.setContent(`<html><body><main><h1>One</h1><h3>Skipped a level</h3>
    <input type="text"><button></button><img src="x.png" width="10" height="10">
    <p id="d">a</p><p id="d">b</p><a href="/x" tabindex="2">Link</a>
    <p style="color:#bbb;background:#fff">Faint text</p></main></body></html>`);
  const found = (await a11yProblems(page)).join("\n");
  for (const want of ["no lang", "jumps from h1 to h3", "form field without a label", "button or link without a name",
    "image without alt", 'id "d" is used 2 times', "positive tabindex", "low contrast"]) {
    expect(found).toContain(want);
  }
});
