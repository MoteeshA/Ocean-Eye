import base64
import unittest
import zlib
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
import importlib
from datetime import datetime, timezone

from cycloneai.api.app import create_app
from cycloneai.api.nrt import _json_array
from cycloneai.nrt.candidate_detection import detect_frame, link_frames, match_official

app_module=importlib.import_module("cycloneai.api.app")


def synthetic_scene(offset=0.0):
    n=80
    lat1=np.linspace(5,13,n,dtype=np.float32)
    lon1=np.linspace(70,78,n,dtype=np.float32)
    lat,lon=np.meshgrid(lat1,lon1,indexing="ij")
    bt=np.full((n,n),275,dtype=np.float32)
    disk=(lat-(9+offset/100))**2+(lon-74)**2<2.0**2
    bt[disk]=228
    bt[~disk & ((lat-(9+offset/100))**2+(lon-74)**2<2.5**2)]=248
    return bt,lat,lon


class CandidateDetectorTests(unittest.TestCase):
    def test_organized_cloud_components_have_explainable_metrics(self):
        bt,lat,lon=synthetic_scene()
        result=detect_frame(bt,lat,lon,"2026-09-25T09:00:00Z")
        self.assertGreaterEqual(len(result),1)
        candidate=result[0]
        self.assertAlmostEqual(candidate["center_lat"],9,delta=.2)
        self.assertAlmostEqual(candidate["center_lon"],74,delta=.2)
        self.assertIn("organization_score",candidate)
        self.assertNotIn("probability",candidate)
        self.assertEqual(candidate["status"],"EXPERIMENTAL_CANDIDATE")

    def test_single_frame_is_not_claimed_as_persistent(self):
        bt,lat,lon=synthetic_scene()
        candidate=detect_frame(bt,lat,lon,"2026-09-25T09:00:00Z")[0]
        tracks=link_frames([{"observation_time":candidate["observation_time"],"candidates":[candidate]}])
        self.assertEqual(tracks[0]["persistence_frames"],1)
        self.assertIn("LOWER RELIABILITY",tracks[0]["persistence_label"])

    def test_real_frames_link_centers_without_interpolation(self):
        a,lat,lon=synthetic_scene()
        first=detect_frame(a,lat,lon,"2026-09-25T08:30:00Z")
        b,lat,lon=synthetic_scene(offset=12)
        second=detect_frame(b,lat,lon,"2026-09-25T09:00:00Z")
        tracks=link_frames([{"observation_time":"2026-09-25T08:30:00Z","candidates":first},
                            {"observation_time":"2026-09-25T09:00:00Z","candidates":second}])
        persistent=next(item for item in tracks if item["persistence_frames"]==2)
        self.assertEqual(len(persistent["observed_centers"]),2)
        self.assertEqual(persistent["observed_frame_times"],["2026-09-25T08:30:00Z","2026-09-25T09:00:00Z"])

    def test_official_matching_requires_space_and_time_tolerances(self):
        candidate={"observation_time":"2026-09-25T09:00:00Z","center_lat":9,"center_lon":74}
        fix={"source_status":"VALIDATED","status":"CURRENT","observation_time":"2026-09-25T08:00:00Z","latitude":9.1,"longitude":74.1}
        matched=match_official(candidate,[fix])
        self.assertIsNotNone(matched["official_fix"])
        fix["observation_time"]="2026-09-25T00:00:00Z"
        self.assertIsNone(match_official(candidate,[fix])["official_fix"])

    @patch.object(app_module.IMDPublicBulletinProvider,"latest",return_value={"status":"PROVIDER_UNAVAILABLE","storms":[]})
    @patch.object(app_module.MosdacProvider,"cached_sequence")
    @patch.object(app_module.MosdacProvider,"latest_ir",return_value={"provider":"MOSDAC"})
    def test_candidates_endpoint_uses_only_numeric_insat_and_returns_experimental_status(self,_latest,sequence,_imd):
        bt,lat,lon=synthetic_scene()
        observed=datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
        sequence.return_value=[{"observation_time":observed,"identifier":"frame.h5",
            "provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":"3SIMG_L1B_STD","channel":"IMG_TIR1","units":"K",
            "data":_json_array(bt),"latitude":_json_array(lat),"longitude":_json_array(lon),"valid_pixels":bt.size,
            "shape":list(bt.shape),"image_url":"/api/nrt/insat/image?key=abcdef123456","cache_status":"CACHED"}]
        client=TestClient(create_app())
        payload=client.get("/api/nrt/candidates").json()
        self.assertEqual(payload["status"],"CANDIDATE DISTURBANCE")
        self.assertEqual(payload["candidates"][0]["persistence_frames"],1)
        self.assertEqual(payload["candidates"][0]["verification_status"],"CYCLONEAI EXPERIMENTAL CANDIDATE — NOT OFFICIALLY CONFIRMED")
        self.assertEqual(payload["forecast"]["status"],"WITHHELD — NRT FORECAST MODEL NOT VALIDATED")
        _latest.assert_not_called()

    @patch.object(app_module.IMDPublicBulletinProvider,"latest",return_value={"status":"PROVIDER_UNAVAILABLE","storms":[]})
    @patch.object(app_module.MosdacProvider,"cached_sequence")
    @patch.object(app_module.MosdacProvider,"latest_ir",return_value={"provider":"MOSDAC"})
    def test_candidates_endpoint_reuses_frame_detection_without_provider_refresh(self,_latest,sequence,_imd):
        bt,lat,lon=synthetic_scene()
        observed=datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
        sequence.return_value=[{"observation_time":observed,"identifier":"stable-frame.h5",
            "provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":"3SIMG_L1B_STD","channel":"IMG_TIR1","units":"K",
            "data":_json_array(bt),"latitude":_json_array(lat),"longitude":_json_array(lon),"valid_pixels":bt.size,
            "shape":list(bt.shape),"image_url":"/api/nrt/insat/image?key=abcdef123456","cache_status":"CACHED"}]
        client=TestClient(create_app())
        with patch.object(app_module,"detect_frame",wraps=detect_frame) as detector:
            first=client.get("/api/nrt/candidates")
            second=client.get("/api/nrt/candidates")
            self.assertEqual(first.status_code,200)
            self.assertEqual(second.status_code,200)
        self.assertEqual(detector.call_count,1)
        self.assertEqual(sequence.call_count,1)
        self.assertEqual(first.json()["analysis_cache_status"],"FRESH ANALYSIS")
        self.assertEqual(second.json()["analysis_cache_status"],"CACHED RESULT · VERIFIED FRAME SET")
        _latest.assert_not_called()


if __name__=="__main__": unittest.main()
