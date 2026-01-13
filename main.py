import uvicorn
import logging
import os
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool

# Internal Imports
from config import OPENAI_API_KEY, BACKEND_API_URL, BACKEND_USERNAME, BACKEND_PASSWORD
from services.llm_service import LiveLLMService
from services.avatar_service import AvatarService
from vector_stores.backend_store import VectorStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Digital Human AI-Core Pro")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

avatar_service = AvatarService()
vector_store = VectorStore(OPENAI_API_KEY, BACKEND_API_URL, BACKEND_USERNAME, BACKEND_PASSWORD)
llm_client = LiveLLMService(openai_api_key=OPENAI_API_KEY)

@app.get("/preview", response_class=HTMLResponse)
async def get_preview():
    with open("preview.html", "r", encoding="utf-8") as f: return f.read()

@app.post("/avatar/voice-chat")
async def voice_pipeline(
    file: UploadFile = File(...), 
    business_id: str = Form("26"), 
    language: str = Form("ar")
):
    logger.info(f"--- 🚀 Unified Pipeline Start (Business: {business_id}) ---")

    # 1. Fetch Configuration from DRF (PDF Page 1)
    try:
        config = await run_in_threadpool(vector_store.get_business_config, business_id)
        a_id = config.get("avatar_uuid_heygen") or os.getenv("LIVEAVATAR_ID")
        v_id = config.get("voice_uuid_heygen") or "de5574fc-009e-4a01-a881-9919ef8f5a0c"
        c_id = config.get("context_uuid_heygen") or os.getenv("LIVEAVATAR_CONTEXT_ID")
    except Exception as e:
        logger.warning(f"⚠️ Configuration fetch failed: {e}")
        a_id = os.getenv("LIVEAVATAR_ID")
        v_id = "de5574fc-009e-4a01-a881-9919ef8f5a0c"
        c_id = os.getenv("LIVEAVATAR_CONTEXT_ID")
        
    # 2. STT
    audio_bytes = await file.read()
    user_text = await run_in_threadpool(avatar_service.transcribe_audio, audio_bytes)
    
    if not user_text or "failed" in user_text.lower():
        return {"error": "Transcription failed."}

    # 3. RAG & LLM
    context = await run_in_threadpool(vector_store.query, user_text, business_id)
    llm_res = await run_in_threadpool(llm_client.generate_answer, user_text, context, language)
    final_answer = llm_res.get("text", "")

    # 4. Avatar Handshake (PDF Page 2: Receive Session Token)
    session = await run_in_threadpool(
        avatar_service.get_session_token, a_id, v_id, c_id, language
    )
    
    if session and session.get("session_id"):
        # 5. Trigger Task
        await run_in_threadpool(avatar_service.trigger_voice_task, session.get("session_id"), final_answer)

        # 6. Returns standard block for Flutter/LiveKit (PDF Page 5)
        return {
            "answer": final_answer, 
            "session_token": session.get("session_token"), 
            "livekit_url": session.get("livekit_url") or session.get("ws_url"),
            "heygen_api_key": os.getenv("LIVEAVATAR_API_KEY") 
        }
    
    return {"error": "Avatar Handshake failed.", "answer": final_answer}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)