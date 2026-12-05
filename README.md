# Advocate Assistant

Practice-management platform for Indian advocates (Marathi-first), with a free client door.
Everything in development runs **free on your laptop** — see [PROMPT.md](PROMPT.md) and [WORKFLOW.md](WORKFLOW.md).

Current phase: **11 — Hardening for pilot (privacy, backups, production setup)**. See [docs/STATUS.md](docs/STATUS.md).

## One-command setup (Docker)

Requirements: [Docker Desktop](https://www.docker.com/products/docker-desktop/) (free for personal use / small businesses; with WSL 2 on Windows).

```bash
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
docker compose up --build
```

Then open:

| What | URL |
|---|---|
| App (frontend) | http://localhost:5173 |
| API docs (Swagger) | http://localhost:8000/api/docs/ |
| Health check | http://localhost:8000/api/v1/health/ |
| Mailpit (all outgoing email) | http://localhost:8025 |

### First-time admin account

```bash
docker compose exec backend python manage.py createsuperuser   # account type: platform admin
```

Platform admins verify advocates at http://localhost:8000/django-admin/ → *Verification requests* → select → *Mark selected as verified*.

All emails (verification, password reset, chamber invitations) appear in **Mailpit**: http://localhost:8025.

The home page shows a **System status** card that calls the real health endpoint (database, pgvector, Redis/Valkey).

## Without Docker (laptop only)

For OCR (searchable PDFs) install **Tesseract 5** with the Marathi and Hindi language data (Windows: the UB-Mannheim installer, tick *Marathi* and *Hindi*; Ubuntu: `apt install tesseract-ocr tesseract-ocr-mar tesseract-ocr-hin`). It is found on PATH or in `C:\Program Files\Tesseract-OCR`; otherwise set `TESSERACT_CMD`. LibreOffice is optional (better Word ↔ PDF layout); without it a built-in converter is used.

Backend (Python 3.12):

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
pytest                        # uses SQLite when DATABASE_URL is not set
```

To run the dev server without Docker you need a database URL, e.g.
`DJANGO_SECRET_KEY=dev DATABASE_URL=sqlite:///dev.sqlite3 python manage.py runserver` (Postgres features will be missing).

Frontend (Node 24):

```bash
cd frontend
npm ci
npm run dev                   # http://localhost:5173, proxies /api to localhost:8000
npm test                      # Vitest
npx playwright install chromium && npm run test:e2e   # starts a real Django (SQLite) + Vite itself
```

Without Docker, `npm run test:e2e` uses `backend/.venv` (set `PYTHON=...` to use another interpreter).

## Checks (same as CI)

| Backend (`backend/`) | Frontend (`frontend/`) |
|---|---|
| `ruff check .` · `ruff format --check .` · `pytest` | `npm run lint` · `npm run typecheck` · `npm test` · `npm run build` · `npm run test:e2e` |

## Docs

- [Architecture](docs/ARCHITECTURE.md) · [Dashboard metrics](docs/METRICS.md) · [Data model](docs/DATA_MODEL.md) · [Status](docs/STATUS.md) · [Decisions](docs/DECISIONS.md) · [Dependencies & licences](docs/DEPENDENCIES.md) · [Deployment (production VM)](docs/DEPLOYMENT.md) · [Compliance checklist (DPDP / CERT-In)](docs/COMPLIANCE.md) · [Demo guide & video tour](docs/DEMO_GUIDE.md)

Use synthetic data only. Never commit `.env`.
