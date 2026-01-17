import requests
import threading
import tempfile
import os
from langchain_openai import OpenAIEmbeddings

class VectorStore:
    def __init__(self, openai_api_key, base_url, username, password):
        print("\n--- INITIALIZING LIVE BACKEND VECTOR STORE ---\n")
        self.base_url = base_url.rstrip("/")
        self.embeddings = OpenAIEmbeddings(openai_api_key=openai_api_key)
        self.username = username
        self.password = password
        self.headers = {}
        self._token_lock = threading.Lock()
        self._refresh_token()

    def _refresh_token(self):
        """Authenticates as a superuser to access management endpoints."""
        with self._token_lock:
            login_url = f"{self.base_url}/api/superuser/login/"
            payload = {"username": self.username, "password": self.password}
            try:
                res = requests.post(login_url, json=payload)
                res.raise_for_status()
                token = res.json().get('access')
                self.headers = {"Authorization": f"Bearer {token}"}
                print("[BACKEND_API] Superuser authentication successful.")
            except Exception as e:
                print(f"[BACKEND_API] FATAL: Superuser login failed: {e}")

    def _request_with_refresh(self, method, url, **kwargs):
        """Helper to auto-retry with a fresh token if the current one expires."""
        res = requests.request(method, url, headers=self.headers, **kwargs)
        if res.status_code in [401, 403]:
            print("[BACKEND_API] Token expired or unauthorized. Refreshing...")
            self._refresh_token()
            res = requests.request(method, url, headers=self.headers, **kwargs)
        return res

    # --- 1. CHAT OPERATIONS ---

    def query(self, query_text, business_id):
        """Retrieves relevant text chunks from the vector database for RAG."""
        print(f"[BACKEND_API] Querying knowledge for business: {business_id}")
        vector = self.embeddings.embed_query(query_text)
        url = f"{self.base_url}/ai/vectors/query/"
        payload = {"business_id": business_id, "query_vector": vector}
        res = self._request_with_refresh("post", url, json=payload)
        return [r["metadata"]["text"] for r in res.json().get("results", [])]

    # --- 2. MANAGEMENT OPERATIONS (ONBOARDING) ---

    def get_business_config(self, business_id):
        """Fetches the current Avatar/Voice configuration for a business."""
        url = f"{self.base_url}/api/dashboard/business/{business_id}/"
        res = self._request_with_refresh("get", url)
        data = res.json()
        return data.get("avatarconfig", data)

    def get_business_documents(self, business_id: str) -> dict:
        """Fetches the list of knowledge documents (PDFs) uploaded to DRF."""
        url = f"{self.base_url}/api/dashboard/knowledge/documents/?business={business_id}&status=ready"
        res = self._request_with_refresh("get", url)
        return res.json()

    def register_context_to_backend(self, business_id: int, uuid_heygen: str, title: str):
        """Links the new HeyGen Context UUID to the business in your DRF backend."""
        url = f"{self.base_url}/ai/contexts/"
        payload = {
            "business_id": business_id,
            "uuid_heygen": uuid_heygen,
            "title": title
        }
        res = self._request_with_refresh("post", url, json=payload)
        return res.json()

    def download_and_read_file(self, file_url: str, file_type: str) -> str:
        """
        Downloads a knowledge file from DRF using the Superuser token.
        Fixes 'invalid pdf header' by ensuring authentication is sent.
        """
        if not file_url.startswith("http"):
            file_url = requests.compat.urljoin(self.base_url, file_url)
            
        print(f"[BACKEND_CLIENT] Downloading authenticated file: {file_url}")
        
        # CRITICAL FIX: Use the authenticated helper instead of a direct requests.get
        response = self._request_with_refresh("GET", file_url)
        
        if response.status_code != 200:
            print(f"❌ Error: Backend returned {response.status_code} for file download.")
            print(f"DEBUG Response Body: {response.text[:100]}")
            return ""

        file_suffix = f".{file_type.lower()}"
        with tempfile.NamedTemporaryFile(delete=False, suffix=file_suffix) as tmp_file:
            tmp_file.write(response.content)
            tmp_file_path = tmp_file.name

        content = ""
        try:
            from langchain_community.document_loaders import PyPDFLoader, TextLoader, Docx2txtLoader

            if file_type == "pdf":
                loader = PyPDFLoader(tmp_file_path)
            elif file_type == "docx":
                loader = Docx2txtLoader(tmp_file_path)
            elif file_type == "txt":
                loader = TextLoader(tmp_file_path, encoding='utf-8')
            else:
                return ""

            documents = loader.load()
            content = "\n".join([doc.page_content for doc in documents])
        
        except Exception as e:
            print(f"❌ Error extracting text from {file_type}: {e}")
        
        finally:
            if os.path.exists(tmp_file_path):
                os.unlink(tmp_file_path)

        return content