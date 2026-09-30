"""Deterministic NRT contract tests; no public provider is required."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from cycloneai.api.app import create_app
from cycloneai.api.nrt import MosdacProvider, SatelliteProvider, _json_array, _oisst_nio_subset, provider_inventory


class NearRealTimeContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.client = TestClient(create_app(self.root))

    def tearDown(self):
        self.tmp.cleanup()

    @patch("cycloneai.api.nrt.IMDPublicBulletinProvider.status", return_value={"provider":"imd_rsmc_new_delhi","status":"PROVIDER_UNAVAILABLE","kind":"OFFICIAL OPERATIONAL CYCLONE FIXES"})
    def test_status_reflects_provider_state_and_never_offers_nrt_forecast(self, _imd):
        import datetime
        cache=self.root/"data"/"nrt_cache";cache.mkdir(parents=True)
        now=datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00","Z")
        (cache/"gibs_viirs_nio.png").write_bytes(b"visual")
        (cache/"gibs_viirs_nio.json").write_text(json.dumps({"observation_time":now,"retrieval_time":now}))
        (cache/f"oisst_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d')}.nc").write_bytes(b"cached")
        result=self.client.get("/api/nrt/status").json()
        states={p["provider"]:p["status"] for p in result["providers"]}
        self.assertEqual(states["nasa_gibs"],"AVAILABLE")
        self.assertEqual(states["noaa_oisst"],"AVAILABLE")
        self.assertEqual(states["noaa_gfs"],"UNAVAILABLE")
        self.assertEqual(states["imd_rsmc_new_delhi"],"PROVIDER_UNAVAILABLE")
        self.assertEqual(states["noaa_himawari_hsd"],"EXPERIMENTAL")
        self.assertEqual(result["forecast"]["status"],"UNAVAILABLE")
        self.assertEqual(result["ir_structure"]["status"],"UNAVAILABLE")

    @patch("cycloneai.api.imd.IMDPublicBulletinProvider.latest", return_value={"provider":"IMD/RSMC","status":"AVAILABLE","storms":[],"retrieved_at":"2026-09-25T00:00:00Z","cache_status":"FRESH"})
    def test_public_storm_endpoints_support_verified_zero_storms(self, _imd):
        current=self.client.get("/api/nrt/storms").json()
        self.assertEqual(current["status"],"AVAILABLE")
        self.assertEqual(current["storms"],[])
        result=self.client.get("/api/nrt/cyclones").json()
        self.assertEqual(result["status"],"AVAILABLE")
        self.assertEqual(result["cyclones"],[])

    @patch("cycloneai.api.imd.IMDPublicBulletinProvider.latest", return_value={"provider":"IMD/RSMC","status":"AVAILABLE","storms":[{"id":"imd:fixture","source_status":"VALIDATED","status":"CURRENT","latitude":19.7,"longitude":82.7}],"retrieved_at":"2026-09-25T00:00:00Z","source_url":"https://official.example/bulletin.pdf","cache_status":"FRESH"})
    def test_system_registry_preserves_provider_time_and_only_returns_parsed_systems(self, _imd):
        result=self.client.get("/api/nrt/systems")
        self.assertEqual(result.status_code,200)
        payload=result.json()
        self.assertTrue(payload["generated_at"].endswith("Z"))
        self.assertEqual(payload["source_retrieved_at"],"2026-09-25T00:00:00Z")
        self.assertEqual(payload["systems"][0]["id"],"imd:fixture")
        self.assertEqual(payload["source_url"],"https://official.example/bulletin.pdf")

    @patch("cycloneai.api.nrt.SatelliteProvider.latest")
    def test_satellite_focus_view_uses_verified_center_bounded_to_nio(self, latest):
        latest.return_value={"provider":"NASA GIBS","coverage":{"west":58,"south":3.7,"east":105.7,"north":35.7},"image_url":"/api/nrt/satellite/image?key=fixture"}
        result=self.client.get("/api/nrt/satellite/latest?view=focus&center_lat=19.7&center_lon=81.7")
        self.assertEqual(result.status_code,200)
        self.assertEqual(latest.call_args.kwargs["bbox"],(69.7,11.7,93.7,27.7))
        invalid=self.client.get("/api/nrt/satellite/latest?view=focus&center_lat=45&center_lon=81")
        self.assertEqual(invalid.status_code,422)

    @patch("cycloneai.api.nrt.SatelliteProvider.latest")
    @patch("cycloneai.api.nrt.MosdacProvider.latest_ir")
    def test_satellite_route_prefers_insat_and_keeps_numeric_grids_off_map_response(self, insat, gibs):
        insat.return_value={"provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":"3SIMG_L1B_STD","observation_time":"2026-09-25T08:30:00Z","retrieval_time":"2026-09-25T09:17:00Z","image_url":"/api/nrt/insat/image?key=abcdef123456","coverage":{"west":-20,"south":-15,"east":125,"north":40},"data":{"values":"large"},"latitude":{"values":"large"},"longitude":{"values":"large"}}
        result=self.client.get("/api/nrt/satellite/latest")
        self.assertEqual(result.status_code,200)
        payload=result.json()
        self.assertEqual(payload["provider"],"MOSDAC / SAC-ISRO INSAT-3DS")
        self.assertIn("image_url",payload)
        self.assertNotIn("data",payload)
        self.assertNotIn("latitude",payload)
        gibs.assert_not_called()

    @patch("cycloneai.api.nrt.MosdacProvider.latest_ir")
    @patch("cycloneai.api.nrt.MosdacProvider.cached_latest_ir")
    def test_numeric_insat_route_returns_fresh_verified_cache_without_network_wait(self, cached, latest):
        import datetime
        retrieved = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
        cached.return_value = {
            "provider": "MOSDAC / SAC-ISRO INSAT-3DS",
            "product": "3SIMG_L1B_STD",
            "observation_time": "2026-09-25T08:30:00Z",
            "retrieval_time": retrieved,
            "cache_status": "CACHED — LAST VERIFIED INSAT PRODUCT",
            "validation_status": "CACHED PRODUCT / LUT + GEOLOCATION CHECKS PASSED",
            "data": {"values": [[240.0]]},
            "latitude": {"values": [[19.7]]},
            "longitude": {"values": [[82.7]]},
        }
        result = self.client.get("/api/nrt/insat/latest")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["data"]["values"], [[240.0]])
        latest.assert_not_called()

    @patch("cycloneai.api.nrt.SatelliteProvider.latest")
    @patch("cycloneai.api.nrt.MosdacProvider.cached_latest_ir")
    @patch("cycloneai.api.nrt.MosdacProvider.latest_ir", side_effect=RuntimeError("catalogue unavailable"))
    def test_satellite_route_keeps_verified_insat_cache_when_refresh_fails(self, _refresh, cached, gibs):
        cached.return_value={"provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":"3SIMG_L1B_STD",
            "observation_time":"2026-09-25T08:30:00Z","retrieval_time":"2026-09-25T09:17:00Z",
            "cache_status":"CACHED — LAST VERIFIED INSAT PRODUCT","validation_status":"CACHED PRODUCT",
            "image_url":"/api/nrt/insat/image?key=abcdef123456","coverage":{"west":-20,"south":-15,"east":125,"north":40},
            "note":"Refresh failed; last verified observation remains visible."}
        result=self.client.get("/api/nrt/satellite/latest")
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()["provider"],"MOSDAC / SAC-ISRO INSAT-3DS")
        self.assertEqual(result.json()["cache_status"],"CACHED — LAST VERIFIED INSAT PRODUCT")
        self.assertNotIn("data",result.json())
        gibs.assert_not_called()

    @patch("cycloneai.api.nrt.SatelliteProvider.latest")
    def test_satellite_visual_contract_keeps_product_date_and_provenance(self, latest):
        latest.return_value={"provider":"NASA GIBS","product":"VIIRS true colour","observation_time":"2026-09-24","ingestion_time":"2026-09-24T15:00:00Z","units":"rendered RGB","coverage":{"west":-20,"south":-15,"east":125,"north":40},"source":"https://gibs.earthdata.nasa.gov","validation_status":"VISUAL_ONLY","image_url":"/api/nrt/satellite/image"}
        result=self.client.get("/api/nrt/satellite/latest")
        self.assertEqual(result.status_code,200)
        payload=result.json()
        for key in ("provider","product","observation_time","ingestion_time","units","coverage","source","validation_status"):
            self.assertIn(key,payload)
        self.assertEqual(payload["validation_status"],"VISUAL_ONLY")

    @patch("cycloneai.api.nrt.SSTProvider.latest")
    def test_sst_contract_contains_grid_time_units_and_provisional_state(self, latest):
        latest.return_value={"provider":"NOAA OISST","product":"daily","analysis_date":"2026-09-23","observation_time":None,"ingestion_time":"2026-09-24T15:00:00Z","units":"Celsius","provisional_status":"preliminary","coordinates":{"lat":[0,1],"lon":[50,51]},"data":{"shape":[2,2]},"coverage":{"west":35,"east":125}}
        result=self.client.get("/api/nrt/sst/latest")
        payload=result.json()
        self.assertEqual(result.status_code,200)
        self.assertEqual(payload["provisional_status"],"preliminary")
        self.assertEqual(payload["data"]["shape"],[2,2])
        self.assertEqual(payload["units"],"Celsius")
        self.assertIsNone(payload["observation_time"])

    @patch("cycloneai.api.nrt.EnvironmentProvider.latest")
    def test_gfs_contract_is_guidance_with_cycle_forecast_and_valid_time(self, latest):
        latest.return_value={"provider":"NOAA/NCEP GFS","model_cycle":"2026-09-24T06:00:00Z","forecast_hour":6,"valid_time":"2026-09-24T12:00:00Z","grid_resolution_degrees":0.25,"units":{"u":"m s-1","mslp":"hPa"},"fields":{"u850":{"shape":[1,1]}},"validation_status":"MODEL GUIDANCE / UNVALIDATED"}
        result=self.client.get("/api/nrt/environment/latest")
        payload=result.json()
        self.assertEqual(result.status_code,200)
        self.assertEqual(payload["valid_time"],"2026-09-24T12:00:00Z")
        self.assertEqual(payload["validation_status"],"MODEL GUIDANCE / UNVALIDATED")

    @patch("cycloneai.api.nrt.requests.Session.get", side_effect=OSError("offline"))
    def test_satellite_retains_last_success_and_marks_stale(self, _request):
        cache=self.root/"data"/"nrt_cache"; cache.mkdir(parents=True)
        (cache/"gibs_viirs_nio.png").write_bytes(b"cached image")
        (cache/"gibs_viirs_nio.json").write_text(json.dumps({"provider":"NASA GIBS","observation_time":"2026-09-20","retrieval_time":"2026-09-20T00:00:00Z","cache_status":"FRESH"}))
        item=SatelliteProvider(cache).latest(force=True)
        self.assertTrue(item["cache_status"].startswith("CACHED"))
        self.assertEqual(item["validation_status"],"STALE / VISUAL_ONLY")
        self.assertIn("provider_error",item)

    def test_nrt_api_is_separate_and_historical_routes_remain_registered(self):
        paths=self.client.get("/openapi.json").json()["paths"]
        for path in ("/api/nrt/status","/api/nrt/satellite/latest","/api/nrt/satellite/timeline","/api/nrt/insat/latest","/api/nrt/insat/structure",
                     "/api/nrt/sst/latest","/api/nrt/environment/latest","/api/nrt/cyclones","/api/nrt/storms","/api/nrt/systems","/api/nrt/providers"):
            self.assertIn(path,paths)
        for path in ("/api/replay/{storm_id}/{timestamp}","/api/actual/{storm_id}/{timestamp}","/api/storm-structure/{storm_id}/{timestamp}"):
            self.assertIn(path,paths)

    def test_mosdac_account_presence_is_reported_without_exposing_credentials(self):
        cache=self.root/"data"/"nrt_cache"
        (cache.parent.parent/".env").write_text(
            "MOSDAC_USERNAME=approved-user\nMOSDAC_PASSWORD=do-not-return-this\n")
        item=next(p for p in provider_inventory(cache) if p["provider"]=="mosdac_insat3ds")
        self.assertEqual(item["status"],"EXPERIMENTAL")
        self.assertTrue(item["account_configured"])
        payload=json.dumps(item)
        self.assertNotIn("approved-user",payload)
        self.assertNotIn("do-not-return-this",payload)

    def test_mosdac_download_decodes_temperature_lut_and_geolocation(self):
        import io
        import h5py
        import numpy as np
        from unittest.mock import MagicMock
        cache=self.root/"data"/"nrt_cache";env=self.root/".env"
        env.write_text("MOSDAC_USERNAME=user\nMOSDAC_PASSWORD=secret\nMOSDAC_DATASET_ID=3SIMG_L1B_STD\n")
        stream=io.BytesIO()
        with h5py.File(stream,"w") as hdf:
            channel=hdf.create_dataset("IMG_TIR1",data=np.arange(20,dtype=np.uint16).reshape(4,5)+100)
            channel.attrs["invert"]="false"
            hdf.create_dataset("IMG_TIR1_TEMP",data=np.linspace(150,330,1024,dtype=np.float32)).attrs["units"]="K"
            lat=hdf.create_dataset("Latitude",data=np.tile(np.arange(10,14,dtype=np.float32)[:,None],(1,5)))
            lon=hdf.create_dataset("Longitude",data=np.tile(np.arange(60,65,dtype=np.float32)[None,:],(4,1)))
            lat.attrs["scale_factor"]=1.0;lat.attrs["add_offset"]=0.0
            lon.attrs["scale_factor"]=1.0;lon.attrs["add_offset"]=0.0
        payload=stream.getvalue()
        search=MagicMock(status_code=200);search.json.return_value={"entries":[{"id":"record-1","identifier":"3SIMG_25SEP2026_0900_L1B_STD.h5","updated":"2026-09-25T09:00:00Z"}]}
        download=MagicMock(status_code=200,content=payload)
        download.iter_content.return_value=[payload]
        session=MagicMock();session.get.side_effect=[search,download]
        auth=MagicMock(status_code=200);auth.json.return_value={"access_token":"test-token"};session.post.return_value=auth
        with patch("cycloneai.api.nrt._http",return_value=session):
            result=MosdacProvider(cache).latest_ir(force=True,bbox=(55,5,70,20))
        self.assertEqual(result["provider"],"MOSDAC / SAC-ISRO INSAT-3DS")
        self.assertEqual(result["channel"],"IMG_TIR1")
        self.assertEqual(result["shape"],[4,5])
        self.assertEqual(result["valid_pixels"],20)
        self.assertTrue(all(150<=v<=330 for v in result["brightness_temperature_range_kelvin"]))
        self.assertEqual(session.post.call_args.kwargs["json"]["username"],"user")
        self.assertNotIn("secret",json.dumps(result))
        metadata=json.loads((cache/"mosdac_insat3ds"/"insat3ds_latest.json").read_text())
        self.assertNotIn("data",metadata)
        self.assertIn("image_url",result)

    def test_nrt_insat_structure_uses_native_curvilinear_coordinates_and_relative_ir_formula(self):
        import base64
        import zlib
        import numpy as np
        bt=np.array([[240.,280.],[300.,260.]],dtype=np.float32)
        latitude=np.array([[10.,10.1],[9.9,10.]],dtype=np.float32)
        longitude=np.array([[80.,80.1],[80.2,80.3]],dtype=np.float32)
        scene={"provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":"3SIMG_L1B_STD",
               "observation_time":"2026-09-25T08:30:00Z","retrieval_time":"2026-09-25T09:17:47Z",
               "coverage":{"west":62,"south":-2,"east":98,"north":22},"valid_pixels":4,
               "data":_json_array(bt),"latitude":_json_array(latitude),"longitude":_json_array(longitude)}
        with patch.object(MosdacProvider,"latest_ir",return_value=scene):
            result=MosdacProvider(Path(self.tmp.name)).latest_structure(10.,80.)
        self.assertEqual(result["coordinates"]["lat"]["shape"],[2,2])
        self.assertEqual(result["coordinates"]["lon"]["shape"],[2,2])
        encoded=result["structure_index"]
        values=np.frombuffer(zlib.decompress(base64.b64decode(encoded["values"])),dtype="<f4").reshape(2,2)
        np.testing.assert_allclose(values,[[0.7,0.3],[0.1,0.5]])

    def test_nrt_insat_structure_sequence_preserves_real_frames_masks_and_timestamps(self):
        import base64
        import zlib
        import numpy as np
        bt=np.array([[240.,280.],[300.,260.]],dtype=np.float32)
        latitude=np.array([[10.,10.1],[9.9,10.]],dtype=np.float32)
        longitude=np.array([[80.,80.1],[80.2,80.3]],dtype=np.float32)
        scene={"provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":"3SIMG_L1B_STD",
               "observation_time":"2026-09-25T08:30:00Z","retrieval_time":"2026-09-25T09:17:47Z",
               "valid_pixels":4,"data":_json_array(bt),"latitude":_json_array(latitude),"longitude":_json_array(longitude),
               "identifier":"3SIMG_25SEP2026_0830_L1B_STD.h5","image_url":"/api/nrt/insat/image?key=fixture",
               "cache_status":"CACHED VERIFIED GRANULE"}
        provider=MosdacProvider(Path(self.tmp.name))
        with patch.object(provider,"latest_ir",return_value=scene),patch.object(provider,"cached_sequence",return_value=[scene]):
            result=provider.structure_sequence(10.,80.)
            provider.latest_ir.assert_not_called()
        self.assertEqual(len(result["frames"]),1)
        frame=result["frames"][0]
        self.assertEqual(frame["source_time"],"2026-09-25T08:30:00Z")
        self.assertEqual(frame["identifier"],scene["identifier"])
        self.assertEqual(frame["coordinates"]["lat"],scene["latitude"])
        raw=np.frombuffer(zlib.decompress(base64.b64decode(frame["raw_brightness_temperature"]["values"])),dtype="<f4").reshape(2,2)
        index=np.frombuffer(zlib.decompress(base64.b64decode(frame["structure_index"]["values"])),dtype="<f4").reshape(2,2)
        np.testing.assert_array_equal(raw,bt)
        np.testing.assert_allclose(index,[[.7,.3],[.1,.5]])
        self.assertIn("DISCRETE VERIFIED INSAT OBSERVATIONS",result["motion_method"])

    @patch("cycloneai.api.nrt.MosdacProvider.latest_structure", return_value={"timestamp":"2026-09-25T08:30:00Z","channel":"IMG_TIR1"})
    def test_insat_structure_route_validates_center_and_returns_structure(self, structure):
        result=self.client.get("/api/nrt/insat/structure?center_lat=19.7&center_lon=82.7")
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()["channel"],"IMG_TIR1")
        self.assertEqual(self.client.get("/api/nrt/insat/structure?center_lat=45&center_lon=82").status_code,422)
        structure.assert_called_once_with(19.7,82.7)

    @patch("cycloneai.api.nrt.MosdacProvider.structure_sequence",return_value={"frames":[{"timestamp":"2026-09-25T08:30:00Z"}]})
    def test_insat_sequence_route_checks_nio_center_and_returns_cached_sequence(self, sequence):
        result=self.client.get("/api/nrt/insat/sequence?center_lat=19.7&center_lon=82.7&limit=4")
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()["frames"][0]["timestamp"],"2026-09-25T08:30:00Z")
        self.assertEqual(self.client.get("/api/nrt/insat/sequence?center_lat=45&center_lon=82").status_code,422)
        sequence.assert_called_once_with(19.7,82.7,4)

    def test_oisst_longitude_wrap_includes_western_nio_cells_in_order(self):
        import numpy as np
        import xarray as xr
        lons=np.array([0.125,0.375,124.875,125.125,339.875,340.125,359.625,359.875],dtype=np.float32)
        lats=np.array([-15.125,-14.875,0.125,39.875,40.125],dtype=np.float32)
        values=np.arange(lats.size*lons.size,dtype=np.float32).reshape(1,lats.size,lons.size)
        ds=xr.Dataset({"sst":(("time","lat","lon"),values)},coords={"time":[0],"lat":lats,"lon":lons})
        subset,ys,xs=_oisst_nio_subset(ds,"sst","lat","lon")
        self.assertEqual(subset.shape,(3,6))
        self.assertEqual(ys.tolist(),[-14.875,0.125,39.875])
        self.assertEqual(xs.tolist(),[-19.875,-0.375,-0.125,0.125,0.375,124.875])


if __name__=="__main__":
    unittest.main()
