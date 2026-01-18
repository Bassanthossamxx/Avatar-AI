"""Vector store gateway backed by the remote backend service.

Responsibilities:
- Authenticate with backend as superuser.
- Create embeddings using OpenAI.
- Upsert/query vectors through backend endpoints.
"""

import threading
from typing import Any

import requests
from langchain_openai import OpenAIEmbeddings

class VectorStore:
    def __init__(self, openai_api_key: str, base_url: str, username: str, password: str):
        """
        Initializes the VectorStore, authenticates with the backend to get a token,
        and prepares for making API calls.
        """
        print("\n--- INITIALIZING LIVE BACKEND VECTOR STORE ---\n")
        
        if not all([openai_api_key, base_url, username, password]):
            raise ValueError("Missing one or more required arguments for VectorStore initialization.")

        self.base_url = base_url
        self.embeddings = OpenAIEmbeddings(openai_api_key=openai_api_key)

        self.username = username
        self.password = password
        self._token_lock = threading.Lock()
        
        # --- NEW: Automatic Token Authentication ---
        print("Attempting to log in as superuser to get auth token...")
        self._refresh_token()

    def _fetch_token(self) -> str:
        login_response = requests.post(
            f"{self.base_url}/api/superuser/login/",
            json={"username": self.username, "password": self.password},
        )
        login_response.raise_for_status()
        data: Any = login_response.json()
        token = data.get("access") if isinstance(data, dict) else None
        if not token:
            raise ValueError("Login succeeded but no 'access' token was found.")
        return token

    def _refresh_token(self) -> None:
        with self._token_lock:
            api_token = self._fetch_token()
            self.headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_token}",
            }
            print("Login successful. Auth token acquired.")

    @staticmethod
    def _response_text_snippet(response: requests.Response, limit: int = 500) -> str:
        try:
            return (response.text or "")[:limit]
        except Exception:
            return ""

    def _is_auth_problem(self, response: requests.Response) -> bool:
        if response.status_code == 401:
            return True
        if response.status_code != 403:
            return False
        body_text = ""
        try:
            data: Any = response.json()
            if isinstance(data, dict):
                body_text = str(data.get("detail") or data.get("message") or data)
            else:
                body_text = str(data)
        except Exception:
            body_text = self._response_text_snippet(response)
        body_text = (body_text or "").lower()
        return any(x in body_text for x in ["token", "jwt", "authorization", "credentials", "expired", "invalid", "not authenticated", "authentication"]) 

    def _request_with_refresh(self, method: str, url: str, **kwargs) -> requests.Response:
        method = method.upper()
        response = requests.request(method, url, headers=self.headers, **kwargs)
        if self._is_auth_problem(response):
            print("[BACKEND_API] Auth failed. Refreshing token and retrying once...")
            self._refresh_token()
            response = requests.request(method, url, headers=self.headers, **kwargs)

        try:
            response.raise_for_status()
        except Exception as exc:
            snippet = self._response_text_snippet(response)
            raise requests.HTTPError(
                f"Backend vector request failed ({response.status_code}) for {method} {url}. Body={snippet}",
                response=response,
            ) from exc
        return response

    def upsert(self, documents: list, client_id: str):
        """
        Creates embeddings and sends them to the backend's /insert/ endpoint.
        """
        import logging
        logger = logging.getLogger(__name__)
        
        logger.info(f"[BACKEND_API] ACTION: Upsert for client '{client_id}' with {len(documents)} documents")
        
        if not documents:
            logger.warning(f"[BACKEND_API] No documents to upsert for client '{client_id}'")
            return {"status": "skipped", "reason": "no documents"}
        
        try:
            chunk_texts = [doc.page_content for doc in documents]
            vectors = self.embeddings.embed_documents(chunk_texts)
        except Exception as embed_exc:
            logger.error(f"[BACKEND_API] Failed to create embeddings: {embed_exc}")
            raise
        
        vectors_to_upsert = []
        for i, (doc, vec) in enumerate(zip(documents, vectors)):
            vectors_to_upsert.append({
                "id": f"{client_id}_chunk_{i}",
                "embedding": vec,
                "metadata": { "text": doc.page_content, "page": doc.metadata.get('page', 0) }
            })
        
        payload = {"business_id": client_id, "vectors": vectors_to_upsert}
        
        logger.info(f"[BACKEND_API] Sending {len(vectors_to_upsert)} vectors to the /insert/ endpoint...")
        response = self._request_with_refresh(
            "post",
            f"{self.base_url}/ai/vectors/insert/",
            json=payload,
        )
        
        logger.info(f"[BACKEND_API] Upsert successful for client '{client_id}'.")
        return response.json()

    def query(self, query_text: str, client_id: str, top_k: int = 5) -> list[str]:
        """
        Creates a query embedding and gets relevant chunks from the backend's /query/ endpoint.
        Returns empty list on any failure to prevent crashes.
        """
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            logger.debug(f"[BACKEND_API] ACTION: Query for client '{client_id}'")
            
            # Create embedding for the query
            try:
                query_vector = self.embeddings.embed_query(query_text)
            except Exception as embed_exc:
                logger.error(f"[BACKEND_API] Failed to create query embedding: {embed_exc}")
                return []
            
            payload = {"business_id": client_id, "query_vector": query_vector, "top_k": top_k}

            logger.debug(f"[BACKEND_API] Sending query to the /query/ endpoint for client: '{client_id}'")
            response = self._request_with_refresh(
                "post",
                f"{self.base_url}/ai/vectors/query/",
                json=payload,
            )

            # Safely parse response
            try:
                response_data = response.json()
            except Exception as json_exc:
                logger.error(f"[BACKEND_API] Failed to parse query response JSON: {json_exc}")
                return []
            
            results = response_data.get("results", []) if isinstance(response_data, dict) else []
            
            # Safely extract text from results
            retrieved_texts = []
            for result in results:
                if isinstance(result, dict):
                    metadata = result.get("metadata", {})
                    if isinstance(metadata, dict) and "text" in metadata:
                        retrieved_texts.append(metadata["text"])
            
            logger.info(f"[BACKEND_API] Retrieved {len(retrieved_texts)} relevant chunks for client '{client_id}'.")
            return retrieved_texts
            
        except requests.HTTPError as http_exc:
            logger.error(f"[BACKEND_API] HTTP error during query: {http_exc}")
            raise  # Re-raise HTTP errors to trigger proper error handling
        except Exception as exc:
            logger.error(f"[BACKEND_API] Unexpected error during query: {exc}")
            return []  # Return empty list for other errors to allow graceful degradation