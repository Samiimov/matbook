def test_alias_intersection(client):
    def names(**filters):
        return [r["name"] for r in client.get("/api/techniques", params=filters).json()]

    assert names(q="#halfgard #kneecut") == ["Knee Cut Pass"]
    assert names(q="#HALF_GUARD #halfgard #KneeCut") == ["Knee Cut Pass"]
    assert names(q="#knee") == []
    assert names(position="Half Guard", role="bottom") == ["Old School Sweep"]
    assert names(q="slide #passing") == ["Knee Cut Pass"]
    assert len(names(q="")) == 3
    assert client.get("/api/filters").json()["positions"] == ["Half Guard"]
