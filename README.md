# bier-vor-vier — cafés & bars in Stuttgart

A complete Dockerised Python/LangChain app for exploring five cafés and five bars
around **HFT Stuttgart, 48.7803 N, 9.1728 E**.

The browser shows an OpenStreetMap with a light blue search circle, defaulting to
**10 km around HFT Stuttgart**. A **0.5–30 km slider** adjusts its radius, and the
center can be dragged, chosen on the map, or entered as coordinates. It also shows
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
The model status updates every 15 seconds; **Run search** becomes available when
the model is ready. This first download is substantial and requires internet.
Later runs reuse the named `ollama-models` volume. CPU inference works; model speed
and memory use depend on your machine. Increase the timeouts in `.env` if needed.

```bash
docker compose logs -f ollama-pull
docker compose logs -f app
```

Click **Run search** to execute the head agent and radius subagent. **Places**
zooms into matching markers; the **km area** button shows the entire selected
circle again. With the default HFT/10 km area, all ten sample venues are included.
Smaller circles or a different center filter the CSV immediately.

Stop the app without deleting downloaded model weights:

```bash
docker compose --profile local down
```

### Try it immediately without a model

```bash
LLM_PROVIDER=demo docker compose up --build -d app
```

Open http://localhost:8000 and click **Run search**. Demo mode is visibly labeled
**no LLM** and calls the same CSV/radius tool directly. It does not simulate model
inference or claim that an AI agent performed the run. You can also select Demo
from the UI while the local model downloads.

## Look and typography

The interface is branded **bier-vor-vier**. Oat/cream panels sit on a muted sage
canvas, with olive controls, clay accents and warm brown text. Fraunces provides
soft serif headings and the wordmark; DM Sans keeps controls and venue details
readable. Both are served locally, with no external font service requests.

Venue lists use simple menu-style rows. The search assistant remains available;
technical workflow details are in a collapsed disclosure. Its primary action is
labeled **Run search**. A soft warm tint is applied to the map tile pane; the
original map geography and attribution are retained. The light blue search
circle remains, with a much lighter fill so it does not dominate the palette.
All radius, center, preview and agent behavior is retained.

## Adjust radius and center

- Move the **Search radius** slider between **0.5 and 30 km** in 0.5 km steps.
  The circle changes immediately; the filtered preview refreshes automatically
  without an LLM call. Releasing the slider fits the selected circle into view.
- Drag the **center marker**, or press **Choose on map** and click an empty
  map point. Ordinary clicks continue to pan/select venues when this mode is off.
- Expand **Enter coordinates** to set latitude and longitude numerically. The
  frontend limits latitude to the Web Mercator map extent (±85.05112878°) and
  longitude to ±180°. Map-selected coordinates are rounded to seven decimals.
- **Reset to HFT** restores `(48.7803, 9.1728)` and keeps your selected radius.
  Reloading the page starts at HFT with a 10 km radius; no location permission is
  needed and no settings are stored in the browser.

Labels, distance sorting, venue markers, counts and the light blue circle use the
same selected area. Preview requests are debounced and old responses are ignored.
Changing the area clears the previous agent report. Controls are temporarily
locked during an agent run, so returned results match the selection used to run
it. The backend validates the radius cap as well; clients cannot exceed 30 km.
All existing CSV entries remain available when a circle grows again. This app
filters the supplied CSV; moving the center does not discover additional venues.

### Update an existing installation

From the updated archive, replace your existing **`app/` folder**. Keep your
`.env`, `data/`, Compose settings and downloaded Ollama volume. The Python
requirements have not changed. Rebuild only the app and force-refresh the page:

```bash
docker compose up --build -d --force-recreate app
```

Open http://localhost:8000 and press **Ctrl+Shift+R**. The update does not require
downloading Llama again.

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
   `distance_km <= selected_radius_km` around the selected center. The validated
   selection is bound to the tool for this request; the model cannot change it.
