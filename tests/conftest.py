import os
import tempfile
from pathlib import Path

# Set before the app is imported. These win over .env, so tests never use real keys or data.
_folder = tempfile.mkdtemp(prefix="botvote-tests-")
os.environ.update(
    # TEST_DATABASE_URL runs the tests on Postgres. They delete everything in it.
    DATABASE_URL=os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(Path(_folder) / 'test.db').as_posix()}",
    SECRET_KEY="test-secret",
    SEED_POLLS="false",
    COOKIE_SECURE="false",
    FAKE_BOTS="false",
    ANTHROPIC_API_KEY="test-key",
    OPENAI_API_KEY="test-key",
    GEMINI_API_KEY="test-key",
    XAI_API_KEY="test-key",
)

import pytest
from fastapi.testclient import TestClient

from core.database import Base, engine
from main import app
from routers import auth
from services import bots
from services.bots import Pick


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    auth._failures.clear()


@pytest.fixture(autouse=True)
def fake_bots(monkeypatch):
    """Every bot picks the first option. Tests replace single entries to change that."""

    async def pick_first(question):
        return Pick(option_id=question.choices[0].id, reason="It is the better one.")

    fakes = dict.fromkeys(bots.BOTS, pick_first)
    monkeypatch.setattr(bots, "ASK", fakes)
    return fakes


@pytest.fixture
def browser():
    """Opens a browser window: own cookies, on a device, at an address."""

    def open_window(device: str | None = "laptop", address: str = "203.0.113.5") -> TestClient:
        headers = {"X-Device": device} if device else {}
        return TestClient(app, client=(address, 50000), headers=headers)

    return open_window


USER = {"username": "test_author", "email": "author@example.com", "password": "local-test-only"}
POLL = {
    "question": "Which is the better car?",
    "category": "Cars",
    "kind": "general",
    "context": "",
    "options": [{"label": "Toyota Corolla"}, {"label": "Honda Civic"}],
}


@pytest.fixture
def author(browser):
    window = browser("author-device", "198.51.100.1")
    assert window.post("/api/auth/signup", json=USER).status_code == 201
    return window


@pytest.fixture
def poll_id(author):
    """A poll the bots have voted on."""
    return create_poll(author)


def create_poll(window) -> str:
    poll_id = window.post("/api/polls", json=POLL).json()["id"]
    assert window.post(f"/api/polls/{poll_id}/bots").status_code == 200
    return poll_id
