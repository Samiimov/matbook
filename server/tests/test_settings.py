import stat

from fastapi.testclient import TestClient

from server.main import create_app

DRAFT = {
    "name": "Origin check",
    "position": "Guard",
    "role": "top",
    "tags": [],
    "steps": [{"cue": "Start"}],
}


def test_token_file_created_once(database, tmp_path, monkeypatch):
    path = tmp_path / "token" / "runner-token"
    path.parent.mkdir()
    monkeypatch.delenv("MATBOOK_RUNNER_TOKEN", raising=False)
    monkeypatch.setenv("MATBOOK_RUNNER_TOKEN_FILE", str(path))
    first = create_app(database).state.runner_token
    assert path.read_text() == first and len(first) >= 43
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    assert create_app(database).state.runner_token == first


def test_public_url(database, monkeypatch):
    monkeypatch.setenv("MATBOOK_PUBLIC_URL", "https://box.tail.ts.net/")
    with TestClient(create_app(database)) as client:
        origin = {"origin": "https://box.tail.ts.net"}
        for host in ["box.tail.ts.net", "127.0.0.1:8080"]:
            response = client.post(
                "/api/techniques", json=DRAFT, headers=origin | {"host": host}
            )
            assert response.status_code == 201, (host, response.text)
        evil = {"origin": "https://evil.example", "host": "box.tail.ts.net"}
        assert (
            client.post("/api/techniques", json=DRAFT, headers=evil).status_code == 403
        )
        assert (
            client.get("/api/techniques", headers={"host": "app:8080"}).status_code
            == 200
        )
        assert (
            client.get("/api/techniques", headers={"host": "other.example"}).status_code
            == 400
        )


def test_without_public_url_other_hosts_refused(database, monkeypatch):
    monkeypatch.delenv("MATBOOK_PUBLIC_URL", raising=False)
    with TestClient(create_app(database)) as client:
        assert (
            client.get(
                "/api/techniques", headers={"host": "box.tail.ts.net"}
            ).status_code
            == 400
        )


def test_public_url_normalised(database, monkeypatch):
    monkeypatch.setenv("MATBOOK_PUBLIC_URL", "HTTPS://Box.Tail.ts.net:443/")
    with TestClient(create_app(database)) as client:
        headers = {"origin": "https://box.tail.ts.net", "host": "box.tail.ts.net"}
        assert (
            client.post("/api/techniques", json=DRAFT, headers=headers).status_code
            == 201
        )
