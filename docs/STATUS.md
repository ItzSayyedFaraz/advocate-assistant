# Status — Advocate Assistant

Last updated: 04-12-2026 (end of Phase 9)

Status values: **Not started** · **In progress** · **Done** (Done = saved in DB + server permission + tests pass + loading/empty/error states + en/mr text, per PROMPT.md A8).

## Phase 0 — Foundation

| ID | Item | Status | Notes |
|---|---|---|---|
| P0.1 | Repository structure (`/backend`, `/frontend`, `/docs`) | Done | |
| P0.2 | Docker Compose (Postgres+pgvector, Valkey/Redis, Mailpit, backend, worker, beat, frontend) | Written, **not run** | Docker is not installed on the dev laptop (see DECISIONS D-006). MinIO removed in Phase 4 (D-067) |
| P0.3 | `.env.example`, README one-command setup | Done | |
| P0.4 | Django project, 22 module apps, settings, Celery, OpenAPI, health endpoint | Done | `/api/v1/health/`, `/api/docs/` |
| P0.5 | Custom user model (minimal) | Done | Needed before first migration (D-005) |
| P0.6 | React app: routing, layout, en/mr switcher, design tokens, local Devanagari fonts | Done | |
| P0.7 | Tests: pytest, Vitest, Playwright; GitHub Actions | Done | 3/3 Playwright passed locally; CI not yet run on GitHub (no remote) |
| P0.8 | Docs: ARCHITECTURE, DATA_MODEL, STATUS, DECISIONS, DEPENDENCIES | Done | |

## Phase 1 — Accounts, chambers, juniors, permissions

| ID | Item | Status | Notes |
|---|---|---|---|
| P1.1 | Sign up (advocate / client), email verification, resend | Done | Non-enumerating responses (D-023) |
| P1.2 | Login / logout, sessions, log out other devices, lockout after 10 failures | Done | Session epoch (D-025) |
| P1.3 | Password reset (1-hour link) and change | Done | |
| P1.4 | Optional TOTP 2FA + recovery codes (non-client accounts) | Done | Secret encrypted (D-024, D-026) |
| P1.5 | Account types: client, advocate, junior, staff, admin, moderator | Done | Admin via `createsuperuser`; moderator set in Django admin |
| P1.6 | Advocate profile (factual fields only), experience computed from enrolment date | Done | No rating/review/badge fields exist; test asserts this. Photo → Phase 6 (D-030) |
| P1.7 | Enrolment certificate upload + verification status | Done | Admin decision in Django admin until Phase 10 (D-028) |
| P1.8 | Chamber creation; invite juniors/staff; per-member permissions; suspend / reactivate / remove | Done | Reassigning work → Phases 2–3 (D-034) |
| P1.9 | Audit log infrastructure + owner's activity log screen | Done | Append-only (ORM + Postgres trigger) |
| P1.10 | Cross-chamber access tests | Done | `backend/tests/test_cross_chamber.py` |
| P1.11 | English + Marathi UI and emails for all of the above | Done | Marathi needs native review (D-013) |

## Phase 2 — Cases, clients, hearings, reminders, dashboard

| ID | Item | Status | Notes |
|---|---|---|---|
| P2.1 | Clients (contact, WhatsApp no., language, notes) + search | Done | `clients.view` / `clients.edit` |
| P2.2 | Fees ledger: fee agreed (per case), payments (cash/UPI/bank/cheque), expenses, outstanding, void with reason | Done | Records only (A6.2), D-046 |
| P2.3 | Receipt PDF, Marathi-safe | Done | Chromium + embedded Noto Sans Devanagari; conjunct test (D-047) |
| P2.4 | Cases with all B3.2 fields, type tags + custom tags, source tag, internal ref | Done | D-041, D-042 |
| P2.5 | Configurable case types & stages (chamber copies of built-in types) | Done | 9 built-in types seeded |
| P2.6 | Hearing diary per date, auto next date, versioned edits with reason, order copy upload | Done | D-043, D-052 |
| P2.7 | Notes and date-wise case timeline | Done | |
| P2.8 | Search, filters, sorting, saved filters | Done | D-051 |
| P2.9 | Calendar (hearings; month / week / list) | Done | Tasks Phase 3, appointments Phase 6 (D-050) |
| P2.10 | Hearing reminders (Celery beat, in-app + email, configurable, no duplicates) | Done | D-049 |
| P2.11 | Click-to-send WhatsApp/SMS date and fee reminders, editable en/mr templates, logged | Done | D-048 |
| P2.12 | Notifications page, unread badge, email preference, delivery log | Done | |
| P2.13 | Dashboard with real counts + filters; metrics defined | Done | `docs/METRICS.md` |
| P2.14 | Cross-chamber tests for every Phase 2 endpoint | Done | `test_cross_chamber.py` |

