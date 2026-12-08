# eco-energy-search-index

A local inverted-index search engine with ranking, indexing, and exact-match verification.

## Domain

This repository implements energy operations behavior around assets and meter-reading records.

## Run

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e '.[dev]'
.venv\Scripts\python -m eco_energy_search_index
```

## Architecture

- SQLite persistence
- Explicit domain validation
- Deterministic integrity or ranking logic
- CLI entry point
- Unit tests
- GitHub Actions CI

## Tests

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
ruff check .
```

## Scope

The local service is complete for offline use. External integrations, distributed coordination, and production hosting are deliberately out of scope.
