# GeoAsk

A natural-language-to-map engine: ask a spatial question in plain English, get a
map back — no GIS knowledge required. Built open-first (PostGIS + open data),
with a clean path to ArcGIS deployment for teams who need the authoritative
version.

Type *"which neighbourhoods are more than a 10-minute drive from a pharmacy and
have an above-average senior population?"* and get a correct map, an explanation
in plain words, and a step-by-step account of how the engine got there.

## Design principle

One rule is load-bearing: **the LLM never touches raw data.** It only calls a
fixed set of validated spatial *tools*. Those tools are deterministic,
independently tested, and correct in metres — a plausible-but-wrong map is worse
than no map, and this is how the engine prevents one.

## The primitives (`app/spatial/`)

Each is a pure function over GeoJSON, so it is testable with no database.

| Primitive | What it does |
|---|---|
| `buffer` | Grow features by a distance in metres |
| `isochrone` | Road-network reachable area within a travel-time budget (routing engine; see below) |
| `filter_by_attribute` | Keep features whose property passes a comparison |
| `spatial_join` | Relate two layers by `intersects` / `within` / `contains`; `keep="non_matching"` gives the access gap |
| `nearest` | For each source feature, the closest destination and its distance |
| `demographic_overlay` | Area-weighted aggregation of tract values (population, % senior) onto arbitrary areas |

All metric operations reproject to a local azimuthal-equidistant projection
centred on the working data, so distances and areas are correct — never computed
in raw degrees.

### On `isochrone`

The isochrone uses a **road-network routing engine** (Valhalla by default; see
`app/spatial/routing.py`). Point `VALHALLA_URL` at a Valhalla server and results
are true network isochrones, flagged `_isochrone_approx: false`. The routing
backend sits behind a small `RoutingClient` protocol, so it is swappable and
mockable in tests without a live server.

When no engine is configured, the primitive falls back to a straight-line buffer
at a mode-typical speed and flags the result `_isochrone_approx: true` — an
explicit, labelled fallback that keeps the no-infrastructure demo and tests
running, never a silent stand-in. The transparency panel uses the flag to tell
the user which backend produced the map.

## Run it

```bash
pip install -r requirements.txt

# tests — proves each primitive against known-correct outputs
pytest

# the end-to-end access-gap demo, no DB needed
python demo_access_gap.py

# the app — map + chat UI at /, API docs at /docs
uvicorn app.main:app --reload   # then open http://localhost:8000/
```

Open `/` and click a **sample question** to see the whole thing work with no API
key or database (it runs the real engine over in-memory sample data).

Or the full environment (app + PostGIS) as one command:

```bash
docker compose up            # UI on http://localhost:8000/
```

To run against real data with live natural-language questions, set
`ANTHROPIC_API_KEY` and `DATABASE_URL` (see `.env.example`) and load a region
(`data/README.md`). Deploying the container anywhere that serves port 8000 gives
you one shareable URL.

## The tool API (`app/`)

Each primitive is exposed as a typed FastAPI endpoint under `/tools/*`
(`/tools/buffer`, `/tools/spatial_join`, …) with a mirror of its request model.
Malformed calls are rejected with a 422 before any geometry runs — the first
validation guardrail.

## AI orchestration (`app/orchestration/`)

Translates a plain-English question into a chain of primitive calls via LLM
function calling (Claude, `claude-opus-4-8`, adaptive thinking). The pipeline is
**parse → plan → execute → assemble**, and it holds the load-bearing rule: *the
LLM never touches raw data.*

That rule is enforced structurally by a **layer store**. Every tool takes and
returns opaque layer handles (`layer_1`, `layer_2`, …) plus a geometry-free
summary (feature count, property names); the model chains steps by passing
handles. It never sees a coordinate, which keeps its context small and means a
malformed tool call can at worst name a handle that doesn't exist — which the
executor rejects and hands back for repair.

- **Tool schemas** (`tools.py`) mirror the primitives + two data-loading entry
  points, so the model can only ever request validated operations.
- **Guardrails**: the executor turns any primitive `ValueError` (bad distance,
  unknown operator, empty layer) into an `is_error` tool result the model
  corrects on its next turn — the request doesn't fail.
- **Transparency trace**: every tool call and its geometry-free result is
  recorded in order — the "what the AI did" panel, straight from the engine.
- **Injectable boundaries**: both the LLM (`LLMClient`) and the data source
  (`DataSource`) are protocols, so the whole loop is tested with a scripted fake
  model and an in-memory source — a full multi-step access-gap chain, error
  repair, bad-handle rejection, and the no-raw-geometry invariant, all with no
  API key or database (`tests/test_orchestration.py`).

Exposed as `POST /ask` (`{"question": "..."}` → `{geojson, explanation, trace,
clarification, usage}`); it returns 503 rather than pretending if
`ANTHROPIC_API_KEY` or `DATABASE_URL` is unset.

## Map & chat frontend (`app/web/`)

