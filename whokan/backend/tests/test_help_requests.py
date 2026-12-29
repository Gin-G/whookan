"""Tests for help request endpoints.

Endpoints:
  POST   /api/v1/help-requests          – create a help request
  GET    /api/v1/help-requests          – list open requests (excluding own)
  POST   /api/v1/help-requests/confirm  – confirm help was provided
"""
import pytest
from app.db.models import Skill


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def skill_id(client, auth_headers):
    """Add a skill as the primary user and return its UUID from the DB."""
    client.post("/api/v1/users/me/skills", json={"name": "Python"}, headers=auth_headers)


@pytest.fixture()
def skill_uuid(client, auth_headers, skill_id, db):
    skill = db.query(Skill).filter(Skill.name == "Python").first()
    assert skill is not None
    return str(skill.id)


# ---------------------------------------------------------------------------
# Create help request  POST /api/v1/help-requests
# ---------------------------------------------------------------------------

def test_create_help_request_returns_200(client, second_auth_headers, registered_second_user, skill_uuid):
    resp = client.post(
        "/api/v1/help-requests",
        json={"skill_id": skill_uuid, "description": "Need help with asyncio"},
        headers=second_auth_headers,
    )
    assert resp.status_code == 200


def test_create_help_request_response_fields(client, second_auth_headers, registered_second_user, skill_uuid):
    resp = client.post(
        "/api/v1/help-requests",
        json={"skill_id": skill_uuid, "description": "Need asyncio help"},
        headers=second_auth_headers,
    )
    data = resp.json()
    assert "id" in data
    assert data["status"] == "open"
    assert "requester_id" in data
    assert data["skill_id"] == skill_uuid
    assert data["description"] == "Need asyncio help"
    assert data["requester_name"] == "Second User"
    assert data["skill_name"] == "Python"


def test_create_help_request_status_defaults_to_open(client, second_auth_headers, registered_second_user, skill_uuid):
    resp = client.post(
        "/api/v1/help-requests",
        json={"skill_id": skill_uuid, "description": "Help needed"},
        headers=second_auth_headers,
    )
    assert resp.json()["status"] == "open"


def test_create_help_request_unauthorized_returns_401(client, skill_uuid):
    resp = client.post(
        "/api/v1/help-requests",
        json={"skill_id": skill_uuid, "description": "Help"},
    )
    assert resp.status_code == 401


def test_create_help_request_missing_fields_returns_422(client, auth_headers):
    resp = client.post("/api/v1/help-requests", json={}, headers=auth_headers)
    assert resp.status_code == 422