4. The radius agent returns counts to the head agent. The API returns the actual
   Python-produced venue records, **not records parsed out of generated prose**.
5. The frontend refreshes the map/list and shows a public action log and timing.

Distances use WGS84 latitude/longitude with the IUGG mean Earth radius
6371.0088 km. This is spherical great-circle distance, not a walking/driving route
or an ellipsoidal survey measurement. The unrounded distance determines inclusion;
UI rounding does not affect the cutoff. Leaflet receives the circle radius in
metres (`radius_km * 1000`), with `10_000` as the default.

Each request owns its agent/result state. There is one active run per server
process. Both agents must call their required tools; a small model that skips a
tool gets one corrective attempt and then a visible failure. Graph steps and
wall-clock time are bounded. The UI shows actions, not hidden model reasoning.
The base map and HFT circle initialize before the CSV request, so missing or unreadable
data does not hide the map. Leaflet receives the initial HFT center and zoom before
the circle is added or its bounds are read. CSV preview is available without either
model service. Activity is returned after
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
| `app/static/fonts/` | Local Fraunces and DM Sans WOFF2 fonts with license notices |
| `data/` | CSV and source/category metadata |
| `tests/` | Geospatial, validation, API, agent, adapter and frontend regression checks |
| `package.json` / `package-lock.json` | Optional Node/JSDOM frontend test dependencies |
| `requirements.lock` | Hash-pinned runtime dependencies |
| `requirements-dev.lock` | Hash-pinned runtime and test dependencies |

The frontend needs no Node build or CDN scripts. Fraunces and DM Sans are
bundled in `app/static/fonts/` with their SIL Open Font License notices and load
from the app itself. Only OpenStreetMap tiles need internet at browser runtime. Their attribution stays visible. If tiles fail, a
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

## Fix a data-file permission error on Fedora

If `/api/venues` returns 422 and the underlying exception is
`PermissionError: [Errno 13] Permission denied: '/app/data/venues.metadata.json'`,
the container cannot read the data file. This is a file-access failure; the CSV
has not yet been parsed. SELinux labels and ordinary Unix permissions are
separate checks, and either can deny access to the nonroot app user.

The corrected Compose mount is:

```yaml
volumes:
  - ./data:/app/data:ro,Z
```

`Z` applies a private SELinux label to this project's data directory. Keep the
mount scoped to `./data`. Ensure the public sample files are readable, then
recreate the app container to apply the updated mount:

```bash
chmod 755 data
chmod 644 data/venues.csv data/venues.metadata.json
docker compose up --build -d --force-recreate app
curl -s http://localhost:8000/api/venues
```

The response should contain the ten venues. A plain `docker compose restart`
does not apply changed mount options. The updated loader identifies the exact
file and error in both the API response and app logs instead of hiding file
access failures behind a generic CSV message. Missing files and invalid metadata
JSON have separate errors as well.

For an unchanged older installation, this read-only diagnostic reveals the
original chained exception without running a model:

```bash
docker compose exec app python -c "from app.config import Settings; from app.catalog import load_and_filter; load_and_filter(Settings())"
```

## Fix a blank map / `layerPointToLatLng` error

The original frontend constructed a map without an initial center and zoom, then
read the circle's bounds before Leaflet had attached it to a ready map. The fixed
`initMap()` in `app/static/app.js` starts with:

```javascript
map = L.map("map", {
  center: [area.latitude, area.longitude],
  zoom: 11,
  zoomControl: false,
  scrollWheelZoom: true,
});
```

This view must be set **before** `L.circle(...).addTo(map)` and `fitArea()`.
The map now loads independently of the CSV; data errors are still displayed
while the HFT marker and 10 km circle remain usable. The map element also fills
its wrapper explicitly, and `ResizeObserver` is optional.

After replacing the frontend files, rebuild/recreate the app and force-refresh:

