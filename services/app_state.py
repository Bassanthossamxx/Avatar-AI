"""Shared singletons for the FastAPI app.

Why:
- Avoid creating multiple BackendClient instances (each fetches a token).
- Allow routes to reuse the same backend client for validation.

This module is intentionally lightweight and lazy-initialized.
"""

from __future__ import annotations

from services.backend_client import BackendClient
from config import BACKEND_API_URL, BACKEND_USERNAME, BACKEND_PASSWORD

_backend_client: BackendClient | None = None


def get_backend_client() -> BackendClient:
    global _backend_client
    if _backend_client is None:
        _backend_client = BackendClient(
            base_url=BACKEND_API_URL,
            username=BACKEND_USERNAME,
            password=BACKEND_PASSWORD,
        )
    return _backend_client
