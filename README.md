# Neo4j E-Commerce Recommendation System

FastAPI + Async Neo4j e-commerce recommendation service.

This project is a small graph-based recommendation API. It records user-product interactions in Neo4j and generates recommendations using co-purchase patterns and collaborative filtering.

## Architecture

- **FastAPI** provides the REST API.
- **Neo4j 5 Community** stores users, products, orders, categories, brands, and their relationships.
- **Async Neo4j driver** executes Cypher queries.
- **Pydantic** validates API input and response data.
- **Docker Compose** runs Neo4j and the API locally.
- **Pytest** and **Ruff** provide testing and linting.

```text
Client
  |
  v
FastAPI routes
  |
  v
RecommendationService
  |
  v
Async Neo4j driver
  |
  v
Neo4j graph database
```

### Main Components

- `app/main.py` creates the FastAPI application and manages the Neo4j connection lifecycle.
- `app/api/routes.py` defines the REST endpoints.
- `app/services/recommender.py` contains interaction recording and recommendation queries.
- `app/db/neo4j.py` creates and manages the async Neo4j driver.
- `app/schemas/recommendations.py` defines Pydantic request and response models.
- `app/core/config.py` loads Neo4j and application settings from environment variables.
- `cypher/001_constraints_and_indexes.cypher` creates Neo4j constraints and indexes.
- `cypher/002_seed_sample_data.cypher` inserts example users, products, orders, categories, and brands.

## Graph Model

The Neo4j database uses these main entities:

- `User`
- `Product`
- `Order`
- `Category`
- `Brand`

Important relationships include:

```text
(User)-[:VIEWED]->(Product)
(User)-[:ADDED_TO_CART]->(Product)
(User)-[:PURCHASED]->(Product)
(User)-[:PLACED]->(Order)
(Order)-[:CONTAINS]->(Product)
(Product)-[:IN_CATEGORY]->(Category)
(Product)-[:BY_BRAND]->(Brand)
```

User IDs, product IDs, order IDs, category names, and brand names are uniquely constrained. A product index also covers `in_stock` and `price`.

![Neo4j ecommerce graph visualization](visualisation.svg)

## API Endpoints

All endpoints are prefixed with `/v1`.

### Health Check

```http
GET /v1/health
```

Response:

```json
{"status": "ok"}
```

### Record an Interaction

```http
POST /v1/interactions
```

Example body:

```json
{
  "user_id": "USR-1",
  "product_id": "SKU-101",
  "event_type": "PURCHASED",
  "order_id": "ORD-99"
}
```

Supported event types:

- `VIEWED`
- `ADDED_TO_CART`
- `PURCHASED`

The service creates or reuses the user and product nodes. Repeated interactions increment the relationship `count` and update `last_seen`.

If `order_id` is supplied, the service also creates or updates:

```text
(User)-[:PLACED]->(Order)-[:CONTAINS]->(Product)
```

### Frequently Bought Together

```http
GET /v1/recommendations/co-purchase/{product_id}?limit=10
```

This strategy:

1. Finds orders containing the target product.
2. Finds other products in those orders.
3. Counts how many distinct orders contain the pair.
4. Orders matches by co-purchase count.
5. Returns only products that are currently in stock.

The response includes the target ID, strategy name, product details, score, and recommendation reason.

### Recommendations for a User

```http
GET /v1/recommendations/user/{user_id}?limit=10
```

This collaborative-filtering strategy:

1. Finds products viewed or purchased by the target user.
2. Finds other users who interacted with those products.
3. Finds products viewed or purchased by those similar users.
4. Excludes products already purchased by the target user.
5. Scores purchases as `3` and cart additions as `1`.
6. Returns the highest-scoring in-stock products.

## Quick Start

```bash
cp .env.example .env
docker compose up -d neo4j
docker exec -i ecom-recsys-neo4j cypher-shell -u neo4j -p change_me_strong_password \
  < cypher/001_constraints_and_indexes.cypher
docker exec -i ecom-recsys-neo4j cypher-shell -u neo4j -p change_me_strong_password \
  < cypher/002_seed_sample_data.cypher
pytest -q
```

Replace `change_me_strong_password` if the password in `.env` or `docker-compose.yml` has changed.

On Windows PowerShell, initialize the database with:

```powershell
Get-Content -Raw -Encoding UTF8 .\cypher\001_constraints_and_indexes.cypher | docker exec -i ecom-recsys-neo4j cypher-shell -u neo4j -p your-password
Get-Content -Raw -Encoding UTF8 .\cypher\002_seed_sample_data.cypher | docker exec -i ecom-recsys-neo4j cypher-shell -u neo4j -p your-password
```

Replace `your-password` with the Neo4j password configured for the container.

### Run the API Locally

Install the package and development dependencies:

