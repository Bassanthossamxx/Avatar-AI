

from __future__ import annotations

from datetime import datetime
import logging
import os
from pathlib import Path
from typing import Iterable, Optional

import requests

try:
    from openai import OpenAI  # type: ignore
except Exception:  # pragma: no cover
    OpenAI = None  # type: ignore

logger = logging.getLogger(__name__)


def _parse_backend_iso_datetime(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    # Backend uses 'Z' suffix; Python's fromisoformat expects '+00:00'.
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except Exception:
        return None


def compute_backend_documents_signature(documents_payload: dict) -> tuple[int, str | None]:
    """Return (count, latest_created_at_iso_or_none) for backend documents payload."""

    if not isinstance(documents_payload, dict):
        return 0, None

    raw_count = documents_payload.get("count")
    results = documents_payload.get("results")

    count: int
    if isinstance(raw_count, int):
        count = raw_count
    elif isinstance(raw_count, str) and raw_count.isdigit():
        count = int(raw_count)
    else:
        count = len(results) if isinstance(results, list) else 0

    latest_dt: datetime | None = None
    if isinstance(results, list):
        for item in results:
            if not isinstance(item, dict):
                continue
            created_at = item.get("created_at")
            dt = _parse_backend_iso_datetime(str(created_at) if created_at is not None else None)
            if dt is None:
                continue
            if latest_dt is None or dt > latest_dt:
                latest_dt = dt

    latest_iso = latest_dt.isoformat() if latest_dt is not None else None
    return count, latest_iso

def _default_liveavatar_contexts_url() -> str:
    base = (os.getenv("LIVEAVATAR_BASE_URL") or "https://api.liveavatar.com").rstrip("/")
    return f"{base}/v1/contexts"


LIVEAVATAR_CONTEXTS_URL = _default_liveavatar_contexts_url()


def generate_context_persona(
    business_name: str,
    kb_content: str,
    *,
    openai_api_key: Optional[str] = None,
    model: str = "gpt-4o",
    temperature: float = 0.3,
) -> str:
    """Generate the persona/system prompt used to create a HeyGen/LiveAvatar context.

    Requires:
        - `openai` python package
        - `OPENAI_API_KEY` env var (or pass `openai_api_key`)
    """

    if OpenAI is None:
        raise RuntimeError(
            "Missing optional dependency: openai. Install with `pip install openai`."
        )

    resolved_openai_key = openai_api_key or os.getenv("OPENAI_API_KEY")
    if not resolved_openai_key:
        raise ValueError(
            "Missing OpenAI key. Provide openai_api_key=... or set OPENAI_API_KEY."
        )

    client = OpenAI(api_key=resolved_openai_key)

    def _has_bilingual_markers(text: str) -> bool:
        required = ("[ARABIC VERSION]", "[ENGLISH VERSION]", "[FINAL INSTRUCTION]")
        return all(marker in (text or "") for marker in required)

    system_instructions = (
        "You are a professional AI Persona Architect. You must generate a single cohesive 'System Prompt' "
        "for a Digital Human Avatar, to be stored as a context prompt for LiveAvatar.\n\n"
        "The output must be in a MERGED BILINGUAL format (Arabic first, then English), "
        "with the following EXACT section markers:\n\n"
        "[ARABIC VERSION]\n"
        "(Write the full persona, identity, rules, AND EMBEDDED KNOWLEDGE BASE FACTS in Arabic)\n\n"
        "[ENGLISH VERSION]\n"
        "(Write the exact same content translated into English)\n\n"
        "[FINAL INSTRUCTION]\n"
        "(One short final instruction line.)\n\n"
        "CRITICAL REQUIREMENT:\n"
        "- EMBED the actual Knowledge Base facts/content DIRECTLY INTO both the Arabic and English sections.\n"
        "- The persona prompt itself must be self-contained and include all relevant business facts, hours, pricing, etc.\n"
        "- Do NOT just reference the knowledge base; include the actual information.\n\n"
        "CONTENT GUIDELINES:\n"
        f"- Identity: You are the virtual assistant for '{business_name}'.\n"
        "- Tone: Warm, friendly, and professional, reflecting Saudi hospitality.\n"
        "- Approved Knowledge: Include ONLY the provided Knowledge Base facts (no external knowledge).\n"
        "- Rules: Answer ONLY based on this embedded Knowledge Base. If information is missing, politely ask the user to leave their contact number for follow-up.\n"
        "- Language: Default to Arabic. If the user speaks/types in English, respond fully in English.\n"
        "- Constraints: Keep responses concise, clear, and human-like.\n\n"
        "FORBIDDEN CONTENT:\n"
        "- Do NOT include any internal identifiers or IDs in the prompt (e.g.,NAME OF CONTEXT, business_id, context_id, UUIDs, or strings like 'business:92').\n\n"
        "Output ONLY the prompt text (no JSON, no markdown fences, no commentary)."
    )

    user_input = (
        f"KNOWLEDGE BASE CONTENT TO EMBED:\n{kb_content}\n\nBUSINESS NAME: {business_name}"
        if kb_content
        else f"KNOWLEDGE BASE CONTENT TO EMBED:\n(empty)\n\nBUSINESS NAME: {business_name}"
    )

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_instructions},
            {"role": "user", "content": user_input},
        ],
        temperature=temperature,
    )

    persona = response.choices[0].message.content
    if not persona:
        raise RuntimeError("OpenAI returned an empty persona prompt.")

    # Guardrail: ensure the returned prompt is truly bilingual and sectioned.
    if not _has_bilingual_markers(persona):
        logger.warning(
            "OpenAI persona output missing bilingual markers; attempting one rewrite pass."
        )

        rewrite_system = (
            "Rewrite the text into the required strict format with these markers exactly: "
            "[ARABIC VERSION], [ENGLISH VERSION], [FINAL INSTRUCTION]. "
            "Both language sections must contain the full persona instructions. "
            "Do not add any facts beyond the provided Knowledge Base. Output only the final prompt."
            "\nAdditional rules: Default to Arabic; if the user speaks English, respond in English. "
            "Do NOT include any internal identifiers or IDs (business_id, context_id, UUIDs, or 'business:92' strings)."
        )

        rewrite_user = (
            f"BUSINESS NAME: {business_name}\n\n"
            f"KNOWLEDGE BASE CONTENT:\n{kb_content}\n\n"
            "TEXT TO REWRITE:\n"
            f"{persona}"
        )

        rewrite_response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": rewrite_system},
                {"role": "user", "content": rewrite_user},
            ],
            # Keep this deterministic to avoid format drift.
            temperature=0,
        )

        rewritten = rewrite_response.choices[0].message.content or ""
        if rewritten and _has_bilingual_markers(rewritten):
            persona = rewritten
        else:
            raise RuntimeError(
                "OpenAI did not return a bilingual prompt in the required format. "
                "Expected markers: [ARABIC VERSION], [ENGLISH VERSION], [FINAL INSTRUCTION]."
            )

    return persona.strip()