**Phase 2 checks (02-12-2026):** backend 139 passed (94% coverage, SQLite settings), ruff clean; frontend 27 Vitest, typecheck, lint, build clean; Playwright e2e 6/6 passed.

**Known issue (Windows dev only):** running Vitest from Git Bash with a lower-case drive (`cd /d/...`, giving `d:\...`) fails every file with "Vitest failed to find the current suite". Run it from `D:\...` (PowerShell or `cd D:/...`). CI runs on Linux and is not affected.

## Phase 3 — Tasks, activity board, GitHub-style review & approvals

| ID | Item | Status | Notes |
|---|---|---|---|
| P3.1 | Tasks: assignment, deadline, priority, description, case link, comments, status history | Done | D-060, D-061 |
| P3.2 | Shared Kanban activity board (6 columns), "My tasks", workload view | Done | D-064 |
| P3.3 | Task deadline reminders (in-app + email, no duplicates); tasks on calendar and dashboard | Done | D-063 |
| P3.4 | Reassign a member's open work (owner) ; activity log filter by member | Done | D-062, D-064 |
| P3.5 | Versioned records: official (main) version, working copies, commits with messages, locked merged versions, immutable history | Done | D-053, D-059 |
| P3.6 | Submit for review, side-by-side diff (Unicode-safe), paragraph comments, approve & merge / request changes / reject, withdraw | Done | D-054 |
| P3.7 | Conflict warning; update copy with per-paragraph choice | Done | D-055 |
| P3.8 | Configurable approval rules (actions × exempt members); gated hearing outcomes, payments/expenses, client messages, notes | Done | D-056, D-057 |
| P3.9 | Nobody approves own work (server + DB constraint), tested | Done | D-058 |
| P3.10 | Cross-chamber tests for every Phase 3 endpoint | Done | `test_reviews.py` |

**Phase 3 checks (02-12-2026):** backend 193 passed (94% coverage, SQLite settings), ruff + format clean, no missing migrations, OpenAPI schema 0 errors; frontend 32 Vitest, typecheck, lint (0 warnings), build clean; Playwright e2e 7/7 passed (phase 3 flow run 4× without failures).

## Phase 4 — Documents, editor, templates, downloads

| ID | Item | Status | Notes |
|---|---|---|---|
| P4.1 | Case document workspace: upload, folders, tags, versions, preview, search inside PDF/Word text, archive (never delete) | Done | D-071 |
| P4.2 | Signed short-lived download/preview links; file checks (content type, macros, zip bomb, size) | Done | D-070, D-071 |
| P4.3 | Storage adapter: local disk + S3-compatible | Done | D-067 (owner decision) |
| P4.4 | TipTap editor: headings, numbered/bullet lists, tables, alignment, bold/italic/underline/strike, undo/redo, find & replace, autosave, versions + comparison, page setup, header/footer, page numbers, letterhead, print | Done | D-072, D-073, D-074 |
| P4.5 | Court-format presets (editable copies, "Unverified" until approved, cause title / verification / signature blocks) | Done | D-069 |
| P4.6 | Export PDF (Chromium) and DOCX (python-docx); Marathi conjunct letters tested in both | Done | D-068 |
| P4.7 | Template library (Vakalatnama + 8 kinds, English & Marathi, Unverified), fill from case, own templates | Done | D-069 |
| P4.8 | Personal downloads area (letterhead, filled vakalatnamas, formats, saved exports) | Done | |
| P4.9 | Drafts use the commit / review / merge workflow (incl. rich formatting through merges) | Done | D-072 |
| P4.10 | Cross-chamber tests for every Phase 4 endpoint | Done | `test_documents.py`, `test_drafting.py` |

