"""The independent historical catalog must keep source data and model domains separate."""
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from cycloneai.api.app import create_app


ROOT = Path(__file__).resolve().parents[1]


class HistoricalCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        root = Path(cls.directory.name)
        target = root / "data/catalog"
        target.mkdir(parents=True)
        shutil.copyfile(ROOT / "data/catalog/ibtracs_v04r01.sqlite.gz", target / "ibtracs_v04r01.sqlite.gz")
        cls.client = TestClient(create_app(root))

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def test_metadata_and_lazy_archive_extraction(self):
        result = self.client.get("/api/catalog/meta")
        self.assertEqual(result.status_code, 200)
        payload = result.json()
        self.assertEqual(payload["total"], 4786)
        self.assertEqual(payload["firstSeason"], 1980)
        self.assertEqual(payload["lastSeason"], 2025)
        self.assertEqual(payload["domain"], "catalog_historical")

    def test_search_filter_detail_and_missing_values(self):
        result = self.client.get("/api/catalog/storms", params={"q": "FANI", "season": 2019, "basin": "NI"})
        self.assertEqual(result.status_code, 200)
        items = result.json()["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["name"], "FANI")
        detail = self.client.get("/api/catalog/storms/" + items[0]["id"])
        self.assertEqual(detail.status_code, 200)
        track = detail.json()["track"]
        self.assertGreater(len(track), 10)
        self.assertTrue(all("windKt" in point and "pressureHpa" in point for point in track))
        self.assertTrue(any(point["windKt"] is None or point["pressureHpa"] is None for point in track))
        self.assertEqual(detail.json()["domain"], "catalog_historical")
        self.assertNotIn("forecast", detail.json())

    def test_pagination_validation_and_unknown_storm(self):
        first = self.client.get("/api/catalog/storms", params={"page_size": 2}).json()
        second = self.client.get("/api/catalog/storms", params={"page_size": 2, "page": 2}).json()
        self.assertEqual(len(first["items"]), 2)
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])
        self.assertEqual(self.client.get("/api/catalog/storms", params={"basin": "INVALID"}).status_code, 422)
        self.assertEqual(self.client.get("/api/catalog/storms/unknown").status_code, 404)


if __name__ == "__main__":
    unittest.main()
