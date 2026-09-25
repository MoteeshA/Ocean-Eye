# Pattern-label source review

## What the selected source provides

NOAA HURSAT-B1 v06 includes ARCHER eye-analysis measurements in addition to imagery. The source NetCDFs have fields such as `eye_prob`, `eye_comp`, `rad_eye`, `rad_eyewall`, `eye_conf`, and `odt84`. The sample index retains `eye_prob`, `eye_comp`, and `odt84` as separate numeric fields when present; other source fields remain in the original HURSAT NetCDFs. Coverage for `eye_prob` is summarized in `dataset_statistics.csv`.

NOAA’s [HURSAT v06 documentation](https://www.ncei.noaa.gov/sites/default/files/2021-08/HURSAT-Documentation-v6-b1.pdf) defines `eye_prob` from the confidence and ring scores, and `eye_comp` from the fraction of the eyewall with temperatures 10–20 K colder than the warmest eye temperature. The documentation describes `eye_comp > 0.9` as an indication of a strong eye, and warns that `odt84` can be inaccurate when eye completeness is low. These are objective source-derived measurements, with limitations; they are not validated labels for a full morphology taxonomy.

NOAA’s [ADT-HURSAT product](https://www.ncei.noaa.gov/products/advanced-dvorak-technique-hurricane-satellite) provides intensity-related fields (such as current intensity and wind estimates) but does not provide the project’s proposed visual-pattern classes such as curved band, shear pattern, or central dense overcast.

## Decision for this dataset

- Preserve ARCHER eye measurements and ODT84 as separate auxiliary source variables. `observations.csv` keeps `pattern_label` empty; a separate Phase 5A proposal applies a published eye-proxy threshold only to training observations and retains ambiguous cases. It is not a validated ground-truth label. See [the Phase 5A taxonomy](../../docs/pattern_taxonomy.md) and [audit](../../docs/pattern_label_audit.md).
- Do not infer broad morphology classes from storm intensity, ODT84, or eye probability. The proposed eye proxy is limited to eye-related ARCHER evidence and is not a class taxonomy.
- Keep IBTrACS best-track winds/pressure as the documented reference targets. HURSAT archives use older IBTrACS center provenance (`v03r08` or `v03r09` in these files); our track references use v04r01.
- Before a classifier can be trained or evaluated as eye detection, the proxy target needs independent validation. A broader classification dataset needs trained annotators or a validated algorithm, class definitions for ambiguous/no-eye cases, agreement/uncertainty measures, and storm-level evaluation.
