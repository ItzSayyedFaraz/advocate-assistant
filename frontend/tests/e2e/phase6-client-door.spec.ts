import { expect, test, type Page } from "@playwright/test";

import { PASSWORD, advocateWithChamber, linkFromEmail } from "./helpers";

async function call(page: Page, method: "post" | "put" | "patch", path: string, data: object) {
  const csrf = (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  const r = await page.request[method](path, { data, headers: { "X-CSRFToken": csrf } });
  expect(r.ok(), `${path}: ${await r.text()}`).toBeTruthy();
  return r.json() as Promise<Record<string, unknown>>;
}

async function clientAccount(page: Page, name: string): Promise<string> {
  const email = `${name.toLowerCase().replace(/\W+/g, ".")}.${Date.now()}@example.test`;
  await page.request.get("/api/v1/auth/csrf/");
  await call(page, "post", "/api/v1/auth/signup/", { email, password: PASSWORD, full_name: name, account_type: "client", preferred_language: "en" });
  const token = new URL(`http://x${await linkFromEmail(email, "/verify-email")}`).searchParams.get("token")!;
  await call(page, "post", "/api/v1/auth/verify-email/", { token });
  await call(page, "post", "/api/v1/auth/login/", { email, password: PASSWORD });
  return email;
}

test("client finds an advocate, books, chats; advocate accepts and gets a video link", async ({ browser }) => {
  test.setTimeout(120_000);
  // Advocate: listed (opt-in) with consultation hours every day 10:00-13:00
  const adv = await (await browser.newContext()).newPage();
  await advocateWithChamber(adv, "Meera Directory", "Directory Chambers");
  await call(adv, "patch", "/api/v1/advocate-profile/", {
    enrolment_number: "MAH/1234/2012", enrolment_date: "2012-06-01", district: "Pune", city: "Pune",
    practice_areas: ["family"], languages: ["mr", "en"], consultation_modes: ["online", "in_person"],
    contact_phone: "9876501234", consultation_fee: "800", listed_in_directory: true,
  });
  await call(adv, "put", "/api/v1/me/availability/", {
    rules: [0, 1, 2, 3, 4, 5, 6].map((d) => ({ weekday: d, start_time: "10:00", end_time: "13:00", slot_minutes: 30, modes: ["online", "in_person"] })),
  });
  await adv.goto("/app/availability");
  await expect(adv.getByRole("heading", { name: "Consultation hours" })).toBeVisible();

  // Client: describe the problem, get suggestions, see matching advocates
  const client = await (await browser.newContext()).newPage();
  await clientAccount(client, "Ramesh Client");
  await client.goto("/describe");
  await client.getByRole("combobox", { name: "Language" }).selectOption("mr");
  await client.getByLabel("Your problem").fill("माझ्या पतीने घटस्फोटाची नोटीस पाठवली आहे. पुणे");
  await client.getByRole("button", { name: "Suggest advocates" }).click();
  await expect(client.getByText(/Advocates who handle: Family/)).toBeVisible();
  await expect(client.getByText("हे फक्त योग्य वकील शोधण्यासाठी मदत आहे. हा कायदेशीर सल्ला नाही.")).toBeVisible();
  await client.getByRole("button", { name: "Save to share with an advocate" }).click();
  await expect(client.getByText(/Saved\. You can attach it/)).toBeVisible();
  await client.getByRole("button", { name: "Show matching advocates" }).click();
  await expect(client).toHaveURL(/\/find\?.*practice_area=family/);
  await client.getByRole("link", { name: "Meera Directory" }).click();

  // Book: pick the first free time, keep it, write a note, share the saved problem, send
  await expect(client.getByText(/Fee: ₹800, payable directly to the advocate/)).toBeVisible();
  await client.getByRole("button", { name: /^\d\d:\d\d$/ }).first().click();
  await client.getByRole("button", { name: /^Continue with/ }).click();
  await expect(client.getByRole("timer")).toContainText("kept for you");
  await client.getByLabel(/Short note/).fill("Need help with custody");
  await client.getByLabel("Share a saved problem description").selectOption({ index: 1 });
  await client.getByRole("button", { name: "Send request" }).click();
  await expect(client.getByText("Waiting for advocate")).toBeVisible();
  await client.getByLabel("Message", { exact: true }).fill("I have the marriage certificate.");
  await client.getByRole("button", { name: "Send", exact: true }).click();
  await expect(client.getByText("I have the marriage certificate.")).toBeVisible();

  // Advocate: sees the request, the shared problem and the message; accepts
  await adv.goto("/app/appointments");
  await adv.getByRole("link", { name: /Ramesh Client/ }).click();
  await expect(adv.getByText("माझ्या पतीने घटस्फोटाची नोटीस पाठवली आहे. पुणे")).toBeVisible();
  await expect(adv.getByText("I have the marriage certificate.")).toBeVisible();
  await adv.getByRole("button", { name: "Accept" }).click();
  await expect(adv.getByRole("link", { name: "Join video consultation" })).toHaveAttribute("href", /^https:\/\/meet\.jit\.si\/AdvocateAssistant-/);
  await adv.getByLabel("Message", { exact: true }).fill("Please bring it to the meeting.");
  await adv.getByRole("button", { name: "Send", exact: true }).click();
  await expect(adv.getByText("Please bring it to the meeting.")).toBeVisible();

  // Client: confirmed, contact details now shared, reply visible; dashboard shows it
  await client.reload();
  await expect(client.getByText("Confirmed")).toBeVisible();
  await expect(client.getByText("9876501234")).toBeVisible();
  await expect(client.getByText("Please bring it to the meeting.")).toBeVisible();
  await client.goto("/app");
  await expect(client.getByRole("heading", { name: "Upcoming appointments" })).toBeVisible();
  await expect(client.getByRole("link", { name: /Meera Directory/ }).first()).toBeVisible();
});
