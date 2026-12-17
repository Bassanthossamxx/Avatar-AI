# Avatar AI Core

The AI service behind **AI Avatar**, a multi-tenant SaaS platform where businesses deploy interactive talking avatars on kiosks and apps. It answers customer questions from each business's own knowledge base, in **English and Arabic**, and provisions real-time streaming avatars through **HeyGen LiveAvatar**.

Works together with [Avatar-Backend](https://github.com/Bassanthossamxx/Avatar-Backend) (Django REST + PostgreSQL/pgvector), which stores businesses, documents and embeddings.

## Features

- **RAG chat per business:** `POST /chat/message` retrieves the most relevant chunks for a business and generates a grounded answer with OpenAI.
- **Lazy knowledge ingestion:** on a business's first question, its FAQ answers and uploaded documents are fetched from the backend, chunked, embedded and stored as vectors.
- **Bilingual:** `en` / `ar` questions, prompts and fallback messages.
- **LiveAvatar sessions:** `POST /heygen/session` creates a streaming session token for a chosen avatar, voice and context.
- **LiveAvatar context provisioning:** `POST /heygen/context` resolves the business from an admin email, builds its knowledge content, generates an avatar persona with GPT-4o, and reuses an existing context or creates a new one.
- **Reliable backend client:** JWT auth with automatic token refresh, clear error mapping (backend 5xx → 502) and a request ID on every error.
- **Non-blocking:** embedding, vector and LLM calls run in a thread pool so the async API stays responsive.

## Tech stack

Python 3.11 · FastAPI · LangChain · OpenAI (GPT-4o, embeddings) · HeyGen LiveAvatar API · Docker · Gunicorn/Uvicorn

## Architecture

```
Client (kiosk / Flutter app)
        │
        ▼
Avatar AI Core (FastAPI)
  ├── /chat/message ──► VectorStore ──► Avatar-Backend (/insert, /query · pgvector)
  │                 └─► LLM service ──► OpenAI
  └── /heygen/*     ──► LiveAvatar API (sessions, contexts)
```

## Project structure

```
main.py                  # FastAPI app, chat endpoint, ingestion, error handlers
config.py                # Environment config
routes/                  # LiveAvatar endpoints
services/                # Backend client, LLM service, LiveAvatar client and context logic
vector_stores/           # Embeddings + backend vector store client
scripts/                 # Token, backend fetch and chat concurrency test scripts
docs/                    # Flutter integration and LiveAvatar context flow
```

## Getting started

```bash
git clone https://github.com/Bassanthossamxx/Avatar-AI.git
cd Avatar-AI
cp .env.example .env     # then fill in your values
```

| Variable | Description |
|---|---|
| `OPENAI_API_KEY` | OpenAI API key |
| `BACKEND_API_URL` | Avatar-Backend base URL |
| `BACKEND_SUPERUSER_USERNAME` / `BACKEND_SUPERUSER_PASSWORD` | Backend service account |
| `LIVEAVATAR_API_KEY` | HeyGen LiveAvatar API key |
| `LIVEAVATAR_BASE_URL` | Optional, defaults to `https://api.liveavatar.com` |
| `LOG_LEVEL` | Optional, `INFO` by default |

**Run with Docker**

```bash
docker compose up --build
```

**Or locally**

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

API docs: http://localhost:8000/docs

## Example

```bash
curl -X POST http://localhost:8000/chat/message \
  -H "Content-Type: application/json" \
  -d '{"business_id": "26", "question": "Do you have vegan options?", "language": "en"}'
```

```json
{ "status": "success", "answer": "Yes, we offer several vegan dishes, including ..." }
```

## Docs

- [Flutter integration](docs/flutter_integration.md)
- [LiveAvatar context flow](docs/liveavatar_context_flow.md)
