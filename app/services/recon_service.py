from app.services.logging_service import get_logger
import json
import os
import glob
from sqlalchemy.orm import sessionmaker
from uuid import uuid4
from app.core.database import transaction
from typing import Tuple, Optional, List
from app.services.s3_service import S3Service
from app.utils.file_reader import FileReader

from app.utils.file_utils import FileUtils
from app.utils.pandas_utils import DataFrameReader
from app.utils.recon_utils import generate_yaml_config, generate_session_id_for_recon
from app.utils.recon_utils import get_columns_from_file_config, build_normalized_column_mapping
from app.enums.files import FileStatus
from app.repositories.files_respoitory import FilesRepository
from app.repositories.configurations_repository import ConfigurationsRepository
from app.repositories.reconciliation_job_repository import ReconciliationJobRepository
from app.repositories.recon_configurations_repository import ReconConfigurationsRepository
from app.managers.recon_manager.recon_manager_registry import ReconManagerRegistry
# Remove this import to avoid circular dependency - will import inside function instead
from app.schemas.files import ReconProcessInitiatedResponse
from app.schemas.configurations import SQLCompatibleQuery
from app.enums.recon_status import ReconStatus
from app.enums.agent_responses import AgentResponseType
from sqlalchemy.orm import sessionmaker
from app.core.database import get_postgres_url, get_db

logger = get_logger(__name__)

