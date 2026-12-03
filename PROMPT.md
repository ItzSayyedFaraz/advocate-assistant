# BUILD PROMPT — "Advocate Assistant" LegalTech Platform (India, Marathi-first)

> How to use this file
> 1. Create an empty folder, open it in VS Code, and save this file as `PROMPT.md` in the root.
> 2. Give your coding agent **Part A + Part B + only ONE phase from Part C** at a time.
>    Example message to the agent: *"Read PROMPT.md. Follow Part A and Part B. Do Phase 1 only. Stop and report when done."*
> 3. Test the phase yourself in the browser before starting the next phase.

---

## PART A — PERMANENT RULES (apply to every phase)

### A1. Who you are
You are a senior full-stack engineer building a real, working product for Indian advocates. Build working features with real database records. Never build fake screens, dummy buttons, or hard-coded statistics.

### A2. How you work
1. Before coding, read the existing repository and `docs/STATUS.md`. Never recreate the project from scratch or rewrite working modules.
2. Do **only the phase you are asked to do**. When done, **stop and report** (see A9). Do not start the next phase on your own.
3. Make small, safe changes. Run the tests after every meaningful change.
4. If something is unclear, make a sensible choice, write it in `docs/DECISIONS.md`, and continue. Ask me only for decisions involving law/compliance, security, money, or deleting data.
5. Never mark a feature "done" because the screen exists. Done = saved in database + permission checked on server + tests pass + loading/empty/error states work.

### A3. ZERO-COST development rule (very important)
During development, **everything must run free on my laptop**. Do not sign up for, or require, any paid service. Every external service must sit behind an *adapter* (an interface) with a free local version now and a paid version later.

| Need | Free now (development) | Paid later (when we scale) |
|---|---|---|
| Database | PostgreSQL + pgvector in Docker | Managed PostgreSQL in India region |
| Background jobs | Celery + Redis in Docker | Same, managed Redis |
| File storage | Local disk or MinIO in Docker (S3-compatible) | S3-compatible storage in India region |
| Email | Mailpit in Docker (catches all emails locally) | Brevo / Amazon SES / Zepto Mail |
| SMS / WhatsApp | (1) "Console" adapter that logs the message, and (2) **click-to-send links**: `https://wa.me/<number>?text=...` and `sms:` links that open the advocate's own phone with the message pre-filled — costs ₹0 | WhatsApp Cloud API / SMS gateway (DLT registered) |
| Speech-to-text | Browser Web Speech API (Chrome supports `mr-IN`, `hi-IN`, `en-IN`) | Sarvam / Google / self-hosted Indic model |
| OCR (searchable PDF) | Tesseract + OCRmyPDF with `eng`, `hin`, `mar` language packs | Paid OCR API if quality needs it |
| PDF tools | pypdf, pikepdf, img2pdf, Ghostscript, LibreOffice (headless) | Same |
| PDF export of drafts | Playwright/Chromium "print to PDF" (handles Marathi/Hindi letters correctly) | Same |
| DOCX export / PDF→Word | LibreOffice headless | Same |
| AI / LLM | **Ollama** running a small free open model on my laptop | Claude via Amazon Bedrock (Mumbai/Hyderabad region) or other provider |
| Embeddings (AI search) | Free multilingual open model (e.g. BGE-M3) run locally | Same or hosted |
| Legal data | Free public sources only (see Phase 8) | Licensed data later |
| Subscription payments | Razorpay **Test Mode** (free, no real money) | Razorpay / Cashfree live |
| Video consultation | A Jitsi meeting link generated per appointment (free) | Paid video SDK if needed |
| Hosting (pilot later) | Docker Compose locally | Indian cloud VM |
| Code & CI | GitHub free private repo + GitHub Actions | Same |

Rules for licences: use only open-source libraries with permissive licences (MIT, Apache-2.0, BSD). **Do not use AGPL libraries (for example PyMuPDF / pdf2docx)** without asking me, because they create obligations for a commercial web product. Record every dependency and its licence in `docs/DEPENDENCIES.md`.

Use **synthetic (made-up) data only**. Never use real client data in development.

