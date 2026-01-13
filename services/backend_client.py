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

    # --- NEW METHOD MATCHING PDF DOCUMENTATION ---
    def get_business_config(self, business_id: str) -> dict:
        """
        Fetches business-specific avatar settings from DRF.
        Matches URL: /api/dashboard/business/{{business_id}}/
        Reference: PDF 1 Page 1 'Get Business Details'
        """
        print(f"[BACKEND_CLIENT] Fetching business config for business_id: {business_id}")
        # The PDF explicitly states the config is returned on the business detail endpoint
        data = self._get(f"api/dashboard/business/{business_id}/")
        
        # Based on PDF 2 Page 2, the avatar data is usually nested in 'avatarconfig'
        return data.get("avatarconfig", data)

    def get_business_answers(self, business_id: str) -> dict:
        return self._get(f"api/dashboard/knowledge/answers/?business={business_id}")

    def get_business_documents(self, business_id: str) -> dict:
        return self._get(f"api/dashboard/knowledge/documents/?business={business_id}&status=ready")

    def download_and_read_file(self, file_url: str, file_type: str) -> str:
        # (Keep existing implementation for file processing...)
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

if __name__ == "__main__":
    # Test Block
    from dotenv import load_dotenv
    load_dotenv()
    
    client = BackendClient(
        base_url=os.getenv("BACKEND_API_URL"),
        username=os.getenv("BACKEND_SUPERUSER_USERNAME"),
        password=os.getenv("BACKEND_SUPERUSER_PASSWORD")
    )
    
    biz_id = os.getenv("TEST_BUSINESS_ID", "26")
    print(f"--- Testing Config Fetch for Business {biz_id} ---")
    config = client.get_business_config(biz_id)
    print(json.dumps(config, indent=2))