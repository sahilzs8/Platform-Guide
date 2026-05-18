# Omnizen Setup Guide

## Prerequisites

- **Python 3.11+**
- **Node.js 18+** (for frontend)
- **Docker & Docker Compose** — PostgreSQL, Redis, and Qdrant all run as containers; no separate installs needed
- **uv** — Python package manager ([install](https://docs.astral.sh/uv/getting-started/installation/))

Install Python and Node via Homebrew if needed:

```bash
brew install python@3.11 node
brew install uv
```

---

## 1. Clone & Configure Environment

```bash
git clone <repo-url>
cd omnizen

# Copy env template and fill in your values
cp env.template .env
```

Edit `.env` and populate all required fields:

| Section | Key Variables |
|---|---|
| **Database** | `DATABASE_URL`, `DATABASE_HOST`, `DATABASE_USER_NAME`, `DATABASE_PASSWORD` |
| **Azure AI** | `AZURE_AI_API_KEY`, `AZURE_AI_API_BASE` |
| **AWS / S3** | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `S3_BUCKET_NAME` |
| **Redis** | `REDIS_HOST`, `REDIS_PORT` |
| **Qdrant** | `QDRANT_HOST`, `QDRANT_PORT` |
| **mem0 / Embeddings** | `EMBEDDING_AZURE_ENDPOINT`, `EMBEDDING_AZURE_DEPLOYMENT`, `LLM_AZURE_DEPLOYMENT` |

---

## 2. Start Infrastructure (Docker)

Start PostgreSQL, Redis, and Qdrant locally:

```bash
docker-compose up postgres-local redis-local qdrant -d
```

Verify all three are healthy:

```bash
docker ps
```

---

## 3. Install Python Dependencies

```bash
uv sync
```

---

## 4. Run Database Migrations

```bash
cd app
alembic upgrade head
cd ..
```

---

## 5. Start the Backend

```bash
uv run uvicorn app.main:app --reload
```

API will be available at `http://localhost:8000`.  
Swagger docs: `http://localhost:8000/docs`

---

## 6. Start the TaskIQ Worker

In a separate terminal:

```bash
uv run taskiq worker app.core.taskiq_broker:taskiq_broker
```

---

## 7. Start the Frontend

```bash
cd streamlit_app
streamlit run app.py
```

---


## Full Docker Stack

To run everything (backend, workers, frontend, nginx) via Docker:

```bash
# Build images first
docker build -f Dockerfile.backend -t omnizen-fastapi-app .
docker build -f Dockerfile.streamlit -t omnizen-streamlit .

# Start all services
docker-compose up -d
```

App will be proxied through nginx at `http://localhost:80`.

---

## Verify Setup

```bash
# Health check
curl http://localhost:8000/ping

# Run tests
pytest

# Test workflow engine
uv run python verify_workflow.py
```

---

## Troubleshooting

**Migrations fail**: Ensure `DATABASE_URL` in `.env` points to a running PostgreSQL instance and the database exists.

**Redis connection error**: Confirm `REDIS_HOST` and `REDIS_PORT` match the running container (`localhost:6379` for local Docker).

**Qdrant unavailable**: The default local Qdrant runs on `http://localhost:6333`. Set `QDRANT_HOST=localhost` and `QDRANT_PORT=6333` in `.env`.

**Python environment issues**: Always use `uv run python ...` (not plain `python`) to ensure the project virtualenv is active.
