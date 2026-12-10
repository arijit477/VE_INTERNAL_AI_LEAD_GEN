from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.mark.parametrize(("db", "queue", "code"), [(True, True, 200), (False, True, 503),
                                                   (True, False, 503), (False, False, 503)])
def test_service_status(db: bool, queue: bool, code: int) -> None:
    with TestClient(app) as client, patch("app.main.database_ready", AsyncMock(return_value=db)), \
            patch("app.main.queue_ready", AsyncMock(return_value=queue)):
        assert client.get("/api/v1/health/live").json() == {"status": "live"}
        response = client.get("/api/v1/health/ready")
        assert response.status_code == code
        assert response.json()["database"] == db
        assert response.json()["queue"] == queue
        assert response.json()["checked_at"]
