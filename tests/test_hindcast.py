"""AI-vs-reality hindcasts on archived IBTrACS tracks."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from cycloneai.api import hindcast as hc

ROOT = Path(__file__).resolve().parents[1]


def _track(n: int = 20, start: str = "2020-05-16T00:00:00Z"):
    t0 = datetime.fromisoformat(start.replace("Z", "+00:00"))
    return [{"timestamp": (t0 + timedelta(hours=6 * i)).isoformat().replace("+00:00", "Z"),
             "latitude": 10.0 + 0.5 * i, "longitude": 88.0 - 0.2 * i, "windKt": 50 + i} for i in range(n)]


def test_eligible_anchors_need_three_previous_six_hourly_fixes():
    track = _track(8)
    assert hc.eligible_anchors(track) == [3, 4, 5, 6, 7]
    gappy = track[:2] + track[3:]
    assert hc.eligible_anchors(gappy)[0] == 5


def test_interpolates_observed_position_and_refuses_long_gaps():
    track = _track(3)
    mid = hc._at(track, datetime(2020, 5, 16, 3, tzinfo=timezone.utc))
    assert mid["latitude"] == pytest.approx(10.25) and mid["longitude"] == pytest.approx(87.9)
    assert hc._at(track, datetime(2020, 5, 20, tzinfo=timezone.utc)) is None


def test_hindcast_scores_against_the_archived_track(monkeypatch):
    track = _track(30)
    monkeypatch.setattr(hc, "storm_detail", lambda root, sid: {"name": "TEST", "track": track})
    out = hc.hindcast(ROOT, "TEST", 10)
    assert out["anchor_index"] == 10
    assert [f["observation_time"] for f in out["input_fixes"]][-1] == track[10]["timestamp"]
    assert all(l["actual"] is not None for l in out["leads"])
    # Constant motion: the straight-line baseline is essentially exact.
    assert all(l["baseline_error_km"] < 15 for l in out["leads"])
    assert out["summary"]["scored_leads"] == len(out["leads"])


def test_hindcast_snaps_to_nearest_eligible_anchor_and_marks_unscored_leads(monkeypatch):
    track = _track(12)
    monkeypatch.setattr(hc, "storm_detail", lambda root, sid: {"name": "TEST", "track": track})
    out = hc.hindcast(ROOT, "TEST", 1)
    assert out["anchor_index"] == 3
    late = hc.hindcast(ROOT, "TEST", 11)
    assert any(l["ai_error_km"] is None for l in late["leads"])


def test_hindcast_rejects_storm_without_six_hourly_run(monkeypatch):
    monkeypatch.setattr(hc, "storm_detail", lambda root, sid: {"name": "X", "track": _track(3)})
    with pytest.raises(ValueError):
        hc.hindcast(ROOT, "X")


@pytest.mark.skipif(not (ROOT / "data/catalog/ibtracs_v04r01.sqlite").exists(), reason="IBTrACS catalog not present")
def test_hindcast_endpoint_on_real_storm():
    from fastapi.testclient import TestClient
    from cycloneai.api.app import app
    client = TestClient(app)
    body = client.get("/api/catalog/storms/2007314N10093/hindcast").json()
    assert body["storm_name"] == "SIDR" and len(body["leads"]) == 5
    assert client.get("/api/catalog/storms/NOPE/hindcast").status_code in (404, 422)
