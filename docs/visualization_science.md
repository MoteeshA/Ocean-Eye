# Satellite visualization science

## Source fields

The API serves actual NOAA HURSAT-B1 v06 `IRWIN`, `IRWVP`, and `VSCHN` source fields, preserving the observation timestamp, latitude/longitude coordinates, native grid dimensions, channel, source, units, and finite-pixel mask. No meteorological frames are synthesized or temporally interpolated. `VSCHN` may be absent or scientifically unusable at night; the service returns a missing-channel error instead of substituting a field.

The API emits float32 little-endian values with non-finite values replaced by zero only in the transport buffer; a separate bit-packed mask identifies invalid cells. Values are zlib-compressed and base64-encoded. Decode values to the supplied shape, and unpack the mask using little bit order. Display ranges are visualization defaults, not data clipping: IRWIN 190–310 K, IRWVP 190–270 K, and VSCHN 0–1 in source reflectance units where applicable. The NetCDF source remains unchanged.

## Four-frame timeline

Each replay includes the true indexed timestamps/sample IDs at t−18 h, t−12 h, t−6 h, and t. These are observations rather than interpolated images. Animation may transition visually between frames, but must not imply newly measured intermediate observations.

## Relative 3D IR structure

For valid IRWIN brightness temperature `T` in kelvin, the service computes:

`structure_index = clip((280 K - T) / 80 K, 0, 1)`

Pixels at or warmer than 280 K map to 0; pixels at or colder than 200 K map to 1; values between map linearly. Missing pixels remain masked. Colder measured brightness temperatures therefore produce a higher relative surface value. This is a deterministic visualization transform, not a retrieval of physical cloud-top height. The API preserves raw IRWIN values for inspection. Scale choices 1×, 5×, 10×, and 20× are visual exaggeration of a unitless index only.

In Scientific mode, display color follows a fixed blue→cyan→green→yellow→orange→red palette from index 0 to 1. Immersive mode uses a dark-ocean-to-white cloud-top palette derived from the measured IRWIN brightness temperature (colder is brighter) and creates a tall, smoothed CGI canopy from the same relative index. The canopy and immersive relief use masked 9×9 display smoothing to soften the native grid; hover readouts and the coldest-pixel callout continue to use unsmoothed source-grid values. Immersive mode adds an animated, stylized ocean shader beneath the cloud field, plus fast liquid-like ripples and spiral flow bands that flow around the stationary storm surface. The full measured cloud field does not rotate. The bands and ripples are CGI styling rather than measured cloud behavior; the animation is not observed cloud evolution, wind, or a sequence of measured frames. The decorative water is not a measured wave field. None of these effects changes source pixels, readouts, or model inputs. The cloud field beneath the styling is based on real historical satellite measurements, not a photograph or atmospheric volume retrieval. The renderer does not identify the eye or eyewall, and neither mode establishes physical cloud-top height.

Immersive styling remains a rendering choice driven by real fields; it must not be presented as a current satellite photograph, a forecast, or physical cloud height.
