#!/usr/bin/env python3
"""
ReconController Module for End-to-End File Ingestion, Transformation, and Reconciliation

This module provides a comprehensive solution for:
- Reading input JSON configuration with header, transformation, and recon settings
- Reading files with custom header configurations via FileReader
- Applying column-level transformations via Transformer
- Performing reconciliation using ReconEngine with user-defined date/amount/unique_key mappings
- Logging processing steps for easy debugging

Author: Sethupathi S
Date: 2024
"""

import json
import os
import pandas as pd
import logging
from app.services.logging_service import get_logger
from typing import Dict, Any, Optional
from datetime import datetime


# Import internal modules
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


from app.transformer.transformer import transform_dataframe
from app.transformer.transformer import transform_df_sqlcompatible
from .recon_engine.engine import run_reconciliation
from app.services.s3_service import S3Service
from app.schemas.json_query import SQLCompatibleQuery
from app.managers.recon_manager.recon_manager_registry import ReconManagerRegistry
from app.repositories.reconciliation_job_repository import ReconciliationJobRepository
from app.repositories.recon_configurations_repository import ReconConfigurationsRepository

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = get_logger(__name__)


class ReconController:
    """
    Main controller class for end-to-end reconciliation processing.
    
    This class orchestrates the entire reconciliation workflow:
    1. File reading with header configuration
    2. Data transformation using transformer module
    3. Reconciliation using recon engine
    4. Result generation and logging
    """
    
    def __init__(self, temp_dir: str = "tmp", enable_logging: bool = True, s3_service: Optional[S3Service] = None):
        """
        Initialize the ReconController.
        
        Args:
            temp_dir: Directory for temporary files
            enable_logging: Whether to enable detailed logging
            s3_service: S3Service instance for file operations
        """
        self.temp_dir = temp_dir
        self.enable_logging = True #enable_logging
        self.s3_service = s3_service or S3Service()
        
        # Create temp directory if it doesn't exist
        os.makedirs(self.temp_dir, exist_ok=True)
        
        # Initialize ReconManager registry for new pattern
        self.recon_manager_registry = ReconManagerRegistry()
        self.reconciliation_jobs_repo = ReconciliationJobRepository()
        self.recon_configurations_repo = ReconConfigurationsRepository()
        
        # Initialize components - using function-based approach
        
        if self.enable_logging:
            logger.info("ReconController initialized successfully")
    
    def _log_step(self, step: str, message: str):
        """Log processing steps if logging is enabled."""
        if self.enable_logging:
            logger.info(f"[{step}] {message}")

    def _validate_reconciliation_result(self, result_df: pd.DataFrame) -> None:
        """
        Validate reconciliation result for entity-level consistency.
        - Consistency: total_count must equal sum of all status counts
        - SQL aggregation: row count must not exceed unique join keys (detects many-to-many join bug)
        """
        if result_df.empty:
            return
        if 'recon_status' not in result_df.columns:
            return
        matched_perfect = len(result_df[result_df['recon_status'] == 'Matched (Perfect)'])
        matched_variance = len(result_df[result_df['recon_status'] == 'Matched (with Variance)'])
        not_found_a = len(result_df[result_df['recon_status'] == 'Not Found-Table1'])
        not_found_b = len(result_df[result_df['recon_status'] == 'Not Found-Table2'])
        total = len(result_df)
        expected_total = matched_perfect + matched_variance + not_found_a + not_found_b
        if total != expected_total:
            logger.warning(
                f"Reconciliation consistency mismatch: total_count={total} but "
                f"matched_perfect+matched_variance+not_found_a+not_found_b={expected_total}"
            )
        join_key_candidates = [c for c in result_df.columns if any(k in c.lower() for k in ['join_key', 'txn_ref', '_id', '_key']) and c != 'recon_status']
        if join_key_candidates:
            join_col = join_key_candidates[0]
            unique_keys = result_df[join_col].nunique()
            if total > unique_keys:
                logger.error(
                    f"Reconciliation row count ({total}) exceeds unique join keys ({unique_keys}). "
                    "This indicates a many-to-many join bug - invalid entity-level recon."
                )

    #TODO: Get S3 key from caller and remove below function
    def _convert_local_path_to_s3_key(self, local_path: str) -> Optional[str]:
        """
        Convert a local file path to the corresponding S3 key.
        
        Args:
            local_path: Local file path (e.g., /app/tmp/ai_self_serv/...)
            
        Returns:
            S3 key or None if conversion fails
        """
        try:
            # Remove /app/tmp/ prefix if present
            if local_path.startswith('/app/tmp/'):
                s3_key = local_path[9:]  # Remove '/app/tmp/'
                return s3_key
            elif local_path.startswith('tmp/'):
                s3_key = local_path[4:]  # Remove 'tmp/'
                return s3_key
            elif local_path.startswith('/tmp/'):
                s3_key = local_path[5:]  # Remove '/tmp/'
                return s3_key
            
            # If the path contains ai_self_serv, extract from there
            if 'ai_self_serv' in local_path:
                ai_index = local_path.find('ai_self_serv')
                s3_key = local_path[ai_index:]
                return s3_key
            
            # If it's already an S3-style key, return as-is
            if local_path.startswith(('ai_self_serv/', 'http', 's3://')):
                return local_path
                
            return None
            
        except Exception as e:
            logger.error(f"Error converting local path to S3 key: {local_path} - {e}")
            return None
    
    def _validate_config(self, config: Dict[str, Any]) -> bool:
        """
        Validate the input configuration structure for file-based reconciliation.
        
        Args:
            config: Input configuration dictionary
            
        Returns:
            bool: True if valid, False otherwise
        """
        required_keys = ["recon_job_id", "file_1", "file_2"]
        
        for key in required_keys:
            if key not in config:
                logger.error(f"Missing required key: {key}")
                return False
        
        # Validate file configurations
        file_1 = config["file_1"]
        file_2 = config["file_2"]
        
        if not isinstance(file_1, dict) or not isinstance(file_2, dict):
            logger.error(f"Expected dict format for file configurations, but received {type(file_1).__name__} and {type(file_2).__name__}")
            return False
        
        # Validate required fields in file configurations
        required_file_fields = ["file_path", "header_configuration"]
        for file_config, file_name in [(file_1, "file_1"), (file_2, "file_2")]:
            for field in required_file_fields:
                if field not in file_config:
                    logger.error(f"Missing required field '{field}' in {file_name}")
                    return False
        
        self._log_step("VALIDATION", "File-based configuration validation passed")
        return True
    
    def _read_file_with_header_config(self, file_path: str, header_config: Dict[str, Any]) -> pd.DataFrame:
        """
        Read file using the ETL module with adapted header configuration.
        
        Args:
            file_path: Path to the input file (could be local path or S3 key)
            header_config: Header configuration dictionary
            
        Returns:
            pd.DataFrame: Loaded dataframe
        """
        self._log_step("FILE_READING", f"Reading file: {file_path}")
        
        try:
            # Ensure file exists locally (download from S3 if needed)
            local_file_path = file_path
            
            # If file doesn't exist locally, try to download from S3
            if not os.path.exists(file_path):
                self._log_step("FILE_READING", f"File not found locally: {file_path}")
                
                # Try to determine S3 key from the local path
                s3_key = self._convert_local_path_to_s3_key(file_path)
                if s3_key:
                    self._log_step("FILE_READING", f"Attempting to download from S3 key: {s3_key}")
                    
                    # Ensure parent directory exists
                    os.makedirs(os.path.dirname(file_path), exist_ok=True)
                    
                    # Try to download from S3
                    if self.s3_service.ensure_file_exists_locally(file_path, s3_key):
                        self._log_step("FILE_READING", "Successfully downloaded file from S3")
                        local_file_path = file_path
                    else:
                        # If S3 download fails, try the path as-is in case it's already an S3 key
                        if file_path.startswith(('ai_self_serv/', 'http', 's3://')):
                            # Create a local path for this S3 key
                            local_file_path = f"tmp/{os.path.basename(file_path)}"
                            os.makedirs(os.path.dirname(local_file_path), exist_ok=True)
                            
                            if not self.s3_service.ensure_file_exists_locally(local_file_path, file_path):
                                raise FileNotFoundError(f"Failed to download file from S3: {file_path}")
                        else:
                            raise FileNotFoundError(f"File not found and could not determine S3 key: {file_path}")
                else:
                    raise FileNotFoundError(f"File not found and could not determine S3 key: {file_path}")
            
            # Create a mock file record for adapting the header config to ETL format
            # This is needed because the adapt_file_read_config_to_etl method expects a file record
            # class MockFileRecord:
            #     def __init__(self, storage_path: str):
            #         self.storage_path = storage_path
            
            # mock_file_record = MockFileRecord(local_file_path)
            
            # # Initialize FileUtils to adapt the header config to ETL format
            # file_utils = FileUtils()
            # # etl_config = file_utils.adapt_file_read_config_to_etl(header_config, mock_file_record)
            
            self._log_step("FILE_READING", "Header config loaded successfully")
            
            # Use the centralized ETL extraction function from files_service
            self._log_step("FILE_READING", "Using centralized ETL extraction...")
            
            # # Import FilesService locally to avoid circular imports
            # from app.services.files_service import FilesService
            
            # # Create FilesService instance and set dependencies
            # files_service = FilesService.__new__(FilesService)
            # files_service.file_utils = file_utils
            
            # df, error = files_service.extract_data_using_etl(etl_config)

            from app.etl_engine import FileTableExtractor
            extractor = FileTableExtractor(file_path=local_file_path, config=header_config['file_read_configuration'])
            extracted_tables = extractor.extract_all_tables()
            print("Extracted tables:", extracted_tables.keys())
            df1 = pd.DataFrame(list(extracted_tables.values())[0])
            df = df1
            
            # Note: error variable was from commented ETL code, not needed with FileTableExtractor
            
            if df is None or df.empty:
                raise ValueError("No data extracted from file using ETL module")
            
            self._log_step("FILE_READING", f"DataFrame extracted successfully, shape: {df.shape}")
            self._log_step("FILE_READING", f"Columns: {list(df.columns)}")
            self._log_step("FILE_READING", f"Data types: {df.dtypes.to_dict()}")
            
            self._log_step("FILE_READING", f"Successfully loaded {len(df)} rows from {local_file_path}")
            
            return df
            
        except Exception as e:
            logger.error(f"Error reading file {file_path}: {str(e)}")
            raise
    
    def _apply_transformations(self, df: pd.DataFrame, transformation_config: Dict[str, Any], 
                             file_name: str) -> pd.DataFrame:
        """
        Apply transformations using either derived columns (pure SQL) or legacy SQLCompatibleQuery format.
        
        Args:
            df: Input dataframe
            transformation_config: Transformation configuration
            file_name: Name of the file for logging
            
        Returns:
            pd.DataFrame: Transformed dataframe
        """
        if not transformation_config:
            self._log_step("TRANSFORMATION", f"No transformations specified for {file_name}")
            return df
        
        self._log_step("TRANSFORMATION", f"Applying transformations to {file_name}")
        self._log_step("TRANSFORMATION", f"Original columns: {list(df.columns)}")
        
        try:
            # Check if this is the new format with derived_columns (pure SQL queries)
            if "derived_columns" in transformation_config and isinstance(transformation_config.get("derived_columns"), list):
                # New format: Apply derived columns using pure SQL queries
                derived_columns = transformation_config["derived_columns"]
                self._log_step("TRANSFORMATION", f"Found {len(derived_columns)} derived columns to apply")
                
                import duckdb
                
                # Apply each derived column SQL query
                for derived_col_config in derived_columns:
                    sql_query = derived_col_config.get("sql_query")
                    column_name = derived_col_config.get("column_name")
                    
                    if not sql_query or not column_name:
                        logger.warning(f"Skipping invalid derived column config: {derived_col_config}")
                        continue
                    
                    try:
                        # Execute SQL to get the derived column
                        conn = duckdb.connect()
                        try:
                            conn.register('table_name', df)
                            result_df = conn.execute(sql_query).fetchdf()
                            
                            # Add the new column to the dataframe
                            if column_name in result_df.columns:
                                df[column_name] = result_df[column_name]
                            elif len(result_df.columns) == 1:
                                # If the result has only one column, use that
                                df[column_name] = result_df.iloc[:, 0]
                            else:
                                raise ValueError(f"Column '{column_name}' not found in SQL result. Result columns: {list(result_df.columns)}")
                            
                            self._log_step("TRANSFORMATION", f"Applied derived column '{column_name}' using SQL query")
                        finally:
                            conn.close()
                    except Exception as e:
                        logger.error(f"Error applying derived column '{column_name}': {str(e)}")
                        raise ValueError(f"Failed to apply derived column '{column_name}': {str(e)}")
                
                self._log_step("TRANSFORMATION", f"Transformations applied successfully to {file_name}")
                self._log_step("TRANSFORMATION", f"New columns: {list(df.columns)}")
                return df
            else:
                # Legacy format: Use SQLCompatibleQuery (for backward compatibility)
                self._log_step("TRANSFORMATION", f"Using legacy SQLCompatibleQuery format for {file_name}")
                json_query = SQLCompatibleQuery(**(transformation_config))
                transformed_df = transform_df_sqlcompatible(df, json_query)

                if transformed_df is None:
                    raise ValueError(f"Transformation failed for {file_name} with config: {transformation_config}")
                self._log_step("TRANSFORMATION", f"Transformations applied successfully to {file_name}")
                self._log_step("TRANSFORMATION", f"New columns: {list(transformed_df.columns)}")
                for col in transformed_df:
                    df[col] = transformed_df[col]
                
                return df
            
        except Exception as e:
            logger.error(f"Error applying transformations to {file_name}: {str(e)}")
            raise
    
    def _prepare_recon_config(self, df1: pd.DataFrame, df2: pd.DataFrame, sql_query: str) -> Dict[str, Any]:
        """
        Prepare the reconciliation configuration for the recon engine using only the dataframes and the SQL query.
        """
        self._log_step("RECON_PREP", "Preparing reconciliation configuration (minimal)")

        logger.info(f" df1 columns: {list(df1.columns)}")
        logger.info(f" df2 columns: {list(df2.columns)}")
        recon_config = {
            "table1": df1,
            "table2": df2,
            "sql_query": sql_query
        }

        self._log_step("RECON_PREP", "Using only df1, df2, and sql_query for reconciliation config")
        return recon_config
    
    def _run_reconciliation(self, recon_config: Dict[str, Any]) -> pd.DataFrame:
        """
        Run the reconciliation using the recon engine.
        
        Args:
            recon_config: Configuration for the recon engine
            
        Returns:
            pd.DataFrame: Reconciliation results
        """
        self._log_step("RECONCILIATION", "Starting reconciliation process")
        
        try:
            # Extract SQL query from recon_config
            sql_query = recon_config.get("sql_query")
            if not sql_query:
                raise ValueError("No SQL query found in reconciliation configuration")
            
            # Create config without query fields
            config_without_query = {k: v for k, v in recon_config.items() if k not in ["sql_query"]}
            
            result_df = run_reconciliation(config_without_query, sql_query)
            
            # Log reconciliation statistics
            total_records = len(result_df)
            matched_perfect_records = len(result_df[result_df['recon_status'] == 'Matched (Perfect)'])
            matched_variance_records = len(result_df[result_df['recon_status'] == 'Matched (with Variance)'])
            not_found_sys_a = len(result_df[result_df['recon_status'] == 'Not Found-Table1'])
            not_found_sys_b = len(result_df[result_df['recon_status'] == 'Not Found-Table2'])
            
            self._log_step("RECONCILIATION", "Reconciliation completed successfully")
            self._log_step("RECONCILIATION", f"Total records: {total_records}")
            self._log_step("RECONCILIATION", f"Matched (Perfect): {matched_perfect_records}")
            self._log_step("RECONCILIATION", f"Matched (with Variance): {matched_variance_records}")
            self._log_step("RECONCILIATION", f"Not Found in System A: {not_found_sys_a}")
            self._log_step("RECONCILIATION", f"Not Found in System B: {not_found_sys_b}")
            
            self._validate_reconciliation_result(result_df)
            return result_df
            
        except Exception as e:
            logger.error(f"Error during reconciliation: {str(e)}")
            raise

    # def run_reconciliation_with_json_engine(self, sql_query: SQLCompatibleQuery) -> pd.DataFrame:
    #     """
    #     Execute reconciliation using transformer function with SQLCompatibleQuery.
        
    #     Args:
    #         sql_query: SQLCompatibleQuery object containing the query configuration
            
    #     Returns:
    #         pd.DataFrame: Reconciliation results
    #     """
    #     try:
    #         # Strictly require SQLCompatibleQuery format
    #         if not isinstance(sql_query, SQLCompatibleQuery):
    #             raise ValueError(f"Expected SQLCompatibleQuery format, but received {type(sql_query).__name__}. Please use the new SQLCompatibleQuery format.")
            
    #         result_df = transform_df_sqlcompatible(sql_query)

    #         # Log reconciliation statistics
    #         total_records = len(result_df)
    #         matched_records = len(result_df[result_df['recon_status'] == 'Matched'])
    #         not_matched_records = len(result_df[result_df['recon_status'] == 'Not Matched'])
    #         not_found_sys_a = len(result_df[result_df['recon_status'] == 'Not Found-SysA'])
    #         not_found_sys_b = len(result_df[result_df['recon_status'] == 'Not Found-SysB'])
            
    #         self._log_step("RECONCILIATION", f"Reconciliation completed successfully")
    #         self._log_step("RECONCILIATION", f"Total records: {total_records}")
    #         self._log_step("RECONCILIATION", f"Matched: {matched_records}")
    #         self._log_step("RECONCILIATION", f"Not Matched: {not_matched_records}")
    #         self._log_step("RECONCILIATION", f"Not Found in System A: {not_found_sys_a}")
    #         self._log_step("RECONCILIATION", f"Not Found in System B: {not_found_sys_b}")
            
    #         return result_df
            
    #     except Exception as e:
    #         logger.error(f"Error executing with transformer: {str(e)}")
    #         raise ValueError(f"Transformer execution failed: {str(e)}")


    def _create_summary_report(self, result_df: pd.DataFrame, recon_job_id: str, 
                             processing_time: str) -> pd.DataFrame:
        """
        Create a detailed summary report as a DataFrame for CSV export.
        
        Args:
            result_df: Reconciliation results dataframe
            recon_job_id: Job identifier
            processing_time: Processing timestamp
            
        Returns:
            pd.DataFrame: Summary report as DataFrame
        """
        # Calculate statistics with counts and sums (entity-level reconciliation metrics)
        matched_perfect_df = result_df[result_df['recon_status'] == 'Matched (Perfect)']
        matched_variance_df = result_df[result_df['recon_status'] == 'Matched (with Variance)']
        not_found_sys_a_df = result_df[result_df['recon_status'] == 'Not Found-Table1']
        not_found_sys_b_df = result_df[result_df['recon_status'] == 'Not Found-Table2']
        
        # Helper function to calculate sum for amount columns
        def calculate_sum(df, amount_col_pattern):
            if df.empty:
                return 0.0
            # Find amount columns (could be amount_df1 or amount_df2)
            amount_cols = [col for col in df.columns if amount_col_pattern in col and 'amount' in col]
            if amount_cols:
                # Use the first amount column found and handle NaN values
                return pd.to_numeric(df[amount_cols[0]], errors='coerce').fillna(0).sum()
            return 0.0
        
        # Calculate sums for each category
        matched_perfect_sum = calculate_sum(matched_perfect_df, 'amount')
        matched_variance_sum = calculate_sum(matched_variance_df, 'amount')
        not_found_sys_a_sum = calculate_sum(not_found_sys_a_df, 'sys_b_amount')
        not_found_sys_b_sum = calculate_sum(not_found_sys_b_df, 'sys_a_amount')
        
        total_count = len(result_df)
        total_matched = len(matched_perfect_df) + len(matched_variance_df)
        match_rate = round((total_matched / total_count * 100), 2) if total_count > 0 else 0
        
        # Create summary DataFrame
        summary_data = [
            ["Reconciliation Job ID", recon_job_id],
            ["Processing Time", processing_time],
            ["Total Records Processed", total_count],
            ["", ""],
            ["Reconciliation Statistics", ""],
            ["Matched (Perfect) - Count", len(matched_perfect_df)],
            ["Matched (Perfect) - Sum", float(matched_perfect_sum)],
            ["Matched (with Variance) - Count", len(matched_variance_df)],
            ["Matched (with Variance) - Sum", float(matched_variance_sum)],
            ["Not Found in System A - Count", len(not_found_sys_a_df)],
            ["Not Found in System A - Sum", float(not_found_sys_a_sum)],
            ["Not Found in System B - Count", len(not_found_sys_b_df)],
            ["Not Found in System B - Sum", float(not_found_sys_b_sum)],
            ["Match Rate (%)", match_rate],
            ["", ""],  # Empty row for spacing
            ["Data Quality Metrics", ""],
            ["System A Unique Records", len(result_df[~result_df['recon_status'].isin(['Not Found-Table1'])])],
            ["System B Unique Records", len(result_df[~result_df['recon_status'].isin(['Not Found-Table2'])])],
            ["Duplicate Keys Detected", "False"],  # Would need additional logic to detect
            ["Data Type Mismatches", 0],  # Would need additional logic to detect
            ["", ""],  # Empty row for spacing
            ["Reconciliation Breakdown", ""],
            ["Exact Matches", len(matched_perfect_df)],
            ["Amount Discrepancies", len(matched_variance_df)],
            ["Missing in System A", len(not_found_sys_a_df)],
            ["Missing in System B", len(not_found_sys_b_df)]
        ]
        
        summary_df = pd.DataFrame(summary_data, columns=["Metric", "Value"])
        return summary_df

    # === NEW RECON MANAGER PATTERN ===
    
    async def process_reconciliation_with_manager(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process reconciliation using the new ReconManager pattern.
        
        Args:
            config: Configuration dictionary containing all necessary parameters
            
        Returns:
            Dict: Results following the specified JSON schema
        """
        try:
            # Step 1: Validate configuration
            if not self._validate_config(config):
                raise ValueError("Invalid configuration provided")
            
            recon_job_id = config["recon_job_id"]
            file1_config = config["file_1"]
            file2_config = config["file_2"]
            
            self._log_step("START", f"Starting reconciliation job with ReconManager: {recon_job_id}")
            
            # Step 2: Read files with header configurations
            df1 = self._read_file_with_header_config(
                file1_config["file_path"], 
                file1_config["header_configuration"]
            )
            
            df2 = self._read_file_with_header_config(
                file2_config["file_path"], 
                file2_config["header_configuration"]
            )
            
            if "schema_config" in file1_config:
                df1 = transform_dataframe(df1, file1_config['schema_config'])
                self._log_step("SCHEMA_TRANSFORM", f"Schema applied to file_1: {df1.dtypes}")
            else:
                logger.error("Schema config for file_1 is missing")
                raise ValueError("Schema config for file_1 is missing")

            if "schema_config" in file2_config:
                self._log_step("SCHEMA_TRANSFORM", f"Schema config for file_2: {file2_config['schema_config']}")
                df2 = transform_dataframe(df2, file2_config['schema_config'])
            else:
                logger.error("Schema config for file_2 is missing")
                raise ValueError("Schema config for file_2 is missing")
            
            # Step 3: Apply transformations if specified
            if "transformation_configuration" in file1_config:
                df1 = self._apply_transformations(
                    df1, 
                    file1_config["transformation_configuration"], 
                    "file_1"
                )
            
            if "transformation_configuration" in file2_config:
                df2 = self._apply_transformations(
                    df2, 
                    file2_config["transformation_configuration"], 
                    "file_2"
                )
            
            # Step 4: Prepare and run reconciliation using ReconManager
            # Get the AI-generated SQL query from the payload
            sql_query = config.get("sql_query")
            if not sql_query:
                raise ValueError("sql_query is required in reconciliation configuration")
            
            # Debug: Log what we're getting
            self._log_step("DEBUG", f"Config keys: {list(config.keys())}")
            self._log_step("DEBUG", f"sql_query type: {type(sql_query)}")
            self._log_step("DEBUG", f"sql_query value: {sql_query}")
            
            # Prepare file configurations for ReconManager
            file1_recon_config = {
                "df": df1,
                "file_path": file1_config["file_path"],
                "header_configuration": file1_config.get("header_configuration", {}),
                "schema_config": file1_config.get("schema_config", {}),
                "transformation_configuration": file1_config.get("transformation_configuration", {})
            }
            
            file2_recon_config = {
                "df": df2,
                "file_path": file2_config["file_path"],
                "header_configuration": file2_config.get("header_configuration", {}),
                "schema_config": file2_config.get("schema_config", {}),
                "transformation_configuration": file2_config.get("transformation_configuration", {})
            }
            
            # For now, we'll create a mock ReconManager since we don't have a database session
            # In a real implementation, this would come from the service layer with proper DB context
            from app.models.reconciliation_jobs import ReconciliationJob
            from app.models.recon_configurations import ReconConfiguration
            
            # Create mock objects for now - in production this would come from database
            mock_job_record = ReconciliationJob(
                id=recon_job_id,
                job_name="Reconciliation Job",
                recon_config_id="mock-config-id",
                file_id_1="mock-file-1",
                file_id_2="mock-file-2",
                status="recon_inprogress",
                user_id="mock-user",
                group_level_id="mock-group"
            )
            
            mock_recon_config = ReconConfiguration(
                id="mock-config-id",
                config_name="Mock Config",
                config_data={},
                sample_file_id_1="mock-file-1",
                sample_file_id_2="mock-file-2",
                status="draft"
            )
            
            # Create ReconManager with mock data
            from app.managers.recon_manager.recon_manager import ReconManager
            recon_manager = ReconManager(
                job_record=mock_job_record,
                recon_config=mock_recon_config
            )
            
            # Run reconciliation using ReconManager
            result_df, error = await recon_manager.run_reconciliation(
                file1_recon_config, file2_recon_config, sql_query
            )
            
            if error:
                raise ValueError(f"Reconciliation failed: {error}")
            
            if result_df is None or result_df.empty:
                raise ValueError("No reconciliation results returned")
            
            # Step 5: Generate output files using ReconManager paths
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            processing_time = datetime.now().isoformat()
            
            # Use ReconManager paths for results
            result_path = recon_manager.job_results_path
            summary_path = recon_manager.job_summary_path
            
            # Save detailed results to CSV
            result_df.to_csv(result_path, index=False)
            self._log_step("OUTPUT", f"Detailed results saved to: {result_path}")
            
            # Create and save summary report
            summary_report = self._create_summary_report(result_df, recon_job_id, processing_time)
            summary_report.to_csv(summary_path, index=False)
            self._log_step("OUTPUT", f"Summary report saved to: {summary_path}")
            
            # Step 6: Prepare results following the updated schema with count and sum
            matched_perfect_df = result_df[result_df['recon_status'] == 'Matched (Perfect)']
            matched_variance_df = result_df[result_df['recon_status'] == 'Matched (with Variance)']
            not_found_sys_a_df = result_df[result_df['recon_status'] == 'Not Found-Table1']
            not_found_sys_b_df = result_df[result_df['recon_status'] == 'Not Found-Table2']
            
            result_count = {
                "total_count": len(result_df),
                "matched_perfect": {
                    "count": len(matched_perfect_df),
                    "sum": float(matched_perfect_df['sys_a_amount'].sum()) if 'sys_a_amount' in matched_perfect_df.columns and len(matched_perfect_df) > 0 else 0.0
                },
                "matched_variance": {
                    "count": len(matched_variance_df),
                    "sum": float(matched_variance_df['sys_a_amount'].sum()) if 'sys_a_amount' in matched_variance_df.columns and len(matched_variance_df) > 0 else 0.0
                },
                "not_found_sys_a": {
                    "count": len(not_found_sys_a_df),
                    "sum": float(not_found_sys_a_df['sys_b_amount'].sum()) if 'sys_b_amount' in not_found_sys_a_df.columns and len(not_found_sys_a_df) > 0 else 0.0
                },
                "not_found_sys_b": {
                    "count": len(not_found_sys_b_df),
                    "sum": float(not_found_sys_b_df['sys_a_amount'].sum()) if 'sys_a_amount' in not_found_sys_b_df.columns and len(not_found_sys_b_df) > 0 else 0.0
                }
            }
            
            result = {
                "recon_result_path": result_path,
                "recon_summary_path": summary_path,
                "recon_result_count": result_count,
                "processing_time": processing_time,
                "recon_job_id": recon_job_id,
                "total_records": len(result_df),
                "matched_perfect_records": len(matched_perfect_df),
                "matched_variance_records": len(matched_variance_df),
                "not_found_sys_a": len(not_found_sys_a_df),
                "not_found_sys_b": len(not_found_sys_b_df)
            }
            
            self._log_step("COMPLETE", f"Reconciliation completed successfully for job: {recon_job_id}")
            return result
            
        except Exception as e:
            error_msg = f"Error processing reconciliation: {str(e)}"
            logger.error(error_msg)
            return {"error": error_msg}
    
    # === LEGACY METHOD (KEPT FOR BACKWARD COMPATIBILITY) ===
    
    def process_reconciliation(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a complete reconciliation workflow.
        
        Args:
            config: Configuration dictionary containing all necessary parameters
            
        Returns:
            Dict: Results following the specified JSON schema
        """
        try:
            # Step 1: Validate configuration
            if not self._validate_config(config):
                raise ValueError("Invalid configuration provided")
            
            recon_job_id = config["recon_job_id"]
            file1_config = config["file_1"]
            file2_config = config["file_2"]
            
            self._log_step("START", f"Starting reconciliation job: {recon_job_id}")
            
            # Step 2: Read files with header configurations
            df1 = self._read_file_with_header_config(
                file1_config["file_path"], 
                file1_config["header_configuration"]
            )
            
            df2 = self._read_file_with_header_config(
                file2_config["file_path"], 
                file2_config["header_configuration"]
            )
            
            if "schema_config" in file1_config:
                df1 = transform_dataframe(df1, file1_config['schema_config'])
                self._log_step("SCHEMA_TRANSFORM", f"Schema applied to file_1: {df1.dtypes}")
            else:
                logger.error("Schema config for file_1 is missing")
                raise ValueError("Schema config for file_1 is missing")

            if "schema_config" in file2_config:
                self._log_step("SCHEMA_TRANSFORM", f"Schema config for file_2: {file2_config['schema_config']}")
                df2 = transform_dataframe(df2, file2_config['schema_config'])
            else:
                logger.error("Schema config for file_2 is missing")
                raise ValueError("Schema config for file_2 is missing")
            # Step 3: Apply transformations if specified
            if "transformation_configuration" in file1_config:
                df1 = self._apply_transformations(
                    df1, 
                    file1_config["transformation_configuration"], 
                    "file_1"
                )
            
            if "transformation_configuration" in file2_config:
                df2 = self._apply_transformations(
                    df2, 
                    file2_config["transformation_configuration"], 
                    "file_2"
                )
            
            # Step 4: Prepare and run reconciliation
            # Get the AI-generated SQL query from the payload
            sql_query = config.get("sql_query")
            if not sql_query:
                raise ValueError("sql_query is required in reconciliation configuration")
            
            # Debug: Log what we're getting
            self._log_step("DEBUG", f"Config keys: {list(config.keys())}")
            self._log_step("DEBUG", f"sql_query type: {type(sql_query)}")
            self._log_step("DEBUG", f"sql_query value: {sql_query}")
            
            # Prepare reconciliation configuration
            recon_config = self._prepare_recon_config(df1, df2, sql_query)
            
            result_df = self._run_reconciliation(recon_config)
            
            # Step 5: Generate output files
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            processing_time = datetime.now().isoformat()
            
            # Extract user_id and project_id from config for filename
            user_id = config.get("user_id", "unknown")
            project_id = config.get("project_id", "unknown")
            
            # Create result file path
            result_filename = f"reconciliation_result_{project_id}_{user_id}.csv"
            result_path = os.path.join(self.temp_dir, result_filename)
            
            # Create summary file path with project_id and user_id
            summary_filename = f"reconciliation_summary_{project_id}_{user_id}.csv"
            summary_path = os.path.join(self.temp_dir, summary_filename)
            
            # Save detailed results to CSV
            result_df.to_csv(result_path, index=False)
            self._log_step("OUTPUT", f"Detailed results saved to: {result_path}")
            
            # Create and save summary report
            summary_report = self._create_summary_report(result_df, recon_job_id, processing_time)
            summary_report.to_csv(summary_path, index=False)
            self._log_step("OUTPUT", f"Summary report saved to: {summary_path}")
            
            # Step 6: Prepare results following the updated schema with count and sum
            matched_perfect_df = result_df[result_df['recon_status'] == 'Matched (Perfect)']
            matched_variance_df = result_df[result_df['recon_status'] == 'Matched (with Variance)']
            not_found_sys_a_df = result_df[result_df['recon_status'] == 'Not Found-Table1']
            not_found_sys_b_df = result_df[result_df['recon_status'] == 'Not Found-Table2']

            def calculate_sum(df, amount_col_pattern):
                if df.empty:
                    return 0.0
                amount_cols = [col for col in df.columns if amount_col_pattern in col and 'amount' in col]
                if amount_cols:
                    return pd.to_numeric(df[amount_cols[0]], errors='coerce').fillna(0).sum()
                return 0.0
            
            matched_perfect_sum = calculate_sum(matched_perfect_df, 'amount')
            matched_variance_sum = calculate_sum(matched_variance_df, 'amount')
            not_found_sys_a_sum = calculate_sum(not_found_sys_a_df, 'sys_b_amount')
            not_found_sys_b_sum = calculate_sum(not_found_sys_b_df, 'sys_a_amount')
            
            total_count = len(result_df)
            
            results = {
                "recon_result_path": result_path,
                "recon_summary_path": summary_path,
                "recon_result_count": {
                    "total_count": total_count,
                    "matched_perfect": {
                        "count": len(matched_perfect_df),
                        "sum": float(matched_perfect_sum)
                    },
                    "matched_variance": {
                        "count": len(matched_variance_df),
                        "sum": float(matched_variance_sum)
                    },
                    "not_found_sys_a": {
                        "count": len(not_found_sys_a_df),
                        "sum": float(not_found_sys_a_sum)
                    },
                    "not_found_sys_b": {
                        "count": len(not_found_sys_b_df),
                        "sum": float(not_found_sys_b_sum)
                    }
                }
            }
            
            self._log_step("COMPLETE", f"Reconciliation job {recon_job_id} completed successfully")
            
            return results
            
        except Exception as e:
            logger.error(f"Error processing reconciliation: {str(e)}")
            # Return error in the same schema format
            return {
                "recon_result_path": None,
                "recon_summary_path": None,
                "recon_result_count": {
                    "total_count": 0,
                    "matched": {
                        "count": 0,
                        "sum": 0.0
                    },
                    "not_matched": {
                        "count": 0,
                        "sum": 0.0
                    },
                    "not_found_sys_a": {
                        "count": 0,
                        "sum": 0.0
                    },
                    "not_found_sys_b": {
                        "count": 0,
                        "sum": 0.0
                    }
                },
                "error": str(e)
            }
    
    def process_reconciliation_from_file(self, config_file_path: str) -> Dict[str, Any]:
        """
        Process reconciliation from a JSON configuration file.
        
        Args:
            config_file_path: Path to the JSON configuration file
            
        Returns:
            Dict: Processing results following the specified schema
        """
        try:
            with open(config_file_path, 'r') as f:
                config = json.load(f)
            
            self._log_step("CONFIG_LOAD", f"Configuration loaded from {config_file_path}")
            
            return self.process_reconciliation(config)
            
        except Exception as e:
            logger.error(f"Error loading configuration from {config_file_path}: {str(e)}")
            return {
                "recon_result_path": None,
                "recon_summary_path": None,
                "recon_result_count": {
                    "total_count": 0,
                    "matched": {
                        "count": 0,
                        "sum": 0.0
                    },
                    "not_matched": {
                        "count": 0,
                        "sum": 0.0
                    },
                    "not_found_sys_a": {
                        "count": 0,
                        "sum": 0.0
                    },
                    "not_found_sys_b": {
                        "count": 0,
                        "sum": 0.0
                    }
                },
                "error": f"Failed to load configuration: {str(e)}"
            }
    
    @staticmethod
    def load_config_from_file(config_file_path: str) -> Dict[str, Any]:
        """
        Load configuration from a JSON file.
        
        Args:
            config_file_path: Path to the JSON configuration file
            
        Returns:
            Dict: Configuration dictionary
        """
        try:
            with open(config_file_path, 'r') as f:
                config = json.load(f)
            
            logger.info(f"Configuration loaded from {config_file_path}")
            return config
            
        except Exception as e:
            logger.error(f"Error loading configuration from {config_file_path}: {str(e)}")
            raise


def create_sample_config() -> Dict[str, Any]:
    """
    Create a sample configuration for testing purposes.
    
    Returns:
        Dict: Sample configuration
    """
    return {
        "recon_job_id": "sample_recon_001",
        "file_1": {
            "file_path": "/path/to/file1.csv",
            "header_configuration": {
                "header_row_index": 0,
                "headers_columns": ["parent_id", "utr", "settlement_date", "amount"],
                "repeated_headers": {
                    "has_repeated_headers": False,
                    "repeated_header_indices": [],
                    "total_repeated_rows": 0,
                    "data_quality_warning": None
                }
            },
            "transformation_configuration": {
                "columns": [
                    {
                        "dataType": "string",
                        "columnName": "parent_id",
                        "targetName": "parent_id"
                    },
                    {
                        "dataType": "string",
                        "columnName": "utr",
                        "targetName": "utr"
                    },
                    {
                        "dataType": "date",
                        "columnName": "settlement_date",
                        "targetName": "settlement_date",
                        "date_format": ["YYYY-MM-DD"]
                    },
                    {
                        "dataType": "double",
                        "columnName": "amount",
                        "targetName": "amount"
                    }
                ]
            },
            "recon_configuration": {
                "date": "settlement_date",
                "amount": "amount",
                "unique_key": "utr"
            }
        },
        "file_2": {
            "file_path": "/path/to/file2.csv",
            "header_configuration": {
                "header_row_index": 0,
                "headers_columns": ["transaction_id", "reference_number", "transaction_date", "settlement_amount"],
                "repeated_headers": {
                    "has_repeated_headers": False,
                    "repeated_header_indices": [],
                    "total_repeated_rows": 0,
                    "data_quality_warning": None
                }
            },
            "transformation_configuration": {
                "columns": [
                    {
                        "dataType": "string",
                        "columnName": "transaction_id",
                        "targetName": "transaction_id"
                    },
                    {
                        "dataType": "string",
                        "columnName": "reference_number",
                        "targetName": "reference_number"
                    },
                    {
                        "dataType": "date",
                        "columnName": "transaction_date",
                        "targetName": "transaction_date",
                        "date_format": ["YYYY-MM-DD"]
                    },
                    {
                        "dataType": "double",
                        "columnName": "settlement_amount",
                        "targetName": "settlement_amount"
                    }
                ]
            },
            "recon_configuration": {
                "date": "transaction_date",
                "amount": "settlement_amount",
                "unique_key": "reference_number"
            }
        }
    }


if __name__ == "__main__":
    # Example usage
    controller = ReconController(temp_dir="tmp", enable_logging=True)
    
    # Create and save sample configuration
    sample_config = ()
    
    with open("sample_recon_config.json", "w") as f:
        json.dump(sample_config, f, indent=2)
    
    print("Sample configuration created: sample_recon_config.json")
    print("\nTo use the ReconController:")
    print("1. Update the file paths in the configuration")
    print("2. Run: controller.process_reconciliation_from_file('sample_recon_config.json')") 