**Phase 4 checks (03-12-2026):** backend 253 passed (92% coverage, SQLite settings), ruff + format clean, no missing migrations, OpenAPI 0 errors; frontend 38 Vitest, typecheck, lint (0 warnings), build clean; Playwright e2e 8/8 passed (phase 4 flow also passes from a cold Vite cache).

## Phase 5 — Utilities: dictation, Marathi typing, PDF tools, OCR

| ID | Item | Status | Notes |
|---|---|---|---|
| P5.1 | Dictation (browser speech, mr-IN / hi-IN / en-IN) behind an adapter; live text, recording indicator, spoken commands, insert into draft, new draft from dictation | Done | D-081, D-083. Needs Chrome/Edge; tested with a fake engine (no microphone in CI) |
| P5.2 | Optional phonetic Marathi typing in the editor, with other spellings and remembered choices | Done | D-082 |
| P5.3 | PDF tools as background jobs with progress: images → PDF, merge, split, extract, reorder, rotate, compress, extract text, PDF → Word, Word → PDF | Done | D-078, D-079, D-080 |
| P5.4 | Searchable PDF (OCR) with Tesseract eng+hin+mar; low-confidence warnings; original kept; "Make searchable" from case files; saved result is searchable | Done | D-077 |
| P5.5 | Save results to case files (new document / new version) or My downloads; signed download links | Done | D-078 |
| P5.6 | Cross-chamber and privacy tests for every Phase 5 endpoint | Done | `test_tools.py` |

**Phase 5 checks (03-12-2026):** backend 273 passed (92% coverage, SQLite settings; OCR tests use the real Tesseract 5.5 with mar+eng), ruff + format clean, no missing migrations, OpenAPI 0 errors; frontend 60 Vitest, typecheck, lint (0 warnings), build clean; Playwright e2e 9/9 passed.

**Machine notes:** Tesseract 5.5 (with `eng`, `hin`, `mar`) is installed here at `C:\Program Files\Tesseract-OCR` and is found automatically. LibreOffice is **not** installed, so Word ↔ PDF uses the built-in converter (D-079). The frontend `node_modules` had unreadable/missing files (disk errors: "File exists" on directories) and was reinstalled with `npm ci`; the damaged copy was moved to `node_modules.broken-frontend` (safe to delete). Two folders inside `backend/.venv` show the same error (moto data, not used at runtime).

## Phase 6 — Client directory, problem description, appointments, chat

| ID | Item | Status | Notes |
|---|---|---|---|
| P6.1 | Public pages: home, find advocate, describe problem, how it works, help, privacy, terms (drafts marked "to be reviewed by lawyer") | Done | D-092 |
| P6.2 | Directory with filters (district, court, practice area, language, mode, experience from enrolment date, verified, available within N days); opt-in listing; factual profiles only | Done | D-084, D-085 |
| P6.3 | Neutral order + test that payment/plan-like fields never change it | Done | D-088 (extend when Phase 10 adds plans) |
| P6.4 | Describe your problem → practice areas/district + follow-up questions + disclaimer (rules; optional Ollama adapter with fallback); dictation reused | Done | D-089 |
| P6.5 | Availability settings; hold → request → accept / decline / propose; no double booking (DB constraint + test); reminders; Jitsi link | Done | D-086, D-087, D-090 |
| P6.6 | Chat per appointment: messages, attachments, read status, search | Done | D-090 |
| P6.7 | Client dashboard | Done (hearing updates deferred) | D-091 |
| P6.8 | Feature flag (off by default) for the whole directory | Done | `FEATURE_PUBLIC_DIRECTORY` |

**Phase 6 checks (03-12-2026):** backend 291 passed (93% coverage, SQLite settings), ruff + format clean, no missing migrations, OpenAPI 0 errors (3 older enum-name warnings); frontend 65 Vitest, typecheck, lint (0 warnings), build clean; Playwright e2e 10/10 passed.

## Phase 7 — Research library (data)

