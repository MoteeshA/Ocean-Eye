# CycloneAI Phase 4A API

Run locally with `.venv/bin/python -m uvicorn cycloneai.api.app:app --host 127.0.0.1 --port 8000`. Timestamps are ISO-8601 UTC path components; percent-encode `+` when clients encode plus signs as spaces. All endpoints are historical and non-operational.

| Method and path | Purpose |
|---|---|
| `GET /api/health` | Health and historical-only status |
| `GET /api/storms` | Validation replay storms and anchor range |
| `GET /api/storms/{storm_id}` | Storm metadata and available timeline |
| `GET /api/storms/{storm_id}/timeline` | Validation anchor timestamps |
| `GET /api/replay/{storm_id}/{timestamp}` | Observed history, current state, forecast, uncertainty, analogues and frame timestamps; no truth |
| `GET /api/forecast/{storm_id}/{timestamp}` | Authoritative +6/+12/+24 forecasts only |
| `GET /api/actual/{storm_id}/{timestamp}` | Explicitly revealed actual future and forecast errors |
| `GET /api/analogues/{storm_id}/{timestamp}` | Up to five training-storm cases |
| `GET /api/satellite/{storm_id}/{timestamp}/{channel}` | Compressed browser-ready HURSAT channel values, coordinates, mask and metadata |
| `GET /api/storm-structure/{storm_id}/{timestamp}` | Relative IR structure surface and raw IR brightness temperatures |
| `GET /api/methodology` | Method and limitation metadata |
| `GET /api/evaluation` | Existing baseline, Phase 2, and Phase 3 summaries; former-test results omitted |
| `GET /api/nrt/status` | NRT provider health, forecast/3D policy and mode separation |
| `GET /api/nrt/providers` | Provider state snapshot |
| `GET /api/nrt/satellite/latest?view=regional` | Latest regional NASA GIBS NRT rendered VIIRS composite metadata/image key |
| `GET /api/nrt/satellite/latest?view=focus&center_lat=19.7&center_lon=82.7` | Same latest product date rendered into a bounded NIO storm-centered view |
| `GET /api/nrt/satellite/timeline` | GIBS time availability (daily product date; granule list is not exposed) |
| `GET /api/nrt/satellite/image?key=nio` | Cached regional rendered NRT image PNG; latest response supplies the correct key for a view |
| `GET /api/nrt/sst/latest` | NOAA OISST NRT numerical subset and source/freshness metadata |
| `GET /api/nrt/environment/latest` | NOAA GFS cycle, forecast fields, grid and valid-time metadata; 503 if retrieval/decoding fails |
| `GET /api/nrt/systems` | Current-system registry: generated time, validated IMD/RSMC public-bulletin systems, source/cache status |
| `GET /api/nrt/storms` | Compatibility route for current validated IMD/RSMC public-bulletin fixes, 0..N; source, freshness and cache status |
| `GET /api/nrt/cyclones` | Backward-compatible alias for `/api/nrt/storms` with `cyclones` array |

Forecast response example (numeric coordinates vary by selected anchor):

```json
{
  "storm_id": "2007314N10093",
  "anchor_time": "2007-11-11T00:00:00Z",
  "forecast": {
    "+6h": {
      "horizon_hours": 6,
      "track": {"latitude": 10.13, "longitude": 92.26, "method": "constant_velocity"},
      "intensity": {"wind_speed_kt": 36.5753, "method": "train-fitted tabular ridge (alpha=5)"},
      "uncertainty": {
        "track": {"method": "Training grouped-OOF 80th-percentile absolute constant-velocity error radius", "radius_km": 52.3, "percentile": 80, "sample_count": 426},
        "intensity": {"method": "Training grouped-OOF 80th-percentile absolute ridge wind error interval", "half_width_kt": 8.3356, "percentile": 80, "sample_count": 426}
      }
    }
  },
  "truth_state": "not_loaded"
}
```

A satellite response transports `data.values` as zlib-compressed little-endian float32 bytes and `data.valid_mask` as little-bit-order packed bits, each base64 encoded. Decode both and reshape to `data.shape`; the mask is authoritative for missing pixels. `GET /api/actual/...` is a distinct request and is the only response containing `actual_future`.

Reveal response shape (values are tied to the requested historical anchor):

```json
{
  "storm_id": "2007314N10093",
  "anchor_time": "2007-11-11T00:00:00Z",
  "label": "ACTUAL FUTURE — revealed on request",
  "actual_future": {
    "+6h": {
      "actual": {"latitude": 10.1, "longitude": 92.3, "wind_speed_kt": 35.0},
      "forecast_error": {"track_error_km": 4.2, "wind_error_kt_forecast_minus_actual": 1.6}
    }
  }
}
```

The actual endpoint includes all three primary leads. The API returns 404 for an unindexed storm/anchor and for a source channel absent at that satellite observation.

All `/api/nrt/*` products remain outside historical inference and raw dataset directories. See [NRT architecture](nrt_architecture.md) for cache/provenance and unavailable-source behavior.
