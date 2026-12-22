# AGENTS.md

WhoKan: an internal skill-discovery platform. People list skills, search colleagues, request help and build reputation; each skill has a forum and a live chat room. Live at `https://whokan.nickknows.net`.

Project status, goals and the open to-do list live in [IDEA.md](IDEA.md). The IdeaBRD tracker app reads and writes that file, so keep its YAML frontmatter (`status`, `progress`) and the `## Todos` checkbox list format intact when you edit it, and tick or add to-dos there when your change completes or creates one.

## Stack

- Backend: Python 3.11, FastAPI 0.95, pydantic **v1**, SQLAlchemy 2, Alembic, PostgreSQL, Redis (chat pub/sub), PyJWT/passlib
- Frontend: static HTML + vanilla JS + Alpine.js, served by `python -m http.server`
- Images `ncging/whokan-backend` and `ncging/whokan-frontend` on Docker Hub; Helm chart `whohelm/` with CNPG Postgres, Redis, ExternalSecrets from OpenBao; ArgoCD

## Layout

```
whokan/backend/main.py          FastAPI app: startup waits for DB, runs Alembic (or create_all when ENVIRONMENT=test), seeds example data; /health
whokan/backend/app/api/         routers: auth, users, skills, help_requests, forum, chat (WebSocket /ws)
whokan/backend/app/core/        config.py (Settings), security.py (JWT/passwords)
whokan/backend/app/db/          models, engine/session, add_example_data
whokan/backend/app/schemas/     pydantic v1 schemas
whokan/backend/alembic/         migrations (the real alembic.ini is whokan/backend/alembic.ini)
whokan/backend/tests/           pytest suite against real Postgres
whokan/frontend/                pages, assets/js (api.js has the {{API_URL}} placeholder), components
whokan/requirements*.txt        shared deps for backend and frontend images; test deps
tests/smoke_test.py             post-deploy smoke test against the live URL
whohelm/                        Helm chart
Dockerfile.backend/.frontend    see the git clone gotcha below
docker-compose.yaml             postgres + backend + frontend
gen_users.py                    bulk-creates fake users via the API
dir-str.py                      debug tree printer
alembic.ini (root)              stray; slated for deletion
generated_*.json                large generated fixtures; slated for untracking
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

`conftest.py` sets a default `SECRET_KEY` and maps `TEST_DATABASE_URL` to `DATABASE_URL`. `pytest-cov` is installed but not used.

Frontend CI only runs `node --check` on `assets/js/*.js` and a non-blocking `html5validator` pass.

Smoke test (hits production by default): `SMOKE_TEST_URL=... python tests/smoke_test.py`.

## Run locally

`docker compose up --build` starts Postgres on 5432, the backend on 8000 and the frontend on 8080. Caveats:

- Compose does not set `SECRET_KEY`, so the backend fails Settings validation until you add it.
- Both images `git clone` GitHub main, so compose runs pushed code, not your working tree. For local iteration, run `uvicorn main:app --reload` from `whokan/backend` with the env above, and serve `whokan/frontend` with `python -m http.server 8080` after replacing `{{API_URL}}`.

## Deploy

- `backend-build.yaml` triggers on pushes touching `whokan/backend/**`, `whokan/requirements*.txt` or `Dockerfile.backend`. It runs pytest with a Postgres service, then builds and pushes `ncging/whokan-backend:{latest,YYYY-MM-DD.HH.MM}`, `sed`s the tag into `whohelm/values.yaml`, commits and pushes, then runs the smoke test against `https://whokan.nickknows.net` (10-minute timeout for the ArgoCD sync).
- `frontend-build.yaml` does the same for `whokan/frontend/**` and `Dockerfile.frontend`, without tests or a smoke test.
- ArgoCD syncs `whohelm/`. The Argo Application is not defined in this repo. Chart-only changes don't trigger either workflow.
- The ingress sends `/api`, `/docs`, `/redoc` and `/openapi.json` to the backend and `/` to the frontend.
- Secrets: ClusterSecretStore `openbao-k8s-backend` (OpenBao KV v2). ExternalSecrets supply `whokan-secret-key` (`SECRET_KEY`) and the CNPG superuser/app-user credentials.
- Migrations run automatically at backend startup via Alembic.

## Conventions

- Add schema changes as Alembic revisions in `whokan/backend/alembic/versions/`; production applies them on startup.
- Stay on pydantic v1 APIs (`BaseSettings`, `@validator`, `orm_mode`) until the planned migration.
- IDEA.md to-dos carry P0–P3 priority prefixes; keep that format.

## Gotchas

- `main.py` has a debug exception handler that returns stack traces (P0 to-do).
- `BACKEND_CORS_ORIGINS` is not set in the backend Deployment, so production falls back to a placeholder origin.
- `frontend-deployment.yaml` sets a dummy `SECRET_KEY` literal the frontend doesn't use (P0 to-do to delete it).
- Prod runs uvicorn with `--reload`, and the image has no probes or resource requests/limits.
- `gen_users.py` posts to the **production** API by default.
- CI build jobs commit to `main`; pull before pushing.

## Other docs

- [IDEA.md](IDEA.md): status and prioritized to-dos
- `README`: outdated (describes an in-memory DB and an old layout); do not trust its setup steps