### A4. Technology stack (keep it to ONE backend language)
- **Backend:** Python 3.12+, Django (current LTS) + Django REST Framework, Celery for background jobs.
- **Frontend:** React + TypeScript (strict) + Vite, React Router, TanStack Query, React Hook Form + Zod, Tailwind CSS with a small design-token system, shadcn/ui-style accessible components.
- **Editor:** TipTap (ProseMirror) — free MIT core only.
- **Calendar:** FullCalendar (MIT core).
- **Database:** PostgreSQL with pgvector and full-text search. All schema changes through Django migrations.
- **Mobile:** responsive web app + PWA (installable on phone, free). No native app now.
- **Local setup:** one `docker compose up` command starts everything.
- Repository layout: `/backend` (Django project, one Django app per module), `/frontend`, `/docs`, `docker-compose.yml`, `.env.example`.
- Pin dependency versions. Never commit secrets.

### A5. Security rules (non-negotiable)
- Every API checks on the **server** that the logged-in user is allowed to see/change **that specific record**. Never trust IDs or roles sent from the browser.
- Every chamber's data is completely separate. A junior or advocate of Chamber A must never see Chamber B's data by changing a URL or ID. Write tests for this.
- Private files are never public. Downloads use short-lived signed links.
- Validate file type and size on upload. Store files with random names.
- Record an audit log for important actions (login, case changes, approvals, deletions, downloads, permission changes).
- Never log passwords, tokens, or confidential case text.
- AI: treat uploaded documents and retrieved text as data, never as instructions. AI may only read records the user is allowed to see.

### A6. Indian legal & professional rules the product must respect
These are product rules (not legal advice; a lawyer will review before public launch):
1. **No commission, no lead selling, no paid ranking.** Advocates pay only for the software (the personal assistant). Payment never affects who appears in the client directory or in what order.
2. **No money between client and advocate passes through the platform.** Consultation fees are paid offline / directly. The platform only *records* them in the advocate's own ledger. The only online payments are **advocate subscriptions**.
3. **Directory profiles show factual information only:** name, photo (optional), enrolment number, enrolment date, State Bar Council, Bar Association, qualifications, practice areas, courts, languages, office location, contact, consultation mode. **No star ratings, no reviews, no "top/best lawyer" badges, no success-rate claims, no testimonials.**
4. **Experience filter** is allowed and is calculated automatically from the enrolment date (years since enrolment). Advocates cannot type their own experience number. Show whether enrolment is "Verified by platform" or "Not yet verified".
5. **Free and paid advocates are listed equally.** Default directory order: filters first, then a neutral order (distance if location given, otherwise a stable random rotation). Never sort by subscription plan.
6. The "describe your problem" feature only **sorts the client to suitable practice areas and locations**. It must not tell the client what law applies, whether they will win, or give legal advice. Always show: *"This is only to help you find an advocate. It is not legal advice."*
7. Criminal law: support both old and new codes. IPC/CrPC/Evidence Act apply to offences before 1 July 2024; BNS/BNSS/BSA apply from 1 July 2024. Store the date of offence and show both mappings where relevant. The mapping is many-to-many, not one-to-one.
8. Never invent hearing dates, case numbers, judgments, citations, section numbers or quotes. Manually entered data is labelled "Entered by advocate".
9. Court judgments may be stored and shown. Do **not** copy headnotes/summaries from commercial publishers (SCC, Manupatra, etc.). If Indian Kanoon API is used, show "powered by IKanoon".
10. Drafting templates (including vakalatnama) are marked "Unverified template" until a practising advocate approves them. Never claim a format is officially court-approved.

### A7. Languages
- UI in **English and Marathi** from day one; architecture ready for **Hindi** and others (all UI text in translation files — no hard-coded strings).
- Documents may mix English and Marathi/Hindi. Use Unicode Devanagari fonts (Noto Sans Devanagari / Noto Serif Devanagari, Mukta) bundled locally.
- All PDF output must render Marathi correctly (test that "श्री", "क्ष", "ज्ञ", "द्ध" display correctly in exported PDF).
- Dates in DD-MM-YYYY. Currency ₹ with Indian digit grouping (₹1,00,000).

### A8. Definition of done for every feature
Database + migration ✔ · server-side permission ✔ · API documented (OpenAPI) ✔ · frontend connected to real API ✔ · loading/empty/error states ✔ · Marathi + English text ✔ · automated tests incl. "other chamber cannot access" ✔ · `docs/STATUS.md` updated ✔.

### A9. Report at the end of each phase
Report in simple language:
1. What now works (step-by-step how I can test it in the browser).
2. Files/modules created or changed.
3. Database changes.
4. Tests run and the **actual** results.
5. Security checks done.
6. Anything not finished, broken, or blocked — and why.
7. What the next phase will do.

---

## PART B — PRODUCT DESCRIPTION (what we are building)

