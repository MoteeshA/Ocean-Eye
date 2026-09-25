# Phase 5A — Pattern-label signal audit

## Audit boundary

All counts and the derived proposal below use only the nine `train` development storms from `observations.csv`: 498 observations. Validation storms (reserved as confirmation data) and the compromised former-test storms were excluded before label metrics were used. The audit did not read sequence future targets. Existing `observations.csv` was not edited. The candidate rule and gallery are diagnostics, not selected/model-validated labels.

## Available signals and missingness

| Signal | Availability in training observations | What it can support | Caveat |
|---|---:|---|---|
| ARCHER `hursat_eye_prob_pct` | 325/498 (65.3%); 173 missing/sentinel | Eye-probability signal, percent-scaled in project index | Algorithm metric, not human ground truth; calculated from ARCHER image analysis |
| ARCHER `hursat_eye_completeness` | 338/498 (67.9%); 160 missing/sentinel | Continuous eye/eyewall completeness signal | High completeness supports a strong-eye interpretation; lower values alone do not prove no eye |
| Both ARCHER eye metrics | 325/498 (65.3%) | Reproducible two-metric proxy rule | 173 observations cannot be assigned a proxy state from this pair |
| HURSAT `hursat_odt84` | 338/498 (67.9%); 160 missing/sentinel | Older objective Dvorak intensity estimate | Not a pattern class; dependent on eye/eyewall brightness temperature and less reliable when eye completeness is low |
| Best-track wind | 498/498 | Continuous intensity; potential separate intensity target | Source is `NEWDELHI_WIND` for 422 and `USA_WIND` for 76. These have different wind averaging periods; provenance must remain attached |
| Best-track pressure | 498/498 | Continuous intensity-related measurement | Not a structural-pattern label; pressure/wind relationship varies by storm size and basin |
| IRWIN / IRWVP | 498/498 have a channel with valid pixels; 6 observations have at least one partial/missing channel quality flag | Satellite morphology review | IR brightness temperatures are actual measurements but do not directly name a morphology class |
| VSCHN visible | 497/498 have valid pixels; daytime-usable under the project’s rough local-solar proxy: 246/246 day observations | Daylight morphology review | A visible field at night is not meaningful visible structure. Day/night proxy uses UTC + longitude/15 and 06–18 local hours; it omits solar declination/equation of time |

Training-observation day/night counts under that same approximate proxy are 246/252. Raw visible values exist in 251/252 night observations but are excluded from daytime interpretation. This is a visibility limitation, not a nighttime pattern label.

### Continuous metric summaries

For the 325 training rows with valid eye probability, `hursat_eye_prob_pct` has median 9.68%, interquartile range 2.76–41.13%, and range 0.04–100%. For the 338 rows with valid eye completeness, the median is 0.062, interquartile range 0–0.774, and range 0–1.0. The 338 valid `hursat_odt84` values range from 3.71 to 6.89 (median 4.49). These continuous values should be retained; binning them discards information.

Best-track wind is complete on the 498 training rows (15–127 kt; median 35 kt). Of 422 `NEWDELHI_WIND` rows, the IMD wind-category counts are: depression 96, deep depression 54, cyclonic storm 96, severe cyclonic storm 58, very severe cyclonic storm 74, extremely severe cyclonic storm 42, and super cyclonic storm 2. The two-example top category and the 76 `USA_WIND` rows are reasons not to force one complete intensity-category target here. These are counts for a *separate intensity task*, not pattern classes.

## Proposed eye-proxy label availability

The candidate rule is versioned `archer_eye_proxy_v1` and intentionally conservative:

1. `EYE_PRESENT_PROXY` when `eye_prob > 5%` **and** `eye_comp > 0.95`.
2. `NO_EYE_SIGNAL_PROXY` when both are low: `eye_prob <= 5%` **and** `eye_comp <= 0.90`.
3. `AMBIGUOUS` for threshold disagreement, intermediate/borderline completeness, or either missing/sentinel metric.

