# Avatar AI Core API

This repository contains the source code for the "Avatar" AI Core service. This is a FastAPI application that serves as the central "brain" for generating intelligent, interactive avatar responses.

## Overview

The primary function of this service is to provide a Retrieval-Augmented Generation (RAG) pipeline. It connects to a backend database to retrieve client-specific knowledge and uses OpenAI's Large Language Models (LLMs) to generate context-aware, human-like answers to user questions.

## Core Features

-   **Knowledge Ingestion:** An API endpoint (`/ingest`) to process PDF documents, create vector embeddings, and store them in the backend's vector database.
-   **Intelligent Querying:** An API endpoint (`/query`) that takes a user's question, retrieves the most relevant information from the knowledge base, and uses an LLM to generate a precise, final answer.
-   **Abstracted Architecture:** The service is designed with a clean separation between the API logic and the underlying data/AI services, allowing for easy swapping of components (e.g., switching from a mock database to a live one).

## Flutter Integration

See [docs/flutter_integration.md](docs/flutter_integration.md) for login + required IDs + request/response examples.

## LiveAvatar

This service exposes:
- `POST /heygen/session`: Create a LiveAvatar session token (requires `avatar_id` + `voice_id` + `context_id`).
- `POST /heygen/context`: Create a LiveAvatar context for a business (resolve business by admin email, build KB from backend, generate persona with OpenAI, list contexts to reuse if already created, otherwise create a new one).

Required env vars:
- `LIVEAVATAR_API_KEY`: used as `x-api-key` for HeyGen/LiveAvatar.

Optional env vars:
- `LIVEAVATAR_BASE_URL`: defaults to `https://api.liveavatar.com`.

Example create-context request:

```bash
curl -X POST http://127.0.0.1:8000/heygen/context \
    -H "Content-Type: application/json" \
    -d "{\"admin_email\":\"admin@style.com\"}"
```

Full flow + response contract:
- [docs/liveavatar_context_flow.md](docs/liveavatar_context_flow.md)

## Getting Started

### Prerequisites

-   Python 3.11+
-   An OpenAI API key
-   Access credentials for the backend vector store API

### Installation & Setup

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/ShadaElewa/avatar-ai-core.git
    cd avatar-ai-core
    ```

2.  **Create and activate a virtual environment:**
    ```bash
    python -m venv venv
    source venv/bin/activate  # On Windows: .\venv\Scripts\activate
    ```

3.  **Install dependencies:**
    ```bash
    pip install -r requirements.txt
    ```

4.  **Configure environment variables:**
    -   Create a file named `.env` in the root of the project.
    -   Add the following variables with your credentials:
        ```env
        OPENAI_API_KEY="sk-..."
        BACKEND_API_URL="http://..."
        BACKEND_API_TOKEN="ey..."
        ```

### Running the Service

To run the API server for local development, use the following command:

```bash
uvicorn main:app --reload