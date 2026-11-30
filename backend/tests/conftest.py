from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from kibitz.config import Environment, Settings
from kibitz.main import create_app


@pytest.fixture
def settings() -> Settings:
    return Settings(env=Environment.TEST, git_sha="test-sha")


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # raise_server_exceptions=False so we can assert on the 500 error shape.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
