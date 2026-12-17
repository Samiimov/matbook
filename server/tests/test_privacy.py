import pytest


@pytest.fixture
def library(empty, tmp_path):
    (tmp_path / "A" / "B").mkdir(parents=True)
    (tmp_path / "A" / "B" / "one.mp4").write_bytes(b"1")
    (tmp_path / "A" / "two.mp4").write_bytes(b"2")
    empty.app.state.media_root = tmp_path
    return empty


def test_inherited_settings(library):
    def put(path, mode):
        return library.put("/api/privacy", json={"path": path, "mode": mode})

    def mode(name):
        (row,) = [v for v in library.get("/api/videos").json() if v["name"] == name]
        return row["mode"], row["modeFrom"]

    videos = library.get("/api/videos").json()
    assert [(v["name"], v["folder"]) for v in videos] == [
        ("A/B/one.mp4", "A/B"),
        ("A/two.mp4", "A"),
    ]
    assert mode("A/B/one.mp4") == ("transcript-stills", None)
    assert put("A", "transcript-only").status_code == 200
    assert put("A/B/one.mp4", "local-only").status_code == 200
    assert mode("A/B/one.mp4") == ("local-only", "A/B/one.mp4")
    assert mode("A/two.mp4") == ("transcript-only", "A")
    assert library.get("/api/privacy").json() == [
        {"path": "A", "mode": "transcript-only"},
        {"path": "A/B/one.mp4", "mode": "local-only"},
    ]
    assert put("A/B/one.mp4", None).status_code == 200
    assert mode("A/B/one.mp4") == ("transcript-only", "A")
    for bad in ["../x", "/A", "A/.hidden", "A//B", ""]:
        assert put(bad, "local-only").status_code == 422, bad
    assert put("Z", "local-only").status_code == 404
    assert put("A", "full-video").status_code == 422
    del library.headers["origin"]
    assert put("A", "local-only").status_code == 403
