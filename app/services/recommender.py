from neo4j import AsyncDriver, RoutingControl
from app.core.config import settings
from app.schemas.recommendations import InteractionEvent, RecommendationItem


class RecommendationService:
    def __init__(self, driver: AsyncDriver, database: str | None = None) -> None:
        self._driver = driver
        self._database = database or settings.neo4j_database

    async def record_interaction(self, event: InteractionEvent) -> None:
        rel_map = {"VIEWED": "VIEWED", "ADDED_TO_CART": "ADDED_TO_CART", "PURCHASED": "PURCHASED"}
        rel_type = rel_map[event.event_type.value]
        query = f"""
        MERGE (u:User {{user_id: $user_id}})
        MERGE (p:Product {{product_id: $product_id}})
        MERGE (u)-[r:{rel_type}]->(p)
        ON CREATE SET r.count = 1, r.last_seen = timestamp()
        ON MATCH SET r.count = coalesce(r.count, 0) + 1, r.last_seen = timestamp()
        WITH u, p
        FOREACH (_ IN CASE WHEN $order_id IS NULL THEN [] ELSE [1] END |
            MERGE (o:Order {{order_id: $order_id}})
            MERGE (u)-[:PLACED]->(o)
            MERGE (o)-[:CONTAINS]->(p)
        )
        """
        await self._driver.execute_query(
            query, user_id=event.user_id, product_id=event.product_id,
            order_id=event.order_id, database_=self._database, routing_=RoutingControl.WRITE,
        )

    async def frequently_bought_together(self, product_id: str, limit: int = 10) -> list[RecommendationItem]:
        query = """
        MATCH (p:Product {product_id: $product_id})<-[:CONTAINS]-(o:Order)-[:CONTAINS]->(rec:Product)
        WHERE rec.product_id <> $product_id AND coalesce(rec.in_stock, true) = true
        WITH rec, count(DISTINCT o) AS co_orders
        ORDER BY co_orders DESC, rec.name ASC
        LIMIT $limit
        RETURN rec.product_id AS product_id, coalesce(rec.name, rec.product_id) AS name,
               coalesce(rec.price, 0.0) AS price, toFloat(co_orders) AS score,
               "Frequently bought together" AS reason
        """
        records, _, _ = await self._driver.execute_query(
            query, product_id=product_id, limit=limit, database_=self._database, routing_=RoutingControl.READ,
        )
        return [RecommendationItem(**r.data()) for r in records]

    async def collaborative_for_user(self, user_id: str, limit: int = 10) -> list[RecommendationItem]:
        query = """
        MATCH (u:User {user_id: $user_id})-[:PURCHASED|VIEWED]->(seed:Product)<-[:PURCHASED|VIEWED]-(peer:User)
        WHERE peer.user_id <> $user_id
        MATCH (peer)-[r:PURCHASED|ADDED_TO_CART]->(rec:Product)
        WHERE NOT (u)-[:PURCHASED]->(rec) AND coalesce(rec.in_stock, true) = true
        WITH rec, sum(CASE type(r) WHEN 'PURCHASED' THEN 3.0 ELSE 1.0 END) AS score
        ORDER BY score DESC, rec.name ASC
        LIMIT $limit
        RETURN rec.product_id AS product_id, coalesce(rec.name, rec.product_id) AS name,
               coalesce(rec.price, 0.0) AS price, toFloat(score) AS score,
               "Similar shoppers also bought" AS reason
        """
        records, _, _ = await self._driver.execute_query(
            query, user_id=user_id, limit=limit, database_=self._database, routing_=RoutingControl.READ,
        )
        return [RecommendationItem(**r.data()) for r in records]