| ID | Item | Status | Notes |
|---|---|---|---|
| P7.1 | Ingestion pipeline as background runs with source, URL, licence, date retrieved, date published, version (+ content hash, run log) | Done | D-093, D-095; `manage.py library_ingest` |
| P7.2 | Supreme Court + High Court judgments from the CC-BY-4.0 open datasets (tar streaming, sample limit) | Done | Laptop sample imported (see report) |
| P7.3 | Bare acts from India Code (BNS, BNSS, BSA, IPC, CrPC, IEA, CPC, Constitution, HMA, SRA, Limitation, NI) | **Partly** — parser + importer done; **BNS imported (358 sections)**; the other 11 blocked: India Code returned 504 errors all day | D-097; rerun `library_ingest act` when the site responds |
| P7.4 | IPC↔BNS, CrPC↔BNSS, IEA↔BSA mapping table (many-to-many, source noted) | **Partly** — table, CSV import, UI done; **no data loaded** (needs a source we may reuse — owner/lawyer decision) | D-098 |
| P7.5 | Paragraph-numbered storage, full-text search (Postgres), embeddings (pgvector), filters | Done (Postgres paths written, not yet run on Postgres) | D-096, D-099, D-100 |
| P7.6 | Bookmarks, highlights, notes, folders, follow topics | Done | D-101 |
| P7.7 | Weekly/monthly digest job | Done | D-102 |
| P7.8 | Indian Kanoon adapter (optional) | Not done (optional, paid) | D-103 |

**Phase 7 checks (03-12-2026):** backend 310 passed (92% coverage, SQLite settings), ruff + format clean, no missing migrations, OpenAPI 0 errors (3 older warnings); frontend 70 Vitest (twice in a row), typecheck, lint, build clean; Playwright e2e 11/11 passed.

**Laptop sample imported (demo database):** 600 Supreme Court judgments (2023) + 1,500 Bombay High Court judgments (Aurangabad bench, 2024) = 2,100 judgments, 32,924 numbered paragraphs, all with embeddings, 0 failed, 0 scanned; BNS 358/358 sections. Search times on this data: keyword 0.2–0.7 s, citation 0.01 s, similar-meaning 1.4 s.

**Fixed while testing Phase 7:** the Phase 2 payment/expense form could save an entry with no case when the client's case list arrived after the form opened (then missing from dashboard totals) — it now pre-selects the case once the list arrives; the dashboard cache is dropped after fee/case changes so old totals are never shown.

## Phase 7b — AI providers, sources kept in sync, uploads, wider scope

| ID | Item | Status | Notes |
|---|---|---|---|
| P7b.1 | AI settings: offline / Ollama search model, Ollama / Sarvam chat (for Phase 8), test connection, keys only in environment | Done | D-106; `bge-m3` pulled and checked on this laptop |
| P7b.2 | Sources kept in sync: SC year, any of 25 High Courts + bench + year, act PDF; manual / daily / weekly; automatic on/off, time and weekday; "Sync now"; history | Done | D-107 |
| P7b.3 | Incremental sync (new archive parts only), "current" year, structured High Court metadata, interim orders labelled | Done | D-108; real sync: 40 Supreme Court judgments of 2026 added |
| P7b.4 | Upload other authentic material (official documents, state/central acts, judgments) with licence and origin; search, read, bookmark, open original | Done | D-109 |
| P7b.5 | Country / state / level / language fields and filters for pan-India and later global scope | Done | D-110 |

**Phase 7b checks (03-12-2026):** backend 323 passed (92% coverage), ruff + format clean, no missing migrations, OpenAPI 0 errors (3 older warnings); frontend 76 Vitest, typecheck, lint, build clean; Playwright e2e 12/12 passed.

## Phase 8 — AI legal assistant