```bash
docker compose up --build -d --force-recreate app
```

Press **Ctrl+Shift+R** in Firefox/Chrome. The updated HTML requests versioned
frontend assets and is served without caching so later updates load reliably.
No API key or model download is needed just to display the map.

## API and orchestration CLI

Interactive API documentation: http://localhost:8000/docs

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | App and CSV health, independently of LLM readiness |
| `GET /api/config` | Default HFT circle, radius limits, provider and model names; never secrets |
| `GET /api/status` | Ollama model readiness / OpenAI key configuration |
| `GET /api/venues` | Deterministic preview; optional `latitude`, `longitude`, `radius_km` query parameters |
| `GET /api/data.csv` | Download the CSV |
| `POST /api/runs` | Run agents with `{"provider":"ollama"}`, `openai`, or `demo` |

```bash
curl -X POST http://localhost:8000/api/runs \
  -H 'Content-Type: application/json' \
  -d '{"provider":"demo"}'

docker compose exec app python -m app.orchestrator --provider ollama
```

Send a custom area to the preview or agent workflow, for example:

```bash
curl 'http://localhost:8000/api/venues?latitude=48.77112&longitude=9.17926&radius_km=0.5'
curl -X POST http://localhost:8000/api/runs \
  -H 'Content-Type: application/json' \
  -d '{"provider":"demo","area":{"latitude":48.77112,"longitude":9.17926,"radius_km":0.5}}'
docker compose exec app python -m app.orchestrator --provider demo \
  --latitude 48.77112 --longitude 9.17926 --radius-km 0.5
```

Omitting `area` or individual fields retains the HFT/10 km defaults. Invalid or
nonfinite coordinates and radii outside 0.5–30 km return HTTP 422. Area inputs
accept latitude, longitude and radius only; the display name is derived by the
server. The CSV download always returns the original complete dataset.

Responses include the selected area, included and excluded venues, distances, source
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

Node is optional for syntax checks and the frontend regression tests; the app
and Docker image do not need it. With Node 22.22.2+ or 24.15+ (see `package.json`
for the exact supported ranges), run:

```bash
npm ci --ignore-scripts
npm run test:frontend
```

The nine tests execute the actual vendored Leaflet and app code in JSDOM, supplying
DOM dimensions and SVG support because JSDOM has no layout engine. They verify
that the map is initialized before circle bounds are read, the radius is 10,000 m,
CSV markers render, a pending/failed CSV request leaves the circle available,
and initialization works without `ResizeObserver`. They also exercise the radius
slider, map center selection, center dragging, coordinate entry, HFT reset,
stale-response handling and the selected-area payload sent to agents. They do
not download tiles or
claim to perform real-browser visual checks. These tests reproduced the startup
failure before the fix and pass with it.

To update Python dependency lockfiles deliberately, use `uv pip compile` with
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

- 54 automated Python tests passed, including genuine LangChain agent execution,
  inside/outside/boundary geography, malformed CSVs, API errors, concurrent runs
  and per-run state isolation. Added regression tests cover denied/missing data
  files, invalid metadata JSON/schema and actionable HTTP/log errors. Selected
  centers/radii, validation, preview/run consistency and per-area agent isolation
  are tested as well.
- Both real LangChain provider adapters and their SDKs completed the delegation
  workflow against HTTP transport fixtures; no model inference or paid API calls
  were represented as live tests.
- A fresh environment installed the hash-locked runtime dependencies, started
  uvicorn and completed a real HTTP health check/demo run. Frontend assets and
  CSV downloads were served successfully.
- Nine frontend regression tests pass using the real bundled Leaflet, including
  adjustable areas, run payloads, stale previews, the earlier map initialization
  error and CSV-independent map loading.
- Python lint/format and JavaScript syntax were checked. The updated stylesheet
  parsed successfully, the local WOFF2 font routes were verified, and representative
  primary/secondary text combinations were checked for readable contrast.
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
