import pytest

from ask_neo4j import validate_cypher


def test_validate_cypher_accepts_read_query() -> None:
    validate_cypher(
        "MATCH (p:Product) WHERE p.name CONTAINS 'CREATE' "
        "RETURN p.name AS name LIMIT 10"
    )


@pytest.mark.parametrize(
    "query",
    [
        "CREATE (p:Product) RETURN p",
        "MATCH (p:Product) DELETE p",
        "MATCH (p:Product) CALL db.labels() YIELD label RETURN label",
        "MATCH (p:Product) RETURN p; MATCH (u:User) RETURN u",
        "RETURN 1",
        "MATCH (p:Product) // comment\nRETURN p",
    ],
)
def test_validate_cypher_rejects_unsafe_or_invalid_query(query: str) -> None:
    with pytest.raises(ValueError):
        validate_cypher(query)