The first conjunction reproduces the threshold with the best reported skill against Cyclone Center in the global HURSAT eye-climatology study (skill 0.75 on that comparison set). The low/low state is a deliberately cautious local “no eye signal” proxy using NOAA’s description that completeness above 0.9 indicates a strong eye. Its specificity is **not** separately validated in this North Indian Ocean sample. All proxy names are explicit; `NO_EYE_SIGNAL_PROXY` does not assert physical absence of an eye.

| Proposed state | Count | Share of all 498 training rows | Share of the 325 rows with both metrics |
|---|---:|---:|---:|
| `EYE_PRESENT_PROXY` | 56 | 11.2% | 17.2% |
| `NO_EYE_SIGNAL_PROXY` | 114 | 22.9% | 35.1% |
| `AMBIGUOUS`, both metrics present | 155 | 31.1% | 47.7% |
| `AMBIGUOUS`, missing at least one metric | 173 | 34.7% | — |
| **Total ambiguous / excluded from supervised fitting** | **328** | **65.9%** | — |

Thus only 170/498 (34.1%) receive a non-ambiguous proxy state. The positive proxy class is small and uneven, and ARCHER label signal is absent for about one third of this training subset.

## Per-storm distribution

Each cell is a count of training observations. Ambiguous includes both threshold ambiguity and missing metrics.

| Storm | Total | Eye-present proxy | No-eye-signal proxy | Ambiguous | Of ambiguous: missing metrics |
|---|---:|---:|---:|---:|---:|
| AILA | 29 | 3 | 6 | 20 | 8 |
| ASHOBAA | 49 | 2 | 19 | 28 | 17 |
| CHAPALA | 61 | 30 | 11 | 20 | 5 |
| GONU | 63 | 9 | 16 | 38 | 20 |
| KOMEN | 60 | 2 | 11 | 47 | 13 |
| LAILA | 41 | 0 | 8 | 33 | 28 |
| MADI | 63 | 4 | 15 | 44 | 25 |
| NARGIS | 69 | 3 | 11 | 55 | 33 |
| PHET | 63 | 3 | 17 | 43 | 24 |
| **Total** | **498** | **56** | **114** | **328** | **173** |

Eye-positive examples are dominated by CHAPALA (30/56). LAILA has no positive proxy examples; five other storms have only 2–4. Random frame splits would hide this storm dependence and overstate the amount of independent evidence.

## Diagnostic visual gallery

The gallery is mechanically sampled from training-only rows by proxy state. It displays source IRWIN and IRWVP fields and displays VSCHN only when present and in the rough daytime window. The overlays report storm, UTC time, candidate proxy, source metrics and ODT intensity estimate. Display scaling is for viewing; it does not modify source NetCDFs. No label was changed after looking at the images.

![Training-only ARCHER proxy examples](figures/pattern_label_gallery.png)

The gallery is for a sense check only. It cannot validate the proxy or promote its labels to human ground truth.

## Other candidate-task counts

- **Dvorak/Cyclone Center morphology classes:** 0 observations have a direct pattern class in the local metadata. IR/WV are present on all rows and visible is usable during approximate daytime, but image availability is not annotation availability.
- **Development/organization-state labels:** 0 direct labels. A future change/intensification state could be defined from historical track trends, but it would be a temporal derivative with a required past-history window and should not be given to a single-frame classifier as a label without a registered rule.
- **Wind intensity categories:** 422 rows have source-consistent `NEWDELHI_WIND` values and can be categorized under IMD criteria; 76 rows use `USA_WIND` and a different averaging period. This produces small tail classes (2 super cyclonic storm cases) and is intensity classification, not structural classification.

## Interpretation

ARCHER is the only currently available structured signal that supports a reproducible eye-specific proxy. It cannot label the wider Dvorak family. The eye proxy is suitable for a later **feasibility experiment only if** its label-source dependency is explicit, only image channels are inputs, ambiguous cases remain excluded, and evaluation is by storm. It is not yet a validated SIH pattern target; independent expert/Cyclone Center style labels or an external validation set are needed before claiming eye detection accuracy.
