from enum import StrEnum
from pydantic import BaseModel, Field


class InteractionType(StrEnum):
    VIEWED = "VIEWED"
    ADDED_TO_CART = "ADDED_TO_CART"
    PURCHASED = "PURCHASED"


class InteractionEvent(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=128)
    product_id: str = Field(..., min_length=1, max_length=128)
    event_type: InteractionType
    order_id: str | None = Field(default=None, max_length=128)


class RecommendationItem(BaseModel):
    product_id: str
    name: str
    price: float
    score: float
    reason: str


class RecommendationResponse(BaseModel):
    target_id: str
    strategy: str
    items: list[RecommendationItem]
