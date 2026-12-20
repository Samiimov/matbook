import json
import math

import psycopg
from test_instructionals import API, create, indexed, part, technique

NOBODY = "00000000-0000-0000-0000-000000000000"


def start(empty, database, lesson, **extra):
    video = indexed(database, lesson)
    body = create(empty, video, **extra).json()
    return video, body["id"], f"{API}/{body['id']}/chart"


def box(empty, url, kind="position", label="Half Guard", **extra):
    response = empty.post(f"{url}/boxes", json={"kind": kind, "label": label} | extra)
    assert response.status_code == 201, response.text
    return response.json()


def arrow(empty, url, source, target, kind="leads-to", label=""):
    return empty.post(
        f"{url}/arrows",
        json={"from": source, "to": target, "kind": kind, "label": label},
    )


def test_boxes_arrows_roundtrip(empty, database, lesson):
    _, _, url = start(empty, database, lesson)
    assert empty.get(url).json() == {"boxes": [], "arrows": []}
    half = box(empty, url)
    high = box(empty, url, "situation", "High knee shield")
    low = box(empty, url, "situation", "Low knee shield")
    one = box(empty, url, "technique", "Technique A")
    two = box(empty, url, "technique", "Technique B")
    for target, label in [(high, "if"), (low, "else")]:
        assert (
            arrow(empty, url, half["id"], target["id"], label=label).status_code == 201
        )
    assert arrow(empty, url, high["id"], one["id"]).status_code == 201
    assert arrow(empty, url, low["id"], two["id"], "alternative").status_code == 201
    chart = empty.get(url).json()
    assert [b["label"] for b in chart["boxes"]] == [
        "Half Guard",
        "High knee shield",
        "Low knee shield",
        "Technique A",
        "Technique B",
    ]
    assert {b["guide"] for b in chart["boxes"]} == {"none"}
    assert {b["status"] for b in chart["boxes"]} == {"accepted"}
    assert chart["boxes"][0]["evidence"] == [] and len(chart["arrows"]) == 4
    first = chart["arrows"][0]
    assert (first["from"], first["to"], first["kind"], first["label"]) == (
        half["id"],
        high["id"],
        "leads-to",
        "if",
    )


def test_default_positions(empty, database, lesson):
    _, _, url = start(empty, database, lesson)
    positions = [
        (b["x"], b["y"]) for b in [box(empty, url), box(empty, url, label="B")]
    ]
    assert positions == [(0, 0), (0, 140)]
    placed = box(empty, url, label="C", x=300.5, y=-40)
    assert (placed["x"], placed["y"]) == (300.5, -40)
    assert box(empty, url, label="D")["y"] == 140 + 140  # one below the lowest box


def test_linked_removed_guide(empty, database, lesson):
    _, _, url = start(empty, database, lesson)
    guide = technique(database, "Knee shield pass")
    linked = box(empty, url, "technique", "Knee shield pass", techniqueId=str(guide))
    assert (linked["guide"], linked["techniqueId"]) == ("linked", str(guide))
    with psycopg.connect(database) as conn:
        conn.execute("DELETE FROM techniques WHERE id=%s", (guide,))
    after = empty.get(url)
    assert after.status_code == 200
    (removed,) = after.json()["boxes"]
    assert (removed["guide"], removed["label"]) == ("removed", "Knee shield pass")
    missing = empty.post(
        f"{url}/boxes", json={"kind": "technique", "label": "X", "techniqueId": NOBODY}
    )
    assert missing.status_code == 404
    other = technique(database, "Other")
    wrong = empty.post(
        f"{url}/boxes",
        json={"kind": "situation", "label": "X", "techniqueId": str(other)},
    )
    assert wrong.status_code == 422
    live = box(empty, url, "technique", "Other", techniqueId=str(other))
    moved = empty.patch(f"{url}/boxes/{live['id']}", json={"kind": "situation"}).json()
    assert (moved["kind"], moved["techniqueId"], moved["guide"]) == (
        "situation",
        None,
        "none",
    )
    relinked = empty.patch(
        f"{url}/boxes/{live['id']}",
        json={"kind": "technique", "techniqueId": str(other)},
    ).json()
    assert relinked["guide"] == "linked"
    unlinked = empty.patch(
        f"{url}/boxes/{live['id']}", json={"techniqueId": None}
    ).json()
    assert unlinked["guide"] == "none"


