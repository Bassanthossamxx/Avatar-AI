from __future__ import annotations

import uuid

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field

from services.heygen_liveavatar_client import LiveAvatarUpstreamError
from services.heygen_liveavatar_service import LiveAvatarService
from services.heygen_context import (
    build_backend_kb_content,
    create_liveavatar_context,
    find_existing_liveavatar_context_id_for_business,
    generate_context_persona,
    make_liveavatar_context_name,
    maybe_refresh_liveavatar_context_for_business,
)
from services.app_state import get_backend_client


router = APIRouter()
service = LiveAvatarService()


def _safe_json(response: requests.Response):
    try:
        return response.json()
    except Exception:
        return response.text


def _humanize_backend_error(status_code: int | None, body) -> str:
    if isinstance(body, dict):
        business_errors = body.get("business")
        if isinstance(business_errors, list) and any(
            isinstance(x, str) and "select a valid choice" in x.lower() for x in business_errors
        ):
            return "Invalid business_id. Please send a business_id that exists in the backend."

        detail = body.get("detail") or body.get("message")
        if isinstance(detail, str) and detail.strip():
            return detail

    if isinstance(body, str) and body.strip():
        return body

    if status_code == 404:
        return "Requested resource was not found in the backend."
    if status_code in (401, 403):
        return "Backend authentication/authorization failed."
    if status_code and status_code >= 500:
        return "Backend service error."
    return "Backend request failed."


class CreateSessionTokenRequest(BaseModel):
    business_id: str = Field(
        ..., description="Business ID from your backend (not sent to LiveAvatar).", examples=["26"]
    )
    admin_id: int = Field(
        ...,
        description="Admin user ID that must belong to the business (validated in backend).",
        examples=[48],
    )
    avatar_id: str = Field(..., description="LiveAvatar avatar_id", examples=["test"])
    voice_id: str = Field(
        ..., description="LiveAvatar voice_id (required)", min_length=1, examples=["test"]
    )
    context_id: str = Field(..., description="LiveAvatar context_id", examples=["test"])
    language: str = Field(
        "en",
        description="Language code (optional; defaults to en)",
        examples=["en"],
    )


class CreateSessionTokenResponse(BaseModel):
    session_id: str
    session_token: str
    message: str = Field("Session token created successfully,Now You Can Start Session With LiveAvatar", description="Human-readable status message")


class CreateContextRequest(BaseModel):
    admin_email: EmailStr = Field(
        ..., description="Admin email used to resolve business_id from backend.", examples=["admin@style.com"]
    )


class CreateContextResponse(BaseModel):
    message: str = Field(
        "Context created successfully.",
        description="Human-readable status message",
    )


