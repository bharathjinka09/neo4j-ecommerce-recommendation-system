import argparse
import json
import logging
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError

from app.core.config import settings

logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)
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


def extract_cypher(response: str) -> str:
    fenced_queries = re.findall(
        r"```(?:cypher)?\s*(.*?)```",
        response,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if len(fenced_queries) > 1:
        raise ValueError("The model response must contain at most one fenced Cypher query.")
    if fenced_queries:
        return fenced_queries[0].strip()
    return response.strip()


def build_request(provider: str, prompt: str) -> tuple[Request, object]:
    if provider not in {"ollama", "openai", "gemini", "claude"}:
        raise RuntimeError("LLM_PROVIDER must be one of: ollama, openai, gemini, claude.")
    model = settings.llm_model or (settings.ollama_model if provider == "ollama" else "")
    if provider != "ollama" and not (model and settings.llm_api_key):
        raise RuntimeError("LLM_MODEL and LLM_API_KEY must be set in .env for this provider.")
    json_headers = {"Content-Type": "application/json"}
    messages = [{"role": "user", "content": prompt}]

    if provider == "ollama":
        url = f"{settings.ollama_host.rstrip('/')}/api/chat"
        body = {"model": model, "messages": messages, "stream": False}
        headers = json_headers
        parse = lambda r: r["message"]["content"]
    elif provider == "openai":
        url = "https://api.openai.com/v1/chat/completions"
        body = {"model": model, "messages": messages}
        headers = {**json_headers, "Authorization": f"Bearer {settings.llm_api_key}"}
        parse = lambda r: r["choices"][0]["message"]["content"]
    elif provider == "claude":
        url = "https://api.anthropic.com/v1/messages"
        body = {"model": model, "max_tokens": 1024, "messages": messages}
        headers = {**json_headers, "x-api-key": settings.llm_api_key, "anthropic-version": "2023-06-01"}
        parse = lambda r: r["content"][0]["text"]
    elif provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {"contents": [{"parts": [{"text": prompt}]}]}
        headers = {**json_headers, "x-goog-api-key": settings.llm_api_key}
        parse = lambda r: r["candidates"][0]["content"]["parts"][0]["text"]
    else:
        raise RuntimeError("LLM_PROVIDER must be one of: ollama, openai, gemini, claude.")
    return Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"), parse


def chat(prompt: str) -> str:
    provider = settings.llm_provider.strip().lower()
    request, parse = build_request(provider, prompt)
    try:
        with urlopen(request, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"{provider} returned HTTP {exc.code}. Check the model name and API key.") from exc
    except URLError as exc:
        raise RuntimeError(f"Could not connect to {provider}.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"{provider} returned an invalid response.") from exc
    try:
        return parse(result).strip()
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise RuntimeError(f"{provider} response did not contain any text.") from exc


def generate_cypher(question: str) -> str:
    prompt = f"""Convert the user's question into exactly one read-only Neo4j Cypher query.
Use only the graph schema below. Do not invent labels, relationships, or properties.
The query must start with MATCH or OPTIONAL MATCH, must return useful fields, and should
include LIMIT 25 unless the user asks for fewer results. Never use CALL, procedures,
comments, multiple statements, or any write or administrative clause. Return only Cypher.
Follow relationship directions exactly as written in the schema. Products are identified by
product_id. Who placed an order is found through (User)-[:PLACED]->(Order); who purchased a
product is (User)-[:PURCHASED]->(Product); orders holding a product are (Order)-[:CONTAINS]->(Product).

Schema:
{SCHEMA}

Example:
Question: Which orders contain product P1 and who placed them?
Cypher: MATCH (u:User)-[:PLACED]->(o:Order)-[:CONTAINS]->(p:Product {{product_id: 'P1'}}) RETURN o.order_id, u.user_id LIMIT 25

User question: {question}"""
    query = extract_cypher(chat(prompt))
    validate_cypher(query)
    return query


def describe_row(row: dict[str, object]) -> str:
    return ", ".join(f"{key.replace('_', ' ')}: {value}" for key, value in row.items())


def fallback_answer(rows: list[dict[str, object]]) -> str:
    if not rows:
        return "No matching results were found."
    lines = [f"I found {len(rows)} result{'s' if len(rows) != 1 else ''}:"]
    lines += [f"{i}. {describe_row(row)}" for i, row in enumerate(rows, 1)]
    return "\n".join(lines)


def explain_results(question: str, rows: list[dict[str, object]]) -> str:
    if not rows:
        return "No matching results were found."
    prompt = f"""Answer the user's question in clear, natural English using only the data below.
Do not use JSON, code, or Cypher. Be concise, and mention every item when there are few.

Question: {question}
Data: {json.dumps(rows, default=str)}"""
    try:
        answer = chat(prompt)
    except RuntimeError:
        return fallback_answer(rows)
    return answer or fallback_answer(rows)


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
        description="Ask the Neo4j ecommerce graph a question in English using a configurable LLM (Ollama, OpenAI, Gemini or Claude)."
    )
    parser.add_argument("question", nargs="?", help="Question to ask in plain English")
    args = parser.parse_args()
    question = args.question or input("Ask about the ecommerce graph: ").strip()
    if not question:
        parser.error("A question is required.")

    try:
        _query, rows, truncated = ask_neo4j(question)
    except (RuntimeError, ValueError, Neo4jError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")

    print(explain_results(question, rows))
    if truncated:
        print(f"\nShowing the first {MAX_RESULTS} results.")


if __name__ == "__main__":
    main()
