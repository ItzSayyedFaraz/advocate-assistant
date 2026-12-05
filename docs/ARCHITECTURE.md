# Architecture — Advocate Assistant

Status: Phase 0 (foundation). This document describes the target design; sections are marked with the phase that builds them.

## 1. Overview

A single web application (responsive + PWA later) with two doors:

- **Client door** (free): directory, problem description, appointments, chat. Behind a feature flag until legal review.
- **Advocate door**: the personal assistant for a chamber (cases, hearings, juniors, drafting, utilities, AI, library, forum).

One backend language (Python/Django), one database (PostgreSQL + pgvector), one job system (Celery). Every external service sits behind an **adapter** with a free local implementation (see §5).

```mermaid
flowchart LR
    subgraph Browser
        SPA["React + TypeScript SPA<br/>(Vite, React Router, TanStack Query,<br/>i18next en/mr, Tailwind tokens)"]
    end

    subgraph Laptop["Docker Compose (all free, local)"]
        FE["frontend<br/>Vite dev server :5173<br/>proxies /api → backend"]
        BE["backend<br/>Django + DRF :8000<br/>OpenAPI at /api/docs/"]
        W["worker<br/>Celery"]
        B["beat<br/>Celery scheduler"]
        DB[("db<br/>PostgreSQL 17 + pgvector")]
        R[("redis<br/>Valkey (Redis-compatible)")]
        MP["mailpit<br/>SMTP :1025 / inbox :8025"]
        S3[("private files<br/>local disk now; any S3-compatible store later")]
        OL["ollama (Phase 8)<br/>local LLM + embeddings"]
    end

    SPA -->|same-origin /api| FE --> BE
    BE --> DB
    BE -->|enqueue| R
    B -->|schedule| R
    R --> W
    W --> DB
    BE -->|EmailAdapter| MP
    W -->|EmailAdapter| MP
    BE -->|StorageAdapter, signed URLs| S3
    W -->|OCR / PDF tools| S3
    W -.->|LLMAdapter| OL
```

## 2. Repository layout

```
/backend            Django project
  /config           settings (base/dev/test), urls, celery, wsgi/asgi
  /apps/<module>    one Django app per product module (table in §3)
  /tests            cross-module tests
/frontend           React app
  /src/i18n         i18next setup + locales/en.json, mr.json (hi.json later)
  /src/components   layout + accessible UI primitives
  /src/pages        route screens
  /src/lib          api client, formatting (DD-MM-YYYY, ₹ Indian grouping)
  /tests/e2e        Playwright
/docs               architecture, data model, status, decisions, dependencies
docker-compose.yml  local stack
.env.example        all configuration keys (no secrets)
```

## 3. Backend modules (Django apps)

| App | Responsibility | Phase |
|---|---|---|
| core | health check, base models, adapter interfaces, shared permissions | 0 |
| accounts | users, login, verification, 2FA, account types, advocate profile | 1 |
| chambers | chamber, memberships, per-member permissions | 1 |
| audit | append-only audit log | 1 |
| clients | chamber clients, fees ledger | 2 |
| cases | case register, tags, stages, saved filters | 2 |
| hearings | versioned hearing diary | 2 |
| reminders | reminder rules, click-to-send log | 2 |
| notifications | in-app/email/push, preferences, delivery log | 2 |
| tasks | tasks, Kanban board, workload | 3 |
| reviews | versioned records: main/working copy/commit/review/merge, approval rules | 3 |
| documents | uploads, folders, versions, signed downloads | 4 |
| drafting | editor drafts, court presets, templates, downloads area | 4 |
| utilities | dictation, transliteration, PDF tools, OCR jobs | 5 |
| directory | public directory (flagged), problem triage | 6 |
| appointments | availability, requests, slot holds | 6 |
| chat | threads, messages, read status | 6 |
| library | judgments, bare acts, code mappings, bookmarks, digests | 7 |
| ai_assistant | LLM/embedding adapters, retrieval, sourced answers | 8 |
| forum | headlines, discussions, reasoned votes, pins, moderation | 9 |
| subscriptions | plans, limits, usage counters, checkout, signed webhooks, GST invoices | 10 |
| adminconsole | admin console API, support tickets, support-access grants | 10 |
| privacy | data export (ZIP), account deletion with 30-day lock, erasure, retention job | 11 |

## 4. Cross-cutting rules (how security is enforced)

**Tenancy.** Every chamber-owned row has a `chamber_id`. Views never look rows up by raw ID; they call a scoped queryset `Model.objects.for_user(request.user)` which joins the user's active membership, then apply object-level permission checks. A missing or foreign row returns **404** (not 403) so IDs from other chambers are not even confirmed to exist. Every module ships an "other chamber cannot access" test.

**Roles & permissions.** Role comes from the server-side membership row, never from the request. Junior permissions are explicit flags on the membership (Phase 1) plus approval rules (Phase 3). Platform admins have **no** implicit access to chamber data; access requires a time-limited, logged `SupportAccessGrant` (Phase 10).

**API.** Django REST Framework, session authentication with CSRF, `IsAuthenticated` by default (endpoints must opt *out* to be public). OpenAPI schema generated by drf-spectacular at `/api/schema/`, Swagger UI at `/api/docs/`. All endpoints are versioned under `/api/v1/`.

**Same-origin.** The browser only talks to the frontend origin; Vite proxies `/api` to Django (production: a reverse proxy does the same). This keeps session/CSRF cookies `SameSite=Lax`, avoids CORS entirely.