def test_create_help_request_missing_description_returns_422(client, auth_headers, skill_uuid):
    resp = client.post(
        "/api/v1/help-requests",
        json={"skill_id": skill_uuid},
        headers=auth_headers,
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# List help requests  GET /api/v1/help-requests
# ---------------------------------------------------------------------------

def test_list_help_requests_returns_200(client, auth_headers):
    resp = client.get("/api/v1/help-requests", headers=auth_headers)
    assert resp.status_code == 200


def test_list_help_requests_returns_list(client, auth_headers):
    assert isinstance(client.get("/api/v1/help-requests", headers=auth_headers).json(), list)


def test_list_help_requests_empty_when_none_exist(client, auth_headers):
    assert client.get("/api/v1/help-requests", headers=auth_headers).json() == []


def test_list_help_requests_shows_other_users_requests(
    client, auth_headers, second_auth_headers, registered_second_user, skill_uuid
):
    # Second user creates a request
    client.post(
        "/api/v1/help-requests",
        json={"skill_id": skill_uuid, "description": "Need help"},
        headers=second_auth_headers,
    )
    # First user can see it
    resp = client.get("/api/v1/help-requests", headers=auth_headers)
    assert len(resp.json()) == 1
    data = resp.json()[0]
    assert data["description"] == "Need help"
    assert data["requester_name"] == "Second User"
    assert data["skill_name"] == "Python"


def test_list_help_requests_excludes_own_requests(
    client, auth_headers, skill_uuid
):
    # User creates their own request
    client.post(
        "/api/v1/help-requests",
        json={"skill_id": skill_uuid, "description": "My own request"},
        headers=auth_headers,
    )
    # Should not appear in their own list
    resp = client.get("/api/v1/help-requests", headers=auth_headers)
    assert resp.json() == []


def test_list_help_requests_only_shows_open_requests(
    client, auth_headers, second_auth_headers, registered_second_user, skill_uuid, db
):
    from app.db.models import HelpRequest as HelpRequestModel
    from uuid import uuid4

    # Create a completed request directly in DB
    from app.db.models import User
    second_user = db.query(User).filter(User.email == "second@example.com").first()
    skill = db.query(Skill).filter(Skill.name == "Python").first()

    hr = HelpRequestModel(
        id=uuid4(),
        skill_id=skill.id,
        description="Already done",
        status="completed",
        requester_id=second_user.id,
    )
    db.add(hr)
    db.commit()

    resp = client.get("/api/v1/help-requests", headers=auth_headers)
    assert all(r["status"] == "open" for r in resp.json())


def test_list_help_requests_unauthorized_returns_401(client):
    assert client.get("/api/v1/help-requests").status_code == 401


# ---------------------------------------------------------------------------
# From asking to being credited. The first user knows Python; the second asks.
# ---------------------------------------------------------------------------

def ask(client, headers, skill_uuid, **extra):
    resp = client.post("/api/v1/help-requests", headers=headers,
                       json={"skill_id": skill_uuid, "description": "Help", **extra})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def act(client, headers, request_id, action):
    return client.post(f"/api/v1/help-requests/{request_id}/{action}", headers=headers)


def helped(client, headers):
    return client.get("/api/v1/users/me", headers=headers).json()["helped_count"]


def listed(client, headers, path=""):
    return [r["id"] for r in client.get(f"/api/v1/help-requests{path}", headers=headers).json()]


@pytest.fixture()
def third_auth_headers(client):
    client.post("/api/v1/users/", json={"email": "third@example.com", "name": "Third", "password": "thirdpassword1"})
    token = client.post("/api/v1/auth/login",
                        data={"username": "third@example.com", "password": "thirdpassword1"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_the_whole_flow_credits_the_helper_once(client, auth_headers, second_auth_headers, registered_user, skill_uuid):
    helper, requester = auth_headers, second_auth_headers
    request_id = ask(client, requester, skill_uuid)

    offered = act(client, helper, request_id, "offer").json()
    assert offered["status"] == "in_progress"
    assert offered["helper_id"] == registered_user["id"] and offered["helper_name"] == "Test User"
    assert helped(client, helper) == 0  # offering isn't helping
    assert listed(client, helper) == []
    assert listed(client, helper, "/mine") == listed(client, requester, "/mine") == [request_id]

    assert act(client, requester, request_id, "confirm").json()["status"] == "completed"
    assert helped(client, helper) == 1
    assert act(client, requester, request_id, "confirm").status_code == 409
    assert helped(client, helper) == 1
    assert listed(client, helper, "/mine") == []


def test_helpers_cannot_credit_themselves(client, auth_headers, second_auth_headers, skill_uuid):
    request_id = ask(client, second_auth_headers, skill_uuid)
    assert act(client, auth_headers, request_id, "confirm").status_code == 403
    act(client, auth_headers, request_id, "offer")
    assert act(client, auth_headers, request_id, "confirm").status_code == 403
    # Nor by asking and answering alone.
    own = ask(client, auth_headers, skill_uuid)
    assert act(client, auth_headers, own, "offer").status_code == 403
    assert act(client, auth_headers, own, "confirm").status_code == 409
    assert helped(client, auth_headers) == 0


def test_cancelled_requests_are_finished(client, auth_headers, second_auth_headers, skill_uuid):
    request_id = ask(client, second_auth_headers, skill_uuid)
    assert act(client, auth_headers, request_id, "cancel").status_code == 403
    act(client, auth_headers, request_id, "offer")
    assert act(client, second_auth_headers, request_id, "cancel").json()["status"] == "cancelled"
    for headers, action in ((second_auth_headers, "confirm"), (second_auth_headers, "cancel"),
                            (auth_headers, "offer"), (auth_headers, "withdraw")):
        assert act(client, headers, request_id, action).status_code == 409
    assert helped(client, auth_headers) == 0


def test_only_one_person_helps_until_they_withdraw(
        client, auth_headers, second_auth_headers, third_auth_headers, skill_uuid):
    request_id = ask(client, second_auth_headers, skill_uuid)
    act(client, auth_headers, request_id, "offer")
    assert act(client, third_auth_headers, request_id, "offer").status_code == 409
    assert act(client, third_auth_headers, request_id, "withdraw").status_code == 403
    reopened = act(client, auth_headers, request_id, "withdraw").json()
    assert reopened["status"] == "open" and reopened["helper_id"] is None
    assert act(client, third_auth_headers, request_id, "offer").status_code == 200


def test_an_addressed_request_reaches_only_that_colleague(
        client, auth_headers, registered_user, second_auth_headers, third_auth_headers, skill_uuid):
    anyone = ask(client, second_auth_headers, skill_uuid)
    addressed = ask(client, second_auth_headers, skill_uuid, addressed_to_id=registered_user["id"])
    assert listed(client, auth_headers) == [addressed, anyone]  # yours first, though older or newer
    assert listed(client, third_auth_headers) == [anyone]
    assert act(client, third_auth_headers, addressed, "offer").status_code == 404
    assert act(client, auth_headers, addressed, "offer").status_code == 200


def test_bad_addressees_and_skills_are_refused(client, auth_headers, registered_user, skill_uuid):
    nobody = "00000000-0000-0000-0000-000000000001"
    for body, status in (({"addressed_to_id": registered_user["id"]}, 400), ({"addressed_to_id": nobody}, 404),
                         ({"skill_id": nobody}, 404)):
        resp = client.post("/api/v1/help-requests", headers=auth_headers,
                           json={"skill_id": skill_uuid, "description": "Help", **body})
        assert resp.status_code == status


def test_actions_need_a_login_and_a_real_request(client, auth_headers):
    request_id = "00000000-0000-0000-0000-000000000001"
    for action in ("offer", "withdraw", "cancel", "confirm"):
        assert act(client, {}, request_id, action).status_code == 401
        assert act(client, auth_headers, request_id, action).status_code == 404
