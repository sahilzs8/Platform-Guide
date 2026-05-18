"""
API client for interacting with the FastAPI backend
"""
import httpx
from typing import Dict, Any, Optional, Tuple
import io
from streamlit_app.config import API_BASE_URL, API_TIMEOUT, DEFAULT_GROUP_NAME, DEFAULT_GROUP_LEVEL_NAME


class APIClient:
    """Client for making API requests to the backend"""

    def __init__(self, base_url: str = API_BASE_URL, timeout: int = API_TIMEOUT):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout

    def _backend_client(self, timeout: Optional[int] = None) -> httpx.AsyncClient:
        """
        Build an HTTP client for local backend calls.

        `trust_env=False` avoids proxy-driven absolute-form requests to localhost,
        which FastAPI treats as a missing route and returns 404.
        """
        return httpx.AsyncClient(timeout=timeout or self.timeout, trust_env=False)

    def _get_headers(self, user_context: Dict[str, str]) -> Dict[str, str]:
        """
        Build request headers with user context

        Args:
            user_context: Dictionary with user_id, project_id, group_id, group_level_id

        Returns:
            Dictionary of HTTP headers
        """
        return {
            "X-User-Id": user_context.get("user_id", ""),
            "X-Project-Id": user_context.get("project_id", ""),
            "X-Group-ID": user_context.get("group_id", ""),
            "User-Group-Level-Id": user_context.get("group_level_id", ""),
            "Content-Type": "application/json",
        }

    async def initiate_file_upload(
        self, filename: str, user_context: Dict[str, str]
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Initiate file upload and get presigned URL

        Args:
            filename: Name of the file to upload
            user_context: User context with credentials

        Returns:
            Tuple of (response_data, error_message)
        """
        try:
            headers = self._get_headers(user_context)
            payload = {
                "group_name": DEFAULT_GROUP_NAME,
                "group_level_name": DEFAULT_GROUP_LEVEL_NAME,
                "filename": filename,
            }

            async with self._backend_client() as client:
                response = await client.post(
                    f"{self.base_url}/api/v1/files/init-upload",
                    json=payload,
                    headers=headers,
                )

                if response.status_code == 200:
                    data = response.json()
                    return data, None
                else:
                    return None, f"Failed to initiate upload: {response.text}"

        except httpx.TimeoutException:
            return None, "Request timed out. Please try again."
        except Exception as e:
            return None, f"Error initiating file upload: {str(e)}"

    async def upload_to_s3(
        self, presigned_url: str, url_fields: Dict[str, str], file_data: bytes, filename: str = "file.csv"
    ) -> Tuple[bool, Optional[str]]:
        """
        Upload file to S3 using presigned URL

        Args:
            presigned_url: S3 presigned POST URL
            url_fields: Fields to include in the POST request
            file_data: File content as bytes
            filename: Name of the file being uploaded

        Returns:
            Tuple of (success, error_message)
        """
        try:
            # S3 presigned POST requires all fields to be sent as form data
            # Use the content-type mandated by the presigned policy to avoid 403 errors
            content_type = url_fields.get("Content-Type", "text/csv")
            files = {
                "file": (filename, file_data, content_type)
            }

            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    presigned_url,
                    data=url_fields,  # Send url_fields as form data
                    files=files       # Send file separately
                )

                if response.status_code in [200, 201, 204]:
                    return True, None
                else:
                    return False, f"S3 upload failed with status {response.status_code}: {response.text}"

        except httpx.TimeoutException:
            return False, "S3 upload timed out. Please try again."
        except Exception as e:
            return False, f"Error uploading to S3: {str(e)}"

    async def complete_file_upload(
        self, file_id: str, user_context: Dict[str, str]
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Complete file upload after S3 upload

        Args:
            file_id: File identifier
            user_context: User context with credentials

        Returns:
            Tuple of (response_data, error_message)
        """
        try:
            headers = self._get_headers(user_context)
            payload = {"file_id": file_id}

            async with self._backend_client() as client:
                response = await client.post(
                    f"{self.base_url}/api/v1/files/complete-upload",
                    json=payload,
                    headers=headers,
                )

                if response.status_code == 200:
                    data = response.json()
                    return data, None
                else:
                    return None, f"Failed to complete upload: {response.text}"

        except httpx.TimeoutException:
            return None, "Request timed out. Please try again."
        except Exception as e:
            return None, f"Error completing file upload: {str(e)}"

    async def send_chat_message(
        self, user_msg: str, user_context: Dict[str, str]
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Send chat message to User Buddy agent

        Args:
            user_msg: User message/instruction
            user_context: User context with credentials

        Returns:
            Tuple of (response_data, error_message)
        """
        try:
            headers = self._get_headers(user_context)
            # The API expects user_msg in the body, not as JSON
            # Based on the controller, it expects Body(..., description="User message...")

            async with self._backend_client() as client:
                response = await client.post(
                    f"{self.base_url}/api/v1/etl/master-agent",
                    json=user_msg,  # Send as JSON string directly
                    headers=headers,
                )

                if response.status_code == 200:
                    data = response.json()
                    return data, None
                else:
                    return None, f"Chat request failed: {response.text}"

        except httpx.TimeoutException:
            return None, "Request timed out. Please try again."
        except Exception as e:
            return None, f"Error sending chat message: {str(e)}"

    async def health_check(self) -> Tuple[bool, Optional[str]]:
        """
        Check if backend API is healthy

        Returns:
            Tuple of (is_healthy, error_message)
        """
        try:
            async with self._backend_client(timeout=10) as client:
                response = await client.get(f"{self.base_url}/ping")

                if response.status_code == 200:
                    return True, None
                else:
                    return False, f"Health check failed: {response.text}"

        except Exception as e:
            return False, f"Cannot connect to backend: {str(e)}"

    async def get_file_preview(
        self, file_id: str, user_context: Dict[str, str], max_rows: int = 50
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Get file preview data with best available file version.

        Args:
            file_id: File identifier
            user_context: User context with credentials
            max_rows: Maximum number of rows to return (default 50)

        Returns:
            Tuple of (preview_data, error_message)
            preview_data contains: columns, rows, total_rows, file_type, filename
        """
        try:
            headers = self._get_headers(user_context)

            async with self._backend_client() as client:
                response = await client.get(
                    f"{self.base_url}/api/v1/files/{file_id}/preview",
                    params={"max_rows": max_rows},
                    headers=headers,
                )

                if response.status_code == 200:
                    data = response.json()
                    if data.get("is_error"):
                        return None, data.get("message", "Unknown error")
                    return data.get("data"), None
                else:
                    return None, f"Failed to get file preview: {response.text}"

        except httpx.TimeoutException:
            return None, "Request timed out. Please try again."
        except Exception as e:
            return None, f"Error getting file preview: {str(e)}"

    async def download_file(
        self, file_id: str, user_context: Dict[str, str]
    ) -> Tuple[Optional[bytes], Optional[str]]:
        """
        Download the best available file version.

        Args:
            file_id: File identifier
            user_context: User context with credentials

        Returns:
            Tuple of (file_bytes, error_message)
        """
        try:
            headers = self._get_headers(user_context)
            # Remove Content-Type for download request
            headers.pop("Content-Type", None)

            async with self._backend_client() as client:
                response = await client.get(
                    f"{self.base_url}/api/v1/files/{file_id}/download",
                    headers=headers,
                )

                if response.status_code == 200:
                    return response.content, None
                else:
                    return None, f"Failed to download file: {response.text}"

        except httpx.TimeoutException:
            return None, "Download timed out. Please try again."
        except Exception as e:
            return None, f"Error downloading file: {str(e)}"

    async def download_recon_summary_by_project(
        self, project_id: str, user_context: Dict[str, str]
    ) -> Tuple[Optional[bytes], Optional[str]]:
        """
        Download reconciliation summary CSV file by project ID.

        Args:
            project_id: Project identifier
            user_context: User context with credentials

        Returns:
            Tuple of (file_bytes, error_message)
        """
        try:
            headers = self._get_headers(user_context)
            # Remove Content-Type for download request
            headers.pop("Content-Type", None)

            async with self._backend_client() as client:
                response = await client.get(
                    f"{self.base_url}/api/v1/recon/download-recon-summary-by-user-project",
                    params={"project_id": project_id},
                    headers=headers,
                )

                if response.status_code == 200:
                    return response.content, None
                else:
                    return None, f"Failed to download recon summary: {response.text}"

        except httpx.TimeoutException:
            return None, "Download timed out. Please try again."
        except Exception as e:
            return None, f"Error downloading recon summary: {str(e)}"

    async def download_recon_result_by_project(
        self, project_id: str, user_context: Dict[str, str]
    ) -> Tuple[Optional[bytes], Optional[str]]:
        """
        Download reconciliation result CSV file by project ID.

        Args:
            project_id: Project identifier
            user_context: User context with credentials

        Returns:
            Tuple of (file_bytes, error_message)
        """
        try:
            headers = self._get_headers(user_context)
            # Remove Content-Type for download request
            headers.pop("Content-Type", None)

            async with self._backend_client() as client:
                response = await client.get(
                    f"{self.base_url}/api/v1/recon/download-recon-result-by-user-project",
                    params={"project_id": project_id},
                    headers=headers,
                )

                if response.status_code == 200:
                    return response.content, None
                else:
                    return None, f"Failed to download recon result: {response.text}"

        except httpx.TimeoutException:
            return None, "Download timed out. Please try again."
        except Exception as e:
            return None, f"Error downloading recon result: {str(e)}"
    async def download_recon_report_by_project(
        self, project_id: str, user_context: Dict[str, str]
    ) -> Tuple[Optional[bytes], Optional[str]]:
        """
        Download reconciliation report markdown file by project ID.

        Args:
            project_id: Project identifier
            user_context: User context with credentials

        Returns:
            Tuple of (file_bytes, error_message)
        """
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            headers = self._get_headers(user_context)
            # Remove Content-Type for download request
            headers.pop("Content-Type", None)
            
            url = f"{self.base_url}/api/v1/recon/download-recon-report-by-user-project"
            logger.info(f"[DEBUG RECON API] Requesting: {url}")
            logger.info(f"[DEBUG RECON API] Params: project_id={project_id}")
            logger.info(f"[DEBUG RECON API] Headers (user_id): {headers.get('X-User-Id')}")

            async with self._backend_client() as client:
                response = await client.get(
                    url,
                    params={"project_id": project_id},
                    headers=headers,
                )
                
                logger.info(f"[DEBUG RECON API] Response status: {response.status_code}")

                if response.status_code == 200:
                    logger.info(f"[DEBUG RECON API] Success - content length: {len(response.content)}")
                    return response.content, None
                else:
                    error_msg = f"Failed to download recon report: {response.text}"
                    logger.warning(f"[DEBUG RECON API] Error response: {error_msg}")
                    return None, error_msg

        except httpx.TimeoutException:
            logger.error("[DEBUG RECON API] Request timed out")
            return None, "Download timed out. Please try again."
        except Exception as e:
            logger.error(f"[DEBUG RECON API] Exception: {str(e)}", exc_info=True)
            return None, f"Error downloading recon report: {str(e)}"
