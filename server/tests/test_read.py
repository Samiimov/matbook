from uuid import uuid4


def test_empty(empty):
    assert empty.get("/api/techniques").json() == []
    assert empty.get("/api/techniques/" + str(uuid4())).status_code == 404


def test_read_seed_twice(client):
    cards = client.get("/api/techniques").json()
    assert len(cards) == 3
    knee = next(c for c in cards if c["name"] == "Knee Cut Pass")
    guide = client.get("/api/techniques/" + knee["id"]).json()
    assert (guide["revision"], len(guide["steps"]), len(guide["sources"])) == (1, 3, 2)
    assert guide["sources"][0]["notes"] != guide["sources"][1]["notes"]
