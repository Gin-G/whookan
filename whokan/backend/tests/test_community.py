"""Editing, moderation, notifications, endorsements, admins, paging and limits."""
import os
import subprocess
import sys

import pytest

from app.core import ratelimit
from app.core.config import settings
from app.db.models import Skill, User
from app.db.session import skill_key

API = "/api/v1"


def notes(client, headers):
    return [n["text"] for n in client.get(f"{API}/notifications", headers=headers).json()["items"]]


# --- editing and deleting ---------------------------------------------------

def test_only_authors_edit_and_only_authors_or_admins_delete(
        client, auth_headers, second_auth_headers, admin_headers, python_skill):
    forum = f"{API}/skills/{python_skill}/forum"
    post = client.post(forum, json={"title": "T", "body": "B"}, headers=auth_headers).json()
    assert post["edited_at"] is None
    url = f"{forum}/{post['id']}"
    comment = client.post(f"{url}/comments", json={"body": "C"}, headers=auth_headers).json()
    comment_url = f"{url}/comments/{comment['id']}"

    for headers in (second_auth_headers, admin_headers):
        assert client.put(url, json={"title": "X", "body": "X"}, headers=headers).status_code == 403
        assert client.put(comment_url, json={"body": "X"}, headers=headers).status_code == 403
    assert client.delete(url, headers=second_auth_headers).status_code == 403
    assert client.delete(comment_url, headers=second_auth_headers).status_code == 403

    edited = client.put(url, json={"title": "T2", "body": "B2"}, headers=auth_headers).json()
    assert (edited["title"], edited["body"]) == ("T2", "B2") and edited["edited_at"]
    assert client.put(comment_url, json={"body": "C2"}, headers=auth_headers).json()["body"] == "C2"
    assert client.delete(comment_url, headers=auth_headers).status_code == 204
    assert client.get(url, headers=auth_headers).json()["comments"] == []
    client.post(f"{url}/comments", json={"body": "goes with the post"}, headers=second_auth_headers)
    assert client.delete(url, headers=admin_headers).status_code == 204
    assert client.get(url, headers=auth_headers).status_code == 404


def test_a_post_is_only_found_under_its_own_skill(client, auth_headers, python_skill, db):
    client.post(f"{API}/users/me/skills", json={"name": "Rust"}, headers=auth_headers)
    rust = db.query(Skill).filter(Skill.name == "Rust").one().id
    post = client.post(f"{API}/skills/{python_skill}/forum", json={"title": "T", "body": "B"}, headers=auth_headers).json()
    assert client.delete(f"{API}/skills/{rust}/forum/{post['id']}", headers=auth_headers).status_code == 404


def test_the_room_sees_chat_edits_and_deletions(
        client, auth_headers, second_auth_headers, admin_headers, python_skill):
    chat = f"{API}/skills/{python_skill}/chat"
    token = auth_headers["Authorization"].split()[1]
    with client.websocket_connect(f"{chat}/ws?token={token}") as ws:
        ws.send_text("helo")
        message = ws.receive_json()
        url = f"{chat}/{message['id']}"
        assert client.put(url, json={"content": "x"}, headers=admin_headers).status_code == 403
        assert client.delete(url, headers=second_auth_headers).status_code == 403
        assert client.put(url, json={"content": "hello"}, headers=auth_headers).status_code == 200
        edited = ws.receive_json()
        assert (edited["type"], edited["content"]) == ("edited", "hello") and edited["edited_at"]
        assert client.delete(url, headers=admin_headers).status_code == 204
        assert ws.receive_json() == {"type": "deleted", "id": message["id"]}
    assert client.get(f"{chat}/history", headers=auth_headers).json()["messages"] == []


# --- notifications ----------------------------------------------------------