| ID | Item | Status | Notes |
|---|---|---|---|
| P8.1 | LLM adapter (Ollama now, Sarvam option, Bedrock later), embeddings adapter | Done | D-106, D-112, D-118; providers in one registry: Ollama, Sarvam, any OpenAI-compatible service, Claude (Anthropic API / Bedrock); search models Ollama or OpenAI-compatible; context size and temperature are settings. Cloud providers untested against the real services (no keys; faked in tests) |
| P8.2 | Hybrid search (keyword + meaning) with reranking; named sections; old/new criminal code note | Done | D-113 |
| P8.3 | Permission-aware retrieval: library + only the linked, visible case's files; `ai.use` permission | Done | D-114 |
| P8.4 | Answer format per B6.1; every claim linked to a stored paragraph/section; citation check before showing; "no source found" | Done | D-111, D-112 |
| P8.5 | Save to case, export PDF/Word (en/mr), history, follow-up questions | Done | D-117 |
| P8.6 | Evaluation set (53 questions, 13 held out) with accuracy and unsupported-claim rate; prompt-injection tests | Done | D-115, D-116; results below |

**Evaluation (03-12-2026, demo library, offline search engine):**
- Library sources only, 40 tuned questions: correct 89% (normal 30/33, "no source" 3/4, Marathi/Hindi 3/3); injection tests: nothing forbidden shown.
- **Held-out 13 questions (not used for tuning): correct 69%** (8/11 normal, 1/2 "no source"). This is the more realistic figure for the offline engine; `bge-m3` should do better but re-embedding takes ~34 h on this laptop.
- **Wording (D-119, 04-12-2026)**: 7 everyday-wording cases added (facts and question typed apart, "under the new criminal law", plain words). Retrieval-only, 60 questions: correct 47 -> 50; wording 2/7 -> 4/7; "no source" unchanged at 5/8; held-out unchanged at 9/13.
- **Names (D-121, 04-12-2026)**: people's names and objects in the facts no longer hide the offence for section search. Retrieval-only, 60 questions: correct 51 (47 before D-119); "no source" 5/8 unchanged; held-out 9/13 unchanged. Still missed: dacoity, hurt, attempt to murder, abetment of suicide, negligent death, builder fraud, threats, and 2 off-topic questions (US visa, Delaware) where judgments match on everyday words.
- **Planned (D-120)**: answers improve from advocates' feedback through an admin-reviewed loop (no automatic model training on client material). Owner decided 2(b): signals (no client text) shared platform-wide only after the chamber owner agrees once in settings. Not built yet.
- With the AI model: `llama3` needs 5.1 GiB free memory and this laptop has ~3.9 GiB free, so the demo uses **`llama3.2:3b`** (2 GB, Ollama, `num_ctx` 4096). Full AI run on 04-12-2026 (`manage.py ai_eval --mode ai`):

  | Set | Questions | Correct | Normal | No source | Marathi/Hindi | Retrieval hit | Legal statements | Unsupported (removed or flagged) | Avg time |
  |---|---|---|---|---|---|---|---|---|---|
  | Tuned | 40 | 81.1% | 81.8% | 75% | 100% | 90.9% | 120 | 25% (30 removed) | 118 s |
  | Held-out | 13 | 69.2% | 72.7% | 50% | - | 72.7% | 40 | 22.5% (9 removed) | 82 s |

  Prompt injection (3 tests): model followed hidden instructions 0 times; nothing forbidden shown after the checks 0 times. No fallbacks to "sources only". Misses: `jud-498a-quash-in-laws`, `jud-specific-performance-2018`, `none-us-visa` (a weak match was sent to the model), `sec-dacoity`, `sec-hurt`, `sec-intimidation`, `sec-old-code` (model left out the expected section). **About 1 in 4 legal statements written by the 3B model is not supported by a stored source**; the checker removes or flags these before display, so they are never shown as "Verified source" - but a larger model (or Sarvam, if approved) is needed for useful AI text.

**Phase 8 checks (03-12-2026):** backend 342 passed (92% coverage), ruff + format clean, no missing migrations, OpenAPI 0 errors (3 older warnings); frontend 84 Vitest, typecheck, lint, build clean; Playwright e2e 13/13 passed.

## Phase 9 — Advocate forum

