# Relay · AI inference gateway and model router

[![Verification](https://github.com/Prathin23/ai-inference-gateway/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Prathin23/ai-inference-gateway/actions/workflows/ci.yml) [![Live Ollama](https://github.com/Prathin23/ai-inference-gateway/actions/workflows/ollama.yml/badge.svg?branch=main)](https://github.com/Prathin23/ai-inference-gateway/actions/workflows/ollama.yml)

Route a chat completion through two providers, compare their responses and follow a failed request through the fallback path in Jaeger. The same gateway runs with two deterministic test endpoints or two independent Ollama containers.

![Relay dashboard showing a side-by-side simulator comparison and fallback trace](docs/dashboard.png)

## Start the simulator

Use Docker Compose v2 and Python 3.11 or newer. The initial build downloads MiniLM weights and a token vocabulary. No provider credentials are required.

```sh
git clone https://github.com/Prathin23/ai-inference-gateway.git
cd ai-inference-gateway
docker compose up -d --build --wait
python verify.py
```

Open [Relay](http://localhost:8101) and [Jaeger](http://localhost:16686). **Compare both** sends the same prompt to both endpoints with fallback and caching disabled. **Route prompt** chooses a provider, permits fallback and enables semantic caching for eligible prompts. Change the reference answer when you change the question.

The [simulator workflow](https://github.com/Prathin23/ai-inference-gateway/actions/runs/49035381467) checks token limits, budget rejection, authentication, semantic reuse of a paraphrased question, streaming, model selection and browser interaction. It stops Swift and looks up the fallback trace in Jaeger. See the [simulator output](docs/simulator.json). The simulator answers a small fixture set and intentionally gives one wrong answer to exercise the scoring path.

## Compare two live models

Stop the simulator first with `docker compose down`. Use a separate project name for the live stack to keep its data and budgets independent.

```sh
docker compose -p relay-live -f compose.yaml -f live.yaml up -d --build --wait
docker compose -p relay-live -f compose.yaml -f live.yaml exec swift ollama pull smollm2:135m
docker compose -p relay-live -f compose.yaml -f live.yaml exec atlas ollama pull qwen2.5:0.5b
COMPOSE_PROJECT_NAME=relay-live python verify.py --live
```

In PowerShell set `$env:COMPOSE_PROJECT_NAME="relay-live"` before running `python verify.py --live`. Use a current Compose release that supports the `!reset` override tag. The test deliberately stops Swift before a streamed request and starts it again. Stop both providers with `docker compose -p relay-live -f compose.yaml -f live.yaml down`. Add `-v` only to remove persistent records and model downloads.

### Recorded live run

The [Ollama workflow](https://github.com/Prathin23/ai-inference-gateway/actions/runs/49035381495) sent four identical questions per model with temperature zero and a 32-token cap. It then stopped Swift, streamed a successful answer from Atlas and verified the trace. The [raw responses and timings](docs/ollama.json) include separate requests for routing and failover.

| Model | Exact matches | Mean end-to-end latency | Estimated cost for four prompts |
| --- | ---: | ---: | ---: |
| SmolLM2 135M · Swift | 0/4 | 355.4 ms | $0.000244 |
| Qwen2.5 0.5B · Atlas | 4/4 | 421.1 ms | $0.000608 |

The score tests a short answer format. SmolLM2 included the correct capital cities in longer sentences, which failed the exact-match check. The comparison includes the first request to each model on one GitHub-hosted CPU runner. Four examples cannot establish general model quality. Prices are illustrative. Ollama generated no provider bill.

## Chat Completions API

```sh
curl -N http://localhost:8101/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer demo-local' \
  -d '{"model":"auto","strategy":"cost","stream":true,"max_tokens":32,"messages":[{"role":"user","content":"What is the capital of France?"}]}'
```

- `GET /v1/models` lists `auto`, `swift` and `atlas`. The gateway implements the text-only Chat Completions subset, including server-sent events. Tool calls and multimodal messages are outside this demo.
- Use `strategy` values `cost`, `speed`, `quality` or `balanced`. Pin a provider with `model` and disable fallback with `fallback: false`. Optional `expected` scores a normalized exact match. `cache` defaults to false.
- Read `X-Trace-Id`, `X-Provider`, `X-Cache` and `X-Attempts` for routing evidence. `GET /api/analytics` returns daily totals and the last 35 requests for the authenticated user.
- Replace an endpoint through `SWIFT_URL`, `SWIFT_MODEL`, `SWIFT_KEY` or the matching `ATLAS_*` settings. The base URL should end in `/v1`. Providers must support streamed chat completions. Keep keys outside the repository.

## Request path

```mermaid
flowchart TD
  C["Client or React dashboard"] --> G["FastAPI"]
  G --> T["Redis token limits and cooldowns"]
  G --> J["Java 21 ranker"]
  G --> P["PostgreSQL budget and pgvector cache"]
  G --> A["First provider"]
  A -->|Failure before output| B["Fallback provider"]
  G --> O["OpenTelemetry and Jaeger"]
```

The Java service ranks providers using ten minutes of observed latency, failures and reference scores with configurable routing preferences. FastAPI tries the recommended order. A failed provider enters a 12-second cooldown. Once text has been emitted, the gateway records interrupted streams and avoids splicing another model's completion into the response.

Redis charges the requested token envelope against a fixed minute window. PostgreSQL locks a user's daily budget while reserving the largest eligible charge, then records estimated usage in integer microdollars. Estimates use cl100k_base plus four framing tokens per message. Swift and Atlas cost a simulated $2 and $8 per million tokens. Pending reservations can remain after a gateway crash until the daily window rolls over.

For a single user message at zero temperature, the opt-in cache embeds up to 240 tokens with a pinned MiniLM ONNX encoder. It scopes entries by user, options and model configuration. It checks numbers, operators and common negations before accepting cosine similarity of at least 0.935. The 30-minute reuse window can still produce false matches. Keep caching off for sensitive or exact tasks.

This local lab uses demonstration tokens and a single database. Prompts and replies sent to configured upstreams may leave the machine. Cached answers and vectors persist in PostgreSQL. Use synthetic inputs and keep the stack on localhost.
