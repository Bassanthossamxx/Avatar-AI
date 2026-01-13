from openai import OpenAI
import os
import logging
from services.avatar_service import AvatarService # <--- NEW: Import your Avatar link

logger = logging.getLogger(__name__)

class LiveLLMService:
    def __init__(self, openai_api_key: str):
        if not openai_api_key:
            raise ValueError("OPENAI_API_KEY is not set or is empty in your .env file.")
        
        print("\n--- INITIALIZED LIVE LLM SERVICE (OpenAI) ---\n")
        self.client = OpenAI(api_key=openai_api_key)
        self.model = "gpt-4o"
        
        # Initialize the Avatar Link
        self.avatar_service = AvatarService()

    def generate_answer(self, question: str, context_chunks: list, language: str = 'en', session_id: str = None) -> dict:
        """
        Generates a text answer, and if a session_id is provided, 
        triggers the professional voice + avatar lip-sync.
        """
        print(f"[LLM] ACTION: Generate Answer in '{language}'")
        
        # --- (Your existing prompt logic stays exactly the same) ---
        if language == 'ar':
            system_prompt = (
                "You are a helpful assistant for a business, speaking in Arabic. "
                "Answer the user's question concisely and politely, based ONLY on the context provided below. "
                "If the information is not in the context, respond with 'عذراً، ليس لدي معلومات عن هذا الأمر.'"
            )
            gender = "female" # Match this to your ref_female.wav
        else: 
            system_prompt = (
                "You are a helpful assistant for a business, speaking in English. "
                "Answer the user's question concisely and politely, based ONLY on the context provided."
            )
            gender = "female"

        context_text = "\n---\n".join(context_chunks)
        user_prompt = f"CONTEXT:\n{context_text}\n\nUSER'S QUESTION:\n{question}"

        # 1. GENERATE TEXT RESPONSE
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.2,
        )
        
        final_answer = response.choices[0].message.content
        print(f"[LLM] Answer Generated: '{final_answer[:50]}...'")

        # 2. TRIGGER DIGITAL HUMAN PIPELINE
        # If we have a session_id from the frontend, we make the avatar talk!
        avatar_status = "Skipped (No Session ID)"
        if session_id:
            print(f"[AVATAR] Sending answer to Hugging Face + LiveAvatar...")
            avatar_res = self.avatar_service.make_avatar_speak(
                session_id=session_id, 
                text=final_answer, 
                gender=gender
            )
            avatar_status = "Triggered Successfully" if "error" not in avatar_res else f"Error: {avatar_res}"

        return {
            "text": final_answer,
            "avatar_status": avatar_status
        }