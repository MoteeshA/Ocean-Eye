# CycloneAI ML data contract

This contract describes the dataset already present in this repository. It does not alter or rebuild any source data. The source of truth is `data/metadata/observations.csv`, `data/metadata/sequence_index.csv`, `data/metadata/splits.csv`, together with the NetCDF files they reference.

## Example unit and split policy

One model example is one `READY` row in `data/metadata/sequence_index.csv`: a storm and anchor UTC timestamp with exactly four context observations at `t−18 h`, `t−12 h`, `t−6 h`, and `t`. The frame sample IDs resolve to observation rows. Incomplete windows remain indexed as `INCOMPLETE_CONTEXT` but are not yielded by default. There are 758 ready windows: train 444, validation 145, test 169. Storms—not windows—are partitioned. The fixed membership is recorded in `data/metadata/splits.csv` and `configs/cyclones.yaml`: train: GONU, NARGIS, AILA, PHET, LAILA, MADI, CHAPALA, KOMEN, ASHOBAA; validation: SIDR, HUDHUD, MEGH; former test: PHAILIN, LEHAR, NILOFAR. The former test storms were accidentally evaluated later and are compromised; current use is restricted as described in `evaluation_protocol.md`.

## Inputs and targets

`observations.csv` has 42 columns. The loader consumes these observed fields at the four context times:

| Field | Meaning | Units / representation |
|---|---|---|
| `sample_id`, `storm_id`, `storm_name`, `timestamp`, `split` | Identity, storm, UTC time and partition | ISO-8601 UTC timestamp |
| `latitude`, `longitude` | IBTrACS v04r01 reference center | degrees north/east |
| `wind_speed_kt` | Best-track wind selected from configured first valid source | knots (kt), not converted |
| `central_pressure_hpa` | Best-track pressure | hPa |
| `hursat_path`, `ir_path`, `wv_path`, `vis_path` | HURSAT crop/source references and channel availability | NetCDF; channel arrays remain separate |
| `sst_path` | Daily OISST crop | NetCDF, Celsius |
| `wind_path`, `pressure_path`, `wind_timestamp`, `wind_time_difference_minutes` | Matched NCEP/NCAR Reanalysis 1 environmental fields and match provenance | NetCDF; time delta in minutes |
| `quality_flag` | `OK` or `PARTIAL_OR_MISSING_CHANNEL_DATA` | categorical quality metadata |
| `hursat_eye_prob_pct`, `hursat_eye_completeness`, `hursat_odt84` | Source-generated auxiliary fields only | original source values; never pattern labels |

The observation file also preserves source provenance (`wind_speed_kt_source`, `central_pressure_hpa_source`), HURSAT selected-scene provenance, and `pattern_label` (intentionally empty). These are not model targets/features except the three explicit eye/ODT auxiliary values used by the tabular baseline. No class is inferred.

The sequence index repeats `storm_id`, `storm_name`, `anchor_timestamp`, `split`, four `sample_id_*` keys, four modality path groups, `sequence_status`, and the future target values. Per lead `h ∈ {6,12,24,48}` hours:

- position: `future_latitude_{h}h` (degrees north), `future_longitude_{h}h` (degrees east)
- intensity: `future_wind_speed_kt_{h}h` (knots; mirrored as `wind_target_{h}h_kt`)

Each target is matched to the nearest best-track record to anchor time + lead within the configured 90-minute tolerance. Missing target components stay missing; model consumers use explicit finite-value masks. In training representation, position targets are east/north displacement in a local tangent plane relative to the anchor, in km; source/output coordinates remain degrees. The conversion uses 6371.0088 km Earth radius and mean-latitude longitude scaling. The inverse uses the same mean latitude; metrics use great-circle distance in km.

## Valid target counts among ready sequences

Position count requires both latitude and longitude. Wind count requires wind. The triplet count requires position and wind together. Baselines and comparisons report each target metric only where that target is valid.

| Split | Ready windows | Lead | Position | Wind | Position + wind |
|---|---:|---:|---:|---:|---:|
| train | 444 | +6 h | 426 | 426 | 426 |
| train | 444 | +12 h | 408 | 408 | 408 |
| train | 444 | +24 h | 372 | 372 | 372 |
| train | 444 | +48 h | 300 | 300 | 300 |
| validation | 145 | +6 h | 139 | 138 | 138 |
| validation | 145 | +12 h | 133 | 132 | 132 |
| validation | 145 | +24 h | 121 | 120 | 120 |
| validation | 145 | +48 h | 97 | 96 | 96 |
| test | 169 | +6 h | 163 | 163 | 163 |
| test | 169 | +12 h | 157 | 157 | 157 |
| test | 169 | +24 h | 145 | 145 | 145 |
| test | 169 | +48 h | 121 | 121 | 121 |

