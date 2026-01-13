import os
import requests
import logging
import tempfile
from openai import OpenAI

logger = logging.getLogger(__name__)

class AvatarService:
    def __init__(self):
        self.api_key = os.getenv("LIVEAVATAR_API_KEY")
        self.hf_base = os.getenv("HF_BASE_URL", "").rstrip('/')
        self.tts_url = os.getenv("TTS_API_URL")
        self.openai_api_key = os.getenv("OPENAI_API_KEY")

        if self.openai_api_key:
            self.openai_client = OpenAI(api_key=self.openai_api_key)

    def transcribe_audio(self, audio_bytes):
        """Transcribes audio via OpenAI Whisper."""
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp_file:
                tmp_file.write(audio_bytes)
                tmp_path = tmp_file.name
            with open(tmp_path, "rb") as f:
                transcript = self.openai_client.audio.transcriptions.create(model="whisper-1", file=f)
            os.unlink(tmp_path)
            return transcript.text
        except Exception as e:
            logger.error(f"❌ STT Error: {e}")
            return "Transcription failed."

    def get_tts_audio_only(self, text, gender="female"):
        """Generates cloned voice URL from Hugging Face."""
        try:
            res = requests.post(self.tts_url, json={"text": text, "gender": gender}, timeout=60)
            if res.status_code == 200:
                audio_path = res.json().get('audio_url', '').lstrip('/')
                return f"{self.hf_base}/{audio_path}"
            return ""
        except: return ""

    def get_session_token(self, avatar_id, voice_id, context_id, language="ar"):
        """
        Follows PDF Page 2: Token Creation + Session Start.
        """
        print(f"[LIVEAVATAR] Handshake for Avatar: {avatar_id}")
        token_url = "https://api.liveavatar.com/v1/sessions/token"
        
        # HEADERS: PDF Page 2 requires x-api-key for management
        headers = {
            "x-api-key": self.api_key,
            "Content-Type": "application/json",
            "accept": "application/json"
        }
        
        payload = {
            "avatar_id": avatar_id,
            "mode": "FULL",
            "avatar_persona": {
                "voice_id": voice_id, 
                "language": language, 
                "context_id": context_id
            }
        }
        
        try:
            res = requests.post(token_url, headers=headers, json=payload, timeout=25)
            
            if res.status_code == 200:
                data = res.json().get("data", {})
                session_token = data.get("session_token")

                # 🚀 Ignite Live Session (PDF Page 2 Requirement)
                # Uses Authorization: <session_token>
                print(f"🚀 Igniting Live Session: {data.get('session_id')}")
                requests.post(
                    "https://api.liveavatar.com/v1/sessions/start", 
                    headers={"Authorization": f"Bearer {session_token}", "Content-Type": "application/json"},
                    timeout=20
                )
                return data
            
            logger.error(f"❌ Handshake Error {res.status_code}: {res.text}")
            return None
        except Exception as e:
            logger.error(f"❌ Handshake Exception: {e}")
            return None

    def trigger_voice_task(self, session_id, text, gender="female"):
        """Uses Unified Task Endpoint to inject audio."""
        try:
            audio_url = self.get_tts_audio_only(text, gender)
            if not audio_url: return ""

            print(f"[AVATAR] Sending Talk Task to session: {session_id}")
            task_url = "https://api.liveavatar.com/v1/sessions/task"
            headers = {"x-api-key": self.api_key, "Content-Type": "application/json"}
            
            payload = {
                "session_id": session_id,
                "task_type": "talk", 
                "input": { "audio_url": audio_url }
            }
            
            res = requests.post(task_url, headers=headers, json=payload, timeout=20)
            return audio_url if res.status_code == 200 else ""
        except Exception as e:
            logger.error(f"❌ Task Exception: {e}")
            return ""