# Nearby — Stuttgart Venue Agents

A complete Dockerised Python/LangChain app for exploring five cafés and five bars
around **HFT Stuttgart, 48.7803 N, 9.1728 E**.

The browser shows an OpenStreetMap with a light blue **10 km radius** circle,
venue markers, selectable venue cards, café/bar filters, outdoor seating and
sorting. A LangChain head agent delegates CSV filtering to a radius subagent.
Local **Llama 3.2 3B through Ollama** is the default. **OpenAI is implemented too**;
configure a server-side key and select it in the UI. An explicit no-model demo
lets you try the UI and deterministic filter without downloading a model.

## Start with local Llama

Requires Docker Engine/Desktop and Docker Compose v2 with profile support.
Run these commands from this folder:

```bash
cp .env.example .env
docker compose --profile local up --build -d
```

Open **http://localhost:8000** in your browser.

The local profile starts Ollama and a one-shot `ollama-pull` service that downloads
`llama3.2:3b` automatically. The application opens immediately as a **CSV preview**.
The model status updates every 15 seconds; **Run agents** becomes available when
the model is ready. This first download is substantial and requires internet.
Later runs reuse the named `ollama-models` volume. CPU inference works; model speed
and memory use depend on your machine. Increase the timeouts in `.env` if needed.

```bash
docker compose logs -f ollama-pull
docker compose logs -f app
```

Click **Run agents** to execute the head agent and radius subagent. **City centre**
zooms into the markers; **10 km area** shows the entire circle again. Every sample
venue is central and inside the circle, so the expected result is **10 included,
0 excluded**. Automated tests cover synthetic outside and boundary points.

Stop the app without deleting downloaded model weights:

```bash
docker compose --profile local down
```

### Try it immediately without a model

```bash
LLM_PROVIDER=demo docker compose up --build -d app
```

Open http://localhost:8000 and click **Run agents**. Demo mode is visibly labeled
**no LLM** and calls the same CSV/radius tool directly. It does not simulate model
inference or claim that an AI agent performed the run. You can also select Demo
from the UI while the local model downloads.

## Switch to OpenAI

Edit `.env`:

```dotenv
LLM_PROVIDER=openai
OPENAI_MODEL=gpt-6-luna
OPENAI_API_KEY=your-key-here
```

Then recreate the app with its updated environment:

```bash
docker compose up --build -d app
```

`gpt-6-luna` is the current low-cost default selected from OpenAI's model docs on
28 December 2026. `OPENAI_MODEL` is configurable. The integration uses LangChain's
`ChatOpenAI` with the Responses API and reasoning effort `none`, a short output
limit, one retry, and request/run timeouts. Model availability depends on your API
account. API usage is billed separately from ChatGPT.

The API key is loaded **only by Python**. It is not included in frontend assets,
API responses, the image, the CSV or this archive. Never commit your `.env` file.
Selecting OpenAI in the browser also works when a key is configured but Ollama
remains the default provider. The app never silently changes providers after an
error. A configured key is not treated as verified account access until a run.

## What the agents actually do

1. `app/orchestrator.py` constructs a LangChain `create_agent` **head agent**.
2. The head agent calls the `run_radius_agent` tool, which starts a separate
   LangChain **radius agent** with its own message context.
3. The radius agent calls `read_csv_and_filter`. This validates and reads the CSV,
   computes great-circle distances with the Haversine formula, and retains
   `distance_km <= 10` around the fixed HFT center.
4. The radius agent returns counts to the head agent. The API returns the actual
   Python-produced venue records, **not records parsed out of generated prose**.
5. The frontend refreshes the map/list and shows a public action log and timing.

Distances use WGS84 latitude/longitude with the IUGG mean Earth radius
6371.0088 km. This is spherical great-circle distance, not a walking/driving route
or an ellipsoidal survey measurement. The unrounded distance determines inclusion;
UI rounding does not affect the cutoff. Leaflet receives the circle radius in
metres (`10_000`).

Each request owns its agent/result state. There is one active run per server
process. Both agents must call their required tools; a small model that skips a
tool gets one corrective attempt and then a visible failure. Graph steps and
wall-clock time are bounded. The UI shows actions, not hidden model reasoning.
CSV preview is available without either model service. Activity is returned after
the run completes; it is not streamed token by token.