class ReconService:
    def __init__(self, files_repo: FilesRepository, s3_service: S3Service):
        self.files_repo = files_repo
        self.s3_service = s3_service
        self.file_utils = FileUtils()
        self.reconciliation_job_repo = ReconciliationJobRepository()
        self.recon_configurations_repo = ReconConfigurationsRepository()
        self.configuration_repo = ConfigurationsRepository()
        
        # Initialize ReconManager registry for efficient object management
        self.recon_manager_registry = ReconManagerRegistry()
    
    # === RECONCILIATION USING RECON MANAGER ===
    
    async def run_reconciliation_with_manager(self, job_id: str, file1_config: dict, file2_config: dict, 
                                           sql_query: dict, db) -> Tuple[Optional[dict], Optional[str]]:
        """
        Run reconciliation using ReconManager for better object lifecycle management.
        
        Args:
            job_id: Reconciliation job ID
            file1_config: Configuration for first file
            file2_config: Configuration for second file
            sql_query: JSON SQL query for reconciliation
            db: Database session
            
        Returns:
            Tuple[Optional[dict], Optional[str]]: (result_data, error_message)
        """
        try:
            # Get or create ReconManager instance
            recon_manager = await self.recon_manager_registry.get_recon_manager(
                job_id, 
                create_if_not_exists=True,
                db=db
            )
            
            if not recon_manager:
                return None, f"Failed to get or create ReconManager for job_id: {job_id}"
            
            # Run reconciliation using ReconManager
            result_df, error = await recon_manager.run_reconciliation(
                file1_config, file2_config, sql_query, db
            )
            
            if error:
                return None, f"Reconciliation failed: {error}"
            
            if result_df is None or result_df.empty:
                return None, "No reconciliation results returned"
            
            # Generate metrics and summary
            metrics = recon_manager._generate_reconciliation_metrics(result_df)
            summary_report = recon_manager._create_summary_report(result_df)
            
            # Prepare response data
            result_data = {
                "job_id": job_id,
                "total_records": metrics.get("total_records", 0),
                "matched_records": metrics.get("matched_records", 0),
                "matched_perfect_records": metrics.get("matched_perfect_records", 0),
                "matched_variance_records": metrics.get("matched_variance_records", 0),
                "not_matched_records": metrics.get("not_matched_records", 0),
                "match_percentage": metrics.get("match_percentage", 0),
                "results_file_path": recon_manager.job_results_path,
                "summary_file_path": recon_manager.job_summary_path,
                "metrics": metrics,
                "summary_report": summary_report.to_dict('records') if not summary_report.empty else []
            }
            
            logger.info(f"Reconciliation completed successfully for job {job_id}")
            return result_data, None
            
        except Exception as e:
            logger.error(f"Error in run_reconciliation_with_manager: {e}")
            return None, f"Reconciliation failed: {str(e)}"
    
    def run_reconciliation_with_manager_sync(self, job_id: str, file1_config: dict, file2_config: dict, 
                                          sql_query: dict, db) -> Tuple[Optional[dict], Optional[str]]:
        """
        Synchronous wrapper for run_reconciliation_with_manager.
        Uses asyncio to run the async method in sync contexts.

        Args:
            job_id: Reconciliation job ID
            file1_config: Configuration for first file
            file2_config: Configuration for second file
            sql_query: JSON SQL query for reconciliation
            db: Database session
            
        Returns:
            Tuple[Optional[dict], Optional[str]]: (result_data, error_message)
        """
        try:
            # Use asyncio to run the async method
            import asyncio
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result_data, error = loop.run_until_complete(
                    self.run_reconciliation_with_manager(job_id, file1_config, file2_config, sql_query, db)
                )
                return result_data, error
            finally:
                loop.close()
        except Exception as e:
            logger.error(f"Error in run_reconciliation_with_manager_sync: {e}")
            return None, f"Reconciliation failed: {str(e)}"
    
    # TODO: This function is not used anywhere. Confirm and delete
    async def initiate_recon_process(self, file_id_1: str, file_id_2: str, user_id: str, group_level_id: str, db):
        """Initiates the celery recon background task"""
        try:
           
            file_records, error = await self.find_files_by_ids([file_id_1, file_id_2], user_id, group_level_id, db)
            print("file_records", file_records)
            if error:
                return None, error
            if not file_records:
                return None, "No files found with the provided IDs"
            if file_records[0].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[0].status}"
            
            if file_records[1].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[1].status}"
            
            local_sampled_data_path_1 = self.file_utils.get_local_sampled_data_path(file_records[0])
            local_sampled_data_path_2 = self.file_utils.get_local_sampled_data_path(file_records[1])

            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_1, file_records[0].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_2, file_records[1].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            # get the job reference from the reconciliation job table 
            recon_job_data, error = await self.get_reconciliation_job_id(file_records[0].id, file_records[1].id, user_id,group_level_id,db)
            
            if error:
                return None, error
            
            if not recon_job_data or len(recon_job_data) == 0:
                return None, "No Reconciliation Job was found with the provided IDs"
            
            # Get the recon configuration from the recon_configurations table
            recon_config_result = await self.recon_configurations_repo.find_by_id(recon_job_data[0].recon_config_id, db, created_by=user_id)

            if not recon_config_result:
                return None, "No Reconciliation Configuration was found with the provided IDs"
            
            reconciliation_config = recon_config_result.config_data
            if not reconciliation_config:
                return None, "No Reconciliation Configuration data was found"
            
            # Strictly require SQLCompatibleQuery format
            if not isinstance(reconciliation_config, SQLCompatibleQuery):
                return None, f"Expected SQLCompatibleQuery format, but received {type(reconciliation_config).__name__}. Please use the new SQLCompatibleQuery format."
            
            # SQLCompatibleQuery format - no need for file_1_config/file_2_config parsing
            # The SQLCompatibleQuery contains all necessary information
            file_1_reconciliation_config = {}
            file_2_reconciliation_config = {}
            
            # get all the configuration from the configuration table for the file_id_1 and file_id_2
            # file_1_configuration_records = await self.configuration_repo.find_all({
            #     "options": {
            #         "where": {
            #             "file_id": file_records[0].id,
            #             "config_type": {
            #                 "in": ["file_read_config","transformation_config"]
            #             }
            #         }
            #     }
            # }, db=db)
            # file_2_configuration_records = await self.configuration_repo.find_all({
            #     "options": {
            #         "where": {
            #             "file_id": file_records[1].id,
            #             "config_type": 
            #                 {
            #                     "in":["file_read_config","transformation_config"]
            #                 }
            #         }
            #     }
            # }, db=db)
            # if not file_1_configuration_records:
            #     return None, "No configuration found for file 1"
            # if not file_2_configuration_records:
            #     return None, "No configuration found for file 2"
            
            # file_1_configuration = {
            #     "file_path": local_sampled_data_path_1,
            #     "header_configuration":{},
            #     "transformation_configuration":{},
            #     "recon_configuration": file_1_reconciliation_config
            # }
            # file_2_configuration = {
            #     "file_path": local_sampled_data_path_2,
            #     "header_configuration":{},
            #     "transformation_configuration":{},
            #     "recon_configuration": file_2_reconciliation_config
            # }
            
            # for config_record in file_1_configuration_records:
            #     if config_record.config_type == "file_read_config":
            #         file_1_configuration["header_configuration"] = config_record.config_data
            #     if config_record.config_type == "transformation_config":
            #         file_1_configuration["transformation_configuration"] = config_record.config_data
            # for config_record in file_2_configuration_records:
            #     if config_record.config_type == "file_read_config":
            #         file_2_configuration["header_configuration"] = config_record.config_data
            #     if config_record.config_type == "transformation_config":
            #         file_2_configuration["transformation_configuration"] = config_record.config_data
            
            # reconciliation_job_trigger_payload = {
            #    "file_1" : file_1_configuration,
            #    "file_2" : file_2_configuration,
            #    "user_id": user_id,
            #    "group_level_id": group_level_id,
            #    "file_id_1": file_records[0].id,
            #    "file_id_2": file_records[1].id,
            #    "recon_job_id": recon_job_data[0].id,
            #    "recon_job_status": ReconStatus.RECON_INITIATED.value,
            #    "recon_job_name": "Reconciliation Job",
                
            # }
            # running a background task for reconciliation process 
            # from app.tasks.reconciliation_tasks import reconciliation_task
            # task = reconciliation_task.delay(reconciliation_job_trigger_payload)
            # logger.info(f"Enqueued reconciliation task {task.id} for job: {recon_job_data[0].id}")
            
            response = ReconProcessInitiatedResponse(
                success=True,
                message="Recon Process Initiated",
                file_id_1=file_records[0].id,
                file_id_2=file_records[1].id,
                recon_job_id = recon_job_data[0].id ,
                status=ReconStatus.RECON_INPROGRESS.value
            )
            return response, None
        except Exception as e:
            return None, f"Error initiating recon process: {str(e)}"
   

    @transaction
    async def detect_recon_config(self, file_id_1: str, file_id_2: str, user_id: str, group_level_id: str, db):
        return None, 'recon_agent is not available in this installation.'

    async def _detect_recon_config_impl(self, file_id_1: str, file_id_2: str, user_id: str, group_level_id: str, db):
        """
        Detect reconciliation configuration using Recon Agent.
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
            
            local_sampled_data_path_1 = self.file_utils.generate_transformed_sample_data_path(file_records[0])
            local_sampled_data_path_2 = self.file_utils.generate_transformed_sample_data_path(file_records[1])

            # Ensure sampled data file exists locally (download from S3 if needed)
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_1, file_records[0].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_2, file_records[1].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            # Read full transformed files and generate fresh metadata
            df_reader = DataFrameReader()
            df_1 = df_reader.read(local_sampled_data_path_1)
            df_2 = df_reader.read(local_sampled_data_path_2)
            print("reading the file")
            # Generate fresh metadata from the full transformed files
            file_metadata_1 = json.dumps(df_reader._get_column_metadata(df_1))
            file_metadata_2 = json.dumps(df_reader._get_column_metadata(df_2))
            
            print('check if file_metadata_1 available', file_metadata_1)
            print('check if file_metadata_2 available', file_metadata_2)
            # Take sample data for the agent (first 20 rows)
            df_1_sample = df_1.head(20)
            df_2_sample = df_2.head(20)
            
            input_data = {
                "dataframe1_sample": df_1_sample.to_csv(index=False),
                "dataframe1_metadata": json.loads(file_metadata_1),
                "dataframe2_sample": df_2_sample.to_csv(index=False),
                "dataframe2_metadata": json.loads(file_metadata_2)
            }
            state = {
                "file_id_1": file_id_1,
                "file_id_2": file_id_2
            }
            print("input_data", input_data)
            
            # Create the reconciliation job ID first so it can be used for session management
            recon_job_id = str(uuid4())
            
            # Call Recon Agent instead of Join Key Agent
            # Generate session ID for agent request scoping
            session_id = generate_session_id_for_recon(str(user_id), recon_job_id)
            agent_runner_response = await recon_service_generate_recon_query(
                session_id,
                input_data,
                state,
                user_id=str(user_id),
                group_level_id=str(group_level_id),
            )

            # Handle different response types from the agent (order: failure CHAT -> clarification CHAT -> TASK success)
            if agent_runner_response.agent_response_type == AgentResponseType.CHAT_RESULT:
                response = agent_runner_response.agent_response
                if response.is_error or response.service_error:
                    return None, format_recon_query_rev_error_message(response)
                return {
                    "success": False,
                    "message": "Agent needs clarification",
                    "clarification_message": response.comment_to_user,
                    "feedback": response.feedback,
                }, None

            if agent_runner_response.agent_response_type == AgentResponseType.TASK_RESULT:
                response = agent_runner_response.agent_response

                # First create the recon configuration
                recon_config_id = str(uuid4())
                recon_config_data = {
                    "id": recon_config_id,
                    "config_name": f"AI-generated config for {file_id_1} and {file_id_2}",
                    "config_data": {
                        "sql_query": response.sql_query,
                        "table_mapping": {
                            "table1": str(file_id_1),
                            "table2": str(file_id_2),
                        },
                    },
                    "sample_file_id_1": file_id_1,
                    "sample_file_id_2": file_id_2,
                    "status": "draft",
                    "created_by": user_id,
                }

                await self.recon_configurations_repo.create({"data": recon_config_data}, db=db)

                recon_job_entry_data = {
                    "id": recon_job_id,
                    "user_id": user_id,
                    "group_level_id": group_level_id,
                    "job_name": "AI-Powered Reconciliation Job",
                    "file_id_1": file_id_1,
                    "file_id_2": file_id_2,
                    "recon_config_id": recon_config_id,
                    "status": ReconStatus.RECON_INITIATED.value,
                }
                await self.reconciliation_job_repo.create({"data": recon_job_entry_data}, db=db)

                sql_query = response.sql_query

                final_response = {
                    "success": True,
                    "message": "Reconciliation configuration detected successfully",
                    "recon_job_id": recon_job_id,
                    "recon_config_id": recon_config_id,
                    "recon_job_status": ReconStatus.RECON_INITIATED.value,
                    "recon_job_name": "AI-Powered Reconciliation Job",
                    "sql_query": sql_query,
                    "feedback": response.feedback,
                }
                return final_response, None

            return None, "Failed to detect reconciliation configuration - unexpected agent response type"
        except Exception as e:
            return None, f"Error detecting reconciliation configuration: {str(e)}"

    @transaction
    async def update_recon_query(self, job_id: str, user_input: str, user_id: str, group_level_id: str, db=None):
        return None, 'recon_agent is not available in this installation.'

    async def _update_recon_query_impl(self, job_id: str, user_input: str, user_id: str, group_level_id: str, db=None):
        """
        Update reconciliation query using Recon Agent based on user filter requirements.
        Updates the recon configuration in the database with the new SQL-compatible query.
        """
        try:
            # Get the recon job by job_id
            recon_job = await self.reconciliation_job_repo.find_recon_job_by_id_scoped({
                "job_id": job_id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db=db)
            
            if not recon_job:
                logger.error(f"No reconciliation job found with job_id: {job_id}, user_id: {user_id}, group_level_id: {group_level_id}")
                return None, "No reconciliation job found with the provided ID"
            
            # Get the current recon configuration
            current_config = None
            if recon_job.recon_config_id:
                recon_config_result = await self.recon_configurations_repo.find_by_id(recon_job.recon_config_id, db, created_by=user_id)
                if recon_config_result:
                    current_config = recon_config_result.config_data
                else:
                    logger.error(f"No recon config found for recon_config_id: {recon_job.recon_config_id}")
            else:
                logger.error(f"No recon_config_id in recon job: {recon_job.id}")
            
            if not current_config:
                logger.error(f"No recon configuration found for job {job_id}")
                return None, "No recon configuration found for this job"
            
            # Get file records for data preparation
            file_records, error = await self.find_files_by_ids([recon_job.file_id_1, recon_job.file_id_2], user_id, group_level_id, db)
            if error:
                logger.error(f"Error finding files: {error}")
                return None, error
            
            if not file_records or len(file_records) != 2:
                logger.error(f"Files not found or incorrect count. Found: {len(file_records) if file_records else 0}")
                return None, "Files not found for this reconciliation job"
            
            logger.info(f"Found {len(file_records)} file records, proceeding with metadata generation")
            
            # Prepare sample data for the agent
            local_sampled_data_path_1 = self.file_utils.generate_transformed_sample_data_path(file_records[0])
            local_sampled_data_path_2 = self.file_utils.generate_transformed_sample_data_path(file_records[1])

            # Ensure sampled data file exists locally
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_1, file_records[0].sampled_data_path):
                logger.error(f"Failed to download sampled data from S3 for file 1: {file_records[0].sampled_data_path}")
                return None, "Failed to download sampled data from S3"
            
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_2, file_records[1].sampled_data_path):
                logger.error(f"Failed to download sampled data from S3 for file 2: {file_records[1].sampled_data_path}")
                return None, "Failed to download sampled data from S3"
            
            # Read full transformed files
            df_reader = DataFrameReader()
            df_1 = df_reader.read(local_sampled_data_path_1)
            df_2 = df_reader.read(local_sampled_data_path_2)
            print("reading the file")
            # Extract metadata from the files
            file_metadata_1 = df_reader._get_column_metadata(df_1)
            file_metadata_2 = df_reader._get_column_metadata(df_2)
            
            logger.info(f'Regenerated metadata for file 1: {file_metadata_1}')
            logger.info(f'Regenerated metadata for file 2: {file_metadata_2}')
            
            # Take sample data for the agent (first 20 rows)
            df_1_sample = df_1.head(20)
            df_2_sample = df_2.head(20)
            
            # Prepare input data with current config and user filter query
            input_data = {
               "dataframe1_sample": df_1_sample.to_csv(index=False),
               "dataframe1_metadata": file_metadata_1,
               "dataframe2_sample": df_2_sample.to_csv(index=False),
               "dataframe2_metadata": file_metadata_2,
               "current_config": current_config,
                "user_input": user_input
            }
            state = {
                "file_id_1": recon_job.file_id_1,
                "file_id_2": recon_job.file_id_2
            }
            # Call Recon Agent to generate updated query
            # Generate session ID for agent request scoping
            session_id = generate_session_id_for_recon(str(user_id), job_id)
            agent_runner_response = await recon_service_generate_recon_query(
                session_id,
                input_data,
                state,
                user_id=str(user_id),
                group_level_id=str(group_level_id),
            )

            # Order: failure CHAT -> clarification CHAT -> TASK success
            if agent_runner_response.agent_response_type == AgentResponseType.CHAT_RESULT:
                response = agent_runner_response.agent_response
                if response.is_error or response.service_error:
                    return None, format_recon_query_rev_error_message(response)
                print("agent_runner_response", agent_runner_response)
                # Agent needs clarification - return the comment_to_user and previous SQL query
                # Get the previous SQL query from current_config using the same function as normal flow
                previous_sql_query = ""
                if current_config:
                    try:
                        # Extract SQL query from current config
                        if isinstance(current_config, dict):
                            previous_sql_query = current_config.get("sql_query")
                        else:
                            previous_sql_query = None
                    except Exception as e:
                        logger.warning(f"Failed to extract SQL from previous config: {e}")
                        previous_sql_query = "Previous query unavailable"

                final_response = {
                    "success": True,
                    "message": "Agent needs clarification",
                    "job_id": job_id,
                    "comment_to_user": response.comment_to_user,
                    "sql_query": previous_sql_query,
                }
                return final_response, None

            if agent_runner_response.agent_response_type == AgentResponseType.TASK_RESULT:
                print("agent_runner_response", agent_runner_response)
                # Agent completed the task successfully - process the sql_query
                response = agent_runner_response.agent_response
                
                # Update the configuration with the new SQL query (align with gateway / Phase D–E shape)
                updated_config = {
                    "sql_query": response.sql_query,
                    "table_mapping": {
                        "table1": str(recon_job.file_id_1),
                        "table2": str(recon_job.file_id_2),
                    },
                }
                
                # Save the updated configuration back to the database
                update_result = await self.recon_configurations_repo.update({
                    "data": {"config_data": updated_config}, 
                    "options": {"where": {"id": recon_job.recon_config_id}}
                }, db=db)
                
                if not update_result:
                    logger.error("Failed to update recon configuration in database")
                    return None, "Failed to update recon configuration"
                
                sql_query = response.sql_query

                final_response = {
                    "success": True,
                    "message": "Reconciliation query updated successfully",
                    "job_id": job_id,
                    "sql_query": sql_query,
                }
                return final_response, None

            return None, "Failed to generate updated reconciliation query - unexpected agent response type"
        except Exception as e:
            logger.error(f"Error updating reconciliation query: {str(e)}")
            return None, f"Error updating reconciliation query: {str(e)}"
    
    async def get_reconciliation_job_id(self, file_id_1: str, file_id_2: str, user_id: str, group_level_id: str,db):
        """
        Find a reconciliation job by file IDs.

        Args:
            file_id_1: ID of the first file.
            file_id_2: ID of the second file.
            user_id: ID of the user.
            group_level_id: ID of the group level.
            db: The database session.

        Returns:
            A tuple with the list of reconciliation job records, or None if an error occurred.
        """
        try:
            result = await self.reconciliation_job_repo.find_all({
                "options": {
                    "where": {
                        "user_id": user_id,
                        "group_level_id": group_level_id,
                        "file_id_1": file_id_1,
                        "file_id_2": file_id_2
                    }
                }
            },db=db)

            if isinstance(result, list):
                return result, None
            else:
                return None, f"Unexpected return type from repository: {type(result)}"
        except Exception as e:
            print(f"Exception in find_reconciliation_job_by_file_ids: {str(e)}")
            return None, f"Error finding files: {str(e)}"

    
    async def find_files_by_ids(self, file_ids: List[str], user_id: str, group_level_id: str, db):
        """
        Find two files by their IDs.
        """
        try:
            result = await self.files_repo.find_all({
                "options": {
                    "where": {
                        "id": {"in": file_ids},
                        "user_id": user_id,
                        "group_level_id": group_level_id
                    }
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
    async def get_reconciliation_status(self, job_id: str, user_id: str, group_level_id: str, db):
        """
        Get the status of a reconciliation job.
        """
        try:
            recon_job = await self.reconciliation_job_repo.find_recon_job_by_id_scoped({
                "job_id": job_id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db=db)
            
            if not recon_job:
                return None, "No reconciliation job found with the provided ID"
            # Get the recon configuration data
            recon_config_data = None
            if recon_job.recon_config_id:
                recon_config_result = await self.recon_configurations_repo.find_by_id(recon_job.recon_config_id, db, created_by=user_id)
                if recon_config_result:
                    recon_config_data = recon_config_result.config_data

            progress_status = {
                "recon_job_id": recon_job.id,
                "recon_job_status": recon_job.status,
                "recon_job_name": recon_job.job_name,
                "recon_job_file_id_1": recon_job.file_id_1,
                "recon_job_file_id_2": recon_job.file_id_2,
                "recon_job_reconciliation_config": recon_config_data,
                "progress": 0 
            }
            if recon_job.status == ReconStatus.RECON_INPROGRESS.value:
                progress_status["progress"] = 65
            
            if recon_job.status == ReconStatus.RECON_COMPLETED.value:
                progress_status["progress"] = 100
                # Now results are stored directly in the reconciliation_jobs table
                if recon_job.summary_metrics:
                    progress_status["summary_metrics"] = recon_job.summary_metrics
                    logger.info(f"Added summary_metrics to response for job {job_id}")
                else:
                    logger.warning(f"No summary_metrics found for completed job {job_id}")
            
            if recon_job.status == ReconStatus.RECON_FAILED.value:
                progress_status["progress"] = 100
            
            if recon_job.status == ReconStatus.RECON_INITIATED.value:
                progress_status["progress"] = 35
            
            if recon_job.status == ReconStatus.RECON_PENDING.value:
                progress_status["progress"] = 15
            
            return progress_status, None
        except Exception as e:
            print(f"Exception in get_reconciliation_status: {str(e)}")
            return None, f"Error getting reconciliation status: {str(e)}"
    
    @transaction
    async def get_smart_recon_configuration(self, job_id: str, user_id: str, group_level_id: str, db):
        """
        Get the smart recon configuration for a reconciliation job.
        """
        try:
            recon_job = await self.reconciliation_job_repo.find_recon_job_by_id_scoped({
                "job_id": job_id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db=db)
            
            if not recon_job:
                return None, "No reconciliation job found with the provided ID"
            file_records, error = await self.find_files_by_ids([recon_job.file_id_1, recon_job.file_id_2], user_id, group_level_id, db)
            if error:
                return None, error
            if not file_records:
                return None, "No files found with the provided IDs"
            if file_records[0].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[0].status}"
            
            if file_records[1].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[1].status}"
            
            #  get the configuration from  the configration  table based ion file_id 
            file_1_configuration_records = await self.configuration_repo.find_all({
                "options": {
                    "where": {
                        "file_id": file_records[0].id,
                    }
                }
            }, db=db)
            
            file_2_configuration_records = await self.configuration_repo.find_all({
                "options": {
                    "where": {
                        "file_id": file_records[1].id
                    }
                }
            }, db=db)
            
            if not file_1_configuration_records:
                return None, "No configuration found for file 1"
            if not file_2_configuration_records:
                return None, "No configuration found for file 2"
            
            
            file_1_object = {
                "file_id": file_records[0].id,
                "original_filename": file_records[0].original_filename,
                "date_columns": [],
                "unique_columns": [] ,
                "recommended_date_column": "",
                "recommended_unique_column": "",
                "recommended_amount_column": "",
                "all_columns":[]
                    
            }
            file_2_object = {
                "file_id": file_records[1].id,
                "original_filename": file_records[1].original_filename,
                "date_columns": [],
                "unique_columns": [],
                "recommended_date_column": "",
                "recommended_unique_column": "",
                "recommended_amount_column":"",
                "all_columns":[]
            }
            
            print("file_1_configuration_records", file_1_configuration_records)
            print("file_2_configuration_records", file_2_configuration_records)
            
            for file_configuration in file_1_configuration_records:
                if file_configuration.config_type == "data_profile_config":
                    data_profile_config = file_configuration.config_data
                    if not isinstance(data_profile_config, dict):
                        data_profile_config = json.loads(data_profile_config)
                    file_1_object["recommended_date_column"] = data_profile_config.get("date_column", "")
                    file_1_object["recommended_amount_column"] = data_profile_config.get("amount_column", "")
                    file_1_object["recommended_unique_column"] = data_profile_config.get("unique_column", "")
                if file_configuration.config_type == "schema_config":
                    schema_config = file_configuration.config_data
                    if not isinstance(schema_config, dict):
                        schema_config = json.loads(schema_config)
                    if "columns" in schema_config:
                        file_1_object["date_columns"] =[column["targetName"] for column in schema_config["columns"] if column.get("dataType") in ["date","timestamp","datetime"] ]
                        file_1_object["all_columns"].extend([column["targetName"] for column in schema_config["columns"]])
                        # Add data type information for schema columns
                        if "column_data_types" not in file_1_object:
                            file_1_object["column_data_types"] = {}
                        for column in schema_config["columns"]:
                            if "targetName" in column and "dataType" in column:
                                file_1_object["column_data_types"][column["targetName"]] = column["dataType"]
                        print("Schema config columns", schema_config["columns"])
                        print("File 1 all columns", file_1_object["all_columns"])
                if file_configuration.config_type == "transformation_config":
                    transformation_config = file_configuration.config_data
                    if not isinstance(transformation_config, dict):
                        transformation_config = json.loads(transformation_config)
                    if "columns" in transformation_config:
                        file_1_object["all_columns"].extend([ column["alias"] for column in transformation_config["columns"] if "alias" in column])
                        file_1_object["date_columns"].extend([ column["alias"] for column in transformation_config["columns"] if "alias" in column and column.get("data_type") == "DATE" ])
                        # Add data type information for transformation columns
                        if "column_data_types" not in file_1_object:
                            file_1_object["column_data_types"] = {}
                        for column in transformation_config["columns"]:
                            if "alias" in column and "data_type" in column:
                                file_1_object["column_data_types"][column["alias"]] = column["data_type"]
           
            for file_configuration in file_2_configuration_records:
                if file_configuration.config_type == "data_profile_config":
                    data_profile_config = file_configuration.config_data
                    if not isinstance(data_profile_config, dict):
                        data_profile_config = json.loads(data_profile_config)
                    file_2_object["recommended_date_column"] = data_profile_config.get("date_column", "")
                    file_2_object["recommended_amount_column"] = data_profile_config.get("amount_column", "")
                    file_2_object["recommended_unique_column"] = data_profile_config.get("unique_column", "")
                
                if file_configuration.config_type == "schema_config":
                    schema_config = file_configuration.config_data
                    if not isinstance(schema_config, dict):
                        schema_config = json.loads(schema_config)
                    if "columns" in schema_config:
                        file_2_object["date_columns"] =[column["targetName"] for column in schema_config["columns"] if column.get("dataType") in ["date","timestamp","datetime"] ]
                        file_2_object["all_columns"].extend([column["targetName"] for column in schema_config["columns"]])
                        # Add data type information for schema columns
                        if "column_data_types" not in file_2_object:
                            file_2_object["column_data_types"] = {}
                        for column in schema_config["columns"]:
                            if "targetName" in column and "dataType" in column:
                                file_2_object["column_data_types"][column["targetName"]] = column["dataType"]

                if file_configuration.config_type == "transformation_config":
                    transformation_config = file_configuration.config_data
                    if not isinstance(transformation_config, dict):
                        transformation_config = json.loads(transformation_config)
                    if "columns" in transformation_config:
                        file_2_object["all_columns"].extend([ column["alias"] for column in transformation_config["columns"] if "alias" in column])
                        file_2_object["date_columns"].extend([ column["alias"] for column in transformation_config["columns"] if "alias" in column and column.get("data_type") == "DATE" ])
                        # Add data type information for transformation columns
                        if "column_data_types" not in file_2_object:
                            file_2_object["column_data_types"] = {}
                        for column in transformation_config["columns"]:
                            if "alias" in column and "data_type" in column:
                                file_2_object["column_data_types"][column["alias"]] = column["data_type"]
            # Get the reconciliation config from the recon_configurations table
            reconciliation_config = None
            sql_query = ''
            if recon_job.recon_config_id:
                recon_config_result = await self.recon_configurations_repo.find_by_id(recon_job.recon_config_id, db, created_by=user_id)
                if recon_config_result:
                    reconciliation_config = recon_config_result.config_data
                    # Extract SQL query from config_data
                    if isinstance(reconciliation_config, dict):
                        sql_query = reconciliation_config.get("sql_query")
                    else:
                        sql_query = None
                else:
                    logger.error(f"Reconciliation config not found for ID: {recon_job.recon_config_id}")
            else:
                logger.error("No reconciliation config ID found in reconciliation job")
            
            # Check if reconciliation config exists and is a dict
            if not reconciliation_config or not isinstance(reconciliation_config, dict):
                return None, f"No valid reconciliation configuration found. Expected dict format, but received {type(reconciliation_config).__name__}."
            
            # Extract join information from the config dict

            file_1_object["unique_columns"] = list(set(file_1_object["unique_columns"]))
            file_2_object["unique_columns"] = list(set(file_2_object["unique_columns"]))
            file_1_object["all_columns"] = list(dict.fromkeys(file_1_object["all_columns"]))
            file_2_object["all_columns"] = list(dict.fromkeys(file_2_object["all_columns"]))

            response = {
                "file_1_object": file_1_object,
                "file_2_object": file_2_object,
                "recon_sql_query": sql_query
            }
            return response, None
        except Exception as e:
            print(f"Exception in get_smart_recon_configuration: {str(e)}")
            return None, f"Error getting smart recon configuration: {str(e)}"
        

    @transaction
    async def run_reconciliation(self, job_id:str, user_id: str, group_level_id: str, group_id: str, group_name: str, group_level_name: str, db):
        """
        Update the recon configuration for a reconciliation job with file configurations.
        """
        try:
            recon_job = await self.reconciliation_job_repo.find_recon_job_by_id_scoped({
                "job_id": job_id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db=db)
            
            if not recon_job:
                return None, "No reconciliation job found with the provided ID"
            
            # Validate file configurations
            
            # Get the existing configuration to preserve AI-generated query
            reconciliation_config = None
            if recon_job.recon_config_id:
                recon_config_result = await self.recon_configurations_repo.find_by_id(recon_job.recon_config_id, db, created_by=user_id)
                if recon_config_result:
                    reconciliation_config = recon_config_result.config_data

            if not reconciliation_config:
                return None, "No Reconciliation Configuration was found with the provided IDs"


            file_records, error = await self.find_files_by_ids([recon_job.file_id_1, recon_job.file_id_2], user_id, group_level_id, db)

            print("file_records", file_records)
            if error:
                return None, error
            if not file_records:
                return None, "No files found with the provided IDs"
            if file_records[0].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[0].status}"
            
            if file_records[1].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[1].status}"
            
            local_sampled_data_path_1 = self.file_utils.get_local_file_path(file_records[0])
            local_sampled_data_path_2 = self.file_utils.get_local_file_path(file_records[1])

            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_1, file_records[0].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_2, file_records[1].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            
            # get all the configuration from the configuration table for the file_id_1 and file_id_2
            file_1_configuration_records = await self.configuration_repo.find_all({
                "options": {
                    "where": {
                        "file_id": file_records[0].id,
                        "config_type": {
                            "in": ["file_read_config","transformation_config","schema_config"]
                        }
                    }
                }
            }, db=db)
            file_2_configuration_records = await self.configuration_repo.find_all({
                "options": {
                    "where": {
                        "file_id": file_records[1].id,
                        "config_type": 
                            {
                                "in":["file_read_config","transformation_config","schema_config"]
                            }
                    }
                }
            }, db=db)

            if not file_1_configuration_records:
                return None, "No configuration found for file 1"
            if not file_2_configuration_records:
                return None, "No configuration found for file 2"
            
            file_1_configuration = {
                "file_path": local_sampled_data_path_1,
                "header_configuration":{},
                "transformation_configuration":{}
            }
            file_2_configuration = {
                "file_path": local_sampled_data_path_2,
                "header_configuration":{},
                "transformation_configuration":{},
            }
            
            for config_record in file_1_configuration_records:
                if config_record.config_type == "file_read_config":
                    file_1_configuration["header_configuration"] = config_record.config_data
                if config_record.config_type == "transformation_config":
                    file_1_configuration["transformation_configuration"] = config_record.config_data
                if config_record.config_type == "schema_config":
                    file_1_configuration["schema_config"] = self.format_transformation_config(config_record.config_data)
            for config_record in file_2_configuration_records:
                if config_record.config_type == "file_read_config":
                    file_2_configuration["header_configuration"] = config_record.config_data
                if config_record.config_type == "transformation_config":
                    file_2_configuration["transformation_configuration"] = config_record.config_data
                if config_record.config_type == "schema_config":
                    file_2_configuration["schema_config"] = self.format_transformation_config(config_record.config_data)
            
            # Extract SQL query from reconciliation config
            sql_query = None
            if reconciliation_config and isinstance(reconciliation_config, dict):
                # First try to get sql_query directly
                sql_query = reconciliation_config.get("sql_query")
                if not sql_query:
                    logger.error(f"No sql_query found in reconciliation config for job {recon_job.id}")
            else:
                logger.error(f"No reconciliation config found for job {recon_job.id}")
            
            reconciliation_job_trigger_payload = {
               "file_1" : file_1_configuration,
               "file_2" : file_2_configuration,
               "user_id": user_id,
               "group_id": group_id,
               "group_level_id": group_level_id,
               "group_name": group_name,
               "group_level_name": group_level_name,
               "file_id_1": str(file_records[0].id),
               "file_id_2": str(file_records[1].id),
               "recon_job_id": str(recon_job.id),
               "recon_job_status": ReconStatus.RECON_INITIATED.value,
               "recon_job_name": "Reconciliation Job",
               "sql_query": sql_query,  # Add the AI-generated SQL query
            }
            
            # TODO: Background task removed - need to call run_reconciliation_with_manager directly
            # Old background task code:
            # from app.tasks.reconciliation_tasks import reconciliation_task
            # task = await reconciliation_task.kiq(reconciliation_job_trigger_payload)

            logger.warning("Reconciliation background task has been removed. Implement direct reconciliation call or restore background task.")

            response = {
                "success":False,
                "message":"Reconciliation background task removed - needs re-implementation",
                "file_id_1":recon_job.file_id_1,
                "file_id_2":recon_job.file_id_2,
                "recon_job_id" : recon_job.id ,
                "status":ReconStatus.RECON_PENDING.value
            }
            
            return response, None
        except Exception as e:
            print(f"Exception in update_recon_configuration: {str(e)}")
            return None, f"Error updating recon configuration: {str(e)}"

    # Reconciliation Execution  
    @transaction 
    async def update_recon_configuration(self, job_id:str, file_1_config: dict, file_2_config: dict, user_id: str, group_level_id: str, group_id: str, db):
        """
        Update the recon configuration for a reconciliation job with file configurations.
        """
        try:
            recon_job = await self.reconciliation_job_repo.find_recon_job_by_id_scoped({
                "job_id": job_id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db=db)
            
            if not recon_job:
                return None, "No reconciliation job found with the provided ID"
            
            # Validate file configurations
            if not isinstance(file_1_config, dict) or not isinstance(file_2_config, dict):
                return None, f"Expected dict format for file configurations, but received {type(file_1_config).__name__} and {type(file_2_config).__name__}."
            
            # Get the existing configuration to preserve AI-generated query
            existing_config = None
            if recon_job.recon_config_id:
                recon_config_result = await self.recon_configurations_repo.find_by_id(recon_job.recon_config_id, db, created_by=user_id)
                if recon_config_result:
                    existing_config = recon_config_result.config_data
            
            # Merge new file configs with existing configuration (preserving AI query)
            if existing_config and isinstance(existing_config, dict):
                updated_config = {
                    **existing_config,  # Preserve existing config (including AI query)
                    "file_1_config": file_1_config,
                    "file_2_config": file_2_config
                }
            else:
                # If no existing config, create new one
                updated_config = {
                    "file_1_config": file_1_config,
                    "file_2_config": file_2_config
                }
                
            # Update the recon configuration
            update_result = await self.recon_configurations_repo.update({
                "data": {"config_data": updated_config}, 
                "options": {"where": {"id": recon_job.recon_config_id}}
            }, db=db)
            
            # Re-fetch the result after update (optional, since result shouldn't change)
            recon_job = await self.reconciliation_job_repo.find_recon_job_by_id_scoped({
                "job_id": job_id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db=db)
            
            if not update_result:
                return None, "Failed to update reconciliation configuration"
            file_records, error = await self.find_files_by_ids([recon_job.file_id_1, recon_job.file_id_2], user_id, group_level_id, db)
            print("file_records", file_records)
            if error:
                return None, error
            if not file_records:
                return None, "No files found with the provided IDs"
            if file_records[0].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[0].status}"
            
            if file_records[1].status != FileStatus.DATA_PROFILING_COMPLETED.value:
                return None, f"File is not in data_profiling_completed state. Current status: {file_records[1].status}"
            
            local_sampled_data_path_1 = self.file_utils.get_local_file_path(file_records[0])
            local_sampled_data_path_2 = self.file_utils.get_local_file_path(file_records[1])

            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_1, file_records[0].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            if not self.s3_service.ensure_file_exists_locally(local_sampled_data_path_2, file_records[1].sampled_data_path):
                return None, "Failed to download sampled data from S3"
            
            # Get the updated reconciliation config
            reconciliation_config = None

            if recon_job.recon_config_id:
                recon_config_result_updated = await self.recon_configurations_repo.find_by_id(recon_job.recon_config_id, db, created_by=user_id)
                if recon_config_result_updated:
                    reconciliation_config = recon_config_result_updated.config_data

            if not reconciliation_config:
                return None, "No Reconciliation Configuration was found with the provided IDs"
            
            # get all the configuration from the configuration table for the file_id_1 and file_id_2
            file_1_configuration_records = await self.configuration_repo.find_all({
                "options": {
                    "where": {
                        "file_id": file_records[0].id,
                        "config_type": {
                            "in": ["file_read_config","transformation_config"]
                        }
                    }
                }
            }, db=db)
            file_2_configuration_records = await self.configuration_repo.find_all({
                "options": {
                    "where": {
                        "file_id": file_records[1].id,
                        "config_type": 
                            {
                                "in":["file_read_config","transformation_config"]
                            }
                    }
                }
            }, db=db)
            if not file_1_configuration_records:
                return None, "No configuration found for file 1"
            if not file_2_configuration_records:
                return None, "No configuration found for file 2"
            
            file_1_configuration = {
                "file_path": local_sampled_data_path_1,
                "header_configuration":{},
                "transformation_configuration":{},
                "recon_configuration": {
                    "date":file_1_config.get("date_columns",""),
                    "amount":file_1_config.get("amount_columns",""),
                    "unique_key":file_1_config.get("unique_columns","")
                            
                }
            }
            file_2_configuration = {
                "file_path": local_sampled_data_path_2,
                "header_configuration":{},
                "transformation_configuration":{},
                "recon_configuration": {
                    "date":file_2_config.get("date_columns",""),
                    "amount":file_2_config.get("amount_columns",""),
                    "unique_key":file_2_config.get("unique_columns","")
                }
            }
            
            # Extract amount columns from recon configurations for updating transformation configs
            file_1_amount_columns = file_1_config.get("amount_columns", [])
            file_2_amount_columns = file_2_config.get("amount_columns", [])
            
            # Handle case where amount_columns might be a string
            if isinstance(file_1_amount_columns, str):
                file_1_amount_columns = [file_1_amount_columns]
            if isinstance(file_2_amount_columns, str):
                file_2_amount_columns = [file_2_amount_columns]
            
            for config_record in file_1_configuration_records:
                if config_record.config_type == "file_read_config":
                    file_1_configuration["header_configuration"] = config_record.config_data
                if config_record.config_type == "transformation_config":
                    # Format the transformation config first
                    formatted_config = self.format_transformation_config(config_record.config_data)
                    # Update amount columns to double datatype
                    updated_config = self.update_amount_columns_to_double(formatted_config, file_1_amount_columns)
                    file_1_configuration["transformation_configuration"] = updated_config
            for config_record in file_2_configuration_records:
                if config_record.config_type == "file_read_config":
                    file_2_configuration["header_configuration"] = config_record.config_data
                if config_record.config_type == "transformation_config":
                    # Format the transformation config first
                    formatted_config = self.format_transformation_config(config_record.config_data)
                    # Update amount columns to double datatype
                    updated_config = self.update_amount_columns_to_double(formatted_config, file_2_amount_columns)
                    file_2_configuration["transformation_configuration"] = updated_config
            
            # Extract global recon configuration (containing filters) from the updated config
            reconcilication_config_updated = None
            if recon_job.recon_config_id:
                recon_config_result_updated = await self.recon_configurations_repo.find_by_id(recon_job.recon_config_id, db, created_by=user_id)
                if recon_config_result_updated:
                    reconcilication_config_updated = recon_config_result_updated.config_data
            
            global_recon_config = {}
            if reconcilication_config_updated:
                global_recon_config = {
                    "dataframe1_filters": reconcilication_config_updated.get("dataframe1_filters", []),
                    "dataframe2_filters": reconcilication_config_updated.get("dataframe2_filters", []),
                    "join_pairs": reconcilication_config_updated.get("join_pairs", [])
                }
            
            # Extract SQL query from reconciliation config
            sql_query = None
            if reconciliation_config and isinstance(reconciliation_config, dict):
                # First try to get sql_query directly
                sql_query = reconciliation_config.get("sql_query")
                if not sql_query:
                    # Fallback to legacy json_sql_query format
                    json_sql_query = reconciliation_config.get("json_sql_query")
                    if json_sql_query and isinstance(json_sql_query, dict):
                        sql_query = json_sql_query.get("sql_query")
                
                # If still no SQL query, check for legacy JSON query structure
                if not sql_query:
                    if "type" in reconciliation_config and "columns" in reconciliation_config:
                        sql_query = reconciliation_config
                    elif "recon_query" in reconciliation_config:
                        sql_query = reconciliation_config["recon_query"]
                    elif "json_query" in reconciliation_config:
                        sql_query = reconciliation_config["json_query"]
                
                if not sql_query:
                    logger.error(f"SQL query is None or empty for job {recon_job.id}")
            else:
                logger.error(f"No reconciliation config found for job {recon_job.id}")
            
            reconciliation_job_trigger_payload = {
               "file_1" : file_1_configuration,
               "file_2" : file_2_configuration,
               "global_recon_configuration": global_recon_config,
               "user_id": user_id,
               "group_id": group_id,
               "group_level_id": group_level_id,
               "file_id_1": str(file_records[0].id),
               "file_id_2": str(file_records[1].id),
               "recon_job_id": str(recon_job.id),
               "recon_job_status": ReconStatus.RECON_INITIATED.value,
               "recon_job_name": "Reconciliation Job",
               "sql_query": sql_query,  # Add the AI-generated SQL query
            }
            
            # TODO: Background task removed - need to call run_reconciliation_with_manager directly
            # Old background task code:
            # from app.tasks.reconciliation_tasks import reconciliation_task
            # await reconciliation_task.kiq(reconciliation_job_trigger_payload)

            logger.warning("Reconciliation background task has been removed. Implement direct reconciliation call or restore background task.")

            response = {
                "success":False,
                "message":"Reconciliation background task removed - needs re-implementation",
                "file_id_1":recon_job.file_id_1,
                "file_id_2":recon_job.file_id_2,
                "recon_job_id" : recon_job.id ,
                "status":ReconStatus.RECON_PENDING.value
            }
            
            return response, None
        except Exception as e:
            print(f"Exception in update_recon_configuration: {str(e)}")
            return None, f"Error updating recon configuration: {str(e)}"
    
    def format_transformation_config(self,transformation_config:dict):
        """
        Format the transformation config to the format that is expected by the reconciliation task.
        Remove the key expression that is null.
        Remove the key defaultValue that is null.
        Remove the key date_format that is null.
        """
        try:
            if not transformation_config or "columns" not in transformation_config:
                return transformation_config
            
            for column in transformation_config["columns"]:
                # Use pop() with default None to safely remove keys
                if "expression" in column and not column.get("expression"):
                    column.pop("expression", None)
                if "defaultValue" in column and not column.get("defaultValue"):
                    column.pop("defaultValue", None)
                if "date_format" in column and not column.get("date_format"):
                    column.pop("date_format", None)
                    
            return transformation_config
        except Exception as e:
            logger.error(f"Exception in format_transformation_config: {str(e)}")
            return transformation_config  # Return original config if formatting fails

    def update_amount_columns_to_double(self, transformation_config: dict, amount_columns: list) -> dict:
        """
        Update transformation config to set amount columns to double datatype.
        
        Args:
            transformation_config: The transformation configuration
            amount_columns: List of amount column names to update (or single string)
            
        Returns:
            Updated transformation configuration
        """
        try:
            if not transformation_config or "columns" not in transformation_config:
                return transformation_config
            
            # Handle case where amount_columns might be a string instead of list
            if isinstance(amount_columns, str):
                amount_columns = [amount_columns]
            
            updated_config = transformation_config.copy()
            updated_config["columns"] = transformation_config["columns"].copy()
            
            for column in updated_config["columns"]:
                # Check if this column is an amount column (by targetName or columnName)
                column_name = column.get("targetName") or column.get("columnName")
                if column_name in amount_columns:
                    # Update the datatype to double
                    column["dataType"] = "double"
                    logger.info(f"Updated amount column '{column_name}' datatype to double")
            
            return updated_config
        except Exception as e:
            logger.error(f"Exception in update_amount_columns_to_double: {str(e)}")
            return transformation_config  # Return original config if update fails

    @transaction
    async def download_recon_config_yaml(self, job_id: str, user_id: str, group_level_id: str, db):
        """
        Generate and return reconciliation configuration as YAML content for download.
        No storage needed - generates on-demand.
        """
        try:
            # Get the reconciliation job
            result = await self.reconciliation_job_repo.find_all({
                "options": {
                    "where": {
                        "id": job_id,
                        "user_id": user_id,
                        "group_level_id": group_level_id
                    }
                }
            }, db=db)
            
            if not result:
                return None, "No reconciliation job found with the provided ID"
            
            # Get the file records to extract original filenames
            file_records, error = await self.find_files_by_ids([result[0].file_id_1, result[0].file_id_2], user_id, group_level_id, db)
            if error:
                return None, error
            if not file_records or len(file_records) != 2:
                return None, "Could not find the required files for this reconciliation job"
            
            # Get the recon configuration
            if not result[0].recon_config_id:
                return None, "No recon configuration found for this job"

            recon_config_result = await self.recon_configurations_repo.find_by_id(result[0].recon_config_id, db, created_by=user_id)
            if not recon_config_result:
                return None, "No recon configuration found with the provided config ID"
            
            config_data = recon_config_result.config_data
            if not config_data:
                return None, "No configuration data found"
            
            if not isinstance(config_data, dict):
                config_data = json.loads(config_data)
            
            # Add original filenames to the file configs for YAML generation
            if 'file_1_config' not in config_data:
                config_data['file_1_config'] = {}
            if 'file_2_config' not in config_data:
                config_data['file_2_config'] = {}
            
            config_data['file_1_config']['original_filename'] = file_records[0].original_filename
            config_data['file_2_config']['original_filename'] = file_records[1].original_filename
            
            # Generate YAML content
            yaml_content = generate_yaml_config(config_data)
            
            # Return YAML content directly
            return {
                "yaml_content": yaml_content,
                "filename": f"recon_config_{job_id}.yaml",
                "content_type": "application/x-yaml"
            }, None
            
        except Exception as e:
            logger.error(f"Exception in download_recon_config_yaml: {str(e)}")
            return None, f"Error generating config YAML: {str(e)}"
    def sync_recon_status_update_for_celery(self, job_id:str,status:ReconStatus):
        """
        Update the recon status for a reconciliation job.
        """
        try:
            # Use synchronous database connection
            from sqlalchemy import create_engine
            engine = create_engine(get_postgres_url())
            Session = sessionmaker(bind=engine)
            
            with Session() as session:
                from app.models.reconciliation_jobs import ReconciliationJob
                
                result = session.query(ReconciliationJob).filter(
                    ReconciliationJob.id == job_id
                ).first()
                if not result:
                    return None, "No reconciliation job found with the provided ID"
                result.status = status
                session.commit()
                return result, None
        except Exception as e:
            print(f"Exception in sync_recon_status_update_for_celery: {str(e)}")
            return None, f"Error updating recon status: {str(e)}"
            
    def sync_recon_job_result_update_for_celery(self, job_id:str,status:ReconStatus,detailed_report_path:str,summary_report_path:str,summary_metrics:dict):
        """
        Update the recon job results in the reconciliation_jobs table.
        """
        try:
            # Use synchronous database connection
            from sqlalchemy import create_engine
            engine = create_engine(get_postgres_url())
            Session = sessionmaker(bind=engine)
            
            logger.info(f"Updating reconciliation job {job_id} with summary_metrics: {summary_metrics}")
            
            with Session() as session:
                from app.models.reconciliation_jobs import ReconciliationJob
                
                result = session.query(ReconciliationJob).filter(
                    ReconciliationJob.id == job_id
                ).first()
                if not result:
                    logger.error(f"No reconciliation job found with ID: {job_id}")
                    return None, "No reconciliation job found with the provided ID"
                
                logger.info(f"Found reconciliation job {job_id}, updating status to {status}")
                result.status = status
                result.detailed_report_path = detailed_report_path
                result.summary_report_path = summary_report_path
                result.summary_metrics = summary_metrics
                
                session.commit()
                logger.info(f"Successfully updated reconciliation job {job_id} with summary metrics")
                return result, None
        except Exception as e:
            logger.error(f"Exception in sync_recon_job_result_update_for_celery: {str(e)}")
            print(f"Exception in sync_recon_job_result_update_for_celery: {str(e)}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
            return None, f"Error updating recon status: {str(e)}"
         
    @transaction
    async def get_recon_result(self, job_id: str, user_id: str, group_level_id: str, db):
        """
        Get the recon result for a reconciliation job from the reconciliation_jobs table.
        """
        try:
            query_params = {
                "options": {
                    "where": {
                        "id": job_id,
                        "user_id": user_id,
                        "group_level_id": group_level_id,
                        "status": ReconStatus.RECON_COMPLETED.value
                    }
                }
            }
            
            result = await self.reconciliation_job_repo.find_all(query_params, db=db)
            
            if not result:
                # Check if there are any results with any status for debugging
                any_status_query = {
                    "options": {
                        "where": {
                            "id": job_id,
                            "user_id": user_id,
                            "group_level_id": group_level_id
                        }
                    }
                }
                any_result = await self.reconciliation_job_repo.find_all(any_status_query, db=db)
                if any_result:
                    logger.info(f"Found reconciliation job with status: {any_result[0].status} for job: {job_id}")
                    return None, f"Reconciliation job found but not completed. Current status: {any_result[0].status}"
                
                return None, "No reconciliation job found with the provided ID"
            
            # Convert SQLAlchemy objects to dictionaries for JSON serialization
            serialized_results = []
            for item in result:
                serialized_item = {
                    "id": str(item.id),
                    "job_id": str(item.id),  # job_id is now the same as id
                    "detailed_report_path": item.detailed_report_path,
                    "summary_report_path": item.summary_report_path,
                    "user_id": item.user_id,
                    "group_level_id": item.group_level_id,
                    "summary_metrics": item.summary_metrics,
                    "status": item.status,
                    "created_at": item.created_at.isoformat() if item.created_at else None
                }
                serialized_results.append(serialized_item)
                
            if not serialized_results:
                return None, "No reconciliation result found with the provided ID"
                
            return serialized_results[0], None
        except Exception as e:
            logger.error(f"Exception in get_recon_result: {str(e)}")
            return None, f"Error getting recon result: {str(e)}"
    
    async def download_recon_result(self, job_id: str, user_id: str, group_level_id: str):
        """
        Download the recon result for a reconciliation job.
        """
        try:
            # The get_recon_result method has @transaction decorator, so no need to pass db
            result, error = await self.get_recon_result(job_id, user_id, group_level_id)
            
            if error:
                return None, error
            if not result:
                return None, "No reconciliation result found with the provided ID"
            
            # result is now a single dictionary, not a list
            recon_result = result
            
            # Check if detailed report path exists
            detailed_report_path = recon_result.get("detailed_report_path")

            if not detailed_report_path:
                return None, "No detailed report available for download"

            # Ensure file exists locally (download from S3 if needed) with user isolation
            local_file_path = f"tmp/{user_id}/recon/{job_id}/result.csv"
            s3_key = f"{job_id}/recon_result.csv"  # Matches upload pattern from reconciliation_tasks.py

            # Create tmp directory if it doesn't exist
            import os
            os.makedirs(f"tmp/{user_id}/recon/{job_id}", exist_ok=True)
            
            # Use ensure_file_exists_locally to download from S3 if needed
            file_exists = self.s3_service.ensure_file_exists_locally(local_file_path, s3_key)
            
            if not file_exists:
                return None, "Failed to download result file from S3"
            
            # Check if file actually exists and get its size
            if not os.path.exists(local_file_path):
                return None, "Downloaded file not found locally"
                
            file_size = os.path.getsize(local_file_path)
            
            result_data = {
                "file_path": local_file_path,
                "filename": f"reconciliation_result_{job_id}.csv",
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "file_size": file_size
            }
            
            logger.info(f"Successfully prepared file for download: {result_data['filename']}, size: {file_size} bytes")
            return result_data, None
            
        except Exception as e:
            logger.error(f"Exception in download_recon_result: {str(e)}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
            return None, f"Error downloading recon result: {str(e)}"
    
   
    async def download_recon_summary_csv(self, job_id: str, user_id: str, group_level_id: str):
        """
        Download the reconciliation summary report as a CSV file for a given job.
        The summary report is stored as JSON; this method converts it to CSV on the fly
        and prepares it for download.
        Returns the local CSV path along with metadata required for StreamingResponse.
        """
        try:
            # The get_recon_result method has @transaction decorator, so no need to pass db
            result, error = await self.get_recon_result(job_id, user_id, group_level_id)
            if error:
                return None, error
            if not result: 
                return None, "No reconciliation result found with the provided ID"

            summary_report_path = result.get("summary_report_path")
            if not summary_report_path:
                return None, "No summary report available for download"

            import os, json, pandas as pd
            os.makedirs(f"tmp/{user_id}/recon/{job_id}", exist_ok=True)

            # Use S3 key pattern that matches reconciliation_tasks.py upload with user isolation
            s3_summary_key = f"{job_id}/recon_summary.csv"
            local_csv_path = f"tmp/{user_id}/recon/{job_id}/summary.csv"

            # Try to download the CSV summary file from S3
            if self.s3_service.ensure_file_exists_locally(local_csv_path, s3_summary_key):
                if os.path.exists(local_csv_path):
                    file_size = os.path.getsize(local_csv_path)
                    return {
                        "file_path": local_csv_path,
                        "filename": f"reconciliation_summary_{job_id}.csv",
                        "content_type": "text/csv",
                        "file_size": file_size,
                    }, None

            # If CSV doesn't exist in S3, try the JSON summary file
            s3_json_key = f"{job_id}/recon_summary.json"
            local_json_path = f"tmp/{user_id}/recon/{job_id}/summary.json"
            
            # Try to download the summary JSON file from S3
            if not self.s3_service.ensure_file_exists_locally(local_json_path, s3_json_key):
                return None, "Failed to download summary report from S3"

            if not os.path.exists(local_json_path):
                return None, "Summary report file not found locally"

            # Convert JSON to CSV locally
            try:
                with open(local_json_path, "r") as f:
                    summary_data = json.load(f)

                if isinstance(summary_data, list):
                    df = pd.DataFrame(summary_data)
                else:
                    df = pd.json_normalize(summary_data)

                df.to_csv(local_csv_path, index=False)
                
                # Optionally upload the converted CSV to S3 for future use
                csv_s3_key = f"{job_id}/recon_summary.csv"
                upload_success = self.s3_service.upload_file(local_csv_path, csv_s3_key)
                if upload_success:
                    logger.info(f"Uploaded converted summary CSV to S3: {csv_s3_key}")
                else:
                    logger.warning(f"Failed to upload converted summary CSV to S3: {csv_s3_key}")
                    
            except Exception as e:
                logger.error(f"Error converting summary JSON to CSV: {str(e)}")
                return None, "Error converting summary JSON to CSV"

            file_size = os.path.getsize(local_csv_path)
            result_data = {
                "file_path": local_csv_path,
                "filename": f"reconciliation_summary_{job_id}.csv",
                "content_type": "text/csv",
                "file_size": file_size,
            }
            return result_data, None
        except Exception as e:
            logger.error(f"Exception in download_recon_summary_csv: {str(e)}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
            return None, f"Error downloading summary CSV: {str(e)}"

    @transaction
    async def cleanup_tmp_files(self, job_id: str, user_id: str, group_level_id: str, db):
        """
        Clean up temporary files associated with a reconciliation job.
        """
        try:
            # Get the tmp directory (parent directory of where service runs)
            tmp_dir = os.path.abspath(os.path.join(os.getcwd(), "..", "tmp"))
            
            # Get the reconciliation job details
            recon_job, error = await self.get_reconciliation_status(job_id, user_id, group_level_id)
            if error or not recon_job:
                return None, f"Failed to get reconciliation job details: {error}"
            
            # Get file IDs and convert to strings
            file_id_1 = str(recon_job.get("recon_job_file_id_1", ""))
            file_id_2 = str(recon_job.get("recon_job_file_id_2", ""))
            
            files_to_clean = []
            
            # Find files using glob patterns
            if file_id_1:
                files_to_clean.extend(glob.glob(f"{tmp_dir}/**/*{file_id_1}*", recursive=True))
            if file_id_2:
                files_to_clean.extend(glob.glob(f"{tmp_dir}/**/*{file_id_2}*", recursive=True))
                
            # Add reconciliation result files
            files_to_clean.extend(glob.glob(f"{tmp_dir}/reconciliation_result_{job_id}*"))
            files_to_clean.extend(glob.glob(f"{tmp_dir}/reconciliation_summary_{job_id}*"))
            files_to_clean.extend(glob.glob(f"{tmp_dir}/*{job_id}*"))
            
            # Add extracted data cleanup
            extracted_files = glob.glob(f"{tmp_dir}/extracted_data/*")
            files_to_clean.extend(extracted_files)
            if extracted_files:
                logger.info(f"🧹 CLEANUP: Found {len(extracted_files)} extracted data files to clean")
            
            # Remove duplicates and filter only existing files
            files_to_clean = list(set([f for f in files_to_clean if os.path.exists(f)]))
    
            deletion_result = self.file_utils.delete_files(files_to_clean)

            # TODO: Background task removed for worker file cleanup
            # Old background task code:
            # from app.tasks.reconciliation_tasks import cleanup_worker_files_task
            # worker_cleanup_task = await cleanup_worker_files_task.kiq(job_id, user_id, group_level_id)
            # logger.info(f"Enqueued worker cleanup task {worker_cleanup_task} for job: {job_id}")

            logger.warning("Worker cleanup background task has been removed. Worker files will not be cleaned automatically.")

            result = {
                "job_id": job_id,
                "app_cleanup": deletion_result,
                "worker_cleanup_task_id": None,
                "note": "Worker cleanup task removed - manual cleanup required"
            }

            logger.info(f"Cleanup completed for job {job_id}. Deleted {deletion_result['deleted_files_count']} files/directories from app node. Worker cleanup NOT performed (task removed).")
            return result, None
            
        except Exception as e:
            logger.error(f"Exception in cleanup_tmp_files: {str(e)}")
            return None, f"Error during cleanup: {str(e)}"
    
    async def get_normalized_columns(self, file_id: str, user_id: str, group_level_id: str):
        """
        Fetch columns for a specific file using database UUID and return the normalized column mapping.
        Args:
            file_id: Database UUID of the file
        Returns (mapping, None) on success, (None, error) on failure.
        """
        try:
            async with get_db() as db:
                file_record = await self.files_repo.find_file_by_id_scoped({
                    "file_id": file_id,
                    "user_id": user_id,
                    "group_level_id": group_level_id,
                }, db)
                if not file_record:
                    return None, f"Columns not found for file with UUID {file_id}"

                columns = await get_columns_from_file_config(
                    file_id,
                    user_id=user_id,
                    group_level_id=group_level_id,
                    db=db,
                )

            if not columns:
                return None, f"Columns not found for file with UUID {file_id}"
            mapping = build_normalized_column_mapping(columns)
            return mapping, None
        except Exception as e:
            return None, str(e)
    
    async def download_reconciliation_result_from_s3(self, job_id: str, user_id: str, group_level_id: str, db) -> Tuple[Optional[dict], Optional[str]]:
        """
        Download reconciliation result file from S3 and return as streaming response.
        
        Args:
            job_id: Reconciliation job ID
            user_id: User ID for access control
            group_level_id: Group level ID for access control
            db: Database session
            
        Returns:
            Tuple[Optional[dict], Optional[str]]: (file_data, error_message)
        """
        try:            
            recon_job = await self.reconciliation_job_repo.find_recon_job_by_id_scoped({
                "job_id": job_id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db)
            
            if not recon_job:
                return None, "Reconciliation job not found or access denied"
            
            # Check if job is completed
            if recon_job.status != ReconStatus.RECON_COMPLETED.value:
                return None, "Reconciliation job is not completed yet"
            
            # Get S3 path from database
            result_s3_path = recon_job.detailed_report_path
            if not result_s3_path:
                return None, "Reconciliation result file not found"
            
            # Generate presigned URL for direct download
            presigned_url = self.s3_service.generate_presigned_download_url(result_s3_path)
            if not presigned_url:
                return None, "Failed to generate presigned download URL"
            
            file_data = {
                "download_url": presigned_url,
                "filename": f"reconciliation_result_{job_id}.csv",
                "content_type": "text/csv",
                "expires_in": "1 hour"
            }
            
            return file_data, None
            
        except Exception as e:
            logger.error(f"Exception in download_reconciliation_result_from_s3: {str(e)}")
            return None, f"Error downloading result file: {str(e)}"
    
    async def download_reconciliation_summary_from_s3(self, job_id: str, user_id: str, group_level_id: str, db) -> Tuple[Optional[dict], Optional[str]]:
        """
        Download reconciliation summary file from S3 and return as streaming response.
        
        Args:
            job_id: Reconciliation job ID
            user_id: User ID for access control
            group_level_id: Group level ID for access control
            db: Database session
            
        Returns:
            Tuple[Optional[dict], Optional[str]]: (file_data, error_message)
        """
        try:                
            recon_job = await self.reconciliation_job_repo.find_recon_job_by_id_scoped({
                "job_id": job_id,
                "user_id": user_id,
                "group_level_id": group_level_id
            }, db)
            
            if not recon_job:
                return None, "Reconciliation job not found or access denied"
            
            # Check if job is completed
            if recon_job.status != ReconStatus.RECON_COMPLETED.value:
                return None, "Reconciliation job is not completed yet"
            
            # Get S3 path from database
            summary_s3_path = recon_job.summary_report_path
            if not summary_s3_path:
                return None, "Reconciliation summary file not found"
            
            # Generate presigned URL for direct download
            presigned_url = self.s3_service.generate_presigned_download_url(summary_s3_path)
            if not presigned_url:
                return None, "Failed to generate presigned download URL"
            
            file_data = {
                "download_url": presigned_url,
                "filename": f"reconciliation_summary_{job_id}.csv",
                "content_type": "text/csv",
                "expires_in": "1 hour"
            }
            
            return file_data, None
            
        except Exception as e:
            logger.error(f"Exception in download_reconciliation_summary_from_s3: {str(e)}")
            return None, f"Error downloading summary file: {str(e)}"
    
    async def get_reconciliation_summary_by_user_and_project(
        self, 
        user_id: str, 
        project_id: str
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Get local path to reconciliation summary file based on user_id and project_id.
        
        Args:
            user_id: User ID
            project_id: Project ID
            
        Returns:
            Tuple[Optional[str], Optional[str]]: (file_path, error_message)
        """
        try:
            import os
            from pathlib import Path
            
            # Construct the expected filename
            filename = f"reconciliation_summary_{project_id}_{user_id}.csv"
            
            # Check in tmp directory
            project_root = Path(__file__).parent.parent.parent
            file_path = project_root / "tmp" / filename
            
            # Check if file exists
            if not os.path.exists(file_path):
                return None, f"Reconciliation summary file not found for project_id={project_id} and user_id={user_id}"
            
            logger.info(f"Found reconciliation summary file: {file_path}")
            return str(file_path), None
            
        except Exception as e:
            logger.error(f"Exception in get_reconciliation_summary_by_user_and_project: {str(e)}")
            return None, f"Error finding summary file: {str(e)}"
    
    async def get_reconciliation_result_by_user_and_project(
        self, 
        user_id: str, 
        project_id: str
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Get local path to reconciliation result file based on user_id and project_id.
        
        Args:
            user_id: User ID
            project_id: Project ID
            
        Returns:
            Tuple[Optional[str], Optional[str]]: (file_path, error_message)
        """
        try:
            import os
            from pathlib import Path
            
            # Construct the expected filename
            filename = f"reconciliation_result_{project_id}_{user_id}.csv"
            
            # Check in tmp directory
            project_root = Path(__file__).parent.parent.parent
            file_path = project_root / "tmp" / filename
            
            # Check if file exists
            if not os.path.exists(file_path):
                return None, f"Reconciliation result file not found for project_id={project_id} and user_id={user_id}"
            
            logger.info(f"Found reconciliation result file: {file_path}")
            return str(file_path), None
            
        except Exception as e:
            logger.error(f"Exception in get_reconciliation_result_by_user_and_project: {str(e)}")
            return None, f"Error finding result file: {str(e)}"
    
    async def get_reconciliation_report_by_user_and_project(
        self, 
        user_id: str, 
        project_id: str
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Get local path to reconciliation report markdown file based on user_id and project_id.
        
        Args:
            user_id: User ID
            project_id: Project ID
            
        Returns:
            Tuple[Optional[str], Optional[str]]: (file_path, error_message)
        """
        try:
            import os
            from pathlib import Path
            from uuid import UUID
            
            logger.info(f"[DEBUG RECON SERVICE] Looking for report: user_id={user_id}, project_id={project_id}")
            
            # Construct the expected filenames
            # Pattern 1: project based (standard pattern)
            filename1 = f"reconciliation_report_{project_id}_{user_id}.md"
            # Pattern 2: session based (Beta Recon pattern: /app/tmp/beta_recon/{user_id}/{file_id_1}_{file_id_2}/recon_report.md)
            
            # IMPORTANT: recon_service.py is at /app/services/recon_service.py
            # Path(__file__).parent.parent.parent = /omnizen/
            # We need to add "app" to match where beta_recon_plugin saves files
            project_root = Path(__file__).parent.parent.parent  # /omnizen/
            tmp_dir = project_root / "app" / "tmp"  # /omnizen/app/tmp/

            
            logger.info(f"[DEBUG RECON SERVICE] project_root={project_root}")
            logger.info(f"[DEBUG RECON SERVICE] tmp_dir={tmp_dir}, exists={tmp_dir.exists()}")
            
            # Pattern 1: Check in standard tmp
            file_path = tmp_dir / filename1
            logger.info(f"[DEBUG RECON SERVICE] Pattern 1 path: {file_path}, exists={os.path.exists(file_path)}")
            if os.path.exists(file_path):
                logger.info(f"Found reconciliation report file (pattern 1): {file_path}")
                return str(file_path), None
                
            # Pattern 2: Look into /tmp/beta_recon
            beta_recon_dir = tmp_dir / "beta_recon" / user_id
            logger.info(f"[DEBUG RECON SERVICE] Pattern 2 beta_recon_dir: {beta_recon_dir}, exists={beta_recon_dir.exists()}")
            
            if beta_recon_dir.exists():
                candidate_reports = []
                candidate_file_ids = set()

                for candidate_dir in beta_recon_dir.iterdir():
                    if not candidate_dir.is_dir():
                        continue

                    parts = candidate_dir.name.split("_", 1)
                    if len(parts) != 2:
                        logger.warning(
                            "[DEBUG RECON SERVICE] Ignoring beta recon dir with invalid format: %s",
                            candidate_dir.name,
                        )
                        continue

                    file_id_1, file_id_2 = parts
                    try:
                        UUID(file_id_1)
                        UUID(file_id_2)
                    except ValueError:
                        logger.warning(
                            "[DEBUG RECON SERVICE] Ignoring beta recon dir with non-UUID file ids: %s",
                            candidate_dir.name,
                        )
                        continue

                    report_path = candidate_dir / "recon_report.md"
                    if not report_path.exists():
                        continue

                    candidate_reports.append((report_path, file_id_1, file_id_2))
                    candidate_file_ids.update([file_id_1, file_id_2])

                if candidate_reports and candidate_file_ids:
                    async with get_db() as db:
                        owned_project_files = await self.files_repo.find_all({
                            "options": {
                                "where": {
                                    "id": {"in": list(candidate_file_ids)},
                                    "user_id": user_id,
                                    "project_id": project_id,
                                },
                                "limit": max(100, len(candidate_file_ids)),
                            }
                        }, db=db)

                    owned_project_file_ids = {str(file.id) for file in owned_project_files}
                    scoped_reports = [
                        str(report_path)
                        for report_path, file_id_1, file_id_2 in candidate_reports
                        if file_id_1 in owned_project_file_ids and file_id_2 in owned_project_file_ids
                    ]

                    logger.info(
                        "[DEBUG RECON SERVICE] Beta report candidates=%s project_scoped_matches=%s",
                        len(candidate_reports),
                        len(scoped_reports),
                    )

                    if scoped_reports:
                        latest_report = max(scoped_reports, key=os.path.getmtime)
                        logger.info(f"Found latest project-scoped beta reconciliation report: {latest_report}")
                        return latest_report, None
            else:
                # List what user directories exist in beta_recon
                beta_recon_parent = tmp_dir / "beta_recon"
                if beta_recon_parent.exists():
                    existing_users = list(beta_recon_parent.iterdir())
                    logger.warning(f"[DEBUG RECON SERVICE] beta_recon_dir for user {user_id} not found. Existing user dirs: {[d.name for d in existing_users]}")
                else:
                    logger.warning(f"[DEBUG RECON SERVICE] beta_recon parent dir doesn't exist: {beta_recon_parent}")
            
            error_msg = f"Reconciliation report file not found for project_id={project_id} and user_id={user_id}"
            logger.warning(f"[DEBUG RECON SERVICE] {error_msg}")
            return None, error_msg
            
        except Exception as e:
            logger.error(f"Exception in get_reconciliation_report_by_user_and_project: {str(e)}")
            return None, f"Error finding report file: {str(e)}"
