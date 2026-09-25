"""Tests for the public, account-free IMD/RSMC fix reader."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from cycloneai.api.imd import IMDPublicBulletinProvider, fix_freshness, parse_imd_bulletin

FIXTURES = Path(__file__).parent / "fixtures" / "imd"
RETRIEVED = datetime.now(timezone.utc)


def fixture(name: str) -> tuple[str, str]:
    lines=(FIXTURES/name).read_text(encoding="utf-8").splitlines()
    return lines[0].split(": ",1)[1], "\n".join(lines[2:])


class IMDPublicParserTests(unittest.TestCase):
    def test_official_routine_outlook_explicitly_reports_zero(self):
        url,text=fixture("imd_no_system_2025.txt")
        parsed=parse_imd_bulletin(text,url,RETRIEVED)
        self.assertEqual(parsed["storms"],[])
        self.assertTrue(parsed["explicit_zero"])
        self.assertEqual(parsed["bulletin_time"],"2025-05-14T06:00:00Z")

    def test_official_deep_depression_preserves_classification_and_missing_values(self):
        url,text=fixture("imd_deep_depression_2024.txt")
        storm=parse_imd_bulletin(text,url,RETRIEVED)["storms"][0]
        self.assertEqual(storm["classification"],"DEEP DEPRESSION")
        self.assertEqual(storm["category"],"TROPICAL_DEPRESSION")
        self.assertEqual((storm["latitude"],storm["longitude"]),(15.6,90.9))
        self.assertEqual(storm["max_wind"], {"minimum": 50, "maximum": 60, "gust": 70, "unit": "km/h", "averaging_period": "3-minute sustained (IMD convention)"})
        self.assertIsNone(storm["pressure_hpa"])
        self.assertEqual(storm["status"],"STALE")

    def test_official_named_cyclone_has_fix_wind_pressure_movement_and_basin(self):
        url,text=fixture("imd_named_cyclone_dana_2024.txt")
        storm=parse_imd_bulletin(text,url,RETRIEVED)["storms"][0]
        self.assertEqual(storm["name"],"DANA")
        self.assertEqual(storm["classification"],"SEVERE CYCLONIC STORM")
        self.assertEqual(storm["category"],"TROPICAL_CYCLONE")
        self.assertEqual(storm["basin"],"Bay of Bengal")
        self.assertEqual(storm["observation_time"],"2024-10-24T00:00:00Z")
        self.assertEqual(storm["max_wind"],{"minimum":95,"maximum":105,"gust":115,"unit":"km/h","averaging_period":"3-minute sustained (IMD convention)"})
        self.assertEqual(storm["pressure_hpa"],988.0)
        self.assertEqual(storm["movement"],{"direction":"NORTH-NORTHWESTWARDS","speed":12.0,"unit":"km/h"})
        self.assertEqual(storm["source_url"],url)

    def test_official_forecast_table_is_separate_and_contains_only_future_valid_points(self):
        url,text=fixture("imd_named_cyclone_dana_2024.txt")
        storm=parse_imd_bulletin(text,url,RETRIEVED)["storms"][0]
        points=storm["official_forecast"]
        self.assertEqual(len(points),6)
        self.assertEqual(points[0]["valid_time"],"2024-10-24T06:00:00Z")
        self.assertEqual((points[0]["latitude"],points[0]["longitude"]),(19.2,87.9))
        self.assertEqual(points[0]["classification"].upper(),"SEVERE CYCLONIC STORM")
        self.assertEqual(points[0]["max_wind"],{"minimum":100,"maximum":110,"gust":120,"unit":"km/h","averaging_period":"3-minute sustained (IMD convention)"})
        self.assertTrue(all(point["source_url"]==url for point in points))
        self.assertTrue(all(point["valid_time"]>storm["observation_time"] for point in points))

    def test_official_forecast_parser_rejects_out_of_domain_rows(self):
        url,text=fixture("imd_named_cyclone_dana_2024.txt")
        text=text.replace("24.10.24/0600 19.2/87.9", "24.10.24/0600 99.2/187.9")
        storm=parse_imd_bulletin(text,url,RETRIEVED)["storms"][0]
        self.assertEqual(len(storm["official_forecast"]),5)

    def test_malformed_or_out_of_domain_coordinates_are_rejected(self):
        url,text=fixture("imd_named_cyclone_dana_2024.txt")
        malformed=text.replace("18.5° N  AND LONGITUDE 88.2°E","99.5° N AND LONGITUDE 188.2°E")
        parsed=parse_imd_bulletin(malformed,url,RETRIEVED)
        self.assertEqual(parsed["storms"],[])
        self.assertEqual(parsed["rejected_sections"],1)

    def test_parser_contract_supports_multiple_public_system_sections(self):
        dana_url,dana=fixture("imd_named_cyclone_dana_2024.txt")
        depression_url,depression=fixture("imd_deep_depression_2024.txt")
        # Test-only composition of two source-derived sections exercises 0..N
        # handling; it is never written to the live cache or frontend.
        combined=dana+"\n"+depression
        parsed=parse_imd_bulletin(combined,dana_url,RETRIEVED)
        self.assertEqual(len(parsed["storms"]),2)
        self.assertEqual({s["category"] for s in parsed["storms"]},{"TROPICAL_CYCLONE","TROPICAL_DEPRESSION"})

    def test_current_aging_stale_thresholds_are_explicit(self):
        self.assertEqual(fix_freshness(5*3600),"CURRENT")
        self.assertEqual(fix_freshness(7*3600),"AGING")
        self.assertEqual(fix_freshness(13*3600),"STALE")
        self.assertEqual(fix_freshness(-1),"INVALID_TIME")


class IMDProviderContractTests(unittest.TestCase):
    def test_cache_hit_does_not_make_a_provider_request(self):
        with tempfile.TemporaryDirectory() as temp:
            provider=IMDPublicBulletinProvider(Path(temp))
            provider.cache_dir.mkdir(parents=True,exist_ok=True)
            cached={"provider":"India Meteorological Department / RSMC New Delhi","status":"AVAILABLE","storms":[],"retrieved_at":RETRIEVED.isoformat().replace("+00:00","Z"),"bulletin_time":"2026-09-24T18:00:00Z"}
            provider.meta_path.write_text(json.dumps(cached))
            with patch("requests.Session.get",side_effect=AssertionError("cache should be used")):
                result=provider.latest()
            self.assertEqual(result["cache_status"],"CACHED")
            self.assertEqual(result["storms"],[])

    def test_no_cache_provider_failure_is_unavailable_not_zero(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch("requests.Session.get",side_effect=OSError("offline")):
                result=IMDPublicBulletinProvider(Path(temp)).latest(force=True)
            self.assertEqual(result["status"],"PROVIDER_UNAVAILABLE")
            self.assertEqual(result["storms"],[])

    def test_failed_refresh_hides_cached_storm_markers_and_reports_stale(self):
        with tempfile.TemporaryDirectory() as temp:
            provider=IMDPublicBulletinProvider(Path(temp));provider.cache_dir.mkdir(parents=True,exist_ok=True)
            cached={"provider":"IMD/RSMC","status":"AVAILABLE","storms":[{"id":"fixture-only","status":"CURRENT"}],"retrieved_at":RETRIEVED.isoformat().replace("+00:00","Z")}
            provider.meta_path.write_text(json.dumps(cached))
            with patch("requests.Session.get",side_effect=OSError("offline")):
                result=provider.latest(force=True)
            self.assertEqual(result["status"],"STALE")
            self.assertEqual(result["storms"],[])
            self.assertEqual(len(result["last_known_storms"]),1)


if __name__ == "__main__":
    unittest.main()
