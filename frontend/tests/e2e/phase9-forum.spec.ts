import { expect, test, type Browser, type Page } from "@playwright/test";

import { login } from "./helpers";

// The e2e server seeds two verified advocates and a moderator (synthetic accounts).
async function as(browser: Browser, email: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await login(page, email);
  return page;
}

test("advocates discuss with reasons, a report is moderated with a reason and the author appeals", async ({ browser }) => {
  test.setTimeout(120_000);
  const title = `Bail conditions after the new code ${Date.now()}`;

  // 1. A verified advocate starts a discussion (the confidentiality confirmation is required)
  const asha = await as(browser, "forum.asha@e2e.test");
  await asha.getByRole("link", { name: "Forum" }).first().click();
  await expect(asha.getByRole("heading", { name: "Advocate forum" })).toBeVisible();
  await asha.getByRole("button", { name: "New discussion" }).click();
  // the list page has its own Topic filter: wait for the form before choosing
  await expect(asha.getByRole("heading", { name: "New discussion" })).toBeVisible();
  await asha.getByLabel("Topic").selectOption("criminal");
  await asha.getByLabel("Title").fill(title);
  await asha.getByLabel("Your text").fill("What conditions are courts imposing on anticipatory bail since the new code came in?");
  await asha.getByLabel("I confirm this post contains no client-confidential information.").check();
  await asha.getByRole("button", { name: "Publish" }).click();
  await expect(asha.getByRole("heading", { name: title })).toBeVisible();
  const url = asha.url();

  // 2. Another advocate agrees with a written reason, comments and reports the post
  const bhim = await as(browser, "forum.bhim@e2e.test");
  await bhim.goto(url);
  await expect(bhim.getByRole("heading", { name: title })).toBeVisible();
  await bhim.getByLabel("Your reason").fill("Courts are applying the triple test as before, with travel conditions.");
  await bhim.getByRole("button", { name: "Submit my view" }).click();
  await expect(bhim.getByRole("heading", { name: "Agree (1)" })).toBeVisible();
  await bhim.getByLabel("Add a comment").fill("In Pune sessions courts, passport deposit is common.");
  await bhim.getByRole("button", { name: "Post", exact: true }).click();
  await expect(bhim.getByText("In Pune sessions courts, passport deposit is common.")).toBeVisible();
  await bhim.getByRole("button", { name: "Report", exact: true }).first().click();
  await bhim.getByLabel("What is wrong?").selectOption("spam");
  await bhim.getByRole("button", { name: "Send report" }).click();
  await expect(bhim.getByText("Thank you. The moderators will look at it.")).toBeVisible();

  // the author is told about the new comment
  await asha.goto("/app/notifications");
  await expect(asha.getByText(`New comment on: ${title}`)).toBeVisible();

  // 3. The moderator removes it with a reason
  const mod = await as(browser, "forum.mod@e2e.test");
  await mod.goto("/app/forum/moderation");
  await expect(mod.getByRole("link", { name: title })).toBeVisible();
  await mod.getByLabel("Reason (shown to the author)").first().fill("Reads as advertising; please rephrase as a question.");
  await mod.getByRole("button", { name: "Remove" }).first().click();
  await expect(mod.getByText("Done.")).toBeVisible();

  // 4. Others no longer see it; the author sees the reason and appeals
  await bhim.goto(url);
  await expect(bhim.getByRole("heading", { name: title })).toHaveCount(0);
  await asha.goto(url);
  await expect(asha.getByText(/A moderator removed this discussion. Reason: Reads as advertising/)).toBeVisible();
  await asha.getByLabel("Appeal: why should this be restored?").fill("It is a genuine practice question, not an advert.");
  await asha.getByRole("button", { name: "Send appeal" }).click();
  await expect(asha.getByText("Your appeal is waiting for a moderator.")).toBeVisible();
});
