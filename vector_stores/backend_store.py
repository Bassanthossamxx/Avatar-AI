import requests
import threading
from langchain_openai import OpenAIEmbeddings

class VectorStore:
    def __init__(self, openai_api_key, base_url, username, password):
        self.base_url = base_url.rstrip("/")
        self.embeddings = OpenAIEmbeddings(openai_api_key=openai_api_key)
        self.username = username
        self.password = password
        self.headers = {}
        self._refresh_token()

    def _refresh_token(self):
        res = requests.post(f"{self.base_url}/api/superuser/login/", json={"username": self.username, "password": self.password})
        self.headers = {"Authorization": f"Bearer {res.json()['access']}"}

    def _request_with_refresh(self, method, url, **kwargs):
        res = requests.request(method, url, headers=self.headers, **kwargs)
        if res.status_code in [401, 403]:
            self._refresh_token()
            res = requests.request(method, url, headers=self.headers, **kwargs)
        return res

    def query(self, query_text, business_id):
        vector = self.embeddings.embed_query(query_text)
        res = self._request_with_refresh("post", f"{self.base_url}/ai/vectors/query/", json={"business_id": business_id, "query_vector": vector})
        return [r["metadata"]["text"] for r in res.json().get("results", [])]

    def get_business_config(self, business_id):
        res = self._request_with_refresh("get", f"{self.base_url}/api/dashboard/business/{business_id}/")
        return res.json()