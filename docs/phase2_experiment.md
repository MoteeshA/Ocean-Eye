# CycloneAI phase 2: validation ablation

## Scope and split isolation

This experiment used the existing 9/3/3 whole-storm partition and did not modify or rebuild the scientific dataset. The original phase-2 ablation loaded train and validation partitions. A later accidental one-time evaluation loaded/scored the three former test storms; generated outputs were removed, but blinding is permanently compromised. Do not treat them as sealed or independent. Current handling is documented in [evaluation_protocol.md](evaluation_protocol.md).

Ready windows: 444 train, 145 validation. Models predict local tangent-plane displacement `[dx_east_km, dy_north_km]` and wind `[kt]` at +6, +12, +24 h. +48 h remains experimental and was not optimized or included in neural architecture selection. Evaluation reconstructs latitude/longitude and computes great-circle/Haversine errors. The displacement uses Earth radius 6371.0088 km, wrapped longitude difference, and mean-latitude cosine. The inverse uses anchor-latitude cosine; over these short forecast displacements it is an approximate inverse, while reported track error uses reconstructed coordinates and Haversine distance.

## Runtime and model designs

The repeatable environment uses Python 3.9.6 (arm64 macOS), PyTorch 2.2.2 and NumPy 1.26.4. All experiments explicitly used `torch.device("cpu")`; Apple MPS was available but not used, and CUDA was unavailable. Total recorded fitting time was 978 seconds (about 16.3 minutes), excluding data preparation and plotting.

All models use a 48-unit, one-layer GRU over four track frames, dropout, and a small forecast head. Track input has 11 per-frame quantities plus 11 train-normalized missingness indicators (22 channels): anchor-relative north/east km, wind kt, pressure hPa, interval north/east displacement, translation speed, heading sin/cos, wind tendency, and pressure tendency. The first frame has no preceding interval; those derived entries are marked missing rather than treated as zero motion.

Environment input has 19 summaries per timestep plus 19 missing indicators (38 channels). The environment branch is a compact MLP. Satellite inputs use a shared CNN with three physical channel values and three explicit validity-mask planes, then a small temporal GRU. Track-only, track+environment, track+satellite, and full models contain respectively 13,161; 22,445; 20,809; and 30,093 trainable parameters.

## Environmental feature definitions

All summaries use the existing geocropped source files without spatial or temporal interpolation.

- SST (°C): nearest native OISST crop cell to the IBTrACS center; crop-wide mean, minimum, maximum, population standard deviation; difference between mean values on either side of the native latitude-coordinate median; and equivalent difference across the longitude-coordinate median. These are broad crop summaries, not operational local gradients.
- NCEP winds (m/s): crop means of `u_wind` and `v_wind` at the closest supplied pressure coordinate to 850 and 200 hPa. Approximate shear is `mean(u200)−mean(u850)`, `mean(v200)−mean(v850)`, and the magnitude of those differences. It is a coarse environmental diagnostic, not a cyclone-core wind estimate.
- SLP (Pa): nearest native crop cell to the IBTrACS center, crop-wide mean, minimum, maximum, and population standard deviation.

Learned input median imputation, feature mean/standard deviation, target mean/standard deviation, and satellite channel mean/standard deviation use training storms only. Transformations do not update those statistics. Missing continuous features receive train-median imputation plus a binary missingness input. Invalid/missing satellite pixels are filled with normalized zero only while their separate mask plane remains false. Future target components use masks in both normalized loss components. Position and intensity losses are separately logged in normalized space and summed with equal weighting.

## Satellite audit and representation

Train sequences contribute 1,776 frame occurrences (887 under the daylight proxy and 889 at night); validation contributes 580 occurrences (287 day, 293 night). These counts include repeated observations where overlapping input windows reuse a frame. Raw mean valid pixels were approximately 100% for IRWIN and IRWVP. VSCHN raw-valid fractions were 100.00% in train day, 99.87% in train night, and 100.00% in both validation groups. Raw pixel validity alone does not establish meaningful visible illumination. Local solar time was approximated as UTC plus longitude/15, with 06:00–18:00 treated as daylight. The model's VSCHN mask is forced false at night using this rough proxy; source NetCDFs are unchanged. Consequently VSCHN is available in about 49.94% of all train frame-pixels slots and 49.48% in validation; no night frame is presented as visible imagery. This proxy ignores solar declination, equation of time, and cloud/scene-specific daylight, so its limitation is explicit.