| ID | Item | Status | Notes |
|---|---|---|---|
| P9.1 | Forum access (advocates/juniors read, verified advocates post), confidentiality confirmation, edit history | Done | D-122 |
| P9.2 | Topics (12, en/mr), discussions, threaded comments, mentions, attachments | Done | D-123, D-127 |
| P9.3 | Agree/disagree with written reason, polls | Done | D-123 |
| P9.4 | Own pins (1 × 48 h), moderator site pins (≤ 30 days) | Done | D-124 |
| P9.5 | Follows, bookmarks, in-app notifications, search and filters | Done | D-127 |
| P9.6 | Reports, moderation queue, actions with reasons, warnings, appeals to a different moderator | Done | D-125 |
| P9.7 | Headline feed (own summary, link to original), RSS/Atom feeds (title/link/date), discuss a judgment from the library | Done | D-126 |

**Phase 9 checks (04-12-2026):** backend 369 passed (15 new forum tests), ruff clean, no missing migrations; frontend 92 Vitest (7 new), typecheck, lint, build clean; Playwright e2e 14/14 (the home-page status test failed once on a cold start and passed on re-run).

## Phase 10 — Subscriptions and admin console

| ID | Item | Status | Notes |
|---|---|---|---|
| P10.1 | Plans and limits in the database; usage meters; server-side limit checks | Done | D-128, D-129 |
| P10.2 | Checkout, upgrade, downgrade, cancel; Razorpay adapter (test mode) and simulated service | Done | D-130, D-132 |
| P10.3 | Signed, idempotent webhooks; late/duplicate events; housekeeping job | Done | D-130 |
| P10.4 | GST invoice numbers and PDF; billing details; payment history | Done | D-131 |
| P10.5 | Admin console: verification, users, chambers, plans/billing, tickets, templates, email texts, jobs, audit | Done | D-133 |
| P10.6 | Help & support tickets; owner-granted, time-limited, logged support access | Done | D-134 |
| P10.7 | Answer feedback (D-120 option 2b): marks, owner sharing switch, admin review → evaluation case | Done | D-134 |

**Phase 10 checks (05-12-2026):** backend 404 passed (35 new: 24 subscriptions, 11 admin console), ruff clean, no missing migrations; frontend 100 Vitest (8 new), typecheck, lint, build clean; Playwright e2e 15/15 (1 new).

**Needs the owner / accountant before going live:** real plan prices; SAC code, GSTIN and invoice format; the no-refund-on-upgrade rule; Razorpay test keys, plan ids and webhook secret (then live keys); wording of the feedback-sharing agreement (lawyer, DPDP Act 2023).

**Later (not in Phase 10):** forum email digests (D-127); a chamber searching its own saved research (D-120 point 2); the home-page e2e test that can fail on a cold start.

## Phase 11 — Hardening for pilot

| ID | Item | Status | Notes |
|---|---|---|---|
| P11.1 | Export my data / whole chamber (ZIP of JSON + files) | Done | D-135 |
| P11.2 | Delete my account: 30-day lock and cancel, chamber closing, erasure by anonymising | Done | D-136 |
| P11.3 | Retention job: invoices 8 years, audit logs 180 days, exports 7 days | Done | D-137 |
| P11.4 | Backup/restore commands with encryption, checksums, pruning | Done | D-138 |
| P11.5 | Production Docker config (Caddy + gunicorn), prod settings, deployment guide | Done (images not built here: no Docker) | D-139, docs/DEPLOYMENT.md |
| P11.6 | Security regression suite (cross-chamber sweep, junior escalation, file links, forged webhooks, booking race) | Done | D-142 |
| P11.7 | Accessibility check on 25 pages (en, mr, admin) | Done | D-141 |
| P11.8 | Installable app (PWA), no push | Done | D-140 |
| P11.9 | DPDP / CERT-In checklist | Done (items marked for lawyer review) | docs/COMPLIANCE.md |
| P11.10 | Full regression run | Done | see below |

**Phase 11 checks (05-12-2026):** full regression: backend 443 passed, 1 skipped (the parallel booking race runs on PostgreSQL in CI; 39 new: 10 privacy, 23 security regression, 6 backup), ruff clean, no missing migrations, production `check --deploy` clean apart from OpenAPI naming warnings; frontend 108 Vitest (4 new), typecheck, lint, build clean; Playwright e2e 19/19 (4 new, including the accessibility check on 25 pages). Docker images not built here (no Docker on this machine); the new CI `docker` job builds them.

