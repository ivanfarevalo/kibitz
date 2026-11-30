# kibitz backend

FastAPI service: the API, title recognition and ratings lookup. See the repo root
[README](../README.md) for setup and [docs/engineering.md](../docs/engineering.md) for the
layer rules.

```
src/kibitz/
  main.py        app factory (create_app): the only place that wires concrete pieces together
  config.py      typed settings from environment variables
  api/           thin HTTP layer: routes, schemas, error mapping, dependencies
  domain/        pure logic, no I/O (grows in Stage 1: normalize, matching, ...)
```
