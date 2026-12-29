import pytest
from conftest import POLL, USER

from core.config import settings


def test_creating_a_poll_needs_an_account(browser):
    assert browser().post("/api/polls", json=POLL).status_code == 401


@pytest.mark.parametrize(("size", "status"), [(0, 422), (1, 422), (2, 201), (3, 201), (4, 201), (5, 422)])
def test_a_poll_has_2_to_4_options(author, size, status):
    options = [{"label": f"Car {i}"} for i in range(size)]
    reply = author.post("/api/polls", json={**POLL, "options": options})
    assert reply.status_code == status
    if status == 422:
        assert "options" in reply.json()["fields"]


def test_personal_questions_must_be_specific_and_described(author):
    personal = {**POLL, "question": "Which of my cars should I sell?"}
    assert "kind" in author.post("/api/polls", json=personal).json()["fields"]

    bare = author.post("/api/polls", json={**personal, "kind": "specific"}).json()["fields"]
    assert set(bare) == {"context", "description-0", "description-1"}

    described = {
        **personal,
        "kind": "specific",
        "context": "We have two cars and only need one for short city trips.",
        "options": [
            {"label": "The old one", "description": "A 2009 hatchback that needs new brakes."},
            {"label": "The new one", "description": "A 2021 saloon with two years of payments left."},
        ],
    }
    reply = author.post("/api/polls", json=described)
    assert reply.status_code == 201
    assert reply.json()["options"][0]["description"].startswith("A 2009")
    assert reply.json()["author"] == USER["username"]


@pytest.mark.parametrize("question", ["Which phone should I buy?", "Is the US or UK better to visit?", "Where should we eat?"])
def test_everyday_wording_is_still_general(author, question):
    assert author.post("/api/polls", json={**POLL, "question": question}).status_code == 201


def test_daily_poll_limit(author, monkeypatch):
    monkeypatch.setattr(settings, "polls_per_user_per_day", 2)
    assert [author.post("/api/polls", json=POLL).status_code for _ in range(3)] == [201, 201, 429]


def test_log_in_and_out(author, browser):
    window = browser("other")
    assert window.post("/api/auth/login", json={**USER, "password": "wrong"}).status_code == 401
    assert window.post("/api/auth/login", json={**USER, "email": "nobody@example.com"}).status_code == 401
    assert window.post("/api/auth/login", json=USER).json()["user"]["username"] == USER["username"]
    assert window.get("/api/session").json() == {
        "user": {"username": USER["username"], "email": USER["email"]},
        "demo": False,
    }
    window.post("/api/auth/logout")
    assert window.get("/api/session").json()["user"] is None


def test_signup_checks(author, browser):
    window = browser("other")
    taken = window.post("/api/auth/signup", json={**USER, "username": "TEST_author"})
    assert set(taken.json()["fields"]) == {"username", "email"}
    bad = window.post("/api/auth/signup", json={"username": "a", "email": "x", "password": "short"})
    assert set(bad.json()["fields"]) == {"username", "email", "password"}
    assert "username" in window.post("/api/auth/signup", json={**USER, "username": "Claude"}).json()["fields"]


def test_signup_and_login_limits(browser, monkeypatch):
    monkeypatch.setattr(settings, "signups_per_network_per_day", 1)
    window = browser()
    codes = [
        window.post("/api/auth/signup", json={**USER, "username": f"user_{i}", "email": f"{i}@example.com"}).status_code
        for i in range(2)
    ]
    assert codes == [201, 429]
    wrong = {"email": "0@example.com", "password": "wrong"}
    assert [window.post("/api/auth/login", json=wrong).status_code for _ in range(11)] == [401] * 10 + [429]
