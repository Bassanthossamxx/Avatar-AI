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

    # --- NEW: CONTEXT CREATION (PDF 4 Requirement) ---
    def create_heygen_context(self, name: str, prompt: str):
        print(f"[LIVEAVATAR] Creating Context for: {name}")
        
        # PRO TIP: Try the master HeyGen API for Pro features
        url = "https://api.heygen.com/v1/context.create" 
        
        headers = {
            "x-api-key": self.api_key,
            "Content-Type": "application/json"
        }

        payload = {
            "name": name,
            "prompt": prompt
        }

        try:
            res = requests.post(url, headers=headers, json=payload, timeout=30)
            
            # If the master domain fails, fall back to liveavatar domain
            if res.status_code != 200:
                print(f"⚠️ Master API failed, trying LiveAvatar fallback...")
                res = requests.post("https://api.liveavatar.com/v1/contexts", 
                                   headers=headers, 
                                   json={"name": name, "prompt": prompt, "opening_text": "Hello!"})

            if res.status_code == 200:
                data = res.json().get("data", {})
                return data.get("context_id")
            
            # This print is critical for you to see in the console:
            print(f"❌ CONTEXT API ERROR: Status {res.status_code} - Body: {res.text}")
            return None
        except Exception as e:
            print(f"❌ Context Exception: {e}")
            return None


    def transcribe_audio(self, audio_bytes):
        """Transcribes audio via OpenAI Whisper."""
        try:
            print("[STT] Transcribing via OpenAI Whisper...")
            with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp_file:
                tmp_file.write(audio_bytes)
                tmp_path = tmp_file.name
            with open(tmp_path, "rb") as audio_file:
                transcript = self.openai_client.audio.transcriptions.create(
                    model="whisper-1", 
                    file=audio_file
                )
            os.unlink(tmp_path)
            print(f"✅ User said: {transcript.text}")
            return transcript.text
        except Exception as e:
            logger.error(f"❌ OpenAI STT Error: {e}")
            return "Transcription failed."

    def get_tts_audio_only(self, text, gender="female"):
        """Generates cloned voice URL from Hugging Face."""
        try:
            res = requests.post(self.tts_url, json={"text": text, "gender": gender}, timeout=60)
            if res.status_code == 200:
                data = res.json()
                audio_path = data.get('audio_url', '').lstrip('/')
                return f"{self.hf_base}/{audio_path}"
            return ""
        except: return ""

    # --- UPDATED: Defaulting to English (language='en') ---
    def get_session_token(self, avatar_id, voice_id, context_id, language="en"):
        """
        Follows PDF Page 2: Token Creation + Session Start.
        """
        print(f"[LIVEAVATAR] Handshake for Avatar: {avatar_id} (Language: {language})")
        token_url = "https://api.liveavatar.com/v1/sessions/token"
        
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

    def stop_session(self, session_id):
        """Standard Cleanup to save Pro credits."""
        url = "https://api.liveavatar.com/v1/sessions/stop"
        headers = {"x-api-key": self.api_key, "Content-Type": "application/json"}
        payload = {"session_id": session_id, "reason": "USER_CLOSED"}
        try:
            res = requests.post(url, headers=headers, json=payload)
            return res.status_code == 200
        except: return False