## Scientific files and tensor/list shapes

All scientific arrays are loaded lazily from NetCDF4 via xarray. The loader preserves each modality's native coordinates and returns per-frame lists; it deliberately does not stack distinct grids, interpolate, regrid, resize, or convert scientific arrays into RGB.

| Modality | Variable(s) | Representative shape | Grid / units |
|---|---|---|---|
| Track | four rows × `[relative_north_km, relative_east_km, wind_speed_kt, central_pressure_hpa]` | `(4, 4)` float32 | history offsets `[-18,-12,-6,0]` h; relative center at anchor |
| HURSAT-B1 v06 | `IRWIN`, `IRWVP`, `VSCHN` | each frame/channel `(1,H,W)`; inspected crops commonly `(1,228–229,228–229)` | nominal source scene 301×301, ~0.07°; crop retains geographic pixel coordinates; IR/WV Kelvin, visible reflectance (source files do not consistently state a units attribute) |
| OISST v2.1 AVHRR | `sst` | `(1,1,64,64)` representative | daily, UTC calendar date, 0.25°, Celsius; no time interpolation |
| NCEP/NCAR Reanalysis 1 | `u_wind`, `v_wind` | `(2,6,6)` representative; `slp` `(6,6)` | level coordinate `[850,200]` hPa; 2.5°; wind m/s; SLP Pa; 6-hourly, nearest within 180 min. All current matched source times are at or before their observation timestamp (verified across 848 rows). These are coarse environmental fields, not storm-resolving winds. |
| Targets | latitude, longitude, wind per lead | `(3,)` values and `(3,)` boolean mask for each lead | `[degrees north, degrees east, kt]`; leads 6, 12, 24, 48 h |

H/W and coarse-grid extents may vary by sample. Each available channel, SST variable, and environmental variable has an independently returned validity mask (`isfinite` after xarray fill-value decoding) and coordinate arrays. A channel absent from a crop is returned with `values: null`, `mask: false`, and `missing: true`; it is not synthesized. HURSAT missing/invalid pixels are masked; the six flagged observations are not dropped silently. In the selected crops, the quality report records 3 partially missing IRWIN channels (maximum 1.483427%), 2 partially missing IRWVP channels (maximum 0.006622%), and visible-channel missingness in 2 samples (one partial, one absent; maximum 100%). `VSCHN` missingness must not be interpreted as nighttime zero reflectance. A loader consumer must retain masks when converting NaNs to any model-specific fill value. Target masks are component-wise, permitting position and wind availability to differ.

## Feature engineering and baseline preprocessing

The four track positions are expressed relative to the anchor in a local tangent plane: north/east km, with knots and hPa retained in original units. Additional tabular inputs are the four-frame track history, wind and pressure tendencies, HURSAT eye/ODT source metrics, and compact per-frame summaries of the provided SST crop and NCEP crop (90 numeric features total). SST features are crop-wide mean, standard deviation, north/south half-crop mean difference, and east/west half-crop mean difference (°C); these broad differences are descriptive and are not represented as a local operational SST gradient. NCEP features are native-crop means of u/v at 850 and 200 hPa (m/s), SLP mean/std (Pa), and vector shear (200 hPa minus 850 hPa u/v and magnitude, m/s). No field is interpolated. NCEP is coarse environmental context, not a cyclone circulation diagnostic. Eye probability/completeness and ODT84 are source-generated auxiliary inputs, never reference targets or class labels.

The tabular baseline uses ridge regression with a fixed alpha of 5. Its feature median imputation, mean and standard deviation are fitted on training rows only. No learned normalization is applied by the loader itself. The validation split is used only for evaluation/model comparison; no test values are used by this run. Deterministic physical baselines need no learned normalization.

## Missingness and known limitations

The former test storms were accidentally loaded and scored during a previous experiment. Generated result files were deleted, but blinding is not restored. Do not use that partition for Phase 3 or describe it as untouched/sealed/independent. See [evaluation_protocol.md](evaluation_protocol.md).

`data/metadata/validation.txt` reports 848 aligned observations and 758 ready four-frame windows. Observation quality is `OK` for 842 and `PARTIAL_OR_MISSING_CHANNEL_DATA` for 6; there are channel/pixel-specific fill/missing values, including visible-channel missingness. Some endpoint target fields are legitimately blank; counts are in the table above. Inputs can also have missing best-track wind/pressure or missing/invalid pixels, all retained as masks/NaNs rather than silently zero-filled. OISST is daily and may be duplicated across frames; NCEP has much coarser cadence/resolution than HURSAT. No pattern labels exist. The dataset covers 15 cyclones in 2007–2015 and is too small and historically limited for operational forecasting claims.
