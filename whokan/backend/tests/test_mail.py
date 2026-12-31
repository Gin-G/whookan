"""Confirming an email address, and choosing a new password by email."""
import re
import smtplib

import jwt
import pytest
from starlette.websockets import WebSocketDisconnect

from app import mail
from app.core import ratelimit
from app.core.config import settings
from app.db.models import User

API = "/api/v1"


@pytest.fixture()
def outbox(monkeypatch):
    """What would have been sent, with email set up."""
    sent = []

    class Server:
        def __init__(self, host, port, timeout):
            assert (host, port) == ("smtp.gmail.com", 465)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def login(self, name, password):
            assert (name, password) == ("site@example.com", "app password")

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(smtplib, "SMTP_SSL", Server)
    monkeypatch.setattr(settings, "MAIL_USERNAME", "site@example.com")
    monkeypatch.setattr(settings, "MAIL_PASSWORD", "app password")
    monkeypatch.setattr(settings, "SITE_URL", "https://whokan.example")
    monkeypatch.setattr(settings, "MAIL_TO_EXAMPLES", True)
    return sent


def link(message, page):
    return re.search(rf"^https://whokan\.example/{page}\.html#(\S+)$", message.get_content(), re.M).group(1)


def forgot(client, email):
    return client.post(f"{API}/auth/forgot", json={"email": email})


def reset(client, token, password="a new password"):
    return client.post(f"{API}/auth/reset", json={"token": token, "password": password})


def sign_in(client, email, password):
    return client.post(f"{API}/auth/login", data={"username": email, "password": password})


def test_a_forgotten_password_can_be_replaced(client, outbox, user_payload, auth_headers, python_skill):
    outbox.clear()
    assert forgot(client, "TestUser@Example.com").status_code == 202  # however it is capitalized
    [message] = outbox
    assert message["To"] == user_payload["email"] and message["From"] == "WhoKan <site@example.com>"
    assert user_payload["name"] not in message.get_content()
    token = link(message, "reset")
    assert reset(client, token, "short").status_code == 422
    assert reset(client, token).status_code == 204
    assert sign_in(client, user_payload["email"], user_payload["password"]).status_code == 401
    new = sign_in(client, user_payload["email"], "a new password")
    assert new.status_code == 200
    # Everyone signed in with the old password is out, chat included
    assert client.get(f"{API}/users/me", headers=auth_headers).status_code == 401
    old = auth_headers["Authorization"].removeprefix("Bearer ")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"{API}/skills/{python_skill}/chat/ws?token={old}") as socket:
            socket.receive_json()
    with client.websocket_connect(f"{API}/skills/{python_skill}/chat/ws?token={new.json()['access_token']}"):
        pass
    # The link got there, so the address is theirs; and it works once
    me = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {new.json()['access_token']}"}).json()
    assert me["email_verified"] is True
    assert reset(client, token).status_code == 400


def test_strangers_and_the_suspended_look_the_same(client, outbox, db, registered_user, user_payload):
    outbox.clear()
    known = forgot(client, user_payload["email"])
    unknown = forgot(client, "nobody@example.com")
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert len(outbox) == 1
    db.query(User).update({"is_active": False})
    db.commit()
    assert forgot(client, user_payload["email"]).json() == known.json()
    assert len(outbox) == 1
    assert reset(client, link(outbox[0], "reset")).status_code == 400
    forgot(client, "%@example.com"), forgot(client, "test_ser@example.com")  # not patterns
    assert len(outbox) == 1


def test_registering_sends_a_link_that_confirms(client, outbox, user_payload, auth_headers, second_auth_headers, admin_headers):
    first = next(m for m in outbox if m["To"] == user_payload["email"])
    me = client.get(f"{API}/users/me", headers=auth_headers).json()
    assert me["email_verified"] is False
    token = link(first, "confirm")
    for _ in range(2):  # opening it again is fine
        assert client.post(f"{API}/auth/confirm", json={"token": token}).status_code == 204
    assert client.get(f"{API}/users/me", headers=auth_headers).json()["email_verified"] is True
    seen = client.get(f"{API}/users/", headers=second_auth_headers).json()
    assert {u["email_verified"] for u in seen} == {None}  # nobody else's business
    users = client.get(f"{API}/admin/users", headers=admin_headers).json()
    assert [u["email"] for u in users if u["email_verified_at"]] == [user_payload["email"]]
    # Confirmed: nothing more to send. Not yet: again on request.
    outbox.clear()
    assert client.post(f"{API}/users/me/confirmation", headers=auth_headers).status_code == 202
    assert not outbox
    client.post(f"{API}/users/me/confirmation", headers=second_auth_headers)
    assert [m["To"] for m in outbox] == ["second@example.com"]


