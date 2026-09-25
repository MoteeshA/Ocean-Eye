# Phase 5A — Tropical-cyclone pattern taxonomy review

## Scope and data boundary

This review asks what “pattern” can mean for this HURSAT-B1 v06 / IBTrACS v04r01 development set. The methodological audit uses only the nine `train` storms (498 observations). It does not inspect confirmation-validation or compromised former-test measurements. It does not change `observations.csv`, train a classifier, or select a forecasting model.

## Established terms are different kinds of targets

| Concept | Scientific meaning | What this project has |
|---|---|---|
| Satellite structural pattern | Organization and placement of cloud/convective features around the circulation center | IRWIN, IRWVP, and usually VSCHN images; no preserved human pattern annotation |
| Intensity category | A wind-based operational category under a specified agency scale and averaging period | Best-track wind/pressure with provenance; selected wind source is New Delhi for most rows and USA for the rest |
| Lifecycle / organization state | A time-evolving state such as developing, steady, weakening, or an explicitly defined genesis/decay stage | Track observations support retrospective tendencies, but no lifecycle labels are present; such a state needs a temporal rule and past-only windows |
| Eye detection | Evidence that the cloud field has an eye / eyewall structure | Continuous HURSAT ARCHER eye probability, eyewall completeness and related eye metrics; not an independent human label |

These concepts are correlated but are not interchangeable. A high intensity category does not itself establish an eye pattern, and an eye-detection score is not a broad morphology taxonomy.

## Established satellite taxonomies

The Dvorak method is an intensity-analysis technique that first interprets satellite cloud patterns, then applies measurements and rules to derive a T-number/current-intensity estimate. NOAA’s description lists curved band, shear, eye, central dense overcast (CDO), embedded center and central cold cover patterns. The conventional four Dvorak patterns described in the meteorological literature are shear, curved band, CDO and eye. Their qualitative distinctions include convection displaced from the low-level center (shear), a spiral band that curves toward but does not close around the center (curved band), a dense central cloud shield without a resolvable eye (CDO), and a convective ring enclosing a warmer eye (eye). See [NOAA/AOML Dvorak FAQ](https://www.aoml.noaa.gov/hrd/tcfaq/H1.html), [Lander 1999](https://journals.ametsoc.org/view/journals/mwre/127/1/1520-0493_1999_127_0137_atcwav_2.0.co_2.xml), and [Zhou et al. 2022](https://journals.ametsoc.org/view/journals/mwre/150/6/MWR-D-21-0239.1.xml).

The **Cyclone Center** project used expert-designed, crowd-annotated satellite classes including eye, embedded center, curved band, shear and an `other` category. Its paper reports appreciable disagreement among annotators, especially for shear and weak/ambiguous scenes; that reinforces the need for annotation definitions and agreement review rather than visual guesswork ([AMS paper](https://journals.ametsoc.org/view/journals/bams/96/4/bams-d-13-00152.1.xml)). That label set is not present in CycloneAI’s local metadata.

## What ARCHER and Objective Dvorak mean here

HURSAT-B1 v06 preserves ARCHER measurements including `eye_prob`, `eye_comp`, `rad_eye`, `eye_conf`, ring/combination scores and eye/eyewall brightness temperatures. NOAA defines `eye_prob` as an eye probability based on confidence and ring scores; `eye_comp` is the fraction of the eyewall meeting a temperature-contrast criterion. NOAA describes completeness above 0.9 as an indication of a strong eye, not a complete morphology taxonomy ([HURSAT v06 documentation](https://www.ncei.noaa.gov/sites/default/files/2021-08/HURSAT-Documentation-v6-b1.pdf), [HURSAT product page](https://www.ncei.noaa.gov/products/hurricane-satellite-data)). ARCHER was designed to objectively locate rotational centers and characterize eye signatures; it does not output validated labels for shear, CDO, curved band or lifecycle stage ([Wimmers & Velden 2010](https://journals.ametsoc.org/doi/10.1175/2010JAMC2490.1)).

`hursat_odt84` is an intensity estimate from an older Objective Dvorak fit, not a class code. HURSAT documentation states that it uses eye/eyewall brightness temperatures and can be inaccurate when eye completeness is low. Modern ADT documentation likewise describes an intensity-estimation algorithm using IR imagery and cloud-pattern logic, not an independent morphology ground-truth label ([NOAA NCEI ADT-HURSAT](https://www.ncei.noaa.gov/products/advanced-dvorak-technique-hurricane-satellite)).

Current operational-product context: NOAA NESDIS announced that its manual Satellite Analysis Branch Dvorak bulletins for the North Indian Ocean ended on 10 September 2026. This does not invalidate the established taxonomy or the historical HURSAT fields, but it means those bulletins are not an ongoing label feed for this project ([NOAA NESDIS notice](https://www.nesdis.noaa.gov/news/termination-of-satellite-analysis-branchs-manual-dvorak-estimates)).

One published global HURSAT eye climatology compared ARCHER thresholds with Cyclone Center classifications and found its highest reported skill score (0.75) at `eye_prob > 5%` and `eye_comp > 95%`. The threshold is therefore a reproducible **eye-support proxy** with known disagreement—not ground truth, and not a universal performance guarantee for this NIO subset ([Kossin et al. 2018](https://journals.ametsoc.org/view/journals/mwre/146/7/mwr-d-17-0343.1.xml)).

## Candidate terms considered

- **Eye present / no-eye signal:** a limited, image-structure target is derivable as a conservative ARCHER proxy with an ambiguous state. It must be named as a proxy and cannot be evaluated as independent truth using the same ARCHER measurements.
- **Organized morphology (eye/CDO/curved band/shear/embedded/other):** scientifically recognizable, but no direct labels or stored ODT pattern codes are available. ARCHER eye metrics cannot fill in the other classes. Do not infer them from wind, ODT intensity, or visual impression.
- **Development / organization state:** not one universal Dvorak visual class. Any new tendency/stage label would need a versioned temporal definition, strictly past-only history, missing-history handling and storm-grouped validation. No such label is adopted here.
- **Intensity category:** could be constructed separately from best-track winds when the agency/time-averaging convention is fixed. This is not structural-pattern classification. IBTrACS notes that wind averaging periods vary by source; the local derived wind uses `NEWDELHI_WIND` for 422/498 training observations and `USA_WIND` for 76/498, so one set of thresholds cannot simply be applied to every row ([IBTrACS v04r01 column documentation](https://www.ncei.noaa.gov/sites/g/files/anmtlf171/files/2025-02/IBTrACS_v04r01_column_documentation.pdf)). India Meteorological Department categories are defined on their wind convention; see its [cyclone FAQ](https://rsmcnewdelhi.imd.gov.in/images/pdf/faq.pdf). Keep intensity as a distinct future task.

## Taxonomy decision

For Phase 5A, adopt **only a proposed three-state ARCHER eye-proxy target**: eye-supported, low-eye-signal, and ambiguous/exclude. Retain ARCHER probability/completeness as continuous measurements in the proposal. Do not call this a complete cyclone-pattern classifier or a validated eye/no-eye truth set. The more ambitious Dvorak/Cyclone Center morphology taxonomy is rejected for this dataset until it has an explicit annotation source/protocol and inter-annotator agreement evidence.

No classifier is trained in Phase 5A.
