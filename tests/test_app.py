import re

import pytest

from hyb import create_app, matching, safety, telephony
from hyb.seed import seed


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.delenv("NYC_CENTERS_DATASET", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    phone = telephony.MockTelephony()
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db"), "TELEPHONY_CLIENT": phone,
                      "COORDINATOR_PIN": "9999"})
    with app.app_context():
        seed()
    client = app.test_client()
    return app, client, phone


def login(client):
    return client.post("/login", data={"pin": "9999"})


def V(**kw):
    base = dict(id=1, is_adult=1, vetted=1, languages=["Spanish"], availability=["weekend"],
                interests=["music"], borough="Bronx")
    base.update(kw)
    return base


def S(**kw):
    base = dict(id=1, languages=["Spanish"], availability=["weekend"], interests=["music"], borough="Bronx")
    base.update(kw)
    return base


def test_unvetted_volunteer_is_never_suggested():
    assert matching.score_pair(S(), V(vetted=0))[0] is None


def test_shared_language_required():
    assert matching.score_pair(S(), V(languages=["Russian"]))[0] is None


def test_better_fit_scores_higher():
    close, _ = matching.score_pair(S(), V())
    far, _ = matching.score_pair(S(), V(borough="Queens", interests=[]))
    assert close > far


@pytest.mark.parametrize("text", ["I want to die", "she wants to die", "she said she'd kill herself",
                                  "he doesn't want to live, I don't want to be here", "I can't go on",
                                  "He fell and can't get up", "thinking about suicide"])
def test_crisis_detected(text):
    assert safety.mentions_crisis(text)


def test_ordinary_text_not_flagged():
    assert not safety.mentions_crisis("We talked about the Yankees and her garden")


def test_twiml_masks_numbers_and_escapes():
    xml = telephony.bridge_twiml("+12125550101", "+18885550000", "Rosa <script>")
    assert 'callerId="+18885550000"' in xml and "do-not-record" in xml and "<script>" not in xml


def test_coordinator_pages_require_login(ctx):
    _, client, _ = ctx
    assert client.get("/coordinator").status_code == 302


def test_full_flow(ctx):
    app, client, phone = ctx
    login(client)
    page = client.get("/coordinator").get_data(as_text=True)
    assert "Rosa" in page and "Daniela" in page
    assert "+12125550101" not in page  # real numbers never rendered

    # Rosa (Spanish, Bronx) is matched with Daniela
    r = client.post("/coordinator/matches", data={"senior_id": 1, "volunteer_id": 1})
    assert r.status_code == 302
    assert phone.log[-1][0] == "sms"
    link = re.search(r"(/v/\S+)", phone.log[-1][2]).group(1)

    # The volunteer opens their private page and places a masked call
    vol_page = client.get(link).get_data(as_text=True)
    assert "Conversation starters" in vol_page and "+12125550101" not in vol_page
    calling = client.post(link + "/call").get_data(as_text=True)
    assert phone.log[-1][0] == "call"
    checkin = re.search(r'href="(/checkin/[^"]+)"', calling).group(1)

    # A check-in mentioning a crisis shows 988 and alerts the coordinator
    done = client.post(checkin, data={"rating": "okay", "comment": "She said she wants to die"}).get_data(as_text=True)
    assert "988" in done and "coordinator has been alerted" in done
    assert "Possible crisis" in client.get("/coordinator").get_data(as_text=True)

    # After 3 calls, meet-in-person suggestions appear (sample data offline)
    client.post(link + "/call")
    client.post(link + "/call")
    assert "older adult centers near Rosa" in client.get(link).get_data(as_text=True)

    # Coordinator can end the match; calls are then refused
    client.post("/coordinator/matches/1/end", data={"reason": "test"})
    assert client.post(link + "/call").status_code == 403


def test_cannot_match_unvetted(ctx):
    _, client, _ = ctx
    login(client)
    client.post("/coordinator/matches", data={"senior_id": 4, "volunteer_id": 4})  # Jean is pending vetting
    assert "No active matches yet" in client.get("/coordinator").get_data(as_text=True)


def test_volunteer_must_be_adult(ctx):
    _, client, _ = ctx
    r = client.post("/volunteer", data={"first_name": "Al", "phone": "1", "borough": "Bronx",
                                        "languages": "English", "availability": "weekend", "agree": "1"})
    assert r.status_code == 400 and "18 or older" in r.get_data(as_text=True)


def test_bad_token_404(ctx):
    _, client, _ = ctx
    assert client.get("/v/forged").status_code == 404
    assert client.get("/checkin/forged").status_code == 404


def test_demo_reset(tmp_path, monkeypatch):
    monkeypatch.delenv("NYC_CENTERS_DATASET", raising=False)
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "d.db"), "DEMO_MODE": True,
                      "TELEPHONY_CLIENT": telephony.MockTelephony(), "COORDINATOR_PIN": "9999"})
    client = app.test_client()
    login(client)
    client.post("/coordinator/matches", data={"senior_id": 1, "volunteer_id": 1})
    assert "No active matches yet" not in client.get("/coordinator").get_data(as_text=True)
    client.post("/coordinator/reset-demo")
    page = client.get("/coordinator").get_data(as_text=True)
    assert "No active matches yet" in page and "Rosa" in page


def test_reset_hidden_outside_demo(ctx):
    _, client, _ = ctx
    login(client)
    assert client.post("/coordinator/reset-demo").status_code == 404