def test_people_hear_about_help_requests(client, auth_headers, registered_user, second_auth_headers, python_skill):
    def ask():
        return client.post(f"{API}/help-requests", headers=second_auth_headers, json={
            "skill_id": python_skill, "description": "Help", "addressed_to_id": registered_user["id"]}).json()["id"]

    def act(headers, request_id, action):
        assert client.post(f"{API}/help-requests/{request_id}/{action}", headers=headers).status_code == 200

    first = ask()
    act(auth_headers, first, "offer")
    act(auth_headers, first, "withdraw")
    act(auth_headers, first, "offer")
    act(second_auth_headers, first, "confirm")
    second = ask()
    act(second_auth_headers, second, "cancel")  # nobody had offered
    assert notes(client, auth_headers) == [
        "Second User asked for your help", "Second User confirmed that you helped. Thank you!",
        "Second User asked for your help"]
    assert notes(client, second_auth_headers) == [
        "Test User offered to help you with Python",
        "Test User can't help you after all. Your request is open again.",
        "Test User offered to help you with Python"]

    unread = lambda: client.get(f"{API}/notifications", headers=auth_headers).json()["unread"]
    assert unread() == 3
    assert client.post(f"{API}/notifications/read", headers=auth_headers).status_code == 204
    assert unread() == 0
    assert client.get(f"{API}/notifications", headers=second_auth_headers).json()["unread"] == 3


def test_replies_and_mentions_notify_once(client, auth_headers, second_auth_headers, admin_headers, python_skill):
    forum = f"{API}/skills/{python_skill}/forum"
    post = client.post(forum, json={"title": "Q", "body": "Hi @ada admin, @Second Userland"}, headers=auth_headers).json()
    assert notes(client, admin_headers) == ["Test User mentioned you in “Q”"]
    assert notes(client, second_auth_headers) == []  # that's a different name
    comments = f"{forum}/{post['id']}/comments"
    client.post(comments, json={"body": "answer"}, headers=second_auth_headers)
    client.post(comments, json={"body": "@Test User see above"}, headers=second_auth_headers)
    client.post(comments, json={"body": "thanks, me @Test User"}, headers=auth_headers)
    assert notes(client, auth_headers) == ["Second User mentioned you in “Q”", "Second User replied to “Q”"]
    link = client.get(f"{API}/notifications", headers=auth_headers).json()["items"][0]["link"]
    assert link == f"/forum.html?skill_id={python_skill}&skill_name=Python&post={post['id']}"

    token = second_auth_headers["Authorization"].split()[1]
    with client.websocket_connect(f"{API}/skills/{python_skill}/chat/ws?token={token}") as ws:
        ws.send_text("ping @Test User")
        ws.receive_json()
    assert notes(client, auth_headers)[0] == "Second User mentioned you in the Python chat"


# --- skills and endorsements ------------------------------------------------

def test_spellings_of_a_skill_are_one_skill(client, auth_headers, second_auth_headers, db):
    client.post(f"{API}/users/me/skills", json={"name": "Node.js"}, headers=auth_headers)
    for name in ("NodeJS", "node js"):
        assert client.post(f"{API}/users/me/skills", json={"name": name}, headers=auth_headers).status_code == 400
    client.post(f"{API}/users/me/skills/bulk", json={"skills": "nodejs\nC\nC++\nC#\nc #"}, headers=second_auth_headers)
    assert sorted(s.name for s in db.query(Skill)) == ["C", "C#", "C++", "Node.js"]
    found = client.get(f"{API}/users/", params={"skill": "node-js"}, headers=auth_headers).json()
    assert [u["name"] for u in found] == ["Second User"]
    assert client.get(f"{API}/users/", params={"skill": "%"}, headers=auth_headers).json() == []


def test_skill_keys():
    assert skill_key("ASP.NET Core") == "aspnetcore"
    assert skill_key("日本語") == "日本語"
    assert skill_key("---") == "---"


def test_endorsing(client, auth_headers, registered_user, second_auth_headers, python_skill):
    url = f"{API}/users/{registered_user['id']}/skills/{python_skill}/endorse"
    assert client.post(url, headers=auth_headers).status_code == 400
    assert client.post(url, headers=second_auth_headers).json() == {"endorsed": True, "endorsements": 1}
    [seen] = client.get(f"{API}/users/", headers=second_auth_headers).json()
    assert (seen["skills"][0]["endorsements"], seen["skills"][0]["endorsed"]) == (1, True)
    mine = client.get(f"{API}/users/me", headers=auth_headers).json()["skills"][0]
    assert (mine["endorsements"], mine["endorsed"]) == (1, False)
    assert notes(client, auth_headers) == ["Second User endorsed your Python skill"]
    assert client.post(url, headers=second_auth_headers).json() == {"endorsed": False, "endorsements": 0}

    client.post(url, headers=second_auth_headers)
    client.delete(f"{API}/users/me/skills/{python_skill}", headers=auth_headers)
    assert client.post(url, headers=second_auth_headers).status_code == 404
    again = client.post(f"{API}/users/me/skills", json={"name": "Python"}, headers=auth_headers).json()
    assert again["skills"][0]["endorsements"] == 0


