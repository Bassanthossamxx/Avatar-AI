"""Service layer for LiveAvatar (HeyGen) session management."""

from __future__ import annotations

from typing import Any

from services.heygen_liveavatar_client import LiveAvatarClient


class LiveAvatarService:
    def __init__(self, client: LiveAvatarClient | None = None):
        self.client = client or LiveAvatarClient()

    async def create_full_session_token(
        self,
        *,
        avatar_id: str,
        voice_id: str,
        language: str = "en",
        context_id: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mode": "FULL",
            "avatar_id": avatar_id,
            "avatar_persona": {
                "voice_id": voice_id,
                "context_id": context_id,
                "language": language or "en",
            },
        }

        # Trim nulls so the payload stays clean.
        payload = {k: v for k, v in payload.items() if v is not None}

        if request_id:
            print(
                f"[HEYGEN] request_id={request_id} LiveAvatar payload built "
                f"(avatar_id={avatar_id}, voice_id={voice_id}, context_id={context_id}, language={language or 'en'})"
            )

        return await self.client.create_session_token(payload, request_id=request_id)

    @staticmethod
    def extract_session_fields(response_json: dict[str, Any]) -> tuple[str, str]:
        """Best-effort extraction of (session_id, session_token) from upstream response."""

        candidate = response_json
        if isinstance(candidate.get("data"), dict):
            candidate = candidate["data"]

        session_id = (
            candidate.get("session_id")
            or candidate.get("sessionId")
            or candidate.get("id")
        )
        session_token = (
            candidate.get("session_token")
            or candidate.get("sessionToken")
            or candidate.get("token")
        )

        if not session_id or not session_token:
            raise ValueError(
                "Could not find session_id/session_token in LiveAvatar response. "
                f"Keys present: {sorted(candidate.keys())}"
            )

        return str(session_id), str(session_token)