A map + chat page served by the app itself (open `/`). You type a question, the
answer renders as a **toggleable map layer**, the model's plain-English
explanation appears in the chat, and a **transparency panel** lists what the
engine did, step by step, straight from the `/ask` trace. Session state keeps
each result as its own layer so you can ask, refine, and compare.

It's a self-contained page (MapLibre GL for the map) rather than a React build —
no toolchain, served directly by FastAPI. If the map library can't load (offline
or restricted network) the page **degrades gracefully**: answers and the
transparency trace still work, layers are still listed; only the map canvas is
omitted.

### Built for non-specialists

The frontend is designed for a non-technical user, not a power user:

- **Guided start** — a welcome message says what to ask, and sample chips run
  with no setup.
- **Ask, don't fail** — when a question is genuinely ambiguous (e.g. "which
  areas are underserved?"), the engine calls a `clarify` tool and the UI shows
  the follow-up question with **clickable options**; picking one continues the
  conversation. (Try the *"vague — see it ask"* sample.)
- **Answers in plain language** — every map result is also stated in words
  ("Neighbourhoods: Pleasant Vly (27% seniors), Powellhurst (19%), Hazelwood
  (24%)"), so you don't have to read a choropleth.
- **Refine in one tap** — after an answer, quick refinements ("only ≥20%
  seniors", "widen to a 15-minute drive") re-ask with the added constraint and
  drop the result in as a new toggleable layer.
- **Friendly dead-ends** — out-of-scope questions, empty results, and an
  unconfigured backend get a helpful nudge toward what works, never a raw error.
- **Accessible** — landmark roles (log / region / group), labelled layer
  toggles, keyboard focus rings on every control, a status-announced busy
  indicator, and `prefers-reduced-motion` support.

Each answer also shows its **per-query LLM cost** (tokens + estimated USD): the
orchestrator sums token usage across the agent loop and returns it on every
`/ask` response (the scripted demo shows zero, since it uses no model).

Because a live map needs an API key and database, there's a **no-config demo**:
the **sample-question chips** (and `POST /ask/demo`) run the real orchestrator
over a realistic in-memory sample (two pharmacies, seven tracts) via a scripted
planner — a genuine access-gap result and trace with nothing to set up. Each
mapped answer carries an engine-grounded summary (*"3 neighbourhoods in the
access gap · ~3,800 residents"*). It's how the frontend is tested in CI
(`tests/test_frontend.py`).

## Scope & phrasing coverage (`evals/`)

GeoAsk answers **one** question type — access-gap analysis — well. Users phrase
it many ways ("pharmacy deserts", "areas underserved by pharmacies", "where do
seniors live far from a pharmacy"); the orchestrator's system prompt maps them
all to one canonical recipe, and out-of-scope questions get a short "outside what
GeoAsk answers" reply rather than a forced chain.

`evals/phrasings.py` is a corpus of 15 real phrasings plus a scorer that checks
the access-gap invariant that matters — the reachable neighbourhoods must never
appear in the answer. `python -m evals.run` scores the whole corpus against the
live model (needs `ANTHROPIC_API_KEY`); the scorer is unit-tested in CI and the
live run is a skipped test until a key is present (`tests/test_phrasings.py`).
`evals/audit.py` extends this into a full accuracy audit against a deterministic
manual-GIS baseline — see `evals/README.md`.

## Data (`app/db.py`, `app/data_access.py`, `data/`, `sql/`)

`sql/schema.sql` defines the indexed `pois` and `tracts` tables, `app/db.py`
manages the connection and applies the schema, and `app/data_access.py` turns
rows into GeoJSON FeatureCollections (via `ST_AsGeoJSON`) that feed the *same*
tested primitives — the primitive logic is identical whether the GeoJSON comes
from memory or the database.

```bash
# bring up PostGIS, load a region, and it's queryable
docker compose up -d db
DATABASE_URL=postgresql://geoask:geoask@localhost:5432/geoask \
  python -m data.load --pois pois.geojson --tracts tracts.geojson
```

The whole path — schema → load → query → GeoJSON → primitive — is covered by
integration tests (`tests/test_postgis_integration.py`), which run against a live
PostGIS and skip cleanly when `DATABASE_URL` is unset. `data/README.md` documents
the upstream fetch of Overture/OSM POIs and Census/ACS tracts for a region bbox.

## Testing

```bash
pytest
```

The suite (62 tests) runs entirely offline against a scripted planner and
in-memory data. Two groups are gated on external services and skip cleanly
without them: the live-PostGIS integration tests (`DATABASE_URL`) and the
live-model phrasing eval (`ANTHROPIC_API_KEY`). With both configured, everything
runs.

## Layout

```
app/spatial/        the tested spatial primitives
app/orchestration/  NL → validated tool-chain (layer store, guardrails, trace)
app/routers/        FastAPI endpoints (/tools/*, /ask, /ask/demo)
app/web/            the map + chat frontend
app/db.py, data_access.py, sql/, data/   the PostGIS data layer
evals/              phrasing corpus + accuracy audit vs. a manual-GIS baseline
tests/              62 tests, offline by default
```
