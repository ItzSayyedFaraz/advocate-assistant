import { expect, test } from "@playwright/test";

import { linkFromEmail, login, PASSWORD } from "./helpers";

// One continuous story with synthetic people; each run uses fresh emails.
const run = Date.now();
const senior = { name: "Asha Kulkarni", email: `asha.${run}@example.test` };
const junior = { name: "Rohan Deshmukh", email: `rohan.${run}@example.test` };

test.describe.configure({ mode: "serial" });

test("advocate signs up, verifies email and logs in", async ({ page }) => {
  await page.goto("/signup");
  await page.getByLabel("I am").selectOption("advocate");
  await page.getByLabel("Full name").fill(senior.name);
  await page.getByLabel("Email").fill(senior.email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Confirm password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();

  // Logging in before verifying is refused.
  await page.goto("/login");
  await page.getByLabel("Email").fill(senior.email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("alert")).toContainText("Please verify your email first");

  await page.goto(await linkFromEmail(senior.email, "/verify-email"));
  await expect(page.getByText("Your email is verified")).toBeVisible();
  await login(page, senior.email);
  await expect(page.getByText("Not part of a chamber yet")).toBeVisible();
});

test("advocate fills profile; experience is computed, not typed", async ({ page }) => {
  await login(page, senior.email);
  await page.getByRole("link", { name: "Advocate profile" }).first().click();
  await page.getByLabel("Enrolment number").fill("MAH/1234/2015");
  await page.getByLabel("Enrolment date").fill("2015-06-20");
  await page.getByLabel("Family / matrimonial").check();
  await page.getByLabel("District and Sessions Court, Pune").check();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  await expect(page.getByText(/years since enrolment/)).toBeVisible();
  await expect(page.getByText("Not yet verified")).toBeVisible();

  await page.getByLabel("Enrolment certificate").setInputFiles({
    name: "certificate.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n% synthetic\n"),
  });
  await page.getByRole("button", { name: "Submit for verification" }).click();
  await expect(page.getByText("Verification pending")).toBeVisible();
});

test("advocate creates chamber and invites a junior who accepts", async ({ page, browser }) => {
  await login(page, senior.email);
  await page.getByRole("navigation").getByRole("link", { name: "Chamber" }).click();
  await page.getByLabel("Chamber name").fill("Kulkarni Chambers");
  await page.getByLabel("City").fill("Pune");
  await page.getByRole("button", { name: "Create chamber" }).click();
  await expect(page.getByRole("heading", { name: "Kulkarni Chambers" })).toBeVisible();

  await page.getByRole("navigation").getByRole("link", { name: "Team" }).click();
  await expect(page.getByRole("heading", { name: "Invite a junior or staff member" })).toBeVisible();
  await page.getByLabel("Email").fill(junior.email);
  await page.getByLabel("Name (optional)").fill(junior.name);
  await page.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByText("Invitation sent.")).toBeVisible();
  await expect(page.getByText(junior.name)).toBeVisible(); // in pending list

  // The junior opens the emailed link in their own browser.
  const juniorContext = await browser.newContext();
  const juniorPage = await juniorContext.newPage();
  await juniorPage.goto(await linkFromEmail(junior.email, "/invite/accept"));
  await expect(juniorPage.getByText(`${senior.name} has invited you to join "Kulkarni Chambers"`)).toBeVisible();
  await juniorPage.getByLabel("Password").fill(PASSWORD);
  await juniorPage.getByRole("button", { name: "Accept invitation" }).click();
  await expect(juniorPage.getByRole("heading", { name: `Welcome, ${junior.name}` })).toBeVisible();

  // The junior sees the team but cannot manage it.
  await juniorPage.getByRole("navigation").getByRole("link", { name: "Team" }).click();
  await expect(juniorPage.getByText(senior.name)).toBeVisible();
  await expect(juniorPage.getByRole("button", { name: "Suspend" })).toHaveCount(0);
  await expect(juniorPage.getByRole("navigation").getByRole("link", { name: "Activity log" })).toHaveCount(0);

  // The senior suspends the junior; the junior loses access.
  await page.reload();
  await page.getByRole("button", { name: "Suspend" }).click();
  await expect(page.getByText("Suspended", { exact: true })).toBeVisible();
  await juniorPage.reload();
  await expect(juniorPage.getByText(/access to this chamber is suspended/)).toBeVisible();

  // Everything above is in the activity log.
  await page.getByRole("navigation").getByRole("link", { name: "Activity log" }).click();
  await expect(page.getByText("Suspended a member")).toBeVisible();
  await expect(page.getByText("Accepted an invitation and joined")).toBeVisible();
  await juniorContext.close();
});
