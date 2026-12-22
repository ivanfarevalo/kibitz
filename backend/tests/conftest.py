from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from imdb_fixture import FIXTURE_YEAR, write_imdb_fixture

from kibitz.config import Environment, Settings
from kibitz.indexing.imdb import BuildConfig, build_index
from kibitz.main import create_app


@pytest.fixture(autouse=True)
def _isolated_lab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never touch the developer's real lab, even when `.env` sets LAB_DIR."""
    monkeypatch.setenv("LAB_DIR", str(tmp_path / "isolated-lab"))


@pytest.fixture(scope="session")
def fixture_data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A data dir holding an imdb.db built from the tiny fake dataset (built once per run)."""
    data_dir = tmp_path_factory.mktemp("data")
    raw = write_imdb_fixture(data_dir / "raw")
    build_index(
        BuildConfig(
            raw_dir=raw,
            out_path=data_dir / "imdb.db",
            min_titles=1,
            required_ids=(),
            download=False,
            this_year=FIXTURE_YEAR,
        )
    )
    return data_dir


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # An empty data dir by default, so tests never pick up a real local index.
    return Settings(env=Environment.TEST, git_sha="test-sha", data_dir=tmp_path)


@pytest.fixture
def indexed_settings(fixture_data_dir: Path) -> Settings:
    return Settings(env=Environment.TEST, git_sha="test-sha", data_dir=fixture_data_dir)


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # raise_server_exceptions=False so we can assert on the 500 error shape.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def indexed_client(indexed_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(indexed_settings), raise_server_exceptions=False) as test_client:
        yield test_client
