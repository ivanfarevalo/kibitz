# Engineering guide

How the code is written. Condensed from the [original guide](archive/2026-11-25-engineering-guide.md),
keeping what still applies. The roadmap decides *what*; this page decides *how*.

## Tooling

| Concern | Tool | Notes |
|---|---|---|
| Python, venv, deps | uv | `uv add` / `uv add --dev` only, never pip; `uv.lock` committed. Heavy tools used only for evaluation live in a dependency group (`uv add --group ocr …`): installed by default for development and CI, kept out of the production image (`--no-default-groups`) |
| Lint + format | Ruff | Config in `backend/pyproject.toml` |
| Types | Pyright | `standard`; `strict` for `domain/` (and `services/` once it exists) |
| Tests | pytest, pytest-cov, pytest-socket | Network disabled in tests |
| Tasks | just | `just` lists everything; `just ci` = what CI runs |
| Hooks | pre-commit | Ruff, hygiene, gitleaks, uv-lock on commit; Pyright on push |
| Containers | Docker, Compose | Same image locally, in CI and in production |
| CI | GitHub Actions | `ci.yml`: hygiene, backend, image build |
| Updates | Dependabot | Weekly, grouped: uv, Actions, Docker |

Frontend tooling (Biome, `tsc --noEmit` on JSDoc, Vitest, Playwright) arrives with the
frontend in Stage 2.

## Principles

- **Functional core, imperative shell.** Pure logic in `domain/`; I/O only in `adapters/`.
- **Ports and adapters.** Services depend on Protocols in `ports.py`; only `main.py` picks the
  concrete class. Tests pass fakes, production passes real adapters, and there is no `if testing:`.
- **Precision over recall.** When in doubt, don't show a rating.
- **Fail soft on enrichment, fail loud on invariants.** A missing RT score is `null`; a data
  build with too few rows aborts.
- **Idempotent jobs.** Builds and cache writes (upserts) are safe to rerun.
- **Measure before optimising.** Log time per stage; optimise the slowest one.
- **Privacy by default.** Camera frames live in memory for one request; never written to disk or
  logs unless a user explicitly opts in to contribute training data.
- **Untrusted input.** Size- and type-check uploads before decoding; SQL only via parameters.
- **KISS and YAGNI apply to the product code.** The platform experiments add complexity on
  purpose, but each one does it in a separate, documented step.

## Conventions

### Python

- Type hints on every signature. `@dataclass(frozen=True, slots=True)` for domain objects;
  Pydantic only at the API edge and for settings.
- `snake_case` functions and modules, `PascalCase` classes, `UPPER_SNAKE` constants. Protocols
  are nouns (`Recognizer`); adapters say what they wrap (`RapidOcrRecognizer`).
- Never block the event loop: CPU-bound work (OCR, image decoding) goes through
  `anyio.to_thread.run_sync`; network calls use async clients.
- `pathlib`, f-strings, no wildcard imports, no mutable default arguments.

### API

- Everything under `/api/v1`. Pydantic schemas in `api/schemas.py` are the contract; `/docs`
  shows it (hidden in prod).
- One error shape: `{"error": {"code": "snake_case", "message": "..."}}`. Domain errors subclass
  `KibitzError` with a stable `code`; `api/errors.py` maps them to HTTP status codes.
- Additive changes stay in v1; renaming or removing a field means v2.

### Errors and logging

- No bare `except:`. Catch the narrowest exception; handle it or add context and re-raise.
- Every outbound call has a timeout and at most one retry with backoff.
- One summary log line per scan (id, time per stage, titles, cache hits, engine). Never log
  images, access codes, API keys or full upstream payloads.

### Configuration and secrets

- All settings are typed in `config.py` and read from environment variables. `.env.example` is
  kept in sync with `Settings`; `.env` is gitignored and never read by Claude.
- A leaked key gets rotated immediately, not just removed from git history.
- A new dependency needs a reason in the PR description.

## Testing

| Layer | Covers | Runs |
|---|---|---|
| Unit | `domain/`, settings, pure helpers | Every commit |
| Integration | Routes via `TestClient` with fakes; adapters against fixture data | Every commit |
| Eval | Recognition accuracy and latency on the labelled dataset (Stage 1) | On recognition changes; CI on `main` |
| Load | k6/Locust against a deployed stack (Stage 3) | Per experiment |

- Fakes over mocks: fakes implement the same Protocols as real adapters.
- Every bug from real use gets a regression test or a new eval fixture first.
- Aim for about 90% coverage on `domain/` and `services/`; never write a test just for the number.

## Git

- Short-lived branches (`feat/list-mode`, `fix/ocr-roman-numerals`), PR even when solo,
  squash merge, `main` always deployable.
- [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `test:`,
  `refactor:`, `docs:`, `chore:`, `perf:`, `ci:`, `infra:`.
- Docs change in the same PR as the code they describe.