### Add further agents later

Implement your specialists in **`app/extensions.py`**. Its
`build_additional_agent_tools(model, record)` function currently returns an empty
list. Return additional `@tool`-wrapped subagents to expose them to the head agent;
`app/orchestrator.py` contains the exact extension point and example pattern.
Update the head prompt to explain when to call each specialist. Keep the mandatory
radius tool and authoritative Python results. No placeholder agent is executed.

## The CSV and its provenance

`data/venues.csv` has **exactly 10 entries: five cafés and five bars**. It preserves
your seven column names:

| CSV column | Meaning / format |
| --- | --- |
| `name` | Real venue name, UTF-8 |
| `langtitude` | Latitude in degrees; your spelling is preserved |
| `longtitude` | Longitude in degrees; your spelling is preserved |
| `price_coffee` | Illustrative EUR per coffee, decimal point; blank = unknown |
| `price_beer` | Illustrative EUR per beer, decimal point; blank = unknown |
| `sitting_outside` | `true` or `false`; illustrative demo value |
| `stars` | Rating snapshot on a five-star scale, e.g. `"4,8 /5"` |

**Prices and outdoor seating are illustrative, unverified demo values.** Do not
use them as actual offers or availability claims. Rating snapshots come from
business-search listings retrieved on 28 December 2026, with differing review
counts. They are not live ratings. Map coordinates come from the `geo.position`
metadata of the linked Stuttgart-Marketing listings and represent listing points,
not surveyed entrances. The map and UI repeat these data limitations.

`data/venues.metadata.json` stores categories, addresses, source URLs, rating
source identifiers and review counts without adding columns to your CSV.
`data/README.md` lists all ten source links. For a new name, add metadata; otherwise
it is displayed as an unknown-category venue. All rows are still distance filtered.

The loader rejects malformed headers, invalid coordinates, nonfinite numbers,
negative prices, duplicate names, invalid booleans, invalid stars and wrong field
counts. It supports decimal commas in correctly quoted CSV fields and handles a
UTF-8 BOM. An empty price is `null`, never zero/free. Because the CSV is mounted
read-only into the container, edit the host `data/` folder to change the dataset;
the next preview/run reloads it. Dataset paths cannot be supplied by an HTTP client.

## Project files

| Path | Purpose |
| --- | --- |
| `Dockerfile` | Multistage Python image, hashed dependencies, nonroot user, health check |
| `compose.yaml` | App plus optional local Ollama and model-download services |
| `.env.example` | Provider, model, key, port and timeout configuration |
| `app/main.py` | FastAPI routes and local static frontend |
| `app/orchestrator.py` | Head agent, radius subagent, tools and CLI |
| `app/extensions.py` | Placeholder for additional specialists |
| `app/catalog.py` | CSV validation and Haversine filter |
| `app/models.py` | `ChatOllama` / `ChatOpenAI` factory |
| `app/static/` | Responsive HTML/CSS/JavaScript frontend |
| `app/static/vendor/` | Vendored Leaflet 1.9.4 and its license |
| `data/` | CSV and source/category metadata |
| `tests/` | Geospatial, validation, API, agent and adapter checks |
| `requirements.lock` | Hash-pinned runtime dependencies |
| `requirements-dev.lock` | Hash-pinned runtime and test dependencies |

The frontend needs no Node build or CDN scripts. Only OpenStreetMap tiles need
internet at browser runtime. Their attribution stays visible. If tiles fail, a
warning appears while markers and the radius remain available. Standard public
OSM tiles suit this small interactive demo; follow the tile provider's policy for
larger deployments, and do not bulk-download tiles.

The Compose port is bound to `127.0.0.1` for local use. It has no application
accounts; add authentication before exposing it beyond your machine. The app
container runs nonroot with a read-only filesystem, a temporary `/tmp`, and
read-only data. Ollama's HTTP port is internal to the Compose network. Python
packages are locked; the base Python image and configurable default Ollama image
tag can be pinned to deployment-specific digests if required.

### Dockerfile alone

```bash
docker build -t stuttgart-venue-agents .
docker run --rm -p 127.0.0.1:8000:8000 -e LLM_PROVIDER=demo stuttgart-venue-agents
```

