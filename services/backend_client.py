import json
import os
import tempfile
import threading
from typing import Any
import requests

class BackendClient:
    def __init__(self, base_url: str, api_token: str = None, username: str = None, password: str = None):
        if not base_url:
            raise ValueError("Backend URL must be provided.")
        if not username or not password:
            raise ValueError("BACKEND_SUPERUSER_USERNAME and BACKEND_SUPERUSER_PASSWORD are required.")

        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.api_token = api_token
        self._token_lock = threading.Lock()
        if not self.api_token:
            self.api_token = self._fetch_token()
        self.headers = {"Authorization": f"Bearer {self.api_token}"}

    def _fetch_token(self) -> str:
        login_url = requests.compat.urljoin(f"{self.base_url}/", "api/superuser/login/")
        payload = {"username": self.username, "password": self.password}
        response = requests.post(login_url, headers={"Content-Type": "application/json"}, json=payload)
        if response.status_code >= 400:
            detail = response.text
            raise ValueError(f"Token fetch failed for backend client ({response.status_code}): {detail}")
        data = response.json()
        token = data.get("access")
        if not token:
            raise ValueError("Failed to fetch access token from backend response.")
        print("[BACKEND_CLIENT] Retrieved new access token.")
        self.headers = {"Authorization": f"Bearer {token}"}
        return token

    def _refresh_token(self) -> None:
        with self._token_lock:
            self.api_token = self._fetch_token()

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
        body_text = self._response_text_snippet(response).lower()
        auth_markers = ["token", "jwt", "authorization", "credentials", "not authenticated", "authentication", "expired", "invalid"]
        return any(marker in body_text for marker in auth_markers)

    def _request_with_refresh(self, method: str, url: str, **kwargs):
        method = method.upper()
        response = requests.request(method, url, headers=self.headers, **kwargs)

        if self._is_auth_problem(response):
            print("[BACKEND_CLIENT] Auth failed. Refreshing token and retrying once...")
            self._refresh_token()
            response = requests.request(method, url, headers=self.headers, **kwargs)

        try:
            response.raise_for_status()
        except Exception as exc:
            snippet = self._response_text_snippet(response)
            raise requests.HTTPError(f"Backend request failed ({response.status_code}) for {method} {url}. Body={snippet}", response=response) from exc
        return response

    def _get(self, endpoint: str):
        if not endpoint.startswith('/'):
            endpoint = f"/{endpoint}"
        url = f"{self.base_url}{endpoint}"
        response = self._request_with_refresh("get", url)
        return response.json()

    # --- 1. CONTEXT MANAGEMENT (PDF 3 Page 1 & 2) ---

    def register_context_to_backend(self, business_id: int, uuid_heygen: str, title: str):
        """
        POST /ai/contexts/
        Registers a new HeyGen Context for a business.
        Note: Rules state 'Every business must have at most one context'.
        """
        print(f"[BACKEND] Registering new context for business {business_id}...")
        url = f"{self.base_url}/ai/contexts/"
        payload = {
            "business_id": business_id,
            "uuid_heygen": uuid_heygen,
            "title": title
        }
        
        try:
            response = self._request_with_refresh("post", url, json=payload)
            return response.json()
        except requests.HTTPError as e:
            if e.response.status_code == 409:
                print(f"[BACKEND] Context already exists for business {business_id}. Use update instead.")
                return e.response.json()
            raise e

    def update_context_in_backend(self, context_db_id: int, uuid_heygen: str, title: str):
        """
        PATCH /ai/contexts/{id}/
        Updates an existing context with a new HeyGen UUID (e.g., if KB changed).
        PDF Rule: DO NOT send business_id in update body.
        """
        print(f"[BACKEND] Updating context {context_db_id} in database...")
        url = f"{self.base_url}/ai/contexts/{context_db_id}/"
        payload = {
            "uuid_heygen": uuid_heygen,
            "title": title
        }
        response = self._request_with_refresh("patch", url, json=payload)
        return response.json()

    # --- 2. AVATAR MANAGEMENT (PDF 3 Page 3) ---

    def create_avatar_in_backend(self, uuid_heygen: str, name: str, preview_url: str):
        """
        POST /ai/avatars/
        Adds a new Avatar to the global catalog.
        """
        print(f"[BACKEND] Adding new global avatar: {name}...")
        url = f"{self.base_url}/ai/avatars/"
        payload = {
            "uuid_heygen": uuid_heygen,
            "name": name,
            "preview_url": preview_url
        }
        response = self._request_with_refresh("post", url, json=payload)
        return response.json()

    # --- 3. BUSINESS CONFIGURATION & KNOWLEDGE ---

    def get_business_config(self, business_id: str) -> dict:
        """
        GET /api/dashboard/business/{id}/
        Retrieves the avatarconfig (avatar_id, context_id, voice_id) for Flutter login.
        """
        data = self._get(f"api/dashboard/business/{business_id}/")
        return data.get("avatarconfig", data)

    def get_business_documents(self, business_id: str) -> dict:
        """Fetch all KB documents that are 'ready' to be read by LLM."""
        return self._get(f"api/dashboard/knowledge/documents/?business={business_id}&status=ready")

    def download_and_read_file(self, file_url: str, file_type: str) -> str:
        """Downloads PDF/Txt/Docx and extracts text using LangChain loaders."""
        if file_url.startswith("http://") or file_url.startswith("https://"):
            full_url = file_url
        else:
            full_url = requests.compat.urljoin(self.base_url, file_url)
            
        response = self._request_with_refresh("get", full_url)
        file_suffix = f".{file_type.lower()}"

        with tempfile.NamedTemporaryFile(delete=False, suffix=file_suffix) as tmp_file:
            tmp_file.write(response.content)
            tmp_file_path = tmp_file.name

        content = ""
        try:
            from langchain_community.document_loaders import PyPDFLoader, TextLoader, Docx2txtLoader
            if file_type == "pdf": loader = PyPDFLoader(tmp_file_path)
            elif file_type == "docx": loader = Docx2txtLoader(tmp_file_path)
            elif file_type == "txt": loader = TextLoader(tmp_file_path, encoding='utf-8')
            else: return ""
            documents = loader.load()
            content = "\n".join([doc.page_content for doc in documents])
        except ImportError:
            if file_type == "txt":
                with open(tmp_file_path, 'r', encoding='utf-8') as f: content = f.read()
        finally:
            try: os.unlink(tmp_file_path)
            except: pass

        return content