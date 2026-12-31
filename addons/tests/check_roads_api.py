"""Check the local server on a disposable Compose database."""
import json
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8093"


def ask(path, body=None, expected=(200,)):
    request = Request(BASE + path, data=json.dumps(body).encode() if body else None,
                      headers={"Content-Type": "application/json"}, method="PUT" if body else "GET")
    try:
        response = urlopen(request, timeout=10)
    except HTTPError as e:
        response = e
    with response:
        payload = json.load(response)
        assert response.status in expected, (path, response.status, payload)
        return response.status, payload


def main():
    name = "ci-" + uuid.uuid4().hex
    path = "/api/datasets/" + name
    ask(path, expected=(404,))
    data = ask("/sample.geojson")[1]
    data["features"].append({"type": "Feature", "geometry": None, "properties": {}})
    result = ask(path, {"version": 0, "data": data, "note": "initial"})[1]
    assert result["version"] == 1 and result["count"] == len(data["features"])
    assert ask(path)[1]["features"] == data["features"]
    update = {"version": 1, "data": {"type": "FeatureCollection", "features": []}}
    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(lambda _: ask(path, update, (200, 409))[0], range(2)))
    assert sorted(statuses) == [200, 409]
    assert ask(path)[1]["features"] == []
    assert ask(path + "/versions/1")[1]["features"] == data["features"]
    assert [x["version"] for x in ask(path + "/history")[1]["versions"]] == [2, 1]
    assert any(d["name"] == name and d["version"] == 2 for d in ask("/api/datasets")[1]["datasets"])
    ask(path, {"version": 2, "data": {}}, (400,))
    print("Road review history and concurrent writes passed.")


if __name__ == "__main__":
    main()
