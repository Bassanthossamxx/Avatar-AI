# Flutter Integration Guide (Avatar Backend + Avatar AI Core)

This guide is for Flutter developers integrating:

1) **Backend auth + business/admin discovery** (Avatar Backend)
2) **Chat** endpoint (Avatar AI Core)
3) **HeyGen / LiveAvatar session token** endpoint (Avatar AI Core)

> Important: You **must login first** using the backend to get `admin_id`, `business_id`, and HeyGen avatar/context IDs.

---

## Base URLs

- **Avatar Backend (production):**
  - `https://avatar-backend-gdv6e.ondigitalocean.app`

- **Avatar AI Core (production):**
  - `https://avatarai-kctyr.ondigitalocean.app`


---

## 1) Login (Required First)

### Endpoint

`POST /api/admin/login/`

Full URL:

`https://avatar-backend-gdv6e.ondigitalocean.app/api/admin/login/`

### Headers

- `Content-Type: application/json`
- `Accept: application/json`

### Body

```json
{
  "email": "admin2@style.com",
  "password": "YOUR_PASSWORD"
}
```

### Success Response (Example)

Backend returns tokens + admin + business + avatar config:

```json
{
  "access": "<JWT_ACCESS>",
  "refresh": "<JWT_REFRESH>",
  "device_count": 1,
  "admin": {
    "id": 53,
    "full_name": "New Admin",
    "email": "admin@style.com",
    "business": 65
  },
  "avatarconfig": {
    "avatar_uuid_heygen": "test-74c0-4210-8670-81ceab4efd0d",
    "avatar_name": "man",
    "avatar_preview_url": "link",
    "context_uuid_heygen": "test-fb8a-4db3-830f-b6986355db38"
  },
  "heygen_api_key": "<HEYGEN_API_KEY>" #for you if needed in anything
}
```

### What to Save (Persist in Flutter)

Store these values (secure storage recommended):

- `access` (JWT access token)
- `refresh` (JWT refresh token)
- `admin.id` → this is your `admin_id`
- `admin.business` → this is your `business_id`
- `avatarconfig.avatar_uuid_heygen` → this is your `avatar_id` for `/heygen/session`
- `avatarconfig.context_uuid_heygen` → this is your `context_id` for `/heygen/session`
- `voice_id` → required for `/heygen/session` (must be provided by your HeyGen/LiveAvatar setup; store it in backend config or ship it in your app config)
- `heygen_api_key` (not required for calling AI Core endpoints, but keep it for other HeyGen-related features)

---

## 2) Create HeyGen / LiveAvatar Session Token

Use this when you want to start a LiveAvatar session.

### Endpoint (AI Core)

`POST /heygen/session`

Full URL :

`https://avatarai-kctyr.ondigitalocean.app/heygen/session`

### Headers

- `Content-Type: application/json`
- `Accept: application/json`

> Note: This endpoint does **not** require backend JWT. AI Core validates `business_id` + `admin_id` by calling the backend server-side.

### Body

Required:
- `business_id`
- `admin_id`
- `avatar_id`
- `voice_id`
- `context_id`

Optional:
- `language` (defaults to `"en"`)

```json
{
  "business_id": "65",
  "admin_id": 53,
  "avatar_id": "200eba85-74c0-4210-8670-81ceab4efd0d",
  "voice_id": "test",
  "context_id": "2cceb171-fb8a-4db3-830f-b6986355db38",
  "language": "en"
}
```

### Success Response

```json
{
  "session_id": "9b4162e3-4a91-4c40-8ea8-bc2592d8f4a6",
  "session_token": "<SESSION_JWT>",
  "message": "Session token created successfully,Now You Can Start Session With LiveAvatar"
}
```

### Common Errors

#### Invalid `business_id`
HTTP `422`

```json
{
  "detail": {
    "status": "error",
    "error_code": "INVALID_BUSINESS_ID",
    "message": "Invalid business_id. Please send a business_id that exists in the backend.",
    "request_id": "<uuid>",
    "backend_status": 400,
    "backend_body": {
      "business": [
        "Select a valid choice. That choice is not one of the available choices."
      ]
    },
    "hint": {
      "for_flutter": "Send a business_id that exists in the backend."
    }
  }
}
```

#### Invalid `admin_id` (not in business admins)
HTTP `422`

```json
{
  "detail": {
    "status": "error",
    "error_code": "INVALID_ADMIN_ID",
    "message": "Invalid admin_id. This admin does not belong to the provided business_id.",
    "request_id": "<uuid>",
    "business_id": "65",
    "admin_id": 999,
    "valid_admin_ids": [48, 53, 56],
    "hint": {
      "for_flutter": "Call GET /api/dashboard/business/{business_id}/ and pick an admin id from the admins list.",
      "sample_body": {
        "business_id": "65",
        "admin_id": 48,
        "avatar_id": "200eba85-74c0-4210-8670-81ceab4efd0d",
        "voice_id": "test",
        "context_id": "2cceb171-fb8a-4db3-830f-b6986355db38",
        "language": "en"
      }
    }
  }
}
```

#### LiveAvatar upstream error
HTTP `422` or `502`

```json
{
  "detail": {
    "status": "error",
    "error_code": "LIVEAVATAR_REQUEST_FAILED",
    "message": "LiveAvatar session token request failed.",
    "request_id": "<uuid>",
    "upstream_status": 422,
    "upstream_body": {"message": "..."},
    "hint": {
      "for_flutter": "Verify you are POSTing JSON with required fields (including voice_id) and Content-Type: application/json. language is optional and defaults to en.",
      "sample_body": {
        "business_id": "65",
        "admin_id": 53,
        "avatar_id": "...",
        "voice_id": "...",
        "context_id": "...",
        "language": "en"
      }
    }
  }
}
```

---

## 3) Chat Endpoint

Use this to get an AI response based on the business knowledge base.

### Endpoint (AI Core)

`POST /chat/message`

Full URL:

`https://avatarai-kctyr.ondigitalocean.app/chat/message`

### Headers

- `Content-Type: application/json`
- `Accept: application/json`

### Body

Required:
- `business_id`
- `question`
- `language` (currently required and must be `"en"` or `"ar"`)

```json
{
  "business_id": "65",
  "question": "Do you have vegan options?",
  "language": "en"
}
```

### Success Response

```json
{
  "status": "success",
  "answer": "..."
}
```

### Errors

If the backend request fails (invalid business, auth issues, backend downtime), AI Core returns a structured error like:

```json
{
  "status": "error",
  "error_code": "BACKEND_REQUEST_FAILED",
  "message": "Invalid business_id. Please send a business_id that exists in the backend.",
  "request_id": "<uuid>",
  "backend_status": 400,
  "backend_body": {"business": ["Select a valid choice..."]},
  "path": "/chat/message"
}
```

---

## Notes / Gotchas

- `business_id` is a string in AI Core requests.
- `admin_id` is an integer.
- For HeyGen session, `avatar_id` and `context_id` come from the backend `avatarconfig`.
- If `avatarconfig` is `null`, you can’t create a HeyGen session until the business has HeyGen avatar config assigned.