@router.post(
    "/session",
    response_model=CreateSessionTokenResponse,
    summary="Create LiveAvatar session token",
    responses={
        422: {"description": "Validation error (invalid business_id or upstream validation)."},
        502: {"description": "Upstream LiveAvatar error."},
        500: {"description": "Unexpected server error."},
    },
)
async def create_session_token(body: CreateSessionTokenRequest):
    request_id = str(uuid.uuid4())

    print(
        f"\n--- [HEYGEN] Received session request request_id={request_id} "
        f"business_id={body.business_id} admin_id={body.admin_id} avatar_id={body.avatar_id} voice_id={body.voice_id} context_id={body.context_id} language={body.language} ---"
    )

    try:
        print(f"[HEYGEN] request_id={request_id} Step 0/3: Validating business_id + admin_id in backend...")
        backend_client = get_backend_client()
        try:
            business = backend_client.get_business_details(body.business_id)
        except requests.HTTPError as exc:
            response = getattr(exc, "response", None)
            backend_status = getattr(response, "status_code", None)
            backend_body = _safe_json(response) if response is not None else None
            message = _humanize_backend_error(backend_status, backend_body)

            print(
                f"[HEYGEN] request_id={request_id} ERROR: Invalid business_id backend_status={backend_status}"
            )

            raise HTTPException(
                status_code=422,
                detail={
                    "status": "error",
                    "error_code": "INVALID_BUSINESS_ID",
                    "message": message,
                    "request_id": request_id,
                    "backend_status": backend_status,
                    "backend_body": backend_body,
                    "hint": {
                        "for_flutter": "Send a business_id that exists in the backend.",
                    },
                },
            )

        admins = business.get("admins") if isinstance(business, dict) else None
        admin_ids: list[int] = []
        if isinstance(admins, list):
            for a in admins:
                if isinstance(a, dict) and isinstance(a.get("id"), int):
                    admin_ids.append(a["id"])

        if body.admin_id not in admin_ids:
            print(
                f"[HEYGEN] request_id={request_id} ERROR: Invalid admin_id for business_id={body.business_id}"
            )

        # Best-effort: refresh LiveAvatar context prompt when backend KB changes.
        # This should NOT block session token creation if it fails.
        try:
            business_name = (
                (business.get("name") or business.get("business_name"))
                if isinstance(business, dict)
                else None
            )
            if not business_name:
                business_name = f"Business {body.business_id}"

            refreshed = maybe_refresh_liveavatar_context_for_business(
                business_id=int(body.business_id),
                business_name=str(business_name),
                context_id=str(body.context_id),
                backend_client=backend_client,
                request_id=request_id,
            )
            if refreshed:
                print(f"[HEYGEN] request_id={request_id} LiveAvatar context refreshed (KB updated).")
        except Exception as exc:
            print(f"[HEYGEN] request_id={request_id} WARN: Context refresh skipped/failed: {exc}")
            raise HTTPException(
                status_code=422,
                detail={
                    "status": "error",
                    "error_code": "INVALID_ADMIN_ID",
                    "message": "Invalid admin_id. This admin does not belong to the provided business_id.",
                    "request_id": request_id,
                    "business_id": body.business_id,
                    "admin_id": body.admin_id,
                    "valid_admin_ids": admin_ids,
                    "hint": {
                        "for_flutter": "Call GET /api/dashboard/business/{business_id}/ and pick an admin id from the admins list.",
                        "sample_body": {
                            "business_id": "65",
                            "admin_id": 48,
                            "avatar_id": "200eba85-74c0-4210-8670-81ceab4efd0d",
                            "voice_id": "2a3f7b5a-voice-id",
                            "context_id": "2cceb171-fb8a-4db3-830f-b6986355db38",
                            "language": "en",
                        },
                    },
                },
            )

        print(f"[HEYGEN] request_id={request_id} Step 1/3: Calling LiveAvatar upstream...")
        upstream = await service.create_full_session_token(
            avatar_id=body.avatar_id,
            voice_id=body.voice_id,
            context_id=body.context_id,
            language=body.language,
            request_id=request_id,
        )
        print(f"[HEYGEN] request_id={request_id} Step 2/3: Upstream call OK. Normalizing response...")

        session_id, session_token = service.extract_session_fields(upstream)
        print(f"[HEYGEN] request_id={request_id} Step 3/3: Done. session_id={session_id}")
        return CreateSessionTokenResponse(
            session_id=session_id,
            session_token=session_token,
            message="Session token created successfully,Now You Can Start Session With LiveAvatar",
        )

    except LiveAvatarUpstreamError as exc:
        print(
            f"[HEYGEN] request_id={request_id} ERROR: Upstream failed status={exc.status_code}"
        )
        # Map upstream validation errors through, otherwise treat as bad gateway.
        status = 422 if exc.status_code == 422 else 502
        raise HTTPException(
            status_code=status,
            detail={
                "status": "error",
                "error_code": "LIVEAVATAR_REQUEST_FAILED",
                "message": "LiveAvatar session token request failed.",
                "hint": {
                    "for_flutter": "Verify you are POSTing JSON with required fields (including voice_id) and Content-Type: application/json. language is optional and defaults to en.",
                    "sample_body": {
                        "business_id": "26",
                        "admin_id": 48,
                        "avatar_id": "test",
                        "voice_id": "test",
                        "context_id": "test",
                        "language": "en",
                    },
                },
                "request_id": request_id,
                "upstream_status": exc.status_code,
                "upstream_body": exc.body,
            },
        )

    except ValueError as exc:
        print(f"[HEYGEN] request_id={request_id} ERROR: Bad upstream response: {exc}")
        raise HTTPException(
            status_code=502,
            detail={
                "status": "error",
                "error_code": "LIVEAVATAR_BAD_RESPONSE",
                "message": str(exc),
                "request_id": request_id,
            },
        )

    except HTTPException as exc:
        # Preserve intended status codes (e.g., invalid business_id -> 422)
        # so they don't get converted into 500 by the generic handler.
        raise

    except Exception as exc:
        print(f"[HEYGEN] request_id={request_id} ERROR: Unexpected error: {exc}")
        raise HTTPException(
            status_code=500,
            detail={
                "status": "error",
                "error_code": "INTERNAL_SERVER_ERROR",
                "message": "Unexpected error while creating LiveAvatar session token.",
                "request_id": request_id,
            },
        )


