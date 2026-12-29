from concurrent.futures import ThreadPoolExecutor

from core.config import settings
from core.security import network_of


def vote(window, poll_id, option="o0"):
    return window.post(f"/api/polls/{poll_id}/votes", json={"optionId": option})


def test_results_are_hidden_until_the_visitor_votes(browser, poll_id):
    window = browser()
    for before in (window.get(f"/api/polls/{poll_id}").json(), window.get("/api/polls").json()[0]):
        assert before["results"] is None and before["voted"] is None
        assert before["botsVoted"] == ["claude", "gemini", "grok", "chatgpt"]
        assert "better one" not in str(before)

    after = vote(window, poll_id, "o1")
    assert after.status_code == 201
    body = after.json()
    assert body["voted"] == {"via": "browser", "optionId": "o1"}
    assert body["results"]["human"] == {"o0": 0, "o1": 1}
    assert body["results"]["bots"][0] == {"bot": "claude", "optionId": "o0", "reason": "It is the better one."}
    assert body["humanVotes"] == 1


def test_second_vote_from_the_same_browser_is_refused(browser, poll_id):
    window = browser()
    vote(window, poll_id)
    assert vote(window, poll_id, "o1").status_code == 409


def test_same_browser_is_refused_after_changing_network(browser, poll_id):
    home = browser()
    vote(home, poll_id)
    away = browser("laptop", "192.0.2.9")
    away.cookies = home.cookies
    assert vote(away, poll_id).status_code == 409


def test_private_window_on_the_same_device_is_refused(browser, poll_id):
    vote(browser(), poll_id)
    private = browser()
    seen = private.get(f"/api/polls/{poll_id}").json()
    assert seen["voted"] == {"via": "device", "optionId": None}
    assert vote(private, poll_id, "o1").status_code == 409


def test_other_devices_and_other_networks_can_vote(browser, poll_id):
    windows = [browser("laptop"), browser("phone"), browser("laptop", "192.0.2.9")]
    assert [vote(window, poll_id).status_code for window in windows] == [201, 201, 201]


def test_simultaneous_votes_count_once(browser, poll_id):
    windows = [browser() for _ in range(8)]
    with ThreadPoolExecutor(8) as pool:
        codes = sorted(pool.map(lambda window: vote(window, poll_id).status_code, windows))
    assert codes == [201] + [409] * 7
    assert browser().get(f"/api/polls/{poll_id}").json()["humanVotes"] == 1


def test_network_limit_stops_invented_devices(browser, poll_id, monkeypatch):
    monkeypatch.setattr(settings, "votes_per_network", 3)
    codes = [vote(browser(f"made-up-{i}"), poll_id).status_code for i in range(5)]
    assert codes == [201, 201, 201, 429, 429]


def test_bad_votes_are_refused(browser, poll_id):
    assert vote(browser(None), poll_id).status_code == 400
    assert vote(browser(), poll_id, "o7").status_code == 422
    assert vote(browser(), "nope").status_code == 404
    assert browser().post(f"/api/polls/{poll_id}/votes", json={}).json() == {"message": "The request was not valid."}


def test_addresses_on_one_network_match():
    assert network_of("::1") == network_of("127.0.0.1")
    assert network_of("::ffff:203.0.113.7") == "203.0.113.7"
    assert network_of("2001:db8:1:2:aaaa::1") == network_of("2001:db8:1:2:bbbb:cccc:dddd:1")
    assert network_of("2001:db8:1:2::1") != network_of("2001:db8:1:3::1")
