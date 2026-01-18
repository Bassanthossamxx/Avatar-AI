"""LiveAvatar (HeyGen) API client.

This client is intentionally small and focused on the session token endpoint:
POST https://api.liveavatar.com/v1/sessions/token
"""

from __future__ import annotations

import os
from typing import Any

import httpx


DEFAULT_BASE_URL = "https://api.liveavatar.com"
DEFAULT_TIMEOUT_S = httpx.Timeout(connect=10.0, read=60.0, write=60.0, pool=10.0)


class LiveAvatarClient:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        api_key_header: str = "x-api-key",
    ):
        self.api_key = api_key or os.getenv("LIVEAVATAR_API_KEY")
        if not self.api_key:
            raise ValueError(
                "LIVEAVATAR_API_KEY must be set in environment/.env to call LiveAvatar."
            )

        resolved_base_url = base_url or os.getenv("LIVEAVATAR_BASE_URL") or DEFAULT_BASE_URL
        self.base_url = resolved_base_url.rstrip("/")
        self.api_key_header = api_key_header

    def _headers(self) -> dict[str, str]:
        # LiveAvatar docs are gated in some contexts; HeyGen APIs typically use x-api-key.
        # We keep the header name configurable for safety.
        return {
            "Accept": "application/json",
            "Content-Type": "application/json",
            self.api_key_header: self.api_key,
        }

    async def create_session_token(self, payload: dict[str, Any], *, request_id: str | None = None) -> dict[str, Any]:
        url = f"{self.base_url}/v1/sessions/token"

        if request_id:
            print(
                f"[HEYGEN] request_id={request_id} LiveAvatar request: POST {url} payload_keys={sorted(payload.keys())}"
            )

        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT_S) as client:
            response = await client.post(url, headers=self._headers(), json=payload)

        if request_id:
            print(f"[HEYGEN] request_id={request_id} LiveAvatar response status={response.status_code}")

        # Convert upstream errors into a structured exception.
        if response.status_code >= 400:
            try:
                body: Any = response.json()
            except Exception:
                body = response.text

            if request_id:
                print(
                    f"[HEYGEN] request_id={request_id} LiveAvatar ERROR status={response.status_code} body_type={type(body).__name__}"
                )
            raise LiveAvatarUpstreamError(status_code=response.status_code, body=body)

        return response.json()


class LiveAvatarUpstreamError(RuntimeError):
    def __init__(self, *, status_code: int, body: Any):
        super().__init__(f"LiveAvatar request failed with status {status_code}")
        self.status_code = status_code
        self.body = body
