# LiveAvatar Context Provisioning (Email-Based)

This service exposes an **email-only** endpoint that ensures a LiveAvatar context exists for the user’s business.

It does **not** return the `context_id` to the caller. Instead, it **persists** the `context_id` into your backend configs via `POST /ai/contexts/`, so your backend login flow can fetch it later.

## Endpoint

- Method: `POST`
- Path: `/heygen/context`
- Content-Type: `application/json`

## Request Body

```json
{
  "admin_email": "admin@style.com"
}
```

Notes:
- The server resolves the `business_id` by calling the backend endpoint `GET /api/dashboard/admins/` and matching `email`.
- You do **not** send business_id, admin_id, language, or model.

## High-Level Flow

1. **Resolve business_id**
   - Calls backend: `GET /api/dashboard/admins/`
   - Finds the record where `email == admin_email` → `business_id`

2. **Fetch business name** (for naming / readability)
   - Calls backend: `GET /api/dashboard/business/{business_id}/`

3. **Detect existing LiveAvatar context (NO OpenAI call yet)**
   - Calls LiveAvatar: `GET https://api.liveavatar.com/v1/contexts?page=1&page_size=100`
   - Looks for an existing context whose `name` starts with:
     - `business:{business_id}:`

4. **If found → reuse it**
   - Returns the existing `context_id`
   - Also attempts to persist the mapping into backend: `POST /ai/contexts/`

5. **If not found → create one**
   - Builds knowledge base text from backend answers + documents (bilingual)
   - Generates persona prompt via OpenAI
   - Creates context via LiveAvatar:
     - `POST https://api.liveavatar.com/v1/contexts`
     - Body contains: `name`, `prompt`, `opening_text`
   - Persists mapping into backend: `POST /ai/contexts/`

## Context Naming Convention

To make detection stable and reliable, created contexts use this format:

- `business:{business_id}:{business_name}`

Detection is done by matching the prefix `business:{business_id}:`.

## Response (Success)

### Case A — Already Exists (Reused)

- `reused_existing: true`
- `message: "Context already found; continue login."`

Example:
```json
{
  "message": "Context already found; continue login."
}
```

### Case B — Created New

- `reused_existing: false`
- `message: "Context generated; go login now."`

Example:
```json
{
  "message": "Context generated and posted in backend configs; go login now."
}
```

## Response (Errors)

### 422 — Unknown Email

If `admin_email` is not found in `GET /api/dashboard/admins/`:

```json
{
  "detail": {
    "status": "error",
    "error_code": "ADMIN_EMAIL_NOT_FOUND",
    "message": "No admin found for email: ...",
    "request_id": "..."
  }
}
```

### 502 — LiveAvatar/OpenAI failure

Returned when LiveAvatar creation fails or when upstream errors occur.

## Backend Integration Hint (Login)

Recommended backend login behavior:

1. On successful login, call `POST /heygen/context` with the user’s `admin_email`.
2. On success, your backend can fetch the business context id from its own storage (created by `POST /ai/contexts/`).
3. If the message says "already found", you can proceed without onboarding.

## Required Environment Variables (service)

- `LIVEAVATAR_API_KEY`
- `OPENAI_API_KEY` (only needed when creating a new context)
- `BACKEND_API_URL`, `BACKEND_SUPERUSER_USERNAME`, `BACKEND_SUPERUSER_PASSWORD`