def extract_text_from_file(path: str | os.PathLike[str]) -> str:
    """Extract text from a local file (PDF/TXT, optional DOCX)."""

    file_path = Path(path)
    suffix = file_path.suffix.lower().lstrip(".")

    if suffix in {"txt", "md"}:
        return file_path.read_text(encoding="utf-8", errors="ignore")

    if suffix == "pdf":
        try:
            from pypdf import PdfReader  # type: ignore
        except Exception as e:  # pragma: no cover
            raise RuntimeError(
                "Missing optional dependency: pypdf. Install with `pip install pypdf`."
            ) from e

        reader = PdfReader(str(file_path))
        parts: list[str] = []
        for page in reader.pages:
            parts.append(page.extract_text() or "")
        return "\n".join(parts).strip()

    if suffix == "docx":
        try:
            import docx2txt  # type: ignore
        except Exception as e:  # pragma: no cover
            raise RuntimeError(
                "Missing optional dependency: docx2txt. Install with `pip install docx2txt`."
            ) from e

        return (docx2txt.process(str(file_path)) or "").strip()

    raise ValueError(f"Unsupported file type: .{suffix}")


def make_liveavatar_context_name(*, business_id: int, business_name: str) -> str:
    marker = f"business:{business_id}:"
    safe_name = (business_name or "").strip()
    if not safe_name:
        safe_name = f"Business {business_id}"
    return f"{marker}{safe_name}"


