import argparse
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError

from app.core.config import settings

MAX_RESULTS = 100
SCHEMA = """
Nodes and properties:
- User(user_id)
- Product(product_id, name, price, in_stock)
- Order(order_id, created_at)
- Category(name)
- Brand(name)

Relationships:
- (User)-[:VIEWED|ADDED_TO_CART|PURCHASED]->(Product)
- (User)-[:PLACED]->(Order)
- (Order)-[:CONTAINS]->(Product)
- (Product)-[:IN_CATEGORY]->(Category)
- (Product)-[:BY_BRAND]->(Brand)
"""
READ_ONLY_KEYWORDS = re.compile(
    r"\b(?:ALTER|CALL|CREATE|DELETE|DENY|DETACH|DROP|FOREACH|GRANT|LOAD|MERGE|REMOVE|REVOKE|SET|SHOW|START|STOP|TERMINATE|USE)\b",
    re.IGNORECASE,
)
STRING_LITERAL = re.compile(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"")


def validate_cypher(query: str) -> None:
    sanitized = STRING_LITERAL.sub(" ", query)
    if re.search(r"`|;|//|/\*|\*/", sanitized):
        raise ValueError("Generated Cypher contains a disallowed identifier, comment, or statement separator.")
    if not re.match(r"\s*(?:OPTIONAL\s+)?MATCH\b", sanitized, re.IGNORECASE):
        raise ValueError("Generated Cypher must start with MATCH or OPTIONAL MATCH.")
    if READ_ONLY_KEYWORDS.search(sanitized):
        raise ValueError("Generated Cypher contains a disallowed write or administrative clause.")


def generate_cypher(question: str) -> str:
    prompt = f"""Convert the user's question into exactly one read-only Neo4j Cypher query.
Use only the graph schema below. Do not invent labels, relationships, or properties.
The query must start with MATCH or OPTIONAL MATCH, must return useful fields, and should
include LIMIT 25 unless the user asks for fewer results. Never use CALL, procedures,
comments, multiple statements, or any write or administrative clause. Return only Cypher.

Schema:
{SCHEMA}

User question: {question}"""
    payload = json.dumps({
        "model": settings.ollama_model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
    }).encode("utf-8")
    request = Request(
        f"{settings.ollama_host.rstrip('/')}/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"Ollama returned HTTP {exc.code}. Is the configured model available?") from exc
    except URLError as exc:
        raise RuntimeError(f"Could not connect to Ollama at {settings.ollama_host}.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Ollama returned an invalid response.") from exc

    try:
        query = result["message"]["content"].strip()
    except (KeyError, TypeError) as exc:
        raise RuntimeError("Ollama response did not contain generated Cypher.") from exc

    if query.startswith("```"):
        query = re.sub(r"\A```(?:cypher)?\s*|\s*```\Z", "", query, flags=re.IGNORECASE).strip()
    validate_cypher(query)
    return query


def ask_neo4j(question: str) -> tuple[str, list[dict[str, object]], bool]:
    query = generate_cypher(question)
    with GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password),
    ) as driver:
        driver.verify_connectivity()
        with driver.session(database=settings.neo4j_database) as session:
            records = session.execute_read(
                lambda tx: tx.run(query).fetch(MAX_RESULTS + 1)
            )
    rows = [record.data() for record in records[:MAX_RESULTS]]
    return query, rows, len(records) > MAX_RESULTS


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ask the Neo4j ecommerce graph a question in English using local Ollama."
    )
    parser.add_argument("question", nargs="?", help="Question to ask in plain English")
    args = parser.parse_args()
    question = args.question or input("Ask about the ecommerce graph: ").strip()
    if not question:
        parser.error("A question is required.")

    try:
        query, rows, truncated = ask_neo4j(question)
    except (RuntimeError, ValueError, Neo4jError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")

    print("Cypher:")
    print(query)
    print(f"\nResults ({len(rows)} rows):")
    print(json.dumps(rows, indent=2, default=str))
    if truncated:
        print(f"\nShowing the first {MAX_RESULTS} results.")


if __name__ == "__main__":
    main()
