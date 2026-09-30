from datetime import datetime, timedelta, timezone
import sqlite3
from pathlib import Path

import pytest

from cycloneai.shadow_lab import (MODEL_VERSION, _great_circle_km, assess_eligibility,
    initialize, issue_shadow_forecast, lab_status, list_forecasts, process_official_feed,
    prospective_metrics, verify_pending)

ROOT = Path(__file__).resolve().parents[1]


def fixture_feed(now=None):
    now = now or datetime(2026, 9, 28, 12, 0, tzinfo=timezone.utc)
    retrieved=(now-timedelta(minutes=5)).isoformat().replace('+00:00','Z')
    fixes=[]
    for i,hour in enumerate((-18,-12,-6,0)):
        t=now+timedelta(hours=hour,minutes=-10)
        fixes.append({"observation_time":t.isoformat().replace('+00:00','Z'),
            "latitude":12+i*.3,"longitude":85+i*.2,"source_url":"https://imd.example/bulletin",
            "retrieved_at":retrieved})
    storm={**fixes[-1],"name":"TEST-STORM","classification":"DEPRESSION","status":"CURRENT",
        "recent_official_fixes":fixes[:-1],"system_id":"IMD:TEST-STORM"}
    return {"status":"AVAILABLE","provider":"India Meteorological Department / RSMC New Delhi",
        "retrieved_at":retrieved,"source_url":"https://imd.example/bulletin","storms":[storm],"last_known_storms":[]},storm,now


def test_eligibility_requires_four_time_aligned_fresh_official_fixes():
    feed,storm,now=fixture_feed()
    assert assess_eligibility(feed,storm,now)["eligible"]
    storm["recent_official_fixes"]=storm["recent_official_fixes"][:1]
    result=assess_eligibility(feed,storm,now)
    assert not result["eligible"] and any('2/4' in reason for reason in result["reasons"])


def test_aged_but_valid_track_history_is_counted_but_never_issued():
    feed,storm,now=fixture_feed()
    storm["status"]="AGING"
    for row,hours in zip(storm["recent_official_fixes"],(-27,-21,-15)):
        row["observation_time"]=(now+timedelta(hours=hours,minutes=-10)).isoformat().replace('+00:00','Z')
    storm["observation_time"]=(now-timedelta(hours=9,minutes=10)).isoformat().replace('+00:00','Z')
    result=assess_eligibility(feed,storm,now)
    assert not result["eligible"]
    assert result["available_fixes"]==4
    assert any("AGING" in reason for reason in result["reasons"])
    assert any("30-minute input freshness limit" in reason for reason in result["reasons"])


def test_future_data_stale_system_and_candidate_cannot_issue(tmp_path):
    feed,storm,now=fixture_feed()
    storm["recent_official_fixes"][0]["observation_time"]=(now+timedelta(minutes=1)).isoformat()
    assert not assess_eligibility(feed,storm,now)["eligible"]
    feed,storm,now=fixture_feed();storm["status"]="STALE"
    assert not issue_shadow_forecast(tmp_path/'lab.db',ROOT,feed,storm,now)["issued"]
    feed,storm,now=fixture_feed();storm["recent_official_fixes"][0]["retrieved_at"]=(now+timedelta(minutes=1)).isoformat()
    assert not assess_eligibility(feed,storm,now)["eligible"]
    feed,storm,now=fixture_feed();feed["storms"]=[];feed["candidates"]=[storm]
    result=process_official_feed(tmp_path/'lab.db',ROOT,feed,now)
    assert result["issuance"]==[]
    feed,storm,now=fixture_feed();feed["status"]="PROVIDER_UNAVAILABLE"
    assert not issue_shadow_forecast(tmp_path/'lab.db',ROOT,feed,storm,now)["issued"]


def test_issue_is_causal_immutable_idempotent_and_restart_safe(tmp_path):
    db=tmp_path/'lab.db';feed,storm,now=fixture_feed()
    result=issue_shadow_forecast(db,ROOT,feed,storm,now)
    assert result["issued"] and result["status"]=="PENDING"
    assert issue_shadow_forecast(db,ROOT,feed,storm,now)["status"]=="ALREADY_ISSUED"
    reopened=list_forecasts(db)
    assert len(reopened)==1 and len(reopened[0]["horizons"])==6  # three leads × two baseline rows
    forecast=reopened[0]
    assert forecast["model_version"]==MODEL_VERSION
    assert forecast["input_snapshot_hash"]
    assert all(row["predicted_wind_kt"] is None for row in forecast["horizons"])
    assert all(row["baseline_id"] in {"constant_velocity","position_persistence"} for row in forecast["horizons"])
    with sqlite3.connect(db) as con:
        with pytest.raises(sqlite3.IntegrityError,match="immutable"):
            con.execute("UPDATE forecast_horizons SET predicted_latitude=0 WHERE forecast_id=? AND horizon_hours=6",(result["forecast_id"],))
    assert len(list_forecasts(db))==1