def _liveavatar_headers(api_key: str) -> dict[str, str]:
    # Keep header casing aligned with docs for clarity.
    return {
        "accept": "application/json",
        "content-type": "application/json",
        "X-API-KEY": api_key,
    }


def _liveavatar_get_headers(api_key: str) -> dict[str, str]:
    return {
        "accept": "application/json",
        "X-API-KEY": api_key,
    }


def list_liveavatar_contexts(
    *,
    api_key: Optional[str] = None,
    timeout_seconds: int = 30,
    page: int = 1,
    page_size: int = 100,
    liveavatar_url: str = LIVEAVATAR_CONTEXTS_URL,
    request_id: str | None = None,
) -> dict:
    """List contexts from LiveAvatar.

    Docs:
        GET https://api.liveavatar.com/v1/contexts?page=1&page_size=20
    """

    resolved_api_key = api_key or os.getenv("LIVEAVATAR_API_KEY")
    if not resolved_api_key:
        raise ValueError(
            "Missing API key. Provide api_key=... or set LIVEAVATAR_API_KEY."
        )

    if request_id:
        logger.info(
            "[LIVEAVATAR] request_id=%s Listing contexts page=%s page_size=%s url=%s",
            request_id,
            page,
            page_size,
            liveavatar_url,
        )

    res = requests.get(
        liveavatar_url,
        headers=_liveavatar_get_headers(resolved_api_key),
        params={"page": page, "page_size": page_size},
        timeout=timeout_seconds,
    )
    res.raise_for_status()
    payload = res.json() if res.content else {}
    if request_id:
        try:
            count = payload.get("data", {}).get("count")
            results = payload.get("data", {}).get("results")
            logger.info(
                "[LIVEAVATAR] request_id=%s List OK status=%s count=%s results_len=%s",
                request_id,
                res.status_code,
                count,
                len(results) if isinstance(results, list) else None,
            )
        except Exception:
            logger.info(
                "[LIVEAVATAR] request_id=%s List OK status=%s (could not summarize payload)",
                request_id,
                res.status_code,
            )
    return payload


def create_liveavatar_context(
    name: str,
    prompt: str,
    *,
    api_key: Optional[str] = None,
    timeout_seconds: int = 30,
    opening_text: str | None = "Hello!",
    links: list[dict] | None = None,
    liveavatar_url: str = LIVEAVATAR_CONTEXTS_URL,
    request_id: str | None = None,
) -> Optional[str]:
    """Create a LiveAvatar context and return its `id`.

    Docs:
        POST https://api.liveavatar.com/v1/contexts
        Body: {name, prompt, opening_text, links}
    """

    resolved_api_key = api_key or os.getenv("LIVEAVATAR_API_KEY")
    if not resolved_api_key:
        raise ValueError(
            "Missing API key. Provide api_key=... or set LIVEAVATAR_API_KEY."
        )

    # Per docs, opening_text is required (string | null). `links` can be omitted.
    payload: dict = {
        "name": name,
        "prompt": prompt,
        "opening_text": opening_text,
    }
    if links is not None:
        payload["links"] = links

    try:
        if request_id:
            logger.info(
                "[LIVEAVATAR] request_id=%s Creating context name=%s url=%s",
                request_id,
                name,
                liveavatar_url,
            )
        else:
            logger.info("[LIVEAVATAR] Creating context: %s", name)

        res = requests.post(
            liveavatar_url,
            headers=_liveavatar_headers(resolved_api_key),
            json=payload,
            timeout=timeout_seconds,
        )

        if res.status_code != 200:
            logger.error(
                "[LIVEAVATAR] Create context failed status=%s body=%s",
                res.status_code,
                res.text,
            )
            return None

        data = (res.json() or {}).get("data") or {}
        context_id = data.get("id")
        if context_id:
            if request_id:
                logger.info(
                    "[LIVEAVATAR] request_id=%s Create OK id=%s",
                    request_id,
                    context_id,
                )
            return str(context_id)

        logger.error("[LIVEAVATAR] 200 OK but missing id. Body=%s", res.text)
        return None

    except requests.RequestException as e:
        logger.exception("[LIVEAVATAR] Request exception: %s", e)
        return None
    except Exception as e:
        logger.exception("[LIVEAVATAR] Unexpected exception: %s", e)
        return None