# --- admins -----------------------------------------------------------------

def test_admin_pages_are_for_admins(client, auth_headers, registered_user):
    for method, path in (("GET", "users"), ("GET", "skills"), ("GET", "content"),
                         ("PATCH", f"users/{registered_user['id']}"), ("DELETE", f"users/{registered_user['id']}"),
                         ("POST", f"skills/{registered_user['id']}/merge")):
        assert client.request(method, f"{API}/admin/{path}", headers=auth_headers, json={}).status_code == 403
        assert client.request(method, f"{API}/admin/{path}").status_code == 401
    # Nor can anyone appoint themselves.
    client.put(f"{API}/users/me", json={"name": "N", "is_admin": True}, headers=auth_headers)
    assert client.get(f"{API}/users/me", headers=auth_headers).json()["is_admin"] is False


def test_suspending_and_deleting_accounts(client, user_payload, auth_headers, registered_user, admin_headers, python_skill):
    url = f"{API}/admin/users/{registered_user['id']}"
    assert client.patch(url, json={"is_active": False}, headers=admin_headers).json()["is_active"] is False
    assert client.get(f"{API}/users/me", headers=auth_headers).status_code == 403
    login = {"username": user_payload["email"], "password": user_payload["password"]}
    assert client.post(f"{API}/auth/login", data=login).status_code == 403
    assert client.get(f"{API}/users/", headers=admin_headers).json() == []
    client.patch(url, json={"is_active": True}, headers=admin_headers)
    assert client.get(f"{API}/users/me", headers=auth_headers).status_code == 200

    me = client.get(f"{API}/users/me", headers=admin_headers).json()["id"]
    assert client.patch(f"{API}/admin/users/{me}", json={"is_admin": False}, headers=admin_headers).status_code == 400
    assert client.delete(f"{API}/admin/users/{me}", headers=admin_headers).status_code == 400
    assert client.delete(url, headers=admin_headers).status_code == 204
    assert [u["name"] for u in client.get(f"{API}/admin/users", headers=admin_headers).json()] == ["Ada Admin"]


def test_merging_skills_keeps_everything(
        client, auth_headers, registered_user, second_auth_headers, registered_second_user, admin_headers, python_skill, db):
    for headers in (auth_headers, second_auth_headers):
        client.post(f"{API}/users/me/skills", json={"name": "Python 3"}, headers=headers)
    old = db.query(Skill).filter(Skill.name == "Python 3").one().id
    client.post(f"{API}/skills/{old}/forum", json={"title": "Kept", "body": "B"}, headers=auth_headers)
    for user, skill in ((registered_user, old), (registered_user, python_skill), (registered_second_user, old)):
        assert client.post(f"{API}/users/{user['id']}/skills/{skill}/endorse", headers=admin_headers).status_code == 200
    merge = f"{API}/admin/skills/{old}/merge"
    assert client.post(merge, json={"into": str(old)}, headers=admin_headers).status_code == 400
    assert client.post(merge, json={"into": python_skill}, headers=admin_headers).status_code == 204
    assert client.get(f"{API}/admin/skills", headers=admin_headers).json() == [
        {"id": python_skill, "name": "Python", "users": 2}]
    for headers in (auth_headers, second_auth_headers):
        [skill] = client.get(f"{API}/users/me", headers=headers).json()["skills"]
        assert (skill["name"], skill["endorsements"]) == ("Python", 1)
    assert client.get(f"{API}/skills/{python_skill}/forum", headers=auth_headers).json()[0]["title"] == "Kept"


def test_admins_can_delete_what_the_content_list_shows(client, auth_headers, admin_headers, python_skill):
    base = f"{API}/skills/{python_skill}"
    post = client.post(f"{base}/forum", json={"title": "T", "body": "B"}, headers=auth_headers).json()["id"]
    client.post(f"{base}/forum/{post}/comments", json={"body": "C"}, headers=auth_headers)
    with client.websocket_connect(f"{base}/chat/ws?token={auth_headers['Authorization'].split()[1]}") as ws:
        ws.send_text("M")
        ws.receive_json()
    items = client.get(f"{API}/admin/content", headers=admin_headers).json()
    assert [(i["kind"], i["text"]) for i in items] == [("chat message", "M"), ("comment", "C"), ("post", "T: B")]
    for item in items:
        assert client.delete(f"{API}/skills/{item['path']}", headers=admin_headers).status_code == 204
    assert client.get(f"{API}/admin/content", headers=admin_headers).json() == []


