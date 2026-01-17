from openai import OpenAI
import os
import logging
from services.avatar_service import AvatarService 

logger = logging.getLogger(__name__)

class LiveLLMService:
    def __init__(self, openai_api_key: str):
        if not openai_api_key:
            raise ValueError("OPENAI_API_KEY is not set or is empty in your .env file.")
        
        print("\n--- INITIALIZED LIVE LLM SERVICE (OpenAI) ---\n")
        self.client = OpenAI(api_key=openai_api_key)
        self.model = "gpt-4o"
        
        # Initialize the Avatar Link for real-time lip-sync
        self.avatar_service = AvatarService()

    # --- NEW TASK: CONTEXT PERSONA GENERATION ---
    def generate_context_persona(self, business_name: str, kb_content: str) -> str:
        """
        Takes the raw Business Knowledge Base (PDF text) and transforms it into 
         a professional persona prompt for the LiveAvatar 'Context' API.
        """
        print(f"[LLM] ACTION: Generating Master Context for business: {business_name}")
        
        system_instructions = (
            "You are a professional AI Persona Architect. Your goal is to write a detailed 'System Prompt' "
            "for a Digital Human Avatar. \n\n"
            "The output must be a single, cohesive instruction block that defines: \n"
            f"1. Identity: You are the virtual assistant for '{business_name}'.\n"
            "2. Knowledge: A concise summary of the core facts provided in the Knowledge Base below.\n"
            "3. Behavior: You are polite, professional, and helpful. You speak in a natural, human-like tone.\n"
            "4. Language: You are fully bilingual in Arabic and English.\n"
            "5. Rules: You only answer questions based on the provided Knowledge Base. "
            "If the information is missing, politely say you don't know.\n\n"
            "Write the prompt so it directly instructs the AI on how to act when a user speaks to it."
        )

        user_input = f"KNOWLEDGE BASE CONTENT:\n{kb_content}"

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_instructions},
                {"role": "user", "content": user_input}
            ],
            temperature=0.3, # Low temperature for factual persona creation
        )
        
        persona = response.choices[0].message.content
        print(f"[LLM] Master Persona Generated (First 100 chars): {persona[:100]}...")
        return persona

    # --- EXISTING TASK: CHATBOT LOGIC (KEEPING EXACTLY THE SAME) ---
    def generate_answer(self, question: str, context_chunks: list, language: str = 'en', session_id: str = None) -> dict:
        """
        Generates a text answer, and if a session_id is provided, 
        triggers the professional voice + avatar lip-sync.
        """
        print(f"[LLM] ACTION: Generate Answer in '{language}'")
        
        if language == 'ar':
            system_prompt = (
                "You are a helpful assistant for a business, speaking in Arabic. "
                "Answer the user's question concisely and politely, based ONLY on the context provided below. "
                "If the information is not in the context, respond with 'عذراً، ليس لدي معلومات عن هذا الأمر.'"
            )
            gender = "female"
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
            # Updated to match your current AvatarService method name
            avatar_res = self.avatar_service.trigger_voice_task(
                session_id=session_id, 
                text=final_answer, 
                gender=gender
            )
            avatar_status = "Triggered Successfully" if avatar_res else "Error: Task Injection Failed"

        return {
            "text": final_answer,
            "avatar_status": avatar_status
        }