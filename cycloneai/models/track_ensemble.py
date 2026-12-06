"""Versioned track ensemble with separate storm calibration and evaluation."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import joblib
import numpy as np

VERSION = 'ibtracs-track-ensemble-v2'
ARTIFACT = Path('models/global_track') / f'{VERSION}.joblib'
METRICS = Path('artifacts/global_track') / f'{VERSION}-metrics.json'
HORIZONS = (6, 12, 24, 48, 72)


def destination(lat, lon, east, north):
    latitude = max(-89.5, min(89.5, float(lat) + float(north) / 111.195))
    longitude = ((float(lon) + float(east) / (111.195 * max(.15, math.cos(math.radians(lat)))) + 180) % 360) - 180
    if not -89.5 <= latitude <= 89.5 or not np.isfinite([latitude, longitude]).all():
        raise ValueError('Prediction leaves the supported geographic domain')
    return latitude, longitude


def domain_status(x, reference):
    values = np.asarray(x).reshape(-1)
    lo, hi = np.asarray(reference['lower']), np.asarray(reference['upper'])
    outside = np.flatnonzero(np.isfinite(values) & ((values < lo) | (values > hi))).tolist()
    missing = np.flatnonzero(~np.isfinite(values)).tolist()
    return {'status': 'OUTSIDE_TRAINING_RANGE' if outside else 'WITHIN_TRAINING_RANGE',
            'outside_feature_indices': outside, 'missing_feature_indices': missing,
            'method': 'Per-feature training 0.1–99.9 percentile screen; not a calibrated novelty probability.'}


@lru_cache(maxsize=2)
def _load(root, model_mtime, metrics_mtime):
    path = Path(root) / ARTIFACT
    manifest = json.loads((Path(root) / METRICS).read_text())
    if manifest.get('model_version') != VERSION or hashlib.sha256(path.read_bytes()).hexdigest() != manifest.get('artifact_sha256'):
        raise ValueError('Track ensemble artifact/version/checksum mismatch')
    import warnings
    with warnings.catch_warnings():
        # Artifacts were saved with scikit-learn 1.6; the estimators used here load
        # unchanged in later 1.x releases (covered by tests/test_track_ensemble.py).
        warnings.filterwarnings("ignore", message="Trying to unpickle estimator")
        return joblib.load(path), manifest


FORECAST_P80 = Path('artifacts/global_track/forecast_level_p80.json')


def _forecast_p80(root: Path) -> dict:
    path = root / FORECAST_P80
    try:
        return json.loads(path.read_text()).get('leads', {}) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def forecast(fixes, project_root, issued_at=None):
    from .global_track import _features, _constant_velocity_track, MODEL_ID
    ordered = sorted(fixes, key=lambda p: datetime.fromisoformat(p['observation_time'].replace('Z', '+00:00')))[-4:]
    x = _features(ordered)
    root = Path(project_root)
    artifact, manifest = _load(str(root.resolve()), (root / ARTIFACT).stat().st_mtime_ns, (root / METRICS).stat().st_mtime_ns)
    anchor = ordered[-1]
    stamp = datetime.fromisoformat(anchor['observation_time'].replace('Z', '+00:00')).astimezone(timezone.utc)
    points, comparison = [], []
    domain = domain_status(x, artifact['domain'])
    for lead in HORIZONS:
        members = np.asarray([model.predict(x.reshape(1, -1))[0] for model in artifact['estimators'][lead]])
        east, north = members.mean(axis=0)
        lat, lon = destination(anchor['latitude'], anchor['longitude'], east, north)
        evidence = manifest['evaluation'][str(lead)]
        cal = manifest['calibration'][str(lead)]
        per_forecast = _forecast_p80(root).get(str(lead))
        uncertainty = {'method': 'Separate calibration storms; finite-sample 80% quantile of per-storm maximum radial errors',
                'p80_radius_km': cal['storm_max_p80_km'], 'calibration_storms': cal['storm_count'],
                'calibrated_probability': False, 'retrospective_calibration': True,
                'evaluation_storm_coverage': evidence['storm_coverage'],
                'note': 'Retrospective storm-level calibration. Live coverage is not established; temporal distribution shift can invalidate coverage.'}
        if per_forecast:
            # Circle for one forecast point: 80% of single held-out forecasts (2021+ storms, after the
            # model's training cut-off) landed inside it. The storm-level radius is kept for reference.
            uncertainty.update({'p80_radius_km': per_forecast['p80_km'], 'storm_level_p80_km': cal['storm_max_p80_km'],
                'method': '80% quantile of single-forecast errors on held-out 2021+ storms',
                'forecast_level_cases': per_forecast['cases'],
                'note': 'Per-forecast 80% circle measured on storms after the training cut-off. Live coverage is not guaranteed.'})
        points.append({'horizon_hours': lead, 'valid_time': (stamp + timedelta(hours=lead)).isoformat().replace('+00:00', 'Z'),
            'predicted_latitude': lat, 'predicted_longitude': lon,
            'ensemble_members': [dict(zip(('latitude', 'longitude'), destination(anchor['latitude'], anchor['longitude'], *m))) for m in members],
            'ensemble_spread_km': float(np.sqrt(np.mean(np.sum((members-members.mean(axis=0))**2, axis=1)))),
            'uncertainty': uncertainty,
            'retrospective_median_error_km': evidence['median_error_km']})
        comparison.append({'horizon_hours': lead, 'retrospective_mean_error_km': evidence['mean_storm_error_km'],
            'constant_velocity_retrospective_mean_error_km': evidence['cv_mean_storm_error_km'],
            'heldout_storm_count': evidence['storm_count'], 'status': 'TEMPORAL EVALUATION · NOT LIVE SKILL'})
    return {'model_id': MODEL_ID, 'model_version': VERSION, 'forecast_id': f'{VERSION}:{stamp.isoformat()}',
        'source_observation_time': stamp.isoformat().replace('+00:00', 'Z'),
        'issue_time': (issued_at or datetime.now(timezone.utc)).isoformat().replace('+00:00', 'Z'),
        'input_fix_count': 4, 'horizons': points, 'constant_velocity_horizons': _constant_velocity_track(ordered),
        'model_comparison': comparison, 'input_domain': domain, 'ensemble_size': artifact['ensemble_size'],
        'training_source': manifest['training_source'], 'artifact_sha256': manifest['artifact_sha256'],
        'status': 'AI TRACK ENSEMBLE', 'operational_guidance': False,
        'limitations': manifest['limitations']}
