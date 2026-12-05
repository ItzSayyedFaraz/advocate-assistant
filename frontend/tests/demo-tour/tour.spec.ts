import { test, type Page } from "@playwright/test";

/**
 * A guided video tour of the demo: every screen, with an on-screen caption explaining it.
 * Runs against the local demo filled by `python manage.py seed_demo` (see docs/DEMO_GUIDE.md).
 * One browser session is used for the whole tour, so the result is one continuous video.
 */

const PASSWORD = "Demo-Pass-2026!";
const SPEED = Number(process.env.TOUR_SPEED ?? "1"); // 0.5 = twice as fast

type Json = Record<string, unknown>;
const list = (x: unknown): Json[] => (Array.isArray(x) ? x : ((x as { results?: Json[] })?.results ?? [])) as Json[];

async function wait(page: Page, ms: number) {
  await page.waitForTimeout(ms * SPEED);
}

/** Full-screen title card between chapters. */
async function card(page: Page, title: string, subtitle: string) {
  await page.evaluate(([t, s]) => {
    document.getElementById("tour-card")?.remove();
    const el = document.createElement("div");
    el.id = "tour-card";
    el.setAttribute("aria-hidden", "true");
    el.style.cssText = "position:fixed;inset:0;z-index:2147483647;display:flex;flex-direction:column;align-items:center;"
      + "justify-content:center;background:#0f2a44;color:#fff;font:600 44px system-ui,sans-serif;text-align:center;padding:40px";
    el.innerHTML = `<div>${t}</div><div style="margin-top:18px;font:400 24px system-ui,sans-serif;max-width:900px;opacity:.9">${s}</div>`;
    document.body.appendChild(el);
  }, [title, subtitle]);
  await wait(page, 3500);
  await page.evaluate(() => document.getElementById("tour-card")?.remove());
}

/** Caption at the bottom of the screen; stays long enough to read. */
async function say(page: Page, title: string, text: string, extraMs = 0) {
  await page.evaluate(([t, s]) => {
    document.getElementById("tour-caption")?.remove();
    const el = document.createElement("div");
    el.id = "tour-caption";
    el.setAttribute("aria-hidden", "true");
    el.style.cssText = "position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:2147483647;width:min(1180px,94vw);"
      + "background:rgba(15,42,68,.94);color:#fff;border-radius:12px;padding:14px 20px;box-shadow:0 8px 30px rgba(0,0,0,.35);"
      + "font:400 19px/1.45 system-ui,sans-serif;pointer-events:none";
    el.innerHTML = `<div style="font-weight:700;font-size:21px;margin-bottom:4px;color:#ffd479">${t}</div><div>${s}</div>`;
    document.body.appendChild(el);
  }, [title, text]);
  const words = `${title} ${text}`.split(/\s+/).length;
  await wait(page, Math.max(4500, words * 300) + extraMs);
}

async function show(page: Page, path: string, title: string, text: string, opts: { scroll?: number; extra?: number } = {}) {
  try {
    await page.goto(path);
    await page.waitForLoadState("networkidle", { timeout: 20_000 }).catch(() => undefined);
    await wait(page, 600);
    await say(page, title, text, opts.extra ?? 0);
    for (let i = 0; i < (opts.scroll ?? 0); i++) {
      await page.mouse.wheel(0, 420);
      await wait(page, 1600);
    }
  } catch (err) {
    console.log(`skipped ${path}: ${String(err).slice(0, 120)}`);
  }
}

async function api(page: Page, path: string): Promise<unknown> {
  return page.evaluate(async (p) => {
    const r = await fetch(`/api/v1/${p}`, { credentials: "same-origin" });
    return r.ok ? r.json() : null;
  }, path);
}

async function loginAs(page: Page, email: string, who: string) {
  await page.context().clearCookies();
  await page.goto("/login");
  await page.getByRole("button", { name: "English" }).click(); // the Marathi chapter may have switched it
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await say(page, `Log in as ${who}`, `Email ${email} - every demo account uses the password ${PASSWORD}`);
  await page.getByRole("button", { name: /Log in|लॉग इन/ }).click();
  await page.waitForURL(/\/app/, { timeout: 180_000 }); // password checks are slow on a busy laptop
  await page.waitForLoadState("networkidle").catch(() => undefined);
}

