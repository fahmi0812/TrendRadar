from app import app


def test_flask_entrypoint_serves_dashboard():
    client = app.test_client()
    home = client.get("/")
    assert home.status_code == 200
    assert b"Trend Radar Global" in home.data
    assert "CN · KR · JP".encode("utf-8") in home.data
    assert b'data-region="focus"' in home.data
    assert b"Pakai di AI agent kamu" not in home.data
    assert b"Never call POST /api/collect" not in home.data
    assert b"id=\"copyPrompt\"" not in home.data
    meta = client.get("/data/meta.json")
    assert meta.status_code == 200
    assert meta.json["counts"]["observations"] > 0
    assert "douyin" in meta.json["platforms"]
    assert any(row["platform"] == "douyin" and row["country"] == "CN" for row in meta.json["coverage"])
    codes = {row["code"] for row in meta.json["countries"]}
    assert {"CN", "KR", "JP"} <= codes
    assert any(row["platform"] == "x" and row["country"] == "KR" and row["first_day"] and row["last_day"] for row in meta.json["coverage"])
    assert any(row["platform"] == "x" and row["country"] == "JP" and row["first_day"] and row["last_day"] for row in meta.json["coverage"])
    assert any(row["platform"] == "youtube" and row["country"] == "KR" and row["first_day"] and row["last_day"] for row in meta.json["coverage"])
    assert any(row["platform"] == "youtube" and row["country"] == "JP" and row["first_day"] and row["last_day"] for row in meta.json["coverage"])
    posts = client.get("/data/posts.json")
    assert posts.status_code == 200
    assert isinstance(posts.json, list)
    api = client.get("/api/posts")
    assert api.status_code == 200
    assert api.json["status"] in {"skipped", "ready", "running", "empty", "quota", "error"}
    assert api.json["status"] != "running"


def test_collect_requires_admin_token():
    client = app.test_client()
    denied = client.post("/api/collect")
    assert denied.status_code == 401
    wrong = client.post("/api/collect", headers={"X-Admin-Token": "nope"})
    assert wrong.status_code == 401
