from app.services.s3_service import S3Service
from app.repositories.files_respoitory import FilesRepository
from app.schemas.files import FileUploadCompletedResponse
from app.enums.files import FileStatus
from app.enums.configurations import ConfigurationType
from uuid import uuid4
import os
from app.core.database import transaction
from typing import Tuple, Optional, List, Dict, Any
from app.models import File
from app.agents.header_identifier.main import HeaderIdentifierRunner
from app.services.logging_service import get_logger
from app.agents.map_to_standard_file.main import DataProfilerRunner
from app.utils.pandas_utils import DataFrameReader
from app.services.configurations_service import ConfigurationsService   
from app.agents.derived_column_generator.main import DerivedColumnGeneratorRunner
from app.utils.excel_to_pyspark_converter import ExcelToPySparkConverter
from app.agents.join_key_identifier.main import JoinKeyIdentifierRunner
from app.enums.agent_responses import AgentResponseType
import json
from app.agents.schema_identifier.main import SchemaIdentifierRunner
from app.utils.file_reader import FileReader
from app.utils.file_utils import FileUtils

from app.schemas.configurations import DerivedColumnConfig
from app.schemas.files import BulkDetectSchemaResponse
from app.agents.header_identifier.tools.header_identification_tool import identify_header
import pandas as pd
import asyncio
from app.managers.file_manager.file_manager import FileManager
from app.managers.file_manager.file_manager_registry import FileManagerRegistry
# Import plugins to ensure they are registered - use a safer approach
try:
    # Just import the plugin module to trigger registration, but don't use the class directly
    import app.etl.extractor.plugins
except ImportError as e:
    # If ETL module fails to import, log warning but don't crash
    from app.services.logging_service import get_logger


logger = get_logger(__name__)

