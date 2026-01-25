"""Avatar AI Core FastAPI service.

Exposes only:
- GET /
- POST /chat/message
"""

import logging
import os
import traceback
import uvicorn
import uuid

import requests
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import List, Literal

# --- CONFIGURATION & SERVICE IMPORTS ---
from config import (
    OPENAI_API_KEY, BACKEND_API_URL,
    BACKEND_USERNAME, BACKEND_PASSWORD,
)
from vector_stores.backend_store import VectorStore
from services.llm_service import LiveLLMService
from services.app_state import get_backend_client
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

# --- HEYGEN / LIVEAVATAR ROUTES ---
from routes.heygen_liveavatar import router as heygen_liveavatar_router

#anyio.to_thread.current_default_thread_limiter().total_tokens = 15

# --- GLOBAL SERVICE CLIENTS ---
backend_client = get_backend_client()
vector_db = VectorStore(openai_api_key=OPENAI_API_KEY, base_url=BACKEND_API_URL, username=BACKEND_USERNAME, password=BACKEND_PASSWORD)
llm_client = LiveLLMService(openai_api_key=OPENAI_API_KEY)

PROCESSED_BUSINESSES = set()

TOP_K_CHUNKS = 3

# --- FASTAPI APP DEFINITION ---
app = FastAPI(title="Avatar AI Core API", version="1.0.0")

# Basic logging config (set LOG_LEVEL=DEBUG to see LiveAvatar step logs)
_log_level = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(level=getattr(logging, _log_level, logging.INFO))

# LiveAvatar (HeyGen) endpoints
# POST /heygen/session
# Body: { business_id, admin_id, avatar_id, voice_id, context_id, language? (defaults to en) }
app.include_router(heygen_liveavatar_router, prefix="/heygen", tags=["heygen-liveavatar"])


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