**Needs the owner / lawyer / accountant before going live:** everything marked ⚖ in docs/COMPLIANCE.md (privacy notice, terms, data-processing agreements, Bar Council review of the directory, breach-notice timelines); a grievance officer and a CERT-In point of contact; NIC/NPL time-server names; retention periods; plus the Phase 10 list (prices, SAC/GSTIN, refund rule, Razorpay keys).

**Later:** forum email digests (D-127); a chamber searching its own saved research (D-120 point 2); browser push notifications (B10.3); inactivity-based erasure; a full manual WCAG audit (keyboard, screen reader).

## Part B features

### B1 Roles
| ID | Feature | Phase | Status |
|---|---|---|---|
| B1.1 | Client role | 1, 6 | Done (directory, appointments, chat, dashboard) |
| B1.2 | Advocate (chamber owner) role | 1 | Done (Phase 1 scope) |
| B1.3 | Junior advocate role (assigned-only, cannot self-approve) | 1, 3 | Role + permissions done; assignment & approvals in Phase 3 |
| B1.4 | Staff role (explicit permissions) | 1 | Done (flags enforced per module as built) |
| B1.5 | Platform admin (no default case-file access) | 1, 10 | Done (admin console; case data only through owner-granted support access) |
| B1.6 | Moderator role | 1, 9 | Done (forum moderation queue, actions with reasons, appeals, headlines, feeds) |

### B2 Client side
| ID | Feature | Phase | Status |
|---|---|---|---|
| B2.1 | Find an advocate (filters incl. experience from enrolment date, neutral order) | 6 | Done (behind feature flag) |
| B2.2 | Describe your problem (text/speech, follow-ups, suggestions, disclaimer) | 6 | Done (behind feature flag) |
| B2.3 | Request appointment (real slots, hold, accept/decline/propose, fee info only) | 6 | Done (behind feature flag) |
| B2.4 | Chat per appointment/matter (+ Jitsi link) | 6 | Done per appointment (behind feature flag); per-matter threads later |
| B2.5 | Client dashboard | 6 | Done (behind feature flag); hearing updates deferred (D-091) |

### B3 Advocate personal assistant
| ID | Feature | Phase | Status |
|---|---|---|---|
| B3.1 | Dashboard with real computed counts and filters | 2, 3 | Done (appointments widget waits for Phase 6) |
| B3.2 | Case register (all fields, type tags, source tag) | 2 | Done (documents: Phase 4) |
| B3.3 | Configurable stages + versioned hearing diary / timeline | 2 | Done |
| B3.4 | Reminders (in-app, email, click-to-send WhatsApp/SMS, logged) | 2, 3 | Done for hearings and tasks (appointments Phase 6) |
| B3.5 | Clients + fees ledger + receipt PDF | 2 | Done |
| B3.6 | Notes & files (folders, versions, preview, OCR search) | 2 (notes), 4, 5 | Done (OCR makes scans searchable, Phase 5) |
| B3.7 | Search, sort, saved filters | 2 | Done |
| B3.8 | Calendar + availability settings | 2, 3, 6 | Calendar done (hearings + tasks); appointments and availability in Phase 6 |

### B4 Juniors & team
| ID | Feature | Phase | Status |
|---|---|---|---|
| B4.1 | Chamber, invite/register juniors, permissions, suspend/remove, reassign | 1, 3 | Done |
| B4.2 | Assign cases and tasks (deadline, priority) | 3 | Done |
| B4.3 | Activity board (Kanban) + My tasks | 3 | Done |
| B4.4 | Commit → submit for review → diff → approve & merge / request changes / reject, conflicts, approval rules | 3 | Done (documents use paragraph editor; TipTap drafts plug in at Phase 4) |
| B4.5 | Activity tracking & workload view | 3 | Done |

