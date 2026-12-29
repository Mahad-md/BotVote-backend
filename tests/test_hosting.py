"""What changes on Vercel and Supabase."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from core.config import BASE_DIR, settings
from core.database import Base, build_engine, engine
from setup_db import prepare


def vote(window, poll_id, address):
    headers = {"X-Forwarded-For": address}
    return window.post(f"/api/polls/{poll_id}/votes", json={"optionId": "o0"}, headers=headers).status_code


def test_vercel_visitors_are_told_apart_by_the_forwarded_address(browser, poll_id, monkeypatch):
    monkeypatch.setattr(settings, "vercel", True)
    codes = [vote(browser(), poll_id, address) for address in ("203.0.113.1", "203.0.113.1", "203.0.113.2")]
    assert codes == [201, 409, 201]


def test_the_header_is_ignored_elsewhere(browser, poll_id):
    assert [vote(browser(), poll_id, address) for address in ("203.0.113.1", "203.0.113.2")] == [201, 409]


def start_on_vercel(**values) -> str:
    names = ("SYSTEMROOT", "PATH", "TEMP", "TMP")
    env = {name: os.environ[name] for name in names if name in os.environ} | {"VERCEL": "1"} | values
    code = (
        "from core import config; config.Settings.model_config['env_file'] = None\n"
        "print(config.settings.cookie_secure)"
    )
    # Run from a folder without a .env file, so only `values` count.
    source = "import pydantic_settings as p, sys; sys.path.insert(0, sys.argv[1])\n"
    source += "old = p.SettingsConfigDict\n"
    source += "p.SettingsConfigDict = lambda **k: old(**{**k, 'env_file': None})\n" + code
    done = subprocess.run([sys.executable, "-c", source, str(BASE_DIR)], env=env, capture_output=True, text=True)
    return done.stdout + done.stderr


def test_vercel_needs_a_database_and_a_secret():
    assert "Set DATABASE_URL and SECRET_KEY in the Vercel" in start_on_vercel()
    assert start_on_vercel(DATABASE_URL="postgresql://x", SECRET_KEY="y").strip() == "True"


def test_supabase_connections_are_encrypted():
    url = build_engine("postgres://postgres.abc:pw@aws-0-x.pooler.supabase.com:6543/postgres").url
    assert (url.drivername, url.query["sslmode"], url.port) == ("postgresql+psycopg", "require", 6543)


def test_starting_twice_at_once_seeds_once(browser, monkeypatch):
    monkeypatch.setattr(settings, "seed_polls", True)
    if engine.dialect.name == "postgresql":
        Base.metadata.drop_all(engine)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda _: prepare(engine), range(4)))
    else:
        prepare(engine)
        prepare(engine)
    assert len(browser().get("/api/polls").json()) == 7


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="only Postgres has row level security")
def test_tables_are_closed_to_the_public_api():
    prepare(engine)
    with engine.connect() as db:
        query = text("select relname from pg_class where relname = any(:names) and relrowsecurity")
        assert set(db.scalars(query, {"names": list(Base.metadata.tables)})) == set(Base.metadata.tables)


def test_unknown_api_addresses_are_json(browser):
    reply = browser().get("/api/nope")
    assert (reply.status_code, reply.json()) == (404, {"message": "There is nothing at this address."})
    assert reply.headers["cache-control"] == "no-store"


@pytest.mark.skipif(not (BASE_DIR / "web").is_dir(), reason="the site has not been built")
def test_the_site_is_served(browser):
    window = browser()
    for path in ("/", "/create", "/poll/anything"):
        reply = window.get(path, headers={"Accept": "text/html"})
        assert reply.status_code == 200 and '<div id="root">' in reply.text
    assert window.get("/botvote-logo.svg").headers["content-type"].startswith("image/svg")