One platform, two doors:
- **Client door (free):** find an advocate, describe a problem, request an appointment, chat.
- **Advocate door (paid subscription, with a free plan):** a complete personal assistant for the advocate's practice and their juniors.

### B1. Roles
| Role | Can do |
|---|---|
| Client | Own profile, search advocates, describe problem, request appointments, chat, see documents an advocate shares with them |
| Advocate (chamber owner) | Everything in their chamber: cases, clients, hearings, juniors, tasks, approvals, documents, drafting, utilities, AI, library, forum, billing, settings |
| Junior advocate | Only cases/tasks assigned to them, with permissions set by the senior; cannot approve their own work |
| Staff (clerk/accounts) — optional | Only what the advocate explicitly allows |
| Platform admin | Verify advocates, support, moderation, plans, system settings. **Cannot read chambers' case files by default.** |
| Moderator | Forum reports and moderation only |

### B2. Client side
1. **Find an advocate:** filter by city/district, court, practice area (civil, criminal, family, property, consumer, labour, etc.), language, consultation mode (online/in-person), **years of experience (from enrolment date)**, verified status, available in next X days. Show free and paid advocates equally.
2. **Describe your problem:** client writes in English/Marathi/Hindi (or speaks — speech-to-text). The system suggests practice areas and location, asks 2–4 simple follow-up questions (where, when, what type), then shows matching advocates with a plain reason ("Practises family law at Pune District Court, speaks Marathi"). Disclaimer always shown. Client's description is shared only with advocates the client chooses.
3. **Request appointment:** pick advocate → consultation type → date/time from the advocate's real free slots → short note → submit. Slot is held briefly. **Advocate accepts, declines, or proposes another time** → client gets confirmation. No online payment. The advocate's consultation fee is displayed as information only ("Fee: ₹1,000, payable directly to the advocate").
4. **Chat:** each appointment/matter has a conversation thread: text, attachments, timestamps, read status; full history kept and searchable by the participants. Video link (Jitsi) for online consultations.
5. **Client dashboard:** upcoming/past appointments, messages, shared documents, hearing date updates the advocate chooses to share.

### B3. Advocate side — Personal Assistant
1. **Dashboard (home):** today's hearings, today's appointments, today's tasks and reminders, overdue items, pending junior submissions to review, recent case activity, outstanding fees, fees received this month, and counts: total cases, active, disposed (solved), pending, with outcome where recorded (allowed/dismissed/settled/withdrawn). All numbers calculated from real data. Filters: date range, court, case type, junior.
2. **Case register:** for each case — internal ID, court case number (CNR optional), title (e.g. "Patil vs. Joshi"), court, case type tag (civil/criminal/family/…, plus custom tags), **source tag: "From platform" or "Own client"**, client(s), opposite party & advocate, filing date, current stage, status, priority, next date, assigned juniors, fee agreed, notes/remarks, documents.
3. **Case stages & history (per date):** configurable stage list per case type (e.g. civil: Filing → Notice → Written Statement → Issues → Evidence → Arguments → Judgment → Decree/Execution; criminal: FIR → Investigation → Charge-sheet → Charge → Evidence → Arguments → Judgment). For every hearing date record: what happened, stage, order/outcome, next date, purpose of next date, uploaded order copy. This builds a **date-wise case diary / timeline** that can never be silently overwritten (changes are versioned).
4. **Reminders:** automatic reminders for next hearing dates, tasks and appointments (in-app + email; configurable: 7 days, 1 day, morning of). **Send date reminder to client** in one tap: pre-filled Marathi/English message opened in WhatsApp or SMS on the advocate's phone (free), or sent automatically later via paid API. Every reminder sent is logged in the case history.
5. **Clients:** client list with contact, language preference, linked cases, and **fees ledger**: fee agreed, payments received (date, amount, mode: cash/UPI/bank/cheque), expenses, outstanding balance, receipt PDF, payment reminder message. (Records only — no money flows through the platform.)
6. **Notes & files:** remarks per case and per hearing; upload PDFs, Word files, images; folders; version history; preview; search inside documents (OCR for scans).
7. **Search & sort:** by case number, party name, client, court, tag (civil/criminal/…), source (platform/own), stage, status, junior, next date; saved filters.
8. **Calendar:** hearings + appointments + tasks in one calendar (day/week/month); availability settings for client appointments (working hours, slot length, holidays, court days blocked).

