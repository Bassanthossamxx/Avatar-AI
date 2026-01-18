"""LLM service wrapper (OpenAI).

Builds a language-aware system prompt and forces the model to answer strictly
from provided context.
"""

from openai import OpenAI


DEFAULT_MODEL = "gpt-4o"

class LiveLLMService:
    def __init__(self, openai_api_key: str):
        """
        Initializes the LIVE LLMService with the provided OpenAI API key.
        """
        if not openai_api_key:
            raise ValueError("OPENAI_API_KEY is not set or is empty in your .env file.")
        
        print("\n--- INITIALIZED LIVE LLM SERVICE (OpenAI) ---\n")
        self.client = OpenAI(api_key=openai_api_key)
        self.model = DEFAULT_MODEL

    @staticmethod
    def _system_prompt(language: str) -> str:
        # Language-aware prompt engineering.
        if language == 'ar':
            return (
                "You are a helpful assistant for a business, speaking in Arabic. "
                "Answer the user's question concisely and politely, based ONLY on the context provided below. "
                "Use standard Arabic punctuation. If the information is not in the context, "
                "you MUST respond with 'عذراً، ليس لدي معلومات عن هذا الأمر.' Do not make up answers."
            )

        return (
            "You are a helpful assistant for a business, speaking in English. "
            "Answer the user's question concisely and politely, based ONLY on the context provided. "
            "If the answer is not in the context, you MUST say 'I'm sorry, I don't have information about that.' "
            "Do not make up answers."
        )

    def generate_answer(self, question: str, context_chunks: list[str], language: str = 'en') -> str:
        """
        Builds a prompt and generates a clean, human-like answer in the specified language.
        """
        import logging
        logger = logging.getLogger(__name__)
        
        logger.info(f"[LLM] ACTION: Generate Answer in '{language}'")
        logger.debug(f"[LLM] DETAIL: Received question: '{question}'")
        logger.debug(f"[LLM] DETAIL: Received {len(context_chunks)} context chunks.")
        
        if not context_chunks:
            logger.warning("[LLM] No context chunks provided, returning fallback response")
            if language == 'ar':
                return "عذراً، ليس لدي معلومات عن هذا الأمر."
            return "I'm sorry, I don't have information about that."
        
        system_prompt = self._system_prompt(language)
        
        context_text = "\n---\n".join(context_chunks)
        user_prompt = f"CONTEXT:\n{context_text}\n\nUSER'S QUESTION:\n{question}"

        logger.debug("[LLM] Sending prompt to OpenAI API...")
        
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.2, # Lower temperature for more factual answers
                timeout=60.0,  # Add timeout to prevent hanging
            )
            
            if not response.choices:
                logger.error("[LLM] OpenAI returned empty choices")
                raise ValueError("OpenAI returned empty response choices")
            
            final_answer = response.choices[0].message.content
            if not final_answer:
                logger.error("[LLM] OpenAI returned empty message content")
                raise ValueError("OpenAI returned empty message content")
                
            logger.info(f"[LLM] Successfully generated answer ({len(final_answer)} chars)")
            return final_answer
            
        except Exception as exc:
            logger.error(f"[LLM] Failed to generate answer: {exc}")
            raise