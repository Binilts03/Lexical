from fastapi.testclient import TestClient

from app.main import app


def test_health_reports_service_and_schema() -> None:
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "nce-fs-engine-api",
        "schema_id": "nce-engagement-state-v1",
    }
