from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes import router
from app.schemas.recommendations import InteractionEvent, InteractionType


def test_interaction_schema_validation() -> None:
    event = InteractionEvent(user_id="USR-1", product_id="SKU-101", event_type=InteractionType.PURCHASED, order_id="ORD-99")
    assert event.event_type == InteractionType.PURCHASED


def test_health_endpoint_without_db_lifespan() -> None:
    test_app = FastAPI()
    test_app.include_router(router)
    client = TestClient(test_app)
    resp = client.get("/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