The largest observed train/validation crop is 229×229. Smaller crops are copied pixel-for-pixel into the upper-left of the 229×229 padded array; only bottom/right padding is added, with mask false on padding. No image is stretched, interpolated, or regridded. Source coordinate arrays remain available through the NetCDF loader. The audit table is `artifacts/evaluation/satellite_validity.csv`.

## Training and evaluation protocol

Four model variants were trained for seeds 17, 42, and 73 using identical optimizer settings (AdamW, learning rate 0.001, weight decay 0.001), batch size 32, gradient norm clipping at 1, maximum 100 epochs, and validation early stopping with patience 12. The best validation-loss state is saved per seed. Normalized track and intensity masked MSE are logged separately. Architecture and optimization were fixed before comparing the three seeds; no test results were read. Checkpoints carry model/feature/channel configuration, train-only normalization, seed, and train/validation storm IDs. Existing checkpoint names are never overwritten; a run suffix is selected when needed.

## Validation results

Mean metrics averaged across three neural seeds; seed standard deviations are shown after `±`. Track percentiles and RMSE are in `artifacts/evaluation/ablation.csv`; per-storm metrics are in `ablation_per_storm.csv`.

| Model | +6 h mean km | +12 h mean km | +24 h mean km | +6 h wind MAE kt | +12 h wind MAE kt | +24 h wind MAE kt |
|---|---:|---:|---:|---:|---:|---:|
| Constant velocity | 34.19 | 67.97 | 141.06 | 6.28 | 11.89 | 22.11 |
| Position persistence | 91.14 | 181.83 | 355.79 | 6.28 | 11.89 | 22.11 |
| Tabular ridge | 35.21 | 74.70 | 169.29 | **6.02** | **10.20** | **17.13** |
| Track only | 35.33 ± 0.70 | 71.22 ± 2.04 | 153.35 ± 1.63 | 7.43 ± 0.44 | 10.84 ± 0.22 | 18.32 ± 0.23 |
| Track + environment | 41.50 ± 1.04 | 82.23 ± 1.02 | 166.18 ± 7.02 | 6.92 ± 0.44 | 10.53 ± 0.80 | 17.04 ± 1.02 |
| Track + satellite | 36.47 ± 0.65 | 72.65 ± 1.63 | 144.94 ± 3.29 | 7.55 ± 0.09 | 10.90 ± 0.21 | 18.34 ± 0.49 |
| Full multimodal | 42.42 ± 2.05 | 84.95 ± 2.92 | 163.07 ± 5.40 | 6.65 ± 0.50 | 10.35 ± 0.52 | 17.83 ± 0.61 |

Position results: no neural variant beats constant velocity in mean track error at any of the three primary horizons. Track+satellite is modestly better than track-only at +24 h (144.94 vs 153.35 km), but remains worse than constant velocity (141.06 km); at +6 h and +12 h it is also worse than track-only. Environmental features worsen the track-only mean at all three leads. The full model does not beat the physical position baseline.

Intensity results: tabular ridge remains best at all three horizons. Track+environment is marginally below ridge at +24 h (17.04 vs 17.13 kt), a difference much smaller than its across-seed standard deviation (1.02 kt) and not consistent across storms. No neural model establishes reliable intensity improvement over ridge.

Per-storm results vary. At +24 h, track+satellite beats constant velocity for HUDHUD (117.0 vs 132.0 km) but is worse for MEGH (149.5 vs 139.5 km) and SIDR (183.0 vs 156.5 km). The full model is especially poor on SIDR at this lead (241.3 km). There are only three validation storms, so aggregate and per-storm conclusions are preliminary.

## Reproduction and artifacts

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/ml/run_ablation.py --max-epochs 100 --patience 12 --batch-size 32 --seeds 17 42 73
```

- `artifacts/evaluation/ablation.csv`: aggregate validation metrics and between-seed standard deviations.
- `artifacts/evaluation/ablation_per_storm.csv`: SIDR, HUDHUD, MEGH results.
- `artifacts/evaluation/training_seeds.csv`: seed, best epoch, runtime, validation/train losses and parameter count.
- `artifacts/evaluation/satellite_validity.csv`: train/validation raw validity and daylight-proxy availability.
- `artifacts/training/training_curves.csv`: train/validation combined, track, and intensity losses by epoch.
- `artifacts/evaluation/{track_error_by_horizon,intensity_error_by_horizon,ablation_track,ablation_intensity,training_curves}.png`.
- `models/cycloneai_{track,track_env,track_sat,full}_seed*.pt`: best-validation checkpoints with train-only normalization and configuration.

No neural +48 h model was selected or evaluated. The former test partition was later accessed accidentally; see the status above and `docs/evaluation_protocol.md`.
