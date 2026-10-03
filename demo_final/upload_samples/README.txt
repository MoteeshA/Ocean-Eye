OCEAN-EYE UPLOAD TEST PACK

Open Ocean-Eye > Intelligence, then use “Choose satellite image or data file”.

FILES 01–03: PNG visual-review samples
- These verify image upload, preview, metadata storage, and sequence replay.
- A PNG is not calibrated Kelvin data, so Ocean-Eye correctly does not claim cyclone detection or model inference from it.

FILES 04–06: calibrated HURSAT NetCDF IR samples
- These verify numerical Kelvin decoding, geolocation, cloud-temperature statistics, local preview creation, candidate screen, and the existing research eye-signal proxy input contract.
- Upload in number order to test step-by-step frame replay.
- Observation times are embedded in each NetCDF file.

EXPECTED RESULT
- Every file appears in Observed sequence.
- PNG: VISUAL REVIEW ONLY.
- NetCDF: source, time, K units, shape, valid pixels, brightness-temperature summary, and pipeline status are shown.
- Replay enables after two uploads and advances one frame at a time.

Scientific scope: These are archived research frames. They are not current observations or operational warnings.
