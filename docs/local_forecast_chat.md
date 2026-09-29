# Local forecast chat

CycloraAI includes an evidence-bounded chat inside each **Explain this cyclone** panel. The backend sends the selected panel's structured observation or forecast evidence, the current question and at most eight recent chat turns to a local Ollama server. It does not give the model access to the filesystem, provider credentials, tools, arbitrary URLs or the wider NRT cache.

## Local setup

The verified development setup uses Ollama with `qwen2.5:1.5b`:

```bash
brew install ollama
brew services start ollama
ollama pull qwen2.5:1.5b
```

Defaults are listed in `.env.example`:

```text
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:1.5b
```

Set `OLLAMA_DISABLED=1` to disable local inference. The API then returns a deterministic answer assembled from the selected evidence, so the UI remains usable without a model.

## API contract

- `GET /api/chat/status` reports configuration and the last local inference result without contacting Ollama.
- `POST /api/chat` accepts one strict `ExplanationContext`, a question of at most 600 characters and up to eight bounded conversation turns.
- Responses identify `provider` as `ollama` or `deterministic`, include the local model name when used, and retain the research/official source distinction.

The local prompt treats evidence fields as untrusted data and prohibits invented observations, forecast points, future imagery, probabilities, impacts and safety instructions. A server-side validator rejects unsupported certainty or safety directives. This boundary reduces risk but does not make a small language model authoritative: its prose remains an explanation of the supplied data. Forecast values and source attribution in the adjacent evidence panel are the reference.

## Verified behavior

Tests cover strict request validation, history limits, deterministic fallback, provider identity and the frontend chat exchange. A live smoke test on Apple silicon returned an Ollama answer from `qwen2.5:1.5b` through `/api/chat`. This validates the integration path, not meteorological forecast skill.
