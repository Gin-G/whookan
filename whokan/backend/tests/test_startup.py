"""Starting up in production: migrations, seeding, and errors."""
import json
import logging
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.schemas.user import rank

BASE = make_url(os.environ["DATABASE_URL"])
START = "from fastapi.testclient import TestClient; from main import app; TestClient(app).__enter__()"


@pytest.fixture()
def empty_db():
    admin = create_engine(BASE, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text("DROP DATABASE IF EXISTS whokan_startup"))
        c.execute(text("CREATE DATABASE whokan_startup"))
    engine = create_engine(BASE.set(database="whokan_startup"))
    yield engine
    engine.dispose()
    with admin.connect() as c:
        c.execute(text("DROP DATABASE whokan_startup WITH (FORCE)"))


def run(engine, *command, **env):
    subprocess.run([sys.executable, *command], check=True, env={
        **os.environ, "ENVIRONMENT": "production", **env,
        "DATABASE_URL": engine.url.render_as_string(hide_password=False)})


def columns(engine):
    return {c["name"] for c in inspect(engine).get_columns("help_requests")}


@pytest.mark.parametrize("before", ["empty", "at 0001", "made by create_all"])
def test_production_start_migrates_and_adds_no_example_users(empty_db, before):
    if before != "empty":
        run(empty_db, "-m", "alembic", "upgrade", "0001")
        assert "addressed_to_id" not in columns(empty_db)
    if before == "made by create_all":
        with empty_db.begin() as c:
            c.execute(text("DROP TABLE alembic_version"))
    run(empty_db, "-c", START)
    run(empty_db, "-c", START)  # and again, as on every restart
    assert "addressed_to_id" in columns(empty_db)
    with empty_db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM app_users")).scalar() == 0


def test_replicas_can_start_together(empty_db):
    env = {**os.environ, "ENVIRONMENT": "production", "DATABASE_URL": empty_db.url.render_as_string(hide_password=False)}
    replicas = [subprocess.Popen([sys.executable, "-c", START], env=env) for _ in range(3)]
    assert [r.wait() for r in replicas] == [0, 0, 0]


def test_upgrading_merges_spellings_of_a_skill(empty_db):
    run(empty_db, "-m", "alembic", "upgrade", "0002")
    ids = [f"00000000-0000-0000-0000-00000000000{n}" for n in range(6)]
    ann, bob, nodejs, node_js, nodedot, cpp = ids
    with empty_db.begin() as c:
        for i, email in ((ann, "a"), (bob, "b")):
            c.execute(text("INSERT INTO app_users (id, email, name, hashed_password) VALUES (:i, :e, :e, '')"), {"i": i, "e": email})
        for i, name in ((nodejs, "NodeJS"), (node_js, "node js"), (nodedot, "Node.js"), (cpp, "C++")):
            c.execute(text("INSERT INTO skills (id, name) VALUES (:i, :n)"), {"i": i, "n": name})
        for user, skill in ((ann, nodedot), (bob, nodedot), (ann, nodejs), (bob, cpp)):
            c.execute(text("INSERT INTO user_skills VALUES (:u, :s)"), {"u": user, "s": skill})
        c.execute(text("INSERT INTO forum_posts (id, skill_id, author_id, title, body) VALUES (:i, :s, :a, 't', 'b')"),
                  {"i": ann, "s": node_js, "a": ann})
    run(empty_db, "-m", "alembic", "upgrade", "head")
    with empty_db.connect() as c:
        assert c.execute(text("SELECT name, key FROM skills ORDER BY name")).all() == [("C++", "c++"), ("Node.js", "nodejs")]
        assert c.execute(text("SELECT count(*) FROM user_skills")).scalar() == 3
        assert str(c.execute(text("SELECT skill_id FROM forum_posts")).scalar()) == nodedot
