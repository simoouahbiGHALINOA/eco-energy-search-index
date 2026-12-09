# eco-energy-search-index

An offline searchable catalog for normalized energy assets. Unlike an event
ledger, this project models the **current discoverable asset record** and
maintains a local inverted term index for deterministic, weighted search.

## What it provides

- Validated catalog entries for solar, wind, hydro, geothermal, battery,
  biomass, nuclear, grid, and other energy assets.
- Unicode-aware token normalization over names, IDs, technology, region,
  operator, status, descriptions, and tags.
- SQLite persistence with atomic upserts and term-index replacement.
- Ranked search with field weighting, inverse document frequency, exact
  technology/region/status filters, and stable tie-breaking by asset ID.
  Multi-term searches return assets matching any query term; matches for more
  terms score higher.
- A runnable in-memory sample; no network, credentials, or external search
  service is needed.

## Run

Python 3.11 or newer is required. From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e '.[dev]'
python -m eco_energy_search_index
```

For a persistent local catalog, construct
`EnergyAssetSearchIndex("energy-assets.sqlite3")`, then index and query
validated records:

```python
from eco_energy_search_index import EnergyAssetSearchIndex

catalog = EnergyAssetSearchIndex("energy-assets.sqlite3")
catalog.index_asset({
    "asset_id": "solar-north-01",
    "name": "North Ridge Solar Farm",
    "technology": "solar",
    "region": "North",
    "operator": "ECO Generation",
    "status": "active",
    "capacity_kw": 5200,
    "description": "Utility-scale photovoltaic generation",
    "tags": ["renewable", "utility"],
})
for hit in catalog.search("photovoltaic solar", region="North"):
    print(hit.asset.name, hit.score, hit.matched_terms)
```

## Tests and checks

```powershell
python -m unittest discover -s tests -v
python -m compileall -q src tests
ruff check .
```

See [architecture](docs/architecture.md) for record normalization, token
indexing, ranking, and update semantics. The [project page](docs/index.html)
is published from `docs/` by the Pages workflow.

## Scope and limitations

This is a small local catalog and ranking engine, not a distributed search
service. Search uses the terms in this index, not external sources or live
telemetry. It does not record historical changes; use the companion event
ledger when immutable provenance and event-history verification are required.
