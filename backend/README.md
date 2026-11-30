# kibitz backend

FastAPI service: the API, title recognition and ratings lookup. See the repo root
[README](../README.md) for setup and [docs/engineering.md](../docs/engineering.md) for the
layer rules.

```
src/kibitz/
  main.py        app factory (create_app): the only place that wires concrete pieces together
  config.py      typed settings from environment variables
  api/           thin HTTP layer: routes, schemas, error mapping, dependencies
  services/      use cases (LookupService)
  domain/        pure logic, no I/O: normalize, matching, models, errors
  ports.py       Protocols the services depend on (TitleIndex)
  adapters/      implementations that do I/O (SqliteTitleIndex)
  indexing/      batch job: IMDb datasets -> data/imdb.db (python -m kibitz.indexing)
tests/
  unit/          pure logic          integration/  routes, adapters, index build
  eval/          accuracy on the real index (marker real_index; skipped if not built)
```

Title index: `just build-index` downloads IMDb's datasets (~765 MB) into `data/raw/` and builds
`data/imdb.db` (~42 MB, ~1 minute). `just eval-lookup` then reports recall, precision and latency.
