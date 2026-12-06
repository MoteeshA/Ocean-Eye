"""Global live cyclone feed: parsers, normalization, AI gating and cache fallback.

Fixtures are real public products saved on 2026-12-05 (JTWC 05S Bertrand and
06P Xavier, NHC EP22 best track/forecast, NHC JSON sample, GIBS capabilities).
"""
import json
from pathlib import Path

import pytest

from cycloneai.live import feed as live
from cycloneai.live import imagery, parsers

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "live"


def read(name):
    return (FIX / name).read_text()


def fixture_fetch(url):
    name = url.rsplit("/", 1)[-1]
    if name == "CurrentStorms.json":
        payload = json.loads(read("nhc_current_sample.json"))
        storm = payload["activeStorms"][0]
        storm.update(id="ep222026", latitudeNumeric=22.6, longitudeNumeric=-107.8,
                     lastUpdate="2026-10-30T00:00:00.000Z")
        return json.dumps({"activeStorms": [storm]})
    return read(name)


def test_jtwc_rss_lists_active_warnings():
    warnings = parsers.parse_jtwc_rss(read("jtwc.rss"))
    assert [(w["code"], w["name"], w["product"]) for w in warnings] == [
        ("05S", "BERTRAND", "sh0527"), ("06P", "XAVIER", "sh0627")]
    assert warnings[1]["final_warning"] is True
    assert warnings[0]["final_warning"] is False


def test_jtwc_warning_current_forecast_and_track():
    storm = parsers.parse_jtwc_tcw(read("sh0527.tcw"))
    current = storm["current"]
    assert (current["latitude"], current["longitude"], current["wind_kt"], current["gust_kt"]) == (-5.2, 87.1, 80, 100)
    assert (current["movement_dir_deg"], current["movement_speed_kt"]) == (295, 4)
    assert current["wind_radii_nm"]["34"] == {"ne": 35, "se": 35, "sw": 35, "nw": 30}
    assert [p["tau_hours"] for p in storm["forecast"]] == [12, 24, 36, 48, 60, 72, 96, 120]
    assert storm["forecast"][-1]["valid_time"] == "2026-12-09T18:00:00Z"
    times = [p["time"] for p in storm["track"]]
    assert times == sorted(set(times)), "duplicate JTWC track rows must be merged"
    assert storm["track"][-1]["time"] == current["time"]


def test_jtwc_dateline_longitudes_are_normalized():
    storm = parsers.parse_jtwc_tcw(read("sh0627.tcw"))
    assert all(-180 <= p["longitude"] <= 180 for p in storm["track"])
    assert storm["track"][0]["longitude"] == pytest.approx(-179.6)


def test_nhc_atcf_best_track_and_forecast():
    track = parsers.parse_nhc_best_track(read("bep222026.dat"))
    assert track[0] == {"time": "2026-10-18T18:00:00Z", "latitude": 10.6, "longitude": -89.2,
                        "wind_kt": 15, "pressure_hpa": 1011, "development": "DB"}
    assert len({p["time"] for p in track}) == len(track)
    forecast = parsers.parse_nhc_forecast(read("ep222026.fst"))
    assert [p["tau_hours"] for p in forecast] == [0, 3]


def test_nhc_current_converts_mph_movement_to_knots():
    storm = parsers.parse_nhc_current(json.loads(read("nhc_current_sample.json")))[0]
    assert storm["movement_speed_kt"] == 8  # 9 mph
    assert storm["basin"]["label"] == "North Atlantic"


@pytest.mark.parametrize("wind,basin,code", [(30, "S", "TD"), (45, "P", "TS"), (80, "S", "C1"),
                                             (140, "W", "C5"), (None, "AL", "UNK")])
def test_category(wind, basin, code):
    assert live.category(wind, basin)["code"] == code


def test_feed_normalizes_storms_and_runs_ai_track(tmp_path):
    payload = live.LiveCycloneFeed(tmp_path, ROOT, fetch=fixture_fetch).latest()
    assert {s["agency"]: s["status"] for s in payload["sources"]} == {"JTWC": "OK", "NHC": "OK"}
    storms = {s["name"]: s for s in payload["storms"]}
    bertrand = storms["BERTRAND"]
    assert bertrand["category"]["code"] == "C1"
    assert bertrand["intensity"]["change_24h_kt"] == 20
    ai = bertrand["ai_track"]
    assert ai["status"] == "AVAILABLE"
    assert [p["tau_hours"] for p in ai["points"]] == [6, 12, 24, 48, 72]
    assert ai["input_fixes"][-1]["observation_time"] == bertrand["current"]["time"]
    assert "not an official forecast" in ai["label"]
    # Comparison with the official forecast only where JTWC issued the same lead.
    by_lead = {p["tau_hours"]: p["distance_from_official_km"] for p in ai["points"]}
    assert by_lead[6] is None and by_lead[24] is not None
    # Final warnings sort after active storms.
    assert payload["storms"][-1]["final_warning"] is True
    assert (tmp_path / "live_global_feed.json").exists()


