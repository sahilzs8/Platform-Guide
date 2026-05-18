import boto3
from botocore.exceptions import ClientError
import os
import time
from typing import Optional, Dict, List, Any
from app.services.logging_service import get_logger
logger = get_logger(__name__)
class S3Service:
    """Service for handling Amazon S3 operations"""
    
    def __init__(self):
        """Initialize S3Service with AWS credentials and region configuration"""
        self.region = os.environ.get("AWS_REGION", "ap-south-1")
        self.default_bucket = os.environ.get("AWS_S3_BUCKET", "simplifin-stage")
        self.s3_client = boto3.client(
            "s3",
            aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY"),
            region_name=self.region,
        )
    
    def upload_file(self, file_path: str, s3_key: str) -> bool:
        """
        Upload a file to S3.
        """
        try:
            bucket = self.default_bucket
            self.s3_client.upload_file(file_path, self.default_bucket, s3_key)
            return True
        except ClientError as e:
            logger.error(f"Failed to upload file to S3 - bucket: {self.default_bucket}, key: {s3_key}: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error uploading file to S3 - bucket: {self.default_bucket}, key: {s3_key}: {e}")
            return False

    def upload_file_with_retry(
        self,
        file_path: str,
        s3_key: str,
        max_retries: int = 3,
        retry_delay_seconds: float = 1.0,
    ) -> bool:
        """
        Upload a file to S3 with retry.
        """
        attempts = max(1, max_retries)

        for attempt in range(1, attempts + 1):
            if self.upload_file(file_path=file_path, s3_key=s3_key):
                if attempt > 1:
                    logger.info(
                        f"S3 upload succeeded on attempt {attempt}/{attempts} - key: {s3_key}"
                    )
                return True

            if attempt < attempts:
                logger.warning(
                    f"S3 upload failed on attempt {attempt}/{attempts} - key: {s3_key}. "
                    f"Retrying in {retry_delay_seconds}s"
                )
                time.sleep(retry_delay_seconds)

        logger.error(
            f"S3 upload failed after {attempts} attempts - file: {file_path}, key: {s3_key}"
        )
        return False

    def generate_presigned_url(
        self, 
        key: str,
        expires_in: int = 900,  # 15 minutes (15 * 60 = 900 seconds)
        bucket: Optional[str] = None, 
        extra_fields: Optional[Dict[str, Any]] = None, 
        conditions: Optional[List[Any]] = None, 
        metadata: Optional[Dict[str, str]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Generate a presigned POST URL for S3 file upload.
        
        This method creates a presigned POST URL that allows clients to upload files
        directly to S3 without exposing AWS credentials. The URL includes all necessary
        authentication and policy information.
        
        Args:
            key (str): The S3 object key (path) for the file
            bucket (str, optional): The name of the S3 bucket where the file will be uploaded. 
                                  If not provided, uses the default bucket from AWS_S3_BUCKET environment variable
            expires_in (int, optional): URL expiration time in seconds. Defaults to 900 (15 minutes)
            extra_fields (Dict[str, Any], optional): Additional form fields to include in the POST request
            conditions (List[Any], optional): Policy conditions for the upload (e.g., content-type restrictions)
            metadata (Dict[str, str], optional): Custom metadata to attach to the uploaded object
        
        Returns:
            Optional[Dict[str, Any]]: A dictionary containing:
                - 'url': The POST URL endpoint for file upload
                - 'fields': Form fields required for the POST request
                Returns None if presigned URL generation fails
        
        Example:
            >>> s3_service = S3Service()
            >>> result = s3_service.generate_presigned_url(
            ...     key="uploads/file.jpg",
            ...     expires_in=1800,  # 30 minutes
            ...     bucket="my-bucket",  # Optional - uses default if not provided
            ...     extra_fields={"success_action_status": "201"},
            ...     conditions=[["starts-with", "$Content-Type", "image/"]],
            ...     metadata={"x-amz-meta-original-name": "photo.jpg"}
            ... )
            >>> if result:
            ...     upload_url = result['url']
            ...     form_fields = result['fields']
        
        Raises:
            ClientError: If AWS S3 service returns an error
        """
        try:
            # Use default bucket if none provided
            bucket = bucket or self.default_bucket
            
            # Ensure conditions is a list
            if conditions is None:
                conditions = []
            
            # Build the presigned post parameters
            post_params = {
                "Bucket": bucket,
                "Key": key,
                "Fields": extra_fields or {},
                "Conditions": conditions,
                "ExpiresIn": expires_in,
            }
            
            # Add metadata to form fields if provided
            if metadata:
                post_params["Fields"].update(metadata)
            
            # Generate the presigned POST URL
            response = self.s3_client.generate_presigned_post(**post_params)
            
            # Modify the URL to use the specific region endpoint
            response["url"] = f"https://{bucket}.s3.{self.region}.amazonaws.com"
            
            logger.info(
                f"Generated presigned POST for key: {key} in bucket: {bucket}, "
                f"expires in: {expires_in} seconds"
            )
            return response
            
        except ClientError as e:
            logger.error(f"Failed to generate presigned POST for key {key} in bucket {bucket}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error generating presigned POST for key {key}: {e}")
            return None

    def generate_presigned_download_url(self, key: str, expires_in: int = 3600, bucket: Optional[str] = None) -> Optional[str]:
        """
        Generate a presigned GET URL for downloading files from S3.
        
        This method creates a presigned GET URL that allows clients to download files
        directly from S3 without exposing AWS credentials.
        
        Args:
            key (str): The S3 object key (path) for the file to download
            expires_in (int, optional): URL expiration time in seconds. Defaults to 3600 (1 hour)
            bucket (str, optional): The name of the S3 bucket. If not provided, uses the default bucket
            
        Returns:
            Optional[str]: The presigned download URL, or None if generation fails
        
        Example:
            >>> s3_service = S3Service()
            >>> download_url = s3_service.generate_presigned_download_url(
            ...     key="recon_reports/job123/recon_result.csv",
            ...     expires_in=7200  # 2 hours
            ... )
        """
        try:
            # Use default bucket if none provided
            bucket = bucket or self.default_bucket
            
            # Generate presigned GET URL for downloading
            url = self.s3_client.generate_presigned_url(
                'get_object',
                Params={'Bucket': bucket, 'Key': key},
                ExpiresIn=expires_in
            )
            
            logger.info(
                f"Generated presigned download URL for key: {key} in bucket: {bucket}, "
                f"expires in: {expires_in} seconds"
            )
            return url
            
        except ClientError as e:
            logger.error(f"Failed to generate presigned download URL for key {key} in bucket {bucket}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error generating presigned download URL for key {key}: {e}")
            return None

    def download_object(self, s3_key: str, local_path: str, bucket: Optional[str] = None) -> bool:
        """
        Download an object from S3 to a local file path.
        
        This method downloads any S3 object (file, document, etc.) to the specified
        local path. It will create necessary parent directories automatically.
        
        Args:
            s3_key (str): The S3 object key (path) of the object to download
            local_path (str): The local file path where the object will be saved
            bucket (str, optional): The S3 bucket name. Uses default bucket if not provided
        
        Returns:
            bool: True if object was successfully downloaded, False if download failed
        
        Example:
            >>> s3_service = S3Service()
            >>> success = s3_service.download_object(
            ...     s3_key="uploads/document.pdf",
            ...     local_path="./tmp/uploads/document.pdf"
            ... )
            >>> if success:
            ...     print("Object downloaded successfully")
        
        Note:
            This method only handles the download operation. File existence checks
            should be performed by the caller if needed.
        """
        try:
            # Use default bucket if none provided
            bucket = bucket or self.default_bucket
            
            # Create parent directories if they don't exist
            os.makedirs(os.path.dirname(local_path), exist_ok=True)
            
            # Download the object from S3
            logger.info(f"Downloading S3 object: {s3_key} -> {local_path}")
            self.s3_client.download_file(bucket, s3_key, local_path)
            
            logger.info(
                f"Successfully downloaded object from S3 - bucket: {bucket}, "
                f"key: {s3_key}, saved to: {local_path}"
            )
            return True
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == 'NoSuchKey':
                logger.error(f"Object not found in S3 - bucket: {bucket}, key: {s3_key}")
            elif error_code == 'NoSuchBucket':
                logger.error(f"Bucket not found: {bucket}")
            else:
                logger.error(f"AWS error downloading object from S3 - bucket: {bucket}, key: {s3_key}: {e}")
            return False
            
        except FileNotFoundError as e:
            logger.error(f"Invalid local path or permission denied: {local_path} - {e}")
            return False
            
        except Exception as e:
            logger.error(f"Unexpected error downloading object from S3 - bucket: {bucket}, key: {s3_key}: {e}")
            return False

    def ensure_file_exists_locally(self, local_path: str, s3_key: str, bucket: Optional[str] = None) -> bool:
        """
        Ensure a file exists locally by downloading from S3 if it doesn't exist.
        
        This method combines file existence checking with conditional S3 download.
        It will only download from S3 if the file doesn't already exist locally.
        
        Args:
            local_path (str): The local file path where the file should exist
            s3_key (str): The S3 object key to download from if file doesn't exist locally
            bucket (str, optional): The S3 bucket name. Uses default bucket if not provided
            
        Returns:
            bool: True if file exists locally or was successfully downloaded, False otherwise
            
        Example:
            >>> s3_service = S3Service()
            >>> success = s3_service.ensure_file_exists_locally(
            ...     local_path="./tmp/uploads/document.pdf",
            ...     s3_key="uploads/document.pdf"
            ... )
            >>> if success:
            ...     # File is now guaranteed to exist locally
            ...     with open("./tmp/uploads/document.pdf", "rb") as f:
            ...         process_file(f)
        """
        # Check if file already exists locally
        if os.path.exists(local_path):
            logger.info(f"File already exists locally: {local_path}")
            return True
        
        # File doesn't exist locally, download from S3
        logger.info(f"File not found locally, downloading from S3: {s3_key} -> {local_path}")
        return self.download_object(s3_key=s3_key, local_path=local_path, bucket=bucket)

    def upload_content(self, content: str, s3_key: str, content_type: str = "text/plain", bucket: Optional[str] = None) -> bool:
        """
        Upload string content directly to S3 without creating a local file.

        Args:
            content: String content to upload
            s3_key: S3 object key (path)
            content_type: MIME type of the content. Defaults to "text/plain"
            bucket: Optional bucket name (uses default if not provided)

        Returns:
            bool: True if upload succeeded, False otherwise

        Example:
            >>> s3_service = S3Service()
            >>> code = "import pandas as pd\\ndf = pd.read_csv('data.csv')"
            >>> success = s3_service.upload_content(
            ...     content=code,
            ...     s3_key="beta_recon/config123/user456/proj789/recon_code.py",
            ...     content_type="text/x-python"
            ... )
        """
        try:
            bucket = bucket or self.default_bucket
            self.s3_client.put_object(
                Bucket=bucket,
                Key=s3_key,
                Body=content.encode('utf-8'),
                ContentType=content_type
            )
            logger.info(f"Uploaded content to S3 - bucket: {bucket}, key: {s3_key}")
            return True
        except ClientError as e:
            logger.error(f"Failed to upload content to S3 - bucket: {bucket}, key: {s3_key}: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error uploading content to S3 - bucket: {bucket}, key: {s3_key}: {e}")
            return False

    def download_content(self, s3_key: str, bucket: Optional[str] = None) -> Optional[str]:
        """
        Download content from S3 and return as string.

        Args:
            s3_key: S3 object key (path)
            bucket: Optional bucket name (uses default if not provided)

        Returns:
            String content if successful, None otherwise

        Example:
            >>> s3_service = S3Service()
            >>> code = s3_service.download_content(
            ...     s3_key="beta_recon/config123/user456/proj789/recon_code.py"
            ... )
            >>> if code:
            ...     exec(code)
        """
        try:
            bucket = bucket or self.default_bucket
            response = self.s3_client.get_object(Bucket=bucket, Key=s3_key)
            content = response['Body'].read().decode('utf-8')
            logger.info(f"Downloaded content from S3 - bucket: {bucket}, key: {s3_key}")
            return content
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == 'NoSuchKey':
                logger.error(f"Object not found in S3 - bucket: {bucket}, key: {s3_key}")
            else:
                logger.error(f"AWS error downloading content from S3 - bucket: {bucket}, key: {s3_key}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error downloading content from S3 - bucket: {bucket}, key: {s3_key}: {e}")
            return None
