# NRT gap closure review

**Reviewed:** 25 September 2026  
**Scope:** NRT forecast, recent observed track history, and numerical IR/3D structure. Historical Replay, its datasets, and trained models are unchanged.

## Result

The NRT screen now distinguishes the CycloneAI model state from official operational guidance. It states that the CycloneAI NRT model is withheld pending validation; when available, RSMC forecast points remain displayed as **OFFICIAL RSMC FORECAST · NOT CYCLONEAI**. This is the only forecast that can presently be shown without conflating a government forecast with this research prototype.

No CycloneAI NRT forecast was enabled. Historical Replay consumes a fixed, aligned feature contract built from HURSAT, IBTrACS, OISST, and NCEP/NCAR data. The current NRT feeds have different spatial/temporal resolution and semantics: an IMD bulletin fix, daily OISST, GFS forecast fields (not NCEP/NCAR reanalysis), and rendered GIBS imagery. The historical model has not been validated against these inputs. Substituting them or presenting a motion extrapolation as a CycloneAI forecast would create an unsupported result. The UI continues to disclose the no-go state.

## Remaining data constraints

- **Recent observed fixes:** the live bulletin adapter returns the latest official fix and retains source/issue timestamps. The IMD site has an official RSMC bulletin archive, but its archive is paginated and its file links were not reliably retrievable in this environment. No archive points are inferred from movement text or from forecast-table rows. Until archive retrieval and storm identity/time matching can be verified, the NRT interface must not draw a fabricated past track.
- **Numerical Himawari IR:** NOAA's public `noaa-himawari9` S3 bucket was reachable without an account. It contains current `HS_H09_..._B13_FLDK...DAT.bz2` products; a current-day listing was verified directly. JMA documents HSD as segmented binary, calibrated data on a normalized geostationary grid. This is a viable account-free source, unlike a MOSDAC-dependent path.
- **Decoder/runtime gap:** the project runs Python 3.9 and has no HSD decoder installed. The available runtime includes `h5py` and `xarray`, but HSD is not NetCDF/HDF5; treating the binary segments as image pixels would not yield correctly calibrated or geolocated brightness temperatures. Current Satpy releases require newer Python (current release metadata lists Python >=3.11), so adding it directly to this runtime is not a safe quick fix. The Himawari numerical IR/3D view remains disabled until a compatible decoder, segment assembly, calibration, geolocation, and end-to-end NIO checks are in place.

## Scientific meaning of 3D

Calibrated Himawari Band 13 brightness temperature can support a geolocated 2D IR field and an explicitly **derived display relief** for a 3D view. It does not by itself provide physical cloud-top height or a measured volumetric cloud structure. Any future NRT 3D surface must label vertical relief as a visualization of brightness temperature unless a validated cloud-top-height product is also integrated.

## Official references checked

- [IMD/RSMC bulletin archive](https://rsmcnewdelhi.imd.gov.in/report.php?internal_menu=MzQ%3D) lists yearly bulletin archives; [the RSMC bulletin archive table](https://rsmcnewdelhi.imd.gov.in/archive-information.php?internal_menu=Mg%3D%3D&menu_id=Mg%3D%3D) is paginated.
- [NOAA Registry of Open Data: JMA Himawari-8/9](https://registry.opendata.aws/noaa-himawari/) documents the public S3 buckets, no-account access, update cadence, and attribution requirements.
- [JMA Himawari Standard Data User's Guide v1.3](https://www.data.jma.go.jp/mscweb/en/himawari89/space_segment/hsd_sample/HS_D_users_guide_en_v13.pdf) documents the 10-minute full-disk cadence, band resolution, geostationary projection, segmented filenames, and binary header/data-block format.
- [Satpy package metadata](https://pypi.org/project/satpy/) currently requires Python >=3.11; project runtime is Python 3.9.

## Completion boundary

The UI now makes the forecast no-go and official forecast source distinction explicit. The account-free HSD source is confirmed, but numerical NRT IR/3D and a multi-fix observed history are **not complete** because their required processing/retrieval paths could not be safely verified here. The correct next implementation step is a separately validated HSD decoder and archive adapter; neither should feed the historical model without a new out-of-sample validation study.