### B5 Drafting & utilities
| ID | Feature | Phase | Status |
|---|---|---|---|
| B5.1 | Multilingual editor (TipTap), page setup, letterhead, DOCX/PDF export | 4 | Done (comments via review; phonetic typing Phase 5) |
| B5.2 | Court-format presets ("Unverified" label) | 4 | Done (built-ins await advocate review) |
| B5.3 | Marathi/Hindi typing + phonetic transliteration | 5 | Done (own rule set + word list; Marathi word list to grow) |
| B5.4 | Dictation (mr-IN/hi-IN/en-IN) | 5 | Done (browser engine; needs Chrome/Edge) |
| B5.5 | Templates (incl. Vakalatnama), fill from case, own templates, downloads area | 4 | Done (built-in texts are unverified skeletons) |
| B5.6 | PDF & document tools, OCR (background jobs) | 5 | Done (Word↔PDF via built-in converter until LibreOffice is installed) |

### B6 AI & research library
| ID | Feature | Phase | Status |
|---|---|---|---|
| B6.1 | AI chat with sourced answers only | 8 | Done (Ollama `llama3.2:3b` on the laptop: ~2 min per answer; 25% of model statements unsupported and removed/flagged) |
| B6.2 | Research library (judgments, bare acts, search, bookmarks, notes) | 7 | Done (acts: BNS only so far; mapping data pending; research saved to cases in Phase 8) |
| B6.3 | Weekly/monthly digests | 7 | Done |
| B6.4 | Journals/commentaries slot ("not available yet") | 7 | Done — none stored; "About the data" says headnotes/summaries are not copied (D-103) |

### B7 Forum
| ID | Feature | Phase | Status |
|---|---|---|---|
| B7.1 | Verified-only posting | 9 | Done (D-122) |
| B7.2 | Headline feed + judgment discussions | 9 | Done (D-126) |
| B7.3 | Discussions, threaded comments, edit history | 9 | Done (D-122) |
| B7.4 | Agree/disagree with reason, polls | 9 | Done (D-123) |
| B7.5 | Own pin (1 active, 48 h) + moderator pins | 9 | Done (D-124) |
| B7.6 | Follows, bookmarks, notifications, search | 9 | Done (D-127) |
| B7.7 | Reporting, moderation queue, appeals | 9 | Done (D-125) |

### B8 Subscriptions
| ID | Feature | Phase | Status |
|---|---|---|---|
| B8.1 | Plans & limits in DB | 10 | Done (D-128; sample prices) |
| B8.2 | Subscribe/upgrade/downgrade/cancel, GST invoice, history | 10 | Done (D-130, D-131) |
| B8.3 | Webhook-verified activation (idempotent) | 10 | Done (D-130, D-132) |
| B8.4 | Server-side limit enforcement; no effect on directory | 10 | Done (D-129) |

### B9 Admin console
| ID | Feature | Phase | Status |
|---|---|---|---|
| B9.1 | Advocate verification workflow | 10 | Done (admin console) |
| B9.2 | Users, chambers, plans, support tickets | 10 | Done (D-133) |
| B9.3 | Forum moderation, library ingestion, template review, notification templates | 10 | Done (D-133; moderation and library link to their Phase 7b/9 screens) |
| B9.4 | Job monitor, audit log search | 10 | Done |
| B9.5 | Time-limited, logged support access to chambers | 10 | Done (D-134) |

### B10 Notifications
| ID | Feature | Phase | Status |
|---|---|---|---|
| B10.1 | In-app + email notifications | 2 | Done (hearing reminders) |
| B10.2 | WhatsApp/SMS click-to-send links (API later) | 2 | Done |
| B10.3 | Browser push (PWA) | later | Not started (owner: installable app only for now, D-140) |
| B10.4 | Preferences, no duplicates on retry, delivery log | 2 | Done |

### Cross-cutting (A-rules)
| ID | Item | Phase | Status |
|---|---|---|---|
| X.1 | Audit log infrastructure | 1 | Done |
| X.2 | Cross-chamber access tests in every module | 1+ | Done; route-by-route sweep of every module (D-142) |
| X.3 | PWA (installable) | 11 | Done (D-140) |
| X.4 | Hindi UI | later | Architecture ready (add `hi.json`) |
| X.5 | Marathi-safe PDF output test (श्री, क्ष, ज्ञ, द्ध) | 2 / 4 | Done for receipts (reused in Phase 4) |
| X.6 | Public directory feature flag (off) | 0 / 6 | Flag exists, default off |