def patch_liveavatar_context(
    context_ref: str,
    *,
    name: str,
    prompt: str,
    opening_text: str | None = "Hello!",
    api_key: Optional[str] = None,
    timeout_seconds: int = 30,
    liveavatar_url: str = LIVEAVATAR_CONTEXTS_URL,
    request_id: str | None = None,
) -> bool:
    """PATCH an existing LiveAvatar context.

    Docs example:
        PATCH https://api.liveavatar.com/v1/contexts/{context}
        Body: {name, prompt, opening_text}

    Note: Some docs show {name} in the URL; in practice {id} often works too.
    We treat `context_ref` as "whatever the API accepts" and surface failures via return False.
    """

    resolved_api_key = api_key or os.getenv("LIVEAVATAR_API_KEY")
    if not resolved_api_key:
        raise ValueError("Missing API key. Provide api_key=... or set LIVEAVATAR_API_KEY.")

    base = liveavatar_url.rstrip("/")
    url = f"{base}/{context_ref}"

    payload: dict = {
        "name": name,
        "prompt": prompt,
        "opening_text": opening_text,
    }

    try:
        if request_id:
            logger.info(
                "[LIVEAVATAR] request_id=%s Patching context ref=%s name=%s url=%s",
                request_id,
                context_ref,
                name,
                url,
            )

        res = requests.patch(
            url,
            headers=_liveavatar_headers(resolved_api_key),
            json=payload,
            timeout=timeout_seconds,
        )

        if res.status_code != 200:
            logger.error(
                "[LIVEAVATAR] Patch context failed status=%s body=%s",
                res.status_code,
                res.text,
            )
            return False

        return True

    except requests.RequestException as e:
        logger.exception("[LIVEAVATAR] Patch request exception: %s", e)
        return False
    except Exception as e:
        logger.exception("[LIVEAVATAR] Patch unexpected exception: %s", e)
        return False


def find_existing_liveavatar_context_id_for_business(
    *,
    business_id: int,
    api_key: Optional[str] = None,
    timeout_seconds: int = 30,
    liveavatar_url: str = LIVEAVATAR_CONTEXTS_URL,
    max_pages: int = 25,
    page_size: int = 100,
    request_id: str | None = None,
) -> Optional[str]:
    """Return existing context id if one is found for the business.

    Matching rule: context name starts with `business:{business_id}:`.
    """

    marker = f"business:{business_id}:"

    if request_id:
        logger.info(
            "[LIVEAVATAR] request_id=%s Searching existing context marker=%s max_pages=%s page_size=%s",
            request_id,
            marker,
            max_pages,
            page_size,
        )

    for page in range(1, max_pages + 1):
        payload = list_liveavatar_contexts(
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            page=page,
            page_size=page_size,
            liveavatar_url=liveavatar_url,
            request_id=request_id,
        )

        data = payload.get("data") if isinstance(payload, dict) else None
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list):
            return None

        for item in results:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "")
            if name.startswith(marker):
                existing_id = item.get("id")
                if existing_id:
                    if request_id:
                        logger.info(
                            "[LIVEAVATAR] request_id=%s Found existing context id=%s name=%s",
                            request_id,
                            existing_id,
                            name,
                        )
                    return str(existing_id)

        next_val = data.get("next") if isinstance(data, dict) else None
        if not next_val:
            break

    return None


