# Dependencies & licences

Rule (PROMPT.md A3): permissive licences only (MIT, Apache-2.0, BSD, ISC…). **No AGPL libraries** without owner approval. Exceptions are listed under "Needs attention".

Licences below were read from the installed package metadata on 02-12-2026.

## Backend (Python) — `backend/requirements*.txt`

| Package | Version | Licence | Use |
|---|---|---|---|
| Django | 5.2.19 | BSD-3-Clause | web framework |
| djangorestframework | 3.18.3 | BSD-3-Clause | REST API |
| drf-spectacular | 0.30.0 | BSD-3-Clause | OpenAPI schema |
| django-environ | 0.14.0 | MIT | env config |
| psycopg[binary] | 3.3.9 | **LGPL-3.0-only** | PostgreSQL driver (see D-010) |
| celery | 5.7.0 | BSD-3-Clause | background jobs |
| redis (redis-py) | 8.2.0 | MIT | broker client |
| pgvector | 0.5.1 | MIT | vector fields |
| pyotp | 2.12.2 | MIT | TOTP two-factor codes (Phase 1) |
| segno | 1.6.6 | BSD-3-Clause | QR code for 2FA setup (Phase 1) |
| cryptography | 51.0.0 | Apache-2.0 OR BSD-3-Clause | encrypting 2FA secrets (Phase 1) |
| playwright (Python) | 1.65.2 | Apache-2.0 | headless Chromium → PDF (receipts, Phase 2) |
| pypdf | 7.2.0 | BSD-3-Clause | text from uploaded PDFs for search (Phase 4; was test-only) |
| python-docx | 1.2.0 | MIT | Word export and text from uploaded Word files (Phase 4, D-068) |
| lxml | 6.1.3 | BSD-3-Clause | needed by python-docx |
| boto3, botocore | 1.44.3 | Apache-2.0 | optional S3-compatible storage adapter (D-067); AWS credentials for Claude on Bedrock (D-118) |
| anthropic | 2.17.0 | Apache-2.0 | optional Claude adapter (Anthropic API / Amazon Bedrock), used only when an admin switches it on (D-118). Pulls in httpx2, httpcore2 (BSD-3-Clause), pydantic, pydantic-core, jiter, anyio, annotated-types, typing-inspection, docstring-parser (MIT), sniffio (MIT/Apache-2.0), opentelemetry-api (Apache-2.0) |
| pytest *(dev)* | 9.2.0 | MIT | tests |
| pytest-django *(dev)* | 4.14.0 | BSD-3-Clause | tests |
| pytest-cov *(dev)* | 7.1.0 | MIT | coverage |
| ruff *(dev)* | 0.17.6 | MIT | lint/format |
| moto[s3] *(dev)* | 5.2.5 | Apache-2.0 | local S3 mock for storage adapter tests |
| pypdfium2 *(dev)* | 5.15.2 | Apache-2.0 / BSD-3-Clause | rendering PDFs in tests (Marathi conjunct check) |
| gunicorn | 27.0.1 | MIT | production web server (Phase 11, D-139) |

Transitive (all permissive): amqp, billiard, kombu, vine, click*, asgiref, sqlparse, colorama, prompt_toolkit, Pygments, python-dateutil (BSD); attrs, inflection, jsonschema, referencing, rpds-py, PyYAML, six, tzlocal, wcwidth, pluggy, iniconfig (MIT); coverage, tzdata, packaging (Apache-2.0); typing_extensions (PSF-2.0); uritemplate (BSD/Apache); cffi (MIT-0), pycparser (BSD-3-Clause) via cryptography; greenlet (MIT AND PSF-2.0) via playwright.

## Frontend (npm) — `frontend/package.json` (exact versions pinned)