### B4. Juniors & team (GitHub-style workflow)
1. Advocate creates a **chamber**, registers juniors (creates login or sends invite), sets each junior's permissions, can suspend/remove juniors and reassign their work.
2. **Assign** cases and tasks with deadline and priority.
3. **Activity board** (shared Kanban): columns *To do → In progress → Submitted for review → Changes requested → Approved/Merged → Done*; everyone in the chamber sees who is doing what. Each junior also has "My tasks".
4. **GitHub-style "commit → pull request → merge" for legal work:**
   - The **official version** of a case's documents and case records is the *main* version. Only the senior (or someone the senior allows) can change it directly.
   - When a junior works on a task (e.g. draft a written statement, record a hearing update), they work on their **own working copy** ("branch").
   - Each time they save a meaningful step, they **commit** with a short message ("Added para 5 on limitation"). Every commit is a saved, viewable version.
   - When finished, the junior clicks **Submit for review** ("pull request") with a note.
   - The senior sees a **side-by-side comparison of changes (works for Marathi text too)**, can comment on specific paragraphs, then: **Approve & merge** (becomes the official version, locked and recorded) or **Request changes** (goes back to the junior). Or **Reject**.
   - If the official version changed while the junior was working, the system warns of a **conflict** and lets the junior update their copy first.
   - A junior can never approve or merge their own submission.
   - The senior configures **approval rules**: which actions need approval (e.g. finalising drafts, adding hearing outcomes, sending messages to clients, recording payments) and which juniors may act directly.
   - Full history: who did what, when, which version, who approved.
5. **Activity tracking:** per-junior activity log and simple workload view (tasks open/overdue/completed this month).

### B5. Drafting & utilities
1. **Multilingual legal editor:** English, Marathi, Hindi; mixed text; headings, numbered paragraphs, tables, lists, find & replace, undo/redo, autosave, comments, version history and comparison; page setup (size A4/legal, margins, line spacing, font), header/footer, page numbers, advocate letterhead. Export **DOCX and PDF**, print.
2. **Court-format presets:** formatting presets per court (e.g. Bombay High Court, Maharashtra District Courts, Supreme Court) — paper size, margins, font, line spacing, cause-title block, verification block, signature block. Presets are editable and labelled "Unverified" until approved by a practising advocate.
3. **Marathi/Hindi typing:** works with phone/computer Marathi keyboards; plus phonetic typing (type "nyayalay" → "न्यायालय") as an optional editor feature (free open-source transliteration).
4. **Dictation (speech-to-text):** press mic, choose language (Marathi/Hindi/English), speak; text appears live; say or tap for new paragraph/full stop; edit; insert into a draft or create a new draft for a case. Clear recording indicator; no audio stored by default.
5. **Templates & downloads:** library of templates — **Vakalatnama**, applications, affidavits, legal notices, written statements, replies, petitions, agreements, letters — in English and Marathi. "Fill from case": automatically fills client name, parties, court, case number, advocate details. Advocate can save **own templates** and a personal **downloads area** (own letterhead, filled vakalatnamas, standard formats).
6. **PDF & document tools:** image(s) → PDF, merge PDFs, split, extract/reorder/rotate pages, compress, **searchable PDF (OCR, Marathi/Hindi/English)**, extract text from PDF, PDF → Word, Word → PDF. Large files processed in the background with progress bar. Originals always kept. Warn if OCR quality is low or conversion may change layout.

### B6. AI legal assistant & research library
1. **AI chat:** advocate describes the facts (typed or dictated, any of the 3 languages), optionally links a case and its documents, sets court/state and date of incident. The assistant returns: facts understood, missing facts to confirm, legal issues, **possibly applicable sections (with exact section text from the stored statute, old/new criminal code mapping where relevant)**, relevant judgments **from the library only**, each with citation/court/date and the exact paragraph used, counter-arguments, and next research steps.
   - **Every legal statement must link to a stored source.** If no source is found, say so. Never invent judgments, citations or sections. Show "Verified source" vs "AI summary" labels.
   - Save research to a case; export as PDF/DOCX.
   - Clear note: "AI output must be checked by the advocate before use."
2. **Research library:** search judgments (Supreme Court, High Courts) and bare acts by keyword, exact phrase, case name, citation, court, judge, date, statute & section; read judgment with paragraph numbers; bookmark, highlight, add notes, save into folders/cases; follow topics.
3. **Updates:** weekly and monthly digest of newly added judgments/acts on topics the advocate follows (shown in app and emailed). Show original judgment date separately from date added.
4. Journals/commentaries only if licensed later — build the slot, mark as "not available yet".

