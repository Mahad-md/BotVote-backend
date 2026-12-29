"""The background voting, and each real SDK against a local stand-in for its provider."""

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import anthropic
import openai
import pytest
from conftest import POLL, create_poll
from google import genai

from core.config import settings
from core.database import SessionLocal, engine
from services import bot_service, bots
from services.bots import BadAnswer, Choice, NotConfigured, Pick, Question
from setup_db import prepare

QUESTION = Question("Which is better?", "Some background.", (Choice("o0", "Tea", "Hot leaves"), Choice("o1", "Coffee", None)))
ANSWER = json.dumps({"option_id": "o1", "reason": "It is stronger."})


def fails_with(error):
    async def ask(question):
        raise error

    return ask


def wait_out_the_retry(monkeypatch):
    monkeypatch.setattr(bot_service, "RETRY_AFTER", timedelta(0))


def test_a_new_poll_waits_until_the_bots_are_asked(author):
    poll = author.post("/api/polls", json=POLL).json()
    assert (poll["botsVoted"], len(poll["botsPending"])) == ([], 4)
    poll = author.post(f"/api/polls/{poll['id']}/bots").json()
    assert (len(poll["botsVoted"]), poll["botsPending"], poll["results"]) == (4, [], None)
    assert author.post("/api/polls/nope/bots").status_code == 404


def test_requests_at_the_same_time_ask_each_bot_once(author, browser, fake_bots):
    calls = []

    async def slow(question):
        calls.append(1)
        await asyncio.sleep(0.3)
        return Pick(option_id="o0", reason="Fine.")

    fake_bots.update(dict.fromkeys(bots.BOTS, slow))
    poll_id = author.post("/api/polls", json=POLL).json()["id"]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda i: browser(f"d{i}").post(f"/api/polls/{poll_id}/bots"), range(6)))
    assert len(calls) == 4


def test_an_interrupted_vote_is_picked_up_later(author, monkeypatch):
    poll_id = author.post("/api/polls", json=POLL).json()["id"]
    with SessionLocal() as db:
        assert len(bot_service._claim(db, poll_id)) == 4  # and then the server stops
    assert author.post(f"/api/polls/{poll_id}/bots").json()["botsVoted"] == []
    monkeypatch.setattr(bot_service, "GIVE_UP_AFTER", timedelta(0))
    assert len(author.post(f"/api/polls/{poll_id}/bots").json()["botsVoted"]) == 4


def test_one_failing_bot_does_not_stop_the_others(author, fake_bots):
    fake_bots["grok"] = fails_with(RuntimeError("down"))
    poll = author.get(f"/api/polls/{create_poll(author)}").json()
    assert poll["botsVoted"] == ["claude", "gemini", "chatgpt"]
    assert poll["botsPending"] == []


def test_failed_votes_are_tried_again_later(author, fake_bots, monkeypatch):
    working = fake_bots["grok"]
    fake_bots["grok"] = fails_with(NotConfigured("no key"))
    poll_id = create_poll(author)
    fake_bots["grok"] = working
    assert "grok" not in author.post(f"/api/polls/{poll_id}/bots").json()["botsVoted"]
    wait_out_the_retry(monkeypatch)
    assert author.get(f"/api/polls/{poll_id}").json()["botsPending"] == ["grok"]
    assert "grok" in author.post(f"/api/polls/{poll_id}/bots").json()["botsVoted"]


def test_a_bot_that_keeps_declining_is_left_alone(author, fake_bots, monkeypatch):
    calls = []

    async def decline(question):
        calls.append(1)
        raise BadAnswer("declined")

    fake_bots["claude"] = decline
    wait_out_the_retry(monkeypatch)
    poll_id = create_poll(author)
    for _ in range(5):
        poll = author.post(f"/api/polls/{poll_id}/bots").json()
    assert len(calls) == bot_service.MAX_BAD_ANSWERS
    assert poll["botsPending"] == []


def test_made_up_votes_are_labelled_and_later_replaced(author, fake_bots, monkeypatch):
    real = dict(fake_bots)
    fake_bots.update(dict.fromkeys(bots.BOTS, fails_with(AssertionError("a real bot was called"))))
    monkeypatch.setattr(settings, "fake_bots", True)
    assert author.get("/api/session").json()["demo"] is True
    poll_id = create_poll(author)
    voted = author.post(f"/api/polls/{poll_id}/votes", json={"optionId": "o0"}).json()
    assert [bot["reason"] for bot in voted["results"]["bots"]] == ["Test vote, not from the real model."] * 4

    fake_bots.update(real)
    monkeypatch.setattr(settings, "fake_bots", False)
    prepare(engine)  # what a restart does
    poll = author.post(f"/api/polls/{poll_id}/bots").json()
    assert [bot["reason"] for bot in poll["results"]["bots"]] == ["It is the better one."] * 4
    assert poll["humanVotes"] == 1