@app.exception_handler(requests.HTTPError)
async def backend_http_error_handler(request: Request, exc: requests.HTTPError):
    response = getattr(exc, "response", None)
    backend_status = getattr(response, "status_code", None)
    backend_body = _safe_json(response) if response is not None else None

    # If backend is 5xx, expose as 502 (Bad Gateway) to clients.
    client_status = 502 if (backend_status is None or backend_status >= 500) else backend_status

    message = _humanize_backend_error(backend_status, backend_body)
    request_id = str(uuid.uuid4())

    return JSONResponse(
        status_code=client_status,
        content={
            "status": "error",
            "error_code": "BACKEND_REQUEST_FAILED",
            "message": message,
            "request_id": request_id,
            "backend_status": backend_status,
            "backend_body": backend_body,
            "path": str(request.url.path),
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = str(uuid.uuid4())
    # Get full traceback for debugging
    tb_str = traceback.format_exc()
    logger = logging.getLogger(__name__)
    logger.error(
        f"[UNHANDLED_ERROR] request_id={request_id} path={request.url.path}\n"
        f"Exception: {type(exc).__name__}: {exc}\n"
        f"Traceback:\n{tb_str}"
    )
    # Also print to stdout for container logs
    print(f"[UNHANDLED_ERROR] request_id={request_id} path={request.url.path}")
    print(f"Exception: {type(exc).__name__}: {exc}")
    print(f"Traceback:\n{tb_str}")
    return JSONResponse(
        status_code=500,
        content={
            "status": "error",
            "error_code": "INTERNAL_SERVER_ERROR",
            "message": "Internal server error during chat processing.",
            "request_id": request_id,
            "path": str(request.url.path),
        },
    )

# --- PYDANTIC MODELS ---
class ChatRequest(BaseModel):
    business_id: str = Field(..., description="Unique identifier for the business.", example="26")
    question: str = Field(..., description="The user's question.", example="Do you have vegan options?")
    # --- NEW FIELD ---
    # Add a language field. We use Literal to ensure it's either 'en' or 'ar'.
    language: Literal['en', 'ar'] = Field(..., description="The language of the user's question ('en' or 'ar').", example="en")

class ChatResponse(BaseModel):
    status: str = "success"
    answer: str

class ErrorResponse(BaseModel):
    status: str = "error"
    error_code: str
    message: str

# --- HELPER FUNCTIONS & OTHER ENDPOINTS ---
# (No changes needed for the helper functions or the other endpoints like /process-business)
# ... [Your existing format_data_for_rag and ensure_knowledge_base_is_ready functions go here] ...
def format_data_for_rag(answers: List[dict], document_contents: List[str]) -> str:
    full_text = "## Frequently Asked Questions and Answers\n\n"
    for item in answers:
        question_label = item.get('question_details', {}).get('label_en', 'Unknown Question')
        answer_text = item.get('answer_text', '')
        if answer_text:
             full_text += f"Q: {question_label}\nA: {answer_text}\n\n"
    if document_contents:
        full_text += "## Additional Information from Documents\n\n"
        full_text += "\n\n---\n\n".join(filter(None, document_contents))
    return full_text


def format_data_for_rag_with_language(answers: List[dict], document_contents: List[str], language: Literal['en', 'ar']) -> str:
    full_text = "## Frequently Asked Questions and Answers\n\n"
    label_key = 'label_ar' if language == 'ar' else 'label_en'
    for item in answers:
        question_label = item.get('question_details', {}).get(label_key, 'Unknown Question')
        answer_text = item.get('answer_text', '')
        if answer_text:
            full_text += f"Q: {question_label}\nA: {answer_text}\n\n"
    if document_contents:
        full_text += "## Additional Information from Documents\n\n"
        full_text += "\n\n---\n\n".join(filter(None, document_contents))
    return full_text

async def ensure_knowledge_base_is_ready(business_id: str, language: Literal['en', 'ar'] = 'en'):
    """Ensure knowledge base exists for the business. Thread-safe with proper error handling."""
    logger = logging.getLogger(__name__)
    
    if business_id in PROCESSED_BUSINESSES:
        logger.debug(f"Knowledge base for business_id '{business_id}' is already processed. Skipping ingestion.")
        return
    
    logger.info(f"Knowledge base for business_id '{business_id}' not found. Starting ingestion pipeline.")
    
    try:
        # Fetch business answers
        try:
            answers_response = await run_in_threadpool(backend_client.get_business_answers, business_id)
            answers = answers_response.get("results", []) if answers_response else []
        except Exception as exc:
            logger.error(f"Failed to fetch business answers for '{business_id}': {exc}")
            answers = []
        
        # Fetch business documents
        try:
            documents_response = await run_in_threadpool(backend_client.get_business_documents, business_id)
            document_list = documents_response.get("results", []) if documents_response else []
        except Exception as exc:
            logger.error(f"Failed to fetch business documents for '{business_id}': {exc}")
            document_list = []
        
        document_contents = []
        for doc_info in document_list:
            file_url = doc_info.get("file_url")
            file_type = doc_info.get("file_type", "").lower()
            if not file_url or not file_type:
                continue
            try:
                content = await run_in_threadpool(
                    backend_client.download_and_read_file,
                    file_url=file_url,
                    file_type=file_type
                )
                if content:
                    document_contents.append(content)
            except Exception as exc:
                doc_id = doc_info.get("id")
                logger.warning(
                    f"Failed to ingest document id={doc_id} type={file_type} url={file_url}. Skipping. Error={exc}"
                )
        
        full_knowledge_text = format_data_for_rag_with_language(answers, document_contents, language)
        
        if not full_knowledge_text.strip() or full_knowledge_text.strip() == "## Frequently Asked Questions and Answers":
            logger.warning(f"No meaningful text content found for business_id '{business_id}'. Marking as processed anyway.")
            PROCESSED_BUSINESSES.add(business_id)
            return
        
        text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
        docs = text_splitter.split_documents([Document(page_content=full_knowledge_text)])
        
        if docs:
            await run_in_threadpool(vector_db.upsert, docs, business_id)
        
        PROCESSED_BUSINESSES.add(business_id)
        logger.info(f"Ingestion complete for business_id: {business_id}. Added {len(docs)} chunks.")
        
    except Exception as exc:
        logger.error(f"Critical error during knowledge base ingestion for '{business_id}': {exc}\n{traceback.format_exc()}")
        # Don't add to PROCESSED_BUSINESSES so it can retry next time
        raise

@app.get("/", summary="Check Service Status")
async def root():
    return {"message": "Welcome to the Avatar AI Core Service. We are live!"}

@app.post("/chat/message", response_model=ChatResponse, summary="Process a user message",
          responses={400: {"model": ErrorResponse, "description": "Invalid business_id"}})
async def chat_with_message(request: ChatRequest):
    """
    Main endpoint:
    - Validates business_id
    - Ensures knowledge base exists
    - Queries vector store
    - Calls LLM safely (non-blocking)
    """
    logger = logging.getLogger(__name__)
    request_id = str(uuid.uuid4())
    
    logger.info(f"[{request_id}] Received chat message for business_id: {request.business_id} in language: {request.language}")
    logger.info(f"[{request_id}] Question: {request.question}")

    # Step 0: Validate business_id exists (only for new businesses not yet processed)
    if request.business_id not in PROCESSED_BUSINESSES:
        logger.info(f"[{request_id}] Validating business_id '{request.business_id}'...")
        is_valid, error_msg = await run_in_threadpool(
            backend_client.validate_business_id,
            request.business_id
        )
        if not is_valid:
            logger.warning(f"[{request_id}] Invalid business_id: {error_msg}")
            return JSONResponse(
                status_code=400,
                content={
                    "status": "error",
                    "error_code": "INVALID_BUSINESS_ID",
                    "message": error_msg,
                    "request_id": request_id,
                }
            )

    try:
        # Step 1: Ensure the knowledge base is ready (async-safe)
        await ensure_knowledge_base_is_ready(
            request.business_id,
            request.language
        )
    except Exception as exc:
        logger.error(f"[{request_id}] Failed to ensure knowledge base: {exc}\n{traceback.format_exc()}")
        # Continue anyway - we might still have vectors from previous ingestion

    # Step 2: Query vector store (BLOCKING → THREADPOOL)
    try:
        logger.info(f"[{request_id}] Querying vector store for relevant chunks...")
        relevant_chunks = await run_in_threadpool(
            vector_db.query,
            request.question,
            request.business_id,
            TOP_K_CHUNKS,
        )
    except Exception as exc:
        logger.error(f"[{request_id}] Vector store query failed: {exc}\n{traceback.format_exc()}")
        relevant_chunks = []

    if not relevant_chunks:
        logger.warning(f"[{request_id}] No relevant chunks found from vector store.")
        if request.language == "ar":
            return ChatResponse(
                answer="عذراً، لم أتمكن من العثور على معلومات ذات صلة للإجابة على هذا السؤال."
            )
        return ChatResponse(
            answer="I'm sorry, I couldn't find any relevant information to answer that question."
        )

    # Step 3: Call LLM (BLOCKING → THREADPOOL)
    try:
        logger.info(f"[{request_id}] Calling LLM to generate a final answer in '{request.language}'...")
        final_answer = await run_in_threadpool(
            llm_client.generate_answer,
            request.question,
            relevant_chunks,
            request.language
        )
    except Exception as exc:
        logger.error(f"[{request_id}] LLM call failed: {exc}\n{traceback.format_exc()}")
        if request.language == "ar":
            return ChatResponse(
                answer="عذراً، حدث خطأ أثناء معالجة طلبك. يرجى المحاولة مرة أخرى."
            )
        return ChatResponse(
            answer="I'm sorry, an error occurred while processing your request. Please try again."
        )

    logger.info(f"[{request_id}] Chat process complete")
    return ChatResponse(answer=final_answer)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)