For local Llama, use the Compose local profile, which supplies the Ollama service
and shared networking. If using another reachable Ollama server, configure
`OLLAMA_BASE_URL` for the app container.

## API and orchestration CLI

Interactive API documentation: http://localhost:8000/docs

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | App and CSV health, independently of LLM readiness |
| `GET /api/config` | Fixed circle, provider and model names; never secrets |
| `GET /api/status` | Ollama model readiness / OpenAI key configuration |
| `GET /api/venues` | Deterministic, filtered CSV preview |
| `GET /api/data.csv` | Download the CSV |
| `POST /api/runs` | Run agents with `{"provider":"ollama"}`, `openai`, or `demo` |

```bash
curl -X POST http://localhost:8000/api/runs \
  -H 'Content-Type: application/json' \
  -d '{"provider":"demo"}'

docker compose exec app python -m app.orchestrator --provider ollama
```

Responses include the fixed area, included and excluded venues, distances, source
links, provider/model, a run ID, action events, elapsed time and `llm_used`.
The CLI prints the same JSON. An omitted/null provider uses the configured default.
Concurrent runs return HTTP 429; model failures return 502, timeouts 504, bad CSVs
422 and missing OpenAI configuration 400. Provider exception text is not exposed.

## Run without Docker / development

Use Python 3.12 and pip:

```bash
python -m venv .venv
source .venv/bin/activate
pip install --require-hashes -r requirements-dev.lock
LLM_PROVIDER=demo uvicorn app.main:app --host 127.0.0.1 --port 8000
```

With a separately installed local Ollama, download `llama3.2:3b` first. Override
the Compose hostname if your `.env` was copied from the example:

```bash
ollama pull llama3.2:3b
OLLAMA_BASE_URL=http://localhost:11434 LLM_PROVIDER=ollama \
  uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run checks from the same activated virtual environment:

```bash
python -m pytest -q
ruff check app tests
ruff format --check app tests
node --check app/static/app.js
python -m app.orchestrator --provider demo
```

Node is optional and used only for the JavaScript syntax check. The app does not
need it. To update dependency lockfiles deliberately, use `uv pip compile` with
`--generate-hashes` (`--extra dev` for the dev lock).

An optional browser smoke script is provided separately:

```bash
pip install playwright
playwright install chromium
# Start the application first in another terminal, then:
python tests/browser_smoke.py
```

It checks the circle, markers, category/outdoor filters, popups, source dialog,
demo run and desktop/tablet/mobile layouts. `APP_URL` changes the test target.
`SCREENSHOT_DIR` optionally writes internal QA screenshots.

### Validation in the build workspace

- 29 automated Python tests passed, including genuine LangChain agent execution,
  inside/outside/boundary geography, malformed CSVs, API errors, concurrent runs
  and per-run state isolation.
- Both real LangChain provider adapters and their SDKs completed the delegation
  workflow against HTTP transport fixtures; no model inference or paid API calls
  were represented as live tests.
- A fresh environment installed the hash-locked runtime dependencies, started
  uvicorn and completed a real HTTP health check/demo run. Frontend assets and
  CSV downloads were served successfully.
- Python lint/format and JavaScript syntax were checked.
- Compose YAML and its model-download command were parsed and checked.
- Docker Engine/Compose and live model services were not available, so container
  build/start and actual Llama/OpenAI inference could not be exercised here.
- The optional UI smoke check was supplied but could not be completed: this
  workspace lacks an executable Chromium, its browser download was unavailable,
  and the remote browser's localhost is separate from the Python workspace.

## References

- [LangChain subagents](https://docs.langchain.com/oss/python/langchain/multi-agent/subagents)
- [LangChain ChatOllama](https://docs.langchain.com/oss/python/integrations/chat/ollama)
- [LangChain ChatOpenAI](https://docs.langchain.com/oss/python/integrations/chat/openai)
- [Ollama Llama 3.2 model](https://ollama.com/library/llama3.2)
- [OpenAI GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)
- [Leaflet 1.9.4 reference](https://leafletjs.com/reference-1.9.4.html)
- [OpenStreetMap tile usage policy](https://operations.osmfoundation.org/policies/tiles/)
# bier-vor-vier
