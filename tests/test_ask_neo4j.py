import pytest

from ask_neo4j import extract_cypher, validate_cypher


def test_validate_cypher_accepts_read_query() -> None:
    validate_cypher(
        "MATCH (p:Product) WHERE p.name CONTAINS 'CREATE' "
        "RETURN p.name AS name LIMIT 10"
    )


def test_extract_cypher_from_explanatory_markdown() -> None:
    response = (
        "Here is the Cypher query:\n\n"
        "```cypher\n"
        'MATCH (p:Product)-[:IN_CATEGORY]->(c:Category { name: "Audio" })\n'
        "RETURN p\n"
        "LIMIT 25\n"
        "```"
    )

    query = extract_cypher(response)

    assert query == (
        'MATCH (p:Product)-[:IN_CATEGORY]->(c:Category { name: "Audio" })\n'
        "RETURN p\n"
        "LIMIT 25"
    )
    validate_cypher(query)


def test_extract_cypher_rejects_multiple_fenced_blocks() -> None:
    with pytest.raises(ValueError, match="at most one"):
        extract_cypher("```cypher\nMATCH (p:Product) RETURN p\n```\n```text\nextra\n```")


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
