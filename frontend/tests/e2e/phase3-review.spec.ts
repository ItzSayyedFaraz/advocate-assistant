import { expect, test, type Page } from "@playwright/test";

import { advocateWithChamber, isoDate, linkFromEmail, PASSWORD } from "./helpers";

async function apiPost(page: Page, path: string, data: object) {
  const csrf = (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  const r = await page.request.post(path, { data, headers: { "X-CSRFToken": csrf } });
  expect(r.ok(), `${path}: ${await r.text()}`).toBeTruthy();
  return r.json() as Promise<Record<string, unknown>>;
}

test("junior works on a copy, senior reviews side by side and merges; gated hearing outcome", async ({ page, browser }) => {
  test.setTimeout(120_000);
  await advocateWithChamber(page, "Meera Joshi", "Joshi Chambers");
  const types = await (await page.request.get("/api/v1/case-types/")).json() as { id: number; code: string }[];
  const civil = types.find((x) => x.code === "civil-suit")!;
  const created = await apiPost(page, "/api/v1/cases/", { title: "Patil vs. Joshi", case_type: civil.id, court: "district-pune" });
  const caseId = String(created.public_id);
  const juniorEmail = `rahul.${Date.now()}@example.test`;
  await apiPost(page, "/api/v1/chambers/current/invites/", { email: juniorEmail, full_name: "Rahul Deshmukh", role: "junior" });

  // Junior accepts the invitation in their own browser.
  const jctx = await browser.newContext();
  const junior = await jctx.newPage();
  await junior.goto(await linkFromEmail(juniorEmail, "/invite/accept"));
  await junior.getByLabel("Password").fill(PASSWORD);
  await junior.getByRole("button", { name: "Accept invitation" }).click();
  await expect(junior.getByRole("heading", { name: "Welcome, Rahul Deshmukh" })).toBeVisible();

  // 1. Senior assigns a task on the board.
  await page.goto("/app/tasks");
  await page.getByRole("button", { name: "New task" }).click();
  await page.getByLabel("Task", { exact: true }).fill("Draft written statement");
  await page.getByLabel("Deadline").fill(isoDate(3));
  await page.getByLabel("Priority").selectOption("high");
  await page.getByLabel("Assigned to").selectOption({ label: "Rahul Deshmukh" });
  await page.getByLabel("Find a case").fill("Patil");
  await page.getByLabel("Case", { exact: true }).selectOption({ label: `Patil vs. Joshi (${String(created.internal_ref)})` });
  await page.getByRole("button", { name: "Create task" }).click();
  await expect(page.getByRole("region", { name: "To do" }).getByRole("link", { name: "Draft written statement" })).toBeVisible();

  // 2. Senior writes the official version of a document.
  await page.goto(`/app/cases/${caseId}`);
  await page.getByLabel("New document title").fill("Written statement");
  await page.getByRole("button", { name: "Create document" }).click();
  await expect(page.getByRole("heading", { name: "Written statement" })).toBeVisible();
  await page.getByRole("button", { name: "Change official version" }).click();
  await page.getByRole("button", { name: "Add paragraph" }).click();
  await page.getByLabel("Paragraph 1").fill("श्री. रमेश पाटील यांचे लेखी म्हणणे.");
  await page.getByLabel("What did you change?").fill("Opening paragraph");
  await page.getByRole("button", { name: "Save new official version" }).click();
  await expect(page.getByText("श्री. रमेश पाटील यांचे लेखी म्हणणे.")).toBeVisible();

  // 3. Junior starts the task, works on their own copy, saves a version and submits it.
  await junior.goto("/app/tasks");
  await junior.getByRole("tab", { name: "My tasks" }).click();
  await junior.getByRole("link", { name: "Draft written statement" }).click();
  await junior.getByLabel("Existing case document").selectOption({ label: "Written statement" });
  await junior.getByRole("button", { name: "Work on it for this task" }).click();
  await expect(junior.getByRole("heading", { name: "Copy of Written statement" })).toBeVisible();
  await junior.getByRole("button", { name: "Edit", exact: true }).click();
  await junior.getByRole("button", { name: "Add paragraph below" }).click();
  await junior.getByLabel("Paragraph 2").fill("दावा मुदतबाह्य असल्याने क्षमा याचिका आवश्यक आहे.");
  await junior.getByLabel("What did you change?").fill("Added para on limitation");
  await junior.getByRole("button", { name: "Save version" }).click();
  await expect(junior.getByText("Added para on limitation")).toBeVisible();
  await junior.getByLabel("Note for the reviewer (optional)").fill("Please check");
  await junior.getByRole("button", { name: "Submit for review" }).click();
  await expect(junior.getByText("Submitted for review").first()).toBeVisible();

  // 4. Junior records a hearing outcome: it waits for the senior's approval.
  await junior.goto(`/app/cases/${caseId}`);
  await junior.getByRole("button", { name: "Add hearing date" }).click();
  await junior.getByLabel("Hearing date").fill(isoDate(-1));
  await junior.getByLabel("What happened").fill("Adjourned for evidence");
  await junior.getByRole("button", { name: "Save", exact: true }).click();
  await expect(junior.getByText(/Sent to the senior advocate for approval/)).toBeVisible();

  // 5. Senior reviews: side-by-side change in Marathi, paragraph comment, approve & merge.
  await page.goto("/app/reviews");
  await page.getByRole("link", { name: "Written statement", exact: true }).click();
  await expect(page.locator("ins", { hasText: "क्षमा याचिका" })).toBeVisible();
  await page.getByRole("button", { name: "Comment on this paragraph" }).last().click();
  await page.getByLabel("Add a comment").fill("Cite the Limitation Act section");
  await page.getByRole("button", { name: "Post comment" }).click();
  await expect(page.getByText("Cite the Limitation Act section")).toBeVisible();
  await page.getByRole("button", { name: "Approve & merge" }).click();
  await expect(page.getByText("Approved", { exact: true }).first()).toBeVisible();

  await page.goto("/app/reviews");
  await page.getByRole("link", { name: "Patil vs. Joshi" }).click();
  await expect(page.getByText("Adjourned for evidence")).toBeVisible();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByText("Approved", { exact: true }).first()).toBeVisible();

  // 6. The official version now has the junior's text, recorded as approved by the senior; the hearing is in the diary.
  await page.goto(`/app/cases/${caseId}`);
  await page.getByRole("link", { name: "Written statement", exact: true }).click();
  await expect(page.getByText("दावा मुदतबाह्य असल्याने क्षमा याचिका आवश्यक आहे.")).toBeVisible();
  await expect(page.getByText(/approved by Meera Joshi/).first()).toBeVisible();
  await page.goto(`/app/cases/${caseId}`);
  await expect(page.getByText("Adjourned for evidence")).toBeVisible();

  // 7. The task moved to "Approved / merged" on the board.
  await page.goto("/app/tasks");
  await expect(page.getByRole("region", { name: "Approved / merged" }).getByRole("link", { name: "Draft written statement" })).toBeVisible();
  await jctx.close();
});