class FilesService:
    def __init__(self, files_repo: FilesRepository, s3_service: S3Service, header_identifier: HeaderIdentifierRunner, configurations_service):
        self.s3_service = s3_service
        self.files_repo = files_repo
        self.header_identifier = header_identifier
        self.configurations_service: ConfigurationsService = configurations_service
        self.data_profiler = DataProfilerRunner()
        self.excel_converter = ExcelToPySparkConverter()
        self.schema_identifier = SchemaIdentifierRunner()
        self.file_reader = FileReader()
        self.file_utils = FileUtils()
        # Initialize FileManager registry for efficient object management
        self.file_manager_registry = FileManagerRegistry()

    def _normalize_dataframe_headers(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Normalize DataFrame headers to lowercase with underscores and no special characters.
        
        Args:
            df: Input DataFrame
            
        Returns:
            DataFrame with normalized headers
        """
        if df.empty:
            return df
            
        logger.info(f"Original DataFrame columns: {list(df.columns)}")
        
        # Create header mapping for normalization
        header_mapping = {}
        for col in df.columns:
            if col and isinstance(col, str):
                # Convert to lowercase, replace spaces and special characters with underscores
                normalized_col = col.lower().replace(' ', '_').replace('-', '_')
                # Remove all special characters except underscores
                import re
                normalized_col = re.sub(r'[^a-z0-9_]', '', normalized_col)
                # Remove multiple consecutive underscores
                normalized_col = re.sub(r'_+', '_', normalized_col)
                # Remove leading/trailing underscores
                normalized_col = normalized_col.strip('_')
                
                if normalized_col and normalized_col != col:
                    header_mapping[col] = normalized_col
                    logger.info(f"Header mapping: '{col}' -> '{normalized_col}'")
        
        # Apply header normalization if any changes were made
        if header_mapping:
            df = df.rename(columns=header_mapping)
            logger.info(f"Headers normalized. New columns: {list(df.columns)}")
        else:
            logger.info("No header normalization needed - headers are already clean")
        
        return df


    @transaction
    async def initiate_file_upload(self, user_id, project_id, group_name, group_id, group_level_id, group_level_name, filename, db):
        """
        Initiate a file upload process:
        1. Generate a unique file ID and storage path
        2. Create database entry with upload_initiated status
        3. Generate S3 presigned POST URL for frontend upload
        4. Return upload session details
        """
        if not project_id:
            return None, "Project ID must be provided for file uploads"

        # Enforce maximum number of files allowed per user per project.
        existing_file_count = await self.files_repo.count(
            {
                "options": {
                    "where": {
                        "user_id": user_id,
                        "project_id": project_id,
                    }
                }
            },
            db=db,
        )

        MAX_FILES_PER_PROJECT = 20
        if existing_file_count >= MAX_FILES_PER_PROJECT:
            return None, f"Maximum number of files ({MAX_FILES_PER_PROJECT}) reached for this project"

        file_id = str(uuid4())
        extension = os.path.splitext(filename)[1].lower()
        
        # Generate S3 key path
        storage_key = f"ai_self_serv/{group_name}_{group_id}/{group_level_name}_{group_level_id}/{user_id}/{file_id}{extension}"

        # Create database entry with upload initiated status
        try:
            file_data = {
                "id": file_id,
                "user_id": user_id,
                "group_id": group_id,
                "project_id": project_id,
                "group_level_id": group_level_id,
                "original_filename": filename,
                "storage_path": storage_key,
                "status": FileStatus.UPLOAD_INITIATED.value
            }
            
            _ = await self.files_repo.create({"data": file_data}, db=db)
            
        except Exception as e:
            return None, f"Failed to create database entry: {str(e)}"

        # Generate S3 presigned upload URL
        s3_response = self._generate_s3_upload_url(storage_key, filename)
        
        if not s3_response:
            # Transaction will rollback automatically due to the exception
            raise Exception("Failed to generate S3 presigned POST URL")

        # Support both legacy keys (url/fields) and newer upload_url/upload_fields shapes.
        upload_url = s3_response.get("upload_url") or s3_response.get("url")
        upload_fields = (
            s3_response.get("upload_fields")
            or s3_response.get("fields")
            or {}
        )

        if not upload_url:
            raise Exception("S3 presigned POST response missing upload URL")
            
        return {
            "file_id": file_id,
            "upload_url": upload_url,
            "upload_fields": upload_fields
        }, None

    @transaction
    async def complete_file_upload(self, file_id: str, user_id: str, group_level_id: str, db) -> Tuple[Optional[FileUploadCompletedResponse], Optional[str]]:
        """
        Mark file upload as completed:
        1. Verify file exists and belongs to user and group level
        2. Update status to UPLOADED
        3. Return FileUploadCompletedResponse
        """
        logger.info(f"Completing file upload for file_id: {file_id}")
        try:
            # Find the file and verify it belongs to the user and group level
            file_record = await self.files_repo.find_file_by_id_scoped({
                "file_id": file_id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db=db)
            
            if not file_record:
                return None, "File not found"
            
            # Check if file is in the correct state for completion
            if file_record.status != FileStatus.UPLOAD_INITIATED.value:
                return None, f"File is not in upload_initiated state. Current status: {file_record.status}"
            
            # Update file status to completed  
            update_result = await self.files_repo.update({
                "data": {"status": FileStatus.UPLOADED.value},
                "options": {
                    "where": {
                        "id": file_id,
                        "user_id": user_id,
                        "group_level_id": group_level_id
                    }
                }
            }, db=db)
            
            if update_result == 0:
                return None, "Failed to update file status"
            # logger.info(f"File upload marked as completed for file_id: {file_id}")

            # Return FileUploadCompletedResponse
            response = FileUploadCompletedResponse(
                success=True,
                message="File upload completed successfully. Header identification complete.",
                file_id=file_id,
                status=FileStatus.UPLOADED.value
            )
            
            return response, None
            
        except Exception as e:
            raise e
            return None, f"Failed to complete file upload: {str(e)}"

    async def complete_file_upload_with_header_identification(self, file_id: str, user_id: str, group_level_id: str) -> Tuple[Optional[FileUploadCompletedResponse], Optional[str]]:
        """
        Complete file upload and trigger header identification as background job.
        """
        print(f"=== complete_file_upload_with_header_identification called for file_id: {file_id} ===")
        # Just call the original complete_file_upload which already has the background job
        result = await self.complete_file_upload(file_id, user_id, group_level_id)
        print(f"=== complete_file_upload returned: {result} ===")
        return result
    
    @transaction
    async def identify_headers(self, file_id: str, user_id: str, group_level_id: str, db):
        """
        Identify headers in an uploaded file using AI agents.
        
        This method:
        1. Validates file ownership and upload status
        2. Ensures file is available locally for processing
        3. Runs header identification using AI agents
        4. Returns identified headers as JSON
        
        Args:
            file_id (str): The unique file identifier
            user_id (str): The user ID who owns the file
            group_level_id (str): The group level ID for verification
            db: Database session
            
        Returns:
            dict: {'success': bool, 'headers': dict} or {'success': bool, 'error': str}
        """
        try:
            # Find and validate file record using helper method
            file_record, error = await self._find_file_by_id_internal(file_id, user_id, group_level_id, db)
            if error:
                return {'success': False, 'error': error}
            
            # Validate file status
            if file_record.status != FileStatus.UPLOADED.value:
                return {'success': False, 'error': f'File is not uploaded yet. Current status: {file_record.status}'}
            
            # Construct local file path and ensure file is available
            local_file_path = self.file_utils.get_local_file_path(file_record)
            
            # Ensure file exists locally (download from S3 if needed)
            if not self.s3_service.ensure_file_exists_locally(local_file_path, file_record.storage_path):
                return {'success': False, 'error': 'Failed to download file from S3'}
            
            # 1. USE THE TOOL - pass file path
            tool_output = identify_header(local_file_path)

            # 2. PASS THE OUTPUT TO THE AGENT
            # Generate unique user ID for session management
            unique_user_id = self.file_utils.generate_unique_user_id(str(user_id), file_id)

            # Prepare input_data dictionary with all required fields
            input_data = {
                **tool_output,  # Spread the tool output
                "file_path": local_file_path,
                "file_id": file_id
            }
            agent_runner_response = await self.header_identifier.identify_headers(input_data, unique_user_id)

            if not agent_runner_response:
                return {'success': False, 'error': "Failed to identify headers - no response from agent"}

            # Check the response type to determine how to handle it
            if agent_runner_response.agent_response_type == AgentResponseType.CHAT_RESULT:
                # Agent needs clarification - return the clarification message
                response = agent_runner_response.agent_response
                return {
                    "success": True,
                    "message": "Agent needs clarification",
                    "comment_to_user": response.comment_to_user,
                    "feedback": response.feedback
                }
            
            elif agent_runner_response.agent_response_type == AgentResponseType.TASK_RESULT:
                # Agent completed the task successfully
                response = agent_runner_response.agent_response
            
            print("Validated headers:", response)
            
            # Save successful header identification to configurations table
            # Save successful header identification using FileManager
            file_manager = await self.file_manager_registry.get_file_manager(user_id=user_id, file_id=file_id, db=db)
            if file_manager:
                _, save_error = await file_manager.save_file_read_config(
                    config_data=response.model_dump(mode='json'),
                    db=db
                )
                if save_error:
                    logger.error(f"Failed to save header configuration for file {file_id}: {save_error}")
                    return {'success': False, 'error': f"Failed to save configuration: {save_error}"}
            else:
                logger.error(f"Failed to get FileManager for file {file_id} to save header identification")
                return {'success': False, 'error': "Internal error: components not initialized"}
            
            # Update file status to HEADER_IDENTIFIED after successful configuration creation
            await self.files_repo.update({
                "data": {"status": FileStatus.HEADER_IDENTIFIED.value},
                "options": {
                    "where": {
                        "id": file_id,
                    }
                }
            }, db=db)
            
            return {'success': True, 'headers': response.model_dump(mode='json')}
            
        except Exception as e:
            logger.error(f"Error in identify_headers: {str(e)}")
            return {'success': False, 'error': f"Error in header identification: {str(e)}"}

    async def _find_file_by_id_internal(self, id: str, user_id: str, group_level_id: str, db) -> Tuple[Optional[File], Optional[str]]:
        """
        Internal helper method to find a file record by ID with user and group validation.
        Requires a database session to be passed.
        
        Args:
            id: The unique file identifier
            user_id: The user ID who owns the file
            group_level_id: The group level ID for verification
            db: Database session
            
        Returns:
            Tuple[Optional[File], Optional[str]]: (file_record, error_message)
        """
        try:
            file_record = await self.files_repo.find_file_by_id_scoped({
                "file_id": id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db=db)
            
            if not file_record:
                return None, "File not found"
            
            return file_record, None
            
        except Exception as e:
            return None, f"Error finding file: {str(e)}"

    @transaction
    async def find_file_by_id(self, id: str, user_id: str, group_level_id: str, db) -> Tuple[Optional[File], Optional[str]]:
        """
        Helper method to find a file record by ID with user and group validation.
        Uses transaction decorator to manage database session.
        
        Args:
            id: The unique file identifier
            user_id: The user ID who owns the file
            group_level_id: The group level ID for verification
            db: Database session (managed by transaction decorator)
            
        Returns:
            Tuple[Optional[File], Optional[str]]: (file_record, error_message)
        """
        return await self._find_file_by_id_internal(id, user_id, group_level_id, db)
    
    async def get_file_by_id(self, id: str, user_id: str, group_level_id: str) -> Tuple[Optional[File], Optional[str]]:
        """
        Public method to get a file by ID without requiring database session parameter.
        """
        return await self.find_file_by_id(id, user_id, group_level_id)
        
    @transaction
    async def update_header_identification(self, file_id: str, user_id: str, group_level_id: str, user_input: str, db=None):
        """
        Update header identification using Header Identifier Agent based on user feedback.
        Updates the file read configuration in the database with the new header information.
        
        Args:
            file_id (str): The unique file identifier
            user_id (str): The user ID who owns the file
            group_level_id (str): The group level ID for verification
            user_input (str): User feedback/instructions for header identification
            db: Database session
            
        Returns:
            Tuple[Optional[Dict], Optional[str]]: (updated_config, error_message)
        """
        try:
            # Find and validate file record to get local_file_path
            file_record, error = await self._find_file_by_id_internal(file_id, user_id, group_level_id, db)
            if error:
                logger.error(f"Error finding file: {error}")
                return None, error
            
            # # Validate file status - should be in header_identified state
            # if file_record.status != ConfigurationType.DATA_PROFILE_CONFIG.value:
            #     logger.error(f"File is not in data_profile_config state. Current status: {file_record.status}")
            #     return None, f"File is not in data_profile_config state. Current status: {file_record.status}"
            
            # Get local file path and ensure file is available locally
            local_file_path = self.file_utils.get_local_file_path(file_record)
            
            # Ensure file exists locally (download from S3 if needed)
            if not self.s3_service.ensure_file_exists_locally(local_file_path, file_record.storage_path):
                return None, "Failed to download file from S3"
            
            # Get the current header configuration using FileManager
            file_manager = await self.file_manager_registry.get_file_manager(user_id=user_id, file_id=file_id, db=db)
            if not file_manager:
                return None, "File manager not found"
                
            config_result = await file_manager.get_file_read_record(db)
            if config_result:
                current_config = config_result.config_data
                config_id = config_result.id
                logger.info(f"Found header config for file_id: {file_id}, config_id: {config_id}")
                logger.info(f"Current config data: {current_config}")
            else:
                logger.error(f"No header config found for file_id: {file_id}")
                return None, "No header configuration found for this file"
            
            # Prepare input data for agent with current config, user input, and file path
            input_data = {
                "current_file_read_configuration": current_config,
                "user_input": user_input,
                "file_path": local_file_path
            }
            logger.info(f"Prepared input_data for agent: {input_data}")

            # Call Header Identifier Agent to generate updated header config
            logger.info(f"Calling header_identifier.identify_headers with user_id: {user_id}")
            try:
                # Generate unique user ID for session management
                unique_user_id = self.file_utils.generate_unique_user_id(str(user_id), file_id)
                agent_runner_response = await self.header_identifier.identify_headers(input_data, unique_user_id)
                print("updated agent_runner_response", agent_runner_response)
                logger.info(f"Agent runner response received: {agent_runner_response}")
            except Exception as e:
                logger.error(f"Exception in header_identifier.identify_headers: {str(e)}")
                return None, f"Agent call failed: {str(e)}"
            
            if not agent_runner_response:
                logger.error("Failed to generate updated header identification - no response from agent")
                return None, "Failed to generate updated header identification - no response from agent"
            
            # Check the response type to determine how to handle it
            if agent_runner_response.agent_response_type == AgentResponseType.CHAT_RESULT:
                # Agent needs clarification - return the clarification message
                response = agent_runner_response.agent_response
                return {
                    "success": True,
                    "message": "Agent needs clarification",
                    "comment_to_user": response.comment_to_user,
                    "feedback": response.feedback
                }, None
            
            elif agent_runner_response.agent_response_type == AgentResponseType.TASK_RESULT:
                # Agent completed the task successfully
                agent_response = agent_runner_response.agent_response
                
                # Extract the header information from HeaderIdentificationResponse object
                try:
                    # Access the response attributes directly since it's a HeaderIdentificationRevResp object
                    file_read_configuration = agent_response.file_read_configuration
                    explanation = agent_response.feedback
                    comment_to_user = agent_response.comment_to_user
                    
                    # Create the updated config structure that includes the new file_read_configuration
                    updated_config = {
                        "file_read_configuration": file_read_configuration.model_dump(mode='json'),
                        "explanation": explanation,
                        "comment_to_user": comment_to_user
                    }
                    
                    logger.info(f"Extracted agent response - file_read_configuration and explanation")
                    
                except AttributeError as e:
                    logger.error(f"Failed to extract agent response attributes: {str(e)}")
                    return None, f"Invalid agent response format: {str(e)}"
            
            # Save the updated configuration using FileManager
            _, save_error = await file_manager.save_file_read_config(config_data=updated_config, db=db)
            
            if save_error:
                logger.error(f"Failed to update header configuration in database: {save_error}")
                return None, f"Failed to update header configuration: {save_error}"
            
            # Define the final response
            final_response = {
                "success": True,
                "message": "Header identification updated successfully",
                "file_id": file_id,
                "header_config": updated_config
            }
            
            # After updating header identification, read the file again using ETL module to return updated data
            try:
                # Get the updated file read configuration using FileManager
                file_read_config_data = await file_manager.get_file_read_config(db)
                if file_read_config_data:
                    from app.etl_engine import FileTableExtractor
                    local_path = local_file_path
                    extractor = FileTableExtractor(file_path=local_path, config=file_read_config_data['file_read_configuration'])
                    extracted_tables = extractor.extract_all_tables()
                    print("Extracted tables:", extracted_tables.keys())
                    df = pd.DataFrame(list(extracted_tables.values())[0])
                    



                    # Use ETL module to read the file with updated headers
                    # etl_result = await self.extract_data_using_etl(
                    #     file_record=file_record,
                    #     file_read_config=file_read_config.config_data
                    # )
                    
                    # if etl_result and etl_result.get('success'):
                    #     # Get the first 100 rows from the ETL result
                    #     df_data = etl_result.get('data', [])
                    #     if df_data:
                    #         # Convert to DataFrame format for consistency
                    #         import pandas as pd
                    #         df = pd.DataFrame(df_data)
                            
                    #         # Map columns to standardized names using map_to values from header configuration
                    #         header_mapping = {}
                    #         try:
                    #             # Get the file read configuration for column mapping
                    #             file_read_config = await self.get_file_read_configuration(file_record.id)
                    #             if file_read_config and file_read_config.config_data.get('file_read_configuration', {}).get('table_data'):
                    #                 table_data = file_read_config.config_data['file_read_configuration']['table_data'][0]
                    #                 for header_item in table_data.get('header', []):
                    #                     if 'name' in header_item and 'map_to' in header_item:
                    #                         header_mapping[header_item['name']] = header_item['map_to']
                    #         except Exception as e:
                    #             logger.warning(f"Could not get header configuration for column mapping: {e}")
                            
                    #         # Remove any UNNAMED_ columns before column mapping (case-insensitive)
                    #         if not df.empty:
                    #             unnamed_columns = [col for col in df.columns if str(col).lower().startswith('unnamed_')]
                    #             if unnamed_columns:
                    #                 logger.info(f"Removing UNNAMED_ columns from updated_file_data (case-insensitive): {unnamed_columns}")
                    #                 df = df.drop(columns=unnamed_columns)
                    #                 logger.info(f"Updated file data shape after removing UNNAMED_ columns: {df.shape}")
                            
                    #         # Rename DataFrame columns to use map_to values
                    #         if header_mapping:
                    #             df = df.rename(columns=header_mapping)
                    #             logger.info(f"Column mapping applied to updated_file_data: {header_mapping}")
                    #         else:
                    #             logger.info("No column mapping found for updated_file_data, using original column names")
                            
                            # Add the updated file data to the response
                    final_response.update({
                        "updated_file_data": {
                            "columns": list(df.columns),
                            "rows": df.head(100).to_dict('records'),
                            "total_rows": len(df),
                            "sample_size": min(len(df), 100)
                        }
                    })
                
            except Exception as e:
                logger.error(f"Error reading updated file data: {str(e)}")
                # Continue without file data - the header update was successful
            
            logger.info(f"Final response: {final_response}")
            return final_response, None
            
        except Exception as e:
            logger.error(f"Error updating header identification: {str(e)}")
            return None, f"Error updating header identification: {str(e)}"
    
    async def get_file_read_configuration(self, file_id: str):
        """
        Get the file read configuration for a file.
        
        Args:
            file_id (str): The unique file identifier
            
        Returns:
            Configuration object or None if not found
        """
        try:
            # Use the transaction-decorated method that manages its own database session
            config_result = await self.configurations_service.get_file_read_config(file_id)
            print("config_result", config_result)
            return config_result
        except Exception as e:
            logger.error(f"Error getting file read configuration: {str(e)}")
            return None
        
    @transaction
    async def profile_file_data(self, file_id: str, user_id: str, group_level_id: str, db):
        """
        Profile the data in a file using AI agents.
        
        This method:
        1. Validates file ownership and upload status
        2. Ensures file is available locally for processing
        3. Runs data profiling using AI agents      
        """
        try:
            file_record, error = await self._find_file_by_id_internal(file_id, user_id, group_level_id, db)
            if error:
                return None, error
            
            if file_record.status != FileStatus.SCHEMA_DETECTED.value:
                return None, f"File is not in schema_detected state. Current status: {file_record.status}"
            
            local_sampled_data_path = self.file_utils.get_local_sampled_data_path(file_record)
            
            # Ensure sampled data file exists locally (download from S3 if needed)
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path, file_record.sampled_data_path):
                return None, "Failed to download sampled data from S3"

            # Use the DataFrameReader utility instead of direct pandas
            reader = DataFrameReader()
            df = reader.read(local_sampled_data_path)
            df = df.head(30)
            
            # Convert JSONB metadata to dict format
            file_metadata = file_record.file_metadata if file_record.file_metadata else {}
        
            # Run data profiling with validation handled by the runner
            # Generate unique user ID for session management
            unique_user_id = self.file_utils.generate_unique_user_id(str(user_id), file_id)
            response = await self.data_profiler.profile_data(unique_user_id, df.to_dict(), file_metadata)
            
            if not response:
                return None, "Failed to profile data - no response from agent"
            
            # Save successful data profiling to configurations table
            # Save successful data profiling using FileManager
            file_manager = await self.file_manager_registry.get_file_manager(user_id=user_id, file_id=file_id, db=db)
            if file_manager:
                _, save_error = await file_manager.save_data_profile_config(
                    config_data=response.model_dump(),
                    db=db
                )
                if save_error:
                    logger.error(f"Failed to save data profile for file {file_id}: {save_error}")
                    return None, f"Failed to save data profile: {save_error}"
            else:
                logger.error(f"Failed to get FileManager for file {file_id} to save data profile")
                return None, "Internal error: components not initialized"
            
            await self.files_repo.update({
                "data": {"status": FileStatus.DATA_PROFILING_COMPLETED.value},
                "options": {
                    "where": {
                        "id": file_id,
                    }
                }
            }, db=db)
            
            return response, None
            
        except Exception as e:
            return None, f"Error profiling file data: {str(e)}"
        
        
    
    @transaction
    async def update_file_status(self, file_id: str, status: str, db):
        """
        Update the status of a file.
        """
        try: 
            # Convert string status to FileStatus enum if needed
            if isinstance(status, str):
                # Validate that the status string is a valid enum value
                valid_statuses = [e.value for e in FileStatus]
                if status not in valid_statuses:
                    return None, f"Invalid status: {status}. Must be one of: {valid_statuses}"
                status_value = status
            elif isinstance(status, FileStatus):
                status_value = status.value
            else:
                return None, f"Status must be string or FileStatus enum, got {type(status)}"
            
            await self.files_repo.update({
                "data": {"status": status_value},
                "options": {"where": {"id": file_id}}
            }, db=db)
            
            return {
                "file_id": file_id,
                "status": status_value
            }, None
        except Exception as e:
            return None, f"Error updating file status: {str(e)}"
    
    @transaction
    async def add_derived_column_to_transformation_config(self, file_id: str, user_id: str, group_level_id: str, user_input: str, db=None):
        """
        Generate a derived column for a file using AI agents and apply it incrementally to the sample data.
        
        Args:
            file_id: The file ID
            user_id: The user ID
            group_level_id: The group level ID
            user_input: User request for derivation
            db: Database session
            
        Returns:
            tuple: (column_config, error) where column_config is the generated derived column configuration
        """
        try:
            file_record, error = await self._find_file_by_id_internal(file_id, user_id, group_level_id, db)
            if error:
                return None, error
            
            if file_record.status not in [FileStatus.SCHEMA_DETECTED.value, FileStatus.DATA_PROFILING_COMPLETED.value]:
                return None, f"File is not in data_profiling_completed state. Current status: {file_record.status}"
            
            local_sampled_data_path = self.file_utils.get_local_sampled_data_path(file_record)
            
            # Ensure sampled data file exists locally (download from S3 if needed)
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path, file_record.sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            df_reader = DataFrameReader()
            df = df_reader.read(local_sampled_data_path)
            
            # Create a new derived column generator instance for this request

            derived_column_generator = DerivedColumnGeneratorRunner()
             # Generate unique user ID for session management
            unique_user_id = self.file_utils.generate_unique_user_id(str(user_id), file_id)
            
            agent_runner_response = await derived_column_generator.generate_derived_column(
                user_id=unique_user_id,
                user_input=user_input,
                sample_data=df.iloc[:7,].to_dict(orient="records"),
                file_id=file_id,
                state={
                    "file_id": file_id,
                    "user_id": user_id
                }
            )
            
            if not agent_runner_response:
                return None, "Failed to generate derived column - no response from agent"

            # Check the response type to determine how to handle it
            if agent_runner_response.agent_response_type == AgentResponseType.CHAT_RESULT:
                # Agent needs clarification - return the clarification message
                response = agent_runner_response.agent_response
                return {
                    "success": True,
                    "message": "Agent needs clarification",
                    "question_to_user": response.question_to_user,
                    "feedback": response.feedback
                }, None

            elif agent_runner_response.agent_response_type == AgentResponseType.TASK_RESULT:
                # Agent completed the task successfully
                response = agent_runner_response.agent_response

            # Validate that we have a valid sql_query before proceeding (new SQL-based format)
            if not response.sql_query:
                return None, "Agent generated invalid configuration - missing sql_query"

            # Create SQL config for the new SQL-based transformation
            sql_config = {
                "sql_query": response.sql_query,
                "column_name": response.column_name,
                "column_type": response.column_type
            }

            # Apply the derived column SQL transformation incrementally to the sample data
            success, error = await self.apply_sql_transformation(file_record, sql_config, db)
            if success:
                # Add the derived column SQL configuration to the transformation config
                # Add the derived column SQL configuration using FileManager
                file_manager = await self.file_manager_registry.get_file_manager(user_id=user_id, file_id=file_id, db=db)
                if file_manager:
                    _, save_error = await file_manager.add_derived_column_sql_config(
                        sql_config=sql_config,
                        db=db
                    )
                    if save_error:
                        logger.error(f"Failed to save derived column SQL for file {file_id}: {save_error}")
                        return None, f"Failed to save transformation: {save_error}"
                else:
                    logger.error(f"Failed to get FileManager for file {file_id} to add derived column SQL")
                    return None, "Internal error: components not initialized"
                logger.info(f"Updated transformation config with SQL for file {file_id}")
                return response, None
            else:
                logger.warning(f"Failed to apply incremental SQL transformation: {error}")
                return None, "Error in computing derived column, config not updated"
                
            
        except Exception as e:
            return None, f"Error generating derived column: {str(e)}"
        
    @transaction
    async def add_excel_formula_derived_column(
        self, 
        file_id: str, 
        user_id: str, 
        group_level_id: str, 
        column_names: List[str], 
        excel_formula: str, 
        target_column_name: str, 
        db
    ):
        """
        Convert an Excel formula to a derived column and add it to the transformation config.
        
        Args:
            file_id: The file ID this configuration belongs to
            user_id: The user ID who owns the file
            group_level_id: The group level ID for verification
            column_names: List of column names in the DataFrame
            excel_formula: Excel formula to convert (e.g., "=LEFT(A1,3)")
            target_column_name: Name for the new derived column
            db: Database session
        """
        try:
            file_record, error = await self._find_file_by_id_internal(file_id, user_id, group_level_id, db)
            if error:
                return None, error
            
            print("file_record", file_record)
            
            if file_record.status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_record.status}"
            
            # Convert Excel formula to PySpark expression
            derived_column_config = self.excel_converter.convert_excel_formula_to_pyspark(
                excel_formula=excel_formula,
                column_names=column_names,
                target_column_name=target_column_name
            )
            
            
            # Apply the derived column transformation incrementally to the sample data
            success, error = await self.apply_transformation(file_record, derived_column_config, db)
            if success:
                # Add the derived column configuration to the transformation config                
                # Add the derived column configuration using FileManager
                file_manager = await self.file_manager_registry.get_file_manager(user_id=user_id, file_id=file_id, db=db)
                if file_manager:
                    _, save_error = await file_manager.add_derived_column_config(
                        column_config=derived_column_config,
                        db=db
                    )
                    if save_error:
                        logger.error(f"Failed to save derived column config for file {file_id}: {save_error}")
                        return None, f"Failed to save transformation: {save_error}"
                else:
                    logger.error(f"Failed to get FileManager for file {file_id} to add derived column")
                    return None, "Internal error: components not initialized"
                return derived_column_config, None
            else:
                logger.warning(f"Failed to apply incremental transformation: {error}")
                return None, "Error in computing derived column, config not updated"
                # Continue anyway since configuration was saved - user can still see the column in conf

        except ValueError as ve:
            return None, f"Excel formula conversion error: {str(ve)}"
        except Exception as e:
            return None, f"Error adding Excel formula derived column: {str(e)}"


        
    @transaction
    async def identify_join_keys(self, file_id_1: str, file_id_2: str, user_id: str, group_level_id: str, db):
        """
        Identify join keys between two dataframes.
        """
        try:
            file_records, error = await self.find_files_by_ids([file_id_1, file_id_2], user_id, group_level_id, db)
            print("file_records", file_records)
            if error:
                return None, error
            
            if not file_records:
                return None, "No files found with the provided IDs"
            
            if len(file_records) != 2:
                return None, f"Expected 2 files, but found {len(file_records)} files"
            
            if file_records[0].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[0].status}"
            
            if file_records[1].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[1].status}"
            
            local_sampled_data_path_1 = self.file_utils.get_local_sampled_data_path(file_records[0])
            local_sampled_data_path_2 = self.file_utils.get_local_sampled_data_path(file_records[1])
            sample_data_metadata_1 = file_records[0].metadata
            sample_data_metadata_2 = file_records[1].metadata

            # Ensure sampled data file exists locally (download from S3 if needed)
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_1, file_records[0].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_2, file_records[1].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            df_reader = DataFrameReader()
            df_1 = df_reader.read(local_sampled_data_path_1)
            df_2 = df_reader.read(local_sampled_data_path_2)
            
            input_data = {
                "dataframe1_sample": df_1.to_dict(),
                "dataframe1_metadata": sample_data_metadata_1,
                "dataframe2_sample": df_2.to_dict(),
                "dataframe2_metadata": sample_data_metadata_2
            }
            
            # Generate unique user ID for session management
            unique_user_id = self.file_utils.generate_unique_user_id_for_join_keys(str(user_id), file_id_1, file_id_2)
            response = await self.join_key_identifier.identify_join_keys(unique_user_id, input_data)

            print("response", response) 
            
            if not response:
                return None, "Failed to identify join keys - no response from agent"
            
            return response, None
        except Exception as e:
            return None, f"Error identifying join keys: {str(e)}"
        
    async def find_files_by_ids(
        self,
        file_ids: List[str],
        user_id: str,
        group_level_id: str,
        db,
        project_id: Optional[str] = None,
    ):
        """
        Find files by IDs scoped to user/group and optionally project.
        """
        try:
            where_clause = {
                "id": {"in": file_ids},
                "user_id": user_id,
                "group_level_id": group_level_id,
            }
            if project_id:
                where_clause["project_id"] = project_id

            result = await self.files_repo.find_all({
                "options": {
                    "where": where_clause
                }
            }, db=db) 
            
            if isinstance(result, list):
                return result, None
            else:
                return None, f"Unexpected return type from repository: {type(result)}"
                
        except Exception as e:
            print(f"Exception in find_files_by_ids: {str(e)}")
            return None, f"Error finding files: {str(e)}"
        
    
    @transaction
    async def detect_schema(self, file_id: str, user_id: str, group_level_id: str, db):
        """
        Identify the schema of a file using AI agents and apply transformations.
        """
        logger.info(f"Detecting schema for file_id: {file_id}")
        try:
            file_record, error = await self._find_file_by_id_internal(file_id, user_id, group_level_id, db)
            if error:
                return None, error
            
            if file_record.status != FileStatus.HEADER_IDENTIFIED.value:
                return None, f"File is not in header_identified state. Current status: {file_record.status}"
            
            local_file_path = self.file_utils.get_local_file_path(file_record)
            if not self.s3_service.ensure_file_exists_locally(local_file_path, file_record.storage_path):
                return None, "Failed to download sampled data from S3"

            file_manager = await self.file_manager_registry.get_file_manager(
                user_id=user_id,
                file_id=file_id,
                db=db,
            )
            if not file_manager:
                logger.error(f"Failed to get FileManager for file {file_id} to detect schema")
                return None, "Internal error: components not initialized"

            file_read_config = await self.configurations_service._get_file_read_config_internal(file_id, db)
            if not file_read_config:
                return None, "File read config not found"

            df, error = await file_manager.read_file_with_config(file_read_config.config_data, db)
            if error:
                return None, f"Failed to read file using FileManager: {error}"

            if df is None or df.empty:
                return None, "No data returned from FileManager"

            # Run schema identification to get transformation configuration
            # Generate unique user ID for session management
            unique_user_id = self.file_utils.generate_unique_user_id(str(user_id), file_id)

            # 1. USE THE SECURE TOOL - validates access and reads file
            from app.agents.schema_identifier.tools.schema_identification_tool import identify_schema_secure
            tool_output_list = await identify_schema_secure(file_id, user_id)
            tool_output = {"columns": tool_output_list}

            # 2. PASS THE OUTPUT TO THE AGENT
            response = await self.schema_identifier.identify_schema(unique_user_id, tool_output)
            if not response:
                return None, "Failed to identify schema - no response from agent"

            _, materialize_error = await file_manager.materialize_schema_artifacts(
                schema_response=response.model_dump(),
                db=db,
            )
            if materialize_error:
                logger.error(f"Failed to materialize schema artifacts for file {file_id}: {materialize_error}")
                return None, materialize_error

            return response, None
            
        except Exception as e:
            return None, f"Error identifying schema: {str(e)}"
    
    async def bulk_detect_schema(self, file_ids: List[str], user_id: str, group_level_id: str):
        """
        Enqueue schema detection background tasks for multiple files.
        
        This method processes multiple files and enqueues schema detection tasks for each one.
        It handles errors gracefully and continues processing even if some files fail.
        
        Performance Optimizations:
        - Uses bulk file retrieval instead of individual database calls
        - Creates an in-memory map for efficient file record lookups
        - Reduces database round trips from N to 1 for file validation
        
        Requirements:
        - All files must exist and belong to the user and group level
        - All files must be in 'header_identified' status
        - Files in other statuses will be marked as failed with appropriate error messages
        
        Args:
            file_ids: List of file IDs to process
            user_id: User ID requesting the operation
            group_level_id: Group level ID for the user
            
        Returns:
            Tuple containing:
            - BulkDetectSchemaResponse object with results
            - None if successful, error message if failed
        """
        try:
            successful_file_ids = []
            failed_file_ids = []
            errors = []
            
            # Bulk retrieve all files to check existence and status
            try:
                file_records = await self.files_repo.find_files_bulk_scoped({
                    "file_ids": file_ids,
                    "user_id": user_id,
                    "group_level_id": group_level_id
                })
                
                # Create a map of file_id to file_record for quick lookup
                file_map = {file_record.id: file_record for file_record in file_records}
                
                # Process each file ID
                for file_id in file_ids:
                    try:
                        # Check if file exists
                        if file_id not in file_map:
                            failed_file_ids.append(file_id)
                            error_msg = f"File not found: {file_id}"
                            errors.append(error_msg)
                            logger.warning(f"File not found for schema detection: {file_id}")
                            continue
                        
                        file_record = file_map[file_id]
                        
                        # Check if file is in header_identified status
                        if file_record.status != FileStatus.HEADER_IDENTIFIED.value:
                            failed_file_ids.append(file_id)
                            error_msg = f"File {file_id} is not in header_identified state. Current status: {file_record.status}"
                            errors.append(error_msg)
                            logger.warning(f"File {file_id} has incorrect status for schema detection: {file_record.status}")
                            continue

                        # Call schema detection directly (no background task)
                        # Note: This is now synchronous, so bulk operations will take longer
                        # but memory storage task will still run in background
                        try:
                            from app.core.database import transaction_context
                            async with transaction_context() as schema_db:
                                schema_result, error = await self.detect_schema(file_id, user_id, group_level_id, schema_db)
                                if error:
                                    failed_file_ids.append(file_id)
                                    error_msg = f"Schema detection failed for file {file_id}: {error}"
                                    errors.append(error_msg)
                                    logger.error(error_msg)
                                else:
                                    successful_file_ids.append(file_id)
                                    logger.info(f"Schema detection completed for file {file_id}")
                        except Exception as e:
                            failed_file_ids.append(file_id)
                            error_msg = f"Schema detection failed for file {file_id}: {str(e)}"
                            errors.append(error_msg)
                            logger.error(error_msg)
                        
                    except Exception as e:
                        failed_file_ids.append(file_id)
                        error_msg = f"Failed to process schema detection for file {file_id}: {str(e)}"
                        errors.append(error_msg)
                        logger.error(error_msg)
                        
            except Exception as e:
                # If bulk retrieval fails, mark all files as failed
                logger.error(f"Failed to retrieve files for bulk schema detection: {str(e)}")
                for file_id in file_ids:
                    failed_file_ids.append(file_id)
                    errors.append(f"Failed to retrieve file {file_id}: {str(e)}")
                
                response_data = BulkDetectSchemaResponse(
                    total_files=len(file_ids),
                    successful_files=0,
                    failed_files=len(file_ids),
                    successful_file_ids=[],
                    failed_file_ids=file_ids,
                    errors=errors
                )
                
                return response_data, None
            
            # Prepare response
            response_data = BulkDetectSchemaResponse(
                total_files=len(file_ids),
                successful_files=len(successful_file_ids),
                failed_files=len(failed_file_ids),
                successful_file_ids=successful_file_ids,
                failed_file_ids=failed_file_ids,
                errors=errors
            )
            
            return response_data, None
            
        except Exception as e:
            logger.error(f"Error in bulk schema detection for user {user_id}: {str(e)}")
            return None, f"Failed to process bulk schema detection request: {str(e)}"
        
        
    def _generate_s3_upload_url(self, key: str, filename: str):
        """Generate S3 presigned POST URL for file upload"""
        extension = os.path.splitext(filename)[1].lower()

        # Default to CSV uploads but fall back to plain text when relevant
        content_type = "text/csv"
        content_type_starts_with = "text/"
        if extension == '.txt':
            content_type = "text/plain"
            content_type_starts_with = "text/plain"
        elif 'csv' in extension:
            content_type = "text/csv"

        extra_fields = {
            "success_action_status": "201",
            "Content-Type": content_type,
        }

        metadata = {
            "x-amz-meta-original-filename": filename,
            "x-amz-meta-bucket_name": self.s3_service.default_bucket
        }
        
        conditions = [
            ["starts-with", "$Content-Type", content_type_starts_with],
            {"success_action_status": "201"},
            {"x-amz-meta-original-filename": filename},
            {"x-amz-meta-bucket_name": self.s3_service.default_bucket}
        ]
        
        return self.s3_service.generate_presigned_url(
            key, 
            extra_fields=extra_fields,
            conditions=conditions,
            metadata=metadata
        )
        
    def sync_identify_headers_for_celery(self, file_id: str, user_id: str, group_level_id: str) -> dict:
        """
        Synchronous method to identify headers for Celery tasks.
        Uses synchronous database operations to avoid async event loop conflicts.
        
        Returns:
            dict: {'success': bool, 'headers': dict} or {'success': bool, 'error': str}
        """
        try:
            # Use synchronous database connection
            from sqlalchemy import create_engine
            engine = create_engine(get_postgres_url())
            Session = sessionmaker(bind=engine)
            
            with Session() as session:
                # Find file record synchronously
                from app.models.file import File
                file_record = session.query(File).filter(
                    File.id == file_id,
                    File.user_id == user_id,
                    File.group_level_id == group_level_id
                ).first()
                
                if not file_record:
                    return {'success': False, 'error': 'File not found'}
                
                if file_record.status != FileStatus.UPLOADED.value:
                    return {'success': False, 'error': f'File is not uploaded yet. Current status: {file_record.status}'}
                
                # Construct local file path and ensure file is available
                local_file_path = self.file_utils.get_local_file_path(file_record)
                
                # Ensure file exists locally (download from S3 if needed)
                if not self.s3_service.ensure_file_exists_locally(local_file_path, file_record.storage_path):
                    return {'success': False, 'error': 'Failed to download file from S3'}
                
                # 1. USE THE TOOL - pass file path
                from app.agents.header_identifier.tools.header_identification_tool import identify_header
                tool_output = identify_header(local_file_path)
                print("tool_output for header",tool_output)
                
                # 2. PASS THE OUTPUT TO THE AGENT
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    # Generate unique user ID for session management
                    unique_user_id = self.file_utils.generate_unique_user_id(str(user_id), file_id)

                    # Prepare input_data dictionary with all required fields
                    input_data = {
                        **tool_output,  # Spread the tool output
                        "file_path": local_file_path
                    }
                    response = loop.run_until_complete(
                        self.header_identifier.identify_headers(input_data, unique_user_id)
                    )
                finally:
                    loop.close()
                
                if not response:
                    return {'success': False, 'error': 'Failed to identify headers - no response from agent'}
                
                # Check if the agent couldn't understand the request
                if hasattr(response, 'file_read_configuration') and response.file_read_configuration is None:
                    # Agent couldn't understand the request, return clarification message
                    return {
                        'success': False, 
                        'error': 'clarification_needed',
                        'message': response.comment_to_user if response.comment_to_user else "Agent needs clarification",
                        'feedback': getattr(response, 'explanation', None)
                    }
                
                # Save configuration synchronously
                from app.models.configuration import Configuration
                from uuid import uuid4
                config_entry = Configuration(
                    id=str(uuid4()),
                    file_id=file_id,
                    config_type=ConfigurationType.FILE_READ_CONFIG.value,
                    config_data=response.model_dump(mode='json')
                )
                session.add(config_entry)
                
                # Update file status
                file_record.status = FileStatus.HEADER_IDENTIFIED.value
                session.commit()  
                
                return {'success': True, 'headers': response.model_dump(mode='json')}
                
        except Exception as e:
            logger.error(f"Error in sync_identify_headers_for_celery: {str(e)}")
            return {'success': False, 'error': str(e)}
        

    @transaction   
    async def get_sample_file_data(self, file_id: str, user_id: str, user_group_level_id: str, columns: List[str], db) -> dict:
        """
        Get the status and data of a file.
        """
        try:
            file_record = await self.files_repo.find_file_by_id_scoped({
                "file_id": file_id,
                "user_id": user_id,
                "group_level_id": user_group_level_id
            }, db=db)
            
            if not file_record:
                return {'success': False, 'error': 'File not found'}
            
            response_data = {
                "file_id": file_id,
                "status": file_record.status,
                "filename": file_record.original_filename
            }
            
            if file_record.status == FileStatus.DATA_PROFILING_COMPLETED.value:
                try:
                    # Use FileManager to get sample data
                    sample_data, error = await self.get_sample_data(file_record, columns, max_rows=30, db=db)
                    if error:
                        response_data.update({
                            "data_ready": False,
                            "error": f"Failed to read sample data: {error}"
                        })
                    else:
                        # Handle metadata safely - convert to dict if it exists and is serializable
                        metadata = {}
                        if hasattr(file_record, 'file_metadata') and file_record.file_metadata:
                            metadata = file_record.file_metadata if isinstance(file_record.file_metadata, dict) else {}
                        
                        response_data.update({
                            "data_ready": True,
                            "csv_data": sample_data,
                            "metadata": metadata
                        })
                    
                except Exception as e:
                    logger.error(f"Error reading sample data for file {file_id}: {str(e)}")
                    response_data.update({
                        "data_ready": False,
                        "error": f"Failed to read sample data: {str(e)}"
                    })
            else:
                # File is still being processed
                response_data.update({
                    "data_ready": False,
                    "message": f"File is being processed. Current status: {file_record.status}",
                    "processing_status": {
                        "uploaded": file_record.status in [FileStatus.UPLOADED.value, FileStatus.HEADER_IDENTIFIED.value, FileStatus.SCHEMA_DETECTED.value],
                        "headers_identified": file_record.status in [FileStatus.HEADER_IDENTIFIED.value, FileStatus.SCHEMA_DETECTED.value],
                        "schema_detected": file_record.status == FileStatus.SCHEMA_DETECTED.value
                    }
                })
            
            return response_data
            
        except Exception as e:
            logger.error(f"Error in get_sample_file_data: {str(e)}")
            return {'success': False, 'error': str(e)}


    
    # === FILE MANAGER INTEGRATION METHODS ===
    
    async def read_file_with_config(self, file_record: File, file_read_config: dict, db) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
        """
        Read file using FileManager's FileTableExtractor approach.
        
        Args:
            file_record: File record from database
            file_read_config: File read configuration containing table extraction rules
            db: Database session for registry operations
            
        Returns:
            Tuple[Optional[pd.DataFrame], Optional[str]]: (DataFrame, error_message)
        """
        try:
            # Use registry to get or create FileManager instance
            # Note: get_file_manager requires (user_id, file_id) parameters
            file_manager = await self.file_manager_registry.get_file_manager(
                user_id=str(file_record.user_id),  # Pass user_id as first parameter
                file_id=str(file_record.id),       # Pass file_id as second parameter
                create_if_not_exists=True,
                db=db
            )
            
            if not file_manager:
                raise Exception(f"Failed to get or create FileManager for file_id: {file_record.id}")
            
            return await file_manager.read_file_with_config(file_read_config, db)
        except Exception as e:
            logger.error(f"Failed to read file with config using FileManager: {e}")
            return None, f"Failed to read file: {str(e)}"
    
    
    async def apply_transformation(self, file_record: File, derived_column_config: DerivedColumnConfig, db) -> Tuple[bool, Optional[str]]:
        """
        Apply a derived column transformation using FileManager.
        
        Args:
            file_record: File record from database
            derived_column_config: The new derived column configuration to apply
            db: Database session for registry operations
            
        Returns:
            Tuple[bool, Optional[str]]: (success, error_message)
        """
        try:
            # Use registry to get or create FileManager instance
            file_manager = await self.file_manager_registry.get_file_manager(
                user_id=str(file_record.user_id),  # Pass user_id as first parameter
                file_id=str(file_record.id),       # Pass file_id as second parameter
                create_if_not_exists=True,
                db=db
            )
            
            if not file_manager:
                raise Exception(f"Failed to get or create FileManager for file_id: {file_record.id}")
            print("derived column config:", derived_column_config)
            return await file_manager.apply_transformation_sample(derived_column_config, db)
        except Exception as e:
            logger.error(f"Failed to apply transformation using FileManager: {e}")
            return False, f"Failed to apply transformation: {str(e)}"

    async def apply_sql_transformation(self, file_record: File, sql_config: dict, db) -> Tuple[bool, Optional[str]]:
        """
        Apply a SQL-based derived column transformation using FileManager.

        Args:
            file_record: File record from database
            sql_config: Dictionary with sql_query, column_name, column_type
            db: Database session for registry operations

        Returns:
            Tuple[bool, Optional[str]]: (success, error_message)
        """
        try:
            # Use registry to get or create FileManager instance
            file_manager = await self.file_manager_registry.get_file_manager(
                user_id=str(file_record.user_id),
                file_id=str(file_record.id),
                create_if_not_exists=True,
                db=db
            )

            if not file_manager:
                raise Exception(f"Failed to get or create FileManager for file_id: {file_record.id}")

            logger.info(f"Applying SQL transformation: {sql_config}")
            return await file_manager.apply_sql_transformation(sql_config, db)
        except Exception as e:
            logger.error(f"Failed to apply SQL transformation using FileManager: {e}")
            return False, f"Failed to apply SQL transformation: {str(e)}"

    async def get_file_status_and_data(self, file_record: File, db) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Get file status and data for the status-and-data endpoint.
        
        Args:
            file_record: File record from database
            db: Database session for registry operations
            
        Returns:
            Tuple[Optional[Dict[str, Any]], Optional[str]]: (response_data, error_message)
        """
        try:
            response_data = {
                "file_id": file_record.id,
                "status": file_record.status,
                "original_filename": file_record.original_filename
            }
            
            # If file is in HEADER_IDENTIFIED state, read file using FileManager and return first 100 lines
            if file_record.status == FileStatus.HEADER_IDENTIFIED.value:
                try:
                    # Use FileManager to read file with configuration (pass None to trigger lazy loading)
                    df, error = await self.read_file_with_config(file_record, None, db)
                    if error:
                        return None, f"Failed to read file using FileManager: {error}"
                    
                    if df is None or df.empty:
                        return None, "No data returned from FileManager"
                    
                    # Remove any UNNAMED_ columns from the extracted data (case-insensitive)
                    if not df.empty:
                        unnamed_columns = [col for col in df.columns if str(col).lower().startswith('unnamed_')]
                        if unnamed_columns:
                            logger.info(f"Removing UNNAMED_ columns from header_identified data: {unnamed_columns}")
                            df = df.drop(columns=unnamed_columns)
                            logger.info(f"Header identified data shape after removing UNNAMED_ columns: {df.shape}")
                    
                    # Convert to JSON format for frontend consumption
                    csv_data = {
                        "columns": list(df.columns),
                        "rows": df.head(100).to_dict('records'),
                        "total_rows": len(df),
                        "sample_size": min(len(df), 100)  # Limit to first 100 rows for display
                    }
                    
                    response_data.update({
                        "data_ready": True,
                        "csv_data": csv_data,
                        "message": "File read using identified headers. Ready for schema detection."
                    })
                    
                except Exception as e:
                    logger.error(f"Error reading file with identified headers for file {file_record.id}: {str(e)}")
                    return None, f"Failed to read file with identified headers: {str(e)}"
            
            # If file is in SCHEMA_DETECTED state, return the transformed CSV data using FileManager
            elif file_record.status == FileStatus.SCHEMA_DETECTED.value:
                try:
                    # Use FileManager to get sample data (this handles all the file path logic)
                    sample_data, error = await self.get_sample_data(file_record, columns=None, max_rows=100, db=db)
                    if error:
                        return None, f"Failed to get sample data using FileManager: {error}"
                    
                    if not sample_data:
                        return None, "No sample data returned from FileManager"
                    
                    # Convert to JSON format for frontend consumption
                    csv_data = {
                        "columns": sample_data.get("columns", []),
                        "rows": sample_data.get("rows", []),
                        "total_rows": sample_data.get("total_rows", 0),
                        "sample_size": sample_data.get("sample_size", 0)
                    }
                    
                    # Handle metadata safely - convert to dict if it exists and is serializable
                    metadata = {}
                    if hasattr(file_record, 'file_metadata') and file_record.file_metadata:
                        metadata = file_record.file_metadata if isinstance(file_record.file_metadata, dict) else {}
                    
                    response_data.update({
                        "data_ready": True,
                        "csv_data": csv_data,
                        "metadata": metadata
                    })
                    
                except Exception as e:
                    logger.error(f"Error reading transformed data for file {file_record.id}: {str(e)}")
                    return None, f"Failed to read transformed data: {str(e)}"
            
            else:
                # File is still being processed
                response_data.update({
                    "data_ready": False,
                    "message": f"File is being processed. Current status: {file_record.status}",
                    "processing_status": {
                        "uploaded": file_record.status in [FileStatus.UPLOADED.value, FileStatus.HEADER_IDENTIFIED.value],
                        "headers_identified": file_record.status == FileStatus.HEADER_IDENTIFIED.value
                    }
                })
            
            return response_data, None
            
        except Exception as e:
            logger.error(f"Error in get_file_status_and_data: {str(e)}")
            return None, str(e)

    async def get_sample_data(self, file_record: File, columns: List[str] = None, max_rows: int = 50, db=None) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Get sample data using FileManager.
        
        Args:
            file_record: File record from database
            columns: List of columns to include (if None, include all columns)
            max_rows: Maximum number of rows to return (default 50)
            db: Database session for registry operations (optional)
            
        Returns:
            Tuple[Optional[Dict[str, Any]], Optional[str]]: (sample_data_dict, error_message)
        """
        try:
            # Use registry to get or create FileManager instance
            file_manager = await self.file_manager_registry.get_file_manager(
                user_id=str(file_record.user_id),  # Pass user_id as first parameter
                file_id=str(file_record.id),       # Pass file_id as second parameter
                create_if_not_exists=True,
                db=db
            )
            
            if not file_manager:
                raise Exception(f"Failed to get or create FileManager for file_id: {file_record.id}")
            
            return file_manager.get_sample_data(columns, max_rows)
        except Exception as e:
            logger.error(f"Failed to get sample data using FileManager: {e}")
            return None, f"Failed to get sample data: {str(e)}"