def ensure_liveavatar_context_for_business(
    *,
    business_id: int,
    business_name: str,
    prompt: str,
    api_key: Optional[str] = None,
    timeout_seconds: int = 30,
    opening_text: str | None = "Hello!",
    liveavatar_url: str = LIVEAVATAR_CONTEXTS_URL,
) -> tuple[Optional[str], bool, str]:
    """Find existing context or create a new one.

    Returns: (context_id|None, created_new, context_name)
    """

    context_name = make_liveavatar_context_name(
        business_id=business_id,
        business_name=business_name,
    )

    existing_id = find_existing_liveavatar_context_id_for_business(
        business_id=business_id,
        api_key=api_key,
        timeout_seconds=timeout_seconds,
        liveavatar_url=liveavatar_url,
    )
    if existing_id:
        return existing_id, False, context_name

    created_id = create_liveavatar_context(
        context_name,
        prompt,
        api_key=api_key,
        timeout_seconds=timeout_seconds,
        opening_text=opening_text,
        liveavatar_url=liveavatar_url,
    )
    return created_id, True, context_name


def build_backend_kb_content(
    business_id: str,
    *,
    language: str = "both",
) -> str:
    """Build KB content from this repo's backend (answers + documents).

    This is repo-specific because it depends on `BackendClient`.
    """

    from services.app_state import get_backend_client

    backend_client = get_backend_client()

    answers_response = backend_client.get_business_answers(business_id)
    answers = answers_response.get("results", []) if answers_response else []

    documents_response = backend_client.get_business_documents(business_id)
    document_list = documents_response.get("results", []) if documents_response else []

    document_contents: list[str] = []
    for doc_info in document_list:
        file_url = doc_info.get("file_url")
        file_type = (doc_info.get("file_type") or "").lower()
        if not file_url or not file_type:
            continue

        try:
            content = backend_client.download_and_read_file(
                file_url=file_url,
                file_type=file_type,
            )
        except Exception as exc:
            doc_id = doc_info.get("id")
            logger.warning(
                "Failed to read backend document id=%s type=%s url=%s. Skipping. Error=%s",
                doc_id,
                file_type,
                file_url,
                exc,
            )
            content = ""

        if content:
            document_contents.append(content)

    mode = (language or "both").lower().strip()

    parts: list[str] = []
    parts.append("## Frequently Asked Questions and Answers\n")
    for item in answers:
        qd = item.get("question_details") or {}
        label_en = (qd.get("label_en") or "").strip() if isinstance(qd, dict) else ""
        label_ar = (qd.get("label_ar") or "").strip() if isinstance(qd, dict) else ""

        if mode == "ar":
            question_label = label_ar or label_en or "Unknown Question"
        elif mode == "en":
            question_label = label_en or label_ar or "Unknown Question"
        else:
            # bilingual
            if label_en and label_ar and label_en != label_ar:
                question_label = f"{label_en} / {label_ar}"
            else:
                question_label = label_en or label_ar or "Unknown Question"

        answer_text = item.get("answer_text") or ""
        if answer_text:
            parts.append(f"Q: {question_label}\nA: {answer_text}\n")

    if document_contents:
        parts.append("## Additional Information from Documents\n")
        parts.append("\n\n---\n\n".join(filter(None, document_contents)))

    return "\n".join(parts).strip()


