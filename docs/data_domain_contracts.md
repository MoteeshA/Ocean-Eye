# Ocean-Eye data domains

The globe and forecast screens must keep these domains separate:

| Domain | Source | Permitted claim |
| --- | --- | --- |
| `HISTORICAL_REPLAY` | Archived IBTrACS fixes and HURSAT imagery | Historical observation and the separately evaluated historical forecast. |
| `OFFICIAL_CURRENT_FIX` | Validated IMD/RSMC bulletin | Latest dated official center and reported intensity; only while the feed is current. |
| `LAST_KNOWN_OFFICIAL_FIX` | Earlier validated IMD/RSMC bulletin | Last known position, explicitly marked stale. |
| `EXPERIMENTAL_SATELLITE_CANDIDATE` | INSAT-3DS TIR1 numerical image screen | An organized cold-cloud candidate for review, never an official fix or a validated cyclone forecast. |

The globe marker adapter requires a domain for every displayed marker. An INSAT candidate remains in the candidate domain even when it is spatially and temporally associated with an official bulletin. Official forecast points remain IMD/RSMC guidance, not Ocean-Eye output. OISST and GFS values describe environmental context; GFS is model guidance. Decorative cyclone video and 3D relief are visualizations, not additional observations. The historical forecasting model is not run on live input because its training and calibration do not validate that use.

The expanded multi-basin historical catalog proposed for a later phase must remain separate from the 15-storm North Indian Ocean research and model evaluation set. Adding archive records cannot change model training, validation, or reported metrics.
