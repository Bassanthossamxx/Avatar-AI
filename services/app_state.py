"""Shared singletons for the FastAPI app.

Why:
- Avoid creating multiple BackendClient instances (each fetches a token).
- Allow routes to reuse the same backend client for validation.

This module is intentionally lightweight and lazy-initialized.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from threading import Lock

from services.backend_client import BackendClient
from config import BACKEND_API_URL, BACKEND_USERNAME, BACKEND_PASSWORD

_backend_client: BackendClient | None = None


@dataclass(frozen=True)
class KbDocumentsSignature:
    count: int
    latest_created_at: str | None


@dataclass
class LiveAvatarKbSyncState:
    signature: KbDocumentsSignature
    context_id: str
    last_synced_at_s: float


_kb_sync_lock = Lock()
_kb_sync_by_business: dict[int, LiveAvatarKbSyncState] = {}


def get_backend_client() -> BackendClient:
    global _backend_client
    if _backend_client is None:
        _backend_client = BackendClient(
            base_url=BACKEND_API_URL,
            username=BACKEND_USERNAME,
            password=BACKEND_PASSWORD,
        )
    return _backend_client


def get_liveavatar_kb_sync_state(business_id: int) -> LiveAvatarKbSyncState | None:
    with _kb_sync_lock:
        return _kb_sync_by_business.get(int(business_id))


def set_liveavatar_kb_sync_state(*, business_id: int, signature: KbDocumentsSignature, context_id: str) -> None:
    with _kb_sync_lock:
        _kb_sync_by_business[int(business_id)] = LiveAvatarKbSyncState(
            signature=signature,
            context_id=str(context_id),
            last_synced_at_s=time.time(),
        )
