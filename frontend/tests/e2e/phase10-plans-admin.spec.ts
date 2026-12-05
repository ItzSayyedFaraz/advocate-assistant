import { expect, test } from "@playwright/test";

import { advocateWithChamber, login } from "./helpers";

// Synthetic people only. The e2e server uses the simulated payment service: its events are signed
// test webhooks that go through the same verification and idempotency code as Razorpay's.
test("owner pays for a plan, asks for help and grants support access; the admin verifies and looks, read-only", async ({ page, browser }) => {
  test.setTimeout(150_000);
  const run = Date.now();
  const name = `Kavita Joshi ${run}`;
  const chamber = `Joshi Chambers ${run}`;
  await advocateWithChamber(page, name, chamber);
  await page.goto("/app");

  // 1. Profile and a verification request (the admin decides it below)
  await page.getByRole("link", { name: "Advocate profile" }).first().click();
  await page.getByLabel("Enrolment number").fill(`MAH/${run % 10000}/2016`);
  await page.getByLabel("Enrolment date").fill("2016-07-01");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  await page.getByLabel("Enrolment certificate").setInputFiles({
    name: "certificate.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n% synthetic\n"),
  });
  await page.getByRole("button", { name: "Submit for verification" }).click();
  await expect(page.getByText("Verification pending")).toBeVisible();

  // 2. Plan page: billing details first, then a simulated payment
  await page.getByRole("link", { name: "Plan" }).first().click();
  await expect(page.getByRole("heading", { name: "Plan and billing" })).toBeVisible();
  await expect(page.getByText("Test mode: payments here are simulated. No money is charged.")).toBeVisible();
  await page.getByLabel("Name on invoice").fill(chamber);
  await page.getByLabel("Address").fill("1 Synthetic Road, Pune");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Billing details saved.")).toBeVisible();
  await page.getByRole("button", { name: "Choose" }).first().click();
  await expect(page.getByRole("heading", { name: "Payment" })).toBeVisible();
  await page.getByRole("button", { name: "Simulate successful payment" }).click();
  await expect(page.getByText("Payment confirmed. The plan is active.")).toBeVisible();
  await page.getByRole("link", { name: "Back to plan and billing" }).click();
  await expect(page.getByText(/renews on/)).toBeVisible();
  await expect(page.getByRole("link", { name: "PDF", exact: true })).toBeVisible();
  const pdf = await page.request.get((await page.getByRole("link", { name: "PDF", exact: true }).getAttribute("href"))!);
  expect(pdf.headers()["content-type"]).toContain("application/pdf");

  // 3. A support request, then time-limited access for it
  await page.getByRole("link", { name: "Help & support" }).first().click();
  await page.getByLabel("Subject").fill("Hearing dates look wrong");
  await page.getByLabel("What happened?").fill("Two hearings show on the wrong day in the case list.");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Two hearings show on the wrong day in the case list.")).toBeVisible();
  await page.goto("/app/settings");
  await page.getByLabel("For request").selectOption({ label: "Hearing dates look wrong" });
  await page.getByLabel("Allow for").selectOption("4");
  await page.getByRole("button", { name: "Allow access" }).click();
  await expect(page.getByRole("button", { name: "Stop now" })).toBeVisible();

  // 4. The platform admin
  const admin = await (await browser.newContext()).newPage();
  await login(admin, "platform.admin@e2e.test");
  await admin.getByRole("link", { name: "Admin console" }).first().click();
  await expect(admin.getByRole("heading", { name: "Admin console" })).toBeVisible();
  await admin.getByRole("button", { name: "Verification", exact: true }).click();
  const req = admin.getByRole("listitem").filter({ hasText: name });
  await req.getByRole("button", { name: "Mark verified" }).click();
  await expect(admin.getByRole("listitem").filter({ hasText: name })).toHaveCount(0);

  await admin.getByRole("button", { name: "Support tickets", exact: true }).click();
  await admin.getByRole("link", { name: "Hearing dates look wrong" }).first().click();
  await admin.getByLabel("Reply to the user").fill("Thank you, we are looking at the case list now.");
  await admin.getByRole("button", { name: "Send", exact: true }).click();
  await expect(admin.getByText("Thank you, we are looking at the case list now.")).toBeVisible();
  await admin.getByRole("link", { name: "Open the support view" }).click();
  await expect(admin.getByRole("heading", { name: `Support view: ${chamber}` })).toBeVisible();
  await expect(admin.getByText(/Read only. Every look is recorded/)).toBeVisible();

  // 5. The owner sees the advocate is verified, the reply, and the logged look; then stops access
  await page.reload();
  await expect(page.getByText("viewed 1 time")).toBeVisible();
  await page.getByRole("button", { name: "Stop now" }).click();
  await expect(page.getByText("Stopped")).toBeVisible();
  await admin.reload();
  await expect(admin.getByRole("heading", { name: `Support view: ${chamber}` })).toHaveCount(0);
  await page.goto("/app/advocate-profile");
  await expect(page.getByText("Verified by platform", { exact: true })).toBeVisible();
});