| Package | Version | Licence | Use |
|---|---|---|---|
| react, react-dom | 19.3.1 | MIT | UI |
| react-router | 8.5.3 | MIT | routing |
| @tanstack/react-query | 5.108.4 | MIT | server state |
| react-hook-form | 7.92.0 | MIT | forms |
| @hookform/resolvers | 7.0.10 | MIT | Zod bridge |
| zod | 4.6.7 | MIT | validation |
| @fullcalendar/react, core, daygrid, list, interaction | 6.1.22 | MIT | calendar (Phase 2) |
| @tiptap/react, pm, starter-kit, extension-table, extension-text-align | 3.34.0 | MIT | draft editor (Phase 4) |
| i18next | 27.2.10 | MIT | translations |
| react-i18next | 18.0.3 | MIT | translations |
| clsx | 2.1.1 | MIT | class names |
| tailwind-merge | 3.7.3 | MIT | class names |
| class-variance-authority | 0.7.1 | Apache-2.0 | component variants |
| @fontsource/mukta | 5.3.0 | OFL-1.1 (font) | Devanagari UI font |
| @fontsource/noto-sans-devanagari | 5.3.0 | OFL-1.1 (font) | Devanagari UI font |
| vite *(dev)* | 8.4.1 | MIT | build |
| @vitejs/plugin-react *(dev)* | 6.3.1 | MIT | build |
| typescript *(dev)* | 6.0.3 | Apache-2.0 | types |
| tailwindcss, @tailwindcss/vite *(dev)* | 4.3.5 | MIT | styling |
| vitest *(dev)* | 5.1.2 | MIT | unit tests |
| jsdom *(dev)* | 31.0.1 | MIT | test DOM |
| @testing-library/react / jest-dom / user-event *(dev)* | 16.3.3 / 8.0.0 / 14.6.14 | MIT | tests |
| @playwright/test *(dev)* | 1.65.2 | Apache-2.0 | e2e tests |
| eslint, @eslint/js, typescript-eslint, eslint-plugin-react-hooks, eslint-plugin-react-refresh, globals *(dev)* | see package.json | MIT | lint |
| @types/* *(dev)* | see package.json | MIT | types |

Transitive scan of all 265 installed npm packages: MIT 210, Apache-2.0 22, ISC 11, BSD-2/3 12, BlueOak-1.0.0 4, 0BSD 1, plus the items below.

## Docker images (local dev services)

| Image | Licence | Use |
|---|---|---|
| pgvector/pgvector:0.8.1-pg17 | PostgreSQL Licence + pgvector (PostgreSQL Licence) | database |
| valkey/valkey:8.1-alpine | BSD-3-Clause | Celery broker (D-008) |
| axllent/mailpit:v1.27 | MIT | local email catcher |
| ~~minio/minio, minio/mc~~ | AGPL-3.0 | removed in Phase 4 (D-067) |
| python:3.12-slim, node:24-slim | PSF / MIT | runtimes |
| Chromium (installed by Playwright) | BSD-3-Clause + bundled third-party | PDF rendering in the backend image |
| caddy:2-alpine | Apache-2.0 | production: HTTPS, security headers, serves the built app (Phase 11, D-139) |
| rclone/rclone *(optional, deployment guide)* | MIT | copying encrypted backups off the VM (D-138) |

### Phase 5 additions

| Package / tool | Version | Licence | Use |
|---|---|---|---|
| pypdfium2 (+ PDFium) | 5.15.2 | Apache-2.0 / BSD-3-Clause | render PDF pages for OCR (moved from dev to runtime) |
| Pillow | 13.0.0 | MIT-CMU (HPND) | images → PDF, image compression |
| Tesseract OCR (system program) | 5.5 | Apache-2.0 | OCR; language data `eng`, `hin`, `mar` (tessdata, Apache-2.0). Docker/CI: `tesseract-ocr tesseract-ocr-mar tesseract-ocr-hin` |
| LibreOffice (optional system program) | — | MPL-2.0 | Word ↔ PDF when installed; run as a separate process, not linked |
| ~~OCRmyPDF / Ghostscript~~ | — | MPL-2.0 / **AGPL-3.0** | not used (D-077) |
| ~~img2pdf, pikepdf~~ | — | LGPL-3.0 / MPL-2.0 | not used (D-080) |

Frontend: no new packages (dictation uses the browser API; phonetic typing is our own code).

### Phase 7 additions

| Package / data | Version | Licence | Use |
|---|---|---|---|
| numpy | 2.3.5 | BSD-3-Clause | embedding vectors, cosine search on the laptop (SQLite fallback) |
| pgvector (Python, already pinned) / pgvector extension | 0.5.1 / image 0.8.1 | MIT / PostgreSQL licence | vector column + HNSW index on PostgreSQL |
| Indian Supreme Court Judgments dataset | — | **CC-BY-4.0** (data) | judgments; attribution shown in the app |
| Indian High Court Judgments dataset | — | **CC-BY-4.0** (data) | judgments; attribution shown in the app |
| India Code bare act text | — | Government of India legislation — **reuse terms to be confirmed by a lawyer** (Copyright Act s.52(1)(q) has conditions) | bare acts; "check the official text" note shown |

Frontend: no new packages.

## Needs attention

| Item | Licence | Where it is used | Status |
|---|---|---|---|
| psycopg | LGPL-3.0 | backend runtime, unmodified | OK — approved by owner (D-010, D-038) |
| MinIO server/client | AGPL-3.0 | **removed** (D-067) | — |
| lightningcss | MPL-2.0 | build-time only (inside Tailwind v4); not shipped to users | OK — file-level copyleft, unmodified |
| caniuse-lite | CC-BY-4.0 (data) | build-time only (browserslist) | OK |
| BNS→IPC correspondence table (CAPT Bhopal / BPR&D, © author) | unclear | **not imported** — reuse terms unclear (D-098) | needs owner/lawyer decision |
| Mukta, Noto Sans Devanagari | OFL-1.1 | bundled fonts (frontend) and embedded in PDFs (`backend/assets/fonts`, licence file included) | OK — fonts may be bundled/embedded; cannot be sold on their own |


**Fonts bundled in `backend/assets/fonts`** (embedded in PDFs): Noto Sans Devanagari and Mukta (Ek Type), both SIL OFL-1.1; licence texts `OFL-LICENSE.txt` and `MUKTA-OFL-LICENSE.txt` are kept next to the font files.