def test_ai_track_waits_for_four_six_hourly_fixes(tmp_path):
    storm = {"track": [{"time": "2026-12-04T12:00:00Z", "latitude": -5, "longitude": 87, "wind_kt": 60}],
             "current": {"time": "2026-12-04T18:00:00Z", "latitude": -5.2, "longitude": 87.1, "wind_kt": 80},
             "forecast": []}
    result = live._ai_track(storm, ROOT)
    assert result["status"] == "WAITING" and result["input_fix_count"] == 2


def test_failed_source_keeps_last_good_storms(tmp_path):
    live.LiveCycloneFeed(tmp_path, None, fetch=fixture_fetch).latest()

    def broken(url):
        if "metoc" in url:
            raise OSError("JTWC unreachable")
        return fixture_fetch(url)

    payload = live.LiveCycloneFeed(tmp_path, None, fetch=broken).latest()
    jtwc = next(s for s in payload["sources"] if s["agency"] == "JTWC")
    assert jtwc["status"] == "STALE_CACHE" and jtwc["storm_count"] == 2
    assert all(s.get("from_cache") for s in payload["storms"] if s["agency"]["code"] == "JTWC")


def test_gibs_layers_pick_current_true_colour():
    caps = read("gibs_caps_sample.xml")
    imagery._cache.update(at=0.0, payload=None)
    payload = imagery.current_layers(fetch=lambda _url: caps, ttl=0)
    ids = [layer["id"] for layer in payload["layers"]]
    assert "VIIRS_SNPP_CorrectedReflectance_TrueColor" not in ids
    assert sum(layer["group"] == "truecolor" for layer in payload["layers"]) == 1
    himawari = next(l for l in payload["layers"] if l["id"].startswith("Himawari"))
    assert "{z}/{y}/{x}.png" in himawari["tile_url"]


def test_storm_facts_state_agency_motion_and_trend(tmp_path):
    from cycloneai.live.facts import storm_facts
    payload = live.LiveCycloneFeed(tmp_path, ROOT, fetch=fixture_fetch).latest()
    bertrand = next(s for s in payload["storms"] if s["name"] == "BERTRAND")
    facts = " ".join(storm_facts(bertrand)["facts"])
    assert "moving toward the west-northwest (295°) at 4 kt" in facts
    assert "strengthened: maximum wind changed by +20 kt" in facts
    assert "forecasts further strengthening, to a peak of 120 kt" in facts
    assert "not an official forecast" in facts


def test_chat_fallback_answers_from_live_facts():
    import asyncio
    import os
    from cycloneai.api.forecast_chat import ForecastChatRequest, chat
    request = ForecastChatRequest.model_validate({
        "context": {"domain": "official_current", "storm_name": "Bertrand",
                    "source": {"label": "JTWC"}, "live_storm_id": "jtwc-05s-2026",
                    "observation": {"time": "2026-12-04T18:00:00Z", "latitude": -5.2, "longitude": 87.1}},
        "question": "Which way is it moving?", "history": []})
    facts = ["Bertrand (05S) is an active tropical cyclone.",
             "It is moving toward the west-northwest (295°) at 4 kt.",
             "Its peak wind so far was 85 kt.",
             "Follow the issuing agency."]
    previous = os.environ.get("OLLAMA_DISABLED")
    os.environ["OLLAMA_DISABLED"] = "1"
    try:
        answer = asyncio.run(chat(request, facts))
    finally:
        if previous is None:
            os.environ.pop("OLLAMA_DISABLED")
        else:
            os.environ["OLLAMA_DISABLED"] = previous
    assert answer.provider == "deterministic"
    assert "west-northwest" in answer.answer
    assert "peak wind" not in answer.answer


def test_nrt_gibs_picks_newest_daily_true_colour_layer():
    import xml.etree.ElementTree as ET
    from cycloneai.api.nrt import gibs_provider_label, pick_gibs_truecolor
    caps = """<WMT_MS_Capabilities><Capability><Layer>
      <Layer><Name>VIIRS_NOAA20_CorrectedReflectance_TrueColor_v2_NRT</Name>
        <Extent name="time" default="2021-12-31">2020-04-25/2021-12-31/P1D</Extent></Layer>
      <Layer><Name>VIIRS_SNPP_CorrectedReflectance_TrueColor_v2_NRT</Name>
        <Extent name="time" default="2026-11-02">2015-11-24/2026-11-02/P1D</Extent></Layer>
      <Layer><Name>VIIRS_NOAA21_CorrectedReflectance_TrueColor_v2.1_NRT</Name>
        <Extent name="time" default="2026-12-05">2024-01-17/2026-12-05/P1D</Extent></Layer>
      <Layer><Name>VIIRS_NOAA20_CorrectedReflectance_TrueColor_v2.1_NRT</Name>
        <Extent name="time" default="2026-12-05">2017-11-30/2026-12-05/P1D</Extent></Layer>
      <Layer><Name>VIIRS_NOAA20_CorrectedReflectance_TrueColor_Granule_v2.1_NRT</Name>
        <Extent name="time" default="2026-12-05T01:48:00Z">x</Extent></Layer>
    </Layer></Capability></WMT_MS_Capabilities>"""
    layer, date = pick_gibs_truecolor(ET.fromstring(caps))
    assert (layer, date) == ("VIIRS_NOAA20_CorrectedReflectance_TrueColor_v2.1_NRT", "2026-12-05")
    assert gibs_provider_label(layer) == "NASA GIBS / VIIRS NOAA-20"
