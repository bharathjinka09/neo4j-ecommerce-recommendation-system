from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.api.routes import router
from app.db.neo4j import neo4j_manager


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await neo4j_manager.connect()
    try:
        yield
    finally:
        await neo4j_manager.close()


app = FastAPI(title="Neo4j E-Commerce Recommendation API", version="0.1.0", lifespan=lifespan)
app.include_router(router)
