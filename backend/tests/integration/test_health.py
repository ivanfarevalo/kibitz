from fastapi.testclient import TestClient

from kibitz import __version__
from kibitz.config import Environment, Settings
from kibitz.main import create_app


def test_health_reports_build_info(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "git_sha": "test-sha",
        "env": "test",
    }


def test_docs_are_served_outside_prod(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_docs_are_hidden_in_prod() -> None:
    prod = TestClient(create_app(Settings(env=Environment.PROD)))
    assert prod.get("/docs").status_code == 404
    assert prod.get("/openapi.json").status_code == 404
    assert prod.get("/api/v1/health").status_code == 200
