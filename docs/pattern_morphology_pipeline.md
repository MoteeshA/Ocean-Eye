# Multiclass morphology classifier: label and training workflow

Ocean-Eye now has an end-to-end **label ingestion, crowd-consensus, storm-grouped training, validation, and HURSAT inference path** for seven image-pattern classes: `EYE`, `EMBEDDED_CENTER`, `CDO`, `CURVED_BAND`, `SHEAR`, `POST_TROPICAL`, and `NO_STORM`.

## Source boundary

The current local archive does not contain independent multi-class morphology labels. Its ARCHER metrics can support the existing binary eye-signal proxy only; they are never turned into seven-class truth. The model is therefore intentionally **not trained or advertised as ready** until independent labels are imported. In NRT/INSAT and uploads, the model is withheld because a HURSAT-trained result has not been validated for transfer.

## Annotation guide (draft, requires meteorologist review)

Use the image and its contemporaneous center context only. Do not infer a pattern from wind category or a later frame. Select the dominant visible structure, or use `NO_STORM` if the image does not show a tropical-cyclone cloud pattern.

| Label | Operational annotation cue |
|---|---|
| `EYE` | A distinct relatively warm eye is enclosed by a surrounding cold eyewall. |
| `EMBEDDED_CENTER` | The low-level center can be located but is embedded within deep central cloud; no distinct eye is resolved. |
| `CDO` | Broad, dense central overcast obscures the center and lacks a resolved eye or a clearly dominant open band. |
| `CURVED_BAND` | A curved convective band wraps toward the center but remains open rather than enclosing it. |
| `SHEAR` | Deep convection is visibly displaced from the low-level circulation center. |
| `POST_TROPICAL` | The system has lost tropical cloud organization and shows a post-tropical/extratropical structure. |
| `NO_STORM` | No coherent tropical-cyclone cloud system is identifiable in the frame. |

These are a versioned project annotation guide, not an official Dvorak intensity analysis. If two classes remain plausible, record the best-supported choice consistently across raters; the consensus posterior and quorum rules retain uncertainty. Have a meteorologist review this guide before launching a large annotation campaign.

The available NOAA Cyclone Center paper documents expert-designed crowd labels and an expectation-maximization consensus method; it suggests about ten classifications per image. The public Cyclone Center archive does not provide a downloadable project-label export. The public NOAA ADT-HURSAT Google archive does expose downloadable algorithmic `Scene` labels. A separate six-class model is now trained from these labels; its balanced validation accuracy is 35.6% over 80 scenes from three storms, so it is displayed as low skill and is not a substitute for independent seven-class human labels. Neither source is silently substituted for human image labels.

## Import labels

Create CSV rows keyed to Ocean-Eye's manifest `sample_id`. Do not label from forecast, wind, ARCHER probability, or the displayed model output. Each image should have at least ten independent ratings. Use `data/metadata/pattern_annotations_template.csv` as the header:

```csv
sample_id,annotator_id,label
2007151N14072_20070531T0600Z,expert_01,EYE
2007151N14072_20070531T0600Z,expert_02,EMBEDDED_CENTER
```

Allowed labels are the seven uppercase classes listed above. `annotator_id` should be a stable pseudonym, not an email address. Duplicate votes by one annotator for one frame, unknown sample IDs, and any row from the compromised former-test partition are rejected.

Run aggregation:

```bash
python scripts/classification/aggregate_pattern_labels.py annotations.csv \
  --output data/metadata/pattern_labels_crowd_consensus.csv
```

This writes per-class soft posterior probabilities and a hard consensus label only when at least ten ratings exist, the top posterior is at least 0.65, and its margin over the next class is at least 0.15. Other scenes remain `AMBIGUOUS`. The Dawid–Skene posterior is a consensus estimate, not truth; the probability columns preserve disagreement.

## Train and evaluate

```bash
python scripts/classification/train_pattern_morphology.py
```

The trainer requires at least 20 quorum-supported scenes in each class across at least three training storms per class. It extracts IR-only radial and azimuthal features from the exact geolocated HURSAT `IRWIN` 229×229 crop. It never reads ARCHER, intensity, or future fields. It performs leave-one-training-storm-out cross-validation, reports validation-storm confirmation separately, refuses the held-out former-test partition, and writes the model and evaluation JSON only if eligibility checks pass.

The API exposes `/api/classification/morphology/status` and adds a seven-class result to verified historical HURSAT inference only when the fitted artifact exists. Returned class scores are uncalibrated. The feature baseline must still show useful per-class and per-storm skill before it should be considered for broader use. No current INSAT prediction is enabled by this work.

## Remaining evidence needed

- Obtain a lawful export of Cyclone Center labels, or collect expert labels under a documented annotation protocol.
- Build the minimum seven-class coverage above and review disagreement/ambiguous scenes.
- Run the grouped training and report metrics; tune only on development folds.
- Obtain an untouched independent test set for final claims. The repository's former test partition is compromised and stays excluded.
- Collect expert-annotated INSAT-3DS scenes and evaluate separately before enabling any NRT/INSAT inference.

The workflow is complete; a trained, independently validated seven-class model is not currently available because its required ground-truth labels are not in the project or in a public export.

## 2026-09-30 update

Consensus is fitted separately for each storm to prevent validation annotations from influencing training consensus. The trainer requires `dawid_skene_storm_isolated_v2` labels and at least 20 training scenes across three storms per class. Exact-byte matching enables supported archive uploads; generic INSAT/image uploads are not assigned unsupported model classifications. See [current implementation evidence](GAP_CLOSURE_2026-09-30.md).
