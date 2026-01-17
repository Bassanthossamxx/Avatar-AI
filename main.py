import uvicorn
import logging
import os
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool

# Internal Imports
from config import OPENAI_API_KEY, BACKEND_API_URL, BACKEND_USERNAME, BACKEND_PASSWORD
from services.llm_service import LiveLLMService
from services.avatar_service import AvatarService
from vector_stores.backend_store import VectorStore

# Setup Professional Logging
logging.basicConfig(
    level=logging.INFO, 
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Digital Human AI-Core Pro")

# Enable CORS for Flutter and Web testing
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Services
avatar_service = AvatarService()
vector_store = VectorStore(OPENAI_API_KEY, BACKEND_API_URL, BACKEND_USERNAME, BACKEND_PASSWORD)
llm_client = LiveLLMService(openai_api_key=OPENAI_API_KEY)

@app.get("/preview", response_class=HTMLResponse)
async def get_preview():
    """Serves the web-based test interface."""
    try:
        with open("preview.html", "r", encoding="utf-8") as f: 
            return f.read()
    except FileNotFoundError:
        return "preview.html not found. Ensure it is in the root directory."

# --- 🛠️ ONBOARDING ENDPOINT (PDF 4 - Requirement A) ---

@app.post("/avatar/setup-context")
async def setup_business_context(business_id: int, business_name: str):
    """
    ONBOARDING FLOW:
    1. Downloads authenticated PDFs from DRF.
    2. LLM extracts facts to create a unique 'Digital Soul' (Persona).
    3. Creates the Context ID on LiveAvatar/HeyGen.
    4. Registers the context_id back to the DRF database for Flutter to use.
    """
    logger.info(f"--- 🛠️ Setup Context Request: {business_name} (ID: {business_id}) ---")

    try:
        # 1. Fetch 'Ready' Knowledge Base documents from DRF
        docs_response = await run_in_threadpool(vector_store.get_business_documents, str(business_id))
        docs = docs_response.get("results", [])
        
        kb_text = ""
        if not docs:
            logger.warning("No documents found in DRF. Using default description for persona.")
            kb_text = f"{business_name} is a high-quality business dedicated to excellent customer service."
        else:
            # 2. Extract text from all PDFs (Authenticated)
            for doc in docs:
                content = await run_in_threadpool(
                    vector_store.download_and_read_file, doc['file_url'], doc['file_type']
                )
                kb_text += content + "\n\n"

        # 3. Use LLM to design the Avatar's Identity/Rules
        master_prompt = await run_in_threadpool(
            llm_client.generate_context_persona, business_name, kb_text
        )

        # 4. Register the persona Context on LiveAvatar Pro API
        context_uuid = await run_in_threadpool(
            avatar_service.create_heygen_context, f"{business_name} Identity", master_prompt
        )

        if not context_uuid:
            # Logic: If API fails, check console for specific 401/404 errors.
            # You can fallback to a placeholder context_id here if needed for testing.
            raise HTTPException(status_code=502, detail="LiveAvatar Context Creation Failed. Check API Key.")

        # 5. Sync the new Context UUID back to the DRF database
        backend_sync = await run_in_threadpool(
            vector_store.register_context_to_backend, business_id, context_uuid, f"{business_name} Pro Context"
        )

        return {
            "status": "success",
            "message": f"Context created and synced for {business_name}",
            "heygen_context_id": context_uuid,
            "backend_record_id": backend_sync.get("id")
        }

    except Exception as e:
        logger.error(f"❌ Setup Context Error: {e}")
        return {"status": "error", "message": str(e)}


# --- 🚀 CHAT PIPELINE ENDPOINT (PDF 4 - Requirement C) ---

@app.post("/avatar/voice-chat")
async def voice_pipeline(
    file: UploadFile = File(...), 
    business_id: str = Form("26"), 
    language: str = Form("en") # Defaulting to English as per request
):
    logger.info(f"--- 🚀 Pipeline Request Received (Business: {business_id}) ---")

    # 1. Fetch Dynamic Business Config from DRF
    try:
        config = await run_in_threadpool(vector_store.get_business_config, business_id)
        a_id = config.get("avatar_uuid_heygen") or os.getenv("LIVEAVATAR_ID")
        v_id = config.get("voice_uuid_heygen") or "de5574fc-009e-4a01-a881-9919ef8f5a0c"
        c_id = config.get("context_uuid_heygen") or os.getenv("LIVEAVATAR_CONTEXT_ID")
    except Exception as e:
        logger.warning(f"⚠️ DRF fetch failed, using fallback environment IDs: {e}")
        a_id = os.getenv("LIVEAVATAR_ID")
        v_id = "de5574fc-009e-4a01-a881-9919ef8f5a0c"
        c_id = os.getenv("LIVEAVATAR_CONTEXT_ID")
        
    # 2. STT: User Voice -> Text (OpenAI Whisper)
    audio_bytes = await file.read()
    user_text = await run_in_threadpool(avatar_service.transcribe_audio, audio_bytes)
    
    if not user_text or "failed" in user_text.lower():
        return {"error": "Could not understand audio input."}

    # 3. RAG: Knowledge Search + GPT-4o Reasoning
    context_chunks = await run_in_threadpool(vector_store.query, user_text, business_id)
    llm_res = await run_in_threadpool(llm_client.generate_answer, user_text, context_chunks, language)
    final_answer = llm_res.get("text", "")

    # 4. Digital Human Handshake (Session Start)
    session = await run_in_threadpool(
        avatar_service.get_session_token, a_id, v_id, c_id, language
    )
    
    if session and session.get("session_id"):
        # 5. Inject Audio into the Avatar mouth (Task API)
        await run_in_threadpool(
            avatar_service.trigger_voice_task, session.get("session_id"), final_answer
        )

        # 6. Success: Return connection data for LiveKit Client
        return {
            "answer": final_answer, 
            "session_token": session.get("session_token"), 
            "livekit_url": session.get("livekit_url") or session.get("ws_url"),
            "session_id": session.get("session_id")
        }
    
    # Error state: Return answer but explain session failed
    logger.error("❌ Avatar session failed to ignite.")
    return {"error": "Avatar Handshake failed.", "answer": final_answer}

if __name__ == "__main__":
    # Start server on 8000
    uvicorn.run(app, host="0.0.0.0", port=8000)