### B7. Advocate forum
1. Only verified advocates can post (others read-only or no access — configurable).
2. **News & judgment discussions:** a headline feed (headline + short own summary + link to original source — never copy news articles), and judgments from the library. Any advocate can start a discussion on a headline/judgment (e.g. "SC strikes down adultery provision — your view?").
3. Discussion: title, content, topic, court, tags, links to judgments, attachments; threaded comments; edit history.
4. **Agree / Disagree with a written reason** (a vote must include a short explanation); show counts and arguments on both sides; polls.
5. **Pinning:** each advocate may pin their own discussion to the top of a topic for a limited time (e.g. 1 active pin, 48 hours); moderators can pin site-wide.
6. Follow topics/advocates, bookmarks, notifications on replies/mentions, search.
7. Safety: report post, moderation queue, warnings, removal with reason, appeals; reminder not to post client-confidential information; votes are opinions, not legal correctness.

### B8. Subscriptions (the only online payments)
- Plans stored in database (not hard-coded): e.g. **Free**, **Solo**, **Pro**, **Chamber (team)**, **AI add-on**. Limits per plan: number of active cases, juniors, storage, AI queries/month, OCR pages/month.
- Subscribe/upgrade/downgrade/cancel; monthly or yearly; GST invoice PDF; payment history.
- Activate a plan **only after the payment webhook is verified on the server** (Razorpay test mode in development). Handle failed/duplicate/late webhooks.
- Limits enforced on the server. Subscription never affects directory visibility.

### B9. Admin console
Advocate verification (check uploaded enrolment certificate / ID; mark verified/rejected with reason), users and chambers, plans and limits, support tickets, forum moderation, content library management (ingestion jobs), templates review, notification templates, background job monitor, audit log search. Admins cannot open chamber case files unless the advocate grants support access (time-limited, logged).

### B10. Notifications
In-app, email; WhatsApp/SMS via free click-to-send links now, API later; browser push (PWA). User preferences; reminder intervals; no duplicates when jobs retry; delivery log.

---

## PART C — PHASES (give the agent ONE at a time)

Each phase must end with the A9 report. Do not continue to the next phase until I say so.

### Phase 0 — Setup & plan (no features yet)
- Create repository structure, Docker Compose (Postgres+pgvector, Redis, Mailpit, MinIO, backend, frontend, Celery worker + beat), `.env.example`, README with one-command setup.
- Django project with apps skeleton; React app with routing, layout, Marathi/English switcher, design tokens.
- Test setup: pytest (backend), Vitest + Playwright (frontend). GitHub Actions running tests.
- Write `docs/ARCHITECTURE.md` (with a Mermaid diagram), `docs/DATA_MODEL.md` (main tables and relationships for all of Part B), `docs/STATUS.md` (every Part B feature with ID and status), `docs/DECISIONS.md`, `docs/DEPENDENCIES.md`.
- **Stop and report.**

### Phase 1 — Accounts, chambers, juniors, permissions
- Sign up / login (email + password; email verification via Mailpit; password reset), logout, sessions; optional TOTP two-factor for advocates.
- Account types: client, advocate, junior, staff, admin, moderator.
- Advocate profile (factual fields only per A6.3) with enrolment date; upload enrolment certificate for verification.
- Chamber creation; senior registers/invites juniors and staff; permission settings per member; suspend/remove.
- Audit log infrastructure. Cross-chamber access tests.
- **Stop and report.**

### Phase 2 — Cases, clients, hearings, reminders, dashboard
- Clients (with fees ledger), cases (all B3.2 fields incl. type tags and source tag), configurable stages per case type, hearing diary per date with outcome and next date, notes, case timeline, search/filters/saved filters.
- Calendar (hearings, appointments, tasks). Reminder jobs (Celery beat) + in-app/email notifications + click-to-send WhatsApp/SMS client reminders with message templates in Marathi and English; reminders logged.
- Dashboard with real counts (define each metric in docs).
- Fees ledger: fee agreed, payments received, expenses, outstanding, receipt PDF (Marathi-safe).
- **Stop and report.**

### Phase 3 — Tasks, activity board, GitHub-style review & approvals
- Tasks with assignment, deadline, priority, comments, status history.
- Shared Kanban activity board + "My tasks" + workload view.
- Versioned records model: main version, working copies, commits with messages, submit for review, side-by-side diff (Unicode-safe), paragraph comments, approve & merge / request changes / reject, conflict warning, locked merged versions.
- Configurable approval rules (which actions by which juniors need approval). Juniors cannot approve own work (test this).
- **Stop and report.**

