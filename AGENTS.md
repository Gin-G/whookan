# AGENTS.md

WhoKan: an internal skill-discovery platform. People list skills, search colleagues, request help and build reputation; each skill has a forum and a live chat room. Live at `https://whokan.nickknows.net`.

Project status, goals and the open to-do list live in [IDEA.md](IDEA.md). The IdeaBRD tracker app reads and writes that file, so keep its YAML frontmatter (`status`, `progress`) and the `## Todos` checkbox list format intact when you edit it, and tick or add to-dos there when your change completes or creates one.

## Stack

- Backend: Python 3.11, FastAPI, pydantic 2, SQLAlchemy 2, Alembic, PostgreSQL, Redis (chat pub/sub), PyJWT/passlib
- Frontend: static HTML + vanilla JS + Alpine.js, served by `python -m http.server`
- Images `ncging/whokan-backend` and `ncging/whokan-frontend` on Docker Hub; Helm chart `whohelm/` with CNPG Postgres, Redis, ExternalSecrets from OpenBao; ArgoCD

## Layout

```
whokan/backend/main.py          FastAPI app: startup waits for DB, runs Alembic (or create_all when ENVIRONMENT=test), seeds example data; /health
whokan/backend/app/api/         routers: auth, users, skills, help_requests, forum, chat (WebSocket /ws)
whokan/backend/app/core/        config.py (Settings), security.py (JWT/passwords)
whokan/backend/app/db/          models, engine/session, add_example_data
whokan/backend/app/schemas/     pydantic schemas
whokan/backend/alembic/         migrations (the real alembic.ini is whokan/backend/alembic.ini)
whokan/backend/tests/           pytest suite against real Postgres
whokan/frontend/                pages, assets/js (api.js has the {{API_URL}} placeholder), components
whokan/requirements*.txt        shared deps for backend and frontend images; test deps
tests/browser_test.py           three people using the site in Chromium
tests/smoke_test.py             post-deploy smoke test against the live URL
whohelm/                        Helm chart
Dockerfile.backend/.frontend    build from the working tree
docker-compose.yaml             postgres + backend + frontend
gen_users.py                    bulk-creates fake users via the API
dir-str.py                      debug tree printer
```

## Setup

```
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r whokan/requirements.txt -r whokan/requirements-test.txt
```

Backend env (see `app/core/config.py`):

- `SECRET_KEY` is required; Settings raises if it is empty.
- `DATABASE_URL`, or `POSTGRES_{HOST,PORT,USER,PASSWORD,DB}` to build it.
- `ENVIRONMENT` is `development`, `production` or `test`.
- Also read: `BACKEND_CORS_ORIGINS`, `REDIS_URL`, `DEBUG`, `API_V1_STR` (default `/api/v1`), `ACCESS_TOKEN_EXPIRE_MINUTES`, `LOG_LEVEL`.

Frontend env: `API_URL`, which is substituted into `index.html` and `assets/js/api.js` at container start.

## Build

```
docker build -f Dockerfile.backend -t whokan-backend .
docker build -f Dockerfile.frontend -t whokan-frontend .
```

## Test

The backend suite needs a Postgres database, as CI does:

```
cd whokan/backend
TEST_DATABASE_URL=postgresql://<user>:<pass>@localhost:5432/whokan_test \
SECRET_KEY=<32+ chars> ENVIRONMENT=test pytest tests/ -v --tb=short
```

`conftest.py` sets a default `SECRET_KEY` and maps `TEST_DATABASE_URL` to `DATABASE_URL`. CI fails under 85% coverage. `test_startup.py` creates and drops its own `whokan_startup` database, so the test user must be allowed to.

Frontend CI only runs `node --check` on `assets/js/*.js` and a non-blocking `html5validator` pass.

Browser test: `DATABASE_URL=<an empty database> python tests/browser_test.py`; add `BROWSER_CHANNEL=chrome` to use the installed Chrome.