@router.post(
    "/context",
    response_model=CreateContextResponse,
    summary="Create LiveAvatar context for a business (email-based)",
    responses={
        422: {"description": "Validation error (unknown email, backend validation)."},
        502: {"description": "Upstream LiveAvatar/OpenAI error."},
        500: {"description": "Unexpected server error."},
    },
)
async def create_context(body: CreateContextRequest):
    request_id = str(uuid.uuid4())

    print(
        f"\n--- [HEYGEN] Received context request request_id={request_id} "
        f"admin_email={body.admin_email} ---"
    )

    try:
        backend_client = get_backend_client()

        print(f"[HEYGEN] request_id={request_id} Step 1/6: Resolving business_id from admin email...")
        try:
            business_id = backend_client.find_business_id_by_admin_email(str(body.admin_email))
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "status": "error",
                    "error_code": "ADMIN_EMAIL_NOT_FOUND",
                    "message": str(exc),
                    "request_id": request_id,
                },
            )

        print(f"[HEYGEN] request_id={request_id} Step 2/6: Fetching business details...")
        try:
            business = backend_client.get_business_details(str(business_id))
        except requests.HTTPError as exc:
            response = getattr(exc, "response", None)
            backend_status = getattr(response, "status_code", None)
            backend_body = _safe_json(response) if response is not None else None
            message = _humanize_backend_error(backend_status, backend_body)
            raise HTTPException(
                status_code=422,
                detail={
                    "status": "error",
                    "error_code": "INVALID_BUSINESS_ID",
                    "message": message,
                    "request_id": request_id,
                    "backend_status": backend_status,
                    "backend_body": backend_body,
                },
            )

        business_name = (
            (business.get("name") or business.get("business_name"))
            if isinstance(business, dict)
            else None
        )
        if not business_name:
            business_name = f"Business {business_id}"

        context_name = make_liveavatar_context_name(
            business_id=business_id,
            business_name=business_name,
        )

        # IMPORTANT: Check LiveAvatar for an existing context first, before spending tokens on persona generation.
        print(f"[HEYGEN] request_id={request_id} Step 3/6: Checking existing LiveAvatar contexts...")
        existing_id = find_existing_liveavatar_context_id_for_business(
            business_id=business_id,
            request_id=request_id,
        )
        if existing_id:
            print(
                f"[HEYGEN] request_id={request_id} Found existing context_id={existing_id} for business_id={business_id}"
            )

            # Best-effort: refresh context if KB changed since last time.
            try:
                refreshed = maybe_refresh_liveavatar_context_for_business(
                    business_id=int(business_id),
                    business_name=str(business_name),
                    context_id=str(existing_id),
                    backend_client=backend_client,
                    request_id=request_id,
                )
                if refreshed:
                    print(f"[HEYGEN] request_id={request_id} LiveAvatar context refreshed (KB updated).")
            except Exception as exc:
                print(f"[HEYGEN] request_id={request_id} WARN: Context refresh skipped/failed: {exc}")

            print(f"[HEYGEN] request_id={request_id} Step 6/6: Persisting context mapping to backend...")
            try:
                backend_client.create_ai_context(
                    uuid_heygen=existing_id,
                    title=context_name,
                    business_id=business_id,
                )
            except Exception as exc:
                # Not fatal for the 'already exists' case.
                print(
                    f"[HEYGEN] request_id={request_id} WARN: Failed to persist context mapping: {exc}"
                )

            return CreateContextResponse(message="Context already found; continue login.")

        print(f"[HEYGEN] request_id={request_id} Step 4/6: Building KB from backend (bilingual)...")
        kb_content = build_backend_kb_content(str(business_id), language="both")

        print(f"[HEYGEN] request_id={request_id} Step 5/6: Generating persona prompt with OpenAI...")
        persona_prompt = generate_context_persona(
            business_name,
            kb_content,
            model="gpt-4o",
            temperature=0.3,
        )

        print(f"[HEYGEN] request_id={request_id} Step 5.5/6: Creating LiveAvatar context...")
        context_id = create_liveavatar_context(
            context_name,
            persona_prompt,
            request_id=request_id,
        )
        if not context_id:
            raise HTTPException(
                status_code=502,
                detail={
                    "status": "error",
                    "error_code": "CONTEXT_CREATE_FAILED",
                    "message": "Failed to create LiveAvatar context.",
                    "request_id": request_id,
                },
            )

        print(f"[HEYGEN] request_id={request_id} Step 6/6: Persisting context mapping to backend...")
        try:
            backend_client.create_ai_context(
                uuid_heygen=context_id,
                title=context_name,
                business_id=business_id,
            )
        except Exception as exc:
            # Fatal for the 'created new' case: we must ensure backend receives the UUID.
            print(f"[HEYGEN] request_id={request_id} ERROR: Failed to persist context mapping: {exc}")
            raise HTTPException(
                status_code=502,
                detail={
                    "status": "error",
                    "error_code": "BACKEND_CONTEXT_PERSIST_FAILED",
                    "message": "Created LiveAvatar context but failed to post it to backend configs.",
                    "request_id": request_id,
                },
            )

        msg = "Context generated and posted in backend configs; go login now."
        print(f"[HEYGEN] request_id={request_id} Done. context_id={context_id} created_new=True")
        return CreateContextResponse(message=msg)

    except HTTPException:
        raise

    except Exception as exc:
        print(f"[HEYGEN] request_id={request_id} ERROR: Unexpected error: {exc}")
        raise HTTPException(
            status_code=500,
            detail={
                "status": "error",
                "error_code": "INTERNAL_SERVER_ERROR",
                "message": "Unexpected error while creating context.",
                "request_id": request_id,
            },
        )