def test_anyone_can_be_asked_by_skill_name(client, auth_headers, second_auth_headers, python_skill):
    def ask(**fields):
        return client.post(f"{API}/help-requests", json={"description": "x", **fields}, headers=second_auth_headers)
    assert ask(skill_name="python").json()["skill_id"] == python_skill
    assert ask(skill_name=" Welding ").json()["skill_name"] == "Welding"
    for nothing in ({}, {"skill_name": "  "}):
        assert ask(**nothing).status_code == 422
    seen = client.get(f"{API}/help-requests", headers=auth_headers).json()
    assert {r["skill_name"] for r in seen} == {"Python", "Welding"}


def test_other_people_do_not_see_your_email(client, auth_headers, registered_user, second_auth_headers):
    [seen] = client.get(f"{API}/users/", headers=second_auth_headers).json()
    assert seen["name"] == registered_user["name"] and seen["email"] is None
    assert client.get(f"{API}/users/me", headers=auth_headers).json()["email"] == registered_user["email"]


# --- paging and limits ------------------------------------------------------

def test_lists_come_in_pages(client, auth_headers, second_auth_headers, admin_headers, python_skill):
    names = [client.get(f"{API}/users/", params={"limit": 1, "offset": n}, headers=auth_headers).json() for n in range(3)]
    assert [[u["name"] for u in page] for page in names] == [["Ada Admin"], ["Second User"], []]
    for n in range(3):
        client.post(f"{API}/help-requests", json={"skill_id": python_skill, "description": str(n)}, headers=second_auth_headers)
    page = client.get(f"{API}/help-requests", params={"limit": 2, "offset": 1}, headers=auth_headers).json()
    assert [r["description"] for r in page] == ["1", "0"]
    for path in ("users/", "help-requests", f"skills/{python_skill}/forum"):
        for bad in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
            assert client.get(f"{API}/{path}", params=bad, headers=auth_headers).status_code == 422


@pytest.fixture()
def limits(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMITS", True)
    monkeypatch.setattr(ratelimit.time, "time", lambda: 1_000_000.0)
    ratelimit._memory.clear()


def test_password_guessing_is_slowed_down(client, user_payload, registered_user, limits, monkeypatch):
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "CF-Connecting-IP")
    def login(password, ip):
        return client.post(f"{API}/auth/login", headers={"CF-Connecting-IP": ip},
                           data={"username": user_payload["email"], "password": password}).status_code
    # Ten tries at one account, even from different places
    assert [login("wrong", f"203.0.113.{n}") for n in range(11)] == [401] * 10 + [429]
    assert login(user_payload["password"], "203.0.113.99") == 429
    monkeypatch.setattr(ratelimit.time, "time", lambda: 1_001_000.0)
    assert login(user_payload["password"], "203.0.113.99") == 200


def test_posting_is_limited_per_person(client, auth_headers, second_auth_headers, python_skill, limits):
    ask = lambda headers: client.post(f"{API}/help-requests", headers=headers, json={
        "skill_id": python_skill, "description": "x"}).status_code
    assert [ask(auth_headers) for _ in range(21)] == [200] * 20 + [429]
    assert ask(second_auth_headers) == 200


def test_chat_flooding_is_stopped(client, auth_headers, python_skill, limits):
    token = auth_headers["Authorization"].split()[1]
    with client.websocket_connect(f"{API}/skills/{python_skill}/chat/ws?token={token}") as ws:
        for _ in range(31):
            ws.send_text("spam")
        assert [ws.receive_json()["type"] for _ in range(31)] == ["message"] * 30 + ["error"]


def test_appointing_the_first_admin(client, registered_user, db):
    run = lambda email: subprocess.run([sys.executable, "-m", "app.set_admin", email], env=os.environ).returncode
    assert run("nobody@example.com") == 1
    assert run(registered_user["email"]) == 0
    assert db.query(User).filter(User.is_admin).one().email == registered_user["email"]