```bash
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

The API will be available at `http://localhost:8000`. Interactive API documentation is available at `http://localhost:8000/docs`.

### Ask the Graph in English

The standalone CLI uses a local Ollama model to translate an English question into
Cypher, then runs the query as a read transaction:

```bash
ollama pull llama3.1
python ask_neo4j.py "Which products are in the Audio category?"
```

Example output:

![Example English question and Neo4j results](image.png)

![Explained results for the English question and Neo4j results](image1.png)

![Raw results for the English question and Neo4j results](image2.png)

![Explained results for the English question and Neo4j results](image3.png)

Set `OLLAMA_HOST` and `OLLAMA_MODEL` in `.env` to use a different local Ollama
endpoint or model. The script prints a plain-English answer to your question. With the
default Ollama provider, Ollama must be running, and Neo4j must be reachable using the
configured connection settings.

#### Use OpenAI, Gemini or Claude instead of Ollama

The CLI uses Ollama by default. To switch to a hosted model, edit `.env`; no code
changes or extra packages are needed.

1. Create an API key with your provider:
   - OpenAI: <https://platform.openai.com/api-keys>
   - Gemini: <https://aistudio.google.com/apikey>
   - Claude: <https://console.anthropic.com/settings/keys>
2. Open `.env` (copy `.env.example` first if it does not exist) and set the three
   variables for your provider:

   | Provider | `LLM_PROVIDER` | `LLM_MODEL` (example, use any model your account can access) |
   | -------- | -------------- | ------------------------------------------------------------ |
   | OpenAI   | `openai`       | `gpt-4o-mini`                                                |
   | Gemini   | `gemini`       | `gemini-2.0-flash`                                           |
   | Claude   | `claude`       | `claude-3-5-haiku-latest`                                    |

   ```text
   LLM_PROVIDER=openai
   LLM_MODEL=gpt-4o-mini
   LLM_API_KEY=your_api_key_here
   ```

3. Run the CLI as usual:

   ```bash
   python ask_neo4j.py "Which products are in the Audio category?"
   ```

4. To go back to Ollama, set `LLM_PROVIDER=ollama` (or remove the `LLM_*` lines). In
   that case `OLLAMA_MODEL` is used unless `LLM_MODEL` is set.

Notes:

- `LLM_API_KEY` is a secret. Keep `.env` out of version control and never commit it.
- Hosted providers receive your question and, to write the answer, the query result rows.
  Use Ollama if that data must stay on your machine.
- If you see "returned HTTP 401/404", check the API key and model name.

Example questions:

```powershell
python ask_neo4j.py "Show in-stock products that cost less than $50"
python ask_neo4j.py "Which brands make products in the Audio category?"
python ask_neo4j.py "Which users viewed product SKU-101?"
python ask_neo4j.py "Which products were purchased with SKU-101?"
python ask_neo4j.py "Which orders contain SKU-101?"
python ask_neo4j.py "What products did user USR-1 purchase?"
python ask_neo4j.py "Show the most expensive products"
python ask_neo4j.py "Which orders contain SKU-101 and who ordered it?"
python ask_neo4j.py "who placed ORD-1"
```

### Run with Docker Compose

```bash
docker compose up --build
```

Docker Compose exposes:

- Neo4j HTTP: `7474`
- Neo4j Bolt: `7687`
- API: `8000`

Neo4j data and logs are stored in persistent Docker volumes.

## Configuration

The application reads settings from `.env`. The available variables are documented in `.env.example`:

```text
APP_ENV=development
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=change_me_strong_password
NEO4J_DATABASE=neo4j
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=llama3.1
LLM_PROVIDER=ollama
LLM_MODEL=
LLM_API_KEY=
DEFAULT_REC_LIMIT=10
```

When running the API in Docker Compose, Neo4j must use the URI `bolt://neo4j:7687`, not `bolt://localhost:7687`.

## Neo4j Lifecycle

When FastAPI starts:

1. The lifespan handler creates the async Neo4j driver.
2. It verifies database connectivity.
3. API requests receive the shared driver through FastAPI dependency injection.
4. The driver closes when the application shuts down.

## Testing and CI

The test suite currently verifies:

- Pydantic interaction event validation.
- The health endpoint without starting a Neo4j-backed application lifespan.

Run tests and linting with:

```bash
pytest -q
ruff check .
```

GitHub Actions runs both checks on Python 3.12 for pushes to `main` and pull requests.

## Current Scope

This project is a compact graph-based recommendation prototype. It does not yet include:

- Authentication or authorization
- A frontend application
- Recommendation caching or persistence
- An automated interaction ingestion pipeline
- Full integration tests against Neo4j
- Pagination beyond the `limit` query parameter
- Monitoring or recommendation quality metrics
- A fallback strategy for users with no interaction history
