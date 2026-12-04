from collections import Counter
from fastapi.testclient import TestClient
from main import app
from services.ais_harvester import apply_global_anti_congestion, deduplicate_by_mmsi


def test_ais_pipeline():
    mock = [
        {"mmsi": "123456789", "lat": 18.9, "lon": 72.7, "source": "OpenWaters", "last_updated": "2026-12-05T01:00:00Z", "name": "MV Alpha"},
        {"mmsi": "123456789", "lat": 19.0, "lon": 72.8, "source": "GFW", "last_updated": "2026-12-05T02:00:00Z", "imo": "IMO 9999999"},
        {"mmsi": "123456789", "lat": 18.8, "lon": 72.6, "source": "Digitraffic", "last_updated": "2026-12-05T00:30:00Z", "flag": "India"},
    ]
    deduped = deduplicate_by_mmsi(mock)
    assert len(deduped) == 1
    assert deduped[0]["lat"] == 19.0
    assert "OpenWaters" in deduped[0]["source"] and "GFW" in deduped[0]["source"]

    dense = [{"mmsi": f"50000{i}", "lat": 60.0 + i * 0.1, "lon": 20.0 + i * 0.1, "vessel_type": "Tanker"} for i in range(30)]
    capped = apply_global_anti_congestion(dense, max_per_basin=15, min_deg=0.45)
    counts = Counter(v["ocean_basin"] for v in capped)
    assert all(c <= 15 for c in counts.values())
    assert all(
        abs(a["lat"] - b["lat"]) >= 0.45 or abs(a["lon"] - b["lon"]) >= 0.45
        for i, a in enumerate(capped)
        for b in capped[i + 1 :]
    )

    client = TestClient(app)
    v1 = client.get("/api/vessels").json()
    assert len(v1) >= 40
    p1 = (v1[0]["latitude"], v1[0]["longitude"])
    client.post("/api/vessels/sync")
    v2 = client.get("/api/vessels").json()
    p2 = (v2[0]["latitude"], v2[0]["longitude"])
    assert p1 != p2

    enr = client.get(f"/api/vessels/{v1[0]['mmsi']}/enrich").json()
    assert enr["mmsi"] == v1[0]["mmsi"]
    print("ALL_AIS_TESTS_PASSED", "vessels:", len(v1), "capped:", len(capped))


if __name__ == "__main__":
    test_ais_pipeline()
