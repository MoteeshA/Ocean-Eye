# Evidence-bounded cyclone explanation

CycloraAI's Explain This Cyclone action is a user-triggered summary of a strict structured evidence contract. It is available for selected archived observations, CycloraAI historical research output, validated official current/last-known fixes, and separately selected official forecast points. Experimental INSAT candidate detections do not receive a public explanation action.

## Data and safeguards

- The browser submits only the selected evidence fields to `POST /api/explain`. It does not send satellite pixels, credentials, or the full application state.
- The backend accepts typed fields with bounds and rejects unknown keys. Historical research actual outcomes are accepted only after the user has revealed them; catalog explanations cannot include forecasts. Observed official positions cannot be mixed with forecast positions.
- The API key, if configured, is read only by the backend from `OPENAI_API_KEY`; it is never sent to the browser. Requests use the OpenAI Responses API with strict JSON Schema output, `store: false`, and a 12-second timeout.
- Model prose may not contain numerals, so measurements, coordinates, and times remain application-rendered evidence. Malformed, ungrounded, stale-present-tense, timed-out, rejected, or unavailable model output falls back to deterministic text.
- Attribution (“AI-generated” or “Deterministic summary”) and source are rendered by the application outside the generated text. Explanations are not warnings, safety advisories, official forecasts, or CycloraAI NRT forecasts.
- Environmental model guidance is excluded from the first version of explanation context to prevent it being misrepresented as cyclone observations. Satellite imagery is also excluded.

## Configuration

Without `OPENAI_API_KEY`, the feature remains usable with deterministic summaries and a visible notice that AI generation is unavailable. For model selection, set `OPENAI_EXPLANATION_MODEL`; the default is `gpt-4.1-mini`. OpenAI API usage may incur charges under the configured account. Do not commit keys to the repository.

## Supported domains

| Domain | Input | Explicit limitation |
|---|---|---|
| Historical observation | selected IBTrACS catalog point | archival record, not current activity |
| Historical research | selected training/evaluation replay anchor and model output | research forecast, not official guidance |
| Official current | validated IMD/RSMC fix | follow official authorities for warnings |
| Official stale | validated but stale last-known IMD/RSMC fix | never described as the current position |
| Official forecast context | one official RSMC forecast point | official guidance, not a CycloraAI forecast |

No explanation is generated for experimental satellite candidates. Share cards remain deterministic and do not call the AI endpoint.