def test_each_token_works_for_one_thing(client, outbox, user_payload, auth_headers):
    confirm = link(outbox[0], "confirm")
    forgot(client, user_payload["email"])
    new_password = link(outbox[1], "reset")
    signed_in = auth_headers["Authorization"].removeprefix("Bearer ")
    for token in (confirm, new_password):
        assert client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    for token in (confirm, signed_in, "", "x", new_password[:-2]):
        assert reset(client, token).status_code == 400
    for token in (new_password, signed_in, "x"):
        assert client.post(f"{API}/auth/confirm", json={"token": token}).status_code == 400
    claims = jwt.decode(new_password, options={"verify_signature": False})
    for changed in ({"exp": 1}, {"email": "other@example.com"}, {"pw": "0" * 32}, {"pw": None}):
        forged = jwt.encode({**claims, **changed}, settings.SECRET_KEY, algorithm="HS256")
        assert reset(client, forged).status_code == 400
    no_mark = jwt.encode({"exp": claims["exp"], "sub": user_payload["email"]}, settings.SECRET_KEY, algorithm="HS256")
    assert client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {no_mark}"}).status_code == 401


def test_limits(client, outbox, monkeypatch, user_payload):
    monkeypatch.setattr(settings, "RATE_LIMITS", True)
    monkeypatch.setattr(ratelimit, "_redis", None)
    monkeypatch.setattr(ratelimit, "_memory", {})
    client.post(f"{API}/users/", json=user_payload)
    answers = {forgot(client, user_payload["email"].upper()).status_code for _ in range(5)}
    assert answers == {202}  # says nothing, but stops
    assert len(outbox) == 3
    headers = {"Authorization": "Bearer " + sign_in(
        client, user_payload["email"], user_payload["password"]).json()["access_token"]}
    assert client.post(f"{API}/users/me/confirmation", headers=headers).status_code == 429
    monkeypatch.setattr(settings, "MAIL_A_DAY", 3)
    client.post(f"{API}/users/", json={**user_payload, "email": "late@example.com"})
    assert len(outbox) == 3


def test_a_broken_mail_server_breaks_nothing_else(client, outbox, monkeypatch, user_payload, caplog):
    def refuse(self, name, password):
        raise smtplib.SMTPAuthenticationError(535, b"for site@example.com")
    monkeypatch.setattr(smtplib.SMTP_SSL, "login", refuse)
    assert client.post(f"{API}/users/", json=user_payload).status_code == 200
    assert forgot(client, user_payload["email"]).status_code == 202


def test_made_up_addresses_get_nothing(client, outbox, monkeypatch, user_payload):
    monkeypatch.setattr(settings, "MAIL_TO_EXAMPLES", False)
    for address in ("a@example.com", "a@mail.example.org", "a@notexample.com"):
        client.post(f"{API}/users/", json={**user_payload, "email": address})
    assert [m["To"] for m in outbox] == ["a@notexample.com"]


def test_without_email_set_up(client, user_payload, auth_headers, monkeypatch):
    assert not mail.enabled()
    assert forgot(client, user_payload["email"]).status_code == 503
    assert client.post(f"{API}/users/me/confirmation", headers=auth_headers).status_code == 503
    assert client.get(f"{API}/users/me", headers=auth_headers).json()["email_verified"] is None
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    said = []
    monkeypatch.setattr(mail.log, "info", lambda text, *args: said.append(text % args))
    assert forgot(client, user_payload["email"]).status_code == 202
    assert "/reset.html#" in said[0]
