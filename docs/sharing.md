# CycloraAI sharing and advisory context

CycloraAI shares a typed, source-labelled snapshot. The browser builds it from the currently displayed record; it does not generate meteorological claims. The card shows domain/status, observation or valid time, position, reported wind/pressure, source, and a domain-specific caution. A missing value remains “Not available.”

## Supported share domains

| Domain | Data | Link | Caution |
| --- | --- | --- | --- |
| Historical catalog | NOAA/NCEI IBTrACS v04r01 observed fix | `?catalog=<SID>&fix=<index>` | Historical, not a current alert |
| Historical research replay | Existing CycloraAI historical anchor | `?research=<storm_id>&time=<anchor>` | Research, not an official forecast |
| Official current observation | Validated IMD/RSMC fix | `?nrt=<provider_id>` | Follow official authorities for safety |
| Official last-known observation | Validated but stale IMD/RSMC fix | `?nrt=<provider_id>` | Explicitly not the current position |
| Official RSMC forecast | Forecast point in a current bulletin | `?nrt=<provider_id>&forecast=<valid_time>` | Forecast valid time is separate from observation time |

Experimental INSAT disturbance candidates cannot be shared as official cyclone information. A forecast from a stale bulletin is not offered for sharing. The app does not share invented regions, impacts, landfall, warning levels, or CycloraAI live predictions.

On opening an NRT link, the app fetches the latest provider response and reevaluates the system's freshness. If the shared system or forecast valid time is absent, the monitor says so; the URL is not treated as a frozen current-state snapshot. Historical links restore the archived observation or research anchor. Invalid research anchors fall back to the selected storm's normal replay position.

The preview offers Web Share when available, Copy Link, Copy Summary, and a downloadable PNG information card. The PNG is a visual copy; the URL and official source remain available in the interactive preview. Official advisory links render only for HTTPS `imd.gov.in` hosts (including subdomains) and open in a separate tab. If the bulletin URL is missing or does not pass this check, the UI says the link is unavailable.

The monitor's safety message directs users to the latest IMD/RSMC advisory for warnings and decisions. Provider freshness and official forecast ownership remain visible in the NRT view. This app is an informational research interface, not an emergency warning service.