def test_tables_older_than_alembic_are_repaired(empty_db):
    run(empty_db, "-m", "alembic", "upgrade", "0002")
    ids = {"user": "00000000-0000-0000-0000-000000000001", "example": "00000000-0000-0000-0000-000000000002"}
    with empty_db.begin() as c:
        # What the live database looked like
        for statement in (
            "CREATE TABLE users (id uuid PRIMARY KEY)",
            "ALTER TABLE user_skills DROP CONSTRAINT user_skills_user_id_fkey",
            "ALTER TABLE help_requests DROP CONSTRAINT help_requests_requester_id_fkey, "
            "DROP CONSTRAINT help_requests_helper_id_fkey, DROP COLUMN skill_id, "
            "ADD COLUMN title varchar NOT NULL, ADD COLUMN skill_needed varchar NOT NULL",
            "INSERT INTO users VALUES (:user), (:example)",
            "INSERT INTO app_users (id, email, name, hashed_password) VALUES (:user, 'a', 'a', '')",
            "INSERT INTO skills (id, name) VALUES (:user, 'Python')",
            "INSERT INTO user_skills VALUES (:user, :user), (:example, :user)",
            "ALTER TABLE user_skills ADD CONSTRAINT user_skills_user_id_fkey FOREIGN KEY (user_id) REFERENCES users",
            "ALTER TABLE help_requests ADD CONSTRAINT help_requests_requester_id_fkey FOREIGN KEY (requester_id) REFERENCES users, "
            "ADD CONSTRAINT help_requests_helper_id_fkey FOREIGN KEY (helper_id) REFERENCES users",
        ):
            c.execute(text(statement), {k: v for k, v in ids.items() if f":{k}" in statement})
    run(empty_db, "-m", "alembic", "upgrade", "head")
    with empty_db.connect() as c:
        assert [str(u) for u in c.execute(text("SELECT user_id FROM user_skills")).scalars()] == [ids["user"]]
        targets = c.execute(text(
            "SELECT conrelid::regclass::text, confrelid::regclass::text FROM pg_constraint WHERE contype = 'f' "
            "AND conrelid IN ('user_skills'::regclass, 'help_requests'::regclass) ORDER BY 1, 2")).all()
    assert targets == [("help_requests", "app_users")] * 3 + [("help_requests", "skills"),
                                                             ("user_skills", "app_users"), ("user_skills", "skills")]
    assert {"title", "skill_needed"}.isdisjoint(columns(empty_db))


def test_migrations_match_the_models(empty_db):
    run(empty_db, "-m", "alembic", "upgrade", "head")
    run(empty_db, "-c", "from sqlalchemy import inspect; from app.db.database import engine; "
        "from app.db.models import Base; i = inspect(engine); "
        "assert all({c.name for c in t.columns} == {c['name'] for c in i.get_columns(t.name)} "
        "for t in Base.metadata.sorted_tables)")


def test_errors_reveal_nothing(client, monkeypatch, auth_headers):
    from app.api.endpoints import help_requests
    def broken(*args):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(help_requests, "_serialize_request", broken)
    monkeypatch.setattr(help_requests, "get_skill_by_id", broken)
    resp = TestClient(client.app, raise_server_exceptions=False).post(
        "/api/v1/help-requests", headers=auth_headers,
        json={"skill_id": "00000000-0000-0000-0000-000000000001", "description": "x"})
    assert resp.status_code == 500
    assert resp.text == "Internal Server Error"


def test_origins_come_from_the_environment(monkeypatch):
    from app.core.config import Settings
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("BACKEND_CORS_ORIGINS", '["https://whokan.example"]')
    assert Settings().BACKEND_CORS_ORIGINS == ["https://whokan.example"]


def test_ranks():
    assert [rank(n) for n in (0, 1, 4, 5, 10, 19, 20)] == [
        "Newcomer", "Helper", "Helper", "Skilled", "Expert", "Expert", "Master"]


def test_logs_are_json_without_tokens(monkeypatch):
    from app.core.logs import JsonFormatter
    try:
        raise RuntimeError("broken")
    except RuntimeError:
        record = logging.LogRecord("uvicorn.error", logging.INFO, "", 0, '"WebSocket %s" [accepted]',
                                   ("/chat/ws?token=eyJ.abc-_.x&b=1",), sys.exc_info())
    entry = json.loads(JsonFormatter().format(record))
    assert entry["message"] == '"WebSocket /chat/ws?token=hidden&b=1" [accepted]'
    assert "RuntimeError: broken" in entry["exception"]


def test_metrics_count_requests_by_route(client, auth_headers):
    client.get("/api/v1/users/me", headers=auth_headers)
    metrics = client.get("/metrics").text
    assert 'handler="/api/v1/users/me"' in metrics and "test" not in metrics


def test_secret_key_is_required(monkeypatch):
    from app.core.config import Settings
    monkeypatch.setenv("SECRET_KEY", "")
    with pytest.raises(ValueError):
        Settings()