Smoke test (hits production by default): `SMOKE_TEST_URL=... python tests/smoke_test.py`.

## Run locally

`docker compose up --build` starts Postgres on 5432, the backend on 8000 (reloading from the working tree) and the frontend on 8080. An empty database gets example users (`jane@example.com`, password `password123`). Settings are described in `.env.example`.

## Deploy

- `backend-build.yaml` triggers on pushes touching `whokan/backend/**`, `whokan/requirements*.txt`, `Dockerfile.backend`, `whohelm/**` or `tests/**`; pull requests run the tests only. It runs pytest with a Postgres service, then builds and pushes `ncging/whokan-backend:{latest,YYYY-MM-DD.HH.MM}`, `sed`s the tag into `whohelm/values.yaml`, commits and pushes, then runs the smoke test against `https://whokan.nickknows.net` (10-minute timeout for the ArgoCD sync).
- `frontend-build.yaml` does the same for `whokan/frontend/**` and `Dockerfile.frontend`, without a smoke test. Both wait for `browser-tests.yaml`.
- ArgoCD syncs `whohelm/`. The Argo Application is not defined in this repo.
- The ingress sends `/health`, `/api`, `/docs`, `/redoc` and `/openapi.json` to the backend and `/` to the frontend.
- Secrets: ClusterSecretStore `openbao-k8s-backend` (OpenBao KV v2). ExternalSecrets supply `whokan-secret-key` (`SECRET_KEY`) and the CNPG superuser/app-user credentials.
- Email: ExternalSecret `whokan-mail` takes the address from OpenBao `whokan/mail_username` and the app password from `skitunes/mail-password` (SkiTunes sends from the same mailbox). Without it the site runs and sends nothing. The address stays out of this public repo.
- Migrations run automatically at backend startup via Alembic. A database without an `alembic_version` table is taken to be at `0001`.

## Conventions

- Add schema changes as Alembic revisions in `whokan/backend/alembic/versions/`; production applies them on startup.
- Logs go through `app/core/logs.py`: JSON in production, with `token=` values hidden. Don't add other handlers. `/metrics` is scraped by Prometheus inside the cluster and not routed by the ingress.
- IDEA.md to-dos carry P0–P3 priority prefixes; keep that format.

## Gotchas

- Put text from users into HTML only through `escapeHtml()` (`assets/js/app.js`): login tokens are in localStorage, so an unescaped name can steal accounts.
- Emails (`app/mail.py`) must not contain names or other text from users, or the site can be used to send adverts. Links carry their token after `#`, which keeps it out of logs.
- Sign-in tokens hold a mark of the password hash (`password_mark`), so a new password signs out everywhere. Decode them only with `read_token` in `app/deps.py`.
- The help request flow is described at the top of `help_requests.py`. Only the requester may confirm; keep it that way.
- Versions in `requirements.txt` are pinned on purpose. SQLAlchemy 2.1 changes the default Postgres driver, and uvicorn needs `websockets` for chat (the test client doesn't, so tests can't notice it missing).
- `BACKEND_CORS_ORIGINS` must be a JSON list.
- CI build jobs commit to `main`; pull before pushing.

## Other docs

- [IDEA.md](IDEA.md): status and prioritized to-dos
- [README.md](README.md): overview and setup

## Decisions

- One shared site with one account per person, not a copy or tenant per company. Companies and communities may later become "spaces" with their own members, forums and chat.
- `helped_count` doesn't decay. Revisit if early users come to dominate the ranks.
- Chat and Redis stay, though chat had no use yet when checked on 2026-12-29: it had never worked live before that day.
- The cluster's nightly `db-backup` job (namespace `backups`) dumps the database, so the chart has no backup of its own.
- Email goes out through one Gmail mailbox, free and enough for a few users: at most 3 an hour to one address and `MAIL_A_DAY` in all. An unconfirmed address only brings a reminder on every page; nothing is locked.
- Email addresses are shown only to their owner and admins.
