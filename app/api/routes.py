from fastapi import APIRouter, Depends, Query
from neo4j import AsyncDriver
from app.db.neo4j import get_driver
from app.schemas.recommendations import InteractionEvent, RecommendationResponse
from app.services.recommender import RecommendationService

router = APIRouter(prefix="/v1", tags=["recommendations"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/interactions", status_code=202)
async def ingest_interaction(event: InteractionEvent, driver: AsyncDriver = Depends(get_driver)) -> dict[str, str]:
    await RecommendationService(driver).record_interaction(event)
    return {"status": "accepted"}


@router.get("/recommendations/co-purchase/{product_id}", response_model=RecommendationResponse)
async def get_co_purchase(product_id: str, limit: int = Query(default=10, ge=1, le=50), driver: AsyncDriver = Depends(get_driver)) -> RecommendationResponse:
    items = await RecommendationService(driver).frequently_bought_together(product_id=product_id, limit=limit)
    return RecommendationResponse(target_id=product_id, strategy="co_purchase", items=items)


@router.get("/recommendations/user/{user_id}", response_model=RecommendationResponse)
async def get_user_recommendations(user_id: str, limit: int = Query(default=10, ge=1, le=50), driver: AsyncDriver = Depends(get_driver)) -> RecommendationResponse:
    items = await RecommendationService(driver).collaborative_for_user(user_id=user_id, limit=limit)
    return RecommendationResponse(target_id=user_id, strategy="collaborative_filtering", items=items)
