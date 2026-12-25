from app import app


def test_flask_entrypoint_serves_dashboard():
    client = app.test_client()
    home = client.get("/")
    assert home.status_code == 200
    assert b"Trend Radar Global" in home.data
    meta = client.get("/data/meta.json")
    assert meta.status_code == 200
    assert meta.json["counts"]["observations"] > 0