### Phase 4 — Documents, editor, templates, downloads
- Document workspace per case: upload, folders, tags, versions, preview, signed download links, file checks.
- TipTap editor with all B5.1 features, autosave, versions, comments, page setup, letterhead.
- Court-format presets (editable, "Unverified" label).
- Export DOCX (LibreOffice) and PDF (Chromium); test Marathi conjunct letters in output.
- Template library incl. Vakalatnama (English + Marathi), "fill from case", own templates, personal downloads area.
- Drafts use the Phase 3 commit/review/merge workflow.
- **Stop and report.**

### Phase 5 — Utilities: dictation, Marathi typing, PDF tools, OCR
- Dictation with browser speech API (mr-IN, hi-IN, en-IN) behind an adapter; insert into editor; new draft from dictation.
- Optional phonetic transliteration in the editor.
- PDF tools from B5.6 as background jobs with progress; OCR with Tesseract/OCRmyPDF (eng+hin+mar); low-confidence warnings; originals preserved.
- **Stop and report.**

### Phase 6 — Client directory, problem description, appointments, chat
- Public pages: home, find advocate, describe your problem, how it works, help, privacy policy, terms (draft text marked "to be reviewed by lawyer").
- Directory with filters incl. experience from enrolment date; neutral ordering per A6.5; equal listing of free and paid advocates (write a test proving plan does not affect order).
- Problem description → practice-area/location suggestions (AI adapter with Ollama; rule-based fallback) + disclaimer.
- Advocate availability settings; appointment request → accept/decline/propose new time; slot holding; no double booking (database constraint + test); reminders; Jitsi link for online consultations.
- Chat per appointment/matter: messages, attachments, read status, search.
- Client dashboard.
- Keep the whole public directory behind a **feature flag** (off by default) until the legal review is done.
- **Stop and report.**

### Phase 7 — Research library (data)
- Ingestion pipeline (background jobs) with source, URL, licence, date retrieved, date published, version.
- Free sources: Supreme Court and High Court judgments from public open datasets (e.g. the Indian High Court judgments open dataset, CC-BY-4.0); bare acts imported from India Code text (start with BNS, BNSS, BSA, IPC, CrPC, Indian Evidence Act, CPC, Constitution, Hindu Marriage Act, Specific Relief Act, Limitation Act, NI Act). Indian Kanoon API adapter optional (respect its attribution rule).
- IPC↔BNS, CrPC↔BNSS, Evidence Act↔BSA mapping table (many-to-many) with source of mapping noted.
- Paragraph-numbered storage, full-text search (Postgres), embeddings with pgvector, filters, bookmarks, notes, folders, follow topics, weekly/monthly digest job.
- Start with a small sample (e.g. a few thousand judgments) on the laptop; design for millions later.
- **Stop and report.**

### Phase 8 — AI legal assistant
- LLM adapter (Ollama now; Bedrock/others later), embeddings adapter, hybrid search (keyword + semantic) with reranking, permission-aware retrieval (only library + the advocate's own authorised case files).
- Answer format per B6.1; every claim linked to a stored paragraph/section; citation check against database before showing; "no source found" behaviour.
- Save to case, export, history.
- Evaluation set of 30+ test questions with expected sources; report accuracy and "unsupported claim" rate honestly. Prompt-injection tests (malicious text inside an uploaded document).
- **Stop and report.**

### Phase 9 — Forum
- Everything in B7: headline feed (admin-added headlines/links; RSS only for headline + link), discussions, threaded comments, agree/disagree with reason, polls, own-pin with limits, moderator pins, follows, bookmarks, notifications, reporting, moderation queue, edit history.
- **Stop and report.**

### Phase 10 — Subscriptions, plan limits, admin console
- Plans/limits in database, Razorpay test-mode subscriptions, webhook verification (signature + idempotency), GST invoice PDF, upgrade/downgrade/cancel, server-side limit enforcement, usage counters.
- Admin console per B9 incl. verification workflow, moderation, job monitor, audit search, time-limited support access.
- **Stop and report.**

### Phase 11 — Hardening for pilot
- Full regression run, security tests (cross-chamber, junior escalation, file access, forged webhooks, booking race), accessibility check, backup/restore script, production Docker config, deployment guide for a low-cost Indian VM, privacy & data-deletion features (export my data, delete my account), DPDP/CERT-In checklist in `docs/COMPLIANCE.md` with items "needs lawyer review".
- **Stop and report.**