def test_arrow_rules(empty, database, lesson):
    video, _key, url = start(empty, database, lesson)
    a, b = box(empty, url), box(empty, url, label="B")
    assert arrow(empty, url, a["id"], a["id"]).status_code == 422
    made = arrow(empty, url, a["id"], b["id"])
    assert made.status_code == 201
    assert arrow(empty, url, a["id"], b["id"]).status_code == 409
    counter = arrow(empty, url, a["id"], b["id"], "counter")
    assert counter.status_code == 201
    assert arrow(empty, url, a["id"], b["id"], "sideways").status_code == 422
    assert (
        arrow(empty, url, a["id"], b["id"], "alternative", "x" * 201).status_code == 422
    )
    clash = empty.patch(
        f"{url}/arrows/{counter.json()['id']}", json={"kind": "leads-to"}
    )
    assert clash.status_code == 409
    renamed = empty.patch(
        f"{url}/arrows/{made.json()['id']}",
        json={"label": "then", "kind": "prerequisite"},
    )
    assert (renamed.json()["label"], renamed.json()["kind"]) == ("then", "prerequisite")
    other = create(empty, video, name="Other", parts=[part(video, 6000, 9000)]).json()
    stranger = box(empty, f"{API}/{other['id']}/chart", label="Elsewhere")
    assert arrow(empty, url, a["id"], stranger["id"]).status_code == 404
    assert arrow(empty, url, NOBODY, b["id"]).status_code == 404
    assert empty.patch(f"{url}/arrows/{NOBODY}", json={"label": "x"}).status_code == 404
    assert (
        empty.delete(
            f"{API}/{other['id']}/chart/arrows/{made.json()['id']}"
        ).status_code
        == 404
    )
    assert empty.delete(f"{url}/arrows/{made.json()['id']}").status_code == 204


def test_layout_touches_only_positions(empty, database, lesson):
    _, _, url = start(empty, database, lesson)
    a, b = box(empty, url, label="Before"), box(empty, url, label="B")
    empty.patch(f"{url}/boxes/{a['id']}", json={"label": "After"})
    saved = empty.put(
        f"{url}/layout",
        json={
            "positions": [
                {"id": a["id"], "x": 10, "y": 20},
                {"id": NOBODY, "x": 1, "y": 1},
            ]
        },
    )
    assert saved.status_code == 204
    boxes = {x["id"]: x for x in empty.get(url).json()["boxes"]}
    assert (boxes[a["id"]]["label"], boxes[a["id"]]["x"], boxes[a["id"]]["y"]) == (
        "After",
        10,
        20,
    )
    assert (boxes[b["id"]]["x"], boxes[b["id"]]["y"]) == (0, 140)
    assert empty.put(f"{url}/layout", json={"positions": []}).status_code == 422
    too_many = [{"id": a["id"], "x": 0, "y": 0}] * 501
    assert empty.put(f"{url}/layout", json={"positions": too_many}).status_code == 422
    for bad in (1e9, -1e9, math.inf):
        body = json.dumps({"positions": [{"id": a["id"], "x": bad, "y": 0}]})
        assert (
            empty.put(
                f"{url}/layout",
                content=body,
                headers={"content-type": "application/json"},
            ).status_code
            == 422
        )
    assert (
        empty.post(
            f"{url}/boxes", json={"kind": "position", "label": "X", "x": "NaN"}
        ).status_code
        == 422
    )


def test_cascades(empty, database, lesson):
    _, key, url = start(empty, database, lesson)
    a, b, c = box(empty, url), box(empty, url, label="B"), box(empty, url, label="C")
    arrow(empty, url, a["id"], b["id"])
    arrow(empty, url, b["id"], c["id"])
    assert empty.delete(f"{url}/boxes/{b['id']}").status_code == 204
    chart = empty.get(url).json()
    assert [x["label"] for x in chart["boxes"]] == ["Half Guard", "C"] and chart[
        "arrows"
    ] == []
    guide = technique(database, "Pass")
    box(empty, url, "technique", "Pass", techniqueId=str(guide))
    first_part = empty.get(f"{API}/{key}").json()["parts"][0]["id"]
    other_part = empty.post(
        f"{API}/{key}/parts",
        json={"parts": [part(lesson[2]["videoId"], 6000, 9000, "Late")]},
    )
    assert other_part.status_code == 200
    assert empty.delete(f"{API}/{key}/parts/{first_part}").status_code == 200
    empty.put(f"{API}/{key}/guides/{guide}")
    empty.delete(f"{API}/{key}/guides/{guide}")
    assert len(empty.get(url).json()["boxes"]) == 3
    assert empty.delete(f"{API}/{key}").status_code == 204
    with psycopg.connect(database) as conn:
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM instructional_boxes),(SELECT count(*) FROM instructional_arrows)"
        ).fetchone()
    assert counts == (0, 0)
    assert empty.get(f"{API}/{key}/chart").status_code == 404


def test_unicode_and_limits(empty, database, lesson):
    _, _, url = start(empty, database, lesson)
    long = "\u538b\u529b" * 100
    assert box(empty, url, label=long)["label"] == long
    for bad in ("x" * 201, "", "   "):
        assert (
            empty.post(
                f"{url}/boxes", json={"kind": "position", "label": bad}
            ).status_code
            == 422
        )
    assert (
        empty.post(f"{url}/boxes", json={"kind": "nonsense", "label": "x"}).status_code
        == 422
    )
    assert empty.get(f"{API}/{NOBODY}/chart").status_code == 404
    assert empty.delete(f"{url}/boxes/{NOBODY}").status_code == 404
    del empty.headers["origin"]
    assert (
        empty.post(f"{url}/boxes", json={"kind": "position", "label": "x"}).status_code
        == 403
    )