class Provider:
    """Answers any POST with `reply` and remembers the last request."""

    def __init__(self):
        self.reply, self.request, self.path = {}, None, None
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                provider.path = self.path
                provider.request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                body = json.dumps(provider.reply).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def provider():
    stand_in = Provider()
    yield stand_in
    stand_in.server.shutdown()


def check_prompt(request):
    text = json.dumps(request)
    assert all(part in text for part in ("Which is better?", "Some background.", "Hot leaves", "o0", "o1"))


def test_claude_request_and_reply(provider, monkeypatch):
    monkeypatch.setattr(bots, "_claude", lambda: anthropic.AsyncAnthropic(api_key="x", base_url=provider.url))
    provider.reply = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": ANSWER}],
        "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
    }  # fmt: skip
    pick = asyncio.run(bots.ask_claude(QUESTION))
    assert (pick.option_id, pick.reason) == ("o1", "It is stronger.")
    check_prompt(provider.request)
    assert provider.request["model"] == "claude-opus-5-6"
    assert provider.request["output_config"]["effort"] == "low"
    assert provider.request["output_config"]["format"]["schema"]["properties"]["option_id"]["enum"] == ["o0", "o1"]

    provider.reply = {**provider.reply, "content": [], "stop_reason": "refusal"}
    with pytest.raises(BadAnswer):
        asyncio.run(bots.ask_claude(QUESTION))


@pytest.mark.parametrize(("ask", "client", "model"), [("chatgpt", "_chatgpt", "gpt-6.3-astra"), ("grok", "_grok", "grok-4.7")])
def test_chatgpt_and_grok_request_and_reply(provider, monkeypatch, ask, client, model):
    monkeypatch.setattr(bots, client, lambda: openai.AsyncOpenAI(api_key="x", base_url=provider.url))
    message = {
        "type": "message", "id": "m1", "role": "assistant", "status": "completed",
        "content": [{"type": "output_text", "text": ANSWER, "annotations": []}],
    }  # fmt: skip
    provider.reply = {
        "id": "r1", "object": "response", "created_at": 0, "status": "completed", "model": model,
        "output": [message], "parallel_tool_calls": False, "tool_choice": "auto", "tools": [],
    }  # fmt: skip
    pick = asyncio.run(getattr(bots, f"ask_{ask}")(QUESTION))
    assert (pick.option_id, pick.reason) == ("o1", "It is stronger.")
    check_prompt(provider.request)
    assert provider.request["model"] == model
    assert provider.request["text"]["format"]["schema"]["properties"]["option_id"]["enum"] == ["o0", "o1"]

    refusal = {**message, "content": [{"type": "refusal", "refusal": "No."}]}
    provider.reply = {**provider.reply, "output": [refusal]}
    with pytest.raises(BadAnswer):
        asyncio.run(getattr(bots, f"ask_{ask}")(QUESTION))


def test_gemini_request_and_reply(provider, monkeypatch):
    monkeypatch.setattr(bots, "_gemini", lambda: genai.Client(api_key="x", http_options={"base_url": provider.url}))
    provider.reply = {"candidates": [{"content": {"role": "model", "parts": [{"text": ANSWER}]}, "finishReason": "STOP"}]}
    pick = asyncio.run(bots.ask_gemini(QUESTION))
    assert (pick.option_id, pick.reason) == ("o1", "It is stronger.")
    check_prompt(provider.request)
    assert "gemini-helium" in provider.path
    assert "responseJsonSchema" in provider.request["generationConfig"]

    provider.reply = {"candidates": [{"finishReason": "SAFETY"}]}
    with pytest.raises(BadAnswer):
        asyncio.run(bots.ask_gemini(QUESTION))


def test_real_clients_can_be_built():
    for build in (bots._claude, bots._chatgpt, bots._grok, bots._gemini):
        assert build()


def test_claude_without_a_key_is_not_configured(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(tmp_path))  # no saved sign-in here
    monkeypatch.setattr(bots, "_claude", lambda: anthropic.AsyncAnthropic(base_url="http://127.0.0.1:9"))
    with pytest.raises(NotConfigured):
        asyncio.run(bots.ask_claude(QUESTION))