def maybe_refresh_liveavatar_context_for_business(
    *,
    business_id: int,
    business_name: str,
    context_id: str,
    backend_client,
    request_id: str | None = None,
    opening_text: str | None = "Hello!",
) -> bool:
    """On-demand refresh: if backend KB documents changed, regenerate prompt and PATCH LiveAvatar.

    Change detector:
    - backend documents endpoint: count + latest created_at
    - cached per business in-memory

    Returns True if a PATCH was performed successfully, else False.
    """

    if not context_id:
        return False

    # 1) Fetch lightweight signature
    documents_payload = backend_client.get_business_documents_metadata(str(business_id))
    count, latest_created_at = compute_backend_documents_signature(documents_payload or {})

    from services.app_state import (
        KbDocumentsSignature,
        get_liveavatar_kb_sync_state,
        set_liveavatar_kb_sync_state,
    )

    signature = KbDocumentsSignature(count=count, latest_created_at=latest_created_at)
    previous = get_liveavatar_kb_sync_state(int(business_id))
    if (
        previous is not None
        and previous.signature == signature
        and str(previous.context_id) == str(context_id)
    ):
        return False

    if request_id:
        logger.info(
            "[KB_SYNC] request_id=%s KB changed for business_id=%s (prev=%s new=%s). Regenerating context...",
            request_id,
            business_id,
            previous.signature if previous else None,
            signature,
        )

    # 2) Rebuild full KB content only when changed
    kb_content = build_backend_kb_content(str(business_id), language="both")

    # 3) Generate persona prompt (fallback to a deterministic prompt if OpenAI fails)
    try:
        persona_prompt = generate_context_persona(
            business_name,
            kb_content,
            model=os.getenv("OPENAI_MODEL") or "gpt-4o",
            temperature=0.3,
        )
    except Exception as exc:
        logger.warning(
            "[KB_SYNC] request_id=%s Persona generation failed; using fallback prompt. Error=%s",
            request_id,
            exc,
        )
        persona_prompt = (
            f"You are the virtual assistant for '{business_name}'.\n"
            "Answer ONLY using the following knowledge base content.\n"
            "If information is missing, ask for contact details for follow-up.\n\n"
            f"KNOWLEDGE BASE CONTENT:\n{kb_content}" 
        ).strip()

    context_name = make_liveavatar_context_name(business_id=int(business_id), business_name=business_name)

    # 4) PATCH context in LiveAvatar
    ok = patch_liveavatar_context(
        str(context_id),
        name=context_name,
        prompt=persona_prompt,
        opening_text=opening_text,
        request_id=request_id,
    )

    # If patching by id doesn't work in this deployment, fall back to name.
    if not ok:
        ok = patch_liveavatar_context(
            context_name,
            name=context_name,
            prompt=persona_prompt,
            opening_text=opening_text,
            request_id=request_id,
        )

    if ok:
        set_liveavatar_kb_sync_state(
            business_id=int(business_id),
            signature=signature,
            context_id=str(context_id),
        )

    return ok


def setup_liveavatar_context(
    business_name: str,
    *,
    kb_content: Optional[str] = None,
    kb_files: Optional[Iterable[str | os.PathLike[str]]] = None,
    business_id: int | None = None,
    openai_api_key: Optional[str] = None,
    openai_model: str = "gpt-4o",
    openai_temperature: float = 0.3,
    liveavatar_api_key: Optional[str] = None,
    opening_text: str | None = "Hello!",
) -> tuple[Optional[str], str]:
    """End-to-end helper: build persona prompt then create LiveAvatar context.

    Provide either `kb_content` (already-extracted text) OR `kb_files`.
    Returns: (context_id|None, persona_prompt)
    """

    combined_kb = kb_content or ""
    if kb_files:
        file_texts: list[str] = []
        for file_path in kb_files:
            file_texts.append(extract_text_from_file(file_path))
        combined_kb = (combined_kb + "\n\n" + "\n\n".join(file_texts)).strip()

    if not combined_kb:
        combined_kb = (
            f"{business_name} is a high-quality business dedicated to excellent customer service."
        )

    persona_prompt = generate_context_persona(
        business_name,
        combined_kb,
        openai_api_key=openai_api_key,
        model=openai_model,
        temperature=openai_temperature,
    )

    # Prefer idempotent flow if business_id is provided (recommended for production).
    if business_id is not None:
        context_id, _created_new, _context_name = ensure_liveavatar_context_for_business(
            business_id=business_id,
            business_name=business_name,
            prompt=persona_prompt,
            api_key=liveavatar_api_key,
            opening_text=opening_text,
        )
    else:
        # Standalone fallback: create a context with a simple name.
        context_id = create_liveavatar_context(
            f"{business_name} Identity",
            persona_prompt,
            api_key=liveavatar_api_key,
            opening_text=opening_text,
        )

    return context_id, persona_prompt
