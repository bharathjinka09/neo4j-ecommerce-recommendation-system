from collections.abc import AsyncGenerator
from neo4j import AsyncDriver, AsyncGraphDatabase
from app.core.config import settings


class Neo4jManager:
    def __init__(self) -> None:
        self._driver: AsyncDriver | None = None

    async def connect(self) -> None:
        if self._driver is None:
            self._driver = AsyncGraphDatabase.driver(
                settings.neo4j_uri,
                auth=(settings.neo4j_user, settings.neo4j_password),
                max_connection_pool_size=50,
            )
            await self._driver.verify_connectivity()

    async def close(self) -> None:
        if self._driver is not None:
            await self._driver.close()
            self._driver = None

    @property
    def driver(self) -> AsyncDriver:
        if self._driver is None:
            raise RuntimeError("Neo4j driver is not initialized")
        return self._driver


neo4j_manager = Neo4jManager()


async def get_driver() -> AsyncGenerator[AsyncDriver, None]:
    yield neo4j_manager.driver