def test_horizon_verifies_only_against_later_official_time_matched_fix(tmp_path):
    db=tmp_path/'lab.db';feed,storm,now=fixture_feed()
    issued=issue_shadow_forecast(db,ROOT,feed,storm,now)
    assert issued["issued"]
    assert verify_pending(db,{"status":"AVAILABLE","storms":[],"last_known_storms":[]},now+timedelta(hours=7))["pending"]==3
    forecasts=list_forecasts(db)
    h6=forecasts[0]["horizons"][0]
    obs_time=datetime.fromisoformat(h6["valid_time"].replace('Z','+00:00'))+timedelta(minutes=10)
    earlier_match=obs_time-timedelta(minutes=30)
    later={"status":"AVAILABLE","retrieved_at":(now+timedelta(hours=7)).isoformat(),
        "storms":[{"name":"TEST-STORM","system_id":"IMD:TEST-STORM","status":"CURRENT",
            "observation_time":obs_time.isoformat(),"latitude":13.2,"longitude":85.8,
            "recent_official_fixes":[{"observation_time":earlier_match.isoformat(),"latitude":14.0,"longitude":86.0,
                "source_url":"https://imd.example/verify"}],
            "source_url":"https://imd.example/verify"}],"last_known_storms":[]}
    counts=verify_pending(db,later,now+timedelta(hours=7))
    assert counts["verified"]==1 and counts["pending"]==2
    h6row=[h for h in list_forecasts(db)[0]["horizons"] if h["horizon_hours"]==6][0]
    assert h6row["verified_status"]=="VERIFIED"
    assert h6row["verified_observation_time"]==obs_time.isoformat()
    assert h6row["track_error_km"]==pytest.approx(_great_circle_km(h6row["predicted_latitude"],h6row["predicted_longitude"],13.2,85.8))
    assert h6row["wind_error_kt"] is None and "unavailable" in h6row["wind_status"].lower()
    h6_metric=next(row for row in prospective_metrics(db)["by_horizon"] if row["horizon_hours"]==6)
    assert h6_metric["matched_n"]==1
    assert h6_metric["constant_velocity_mean_track_error_km"] is not None
    assert h6_metric["position_persistence_mean_track_error_km"] is not None


def test_missing_observation_is_unverified_after_grace_not_scored(tmp_path):
    db=tmp_path/'lab.db';feed,storm,now=fixture_feed();issue_shadow_forecast(db,ROOT,feed,storm,now)
    later=now+timedelta(days=3)
    counts=verify_pending(db,{"status":"AVAILABLE","storms":[],"last_known_storms":[]},later)
    assert counts["unverified"]==3
    assert all(h["verified_status"]=="UNVERIFIED" and h["track_error_km"] is None
        for h in list_forecasts(db)[0]["horizons"])


def test_model_versions_and_metrics_are_kept_separate(tmp_path):
    db=tmp_path/'lab.db';feed,storm,now=fixture_feed();issue_shadow_forecast(db,ROOT,feed,storm,now)
    initialize(db,ROOT)
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO model_registry VALUES(?,?,?,?)",("cyclora-position-ridge-track-only","v2",'{"model_id":"cyclora-position-ridge-track-only","model_version":"v2"}',now.isoformat()))
        con.execute("INSERT INTO forecasts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",('forecast-v2','IMD/RSMC','IMD:TEST-STORM',
            now.isoformat(),now.isoformat(),'cyclora-position-ridge-track-only','v2','schema-v2','hash-v2','{}',now.isoformat(),'PENDING'))
    metrics=prospective_metrics(db)
    assert {(x['model_id'],x['model_version']) for x in metrics['versions']}=={("cyclora-position-ridge-track-only",MODEL_VERSION),("cyclora-position-ridge-track-only","v2")}
    assert lab_status(db,ROOT,feed)["cyclora_operational_status"]=="WITHHELD"
