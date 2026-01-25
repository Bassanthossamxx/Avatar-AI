"""Backend API client.

Responsibilities:
- Authenticate as backend superuser and automatically refresh tokens.
- Fetch business answers/documents.
- Download documents and extract text (PDF/DOCX/TXT) with basic integrity checks.

This module intentionally keeps network handling defensive: redirects, retries,
and common backend "HTML wrapper" responses are handled to avoid hard crashes.
"""

import json
import os
import re
import tempfile
import threading
import time
from typing import Any

import requests

DEFAULT_TIMEOUT_S: tuple[int, int] = (10, 120)
MAX_REDIRECT_HOPS = 5
PDF_ACCEPT_HEADER = "application/pdf,application/octet-stream;q=0.9,*/*;q=0.8"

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

        # Some backends return 403 for invalid/expired tokens.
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
        auth_markers = [
            "token",
            "jwt",
            "authorization",
            "credentials",
            "not authenticated",
            "authentication",
            "expired",
            "invalid",
            "not valid",
        ]
        return any(marker in body_text for marker in auth_markers)

    def _request_with_refresh(self, method: str, url: str, **kwargs) -> requests.Response:
        """Perform an authenticated request; refresh token once if auth fails."""
        method = method.upper()
        merged_headers = dict(self.headers)
        extra_headers = kwargs.pop("headers", None)
        if isinstance(extra_headers, dict):
            merged_headers.update({k: v for k, v in extra_headers.items() if v is not None})

        response = requests.request(method, url, headers=merged_headers, **kwargs)

        if self._is_auth_problem(response):
            print("[BACKEND_CLIENT] Auth failed. Refreshing token and retrying once...")
            try:
                response.close()
            except Exception:
                pass
            try:
                self._refresh_token()
            except Exception as exc:
                snippet = self._response_text_snippet(response)
                raise ValueError(
                    f"Backend auth failed and token refresh also failed. "
                    f"Status={response.status_code} Body={snippet}"
                ) from exc

            # Preserve any per-request headers (e.g., Accept) on the retry.
            merged_headers = dict(self.headers)
            if isinstance(extra_headers, dict):
                merged_headers.update({k: v for k, v in extra_headers.items() if v is not None})
            response = requests.request(method, url, headers=merged_headers, **kwargs)

        try:
            response.raise_for_status()
        except Exception as exc:
            snippet = self._response_text_snippet(response)
            raise requests.HTTPError(
                f"Backend request failed ({response.status_code}) for {method} {url}. Body={snippet}",
                response=response,
            ) from exc

        return response

    def list_admins(self) -> list[dict[str, Any]]:
        """List admins with their business_id.

        Backend endpoint:
            GET /api/dashboard/admins/
        """

        url = requests.compat.urljoin(f"{self.base_url}/", "api/dashboard/admins/")
        response = self._request_with_refresh("get", url, timeout=DEFAULT_TIMEOUT_S)
        data: Any = response.json()

        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]

        raise ValueError(
            f"Unexpected admins response shape: {type(data).__name__}. Expected list."
        )

    def find_business_id_by_admin_email(self, email: str) -> int:
        """Find business_id for the given admin email (case-insensitive).

        Raises ValueError if the email is not found.
        """

        normalized = (email or "").strip().lower()
        if not normalized:
            raise ValueError("Email must be provided.")

        admins = self.list_admins()
        for item in admins:
            item_email = (item.get("email") or "").strip().lower()
            if item_email == normalized:
                business_id = item.get("business_id")
                if isinstance(business_id, int):
                    return business_id
                if isinstance(business_id, str) and business_id.isdigit():
                    return int(business_id)
                raise ValueError(
                    f"Admin email matched but business_id is invalid: {business_id!r}"
                )

        raise ValueError(f"No admin found for email: {email}")

    def create_ai_context(self, *, uuid_heygen: str, title: str, business_id: int) -> dict[str, Any] | None:
        """Persist (business_id -> LiveAvatar context id) mapping in backend.

        Backend endpoint (per product contract):
            POST /ai/contexts/
        Body:
            {"uuid_heygen": "...", "title": "...", "business_id": 123}

        Returns parsed JSON on success, otherwise None.
        """

        url = requests.compat.urljoin(f"{self.base_url}/", "ai/contexts/")
        payload = {
            "uuid_heygen": uuid_heygen,
            "title": title,
            "business_id": business_id,
        }

        try:
            response = self._request_with_refresh(
                "post",
                url,
                json=payload,
                timeout=DEFAULT_TIMEOUT_S,
            )
        except requests.HTTPError as exc:
            resp = getattr(exc, "response", None)
            status = getattr(resp, "status_code", None)
            body = None
            try:
                body = resp.json() if resp is not None else None
            except Exception:
                body = getattr(resp, "text", None)

            # If backend already has the mapping, we can treat it as success.
            if status in (400, 409):
                body_text = str(body).lower() if body is not None else ""
                if "already" in body_text or "exist" in body_text or "duplicate" in body_text:
                    return None

            raise

        try:
            data: Any = response.json()
        except Exception:
            return None

        if isinstance(data, dict):
            return data
        return None

    @staticmethod
    def _find_pdf_header_offset(first_bytes: bytes) -> int:
        """Return offset of %PDF- header within provided bytes, or -1 if not found."""
        return first_bytes.find(b"%PDF-")

    @staticmethod
    def _has_pdf_eof_marker(file_path: str, tail_bytes: int = 4096) -> bool:
        try:
            with open(file_path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                if size <= 0:
                    return False
                f.seek(max(0, size - tail_bytes), os.SEEK_SET)
                tail = f.read(tail_bytes)
            return b"%%EOF" in tail
        except Exception:
            return False

    @staticmethod
    def _extract_first_url_from_text(text: str) -> str | None:
        """Best-effort extraction of a download URL from JSON or HTML/text."""
        text = (text or "").strip()
        if not text:
            return None

        # JSON wrapper cases: {"url": "..."} / {"file_url": "..."} / {"download_url": "..."}
        if text[:1] in ("{", "["):
            try:
                data = json.loads(text)
            except Exception:
                data = None

            candidates: list[str] = []
            if isinstance(data, dict):
                for key in ("url", "file", "file_url", "download_url", "signed_url"):
                    val = data.get(key)
                    if isinstance(val, str) and val.strip():
                        candidates.append(val.strip())
            elif isinstance(data, list):
                for item in data:
                    if isinstance(item, str) and item.strip():
                        candidates.append(item.strip())
                    elif isinstance(item, dict):
                        for key in ("url", "file", "file_url", "download_url", "signed_url"):
                            val = item.get(key)
                            if isinstance(val, str) and val.strip():
                                candidates.append(val.strip())

            if candidates:
                # Prefer links that look like PDFs.
                for c in candidates:
                    if "pdf" in c.lower():
                        return c
                return candidates[0]

        # HTML/text wrapper case: find href="..." (avoid picking favicon/static assets).
        hrefs = re.findall(r'href=["\']([^"\']+)["\']', text, flags=re.IGNORECASE)
        if hrefs:
            filtered: list[str] = []
            for h in hrefs:
                hl = h.lower()
                if any(
                    hl.endswith(ext)
                    for ext in (
                        ".ico",
                        ".png",
                        ".jpg",
                        ".jpeg",
                        ".gif",
                        ".css",
                        ".js",
                        ".svg",
                        ".woff",
                        ".woff2",
                        ".ttf",
                    )
                ):
                    continue
                filtered.append(h)

            for h in filtered:
                hl = h.lower()
                if hl.endswith(".pdf") or "pdf" in hl or "/file" in hl or "download" in hl:
                    return h

            return filtered[0] if filtered else None

        # Raw URL in body
        urls = re.findall(r'(https?://[^\s"\']+)', text, flags=re.IGNORECASE)
        if urls:
            for u in urls:
                if "pdf" in u.lower():
                    return u
            return urls[0]

        return None

    def _download_to_tempfile(self, url: str, suffix: str, *, max_attempts: int = 3, accept: str | None = None) -> str:
        """Download a URL to a temp file using streaming + basic integrity checks.

        Notes:
        - Redirects are followed manually to preserve Authorization headers.
        - Content-Length is only validated when it is reliable (no compression/chunking).
        """

        last_exc: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
                    tmp_file_path = tmp_file.name

                # Follow redirects manually so Authorization header is preserved across http<->https.
                current_url = url
                redirect_hops = 0
                response = self._request_with_refresh(
                    "get",
                    current_url,
                    stream=True,
                    timeout=DEFAULT_TIMEOUT_S,
                    allow_redirects=False,
                    headers={"Accept": accept} if accept else None,
                )

                while response.is_redirect or response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("Location")
                    try:
                        response.close()
                    except Exception:
                        pass
                    if not location:
                        break
                    current_url = requests.compat.urljoin(current_url, location)
                    redirect_hops += 1
                    if redirect_hops > MAX_REDIRECT_HOPS:
                        raise ValueError(f"Too many redirects while downloading file (last={current_url}).")

                    response = self._request_with_refresh(
                        "get",
                        current_url,
                        stream=True,
                        timeout=DEFAULT_TIMEOUT_S,
                        allow_redirects=False,
                        headers={"Accept": accept} if accept else None,
                    )

                try:
                    content_encoding = (response.headers.get("Content-Encoding") or "").strip().lower()
                    transfer_encoding = (response.headers.get("Transfer-Encoding") or "").strip().lower()

                    expected_len = response.headers.get("Content-Length")
                    expected_len_int = None

                    # Content-Length is only reliable for uncompressed, non-chunked responses.
                    # If the server sends gzip/br compression, Requests yields decompressed bytes from iter_content,
                    # which can be larger than Content-Length.
                    length_is_reliable = (
                        (not content_encoding or content_encoding == "identity")
                        and ("chunked" not in transfer_encoding)
                    )

                    if length_is_reliable and expected_len and expected_len.isdigit():
                        expected_len_int = int(expected_len)
                    elif expected_len:
                        print(
                            "[BACKEND_CLIENT] NOTE: Skipping Content-Length validation due to "
                            f"Content-Encoding='{content_encoding or 'identity'}' Transfer-Encoding='{transfer_encoding or 'none'}'."
                        )

                    bytes_written = 0
                    with open(tmp_file_path, "wb") as f:
                        for chunk in response.iter_content(chunk_size=1024 * 1024):
                            if not chunk:
                                continue
                            f.write(chunk)
                            bytes_written += len(chunk)
                finally:
                    try:
                        response.close()
                    except Exception:
                        pass

                if expected_len_int is not None and bytes_written != expected_len_int:
                    raise ValueError(
                        f"Downloaded file size mismatch (expected {expected_len_int} bytes, got {bytes_written} bytes)."
                    )
                if bytes_written <= 0:
                    raise ValueError("Downloaded file is empty.")

                return tmp_file_path

            except Exception as exc:
                last_exc = exc
                try:
                    if "tmp_file_path" in locals() and tmp_file_path and os.path.exists(tmp_file_path):
                        os.unlink(tmp_file_path)
                except Exception:
                    pass

                if attempt < max_attempts:
                    sleep_s = 0.4 * attempt
                    print(f"[BACKEND_CLIENT] Download attempt {attempt} failed. Retrying in {sleep_s:.1f}s... ({exc})")
                    time.sleep(sleep_s)
                    continue
                break

        raise ValueError(f"Failed to download file after {max_attempts} attempts: {last_exc}")

    def _get(self, endpoint: str):
        """Helper function for authenticated GET requests with auto-refresh."""
        if not endpoint.startswith('/'):
            endpoint = f"/{endpoint}"
        url = f"{self.base_url}{endpoint}"
        response = self._request_with_refresh("get", url)
        return response.json()

    def validate_business_id(self, business_id: str) -> tuple[bool, str | None]:
        """Check if a business_id exists and is valid.
        
        Returns:
            (True, None) if valid
            (False, error_message) if invalid
        """
        try:
            self.get_business_details(business_id)
            return (True, None)
        except requests.HTTPError as exc:
            response = getattr(exc, "response", None)
            if response is not None:
                status = response.status_code
                try:
                    body = response.json()
                except Exception:
                    body = response.text
                
                # Check for "invalid choice" error (business doesn't exist)
                if status == 400:
                    if isinstance(body, dict):
                        business_errors = body.get("business", [])
                        if isinstance(business_errors, list) and any(
                            "select a valid choice" in str(e).lower() for e in business_errors
                        ):
                            return (False, f"Invalid business_id '{business_id}'. This business does not exist.")
                    if isinstance(body, str) and "select a valid choice" in body.lower():
                        return (False, f"Invalid business_id '{business_id}'. This business does not exist.")
                
                if status == 404:
                    return (False, f"Business with id '{business_id}' was not found.")
            
            # Other errors - treat as temporary/unknown
            return (False, f"Could not validate business_id '{business_id}'. Please try again.")
        except Exception as exc:
            return (False, f"Could not validate business_id '{business_id}': {exc}")

    def get_business_answers(self, business_id: str) -> dict:
        """Fetches all structured Q&A for a business."""
        print(f"[BACKEND_CLIENT] Fetching answers for business_id: {business_id}")
        return self._get(f"api/dashboard/knowledge/answers/?business={business_id}")

    def get_business_documents(self, business_id: str) -> dict:
        """Fetches the list of uploaded documents for a business."""
        print(f"[BACKEND_CLIENT] Fetching document list for business_id: {business_id}")
        return self._get(
            f"api/dashboard/knowledge/documents/?business={business_id}&status=ready"
        )

    def get_business_documents_metadata(self, business_id: str) -> dict:
        """Fetch the documents list for signature/checking.

        Uses the endpoint form requested by the integration:
            GET /api/dashboard/knowledge/documents?business={businessId}

        Note: This is intentionally lightweight and should not download files.
        """
        print(f"[BACKEND_CLIENT] Fetching document metadata for business_id: {business_id}")
        return self._get(f"api/dashboard/knowledge/documents?business={business_id}")

    def get_business_details(self, business_id: str | int) -> dict:
        """Fetch a business by id.

        Backend endpoint:
        - GET /api/dashboard/business/{id}/
        """
        print(f"[BACKEND_CLIENT] Fetching business details for business_id: {business_id}")
        return self._get(f"api/dashboard/business/{business_id}/")

    def download_and_read_file(self, file_url: str, file_type: str) -> str:
        """
        Downloads a file and extracts its text content using the correct loader
        based on the provided file_type metadata.
        """
        if file_url.startswith("http://") or file_url.startswith("https://"):
            full_url = file_url
        else:
            full_url = requests.compat.urljoin(self.base_url, file_url)
            
        print(f"[BACKEND_CLIENT] Downloading file from: {full_url}")

        file_suffix = f".{file_type.lower()}"

        # Stream download to avoid partial reads and enable integrity checks.
        tmp_file_path = self._download_to_tempfile(
            full_url,
            suffix=file_suffix,
            max_attempts=3,
            accept=PDF_ACCEPT_HEADER if file_type == "pdf" else None,
        )

        print(f"[BACKEND_CLIENT] File saved to temporary path: {tmp_file_path}")
        
        content = ""
        temp_files_to_cleanup = [tmp_file_path]
        try:
            print(f"[BACKEND_CLIENT] Using file type from metadata: '{file_type}'")
            
            if file_type == "pdf":
                # Basic PDF validation before handing to PyPDF (prevents cryptic PdfStreamError).
                with open(tmp_file_path, "rb") as f:
                    header_probe = f.read(2048)

                header_offset = self._find_pdf_header_offset(header_probe)

                # Some PDFs may contain a few leading bytes before the header.
                if header_offset > 0:
                    cleaned_path = tempfile.NamedTemporaryFile(delete=False, suffix=file_suffix).name
                    with open(cleaned_path, "wb") as out_f:
                        out_f.write(header_probe[header_offset:])
                        with open(tmp_file_path, "rb") as in_f:
                            in_f.seek(2048)
                            for chunk in iter(lambda: in_f.read(1024 * 1024), b""):
                                out_f.write(chunk)
                    tmp_file_path = cleaned_path
                    temp_files_to_cleanup.append(cleaned_path)
                    print("[BACKEND_CLIENT] NOTE: Stripped leading bytes before %PDF header.")

                if header_offset == -1:
                    # If the backend returns an HTML/JSON wrapper (login page, redirect page, etc.),
                    # try to extract the real download URL and fetch it.
                    try:
                        with open(temp_files_to_cleanup[0], "rb") as f:
                            raw_preview = f.read(200_000)
                        preview_text = raw_preview.decode("utf-8", errors="replace")
                    except Exception:
                        preview_text = ""

                    extracted_url = self._extract_first_url_from_text(preview_text)
                    if extracted_url:
                        if not (extracted_url.startswith("http://") or extracted_url.startswith("https://")):
                            extracted_url = requests.compat.urljoin(self.base_url, extracted_url)

                        print(f"[BACKEND_CLIENT] NOTE: Found a nested URL, retrying download from: {extracted_url}")
                        nested_path = self._download_to_tempfile(
                            extracted_url,
                            suffix=file_suffix,
                            max_attempts=3,
                            accept=PDF_ACCEPT_HEADER,
                        )
                        tmp_file_path = nested_path
                        temp_files_to_cleanup.append(nested_path)
                        with open(tmp_file_path, "rb") as f:
                            header_probe = f.read(2048)
                        header_offset = self._find_pdf_header_offset(header_probe)

                    if header_offset == -1:
                        raise ValueError(
                            "Downloaded content does not look like a PDF (missing %PDF header). "
                            "The file endpoint may be returning HTML/JSON (auth/redirect/error)."
                        )

                if not self._has_pdf_eof_marker(tmp_file_path):
                    raise ValueError(
                        "Downloaded PDF looks truncated (missing %%EOF marker). "
                        "This usually means a partial download or a corrupt PDF on the backend."
                    )

                try:
                    from pypdf import PdfReader  # type: ignore
                except Exception as exc:
                    raise ValueError(
                        "Missing PDF dependency. Install `pypdf` to parse PDFs."
                    ) from exc

                print("[BACKEND_CLIENT] Extracting PDF text via pypdf...")
                reader = PdfReader(tmp_file_path)
                parts: list[str] = []
                for page in reader.pages:
                    parts.append(page.extract_text() or "")
                content = "\n".join(parts).strip()

            elif file_type == "docx":
                try:
                    import docx2txt  # type: ignore
                except Exception:
                    print(
                        "[BACKEND_CLIENT] WARNING: docx2txt not installed; cannot parse DOCX. Skipping."
                    )
                    return ""

                print("[BACKEND_CLIENT] Extracting DOCX text via docx2txt...")
                content = (docx2txt.process(tmp_file_path) or "").strip()

            elif file_type == "txt":
                print("[BACKEND_CLIENT] Reading TXT...")
                with open(tmp_file_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            else:
                print(f"[BACKEND_CLIENT] WARNING: Unsupported file type '{file_type}' received from backend. Skipping.")
                return ""

        except ValueError:
            raise
        
        except Exception as exc:
            # Keep the message actionable for common PDF issues.
            if file_type == "pdf":
                raise ValueError(
                    f"Failed to parse PDF. The file may be corrupted or partially downloaded. ({exc})"
                ) from exc
            raise
        
        finally:
            for path in list(dict.fromkeys(locals().get("temp_files_to_cleanup", [tmp_file_path]))):
                try:
                    if path and os.path.exists(path):
                        os.unlink(path)
                        print(f"[BACKEND_CLIENT] Cleaned up temporary file: {path}")
                except Exception as e:
                    print(f"[BACKEND_CLIENT] Error cleaning up temp file: {e}")

        return content


if __name__ == "__main__":
    from dotenv import load_dotenv

    dotenv_path = os.path.join(os.path.dirname(__file__), '..', '.env')
    load_dotenv(dotenv_path=dotenv_path)

    base_url = os.getenv("BACKEND_API_URL")
    api_token = os.getenv("BACKEND_API_TOKEN")
    business_id = os.getenv("TEST_BUSINESS_ID", "26")

    if not base_url or not api_token:
        raise SystemExit("Env vars missing. Ensure BACKEND_API_URL and BACKEND_API_TOKEN are defined in .env.")

    client = BackendClient(base_url=base_url, api_token=api_token)

    print("=== Testing get_business_answers ===")
    try:
        answers_response = client.get_business_answers(business_id)
        print(f"Successfully fetched {len(answers_response.get('results', []))} answers.")
    except Exception as exc:
        print(f"Error in get_business_answers: {exc}")

    print("\n=== Testing get_business_documents ===")
    try:
        documents_response = client.get_business_documents(business_id)
        items = documents_response.get("results", [])
        print(f"Found {len(items)} documents.")

        if items:
            print("\n=== Testing download_and_read_file for the first valid document ===")
            processed_one_file = False
            for doc in items:
                if processed_one_file:
                    break
                
                file_url = doc.get("file_url")
                file_type = doc.get("file_type", "").lower()

                if not file_url:
                    print(f"Skipping document ID {doc.get('id')} due to missing file URL.")
                    continue
                
                if file_type not in ['pdf', 'docx', 'txt']:
                    print(f"Skipping unsupported file type: '{file_type}' for document ID: {doc.get('id')}")
                    continue

                print(f"\nTrying to process file: {file_url} (Type: {file_type})")
                try:
                    # --- THIS IS THE CORRECTED FUNCTION CALL ---
                    content = client.download_and_read_file(file_url=file_url, file_type=file_type)
                    
                    if content:
                        print("✅ Successfully downloaded and read file.")
                        print("--- File Content (first 300 chars) ---")
                        print(content[:300])
                        print("------------------------------------")
                        processed_one_file = True
                except Exception as e:
                    print(f"An error occurred while processing the file: {e}")
            
            if not processed_one_file:
                print("\nCould not successfully process any of the supported documents.")
        else:
            print("No documents found for this business.")
            
    except Exception as exc:
        print(f"Error in document processing workflow: {exc}")