test("demo tour", async ({ page }) => {
  // ------------------------------------------------------------------ 0. public site
  await page.goto("/");
  await card(page, "Advocate Assistant - demo tour", "A practice manager for Indian advocates, Marathi first. Every name, case and document here is synthetic.");
  await show(page, "/", "Home page", "Public welcome page. The language button (English / मराठी) switches the whole app, including emails and documents.");
  await show(page, "/how-it-works", "How it works", "A plain explanation for advocates and clients of what the platform does and does not do.", { scroll: 2 });
  await show(page, "/find", "Find an advocate (public directory)", "Clients search verified advocates by district, practice area and language. The order is neutral: plans and payments never move anyone up.", { scroll: 1 });
  await show(page, "/describe", "Describe your problem", "A client writes the problem in their own words (Marathi or English); the platform suggests the kind of advocate to look for. It is guidance, not legal advice.");
  try {
    const box = page.getByRole("textbox").first();
    await box.fill("माझ्या भावांसोबत वडिलोपार्जित जमिनीच्या वाटणीचा वाद आहे. सातारा");
    await page.getByRole("button", { name: /Suggest|Find|Next|सुचवा|पुढे/ }).first().click();
    await wait(page, 2500);
    await say(page, "Suggestions", "Here a partition dispute written in Marathi is matched to property / civil advocates near Satara.");
  } catch { /* optional */ }

  // ------------------------------------------------------------------ 1. senior advocate
  await card(page, "1. Senior advocate (chamber owner)", "Adv. Meera Joshi runs Joshi Chambers with two juniors and a clerk.");
  await loginAs(page, "senior@demo.test", "the senior advocate");
  await show(page, "/app", "Dashboard", "Today's hearings, the next 7 days, past hearings whose diary is not yet updated, today's tasks and appointments, work waiting for review and fees received - all in one place.", { scroll: 2 });
  await show(page, "/app/cases", "Cases", "Every matter of the chamber with court, stage, next date and status. Search, filter (active / pending / disposed), and saved filters such as 'Urgent matters'.", { scroll: 1 });
  const cases = list(await api(page, "cases/?q=Gaikwad"));
  const gaikwad = cases.find((c) => String(c.title).includes("Municipal")) ?? cases[0];
  if (gaikwad) {
    const id = String(gaikwad.public_id);
    await show(page, `/app/cases/${id}`, "Inside a case", "Parties, court numbers (CNR), stage, assigned juniors, agreed fee, hearing diary with what happened at each date, notes and a full timeline.", { scroll: 3 });
    await show(page, `/app/cases/${id}/files`, "Case files", "Folders (Pleadings, Evidence, Orders), every upload kept as versions, archived files, and text read by OCR from scanned pages so they can be searched.", { scroll: 1 });
  }
  await show(page, "/app/calendar", "Calendar", "Hearing dates and task deadlines (amber) by month, week or list. Clients get hearing reminders 3 days, 1 day and on the day (a chamber setting).");
  const clients = list(await api(page, "clients/?q=Gaikwad"));
  await show(page, "/app/clients", "Clients", "Client list with contact details and preferred language (Marathi or English).");
  if (clients[0]) {
    await show(page, `/app/clients/${String(clients[0].public_id)}`, "Client fees ledger", "Fees agreed, payments with printable receipts, expenses and the balance. One click sends a polite payment reminder through WhatsApp or SMS.", { scroll: 2 });
  }
  await show(page, "/app/tasks", "Tasks board", "To do, in progress, submitted for review, changes requested, done. Juniors' work needs the senior's approval before it is done; overdue tasks are marked.", { scroll: 1 });
  await show(page, "/app/reviews", "Reviews", "Work submitted by juniors waits here: task submissions, edited drafts and changes to case documents.");
  const reviews = list(await api(page, "reviews/"));
  const pending = reviews.find((r) => String(r.status ?? "").includes("open") || String(r.status ?? "").includes("pending")) ?? reviews[0];
  if (pending) {
    await show(page, `/app/reviews/${String(pending.public_id)}`, "Side-by-side review", "The senior sees exactly what changed, paragraph by paragraph, comments on a paragraph, then approves (merges) or asks for changes with a reason. Nobody can approve their own work.", { scroll: 2 });
  }
  await show(page, "/app/templates", "Templates", "Built-in Marathi and English skeletons (vakalatnama, notice, reply, affidavit...) and the chamber's own templates. A template is marked 'unverified' until an advocate approves it.");
  if (gaikwad) {
    const drafts = list(await api(page, `cases/${String(gaikwad.public_id)}/drafts/`));
    if (drafts[0]) {
      await show(page, `/app/drafts/${String(drafts[0].public_id)}`, "Draft editor", "A Marathi vakalatnama filled from the case details, on the chamber letterhead and court paper size. Export to Word or PDF; every saved version is kept.", { scroll: 1 });
    }
  }
  await show(page, "/app/downloads", "Downloads", "Your personal shelf: letterheads, saved drafts and tool results.");
  await show(page, "/app/tools", "PDF tools and OCR", "Merge, split, rotate, compress PDFs, images to PDF, and OCR in Marathi, Hindi and English. Results can be saved straight into a case.");
  await show(page, "/app/dictation", "Dictation and Marathi typing", "Speak in Marathi or English and the text appears (browser speech). Phonetic typing turns 'namaskar' into नमस्कार.");
  await show(page, "/app/appointments", "Appointments", "Requests from clients who found you in the directory: accept, decline with a reason, or propose another time. Accepted online meetings get a video link.");
  await show(page, "/app/availability", "Availability", "Weekly consultation hours, slot length, online / in person, and days off (a family function is already marked).");
  const threads = list(await api(page, "chats/"));
  if (threads[0]) {
    await show(page, `/app/messages/${String(threads[0].public_id)}`, "Messages", "A private chat with each client who booked you, with file sharing and read marks. Notifications never contain the message text.");
  }
  await show(page, "/app/research", "Research library", "Search over two thousand public judgments and bare acts, read paragraph by paragraph, and bookmark into folders.");
  try {
    await page.getByRole("searchbox").first().fill("cheque dishonour");
    await page.keyboard.press("Enter");
    await wait(page, 2500);
    await say(page, "Search results", "Results show the court, date and the matching paragraph. Only public sources are used - no commercial headnotes.");
  } catch { /* optional */ }
  await show(page, "/app/research/acts", "Bare acts", "Section-by-section text of the acts in the library (here the Bharatiya Nyaya Sanhita), each section linkable from answers and drafts.");
  await show(page, "/app/research/saved", "Saved research", "Bookmarks in folders ('Cheque bounce', 'Bail') with your notes, and topics you follow for new judgments.");
  const sessions = list(await api(page, "ai/sessions/"));
  await show(page, "/app/assistant", "AI legal assistant", "Ask a question in plain words. Every statement in the answer is tied to a library source or clearly marked 'no source'. It runs on a free local model; nothing leaves the server.");
  if (sessions[0]) {
    await show(page, `/app/assistant/${String(sessions[0].public_id)}`, "An answer with sources", "Each statement is labelled with its source. Mark a source useful or wrong, or report a missing law - that feedback improves the assistant (only if the owner agrees).", { scroll: 2 });
  }
  await show(page, "/app/forum", "Advocates' forum", "Discussions by topic, news headlines, a poll, and pinned posts. Only verified advocates can post; agreeing or disagreeing needs a written reason.", { scroll: 1 });
  const discussions = list(await api(page, "forum/discussions/"));
  const debate = discussions.find((d) => String(d.title).includes("Interim")) ?? discussions[0];
  if (debate) {
    await show(page, `/app/forum/discussions/${String(debate.public_id)}`, "A reasoned debate", "Agree / disagree with reasons, threaded replies with mentions, edit history, bookmarks and reports. Posting requires confirming there is no client-confidential information.", { scroll: 2 });
  }
  await show(page, "/app/team", "Team", "Members and their roles: senior, junior advocates and staff. Invite by email (one invitation is waiting) and switch each permission on or off.", { scroll: 1 });
  await show(page, "/app/settings", "Chamber settings", "Which junior actions need approval, reminder days, client message wording, sharing AI feedback, and support access for the help desk.", { scroll: 3 });
  await show(page, "/app/audit", "Activity log", "Who did what and when, for the whole chamber - including every time platform support looked at the case list.");
  await show(page, "/app/subscription", "Plan and billing", "The current plan, usage against its limits, GST invoices to download and payment history. Payments in the demo are simulated: no money moves.", { scroll: 2 });
  await show(page, "/app/advocate-profile", "Public profile", "The factual profile clients see: practice areas, languages, experience, fee, verification badge. No ratings or 'best lawyer' claims.");
  await show(page, "/app/notifications", "Notifications", "Everything that needs attention: tasks assigned, reviews, appointments, forum replies, support answers.");
  await show(page, "/app/support", "Help and support", "Raise a ticket with the platform team and read their replies. The form warns never to paste client details.");
  await show(page, "/app/account", "Account, privacy and security", "Password, two-factor login, sessions, export all your data as a ZIP, or delete the account (30 days to change your mind).", { scroll: 3 });
  try {
    await page.goto("/app");
    await page.getByRole("button", { name: "मराठी" }).click();
    await wait(page, 1500);
    await say(page, "मराठी", "The same dashboard in Marathi. Every screen, message and email is available in both languages.");
    await page.getByRole("button", { name: "English" }).click();
  } catch { /* optional */ }

  // ------------------------------------------------------------------ 2. junior advocate
  await card(page, "2. Junior advocate", "Adv. Rahul Deshmukh sees only the cases given to him.");
  await loginAs(page, "junior@demo.test", "a junior advocate");
  await show(page, "/app", "Junior's dashboard", "My tasks with deadlines, my hearings and work sent back with changes requested.", { scroll: 1 });
  await show(page, "/app/tasks", "Working on tasks", "The junior moves cards along the board and submits work for review. They cannot mark reviewed work as done themselves.");
  await show(page, "/app/cases", "Only assigned cases", "Juniors see the matters they are assigned to - other cases of the chamber are invisible, checked on the server.");

  // ------------------------------------------------------------------ 3. clerk
  await card(page, "3. Staff (clerk)", "Ganesh Pawar helps with filing and court fees.");
  await loginAs(page, "clerk@demo.test", "the clerk");
  await show(page, "/app", "Staff view", "Staff work inside the chamber with only the permissions the senior switched on (fees and client details can be hidden). The advocates' forum is not shown to staff.");

  // ------------------------------------------------------------------ 4. client
  await card(page, "4. Client", "Ramesh Patil booked Adv. Meera Joshi through the directory.");
  await loginAs(page, "client@demo.test", "a client");
  await show(page, "/app", "Client's home", "Upcoming appointments, messages and shared files - nothing from the chamber's internal work.");
  await show(page, "/app/appointments", "My appointments", "Requested, accepted (with the video link), a new time proposed by the advocate, declined and cancelled requests.");
  const cthreads = list(await api(page, "chats/"));
  if (cthreads[0]) await show(page, `/app/messages/${String(cthreads[0].public_id)}`, "Chat with the advocate", "The client sends documents and questions; the advocate shared a checklist PDF.");
  const advs = list(await api(page, "directory/advocates/"));
  if (advs[0]) await show(page, `/advocates/${String(advs[0].public_id)}`, "Book a consultation", "Free slots for the next two weeks. A slot is held for a few minutes while the client writes the request, so two people cannot book it.", { scroll: 1 });

  // ------------------------------------------------------------------ 5. moderator
  await card(page, "5. Forum moderator", "Keeps the forum professional and free of client details.");
  await loginAs(page, "moderator@demo.test", "a moderator");
  await show(page, "/app/forum/moderation", "Moderation queue", "Reports grouped by post, removals with a written reason, warnings, site pins and appeals. An appeal is decided by a different moderator.", { scroll: 2 });

  // ------------------------------------------------------------------ 6. platform admin
  await card(page, "6. Platform admin", "Runs the platform - but cannot read chamber files.");
  await loginAs(page, "admin@demo.test", "the platform admin");
  const tabs: [string, string, string][] = [
    ["overview", "Admin overview", "Users, chambers, active plans, open tickets and failed background jobs at a glance."],
    ["verification", "Advocate verification", "Kiran More's enrolment certificate waits for a decision. Rejecting needs a reason that the advocate is told."],
    ["users", "Users", "Search users, deactivate with a reason (every session ends at once)."],
    ["chambers", "Chambers", "Each chamber's plan and size - but no case content."],
    ["plans", "Plans and billing", "Prices, limits per plan and the platform's invoice details. The real prices are set by the owner before launch."],
    ["tickets", "Support tickets", "Answer chambers' questions; replies notify the person."],
    ["templates", "Template review", "Mark built-in templates reviewed or needing changes."],
    ["emails", "Email texts", "Edit system emails (password reset, reminders...) in English and Marathi; unknown placeholders are refused."],
    ["jobs", "Background jobs", "OCR, PDF tools, AI answers, emails and payment webhooks - failures show here."],
    ["audit", "Audit log", "Every admin action is recorded and searchable."],
    ["support", "Support access", "Joshi Chambers gave the help desk 48 hours of read-only access to the case list; each look is logged for the owner."],
    ["feedback", "AI feedback", "Signals shared by chambers who agreed: which sources were useful or wrong, which law was missing - never client text."],
  ];
  for (const [tab, title, text] of tabs) await show(page, `/app/admin?tab=${tab}`, title, text, { scroll: tab === "plans" ? 1 : 0 });
  await show(page, "/app/research/admin", "Library administration", "Sources, automatic sync from official sites, uploads of official documents, and the AI model settings.", { scroll: 1 });

  await page.goto("/");
  await card(page, "That's the tour", "Read docs/DEMO_GUIDE.md for every login and things to try yourself. All demo data is synthetic.");
});