**Audit.** Important actions write an `AuditEvent` (Phase 1) through one helper, inside the same transaction as the change. Audit rows are never updated or deleted by the application.

**Files.** Stored with random names in a private bucket; never served directly. Downloads go through a permission-checked endpoint that issues a short-lived signed URL (Phase 4).

**Logging.** No passwords, tokens or case/document text in logs. Health endpoint returns only ok/error.

**AI.** Retrieved and uploaded text is passed to the model as quoted data, never as instructions. Retrieval is permission-filtered before ranking. Answers cite stored paragraph/section IDs that are re-checked against the database before display (Phase 8).

**Jobs.** Celery tasks are idempotent (dedupe keys on notifications/reminders) because they may retry. `acks_late` is on.

**Payments and limits (Phase 10).** A plan is switched on only by a signed payment-service webhook (`POST /api/v1/payments/webhook/razorpay/`, HMAC-SHA256 over the raw body, unique event id); the browser is never trusted. Plan limits are checked on the server in each view that adds something (`apps/subscriptions/limits.py`), and nothing is ever removed for being over a limit.

**Admin console (Phase 10).** `/api/v1/admin/...` endpoints require a staff platform admin with two-factor login. Chamber case data is reachable only through `/api/v1/admin/support/<grant>/cases/`, while an owner-granted support access is active; each request is audited in the chamber's log.

**Feature flags.** Settings-based for now (`FEATURE_PUBLIC_DIRECTORY=false`).

## 5. Adapters (free now → paid later)

Each external service is a small Python interface in `apps/core/adapters/` (created with the first module that needs it), chosen by a setting.

| Adapter | Local (now) | Later | Built in |
|---|---|---|---|
| EmailAdapter | Django SMTP → Mailpit | Brevo / SES / Zepto | 1 |
| MessageAdapter (SMS/WhatsApp) | Console log + `wa.me` / `sms:` click-to-send links | WhatsApp Cloud API / DLT SMS | 2 |
| StorageAdapter | Local private disk (FILE_STORAGE=local) | Any S3-compatible store, India region (FILE_STORAGE=s3) | 4 |
| PdfRenderAdapter | Playwright/Chromium print-to-PDF | same | 4 |
| OfficeConvertAdapter | LibreOffice headless | same | 4 |
| SpeechAdapter | Browser Web Speech API (frontend) | Sarvam / Google / self-hosted | 5 |
| OcrAdapter | Tesseract + OCRmyPDF (eng+hin+mar) | paid OCR API | 5 |
| LLMAdapter / EmbeddingAdapter | Ollama / BGE-M3 local | Claude via Bedrock (India region) | 6/8 |
| PaymentAdapter (`apps/subscriptions/providers.py`) | Razorpay test mode, or a simulated service that sends signed test webhooks (demo/test/e2e) | Razorpay live | 10 |
| VideoLinkAdapter | Jitsi link per appointment | paid SDK | 6 |

## 6. Frontend

- React + TypeScript (strict, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`), Vite.
- Routing: React Router data router (`src/router.tsx`), one layout route with an error boundary and a 404 route.
- Server state: TanStack Query; all API calls through `src/lib/api.ts` (adds CSRF header, same-origin cookies, typed errors).
- Forms: React Hook Form + Zod (from Phase 1).
- i18n: i18next; every UI string is in `src/i18n/locales/*.json`. A unit test fails if Marathi and English keys differ. Language choice is stored in the browser and mirrored to `<html lang>`.
- Styling: Tailwind CSS v4 with semantic design tokens (CSS variables in `src/styles/index.css`, light + dark). Components use token classes only (`bg-surface`, `text-fg-muted`, …).
- Fonts bundled locally: Mukta + Noto Sans Devanagari (OFL), no font CDN.
- Every data view uses the shared `LoadingState` / `EmptyState` / `ErrorState` components.
- Formatting: `formatDate` → DD-MM-YYYY, `formatINR` → ₹1,00,000.

## 7. Testing

| Layer | Tool | Where | Notes |
|---|---|---|---|
| Backend unit/API | pytest + pytest-django | `backend/tests`, `backend/apps/*/tests` | Postgres in CI; SQLite fallback locally without Docker |
| Frontend unit/component | Vitest + Testing Library + jsdom | `frontend/src/**/*.test.tsx` | |
| End-to-end | Playwright (Chromium) | `frontend/tests/e2e` | Phase 0 mocks the API; from Phase 1 runs against the real stack |
| Lint/format | ruff, ESLint, `tsc` | CI | |

CI: `.github/workflows/ci.yml` runs all of the above on every push/PR with Postgres+pgvector and Valkey service containers.

## 8. Deployment (Phase 11)

`docker-compose.prod.yml` on one low-cost Indian VM (see docs/DEPLOYMENT.md): Caddy serves the built
React app with automatic HTTPS and security headers and proxies `/api` and `/django-admin` to gunicorn;
a one-off `migrate` service runs first; Celery worker and beat share the backend image; PostgreSQL and
Valkey have no public ports; optional Ollama under the `ai` profile. Settings: `config.settings.prod`
(secure cookies, HSTS, 2FA for admins, no simulated payments, 190-day log files). Nightly encrypted
backups with `manage.py backup`, copied off the VM; `manage.py restore` for recovery (D-138). The app
is installable (PWA) and its service worker caches only the app shell, never API data (D-140).
Privacy: a middleware locks accounts waiting for deletion; the daily `privacy_housekeeping` job erases
and applies retention (D-136, D-137). Compliance checklist: docs/COMPLIANCE.md.
